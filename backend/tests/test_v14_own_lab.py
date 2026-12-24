"""V14: a research record of the owner's own beside a closed one (strata.own_lab). The lab's record can be a merged one that is read and never written: until now
the page refused every question on it. New research goes into `<data>/lab-own`, the closed folder stays byte for byte, and whatever the protocol counts is counted
over both: rules tried, candidates, the final test years. Everything here runs on SYNTHETIC bars; no figure describes a market."""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from strata import own_lab as OL
from strata.api import lab_api
from strata.lab import investigate as I
from strata.lab import merge as M
from strata.lab import protocol as P
from strata.lab import stats as LS
from strata.lab import tools as T
from tests.test_v13_lab_app_investigation import GAP, GAP_GRID, ORB, ORB_GRID, WORDS, synthetic_data


def ask(lab, action, **kw):
    """One of the assistant's lab actions, as `Toolkit.tool_lab` runs it."""
    return T.call(OL.for_action(lab, action, kw), f"lab_{action}", kw)


def files(folder: Path) -> dict:
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.rglob("*")) if p.is_file()}


@pytest.fixture(scope="module")
def night(tmp_path_factory):
    """A team's registry with a validated candidate whose final test years were used, merged into a closed record as `data/lab` holds it."""
    root = tmp_path_factory.mktemp("night")
    team = I.Lab(root / "team-a", data=synthetic_data())
    inv = T.call(team, "lab_start", {"question": "What does SPY do after a gap?", "title": "the night's search"})["investigation"]
    g = T.call(team, "lab_run_family", {"investigation": inv, "name": "gap-down", "base": GAP, "grid": GAP_GRID, **WORDS})
    T.call(team, "lab_run_family", {"investigation": inv, "name": "orb", "base": ORB, "grid": ORB_GRID, **WORDS})
    T.call(team, "lab_validate", {"investigation": inv, "family": "gap-down", "spec": g["centre"]["spec"]})
    T.call(team, "lab_conclude", {"investigation": inv})
    spent = I.spend_holdout(team, f"{inv}-gap-down", I.CONFIRM)
    M.merge([team.root], root / "closed")
    for f in (team.root / "findings").glob("*.json"):  # the record of data/lab holds the findings side by side, each naming its team's evaluations
        d = json.loads(f.read_text())
        for split in ("development", "validation", "holdout"):
            if d.get(split):
                d[split]["id"] = f"team-a/{d[split]['id']}"
        (root / "closed" / "findings" / f.name).write_text(json.dumps(d))
    return {"root": root / "closed", "finding": f"{inv}-gap-down", "other": f"{inv}-orb", "spec": g["centre"]["spec"], "holdout": f"team-a/{spent['holdout']['id']}"}


@pytest.fixture
def lab(night, tmp_path):
    shutil.copytree(night["root"], tmp_path / "data" / "lab")
    return I.Lab(tmp_path / "data" / "lab", data=synthetic_data())


@pytest.fixture
def page(monkeypatch, lab):
    monkeypatch.setattr(lab_api, "_lab", lambda: I.Lab(lab.root, data=lab.data()))
    lab_api._CACHE.clear()
    app = FastAPI()
    app.include_router(lab_api.router)
    return TestClient(app)


def _asked(lab, grid=None, **kw):
    inv = ask(lab, "start", question="Does SPY drift up after it opens lower, later in the day too?", title="after a gap, later")["investigation"]
    out = ask(lab, "run_family", investigation=inv, name="later", base=GAP, grid=grid or {"filters.0.max": [-10, -20, -30], "exit.at": ["11:15", "11:30", "11:45"]}, **{**WORDS, **kw})
    return inv, out


def test_nothing_is_made_until_something_is_asked(page, lab):
    before = files(lab.root)
    s = page.get("/api/lab/summary").json()
    assert s["read_only"] and s["can_ask"] is True and s["own"] == {"findings": 0, "investigations": 0, "configurations": 0}
    out = page.get("/api/lab/findings").json()
    assert out["total"] == 2 and all("own" not in f for f in out["findings"])
    assert page.get("/api/lab/investigations").status_code == 200 and OL.records(lab) == [lab]
    assert not (lab.root.parent / "lab-own").exists() and files(lab.root) == before


def test_what_is_asked_goes_into_the_own_record_and_the_closed_one_stays_byte_for_byte(lab):
    before, tried = files(lab.root), lab.registry.trials()
    inv, out = _asked(lab)
    assert out["configurations"] == 9 and out["trials"]["program"] == lab.registry.count() + 10  # the grid and its centre's full report
    ended = ask(lab, "conclude", investigation=inv)
    own = OL.beside(lab)
    assert own.root == lab.root.parent / "lab-own" and (own.root / "findings" / f"{ended['findings'][0]}.json").exists()
    assert files(lab.root) == before, "the closed record was written"
    assert own.registry.trials() == tried + 9 and own.registry.count() == lab.registry.count() + 10
    assert own.registry.verify()["intact"] and own.registry.verify()["closed"]["intact"]
    assert not {r["id"] for r in own.registry.mine()} & {r["id"] for r in lab.registry.rows()}


def test_a_rule_tried_in_both_records_is_one_rule(lab):
    tried, rows = lab.registry.trials(), lab.registry.count()
    _asked(lab, grid=GAP_GRID)  # the closed record's own grid
    reg = OL.beside(lab).registry
    assert reg.trials() == tried and reg.count() == rows + 26


def test_a_finding_of_the_own_record_is_judged_against_everything_tried_in_both(lab):
    inv, out = _asked(lab)
    ask(lab, "validate", investigation=inv, family="later", spec=out["centre"]["spec"])
    fid = ask(lab, "conclude", investigation=inv)["findings"][0]
    own = OL.beside(lab)
    d = T.LB.load(own.registry, fid)
    assert d["configurations_tested_program"] == own.registry.trials() == lab.registry.trials() + 9
    a = d["adjustment"]
    assert a["trials_program"] == own.registry.trials() and a["candidates_in_adjustment"] == 2, "the closed record's candidate is in the Benjamini-Hochberg step"
    assert "error" not in a["deflated_sharpe"] and a["deflated_sharpe"]["trials"] == own.registry.trials()
    # the same figure worked out by hand from the vectors of both records
    first = {}
    for reg in (lab.registry, own.registry):
        for r in reg.rows() if reg is lab.registry else reg.mine():
            if r["status"] == "ok":
                first.setdefault(r["spec_hash"], np.nan_to_num(np.asarray(reg.vector(r)[0], float)))
    sharpes = [v.mean() / v.std(ddof=1) for v in first.values()]
    by_hand = LS.deflated(own.registry.vector(d["development"]["id"])[0], len({r["spec_hash"] for r in own.registry.rows()}), sharpes)
    told = {k: v for k, v in a["deflated_sharpe"].items() if k in by_hand and isinstance(v, (int, float))}
    assert told and all(v == pytest.approx(by_hand[k]) for k, v in told.items())
    assert [s["name"] for s in a["registries"]][-1] == OL.NAME


def test_the_final_test_years_used_in_the_closed_record_are_used_here(lab, night):
    inv, out = _asked(lab)
    with pytest.raises(P.ProtocolError, match="already a candidate"):  # one configuration is one candidate, whichever record it is in
        OL.beside(lab).registry.register_candidate(I.family_of(inv, "later"), night["spec"], I.team_of(inv))
    v = ask(lab, "validate", investigation=inv, family="later", spec=out["centre"]["spec"])
    assert v["holdout_spent_at_registration"] is True, "it differs from the closed record's candidate only in its numbers, and that one's final years were seen"
    fid = ask(lab, "conclude", investigation=inv)["findings"][0]
    with pytest.raises(I.LabError, match="spent|did not"):
        I.spend_holdout(OL.beside(lab), fid, I.CONFIRM)
    assert [a["outcome"] for a in OL.beside(lab).registry.mine("access.jsonl")] == ["allowed"], "the validation, and no holdout"


def test_a_closed_findings_final_years_cannot_be_used_from_the_page(page, lab, night):
    before = files(lab.root)
    r = page.post(f"/api/lab/findings/{night['other']}/holdout", json={"confirm": I.CONFIRM})
    assert r.status_code == 409 and files(lab.root) == before


def test_the_pages_show_both_records(page, lab, night):
    inv, _ = _asked(lab)
    fid = ask(lab, "conclude", investigation=inv)["findings"][0]
    out = page.get("/api/lab/findings").json()
    assert {f["id"]: f["own"] for f in out["findings"]} == {night["finding"]: False, night["other"]: False, fid: True}
    tried = OL.beside(lab).registry.trials()
    assert out["trials_program"] == tried and all(f["trials_program"] == tried for f in out["findings"])
    s, closed = page.get("/api/lab/summary").json(), lab_api._summary_of(lab)
    assert s["configurations"] == tried and s["findings"] == 3 and s["own"] == {"findings": 1, "investigations": 1, "configurations": 9}
    assert s["families"] == closed["families"] + 1 and sum(s["by_class"].values()) == 3 and s["holdouts_spent"] == 1
    mine, theirs = page.get(f"/api/lab/findings/{fid}").json(), page.get(f"/api/lab/findings/{night['finding']}").json()
    assert mine["own"] is True and mine["read_only"] is None and theirs["own"] is False and theirs["read_only"]
    assert mine["search"]["program_now"] == theirs["search"]["program_now"] == tried
    assert [i["id"] for i in page.get("/api/lab/investigations").json()["investigations"]] == [inv]
    assert page.get(f"/api/lab/investigations/{inv}").json()["read_only"] is None
    eid = mine["record"]["development"]["id"]
    for any_id, kind in ((fid, "finding"), (inv, "investigation"), (eid, "evaluation"), (night["finding"], "finding"), (theirs["record"]["development"]["id"], None)):
        r = page.get(f"/api/lab/page-of/{any_id}")
        assert (r.json()["kind"] if r.status_code == 200 else None) == kind or kind is None, any_id


def test_the_assistant_finds_and_reads_the_ideas_of_both(lab, night):
    inv, _ = _asked(lab)
    fid = ask(lab, "conclude", investigation=inv)["findings"][0]
    assert {f["id"] for f in ask(lab, "findings")["findings"]} == {fid, night["finding"], night["other"]}
    assert ask(lab, "finding", id=night["other"])["id"] == night["other"] and ask(lab, "finding", id=fid)["id"] == fid
    assert ask(lab, "finding", id="nothing-like-it")["error"]["kind"] == "not_found"


def test_an_idea_of_the_closed_record_is_run_again_into_the_own_one(page, lab, night):
    before, tried = files(lab.root), lab.registry.trials()
    f = page.get(f"/api/lab/findings/{night['finding']}").json()
    assert f["rerun"]["available"] is True and f["read_only"]
    eid = next(s["evaluation"] for s in f["splits"] if s["split"] == "development")
    assert eid.startswith("team-a/")
    r = page.post(f"/api/lab/rerun/{eid}").json()
    assert r["reproduced"] is True and r["rerun_of"] == eid and "/" not in r["new_id"]
    own = OL.beside(lab)
    assert files(lab.root) == before and own.registry.trials() == tried and [x["id"] for x in own.registry.mine()] == [r["new_id"]]
    again = page.post(f"/api/lab/rerun/{night['holdout']}")
    assert again.status_code == 409 and "holdout" in again.json()["detail"], "the final test is never run again"


def test_a_record_that_can_be_added_to_has_none_beside_it(tmp_path):
    lab = I.Lab(tmp_path / "lab", data=synthetic_data())
    assert OL.beside(lab) is None and OL.records(lab) == [lab] and OL.for_action(lab, "start", {}) is lab
    s = lab_api.summary(lab)
    assert s["can_ask"] is True and "own" not in s and s["read_only"] is None


@pytest.mark.parametrize("tail,kept", [(b'{"seq": 10, "prev": "ab', False), (b"\xe2\x80", False), (None, True)])
def test_a_line_cut_while_it_was_written_stops_no_page(page, lab, tail, kept):
    """The Mac goes down in the middle of a line. `kept`: the line itself was whole and only its end was missing."""
    _asked(lab)
    own, n = OL.beside(lab).root, len(OL.counting(lab).rows())
    f = own / "registry.jsonl"
    whole = f.read_bytes()
    f.write_bytes(whole[:-1] if kept else whole + tail)
    again = I.Lab(lab.root, data=lab.data())
    assert len(OL.counting(again).rows()) == n and f.read_bytes() == whole and OL.counting(again).verify()["intact"]
    assert (own / "registry.jsonl.cut").exists() is not kept and (kept or (own / "registry.jsonl.cut").read_bytes() == tail + b"\n")
    assert page.get("/api/lab/findings").status_code == 200
    _asked(again, grid={"filters.0.max": [-15, -25]})  # and it goes on from there
    assert len(OL.counting(again).rows()) > n and OL.counting(again).verify()["intact"]


def test_a_closed_record_that_was_changed_is_noticed(lab):
    _asked(lab)
    f = lab.root / "registry.jsonl"
    lines = f.read_text().splitlines()
    f.write_text("\n".join(lines[:-1]) + "\n")
    v = OL.OwnLab(I.Lab(lab.root, data=lab.data())).registry.verify()
    assert v["intact"] is False and v["closed"]["intact"] is False and v["registry.jsonl"]["intact"] is True
