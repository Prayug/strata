"""V13 fix 5 (users r1 A1, A2): the audit's own check of targets and stops on recorded prices, its check of a late price exit's record,
the result's late-exit statistics and slippage per share, and the plan/affected.py entry. SYNTHETIC records written by hand (the user's
case of result ae700de28a4e, trade of 2024-01-26: short 484 put 0.09 -> 0.11, long 479 put 0.01 -> 0.01, a cent of slippage a leg).
"""
from __future__ import annotations

import pytest

from strata.plan import affected as AF, audit as A, backtest as B
from strata.plan import schema as S


def _leg(side, strike, e_print, e_fill, x_print, x_fill):
    return {"id": f"{side}{strike}", "kind": "option", "side": side, "ratio": 1 if side == "buy" else -1, "right": "P", "strike": strike,
            "expiration": "2024-01-26", "multiplier": 100.0, "price_source": "trade_print", "entry_print": e_print, "entry_price": e_fill,
            "entry_mid": e_print, "exit_print": x_print, "exit_mid": x_print, "exit_price": x_fill, "exit_reason": "stop_loss"}


def _trade(recorded: bool, **kw):
    t = {"id": 2, "units": 1, "entry_cash": 6.0, "credit": True, "exit_reason": "stop_loss", "entry_ts": 1706281200, "exit_ts": 1706281440,
         "exit_requested_ts": 1706281440, "exit_kind": "older_trade",
         "legs": [_leg("sell", 484, 0.09, 0.08, 0.11, 0.12), _leg("buy", 479, 0.01, 0.02, 0.01, 0.00)]}
    if recorded:
        t["trigger_basis"] = "recorded"
    t.update(kw)
    return t


def test_the_audit_measures_a_recorded_record_from_its_recorded_entry_and_finds_the_early_stop():
    # recorded entry: 0.09 - 0.01 = 0.08 credit, 8 a unit; a stop at 2 times the credit is a loss of 8. At the recorded exit prices
    # (0.11, 0.01) the loss is 2: the stop was not reached, so a record that says it fired there fails the audit
    t = _trade(True)
    basis_u, credit = A._trigger(t)
    assert basis_u == pytest.approx(8.0) and credit is True
    lvl = A._rule_level(S.PremiumRule(multiple=2.0), basis_u, "stop", credit)[0]
    assert lvl == pytest.approx(8.0)
    g = A._unit_gain_rec(t)
    assert g == pytest.approx(-2.0)
    assert not A._met("stop", g, lvl)
    assert A._met("stop", -8.0, lvl) and A._met("stop", -8.0 + 1e-12, lvl)  # equality is reached, as in the engine


def test_an_older_record_is_still_judged_by_its_own_rule():
    t = _trade(False)
    basis_u, credit = A._trigger(t)
    assert basis_u == pytest.approx(6.0) and credit is True  # the entry cash after slippage, as that engine measured it


def test_a_quote_record_is_measured_from_the_far_side_of_the_recorded_quote():
    t = _trade(True)
    for l in t["legs"]:
        l["price_source"] = "quote"
        l["entry_bid"], l["entry_ask"] = l["entry_print"] - 0.01, l["entry_print"] + 0.01
    # sold at the bid 0.08, bought at the ask 0.02: 0.06 credit, 6 a unit
    assert A._trigger(t)[0] == pytest.approx(6.0)


def test_the_audit_checks_what_a_late_price_exit_record_says():
    C, D = 1706282580, 1706283240  # 10:23 and 10:34
    ok = _trade(True, exit_ts=D, exit_requested_ts=C, exit_kind="delayed",
                price_exit={"reason": "stop_loss", "condition_ts": C, "decided_ts": D, "waited_for": ["479 put"], "late": True, "late_seconds": D - C})
    assert A._price_exit_timing(None, ok, None, sample=False) == ([], "")
    no_leg = _trade(True, exit_ts=D, exit_requested_ts=C, exit_kind="delayed",
                    price_exit={"reason": "stop_loss", "condition_ts": C, "decided_ts": D, "waited_for": [], "late": True, "late_seconds": D - C})
    assert any("names no leg" in p for p in A._price_exit_timing(None, no_leg, None, sample=False)[0])
    as_on_time = _trade(True, exit_ts=D, exit_requested_ts=D,
                        price_exit={"reason": "stop_loss", "condition_ts": C, "decided_ts": D, "waited_for": ["479 put"], "late": True, "late_seconds": D - C})
    assert any("the exit requested at" in p for p in A._price_exit_timing(None, as_on_time, None, sample=False)[0])
    missing = _trade(True)
    assert A._price_exit_timing(None, missing, None, sample=False)[0] == ["closed by stop_loss with no price_exit in the record"]
    assert A._price_exit_timing(None, _trade(False), None, sample=False) == ([], "")  # an older record has no such field


def test_the_result_counts_late_price_exits_and_the_loss_beyond_the_stop():
    tr = [{"trigger_basis": "recorded", "id": 1, "entry_date": "2024-11-19",
           "price_exit": {"reason": "stop_loss", "late": True, "late_seconds": 660, "beyond_level_dollars": 96.0, "waited_for": ["575 put"]}},
          {"trigger_basis": "recorded", "id": 2, "entry_date": "2024-11-20",
           "price_exit": {"reason": "stop_loss", "late": True, "late_seconds": 120, "beyond_level_dollars": 4.0, "waited_for": ["600 call"]}},
          {"trigger_basis": "recorded", "id": 3, "price_exit": {"reason": "profit_target", "late": True, "late_seconds": 300}},
          {"trigger_basis": "recorded", "id": 4, "price_exit": {"reason": "stop_loss", "late": False, "late_seconds": 0, "beyond_level_dollars": 7.0}},
          {"trigger_basis": "recorded", "id": 5, "price_exit": None}]
    out = B.late_price_exits(tr)
    assert (out["price_exits"], out["count"], out["stops"]) == (4, 3, 2)
    assert out["median_wait_minutes"] == pytest.approx(5.0) and out["longest_wait_minutes"] == pytest.approx(11.0)
    assert out["loss_beyond_stop_dollars"] == pytest.approx(100.0)  # 96 + 4: the on-time stop's 7 is not a wait
    assert out["example"]["trade"] == 1 and out["example"]["waited_for"] == ["575 put"]
    assert B.late_price_exits([{"id": 1}])["recorded"] is False


def test_the_result_gives_the_average_slippage_per_share():
    assert B.fill_slippage_per_share([{"fill_slippage": 4.0, "fill_shares": 400.0}, {"fill_slippage": 1.0, "fill_shares": 600.0}]) == pytest.approx(0.005)
    assert B.fill_slippage_per_share([{"pnl": 1}]) is None


def _rec(engine: str, exits: dict, costs: dict | None):
    plan = {"kind": "backtest", "symbol": "SPY", "legs": [], "exits": exits}
    if costs is not None:
        plan["costs"] = costs
    return {"kind": "backtest", "symbol": "SPY", "engine_version": engine, "status": "confirmed", "plan": plan, "_trades": []}


def test_affected_marks_a_target_or_stop_with_slippage_made_before_7_2_3():
    AF.clear()
    r = _rec("7.2.2", {"stop_loss": {"multiple": 2.0}, "hold_to_expiration": True}, {"commission_per_contract": 0.65, "slippage_percent": 0.0, "slippage_dollars": 0.01})
    said = AF.engine_reasons(r)
    hit = [x for x in said if "Before engine 7.2.3 targets and stops were checked on the prices after slippage" in x]
    assert len(hit) == 1 and "a stop and slippage of $0.01 a share" in hit[0] and "Running it again gives the corrected result" in hit[0]


@pytest.mark.parametrize("exits,costs", [({"stop_loss": {"percent": 50}}, {"slippage_percent": 0.0, "slippage_dollars": 0.0}),
                                         ({"time": {"clock": "15:00"}}, {"slippage_percent": 3.0, "slippage_dollars": 0.0})])
def test_affected_leaves_out_zero_slippage_and_plans_without_a_price_exit(exits, costs):
    AF.clear()
    said = AF.engine_reasons(_rec("7.2.2", exits, costs))
    assert not any("7.2.3" in x and "slippage" in x for x in said), said


def test_affected_does_not_mark_a_7_2_3_record():
    # V13 fix 7: the engine is 7.2.4, so a 7.2.3 record now says which engine made it; the 7.2.3 entry (users-r1-A1) still does not
    # apply to it, and neither do the 7.2.4 ones (this record is not sized by the loss at the stop and has no trade)
    AF.clear()
    assert AF.engine_reasons(_rec("7.2.3", {"stop_loss": {"percent": 50}}, {"slippage_percent": 3.0, "slippage_dollars": 0.0})) == [
        "It was calculated by engine 7.2.3; the current engine is 7.2.4."]
