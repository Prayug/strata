"""V11: the first calculation of a price-history plan (strata.plan.study), on a tiny store whose answers are worked out by
hand below from docs/PLAN_CALCULATION.md.

The store (symbol SPY; minute bars are sparse: only the minutes listed exist):

  i  date        kind                       daily o / h / l / c              session open / high / low / close
  0  2015-12-30  daily only (Wed)           200 / 202 / 199 / 201            200 / 202 / 199 / 201
  1  2015-12-31  daily only (Thu)           201 / 201.5 / 198 / 199          201 / 201.5 / 198 / 199
  2  2024-11-26  whole (Tue)                100 / 103 / 98 / 101.5           100.10 / 102.00 / 99.00 / 101.5
  3  2024-11-27  bars stop 15:00: NOT whole 101 / 104 / 100 / 103            101 / 104 / 100 / 103      (daily record)
  4  2024-11-29  early close (13:00), whole 103.5 / 105 / 103 / 104.0        103.6 / 104.6 / 103.4 / 104.0
  5  2025-03-07  whole (Fri)                280 / 282 / 279 / float32(280.68) 280.00 / 280.68 / 279.80 / 280.68
  6  2025-03-10  whole (Mon), NY on EDT     281 / 283 / 280 / 282            281.0 / 282.6 / 279.9 / 282
  7  2025-03-11  whole (Tue)                282 / 284 / 281 / 283.5          282.0 / 283.6 / 281.0 / 283.5

VIX closes: 2015-12-30 18, 2015-12-31 31, 2024-11-26 35, (none on 2024-11-27), 2024-11-28 50 (a holiday row, never
used), 2024-11-29 14, 2025-03-07 25, 2025-03-10 32, 2025-03-11 27.
"""
from __future__ import annotations

from datetime import date, datetime, timezone

import numpy as np
import polars as pl
import pytest

from strata.core import calendar as cal
from strata.plan import schema as S
from strata.plan import study
from strata.plan.validate import minute_on
from tests.helpers import make_store

D = [date(2015, 12, 30), date(2015, 12, 31), date(2024, 11, 26), date(2024, 11, 27), date(2024, 11, 29),
     date(2025, 3, 7), date(2025, 3, 10), date(2025, 3, 11)]
ISO = [d.isoformat() for d in D]
F32 = float(np.float32(280.68))  # 280.67999267578125: the daily record is single precision

DAILY = {  # date: open, high, low, close, volume
    D[0]: (200, 202, 199, 201, 1e6), D[1]: (201, 201.5, 198, 199, 1e6), D[2]: (100, 103, 98, 101.5, 1e6),
    D[3]: (101, 104, 100, 103, 1e6), D[4]: (103.5, 105, 103, 104.0, 5e5), D[5]: (280, 282, 279, F32, 1e6),
    D[6]: (281, 283, 280, 282, 1e6), D[7]: (282, 284, 281, 283.5, 1e6),
}
BARS = {  # date: [(HH:MM, open, high, low, close, volume)]
    D[2]: [("09:30", 100.10, 100.50, 99.90, 100.20, 100), ("09:31", 100.20, 101.00, 100.00, 100.80, 200),
           ("10:00", 100.80, 102.00, 100.70, 101.90, 300), ("10:30", 101.90, 102.00, 99.00, 99.50, 0),
           ("12:00", 99.50, 99.80, 99.00, 99.60, 100), ("15:59", 99.60, 101.00, 99.50, 100.90, 100)],
    D[3]: [("09:30", 101.05, 101.20, 100.90, 101.10, 100), ("15:00", 101.10, 110.00, 101.00, 102.00, 100)],
    D[4]: [("09:30", 103.60, 103.80, 103.40, 103.70, 100), ("11:40", 103.70, 104.60, 103.60, 104.50, 100),
           ("12:59", 104.50, 104.50, 103.90, 104.10, 100), ("13:20", 104.10, 200.00, 1.00, 104.10, 100)],  # after the early close: ignored
    D[5]: [("09:30", 280.00, 280.40, 279.80, 280.30, 100), ("10:00", 280.30, 280.68, 280.20, 280.50, 100),
           ("15:45", 280.50, 280.60, 280.40, 280.55, 100)],
    D[6]: [("09:30", 281.00, 281.50, 280.90, 281.20, 100), ("10:30", 281.20, 281.50, 279.90, 280.40, 100),
           ("15:59", 280.40, 282.60, 280.30, 282.10, 100)],
    D[7]: [("09:30", 282.00, 282.20, 281.80, 282.10, 100), ("10:00", 282.10, 283.00, 281.00, 282.90, 100),
           ("15:59", 282.90, 283.60, 282.80, 283.40, 100)],
}
VIX = {date(2015, 12, 30): 18, date(2015, 12, 31): 31, date(2024, 11, 26): 35, date(2024, 11, 28): 50, date(2024, 11, 29): 14,
       date(2025, 3, 7): 25, date(2025, 3, 10): 32, date(2025, 3, 11): 27}


def _ts(d: date, hhmm: str) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return datetime(d.year, d.month, d.day, h, m, tzinfo=cal.ET).astimezone(timezone.utc)


def _daily(rows: dict) -> pl.DataFrame:
    return pl.DataFrame([{"date": d, "open": float(v[0]), "high": float(v[1]), "low": float(v[2]), "close": float(v[3]), "volume": float(v[4])}
                         for d, v in rows.items()])


@pytest.fixture
def store(tmp_path):
    study.clear_cache()
    st = make_store(tmp_path, "SPY", settlement="physical", exercise="american")
    st.write_daily("SPY", _daily(DAILY))
    rows = [{"ts": _ts(d, b[0]), "open": b[1], "high": b[2], "low": b[3], "close": b[4], "volume": float(b[5])} for d, bs in BARS.items() for b in bs]
    st.write_minutes("SPY", pl.DataFrame(rows).with_columns(pl.col("ts").cast(pl.Datetime("us", "UTC"))))
    st.write_daily("VIX", _daily({d: (c, c, c, c, 0) for d, c in VIX.items()}), provider="cboe", obs="index")
    yield st
    study.clear_cache()


def run(store, measure, where=(), **kw):
    return study.calculate(S.Study.model_validate({"symbol": "SPY", "where": list(where), "measure": measure, **kw}), store)


def values(store, value) -> list:
    """The value on every session, through a rows measure."""
    r = run(store, {"type": "rows", "columns": [{"label": "v", "value": value}]})
    return [x["values"][0] for x in r["measure"]["rows"]]


def truth(store, condition) -> list:
    """The condition on every session: True, False or None (unknown), through the per-condition outcome lists."""
    r = run(store, {"type": "frequency", "outcome": condition})["measure"]
    return [True if d in r["hits"] else False if d in r["misses"] else None for d in ISO]


GT_PREV_CLOSE = {"type": "compare", "left": {"type": "close"}, "op": ">", "right": {"type": "close", "day": -1}}
CLOSE_GT_OPEN = {"type": "compare", "left": "close", "op": ">", "right": "open"}


# ----------------------------------------------------------------------------- data, sessions, session values
def test_sessions_and_whole_minute_sessions(store):
    r = run(store, {"type": "count"})
    # 8 sessions; whole: 2, 4, 5, 6, 7 (3 stops at 15:00: last bar 900 + 1 < 960 - 15)
    assert r["sessions"] == {"in_period": 8, "first": "2015-12-30", "last": "2025-03-11", "with_minute_bars": 5}
    assert r["measure"] == {"type": "count", "selected": 8, "in_period": 8, "not_evaluable": 0, "evaluable": 8, "percent": 100.0}
    assert r["conditions"] == [] and r["selected"] == ISO and r["not_evaluable"] == []


def test_session_open_high_low_close_volume(store):
    # open: first bar's open on whole sessions, else the daily open (3: 101, not the bar's 101.05)
    assert values(store, "open") == [200, 201, 100.10, 101, 103.6, 280.0, 281.0, 282.0]
    # high: highest bar high with the close (3: daily 104, not the bar's 110; 4: the 13:20 bar is after the early close)
    assert values(store, "high") == [202, 201.5, 102.0, 104, 104.6, 280.68, 282.6, 283.6]
    assert values(store, "low") == [199, 198, 99.0, 100, 103.4, 279.8, 279.9, 281.0]
    # close: the daily record, rounded to 4 decimals (280.67999... -> 280.68)
    assert values(store, "close") == [201, 199, 101.5, 103, 104.0, 280.68, 282, 283.5]
    assert values(store, "volume") == [1e6, 1e6, 1e6, 1e6, 5e5, 1e6, 1e6, 1e6]


def test_day_offsets_run_off_either_end(store):
    assert values(store, {"type": "close", "day": -1}) == [None, 201, 199, 101.5, 103, 104.0, 280.68, 282]
    assert values(store, {"type": "open", "day": 2}) == [100.10, 101, 103.6, 280.0, 281.0, 282.0, None, None]
    # close(next) > close: 0..6 known (F F T T T T T), 7 has no next session: unknown
    m = run(store, {"type": "frequency", "outcome": {"type": "compare", "left": {"type": "close", "day": 1}, "op": ">", "right": "close"}})["measure"]
    assert (m["k"], m["n"], m["unknown"]) == (5, 7, ["2025-03-11"])


def test_low_below_previous_low(store):
    # lows 199 198 99 100 103.4 279.8 279.9 281.0: below the previous on 1 and 2 only; 0 has no previous session
    m = run(store, {"type": "frequency", "outcome": {"type": "compare", "left": {"type": "low"}, "op": "<", "right": {"type": "low", "day": -1}}})["measure"]
    assert (m["k"], m["n"], m["hits"], m["unknown"]) == (2, 7, ISO[1:3], ISO[:1])


def test_a_tie_to_the_cent_after_rounding_the_single_precision_daily_close(store):
    assert truth(store, {"type": "compare", "left": "close", "op": "==", "right": 280.68})[5] is True
    # highest 09:30 to 10:30 on 5: bars 09:30 (280.40), 10:00 (280.68) -> 280.68, equal to the rounded daily close
    assert truth(store, {"type": "compare", "left": {"type": "highest", "from": "open", "to": "10:30"}, "op": ">=", "right": "close"})[5] is True
    # touches 280.68 at or above from 10:30 to the close: no bar (15:45 high 280.60), but the close 280.68 meets it
    t = truth(store, {"type": "touches", "level": 280.68, "side": "at_or_above", "from": "10:30", "to": "close"})
    assert t[5] is True
    assert truth(store, {"type": "touches", "level": 280.68, "side": "above", "from": "10:30", "to": "close"})[5] is False


# ----------------------------------------------------------------------------- prices at moments, windows
def test_price_at_moments_and_the_early_close(store):
    # 12:00 (720): close of the last bar with m < 720. 2: the 10:30 bar (99.50); 4: 11:40 bar (104.50); 5: 10:00 (280.50);
    # 6: 10:30 (280.40); 7: 10:00 (282.90); 3 is not whole, 0 and 1 have no minute bars
    assert values(store, {"type": "price", "at": "12:00"}) == [None, None, 99.50, None, 104.50, 280.50, 280.40, 282.90]
    # 14:00 is after the early close of 4: no value there
    assert values(store, {"type": "price", "at": "14:00"}) == [None, None, 99.60, None, None, 280.50, 280.40, 282.90]
    # "open" is the session's open on every session; "close" resolves to 13:00 on 4 and is the daily close
    assert values(store, {"type": "price", "at": "open"}) == [200, 201, 100.10, 101, 103.6, 280.0, 281.0, 282.0]
    assert values(store, {"type": "price", "at": "close"}) == [201, 199, 101.5, 103, 104.0, 280.68, 282, 283.5]
    # 30 minutes before the close: 15:30 on 2 (last bar < 930: 12:00 -> 99.60), 12:30 on 4 (11:40 -> 104.50)
    assert values(store, {"type": "price", "at": {"anchor": "close", "minutes": -30}})[2:5] == [99.60, None, 104.50]
    # 10:00: the bar that STARTED before 10:00 (2: 09:31 -> 100.80), never the 10:00 bar itself
    assert values(store, {"type": "price", "at": "10:00"})[2] == 100.80
    # price at 13:00 on the early close is the close; a clock time after 13:00 there is unknown in a comparison
    c = truth(store, {"type": "compare", "left": {"type": "price", "at": "14:00"}, "op": ">", "right": "open"})
    assert c == [None, None, False, None, None, True, False, True]


def test_highest_lowest_include_the_close_only_when_the_window_ends_at_it(store):
    # 2, 11:00 to close: bars 12:00 (99.80), 15:59 (101.00), plus the close 101.5 -> 101.5
    assert values(store, {"type": "highest", "from": "11:00", "to": "close"})[2] == 101.5
    # 2, 11:00 to 15:59: only the 12:00 bar -> 99.80 (no close)
    assert values(store, {"type": "highest", "from": "11:00", "to": "15:59"})[2] == 99.80
    # 4 (early close), lowest 10:00 to close: bars 11:40 (103.60), 12:59 (103.90), close 104.0 -> 103.60; the 13:20 bar is out
    assert values(store, {"type": "lowest", "from": "10:00", "to": "close"})[4] == 103.60
    # open to close: the session's high on every session, daily-only ones included
    assert values(store, {"type": "highest", "from": "open", "to": "close"}) == [202, 201.5, 102.0, 104, 104.6, 280.68, 282.6, 283.6]
    # a window with no bar: 2, 13:00 to 15:00 -> no value
    assert values(store, {"type": "highest", "from": "13:00", "to": "15:00"})[2] is None


def test_vwap_and_volume_between(store):
    # 2, vwap at 10:00: bars 09:30 tp=(100.5+99.9+100.2)/3=100.2 w=100; 09:31 tp=(101+100+100.8)/3=100.6 w=200
    #   (100.2*100 + 100.6*200) / 300 = 30140 / 300 = 100.46666.. -> 100.4667
    v = values(store, {"type": "vwap", "at": "10:00"})
    assert v[2] == pytest.approx(100.4667, abs=1e-9)
    # at 11:00 add 10:00 (tp 304.6/3, w 300) and 10:30 (tp 300.5/3, volume 0 -> weight 1)
    assert values(store, {"type": "vwap", "at": "11:00"})[2] == pytest.approx(round((10020 + 20120 + 30460 + 300.5 / 3) / 601, 4), abs=1e-9)
    assert v[0] is None and v[3] is None
    assert values(store, {"type": "vwap", "at": "open"})[2] is None  # no bar before 09:30
    assert values(store, {"type": "volume_between", "from": "open", "to": "10:30"})[2] == 600  # 100 + 200 + 300
    assert values(store, {"type": "volume_between", "from": "10:30", "to": "12:00"})[2] == 0  # the 10:30 bar has volume 0
    assert values(store, {"type": "volume_between", "from": "13:00", "to": "15:00"})[2] == 0  # no bar: an empty sum


def test_time_of_and_its_distribution(store):
    # high 102.00 is reached at 10:00 and again at 10:30 on 2: the first, 10:00 (600); low 99.00 at 10:30 and 12:00 -> 630
    assert values(store, {"type": "time_of", "what": "high"}) == [None, None, 600, None, 700, 600, 959, 959]
    assert values(store, {"type": "time_of", "what": "low"}) == [None, None, 630, None, 570, 570, 630, 600]
    m = run(store, {"type": "time_distribution", "value": {"type": "time_of", "what": "high"}, "bucket_minutes": 30})["measure"]
    assert m["n"] == 5 and m["no_value"] == 3 and len(m["buckets"]) == 13
    got = {b["start"]: b["count"] for b in m["buckets"] if b["count"]}
    assert got == {"10:00": 2, "11:30": 1, "15:30": 2}
    assert m["buckets"][-1] == {"start": "15:30", "end": "16:00", "count": 2, "share": 0.4}
    m60 = run(store, {"type": "time_distribution", "value": {"type": "time_of", "what": "high"}, "bucket_minutes": 60})["measure"]
    assert [b["start"] for b in m60["buckets"]][-1] == "15:30" and m60["buckets"][-1]["end"] == "16:00"
    assert m["values"][0] == ["2024-11-26", 600]


def test_first_time(store):
    # 2: 102 at or above first at 10:00; 7: 283 at 10:00; 6: never at 283 -> no value
    assert values(store, {"type": "first_time", "event": {"type": "reaches", "level": 102, "side": "at_or_above"}})[2] == 600
    v = values(store, {"type": "first_time", "event": {"type": "reaches", "level": 283, "side": "at_or_above"}})
    assert v[6] is None and v[7] == 600


# ----------------------------------------------------------------------------- moments in other zones
def test_a_clock_time_in_london_across_the_new_york_clock_change(store):
    # 2025-03-07: London GMT, New York EST: 14:30 London = 09:30 NY (the open). 2025-03-10: NY already on EDT, London not
    # yet: 14:30 London = 10:30 NY. 2024-11: both on standard time: 09:30.
    at = {"clock": "14:30", "zone": "Europe/London"}
    assert values(store, {"type": "clock", "at": at}) == [570, 570, 570, 570, 570, 570, 630, 630]
    # price: 09:30 is the open; 10:30 on 6 is the 09:30 bar's close (281.20), on 7 the 10:00 bar's (282.90)
    assert values(store, {"type": "price", "at": at}) == [200, 201, 100.10, 101, 103.6, 280.0, 281.20, 282.90]
    # 14:00 Chicago = 15:00 NY, after the early close of 4
    assert values(store, {"type": "clock", "at": {"clock": "14:00", "zone": "America/Chicago"}})[4] is None
    t = study.tables(store, "SPY")
    for spec in (at, {"clock": "22:30", "zone": "Asia/Tokyo"}, {"clock": "01:00", "zone": "Australia/Sydney"}):
        a = S.At.model_validate(spec)
        assert [None if x < 0 else int(x) for x in t.moment(a)] == [minute_on(a, d, 780 if d == D[4] else 960) for d in D]


# ----------------------------------------------------------------------------- three-valued logic
def test_all_any_not_with_an_unknown_part(store):
    A = GT_PREV_CLOSE  # 0 unknown, 1 F, 2 F, 3..7 T
    assert truth(store, A) == [None, False, False, True, True, True, True, True]
    wed = {"type": "weekday", "days": ["wed"]}  # 0 and 3
    fri = {"type": "weekday", "days": ["fri"]}
    assert truth(store, {"type": "all", "of": [A, fri]})[0] is False  # a false part wins
    assert truth(store, {"type": "all", "of": [A, wed]})[0] is None
    assert truth(store, {"type": "any", "of": [A, wed]})[0] is True
    assert truth(store, {"type": "any", "of": [A, fri]})[0] is None
    assert truth(store, {"type": "not", "of": A}) == [None, True, True, False, False, False, False, False]
    r = run(store, {"type": "count"}, where=[{"type": "all", "of": [A, wed]}])
    assert r["selected"] == ["2024-11-27"] and r["not_evaluable"] == ["2015-12-30"]
    assert truth(store, {"type": "between", "value": "close", "low": {"type": "close", "day": -1}, "high": 1000})[0] is None
    assert truth(store, {"type": "weekday", "days": ["tue"], "day": 1}) == [False, True, False, False, False, False, True, None]
    assert truth(store, {"type": "month", "months": [3], "day": -1}) == [None, False, False, False, False, False, True, True]


def test_on_day_and_streak_and_rolling_looked_at_from_each_session(store):
    assert truth(store, {"type": "on_day", "day": -1, "condition": GT_PREV_CLOSE}) == [None, None, False, False, True, True, True, True]
    # c: [unknown, F, F, T, T, T, T, T]
    assert values(store, {"type": "streak", "of": GT_PREV_CLOSE, "ending_day": 0}) == [0, 0, 0, 1, 2, 3, 4, 5]
    assert values(store, {"type": "streak", "of": GT_PREV_CLOSE, "ending_day": -1}) == [None, 0, 0, 0, 1, 2, 3, 4]
    assert values(store, {"type": "streak", "of": GT_PREV_CLOSE, "ending_day": 1}) == [0, 0, 1, 2, 3, 4, 5, None]
    # mean close of the 3 sessions before: 3: (201 + 199 + 101.5) / 3
    r = values(store, {"type": "rolling", "stat": "mean", "value": "close", "sessions": 3})
    assert r[:3] == [None, None, None] and r[3] == pytest.approx((201 + 199 + 101.5) / 3) and r[4] == pytest.approx((199 + 101.5 + 103) / 3)
    assert values(store, {"type": "rolling", "stat": "std", "value": "close", "sessions": 2, "ending_day": 0})[1] == pytest.approx(2 ** 0.5)
    assert values(store, {"type": "rolling", "stat": "median", "value": "close", "sessions": 3, "ending_day": 0})[2] == 199
    assert values(store, {"type": "rolling", "stat": "max", "value": "close", "sessions": 2, "ending_day": 0})[2] == 199
    # a missing value inside the window: price at 10:00 on 3 is missing, so windows over 3 have none
    p = values(store, {"type": "rolling", "stat": "mean", "value": {"type": "price", "at": "10:00"}, "sessions": 2, "ending_day": 0})
    assert p == [None, None, None, None, None, pytest.approx((103.70 + 280.30) / 2), pytest.approx((280.30 + 281.20) / 2), pytest.approx((281.20 + 282.10) / 2)]
    # a streak inside a statistics measure
    m = run(store, {"type": "statistics", "value": {"type": "streak", "of": GT_PREV_CLOSE, "ending_day": -1}})["measure"]
    assert (m["n"], m["no_value"], m["median"]) == (7, 1, 1.0) and m["mean"] == pytest.approx(10 / 7)


def test_calendar_values_and_vix(store):
    # V13: counted on the exchange calendar, not over the stored rows (before V13: [1, 2, 1, 2, 3, 1, 2, 3] and [1, 0, 2, 1, 0, 2, 1, 0]).
    # December 2015 trades on 22 days (Dec 25 closed), November 2024 on 20 (Thanksgiving Nov 28 closed), March 2025 on 21.
    assert values(store, {"type": "calendar", "field": "trading_day_of_month"}) == [21, 22, 18, 19, 20, 5, 6, 7]
    assert values(store, {"type": "calendar", "field": "trading_days_left_in_month"}) == [1, 0, 2, 1, 0, 16, 15, 14]
    assert values(store, {"type": "calendar", "field": "weekday"}) == [3, 4, 2, 3, 5, 5, 1, 2]
    assert values(store, {"type": "calendar", "field": "quarter", "day": 1}) == [4, 4, 4, 4, 1, 1, 1, None]
    # VIX of the previous SESSION's date: 4's previous session is 2024-11-27 (no VIX row); the holiday row of 11-28 is not used
    assert values(store, "vix") == [None, 18, 31, 35, None, 14, 25, 32]
    assert values(store, {"type": "vix", "day": 0}) == [18, 31, 35, None, 14, 25, 32, 27]


def test_change_level_math(store):
    v = values(store, "gap_percent")
    assert v[0] is None and v[2] == pytest.approx((100.10 / 199 - 1) * 100)
    assert values(store, {"type": "change", "from": "open", "to": "close", "unit": "points"})[5] == pytest.approx(0.68)
    assert values(store, {"type": "level", "base": "open", "percent": 1})[2] == round(100.10 * 1.01, 4)
    assert values(store, {"type": "math", "op": "divide", "of": ["close", {"type": "math", "op": "subtract", "of": ["close", "close"]}]})[2] is None
    assert values(store, {"type": "math", "op": "abs", "of": [{"type": "change", "from": "open", "to": "close", "unit": "points"}]})[1] == 2
    assert values(store, {"type": "math", "op": "max", "of": ["open", "close", {"type": "close", "day": -1}]})[:2] == [None, 201]


# ----------------------------------------------------------------------------- touches, before, race
def test_touches(store):
    # daily-only sessions (0, 1, 3): only open to close, from the daily record
    t = truth(store, {"type": "touches", "level": 202, "side": "at_or_above"})
    assert t[:4] == [True, False, False, False]
    assert truth(store, {"type": "touches", "level": 202, "side": "at_or_above", "from": "10:00", "to": "close"})[:4] == [None, None, False, None]
    # 2: 10:00 to 10:30 holds only the 10:00 bar (high 102.00)
    assert truth(store, {"type": "touches", "level": 101.5, "side": "above", "from": "10:00", "to": "10:30"})[2] is True
    assert truth(store, {"type": "touches", "level": 102, "side": "above", "from": "10:00", "to": "10:30"})[2] is False
    # 2: 12:00 to close: bars 99.80 and 101.00, the close 101.5 meets at_or_above 101.5 but not above
    assert truth(store, {"type": "touches", "level": 101.5, "side": "at_or_above", "from": "12:00", "to": "close"})[2] is True
    assert truth(store, {"type": "touches", "level": 101.5, "side": "above", "from": "12:00", "to": "close"})[2] is False
    # a level with no value: unknown; 14:00 on the early close: the window is outside the session
    assert truth(store, {"type": "touches", "level": {"type": "close", "day": -1}, "side": "below"})[0] is None
    assert truth(store, {"type": "touches", "level": 1, "side": "above", "from": "14:00", "to": "close"})[4] is None
    # day offset: the previous session touched its own open + 0.5 points (level looked at from that session)
    assert truth(store, {"type": "touches", "level": {"type": "level", "base": "open", "points": 0.5}, "side": "at_or_above", "day": -1})[:3] == [None, True, True]


LVL_UP = {"type": "reaches", "level": {"type": "level", "base": "open", "points": 1}, "side": "at_or_above"}
LVL_DN = {"type": "reaches", "level": {"type": "level", "base": "open", "points": -1}, "side": "at_or_below"}


def test_before_and_race_with_both_in_the_same_minute(store):
    # open +-1: 2: 101.10 first at 10:00, 99.10 at 10:30 -> up first. 4: 104.60 at 11:40, 102.60 never -> up.
    # 5: 281 / 279 never -> neither. 6: 282 at 15:59, 280 at 10:30 -> down first. 7: 283 and 281 both in the 10:00 bar.
    b = truth(store, {"type": "before", "first": LVL_UP, "second": LVL_DN})
    assert b == [None, None, True, None, True, False, False, None]
    m = run(store, {"type": "race", "a": LVL_UP, "b": LVL_DN})["measure"]
    assert {k: m[k] for k in ("n", "a_first", "b_first", "same_minute", "neither", "not_evaluable")} == \
        {"n": 5, "a_first": 2, "b_first": 1, "same_minute": 1, "neither": 1, "not_evaluable": 3}
    assert m["dates"] == {"a_first": ["2024-11-26", "2024-11-29"], "b_first": ["2025-03-10"], "same_minute": ["2025-03-11"], "neither": ["2025-03-07"]}


# ----------------------------------------------------------------------------- measures
def test_path_leaves_the_early_close_out(store):
    m = run(store, {"type": "path", "from": "open", "to": "close", "step_minutes": 30})["measure"]
    # whole sessions 2, 5, 6, 7 have 390 minutes, 4 has 210: the most common length is 390 and 4 is left out (with 0, 1, 3)
    assert (m["n"], m["left_out"], m["length_minutes"]) == (4, 4, 390)
    assert len(m["steps"]) == 14 and m["steps"][0]["label"] == "09:30" and m["steps"][-1]["label"] == "16:00"
    assert m["steps"][0]["mean"] == 0
    # 10:00: 2: 100.80 / 100.10; 5: 280.30 / 280; 6: 281.20 / 281; 7: 282.10 / 282
    x = np.array([(100.80 / 100.10 - 1), (280.30 / 280 - 1), (281.20 / 281 - 1), (282.10 / 282 - 1)]) * 100
    s = m["steps"][1]
    assert s["offset_minutes"] == 30 and s["n"] == 4
    assert s["mean"] == pytest.approx(x.mean()) and s["median"] == pytest.approx(np.median(x)) and s["p25"] == pytest.approx(np.percentile(x, 25))
    c = np.array([101.5 / 100.10, 280.68 / 280, 282 / 281, 283.5 / 282]) * 100 - 100
    assert m["steps"][-1]["mean"] == pytest.approx(c.mean())
    # where the gap <= -1 on whole sessions: only 2 (gap -49.7%)
    m2 = run(store, {"type": "path", "from": "open", "to": "10:00", "step_minutes": 15}, where=[{"type": "compare", "left": "gap_percent", "op": "<=", "right": -1}])["measure"]
    assert m2["n"] == 1 and [s["offset_minutes"] for s in m2["steps"]] == [0, 15, 30]


def test_statistics_frequency_baselines_and_condition_counts(store):
    where = [{"type": "compare", "left": "vix", "op": ">", "right": 30}, CLOSE_GT_OPEN, {"type": "weekday", "days": ["tue"]}]
    r = run(store, {"type": "frequency", "outcome": CLOSE_GT_OPEN}, where=where[:2])
    # vix > 30: 2, 3, 7 true; 1, 5, 6 false; 0, 4 unknown. close > open: all but 1
    assert r["conditions"] == [{"true": 3, "false": 3, "unknown": 2, "cumulative_true": 3}, {"true": 7, "false": 1, "unknown": 0, "cumulative_true": 3}]
    assert r["selected"] == ["2024-11-26", "2024-11-27", "2025-03-11"]
    assert r["not_evaluable"] == ["2015-12-30", "2024-11-29"]  # no condition false, one unknown (1 has close < open: false)
    m = r["measure"]
    # baseline over the EVALUABLE sessions (0 and 4 are not evaluable): 1, 2, 3, 5, 6, 7, close > open on all but 1
    assert (m["k"], m["n"], m["percent"], m["baseline"]) == (3, 3, 100.0, {"k": 5, "n": 6, "percent": pytest.approx(500 / 6)})
    r3 = run(store, {"type": "count"}, where=where)
    assert [c["cumulative_true"] for c in r3["conditions"]] == [3, 3, 2] and r3["conditions"][2]["true"] == 2
    s = run(store, {"type": "statistics", "value": "close", "percentiles": [10, 12.5, 90]}, where=where[:1])["measure"]
    x = np.array([101.5, 103, 283.5])
    assert (s["n"], s["mean"], s["median"], s["min"], s["max"]) == (3, pytest.approx(x.mean()), 103, 101.5, 283.5)
    assert s["std"] == pytest.approx(x.std(ddof=1)) and set(s["percentiles"]) == {"10", "12.5", "90"}
    assert s["percentiles"]["10"] == pytest.approx(np.percentile(x, 10))
    assert (s["share_positive"], s["share_negative"], s["share_zero"], s["no_value"]) == (1.0, 0.0, 0.0, 0)
    # baseline: the evaluable sessions only (vix unknown on 0 and 4)
    evc = [199, 101.5, 103, 280.68, 282, 283.5]
    assert s["baseline"] == {"n": 6, "mean": pytest.approx(np.mean(evc)), "median": pytest.approx((199 + 280.68) / 2)}
    z = run(store, {"type": "statistics", "value": {"type": "math", "op": "subtract", "of": ["close", {"type": "close", "day": 0}]}}, where=where[:1])["measure"]
    assert z["share_zero"] == 1.0
    one = run(store, {"type": "statistics", "value": "close"}, where=[{"type": "weekday", "days": ["mon"]}])["measure"]
    assert one["n"] == 1 and one["std"] is None
    none = run(store, {"type": "statistics", "value": "close"}, where=[{"type": "month", "months": [6]}])["measure"]
    assert none["n"] == 0 and none["mean"] is None and none["share_positive"] is None


def test_rows_order_with_missing_values(store):
    cols = [{"label": "p10", "value": {"type": "price", "at": "10:00"}}, {"label": "c", "value": "close"}]
    m = run(store, {"type": "rows", "columns": cols, "order": "first_column_desc", "limit": 6})["measure"]
    assert m["total"] == 8 and m["columns"] == ["p10", "c"]
    assert [r["date"] for r in m["rows"]] == [ISO[7], ISO[6], ISO[5], ISO[4], ISO[2], ISO[0]]
    assert m["rows"][0]["values"] == [282.10, 283.5] and m["rows"][-1]["values"] == [None, 201]
    m = run(store, {"type": "rows", "columns": cols, "order": "first_column"})["measure"]
    assert [r["date"] for r in m["rows"]] == [ISO[i] for i in (2, 4, 5, 6, 7, 0, 1, 3)]
    m = run(store, {"type": "rows", "columns": cols, "order": "date_desc", "limit": 2})["measure"]
    assert [r["date"] for r in m["rows"]] == [ISO[7], ISO[6]]
    # ties by date ascending: weekday is 2 on sessions 2 and 7, 3 on 0 and 3
    m = run(store, {"type": "rows", "columns": [{"label": "w", "value": {"type": "calendar", "field": "weekday"}}], "order": "first_column_desc"})["measure"]
    assert [r["date"] for r in m["rows"]] == [ISO[i] for i in (4, 5, 1, 0, 3, 2, 7, 6)]


def test_split_by_each_unit_and_buckets(store):
    out = {"type": "frequency", "outcome": CLOSE_GT_OPEN}  # true on all but 1 (Thursday)
    r = run(store, out, split_by={"type": "weekday"})
    assert [(s["group"], s["selected"], s["measure"]["k"], s["measure"]["n"]) for s in r["split"]] == \
        [("Monday", 1, 1, 1), ("Tuesday", 2, 2, 2), ("Wednesday", 2, 2, 2), ("Thursday", 1, 0, 1), ("Friday", 2, 2, 2)]
    assert "split_no_value" not in r
    r = run(store, out, split_by={"type": "month"})
    assert [s["group"] for s in r["split"]] == [str(i) for i in range(1, 13)]
    assert {s["group"]: s["selected"] for s in r["split"] if s["selected"]} == {"3": 3, "11": 3, "12": 2}
    assert r["split"][0]["measure"]["percent"] is None
    r = run(store, out, split_by={"type": "quarter"})
    assert [(s["group"], s["selected"]) for s in r["split"]] == [("1", 3), ("2", 0), ("3", 0), ("4", 5)]
    r = run(store, out, split_by={"type": "year"}, period={"start": "2016-01-01"})
    assert [(s["group"], s["selected"]) for s in r["split"]] == [("2024", 3), ("2025", 3)]
    # buckets of the VIX (previous session): [None, 18, 31, 35, None, 14, 25, 32]
    r = run(store, {"type": "count"}, split_by={"type": "buckets", "value": "vix", "edges": [20, 30]})
    assert [(s["group"], s["selected"]) for s in r["split"]] == [("below 20", 2), ("20 to 30", 1), ("30 or more", 3)]
    assert r["split_no_value"] == 2
    r = run(store, {"type": "count"}, split_by={"type": "buckets", "value": "gap_percent", "edges": [-0.5, 0.25]})
    assert [s["group"] for s in r["split"]] == ["below -0.5", "-0.5 to 0.25", "0.25 or more"]


def test_groups_with_their_own_period_and_measure(store):
    groups = [{"label": "Wednesdays", "where": [{"type": "weekday", "days": ["wed"]}]},
              {"label": "Fridays", "where": [{"type": "weekday", "days": ["fri"]}], "period": {"start": "2025-01-01"}, "measure": {"type": "count"}}]
    r = run(store, {"type": "frequency", "outcome": CLOSE_GT_OPEN}, where=[GT_PREV_CLOSE], groups=groups)
    assert r["selected"] == ISO[3:] and r["measure"]["k"] == 5
    w, f = r["groups"]
    assert w["label"] == "Wednesdays" and w["selected"] == ["2024-11-27"] and w["not_evaluable"] == ["2015-12-30"]
    assert w["conditions"] == [{"true": 5, "false": 2, "unknown": 1, "cumulative_true": 5}, {"true": 2, "false": 6, "unknown": 0, "cumulative_true": 1}]
    assert w["measure"]["type"] == "frequency" and (w["measure"]["k"], w["measure"]["n"]) == (1, 1)
    assert f["sessions"]["in_period"] == 3 and f["selected"] == ["2025-03-07"]
    assert f["measure"] == {"type": "count", "selected": 1, "in_period": 3, "not_evaluable": 0, "evaluable": 3, "percent": pytest.approx(100 / 3)}


def test_tables_are_cached_and_new_data_invalidates_them(store):
    a = study.tables(store, "SPY")
    assert study.tables(store, "SPY") is a
    store.write_daily("SPY", _daily({date(2025, 3, 12): (283, 284, 282, 283, 1e6)}))
    b = study.tables(store, "SPY")
    assert b is not a and b.n == 9
    study.clear_cache()
    assert study.tables(store, "SPY") is not b


def test_path_relative_to_another_value_and_a_missing_step(store):
    # 10:00 to 11:00 in 30-minute steps, relative to the previous close. Whole sessions 2, 4, 5, 6, 7 all have length 60.
    # 2: prices 10:00 100.80, 10:30 101.90, 11:00 99.50 against 199
    m = run(store, {"type": "path", "from": "10:00", "to": "11:00", "step_minutes": 30, "relative_to": {"type": "close", "day": -1}},
            where=[{"type": "weekday", "days": ["tue"]}])["measure"]
    # Tuesdays: 2 and 7. 7: 10:00 -> 09:30 bar 282.10, 10:30 -> 10:00 bar 282.90, 11:00 -> 282.90, against 282
    assert (m["n"], m["left_out"], m["length_minutes"]) == (2, 0, 60)
    assert [s["label"] for s in m["steps"]] == ["10:00", "10:30", "11:00"]
    assert m["steps"][1]["mean"] == pytest.approx(((101.90 / 199 - 1) + (282.90 / 282 - 1)) * 50)
    # relative to the open two sessions back: whole sessions 2, 4, 5, 6, 7 all have it; 0, 1 (no minute bars) and 3 (not
    # whole) are left out
    m = run(store, {"type": "path", "from": "open", "to": "09:45", "step_minutes": 15, "relative_to": {"type": "open", "day": -2}})["measure"]
    assert (m["n"], m["left_out"]) == (5, 3)
    # no session used (Thursday is session 1, daily only): no length, no steps, the one selected session left out
    m = run(store, {"type": "path", "from": "open", "to": "10:00", "step_minutes": 30}, where=[{"type": "weekday", "days": ["thu"]}])["measure"]
    assert (m["n"], m["left_out"], m["length_minutes"], m["steps"]) == (0, 1, None, [])


# ----------------------------------------------------------------------------- the rewritten definition (V11 round 2)
LONDON_1430 = {"clock": "14:30", "zone": "Europe/London"}  # 09:30 NY on sessions 0..5, 10:30 NY on 6 and 7


def test_day_k_looks_at_everything_inside_from_that_session(store):
    # price at 12:00 day +1: [None, None, 99.50, None, 104.50, 280.50, 280.40, 282.90] read one session later
    assert values(store, {"type": "price", "at": "12:00", "day": 1}) == [None, 99.50, None, 104.50, 280.50, 280.40, 282.90, None]
    # 14:00 is resolved on the session looked at: from 5, day -1 is the early close of 4, where 14:00 is outside the session
    assert values(store, {"type": "price", "at": "14:00", "day": -1})[5] is None
    # first time open + 1 is reached, the open and the window those of the next session: day 0 gives
    # [-, -, 600 (101.10 at 10:00), -, 700 (104.60 at 11:40), - (281 never), 959 (282 at 15:59), 600 (283 at 10:00)]
    assert values(store, {"type": "first_time", "event": LVL_UP, "day": 1}) == [None, 600, None, 700, None, 959, 600, None]
    # a zone-converted window on the next session: London 14:30 is 10:30 NY on 6 and 7, 09:30 before
    # 5 looks at 6 (09:30 bar only: 281.50), 6 at 7 (09:30 and 10:00 bars: 283.00), 7 at nothing
    assert values(store, {"type": "highest", "from": "open", "to": LONDON_1430, "day": 1})[5:] == [281.50, 283.00, None]


def test_a_window_that_does_not_exist_and_one_that_is_empty(store):
    # 10:00 to London 14:30: T = 570 < F = 600 on sessions 0..5 (no window), T = 630 on 6 and 7
    assert values(store, {"type": "volume_between", "from": "10:00", "to": LONDON_1430}) == [None] * 6 + [0, 100]
    assert values(store, {"type": "highest", "from": "10:00", "to": LONDON_1430}) == [None] * 6 + [None, 283.00]
    assert values(store, {"type": "time_of", "what": "low", "from": "10:00", "to": LONDON_1430}) == [None] * 7 + [600]
    t = truth(store, {"type": "touches", "level": 1, "side": "above", "from": "10:00", "to": LONDON_1430})
    assert t == [None] * 6 + [False, True]  # 6: the window exists and holds no bar: false
    # 13:30 to 15:00 does not exist on the early close (4): unknown / no value / not evaluable; on 2 it exists and is empty
    assert values(store, {"type": "volume_between", "from": "13:30", "to": "15:00"})[2] == 0
    assert values(store, {"type": "volume_between", "from": "13:30", "to": "15:00"})[4] is None
    assert truth(store, {"type": "touches", "level": 1, "side": "above", "from": "13:30", "to": "15:00"})[2] is False
    assert truth(store, {"type": "before", "first": LVL_UP, "second": LVL_DN, "from": "13:30", "to": "15:00"})[4] is None
    assert values(store, {"type": "first_time", "event": LVL_UP, "from": "13:30", "to": "15:00"})[4] is None
    m = run(store, {"type": "race", "a": LVL_UP, "b": LVL_DN, "from": "13:30", "to": "15:00"})["measure"]
    # whole sessions 2, 5, 6, 7 have the window (all neither); 4 has none and 0, 1, 3 no minute bars
    assert (m["n"], m["neither"], m["not_evaluable"]) == (4, 4, 4)


def test_the_close_is_an_observation_of_a_window_that_ends_at_it(store):
    # 5: 15:50 to the close holds no bar, but the close 280.68 is an observation at 15:59
    assert values(store, {"type": "highest", "from": "15:50", "to": "close"})[5] == 280.68
    assert values(store, {"type": "lowest", "from": "15:50", "to": "close"})[5] == 280.68
    assert values(store, {"type": "time_of", "what": "high", "from": "15:50", "to": "close"})[5] == 959
    # 5, 10:30 to the close: the 15:45 bar (280.60 / 280.40) and the close 280.68: the high is the close, at 15:59
    assert values(store, {"type": "time_of", "what": "high", "from": "10:30", "to": "close"})[5] == 959
    assert values(store, {"type": "time_of", "what": "low", "from": "10:30", "to": "close"})[5] == 945
    # on the early close the close's minute is 12:59 (779): 4, 12:30 to close: the 12:59 bar (104.50 / 103.90) and 104.0
    assert values(store, {"type": "time_of", "what": "high", "from": "12:30", "to": "close"})[4] == 779
    up = {"type": "reaches", "level": 280.65, "side": "at_or_above"}
    dn = {"type": "reaches", "level": 280.45, "side": "at_or_below"}
    assert values(store, {"type": "first_time", "event": up, "from": "10:30", "to": "close"})[5] == 959
    # a window ending before the close never sees it
    assert values(store, {"type": "first_time", "event": up, "from": "10:30", "to": "15:59"})[5] is None
    # before: down (15:45) comes before up (the close at 15:59); the other way round it is false
    assert truth(store, {"type": "before", "first": dn, "second": up, "from": "10:30", "to": "close"})[5] is True
    assert truth(store, {"type": "before", "first": up, "second": dn, "from": "10:30", "to": "close"})[5] is False
    m = run(store, {"type": "race", "a": up, "b": {"type": "reaches", "level": 1, "side": "below"}, "from": "10:30", "to": "close"},
            where=[{"type": "dates", "dates": ["2025-03-07"]}])["measure"]
    assert (m["n"], m["a_first"], m["dates"]["a_first"]) == (1, 1, ["2025-03-07"])
    # the closing observation is not a bar: no weight in a VWAP, no volume
    tp = [(280.40 + 279.80 + 280.30) / 3, (280.68 + 280.20 + 280.50) / 3, (280.60 + 280.40 + 280.55) / 3]  # the three bars of 5
    assert values(store, {"type": "vwap", "at": "close"})[5] == pytest.approx(round(sum(tp) / 3, 4), abs=1e-9)
    assert values(store, {"type": "volume_between", "from": "15:50", "to": "close"})[5] == 0


def test_baselines_and_count_over_evaluable_sessions_in_each_split_group(store):
    vix30 = [{"type": "compare", "left": "vix", "op": ">", "right": 30}]  # [?, F, T, T, ?, F, F, T]
    r = run(store, {"type": "count"}, where=vix30, split_by={"type": "weekday"})
    assert r["measure"] == {"type": "count", "selected": 3, "in_period": 8, "not_evaluable": 2, "evaluable": 6, "percent": 50.0}
    got = {s["group"]: s for s in r["split"]}
    # Wednesday: 0 (not evaluable) and 3 (selected); Friday: 4 (not evaluable) and 5 (false)
    assert got["Wednesday"]["measure"] == {"type": "count", "selected": 1, "in_period": 2, "not_evaluable": 1, "evaluable": 1, "percent": 100.0}
    assert got["Friday"]["measure"] == {"type": "count", "selected": 0, "in_period": 2, "not_evaluable": 1, "evaluable": 1, "percent": 0.0}
    assert got["Tuesday"]["dates"] == ["2024-11-26", "2025-03-11"] and got["Friday"]["dates"] == []
    assert [s["dates"] for s in r["split"]] == [[], ISO[2:3] + ISO[7:], ISO[3:4], [], []]
    f = run(store, {"type": "frequency", "outcome": CLOSE_GT_OPEN}, where=vix30, split_by={"type": "weekday"})
    b = {s["group"]: s["measure"]["baseline"] for s in f["split"]}
    # each group's baseline over its own evaluable sessions: Wednesday {3}, Friday {5}, Thursday {1} (close < open)
    assert b["Wednesday"] == {"k": 1, "n": 1, "percent": 100.0} and b["Friday"] == {"k": 1, "n": 1, "percent": 100.0}
    assert b["Thursday"] == {"k": 0, "n": 1, "percent": 0.0} and b["Tuesday"] == {"k": 2, "n": 2, "percent": 100.0}
    st = run(store, {"type": "statistics", "value": "close"}, where=vix30, split_by={"type": "weekday"})
    assert {s["group"]: s["measure"]["baseline"]["n"] for s in st["split"]} == {"Monday": 1, "Tuesday": 2, "Wednesday": 1, "Thursday": 1, "Friday": 1}
    # no evaluable session: percent null
    r = run(store, {"type": "count"}, where=vix30, period={"start": "2015-12-30", "end": "2015-12-30"})
    assert r["measure"] == {"type": "count", "selected": 0, "in_period": 1, "not_evaluable": 1, "evaluable": 0, "percent": None}


def test_the_volatility_index_is_the_one_the_metadata_names(store):
    import dataclasses
    store.upsert_symbol(dataclasses.replace(store.symbol_meta("SPY"), vol_index="VXN"))
    rows = [{"date": D[2], "open": 20.123456, "high": 22.0, "low": 19.0, "close": 21.0},
            {"date": D[3], "open": 23.0, "high": 24.0, "low": 22.0, "close": None},  # a null close: no close, the rest kept
            {"date": D[5], "open": 25.0, "high": None, "low": 24.0, "close": 26.0}]
    store.write_daily("VXN", pl.DataFrame(rows, schema={"date": pl.Date, "open": pl.Float64, "high": pl.Float64, "low": pl.Float64, "close": pl.Float64}),
                      provider="cboe", obs="index")
    study.clear_cache()
    assert values(store, {"type": "vix", "day": 0}) == [None, None, 21.0, None, None, 26.0, None, None]
    assert values(store, {"type": "vix", "field": "open", "day": 0}) == [None, None, 20.1235, 23.0, None, 25.0, None, None]
    assert values(store, {"type": "vix", "field": "high", "day": 0})[3:6] == [24.0, None, None]


def test_a_group_period_replaces_the_studys_and_buckets_compare_to_six_decimals(store):
    groups = [{"label": "old", "period": {"end": "2015-12-31"}}, {"label": "all", "where": []}]
    r = run(store, {"type": "count"}, period={"start": "2024-01-01"}, groups=groups)
    assert r["sessions"]["in_period"] == 6
    assert r["groups"][0]["selected"] == ISO[:2] and r["groups"][1]["selected"] == ISO[2:]
    # the single-precision close of 5 (280.67999...) rounds to 280.68 and falls at the edge, in the upper group
    r = run(store, {"type": "count"}, split_by={"type": "buckets", "value": "close", "edges": [280.68]})
    assert [(s["group"], s["dates"]) for s in r["split"]] == [("below 280.68", ISO[:5]), ("280.68 or more", ISO[5:])]


def test_path_with_a_zero_reference_has_no_steps_but_a_length(store):
    m = run(store, {"type": "path", "from": "open", "to": "10:00", "step_minutes": 30,
                    "relative_to": {"type": "math", "op": "subtract", "of": ["open", "open"]}})["measure"]
    assert (m["n"], m["left_out"], m["length_minutes"], m["steps"]) == (0, 8, 30, [])
    # a window that does not exist leaves the session out: 13:30 to close on the early close (4)
    m = run(store, {"type": "path", "from": "13:30", "to": "close", "step_minutes": 30})["measure"]
    assert (m["n"], m["left_out"], m["length_minutes"]) == (4, 4, 150)


def test_a_streak_stops_at_an_unknown_session(store):
    c = {"type": "compare", "left": {"type": "vix", "day": 0}, "op": ">", "right": 10}  # T T T ? T T T T
    assert values(store, {"type": "streak", "of": c, "ending_day": 0}) == [1, 2, 3, 0, 1, 2, 3, 4]


def test_period_close(store):
    def pc(unit, offset):
        return values(store, {"type": "period_close", "unit": unit, "offset": offset})
    # December 2015 ends with 1 (199), November 2024 with 4 (104.0); March 2025 has not ended in the stored history
    assert pc("month", 0) == [199, 199, 104.0, 104.0, 104.0, None, None, None]
    assert pc("month", -1) == [None] * 8  # no session in November 2015, October 2024 or February 2025
    assert pc("quarter", 0) == [199, 199, 104.0, 104.0, 104.0, None, None, None]
    # weeks run Monday to Sunday: 6 and 7 are in the week after 5's
    assert pc("week", 0) == [199, 199, 104.0, 104.0, 104.0, 280.68, None, None]
    assert pc("week", -1) == [None] * 6 + [280.68, 280.68]
    assert pc("year", -1) == [None] * 5 + [104.0] * 3
    assert pc("year", 1) == [None] * 8  # 2016 has no session; 2025 has not ended
    assert pc("year", 9) == [104.0, 104.0] + [None] * 6  # 2015 + 9 = 2024


def test_dates_condition(store):
    dates = ["2024-11-27", "2025-03-10", "2020-01-01"]
    assert truth(store, {"type": "dates", "dates": dates}) == [False, False, False, True, False, False, True, False]
    assert truth(store, {"type": "dates", "dates": dates, "day": -1}) == [None, False, False, False, True, False, False, True]


def test_an_unknown_symbol_and_an_entry_moment_are_refused(store):
    with pytest.raises(ValueError, match="no daily record for 'QQQ'"):
        study.calculate(S.Study.model_validate({"symbol": "QQQ", "measure": {"type": "count"}}), store)
    plan = S.Study.model_validate({"symbol": "SPY", "where": [{"type": "compare", "left": {"type": "price", "at": "entry-15"}, "op": ">", "right": "open"}],
                                   "measure": {"type": "count"}})
    with pytest.raises(ValueError, match="entry"):
        study.calculate(plan, store)


def test_more_measures_are_not_calculated(store):
    r = run(store, {"type": "count"}, more_measures=[{"type": "statistics", "value": "close"}])
    assert r["measure"]["type"] == "count" and set(r) == {"sessions", "conditions", "selected", "not_evaluable", "measure"}


def test_a_moment_in_a_zone_on_its_clock_change_day_is_read_with_fold_0(tmp_path):
    st = make_store(tmp_path, "SPY", settlement="physical", exercise="american")
    st.write_daily("SPY", _daily({date(2025, 3, 9): (1, 1, 1, 1, 1), date(2024, 11, 3): (1, 1, 1, 1, 1)}))
    t = study.tables(st, "SPY")
    from zoneinfo import ZoneInfo
    chi, ny = ZoneInfo("America/Chicago"), ZoneInfo("America/New_York")
    want = []
    for d in t.dates_pl.to_list():  # 2024-11-03 (01:30 happens twice), 2025-03-09 (02:30 does not exist)
        hh, mm = (1, 30) if d.month == 11 else (2, 30)
        x = datetime(d.year, d.month, d.day, hh, mm, tzinfo=chi).astimezone(ny)
        want.append((hh, mm, x.hour * 60 + x.minute))
    got = [int(t._zone_minutes(hh, mm, "America/Chicago")[i]) for i, (hh, mm, _) in enumerate(want)]
    assert got == [w[2] for w in want] == [90, 270]  # 01:30 CDT = 01:30 EST; 02:30 CST = 04:30 EDT


def test_null_bars_are_dropped_first_and_a_null_volume_counts_zero(store, monkeypatch):
    base = store.read_minutes("SPY")
    extra = pl.DataFrame([
        {"ts": _ts(D[6], "12:00"), "open": 281.0, "high": None, "low": 1.0, "close": 281.0, "volume": 100.0},   # dropped
        {"ts": _ts(D[7], "11:00"), "open": 282.9, "high": 283.0, "low": 282.5, "close": 282.6, "volume": None},  # volume 0
        {"ts": _ts(D[3], "15:50"), "open": 101.0, "high": 101.0, "low": 101.0, "close": None, "volume": 1.0},   # dropped: 3 stays not whole
    ], schema=base.schema)
    monkeypatch.setattr(store, "read_minutes", lambda sym, *a, **k: pl.concat([base, extra]).sort("ts") if sym == "SPY" else base.clear())
    study.clear_cache()
    assert values(store, "low")[6] == 279.9
    assert values(store, {"type": "volume_between", "from": "open", "to": "close"})[7] == 300
    assert run(store, {"type": "count"})["sessions"]["with_minute_bars"] == 5
    # VWAP at 12:00 on 7: 09:30 and 10:00 bars weighted 100, the 11:00 bar (null volume -> 0 -> weight 1)
    tp = [(282.20 + 281.80 + 282.10) / 3, (283.00 + 281.00 + 282.90) / 3, (283.0 + 282.5 + 282.6) / 3]
    assert values(store, {"type": "vwap", "at": "12:00"})[7] == pytest.approx(round((tp[0] * 100 + tp[1] * 100 + tp[2]) / 201, 4))


# ----------------------------------------------------------------------------- round 4: an exact VWAP and `between`
VD = date(2025, 3, 11)  # a Tuesday, closing at 16:00


def _vwap_store(tmp_path, bars, close=100.0):
    """One whole minute session on VD: `bars` is [(HH:MM, price, volume)], each bar with high = low = close = price."""
    study.clear_cache()
    st = make_store(tmp_path, "SPY", settlement="physical", exercise="american")
    # V13: the daily volume must be at least the bars' sum / 1.5, or the bar volumes are not used (section 3); the weights
    # here go past 2**64
    st.write_daily("SPY", _daily({VD: (close, close, close, close, 1e30)}))
    rows = [{"ts": _ts(VD, hm), "open": p, "high": p, "low": p, "close": p, "volume": None if v is None else float(v)} for hm, p, v in bars]
    st.write_minutes("SPY", pl.DataFrame(rows, schema={"ts": pl.Datetime("us", "UTC"), "open": pl.Float64, "high": pl.Float64,
                                                       "low": pl.Float64, "close": pl.Float64, "volume": pl.Float64}))
    return st


def _vwap(st, at="09:32"):
    return values(st, {"type": "vwap", "at": at})[0]


# Two bars at 09:30 and 09:31 and one at 15:59 (so that the session is whole); the VWAP at 09:32 covers the first two.
# a = H + L + C in ten-thousandths; ticks = N / D with N = sum(a * w), D = 3 * sum(w).
@pytest.mark.parametrize("p2,w1,w2,want", [
    # a1 = 3 * 1_000_000; a2 = 3 * 1_000_001; w 1, 1: N = 6_000_003, D = 6: 1_000_000.5, a tie DOWN to the even 1_000_000
    (100.0001, 1, 1, 100.0),
    # a2 = 3 * 1_000_003: N = 6_000_009, D = 6: 1_000_001.5, a tie UP to the even 1_000_002
    (100.0003, 1, 1, 100.0002),
    # a2 = 3 * 1_000_001, w 500 / 501: N = 1_500_000_000 + 1_503_001_503 = 3_003_001_503, D = 3003:
    # 1_000_000 rem 1503, and 2 * 1503 = 3006 > 3003: just above half, up to 1_000_001
    (100.0001, 500, 501, 100.0001),
    # w 500 / 499: N = 1_500_000_000 + 1_497_001_497 = 2_997_001_497, D = 2997: rem 1497, 2994 < 2997: just below half, down
    (100.0001, 500, 499, 100.0),
    # w 500 / 500: N = 3_000_001_500, D = 3000: rem 1500, an exact tie, to the even 1_000_000
    (100.0001, 500, 500, 100.0),
])
def test_vwap_rounds_an_exact_tie_to_the_even_tick(tmp_path, p2, w1, w2, want):
    st = _vwap_store(tmp_path, [("09:30", 100.0, w1), ("09:31", p2, w2), ("15:59", 100.0, 1)])
    assert _vwap(st) == want


# Bar 1 at 100.0000 (a = 3_000_000), bar 2 at 100.0010 (a = 3_000_030): ticks = 1_000_000 + 10 * w2 / (w1 + w2).
@pytest.mark.parametrize("v1,v2,want", [
    (1, 0, 100.0005),       # volume 0 -> weight 1: 1_000_000 + 10 / 2 = 1_000_005
    (1, -5, 100.0005),      # a negative volume -> weight 1: the same
    (1, None, 100.0005),    # a null volume counts 0 -> weight 1: the same
    (2.5, 3.5, 100.0007),   # numpy.round: 2.5 -> 2, 3.5 -> 4: 1_000_000 + 40 / 6 = 1_000_006.67 -> 1_000_007
                            # (half up, 3 and 4, would give 40 / 7 = 5.71 -> 1_000_006; truncating, 2 and 3, 30 / 5 = 6)
    (0.4, 1.6, 100.0007),   # 0.4 -> 0 -> 1, 1.6 -> 2: 1_000_000 + 20 / 3 = 1_000_006.67 -> 1_000_007
])
def test_vwap_weights_from_odd_volumes(tmp_path, v1, v2, want):
    st = _vwap_store(tmp_path, [("09:30", 100.0, v1), ("09:31", 100.001, v2), ("15:59", 100.0, 1)])
    assert _vwap(st) == want


def _full_session(n_hi_extra):
    """390 bars 09:30 ... 15:59: 195 at 9999.9999 (ticks 99_999_999) and 195 at 9999.9998 (99_999_998), each with volume
    1e9; `n_hi_extra` puts one more share (+1, or -1 when negative) on the first bar of the upper (lower) price."""
    bars = []
    for j in range(390):
        hm = f"{(570 + j) // 60:02d}:{(570 + j) % 60:02d}"
        p = 9999.9999 if j % 2 == 0 else 9999.9998
        v = 1_000_000_000
        if (n_hi_extra > 0 and j == 0) or (n_hi_extra < 0 and j == 1):
            v += 1
        bars.append((hm, p, v))
    return bars


@pytest.mark.parametrize("extra,want", [
    # equal weights W = 1e9: ticks = (195 * 99_999_999 + 195 * 99_999_998) / 390 = 99_999_998.5, a tie: to the even 99_999_998.
    # N = 3 * W * 195 * 199_999_997 = 1.17e20, past int64 (9.22e18): the sums must be wider than 64 bits.
    (0, 9999.9998),
    # one more share on a bar at 99_999_999: ticks = 99_999_998.5 + 0.5 / (390 * W + 1), above half by 1.3e-12: up
    (1, 9999.9999),
    # one more share on a bar at 99_999_998: 99_999_998.5 - 0.5 / (390 * W + 1), below half: down
    (-1, 9999.9998),
])
def test_vwap_is_exact_past_64_bits(tmp_path, extra, want):
    st = _vwap_store(tmp_path, _full_session(extra), close=9999.9998)
    assert _vwap(st, "close") == want
    t = study.tables(st, "SPY")
    assert not t.vwap_ints()[3][0]  # this session takes the route of Python's whole numbers


@pytest.mark.parametrize("missing,low,value,high", [
    # session 0 (2015-12-30, close 201) has no previous close: a missing low, with value <= high true (300) and false (100)
    (0, {"type": "close", "day": -1}, "close", 300),
    (0, {"type": "close", "day": -1}, "close", 100),
    # session 7 (the last, close 283.5) has no next close: a missing high, with low <= value true (0) and false (300)
    (7, 0, "close", {"type": "close", "day": 1}),
    (7, 300, "close", {"type": "close", "day": 1}),
    # a missing value on session 7, with bounds in order (0 <= 1000) and not (1000, 0)
    (7, 0, {"type": "close", "day": 1}, 1000),
    (7, 1000, {"type": "close", "day": 1}, 0),
])
def test_between_is_unknown_when_any_of_the_three_has_no_value(store, missing, low, value, high):
    got = truth(store, {"type": "between", "low": low, "value": value, "high": high})
    assert got[missing] is None
    closes = [201, 199, 101.5, 103, 104.0, F32, 282, 283.5]
    for i in range(1, 7):  # the sessions with all three: known, by the plain comparisons
        lo = closes[i - 1] if isinstance(low, dict) else low
        x = closes[i + 1] if isinstance(value, dict) else closes[i]
        hi = closes[i + 1] if isinstance(high, dict) else high
        assert got[i] is (round(lo, 6) <= round(x, 6) <= round(hi, 6))
