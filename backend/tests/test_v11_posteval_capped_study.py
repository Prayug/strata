"""V11, after the evaluation: the answer of a study on the older path (strata.research.study runs it, strata.research.stats judges
it, strata.ai.answer words it) when the study has more qualifying sessions than its stored "sessions" list keeps (4,000 by
default), and the week-resampled range of a share (second repair review, older_wording R1 and R3).

R1: study_block counted n, hits, the ambiguous sessions, the weeks and the tests from the capped list, so a study of 8,409
qualifying sessions said "1,605 of 3,620 qualifying sessions ... (380 more were ambiguous)" beside "2073 of 8409 observations
are ambiguous". The study now keeps every qualifying session compactly when the list is capped; a result stored before that
says which figures are of the sessions listed only.
R3: the range showed 0.0% with a hit observed ("1 of 50 ..., 2.0% (95% range 0.0% to 10.5% ...)").
"""
from __future__ import annotations

import random
from datetime import date, timedelta

import strata
from strata.ai import answer as ANS
from strata.research import robust as R
from strata.research import stats as ST
from tests.test_v11_audit_levels import levels  # noqa: F401  (fixture: SPY sessions and a VIX file)

assert strata.__file__.endswith("strata/__init__.py")


def _study(nq, kq, nb, kb, seed=1, amb=0):
    """A study of nq qualifying sessions (kq hits, amb of them made ambiguous) among nb daily sessions with kb hits."""
    rng = random.Random(seed)
    dates = [(date(1995, 1, 1) + timedelta(days=i)).isoformat() for i in range(nb)]
    bo = ["t"] * kb + ["n"] * (nb - kb)
    rng.shuffle(bo)
    qidx = sorted(rng.sample(range(nb), nq))
    qo = ["t"] * kq + ["n"] * (nq - kq)
    rng.shuffle(qo)
    for i, o in zip(qidx, qo):
        bo[i] = o
    ses = [{"date": dates[i], "outcome": "target" if o == "t" else "neither", "end_return_pct": round(rng.gauss(0, 1), 4)} for i, o in zip(qidx, qo)]
    for j in rng.sample(range(nq), amb):
        ses[j]["outcome"] = "ambiguous"
        bo[qidx[j]] = "a"
    k = sum(1 for s in ses if s["outcome"] == "target")
    st = {"qualifying_sessions": nq, "ambiguous": amb, "target_first": k, "probability": k / (nq - amb), "probability_ci95": R.wilson(k, nq - amb),
          "baseline_probability": bo.count("t") / (nb - bo.count("a"))}
    return {"sessions": ses, "sessions_truncated": False, "baseline_sessions": {"dates": dates, "outcomes": "".join(bo), "end_returns": [rng.gauss(0, 1) for _ in dates]},
            "stats": st, "by_year": [], "config": {"entry_time": "open", "target": {"kind": "pct", "value": 1.0}, "measure": "touch"}}


def _capped(res, keep, compact=True):
    """The result as run_study stores it with max_sessions_out=keep: the most recent `keep` sessions listed, and (since this
    correction) every qualifying session kept compactly."""
    out = {**res, "sessions": res["sessions"][-keep:], "sessions_truncated": True}
    if compact:
        rows = res["sessions"]
        out["all_qualifying_sessions"] = {"dates": [r["date"] for r in rows], "outcomes": "".join(r["outcome"][0] for r in rows), "end_returns": [r["end_return_pct"] for r in rows]}
    return out


def _detail(rob, name):
    return next(c["detail"] for c in rob["checks"] if c["name"] == name)


# ----------------------------------------------------------------------------- R1: every figure is of the whole study
def test_a_capped_study_is_judged_and_worded_on_every_qualifying_session():
    whole = _study(600, 200, 4000, 1300, amb=90)
    capped = _capped(whole, 250)
    a, b = ST.study_robustness(whole, 2), ST.study_robustness(capped, 2)
    assert b["full"] == a["full"] and b["checks"] == a["checks"] and (b["verdict"], b["level"]) == (a["verdict"], a["level"])
    assert (b["full"]["n"], b["full"]["sessions"]) == (510, 600)
    assert ANS.reliability(b, 2, "s") == ANS.reliability(a, 2, "s")
    h = ANS.reliability(b, 2, "s")["headline"]
    assert h.startswith(f"The outcome happened on {whole['stats']['target_first']} of 510 qualifying sessions whose outcome is known (90 more were ambiguous")
    # every block of the study (in-sample, out-of-sample, any period) is counted on every qualifying session too
    assert ST.study_block(capped, None, "1999-12-31") == ST.study_block(whole, None, "1999-12-31")
    # the capped list itself is what it was
    assert capped["sessions"] == whole["sessions"][-250:]


def test_a_capped_study_stored_before_the_correction_says_which_figures_are_of_the_sessions_listed():
    whole = _study(600, 200, 4000, 1300, amb=90)
    old = _capped(whole, 250, compact=False)
    first = old["sessions"][0]["date"]
    rob = ST.study_robustness(old, 1)
    f, st = rob["full"], whole["stats"]
    # the counts, the share and the Wilson interval are the whole study's (res["stats"])
    assert (f["n"], f["hits"], f["sessions"]) == (510, st["target_first"], 600) and f["ci95"] == st["probability_ci95"]
    assert f.get("ci95_weeks") is None  # (an interval resampling the weeks of the sessions listed would be of other sessions)
    a = ANS.reliability(rob, 1, "s")
    h = a["headline"]
    assert h.startswith(f"The outcome happened on {st['target_first']} of 510 qualifying sessions whose outcome is known (90 more were ambiguous")
    assert "treating sessions as independent" in h
    assert h.endswith(f"below are of the most recent 250 qualifying sessions only (from {ANS._date(first)}), as this stored result lists only those; running the study again gives them for all.")
    size = _detail(rob, "Sample size")
    assert size.startswith(f"510 of the 600 qualifying sessions have a known outcome (90 ambiguous); the weeks and the other figures below are of the most recent 250 qualifying sessions only (from {first}), "
                           "as this stored result lists only those, and running the study again gives them for all: ")
    assert f" for the most recent 250 qualifying sessions only (from {first}), against all other sessions of the same period" in _detail(rob, "Different from the baseline")
    # the remaining figures are those of the sessions listed against the other sessions of their period
    blk = ST.study_block(old, first, None)
    assert f["p_value"] == blk["p_value"] and f["weeks"] == blk["weeks"] and f["recent"]["n"] == blk["n"]


def test_the_study_keeps_every_qualifying_session_only_when_its_list_is_capped(levels):  # noqa: F811
    from strata.research.study import run_study
    cfg = {"symbol": "SPY", "start": "2024-01-02", "end": "2024-01-17", "entry_time": "open", "target": {"kind": "pct", "value": 0.0}, "measure": "close",
           "direction": "up", "horizon": {"kind": "session"},
           "condition": {"kind": "group", "op": "and", "children": [{"kind": "cond", "type": "expr", "params": {"expr": "vix_prev_close < 20"}}]}}
    full = run_study(cfg, levels)
    n = full["stats"]["qualifying_sessions"]
    assert n > 3 and "all_qualifying_sessions" not in full and full["sessions_truncated"] is False
    cap = run_study(cfg, levels, max_sessions_out=3)
    assert cap["sessions"] == full["sessions"][-3:] and cap["sessions_truncated"] is True
    assert {k: v for k, v in cap.items() if k not in ("sessions", "sessions_truncated", "all_qualifying_sessions")} == {k: v for k, v in full.items() if k not in ("sessions", "sessions_truncated")}
    c = cap["all_qualifying_sessions"]
    assert c["dates"] == [r["date"] for r in full["sessions"]] and c["end_returns"] == [r["end_return_pct"] for r in full["sessions"]]
    assert c["outcomes"] == "".join({"target": "t", "stop": "s", "neither": "n", "ambiguous": "a"}[r["outcome"]] for r in full["sessions"])
    assert ST.qualifying_sessions(cap) == [{k: r[k] for k in ("date", "outcome", "end_return_pct", "vix_prev")} for r in full["sessions"]]
    assert ST.study_robustness(cap, 1) == ST.study_robustness(full, 1)


def test_the_reasoning_answers_and_the_challenge_count_every_qualifying_session():
    from strata.research import reasoning as RS
    whole = _study(600, 200, 4000, 1300, amb=90)
    whole["stats"]["avg_end_return_pct"] = 0.1
    capped = _capped(whole, 250)
    assert RS.cost_survival(whole, None)["facts"][1]["value"] != "n/a"
    for fn in (RS.concentration, lambda r, t: RS.cost_survival(r, t)):
        assert fn(capped, None) == fn(whole, None)
    q, rest, qe = RS._study_sets(capped)
    assert len(qe) == 600 and len(q) == 510 and not set(rest) & set(qe)
    assert "The 510 qualifying sessions fall in " in RS.concentration(capped, None)["answer"]
    # a result stored before every qualifying session was kept: compared within the period its list covers, and said so
    old = _capped(whole, 250, compact=False)
    first = old["sessions"][0]["date"]
    q, rest, qe = RS._study_sets(old)
    assert min(rest) >= first and len(qe) == 250
    lim = RS.concentration(old, None)["limits"]
    assert lim == [f"This stored study lists only the most recent 250 of its 600 qualifying sessions (from {first}), so the figures here are of those sessions and of the other sessions of the same period. "
                   "Running the study again gives them for all."]
    assert RS.cost_survival(old, None)["facts"][1]["value"] == "n/a"  # (older qualifying sessions cannot be told from the others)


def test_the_look_ahead_probe_never_samples_a_qualifying_session_as_one_that_did_not_qualify(monkeypatch):
    """With the list capped, an older qualifying session was sampled as 'did not qualify'; re-run, it qualified, and the probe
    reported that the rule reads prices from after the decision."""
    from strata.research import challenge as CH
    from strata.research import study as SY
    whole = _study(600, 200, 1200, 400)
    for res in (_capped(whole, 50), _capped(whole, 50, compact=False)):
        asked = []
        monkeypatch.setattr(SY, "run_study", lambda cfg, store, max_sessions_out=5: asked.append(cfg["start"]) or {"sessions": []})
        CH.lookahead_probe_study({"entry_time": "open"}, res, None, k=40)
        listed = {r["date"] for r in res["sessions"]}
        others = [d for d in asked if d not in listed]
        assert len(others) == 40 and not set(others) & {r["date"] for r in whole["sessions"]}


# ----------------------------------------------------------------------------- R3: no bound at 0 with a hit, or at 1 with a miss
def test_the_week_resampled_range_never_reaches_0_with_a_hit_or_1_with_a_miss():
    for k, n in ((1, 50), (2, 50), (49, 50), (1, 2600), (2599, 2600)):
        rng = random.Random(k)
        hits = [1.0] * k + [0.0] * (n - k)
        rng.shuffle(hits)
        days = [(date(2001, 1, 1) + timedelta(days=i)).isoformat() for i in range(n)]
        cp = R.cluster_prop_ci(hits, days, "week")
        assert cp["method"] == "week-cluster bootstrap"
        assert cp["ci"][0] > 0 and cp["ci"][1] < 1
        assert cp["ci"][0] <= cp["wilson"][0] and cp["ci"][1] >= cp["wilson"][1]  # (still no narrower than Wilson's)
    # the reproduction cases of the review
    rob = ST.study_robustness(_study(50, 1, 1500, 600), 1)
    assert rob["full"]["ci95_weeks"][0] == rob["full"]["ci95"][0] > 0
    assert "2.0% (95% range 0.4% to 10.5% of such sessions, with whole weeks resampled" in ANS.reliability(rob, 1, "s")["headline"]
    h = ANS.reliability(ST.study_robustness(_study(2600, 1, 8000, 3000), 1), 1, "s")["headline"]
    assert "under 0.1% (95% range under 0.1% to 0.2% of such sessions, with whole weeks resampled" in h
    h = ANS.reliability(ST.study_robustness(_study(2600, 2599, 8000, 5000), 1), 1, "s")["headline"]
    assert "over 99.9% (95% range 99.8% to over 99.9% of such sessions, with whole weeks resampled" in h
    # none and all keep their bound at 0 and 1; a share in between keeps the union, which is no narrower than Wilson's
    h = ANS.reliability(ST.study_robustness(_study(50, 0, 1500, 600), 1), 1, "s")["headline"]
    assert "0.0% (95% range 0.0% to " in h
    f = ST.study_robustness(_study(59, 20, 1500, 500), 1)["full"]
    assert f["ci95_weeks"][0] < f["ci95"][0] and f["ci95_weeks"][1] >= f["ci95"][1]


def test_the_challenge_of_a_capped_study_counts_every_qualifying_session_or_says_it_does_not(monkeypatch):
    from strata.research import challenge as CH
    from strata.research import study as SY
    monkeypatch.setattr(SY, "run_study", lambda cfg, store, max_sessions_out=5: {"sessions": [], "stats": {"qualifying_sessions": 0, "probability": None, "lift": None}})
    whole = _study(600, 200, 4000, 1300, amb=90)
    whole["config"].update(symbol="SPY", condition={"kind": "group", "op": "and", "children": []})
    # a higher touch rate and qualifying sessions that end lower than the others: the benchmark finding compares end returns
    whole["stats"].update(symbol="SPY", excluded_sessions=0, evaluated_sessions=4000, resolution_mix={}, probability_bounds=[0.3, 0.4], lift=0.05, avg_end_return_pct=-5.0)
    whole["symbol"] = "SPY"

    def found(res):
        return {f["topic"]: f for f in CH.challenge_study({"id": "x"}, res, None)["findings"]}

    a, b = found(whole), found(_capped(whole, 250))
    for t in ("sample", "clustering", "benchmark"):
        assert a[t] == b[t]
    assert a["benchmark"]["severity"] == "high"
    old = _capped(whole, 250, compact=False)
    first = old["sessions"][0]["date"]
    c = found(old)
    say = (f"This stored study lists only the most recent 250 of its 600 qualifying sessions (from {first}): the weeks, the intervals and the tests in this review are counted on those "
           "and on the other sessions of the same period. Running the study again gives them for all.")
    assert c["sample"]["evidence"].endswith(" " + say) and "  " not in c["sample"]["evidence"] and c["clustering"]["evidence"].endswith(". " + say)
    assert c["benchmark"]["severity"] == "low"  # (older qualifying sessions cannot be told from the other sessions)


def test_the_volatility_of_qualifying_sessions_before_and_after_a_split_is_said_to_be_of_those_listed():
    from strata.research import reasoning as RS
    whole = _study(600, 200, 4000, 1300)
    for i, r in enumerate(whole["sessions"]):
        r["vix_prev"] = 10.0 + i % 20
    cut = whole["sessions"][450]["date"]  # (inside the period the capped list covers)
    a = RS.subperiod(whole, None, cut)["answer"]
    assert " Qualifying sessions had an average volatility-index level of " in a
    capped = _capped(whole, 250)
    a = RS.subperiod(capped, None, cut)["answer"]
    assert " The 250 most recent qualifying sessions (the ones this result lists) had an average volatility-index level of " in a
    assert RS.subperiod(capped, None, cut)["tables"] == RS.subperiod(whole, None, cut)["tables"]
