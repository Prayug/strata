"""V13 account simulator: the rules are validated, and one account is followed in the stated event order.

Every path here is hand-built and synthetic: the numbers are chosen so that each rule's moment can be worked out by hand."""
from __future__ import annotations

import json

import pytest

from strata.account.rules import RulesError, parse_rules, reading
from strata.account.simulate import compile_path, simulate


def T(day: str, pnl: float, marks: list | None = None, mae=None, mfe=None, hour: int = 15, contracts: float = 1, minute: int = 0) -> dict:
    """A synthetic trade on `day`, entered at hour:minute UTC and closed an hour later; marks are (low, high, close) per bar."""
    t = {"entry_time": f"{day}T{hour:02d}:{minute:02d}:00Z", "exit_time": f"{day}T{hour + 1:02d}:{minute:02d}:00Z", "trade_date": day, "pnl": pnl, "costs": 0.0,
         "contracts": contracts, "mae": mae, "mfe": mfe}
    if marks is not None:
        t["marks"] = [{"time": f"{day}T{hour:02d}:{minute + 1 + i:02d}:00Z", "low": lo, "high": hi, "close": c} for i, (lo, hi, c) in enumerate(marks)]
    return t


def R(**kw) -> dict:
    return {"starting_balance": 10000, **kw}


# ----------------------------------------------------------------------------- rules
def test_rules_refuse_unknown_fields_and_impossible_combinations():
    with pytest.raises(RulesError) as e:
        parse_rules(R(profit_targett=500))
    assert "profit_targett" in str(e.value)
    with pytest.raises(RulesError):
        parse_rules(R(consistency={"max_day_percent": 50}))  # a consistency rule is a condition of passing
    with pytest.raises(RulesError):
        parse_rules(R(drawdown={"kind": "static", "amount": 500, "stops_rising_at": 0}))
    with pytest.raises(RulesError):
        parse_rules(R(profit_target=500, payout={"profit_split_percent": 80}))
    with pytest.raises(RulesError):
        parse_rules(R(daily_loss_limit={"amount": 300}))  # what a breach does has no default


def test_rules_reading_says_every_rule_and_that_they_are_unchecked():
    r = parse_rules(R(profit_target=600, drawdown={"kind": "trailing_end_of_day", "amount": 1000, "stops_rising_at": 100},
                      daily_loss_limit={"amount": 400, "on_breach": "stop_for_day"}, min_trading_days=3))
    text = reading(r)
    assert "$10,100" in text and "closing balance" in text and "$400" in text and "at least 3 days" in text
    assert "not marked as checked" in text


# ----------------------------------------------------------------------------- the event order
TOUCH_THEN_RECOVER = [T("2025-03-03", 500, marks=[(0, 800, 800), (-250, 300, 300), (300, 500, 500)])]


def test_intraday_trailing_fails_on_a_touch_even_though_the_trade_recovered():
    # +800 unrealised raises the intraday threshold to 9,800; the next bar's low of -250 is equity 9,750: the account ends there
    out = simulate(R(drawdown={"kind": "trailing_intraday", "amount": 1000}), TOUCH_THEN_RECOVER)
    assert out["decided"] and out["status"] == "failed" and out["rule"] == "drawdown"
    assert out["threshold"] == 9800 and out["day"] == "2025-03-03"


def test_end_of_day_trailing_survives_the_same_path_and_moves_only_on_the_closing_balance():
    out = simulate(R(drawdown={"kind": "trailing_end_of_day", "amount": 1000}), TOUCH_THEN_RECOVER)
    assert out["decided"] and out["status"] == "unresolved"
    assert out["daily"][0]["threshold"] == 9000  # during the day it did not move with the +800
    assert out["threshold"] == 9500               # after the day: closing balance 10,500 minus 1,000


def test_end_of_day_threshold_ignores_an_unrealised_high_that_was_given_back():
    path = [T("2025-03-03", 100, marks=[(0, 900, 900), (100, 900, 100)]), T("2025-03-04", 0, marks=[(-850, 0, 0)])]
    eod = simulate(R(drawdown={"kind": "trailing_end_of_day", "amount": 1000}), path)
    assert eod["status"] == "unresolved" and eod["threshold"] == 9100
    intra = simulate(R(drawdown={"kind": "trailing_intraday", "amount": 1000}), path)
    assert intra["status"] == "failed" and intra["day"] == "2025-03-04" and intra["threshold"] == 9900


def test_trailing_threshold_stops_rising_at_the_given_level():
    path = [T("2025-03-03", 2000, marks=[(100, 2000, 2000)]), T("2025-03-04", -1000, marks=[(-1000, 0, -1000)])]
    out = simulate(R(drawdown={"kind": "trailing_intraday", "amount": 1000, "stops_rising_at": 0}), path)
    assert out["status"] == "unresolved" and out["threshold"] == 10000  # locked at the starting balance, not 11,000


def test_daily_loss_limit_counts_unrealised_and_stops_the_day():
    day = "2025-03-03"
    path = [T(day, -300, marks=[(-300, 0, -300)], hour=14), T(day, 100, marks=[(-250, 100, 100)], hour=16), T(day, 400, marks=[(0, 400, 400)], hour=18),
            T("2025-03-04", 50, marks=[(0, 50, 50)])]
    out = simulate(R(daily_loss_limit={"amount": 500, "on_breach": "stop_for_day"}), path)
    # closed -300 plus unrealised -250 is -550: the second trade is closed by the limit and the third is not taken
    assert out["decided"] and out["status"] == "unresolved"
    assert out["daily_limit_stops"] == 1 and out["trades_not_taken_after_a_stop"] == 1 and out["trades_taken"] == 3
    assert out["daily"][1]["trades_taken"] == 1
    failing = simulate(R(daily_loss_limit={"amount": 500, "on_breach": "fail"}), path)
    assert failing["status"] == "failed" and failing["rule"] == "daily_loss_limit" and failing["day"] == day


def test_unknown_order_inside_a_bar_gives_two_readings_and_is_not_decided():
    # one bar with low -900 and high +600: high first raises the threshold to 9,600 and the low breaks it; low first does not
    path = [T("2025-03-03", 0, marks=[(-900, 600, 0)])]
    out = simulate(R(drawdown={"kind": "trailing_intraday", "amount": 1000}), path)
    assert not out["decided"] and out["status"] == "not_decided"
    assert out["conservative"]["status"] == "failed" and out["optimistic"]["status"] == "unresolved"
    # under a static drawdown the order does not matter: decided
    static = simulate(R(drawdown={"kind": "static", "amount": 1000}), path)
    assert static["decided"] and static["status"] == "unresolved"


def test_mae_mfe_trades_are_bounded_at_trade_level():
    path = [T("2025-03-03", 0, mae=-900, mfe=600)]
    out = simulate(R(drawdown={"kind": "trailing_intraday", "amount": 1000}), path)
    assert out["level_of_detail"] == "mae_mfe" and not out["decided"]


def test_exit_only_trades_cannot_decide_path_rules_but_a_closed_balance_failure_is_certain():
    survive = simulate(R(drawdown={"kind": "static", "amount": 1000}), [T("2025-03-03", -500)])
    assert not survive["decided"] and survive["conservative"] is None
    assert "no marks and no mae/mfe" in survive["why_not_decided"][0]
    dead = simulate(R(drawdown={"kind": "static", "amount": 1000}), [T("2025-03-03", -1200)])
    assert dead["decided"] and dead["status"] == "failed"
    # with no rule that looks inside a trade, exit-only trades decide everything
    plain = simulate(R(profit_target=400), [T("2025-03-03", 500)])
    assert plain["decided"] and plain["status"] == "passed"


def test_exit_only_failure_is_not_certain_when_a_daily_stop_could_have_intervened():
    path = [T("2025-03-03", -600), T("2025-03-03", -600, hour=17)]
    out = simulate(R(drawdown={"kind": "static", "amount": 1000}, daily_loss_limit={"amount": 400, "on_breach": "stop_for_day"}), path)
    assert not out["decided"]


def test_target_counts_only_once_minimum_days_hold():
    path = [T("2025-03-03", 1000, marks=[(0, 1000, 1000)])] + [T(d, 10, marks=[(0, 10, 10)]) for d in ("2025-03-04", "2025-03-05")]
    out = simulate(R(profit_target=1000, min_trading_days=3), path)
    assert out["status"] == "passed" and out["day"] == "2025-03-05" and out["trading_days"] == 3
    assert out["target_reached_but_not_counted"] == 2


def test_target_waits_for_the_consistency_rule():
    days = ["2025-03-03", "2025-03-04", "2025-03-05", "2025-03-06", "2025-03-07", "2025-03-10"]
    path = [T(days[0], 1000, marks=[(0, 1000, 1000)])] + [T(d, 250, marks=[(0, 250, 250)]) for d in days[1:]]
    out = simulate(R(profit_target=1000, consistency={"max_day_percent": 50}), path)
    # the best day (1,000) is at most 50% of the total only once the total is 2,000: after four more days of +250
    assert out["status"] == "passed" and out["day"] == "2025-03-07" and out["balance"] == 12000


def test_position_limit_rejects_or_fails():
    path = [T("2025-03-03", 100, marks=[(0, 100, 100)], contracts=3), T("2025-03-04", 100, marks=[(0, 100, 100)])]
    out = simulate(R(position_limit={"contracts": 2}), path)
    assert out["trades_over_position_limit"] == 1 and out["trades_taken"] == 1
    out = simulate(R(position_limit={"contracts": 2, "over_limit": "fail"}), path)
    assert out["status"] == "failed" and out["rule"] == "position_limit"


def test_commission_is_taken_from_result_and_unrealised():
    p = compile_path([T("2025-03-03", 100, marks=[(-50, 120, 100)], contracts=2)], commission_per_contract=1.5)
    t = p.days[0][2][0]
    assert t.pnl == 97 and t.bars[0] == (-53, 117, 97)


def test_payout_withdraws_above_the_buffer_and_keeps_the_split():
    path = [T("2025-03-03", 800, marks=[(0, 800, 800)]), T("2025-03-04", 300, marks=[(0, 300, 300)])]
    out = simulate(R(payout={"profit_split_percent": 80, "threshold": 500, "buffer": 100}), path)
    assert out["payouts"][0] == {"day": "2025-03-03", "withdrawn": 700.0, "to_trader": 560.0}
    assert len(out["payouts"]) == 1  # 300 on the next day is under the threshold


def test_fees_are_reported_outside_the_balance():
    out = simulate(R(profit_target=50, fees={"evaluation": {"amount": 100, "billing": "monthly"}, "activation": 40, "reset": 70}),
                   [T("2025-03-03", 10), T("2025-04-15", 60)])
    assert out["status"] == "passed" and out["balance"] == 10070
    assert out["fees"] == {"evaluation": 200.0, "activation": 40.0, "total_paid": 240.0}


def test_output_is_plain_json():
    out = simulate(R(drawdown={"kind": "trailing_intraday", "amount": 1000}), TOUCH_THEN_RECOVER)
    json.dumps(out)
