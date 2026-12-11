"""The lab's routes (strata.api.lab_api) on a router mounted here, over an investigation run on SYNTHETIC bars: read-only
routes answer an empty lab without creating it, a finding comes with the data of its charts (at most 500 points), the
holdout needs the explicit confirmation and is spent once, and a rerun says whether every figure reproduced."""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from strata.api import lab_api
from strata.lab import investigate as I
from strata.lab import tools as T
from tests.test_v13_lab_app_investigation import GAP, GAP_GRID, ORB, ORB_GRID, WORDS, synthetic_data


def _client(monkeypatch, lab) -> TestClient:
    monkeypatch.setattr(lab_api, "_lab", lambda: lab)
    app = FastAPI()
    app.include_router(lab_api.router)
    return TestClient(app)


@pytest.fixture(scope="module")
def lab(tmp_path_factory):
    lab = I.Lab(tmp_path_factory.mktemp("api") / "lab", data=synthetic_data())
    inv = T.call(lab, "lab_start", {"question": "Find intraday strategies for SPY", "title": "synthetic api test"})["investigation"]
    g = T.call(lab, "lab_run_family", {"investigation": inv, "name": "gap-down", "base": GAP, "grid": GAP_GRID, **WORDS})
    T.call(lab, "lab_run_family", {"investigation": inv, "name": "orb", "base": ORB, "grid": ORB_GRID, **WORDS})
    T.call(lab, "lab_validate", {"investigation": inv, "family": "gap-down", "spec": g["centre"]["spec"]})
    T.call(lab, "lab_conclude", {"investigation": inv})
    lab.inv = inv
    return lab


def test_read_only_routes_answer_an_empty_lab_with_empty_lists_and_create_nothing(monkeypatch, tmp_path):
    empty = I.Lab(tmp_path / "nothing" / "lab", data=lambda: pytest.fail("a read-only route loaded market data"))
    c = _client(monkeypatch, empty)
    assert c.get("/api/lab/findings").json() == {"findings": [], "total": 0, "trials_program": 0, "rows_program": 0}
    assert c.get("/api/lab/investigations").json() == {"investigations": []}
    s = c.get("/api/lab/summary").json()
    assert s["configurations"] == 0 and s["families"] == 0 and s["by_class"]["Rejected"] == 0
    assert c.get("/api/lab/findings/abc").status_code == 404
    assert c.get("/api/lab/investigations/i20990101-abcdef").status_code == 404
    assert not (tmp_path / "nothing").exists()


def test_findings_list_with_class_counts_and_headline_figures(monkeypatch, lab):
    c = _client(monkeypatch, lab)
    out = c.get("/api/lab/findings").json()
    # trials are distinct configurations, rows every evaluation (lab tools, V13 fix4)
    assert out["total"] == 2 and out["trials_program"] == lab.registry.trials() and out["rows_program"] == lab.registry.count()
    top = out["findings"][0]
    assert top["id"] == f"{lab.inv}-gap-down" and top["class"] == "Promising but unvalidated" and top["synthetic_data"] is True
    assert top["dev_trades"] > 100 and top["val_mean_bp"] is not None and top["investigation"] == lab.inv
    only = c.get("/api/lab/findings", params={"class": top["class"]}).json()
    assert [f["id"] for f in only["findings"]] == [top["id"]]
    assert c.get("/api/lab/findings", params={"class": "Guaranteed profit"}).status_code == 422


def test_a_finding_comes_with_its_charts_bounded_to_500_points(monkeypatch, lab):
    c = _client(monkeypatch, lab)
    out = c.get(f"/api/lab/findings/{lab.inv}-gap-down").json()
    ch = out["charts"]
    assert {b["split"] for b in ch["per_year"]} == {"development", "validation"}
    cum = {x["split"]: x for x in ch["cumulative"]}
    assert set(cum) == {"development", "validation"}
    for x in cum.values():
        assert len(x["y_bp"]) == len(x["x"]) <= 500 and x["x_kind"] == "date"
    assert cum["validation"]["sessions"] > 500 and len(cum["validation"]["y_bp"]) == 500
    hm = ch["heatmap"]
    assert {hm["x"], hm["y"]} == {"filters.0.max", "exit.at"} and len(hm["z"]) == 5 and len(hm["z"][0]) == 5
    assert all(v is not None for row in hm["z"] for v in row) and hm["marked"]
    assert ch["cost_stress"]["positive_at_2x"] is True
    assert out["holdout"]["available"] is True and out["holdout"]["confirm"] == I.CONFIRM
    assert out["record"]["hypothesis"] == WORDS["hypothesis"]


def test_investigations_and_summary(monkeypatch, lab):
    c = _client(monkeypatch, lab)
    lst = c.get("/api/lab/investigations").json()["investigations"]
    assert [x["id"] for x in lst] == [lab.inv] and lst[0]["concluded"] is True and lst[0]["families"] == 2
    one = c.get(f"/api/lab/investigations/{lab.inv}").json()
    assert one["record"]["intact"] and "Tried and judged" in one["conclusion"]["summary"] and len(one["families"]) == 2
    s = c.get("/api/lab/summary").json()
    # "configurations" is the number of distinct things tried; "rows" is every recorded evaluation (one configuration evaluated
    # on development and on validation is two rows). The summary used to report rows under the name configurations.
    assert s["configurations"] == lab.registry.trials() and s["rows"] == lab.registry.count() and s["rows"] >= s["configurations"]
    assert s["candidates"] == 1 and s["findings"] == 2 and s["investigations"] == 1


def test_an_investigation_counts_its_evaluations_and_its_distinct_configurations_apart(monkeypatch, lab):
    # users r1 #89: "1 family, 2 configurations" for one configuration evaluated on development and on validation
    c = _client(monkeypatch, lab)
    row = c.get("/api/lab/investigations").json()["investigations"][0]
    rows = lab.registry.rows(team=I.team_of(lab.inv))
    assert row["evaluations"] == row["configurations_used"] == len(rows)
    assert row["configurations"] == len({r["spec_hash"] for r in rows}) < row["evaluations"]  # the validated centre is one configuration, two rows
    one = c.get(f"/api/lab/investigations/{lab.inv}").json()
    assert one["evaluated"] == {"evaluations": row["evaluations"], "configurations": row["configurations"]}


def test_rerun_reports_whether_every_figure_reproduced(monkeypatch, lab):
    c = _client(monkeypatch, lab)
    dev_id = c.get(f"/api/lab/findings/{lab.inv}-gap-down").json()["record"]["development"]["id"]
    out = c.post(f"/api/lab/rerun/{dev_id}").json()
    assert out["reproduced"] is True and out["figures_identical"] and out["vectors_identical"]
    assert c.post("/api/lab/rerun/e9999999").status_code == 404


def test_the_holdout_route_needs_the_confirmation_and_spends_once(monkeypatch, lab):
    c = _client(monkeypatch, lab)
    url = f"/api/lab/findings/{lab.inv}-gap-down/holdout"
    assert c.post(url, json={}).status_code == 422
    assert c.post(url, json={"confirm": "yes"}).status_code == 422
    assert not [a for a in lab.registry.accesses() if a["split"] == "holdout"]
    r = c.post(url, json={"confirm": I.CONFIRM})
    assert r.status_code == 200 and r.json()["holdout"]["split"] == "holdout"
    again = c.post(url, json={"confirm": I.CONFIRM})
    assert again.status_code == 409
    after = c.get(f"/api/lab/findings/{lab.inv}-gap-down").json()
    assert after["holdout"]["available"] is False and {b["split"] for b in after["charts"]["per_year"]} == {"development", "validation", "holdout"}
    assert c.get("/api/lab/summary").json()["holdouts_spent"] == 1
    assert c.post(f"/api/lab/findings/{lab.inv}-orb/holdout", json={"confirm": I.CONFIRM}).status_code == 409
    hid = after["record"]["holdout"]["id"]
    assert c.post(f"/api/lab/rerun/{hid}").status_code == 409  # a holdout is never run again


def test_the_registration_patch_serves_the_lab_tools_through_the_toolkits_own_call(monkeypatch, tmp_path):
    """The patch proposed for plan/toolkit.py, applied at run time: LAB_TOOLS appended to TOOLS and one tool_ method each."""
    from strata.plan import toolkit as TK
    monkeypatch.setattr(TK, "TOOLS", TK.TOOLS + T.LAB_TOOLS)
    for n in T.FUNCTIONS:
        monkeypatch.setattr(TK.Toolkit, f"tool_{n}", T.toolkit_method(n), raising=False)
    from strata.data.store import MarketStore
    tk = TK.Toolkit(store=MarketStore(tmp_path / "market"), results=tmp_path / "plan_results", db_path=tmp_path / "none.db", runs_dir=tmp_path / "runs")
    tk._lab = I.Lab(tmp_path / "lab", data=synthetic_data(start="2021-01-04", end="2022-06-30"))
    assert tk.call("lab_guide", {})["words"] < 1200
    assert tk.call("lab_start", {"question": "q"})["error"]["kind"] == "invalid_arguments"
    inv = tk.call("lab_start", {"question": "q", "title": "t"})["investigation"]
    r = tk.call("lab_run_family", {"investigation": inv, "name": "f", "base": GAP, "grid": {"exit.at": ["10:00", "10:30", "11:00"]}, **WORDS})
    assert r["configurations"] == 3
    assert tk.call("lab_run_family", {"investigation": inv, "name": "f", "base": GAP, "grid": {"exit.at": ["10:00"]}, **WORDS})["error"]["kind"] == "refused"
    assert tk.call("lab_findings", {"class": "Rejected"})["findings"] == []
    assert tk.call("lab_holdout", {})["error"]["kind"] == "unknown_tool"


def test_a_finding_states_the_registrys_counts_now_beside_the_ones_it_recorded(monkeypatch, lab):
    """V13 fix4: a page showed 2,903 on a finding and 2,960 on the headline, both true at different times; the route gives both."""
    c = _client(monkeypatch, lab)
    out = c.get(f"/api/lab/findings/{lab.inv}-gap-down").json()
    s = out["search"]
    assert s["program_now"] == lab.registry.trials() and s["family_now"] == lab.registry.trials(out["record"]["family"])
    assert s["family_when_written"] == out["record"]["configurations_tested_family"]
    assert out["pair"] is None and out["charts"]["heatmap"] is not None and out["charts"]["heatmap_missing"] is None
