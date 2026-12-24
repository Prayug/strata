"""V13 fix 4, the lead's ruling on review E1 and the leftovers of the third wave, in the engine's files:
- a strike in a hole of the stored ladder is skipped (the median-spacing rule stays), but the words say what is known: no stored strike
  is near enough and a nearer strike MAY exist that is not stored; never "never downloaded" as a fact. A strike beyond the stored band
  keeps "never downloaded" (that IS a fact of the store). Engine reason, record reason, coverage words, note, headline and audit.
- a backtest without costs does not say "after $0.00 of costs".
- the staleness table (plan/affected.py) names a stored trade taken inside a hole, decided from the record's trades against the
  store's listed ladder, and leaves a record without one alone.
- the audit does not expect the partial-session flag on an end-of-day plan (users r1, A15).
- ENGINE_VERSION was 7.2.2 (7.2.3 since fix 5) and the table's 7.2.2 entries apply to a 7.2.1 record.

SYNTHETIC fixtures only (tests/fix_a_fixture.py, via the fix 3 ladder test: calls 500..510 and 515 listed, a hole at 511-514); every
price is chosen by hand.
"""
from __future__ import annotations

from datetime import date

import polars as pl
import pytest

from strata.engine import selection as SEL
from strata.plan import affected as AF
from strata.plan import audit as A
from strata.plan import backtest as B
from tests.test_v13_fix3_engine_ladder_hole import IN_HOLE, leg, run, store
from tests import fix_a_fixture as fx

HOLE_IDS = [c[0] for c in IN_HOLE]


@pytest.mark.parametrize("plain", [False, True], ids=["fast_path", "plain_loop"])
@pytest.mark.parametrize("label,spot,legs", IN_HOLE, ids=HOLE_IDS)
def test_a_hole_in_the_ladder_is_skipped_with_words_that_say_a_nearer_strike_may_exist_not_that_it_was_never_downloaded(
        tmp_path, monkeypatch, plain, label, spot, legs):
    rec = run(tmp_path, spot, legs, plain, monkeypatch)
    assert not rec.get("_trades") and rec["status"] == "empty"
    assert [(s["reason"], s["count"]) for s in rec["entries"]["skipped"]] == [(B.STRIKE_IN_GAP, 1)]
    assert "a nearer strike may exist that is not stored" in B.STRIKE_IN_GAP and "never downloaded" not in B.STRIKE_IN_GAP
    # still counted as an entry whose strike is not stored (the store-gap count the coverage block has carried since V13)
    assert rec["coverage"]["entries_strike_not_stored"] == 1
    cov = next(c for c in rec["check"]["checks"] if c["name"] == "coverage")
    assert "falls in a gap of the strikes stored" in cov["detail"] and "never downloaded" not in cov["detail"], cov["detail"]
    gap_notes = [n for n in rec["notes"] if "falls in a gap of the strikes stored" in n]
    assert len(gap_notes) == 1 and "may exist" in gap_notes[0] and "never downloaded" not in gap_notes[0]
    assert not any("outside the strikes stored for that session" in n for n in rec["notes"])  # that note is for the band only


def test_the_engines_own_reason_for_a_hole_says_may_and_keeps_the_words_the_record_counts_it_by():
    import numpy as np
    lk = np.array(list(range(500, 511)) + [515], dtype=float)

    class Leg:  # the two fields _listed_nearest reads, for a fixed strike of 512 (no listed strike within 0.50)
        id, right = "c", "C"
        strike = type("Sm", (), {"method": "fixed", "value": 512.0})()

    k, why = SEL._listed_nearest(Leg(), 0, lk, 500.0)
    assert k is None
    assert "lies in a gap of the stored strike range" in why and "a nearer strike may exist that is not stored" in why
    assert "is not stored for this session" not in why  # the old words stated it as a fact
    assert B.plain_reason("contract_not_stored", why, 1) == B.STRIKE_IN_GAP
    beyond = "leg c: the underlying (557.30) is outside the stored strike range 558-594 for this session"
    assert B.plain_reason("contract_not_stored", beyond, 1) == B.STRIKE_NOT_STORED


def test_the_audit_names_a_hole_trade_without_saying_the_strike_was_never_downloaded(tmp_path, monkeypatch):
    monkeypatch.setattr(SEL, "_in_hole", lambda *a: None)  # an engine without the rule trades the neighbour: the audit must say why not
    rec = run(tmp_path, 512.60, [leg({"type": "atm"})], False, monkeypatch)
    assert rec["status"] == "withheld"
    text = " ".join(next(c for c in rec["check"]["checks"] if c["name"] == "strikes")["examples"])
    assert "a nearer strike may exist that is not stored" in text and "rather than a different contract" in text
    assert "no trade can be taken" not in text and "never downloaded" not in text


def test_a_backtest_without_costs_says_so_instead_of_after_zero_dollars_of_costs():
    class P:
        symbol = "SPY"
    cov = {"start": "2024-03-04", "end": "2024-03-04"}
    base = {"trades": 2, "win_rate_percent": 50.0, "average_pnl": 10.0}
    up = B._headline(P(), cov, {**base, "net_pnl": 20.0, "total_costs": 0.0}, "intraday", "confirmed", [], 2)
    down = B._headline(P(), cov, {**base, "net_pnl": -20.0, "total_costs": 0.0}, "intraday", "confirmed", [], 2)
    paid = B._headline(P(), cov, {**base, "net_pnl": 20.0, "total_costs": 5.6}, "intraday", "confirmed", [], 2)
    assert "of costs" not in up and "with no costs assumed" in up and "would lower it" in up
    assert "with no costs assumed" in down and "only add to the loss" in down
    assert "after $5.60 of costs" in paid and "no costs assumed" not in paid


# ----------------------------------------------------------------------------- the staleness table
class _Store:
    """The one method plan/affected.py reads for review E1: the option-bar index (SYNTHETIC: calls 547 and 550 listed, by $1 around)."""
    root = "synthetic-ladder"

    def option_bar_index(self, symbol):
        ks = [545.0, 546.0, 547.0, 550.0, 551.0, 552.0]
        return pl.DataFrame({"date": [date(2025, 3, 31)] * len(ks), "expiration": [date(2025, 3, 31)] * len(ks), "strike": ks,
                             "right": ["C"] * len(ks)})


def _bt(strike: float, spot: float, engine="7.2.1"):
    return {"kind": "backtest", "symbol": "SPY", "engine_version": engine, "status": "confirmed",
            "plan": {"kind": "backtest", "legs": [{"id": "call", "strike": {"type": "atm", "points": 0.0, "strikes": 0}}]},
            "_trades": [{"id": 289, "strategy": "x", "entry_date": "2025-03-31", "entry_time": "2025-03-31T09:35:00-04:00",
                         "entry_spot": spot, "exit_kind": "on_time",
                         "legs": [{"id": "call", "kind": "option", "right": "C", "strike": strike, "expiration": "2025-03-31"}]}]}


def test_a_stored_trade_taken_inside_a_hole_is_named_from_the_record_and_the_store_ladder():
    AF.clear()
    said = AF.stale(_bt(550.0, 548.69), _Store())["reasons"]
    hole = [r for r in said if "gap of the stored strikes" in r]
    assert len(hole) == 1 and hole[0].startswith("It holds 1 trade taken inside a gap"), said
    assert "trade 289 (SPY 2025-03-31 09:35, leg call: the money (548.69) lies between the stored strikes 547 and 550" in hole[0]
    assert "a nearer strike may exist that is not stored" in hole[0]


def test_a_stored_trade_at_a_listed_strike_near_the_money_is_not_marked():
    AF.clear()
    said = AF.stale(_bt(547.0, 547.20), _Store())["reasons"]  # 547 is 0.20 from the money: no hole
    assert not any("gap of the stored strikes" in r for r in said), said


def test_without_the_store_a_hole_cannot_be_decided_and_is_only_may_be_affected():
    AF.clear()
    said = AF.stale(_bt(550.0, 548.69))["reasons"]
    assert any(r.startswith("May be affected: a strike that lies in a gap of the stored strikes") for r in said), said


def test_the_7_2_2_entries_do_not_apply_to_its_own_records():
    # V13 fix 5: the engine is 7.2.3 now; its only entry (users-r1-A1) needs a target or stop with slippage, which this record has not.
    # V13 fix 7: 7.2.4 and its entries (review2-E2-1: sized by the loss at the stop with slippage; users-r1-A2: a price exit
    # with no price_exit record) do not apply to this record either
    from strata.config import ENGINE_VERSION
    assert ENGINE_VERSION == "7.3.0"  # V14; the entries of this file are judged by the version they were made in
    AF.clear()
    for engine in ("7.2.2", "7.2.3"):
        said = AF.stale(_bt(550.0, 548.69, engine=engine), _Store())["reasons"]
        assert said[0] == f"It was calculated by engine {engine}; the current engine is 7.3.0." and not any("gap of the stored strikes" in r for r in said)
        assert any("on a strike although a nearer one was listed" in r for r in said)  # 7.3.0 (options-A4): SPY lists 549, and 550 is no longer taken for it
    assert AF.stale(_bt(550.0, 548.69, engine="7.3.0"), _Store()) is None


# ----------------------------------------------------------------------------- the audit's partial sessions (users r1, A15)
class _PartialStore:
    """A store whose intraday trade record marks 2024-01-22 as stored only in part (SYNTHETIC)."""

    def option_dataset(self, sym, obs):
        return f"{sym}-{obs}"

    def session_states(self, key):
        return {"2024-01-22": {"status": "partial"}}


def test_the_audit_expects_the_partial_session_flag_only_on_the_prices_the_engine_flags_it_for():
    assert A._Data(_PartialStore(), "SPY", "intraday").partial_sessions() == {date(2024, 1, 22)}
    assert A._Data(_PartialStore(), "SPY", "end_of_day").partial_sessions() == set()
    assert A._Data(_PartialStore(), "SPY", "modeled").partial_sessions() == set()


def test_an_end_of_day_record_withheld_before_7_2_2_may_be_confirmed_when_run_again():
    rec = {"kind": "backtest", "symbol": "SPY", "engine_version": "7.2.0", "status": "withheld", "plan": {"prices": "end_of_day"}}
    assert any(r.startswith("May be affected: an end-of-day or modeled backtest is no longer audited against sessions")
               for r in AF.stale(rec)["reasons"])


def test_a_backtest_with_one_entry_moment_skipped_says_its_only_moment_not_all_1_moments():
    class P:
        symbol = "SPY"
    cov = {"start": "2025-03-31", "end": "2025-03-31"}
    one = B._headline(P(), cov, {}, "intraday", "empty", [{"reason": B.STRIKE_IN_GAP, "count": 1}], 1)
    assert "all 1 entry moments" not in one and "its only entry moment was skipped, because the strike the plan asks for falls in a gap" in one
    two = B._headline(P(), cov, {}, "intraday", "empty", [{"reason": B.STRIKE_IN_GAP, "count": 2}], 2)
    assert "all 2 entry moments were skipped, most often because" in two
