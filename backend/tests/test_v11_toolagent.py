"""V11: the tool-using research agent inside the notebook (strata.ai.toolagent), driven by the scripted test model.

The loop is tested against a fake toolkit (an object with `call` and `TOOLS`) whose figures are fixed below, so that what is
tested is the agent's own rules: confirmation, the number check, the limits, memory, and how the answer is built from the
result records. The number check is tested on its own at the end, hard: it is the guarantee that the model never invents a
number. End-to-end runs on a real toolkit and a real store are in test_v11_plan_api.py.
"""
from __future__ import annotations

import copy
import hashlib
import json

import pytest

from strata.ai import toolagent as TA
from strata.plan import toolkit as TK
from tests.test_v11_backtest import store  # noqa: F401 - the fixture of a real option store

SPY_PLAN = {"kind": "study", "symbol": "SPY", "where": [{"type": "compare", "left": "gap_percent", "op": "<", "right": 0}],
            "measure": {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": "open"}}}
QQQ_PLAN = {**SPY_PLAN, "symbol": "QQQ"}
IWM_PLAN = {**SPY_PLAN, "symbol": "IWM"}  # the fake toolkit withholds every IWM result
BAD_PLAN = {"kind": "study", "symbol": "SPY", "where": []}  # no measure


# ----------------------------------------------------------------------------- a fake toolkit with fixed figures
class FakeKit:
    TOOLS = TK.TOOLS
    INSTRUCTIONS = TK.INSTRUCTIONS

    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self.store: dict[str, dict] = {}

    def ran(self) -> list[str]:
        return [a["plan"]["symbol"] for n, a in self.calls if n == "run_study"]

    @staticmethod
    def _check(plan) -> dict:
        if not isinstance(plan, dict) or "measure" not in plan:
            return {"valid": False, "message": "The plan is not written correctly.", "problems": [{"path": "measure", "message": "`measure` is required here."}]}
        sym = plan["symbol"]
        cond = "the open is below the previous close" if plan.get("where") else None
        parts = [{"path": "symbol", "role": "instrument", "text": sym}, {"path": "period", "role": "period", "text": "over the whole stored history"}]
        if cond:
            parts.append({"path": "where[0]", "role": "condition", "text": cond})
        parts.append({"path": "measure", "role": "measure", "text": "how often the close is above the open"})
        return {"valid": True, "kind": "study", "reading": f"On {sym}, over the whole stored history{', on sessions where ' + cond if cond else ''}: how often the close is above the open.",
                "parts": parts, "assumptions": list(plan.get("assumptions") or []), "conventions": ["A session is the regular trading day."]}

    @staticmethod
    def _brief(rec: dict) -> dict:
        """What the real toolkit hands over of a result: a withheld one in its own shape (strata.plan.toolkit._withheld_brief)."""
        if rec["status"] == "withheld":
            return TK._withheld_brief(rec)
        return {k_: v for k_, v in rec.items() if k_ not in ("plan", "question")}

    def call(self, name: str, args: dict | None = None) -> dict:
        args = copy.deepcopy(args or {})
        self.calls.append((name, args))
        if name == "check_plan":
            return self._check(args.get("plan"))
        if name == "run_study":
            chk = self._check(args.get("plan"))
            if not chk["valid"]:
                return {"error": {"kind": "invalid_plan", "message": chk["message"], "problems": chk["problems"], "hint": TK.NOTHING_RAN}}
            plan = args["plan"]
            rid = hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()[:12]
            k, n = {"SPY": (16, 32), "QQQ": (21, 30), "IWM": (5, 9)}[plan["symbol"]]
            withheld = plan["symbol"] == "IWM"
            rec = {"result_id": rid, "kind": "study", "status": "withheld" if withheld else "confirmed", "reading": chk["reading"], "assumptions": [],
                   "headline": ("Withheld: two independent calculations of this plan do not agree, so no figure is given. They differ in 1 place; the first is: 2024-01-04: outcome." if withheld
                                else f"{plan['symbol']}. On {k} of {n} qualifying sessions ({100 * k / n:.1f}%), the close is above the open."),
                   "figures": ({"first_calculation": {"measure": {"k": 5, "n": 9}}, "second_calculation": {"measure": {"k": 6, "n": 9}}} if withheld else
                               {"measure": {"type": "frequency", "k": k, "n": n, "percent": 100 * k / n, "outcome_unknown": 0, "baseline": {"k": 29, "n": 60, "percent": 48.333333333333336},
                                            "interval_95": [33.63, 66.37], "against_other_sessions": {"other_k": 13, "other_n": 28, "other_percent": 46.43, "difference_points": 3.5714, "p_value": 0.7824}}}),
                   "conditions": [{"text": "the open is below the previous close", "true": n, "false": 28, "unknown": 1, "cumulative_true": n}],
                   "sessions": {"in_period": 61, "first": "2024-01-02", "last": "2024-03-28", "with_minute_bars": 61}, "selected": n, "not_evaluable": 1,
                   "notes": ["Period covered: 2024-01-02 to 2024-03-28, 61 sessions (61 of them with one-minute bars).", "Intervals and p-values treat sessions as independent."],
                   "check": {"agree": not withheld, "method": "Calculated twice.",
                             **({"differences": [{"where": "2024-01-04", "what": "outcome", "first": 5, "second": 6}], "differences_total": 1} if withheld else {})},
                   "plan": plan, "question": args.get("question")}
            self.store[rid] = rec
            return self._brief(rec)
        if name == "run_backtest":
            plan = args["plan"]
            rid = hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()[:12]
            rec = {"result_id": rid, "kind": "backtest", "status": "confirmed", "reading": "On SPY, buy one call at 10:00 and sell it at 15:00.", "assumptions": [],
                   "parts": [{"path": "symbol", "role": "instrument", "text": "SPY"}], "conventions": ["Option prices are traded prices."],
                   "headline": "SPY, 2024-01-18 to 2024-12-31: 120 trades, net -$3,120.00 after costs; 45.0% won.",
                   "prices": {"used": "intraday", "why": "One-minute option trades are stored for this period"},
                   "period": {"asked": {"start": None, "end": None}, "tested": {"start": "2024-01-18", "end": "2024-12-31", "sessions": 240}, "note": "Option trades are stored from 2024-01-18."},
                   "entries": {"sessions_in_period": 240, "sessions_meeting_conditions": 130, "not_evaluable": 0, "moments": 130, "trades": 120,
                               "skipped": [{"reason": "no traded price for the contract at the entry minute", "count": 10, "examples": ["2024-02-01"]}]},
                   "figures": {"trades": 120, "winners": 54, "losers": 66, "win_rate_percent": 45.0, "net_pnl": -3120.0, "average_pnl": -26.0, "average_pnl_interval_95": [-61.2, 9.2],
                               "worst_pnl": -410.0, "max_drawdown_dollars": -5200.0, "max_drawdown_percent": -5.2, "largest_max_loss": 450.0},
                   "notes": ["120 trades is a small sample."],
                   "check": {"agree": True, "method": "Every trade audited against the plan.", "coverage": {"trades": 120, "prices_read_for": 120, "prices": "recorded"}}, "plan": plan}
            self.store[rid] = rec
            return {k_: v for k_, v in rec.items() if k_ != "plan"}
        if name == "get_result":
            rid = args.get("result_id")
            if rid not in self.store:
                return {"error": {"kind": "not_found", "message": f"There is no stored result {rid!r}."}}
            rec = copy.deepcopy(self.store[rid])
            return {**self._brief(rec), "plan": rec.get("plan"), "question": rec.get("question")} if rec["status"] == "withheld" else rec
        if name == "chart_data":
            rec = self.store.get(args.get("result_id"))
            if rec is None:
                return {"error": {"kind": "not_found", "message": "no such result"}}
            if rec["status"] == "withheld":
                return {"error": {"kind": "unconfirmed", "message": "withheld"}}
            if rec["kind"] == "backtest":
                return {"result_id": rec["result_id"], "chart": "lines", "unit": "$", "x": ["2024-01-18", "2024-12-31"], "series": [{"name": "cumulative", "values": [0, -3120.0]}]}
            m = rec["figures"]["measure"]
            return {"result_id": rec["result_id"], "title": rec["reading"], "chart": "bars", "unit": "sessions", "x": ["yes", "no"], "values": [m["k"], m["n"] - m["k"]]}
        if name == "plan_guide":
            return {"topic": "all", "guide": "HOW TO WRITE A PLAN"}
        if name == "describe_data":
            return {"instruments": [{"symbol": "SPY", "daily_bars": {"first": "1993-01-29", "last": "2025-12-12", "sessions": 8282}}]}
        return {"error": {"kind": "unknown_tool", "message": f"There is no tool called {name!r}."}}


# ----------------------------------------------------------------------------- fixtures
@pytest.fixture
def env(tmp_path, monkeypatch):
    from strata.api import db
    from strata.api.settings import set_setting
    from strata.config import get_settings, override_settings
    old = get_settings().data_dir
    override_settings(data_dir=tmp_path)
    db.init_db()
    script = tmp_path / "scripted_llm.json"
    script.write_text(json.dumps({"turns": []}))
    monkeypatch.setenv("STRATA_SCRIPTED_LLM", str(script))
    set_setting("llm.provider", "scripted")
    set_setting("ai.engine", "tools")
    kit = FakeKit()
    agent = TA.ToolAgent(kit=kit)

    class Env:
        pass
    e = Env()
    e.kit, e.agent, e.path, e.tmp = kit, agent, script, tmp_path

    def write(*turns):
        script.write_text(json.dumps({"turns": [{"when": w, "steps": steps} for w, steps in turns]}))
    e.write = write
    e.sid = lambda: db.create_session("t")["id"]
    e.state = lambda sid: db.get_session(sid)["state"]
    e.messages = lambda sid: db.list_messages(sid)
    yield e
    override_settings(data_dir=old)


def call(name, **arguments):
    return {"name": name, "arguments": arguments}


def step(*calls, text=""):
    return {"text": text, "tool_calls": list(calls)}


FINISH = call("finish", result_ids=["$LAST_RESULT"], explanation="On 16 of the 32 sessions that opened below the previous close (50.0%), SPY closed above its open.",
              followups=[{"text": "Try QQQ", "why": "To compare."}])


# ----------------------------------------------------------------------------- answers
def test_a_direct_answer_is_built_from_the_result_record(env):
    sid = env.sid()
    env.write(("how often", [step(call("run_study", plan=SPY_PLAN)), step(FINISH)]))
    out = env.agent.post(sid, "How often does SPY close above its open after a gap down?")
    assert [m["role"] for m in out] == ["user", "assistant"]
    res = out[-1]
    c = res["content"]
    assert res["kind"] == "result" and c["engine"] == "tools"
    a = c["answer"]
    assert a["kind"] == "plan" and a["headline"] == c["text"] == "SPY. On 16 of 32 qualifying sessions (50.0%), the close is above the open."
    assert a["matters"].startswith("On 16 of the 32 sessions"), "every number of the explanation was returned by a tool"
    assert 2 <= len(a["happened"]) <= 4 and a["happened"][0] == "The period runs from 2024-01-02 to 2024-03-28: 61 sessions."
    labels = [n["label"] for n in a["numbers"]]
    assert labels[:3] == ["How often", "Sessions where it happened", "Sessions where it did not"] and len(a["numbers"]) <= 6
    assert a["numbers"][0]["value"] == "50.0%" and a["numbers"][0]["detail"] == "16 of 32 sessions; 95% interval 33.6% to 66.4%"
    rid = c["plan"]["result_id"]
    assert a["numbers"][1]["explore"] == {"kind": "plan_rows", "result_id": rid, "which": "hits"} and a["numbers"][2]["explore"]["which"] == "misses"
    assert a["viz"]["kind"] == "plan_chart" and a["viz"]["result_id"] == rid and a["viz"]["chart"] == "bars" and a["viz"]["values"] == [16, 16]
    assert a["check"] == {"status": "same", "level": "verified", "method": "Calculated twice.", "title": "The two calculations agree",
                          "text": "Calculated twice by independently written code; the two calculations agree."}
    assert a["limits"][0].startswith("Period covered") and a["followups"] == [{"text": "Try QQQ", "why": "To compare."}] and a["withheld"] is False
    p = c["plan"]
    assert p["kind"] == "study" and p["status"] == "confirmed" and p["json"] == SPY_PLAN and [x["path"] for x in p["parts"]] == ["symbol", "period", "where[0]", "measure"]
    assert p["conventions"] and p["reading"].startswith("On SPY")
    assert [t["tool"] for t in c["trace"]] == ["run_study", "finish"] and all(t["ok"] for t in c["trace"])
    assert c["model"] == "scripted:script" and c["usage"]["model_calls"] == 2 and c["usage"]["tool_calls"] == 2 and c["usage"]["cost_usd"] == 0.0
    st = env.state(sid)
    assert st["tools_memory"][-1]["plans"][0]["result_id"] == rid and st["tools_memory"][-1]["user"].startswith("How often") and st.get("tools_progress") is None
    assert ("run_study", {"plan": SPY_PLAN, "question": "How often does SPY close above its open after a gap down?"}) in env.kit.calls


def test_a_question_then_the_answer_and_the_follow_up_sees_the_previous_plan(env, monkeypatch):
    sid = env.sid()
    env.write(("gap down", [step(call("run_study", plan=SPY_PLAN)), step(FINISH)]),  # the first entry whose words the message contains
              ("gap", [step(call("ask_user", question="Do you mean a gap down at the open, or a down close the day before?", options=["Gap down", "Down close"]))]),
              ("now try qqq", [step(call("run_study", plan=QQQ_PLAN)), step(call("finish", result_ids=["$LAST_RESULT"]))]))
    q = env.agent.post(sid, "after a gap, how often does it close higher?")[-1]
    assert q["kind"] == "text" and q["content"]["clarify"] is True and [o["label"] for o in q["content"]["options"]] == ["Gap down", "Down close"]
    assert env.state(sid)["tools_memory"][-1]["asked"] == ["Do you mean a gap down at the open, or a down close the day before?"]
    seen = []
    real = TA.TC.chat
    monkeypatch.setattr(TA.TC, "chat", lambda llm, system, turns, tools, **k: (seen.append(system), real(llm, system, turns, tools, **k))[1])
    assert env.agent.post(sid, "Gap down")[-1]["kind"] == "result"
    assert "You asked: Do you mean a gap down" in seen[0], "the next turn is told what was asked"
    seen.clear()
    r = env.agent.post(sid, "Now try QQQ")[-1]
    assert r["content"]["plan"]["json"]["symbol"] == "QQQ"
    first = env.state(sid)["tools_memory"][-2]["plans"][0]
    assert f"result_id {first['result_id']}" in seen[0] and '"symbol":"SPY"' in seen[0], "the follow-up sees the earlier plan, its result id and headline"


def test_a_proposal_then_yes_by_the_confirm_route_runs_exactly_the_stored_plan(env):
    sid = env.sid()
    env.write(("close above", [step(call("propose_plan", plan=SPY_PLAN, uncertain=["You did not say which gap; I used any gap down."]))]))
    w = env.agent.post(sid, "how often does SPY close above the open after it gaps")[-1]
    c = w["content"]
    assert w["kind"] == "text" and c["text"] == "Here is how I read that. Run it?" and c["plan"]["waiting"] is True and c["plan"]["json"] == SPY_PLAN
    assert c["confirm"]["reasons"] == ["You did not say which gap; I used any gap down."] and c["reading_parts"] == c["plan"]["parts"] and c["plan"]["changed"] == []
    assert env.kit.ran() == [], "nothing runs before the go-ahead"
    pend = env.state(sid)["pending"]
    assert pend["kind"] == "tools_plan" and pend["plan"] == SPY_PLAN and pend["message_id"] == w["id"] and pend["reasons"] == c["confirm"]["reasons"]
    with pytest.raises(ValueError):
        env.agent.confirm(sid, w["id"] + 99)
    n_before = len(env.kit.calls)
    out = env.agent.confirm(sid, w["id"])
    assert [m["kind"] for m in out] == ["result"] and out[0]["content"]["model"] == "none" and out[0]["content"]["usage"]["model_calls"] == 0
    assert env.kit.calls[n_before][0] == "run_study" and env.kit.calls[n_before][1]["plan"] == SPY_PLAN
    assert env.state(sid).get("pending") is None
    from strata.api import db
    assert db.get_message(w["id"])["content"]["plan"]["waiting"] is False and db.get_message(w["id"])["content"]["plan"]["resolved"] == "run"
    assert env.state(sid)["tools_memory"][-1]["plans"][0]["json"] == SPY_PLAN
    with pytest.raises(ValueError):
        env.agent.confirm(sid, w["id"]), "a plan runs once"


def test_yes_typed_runs_the_waiting_plan_and_a_correction_shows_it_again_with_what_changed(env):
    sid = env.sid()
    env.write(("close above", [step(call("propose_plan", plan=SPY_PLAN))]),
              ("use qqq", [step(call("run_study", plan=QQQ_PLAN))]),
              ("yes", [step(call("run_waiting_plan")), step(call("finish", result_ids=["$LAST_RESULT"]))]))
    w1 = env.agent.post(sid, "how often does SPY close above the open after a gap down")[-1]
    w2 = env.agent.post(sid, "use QQQ instead")[-1]
    assert env.kit.ran() == [], "a run asked for while a plan waits does not run: it becomes the new waiting plan"
    c = w2["content"]
    assert c["plan"]["waiting"] is True and c["plan"]["json"]["symbol"] == "QQQ" and c["plan"]["changed"] == ["symbol"], "the full reading again, the changed part marked"
    assert any("does not confirm the others" in r for r in c["confirm"]["reasons"])
    from strata.api import db
    assert db.get_message(w1["id"])["content"]["plan"]["resolved"] == "replaced" and env.state(sid)["pending"]["message_id"] == w2["id"]
    out = env.agent.post(sid, "yes")
    assert env.kit.ran() == ["QQQ"] and out[-1]["kind"] == "result" and out[-1]["content"]["plan"]["json"] == QQQ_PLAN
    assert env.state(sid).get("pending") is None and db.get_message(w2["id"])["content"]["plan"]["resolved"] == "run"


def test_run_waiting_plan_with_nothing_waiting_is_told_so(env):
    sid = env.sid()
    env.write(("go", [step(call("run_waiting_plan")), step(text="Nothing is waiting.")]))
    out = env.agent.post(sid, "go")
    assert out[-1]["content"]["text"] == "Nothing is waiting." and out[-1]["content"]["trace"][0] == {**out[-1]["content"]["trace"][0], "tool": "run_waiting_plan", "ok": False}


def test_review_mode_shows_every_plan_first(env):
    from strata.api import db
    sid = env.sid()
    db.update_session(sid, state={"exec_mode": "review"})
    env.write(("close above", [step(call("run_study", plan=SPY_PLAN))]))
    w = env.agent.post(sid, "how often does SPY close above the open")[-1]
    assert env.kit.ran() == [] and w["content"]["plan"]["waiting"] is True and "Review mode is on: every plan is shown before it runs." in w["content"]["confirm"]["reasons"]
    assert env.agent.confirm(sid, w["id"])[-1]["kind"] == "result" and env.kit.ran() == ["SPY"]


def test_a_decline_and_a_discard(env):
    sid = env.sid()
    env.write(("bitcoin", [step(call("decline", reason="Bitcoin prices are not stored", possible="SPY, QQQ and IWM can be studied."))]),
              ("close above", [step(call("propose_plan", plan=SPY_PLAN))]))
    d = env.agent.post(sid, "how often does bitcoin rise on Mondays")[-1]
    assert d["kind"] == "text" and d["content"]["declined"] is True and d["content"]["text"] == "Bitcoin prices are not stored. SPY, QQQ and IWM can be studied."
    w = env.agent.post(sid, "how often does SPY close above the open")[-1]
    out = env.agent.discard(sid, w["id"])
    assert out[0]["content"]["text"].startswith("Discarded") and env.state(sid).get("pending") is None and env.kit.ran() == []
    with pytest.raises(ValueError):
        env.agent.confirm(sid, w["id"])


def test_a_decline_keeps_only_sentences_with_returned_numbers(env):
    sid = env.sid()
    env.write(("options", [step(call("decline", reason="Option prices during the day are stored only from 2019-05-01. Earlier ones are not stored."))]))
    d = env.agent.post(sid, "test options in 2015")[-1]
    assert d["content"]["text"] == "Earlier ones are not stored." and any(t["tool"] == "number_check" for t in d["content"]["trace"])


def test_a_withheld_result_gives_no_figure(env):
    sid = env.sid()
    env.write(("iwm", [step(call("run_study", plan=IWM_PLAN)), step(call("finish", result_ids=["$LAST_RESULT"], explanation="IWM closed higher on 5 of 9 sessions, 55.6%."))]))
    c = env.agent.post(sid, "how often does IWM close above the open")[-1]["content"]
    a = c["answer"]
    assert a["withheld"] is True and a["numbers"] == [] and a["viz"] is None and a["check"]["status"] == "differs" and a["headline"].startswith("Withheld")
    assert c["plan"]["status"] == "withheld" and "do not agree" in a["happened"][0] and a["happened"][1] == "The first difference is in another part of the result: outcome."
    assert a["matters"] is None, "the figures of a withheld result are not tool results the explanation may repeat"


def test_an_invalid_plan_is_corrected_by_the_model_on_the_second_try(env):
    sid = env.sid()
    env.write(("close above", [step(call("run_study", plan=BAD_PLAN)), step(call("run_study", plan=SPY_PLAN)), step(call("finish", result_ids=["$LAST_RESULT"]))]))
    c = env.agent.post(sid, "how often does SPY close above the open")[-1]["content"]
    # the model had not read the guide: it is handed the guide for that kind of plan with the problems of its first plan
    assert [(t["tool"], t["ok"]) for t in c["trace"]] == [("run_study", False), ("plan_guide", True), ("run_study", True), ("finish", True)]
    assert "invalid" not in c["trace"][0]["summary"] or "not written correctly" in c["trace"][0]["summary"]
    assert env.kit.ran() == ["SPY", "SPY"] and c["plan"]["json"] == SPY_PLAN
    assert [n for n, a in env.kit.calls if n == "plan_guide"] == ["plan_guide"] and [a for n, a in env.kit.calls if n == "plan_guide"] == [{"topic": "study"}]


def test_a_model_that_read_the_guide_is_not_handed_it_again(env):
    sid = env.sid()
    env.write(("close above", [step(call("plan_guide", topic="study")), step(call("run_study", plan=BAD_PLAN)), step(call("run_study", plan=SPY_PLAN)),
                               step(call("finish", result_ids=["$LAST_RESULT"]))]))
    c = env.agent.post(sid, "how often does SPY close above the open")[-1]["content"]
    assert [t["tool"] for t in c["trace"]] == ["plan_guide", "run_study", "run_study", "finish"]
    assert len([n for n, a in env.kit.calls if n == "plan_guide"]) == 1


def test_a_model_that_cannot_write_a_usable_plan_is_stopped_and_the_user_is_told_it_was_the_model(env):
    sid = env.sid()
    env.write(("close above", [step(call("run_study", plan=BAD_PLAN))] * 6))
    out = env.agent.post(sid, "how often does SPY close above the open")
    e = out[-1]
    assert e["kind"] == "error" and "wrote 4 plans" in e["content"]["text"] and "limit of the model" in e["content"]["text"] and "measure:" in e["content"]["text"]
    assert "Nothing was guessed" in e["content"]["text"] and env.kit.store == {} and e["content"]["usage"]["model_calls"] == 4
    assert ".." not in e["content"]["text"]


def test_a_decline_after_plans_that_could_not_be_used_says_so(env):
    sid = env.sid()
    env.write(("close above", [step(call("run_study", plan=BAD_PLAN)), step(call("propose_plan", plan=BAD_PLAN)), step(call("decline", reason="The plan cannot be written."))]))
    d = env.agent.post(sid, "how often does SPY close above the open")[-1]["content"]
    assert d["declined"] is True and d["invalid_plans"] == 2 and "Before declining, the model wrote 2 plans that could not be used as written" in d["text"]
    env.write(("premarket", [step(call("decline", reason="Premarket prices are not stored."))]))
    d = env.agent.post(sid, "what does SPY do in the premarket")[-1]["content"]
    assert d["declined"] is True and "invalid_plans" not in d and "Before declining" not in d["text"]


def test_a_run_that_stops_without_finish_still_gives_the_result_without_explanation(env):
    sid = env.sid()
    env.write(("close above", [step(call("run_study", plan=SPY_PLAN)), step(text="SPY closed higher 99% of the time.")]))
    c = env.agent.post(sid, "how often does SPY close above the open")[-1]["content"]
    assert c["answer"]["matters"] is None and c["answer"]["headline"].startswith("SPY. On 16 of 32") and "99%" not in json.dumps(c["answer"])


# ----------------------------------------------------------------------------- what the model may not do
def test_an_invented_number_in_the_explanation_is_dropped(env):
    sid = env.sid()
    env.write(("close above", [step(call("run_study", plan=SPY_PLAN)),
                               step(call("finish", result_ids=["$LAST_RESULT"], explanation="SPY closed higher on 61.5% of those sessions, from 2019-05-01."))]))
    c = env.agent.post(sid, "how often does SPY close above the open")[-1]["content"]
    assert c["answer"]["matters"] is None and c["answer"]["numbers"], "the answer stands; only the explanation goes"
    nc = [t for t in c["trace"] if t["tool"] == "number_check"]
    assert nc and "61.5%" in nc[0]["summary"] and not nc[0]["ok"]


def test_an_invented_number_in_a_plain_reply_becomes_an_error(env):
    sid = env.sid()
    env.write(("history", [step(text="SPY rises on 53.6% of all days since 1993.")]), ("hello", [step(text="Hello. Ask me about SPY, QQQ or IWM.")]))
    e = env.agent.post(sid, "what is SPY's history like")[-1]
    assert e["kind"] == "error" and "53.6%" in e["content"]["text"] and "SPY rises" not in e["content"]["text"]
    ok = env.agent.post(sid, "hello")[-1]
    assert ok["kind"] == "text" and ok["content"] == {**ok["content"], "engine": "tools", "text": "Hello. Ask me about SPY, QQQ or IWM."}


def test_a_plain_reply_may_repeat_what_a_tool_returned_or_the_user_wrote(env):
    sid = env.sid()
    env.write(("since when", [step(call("describe_data")), step(text="SPY daily bars are stored from 1993-01-29 to 2025-12-12 (8,282 sessions); you asked about 2% moves.")]))
    r = env.agent.post(sid, "since when is SPY stored, for 2% moves?")[-1]
    assert r["kind"] == "text" and "8,282" in r["content"]["text"]


def test_the_loop_limit_and_three_unusable_calls_end_the_turn_with_an_error(env):
    from strata.api.settings import set_setting
    sid = env.sid()
    set_setting("llm.agent.max_model_calls", 3)
    env.write(("loop", [step(call("describe_data"))] * 10))
    e = env.agent.post(sid, "loop")[-1]
    assert e["kind"] == "error" and "more than 3 model calls" in e["content"]["text"] and "Nothing was guessed" in e["content"]["text"]
    set_setting("llm.agent.max_model_calls", 12)
    env.write(("garbled", [step(call("run_study", _unparsed="{plan: ")), step(call("no_such_tool")), step(call("plan_guide", _value=[1]))]))
    e = env.agent.post(sid, "garbled")[-1]
    assert e["kind"] == "error" and "three tool calls in a row" in e["content"]["text"] and [t["ok"] for t in e["content"]["trace"]] == [False, False, False]
    env.write(("recover", [step(call("run_study", _unparsed="{")), step(call("run_study", plan=SPY_PLAN)), step(call("finish", result_ids=["$LAST_RESULT"]))]))
    assert env.agent.post(sid, "recover")[-1]["kind"] == "result", "an unusable call is answered with what was wrong, and the loop goes on"


def test_an_empty_reply_is_said_to_the_model_once_and_a_second_one_ends_the_turn(env):
    """A small local model sometimes sends back nothing at all. It is told so once; the turn is not given up on one slip, and
    it is not kept alive on a second."""
    sid = env.sid()
    env.write(("how often", [step(), step(call("run_study", plan=SPY_PLAN)), step(FINISH)]))
    res = env.agent.post(sid, "How often does SPY close above its open after a gap down?")[-1]
    assert res["kind"] == "result" and res["content"]["usage"]["model_calls"] == 3
    assert [(t["tool"], t["ok"]) for t in res["content"]["trace"]] == [("(empty reply)", False), ("run_study", True), ("finish", True)]
    env.write(("twice", [step(), step()]))
    e = env.agent.post(sid, "twice")[-1]
    assert e["kind"] == "error" and "The model returned an empty reply. Nothing was guessed." in e["content"]["text"] and e["content"]["usage"]["model_calls"] == 2
    # the note is the loop's, not the user's: what is remembered of the message is what the user wrote
    assert env.state(sid)["tools_memory"][0]["user"].startswith("How often")


def test_the_tool_call_limit_keeps_a_result_already_calculated(env):
    from strata.api.settings import set_setting
    sid = env.sid()
    set_setting("llm.agent.max_tool_calls", 2)
    env.write(("close above", [step(call("run_study", plan=SPY_PLAN)), step(call("plan_guide"), call("describe_data"))]))
    out = env.agent.post(sid, "how often does SPY close above the open")
    assert [m["kind"] for m in out] == ["text", "result", "error"] and "more than 2 tool calls" in out[-1]["content"]["text"]
    assert "stands as shown" in out[-1]["content"]["text"]


def test_a_long_tool_result_is_cut_for_the_model_but_kept_whole(env, monkeypatch):
    big = {"rows": ["x" * 100] * 500}
    monkeypatch.setattr(env.kit, "call", lambda name, args=None: big if name == "describe_data" else FakeKit.call(env.kit, name, args))
    seen = []
    real = TA.TC.chat
    monkeypatch.setattr(TA.TC, "chat", lambda llm, system, turns, tools, **k: (seen.append(copy.deepcopy(turns)), real(llm, system, turns, tools, **k))[1])
    env.write(("big", [step(call("describe_data")), step(text="Done.")]))
    env.agent.post(env.sid(), "big")
    tool_turn = [t for t in seen[-1] if t["role"] == "tool"][0]
    assert len(tool_turn["content"]) < TA.RESULT_CHARS + 200 and "cut here" in tool_turn["content"]


def test_a_hosted_model_with_no_spending_limit_gives_the_error_message(env, monkeypatch):
    from strata.api.settings import set_setting
    sid = env.sid()
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-not-a-real-key-000")
    set_setting("llm.provider", "anthropic")
    set_setting("llm.spend_limit_usd", 0)
    e = env.agent.post(sid, "how often does SPY close above the open")[-1]
    assert e["kind"] == "error" and "no spending limit is set" in e["content"]["text"] and "Settings" in e["content"]["text"] and env.kit.calls == []


def test_no_usable_model_says_how_to_set_one_up(env, monkeypatch):
    from strata.api.settings import set_setting
    set_setting("llm.provider", "offline")
    e = env.agent.post(env.sid(), "how often does SPY close above the open")[-1]
    assert e["kind"] == "error" and "Settings" in e["content"]["text"] and "built-in rules" in e["content"]["text"]


# ----------------------------------------------------------------------------- import, edit, engine
def test_import_a_valid_and_an_invalid_plan(env):
    sid = env.sid()
    out = env.agent.import_plan(sid, json.dumps(SPY_PLAN))
    w = out[-1]["content"]
    assert out[0]["role"] == "user" and w["plan"]["waiting"] is True and w["plan"]["source"] == "imported" and w["plan"]["json"] == SPY_PLAN and env.kit.ran() == []
    assert env.state(sid)["pending"]["message_id"] == out[-1]["id"]
    bad = env.agent.import_plan(sid, BAD_PLAN)[-1]
    assert bad["kind"] == "error" and bad["content"]["problems"] == [{"path": "measure", "message": "`measure` is required here."}] and "measure: `measure` is required" in bad["content"]["text"]
    assert env.state(sid)["pending"]["message_id"] == out[-1]["id"], "an invalid import leaves the waiting plan alone"


def test_plan_edit_rewrites_one_part_and_nothing_runs_until_confirmed(env, monkeypatch):
    sid = env.sid()
    env.write(("close above", [step(call("run_study", plan=SPY_PLAN)), step(call("finish", result_ids=["$LAST_RESULT"]))]),
              ("qqq", [step(call("run_study", plan=QQQ_PLAN))]))
    res = env.agent.post(sid, "how often does SPY close above the open after a gap down")[-1]
    seen = []
    real = TA.TC.chat
    monkeypatch.setattr(TA.TC, "chat", lambda llm, system, turns, tools, **k: (seen.append(copy.deepcopy(turns)), real(llm, system, turns, tools, **k))[1])
    out = env.agent.post(sid, "QQQ", plan_edit={"path": "symbol", "old_text": "SPY", "message_id": res["id"]})
    assert out[0]["content"]["plan_edit"]["path"] == "symbol"
    said = seen[0][0]["content"]
    assert 'rewrote the part "SPY" (symbol) as: "QQQ"' in said and '"symbol":"SPY"' in said
    w = out[-1]["content"]
    assert w["plan"]["waiting"] is True and w["plan"]["changed"] == ["symbol"] and env.kit.ran() == ["SPY"], "the edited plan waits"
    with pytest.raises(LookupError):
        env.agent.post(sid, "x", plan_edit={"path": "symbol", "old_text": "SPY", "message_id": 999999})
    with pytest.raises(ValueError):
        env.agent.post(sid, "x", plan_edit={"path": "where[7]", "old_text": "?", "message_id": res["id"]})


def test_the_engine_setting_and_the_hook_in_the_old_agent(env, monkeypatch):
    from strata.ai import llm as L
    from strata.ai.agent import Agent
    from strata.api.settings import set_setting
    for choice, model, want in (("rules", L.Scripted("x"), "rules"), ("tools", None, "tools"), ("auto", None, "rules"), ("auto", L.Scripted("x"), "tools")):
        set_setting("ai.engine", choice)
        assert TA.engine(lambda m=model: (m, None)) == want, (choice, model)

    class Fake:  # a test double of the old path's model, not an adapter: it is never given tools
        provider, model, name = "ollama", "m", "ollama:m"
    assert TA.engine(lambda: (Fake(), None)) == "rules"
    set_setting("ai.engine", "tools")
    env.write(("close above", [step(call("run_study", plan=SPY_PLAN)), step(call("finish", result_ids=["$LAST_RESULT"]))]))
    monkeypatch.setattr(TA, "toolkit", lambda store=None: env.kit)
    ag = Agent(None, None, llm_factory=L.active)
    sid = env.sid()
    assert ag.post(sid, "how often does SPY close above the open")[-1]["content"]["engine"] == "tools"


def test_a_plan_that_waits_when_the_engine_is_switched_to_the_rules(env, monkeypatch):
    """The tool agent showed a plan; the user then set the answer engine to the built-in rules. A message that only agrees
    runs exactly the stored plan (no model is asked); any other message is read by the rules, and the plan stops waiting."""
    from strata.ai import llm as L
    from strata.ai.agent import Agent
    from strata.api.settings import set_setting
    monkeypatch.setattr(TA, "toolkit", lambda store=None: env.kit)
    ag = Agent(None, None, llm_factory=L.active)
    for reply, ran, resolved in (("yes, run it", ["SPY"], "run"), ("what is delta?", [], "set_aside")):
        env.kit.calls.clear()
        set_setting("ai.engine", "tools")
        env.write(("close above", [step(call("propose_plan", plan=SPY_PLAN, uncertain=["which open"]))]))
        sid = env.sid()
        shown = ag.post(sid, "how often does SPY close above the open")[-1]
        assert shown["content"]["plan"]["waiting"] is True and env.state(sid)["pending"]["kind"] == "tools_plan"
        set_setting("ai.engine", "rules")
        env.write()  # no model step is scripted: a model call would fail the test
        out = ag.post(sid, reply)
        assert env.kit.ran() == ran
        assert (env.state(sid).get("pending") or {}).get("kind") != "tools_plan"
        card = next(m for m in env.messages(sid) if m["id"] == shown["id"])["content"]["plan"]
        assert card["waiting"] is False and card["resolved"] == resolved
        if ran:
            assert out[-1]["kind"] == "result" and out[-1]["content"]["engine"] == "tools" and "16 of 32" in out[-1]["content"]["answer"]["headline"]
        else:
            assert all((m["content"] or {}).get("engine") != "tools" for m in out if m["role"] == "assistant")
            with pytest.raises(ValueError):
                env.agent.confirm(sid, shown["id"])  # its Run button no longer runs it


# ----------------------------------------------------------------------------- the scripted model and the provider layer
def test_the_scripted_model(env):
    from strata.ai import llm as L
    from strata.ai import toolchat as TC
    m = L.active()
    assert isinstance(m, L.Scripted) and TC.supports_tools(m)
    env.write(("hello", [step(call("get_result", result_id="$LAST_RESULT"), text="a")]))
    r = TC.chat(m, "s", [{"role": "user", "content": "HELLO there"}], [])
    assert r.text == "a" and r.tool_calls[0]["arguments"] == {"result_id": "$LAST_RESULT"}, "no run yet: nothing to put in"
    turns = [{"role": "user", "content": "hello"}, {"role": "assistant", "content": "", "tool_calls": []},
             {"role": "tool", "name": "run_study", "id": "1", "content": '{"result_id":"0123456789ab","x":1}'}]
    assert TC.chat(m, "s", turns, []).text == "(the script has no further step)"
    env.write(("hello", [step(), step(call("chart_data", result_id="$LAST_RESULT"))]))
    assert TC.chat(m, "s", turns, []).tool_calls[0]["arguments"] == {"result_id": "0123456789ab"}, "the file is read afresh; the step is the number of assistant turns"
    assert TC.chat(m, "s", [{"role": "user", "content": "other"}], []).text == "(no script for this message)"
    with pytest.raises(L.LLMError):
        m.text("s", [])
    import os
    old = os.environ.pop("STRATA_SCRIPTED_LLM")
    try:
        with pytest.raises(L.LLMError, match="tests only"):
            L.build("scripted")
    finally:
        os.environ["STRATA_SCRIPTED_LLM"] = old


def test_a_local_model_without_the_tools_capability_is_not_given_tools(monkeypatch):
    import httpx

    from strata.ai import llm as L
    from strata.ai import toolchat as TC
    asked = []

    class R:
        status_code = 200

        def __init__(self, caps):
            self.caps = caps

        def json(self):
            return {"capabilities": self.caps}
    caps = {"qwen3:8b": ["completion", "tools"], "gemma3:12b": ["completion", "vision"]}
    monkeypatch.setattr(httpx, "post", lambda url, json=None, timeout=None: (asked.append(json["model"]), R(caps[json["model"]]))[1])
    TC._TOOL_CAPABLE.clear()
    assert TC.supports_tools(L.Ollama("http://127.0.0.1:11434", "qwen3:8b")) is True
    assert TC.supports_tools(L.Ollama("http://127.0.0.1:11434", "gemma3:12b")) is False
    assert TC.supports_tools(L.Ollama("http://127.0.0.1:11434", "qwen3:8b")) is True and asked == ["qwen3:8b", "gemma3:12b"], "asked once per model"

    def down(*a, **k):
        raise httpx.ConnectError("refused")
    monkeypatch.setattr(httpx, "post", down)
    assert TC.supports_tools(L.Ollama("http://127.0.0.1:11434", "other")) is False and ("http://127.0.0.1:11434", "other") not in TC._TOOL_CAPABLE
    TC._TOOL_CAPABLE.clear()


def test_a_local_reasoning_model_that_returns_nothing_is_asked_once_more_with_its_reasoning_on(monkeypatch):
    """Seen with qwen3:8b: told not to reason, it wrote a few hundred tokens after a long tool result and the server
    returned an empty message. The same request with reasoning on is answered. Once only, and only for nothing at all."""
    from strata.ai import llm as L
    from strata.ai import toolchat as TC
    tools = [{"name": "run_study", "description": "d", "parameters": {"type": "object"}}]
    turns = [{"role": "user", "content": "u"}]
    sent: list = []

    def server(replies):
        it = iter(replies)

        def http(method, url, headers=None, body=None, **kw):
            sent.append({"think": body.get("think"), "tools": bool(body.get("tools"))})
            return next(it)
        return http
    empty = {"message": {"content": ""}, "prompt_eval_count": 9000, "eval_count": 270, "done_reason": "stop"}
    call = {"message": {"content": "", "thinking": "so...", "tool_calls": [{"function": {"name": "run_study", "arguments": {"plan": {}}}}]}, "prompt_eval_count": 9000, "eval_count": 700, "done_reason": "stop"}
    monkeypatch.setattr(L, "record_usage", lambda llm, i, o: setattr(llm, "last_usage", {"input_tokens": int(i or 0), "output_tokens": int(o or 0)}))

    m = L.Ollama("http://127.0.0.1:11434", "qwen3:8b")
    monkeypatch.setattr(L, "_http", server([empty, call]))
    r = TC.chat(m, "s", turns, tools)
    assert [x["think"] for x in sent] == [False, True] and r.tool_calls[0]["name"] == "run_study" and r.again
    assert r.usage == {"input_tokens": 18000, "output_tokens": 970}, "both requests are counted"

    sent.clear()
    monkeypatch.setattr(L, "_http", server([empty, empty]))
    r = TC.chat(m, "s", turns, tools)
    assert len(sent) == 2 and not r.tool_calls and r.text == "" and r.again, "a second empty reply is returned as it is: the agent says so"

    for name, reply, why in (("a reply with words", {**empty, "message": {"content": "Which close?"}}, "words are an answer"),
                             ("a reply cut off", {**empty, "done_reason": "length"}, "a reply that ran out of room is another problem"),
                             ("a tool call", call, "nothing to repeat")):
        sent.clear()
        monkeypatch.setattr(L, "_http", server([reply]))
        r = TC.chat(m, "s", turns, tools)
        assert len(sent) == 1 and not r.again, (name, why)

    sent.clear()
    monkeypatch.setattr(L, "_http", server([empty]))
    r = TC.chat(L.Ollama("http://127.0.0.1:11434", "granite3.3:8b"), "s", turns, tools)
    assert len(sent) == 1 and sent[0]["think"] is None and not r.again, "a model with no reasoning switch is not asked twice"

    sent.clear()
    m.think = True
    monkeypatch.setattr(L, "_http", server([empty]))
    assert not TC.chat(m, "s", turns, tools).again and len(sent) == 1, "already reasoning: nothing else to try"


def test_timeouts_and_anthropic_usage(env, monkeypatch):
    from types import SimpleNamespace

    from strata.ai import llm as L
    from strata.ai import toolchat as TC
    from strata.api.settings import set_setting
    assert L._timeout(180) == 180 and L._timeout(90) == 90, "with the setting unset each provider keeps its coded default"
    set_setting("llm.timeout_seconds", 45)
    assert L._timeout(180) == 45
    set_setting("llm.timeout_seconds", 0)
    a = L.Anthropic("sk-ant-test-000000", "claude-opus-5-5")
    resp = SimpleNamespace(usage=SimpleNamespace(input_tokens=10, cache_read_input_tokens=3000, cache_creation_input_tokens=200, output_tokens=7), stop_reason="end_turn",
                           content=[SimpleNamespace(type="text", text="hi")])
    assert a._text_of(resp) == "hi" and a.last_usage == {"input_tokens": 3210, "output_tokens": 7}
    sent = {}

    class Msgs:
        def create(self, **kw):
            sent.update(kw)
            return SimpleNamespace(usage=resp.usage, stop_reason="end_turn", content=[])
    a.client = SimpleNamespace(messages=Msgs())
    TC.chat(a, "s", [{"role": "user", "content": "u"}], [{"name": "t", "description": "d", "parameters": {"type": "object"}}])
    assert sent["timeout"] == TC.chat_timeout(a) == 180.0 and a.last_usage["input_tokens"] == 3210


# ----------------------------------------------------------------------------- the number check, hard
def allowed(*objs, user: str = "") -> TA.Allowed:
    a = TA.Allowed()
    a.add_text(user)
    for o in objs:
        a.add(o)
    return a


REC = {"percent": 54.166666666666664, "k": 1254, "n": 2315, "mean": -0.3125, "pnl": -3120.0, "p_value": 0.0412, "median_time": "10:30", "first": "2024-01-02",
       "headline": "SPY. On 1,254 of 2,315 sessions (54.2%), the close is above the open.", "interval": [33.63, 66.37], "share_positive": 0.4918}


@pytest.mark.parametrize("text", [
    "SPY closed higher on 1,254 of 2,315 sessions, 54.2% of them.",
    "That is 54.17%, or about 54%.", "54.1667 percent", "The average change was -0.31%.", "It fell 0.31% on average.", "−0.3125",
    "The loss was -$3,120.", "A loss of $3,120.00.", "$-3,120", "p = 0.041", "The median time is 10:30.", "around 10:30 am", "The period starts on 2024-01-02.",
    "It starts January 2, 2024.", "from 2 January 2024", "In January 2024", "since 2024", "The interval runs from 33.6% to 66.4%.", "Two calculations agree on 3 conditions.",
    "on 1/2/2024", "The 2 calculations, the 12 checks.", "You asked about 2% moves and a 30-minute window.", "+54.2%",
])
def test_numbers_that_were_returned_pass(text):
    a = allowed(REC, user="how often does it move 2% in a 30-minute window?")
    assert TA.unsupported(text, a) == [], text


@pytest.mark.parametrize("text,bad", [
    ("SPY closed higher on 55% of sessions.", "55%"), ("in the first 5 minutes", "5"), ("54.3% of sessions", "54.3%"), ("1,255 sessions", "1,255"), ("1,250 of them", "1,250"),
    ("The average change was +0.31%.", "+0.31%"), ("a gain of $3,120", None), ("It rose 0.32%.", "0.32%"), ("The median time is 10:35.", "10:35"),
    ("It starts on 2024-01-03.", "2024-01-03"), ("since 2019", "2019"), ("In March 2024", "March 2024"), ("about 1.2k sessions", "1.2k"), ("fifty-four percent", "fifty"),
    ("seven percent of days", "seven percent"), ("3 times as likely", "3"), ("2x more often", "2x"), ("13 sessions", "13"), ("7 sessions met it", "7"),
    ("p < 0.001", "0.001"), ("at 3 pm", "3 pm"), ("on 4/5/2024", "4/5/2024"), ("the 95th day", None), ("worst drawdown 18.4%", "18.4%"),
])
def test_invented_numbers_are_caught(text, bad):
    a = allowed(REC)
    found = TA.unsupported(text, a)
    if bad is None:  # a number glued to a word is not a figure ("95th", "0DTE"), and "gain of $3,120" matches the size of -3120
        assert found == [] or text == "a gain of $3,120", (text, found)
    else:
        assert found and bad in " ".join(found), (text, found)


def test_signs_rounding_and_separators():
    a = allowed({"v": -0.31, "w": 25.449, "x": 1254, "y": 0.5, "z": 3.0})
    assert TA.unsupported("-0.31", a) == [] and TA.unsupported("+0.31", a) == ["+0.31"], "an explicit sign must be the sign returned"
    assert TA.unsupported("25.4", a) == [] and TA.unsupported("25.45", a) == [] and TA.unsupported("25", a) == [] and TA.unsupported("25.5", a) == ["25.5"]
    assert TA.unsupported("1254", a) == [] and TA.unsupported("1,254.0", a) == [] and TA.unsupported("1,254.5", a) == ["1,254.5"]
    assert TA.unsupported("0.50", a) == [] and TA.unsupported(".5", a) == [] and TA.unsupported("3.00", a) == []
    assert TA.unsupported("SPY 0DTE calls, the 1st and 2nd sessions, Q3", a) == [], "numbers inside words are not figures"
    assert TA.unsupported("from 2020-2024", allowed({"years": "2020 to 2024"})) == []
    assert TA.unsupported("from 2020-2024", allowed({})) == ["2020", "2024"]
    assert TA.unsupported("result 1a2b3c4d5e6f", allowed({})) == []
    assert TA.unsupported("one-third of days", allowed({})) == [], "a fraction in words is not a number this check sees"


def test_the_progress_line_and_a_local_model_through_the_loop(env, monkeypatch):
    """The Ollama adapter end to end through the loop (its HTTP replaced): think off for qwen3, the tools sent on every request,
    usage recorded per call with the purpose "agent", and a local model's cost reported as nothing."""
    from strata.ai import llm as L
    from strata.ai import toolchat as TC
    from strata.api import db
    from strata.api.settings import set_setting
    set_setting("llm.provider", "ollama")
    set_setting("llm.model.ollama", "qwen3:8b")
    TC._TOOL_CAPABLE[("http://127.0.0.1:11434", "qwen3:8b")] = True
    sid = env.sid()
    bodies, progress = [], []
    replies = [{"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "run_study", "arguments": {"plan": SPY_PLAN}}}]}, "prompt_eval_count": 900, "eval_count": 40},
               {"message": {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "finish", "arguments": '{"result_ids": ["x"]}'}}]}, "prompt_eval_count": 1500, "eval_count": 30}]
    monkeypatch.setattr(L, "_http", lambda method, url, **k: (bodies.append(k["body"]), replies.pop(0))[1])
    real = env.kit.call
    monkeypatch.setattr(env.kit, "call", lambda name, args=None: (progress.append(env.state(sid).get("tools_progress")), real(name, args))[1])
    try:
        c = env.agent.post(sid, "how often does SPY close above the open")[-1]["content"]
    finally:
        TC._TOOL_CAPABLE.clear()
    assert c["answer"]["headline"].startswith("SPY. On 16 of 32") and c["model"] == "ollama:qwen3:8b", "finish named no known result: the run of this turn is the answer"
    # V12: the batch tool (run_backtests) is not offered to this agent, which keeps one plan waiting for a go-ahead
    assert all(b["think"] is False and len(b["tools"]) == len(TK.TOOLS) - len(TA.NOT_OFFERED) + len(TA.APP_TOOLS) for b in bodies)
    assert all("run_backtests" not in json.dumps(b["tools"]) for b in bodies)
    assert c["usage"] == {**c["usage"], "input_tokens": 2400, "output_tokens": 70, "cost_usd": 0.0, "model_calls": 2}
    rows = db.usage_summary()["rows"]
    assert rows and {r["purpose"] for r in rows} == {"agent"} and rows[0]["calls"] == 2
    assert progress[0]["step"] == "running run_study" and progress[0]["at"], "the progress line is stored while the loop runs"
    assert env.state(sid).get("tools_progress") is None


def test_a_backtest_answer_and_two_results_in_one_message(env):
    bt = {"kind": "backtest", "symbol": "SPY", "legs": "a call"}
    sid = env.sid()
    env.write(("calls", [step(call("run_backtest", plan=bt)), step(call("finish", result_ids=["$LAST_RESULT"], explanation="It lost $3,120 over 120 trades."))]),
              ("both", [step(call("run_backtest", plan=bt), call("run_study", plan=SPY_PLAN)), step(call("finish", result_ids=[]))]))
    c = env.agent.post(sid, "buy SPY calls at 10")[-1]["content"]
    a = c["answer"]
    assert a["matters"] == "It lost $3,120 over 120 trades." and a["headline"].startswith("SPY, 2024-01-18 to 2024-12-31")
    assert [n["label"] for n in a["numbers"]] == ["Trades", "Net profit or loss", "Winning trades", "Average per trade", "Worst trade", "Largest drawdown"]
    assert a["numbers"][1]["value"] == "-$3,120.00" and a["numbers"][0]["explore"] == {"kind": "plan_trades", "result_id": c["plan"]["result_id"], "which": "all"}
    assert a["numbers"][2]["explore"]["which"] == "winners" and a["numbers"][4]["explore"]["which"] == "losers"
    assert a["happened"][0] == "Tested from 2024-01-18 to 2024-12-31: 240 sessions. Option trades are stored from 2024-01-18."
    assert a["happened"][1] == "130 of 240 sessions met the entry conditions; 120 trades were opened." and a["happened"][2].startswith("10 entries were not taken")
    assert a["viz"]["chart"] == "lines" and c["plan"]["kind"] == "backtest" and c["plan"]["parts"] == [{"path": "symbol", "role": "instrument", "text": "SPY"}]
    both = env.agent.post(sid, "both")[-1]["content"]
    assert len(both["plans"]) == 2 and both["plan"] == both["plans"][0] and {p["kind"] for p in both["plans"]} == {"backtest", "study"}
    assert len(both["answer"]["numbers"]) <= 6 and [n["label"].split(":")[0] for n in both["answer"]["numbers"]] == ["Result 1"] * 3 + ["Result 2"] * 3
    # each result's own check, not the first one's for both: a backtest is not "calculated twice"
    ch = both["answer"]["check"]
    assert ch["status"] == "same" and ch["title"] == "Each result passed its own checks"
    assert [(p["label"], p["title"]) for p in ch["parts"]] == [("Result 1", "All checks passed"), ("Result 2", "The two calculations agree")]
    assert ch["parts"][0]["text"] == TA._check(env.kit.store[both["plans"][0]["result_id"]])["text"] and "Calculated twice" not in ch["parts"][0]["text"]
    assert ch["text"] == f'Result 1: {ch["parts"][0]["text"]} Result 2: {ch["parts"][1]["text"]}'


def test_granite_gets_its_tool_line_and_every_request_offers_the_tools(monkeypatch):
    from strata.ai import llm as L
    from strata.ai import toolchat as TC
    sent = []
    monkeypatch.setattr(L, "_http", lambda method, url, **k: (sent.append(k["body"]), {"message": {"content": "hi"}, "prompt_eval_count": 1, "eval_count": 1})[1])
    monkeypatch.setattr(L, "record_usage", lambda llm, a, b: setattr(llm, "last_usage", {"input_tokens": a, "output_tokens": b}))
    tools = [{"name": "t", "description": "d", "parameters": {"type": "object"}}]
    TC.chat(L.Ollama("http://127.0.0.1:11434", "granite3.3:8b", context_tokens=4096), "Be brief.", [{"role": "user", "content": "u"}], tools)
    TC.chat(L.Ollama("http://127.0.0.1:11434", "qwen3:8b", context_tokens=4096), "Be brief.", [{"role": "user", "content": "u"}], tools)
    assert sent[0]["messages"][0]["content"].endswith(TC.GRANITE_TOOL_LINE) and "think" not in sent[0]
    assert sent[1]["messages"][0]["content"] == "Be brief." and sent[1]["think"] is False and all(b["tools"][0]["function"]["name"] == "t" for b in sent)


def test_a_lookup_keeps_its_arguments_and_the_start_of_what_it_returned_and_a_result_shown_before_a_question_is_kept(env):
    """Found by the review before the held-out run. (1) The trace of a call that reads a stored result held one line
    (`get_result(result_id=...)`): nothing showed where a figure the reply then stated was read from. (2) A plan run in
    the turn is shown above a question that ends the turn; the run tool read only the last message and gave the judges a
    question with no answer and no record of what was computed."""
    from strata.ai import heldout_v11 as H
    sid = env.sid()
    env.write(("how often", [step(call("run_study", plan=SPY_PLAN)), step(call("get_result", result_id="$LAST_RESULT")),
                             step(call("ask_user", question="Do you also want it for QQQ?", options=["Yes", "No"]))]))
    since = H._next_id(sid)
    out = env.agent.post(sid, "How often does SPY close above its open after a gap down?")
    assert [m["kind"] for m in out if m["role"] == "assistant"] == ["result", "text"]
    last = out[-1]["content"]
    looked = next(t for t in last["trace"] if t["tool"] == "get_result")
    rid = out[-2]["content"]["plan"]["result_id"]
    assert looked["arguments"] == {"result_id": rid} and isinstance(looked["returned"], str) and '"k": 16' in looked["returned"] and len(looked["returned"]) <= 700
    assert "arguments" not in next(t for t in last["trace"] if t["tool"] == "run_study"), "only the calls that read stored results carry them"
    v = H.view_tools(env.agent, sid, since, 1.0)
    assert v["disposition"] == "asked" and v["question_or_message_shown"] == "Do you also want it for QQQ?" and v["choices_shown"] == ["Yes", "No"]
    assert v["answers"][0]["headline"] == "SPY. On 16 of 32 qualifying sessions (50.0%), the close is above the open." and v["answers"][0]["withheld_as_unconfirmed"] is False
    assert v["technical_record_of_what_was_computed"][0]["plan"] == SPY_PLAN and v["reading_shown"].startswith("On SPY")
    assert v["lookups"] == [{"tool": "get_result", "arguments": {"result_id": rid}, "returned": looked["returned"]}]


# ----------------------------------------------------------------------------- what the verified line says, by kind of result
MOMENTS = "the two calculations of the entry moments agree"  # the name strata.plan.backtest gives that check


def test_the_check_line_of_a_study_says_it_was_calculated_twice():
    ok = TA._check({"kind": "study", "status": "confirmed", "check": {"agree": True, "method": "M"}})
    assert ok == {"status": "same", "level": "verified", "method": "M", "title": "The two calculations agree",
                  "text": "Calculated twice by independently written code; the two calculations agree."}
    no = TA._check({"kind": "study", "status": "withheld", "check": {"agree": False, "method": "M", "differences": [{"where": "2024-01-04", "what": "outcome"}]}})
    assert no == {"status": "differs", "level": "withheld", "method": "M", "title": "The two calculations do not agree",
                  "text": "Withheld: two independent calculations of this plan do not agree, so no figure is given as the answer."}


def test_the_check_line_of_a_backtest_says_what_was_checked_and_names_what_failed():
    # V11, after the evaluation: the audit reads the stored option prices for a sample of trades only, and the label says how many
    head = ("The entry moments were calculated twice by independently written programs and the two agree; the compiled engine settings were "
            "read back and match the plan; every trade was audited against the plan by separately written code")
    ok = TA._check({"kind": "backtest", "status": "confirmed", "check": {"agree": True, "method": "M", "coverage": {"trades": 704, "prices_read_for": 200, "prices": "recorded"}}})
    assert ok["status"] == "same" and ok["level"] == "verified" and ok["title"] == "All checks passed"
    # a coverage handed over by older code says nothing of the strikes, and nothing is said of them
    assert ok["text"] == head + "; the stored option prices were read for 200 of the 704 trades."
    every = TA._check({"kind": "backtest", "status": "confirmed", "check": {"agree": True, "coverage": {"trades": 9, "prices_read_for": 9, "prices": "recorded"}}})
    assert every["title"] == "All checks passed" and every["text"] == head + "; the stored option prices were read for every trade."
    model = TA._check({"kind": "backtest", "status": "confirmed", "check": {"agree": True, "coverage": {"trades": 704, "prices_read_for": 0, "prices": "theoretical"}}})
    assert model["text"] == head + "; the option prices are theoretical, so they were not checked against recorded prices."
    assert TA._check({"kind": "backtest", "status": "confirmed", "check": {"agree": True}})["text"] == head + "."
    for c in (ok, every, model):
        assert "stored prices." not in c["text"] and "every trade passed" not in c["text"]
    # withheld because the two calculations of the entry moments disagree: nothing was run, so no trade is said to be checked
    mo = TA._check({"kind": "backtest", "status": "withheld", "check": {"agree": False, "method": "M", "failed": [{"name": MOMENTS, "in_words": "the two calculations pick different sessions or minutes"}]}})
    assert mo == {"status": "differs", "level": "withheld", "method": "M", "title": "1 check failed",
                  "text": f'Withheld: 1 check of this backtest failed ("{MOMENTS}"), so no figure is given as the answer.'}
    # withheld because a check of the trades failed while the entry moments agreed: no word of two calculations disagreeing
    tr = TA._check({"kind": "backtest", "status": "withheld", "check": {"agree": False, "method": "M", "failed": [{"name": "every trade ended by a rule of the plan"}]}})
    assert tr["title"] == "1 check failed" and tr["text"] == 'Withheld: 1 check of this backtest failed ("every trade ended by a rule of the plan"), so no figure is given as the answer.'
    assert "calculation" not in tr["text"] and "agree" not in tr["text"]
    many = TA._check({"kind": "backtest", "status": "withheld", "check": {"agree": False, "failed": [{"name": n} for n in "abcd"]}})
    assert many["title"] == "4 checks failed" and many["text"] == 'Withheld: 4 checks of this backtest failed ("a", "b" and 2 more), so no figure is given as the answer.'
    two = TA._check({"kind": "backtest", "status": "withheld", "check": {"agree": False, "failed": [{"name": "a"}, {"name": "b"}]}})
    assert two["text"] == 'Withheld: 2 checks of this backtest failed ("a" and "b"), so no figure is given as the answer.'
    capped = TA._check({"kind": "backtest", "status": "withheld", "check": {"agree": False, "failed": [{"name": str(i)} for i in range(TA.FAILED_LISTED)]}})
    assert capped["title"] == "At least 8 checks failed" and '("0", "1" and at least 6 more)' in capped["text"]
    empty = TA._check({"kind": "backtest", "status": "empty", "check": {"agree": True, "coverage": {"trades": 0, "prices_read_for": 0, "prices": "recorded"}}})
    assert empty["title"] == "The entry moments agree" and empty["text"] == ("The entry moments were calculated twice by independently written programs and the two agree; "
                                                                            "no trade was opened, so no trade was audited.")


def test_a_real_withheld_backtest_hands_over_the_names_of_its_failed_checks(tmp_path, monkeypatch, store):  # noqa: F811
    """The names _check and _withheld_happened read are in the record that reaches the agent (get_result of the real toolkit)."""
    pytest.importorskip("strata.plan.audit")
    from strata.plan import audit as A, backtest as B, recheck, study
    from strata.plan.worker import Inline
    from tests.test_v11_toolkit_backtest import bt
    tk = TK.Toolkit(store=store, results=tmp_path / "plan_results", runner=Inline(store.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results")
    real = A.audit

    def failing(plan, trades, moments, store=None, prices="intraday"):
        out = real(plan, trades, moments, store, prices=prices)
        out["checks"][0] = dict(out["checks"][0], ok=False, failed=1)
        return out
    monkeypatch.setattr(A, "audit", failing)
    rid = tk.call("run_backtest", {"plan": bt()})["result_id"]
    rec = tk.call("get_result", {"result_id": rid})
    name = rec["check"]["failed"][0]["name"]
    assert rec["kind"] == "backtest" and rec["status"] == "withheld" and name and name != MOMENTS
    assert [f["name"] for f in rec["check"]["failed"]] == [c["name"] for c in tk.results.load(rid)["check"]["checks"] if not c["ok"]]
    c = TA._check(rec)
    assert c["status"] == "differs" and f'"{name}"' in c["text"] and "calculation" not in c["text"]
    assert TA._withheld_happened(rec)[1] == f"Check failed: {name}: {rec['check']['failed'][0]['in_words']}."
    monkeypatch.setattr(A, "audit", real)

    def lying(st_plan, st):  # the second calculation of the entry moments drops a session
        out = recheck.calculate(st_plan, st)
        out["selected"], out["measure"]["rows"] = out["selected"][1:], out["measure"]["rows"][1:]
        out["measure"]["total"] -= 1
        return out
    monkeypatch.setattr(B, "_calculators", lambda: (study.calculate, lying))
    rec = tk.call("get_result", {"result_id": tk.call("run_backtest", {"plan": bt(exits={"time": "12:00"})})["result_id"]})
    assert rec["status"] == "withheld" and [f["name"] for f in rec["check"]["failed"]] == [MOMENTS]
    assert TA._check(rec)["text"] == f'Withheld: 1 check of this backtest failed ("{MOMENTS}"), so no figure is given as the answer.'


def test_an_answer_on_several_results_gives_each_its_own_check():
    """Found by review: the answer's check was the first one that differed, else the first unchecked, else the first: one
    result's sentence was shown under the figures of all of them."""
    study_ok = TA._check({"kind": "study", "status": "confirmed", "check": {"agree": True, "method": "S"}})
    # the same words for each: that check, true of each, without parts
    assert TA._answer_check([study_ok, dict(study_ok)], ["SPY", "QQQ"]) == study_ok
    bt_empty = TA._check({"kind": "backtest", "status": "empty", "check": {"agree": True, "method": "B"}})
    bt_ok = TA._check({"kind": "backtest", "status": "confirmed", "check": {"agree": True, "method": "B"}})
    c = TA._answer_check([bt_empty, bt_ok], ["Result 1", "Result 2"])
    assert c["status"] == "same" and c["level"] == "verified" and c["method"] == "B" and c["title"] == "Each result passed its own checks"
    assert [p["text"] for p in c["parts"]] == [bt_empty["text"], bt_ok["text"]] and c["text"].startswith("Result 1: The entry moments") and "Result 2: The entry moments" in c["text"]
    bt_no = TA._check({"kind": "backtest", "status": "withheld", "check": {"agree": False, "method": "B", "failed": [{"name": "x"}]}})
    c = TA._answer_check([study_ok, bt_no], ["SPY", "QQQ"])
    assert c["status"] == "differs" and c["level"] == "withheld" and c["title"] == "1 of 2 results withheld" and c["method"] == "SPY: S QQQ: B"
    assert [(p["label"], p["status"]) for p in c["parts"]] == [("SPY", "same"), ("QQQ", "differs")]


def test_a_withheld_result_next_to_a_shown_one_keeps_both_checks_and_matching_names(env):
    sid = env.sid()
    env.write(("two", [step(call("run_study", plan=dict(SPY_PLAN, symbol="IWM")), call("run_study", plan=SPY_PLAN)), step(call("finish", result_ids=[]))]))
    c = env.agent.post(sid, "two of them")[-1]["content"]
    a = c["answer"]
    assert [p["symbol"] for p in (x["json"] for x in c["plans"])] == ["IWM", "SPY"] and a["withheld"] is False
    assert a["numbers"] and all(n["label"].startswith("SPY: ") for n in a["numbers"]), "only the shown result has figures, named as in its check"
    ch = a["check"]
    assert ch["status"] == "differs" and ch["title"] == "1 of 2 results withheld"
    assert [(p["label"], p["status"], p["title"]) for p in ch["parts"]] == [("IWM", "differs", "The two calculations do not agree"), ("SPY", "same", "The two calculations agree")]


# ----------------------------------------------------------------------------- V11, after the evaluation: the hand-over of a withheld result
EXITS_FAILED = {"name": "exits", "in_words": "22 failed (about 31% of those checked)"}
FIGURES = "the audit's figures equal the record's"


def withheld_backtest(*failed, checks=()):
    """A withheld backtest as strata.plan.toolkit hands it over: names and words at the top, the values under `unconfirmed`."""
    return {"result_id": "b1", "kind": "backtest", "status": "withheld", "reading": "On SPY, buy one call at 10:00.", "assumptions": [], "notes": [],
            "headline": "Withheld: ...", "check": {"method": "M", "agree": False, "failed": list(failed)},
            "unconfirmed": {"what_this_is": TK.UNCONFIRMED, "prices": {"used": "intraday", "why": "w"},
                            "period": {"tested": {"start": "2024-03-01", "end": "2024-04-30", "sessions": 42}},
                            "entries": {"moments": 71, "trades": 71}, "figures": {"trades": 71, "net_pnl": -1290.0},
                            "checks": list(checks), "notes": ["The largest position tied up 0.1% of the account at its entry (2024-04-30, 1 unit, buying power $96.00)."]},
            "next": TK.WITHHELD_NEXT}


def allowed_for(*results) -> TA.Allowed:
    a = TA.Allowed()
    for r in results:
        a.add(TA.sayable(r))
    return a


def test_what_the_model_may_say_of_a_withheld_backtest_is_each_failed_checks_name_and_number_failed():
    """F1 and F2 of the review: the model's own words may state of a withheld result only what the plan asked, the names of the
    failed checks with each one's number failed, and the number of places that differ. Never the share, never `checked` (often
    the record's own count of trades), never a value under `unconfirmed`."""
    r = withheld_backtest(EXITS_FAILED, {"name": FIGURES, "in_words": "2 figures differ"},
                          checks=[{"name": "exits", "checked": 71, "failed": 22, "detail": "22 of 71 exits ...", "examples": [{"trade": 7}]},
                                  {"name": FIGURES, "checked": 71, "failed": 2, "detail": "trades: 71 against 72", "examples": []}])
    say = TA.sayable(r)
    assert say["about_the_check"] == ["exits: 22 failed", f"{FIGURES}: 2 figures differ"]
    assert "unconfirmed" not in say and "headline" not in say and "notes" not in say and "check" not in say
    ok = allowed_for(r)
    assert TA.unsupported("22 trades failed the exits check.", ok) == []
    assert TA.unsupported("About 31% of the exits failed.", ok) == ["31%"], "the share is not the model's to state"
    assert TA.unsupported("The backtest made 71 trades.", ok) == ["71"]
    assert TA.unsupported("It lost $1,290.00.", ok) == ["$1,290.00"]
    assert TA.unsupported("The audit counted 72 trades.", ok) == ["72"]
    # the check of the entry moments is named with no count: its number failed counts differences, not moments
    mo = withheld_backtest({"name": MOMENTS, "in_words": "the two calculations pick different sessions or minutes"},
                           checks=[{"name": MOMENTS, "checked": 0, "failed": 31, "detail": "d", "examples": [{"first": 42, "second": 41}]}])
    assert TA.sayable(mo)["about_the_check"] == [MOMENTS]
    assert TA.unsupported("The first calculation found 42 entry moments.", allowed_for(mo)) == ["42"]
    assert TA.unsupported("They differ in 31 places.", allowed_for(mo)) == ["31"]
    # a hand-over that still carries the counts on the failed check itself: `checked` is never allowed through
    old = withheld_backtest({"name": "exits", "checked": 71, "failed": 22, "detail": "d"})
    assert TA.sayable(old)["about_the_check"] == ["exits: 22 failed"] and TA.unsupported("It made 71 trades.", allowed_for(old)) == ["71"]
    # quotable (the evaluation's run tool) never lets the unconfirmed values through either
    assert "unconfirmed" not in TA.quotable(r)


def test_what_the_model_may_say_of_a_withheld_study_is_how_many_places_differ():
    r = TK._withheld_brief({"result_id": "s1", "kind": "study", "status": "withheld", "reading": "On SPY ...", "assumptions": [], "selected": 42, "not_evaluable": 0,
                            "sessions": {"in_period": 61}, "conditions": [{"text": "c", "true": 42}], "notes": [],
                            "figures": {"first_calculation": {"measure": {"k": 30, "n": 42}}, "second_calculation": {"measure": {"k": 30, "n": 41}}},
                            "check": {"method": "M", "agree": False, "differences_total": 13,
                                      "differences": [{"where": "selected", "what": "the two calculations pick different sessions", "first": 42, "second": 41}]}})
    assert TA.sayable(r)["about_the_check"] == ["13 places differ"]
    ok = allowed_for(r)
    assert TA.unsupported("The two calculations differ in 13 places.", ok) == []
    assert TA.unsupported("The first calculation selected 42 sessions.", ok) == ["42"] and TA.unsupported("Of 61 sessions.", ok) == ["61"]


def test_the_lines_of_a_withheld_result_read_the_hand_over_and_its_values_are_only_in_the_technical_details():
    r = withheld_backtest(EXITS_FAILED, checks=[{"name": "exits", "checked": 71, "failed": 22, "detail": "22 of 71 exits came late", "examples": [{"trade": 7}]}])
    happened = TA._withheld_happened(r)
    assert happened == ["1 check of this backtest failed, so no figure is given as the answer.", "Check failed: exits: 22 failed (about 31% of those checked)."]
    assert "71" not in " ".join(happened)
    tech = TA._withheld_technical(r)
    assert tech[0] == 'exits: 22 failed (about 31% of those checked). 22 of 71 exits came late Examples: [{"trade": 7}]'
    assert any(x.startswith("Figures: ") and '"net_pnl": -1290.0' in x for x in tech) and any(x.startswith("Entries: ") for x in tech)
    assert any(x.startswith("Period: ") for x in tech) and any(x.startswith("Prices: ") for x in tech) and tech[-1].startswith("Note: The largest position")
    st = TK._withheld_brief({"result_id": "s1", "kind": "study", "status": "withheld", "reading": "r", "assumptions": [], "selected": 14, "not_evaluable": 0,
                             "sessions": {"in_period": 40}, "conditions": [], "notes": [], "measure": "m1",
                             "figures": {"first_calculation": {"measure": {"k": 7, "n": 14}}, "second_calculation": {"measure": {"k": 7, "n": 13}}},
                             "more": [{"measure": "m2", "status": "withheld", "figures": {"first_calculation": {"measure": {"mean": 0.02}}}, "check": {"agree": False}}],
                             "check": {"method": "M", "agree": False, "differences_total": 2,
                                       "differences": [{"where": "selected", "what": "the two calculations pick different sessions", "first": 14, "second": 13, "measure": 1},
                                                       {"where": "measure.mean", "what": "the two calculations give different figures", "first": 0.02, "second": 0.27, "measure": 2}]}})
    assert TA._withheld_happened(st)[1] == "The first difference is in the sessions selected (for measure 1 of the plan): the two calculations pick different sessions."
    tech = TA._withheld_technical(st)
    assert tech[:2] == ["measure 1: selected: the two calculations pick different sessions: 14 against 13",
                        "measure 2: measure.mean: the two calculations give different figures: 0.02 against 0.27"]
    assert "Sessions selected by the first calculation: 14" in tech and any(x.startswith("Measure 2 (m2): figures ") for x in tech)


def test_an_answer_resting_on_several_withheld_results_names_each_even_when_their_checks_say_the_same():
    """F8 of the review: two withheld results whose checks have the same words were merged into one check without parts, and the
    page said "No figure is shown for this result" and named neither."""
    w = TA._check(withheld_backtest(EXITS_FAILED))
    c = TA._answer_check([w, dict(w)], ["SPY", "QQQ"])
    assert c["status"] == "differs" and c["title"] == "2 of 2 results withheld"
    assert [(p["label"], p["status"], p["title"]) for p in c["parts"]] == [("SPY", "differs", w["title"]), ("QQQ", "differs", w["title"])]
    assert c["text"] == f"SPY: {w['text']} QQQ: {w['text']}"
    s = TA._check({"kind": "study", "status": "withheld", "check": {"agree": False, "method": "M"}})
    assert [p["label"] for p in TA._answer_check([s, dict(s), dict(s)], ["Result 1", "Result 2", "Result 3"])["parts"]] == ["Result 1", "Result 2", "Result 3"]
    # results that all passed with the same words still give that one check
    ok = TA._check({"kind": "study", "status": "confirmed", "check": {"agree": True, "method": "S"}})
    assert TA._answer_check([ok, dict(ok)], ["SPY", "QQQ"]) == ok


def test_two_withheld_studies_in_one_answer_each_have_their_own_part(env):
    sid = env.sid()
    iwm2 = {**IWM_PLAN, "where": []}
    env.write(("two", [step(call("run_study", plan=IWM_PLAN), call("run_study", plan=iwm2)), step(call("finish", result_ids=[]))]))
    c = env.agent.post(sid, "two withheld")[-1]["content"]
    a = c["answer"]
    assert a["withheld"] is True and a["numbers"] == [] and len(c["plans"]) == 2
    assert a["check"]["title"] == "2 of 2 results withheld" and [p["label"] for p in a["check"]["parts"]] == ["Result 1", "Result 2"]
    assert all(x.startswith(("Result 1: ", "Result 2: ")) for x in a["unconfirmed"])


def test_a_withheld_answer_does_not_repeat_a_dropped_number_in_the_trace_and_reads_a_suggestion_as_everywhere_else(env):
    """The number check drops a sentence that states a value of a withheld result; the trace shown under the answer does not
    state it either. V11, after the evaluation (R7 of the second review): a suggestion's text is read next to a withheld result
    as it is everywhere else, so that "Run it for 2023" or "Try entering at 10:30 instead" is kept; the model is not given the
    values of a withheld result (for_the_model). The check of a suggestion's `why` is unchanged."""
    sid = env.sid()
    fups = [{"text": "Run it for 2023", "why": "w"}, {"text": "Try entering at 10:30 instead", "why": "to compare"}, {"text": "Hold it 2 days", "why": "it lost 4.5%"}]
    env.write(("iwm", [step(call("run_study", plan=IWM_PLAN)),
                       step(call("finish", result_ids=["$LAST_RESULT"], explanation="The first calculation counted 61 sessions.", followups=fups))]))
    c = env.agent.post(sid, "how often does IWM close above the open")[-1]["content"]
    a = c["answer"]
    assert a["withheld"] is True and a["matters"] is None
    assert a["followups"] == [{"text": "Run it for 2023", "why": "w"}, {"text": "Try entering at 10:30 instead", "why": "to compare"}, {"text": "Hold it 2 days", "why": ""}]
    assert not any(t["tool"] == "number_check" and "suggestion" in t["summary"] for t in c["trace"])
    assert not any("61" in t["summary"] for t in c["trace"]), [t["summary"] for t in c["trace"]]
    assert any(t["tool"] == "number_check" and "a result of this turn is withheld" in t["summary"] for t in c["trace"])
    assert any("61 sessions" in x for x in a["unconfirmed"]), "the note with the value is among the unconfirmed values"


# ----------------------------------------------------------------------------- V11, after the evaluation: the second review of the repairs
def test_the_label_of_a_confirmed_backtest_says_what_the_audit_did_of_the_strikes_and_the_expirations():
    """R1 of the second review: the label said that "the strikes chosen from" the stored prices were read for every trade, while a
    delta strike on recorded intraday prices is checked on no trade. It now says each from check.coverage, in trades."""
    head = "every trade was audited against the plan by separately written code"

    def label(**cov):
        return TA._check({"kind": "backtest", "status": "confirmed", "check": {"agree": True, "coverage": cov}})["text"]
    every = label(trades=79, prices_read_for=79, prices="recorded", strikes_checked=79, expirations_checked=79)
    assert every.endswith(head + "; the stored option prices were read, and the strikes checked, for every trade.")
    delta = label(trades=81, prices_read_for=81, prices="recorded", strikes_checked=0, expirations_checked=81)
    # V11, after the evaluation: a trade is counted only when every leg's strike was checked, so none counted does not mean no
    # strike was checked (a leg set in points from the delta leg is checked on every trade)
    assert delta.endswith(head + "; the stored option prices were read for every trade; on no trade was the strike of every leg checked.")
    assert "strikes chosen" not in delta
    sample = label(trades=274, prices_read_for=200, prices="recorded", strikes_checked=200, expirations_checked=200)
    assert sample.endswith(head + "; the stored option prices were read, and the strikes checked, for 200 of the 274 trades; "
                           "the listed expirations were checked on 200 of the 274 trades.")
    from_leg = label(trades=274, prices_read_for=200, prices="recorded", strikes_checked=274, expirations_checked=274)
    assert from_leg.endswith(head + "; the stored option prices were read for 200 of the 274 trades; the strikes were checked on every trade.")
    model = label(trades=5, prices_read_for=0, prices="theoretical", strikes_checked=0, expirations_checked=5)
    assert model.endswith(head + "; the option prices are theoretical, so they were not checked against recorded prices; on no trade was the strike of every leg checked.")
    none = label(trades=5, prices_read_for=0, prices="recorded", strikes_checked=0, expirations_checked=0)
    assert none.endswith(head + "; no stored option price was read back; on no trade was the strike of every leg checked; the listed expirations were not "
                                "checked on any trade.")
    assert "could not be checked" not in delta + model + none
    assert TA._check({"kind": "backtest", "status": "empty", "check": {"agree": True, "coverage": {"trades": 0, "prices_read_for": 0, "prices": "recorded",
                                                                                                   "strikes_checked": None, "expirations_checked": None}}})["title"] == "The entry moments agree"


def test_a_check_that_every_item_failed_is_named_with_no_number_in_what_the_model_may_say():
    """R2 of the second review: when every item checked failed a check, the number failed is the count checked, often the record's
    own count of trades; "exits: 42 failed" let "The backtest made 42 trades." through."""
    r = withheld_backtest({"name": "exits", "in_words": "all of those checked failed"},
                          checks=[{"name": "exits", "checked": 42, "failed": 42, "detail": "d", "examples": []}])
    assert TA.sayable(r)["about_the_check"] == ["exits"]
    assert TA.unsupported("The backtest made 42 trades.", allowed_for(r)) == ["42"]
    some = withheld_backtest(EXITS_FAILED, checks=[{"name": "exits", "checked": 71, "failed": 22, "detail": "d", "examples": []}])
    assert TA.sayable(some)["about_the_check"] == ["exits: 22 failed"]
    # the audit's figures check stays as it is: it counts differing figures, not trades
    figs = withheld_backtest({"name": FIGURES, "in_words": "3 figures differ"}, checks=[{"name": FIGURES, "checked": 3, "failed": 3, "detail": "d"}])
    assert TA.sayable(figs)["about_the_check"] == [f"{FIGURES}: 3 figures differ"]


def test_what_the_model_is_given_of_a_result_holds_nothing_under_unconfirmed():
    """D1 of the second review's decision: everything under a key `unconfirmed`, at any depth, of a tool result or a tool error is
    replaced by one sentence with no digit; the rest goes through unchanged."""
    r = withheld_backtest(EXITS_FAILED, checks=[{"name": "exits", "checked": 71, "failed": 22, "detail": "22 of 71 exits ...", "examples": [{"trade": 7}]}])
    given = TA.for_the_model(r)
    assert given == {**{k: v for k, v in r.items() if k != "unconfirmed"}, "unconfirmed": TA.NOT_FOR_THE_MODEL}
    assert not any(ch.isdigit() for ch in TA.NOT_FOR_THE_MODEL) and "withheld" in TA.NOT_FOR_THE_MODEL and "technical details" in TA.NOT_FOR_THE_MODEL
    # V11, after the evaluation: it also stands for the trades of get_trades and get_trade, which no page lists, so it does not say
    # that the user can open the result's values; it says what the technical details show (_withheld_technical) and that no table is
    assert "can open its values" not in TA.NOT_FOR_THE_MODEL
    assert TA.NOT_FOR_THE_MODEL.endswith("The application shows the user the checks that failed and unconfirmed values of the result under the technical "
                                         "details of the answer; it shows no table of its trades or sessions.")
    assert r["unconfirmed"]["figures"]["net_pnl"] == -1290.0, "the result itself is not changed: the answer reads it"
    nested = {"error": {"kind": "unconfirmed", "message": "m", "unconfirmed": {"x": 1}}, "items": [{"unconfirmed": [5]}, {"k": 2}]}
    assert TA.for_the_model(nested) == {"error": {"kind": "unconfirmed", "message": "m", "unconfirmed": TA.NOT_FOR_THE_MODEL},
                                        "items": [{"unconfirmed": TA.NOT_FOR_THE_MODEL}, {"k": 2}]}
    ok = {"result_id": "a1", "status": "confirmed", "figures": {"trades": 9}}
    assert TA.for_the_model(ok) == ok


def test_the_model_reads_no_unconfirmed_value_of_a_withheld_study_in_any_tool_message(env, monkeypatch):
    """D1 and D5: after a withheld study, every tool message the model is given in the turn, and the trace stored with the answer,
    hold none of the values the fake toolkit puts under `unconfirmed` (61 sessions, the two calculations' 5 and 6 of 9)."""
    sid = env.sid()
    seen = []
    real = TA.TC.chat
    monkeypatch.setattr(TA.TC, "chat", lambda llm, system, turns, tools, **k: (seen.append(copy.deepcopy(turns)), real(llm, system, turns, tools, **k))[1])
    env.write(("iwm", [step(call("run_study", plan=IWM_PLAN)), step(call("get_result", result_id="$LAST_RESULT")), step(call("finish", result_ids=["$LAST_RESULT"]))]))
    c = env.agent.post(sid, "how often does IWM close above the open")[-1]["content"]
    tools = [t for t in seen[-1] if t["role"] == "tool"]
    assert [t["name"] for t in tools] == ["run_study", "get_result"]
    for t in tools:
        body = json.loads(t["content"])
        assert body["status"] == "withheld" and body["unconfirmed"] == TA.NOT_FOR_THE_MODEL
        for v in ('"selected"', '"in_period"', '"first_calculation"', '"differences"', "61", '"k"'):
            assert v not in t["content"], (v, t["content"])
    looked = next(e for e in c["trace"] if e["tool"] == "get_result")
    assert '"status": "withheld"' in looked["returned"] and not any(v in looked["returned"] for v in ("first_calculation", '"selected"', "61"))
    assert any("61 sessions" in x for x in c["answer"]["unconfirmed"]), "the answer still shows them, under the technical details"


def test_the_line_of_a_decline_in_the_trace_holds_only_the_words_the_number_check_kept(env):
    """R4 of the second review: the trace line of a decline was written before the call from the model's raw reason, so the trace
    showed the sentence the number check then dropped. In every turn, withheld or not."""
    sid = env.sid()
    env.write(("options", [step(call("decline", reason="Option prices are stored only from 1987-05-01. Earlier ones are not stored."))]))
    d = env.agent.post(sid, "options in 1980")[-1]["content"]
    assert d["text"] == "Earlier ones are not stored."
    assert [t["summary"] for t in d["trace"] if t["tool"] == "decline"] == ["declined: Earlier ones are not stored."]
    env.write(("nothing", [step(call("decline", reason="It is stored only from 1987-05-01."))]))
    d = env.agent.post(sid, "nothing kept")[-1]["content"]
    assert [t["summary"] for t in d["trace"] if t["tool"] == "decline"] == ["declined"]
    # after a withheld result the decline's line no more repeats what was dropped
    env.write(("iwm", [step(call("run_study", plan=IWM_PLAN)), step(call("decline", reason="The first calculation counted 61 sessions, but a check failed", possible="Ask again later."))]))
    out = env.agent.post(sid, "how often does IWM close above the open")
    for m in out[1:]:
        assert not any("61" in t["summary"] for t in m["content"]["trace"]), [t["summary"] for t in m["content"]["trace"]]
    assert [t["summary"] for t in out[-1]["content"]["trace"] if t["tool"] == "decline"] == ["declined: Ask again later."]


def test_the_line_of_a_finish_names_the_results_the_answer_rests_on(env):
    """The other line written before its call and never replaced: a finish names the ids the model gave, which may not be a
    result of this notebook; it is written again with the results the answer rests on."""
    sid = env.sid()
    env.write(("how often", [step(call("run_study", plan=SPY_PLAN)), step(call("finish", result_ids=["000000000000"]))]))
    c = env.agent.post(sid, "How often does SPY close above its open after a gap down?")[-1]["content"]
    assert [t["summary"] for t in c["trace"] if t["tool"] == "finish"] == [f"finished with result {c['plan']['result_id']}"]
