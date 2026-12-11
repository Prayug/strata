"""V13 fix 5 (users r1, A1 and A2): every price-based exit is checked on RECORDED prices, and a price exit that waited for a leg with no
recent trade says so. SYNTHETIC fixtures (bid = ask quotes chosen by hand, one session); engine configuration path, plus the plan path
for the user's case. Each expected figure is worked out by hand in its comment.

A1. Until engine 7.2.2 a target, a stop and every other threshold on the position's value compared the value the position would close at
AFTER slippage with the entry AFTER slippage: with one cent a leg, a put spread sold at 0.09 / 0.01 (0.08 recorded credit, 0.06 at the
fills) whose short leg went to 0.11 was "down 100%" (6 in, 12 to buy back) and stopped. From 7.2.3 both sides are at the recorded prices
the fills start from: 8 in, 10 to buy back, down 25%; slippage and commissions are charged on the fills only, so the same plan at other
costs has the same exits.

A2. While a leg has no recent price a price exit is not carried out (no price is invented), but the record now says when its condition
was first met on the legs' last known prices of the session (never a later price), when it was carried out, and which leg it waited for.
"""
from __future__ import annotations

from datetime import date

import pytest

from strata.engine.engine import run_backtest
from tests.helpers import chain, make_store, write_minutes, write_options

D1 = date(2024, 3, 4)
OFF = {"profit_target": {"enabled": False}, "stop_loss": {"enabled": False}}
ENTRY = {"conditions": {"kind": "group", "op": "and", "children": [{"kind": "cond", "type": "entry_times", "params": {"times": "10:00"}}]}}


def _run(tmp_path, legs, marks: list[tuple[str, dict]], exits: dict, slip: float, contracts: int = 1, entry=None, extra_ex: dict | None = None):
    st = make_store(tmp_path)
    write_minutes(st, "TST", [D1], lambda d, i: 100.0)
    q = []
    for tm, spec in marks:
        q += chain(tm, {k: (px, px, -0.3 if k[1] == "P" else 0.5) for k, px in spec.items()}, D1)
    write_options(st, "TST", D1, q)
    s = {"name": "s", "symbol": "TST", "legs": legs, "entry": entry or ENTRY, "sizing": {"method": "fixed", "contracts": contracts},
         "exits": {**OFF, **exits}}
    ex = {"commission_per_contract": 0, "slippage_per_contract": slip, **(extra_ex or {})}
    res = run_backtest({"start": D1.isoformat(), "end": D1.isoformat(), "strategies": [s], "execution": ex}, store=st)
    (t,) = res.trades
    return t


CALL = [{"id": "c", "side": "buy", "right": "C", "dte": 0, "strike": {"method": "fixed", "value": 100}}]
SPREAD = [{"id": "sp", "side": "sell", "right": "P", "dte": 0, "strike": {"method": "fixed", "value": 100}},
          {"id": "lp", "side": "buy", "right": "P", "dte": 0, "strike": {"method": "fixed", "value": 95}}]


def _call(tmp_path, exits, prices, slip=0.05, contracts=1, **kw):
    return _run(tmp_path, CALL, [(tm, {(100, "C"): px}) for tm, px in prices], exits, slip, contracts, **kw)


def _hm(t, k="exit_time"):
    return (t.get(k) or "")[11:16]


# ---------------------------------------------------------------- A1, the user's case: a stop as twice the credit (100% of premium)
SPREAD_MARKS = [("10:00", {(100, "P"): 0.09, (95, "P"): 0.01}), ("10:04", {(100, "P"): 0.11, (95, "P"): 0.01}),
                ("11:00", {(100, "P"): 0.17, (95, "P"): 0.01}), ("15:30", {(100, "P"): 0.17, (95, "P"): 0.01})]


def test_a_stop_at_twice_the_credit_is_not_fired_by_a_cent_of_slippage(tmp_path):
    # recorded: sold for 0.09 - 0.01 = 0.08 (8 dollars). 10:04: 0.11 - 0.01 = 0.10 to buy back, loss 2 = 25%: no stop (the old rule: 6 in at
    # the fills 0.08 / 0.02, 12 out at 0.12 / 0.00, loss 6 = 100% of 6: stopped at 10:04). 11:00: 0.16 to buy back, loss 8 = 100%: stopped
    t = _run(tmp_path, SPREAD, SPREAD_MARKS, {"stop_loss": {"enabled": True, "mode": "pct", "value": 100}}, slip=0.01)
    assert t["exit_reason"] == "stop_loss" and _hm(t) == "11:00"
    assert t["entry_cash"] == pytest.approx(6.0) and t["entry_rec_cash"] == pytest.approx(8.0) and t["trigger_premium"] == pytest.approx(8.0)
    assert t["trigger_basis"] == "recorded"
    # the fills still carry the slippage: bought back at 0.18 and sold at 0.00: 6 - 18 = -12
    assert t["pnl"] == pytest.approx(6.0 - 18.0)
    assert t["price_exit"]["late"] is False and t["price_exit"]["level_pnl"] == pytest.approx(-8.0)


@pytest.mark.parametrize("slip", [0.0, 0.01, 0.03])
def test_the_same_plan_at_other_slippage_has_the_same_exits(tmp_path, slip):
    t = _run(tmp_path, SPREAD, SPREAD_MARKS, {"stop_loss": {"enabled": True, "mode": "pct", "value": 100}}, slip=slip)
    assert (t["exit_reason"], _hm(t)) == ("stop_loss", "11:00")


def test_percent_slippage_does_not_move_a_trigger_either(tmp_path):
    t = _run(tmp_path, SPREAD, SPREAD_MARKS, {"stop_loss": {"enabled": True, "mode": "pct", "value": 100}}, slip=0.0,
             extra_ex={"extra_slippage_pct": 20.0, "trade_bar_slippage_pct": 5.0, "multi_leg_extra_pct": 5.0})
    assert (t["exit_reason"], _hm(t)) == ("stop_loss", "11:00")


# ---------------------------------------------------------------- A1, every kind of price threshold (a call bought at 1.00, 5 cents of slippage)
def test_a_percent_target_is_reached_at_the_recorded_gain(tmp_path):
    # recorded 1.00 -> 1.50: +50% at 11:00 (the old rule: 1.05 in, 1.45 out, +38%: never reached, held to the 15:00 exit)
    t = _call(tmp_path, {"profit_target": {"enabled": True, "mode": "pct", "value": 50}, "time_exit": {"enabled": True, "time": "15:00"}},
              [("10:00", 1.00), ("11:00", 1.50), ("15:00", 1.50)])
    assert t["exit_reason"] == "profit_target" and _hm(t) == "11:00"


def test_a_dollar_stop_is_reached_at_the_recorded_loss(tmp_path):
    # $40 a unit: 11:00 at 0.62 is a loss of 38 recorded (old: 1.05 in, 0.57 out, 48: stopped at 11:00); 12:00 at 0.60: 40, stopped
    t = _call(tmp_path, {"stop_loss": {"enabled": True, "mode": "dollars", "value": 40}}, [("10:00", 1.00), ("11:00", 0.62), ("12:00", 0.60), ("15:30", 0.60)])
    assert t["exit_reason"] == "stop_loss" and _hm(t) == "12:00"


def test_a_dollar_target_is_reached_at_the_recorded_gain(tmp_path):
    # $50 a unit: 11:00 at 1.50 is +50 recorded (old: +40)
    t = _call(tmp_path, {"profit_target": {"enabled": True, "mode": "dollars", "value": 50}}, [("10:00", 1.00), ("11:00", 1.50), ("15:30", 1.50)])
    assert t["exit_reason"] == "profit_target" and _hm(t) == "11:00"


def test_a_percent_trailing_stop_is_armed_and_fired_at_recorded_prices(tmp_path):
    # activate 50%, trail 20% of the recorded premium (100): 11:00 +50 armed, 12:00 +30 gave back 20: stopped at 12:00. The old rule's
    # peak was 40 of a 105 premium (38%): never armed
    t = _call(tmp_path, {"trailing_stop": {"enabled": True, "mode": "pct", "activate": 50, "trail": 20}},
              [("10:00", 1.00), ("11:00", 1.50), ("12:00", 1.30), ("15:30", 1.30)])
    assert t["exit_reason"] == "trailing_stop" and _hm(t) == "12:00"


def test_a_dollar_trailing_stop_is_armed_and_fired_at_recorded_prices(tmp_path):
    t = _call(tmp_path, {"trailing_stop": {"enabled": True, "mode": "dollars", "activate": 50, "trail": 20}},
              [("10:00", 1.00), ("11:00", 1.50), ("12:00", 1.30), ("15:30", 1.30)])
    assert t["exit_reason"] == "trailing_stop" and _hm(t) == "12:00"


def test_an_exit_stage_fires_at_the_recorded_gain(tmp_path):
    # 4 calls; the stage (+50%) sells 2 at 11:00 at the recorded +50% (old: +38%, never)
    t = _call(tmp_path, {"stages": [{"name": "half", "profit_pct": 50, "close_pct": 50}]}, [("10:00", 1.00), ("11:00", 1.50), ("15:30", 1.50)], contracts=4)
    assert [(x["stage"], x["units"]) for x in t["stage_exits"]] == [("half", 2)]
    assert t["stage_exits"][0]["pnl_pct_then"] == pytest.approx(50.0)


def test_a_leg_stop_is_measured_from_the_recorded_entry_price(tmp_path):
    # leg stop 40%: 11:00 at 0.62 is -38% of the recorded 1.00 (old: -41% of the 1.05 fill, stopped at 11:00); 12:00 at 0.60: -40%
    t = _call(tmp_path, {"leg_rules": [{"target": "c", "stop_pct": 40}]}, [("10:00", 1.00), ("11:00", 0.62), ("12:00", 0.60), ("15:30", 0.60)])
    assert t["exit_reason"] == "leg_stop" and _hm(t) == "12:00"
    assert t["legs"][0]["entry_rec_price"] == pytest.approx(1.00) and t["legs"][0]["entry_price"] == pytest.approx(1.05)


@pytest.mark.parametrize("cond", [{"kind": "cond", "type": "position_pnl_pct", "params": {"cmp": ">=", "value": 50}},
                                  {"kind": "cond", "type": "expr", "params": {"expr": "position.pnl_pct >= 50"}},
                                  {"kind": "cond", "type": "expr", "params": {"expr": "position.pnl >= 50"}}])
def test_a_custom_exit_on_the_profit_reads_recorded_prices(tmp_path, cond):
    t = _call(tmp_path, {"custom": {"kind": "group", "op": "and", "children": [cond]}}, [("10:00", 1.00), ("11:00", 1.50), ("15:30", 1.50)])
    assert t["exit_reason"] == "custom_exit" and _hm(t) == "11:00"


def test_the_record_carries_the_fill_slippage_per_share(tmp_path):
    # one contract, 5 cents on the entry and on the exit fill: 2 x 0.05 x 100 = 10 dollars over 200 shares filled
    t = _call(tmp_path, {"profit_target": {"enabled": True, "mode": "pct", "value": 50}}, [("10:00", 1.00), ("11:00", 1.50), ("15:30", 1.50)])
    assert t["fill_slippage"] == pytest.approx(10.0) and t["fill_shares"] == pytest.approx(200.0)


# ---------------------------------------------------------------- A2, a stop that waited for a leg with no recent price
def _late_marks(short_after: dict[str, float] | None = None, long_at_1114: float = 0.01):
    # the short 100 put is quoted every minute from 11:00 (0.17: the spread costs 0.16 to buy back, a loss of 100% of the 0.08 credit);
    # the long 95 put is quoted at 10:00 and next at 11:14 only. Quotes older than 120 s are stale (the engine's quote age)
    m = [("10:00", {(100, "P"): 0.09, (95, "P"): 0.01})]
    for i in range(0, 14):
        tm = f"11:{i:02d}"
        m.append((tm, {(100, "P"): (short_after or {}).get(tm, 0.17)}))
    m.append(("11:14", {(100, "P"): (short_after or {}).get("11:14", 0.17), (95, "P"): long_at_1114}))
    m.append(("15:30", {(100, "P"): 0.17, (95, "P"): 0.01}))
    return m


def test_a_stop_that_waited_for_a_leg_says_when_it_was_reached_and_which_leg_it_waited_for(tmp_path):
    t = _run(tmp_path, SPREAD, _late_marks(), {"stop_loss": {"enabled": True, "mode": "pct", "value": 100}}, slip=0.0)
    pe = t["price_exit"]
    assert t["exit_reason"] == "stop_loss" and _hm(t) == "11:14"  # carried out only when every leg has a recent price: unchanged
    assert pe["late"] is True and pe["late_seconds"] == 14 * 60 and pe["waited_for"] == ["95 put"]
    assert _hm({"x": __import__("strata.core.calendar", fromlist=["to_et"]).to_et(pe["condition_ts"] * 1_000_000_000).isoformat()}, "x") == "11:00"
    assert t["exit_kind"] == "delayed" and t["exit_requested_ts"] == pe["condition_ts"]
    why = " ".join(e["text"] for e in t["exit_explain"])
    assert "stop reached at 11:00" in why and "carried out 14 minutes later: the 95 put had not traded" in why
    assert "at the planned time" not in why


def test_later_prints_do_not_change_the_minute_a_condition_was_first_met(tmp_path):
    # no look-ahead: other short-leg prices after 11:00 and another long-leg price at 11:14 leave the 11:00 record as it was
    a = _run(tmp_path / "a", SPREAD, _late_marks(), {"stop_loss": {"enabled": True, "mode": "pct", "value": 100}}, slip=0.0)
    b = _run(tmp_path / "b", SPREAD, _late_marks({"11:05": 0.25, "11:10": 0.30, "11:14": 0.40}, long_at_1114=0.02),
             {"stop_loss": {"enabled": True, "mode": "pct", "value": 100}}, slip=0.0)
    assert a["price_exit"]["condition_ts"] == b["price_exit"]["condition_ts"]
    assert a["price_exit"]["waited_for"] == b["price_exit"]["waited_for"] == ["95 put"]
    assert b["price_exit"]["pnl_carried_out"] != a["price_exit"]["pnl_carried_out"]  # the fill minute's own prices differ, as they should


def test_a_condition_met_only_while_a_leg_waits_and_gone_when_it_trades_is_forgotten(tmp_path):
    # 11:00-11:13 the short leg at 0.17 (met on the last known prices), but at 11:14 back at 0.09: not met when every leg has a price, so
    # nothing is closed then and the wait is forgotten; the stop is met again at 15:30 with every leg priced: on time, from 15:30
    t = _run(tmp_path, SPREAD, _late_marks({"11:14": 0.09}), {"stop_loss": {"enabled": True, "mode": "pct", "value": 100}}, slip=0.0)
    assert t["exit_reason"] == "stop_loss" and _hm(t) == "15:30"
    assert t["price_exit"]["late"] is False and t["price_exit"]["condition_ts"] == t["exit_ts"]


def test_a_stop_carried_out_on_time_is_not_late(tmp_path):
    t = _run(tmp_path, SPREAD, SPREAD_MARKS, {"stop_loss": {"enabled": True, "mode": "pct", "value": 100}}, slip=0.0)
    assert t["price_exit"]["late"] is False and t["price_exit"]["waited_for"] == [] and t["exit_kind"] != "delayed"


def test_a_late_stop_records_how_far_past_its_level_it_was_carried_out(tmp_path):
    # level: a loss of 100% of 8 = -8. At 11:14 the short leg is at 0.40: 0.40 - 0.01 = 0.39 to buy back, profit 8 - 39 = -31: 23 past
    t = _run(tmp_path, SPREAD, _late_marks({"11:14": 0.40}), {"stop_loss": {"enabled": True, "mode": "pct", "value": 100}}, slip=0.0)
    assert t["price_exit"]["beyond_level_dollars"] == pytest.approx(23.0)
