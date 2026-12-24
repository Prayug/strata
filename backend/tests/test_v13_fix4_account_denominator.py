"""V13 fix5 (second pass), the pass rate's denominator. The V13 users r1 verifier found the rate first quoted to a user, 21.62%, ABOVE
Strata's own bounds (the stricter reading 20.28%, the kinder 20.42%): it was the rate over the "decided" starts only (both readings
agreeing in everything), which dropped 49 starts that nearly all failed under both readings. The denominator is now defined once
(`pass_rate`): every start less only those still running when the data ended, which are named and counted; the headline is the
stricter reading's rate and its bounds are the two readings' rates. `decided` carries counts only. All paths here are synthetic."""
from __future__ import annotations

import json

from hypothesis import given, settings, strategies as st

from strata.account.passrate import pass_rate
from strata.account.simulate import weekdays

RULES = {"starting_balance": 10000, "profit_target": 300, "drawdown": {"kind": "trailing_intraday", "amount": 500}}
# one trade a day, one bar each: (low, high, close) of the position in dollars. Inside the bar the order of the low and the high is unknown.
KIND = {"T": (-300, 300, 0),     # high first (stricter): peak +300 then -300 is 600 below the peak, over the 500 allowed: fails; low first (kinder): survives
        "L": (-600, 0, -600),    # fails under both readings, whatever came before
        "W": (0, 100, 100)}      # a clean +100


def path(seq: str) -> list[dict]:
    days = [d.isoformat() for d in weekdays(len(seq))]
    return [{"entry_time": f"{d}T15:00:00Z", "exit_time": f"{d}T16:00:00Z", "trade_date": d, "pnl": KIND[k][2], "costs": 0, "contracts": 1,
             "marks": [{"time": f"{d}T16:00:00Z", "low": KIND[k][0], "high": KIND[k][1], "close": KIND[k][2]}]} for d, k in zip(days, seq)]


def test_the_headline_divides_by_every_start_less_the_named_still_running_ones_and_lies_inside_its_bounds():
    # Worked by hand, nine starts on "TLTWWWWWW" (target +300, trailing intraday $500):
    #  start 1 (T): stricter fails day 1; kinder survives T and fails on L, day 2 -> failed under both, on different days: NOT decided
    #  start 2 (L): fails under both on day 2 -> decided failure
    #  start 3 (T): stricter fails day 3; kinder survives and passes after W W W -> not decided, different endings
    #  starts 4-7 (W W W): pass under both -> decided passes;  starts 8-9: still running when the data ends
    # stricter 4 passed / 3 failed / 2 running = 4/7 = 57.14%; kinder 5 / 2 / 2 = 71.43%.
    # The old headline over the decided starts only: 4 passed / 1 failed = 80%, ABOVE both readings.
    out = pass_rate(RULES, path("TLTWWWWWW"), n_boot=200, per_start=True)
    h = out["pass_rate"]
    assert (h["reading"], h["starts"], h["passed"], h["failed"], h["still_running"], h["denominator"]) == ("conservative", 9, 4, 3, 2, 7)
    assert h["pass_rate_percent"] == 57.14 and h["bounds_percent"] == [57.14, 71.43]
    assert h["bounds_percent"][0] <= h["pass_rate_percent"] <= h["bounds_percent"][1]
    assert h["still_running_starts"] == ["2001-01-10", "2001-01-11"] and h["still_running_starts_all_listed"]
    assert h["if_still_running_all_failed_or_all_passed_percent"] == [44.44, 66.67]  # 4/9 and 6/9: every start in the denominator
    assert out["conservative"]["pass_rate_percent"] == 57.14 and out["optimistic"]["pass_rate_percent"] == 71.43
    # `decided` is counts only: no rate over a part of the starts exists anywhere in the output
    d = out["decided"]
    assert (d["passed"], d["failed"], d["unresolved_censored"], d["not_decided"], d["not_decided_with_the_same_ending_under_both"]) == (4, 1, 2, 2, 1)
    assert "pass_rate_percent" not in d and "pass_rate_range_over_censored_percent" not in d
    assert "80%" not in out["answer"] and "80.0" not in json.dumps(out)
    # V14 (A17): the sentences give a share once, with one decimal, as the page does (4/7 = 57.14%, 5/7 = 71.43%)
    assert "4 of the 7 starts that ended within the data passed, 57.1%" in out["answer"]
    assert "between 57.1% and 71.4%" in out["answer"] and "2001-01-10, 2001-01-11" in out["answer"]


def test_with_no_start_still_running_the_denominator_is_every_start():
    out = pass_rate(RULES, path("LWWW"), n_boot=200)  # start 1 fails; 2 passes on day 4; 3 and 4 run out of data
    h = out["pass_rate"]
    assert h["denominator"] + h["still_running"] == h["starts"] == 4
    out = pass_rate(RULES, path("WWWL"), n_boot=200)  # 1 passes, 2/3/4 fail on L: none still running
    h = out["pass_rate"]
    assert (h["still_running"], h["denominator"], h["pass_rate_percent"]) == (0, 4, 25.0) and "none was still running" in h["denominator_is"]


@settings(max_examples=60, deadline=None)
@given(st.text(alphabet="TLW", min_size=3, max_size=40))
def test_the_headline_is_always_inside_its_bounds_and_leaves_out_only_the_still_running_starts(seq):
    out = pass_rate(RULES, path(seq), n_boot=100)
    h = out["pass_rate"]
    assert h["passed"] + h["failed"] + h["still_running"] == h["starts"] == len(seq) == h["denominator"] + h["still_running"]
    if h["pass_rate_percent"] is not None and h["bounds_percent"]:
        assert h["bounds_percent"][0] <= h["pass_rate_percent"] <= h["bounds_percent"][1]
    assert "pass_rate_percent" not in out["decided"]
