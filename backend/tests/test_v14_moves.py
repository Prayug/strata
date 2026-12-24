"""V14: how far the price went on each day of a study, beside what the study counted on that day (strata.plan.moves).

On the fixture store, where every price is a formula: session i opens at 100 + i, stands 1 below at noon when i is a multiple of 3 and 1
above otherwise, and closes 2 above the open when i is even and 2 below otherwise."""
from __future__ import annotations

import polars as pl
import pytest
from fastapi import HTTPException

from strata.plan import moves as M
from strata.plan.toolkit import Toolkit
from strata.plan.worker import Inline
from tests import v11_fixture as F

NOON = {"type": "price", "at": "12:01"}   # the bar from 12:00 ends then
UP, DOWN = F.CMP(NOON, ">", "open"), F.CMP(NOON, "<", "open")
REST_UP, REST_DOWN = F.CMP("close", ">", NOON), F.CMP("close", "<", NOON)
FOLLOW = {"kind": "study", "symbol": "SPY", "where": [F.CMP(NOON, "!=", "open")],
          "measure": {"type": "frequency", "outcome": {"type": "any", "of": [{"type": "all", "of": [UP, REST_UP]}, {"type": "all", "of": [DOWN, REST_DOWN]}]}},
          "groups": [{"label": "Follow the morning"}, {"label": "Always guess up", "measure": {"type": "frequency", "outcome": REST_UP}}]}


def _kit(folder, store) -> Toolkit:
    return Toolkit(store=store, results=folder / "plan_results", runner=Inline(store.root), db_path=folder / "app.db", runs_dir=folder / "results")


@pytest.fixture(scope="module")
def ran(tmp_path_factory):
    folder = tmp_path_factory.mktemp("moves")
    store = F.build(folder)
    kit = _kit(folder, store)
    rid = kit.tool_run_study(FOLLOW, question="follow the morning")["result_id"]
    rec = kit.results.load(rid)
    assert rec["status"] == "confirmed", rec
    return folder, store, kit, rec


def test_each_day_has_the_two_moves_the_question_is_about(ran):
    _, _, kit, rec = ran
    got = M.moves(rec, kit)
    assert got["why"] is None and got["columns"] == ["Open to 12:01", "12:01 to close"]
    days = [d.isoformat() for d in F.sessions()]
    assert sorted(got["rows"]) == days
    for i in (0, 1, 2, 3, 38, 39):
        f = F.figures(i)
        assert got["rows"][days[i]] == [pytest.approx(100 * (f["noon"] / f["open"] - 1), abs=1e-4), pytest.approx(100 * (f["close"] / f["noon"] - 1), abs=1e-4)], i
    assert got["rows"][days[0]] == [-1.0, pytest.approx(100 * 3 / 99, abs=1e-4)]     # 100 at the open, 99 at noon, 102 at the close


def test_the_days_of_each_group_are_the_ones_the_figures_count(ran):
    _, _, kit, rec = ran
    follow, always = M.moves(rec, kit)["groups"]
    days = [d.isoformat() for d in F.sessions()]
    # following is right when the close lies further the same way: up at noon and an even day (+2), or down at noon and an odd one (-2)
    right = [d for i, d in enumerate(days) if (i % 3 != 0) == (i % 2 == 0)]
    assert (follow["label"], follow["hit"]) == ("Follow the morning", right) and sorted(follow["hit"] + follow["miss"]) == days
    assert always["hit"] == [d for i, d in enumerate(days) if i % 2 == 0]
    assert follow["years"] == [{"year": 2024, "k": len(right), "n": 40}] and follow["unknown"] == []


def test_the_moments_come_in_the_order_of_the_clock_and_at_most_three_stretches():
    at = lambda t, day=0: {"type": "price", "at": {"clock": t}, "day": day}  # noqa: E731
    close, open_ = {"type": "close"}, {"type": "open"}
    plan = {"measure": {"outcome": F.CMP({"type": "close", "day": 1}, ">", close)}, "where": [F.CMP(at("10:00"), ">", open_), F.CMP(at("15:00"), ">", at("10:00")), F.CMP(open_, ">", {"type": "close", "day": -1})]}
    assert [c["label"] for c in M.columns(plan)] == ["10:00 to 15:00", "15:00 to close", "Close to next close"]
    assert M.columns({"measure": {"outcome": F.CMP(close, ">", 100)}}) == [] and M.columns(None) == []


def test_prices_that_changed_since_are_not_shown_beside_the_old_outcomes(ran):
    folder, store, kit, rec = ran
    d = F.sessions()[0]
    old = M.moves(rec, kit)
    store.write_daily("SPY", pl.DataFrame([{"date": d, "open": 100.0, "high": 103.0, "low": 98.0, "close": 98.5, "volume": 1e6}]))
    fresh = M.moves(rec, _kit(folder, store))
    assert fresh["rows"] == {} and fresh["columns"] == [] and "stored prices have changed" in fresh["why"]
    assert fresh["groups"] == old["groups"]     # what was counted stays readable


def test_what_stands_in_the_way_is_said_and_not_called_a_failure_of_the_server(ran, monkeypatch):
    """The engine's files changed after it started: asking again cannot help, so the sentence that says what to do reaches the page."""
    from strata.api import lib_api, plan_api
    from strata.plan import library as L
    from strata.plan.worker import JobError
    _, _, kit, rec = ran
    monkeypatch.setattr(L, "_cached", lambda rid: (rec, {}))
    monkeypatch.setattr(M.AF, "same_data", lambda rec, store: True)   # (an earlier test has changed a stored price)
    monkeypatch.setattr(kit, "_evidence", lambda ev: (_ for _ in ()).throw(JobError("code_changed", "Strata's files changed after its engine started. Restart Strata.")))
    monkeypatch.setattr(plan_api, "_kit", lambda: kit)
    with pytest.raises(HTTPException) as e:
        lib_api.lib_moves(rec["result_id"])
    assert e.value.status_code == 409 and "Restart Strata" in e.value.detail
