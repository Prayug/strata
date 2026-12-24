"""V13 futures data (F1): specifications, the store, importing three file formats, the quality report, the providers' offline rule.
Every file and frame here is SYNTHETIC (hand-built), written to a temporary market folder."""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from strata.data.store import MarketStore
from strata.futures import importers, providers, quality, sessions as S, specs
from strata.futures import types as T
from strata.futures.store import FuturesStore, resample

NY = ZoneInfo("America/New_York")
NQ = T.BUILTIN_SPECS["NQ"]


@pytest.fixture()
def fs(tmp_path, monkeypatch):
    monkeypatch.setenv("STRATA_OFFLINE", "1")
    return FuturesStore(MarketStore(tmp_path / "market"))


def globex_minutes(days, bar_minutes=5, price=lambda i: 20000.0 + (i % 7) * 0.25):
    """SYNTHETIC bars over each trade date's whole Globex session, start-stamped, UTC."""
    rows, i = [], 0
    for d in days:
        t, end = S.day_span(d)[0], S.session_span(d)[1]
        while t < end:
            p = price(i)
            rows.append({"ts": t, "open": p, "high": p + 0.5, "low": p - 0.25, "close": p + 0.25, "volume": 10.0})
            t += timedelta(minutes=bar_minutes)
            i += 1
    return pl.DataFrame(rows)


# ------------------------------------------------------------------ specifications
def test_specs_contract_months_expirations_and_ticks():
    assert specs.contract_id("NQ", 2026, 12) == "NQZ2026"
    assert specs.from_two_digit("NQZ26", date(2026, 11, 1)) == "NQZ2026"
    assert specs.from_two_digit("MYMH27", date(2026, 12, 10)) == "MYMH2027"
    assert specs.expiration_date(NQ, 2026, 12) == date(2026, 12, 18)
    assert specs.expiration_date(NQ, 2026, 9) == date(2026, 9, 18)
    assert specs.front_span(NQ, "NQZ2026") == (date(2026, 9, 10), date(2026, 12, 9))
    assert [c for c, _ in specs.contracts_between(NQ, date(2026, 9, 1), date(2026, 12, 31))] == ["NQU2026", "NQZ2026", "NQH2027"]
    assert specs.round_to_tick(20000.125, 0.25) == 20000.25 and specs.round_to_tick(0.1 + 0.2, 0.1) == 0.3
    assert specs.round_to_tick(-1.125, 0.25) == -1.25  # halves away from zero
    assert specs.parse_series("NQ.c.firstrate") == {"root": "NQ", "kind": "provider_continuous", "month": None, "year": None, "label": "firstrate"}
    assert specs.parse_series("NQ.b")["kind"] == "built_continuous" and specs.parse_series("BTC.spot")["kind"] == "spot"
    with pytest.raises(ValueError):
        specs.parse_series("NQ=F")
    assert specs.asset_class("NQZ2026") == "future" and specs.asset_class("BTC") == "crypto" and specs.asset_class("MNQ") == "future"
    with pytest.raises(KeyError, match="known roots"):
        specs.get("ZZ")


def test_user_spec_is_saved_atomically_and_overrides_the_builtin(fs):
    specs.save_user_spec(fs.m, T.InstrumentSpec(root="NQ", name="E-mini Nasdaq-100", exchange="CME", multiplier=20.0, tick_size=0.25, commission_per_side=1.5))
    assert specs.get("NQ", fs.m).commission_per_side == 1.5 and specs.get("NQ", fs.m).source == "user"
    assert specs.get("NQ").commission_per_side == 2.25
    with pytest.raises(ValueError):
        specs.save_user_spec(fs.m, T.InstrumentSpec(root="XX", name="", exchange="", multiplier=0, tick_size=0.25))


# ------------------------------------------------------------------ the store
def test_write_and_load_round_trip_keeps_prices_and_sets_the_frame(fs):
    days = [date(2026, 10, 5), date(2026, 10, 6)]
    df = globex_minutes(days)
    key = fs.write_bars("synthetic", "NQZ2026", "5m", df, synthetic=True)
    assert key.id == "synthetic/NQZ2026/futures/trade/5m/v1"
    assert (fs.m.dataset_dir(key) / "data" / "2026.parquet").exists() and fs.m.head(key).get("version")
    frame, info = fs.load(T.SeriesRef("synthetic", "NQZ2026"), "5m")
    assert dict(frame.schema) == T.FRAME_SCHEMA and frame.height == df.height == 2 * 276
    assert info.kind == "contract" and info.contract == "NQZ2026" and info.expiration == date(2026, 12, 18) and info.front_from == date(2026, 9, 10)
    assert frame["open"].to_list() == df["open"].to_list() and set(frame["trade_date"]) == set(days)
    assert fs.series("NQ")[0]["trade_dates"] == 2
    # a second write of the same timestamps replaces them (last wins) and adds nothing
    fs.write_bars("synthetic", "NQZ2026", "5m", df.with_columns(pl.col("close") + 1))
    again, _ = fs.load(T.SeriesRef("synthetic", "NQZ2026"), "5m", start=date(2026, 10, 6))
    assert again.height == 276 and again["close"][0] == df["close"][276] + 1
    # the market store's option side does not see a futures dataset as an underlying
    assert fs.m.datasets(dtype="underlying") == []


def test_end_stamped_bars_are_turned_into_start_stamps(fs):
    df = globex_minutes([date(2026, 10, 6)])
    fs.write_bars("synthetic", "NQZ2026", "5m", df.with_columns(pl.col("ts") + pl.duration(minutes=5)), source_stamp="end")
    frame, _ = fs.load(T.SeriesRef("synthetic", "NQZ2026"), "5m")
    assert frame["ts"][0] == S.day_span(date(2026, 10, 6))[0]


def test_provider_continuous_series_is_stored_as_such_and_its_roll_jump_is_flagged(fs):
    # SYNTHETIC: a provider-rolled 60-minute series with a 300-point jump at the first bar of Monday 2026-09-14
    days = [d for d in (date(2026, 7, 20) + timedelta(n) for n in range(80)) if d.weekday() < 5]
    jump = date(2026, 9, 14)
    df = globex_minutes(days, 60, price=lambda i: 20000.0 + (i % 3) * 0.25)
    td = df.select(S.trade_date_expr("ts"))["ts"]
    df = df.with_columns([pl.when(td >= jump).then(pl.col(c) + 300.0).otherwise(pl.col(c)).alias(c) for c in ("open", "high", "low", "close")])
    key = fs.write_bars("synthetic", "NQ.c", "60m", df)
    d = fs.m.descriptor(key)
    assert d["series_kind"] == "provider_continuous" and d["rolls"] == "detected" and d["adjustment"] == "unknown"
    frame, info = fs.load(T.SeriesRef("synthetic", "NQ.c"), "60m")
    assert info.kind == "provider_continuous" and info.contract is None and frame["contract"].null_count() == frame.height
    assert any("contract of each bar is not known" in x for x in info.limitations)
    assert frame.filter(pl.col("trade_date") < jump)["segment"].max() < frame.filter(pl.col("trade_date") >= jump)["segment"].min()
    rep = quality.report_dataset(fs, key)
    assert [r["how"] for r in rep["rolls"] if r["trade_date"] == "2026-09-14"] == ["detected"]
    assert any("located by the size of the price jump" in w for w in rep["warnings"])  # fix4: the roll warning in plain words
    # the jump is in the stored prices, not smoothed
    assert frame.filter(pl.col("trade_date") == jump)["open"][0] - frame.filter(pl.col("trade_date") < jump)["close"][-1] > 290


def test_resample_never_crosses_a_trade_date_or_a_segment(fs):
    df = globex_minutes([date(2026, 10, 5), date(2026, 10, 6)], 5)
    fs.write_bars("synthetic", "NQZ2026", "5m", df)
    frame, info = fs.load(T.SeriesRef("synthetic", "NQZ2026"), "5m")
    cut = S.day_span(date(2026, 10, 6))[0] + timedelta(minutes=10)  # a SYNTHETIC segment change inside the first hour of the 6th
    frame = frame.with_columns(pl.when(pl.col("ts") >= cut).then(1).otherwise(0).cast(pl.Int32).alias("segment"))
    out, oi = resample(frame, info, 3600)
    assert oi.res == "60m" and dict(out.drop("opens").schema) == T.FRAME_SCHEMA
    first_hour = out.filter(pl.col("trade_date") == date(2026, 10, 6)).head(2)
    assert first_hour["ts"].to_list() == [S.day_span(date(2026, 10, 6))[0]] * 2 and first_hour["segment"].to_list() == [0, 1]
    assert first_hour["opens"].to_list() == [S.day_span(date(2026, 10, 6))[0], cut]  # V14: the part after the change has its first price ten minutes into the hour
    assert out.group_by(["trade_date", "segment", "ts"]).len()["len"].max() == 1
    with pytest.raises(ValueError):
        resample(frame, info, 420)


def test_micro_without_bars_is_priced_from_its_mini_and_says_so(fs):
    fs.write_bars("synthetic", "NQZ2026", "5m", globex_minutes([date(2026, 10, 5), date(2026, 10, 6)]))
    ch = fs.choose("MNQ", T.Series(), 15)
    assert ch["id"] == "NQZ2026" and ch["priced_from"] == "NQ"
    frame, info, spec = fs.load_plan("MNQ", T.Series(), 15, T.Period())
    assert spec.root == "MNQ" and spec.multiplier == 2.0 and info.priced_from == "NQ" and info.res == "15m"
    assert any("priced from NQ bars" in x for x in info.limitations)
    with pytest.raises(LookupError):
        fs.choose("ES", T.Series(), 5)


# ------------------------------------------------------------------ importing three formats
def test_import_generic_csv_with_one_timestamp_column(fs, tmp_path):
    df = globex_minutes([date(2026, 10, 5)], 5)
    p = tmp_path / "nq.csv"
    df.with_columns(pl.col("ts").dt.strftime("%Y-%m-%d %H:%M:%S").alias("Timestamp")).select(
        "Timestamp", pl.col("open").alias("Open"), pl.col("high").alias("High"), pl.col("low").alias("Low"), pl.col("close").alias("Last"), pl.col("volume").alias("Vol")).write_csv(p)
    out = importers.import_file(fs, str(p), "NQ", "contract", contract="NQZ26")
    assert out["dataset"] == "import/NQZ2026/futures/trade/5m/v1" and out["bars"] == 276
    assert out["quality"]["bars"] == 276 and out["quality"]["bad_bars"]["count"] == 0


def test_import_separate_date_and_time_columns_in_exchange_time_with_duplicates_and_missing_bars(fs, tmp_path):
    df = globex_minutes([date(2026, 3, 9)], 1)  # the first trade date of US summer time; Chicago is CME's own zone
    df = df.filter(~pl.col("ts").is_between(datetime(2026, 3, 9, 14, 0, tzinfo=timezone.utc), datetime(2026, 3, 9, 14, 9, tzinfo=timezone.utc)))  # 10 bars missing
    df = pl.concat([df, df.slice(100, 3)])  # 3 duplicated rows
    loc = pl.col("ts").dt.convert_time_zone("America/Chicago")
    p = tmp_path / "nq_ct.csv"
    df.select(loc.dt.strftime("%m/%d/%Y").alias("Date"), loc.dt.strftime("%H:%M").alias("Time"), pl.col("open").alias("Open"), pl.col("high").alias("High"),
              pl.col("low").alias("Low"), pl.col("close").alias("Close"), pl.col("volume").alias("Volume")).write_csv(p)
    out = importers.import_file(fs, str(p), "NQ", "contract", contract="NQZ2026", tz="America/Chicago")
    q = out["quality"]
    assert out["bars"] == 1380 - 10 and q["duplicates_dropped"] == 3
    assert q["gaps_inside_sessions"]["count"] == 1 and q["gaps_inside_sessions"]["largest_bars"] == 10 and q["missing_bars_inside_sessions"] == 10
    frame, _ = fs.load(T.SeriesRef("import", "NQZ2026"), "1m")
    assert frame["ts"][0] == datetime(2026, 3, 8, 22, 0, tzinfo=timezone.utc)  # Sunday 17:00 Chicago = 18:00 New York (EDT) = 22:00 UTC
    assert frame["trade_date"][0] == date(2026, 3, 9) and q["in_break"] == 0 and q["outside_week"] == 0


def test_import_parquet_continuous_with_a_label(fs, tmp_path):
    df = globex_minutes([date(2026, 10, 5), date(2026, 10, 6)], 60)
    p = tmp_path / "vendor.parquet"
    df.write_parquet(p)
    out = importers.import_file(fs, str(p), "NQ", "provider_continuous", label="vendor")
    assert out["dataset"] == "import/NQ.c.vendor/futures/trade/60m/v1" and out["bars"] == 46
    assert fs.m.descriptor(fs.m.datasets(sym="NQ.c.vendor")[0])["series_kind"] == "provider_continuous"


def test_import_refuses_what_it_cannot_honour(fs, tmp_path):
    p = tmp_path / "x.csv"
    pl.DataFrame({"Timestamp": ["2026-10-05 13:00:00"], "Open": [1.0]}).write_csv(p)
    with pytest.raises(ValueError, match="built series"):
        importers.import_file(fs, str(p), "NQ", "built_continuous")
    with pytest.raises(ValueError, match="the Contract box must name it"):  # fix4 F-148: the box is named in words
        importers.import_file(fs, str(p), "NQ", "contract")
    with pytest.raises(ValueError, match="no high, low, close"):
        importers.import_file(fs, str(p), "NQ", "contract", contract="NQZ2026")


# ------------------------------------------------------------------ the quality report counts, never repairs
def test_quality_report_counts_bad_bars_breaks_weekend_and_off_tick():
    days = [date(2026, 10, 5)]
    df = globex_minutes(days, 5)
    extra = pl.DataFrame([
        {"ts": datetime(2026, 10, 5, 17, 30, tzinfo=NY).astimezone(timezone.utc), "open": 20000.0, "high": 20000.0, "low": 20000.0, "close": 20000.0, "volume": 1.0},  # in the break
        {"ts": datetime(2026, 10, 10, 12, 0, tzinfo=NY).astimezone(timezone.utc), "open": 20000.1, "high": 19999.0, "low": 20001.0, "close": 20000.0, "volume": 1.0},  # Saturday, high < low, off tick
    ])
    info = T.SeriesInfo(provider="synthetic", series_id="NQZ2026", root="NQ", kind="contract", res="5m", bar_seconds=300, contract="NQZ2026",
                        front_from=date(2026, 9, 10), synthetic=True)
    from strata.futures.store import to_frame
    frame = to_frame(pl.concat([df, extra]), info)
    q = quality.report(frame, info, NQ)
    assert q["in_break"] == 1 and q["outside_week"] == 1 and q["bad_bars"]["count"] == 1 and q["off_tick"]["count"] == 1
    assert frame.height == 278  # nothing removed
    assert q["timezone_check"]["busiest_ny_hour"] is not None and q["back_month_share"] == 0.0


def test_scout_style_files_are_normalised_strays_dropped_and_sentinels_removed(fs, tmp_path):
    folder = tmp_path / "raw"
    folder.mkdir()
    df = globex_minutes([date(2026, 10, 5)], 1)
    stray = pl.DataFrame([{"ts": datetime(2026, 10, 10, 12, 0, tzinfo=NY).astimezone(timezone.utc), "open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 1.0}])
    pl.concat([df, stray]).with_columns(pl.lit("NQ_cnbc_front").alias("symbol"), pl.lit("1m").alias("interval"), pl.lit("cnbc").alias("provider")).write_parquet(folder / "NQ_cnbc_front_1m_cnbc.parquet")
    daily = pl.DataFrame({"ts": [datetime(2026, 10, 5, 0, 0, tzinfo=NY).astimezone(timezone.utc), datetime(2026, 10, 6, 0, 0, tzinfo=NY).astimezone(timezone.utc)],
                          "open": [-9999401.0, 20000.0], "high": [-9999401.0, 20010.0], "low": [-9999401.0, 19990.0], "close": [-9999401.0, 20005.0], "volume": [0.0, 5.0]})
    daily.write_parquet(folder / "NQ_cnbc_front_1d_cnbc.parquet")
    keys = providers.ingest_scout_files(fs, folder)
    assert sorted(k.id for k in keys) == ["cnbc/NQ.c/futures/trade/1d/v1", "cnbc/NQZ2026/futures/trade/1m/v1"]
    assert fs.m.descriptor(keys[1] if keys[1].res == "1m" else keys[0])["dropped_outside_hours"] == 1
    frame, info = fs.load(T.SeriesRef("cnbc", "NQ.c"), "1d")
    assert frame.height == 1 and frame["trade_date"][0] == date(2026, 10, 6) and info.daily_basis == "unknown" and info.kind == "provider_continuous"


def test_providers_make_no_request_when_offline(monkeypatch):
    monkeypatch.setenv("STRATA_OFFLINE", "1")
    # V13 integration: CNBC is never fetched, offline or not (its terms forbid automated collection); see the test below
    with pytest.raises(providers.ProviderError, match="terms forbid automated collection"):
        providers.CnbcFutures().fetch("NQ", "5m", date(2026, 12, 1), date(2026, 12, 2))
    with pytest.raises(providers.ProviderError, match="offline mode"):  # V14: a sentence, not the name of a variable
        providers.CoinbaseSpot().fetch("BTC", "1m", date(2026, 12, 1), date(2026, 12, 1))


def test_cnbc_answer_is_parsed_and_its_contract_read_from_the_company_name_but_cnbc_is_never_fetched(monkeypatch, tmp_path):
    # SYNTHETIC answer in the shape CNBC gave on 2026-12-11: the front alias carries a numeric symbol, the month is in companyName
    def bar(ms, p):
        return {"open": f"{p:.4f}", "high": f"{p + 1:.4f}", "low": f"{p - 1:.4f}", "close": f"{p:.4f}", "volume": 5, "tradeTime": "x", "tradeTimeinMills": ms}
    t0 = int(datetime(2026, 12, 1, 14, 30, tzinfo=timezone.utc).timestamp() * 1000)
    answer = {"barData": {"priceBars": [bar(t0, 20000.0), bar(t0 + 300_000, 20001.0)], "symbol": "49020645", "companyName": "NASDAQ 100 Fut (Dec'26)"}}
    assert providers.CnbcFutures.contract_named(answer["barData"], "NQ") == "NQZ26"
    df = providers.CnbcFutures.parse(answer)
    assert df["ts"].to_list() == [datetime(2026, 12, 1, 14, 30, tzinfo=timezone.utc), datetime(2026, 12, 1, 14, 35, tzinfo=timezone.utc)] and df["open"][1] == 20001.0
    # V13 integration: the product does not fetch from CNBC's chart back end by itself (its terms forbid automated collection); the
    # stored sample came in once as files. Neither fetch nor ingest may open a connection, even with STRATA_OFFLINE unset.
    monkeypatch.delenv("STRATA_OFFLINE", raising=False)
    import socket

    def no_network(*a, **k):
        raise AssertionError("a network connection was attempted")
    monkeypatch.setattr(socket.socket, "connect", no_network)
    src = providers.CnbcFutures()
    with pytest.raises(providers.ProviderError, match="does not fetch from CNBC"):
        src.fetch("NQ", "5m", date(2026, 12, 1), date(2026, 12, 1))
    fs = FuturesStore(MarketStore(tmp_path / "market"))
    with pytest.raises(providers.ProviderError, match="does not fetch from CNBC"):
        src.ingest(fs, "NQ", "5m", date(2026, 12, 1), date(2026, 12, 1))
