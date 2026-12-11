"""What the /discover page needs from the lab's routes (strata.api.lab_api), over an investigation run on SYNTHETIC bars: each split's
figures side by side with their intervals, the validated count and the investigation limits in the summary, the reason of each
class in the list, a research team's finding (which names no candidate) whose holdout can still be spent by the user, and a grid
axis that names nothing in the base refused in words before anything is recorded."""
from __future__ import annotations

import json

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from strata.api import lab_api
from strata.lab import investigate as I
from strata.lab import stats as LS
from strata.lab import tools as T
from tests.test_v13_lab_app_investigation import GAP, GAP_GRID, ORB, ORB_GRID, WORDS, synthetic_data


def _client(monkeypatch, lab) -> TestClient:
    monkeypatch.setattr(lab_api, "_lab", lambda: lab)
    app = FastAPI()
    app.include_router(lab_api.router)
    return TestClient(app)


@pytest.fixture()
def lab(tmp_path):
    lab = I.Lab(tmp_path / "lab", data=synthetic_data())
    inv = T.call(lab, "lab_start", {"question": "Find intraday strategies for SPY", "title": "synthetic page test"})["investigation"]
    g = T.call(lab, "lab_run_family", {"investigation": inv, "name": "gap-down", "base": GAP, "grid": GAP_GRID, **WORDS})
    T.call(lab, "lab_run_family", {"investigation": inv, "name": "orb", "base": ORB, "grid": ORB_GRID, **WORDS})
    T.call(lab, "lab_validate", {"investigation": inv, "family": "gap-down", "spec": g["centre"]["spec"]})
    T.call(lab, "lab_conclude", {"investigation": inv})
    lab.inv = inv
    return lab


def test_a_finding_gives_each_split_side_by_side_with_its_interval_excess_and_costs(monkeypatch, lab):
    out = _client(monkeypatch, lab).get(f"/api/lab/findings/{lab.inv}-gap-down").json()
    sp = {s["split"]: s for s in out["splits"]}
    assert set(sp) == {"development", "validation"}
    dev, val = sp["development"], sp["validation"]
    rec = out["record"]
    assert dev["evaluation"] == rec["development"]["id"] and val["evaluation"] == rec["validation"]["id"]
    assert dev["mean_bp"] == pytest.approx(rec["development"]["metrics"]["mean_bp"]) and dev["trades"] == rec["development"]["metrics"]["trades"]
    assert dev["ci_bp"] == pytest.approx(rec["uncertainty"]["development_ci_bp"])  # the full evaluation's own interval
    assert dev["placebo"] and dev["placebo"]["draws"] == 1000
    # validation was a quick evaluation: its interval is the protocol's bootstrap of the stored vector (seed 7, 10,000 draws)
    want = LS.bootstrap_mean(np.asarray(lab.registry.vector(lab.registry.get(val["evaluation"]))[0], float))
    assert val["ci_bp"] == pytest.approx(want["ci"]) and val["p_one_sided"] == pytest.approx(want["p_one_sided"])
    for s in (dev, val):
        assert s["mean_bp_2x"] < s["mean_bp"] and s["mean_bp_4x"] < s["mean_bp_2x"] and s["excess_ci_bp"][0] <= s["excess_ci_bp"][1]
        assert s["first"] <= s["last"] and s["sessions"] > 0
    assert dev["last"] < val["first"]
    assert out["holdout"]["candidate"] == rec["candidate"]


def test_the_summary_counts_validated_candidates_and_states_the_investigation_limits(monkeypatch, lab, tmp_path):
    s = _client(monkeypatch, lab).get("/api/lab/summary").json()
    assert s["candidates"] == 1 and s["validated"] == 1 and s["holdouts_spent"] == 0
    assert s["investigation_limits"]["defaults"] == I.DEFAULTS and s["investigation_limits"]["hard_caps"]["configurations"] == I.HARD_CAPS["configurations"]
    empty = _client(monkeypatch, I.Lab(tmp_path / "none" / "lab", data=lambda: pytest.fail("loaded data"))).get("/api/lab/summary").json()
    assert empty["validated"] == 0 and empty["findings"] == 0 and empty["investigation_limits"]["max_grid"] == I.MAX_GRID
    assert not (tmp_path / "none").exists()


def test_the_list_carries_why_each_finding_has_its_class(monkeypatch, lab):
    out = _client(monkeypatch, lab).get("/api/lab/findings").json()
    for f in out["findings"]:
        d = json.loads((lab.root / "findings" / f"{f['id']}.json").read_text())
        assert f["reasons"] == d["classification_reasons"] and f["symbol"] == "SPY"


def test_a_team_finding_that_names_no_candidate_can_still_have_its_holdout_spent_once(monkeypatch, lab):
    # a research team's finding (python -m strata.lab write-finding) has no "candidate" field: the candidate is found in the registry
    fid = f"{lab.inv}-gap-down"
    p = lab.root / "findings" / f"{fid}.json"
    d = json.loads(p.read_text())
    cand = d.pop("candidate")
    p.write_text(json.dumps(d))
    c = _client(monkeypatch, lab)
    out = c.get(f"/api/lab/findings/{fid}").json()
    assert out["holdout"]["available"] is True and out["holdout"]["candidate"] == cand
    assert c.post(f"/api/lab/findings/{fid}/holdout", json={"confirm": "yes"}).status_code == 422
    r = c.post(f"/api/lab/findings/{fid}/holdout", json={"confirm": I.CONFIRM})
    assert r.status_code == 200 and r.json()["candidate"] == cand
    again = c.get(f"/api/lab/findings/{fid}").json()
    assert again["holdout"]["available"] is False and {s["split"] for s in again["splits"]} == {"development", "validation", "holdout"}
    assert c.post(f"/api/lab/findings/{fid}/holdout", json={"confirm": I.CONFIRM}).status_code == 409
    assert c.get("/api/lab/summary").json()["holdouts_spent"] == 1


def test_a_grid_axis_that_names_nothing_in_the_base_is_refused_in_words_and_records_nothing(lab):
    inv = T.call(lab, "lab_start", {"question": "q", "title": "axis check"})["investigation"]
    before = lab.registry.count()
    base = {**GAP, "exit": {"at": GAP["exit"]["at"]}}  # no stop in the base
    out = T.call(lab, "lab_run_family", {"investigation": inv, "name": "no-stop", "base": base, "grid": {"exit.stop.value": [0.3, 0.6]}, **WORDS})
    assert out["error"]["kind"] == "invalid_spec" and "exit.stop.value" in out["error"]["message"]
    assert lab.registry.count() == before and I.state(lab, inv)["families"] == {}
