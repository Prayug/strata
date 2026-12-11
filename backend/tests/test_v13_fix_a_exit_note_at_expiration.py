"""V13 fix (verification-claims-5): a plan that closes at the close of expiration day is that expiration, as planned; the note on exits
used to say every such exit "settled at expiration after the exit had been decided and no recent trade came". SYNTHETIC fixture.
"""
from __future__ import annotations

from strata.plan import backtest as B
from strata.plan.insight import settled_as_planned
from tests import test_v11_backtest as T


def test_a_same_day_option_closed_at_the_close_carries_no_note_that_its_exits_missed_the_plan(tmp_path):
    st = T.make_store(tmp_path / "m")
    p = T.plan([T.CALL], entry={"at": ["10:00"]}, exits={"time": "close"}, period={"start": "2024-03-25", "end": "2024-03-27"})
    rec = B.run(p, st, auditor=T.stub_audit)
    assert len(rec["_trades"]) == 3
    assert all(t["exit_kind"] == "settlement" and t["exit_requested_ts"] == t["exit_ts"] and settled_as_planned(t) for t in rec["_trades"])
    assert not any("were not made at the planned minute" in n for n in rec["notes"])


def test_a_settlement_after_an_exit_decided_earlier_is_still_counted_in_the_note():
    due_at_expiry = {"exit_kind": "settlement", "exit_requested_ts": 1000, "exit_ts": 1000, "entry_date": "2024-03-25"}
    waited = {"exit_kind": "settlement", "exit_requested_ts": 400, "exit_ts": 1000, "entry_date": "2024-03-26"}
    assert B._exit_note([due_at_expiry]) is None
    note = B._exit_note([due_at_expiry, waited])
    assert note.startswith("1 of the 2 exits were not made at the planned minute") and "for example the trade entered 2024-03-26" in note
