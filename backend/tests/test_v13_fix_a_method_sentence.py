"""V13 fix (verification-claims-9): the method sentence of a backtest says what the audit checks on every trade, what only on a sample,
and that the reasons of skipped entries are the engine's own and not verified."""
from __future__ import annotations

from strata.plan import backtest as B


def test_the_method_sentence_does_not_say_every_trade_was_checked_against_the_plan_whole():
    assert "every trade was checked against the plan" not in B.METHOD
    assert "every trade's entry moment, its exit and its profit" in B.METHOD
    assert "for a sample of the trades" in B.METHOD
    assert "counted with the engine's own reasons, which the audit does not verify" in B.METHOD
    assert not any(ch.isdigit() for ch in B.METHOD)
