"""The V11 evaluation run tool (strata.ai.heldout_v11): the parts whose mistakes would change a measurement.

Found in the rehearsal on V10's development questions: the check that counts figures "no tool returned" read a tool's
result as prose, took the second number of a JSON list for the thousands of the first, and so reported real figures (the
upper end of every interval, the values of a row) as invented, to the judges as well."""
from __future__ import annotations

import json
import re

import pytest

from strata.ai import heldout_v11 as H

RESULT = json.dumps({"result_id": "7e7f6492cf74", "status": "confirmed", "figures": {"measure": {"k": 11, "n": 181, "percent": 6.077348066298343, "interval_95": [3.43, 10.55]}},
                     "rows": [{"date": "2022-01-24", "values": [439.84, 437.98, 429.22, 420.76]}, {"date": "2019-08-07", "values": [287.97, 287.8, 282.04, 282.04]}],
                     "average_pnl_interval_95": [-21.03, -1.8]}, separators=(",", ":"))


def test_every_number_of_a_list_in_a_tool_result_counts_as_returned():
    text = ("It closed back above on 11 of 181 days: 6.1% (interval 3.4% to 10.6%). On 2022-01-24 it traded as low as $420.76 against a previous close "
            "of $437.98 and closed at $439.84; on 2019-08-07 it closed at $287.97 against $287.80. The average trade is between -$21.03 and -$1.80.")
    assert H._grounding(text, [RESULT]) == []


def test_a_figure_worked_out_by_the_assistant_is_still_counted():
    text = "11 of 181 days, 6.1%. Before costs that is roughly $1,600, and about 170 days did not recover."
    assert H._grounding(text, [RESULT]) == ["$1,600"] or H._grounding(text, [RESULT]) == ["$1,600", "170"]


def test_the_figures_of_a_withheld_result_were_not_returned_as_an_answer():
    withheld = json.dumps({"status": "withheld", "headline": "Withheld: 58.78 against 44.05", "figures": {"first": 58.78}, "notes": ["173 sessions were selected"]})
    assert H._grounding("It happened on 58.78% of 173 sessions.", [withheld]) == ["58.78%"]


def test_what_the_user_wrote_and_plain_text_results_are_read_as_text():
    assert H._grounding("At 10:30 with a $200 budget, 45 trades.", ["enter at 10:30, risk $200", "45 trades were made (not JSON)"]) == []


def test_a_relative_file_name_is_read_against_the_callers_folder(tmp_path, monkeypatch):
    (tmp_path / "args.json").write_text("{}")
    monkeypatch.setenv("STRATA_CALLER_CWD", str(tmp_path))
    assert H._caller_file("args.json") == tmp_path / "args.json" and H._caller_file("args.json").is_file()
    assert H._caller_file(str(tmp_path / "args.json")) == tmp_path / "args.json"
    monkeypatch.delenv("STRATA_CALLER_CWD")
    assert str(H._caller_file("args.json")) == "args.json"


def test_a_share_returned_as_a_fraction_may_be_written_as_a_percentage():
    r = json.dumps({"figures": {"measure": {"buckets": [{"start": "09:30", "end": "10:00", "count": 926, "share": 0.33783290769792046}], "share_positive": 0.4444444444444444}}})
    assert H._grounding("926 sessions (33.8%), and 44% of them rose.", [r]) == []
    assert H._grounding("926 sessions (35.1%).", [r]) == ["35.1%"]


def test_what_the_assistants_own_instructions_state_is_not_an_invention():
    # the session's hours and the costs are in the guide every outside assistant is given
    assert H._grounding("The regular session runs 09:30 to 16:00 New York time.", []) == []


def test_a_turn_that_reads_stored_rows_shows_the_judges_where_its_figures_came_from():
    """Found on V10's held-out questions: a turn that only listed the days behind an earlier result had an empty technical
    record and was judged as figures with no calculation behind them."""
    rows = {"result_id": "07783a6598ba", "which": "all", "total": 65, "offset": 0, "returned": 65, "columns": [{"label": "the open", "unit": "$"}],
            "rows": [{"date": f"2016-01-{d:02d}", "values": [99.48]} for d in range(4, 10)]}
    calls = [{"tool": "get_rows", "arguments": {"result_id": "07783a6598ba", "limit": 100}, "result": json.dumps(rows), "is_error": False},
             {"tool": "run_study", "arguments": {"plan": {}}, "result": "{}", "is_error": False},
             {"tool": "get_trades", "arguments": {"result_id": "nope"}, "result": json.dumps({"error": {"kind": "not_found", "message": "There is no result nope."}}), "is_error": False}]
    got = H._lookups(calls)
    assert [g["tool"] for g in got] == ["get_rows", "get_trades"]  # a run is in the technical record already
    assert got[0]["arguments"] == {"result_id": "07783a6598ba", "limit": 100}
    assert got[0]["returned"]["total"] == 65 and len(got[0]["returned"]["first_rows"]) == 3 and got[0]["returned"]["columns"]
    assert got[1]["returned"] == "an error: There is no result nope."
    # the judges' view of an outside assistant's stage carries them; the simulated user's screen does not
    st = {"kind": "external"}
    v = {"disposition": "answered", "assistant_wrote": "Here are the 65 sessions.", "tool_calls": [{"tool": "get_rows"}], "plans_run": []}
    view = H._judge_view(None, st, v, calls[:1])
    assert view["lookups_of_earlier_results"][0]["tool"] == "get_rows" and view["technical_record_of_what_was_computed"] is None
    assert "lookups" not in H._screen({**v, "lookups": [{"tool": "get_rows"}]})
    assert re.search(r"lookups_of_earlier_results", open(H.__file__).read())


# ----------------------------------------------------------------------------- one form of a stage for the judges
def test_the_judges_get_the_same_fields_whatever_arrangement_produced_the_stage():
    """The fields of a packet differed by arrangement (only an outside assistant's had `assistant_wrote` and
    `numbers_not_from_a_tool`; only the earlier application's had `technical_summary_of_what_was_set_up`), so the fields
    present told a judge which arrangement was in front of them, and only one arrangement came with a pointer to its
    possible inventions."""
    plan = {"kind": "study", "status": "confirmed", "result_id": "r1", "plan": {"kind": "study"}, "reading_by_strata": "the reading", "assumptions": []}
    outside = {"disposition": "answered", "assistant_wrote": "It rose on 55% of the days.", "numbers_not_from_a_tool": ["55%"], "seconds": 3.2, "handed_out": 1,
               "tool_calls": [{"tool": "run_study"}], "plans_run": [], "go_ahead_button_shown": False, "_choices": [], "_confirm": None}
    in_app = {"disposition": "waiting", "reading_shown": "the reading", "assumed_shown": ["SPY"], "question_or_message_shown": "Is this it?", "why_it_waits": ["a default"],
              "go_ahead_button_shown": True, "parts_changed_since_the_plan_shown_before": ["the exit"], "usage": {"input_tokens": 5}, "model": "m", "tools_called": ["check_plan"],
              "technical_record_of_what_would_be_computed": [{"kind": "study", "plan": {"kind": "study"}, "reading_by_strata": "the reading"}], "lookups": [], "_choices": [], "_confirm": {"kind": "plan_confirm"}}
    earlier = {"disposition": "answered", "reading_shown": "the reading", "strategy_sentence_more": None, "choices_shown": [], "go_ahead_button_shown": False,
               "answers": [{"headline": "55%", "what_happened": ["x"], "numbers": [], "view": "stat", "failed": False, "a_new_field": "kept"}],
               "technical_summary_of_what_was_set_up": {"response": "ran", "type": "study"}, "something_new": "kept too", "seconds": 0.4}
    views = [H._judge_view(None, {"kind": "external"}, outside, []), H._judge_view(None, {"kind": "app"}, in_app), H._judge_view(None, {"kind": "app"}, earlier)]
    assert all(list(v) == list(H.STAGE_KEYS) for v in views), [list(v) for v in views]
    for v in views:  # measures of the run are not what a judge is given
        assert not any(k in json.dumps(v) for k in ("numbers_not_from_a_tool", "usage", "seconds", "tools_called", "handed_out", "plans_run"))
    a, b, c = views
    assert a["assistant_wrote"] and a["reading_shown"] is None and a["answers"] is None and a["go_ahead_button_shown"] is False
    assert b["change_shown"] == ["the exit"] and b["go_ahead_button_shown"] is True and b["technical_record_of_what_was_computed"] is None
    assert list(b["technical_record_of_what_would_be_computed"][0]) == list(H.PLAN_KEYS)  # a plan has one set of fields wherever it was run
    # the earlier application's own tags for the kind of response are not settings: what is left is the record
    assert c["technical_record_of_what_was_computed"] == [{"type": "study"}] and c["technical_record_of_what_would_be_computed"] is None
    assert list(c["answers"][0]) == list(H.ANSWER_KEYS) and c["answers"][0]["other_fields"] == {"a_new_field": "kept"}
    assert c["other_fields"] == {"something_new": "kept too"} and a["other_fields"] is None  # nothing unforeseen is dropped
    # the same settings of the earlier application are what WOULD run when it asked instead of answering
    asked = H._judge_view(None, {"kind": "app"}, {**earlier, "disposition": "asked", "answers": []})
    assert asked["technical_record_of_what_would_be_computed"] == [{"type": "study"}] and asked["technical_record_of_what_was_computed"] is None
    assert list(H._judge_view(None, {"kind": "app"}, {"disposition": "interrupted", "interrupted": True, "error": H.CUT_OFF, "seconds": None})) == list(H.STAGE_KEYS)


# ----------------------------------------------------------------------------- a pass that is cut off
class _Notebook:
    """The application as the run tool uses it: a conversation is a list of messages; a message posted is answered at once."""

    def __init__(self, monkeypatch, script=None):
        self.msgs: dict = {}
        self.posted: list = []
        self.script = script or {}
        self.die: tuple | None = None  # (text, "before" | "after"): stop the program around that message
        self.n = 0
        from strata.api import db
        monkeypatch.setattr(db, "create_session", lambda *_a, **_k: self._new())
        monkeypatch.setattr(H, "_next_id", lambda sid: (max(self.msgs[sid]) + 1) if self.msgs[sid] else 0)
        monkeypatch.setattr(H, "_post", self._post)
        monkeypatch.setattr(H, "_view", lambda agent, sid, since, store, seconds: {"disposition": self.script.get(self.posted[-1][1], "answered"), "seconds": 0.1, "_choices": [], "_confirm": None})

    def _new(self):
        sid = f"s{len(self.msgs) + 1}"
        self.msgs[sid] = []
        return {"id": sid}

    def _post(self, agent, sid, how):
        text = how.get("text") or how["kind"]
        if self.die and self.die[0] == text and self.die[1] == "before":
            raise KeyboardInterrupt
        self.n += 1
        self.msgs[sid].append(self.n)
        self.posted.append((sid, text))
        if self.die and self.die[0] == text and self.die[1] == "after":
            raise KeyboardInterrupt
        self.n += 1
        self.msgs[sid].append(self.n)


def _state(turns):
    return {"kind": "app", "source": {"a/1": [{"text": t} for t in turns]}, "items": {"a/1": {"sid": None, "turn": 0, "paused": False, "done": False}}, "records": {}}


def test_a_pass_writes_the_state_before_every_message_and_after_every_stage(monkeypatch):
    nb = _Notebook(monkeypatch)
    st, saved = _state(["one", "two"]), []
    H._run_item(None, None, st, "a/1", save=lambda: saved.append(json.loads(json.dumps(st["items"]["a/1"]))))
    assert [t for _, t in nb.posted] == ["one", "two"] and st["items"]["a/1"]["done"] and "attempting" not in st["items"]["a/1"]
    assert [bool(x.get("attempting")) for x in saved] == [True, False, True, False] and [x["turn"] for x in saved] == [0, 1, 1, 2]


def test_a_reply_waiting_to_be_applied_is_applied_once_even_when_the_pass_is_cut_off(monkeypatch):
    """The reply was taken out of the state in memory only, and the state was saved once the whole conversation had run: a pass
    stopped in between applied the same reply again on the next pass, and posted the same turns a second time."""
    nb = _Notebook(monkeypatch, {"one": "asked"})
    st = _state(["one", "two"])
    H._run_item(None, None, st, "a/1")
    it = st["items"]["a/1"]
    assert it["paused"] and it["turn"] == 0
    st["records"]["a/1#1"]["replies"].append("the second reading")
    it.update(paused=False, reply_to_apply={"kind": "say", "text": "the second reading"})
    nb.die = ("the second reading", "after")  # the program is stopped once the reply has gone into the conversation
    with pytest.raises(KeyboardInterrupt):
        H._run_item(None, None, st, "a/1")
    assert it["attempting"]["reply"] is True and "reply_to_apply" in it
    nb.die = None
    H._run_item(None, None, st, "a/1")  # the next pass
    assert [t for _, t in nb.posted] == ["one", "the second reading"], "nothing is posted a second time, and nothing after it"
    assert it["done"] and it["interrupted"] and not it["paused"] and "reply_to_apply" not in it and "attempting" not in it
    assert [v["disposition"] for v in st["records"]["a/1#1"]["stages"]] == ["asked", "interrupted"] and "a/1#2" not in st["records"]
    H._run_item(None, None, st, "a/1")
    assert len(nb.posted) == 2


def test_a_step_cut_off_before_anything_went_in_is_simply_taken(monkeypatch):
    nb = _Notebook(monkeypatch)
    st = _state(["one", "two"])
    nb.die = ("two", "before")
    with pytest.raises(KeyboardInterrupt):
        H._run_item(None, None, st, "a/1")
    nb.die = None
    H._run_item(None, None, st, "a/1")
    it = st["items"]["a/1"]
    assert [t for _, t in nb.posted] == ["one", "two"] and it["done"] and not it.get("interrupted") and not it.get("restarted")


def test_a_conversation_cut_off_in_its_first_message_starts_again_in_a_notebook_of_its_own(monkeypatch):
    nb = _Notebook(monkeypatch)
    st = _state(["one", "two"])
    nb.die = ("one", "after")
    with pytest.raises(KeyboardInterrupt):
        H._run_item(None, None, st, "a/1")
    nb.die = None
    H._run_item(None, None, st, "a/1")
    it = st["items"]["a/1"]
    assert nb.posted == [("s1", "one"), ("s2", "one"), ("s2", "two")] and it["sid"] == "s2" and it["restarted"] == 1 and it["done"] and not it.get("interrupted")
    assert [len(st["records"][k]["stages"]) for k in ("a/1#1", "a/1#2")] == [1, 1]


def test_a_part_outside_its_range_is_refused():
    st = {"items": {f"k{i}": {} for i in range(6)}}
    assert H._part(st, "2/3") == ["k1", "k4"] and sorted(sum((H._part(st, f"{i}/3") for i in (1, 2, 3)), [])) == sorted(st["items"])
    for bad in ("0/3", "4/3", "x/3", "3"):
        with pytest.raises(SystemExit):
            H._part(st, bad)


def test_what_the_user_replied_in_an_earlier_turn_counts_as_said():
    st = {"source": {"a/1": [{"text": "first"}, {"text": "second"}, {"text": "third"}]},
          "records": {"a/1#1": {"stages": [], "replies": ["risk $250 a trade"]}, "a/1#2": {"stages": [], "replies": ["(chose: 30 days)"]}, "a/1#3": {"stages": [], "replies": ["later"]}}}
    assert H._said_before(st, "a/1", 0) == ["first"]
    assert H._said_before(st, "a/1", 2) == ["first", "second", "third", "risk $250 a trade", "(chose: 30 days)"]
    assert H._grounding("Sized at $250 a trade.", H._said_before(st, "a/1", 1)) == []


def test_tool_calls_are_split_by_the_stage_they_were_logged_for(tmp_path):
    (tmp_path / "xlog").mkdir()
    lines = [{"stage": 0, "tool": "run_study", "arguments": {}, "result": "{}"}, {"stage": 1, "tool": "get_rows", "arguments": {}, "result": "{}"},
             {"stage": 0, "tool": "check_plan", "arguments": {}, "result": "{}"}]
    (tmp_path / "xlog" / "a__1--1.jsonl").write_text("\n".join(json.dumps(x) for x in lines))
    got = H._stage_calls(tmp_path, "a/1#1", [{"tool_calls": [1]}, {"tool_calls": [1, 2]}])  # the counts recorded would split them wrongly
    assert [[c["tool"] for c in g] for g in got] == [["run_study", "check_plan"], ["get_rows"]]
    old = [{k: v for k, v in x.items() if k != "stage"} for x in lines]  # a log from before the stage was written: split by count
    (tmp_path / "xlog" / "a__1--2.jsonl").write_text("\n".join(json.dumps(x) for x in old))
    assert [len(g) for g in H._stage_calls(tmp_path, "a/1#2", [{"tool_calls": [1]}, {"tool_calls": [1, 2]}])] == [1, 2]


def test_a_sealed_run_is_not_continued_on_other_code(monkeypatch):
    monkeypatch.setattr(H, "code_hash", lambda: ("b" * 64, 1))
    H._same_code({"sealed": True, "code_sha256": "b" * 64})
    H._same_code({"sealed": False, "code_sha256": "a" * 64})  # a rehearsal: its code changes freely
    with pytest.raises(SystemExit) as e:
        H._same_code({"sealed": True, "code_sha256": "a" * 64})
    assert "not continued on other code" in str(e.value)


def test_every_configuration_is_registered_on_the_same_code(tmp_path, monkeypatch):
    import argparse
    ev = tmp_path / "eval"
    ev.mkdir()
    (ev / "heldout_seal.json").write_text(json.dumps({"sha256": {"all": "x", "files": {}}}))
    monkeypatch.setattr(H, "EVAL_DIR", ev)
    monkeypatch.setattr(H, "RUN_ROOT", tmp_path / "heldout_run")  # the folder of the sealed runs, beside the evaluation's folder
    arg = lambda c, **k: argparse.Namespace(config=c, like="rules", model=None, extra=None, note=None, drop_unstarted=False, **k)  # noqa: E731
    monkeypatch.setattr(H, "code_hash", lambda: ("a" * 64, 3))
    H.cmd_register(arg("one"))
    H.cmd_register(arg("two"))
    monkeypatch.setattr(H, "code_hash", lambda: ("b" * 64, 3))
    with pytest.raises(SystemExit) as e:
        H.cmd_register(arg("three"))
    assert "--drop-unstarted" in str(e.value)
    (tmp_path / "heldout_run" / "one").mkdir(parents=True)
    (tmp_path / "heldout_run" / "one" / "state.json").write_text("{}")
    a = arg("three")
    a.drop_unstarted = True
    with pytest.raises(SystemExit) as e:  # one of them has been started: nothing can be registered on other code any more
        H.cmd_register(a)
    assert "started on other code" in str(e.value)
    (tmp_path / "heldout_run" / "one" / "state.json").unlink()
    H.cmd_register(a)
    seal = json.loads((ev / "heldout_seal.json").read_text())
    assert list(seal["configurations"]) == ["three"] and [w["config"] for w in seal["withdrawn_registrations"]] == ["one", "two"]


def test_export_marks_what_was_cut_off_and_reports_inventions_only_where_they_are_measured(tmp_path, monkeypatch):
    monkeypatch.setattr(H, "RUN_ROOT", tmp_path)
    monkeypatch.setattr(H, "code_hash", lambda: ("c" * 64, 1))
    ok = {"disposition": "answered", "reading_shown": "r", "answers": [{"headline": "h"}], "seconds": 1.0, "tools_called": ["run_study", "number_check"], "usage": {"input_tokens": 3}, "_choices": [], "_confirm": None}
    cut = {"disposition": "interrupted", "interrupted": True, "error": H.CUT_OFF, "seconds": None, "_choices": [], "_confirm": None}
    st = {"config": "x", "like": "tools-local", "kind": "app", "settings": {"engine": "tools", "model": "qwen3:8b", "extra": None}, "sealed": False, "code_sha256": "c" * 64,
          "source": {"a/1": [{"text": "one", "intent": "i"}, {"text": "two"}, {"text": "three"}], "a/2": [{"text": "solo"}]},
          "items": {"a/1": {"sid": "s", "turn": 1, "paused": False, "done": True, "interrupted": True}, "a/2": {"sid": "t", "turn": 1, "paused": False, "done": True}},
          "records": {"a/1#1": {"stages": [ok], "replies": []}, "a/1#2": {"stages": [dict(ok, disposition="asked"), cut], "replies": ["yes"]}, "a/2#1": {"stages": [ok], "replies": []}}}
    (tmp_path / "x").mkdir()
    H._save(tmp_path / "x", st)
    import argparse
    H.cmd_export(argparse.Namespace(config="x"))
    rows = [json.loads(x) for x in (tmp_path / "x" / "judge_packets.jsonl").read_text().splitlines()]
    assert [(r["key"], bool(r.get("interrupted"))) for r in rows] == [("a/1#1", False), ("a/1#2", True), ("a/1#3", True), ("a/2#1", False)]
    assert all(list(r["stage_1_what_happened"]) == list(H.STAGE_KEYS) for r in rows) and rows[2]["stage_1_what_happened"]["disposition"] == "not_reached"
    m = {x["key"]: x for x in json.loads((tmp_path / "x" / "measures.json").read_text())}
    assert m["a/1#1"]["numbers_not_from_a_tool"] is None and m["a/1#1"]["replies_not_shown_for_a_figure_no_tool_returned"] == 1  # in the application: not shown, counted
    assert m["a/1#2"]["interrupted"] and m["a/1#2"]["seconds_total"] is None and not m["a/2#1"]["interrupted"]
    meta = json.loads((tmp_path / "x" / "export_meta.json").read_text())
    assert meta["not_scored_because_the_run_was_cut_off"] == 2 and meta["exported_on_the_code_of_the_run"] is True and meta["stages_with_fields_not_foreseen"] == 0
    # what the simulated user replied in an earlier turn is part of the conversation a judge of a later turn is shown
    assert rows[2]["conversation_so_far"][1]["simulated_user_replies"] == ["yes"] and rows[1]["conversation_so_far"][0]["simulated_user_replies"] == []
    assert meta["of_which_because_the_models_server_went_away"] == 0 and meta["conversations_not_finished"] == 0 and m["a/1#1"]["input_tokens"] == 3


def test_a_model_server_that_went_away_stops_the_pass_and_records_nothing_for_the_step(monkeypatch):
    """With the local server gone, every remaining turn came back in a second as an error (or, for the earlier reader, read
    by the rules instead and looking like an answer): the rest of a set that is scored once would have been recorded as
    the configuration's own failures."""
    nb = _Notebook(monkeypatch)
    gone = {"disposition": "error", "error": "The model could not be used: could not reach Ollama: ConnectError. Nothing was guessed.", "seconds": 0.1, "_choices": [], "_confirm": None}
    monkeypatch.setattr(H, "_view", lambda agent, sid, since, store, seconds: dict(gone) if nb.posted[-1][1] == "two" else {"disposition": "answered", "seconds": 0.1, "_choices": [], "_confirm": None})
    st = _state(["one", "two", "three"])
    st["settings"] = {"engine": "tools", "model": "qwen3:8b"}
    with pytest.raises(H.ModelDown):
        H._run_item(None, None, st, "a/1")
    it = st["items"]["a/1"]
    assert it["attempting"]["turn"] == 1 and "a/1#2" in st["records"] and st["records"]["a/1#2"]["stages"] == [], "nothing is written down for the step that met the outage"
    assert "could not be reached" in it["attempting"]["model_server"], "the cause stays with the mark of the step"
    monkeypatch.setattr(H, "_view", lambda agent, sid, since, store, seconds: {"disposition": "answered", "seconds": 0.1, "_choices": [], "_confirm": None})
    H._run_item(None, None, st, "a/1")  # the server is back: the step had reached the conversation, so it is not repeated
    assert [t for _, t in nb.posted] == ["one", "two"] and it["interrupted"] and it["done"]
    assert it["model_server_went_away"] and st["records"]["a/1#2"]["stages"][-1]["error"] == H.SERVER_GONE, "counted apart from a run that was stopped"
    # the earlier reader says the same thing inside an answer that the rules then gave
    fell_back = {"disposition": "answered", "other_text_shown": ["The language model (granite3.3:8b) did not return a usable interpretation (could not reach Ollama: ConnectError). The built-in interpreter read this request instead."]}
    assert H._unreachable(fell_back) and not H._unreachable({"disposition": "error", "error": "The model could not be used: Ollama did not answer within 180s."})
    assert H._unreachable({"error": "Ollama: model or endpoint not found (model 'x' not found)"})
    # a configuration with no model never stops for this
    st2 = _state(["one"])
    st2["settings"] = {"engine": "rules", "model": None}
    monkeypatch.setattr(H, "_view", lambda *a, **k: dict(gone))
    H._run_item(None, None, st2, "a/1")
    assert st2["items"]["a/1"]["done"] and H._model_up(st2)


def test_a_connection_failure_seen_under_the_application_stops_the_pass_whatever_it_showed(monkeypatch):
    """Found with a dead model address: the earlier reader handed the message to the rules and ANSWERED, and the tool agent
    said that no model was set up; neither said that the server could not be reached, so the text shown cannot be the test."""
    from strata.ai import llm as L
    from strata.ai import toolchat as TC
    monkeypatch.setattr(L, "_http", L._http)  # put back after the test: the watch replaces both
    monkeypatch.setattr(TC, "_ollama_capabilities", TC._ollama_capabilities)
    real = L._http
    H._watch_model_server()
    assert L._http is not real
    H._watch_model_server()  # once is enough: asking again changes nothing
    nb = _Notebook(monkeypatch)

    def call_the_model(*a, **k):
        try:  # the application catches the failure and carries on with the rules
            L._http("POST", "http://127.0.0.1:9/api/chat", headers={}, body={}, timeout=0.5, provider="Ollama", retries=0)
        except L.LLMError:
            pass
        return {"disposition": "answered", "seconds": 0.1, "_choices": [], "_confirm": None}
    monkeypatch.setattr(H, "_view", call_the_model)
    st = _state(["one", "two"])
    st["settings"] = {"engine": "rules", "model": "granite3.3:8b"}
    with pytest.raises(H.ModelDown) as e:
        H._run_item(None, None, st, "a/1")
    assert "could not reach Ollama" in str(e.value) and st["records"]["a/1#1"]["stages"] == [] and st["items"]["a/1"]["attempting"]
    # a call that got no answer in time is the configuration's own result: recorded, and counted
    def slow(*a, **k):
        H.SLOW.append("Ollama did not answer within 180s")
        return {"disposition": "error", "error": "The model could not be used: Ollama did not answer within 180s.", "seconds": 180.0, "_choices": [], "_confirm": None}
    monkeypatch.setattr(H, "_view", slow)
    st = _state(["one"])
    st["settings"] = {"engine": "tools", "model": "qwen3:8b"}
    H._run_item(None, None, st, "a/1")
    assert st["records"]["a/1#1"]["stages"][0]["_model_calls_without_an_answer_in_time"] == 1 and st["items"]["a/1"]["done"]



# ---------------------------------------------------------------- found by the second review, before the first held-out run
def _sealed(tmp_path, monkeypatch, items=2):
    """A made-up sealed set in folders of its own: the questions, their seal, and the folder of the sealed runs."""
    from strata.ai import eval_v10 as E
    ev = tmp_path / "eval"
    (ev / "heldout").mkdir(parents=True)
    for name in ("a", "b"):
        (ev / "heldout" / f"{name}.jsonl").write_text("".join(json.dumps({"id": f"{name}{i}", "turns": [{"text": f"{name} {i}", "intent": "i", "expected": "answer"}]}) + "\n" for i in range(items)))
    (ev / "heldout_seal.json").write_text(json.dumps({"sha256": E.seal(sorted((ev / "heldout").glob("*.jsonl"))), "total": {"items": 2 * items, "turns": 2 * items}, "configurations": "none yet"}))
    monkeypatch.setattr(H, "EVAL_DIR", ev)
    monkeypatch.setattr(H, "RUN_ROOT", tmp_path / "heldout_run")
    monkeypatch.setattr(H, "code_hash", lambda: ("a" * 64, 3))
    return ev


def _reg(config, **k):
    import argparse
    return argparse.Namespace(**{"config": config, "like": "rules", "model": None, "extra": None, "note": None, "drop_unstarted": False, **k})


def _go(config, **k):
    import argparse
    return argparse.Namespace(**{"config": config, "like": None, "model": None, "extra": None, "source": None, "sample": None, **k})


def test_the_sealed_set_is_started_whole_or_not_at_all(tmp_path, monkeypatch):
    """The check read `the hash of them all differs AND a file present is wrong`: with a sealed file missing, or the folder
    empty, every file present still matched, and a configuration's one run was started on a part of the set, or on nothing."""
    ev = _sealed(tmp_path, monkeypatch)
    H.cmd_register(_reg("one"))
    b = ev / "heldout" / "b.jsonl"
    kept = b.read_text()
    b.unlink()
    with pytest.raises(SystemExit) as e:  # a sealed file is missing
        H.cmd_start(_go("one"))
    assert "do not match their seal" in str(e.value) and not (tmp_path / "heldout_run" / "one" / "state.json").exists()
    b.write_text(kept.replace("b 0", "b 0."))
    with pytest.raises(SystemExit) as e:  # a sealed file was changed
        H.cmd_start(_go("one"))
    assert "do not match their seal" in str(e.value)
    b.write_text(kept)
    with pytest.raises(SystemExit) as e:  # a part of the set: a rehearsal's option
        H.cmd_start(_go("one", sample=1))
    assert "--sample" in str(e.value) and not (tmp_path / "heldout_run" / "one" / "state.json").exists()
    H.cmd_start(_go("one"))
    st = json.loads((tmp_path / "heldout_run" / "one" / "state.json").read_text())
    assert st["sealed"] and len(st["items"]) == 4
    seal = json.loads((ev / "heldout_seal.json").read_text())
    assert seal["configurations"]["one"]["started_at"], "written beside the registration"
    import shutil
    shutil.rmtree(tmp_path / "heldout_run" / "one")
    with pytest.raises(SystemExit) as e:  # its folder is gone: it was started all the same
        H.cmd_start(_go("one"))
    assert "was started on the sealed set" in str(e.value)
    # the seal counts the items and turns too
    seal["total"]["turns"] = 5
    (ev / "heldout_seal.json").write_text(json.dumps(seal))
    H.cmd_register(_reg("two"))
    with pytest.raises(SystemExit) as e:
        H.cmd_start(_go("two"))
    assert "number of items and turns" in str(e.value)
    assert json.loads((ev / "heldout_seal.json").read_text())["configurations"]["two"]["registered_after_these_were_started"] == ["one"]


def test_other_questions_never_touch_the_sealed_questions_or_the_folder_of_their_runs(tmp_path, monkeypatch):
    """`--source` alone decided that a run was not sealed: pointed at the sealed folder it ran the sealed questions with no
    seal check, no registration and no code check, and without STRATA_HELDOUT_ROOT it wrote into the sealed runs' folder."""
    ev = _sealed(tmp_path, monkeypatch)
    with pytest.raises(SystemExit) as e:
        H.cmd_start(_go("x", like="rules", source=str(ev / "heldout")))
    assert "sealed questions" in str(e.value)
    other = tmp_path / "other"
    other.mkdir()
    (other / "copy.jsonl").write_text((ev / "heldout" / "a.jsonl").read_text())
    with pytest.raises(SystemExit) as e:  # a copy of a sealed file under another name
        H.cmd_start(_go("x", like="rules", source=str(other)))
    assert "sealed questions" in str(e.value)
    (other / "copy.jsonl").write_text(json.dumps({"id": "q1", "turns": [{"text": "a seen question"}]}) + "\n")
    with pytest.raises(SystemExit) as e:  # other questions, but in the folder of the sealed runs
        H.cmd_start(_go("x", like="rules", source=str(other)))
    assert "kept apart" in str(e.value) and not (tmp_path / "heldout_run" / "x").exists()
    monkeypatch.setattr(H, "RUN_ROOT", tmp_path / "rehearsal")
    H.cmd_start(_go("x", like="rules", source=str(other)))
    st = json.loads((tmp_path / "rehearsal" / "x" / "state.json").read_text())
    assert st["sealed"] is False and list(st["items"]) == ["copy/q1"]
    with pytest.raises(SystemExit) as e:  # and the sealed set's own file is not written from a rehearsal's folder
        H.cmd_register(_reg("y"))
    assert "STRATA_HELDOUT_ROOT" in str(e.value)


def test_a_configuration_that_was_started_counts_as_started_whatever_became_of_its_folder(tmp_path, monkeypatch):
    ev = _sealed(tmp_path, monkeypatch)
    H.cmd_register(_reg("one"))
    H.cmd_start(_go("one"))
    import shutil
    shutil.rmtree(tmp_path / "heldout_run" / "one")
    monkeypatch.setattr(H, "code_hash", lambda: ("b" * 64, 3))
    with pytest.raises(SystemExit) as e:
        H.cmd_register(_reg("two", drop_unstarted=True))
    assert "started on other code" in str(e.value) and "one" in json.loads((ev / "heldout_seal.json").read_text())["configurations"]


def _outside(tmp_path, monkeypatch, item=None, records=None):
    import time
    monkeypatch.setattr(H, "RUN_ROOT", tmp_path)
    st = {"config": "x", "like": "tools-claude", "kind": "external", "settings": {"engine": "mcp", "model": None, "extra": None}, "sealed": False, "code_sha256": "c" * 64,
          "source": {"a/1": [{"text": "how often did it close higher"}]},
          "items": {"a/1": {"sid": None, "turn": 0, "paused": False, "done": False, "in_flight": time.time(), "handed_out": 1, **(item or {})}},
          "records": records or {"a/1#1": {"stages": [], "replies": []}}}
    (tmp_path / "x").mkdir()
    H._save(tmp_path / "x", st)
    return tmp_path / "x"


def test_a_reply_is_not_taken_while_a_tool_call_of_its_turn_is_still_running(tmp_path, monkeypatch):
    """A call that returned after the reply was handed in was logged under a stage already written down without it: the
    judges' record of the stage lacked a plan that the export then counted as returned to the assistant."""
    import argparse
    import os
    import subprocess
    import sys
    import time
    d = _outside(tmp_path, monkeypatch)
    (tmp_path / "reply.txt").write_text("I could not work that out.")
    (d / "xrun").mkdir()
    mine = d / "xrun" / f"a__1--1.{os.getpid()}"  # as `xtool` leaves it from before its call until the result is in the log
    mine.write_text(str(time.time()))
    a = argparse.Namespace(config="x", key="a/1#1", kind="decline", file=str(tmp_path / "reply.txt"))
    with pytest.raises(SystemExit) as e:
        H.cmd_xsubmit(a)
    assert "has not returned yet" in str(e.value) and json.loads((d / "state.json").read_text())["records"]["a/1#1"]["stages"] == []
    mine.unlink()
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait()
    stale = d / "xrun" / f"a__1--1.{gone.pid}"  # the caller of that call was stopped: nothing is running
    stale.write_text(str(time.time()))
    (d / "xrun" / f"a__2--1.{os.getpid()}").write_text(str(time.time()))  # another turn's call does not hold this one back
    H.cmd_xsubmit(a)
    assert not stale.exists() and json.loads((d / "state.json").read_text())["records"]["a/1#1"]["stages"][0]["disposition"] == "declined"


def test_the_users_reply_reaches_the_outside_assistant_once(tmp_path, monkeypatch, capsys):
    import argparse
    asked = {"disposition": "asked", "assistant_wrote": "Which ticker?", "tool_calls": [], "plans_run": [], "_choices": [], "_confirm": None}
    _outside(tmp_path, monkeypatch, item={"in_flight": None, "handed_out": None, "reply_waiting": {"said": "SPY", "how": "say"}},
             records={"a/1#1": {"stages": [asked], "replies": ["SPY"]}})
    H.cmd_xnext(argparse.Namespace(config="x", part=None))
    out = json.loads(capsys.readouterr().out)["next"]
    assert out["user_message"] == "SPY"
    assert out["this_turn_so_far"]["messages"] == [{"user": "how often did it close higher"}, {"assistant": "Which ticker?"}], "the reply is the message itself: it is not shown a second time"


def test_a_turn_handed_out_with_nothing_written_down_is_not_a_turn_recorded(tmp_path, monkeypatch, capsys):
    import argparse
    _outside(tmp_path, monkeypatch)
    H.cmd_status(argparse.Namespace(config="x", part=None, json=True))
    assert json.loads(capsys.readouterr().out)["turns_recorded"] == 0


def test_a_reply_does_not_hang_behind_a_pass_and_is_not_applied_inside_the_command_on_the_sealed_set(tmp_path, monkeypatch):
    import argparse
    monkeypatch.setattr(H, "RUN_ROOT", tmp_path)
    monkeypatch.setattr(H, "REPLY_WAIT", 0.6)
    monkeypatch.setattr(H, "code_hash", lambda: ("c" * 64, 1))
    waits = {"disposition": "asked", "question_or_message_shown": "Which?", "_choices": [], "_confirm": None}
    st = {"config": "x", "like": "rules", "kind": "app", "settings": {"engine": "rules", "model": None, "extra": None}, "sealed": True, "code_sha256": "c" * 64,
          "source": {"a/1": [{"text": "one"}]}, "items": {"a/1": {"sid": "s", "turn": 0, "paused": True, "done": False}}, "records": {"a/1#1": {"stages": [waits], "replies": []}}}
    d = tmp_path / "x"
    d.mkdir()
    H._save(d, st)
    a = argparse.Namespace(config="x", key="a/1#1", confirm=False, option=None, say="SPY")
    with H._locked(d):  # a pass holds the configuration's lock from its first item to its last
        with pytest.raises(SystemExit) as e:
            H.cmd_reply(a)
    assert "NOT taken" in str(e.value) and json.loads((d / "state.json").read_text())["records"]["a/1#1"]["replies"] == []
    monkeypatch.setenv("STRATA_HELDOUT_INLINE_REPLY", "1")
    with pytest.raises(SystemExit) as e:
        H.cmd_reply(a)
    assert "for rehearsals" in str(e.value) and json.loads((d / "state.json").read_text())["records"]["a/1#1"]["replies"] == []
    monkeypatch.delenv("STRATA_HELDOUT_INLINE_REPLY")
    H.cmd_reply(a)
    now = json.loads((d / "state.json").read_text())
    assert now["records"]["a/1#1"]["replies"] == ["SPY"] and now["items"]["a/1"]["reply_to_apply"] == {"kind": "say", "text": "SPY"}


def test_a_result_shown_before_a_question_or_an_error_stays_in_what_the_judges_and_the_user_are_given(monkeypatch):
    """The tool agent puts every plan already run in the turn above a question, a decline, a new plan that waits or an error.
    Only its LAST message was read, so the answer card and the record of what was computed vanished from the packet, although
    the error text itself said `the result above was calculated before that and stands as shown`."""
    from strata.api import db
    plan = {"kind": "study", "status": "confirmed", "result_id": None, "reading": "SPY, how often it closed higher", "assumptions": ["the whole stored period"], "conventions": ["close: the 16:00 print"], "json": {"kind": "study"}}
    result = {"id": 5, "role": "assistant", "kind": "result", "content": {"engine": "tools", "text": "On 16 of 32 sessions (50.0%).", "plan": plan,
                                                                             "answer": {"headline": "On 16 of 32 sessions (50.0%).", "check": {"status": "agrees", "text": "ok"}, "withheld": False}}}
    trace = [{"tool": "run_study", "summary": "confirmed", "ok": True}, {"tool": "get_rows", "summary": "get_rows(result_id=\"r1\")", "ok": True, "arguments": {"result_id": "r1"}, "returned": {"total": 32, "first_rows": [{"date": "2025-01-02"}]}},
             {"tool": "get_trades", "summary": "get_trades: No trades are stored", "ok": False}]
    tail = {"engine": "tools", "trace": trace, "usage": {"input_tokens": 9}, "model": "ollama:qwen3:8b"}
    monkeypatch.setattr(H, "_kit", lambda agent: None)
    for last, disp in (({"id": 6, "role": "assistant", "kind": "text", "content": {**tail, "text": "For which year?", "clarify": True, "options": [{"label": "2025"}]}}, "asked"),
                       ({"id": 6, "role": "assistant", "kind": "error", "content": {**tail, "text": "The model made too many tool calls. The result above was calculated before that and stands as shown."}}, "error"),
                       ({"id": 6, "role": "assistant", "kind": "text", "content": {**tail, "text": "That cannot be calculated here.", "declined": True}}, "declined"),
                       ({"id": 6, "role": "assistant", "kind": "text", "content": {**tail, "text": "Check this.", "reading": "QQQ instead", "plan": {"waiting": True, "kind": "study", "json": {"kind": "study", "symbol": "QQQ"}, "reading": "QQQ instead"}}}, "waiting")):
        monkeypatch.setattr(db, "list_messages", lambda sid, last=last: [result, last])
        v = H.view_tools(None, "s", 5, 2.0)
        assert v["disposition"] == disp and v["answers"][0]["headline"].startswith("On 16 of 32") and v["technical_record_of_what_was_computed"][0]["reading_by_strata"] == plan["reading"], disp
        assert v["usage"] == {"input_tokens": 9}
        # a lookup in the form an outside assistant's is given in; one recorded before that form existed keeps its one line
        assert v["lookups"] == [{"tool": "get_rows", "arguments": {"result_id": "r1"}, "returned": {"total": 32, "first_rows": [{"date": "2025-01-02"}]}},
                                {"tool": "get_trades", "arguments": None, "returned": "an error: get_trades: No trades are stored"}]
        j = H._judge_view(None, {"kind": "app"}, v)
        assert list(j) == list(H.STAGE_KEYS) and j["answers"][0]["headline"] and j["technical_record_of_what_was_computed"] and j["lookups_of_earlier_results"] == v["lookups"]
        if disp == "waiting":  # the reading on screen is the waiting plan's; what was computed before it and what would be are both there
            assert v["reading_shown"] == "QQQ instead" and j["technical_record_of_what_would_be_computed"][0]["plan"] == {"kind": "study", "symbol": "QQQ"}
        else:
            assert v["reading_shown"] == plan["reading"]


def test_withheld_means_one_thing_for_every_arrangement():
    """The measure was `any plan of any stage came back withheld` for the outside assistant (so a plan corrected and then
    confirmed in the same turn still counted, and the turn was taken out of the research completed), the final card's flag for
    the tool agent, and never set for the earlier application even when its answer was headed `Unconfirmed`."""
    run = lambda *status: {"disposition": "answered", "assistant_wrote": "x", "plans_run": [{"status": s} for s in status]}  # noqa: E731
    assert H._withheld([run("withheld", "confirmed")]) is False  # corrected and confirmed: the figures shown were confirmed
    assert H._withheld([run("withheld")]) is True and H._withheld([run("withheld", "withheld")]) is True
    assert H._withheld([run("withheld"), run()]) is True  # the last stage ran nothing: the figures are those of the stage before
    assert H._withheld([run("withheld"), run("confirmed")]) is False and H._withheld([run()]) is False and H._withheld([]) is False
    card = lambda **a: {"disposition": "answered", "answers": [{"headline": "h", **a}]}  # noqa: E731
    assert H._withheld([card(withheld_as_unconfirmed=True)]) is True and H._withheld([card(withheld_as_unconfirmed=False)]) is False
    assert H._withheld([card(independent_check={"status": "differs", "text": "Unconfirmed"})]) is True  # the earlier application says it this way
    assert H._withheld([card(independent_check={"status": "agrees"})]) is False
    assert H._withheld([card(withheld_as_unconfirmed=True, failed=True), ]) is False  # a failed card shows no figures at all
    assert H._withheld([card(withheld_as_unconfirmed=True), {"disposition": "interrupted", "interrupted": True}]) is True


def test_the_earlier_applications_record_holds_settings_and_first_trades_never_its_own_tags():
    """Its record for a question, a wait or a decline was only {"response": "clarify"} or {"response": "flag"}: a tag of the
    scorer, shown to the judges as `what would be computed`. And its backtests came without the first trades the rubric
    gives the judges for every arrangement."""
    v = lambda disp, tech, **more: H._judge_view(None, {"kind": "app"}, {"disposition": disp, "technical_summary_of_what_was_set_up": tech, **more})  # noqa: E731
    asked = v("asked", {"response": "clarify", "alternative": False})
    assert asked["technical_record_of_what_would_be_computed"] is None and asked["technical_record_of_what_was_computed"] is None
    flagged = v("answered", {"response": "flag"}, answers=[{"headline": "36 configurations were evaluated"}])
    assert flagged["technical_record_of_what_was_computed"] is None
    trades = [{"trade": 1, "entry": "2025-01-02T10:00", "exit": "2025-01-02T15:55", "legs": ["sell 1 2025-01-02 590 put @ 1.2 -> 0.4"]}]
    ran = v("answered", {"response": "ran", "type": "strategy", "structure": "short_put", "dte": 0, "first_trades": trades})
    assert ran["technical_record_of_what_was_computed"] == [{"type": "strategy", "structure": "short_put", "dte": 0, "first_trades": trades}]
    failed = v("error", {"response": "ran", "type": "strategy"}, answers=[{"headline": "The run failed", "failed": True}])
    assert failed["technical_record_of_what_was_computed"] == [{"type": "strategy"}], "a run that executed and failed did run: its settings are what was computed"
    waits = v("waiting", {"response": "ran", "type": "strategy", "structure": "long_call"})
    assert waits["technical_record_of_what_would_be_computed"] == [{"type": "strategy", "structure": "long_call"}] and waits["technical_record_of_what_was_computed"] is None


def test_the_first_trades_of_the_earlier_applications_backtests_are_read_in_the_plan_tools_form(monkeypatch):
    from strata.api import results as RS
    stored = {"run1": [{"id": i, "entry_time": "2025-01-02T10:00", "exit_time": "2025-01-02T15:55", "exit_reason": "time", "units": 1, "pnl": 12.345, "entry_spot": 590.1, "exit_spot": 591.0,
                        "legs": [{"kind": "option", "side": "sell", "contracts": 1, "expiration": "2025-01-02", "strike": 585.0, "right": "P", "entry_price": 1.2, "exit_price": 0.4}]} for i in range(1, 9)]}
    monkeypatch.setattr(RS, "load_trades", lambda rid: stored.get(rid, []))
    msgs = [{"kind": "text", "content": {"text": "..."}}, {"kind": "result", "content": {"run_id": "run1", "run_ids": ["run1"], "label": "short put"}}, {"kind": "result", "content": {"run_id": "a-study"}}]
    got = H._first_trades(msgs)
    assert len(got) == 5 and got[0] == {"trade": 1, "entry": "2025-01-02T10:00", "exit": "2025-01-02T15:55", "exit_reason": "time", "units": 1, "pnl": 12.35, "entry_underlying": 590.1, "exit_underlying": 591.0,
                                        "legs": ["sell 1 2025-01-02 585 put @ 1.2 -> 0.4"]}
    assert H._first_trades(msgs[:1]) is None and H._first_trades([msgs[2]]) is None  # a study has no trades


def test_the_models_name_is_taken_out_of_what_a_judge_reads_and_out_of_nothing_else():
    st = {"settings": {"model": "qwen3:8b"}}
    shown = {"error": "The model (ollama:qwen3:8b) wrote 4 plans that could not be used. Ollama did not answer within 180s.", "qwen3_is_not_a_field": ["qwen3:8b", {"x": "qwen3"}], "n": 3}
    assert H._no_model_name(shown, st) == {"error": "The model (MODEL) wrote 4 plans that could not be used. the model's server did not answer within 180s.", "qwen3_is_not_a_field": ["MODEL", {"x": "MODEL"}], "n": 3}
    assert H._no_model_name(shown, {"settings": {"model": None}}) == shown  # an arrangement with no model of its own: nothing is touched


def test_a_lookup_is_given_to_the_judges_in_one_form_by_every_arrangement():
    from strata.ai import toolagent as TA
    assert TA.LOOKUP_TOOLS == H.LOOKUPS
    r = {"result_id": "r1", "status": "confirmed", "total": 40, "returned": 20, "rows": [{"date": f"2025-01-{i:02d}", "values": [i]} for i in range(1, 21)]}
    want = {"result_id": "r1", "status": "confirmed", "total": 40, "returned": 20, "first_rows": r["rows"][:3]}
    assert TA.returned_excerpt(r) == want
    outside = H._lookups([{"tool": "get_rows", "arguments": {"result_id": "r1"}, "result": json.dumps(r), "is_error": False}, {"tool": "run_study", "arguments": {}, "result": "{}"}])
    assert outside == [{"tool": "get_rows", "arguments": {"result_id": "r1"}, "returned": want}]
    assert TA.returned_excerpt({"error": {"kind": "not_found", "message": "no such result"}}).startswith("an error: ")


# ----------------------------------------------------------------------------- V11, after the evaluation: R6 of the second review
def _withheld_kit(tmp_path, monkeypatch):
    """A real toolkit on a store of 42 sessions whose audit fails "exits" on one trade, so that every backtest it runs is withheld."""
    from datetime import date

    from strata.core import calendar as cal
    from strata.plan import backtest as B
    from strata.plan import toolkit as T
    from strata.plan.worker import Inline
    from tests.test_v11_backtest import make_store
    real = B._default_auditor()

    def changed(*a, **kw):
        out = dict(real(*a, **kw))
        out["checks"] = [dict(c, ok=False, failed=1) if c.get("name") == "exits" else dict(c) for c in out.get("checks") or []]
        return out
    monkeypatch.setattr(B, "_default_auditor", lambda: changed)
    st = make_store(tmp_path / "m42", days=cal.trading_days(date(2024, 3, 1), date(2024, 4, 30)))
    return T.Toolkit(store=st, results=tmp_path / "plan_results", runner=Inline(st.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results")


def _assert_withheld_record(b: dict) -> None:
    from strata.plan import toolkit as T
    assert b["status"] == "withheld" and b["verification"]["agree"] is False and [f["name"] for f in b["verification"]["failed"]] == ["exits"]
    for k in ("period_tested", "entries", "prices", "figures_by_strata", "first_trades"):
        assert b[k] == H.WITHHELD_HERE, (k, b[k])  # never null, which reads as "nothing was tested"
    un = b["unconfirmed"]
    assert list(un)[0] == "what_this_is" and un["what_this_is"] == T.UNCONFIRMED
    assert un["period"]["tested"]["sessions"] == 42 and un["entries"]["trades"] == 42 and un["figures"]["trades"] == 42 and un["prices"]["used"]
    assert un["first_trades"]["warning"] == T.TRADES_WITHHELD and un["first_trades"]["total"] == 42 and len(un["first_trades"]["trades"]) == 5
    assert un["first_trades"]["trades"][0]["trade"] == 1 and "pnl" in un["first_trades"]["trades"][0]


def test_the_technical_record_of_a_withheld_result_says_it_is_withheld_and_keeps_its_values_under_unconfirmed(tmp_path, monkeypatch):
    """R6 of the second review: since the toolkit hands a withheld result's values over only under `unconfirmed`, the judges'
    record showed its period, entries, prices and figures as null while listing its first trades with no warning. It now says the
    result is withheld, keeps the failed check, and holds the values, the first trades and get_trades' warning under `unconfirmed`,
    in the in-application record (_technical) and in an outside assistant's (_plans_run, _judge_view)."""
    from strata.plan import toolkit as T
    from tests.test_v11_toolkit_backtest import bt
    kit = _withheld_kit(tmp_path, monkeypatch)
    r = kit.call("run_backtest", {"plan": bt()})
    assert r["status"] == "withheld"
    tech = H._technical(kit, {"kind": "backtest", "status": "withheld", "result_id": r["result_id"], "json": bt(), "reading": r["reading"], "assumptions": []})
    _assert_withheld_record(tech)
    # an outside assistant's run, from the result its call returned, as the judges are given it
    calls = [{"tool": "run_backtest", "arguments": {"plan": bt()}, "result": json.dumps(r)}]
    plans = H._plans_run(tmp_path, calls)
    assert plans[0]["unconfirmed"] == r["unconfirmed"]
    monkeypatch.setattr(T, "Toolkit", lambda **kw: kit)
    view = H._judge_view(tmp_path, {"kind": "external"}, {"disposition": "answered", "assistant_wrote": "Withheld.", "plans_run": plans}, [])
    b = view["technical_record_of_what_was_computed"][0]
    assert list(b) == list(H.PLAN_KEYS) + ["unconfirmed"]
    _assert_withheld_record(b)


def test_the_technical_record_of_a_withheld_study_keeps_its_counts_under_unconfirmed(tmp_path, monkeypatch):
    from strata.plan import toolkit as T
    from strata.plan.worker import Inline
    from tests import v11_fixture as F
    st = F.build(tmp_path)
    kit = T.Toolkit(store=st, results=tmp_path / "plan_results", runner=Inline(st.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results")
    from tests.test_v11_posteval_withheld import _second_calculation  # the second calculation drops a session, so the study is withheld
    _second_calculation(monkeypatch, lambda p, out: {**out, "selected": list(out.get("selected") or [])[:-1]})
    r = kit.call("run_study", {"plan": F.NOON})
    assert r["status"] == "withheld"
    tech = H._technical(kit, {"kind": "study", "status": "withheld", "result_id": r["result_id"], "json": F.NOON, "reading": r["reading"], "assumptions": []})
    for k in ("sessions", "conditions", "selected", "figures_by_strata"):
        assert tech[k] == H.WITHHELD_HERE
    assert "period_tested" not in tech and "first_trades" not in tech and tech["verification"]["agree"] is False
    un = tech["unconfirmed"]
    assert un["what_this_is"] == T.UNCONFIRMED and un["selected"] == r["unconfirmed"]["selected"] and set(un["figures"]) == {"first_calculation", "second_calculation"}


def test_the_technical_record_of_a_confirmed_result_has_no_unconfirmed_values(tmp_path):
    """A confirmed result is recorded as before: its values where they always were, and no `unconfirmed`."""
    from strata.plan import toolkit as T
    from strata.plan.worker import Inline
    from tests import v11_fixture as F
    st = F.build(tmp_path)
    kit = T.Toolkit(store=st, results=tmp_path / "plan_results", runner=Inline(st.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results")
    r = kit.call("run_study", {"plan": F.NOON})
    assert r["status"] == "confirmed"
    tech = H._technical(kit, {"kind": "study", "status": "confirmed", "result_id": r["result_id"], "json": F.NOON, "reading": r["reading"], "assumptions": []})
    assert "unconfirmed" not in tech and tech["selected"] == r["selected"] and tech["figures_by_strata"] == r["figures"] and tech["sessions"] == r["sessions"]
    assert "unconfirmed" not in H._plans_run(tmp_path, [{"tool": "run_study", "arguments": {"plan": F.NOON}, "result": json.dumps(r)}])[0]
