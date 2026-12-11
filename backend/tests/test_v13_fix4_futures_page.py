"""V13 fix round 4: what the /futures page and the import check say about the stored futures bars (users_r1 items 146-169).

Every bar here is SYNTHETIC (built in the test), not market data; the data folder is a temporary one."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import polars as pl
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from strata import config
from strata.api.futures_api import router
from strata.data.store import MarketStore
from strata.futures import importers, quality, specs
from strata.futures import types as T
from strata.futures import web as W
from strata.futures.run import SHORT_HISTORY_DATES
from strata.futures.store import FuturesStore

SCHEMA = {"ts": pl.Datetime("us", "UTC"), "open": pl.Float64, "high": pl.Float64, "low": pl.Float64, "close": pl.Float64, "volume": pl.Float64}


def _bars(days: int = 8, start: datetime = datetime(2026, 11, 29, 23, 0, tzinfo=timezone.utc), px: float = 21000.0) -> pl.DataFrame:
    """SYNTHETIC 5-minute bars, 18:00 to 17:00 New York, a zig-zag."""
    rows = []
    for d in range(days):
        t0 = start + timedelta(days=d)
        if t0.weekday() in (4, 5):
            continue
        for i in range(276):
            o = px
            px = round((px + (6.0 if (i // 12) % 2 == 0 else -5.0)) * 4) / 4
            rows.append({"ts": t0 + timedelta(minutes=5 * i), "open": o, "high": max(o, px) + 1.0, "low": min(o, px) - 1.0, "close": px, "volume": 100.0})
    return pl.DataFrame(rows, schema=SCHEMA)


def _daily(n: int = 20) -> pl.DataFrame:
    rows = [{"ts": datetime(2026, 10, 1, 22, 0, tzinfo=timezone.utc) + timedelta(days=k), "open": 6000.0, "high": 6010.0, "low": 5990.0,
             "close": 6005.0, "volume": 1000.0} for k in range(n)]
    return pl.DataFrame(rows, schema=SCHEMA)


@pytest.fixture()
def client(tmp_path):
    before = config.get_settings().data_dir
    config.override_settings(data_dir=tmp_path)
    W._quality_cache.clear()
    app = FastAPI()
    app.include_router(router)
    yield TestClient(app), tmp_path
    config.override_settings(data_dir=before)
    W._quality_cache.clear()


def _store(data_dir: Path, *, mym: bool = False, daily: bool = False) -> None:
    fs = FuturesStore(MarketStore(data_dir / "market"))
    fs.write_bars("synthetic", "NQZ2026", "5m", _bars(), root="NQ", asset_class="future", series_kind="contract", contract="NQZ2026",
                  expiration="2026-12-18", synthetic=True, adjustment="none")
    if mym:
        fs.write_bars("synthetic", "MYMZ2026", "5m", _bars(px=44000.0), root="MYM", asset_class="future", series_kind="contract", contract="MYMZ2026",
                      expiration="2026-12-18", synthetic=True, adjustment="none")
    if daily:
        fs.write_bars("synthetic", "ES.c", "1d", _daily(), root="ES", asset_class="future", series_kind="provider_continuous", synthetic=True,
                      adjustment="unknown")


# ------------------------------------------------------------------ the page's "can / cannot" (items 146, 147, 153)
def test_the_page_never_promises_whole_day_studies_on_daily_series_that_futures_studies_refuse(client):
    c, d = client
    _store(d, daily=True)
    o = c.get("/api/futures/overview").json()
    assert not any("whole-day" in x for x in o["can"]), o["can"]
    assert any("daily" in x and "refuse" in x for x in o["cannot"]), o["cannot"]
    daily = next(s for s in o["series"] if s["res"] == "1d")
    assert daily["usable"].startswith("No") and "refuse daily bars" in daily["usable"]


def test_a_micro_with_its_own_stored_bars_is_not_said_to_be_priced_from_its_mini(client):
    c, d = client
    _store(d, mym=True)
    o = c.get("/api/futures/overview").json()
    micro = next(x for x in o["cannot"] if "larger contract" in x)
    assert "MYM (from YM)" not in micro and "MNQ (from NQ)" in micro and "MYM has bars of its own stored" in micro
    inst = {i["root"]: i for i in o["instruments"]}
    assert inst["MYM"]["priced_from"] is None and inst["MYM"]["own_bars_stored"] is True
    assert inst["MNQ"]["priced_from"] == "NQ" and inst["MNQ"]["own_bars_stored"] is False
    # and the store agrees: a plan for MYM reads MYM's own bars
    fs = FuturesStore(MarketStore(d / "market"))
    assert fs.choose("MYM", T.Series(), 5)["priced_from"] is None
    assert fs.choose("MNQ", T.Series(), 5)["priced_from"] == "NQ"


def test_how_much_history_is_stored_and_the_short_history_threshold_come_from_the_store_and_the_server(client):
    c, d = client
    _store(d)
    o = c.get("/api/futures/overview").json()
    assert SHORT_HISTORY_DATES == 250 and o["short_history_dates"] == 250 and W.SHORT_HISTORY == 250
    nq = next(s for s in o["series"] if s["series_id"] == "NQZ2026")
    assert o["longest_front_trade_dates"] == nq["front_trade_dates"]
    hist = next(x for x in o["cannot"] if x.startswith("multi-year intraday history across market regimes"))
    assert f"is {o['longest_front_trade_dates']} trade dates" in hist and "import" in hist
    assert not any("the free source gives months" in x for x in o["cannot"])  # the hand-written sentence is gone


# ------------------------------------------------------------------ the quality check of an import (items 149, 150, 152, 165)
def _info(series_id: str, res: str, kind: str = "contract", front_from: date | None = None) -> T.SeriesInfo:
    root = specs.parse_series(series_id)["root"]
    return T.SeriesInfo(provider="import", series_id=series_id, root=root, kind=kind, res=res, bar_seconds=T.BAR_SIZES[res], front_from=front_from)


def _frame(rows: list[tuple]) -> pl.DataFrame:
    f = pl.DataFrame([{"ts": t, "open": o, "high": h, "low": lo, "close": c, "volume": v} for t, o, h, lo, c, v in rows], schema=SCHEMA)
    from strata.futures import sessions
    return f.with_columns(sessions.trade_date_expr().alias("trade_date"))


def test_a_daily_import_is_told_before_storing_that_futures_studies_cannot_use_it():
    f = _frame([(datetime(2026, 10, 1, 21, tzinfo=timezone.utc) + timedelta(days=k), 6000.1, 6010.0, 5990.0, 6005.0, 10.0) for k in range(5)])
    rep = quality.report(f, _info("ES.c", "1d", "provider_continuous"), specs.get("ES"))
    assert rep["usable_for"][0].startswith("nothing yet") and "refuse daily bars" in rep["usable_for"][0]
    assert not any("whole-day studies" in u for u in rep["usable_for"])
    assert any("may hold another instrument" in w for w in rep["warnings"])  # every price off the grid says what it may mean


def test_future_dated_bars_negative_volume_and_a_reversed_usable_range_are_flagged_not_offered_as_usable():
    t = datetime(2026, 12, 1, 14, 30, tzinfo=timezone.utc)
    f = _frame([(t, 100.0, 101.0, 99.0, 100.5, -100.0), (t + timedelta(minutes=1), 100.0, 101.0, 99.0, 100.5, 5.0),
                (datetime(2030, 1, 1, 15, 0, tzinfo=timezone.utc), 100.0, 101.0, 99.0, 100.5, 5.0)])
    rep = quality.report(f, _info("NQH2031", "1m", front_from=date(2030, 12, 12)), specs.get("NQ"))
    assert rep["future_dated"] == 1 and any("dated after today" in w for w in rep["warnings"])
    assert rep["negative_volume"] == 1 and any("negative volume" in w for w in rep["warnings"])
    assert not any(" to " in u and "front-month part" in u for u in rep["usable_for"]), rep["usable_for"]
    assert rep["usable_for"][0].startswith("no front-month trade dates")
    # three bars cannot show the busiest hour: the time-zone check is not judged ("as expected" is said only when ok is true)
    assert rep["timezone_check"]["ok"] is None


def test_one_unexplained_weekday_is_said_in_the_singular():
    rows = []
    for day in (1, 3):  # 2 Dec 2026 (a Wednesday, not an NYSE holiday) has no bars
        t0 = datetime(2026, 12, day, 14, 30, tzinfo=timezone.utc)
        rows += [(t0 + timedelta(minutes=5 * i), 100.0, 100.25, 99.75, 100.0, 5.0) for i in range(70)]
    rep = quality.report(_frame(rows), _info("NQZ2026", "5m"), specs.get("NQ"))
    assert "1 weekday without bars that is not an NYSE holiday" in rep["warnings"]


# ------------------------------------------------------------------ import errors in words (items 148, 159)
def test_a_missing_contract_names_the_box_to_fill_with_the_chosen_instruments_example(tmp_path):
    p = tmp_path / "es.csv"
    p.write_text("time,open,high,low,close,volume\n2026-12-01 09:30,6000,6001,5999,6000.5,10\n2026-12-01 09:31,6000,6001,5999,6000.5,10\n")
    with pytest.raises(ValueError) as e:
        importers.import_file(FuturesStore(MarketStore(tmp_path / "m")), str(p), root="ES", kind="contract")
    msg = str(e.value)
    assert "`" not in msg and "Contract box" in msg and "ESZ2026" in msg and "NQ" not in msg and "continuous" in msg


def test_an_unreadable_time_is_quoted_with_its_row_not_the_first_value_of_the_file(tmp_path):
    p = tmp_path / "bad.csv"
    p.write_text("time,open,high,low,close,volume\n2026-12-01 09:30,100,101,99,100,1\n2026-12-01 09:31,100,101,99,100,1\n"
                 "2026-13-45 25:99,100,101,99,100,1\n")
    with pytest.raises(ValueError) as e:
        importers.import_file(FuturesStore(MarketStore(tmp_path / "m")), str(p), root="NQ", kind="contract", contract="NQZ2026")
    assert "2026-13-45 25:99" in str(e.value) and "row 3" in str(e.value) and "09:30" not in str(e.value).split("written like")[0]


# ------------------------------------------------------------------ loading the sample says what was loaded (item 157)
def test_loading_the_sample_returns_the_roots_of_the_datasets_it_wrote(client, monkeypatch):
    c, d = client
    folder = d / "imports" / "futures_sample"
    folder.mkdir(parents=True)
    (folder / "x.parquet").write_bytes(b"")

    class K:
        def __init__(self, sym): self.symbol, self.id = sym, f"synthetic/{sym}/futures/trade/5m/v1"

    from strata.futures import providers
    monkeypatch.setattr(providers, "ingest_scout_files", lambda fs, folder: [K("NQZ2026"), K("ESZ2026"), K("ES.c")])
    r = c.post("/api/futures/sample/load", json={"confirm": True}).json()
    assert r["roots"] == ["ES", "NQ"] and r["datasets_written"] == 3


# ------------------------------------------------------------------ an imported continuous file has its own id (items 154, 162)
def test_an_imported_continuous_file_is_stored_under_its_own_id_not_the_providers(client):
    c, d = client
    csv = "date,open,high,low,close,volume\n" + "".join(f"2026-10-{k:02d},6000,6010,5990,6005,10\n" for k in range(1, 9))
    pre = c.post("/api/futures/import/preview", files={"file": ("es.csv", csv.encode())},
                 data={"root": "ES", "kind": "provider_continuous", "tz": "America/New_York"}).json()
    assert pre["args"]["label"] == "import" and pre["quality"]["series"] == "ES.c.import"
    assert pre["quality"]["usable_for"][0].startswith("nothing yet")  # a daily file is told, before storing, that no question can use it
    done = c.post("/api/futures/import/commit", json={"token": pre["token"]}).json()
    assert "ES.c.import" in done["dataset"]


# ------------------------------------------------------------------ a plan's provider is honoured (triage A8, item 36)
def test_a_plan_naming_a_provider_reads_that_providers_bars_or_refuses_in_words(tmp_path):
    fs = FuturesStore(MarketStore(tmp_path / "market"))
    fs.write_bars("synthetic", "NQZ2026", "5m", _bars(), root="NQ", asset_class="future", series_kind="contract", contract="NQZ2026",
                  expiration="2026-12-18", synthetic=True, adjustment="none")
    fs.write_bars("import", "NQ.c.import", "5m", _bars(days=4), root="NQ", asset_class="future", series_kind="provider_continuous", adjustment="unknown")
    assert fs.choose("NQ", T.Series(provider="import"), 5)["id"] == "NQ.c.import"
    assert fs.choose("NQ", T.Series(), 5)["id"] == "NQZ2026"  # the automatic choice is unchanged
    with pytest.raises(LookupError, match="from provider 'cnbc'.*stored from other providers"):
        fs.choose("NQ", T.Series(provider="cnbc"), 5)


# ------------------------------------------------------------------ the cost rows add up (triage A7, items 219, 220)
def test_before_costs_less_commission_and_slippage_is_the_net_on_the_page_and_for_each_trade(client, monkeypatch):
    c, d = client
    rec = {"result_id": "abcdefabcdef", "asset_class": "future", "kind": "backtest", "status": "confirmed", "symbol": "MNQ",
           "figures": {"gross_pnl": -2670.0, "commission": 936.0, "slippage": 660.0, "net_pnl": -3606.0, "total_costs": 1596.0},
           "_trades": [{"id": 52, "trade_date": "2026-10-07", "side": "long", "entry_time": "2026-10-07T13:30:00Z", "exit_time": "2026-10-07T13:40:00Z",
                        "entry_price": 25000.0, "exit_price": 24990.0, "gross": -486.0, "commission": 14.4, "slippage": 12.0, "costs": 26.4, "pnl": -500.4}],
           "equity": [{"trade_date": "2026-10-07", "equity": 0, "realised": 0, "trades": 1}]}
    from strata.plan import library
    (d / "res").mkdir()
    (d / "res" / "abcdefabcdef.json").write_text(__import__("json").dumps(rec))
    monkeypatch.setattr(library, "results_dir", lambda: d / "res")
    page = c.get("/api/futures/results/abcdefabcdef").json()
    f = page["figures"]
    assert round(f["before_costs"] - f["commission"] - f["slippage"], 2) == f["net_pnl"]
    t = page["trades"][0]
    assert round(t["before_costs"] - t["costs"], 2) == t["pnl"]


def test_a_result_page_gets_the_short_history_threshold_from_the_server_not_a_number_written_in_the_page(client, monkeypatch):
    c, d = client
    rec = {"result_id": "bcdefabcdefa", "asset_class": "future", "kind": "study", "status": "confirmed", "symbol": "NQ",
           "trade_dates": {"in_period": 67, "used": 67}, "figures": {}, "_rows": []}
    from strata.plan import library
    (d / "res").mkdir()
    (d / "res" / "bcdefabcdefa.json").write_text(__import__("json").dumps(rec))
    monkeypatch.setattr(library, "results_dir", lambda: d / "res")
    s = c.get("/api/futures/results/bcdefabcdefa").json()["sample"]
    assert s["short_history"] is True and s["short_history_dates"] == SHORT_HISTORY_DATES == 250  # 67 dates: short under 250 (was 60)


def test_a_trade_row_carries_its_pacific_clock_beside_new_york_and_the_exchange():
    from zoneinfo import ZoneInfo
    row = W._trade_row({"id": 1, "trade_date": "2026-10-07", "side": "long", "entry_time": "2026-10-07T13:30:00Z", "exit_time": "2026-10-07T13:45:00Z",
                        "pnl": 1.0}, specs.get("NQ"), ZoneInfo("America/Chicago"))
    assert (row["entry_ny"][11:], row["entry_exchange"][11:], row["entry_pacific"][11:], row["exit_pacific"][11:]) == ("09:30", "08:30", "06:30", "06:45")
