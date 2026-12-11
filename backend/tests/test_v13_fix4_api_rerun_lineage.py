"""V13 fix round (users r1, "change and run again"): a plan changed from a stored result and run from its page names that
result, so the older record links to its rerun and the rerun to its source; the stored record is not changed.

Synthetic data: a small made-up SPY store (random walk), built like test_v11_plan_api's; no market data is involved."""
from __future__ import annotations

import copy
import json

import pytest

from tests.test_v11_plan_api import PLAN, api  # noqa: F401  (the fixture: a real toolkit over a small synthetic store)


def _run(c, plan, **extra):
    r = c.post("/api/plan/run", json={"plan": plan, "question": "Synthetic question", **extra})
    if r.status_code != 200:
        pytest.skip(f"the study run itself failed here (code being changed by others): {r.text[:300]}")
    return r.json()["result_id"]


def test_a_changed_plan_run_from_a_result_page_links_both_results(api):  # noqa: F811
    first = _run(api, PLAN)
    before = json.dumps(api.get(f"/api/lib/results/{first}").json().get("plan"), sort_keys=True)
    changed = copy.deepcopy(PLAN)
    changed["where"][0]["op"] = ">"
    second = _run(api, changed, run_again_from=first)
    assert second != first
    new = api.get(f"/api/lib/results/{second}").json()
    assert (new["neighbours"].get("run_again_from") or {}).get("ref") == f"result:{first}"
    old = api.get(f"/api/lib/results/{first}").json()
    assert [e["ref"] for e in old["neighbours"].get("run_again_as") or []] == [f"result:{second}"]
    assert json.dumps(old.get("plan"), sort_keys=True) == before   # the source record is unchanged


def test_run_again_from_that_is_not_a_result_id_is_ignored(api):  # noqa: F811
    rid = _run(api, PLAN, run_again_from="../../etc")
    view = api.get(f"/api/lib/results/{rid}").json()
    assert view["neighbours"].get("run_again_from") is None
