"""V13 fixes (data-time-4, -5, -6): `strata import` / the import job (strata.data.importers.import_file).

-4: a minute file with pre-market and after-hours bars made the 19:59 price the official close and the daily record.
-5: a second option-quote file for a session replaced the first and the session was marked complete.
-6: micro- and nanosecond epoch stamps were read as milliseconds: junk year files, nothing readable, and a report of success.

Temporary stores; every price is SYNTHETIC."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import polars as pl
import pytest

from strata.core import calendar as cal
from strata.data.importers import import_file
from strata.data.store import MarketStore

D = date(2024, 3, 11)


def _minutes(first: str = "04:00", last: str = "19:59") -> pl.DataFrame:
    """Bars from `first` to `last` New York: 90 before the open, 100 in the session with a 101 close at 15:59, 110 after it."""
    o = datetime.combine(D, datetime.strptime(first, "%H:%M").time(), tzinfo=cal.ET)
    end = datetime.combine(D, datetime.strptime(last, "%H:%M").time(), tzinfo=cal.ET)
    rows, t = [], o
    while t <= end:
        hm = t.hour * 60 + t.minute
        p = 90.0 if hm < 570 else 110.0 if hm >= 960 else 101.0 if hm == 959 else 100.0
        rows.append({"ts": t.astimezone(timezone.utc), "open": p, "high": p, "low": p, "close": p, "volume": 1000.0})
        t += timedelta(minutes=1)
    return pl.DataFrame(rows)


def test_extended_hours_bars_are_left_out_and_the_daily_record_is_the_regular_session(tmp_path):
    st = MarketStore(tmp_path / "m")
    f = tmp_path / "x.parquet"
    _minutes().with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").dt.replace_time_zone(None)).write_parquet(f)  # New York wall clock
    rep = import_file(str(f), "underlying_minutes", "AUDX", store=st)
    assert rep["rows"] == 390 and rep["outside_session"] == 570 and "left out" in rep["note"]
    d = st.read_daily("AUDX").row(0, named=True)
    assert (d["open"], d["high"], d["low"], d["close"], d["volume"]) == (100.0, 101.0, 100.0, 101.0, 390000.0)
    assert st.official_closes("AUDX")["close"].to_list() == [101.0]
    b = st.read_best_bars("AUDX")
    assert b.height == 390 and b["open"][0] == 100.0


def test_a_partly_covered_session_gets_no_daily_bar_from_its_minutes(tmp_path):
    st = MarketStore(tmp_path / "m")
    f = tmp_path / "x.parquet"
    _minutes("09:30", "12:00").write_parquet(f)
    rep = import_file(str(f), "underlying_minutes", "AUDX", store=st)
    assert rep["rows"] == 151 and rep["sessions_without_daily_bar"] == [D.isoformat()]
    assert not st.has_daily("AUDX")


def test_a_second_quote_file_for_a_session_is_merged_with_the_first(tmp_path):
    st = MarketStore(tmp_path / "m")
    head = "quote_datetime,expiration,strike,option_type,bid,ask,underlying_last\n"
    (tmp_path / "c.csv").write_text(head + "2024-03-11 16:00:00,2024-03-15,500,C,5.0,5.2,500\n2024-03-11 16:00:00,2024-03-15,505,C,2.0,2.2,500\n")
    (tmp_path / "p.csv").write_text(head + "2024-03-11 16:00:00,2024-03-15,500,P,4.0,4.2,500\n2024-03-11 16:00:00,2024-03-15,495,P,2.0,2.2,500\n")
    import_file(str(tmp_path / "c.csv"), "option_quotes", "AUDX", store=st)
    import_file(str(tmp_path / "p.csv"), "option_quotes", "AUDX", store=st)
    day = st.read_option_day("AUDX", D)
    assert day.height == 4 and sorted(day["right"].to_list()) == ["C", "C", "P", "P"]
    key = st.datasets("AUDX", "options", "quote")[0]
    assert st.session_states(key)[D.isoformat()]["rows"] == 4


def test_an_intraday_quote_file_that_stops_at_noon_is_a_partial_session(tmp_path):
    st = MarketStore(tmp_path / "m")
    rows = ["quote_datetime,expiration,strike,option_type,bid,ask,underlying_last"]
    t = datetime(2024, 3, 11, 9, 30)
    while t <= datetime(2024, 3, 11, 12, 0):
        rows.append(f"{t:%Y-%m-%d %H:%M:%S},2024-03-15,500,C,5.0,5.2,500")
        t += timedelta(minutes=30)
    (tmp_path / "q.csv").write_text("\n".join(rows) + "\n")
    import_file(str(tmp_path / "q.csv"), "option_quotes", "AUDX", store=st)
    key = st.datasets("AUDX", "options", "quote")[0]
    assert st.session_states(key)[D.isoformat()]["status"] == "partial"


@pytest.mark.parametrize("unit,scale", [("s", 1), ("ms", 10**3), ("us", 10**6), ("ns", 10**9)])
def test_epoch_stamps_in_every_unit_are_read_as_what_they_are(tmp_path, unit, scale):
    st = MarketStore(tmp_path / "m")
    m = _minutes("09:30", "15:59")
    secs = m["ts"].dt.epoch("s")
    m.with_columns((secs * scale).alias("ts")).write_parquet(tmp_path / "x.parquet")
    rep = import_file(str(tmp_path / "x.parquet"), "underlying_minutes", "AUDY", store=st)
    b = st.read_minutes("AUDY")
    assert rep["rows"] == 390 and b.height == 390
    assert b["ts"][0] == datetime(2024, 3, 11, 13, 30, tzinfo=timezone.utc)
    files = sorted(p.name for p in (st.dataset_dir(st.datasets("AUDY", "underlying", res="1m")[0]) / "data").glob("*.parquet"))
    assert files == ["2024.parquet"]


def test_stamps_that_land_outside_any_plausible_year_are_refused_before_anything_is_written(tmp_path):
    st = MarketStore(tmp_path / "m")
    pl.DataFrame({"ts": [10**20 // 10**3, 10**20 // 10**3 + 60], "open": [1.0, 1.0], "high": [1.0, 1.0], "low": [1.0, 1.0], "close": [1.0, 1.0]}).write_parquet(tmp_path / "x.parquet")
    with pytest.raises(ValueError, match="outside the years 1980 to 2099"):
        import_file(str(tmp_path / "x.parquet"), "underlying_minutes", "AUDZ", store=st)
    assert st.datasets("AUDZ") == []
