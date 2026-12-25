"""V15, defect F: what is counted as the search, and what is laid side by side in one test. SYNTHETIC vectors and registries: no figure describes a market.
Every rule has a positive control beside it: what should be found, lined up or allowed is."""
from __future__ import annotations

import json
import os

import numpy as np
import pytest

from strata.lab import data as D
from strata.lab import leaderboard as LB
from strata.lab import merge as MG
from strata.lab import protocol as P
from strata.lab import stats as LS
from strata.lab import strategy as St
from strata.lab.registry import MAX_FAILED_VALIDATIONS, Registry, combined, dates_sha, spec_hash, trades_sha

rng = np.random.default_rng(12)


def spec(i, exit_="15:00"):
    return St.normalise({"symbol": "SPY", "entry": {"type": "time", "at": f"{10 + i // 60}:{i % 60:02d}"}, "direction": "long", "exit": {"at": exit_}})


def row(family, s, vec, split="development", fp="synthetic", **k):
    n = int(np.isfinite(vec).sum())
    return {"team": "T", "family": family, "role": "research", "asset": "underlying", "spec": s, "spec_hash": spec_hash(s), "split": split, "status": "ok", "data_fingerprint": fp,
            "protocol": P.fingerprint(), "metrics": {"trades": n, "mean_bp": float(np.nanmean(vec)) if n else None, "by_year": {}}, **k}


def put(reg, family, s, vec, dates=None, **k):
    return reg.record([row(family, s, vec, **k)], np.stack([vec, vec])[None], dates=dates)[0]


def weekdays(start, n):
    return [str(d) for d in np.busday_offset(start, np.arange(n), roll="forward")]


# ----------------------------------------------------------------------------- side by side, day by day
def test_vectors_of_equal_length_are_not_the_same_days(tmp_path):
    reg = Registry(tmp_path / "lab")
    x = rng.normal(1, 10, 300)
    put(reg, "f", spec(0), x)
    put(reg, "f", spec(1), x, fp="another data revision")
    ft = LS.family_test(reg, "f")
    assert ft["spa_p"] is None and "cannot be lined up day by day" in ft["error"] and ft["trials"] == 2
    assert LB.evidence_from(reg, "f", "e0000001").family_p is None  # a test that was not made is not passed
    put(reg, "g", spec(2), x)
    put(reg, "g", spec(3), x[::-1].copy())
    ok = LS.family_test(reg, "g")  # positive control: one data revision and split
    assert "error" not in ok and ok["columns"] == 2 and ok["aligned"]["basis"] == "one data revision and split" and 0 < ok["spa_p"] <= 1


def test_two_data_revisions_are_lined_up_by_the_dates_the_record_names(tmp_path):
    reg = Registry(tmp_path / "lab")
    days = weekdays("2016-01-04", 320)
    truth = rng.normal(0, 10, 320)
    put(reg, "f", spec(0), truth[:300], dates=days[:300], fp="old prices")
    put(reg, "f", spec(1), -truth[20:320], dates=days[20:320], fp="new prices")
    M, how = LS.align(reg, reg.rows(family="f"))
    assert how == {"basis": "session dates", "sessions": 280, "left_out": 20} and np.allclose(M[:, 0], -M[:, 1], atol=1e-4)  # by position they would be unrelated
    ft = LS.family_test(reg, "f")
    assert ft["columns"] == 2 and ft["spa_p"] is not None and ft["aligned"]["left_out"] == 20
    put(reg, "f", spec(2), truth[:300], dates=weekdays("2019-01-02", 300), fp="other years")
    assert "sessions in common" in LS.family_test(reg, "f")["error"]


def test_dollars_and_basis_points_are_not_put_in_one_test(tmp_path):
    reg = Registry(tmp_path / "lab")
    x = rng.normal(1, 10, 300)
    put(reg, "f", spec(0), x)
    s = {"kind": "options_plan", "plan": {"legs": []}}
    put(reg, "f", s, x, asset="options")
    assert "in dollars" in LS.family_test(reg, "f")["error"]


def test_the_dates_of_a_vector_are_covered_by_the_record(tmp_path):
    reg = Registry(tmp_path / "lab")
    days = weekdays("2016-01-04", 50)
    r = put(reg, "f", spec(0), rng.normal(0, 1, 50), dates=days)
    assert reg.sessions_of(r) == days and r["vector"]["dates"] == dates_sha(days) and reg.verify()["session_dates"] == {"checked": 1, "intact": True}
    for bad in (days[:-1], [days[1], days[0], *days[2:]], [days[0]] * 50):
        with pytest.raises(ValueError, match="one session per value"):
            put(reg, "f", spec(1), rng.normal(0, 1, 50), dates=bad)
    f = next((reg.path / "vectors").glob("dates-*.json"))
    f.write_text(json.dumps(weekdays("2017-01-02", 50)))
    out = reg.verify()
    assert out["session_dates"]["intact"] is False and out["intact"] is False


# ----------------------------------------------------------------------------- a configuration, a rerun, a rename
def test_a_rerun_adds_neither_a_trial_nor_a_column(tmp_path):
    reg = Registry(tmp_path / "lab")
    X = rng.normal(0, 10, (300, 4))
    for i in range(4):
        put(reg, "f", spec(i), X[:, i])
    before = LS.family_test(reg, "f")
    for _ in range(3):
        put(reg, "f", spec(2), X[:, 2], note="rerun of e0000003")
    after = LS.family_test(reg, "f")
    assert (before["columns"], after["columns"], after["configurations"], after["evaluations"], after["reruns"]) == (4, 4, 4, 7, 3) and reg.trials("f") == 4
    assert after["spa_p"] == before["spa_p"] and after["adjusted_p"]["e0000003"] == after["adjusted_p"]["e0000007"] == before["adjusted_p"]["e0000003"]
    put(reg, "f", spec(9), rng.normal(0, 10, 300))  # positive control: another configuration does
    assert LS.family_test(reg, "f")["columns"] == 5 and reg.trials("f") == 5


def test_a_second_evaluation_that_comes_out_otherwise_is_said_and_the_larger_p_is_used(tmp_path):
    reg = Registry(tmp_path / "lab")
    good, poor = rng.normal(3, 10, 300), rng.normal(0, 10, 300)
    first = put(reg, "f", spec(0), poor)
    put(reg, "f", spec(0), good)
    ft = LS.family_test(reg, "f")
    assert ft["conflicting"] == [first["spec_hash"]] and ft["columns"] == 2
    assert LS.own_family_p(ft, reg, "f", first) == max(ft["adjusted_p"].values())


@pytest.mark.parametrize("respelled", [False, True], ids=["the same rules", "the same trades under other rules"])
def test_a_renamed_family_is_found_and_keeps_the_search_it_came_from(tmp_path, respelled):
    reg = Registry(tmp_path / "lab")
    M = np.random.default_rng(5).normal(0, 10, (600, 60))
    k = int(M.mean(axis=0).argmax())
    for i in range(60):
        put(reg, "search", spec(i), M[:, i])
    again = put(reg, "a new idea", spec(k, "15:01") if respelled else spec(k), M[:, k])
    alone = LS.own_family_p(LS.family_test(reg, "a new idea"), reg, "a new idea", again)
    p, elsewhere = LS.searched_family_p(reg, "a new idea", again)
    assert alone < 0.05 < p and elsewhere == {"search": p} and LB.evidence_from(reg, "a new idea", again["id"]).family_p == p
    assert [t["twin"] for t in reg.twins(again)] == ["same trades" if respelled else "same rules"]
    assert (list(reg.renamed().values()) == [["a new idea", "search"]]) is not respelled
    fresh = put(reg, "really new", spec(61), np.random.default_rng(6).normal(4, 10, 600))  # positive control: a family of its own is not touched
    assert reg.twins(fresh) == [] and LB.evidence_from(reg, "really new", fresh["id"]).family_p < 0.05


# ----------------------------------------------------------------------------- validation: once, and not until it passes
# A program that behaves otherwise from one call to the next without being another program: it reads its mood outside itself, where its identity (its code and all it
# carries, `strategy.Signal`) does not reach. A signal whose code or tables were changed is not the candidate any more and is refused before it is asked.
MOOD = "STRATA_TEST_V15_MOOD"


@St.register_signal("v15_eng_b_moody")
def _moody(d, sym, params):
    if os.environ.get(MOOD) == "fail":
        raise RuntimeError("not today")
    b = d.symbols[sym]
    return np.where(b.close[:, 28] > b.open[:, 0], 30, -1), np.full(len(d), -1 if os.environ.get(MOOD) == "short" else 1)


@pytest.fixture(scope="module")
def bars():
    dates = [str(x) for x in np.arange(np.datetime64("2021-01-01"), np.datetime64("2023-12-31")) if np.is_busday(x)]
    g = np.random.default_rng(4)
    c = 100 * np.exp(np.cumsum(g.normal(0, 0.0005, (len(dates), D.MINUTES)), axis=1))
    o = np.concatenate([c[:, :1], c[:, :-1]], axis=1)
    return D.from_arrays(dates, {"SPY": np.stack([o, np.maximum(o, c) * 1.0003, np.minimum(o, c) * 0.9997, c, np.full_like(c, 1000.0)])}, label="SYNTHETIC v15 eng b search")


@pytest.fixture()
def moody(bars, tmp_path, monkeypatch):
    monkeypatch.setenv(MOOD, "")
    St._audits.clear()
    reg = Registry(tmp_path / "lab")
    s = {"symbol": "SPY", "entry": {"type": "custom", "name": "v15_eng_b_moody"}, "direction": "long", "exit": {"at": "15:00"}}
    St.evaluate(s, bars, registry=reg, team="T", family="f", full=False)
    c = reg.register_candidate("f", s, "T")

    def validate(mood=""):
        monkeypatch.setenv(MOOD, mood)
        St._audits.clear()  # as another process would, which has no audit of it yet
        return St.evaluate(s, bars, "validation", registry=reg, team="T", family="f", full=False)
    return reg, c, validate


def test_the_first_validation_with_figures_is_the_one_that_counts(moody):
    reg, c, validate = moody
    first = validate()
    second = validate("short")  # the same program answered otherwise, and was validated again
    assert first["metrics"]["mean_bp"] != second["metrics"]["mean_bp"]
    bh = LS.validation_bh(reg)[c["candidate"]]
    assert bh["evaluation"] == first["id"] and bh["evaluations"] == 2
    ev = LB.evidence_from(reg, "f", c["development_evaluation"])
    assert ev.val_mean_bp == first["metrics"]["mean_bp"] and reg.accesses()[-1]["repeat_of"] == first["id"]


def test_a_validation_that_fails_is_not_tried_until_it_passes(moody):
    reg, c, validate = moody
    for _ in range(MAX_FAILED_VALIDATIONS):
        with pytest.raises(RuntimeError):
            validate("fail")
    with pytest.raises(P.ProtocolError, match="failed or was interrupted 2 times"):
        validate()
    assert [a["outcome"] for a in reg.accesses()] == ["allowed", "aborted", "allowed", "aborted", "refused"]
    assert LS.validation_bh(reg)[c["candidate"]]["p"] is None


def test_one_failure_is_forgiven(moody):  # positive control
    reg, c, validate = moody
    with pytest.raises(RuntimeError):
        validate("fail")
    assert validate()["status"] == "ok" and reg.accesses()[-1]["attempts_without_figures"] == 1


def test_an_interrupted_validation_counts_as_an_attempt(moody):
    """A process killed in the middle leaves an allowed request and nothing after it."""
    reg, c, validate = moody
    for _ in range(MAX_FAILED_VALIDATIONS):
        reg.authorize("validation", "research", "f", c["spec_hash"], "T")
    with pytest.raises(P.ProtocolError, match="interrupted"):
        validate()


def test_a_holdout_that_fails_is_not_tried_until_it_passes_either(bars, moody):
    reg, c, validate = moody
    validate()
    reg.freeze(c["candidate"], by="officer", review="review 1")
    ask = lambda: reg.authorize("holdout", "evaluation_officer", "f", c["spec_hash"], "T")
    fail = lambda: reg.aborted("holdout", "evaluation_officer", "f", c["spec_hash"], "T", c["candidate"], "not today")
    ask(), fail()
    ask(), fail()  # one failure is forgiven: the second request is allowed
    with pytest.raises(P.ProtocolError, match="failed 2 times without figures"):
        ask()


def test_the_limit_of_candidates_holds_under_other_family_names(tmp_path):
    reg = Registry(tmp_path / "lab")
    X = np.random.default_rng(7).normal(1, 10, (200, 5))
    for i in range(4):
        put(reg, f"name-{i}", spec(i), X[:, i])
    for i in range(P.MAX_CANDIDATES_PER_FAMILY):
        reg.register_candidate(f"name-{i}", spec(i), "T")
    with pytest.raises(P.ProtocolError, match="one hypothesis family"):
        reg.register_candidate("name-3", spec(3), "T")


# ----------------------------------------------------------------------------- the whole search over several records
def test_the_search_is_counted_over_the_old_record_and_the_new_ones_without_touching_either(tmp_path):
    M = np.random.default_rng(3).normal(0, 10, (300, 50))
    teams = [Registry(tmp_path / t / "registry") for t in "AB"]
    for i in range(20):
        put(teams[0], "one", spec(i), M[:, i], dates=weekdays("2016-01-04", 300))
    for i in range(15, 30):
        put(teams[1], "two", spec(i), M[:, i])
    MG.merge([t.path for t in teams], tmp_path / "old")
    new = Registry(tmp_path / "new")
    for i in range(25, 35):
        put(new, "three", spec(i), M[:, i])
    put(new, "three", spec(40), M[:, 30])  # other rules, the trades of spec 30
    put(new, "three", spec(34), M[:, 34])  # a rerun
    files = lambda p: {str(f.relative_to(p)): (f.stat().st_size, f.stat().st_mtime_ns) for f in p.rglob("*") if f.is_file()}
    was = files(tmp_path / "old"), files(new.path)
    out = combined([tmp_path / "old", new.path])
    assert (files(tmp_path / "old"), files(new.path)) == was
    assert out["configurations"] == 36 and out["rows"] == 47 and out["with_figures"] == 47  # 30 of the old record, 25-34 here (5 of them known), and spec 40
    assert out["configurations_in_more_than_one_record"] == 5 and out["distinct_trades"] == {"development": 35}
    assert out["configurations_with_the_trades_of_another"] == 1 and [r["merged_program"] for r in out["records"]] == [True, False]
    nothing = combined([tmp_path / "nowhere"])
    assert nothing["rows"] == 0 and not (tmp_path / "nowhere").exists()
    with pytest.raises(P.ProtocolError, match="read only"):
        Registry(new.path, readonly=True).register_candidate("three", spec(26), "T")
    old = Registry(tmp_path / "old")
    assert old.verify()["intact"] is True and old.verify()["session_dates"] == {"checked": 1, "intact": True}
    assert old.sessions_of("A/e0000001") == weekdays("2016-01-04", 300) and old.sessions_of("B/e0000001") is None


def test_a_new_registry_counts_the_record_it_follows_in_its_corrections(tmp_path):
    M = np.random.default_rng(3).normal(0, 10, (300, 60))
    old = Registry(tmp_path / "old")
    for i in range(50):
        put(old, "one", spec(i), M[:, i])
    x = np.random.default_rng(4).normal(1.2, 10, 300)
    alone, follows = Registry(tmp_path / "a"), Registry(tmp_path / "b", archives=[old.path])
    a, b = put(alone, "f", spec(70), x), put(follows, "f", spec(70), x)
    pa, pb = LS.program_deflated(alone, a["id"]), LS.program_deflated(follows, b["id"])
    assert pa["trials"] == 1 and pb["trials"] == 51 and len(pb["trials_counted_over"]) == 2
    adj = LB.program_adjustment(follows, b)
    assert adj["trials_program"] == 51 and adj["trials_this_registry"] == 1 and adj["scope"].startswith("this registry and the older")
    assert LB.program_adjustment(alone, a)["trials_program"] == 1


def test_a_holdout_seen_in_the_older_record_is_not_given_back_by_a_new_registry(tmp_path):
    x = np.random.default_rng(4).normal(1.2, 10, 300)
    old = Registry(tmp_path / "old")
    put(old, "one", spec(3), x)
    put(old, "one", spec(3), x, split="holdout", role="evaluation_officer")
    alone, follows = Registry(tmp_path / "a"), Registry(tmp_path / "b", archives=[old.path])
    for reg in (alone, follows):
        put(reg, "f", spec(4), x + 1)  # the same rule at another minute
    assert follows.register_candidate("f", spec(4), "T")["holdout_spent"] is True
    assert alone.register_candidate("f", spec(4), "T")["holdout_spent"] is False  # what a registry that is not told of the older record believes


def test_two_protocol_versions_with_one_calendar_are_one_calendar_and_another_is_not():
    from strata.lab.registry import SAME_SPLITS, split_rule
    assert len({split_rule(f) for f in SAME_SPLITS}) == 1 and split_rule("0123456789ab") == "0123456789ab"
    if P.SPLITS["underlying"]["validation"][0].isoformat() == "2022-01-03":  # the splits of 2026-12-11 still hold
        assert split_rule(P.fingerprint()) in {split_rule(SAME_SPLITS[0]), split_rule(P.fingerprint())}


def test_an_old_record_reads_and_verifies_as_it_was_written(tmp_path):
    """Rows as V13 wrote them (no dates, no unit, no rule named) stay valid beside new ones, and their lines are not changed."""
    reg = Registry(tmp_path / "lab")
    x = rng.normal(0, 10, 100)
    put(reg, "f", spec(0), x)
    line = (reg.path / "registry.jsonl").read_bytes()
    put(reg, "f", spec(1), x + 1, dates=weekdays("2016-01-04", 100))
    assert (reg.path / "registry.jsonl").read_bytes().startswith(line) and reg.verify()["intact"] is True
    assert reg.sessions_of("e0000001") is None and reg.sessions_of("e0000002") is not None
    assert LS.family_test(reg, "f")["columns"] == 2  # one data revision and split: the same sessions, named or not


def test_the_same_trades_hash_the_same_and_a_break_even_trade_is_a_trade():
    x = np.full(50, np.nan)
    x[[3, 9]] = 1.0, -2.0
    y = x.copy()
    y[20] = 0.0
    assert trades_sha(x) == trades_sha(x + 1e-6) and trades_sha(x) != trades_sha(y) and trades_sha(np.full(50, np.nan)) is None


# ----------------------------------------------------------------------------- the review of 2026-12-24: ways around the count, the caps and the holdout
def test_a_validation_that_failed_is_in_the_correction_and_two_teams_share_the_larger_p(moody, tmp_path):
    reg, c, validate = moody
    x = np.random.default_rng(1).normal(2, 10, 300)
    put(reg, "good", spec(5), x)
    reg.register_candidate("good", spec(5), "T")
    put(reg, "good", spec(5), x, split="validation")
    alone = LS.validation_bh(reg)[f"c-{spec_hash(spec(5))}"]
    with pytest.raises(RuntimeError):
        validate("fail")
    bh = LS.validation_bh(reg)
    both = bh[f"c-{spec_hash(spec(5))}"]
    assert (alone["candidates_in_adjustment"], both["candidates_in_adjustment"]) == (1, 2) and both["p_bh"] == pytest.approx(2 * alone["p_bh"]) and bh[c["candidate"]]["p_bh"] is None
    # one rule validated by two teams on two data revisions: one hypothesis, and the better of its two p-values is not the one that counts
    teams = [Registry(tmp_path / t / "registry") for t in "AB"]
    for t, mean in zip(teams, (4.0, 0.3)):
        for split in ("development", "validation"):
            put(t, "f", spec(7), np.random.default_rng(2).normal(mean, 10, 300), split=split)
            if split == "development":
                t.register_candidate("f", spec(7), "T")
    ps = [next(iter(LS.validation_bh(t).values()))["p"] for t in teams]
    MG.merge([t.path for t in teams], tmp_path / "m")
    m = LS.validation_bh(Registry(tmp_path / "m"))
    assert ps[0] < 0.01 < ps[1] and {v["p_bh"] for v in m.values()} == {max(ps)} and len(m) == 2


def test_rules_that_raised_are_part_of_the_search(tmp_path):
    reg = Registry(tmp_path / "lab")
    x = np.random.default_rng(3).normal(1.3, 10, 300)
    put(reg, "f", spec(0), x)
    alone = LS.family_test(reg, "f")
    for i in range(1, 100):
        reg.record([{**row("f", spec(i), np.full(300, np.nan)), "status": "failed"}], np.full((1, 2, 300), np.nan))
    ft = LS.family_test(reg, "f")
    assert alone["spa_p"] < 0.05 and ft["columns"] == 1 and ft["without_figures"] == 99 and ft["spa_p"] == pytest.approx(min(1.0, 100 * alone["spa_p"]), rel=0.02)
    reg.record([{**row("g", spec(0), x), "status": "invalid"}], np.full((1, 2, 300), np.nan))  # positive control: a spec refused before it ran shows nothing to choose from
    put(reg, "g", spec(1), x)
    assert LS.family_test(reg, "g")["spa_p"] == alone["spa_p"]


def test_a_renamed_family_is_found_by_nearly_the_same_trades(tmp_path):
    reg = Registry(tmp_path / "lab")
    M = np.random.default_rng(5).normal(0, 10, (600, 60))
    k = int(M.mean(axis=0).argmax())
    for i in range(60):
        put(reg, "search", spec(i), M[:, i])
    near = M[:, k] + np.random.default_rng(6).normal(0, 0.5, 600)  # an exit a minute later
    near[::50] = np.nan  # and a filter that hardly binds
    again = put(reg, "a new idea", spec(k, "15:01"), near)
    p, elsewhere = LS.searched_family_p(reg, "a new idea", again)
    assert [t["twin"] for t in reg.twins(again)] == ["nearly the same trades"] and elsewhere["search"] == p > 0.05
    half = M[:, k].copy()
    half[::2] = np.nan  # positive control: a filter that takes away half of the trades makes another rule
    assert reg.twins(put(reg, "filtered", spec(k, "15:02"), half)) == []
    qqq = St.normalise({**spec(k), "symbol": "QQQ"})
    assert reg.twins(put(reg, "another symbol", qqq, near + np.random.default_rng(7).normal(0, 0.5, 600))) == []


@pytest.mark.parametrize("change", [{"idea": "blue"}, {"exit": {"at": "15:05"}}, {"filters": [{"feature": "gap_bp", "min": -1e9}]}, {"entry": {"type": "or_break", "minutes": 30}}],
                         ids=["a key nothing reads", "five minutes later", "a filter that never binds", "another entry type"])
@pytest.mark.parametrize("where", ["here", "in the older record"])
def test_a_holdout_that_was_seen_is_seen_for_nearly_the_same_trades(tmp_path, change, where):
    x = np.random.default_rng(4).normal(1.2, 10, 600)
    first = Registry(tmp_path / "first")
    put(first, "f", spec(0), x)
    first.register_candidate("f", spec(0), "T")
    put(first, "f", spec(0), x, split="holdout", role="evaluation_officer")
    reg = first if where == "here" else Registry(tmp_path / "new", archives=[first.path])
    s = St.normalise({**spec(0), **change}, require_registered="idea" not in change)
    again = put(reg, "another name", s, x + np.random.default_rng(5).normal(0, 1, 600))
    if "idea" in change:  # an older record can hold such a row; it is found by its trades, and it cannot be evaluated or put forward any more
        for ask in (lambda: St.normalise(s), lambda: reg.register_candidate("another name", s, "T")):
            with pytest.raises(St.SpecError, match="nothing reads 'idea'"):
                ask()
        assert [t["twin"] for t in reg.twins(again)] == ["nearly the same trades"] or where != "here"
    else:
        assert reg.register_candidate("another name", s, "T")["holdout_spent"] is True
    fresh = St.normalise({**spec(0), "direction": "short", "filters": [{"feature": "gap_bp", "max": 0.0}]})
    put(reg, "another rule", fresh, np.random.default_rng(6).normal(1, 10, 600))
    assert reg.register_candidate("another rule", fresh, "T")["holdout_spent"] is False  # positive control


def test_the_limit_of_candidates_is_not_escaped_by_a_key_nothing_reads_or_times_in_words(tmp_path):
    reg = Registry(tmp_path / "lab")
    plan = lambda i: {"kind": "options_plan", "plan": {"kind": "backtest", "symbol": "SPY", "entry": {"at": [f"10:{i:02d}"]}, "exits": {"time": "15:00"}, "assumptions": [f"idea {i}"]}}
    with pytest.raises(St.SpecError, match="nothing reads 'idea'"):  # a share rule cannot carry a key nothing reads any more
        St.normalise({**spec(0), "idea": "i0"})
    for name, make in (("share", spec), ("options", plan)):
        for i in range(P.MAX_CANDIDATES_PER_FAMILY + 1):
            s = make(i)
            k = {"asset": "options", "unit": "usd", "vector_rule": "usd15"} if name == "options" else {}
            put(reg, f"{name}-{i}", s, np.random.default_rng(i).normal(1, 10, 200), **k)
            if i < P.MAX_CANDIDATES_PER_FAMILY:
                reg.register_candidate(f"{name}-{i}", s, "T")
        with pytest.raises(P.ProtocolError, match="one hypothesis family"):
            reg.register_candidate(f"{name}-{P.MAX_CANDIDATES_PER_FAMILY}", s, "T")


def test_a_signal_rewritten_under_its_name_is_another_trial_and_not_covered_by_the_old_check(tmp_path):
    reg = Registry(tmp_path / "lab")
    s = {"symbol": "SPY", "entry": {"type": "custom", "name": "v15_rewritten"}, "direction": "long", "exit": {"at": "15:00"}}
    ids = []
    for k in range(5):
        St.register_signal("v15_rewritten")(lambda d, sym, params, k=k: (np.full(len(d), 30), np.full(len(d), k)))
        ids.append(put(reg, "f", s, np.random.default_rng(k).normal(0, 10, 300), **({"lookahead_check": {"kind": "replay", "audited": True, "passed": True}} if k == 0 else {})))
    assert len({r["signal_sha"] for r in ids}) == 5 == reg.trials("f") == LS.family_test(reg, "f")["columns"]
    assert LB.lookahead_of(reg, ids[0])[0] is True and LB.lookahead_of(reg, ids[4])[0] is None
    St.register_signal("v15_rewritten")(lambda d, sym, params, k=0: (np.full(len(d), 30), np.full(len(d), k)))
    same = put(reg, "g", s, np.random.default_rng(0).normal(0, 10, 300))  # positive control: the same program, defined again, is covered by its check
    assert same["signal_sha"] == ids[0]["signal_sha"] and LB.lookahead_of(reg, same)[0] is True and reg.trials() == 5


def test_more_spellings_of_one_flat_rule_do_not_lower_the_hurdle(tmp_path):
    reg = Registry(tmp_path / "lab")
    M = np.random.default_rng(3).normal(0, 10, (600, 40))
    best = max((put(reg, "f", spec(i), M[:, i]) for i in range(40)), key=lambda r: r["metrics"]["mean_bp"])
    was = LS.program_deflated(reg, best["id"])
    flat = np.random.default_rng(9).normal(0, 0.1, 600)
    for i in range(200):
        put(reg, "g", {**spec(0), "idea": i}, flat)
    now = LS.program_deflated(reg, best["id"])
    assert now["trials"] == 240 and now["expected_max_sharpe_annual"] >= was["expected_max_sharpe_annual"] and now["dsr"] <= was["dsr"]


def test_a_neighbour_with_the_same_trades_is_not_a_neighbour(tmp_path):
    from strata.lab import robust as RB
    from strata.lab.investigate import regions
    reg = Registry(tmp_path / "lab")
    level = {29: 0.2, 30: 2.0, 31: 0.3}
    noise = np.random.default_rng(1).normal(0, 1, 400)
    noise -= noise.mean()
    rows = [put(reg, "f", St.normalise({**spec(0), "entry": {"type": "time", "at": at}}), noise + m) for at, m in level.items()]
    base = St.normalise({**spec(0), "entry": {"type": "time", "at": 30}})
    reg.record_grid("f", "T", "development", base, {"entry.at": [29, 30, 31]}, [r["id"] for r in rows])
    before = RB.stability(reg, "f", base)
    assert before["stable"] is False and before["neighbours"] == 2  # a peak
    idle = lambda v: St.normalise({**base, "filters": [{"feature": "gap_bp", "min": v}]})
    grid = [put(reg, "f", idle(v), noise + 2.0) for v in (-3e9, -2e9, -1e9)]
    reg.record_grid("f", "T", "development", idle(-2e9), {"filters.0.min": [-3e9, -2e9, -1e9]}, [r["id"] for r in grid])
    st = RB.stability(reg, "f", idle(-2e9))
    assert st["stable"] is None and st["same_trades"] == 2
    means = np.array([[2.0, 2.0, 2.0]])
    assert not regions(means, np.isfinite(means), ["a", "a", "a"])["regions"] and regions(means, np.isfinite(means), ["a", "b", "c"])["regions"]


def test_verify_sees_a_cut_record_changed_vectors_and_rewritten_findings(tmp_path):
    teams = [Registry(tmp_path / t / "registry") for t in "AB"]
    for k, t in enumerate(teams):
        for i in range(6):
            put(t, f"f{k}", spec(i + 10 * k), np.random.default_rng(i).normal(1, 10, 200))
    dev = teams[0].rows()[0]
    LB.save(teams[0], LB.build(teams[0], hypothesis="h", mechanism="m", family="f0", team="T", evidence=LB.evidence_from(teams[0], "f0", dev["id"]), development_id=dev["id"], fid="x"))
    MG.merge([t.path for t in teams], tmp_path / "m")
    m = lambda: Registry(tmp_path / "m", readonly=True).verify()
    assert m()["intact"] is True and m()["findings"]["checked"] == 1  # positive control
    f, h = tmp_path / "m" / "registry.jsonl", tmp_path / "m" / "registry.jsonl.head"
    raw, head = f.read_bytes(), h.read_text()
    f.write_bytes(b"".join(raw.splitlines(keepends=True)[:8]))
    h.unlink()
    assert m()["intact"] is False and "B: 2 lines, 6 when it was merged" in m()["registry.jsonl"]["unlike_program_json"][0]
    f.write_bytes(raw)
    h.write_text(head)
    note = tmp_path / "m" / "findings" / "A" / "x.json"
    kept = note.read_text()
    note.write_text(kept.replace('"classification": "', '"classification": "Not '))
    assert m()["intact"] is False and m()["findings"]["changed"] == ["A/x"]
    note.write_text(kept)
    # an older row carries no hash of its vector: it is held against the mean and the number of trades it states
    old = Registry(tmp_path / "old")
    put(old, "f", spec(0), np.random.default_rng(1).normal(1, 10, 200))
    line = json.loads((old.path / "registry.jsonl").read_text())
    del line["vector"]["sha256"]
    (old.path / "registry.jsonl").write_text(json.dumps(line, sort_keys=True, separators=(",", ":")) + "\n")
    (old.path / "registry.jsonl.head").unlink()
    v = Registry(old.path).verify()
    assert v["intact"] is True and v["vectors"]["held_against_their_own_figures"] == 1 and len(v["not_covered"]) == 2
    file = old.path / "vectors" / line["vector"]["file"]
    np.save(file, np.load(file) + 25.0)
    assert Registry(old.path).verify()["intact"] is False

