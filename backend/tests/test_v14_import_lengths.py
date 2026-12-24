"""V14, fourth reading: what an import of price bars must never do. A file of 10-minute bars was stored as one-minute bars, so that the price at 10:05 was that of 10:10 in
results both calculations confirmed; and the tick "take out the 9 days of the earlier import first" took a daily file's 554 other days with them. INVENTED prices."""
from __future__ import annotations

import random
from datetime import date, timedelta

import polars as pl
import pytest

from strata.core import calendar as cal
from strata.data import bulk
from strata.data import importers as I
from strata.data import rows as R
from strata.data.store import MarketStore


@pytest.fixture
def store(tmp_path):
    return MarketStore(tmp_path / "market")


def bars(first: date, days: int, minutes: int, keep=lambda i: True, early: int = 0) -> pl.DataFrame:
    """`days` sessions of bars `minutes` long, from `early` minutes before the open; the price rises a cent a minute."""
    out = []
    for d in cal.trading_days(first, first + timedelta(days=3 * days + 10))[:days]:
        o, c = cal.session_bounds(d)
        t, k = o - timedelta(minutes=early), 0
        while t < c:
            if keep(k):
                p = 100 + (t - o).total_seconds() / 6000
                out.append((t.strftime("%Y-%m-%d %H:%M"), p, p + minutes / 100, p, p + minutes / 100, 100))
            t, k = t + timedelta(minutes=minutes), k + 1
    return pl.DataFrame(out, schema=["time", "open", "high", "low", "close", "volume"], orient="row")


def put(tmp_path, df: pl.DataFrame, name="bars.csv") -> str:
    df.write_csv(tmp_path / name)
    return str(tmp_path / name)


@pytest.mark.parametrize("minutes,res", [(1, "1m"), (5, "5m"), (15, "15m"), (30, "30m"), (60, "60m")])
def test_a_length_that_is_stored_is_told_with_bars_missing_and_hours_outside_the_session(tmp_path, minutes, res):
    f = put(tmp_path, bars(date(2026, 3, 2), 8, minutes, keep=lambda i: i % 5 != 3, early=120))
    assert I.read_file(f, "underlying_minutes", "SPY").res == res


@pytest.mark.parametrize("minutes", [2, 3, 10, 20, 120])
def test_a_length_that_is_not_stored_is_refused_and_nothing_changes(tmp_path, store, minutes):
    f = put(tmp_path, bars(date(2026, 3, 2), 8, minutes))
    with pytest.raises(ValueError, match=f"its bars are {minutes} minutes long. Strata stores bars of 1, 5, 15, 30 or 60 minutes: export it again in one of these lengths"):
        I.import_file(f, "underlying_minutes", "SPY", store=store)
    with pytest.raises(ValueError, match=f"its bars are {minutes} minutes long"):
        bulk.import_path(f, "SPY", store=store)
    assert store.datasets("SPY") == [] and "SPY" not in store.symbols()


def test_hourly_bars_that_begin_with_a_half_hour_are_not_half_hours(tmp_path):
    day = ["09:30", "10:00", "11:00", "12:00", "13:00", "14:00", "15:00"]
    df = pl.DataFrame([(f"{d} {t}", 1.0, 1.0, 1.0, 1.0, 1) for d in cal.trading_days(date(2026, 3, 2), date(2026, 3, 13)) for t in day], schema=["time", "open", "high", "low", "close", "volume"], orient="row")
    with pytest.raises(ValueError, match="its bars are not all equally long: most are 60 minutes apart and some 30 minutes"):
        I.read_file(put(tmp_path, df), "underlying_minutes", "SPY")


def test_a_thin_series_by_the_minute_stays_by_the_minute():
    rng = random.Random(4)
    stamps = [cal.session_bounds(d)[0] + timedelta(minutes=i) for d in cal.trading_days(date(2026, 3, 2), date(2026, 3, 31)) for i in range(390) if rng.random() < .1]
    assert R.bar_length(pl.Series(stamps)) == "1m"


def test_ticks_and_half_minutes_are_no_bars(tmp_path):
    opens = cal.session_bounds(date(2026, 3, 2))[0]
    with pytest.raises(ValueError, match="its rows are 30 seconds apart, and the shortest bar Strata stores is one minute"):
        R.bar_length(pl.Series([opens + timedelta(seconds=30 * i) for i in range(300)]))


def test_a_folder_with_two_lengths_of_one_symbol_keeps_them_apart(tmp_path, store):
    d = tmp_path / "in"
    d.mkdir()
    put(d, bars(date(2026, 3, 2), 3, 1), "a.csv")
    put(d, bars(date(2026, 3, 16), 3, 5), "b.csv")
    put(d, bars(date(2026, 3, 23), 3, 10), "c.csv")
    rep = bulk.import_path(str(d), "SPY", store=store)
    assert {k.res for k in store.datasets("SPY", "underlying")} >= {"1m", "5m"} and store.read_bars("SPY", "1m")["ts"].max().date() == date(2026, 3, 4)
    assert [x["file"].rsplit("/", 1)[-1] for x in rep["skipped"]] == ["c.csv"] and rep["skipped"][0]["reason"].endswith("in one of these lengths"), rep["skipped"]
    assert rep["last"] == "2026-03-18", "the days of the file that was not stored are not counted"


def folder(tmp_path, by_name: dict[str, pl.DataFrame]) -> str:
    (tmp_path / "in").mkdir()
    for name, df in by_name.items():
        put(tmp_path / "in", df, name)
    return str(tmp_path / "in")


def one_file_a_day(first: date, days: int, minutes: int) -> dict[str, pl.DataFrame]:
    return {f"{d}.csv": bars(d, 1, minutes) for d in cal.trading_days(first, first + timedelta(days=3 * days + 10))[:days]}


def test_hourly_files_by_day_with_a_shortened_day_leave_the_minutes_alone(tmp_path, store):
    """Fifth reading: the four hourly bars of 29 November 2024 were too few to tell their length, were taken for one-minute bars, and replaced its prices of 09:30, 10:30 ..."""
    I.import_file(put(tmp_path, bars(date(2024, 11, 25), 8, 1), "minutes.csv"), "underlying_minutes", "SPY", store=store)
    before = store.read_minutes("SPY")
    rep = bulk.import_path(folder(tmp_path, one_file_a_day(date(2024, 11, 25), 8, 60)), "SPY", store=store)
    assert rep["skipped"] == [] and list(rep["ranges"]) == ["SPY 60m bars"] and len(rep["files"]) == 8
    assert store.read_minutes("SPY").equals(before)
    assert store.read_bars("SPY", "60m").filter(pl.col("ts").dt.date() == date(2024, 11, 29)).height == 4


@pytest.mark.parametrize("minutes", [90, 120])
def test_files_by_day_of_a_length_that_is_not_stored_are_refused_one_by_one(tmp_path, store, minutes):
    with pytest.raises(ValueError, match=f"its bars are {minutes} minutes long"):
        bulk.import_path(folder(tmp_path, one_file_a_day(date(2024, 11, 25), 8, minutes)), "SPY", store=store)
    assert store.datasets("SPY") == []


def test_one_row_a_day_with_a_time_is_never_a_minute(tmp_path, store):
    """Fifth reading: such a file replaced the bar of 09:30 with the whole day's, so that the price at 09:31 was that of the close, and "confirmed"."""
    I.import_file(put(tmp_path, bars(date(2024, 11, 18), 9, 1), "minutes.csv"), "underlying_minutes", "SPY", store=store)
    before = store.read_minutes("SPY")
    days = bars(date(2024, 11, 18), 9, 390).filter(pl.col("time").str.ends_with("09:30"))
    path = folder(tmp_path, {"days.csv": days})
    with pytest.raises(ValueError, match="it has one row a day, so nothing in it tells how long its bars are. Daily prices are imported as a file by itself, under “Daily prices”"):
        bulk.import_path(path, "SPY", store=store)
    with pytest.raises(ValueError, match="Choose “Daily prices” for it"):
        I.import_file(path + "/days.csv", "underlying_minutes", "SPY", store=store)
    with pytest.raises(ValueError, match="it has one row a day"):
        I.import_file(put(tmp_path, days.head(1), "one.csv"), "underlying_minutes", "SPY", store=store)
    assert store.read_minutes("SPY").equals(before)
    assert I.import_file(path + "/days.csv", "underlying_daily", "QQQ", store=store) and store.read_daily("QQQ").height == 9, "the way on that the sentence names"


def test_a_file_with_a_few_rows_agrees_with_those_beside_it_or_is_left_out(tmp_path, store):
    at = lambda *t: bars(date(2026, 3, 9), 1, 1).filter(pl.col("time").str.slice(11).is_in(list(t)))  # noqa: E731
    path = folder(tmp_path, {**one_file_a_day(date(2026, 3, 2), 3, 1), "x1.csv": at("09:30", "10:30"), "x2.csv": at("09:30", "09:31", "09:36")})
    rep = bulk.import_path(path, "SPY", store=store)
    assert [(x["file"][-6:], x["reason"]) for x in rep["skipped"]] == [
        ("x1.csv", "it has too few rows to tell how long its bars are: they are 60 minutes apart, and the files beside it hold bars of 1 minute")]
    assert [k.res for k in store.datasets("SPY", "underlying") if k.res != "1d"] == ["1m"] and store.read_minutes("SPY").filter(pl.col("ts").dt.date() == date(2026, 3, 9)).height == 3
    assert rep["rows_in"] == sum(x["rows_in"] for x in rep["files"]) == 3 * 390 + 3


# ---------------------------------------------------------------------------- the tick that takes the earlier import out
def daily_file(tmp_path, a: date, b: date, base=300.0) -> str:
    return put(tmp_path, pl.DataFrame([(d.isoformat(), base + i, base + i + 1, base + i - 1, base + i + .5, 1000) for i, d in enumerate(cal.trading_days(a, b))],
                                      schema=["Date", "Open", "High", "Low", "Close", "Volume"], orient="row"), "daily.csv")


def test_taking_out_an_earlier_minute_file_leaves_the_daily_file_alone(tmp_path, store):
    I.import_file(daily_file(tmp_path, date(2024, 1, 2), date(2026, 3, 31)), "underlying_daily", "SPY", store=store)
    before = store.read_daily("SPY")
    f = put(tmp_path, bars(date(2026, 3, 2), 9, 1))
    I.import_file(f, "underlying_minutes", "SPY", store=store)
    assert I.look(f, "underlying_minutes", "SPY", store=store)["stored_before"]["days"] == 9, "what the page's tick names"
    later = put(tmp_path, bars(date(2026, 3, 16), 4, 1), "later.csv")
    rep = I.import_file(later, "underlying_minutes", "SPY", store=store, meta={"fresh": True})
    after = store.read_daily("SPY")
    gone = set(before["date"]) - set(after["date"])
    assert rep["replaced"] and gone == set(cal.trading_days(date(2026, 3, 2), date(2026, 3, 12))), "only the days those minutes made"
    far = pl.col("date") < date(2026, 3, 1)
    assert after.filter(far).equals(before.filter(far))
    assert set(store.read_minutes("SPY")["ts"].dt.date().unique()) == set(cal.trading_days(date(2026, 3, 16), date(2026, 3, 19)))


def test_a_day_with_minutes_has_a_daily_price_after_the_daily_file_is_taken_out(tmp_path, store):
    """Fifth reading: the daily file had replaced the prices the minutes had made; taken out, these days were left with minutes and without a daily price."""
    I.import_file(put(tmp_path, bars(date(2026, 3, 2), 5, 1)), "underlying_minutes", "SPY", store=store)
    made = store.read_daily("SPY")
    I.import_file(daily_file(tmp_path, date(2026, 3, 2), date(2026, 3, 13)), "underlying_daily", "SPY", store=store)
    assert not store.read_daily("SPY").filter(pl.col("date") <= date(2026, 3, 6)).equals(made)
    I.import_file(daily_file(tmp_path, date(2026, 3, 11), date(2026, 3, 13), base=500.0), "underlying_daily", "SPY", store=store, meta={"fresh": True})
    after = store.read_daily("SPY")
    assert after["date"].to_list() == [*made["date"].to_list(), date(2026, 3, 11), date(2026, 3, 12), date(2026, 3, 13)]
    assert after.filter(pl.col("date") <= date(2026, 3, 6)).select("open", "high", "low", "close").equals(made.select("open", "high", "low", "close"))


def test_taking_out_an_earlier_daily_file_leaves_the_days_the_minutes_made(tmp_path, store):
    I.import_file(put(tmp_path, bars(date(2026, 3, 2), 9, 1)), "underlying_minutes", "SPY", store=store)
    made = store.read_daily("SPY")
    f = daily_file(tmp_path, date(2025, 1, 2), date(2025, 1, 31))
    assert I.look(f, "underlying_daily", "SPY", store=store)["stored_before"] is None, "no file of daily prices was imported before"
    I.import_file(f, "underlying_daily", "SPY", store=store)
    assert I.look(f, "underlying_daily", "SPY", store=store)["stored_before"]["days"] == len(cal.trading_days(date(2025, 1, 2), date(2025, 1, 31)))
    I.import_file(daily_file(tmp_path, date(2025, 2, 3), date(2025, 2, 28)), "underlying_daily", "SPY", store=store, meta={"fresh": True})
    after = store.read_daily("SPY")
    assert after["date"].min() == date(2025, 2, 3) and after.filter(pl.col("date") > date(2026, 1, 1)).equals(made)
