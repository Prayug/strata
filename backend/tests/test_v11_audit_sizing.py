"""V11 audit, defect 3: "Risk 1.5% of the account" was sized to the stop.

A premium stop switched the risk basis from the most a position can lose to the loss at the stop (draft.sizing_config), and
no sentence said so: riley's put credit spreads at 1.5% of $50,000 went from 1-2 spreads to 7-39 once a 100% stop was
added (median maximum loss per trade 10.6% of the account). The basis is now a kept field, DraftSizing.basis, set only by
the user's words, carried across edits and said wherever the size is said.
"""
from __future__ import annotations

from datetime import date

import numpy as np
import polars as pl
import pytest

from strata.ai import converse as CV
from strata.ai import intent as I
from strata.ai.draft import Draft, DraftSizing, DraftStrike, risk_basis_said, sizing_config, sizing_short, sizing_text

RILEY_1 = "Risk 1.5% of a $50,000 account on each trade, with risk taken as the maximum loss of the spread."
RILEY_2 = "Add a stop: get out if the spread costs twice what I collected to buy back."


def _spread(sizing=None, **kw) -> Draft:
    return Draft(kind="options", symbol="SPY", structure="bull_put_spread", dte=0, strike=DraftStrike(method="delta", value=0.2), width=5, entry_time="10:30",
                 hold_to_expiration=True, sizing=sizing, **kw)


def _sentences(d: Draft) -> dict:
    return {"short": sizing_short(d), "text": sizing_text(d), "describe": next(x for x in I.describe_draft(d)["lines"] if x.startswith("Size:"))}


# ----------------------------------------------------------------------------- the words that set the basis
def test_the_basis_is_read_only_from_words_about_risk():
    assert risk_basis_said(RILEY_1) == "max_loss"
    assert risk_basis_said("risk 1% to my stop") == "stop"
    assert risk_basis_said("risk 1% of the account, with risk taken as the stop-out loss") == "stop"
    assert risk_basis_said("risk 1% per trade measured at the stop") == "stop"
    assert risk_basis_said("risk is the loss at the stop, not the maximum loss") == "stop"
    for t in (RILEY_2, "risk 2% and stop at 50%", "risk 2% of the account with a stop at 50%", "risk $300 per trade, stop loss 40%",
              "add a stop at 50%", "Risk 1.5% of a $50,000 account on each trade"):
        assert risk_basis_said(t) is None, t


# ----------------------------------------------------------------------------- riley: max loss, kept when a stop is added
def test_riley_keeps_the_maximum_loss_when_a_premium_stop_is_added():
    sz, _, _ = CV.sizing_from_text(RILEY_1)
    assert sz.mode == "risk_pct" and sz.value == 1.5 and sz.capital == 50000 and sz.basis == "max_loss"
    d = _spread(sz)
    ed = I.edit_trade(d, RILEY_2, ["SPY"])
    assert ed is not None and ed["draft"].premium_stop_pct == 100
    d2 = ed["draft"]
    assert CV.sizing_from_text(RILEY_2, d2) is None  # the stop message says nothing about the size
    assert d2.sizing.basis == "max_loss" and sizing_config(d2)["risk_basis"] == "max_loss"  # was "stop"
    s = _sentences(d2)
    assert "risk counted as the most the position can lose" in s["short"]
    assert "risk counted as the most the position can lose" in s["describe"] and "1.5% of the account at risk per trade" in s["describe"]
    assert "the most the position can lose (the distance between the strikes less the credit received)" in s["text"]
    assert "100% stop on the option does not change the size" in s["text"]
    # the size line is the same before and after the stop: nothing about the size changed
    assert _sentences(d)["short"] == s["short"] and _sentences(d)["describe"] == s["describe"]


def test_unstated_basis_is_the_maximum_loss_even_with_a_premium_stop():
    sz, _, _ = CV.sizing_from_text("Risk 1.5% of a $50,000 account on each trade")
    d = _spread(sz, premium_stop_pct=100)
    assert sz.basis == "max_loss" and sizing_config(d)["risk_basis"] == "max_loss"
    d = Draft(kind="options", symbol="SPY", structure="long_call", dte=0, premium_stop_pct=50, sizing=DraftSizing(mode="risk_dollars", value=300))
    assert sizing_config(d)["risk_basis"] == "max_loss" and "(the premium paid)" in sizing_text(d)


# ----------------------------------------------------------------------------- an explicit stop basis is kept and said
def test_risk_to_my_stop_sizes_to_the_stop_and_says_a_jump_can_lose_more():
    sz, _, _ = CV.sizing_from_text("risk 1% to my stop, starting with $20k")
    assert sz.mode == "risk_pct" and sz.value == 1 and sz.basis == "stop"
    d = _spread(sz, premium_stop_pct=100)
    assert sizing_config(d)["risk_basis"] == "stop"
    s = _sentences(d)
    for k in ("short", "describe"):
        assert "risk counted as the loss at the stop on the option" in s[k] and "a price jump through the stop can lose more" in s[k], k
    assert "the loss if the 100% stop on the option is hit (the credit received x 100%" in s["text"] and "a price jump through the stop can lose more" in s["text"]
    d = Draft(kind="options", symbol="SPY", structure="long_call", dte=0, premium_stop_pct=50, sizing=sz)
    assert "(the premium paid x 50%" in sizing_text(d)
    # the basis survives a later size change and a stop change, and changes only when the user says so
    sz2, _, _ = CV.sizing_from_text("make it risk 2% per trade", d)
    assert sz2.value == 2 and sz2.basis == "stop"
    sz3, _, _ = CV.sizing_from_text("count the risk as the maximum loss instead", d.model_copy(update={"sizing": sz2}))
    assert sz3.value == 2 and sz3.basis == "max_loss"


def test_the_free_word_reader_keeps_the_stated_basis_too():
    d = _spread()
    I.fill_trade(d, "risk 1% of the account to my stop", ["SPY"])
    assert d.sizing is not None and d.sizing.mode == "risk_pct" and d.sizing.basis == "stop"
    d = _spread()
    I.fill_trade(d, RILEY_1, ["SPY"])
    assert d.sizing is not None and d.sizing.mode == "risk_pct" and d.sizing.basis == "max_loss"


# ----------------------------------------------------------------------------- an underlying stop never changes it
@pytest.mark.parametrize("basis", ["max_loss", "stop"])
def test_a_stop_on_the_underlying_never_changes_the_basis(basis):
    d = _spread(DraftSizing(mode="risk_pct", value=1.5, capital=50000, basis=basis))
    ed = I.edit_trade(d, "add a stop at 0.5% on SPY", ["SPY"])
    d2 = ed["draft"] if ed is not None else d.model_copy(update={"underlying_stop_pct": 0.5})
    assert d2.underlying_stop_pct and d2.premium_stop_pct is None
    assert d2.sizing.basis == basis and sizing_config(d2)["risk_basis"] == basis
    d3 = d2.model_copy(update={"premium_stop_pct": 100.0})
    assert sizing_config(d3)["risk_basis"] == basis


def test_a_draft_saved_without_the_field_reads_as_maximum_loss():
    d = Draft.model_validate({"kind": "options", "symbol": "SPY", "structure": "bull_put_spread", "premium_stop_pct": 100,
                              "sizing": {"mode": "risk_pct", "value": 1.5, "capital": 50000}})
    assert d.sizing.basis == "max_loss" and sizing_config(d)["risk_basis"] == "max_loss"
    s = I.describe_draft(d.model_dump())  # the sentence is also built from a stored dict
    assert any("risk counted as the most the position can lose" in x for x in s["lines"])


# ----------------------------------------------------------------------------- the conversation, end to end
@pytest.fixture
def ag(tmp_path):
    from strata.ai.agent import Agent
    from strata.ai.eval_v8 import NoJobs
    from strata.api import db
    from strata.config import get_settings, override_settings
    from strata.core import calendar as cal
    from strata.data.store import MarketStore, SymbolMeta
    old = get_settings().data_dir
    override_settings(data_dir=tmp_path)
    db.init_db()
    st = MarketStore(tmp_path / "market")
    days = cal.trading_days(date(2024, 1, 2), date(2024, 2, 28))
    px = 480 * np.cumprod(1 + np.random.default_rng(3).normal(0, 0.004, len(days)))
    st.upsert_symbol(SymbolMeta(symbol="SPY", kind="etf", vol_index="VIX"))
    st.write_daily("SPY", pl.DataFrame({"date": days, "open": px, "high": px * 1.004, "low": px * 0.996, "close": px, "volume": [1e7] * len(days)}), provider="yahoo")
    st.rebuild_manifest("SPY")
    a = Agent(NoJobs(), st, llm_factory=lambda: None)
    a._data_check = lambda *x, **k: None
    yield a
    override_settings(data_dir=old)


def test_rileys_conversation_keeps_the_maximum_loss(ag):
    from strata.api import db
    sid = db.create_session("t")["id"]
    ag.post(sid, "Sell SPY 0DTE put credit spreads at 10:30, short strike near 20 delta, 5 points wide, hold to expiration. " + RILEY_1)
    d = ag._state(sid)[2]
    assert d is not None and d.sizing is not None and d.sizing.mode == "risk_pct" and d.sizing.basis == "max_loss"
    ag.post(sid, RILEY_2)
    ag.post(sid, "yes")  # the edit waits for a yes before it runs
    d2 = ag._state(sid)[2]
    assert d2.premium_stop_pct == 100 and d2.sizing.basis == "max_loss" and sizing_config(d2)["risk_basis"] == "max_loss"
