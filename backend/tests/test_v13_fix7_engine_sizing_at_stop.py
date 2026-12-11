"""Review2 E2-1 (engine 7.2.4): sizing by the loss at the stop counts the money a unit loses when its stop fires.

SYNTHETIC one-session fixture (hand-chosen bid = ask quotes, the same as test_v13_fix5_engine_recorded_triggers): a put spread sold at
0.09 / 0.01 (recorded credit $8 a unit), stop 100% of the premium, risk budget $600 a trade. The stop fires at 11:00 exactly at its
level (0.17 / 0.01: $16 to buy back at recorded prices, recorded loss $8). With $0.01 a share of slippage the entry fills are 0.08 /
0.02 ($6 in) and the closing fills 0.18 / 0.00 ($18 out): $12 lost a unit, so the budget buys 50 units. Until 7.2.4 the sizing took
100% of the $6 after slippage and bought 100 units, which lost $1,200 at the stop: twice the budget.
"""
from __future__ import annotations

from strata.engine.engine import run_backtest
from strata.plan import audit as A, schema as S
from tests.helpers import chain, make_store, write_minutes, write_options
from tests.test_v13_fix5_engine_recorded_triggers import D1, ENTRY, OFF, SPREAD, SPREAD_MARKS, _hm

BUDGET = 600.0


def _run(tmp_path, slip: float):
    st = make_store(tmp_path)
    write_minutes(st, "TST", [D1], lambda d_, i: 100.0)
    q = []
    for tm, spec in SPREAD_MARKS:
        q += chain(tm, {k: (px, px, -0.3) for k, px in spec.items()}, D1)
    write_options(st, "TST", D1, q)
    s = {"name": "s", "symbol": "TST", "legs": SPREAD, "entry": ENTRY,
         "sizing": {"method": "risk_dollars", "dollars": BUDGET, "risk_basis": "stop", "max_contracts": 100000},
         "exits": {**OFF, "stop_loss": {"enabled": True, "mode": "pct", "value": 100}}}
    res = run_backtest({"start": D1.isoformat(), "end": D1.isoformat(), "capital": {"initial_capital": 1_000_000}, "strategies": [s],
                        "execution": {"commission_per_contract": 0, "slippage_per_contract": slip}}, store=st)
    assert len(res.trades) == 1, res.trades
    return res.trades[0]


def test_at_zero_slippage_the_size_is_the_budget_over_the_stop_level_as_before(tmp_path):
    t = _run(tmp_path, 0.0)
    assert t["units"] == 75 and t["exit_reason"] == "stop_loss" and _hm(t) == "11:00"
    assert abs(t["pnl"] + 600.0) < 1e-6


def test_with_slippage_the_loss_at_the_stop_stays_within_the_risk_budget(tmp_path):
    # 7.2.3 bought 100 units here and lost 1,200.00 (2 x the budget) at the stop
    t = _run(tmp_path, 0.01)
    assert t["exit_reason"] == "stop_loss" and _hm(t) == "11:00"
    assert t["units"] == 50, t["units"]
    assert t["pnl"] >= -BUDGET - 1e-6, t["pnl"]
    assert abs(t["pnl"] + 600.0) < 1e-6


def test_more_slippage_never_buys_more_units(tmp_path):
    # 7.2.3: 75, 100 and 300 units at 0, 1 and 3 cents. Now 75, 50 and 30 (3 cents: level 8 + entry slippage 6 + exit slippage 6 = 20)
    t = _run(tmp_path, 0.03)
    assert t["units"] == 30, t["units"]
    assert t["pnl"] >= -BUDGET - 1e-6, t["pnl"]


# ----------------------------------------------------------------------------- the audit's range for the risk of one unit
def _plan(slip_dollars: float) -> S.Backtest:
    return S.Backtest.model_validate({
        "kind": "backtest", "symbol": "SPY", "period": {"start": "2024-03-04", "end": "2024-03-04"},
        "legs": [{"id": "sp", "side": "sell", "right": "put", "expiration": {"days": 0}, "strike": {"type": "atm"}},
                 {"id": "lp", "side": "buy", "right": "put", "expiration": {"days": 0}, "strike": {"type": "from_leg", "leg": "sp", "points": -5}}],
        "entry": {"at": ["10:00"]}, "exits": {"stop_loss": {"percent": 100}, "time": "15:30"},
        "size": {"type": "risk_dollars", "value": BUDGET, "basis": "stop_loss"},
        "costs": {"commission_per_contract": 0.0, "slippage_percent": 0.0, "slippage_dollars": slip_dollars}})


def _trade(units: int, slip: float) -> dict:
    leg = {"kind": "option", "expiration": "2024-03-04", "price_source": "quote"}
    return {"units": units, "trigger_basis": "recorded", "legs": [
        {**leg, "id": "sp", "side": "sell", "ratio": -1, "strike": 100.0, "right": "P", "quantity": -units, "contracts": -units, "entry_bid": 0.09, "entry_ask": 0.09,
         "entry_mid": 0.09, "entry_price": 0.09 - slip},
        {**leg, "id": "lp", "side": "buy", "ratio": 1, "strike": 95.0, "right": "P", "quantity": units, "contracts": units, "entry_bid": 0.01, "entry_ask": 0.01,
         "entry_mid": 0.01, "entry_price": 0.01 + slip}]}


def test_the_audit_takes_the_loss_at_the_stop_with_slippage_and_refuses_the_old_size():
    plan = _plan(0.01)
    lo, hi, why = A._unit_risks(plan, _trade(50, 0.01))
    assert why == "" and abs(lo - 12.0) < 1e-9 and abs(hi - 12.0) < 1e-9, (lo, hi)
    # 100 units (600 / 6, value% of the premium after slippage) lies outside floor(600 / hi) .. floor(600 / lo) = 50 .. 50
    lo, hi, _ = A._unit_risks(plan, _trade(100, 0.01))
    assert int(BUDGET // hi) <= 50 < 100 and int(BUDGET // lo + 1e-9) == 50


def test_the_audit_at_zero_slippage_is_the_stop_level():
    lo, hi, why = A._unit_risks(_plan(0.0), _trade(75, 0.0))
    assert why == "" and abs(lo - 8.0) < 1e-9 and abs(hi - 8.0) < 1e-9, (lo, hi)
