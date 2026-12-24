"""V13 fix 7 (words): what the pages say of two kinds of price exit the records did not word truthfully. Every record here is
SYNTHETIC, written by hand to the shapes the engine stores (the 7.2.4 field names are fixed in the second review's LEAD.md).

- E2-4: a target or stop met on the legs' last known prices and never carried out (a leg had no recent trade while the level
  stood, and the trade ended by another rule or by settlement): engine 7.2.4 records it in the trade's `price_exit_unfilled` and
  counts it in `figures.late_price_exits.never_carried_out*`. The trade's row, its trade view and "Targets and stops carried out late"
  say it; a record without the keys (made before 7.2.4) gets nothing about them, never a "0".
- R2-3: a target or stop of a record made before engine 7.2.3 (no `price_exit`) is never called "on time" nor said to have "fired"
  at the fill minute: those engines also waited for every leg to trade, and did not record when the level was reached.
"""
from __future__ import annotations

import copy
from datetime import datetime
from zoneinfo import ZoneInfo

from strata.plan import insight as I
from strata.plan import library as L

NY = ZoneInfo("America/New_York")


def ts(h: int, m: int, day: int = 19) -> int:
    return int(datetime(2024, 11, day, h, m, tzinfo=NY).timestamp())


def unfilled_stop_time_exit() -> dict:
    """SYNTHETIC 7.2.4 trade: the stop was met at 10:04 on last known prices; the 95 put never traded while it stood; the time
    exit closed it at 15:45, $41.50 beyond the stop's level."""
    return {"id": 3, "entry_date": "2024-11-19", "entry_ts": ts(9, 45), "exit_ts": ts(15, 45), "exit_requested_ts": ts(15, 45),
            "exit_kind": "on_time", "exit_reason": "time_exit", "pnl": -141.5, "commissions": 2.6, "slippage": 0.0, "units": 1,
            "legs": [], "flags": [], "trigger_basis": "recorded", "price_exit": None,
            "price_exit_unfilled": {"reason": "stop_loss", "condition_ts": "2024-11-19T10:04:00-05:00", "waited_for": ["95 put"],
                                    "level_pnl": -100.0, "beyond_level_dollars": 41.5}}


def unfilled_target_settled() -> dict:
    """SYNTHETIC 7.2.4 trade: the target was met at 11:00 on last known prices and never carried out; the position was settled."""
    return {"id": 4, "entry_date": "2024-11-19", "entry_ts": ts(9, 45), "exit_ts": ts(16, 0), "exit_kind": "settlement",
            "exit_reason": "expiration", "pnl": 20.0, "commissions": 1.3, "slippage": 0.0, "units": 1, "flags": [],
            "legs": [{"exit_reason": "expired_worthless", "exit_basis": "settlement"}], "trigger_basis": "recorded",
            "price_exit_unfilled": {"reason": "profit_target", "condition_ts": "2024-11-19T11:00:00-05:00", "waited_for": ["100 call"],
                                    "level_pnl": 50.0, "beyond_level_dollars": 0}}


def old_stop() -> dict:
    """SYNTHETIC stop trade as an engine 7.2.2 record stores it: exit_kind on_time, no price_exit, no trigger_basis."""
    return {"id": 7, "entry_date": "2024-08-01", "exit_reason": "stop_loss", "exit_kind": "on_time", "exit_ts": 1722535980.0,
            "exit_requested_ts": 1722535980.0, "exit_delay_seconds": 0, "pnl": -50.0, "units": 1,
            "legs": [{"kind": "option", "strike": 575, "right": "P", "exit_print_age_seconds": 30}]}


LATE = {"recorded": True, "price_exits": 148, "count": 10, "stops": 10, "median_wait_minutes": 2.5, "longest_wait_minutes": 82.0,
        "loss_beyond_stop_dollars": 378.0, "example": {"trade": 164, "entry_date": "2024-11-19", "reason": "stop_loss", "waited_for": ["575 put"]}}
NEVER = {"never_carried_out": 2, "never_carried_out_stops": 1, "never_carried_out_beyond_stop_dollars": 41.5}


def record(lp: dict, trades: list[dict] | None = None) -> dict:
    return {"result_id": "bbbbbbbbbbbb", "kind": "backtest", "status": "confirmed", "check": {"agree": True, "checks": []},
            "engine_version": "7.2.4", "plan": {"exits": {"stop_loss": {"percent": 100}}, "costs": {"slippage_percent": 0}},
            "figures": {"trigger_basis": "recorded", "late_price_exits": lp}, "_trades": trades or []}


# ----------------------------------------------------------------------------- E2-4: reached and never carried out
def test_a_stop_reached_and_never_carried_out_is_said_on_the_trade_row():
    t = unfilled_stop_time_exit()
    w = I.exit_words(t)
    assert w.startswith("stop reached 10:04 on last known prices, never carried out (the 95 put had no recent trade while it stood); "
                        "closed at 15:45"), w
    assert w.endswith("(planned closing time, on time)"), w
    assert L.trade_row(t)["exit_words"] == w


def test_the_trade_view_says_the_stop_was_never_carried_out_and_how_far_beyond_its_level_the_trade_ended():
    d = I.exit_detail(unfilled_stop_time_exit())
    assert d["kind"] == "on_time"  # how the trade WAS closed is unchanged: the time exit at its planned minute
    assert "the stop was reached at 10:04 on the legs' last known prices" in d["note"] and "never carried out" in d["note"], d["note"]
    assert "$41.50 beyond the stop's level" in d["note"]
    assert d["unfilled_price_exit"]["reason"] == "stop_loss" and d["unfilled_price_exit"]["beyond_level_dollars"] == 41.5


def test_a_target_reached_and_never_carried_out_on_a_settled_trade_names_no_dollars_beyond_a_stop():
    t = unfilled_target_settled()
    w = I.exit_words(t)
    assert w.startswith("target reached 11:00 on last known prices, never carried out (the 100 call had no recent trade"), w
    d = I.exit_detail(t)
    assert "the target was reached at 11:00" in d["note"] and "beyond the stop" not in d["note"]


def test_a_trade_without_the_new_field_keeps_its_words():
    t = unfilled_stop_time_exit()
    del t["price_exit_unfilled"]
    assert I.exit_words(t) == "planned closing time, on time"
    d = I.exit_detail(t)
    assert d["unfilled_price_exit"] is None and "never carried out" not in d["note"]


def test_the_finding_counts_stops_never_carried_out_how_those_trades_ended_and_the_dollars_beyond_the_stop_levels():
    rec = record({**LATE, **NEVER}, [unfilled_stop_time_exit(), unfilled_target_settled()])
    f = I.late_exits_finding(rec)
    assert f["title"] == "Targets and stops carried out late"
    assert "10 of the 148" in f["text"]  # the late ones are worded as before
    assert ("2 more targets or stops were reached on the legs' last known prices and never carried out (1 stop and 1 target or "
            "trailing stop), because a leg had no recent trade while the level stood") in f["text"], f["text"]
    assert "the trades ended by expiration (1), planned closing time (1)" in f["text"], f["text"]
    assert "ended $41.50 beyond its stop level (at recorded prices)" in f["text"]
    assert f["numbers"]["never_carried_out"] == 2


def test_the_finding_is_given_when_none_was_late_but_some_were_never_carried_out():
    rec = record({**LATE, "count": 0, "stops": 0, "loss_beyond_stop_dollars": 0.0, "example": None, **NEVER}, [unfilled_stop_time_exit()])
    f = I.late_exits_finding(rec)
    assert f is not None and f["text"].startswith("2 targets or stops were reached on the legs' last known prices and never carried out"), f
    assert "of the 148" not in f["text"]


def test_a_record_without_the_new_keys_says_nothing_of_them_and_never_zero():
    f = I.late_exits_finding(record(LATE))
    old = I.late_exits_finding(record(copy.deepcopy(LATE)))
    assert f["text"] == old["text"] and "never carried out" not in f["text"]
    assert I.late_exits_finding(record({**LATE, "count": 0})) is None
    # a count of zero says nothing either: there is nothing to report
    assert I.late_exits_finding(record({**LATE, "count": 0, "never_carried_out": 0, "never_carried_out_stops": 0,
                                        "never_carried_out_beyond_stop_dollars": 0.0})) is None


# ----------------------------------------------------------------------------- R2-3: before engine 7.2.3
def test_a_stop_of_a_record_before_engine_7_2_3_is_never_called_on_time():
    t = old_stop()
    assert I.exit_words(t) == "stop, carried out 14:13 (whether its level was reached earlier is not recorded before engine 7.2.3)"
    d = I.exit_detail(t)
    assert d["kind"] == "reach_not_recorded"  # V14: its own kind. The page's count and its filter use the kind, and kept such stops as "on time"
    assert "on time" not in d["label"] and "fired" not in d["note"], d
    assert d["note"].startswith("Carried out by the plan's stop, 14:13, at a trade recorded in that minute."), d["note"]
    assert "whether it was reached earlier is not known" in d["note"]


def test_the_exits_finding_does_not_count_old_stops_as_made_at_the_planned_time():
    t, plain = old_stop(), {**old_stop(), "id": 8, "exit_reason": "time_exit"}
    rec = record({"recorded": False, "price_exits": 0, "count": 0, "stops": 0}, [t, plain])
    rec["engine_version"] = "7.2.2"
    ex = {f["id"]: f for f in I.backtest(rec)["findings"]}["exits"]
    assert ex["text"].startswith("Of 2 exits, 1 was made at the planned time"), ex["text"]
    assert "1 was a target or stop carried out at the minute shown on the trade; whether its level was reached earlier is not recorded" in ex["text"]
    assert ex["numbers"]["price_exits_reach_not_recorded"] == 1


def test_a_current_record_on_time_target_keeps_its_words():
    t = {**old_stop(), "exit_reason": "profit_target", "trigger_basis": "recorded",
         "price_exit": {"reason": "profit_target", "condition_ts": 1722535980, "late": False, "waited_for": []}}
    assert I.exit_words(t) == "profit target, on time"
    assert "fired" in I.exit_detail(t)["note"] and I.exit_detail(t)["label"] == "on time"
