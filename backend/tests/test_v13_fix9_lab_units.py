"""V13 fix9 (the final walk on a copy of the owner's data, /discover): the rerun route takes a merged record's evaluation ids
("team/e0001711"), a read-only record runs and records nothing, an options finding's figures are dollars from its own backtest
(never labelled basis points), a validation that was attempted and refused says so with its reason, every list row carries its
unit (contract C-A), and the summary says what the owner can do about a read-only record (contract C-B). The labs here are built
on SYNTHETIC bars or from hand-written registry rows; no figure describes a market."""
from __future__ import annotations

import json
import shutil
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from strata.api import lab_api
from strata.lab import investigate as I
from strata.lab import tools as T
from tests.test_v13_lab_app_investigation import GAP, GAP_GRID, ORB, ORB_GRID, WORDS, synthetic_data


def _client(monkeypatch, lab) -> TestClient:
    monkeypatch.setattr(lab_api, "_lab", lambda: lab)
    lab_api._CACHE.clear()
    app = FastAPI()
    app.include_router(lab_api.router)
    return TestClient(app)


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    lab = I.Lab(tmp_path_factory.mktemp("fix9") / "lab", data=synthetic_data())
    inv = T.call(lab, "lab_start", {"question": "Find intraday strategies for SPY", "title": "synthetic fix9 test"})["investigation"]
    g = T.call(lab, "lab_run_family", {"investigation": inv, "name": "gap-down", "base": GAP, "grid": GAP_GRID, **WORDS})
    T.call(lab, "lab_run_family", {"investigation": inv, "name": "orb", "base": ORB, "grid": ORB_GRID, **WORDS})
    T.call(lab, "lab_validate", {"investigation": inv, "family": "gap-down", "spec": g["centre"]["spec"]})
    T.call(lab, "lab_conclude", {"investigation": inv})
    lab.inv = inv
    return lab


def _read_only_copy(lab, tmp_path) -> I.Lab:
    root = tmp_path / "merged" / "lab"
    shutil.copytree(lab.root, root)
    ro = I.Lab(root, data=synthetic_data())
    # a merged program record is read-only because `program.json` exists (Lab.read_only); its registry lines are then read in the
    # merged format, which this synthetic registry is not, so the same answer is given here for this copy only
    ro.read_only = lambda: "this copy's lab record is a merged program record: it can be read but not added to (synthetic test)"
    return ro


def test_the_rerun_route_takes_an_evaluation_id_that_carries_its_team(monkeypatch, lab):
    # before the fix the route could not match "team/e0000001" and answered 405 Method Not Allowed, which the page showed as a failed
    # reproduction; now the id reaches the lab, which says it holds no such evaluation
    c = _client(monkeypatch, lab)
    r = c.post("/api/lab/rerun/A2-timeofday%2Fe0001711")
    assert r.status_code == 404, r.text
    assert "A2-timeofday/e0001711" in r.json()["detail"]


def test_a_rerun_on_a_read_only_record_is_refused_before_anything_is_evaluated_or_recorded(monkeypatch, lab, tmp_path):
    ro = _read_only_copy(lab, tmp_path)
    c = _client(monkeypatch, ro)
    fid = f"{lab.inv}-gap-down"
    f = c.get(f"/api/lab/findings/{fid}").json()
    assert f["rerun"] == {"available": False, "reason": "read_only", "detail": ro.read_only()}
    before = ro.registry.count()
    eid = next(s["evaluation"] for s in f["splits"] if s["split"] == "development")
    r = c.post(f"/api/lab/rerun/{eid}")
    assert r.status_code == 409 and "Not run again" in r.json()["detail"]
    assert I.Lab(ro.root, data=synthetic_data()).registry.count() == before
    with pytest.raises(I.LabError, match="Not run again"):
        I.rerun(ro, eid)  # the lab's own function refuses too, whoever calls it


def test_a_writable_record_offers_the_rerun(monkeypatch, lab):
    f = _client(monkeypatch, lab).get(f"/api/lab/findings/{lab.inv}-gap-down").json()
    assert f["rerun"]["available"] is True and f["read_only"] is None and f["unit"] == "bp"


def test_the_summary_says_what_the_owner_can_do_about_a_read_only_record(monkeypatch, lab, tmp_path):
    ro = _read_only_copy(lab, tmp_path)
    s = _client(monkeypatch, ro).get("/api/lab/summary").json()
    assert s["read_only"] and "quit Strata" in s["read_only_help"] and str(ro.root) in s["read_only_help"]
    assert "no longer shown" in s["read_only_help"]
    assert _client(monkeypatch, lab).get("/api/lab/summary").json()["read_only_help"] is None


def test_every_list_row_carries_its_unit_its_means_and_the_state_of_its_validation(monkeypatch, lab):
    rows = _client(monkeypatch, lab).get("/api/lab/findings").json()["findings"]
    assert rows
    for r in rows:
        assert r["unit"] == "bp" and r["dev_mean"] == r["dev_mean_bp"] and r["val_mean"] == r["val_mean_bp"]
        assert r["validation"] == ("ok" if r["val_trades"] is not None else "none") and r["validation_reason"] is None


# ----------------------------------------------------------------------------- an options evaluation, from hand-written rows
FIG = {"average_pnl": 30.4169, "average_pnl_interval_95": [11.8158, 49.018], "p_value": 0.00149, "win_rate_percent": 71.111, "profit_factor": 1.869,
       "worst_pnl": -480.82, "max_drawdown_dollars": 865.71, "trades": 180}
OPT_ROW = {"id": "E2-options-structures/e0000187", "split": "development", "asset": "options", "status": "ok", "family": "E2/F8", "spec_hash": "a6",
           "spec": {"kind": "options_plan", "plan": {}}, "period": {"start": "2024-01-18", "end": "2024-12-31"}, "data_fingerprint": None,
           "metrics": {"figures": FIG, "net_usd": 5475.05, "trades": 180, "headline": "synthetic"}}


class _Reg:
    def __init__(self, rows):
        self._rows = {r["id"]: r for r in rows}

    def vector(self, row):
        v = np.zeros(241)
        v[:180] = 5475.05 / 180  # dollars per session (synthetic), the same in both rows as strata.lab.options records it
        return np.stack([v, v])

    def get(self, eid):
        return self._rows[eid]

    def rows(self, family=None, split=None):
        return [r for r in self._rows.values() if (family is None or r.get("family") == family) and (split is None or r.get("split") == split)]


def test_an_options_split_is_in_dollars_from_its_own_backtest_and_never_labelled_basis_points():
    # before the fix the page received the session bootstrap of the dollar vector under ci_bp ("+7.24 to +38.06 bp") and no mean
    lab = SimpleNamespace(registry=_Reg([OPT_ROW]), calendar=lambda *a: None)
    s = lab_api._split_figures(lab, OPT_ROW)
    assert s["unit"] == "usd" and s["mean"] == pytest.approx(30.4169) and s["ci"] == [11.8158, 49.018]
    assert s["p_value"] == 0.00149 and s["p_kind"] == "two_sided_t" and s["worst"] == -480.82 and s["worst_kind"] == "trade"
    assert s["ci_bp"] is None and s["mean_bp"] is None and s["excess_ci_bp"] is None and s["mean_bp_2x"] is None
    assert s["mean_2x"] is None and s["excess_mean"] is None  # no drift or cost-stress figure in an options record: none is shown
    assert s["first"] == "2024-01-18" and s["sessions"] == 241 and s["net_total"] == 5475.05
    c = lab_api._cumulative(SimpleNamespace(registry=_Reg([OPT_ROW]), calendar=lambda *a: None), OPT_ROW)
    assert c["unit"] == "usd" and c["y_bp"] is None and c["y"][-1] == pytest.approx(5475.05)
    assert lab_api.unit_of({"rules": {"kind": "options_plan"}}) == "usd" and lab_api.unit_of({"rules": {"kind": "intraday"}}) == "bp"


def test_a_validation_that_was_attempted_and_refused_is_said_with_its_reason():
    dev = {"id": "B2/e1", "split": "development", "status": "ok", "family": "B2-band", "spec_hash": "h1"}
    failed = {"id": "B2/e2", "split": "validation", "status": "failed", "family": "B2-band", "spec_hash": "h1",
              "error": "ProtocolError: The custom signal 'b2' changed its entries when bars after the decision were replaced: it reads the future ({'perturbed_sessions': 602})"}
    other = {"id": "B2/e3", "split": "validation", "status": "failed", "family": "B2-band", "spec_hash": "h2", "error": "x"}
    reg = _Reg([dev, failed, other])
    state, why = lab_api.validation_state(reg, {"family": "B2-band", "development": {"id": "B2/e1"}})
    assert state == "refused" and why == "The custom signal 'b2' changed its entries when bars after the decision were replaced: it reads the future"
    assert lab_api.validation_state(_Reg([dev, other]), {"family": "B2-band", "development": {"id": "B2/e1"}}) == ("none", None)
    assert lab_api.validation_state(reg, {"family": "B2-band", "development": {"id": "B2/e1"}, "validation": {"id": "B2/e9"}}) == ("ok", None)
