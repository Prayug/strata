"""V12: the bridge between the website and the user's own Claude Code program.

The website hands a question to the Claude Code command-line program installed on this computer, in its documented print
mode with a stream of JSON lines on standard output. The program signs in by itself with the login its owner made; it is given
Strata's local MCP server (strata.mcp_server) and no other tool, in an empty working folder of its own under the data folder.

What this module does: find the program and say whether it can be used (status), compose the command and the child's
environment exactly as the V12 contract (section G2) says, run one turn of a conversation in a background thread, turn the
output stream into the events the page shows (text, steps, results, errors), stop a turn, and keep the conversation in the
application database (a session whose state holds {"engine": "claude_code", "claude_session": <uuid>}).

While a turn runs, a watcher looks once a second for results this conversation stored since the turn began (so that the page
can show each one as soon as its file exists, before the tool call that made it has returned), counts the finished backtests
of a running batch, and notices when the server is stopping. The program runs in its own process group; it starts Strata's
MCP server, which starts calculation workers. A stop, a time limit or a stopping server ends the whole group (and any process
the program started outside it), first politely, then by force; an exit hook does the same as a second line of defence.

What it never does: read, store or forward a credential. The child's environment is a copy of the server's without anything
that looks like a key, token or secret and without every ANTHROPIC_ and CLAUDE_ variable; the login, the keychain and the
program's own configuration folder are never read; `claude auth status` is read only for whether it says logged in.
"""
from __future__ import annotations

import atexit
import bisect
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from strata.api import db
from strata.config import get_settings

ENGINE = "claude_code"
MAX_RUNNING = 2  # turns that may run at once in the whole application
STOP_GRACE_SECONDS = 5.0
SERVER_STOP_GRACE_SECONDS = 1.0  # a stopping server may be gone within a second or two: the force comes sooner
WATCH_SECONDS = 1.0              # how often the watcher looks for new results
STORE_RETRY_SECONDS = 0.5        # between tries to write a finished turn when the database is busy
STOP_STORE_WAIT_SECONDS = 5.0    # how long the server's stop waits for a turn's own write that is under way
VERSION_SECONDS, AUTH_SECONDS, AUTH_TTL = 10.0, 15.0, 60.0
QUESTION_CHARS = 20_000
TOOL_NUMBERS_PER_TURN = 50_000
RUN_TOOLS = ("run_study", "run_backtest", "run_backtests")

RESEARCH_PROMPT = (
    "You are answering inside Strata, a research application for historical market questions, and you work only through "
    "Strata's own tools. The person asking reads your answer in the application, above interactive charts and tables that the "
    "application draws by itself from every result your tool calls store.\n"
    "- Do the research with the tools. Every number you state must come from a tool result of this conversation. When you "
    "work a figure out yourself from tool results (a difference, a ratio), say that you did.\n"
    "- Start with the answer: one or two plain sentences, with the figures that matter, that someone who is not a statistician "
    "understands. Then what supports it. Then what to be careful about: costs, the size of the sample, single trades that "
    "decide the result, the market's own drift, missing data. Use the `analysis` the tools return for this.\n"
    "- Keep it short. Do not reproduce long tables, lists of trades or equity curves: the application shows them under your answer.\n"
    "- Never call a profitable historical backtest an edge, or proof that a strategy works. Say what happened in the tested "
    "period.\n"
    "- When the question needs several backtests (strategies to compare, or one strategy under several assumptions), run them "
    "in one `run_backtests` call and then call `compare_results` on the results: it gives the comparison over the sessions "
    "the strategies share, the paired tests, and the effect of other commission and slippage settings without more runs.\n"
    "- If something asked for cannot be calculated with the stored data or the plan language, say exactly what cannot be "
    "done. Do not replace it with something close without saying so.\n"
    "- A result can come back withheld. It then has no figures: say that it was withheld and why, in plain words, and report "
    "no value from it. When the reason is recorded option prices that were never downloaded, say that the result's page in "
    "the application offers to fetch them and run the plan again.\n"
    "- An exit made later than planned, or settled at expiration because the contract stopped trading, is never described as "
    "made at the planned time. When a result's analysis counts such exits, say how many.\n"
    "- A result is for one setting of a rule (its entry time, exit time, thresholds). When the question is whether the rule "
    "holds up, run two or three neighbouring settings in the same `run_backtests` call and say whether the conclusion "
    "survives; otherwise say that neighbouring settings were not tested.\n"
    "- Write plain Markdown: short paragraphs, at most one small table, no heading larger than ###."
)

WHAT_TO_DO_SIGN_IN = "Open a terminal, run claude, and sign in there. Strata never asks for your login."
# V12.1: where Strata can open Claude Code's own sign-in for its owner (sign_in_here), the page shows a button for it
WHAT_TO_DO_SIGN_IN_HERE = ("Press Sign in to Claude: Claude Code's own sign-in opens in a Terminal window and continues in your "
                           "browser. Strata never sees your login.")
WHAT_TO_DO_INSTALL = ("Install Claude Code, or give the full path of the claude program under Settings (AI interpreter, Claude Code "
                      "program), then ask again.")


class Busy(RuntimeError):
    """A turn cannot start now (one is running in this conversation, or too many in the application). The text is for the page."""


# ----------------------------------------------------------------------------- settings
def _setting(key: str, default: Any = None) -> Any:
    from strata.api.settings import get_setting
    try:
        v = get_setting(key)
    except Exception:  # noqa: BLE001  (no database yet: the defaults hold)
        v = None
    return default if v is None else v


def _offline() -> bool:
    return os.environ.get("STRATA_OFFLINE", "").strip().lower() in ("1", "true", "yes")


def _max_seconds() -> float:
    try:
        m = float(_setting("claude_code.max_minutes", 30) or 30)
    except (TypeError, ValueError):
        m = 30.0
    return max(m, 0.001) * 60.0


_ARG_VALUE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:\[\]/-]{0,100}$")


def _arg_setting(key: str, default: str) -> str:
    """A model or effort setting as it is passed to the program: empty, or one plain word (never something that reads as a flag)."""
    v = str(_setting(key, default) or "").strip()
    if v and not _ARG_VALUE.match(v):
        raise ValueError(f"The setting {key} must be one word of letters, digits, dots, colons or dashes; it is {v[:40]!r}.")
    return v


# ----------------------------------------------------------------------------- the program
def usual_places() -> list[Path]:
    """Where the claude program is installed when it is not on PATH. A server started by the Mac application, or by anything
    else that is not a shell, has the bare PATH of the system (/usr/bin:/bin:/usr/sbin:/sbin) and none of the folders a shell
    profile adds: the native installer's ~/.local/bin first, then the folders of the other ways to install it."""
    from strata.desktop import tool_dirs
    home = Path.home()
    first = [home / ".local" / "bin", home / ".claude" / "local"]
    return first + [d for d in tool_dirs() if d not in first]


def find_program() -> str | None:
    """The setting claude_code.path, else `claude` on PATH, else the first executable `claude` in the usual places
    (~/.local/bin, then the other folders programs of this kind are installed to)."""
    configured = str(_setting("claude_code.path", "") or "").strip()
    if configured:
        p = Path(configured).expanduser()
        return str(p) if p.is_file() and os.access(p, os.X_OK) else None
    found = shutil.which("claude")
    if found:
        return found
    for folder in usual_places():
        p = folder / "claude"
        if p.is_file() and os.access(p, os.X_OK):
            return str(p)
    return None


_SECRET_NAME = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|AUTH)", re.I)


def child_env(base: dict | None = None, program: str | None = None) -> dict:
    """The child's environment (contract G2): the server's without ANTHROPIC_*, CLAUDE_*, CLAUDECODE and every name that looks
    like a credential, then the two switches that keep the owner's memory and CLAUDE.md files out of the conversation.

    V12.1: HOME, USER and LOGNAME are always there. The program finds the login its owner made through them (measured with
    2.1.339: without USER, `claude auth status` answers "not logged in" for an account that is), and a server started
    outside a shell cannot be relied on to have them. With `program`, its own folder is on PATH: an installation through
    npm is a script that looks for `node` there."""
    src = dict(os.environ if base is None else base)
    env = {k: v for k, v in src.items()
           if not (k.upper().startswith("ANTHROPIC_") or k.upper().startswith("CLAUDE_") or k.upper() == "CLAUDECODE"
                   or _SECRET_NAME.search(k))}
    if not (env.get("HOME") and env.get("USER") and env.get("LOGNAME")):
        try:
            import pwd
            me = pwd.getpwuid(os.getuid())
            env["HOME"] = env.get("HOME") or me.pw_dir
            env["USER"] = env.get("USER") or me.pw_name
            env["LOGNAME"] = env.get("LOGNAME") or env["USER"]
        except (ImportError, KeyError, OSError):
            pass  # no account database (not a Unix): the program is given what there is
    if program:
        folder = str(Path(program).parent)
        parts = [x for x in env.get("PATH", "").split(os.pathsep) if x]
        if folder not in parts:
            env["PATH"] = os.pathsep.join(parts + [folder])
    env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] = "1"
    env["CLAUDE_CODE_DISABLE_CLAUDE_MDS"] = "1"
    return env


_versions: dict[str, str | None] = {}
_auth: dict[str, tuple[bool | None, float]] = {}


def version(program: str) -> str | None:
    """`claude --version`, first line, remembered for the life of the process."""
    if program in _versions:
        return _versions[program]
    v = None
    try:
        r = subprocess.run([program, "--version"], capture_output=True, text=True, timeout=VERSION_SECONDS, env=child_env(program=program),
                           stdin=subprocess.DEVNULL)
        line = (r.stdout or "").strip().splitlines()
        v = line[0][:80] if r.returncode == 0 and line else None
    except (OSError, subprocess.SubprocessError):
        v = None
    _versions[program] = v
    return v


def _logged_in(code: int, out: str) -> bool | None:
    """Only whether `claude auth status` says logged in. Nothing else of what it printed is kept."""
    try:
        d = json.loads(out)
        if isinstance(d, dict) and isinstance(d.get("loggedIn"), bool):
            return d["loggedIn"]
    except ValueError:
        pass
    low = out.lower()
    if re.search(r"\bnot (logged|signed) in\b|\blogged out\b", low):
        return False
    if re.search(r"\b(logged|signed) in\b", low):
        return code == 0
    return None


def signed_in(program: str) -> bool | None:
    """Whether the program says it is signed in (None when that cannot be told). Remembered for 60 seconds."""
    hit = _auth.get(program)
    if hit is not None and hit[1] > time.monotonic():
        return hit[0]
    try:
        r = subprocess.run([program, "auth", "status"], capture_output=True, text=True, timeout=AUTH_SECONDS, env=child_env(program=program),
                           stdin=subprocess.DEVNULL, cwd=str(_work_dir(create=True)))
        said = _logged_in(r.returncode, r.stdout or "")
    except (OSError, subprocess.SubprocessError, ValueError):
        said = None
    _auth[program] = (said, time.monotonic() + AUTH_TTL)
    return said


def forget_status() -> None:
    """Forget the remembered version and sign-in answers (tests, or after the owner signs in)."""
    _versions.clear()
    _auth.clear()


def status() -> dict:
    """GET /api/ask/status."""
    eng = str(_setting("ai.engine", "auto") or "auto").strip().lower()
    cc: dict = {"found": False, "version": None, "signed_in": None, "ready": False, "problem": None, "what_to_do": None}
    configured = str(_setting("claude_code.path", "") or "").strip()
    program = find_program()
    here = False
    if program is None:
        cc["problem"] = (f"The Claude Code program named under Settings ({configured}) is not an executable file." if configured
                         else "Strata could not find the Claude Code program on this computer.")
        cc["what_to_do"] = WHAT_TO_DO_INSTALL
    else:
        cc["found"] = True
        if _offline():  # offline, the program is not started at all: not even to ask its version
            cc["problem"] = "Strata is running offline (STRATA_OFFLINE is set), so it does not start Claude Code, which needs the internet."
            cc["what_to_do"] = "Start Strata without STRATA_OFFLINE to ask Claude Code."
        else:
            cc["version"] = version(program)
            cc["signed_in"] = signed_in(program)
            here = sign_in_here(program)
            if cc["signed_in"] is False:
                cc["problem"] = "Claude Code is not signed in on this computer."
                cc["what_to_do"] = WHAT_TO_DO_SIGN_IN_HERE if here else WHAT_TO_DO_SIGN_IN
            else:
                cc["ready"] = True
                if cc["signed_in"] is None:
                    how = WHAT_TO_DO_SIGN_IN_HERE if here else WHAT_TO_DO_SIGN_IN
                    cc["what_to_do"] = "Strata could not tell whether Claude Code is signed in. If an answer fails, " + how[0].lower() + how[1:]
    # sign_in_here (V12.1): the page may offer a button that opens Claude Code's own sign-in (POST /api/ask/sign-in)
    return {"engine": eng, "claude_code": cc, "chosen": eng == ENGINE, "sign_in_here": here}


# ----------------------------------------------------------------------------- signing in again (V12.1)
SIGN_IN_FILE = "Sign in to Claude.command"
OPENER = ["/usr/bin/open"]  # hands a file to the system to open with the program its owner chose for it
SIGN_IN_PREFIX = "strata-sign-in-"
_sign_in_folder: Path | None = None  # the private folder of this process's last sign-in file, removed before the next one is made
_sign_in_lock = threading.Lock()


def _mac() -> bool:
    return sys.platform == "darwin"


def sign_in_here(program: str | None = None) -> bool:
    """Can Strata open Claude Code's own sign-in for its owner? On a Mac, when the program found is Claude Code by its own
    account (`--version`). Strata then only STARTS the program's `auth login` in a Terminal window: what is typed or approved
    there goes to the program and the browser, never through Strata."""
    if not _mac() or _offline():
        return False
    program = program or find_program()
    return bool(program) and "claude code" in str(version(program) or "").lower()


def _plain_env() -> dict:
    """For the program that opens the sign-in window: who the user is and the system's own PATH, nothing of this server's.
    (A program the system starts for a request inherits the requester's environment: a Terminal started here must not carry
    this server's switches into the shells its owner opens in it later.)"""
    src = child_env()
    env = {k: src[k] for k in ("HOME", "USER", "LOGNAME", "TMPDIR", "SHELL", "LANG", "__CF_USER_TEXT_ENCODING") if src.get(k)}
    env["PATH"] = "/usr/bin:/bin:/usr/sbin:/sbin"
    return env


def open_sign_in() -> dict:
    """POST /api/ask/sign-in: write a two-line command file that runs `<the program> auth login` and hand it to the system
    to open (Terminal, unless the owner chose another program for such files). Returns {"opened": bool, "message": str}.

    The program is the one every question already runs; it is named in the file as one quoted word, so a path with spaces or
    shell characters stays a path. The file is NOT in the data folder: a container may share that folder, and a process
    there could swap the file between its writing and Terminal running it on the computer. It lies in a private folder of
    its own (_sign_in_file)."""
    import shlex
    program = find_program()
    if not sign_in_here(program):
        return {"opened": False, "message": WHAT_TO_DO_SIGN_IN}
    text = ("#!/bin/sh\n# Written by Strata: opens Claude Code's own sign-in. Strata does not see what is entered here.\n"
            "PATH=" + shlex.quote(str(Path(str(program)).parent)) + ':"$PATH"; export PATH\n'
            "clear\n" + shlex.quote(str(program)) + " auth login\n"
            "echo\necho 'You can close this window and go back to Strata.'\n")
    try:
        script = _sign_in_file(text)
        subprocess.run([*OPENER, str(script)], check=True, timeout=15, stdin=subprocess.DEVNULL, capture_output=True, env=_plain_env())
    except (OSError, subprocess.SubprocessError) as e:
        _remove_sign_in_folder()  # nothing was opened from it
        return {"opened": False, "message": f"The sign-in window could not be opened ({type(e).__name__}). " + WHAT_TO_DO_SIGN_IN}
    forget_status()  # the next look asks the program again
    return {"opened": True, "message": "Claude Code's sign-in is open in a Terminal window. When it says you are signed in, come back here: Strata checks again by itself."}


def _remove_sign_in_folder(locked: bool = False) -> None:
    """Remove the private folder of this process's last sign-in file, and only that folder."""
    global _sign_in_folder
    if not locked:
        with _sign_in_lock:
            return _remove_sign_in_folder(locked=True)
    if _sign_in_folder is not None:
        shutil.rmtree(_sign_in_folder, ignore_errors=True)
        _sign_in_folder = None


def _sign_in_file(text: str) -> Path:
    """Write the sign-in command file in a new private folder (tempfile.mkdtemp: mode 0700, in the user's temporary folder),
    created new and never through a link, owner-only and executable. The folder of this process's previous sign-in is removed
    first: a window opened from it has read the file long ago, and only that one folder is ever removed."""
    import tempfile
    global _sign_in_folder
    with _sign_in_lock:
        _remove_sign_in_folder(locked=True)
        folder = Path(tempfile.mkdtemp(prefix=SIGN_IN_PREFIX))
        _sign_in_folder = folder
        script = folder / SIGN_IN_FILE
        fd = os.open(script, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0), 0o700)
        try:
            os.fchmod(fd, 0o700)  # the umask may have taken bits away; the file must be executable by its owner
            os.write(fd, text.encode("utf-8"))
        finally:
            os.close(fd)
        return script


# ----------------------------------------------------------------------------- the command
def _work_dir(data_dir: Path | None = None, create: bool = False) -> Path:
    d = Path(data_dir or get_settings().data_dir) / "claude_code"
    if create:
        d.mkdir(parents=True, exist_ok=True)
    return d


def write_mcp_config(data_dir: Path, sid: str) -> Path:
    """<data>/claude_code/strata-mcp-<sid>.json: Strata's MCP server for this conversation, and nothing else. One file per
    conversation (the contract names one shared file): two conversations may run at once, and each names its own id.
    The server is told which process the answer is written for (this one): if this process is killed or crashes with a
    turn running, nothing here can end the program any more, so its own tool server does (`mcp_server.watch_owner`)."""
    work = _work_dir(data_dir, create=True)
    cfg = {"mcpServers": {"strata": {"type": "stdio", "command": sys.executable,
                                     "args": ["-m", "strata.mcp_server", "--data-dir", str(data_dir), "--conversation", sid,
                                              "--owner-pid", str(os.getpid())]}}}
    p = work / f"strata-mcp-{sid}.json"
    tmp = work / f".strata-mcp-{sid}.{uuid.uuid4().hex[:8]}.tmp"
    tmp.write_text(json.dumps(cfg, indent=2))
    tmp.replace(p)
    return p


def command(program: str, mcp_file: Path, claude_session: str, first: bool, model: str, effort: str) -> list[str]:
    """The command of contract G2. The question is written to standard input, never passed here."""
    cmd = [program, "-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages",
           "--mcp-config", str(mcp_file), "--strict-mcp-config",
           "--tools", "", "--allowedTools", "mcp__strata__*",
           "--permission-mode", "dontAsk", "--permission-prompts", "none",
           "--setting-sources", "project", "--disable-slash-commands",
           "--append-system-prompt", RESEARCH_PROMPT]
    if model:
        cmd += ["--model", model]
    if effort:
        cmd += ["--effort", effort]
    cmd += ["--session-id", claude_session] if first else ["--resume", claude_session]
    return cmd


# ----------------------------------------------------------------------------- plain words
def _tool_name(name: str) -> str:
    return name.split("__", 2)[-1] if name.startswith("mcp__") else name


def step_label(tool: str, args: dict | None) -> str:
    """What a tool call is doing, in plain words."""
    a = args if isinstance(args, dict) else {}
    if tool == "run_backtests":
        n = len(a.get("plans") or []) if isinstance(a.get("plans"), list) else 0
        return f"Running {n} backtests" if n else "Running several backtests"
    fixed = {"describe_data": "Looking at what data is stored", "plan_guide": "Reading how to write a research plan",
             "check_plan": "Checking a research plan", "run_study": "Running a study", "run_backtest": "Running a backtest",
             "compare_results": "Comparing results", "get_rows": "Reading the sessions behind a result", "get_bars": "Reading price bars",
             "chart_data": "Reading the data for a chart", "get_result": "Reading a saved result",
             "list_research": "Looking through saved research",
             "get_research": "Reading saved research", "get_trades": "Reading the trades of a backtest", "get_trade": "Reading one trade"}
    label = fixed.get(tool) or ("Using " + tool.replace("_", " "))
    if tool in ("run_study", "run_backtest") and isinstance(a.get("question"), str) and a["question"].strip():
        label += ": " + a["question"].strip()[:100]
    elif tool in ("get_result", "get_trades", "get_rows", "chart_data") and isinstance(a.get("result_id"), str):
        label += " " + a["result_id"][:12]
    return label


_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_BEARER = re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]+")
_ASSIGNED = re.compile(r"(?i)\b([A-Z0-9_]*(KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|AUTH)[A-Z0-9_]*)\s*[=:]\s*\S+")
_LONG = re.compile(r"\b(?=[A-Za-z0-9_\-]*\d)(?=[A-Za-z0-9_\-]*[A-Za-z])[A-Za-z0-9_\-]{24,}\b")


def scrub(text: str) -> str:
    """A diagnostic line made safe to show: no key, token, password or e-mail address in it."""
    from strata.api.settings import redact
    t = redact(str(text or ""))
    t = _BEARER.sub(r"\1 [removed]", t)
    t = _ASSIGNED.sub(r"\1=[removed]", t)
    t = re.sub(r"\bsk-[A-Za-z0-9_\-]{6,}", "[removed]", t)
    t = _LONG.sub("[removed]", t)
    t = _EMAIL.sub("[removed]", t)
    return t[:400]


def _log_place() -> str:
    """Where the owner finds the server's log: a server started by the Mac application writes it to a file the application
    shows; one started from a terminal prints it there."""
    if os.environ.get("STRATA_DESKTOP") == "1":
        return "Strata menu, View Diagnostic Logs"
    return "the output of strata serve; python -m strata.mcp_server --self-test checks the research tools alone"


def _error(kind: str, detail: str = "", reset: str | None = None, minutes: float | None = None) -> dict:
    if kind == "not_found":
        return {"kind": kind, "message": detail or "Strata could not find the Claude Code program on this computer.",
                "what_to_do": WHAT_TO_DO_INSTALL}
    if kind == "not_signed_in":
        return {"kind": kind, "message": "Claude Code is not signed in on this computer.",
                "what_to_do": WHAT_TO_DO_SIGN_IN_HERE if sign_in_here() else WHAT_TO_DO_SIGN_IN}
    if kind == "usage_limit":
        when = f" It resets at {reset}." if reset else ""
        return {"kind": kind, "message": "The usage limit of your Claude plan has been reached." + when,
                "what_to_do": "Wait until the limit resets, then ask again."}
    if kind == "tools_unavailable":
        return {"kind": kind,
                "message": "Claude Code could not start Strata's research tools, so it was stopped before it could answer without them.",
                "what_to_do": f"Restart Strata, then ask again. If it happens again, the reason is in Strata's log ({_log_place()})."}
    if kind == "tools_not_ready":
        return {"kind": "tools_unavailable",
                "message": "Strata's research tools were still starting when Claude Code began, and nothing was calculated in this turn. "
                           "The answer stated figures that no earlier result of this conversation holds, so it is not kept.",
                "what_to_do": "Ask again."}
    if kind == "stopped":
        return {"kind": kind, "message": "You stopped this answer before it was finished.", "what_to_do": "Ask again when you are ready."}
    if kind == "server_stopped":
        return dict(SERVER_STOPPED)
    if kind == "timeout":
        m = f"{minutes:g}" if minutes is not None else "the allowed number of"
        return {"kind": kind, "message": f"The answer took longer than {m} minutes, so it was stopped.",
                "what_to_do": "Ask a narrower question, or raise the time limit for one answer under Settings (AI interpreter)."}
    msg = "Claude Code stopped with a problem." + (f" It said: {scrub(detail)}" if detail else "")
    return {"kind": "failed", "message": msg,
            "what_to_do": f"Try again. If it keeps happening, Strata's log holds what Claude Code said ({_log_place()})."}


def _reset_words(v: Any) -> str | None:
    """When a usage limit resets, in the owner's time zone, from the stream's resetsAt (unix seconds or an ISO time)."""
    if v in (None, ""):
        return None
    try:
        if isinstance(v, (int, float)) or (isinstance(v, str) and re.fullmatch(r"\d+(\.\d+)?", v)):
            x = float(v)
            t = datetime.fromtimestamp(x / 1000 if x > 1e11 else x, tz=timezone.utc)
        else:
            t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
            t = t if t.tzinfo else t.replace(tzinfo=timezone.utc)
        from zoneinfo import ZoneInfo
        zone = str(_setting("ui.timezone", "America/Los_Angeles") or "America/Los_Angeles")
        local = t.astimezone(ZoneInfo(zone))
        return local.strftime("%H:%M on %Y-%m-%d") + f" ({zone})"
    except Exception:  # noqa: BLE001
        return None


def _iso_seconds(v: Any) -> str | None:
    """An ISO time (UTC) from the stream's unix seconds (or milliseconds); None when there is none."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
        return None
    try:
        return datetime.fromtimestamp(v / 1000 if v > 1e11 else v, tz=timezone.utc).replace(microsecond=0).isoformat()
    except (OverflowError, OSError, ValueError):
        return None


def _window(name: Any, w: dict) -> dict | None:
    u = w.get("utilization")
    if not isinstance(name, str) or not name or isinstance(u, bool) or not isinstance(u, (int, float)):
        return None  # a window without a stated use is left out: no figure is made up
    return {"name": name, "percent": int(round(float(u) * 100)), "resets": _iso_seconds(w.get("resetsAt"))}


def usage_event(info: Any) -> dict | None:
    """The page's "usage" event from one rate_limit_event line (QA1 section 6), built only from the fields the line holds:
    each window with a stated use (the line's own window, then the others it lists), the status, and whether extra usage
    is being drawn on. None when the line says nothing usable."""
    if not isinstance(info, dict):
        return None
    windows: list[dict] = []
    unified = info.get("unifiedWindows") if isinstance(info.get("unifiedWindows"), dict) else {}
    own = info.get("rateLimitType")
    if isinstance(own, str) and own not in unified:
        w = _window(own, info)
        if w:
            windows.append(w)
    for name, w in unified.items():
        x = _window(name, w) if isinstance(w, dict) else None
        if x:
            windows.append(x)
    if own in unified:  # the line's own window first
        windows.sort(key=lambda w: w["name"] != own)
    status = info.get("status") if info.get("status") in ("allowed", "allowed_warning", "rejected") else None
    if not windows and status is None:
        return None
    return {"type": "usage", "windows": windows, "status": status, "extra_usage": info.get("isUsingOverage") is True}


# ----------------------------------------------------------------------------- the figures check
_HEX_ID = re.compile(r"\b[0-9a-f]{12}\b")
_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?\b")
_CLOCK = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?(?:\s?[AaPp]\.?[Mm]\.?)?")
_MONTH_DAY = re.compile(r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+\d{1,2}\b")
_NUMBER = re.compile(r"(?<![\w.])([-−])?(\$)?([-−])?(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?(%)?(?![\w])")


def numbers_in_text(text: str) -> list[tuple[str, float, int, bool, bool]]:
    """(as written, absolute value, decimals written, is a percentage, is a whole number) for each number in `text`, without ids,
    dates and clock times."""
    t = _HEX_ID.sub(" ", str(text or ""))
    t = _DATE.sub(" ", t)
    t = _CLOCK.sub(" ", t)
    t = _MONTH_DAY.sub(" ", t)
    out = []
    for m in _NUMBER.finditer(t):
        whole, frac = m.group(4), m.group(5) or ""
        v = float(whole.replace(",", "") + frac)
        out.append((m.group(0).strip(), v, len(frac) - 1 if frac else 0, bool(m.group(6)), not frac))
    return out


def numbers_in(obj: Any, out: list[float] | None = None, cap: int = TOOL_NUMBERS_PER_TURN) -> list[float]:
    """Every number in a tool result: its JSON numbers, and the numbers written inside its strings (headlines, notes). Read
    breadth first, so that when a very long result reaches the cap its top-level figures and headline are already in."""
    out = [] if out is None else out
    stack = deque([obj])
    while stack and len(out) < cap:
        x = stack.popleft()
        if isinstance(x, bool) or x is None:
            continue
        if isinstance(x, (int, float)):
            if x == x and abs(x) != float("inf"):
                out.append(abs(float(x)))
        elif isinstance(x, str):
            out.extend(v for _, v, _, _, _ in numbers_in_text(x))
        elif isinstance(x, dict):
            stack.extend(x.values())
        elif isinstance(x, (list, tuple)):
            stack.extend(x)
    return out[:cap]


def _has(pool: list[float], x: float, tol: float) -> bool:
    i = bisect.bisect_left(pool, x - tol)
    return i < len(pool) and pool[i] <= x + tol


def figures_check(text: str, tool_numbers: list[float]) -> dict:
    """Which numbers of the answer appear among the numbers of the conversation's tool results, allowing for rounding to the
    precision the answer writes. Whole numbers below 10, years 1990-2100, clock times and result ids are not checked. It
    informs the reader; it never changes the answer."""
    pool = sorted(set(tool_numbers))
    checked, missing = 0, []
    for raw, v, decimals, pct, whole in numbers_in_text(text):
        if whole and v < 10:
            continue
        if whole and 1990 <= v <= 2100 and not pct and "$" not in raw and "," not in raw:
            continue
        checked += 1
        tol = 0.5 * 10 ** (-decimals) + 1e-9 * max(1.0, v)
        ok = _has(pool, v, tol) or (pct and _has(pool, v / 100.0, tol / 100.0))
        if not ok and raw not in missing:
            missing.append(raw)
    return {"checked": checked, "not_found": missing[:12]}


# ----------------------------------------------------------------------------- conversations in the database
def _is_conversation(s: dict | None) -> bool:
    return bool(s) and isinstance(s.get("state"), dict) and s["state"].get("engine") == ENGINE


def _turn_messages(sid: str) -> list[dict]:
    return [m for m in db.list_messages(sid)
            if m.get("role") == "assistant" and m.get("kind") == "turn" and isinstance(m.get("content"), dict)]


def _public(turn: dict) -> dict:
    out = {k: v for k, v in turn.items() if not k.startswith("_")}
    out.setdefault("usage", None)  # turns stored before the usage line existed
    return out


def _new_turn(n: int, question: str, model: str) -> dict:
    return {"n": n, "question": question, "status": "running", "text": "", "steps": [], "results": [], "error": None,
            "figures_check": None, "seconds": None, "started": db.now(), "model": model or None, "usage": None}


# ----------------------------------------------------------------------------- turns that are running (this process)
_RUNS: dict[str, dict] = {}   # conversation id -> the running (or just finished) turn of this process
_LOCK = threading.Lock()


def _running(run: dict | None) -> bool:
    return bool(run) and not run["finished"]


def running_count() -> int:
    with _LOCK:
        return sum(1 for r in _RUNS.values() if _running(r))


def _emit(run: dict, ev: dict) -> None:
    with run["lock"]:
        run["events"].append(ev)


def events_since(sid: str, index: int) -> tuple[list[dict], bool, dict | None]:
    """(events after `index`, whether the turn has finished, the run) for the stream of a conversation."""
    run = _RUNS.get(sid)  # one read, without _LOCK: start() and conversation() hold that lock across database writes, and
    if run is None:       # this runs on the server's event loop, which must not wait for them
        return [], True, None
    with run["lock"]:
        return list(run["events"][index:]), run["finished"], run


def run_events(run: dict, index: int) -> tuple[list[dict], bool]:
    """(events of this run after `index`, whether it has finished)."""
    with run["lock"]:
        return list(run["events"][index:]), run["finished"]


def start(text: str, conversation: str | None = None) -> dict:
    """POST /api/ask: start a turn and return at once {"conversation", "turn"}. LookupError: no such conversation; ValueError:
    nothing asked; Busy: a turn is already running here, or too many in the application."""
    text = (text or "").strip()
    if not text:
        raise ValueError("Write a question first.")
    if len(text) > QUESTION_CHARS:
        raise ValueError(f"The question is longer than {QUESTION_CHARS:,} characters. Shorten it and ask again.")
    data_dir = Path(get_settings().data_dir)
    if _server_stopping():
        raise Busy("Strata is restarting. Ask again in a moment.")
    with _LOCK:
        if conversation:
            s = db.get_session(conversation)
            if not _is_conversation(s):
                raise LookupError("There is no such conversation.")
            if _running(_RUNS.get(conversation)):
                raise Busy("An answer is still being written in this conversation. Wait for it, or stop it, before asking again.")
        if sum(1 for r in _RUNS.values() if _running(r)) >= MAX_RUNNING:
            raise Busy(f"{MAX_RUNNING} answers are already being written in other conversations. Ask again when one has finished.")
        if not conversation:
            s = db.create_session(text[:80], {"engine": ENGINE, "claude_session": str(uuid.uuid4())})
        sid = s["id"]
        _reconcile(sid)
        n = len(_turn_messages(sid)) + 1
        try:
            model = _arg_setting("claude_code.model", "opus")
        except ValueError:
            model = ""
        db.add_message(sid, "user", "question", {"text": text, "turn": n})
        turn = _new_turn(n, text, model)
        msg = db.add_message(sid, "assistant", "turn", turn)
        run = {"sid": sid, "msg_id": msg["id"], "turn": turn, "events": [], "lock": threading.Lock(), "finished": False,
               "proc": None, "stop_reason": None, "data_dir": data_dir, "t0": time.monotonic(), "since": _parse_time(turn["started"]),
               "seen": set(), "batches": {}, "outside": set(), "proc_done": False, "answered": False,
               "store_lock": threading.Lock(), "stored": False}
        _RUNS[sid] = run
    threading.Thread(target=_run_turn, args=(run, text), name=f"claude-code-{sid}", daemon=True).start()
    return {"conversation": sid, "turn": n}


def stop(sid: str) -> dict:
    """POST /api/ask/{sid}/stop."""
    with _LOCK:
        run = _RUNS.get(sid)
    if not _running(run):
        return {"stopped": False}
    return {"stopped": _terminate(run, "stopped")}


def _server_stopping() -> bool:
    from strata.api import shutdown
    return shutdown.stopping()


# ----------------------------------------------------------------------------- ending the program and everything it started
def _descendants(pid: int) -> list[int]:
    """Every process started, directly or not, by `pid` (from `ps`; empty when it cannot be told)."""
    try:
        out = subprocess.run(["ps", "-A", "-o", "pid=,ppid="], capture_output=True, text=True, timeout=3, stdin=subprocess.DEVNULL).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    children: dict[int, list[int]] = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            children.setdefault(int(parts[1]), []).append(int(parts[0]))
    found, todo = [], [pid]
    while todo:
        for c in children.get(todo.pop(), []):
            if c not in found and c != pid:
                found.append(c)
                todo.append(c)
    return found


def _note_outside(run: dict, pgid: int) -> None:
    """Remember the program's descendants that left its process group (a group signal does not reach them)."""
    for p in _descendants(pgid):
        try:
            if os.getpgid(p) != pgid:
                with run["lock"]:
                    run["outside"].add(p)
        except (ProcessLookupError, PermissionError, OSError):
            continue


def _note_now(run: dict) -> None:
    proc = run.get("proc")
    if proc is not None and proc.poll() is None:
        _note_outside(run, proc.pid)


def _signal_all(pgid: int, outside: set[int], sig: int) -> None:
    try:
        os.killpg(pgid, sig)
    except (ProcessLookupError, PermissionError, OSError):
        pass
    for p in list(outside):
        try:
            os.kill(p, sig)
        except (ProcessLookupError, PermissionError, OSError):
            outside.discard(p)


def _alive(pgid: int, outside: set[int]) -> bool:
    """Is any process of the group, or any of the remembered ones outside it, still there?"""
    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        pass
    except (PermissionError, OSError):
        return True
    for p in list(outside):
        try:
            os.kill(p, 0)
            return True
        except ProcessLookupError:
            outside.discard(p)
        except (PermissionError, OSError):
            return True
    return False


def _end_all(run: dict, grace: float) -> None:
    """SIGTERM to the program's process group (and to what it started outside the group), wait up to `grace` seconds for them
    to end, then SIGKILL whatever is left. Blocks for at most about `grace` seconds."""
    proc = run.get("proc")
    if proc is None:
        return
    pgid = proc.pid
    if proc.poll() is None:
        _note_outside(run, pgid)
    with run["lock"]:
        outside = set(run["outside"])
    _signal_all(pgid, outside, signal.SIGTERM)
    end = time.monotonic() + grace
    while time.monotonic() < end:
        proc.poll()  # reap the program itself, so that it does not count as alive
        if not _alive(pgid, outside):
            return
        time.sleep(0.05)
    _signal_all(pgid, outside, signal.SIGKILL)
    proc.poll()


def _terminate(run: dict, reason: str, grace: float | None = None) -> bool:
    """Stop a turn: SIGTERM to the program's whole process group (and to any process it started outside the group), SIGKILL
    after the grace period (5 seconds; 1 when the server is stopping). Returns at once; the force comes from a timer.

    Once the program has given its complete answer (`run["answered"]`), nothing that comes later turns that answer into a
    stopped one: a Stop pressed then does nothing and returns False, and the time limit or a stopping server still ends what
    is left of the program without recording a reason. Returns whether the turn is being stopped for `reason`."""
    with run["lock"]:
        answered = run["answered"]
        if answered and reason == "stopped":
            return False
        if not answered and run["stop_reason"] is None:
            run["stop_reason"] = reason
        proc = run["proc"]
    if proc is None:
        return not answered
    g = (SERVER_STOP_GRACE_SECONDS if reason == "server_stopped" else STOP_GRACE_SECONDS) if grace is None else grace
    t = threading.Thread(target=_end_all, args=(run, g), name="claude-code-stop", daemon=True)
    t.start()
    return not answered


def _run_turn(run: dict, question: str) -> None:
    """The background thread of one turn. Whatever the program or _execute does (an Exception included) ends as a finished
    turn: stored, or, when it cannot be written, kept in run["unsaved"] until a reading or the server's stop writes it.
    The first event and _finish itself are not guarded: an unexpected error raised there would leave the turn never
    marked finished (see the known limits in the README)."""
    turn = run["turn"]
    _emit(run, {"type": "start", "turn": turn["n"], "model": turn["model"]})
    err, tool_numbers = None, []
    try:
        err, tool_numbers = _execute(run, question)
    except Exception as e:  # noqa: BLE001  (never a traceback to the page)
        err = _error("failed", f"{type(e).__name__}: {e}")
    _finish(run, err, tool_numbers)


def _execute(run: dict, question: str) -> tuple[dict | None, list[float]]:
    turn, sid, data_dir = run["turn"], run["sid"], run["data_dir"]
    if _offline():
        return {"kind": "failed",
                "message": "Strata is running offline (STRATA_OFFLINE is set), so it does not start Claude Code, which needs the internet.",
                "what_to_do": "Start Strata without STRATA_OFFLINE to ask Claude Code."}, []
    program = find_program()
    if program is None:
        return _error("not_found"), []
    try:
        model = _arg_setting("claude_code.model", "opus")
        effort = _arg_setting("claude_code.effort", "")
    except ValueError as e:
        return {"kind": "failed", "message": str(e), "what_to_do": "Correct the setting under Settings, then ask again."}, []
    if signed_in(program) is False:
        return _error("not_signed_in"), []
    s = db.get_session(sid) or {}
    state = dict(s.get("state") or {})
    claude_session = state.get("claude_session") or str(uuid.uuid4())
    first = not state.get("claude_started")
    if state.get("claude_session") != claude_session:
        state["claude_session"] = claude_session
        db.update_session(sid, state=state)
    mcp_file = write_mcp_config(data_dir, sid)
    cmd = command(program, mcp_file, claude_session, first, model, effort)
    with run["lock"]:
        if run["stop_reason"]:
            return _error(run["stop_reason"], minutes=_max_seconds() / 60), []
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=str(_work_dir(data_dir)),
                                env=child_env(program=program), start_new_session=True, text=True, encoding="utf-8", errors="replace", bufsize=1)
        run["proc"] = proc
    limit = _max_seconds()
    timer = threading.Timer(limit, _terminate, args=(run, "timeout"))
    timer.daemon = True
    timer.start()
    watcher = threading.Thread(target=_watch, args=(run,), name=f"claude-code-watch-{sid}", daemon=True)
    watcher.start()
    stderr_tail: deque[str] = deque(maxlen=20)

    def read_stderr():
        for line in proc.stderr:
            if line.strip():
                stderr_tail.append(line.rstrip("\n"))
    t_err = threading.Thread(target=read_stderr, daemon=True)
    t_err.start()
    try:
        proc.stdin.write(question)
        proc.stdin.close()
    except (BrokenPipeError, OSError):
        pass
    st = {"saw_partial": False, "result": None, "limit": None, "auth_failed": False, "diagnostics": deque(maxlen=20),
          "tools_down": False, "tools_pending": False, "steps": {}, "numbers": [], "text": [], "started_session": False}
    with run["lock"]:
        run["st"] = st  # read when the turn is judged, here or by the server's stop
    try:
        for line in proc.stdout:
            _line(run, st, line, sid, state)
    finally:
        try:
            proc.wait(timeout=STOP_GRACE_SECONDS + 5)
        except subprocess.TimeoutExpired:
            _end_all(run, STOP_GRACE_SECONDS)
            proc.wait()
        timer.cancel()
        with run["lock"]:
            run["proc_done"] = True
        # nothing the program started may outlive the turn (its MCP server, that server's workers), however the turn ended
        _end_all(run, SERVER_STOP_GRACE_SECONDS if run["stop_reason"] == "server_stopped" or _server_stopping() else STOP_GRACE_SECONDS)
        t_err.join(timeout=2)
        watcher.join(timeout=WATCH_SECONDS + 1)
        try:
            _scan(run)  # a result saved in the last second before the end
        except Exception:  # noqa: BLE001
            pass
    # what the turn says: the result line's final text when there is one; otherwise what was streamed, kept with the status
    res = st["result"]
    with run["lock"]:
        final = res.get("result") if isinstance(res, dict) and not res.get("is_error") and res.get("subtype") == "success" else None
        turn["text"] = final if isinstance(final, str) and final.strip() else "".join(st["text"])
        reason = run["stop_reason"]
    if st["tools_down"]:
        return _error("tools_unavailable"), st["numbers"]
    if reason == "server_stopped":
        return _error("server_stopped"), st["numbers"]
    if reason == "stopped":
        return _error("stopped"), st["numbers"]
    if reason == "timeout":
        return _error("timeout", minutes=limit / 60), st["numbers"]
    if isinstance(res, dict) and not res.get("is_error") and res.get("subtype") == "success":
        return None, st["numbers"]  # an answer written while the tools were still starting is judged in _judged
    said = " ".join([str((res or {}).get("result") or "")] + list(st["diagnostics"]) + list(stderr_tail)).lower()
    if (st["limit"] and st["limit"].get("status") == "rejected") or re.search(r"usage limit|limit reached|rate.?limit", said):
        return _error("usage_limit", reset=_reset_words((st["limit"] or {}).get("resetsAt"))), st["numbers"]
    if st["auth_failed"] or re.search(r"not (logged|signed) in|please run /login|invalid api key|authentication", said):
        _auth.pop(program, None)
        return _error("not_signed_in"), st["numbers"]
    last = ""
    if isinstance(res, dict) and res.get("result"):
        last = str(res["result"]).strip().splitlines()[-1] if str(res["result"]).strip() else ""
    if not last and isinstance(res, dict):
        last = f"the run ended with {res.get('subtype') or 'an error'}"
    if not last:
        tail = [x for x in list(stderr_tail) + list(st["diagnostics"]) if x.strip()]
        last = tail[-1] if tail else f"the program ended with exit code {proc.returncode} and no answer"
    return _error("failed", last), st["numbers"]


def _line(run: dict, st: dict, line: str, sid: str, state: dict) -> None:
    """One line of the program's output stream."""
    line = line.strip()
    if not line:
        return
    try:
        o = json.loads(line)
    except ValueError:
        st["diagnostics"].append(line[:500])  # kept as a diagnostic, never shown as an answer
        return
    if not isinstance(o, dict):
        return
    turn, typ = run["turn"], o.get("type")
    if typ == "system" and o.get("subtype") == "init":
        _note_now(run)  # the MCP server has been started by now
        if isinstance(o.get("model"), str):
            with run["lock"]:
                turn["model"] = o["model"]
        if not st["started_session"]:
            st["started_session"] = True
            s = db.get_session(sid) or {}
            stt = dict(s.get("state") or state)
            if not stt.get("claude_started"):
                stt["claude_started"] = True
                db.update_session(sid, state=stt)
        servers = o.get("mcp_servers") if isinstance(o.get("mcp_servers"), list) else []
        strata = [x for x in servers if isinstance(x, dict) and x.get("name") == "strata"]
        status = strata[0].get("status") if strata else None
        if status == "pending":
            # still starting when the program began: the turn goes on (see _judged for when its answer is kept)
            st["tools_pending"] = True
        elif status != "connected":
            st["tools_down"] = True
            _terminate(run, "tools_unavailable")
        return
    if typ == "system" and o.get("subtype") == "api_retry":
        if str(o.get("error") or "") in ("authentication_failed", "authentication_error", "unauthorized"):
            st["auth_failed"] = True
        st["diagnostics"].append(f"retrying the request ({o.get('error') or 'error'})")
        return
    if typ == "rate_limit_event":
        info = o.get("rate_limit_info") if isinstance(o.get("rate_limit_info"), dict) else {}
        st["limit"] = {"status": info.get("status"), "resetsAt": info.get("resetsAt")}
        ev = usage_event(info)
        if ev is not None:
            with run["lock"]:
                turn["usage"] = {k: v for k, v in ev.items() if k != "type"}
            _emit(run, ev)
        return
    if typ == "stream_event":
        ev = o.get("event") if isinstance(o.get("event"), dict) else {}
        if ev.get("type") == "message_start" and st["text"] and not "".join(st["text"]).endswith("\n\n"):
            _text(run, st, "\n\n")
        if ev.get("type") == "content_block_delta":
            d = ev.get("delta") if isinstance(ev.get("delta"), dict) else {}
            if d.get("type") == "text_delta" and isinstance(d.get("text"), str):
                st["saw_partial"] = True
                _text(run, st, d["text"])
        return
    if typ == "assistant":
        content = ((o.get("message") or {}).get("content")) if isinstance(o.get("message"), dict) else None
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "text" and not st["saw_partial"] and isinstance(block.get("text"), str):
                if st["text"]:
                    _text(run, st, "\n\n")
                _text(run, st, block["text"])
            elif block.get("type") == "tool_use":
                tool = _tool_name(str(block.get("name") or ""))
                step = {"id": str(block.get("id") or f"step{len(st['steps']) + 1}"), "tool": tool,
                        "label": step_label(tool, block.get("input")),
                        "status": "running", "seconds": None, "result_id": None}
                args = block.get("input") if isinstance(block.get("input"), dict) else {}
                total = len(args["plans"]) if tool == "run_backtests" and isinstance(args.get("plans"), list) else 0
                if total:
                    step["done"], step["total"] = 0, total
                st["steps"][step["id"]] = (step, time.monotonic())
                with run["lock"]:
                    turn["steps"].append(step)
                    if total:  # the watcher counts this batch's stored results from now on
                        run["batches"][step["id"]] = {"step": step, "since": _now_seconds(), "ids": set()}
                _emit(run, {"type": "step", "step": dict(step)})
                if total:
                    _emit(run, _progress(step))
        return
    if typ == "user":
        content = ((o.get("message") or {}).get("content")) if isinstance(o.get("message"), dict) else None
        for block in content if isinstance(content, list) else []:
            if isinstance(block, dict) and block.get("type") == "tool_result":
                _tool_result(run, st, block)
        return
    if typ == "result":
        st["result"] = o
        if not o.get("is_error") and o.get("subtype") == "success":
            with run["lock"]:
                if run["stop_reason"] is None:  # a stop that came before the answer was complete stands
                    run["answered"] = True
        _note_now(run)  # the program is still there: what it started can still be found from it


def _text(run: dict, st: dict, delta: str) -> None:
    st["text"].append(delta)
    with run["lock"]:
        run["turn"]["text"] = "".join(st["text"])
    _emit(run, {"type": "text", "delta": delta})


def _tool_result(run: dict, st: dict, block: dict) -> None:
    hit = st["steps"].get(str(block.get("tool_use_id") or ""))
    c = block.get("content")
    if isinstance(c, str):
        raw = c
    elif isinstance(c, list):
        raw = "".join(str(x.get("text") or "") for x in c if isinstance(x, dict) and x.get("type") == "text")
    else:
        raw = ""
    try:
        out = json.loads(raw)
    except ValueError:
        out = raw
    failed = bool(block.get("is_error")) or (isinstance(out, dict) and "error" in out
                                             and not out.get("result_id") and not out.get("results"))
    if not failed:
        numbers_in(out, st["numbers"])
    if hit is None:
        return
    step, t0 = hit
    ids: list[str] = []
    if not failed and isinstance(out, dict) and step["tool"] in RUN_TOOLS:
        if isinstance(out.get("result_id"), str):
            ids.append(out["result_id"])
        for r in out.get("results") or [] if isinstance(out.get("results"), list) else []:
            if isinstance(r, dict) and isinstance(r.get("result_id"), str):
                ids.append(r["result_id"])
    from strata.plan.toolkit import RESULT_ID
    ids = [i for i in ids if RESULT_ID.match(i)]
    with run["lock"]:
        step["status"] = "failed" if failed else "done"
        step["seconds"] = round(time.monotonic() - t0, 1)
        step["result_id"] = ids[0] if ids else None
        batch = run["batches"].pop(step["id"], None)
        if batch is not None and "total" in step:
            step["done"] = min(step["total"], max(step.get("done") or 0, len(set(ids))))
    _emit(run, {"type": "step", "step": dict(step)})
    if batch is not None and "total" in step:
        _emit(run, _progress(step))
    for rid in ids:
        _add_result(run, rid, _head(run["data_dir"], rid))


def _add_result(run: dict, rid: str, head: dict | None) -> None:
    """A result of this turn: kept in the turn's list once, and sent to the page (a page keeps one card per id)."""
    with run["lock"]:
        run["seen"].add(rid)
        if rid not in run["turn"]["results"]:
            run["turn"]["results"].append(rid)
    _emit(run, {"type": "result", "result_id": rid, "head": head})


def _shown_head(h: dict) -> dict:
    """A head as it may be shown (a withheld result's stored headline is replaced by the library's own words)."""
    try:
        from strata.plan import library as LIB
        return LIB.public_head(h)
    except Exception:  # noqa: BLE001
        return h


def _head(data_dir: Path, rid: str) -> dict | None:
    """The stored head of a result, read through the toolkit's own result store; None when it cannot be read."""
    from strata.plan.toolkit import ResultStore
    try:
        p = ResultStore(Path(data_dir) / "plan_results")._path(rid, ".head")
        return _shown_head(json.loads(p.read_text())) if p.is_file() else None
    except Exception:  # noqa: BLE001
        return None


# ----------------------------------------------------------------------------- the watcher
def _parse_time(v: Any) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).replace(microsecond=0)


def _now_seconds() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def _progress(step: dict) -> dict:
    done, total = int(step.get("done") or 0), int(step.get("total") or 0)
    return {"type": "progress", "step": step["id"], "done": done, "total": total, "label": f"{done:,} of {total:,} backtests finished"}


def _heads(data_dir: Path) -> list[dict]:
    """Every stored head, read only through the library's reader (which keeps each file parsed until it changes); the
    toolkit's own store when the library reads another folder."""
    from strata.plan import library as LIB
    root = Path(data_dir) / "plan_results"
    if Path(LIB.results_dir()).resolve() == root.resolve():
        return LIB.heads()
    from strata.plan.toolkit import ResultStore
    return ResultStore(root).heads(limit=500)


def _scan(run: dict) -> None:
    """One look at the results folder: each result this conversation stored since the turn began is sent once as "result";
    each running batch of backtests gets a "progress" line when its count of stored results changes. Writes nothing."""
    since = run["since"]
    if since is None:
        return
    mine = []
    for h in _heads(run["data_dir"]):
        o = h.get("origin") if isinstance(h.get("origin"), dict) else None
        if not o or o.get("conversation") != run["sid"]:
            continue
        created = _parse_time(h.get("created"))
        if created is None or created < since:
            continue
        mine.append((created, str(h.get("result_id") or ""), h, bool(o.get("batch"))))
    mine.sort(key=lambda x: (x[0], x[1]))
    progress = []
    with run["lock"]:
        new = [(rid, h) for _, rid, h, _ in mine if rid not in run["seen"]]
        for b in run["batches"].values():
            b["ids"] |= {rid for created, rid, _, batch in mine if batch and created >= b["since"]}
            step = b["step"]
            done = min(step["total"], len(b["ids"]))
            if done != step.get("done"):
                step["done"] = done
                progress.append(_progress(step))
    for rid, h in new:
        _add_result(run, rid, _shown_head(h))
    for ev in progress:
        _emit(run, ev)


def _watch(run: dict) -> None:
    """While the program runs: look for new results once a second, end the program when the server is stopping, make sure
    a program that has ended does not leave its output held open by what it started, and note processes it started outside
    its group. Never raises."""
    last_scan = last_tree = 0.0
    exited_at = None
    told = False  # the server's stop has been passed on (an answered turn records no reason, so the reason cannot say so)
    while True:
        with run["lock"]:
            if run["proc_done"] or run["finished"]:
                return
            proc, reason = run["proc"], run["stop_reason"]
        now = time.monotonic()
        try:
            if _server_stopping() and reason is None and not told:
                told = True
                _terminate(run, "server_stopped")
            if proc is not None and proc.poll() is not None:
                exited_at = exited_at or now
                if now - exited_at > 3.0:  # the program ended but its output is still held open by something it started
                    _end_all(run, SERVER_STOP_GRACE_SECONDS)
                    exited_at = now
            elif proc is not None and now - last_tree >= 2.0:
                last_tree = now
                _note_outside(run, proc.pid)
            if now - last_scan >= WATCH_SECONDS:
                last_scan = now
                _scan(run)
        except Exception:  # noqa: BLE001  (the watcher must never end a turn)
            pass
        time.sleep(0.2)


def _earlier_numbers(run: dict) -> list[float]:
    """The numbers stored with the conversation's other turns (the tool results of its earlier turns)."""
    try:
        return [x for m in _turn_messages(run["sid"]) if m["id"] != run["msg_id"] for x in (m["content"].get("_numbers") or [])]
    except Exception:  # noqa: BLE001
        return []


def _no_tool_while_pending(st: dict | None) -> bool:
    """The program's first line said Strata's tools were still starting, and no tool call of this turn ended with a result
    that is not an error (a failed call does not count)."""
    return bool(st) and bool(st["tools_pending"]) and not any(s["status"] == "done" for s, _ in list(st["steps"].values()))


def _judged(run: dict, text: str, err: dict | None, tool_numbers: list[float], earlier: list[float]) -> tuple[dict | None, dict | None]:
    """(error, figures check) a finished turn is kept with. An answer written while the tools were still starting, with no
    tool used in this turn, is kept only when every figure it states is among the earlier turns' results (a follow-up that
    rewords or reasons about them, or an answer that states no figure); otherwise it is refused as "tools_not_ready"."""
    if err is None and _no_tool_while_pending(run.get("st")) and figures_check(text, earlier)["not_found"]:
        err = _error("tools_not_ready")
    fc = figures_check(text, earlier + tool_numbers) if err is None and text.strip() else None
    return err, fc


def _status(err: dict | None) -> str:
    return "done" if err is None else "stopped" if err.get("kind") in ("stopped", "server_stopped") else "failed"


def _finish(run: dict, err: dict | None, tool_numbers: list[float]) -> None:
    turn = run["turn"]
    with run["lock"]:
        text = turn["text"]
    err, fc = _judged(run, text, err, tool_numbers, _earlier_numbers(run))
    with run["lock"]:
        turn["seconds"] = round(time.monotonic() - run["t0"], 1)
        turn["error"] = err
        turn["status"] = _status(err)
        for step in turn["steps"]:
            if step["status"] == "running":
                step["status"] = "failed"
        if fc is not None:
            turn["figures_check"] = fc
    stored = {**turn, "_numbers": sorted(set(tool_numbers))[:TOOL_NUMBERS_PER_TURN]}
    # the write and its mark are one step for the server's stop (stop_all): it never writes over a turn stored here
    with run["store_lock"]:
        ok = _store_turn(run, stored)
        with run["lock"]:
            if ok:
                run["stored"] = True
            else:
                run["unsaved"] = stored  # written at the next read of the conversation (see _reconcile), or at the server's stop
    if err is not None:
        _emit(run, {"type": "error", "error": err})
        if err.get("kind") in ("failed", "tools_unavailable", "not_signed_in", "usage_limit", "timeout"):
            print(f"[strata] Claude Code: turn {turn.get('n')} of conversation {run.get('sid')} ended as {err.get('kind')}: {scrub(err.get('message') or '')}", flush=True)
    with run["lock"]:
        final = json.loads(json.dumps(_public(turn), default=str))
        run["events"].append({"type": "done", "turn": final})
        run["finished"] = True


def _store_turn(run: dict, stored: dict, tries: int = 3) -> bool:
    """Write the finished turn. A busy database is tried again a few times; False when it could not be written."""
    for i in range(tries):
        try:
            db.update_message(run["msg_id"], stored)
            return True
        except Exception:  # noqa: BLE001
            if i + 1 < tries:
                time.sleep(STORE_RETRY_SECONDS)
    return False


# ----------------------------------------------------------------------------- reading a conversation
SERVER_STOPPED = {"kind": "server_stopped", "message": "The server restarted while this was being answered.", "what_to_do": "Ask again."}


def _stopped_by_server(c: dict) -> dict:
    """A stored turn that was running when the server stopped, as it is kept: stopped, with the plain sentence."""
    steps = [{**s, "status": "failed"} if isinstance(s, dict) and s.get("status") == "running" else s for s in c.get("steps") or []]
    return {**c, "steps": steps, "status": "stopped", "error": dict(SERVER_STOPPED), "usage": c.get("usage")}


def _reconcile(sid: str) -> None:
    """A turn stored as running with no run of this process behind it (the server restarted or stopped while it ran): it
    reads as stopped, and is written back so.

    The turn of this process's own run is never such a turn, whatever its row said when it was read. Until its thread has
    marked it finished it is left to that thread (and, at the server's stop, to _store_at_stop). When it has finished and
    could not be stored then, it is written now, as it finished. And when its row said "running" only because the row was
    read a moment before the turn was stored (by its own thread, or by the server's stop), there is nothing to do. Before,
    a row read as "running" whose turn had been stored and marked finished by the time the run was looked at was written
    over as stopped by a restart, and the stored answer was lost."""
    run = _RUNS.get(sid)
    for m in _turn_messages(sid):
        c = m["content"]
        if c.get("status") != "running":
            continue
        if run is not None and run["msg_id"] == m["id"]:
            if not _running(run):
                late = run.get("unsaved")
                if late is not None:
                    db.update_message(m["id"], late)
                    run.pop("unsaved", None)
            continue
        db.update_message(m["id"], _stopped_by_server(c))


def stop_all(wait_seconds: float = SERVER_STOP_GRACE_SECONDS + 2.0) -> int:
    """The server is stopping: end every running turn's program (its whole process group), wait a little for the turns to be
    stored as stopped, and store from here what their threads have not (see _store_at_stop), finished turns whose write
    failed included. Returns how many turns were running."""
    with _LOCK:
        runs = [r for r in _RUNS.values() if _running(r)]
    for r in runs:
        with r["lock"]:
            if r["stop_reason"] is None and not r["answered"]:  # a complete answer is stored as the answer it is
                r["stop_reason"] = "server_stopped"
    enders = []
    for r in runs:
        t = threading.Thread(target=_end_all, args=(r, SERVER_STOP_GRACE_SECONDS), daemon=True)
        t.start()
        enders.append(t)
    end = time.monotonic() + wait_seconds
    for t in enders:
        t.join(timeout=max(0.0, end - time.monotonic()))
    while time.monotonic() < end and any(_running(r) for r in runs):
        time.sleep(0.05)
    running = {id(r) for r in runs}
    with _LOCK:
        every = list(_RUNS.values())
    deadline = time.monotonic() + STOP_STORE_WAIT_SECONDS
    for r in every:
        _store_at_stop(r, id(r) in running, deadline)
    return len(runs)


def _store_at_stop(run: dict, was_running: bool, deadline: float) -> None:
    """At the server's stop, write what the turn's own thread has not: a finished turn whose write failed (run["unsaved"]),
    and a turn whose thread could not finish in time, as the answer it is when a complete answer had arrived, else as
    stopped by the server. A turn the thread has stored is never written over."""
    lock = run.get("store_lock")
    if lock is None or not lock.acquire(timeout=max(0.0, deadline - time.monotonic())):
        return  # the turn's own thread is writing it now
    try:
        late = run.get("unsaved")
        if late is not None:
            if _store_turn(run, late):
                with run["lock"]:
                    run.pop("unsaved", None)
                    run["stored"] = True
            return
        if run.get("stored") or not was_running or not _running(run):
            return
        with run["lock"]:  # its thread could not finish in time: store it from here
            turn = {**run["turn"], "steps": [dict(s) for s in run["turn"]["steps"]]}
            turn["seconds"] = round(time.monotonic() - run["t0"], 1)
            answered = run["answered"]
            st = run.get("st")
            numbers = list(st["numbers"]) if st else []
        if answered:
            err, fc = _judged(run, turn["text"], None, numbers, _earlier_numbers(run))
            for s in turn["steps"]:
                if s.get("status") == "running":
                    s["status"] = "failed"
            stored = {**turn, "status": _status(err), "error": err, "_numbers": sorted(set(numbers))[:TOOL_NUMBERS_PER_TURN]}
            if fc is not None:
                stored["figures_check"] = fc
        else:
            stored = _stopped_by_server(turn)
        _store_turn(run, stored)
    finally:
        lock.release()


atexit.register(stop_all)  # the second line of defence; the watcher acts first, as soon as the server says it is stopping


def conversation(sid: str) -> dict:
    """GET /api/ask/{sid}. LookupError when the id names no conversation of this kind."""
    s = db.get_session(sid)
    if not _is_conversation(s):
        raise LookupError("There is no such conversation.")
    # What is shown, and whether the conversation says it is running, rest on one look at the run, taken before the turns
    # are read from the database; no turn starts meanwhile (_LOCK). A turn that finishes during the reading is shown from
    # its run, in a conversation that says it is running (the reader asks again); a stored turn is shown only when its run
    # had finished before it was read. Looked at after the reading, a turn that finished in between was shown as the stale
    # "running" row of a conversation that said it was not running. (_reconcile looks at the run again after its own
    # reading, only to write a finished turn that could not be stored.)
    with _LOCK:
        run = _RUNS.get(sid)
        mine = run["msg_id"] if _running(run) else None
        _reconcile(sid)
        rows = _turn_messages(sid)
    turns = []
    for m in rows:
        if m["id"] == mine:
            with run["lock"]:
                turns.append(json.loads(json.dumps(_public(run["turn"]), default=str)))
        else:
            turns.append(_public(m["content"]))
    return {"id": sid, "title": s.get("title"), "created": s.get("created_at"), "running": mine is not None, "turns": turns}


def is_conversation(sid: str) -> bool:
    return _is_conversation(db.get_session(sid))
