"""Where the two halves of the V15 repair of the lab meet: what the evaluator knows about a rule (its program, its sessions, its trades without an exit price, its excess
over EARLIER sessions) reaches the record, the class, the verdict, the assistant's tools and the command line. SYNTHETIC vectors, bars and registries: no figure describes
a market. Beside each refusal is a control that passes."""
from __future__ import annotations

import json
from datetime import date

import numpy as np
import pytest

from strata.lab import __main__ as CLI
from strata.lab import data as D
from strata.lab import evidence15 as E15
from strata.lab import leaderboard as LB
from strata.lab import protocol as P
from strata.lab import registry as R
from strata.lab import stats as LS
from strata.lab import strategy as St
from strata.lab import tools as T
from strata.lab.registry import Registry, spec_hash

REPLAY = {"kind": "replay", "audited": True, "passed": True, "reads_its_data": True}
PASS = {"placebo": {"p": 0.001}}


def spec(i=0, **k):
    return St.normalise({"symbol": "SPY", "entry": {"type": "time", "at": 30 + i}, "direction": "long", "exit": {"at": "15:00"}, **k})


def exact(mean, sd=20.0, n=600, seed=1):
    x = np.random.default_rng(seed).normal(0, 1, n)
    return mean + sd * (x - x.mean()) / x.std()


def weekdays(start, n):
    return [str(d) for d in np.busday_offset(start, np.arange(n), roll="forward")]


FIRST = {"development": "2018-01-02", "validation": "2022-01-10", "holdout": "2025-01-10"}


def put(reg, family, s, net, excess, trailing=None, split="development", tape=None, report=None, dates=True, **k):
    """One share row as the evaluator writes it, from given vectors: with the third row when `trailing` is given, as an older one without."""
    n = int(np.isfinite(net).sum())
    days = weekdays(FIRST[split], len(net))
    years = {}
    for d, x in zip(days, net):
        if np.isfinite(x):
            years.setdefault(d[:4], []).append(x)
    m = {"trades": n, "mean_bp": float(np.nanmean(net)), "mean_bp_2x": float(np.nanmean(net)) - 1, "by_year": {y: {"trades": len(v), "mean_bp": float(np.mean(v))} for y, v in years.items()},
         "report": {"net": LS.bootstrap_mean(net), "excess": LS.bootstrap_mean(excess, seed=8), **PASS, **(report or {})}, **({"tape": tape} if tape is not None else {})}
    row = {"team": "T", "family": family, "role": "research", "asset": "underlying", "spec": s, "spec_hash": spec_hash(s), "split": split, "status": "ok", "data_fingerprint": "synthetic",
           "protocol": P.fingerprint(), "metrics": m, "lookahead_check": {"kind": "built-in", "audited": False}, **k}
    v = np.stack([net, excess] if trailing is None else [net, excess, trailing])
    return reg.record([row], v[None], dates=days if dates else None)[0]


def walk(S, seed, start="2019-01-02"):
    g = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(g.normal(0, 0.0006, (S, D.MINUTES)), axis=1))
    o = np.concatenate([np.full((S, 1), 100.0), c[:, :-1]], axis=1)
    return weekdays(start, S), np.stack([o, np.maximum(o, c) * 1.0002, np.minimum(o, c) * 0.9998, c, np.full_like(c, 1000.0)])


@pytest.fixture(scope="module")
def market():
    days, b = walk(120, 3)
    return D.from_arrays(days, {"SPY": b}, label="SYNTHETIC join")


# ----------------------------------------------------------------------------- what an evaluation keeps
TABLE = [1, -1, 1, 1, -1]


def _by_table(table):
    def f(d, sym, p):
        return np.full(len(d), 30), np.array([table[i % len(table)] for i in range(len(d))])
    return f


def test_an_evaluation_keeps_its_sessions_its_program_and_its_excess_over_earlier_sessions(market, tmp_path):
    reg = Registry(tmp_path / "lab")
    fn = _by_table(TABLE)
    St.register_signal("v15_join_table")(fn)
    rule = {"symbol": "SPY", "entry": {"type": "custom", "name": "v15_join_table"}, "exit": {"at": "15:00"}}
    one = St.evaluate(rule, market, registry=reg, team="T", family="f")
    grid = St.evaluate_grid(rule, {"exit.at": ["14:00", "15:00"]}, market, registry=reg, team="T", family="f")["rows"]
    for r in (one, *grid):
        assert reg.sessions_of(r) == one["sessions"] == [str(x) for x in market.dates]
        assert r["signal_sha"] == r["signal"]["sha"] == R.program_sha(fn) == E15.signal_sha(fn)
        assert np.asarray(reg.vector(r)).shape == (2, 120) and r["vector"]["holds"] == ["net", "excess", "excess_trailing"]
        late = reg.trailing(r)
        assert np.isnan(late[:St.BASELINE_MIN_SESSIONS]).all() and np.isfinite(late[St.BASELINE_MIN_SESSIONS + 1:]).all()
        assert np.nanmean(late) == pytest.approx(r["metrics"]["excess_trailing_mean_bp"], abs=1e-4)
    assert reg.trials("f") == 2  # one program at two exits; the full evaluation is one of the two configurations
    assert reg.verify()["intact"] is True
    # another table under the same code and the same name is another program
    St.register_signal("v15_join_table")(_by_table([1, -1, 1, 1, 1]))
    again = St.evaluate(rule, market, registry=reg, team="T", family="f", full=False)
    assert again["signal_sha"] != one["signal_sha"] and reg.trials("f") == 3
    St.register_signal("v15_join_table")(_by_table(list(TABLE)))  # control: the same table again is the same program
    assert St.evaluate(rule, market, registry=reg, team="T", family="f", full=False)["signal_sha"] == one["signal_sha"] and reg.trials("f") == 3


def test_an_older_row_of_two_vectors_reads_as_before_beside_new_ones(tmp_path):
    reg = Registry(tmp_path / "lab")
    x, y = exact(3), exact(2, seed=2)
    old, new = put(reg, "old", spec(0), x, y), put(reg, "new", spec(1), x, y, trailing=exact(1, seed=3))
    assert np.array_equal(reg.vector(old), reg.vector(new)) and reg.trailing(old) is None and np.nanmean(reg.trailing(new)) == pytest.approx(1, abs=1e-5)
    assert LS.benchmark_of(reg, old)["basis"] == "whole split" and LS.benchmark_of(reg, new)["basis"] == "earlier sessions" and reg.verify()["intact"]


# ----------------------------------------------------------------------------- the benchmark that knew nothing of later sessions
def test_the_verdict_is_judged_against_earlier_sessions_and_the_class_as_it_always_was(tmp_path):
    reg = Registry(tmp_path / "lab")
    net, whole = exact(8), exact(7, seed=2)
    nothing, still = exact(0.1, seed=3), exact(6, seed=3)
    rows = {"old": put(reg, "old", spec(0), net, whole), "nothing": put(reg, "nothing", spec(1), net, whole, trailing=nothing), "still": put(reg, "still", spec(2), net, whole, trailing=still)}
    v = {k: E15.verdict(reg, r["id"])["splits"]["development"] for k, r in rows.items()}
    assert v["nothing"]["benchmark_basis"] == "earlier sessions" and v["nothing"]["verdict"] == "positive, not better than the benchmark"
    assert v["still"]["benchmark_basis"] == "earlier sessions" and v["still"]["verdict"] == "positive on development only"  # control: ahead of what was known at the time
    assert v["old"]["benchmark_basis"] == "whole split" and v["old"]["verdict"] == "positive on development only" and "later ones included" in v["old"]["benchmark"]
    ev = {k: LB.evidence_from(reg, k, r["id"], {"stable": True}) for k, r in rows.items()}
    assert ev["old"].dev_excess_p == ev["nothing"].dev_excess_p == ev["still"].dev_excess_p  # the class reads the split's average path, as when it was written
    assert len({LB.classify(e)[0] for e in ev.values()}) == 1


def test_the_validation_s_correction_uses_the_same_benchmark(tmp_path):
    reg = Registry(tmp_path / "lab")
    for name, i, trailing in (("ahead", 0, 6), ("level", 1, 0.0)):
        put(reg, name, spec(i), exact(8, seed=i + 1), exact(7, seed=i + 5), trailing=exact(6, seed=i + 9))
        reg.register_candidate(name, spec(i), "T")
        put(reg, name, spec(i), exact(8, seed=i + 11), exact(7, seed=i + 15), trailing=exact(trailing, seed=i + 19), split="validation")
    bh = {v["family"]: v for v in LS.validation_bh(reg).values()}
    assert bh["ahead"]["p_benchmark"] < 0.01 and bh["level"]["p_benchmark"] == pytest.approx(0.5, abs=0.05)
    said = {f: E15.verdict(reg, reg.rows(family=f, split="development")[0]["id"])["splits"]["validation"]["verdict"] for f in ("ahead", "level")}
    assert said == {"ahead": "positive net value", "level": "positive, not better than the benchmark"}


# ----------------------------------------------------------------------------- trades without an exit price
def tape(net, days, worst):
    """The report of a tape on which the trades of `days` never got an exit price, each `worst` bp at the worst (None: not known)."""
    x = net[np.isfinite(net)]
    w = [worst] * len(days)
    return {"unresolved": {"trades": len(days), "at_worst": [[d, v] for d, v in zip(days, w)], "mean_bp_worst": None if worst is None else float((x.sum() + sum(w)) / (x.size + len(w)))}}


@pytest.mark.parametrize("worst, dates, cls, verdict, words", [
    (-400.0, True, "Inconclusive", "insufficient evidence", "with each at the worst the tape allows"), (None, True, "Inconclusive", "insufficient evidence", "not known"),
    (-20.0, False, "Exploratory", "insufficient evidence", "does not say which of its sessions"), (-20.0, True, "Exploratory", "positive on development only", "")],
    ids=["they could have been its losses", "nobody knows", "the record does not say when", "control: too small to matter"])
def test_trades_without_an_exit_price_stand_in_the_way_unless_the_result_holds_with_them_at_their_worst(tmp_path, worst, dates, cls, verdict, words):
    reg = Registry(tmp_path / "lab")
    net, exc = exact(8), exact(7, seed=2)
    net[:12] = exc[:12] = np.nan
    row = put(reg, "f", spec(0), net, exc, trailing=exc, tape=tape(net, weekdays(FIRST["development"], 12), worst), dates=dates)
    got, why = LB.classify(LB.evidence_from(reg, "f", row["id"], {"stable": True}))
    d = E15.verdict(reg, row["id"])["splits"]["development"]
    assert got == cls and (cls != "Inconclusive" or "never got a usable exit price" in " ".join(why))
    assert d["verdict"] == verdict and d["trades_without_an_exit_price"] == 12 and words in " ".join(d["reasons"])


def test_more_open_trades_than_a_row_names_are_not_judged_and_an_older_row_says_that_it_does_not_know(tmp_path):
    reg = Registry(tmp_path / "lab")
    net, exc = exact(8), exact(7, seed=2)
    many = put(reg, "many", spec(0), net, exc, trailing=exc, tape={"unresolved": {"trades": 300, "mean_bp_worst": 5.0}})
    d = E15.verdict(reg, many["id"])["splits"]["development"]
    assert d["verdict"] == "insufficient evidence" and "does not name them one by one" in d["reasons"][0]
    none, old = put(reg, "none", spec(1), net, exc, trailing=exc, tape={"unresolved": {"trades": 0}}), put(reg, "old", spec(2), net, exc)
    v, w = E15.verdict(reg, none["id"]), E15.verdict(reg, old["id"])  # controls: none left open, and a row written before they were told apart
    assert v["verdict"] == w["verdict"] == "positive on development only" and "exit price" not in " ".join(v["reasons"]) and "before they were told apart" in " ".join(w["reasons"])


def test_trades_without_an_exit_price_count_on_validation_and_on_the_holdout_too():
    good = dict(dev_mean_bp=6.0, dev_trades=500, dev_p=0.01, dev_excess_p=0.01, placebo_p=0.01, lookahead_ok=True, family_p=0.01, stable=True, dev_mean_bp_2x=5.0, val_mean_bp=2.0, val_p_bh=0.01,
                val_years_positive=2, val_trades=200, holdout_mean_bp=1.0, holdout_ci=[0.5, 3.0], holdout_trades=120)
    cls = lambda **k: LB.classify(LB.Evidence(**{**good, **k}))
    assert cls()[0] == cls(val_unresolved=3, val_worst_bp=1.5, holdout_unresolved=2, holdout_worst_bp=0.2, dev_unresolved=9, dev_worst_bp=3.0)[0] == "Survived historical validation"  # control
    val, ho = cls(val_unresolved=3, val_worst_bp=-0.5), cls(holdout_unresolved=2, holdout_worst_bp=-0.4)
    assert val[0] == ho[0] == "Promising but unvalidated" and "3 trades on validation never got a usable exit price" in val[1][0]
    assert "holdout never got a usable exit price" in ho[1][0] and not any(c.isdigit() for c in ho[1][0])  # the assistant reads the reasons: no figure of the holdout is in one
    assert cls(dev_mean_bp=None, dev_trades=0, dev_unresolved=40)[0] == "Inconclusive"


def test_a_pair_says_on_which_sessions_a_leg_never_got_an_exit_price(tmp_path):
    days, a = walk(200, 5)
    b = a.copy()
    whole = D.from_arrays(days, {"SPY": a, "QQQ": b}, label="SYNTHETIC pair")
    a2, b2 = a.copy(), b.copy()
    b2[:, 50, 100:] = np.nan  # the bought leg's tape stops
    a2[:, 60, 100:] = b2[:, 60, 100:] = np.nan  # both do
    leg = lambda s, d: {"symbol": s, "entry": {"type": "time", "at": "10:00"}, "direction": d, "exit": {"at": "15:00"}}
    ev = lambda data, name: E15.evaluate_pair(leg("QQQ", "long"), leg("SPY", "short"), data, registry=Registry(tmp_path / name), team="T", family="p", full=False)["metrics"]
    m = ev(D.from_arrays(days, {"SPY": a2, "QQQ": b2}, label="SYNTHETIC pair, cut"), "cut")
    u = m["tape"]["unresolved"]
    assert m["trades"] == 198 and u["trades"] == 2 and u["dates"] == [days[50], days[60]] and m["pair"]["not_together"] == 0 and u["mean_bp_worst"] < m["mean_bp"]
    m = ev(whole, "whole")  # control
    assert m["trades"] == 200 and m["tape"]["unresolved"] == {"trades": 0}


# ----------------------------------------------------------------------------- a missing check is never a pass
def test_a_pair_read_from_two_legs_takes_no_missing_or_partial_check_for_a_pass(tmp_path):
    reg = Registry(tmp_path / "lab")
    leg = lambda sym, d: St.normalise({"symbol": sym, "entry": {"type": "time", "at": 30}, "direction": d, "exit": {"at": "15:00"}})
    x = exact(3)
    a, b = put(reg, "a", leg("QQQ", "long"), x, x * 0.5), put(reg, "b", leg("SPY", "short"), x, x * 0.5)
    assert "audited" not in E15.pair_of_legs(reg, a["id"], b["id"])["verdict"]  # control: two of the lab's own entries hold no program
    for check in (None, {"passed": True, "perturbed_sessions": 600}, {"kind": "replay", "audited": False, "passed": False}):
        assert LB._audit_of(check) is None
    for r, words in (({"spec": {"entry": {"type": "custom"}}}, "not audited"), ({"spec": {"entry": {"type": "custom"}}, "lookahead_check": {"passed": True}}, "not audited"),
                     ({"spec": {"entry": {"type": "custom"}}, "lookahead_check": {"kind": "replay", "audited": True}}, "not audited"), ({"lookahead_check": {**REPLAY, "passed": False}}, "failed"),
                     ({"lookahead_check": REPLAY}, "passed")):
        assert LB.look_ahead_word(r) == words
    old = {"rules": {"entry": {"type": "custom"}}, "evidence": {"lookahead_ok": True}}  # a finding written before version 15: its check looked at a part
    assert LB.look_ahead_of_finding(old) == "not audited" and LB.look_ahead_of_finding({**old, "evidence_15": {"look_ahead": {"passed": True}}}) == "passed"
    assert LB.look_ahead_of_finding({**old, "evidence": {"lookahead_ok": False}}) == "failed"


# ----------------------------------------------------------------------------- the text of a value
def test_a_value_without_a_text_of_its_own_is_refused_and_arrays_are_written_in_full():
    a = np.arange(5000.0)
    b = a.copy()
    b[2500] += 1  # the printed form of both is "[0.000e+00 1.000e+00 ... ]"
    assert str(a) == str(b) and R.canonical({"x": a}) != R.canonical({"x": b}) and json.loads(R.canonical({"x": a}))["x"] == a.tolist()
    for odd in (object(), lambda: 0, {1, 2}, np.random.default_rng(0), np.array([object()], dtype=object)):
        with pytest.raises(R.Unwritable, match="cannot be written out in full"):
            R.canonical({"x": odd})
    # control: what a record holds is written as it was, so that an old line keeps its hash
    plain = {"b": [1, 2.5, None, True], "a": {"t": "09:45", "n": np.float64(0.1)}, "d": date(2019, 1, 2), "e": np.datetime64("2019-01-02")}
    assert R.canonical(plain) == '{"a":{"n":0.1,"t":"09:45"},"b":[1,2.5,null,true],"d":"2019-01-02","e":"2019-01-02"}' and R.canonical({"n": np.int64(3)}) == '{"n":3}'


def test_a_grid_with_an_object_among_its_values_records_it_as_invalid_and_goes_on(market, tmp_path):
    reg = Registry(tmp_path / "lab")
    base = {"symbol": "SPY", "entry": {"type": "time", "at": 30}, "direction": "long", "exit": {"at": "15:00"}}
    rows = St.evaluate_grid(base, {"exit.at": ["14:00", object(), "15:00"]}, market, registry=reg, team="T", family="f")["rows"]
    assert [r["status"] for r in rows] == ["ok", "invalid", "ok"] and rows[1]["spec"]["exit"]["at"] == "<builtins.object: not a plain value>" and reg.verify()["intact"]


# ----------------------------------------------------------------------------- what is shown beside a class
@pytest.fixture()
def shown(tmp_path):
    """A registry with one rule that reached the holdout, and its finding: the class is the best there is, and the holdout's range holds a loss and a gain."""
    reg = Registry(tmp_path / "lab")
    s = spec(0)
    ids = {}
    for split, mean, sd in (("development", 8, 20), ("validation", 4, 20), ("holdout", 0.5, 60)):
        x = exact(mean, sd, seed=len(split))
        ids[split] = put(reg, "f", s, x, x - 0.2 + exact(0, 0.5, seed=4), trailing=x - 0.2 + exact(0, 0.5, seed=4), split=split, role="evaluation_officer" if split == "holdout" else "research")["id"]
        if split == "development":
            reg.register_candidate("f", s, "T")
    ev = LB.evidence_from(reg, "f", ids["development"], {"stable": True})
    f = LB.build(reg, hypothesis="a made-up rule", mechanism="m", family="f", team="T", evidence=ev, development_id=ids["development"], validation_id=ids["validation"], holdout_id=ids["holdout"])
    LB.save(reg, f)
    return reg, f, ids


def test_the_class_is_named_as_the_old_protocol_s_and_the_verdict_stands_beside_it(shown, monkeypatch, capsys):
    from strata.lab import investigate as I
    reg, f, ids = shown
    assert f.classification == "Survived historical validation" and f.evidence_15["verdict"] == "insufficient evidence" and f.classification_is == LB.CLASS_IS
    row = LB.listing(reg)[0]
    assert row["class"] == f.classification and row["class_is"] == LB.CLASS_IS and row["verdict_15"] == "insufficient evidence" and row["look_ahead"] == "passed"
    lab = I.Lab(reg.path)
    listed = T.lab_findings(lab)
    brief = T.lab_finding(lab, f.id)
    assert listed["class_is"] == brief["class_is"] == LB.CLASS_IS
    assert listed["findings"][0]["class"] == f.classification and listed["findings"][0]["verdict_15"] == "insufficient evidence" and listed["findings"][0]["verdict_basis"] == "holdout"
    assert brief["verdict_15"]["verdict"] == "insufficient evidence" and "shown to the user only" in brief["verdict_15"]["reasons"]
    lo, hi = f.evidence_15["splits"]["holdout"]["against_zero"]["ci_95"]
    assert all(f"{x:.2f}" not in json.dumps(out) for x in (lo, hi) for out in (listed, brief))  # no figure of the holdout reaches the assistant
    for command in (["classify", ids["development"]], ["list"], ["findings"]):
        assert CLI.main([*command, "--registry", str(reg.path)]) == 0
        out = json.loads(capsys.readouterr().out)
        if command[0] == "classify":
            assert out["class_is"] == LB.CLASS_IS and out["verdict_15"]["verdict"] == "insufficient evidence"


def test_a_finding_without_a_verdict_says_so_and_one_without_the_holdout_gives_its_reasons(shown):
    from strata.lab import investigate as I
    reg, f, ids = shown
    d = LB.load(reg, f.id)
    p = reg.path / "findings" / f"{f.id}.json"
    p.write_text(json.dumps({k: v for k, v in d.items() if k not in ("evidence_15", "classification_is")}))  # as V14 wrote it
    lab = I.Lab(reg.path)
    assert T.lab_findings(lab)["findings"][0]["verdict_15"] == LB.NO_VERDICT == T.lab_finding(lab, f.id)["verdict_15"]["verdict"]
    e15 = {"verdict": "negative", "basis": "validation", "reasons": ["-3.00 bp per trade on validation"], "splits": {}}
    p.write_text(json.dumps({**d, "evidence_15": e15, "holdout": None}))
    assert T.lab_finding(lab, f.id)["verdict_15"] == {"verdict": "negative", "basis": "validation", "reasons": e15["reasons"]}


def test_every_number_called_the_program_s_counts_the_older_records_it_follows(market, tmp_path):
    from strata.api import lab_api as A
    from strata.lab import investigate as I
    old = Registry(tmp_path / "old")
    for i in range(3):
        put(old, f"o{i}", spec(10 + i), exact(1), exact(1, seed=2))
    for name, archives in (("follows", [old.path]), ("alone", [])):  # the second is the control: nothing is added where nothing is followed
        more = 3 * len(archives)
        put(Registry(tmp_path / name, archives=archives), "new", spec(0), exact(1), exact(1, seed=2))
        lab = I.Lab(tmp_path / name, data=market)  # opened by its folder alone: which records it follows is kept there
        put(lab.registry, "new", spec(0), exact(1), exact(1, seed=2), split="validation")
        (lab.root / "findings").mkdir(exist_ok=True)
        told, page = T.findings_list(lab), A.listing(lab)
        assert (lab.registry.trials(), lab.registry.count()) == (1, 2)
        assert (told["trials_program"], told["rows_program"]) == (1 + more, 2 + more) == (page["trials_program"], page["rows_program"])
        inv = T.call(lab, "lab_start", {"question": "Does it drift up later in the day?", "title": "made up"})["investigation"]
        out = T.call(lab, "lab_run_family", {"investigation": inv, "name": "later", "hypothesis": "a made-up rule for this test only", "mechanism": "none: the bars are made up",
                                             "refutation": "it does not matter here", "base": {"symbol": "SPY", "entry": {"type": "time", "at": 60}, "direction": "long", "exit": {"at": "15:00"}},
                                             "grid": {"entry.at": [60, 90]}})
        rows, distinct = lab.registry.count(), lab.registry.trials()
        assert out["trials"]["program"] == rows + more and out["trials"]["different_configurations"]["program"] == distinct + more == 3 + more
        ended = T.call(lab, "lab_conclude", {"investigation": inv})
        assert ended["trials"]["program"] == rows + more and f"({rows + more} in the whole program)" in ended["summary"]


def test_a_region_says_how_many_different_rules_it_holds():
    """An axis that changes nothing makes every rule of a region several times; the size alone would show it as several times as wide."""
    from strata.lab.investigate import regions
    m = np.full((2, 3), 2.0)
    r = regions(m, np.ones_like(m, bool), ["a", "b", "c", "a", "b", "c"])["regions"][0]
    assert (r["size"], r["different_trades"]) == (6, 3)
    r = regions(m, np.ones_like(m, bool), list("abcdef"))["regions"][0]  # control: six rules
    assert (r["size"], r["different_trades"]) == (6, 6)


def test_a_plan_without_an_edge_and_with_rare_full_losses_is_called_positive_no_more_often_than_one_test_would():
    """Made-up plans whose true mean is 0: they win a little and lose all they can once in 20 trades. Five full losses were enough for the first rule to trust the resampled range."""
    risk = 990.0
    x = np.full(250, 0.05 * risk / 0.95)
    x[::36] = -risk  # 7 of 250, where 12 or 13 are to be expected
    figures, why = E15.rare_loss(list(x), [risk] * 250)
    assert figures["full_losses"] == 7 and x.mean() > 0 and "leaves room for" in why
    rng, called = np.random.default_rng(20), 0
    for _ in range(400):
        net = np.where(rng.random(250) < 0.05, -risk, 0.05 * risk / 0.95) + rng.normal(0, 5, 250)
        b = LS.bootstrap_mean(net, draws=400)
        called += b["ci"][0] > 0 and not E15.rare_loss(list(net), [risk] * 250)[1]
    assert called / 400 < 0.06
    earns = np.where(np.random.default_rng(3).random(250) < 0.05, -risk, 0.05 * risk / 0.95 + 120)  # control: a plan that earns is not stopped by it
    assert E15.rare_loss(list(earns), [risk] * 250)[1] == ""
