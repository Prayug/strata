"""V12: the bridge to the user's own Claude Code (strata.ai.claude_code).

These tests check the plumbing only: the command and the environment the program is started with, how its output stream
becomes steps, results, text and errors, stopping, the time limit, the conversation kept in the database, and the check of
figures. The program they run is a stand-in, a small Python script written into the test's folder and named in the setting
claude_code.path, which prints canned lines of the stream format. It is NOT evidence that the integration with the real
Claude Code works: that is checked by running the real program, with its owner's knowledge.
"""
from __future__ import annotations

import json
import os
import stat
import sys
import time
from pathlib import Path

import pytest

from strata.ai import claude_code as CC
from tests.test_v2_research import tmp_settings  # noqa: F401  (fixture)

RID_STUDY, RID_BT, RID_B1, RID_B2 = "48f1880a8146", "a056957201e7", "15ffe88f28b2", "b6af98490e41"
FINAL = ("The first candle agreed with the rest of the session 50.9% of the time (1,385 of 2,720 sessions). "
         "The backtest lost $2,351.90 after costs. A made-up figure of 77.7% is here. "
         "It entered at 06:35 on 2024-01-18 in 2024 with 3 positions; see 48f1880a8146.")

STANDIN = r'''#!{python}
"""A stand-in for the claude program: canned lines of the stream format. Never the real program."""
import json, os, sys, time
here = os.path.dirname(os.path.abspath(__file__))
cfg = json.load(open(os.path.join(here, "standin.json")))
args = sys.argv[1:]
if args[:1] == ["--version"]:
    print("9.9.9 (Stand-in)")
    sys.exit(0)
if args[:2] == ["auth", "status"]:
    li = cfg.get("logged_in", True)
    if li is None:
        print("something unreadable")
        sys.exit(0)
    print(json.dumps({"loggedIn": li, "authMethod": "claude.ai", "email": "owner@example.com", "orgName": "Owner Org"}))
    sys.exit(0 if li else 1)
question = sys.stdin.read()
with open(os.path.join(here, "seen.jsonl"), "a") as f:
    f.write(json.dumps({"args": args, "env": sorted(os.environ), "question": question, "cwd": os.getcwd()}) + "\n")
def out(o):
    print(o if isinstance(o, str) else json.dumps(o), flush=True)
sess = args[args.index("--session-id") + 1] if "--session-id" in args else args[args.index("--resume") + 1]
mode = cfg.get("mode", "answer")
status = "failed" if mode == "no_tools" else "pending" if mode == "pending" else "connected"
out({"type": "system", "subtype": "init", "session_id": sess, "model": "claude-stand-in", "tools": ["mcp__strata__run_study"],
     "mcp_servers": [{"name": "strata", "status": status}]})
if mode == "no_tools":
    time.sleep(30)
if mode == "slow":
    out({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Working"}}})
    time.sleep(60)
if mode == "limit":
    out({"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "resetsAt": 1765155600}})
    out({"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "Claude usage limit reached", "session_id": sess})
    sys.exit(1)
if mode == "signed_out":
    out({"type": "system", "subtype": "api_retry", "attempt": 1, "error": "authentication_failed"})
    out({"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "Invalid API key - please run /login", "session_id": sess})
    sys.exit(1)
if mode == "plain":
    out({"type": "result", "subtype": "success", "is_error": False, "result": cfg.get("final", ""), "session_id": sess})
    sys.exit(0)
if mode == "empty_final":
    out({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Streamed words."}}})
    out({"type": "result", "subtype": "success", "is_error": False, "result": "", "session_id": sess})
    sys.exit(0)
if mode == "linger":
    # the answer is complete, and the program stays a while before it ends (as it does while it closes its tools)
    out({"type": "assistant", "message": {"content": [{"type": "text", "text": cfg.get("final", "")}]}})
    out({"type": "result", "subtype": "success", "is_error": False, "result": cfg.get("final", ""), "session_id": sess})
    time.sleep(float(cfg.get("seconds", 1.5)))
    sys.exit(0)
if mode == "pending":
    # the tool server was still starting at the first line; with "tool" a tool is reached all the same ("tool_error": the
    # call fails, as one does when the tool is not there yet)
    if cfg.get("tool"):
        out({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "toolu_p", "name": "mcp__strata__list_data", "input": {}}]}})
        failed = bool(cfg.get("tool_error"))
        content = "<tool_use_error>Error: No such tool available: mcp__strata__list_data</tool_use_error>" if failed else "{}"
        out({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "toolu_p", "content": content, "is_error": failed}]}})
    words = cfg.get("pending_text", "Written words.")
    out({"type": "assistant", "message": {"content": [{"type": "text", "text": words}]}})
    out({"type": "result", "subtype": "success", "is_error": False, "result": words, "session_id": sess})
    sys.exit(0)
if mode == "spawn":
    # like the real program: it starts a server, which starts workers; one of them here even leaves the process group
    import signal, subprocess
    stubborn = "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(120)"
    polite = "import time; time.sleep(120)"
    code = stubborn if cfg.get("stubborn") else polite
    same = subprocess.Popen([sys.executable, "-c", code])  # holds this program's output open, as a child may
    apart = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.DEVNULL, start_new_session=True)
    with open(os.path.join(here, "pids.json"), "w") as f:
        json.dump({"self": os.getpid(), "same": same.pid, "apart": apart.pid}, f)
    if cfg.get("stubborn"):
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
    out({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Working"}}})
    if cfg.get("end"):
        out({"type": "result", "subtype": "success", "is_error": False, "result": "Finished.", "session_id": sess})
        time.sleep(0.5)  # a program closes its tools after the answer; it does not vanish in the same instant
        sys.exit(0)
    time.sleep(120)
    sys.exit(0)
if mode == "watch":
    # a batch of three backtests whose results are stored one by one before the tool call returns
    from datetime import datetime, timezone
    srv = json.load(open(args[args.index("--mcp-config") + 1]))["mcpServers"]["strata"]["args"]
    folder, conv = os.path.join(srv[srv.index("--data-dir") + 1], "plan_results"), srv[srv.index("--conversation") + 1]
    def save(rid, conversation, created, batch):
        head = {"result_id": rid, "kind": "backtest", "status": "confirmed", "headline": "head of " + rid, "created": created,
                "origin": {"via": "mcp", "session": "5e5510n00001", "seq": 1, "conversation": conversation, "consulted": [], "uses": [],
                           "batch": {"id": "ba7c40000001", "index": 0, "of": 3, "label": "x"} if batch else None}}
        tmp = os.path.join(folder, rid + ".head.tmp")
        with open(tmp, "w") as f:
            json.dump(head, f)
        os.replace(tmp, os.path.join(folder, rid + ".head.json"))
    now = lambda: datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    out({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "toolu_b", "name": "mcp__strata__run_backtests",
                                                        "input": {"plans": [{}, {}, {}]}}]}})
    save("c0ffee000001", "aaaaaaaaaaaa", now(), True)            # another conversation's
    save("c0ffee000002", conv, "2020-01-02T00:00:00+00:00", True)  # this conversation's, from before this turn
    time.sleep(1.5)
    save("c0ffee00000a", conv, now(), True)
    time.sleep(1.5)
    save("c0ffee00000b", conv, now(), True)
    time.sleep(1.5)
    batch = {"batch": "ba7c40000001", "results": [{"label": "a", "result_id": "c0ffee00000a"}, {"label": "b", "result_id": "c0ffee00000b"},
                                                   {"label": "c", "result_id": None, "error": {"kind": "invalid_plan"}}]}
    out({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "toolu_b", "content": json.dumps(batch)}]}})
    out({"type": "result", "subtype": "success", "is_error": False, "result": "Two of three ran.", "session_id": sess})
    sys.exit(0)
if mode == "crash":
    sys.stderr.write("Fatal: request failed with token sk-ant-abcdefghijklmnopqrstuvwxyz0123 for owner@example.com\n")
    sys.exit(2)
def delta(t):
    out({"type": "stream_event", "event": {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": t}}})
out({"type": "stream_event", "event": {"type": "message_start", "message": {}}})
delta("Let me ")
delta("run a study.")
out("this line is not JSON and must never be shown as an answer")
out({"type": "assistant", "message": {"content": [{"type": "text", "text": "Let me run a study."},
    {"type": "tool_use", "id": "toolu_1", "name": "mcp__strata__run_study", "input": {"question": "first candle", "plan": {}}}]}})
study = {"result_id": "%(study)s", "status": "confirmed", "headline": "1,385 of 2,720 sessions (50.919%%)",
         "figures": {"measure": {"type": "frequency", "k": 1385, "n": 2720, "percent": 50.91911764705882}}}
out({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "toolu_1", "content": [{"type": "text", "text": json.dumps(study)}], "is_error": False}]}})
out({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "toolu_2", "name": "mcp__strata__run_backtests", "input": {"plans": [{}, {}]}}]}})
batch = {"batch": "abcabcabcabc", "results": [{"label": "a", "result_id": "%(b1)s", "status": "confirmed"},
         {"label": "b", "result_id": "%(b2)s", "status": "confirmed", "figures": {"net_pnl": -2351.900000006}}]}
out({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "toolu_2", "content": json.dumps(batch), "is_error": False}]}})
out({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "toolu_3", "name": "mcp__strata__get_result", "input": {"result_id": "%(study)s"}}]}})
out({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "toolu_3", "content": "boom 99.99", "is_error": True}]}})
out({"type": "rate_limit_event", "rate_limit_info": {"status": "allowed_warning", "resetsAt": 1765155600, "rateLimitType": "seven_day",
     "utilization": 0.42, "overageStatus": "rejected", "isUsingOverage": False, "surpassedThreshold": 0.4,
     "unifiedWindows": {"seven_day": {"utilization": 0.42, "resetsAt": 1765155600, "status": "allowed_warning"}}, "overageEnabled": False}})
out({"type": "stream_event", "event": {"type": "message_start", "message": {}}})
final = cfg.get("final", "")
for i in range(0, len(final), 40):
    delta(final[i:i + 40])
out({"type": "result", "subtype": "success", "is_error": False, "result": final, "session_id": sess, "duration_ms": 10, "num_turns": 4,
     "total_cost_usd": 0.0, "usage": {}, "permission_denials": []})
''' % {"study": RID_STUDY, "b1": RID_B1, "b2": RID_B2}


def make_standin(folder: Path, **cfg) -> Path:
    p = folder / "fake_claude.py"
    p.write_text(STANDIN.replace("{python}", sys.executable))
    p.chmod(p.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    configure(folder, **cfg)
    return p


def configure(folder: Path, **cfg) -> None:
    (folder / "standin.json").write_text(json.dumps({"mode": "answer", "logged_in": True, "final": FINAL, **cfg}))


def seen(folder: Path) -> list[dict]:
    f = folder / "seen.jsonl"
    return [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []


def wait(sid: str, seconds: float = 30.0) -> dict:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        c = CC.conversation(sid)
        if not c["running"]:
            return c
        time.sleep(0.05)
    raise AssertionError("the turn did not finish")


def wait_for(pred, seconds: float = 20.0) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if pred():
            return
        time.sleep(0.05)
    raise AssertionError("the condition was never met")


@pytest.fixture
def cc(tmp_settings, monkeypatch):  # noqa: F811
    """A throw-away data folder with the stand-in named in claude_code.path, online, and two stored result heads."""
    from strata.api.settings import set_setting
    monkeypatch.delenv("STRATA_OFFLINE", raising=False)
    folder = tmp_settings / "standin"
    folder.mkdir()
    prog = make_standin(folder)
    set_setting("claude_code.path", str(prog))
    set_setting("ai.engine", "claude_code")  # V14: a question reaches Claude Code only while it is the one chosen
    res = tmp_settings / "plan_results"
    res.mkdir()
    for rid, kind in ((RID_STUDY, "study"), (RID_B1, "backtest"), (RID_B2, "backtest")):
        (res / f"{rid}.head.json").write_text(json.dumps({"result_id": rid, "kind": kind, "status": "confirmed", "headline": f"head of {rid}"}))
    CC.forget_status()
    yield folder
    for r in list(CC._RUNS.values()):
        if not r["finished"]:
            CC._terminate(r, "stopped")
    for sid in list(CC._RUNS):
        try:
            wait(sid, 10)
        except Exception:  # noqa: BLE001
            pass
    CC._RUNS.clear()
    CC.forget_status()
    from strata.api import shutdown
    shutdown._stopping.clear()


# ----------------------------------------------------------------------------- environment and command
def test_the_childs_environment_holds_no_credential_and_switches_memory_off():
    base = {"PATH": "/bin", "HOME": "/h", "USER": "u", "LOGNAME": "u", "ANTHROPIC_API_KEY": "x", "ANTHROPIC_BASE_URL": "y", "CLAUDE_CODE_OAUTH_TOKEN": "z", "CLAUDECODE": "1",
            "CLAUDE_CONFIG_DIR": "/c", "MY_SECRET_TOKEN": "s", "ALPACA_API_KEY": "a", "db_password": "p", "GH_AUTH": "g", "LANG": "C"}
    env = CC.child_env(base)
    assert env == {"PATH": "/bin", "HOME": "/h", "USER": "u", "LOGNAME": "u", "LANG": "C", "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1", "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
                   "MAX_MCP_OUTPUT_TOKENS": "60000"}  # V14: a page of trades is longer than what is taken for granted


def test_the_command_is_the_documented_print_mode_with_only_strata_tools(tmp_path):
    cmd = CC.command("/bin/claude", tmp_path / "m.json", "u-1", True, "opus", "")
    assert cmd[:2] == ["/bin/claude", "-p"]
    pairs = {cmd[i]: cmd[i + 1] for i in range(1, len(cmd) - 1) if cmd[i].startswith("--")}
    assert pairs["--output-format"] == "stream-json" and pairs["--tools"] == "" and pairs["--allowedTools"] == "mcp__strata__*"
    assert pairs["--permission-mode"] == "dontAsk" and pairs["--permission-prompts"] == "none" and pairs["--setting-sources"] == "project"
    assert pairs["--model"] == "opus" and pairs["--session-id"] == "u-1" and "--effort" not in cmd and "--resume" not in cmd
    assert {"--verbose", "--include-partial-messages", "--strict-mcp-config", "--disable-slash-commands"} <= set(cmd)
    assert not {"--bare", "--dangerously-skip-permissions", "bypassPermissions"} & set(cmd)
    later = CC.command("/bin/claude", tmp_path / "m.json", "u-1", False, "", "high")
    assert later[-2:] == ["--resume", "u-1"] and "--model" not in later and later[later.index("--effort") + 1] == "high"
    assert CC.RESEARCH_PROMPT.startswith("You are answering inside Strata") and CC.RESEARCH_PROMPT.endswith("no heading larger than ###.")


def test_a_model_setting_that_reads_as_a_flag_is_refused(tmp_settings):  # noqa: F811
    from strata.api.settings import set_setting
    set_setting("claude_code.model", "--dangerously-skip-permissions")
    with pytest.raises(ValueError):
        CC._arg_setting("claude_code.model", "opus")
    set_setting("claude_code.model", "claude-opus-4-1[1m]")
    assert CC._arg_setting("claude_code.model", "opus") == "claude-opus-4-1[1m]"


def test_a_diagnostic_line_loses_anything_that_looks_like_a_key_token_or_address():
    s = CC.scrub("failed: Authorization: Bearer abc.def-123 token=sk-ant-api03-SECRETSECRET1234567890 for me@example.com id 9f8e7d6c5b4a39281706aabbccdd")
    assert "SECRET" not in s and "abc.def-123" not in s and "me@example.com" not in s and "9f8e7d6c5b4a39281706aabbccdd" not in s
    assert s.startswith("failed:")


def test_tool_calls_get_plain_labels():
    assert CC.step_label("run_backtests", {"plans": [{}, {}, {}]}) == "Running 3 backtests"
    assert CC.step_label("run_study", {"question": "first candle"}) == "Running a study: first candle"
    assert CC.step_label("something_new", {}) == "Using something new"


# ----------------------------------------------------------------------------- the figures check
def test_the_figures_check_allows_rounding_and_ignores_years_times_ids_and_small_counts():
    pool = CC.numbers_in({"percent": 50.91911764705882, "net_pnl": -2351.900000006, "n": 2720, "headline": "1,385 of 2,720"})
    fc = CC.figures_check(FINAL, pool)
    assert fc == {"checked": 5, "not_found": ["77.7%"], "not_checked": ["2024-01-18", "3 positions"]}, "V14: what was not decided is named"
    assert CC.figures_check("It made 51% and 50.95%.", pool) == {"checked": 2, "not_found": ["50.95%"]}
    assert CC.figures_check("A rate of 0.5 and of 0.7.", [0.509])["not_found"] == ["0.7"]
    assert CC.figures_check("Win rate 41.2%.", [0.412])["not_found"] == [], "a fraction stored for a percentage written"
    many = " ".join(f"{100 + i}.5" for i in range(20))
    assert len(CC.figures_check(many, [])["not_found"]) == 12


# ----------------------------------------------------------------------------- status
def test_status_reads_only_whether_the_program_is_signed_in(cc):
    from strata.api.settings import set_setting
    set_setting("ai.engine", "auto")
    s = CC.status()
    assert s["claude_code"] == {"found": True, "version": "9.9.9 (Stand-in)", "signed_in": True, "ready": True, "problem": None, "what_to_do": None}
    assert s["chosen"] is False and s["engine"] == "auto"
    assert "example.com" not in json.dumps(s) and "Owner Org" not in json.dumps(s), "nothing but logged in or not is kept"
    set_setting("ai.engine", "claude_code")
    configure(cc, logged_in=False)
    CC.forget_status()
    s = CC.status()
    assert s["chosen"] is True and s["claude_code"]["signed_in"] is False and s["claude_code"]["ready"] is False
    assert s["claude_code"]["what_to_do"] == "Open a terminal, run claude, and sign in there. Strata never asks for your login."
    configure(cc, logged_in=None)
    CC.forget_status()
    assert CC.status()["claude_code"]["signed_in"] is None


def test_status_when_the_program_is_missing_or_strata_is_offline(cc, monkeypatch):
    from strata.api.settings import set_setting
    set_setting("claude_code.path", str(cc / "nothing-here"))
    s = CC.status()["claude_code"]
    assert s["found"] is False and s["ready"] is False and "under Settings" in s["problem"]
    set_setting("claude_code.path", str(cc / "fake_claude.py"))
    monkeypatch.setenv("STRATA_OFFLINE", "1")
    s = CC.status()["claude_code"]
    assert s["found"] is True and s["ready"] is False and "offline" in s["problem"]


def test_with_claude_code_chosen_the_older_question_routes_ask_no_other_model(tmp_settings):  # noqa: F811
    """V14, changed on purpose: until then claude_code was read as "auto" here, so a stored key let a provider answer that the
    owner had not chosen."""
    from strata.ai import llm as L
    from strata.ai import toolagent as TA
    from strata.api.settings import set_setting
    set_setting("ai.engine", "claude_code")
    assert TA.engine(lambda: (None, None)) == "rules" and TA.who_reads(lambda: (L.Scripted("x"), None)) == ("rules", None, None)


# ----------------------------------------------------------------------------- one turn
def test_a_turn_becomes_steps_results_text_and_a_figures_check(cc):
    r = CC.start("Does the first five-minute candle predict the rest of the session?")
    sid = r["conversation"]
    assert r["turn"] == 1
    c = wait(sid)
    t = c["turns"][0]
    assert c["title"] == "Does the first five-minute candle predict the rest of the session?"
    assert t["status"] == "done" and t["error"] is None and t["text"] == FINAL and t["model"] == "claude-stand-in"
    assert "not JSON" not in t["text"]
    assert [(s["tool"], s["status"], s["result_id"]) for s in t["steps"]] == [
        ("run_study", "done", RID_STUDY), ("run_backtests", "done", RID_B1), ("get_result", "failed", None)]
    assert all(isinstance(s["seconds"], float) for s in t["steps"]) and t["steps"][1]["label"] == "Running 2 backtests"
    assert t["results"] == [RID_STUDY, RID_B1, RID_B2]
    # V14: also in which result each figure stands, and what was not decided (no result here holds a day)
    assert t["figures_check"] == {"checked": 5, "not_found": ["77.7%"], "not_checked": ["2024-01-18", "3 positions"],
                                  "in": [{"id": RID_STUDY, "figures": ["50.9%", "1,385", "2,720"]}, {"id": RID_B2, "figures": ["$2,351.90"]}]}, "a failed tool's numbers (99.99) are not counted"
    evs, finished, run = CC.events_since(sid, 0)
    kinds = [e["type"] for e in evs]
    assert finished and kinds[0] == "start" and kinds[-1] == "done" and "error" not in kinds
    heads = [e for e in evs if e["type"] == "result"]
    assert [h["result_id"] for h in heads] == [RID_STUDY, RID_B1, RID_B2] and heads[0]["head"]["headline"] == f"head of {RID_STUDY}"
    assert "".join(e["delta"] for e in evs if e["type"] == "text").endswith(FINAL)
    from strata.api import db
    stored = [m for m in db.list_messages(sid)]
    assert [(m["role"], m["kind"]) for m in stored] == [("user", "question"), ("assistant", "turn")]
    assert stored[0]["content"]["text"].startswith("Does the first") and stored[1]["content"]["status"] == "done"


def test_the_stand_in_sees_no_credential_and_the_question_only_on_its_input(cc, monkeypatch, tmp_settings):  # noqa: F811
    for k in ("ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDECODE", "MY_SECRET_TOKEN", "ALPACA_API_KEY"):
        monkeypatch.setenv(k, "planted-value-must-not-reach-the-child")
    sid = CC.start("How often does SPY close above its open?")["conversation"]
    wait(sid)
    s = seen(cc)[-1]
    assert not {"ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDECODE", "MY_SECRET_TOKEN", "ALPACA_API_KEY"} & set(s["env"])
    assert {"CLAUDE_CODE_DISABLE_AUTO_MEMORY", "CLAUDE_CODE_DISABLE_CLAUDE_MDS"} <= set(s["env"])
    assert s["question"] == "How often does SPY close above its open?" and not any("SPY close" in a for a in s["args"])
    assert Path(s["cwd"]).resolve() == (tmp_settings / "claude_code").resolve()
    assert sorted(p.name for p in (tmp_settings / "claude_code").iterdir()) == [f"strata-mcp-{sid}.json"]
    assert s["args"][s["args"].index("--mcp-config") + 1] == str(tmp_settings / "claude_code" / f"strata-mcp-{sid}.json")
    mcp = json.loads((tmp_settings / "claude_code" / f"strata-mcp-{sid}.json").read_text())["mcpServers"]
    assert list(mcp) == ["strata"] and mcp["strata"]["command"] == sys.executable
    assert mcp["strata"]["args"] == ["-m", "strata.mcp_server", "--data-dir", str(tmp_settings), "--conversation", sid, "--owner-pid", str(os.getpid())]


def test_the_second_turn_resumes_the_same_claude_session(cc):
    from strata.api import db
    sid = CC.start("first question")["conversation"]
    wait(sid)
    assert CC.start("second question", sid) == {"conversation": sid, "turn": 2}
    c = wait(sid)
    a, b = seen(cc)[-2:]
    uid = db.get_session(sid)["state"]["claude_session"]
    assert a["args"][a["args"].index("--session-id") + 1] == uid and "--resume" not in a["args"]
    assert b["args"][b["args"].index("--resume") + 1] == uid and "--session-id" not in b["args"]
    assert [t["question"] for t in c["turns"]] == ["first question", "second question"] and c["title"] == "first question"


def test_one_turn_at_a_time_per_conversation_and_two_in_the_application(cc):
    configure(cc, mode="slow")
    a = CC.start("one")["conversation"]
    with pytest.raises(CC.Busy):
        CC.start("again", a)
    b = CC.start("two")["conversation"]
    with pytest.raises(CC.Busy, match="already being written"):
        CC.start("three")
    assert CC.running_count() == 2
    assert CC.stop(a) == {"stopped": True} and CC.stop(b) == {"stopped": True}
    ta, tb = wait(a)["turns"][0], wait(b)["turns"][0]
    assert ta["status"] == tb["status"] == "stopped" and ta["error"]["kind"] == "stopped" and ta["figures_check"] is None
    assert CC.stop(a) == {"stopped": False}


def test_a_turn_that_runs_too_long_is_stopped(cc):
    from strata.api.settings import set_setting
    configure(cc, mode="slow")
    set_setting("claude_code.max_minutes", 0.01)
    t0 = time.monotonic()
    t = wait(CC.start("slow")["conversation"])["turns"][0]
    assert t["status"] == "failed" and t["error"]["kind"] == "timeout" and time.monotonic() - t0 < 10
    assert t["text"] == "Working", "what was written before the limit is kept"


@pytest.mark.parametrize("mode,kind", [("no_tools", "tools_unavailable"), ("limit", "usage_limit"), ("signed_out", "not_signed_in"), ("crash", "failed")])
def test_each_way_a_turn_fails_has_its_own_plain_error(cc, mode, kind):
    configure(cc, mode=mode)
    t = wait(CC.start("question")["conversation"])["turns"][0]
    assert t["status"] == "failed" and t["error"]["kind"] == kind and t["error"]["message"] and t["error"]["what_to_do"]
    assert "Traceback" not in json.dumps(t)
    if mode == "limit":
        assert "It resets at" in t["error"]["message"]
    if mode == "crash":
        assert "Fatal: request failed" in t["error"]["message"]
        assert "sk-ant" not in t["error"]["message"] and "example.com" not in t["error"]["message"]


def test_a_missing_program_or_a_signed_out_one_fails_before_anything_runs(cc):
    from strata.api.settings import set_setting
    configure(cc, logged_in=False)
    t = wait(CC.start("q")["conversation"])["turns"][0]
    assert t["error"]["kind"] == "not_signed_in" and seen(cc) == []
    set_setting("claude_code.path", str(cc / "missing"))
    t = wait(CC.start("q")["conversation"])["turns"][0]
    assert t["error"]["kind"] == "not_found" and t["status"] == "failed"


def test_a_turn_left_running_by_a_restart_reads_as_stopped_with_a_plain_sentence(cc):
    """A turn stored as running with no run behind it (the server restarted while it ran) reads as stopped. Plumbing only:
    no program is involved."""
    from strata.api import db
    s = db.create_session("left over", {"engine": "claude_code", "claude_session": "u"})
    db.add_message(s["id"], "user", "question", {"text": "left over", "turn": 1})
    step = {"id": "x", "tool": "run_study", "label": "Running a study", "status": "running", "seconds": None, "result_id": None}
    old = {k: v for k, v in CC._new_turn(1, "left over", "opus").items() if k != "usage"}  # stored before turns had a usage line
    db.add_message(s["id"], "assistant", "turn", {**old, "text": "Half an answer", "steps": [step]})
    c = CC.conversation(s["id"])
    t = c["turns"][0]
    assert c["running"] is False and t["status"] == "stopped" and t["text"] == "Half an answer" and t["usage"] is None
    assert t["error"]["message"] + " " + t["error"]["what_to_do"] == "The server restarted while this was being answered. Ask again."
    assert t["steps"][0]["status"] == "failed"
    assert db.list_messages(s["id"])[1]["content"]["status"] == "stopped", "written back"


def test_a_notebook_that_is_not_a_conversation_is_not_one(cc):
    from strata.api import db
    s = db.create_session("older notebook", {"exec_mode": "quick"})
    with pytest.raises(LookupError):
        CC.conversation(s["id"])
    with pytest.raises(LookupError):
        CC.start("q", s["id"])
    with pytest.raises(ValueError):
        CC.start("   ")


def test_the_figures_check_uses_the_tool_results_of_earlier_turns(cc):
    sid = CC.start("first")["conversation"]
    wait(sid)
    configure(cc, mode="plain", final="As before, 50.9% and 1,385 sessions; 88.8 is new.")
    CC.start("second", sid)
    t = wait(sid)["turns"][1]
    assert t["figures_check"] == {"checked": 3, "not_found": ["88.8"], "in": [{"id": RID_STUDY, "figures": ["50.9%", "1,385"]}]}
    assert t["rests_on"] == [RID_STUDY], "V14: an answer that only repeats an earlier result names it"


def test_the_bridge_never_runs_the_real_program_in_these_tests(cc):
    assert CC.find_program() == str(cc / "fake_claude.py")
    assert os.access(CC.find_program(), os.X_OK)


# ----------------------------------------------------------------------------- ending everything the program started
def _pids(folder: Path) -> dict:
    wait_for(lambda: (folder / "pids.json").is_file())
    return json.loads((folder / "pids.json").read_text())


def _gone(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False
    try:  # a child that has ended but was not yet collected by its parent is gone for this purpose
        import subprocess
        st = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
        return st == "" or st.startswith("Z")
    except OSError:
        return False


def _all_gone(p: dict, seconds: float = 12.0) -> bool:
    wait_for(lambda: all(_gone(p[k]) for k in ("self", "same", "apart")), seconds)
    return True


def _working(sid: str) -> None:
    wait_for(lambda: any(e["type"] == "text" for e in CC.events_since(sid, 0)[0]))


def test_stop_ends_the_program_and_everything_it_started(cc):
    """Stop ends the stand-in's whole process group and the child it started outside the group. A stand-in proves the
    plumbing, not the integration with the real program."""
    configure(cc, mode="spawn")
    sid = CC.start("q")["conversation"]
    p = _pids(cc)
    _working(sid)
    assert not any(_gone(p[k]) for k in ("self", "same", "apart"))
    assert CC.stop(sid) == {"stopped": True}
    t = wait(sid, 20)["turns"][0]
    assert _all_gone(p)
    assert t["status"] == "stopped" and t["error"]["kind"] == "stopped" and t["text"] == "Working", "the streamed words are kept"


def test_a_program_that_ignores_the_polite_signal_is_ended_by_force(cc):
    """The stand-in and its children ignore SIGTERM: after the grace period SIGKILL ends them all. A stand-in proves the
    plumbing, not the integration with the real program."""
    configure(cc, mode="spawn", stubborn=True)
    sid = CC.start("q")["conversation"]
    p = _pids(cc)
    _working(sid)
    t0 = time.monotonic()
    CC.stop(sid)
    wait(sid, 30)
    assert _all_gone(p, 15) and time.monotonic() - t0 >= CC.STOP_GRACE_SECONDS - 0.5


def test_a_time_limit_ends_everything_the_program_started(cc):
    """The time limit ends the whole process group too. A stand-in proves the plumbing, not the integration."""
    from strata.api.settings import set_setting
    configure(cc, mode="spawn")
    set_setting("claude_code.max_minutes", 0.03)
    sid = CC.start("q")["conversation"]
    p = _pids(cc)
    t = wait(sid, 30)["turns"][0]
    assert t["error"]["kind"] == "timeout" and _all_gone(p)


def test_a_stopping_server_ends_the_running_turn_and_keeps_it_as_stopped(cc):
    """When the server says it is stopping (strata.api.shutdown), the watcher ends the program's group and the turn is kept
    as stopped with a plain sentence; no new turn starts meanwhile. A stand-in proves the plumbing, not the integration."""
    from strata.api import db, shutdown
    configure(cc, mode="spawn")
    sid = CC.start("q")["conversation"]
    p = _pids(cc)
    _working(sid)
    shutdown.mark()
    with pytest.raises(CC.Busy, match="restarting"):
        CC.start("another")
    t = wait(sid, 20)["turns"][0]
    assert _all_gone(p)
    assert t["status"] == "stopped" and t["error"]["kind"] == "server_stopped" and t["text"] == "Working"
    assert t["error"]["message"] == "The server restarted while this was being answered." and t["error"]["what_to_do"] == "Ask again."
    assert db.list_messages(sid)[1]["content"]["status"] == "stopped"
    evs = CC.events_since(sid, 0)[0]
    assert [e["type"] for e in evs][-2:] == ["error", "done"]


def test_the_exit_hook_ends_every_running_turn_and_stores_it(cc):
    """stop_all, registered with atexit, ends every running program's group and stores the turns as stopped. A stand-in
    proves the plumbing, not the integration."""
    from strata.api import db
    configure(cc, mode="spawn")
    sid = CC.start("q")["conversation"]
    p = _pids(cc)
    _working(sid)
    assert CC.stop_all() == 1
    assert _all_gone(p)
    stored = db.list_messages(sid)[1]["content"]
    assert stored["status"] == "stopped" and stored["error"]["kind"] == "server_stopped"
    assert CC.stop_all() == 0


def test_a_program_that_ends_by_itself_leaves_nothing_behind(cc):
    """The stand-in answers and exits while the children it started live on (one holding its output open): the turn still
    ends, with its answer, and the children are ended. Stand-in plumbing only, not the integration."""
    configure(cc, mode="spawn", end=True)
    sid = CC.start("q")["conversation"]
    p = _pids(cc)
    t = wait(sid, 30)["turns"][0]
    assert t["status"] == "done" and t["text"] == "Finished."
    assert _all_gone(p)


# ----------------------------------------------------------------------------- the watcher, usage, the final text
def test_the_watcher_shows_each_result_as_soon_as_it_is_stored_and_counts_a_batch(cc):
    """Results this conversation stores while a batch runs reach the page before the batch returns, once each from the
    watcher, with progress counts; other conversations' results and older ones are left out. The stand-in writes the head
    files itself: it proves the plumbing, not the integration."""
    configure(cc, mode="watch")
    sid = CC.start("compare three exits")["conversation"]
    t = wait(sid, 30)["turns"][0]
    evs = CC.events_since(sid, 0)[0]
    assert t["status"] == "done" and t["text"] == "Two of three ran."
    assert t["results"] == ["c0ffee00000a", "c0ffee00000b"], "nothing of another conversation, nothing from before the turn"
    done_at = next(i for i, e in enumerate(evs) if e["type"] == "step" and e["step"]["status"] == "done")
    first = {e["result_id"]: i for i, e in reversed(list(enumerate(evs))) if e["type"] == "result"}
    assert first["c0ffee00000a"] < done_at and first["c0ffee00000b"] < done_at, "shown before the tool call returned"
    before = [e["result_id"] for e in evs[:done_at] if e["type"] == "result"]
    assert before == ["c0ffee00000a", "c0ffee00000b"], "the watcher sends each result once"
    assert evs[first["c0ffee00000a"]]["head"]["headline"] == "head of c0ffee00000a"
    prog = [e for e in evs if e["type"] == "progress"]
    assert all(e["step"] == "toolu_b" and e["total"] == 3 for e in prog)
    assert sorted({e["done"] for e in prog}) == [0, 1, 2] and prog[-1]["label"] == "2 of 3 backtests finished"
    step = t["steps"][0]
    assert step["tool"] == "run_backtests" and step["done"] == 2 and step["total"] == 3 and step["label"] == "Running 3 backtests"


def test_the_usage_line_is_built_only_from_what_the_program_said(cc):
    """The "usage" event and Turn.usage come from the program's rate-limit line. Stand-in plumbing only."""
    sid = CC.start("q")["conversation"]
    t = wait(sid)["turns"][0]
    use = [e for e in CC.events_since(sid, 0)[0] if e["type"] == "usage"]
    want = {"windows": [{"name": "seven_day", "percent": 42, "resets": "2025-12-08T01:00:00+00:00"}], "status": "allowed_warning",
            "extra_usage": False}
    assert use == [{"type": "usage", **want}] and t["usage"] == want
    info = {"status": "allowed", "rateLimitType": "five_hour", "utilization": 0.1, "resetsAt": 1765155600, "isUsingOverage": True,
            "unifiedWindows": {"seven_day": {"utilization": 0.5}, "opus": {"status": "allowed"}}}
    ev = CC.usage_event(info)
    assert ev["windows"] == [{"name": "five_hour", "percent": 10, "resets": "2025-12-08T01:00:00+00:00"},
                             {"name": "seven_day", "percent": 50, "resets": None}], "a window with no stated use is left out"
    assert ev["extra_usage"] is True and CC.usage_event({}) is None and CC.usage_event("x") is None


def test_the_final_text_is_the_result_lines_and_a_turn_without_one_keeps_what_was_streamed(cc):
    """The result line's text replaces the streamed words (which include the words between tool calls); an empty final text
    or no result line keeps what was streamed. Stand-in plumbing only."""
    sid = CC.start("q")["conversation"]
    wait(sid)
    evs = CC.events_since(sid, 0)[0]
    streamed = "".join(e["delta"] for e in evs if e["type"] == "text")
    assert streamed.startswith("Let me run a study.") and streamed != FINAL and evs[-1]["turn"]["text"] == FINAL
    configure(cc, mode="empty_final")
    t = wait(CC.start("q")["conversation"])["turns"][0]
    assert t["status"] == "done" and t["text"] == "Streamed words."


# ----------------------------------------------------------------------------- the tool names
def test_the_website_agent_counts_the_batch_tool_as_a_run_and_the_toolkit_names_it():
    """run_backtests calculates and stores results: the website's own agent treats it as a run (so it never goes past the
    confirmation rule as a lookup would), and the toolkit's texts name it beside run_study and run_backtest."""
    from strata.ai import toolagent as TA
    from strata.plan import toolkit as TK
    assert {"run_study", "run_backtest", "run_backtests"} <= set(TA.RUNS) and "run_backtests" in TA.PLAN_TOOLS
    assert not set(TA.RUNS) & set(TA.LOOKUP_TOOLS)
    assert set(CC.RUN_TOOLS) == set(TA.RUNS)
    assert '"run_backtests are refused until results are deleted' in Path(TK.__file__).read_text(), "the limits of describe_data"
    with pytest.raises(TK.ToolError) as e:
        TK.ResultStore(Path("."))._path("nope")
    assert "run_backtests" in e.value.message


# ----------------------------------------------------------------------------- a complete answer stays an answer
def _answered(sid: str) -> dict:
    run = CC._RUNS[sid]
    wait_for(lambda: run["answered"])
    return run


def test_stop_pressed_after_the_answer_is_complete_does_not_undo_it(cc):
    """The program has given its whole answer and is still ending: a Stop pressed then stops nothing, and the turn is kept
    as the answer it is, with its figures check. A stand-in proves the plumbing, not the integration."""
    configure(cc, mode="linger", seconds=1.5)
    sid = CC.start("q")["conversation"]
    _answered(sid)
    assert CC.stop(sid) == {"stopped": False}
    t = wait(sid, 20)["turns"][0]
    assert t["status"] == "done" and t["error"] is None and t["text"] == FINAL and t["figures_check"] is not None


def test_a_stop_that_came_before_the_answer_was_complete_stands(cc):
    """The other order: Stop first, and the program still prints a result line while it ends. The turn stays stopped."""
    run = {"lock": __import__("threading").Lock(), "stop_reason": "stopped", "answered": False, "proc": None, "turn": {}, "outside": set()}
    CC._line(run, {"result": None}, json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "x"}))
    assert run["answered"] is False and run["stop_reason"] == "stopped"


def test_the_time_limit_after_a_complete_answer_ends_the_program_and_keeps_the_answer(cc):
    """A program that will not end after its answer is still ended by the time limit, and the answer is kept as done."""
    configure(cc, mode="linger", seconds=60)
    sid = CC.start("q")["conversation"]
    run = _answered(sid)
    t0 = time.monotonic()
    assert CC._terminate(run, "timeout") is False, "no reason is recorded against a complete answer"
    t = wait(sid, 20)["turns"][0]
    assert time.monotonic() - t0 < 15 and run["stop_reason"] is None
    assert t["status"] == "done" and t["error"] is None and t["text"] == FINAL


def test_a_server_that_stops_after_a_complete_answer_stores_the_answer_and_passes_its_stop_on_once(cc, monkeypatch):
    from strata.api import db, shutdown
    configure(cc, mode="linger", seconds=60)
    told = []
    real = CC._terminate
    monkeypatch.setattr(CC, "_terminate", lambda run, reason, grace=None: (told.append(reason), real(run, reason, grace))[1])
    sid = CC.start("q")["conversation"]
    _answered(sid)
    shutdown.mark()
    t = wait(sid, 20)["turns"][0]
    assert t["status"] == "done" and t["error"] is None and t["text"] == FINAL
    assert db.list_messages(sid)[1]["content"]["status"] == "done"
    assert told == ["server_stopped"], "one stop, not one for every look of the watcher"


def test_the_exit_hook_stores_a_complete_answer_as_the_answer(cc):
    from strata.api import db
    configure(cc, mode="linger", seconds=60)
    sid = CC.start("q")["conversation"]
    _answered(sid)
    assert CC.stop_all() == 1
    stored = db.list_messages(sid)[1]["content"]
    assert stored["status"] == "done" and stored["error"] is None and stored["text"] == FINAL


def test_a_tool_server_still_starting_at_the_first_line_does_not_fail_a_turn_that_reaches_a_tool(cc):
    """The program's first line may say Strata's server is still starting. The turn goes on; it counts as an answer when a
    tool call of the turn returned a result."""
    configure(cc, mode="pending", tool=True)
    t = wait(CC.start("q")["conversation"])["turns"][0]
    assert t["status"] == "done" and t["error"] is None and [s["tool"] for s in t["steps"]] == ["list_data"]


def _refused_as_not_ready(t: dict) -> bool:
    e = t["error"] or {}
    return (t["status"] == "failed" and e.get("kind") == "tools_unavailable" and "still starting" in e.get("message", "")
            and "nothing was calculated in this turn" in e.get("message", "") and t["figures_check"] is None)


def test_while_the_tools_start_a_first_answer_with_no_tool_that_states_a_figure_is_refused(cc):
    """No tool was used and no earlier turn holds the figure: the words are shown, and are not kept as an answer."""
    configure(cc, mode="pending", pending_text="About 61.3% of sessions closed higher.")
    t = wait(CC.start("q")["conversation"])["turns"][0]
    assert _refused_as_not_ready(t) and t["text"] == "About 61.3% of sessions closed higher."


def test_while_the_tools_start_a_first_answer_with_no_tool_and_no_figure_is_kept(cc):
    """"What can I ask?" needs no tool and states no figure: it is an ordinary answer."""
    configure(cc, mode="pending")
    t = wait(CC.start("what can I ask?")["conversation"])["turns"][0]
    assert t["status"] == "done" and t["error"] is None and t["text"] == "Written words."
    assert t["figures_check"] == {"checked": 0, "not_found": []}


def test_while_the_tools_start_a_follow_up_that_only_uses_earlier_results_is_kept(cc):
    """The first turn used tools; the follow-up rewords their results without a tool and is kept, with its figures check. V14, changed on purpose: a
    follow-up that brings a figure no earlier result holds is kept too, and the figure is named (a right "that leaves 1,335 of them" was
    refused before); only a first answer, with nothing calculated at all, is refused."""
    sid = CC.start("first")["conversation"]
    assert wait(sid)["turns"][0]["status"] == "done"
    configure(cc, mode="pending", pending_text="In simpler words: 50.9% of the time, and the backtest lost $2,351.90.")
    CC.start("say that in simpler words", sid)
    t = wait(sid)["turns"][1]
    assert t["status"] == "done" and t["error"] is None
    assert t["figures_check"] == {"checked": 2, "not_found": [], "in": [{"id": RID_STUDY, "figures": ["50.9%"]}, {"id": RID_B2, "figures": ["$2,351.90"]}]}
    configure(cc, mode="pending", pending_text="Roughly 88.8% would be my guess.")
    CC.start("and the other one?", sid)
    t = wait(sid)["turns"][2]
    assert t["status"] == "done" and t["error"] is None and t["figures_check"] == {"checked": 1, "not_found": ["88.8%"]}


def test_while_the_tools_start_a_failed_tool_call_does_not_count_as_using_a_tool(cc):
    """The only tool call failed (the tool was not there yet) and the answer states a new figure: refused."""
    configure(cc, mode="pending", tool=True, tool_error=True, pending_text="About 61.3% of sessions closed higher.")
    t = wait(CC.start("q")["conversation"])["turns"][0]
    assert _refused_as_not_ready(t) and [(s["tool"], s["status"]) for s in t["steps"]] == [("list_data", "failed")]


def test_with_the_tools_connected_an_answer_without_a_tool_is_kept_as_before(cc):
    """The rule is only for a server reported as still starting: a connected one changes nothing."""
    configure(cc, mode="plain", final="About 61.3% of sessions closed higher.")
    t = wait(CC.start("q")["conversation"])["turns"][0]
    assert t["status"] == "done" and t["error"] is None and t["figures_check"] == {"checked": 1, "not_found": ["61.3%"]}


def test_a_finished_turn_that_could_not_be_written_is_written_later_and_never_reads_as_a_restart(cc, monkeypatch):
    """The database is busy when the turn finishes: the write is tried again; when every try fails the turn is kept by the
    run and written at the next read, as it finished. Before, the next read stored 'the server restarted' over it."""
    from strata.api import db
    monkeypatch.setattr(CC, "STORE_RETRY_SECONDS", 0.01)
    configure(cc, mode="plain")
    real, busy, calls = db.update_message, {"on": True}, []

    def update(mid, content):
        calls.append(mid)
        if busy["on"]:
            raise RuntimeError("database is locked")
        return real(mid, content)
    monkeypatch.setattr(db, "update_message", update)
    sid = CC.start("q")["conversation"]
    run = CC._RUNS[sid]
    wait_for(lambda: run["finished"])
    assert len(calls) == 3 and run["unsaved"]["status"] == "done"
    assert db.list_messages(sid)[1]["content"]["status"] == "running", "nothing could be written"
    busy["on"] = False
    t = CC.conversation(sid)["turns"][0]
    assert t["status"] == "done" and t["text"] == FINAL and t["error"] is None
    assert db.list_messages(sid)[1]["content"]["status"] == "done" and "unsaved" not in run


# ----------------------------------------------------------------------------- what the server's stop stores
def test_a_finished_turn_that_could_not_be_written_is_written_when_the_server_stops(cc, monkeypatch):
    """Every write of a finished turn failed, and the server stops before the conversation is read again: stop_all writes
    the turn as it finished, so the next process does not read it as interrupted by a restart."""
    from strata.api import db
    monkeypatch.setattr(CC, "STORE_RETRY_SECONDS", 0.01)
    configure(cc, mode="plain")
    real, busy = db.update_message, {"on": True}

    def update(mid, content):
        if busy["on"]:
            raise RuntimeError("database is locked")
        return real(mid, content)
    monkeypatch.setattr(db, "update_message", update)
    sid = CC.start("q")["conversation"]
    run = CC._RUNS[sid]
    wait_for(lambda: run["finished"])
    assert run["unsaved"]["status"] == "done"
    busy["on"] = False
    assert CC.stop_all() == 0
    assert "unsaved" not in run and db.list_messages(sid)[1]["content"]["status"] == "done"
    CC._RUNS.clear()  # a new process
    t = CC.conversation(sid)["turns"][0]
    assert t["status"] == "done" and t["error"] is None and t["text"] == FINAL


def test_a_complete_answer_whose_thread_is_slow_is_stored_by_the_server_stop_as_the_answer(cc, monkeypatch):
    """The answer is complete and the turn's thread has not finished when the server stops: stop_all stores it as done, never
    as stopped by the server; the thread's own write later keeps it so."""
    from strata.api import db
    configure(cc, mode="linger", seconds=60)
    real = CC._finish

    def slow(run, err, numbers):
        time.sleep(4.0)
        return real(run, err, numbers)
    monkeypatch.setattr(CC, "_finish", slow)
    sid = CC.start("q")["conversation"]
    run = _answered(sid)
    assert CC.stop_all(wait_seconds=0.5) == 1
    stored = db.list_messages(sid)[1]["content"]
    assert not run["finished"], "the thread had not finished when stop_all stored the turn"
    assert stored["status"] == "done" and stored["error"] is None and stored["text"] == FINAL and stored["figures_check"] is not None
    wait_for(lambda: run["finished"])
    assert db.list_messages(sid)[1]["content"]["status"] == "done"


def test_the_server_stop_never_writes_over_a_turn_its_thread_has_already_stored(cc, monkeypatch):
    """The thread has written the turn and not yet marked the run finished: stop_all writes nothing for it."""
    import threading
    from strata.api import db
    configure(cc, mode="linger", seconds=60)
    sid = CC.start("q")["conversation"]
    run = _answered(sid)
    real_public, once = CC._public, {"slept": False}

    def public(turn):
        if threading.current_thread().name == f"claude-code-{sid}" and not once["slept"]:
            once["slept"] = True
            time.sleep(2.5)  # after the write, before the run is marked finished
        return real_public(turn)
    monkeypatch.setattr(CC, "_public", public)
    real_update, writes = db.update_message, []

    def update(mid, content):
        writes.append((threading.current_thread().name, mid, content.get("status")))
        return real_update(mid, content)
    monkeypatch.setattr(db, "update_message", update)
    CC._terminate(run, "timeout")  # ends the program; an answered turn records no reason
    wait_for(lambda: run["stored"])
    assert not run["finished"]
    here = threading.current_thread().name
    CC.stop_all(wait_seconds=0.1)
    assert not [w for w in writes if w[0] == here], "stop_all wrote over the stored turn"
    wait_for(lambda: run["finished"])
    assert db.list_messages(sid)[1]["content"]["status"] == "done"


# ----------------------------------------------------------------------------- a conversation read while its turn finishes
@pytest.fixture
def finishing(cc, monkeypatch):
    """finishing(moment) starts a turn and arranges that it finishes at a chosen moment of the next reading of its
    conversation by this thread. Moments 1 and 2 are the two readings of the stored rows that a conversation makes: the
    rows are read while the turn is still being answered (they say "running"), and the turn is stored and marked finished
    before the reader goes on. Moment 3 is just after the reader has copied the turn from its run: the copy says
    "running", and the turn is finished before the reader says whether the conversation is running. The turn's thread is
    held just before its end until that moment. Returns the conversation's id; finishing.fired() says whether the turn
    was let go at the chosen moment, while it was still held. However the test ends, the thread is let go before the
    fixture cc waits for it, so it never finishes inside a later test's folder."""
    import threading
    at_end, gate, reader = threading.Event(), threading.Event(), threading.current_thread()
    n = {"on": False, "readings": 0, "moment": 0, "sid": None, "fired": False}
    real_finish, real_rows = CC._finish, CC._turn_messages

    def finish(run, err, numbers):
        at_end.set()
        gate.wait(60)
        return real_finish(run, err, numbers)

    def let_it_finish(still_running: bool, why: str):
        assert still_running and not CC._RUNS[n["sid"]]["finished"], why
        n["fired"] = True
        gate.set()
        wait_for(lambda: CC._RUNS[n["sid"]]["finished"], 30)

    def rows(sid):
        out = real_rows(sid)
        if n["on"] and threading.current_thread() is reader:
            n["readings"] += 1
            if n["readings"] == n["moment"]:
                let_it_finish(out[-1]["content"]["status"] == "running", "the rows were not read while the turn was being answered")
        return out

    class Lock:
        """The run's own lock, telling when this thread lets go of it: in a reading, that is just after the copy."""
        def __init__(self, real):
            self.real = real

        def __enter__(self):
            return self.real.__enter__()

        def __exit__(self, *exc):
            out = self.real.__exit__(*exc)
            if n["on"] and n["moment"] == 3 and threading.current_thread() is reader:
                n["on"] = False
                let_it_finish(True, "the copy was not taken while the turn was being answered")
            return out
    monkeypatch.setattr(CC, "_finish", finish)
    monkeypatch.setattr(CC, "_turn_messages", rows)

    def begin(moment: int) -> str:
        n["moment"] = moment
        n["sid"] = sid = CC.start("q")["conversation"]
        run = CC._RUNS[sid]
        run["lock"] = Lock(run["lock"])
        wait_for(at_end.is_set, 30)  # the program has ended; its turn is about to be stored
        n["on"] = True
        return sid
    begin.fired = lambda: n["fired"]
    yield begin
    n["on"] = False
    gate.set()


@pytest.mark.parametrize("moment", [1, 2, 3])
def test_a_turn_that_finishes_while_its_conversation_is_read_stays_the_answer_it_is(cc, finishing, moment):
    """Before the correction a reader took the stored row (it said "running"), the turn was stored and marked finished,
    and only then did the reader look at whether a turn was being answered here. On the first of the two readings a
    conversation makes, it found none behind a row that said "running", and stored "the server restarted while this was
    being answered" over the stored answer. On the second, it showed a conversation that was not running with its turn
    shown as running, and so it did when the turn finished just after its copy had been taken. All three are one look
    taken too late. The first matches what failed once in CI, on GitHub's Linux machine, where an ordinary turn came back
    as stopped."""
    from strata.api import db
    configure(cc, mode="plain")
    sid = finishing(moment)
    c = CC.conversation(sid)
    assert finishing.fired() and CC._RUNS[sid]["finished"], "the turn did not finish at the chosen moment of the reading"
    assert c["running"] or c["turns"][0]["status"] != "running", "a conversation that is not running shows a running turn"
    assert db.list_messages(sid)[1]["content"]["status"] == "done", "the finished answer was written over"
    c = CC.conversation(sid)
    t = c["turns"][0]
    assert c["running"] is False and t["status"] == "done" and t["error"] is None and t["text"] == FINAL


def test_a_finished_turn_that_the_server_stop_writes_during_a_reading_is_not_written_over(cc, monkeypatch):
    """The turn finished and could not be stored. A reader takes the row, which still says "running"; the server's stop
    writes the turn as it finished; the reader then finds nothing left to write. Before the correction, the reader stored
    "the server restarted" over the answer at that point: a turn this process finished is never one cut off by a restart."""
    from strata.api import db
    monkeypatch.setattr(CC, "STORE_RETRY_SECONDS", 0.01)
    configure(cc, mode="plain")
    real, busy = db.update_message, {"on": True}

    def update(mid, content):
        if busy["on"]:
            raise RuntimeError("database is locked")
        return real(mid, content)
    monkeypatch.setattr(db, "update_message", update)
    sid = CC.start("q")["conversation"]
    run = CC._RUNS[sid]
    wait_for(lambda: run["finished"], 30)
    assert run["unsaved"]["status"] == "done"
    busy["on"] = False
    real_rows, seen_running = CC._turn_messages, []

    def rows(s):
        out = real_rows(s)
        if not seen_running:
            seen_running.append(out[-1]["content"]["status"])
            # what stop_all does for a run that had finished (stop_all does it without the readers' lock; here it runs
            # inside the reader's reading, between the row being read and the reader acting on it)
            CC._store_at_stop(run, False, time.monotonic() + 5)
        return out
    monkeypatch.setattr(CC, "_turn_messages", rows)
    c = CC.conversation(sid)
    assert seen_running == ["running"] and "unsaved" not in run and run["stored"]
    assert db.list_messages(sid)[1]["content"]["status"] == "done", "the finished answer was written over"
    t = c["turns"][0]
    assert c["running"] is False and t["status"] == "done" and t["error"] is None and t["text"] == FINAL


def test_a_reader_leaves_a_turn_that_is_not_yet_marked_finished_to_its_thread(cc, monkeypatch):
    """The turn ended as failed and could not be stored: its thread keeps it, and has not yet marked the run finished. A
    reader that wrote the kept turn then, and took it away, would leave a server's stop that came before the thread
    marked the run finished with a run that is not finished and nothing kept: for a turn with no complete answer, the
    stop would store "the server restarted" over the turn as it had ended. The reader leaves the turn alone until its
    thread has marked it finished; the stop stores it as it ended."""
    import threading
    from strata.api import db
    monkeypatch.setattr(CC, "STORE_RETRY_SECONDS", 0.01)
    configure(cc, mode="crash")
    real_update, busy = db.update_message, {"on": True}

    def update(mid, content):
        if busy["on"]:
            raise RuntimeError("database is locked")
        return real_update(mid, content)
    monkeypatch.setattr(db, "update_message", update)
    kept, go, real_emit = threading.Event(), threading.Event(), CC._emit

    def emit(run, ev):
        if ev.get("type") == "error" and "unsaved" in run:  # the turn's thread, after the failed write and before "finished"
            kept.set()
            go.wait(60)
        return real_emit(run, ev)
    monkeypatch.setattr(CC, "_emit", emit)
    sid = CC.start("q")["conversation"]
    run = CC._RUNS[sid]
    try:
        wait_for(kept.is_set, 30)
        assert not run["finished"] and run["unsaved"]["status"] == "failed"
        busy["on"] = False
        c = CC.conversation(sid)
        assert c["running"] is True and "unsaved" in run, "the reader took the kept turn away from its thread"
        assert db.list_messages(sid)[1]["content"]["status"] == "running", "the reader wrote a turn that is not marked finished"
        CC._store_at_stop(run, True, time.monotonic() + 5)  # the server's stop, for a run that was running when it began
        assert db.list_messages(sid)[1]["content"]["status"] == "failed", "the stop did not store the turn as it ended"
    finally:
        go.set()
    c = wait(sid)
    assert c["turns"][0]["status"] == "failed" and db.list_messages(sid)[1]["content"]["status"] == "failed"
