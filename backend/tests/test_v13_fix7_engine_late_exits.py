"""Review2 E2-2, E2-4, E2-6 (engine 7.2.4): what the record says of a target or stop met on the legs' last known prices.

SYNTHETIC one-session fixtures (hand-chosen bid = ask quotes; the reviewer's a2_cases.py). A put spread sold at 0.50 / 0.10 (recorded
credit $40 a unit), target 50% and stop 100% of the premium; the long 95 put stops printing, so price rules wait for it.
"""
from __future__ import annotations

from pathlib import Path

from strata.plan.backtest import late_price_exits
from tests.test_v13_fix5_engine_recorded_triggers import SPREAD, _hm, _run

TGT = {"enabled": True, "mode": "pct", "value": 50}
STP = {"enabled": True, "mode": "pct", "value": 100}
OPEN = ("10:00", {(100, "P"): 0.50, (95, "P"): 0.10})


def test_a_stop_reached_when_the_leg_trades_is_on_time_though_the_target_was_met_while_it_waited(tmp_path: Path):
    # 11:00-11:20 the short leg prints 0.25 (long last known 0.10): +25 = +62% meets the TARGET on last known prices; the stop never.
    # 11:21 both print: short 1.00: -50 meets the STOP. 7.2.3 recorded "stop reached at 11:00 ... carried out 21 minutes later", delayed
    m = [OPEN] + [(f"11:{i:02d}", {(100, "P"): 0.25}) for i in range(0, 21)] + [("11:21", {(100, "P"): 1.00, (95, "P"): 0.10}),
                                                                               ("15:30", {(100, "P"): 1.00, (95, "P"): 0.10})]
    t = _run(tmp_path, SPREAD, m, {"profit_target": TGT, "stop_loss": STP}, slip=0.0)
    assert t["exit_reason"] == "stop_loss" and _hm(t) == "11:21"
    pe = t["price_exit"]
    assert pe["late"] is False and pe["waited_for"] == [] and pe["condition_ts"] == pe["decided_ts"], pe
    assert t["exit_kind"] == "on_time", t["exit_kind"]
    assert not any("last known prices" in e["text"] for e in t.get("exit_explain") or [])
    assert t["price_exit_unfilled"] is None
    late = late_price_exits([t])
    assert late["count"] == 0 and late["stops"] == 0 and late["loss_beyond_stop_dollars"] == 0


def test_waited_for_names_every_leg_without_a_recent_trade_during_the_wait(tmp_path: Path):
    # 11:00 the short leg prints 0.95 (the 95 put stale): stop met. 11:10 the 95 put prints, the 100 put is stale from 11:05 to 11:30.
    # 7.2.3 named only the 95 put
    m = [OPEN, ("11:00", {(100, "P"): 0.95}), ("11:10", {(95, "P"): 0.10}), ("11:30", {(100, "P"): 0.95, (95, "P"): 0.10}),
         ("15:30", {(100, "P"): 0.95, (95, "P"): 0.10})]
    t = _run(tmp_path, SPREAD, m, {"stop_loss": STP}, slip=0.0)
    assert t["exit_reason"] == "stop_loss" and _hm(t) == "11:30"
    assert sorted(t["price_exit"]["waited_for"]) == ["100 put", "95 put"], t["price_exit"]
    assert any("the 95 put and 100 put had not traded" in e["text"] for e in t["exit_explain"]), t["exit_explain"]


STALE_STOP = [OPEN] + [(f"{h}:{i:02d}", {(100, "P"): 0.95}) for h in (11, 12, 13, 14, 15) for i in range(0, 60)]


def test_a_stop_met_on_last_known_prices_and_ended_by_a_time_exit_is_recorded(tmp_path: Path):
    # from 11:00 the short leg prints 0.95 (value 0.85, loss 45 >= 40) and the 95 put never trades again; the 15:00 time exit closes it.
    # 7.2.3 left no trace of the stop
    t = _run(tmp_path, SPREAD, STALE_STOP, {"stop_loss": STP, "time_exit": {"enabled": True, "time": "15:00"}}, slip=0.0)
    assert t["exit_reason"] == "time_exit" and t["price_exit"] is None
    u = t["price_exit_unfilled"]
    assert u is not None and u["reason"] == "stop_loss" and u["condition_ts"][11:16] == "11:00" and u["waited_for"] == ["95 put"], u
    assert u["level_pnl"] == -40.0 and set(u) == {"reason", "condition_ts", "waited_for", "level_pnl", "beyond_level_dollars"}
    assert u["beyond_level_dollars"] >= 0
    late = late_price_exits([t])
    assert late["never_carried_out"] == 1 and late["never_carried_out_stops"] == 1
    assert late["never_carried_out_beyond_stop_dollars"] == round(u["beyond_level_dollars"], 2)


def test_a_stop_met_on_last_known_prices_and_ended_by_settlement_is_recorded(tmp_path: Path):
    # held to expiration: the 95 put never trades again and both legs expire worthless, +40. The stop stood from 11:00 to the close on
    # the last known prices; the close instant values the legs at settlement, which is the end of the trade, not a leg trading again
    t = _run(tmp_path, SPREAD, STALE_STOP, {"stop_loss": STP}, slip=0.0)
    assert t["exit_reason"] == "expiration"
    u = t["price_exit_unfilled"]
    assert u is not None and u["reason"] == "stop_loss" and u["condition_ts"][11:16] == "11:00", u
    assert u["beyond_level_dollars"] == 0.0  # it ended better than the stop's level
    assert late_price_exits([t])["never_carried_out_stops"] == 1


def test_a_record_made_before_7_2_4_has_none_of_the_new_counts():
    old = {"trigger_basis": "recorded", "exit_reason": "time_exit"}  # no price_exit_unfilled key: not recorded, never zero
    late = late_price_exits([old])
    assert not {"never_carried_out", "never_carried_out_stops", "never_carried_out_beyond_stop_dollars"} & set(late)
