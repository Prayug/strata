"""V11, after the evaluation: the readers of a study whose "sessions" list is capped (the older path, strata.research.study,
keeps only the most recent 4,000 qualifying sessions there; since the previous correction it also keeps every qualifying
session compactly in all_qualifying_sessions, read through stats.qualifying_sessions).

Third repair review, older_study: OS1 (the verdict of a capped result stored before the compact list said "over the whole
period"), OS2 (the challenge gave counts of the listed sessions as counts of all of them), OS3 (the volatility bands of a
capped study differed from the uncapped run: the compact list now keeps the volatility index too), the corrections of the
previous round that no test held, the readers that still took the capped list for every qualifying session (the calendar,
the observations, the comparison, the day explanation, the agent's weekday and timing answers, the notebook's tools, the
agreement report), and the calendar's exit basis of a trade stored by older code.
"""
from __future__ import annotations

import json
from datetime import date, timedelta

import numpy as np
import pytest

import strata
from strata.ai import answer as ANS
from strata.research import reasoning as RS
from strata.research import stats as ST
from tests.test_v11_audit_levels import levels  # noqa: F401  (fixture: SPY sessions and a VIX file)
from tests.test_v11_posteval_capped_study import _capped, _study

assert strata.__file__.endswith("strata/__init__.py")


def _detail(rob, name):
    return next(c["detail"] for c in rob["checks"] if c["name"] == name)


def _with_vix(res):
    """The study with a volatility-index level on every qualifying session, as run_study keeps it."""
    for i, r in enumerate(res["sessions"]):
        r["vix_prev"] = 11.0 + (i * 7) % 25
    return res


def _capped_vix(res, keep):
    """As _capped, with the volatility index in the compact list, as run_study stores it since this correction."""
    out = _capped(res, keep)
    out["all_qualifying_sessions"]["vix_prev"] = [r["vix_prev"] for r in res["sessions"]]
    return out


def _cap_limit(res):
    cap = ST.capped_only(res)
    return (f"This stored study lists only the most recent {cap['n']:,} of its {cap['of']:,} qualifying sessions (from {cap['from']}), so the figures here are of those sessions and of "
            "the other sessions of the same period. Running the study again gives them for all.")


class _Features:
    """A feature store whose volatility index is known on every session but `missing`."""

    def __init__(self, res, missing=()):
        b = res["baseline_sessions"]["dates"]
        known = {r["date"]: r.get("vix_prev") for r in res["sessions"]}
        self.dates = [d for d in b if d not in set(missing)]
        self._v = np.array([known[d] if known.get(d) is not None else 12.0 + (i * 5) % 22 for i, d in enumerate(self.dates)], float)

    def col(self, name, kind):
        return self._v


def _features(monkeypatch, feats):
    from strata.research import features as FE
    monkeypatch.setattr(FE, "get_features", lambda store, sym: feats)


def _strong(amb=10, pos=True, years=True):
    """A study whose qualifying sessions reach the target far more often than the other sessions, and end higher."""
    whole = _study(600, 400, 4000, 1300, amb=amb)
    if pos:
        for r in whole["sessions"]:
            r["end_return_pct"] = abs(r["end_return_pct"]) + 0.5
    whole["by_year"] = [{"year": 1995 + i, "n": 50, "probability": 0.6} for i in range(10)] if years else []
    return whole


# ----------------------------------------------------------------------------- OS1: the verdict of a result stored before the compact list
def test_the_verdict_of_a_capped_result_stored_before_the_compact_list_names_the_sessions_it_tested():
    for pos, level in ((True, "supported"), (False, "mixed")):
        old = _capped(_strong(pos=pos), 250, compact=False)
        first = old["sessions"][0]["date"]
        rob = ST.study_robustness(old, 1)
        assert rob["level"] == level
        only = f"the most recent 250 qualifying sessions only (from {first})"
        if level == "supported":
            assert rob["verdict"] == (f"Statistically different from the baseline on {only}, also in the later part of them, and consistent across years. "
                                      "This is evidence about the underlying's behaviour, not a profitability claim.")
        else:
            assert rob["verdict"] == f"Statistically different from the baseline on {only}, but not consistently - see the checks that did not pass."
        assert "whole period" not in rob["verdict"] and "in later data" not in rob["verdict"]
        assert ANS.reliability(rob, 1, "s")["happened"][0] == rob["verdict"]
    # without a check of years the verdict does not claim one
    rob = ST.study_robustness(_capped(_strong(years=False), 250, compact=False), 1)
    assert rob["level"] == "supported" and "years" not in rob["verdict"]
    # a capped study with its compact list, and one whose list is complete, keep the verdicts they had
    for res in (_strong(), _capped(_strong(), 250)):
        assert ST.study_robustness(res, 1)["verdict"] == ("Statistically different from the baseline, consistent across years and in later data. "
                                                          "This is evidence about the underlying's behaviour, not a profitability claim.")
    assert ST.study_robustness(_strong(pos=False), 1)["verdict"].startswith("Statistically different from the baseline over the whole period, but not consistently")


# ----------------------------------------------------------------------------- OS2: the challenge of a result stored before the compact list
def test_the_challenge_of_a_capped_result_stored_before_the_compact_list_says_which_counts_are_of_the_sessions_listed(monkeypatch):
    from strata.research import challenge as CH
    from strata.research import study as SY
    monkeypatch.setattr(SY, "run_study", lambda cfg, store, max_sessions_out=5: {"sessions": [], "stats": {"qualifying_sessions": 0, "probability": None, "lift": None}})
    whole = _study(600, 200, 4000, 1300, amb=90)
    whole["config"].update(symbol="SPY", condition={"kind": "group", "op": "and", "children": []})
    whole["stats"].update(symbol="SPY", excluded_sessions=0, evaluated_sessions=4000, resolution_mix={}, probability_bounds=[0.3, 0.4], lift=0.05, avg_end_return_pct=0.1)
    whole["symbol"] = "SPY"

    def found(res):
        return {f["topic"]: f for f in CH.challenge_study({"id": "x"}, res, None)["findings"]}

    old = _capped(whole, 250, compact=False)
    first = old["sessions"][0]["date"]
    listed = old["sessions"]
    known = sum(1 for r in listed if r["outcome"] != "ambiguous")
    from strata.research import robust as R
    weeks = int(np.unique(R.cluster_ids([r["date"] for r in listed], "week")).size)
    c = found(old)
    assert c["sample"]["title"] == f"600 qualifying sessions; the 250 listed fall in {weeks} separate weeks"
    assert c["sample"]["evidence"].startswith(f"600 qualifying sessions; of the most recent 250 this stored result lists (from {first}), {known} have a known outcome; those 250 fall in {weeks} separate weeks. ")
    assert c["clustering"]["title"] == f"Observations bunch in time: {weeks} weeks for 250 sessions listed"
    assert c["clustering"]["evidence"].startswith(f"The 250 most recent qualifying sessions this stored result lists (from {first}) fall in {weeks} separate weeks")
    de = R.cluster_prop_ci([1.0 if r["outcome"] == "target" else 0.0 for r in listed if r["outcome"] != "ambiguous"], [r["date"] for r in listed if r["outcome"] != "ambiguous"], "week")["design_effect"]
    assert f"worth about {250 / de:.0f} independent observations" in c["clustering"]["evidence"]
    # the whole study and a capped one with its compact list are worded as before
    a = found(whole)
    assert a["sample"]["title"].startswith("600 qualifying sessions in ") and a["clustering"]["evidence"].startswith("The 600 qualifying sessions fall in ")
    assert found(_capped(whole, 250))["sample"] == a["sample"]


# ----------------------------------------------------------------------------- OS3: the volatility bands of a capped study
def test_the_volatility_bands_of_a_capped_study_are_those_of_the_uncapped_run(monkeypatch):
    whole = _with_vix(_study(600, 300, 4000, 1300))
    older = [r["date"] for r in whole["sessions"][:5]]  # (older qualifying sessions the feature store has no value for)
    _features(monkeypatch, _Features(whole, older))
    a = RS.volatility_explained(whole, None, object())
    assert a["answerable"]
    b = RS.volatility_explained(_capped_vix(whole, 250), None, object())
    assert (b["answer"], b["facts"], b["tables"]) == (a["answer"], a["facts"], a["tables"]) and b["limits"] == a["limits"]
    # a compact list stored before it kept the volatility index: the older sessions without a value are left out, and said to be
    c = RS.volatility_explained(_capped(whole, 250), None, object())
    assert sum(r["qualifying"] for r in c["tables"][0]["rows"]) == sum(r["qualifying"] for r in a["tables"][0]["rows"]) - 5
    assert c["limits"][-1] == "5 qualifying sessions with a known outcome have no stored volatility-index value and are left out of the bands."
    assert not any("volatility-index value" in x for x in a["limits"])
    # the volatility of qualifying sessions before and after a split is that of every one of them
    cut = whole["sessions"][450]["date"]
    assert RS.subperiod(_capped_vix(whole, 250), None, cut) == RS.subperiod(whole, None, cut)
    assert " Qualifying sessions had an average volatility-index level of " in RS.subperiod(_capped_vix(whole, 250), None, cut)["answer"]


def test_a_capped_study_keeps_the_volatility_index_of_every_qualifying_session(levels):  # noqa: F811
    from strata.research.study import run_study
    cfg = {"symbol": "SPY", "start": "2024-01-02", "end": "2024-01-17", "entry_time": "open", "target": {"kind": "pct", "value": 0.0}, "measure": "close",
           "direction": "up", "horizon": {"kind": "session"},
           "condition": {"kind": "group", "op": "and", "children": [{"kind": "cond", "type": "expr", "params": {"expr": "vix_prev_close < 20"}}]}}
    full = run_study(cfg, levels)
    cap = run_study(cfg, levels, max_sessions_out=3)
    assert "all_qualifying_sessions" not in full
    assert cap["all_qualifying_sessions"]["vix_prev"] == [r["vix_prev"] for r in full["sessions"]]
    assert [r["vix_prev"] for r in ST.qualifying_sessions(cap)] == [r["vix_prev"] for r in full["sessions"]]
    assert RS.volatility_explained(cap, None, levels) == RS.volatility_explained(full, None, levels)


# ----------------------------------------------------------------------------- corrections of the previous round no test held
def test_options_versus_the_underlying_reads_every_qualifying_session_and_says_when_it_cannot():
    whole = _study(600, 200, 4000, 1300)
    old_date = whole["sessions"][10]["date"]  # (older than the 250 the capped list keeps)
    trades = [{"entry_date": old_date, "pnl": 50.0, "basis": 200.0, "entry_spot": 100.0, "exit_spot": 101.0},
              {"entry_date": whole["sessions"][-1]["date"], "pnl": -20.0, "basis": 200.0, "entry_spot": 100.0, "exit_spot": 99.0}]
    a = RS.options_vs_underlying(whole, {}, trades)
    b = RS.options_vs_underlying(_capped(whole, 250), {}, trades)
    assert a["facts"][0] == {"label": "Sessions in both", "value": "2"} and (b["answer"], b["facts"], b["limits"]) == (a["answer"], a["facts"], a["limits"])
    old = _capped(whole, 250, compact=False)
    assert RS.options_vs_underlying(old, {}, trades)["limits"][-1] == _cap_limit(old)


def test_the_reasoning_answers_of_a_capped_result_stored_before_the_compact_list_carry_its_limit(monkeypatch):
    whole = _with_vix(_study(600, 300, 4000, 1300))
    old = _capped(whole, 250, compact=False)
    lim = _cap_limit(old)
    # two studies that share some sessions, neither inside the other (the branch without overlap)
    other = _capped(_with_vix(_study(600, 250, 4000, 1300, seed=2)), 250, compact=False)
    t = RS.threshold_difference(old, other, "a", "b")
    assert "share" in t["answer"] and t["limits"] == [lim, _cap_limit(other)]
    _features(monkeypatch, _Features(whole))
    v = RS.volatility_explained(old, None, object())
    assert v["answerable"] and v["limits"][-1] == lim
    cut = old["sessions"][100]["date"]
    s = RS.subperiod(old, None, cut)
    assert s["limits"][0] == lim
    # with every qualifying session kept, none of them carries it
    for r in (RS.volatility_explained(_capped_vix(whole, 250), None, object()), RS.subperiod(_capped_vix(whole, 250), None, cut)):
        assert lim not in r["limits"] and not any(x.startswith("This stored study lists only") for x in r["limits"])


def _day_before(iso):
    return (date.fromisoformat(iso) - timedelta(days=1)).isoformat()


def test_the_checks_of_a_capped_result_stored_before_the_compact_list_are_of_the_sessions_listed():
    whole = _strong(pos=True)
    old = _capped(whole, 250, compact=False)
    first = old["sessions"][0]["date"]
    rob = ST.study_robustness(old, 1)
    cut = rob["split_date"]
    assert first < cut
    only = f"the most recent 250 qualifying sessions only (from {first})"
    # the earlier and the later block start where the list starts, so neither compares with sessions it does not list
    assert rob["in_sample"] == ST.study_block(old, first, _day_before(cut)) and rob["in_sample"] != ST.study_block(old, None, _day_before(cut))
    assert rob["out_of_sample"] == ST.study_block(old, cut, None)
    assert _detail(rob, "Holds in later data").startswith(f"on {only}: from {first} to {_day_before(cut)}: ")
    d = _detail(rob, "Direction, not just a wider range")
    assert d.startswith(f"on {only}, qualifying sessions end ") and " on other sessions of the same period (p = " in d
    # the baseline is the whole study's, from what is stored, as are the counts
    b = whole["baseline_sessions"]["outcomes"]
    bn, bk = sum(1 for o in b if o != "a"), b.count("t")
    f, st = rob["full"], whole["stats"]
    k, n = st["target_first"], st["qualifying_sessions"] - st["ambiguous"]
    assert (f["baseline_n"], f["baseline_probability"], f["lift"]) == (bn, bk / bn, k / n - bk / bn)
    assert f"against a baseline rate of {ANS._share(bk / bn)} of {ANS._n(bn)} sessions." in ANS.reliability(rob, 1, "s")["headline"]
    # a list that starts after the split: the later block starts where the list starts too
    late = _capped(whole, 40, compact=False)
    first = late["sessions"][0]["date"]
    rob = ST.study_robustness(late, 1)
    assert rob["split_date"] < first
    assert rob["out_of_sample"] == ST.study_block(late, first, None) and rob["out_of_sample"] != ST.study_block(late, rob["split_date"], None)


def test_the_headline_of_a_capped_result_stored_before_the_compact_list_with_no_test():
    whole = _study(600, 200, 4000, 1300, amb=300)
    old = _capped(whole, 250, compact=False)
    for r in old["sessions"]:
        r["outcome"] = "ambiguous"  # (no listed session has a known outcome, so nothing listed can be tested)
    rob = ST.study_robustness(old, 1)
    assert rob["full"]["p_value"] is None
    h = ANS.reliability(rob, 1, "s")["headline"]
    first = old["sessions"][0]["date"]
    assert h == ("There is no test against the baseline for this study, so nothing here tells a real difference from chance. The figures below are of the most recent 250 qualifying sessions only "
                 f"(from {ANS._date(first)}), as this stored result lists only those; running the study again gives them for all.")


def test_cost_survival_compares_with_the_sessions_that_did_not_qualify():
    whole = _study(600, 200, 4000, 1300)
    q = {r["date"] for r in whole["sessions"]}
    b = whole["baseline_sessions"]
    # the qualifying sessions end far from the others, so counting an older one among the others shows
    b["end_returns"] = [5.0 if d in q else 0.0 for d in b["dates"]]
    whole["stats"]["avg_end_return_pct"] = 5.0
    capped = _capped(whole, 250)
    a, c = RS.cost_survival(whole, None), RS.cost_survival(capped, None)
    assert a["facts"][1]["value"] == "+5.00 pts" and c == a


# ----------------------------------------------------------------------------- the readers of the list of sessions
def test_the_calendar_shows_every_qualifying_session_of_a_capped_study():
    from strata.research.views import run_calendar
    whole = _study(600, 200, 4000, 1300)
    whole["period"] = [whole["baseline_sessions"]["dates"][0], whole["baseline_sessions"]["dates"][-1]]
    a = run_calendar({"kind": "study"}, whole)
    b = run_calendar({"kind": "study"}, _capped(whole, 250))
    assert b == a and sum(1 for v in b["days"].values() if v.get("q")) == 600 and b["counts"]["none"] == 3400
    # stored before every qualifying session was kept: an earlier session is not shown as one that did not qualify
    old = _capped(whole, 250, compact=False)
    first = old["sessions"][0]["date"]
    c = run_calendar({"kind": "study"}, old)
    early = [d for d in whole["baseline_sessions"]["dates"] if d < first]
    assert all(c["days"][d]["s"] == "missing" for d in early) and c["days"][early[0]]["why"].startswith("This stored result lists only the most recent 250 of its 600 qualifying sessions")
    assert c["counts"]["none"] == sum(1 for d in whole["baseline_sessions"]["dates"] if d >= first) - 250
    assert sum(1 for v in c["days"].values() if v.get("q")) == 250


def test_the_observations_of_a_capped_study_give_the_count_listed_and_the_total():
    from strata.research.views import observations
    whole = _study(600, 200, 4000, 1300, amb=20)
    capped = _capped(whole, 250)
    first = capped["sessions"][0]["date"]
    o = observations({"kind": "study"}, capped)
    assert (o["count"], o["total"]) == (250, 600)
    assert o["title"] == f"Sessions that met the condition (the most recent 250 of 600 are listed: this result lists only the qualifying sessions from {first})"
    t = observations({"kind": "study"}, capped, "target")
    k = sum(1 for r in capped["sessions"] if r["outcome"] == "target")
    assert (t["count"], t["total"]) == (k, whole["stats"]["target_first"]) and t["title"].startswith(f"Qualifying sessions with outcome 'target' (the most recent {k} of {whole['stats']['target_first']} are listed")
    # a complete list, and the baseline of a capped one, are as before
    assert "total" not in observations({"kind": "study"}, whole) and observations({"kind": "study"}, whole)["title"] == "Sessions that met the condition"
    assert "total" not in observations({"kind": "study"}, capped, "baseline")


def test_the_comparison_of_capped_studies_is_of_every_qualifying_session_or_says_it_is_not(monkeypatch):
    from strata.ai import explain as EXP
    from strata.research.views import compare_runs
    monkeypatch.setattr(EXP, "compare_table", lambda entries: {"columns": [], "rows": []})
    a, b = _study(600, 200, 4000, 1300), _study(500, 200, 4000, 1300, seed=3)
    for r in (a, b):
        r["period"] = ["1995-01-01", "2005-12-12"]

    def runs(x, y):
        return compare_runs([{"label": "A", "run": {"id": "a", "kind": "study"}, "result": x}, {"label": "B", "run": {"id": "b", "kind": "study"}, "result": y}])

    full, cap = runs(a, b), runs(_capped(a, 250), _capped(b, 100))
    assert cap["runs"][0]["curve"] == full["runs"][0]["curve"] and len(cap["runs"][0]["curve"]) == 600 and cap["paired"] == full["paired"]
    old = _capped(a, 250, compact=False)
    o = runs(old, b)
    first = old["sessions"][0]["date"]
    assert o["runs"][0]["curve_label"] == f"cumulative end return (%) of the most recent 250 of 600 qualifying sessions, the ones this stored result lists (from {first})"
    assert o["paired"]["note"] == f"\"A\" lists only its qualifying sessions from {first}, so its earlier ones are not among these dates."
    assert "note" not in full["paired"] and full["runs"][0]["curve_label"] == "cumulative end return of qualifying sessions (%)"


def _day(monkeypatch, res, day, trades=()):
    import strata.api.research_api as R
    import strata.research.explain_day as XD
    import strata.research.study as STUDY
    monkeypatch.setattr(R, "_run", lambda rid: ({"kind": "study" if "stats" in res else "backtest"}, res))
    monkeypatch.setattr(R, "load_trades", lambda rid: list(trades))
    monkeypatch.setattr(R, "MarketStore", lambda: None)
    monkeypatch.setattr(XD, "explain_day", lambda *a, **k: {})
    monkeypatch.setattr(XD, "study_as_strategy", lambda cfg: {})
    monkeypatch.setattr(STUDY, "session_chart", lambda *a, **k: None)
    return json.loads(R.run_day("r", day).body)


def test_the_day_of_a_qualifying_session_older_than_the_list_says_it_qualified(monkeypatch):
    whole = _study(600, 200, 4000, 1300)
    whole["symbol"] = "SPY"
    for r in whole["sessions"]:
        r.update(entry_minute=570, entry_price=100.0)
    capped = _capped(whole, 250)
    old_row = whole["sessions"][10]
    out = _day(monkeypatch, capped, date.fromisoformat(old_row["date"]))
    what = {"target": "the target was reached first", "neither": "neither level was reached"}[old_row["outcome"]]
    assert out["status"] == old_row["outcome"] and out["observation"] is None
    assert out["why"] == (f"Qualified: the condition held; {what}. The session ended {old_row['end_return_pct']:+.2f}% from the entry price. This result lists the entry time and price "
                          f"only for its most recent 250 qualifying sessions (from {capped['sessions'][0]['date']}).")
    # a listed session is as before
    r = whole["sessions"][-1]
    out = _day(monkeypatch, capped, date.fromisoformat(r["date"]))
    assert out["status"] == r["outcome"] and out["why"].startswith("Qualified: the condition held. Observed from 09:30 ET at 100.00; ")
    # stored before every qualifying session was kept: an earlier session is not said to have failed the condition
    old = _capped(whole, 250, compact=False)
    early = next(d for d in whole["baseline_sessions"]["dates"] if d < old["sessions"][0]["date"] and d not in {x["date"] for x in whole["sessions"]})
    out = _day(monkeypatch, old, date.fromisoformat(early))
    assert out["status"] == "missing" and out["why"].startswith("This stored result lists only the most recent 250 of its 600 qualifying sessions")
    out = _day(monkeypatch, whole, date.fromisoformat(early))
    assert out["status"] == "none" and out["why"] == "The condition did not hold on this session."


def test_the_calendar_reads_the_exit_basis_of_a_trade_stored_by_older_code(monkeypatch, tmp_path):
    import strata.api.research_api as R
    from strata.core import calendar as cal
    monkeypatch.setattr(R, "run_dir", lambda rid: tmp_path)
    day = date(2024, 11, 27)
    o, c = cal.session_bounds(day)
    leg = {"kind": "option", "right": "C", "strike": 500.0, "expiration": day.isoformat(), "side": "buy", "contracts": 1, "price_source": "trade_print", "entry_price": 1.0,
           "exit_price": 5.0, "entry_print": 1.0, "exit_print": 4.9}
    t = {"id": "t1", "entry_date": day.isoformat(), "entry_time": f"{day.isoformat()}T10:00:00", "exit_time": f"{day.isoformat()}T16:00:00", "signal_ts": int(o.timestamp()) + 1800,
         "entry_ts": int(o.timestamp()) + 1800, "exit_ts": int(c.timestamp()), "pnl": 400.0, "exit_reason": "expiration", "legs": [leg]}
    early = {**t, "id": "t2", "exit_ts": int(o.timestamp()) + 3600, "legs": [{**leg, "exit_reason": "early_assignment"}]}
    sold = {**t, "id": "t3", "exit_ts": int(o.timestamp()) + 3600, "exit_time": f"{day.isoformat()}T11:00:00"}
    assert all("exit_basis" not in x for tr in (t, early, sold) for x in tr["legs"])
    out = _day(monkeypatch, {"config": {"strategies": [{"symbol": "SPY"}]}, "meta": {}}, day, [t, early, sold])
    assert [tr["legs"][0]["exit_basis"] for tr in out["trades"]] == ["expiration_value", "assignment_value", None]
    # a stored key is handed on as it is
    out = _day(monkeypatch, {"config": {"strategies": [{"symbol": "SPY"}]}, "meta": {}}, day, [{**t, "legs": [{**leg, "exit_basis": None}]}])
    assert out["trades"][0]["legs"][0]["exit_basis"] is None


class _Fake:
    def __init__(self, res, kind="study"):
        self.res, self.kind = res, kind

    def _need_result(self, sid, version):
        return {"run": {"kind": self.kind}, "run_id": "r", "label": "L"}, self.res, None

    def _say(self, sid, text, *a):
        return {"text": text}


def test_the_agent_weekday_and_timing_answers_of_a_capped_study(monkeypatch):
    from strata.ai import agent as AG
    monkeypatch.setattr(AG.db, "add_message", lambda sid, role, kind, payload: payload)
    whole = _study(600, 200, 4000, 1300)
    whole["stats"]["resolution_mix"] = {"1m": 600}
    for i, r in enumerate(whole["sessions"]):
        r.update(target_minute=600 + i % 300 if r["outcome"] == "target" else None, resolution="1m")
    capped = _capped(whole, 250)
    a = AG.Agent._breakdown(_Fake(whole), "s", {"id": "v"}, "weekday", None)[0]
    assert AG.Agent._breakdown(_Fake(capped), "s", {"id": "v"}, "weekday", None)[0] == a
    old = _capped(whole, 250, compact=False)
    first = old["sessions"][0]["date"]
    b = AG.Agent._breakdown(_Fake(old), "s", {"id": "v"}, "weekday", None)[0]
    assert b["text"].startswith(f"This stored result lists only the most recent 250 of its 600 qualifying sessions (from {first}), so the figures here are of those. By day of the week: ")
    on = lambda rows: sum(1 for r in rows if date.fromisoformat(r["date"]).weekday() < 5)  # noqa: E731  (the breakdown counts weekdays)
    assert sum(x["n"] for x in b["breakdown"]["rows"]) == on(old["sessions"]) and sum(x["n"] for x in a["breakdown"]["rows"]) == on(whole["sessions"])
    # the time of day is kept only for the sessions listed
    k = whole["stats"]["target_first"]
    kl = sum(1 for r in capped["sessions"] if r["outcome"] == "target")
    t = AG.Agent._timing(_Fake(capped), "s", {"id": "v"})[0]
    assert t["text"].startswith(f"This result lists only the most recent 250 of its 600 qualifying sessions (from {first}), and the time of day is kept only for those. "
                                f"The target was reached on {k} qualifying sessions in all, {kl} of them listed. The time is known for {kl} of the {kl} listed sessions on which the target was reached ")
    t = AG.Agent._timing(_Fake(whole), "s", {"id": "v"})[0]
    assert t["text"].startswith(f"The time is known for {k} of the {k} sessions on which the target was reached ")
    for r in capped["sessions"]:
        r["target_minute"] = None
    t = AG.Agent._timing(_Fake(capped), "s", {"id": "v"})[0]
    assert t["text"].endswith(f"{kl} of them listed. None of the {kl} listed that reached it has intraday bars, so the time of day is unknown. A daily bar shows that a level was touched, not when.")


def test_the_notebook_tools_read_every_qualifying_session(monkeypatch):
    from strata.ai import agent_v5 as V5
    from strata.api import results as RES
    from strata.research import memory as MEM
    whole = _study(600, 200, 4000, 1300)
    capped = _capped(whole, 250)
    assert MEM.sessions_of(capped) == MEM.sessions_of(whole) and len(MEM.sessions_of(capped)) == 600
    other = _study(200, 100, 4000, 1300, seed=4)
    monkeypatch.setattr(V5.db, "add_message", lambda sid, role, kind, payload: payload)
    monkeypatch.setattr(MEM, "graphs_of", lambda sid: [])

    class F:
        def __init__(self, results):
            self.results = results

        def _session_runs(self, sid):
            return [{"kind": "study", "run": {"id": k}, "run_id": k, "label": k} for k in self.results]

        def _say(self, sid, text, *a):
            return {"text": text}

    def run(results, tool):
        monkeypatch.setattr(RES, "load_run_result", lambda run: results[run["id"]])
        return getattr(V5.ResearchV5, tool)(F(results), "s")[0]["analysis"]

    a, b = run({"one": whole, "two": other}, "_independent"), run({"one": capped, "two": other}, "_independent")
    assert a == b
    fa, fb = run({"one": whole, "two": other}, "_filter_effect"), run({"one": capped, "two": other}, "_filter_effect")
    assert fa == fb and fa["tables"][0]["rows"][0]["n"] == 600
    old = _capped(whole, 250, compact=False)
    lim = f"\"one\" lists only the most recent 250 of its 600 qualifying sessions (from {old['sessions'][0]['date']}); its earlier qualifying sessions are not in these figures. Running the study again gives them all."
    assert run({"one": old, "two": other}, "_independent")["limits"][-1] == lim
    assert run({"one": old, "two": other}, "_filter_effect")["limits"][-1] == lim


def test_the_agreement_report_dates_every_qualifying_session():
    from strata.ai import research as AR
    up, down = _study(600, 200, 4000, 1300), _study(500, 200, 4000, 1300, seed=5)
    rows = [{"label": lab, "run_id": lab, "n": n, "hits": k, "probability": k / n, "baseline": 0.5, "lift": 0.1, "adjusted_p_value": 0.5}
            for lab, n, k in (("u", 600, 300), ("d", 500, 250))]
    plan = {"symbol": "SPY", "pairs": [{"up": "u", "down": "d", "minutes": 5, "scope": "rest", "from": "open"}]}

    def first(u, d):
        return AR._agreement_report(plan, rows, [{"label": "u", "result": u}, {"label": "d", "result": d}], 2)["agreement"][0]["first"]

    assert first(_capped(up, 100), _capped(down, 100)) == first(up, down) == min(r["date"] for r in up["sessions"] + down["sessions"])
