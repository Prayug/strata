"""V14, options backtests: what a result says about itself. Costs that add up, positions without an exit price, how each exit was made and which
rule made it, why an entry was not taken, dividends that are not known.

All data here is made up. Every expected number is worked out by hand in the test, never by the function under test.
"""
from __future__ import annotations

from datetime import date

import polars as pl
import pytest

from strata.core import calendar as cal
from strata.plan import backtest as B, insight as I
from tests import fix_a_fixture as fx, test_v11_backtest as T

D, NEXT, FRIDAY, MONDAY = date(2024, 11, 26), date(2024, 11, 27), date(2024, 11, 29), date(2024, 12, 2)  # the 28th is Thanksgiving; 13:00 is the close on the 29th


def every(d: date, k: float, right: str, exp: date, price: float, first: str, last: str, step: int = 5) -> list[tuple]:
    """The same price in a one-minute bar every `step` minutes, from the bar that ends at `first` to the one that ends at `last`."""
    return [(d, fx.hm(m), k, right, exp, price) for m in range(fx.mk(first), fx.mk(last) + 1, step)]


def one_day(d: date = D) -> dict:
    return {"start": d.isoformat(), "end": d.isoformat()}


def call(strike: dict | float = 100.0, days: int = 0, side: str = "buy") -> dict:
    strike = strike if isinstance(strike, dict) else {"type": "fixed", "strike": strike}
    return {"id": "c", "side": side, "right": "call", "strike": strike, "expiration": {"days": days}}


def said(r: dict, id_: str) -> str:
    """The text of one finding of a backtest ("" when it is not there)."""
    return " ".join(f["text"] for f in I.backtest(r)["findings"] if f["id"] == id_)


# ============================================================================ A13: what other costs change
SAME = "costs change only what each fill paid"
COSTS = {"commission_per_contract": 1.0, "slippage_percent": 10}
STOP = {"time": "15:00", "stop_loss": {"percent": 90}}


def risen(root, size: dict, costs: dict = COSTS, exits: dict = STOP, **kw) -> dict:
    """A 100 call at 1.00 from 09:35 to 14:55, then at 1.50 until 15:55, bought at 10:00 and sold at 15:00. SPY stands at 100.00."""
    st = fx.build(root, [D], lambda d, i: 100.0, every(D, 100.0, "C", D, 1.00, "09:35", "14:55") + every(D, 100.0, "C", D, 1.50, "15:00", "15:55"))
    return fx.run(st, fx.plan(period=one_day(), legs=[call()], entry={"at": ["10:00"]}, exits=exits, size=size, costs=costs, **kw), real_audit=True)


def test_a_plan_sized_by_a_budget_is_not_said_to_be_the_same_at_other_costs(tmp_path):
    """$1,000 of premium. At 10% slippage a call costs 1.10 and a $1 commission: $111 a unit, so 9 units. At no costs $100 a unit, so 10 units. The 9
    made 9 x $50 = $450 before costs; a run without costs makes 10 x $50 = $500. "Costs change only what each fill paid" is false here."""
    size = {"type": "premium_dollars", "value": 1000}
    r, free = risen(tmp_path / "a", size), risen(tmp_path / "b", size, {"commission_per_contract": 0, "slippage_percent": 0})
    assert [r["_trades"][0]["units"], free["_trades"][0]["units"]] == [9, 10]
    assert round(I.before_costs(r["_trades"][0]), 2) == 450.0 and round(free["_trades"][0]["pnl"], 2) == 500.0
    rule = said(r, "trigger_basis")
    assert rule and SAME not in rule and "has the same exits" not in rule
    assert "from a budget" in rule and "at other costs" in rule
    assert "from a budget" in said(r, "costs")  # said beside the $450 itself, also for a plan without a stop


@pytest.mark.parametrize("size", [{"type": "risk_dollars", "value": 1000}, {"type": "risk_percent", "value": 1}, {"type": "premium_percent", "value": 1}])
def test_every_size_worked_out_from_a_budget_says_so(tmp_path, size):
    r = risen(tmp_path, size)
    assert r["_trades"] and SAME not in said(r, "trigger_basis") and "from a budget" in said(r, "trigger_basis") and "from a budget" in said(r, "costs")


def test_a_fixed_number_of_contracts_is_the_same_test_at_any_cost(tmp_path):
    size = {"type": "contracts", "value": 2}
    r, free = risen(tmp_path / "a", size), risen(tmp_path / "b", size, {"commission_per_contract": 0, "slippage_percent": 0})
    assert round(I.before_costs(r["_trades"][0]), 2) == round(free["_trades"][0]["pnl"], 2) == 100.0  # 2 x 0.50 x 100
    assert SAME in said(r, "trigger_basis") and "budget" not in said(r, "trigger_basis") + said(r, "costs")


def test_a_daily_loss_limit_counts_money_after_costs_and_the_sentence_says_so(tmp_path):
    r = risen(tmp_path, {"type": "contracts", "value": 2}, account={"daily_loss_limit": 50})
    assert SAME not in said(r, "trigger_basis") and "daily loss limit" in said(r, "trigger_basis")
