"""V13 U3: the routes of the futures pages (strata/api/futures_api.py over strata/futures/web.py).

Every bar here is SYNTHETIC (built in the test: a slow zig-zag), not market data; the data folder is a temporary one."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import polars as pl
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from strata import config
from strata.api.futures_api import router
from strata.data.store import MarketStore
from strata.futures import tools
from strata.futures import web as W
from strata.futures.store import FuturesStore


def _bars(days: int = 12, start: datetime = datetime(2026, 11, 29, 23, 0, tzinfo=timezone.utc)) -> pl.DataFrame:
    """SYNTHETIC 5-minute bars, 18:00 to 17:00 New York (EST), a zig-zag so that stops and targets are reached."""
    rows, px = [], 21000.0
    for d in range(days):
        t0 = start + timedelta(days=d)
        if t0.weekday() in (4, 5):  # no session opens Friday or Saturday evening
            continue
        for i in range(276):
            step = 6.0 if (i // 12) % 2 == 0 else -5.0
            o = px
            px = round((px + step) * 4) / 4
            rows.append({"ts": t0 + timedelta(minutes=5 * i), "open": o, "high": max(o, px) + 1.0, "low": min(o, px) - 1.0, "close": px, "volume": 100.0})
    return pl.DataFrame(rows, schema={"ts": pl.Datetime("us", "UTC"), "open": pl.Float64, "high": pl.Float64, "low": pl.Float64, "close": pl.Float64,
                                      "volume": pl.Float64})


@pytest.fixture()
def data_dir(tmp_path):
    before = config.get_settings().data_dir
    config.override_settings(data_dir=tmp_path)
    W._quality_cache.clear()
    yield tmp_path
    config.override_settings(data_dir=before)
    W._quality_cache.clear()


@pytest.fixture()
def client(data_dir):
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def _store_synthetic(data_dir: Path) -> MarketStore:
    m = MarketStore(data_dir / "market")
    FuturesStore(m).write_bars("synthetic", "NQZ2026", "5m", _bars(), root="NQ", asset_class="future", series_kind="contract", contract="NQZ2026",
                               expiration="2026-12-18", synthetic=True, adjustment="none")
    return m


BT = {"kind": "futures_backtest", "symbol": "NQ", "bar_minutes": 5, "period": {"start": "2026-11-30"},
      "entry": {"type": "at_time", "at": {"clock": "06:30", "zone": "America/Los_Angeles"}}, "direction": "random", "seed": 1,
      "exits": {"stop": 20, "targets": [{"distance": 40}], "flat_at": "16:00"}, "size": {"contracts": 1}}
ST = {"kind": "futures_study", "symbol": "NQ", "bar_minutes": 5, "period": {"start": "2026-11-30"},
      "measure": {"type": "first_passage", "entries": {"type": "every", "minutes": 30, "window": "london"}, "target": 50, "stop": 25, "side": "both"}}


# ------------------------------------------------------------------ /futures
def test_overview_with_nothing_stored_lists_the_eight_contracts_and_says_nothing_is_loaded(client):
    o = client.get("/api/futures/overview").json()
    assert o["loaded"] is False and o["series"] == [] and o["can"] == []
    assert {i["root"] for i in o["instruments"]} == {"NQ", "MNQ", "ES", "MES", "RTY", "M2K", "YM", "MYM"}
    nq = next(i for i in o["instruments"] if i["root"] == "NQ")
    assert (nq["point_value"], nq["tick_size"], nq["tick_value"], nq["exchange_zone"]) == (20.0, 0.25, 5.0, "America/Chicago")
    assert next(i for i in o["instruments"] if i["root"] == "MNQ")["mini"] == "NQ"
    assert {s["key"] for s in o["sessions"]} >= {"asia", "london", "ny_morning", "ny_afternoon", "rth"}
    assert o["sample"]["present"] is False and o["cannot"]


def test_overview_after_storing_bars_counts_front_month_trade_dates(client, data_dir):
    _store_synthetic(data_dir)
    o = client.get("/api/futures/overview").json()
    assert o["loaded"] is True
    s = next(r for r in o["series"] if r["series_id"] == "NQZ2026")
    assert s["provider"] == "synthetic" and s["synthetic"] is True and s["res"] == "5m"
    assert s["front_from"] and s["front_trade_dates"] == s["trade_dates"]  # every synthetic bar is after the front-month date
    assert isinstance(s["warnings"], list) and s["usable_for"]
    assert any("NQ" in c for c in o["can"])


def test_loading_the_sample_needs_an_explicit_confirmation(client, data_dir):
    r = client.post("/api/futures/sample/load", json={})
    assert r.status_code == 400 and "confirmation" in r.json()["detail"]
    r = client.post("/api/futures/sample/load", json={"confirm": True})
    assert r.status_code == 404 and "no sample" in r.json()["detail"].lower()


def test_loading_the_sample_adds_its_datasets_and_leaves_other_data_alone(client, data_dir):
    m = _store_synthetic(data_dir)
    before = {k.id for k in FuturesStore(m).keys()}
    folder = data_dir / "imports" / "futures_sample"
    folder.mkdir(parents=True)
    _bars(start=datetime(2026, 12, 6, 23, 0, tzinfo=timezone.utc), days=4).write_parquet(folder / "ES_cnbc_front_5m_cnbc.parquet")  # SYNTHETIC
    assert client.get("/api/futures/overview").json()["sample"]["present"] is True
    r = client.post("/api/futures/sample/load", json={"confirm": True})
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["datasets_written"] == 1 and got["new"] == 1
    after = {k.id for k in FuturesStore(MarketStore(data_dir / "market")).keys()}
    assert before < after and len(after - before) == 1
    assert next(iter(after - before)).startswith("cnbc/ESZ2026/")


# ------------------------------------------------------------------ importing a file
def _csv(tmp: Path, *, drop_close: bool = False) -> bytes:
    df = _bars(days=5)
    df = df.with_columns(pl.col("ts").dt.convert_time_zone("America/Chicago").dt.strftime("%Y-%m-%d %H:%M").alias("Timestamp")).drop("ts")
    if drop_close:
        df = df.drop("close")
    p = tmp / "x.csv"
    df.select([c for c in ("Timestamp", "open", "high", "low", "close", "volume") if c in df.columns]).write_csv(p)
    return p.read_bytes()


def test_import_preview_stores_nothing_and_commit_stores_what_was_previewed(client, data_dir, tmp_path):
    form = {"root": "NQ", "kind": "contract", "contract": "NQZ26", "tz": "America/Chicago", "stamp": "start"}
    r = client.post("/api/futures/import/preview", data=form, files={"file": ("nq.csv", _csv(tmp_path), "text/csv")})
    assert r.status_code == 200, r.text
    pre = r.json()
    assert pre["committed"] is False and pre["bars"] > 0 and pre["quality"]["series"] == "NQZ2026"
    assert pre["quality"]["timezone_check"]["busiest_ny_hour"] is not None
    assert FuturesStore(MarketStore(data_dir / "market")).keys() == []  # the preview wrote into a throwaway store
    r = client.post("/api/futures/import/commit", json={"token": pre["token"]})
    assert r.status_code == 200, r.text
    done = r.json()
    assert done["committed"] is True and done["bars"] == pre["bars"] and done["dataset"].startswith("import/NQZ2026/")
    assert client.post("/api/futures/import/commit", json={"token": pre["token"]}).status_code == 404  # used once


def test_import_refuses_what_it_cannot_read_in_words(client, tmp_path):
    form = {"root": "NQ", "kind": "contract", "contract": "NQZ2026", "tz": "America/Chicago"}
    r = client.post("/api/futures/import/preview", data=form, files={"file": ("nq.csv", _csv(tmp_path, drop_close=True), "text/csv")})
    assert r.status_code == 422 and "close" in r.json()["detail"]
    r = client.post("/api/futures/import/preview", data=form, files={"file": ("nq.xlsx", b"PK", "application/octet-stream")})
    assert r.status_code == 422 and "CSV or Parquet" in r.json()["detail"]
    r = client.post("/api/futures/import/preview", data={**form, "root": "ZZZ"}, files={"file": ("nq.csv", b"a,b\n1,2\n", "text/csv")})
    assert r.status_code == 422
    r = client.post("/api/futures/import/preview", data={**form, "tz": "Mars/Base"}, files={"file": ("nq.csv", b"a,b\n1,2\n", "text/csv")})
    assert r.status_code == 422 and "time zone" in r.json()["detail"]
    assert client.post("/api/futures/import/commit", json={"token": "../../etc"}).status_code == 422


# ------------------------------------------------------------------ one stored result
def _run(data_dir: Path, plan: dict) -> str:
    m = _store_synthetic(data_dir)
    out = tools.run(plan, m, data_dir / "plan_results", question="synthetic test")
    assert "error" not in out, out
    return out["record"]["result_id"]


def test_backtest_page_gives_trades_in_both_zones_and_groups_that_add_up(client, data_dir):
    rid = _run(data_dir, BT)
    r = client.get(f"/api/futures/results/{rid}")
    assert r.status_code == 200, r.text
    v = r.json()
    assert v["kind"] == "backtest" and v["status"] == "confirmed" and v["exchange_zone"] == "America/Chicago"
    t = v["trades"][0]
    assert t["entry_ny"].endswith("09:30") and t["entry_exchange"].endswith("08:30")  # 06:30 Los Angeles
    assert t["session"] == "ny_morning" and t["ticks"] == pytest.approx(t["points"] / 0.25)
    n = v["figures"]["trades"]
    assert sum(g["trades"] for g in v["by_weekday"]) == n == sum(g["trades"] for g in v["by_session"])
    assert sum(g["net_pnl"] for g in v["by_weekday"]) == pytest.approx(v["figures"]["net_pnl"], abs=0.02)
    assert v["sample"]["short_history"] is True  # under 60 trade dates
    assert v["equity"] and v["bounds"] is not None


def test_study_page_gives_left_out_counts_rows_and_intervals(client, data_dir):
    rid = _run(data_dir, ST)
    v = client.get(f"/api/futures/results/{rid}").json()
    assert v["kind"] == "study" and v["measure"] == "first_passage"
    assert v["rows_total"] == len(v["rows"]) > 0 and "trade_date" in v["rows"][0]
    assert isinstance(v["left_out"], dict) and isinstance(v["left_out_examples"], dict)
    assert v["baseline"]["break_even_percent"] == pytest.approx(100 * 25 / 75)


def test_bars_route_gives_the_trade_dates_candles(client, data_dir):
    rid = _run(data_dir, BT)
    v = client.get(f"/api/futures/results/{rid}/bars", params={"date": "2026-12-01"}).json()
    assert v["series"] == "NQZ2026" and v["bar_minutes"] == 5 and len(v["bars"]) == 276
    assert len(v["bars"][0]) == 6 and isinstance(v["bars"][0][0], int)
    assert client.get(f"/api/futures/results/{rid}/bars", params={"date": "Dec 1"}).status_code == 422


def test_unknown_or_non_futures_results_are_404(client, data_dir):
    assert client.get("/api/futures/results/zzz").status_code == 404
    assert client.get("/api/futures/results/0123456789ab").status_code == 404
    d = data_dir / "plan_results"
    d.mkdir(parents=True, exist_ok=True)
    (d / "aaaaaaaaaaaa.json").write_text(json.dumps({"result_id": "aaaaaaaaaaaa", "kind": "study", "status": "confirmed"}))
    r = client.get("/api/futures/results/aaaaaaaaaaaa")
    assert r.status_code == 404 and "not a futures result" in r.json()["detail"]


def test_a_withheld_result_has_no_figures_and_no_numbered_notes(client, data_dir):
    d = data_dir / "plan_results"
    d.mkdir(parents=True, exist_ok=True)
    rec = {"result_id": "bbbbbbbbbbbb", "kind": "backtest", "asset_class": "future", "status": "withheld", "symbol": "NQ",
           "notes": ["Data: NQZ2026 5m bars", "Only 12 trades", "fills are bar-based"], "figures": None, "_trades": [{"id": 1}],
           "unconfirmed": {"net_pnl": -5}, "check": {"agree": False, "method": "twice", "differences_total": 3}}
    (d / "bbbbbbbbbbbb.json").write_text(json.dumps(rec))
    v = client.get("/api/futures/results/bbbbbbbbbbbb").json()
    assert v["status"] == "withheld" and "trades" not in v and v.get("figures") is None and "unconfirmed" not in v
    assert v["notes"] == ["Data: NQZ2026 5m bars", "fills are bar-based"]
