"""V12: the MCP server's owner watch (--owner-pid, strata.mcp_server.watch_owner).

When the process the server's answer is written for is gone, the watch ends the program that started the server only when
that program's command line names claude; any other parent is never signalled and the server stops itself. A process that
has ended but was not yet collected by its parent (a zombie) counts as gone. Every process here is started by the test: a
stand-in owner, and a stand-in parent whose command line does or does not contain "claude". The real program never runs.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time

import pytest

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV = {**os.environ, "PYTHONPATH": BACKEND, "STRATA_NO_DOTENV": "1", "STRATA_SECRET_STORE": "file"}

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="process states and signals of POSIX systems")

# The stand-in parent: starts the watched child, says its pid, and stays.
WATCHING_PARENT = r'''
import subprocess, sys, time
owner = int(sys.argv[1])
code = "import time; from strata import mcp_server as M; M.watch_owner(%d, every=0.2, grace=1.0); time.sleep(120)" % owner
c = subprocess.Popen([sys.executable, "-c", code])
print(c.pid, flush=True)
time.sleep(120)
'''

# The stand-in parent of a whole server: starts it, has one calculation done (so that a worker runs), says the pids, then
# waits for the server to end and says how it ended, and stays.
SERVER_PARENT = r'''
import json, os, subprocess, sys, time
import mcp_types
owner, data, plan = int(sys.argv[1]), os.environ["STAND_IN_DATA"], json.loads(sys.argv[2])
s = subprocess.Popen([sys.executable, "-m", "strata.mcp_server", "--data-dir", data, "--owner-pid", str(owner), "--workers", "1"],
                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
def send(o):
    s.stdin.write(json.dumps(o) + "\n"); s.stdin.flush()
def answer(i):
    while True:
        o = json.loads(s.stdout.readline())
        if o.get("id") == i:
            return o
send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": mcp_types.LATEST_PROTOCOL_VERSION,
      "capabilities": {}, "clientInfo": {"name": "stand-in", "version": "0"}}})
answer(1)
send({"jsonrpc": "2.0", "method": "notifications/initialized"})
send({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "run_study", "arguments": {"plan": plan}}})
r = answer(2)
print(json.dumps({"server": s.pid, "ok": not r.get("error") and not r["result"].get("isError")}), flush=True)
rc = s.wait()  # standard input stays open: the server cannot end by reading its end
print(json.dumps({"ended": rc}), flush=True)
time.sleep(120)
'''


def _ps_children() -> dict[int, list[int]]:
    out = subprocess.run(["ps", "-A", "-o", "pid=,ppid="], capture_output=True, text=True).stdout
    kids: dict[int, list[int]] = {}
    for line in out.splitlines():
        a = line.split()
        if len(a) == 2 and a[0].isdigit() and a[1].isdigit():
            kids.setdefault(int(a[1]), []).append(int(a[0]))
    return kids


def _descendants(pid: int) -> list[int]:
    kids, found, todo = _ps_children(), [], [pid]
    while todo:
        for c in kids.get(todo.pop(), []):
            found.append(c)
            todo.append(c)
    return found


def _state(pid: int) -> str:
    return subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()


def _gone(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    st = _state(pid)
    return st == "" or st.startswith("Z")


def _wait_for(pred, seconds: float) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.1)
    return False


def _line(proc, seconds: float) -> str:
    """The next line the stand-in parent prints, or "" when none comes within `seconds`."""
    import threading
    got: list[str] = []
    t = threading.Thread(target=lambda: got.append(proc.stdout.readline()), daemon=True)
    t.start()
    t.join(seconds)
    return got[0] if got else ""


def _end(*procs) -> None:
    for p in procs:
        if p is None:
            continue
        if isinstance(p, int):
            try:
                os.kill(p, signal.SIGKILL)
            except OSError:
                pass
            continue
        if p.poll() is None:
            p.kill()
        p.wait()


def test_an_owner_that_ended_but_was_not_collected_ends_a_claude_parent():
    """The owner is killed and left uncollected (a zombie, as a server worker is under a reloader that does not collect it).
    The watch counts it as gone and ends the parent, whose command line contains "claude"."""
    owner = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"])  # kept, so it is not collected
    parent = child = None
    try:
        parent = subprocess.Popen([sys.executable, "-c", WATCHING_PARENT, str(owner.pid), "claude-stand-in"], stdout=subprocess.PIPE,
                                  text=True, env=ENV, cwd=BACKEND)
        child = int(parent.stdout.readline())
        time.sleep(1.5)
        os.kill(owner.pid, signal.SIGKILL)
        assert _wait_for(lambda: _state(owner.pid).startswith("Z"), 5), "the owner is a zombie, not collected"
        parent.wait(timeout=15)
        assert parent.returncode == -signal.SIGTERM
        assert _state(owner.pid).startswith("Z"), "it was never collected while the watch looked"
    finally:
        _end(child, parent, owner)


def test_a_parent_that_is_not_claude_is_left_alone_and_the_server_stops_itself_with_its_workers(tmp_path):
    """The server runs under a parent whose command line does not contain "claude" (a shell, a wrapper), which keeps its
    standard input open. When the owner is gone that parent is not signalled; the server ends itself, its workers closed."""
    from tests import v11_fixture as F
    if "claude" in sys.executable.lower():
        pytest.skip("this Python's own path names claude, so no stand-in parent here could be other than claude")
    F.build(tmp_path)
    owner = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"])
    parent = None
    family: list[int] = []
    try:
        parent = subprocess.Popen([sys.executable, "-c", SERVER_PARENT, str(owner.pid), json.dumps(F.UP_DAY)],  # the folder's own path may name claude
                                  stdout=subprocess.PIPE, text=True, env={**ENV, "STAND_IN_DATA": str(tmp_path)}, cwd=BACKEND)
        ready = json.loads(_line(parent, 60) or "{}")
        assert ready.get("ok"), "the calculation ran"
        family = [ready["server"]] + _descendants(ready["server"])
        assert len(family) >= 2, "the server has its calculation worker"
        os.kill(owner.pid, signal.SIGKILL)
        owner.wait()
        ended = _line(parent, 20)  # the server has ended while its input stayed open
        assert ended and json.loads(ended) == {"ended": 0}
        assert parent.poll() is None, "the parent was left alone"
        assert _wait_for(lambda: all(_gone(p) for p in family), 10), "the server's workers were closed"
    finally:
        _end(*family, parent, owner)
