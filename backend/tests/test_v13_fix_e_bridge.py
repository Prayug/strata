"""V13 fixes (ai-bridge-3, -7, -8, -9): how a Claude Code turn ends (strata.ai.claude_code).

The program run here is a stand-in written into the test's folder (it prints the lines of the stream format it is given in
standin.json); it is NOT the real Claude Code, so these tests prove the bridge's plumbing only.

- ai-bridge-3: whatever raises while a turn is being finished (its figures check, the line it prints on a pipe whose reader has
  gone), the turn is marked finished: before, it stayed "running" for the life of the process and refused every follow-up.
- ai-bridge-7: a failure is called a usage limit or a sign-in problem only when the program says so, not because one request was
  retried (the bridge's own diagnostic names the retry) or a line of its error output says "authentication" in passing.
- ai-bridge-8: a program that stays alive after its complete answer is ended, and the turn kept as done, without waiting for the
  time limit; Stop on such a turn ends it at once.
- ai-bridge-9: a Stop pressed while `claude auth status` is still answering is acted on at once."""
from __future__ import annotations

import json
import sys
import time

import pytest

from strata.ai import claude_code as CC
from tests.test_v12_claude_code import cc, wait, wait_for  # noqa: F401  (fixture)
from tests.test_v2_research import tmp_settings  # noqa: F401  (fixture)

PROGRAM = r'''#!{python}
"""A stand-in for the claude program: prints the lines it is given. Never the real program."""
import json, os, sys, time
here = os.path.dirname(os.path.abspath(__file__))
cfg = json.load(open(os.path.join(here, "lines.json")))
args = sys.argv[1:]
if args[:1] == ["--version"]:
    print("9.9.9 (Stand-in)"); sys.exit(0)
if args[:2] == ["auth", "status"]:
    time.sleep(cfg.get("auth_seconds", 0))
    print(json.dumps({"loggedIn": True})); sys.exit(0)
sys.stdin.read()
sess = args[args.index("--session-id") + 1] if "--session-id" in args else args[args.index("--resume") + 1]
print(json.dumps({"type": "system", "subtype": "init", "session_id": sess, "model": "stand-in",
                  "mcp_servers": [{"name": "strata", "status": "connected"}]}), flush=True)
for x in cfg.get("stderr", []):
    sys.stderr.write(x + "\n"); sys.stderr.flush()
for o in cfg.get("lines", []):
    print(json.dumps(o), flush=True)
time.sleep(cfg.get("linger", 0))
sys.exit(cfg.get("exit", 0))
'''


def program(folder, **cfg) -> None:
    from strata.api.settings import set_setting
    p = folder / "lines_claude.py"
    p.write_text(PROGRAM.replace("{python}", sys.executable))
    p.chmod(0o755)
    (folder / "lines.json").write_text(json.dumps(cfg))
    set_setting("claude_code.path", str(p))
    CC.forget_status()


def success(text: str) -> dict:
    return {"type": "result", "subtype": "success", "is_error": False, "result": text}


MAX_TURNS = {"type": "result", "subtype": "error_max_turns", "is_error": True, "result": ""}


# ----------------------------------------------------------------------------- ai-bridge-3
def test_a_turn_whose_figures_check_raises_is_finished_and_kept_as_its_answer(cc, monkeypatch):  # noqa: F811
    program(cc, lines=[success("It rose 51.2% of the time.")])
    monkeypatch.setattr(CC, "figures_check", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("injected")))
    sid = CC.start("q")["conversation"]
    t = wait(sid, 20)["turns"][0]
    assert t["status"] == "done" and t["text"] == "It rose 51.2% of the time." and t["figures_check"] is None
    assert CC.running_count() == 0 and [e["type"] for e in CC._RUNS[sid]["events"]][-1] == "done"
    program(cc, lines=[success("Fine.")])
    CC.start("a follow-up", sid)  # accepted: the conversation is not held busy
    assert wait(sid, 20)["turns"][1]["status"] == "done"


def test_a_failed_turn_whose_printed_line_meets_a_closed_pipe_is_finished(cc, monkeypatch):  # noqa: F811
    class Gone:
        def write(self, s):
            raise BrokenPipeError(32, "Broken pipe")

        def flush(self):
            raise BrokenPipeError(32, "Broken pipe")
    program(cc, lines=[MAX_TURNS], exit=1)
    monkeypatch.setattr(sys, "stdout", Gone())
    sid = CC.start("q")["conversation"]
    wait_for(lambda: CC._RUNS[sid]["finished"], 20)
    monkeypatch.undo()
    t = CC.conversation(sid)["turns"][0]
    assert t["status"] == "failed" and not CC.conversation(sid)["running"] and CC.running_count() == 0


def test_a_turn_whose_storing_raises_is_finished_and_stored_as_failed_later(cc, monkeypatch):  # noqa: F811
    program(cc, lines=[success("Done.")])
    real = CC._store_turn
    calls = {"n": 0}

    def store(run, stored, tries=3):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("injected")
        return real(run, stored, tries)
    monkeypatch.setattr(CC, "_store_turn", store)
    sid = CC.start("q")["conversation"]
    wait_for(lambda: CC._RUNS[sid]["finished"], 20)
    t = CC.conversation(sid)["turns"][0]
    assert t["status"] == "failed" and "could not complete this turn" in t["error"]["message"]


# ----------------------------------------------------------------------------- ai-bridge-7
def test_one_retried_request_does_not_make_a_later_failure_a_usage_limit(cc):  # noqa: F811
    program(cc, lines=[{"type": "system", "subtype": "api_retry", "attempt": 1, "error": "rate_limit"},
                       {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed", "utilization": 0.12, "rateLimitType": "five_hour"}},
                       MAX_TURNS], exit=1)
    t = wait(CC.start("q")["conversation"], 20)["turns"][0]
    assert t["error"]["kind"] == "failed" and "error_max_turns" in t["error"]["message"]


def test_the_word_authentication_in_passing_does_not_make_a_failure_a_sign_in_problem(cc):  # noqa: F811
    program(cc, stderr=["note: loaded authentication helper plugin"], lines=[MAX_TURNS], exit=1)
    t = wait(CC.start("q")["conversation"], 20)["turns"][0]
    assert t["error"]["kind"] == "failed"


def test_a_rejected_usage_line_is_still_a_usage_limit(cc):  # noqa: F811
    program(cc, lines=[{"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "resetsAt": 1765155600}},
                       {"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "Claude usage limit reached"}], exit=1)
    t = wait(CC.start("q")["conversation"], 20)["turns"][0]
    assert t["error"]["kind"] == "usage_limit"


# ----------------------------------------------------------------------------- ai-bridge-8
def test_a_program_that_stays_after_its_complete_answer_is_ended_and_the_answer_kept(cc, monkeypatch):  # noqa: F811
    monkeypatch.setattr(CC, "ANSWERED_EXIT_SECONDS", 1.0)
    program(cc, lines=[success("All done.")], linger=120)
    sid = CC.start("q")["conversation"]
    t0 = time.monotonic()
    t = wait(sid, 20)["turns"][0]
    assert time.monotonic() - t0 < 15 and t["status"] == "done" and t["text"] == "All done." and t["error"] is None


def test_stop_after_a_complete_answer_ends_the_lingering_program_and_keeps_the_answer(cc):  # noqa: F811
    program(cc, lines=[success("All done.")], linger=120)
    sid = CC.start("q")["conversation"]
    wait_for(lambda: CC._RUNS[sid]["answered"], 20)
    t0 = time.monotonic()
    assert CC.stop(sid) == {"stopped": False}, "the answer itself is not stopped"
    t = wait(sid, 20)["turns"][0]
    assert time.monotonic() - t0 < 10 and t["status"] == "done" and t["text"] == "All done."


# ----------------------------------------------------------------------------- ai-bridge-9
def test_stop_during_a_slow_sign_in_check_is_acted_on_at_once(cc):  # noqa: F811
    program(cc, auth_seconds=8, lines=[success("never")])
    sid = CC.start("q")["conversation"]
    time.sleep(0.3)
    t0 = time.monotonic()
    assert CC.stop(sid) == {"stopped": True}
    t = wait(sid, 5)["turns"][0]
    assert time.monotonic() - t0 < 2 and t["status"] == "stopped" and t["error"]["kind"] == "stopped"


# ----------------------------------------------------------------------------- ai-bridge-15
def test_a_remembered_process_number_given_to_another_process_is_never_signalled(monkeypatch):
    sent = []
    monkeypatch.setattr(CC.os, "killpg", lambda pgid, sig: sent.append(("group", pgid, sig)))
    monkeypatch.setattr(CC.os, "kill", lambda pid, sig: sent.append(("pid", pid, sig)))
    monkeypatch.setattr(CC, "_started", lambda pid: {111: "Thu Dec 10 09:00:00 2026", 222: "Fri Dec 11 04:40:00 2026"}.get(pid))
    outside = {111, 222, 333}
    noted = {111: "Thu Dec 10 09:00:00 2026", 222: "Thu Dec 10 09:00:05 2026"}  # 222 has ended and its number was given again
    CC._signal_all(999, outside, 15, noted)
    assert ("pid", 111, 15) in sent and ("pid", 333, 15) in sent, "the same process, and one with no noted start time"
    assert not [x for x in sent if x[:2] == ("pid", 222)] and 222 not in outside


def test_the_start_time_of_this_process_is_read():
    import os
    assert CC._started(os.getpid()) and CC._same_process(os.getpid(), {os.getpid(): CC._started(os.getpid())})
