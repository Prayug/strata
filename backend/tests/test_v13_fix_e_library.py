"""V13 fix (ai-bridge-6): a backtest that made no trade (status "empty": every check passed, no session met its entry conditions)
is shown as having made no trade, not as "Withheld: a check of this backtest failed", on its card, in the library's list and
in the conversation's result event. A withheld result is still shown as withheld. The records are hand-made (SYNTHETIC)."""
from __future__ import annotations

from strata.ai import claude_code as CC
from strata.plan import library as LIB

EMPTY_HEADLINE = "SPY, 2024-01-18 to 2026-12-10: no trade, because no session met the entry conditions."
EMPTY = {"result_id": "0e0e0e0e0e0e", "kind": "backtest", "status": "empty", "question": "never true", "symbol": "SPY",
         "headline": EMPTY_HEADLINE, "created": "2026-12-11T00:00:00+00:00", "origin": {"via": "mcp", "conversation": "c0c0c0c0c0c0"},
         "check": {"agree": True, "checks": []}}
WITHHELD = {**EMPTY, "result_id": "0f0f0f0f0f0f", "status": "withheld", "headline": "It made $1,234.",
            "check": {"agree": False, "checks": [{"name": "profit and loss", "ok": False}]}}


def test_the_head_of_a_backtest_with_no_trade_keeps_its_own_headline():
    assert LIB.public_head(EMPTY)["headline"] == EMPTY_HEADLINE
    assert CC._shown_head(EMPTY)["headline"] == EMPTY_HEADLINE
    assert LIB.public_head(WITHHELD)["headline"] == LIB.WITHHELD_SUMMARY, "a withheld result still shows no figure"


def test_the_card_of_a_backtest_with_no_trade_says_so_and_is_not_withheld():
    card = LIB.card_of(EMPTY)
    assert card["status"] == "empty" and card["why"] == EMPTY_HEADLINE and "withheld" not in card["why"].lower()
    assert LIB.card_of(WITHHELD)["status"] == "withheld"


def test_the_library_list_entry_of_a_backtest_with_no_trade_is_not_withheld():
    e = LIB._result_entry(EMPTY)
    assert e["status"] == "empty" and e["headline"] == EMPTY_HEADLINE
    assert LIB._result_entry(WITHHELD)["status"] == "withheld"
