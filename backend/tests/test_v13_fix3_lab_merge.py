"""`python -m strata.lab merge` and `reclassify`: one program-wide record from several team registries (review H3), and every
finding's class re-derived from it. Every registry here is SYNTHETIC (hand-made rows and vectors)."""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict

import numpy as np
import pytest

from strata.lab import leaderboard as LB
from strata.lab import merge as M
from strata.lab import protocol as P
from strata.lab import stats as LS
from strata.lab.__main__ import main as cli
from strata.lab.registry import Registry, spec_hash

T = 300
X = {"kind": "options_plan", "plan": {"name": "x"}}  # put forward by BOTH teams


def plan(name: str) -> dict:
    return {"kind": "options_plan", "plan": {"name": name}}


def row(team: str, family: str, split: str, spec: dict, metrics: dict | None = None, asset: str = "options") -> dict:
    return {"team": team, "family": family, "role": "research", "asset": asset, "spec": spec, "spec_hash": spec_hash(spec), "split": split, "status": "ok", "metrics": metrics or {}}


def candidate(reg: Registry, team: str, family: str, spec: dict, val_p: float, level: float | None = None) -> dict:
    # each candidate's development trades differ (identical trades would be one strategy, refused as a second candidate)
    lv = 1.0 + len(reg.candidates()) if level is None else level
    reg.record([row(team, family, "development", spec, {"mean_bp": 3.0, "trades": 150})], np.full((1, 2, T), lv))
    c = reg.register_candidate(family, spec, team)
    reg.record([row(team, family, "validation", spec, {"mean_bp": 2.0, "trades": 120, "report": {"net": {"p_one_sided": val_p}}})], np.ones((1, 2, T)))
    return c


@pytest.fixture
def teams(tmp_path):
    a = Registry(tmp_path / "lab_run" / "A-team" / "registry")
    candidate(a, "A", "shared", X, 0.025)
    a.record([row("A", "other", "development", plan("y"))], np.zeros((1, 2, T)))
    b = Registry(tmp_path / "lab_run" / "B-team" / "registry")
    candidate(b, "B", "shared", X, 0.025)  # the same configuration, the same validation data: the same p
    for name, fam, p in (("b1", "shared", 0.5), ("b2", "shared", 0.6), ("b3", "fb2", 0.7), ("b4", "fb2", 0.8)):
        candidate(b, "B", fam, plan(name), p)
    return a, b


def test_merge_keeps_every_line_in_its_team_order_with_its_hash_and_chains_over_them(teams, tmp_path):
    a, b = teams
    out = M.merge([a.path, b.path], tmp_path / "program")
    assert out["sources"] == ["A-team", "B-team"] and out["verify"] is True
    m = Registry(tmp_path / "program")
    lines = (m.path / "registry.jsonl").read_bytes().splitlines()
    team_lines = (a.path / "registry.jsonl").read_bytes().splitlines() + (b.path / "registry.jsonl").read_bytes().splitlines()
    assert len(lines) == len(team_lines) == 13
    for i, (ml, tl) in enumerate(zip(lines, team_lines)):
        w = json.loads(ml)
        assert w["seq"] == i + 1 and w["source_hash"] == hashlib.sha256(tl).hexdigest()[:16] and w["record"] == json.loads(tl)
    assert [r["id"] for r in m.rows()][:3] == ["A-team/e0000001", "A-team/e0000002", "A-team/e0000003"]
    assert m.rows()[3]["id"] == "B-team/e0000001"
    # vectors come along and are read through the prefixed ids
    assert np.array_equal(np.asarray(m.vector("B-team/e0000002")), np.asarray(b.vector("e0000002")))


def test_merged_counts_a_configuration_two_teams_evaluated_once_and_shows_it_under_both(teams, tmp_path):
    a, b = teams
    M.merge([a.path, b.path], tmp_path / "program")
    m = Registry(tmp_path / "program")
    assert m.count() == 13 and m.trials() == 6  # x, y, b1..b4
    prog = json.loads((m.path / "program.json").read_text())
    assert prog["duplicate_configurations"]["by_spec"] == {spec_hash(X): ["A-team", "B-team"]}
    assert prog["families"] == {"A-team": {"shared": "A-team/shared"}, "B-team": {"shared": "B-team/shared"}}
    xs = [c for c in m.candidates() if c["spec_hash"] == spec_hash(X)]
    assert sorted((c["candidate"], c["family"]) for c in xs) == [(f"A-team/c-{spec_hash(X)}", "A-team/shared"), (f"B-team/c-{spec_hash(X)}", "B-team/shared")]


def test_benjamini_hochberg_runs_over_the_whole_program_with_a_duplicate_counted_once(teams, tmp_path):
    a, b = teams
    # one team alone: one candidate, p 0.025 adjusts to itself
    assert LS.validation_bh(a)[f"c-{spec_hash(X)}"]["p_bh"] == pytest.approx(0.025)
    M.merge([a.path, b.path], tmp_path / "program")
    bh = LS.validation_bh(Registry(tmp_path / "program"))
    # five distinct hypotheses: p = 0.025, 0.5, 0.6, 0.7, 0.8. By hand: 0.8*5/5 = 0.8; 0.7*5/4 = 0.875 -> 0.8; 0.6*5/3 = 1.0 -> 0.8;
    # 0.5*5/2 = 1.25 -> 0.8; 0.025*5/1 = 0.125
    assert {v["candidates_in_adjustment"] for v in bh.values()} == {5}
    assert bh[f"A-team/c-{spec_hash(X)}"]["p_bh"] == pytest.approx(0.125) == bh[f"B-team/c-{spec_hash(X)}"]["p_bh"]
    assert bh[f"B-team/c-{spec_hash(plan('b1'))}"]["p_bh"] == pytest.approx(0.8)


def test_a_merged_record_refuses_writes_and_a_second_merge_into_the_same_folder(teams, tmp_path):
    a, b = teams
    M.merge([a.path, b.path], tmp_path / "program")
    m = Registry(tmp_path / "program")
    with pytest.raises(P.ProtocolError, match="merged program record"):
        m.record([row("Z", "z", "development", plan("z"))], np.zeros((1, 2, T)))
    with pytest.raises(P.ProtocolError, match="not empty"):
        M.merge([a.path, b.path], tmp_path / "program")


def test_a_team_registry_that_does_not_verify_is_not_merged(teams, tmp_path):
    a, b = teams
    f = a.path / "registry.jsonl"
    f.write_text("\n".join(f.read_text().splitlines()[:-1]) + "\n")  # its last line dropped
    with pytest.raises(P.ProtocolError, match="does not verify"):
        M.merge([a.path, b.path], tmp_path / "program")
    assert not (tmp_path / "program").exists()


def test_merged_record_reports_a_team_line_changed_after_the_merge(teams, tmp_path):
    a, b = teams
    M.merge([a.path, b.path], tmp_path / "program")
    f = tmp_path / "program" / "registry.jsonl"
    lines = f.read_text().splitlines()
    w = json.loads(lines[1])
    w["record"]["metrics"]["mean_bp"] = 99.0  # an edit inside a team record, outer chain fields left as they were
    lines[1] = json.dumps(w, sort_keys=True, separators=(",", ":"))
    f.write_text("\n".join(lines) + "\n")
    v = Registry(f.parent).verify()
    assert v["intact"] is False and v["registry.jsonl"]["first_line_unlike_its_team_record"] == 2


def test_reclassify_writes_old_class_new_class_and_the_rule_for_every_finding_that_changes(teams, tmp_path):
    a, b = teams
    # Team A also ran a family of 20 configurations on development (SYNTHETIC): column 0 has a real +12 bp edge, 19 are noise.
    rng = np.random.default_rng(1)
    Mx = rng.normal(0, 30, (800, 20))
    Mx[:, 0] += 12.0
    noise = max(range(1, 20), key=lambda k: Mx[:, k].mean())
    good_report = {"net": {"p_one_sided": 0.01}, "excess": {"p_one_sided": 0.01}, "placebo": {"p": 0.01}}
    from strata.lab.strategy import normalise
    specs = [normalise({"symbol": "SPY", "entry": {"type": "time", "at": f"10:{k:02d}"}, "direction": "long", "exit": {"at": "15:00"}}) for k in range(20)]
    rows = [row("A", "grid", "development", specs[k], {"mean_bp": float(Mx[:, k].mean()), "mean_bp_2x": 1.0, "trades": 800, "report": good_report}, asset="underlying")
            for k in range(20)]
    stored = a.record(rows, np.stack([Mx.T, Mx.T], axis=1))
    # the finding as the OLD rules wrote it: every member of the family inherited the best's SPA p
    spa = LS.family_test(a, "grid")["spa_p"]
    # V15: the old rules wrote `lookahead_ok: true` for an entry of the lab's own; said here, because a missing check no longer reads as a passed one
    old = LB.Evidence(dev_mean_bp=float(Mx[:, noise].mean()), dev_trades=800, dev_p=0.01, dev_excess_p=0.01, placebo_p=0.01, lookahead_ok=True, family_p=spa, stable=None, dev_mean_bp_2x=1.0)
    assert spa < P.FAMILY_LEVEL and LB.classify(old)[0] == "Exploratory"
    (a.path / "findings").mkdir()
    (a.path / "findings" / "noise.json").write_text(json.dumps({"id": "noise", "classification": "Exploratory", "classification_reasons": ["stability not established"],
                                                                 "development": {"id": stored[noise]["id"]}, "family": "grid", "evidence": asdict(old)}))
    (a.path / "findings" / "opt.json").write_text(json.dumps({"id": "opt", "classification": "Inconclusive", "development": {"id": "e0000001"}, "family": "shared",
                                                               "evidence": {}}))
    assert cli(["merge", str(a.path), str(b.path), "--into", str(tmp_path / "program")]) == 0
    assert cli(["reclassify", "--registry", str(tmp_path / "program")]) == 0
    res = json.loads((tmp_path / "program" / "reclassification.json").read_text())
    assert res["findings"] == 2 and res["candidates_in_adjustment"] == 5 and res["trials_program"] == 26
    (ch,) = res["changed"]
    assert ch["finding"] == "noise" and ch["team"] == "A-team" and ch["old_class"] == "Exploratory" and ch["new_class"] == "Inconclusive"
    assert ch["rules"] == [M.RULES["family_p"]] and ch["evidence_changed"]["family_p"]["old"] == spa and ch["evidence_changed"]["family_p"]["new"] > 0.5
    assert ch["deflated_sharpe"]["n_trials"] == 26
    opt = next(o for o in res["all"] if o["finding"] == "opt")
    assert opt["new_class"] is None and opt["changed"] is False and "options plan" in opt["status"]


def test_reclassify_refuses_a_registry_that_is_not_a_merged_record(teams):
    a, _ = teams
    with pytest.raises(ValueError, match="not a merged program record"):
        M.reclassify(a.path)


def test_program_checks_find_a_holdout_seen_by_another_team_before_a_candidate_of_the_same_rules(tmp_path):
    a = Registry(tmp_path / "lab_run" / "A-team" / "registry")
    n1, n2 = {"kind": "options_plan", "plan": {"n": 1}}, {"kind": "options_plan", "plan": {"n": 2}}  # one skeleton: they differ only in a number
    ca = candidate(a, "A", "fa", n1, 0.01)
    a.freeze(ca["candidate"], by="x", review="rev")
    a.authorize("holdout", "evaluation_officer", "fa", spec_hash(n1), "A")
    a.record([row("A", "fa", "holdout", n1, {"trades": 80})], np.ones((1, 2, T)))  # team A saw its holdout
    b = Registry(tmp_path / "lab_run" / "B-team" / "registry")
    candidate(b, "B", "fb", n2, 0.01, level=7.0)  # registered later by team B, which could not see A's registry; other trades than n1's
    assert b.candidate_of("fb", spec_hash(n2))["holdout_spent"] is False
    M.merge([a.path, b.path], tmp_path / "program")
    pc = M.program_checks(Registry(tmp_path / "program"))
    assert pc["holdout_spent_by_another_team"] == [f"B-team/c-{spec_hash(n2)}"] and pc["over_limit"] == []
    assert pc["by_candidate"][f"B-team/c-{spec_hash(n2)}"]["skeleton_candidates_program"] == 2
    assert pc["identical_across_teams"] == []  # their development trades differ (1.0 and 7.0 per session)


def test_program_checks_spend_the_holdout_of_an_identical_strategy_of_another_team(tmp_path):
    a = Registry(tmp_path / "lab_run" / "A-team" / "registry")
    ca = candidate(a, "A", "fa", plan("p"), 0.01)
    a.freeze(ca["candidate"], by="x", review="rev")
    a.authorize("holdout", "evaluation_officer", "fa", spec_hash(plan("p")), "A")
    a.record([row("A", "fa", "holdout", plan("p"), {"trades": 80})], np.ones((1, 2, T)))
    b = Registry(tmp_path / "lab_run" / "B-team" / "registry")
    candidate(b, "B", "fb", plan("q"), 0.01)  # other words, the same development trades (1.0 per session): one strategy
    M.merge([a.path, b.path], tmp_path / "program")
    pc = M.program_checks(Registry(tmp_path / "program"))
    assert pc["identical_across_teams"] == [f"A-team/c-{spec_hash(plan('p'))}", f"B-team/c-{spec_hash(plan('q'))}"]
    assert pc["holdout_spent_by_another_team"] == [f"B-team/c-{spec_hash(plan('q'))}"]  # A saw it first; A's own holdout stands
