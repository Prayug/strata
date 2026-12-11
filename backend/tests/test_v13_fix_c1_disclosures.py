"""V13 fixes (audit findings data-time-7, study-engine-3, data-time-15): what a study's reader is told about where a session's
open/high/low come from, and about ex-dividend sessions in a gap or a change from an earlier session.

HAND-BUILT SYNTHETIC FIXTURE (not market data) for the note: five sessions, every one a gap down; 2024-03-15 is listed as
an ex-dividend date in the store's reference/corporate_actions, 2024-03-22 (not a stored session) as well.
"""
from __future__ import annotations

from datetime import date

import polars as pl
import pytest

from strata.plan import recheck, render, result, study
from strata.plan import schema as S
from tests.helpers import make_store

GAP_DOWN = {"type": "compare", "left": "gap_percent", "op": "<", "right": 0}


def _study(where, measure=None):
    return S.Study.model_validate({"symbol": "SPY", "where": where, "measure": measure or {"type": "count"}})


def test_a_plan_reading_open_high_or_low_is_told_the_two_records_differ():
    text = " ".join(render.conventions(_study([GAP_DOWN])))
    assert "from its one-minute bars when it has them, and from the daily record" in text
    touch = {"type": "touches", "level": "prev_close", "side": "at_or_below"}
    assert "The two records differ" in " ".join(render.conventions(_study([touch])))


def test_a_gap_or_a_change_from_an_earlier_session_is_told_about_dividends():
    assert "ex-dividend date" in " ".join(render.conventions(_study([GAP_DOWN])))
    change = {"type": "compare", "left": {"type": "change", "from": {"type": "period_close", "unit": "month"}, "to": "close"}, "op": ">", "right": 0}
    assert "ex-dividend date" in " ".join(render.conventions(_study([change])))


def test_a_plan_within_one_session_gets_neither_sentence():
    p = _study([{"type": "compare", "left": {"type": "price", "at": "10:00"}, "op": ">", "right": {"type": "price", "at": "11:00"}}])
    text = " ".join(render.conventions(p))
    assert "ex-dividend" not in text and "The two records differ" not in text


@pytest.fixture
def store(tmp_path):
    st = make_store(tmp_path, "SPY", settlement="physical", exercise="american")
    days = [date(2024, 3, 13), date(2024, 3, 14), date(2024, 3, 15), date(2024, 3, 18), date(2024, 3, 19)]
    closes = [101.0, 100.0, 99.0, 98.0, 97.0]  # each session opens 0.5 below its own close, so below the previous close
    st.write_daily("SPY", pl.DataFrame([{"date": d, "open": c - 0.5, "high": c + 1, "low": c - 1, "close": c, "volume": 1e6}
                                        for d, c in zip(days, closes)]))
    st.write_corporate_actions("SPY", pl.DataFrame({"ex_date": [date(2024, 3, 15), date(2024, 3, 22)], "action": ["dividend", "dividend"],
                                                    "ratio": [None, None], "amount": [1.6, 1.7]}))
    yield st
    study.clear_cache()
    recheck.clear_cache()


def test_the_result_names_how_many_selected_sessions_are_ex_dividend_dates(store):
    rec = result.run_study(_study([GAP_DOWN]), store)
    assert rec["status"] == "confirmed"
    notes = [n for n in rec["notes"] if "ex-dividend" in n]
    # sessions 1-4 gap down; session 0 has no previous close; of 1-4 only 2024-03-15 is an ex-dividend date
    assert notes == ["1 of the 4 selected sessions is an ex-dividend date of SPY: on it the change from the previous session includes "
                     "the drop of about the dividend."]


def test_no_dividend_note_without_an_ex_dividend_session_or_for_a_plan_within_one_session(store):
    p = _study([GAP_DOWN], None).model_copy(update={"period": S.Period(start=date(2024, 3, 18))})
    assert not [n for n in result.run_study(p, store)["notes"] if "ex-dividend" in n]
    green = _study([{"type": "compare", "left": "close", "op": ">", "right": "open"}])
    assert render.ex_dividend_note(green, ["2024-03-15"], store) == []
