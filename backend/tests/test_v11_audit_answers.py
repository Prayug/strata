"""V11: the answer-layer defects the V10 audit traced (scratchpad maps audit_other_open.md 1, 2, 4; audit_prev_low.md 9).

1. a study with a stop: both levels named, four counts on one denominator, the share among the days that can be decided
2. "list those days" while another reading waits, or after a different question: never another question's days
4. two studies without a target are compared by how the price moved, never as a 0.0% "frequency" of nothing
9. when the independent recalculation disagrees, neither figure is stated as the answer; sessions are compared, not counts
"""
from __future__ import annotations

import re

from strata.ai import answer as ANS
from tests.test_v10 import market  # noqa: F401  (fixture: SPY/QQQ/IWM daily and minute bars, VIX)

KNOWN = ["IWM", "QQQ", "SPY", "VIX"]


def _texts(a: dict) -> str:
    return " ".join([a.get("headline") or ""] + list(a.get("happened") or []) + [a.get("matters") or ""] + list(a.get("limits") or [])
                    + [f"{x.get('label')} {x.get('value')} {x.get('detail') or ''}" for x in a.get("numbers") or []])


# ------------------------------------------------------------------------------------------ 1. target before stop (casey)
CASEY = {"symbol": "SPY", "period": ["1999-03-10", "2026-11-27"],
         "config": {"symbol": "SPY", "target": {"kind": "pct", "value": 1.0}, "stop": {"kind": "pct", "value": -0.5}, "reference": "entry", "measure": "touch"},
         "stats": {"qualifying_sessions": 6973, "target_first": 1202, "stop_first": 3178, "neither": 1813, "ambiguous": 780, "probability": 1202 / 6193,
                   "probability_ci95": [0.184, 0.204], "probability_bounds": [1202 / 6973, 1982 / 6973], "baseline_probability": None, "resolution_mix": {"1d": 4231, "1m": 2742}}}


def test_a_study_with_a_stop_names_both_levels_and_counts_on_one_denominator():
    a = ANS.frequency(CASEY, {"kind": "study", "symbol": "SPY", "draft": {}, "text": "x"}, "r1")
    t = _texts(a)
    h = a["headline"]
    assert "+1%" in h and "-0.5%" in h and "the outcome happened" not in h, h
    # the four counts, each over the same 6,973 days, target first
    for count, share in (("1,202", "17.2%"), ("3,178", "45.6%"), ("1,813", "26.0%"), ("780", "11.2%")):
        assert f"{count} ({share})" in h, (count, h)
    assert h.index("1,202") < h.index("3,178") < h.index("1,813") < h.index("780") and "of 6,973 days" in h
    # then the share among the days that can be decided, and its bounds
    assert "19.4% of the 6,193 days" in t and "17.2%" in t and "28.4%" in t
    assert "a 95% interval on 6,193 days" in t and "interval on 6,973" not in t
    assert "counted as neither" not in t
    tiles = {x["label"]: x["value"] for x in a["numbers"]}
    assert "Days it didn't" not in tiles and tiles["Stop first or neither level"] == "4,991" and tiles["Order unknown"] == "780", tiles


def test_a_study_without_a_stop_keeps_its_wording_and_names_the_interval_days():
    res = {"symbol": "SPY", "stats": {"qualifying_sessions": 200, "target_first": 80, "ambiguous": 0, "probability": 0.4, "probability_ci95": [0.33, 0.47], "baseline_probability": None}}
    a = ANS.frequency(res, {"kind": "frequency", "symbol": "SPY", "outcome": {"key": "close_vs", "ref": "open", "direction": "up"}}, "r")
    assert a["headline"].startswith("SPY closed above its open on 80 of 200 days") or "80 of 200 days" in a["headline"], a["headline"]
    assert "Days it didn't" in {x["label"] for x in a["numbers"]}


def test_the_days_it_did_not_happen_are_not_counted_with_the_undecided_ones(market, monkeypatch):
    from strata.ai import agent_v8 as AV
    from strata.ai.agent import Agent
    from strata.ai.eval_v8 import NoJobs
    from strata.api import db
    ag = Agent(NoJobs(), market[0], llm_factory=lambda: None)
    sid = db.create_session("t")["id"]
    run = {"id": "r1", "kind": "study", "summary": {"qualifying_sessions": 6973, "target_first": 1202, "stop_first": 3178, "ambiguous": 780}}
    monkeypatch.setattr(AV.db, "get_run", lambda rid: run if rid == "r1" else None)
    monkeypatch.setattr(ag, "_latest_result", lambda s: {"id": 7, "content": {"view": "single", "run_id": "r1", "frame": {"kind": "study", "symbol": "SPY"}}})
    txt = ag._explore(sid, None, {"action": "show_trades", "filter": "loss", "explore_filter": "miss"})[0]["content"]["text"]
    assert "4,991 days" in txt and "5,771" not in txt and "stop" in txt, txt


# ------------------------------------------------------------------- 2. the listed days belonged to another question (sam, alex)
def _agent(market):
    from strata.ai.agent import Agent
    from strata.ai.eval_v8 import InlineJobs
    a = Agent(InlineJobs(), market[0], llm_factory=lambda: None)
    a._data_check = lambda *x, **k: None
    return a


def _say(ag, sid, text):
    from strata.api import db
    since = max([m["id"] for m in db.list_messages(sid)] or [0])
    ag.post(sid, text)
    for _ in range(4):
        if not ag.finalize(sid):
            break
    return [m for m in db.list_messages(sid) if m["id"] > since and m["role"] == "assistant"]


def test_a_list_request_while_a_reading_waits_keeps_it_waiting(market):
    from strata.api import db
    from strata.api import settings as ST
    ag = _agent(market)
    sid = db.create_session("t")["id"]
    first = _say(ag, sid, "how often does spy close above its open")
    assert any(m["kind"] == "result" for m in first), [m["kind"] for m in first]
    ST.set_setting("ai.confirm_complex", True)
    _say(ag, sid, "when vix is above 15 how often does qqq close green after a gap down since 2024")
    st = db.get_session(sid)["state"]
    assert (st.get("pending") or {}).get("kind") == "confirm_frame"
    out = _say(ag, sid, "list the 10 most recent")
    assert all(m["kind"] != "trades" for m in out), "another question's days were listed"
    assert "not been run yet" in out[-1]["content"]["text"]
    assert (db.get_session(sid)["state"].get("pending") or {}).get("kind") == "confirm_frame", "the waiting reading was cleared"
    after = _say(ag, sid, "yes")
    assert any(m["kind"] in ("result", "plan", "investigation") for m in after) and "Nothing is waiting" not in " ".join((m["content"] or {}).get("text") or "" for m in after)


def test_the_listed_days_name_their_question_and_the_count_asked_for(market):
    from strata.api import db
    ag = _agent(market)
    sid = db.create_session("t")["id"]
    _say(ag, sid, "how often does spy close above its open")
    out = _say(ag, sid, "list the 10 most recent days")
    m = out[-1]
    assert m["kind"] == "trades"
    t = m["content"]["text"]
    assert "SPY" in t and "open" in t, t  # the question whose days these are
    assert "10" in t and "not cut" in t, t  # the count asked for is said not to be applied


def test_a_restated_question_is_not_a_request_to_list_days():
    from strata.ai import research as R
    from strata.ai.draft import Draft
    cur = Draft(kind="study", symbol="QQQ")
    q = "How often does QQQ move from the open to the close, in percent from the day's open, on days after a gap down?"
    assert (R.detect_followup(q, cur, KNOWN) or {}).get("action") != "show_trades"
    assert (R.detect_followup("Just list me those days with dates", cur, KNOWN) or {}).get("action") == "show_trades"
    assert (R.detect_followup("show me the sessions", cur, KNOWN) or {}).get("action") == "show_trades"


# ------------------------------------------------------------------- 4. two studies with no target (morgan)
def _study_entry(rid, label, target, avg, n, prob=0.0, start="1993-02-01", ci=(-0.2, 0.4)):
    cfg = {"symbol": "SPY", "target": target, "stop": None, "start": start}
    return {"label": label, "run": {"id": rid, "kind": "study", "config": cfg},
            "result": {"symbol": "SPY", "config": cfg, "period": [start, "2026-11-27"],
                       "stats": {"qualifying_sessions": n, "target_first": round(prob * n), "probability": prob, "avg_end_return_pct": avg, "end_return_ci95": list(ci), "median_end_return_pct": avg}}}


def test_two_studies_without_a_target_are_compared_by_how_the_price_moved():
    a = _study_entry("rb", "v36 - Changed start", None, 0.21, 149, start="2010-01-01", ci=(0.0, 0.42))
    b = _study_entry("ra", "v35 - previous", None, 0.12, 289)
    ans = ANS.compare([b, a])
    t = _texts(ans)
    assert "0.0%" not in t and "equally often" not in t and "happened" not in ans["headline"], t
    assert "+0.21%" in t and "+0.12%" in t and "149" in t and "289" in t
    assert "Changed start" not in t and "previous" not in t and "v35" not in t, t
    assert "2010" in t, "each side is named by its reading, with its period"


def test_a_study_with_a_target_and_one_without_measure_different_things():
    a = _study_entry("rb", "v2 - x", {"kind": "pct", "value": 1.0}, 0.21, 149, prob=0.4)
    b = _study_entry("ra", "v1 - y", None, 0.12, 289)
    ans = ANS.compare([b, a])
    assert "measure different things" in ans["headline"] and not re.search(r"(?<![\d.])0\.0%", _texts(ans))


def test_sweep_and_compare_text_do_not_print_a_frequency_of_nothing():
    from strata.ai import explain as EX
    es = [_study_entry("r1", "v1 - start 2010", None, 0.10, 150), _study_entry("r2", "v2 - start 2015", None, 0.30, 120), _study_entry("r3", "v3 - start 2020", None, 0.05, 90)]
    sw = ANS.sweep(es, "start")
    assert "0.0%" not in _texts(sw) and "+0.30%" in sw["headline"], sw["headline"]
    txt = EX.compare_text(EX.compare_table(es[:2]))
    assert "0.0%" not in txt and "frequency" not in txt and "+0.10%" in txt and "+0.30%" in txt, txt
    mixed = [es[0], _study_entry("r4", "v4 - x", {"kind": "pct", "value": 1.0}, 0.2, 100, prob=0.4)]
    assert "measure different things" in EX.compare_text(EX.compare_table(mixed))


def test_a_period_change_alone_does_not_ask_for_a_comparison():
    from strata.ai import nl_rules as NL
    from strata.ai.draft import Draft
    cur = Draft(kind="study", symbol="SPY")
    r = NL.parse_followup("only since 2010", cur, KNOWN, None)
    assert r["action"] == "modify" and "period" in r["changed"] and r["compare"] is False
    assert NL.parse_followup("only since 2010 and compare the results", cur, KNOWN, None)["compare"] is True


def test_a_parent_that_never_ran_is_not_launched_for_a_comparison(market):
    from strata.ai.draft import Draft
    from strata.api import db
    ag = _agent(market)
    sid = db.create_session("t")["id"]
    ag._state(sid)
    parent = db.add_version(sid, None, "SPY study", Draft(kind="study", symbol="SPY").model_dump(mode="json"))
    d = Draft(kind="study", symbol="SPY")
    d.start = __import__("datetime").date(2024, 3, 1)
    out = ag._propose(sid, d, parent, True, "built-in rules", None)
    assert not db.get_version(parent["id"]).get("runs"), "the parent draft was never approved and must not be run"
    c = out[-1]["content"]
    assert not c.get("compare_with")


# ------------------------------------------------------------------- 9. withhold on disagreement
class _FakeRef:
    def __init__(self, out):
        self.out = out

    def check_frame(self, f):
        return self.out


FRAME = {"kind": "frequency", "symbol": "SPY", "outcome": {"key": "touch_level", "level": "prev_low", "direction": "down"}}


def _res(dates_hits):
    sess = [{"date": d, "outcome": "target" if h else "neither", "entry_price": 100.0, "reference": 100.0, "target_level": 99.5, "resolution": "1m"} for d, h in dates_hits]
    k = sum(1 for _, h in dates_hits if h)
    return {"symbol": "SPY", "sessions": sess, "sessions_truncated": False,
            "stats": {"qualifying_sessions": len(sess), "target_first": k, "ambiguous": 0, "probability": k / len(sess), "probability_ci95": [0.1, 0.9], "baseline_probability": None}}


def test_equal_counts_on_different_sessions_are_a_disagreement(monkeypatch):
    from strata.research import verify as VF
    res = _res([("2024-01-02", True), ("2024-01-03", False), ("2024-01-04", True)])
    ref = {"kind": "frequency", "n": 3, "k": 2, "dates": ["2024-01-02", "2024-01-03", "2024-01-04"], "hits": ["2024-01-02", "2024-01-03"]}
    monkeypatch.setattr(VF, "_ref", lambda: _FakeRef(ref))
    c = VF.study(res, FRAME)
    assert c["status"] == "differs" and set(c["dates"]) == {"2024-01-03", "2024-01-04"}, c
    assert "2024-01-04" in c["text"] and "99.5" in c["text"], "the differing sessions are listed with this side's inputs"
    same = {**ref, "hits": ["2024-01-02", "2024-01-04"]}
    monkeypatch.setattr(VF, "_ref", lambda: _FakeRef(same))
    assert VF.study(res, FRAME)["status"] == "same"


def test_a_truncated_session_list_is_still_compared_on_the_sessions_kept(monkeypatch):
    from strata.research import verify as VF
    res = _res([("2024-01-03", False), ("2024-01-04", True)])
    res["sessions_truncated"] = True
    res["stats"].update(qualifying_sessions=3, target_first=2)
    ref = {"kind": "frequency", "n": 3, "k": 1, "dates": ["2024-01-02", "2024-01-03", "2024-01-04"], "hits": ["2024-01-02"]}
    monkeypatch.setattr(VF, "_ref", lambda: _FakeRef(ref))
    c = VF.study(res, FRAME)
    assert c["status"] == "differs" and c["dates"] == ["2024-01-04"], c


def test_a_disagreement_withholds_the_answer():
    res = _res([("2024-01-02", True), ("2024-01-03", False), ("2024-01-04", True)])
    a = ANS.frequency(res, FRAME, "r1")
    check = {"status": "differs", "level": "Disagreement", "text": "An independent recalculation found 1 of 3 instead of 2 of 3.", "n": 3, "k": 2, "ref_n": 3, "ref_k": 1, "dates": ["2024-01-04"]}
    w = ANS.withhold(a, check)
    assert w["withheld"] is True and w["followups"] == []
    h = w["headline"]
    assert h.startswith("Unconfirmed") and "disagree" in h and "2 of 3" in h and "1 of 3" in h, h
    vals = " ".join(f"{x['label']} {x['value']}" for x in w["numbers"])
    assert "2 of 3" in vals and "1 of 3" in vals
    assert not any("likely between" in x for x in w.get("happened") or []), "no figure built on the disputed count is stated"
    ok = ANS.withhold(ANS.frequency(res, FRAME, "r1"), {"status": "same", "text": "same"})
    assert not ok.get("withheld") and ok["headline"].startswith("SPY")


def test_the_agent_withholds_a_result_whose_check_disagrees(market, monkeypatch):
    from strata.ai.agent import Agent
    from strata.ai.eval_v8 import NoJobs
    from strata.research import verify as VF
    ag = Agent(NoJobs(), market[0], llm_factory=lambda: None)
    res = _res([("2024-01-02", True), ("2024-01-03", False), ("2024-01-04", True)])
    monkeypatch.setattr(VF, "study", lambda r, f: {"status": "differs", "level": "Disagreement", "text": "x", "n": 3, "k": 2, "ref_n": 3, "ref_k": 1})
    content = {"view": "single", "text": "SPY did it on 2 of 3 days."}
    ag._v8_answer("plan", {"frame": FRAME}, content, [{"label": "v1", "run": {"id": "r1", "kind": "study", "config": {"target": {"kind": "expr", "expr": "prev_low"}}}, "result": res}])
    a = content["answer"]
    assert a["withheld"] and a["headline"].startswith("Unconfirmed") and content["text"] == a["headline"] and a["followups"] == []
