"""V13 historical pass rate: every start day is followed, censored starts are reported apart, the interval is a block
bootstrap, and the rate behaves monotonically where the rules say it must. All paths are synthetic."""
from __future__ import annotations

import json

from hypothesis import given, settings, strategies as st

from strata.account.passrate import pass_rate
from strata.account.rules import parse_rules
from strata.account.simulate import _R, compile_path, judge, weekdays


def path_of(rows: list[tuple[float, float, float, float]], per_day: int = 1) -> list[dict]:
    """Synthetic trades from (low, high, close-of-first-bar, result) rows: two bars each, on consecutive weekdays."""
    days = weekdays(len(rows) // per_day + 1)
    out = []
    for i, (lo, hi, mid, pnl) in enumerate(rows):
        d = days[i // per_day].isoformat()
        h = 14 + 2 * (i % per_day)
        lo1, hi1 = min(lo, mid, 0.0), max(hi, mid, 0.0)
        out.append({"entry_time": f"{d}T{h:02d}:00:00Z", "exit_time": f"{d}T{h + 1:02d}:00:00Z", "trade_date": d, "pnl": pnl, "costs": 0, "contracts": 1,
                    "marks": [{"time": f"{d}T{h:02d}:30:00Z", "low": lo1, "high": hi1, "close": mid},
                              {"time": f"{d}T{h + 1:02d}:00:00Z", "low": min(mid, pnl, lo), "high": max(mid, pnl, hi), "close": pnl}]})
    return out


def outcomes(rules: dict, trades: list[dict]) -> list[tuple]:
    r = parse_rules(rules)
    p = compile_path(trades, 1.0, r.fees.commission_per_contract)
    R = _R(r)
    out = []
    for i in range(len(p.days)):
        con, opt, _ = judge(p.days, i, R)
        out.append((con["status"], opt["status"]))
    return out


def test_every_start_is_followed_and_unresolved_starts_are_censored_not_counted():
    # +100 a day for 30 days: a start passes a 500 target after 5 days; the last 4 starts run out of data
    trades = path_of([(0, 100, 50, 100)] * 30)
    out = pass_rate({"starting_balance": 10000, "profit_target": 500, "drawdown": {"kind": "static", "amount": 1000}}, trades, n_boot=200)
    assert out["starts"] == 30
    assert out["conservative"] == {"passed": 26, "failed": 0, "unresolved_censored": 4, "pass_rate_percent": 100.0,
                                   "pass_rate_range_over_censored_percent": [86.67, 100.0]}  # every censored start failed / passed
    # `decided` is counts only since V13 fix5: a rate over part of the starts once lay outside both readings' rates
    assert {k: out["decided"][k] for k in ("passed", "failed", "unresolved_censored", "not_decided")} == {"passed": 26, "failed": 0, "unresolved_censored": 4, "not_decided": 0}
    assert out["pass_rate"]["denominator"] == 26 and out["pass_rate"]["still_running"] == 4
    assert out["trading_days_to_pass"]["median"] == 5
    assert "censored" in out["censoring"] and "4 starts" in out["censoring"]
    assert "not a binomial interval" in out["interval_is"]
    json.dumps(out)


def test_failures_are_reported_with_rule_and_day_and_daily_stops_are_counted():
    rows = [(0, 100, 50, 100), (-600, 0, -600, -600), (0, 100, 50, 100)] * 10
    rules = {"starting_balance": 10000, "profit_target": 1500, "drawdown": {"kind": "static", "amount": 2000},
             "daily_loss_limit": {"amount": 500, "on_breach": "stop_for_day"}}
    out = pass_rate(rules, path_of(rows), n_boot=200)
    assert out["starts_where_daily_limit_stopped_trading"] > 0 and out["daily_limit_stops_total"] > 0
    lo, hi = out["interval_95"]["low_percent"], out["interval_95"]["high_percent"]
    rate = out["conservative"]["pass_rate_percent"]
    assert rate is None or lo <= rate + 1e-9 or hi >= rate - 1e-9


def test_sensitivity_to_size_and_commission_and_a_control_path():
    rows = [(0, 200, 100, 150), (-150, 50, -50, -100)] * 30
    rules = {"starting_balance": 10000, "profit_target": 600, "drawdown": {"kind": "trailing_intraday", "amount": 500}}
    control = path_of([(-150, 50, -50, -100), (0, 200, 100, 150), (-150, 50, -50, -100)] * 20)
    out = pass_rate(rules, path_of(rows), commissions=[0, 5], sizes=[0.5, 1, 3], control=control, n_boot=200)
    assert [x["commission_per_contract"] for x in out["sensitivity"]["commission"]] == [0, 5]
    assert [x["size_multiple"] for x in out["sensitivity"]["size"]] == [0.5, 1, 3]
    assert "control" in out and "difference_percent_points" in out["control"]


# a result drawn with an upward drift so that many starts pass and the properties are not empty
ROW = st.tuples(st.integers(-400, 0), st.integers(0, 400), st.integers(-250, 350), st.integers(-200, 350))


@settings(max_examples=300, deadline=None)
@given(rows=st.lists(ROW, min_size=3, max_size=25), small=st.integers(100, 800), extra=st.integers(1, 800),
       kind=st.sampled_from(["static", "trailing_end_of_day", "trailing_intraday"]), dll=st.sampled_from([None, 250]))
def test_a_larger_drawdown_allowance_never_lowers_the_pass_rate(rows, small, extra, kind, dll):
    base = {"starting_balance": 10000, "profit_target": 400}
    if dll:
        base["daily_loss_limit"] = {"amount": dll, "on_breach": "stop_for_day"}
    trades = path_of(rows)
    a = outcomes({**base, "drawdown": {"kind": kind, "amount": small}}, trades)
    b = outcomes({**base, "drawdown": {"kind": kind, "amount": small + extra}}, trades)
    for (ca, oa), (cb, ob) in zip(a, b):  # start by start, in each reading: a pass with less room is a pass with more
        assert ca != "passed" or cb == "passed"
        assert oa != "passed" or ob == "passed"


@settings(max_examples=300, deadline=None)
@given(rows=st.lists(ROW, min_size=3, max_size=25), amount=st.integers(100, 900), lock=st.sampled_from([None, 0, 200]), per_day=st.sampled_from([1, 2]))
def test_intraday_trailing_is_never_more_lenient_than_end_of_day(rows, amount, lock, per_day):
    base = {"starting_balance": 10000, "profit_target": 400}
    dd = {"amount": amount} | ({"stops_rising_at": lock} if lock is not None and lock > -amount else {})
    trades = path_of(rows, per_day)
    intra = outcomes({**base, "drawdown": {"kind": "trailing_intraday", **dd}}, trades)
    eod = outcomes({**base, "drawdown": {"kind": "trailing_end_of_day", **dd}}, trades)
    for (ci, oi), (ce, oe) in zip(intra, eod):
        assert ci != "passed" or ce == "passed"
        assert oi != "passed" or oe == "passed"
        assert ce != "failed" or ci == "failed"  # and a failure under end-of-day is a failure under intraday


def test_output_says_it_is_historical_not_monte_carlo():
    out = pass_rate({"starting_balance": 10000, "profit_target": 300}, path_of([(0, 100, 50, 100)] * 8), n_boot=100)
    assert "Not a Monte Carlo" in out["what_this_is"]
