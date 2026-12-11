"""V11: the remaining defects of the V10 audit (re-verification, scratch maps audit_reverify.md and audit_other_open.md).

Every answer sentence below was first reproduced with the same synthetic inputs the re-verification used (its
tmpl_check.py); each test builds the answer and asserts the sentence is right or absent.
"""
from __future__ import annotations

import random

import pytest

from strata.ai import answer as ANS
from tests.test_v11_audit_levels import levels  # noqa: F401  (fixture: SPY sessions and a VIX file with a holiday row)


def _all(a: dict) -> str:
    return " ".join([a.get("headline") or "", a.get("matters") or ""] + list(a.get("happened") or []) + list(a.get("cause") or []) + list(a.get("lines") or []))


# ----------------------------------------------------------------------------- the VIX of the instrument's previous session
def test_the_engine_reads_the_vix_of_the_instruments_previous_session(levels):  # noqa: F811
    """01-16 follows 01-12 (VIX 15); the VIX file's previous row is the holiday row of 01-15 (30). The engine's
    vix_prev_close took that row and counted 01-16 as "VIX above 20"."""
    from strata.research.study import run_study
    cfg = {"symbol": "SPY", "start": "2024-01-03", "end": "2024-01-17", "entry_time": "open", "target": {"kind": "pct", "value": 0.0}, "measure": "close",
           "direction": "up", "horizon": {"kind": "session"},
           "condition": {"kind": "group", "op": "and", "children": [{"kind": "cond", "type": "expr", "params": {"expr": "vix_prev_close > 20"}}]}}
    res = run_study(cfg, levels)
    assert [s["date"] for s in res["sessions"]] == ["2024-01-11"]
    cfg["condition"]["children"][0]["params"]["expr"] = "vix_prev_close < 20"
    assert "2024-01-16" in [s["date"] for s in run_study(cfg, levels)["sessions"]]


def test_explore_and_contrast_read_the_vix_of_the_instruments_previous_session(levels):  # noqa: F811
    from strata.research.contrast import day_context
    from strata.research.explore import describe_days
    ctx = day_context(levels, "SPY", ["2024-01-16", "2024-01-11"])
    assert ctx["2024-01-16"]["vix"] == 15.0 and ctx["2024-01-11"]["vix"] == 25.0  # was 30.0: the holiday row
    out = describe_days(levels, "SPY", ["2024-01-16"])
    assert out["selected"]["vix_prev"] == 15.0
    from strata.research import profile as PR
    with pytest.raises(TypeError):
        PR._vix(levels)  # the instrument's sessions are required: the VIX file's own previous row is another day


# ----------------------------------------------------------------------------- the reference refuses what it was not told
def test_the_reference_refuses_a_condition_without_an_operator_or_a_number():
    from strata.research.reference import Reference
    R = Reference.__new__(Reference)
    with pytest.raises(ValueError, match="no usable comparison"):
        R._cond_sql({"key": "gap", "value": 1.0}, "SPY", "open", {})  # was read as "gap > 1"
    with pytest.raises(ValueError, match="no usable comparison"):
        R._cond_sql({"key": "vix", "op": "~", "value": 20}, "SPY", "open", {})
    with pytest.raises(ValueError, match="no number"):
        R._cond_sql({"key": "prev_return", "op": "<=", "value": None}, "SPY", "open", {})  # was read as "<= 0"
    assert R._cond_sql({"key": "gap", "op": ">=", "value": 1.0}, "SPY", "open", {}) == "s.gap >= 1.0"
    assert R._cond_sql({"key": "prev_return", "op": "abs>=", "value": 2}, "SPY", "open", {}) == "abs(s.prev_ret) >= 2.0"
    assert R._cond_sql({"key": "weekday", "value": "Tue"}, "SPY", "open", {}) == "s.dow = 2"  # no operator needed


# ----------------------------------------------------------------------------- the V9 vocabulary states the rule the right way
def test_the_v9_vocabulary_says_strictly_above_and_the_sealed_set_is_unchanged():
    from strata.ai import evalset_v9 as E
    doc = E.__doc__
    assert "at or above the previous session's high" not in doc and "strictly" in doc
    assert "dollars lost if the stop is hit, or the whole premium without a stop" not in doc and "the most the position can lose" in doc
    assert E.sealed_hash() == "868db97d358ffaadcca113cc37d48e37adc318237a87c28a5d0bd2bec389d1e9"


# ----------------------------------------------------------------------------- an investigation of variants that measure different things
def _entry(rid, label, cfg, p, n=200):
    """A finished study of n sessions, k of them hits, spread over 2016-2023, with a baseline of every session."""
    from datetime import date, timedelta
    days = [(date(2016, 1, 4) + timedelta(days=7 * i)).isoformat() for i in range(400)]
    k = round(p * n)
    rows = [{"date": d, "outcome": "target" if i < k else "neither", "end_return_pct": 0.5 if i < k else -0.5} for i, d in enumerate(days[::2][:n])]
    rows.sort(key=lambda r: r["date"])
    base = {"dates": days, "outcomes": "".join("t" if i % 2 else "n" for i in range(len(days))), "end_returns": [0.0] * len(days)}
    res = {"kind": "study", "config": cfg, "stats": {"resolution_mix": {"1d": n}}, "period": [days[0], days[-1]], "sessions": rows, "baseline_sessions": base, "by_year": []}
    return {"label": label, "run": {"id": rid, "kind": "study"}, "result": res, "mode": None}


def test_an_investigation_words_each_variant_by_what_it_measures():
    from strata.ai.research import investigation_report
    base = {"entry_time": "open", "target": {"kind": "pct", "value": 0.0}, "stop": None, "measure": "close", "direction": "up", "horizon": {"kind": "session"}}
    plan = {"measure": "it closes above its open", "variants": []}
    a = _entry("a", "it closes above its open", {**base, "reference": "open"}, 0.53)
    b = _entry("b", "it closes above the previous session's close", {**base, "reference": "prev_close"}, 0.32)
    rep = investigation_report(plan, [a, b], 2)
    text = " ".join(rep["findings"])
    assert "it closes above the previous session's close: it closes above its open" not in text  # the replayed defect
    assert "it closes above the previous session's close: it happened on 32.0% of 200 sessions" in text and "measure different things" in text
    # variants that measure the same thing keep the plan's sentence
    c = _entry("c", "after a 2% fall", {**base, "reference": "open"}, 0.6)
    rep = investigation_report(plan, [a, c], 2)
    assert "after a 2% fall: it closes above its open on 60.0% of 200 sessions" in " ".join(rep["findings"])


# ----------------------------------------------------------------------------- answer sentences
def _story(legs, trades, sizing=None, exits=None, capital=None):
    cfg = {"strategies": [{"legs": legs, "sizing": sizing or {}, "exits": exits or {}}]}
    if capital:
        cfg["capital"] = {"initial_capital": capital}
    run = {"id": "r", "config": cfg}
    return ANS.sizing_story(run, {"config": cfg}, trades, None)["lines"]


SC = {"side": "sell", "kind": "option", "right": "C"}
SP = {"side": "sell", "kind": "option", "right": "P"}
LC = {"side": "buy", "kind": "option", "right": "C"}
LP = {"side": "buy", "kind": "option", "right": "P"}


def _cr(credit, risk, pnl, units=1, **engine):
    """A credit trade; `max_loss=` as the engine records it (None when the loss is unbounded), absent in older records."""
    return {"pnl": pnl, "entry_cash": credit, "units": units, "max_risk": risk, "commissions": 1.3, **engine}


def _db(debit, pnl, units=1, fee=1.3):
    return {"pnl": pnl, "entry_cash": -debit, "units": units, "commissions": fee}


def test_a_stated_maximum_loss_is_checked_against_each_trades_realised_loss():
    """sh-22: "$447.00 (the distance between the strikes ...)" next to a worst loss of $717.71, with nothing said."""
    text = " ".join(_story([SC, LC], [_cr(53, 447.0, -717.71), _cr(53, 447.0, 50), _cr(53, 447.0, 51)]))
    assert "On 1 trade the realised loss was larger than that trade's own maximum (worst: lost $717.71 against a maximum of $447.00)" in text
    # within the maximum (plus fees): the maximum is stated plainly, with its largest value
    text = " ".join(_story([SC, LC], [_cr(53, 447.0, -448.0), _cr(53, 900.0, 50)]))
    assert "median $900.00, largest $900.00" in text
    assert "larger than that trade's own maximum" not in text


def test_a_risk_budget_is_checked_against_the_realised_losses():
    """rh-22 / synthetic: "Sized at 1.5% of the account at risk per trade" next to a $5,295 maximum and larger losses."""
    trades = [_cr(726, 5295.0, -1486.8, 15, max_loss=5295.0), _cr(726, 5295.0, 700, 15, max_loss=5295.0), _cr(700, 5664.0, 650, 7, max_loss=5664.0)]
    text = " ".join(_story([SP, LP], trades, sizing={"method": "risk_pct", "pct": 1.5, "reinvest": False}, capital=50_000))
    assert "Sized at 1.5% of the account at risk per trade" in text
    assert "On 3 of 3 trades the position could lose more than the $750 budget (largest maximum loss $5,664.00)" in text
    assert "1 of the 1 losing trades lost more than the $750 risk budget per trade (worst $1,486.80)" in text
    # a reinvested percentage is of the account at each entry, which the trades do not carry: not checked, nothing invented
    text = " ".join(_story([SP, LP], trades, sizing={"method": "risk_pct", "pct": 1.5}, capital=50_000))
    assert "the $750 budget" not in text and "risk budget per trade" not in text


def test_a_ratio_spread_is_not_described_by_the_distance_between_the_strikes():
    text = " ".join(_story([{**SC, "quantity": 2}, LC], [_cr(120, 9000.0, -2500), _cr(120, 9000.0, 100)]))
    assert "distance between the strikes" not in text and "More options were sold than bought, so the position has no fixed maximum loss" in text
    # a short put's loss is capped at the strike: said so when the trades carry it
    text = " ".join(_story([SP], [_cr(55, 9000.0, -900, max_loss=40_000.0), _cr(55, 9000.0, 55, max_loss=40_000.0)]))
    assert "the strike less the credit, if the price fell to zero" in text and "no fixed maximum loss" not in text
    # an engine record of an unbounded position (max_loss None) never gets a maximum
    text = " ".join(_story([SC, LC], [_cr(55, 9000.0, -900, max_loss=None), _cr(55, 9000.0, 55, max_loss=None)]))
    assert "most such a trade could lose" not in text


def test_a_bought_options_loss_is_checked_against_its_own_premium():
    """A trade that paid $100 and lost $300 passed because another trade paid $665."""
    text = " ".join(_story([LC], [_db(100, -300), _db(665, 40)]))
    assert "For a bought option that premium is also the most the trade could lose" not in text
    assert "On 1 trade the loss was larger than the premium paid for that trade (worst: paid $100.00, lost $300.00)" in text
    text = " ".join(_story([LC], [_db(115, -117.6, fee=3.25), _db(71, 80)]))
    assert "For a bought option that premium is also the most the trade could lose." in text


def test_a_stop_beyond_the_premium_of_a_bought_option_is_not_said_to_limit_the_loss():
    """ah-10: "The 200% stop meant to limit a loss to about $110" on a bought put whose $55 premium was the most it could lose."""
    stop = {"stop_loss": {"enabled": True, "mode": "pct", "value": 200}}
    text = " ".join(_story([LP], [_db(55, -27.3), _db(55, -55.3), _db(156, 60)], exits=stop))
    assert "meant to limit a loss to about $110" not in text and "The 200% stop on the option could never be reached" in text
    text = " ".join(_story([LP], [_db(100, -60), _db(100, -40), _db(100, 60)], exits={"stop_loss": {"enabled": True, "mode": "pct", "value": 50}}))
    assert "The 50% stop meant to limit a loss to about $50.00 per trade (median)" in text


def _mv(pnl, s0, s1, pp, cash=-71.0):
    return {"pnl": pnl, "entry_cash": cash, "units": 5, "commissions": 1.3, "entry_spot": s0, "exit_spot": s1, "pnl_pct_premium": pp, "symbol": "IWM"}


MV = [(80, 200, 198.4, 114), (70, 200, 198.3, 100), (90, 200, 198.2, 120), (-60, 200, 200.7, -94), (-66, 200, 200.8, -95), (-50, 200, 200.6, -90)]


def test_a_percentage_is_said_to_be_of_what_it_is_of():
    """rh-10: "a percentage here is of the position's price" on a run whose only percentage exit was a move of IWM."""
    und = {"underlying": {"enabled": True, "move_for_pct": 0.8}}
    text = " ".join(_story([LP], [_mv(*x) for x in MV], exits=und))
    assert "of the position's price" not in text and "The exit on a 0.8% move in favour is of IWM's own price." in text
    # a credit trade's percentages are of the credit received
    ex = {"profit_target": {"enabled": True, "mode": "pct", "value": 50}, "stop_loss": {"enabled": True, "mode": "pct", "value": 200}}
    text = " ".join(_story([SP, LP], [_mv(*x, cash=71.0) for x in MV], exits=ex))
    assert "The 50% profit target and the 200% stop in this run are percentages of the credit received, not of IWM's price." in text


def test_the_reliability_headline_agrees_with_its_interval():
    """mh-21#6 / sh-22#6: "It may just have been luck ... not reliably different from zero" beside an interval excluding zero."""
    from strata.research import stats as ST
    random.seed(7)
    neg = [{"pnl": random.gauss(-15.78, 68.0), "entry_date": f"2025-{1 + i % 12:02d}-{1 + i % 27:02d}"} for i in range(688)]
    rob = ST.backtest_robustness({}, neg, trials=3)
    a = ANS.reliability(rob, 3, "r")
    assert rob["level"] == "none" and "not reliably different from zero" not in a["headline"] and "reliably below zero" in a["headline"]
    pos = [{"pnl": random.gauss(55.0, 500.0), "entry_date": f"2025-{1 + i % 12:02d}-{1 + i % 27:02d}"} for i in range(338)]
    rob = ST.backtest_robustness({}, pos, trials=3)
    a = ANS.reliability(rob, 3, "r")
    lo, hi = rob["full"]["ci95"]
    assert lo > 0 and rob["adjusted_p_value"] >= 0.05  # the case: an unadjusted interval above zero, not significant once 3 tries count
    assert "not reliably different from zero" not in a["headline"] and "does not allow for the 3 variations tried" in a["headline"]
    flat = [{"pnl": random.gauss(0.0, 50.0), "entry_date": f"2025-{1 + i % 12:02d}-{1 + i % 27:02d}"} for i in range(200)]
    rob = ST.backtest_robustness({}, flat, trials=1)
    if rob["full"]["ci95"][0] <= 0 <= rob["full"]["ci95"][1]:
        assert ANS.reliability(rob, 1, "r")["headline"].startswith("It may just have been luck")


# V11 post-evaluation: a study's reliability was worded as a backtest's ("+$0.51 and +$0.59 per trade" for a share of 51.1% to
# 59.0% of sessions), and its baseline test was always said to have resampled whole weeks. The figures below are what the
# frozen (evaluated) code computed on the same inputs: the wording changed, no number may.
FROZEN_STUDY = {  # (p, n) of _entry -> n, hits, probability, ci95, baseline_probability, lift, p_value, p_independent, adjusted (3 tried), level
    (0.5, 200): (200, 100, 0.5, (0.43135962209034523, 0.5686403779096547), 0.5, 0.0, 1.0, 1.0, 1.0, "none"),
    (0.52, 60): (60, 31, 0.5166666666666667, (0.39307594850843575, 0.6382515871422999), 0.5, 0.01666666666666672, 0.7794345284272746, 0.7794345284272746, 1.0, "none"),
    (0.6, 60): (60, 36, 0.6, (0.47365824394206846, 0.714306969962345), 0.5, 0.09999999999999998, 0.8403990024937655, 0.09289194088370523, 1.0, "none"),
    (0.625, 8): (8, 5, 0.625, (0.30573785458380187, 0.863158240538479), 0.5, 0.125, 0.4750505240539531, 0.4750505240539531, 1.0, "insufficient")}


def _study_rob(p, n, trials=3):
    from strata.research import stats as ST
    rob = ST.study_robustness(_entry("s", "x", {"target": {"kind": "pct", "value": 0.5}, "measure": "touch"}, p, n)["result"], trials)
    f = rob["full"]
    assert (f["n"], f["hits"], f["probability"], tuple(f["ci95"]), f["baseline_probability"], f["lift"], f["p_value"], f["p_independent"],
            rob["adjusted_p_value"], rob["level"]) == FROZEN_STUDY[(p, n)]
    return rob


def test_a_study_is_worded_in_percent_of_sessions_not_dollars_per_trade():
    from strata.research import stats as ST
    rob = _study_rob(0.5, 200)
    assert rob["kind"] == "study" and rob["level"] == "none" and rob["full"]["ci95"][0] > 0  # the case: level "none", interval excludes zero
    a = ANS.reliability(rob, 3, "s")
    text = " ".join([a["headline"]] + a["happened"] + a["limits"] + [f["text"] + " " + f["why"] for f in a["followups"]])
    assert "$" not in text and "per trade" not in text and "average result" not in text and "trade" not in text and "fills" not in text
    # (V11, after the evaluation: the range is the week-clustered interval, said as such; on this input, where every hit comes
    # before every miss, it is far wider than the Wilson interval of 43.1% to 56.9%)
    assert a["headline"] == ("The outcome happened on 100 of 200 qualifying sessions, 50.0% (95% range 12.5% to 87.5% of such sessions, with whole weeks resampled, "
                             "as sessions close in time are not independent), against a baseline rate of 50.0% of 400 sessions.")
    # the study's own verdict follows the headline once: the robustness message is the headline, then the verdict and the checks
    assert a["happened"][0] == rob["verdict"] == "Not distinguishable from the baseline: the difference is within what chance alone produces."
    assert a["happened"][1].startswith("Yes - Enough sessions: 200 qualifying sessions") and a["level"] == "none"
    message = a["headline"] + " " + " ".join([rob["verdict"]] + [c["detail"] for c in rob["checks"]])  # (as agent._robustness builds its text)
    assert message.count(rob["verdict"]) == 1
    assert a["followups"] == [{"text": "Show me the days it didn't happen", "why": "The days behind the other side of the count."}]
    assert set(a) == {"kind", "headline", "happened", "limits", "numbers", "level", "followups"}
    # a study with no target reaches nothing anywhere, so there is no test against the baseline: no "0 of 200 sessions" is offered as a finding
    e = _entry("s", "x", {"target": None, "measure": "touch"}, 0.0, 200)
    e["result"]["baseline_sessions"]["outcomes"] = "n" * 400
    rob = ST.study_robustness(e["result"], 1)
    assert rob["full"]["p_value"] is None and rob["level"] == "none"
    a = ANS.reliability(rob, 1, "s")
    assert a["headline"] == "There is no test against the baseline for this study, so nothing here tells a real difference from chance."
    assert not any("distinguishable" in h for h in a["happened"]) and a["followups"] == []  # (no verdict about a test that was not made)
    # the record's own verdict says the same, so the message built from it (agent._robustness) does not go on to call the
    # study "not distinguishable from the baseline", which would describe a test that was never run
    assert rob["verdict"] == a["headline"] and "distinguishable" not in rob["verdict"]
    assert not any("distinguishable" in c["detail"] for c in rob["checks"])
    # too few sessions and no test: the verdict that there are too few is kept
    e = _entry("s", "x", {"target": None, "measure": "touch"}, 0.0, 8)
    e["result"]["baseline_sessions"]["outcomes"] = "n" * 400
    rob = ST.study_robustness(e["result"], 1)
    assert (rob["full"]["n"], rob["full"]["hits"], rob["full"]["p_value"], rob["level"]) == (8, 0, None, "insufficient")  # (the frozen code's figures)
    a = ANS.reliability(rob, 1, "s")
    assert a["headline"] == "There is no test against the baseline for this study, so nothing here tells a real difference from chance."
    assert a["happened"][0] == "Too few observations to draw a conclusion." and a["happened"][1].startswith("No - Enough sessions: 8 qualifying sessions")


def test_a_backtest_keeps_its_wording_byte_for_byte():
    from strata.research import stats as ST
    random.seed(7)
    neg = [{"pnl": random.gauss(-15.78, 68.0), "entry_date": f"2025-{1 + i % 12:02d}-{1 + i % 27:02d}"} for i in range(688)]
    pos = [{"pnl": random.gauss(55.0, 500.0), "entry_date": f"2025-{1 + i % 12:02d}-{1 + i % 27:02d}"} for i in range(338)]
    a = ANS.reliability(ST.backtest_robustness({}, neg, trials=3), 3, "r")
    # (these trades share 108 entry dates, several a date, so since V13 the range is of the per-session sums: plan.stats.trade_mean_interval)
    assert a["headline"] == "Not luck, and not an edge: the average result is reliably below zero (likely between -$18.85 and -$8.87 per trade)."
    a = ANS.reliability(ST.backtest_robustness({}, pos, trials=3), 3, "r")
    assert a["headline"] == ("Taken alone the average result is above zero (likely between +$7.91 and +$115.26 per trade, an interval that does not allow for the 3 "
                             "variations tried), but after allowing for them it is not more than chance would produce, so it may just have been luck.")
    assert a["happened"][0].startswith("Yes - Enough trades:") or a["happened"][0].startswith("No - Enough trades:")
    assert a["limits"][-1] == "The p-value in the details is how often a result at least this good would appear if the strategy had no edge. It is not the probability that the strategy works."
    assert a["followups"] == [{"text": "Show me the losing trades", "why": "The trades behind the worst part of the result."},
                              {"text": "What happens with worse fills?", "why": "The same trades at worse prices."}]


def test_the_study_detail_names_the_test_whose_p_value_is_shown():
    # the independent test gives the larger p-value: it is shown and named, the weekly one beside it
    d = [c["detail"] for c in _study_rob(0.52, 60, 3)["checks"] if c["name"] == "Different from the baseline"][0]
    assert d == ("p = 0.7794 against all other sessions, treating sessions as independent (with whole weeks resampled it would be 0.3042); "
                 "1.0000 after allowing for the 3 configurations tested in this session (Bonferroni)")
    # the weekly test gives the larger p-value: the wording of the frozen code, unchanged
    d = [c["detail"] for c in _study_rob(0.6, 60, 3)["checks"] if c["name"] == "Different from the baseline"][0]
    assert d == ("p = 0.8404 against all other sessions, with whole weeks resampled (treating sessions as independent would give 0.0929); "
                 "1.0000 after allowing for the 3 configurations tested in this session (Bonferroni)")
    # fewer than 10 qualifying sessions: the weekly test does not run, so the figure is the independent one and nothing else is named
    rob = _study_rob(0.625, 8, 3)
    assert rob["full"]["p_weeks"] is None
    d = [c["detail"] for c in rob["checks"] if c["name"] == "Different from the baseline"][0]
    assert d == "p = 0.4751 against all other sessions, treating sessions as independent; 1.0000 after allowing for the 3 configurations tested in this session (Bonferroni)"



# ----------------------------------------------------------------------------- V11, after the evaluation: the older path's study wording
def _study(nq, kq, nb, kb, seed=1, amb=0, signal=False):
    """A study of nq qualifying sessions (kq hits, amb of them made ambiguous) among nb daily sessions with kb hits."""
    from datetime import date, timedelta
    rng = random.Random(seed)
    dates = [(date(1995, 1, 1) + timedelta(days=i)).isoformat() for i in range(nb)]
    bo = ["t"] * kb + ["n"] * (nb - kb)
    rng.shuffle(bo)
    qidx = sorted(rng.sample(range(nb), nq))
    qo = ["t"] * kq + ["n"] * (nq - kq)
    rng.shuffle(qo)
    for i, o in zip(qidx, qo):
        bo[i] = o
    ses = [{"date": dates[i], "outcome": "target" if o == "t" else "neither", "end_return_pct": rng.gauss(0, 1)} for i, o in zip(qidx, qo)]
    for j in range(amb):
        ses[j]["outcome"] = "ambiguous"
        bo[qidx[j]] = "a"
    return {"sessions": ses, "baseline_sessions": {"dates": dates, "outcomes": "".join(bo), "end_returns": [rng.gauss(0, 1) for _ in dates]},
            "stats": {"baseline_probability": kb / nb, "ambiguous": amb, "qualifying_sessions": nq}, "by_year": [],
            "config": {"entry_time": "signal" if signal else "open", "target": {"kind": "pct", "value": 1.0}, "measure": "touch"}}


def test_a_study_with_no_test_is_not_told_about_its_p_value_or_an_adjusted_test():
    from strata.research import stats as ST
    for res in ({**_study(60, 20, 500, 200), "baseline_sessions": None}, _study(100, 40, 100, 40)):  # no baseline; every session qualifies
        rob = ST.study_robustness(res, 4)
        assert rob["full"]["p_value"] is None
        a = ANS.reliability(rob, 4, "s")
        assert a["headline"].startswith("There is no test against the baseline")
        assert a["limits"] == [] and "p-value" not in _all(a) and "significance test" not in " ".join(a["limits"])
    # a study with a test keeps both
    rob = ST.study_robustness(_study(200, 110, 1500, 700), 4)
    assert rob["full"]["p_value"] is not None
    lim = ANS.reliability(rob, 4, "s")["limits"]
    assert len(lim) == 2 and "significance test is adjusted" in lim[0] and lim[1].startswith("The p-value in the details")


def test_a_study_range_is_the_week_clustered_interval_and_says_so():
    from strata.research import robust as R
    from strata.research import stats as ST
    rob = ST.study_robustness(_study(676, 233, 5500, 850, seed=3), 1)
    f = rob["full"]
    known = [r for r in _study(676, 233, 5500, 850, seed=3)["sessions"]]
    cp = R.cluster_prop_ci([1.0 if r["outcome"] == "target" else 0.0 for r in known], [r["date"] for r in known], "week")
    assert f["ci95_weeks"] == cp["ci"] and f["ci95_weeks_method"] == "week-cluster bootstrap"  # (robust.cluster_prop_ci, seed 7)
    assert f["ci95"] == R.wilson(233, 676)  # the Wilson interval itself is kept as it was
    h = ANS.reliability(rob, 1, "s")["headline"]
    lo, hi = (f"{x * 100:.1f}%" for x in cp["ci"])
    assert f"(95% range {lo} to {hi} of such sessions, with whole weeks resampled, as sessions close in time are not independent)" in h
    assert "likely between" not in h
    # too few weeks for the clustered interval: the Wilson interval, said to treat sessions as independent
    rob["full"] = {**f, "ci95_weeks": f["ci95"], "ci95_weeks_method": "wilson"}
    h = ANS.reliability(rob, 1, "s")["headline"]
    assert "(95% range 31.0% to 38.1% of such sessions, treating sessions as independent, which makes it narrower than the truth when sessions of one week move together)" in h


def test_a_study_with_ambiguous_sessions_does_not_give_two_counts_of_qualifying_sessions():
    from strata.research import stats as ST
    rob = ST.study_robustness(_study(60, 20, 1500, 500, amb=10), 1)
    assert (rob["full"]["n"], rob["full"]["hits"], rob["full"]["sessions"]) == (50, 15, 60)
    a = ANS.reliability(rob, 1, "s")
    assert a["headline"].startswith("The outcome happened on 15 of 50 qualifying sessions whose outcome is known (10 more were ambiguous: target and stop inside one bar), 30.0%")
    # V11, after the evaluation: the weeks are said to be counted over the sessions whose outcome is known (the line read as 60
    # sessions in so many weeks)
    wk = rob["full"]["weeks"]
    assert f"Yes - Enough sessions: 50 of the 60 qualifying sessions have a known outcome (10 ambiguous); those 50 fall in {wk} separate weeks." in a["happened"]
    assert any("10 of 60 observations are ambiguous" in h for h in a["happened"])
    assert "of 50 qualifying sessions," not in _all(a)


def test_one_ambiguous_session_is_said_in_the_singular():
    from strata.research import stats as ST
    rob = ST.study_robustness(_study(60, 20, 1500, 500, amb=1), 1)
    a = ANS.reliability(rob, 1, "s")
    assert "qualifying sessions whose outcome is known (1 more was ambiguous: target and stop inside one bar), " in a["headline"]
    assert "more were ambiguous" not in a["headline"]
    assert any(h.startswith("Yes - Enough sessions: 59 of the 60 qualifying sessions have a known outcome (1 ambiguous); those 59 fall in ") for h in a["happened"])


def test_the_robustness_message_says_a_study_verdict_that_is_the_headline_once(monkeypatch):
    """agent._robustness writes the headline and then the verdict; for a study with no test they are the same sentence."""
    import strata
    from strata.ai import agent as AG
    assert strata.__file__.endswith("strata/__init__.py")
    res = {**_study(80, 30, 500, 200), "baseline_sessions": None}

    class Stub:
        def _latest_result(self, sid):
            return None

        def _need_result(self, sid, version):
            return {"run": {"kind": "study", "summary": {}}, "run_id": "r1", "label": "x"}, res, None

        def _trials(self, sid, add=0):
            return 1

    monkeypatch.setattr(AG.db, "add_message", lambda sid, role, kind, content: content)
    out = AG.Agent._robustness(Stub(), "s", {"id": "v"})[0]
    v = "There is no test against the baseline for this study, so nothing here tells a real difference from chance."
    assert out["answer"]["headline"] == v and out["text"].startswith(v + " ")
    assert out["text"].count(v) == 1


def test_a_signal_timed_study_names_the_sessions_its_p_value_is_measured_against():
    from strata.research import stats as ST
    res = _study(40, 30, 440, 190, signal=True)
    rob = ST.study_robustness(res, 1)
    # V13: the baseline of a signal-timed study is observed from every session's open, the qualifying sessions from the moment
    # the rule fires, so a test of one against the other rejects by construction: no test is made, and the check says why
    # (it pinned a p-value against every session before; see tests/test_v13_fix_b_research_years.py)
    assert rob["full"]["p_independent"] is None and rob["full"]["p_value"] is None
    d = [c["detail"] for c in rob["checks"] if c["name"] == "Different from the baseline"][0]
    assert d.startswith("no test: ") and "from every session's open" in d
    # a study timed from the open is measured against the other sessions, as it says
    rob = ST.study_robustness(_study(40, 30, 440, 190), 1)
    d = [c["detail"] for c in rob["checks"] if c["name"] == "Different from the baseline"][0]
    assert d.startswith(f"p = {rob['full']['p_value']:.4f} against all other sessions, ")


def test_a_share_that_is_neither_none_nor_all_is_not_shown_as_0_or_100_percent():
    from strata.research import stats as ST
    rob = ST.study_robustness(_study(2600, 1, 8000, 3000), 1)
    h = ANS.reliability(rob, 1, "s")["headline"]
    assert h.startswith("The outcome happened on 1 of 2,600 qualifying sessions, under 0.1% (") and ", 0.0%" not in h
    rob = ST.study_robustness(_study(2600, 2599, 8000, 5000), 1)
    h = ANS.reliability(rob, 1, "s")["headline"]
    assert h.startswith("The outcome happened on 2,599 of 2,600 qualifying sessions, over 99.9% (") and "100.0%, " not in h
    # the bounds of a range: Wilson's are never exactly 0 or 1 here, so they are said as under 0.1% and over 99.9%
    rob["full"] = {**rob["full"], "ci95_weeks_method": "wilson"}
    assert "(95% range 99.8% to over 99.9% of such sessions, treating sessions" in ANS.reliability(rob, 1, "s")["headline"]
    rob = ST.study_robustness(_study(2600, 1, 8000, 3000), 1)
    rob["full"] = {**rob["full"], "ci95_weeks_method": "wilson"}
    assert "(95% range under 0.1% to 0.2% of such sessions, treating sessions" in ANS.reliability(rob, 1, "s")["headline"]
    # none and all are said as they are
    assert ANS._share(0.0) == "0.0%" and ANS._share(1.0) == "100.0%" and ANS._share(0.0004) == "under 0.1%" and ANS._share(0.9996) == "over 99.9%"


def test_about_the_same_never_stands_beside_would_be_unusual():
    """ch-21#2: the comparison used the interval and the significance line the test against the other days."""
    fr = {"kind": "frequency", "symbol": "SPY", "conditions": [{"key": "up_streak", "op": ">=", "value": 5.0, "text": "5 up days"}],
          "outcome": {"key": "close_vs", "ref": "prev_close", "direction": "up"}, "next_session": True}
    st = {"qualifying_sessions": 308, "target_first": 148, "probability": 0.481, "probability_ci95": [0.425, 0.536], "baseline_probability": 0.535, "baseline_sessions": 8515}
    a = ANS.frequency({"symbol": "SPY", "stats": {**st, "p_value_vs_rest": 0.04}}, fr, "r")
    t = _all(a)
    assert "would be unusual" in t and "about the same as on any day" not in t and "less often than on a typical day" in t
    a = ANS.frequency({"symbol": "SPY", "stats": {**st, "p_value_vs_rest": 0.30}}, fr, "r")
    t = _all(a)
    assert "about the same as on any day" in t and "would be unusual" not in t and "little difference" in t
    # significant but small: never "about the same", never "unusual"
    a = ANS.frequency({"symbol": "SPY", "stats": {**st, "probability": 0.52, "p_value_vs_rest": 0.01}}, fr, "r")
    t = _all(a)
    assert "about the same" not in t and "would be unusual" not in t and "only 1.5 percentage points" in t


def test_a_timing_of_one_extreme_says_only_what_was_counted():
    """ah-08: "where the day's extremes cluster ... not the day's high or low" from a count of the low alone."""
    bk = [{"start": "09:30", "end": "10:00", "share": 33.8, "sessions": 926}, {"start": "10:00", "end": "10:30", "share": 9.0, "sessions": 247},
          {"start": "15:30", "end": "16:00", "share": 13.2, "sessions": 362}]
    a = ANS.timing({"symbol": "IWM", "buckets": bk, "sessions": 2741, "first": "2016-01-04", "last": "2026-11-25", "measure": "low_time", "bucket_minutes": 30, "even_share": 7.7},
                   {"kind": "timing", "symbol": "IWM", "measure": "low_time"})
    assert "extremes" not in a["matters"] and "high or low" not in a["matters"]
    assert a["matters"] == ("IWM's low of the day fell in the first or the last 30 minutes of the session on 47.0% of sessions, against about 15.4% if it could fall anywhere. "
                            "This counts the low only, not the high.")


def _callput():
    return {"id": 1, "symbol": "IWM", "entry_date": "2026-03-04", "entry_time": "2026-03-04T10:00:00", "units": 1, "entry_spot": 261.0, "exit_spot": 261.9, "pnl": -511.8,
            "gross_pnl": -509.2, "commissions": 2.6, "exit_reason": "time_exit",
            "legs": [{"kind": "option", "side": "buy", "right": "C", "strike": 262.0, "expiration": "2026-03-06", "entry_price": 1.23, "exit_price": 0.71, "ratio": 1, "multiplier": 100},
                     {"kind": "option", "side": "buy", "right": "P", "strike": 260.0, "expiration": "2026-03-06", "entry_price": 5.10, "exit_price": 0.52, "ratio": 1, "multiplier": 100}]}


def test_a_loss_on_a_call_and_put_is_explained_for_the_whole_position():
    """sh-23: the call alone was narrated, and "IWM moved the right way" was said of a position that gains either way."""
    w = ANS.why_lost(_callput(), "r")
    t = _all(w)
    assert "right way" not in t and "the 262 call was worth" not in " ".join(w["cause"])
    assert "The position has 2 option legs (bought 262 call, bought 260 put). Taken together they were worth $6.33 per share at entry and $1.23 at the exit" in t
    assert "their time value by -$5.10" in t and "Most of the loss was time value running out" in t
    assert not any(l.startswith("The option's price went") for l in w["lines"])
    assert "Together the 2 option legs were worth $6.33 per share at entry and $1.23 at the exit (-80.6% on the premium paid)." in w["lines"]
    # one leg keeps its own narration
    one = _callput()
    one["legs"] = one["legs"][:1]
    w = ANS.why_lost(one, "r")
    assert "The option's price went from $1.23 to $0.71" in " ".join(w["lines"]) and "the 262 call was worth" in " ".join(w["cause"])


def test_a_sold_leg_is_told_as_sold():
    t = _callput()
    t["legs"][1] = {**t["legs"][1], "side": "sell", "ratio": -1}
    lines = ANS.trade_story(t, "r")["lines"]
    assert any("you sold 1 IWM 260 put" in l and "brought in $510.00" in l for l in lines)


def test_numbers_are_unchanged_where_nothing_was_wrong():
    """A plain credit spread inside its maximum, a long call inside its premium: the established sentences stay."""
    text = " ".join(_story([SC, LC], [_cr(53, 447.0, -300), _cr(53, 447.0, 50)]))
    assert "The most such a trade could lose is far larger than the credit: median $447.00, largest $447.00 (the distance between the strikes less the credit)." in text
    assert "not a cap" not in text and "budget" not in text
