"""V13 fix4 (second pass), users r1 A12 / triage rank 13: the Discover list and a finding take their counts and the family-wise chance
figure from one source (the registry as it is now), a finding whose validation reversed its sign is never ranked above one that
kept it, and two findings that record the same configuration with the same figures are one row. Every figure here is SYNTHETIC:
the registries and findings are written by the test.
"""
from __future__ import annotations

import json

import numpy as np
import pytest

from strata.api import lab_api as A
from strata.lab import investigate as I
from strata.lab.registry import spec_hash
from strata.lab.strategy import normalise


def _spec(n: int) -> dict:
    return normalise({"symbol": "SPY", "direction": "long", "entry": {"type": "time", "at": 30 + n}, "exit": {"at": "eod"}})


def _rows(lab: I.Lab, family: str, split: str, specs: list[dict]) -> list[dict]:
    rows = [{"family": family, "team": "T", "team_registry": "T", "split": split, "status": "ok", "kind": "grid", "asset": "shares",
             "spec": s, "spec_hash": spec_hash(s), "metrics": {"mean_bp": 1.0, "trades": 120}} for s in specs]
    rng = np.random.default_rng(3)
    return lab.registry.record(rows, rng.normal(0.0001, 0.01, (len(rows), 2, 40)))  # SYNTHETIC per-session returns


def _finding(lab: I.Lab, fid: str, family: str, cls: str, dev: dict, val: dict | None, dev_mean: float, val_mean: float | None,
             trades: int = 150, **extra) -> None:
    folder = lab.root / "findings"
    folder.mkdir(parents=True, exist_ok=True)
    d = {"id": fid, "family": family, "hypothesis": f"SYNTHETIC hypothesis of {family}", "classification": cls, "classification_reasons": ["SYNTHETIC"],
         "development": {"id": dev["id"], "metrics": {"mean_bp": dev_mean, "trades": trades}},
         "validation": {"id": val["id"], "metrics": {"mean_bp": val_mean, "trades": 60}} if val else None,
         "configurations_tested_family": 1, "configurations_tested_program": 2, **extra}
    (folder / f"{fid}.json").write_text(json.dumps(d))


@pytest.fixture()
def lab(tmp_path):
    lab = I.Lab(tmp_path / "lab")
    a_dev = _rows(lab, "fam-a", "development", [_spec(1), _spec(2), _spec(3)])
    a_val = _rows(lab, "fam-a", "validation", [_spec(1)])
    a_dev_again = _rows(lab, "fam-a", "development", [_spec(1)])  # the same configuration evaluated again: a second id
    b_dev = _rows(lab, "fam-b", "development", [_spec(4)])
    b_val = _rows(lab, "fam-b", "validation", [_spec(4)])
    c_dev = _rows(lab, "fam-c", "development", [_spec(5)])
    c_val = _rows(lab, "fam-c", "validation", [_spec(5)])
    # an Inconclusive finding that reversed in validation, with a large development mean: the old order put it first
    _finding(lab, "fam-b-rev", "fam-b", "Inconclusive", b_dev[0], b_val[0], 29.4, -14.3)
    # a Rejected finding that kept its sign
    _finding(lab, "fam-c-kept", "fam-c", "Rejected", c_dev[0], c_val[0], 3.0, 1.0)
    # a candidate's finding and its family's finding: the same configuration on each split, the same class and figures
    _finding(lab, "cand-a", "fam-a", "Inconclusive", a_dev[0], a_val[0], 5.0, 2.0)
    _finding(lab, "fam-a-a", "fam-a", "Inconclusive", a_dev_again[0], a_val[0], 5.0, 2.0)
    return lab


def test_a_finding_reversed_in_validation_is_never_ranked_above_one_that_kept_its_sign(lab):
    rows = A.listing(lab)["findings"]
    ids = [r["id"] for r in rows]
    assert ids.index("fam-c-kept") < ids.index("fam-b-rev")  # a Rejected row that kept its sign comes before the reversed Inconclusive
    assert rows[-1]["id"] == "fam-b-rev" and rows[-1]["reversed_in_validation"] is True
    assert not any(r["reversed_in_validation"] for r in rows[:-1])


def test_findings_recording_the_same_configuration_and_figures_are_one_row_naming_the_other(lab):
    out = A.listing(lab)
    assert out["total"] == 3 and out["total_recorded"] == 4 and out["merged"] == 1
    row = next(r for r in out["findings"] if r["family"] == "fam-a")
    assert {row["id"], *row["also_recorded_as"]} == {"cand-a", "fam-a-a"}
    s = A.summary(lab)
    assert s["findings"] == 3 and s["findings_recorded"] == 4 and sum(s["by_class"].values()) == 3


def test_list_rows_count_the_registry_now_and_keep_what_the_finding_recorded_as_written_then(lab):
    out = A.listing(lab)
    row = next(r for r in out["findings"] if r["family"] == "fam-a")
    assert row["trials_family"] == lab.registry.trials("fam-a") == 3  # distinct configurations, the headline's source
    assert row["trials_program"] == out["trials_program"] == lab.registry.trials() == 5
    assert row["trials_family_when_written"] == 1 and row["trials_program_when_written"] == 2


def test_a_finding_carries_the_family_wise_figure_over_the_registry_now_beside_its_counts(lab):
    full = A.finding_full(lab, "cand-a")
    fw = full["search"]["family_wise_now"]
    assert fw["configurations"] == full["search"]["family_now"] == 3
    assert fw["trials"] == 4  # every development evaluation of the family, the repeated one included
    assert 0.0 <= fw["spa_p"] <= 1.0 and 0.0 <= fw["own_p"] <= 1.0 and fw["level"] == 0.05
    assert full["reversed_in_validation"] is False and A.finding_full(lab, "fam-b-rev")["reversed_in_validation"] is True


def test_a_route_reads_the_merged_and_reordered_list(monkeypatch, lab):
    from fastapi.testclient import TestClient
    from strata.api.app import app
    monkeypatch.setattr(A, "_lab", lambda: lab)
    out = TestClient(app).get("/api/lab/findings", params={"limit": 2}).json()
    assert out["total"] == 3 and len(out["findings"]) == 2 and "fam-b-rev" not in [r["id"] for r in out["findings"]]


def test_a_lab_id_says_where_its_page_is_and_an_unknown_id_is_a_404(monkeypatch, lab):
    from fastapi.testclient import TestClient
    from strata.api.app import app
    monkeypatch.setattr(A, "_lab", lambda: lab)
    c = TestClient(app)
    assert c.get("/api/lab/page-of/cand-a").json()["page"] == "/discover?finding=cand-a"
    dev_id = json.loads((lab.root / "findings" / "fam-c-kept.json").read_text())["development"]["id"]
    ev = c.get(f"/api/lab/page-of/{dev_id}").json()
    assert ev["kind"] == "evaluation" and ev["finding"] == "fam-c-kept" and ev["page"] == "/discover?finding=fam-c-kept"
    assert c.get("/api/lab/page-of/0123456789ab").status_code == 404  # a result id is not the lab's
    assert c.get("/api/lab/page-of/..%2F..%2Fetc").status_code == 404
