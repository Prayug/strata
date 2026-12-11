"""Review2 E2-5 (engine 7.2.4): the exit kind of a trade whose near leg settled on an earlier session and whose other legs a rule closed.

One stated rule, the same in the engine (engine.exit_kind) and the audit (_kind_record): a leg settled at its own expiration on a
session BEFORE the one on which a rule decided to close the rest is not part of that exit; the kind is that of the rule's exit. A leg
settled on the session of the decision (or later) still makes the kind "settlement". SYNTHETIC records (hand-made, no store).
"""
from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from strata.engine.engine import exit_kind
from strata.plan import audit as A

NY = ZoneInfo("America/New_York")


def _ts(day: int, h: int, m: int) -> int:
    return int(datetime(2024, 11, day, h, m, tzinfo=NY).timestamp())


def _leg(exit_ts: int, settled: bool, age: int = 0):
    return SimpleNamespace(kind="option", closed_qty=1, exit_basis="expiration_value" if settled else None,
                           exit_reason="expired_worthless" if settled else "stop_loss", exit_ts=exit_ts, exit_age=age)


def _pos(T: int, legs: list):
    return SimpleNamespace(exit_requested_ts=T, unresolved=False, flags=set(), legs=legs, exit_ts=T)


def test_a_stop_on_the_far_leg_after_the_near_leg_expired_is_the_kind_of_the_stop():
    T = _ts(27, 14, 6)  # the stop on the 11-27 call; the 0 DTE call settled 11-26 16:00 (review plan 96)
    assert exit_kind(_pos(T, [_leg(_ts(26, 16, 0), True), _leg(T, False)]))[0] == "on_time"


def test_a_leg_settled_on_the_session_of_the_decision_still_makes_it_a_settlement():
    T = _ts(27, 14, 6)
    assert exit_kind(_pos(T, [_leg(_ts(27, 16, 0), True), _leg(T, False)]))[0] == "settlement"


def _rec_leg(lid: str, exit_ts: int, settled: bool) -> dict:
    l = {"id": lid, "kind": "option", "exit_ts": exit_ts, "exit_reason": "expired_worthless" if settled else "stop_loss"}
    if not settled:
        l.update(exit_print_ts=exit_ts - 30, exit_print_age_seconds=30)
    return l


def test_the_audit_says_the_same():
    T = _ts(27, 14, 6)
    t = {"legs": [_rec_leg("l0", _ts(26, 16, 0), True), _rec_leg("l1", T, False)], "exit_sessions_late": 0}
    assert not any("was settled" in p for p in A._kind_record(t, T, "on_time", T)), A._kind_record(t, T, "on_time", T)
    t2 = {"legs": [_rec_leg("l0", _ts(27, 16, 0), True), _rec_leg("l1", T, False)], "exit_sessions_late": 0}
    assert any("was settled (the kind is then settlement)" in p for p in A._kind_record(t2, T, "on_time", T))
