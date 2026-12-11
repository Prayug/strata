"""V13 R2 (proposal rank 1): break-even costs on every backtest, zero-cost plans included (strata.plan.breakeven and the
`break_even` finding of insight.backtest).

HAND-BUILT SYNTHETIC RECORDS (not market data): one-leg option trades with recorded trade prints, a fixed number of contracts,
closed by time, so other costs cannot change the trades. The exact break-even points are worked out by hand in each test."""
from __future__ import annotations

import pytest

from strata.plan import compare as C
from strata.plan import insight
from strata.plan.breakeven import break_even


def _leg(side: str, p_in: float, p_out: float, contracts: int = 1) -> dict:
    return {"id": "leg", "kind": "option", "right": "C", "side": side, "contracts": contracts, "multiplier": 100.0, "price_source": "trade_print",
            "entry_print": p_in, "exit_print": p_out, "exit_reason": "time_exit", "exit_price": None, "exit_basis": None}


def _trade(n: int, legs: list[dict]) -> dict:
    t = {"id": n, "strategy": "only", "entry_date": f"2024-01-{10 + n:02d}", "entry_ts": 1705674900 + n * 86400, "exit_ts": 1705696200 + n * 86400,
         "commissions": 0.0, "slippage": 0.0, "max_risk": 100.0, "entry_cash": -100.0, "units": 1, "flags": [], "legs": legs}
    t["pnl"] = C.recost_trade(t, 0.0, 0.0, 0.0)["pnl"]
    return t


def _record(trades: list[dict], commission=0.0, slip_pct=0.0, slip_usd=0.0, **plan) -> dict:
    p = {"kind": "backtest", "symbol": "SPY", "size": {"type": "contracts", "value": 1}, "exits": {"time": {"clock": "15:30"}}, "account": {"capital": 100000.0},
         "costs": {"commission_per_contract": commission, "slippage_percent": slip_pct, "slippage_dollars": slip_usd}}
    p.update(plan)
    return {"result_id": "synthetic", "kind": "backtest", "status": "confirmed", "symbol": "SPY", "question": "synthetic", "headline": "", "plan": p,
            "figures": {"net_pnl": sum(t["pnl"] for t in trades)}, "_trades": trades,
            "_raw": {"config": {"capital": {"initial_capital": 100000.0}, "execution": {"slippage_percent_first": True}}}}


# 10 trades, each buying 2 contracts at 1.00 and selling at 1.20: $40 a trade, $400 before costs; 40 contract-sides in all
WINNER = [_trade(i, [_leg("buy", 1.00, 1.20, contracts=2)]) for i in range(10)]


def test_recosting_at_the_break_even_commission_leaves_less_than_a_dollar():
    b = break_even(_record(WINNER))
    assert b["recostable"] and b["before_costs"] == 400.0
    x = b["commission"]["value"]
    assert x == pytest.approx(10.0, abs=0.05)  # $400 / 40 contract-sides
    assert abs(sum(r["pnl"] for r in C.recost(_record(WINNER), x, 0.0, 0.0))) < 1.0
    assert abs(b["commission"]["net_there"]) < 1.0


def test_recosting_at_the_break_even_slippage_leaves_less_than_a_dollar():
    b = break_even(_record(WINNER))
    s = b["slippage_percent"]["value"]
    # in at 1 + s, out at 1.2 (1 - s): zero when s = 0.2 / 2.2, 9.09%
    assert s == pytest.approx(100 * 0.2 / 2.2, abs=0.01)
    assert abs(sum(r["pnl"] for r in C.recost(_record(WINNER), 0.0, s, 0.0))) < 1.0


def test_a_zero_cost_plan_gets_the_finding_and_is_told_it_assumed_no_costs():
    f = insight.break_even_finding(_record(WINNER))
    assert f["id"] == "break_even" and f["tone"] == "caution"
    assert f["text"].startswith("This run assumed no costs at all.")
    assert "about $10.00 a contract each time one is bought or sold" in f["text"]
    assert "about 9.1% of every price paid or received" in f["text"]
    # the guide's 0.70 / 3%: in at 1.03, out at 1.164, less 4 x 0.70 a trade: (13.4 x 2 - 2.8) x 10 = 240
    assert f["numbers"]["net_at_guide_costs"] == pytest.approx(240.0)
    assert "the same trades would have made $240.00" in f["text"]
    assert any(x["id"] == "break_even" for x in insight.backtest(_record(WINNER))["findings"])


def test_the_held_cost_is_the_plans_own():
    b = break_even(_record(WINNER, commission=1.0))
    # per contract 100 x (1.2 (1 - s) - (1 + s)) - 2 x $1 = 0: s = 18 / 220; net moves $44 per point, so $1 is 0.023 of a point
    assert b["slippage_percent"]["value"] == pytest.approx(100 * 18 / 220, abs=0.03)
    assert b["guide"] is None or b["plan"]["slippage_percent"] < 3.0


def test_a_loss_before_costs_gets_no_number():
    loser = [_trade(i, [_leg("buy", 1.00, 0.90)]) for i in range(5)]
    b = break_even(_record(loser))
    assert b["loses_before_costs"] and b["commission"]["value"] is None and b["slippage_percent"]["value"] is None
    f = insight.break_even_finding(_record(loser))
    assert "it loses before any cost" in f["text"] and "$-" not in f["text"]


def test_a_plan_with_a_stop_gets_the_reason_and_no_number():
    rec = _record(WINNER, exits={"time": {"clock": "15:30"}, "stop_loss": {"percent": 50}})
    b = break_even(rec)
    assert b == {"recostable": False, "why": C.recostable(rec)[1]}
    f = insight.break_even_finding(rec)
    # the reason names what the plan has (users r1 A18) and, for a record made before engine 7.2.3, why its stop depends on costs
    assert "at a stop" in f["text"] and "engine 7.2.3" in f["text"] and f["numbers"] == {}


def test_a_plan_with_a_stop_checked_on_recorded_prices_is_recostable():
    # engine 7.2.3: every trade's targets and stops were checked on recorded prices, so other costs cannot move them (w5-ENG-exits patch 1)
    trades = [{**t, "trigger_basis": "recorded"} for t in WINNER]
    rec = _record(trades, exits={"time": {"clock": "15:30"}, "stop_loss": {"percent": 50}})
    ok, why = C.recostable(rec)
    assert ok and "a target or stop checked on the recorded prices" in why
    assert not C.recostable(_record(trades[:-1] + [WINNER[-1]], exits={"time": {"clock": "15:30"}, "stop_loss": {"percent": 50}}))[0]


def test_a_commission_past_fifty_dollars_is_said_as_more_than_fifty():
    big = [_trade(i, [_leg("buy", 5.00, 7.00)]) for i in range(3)]  # $200 a trade on one contract, 2 sides: $100 a side
    b = break_even(_record(big))
    assert b["commission"]["above_max"] and b["commission"]["value"] is None
    assert "more than $50 a contract" in insight.break_even_finding(_record(big))["text"]


def test_a_withheld_result_has_no_break_even():
    rec = _record(WINNER)
    rec["status"] = "withheld"
    assert break_even(rec) is None and insight.break_even_finding(rec) is None
