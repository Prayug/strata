"""V15, defect D: a class that says "consistent with" is not evidence of positive net value; a missing look-ahead check is not a pass; no resampled
p-value is 0. Every array and registry here is SYNTHETIC: none of these figures describe a market. Each rule has a positive control: something that
should pass does, so that a verdict that refuses everything would fail these tests."""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from strata.lab import data as D
from strata.lab import evidence15 as E15
from strata.lab import leaderboard as LB
from strata.lab import protocol as P
from strata.lab import stats as LS
from strata.lab import strategy as St
from strata.lab.registry import Registry, spec_hash

GOOD = dict(dev_mean_bp=6.0, dev_trades=500, dev_p=0.01, dev_excess_p=0.01, placebo_p=0.01, lookahead_ok=True, family_p=0.01, stable=True, dev_mean_bp_2x=5.0,
            val_mean_bp=2.0, val_p_bh=0.01, val_years_positive=2, val_trades=200, holdout_mean_bp=0.01, holdout_ci=[-3.0, 4.0], holdout_trades=120)
SPEC = {"symbol": "SPY", "entry": {"type": "time", "at": "10:00"}, "direction": "long", "exit": {"at": "15:00"}}


def judge(net, excess="market", **k):
    """`judge` on made-up trades; `excess` "market": the net less a market that did nothing (its own noise), None: no benchmark recorded."""
    net = np.asarray(net, float)
    if isinstance(excess, str):
        excess = net - np.random.default_rng(99).normal(0, 0.5, net.size)
    return E15.judge(k.pop("split", "holdout"), net, excess, unit="bp of the amount traded", meaningful=k.pop("meaningful", 1.0), audited=k.pop("audited", True),
                     min_trades=k.pop("min_trades", 30), benchmark="synthetic", benchmark_missing="none", **k)


def trades(mean, sd, n=300, seed=1):
    """n made-up trades whose sample mean and standard deviation are exactly these, so that a test does not hang on a draw."""
    x = np.random.default_rng(seed).normal(0, 1, n)
    return mean + sd * (x - x.mean()) / x.std()


# ----------------------------------------------------------------------------- the label and the evidence
def test_the_old_label_keeps_its_meaning_and_the_new_verdict_does_not_call_a_wide_range_evidence():
    assert LB.classify(LB.Evidence(**GOOD))[0] == "Survived historical validation"  # what the protocol of 2026-12-11 wrote, unchanged
    v = judge(trades(0.01, 30.0))
    lo, hi = v["against_zero"]["ci_95"]
    assert lo < -1 and hi > 1 and v["verdict"] == "insufficient evidence" and v["too_wide"] is True
    assert "nothing about the sign" in v["reasons"][0]


def test_a_real_effect_above_its_benchmark_is_positive_net_value():  # positive control
    v = judge(trades(6.0, 20.0))
    assert v["verdict"] == "positive net value" and v["against_zero"]["reading"] == "above zero" and v["against_benchmark"]["reading"] == "above zero"
    assert v["meaningful_size"]["estimate_reaches_it"] and v["against_zero"]["ci_95"][0] > 0 and v["against_zero"]["p_rule"] == "(1+k)/(1+n)"


@pytest.mark.parametrize("sd", [5.0, 20.0, 100.0, 1000.0])
def test_nothing_qualifies_by_being_consistent_with_a_wide_range(sd):
    """The wider the range, the more it is "consistent with"; no width turns a mean of nearly nothing into evidence."""
    v = judge(trades(0.01, sd))
    assert not v["verdict"].startswith("positive")


def test_the_verdicts_in_between_are_told_apart():
    assert judge(trades(-5.0, 10.0))["verdict"] == "negative"
    tiny = judge(trades(0.2, 0.5))
    assert tiny["against_zero"]["ci_95"][0] > 0 and tiny["against_zero"]["ci_95"][1] < 1.0
    assert tiny["verdict"].startswith("positive, smaller") or tiny["verdict"] == "no gain of a meaningful size"
    flat = judge(trades(0.0, 1.0))
    assert flat["verdict"] == "no gain of a meaningful size" and "any gain is smaller" in flat["reasons"][0]
    assert judge(trades(6.0, 20.0, n=12))["verdict"] == "insufficient evidence"
    drift = judge(trades(6.0, 20.0), excess=trades(0.1, 20.0, seed=3))  # the market did the same
    assert drift["verdict"] == "positive, not better than the benchmark"
    dev = judge(trades(6.0, 20.0), split="development")
    assert dev["verdict"] == "positive on development only" and dev["independent"] is False


def test_the_corrected_p_decides_and_not_the_raw_one():
    x = trades(3.0, 20.0)
    raw = judge(x)
    assert raw["verdict"] == "positive net value" and raw["against_zero"]["p_one_sided"] < 0.05
    many = judge(x, p_adjusted=0.4)
    assert many["verdict"] == "not distinguishable from zero" and "0.4000" in many["reasons"][0]


def test_a_matched_control_takes_the_place_of_the_stored_benchmark(lived):
    reg, dev = lived(ho=6.0)
    rows = {r["split"]: r for r in reg.rows()}
    assert E15.verdict(reg, dev)["verdict"] == "positive net value"
    same = {s: np.full(reg.trade_vector(r).size, 0.0) + trades(0.0, 5.0, n=reg.trade_vector(r).size, seed=9) for s, r in rows.items()}  # the control made as much
    v = E15.verdict(reg, dev, matched={"name": "entries at the same minute on random sessions", "excess": same})
    assert v["verdict"] == "positive, not better than the benchmark" and v["splits"]["holdout"]["benchmark"].startswith("entries at the same minute")
    with pytest.raises(ValueError, match="not one value for each"):
        E15.verdict(reg, dev, matched={"name": "x", "excess": {"holdout": np.zeros(3)}})


def test_a_vector_stored_twice_is_not_a_comparison_with_a_benchmark(tmp_path):
    reg = Registry(tmp_path / "lab")
    x = trades(6.0, 20.0, n=600)
    r = dict(team="T", family="f", role="research", asset="underlying", spec=St.normalise(SPEC), spec_hash=spec_hash(St.normalise(SPEC)), split="development", status="ok",
             data_fingerprint="synthetic", protocol=P.fingerprint(), metrics={"trades": 600, "mean_bp": 6.0})
    twice = reg.record([r], np.stack([x, x])[None])[0]
    v = E15.verdict(reg, twice["id"])["splits"]["development"]
    assert v["verdict"] == "positive against zero; no benchmark recorded" and "repeats its net result" in v["against_benchmark"]["why"]
    real = reg.record([{**r, "family": "g"}], np.stack([x, x - trades(1.0, 5.0, n=600, seed=4)])[None])[0]
    assert E15.verdict(reg, real["id"])["splits"]["development"]["verdict"] == "positive on development only"  # positive control


# ----------------------------------------------------------------------------- the whole verdict of a recorded configuration
@pytest.fixture()
def lived(tmp_path):
    """A registry with one candidate evaluated on all three splits, each with the mean asked for."""
    def make(dev=6.0, val=6.0, ho=None, sd=20.0):
        reg = Registry(tmp_path / f"r{len(list(tmp_path.iterdir()))}")
        s = St.normalise(SPEC)
        base = dict(team="T", family="f", role="research", asset="underlying", spec=s, spec_hash=spec_hash(s), status="ok", data_fingerprint="synthetic", protocol=P.fingerprint())

        def put(split, mean, n, seed, **k):
            x = trades(mean, sd, n=n, seed=seed)
            mkt = trades(0.0, 1.0, n=n, seed=seed + 50)
            return reg.record([{**base, **k, "split": split, "metrics": {"trades": n, "mean_bp": mean, "by_year": {}}}], np.stack([x, x - mkt])[None])[0]
        d = put("development", dev, 1200, 1)
        reg.register_candidate("f", SPEC, "T")
        if val is not None:
            put("validation", val, 700, 2)
        if ho is not None:
            put("holdout", ho, 480, 3, role="evaluation_officer")
        return reg, d["id"]
    return make


def test_the_overall_verdict_needs_both_later_splits(lived):
    assert E15.verdict(*lived(val=None))["verdict"] == "positive on development only"
    assert E15.verdict(*lived())["verdict"] == "positive on validation; holdout not evaluated"
    both = E15.verdict(*lived(ho=6.0))
    assert both["verdict"] == "positive net value" and both["basis"] == "holdout" and both["evidence_version"] == 15  # positive control
    one = E15.verdict(*lived(val=0.0, ho=6.0))
    assert one["verdict"] == "insufficient evidence" and "but validation says" in one["reasons"][-1]
    gone = E15.verdict(*lived(ho=-6.0))
    assert gone["verdict"] == "negative" and "opposite sign of development" in gone["reasons"][-1]


def test_a_finding_carries_the_verdict_beside_its_class(lived):
    reg, dev = lived(ho=0.01, sd=30.0)
    ev = LB.evidence_from(reg, "f", dev)
    f = LB.build(reg, hypothesis="h", mechanism="m", family="f", team="T", evidence=ev, development_id=dev)
    assert f.classification in P.CLASSES and f.evidence_15["evidence_version"] == 15 and f.evidence_15["verdict"] == "insufficient evidence"
    assert f.evidence_15["p_rule"] == "(1+k)/(1+n)" and f.evidence_15["splits"]["holdout"]["too_wide"] is True


# ----------------------------------------------------------------------------- the missing look-ahead check
@St.register_signal("v15_eng_b_peek")
def _peek(d, sym, params):
    b = d.symbols[sym]
    return np.where(b.close[:, 389] > b.open[:, 0], 30, -1), np.ones(len(d), int)


@St.register_signal("v15_eng_b_honest")
def _honest(d, sym, params):
    b = d.symbols[sym]
    return np.where(b.close[:, 28] > b.open[:, 0], 30, -1), np.ones(len(d), int)


@pytest.fixture(scope="module")
def bars():
    dates = [str(x) for x in np.arange(np.datetime64("2020-01-01"), np.datetime64("2021-12-31")) if np.is_busday(x)]
    g = np.random.default_rng(4)
    c = 100 * np.exp(np.cumsum(g.normal(0, 0.0005, (len(dates), D.MINUTES)), axis=1))
    o = np.concatenate([c[:, :1], c[:, :-1]], axis=1)
    return D.from_arrays(dates, {"SPY": np.stack([o, np.maximum(o, c) * 1.0003, np.minimum(o, c) * 0.9997, c, np.full_like(c, 1000.0)])}, label="SYNTHETIC v15 eng b")


REPLAY = {"kind": "replay", "audited": True, "passed": True, "reads_its_data": True}  # what the audit writes that also looks at the sessions a signal stays out of


def test_a_missing_check_never_passes_and_a_recorded_one_does(bars, tmp_path):
    assert LB.Evidence().lookahead_ok is None
    cls, why = LB.classify(LB.Evidence(**{**GOOD, "lookahead_ok": None}))
    assert cls == "Inconclusive" and "not audited" in why[0]
    assert LB.classify(LB.Evidence(**{**GOOD, "lookahead_ok": False}))[0] == "Rejected"

    reg = Registry(tmp_path / "lab")
    honest = {"symbol": "SPY", "entry": {"type": "custom", "name": "v15_eng_b_honest"}, "direction": "long", "exit": {"at": "15:00"}}
    x = np.full(400, np.nan)
    x[::2] = trades(5.0, 20.0, n=200)
    s = St.normalise(honest)
    row = dict(team="T", family="f", role="research", asset="underlying", spec=s, spec_hash=spec_hash(s), split="development", status="ok", data_fingerprint="synthetic",
               protocol=P.fingerprint(), metrics={"trades": 200, "mean_bp": 5.0})
    bare = reg.record([row], np.stack([x, x - 0.1])[None])[0]
    assert LB.lookahead_of(reg, bare)[0] is None and LB.evidence_from(reg, "f", bare["id"]).lookahead_ok is None
    assert E15.verdict(reg, bare["id"])["verdict"] == "not audited"
    # `lookahead_check: None` is what an unaudited grid row says about itself: not a pass either
    said = reg.record([{**row, "family": "g", "lookahead_check": None}], np.stack([x, x - 0.1])[None])[0]
    assert LB.lookahead_of(reg, said)[0] is None
    # positive control: the check of the full evaluation, by the lab itself, counts for the grid row of the same rules
    full = reg.record([{**row, "family": "h", "lookahead_check": REPLAY}], np.stack([x, x - 0.1])[None])[0]
    assert LB.lookahead_of(reg, full)[0] is True
    ok, basis = LB.lookahead_of(reg, reg.get(bare["id"]))
    assert ok is True and full["id"] in basis


def test_a_failed_check_of_the_same_rules_rejects_every_row_of_them(bars, tmp_path):
    reg = Registry(tmp_path / "lab")
    peek = {"symbol": "SPY", "entry": {"type": "custom", "name": "v15_eng_b_peek"}, "direction": "long", "exit": {"at": "eod"}}
    s = St.normalise(peek)
    x = trades(50.0, 20.0, n=300)
    row = dict(team="T", family="f", role="research", asset="underlying", spec=s, spec_hash=spec_hash(s), split="development", status="ok", data_fingerprint="synthetic",
               protocol=P.fingerprint(), metrics={"trades": 300, "mean_bp": 50.0})
    grid_row = reg.record([row], np.stack([x, x - 0.1])[None])[0]
    reg.record([{**row, "family": "g", "status": "invalid", "lookahead_check": {"passed": False}}], np.full((1, 2, 300), np.nan))
    ev = LB.evidence_from(reg, "f", grid_row["id"])
    assert ev.lookahead_ok is False and LB.classify(ev) == ("Rejected", ["failed a look-ahead check"])
    assert E15.verdict(reg, grid_row["id"])["verdict"] == "failed a look-ahead check"


def test_a_check_refused_on_validation_says_nothing_about_development_and_two_that_disagree_leave_it_open(tmp_path):
    """Six candidates of the V13 programme were refused on validation by a defect of the check itself, after passing it on development."""
    reg = Registry(tmp_path / "lab")
    s = {"symbol": "SPY", "entry": {"type": "custom", "name": "x"}}
    row = dict(team="T", family="f", spec=s, spec_hash=spec_hash(s), split="development", status="ok", metrics={})
    z = np.zeros((1, 2, 50))
    grid = reg.record([row], z)[0]
    reg.record([{**row, "split": "validation", "status": "failed", "lookahead_check": {"passed": False}}], z)
    assert LB.lookahead_of(reg, grid)[0] is False  # nothing else is known of these rules: the cautious reading
    good = reg.record([{**row, "lookahead_check": REPLAY}], z)[0]  # a pass of the check before the replay audit is a pass of a part, and no longer counts
    ok, basis = LB.lookahead_of(reg, grid)
    assert ok is True and good["id"] in basis
    reg.record([{**row, "status": "failed", "lookahead_check": {"passed": False}}], z)
    ok, basis = LB.lookahead_of(reg, grid)
    assert ok is None and "one failed" in basis and "one passed" in basis
    assert LB.lookahead_of(reg, good)[0] is True  # its own check is its own


def test_a_check_of_another_version_of_the_signal_is_not_a_check_of_this_one(tmp_path):
    reg = Registry(tmp_path / "lab")
    s = {"symbol": "SPY", "entry": {"type": "custom", "name": "x"}}
    row = dict(team="T", family="f", spec=s, spec_hash=spec_hash(s), split="development", status="ok", metrics={})
    z = np.zeros((1, 2, 50))
    reg.record([{**row, "signal_sha": "old", "lookahead_check": REPLAY}], z)
    new = reg.record([{**row, "signal_sha": "new"}], z)[0]
    assert LB.lookahead_of(reg, new)[0] is None
    same = reg.record([{**row, "signal_sha": "old"}], z)[0]
    assert LB.lookahead_of(reg, same)[0] is True  # positive control
    assert E15.signal_sha(_honest) != E15.signal_sha(_peek) and len(E15.signal_sha(_honest)) == 16


# ----------------------------------------------------------------------------- p-values that are never 0
def test_no_resampled_p_value_is_zero_and_the_record_says_which_rule_made_it():
    rng = np.random.default_rng(0)
    M = rng.normal(0, 10, (500, 5))
    M[:, 0] += 8.0
    out = LS.reality_check(M, draws=2_000)
    floor = 1 / 2_001
    assert out["rc_p"] == out["spa_p"] == out["adjusted_p"][0] == pytest.approx(floor) and min(out["adjusted_p"]) >= floor
    assert out["p_rule"] == "(1+k)/(1+n)" and out["p_version"] == 15
    assert LS.bootstrap_mean(M[:, 0], draws=2_000)["p_one_sided"] >= floor
    # the most draws can give is 1, never more
    assert max(LS.reality_check(rng.normal(-5, 1, (300, 3)), draws=500)["adjusted_p"]) <= 1.0


def test_the_corrected_rule_is_the_old_one_plus_one_draw():
    """(1+k)/(1+n) and k/n differ by less than 1/n: the correction removes the impossible 0 and moves nothing else."""
    rng = np.random.default_rng(3)
    M = rng.normal(0, 10, (400, 8)) + 0.4
    out = LS.reality_check(M, draws=1_000)
    k = out["spa_p"] * 1001 - 1
    assert k == pytest.approx(round(k)) and abs(out["spa_p"] - round(k) / 1000) < 1 / 1000


def test_the_family_test_keeps_its_size_under_the_corrected_rule():
    """60 families of noise at the 10% level: about 6 are expected to be called significant, not none and not half."""
    hits = 0
    for seed in range(60):
        M = np.random.default_rng(1000 + seed).normal(0, 10, (250, 6))
        hits += LS.reality_check(M, draws=400, seed=seed)["spa_p"] < 0.10
    assert 1 <= hits <= 14


def test_the_verdict_can_be_read_without_writing_anything(lived):
    reg, dev = lived()
    before = {f.name: f.stat().st_size for f in reg.path.iterdir() if f.is_file()}
    E15.verdict(Registry(reg.path, readonly=True), dev)
    assert before == {f.name: f.stat().st_size for f in reg.path.iterdir() if f.is_file()}
    assert SimpleNamespace(**E15.verdict(reg, dev)).protocol == "shares-15"


# ----------------------------------------------------------------------------- the review of 2026-12-24: ways a rule without value came out as "positive"
def share_row(reg, family, spec, split, net, exc, **k):
    s = St.normalise(spec)
    m = {"trades": int(np.isfinite(net).sum()), "mean_bp": float(np.nanmean(net)), "mean_bp_2x": float(np.nanmean(net)) - 1, "by_year": {}}
    row = dict(team="T", family=family, role="research", asset="underlying", spec=s, spec_hash=spec_hash(s), split=split, status="ok", data_fingerprint="synthetic", protocol=P.fingerprint(), metrics=m)
    return reg.record([{**row, **k}], np.stack([net, exc])[None])[0]


def three_splits(reg, spec=SPEC, family="f", mean=6.0, less=lambda x: x - 0.5, seed=1, upto=3):
    """A rule that made the same on every split, registered after development. Returns its development evaluation."""
    dev = None
    for i, split in enumerate(("development", "validation", "holdout")[:upto]):
        x = trades(mean, 20.0, n=600, seed=seed + i)
        r = share_row(reg, family, spec, split, x, less(x))
        if dev is None:
            dev = r
            reg.register_candidate(family, spec, "T")
    return dev


@pytest.mark.parametrize("less, why", [(lambda x: x, "repeats its net result"), (lambda x: x * 1.000001, "repeats its net result"), (lambda x: x + 1.0, "result before its costs"),
                                       (lambda x: 0.8 * x, "multiple of its net result")], ids=["net", "net times 1.000001", "gross", "a share of the net"])
def test_an_excess_that_compares_with_nothing_is_no_benchmark(tmp_path, less, why):
    reg = Registry(tmp_path / "lab")
    dev = three_splits(reg, less=less)
    v = E15.verdict(reg, dev["id"])
    assert v["verdict"] != "positive net value" and why in v["splits"]["holdout"]["against_benchmark"]["why"]
    # nor does it pass as a matched control given by hand
    good = three_splits(Registry(tmp_path / "two"), seed=1)
    two = Registry(tmp_path / "two")
    assert E15.verdict(two, good["id"])["verdict"] == "positive net value"  # positive control: the same amount off every trade is what a clock rule's benchmark is
    with pytest.raises(ValueError, match="compares the rule with nothing"):
        E15.verdict(two, good["id"], matched={"name": "x", "excess": {"holdout": less(two.trade_vector("e0000003"))}})


def test_the_comparison_with_the_benchmark_is_corrected_for_the_other_candidates_too(tmp_path):
    reg = Registry(tmp_path / "lab")
    minute = lambda k: {**SPEC, "entry": {"type": "time", "at": 30 + k}, "filters": [{"feature": f, w: 0.0} for f, w in (("gap_bp", "min"), ("prev_return_bp", "max"), ("streak", "min"))[:k % 4]],
                        "direction": "long" if k < 12 else "short"}
    lucky = None
    for k in range(12):
        x = trades(6.0, 20.0, n=600, seed=k)
        e = trades(1.75 if k == 0 else 0.0, 20.0, n=600, seed=50 + k)  # against its benchmark the first is good luck: p about 0.02 alone, among twelve nothing
        share_row(reg, f"f{k}", minute(k), "development", x, x - 0.5)
        if k % 4 < 4 and len([c for c in reg.candidates() if c["spec"]["filters"] == St.normalise(minute(k))["filters"]]) < 3:
            reg.register_candidate(f"f{k}", minute(k), "T")
        r = share_row(reg, f"f{k}", minute(k), "validation", x, e)
        lucky = lucky or r
    dev = reg.rows(family="f0", split="development")[0]
    val = E15.verdict(reg, dev["id"])["splits"]["validation"]
    b = val["against_benchmark"]
    assert b["p_one_sided"] < 0.05 < b["p_adjusted"] and val["verdict"] == "positive, not better than the benchmark"


def test_a_correction_that_is_due_and_missing_is_not_replaced_by_the_raw_p(tmp_path):
    reg = Registry(tmp_path / "lab")
    x = trades(6.0, 20.0, n=600)
    dev = share_row(reg, "f", SPEC, "development", x, x - 0.5)
    share_row(reg, "f", SPEC, "validation", x, x - 0.5)  # nobody put it forward
    v = E15.verdict(reg, dev["id"])
    assert v["verdict"] == "insufficient evidence" and "no candidate line" in v["reasons"][0]


def test_the_corrections_reach_into_the_older_record_and_a_wrong_path_is_refused(tmp_path):
    old = Registry(tmp_path / "old")
    g = np.random.default_rng(8)
    for k in range(30):
        s = {**SPEC, "entry": {"type": "time", "at": 40 + k}, "direction": "long" if k % 2 else "short", "exit": {"at": "15:00"}}
        n = St.normalise(s)
        for split in ("development", "validation", "holdout"):
            p = {"p_one_sided": (k + 1) / 31}  # stored with the row, as a full evaluation stores it
            share_row(old, f"o{k}", s, split, g.normal(0, 20, 600), g.normal(0, 20, 600), metrics={"trades": 600, "mean_bp": 0.0, "by_year": {}, "report": {"net": p, "excess": p}})
        old._append("candidates.jsonl", [{"event": "candidate", "candidate": f"c-{spec_hash(n)}", "time": "t", "family": f"o{k}", "team": "T", "spec": n, "spec_hash": spec_hash(n),
                                          "development_evaluation": old.rows(family=f"o{k}")[0]["id"], "holdout_spent": False}])
    mine = {**SPEC, "entry": {"type": "or_break", "minutes": 30}, "direction": "follow"}
    alone, follows = Registry(tmp_path / "alone"), Registry(tmp_path / "follows", archives=[old.path])
    a, b = (three_splits(r, mine, mean=2.2, less=lambda x: x - 0.05) for r in (alone, follows))
    va, vb = E15.verdict(alone, a["id"]), E15.verdict(follows, b["id"])
    assert "over 31 candidates" in vb["splits"]["validation"]["correction"] and "over 31 strategies" in vb["splits"]["holdout"]["correction"]
    assert vb["splits"]["holdout"]["p_adjusted"] == pytest.approx(min(1.0, 31 * va["splits"]["holdout"]["p_adjusted"]))
    assert va["verdict"] == "positive net value" != vb["verdict"] and not vb["verdict"].startswith("positive")
    assert "follows no older record" in va["reasons"][-1]  # and the one that counts itself alone says so
    again = Registry(tmp_path / "follows")  # whoever opens it later is not told, and counts the older record all the same
    assert [p.resolve() for p in again.archives] == [old.path.resolve()] and E15.verdict(again, b["id"])["verdict"] == vb["verdict"]
    f = LB.build(again, hypothesis="h", mechanism="m", family="f", team="T", evidence=LB.evidence_from(again, "f", b["id"]), development_id=b["id"])
    assert f.configurations_tested_program == 31 == f.adjustment["trials_program"]
    with pytest.raises(FileNotFoundError, match="holds no registry.jsonl"):
        Registry(tmp_path / "typo", archives=[tmp_path / "odl"])
    (tmp_path / "old").rename(tmp_path / "gone")
    lost = E15.verdict(Registry(tmp_path / "follows"), b["id"])
    assert lost["verdict"] == "insufficient evidence" and lost["corrections_over"]["not_counted"]


def test_a_spent_holdout_is_not_read_as_evidence(tmp_path):
    reg = Registry(tmp_path / "lab")
    three_splits(reg)
    late = three_splits(reg, {**SPEC, "exit": {"at": "15:05"}}, family="later", seed=20)
    v = E15.verdict(reg, late["id"])
    assert v["basis"] == "validation" and v["verdict"] == "positive on validation; holdout not evaluated" and "its holdout is spent" in " ".join(v["reasons"])
    assert v["splits"]["holdout"]["independent"] is False


def test_the_evaluations_of_a_finding_are_the_ones_it_says_they_are(tmp_path):
    reg = Registry(tmp_path / "lab")
    dev = three_splits(reg, upto=2)
    other = share_row(reg, "g", {**SPEC, "entry": {"type": "time", "at": "11:00"}}, "validation", trades(9.0, 20.0, n=600), trades(9.0, 20.0, n=600))
    ev = LB.evidence_from(reg, "f", dev["id"])
    ok = LB.build(reg, hypothesis="h", mechanism="m", family="f", team="T", evidence=ev, development_id=dev["id"], validation_id="e0000002")  # positive control
    assert ok.validation["id"] == "e0000002" and ev.verdict_15["basis"] == "validation" and ev.verdict_15["verdict"] == ok.evidence_15["verdict"]
    for ask in (lambda: LB.build(reg, hypothesis="h", mechanism="m", family="f", team="T", evidence=ev, development_id=dev["id"], validation_id=other["id"]),
                lambda: LB.evidence_from(reg, "f", "e0000002"), lambda: LB.evidence_from(reg, "g", dev["id"]), lambda: E15.verdict(reg, "e0000002")):
        with pytest.raises(P.ProtocolError):
            ask()


def test_a_class_needs_the_comparison_with_drift_and_the_listing_shows_the_verdict_beside_it(tmp_path):
    assert LB.classify(LB.Evidence(**GOOD))[0] == "Survived historical validation"  # positive control
    cls, why = LB.classify(LB.Evidence(**{**GOOD, "dev_excess_p": None}))
    assert cls == "Inconclusive" and "not compared with the market's drift" in why[0]
    reg = Registry(tmp_path / "lab")
    dev = three_splits(reg)
    LB.save(reg, LB.build(reg, hypothesis="h", mechanism="m", family="f", team="T", evidence=LB.evidence_from(reg, "f", dev["id"]), development_id=dev["id"], fid="x"))
    assert LB.listing(reg)[0]["verdict_15"] == "positive net value" and LB.listing(reg)[0]["verdict_basis"] == "holdout"
    from strata.lab.investigate import _fifteen
    said = _fifteen(E15.verdict(reg, dev["id"]))
    assert "bp" not in said and "holdout" in said  # the assistant reads this sentence: no figure of the holdout stands in it


def test_only_the_audit_that_looks_at_every_session_passes_a_signal(tmp_path):
    reg = Registry(tmp_path / "lab")
    s = {"symbol": "SPY", "entry": {"type": "custom", "name": "x"}}
    row = dict(team="T", family="f", spec=s, spec_hash=spec_hash(s), split="development", status="ok", metrics={})
    z = np.zeros((1, 2, 50))
    say = lambda c: LB.lookahead_of(reg, reg.record([{**row, "family": str(c), "spec": {**s, "n": str(c)}, "spec_hash": spec_hash({**s, "n": str(c)}), "lookahead_check": c}], z)[0])
    assert say(REPLAY)[0] is True
    assert say({"passed": True})[0] is None and "only in part" in say({"passed": True, "again": 1})[1]
    assert say({"kind": "replay", "audited": False, "passed": False, "reason": "not audited: the evaluation failed"})[0] is None
    assert say({"passed": False})[0] is False and say({"kind": "replay", "audited": True, "passed": False})[0] is False



def test_a_refusal_by_the_older_check_on_validation_does_not_turn_its_pass_on_development_into_a_failure(tmp_path):
    reg = Registry(tmp_path / "lab")
    s = {"symbol": "SPY", "entry": {"type": "custom", "name": "x"}}
    row = dict(team="T", family="f", spec=s, spec_hash=spec_hash(s), split="development", status="ok", metrics={})
    z = np.zeros((1, 2, 50))
    dev = reg.record([{**row, "lookahead_check": {"passed": True}}], z)[0]
    reg.record([{**row, "split": "validation", "status": "failed", "lookahead_check": {"passed": False}}], z)
    ok, basis = LB.lookahead_of(reg, dev)
    assert ok is None and "one passed in part" in basis  # not audited; it read "failed" while the pass of a part was simply left out
    other = reg.record([{**row, "family": "g", "spec": {**s, "n": 1}, "spec_hash": "another", "split": "validation", "lookahead_check": {"passed": False}}], z)[0]
    assert LB.lookahead_of(reg, other)[0] is False  # positive control: its own failure stands
