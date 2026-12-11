"""Every edge rule of docs/PLAN_CALCULATION.md, on tiny stores whose answer is worked out by hand.

Black-box: the expected figures come from the document and the arithmetic in the comment beside each assertion, never
from running a calculation. Every test runs both `strata.plan.study` and `strata.plan.recheck`. A test that fails because
a calculation contradicts the document stays here as a strict xfail naming the calculation and what is wrong.
Section numbers (§) are those of the document.
"""
from __future__ import annotations

import math
from datetime import date

import pytest

from strata.plan import schema as S
from strata.plan import validate
from tests.v11_edges_helpers import (CALCS, approx_dict, bar, build, calcs, cmp, column, columns, flat, iso, num, plan, price, run,
                                     sess, truth, weekdays, whole)

D = weekdays(15)  # 0 Tue 09-03, 1 Wed 09-04, 2 Thu 09-05, 3 Fri 09-06, 4 Mon 09-09, ... 8 Fri 09-13, 9 Mon 09-16, 13 Fri 09-20, 14 Mon 09-23
EARLY = date(2024, 11, 29)  # early close (13:00, C = 780)
EARLY2 = date(2024, 12, 24)  # early close
REG = date(2024, 11, 27)  # a regular Wednesday


def ds(*sessions) -> list[dict]:
    return list(sessions)


def plain(d, c, o=None, h=None, l=None, v=1e6):
    """A daily-only session (no minute bars)."""
    o = c if o is None else o
    return sess(d, o, max(o, c) if h is None else h, min(o, c) if l is None else l, c, v)


def assert_values(got: dict, want: dict):
    assert approx_dict(got, want), f"got {got}, want {want}"


# ============================================================================= §1 the data
@calcs()
def test_s1_vol_index_is_the_one_the_metadata_names(calc, tmp_path):
    # §1 "The volatility index of an instrument is the symbol its metadata names": SPY's metadata names VXN here, so `vix`
    # reads VXN (30, 31), not VIX (20, 21).
    st = build(tmp_path, [plain(D[0], 100), plain(D[1], 101)], vix={D[0]: {"close": 30}, D[1]: {"close": 31}}, vol_index="VXN",
               extra_index={"VIX": {D[0]: {"close": 20}, D[1]: {"close": 21}}})
    assert_values(column(calc, st, {"type": "vix", "field": "close", "day": 0}), {iso(D[0]): 30.0, iso(D[1]): 31.0})


@calcs()
def test_s1_vix_itself_when_the_metadata_names_none(calc, tmp_path):
    # §1 "VIX itself when the metadata names none".
    st = build(tmp_path, [plain(D[0], 100), plain(D[1], 101)], vix={D[0]: {"close": 20}, D[1]: {"close": 21}})
    assert_values(column(calc, st, {"type": "vix", "field": "close", "day": 0}), {iso(D[0]): 20.0, iso(D[1]): 21.0})


@calcs()
def test_s1_vix_rounded_to_4_decimals(calc, tmp_path):
    # §1 the VIX values are "rounded to 4 decimals": 15.12344 -> 15.1234, so vix == 15.1234 is true (unrounded, at 6
    # decimals 15.12344 != 15.1234 and it would be false).
    st = build(tmp_path, [plain(D[0], 100)], vix={D[0]: {"close": 15.12344}})
    assert truth(calc, st, cmp({"type": "vix", "day": 0}, "==", 15.1234)) == {iso(D[0]): True}


@calcs()
def test_s1_vix_null_field_gives_no_value(calc, tmp_path):
    # §1 "a row whose requested field is null gives no value": the open is null, the close is 15.
    st = build(tmp_path, [plain(D[0], 100)], vix={D[0]: {"open": None, "close": 15}})
    got = columns(calc, st, [{"type": "vix", "field": "open", "day": 0}, {"type": "vix", "field": "close", "day": 0}])
    assert got == {iso(D[0]): [None, 15.0]}


@calcs()
def test_s1_vix_missing_row_and_default_previous_session(calc, tmp_path):
    # §3 vix: "no value when there is no such row". The default day is -1. VIX rows on D0 (20), D2 (22), D3 (23); none on D1.
    # D0: no previous session -> none. D1: VIX of D0 = 20. D2: VIX of D1 missing -> none. D3: VIX of D2 = 22.
    st = build(tmp_path, [plain(d, 100) for d in D[:4]], vix={D[0]: {"close": 20}, D[2]: {"close": 22}, D[3]: {"close": 23}})
    assert_values(column(calc, st, {"type": "vix"}), {iso(D[0]): None, iso(D[1]): 20.0, iso(D[2]): None, iso(D[3]): 22.0})


@calcs()
def test_s1_vix_holiday_row_is_never_used(calc, tmp_path):
    # §3 vix: "the volatility index's daily row whose date is the date of session i + k of the instrument". The session
    # before 2024-09-03 is Friday 08-30 (09-02 is Labor Day). A VIX row dated 09-02 (99) exists and must not be used: 11.
    a, b = date(2024, 8, 30), date(2024, 9, 3)
    st = build(tmp_path, [plain(a, 100), plain(b, 101)], vix={a: {"close": 11}, date(2024, 9, 2): {"close": 99}, b: {"close": 13}})
    assert_values(column(calc, st, {"type": "vix", "day": -1}), {iso(a): None, iso(b): 11.0})


@calcs()
def test_s1_null_close_row_is_not_a_session(calc, tmp_path):
    # §1 "Rows with a null close are dropped. The sessions of the instrument are exactly the dates of D." D1 has a null close,
    # so the sessions are D0, D2; the previous close of D2 is D0's close (100); the period holds 2 sessions.
    st = build(tmp_path, [plain(D[0], 100), sess(D[1], 101, 101, 101, None), plain(D[2], 102)])
    r = run(calc, st, plan({"type": "rows", "columns": [{"label": "pc", "value": "prev_close"}]}))
    assert r["sessions"]["in_period"] == 2
    assert {x["date"]: x["values"][0] for x in r["measure"]["rows"]} == {iso(D[0]): None, iso(D[2]): 100.0}


@calcs()
def test_s1_daily_null_open_gives_no_value(calc, tmp_path):
    # §1 "A daily row with a null open, high, low or volume keeps no value for that field." D1 (no bars) has a null open:
    # open none, gap none, so gap > 0 is unknown.
    st = build(tmp_path, [plain(D[0], 100), sess(D[1], None, 102, 99, 101)])
    assert column(calc, st, "open")[iso(D[1])] is None
    assert truth(calc, st, cmp("gap_percent", ">", 0))[iso(D[1])] is None


@calcs()
def test_s1_daily_null_volume_gives_no_value(calc, tmp_path):
    # §1 a null daily volume keeps no value (it is not 0).
    st = build(tmp_path, [plain(D[0], 100, v=None), plain(D[1], 100, v=5)])
    assert column(calc, st, "volume") == {iso(D[0]): None, iso(D[1]): 5.0}


@calcs()
def test_s1_daily_null_high_makes_whole_day_touch_unknown(calc, tmp_path):
    # §1 null high keeps no value; §5 touches on a session without minute bars compares the daily high: no high -> unknown.
    st = build(tmp_path, [sess(D[0], 100, None, 99, 100.5)])
    assert column(calc, st, "high") == {iso(D[0]): None}
    assert truth(calc, st, {"type": "touches", "level": 100.2, "side": "at_or_above"}) == {iso(D[0]): None}


@calcs()
def test_s1_symbol_with_only_minute_bars_uses_the_derived_record(calc, tmp_path):
    # §1 "For a symbol with no stored daily dataset read_daily derives the record from the symbol's one-minute bars".
    # The derived close is the last bar's close (51, then 53); the previous close of D1 is 51.
    st = build(tmp_path, [sess(D[0], bars=whole(50, 51), no_daily=True), sess(D[1], bars=whole(52, 53), no_daily=True)], symbol="TST")
    got = columns(calc, st, ["close", "prev_close"], symbol="TST")
    assert got == {iso(D[0]): [51.0, None], iso(D[1]): [53.0, 51.0]}


@calcs()
def test_s1_symbol_without_any_row_is_refused(calc, tmp_path):
    # §1 "A symbol for which it gives no row has no session: a calculation refuses it and says so, it does not return an
    # empty result." TST has metadata and nothing stored.
    st = build(tmp_path, [], symbol="TST")
    with pytest.raises(Exception) as e:
        run(calc, st, plan({"type": "count"}, symbol="TST"))
    assert str(e.value).strip()


@calcs()
def test_s1_bars_outside_the_session_are_not_used(calc, tmp_path):
    # §1 "Only bars with 570 <= m < C(d) are used". A 09:29 bar (open 7, high 200, low 1) and a 16:00 bar (high 300, low 0.5)
    # are ignored: open = the 09:30 bar's open 100, high = max(bars 100, 101; close 101) = 101, low = 100.
    bars = [bar("09:29", 7, 200, 1, 100), flat("09:30", 100), flat("15:59", 101), bar("16:00", 101, 300, 0.5, 101)]
    st = build(tmp_path, [sess(D[0], 100, 300, 0.5, 101, bars=bars)])
    assert columns(calc, st, ["open", "high", "low"]) == {iso(D[0]): [100.0, 101.0, 100.0]}


@calcs()
def test_s1_early_close_drops_bars_after_13(calc, tmp_path):
    # §1 C(d) = 780 on an early close: the 13:00 bar (high 500) and later are not used. Bars 09:30 (100), 12:59 (101); the
    # close 101 -> high 101. The last bar 12:59 is m = 779, m + 1 = 780 >= 765: a whole minute session.
    bars = [flat("09:30", 100), flat("12:59", 101), bar("13:00", 101, 500, 101, 101), flat("15:59", 102)]
    st = build(tmp_path, [sess(EARLY, 100, 500, 100, 101, bars=bars)])
    r = run(calc, st, plan({"type": "rows", "columns": [{"label": "h", "value": "high"}]}))
    assert r["sessions"]["with_minute_bars"] == 1
    assert r["measure"]["rows"][0]["values"] == [101.0]


@calcs()
def test_s1_whole_session_first_bar_at_0945_but_not_0946(calc, tmp_path):
    # §1 whole minute session: first bar m <= 585. D0 first bar 09:45 (585): whole, price at 12:00 = the 11:00 bar's close 101.
    # D1 first bar 09:46 (586): not whole, price at 12:00 has no value.
    st = build(tmp_path, [sess(D[0], 100, 102, 100, 102, bars=whole(100, 102, flat("11:00", 101), first="09:45")),
                          sess(D[1], 100, 102, 100, 102, bars=whole(100, 102, flat("11:00", 101), first="09:46"))])
    r = run(calc, st, plan({"type": "rows", "columns": [{"label": "p", "value": price("12:00")}]}))
    assert r["sessions"]["with_minute_bars"] == 1
    assert {x["date"]: x["values"][0] for x in r["measure"]["rows"]} == {iso(D[0]): 101.0, iso(D[1]): None}


@calcs()
def test_s1_whole_session_last_bar_at_1544_but_not_1543(calc, tmp_path):
    # §1 last bar m + 1 >= C(d) - 15 = 945: 15:44 (944) is whole, 15:43 (943) is not.
    st = build(tmp_path, [sess(D[0], 100, 102, 100, 102, bars=whole(100, 102, flat("11:00", 101), last="15:44")),
                          sess(D[1], 100, 102, 100, 102, bars=whole(100, 102, flat("11:00", 101), last="15:43"))])
    r = run(calc, st, plan({"type": "rows", "columns": [{"label": "p", "value": price("12:00")}]}))
    assert r["sessions"]["with_minute_bars"] == 1
    assert {x["date"]: x["values"][0] for x in r["measure"]["rows"]} == {iso(D[0]): 101.0, iso(D[1]): None}


@calcs()
def test_s1_whole_session_test_is_made_after_dropping_outside_bars(calc, tmp_path):
    # §1 "the test is made on the bars left after those outside 570 <= m < C(d) are dropped". D0: bars 09:00, 10:00, 15:59:
    # first kept bar 10:00 (600 > 585), not whole. D1: bars 09:30, 15:00, 16:30: last kept 15:00 (901 < 945), not whole.
    st = build(tmp_path, [sess(D[0], 100, 101, 99, 101, bars=[flat("09:00", 99), flat("10:00", 100), flat("15:59", 101)]),
                          sess(D[1], 100, 101, 99, 101, bars=[flat("09:30", 100), flat("15:00", 101), flat("16:30", 101)])])
    r = run(calc, st, plan({"type": "rows", "columns": [{"label": "p", "value": price("12:00")}]}))
    assert r["sessions"]["with_minute_bars"] == 0
    assert {x["date"]: x["values"][0] for x in r["measure"]["rows"]} == {iso(D[0]): None, iso(D[1]): None}


@calcs()
def test_s1_early_close_whole_session_boundary(calc, tmp_path):
    # §1 on an early close C = 780: last bar 12:44 (764 + 1 = 765 >= 765) whole; 12:43 (764 < 765) not whole.
    st = build(tmp_path, [sess(EARLY, 100, 102, 100, 102, bars=whole(100, 102, flat("11:00", 101), last="12:44")),
                          sess(EARLY2, 100, 102, 100, 102, bars=whole(100, 102, flat("11:00", 101), last="12:43"))])
    r = run(calc, st, plan({"type": "rows", "columns": [{"label": "p", "value": price("12:00")}]}))
    assert r["sessions"]["with_minute_bars"] == 1
    assert {x["date"]: x["values"][0] for x in r["measure"]["rows"]} == {iso(EARLY): 101.0, iso(EARLY2): None}


@calcs()
def test_s1_null_bar_volume_counts_as_zero(calc, tmp_path):
    # §1 "a null volume counts as 0": bars 10:00 (100), 10:01 (null), 10:02 (50) -> volume from 10:00 to 10:05 = 150.
    bars = whole(100, 100, flat("10:00", 100, 100), flat("10:01", 100, None), flat("10:02", 100, 50))
    st = build(tmp_path, [sess(D[0], 100, 100, 100, 100, bars=bars)])
    assert column(calc, st, {"type": "volume_between", "from": "10:00", "to": "10:05"}) == {iso(D[0]): 150.0}


@calcs()
def test_s1_daily_single_precision_rounded_so_ties_are_ties(calc, tmp_path):
    # §1 Rounding: 280.679993 (single precision) -> 280.68 and 280.6800004 -> 280.68, so close == previous close is true on D1
    # (at 6 decimals unrounded, 280.679993 != 280.680000, it would be false), and close == 280.68 is true on both.
    st = build(tmp_path, [plain(D[0], 280.679993), plain(D[1], 280.6800004)])
    assert truth(calc, st, cmp("close", "==", "prev_close")) == {iso(D[0]): None, iso(D[1]): True}
    assert truth(calc, st, cmp("close", "==", 280.68)) == {iso(D[0]): True, iso(D[1]): True}


@calcs()
def test_s1_minute_prices_rounded_to_4_decimals(calc, tmp_path):
    # §1 minute prices are rounded too: the 10:00 bar closes at 100.00004 -> 100.0, so the price at 10:01 == 100 is true.
    st = build(tmp_path, [sess(D[0], 100, 100, 100, 100, bars=whole(100, 100, flat("10:00", 100.00004)))])
    assert truth(calc, st, cmp(price("10:01"), "==", 100)) == {iso(D[0]): True}


@calcs()
def test_s1_compare_at_6_decimals(calc, tmp_path):
    # §1 Comparing on numpy.round(x, 6): the gap from 100 to 101 is (101/100 - 1) * 100 = 1.0000000000000009, which rounds to
    # 1.0: gap > 1 false, gap >= 1 true, gap <= 1 true (validation refuses == on a percentage).
    st = build(tmp_path, [plain(D[0], 100), plain(D[1], 101, o=101)])
    assert truth(calc, st, cmp("gap_percent", ">", 1))[iso(D[1])] is False
    assert truth(calc, st, cmp("gap_percent", ">=", 1))[iso(D[1])] is True
    assert truth(calc, st, cmp("gap_percent", "<=", 1))[iso(D[1])] is True


@calcs()
def test_s1_compare_is_to_6_decimals_not_to_the_cent(calc, tmp_path):
    # §1 decides at 6 decimals (schema.Compare's docstring says "to the cent"; the document wins): 100.004 > 100 is true.
    st = build(tmp_path, [plain(D[0], 100.004)])
    assert truth(calc, st, cmp("close", ">", 100)) == {iso(D[0]): True}


# three-valued logic: U is unknown on D1 (no next session) and true on D0; T always true; F always false
_U = cmp("next_close", ">", 0)
_T = cmp("close", ">", 0)
_F = cmp("close", "<", 0)


@pytest.mark.parametrize("cond,want", [
    ({"type": "all", "of": [_U, _F]}, False),   # all: false if any part is false
    ({"type": "all", "of": [_U, _T]}, None),    # else unknown if any part is unknown
    ({"type": "any", "of": [_U, _T]}, True),    # any: true if any part is true
    ({"type": "any", "of": [_U, _F]}, None),    # else unknown if any part is unknown
    ({"type": "not", "of": _U}, None),          # not of unknown is unknown
    ({"type": "not", "of": _T}, False),
], ids=["all_false", "all_unknown", "any_true", "any_unknown", "not_unknown", "not_true"])
@calcs()
def test_s1_three_valued_logic(calc, cond, want, tmp_path):
    st = build(tmp_path, [plain(D[0], 100), plain(D[1], 101)])
    assert truth(calc, st, cond)[iso(D[1])] is want


# ============================================================================= §2 a moment of a session
STEPS = whole(100, 106, flat("09:59", 101), flat("10:00", 102), flat("10:29", 103), flat("10:59", 104), flat("11:00", 105))


@calcs()
def test_s2_open_plus_minutes(calc, tmp_path):
    # §2 anchor open + 30 -> T = 600; §3 price = the close of the last bar with m < 600: the 09:59 bar, 101 (not 10:00's 102).
    st = build(tmp_path, [sess(D[0], 100, 106, 100, 106, bars=STEPS)])
    assert column(calc, st, price({"anchor": "open", "minutes": 30})) == {iso(D[0]): 101.0}


@calcs()
def test_s2_new_york_clock(calc, tmp_path):
    # §2 "For New York itself, T = 60 * HH + MM": 10:00 -> 600 -> the 09:59 bar's close 101.
    st = build(tmp_path, [sess(D[0], 100, 106, 100, 106, bars=STEPS)])
    assert column(calc, st, price("10:00")) == {iso(D[0]): 101.0}


@calcs()
def test_s2_close_minus_minutes_regular_and_early(calc, tmp_path):
    # §2 anchor close - 15 -> T = C(d) - 15: 945 on a regular day (last bar before: 15:44, 105), 765 on an early close (12:44, 55).
    st = build(tmp_path, [sess(REG, 100, 107, 100, 107, bars=whole(100, 107, flat("15:44", 105), flat("15:45", 106))),
                          sess(EARLY, 50, 58, 50, 58, bars=whole(50, 58, flat("12:44", 55), flat("12:45", 56), last="12:59"))])
    assert column(calc, st, price({"anchor": "close", "minutes": -15})) == {iso(REG): 105.0, iso(EARLY): 55.0}


@calcs()
def test_s2_clock_in_chicago(calc, tmp_path):
    # §2 09:00 America/Chicago is 10:00 New York (one hour, all year) -> T = 600 -> 101.
    st = build(tmp_path, [sess(D[0], 100, 106, 100, 106, bars=STEPS)])
    assert column(calc, st, price({"clock": "09:00", "zone": "America/Chicago"})) == {iso(D[0]): 101.0}


@calcs()
def test_s2_london_clock_in_the_week_the_clocks_differ(calc, tmp_path):
    # §2 15:00 Europe/London: on Fri 2024-10-25 (BST, UTC+1; NY EDT, UTC-4) it is 10:00 NY -> T 600 -> 09:59 bar 101.
    # On Mon 2024-10-28 London is on GMT while NY is still on EDT: 15:00 UTC = 11:00 NY -> T 660 -> the 10:59 bar 104.
    a, b = date(2024, 10, 25), date(2024, 10, 28)
    st = build(tmp_path, [sess(a, 100, 106, 100, 106, bars=STEPS), sess(b, 100, 106, 100, 106, bars=STEPS)])
    assert column(calc, st, price({"clock": "15:00", "zone": "Europe/London"})) == {iso(a): 101.0, iso(b): 104.0}


@calcs()
def test_s2_tokyo_clock_falls_on_the_next_local_date(calc, tmp_path):
    # §2 the local date is one of d-1, d, d+1: 00:30 Asia/Tokyo on local date d+1. 2024-09-03 (EDT): 00:30 JST 09-04 = 15:30 UTC
    # 09-03 = 11:30 NY -> T 690 -> last bar before is 11:29 (102). 2024-12-02 (EST): 15:30 UTC = 10:30 NY -> T 630 -> 10:29 (101).
    a, b = date(2024, 9, 3), date(2024, 12, 2)
    bars = whole(100, 103, flat("10:29", 101), flat("11:29", 102))
    st = build(tmp_path, [sess(a, 100, 103, 100, 103, bars=bars), sess(b, 100, 103, 100, 103, bars=bars)])
    assert column(calc, st, price({"clock": "00:30", "zone": "Asia/Tokyo"})) == {iso(a): 102.0, iso(b): 101.0}


@calcs()
def test_s2_zone_time_outside_the_session_on_some_days(calc, tmp_path):
    # §2 "A moment with T < 570 ... resolves to nothing": 14:00 London is 09:00 NY on 2024-10-25 (no value) and 10:00 NY on
    # 2024-10-28 (T 600 -> 101).
    a, b = date(2024, 10, 25), date(2024, 10, 28)
    st = build(tmp_path, [sess(a, 100, 106, 100, 106, bars=STEPS), sess(b, 100, 106, 100, 106, bars=STEPS)])
    assert column(calc, st, price({"clock": "14:00", "zone": "Europe/London"})) == {iso(a): None, iso(b): 101.0}


@calcs()
def test_s2_clock_after_13_has_no_value_on_an_early_close(calc, tmp_path):
    # §2 "A clock time after 13:00 has no value on an early-close day": price and clock at 14:00 -> none on 11-29; on 11-27
    # the price is the 13:59 bar's close (101) and the clock is 840.
    st = build(tmp_path, [sess(REG, 100, 102, 100, 102, bars=whole(100, 102, flat("13:59", 101))),
                          sess(EARLY, 100, 102, 100, 102, bars=whole(100, 102, flat("12:00", 101), last="12:59"))])
    got = columns(calc, st, [price("14:00"), {"type": "clock", "at": "14:00"}])
    assert got == {iso(REG): [101.0, 840.0], iso(EARLY): [None, None]}


@calcs()
def test_s2_close_always_resolves_and_is_the_daily_close(calc, tmp_path):
    # §2 "close always resolves"; §3 price at the close is the daily close: 11-29 (early) close 57.5 although the last bar closes
    # 57; on 11-27 the clock 16:00 is the close (T == C) -> the daily close 103.5, not the 15:59 bar's 103.
    st = build(tmp_path, [sess(REG, 100, 104, 100, 103.5, bars=whole(100, 103)),
                          sess(EARLY, 50, 58, 50, 57.5, bars=whole(50, 57, last="12:59"))])
    assert column(calc, st, price("close")) == {iso(REG): 103.5, iso(EARLY): 57.5}
    assert column(calc, st, price("16:00"))[iso(REG)] == 103.5


@calcs()
def test_s2_clock_1300_is_the_close_on_an_early_close(calc, tmp_path):
    # §2 "A moment is the close when T == C(d)": 13:00 on 11-29 is the close -> the daily close 57.5 (the last bar's close is 57).
    st = build(tmp_path, [sess(EARLY, 50, 58, 50, 57.5, bars=whole(50, 57, last="12:59"))])
    assert column(calc, st, price("13:00")) == {iso(EARLY): 57.5}


@calcs()
def test_s2_window_that_does_not_exist_on_an_early_close(calc, tmp_path):
    # §2 "a 13:30 start on an early close": the window 13:30 -> close does not exist on 11-29: highest none, touches unknown.
    # On 11-27 it holds bars 13:30 (101), 15:59 (102) and the close 102: highest 102; touches >= 101.5 true.
    st = build(tmp_path, [sess(REG, 100, 102, 100, 102, bars=whole(100, 102, flat("13:30", 101))),
                          sess(EARLY, 100, 102, 100, 102, bars=whole(100, 102, last="12:59"))])
    assert column(calc, st, {"type": "highest", "from": "13:30", "to": "close"}) == {iso(REG): 102.0, iso(EARLY): None}
    assert truth(calc, st, {"type": "touches", "level": 101.5, "side": "at_or_above", "from": "13:30", "to": "close"}) == \
        {iso(REG): True, iso(EARLY): None}


@calcs()
def test_s2_window_with_equal_ends_does_not_exist(calc, tmp_path):
    # §2 a window exists when F < T. From 15:00 London to 11:00 NY: 10:00 -> 11:00 on 10-25 (bars 10:00 102, 10:29 103, 10:59 104:
    # highest 104 at 659, volume 3000, first reaching 103 at 10:29 = 629); on 10-28 London 15:00 is 11:00 NY, F == T: no window -> highest none, volume_between none (not 0),
    # time_of none, first_time none, touches unknown.
    a, b = date(2024, 10, 25), date(2024, 10, 28)
    st = build(tmp_path, [sess(a, 100, 106, 100, 106, bars=STEPS), sess(b, 100, 106, 100, 106, bars=STEPS)])
    lon, ny = {"clock": "15:00", "zone": "Europe/London"}, "11:00"
    got = columns(calc, st, [{"type": "highest", "from": lon, "to": ny}, {"type": "volume_between", "from": lon, "to": ny},
                             {"type": "time_of", "what": "high", "from": lon, "to": ny},
                             {"type": "first_time", "event": {"type": "reaches", "level": 103, "side": "at_or_above"}, "from": lon, "to": ny}])
    assert got == {iso(a): [104.0, 3000.0, 659.0, 629.0], iso(b): [None, None, None, None]}
    assert truth(calc, st, {"type": "touches", "level": 103, "side": "at_or_above", "from": lon, "to": ny}) == {iso(a): True, iso(b): None}


@calcs()
def test_s2_observations_from_inclusive_to_exclusive(calc, tmp_path):
    # §2 the observations are the bars with F <= m < T: 10:00 -> 11:00 holds 10:00 (h 101, l 99) and 10:59 (h 102, l 98.5), not
    # 09:59 (h 200, l 1) nor 11:00 (h 300, l 0.5): highest 102, lowest 98.5.
    bars = whole(100, 100, bar("09:59", 100, 200, 1, 100), bar("10:00", 100, 101, 99, 100), bar("10:59", 100, 102, 98.5, 100),
                 bar("11:00", 100, 300, 0.5, 100))
    st = build(tmp_path, [sess(D[0], 100, 300, 0.5, 100, bars=bars)])
    got = columns(calc, st, [{"type": "highest", "from": "10:00", "to": "11:00"}, {"type": "lowest", "from": "10:00", "to": "11:00"}])
    assert got == {iso(D[0]): [102.0, 98.5]}


@calcs()
def test_s2_window_that_exists_but_holds_no_bar(calc, tmp_path):
    # §2/§3 a window 10:00 -> 10:30 on a whole session with bars at 09:30 and 15:59 only: highest and lowest none, volume 0,
    # time_of none, first_time none; touches false ("also when the window holds no observation").
    st = build(tmp_path, [sess(D[0], 100, 101, 100, 101, bars=whole(100, 101))])
    w = {"from": "10:00", "to": "10:30"}
    got = columns(calc, st, [{"type": "highest", **w}, {"type": "lowest", **w}, {"type": "volume_between", **w},
                             {"type": "time_of", "what": "low", **w},
                             {"type": "first_time", "event": {"type": "reaches", "level": 50, "side": "at_or_above"}, **w}])
    assert got == {iso(D[0]): [None, None, 0.0, None, None]}
    assert truth(calc, st, {"type": "touches", "level": 50, "side": "at_or_above", **w}) == {iso(D[0]): False}


@calcs()
def test_s2_close_is_an_observation_of_a_window_to_the_close(calc, tmp_path):
    # §2 "when T is the close, the session's close as one more observation at minute C(d) - 1". D0: bars 15:00 (100) and 15:59
    # (h 101, l 99.5), close 103 -> highest 15:00 -> close = 103, time_of high = 959. D1: bars 15:00 (100), 15:59 (h 101,
    # l 99.5), close 98 -> lowest = 98, time_of low = 959.
    b = [flat("09:30", 100), flat("15:00", 100), bar("15:59", 100, 101, 99.5, 100)]
    st = build(tmp_path, [sess(D[0], 100, 103, 99.5, 103, bars=b), sess(D[1], 100, 101, 98, 98, bars=b)])
    w = {"from": "15:00", "to": "close"}
    got = columns(calc, st, [{"type": "highest", **w}, {"type": "lowest", **w}, {"type": "time_of", "what": "high", **w},
                             {"type": "time_of", "what": "low", **w}])
    assert got == {iso(D[0]): [103.0, 99.5, 959.0, 959.0], iso(D[1]): [101.0, 98.0, 959.0, 959.0]}


@calcs()
def test_s2_close_widens_the_bar_at_the_last_minute(calc, tmp_path):
    # §2 "if a bar exists at that minute, the bar's high is raised and its low lowered to contain the close": the 15:59 bar is
    # h 110, l 108 and the close 105. From 15:00 (bar 107) to the close: highest 110 (at 959), lowest 105 (at 959).
    b = [flat("09:30", 100), flat("15:00", 107), bar("15:59", 109, 110, 108, 109)]
    st = build(tmp_path, [sess(D[0], 100, 110, 100, 105, bars=b)])
    w = {"from": "15:00", "to": "close"}
    got = columns(calc, st, [{"type": "highest", **w}, {"type": "lowest", **w}, {"type": "time_of", "what": "high", **w},
                             {"type": "time_of", "what": "low", **w}])
    assert got == {iso(D[0]): [110.0, 105.0, 959.0, 959.0]}


@calcs()
def test_s2_touch_sees_the_closing_price(calc, tmp_path):
    # §2 "anything that asks whether or when a level was reached sees the closing price": the bars reach 104.9 at most, the
    # close is 105: touches >= 105 open -> close is true; open -> 15:00 is false; open -> 15:59 (not the close) is false.
    st = build(tmp_path, [sess(D[0], 100, 105, 100, 105, bars=whole(100, 104.9))])
    t = lambda to: truth(calc, st, {"type": "touches", "level": 105, "side": "at_or_above", "from": "open", "to": to})[iso(D[0])]  # noqa: E731
    assert (t("close"), t("15:00"), t("15:59")) == (True, False, False)


def test_s2_entry_anchor_in_a_study_is_refused_by_validation():
    # §2 "A study that holds one anywhere is refused before anything is calculated." (§8: validation runs before the
    # calculations, so the refusal is checked there.)
    p = S.Study.model_validate(plan({"type": "frequency", "outcome": cmp("close", ">", "open")},
                                    where=[cmp(price("entry"), ">", "open")]))
    assert validate.check(p)


@calcs()
def test_s2_tehran_time_that_occurs_twice_uses_fold_0(calc, tmp_path):
    # §8 "A clock time in another zone that ... occurs twice on a day that zone changes its clocks is resolved as zoneinfo does
    # by default (fold=0)". Tehran left summer time at 00:00 on 2022-09-22 (+04:30 -> +03:30), so 23:30 on 2022-09-21 occurs
    # twice: fold 0 is +04:30 = 19:00 UTC = 15:00 NY (T 900 -> the 14:59 bar, 101); fold 1 would be 16:00 NY, the close (103).
    d = date(2022, 9, 21)
    st = build(tmp_path, [sess(d, 100, 103, 100, 103, bars=whole(100, 102, flat("14:59", 101)))])
    assert column(calc, st, price({"clock": "23:30", "zone": "Asia/Tehran"})) == {iso(d): 101.0}


@calcs()
def test_s2_pyongyang_time_that_does_not_exist_uses_fold_0(calc, tmp_path):
    # §8 a time that does not exist: Pyongyang moved from +08:30 to +09:00 at 23:30 on 2018-05-04, so 23:45 that day does not
    # exist. fold 0 takes the offset before (+08:30): 15:15 UTC = 11:15 NY (T 675 -> the 11:14 bar, 102); fold 1 would be 10:45
    # NY (T 645 -> the 10:44 bar, 101).
    d = date(2018, 5, 4)
    st = build(tmp_path, [sess(d, 100, 103, 100, 103, bars=whole(100, 103, flat("10:44", 101), flat("11:14", 102)))])
    assert column(calc, st, price({"clock": "23:45", "zone": "Asia/Pyongyang"})) == {iso(d): 102.0}


# ============================================================================= §3 values
@calcs()
def test_s3_open_is_the_first_bars_open_on_a_whole_session(calc, tmp_path):
    # §3 open: "the first bar's open on a whole minute session, else the daily record's open". D0 whole, first bar at 09:40
    # (580 <= 585) with open 100.5, daily open 100 -> 100.5. D1 has no bars -> daily open 99.
    st = build(tmp_path, [sess(D[0], 100, 102, 99, 101, bars=[bar("09:40", 100.5, 101, 100, 100.7), flat("15:59", 101)]),
                          plain(D[1], 101, o=99)])
    assert column(calc, st, "open") == {iso(D[0]): 100.5, iso(D[1]): 99.0}


@calcs()
def test_s3_close_and_volume_are_the_daily_records(calc, tmp_path):
    # §3 close and volume: the daily record's, even on a whole minute session (bars close 103 and sum 2000 shares; daily 103.5
    # and 500000).
    st = build(tmp_path, [sess(D[0], 100, 104, 100, 103.5, v=5e5, bars=whole(100, 103))])
    assert columns(calc, st, ["close", "volume"]) == {iso(D[0]): [103.5, 5e5]}


@calcs()
def test_s3_high_low_from_bars_and_close_on_a_whole_session(calc, tmp_path):
    # §3 high/low on a whole minute session: the bars together with the close, never the daily record (999 / 1 here).
    # D0: bars 100..105 (h 105 at 10:00, l 99 at 11:00), close 104 -> high 105, low 99. D1: same bars, close 106 -> high 106.
    # D2 has no bars -> the daily 999 / 1.
    b = whole(100, 104, bar("10:00", 100, 105, 100, 101), bar("11:00", 101, 101, 99, 100))
    st = build(tmp_path, [sess(D[0], 100, 999, 1, 104, bars=b), sess(D[1], 100, 999, 1, 106, bars=b), sess(D[2], 100, 999, 1, 100)])
    assert columns(calc, st, ["high", "low"]) == {iso(D[0]): [105.0, 99.0], iso(D[1]): [106.0, 99.0], iso(D[2]): [999.0, 1.0]}


@calcs()
def test_s3_price_at_the_open_and_at_the_close(calc, tmp_path):
    # §3 price: T == 570 gives the open (D0 whole, first bar 09:40 open 100.5; D1 no bars, daily open 99); the close gives the
    # close (D0 101.2, D1 101); any other time needs a whole session: 09:35 on D0 has no bar before it (none); 10:00 on D1 none.
    st = build(tmp_path, [sess(D[0], 100, 102, 99, 101.2, bars=[bar("09:40", 100.5, 101, 100, 100.7), flat("15:59", 101)]),
                          plain(D[1], 101, o=99)])
    got = columns(calc, st, [price("09:30"), price("close"), price("09:35"), price("10:00")])
    assert got == {iso(D[0]): [100.5, 101.2, None, 100.7], iso(D[1]): [99.0, 101.0, None, None]}


@calcs()
def test_s3_highest_whole_day_uses_the_daily_record_without_minute_bars(calc, tmp_path):
    # §3 highest/lowest: "If F == 570 and T is the close: the session's high (low)" -> on a session without minute bars the daily
    # high 105 / low 95; from 10:00 to the close it needs minute bars: none. "16:00" is the close too.
    st = build(tmp_path, [sess(D[0], 100, 105, 95, 101)])
    got = columns(calc, st, [{"type": "highest", "from": "open", "to": "close"}, {"type": "lowest", "from": "09:30", "to": "16:00"},
                             {"type": "highest", "from": "10:00", "to": "close"}])
    assert got == {iso(D[0]): [105.0, 95.0, None]}


@calcs()
def test_s3_vwap(calc, tmp_path):
    # §3 vwap at 09:32 over the bars with m < 572: 09:30 (h 102, l 98, c 100, v 100: tp 100) and 09:31 (h 106, l 100, c 103, v 300:
    # tp 103); the 09:32 bar is left out. (100 * 100 + 103 * 300) / 400 = 40900 / 400 = 102.25.
    b = [bar("09:30", 100, 102, 98, 100, 100), bar("09:31", 100, 106, 100, 103, 300), bar("09:32", 103, 200, 103, 150, 1e6), flat("15:59", 101)]
    st = build(tmp_path, [sess(D[0], 100, 200, 98, 101, bars=b)])
    assert column(calc, st, {"type": "vwap", "at": "09:32"}) == {iso(D[0]): 102.25}


@calcs()
def test_s3_vwap_weight_one_when_volume_not_positive(calc, tmp_path):
    # §3 "w = volume (1 when the volume is not positive)": tp 100 with volume 0, tp 103 with a null volume -> (100 + 103) / 2 = 101.5.
    b = [bar("09:30", 100, 102, 98, 100, 0), bar("09:31", 100, 106, 100, 103, None), flat("15:59", 101)]
    st = build(tmp_path, [sess(D[0], 100, 106, 98, 101, bars=b)])
    assert column(calc, st, {"type": "vwap", "at": "09:32"}) == {iso(D[0]): 101.5}


@calcs()
def test_s3_vwap_rounded_to_4_decimals(calc, tmp_path):
    # §1 "a VWAP [is] rounded the same way": one bar h 100.0001, l 100, c 100 -> tp 100.0000333 -> 100.0, so vwap == 100 is true.
    st = build(tmp_path, [sess(D[0], 100, 100.0001, 100, 100, bars=[bar("09:30", 100, 100.0001, 100, 100, 5), flat("15:59", 100)])])
    assert truth(calc, st, cmp({"type": "vwap", "at": "09:31"}, "==", 100)) == {iso(D[0]): True}


@calcs()
def test_s3_vwap_without_bar_before_the_moment(calc, tmp_path):
    # §3 vwap: "no value when no bar has m < T": the first bar is 09:40, vwap at 09:35 has none; at 09:41 it is the 09:40 bar's
    # tp (101 + 99 + 100) / 3 = 100.
    st = build(tmp_path, [sess(D[0], 100, 101, 99, 100, bars=[bar("09:40", 100, 101, 99, 100), flat("15:59", 100)])])
    got = columns(calc, st, [{"type": "vwap", "at": "09:35"}, {"type": "vwap", "at": "09:41"}])
    assert got == {iso(D[0]): [None, 100.0]}


@calcs()
def test_s3_volume_between(calc, tmp_path):
    # §3 volume_between 10:00 -> 10:30: bars 10:00 (10) and 10:15 (20); 10:30 (40) is excluded -> 30. Without minute bars: none.
    b = whole(100, 100, flat("10:00", 100, 10), flat("10:15", 100, 20), flat("10:30", 100, 40))
    st = build(tmp_path, [sess(D[0], 100, 100, 100, 100, bars=b), plain(D[1], 100)])
    assert column(calc, st, {"type": "volume_between", "from": "10:00", "to": "10:30"}) == {iso(D[0]): 30.0, iso(D[1]): None}


@calcs()
def test_s3_change_from_zero(calc, tmp_path):
    # §3 change: "no value when ... from is 0 for percent"; in points it is to - from = 5 - 0 = 5.
    st = build(tmp_path, [plain(D[0], 0, o=0, h=0, l=0), plain(D[1], 5)])
    got = columns(calc, st, [{"type": "change", "from": "prev_close", "to": "close", "unit": "percent"},
                             {"type": "change", "from": "prev_close", "to": "close", "unit": "points"}])
    assert got[iso(D[1])] == [None, 5.0]


@calcs()
def test_s3_level_rounded_to_4_decimals(calc, tmp_path):
    # §3 level: "rounded to 4 decimals". 100 + 0.123456 = 100.123456 -> 100.1235 (so == 100.1235 is true); 1/3 % above the open
    # 100: 100.33333 -> 100.3333, which a bar high of 100.3333 reaches (unrounded it would not).
    b = whole(100, 100, bar("10:00", 100, 100.3333, 100, 100))
    st = build(tmp_path, [sess(D[0], 100, 100.3333, 100, 100, bars=b)])
    assert truth(calc, st, cmp({"type": "level", "base": "close", "points": 0.123456}, "==", 100.1235)) == {iso(D[0]): True}
    assert truth(calc, st, {"type": "touches", "level": {"type": "level", "base": "open", "percent": 0.33333}, "side": "at_or_above"}) == \
        {iso(D[0]): True}


@calcs()
def test_s3_math(calc, tmp_path):
    # §3 math. D0: open 4, close 10, prev close none. subtract close - open = 6; divide open / close = 0.4; min/max of (open, close)
    # = 4 / 10; abs(open - close) = 6; negate(close) = -10; add(close, prev close) = none (an input has none).
    # D1: open 0, close 2: divide close / open has no value (division by 0).
    st = build(tmp_path, [plain(D[0], 10, o=4), plain(D[1], 2, o=0)])
    got = columns(calc, st, [{"type": "math", "op": "subtract", "of": ["close", "open"]}, {"type": "math", "op": "divide", "of": ["open", "close"]},
                             {"type": "math", "op": "min", "of": ["open", "close"]}, {"type": "math", "op": "max", "of": ["open", "close"]},
                             {"type": "math", "op": "abs", "of": [{"type": "math", "op": "subtract", "of": ["open", "close"]}]},
                             {"type": "math", "op": "negate", "of": ["close"]}, {"type": "math", "op": "add", "of": ["close", "prev_close"]},
                             {"type": "math", "op": "divide", "of": ["close", "open"]}])
    assert got[iso(D[0])] == [6.0, 0.4, 4.0, 10.0, 6.0, -10.0, None, 2.5]
    assert got[iso(D[1])] == [2.0, 0.0, 0.0, 2.0, 2.0, -2.0, 12.0, None]


@calcs()
def test_s3_calendar_fields_count_the_exchange_month(calc, tmp_path):
    # §3 calendar: D is Thu 2024-09-26 .. Fri 2024-10-04. Since V13 trading_day_of_month and trading_days_left_in_month are
    # counted on the exchange calendar, not over D (before V13: 09-26 was 1, 10-04 had 0 left). September 2024 trades on
    # 20 days (Labor Day 09-02 closed): 09-26 is the 18th, 2 left. October 2024 trades on 23 days: 10-04 is the 4th, 19 left.
    days = weekdays(7, date(2024, 9, 26))  # 09-26, 09-27, 09-30, 10-01, 10-02, 10-03, 10-04
    st = build(tmp_path, [plain(d, 100) for d in days])
    fields = ["weekday", "month", "year", "day_of_month", "quarter", "trading_day_of_month", "trading_days_left_in_month"]
    got = columns(calc, st, [{"type": "calendar", "field": f} for f in fields])
    want = {"2024-09-26": [4, 9, 2024, 26, 3, 18, 2], "2024-09-27": [5, 9, 2024, 27, 3, 19, 1], "2024-09-30": [1, 9, 2024, 30, 3, 20, 0],
            "2024-10-01": [2, 10, 2024, 1, 4, 1, 22], "2024-10-02": [3, 10, 2024, 2, 4, 2, 21], "2024-10-03": [4, 10, 2024, 3, 4, 3, 20],
            "2024-10-04": [5, 10, 2024, 4, 4, 4, 19]}
    assert {k: [float(x) for x in v] for k, v in got.items()} == {k: [float(x) for x in v] for k, v in want.items()}


@calcs()
def test_s3_calendar_with_day_offset(calc, tmp_path):
    # §3 calendar (day k) of session i + k: weekday of day -1 at Mon 09-09 is Friday's 5; at the first session there is none;
    # day +1 at the last session none.
    st = build(tmp_path, [plain(d, 100) for d in D[2:5]])  # Thu 09-05, Fri 09-06, Mon 09-09
    got = columns(calc, st, [{"type": "calendar", "field": "weekday", "day": -1}, {"type": "calendar", "field": "weekday", "day": 1}])
    assert got == {"2024-09-05": [None, 5.0], "2024-09-06": [4.0, 1.0], "2024-09-09": [5.0, None]}


def _weeks(tmp_path, n=11):
    # D[4] .. : Mon 09-09 .. Fri 09-20 and Mon 09-23 (11 sessions); close = 100 + index
    days = D[4:4 + n]
    return days, build(tmp_path, [plain(d, 100 + j) for j, d in enumerate(days)])


@calcs()
def test_s3_period_close_week(calc, tmp_path):
    # §3 period_close week. Closes: 09-09 100 .. 09-13 104, 09-16 105 .. 09-20 109, 09-23 110.
    # offset 0 at 09-11: week 09-09..15, last session 09-13 (104), ended since D has 09-16 -> 104.
    # offset 0 at 09-23: week 09-23..29 has not ended (no session after 09-29) -> none.
    # offset -1 at 09-09: week 09-02..08 has no session in D -> none. offset -1 at 09-16 -> 104.
    # offset +1 at 09-11: week 09-16..22, last 09-20 (109), ended (09-23 is after 09-22) -> 109. offset +1 at 09-18 -> none.
    days, st = _weeks(tmp_path)
    got = columns(calc, st, [{"type": "period_close", "unit": "week", "offset": o} for o in (0, -1, 1)])
    assert got["2024-09-11"] == [104.0, None, 109.0]
    assert got["2024-09-09"][1] is None
    assert got["2024-09-16"][1] == 104.0
    assert got["2024-09-18"][2] is None
    assert got["2024-09-23"][0] is None


@calcs()
def test_s3_period_close_not_ended_when_history_stops_on_the_friday(calc, tmp_path):
    # §3 "provided D has a session dated after the end of Q": D ends Fri 09-20, the week ends Sun 09-22 and no session is dated
    # after it, so offset 0 at 09-18 has no value although the week's last session is stored.
    days, st = _weeks(tmp_path, n=10)
    assert column(calc, st, {"type": "period_close", "unit": "week", "offset": 0})["2024-09-18"] is None


@calcs()
def test_s3_period_close_month_quarter_year(calc, tmp_path):
    # §3 D: 08-29 (90), 08-30 (91), 09-03 (92) .. 09-06 (95), 10-01 (96). At 09-04: month 0 -> 09-06's 95 (ended: 10-01 is after
    # 09-30); month -1 -> 08-30's 91; month +1 -> October has not ended -> none; quarter 0 -> the last Q3 session 09-06 (95);
    # year -1 -> no session in 2023 -> none. At 10-01: month 0 -> none (October not ended).
    days = [date(2024, 8, 29), date(2024, 8, 30), *D[:4], date(2024, 10, 1)]
    st = build(tmp_path, [plain(d, 90 + j) for j, d in enumerate(days)])
    got = columns(calc, st, [{"type": "period_close", "unit": "month", "offset": 0}, {"type": "period_close", "unit": "month", "offset": -1},
                             {"type": "period_close", "unit": "month", "offset": 1}, {"type": "period_close", "unit": "quarter", "offset": 0},
                             {"type": "period_close", "unit": "year", "offset": -1}])
    assert got["2024-09-04"] == [95.0, 91.0, None, 95.0, None]
    assert got["2024-10-01"][0] is None


@calcs()
def test_s3_period_close_inside_rolling_uses_the_looked_at_session(calc, tmp_path):
    # §3 "inside on_day or rolling, P is the period of the session it is looked at from": rolling mean over 2 sessions ending 0
    # at Mon 09-16 looks from 09-13 (week of 09-09: 104) and from 09-16 (week of 09-16: 109) -> (104 + 109) / 2 = 106.5.
    days, st = _weeks(tmp_path)
    v = {"type": "rolling", "stat": "mean", "value": {"type": "period_close", "unit": "week", "offset": 0}, "sessions": 2, "ending_day": 0}
    assert column(calc, st, v)["2024-09-16"] == 106.5


@calcs()
def test_s3_period_close_inside_on_day_uses_the_looked_at_session(calc, tmp_path):
    # §3 the same inside on_day: on_day -1 of (period_close week 0 == close) at Mon 09-16 looks from Fri 09-13, whose week closes
    # at its own close (104 == 104): true. At Thu 09-12 it looks from 09-11: 104 vs 102, false.
    days, st = _weeks(tmp_path)
    got = truth(calc, st, {"type": "on_day", "day": -1, "condition": cmp({"type": "period_close", "unit": "week", "offset": 0}, "==", "close")})
    assert (got["2024-09-16"], got["2024-09-12"]) == (True, False)


@calcs()
def test_s3_clock_value(calc, tmp_path):
    # §3 clock at T is T as a minute of day: 10:30 -> 630; 15:00 London -> 600 on 10-25 and 660 on 10-28.
    a, b = date(2024, 10, 25), date(2024, 10, 28)
    st = build(tmp_path, [plain(a, 100), plain(b, 100)])
    got = columns(calc, st, [{"type": "clock", "at": "10:30"}, {"type": "clock", "at": {"clock": "15:00", "zone": "Europe/London"}}])
    assert got == {iso(a): [630.0, 600.0], iso(b): [630.0, 660.0]}


@calcs()
def test_s3_time_of_takes_the_first_of_equal_extremes(calc, tmp_path):
    # §3 time_of: "the minute of the first of the window's observations whose high equals the highest high": 10:00 and 11:00 both
    # reach 105 -> 600. Lows: 99 at 10:30 and at 12:00 -> 630.
    b = whole(100, 101, bar("10:00", 100, 105, 100, 101), bar("10:30", 101, 101, 99, 100), bar("11:00", 100, 105, 100, 101),
              bar("12:00", 101, 101, 99, 100))
    st = build(tmp_path, [sess(D[0], 100, 105, 99, 101, bars=b)])
    got = columns(calc, st, [{"type": "time_of", "what": "high"}, {"type": "time_of", "what": "low"}])
    assert got == {iso(D[0]): [600.0, 630.0]}


@calcs()
def test_s3_time_of_is_the_last_minute_when_the_close_is_the_high(calc, tmp_path):
    # §3 "(When the session's closing price is its high, the time is the last minute, C(d) - 1.)": 959 on a regular session,
    # 779 on an early close. On a session without minute bars: none.
    st = build(tmp_path, [sess(REG, 100, 103, 100, 103, bars=whole(100, 102)), sess(EARLY, 100, 103, 100, 103, bars=whole(100, 102, last="12:59")),
                          plain(date(2024, 12, 2), 100)])
    assert column(calc, st, {"type": "time_of", "what": "high"}) == {iso(REG): 959.0, iso(EARLY): 779.0, "2024-12-02": None}


@calcs()
def test_s3_first_time_sides_and_never(calc, tmp_path):
    # §3 first_time with §4 sides: highs 104.99 (10:00), 105 (10:05), 105.01 (10:10). at_or_above 105 -> 605; above 105 -> 610;
    # at_or_above 200 never -> none.
    b = whole(100, 100, bar("10:00", 100, 104.99, 100, 100), bar("10:05", 100, 105, 100, 100), bar("10:10", 100, 105.01, 100, 100))
    st = build(tmp_path, [sess(D[0], 100, 105.01, 100, 100, bars=b)])
    ft = lambda lvl, side: {"type": "first_time", "event": {"type": "reaches", "level": lvl, "side": side}}  # noqa: E731
    got = columns(calc, st, [ft(105, "at_or_above"), ft(105, "above"), ft(200, "at_or_above")])
    assert got == {iso(D[0]): [605.0, 610.0, None]}


@calcs()
def test_s3_first_time_level_without_value(calc, tmp_path):
    # §3 first_time: no value when "the level has no value": the level is the next session's close, and there is no next session.
    st = build(tmp_path, [sess(D[0], 100, 101, 100, 101, bars=whole(100, 101))])
    v = {"type": "first_time", "event": {"type": "reaches", "level": "next_close", "side": "at_or_below"}}
    assert column(calc, st, v) == {iso(D[0]): None}


@calcs()
def test_s3_first_time_sees_the_close(calc, tmp_path):
    # §3/§2 the bars reach 105.5 at most, the close is 106: first reaching 106 is at the last minute, 959.
    st = build(tmp_path, [sess(D[0], 100, 106, 100, 106, bars=whole(100, 105.5))])
    v = {"type": "first_time", "event": {"type": "reaches", "level": 106, "side": "at_or_above"}}
    assert column(calc, st, v) == {iso(D[0]): 959.0}


@calcs()
def test_s3_first_time_window_ends(calc, tmp_path):
    # §2 F <= m < T: hits at 10:05 and 10:10. From 10:06 to 10:10 nothing (the 10:10 bar is excluded) -> none; from 10:05 to 10:11
    # -> 605.
    b = whole(100, 100, bar("10:05", 100, 106, 100, 100), bar("10:10", 100, 106, 100, 100))
    st = build(tmp_path, [sess(D[0], 100, 106, 100, 100, bars=b)])
    ev = {"type": "reaches", "level": 105, "side": "at_or_above"}
    got = columns(calc, st, [{"type": "first_time", "event": ev, "from": "10:06", "to": "10:10"}, {"type": "first_time", "event": ev, "from": "10:05", "to": "10:11"}])
    assert got == {iso(D[0]): [None, 605.0]}


@calcs()
def test_s3_first_time_on_a_previous_session(calc, tmp_path):
    # §3 "A day k on any value ... everything inside it (the level ...) is worked out for that session": first_time day -1 with
    # level 1% above the open. D0 open 100, bar 10:00 high 101 -> 600. D1 open 200 (level 202), never reached. At D1, day -1
    # gives D0's own figure: 600 (with D1's level 202 against D0's bars it would be none).
    st = build(tmp_path, [sess(D[0], 100, 101, 100, 100, bars=whole(100, 100, bar("10:00", 100, 101, 100, 100))),
                          sess(D[1], 200, 201, 200, 200, bars=whole(200, 200, bar("11:00", 200, 201, 200, 200)))])
    v = {"type": "first_time", "event": {"type": "reaches", "level": {"type": "level", "base": "open", "percent": 1}, "side": "at_or_above"}, "day": -1}
    assert column(calc, st, v) == {iso(D[0]): None, iso(D[1]): 600.0}


_UP = cmp("close", ">", "prev_close")


@calcs()
def test_s3_streak(calc, tmp_path):
    # §3 streak of (close > previous close). Closes 100, 99, 100, 101, 102, 101: c = [unknown, F, T, T, T, F].
    # ending -1: D0 none (session -1 does not exist); D1: c[0] unknown -> 0; D2: c[1] F -> 0; D5: c[4], c[3], c[2] true, c[1]
    # false -> 3. ending 0: D0: c[0] unknown -> 0; D4: 3; D5: c[5] false -> 0.
    st = build(tmp_path, [plain(d, c) for d, c in zip(D, [100, 99, 100, 101, 102, 101])])
    got = columns(calc, st, [{"type": "streak", "of": _UP, "ending_day": -1}, {"type": "streak", "of": _UP, "ending_day": 0}])
    want = {iso(D[0]): [None, 0], iso(D[1]): [0, 0], iso(D[2]): [0, 1], iso(D[3]): [1, 2], iso(D[4]): [2, 3], iso(D[5]): [3, 0]}
    assert got == {k: [None if x is None else float(x) for x in v] for k, v in want.items()}


@calcs()
def test_s3_streak_stops_at_an_unknown_session(calc, tmp_path):
    # §8 "A streak stops at a session on which the condition is unknown": volume > 0 with volumes 1, 1, null, 1, 1 -> at D4
    # ending 0: D4, D3 true, D2 unknown -> 2 (skipping the unknown would give 4).
    st = build(tmp_path, [plain(d, 100, v=v) for d, v in zip(D, [1, 1, None, 1, 1])])
    assert column(calc, st, {"type": "streak", "of": cmp("volume", ">", 0), "ending_day": 0})[iso(D[4])] == 4 - 2


@calcs()
def test_s3_streak_runs_back_to_the_first_session(calc, tmp_path):
    # §3 stopping "before the first session": close > 0 on all 4 sessions -> at D3 ending 0: 4.
    st = build(tmp_path, [plain(d, 100) for d in D[:4]])
    assert column(calc, st, {"type": "streak", "of": cmp("close", ">", 0), "ending_day": 0})[iso(D[3])] == 4


@calcs()
def test_s3_streak_counts_every_session_not_only_the_selected(calc, tmp_path):
    # Opening of the document ("a streak counted on the rows left after a filter" was a V10 bug). Only Tuesdays are selected; the
    # streak of up closes ending -1 at Tue 09-10 counts 09-09, 09-06, 09-05, 09-04 (all up) and stops at 09-03 (unknown) -> 4.
    st = build(tmp_path, [plain(d, 100 + j) for j, d in enumerate(D[:6])])  # 09-03 .. 09-10, closes rising
    r = run(calc, st, plan({"type": "rows", "columns": [{"label": "s", "value": {"type": "streak", "of": _UP, "ending_day": -1}}]},
                           where=[{"type": "weekday", "days": ["tue"]}]))
    assert {x["date"]: x["values"][0] for x in r["measure"]["rows"]} == {"2024-09-03": None, "2024-09-10": 4.0}


@calcs()
def test_s3_rolling_statistics(calc, tmp_path):
    # §3 rolling over 3 sessions. Closes 10, 20, 30, 40, 60.
    # ending -1 at D3: 10, 20, 30 -> mean 20, max 30, min 10, sum 60, median 20, std sqrt(((-10)^2 + 0 + 10^2) / 2) = 10.
    # ending 0 at D4: 30, 40, 60 -> mean 130/3, median 40, std sqrt((1600 + 100 + 2500) / 9 / 2) = sqrt(2100 / 9).
    # ending -1 at D2 needs D-1: none.
    st = build(tmp_path, [plain(d, c) for d, c in zip(D, [10, 20, 30, 40, 60])])
    stats = ["mean", "max", "min", "sum", "median", "std"]
    got = columns(calc, st, [{"type": "rolling", "stat": s, "value": "close", "sessions": 3, "ending_day": -1} for s in stats])
    got0 = columns(calc, st, [{"type": "rolling", "stat": s, "value": "close", "sessions": 3, "ending_day": 0} for s in ("mean", "median", "std")])
    assert got[iso(D[3])] == [20.0, 30.0, 10.0, 60.0, 20.0, 10.0]
    assert got0[iso(D[4])] == pytest.approx([130 / 3, 40.0, math.sqrt(2100 / 9)])
    assert got[iso(D[2])] == [None] * 6


@calcs()
def test_s3_rolling_with_a_missing_value(calc, tmp_path):
    # §3 rolling: "No value when ... any of the n values is missing": volumes 1, null, 3, 4; sum over 2 ending 0: D1 none, D2 none
    # (D1 missing), D3 = 3 + 4 = 7.
    st = build(tmp_path, [plain(d, 100, v=v) for d, v in zip(D, [1, None, 3, 4])])
    got = column(calc, st, {"type": "rolling", "stat": "sum", "value": "volume", "sessions": 2, "ending_day": 0})
    assert got == {iso(D[0]): None, iso(D[1]): None, iso(D[2]): None, iso(D[3]): 7.0}


@calcs()
def test_s3_rolling_value_with_its_own_day(calc, tmp_path):
    # §3 "Inside value, day 0 is each of those sessions in turn": mean of the previous close over 2 sessions ending 0 at D3 is the
    # mean of (close of D1, close of D2) = (20 + 30) / 2 = 25.
    st = build(tmp_path, [plain(d, c) for d, c in zip(D, [10, 20, 30, 40])])
    assert column(calc, st, {"type": "rolling", "stat": "mean", "value": "prev_close", "sessions": 2, "ending_day": 0})[iso(D[3])] == 25.0


@calcs()
def test_s3_day_offset_on_highest_reads_that_sessions_bars(calc, tmp_path):
    # §3 highest (day -1) at D1 is D0's highest of its own window: D0's 10:00 -> 11:00 bars reach 103 (D1's reach 203).
    st = build(tmp_path, [sess(D[0], 100, 103, 100, 100, bars=whole(100, 100, bar("10:00", 100, 103, 100, 100))),
                          sess(D[1], 200, 203, 200, 200, bars=whole(200, 200, bar("10:00", 200, 203, 200, 200)))])
    assert column(calc, st, {"type": "highest", "from": "10:00", "to": "11:00", "day": -1}) == {iso(D[0]): None, iso(D[1]): 103.0}


@calcs()
def test_s3_gap_uses_the_first_bars_open(calc, tmp_path):
    # §3 open on a whole session is the first bar's open (101), not the daily open (100.5): gap = (101 / 100 - 1) * 100 = 1.0 (to
    # 6 decimals), so gap >= 1 is true and gap > 0.75 is true.
    st = build(tmp_path, [plain(D[0], 100), sess(D[1], 100.5, 102, 100, 101, bars=whole(101, 101))])
    assert truth(calc, st, cmp("gap_percent", ">=", 1))[iso(D[1])] is True


# ============================================================================= §4 reaches, §5 conditions
@pytest.mark.parametrize("level,side,want", [
    (105, "at_or_above", True),   # high 105 >= 105
    (105, "above", False),        # high 105 > 105 is false
    (95, "at_or_below", True),    # low 95 <= 95
    (95, "below", False),         # low 95 < 95 is false
])
@calcs()
def test_s4_sides_on_a_level_equal_to_the_bar(calc, level, side, want, tmp_path):
    # §4 the four sides with the bar's high (105) or low (95) exactly on the level; the window 10:00 -> 10:01 holds that bar alone.
    st = build(tmp_path, [sess(D[0], 100, 105, 95, 100, bars=whole(100, 100, bar("10:00", 100, 105, 95, 100)))])
    assert truth(calc, st, {"type": "touches", "level": level, "side": side, "from": "10:00", "to": "10:01"}) == {iso(D[0]): want}


@pytest.mark.parametrize("level,side,want", [
    (105, "at_or_above", True), (105, "above", False), (95, "at_or_below", True), (95, "below", False),
])
@calcs()
def test_s5_touches_without_minute_bars_uses_the_daily_high_and_low(calc, level, side, want, tmp_path):
    # §5 touches on a session without minute bars, F == 570 and T the close: the daily high 105 (above sides) or low 95.
    st = build(tmp_path, [sess(D[0], 100, 105, 95, 100)])
    assert truth(calc, st, {"type": "touches", "level": level, "side": side}) == {iso(D[0]): want}


@calcs()
def test_s5_touches_part_of_the_day_without_minute_bars_is_unknown(calc, tmp_path):
    # §5 "otherwise unknown": open -> 12:00 on a session without minute bars.
    st = build(tmp_path, [sess(D[0], 100, 105, 95, 100)])
    assert truth(calc, st, {"type": "touches", "level": 101, "side": "at_or_above", "from": "open", "to": "12:00"}) == {iso(D[0]): None}


@calcs()
def test_s5_touches_level_without_value_is_unknown(calc, tmp_path):
    # §5 touches: "Unknown when the level has no value" (the next close, on the last session); true on D0 (D1's close 100.5 is
    # reached by D0's 10:00 high 101).
    b = whole(100, 100, bar("10:00", 100, 101, 100, 100))
    st = build(tmp_path, [sess(D[0], 100, 101, 100, 100, bars=b), sess(D[1], 100, 101, 100, 100.5, bars=b)])
    assert truth(calc, st, {"type": "touches", "level": "next_close", "side": "at_or_above"}) == {iso(D[0]): True, iso(D[1]): None}


@calcs()
def test_s5_touches_on_a_previous_session_uses_that_sessions_level(calc, tmp_path):
    # §3 "everything inside it (the level of a touches ...) is worked out for that session": touches (1% above the open) day -1.
    # D0: open 100, a bar reaches 101 -> true. D1: open 200, reaches 201 at most... At D1, day -1 asks D0 with D0's level 101: true.
    # (D1's level 202 against D0's bars would be false.) At D0 there is no previous session: unknown.
    st = build(tmp_path, [sess(D[0], 100, 101, 100, 100, bars=whole(100, 100, bar("10:00", 100, 101, 100, 100))),
                          sess(D[1], 200, 201, 200, 200, bars=whole(200, 200, bar("10:00", 200, 201, 200, 200)))])
    t = {"type": "touches", "level": {"type": "level", "base": "open", "percent": 1}, "side": "at_or_above", "day": -1}
    assert truth(calc, st, t) == {iso(D[0]): None, iso(D[1]): True}


def _race_sessions():
    # A: >= 105 at 10:00, <= 95 at 11:00.  B: <= 95 at 10:00, >= 105 at 11:00.  C: both in the 10:00 bar.  D: only <= 95 (11:00).
    # E: only >= 105 (10:00).  F: neither.  G: no minute bars.  H: the bars never reach 105, the close does (959); <= 95 at 11:00.
    up, dn, both = bar("10:00", 100, 105, 100, 100), bar("11:00", 100, 100, 95, 100), bar("10:00", 100, 105, 95, 100)
    return [sess(D[0], 100, 105, 95, 100, bars=whole(100, 100, up, dn)),
            sess(D[1], 100, 105, 95, 100, bars=whole(100, 100, bar("10:00", 100, 100, 95, 100), bar("11:00", 100, 105, 100, 100))),
            sess(D[2], 100, 105, 95, 100, bars=whole(100, 100, both)),
            sess(D[3], 100, 100, 95, 100, bars=whole(100, 100, dn)),
            sess(D[4], 100, 105, 100, 100, bars=whole(100, 100, up)),
            sess(D[5], 100, 100, 100, 100, bars=whole(100, 100)),
            sess(D[6], 100, 105, 95, 100),
            sess(D[7], 100, 105, 95, 105, bars=whole(100, 104, dn))]


@calcs()
def test_s5_before(calc, tmp_path):
    # §5 before (first: >= 105, second: <= 95), open -> close. A true (t1 600 < t2 660); B false (t2 < t1); C unknown (same minute);
    # D false (first never holds); E true (second never holds); F false (first never); G unknown (no minute bars);
    # H: first at 959 (the close), second at 660 -> false.
    st = build(tmp_path, _race_sessions())
    c = {"type": "before", "first": {"type": "reaches", "level": 105, "side": "at_or_above"},
         "second": {"type": "reaches", "level": 95, "side": "at_or_below"}}
    want = [True, False, None, False, True, False, None, False]
    assert truth(calc, st, c) == {iso(d): w for d, w in zip(D, want)}


@calcs()
def test_s5_before_unknown_when_the_window_does_not_exist(calc, tmp_path):
    # §5 before: "unknown when the window does not exist": 13:30 -> close on an early close. On the regular day >= 101 at 14:00
    # and <= 99 never -> true.
    st = build(tmp_path, [sess(REG, 100, 101, 100, 100, bars=whole(100, 100, bar("14:00", 100, 101, 100, 100))),
                          sess(EARLY, 100, 101, 100, 100, bars=whole(100, 100, last="12:59"))])
    c = {"type": "before", "first": {"type": "reaches", "level": 101, "side": "at_or_above"},
         "second": {"type": "reaches", "level": 99, "side": "at_or_below"}, "from": "13:30", "to": "close"}
    assert truth(calc, st, c) == {iso(REG): True, iso(EARLY): None}


@calcs()
def test_s5_between_is_inclusive(calc, tmp_path):
    # §5 between: low <= value <= high. Closes 10, 20, 30 between 10 and 30: all true; between the previous close and 30: D0
    # unknown (no previous close), D1 20 in [10, 30] true.
    st = build(tmp_path, [plain(d, c) for d, c in zip(D, [10, 20, 30])])
    assert truth(calc, st, {"type": "between", "value": "close", "low": 10, "high": 30}) == {iso(D[0]): True, iso(D[1]): True, iso(D[2]): True}
    got = truth(calc, st, {"type": "between", "value": "close", "low": "prev_close", "high": 30})
    assert (got[iso(D[0])], got[iso(D[1])]) == (None, True)


@calcs()
def test_s5_weekday_day_offset_across_a_weekend_and_a_holiday(calc, tmp_path):
    # §5 weekday (day k): session i + k. Sessions Fri 08-30, Tue 09-03 (Mon 09-02 a holiday), Wed 09-04.
    # weekday fri, day -1: 08-30 unknown (no session before), 09-03 true (the session before is Friday), 09-04 false.
    # weekday mon, day -1: 09-03 false (not the calendar day before, the session before).
    days = [date(2024, 8, 30), D[0], D[1]]
    st = build(tmp_path, [plain(d, 100 + j) for j, d in enumerate(days)])
    assert truth(calc, st, {"type": "weekday", "days": ["fri"], "day": -1}) == {"2024-08-30": None, "2024-09-03": True, "2024-09-04": False}
    assert truth(calc, st, {"type": "weekday", "days": ["mon"], "day": -1})["2024-09-03"] is False


@calcs()
def test_s5_month_day_offset(calc, tmp_path):
    # §5 month (day +1): Fri 09-27 -> next session 09-30 (Sept) false; 09-30 -> 10-01 (Oct) true; 10-01 -> none: unknown.
    days = [date(2024, 9, 27), date(2024, 9, 30), date(2024, 10, 1)]
    st = build(tmp_path, [plain(d, 100 + j) for j, d in enumerate(days)])
    assert truth(calc, st, {"type": "month", "months": [10], "day": 1}) == {"2024-09-27": False, "2024-09-30": True, "2024-10-01": None}


@calcs()
def test_s5_on_day(calc, tmp_path):
    # §5 on_day -1 of (close > previous close), looked at from session i - 1. Closes 100, 101, 100.
    # D0: session -1 does not exist -> unknown. D1: from D0, D0 has no previous close -> unknown. D2: from D1, 101 > 100 -> true.
    st = build(tmp_path, [plain(d, c) for d, c in zip(D, [100, 101, 100])])
    assert truth(calc, st, {"type": "on_day", "day": -1, "condition": _UP}) == {iso(D[0]): None, iso(D[1]): None, iso(D[2]): True}


@calcs()
def test_s5_dates(calc, tmp_path):
    # §5 dates [09-04]: true on 09-04 only. With day -1: true on 09-05 (the session before is 09-04), unknown on 09-03.
    st = build(tmp_path, [plain(d, 100 + j) for j, d in enumerate(D[:3])])
    assert truth(calc, st, {"type": "dates", "dates": ["2024-09-04"]}) == {iso(D[0]): False, iso(D[1]): True, iso(D[2]): False}
    assert truth(calc, st, {"type": "dates", "dates": ["2024-09-04"], "day": -1}) == {iso(D[0]): None, iso(D[1]): False, iso(D[2]): True}


@calcs()
def test_s5_compare_unknown_when_a_side_has_no_value(calc, tmp_path):
    # §5 compare: "unknown when either side has no value": the next close on the last session.
    st = build(tmp_path, [plain(D[0], 100), plain(D[1], 101)])
    assert truth(calc, st, cmp("next_close", ">", "close")) == {iso(D[0]): True, iso(D[1]): None}


# ============================================================================= §6 which sessions, and what is reported
@calcs()
def test_s6_period_is_inclusive_and_values_reach_outside(calc, tmp_path):
    # §6 period 09-04 .. 09-05, both included; the previous close of 09-04 is 09-03's (100), outside the period.
    st = build(tmp_path, [plain(d, 100 + j) for j, d in enumerate(D[:4])])
    r = run(calc, st, plan({"type": "rows", "columns": [{"label": "pc", "value": "prev_close"}]}, period={"start": "2024-09-04", "end": "2024-09-05"}))
    assert r["sessions"]["in_period"] == 2 and (r["sessions"]["first"], r["sessions"]["last"]) == ("2024-09-04", "2024-09-05")
    assert {x["date"]: x["values"][0] for x in r["measure"]["rows"]} == {"2024-09-04": 100.0, "2024-09-05": 101.0}


@calcs()
def test_s6_period_with_an_open_end(calc, tmp_path):
    # §6 "(either end open)": start 09-05 and no end -> 09-05, 09-06 (2 sessions).
    st = build(tmp_path, [plain(d, 100) for d in D[:4]])
    r = run(calc, st, plan({"type": "count"}, period={"start": "2024-09-05"}))
    assert (r["sessions"]["in_period"], r["sessions"]["first"], r["sessions"]["last"]) == (2, "2024-09-05", "2024-09-06")


_C1 = cmp("close", ">", "prev_close")
_C2 = cmp("next_close", ">", 100)


def _two_conditions(tmp_path):
    # closes 101, 100, 102, 101, 103.  C1 (close > previous close): U F T F T.  C2 (next close > 100): F T T T U.
    # Selected: D2 (T, T). Not evaluable: D4 (T, U) and, since V13, D0 (U, F): C1 is unknown on it (before V13 a false
    # condition made it evaluable).
    return build(tmp_path, [plain(d, c) for d, c in zip(D, [101, 100, 102, 101, 103])])


@calcs()
def test_s6_condition_counts_and_not_evaluable(calc, tmp_path):
    # §6 each condition counted by itself over the period, in order, and cumulatively: C1 true 2, false 2, unknown 1; cumulative
    # true (C1 alone) 2. C2 true 3, false 1, unknown 1; cumulative (C1 and C2 both true) 1 (D2).
    st = _two_conditions(tmp_path)
    r = run(calc, st, plan({"type": "count"}, where=[_C1, _C2]))
    assert r["conditions"] == [{"true": 2, "false": 2, "unknown": 1, "cumulative_true": 2}, {"true": 3, "false": 1, "unknown": 1, "cumulative_true": 1}]
    assert r["selected"] == [iso(D[2])] and r["not_evaluable"] == [iso(D[0]), iso(D[4])]


@calcs()
def test_s6_count(calc, tmp_path):
    # §6/§8 count: selected 1, in the period 5, not evaluable 2 (D0, D4), evaluable 5 - 2 = 3, percent 100 * 1 / 3.
    st = _two_conditions(tmp_path)
    m = run(calc, st, plan({"type": "count"}, where=[_C1, _C2]))["measure"]
    assert m == {"type": "count", "selected": 1, "in_period": 5, "not_evaluable": 2, "evaluable": 3, "percent": 100 * 1 / 3}


@calcs()
def test_s6_count_percent_null_without_evaluable_sessions(calc, tmp_path):
    # §8 "count.percent ... null when no session is evaluable": one session, the condition needs the previous close: unknown.
    st = build(tmp_path, [plain(D[0], 100)])
    m = run(calc, st, plan({"type": "count"}, where=[_C1]))["measure"]
    assert m == {"type": "count", "selected": 0, "in_period": 1, "not_evaluable": 1, "evaluable": 0, "percent": None}


@calcs()
def test_s6_frequency_and_its_baseline(calc, tmp_path):
    # §6 frequency. Where: open > 100 (open null on D3 -> unknown). Outcome: next close > close.
    # opens 101, 99, 102, null, 103, 98; closes 102, 100, 101, 104, 105, 97.
    # where: T F T U T F -> selected D0, D2, D4; not evaluable D3; evaluable D0, D1, D2, D4, D5.
    # outcome: D0 100 > 102 F; D1 101 > 100 T; D2 104 > 101 T; D3 105 > 104 T; D4 97 > 105 F; D5 unknown.
    # selected: F, T, F -> k 1, n 3, 33.33%. Baseline over the evaluable sessions D0 F, D1 T, D2 T, D4 F, D5 unknown (left out)
    # -> k 2, n 4, 50% (D3 is not evaluable, so its true outcome is not in the baseline).
    opens, closes = [101, 99, 102, None, 103, 98], [102, 100, 101, 104, 105, 97]
    st = build(tmp_path, [sess(d, o, 110, 90, c) for d, o, c in zip(D, opens, closes)])
    m = run(calc, st, plan({"type": "frequency", "outcome": cmp("next_close", ">", "close")}, where=[cmp("open", ">", 100)]))["measure"]
    assert (m["k"], m["n"]) == (1, 3) and m["percent"] == pytest.approx(100 / 3)
    assert (m["hits"], m["misses"], m["unknown"]) == ([iso(D[2])], [iso(D[0]), iso(D[4])], [])
    assert m["baseline"] == {"k": 2, "n": 4, "percent": 50.0}


@calcs()
def test_s6_frequency_unknown_outcome_counted_apart_and_empty_percent(calc, tmp_path):
    # §6 outcome unknown sessions "are in neither figure"; §8 percent null when n is 0. Only the last session is selected, its
    # outcome (next close > close) is unknown: k 0, n 0, percent null, unknown [D2]. Baseline: D0 101 > 100 T, D1 99 > 101 F -> 1/2.
    st = build(tmp_path, [plain(d, c) for d, c in zip(D, [100, 101, 99])])
    m = run(calc, st, plan({"type": "frequency", "outcome": cmp("next_close", ">", "close")}, where=[{"type": "dates", "dates": [iso(D[2])]}]))["measure"]
    assert (m["k"], m["n"], m["percent"], m["unknown"]) == (0, 0, None, [iso(D[2])])
    assert m["baseline"] == {"k": 1, "n": 2, "percent": 50.0}


_CHG = {"type": "change", "from": "prev_close", "to": "close", "unit": "points"}


@calcs()
def test_s6_statistics(calc, tmp_path):
    # §6 statistics of the change in points. Closes 10, 13, 12, 12, 14 -> none, 3, -1, 0, 2. n 4, no_value 1 (D0).
    # mean 1; median of (-1, 0, 2, 3) = 1; sample std sqrt((4 + 4 + 1 + 1) / 3) = sqrt(10 / 3); min -1, max 3.
    # Percentiles (linear): p10 at rank 0.3 -> -1 + 0.3 = -0.7; p25 at 0.75 -> -0.25; p75 at 2.25 -> 2.25; p90 at 2.7 -> 2.7.
    # Shares: positive 2/4, negative 1/4, zero 1/4. Baseline (every session evaluable, with a value): n 4, mean 1, median 1.
    st = build(tmp_path, [plain(d, c) for d, c in zip(D, [10, 13, 12, 12, 14])])
    m = run(calc, st, plan({"type": "statistics", "value": _CHG}))["measure"]
    assert (m["n"], m["no_value"]) == (4, 1)
    assert [m[k] for k in ("mean", "median", "std", "min", "max")] == pytest.approx([1, 1, math.sqrt(10 / 3), -1, 3])
    assert m["percentiles"] == pytest.approx({"10": -0.7, "25": -0.25, "75": 2.25, "90": 2.7})
    assert (m["share_positive"], m["share_negative"], m["share_zero"]) == (0.5, 0.25, 0.25)
    assert m["values"] == [[iso(D[1]), 3.0], [iso(D[2]), -1.0], [iso(D[3]), 0.0], [iso(D[4]), 2.0]]
    assert m["baseline"] == {"n": 4, "mean": 1.0, "median": 1.0}


@calcs()
def test_s6_statistics_baseline_over_evaluable_sessions(calc, tmp_path):
    # §6 statistics baseline: "n, mean and median over every evaluable session of the period that has a value". Same closes; where
    # close > 12.5 selects D1 (3) and D4 (2): n 2, mean 2.5, median 2.5, std sqrt(0.5). Every session is evaluable; D0 has no
    # value -> baseline n 4, mean 1, median 1.
    st = build(tmp_path, [plain(d, c) for d, c in zip(D, [10, 13, 12, 12, 14])])
    m = run(calc, st, plan({"type": "statistics", "value": _CHG}, where=[cmp("close", ">", 12.5)]))["measure"]
    assert (m["n"], m["mean"], m["median"]) == (2, 2.5, 2.5) and m["std"] == pytest.approx(math.sqrt(0.5))
    assert m["baseline"] == {"n": 4, "mean": 1.0, "median": 1.0}


@calcs()
def test_s6_statistics_shares_after_rounding_to_6_decimals(calc, tmp_path):
    # §6 "the shares above, below and equal to zero (after rounding to 6 decimals)": open 0.2 + previous close 0.1 - close 0.3
    # = 5.55e-17 in floating point, which is 0 at 6 decimals: share_zero 1, share_positive 0.
    st = build(tmp_path, [plain(D[0], 0.1), plain(D[1], 0.3, o=0.2)])
    v = {"type": "math", "op": "subtract", "of": [{"type": "math", "op": "add", "of": ["open", "prev_close"]}, "close"]}
    m = run(calc, st, plan({"type": "statistics", "value": v}))["measure"]
    assert (m["n"], m["share_zero"], m["share_positive"], m["share_negative"]) == (1, 1.0, 0.0, 0.0)


@calcs()
def test_s6_statistics_empty_and_single(calc, tmp_path):
    # §8 "std is null when n < 2; every statistic is null when n == 0; ... shares are null when the denominator is 0".
    st = build(tmp_path, [plain(d, c) for d, c in zip(D, [10, 13])])
    one = run(calc, st, plan({"type": "statistics", "value": _CHG}))["measure"]
    assert (one["n"], one["mean"], one["std"]) == (1, 3.0, None)
    none = run(calc, st, plan({"type": "statistics", "value": _CHG}, where=[{"type": "dates", "dates": [iso(D[0])]}]))["measure"]
    assert none["n"] == 0 and none["no_value"] == 1
    assert all(none[k] is None for k in ("mean", "median", "std", "min", "max", "share_positive", "share_negative", "share_zero"))


@calcs()
def test_s8_percentile_keys(calc, tmp_path):
    # §8 "keys are repr of the percentile stripped of a trailing .0": 12.5 -> "12.5", 50 -> "50". Values 3, -1: p50 = 1,
    # p12.5 = -1 + 0.125 * 4 = -0.5.
    st = build(tmp_path, [plain(d, c) for d, c in zip(D, [10, 13, 12])])
    m = run(calc, st, plan({"type": "statistics", "value": _CHG, "percentiles": [12.5, 50]}))["measure"]
    assert m["percentiles"] == pytest.approx({"12.5": -0.5, "50": 1.0})


def _highs_at(tmp_path, minutes_list):
    """One whole session per entry: the high of the day made at that New York time (or a session without bars for None)."""
    out = []
    for d, hhmm in zip(D, minutes_list):
        if hhmm is None:
            out.append(sess(d, 100, 110, 100, 100))
        elif hhmm == "close":
            out.append(sess(d, 100, 110, 100, 110, bars=whole(100, 101)))
        else:
            out.append(sess(d, 100, 110, 100, 100, bars=whole(100, 100, bar(hhmm, 100, 110, 100, 100))))
    return build(tmp_path, out)


@calcs()
def test_s6_time_distribution(calc, tmp_path):
    # §6 bucket floor((t - 570) / 30): 600 -> 1 (10:00-10:30), 629 -> 1, 630 -> 2 (10:30-11:00), the close 959 -> floor(389/30)
    # = 12 (15:30-16:00); one session without minute bars has no value. 13 buckets; n 4, shares 0.5, 0.25, 0.25.
    st = _highs_at(tmp_path, ["10:00", "10:29", "10:30", "close", None])
    m = run(calc, st, plan({"type": "time_distribution", "value": {"type": "time_of", "what": "high"}, "bucket_minutes": 30}))["measure"]
    assert (m["n"], m["no_value"], len(m["buckets"])) == (4, 1, 13)
    counts = {b["start"]: b["count"] for b in m["buckets"]}
    assert (counts["10:00"], counts["10:30"], counts["15:30"], sum(counts.values())) == (2, 1, 1, 4)
    assert m["buckets"][1] == {"start": "10:00", "end": "10:30", "count": 2, "share": 0.5}
    assert m["buckets"][-1]["end"] == "16:00" and m["buckets"][0]["start"] == "09:30"
    assert m["values"] == [[iso(D[0]), 600], [iso(D[1]), 629], [iso(D[2]), 630], [iso(D[3]), 959]]
    assert all(isinstance(t, int) for _, t in m["values"])


@calcs()
def test_s6_time_distribution_last_bucket_cut_at_1600(calc, tmp_path):
    # §8 "every bucket from 09:30 to 16:00, the last cut at 16:00": with 60 minutes, 7 buckets, the last 15:30 -> 16:00, where the
    # close (959: floor(389 / 60) = 6) falls. Empty buckets have share 0 (n is 1, not 0).
    st = _highs_at(tmp_path, ["close"])
    m = run(calc, st, plan({"type": "time_distribution", "value": {"type": "time_of", "what": "high"}, "bucket_minutes": 60}))["measure"]
    assert [(b["start"], b["end"]) for b in m["buckets"]] == [("09:30", "10:30"), ("10:30", "11:30"), ("11:30", "12:30"), ("12:30", "13:30"),
                                                              ("13:30", "14:30"), ("14:30", "15:30"), ("15:30", "16:00")]
    assert [b["count"] for b in m["buckets"]] == [0, 0, 0, 0, 0, 0, 1] and m["buckets"][0]["share"] == 0.0


@calcs()
def test_s6_path(calc, tmp_path):
    # §6/§8 path open -> open + 12, step 5: offsets 0, 5, 10, then the length 12. Price at 570 is the open, else the last bar
    # before the minute.  D0: open 100; 09:34 101 (at 575); 09:39 102 (at 580); 09:41 99 (at 582) -> 0, 1, 2, -1 %.
    # D1: open 200; 202, 198, 204 -> 0, 1, -1, 2 %.  D2: no minute bars -> left out.
    # Per step: offset 10 has (2, -1): mean 0.5, median 0.5, p10 -1 + 0.1 * 3 = -0.7, p25 -0.25, p75 1.25, p90 1.7.
    mk = lambda o, a, b, c: whole(o, o, flat("09:34", a), flat("09:39", b), flat("09:41", c))  # noqa: E731
    st = build(tmp_path, [sess(D[0], 100, 102, 99, 100, bars=mk(100, 101, 102, 99)), sess(D[1], 200, 204, 198, 200, bars=mk(200, 202, 198, 204)),
                          plain(D[2], 100)])
    m = run(calc, st, plan({"type": "path", "from": "open", "to": {"anchor": "open", "minutes": 12}, "step_minutes": 5}))["measure"]
    assert (m["n"], m["left_out"], m["length_minutes"]) == (2, 1, 12)
    assert [(s["offset_minutes"], s["label"], s["n"]) for s in m["steps"]] == [(0, "09:30", 2), (5, "09:35", 2), (10, "09:40", 2), (12, "09:42", 2)]
    assert [s["mean"] for s in m["steps"]] == pytest.approx([0, 1, 0.5, 0.5])
    s10 = m["steps"][2]
    assert [s10[k] for k in ("median", "p10", "p25", "p75", "p90")] == pytest.approx([0.5, -0.7, -0.25, 1.25, 1.7])


@calcs()
def test_s6_path_relative_to_and_sessions_left_out(calc, tmp_path):
    # §8 path relative_to the previous close: D0 has none -> left out. D1: prev close 100, prices 101 (570, the open), 102 (575)
    # -> 1, 2 %. D2: first bar 09:40, so the price at 575 is missing -> left out. D3: prev close (D2's) 0 -> left out ("equal to 0").
    # D4: previous close D3's 50; prices 50, 55 -> 0, 10 %. n 2, left_out 3. Step means (1 + 0) / 2 and (2 + 10) / 2.
    st = build(tmp_path, [sess(D[0], 100, 100, 100, 100, bars=whole(100, 100)),
                          sess(D[1], 101, 102, 101, 100, bars=whole(101, 0, flat("09:34", 102))),
                          sess(D[2], 100, 100, 0, 0, bars=whole(100, 0, first="09:40")),
                          sess(D[3], 50, 55, 50, 50, bars=whole(50, 50, flat("09:34", 55))),
                          sess(D[4], 50, 55, 50, 50, bars=whole(50, 50, flat("09:34", 55)))])
    m = run(calc, st, plan({"type": "path", "from": "open", "to": {"anchor": "open", "minutes": 5}, "step_minutes": 5, "relative_to": "prev_close"}))["measure"]
    assert (m["n"], m["left_out"], m["length_minutes"]) == (2, 3, 5)
    assert [s["mean"] for s in m["steps"]] == pytest.approx([(1 + 0) / 2, (2 + 10) / 2])


@calcs()
def test_s6_path_most_common_length_largest_on_a_tie(calc, tmp_path):
    # §8 length_minutes "the most common L_d (the largest on a tie); sessions with another length are left out". From 14:30 London
    # to 11:00 NY: 09:30 -> 11:00 (90) on 10-23 and 10-24, 10:30 -> 11:00 (30) on 10-28 and 10-29. 2 against 2 -> 90; the two
    # short sessions are left out. Every used session starts at 09:30, so the labels are 09:30, 10:00, 10:30, 11:00.
    days = [date(2024, 10, 23), date(2024, 10, 24), date(2024, 10, 28), date(2024, 10, 29)]
    st = build(tmp_path, [sess(d, 100, 100, 100, 100, bars=whole(100, 100)) for d in days])
    m = run(calc, st, plan({"type": "path", "from": {"clock": "14:30", "zone": "Europe/London"}, "to": "11:00", "step_minutes": 30}))["measure"]
    assert (m["n"], m["left_out"], m["length_minutes"]) == (2, 2, 90)
    assert [s["label"] for s in m["steps"]] == ["09:30", "10:00", "10:30", "11:00"]


@calcs()
def test_s6_path_label_null_when_the_start_differs(calc, tmp_path):
    # §8 "label is the clock time of F + o when every session used has the same F, else null": 14:30 -> 16:00 London is 09:30 ->
    # 11:00 NY on 10-24 and 10:30 -> 12:00 NY on 10-28: both 90 minutes long, both used, different F -> labels null.
    days = [date(2024, 10, 24), date(2024, 10, 28)]
    st = build(tmp_path, [sess(d, 100, 100, 100, 100, bars=whole(100, 100)) for d in days])
    m = run(calc, st, plan({"type": "path", "from": {"clock": "14:30", "zone": "Europe/London"}, "to": {"clock": "16:00", "zone": "Europe/London"},
                            "step_minutes": 30}))["measure"]
    assert (m["n"], m["length_minutes"]) == (2, 90)
    assert [s["label"] for s in m["steps"]] == [None] * 4


@calcs()
def test_s6_path_to_the_close(calc, tmp_path):
    # §6 path 15:50 -> close, step 5: offsets 0, 5, 10. Regular day: 15:49 bar 100 (price at 950), 15:54 bar 101 (at 955), the
    # daily close 103 (at 960) -> 0, 1, 3 %. Early close: 15:50 is outside the session -> left out. n 1, left_out 1.
    st = build(tmp_path, [sess(REG, 100, 103, 100, 103, bars=whole(100, 101, flat("15:49", 100), flat("15:54", 101))),
                          sess(EARLY, 100, 103, 100, 103, bars=whole(100, 101, last="12:59"))])
    m = run(calc, st, plan({"type": "path", "from": "15:50", "to": "close", "step_minutes": 5}))["measure"]
    assert (m["n"], m["left_out"], m["length_minutes"]) == (1, 1, 10)
    assert [s["mean"] for s in m["steps"]] == pytest.approx([0, 1, 3])
    assert [s["label"] for s in m["steps"]] == ["15:50", "15:55", "16:00"]


@calcs()
def test_s6_path_with_no_session_used(calc, tmp_path):
    # §8 "When no session is used (n is 0), steps is []; length_minutes is then null if no selected whole minute session has
    # F_d < T_d". The only session has no minute bars.
    st = build(tmp_path, [plain(D[0], 100)])
    m = run(calc, st, plan({"type": "path", "from": "open", "to": "10:00", "step_minutes": 5}))["measure"]
    assert (m["n"], m["left_out"], m["length_minutes"], m["steps"]) == (0, 1, None, [])


@calcs()
def test_s6_race(calc, tmp_path):
    # §6 race a (>= 105) against b (<= 95), open -> close, on the sessions of test_s5_before: A a_first, B b_first, C same_minute,
    # D b_first (ta missing, tb exists), E a_first, F neither, G not evaluable (no minute bars), H b_first (tb 660 < ta 959).
    # n = 7: a_first 2, b_first 3, same_minute 1, neither 1.
    st = build(tmp_path, _race_sessions())
    m = run(calc, st, plan({"type": "race", "a": {"type": "reaches", "level": 105, "side": "at_or_above"},
                            "b": {"type": "reaches", "level": 95, "side": "at_or_below"}}))["measure"]
    assert {k: m[k] for k in ("n", "a_first", "b_first", "same_minute", "neither", "not_evaluable")} == \
        {"n": 7, "a_first": 2, "b_first": 3, "same_minute": 1, "neither": 1, "not_evaluable": 1}
    assert m["dates"] == {"a_first": [iso(D[0]), iso(D[4])], "b_first": [iso(D[1]), iso(D[3]), iso(D[7])], "same_minute": [iso(D[2])],
                          "neither": [iso(D[5])]}


@calcs()
def test_s6_race_window_missing_is_not_evaluable(calc, tmp_path):
    # §6 race: sessions on which the window does not exist are not evaluable: 10:00 -> 14:00 on an early close.
    st = build(tmp_path, [sess(REG, 100, 105, 100, 100, bars=whole(100, 100, bar("10:00", 100, 105, 100, 100))),
                          sess(EARLY, 100, 105, 100, 100, bars=whole(100, 100, bar("10:00", 100, 105, 100, 100), last="12:59"))])
    m = run(calc, st, plan({"type": "race", "a": {"type": "reaches", "level": 105, "side": "at_or_above"},
                            "b": {"type": "reaches", "level": 95, "side": "at_or_below"}, "from": "10:00", "to": "14:00"}))["measure"]
    assert (m["n"], m["a_first"], m["not_evaluable"]) == (1, 1, 1)


@pytest.mark.parametrize("order,want", [
    ("date", [0, 1, 2, 3, 4]),
    ("date_desc", [4, 3, 2, 1, 0]),
    ("first_column", [1, 3, 4, 0, 2]),        # 1 (D1), 1 (D3; tie by date), 2 (D4), 3 (D0), missing (D2) last
    ("first_column_desc", [0, 4, 1, 3, 2]),   # 3, 2, 1 (D1), 1 (D3; tie by date ascending), missing last
])
@calcs()
def test_s6_rows_order_and_limit(calc, order, want, tmp_path):
    # §8 rows order; volumes 3, 1, null, 1, 2. total 5; with limit 2 the first two in that order.
    st = build(tmp_path, [plain(d, 100, v=v) for d, v in zip(D, [3, 1, None, 1, 2])])
    m = run(calc, st, plan({"type": "rows", "columns": [{"label": "v", "value": "volume"}], "order": order}))["measure"]
    assert [r["date"] for r in m["rows"]] == [iso(D[i]) for i in want] and m["total"] == 5 and m["columns"] == ["v"]
    m2 = run(calc, st, plan({"type": "rows", "columns": [{"label": "v", "value": "volume"}], "order": order, "limit": 2}))["measure"]
    assert [r["date"] for r in m2["rows"]] == [iso(D[i]) for i in want[:2]] and m2["total"] == 5


@calcs()
def test_s6_more_measures_are_not_calculated(calc, tmp_path):
    # §6 "more_measures: not calculated here": the result carries the first measure only.
    st = build(tmp_path, [plain(d, 100 + j) for j, d in enumerate(D[:3])])
    r = run(calc, st, plan({"type": "count"}, more_measures=[{"type": "frequency", "outcome": _C1}]))
    assert r["measure"]["type"] == "count" and r["measure"]["selected"] == 3


# ----------------------------------------------------------------------------- split_by and groups
_WEEK = [(100, 101), (100, 99), (102, 101), (100, 102), (101, 100), (102, 103), (99, 100), (100, 101)]  # (open, close), D[4] .. D[11]


@calcs()
def test_s6_split_by_weekday_with_baselines(calc, tmp_path):
    # §6 split_by weekday; where close > 100; outcome close > open. Sessions Mon 09-09 .. Wed 09-18:
    # 09-09 Mon (100, 101) sel, up | 09-10 Tue (100, 99) -, down | 09-11 Wed (102, 101) sel, down | 09-12 Thu (100, 102) sel, up
    # 09-13 Fri (101, 100) -, down | 09-16 Mon (102, 103) sel, up | 09-17 Tue (99, 100) -, up | 09-18 Wed (100, 101) sel, up
    # Monday k 2/2, baseline 2/2. Tuesday nothing selected: 0/0, percent null; baseline 1/2. Wednesday 1/2, baseline 1/2.
    # Thursday 1/1, baseline 1/1. Friday 0/0, baseline 0/1 = 0%.
    st = build(tmp_path, [sess(d, o, 110, 90, c) for d, (o, c) in zip(D[4:12], _WEEK)])
    r = run(calc, st, plan({"type": "frequency", "outcome": cmp("close", ">", "open")}, where=[cmp("close", ">", 100)], split_by={"type": "weekday"}))
    g = {x["group"]: x for x in r["split"]}
    assert [x["group"] for x in r["split"]] == ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
    got = {k: (v["selected"], v["measure"]["k"], v["measure"]["n"], v["measure"]["percent"], v["measure"]["baseline"]) for k, v in g.items()}
    assert got == {"Monday": (2, 2, 2, 100.0, {"k": 2, "n": 2, "percent": 100.0}), "Tuesday": (0, 0, 0, None, {"k": 1, "n": 2, "percent": 50.0}),
                   "Wednesday": (2, 1, 2, 50.0, {"k": 1, "n": 2, "percent": 50.0}), "Thursday": (1, 1, 1, 100.0, {"k": 1, "n": 1, "percent": 100.0}),
                   "Friday": (0, 0, 0, None, {"k": 0, "n": 1, "percent": 0.0})}
    assert g["Wednesday"]["dates"] == ["2024-09-11", "2024-09-18"]


@calcs()
def test_s6_split_by_weekday_count_is_the_groups_own(calc, tmp_path):
    # §6 "a count gives the group's own sessions in the period, not evaluable and evaluable": Mondays 2 in the period, 2 selected.
    st = build(tmp_path, [sess(d, o, 110, 90, c) for d, (o, c) in zip(D[4:12], _WEEK)])
    r = run(calc, st, plan({"type": "count"}, where=[cmp("close", ">", 100)], split_by={"type": "weekday"}))
    g = {x["group"]: x["measure"] for x in r["split"]}
    assert g["Tuesday"] == {"type": "count", "selected": 0, "in_period": 2, "not_evaluable": 0, "evaluable": 2, "percent": 0.0}
    assert g["Friday"] == {"type": "count", "selected": 0, "in_period": 1, "not_evaluable": 0, "evaluable": 1, "percent": 0.0}


@calcs()
def test_s6_split_labels_month_quarter_year(calc, tmp_path):
    # §8 split labels: month "1" .. "12" (all twelve); quarter "1" .. "4"; year every year with a session in the period.
    days = [date(2023, 12, 29), date(2024, 1, 2)]
    st = build(tmp_path, [plain(d, 100) for d in days])
    for unit, labels in (("month", [str(m) for m in range(1, 13)]), ("quarter", ["1", "2", "3", "4"]), ("year", ["2023", "2024"])):
        r = run(calc, st, plan({"type": "count"}, split_by={"type": unit}))
        assert [x["group"] for x in r["split"]] == labels
    r = run(calc, st, plan({"type": "count"}, split_by={"type": "month"}))
    g = {x["group"]: x["measure"]["in_period"] for x in r["split"]}
    assert (g["1"], g["12"], g["6"]) == (1, 1, 0)


@calcs()
def test_s6_split_by_buckets(calc, tmp_path):
    # §6 split_by buckets of the change in points with edges 0, 1: groups value < 0, 0 <= value < 1, value >= 1; labels "below 0",
    # "0 to 1", "1 or more". Closes 101, 100, 101, 100.5, 101.5, 101.5, 101.7 -> none, -1, 1, -0.5, 1, 0, 0.2.
    # Where close > 100.2: T F T T T T T.  below 0: D1 (no), D3 (yes) -> count 1 of 2, 50%.  0 to 1: D5 (0, on the edge), D6 -> 2 of 2.
    # 1 or more: D2 (1, on the edge), D4 -> 2 of 2.  D0 has no value and is selected: split_no_value 1.
    st = build(tmp_path, [plain(d, c) for d, c in zip(D, [101, 100, 101, 100.5, 101.5, 101.5, 101.7])])
    r = run(calc, st, plan({"type": "count"}, where=[cmp("close", ">", 100.2)], split_by={"type": "buckets", "value": _CHG, "edges": [0, 1]}))
    assert [x["group"] for x in r["split"]] == ["below 0", "0 to 1", "1 or more"]
    got = {x["group"]: (x["selected"], x["measure"]["in_period"], x["measure"]["percent"], x["dates"]) for x in r["split"]}
    assert got == {"below 0": (1, 2, 50.0, [iso(D[3])]), "0 to 1": (2, 2, 100.0, [iso(D[5]), iso(D[6])]),
                   "1 or more": (2, 2, 100.0, [iso(D[2]), iso(D[4])])}
    assert r["split_no_value"] == 1
    # the top level measures every selected session, with or without a value: 6 of 7, none not evaluable
    assert r["measure"] == {"type": "count", "selected": 6, "in_period": 7, "not_evaluable": 0, "evaluable": 7, "percent": 600 / 7}


@calcs()
def test_s6_split_bucket_labels(calc, tmp_path):
    # §8 "the edges written with repr(float) stripped of a trailing .0": -0.5, 2.5 -> "below -0.5", "-0.5 to 2.5", "2.5 or more".
    st = build(tmp_path, [plain(d, c) for d, c in zip(D, [100, 101])])
    r = run(calc, st, plan({"type": "count"}, split_by={"type": "buckets", "value": _CHG, "edges": [-0.5, 2.5]}))
    assert [x["group"] for x in r["split"]] == ["below -0.5", "-0.5 to 2.5", "2.5 or more"]


@calcs()
def test_s6_split_buckets_frequency_baseline_is_the_groups_own(calc, tmp_path):
    # §6 "Every session of the period that has a value belongs to its group, selected or not ... its baseline is over the group's
    # own evaluable sessions". Buckets of the change (edge 0); where close > 100; outcome next close > close.
    # Closes 100, 101, 99.5, 102, 98, 103 -> change none, 1, -1.5, 2.5, -4, 5. Outcome: T, F, T, F, T, unknown.
    # ">= 0" group: D1 (sel, F), D3 (sel, F), D5 (sel, unknown) -> k 0, n 2; baseline 0/2.
    # "below 0" group: D2 (not sel, T), D4 (not sel, T) -> 0/0, baseline 2/2 = 100%.
    st = build(tmp_path, [plain(d, c) for d, c in zip(D, [100, 101, 99.5, 102, 98, 103])])
    r = run(calc, st, plan({"type": "frequency", "outcome": cmp("next_close", ">", "close")}, where=[cmp("close", ">", 100)],
                           split_by={"type": "buckets", "value": _CHG, "edges": [0]}))
    g = {x["group"]: x["measure"] for x in r["split"]}
    assert (g["0 or more"]["k"], g["0 or more"]["n"], g["0 or more"]["baseline"]) == (0, 2, {"k": 0, "n": 2, "percent": 0.0})
    assert (g["below 0"]["n"], g["below 0"]["baseline"]) == (0, {"k": 2, "n": 2, "percent": 100.0})
    assert r["split_no_value"] == 0  # D0 (no value) is not selected (close 100 is not > 100)


@calcs()
def test_s6_groups(calc, tmp_path):
    # §6 groups. Closes 09-03 100, 09-04 101, 09-05 102, 09-06 103, 09-09 104, 09-10 105. Study period 09-03 .. 09-06, where close
    # > 100.5, count. Top level: 4 sessions, selected 09-04, 09-05, 09-06 (3), 75%; one condition counted.
    # Group "thu": the study's condition, then weekday thu -> 09-05 only; its conditions list has 2 entries.
    # Group "later": its own period start 09-05 replaces the study's entirely, its end left out stays open -> 09-05 .. 09-10 (4).
    st = build(tmp_path, [plain(d, 100 + j) for j, d in enumerate(D[:6])])
    r = run(calc, st, plan({"type": "count"}, where=[cmp("close", ">", 100.5)], period={"start": "2024-09-03", "end": "2024-09-06"},
                           groups=[{"label": "thu", "where": [{"type": "weekday", "days": ["thu"]}]}, {"label": "later", "period": {"start": "2024-09-05"}}]))
    assert (r["measure"]["selected"], r["measure"]["in_period"], r["measure"]["percent"], len(r["conditions"])) == (3, 4, 75.0, 1)
    g = {x["label"]: x for x in r["groups"]}
    assert g["thu"]["selected"] == ["2024-09-05"] and len(g["thu"]["conditions"]) == 2 and g["thu"]["sessions"]["in_period"] == 4
    assert g["thu"]["conditions"][1] == {"true": 1, "false": 3, "unknown": 0, "cumulative_true": 1}
    assert g["later"]["sessions"]["in_period"] == 4 and g["later"]["sessions"]["last"] == "2024-09-10"
    assert g["later"]["selected"] == ["2024-09-05", "2024-09-06", "2024-09-09", "2024-09-10"]


@calcs()
def test_s6_groups_with_their_own_measure(calc, tmp_path):
    # §6 "the group's measure if it has one". Both groups measure a frequency of close > open; the study counts.
    # opens 99, 102, 101, 104; closes 100, 101, 102, 103. Group "mon-wed" (weekday tue, wed: 09-03, 09-04): up, down -> 1/2.
    # Group "thu-fri" (09-05, 09-06): up, down -> 1/2. Top level: count of 4.
    st = build(tmp_path, [sess(d, o, 110, 90, c) for d, o, c in zip(D, [99, 102, 101, 104], [100, 101, 102, 103])])
    f = {"type": "frequency", "outcome": cmp("close", ">", "open")}
    r = run(calc, st, plan({"type": "count"}, groups=[{"label": "a", "where": [{"type": "weekday", "days": ["tue", "wed"]}], "measure": f},
                                                     {"label": "b", "where": [{"type": "weekday", "days": ["thu", "fri"]}], "measure": f}]))
    assert r["measure"]["type"] == "count" and r["measure"]["selected"] == 4
    g = {x["label"]: x["measure"] for x in r["groups"]}
    assert (g["a"]["k"], g["a"]["n"], g["b"]["k"], g["b"]["n"]) == (1, 2, 1, 2)
    # each group's baseline is over its own evaluable sessions: all 4 (the weekday condition is false, not unknown, on the others):
    # up, down, up, down -> 2 / 4
    assert g["a"]["baseline"] == g["b"]["baseline"] == {"k": 2, "n": 4, "percent": 50.0}


# ============================================================================= §8 the shape
@calcs()
def test_s8_sessions_block(calc, tmp_path):
    # §8 sessions: in_period, first, last (ISO), with_minute_bars counted among the sessions of the period: 3 sessions, 2 with
    # whole minute bars, but the period leaves the first out -> 2 in the period, 1 with minute bars.
    st = build(tmp_path, [sess(D[0], 100, 100, 100, 100, bars=whole(100, 100)), plain(D[1], 100), sess(D[2], 100, 100, 100, 100, bars=whole(100, 100))])
    r = run(calc, st, plan({"type": "count"}, period={"start": "2024-09-04"}))
    assert r["sessions"] == {"in_period": 2, "first": "2024-09-04", "last": "2024-09-05", "with_minute_bars": 1}
    assert r["selected"] == ["2024-09-04", "2024-09-05"] and r["not_evaluable"] == []


# ============================================================================= depth: places where two readings are plausible
@calcs()
def test_d_rounding_before_deriving_makes_a_tie_and_time_of_takes_the_first(calc, tmp_path):
    # §1 prices are rounded "when it is loaded, before anything is derived from it": highs 100.00001 (10:00) and 100.00004 (11:00)
    # are both 100.0, a tie, so time_of high is the first, 600 (unrounded the 11:00 bar would win: 660).
    b = whole(99, 99, bar("10:00", 99, 100.00001, 99, 99), bar("11:00", 99, 100.00004, 99, 99))
    st = build(tmp_path, [sess(D[0], 99, 100.00004, 99, 99, bars=b)])
    assert column(calc, st, {"type": "time_of", "what": "high"}) == {iso(D[0]): 600.0}


@calcs()
def test_d_time_of_when_a_bar_equals_the_closing_high(calc, tmp_path):
    # §3 time_of: "the first of the window's observations whose high equals the highest high". The 10:00 bar reaches 105 and the
    # close is 105: the first observation with 105 is 10:00 -> 600. (The parenthetical "When the session's closing price is its
    # high, the time is the last minute" read literally would give 959; the rule "first" is the one tested.)
    st = build(tmp_path, [sess(D[0], 100, 105, 100, 105, bars=whole(100, 104, bar("10:00", 100, 105, 100, 101)))])
    assert column(calc, st, {"type": "time_of", "what": "high"}) == {iso(D[0]): 600.0}


@calcs()
def test_d_any_value_used_as_a_level_is_rounded_to_4(calc, tmp_path):
    # §4 "a level L (a value of the session, rounded to 4 decimals)": close / 3 = 33.3333333 -> 33.3333, which a bar high of
    # 33.3333 reaches (at 6 decimals, unrounded, 33.333333 > 33.3333 and it would not).
    b = whole(30, 30, bar("10:00", 30, 33.3333, 30, 30))
    st = build(tmp_path, [sess(D[0], 30, 33.3333, 30, 100, bars=b)])
    lvl = {"type": "math", "op": "divide", "of": ["close", 3]}
    assert truth(calc, st, {"type": "touches", "level": lvl, "side": "at_or_above", "from": "10:00", "to": "11:00"}) == {iso(D[0]): True}
    v = {"type": "first_time", "event": {"type": "reaches", "level": lvl, "side": "at_or_above"}}
    assert column(calc, st, v) == {iso(D[0]): 600.0}


@calcs()
def test_d_compare_rounds_to_6_not_4(calc, tmp_path):
    # §1 a compare rounds to 6 decimals only: close / 3 = 33.333333 > 33.33333 is true (rounded to 4 first it would be false).
    st = build(tmp_path, [plain(D[0], 100)])
    assert truth(calc, st, cmp({"type": "math", "op": "divide", "of": ["close", 3]}, ">", 33.33333)) == {iso(D[0]): True}


@calcs()
def test_d_numbers_are_not_rounded_for_display(calc, tmp_path):
    # §8 "Numbers are not rounded for display": the gap from 100 to 101 is returned as (101 / 100 - 1) * 100, 1.0000000000000009,
    # and close / 3 as 100 / 3.
    st = build(tmp_path, [plain(D[0], 100), plain(D[1], 101, o=101)])
    got = columns(calc, st, ["gap_percent", {"type": "math", "op": "divide", "of": ["close", 3]}])
    assert got[iso(D[1])] == [(101 / 100 - 1) * 100, 101 / 3]


@calcs()
def test_d_between_and_buckets_compare_at_6_decimals(calc, tmp_path):
    # §5 between and §6 bucket edges are compared by the rule of §1. Gaps: D1 (99 / 100 - 1) * 100 = -1.0000000000000009 -> -1.0;
    # D2 (101 / 100 - 1) * 100 = 1.0000000000000009 -> 1.0 (prev closes 100). between -1 and 1: both true. Buckets with edges
    # -1, 1: D1 is in "-1 to 1" (not "below -1"), D2 in "1 or more".
    st = build(tmp_path, [plain(D[0], 100), plain(D[1], 100, o=99), plain(D[2], 100, o=101)])
    got = truth(calc, st, {"type": "between", "value": "gap_percent", "low": -1, "high": 1})
    assert (got[iso(D[1])], got[iso(D[2])]) == (True, True)
    r = run(calc, st, plan({"type": "count"}, split_by={"type": "buckets", "value": "gap_percent", "edges": [-1, 1]}))
    assert {x["group"]: x["dates"] for x in r["split"]} == {"below -1": [], "-1 to 1": [iso(D[1])], "1 or more": [iso(D[2])]}


@calcs()
def test_d_vix_row_with_null_close_still_gives_its_open(calc, tmp_path):
    # §1 "a row whose requested field is null gives no value": only the requested field matters for the VIX. The row has a null
    # close and an open of 15 -> vix open 15, vix close none. (Dropping VIX rows with a null close, as D does, would lose the open.)
    st = build(tmp_path, [plain(D[0], 100)], vix={D[0]: {"open": 15, "close": None}})
    got = columns(calc, st, [{"type": "vix", "field": "open", "day": 0}, {"type": "vix", "field": "close", "day": 0}])
    assert got == {iso(D[0]): [15.0, None]}


@calcs()
def test_d_bars_on_a_date_without_a_daily_row_make_no_session(calc, tmp_path):
    # §1 "The sessions of the instrument are exactly the dates of D": bars on D1 with no daily row; sessions D0, D2 and the
    # previous close of D2 is D0's.
    st = build(tmp_path, [plain(D[0], 100), sess(D[1], bars=whole(101, 101), no_daily=True), plain(D[2], 102)])
    r = run(calc, st, plan({"type": "rows", "columns": [{"label": "pc", "value": "prev_close"}]}))
    assert r["sessions"]["in_period"] == 2
    assert {x["date"]: x["values"][0] for x in r["measure"]["rows"]} == {iso(D[0]): None, iso(D[2]): 100.0}


@calcs()
def test_d_premarket_bar_is_not_the_last_bar_before_a_moment(calc, tmp_path):
    # §1 bars outside the session are dropped before anything else: the first session bar is 09:40 and a 09:29 bar exists; the
    # price at 09:35 has no value (no kept bar before 575); it is not the 09:29 bar's 99.
    st = build(tmp_path, [sess(D[0], 100, 101, 99, 100, bars=[flat("09:29", 99), flat("09:40", 100), flat("15:59", 100)])])
    assert column(calc, st, price("09:35")) == {iso(D[0]): None}


@calcs()
def test_d_period_close_end_test_uses_the_whole_record_not_the_period(calc, tmp_path):
    # §3 period_close "provided D has a session dated after the end of Q": D (the whole record) runs to 09-23 although the study
    # period ends Fri 09-13; at 09-11 the week's close (09-13, 104) has a value.
    days, st = _weeks(tmp_path)
    got = column(calc, st, {"type": "period_close", "unit": "week", "offset": 0}, period={"end": "2024-09-13"})
    assert got["2024-09-11"] == 104.0 and got["2024-09-13"] == 104.0


@calcs()
def test_d_next_session_after_the_period_end_is_used(calc, tmp_path):
    # §6 "Values may reach outside the period": the next close of the period's last session (09-05) is 09-06's 103.
    st = build(tmp_path, [plain(d, 100 + j) for j, d in enumerate(D[:4])])
    assert column(calc, st, "next_close", period={"end": "2024-09-05"}) == {iso(D[0]): 101.0, iso(D[1]): 102.0, iso(D[2]): 103.0}


@calcs()
def test_d_trading_day_of_month_counts_from_D_not_from_the_period(calc, tmp_path):
    # §3 trading_day_of_month is counted in D: with the period starting 10-02, 10-02 is still the 2nd October session (10-01 is in D).
    days = weekdays(7, date(2024, 9, 26))
    st = build(tmp_path, [plain(d, 100) for d in days])
    got = column(calc, st, {"type": "calendar", "field": "trading_day_of_month"}, period={"start": "2024-10-02"})
    assert got == {"2024-10-02": 2.0, "2024-10-03": 3.0, "2024-10-04": 4.0}


@calcs()
def test_d_streak_and_rolling_reach_before_the_period(calc, tmp_path):
    # §3 streak and rolling look at sessions before the period: period from 09-09; closes 100 .. 104 rising from 09-03.
    # streak of up closes ending 0 at 09-09: 09-09, 09-06, 09-05, 09-04 up, 09-03 unknown -> 4. rolling mean of 3 closes ending -1
    # at 09-09: (101 + 102 + 103) / 3 = 102.
    st = build(tmp_path, [plain(d, 100 + j) for j, d in enumerate(D[:5])])
    got = columns(calc, st, [{"type": "streak", "of": _UP, "ending_day": 0}, {"type": "rolling", "stat": "mean", "value": "close", "sessions": 3}],
                  period={"start": "2024-09-09"})
    assert got == {"2024-09-09": [4.0, 102.0]}


@calcs()
def test_d_streak_and_rolling_ending_after_the_last_session(calc, tmp_path):
    # §3 streak: "No value when session i + e does not exist"; rolling: "No value when any of those sessions does not exist".
    # ending_day +1 at the last session -> none for both; at D0 streak ending +1 looks at D1 (close up, D0 unknown) -> 1.
    st = build(tmp_path, [plain(d, 100 + j) for j, d in enumerate(D[:2])])
    got = columns(calc, st, [{"type": "streak", "of": _UP, "ending_day": 1}, {"type": "rolling", "stat": "sum", "value": "close", "sessions": 2, "ending_day": 1}])
    assert got == {iso(D[0]): [1.0, 201.0], iso(D[1]): [None, None]}


@calcs()
def test_d_group_period_with_only_an_end_starts_at_the_beginning(calc, tmp_path):
    # §6 a group's period "replaces the study's period entirely": the study starts 09-05; the group gives only an end, 09-04, so
    # its start is open -> 09-03, 09-04 (2 sessions), not empty.
    st = build(tmp_path, [plain(d, 100 + j) for j, d in enumerate(D[:4])])
    r = run(calc, st, plan({"type": "count"}, where=[cmp("close", ">", 99)], period={"start": "2024-09-05"},
                           groups=[{"label": "early", "period": {"end": "2024-09-04"}}, {"label": "all", "period": {}}]))
    g = {x["label"]: x for x in r["groups"]}
    assert g["early"]["selected"] == ["2024-09-03", "2024-09-04"]
    assert g["all"]["sessions"]["in_period"] == 4  # an empty group period: both ends open


@calcs()
def test_d_split_year_labels_only_years_in_the_period(calc, tmp_path):
    # §8 year: "every year that has a session in the period": sessions 2023-12-29 and 2024-01-02, period from 2024 -> ["2024"].
    st = build(tmp_path, [plain(date(2023, 12, 29), 100), plain(date(2024, 1, 2), 100)])
    r = run(calc, st, plan({"type": "count"}, split_by={"type": "year"}, period={"start": "2024-01-01"}))
    assert [x["group"] for x in r["split"]] == ["2024"]


@calcs()
def test_d_split_empty_group_count(calc, tmp_path):
    # §6/§8 a month with no session: in the period 0, evaluable 0, percent null.
    st = build(tmp_path, [plain(date(2024, 1, 2), 100)])
    r = run(calc, st, plan({"type": "count"}, split_by={"type": "month"}))
    g = {x["group"]: x["measure"] for x in r["split"]}
    assert g["6"] == {"type": "count", "selected": 0, "in_period": 0, "not_evaluable": 0, "evaluable": 0, "percent": None}


@calcs()
def test_d_split_group_not_evaluable_left_out_of_its_baseline(calc, tmp_path):
    # §6 a group's baseline is over its own evaluable sessions. Weekday split, where open > 100 (null open on Tue 09-10 ->
    # not evaluable), outcome close > 100. Tuesdays: 09-03 (open 101, close 101: sel, T), 09-10 (open null, close 101: not
    # evaluable). Tuesday k 1/1, baseline 1/1 (09-10 excluded although its outcome is true); count not_evaluable 1.
    st = build(tmp_path, [sess(D[0], 101, 102, 100, 101), sess(D[5], None, 102, 100, 101)])
    r = run(calc, st, plan({"type": "frequency", "outcome": cmp("close", ">", 100)}, where=[cmp("open", ">", 100)], split_by={"type": "weekday"}))
    tue = {x["group"]: x for x in r["split"]}["Tuesday"]["measure"]
    assert (tue["k"], tue["n"], tue["baseline"]) == (1, 1, {"k": 1, "n": 1, "percent": 100.0})
    r2 = run(calc, st, plan({"type": "count"}, where=[cmp("open", ">", 100)], split_by={"type": "weekday"}))
    assert {x["group"]: x for x in r2["split"]}["Tuesday"]["measure"]["not_evaluable"] == 1


@calcs()
def test_d_dst_change_of_new_york_itself(calc, tmp_path):
    # §1 a bar belongs to its New York date and minute: 2024-11-01 (EDT, 09:30 = 13:30 UTC) and 2024-11-04 (EST, 09:30 = 14:30 UTC)
    # are both whole sessions and the price at 10:00 is the 09:59 bar's on each (101, 201).
    a, b = date(2024, 11, 1), date(2024, 11, 4)
    st = build(tmp_path, [sess(a, 100, 101, 100, 100, bars=whole(100, 100, flat("09:59", 101))),
                          sess(b, 200, 201, 200, 200, bars=whole(200, 200, flat("09:59", 201)))])
    r = run(calc, st, plan({"type": "rows", "columns": [{"label": "p", "value": price("10:00")}]}))
    assert r["sessions"]["with_minute_bars"] == 2
    assert {x["date"]: x["values"][0] for x in r["measure"]["rows"]} == {iso(a): 101.0, iso(b): 201.0}


@calcs()
def test_d_open_plus_minutes_past_an_early_close(calc, tmp_path):
    # §2 open + 240 = 810: inside a regular session (the 13:29 bar, 101), after 780 on an early close (no value).
    st = build(tmp_path, [sess(REG, 100, 101, 100, 100, bars=whole(100, 100, flat("13:29", 101))),
                          sess(EARLY, 100, 101, 100, 100, bars=whole(100, 100, flat("12:00", 101), last="12:59"))])
    assert column(calc, st, price({"anchor": "open", "minutes": 240})) == {iso(REG): 101.0, iso(EARLY): None}


@calcs()
def test_d_race_level_without_value_is_not_evaluable(calc, tmp_path):
    # §6 race: only sessions on which "both levels have a value" are counted; b = the next close, none on the last session.
    b = whole(100, 100, bar("10:00", 100, 105, 100, 100))
    st = build(tmp_path, [sess(D[0], 100, 105, 100, 100, bars=b), sess(D[1], 100, 105, 100, 100, bars=b)])
    m = run(calc, st, plan({"type": "race", "a": {"type": "reaches", "level": 105, "side": "at_or_above"},
                            "b": {"type": "reaches", "level": {"type": "level", "base": "next_close", "percent": -5}, "side": "at_or_below"}}))["measure"]
    assert (m["n"], m["a_first"], m["not_evaluable"]) == (1, 1, 1)


@calcs()
def test_d_vwap_and_volume_between_need_a_whole_session(calc, tmp_path):
    # §3 vwap: "whole minute session only": a session whose bars start at 09:46 has none, even with bars before the moment.
    st = build(tmp_path, [sess(D[0], 100, 100, 100, 100, bars=whole(100, 100, first="09:46"))])
    got = columns(calc, st, [{"type": "vwap", "at": "12:00"}, {"type": "volume_between", "from": "10:00", "to": "12:00"}])
    assert got == {iso(D[0]): [None, None]}


@calcs()
def test_d_touch_on_a_non_whole_session_with_a_rounded_daily_high(calc, tmp_path):
    # §1 + §5: the daily high 280.679993 is 280.68 after rounding, so a whole-day touch of 280.68 (no minute bars) is true.
    st = build(tmp_path, [sess(D[0], 280, 280.679993, 279, 280)])
    assert truth(calc, st, {"type": "touches", "level": 280.68, "side": "at_or_above"}) == {iso(D[0]): True}


@calcs()
def test_d_whole_day_touch_on_a_whole_session_uses_bars_and_close_not_the_daily_high(calc, tmp_path):
    # §5 on a whole minute session the touch is decided by the observations; the daily record's high (999) is not used: the bars
    # and the close reach 101 at most, so >= 102 is false.
    st = build(tmp_path, [sess(D[0], 100, 999, 100, 101, bars=whole(100, 101))])
    assert truth(calc, st, {"type": "touches", "level": 102, "side": "at_or_above"}) == {iso(D[0]): False}


@calcs()
def test_d_conditions_counted_over_the_period_only(calc, tmp_path):
    # §6 the condition counts are "over the period": 4 sessions stored, period 09-04 .. 09-05: close > 100.5 -> 101 T, 102 T.
    st = build(tmp_path, [plain(d, 100 + j) for j, d in enumerate(D[:4])])
    r = run(calc, st, plan({"type": "count"}, where=[cmp("close", ">", 100.5)], period={"start": "2024-09-04", "end": "2024-09-05"}))
    assert r["conditions"] == [{"true": 2, "false": 0, "unknown": 0, "cumulative_true": 2}]


@calcs()
def test_d_named_vol_index_without_a_record_gives_no_value(calc, tmp_path):
    # §1 the volatility index is the one the metadata names (VXN); it is not stored, VIX is. No silent fallback to VIX: no value.
    st = build(tmp_path, [plain(D[0], 100)], vol_index="VXN", extra_index={"VIX": {D[0]: {"close": 20}}})
    assert column(calc, st, {"type": "vix", "day": 0}) == {iso(D[0]): None}


@calcs()
def test_d_minutes_only_symbol_non_whole_session_uses_the_derived_record(calc, tmp_path):
    # §1 a symbol with no daily dataset "is studied from" the record read_daily derives from all its bars of the New York date
    # (store.minutes_to_daily: first open, last close, including bars outside the session). Bars 09:00 (90), 10:00 (100), 15:59
    # (101), 16:30 (105): the first kept bar is 10:00, not a whole session, so open = the record's 90 and close = the record's 105.
    st = build(tmp_path, [sess(D[0], bars=[flat("09:00", 90), flat("10:00", 100), flat("15:59", 101), flat("16:30", 105)], no_daily=True)],
               symbol="TST")
    assert columns(calc, st, ["open", "close", price("close")], symbol="TST") == {iso(D[0]): [90.0, 105.0, 105.0]}


@calcs()
def test_d_change_is_made_from_rounded_prices(calc, tmp_path):
    # §1 rounding happens "before anything is derived": 280.679993 -> 280.68, so the day's change to 283.4868 is
    # (283.4868 / 280.68 - 1) * 100 (1.0 at 6 decimals: > 1 false). From the unrounded 280.679993 it would be 1.0000025 (> 1 true).
    st = build(tmp_path, [plain(D[0], 280.679993), plain(D[1], 283.4868)])
    assert column(calc, st, "day_change_percent")[iso(D[1])] == (283.4868 / 280.68 - 1) * 100
    assert truth(calc, st, cmp("day_change_percent", ">", 1))[iso(D[1])] is False


@calcs()
def test_d_previous_low_from_the_same_source_as_the_own_low(calc, tmp_path):
    # Opening of the document ("the previous session's low taken from one feed and the session's own low from another") and §3:
    # both sessions are whole, so both lows come from their bars and close: D0 99, D1 98.8 -> low < previous low is true. The daily
    # lows (98.5, 99.5) would say false, and a mix (98.8 against 98.5) would too.
    st = build(tmp_path, [sess(D[0], 100, 101, 98.5, 100, bars=whole(100, 100, bar("10:00", 100, 100, 99, 100))),
                          sess(D[1], 100, 101, 99.5, 100, bars=whole(100, 100, bar("10:00", 100, 100, 98.8, 100)))])
    assert truth(calc, st, cmp("low", "<", "prev_low")) == {iso(D[0]): None, iso(D[1]): True}


@calcs()
def test_d_zone_time_that_is_the_close(calc, tmp_path):
    # §2 15:00 America/Chicago is 16:00 New York, the close on a regular day: price = the daily close (103.5, the last bar 103) and
    # highest from the open to it = the session's high: on the whole session REG the bars and close, max(103, 103.5) = 103.5; on D0
    # (no minute bars) the daily high 105. On an early close 16:00 is after 13:00: no value.
    st = build(tmp_path, [sess(REG, 100, 104, 100, 103.5, bars=whole(100, 103)), sess(D[0], 100, 105, 95, 101),
                          sess(EARLY, 100, 104, 100, 103.5, bars=whole(100, 103, last="12:59"))])
    chi = {"clock": "15:00", "zone": "America/Chicago"}
    got = columns(calc, st, [price(chi), {"type": "highest", "from": "open", "to": chi}])
    assert got == {iso(D[0]): [101.0, 105.0], iso(REG): [103.5, 103.5], iso(EARLY): [None, None]}


@calcs()
def test_d_vwap_ignores_premarket_bars(calc, tmp_path):
    # §1 bars outside the session are dropped before anything: vwap at 09:31 is the 09:30 bar's tp 100, not mixed with the 09:29
    # bar (tp 50, volume 1000).
    st = build(tmp_path, [sess(D[0], 100, 100, 100, 100, bars=[flat("09:29", 50), flat("09:30", 100), flat("15:59", 100)])])
    assert column(calc, st, {"type": "vwap", "at": "09:31"}) == {iso(D[0]): 100.0}


@calcs()
def test_d_nested_on_day(calc, tmp_path):
    # §3 offsets add up: on_day -1 of on_day -1 of (close > 101) looks at session i - 2. Closes 102, 100, 100: at D2 -> D0 true; at
    # D1 -> session -1: unknown.
    st = build(tmp_path, [plain(d, c) for d, c in zip(D, [102, 100, 100])])
    c = {"type": "on_day", "day": -1, "condition": {"type": "on_day", "day": -1, "condition": cmp("close", ">", 101)}}
    assert truth(calc, st, c) == {iso(D[0]): None, iso(D[1]): None, iso(D[2]): True}


@calcs()
def test_d_rolling_median_of_an_even_count(calc, tmp_path):
    # §3 rolling median over 2 sessions: closes 10, 20 -> 15.
    st = build(tmp_path, [plain(d, c) for d, c in zip(D, [10, 20])])
    assert column(calc, st, {"type": "rolling", "stat": "median", "value": "close", "sessions": 2, "ending_day": 0})[iso(D[1])] == 15.0


@calcs()
def test_d_path_with_no_session_used_keeps_the_length(calc, tmp_path):
    # §8 n 0 and "length_minutes is ... still the most common length" when a selected whole session has F_d < T_d: the only session
    # starts its bars at 09:40, so the price at 09:35 is missing and it is left out; length 5, steps [].
    st = build(tmp_path, [sess(D[0], 100, 100, 100, 100, bars=whole(100, 100, first="09:40"))])
    m = run(calc, st, plan({"type": "path", "from": "open", "to": "09:35", "step_minutes": 5}))["measure"]
    assert (m["n"], m["left_out"], m["length_minutes"], m["steps"]) == (0, 1, 5, [])


@calcs()
def test_d_time_distribution_shares_null_without_values(calc, tmp_path):
    # §8 shares are null when the denominator (n) is 0; with 5-minute buckets there are 390 / 5 = 78 of them.
    st = _highs_at(tmp_path, [None])
    m = run(calc, st, plan({"type": "time_distribution", "value": {"type": "time_of", "what": "high"}, "bucket_minutes": 5}))["measure"]
    assert (m["n"], m["no_value"], len(m["buckets"])) == (0, 1, 78)
    assert all(b["count"] == 0 and b["share"] is None for b in m["buckets"])


@calcs()
def test_d_time_distribution_of_first_time(calc, tmp_path):
    # §6 time_distribution of a first_time: first reaching 105 at 10:00 (600 -> bucket 10:00-10:15 with 15 minutes) and at the
    # close (959 -> floor(389 / 15) = 25: 15:45-16:00); a session that never reaches it has no value.
    st = build(tmp_path, [sess(D[0], 100, 110, 100, 100, bars=whole(100, 100, bar("10:00", 100, 110, 100, 100))),
                          sess(D[1], 100, 110, 100, 110, bars=whole(100, 101)), sess(D[2], 100, 101, 100, 100, bars=whole(100, 100))])
    v = {"type": "first_time", "event": {"type": "reaches", "level": 105, "side": "at_or_above"}}
    m = run(calc, st, plan({"type": "time_distribution", "value": v, "bucket_minutes": 15}))["measure"]
    assert (m["n"], m["no_value"]) == (2, 1)
    assert {b["start"]: b["count"] for b in m["buckets"] if b["count"]} == {"10:00": 1, "15:45": 1}


@calcs()
def test_d_entry_anchor_refused_by_the_calculation_itself(calc, tmp_path):
    # §2 "A study that holds one anywhere is refused before anything is calculated": the calculation itself refuses, with a reason.
    st = build(tmp_path, [sess(D[0], 100, 101, 99, 100, bars=whole(100, 100))])
    p = S.Study.model_validate(plan({"type": "frequency", "outcome": cmp("close", ">", "open")}, where=[cmp(price("entry"), ">", "open")]))
    with pytest.raises(Exception) as e:
        CALCS[calc].calculate(p, st)
    assert "entry" in str(e.value)


@calcs()
def test_d_stored_minute_bars_before_2016_are_used(calc, tmp_path):
    # §1 "a value that needs something not stored (minute bars before 2016-01-04 ...)": read as a fact about the real data, not a
    # cut-off: bars stored for 2015-12-31 make it a whole session (price at 10:01 = the 10:00 bar's 101). The other reading (no
    # minute value before 2016-01-04 whatever is stored) is listed in the report.
    d = date(2015, 12, 31)
    st = build(tmp_path, [sess(d, 100, 999, 1, 100, bars=whole(100, 100, flat("10:00", 101)))])
    r = run(calc, st, plan({"type": "rows", "columns": [{"label": "p", "value": price("10:01")}]}))
    assert r["sessions"]["with_minute_bars"] == 1 and r["measure"]["rows"][0]["values"] == [101.0]


@calcs()
def test_d_window_to_1300_on_an_early_close_ends_at_the_close(calc, tmp_path):
    # §2 13:00 is the close on an early close, so the window 12:00 -> 13:00 holds the closing price (105, above every bar): touches
    # >= 105 true. On a regular day 13:00 is not the close: the window holds bars only (max 101): false. Without minute bars,
    # highest from the open to 13:00 on the early close is the daily high (F == 570, T the close).
    st = build(tmp_path, [sess(REG, 100, 105, 100, 105, bars=whole(100, 105, flat("12:30", 101))),
                          sess(EARLY, 100, 105, 100, 105, bars=whole(100, 101, flat("12:30", 101), last="12:59")),
                          sess(EARLY2, 100, 107, 99, 101)])
    assert truth(calc, st, {"type": "touches", "level": 105, "side": "at_or_above", "from": "12:00", "to": "13:00"}) == \
        {iso(REG): False, iso(EARLY): True, iso(EARLY2): None}
    assert column(calc, st, {"type": "highest", "from": "open", "to": "13:00"})[iso(EARLY2)] == 107.0


@calcs()
def test_d_period_close_across_a_year_end(calc, tmp_path):
    # §3 at 2024-01-02: month -1 is December 2023 (last session 12-29, close 90); quarter -1 is Q4 2023 (the same 90); year -1 is
    # 2023 (90). Year 0 (2024) has not ended -> none.
    st = build(tmp_path, [plain(date(2023, 12, 28), 89), plain(date(2023, 12, 29), 90), plain(date(2024, 1, 2), 91)])
    got = columns(calc, st, [{"type": "period_close", "unit": u, "offset": o} for u, o in (("month", -1), ("quarter", -1), ("year", -1), ("year", 0))])
    assert got["2024-01-02"] == [90.0, 90.0, 90.0, None]


@calcs()
def test_d_split_statistics_baseline_per_group(calc, tmp_path):
    # §6 statistics per weekday with the group's own baseline. Value: close - open. Where close > 100.
    # Mondays 09-09 (100 -> 101: +1, sel) and 09-16 (102 -> 103: +1, sel): n 2 mean 1; baseline n 2 mean 1.
    # Tuesdays 09-10 (100 -> 99: -1, not sel) and 09-17 (99 -> 100: +1, not sel): n 0; baseline n 2, mean 0, median 0.
    st = build(tmp_path, [sess(d, o, 110, 90, c) for d, (o, c) in zip(D[4:12], _WEEK)])
    v = {"type": "math", "op": "subtract", "of": ["close", "open"]}
    r = run(calc, st, plan({"type": "statistics", "value": v}, where=[cmp("close", ">", 100)], split_by={"type": "weekday"}))
    g = {x["group"]: x["measure"] for x in r["split"]}
    assert (g["Monday"]["n"], g["Monday"]["mean"], g["Monday"]["baseline"]) == (2, 1.0, {"n": 2, "mean": 1.0, "median": 1.0})
    assert (g["Tuesday"]["n"], g["Tuesday"]["mean"], g["Tuesday"]["baseline"]) == (0, None, {"n": 2, "mean": 0.0, "median": 0.0})


@calcs()
def test_s8_result_and_measure_shapes(calc, tmp_path):
    # §8 the fields of the result and of each measure, exactly as listed.
    st = _highs_at(tmp_path, ["10:00", "close"])
    top = {"sessions", "conditions", "selected", "not_evaluable", "measure"}
    ev = {"type": "reaches", "level": 105, "side": "at_or_above"}
    shapes = {
        "frequency": ({"type": "frequency", "outcome": cmp("close", ">", "open")}, {"type", "k", "n", "percent", "hits", "misses", "unknown", "baseline"}),
        "statistics": ({"type": "statistics", "value": "close"}, {"type", "n", "mean", "median", "std", "min", "max", "percentiles", "share_positive",
                                                                  "share_negative", "share_zero", "no_value", "values", "baseline"}),
        "time_distribution": ({"type": "time_distribution", "value": {"type": "time_of", "what": "high"}}, {"type", "n", "no_value", "buckets", "values"}),
        "path": ({"type": "path", "to": "10:00"}, {"type", "n", "left_out", "length_minutes", "steps"}),
        "race": ({"type": "race", "a": ev, "b": {"type": "reaches", "level": 95, "side": "at_or_below"}},
                 {"type", "n", "a_first", "b_first", "same_minute", "neither", "not_evaluable", "dates"}),
        "rows": ({"type": "rows", "columns": [{"label": "c", "value": "close"}]}, {"type", "total", "columns", "rows"}),
        "count": ({"type": "count"}, {"type", "selected", "in_period", "not_evaluable", "evaluable", "percent"}),
    }
    for name, (m, keys) in shapes.items():
        r = run(calc, st, plan(m))
        assert set(r) == top, name
        assert set(r["measure"]) == keys, name
    steps = run(calc, st, plan({"type": "path", "to": "10:00", "step_minutes": 30}))["measure"]["steps"]
    assert steps and set(steps[0]) == {"offset_minutes", "label", "n", "mean", "median", "p10", "p25", "p75", "p90"}
    r = run(calc, st, plan({"type": "count"}, split_by={"type": "weekday"}))
    assert set(r) == top | {"split"} and set(r["split"][0]) == {"group", "selected", "dates", "measure"}
    r = run(calc, st, plan({"type": "count"}, split_by={"type": "buckets", "value": "close", "edges": [100]}))
    assert set(r) == top | {"split", "split_no_value"}
    r = run(calc, st, plan({"type": "count"}, groups=[{"label": "a", "where": [{"type": "weekday", "days": ["tue"]}]},
                                                    {"label": "b", "where": [{"type": "weekday", "days": ["wed"]}]}]))
    assert set(r) == top | {"groups"} and set(r["groups"][0]) == {"label", "sessions", "conditions", "selected", "not_evaluable", "measure"}


def _inject_bars(st, rows: list[dict]):
    """Add bars with null prices straight into the stored 1-minute file (the store's own writer drops them on the way in)."""
    import polars as pl
    from tests.v11_edges_helpers import _ts
    (key,) = [k for k in st.datasets("SPY") if k.res == "1m"]
    f = st.dataset_dir(key) / "data" / "2024.parquet"
    old = pl.read_parquet(f)
    new = pl.DataFrame([{**r, "ts": _ts(r["date"], r["hhmm"])} for r in rows]).drop("date", "hhmm")
    pl.concat([old, new.select([pl.col(c).cast(old.schema[c]) for c in old.columns])]).sort("ts").write_parquet(f)


@calcs()
def test_s1_bar_with_a_null_price_is_dropped_before_anything_else(calc, tmp_path):
    # §1 "A bar with a null open, high, low or close is dropped before anything else". D0: bars 09:46, 11:00, 15:59 and a 09:30 bar
    # with a null high: dropped first, so the first bar is 09:46 (586 > 585): not a whole session, the price at 12:00 has no
    # value and the open is the daily 100. D1: a whole session plus a 10:00 bar with a null close and a high of 500: dropped, so the
    # high is max(bars 100, 101; close 101) = 101, and the price at 12:00 is the 09:30 bar's 100 (not the dropped bar's).
    st = build(tmp_path, [sess(D[0], 100, 102, 99, 102, bars=[flat("09:46", 99.5), flat("11:00", 101), flat("15:59", 102)]),
                          sess(D[1], 100, 500, 100, 101, bars=whole(100, 101))])
    _inject_bars(st, [{"date": D[0], "hhmm": "09:30", "open": 50.0, "high": None, "low": 50.0, "close": 50.0, "volume": 1.0},
                      {"date": D[1], "hhmm": "10:00", "open": 100.0, "high": 500.0, "low": 100.0, "close": None, "volume": 1.0}])
    r = run(calc, st, plan({"type": "rows", "columns": [{"label": "p", "value": price("12:00")}, {"label": "o", "value": "open"},
                                                        {"label": "h", "value": "high"}]}))
    assert r["sessions"]["with_minute_bars"] == 1
    assert {x["date"]: x["values"] for x in r["measure"]["rows"]} == {iso(D[0]): [None, 100.0, 102.0], iso(D[1]): [100.0, 100.0, 101.0]}
