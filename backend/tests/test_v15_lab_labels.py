"""No good word for a result that is not the rule's: answers carried in the program, impossible or missing prices, half-executed pairs, a model's option prices, a losing
holdout, a benchmark that is the rule itself. Every attack of the reviewer of the joined lab has a test here, and beside each an honest rule keeps its label.
SYNTHETIC bars, vectors and registries: no figure describes a market."""
from __future__ import annotations

import sys
import types

import numpy as np
import pytest

from strata.lab import data as D
from strata.lab import evidence15 as E15
from strata.lab import leaderboard as LB
from strata.lab import protocol as P
from strata.lab import strategy as St
from strata.lab.registry import Registry, spec_hash
from tests.test_v15_lab_join import REPLAY, exact, put, spec
from tests.test_v15_lab_options_vectors import PLAN, Engine, run, winning

GOOD = dict(dev_mean_bp=6.0, dev_trades=500, dev_p=0.01, dev_excess_p=0.01, placebo_p=0.01, lookahead_ok=True, family_p=0.01, stable=True, dev_mean_bp_2x=5.0, val_mean_bp=2.0, val_p_bh=0.01,
            val_years_positive=2, val_trades=200, holdout_mean_bp=1.0, holdout_ci=[0.5, 3.0], holdout_trades=120)
S = 260


def calendar_days(n=S, start="2018-01-02"):
    return [str(d) for d in np.busday_offset(np.datetime64(start), np.arange(n), roll="forward")]


def bars(n=S, seed=5, gap=0.004):
    g = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(g.normal(0, 0.0005, (n, D.MINUTES)), axis=1) + np.cumsum(g.normal(0, gap, n))[:, None])
    o = np.concatenate([c[:, :1] * np.exp(g.normal(0, 0.002, (n, 1))), c[:, :-1]], axis=1)
    return np.stack([o, np.maximum(o, c) * 1.0002, np.minimum(o, c) * 0.9998, c, np.full_like(c, 1000.0)])


@pytest.fixture(scope="module")
def market():
    return D.from_arrays(calendar_days(), {"SPY": bars()}, vix_prev=15 + 5 * np.random.default_rng(1).random(S), label="SYNTHETIC labels")


def judged(tmp_path, name, market, params=None):
    """The class and the verdict of a rule with this signal whose trades look good on all three splits: only what the audit says of the program differs."""
    chk = {k: v for k, v in St.audit_signal(name, params or {}, "SPY", market).items() if not k.startswith("_")}
    assert chk["passed"] is True, chk
    s = St.normalise({"symbol": "SPY", "entry": {"type": "custom", "name": name, "params": params or {}}, "exit": {"at": "15:00"}})
    reg = Registry(tmp_path / f"{name}-{len(list(tmp_path.iterdir()))}")
    for split, mean in (("development", 8), ("validation", 7), ("holdout", 6)):
        x = exact(mean, seed=len(split))
        r = put(reg, "f", s, x, x - 0.2 + exact(0, 0.5, seed=4), trailing=x - 0.2 + exact(0, 0.5, seed=4), split=split, lookahead_check=chk, signal=chk["signal"], signal_sha=chk["signal"]["sha"])
        if split == "development":
            dev = r
            reg.register_candidate("f", s, "T")
    f = LB.build(reg, hypothesis="h", mechanism="m", family="f", team="T", evidence=LB.Evidence(stable=True), development_id=dev["id"])
    return f.classification, f.evidence_15["verdict"], " ".join(f.evidence_15["reasons"]), chk


# ----------------------------------------------------------------------------- answers carried in the program
def _quarters(d, sym, p):  # eight signs, one per quarter of the history, behind a harmless look at the bars
    q = (d.dates.astype("datetime64[M]").astype(int) - 576) // 3
    return np.where(d.symbols[sym].open[:, 0] > 0, 30, -1), np.array([1, -1, -1, 1, 1, -1, 1, -1] * 200)[q % 1600] * np.where(q < 0, -1, 1)


def _first_half_hour(d, sym, p):
    b = d.symbols[sym]
    return np.full(len(d), 30), np.where(np.nan_to_num(b.close[:, 29] / b.open[:, 0] - 1) > 0, 1, -1)


def _month_end(d, sym, p):  # long in the last three sessions of a month
    m = d.dates.astype("datetime64[M]").astype(int)
    last = np.array([(m[i + 1:i + 4] != m[i]).any() for i in range(len(m))])
    return np.where(last, 30, -1), np.ones(len(m), int)


def test_a_table_of_a_few_answers_is_never_called_positive_and_a_rule_that_reads_the_prices_is(market, tmp_path):
    St.register_signal("v15_quarters")(_quarters)
    cls, word, why, chk = judged(tmp_path, "v15_quarters", market)
    assert chk["fixed_pattern"] is True and chk["agreement_on_other_prices"] > 0.9
    assert (cls, word) == ("Inconclusive", E15.CARRIED) and "when every price of the history was replaced" in why
    St.register_signal("v15_half_hour")(_first_half_hour)  # control
    cls, word, why, chk = judged(tmp_path, "v15_half_hour", market)
    assert chk["reads_its_data"] is True and chk["fixed_pattern"] is False and (cls, word) == ("Survived historical validation", "positive net value")


def test_a_table_mixed_with_a_real_look_at_the_prices_is_found_by_what_it_still_earns(market, tmp_path, monkeypatch):
    # The audit draws its other markets anew each time. In a rare draw more than half of these answers stay by luck; the audit then finds the table by that already.
    monkeypatch.setattr(St.secrets, "randbits", lambda bits: 1000)
    b = market.symbols["SPY"]
    up = (b.open[:, 330] > b.open[:, 30]).tolist()
    words = [sum(1 << i for i, x in enumerate(up[k:k + 52]) if x) for k in range(0, S, 52)]  # the answers of 260 days in five numbers

    def mixed(d, sym, p):  # two days in five from the numbers, the others by the first half hour
        at, side = _first_half_hour(d, sym, p)
        i = (d.dates.astype("datetime64[D]") - np.datetime64("2018-01-02")).astype(int)
        n = np.array([np.busday_count("2018-01-02", x) for x in d.dates.astype("datetime64[D]")])
        told = np.array([1 if 0 <= k < len(words) * 52 and (words[k // 52] >> (k % 52)) & 1 else -1 for k in n])
        return at, np.where(n % 5 < 2, told, side) * np.where(i < 0, -1, 1)
    said = {}
    for name, f in (("v15_mixed", mixed), ("v15_plain", _first_half_hour)):
        St.register_signal(name)(f)
        rule = {"symbol": "SPY", "entry": {"type": "custom", "name": name}, "exit": {"at": "15:00"}}
        said[name] = St.evaluate(rule, market, registry=Registry(tmp_path / name), team="T", family="f", full=False)
    bad, good = said["v15_mixed"], said["v15_plain"]
    assert bad["signal"]["values"] < 20 and bad["lookahead_check"]["fixed_pattern"] is False  # few values, and more than half of its answers change with the prices
    assert bad["lookahead_check"]["knows_the_days"] is True and "still earns on the real prices" in E15.carried(None, bad)
    assert good["lookahead_check"]["knows_the_days"] is False and E15.carried(None, good) == ""  # control


def test_a_table_from_outside_is_said_to_be_one_whatever_it_is_called(market, tmp_path):
    table = {x: 1 if i % 3 else -1 for i, x in enumerate(market.dates.astype(str).tolist())}
    f = lambda d, sym, p: (np.where(_first_half_hour(d, sym, p)[1] > 0, 30, -1), np.array([table.get(x, 0) for x in d.dates.astype(str)]))
    St.register_signal("v15_said", outside="labels published in advance")(f)
    cls, word, why, _ = judged(tmp_path, "v15_said", market)
    assert (cls, word) == ("Inconclusive", E15.CARRIED) and "'labels published in advance'" in why


def test_a_calendar_rule_keeps_its_label_when_it_says_so_and_the_word_says_it_too(market, tmp_path):
    St.register_signal("v15_month_end", calendar="long in the last three sessions of a month")(_month_end)
    cls, word, why, chk = judged(tmp_path, "v15_month_end", market)
    assert chk["calendar"]["holds"] is True and (cls, word) == ("Survived historical validation", "positive net value, on dates the program sets") and "long in the last three sessions" in why
    St.register_signal("v15_month_end")(_month_end)  # the same rule, saying nothing
    assert judged(tmp_path, "v15_month_end", market)[:2] == ("Inconclusive", E15.CARRIED)
    years = lambda d, sym, p: (np.full(len(d), 30), np.where(d.dates < np.datetime64("2018-07-01"), 1, -1))  # one date, chosen by looking at the history
    St.register_signal("v15_since", calendar="the regime of the year")(years)
    cls, word, why, chk = judged(tmp_path, "v15_since", market)
    assert chk["calendar"]["holds"] is False and (cls, word) == ("Inconclusive", E15.CARRIED) and "28 years later" in why


def test_the_count_of_carried_values_sees_a_long_number_a_module_of_any_name_and_a_name_put_together(market):
    n = sum(1 << i for i in range(0, 2 * S, 3))
    bits = lambda k: lambda d, sym, p: (np.full(len(d), 30), np.array([1 if (k >> i) & 1 else -1 for i in range(len(d))]))
    typed: dict = {"np": np, "__name__": "__main__"}
    exec(f"def f(d, sym, p):\n    k = {n}\n    return np.full(len(d), 30), np.array([1 if (k >> i) & 1 else -1 for i in range(len(d))])", typed)
    hidden = types.ModuleType("strata.lab.v15_answers")
    exec("TABLE = [1, -1] * 200\ndef f(d, sym, p):\n    return [30] * len(d), (TABLE * 9)[:len(d)]", vars(hidden))
    spelled: dict = {"TABLE": [1, -1] * 200, "__name__": "__main__"}
    exec("def f(d, sym, p):\n    return [30] * len(d), (globals()['TAB' + 'LE'] * 9)[:len(d)]", spelled)
    inside: dict = {"__name__": "__main__"}
    exec("def f(d, sym, p):\n    from strata.lab.v15_answers import TABLE\n    return [30] * len(d), (TABLE * 9)[:len(d)]", inside)
    by_name: dict = {"D": D, "__name__": "__main__"}
    exec("def f(d, sym, p):\n    return [30] * len(d), (getattr(D, 'V15_TABLE') * 9)[:len(d)]", by_name)
    sys.modules["strata.lab.v15_answers"], D.V15_TABLE = hidden, [1, -1] * 200
    try:
        for f, p in ((bits(n), {}), (typed["f"], {}), (hidden.f, {}), (inside["f"], {}), (spelled["f"], {}), (by_name["f"], {}), (lambda d, sym, p: bits(p["k"])(d, sym, p), {"k": n})):
            St.register_signal("v15_counted")(f)
            out = St.audit_signal("v15_counted", p, "SPY", market)
            assert out["passed"] is False and "carries" in out["reason"] and "values besides the history" in out["reason"]
    finally:
        del sys.modules["strata.lab.v15_answers"], D.V15_TABLE
    St.register_signal("v15_counted")(lambda d, sym, p: (np.full(len(d), D.OPEN_MINUTE - 540), np.where(np.nan_to_num(d.symbols[sym].close[:, 20]) > np.nan_to_num(d.symbols[sym].open[:, 0]), 1, -1)))
    out = St.audit_signal("v15_counted", {}, "SPY", market)  # control: a constant of Strata's own module is one value
    assert out["passed"] is True and out["signal"]["values"] < 10


def test_a_function_compiled_by_numba_is_read_like_any_other(market):
    numba = pytest.importorskip("numba")
    table = tuple([1, -1] * 100)

    @numba.njit
    def up(o, c):
        out = np.empty(len(o), np.int64)
        for i in range(len(o)):
            out[i] = 1 if c[i] > o[i] else -1
        return out

    @numba.njit
    def told(n):
        return np.array([table[i % 200] for i in range(n)])
    St.register_signal("v15_compiled")(lambda d, sym, p: (np.full(len(d), 30), up(np.nan_to_num(np.array(d.symbols[sym].open[:, 0])), np.nan_to_num(np.array(d.symbols[sym].close[:, 20])))))
    assert St.audit_signal("v15_compiled", {}, "SPY", market)["passed"] is True
    St.register_signal("v15_compiled")(lambda d, sym, p: (np.full(len(d), 30), told(len(d))))
    out = St.audit_signal("v15_compiled", {}, "SPY", market)
    assert out["passed"] is False and "carries 20" in out["reason"]


# ----------------------------------------------------------------------------- prices that were never made, and prices that are not there
def test_a_bar_whose_open_lies_outside_its_low_and_high_is_no_price(tmp_path):
    b = bars()
    b[0, :, 60] = b[2, :, 60] * 0.998  # opens 20 bp below the low of their own minute
    d = D.from_arrays(calendar_days(), {"SPY": b}, label="SYNTHETIC impossible")
    rule = {"symbol": "SPY", "entry": {"type": "time", "at": 60}, "direction": "long", "exit": {"at": "12:00"}}
    ev = lambda data, name: St.evaluate(rule, data, registry=Registry(tmp_path / name), team="T", family="f", full=False, trades=True)
    out = ev(d, "odd")
    assert out["metrics"]["tape"]["impossible_bars"] == {"bars": S, "sessions": S} and all(t["entry_min"] == 61 for t in out["trades"])
    b[0, :, 60] = b[2, :, 60] * (1 - 1e-7)  # control: a rounding of the last digit
    out = ev(D.from_arrays(calendar_days(), {"SPY": b}, label="SYNTHETIC rounded"), "rounded")
    assert "impossible_bars" not in out["metrics"]["tape"] and all(t["entry_min"] == 60 for t in out["trades"])


@pytest.mark.parametrize("tape, exits, pair, ok", [
    ({"held_through_hole": {"trades": 155, "dates": []}}, {"stop": {"kind": "pct", "value": 0.5}}, None, False), ({"delayed_exit": {"trades": 30, "dates": []}}, {}, None, False),
    ({}, {}, {"not_together": 300}, False), ({"held_through_hole": {"trades": 155, "dates": []}}, {}, None, True),
    ({"held_through_hole": {"trades": 9, "dates": []}}, {"stop": {"kind": "pct", "value": 0.5}}, None, True), ({"delayed_exit": {"trades": 14, "dates": ["2020-03-09", "2020-03-12", "2020-03-16"]}}, {}, None, True),
    ({}, {}, {"not_together": 5}, True)],
    ids=["a stop watched through holes", "closed after a hole", "one leg only", "control: a clock exit", "control: one in a hundred", "control: the halts of March 2020", "control: a pair with few holes"])
def test_trades_at_prices_the_tape_does_not_hold_make_it_incomplete_and_say_the_share(tmp_path, tape, exits, pair, ok):
    reg, x = Registry(tmp_path / "lab"), exact(8)
    s = spec(0, exit={"at": "15:00", **exits})
    row = put(reg, "f", s, x, x - 0.2 + exact(0, 0.5, seed=4), trailing=x - 0.2 + exact(0, 0.5, seed=4), tape={"unresolved": {"trades": 0}, **tape})
    if pair:
        row = reg.record([{**{k: v for k, v in row.items() if k not in ("id", "seq", "prev", "time", "vector")}, "family": "g", "metrics": {**row["metrics"], "pair": pair}}], np.stack([x, x - 1])[None])[0]
    v, cls = E15.verdict(reg, row["id"]), LB.classify(LB.evidence_from(reg, row["family"], row["id"], {"stable": True}))
    if ok:
        assert v["verdict"].startswith("positive") and cls[0] == "Exploratory"
    else:
        assert v["verdict"] == "incomplete prices" and "%" in v["reasons"][0] and cls[0] == "Inconclusive" and "incomplete prices on development" in cls[1][0]


# ----------------------------------------------------------------------------- a losing holdout, a class and a verdict that agree
def test_a_losing_holdout_is_a_rejection_whatever_was_reached_before_it():
    cls = lambda **k: LB.classify(LB.Evidence(**{**GOOD, **k}))[0]
    for k in ({}, {"val_p_bh": 0.4}, {"stable": False}, {"lookahead_ok": None}, {"holdout_spent": True}, {"family_p": 0.5}):
        assert cls(**k, holdout_mean_bp=-6.3, holdout_ci=[-9, -3]) == "Rejected"
        assert cls(**k) != "Rejected"  # control: the same with a holdout that gained
    assert cls(holdout_mean_bp=-6.3, holdout_trades=5) == "Promising but unvalidated"  # five trades refute nothing


def test_what_the_protocol_rejects_is_called_positive_by_no_word_and_the_figures_are_the_registry_s(tmp_path):
    def three(family, i, dev):
        reg = Registry(tmp_path / family)
        x = {"development": exact(*dev), "validation": exact(8, seed=2), "holdout": exact(8, seed=3)}
        ids = []
        for split, v in x.items():
            ids.append(put(reg, family, spec(i), v, v - 0.2 + exact(0, 0.5, seed=4), split=split)["id"])
            if split == "development":
                reg.register_candidate(family, spec(i), "T")
        return LB.build(reg, hypothesis="h", mechanism="m", family=family, team="T", evidence=LB.Evidence(**GOOD), development_id=ids[0], validation_id=ids[1], holdout_id=ids[2])
    weak, good = three("weak", 0, (0.5, 40.0)), three("good", 1, (8,))
    assert weak.classification == "Rejected" and weak.evidence_15["splits"]["holdout"]["verdict"] == "positive net value"
    assert weak.evidence_15["verdict"] == "insufficient evidence" and "the protocol rejects it" in " ".join(weak.evidence_15["reasons"]) and weak.evidence["dev_mean_bp"] == pytest.approx(0.5)
    assert (good.classification, good.evidence_15["verdict"]) == ("Survived historical validation", "positive net value")  # control


# ----------------------------------------------------------------------------- a model's prices, and a benchmark that is the rule
def test_a_plan_priced_by_a_model_is_not_positive_on_real_prices(tmp_path):
    reg = Registry(tmp_path / "lab")
    for name, plan, word, cls in (("m", {**PLAN, "prices": "modeled"}, E15.MODELED, "Inconclusive"), ("r", {**PLAN, "prices": "intraday"}, "positive against zero; no benchmark recorded", "Exploratory")):
        row = run(reg, Engine(winning("development")), family=name, plan=plan)
        ev = LB.evidence_from(reg, name, row["id"])
        assert ev.verdict_15["verdict"] == word and LB.classify(ev)[0] == cls


def test_a_rule_that_is_its_own_benchmark_is_neither_refused_nor_praised(tmp_path):
    b, up = bars(gap=0.0), np.zeros(D.MINUTES)
    up[270:300] = 8e-4 / 30  # every session rises 8 bp between 14:00 and 14:30, and nowhere else
    b[:4] *= np.exp(np.cumsum(up))
    d = D.from_arrays(calendar_days(), {"SPY": b}, vix_prev=15 + 5 * np.random.default_rng(1).random(S), label="SYNTHETIC half hour")
    reg = Registry(tmp_path / "lab")
    rule = {"symbol": "SPY", "entry": {"type": "time", "at": "14:00"}, "direction": "long", "exit": {"at": "14:30"}}
    said = {}
    for name, more in (("every", {}), ("some", {"filters": [{"feature": "vix_prev", "min": 17.5}]})):
        row = St.evaluate({**rule, **more}, d, registry=reg, team="T", family=name)
        ev = LB.evidence_from(reg, name, row["id"], {"stable": True})
        said[name] = (row["metrics"]["same_every_session"], ev.verdict_15["verdict"], LB.classify(ev))
    share, word, (cls, why) = said["every"]
    assert share == 1.0 and word == "above zero; no benchmark other than itself" and cls == "Inconclusive" and why == [LB.OWN_BENCHMARK]
    share, word, (cls, why) = said["some"]  # control: what trades on some sessions is compared with the average of all, and is not better here
    assert share < 0.7 and word == "positive, not better than the benchmark" and cls == "Rejected"


def test_the_words_of_the_verdict_are_all_listed():
    assert {E15.CARRIED, E15.INCOMPLETE, E15.MODELED, E15.ITSELF} <= set(E15.VERDICTS) and not any(E15.good(w) for w in (E15.CARRIED, E15.INCOMPLETE, E15.MODELED))
    assert REPLAY["reads_its_data"] is True and P.MIN_TRADES_HOLDOUT > 5 and spec_hash(spec(0)) != spec_hash(spec(1))
