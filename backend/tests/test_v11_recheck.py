"""V11: the second calculation of a price-history plan (strata.plan.recheck), against answers worked out by hand.

Every store here is tiny and written by hand: a few sessions, minute bars that are flat at one price except for the
minutes listed. The expected figures are worked out in the comments from those numbers and the rules of
docs/PLAN_CALCULATION.md (sections 1 to 8), never from another program.
"""
from __future__ import annotations

import math
from datetime import date, datetime, timezone

import numpy as np
import polars as pl
import pytest

from strata.core import calendar as cal
from strata.plan import recheck as R
from strata.plan import schema as S
from tests.helpers import make_store

SYM = "SPY"


# ----------------------------------------------------------------------------- building tiny stores
def _ts(d: date, minute: int) -> datetime:
    """The UTC start of the bar at New York minute of day `minute` on New York date d."""
    return datetime(d.year, d.month, d.day, minute // 60, minute % 60, tzinfo=cal.ET).astimezone(timezone.utc)


def _bars(d: date, first: int, last: int, base: float, over: dict | None = None, vol: float = 1000.0) -> list[tuple]:
    """Bars at minutes first..last (inclusive), each open = high = low = close = base with volume `vol`, except the
    minutes in `over`: minute -> (open, high, low, close, volume)."""
    over = over or {}
    return [(_ts(d, m), *over.get(m, (base, base, base, base, vol))) for m in range(first, last + 1)]


def _write(tmp, daily: list[tuple], bars: list[tuple], vix: list[tuple] | None = None):
    """daily: (date, open, high, low, close, volume); bars: (ts, open, high, low, close, volume)."""
    store = make_store(tmp, sym=SYM, settlement="physical", exercise="american")
    cols = ["date", "open", "high", "low", "close", "volume"]
    store.write_daily(SYM, pl.DataFrame(daily, schema=cols, orient="row"))
    if bars:
        store.write_minutes(SYM, pl.DataFrame(bars, schema=["ts", "open", "high", "low", "close", "volume"], orient="row")
                            .with_columns(pl.col("ts").cast(pl.Datetime("us", "UTC"))))
    if vix:
        store.write_daily("VIX", pl.DataFrame(vix, schema=cols, orient="row"), provider="cboe", obs="index")
    return store


def run(store, **plan) -> dict:
    return R.calculate(S.Study.model_validate({"symbol": SYM, **plan}), store)


def rows_of(store, *columns, where=(), period=None, order="date", limit=200) -> dict:
    """{date: [values]} of a `rows` measure, with the columns given as values."""
    plan = {"where": list(where), "measure": {"type": "rows", "order": order, "limit": limit,
                                              "columns": [{"label": f"c{k}", "value": v} for k, v in enumerate(columns)]}}
    if period:
        plan["period"] = period
    return {r["date"]: r["values"] for r in run(store, **plan)["measure"]["rows"]}


def col(store, value, **kw) -> dict:
    """{date: value} of one value over every session."""
    return {d: v[0] for d, v in rows_of(store, value, **kw).items()}


def close_to(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return math.isclose(a, b, rel_tol=0, abs_tol=1e-9)


def frequency(store, outcome, where=(), **kw) -> dict:
    return run(store, where=list(where), measure={"type": "frequency", "outcome": outcome}, **kw)


def cmp(left, op, right) -> dict:
    return {"type": "compare", "left": left, "op": op, "right": right}


@pytest.fixture(autouse=True)
def _fresh():
    R.clear_cache()
    yield
    R.clear_cache()


# ============================================================================= the main minute store
# i  date        day   minute bars                                         daily O / H / L / C / V
# 0  2024-03-07  Thu   none (daily only)                                   99   / 101   / 98    / 100   / 5e6
# 1  2024-03-08  Fri   570..959 at 100, see A                              100.1/ 101.5 / 98.5  / 100.5 / 4e6
# 2  2024-03-11  Mon   570..959 at 102, see B                              102.2/ 103   / 101   / 101   / 3e6
# 3  2024-03-12  Tue   570..899 at 101 (+ 600 high 110): NOT whole         101.1/ 104   / 100.5 / 103.5 / 3.5e6
# 4  2024-07-03  Wed   early close, 570..779 at 104 (+ 700 high 105)       104.1/ 105   / 103.9 / 104.2 / 1e6
# 5  2024-07-05  Fri   572..959 at 105, see C                              104.9/ 106   / 104.5 / 105.5 / 2e6
# A: 570 (100, 100.5, 99.9, 100.2, vol 2000); 600 high 101; 630 low 99; 650 high 101 AND low 99; 700 low 99
# B: 629 (102, 102.3, 102, 102.3); 640 high 103
# C: 572 (105, 105.6, 105, 105.3, vol 0); 900 high 106
# New York moved its clocks on 2024-03-10, London only on 2024-03-31: London 14:30 is New York 09:30 on 03-08 and
# 10:30 on 03-11. The VIX has a row on Saturday 2024-03-09 (99) that must never be used, and none on 2024-03-12.
D = [date(2024, 3, 7), date(2024, 3, 8), date(2024, 3, 11), date(2024, 3, 12), date(2024, 7, 3), date(2024, 7, 5)]
ISO = [d.isoformat() for d in D]


@pytest.fixture(scope="module")
def main(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("main")
    bars = []
    bars += _bars(D[1], 570, 959, 100.0, {570: (100.0, 100.5, 99.9, 100.2, 2000.0), 600: (100.0, 101.0, 100.0, 100.0, 1000.0),
                                          630: (100.0, 100.0, 99.0, 100.0, 1000.0), 650: (100.0, 101.0, 99.0, 100.0, 1000.0),
                                          700: (100.0, 100.0, 99.0, 100.0, 1000.0)})
    bars += _bars(D[2], 570, 959, 102.0, {629: (102.0, 102.3, 102.0, 102.3, 1000.0), 640: (102.0, 103.0, 102.0, 102.0, 1000.0)})
    bars += _bars(D[3], 570, 899, 101.0, {600: (101.0, 110.0, 101.0, 101.0, 1000.0)})
    bars += _bars(D[4], 570, 779, 104.0, {700: (104.0, 105.0, 104.0, 104.0, 1000.0)})
    bars += _bars(D[5], 572, 959, 105.0, {572: (105.0, 105.6, 105.0, 105.3, 0.0), 900: (105.0, 106.0, 105.0, 105.0, 1000.0)})
    daily = [(D[0], 99.0, 101.0, 98.0, 100.0, 5e6), (D[1], 100.1, 101.5, 98.5, 100.5, 4e6), (D[2], 102.2, 103.0, 101.0, 101.0, 3e6),
             (D[3], 101.1, 104.0, 100.5, 103.5, 3.5e6), (D[4], 104.1, 105.0, 103.9, 104.2, 1e6), (D[5], 104.9, 106.0, 104.5, 105.5, 2e6)]
    vix = [(date(2024, 3, 7), 14.0, 15.5, 13.5, 15.0, 0.0), (date(2024, 3, 8), 15.0, 16.5, 14.5, 16.0, 0.0),
           (date(2024, 3, 9), 99.0, 99.0, 99.0, 99.0, 0.0), (date(2024, 3, 11), 30.0, 36.0, 29.0, 35.0, 0.0),
           (date(2024, 7, 3), 12.5, 13.0, 11.0, 12.0, 0.0), (date(2024, 7, 5), 12.0, 13.5, 12.0, 13.0, 0.0)]
    return _write(tmp, daily, bars, vix)


def test_sessions_and_whole_minute_sessions(main):
    r = run(main, measure={"type": "count"})
    # four whole minute sessions: 1, 2, 4 (early close, 210 bars) and 5 (first bar 09:32 <= 09:45); 3 stops at 14:59
    assert r["sessions"] == {"in_period": 6, "first": ISO[0], "last": ISO[5], "with_minute_bars": 4}
    assert r["measure"] == {"type": "count", "selected": 6, "in_period": 6, "not_evaluable": 0, "evaluable": 6, "percent": 100.0}


def test_open_high_low_close_volume(main):
    # open: the first bar's open on a whole session (1: 100 not 100.1; 5: the 09:32 bar's 105), else the daily open
    assert col(main, "open") == dict(zip(ISO, [99.0, 100.0, 102.0, 101.1, 104.0, 105.0]))
    # high: highest bar high with the close (2: 103; 4: 105 not the daily); 3 is not whole: daily 104, the 110 bar ignored
    assert col(main, "high") == dict(zip(ISO, [101.0, 101.0, 103.0, 104.0, 105.0, 106.0]))
    # low: lowest bar low with the close: on 2 the bars never go below 102 but the close is 101
    assert col(main, "low") == dict(zip(ISO, [98.0, 99.0, 101.0, 100.5, 104.0, 105.0]))
    assert col(main, "close") == dict(zip(ISO, [100.0, 100.5, 101.0, 103.5, 104.2, 105.5]))
    assert col(main, "volume") == dict(zip(ISO, [5e6, 4e6, 3e6, 3.5e6, 1e6, 2e6]))
    # day offsets running off either end have no value
    assert col(main, "prev_close") == dict(zip(ISO, [None, 100.0, 100.5, 101.0, 103.5, 104.2]))
    assert col(main, {"type": "open", "day": 1}) == dict(zip(ISO, [100.0, 102.0, 101.1, 104.0, 105.0, None]))


def test_price_at_moments_early_close_and_a_session_without_bars(main):
    # 12:00: the close of the 11:59 bar; none on 0 and 3 (no whole minute bars), 104 on the early close
    assert col(main, "12:00") == dict(zip(ISO, [None, 100.0, 102.0, None, 104.0, 105.0]))
    # the open and the close always resolve, from the daily record where there are no bars
    assert col(main, {"type": "price", "at": "open"}) == col(main, "open")
    assert col(main, {"type": "price", "at": "close"}) == col(main, "close")
    # 13:30 is after the early close (13:00) of 4: no value there; 13:00 IS its close: 104.2
    assert col(main, "13:30")[ISO[4]] is None
    assert col(main, "13:00")[ISO[4]] == 104.2
    # close - 15: 15:45 normally, 12:45 on the early close
    assert col(main, {"type": "price", "at": {"anchor": "close", "minutes": -15}})[ISO[4]] == 104.0
    # open + 1 (09:31): the 09:30 bar's close on 1 (100.2); on 5 the first bar is 09:32, so no bar has m < 571
    p = col(main, {"type": "price", "at": "open+1"})
    assert p[ISO[1]] == 100.2 and p[ISO[5]] is None
    # 09:00 is before the open: outside every session
    assert set(col(main, "09:00").values()) == {None}
    # day -1: the previous session's price at 12:00
    assert col(main, {"type": "price", "at": "12:00", "day": -1}) == dict(zip(ISO, [None, None, 100.0, 102.0, None, 104.0]))


def test_clock_in_another_zone_across_a_daylight_saving_change(main):
    london = {"clock": "14:30", "zone": "Europe/London"}
    # 03-08: London GMT, New York EST: 14:30 London = 09:30 New York = the open (100.0)
    # 03-11: New York EDT, London still GMT: 14:30 London = 10:30 New York: the 10:29 bar's close, 102.3
    # 03-12 also 10:30 (no whole bars: no price); 07-03 and 07-05: both on summer time: 09:30 again
    t = col(main, {"type": "clock", "at": london})
    assert t == dict(zip(ISO, [570.0, 570.0, 630.0, 630.0, 570.0, 570.0]))
    p = col(main, {"type": "price", "at": london})
    assert p == dict(zip(ISO, [99.0, 100.0, 102.3, None, 104.0, 105.0]))
    # 14:00 London is 09:00 New York (outside the session) except on 03-11, where it is 10:00 (the 09:59 bar: 102)
    assert col(main, {"type": "price", "at": {"clock": "14:00", "zone": "Europe/London"}}) == dict(zip(ISO, [None, None, 102.0, None, None, None]))
    # 06:30 Pacific is 09:30 New York all year: the open
    assert col(main, {"type": "price", "at": {"clock": "06:30", "zone": "America/Los_Angeles"}}) == col(main, "open")
    # 23:30 Tokyo on the local date before is 09:30 or 10:30 New York: on 03-08 (EST) 23:30 JST 03-08 = 09:30 EST 03-08
    tk = col(main, {"type": "clock", "at": {"clock": "23:30", "zone": "Asia/Tokyo"}})
    assert tk[ISO[1]] == 570.0 and tk[ISO[2]] == 630.0  # 03-11 EDT: 23:30 JST = 10:30 EDT


def test_highest_lowest_and_time_of(main):
    def ext(kind, f, t):
        return col(main, {"type": kind, "from": f, "to": t})
    # open to close is the session's high and low (from the daily record on 0 and 3)
    assert ext("highest", "open", "close") == col(main, "high")
    assert ext("lowest", "open", "close") == col(main, "low")
    # 10:00 to 10:31 on 1: bars 600..630: high 101 (600), low 99 (630); 10:00 to 10:30 excludes 630: low 100
    assert ext("highest", "10:00", "10:31")[ISO[1]] == 101.0
    assert ext("lowest", "10:00", "10:31")[ISO[1]] == 99.0
    assert ext("lowest", "10:00", "10:30")[ISO[1]] == 100.0
    # 15:00 to the close on 2: bars at 102, together with the close 101: highest 102, lowest 101
    assert ext("highest", "15:00", "close")[ISO[2]] == 102.0
    assert ext("lowest", "15:00", "close")[ISO[2]] == 101.0
    # a window inside the session but on a session without whole bars: no value
    assert ext("highest", "10:00", "11:00")[ISO[3]] is None
    # a window whose end is not after its start: no value (London 14:30 is 10:30 on 03-11, after 10:00)
    assert ext("highest", {"clock": "14:30", "zone": "Europe/London"}, "10:00")[ISO[2]] is None
    # time_of high: first bar reaching the window's highest high: 1: 600 (650 ties later); 2: 640; 4: 700; 5: 900
    assert col(main, {"type": "time_of", "what": "high"}) == dict(zip(ISO, [None, 600.0, 640.0, None, 700.0, 900.0]))
    # time_of low: 1: 630 (650, 700 tie later); 2: the bars' low is 102 at every bar but the official close (101) is an
    # observation at the last minute, 15:59, merged into the 15:59 bar: 959; 4: 570 (close 104.2 is above the bars' 104);
    # 5: the first bar, 572
    assert col(main, {"type": "time_of", "what": "low"}) == dict(zip(ISO, [None, 630.0, 959.0, None, 570.0, 572.0]))
    assert col(main, {"type": "time_of", "what": "low", "from": "10:31"})[ISO[1]] == 650.0


def test_vwap_and_volume_between(main):
    # vwap at 09:32 on 1: bars 570 (tp (100.5 + 99.9 + 100.2) / 3 = 100.2, w 2000) and 571 (tp 100, w 1000):
    # (100.2 * 2000 + 100 * 1000) / 3000 = 100.13333.. -> 100.1333
    v = col(main, {"type": "vwap", "at": "09:32"})
    assert v[ISO[1]] == 100.1333
    # 5 at 09:34: bar 572 tp (105.6 + 105 + 105.3) / 3 = 105.3 with volume 0 -> weight 1; bar 573 tp 105, w 1000:
    # (105.3 + 105000) / 1001 = 105.0002997.. -> 105.0003
    assert col(main, {"type": "vwap", "at": "09:34"})[ISO[5]] == 105.0003
    # no bar before 09:30; no whole bars on 0 and 3
    assert v[ISO[0]] is None and v[ISO[3]] is None
    assert col(main, {"type": "vwap", "at": "open"})[ISO[1]] is None
    # volume of 09:30 to 09:32 on 1: 2000 + 1000
    vb = col(main, {"type": "volume_between", "from": "open", "to": "09:32"})
    assert vb[ISO[1]] == 3000.0 and vb[ISO[3]] is None


def test_change_level_math(main):
    gap = col(main, "gap_percent")
    assert gap[ISO[0]] is None  # no previous close
    assert close_to(gap[ISO[2]], (102.0 / 100.5 - 1) * 100)
    pts = col(main, {"type": "change", "from": "prev_close", "to": "open", "unit": "points"})
    assert close_to(pts[ISO[2]], 1.5)
    # level: 1% above the open of 1 = 101.0; 1/3 point above 100 = 100.3333 (rounded to 4 decimals)
    assert col(main, {"type": "level", "base": "open", "percent": 1})[ISO[1]] == 101.0
    assert col(main, {"type": "level", "base": "open", "points": 1 / 3})[ISO[1]] == 100.3333
    # math on session 2 (open 102, close 101)
    m = lambda op, *of: col(main, {"type": "math", "op": op, "of": list(of)})[ISO[2]]  # noqa: E731
    assert m("add", "open", "close", 1) == 204.0
    assert m("subtract", "close", "open") == -1.0
    assert m("multiply", "open", 2) == 204.0
    assert close_to(m("divide", "close", "open"), 101.0 / 102.0)
    assert m("min", "open", "close", 101.5) == 101.0
    assert m("max", "open", "close") == 102.0
    assert m("abs", {"type": "math", "op": "subtract", "of": ["close", "open"]}) == 1.0
    assert m("negate", "open") == -102.0
    zero = {"type": "math", "op": "subtract", "of": ["open", "open"]}
    assert m("divide", "close", zero) is None  # division by zero: no value
    assert col(main, {"type": "change", "from": zero, "to": "close"})[ISO[2]] is None  # percent from 0: no value
    assert col(main, {"type": "math", "op": "add", "of": ["prev_close", 1]})[ISO[0]] is None  # an input with none


def test_vix_is_taken_on_the_instruments_sessions(main):
    # default: the close of session i - 1. 0: no session before; 1: 03-07 15; 2: 03-08 16 (not the Saturday row 99);
    # 3: 03-11 35; 4: 03-12 has no VIX row; 5: 07-03 12
    assert col(main, "vix") == dict(zip(ISO, [None, 15.0, 16.0, 35.0, None, 12.0]))
    assert col(main, {"type": "vix", "field": "open", "day": 0})[ISO[0]] == 14.0
    assert col(main, {"type": "vix", "field": "high", "day": 0})[ISO[2]] == 36.0
    # where the VIX is above 30: only 3; an unknown VIX (0 and 4) leaves the session not evaluable
    r = run(main, where=[cmp("vix", ">", 30)], measure={"type": "count"})
    assert r["selected"] == [ISO[3]] and r["not_evaluable"] == [ISO[0], ISO[4]]
    assert r["conditions"] == [{"true": 1, "false": 3, "unknown": 2, "cumulative_true": 1}]


def test_first_time_touches_and_before(main):
    up1 = {"type": "level", "base": "open", "percent": 1}       # 1: 101.0
    down1 = {"type": "level", "base": "open", "percent": -1}    # 1: 99.0
    ft = col(main, {"type": "first_time", "event": {"type": "reaches", "level": up1, "side": "at_or_above"}})
    assert ft[ISO[1]] == 600.0 and ft[ISO[2]] is None and ft[ISO[0]] is None  # 2: 103.02 never reached (max 103)
    # "above" 101 is never met by a bar (highs at most 101)
    assert col(main, {"type": "first_time", "event": {"type": "reaches", "level": up1, "side": "above"}})[ISO[1]] is None
    assert col(main, {"type": "first_time", "event": {"type": "reaches", "level": down1, "side": "at_or_below"}})[ISO[1]] == 630.0

    def touches(level, side, **kw):
        return {d: t for d, t in zip(ISO, _truths(main, {"type": "touches", "level": level, "side": side, **kw}))}
    t = touches(up1, "at_or_above")
    # 0: daily only: daily high 101 >= 99.99 (open 99 + 1%) -> true; 1: bar 600; 2: 103.02 never and the close 101
    # is not above; 3: not whole: daily high 104 >= 102.111 -> true (the 110 bar is not used); 4: 105.04 never, close
    # 104.2; 5: 106.05 never, close 105.5
    assert t == dict(zip(ISO, [True, True, False, True, False, False]))
    # 1% above 101 is "above": 1 -> no bar is above 101, the close 100.5 is not -> false
    assert touches(up1, "above")[ISO[1]] is False
    # at or below 1 point under the open of 2 (101): no bar low reaches it, but the close (101) does -> true;
    # strictly below it: false
    one_under = {"type": "level", "base": "open", "points": -1}
    assert touches(one_under, "at_or_below")[ISO[2]] is True
    assert touches(one_under, "below")[ISO[2]] is False
    # a session with only a daily bar and a window that is not the whole session: unknown
    assert touches(up1, "at_or_above", **{"from": "10:00"})[ISO[0]] is None
    # 0: daily low 98 <= 98.01 (99 - 1%) -> true
    assert touches(down1, "at_or_below")[ISO[0]] is True
    # a window that starts after the early close: unknown on 4
    assert touches(up1, "at_or_above", **{"from": "13:30"})[ISO[4]] is None
    # a level with no value: unknown
    assert touches({"type": "level", "base": "prev_close", "percent": 1}, "at_or_above")[ISO[0]] is None

    def before(first, second, **kw):
        return dict(zip(ISO, _truths(main, {"type": "before", "first": first, "second": second, **kw})))
    a = {"type": "reaches", "level": up1, "side": "at_or_above"}
    b = {"type": "reaches", "level": down1, "side": "at_or_below"}
    # 1: a at 600, b at 630 -> true; 2, 4, 5: a never -> false; 0 and 3: not whole minute sessions -> unknown
    assert before(a, b) == dict(zip(ISO, [None, True, False, None, False, False]))
    assert before(b, a)[ISO[1]] is False  # t2 (600) < t1 (630)
    # from 10:45: both first hold in the 10:50 bar (high 101, low 99) -> unknown
    assert before(a, b, **{"from": "10:45"})[ISO[1]] is None
    # "above 101" never holds on 1 (bar highs reach 101 at most): as second -> true; as first -> false
    never = {"type": "reaches", "level": up1, "side": "above"}
    assert before(b, never)[ISO[1]] is True   # second never holds
    assert before(never, b)[ISO[1]] is False  # first never holds


def _truths(store, condition) -> list:
    """The truth of a condition on every session, from the per-condition counts of a one-session period each."""
    out = []
    for d in run(store, measure={"type": "count"})["selected"]:
        r = run(store, period={"start": d, "end": d}, where=[condition], measure={"type": "count"})
        c = r["conditions"][0]
        out.append(True if c["true"] else False if c["false"] else None)
    return out


def test_race(main):
    up1 = {"type": "reaches", "level": {"type": "level", "base": "open", "percent": 1}, "side": "at_or_above"}
    down1 = {"type": "reaches", "level": {"type": "level", "base": "open", "percent": -1}, "side": "at_or_below"}
    r = run(main, measure={"type": "race", "a": up1, "b": down1})["measure"]
    # 1: a 600, b 630 -> a first; 2, 4, 5: neither level is reached; 0 and 3: not whole -> not evaluable
    assert r == {"type": "race", "n": 4, "a_first": 1, "b_first": 0, "same_minute": 0, "neither": 3, "not_evaluable": 2,
                 "dates": {"a_first": [ISO[1]], "b_first": [], "same_minute": [], "neither": [ISO[2], ISO[4], ISO[5]]}}
    r = run(main, measure={"type": "race", "a": down1, "b": up1})["measure"]
    assert r["b_first"] == 1 and r["dates"]["b_first"] == [ISO[1]]
    # from 10:45 both are first met in the 10:50 bar
    r = run(main, measure={"type": "race", "a": up1, "b": down1, "from": "10:45"})["measure"]
    assert r["same_minute"] == 1 and r["dates"]["same_minute"] == [ISO[1]] and r["n"] == 4


def test_time_distribution(main):
    r = run(main, measure={"type": "time_distribution", "value": {"type": "time_of", "what": "high"}, "bucket_minutes": 30})["measure"]
    # time_of high: 1 600 (10:00-10:30), 2 640 (10:30-11:00), 4 700 (11:30-12:00), 5 900 (15:00-15:30); 0, 3 none
    assert r["n"] == 4 and r["no_value"] == 2
    assert r["values"] == [[ISO[1], 600], [ISO[2], 640], [ISO[4], 700], [ISO[5], 900]]
    assert len(r["buckets"]) == 13 and r["buckets"][0]["start"] == "09:30" and r["buckets"][-1]["end"] == "16:00"
    counts = {b["start"]: b["count"] for b in r["buckets"]}
    assert counts == {"09:30": 0, "10:00": 1, "10:30": 1, "11:00": 0, "11:30": 1, "12:00": 0, "12:30": 0, "13:00": 0,
                      "13:30": 0, "14:00": 0, "14:30": 0, "15:00": 1, "15:30": 0}
    assert r["buckets"][1]["share"] == 0.25
    # 60-minute buckets: 09:30, 10:30, ..., 15:30-16:00 (the last cut at 16:00)
    r = run(main, measure={"type": "time_distribution", "value": {"type": "time_of", "what": "high"}, "bucket_minutes": 60})["measure"]
    assert [(b["start"], b["end"]) for b in r["buckets"]][-1] == ("15:30", "16:00") and len(r["buckets"]) == 7
    # 600 in 09:30-10:30, 640 in 10:30-11:30, 700 in 11:30-12:30, 900 in 14:30-15:30
    assert [b["count"] for b in r["buckets"]] == [1, 1, 1, 0, 0, 1, 0]


def test_path_leaves_out_the_early_close_and_sessions_without_bars(main):
    r = run(main, measure={"type": "path", "from": "open", "to": "close", "step_minutes": 30})["measure"]
    # candidates: 1, 2, 5 (length 390) and 4 (early close, 210): the most common length is 390, so 4 is left out; 0 and
    # 3 have no whole bars. Offsets 0, 30, ..., 360, 390 (14 steps).
    assert r["length_minutes"] == 390 and r["n"] == 3 and r["left_out"] == 3
    steps = r["steps"]
    assert [s["offset_minutes"] for s in steps] == list(range(0, 391, 30))
    assert [s["label"] for s in steps][:3] == ["09:30", "10:00", "10:30"] and steps[-1]["label"] == "16:00"
    # session 1: every price 100 (open 100), the close 100.5 -> +0.5% at the end
    # session 2: open 102; at 10:30 the 10:29 bar's close 102.3; the close 101
    # session 5: open 105 (09:32 bar); all 105; the close 105.5
    at_1030 = [0.0, (102.3 / 102 - 1) * 100, 0.0]
    end = [(100.5 / 100 - 1) * 100, (101 / 102 - 1) * 100, (105.5 / 105 - 1) * 100]
    assert steps[0]["mean"] == 0.0 and steps[0]["n"] == 3
    assert close_to(steps[2]["mean"], sum(at_1030) / 3) and steps[2]["median"] == 0.0
    # sorted: -0.98 (2), 0.476 (5), 0.5 (1): the median is session 5's
    assert close_to(steps[-1]["mean"], sum(end) / 3) and close_to(steps[-1]["median"], end[2])
    assert close_to(steps[-1]["p10"], float(np.percentile(end, 10))) and close_to(steps[-1]["p90"], float(np.percentile(end, 90)))
    assert close_to(steps[-1]["p25"], float(np.percentile(end, 25))) and close_to(steps[-1]["p75"], float(np.percentile(end, 75)))


def test_path_between_moments_in_another_zone(main):
    # 14:30 to 15:30 London: 09:30 to 10:30 New York on 03-08, 07-03 and 07-05, 10:30 to 11:30 on 03-11: every length is
    # 60, but the starts differ, so the steps carry no clock label.
    r = run(main, measure={"type": "path", "from": {"clock": "14:30", "zone": "Europe/London"},
                           "to": {"clock": "15:30", "zone": "Europe/London"}, "step_minutes": 30})["measure"]
    assert r["n"] == 4 and r["left_out"] == 2 and r["length_minutes"] == 60
    assert [s["label"] for s in r["steps"]] == [None, None, None]
    # 03-11 starts at 102.3 (the 10:29 bar) and is at 102 at 11:00 and 11:30; the others do not move
    assert close_to(r["steps"][1]["mean"], (102 / 102.3 - 1) * 100 / 4)
    # relative to the previous close: session 0 has none in the period... 1 (prev close 100): 0%; 2: 102.3/100.5 - 1
    r = run(main, measure={"type": "path", "from": "open", "to": "10:00", "step_minutes": 15, "relative_to": "prev_close"})["measure"]
    # whole sessions 1, 2, 4, 5, all with length 30: offsets 0, 15, 30
    assert r["n"] == 4 and [s["offset_minutes"] for s in r["steps"]] == [0, 15, 30]
    first = [(100 / 100 - 1) * 100, (102 / 100.5 - 1) * 100, (104 / 103.5 - 1) * 100, (105 / 104.2 - 1) * 100]
    assert close_to(r["steps"][0]["mean"], sum(first) / 4)


def test_rows_on_the_main_store(main):
    r = run(main, where=[cmp({"type": "math", "op": "abs", "of": ["gap_percent"]}, ">=", 1)],
            measure={"type": "rows", "columns": [{"label": "gap", "value": "gap_percent"}, {"label": "move", "value": "open_to_close_percent"}],
                     "order": "first_column_desc", "limit": 10})
    # gaps: 1: 100/100 - 1 = 0; 2: 102/100.5 - 1 = +1.49%; 3: 101.1/101 - 1 = 0.099%; 4: 104/103.5 - 1 = 0.483%;
    # 5: 105/104.2 - 1 = 0.768%. Only 2 qualifies; 0 has no gap (not evaluable).
    m = r["measure"]
    assert m["total"] == 1 and m["columns"] == ["gap", "move"]
    assert m["rows"][0]["date"] == ISO[2]
    assert close_to(m["rows"][0]["values"][1], (101 / 102 - 1) * 100)
    assert r["not_evaluable"] == [ISO[0]]


# ============================================================================= rounding: a tie only after rounding
def test_a_tie_to_the_cent_after_rounding_to_four_decimals(tmp_path):
    t0, t1 = date(2024, 3, 13), date(2024, 3, 14)
    # the daily record holds 280.68 in single precision: 280.679993; the minute bars hold 280.68 exactly
    store = _write(tmp_path, [(t0, 281.0, 281.5, 280.679993, 281.0, 1e6), (t1, 280.68, 280.68, 280.68, 280.679993, 1e6)],
                   _bars(t1, 570, 959, 280.68))
    one = {"start": t1.isoformat(), "end": t1.isoformat()}
    assert col(store, "close")[t1.isoformat()] == 280.68
    # the close equals the price at 15:00 (a bar's close)
    assert frequency(store, cmp("close", "==", "15:00"), period=one)["measure"]["k"] == 1
    # the low (bars 280.68, close 280.68) against the previous low (280.679993 -> 280.68): equal, not below
    m = frequency(store, cmp("low", "<", "prev_low"), period=one)["measure"]
    assert (m["k"], m["n"]) == (0, 1)
    assert frequency(store, cmp("low", "<=", "prev_low"), period=one)["measure"]["k"] == 1
    # the bars reach the close exactly; they are never above it, and the close is not above itself
    lvl = {"type": "level", "base": "close", "points": 0}
    assert frequency(store, {"type": "touches", "level": lvl, "side": "at_or_above"}, period=one)["measure"]["k"] == 1
    assert frequency(store, {"type": "touches", "level": lvl, "side": "above"}, period=one)["measure"]["k"] == 0


# ============================================================================= what makes a whole minute session
def test_whole_minute_session_boundaries(tmp_path):
    days = [date(2024, 4, 1), date(2024, 4, 2), date(2024, 4, 3), date(2024, 4, 4), date(2024, 7, 3), date(2024, 11, 29)]
    bars = []
    bars += _bars(days[0], 585, 959, 50.0)          # first bar 09:45: whole
    bars += _bars(days[0], 540, 540, 999.0)         # a pre-market bar: never used
    bars += _bars(days[0], 970, 970, 999.0)         # an after-hours bar: never used
    bars += _bars(days[1], 586, 959, 51.0)          # first bar 09:46: not whole
    bars += _bars(days[1], 560, 569, 51.0)          # pre-market bars do not make it whole
    bars += _bars(days[2], 570, 944, 52.0)          # last bar 15:44, ends 15:45 = 16:00 - 15: whole
    bars += _bars(days[3], 570, 943, 53.0)          # last bar 15:43: not whole
    bars += _bars(days[4], 570, 764, 54.0)          # early close: last bar 12:44, ends 12:45: whole
    bars += _bars(days[4], 800, 800, 999.0)         # after the early close: never used
    bars += _bars(days[5], 570, 763, 55.0)          # early close: last bar 12:43: not whole
    daily = [(d, 49.0, 60.0, 40.0, 50.0 + k, 1e6) for k, d in enumerate(days)]
    store = _write(tmp_path, daily, bars)
    r = run(store, measure={"type": "count"})
    assert r["sessions"]["with_minute_bars"] == 3
    iso = [d.isoformat() for d in days]
    # open: first bar's open on whole sessions, else the daily 49
    assert col(store, "open") == dict(zip(iso, [50.0, 49.0, 52.0, 49.0, 54.0, 49.0]))
    # high: bars with the close (the 999 bars are outside the session); else the daily 60
    assert col(store, "high") == dict(zip(iso, [50.0, 60.0, 52.0, 60.0, 54.0, 60.0]))
    # time_of high on the first: the 09:45 bar, the pre-market bar is not used
    assert col(store, {"type": "time_of", "what": "high"})[iso[0]] == 585.0
    # 15:50 on a whole session that stops at 15:44: the last bar before it (52)
    assert col(store, "15:50")[iso[2]] == 52.0


# ============================================================================= the daily store
# i  date        day  O      H      L      C    V        close > prev close   close > open
# 0  2019-12-30  Mon  100    101    99     100  1000     unknown              F
# 1  2019-12-31  Tue  100    102    99.5   101  1100     T                    T
# 2  2020-01-02  Thu  101    103    100    102  1200     T                    T
# 3  2020-01-03  Fri  102    102.5  100.5  101  1300     F                    F
# 4  2020-01-06  Mon  101    104    100.8  103  1400     T                    T
# 5  2020-01-07  Tue  103    105    102    104  1500     T                    T
# 6  2020-01-08  Wed  104    106    103.5  105  1600     T                    T
# 7  2020-04-01  Wed  106    106    103    104  1700     F                    F
# 8  2020-04-02  Thu  104    107    103.5  106  1800     T                    T
# 9  2021-07-02  Fri  106    108    105    107  1900     T                    T
# 10 2021-07-06  Tue  107.5  108    106    107  2000     F                    F
# 11 2021-07-09  Fri  107    109    106.5  108  2100     T                    T
DAILY = [
    (date(2019, 12, 30), 100.0, 101.0, 99.0, 100.0, 1000.0), (date(2019, 12, 31), 100.0, 102.0, 99.5, 101.0, 1100.0),
    (date(2020, 1, 2), 101.0, 103.0, 100.0, 102.0, 1200.0), (date(2020, 1, 3), 102.0, 102.5, 100.5, 101.0, 1300.0),
    (date(2020, 1, 6), 101.0, 104.0, 100.8, 103.0, 1400.0), (date(2020, 1, 7), 103.0, 105.0, 102.0, 104.0, 1500.0),
    (date(2020, 1, 8), 104.0, 106.0, 103.5, 105.0, 1600.0), (date(2020, 4, 1), 106.0, 106.0, 103.0, 104.0, 1700.0),
    (date(2020, 4, 2), 104.0, 107.0, 103.5, 106.0, 1800.0), (date(2021, 7, 2), 106.0, 108.0, 105.0, 107.0, 1900.0),
    (date(2021, 7, 6), 107.5, 108.0, 106.0, 107.0, 2000.0), (date(2021, 7, 9), 107.0, 109.0, 106.5, 108.0, 2100.0),
]
DI = [d[0].isoformat() for d in DAILY]
UP = cmp("close", ">", "prev_close")
GREEN = cmp("close", ">", "open")


@pytest.fixture(scope="module")
def daily(tmp_path_factory):
    return _write(tmp_path_factory.mktemp("daily"), DAILY, [])


def test_frequency_with_unknown_outcome_and_baseline(daily):
    m = frequency(daily, UP)["measure"]
    # outcome unknown on 0 (no previous close): in neither figure
    assert (m["k"], m["n"], m["unknown"]) == (8, 11, [DI[0]])
    assert m["misses"] == [DI[3], DI[7], DI[10]] and len(m["hits"]) == 8
    assert m["baseline"] == {"k": 8, "n": 11, "percent": 800 / 11}
    # where Monday: 0 (F) and 4 (T): 1 of 2; the baseline is over every session of the period: 8 green of 12
    m = frequency(daily, GREEN, where=[{"type": "weekday", "days": ["mon"]}])["measure"]
    assert (m["k"], m["n"], m["percent"]) == (1, 2, 50.0)
    assert m["baseline"] == {"k": 8, "n": 12, "percent": 800 / 12}


def test_condition_counts_cumulative_and_not_evaluable(daily):
    r = run(daily, where=[UP, {"type": "weekday", "days": ["mon", "tue", "wed"]}], measure={"type": "count"})
    # UP: true 8, false 3 (3, 7, 10), unknown 1 (0). Mon/Tue/Wed: 0, 1, 4, 5, 6, 7, 10 -> true 7, false 5.
    # both: 1, 4, 5, 6 (7 and 10 are not up); 0: UP unknown and Monday true -> not evaluable
    assert r["conditions"] == [{"true": 8, "false": 3, "unknown": 1, "cumulative_true": 8},
                               {"true": 7, "false": 5, "unknown": 0, "cumulative_true": 4}]
    assert r["selected"] == [DI[1], DI[4], DI[5], DI[6]] and r["not_evaluable"] == [DI[0]]
    # the percentage is of the evaluable sessions: 12 less the 1 not evaluable
    assert r["measure"] == {"type": "count", "selected": 4, "in_period": 12, "not_evaluable": 1, "evaluable": 11, "percent": 100 * 4 / 11}
    # a false condition written after an unknown one: still not evaluable (V13: every condition must be known, or the
    # session selected; before V13 a false condition made it evaluable)
    r = run(daily, where=[UP, {"type": "weekday", "days": ["fri"]}], measure={"type": "count"})
    assert r["not_evaluable"] == [DI[0]]  # 0 is a Monday: false, but UP is unknown on it


def test_three_valued_all_any_not(daily):
    unknown_on_0 = UP                                    # 0: unknown
    true_on_0 = {"type": "weekday", "days": ["mon"]}     # 0: true
    false_on_0 = {"type": "weekday", "days": ["fri"]}    # 0: false
    first = {"start": DI[0], "end": DI[0]}

    def truth(cond):
        c = run(daily, period=first, where=[cond], measure={"type": "count"})["conditions"][0]
        return True if c["true"] else False if c["false"] else None
    assert truth({"type": "all", "of": [unknown_on_0, true_on_0]}) is None
    assert truth({"type": "all", "of": [unknown_on_0, false_on_0]}) is False
    assert truth({"type": "all", "of": [true_on_0, true_on_0]}) is True
    assert truth({"type": "any", "of": [unknown_on_0, true_on_0]}) is True
    assert truth({"type": "any", "of": [unknown_on_0, false_on_0]}) is None
    assert truth({"type": "any", "of": [false_on_0, false_on_0]}) is False
    assert truth({"type": "not", "of": unknown_on_0}) is None
    assert truth({"type": "not", "of": false_on_0}) is True
    assert truth({"type": "between", "value": "prev_close", "low": 90, "high": 110}) is None
    assert truth({"type": "between", "value": "close", "low": 100, "high": 100}) is True  # both ends included


def test_weekday_month_on_day_and_offsets_off_the_ends(daily):
    def truths(cond):
        return dict(zip(DI, _truths(daily, cond)))
    # on_day -1 of green: 0 has no previous session -> unknown; 1 looks at 0 (F); 2 at 1 (T)
    t = truths({"type": "on_day", "day": -1, "condition": GREEN})
    assert [t[DI[k]] for k in range(4)] == [None, False, True, True]
    # inside on_day, day offsets count from the session looked at: on_day -1 of UP at 1 is UP at 0: unknown
    t = truths({"type": "on_day", "day": -1, "condition": UP})
    assert [t[DI[k]] for k in range(4)] == [None, None, True, True]
    # on_day +1 at the last session: unknown
    assert truths({"type": "on_day", "day": 1, "condition": GREEN})[DI[11]] is None
    # the previous session was a Friday: true on 4 (after 3) only... and on 10 (after 9, a Friday)
    t = truths({"type": "weekday", "days": ["fri"], "day": -1})
    assert [d for d, v in t.items() if v] == [DI[4], DI[10]] and t[DI[0]] is None
    t = truths({"type": "month", "months": [4], "day": 1})
    assert [d for d, v in t.items() if v] == [DI[6], DI[7]] and t[DI[11]] is None
    # offsets of hundreds of sessions: no value anywhere
    assert set(col(daily, {"type": "close", "day": -260}).values()) == {None}
    assert set(col(daily, {"type": "close", "day": 12}).values()) == {None}
    assert col(daily, {"type": "close", "day": 11})[DI[0]] == 108.0


def test_calendar_values(daily):
    fields = ["weekday", "month", "year", "day_of_month", "quarter", "trading_day_of_month", "trading_days_left_in_month"]
    got = rows_of(daily, *[{"type": "calendar", "field": f} for f in fields])
    # V13: the place in the EXCHANGE month (the calendar's trading days), not among the rows of D (before V13: 3 and 2 left)
    # 2020-01-06 (Mon): January 2020 trades on 21 days (Jan 1 and MLK Jan 20 closed): the third (01-02, 01-03, 01-06), 18 left
    assert got[DI[4]] == [1.0, 1.0, 2020.0, 6.0, 1.0, 3.0, 18.0]
    # 2019-12-31: the 21st and last of December 2019 (Dec 25 closed); 2020-04-02: second of April 2020's 21 (Good Friday
    # Apr 10 closed), 19 left; 2021-07-09: sixth of July 2021's 21 (Jul 5 closed), 15 left; 2021-07-02: second, 19 left
    assert got[DI[1]] == [2.0, 12.0, 2019.0, 31.0, 4.0, 21.0, 0.0]
    assert got[DI[8]][5:] == [2.0, 19.0] and got[DI[11]][5:] == [6.0, 15.0] and got[DI[9]][5:] == [2.0, 19.0]
    assert col(daily, {"type": "calendar", "field": "weekday", "day": -1})[DI[0]] is None


def test_streak_looked_at_from_each_session(daily):
    # c[j] = UP: [?, T, T, F, T, T, T, F, T, T, F, T]; run ending at j (0 at unknown / false):
    #        [0, 1, 2, 0, 1, 2, 3, 0, 1, 2, 0, 1]
    s0 = col(daily, {"type": "streak", "of": UP, "ending_day": 0})
    assert list(s0.values()) == [0.0, 1.0, 2.0, 0.0, 1.0, 2.0, 3.0, 0.0, 1.0, 2.0, 0.0, 1.0]
    # ending_day -1: the run up to the previous session; none on 0 (no previous session)
    s1 = col(daily, {"type": "streak", "of": UP, "ending_day": -1})
    assert list(s1.values()) == [None, 0.0, 1.0, 2.0, 0.0, 1.0, 2.0, 3.0, 0.0, 1.0, 2.0, 0.0]
    # ending_day +1 runs off the end on the last session
    assert col(daily, {"type": "streak", "of": UP, "ending_day": 1})[DI[11]] is None
    # the streak is counted on every session, not on those left after the other conditions: Wednesdays are 6 and 7,
    # their streaks up to the day before are 2 and 3
    r = run(daily, where=[{"type": "weekday", "days": ["wed"]}, cmp({"type": "streak", "of": UP, "ending_day": -1}, ">=", 2)],
            measure={"type": "count"})
    assert r["selected"] == [DI[6], DI[7]]
    # a streak of a condition with its own day offset: "the previous session was up", counted ending today
    s = col(daily, {"type": "streak", "of": {"type": "on_day", "day": -1, "condition": UP}, "ending_day": 0})
    assert list(s.values())[:5] == [0.0, 0.0, 1.0, 2.0, 0.0]


def test_rolling_looked_at_from_each_session(daily):
    def roll(stat, value, n, e):
        return col(daily, {"type": "rolling", "stat": stat, "value": value, "sessions": n, "ending_day": e})
    # closes 100, 101, 102 of sessions 0..2: at 2 with ending_day 0 over 3
    at2 = {s: roll(s, "close", 3, 0)[DI[2]] for s in ("mean", "max", "min", "sum", "median", "std")}
    assert at2 == {"mean": 101.0, "max": 102.0, "min": 100.0, "sum": 303.0, "median": 101.0, "std": 1.0}
    # ending_day -1 over 3 at 3: closes of 0, 1, 2 again; at 2 session -1 does not exist
    m = roll("mean", "close", 3, -1)
    assert m[DI[3]] == 101.0 and m[DI[2]] is None
    assert close_to(m[DI[4]], (101 + 102 + 101) / 3)
    # inside the rolling value, day offsets count from each session in turn: the mean of the previous close looked at
    # from 1 and 2 = (close 0 + close 1) / 2 = 100.5; at 1 it would need the close before 0: no value
    pm = roll("mean", "prev_close", 2, 0)
    assert pm[DI[2]] == 100.5 and pm[DI[1]] is None
    # a window that runs off the end
    assert roll("mean", "close", 2, 1)[DI[11]] is None
    # std of 101, 102, 101, 103 (sessions 1..4): mean 101.75, deviations -.75 .25 -.75 1.25, squares sum 2.75, / 3
    assert close_to(roll("std", "close", 4, 0)[DI[4]], math.sqrt(2.75 / 3))


def test_statistics_and_baseline(daily):
    move = {"type": "change", "from": "open", "to": "close", "unit": "points"}
    # moves: [0, 1, 1, -1, 2, 1, 1, -2, 2, 1, -0.5, 1]
    r = run(daily, where=[{"type": "weekday", "days": ["mon"]}], measure={"type": "statistics", "value": move})["measure"]
    # Mondays 0 (0) and 4 (2)
    assert r["n"] == 2 and r["mean"] == 1.0 and r["median"] == 1.0 and close_to(r["std"], math.sqrt(2))
    assert r["min"] == 0.0 and r["max"] == 2.0
    assert r["percentiles"] == {"10": 0.2, "25": 0.5, "75": 1.5, "90": 1.8}
    assert (r["share_positive"], r["share_negative"], r["share_zero"]) == (0.5, 0.0, 0.5)
    assert r["values"] == [[DI[0], 0.0], [DI[4], 2.0]] and r["no_value"] == 0
    # baseline: all 12: sum 6.5 -> mean 6.5 / 12; sorted -2 -1 -0.5 0 1 1 | 1 1 1 1 2 2 -> median 1
    assert r["baseline"]["n"] == 12 and close_to(r["baseline"]["mean"], 6.5 / 12) and r["baseline"]["median"] == 1.0
    # a value missing on a selected session is counted apart; one value: std null
    day = {"type": "change", "from": "prev_close", "to": "close", "unit": "points"}
    r = run(daily, where=[{"type": "weekday", "days": ["mon"]}], measure={"type": "statistics", "value": day, "percentiles": [12.5]})["measure"]
    assert r["n"] == 1 and r["no_value"] == 1 and r["std"] is None and r["mean"] == 2.0 and r["percentiles"] == {"12.5": 2.0}
    assert r["baseline"]["n"] == 11
    # nothing selected: every statistic null
    r = run(daily, where=[cmp("close", ">", 1000)], measure={"type": "statistics", "value": move})["measure"]
    assert r["n"] == 0 and r["mean"] is None and r["percentiles"]["10"] is None and r["share_zero"] is None


def test_period_reaches_outside_itself(daily):
    r = run(daily, period={"start": "2020-01-01", "end": "2020-12-31"}, where=[UP], measure={"type": "count"})
    # 2020: sessions 2..8; UP at 2 uses the close of 2019-12-31, outside the period: true
    assert r["sessions"] == {"in_period": 7, "first": DI[2], "last": DI[8], "with_minute_bars": 0}
    assert r["selected"] == [DI[2], DI[4], DI[5], DI[6], DI[8]] and r["not_evaluable"] == []
    r = run(daily, period={"start": "2030-01-01"}, measure={"type": "count"})
    assert r["sessions"] == {"in_period": 0, "first": None, "last": None, "with_minute_bars": 0} and r["measure"]["percent"] is None


def test_split_by_each_calendar_unit(daily):
    def split(unit):
        r = run(daily, measure={"type": "frequency", "outcome": GREEN}, split_by={"type": unit})
        assert "split_no_value" not in r
        return {g["group"]: (g["selected"], g["measure"]["k"], g["measure"]["n"]) for g in r["split"]}
    # green: [F, T, T, F, T, T, T, F, T, T, F, T]
    assert split("weekday") == {"Monday": (2, 1, 2), "Tuesday": (3, 2, 3), "Wednesday": (2, 1, 2), "Thursday": (2, 2, 2), "Friday": (3, 2, 3)}
    months = split("month")
    assert list(months) == [str(m) for m in range(1, 13)]
    assert months["1"] == (5, 4, 5) and months["4"] == (2, 1, 2) and months["7"] == (3, 2, 3) and months["12"] == (2, 1, 2)
    assert months["2"] == (0, 0, 0)
    assert split("quarter") == {"1": (5, 4, 5), "2": (2, 1, 2), "3": (3, 2, 3), "4": (2, 1, 2)}
    assert split("year") == {"2019": (2, 1, 2), "2020": (7, 5, 7), "2021": (3, 2, 3)}
    # an empty group reports a null percent
    r = run(daily, measure={"type": "frequency", "outcome": GREEN}, split_by={"type": "month"})
    assert r["split"][1]["measure"]["percent"] is None
    # only years with a session in the period
    r = run(daily, period={"start": "2020-01-01"}, measure={"type": "count"}, split_by={"type": "year"})
    assert [g["group"] for g in r["split"]] == ["2020", "2021"]


def test_split_by_buckets(daily):
    r = run(daily, measure={"type": "count"}, split_by={"type": "buckets", "value": "prev_close", "edges": [101.5, 105]})
    # previous closes: [-, 100, 101, 102, 101, 103, 104, 105, 104, 106, 107, 107]
    # below 101.5: 1, 2, 4; 101.5 to 105: 3, 5, 6, 8; 105 or more: 7 (exactly 105), 9, 10, 11; none: 0
    assert [(g["group"], g["selected"]) for g in r["split"]] == [("below 101.5", 3), ("101.5 to 105", 4), ("105 or more", 4)]
    assert r["split_no_value"] == 1


def test_groups_with_their_own_period_and_measure(daily):
    r = run(daily, where=[UP], measure={"type": "frequency", "outcome": GREEN},
            groups=[{"label": "Mondays", "where": [{"type": "weekday", "days": ["mon"]}]},
                    {"label": "2021", "period": {"start": "2021-01-01"}, "measure": {"type": "frequency", "outcome": cmp("close", ">", 107.5)}}])
    # the study itself: up sessions 1, 2, 4, 5, 6, 8, 9, 11 are all green: 8 of 8; 0 not evaluable
    assert (r["measure"]["k"], r["measure"]["n"]) == (8, 8) and r["not_evaluable"] == [DI[0]]
    assert r["conditions"] == [{"true": 8, "false": 3, "unknown": 1, "cumulative_true": 8}]
    g1, g2 = r["groups"]
    # Mondays: 0 (UP unknown, Monday) not evaluable; 4 selected and green
    assert g1["label"] == "Mondays" and g1["selected"] == [DI[4]] and g1["not_evaluable"] == [DI[0]]
    assert g1["conditions"] == [{"true": 8, "false": 3, "unknown": 1, "cumulative_true": 8},
                                {"true": 2, "false": 10, "unknown": 0, "cumulative_true": 1}]
    # the group's baseline is over its own evaluable sessions: the 12 of the period less 0 (not evaluable): 8 green of 11
    assert (g1["measure"]["k"], g1["measure"]["n"]) == (1, 1) and g1["measure"]["baseline"] == {"k": 8, "n": 11, "percent": 800 / 11}
    # 2021: sessions 9, 10, 11; up: 9 and 11; close > 107.5: 11 only -> 1 of 2; baseline over 2021: 1 of 3
    assert g2["sessions"] == {"in_period": 3, "first": DI[9], "last": DI[11], "with_minute_bars": 0}
    assert g2["selected"] == [DI[9], DI[11]] and g2["conditions"] == [{"true": 2, "false": 1, "unknown": 0, "cumulative_true": 2}]
    assert (g2["measure"]["k"], g2["measure"]["n"]) == (1, 2) and g2["measure"]["baseline"] == {"k": 1, "n": 3, "percent": 100 / 3}


def test_rows_ordering_with_missing_values(daily):
    fridays = [{"type": "weekday", "days": ["fri"]}]
    nxt = {"type": "close", "day": 1}

    def order(o, value=nxt, where=fridays, limit=200):
        r = run(daily, where=where, measure={"type": "rows", "columns": [{"label": "x", "value": value}], "order": o, "limit": limit})["measure"]
        return [(row["date"], row["values"][0]) for row in r["rows"]], r["total"]
    # Fridays 3 (next close 103), 9 (107), 11 (none: the last session)
    assert order("date") == ([(DI[3], 103.0), (DI[9], 107.0), (DI[11], None)], 3)
    assert order("date_desc")[0] == [(DI[11], None), (DI[9], 107.0), (DI[3], 103.0)]
    assert order("first_column")[0] == [(DI[3], 103.0), (DI[9], 107.0), (DI[11], None)]
    assert order("first_column_desc")[0] == [(DI[9], 107.0), (DI[3], 103.0), (DI[11], None)]
    assert order("first_column_desc", limit=1) == ([(DI[9], 107.0)], 3)
    # ties go by date ascending in both directions: July 2021 closes 107, 107, 108
    july = [{"type": "month", "months": [7]}]
    assert order("first_column", "close", july)[0] == [(DI[9], 107.0), (DI[10], 107.0), (DI[11], 108.0)]
    assert order("first_column_desc", "close", july)[0] == [(DI[11], 108.0), (DI[9], 107.0), (DI[10], 107.0)]


def test_the_cache_follows_the_files(tmp_path):
    store = _write(tmp_path, DAILY[:3], [])
    assert run(store, measure={"type": "count"})["sessions"]["in_period"] == 3
    store.write_daily(SYM, pl.DataFrame(DAILY[3:5], schema=["date", "open", "high", "low", "close", "volume"], orient="row"))
    assert run(store, measure={"type": "count"})["sessions"]["in_period"] == 5


# ============================================================================= the rewritten definition (V11 round 2)
def test_day_moves_the_whole_node_level_included(main):
    """Point 1: a `day` k means the node is looked at from session i + k, the level of a touches or first_time too."""
    up1 = {"type": "level", "base": "open", "percent": 1}  # session 1: 101.0; session 2: 103.02
    # on session 2, touches day -1 looks at session 1 with session 1's level (101.0): the 10:00 bar reaches it -> true.
    # (With session 2's level, 103.02, session 1's bars would never reach it.)
    t = dict(zip(ISO, _truths(main, {"type": "touches", "level": up1, "side": "at_or_above", "day": -1})))
    assert t[ISO[2]] is True
    # on session 0 there is no session before: unknown
    assert t[ISO[0]] is None
    # it is exactly on_day -1 of the same touches
    od = dict(zip(ISO, _truths(main, {"type": "on_day", "day": -1, "condition": {"type": "touches", "level": up1, "side": "at_or_above"}})))
    assert od == t
    # first_time day -1 on session 2: session 1 reaches its own 101.0 first at 10:00
    ft = col(main, {"type": "first_time", "event": {"type": "reaches", "level": up1, "side": "at_or_above"}, "day": -1})
    assert ft[ISO[2]] == 600.0 and ft[ISO[0]] is None
    # before day +1 on session 1 is session 2's before: neither 103.02 nor 100.98 is reached there -> first never: false
    a = {"type": "reaches", "level": up1, "side": "at_or_above"}
    b = {"type": "reaches", "level": {"type": "level", "base": "open", "percent": -1}, "side": "at_or_below"}
    bf = dict(zip(ISO, _truths(main, {"type": "before", "first": a, "second": b, "day": 1})))
    assert bf[ISO[0]] is True and bf[ISO[1]] is False and bf[ISO[5]] is None  # 0 looks at 1 (a at 600, b at 630)


def test_a_window_that_does_not_exist(main):
    """Point 2: from 12:00 to 90 minutes before the close is 12:00-14:30 on a full day but 12:00-11:30 on the early
    close of 07-03 (session 4): there the window does not exist."""
    w = {"from": "12:00", "to": {"anchor": "close", "minutes": -90}}
    lvl = {"type": "level", "base": "open", "percent": 1}
    assert col(main, {"type": "highest", **w})[ISO[4]] is None
    assert col(main, {"type": "lowest", **w})[ISO[4]] is None
    assert col(main, {"type": "time_of", "what": "high", **w})[ISO[4]] is None
    assert col(main, {"type": "first_time", "event": {"type": "reaches", "level": 0, "side": "above"}, **w})[ISO[4]] is None
    vb = col(main, {"type": "volume_between", **w})
    assert vb[ISO[4]] is None and vb[ISO[1]] == 150 * 1000.0  # 12:00..14:29 on a full day: 150 bars of 1000
    # touches and before: unknown (before was false here, its first event never holding in an empty window)
    assert _truths(main, {"type": "touches", "level": lvl, "side": "at_or_above", **w})[4] is None
    ev = {"type": "reaches", "level": lvl, "side": "at_or_above"}
    assert _truths(main, {"type": "before", "first": ev, "second": ev, **w})[4] is None
    # race: not evaluable (it was counted as "neither"); 0 and 3 have no whole minute bars
    r = run(main, measure={"type": "race", "a": ev, "b": ev, **w})["measure"]
    assert r["not_evaluable"] == 3 and r["n"] == 3 and r["neither"] == 3 and ISO[4] not in r["dates"]["neither"]
    # path: left out; with every other whole session of length 150, the length is 150
    p = run(main, measure={"type": "path", "step_minutes": 30, **w})["measure"]
    assert p["n"] == 3 and p["left_out"] == 3 and p["length_minutes"] == 150


def test_a_window_that_exists_but_holds_no_observation(main):
    """Point 3: on 07-05 (session 5) the first bar is 09:32, so the window 09:30 to 09:32 exists and is empty."""
    w = {"from": "open", "to": "09:32"}
    assert _truths(main, {"type": "touches", "level": 0, "side": "above", **w})[5] is False
    assert col(main, {"type": "volume_between", **w})[ISO[5]] == 0.0
    assert col(main, {"type": "highest", **w})[ISO[5]] is None  # no observation: no value
    assert col(main, {"type": "time_of", "what": "low", **w})[ISO[5]] is None


def test_the_close_is_an_observation_at_the_last_minute(main, tmp_path):
    """Point 4: when a window ends at the close, the session's close is one more observation at minute C(d) - 1."""
    # session 2: every bar's low is at least 102; the close is 101. "At or below the close" is first met at 15:59, by the
    # close merged into the 15:59 bar; it was never met before the rewrite.
    reach_close = {"type": "reaches", "level": "close", "side": "at_or_below"}
    assert col(main, {"type": "first_time", "event": reach_close})[ISO[2]] == 959.0
    assert col(main, {"type": "first_time", "event": reach_close, "to": "15:59"})[ISO[2]] is None  # not the close: bars only
    up = {"type": "reaches", "level": {"type": "level", "base": "open", "percent": 5}, "side": "at_or_above"}  # never
    r = run(main, period={"start": ISO[2], "end": ISO[2]}, measure={"type": "race", "a": up, "b": reach_close})["measure"]
    assert r["dates"]["b_first"] == [ISO[2]]
    assert _truths(main, {"type": "before", "first": reach_close, "second": up})[2] is True
    # on the early close (session 4) the last minute is 12:59: the close 104.2 is the highest observation of 12:00 to the
    # close? no: the 11:40 bar is 105, outside; from 12:00 the bars are 104, so the highest is the close, at 12:59
    assert col(main, {"type": "highest", "from": "12:00", "to": "close"})[ISO[4]] == 104.2
    assert col(main, {"type": "time_of", "what": "high", "from": "12:00", "to": "close"})[ISO[4]] == 779.0
    # a whole session whose bars stop at 15:44: the close is an observation of its own at 15:59
    d = date(2024, 4, 3)
    store = _write(tmp_path, [(d, 52.0, 60.0, 40.0, 54.0, 1e6)], _bars(d, 570, 944, 52.0))
    one = col(store, {"type": "time_of", "what": "high"})
    assert one[d.isoformat()] == 959.0
    assert col(store, {"type": "highest", "from": "15:50", "to": "close"})[d.isoformat()] == 54.0  # no bar, only the close
    assert col(store, {"type": "highest", "from": "15:50", "to": "15:55"})[d.isoformat()] is None
    assert col(store, "high")[d.isoformat()] == 54.0 and col(store, "low")[d.isoformat()] == 52.0


def test_baselines_and_count_over_evaluable_sessions(daily):
    """Point 5: baselines over the evaluable sessions; `count` gains `evaluable`."""
    # where UP: session 0 is not evaluable. GREEN on 1..11: T T F T T T F T T F T = 8 of 11 (it was 8 of 12)
    m = frequency(daily, GREEN, where=[UP])["measure"]
    assert m["baseline"] == {"k": 8, "n": 11, "percent": 800 / 11}
    # statistics baseline: the moves (close - open) of 1..11: 1 1 -1 2 1 1 -2 2 1 -0.5 1 = 6.5 over 11
    move = {"type": "change", "from": "open", "to": "close", "unit": "points"}
    s = run(daily, where=[UP], measure={"type": "statistics", "value": move})["measure"]
    assert s["baseline"]["n"] == 11 and close_to(s["baseline"]["mean"], 6.5 / 11) and s["baseline"]["median"] == 1.0
    c = run(daily, where=[UP], measure={"type": "count"})["measure"]
    assert c == {"type": "count", "selected": 8, "in_period": 12, "not_evaluable": 1, "evaluable": 11, "percent": 800 / 11}
    # nothing evaluable: percent null
    c = run(daily, period={"start": DI[0], "end": DI[0]}, where=[UP], measure={"type": "count"})["measure"]
    assert c == {"type": "count", "selected": 0, "in_period": 1, "not_evaluable": 1, "evaluable": 0, "percent": None}


def test_split_groups_are_studies_of_their_own(daily):
    """Points 5 and 6: in a split each group's baseline and count are of the group's own sessions; each entry carries
    the group's selected dates."""
    # weekdays of D: Mon 0, 4; Tue 1, 5, 10; Wed 6, 7; Thu 2, 8; Fri 3, 9, 11. UP: [?, T, T, F, T, T, T, F, T, T, F, T]
    r = run(daily, where=[UP], measure={"type": "count"}, split_by={"type": "weekday"})
    got = {g["group"]: (g["selected"], g["dates"], g["measure"]) for g in r["split"]}
    assert got["Monday"] == (1, [DI[4]], {"type": "count", "selected": 1, "in_period": 2, "not_evaluable": 1, "evaluable": 1, "percent": 100.0})
    assert got["Tuesday"] == (2, [DI[1], DI[5]], {"type": "count", "selected": 2, "in_period": 3, "not_evaluable": 0, "evaluable": 3, "percent": 200 / 3})
    assert got["Friday"][:2] == (2, [DI[9], DI[11]]) and got["Friday"][2]["in_period"] == 3
    # frequency of GREEN by weekday: the Tuesday baseline is over Tuesdays 1, 5, 10 (T, T, F): 2 of 3; Monday's over 4 only
    r = run(daily, where=[UP], measure={"type": "frequency", "outcome": GREEN}, split_by={"type": "weekday"})
    base = {g["group"]: g["measure"]["baseline"] for g in r["split"]}
    assert base["Tuesday"] == {"k": 2, "n": 3, "percent": 200 / 3} and base["Monday"] == {"k": 1, "n": 1, "percent": 100.0}
    assert base["Wednesday"] == {"k": 1, "n": 2, "percent": 50.0}  # 6 green, 7 not
    # buckets of the previous close: below 101.5: 1, 2, 4; 101.5 to 105: 3, 5, 6, 8; 105 or more: 7, 9, 10, 11; 0: none
    r = run(daily, where=[UP], measure={"type": "count"}, split_by={"type": "buckets", "value": "prev_close", "edges": [101.5, 105]})
    got = [(g["group"], g["dates"], g["measure"]["in_period"], g["measure"]["evaluable"], g["measure"]["percent"]) for g in r["split"]]
    assert got == [("below 101.5", [DI[1], DI[2], DI[4]], 3, 3, 100.0), ("101.5 to 105", [DI[5], DI[6], DI[8]], 4, 4, 75.0),
                   ("105 or more", [DI[9], DI[11]], 4, 4, 50.0)]
    assert r["split_no_value"] == 0  # session 0 has no previous close but is not selected


def test_bucket_edges_use_the_six_decimal_rule_and_group_periods_replace(daily):
    """Point 8."""
    # previous close less 0.0000004: 105 - 0.0000004 rounds to 105.000000, so session 7 is "105 or more", not below it
    almost = {"type": "math", "op": "subtract", "of": ["prev_close", 0.0000004]}
    r = run(daily, measure={"type": "count"}, split_by={"type": "buckets", "value": almost, "edges": [105]})
    assert [(g["group"], g["selected"]) for g in r["split"]] == [("below 105", 7), ("105 or more", 4)]
    # a group's period replaces the study's: its end alone, with the start left open, reaches back before the study's start
    r = run(daily, period={"start": "2020-01-01"}, measure={"type": "count"},
            groups=[{"label": "old", "period": {"end": "2019-12-31"}}, {"label": "all", "period": {}}])
    assert r["sessions"]["in_period"] == 10  # sessions 2..11
    assert r["groups"][0]["sessions"] == {"in_period": 2, "first": DI[0], "last": DI[1], "with_minute_bars": 0}
    assert r["groups"][1]["sessions"]["in_period"] == 12


def test_the_volatility_index_named_by_the_metadata(tmp_path):
    """Point 7: the instrument's metadata names VXN; its values are rounded to 4 decimals; a null field gives none."""
    from strata.data.store import SymbolMeta
    d0, d1, d2 = date(2024, 3, 11), date(2024, 3, 12), date(2024, 3, 13)
    store = _write(tmp_path, [(d, 100.0, 101.0, 99.0, 100.0, 1e6) for d in (d0, d1, d2)], [],
                   vix=[(d0, 20.0, 21.0, 19.0, 20.0, 0.0), (d1, 20.0, 21.0, 19.0, 20.0, 0.0), (d2, 20.0, 21.0, 19.0, 20.0, 0.0)])
    store.upsert_symbol(SymbolMeta(symbol=SYM, kind="etf", exercise="american", settlement="physical", multiplier=100.0, provider="test",
                                   vol_index="VXN"))
    vxn = pl.DataFrame([(d0, 30.0, 31.0, 29.0, 30.123456, 0.0), (d1, None, 32.0, 28.0, 31.0, 0.0)],
                       schema={"date": pl.Date, **{c: pl.Float64 for c in ("open", "high", "low", "close", "volume")}}, orient="row")
    store.write_daily("VXN", vxn, provider="cboe", obs="index")
    iso = [d.isoformat() for d in (d0, d1, d2)]
    # day -1 close: none on d0; d1: VXN 03-11 30.123456 -> 30.1235; d2: 31 (not VIX's 20)
    assert col(store, "vix") == dict(zip(iso, [None, 30.1235, 31.0]))
    # the open of 03-12 is null: no value; 03-13 has no VXN row: no value
    assert col(store, {"type": "vix", "field": "open", "day": 0}) == dict(zip(iso, [30.0, None, None]))


def test_path_with_no_usable_session(main):
    """Point 9: relative_to equal to 0 leaves every session out: n 0, steps [], the length still the most common one;
    with no window anywhere the length is null."""
    r = run(main, measure={"type": "path", "from": "open", "to": "close", "step_minutes": 30, "relative_to": 0})["measure"]
    assert r == {"type": "path", "n": 0, "left_out": 6, "length_minutes": 390, "steps": []}
    r = run(main, measure={"type": "path", "from": "close", "to": "close"})["measure"]
    assert r == {"type": "path", "n": 0, "left_out": 6, "length_minutes": None, "steps": []}


def test_streak_stops_at_unknown(main):
    """Point 10: the VIX is unknown on session 4 (no row): a streak of "VIX above 10" ending there is 0, and the one
    ending on 5 counts only 5."""
    s = col(main, {"type": "streak", "of": cmp({"type": "vix", "day": 0}, ">", 10), "ending_day": 0})
    # VIX day 0: 15, 16, 35, none, 12, 13 -> runs 1, 2, 3, 0, 1, 2
    assert list(s.values()) == [1.0, 2.0, 3.0, 0.0, 1.0, 2.0]


def test_a_clock_time_that_occurs_twice_is_the_first(tmp_path):
    """Point 11: Tehran left summer time at midnight between 2018-09-21 and 09-22, so 23:30 on 09-21 happened twice:
    at 15:00 and at 16:00 New York time. fold=0 is the first: 15:00."""
    d = date(2018, 9, 21)
    store = _write(tmp_path, [(d, 100.0, 101.0, 99.0, 100.0, 1e6)], [])
    assert col(store, {"type": "clock", "at": {"clock": "23:30", "zone": "Asia/Tehran"}})[d.isoformat()] == 900.0


def test_null_prices_and_volumes_in_the_bars(tmp_path):
    """Point 12: a bar with a null price is dropped before anything else (so it cannot make a session whole); a null
    volume is 0."""
    d0, d1 = date(2024, 4, 1), date(2024, 4, 2)
    store = _write(tmp_path, [(d0, 49.0, 60.0, 40.0, 50.0, 1e6), (d1, 49.0, 60.0, 40.0, 51.0, 1e6)],
                   _bars(d0, 571, 959, 50.0) + _bars(d1, 586, 959, 51.0))
    real = store.read_minutes

    def with_nulls(symbol, *a, **kw):
        extra = pl.DataFrame([(_ts(d0, 570), 70.0, 70.0, 70.0, None, 5.0), (_ts(d1, 575), 51.0, 51.0, 51.0, None, 5.0),
                              (_ts(d0, 600), 50.0, 50.0, 50.0, 50.0, None)],
                             schema={"ts": pl.Datetime("us", "UTC"), "open": pl.Float64, "high": pl.Float64, "low": pl.Float64,
                                     "close": pl.Float64, "volume": pl.Float64}, orient="row")
        frame = real(symbol, *a, **kw)
        frame = frame.filter(~((pl.col("ts") == _ts(d0, 600)))).with_columns(pl.col("volume").cast(pl.Float64))
        return pl.concat([frame.select(extra.columns).cast(extra.schema), extra]).sort("ts")
    store.read_minutes = with_nulls
    iso = [d0.isoformat(), d1.isoformat()]
    r = run(store, measure={"type": "count"})
    # d0: the 09:30 bar has a null close and is dropped; the first bar is 09:31: whole. d1: the 09:35 bar is dropped;
    # the first is 09:46: not whole
    assert r["sessions"]["with_minute_bars"] == 1
    assert col(store, "open") == dict(zip(iso, [50.0, 49.0]))  # not the dropped bar's 70
    # 10:00 to 10:02 on d0: the 10:00 bar's volume is null (0) and the 10:01 bar's is 1000
    assert col(store, {"type": "volume_between", "from": "10:00", "to": "10:02"})[iso[0]] == 1000.0


def test_period_close(daily):
    """Point 13: the close of the last session of a calendar period, once that period has ended in the history."""
    def pc(unit, offset):
        return col(daily, {"type": "period_close", "unit": unit, "offset": offset})
    m = pc("month", -1)
    # session 4 (2020-01-06): December 2019 ended with session 1 (101); session 0 (December 2019): November has none
    assert m[DI[4]] == 101.0 and m[DI[0]] is None
    # 2020-04-01 (7): March 2020 has no session: none
    assert m[DI[7]] is None
    m = pc("month", 0)
    # April 2020 ends with session 8 (106) and later sessions exist; July 2021 is the last month stored: not ended
    assert m[DI[7]] == 106.0 and m[DI[8]] == 106.0 and m[DI[11]] is None and m[DI[9]] is None
    # weeks run Monday to Sunday: the week before 2020-01-06 is 12-30..01-05, ending with 01-03 (101)
    assert pc("week", -1)[DI[4]] == 101.0
    assert pc("week", 0)[DI[2]] == 101.0  # 2020-01-02's own week also ends with 01-03
    # the next quarter after Q1 2020 is Q2 2020 (last session 04-02: 106); after Q2 2020 there is none stored
    q = pc("quarter", 1)
    assert q[DI[2]] == 106.0 and q[DI[7]] is None
    assert pc("year", -1)[DI[9]] == 106.0 and pc("year", 0)[DI[11]] is None and pc("year", 0)[DI[0]] == 101.0


def test_dates_condition(daily):
    """Point 13: `dates`, with and without a day."""
    r = run(daily, where=[{"type": "dates", "dates": ["2020-01-03", "2020-01-04"]}], measure={"type": "count"})
    assert r["selected"] == [DI[3]] and r["not_evaluable"] == []
    # day -1: the session after a listed one; on session 0 there is no session before: unknown
    r = run(daily, where=[{"type": "dates", "dates": ["2020-01-03", "2021-07-09"], "day": -1}], measure={"type": "count"})
    assert r["selected"] == [DI[4]] and r["not_evaluable"] == [DI[0]]


def test_only_the_first_measure_is_calculated(daily):
    """Point 14: `more_measures` is the caller's business."""
    r = run(daily, measure=[{"type": "count"}, {"type": "frequency", "outcome": GREEN}])
    assert r["measure"]["type"] == "count" and set(r) == {"sessions", "conditions", "selected", "not_evaluable", "measure"}


def test_any_ticker_and_a_missing_daily_record(daily, tmp_path):
    """Point 15."""
    with pytest.raises(ValueError, match="no daily record for QQQ"):
        R.calculate(S.Study.model_validate({"symbol": "QQQ", "measure": {"type": "count"}}), daily)
    store = make_store(tmp_path, sym="ABC", settlement="physical", exercise="american")
    store.write_daily("ABC", pl.DataFrame(DAILY[:2], schema=["date", "open", "high", "low", "close", "volume"], orient="row"))
    r = R.calculate(S.Study.model_validate({"symbol": "ABC", "measure": {"type": "count"}}), store)
    assert r["sessions"]["in_period"] == 2


def test_an_entry_moment_is_refused(daily):
    """Point 16: "entry" only means something inside a backtest."""
    with pytest.raises(ValueError, match="entry"):
        run(daily, where=[cmp({"type": "price", "at": "entry-15"}, ">", "open")], measure={"type": "count"})


# ============================================================================= Ruling 1: VWAP in exact whole numbers
# Section 3, row `vwap`: with H, L, C in ten-thousandths (whole numbers) and w = numpy.round(volume) (1 when not
# positive; a null volume is 0, so 1): N = sum((H + L + C) * w), D = 3 * sum(w), ticks = N / D to the nearest whole
# number, an exact tie (2 * (N mod D) == D) to the even one; vwap = ticks / 10000.
VD = [date(2024, 5, 6), date(2024, 5, 7), date(2024, 5, 8), date(2024, 5, 9), date(2024, 5, 10), date(2024, 5, 13),
      date(2024, 5, 14), date(2024, 5, 15), date(2024, 5, 16), date(2024, 5, 17), date(2024, 5, 20)]


def _one_bar(p: float, vol) -> tuple:
    return (p, p, p, p, vol)


def _vwap_store(tmp, firsts: list[dict]):
    """One whole minute session per entry of `firsts` (dates VD), every bar at 100 with volume 1000 except the minutes
    given; the VWAP at 09:32 uses the bars at 570 and 571 only."""
    daily, bars = [], []
    for d, over in zip(VD, firsts):
        # V13: a daily volume at least the bars' sum / 1.5, or the bar volumes are not used (section 3)
        daily.append((d, 100.0, 200.0, 50.0, 100.0, 1e9))
        bars += _bars(d, 570, 959, 100.0, over)
    return _write(tmp, daily, bars)


def test_vwap_exact_ties_go_to_the_even_tick(tmp_path):
    store = _vwap_store(tmp_path, [
        # 0: 100.0000 (1000000) w 1 and 100.0001 (1000001) w 1: N = 3 * 2000001, D = 6, N / D = 1000000.5: a tie,
        #    the even one is 1000000 (DOWN) -> 100.0
        {570: _one_bar(100.0, 1.0), 571: _one_bar(100.0001, 1.0)},
        # 1: 100.0001 and 100.0002 w 1: N / D = 1000001.5: a tie, the even one is 1000002 (UP) -> 100.0002
        {570: _one_bar(100.0001, 1.0), 571: _one_bar(100.0002, 1.0)},
        # 2: 100.0000 w 1000001 and 100.0001 w 1000000: N / D = 1000000 + 1000000 / 2000001 = 1000000.49999975..
        #    just below half -> 1000000 -> 100.0
        {570: _one_bar(100.0, 1000001.0), 571: _one_bar(100.0001, 1000000.0)},
        # 3: 100.0000 w 1000000 and 100.0001 w 1000001: 1000000 + 1000001 / 2000001 = 1000000.50000025..
        #    just above half -> 1000001 -> 100.0001
        {570: _one_bar(100.0, 1000000.0), 571: _one_bar(100.0001, 1000001.0)},
        # 4: one bar (570) H 100.0001, L 100, C 100, w 1 (and 571 at 100, w 1000): N = 3000001 + 3000000 * 1000,
        #    D = 3 * 1001 = 3003; N / D = 3003000001 / 3003 = 1000000.000333.. -> 1000000 -> 100.0
        {570: (100.0, 100.0001, 100.0, 100.0, 1.0)},
        # 5: the tie of the ruling's example: 599.5812 w 1 and 599.5813 w 1: 5995812.5 -> 5995812 (even) -> 599.5812
        {570: _one_bar(599.5812, 1.0), 571: _one_bar(599.5813, 1.0)},
    ])
    v = col(store, {"type": "vwap", "at": "09:32"})
    assert [v[d.isoformat()] for d in VD[:6]] == [100.0, 100.0002, 100.0, 100.0001, 100.0, 599.5812]


def test_vwap_weights_are_whole_numbers(tmp_path):
    # 570 at 100 (1000000) with the volume under test (weight w); 571 at 101 (1010000) with volume 1 (w 1):
    # ticks = (1000000 * w + 1010000) / (w + 1)
    # w 1 (volume 0, -5, 0.4 -> 0): 2010000 / 2 = 1005000 -> 100.5
    # w 2 (volume 2.5 -> numpy.round 2, half to even): 3010000 / 3 = 1003333.33.. -> 1003333 -> 100.3333
    #   (were 2.5 rounded up to 3: 4010000 / 4 = 100.25; were it kept as 2.5: 3510000 / 3.5 = 100.2857)
    # w 4 (volume 3.5 -> 4): 5010000 / 5 = 1002000 -> 100.2 (were it 3: 100.25; kept as 3.5: 4510000 / 4.5 = 100.2222)
    # w 1 (volume 0.6 -> 1): 100.5
    vols = [0.0, -5.0, 0.4, 2.5, 3.5, 0.6]
    store = _vwap_store(tmp_path, [{570: _one_bar(100.0, v), 571: _one_bar(101.0, 1.0)} for v in vols])
    v = col(store, {"type": "vwap", "at": "09:32"})
    assert [v[d.isoformat()] for d in VD[:6]] == [100.5, 100.5, 100.5, 100.3333, 100.2, 100.5]


def test_vwap_a_null_volume_weighs_one(tmp_path):
    # the 570 bar's volume is null (0, so weight 1): as with volume 0 above, (1000000 + 1010000) / 2 -> 100.5
    store = _vwap_store(tmp_path, [{570: _one_bar(100.0, 7.0), 571: _one_bar(101.0, 1.0)}])
    real = store.read_minutes

    def with_null(symbol, *a, **kw):
        frame = real(symbol, *a, **kw).with_columns(pl.col("volume").cast(pl.Float64))
        return frame.with_columns(pl.when(pl.col("ts") == _ts(VD[0], 570)).then(None).otherwise(pl.col("volume")).alias("volume"))
    store.read_minutes = with_null
    assert col(store, {"type": "vwap", "at": "09:32"})[VD[0].isoformat()] == 100.5


def test_vwap_sums_wider_than_64_bits_are_exact(tmp_path):
    # 390 bars (570..959): 195 at A = 9999.9999 (99999999 ticks) with volume 1e9 + 1, then 195 at B = 9999.9998
    # (99999998) with volume 1e9 - 1. N = 3 * 195 * (A (1e9 + 1) + B (1e9 - 1)) = 585 * (1e9 (A + B) + (A - B))
    #   = 585 * 199999997000000001 = 116999998245000000585 (> 2**63 = 9223372036854775808: int64 would overflow);
    # D = 3 * 390e9 = 1170000000000. N / D = 199999997000000001 / 2e9 = 99999998.5000000005: just ABOVE the tie
    # (a double cannot hold that last 5e-10), so the answer is 99999999 -> 9999.9999 (a tie would give the even 9999.9998).
    d = VD[0]
    A, B = 9999.9999, 9999.9998
    over = {m: _one_bar(A, 1e9 + 1) for m in range(570, 765)} | {m: _one_bar(B, 1e9 - 1) for m in range(765, 960)}
    store = _write(tmp_path, [(d, A, A, B, B, 1e12)], _bars(d, 570, 959, A, over))
    N = 585 * 199999997000000001
    assert N == 116999998245000000585 and N > 2 ** 63
    assert col(store, {"type": "vwap", "at": "close"})[d.isoformat()] == 9999.9999
    # and the exact tie with equal volumes 1e9: (A + B) / 2 = 99999998.5 -> the even 99999998 -> 9999.9998;
    # N = 585 * 199999997 * 1e9 = 116999998245000000000, again past 64 bits
    over = {m: _one_bar(A, 1e9) for m in range(570, 765)} | {m: _one_bar(B, 1e9) for m in range(765, 960)}
    R.clear_cache()
    store2 = _write(tmp_path / "two", [(d, A, A, B, B, 1e12)], _bars(d, 570, 959, A, over))
    assert col(store2, {"type": "vwap", "at": "close"})[d.isoformat()] == 9999.9998


# ============================================================================= Ruling 2: `between` with a missing side
def test_between_is_unknown_when_any_side_has_no_value(daily):
    # session 0 has no previous close; its close is 100. Whatever the other comparison gives, the truth is unknown.
    first = {"start": DI[0], "end": DI[0]}

    def truth(cond):
        c = run(daily, period=first, where=[cond], measure={"type": "count"})["conditions"][0]
        return True if c["true"] else False if c["false"] else None
    missing = "prev_close"
    # missing low: value <= high true (100 <= 1000) and false (100 <= 50)
    assert truth({"type": "between", "value": "close", "low": missing, "high": 1000}) is None
    assert truth({"type": "between", "value": "close", "low": missing, "high": 50}) is None
    # missing high: low <= value true (50 <= 100) and false (1000 <= 100)
    assert truth({"type": "between", "value": "close", "low": 50, "high": missing}) is None
    assert truth({"type": "between", "value": "close", "low": 1000, "high": missing}) is None
    # missing value: the bounds in order (50 <= 1000) and reversed (1000 > 50)
    assert truth({"type": "between", "value": missing, "low": 50, "high": 1000}) is None
    assert truth({"type": "between", "value": missing, "low": 1000, "high": 50}) is None
    # and with all three present the two comparisons decide: true, false on either side
    assert truth({"type": "between", "value": "close", "low": 50, "high": 1000}) is True
    assert truth({"type": "between", "value": "close", "low": 1000, "high": 2000}) is False
    assert truth({"type": "between", "value": "close", "low": 0, "high": 50}) is False
