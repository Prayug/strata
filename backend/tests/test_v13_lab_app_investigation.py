"""A bounded investigation driven through the lab's tools, end to end, on SYNTHETIC bars: limits fixed at the start and
enforced, the pre-registration and duplicate-grid refusals, candidates and validation once, classes decided by the tool,
finding records complete (rejected families too), the holdout never offered to the model and spent once by the user, and
every tool result small.

The bars are a random walk with one planted conditional effect (after a gap down of more than 20 bp the price drifts up
about 25 bp over the first hour); nothing here is market data."""
from __future__ import annotations

import json

import numpy as np
import pytest

from strata.lab import data as D
from strata.lab import investigate as I
from strata.lab import leaderboard as LB
from strata.lab import tools as T


def synthetic_data(start: str = "2020-06-01", end: str = "2025-06-30", seed: int = 3, effect_bp: float = 25.0):
    """SYNTHETIC: weekdays from the last 18 months of development to the first months of holdout."""
    dates = [str(d) for d in np.arange(np.datetime64(start), np.datetime64(end)) if np.is_busday(d)]
    S = len(dates)
    rng = np.random.default_rng(seed)
    gaps = rng.normal(0, 0.004, S)
    ret = rng.normal(0, 0.0004, (S, D.MINUTES))
    ret[gaps < -0.002, 1:61] += effect_bp / 1e4 / 60
    o, c = np.empty((S, D.MINUTES)), np.empty((S, D.MINUTES))
    prev = 100.0
    for i in range(S):
        op = prev * (1 + gaps[i])
        path = op * np.exp(np.cumsum(ret[i]))
        o[i, 0], o[i, 1:], c[i] = op, path[:-1], path
        prev = path[-1]
    b = np.stack([o, np.maximum(o, c) * 1.0002, np.minimum(o, c) * 0.9998, c, np.full_like(c, 1000.0)])
    return D.from_arrays(dates, {"SPY": b}, vix_prev=np.full(S, 15.0), label="SYNTHETIC lab-app fixture: planted gap-down drift")


GAP = {"symbol": "SPY", "entry": {"type": "time", "at": "09:31"}, "direction": "long", "filters": [{"feature": "gap_bp", "max": -20}], "exit": {"at": "10:30"}}
GAP_GRID = {"filters.0.max": [-5, -10, -20, -30, -40], "exit.at": ["10:00", "10:15", "10:30", "10:45", "11:00"]}
ORB = {"symbol": "SPY", "entry": {"type": "or_break", "minutes": 30}, "direction": "follow", "exit": {"at": "15:55", "stop": {"kind": "or", "value": 1.0, "minutes": 30}}}
ORB_GRID = {"entry.minutes": [15, 30, 60], "exit.stop.value": [0.5, 1.0, 2.0]}
WORDS = {"hypothesis": "After a gap down SPY drifts up in the first hour.", "mechanism": "Overnight sellers are absorbed after the open.",
         "refutation": "Development mean not above zero after costs, or no better than random entries at the same times."}


def _family(lab, inv, name, base, grid, **kw):
    return T.call(lab, "lab_run_family", {"investigation": inv, "name": name, "base": base, "grid": grid, **WORDS, **kw})


@pytest.fixture(scope="module")
def data():
    return synthetic_data()


@pytest.fixture(scope="module")
def concluded(data, tmp_path_factory):
    """One investigation run to its conclusion: a planted family with a validated candidate, and an opening-range family."""
    lab = I.Lab(tmp_path_factory.mktemp("lab") / "lab", data=data)
    out = {"lab": lab, "calls": {}}
    out["calls"]["guide"] = T.call(lab, "lab_guide", {})
    s = T.call(lab, "lab_start", {"question": "Find intraday strategies for SPY", "title": "synthetic test"})
    inv = out["inv"] = s["investigation"]
    out["calls"]["start"] = s
    out["calls"]["gap"] = _family(lab, inv, "gap-down", GAP, GAP_GRID)
    out["calls"]["orb"] = _family(lab, inv, "orb", ORB, ORB_GRID)
    out["calls"]["validate"] = T.call(lab, "lab_validate", {"investigation": inv, "family": "gap-down", "spec": out["calls"]["gap"]["centre"]["spec"]})
    out["calls"]["conclude"] = T.call(lab, "lab_conclude", {"investigation": inv})
    out["calls"]["findings"] = T.call(lab, "lab_findings", {})
    out["calls"]["finding"] = T.call(lab, "lab_finding", {"id": f"{inv}-gap-down"})
    return out


def test_an_investigation_runs_to_a_conclusion_with_one_finding_per_family_and_the_tool_deciding_the_classes(concluded):
    c = concluded["calls"]
    assert "error" not in c["start"] and c["start"]["limits"] == I.DEFAULTS and c["start"]["synthetic_data"] is True
    g = c["gap"]
    assert g["configurations"] == 25 and g["family_wise"]["spa_p"] is not None and g["stable_regions"] and g["centre"]["placebo"]["p"] is not None
    assert set(g["centre"]["cost_stress_bp"]) == {"1x", "2x", "4x", "optimistic_same_bar"} and g["centre"]["by_year"]
    assert c["validate"]["validation"]["trades"] > 100 and c["validate"]["candidate"].startswith("c-")
    concl = c["conclude"]
    assert "SYNTHETIC" in concl["summary"] and "promise" in concl["summary"]
    assert {f["family"] for f in concl["families"]} == {"gap-down", "orb"} and len(concl["findings"]) == 2
    lab = concluded["lab"]
    for fid, fam in zip(concl["findings"], concl["families"]):
        rec = LB.load(lab.registry, fid)
        ev = LB.Evidence(**rec["evidence"])
        assert rec["classification"] == LB.classify(ev)[0] == fam["class"]  # the class is classify's, from the recorded figures
    # the planted effect passes development, stability, costs and validation; no holdout was seen, so it can go no higher
    assert c["finding"]["class"] == "Promising but unvalidated" and c["finding"]["holdout"] is None


def test_every_finding_record_holds_every_field_section_20_lists_including_rejected_ones(concluded):
    lab = concluded["lab"]
    for fid in concluded["calls"]["conclude"]["findings"]:
        rec = LB.load(lab.registry, fid)
        for k in ("hypothesis", "rules", "mechanism", "configurations_tested_family", "configurations_tested_program", "development", "validation", "holdout",
                  "execution_assumptions", "sample_sizes", "uncertainty", "sensitivity", "failure_modes", "reviewer_assessment", "classification", "reproduce", "limitations",
                  "investigation", "refutation", "grid", "holdout_status"):
            assert k in rec, (fid, k)
        assert rec["hypothesis"] and rec["rules"]["symbol"] == "SPY" and rec["failure_modes"][0].startswith("Pre-registered refutation")
        assert "not an independent human review" in rec["reviewer_assessment"]
        assert rec["configurations_tested_program"] >= rec["configurations_tested_family"] > 0


def test_the_trial_counts_are_the_shared_registrys_so_program_wide_counts_include_every_investigation(concluded):
    lab = concluded["lab"]
    inv = concluded["inv"]
    assert lab.registry.count() == len(lab.registry.rows(team=I.team_of(inv)))
    assert lab.registry.count(I.family_of(inv, "gap-down")) >= 25 + 1  # the grid and the centre's full evaluation (and the validation)
    assert lab.verify(inv)["intact"] and lab.registry.verify()["intact"]


def test_a_concluded_investigation_refuses_more_research(concluded):
    r = _family(concluded["lab"], concluded["inv"], "late", GAP, {"exit.at": ["10:00", "11:00"]})
    assert r["error"]["kind"] == "concluded"


def test_every_tool_result_is_under_8000_characters(concluded):
    for name, out in concluded["calls"].items():
        assert len(json.dumps(out, default=str)) < 8000, name
    assert T.lab_guide(concluded["lab"])["words"] < 1200


def test_the_holdout_is_not_a_tool_of_the_model(concluded):
    names = {t["name"] for t in T.LAB_TOOLS}
    assert not any("holdout" in n for n in names)
    out = T.call(concluded["lab"], "lab_holdout", {"finding": "x"})
    assert out["error"]["kind"] == "unknown_tool"


def test_the_user_spends_a_holdout_once_with_confirmation_and_the_access_is_recorded(concluded):
    lab, inv = concluded["lab"], concluded["inv"]
    fid = f"{inv}-gap-down"
    with pytest.raises(I.LabError) as e:
        I.spend_holdout(lab, fid, confirm="yes")
    assert e.value.kind == "confirmation"
    out = I.spend_holdout(lab, fid, confirm=I.CONFIRM)
    assert out["holdout"]["split"] == "holdout" and out["holdout"]["trades"] > 0
    rec = LB.load(lab.registry, fid)
    assert rec["holdout"]["id"] == out["holdout"]["id"] and "evaluated once" in rec["holdout_status"] and rec["classification"] == out["class"]
    assert out["class_before"] == "Promising but unvalidated" and out["class"] == "Survived historical validation"  # the planted effect holds on holdout too
    allowed = [a for a in lab.registry.accesses() if a["split"] == "holdout" and a["outcome"] == "allowed"]
    assert len(allowed) == 1 and allowed[0]["role"] == "evaluation_officer"
    with pytest.raises(I.LabError) as e:
        I.spend_holdout(lab, fid, confirm=I.CONFIRM)
    assert e.value.kind == "refused" and "already been evaluated once" in e.value.message
    assert any(ev["event"] == "holdout" for ev in lab.events(inv))
    with pytest.raises(I.LabError):  # a finding without a validated candidate has nothing to spend
        I.spend_holdout(lab, f"{inv}-orb", confirm=I.CONFIRM)


# ----------------------------------------------------------------------------- refusals and limits
@pytest.fixture()
def fresh(data, tmp_path):
    lab = I.Lab(tmp_path / "lab", data=data)
    return lab


def test_limits_may_be_lowered_but_never_raised_past_the_hard_caps(fresh):
    assert T.call(fresh, "lab_start", {"question": "q", "title": "t", "limits": {"configurations": 50_000}})["error"]["kind"] == "invalid_arguments"
    assert T.call(fresh, "lab_start", {"question": "q", "title": "t", "limits": {"tokens": 5}})["error"]["kind"] == "invalid_arguments"
    s = T.call(fresh, "lab_start", {"question": "q", "title": "t", "limits": {"configurations": 30, "families": 1, "candidates_per_family": 1}})
    assert s["limits"]["configurations"] == 30 and s["limits"]["seconds"] == I.DEFAULTS["seconds"]
    inv = s["investigation"]
    big = _family(fresh, inv, "big", GAP, {"filters.0.max": [-5, -10, -20, -30, -40, -50], "exit.at": ["10:00", "10:15", "10:30", "10:45", "11:00"]})
    assert big["error"]["kind"] == "limit" and fresh.registry.count() == 0  # 30 configurations + the centre exceed 30: refused before anything ran
    ok = _family(fresh, inv, "small", GAP, {"filters.0.max": [-10, -20, -30], "exit.at": ["10:00", "10:30", "11:00"]})
    assert ok["configurations"] == 9 and ok["budget"]["families_left"] == 0
    assert _family(fresh, inv, "third", GAP, {"exit.at": ["10:00", "11:00"]})["error"]["kind"] == "limit"  # one family allowed
    spec = ok["centre"]["spec"]
    assert "error" not in T.call(fresh, "lab_validate", {"investigation": inv, "family": "small", "spec": spec})
    other = json.loads(json.dumps(spec))
    other["exit"]["at"] = "11:00" if spec["exit"]["at"] != 90 else "10:00"
    assert T.call(fresh, "lab_validate", {"investigation": inv, "family": "small", "spec": other})["error"]["kind"] == "limit"  # one candidate allowed


def test_a_family_without_its_pre_registration_or_run_twice_is_refused_and_nothing_is_recorded(fresh):
    inv = T.call(fresh, "lab_start", {"question": "q", "title": "t"})["investigation"]
    for missing in ("hypothesis", "mechanism", "refutation"):
        args = {"investigation": inv, "name": "f", "base": GAP, "grid": {"exit.at": ["10:00", "11:00"]}, **WORDS, missing: "  "}
        r = T.call(fresh, "lab_run_family", args)
        assert r["error"]["kind"] == "invalid_arguments" and missing in r["error"]["message"]
    assert fresh.registry.count() == 0
    assert "error" not in _family(fresh, inv, "f", GAP, {"exit.at": ["10:00", "11:00"]})
    assert _family(fresh, inv, "f", GAP, {"exit.at": ["10:00", "12:00"]})["error"]["kind"] == "refused"  # the name ran
    assert _family(fresh, inv, "g", GAP, {"exit.at": ["10:00", "11:00"]})["error"]["kind"] == "refused"  # the same grid ran


def test_validation_needs_a_configuration_of_the_familys_grid_and_runs_once(fresh):
    inv = T.call(fresh, "lab_start", {"question": "q", "title": "t"})["investigation"]
    r = _family(fresh, inv, "f", GAP, {"exit.at": ["10:00", "10:30", "11:00"]})
    outside = {**GAP, "exit": {"at": "12:00"}}
    assert T.call(fresh, "lab_validate", {"investigation": inv, "family": "f", "spec": outside})["error"]["kind"] == "refused"
    assert "error" not in T.call(fresh, "lab_validate", {"investigation": inv, "family": "f", "spec": r["centre"]["spec"]})
    again = T.call(fresh, "lab_validate", {"investigation": inv, "family": "f", "spec": r["centre"]["spec"]})
    assert again["error"]["kind"] == "refused" and "once" in again["error"]["message"]


def test_wrong_arguments_and_unknown_ids_are_returned_as_errors_not_raised(fresh):
    assert T.call(fresh, "lab_run_family", {"investigation": "nope"})["error"]["kind"] == "invalid_arguments"
    assert T.call(fresh, "lab_conclude", {"investigation": "i20990101-abcdef"})["error"]["kind"] == "not_found"
    assert T.call(fresh, "lab_conclude", {"investigation": "../../etc"})["error"]["kind"] == "not_found"
    assert T.call(fresh, "lab_finding", {"id": "../x"})["error"]["kind"] == "not_found"
    assert T.call(fresh, "lab_start", {"question": "q", "title": "t", "symbols": ["TSLA"]})["error"]["kind"] == "invalid_arguments"
    inv = T.call(fresh, "lab_start", {"question": "q", "title": "t"})["investigation"]
    bad = _family(fresh, inv, "f", {**GAP, "entry": {"type": "time", "at": "09:31"}, "filters": [{"feature": "first_n_bp", "minutes": 30, "min": 10}]}, {"exit.at": ["10:00", "11:00"]})
    assert bad["error"]["kind"] == "invalid_spec" and "look-ahead" in bad["error"]["message"]
    assert T.call(fresh, "lab_findings", {"class": "Guaranteed"})["error"]["kind"] == "invalid_arguments"


def test_regions_follow_the_protocols_neighbourhood_rule():
    m = np.array([[1.0, 1.2, 1.1], [-1.0, 1.0, 9.0], [-2.0, -1.0, -3.0]])
    r = I.regions(m, np.ones_like(m, bool))
    # 9.0 is a peak (more than twice its neighbours' median); 1.0 at the corner has only half its neighbours positive;
    # 1.2 and 1.1 of the first row meet the rule and are neighbours: one region of two
    assert not r["stable"][1, 2] and not r["stable"][0, 0] and r["stable"][0, 1] and r["stable"][0, 2]
    assert [x["members"] for x in r["regions"]] == [[1, 2]]
