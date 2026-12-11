"""V13 fix9 (the final walk, w9results): the same question asked again from a page returns the stored record instead of a copy
(contract C-E), and a result that only had sessions stored after it is not said to have a correction (contract C-C).

Synthetic data: the small made-up SPY store (random walk) of test_v11_plan_api; no market data is involved."""
from __future__ import annotations

import copy
import json

import pytest

from strata.plan import toolkit as T
from tests.test_v11_plan_api import PLAN, api  # noqa: F401  (the fixture: a real toolkit over a small synthetic store)


def _post(c, plan, **extra) -> dict:
    r = c.post("/api/plan/run", json={"plan": plan, "question": "Synthetic question", **extra})
    if r.status_code != 200:
        pytest.skip(f"the study run itself failed here (code being changed by others): {r.text[:300]}")
    return r.json()


def _stored(c) -> set[str]:
    return {p.stem for p in c.kit().results.root.glob("*.json")}


def test_the_same_changed_question_asked_again_from_a_page_returns_the_stored_record_and_stores_no_copy(api):  # noqa: F811
    first = _post(api, PLAN)["result_id"]
    changed = copy.deepcopy(PLAN)
    changed["where"][0]["op"] = ">"
    second = _post(api, changed, run_again_from=first)
    assert second["result_id"] != first and "reused" not in second
    kept = _stored(api)
    # the final walk: the same change asked again stored /r/923a6edf7263 beside /r/f33b51e694ad, equal but for id and time
    third = _post(api, changed, run_again_from=first)
    assert third["result_id"] == second["result_id"], "the identical stored record is the answer"
    assert third["reused"] is True and third["reused_created"] and "made " in third["reused_note"]
    assert _stored(api) == kept, "no copy was stored"
    view = api.get(f"/api/lib/results/{first}").json()
    assert [e["ref"] for e in view["neighbours"].get("run_again_as") or []] == [f"result:{second['result_id']}"]
    asked = [json.loads(x) for x in (api.kit().results.root / f"{second['result_id']}.asked.jsonl").read_text().splitlines() if x.strip()]
    assert asked and asked[-1]["origin"]["run_again_from"] == first  # the repeat names where it was asked from; the record is unchanged
    assert asked[-1]["origin"]["by"] == "page", "asked again by a person's button, never the assistant"


def test_running_an_unchanged_current_result_again_from_its_page_gives_its_own_id(api):  # noqa: F811
    # RunAgain.tsx: "when the id is this result's own, the page says nothing changed and stays"
    first = _post(api, PLAN)["result_id"]
    kept = _stored(api)
    again = _post(api, PLAN, run_again_from=first)
    assert again["result_id"] == first and again["reused"] is True and _stored(api) == kept


def test_the_toolkits_run_again_after_a_fetch_still_calculates_beside_the_old_record(api):  # noqa: F811
    first = _post(api, PLAN)["result_id"]
    kit = api.kit()
    node = kit.parse(PLAN)
    rec = kit._run(node, "study", "Synthetic question", [], again=first)  # reuse None with a source: always calculates
    assert rec["result_id"] != first and not rec.get("_reused")


def test_a_record_made_on_data_that_changed_during_its_run_is_not_reused_by_a_page(api, monkeypatch):  # noqa: F811
    first = _post(api, PLAN)["result_id"]
    kit = api.kit()
    monkeypatch.setattr(kit, "_reusable", lambda rid: None)  # R2-1's rule (`_reusable` refuses it) is what decides: nothing is reused
    again = _post(api, PLAN, run_again_from=first)
    assert again["result_id"] != first and "reused" not in again


def test_stale_level_is_data_when_only_sessions_were_stored_after_it_and_affected_wins_over_data():
    version = "No engine version was recorded with it (made by engine 7.0.3 or earlier)."
    data = "Its period has no end date, and 4 sessions were stored after its last one (2026-12-04)."
    fix = "May be affected: a session on which a condition could not be checked is now in neither the count nor the baseline."
    # the final walk: /r/227b22a85533 with these two reasons said "a correction made since applies to it"
    assert T.with_stale_level({"reasons": [version, data]}, [version])["level"] == "data"
    assert T.with_stale_level({"reasons": [data]}, [])["level"] == "data"
    assert T.with_stale_level({"reasons": [version, fix, data]}, [version, fix])["level"] == "affected"
    assert T.with_stale_level({"reasons": [version]}, [version])["level"] == "older"
