"""Regression tests for the lab defects the adversarial review reproduced (H1, H2, H4, H5, M2, L3, L4, L5). Every input here
is SYNTHETIC (hand-made vectors and rows): none of these figures describe a market."""
from __future__ import annotations

import json

import numpy as np
import pytest

from strata.lab import investigate as I
from strata.lab import leaderboard as LB
from strata.lab import protocol as P
from strata.lab import robust as RB
from strata.lab import stats as LS
from strata.lab.registry import Registry, spec_hash

T = 300
OPT = {"kind": "options_plan", "plan": {"x": 1}}  # an options-plan spec is stored as given (no normalise): handy for synthetic rows


def _row(family: str, split: str, spec: dict, metrics: dict | None = None, asset: str = "options") -> dict:
    return {"team": "t", "family": family, "role": "research", "asset": asset, "spec": spec, "spec_hash": spec_hash(spec), "split": split, "status": "ok",
            "metrics": metrics or {}}


def _frozen_candidate(reg: Registry, spec: dict = OPT, family: str = "famA", dev_vec: np.ndarray | None = None) -> dict:
    v = np.zeros((1, 2, T)) if dev_vec is None else dev_vec[None]
    reg.record([_row(family, "development", spec)], v)
    c = reg.register_candidate(family, spec, "t")
    reg.record([_row(family, "validation", spec)], np.zeros((1, 2, T)))
    return reg.freeze(c["candidate"], by="x", review="rev")


def _holdout(reg: Registry, spec: dict = OPT, family: str = "famA") -> str:
    try:
        reg.authorize("holdout", "evaluation_officer", family, spec_hash(spec), "t")
        return "ALLOWED"
    except P.ProtocolError as e:
        return f"refused: {e}"


# ----------------------------------------------------------------------------- M2
def test_verify_reports_an_edited_last_line_a_dropped_last_line_and_a_changed_vector(tmp_path):
    reg = Registry(tmp_path / "r")
    reg.record([_row("f", "development", OPT, {"mean_bp": -5.0})], np.full((1, 2, T), -5.0))
    reg.record([_row("f", "development", OPT, {"mean_bp": 1.0})], np.full((1, 2, T), 1.0))
    assert reg.verify()["intact"] is True
    f = reg.path / "registry.jsonl"
    lines = f.read_text().splitlines()
    last = json.loads(lines[-1])
    last["metrics"]["mean_bp"] = 99.0
    f.write_text("\n".join(lines[:-1] + [json.dumps(last, sort_keys=True, separators=(",", ":"))]) + "\n")
    v = Registry(reg.path).verify()
    assert v["intact"] is False and "head" in v["registry.jsonl"]
    f.write_text(lines[0] + "\n")  # the last line dropped
    assert Registry(reg.path).verify()["intact"] is False
    f.write_text("\n".join(lines) + "\n")  # restored: intact again
    assert Registry(reg.path).verify()["intact"] is True
    vf = sorted((reg.path / "vectors").glob("*.npy"))[0]
    arr = np.load(vf)
    arr[:] = 50.0
    np.save(vf, arr)
    v = Registry(reg.path).verify()
    assert v["intact"] is False and v["vectors"]["changed"] == ["e0000001"]


# ----------------------------------------------------------------------------- H1
def test_an_aborted_line_after_recorded_holdout_figures_does_not_re_arm_the_holdout(tmp_path):
    reg = Registry(tmp_path / "r")
    c = _frozen_candidate(reg)
    assert _holdout(reg) == "ALLOWED"
    reg.record([_row("famA", "holdout", OPT)], np.ones((1, 2, T)))  # the evaluation produced figures
    reg.aborted("holdout", "evaluation_officer", "famA", spec_hash(OPT), "t", c["candidate"], "a caller says it crashed")
    assert _holdout(reg).startswith("refused: The holdout of this candidate has already been evaluated once")


def test_an_aborted_line_with_no_figures_still_lets_a_crashed_holdout_run_once_more(tmp_path):
    reg = Registry(tmp_path / "r")
    c = _frozen_candidate(reg)
    assert _holdout(reg) == "ALLOWED"
    reg.aborted("holdout", "evaluation_officer", "famA", spec_hash(OPT), "t", c["candidate"], "crash before any figure")
    assert _holdout(reg) == "ALLOWED"
    assert _holdout(reg).startswith("refused")


def test_a_shortened_access_log_refuses_the_holdout_instead_of_re_arming_it(tmp_path):
    reg = Registry(tmp_path / "r")
    _frozen_candidate(reg)
    assert _holdout(reg) == "ALLOWED"
    a = reg.path / "access.jsonl"
    a.write_text("")  # the allowed line removed
    assert "the line its head file names is missing or changed" in _holdout(Registry(reg.path))


def test_the_same_strategy_spelled_differently_finds_its_holdout_spent(tmp_path):
    reg = Registry(tmp_path / "r")
    vec = np.full((2, T), np.nan)
    vec[:, ::3] = 4.0  # SYNTHETIC development trades
    _frozen_candidate(reg, OPT, "famA", vec)
    assert _holdout(reg, OPT, "famA") == "ALLOWED"
    reg.record([_row("famA", "holdout", OPT)], np.ones((1, 2, T)))
    twin = {**OPT, "note": "same rules, a key the evaluator never reads"}
    assert spec_hash(twin) != spec_hash(OPT)
    reg.record([_row("famB", "development", twin)], vec.copy()[None])
    with pytest.raises(P.ProtocolError, match="identical to those of the candidate"):
        reg.register_candidate("famB", twin, "t")  # refused as a candidate at all
    # a pair registered before that rule existed (an older registry): the holdout of the twin is still spent
    dev_id = reg.rows(family="famB", split="development")[-1]["id"]
    with reg._locked():
        reg._append("candidates.jsonl", [{"event": "candidate", "candidate": f"c-{spec_hash(twin)}", "time": "t", "family": "famB", "team": "t", "spec": twin,
                                          "spec_hash": spec_hash(twin), "development_evaluation": dev_id, "holdout_spent": False, "note": ""}])
    reg.record([_row("famB", "validation", twin)], np.zeros((1, 2, T)))
    reg.freeze(f"c-{spec_hash(twin)}", by="x", review="rev")
    assert "identical to those of" in _holdout(reg, twin, "famB")


# ----------------------------------------------------------------------------- L4
def test_one_configuration_cannot_be_a_candidate_of_two_families(tmp_path):
    reg = Registry(tmp_path / "r")
    for fam in ("famA", "famB"):
        reg.record([_row(fam, "development", OPT)], np.zeros((1, 2, T)))
    ca = reg.register_candidate("famA", OPT, "t")
    with pytest.raises(P.ProtocolError, match="already a candidate of the family 'famA'"):
        reg.register_candidate("famB", OPT, "t")
    assert [c["candidate"] for c in reg.candidates("famA")] == [ca["candidate"]] and reg.candidate_of("famA", spec_hash(OPT)) is not None


# ----------------------------------------------------------------------------- H5
def test_a_handful_of_trades_gets_no_bootstrap_p_value():
    x = np.full(700, np.nan)
    x[[100, 450]] = [5.0, 6.0]  # two winning trades
    b = LS.bootstrap_mean(x)
    assert b["p_one_sided"] is None and b["ci"] == [None, None] and b["mean"] == 5.5 and b["trades"] == 2
    x = np.full(700, np.nan)
    x[: P.MIN_TRADES_FOR_P] = 1.0 + np.arange(P.MIN_TRADES_FOR_P) % 3  # exactly the minimum: a p-value is given
    assert LS.bootstrap_mean(x, draws=500)["p_one_sided"] is not None


# V15: `lookahead_ok=True` is now said; left out, it used to count as a passed look-ahead check, which was wrong
GOOD = dict(dev_mean_bp=6.0, dev_trades=500, dev_p=0.01, dev_excess_p=0.01, placebo_p=0.01, lookahead_ok=True, family_p=0.01, stable=True, dev_mean_bp_2x=5.0,
            val_mean_bp=5.5, val_p_bh=0.0001, val_years_positive=2, val_trades=200, holdout_mean_bp=5.5, holdout_ci=[1.0, 10.0], holdout_trades=120)


def test_survived_needs_the_minimum_trades_in_validation_and_in_the_holdout():
    assert LB.classify(LB.Evidence(**GOOD))[0] == "Survived historical validation"
    cls, why = LB.classify(LB.Evidence(**{**GOOD, "val_trades": 2}))
    assert cls == "Promising but unvalidated" and "2 trades in validation (fewer than 50)" in why[0]
    cls, why = LB.classify(LB.Evidence(**{**GOOD, "holdout_trades": 2}))
    assert cls == "Promising but unvalidated" and "2 trades in the holdout (fewer than 30)" in why[0]
    assert LB.classify(LB.Evidence(**{**GOOD, "val_trades": None}))[0] == "Promising but unvalidated"  # unknown is not enough


def test_a_validation_year_with_one_winning_trade_is_not_a_positive_year(tmp_path):
    reg = Registry(tmp_path / "r")
    reg.record([_row("f", "development", OPT, {"mean_bp": 6.0, "trades": 150})], np.ones((1, 2, T)))
    reg.register_candidate("f", OPT, "t")
    years = {"2022": {"trades": 120, "mean_bp": 3.0}, "2023": {"trades": 1, "mean_bp": 40.0}, "2024": {"trades": 79, "mean_bp": -1.0}}
    reg.record([_row("f", "validation", OPT, {"mean_bp": 2.0, "trades": 200, "by_year": years})], np.ones((1, 2, T)))
    e = LB.evidence_from(reg, "f", "e0000001")
    assert e.val_years_positive == 1 and e.val_trades == 200  # 2023's single trade does not count


# ----------------------------------------------------------------------------- H2
def test_the_holdout_is_not_spent_on_a_candidate_whose_validation_was_not_significant(tmp_path):
    reg = Registry(tmp_path / "lab")
    reg.record([_row("f", "development", OPT, {"mean_bp": 6.0, "trades": 150})], np.ones((1, 2, T)))
    c = reg.register_candidate("f", OPT, "t")
    years = {y: {"trades": 58, "mean_bp": 2.5} for y in ("2022", "2023", "2024")}
    reg.record([_row("f", "validation", OPT, {"mean_bp": 2.539, "trades": 175, "by_year": years, "report": {"net": {"p_one_sided": 0.1039}}})], np.ones((1, 2, T)))
    (reg.path / "findings").mkdir()
    # the class name a finding carries in both cases: passed validation, or validation not significant
    (reg.path / "findings" / "fx.json").write_text(json.dumps({"id": "fx", "classification": "Promising but unvalidated", "candidate": c["candidate"],
                                                               "development": {"id": "e0000001"}, "family": "f", "holdout": None}))
    lab = I.Lab(reg.path, data=lambda: pytest.fail("the data must not be loaded: the holdout is refused before"))
    with pytest.raises(I.LabError, match="validation passed, and this one's did not") as e:
        I.spend_holdout(lab, "fx", I.CONFIRM)
    assert "p = 0.1039" in str(e.value)
    assert not any(a["split"] == "holdout" for a in reg.accesses()) and not reg.candidates("f")[0]["frozen"]


# ----------------------------------------------------------------------------- H4
def _family(reg: Registry, M: np.ndarray, family: str = "fam") -> list[dict]:
    specs = [{"kind": "options_plan", "plan": {"k": k}} for k in range(M.shape[1])]
    rows = [_row(family, "development", s, {"mean_bp": float(M[:, k].mean()), "trades": M.shape[0]}) for k, s in enumerate(specs)]
    return reg.record(rows, np.stack([M.T, M.T], axis=1))


def test_each_configuration_gets_its_own_family_wise_p_not_the_best_ones(tmp_path):
    rng = np.random.default_rng(1)
    M = rng.normal(0, 30, (800, 20))  # SYNTHETIC: column 0 has a real +12 bp edge, 19 columns are noise
    M[:, 0] += 12.0
    reg = Registry(tmp_path / "r")
    stored = _family(reg, M)
    ft = LS.family_test(reg, "fam")
    assert ft["spa_p"] < P.FAMILY_LEVEL
    # the best column's own adjusted p is the SPA p by construction (the share of resampled maxima at or above the maximum)
    assert ft["adjusted_p"][stored[0]["id"]] == ft["spa_p"]
    noise = max(range(1, 20), key=lambda k: M[:, k].mean())
    e = LB.evidence_from(reg, "fam", stored[noise]["id"])
    assert e.family_p == ft["adjusted_p"][stored[noise]["id"]] and e.family_p > 0.5  # the best-looking noise column is far from significant
    assert LB.evidence_from(reg, "fam", stored[0]["id"]).family_p == ft["spa_p"]


def test_reality_check_adjusted_p_is_never_below_the_spa_p_and_orders_with_the_statistic():
    rng = np.random.default_rng(5)
    M = rng.normal(0, 10, (400, 6))  # SYNTHETIC
    M[:, 2] += 3.0
    rc = LS.reality_check(M, draws=500)
    adj = np.array(rc["adjusted_p"])
    assert adj.min() == rc["spa_p"] and int(np.argmin(adj)) == 2
    t = M.mean(axis=0)
    assert all(adj[i] >= adj[j] for i in range(6) for j in range(6) if t[i] < t[j])


# ----------------------------------------------------------------------------- L3
def test_a_losing_configuration_is_not_stable_and_one_neighbour_is_not_enough(tmp_path):
    from strata.lab.strategy import normalise
    reg = Registry(tmp_path / "r")
    b0 = {"symbol": "SPY", "entry": {"type": "time", "at": "09:31"}, "direction": "long", "filters": [{"feature": "gap_bp", "max": -20}], "exit": {"at": "10:30"}}
    rows = []
    for val, mean in zip((-10, -20, -30), (4.0, -3.0, 5.0)):
        s = json.loads(json.dumps(b0))
        s["filters"][0]["max"] = val
        s = normalise(s)
        rows.append(_row("f", "development", s, {"mean_bp": mean, "trades": 200}, asset="underlying"))
    reg.record(rows, np.zeros((3, 2, 10)))
    st = RB.stability(reg, "f", b0, {"filters.0.max": [-10, -20, -30]})
    assert st["stable"] is False and st["share_positive"] == 1.0 and st["neighbours"] == 2  # own mean -3 bp
    s10 = json.loads(json.dumps(b0))
    s10["filters"][0]["max"] = -30
    st = RB.stability(reg, "f", s10, {"filters.0.max": [-20, -30]})  # one neighbour (-3 bp) only
    assert st["stable"] is False and st["neighbours"] == 1 and "at least 2" in st["reason"]


# ----------------------------------------------------------------------------- L5
def test_a_finding_carries_the_deflated_sharpe_with_the_program_trial_count(tmp_path):
    rng = np.random.default_rng(2)
    M = rng.normal(1.0, 20, (300, 4))  # SYNTHETIC
    reg = Registry(tmp_path / "r")
    specs = [{"symbol": "SPY", "entry": {"type": "time", "at": f"10:{10 * k:02d}"}, "direction": "long", "exit": {"at": "15:00"}} for k in range(4)]
    from strata.lab.strategy import normalise
    rows = [_row("f", "development", normalise(s), {"mean_bp": float(M[:, k].mean()), "trades": 300}, asset="underlying") for k, s in enumerate(specs)]
    stored = reg.record(rows, np.stack([M.T, M.T], axis=1))
    f = LB.build(reg, hypothesis="h", mechanism="m", family="f", team="t", evidence=LB.Evidence(dev_mean_bp=1.0), development_id=stored[0]["id"])
    ds = f.adjustment["deflated_sharpe"]
    assert ds["n_trials"] == 4 == f.adjustment["trials_program"] and ds["dsr"] is not None and 0.0 <= ds["dsr"] <= 1.0


# ----------------------------------------------------------------------------- M5
def test_no_new_family_is_opened_after_a_validation_of_the_investigation_was_seen(tmp_path):
    from tests.test_v13_lab_app_investigation import GAP, GAP_GRID, WORDS, synthetic_data
    from strata.lab import tools as TL
    lab = I.Lab(tmp_path / "lab", data=synthetic_data())
    inv = TL.call(lab, "lab_start", {"question": "q", "title": "t"})["investigation"]
    g = TL.call(lab, "lab_run_family", {"investigation": inv, "name": "gap-down", "base": GAP, "grid": GAP_GRID, **WORDS})
    assert "error" not in TL.call(lab, "lab_validate", {"investigation": inv, "family": "gap-down", "spec": g["centre"]["spec"]})
    late = TL.call(lab, "lab_run_family", {"investigation": inv, "name": "gap-down-late", "base": GAP, "grid": GAP_GRID, **WORDS})
    assert late["error"]["kind"] == "refused" and "after validation figures were seen" in late["error"]["message"]


def test_a_line_appended_by_a_writer_without_heads_is_uncovered_not_broken(tmp_path):
    # another process still running the code from before head files appends a correctly chained line and leaves the head alone
    import hashlib
    reg = Registry(tmp_path / "r")
    reg.record([_row("f", "development", OPT)], np.zeros((1, 2, T)))
    f = reg.path / "registry.jsonl"
    first = f.read_bytes().splitlines()[0]
    old_writer = {**json.loads(first), "seq": 2, "prev": hashlib.sha256(first).hexdigest()[:16], "id": "e0000002"}
    with open(f, "a") as fh:
        fh.write(json.dumps(old_writer, sort_keys=True, separators=(",", ":"), default=str) + "\n")
    v = Registry(reg.path).verify()["registry.jsonl"]
    assert v["intact"] is True and v["last_line_covered"] is False and v["uncovered_tail_lines"] == 1
