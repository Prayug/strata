"""V15, defect E: an options plan's sessions are told apart (traded, break-even, unresolved, rejected, none), its dollars are stored once and judged by a
protocol of their own, and a pair of two symbols is one portfolio with one entry in its family. SYNTHETIC trades and prices: no figure describes a market."""
from __future__ import annotations

import numpy as np
import pytest

from strata import own_lab as OL
from strata.core import calendar as cal
from strata.lab import data as D
from strata.lab import evidence15 as E15
from strata.lab import leaderboard as LB
from strata.lab import merge as MG
from strata.lab import options as LO
from strata.lab import protocol as P
from strata.lab import robust as RB
from strata.lab import stats as LS
from strata.lab import strategy as St
from strata.lab.registry import Registry, same_trades, spec_hash
from tests.test_v11_backtest import CALL, DAYS, store  # noqa: F401 - `store` is the fixture: a hand-written option store

PLAN = {"kind": "backtest", "symbol": "SPY", "legs": [], "entry": {"at": ["10:00"]}, "exits": {"time": "15:00"}}


def days(split="development"):
    return [d.isoformat() for d in cal.trading_days(*LO.split_period(split))]


class Engine:
    """Stands in for the plan engine: it gives back the trades it is told, less `cost` more when the plan's slippage is above the default."""

    def __init__(self, trades, unresolved=(), moments=None, entries=None, cost=0.0, total_costs=None):
        self.kw = dict(unresolved=list(unresolved), moments=moments, entries=entries, total_costs=total_costs)
        self.trades, self.cost, self.results = trades, cost, self

    def tool_run_backtest(self, plan):
        less = self.cost if float((plan.get("costs") or {}).get("slippage_percent", 3.0)) > 3.0 else 0.0
        first, last = plan["period"]["start"], plan["period"]["end"]
        ts = [{**t, "pnl": t["pnl"] - less} for t in self.trades if first <= t["entry_date"] <= last]
        self.rec = {"_trades": ts, "_unresolved": self.kw["unresolved"], "entries": self.kw["entries"], "_raw": {"moments": self.kw["moments"]} if self.kw["moments"] is not None else None}
        costs = self.kw["total_costs"] if self.kw["total_costs"] is not None else 4.0 * len(ts)
        return {"result_id": "r", "status": "confirmed", "figures": {"average_pnl": float(np.mean([t["pnl"] for t in ts])) if ts else None, "total_costs": costs,
                                                                     "average_units": float(np.mean([t.get("units", 1) for t in ts])) if ts else None}}

    def load(self, rid):
        return self.rec


def winning(split, every=1, mean=30.0, sd=60.0, units=1, seed=1, risk=250.0):
    ds = days(split)[::every]
    x = np.random.default_rng(seed).normal(0, 1, len(ds))
    x = mean + sd * (x - x.mean()) / x.std()
    return [{"entry_date": d, "pnl": float(v) * units, "units": units, "max_loss": risk * units} for d, v in zip(ds, x)]


def run(reg, engine, split="development", family="o", plan=PLAN, **k):
    return LO.run_plan(plan, split, registry=reg, team="E", family=family, toolkit=engine, **k)


# ----------------------------------------------------------------------------- what one session holds
def test_a_break_even_trade_is_a_trade_and_a_day_without_one_is_not_a_result_of_zero(tmp_path):
    ds = days()
    trades = [{"entry_date": ds[3], "pnl": 12.5}, {"entry_date": ds[5], "pnl": 0.0}, {"entry_date": ds[8], "pnl": 40.0}, {"entry_date": ds[8], "pnl": -10.0}]
    eng = Engine(trades, unresolved=[{"entry_date": ds[9], "max_loss": 300.0}], moments=[{"position": "p", "date": ds[i], "minute": 600} for i in (3, 5, 8, 9, 11)],
                 entries={"not_evaluable": 4, "skipped": [{"reason": "no price was recorded in time", "count": 1, "examples": [ds[11]]}]})
    reg = Registry(tmp_path / "lab")
    row = run(reg, eng)
    v = np.asarray(reg.vector(row))
    assert v[0][3] == 12.5 and v[0][5] == 0.0 and v[0][8] == 30.0 and np.isfinite(v[0]).sum() == 3  # two trades of one day are one session's result
    assert not np.isfinite(v[1]).any()  # no benchmark: the dollars are not stored again under another name
    st = row["metrics"]["session_states"]
    assert [st["by_session"][i] for i in (3, 5, 8, 9, 11, 12)] == ["T", "T", "T", "U", "R", "N"] and len(st["by_session"]) == len(ds)
    assert st["counts"] == {"T": 3, "U": 1, "R": 1, "N": len(ds) - 5} and st["not_evaluable"] == 4 and st["rejected_because"][0]["count"] == 1
    assert row["metrics"]["trades"] == 4 and row["metrics"]["sessions_entered"] == 3 and row["metrics"]["unresolved"] == {"count": 1, "worst_case_usd": -300.0, "positions": [{"date": ds[9], "max_loss": 300.0, "units": None}]}
    assert reg.sessions_of(row) == ds and reg.verify()["intact"] is True and reg.verify()["session_dates"]["intact"] is True


def test_a_session_without_stored_prices_is_missing_and_not_idle():
    ds = days()[:6]
    rec = {"_trades": [{"entry_date": ds[0], "pnl": 1.0}], "_raw": {"moments": [{"date": ds[0]}, {"date": ds[1]}, {"date": ds[2]}]}}
    st = LO.session_states(rec, ds, stored={ds[0], ds[1], ds[4], ds[5]})
    assert st["by_session"] == "TRMMNN" and st["missing_known"] is True
    assert LO.session_states(rec, ds)["by_session"] == "TRRNNN" and LO.session_states(rec, ds)["missing_known"] is False  # not known, and said so
    assert LO.session_states({"_trades": []}, ds)["by_session"] == "??????"
    assert LO.stored_sessions(Engine([]), PLAN) is None


def test_a_trade_outside_the_split_is_refused_and_never_dropped(tmp_path):
    reg = Registry(tmp_path / "lab")
    eng = Engine([])
    eng.tool_run_backtest = lambda plan: setattr(eng, "rec", {"_trades": [{"entry_date": "2023-06-01", "pnl": 5.0}]}) or {"result_id": "r", "status": "confirmed", "figures": {}}
    with pytest.raises(ValueError, match="outside the split"):
        run(reg, eng)
    assert reg.rows()[0]["status"] == "failed"


def old_row(reg, vec, family="o", spec=None, trades=None, split="development", **k):
    """A row as V13 and V14 wrote it: 0 on a day without a trade, the same dollars twice, no rule named."""
    a, b = LO.split_period(split)
    s = spec or LO.candidate_spec(PLAN)
    return reg.record([{"team": "E", "family": family, "role": "research", "asset": "options", "spec": s, "spec_hash": spec_hash(s), "split": split, "status": "ok", "data_fingerprint": None,
                        "protocol": P.fingerprint(), "period": {"start": a.isoformat(), "end": b.isoformat()},
                        "metrics": {"trades": int((np.asarray(vec) != 0).sum()) if trades is None else trades, "net_usd": float(np.sum(vec)), "figures": {"average_units": 1.0}}, **k}],
                      np.stack([vec, vec])[None])[0]


def test_an_older_row_reads_as_the_same_trades(tmp_path):
    ds = days()
    reg = Registry(tmp_path / "lab")
    vec = np.zeros(len(ds))
    vec[[3, 8]] = 12.5, 30.0
    old = old_row(reg, vec)
    new = run(reg, Engine([{"entry_date": ds[3], "pnl": 12.5}, {"entry_date": ds[8], "pnl": 30.0}]), family="o2")
    assert np.isfinite(reg.trade_vector(old)).sum() == 2 and same_trades(reg.trade_vector(old), reg.trade_vector(new))
    assert reg.sessions_of(old) == ds  # by the period the row names and the exchange calendar


# ----------------------------------------------------------------------------- overlap and sameness
def test_plans_that_never_traded_or_were_idle_together_are_not_the_same_trades(tmp_path):
    # the plans here and in the next test differed by a note, which no engine reads: that is one plan spelled twice, and is now recognised as such
    n = len(days())
    assert same_trades(np.zeros((2, n)), np.zeros((2, n))) is False
    reg = Registry(tmp_path / "lab")
    x, y = np.zeros(n), np.zeros(n)
    a = old_row(reg, x, spec=LO.candidate_spec({**PLAN, "prices": "intraday"}))
    old_row(reg, y, spec=LO.candidate_spec({**PLAN, "prices": "end_of_day"}))
    assert a["metrics"]["trades"] == 0
    reg.register_candidate("o", LO.candidate_spec({**PLAN, "prices": "intraday"}), "E")
    reg.register_candidate("o", LO.candidate_spec({**PLAN, "prices": "end_of_day"}), "E")  # was refused as "the same strategy spelled differently"
    one, two = np.zeros(n), np.zeros(n)
    one[[4, 9]] = two[[4, 9]] = 15.0, -8.0
    old_row(reg, one, "p", LO.candidate_spec({**PLAN, "early_close": "skip_day"}))
    old_row(reg, two, "q", LO.candidate_spec({**PLAN, "early_close": "exit_at_close"}))
    reg.register_candidate("p", LO.candidate_spec({**PLAN, "early_close": "skip_day"}), "E")
    with pytest.raises(P.ProtocolError, match="same strategy spelled differently"):  # positive control: the same trades are found
        reg.register_candidate("q", LO.candidate_spec({**PLAN, "early_close": "exit_at_close"}), "E")


@pytest.mark.parametrize("theirs, spent", [(range(100, 110), False), (range(5, 14), True)], ids=["other days", "nine of its ten days"])
def test_the_owners_plan_loses_its_final_test_for_shared_trades_and_not_for_shared_idle_days(tmp_path, theirs, spent):
    n = len(days())
    src = Registry(tmp_path / "A" / "registry")
    a = np.zeros(n)
    a[5:15] = np.arange(1, 11) * 3.0
    first = {**PLAN, "prices": "intraday"}
    old_row(src, a, "fa", LO.candidate_spec(first))
    src.register_candidate("fa", LO.candidate_spec(first), "A")
    old_row(src, a, "fa", LO.candidate_spec(first), split="holdout", role="evaluation_officer")
    MG.merge([src.path], tmp_path / "closed")
    own = OL.Beside(tmp_path / "own", Registry(tmp_path / "closed"))
    b = np.zeros(n)
    b[list(theirs)] = np.arange(1, 1 + len(theirs)) * 3.0
    mine = {**PLAN, "prices": "end_of_day"}
    run(own, Engine([{"entry_date": d, "pnl": float(b[i])} for i, d in enumerate(days()) if b[i]]), family="fb", plan=mine)
    c = own.register_candidate("fb", LO.candidate_spec(mine), "owner")
    assert bool(c.get("holdout_spent")) is spent and bool(c.get("overlap")) is spent
    if spent:
        assert (c["overlap"]["shared"], c["overlap"]["mine"], c["overlap"]["theirs"]) == (9, 9, 10)


def test_dollars_and_basis_points_are_never_the_same_trades(tmp_path):
    reg = Registry(tmp_path / "lab")
    x = np.random.default_rng(2).normal(2, 5, 60)
    s = {"kind": "options_plan", "plan": {"a": 1}}
    base = {"team": "T", "role": "research", "split": "development", "status": "ok", "metrics": {"trades": 60}}
    usd = reg.record([{**base, "family": "u", "asset": "options", "spec": s, "spec_hash": spec_hash(s)}], np.stack([x, x])[None])[0]
    bp = reg.record([{**base, "family": "b", "asset": "underlying", "spec": {"b": 1}, "spec_hash": "b"}], np.stack([x, x])[None])[0]
    assert reg.provenance(usd) != reg.provenance(bp) and reg.twins(usd) == []


# ----------------------------------------------------------------------------- the options protocol
def test_a_winning_plan_is_judged_in_dollars_and_not_rejected_for_having_no_basis_points(tmp_path):
    reg = Registry(tmp_path / "lab")
    row = run(reg, Engine(winning("development")))
    ev = LB.evidence_from(reg, "o", row["id"])
    assert ev.dev_mean_bp is None and ev.options["protocol"] == "options-15.2"  # no field named bp holds dollars
    d = ev.options["splits"]["development"]
    assert d["verdict"] == "positive against zero; no benchmark recorded" and d["unit"] == "dollars per one-lot"
    assert d["against_benchmark"]["reading"] == "not recorded" and "never called drift-adjusted" in d["against_benchmark"]["why"]
    assert d["meaningful_size"]["size"] == pytest.approx(4.0)  # its own costs, once more
    cls, why = LB.classify(ev)
    assert cls == "Exploratory" and "not positive on development after costs" not in " ".join(why) and "not taken to validation" in why
    losing = run(reg, Engine(winning("development", mean=-30.0)), family="l")
    assert LB.classify(LB.evidence_from(reg, "l", losing["id"]))[0] == "Rejected"


def test_one_year_of_validation_is_judged_by_half_years(tmp_path):
    """The rule for shares needs two positive years; the options validation is one year, so no plan could ever pass it."""
    a, b = P.SPLITS["options"]["validation"]
    assert a.year == b.year and P.VALIDATION_YEARS_POSITIVE == 2
    reg = Registry(tmp_path / "lab")
    eng = Engine(winning("development") + winning("validation", seed=2))
    dev = run(reg, eng)
    reg.register_candidate("o", LO.candidate_spec(PLAN), "E")
    val = run(reg, eng, "validation")
    ev = LB.evidence_from(reg, "o", dev["id"])
    v = ev.options["splits"]["validation"]
    assert v["evaluation"] == val["id"] and len(v["half_years"]) == 2 and all(h["mean_usd"] > 0 for h in v["half_years"].values())
    assert LB.validation_passed(ev) == (True, [])  # positive control: a plan can pass
    # one losing half-year, or too few sessions, does not pass
    ds = days("validation")
    lost = [{**t, "pnl": -20.0 if t["entry_date"] >= f"{ds[0][:4]}-07-01" else 200.0 + i % 3} for i, t in enumerate(winning("validation"))]
    for seed, name, trades, words in ((5, "half", lost, "positive in 1 of the 2 half-years"), (6, "few", winning("validation", every=8), "does not give it the 50")):
        plan = {**PLAN, "note": name}
        run(reg, Engine(winning("development", seed=seed)), family=name, plan=plan)
        c = reg.register_candidate(name, LO.candidate_spec(plan), "E")
        run(reg, Engine(trades), "validation", family=name, plan=plan)
        ok, why = LB.validation_passed(LB.evidence_from(reg, name, c["development_evaluation"]))
        assert not ok and words in why[0], (name, why)


def test_too_few_trades_is_said_as_insufficient_evidence_not_as_a_loss(tmp_path):
    reg = Registry(tmp_path / "lab")
    row = run(reg, Engine(winning("development", every=5)))
    v = E15.verdict(reg, row["id"])
    assert v["verdict"] == "insufficient evidence" and "does not give it the 100" in " ".join(v["reasons"])
    assert LB.classify(LB.evidence_from(reg, "o", row["id"]))[0] == "Inconclusive"


def test_results_are_per_one_lot_and_as_a_share_of_the_capital_at_risk(tmp_path):
    reg = Registry(tmp_path / "lab")
    one = E15.verdict(reg, run(reg, Engine(winning("development")), family="one")["id"])["splits"]["development"]
    ten = E15.verdict(reg, run(reg, Engine(winning("development", units=10)), family="ten", plan={**PLAN, "note": "ten"})["id"])["splits"]["development"]
    assert one["against_zero"]["mean"] == pytest.approx(30.0) and ten["against_zero"]["mean"] == pytest.approx(30.0)
    assert one["capital_at_risk_percent"]["mean"] == pytest.approx(100 * 30 / 250) and ten["capital_at_risk_percent"]["mean"] == pytest.approx(12.0)
    naked = [{**t, "max_loss": None} for t in winning("development")]
    none = E15.verdict(reg, run(reg, Engine(naked), family="naked", plan={**PLAN, "note": "naked"})["id"])["splits"]["development"]
    assert none["capital_at_risk_percent"]["mean"] is None and "no largest loss" in none["capital_at_risk_percent"]["why"]


def test_positions_without_an_exit_price_cannot_make_a_plan_look_better(tmp_path):
    reg = Registry(tmp_path / "lab")
    ds = days()
    won = winning("development", mean=8.0, sd=20.0)
    stuck = [{"entry_date": d, "max_loss": 400.0} for d in ds[10:22]]
    v = E15.verdict(reg, run(reg, Engine(won, unresolved=stuck))["id"])
    assert v["verdict"] == "insufficient evidence" and "never got an exit price" in v["reasons"][-1]
    fine = E15.verdict(reg, run(reg, Engine(won, unresolved=stuck[:1]), family="o2", plan={**PLAN, "note": "2"})["id"])
    assert fine["verdict"] == "positive against zero; no benchmark recorded"  # positive control: the worst case of one is covered
    naked = E15.verdict(reg, run(reg, Engine(won, unresolved=[{"entry_date": ds[4], "max_loss": None}]), family="o3", plan={**PLAN, "note": "3"})["id"])
    assert naked["verdict"] == "insufficient evidence" and "could not be bounded" in naked["reasons"][-1]


@pytest.mark.parametrize("kinds, said", [({"unavailable": 0}, False), ({"unavailable": 3}, True), (None, True)])
def test_an_older_row_that_does_not_say_what_was_left_open_is_not_taken_as_nothing_left_open(tmp_path, kinds, said):
    reg = Registry(tmp_path / "lab")
    ds = days()
    x = np.zeros(len(ds))
    x[::2] = [t["pnl"] for t in winning("development", every=2)]
    row = old_row(reg, x)
    fig = {"average_units": 1.0, "total_costs": 400.0, **({"exit_kinds": kinds} if kinds else {})}
    row = reg.record([{k: v for k, v in {**row, "family": "p", "metrics": {**row["metrics"], "figures": fig}}.items() if k not in ("id", "seq", "prev", "time", "vector")}], np.stack([x, x])[None])[0]
    v = E15.verdict(reg, row["id"])
    # the first case was called positive: an older row does not say how much a trade could lose either, so a rare large loss cannot be bounded (rare_loss)
    assert v["verdict"] == "insufficient evidence" and v["splits"]["development"]["sessions_entered"] == len(ds[::2])
    assert "largest loss" in v["reasons"][0] and any("without an exit price" in r or "never got an exit price" in r for r in v["reasons"]) is said


def test_the_slippage_stress_is_a_diagnostic_and_neither_a_trial_nor_a_column(tmp_path):
    reg = Registry(tmp_path / "lab")
    eng = Engine(winning("development"), cost=10.0)
    row = run(reg, eng)
    before = LS.family_test(reg, "o")
    x2 = run(reg, eng, slippage_mult=2.0)
    after = LS.family_test(reg, "o")
    assert x2["variant_of"] == row["spec_hash"] != x2["spec_hash"] and reg.count("o") == 2 and reg.trials("o") == 1
    assert before["columns"] == after["columns"] == 1 and after["adjusted_p"] == before["adjusted_p"]
    d = E15.verdict(reg, row["id"])["splits"]["development"]
    assert d["at_double_slippage"] == {"evaluation": x2["id"], "mean_usd": pytest.approx(20.0)}
    cs = RB.cost_stress(row, reg)
    assert cs["1x"] is None and cs["usd_per_trade"] == {"1x": pytest.approx(30.0), "2x_slippage": pytest.approx(20.0)} and cs["positive_at_2x"] is True  # dollars never stand as bp
    assert RB.cost_stress(row)["positive_at_2x"] is False
    assert "not run at 2x slippage" not in LB.classify(LB.evidence_from(reg, "o", row["id"]))[1]
    with pytest.raises(P.ProtocolError, match="not a registered candidate"):
        run(reg, eng, "validation", slippage_mult=2.0)
    reg.register_candidate("o", LO.candidate_spec(PLAN), "E")
    with pytest.raises(P.ProtocolError, match="after the plan's own evaluation"):  # it was allowed first: a look at a validation that nothing counted
        run(reg, eng, "validation", slippage_mult=2.0)
    eng.trades = winning("development") + winning("validation", seed=2)
    run(reg, eng, "validation")
    assert run(reg, eng, "validation", slippage_mult=2.0)["variant_of"] == row["spec_hash"]


# ----------------------------------------------------------------------------- a pair is one portfolio
LEG = lambda sym, side, a="10:00", b="15:00": {"symbol": sym, "entry": {"type": "time", "at": a}, "direction": side, "exit": {"at": b}}


@pytest.fixture(scope="module")
def two():
    """SYNTHETIC: a market both follow, and QQQ 3 bp ahead of SPY between 10:00 and 15:00 on average."""
    dates = [str(x) for x in np.arange(np.datetime64("2019-01-01"), np.datetime64("2023-12-31")) if np.is_busday(x)]
    S, g = len(dates), np.random.default_rng(8)
    market = g.normal(0, 0.0005, (S, D.MINUTES))
    ahead = np.zeros((S, D.MINUTES))
    ahead[:, 30:330] = 3e-4 / 300

    def bars(extra, seed):
        c = 100 * np.exp(np.cumsum(market + extra + np.random.default_rng(seed).normal(0, 0.00005, (S, D.MINUTES)), axis=1))
        o = np.concatenate([np.full((S, 1), 100.0), c[:, :-1]], axis=1)
        return np.stack([o, np.maximum(o, c) * 1.0001, np.minimum(o, c) * 0.9999, c, np.full_like(c, 1000.0)])
    return D.from_arrays(dates, {"SPY": bars(0.0, 1), "QQQ": bars(ahead, 2)}, label="SYNTHETIC pair")


def test_a_pair_is_one_evaluation_with_both_legs_costs_and_half_the_budget_in_each(two, tmp_path):
    reg, legs = Registry(tmp_path / "lab"), Registry(tmp_path / "legs")
    row = E15.evaluate_pair(LEG("QQQ", "long"), LEG("SPY", "short"), two, registry=reg, team="T", family="lead")
    assert reg.count() == 1 and reg.trials() == 1 and row["spec"]["kind"] == "pair" and row["spec"]["weights"] == [0.5, 0.5]
    a = St.evaluate(LEG("QQQ", "long"), two, registry=legs, team="T", family="a", full=False)
    b = St.evaluate(LEG("SPY", "short"), two, registry=legs, team="T", family="b", full=False)
    va, vb, v = (np.asarray(r.vector(x), float) for r, x in ((legs, a), (legs, b), (reg, row)))
    assert np.allclose(v[0], 0.5 * (va[0] + vb[0]), equal_nan=True, atol=1e-4) and np.allclose(v[1], 0.5 * (va[1] + vb[1]), equal_nan=True, atol=1e-4)
    # and by hand from the bars: in at the open of 10:00, out at the open of 15:00, 0.5 bp of what is traded on each side of each leg
    at = [list(map(str, two.dates)).index(d) for d in row["sessions"]]
    q, s = (two.symbols[k].open[at, 330] / two.symbols[k].open[at, 30] for k in ("QQQ", "SPY"))
    assert np.allclose(v[0], 0.5 * (((q - 1) * 1e4 - 0.5 - 0.5 * q) + ((1 - s) * 1e4 - 0.5 - 0.5 * s)), atol=1e-2)
    m = row["metrics"]
    # costs: 0.5 bp a side, two sides, two legs, half the budget in each = 1 bp of the gross amount, and one more at twice the costs
    assert m["mean_bp"] - m["mean_bp_2x"] == pytest.approx(1.0, abs=0.01)
    assert reg.sessions_of(row) == row["sessions"] and m["pair"]["not_together"] == 0
    assert 0 < m["report"]["placebo"]["p"] <= 1 and m["report"]["placebo"]["p_rule"] == "(1+k)/(1+n)"


def test_the_hedge_is_what_makes_the_pair_and_its_benchmark_is_the_pair(two, tmp_path):
    """The leg alone carries the market's noise; the pair does not, so that what it is ahead by can be seen."""
    reg = Registry(tmp_path / "lab")
    row = E15.evaluate_pair(LEG("QQQ", "long"), LEG("SPY", "short"), two, registry=reg, team="T", family="lead")
    leg = St.evaluate(LEG("QQQ", "long"), two, registry=reg, team="T", family="leg")
    assert np.nanstd(reg.trade_vector(row)) < 0.2 * np.nanstd(reg.trade_vector(leg))
    v = E15.verdict(reg, row["id"])["splits"]["development"]
    assert v["against_zero"]["reading"] == "above zero"
    # held every session at the same minutes, the pair IS its benchmark: nothing is left in excess of it
    assert abs(v["against_benchmark"]["mean"]) < 1.2 and v["verdict"] != "positive on development only"


def test_only_sessions_on_which_both_legs_traded_together_count(two, tmp_path):
    broken = D.from_arrays([str(d) for d in two.dates], {s: np.stack([two.symbols[s].open, two.symbols[s].high, two.symbols[s].low, two.symbols[s].close, two.symbols[s].volume]) for s in ("SPY", "QQQ")},
                           label="SYNTHETIC pair with holes")
    for f in ("open", "high", "low", "close"):
        getattr(broken.symbols["QQQ"], f)[40:45] = np.nan
    reg = Registry(tmp_path / "lab")
    row = E15.evaluate_pair(LEG("QQQ", "long"), LEG("SPY", "short"), broken, registry=reg, team="T", family="lead", full=False)
    v = reg.trade_vector(row)
    assert not np.isfinite(v[40:45]).any() and np.isfinite(v).sum() == v.size - 5 and row["metrics"]["pair"]["not_together"] == 5


@pytest.mark.parametrize("a, b, words", [
    (LEG("SPY", "long"), LEG("SPY", "short"), "two different symbols"),
    (LEG("QQQ", "long"), LEG("SPY", "short", a="10:05"), "same minutes"),
    ({**LEG("QQQ", "long"), "exit": {"at": "15:00", "stop": {"kind": "pct", "value": 0.5}}}, LEG("SPY", "short"), "without its hedge"),
    ({"symbol": "QQQ", "entry": {"type": "or_break", "minutes": 15}, "direction": "long", "exit": {"at": "15:00"}}, LEG("SPY", "short"), "one clock time"),
])
def test_what_is_not_a_pair_is_refused_with_its_reason(a, b, words):
    with pytest.raises(ValueError, match=words):
        E15.pair_spec(a, b)


def test_two_legs_on_the_same_side_are_a_basket_and_not_a_pair(two, tmp_path):
    reg = Registry(tmp_path / "lab")
    with pytest.raises(ValueError, match="basket"):
        E15.evaluate_pair(LEG("QQQ", "long"), LEG("SPY", "long"), two, registry=reg, team="T", family="lead", full=False)
    assert [r["status"] for r in reg.rows()] == ["failed"]  # it was tried, and it is counted


def test_a_pair_goes_through_the_same_gates_as_any_rule(two, tmp_path):
    reg = Registry(tmp_path / "lab")
    legs = LEG("QQQ", "long"), LEG("SPY", "short")
    with pytest.raises(P.ProtocolError, match="registered candidates only"):
        E15.evaluate_pair(*legs, two, "validation", registry=reg, team="T", family="lead")
    dev = E15.evaluate_pair(*legs, two, registry=reg, team="T", family="lead")
    c = reg.register_candidate("lead", dev["spec"], "T")
    val = E15.evaluate_pair(*legs, two, "validation", registry=reg, team="T", family="lead")
    assert val["candidate"] == c["candidate"] and reg.candidates()[0]["development_evaluation"] == dev["id"]
    with pytest.raises(P.ProtocolError):
        E15.evaluate_pair(*legs, two, "holdout", registry=reg, team="T", family="lead")
    assert set(E15.verdict(reg, dev["id"])["splits"]) == {"development", "validation"} and LS.validation_bh(reg)[c["candidate"]]["evaluation"] == val["id"]


def test_a_pairs_grid_moves_both_legs_and_gives_it_neighbours(two, tmp_path):
    reg = Registry(tmp_path / "lab")
    out = E15.evaluate_pair_grid(LEG("QQQ", "long"), LEG("SPY", "short"), {"entry.at": ["10:00", "10:15", "10:30"], "exit.at": ["14:30", "15:00"]}, two, registry=reg, team="T", family="lead")
    assert len(out["rows"]) == 6 and reg.trials("lead") == 6 and all(r["spec"]["legs"][0]["entry"] == r["spec"]["legs"][1]["entry"] for r in out["rows"])
    st = RB.stability(reg, "lead", out["rows"][3]["spec"])
    assert st["neighbours"] == 3 and st["stable"] is not None and LS.family_test(reg, "lead")["columns"] == 6


def test_an_older_pair_of_two_rows_is_read_as_one_portfolio_without_being_changed(two, tmp_path):
    reg, one = Registry(tmp_path / "lab"), Registry(tmp_path / "one")
    a = St.evaluate(LEG("QQQ", "long"), two, registry=reg, team="T", family="a", full=False)
    b = St.evaluate(LEG("SPY", "short"), two, registry=reg, team="T", family="b", full=False)
    size = (reg.path / "registry.jsonl").stat().st_size
    v = E15.pair_of_legs(reg, a["id"], b["id"])
    row = E15.evaluate_pair(LEG("QQQ", "long"), LEG("SPY", "short"), two, registry=one, team="T", family="lead", full=False)
    assert v["against_zero"]["mean"] == pytest.approx(row["metrics"]["mean_bp"], abs=1e-4) and v["sessions_one_leg_only"] == 0
    assert (reg.path / "registry.jsonl").stat().st_size == size


# ----------------------------------------------------------------------------- the real plan engine, on a hand-written option store
def test_the_real_engine_fills_the_same_fields(store, tmp_path, monkeypatch):  # noqa: F811
    from datetime import timedelta

    from strata.plan import toolkit as T
    from strata.plan.worker import Inline
    first, last = min(DAYS), max(DAYS) + timedelta(days=7)
    monkeypatch.setattr(LO, "split_period", lambda split: (first, last))
    kit = T.Toolkit(store=store, results=tmp_path / "plan_results", runner=Inline(store.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results")
    plan = {"kind": "backtest", "symbol": "SPY", "legs": [CALL], "entry": {"at": ["10:00"]}, "exits": {"time": "15:55"}}  # it ran at no costs, which the lab no longer accepts
    reg = Registry(tmp_path / "lab")
    row = run(reg, kit, plan=plan)
    m, ds = row["metrics"], [d.isoformat() for d in cal.trading_days(first, last)]
    traded = {d.isoformat() for d in DAYS}
    assert row["status"] == "ok" and m["trades"] == len(DAYS) and m["sessions_entered"] == len(DAYS)
    st = m["session_states"]
    assert {d for d, x in zip(ds, st["by_session"]) if x == "T"} == traded and st["missing_known"] is True
    assert all(x == "M" for d, x in zip(ds, st["by_session"]) if d not in traded)  # no prices are stored for the days after: missing, not idle
    t = m["trade_table"]
    assert sorted(t["date"]) == sorted(traded) and all(u == 1 for u in t["units"]) and all(x and x > 0 for x in t["max_loss"])
    assert np.nansum(reg.trade_vector(row)) == pytest.approx(m["figures"]["net_pnl"], abs=0.01)
    v = E15.verdict(reg, row["id"])
    assert v["verdict"] == "insufficient evidence" and v["splits"]["development"]["capital_at_risk_percent"]["trades"] == len(DAYS)


# ----------------------------------------------------------------------------- the review of 2026-12-24
def test_a_plan_is_not_run_under_the_name_of_a_stress_nor_at_costs_of_its_own(tmp_path):
    reg = Registry(tmp_path / "lab")
    eng = Engine(winning("development"), cost=10.0)
    for m in (1.0000001, 0.01, 3.0):
        with pytest.raises(P.ProtocolError, match="twice the slippage"):
            run(reg, eng, slippage_mult=m)
    with pytest.raises(P.ProtocolError, match="after the plan's own evaluation"):
        run(reg, eng, slippage_mult=2.0)
    for costs in ({"slippage_percent": 0}, {"commission_per_contract": 0.1}):
        with pytest.raises(P.ProtocolError, match="below the application's standard"):
            run(reg, eng, plan={**PLAN, "costs": costs})
    assert reg.count() == 0
    run(reg, eng)  # positive controls: the plan itself, its stress, and a plan at higher costs
    assert run(reg, eng, slippage_mult=2.0)["variant"]["slippage_mult"] == 2.0 and run(reg, eng, plan={**PLAN, "costs": {"slippage_percent": 5.0}})["status"] == "ok"


# ----------------------------------------------------------------------------- where the lab meets calculation 7.4.0
@pytest.mark.parametrize("costs, stressed", [
    ({"slippage_at_least": 0.01}, {"slippage_percent": 6.0, "slippage_dollars": 0.0, "slippage_at_least": 0.02}),
    ({"slippage_percent": 4, "slippage_at_least": None}, {"slippage_percent": 8.0, "slippage_dollars": 0.0, "slippage_at_least": None}),
    ({"commission_per_contract": 1.0}, {"commission_per_contract": 1.0, "slippage_percent": 6.0, "slippage_dollars": 0.0})], ids=["a cent at least", "none, said", "none"])
def test_a_least_slippage_is_no_cost_below_the_standard_and_is_doubled_with_the_others(tmp_path, costs, stressed):
    """The calculation got one more cost, which has no standard amount. The lab compared it with one, and every plan that named it ended in a
    TypeError; and a stress that leaves it as it is, is none on a cheap option, where it decides the fill."""
    class Keeps(Engine):
        def tool_run_backtest(self, plan):
            self.asked = plan["costs"]
            return super().tool_run_backtest(plan)
    reg, eng, plan = Registry(tmp_path / "lab"), Keeps(winning("development"), cost=10.0), {**PLAN, "costs": costs}
    assert LO.costs_below(plan) == ""
    row = run(reg, eng, plan=plan)
    assert eng.asked == costs
    x2 = run(reg, eng, plan=plan, slippage_mult=2.0)
    assert eng.asked == stressed and x2["variant_of"] == row["spec_hash"]
    dev = E15.verdict(reg, row["id"])["splits"]["development"]
    assert dev["at_double_slippage"]["evaluation"] == x2["id"] and not any("standard" in w for w in dev["reasons"])
    with pytest.raises(P.ProtocolError, match="slippage percent 1, the standard is 3"):  # and it makes no low cost good
        run(reg, eng, plan={**PLAN, "costs": {**costs, "slippage_percent": 1}})


def test_every_cost_a_plan_can_name_is_understood_by_the_lab():
    """The next setting that is added to a plan's costs is met here, not in the owner's record."""
    from strata.plan.schema import Costs
    top = {"commission_per_contract": 10, "slippage_percent": 25, "slippage_dollars": 5, "slippage_at_least": 1}
    assert set(top) == set(Costs.model_fields), "a new cost: say in strata/lab/options.py what its standard is and whether a stress doubles it"
    assert LO.costs_below({"costs": top}) == "" and LO.costs_below({"costs": Costs().model_dump()}) == ""


def test_twice_the_slippage_is_twice_on_every_fill_of_the_real_engine(store, tmp_path, monkeypatch):  # noqa: F811
    from datetime import timedelta

    from strata.config import ENGINE_VERSION
    from strata.plan import toolkit as T
    from strata.plan.worker import Inline
    monkeypatch.setattr(LO, "split_period", lambda split: (min(DAYS), max(DAYS) + timedelta(days=7)))
    kit = T.Toolkit(store=store, results=tmp_path / "plan_results", runner=Inline(store.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results")
    plan = {"kind": "backtest", "symbol": "SPY", "legs": [CALL], "entry": {"at": ["10:00"]}, "exits": {"time": "15:55"}, "costs": {"slippage_at_least": 0.05}}
    reg = Registry(tmp_path / "lab")

    def worse(row) -> list[tuple]:
        return [(l[f"{w}_print"], abs(l[f"{w}_price"] - l[f"{w}_print"])) for t in kit.results.load(row["metrics"]["result_id"])["_trades"] for l in t["legs"] for w in ("entry", "exit")]
    once, twice = worse(run(reg, kit, plan=plan)), worse(run(reg, kit, plan=plan, slippage_mult=2.0))
    assert len(once) == 2 * len(DAYS) and {p * 0.03 < 0.05 for p, _ in once} == {True, False}  # fills that the least decides, and fills that the percentage does
    assert [x for _, x in once] == pytest.approx([max(0.05, 0.03 * p) for p, _ in once])
    assert twice == [(p, pytest.approx(2 * x)) for p, x in once]
    # a row's `code` is the lab's own source; its figures come from the application's calculation, and 7.4.0 takes trades that 7.3.0 refused
    assert [r["metrics"]["calculation"] for r in reg.rows()] == [ENGINE_VERSION] * 2


def test_a_look_recorded_as_a_variant_is_counted_and_no_smaller_stress_is_read_as_twice_the_costs(tmp_path):
    """Rows an earlier version let in: 60 plans, each run only at 1.0000001 times its slippage, and a plan 'stressed' at a hundredth of it."""
    reg = Registry(tmp_path / "lab")
    g, n = np.random.default_rng(3), len(days())
    for i in range(60):
        s = LO.candidate_spec({**PLAN, "n": i})
        old_row(reg, g.normal(0, 60, n), spec={**s, "x": 1}, variant_of=spec_hash(s), variant={"kind": "cost_stress", "slippage_mult": 1.0000001})
    assert reg.trials("o") == 60 and LS.family_test(reg, "o")["columns"] == 60
    row = run(reg, Engine(winning("development")), family="p")
    old_row(reg, np.full(n, 90.0), family="p", spec={"k": 2}, variant_of=row["spec_hash"], variant={"kind": "cost_stress", "slippage_mult": 0.01})
    assert RB.cost_stress(row, reg)["positive_at_2x"] is False and E15.verdict(reg, row["id"])["splits"]["development"]["at_double_slippage"] is None


def test_positions_left_open_are_judged_at_their_loss_on_their_own_days(tmp_path):
    reg = Registry(tmp_path / "lab")
    ds = days()
    won = [t for t in winning("development", mean=8.0, sd=6.0, risk=90.0) if t["entry_date"] not in ds[10:200:12]]
    stuck = [{"entry_date": d, "max_loss": 90.0, "units": 1} for d in ds[10:200:12]]  # their total is small beside the gains: the sum stays positive
    row = run(reg, Engine(won, unresolved=stuck))
    d = E15.verdict(reg, row["id"])["splits"]["development"]
    assert sum(t["pnl"] for t in won) - 90 * len(stuck) > 0 and d["verdict"] == "insufficient evidence" and "had each lost all it could" in d["reasons"][-1]
    assert d["with_unresolved_at_their_loss"]["trades"] == len(ds)
    clean = E15.verdict(reg, run(reg, Engine(won), family="c", plan={**PLAN, "prices": "intraday"})["id"])
    assert clean["verdict"] == "positive against zero; no benchmark recorded"  # positive control


def test_a_trade_without_a_result_is_not_a_result_of_zero(tmp_path):
    reg = Registry(tmp_path / "lab")
    ts = winning("development")
    for t in ts[::2]:
        t["pnl"] = float("nan")
    eng = Engine(ts)
    m = run(reg, eng)["metrics"]
    assert m["unresolved"]["count"] == len(ts[::2]) and m["sessions_entered"] == len(ts) - len(ts[::2]) and m["trade_table"]["pnl"][0] is None
    assert m["session_states"]["counts"]["U"] == len(ts[::2])


def test_a_loss_that_has_not_come_yet_is_not_taken_as_one_that_cannot(tmp_path):
    reg = Registry(tmp_path / "lab")
    small = winning("development", mean=5.0, sd=4.0, risk=900.0)  # wins a little nearly every day and can lose 900: nothing says how often it will
    d = E15.verdict(reg, run(reg, Engine(small))["id"])["splits"]["development"]
    assert d["against_zero"]["reading"] == "above zero" and d["verdict"] == "insufficient evidence" and "upper 95% bound" in d["reasons"][0]
    fine = E15.verdict(reg, run(reg, Engine(winning("development")), family="b", plan={**PLAN, "prices": "intraday"})["id"])
    assert fine["verdict"] == "positive against zero; no benchmark recorded"  # positive control: with the bound's share of full losses it still wins
    assert E15.upper_share(0, 100) == pytest.approx(1 - 0.05 ** 0.01) and E15.upper_share(3, 100) == pytest.approx(0.0757, abs=2e-3)
    none = E15.rare_loss([1.0, 2.0], [None, 5.0])[1]
    assert "not recorded or not limited" in none and E15.rare_loss([-5.0] * 6 + [9.0] * 90, [5.0] * 96)[1] == ""  # losses that were seen are in the average


def test_the_best_of_a_search_is_not_a_positive_plan(tmp_path):
    reg = Registry(tmp_path / "lab")
    # forty plans that come out as chance has it, from 1.6 standard errors below zero to 2.2 above: the last looks good alone
    for i, t in enumerate([*np.linspace(-1.6, 1.6, 39), 2.2]):
        ts = winning("development", mean=90 * t / len(days()) ** 0.5, sd=90.0, risk=400.0, seed=i)
        best = run(reg, Engine(ts), plan={**PLAN, "entry": {"at": [f"10:{i:02d}"]}})
    d = E15.verdict(reg, best["id"])["splits"]["development"]
    assert d["against_zero"]["p_one_sided"] < 0.05 <= d["p_adjusted"] and d["verdict"] == "not distinguishable from zero" and "40 configurations" in d["correction"]


def test_two_legs_read_together_are_a_reading_and_never_evidence(two, tmp_path):
    reg = Registry(tmp_path / "lab")
    n = 600
    x = np.random.default_rng(2).normal(0, 20, n)
    x = 6 + 20 * (x - x.mean()) / x.std()
    ids = {}
    for name, leg in (("a", LEG("QQQ", "long")), ("b", LEG("SPY", "short")), ("later", LEG("SPY", "short", "11:00")), ("same side", LEG("SPY", "long"))):
        s = St.normalise(leg)
        ids[name] = reg.record([{"team": "T", "family": name, "role": "research", "asset": "underlying", "spec": s, "spec_hash": spec_hash(s), "split": "validation", "status": "ok",
                                 "data_fingerprint": "synthetic", "protocol": P.fingerprint(), "metrics": {"trades": n}}], np.stack([x, x - 0.4])[None])[0]["id"]
    v = E15.pair_of_legs(reg, ids["a"], ids["b"])
    assert v["against_zero"]["reading"] == "above zero" and v["verdict"] == "insufficient evidence" and "a reading, not evidence" in v["reasons"][-1] and v["independent"] is False
    for other in ("a", "later", "same side"):
        with pytest.raises(ValueError):
            E15.pair_of_legs(reg, ids["a"], ids[other])

