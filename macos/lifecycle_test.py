#!/usr/bin/env python3
"""Lifecycle tests of the Strata application for the Mac.

    backend/.venv/bin/python macos/lifecycle_test.py              every scenario (about ten minutes)
    backend/.venv/bin/python macos/lifecycle_test.py --list       their names
    backend/.venv/bin/python macos/lifecycle_test.py NAME ...     some of them
    ... --keep                                                    leave the work folder for a look

It builds test copies of the application (another name and bundle id, the test channel compiled in, no window shown,
no Dock icon), opens them the way the Finder does (through LaunchServices, from an empty environment), and takes them
through starting, quitting, crashes and take-overs. Two kinds of copies, and of each one that carries its own code, as the
candidate does (macos/build.sh --candidate):

  real   the engine is Strata's own, on a throw-away data folder holding the browser tests' fixture;
  stub   the "engine" is a small stand-in whose behaviour the test sets (slow, deaf to a request to stop, busy,
         crashing ...), so that every branch of the supervisor is reached in seconds.

It never touches Strata's real data folder, the installed application, or a server that is already running: it uses its
own ports (8931 to 8938), its own data folders under a temporary directory, its own folders under ~/Library (removed
at the end), and it signals only processes it started. It is not part of CI: it needs a Mac with a window server.

Two things it does share with this copy of Strata. The real copies run this checkout's own engine and interface: like
the application itself, they build frontend/dist again when its sources are newer (so do not edit the sources while it
runs). And one scenario, skipped where Claude Code is not installed, lets an engine that the application started ask
the Claude Code program for its version and whether it is signed in; no question is sent to Claude.
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import plistlib
import re
import shutil
import signal
import socket
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

HOME = Path.home()
ROOT = Path(__file__).resolve().parents[1]
REALPY = ROOT / "backend" / ".venv" / "bin" / "python"
BUNDLE_ID = "local.strata-research.StrataLifecycleTest"   # (a copy that carries its code has 14 after it)
REAL_PORTS = [8931, 8932, 8933]
ONLINE_PORTS = [8934]
STUB_PORTS = [8935, 8936, 8937]
LOST_PORTS = [8938]  # the copy that does not find its folder (a list, so that a wrapper can move it like the others)
MARKER = ".strata-lifecycle-test"   # in the work folder: it is this test's own, and may be emptied by it
# The stand-in copy waits less long than the application does (macos/build.sh --time): for a holder of the data folder
# that does not answer (three minutes), for an engine that is starting (three minutes), for an update running elsewhere.
STUB_TIMES = {"holder_wait": 12, "slow_start": 5, "update_wait": 15, "working_buttons": 6}
MENU = ["Open Strata", "Restart Strata", "Check Connection Status…", "Check Historical Data Status…", "View Diagnostic Logs…",
        "Check for Updates…", "Choose Data Folder…", "Use the Usual Data Folder", "Quit Strata"]


class Failure(Exception):
    pass


class Skip(Exception):
    """The scenario does not apply on this computer."""


def expect(cond, why: str) -> None:
    if not cond:
        raise Failure(why)


def alive(pid: int) -> bool:
    if not pid or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    out = subprocess.run(["/bin/ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return bool(out) and not out.startswith("Z")  # a zombie has ended


def until(pred, seconds: float, step: float = 0.1):
    t0 = time.time()
    while time.time() - t0 < seconds:
        try:
            v = pred()
        except Exception:  # noqa: BLE001  (not there yet)
            v = None
        if v:
            return v
        time.sleep(step)
    return None


def http(method: str, port: int, path: str, body=None, timeout: float = 4):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", method=method,
                                 data=None if body is None else json.dumps(body).encode(), headers={"content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            code = r.status
    except urllib.error.HTTPError as e:
        raw, code = e.read(), e.code
    except Exception:  # noqa: BLE001  (nobody there)
        return 0, None
    try:
        return code, json.loads(raw)
    except ValueError:
        return code, raw.decode(errors="replace")


def procs() -> list[tuple[int, int, int, str]]:
    out = subprocess.run(["/bin/ps", "-axo", "pid=,ppid=,pgid=,command="], capture_output=True, text=True).stdout
    rows = []
    for line in out.splitlines():
        p = line.split(None, 3)
        if len(p) == 4:
            rows.append((int(p[0]), int(p[1]), int(p[2]), p[3]))
    return rows


def env_names(pid: int) -> set[str]:
    out = subprocess.run(["/bin/ps", "eww", "-o", "command=", "-p", str(pid)], capture_output=True, text=True).stdout
    return set(re.findall(r"(?:^|\s)([A-Za-z_][A-Za-z0-9_]*)=", out))


def port_free(port: int) -> bool:
    """Nobody listens on the port: it can be bound on this computer's own address, and nothing answers there (a program
    listening on every address would let the first test pass)."""
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind(("127.0.0.1", port))
    except OSError:
        return False
    finally:
        s.close()
    c = socket.socket()
    c.settimeout(0.5)
    try:
        c.connect(("127.0.0.1", port))
        return False
    except OSError:
        return True
    finally:
        c.close()


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def files(root: Path, times: bool = True) -> dict[str, tuple]:
    """Every file under a folder with its size, contents and (unless told not to) time: the same before and after when nothing was written."""
    return {str(p.relative_to(root)): (p.stat().st_mtime_ns if times else 0, hashlib.sha256(p.read_bytes()).hexdigest())
            for p in sorted(root.rglob("*")) if p.is_file() and not p.is_symlink()}


def signed(app: Path) -> bool:
    return subprocess.run(["/usr/bin/codesign", "--verify", "--strict", "--deep", str(app)], capture_output=True).returncode == 0


def born(pid: int) -> float:
    """When a process was started (seconds since 1970, to the second)."""
    out = subprocess.run(["/bin/ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True, env={"LC_ALL": "C"}).stdout.strip()
    return time.mktime(time.strptime(out, "%a %b %d %H:%M:%S %Y"))


def program_of(pid: int) -> str:
    """The program a process runs, as the system names it. Not always the file it was started by: the Python of python.org and
    of Homebrew begins with a small launcher and goes on as the program inside its Python.app."""
    name = ctypes.create_string_buffer(4096)
    return name.value.decode() if ctypes.CDLL("/usr/lib/libproc.dylib").proc_pidpath(pid, name, len(name)) > 0 else ""


# --------------------------------------------------------------------------------------------- the stand-in engine
STUB = r'''#!__REALPY__
# A stand-in for Strata's Python and its engine, for the application's lifecycle tests. What it does comes from the file
# named by $STUB_CTL (JSON), which the test rewrites while it runs.
import json, os, signal, subprocess, sys, threading, time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

CTL = Path(os.environ["STUB_CTL"])


def ctl():
    for _ in range(20):
        try:
            return json.loads(CTL.read_text())
        except Exception:
            time.sleep(0.01)
    return {}


C = ctl()
NOTES = Path(C["data_dir"])   # where the stand-in writes what it did, whichever folder it serves
DATA = Path(os.environ["STRATA_DATA_DIR"]) if os.environ.get("STRATA_DATA_CHOSEN") == "1" else NOTES   # V14: a folder chosen in the menu
# whose code would run: that of an application which carries its own (Python looks there first), else that of this copy of Strata
CARRIED = os.environ.get("PYTHONPATH")
CODE = Path(CARRIED).parent if CARRIED else Path(__file__).resolve().parents[3]


def note(kind, **kw):
    with open(NOTES / "stub.jsonl", "a") as f:
        f.write(json.dumps({"kind": kind, "pid": os.getpid(), "t": time.time(), **kw}) + "\n")


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def holder():
    try:
        h = json.loads((DATA / "holder.json").read_text())
    except Exception:
        return None
    return h if alive(h["pid"]) else None


a = sys.argv[1:]
if a[:2] == ["-m", "strata.desktop"]:
    cmd, rest = a[2], a[3:]
    note("helper", cmd=cmd, args=rest, env=dict(os.environ), engine_alive=bool(holder()), cwd=os.getcwd())
    time.sleep(float(C.get("helper_delay", {}).get(cmd, 0)))
    if cmd in C.get("helper_fail", []):
        for line in C.get("helper_fail_lines", []):
            print(line, file=sys.stderr)
        print("the stand-in was told to fail this command", file=sys.stderr)
        sys.exit(1)
    if cmd == "where" and C.get("where_answer") and not (NOTES / "database").exists():  # V13: what the helper says of a data folder that is not there
        out = C["where_answer"]
    elif cmd == "where" and not DATA.is_dir():
        out = {"ok": False, "state": "data_missing", "error": "Strata's data folder %s is not there." % DATA}
    elif cmd == "where":
        h = holder()
        out = {"ok": True, "data_dir": str(DATA), "code_changed": C.get("code_changed", 0),
               "home": C.get("where_home") or str(CODE), "updating": bool(C.get("updating")),
               "unfinished": "" if (NOTES / "finished").exists() else C.get("unfinished", ""),
               "running": ([{"source": "lock", "pid": h["pid"], "port": h["port"]}] if h else []) + C.get("extra_holders", [])}
        if C.get("new_library") and not (NOTES / "made").exists():
            out.update(new_library=True, question="The stand-in asks where the library is.")
    elif cmd == "folder":
        names = os.listdir(rest[0])
        kind = "library" if "app.db" in names else "other" if names else "empty"
        out = {"ok": True, "kind": kind, "path": rest[0], "shown": rest[0], "sentence": "The stand-in says: " + kind}
    elif cmd == "new-folder":
        (NOTES / "made").write_text("")
        out = {"ok": True, "data_dir": str(DATA)}
    elif cmd == "new-database":
        (NOTES / "database").write_text("")
        out = {"ok": True, "data_dir": str(DATA)}
    elif cmd == "first-backup":
        into = Path(rest[rest.index("--into") + 1])
        copy = into / "strata-backup-stand-in"
        copy.mkdir(parents=True)
        (into / "first-backup.json").write_text(json.dumps({str(DATA): str(copy)}))
        out = {"ok": True, "made": True, "backup": str(copy)}
    elif cmd == "interface":
        out = {"ok": True, "state": C.get("interface_check", "current") if "--check" in rest else C.get("interface_built", "built"),
               "detail": C.get("interface_detail", "")}
    elif cmd == "diagnostics":
        out = {"ok": True, "text": "stand-in diagnostics\n" + "\n".join(x.split("=", 1)[1] for x in rest if x.startswith("--note="))}
    elif cmd == "updates":
        out = {"ok": True, "items": C.get("updates", [])}
    elif cmd == "update":
        time.sleep(float(C.get("update_seconds", 0)))
        note("update_end", engine_alive=bool(holder()))
        out = C.get("update_result", {"ok": True, "steps": ["fetched"], "changed": True, "rebuild_app": False, "sentence": "Strata is up to date."})
        if out["ok"]:
            (NOTES / "finished").write_text("")
    else:
        out = {"ok": False, "error": "unknown command"}
    print(json.dumps(out))
    sys.exit(0)

if a[:3] != ["-m", "strata.cli", "serve"]:
    sys.exit(64)
port = int(a[a.index("--port") + 1])
START = time.time()
STARTED = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
external = os.environ.get("STUB_EXTERNAL") == "1"
note("engine_start", port=port, env=dict(os.environ), ppid=os.getppid(), pgid=os.getpgid(0), external=external)
if not external and C.get("impostor"):
    # another program takes the port before this engine does and answers there in this engine's name
    env = dict(os.environ, STUB_EXTERNAL="1", STUB_HEALTH_PID=str(os.getpid()))
    imp = subprocess.Popen([sys.argv[0], "-m", "strata.cli", "serve", "--host", "127.0.0.1", "--port", str(port)], env=env,
                           start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    note("impostor", imp=imp.pid)
    time.sleep(float(C.get("impostor_seconds", 5)))
    print("[Errno 48] error while attempting to bind on address ('127.0.0.1', %d): address already in use" % port, flush=True)
    sys.exit(1)
bad = None if external else (C.get("exit_at_start", {}).get(str(port)) or C.get("exit_at_start", {}).get("*"))
if bad:
    if C.get("race"):  # another server "won": it is running by the time this one gives up
        env = dict(os.environ, STUB_EXTERNAL="1")
        subprocess.Popen([sys.argv[0], "-m", "strata.cli", "serve", "--host", "127.0.0.1", "--port", str(C["race"])], env=env,
                         start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            if holder():
                break
            time.sleep(0.05)
    print(bad[1], flush=True)
    sys.exit(bad[0])

wanted = []
signal.signal(signal.SIGTERM, lambda *_: (note("term"), wanted.append(1)))
kids = [subprocess.Popen(["/bin/sleep", "600"]).pid for _ in range(int(C.get("children", 0)))]
if C.get("child_own_session"):
    kids.append(subprocess.Popen(["/bin/sleep", "600"], start_new_session=True).pid)
if kids:
    note("children", pids=kids)
while time.time() < START + float(C.get("start_delay", 0)):  # like the real engine, it hears a request to stop only once it has started
    time.sleep(0.05)

PAGE = """<!doctype html><html><head><title>Stand-in</title></head><body>
<h1 id="what">stand-in engine %d</h1>
<a id="dl" href="/file.csv" download>save</a>
<a id="refused" href="/refused.csv?what=x" download>save</a>
<a id="newtab" href="https://example.com/new-tab" target="_blank">new tab</a>
<a id="away" href="https://example.com/away">away</a>
<a id="inside" href="/inside">inside</a>
<button id="ask" onclick="window.answered = confirm('Delete this?')">ask</button>
</body></html>"""


class H(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, code, body, kind="application/json", extra=None):
        raw = body if isinstance(body, bytes) else (json.dumps(body) if kind == "application/json" else body).encode()
        self.send_response(code)
        self.send_header("content-type", kind)
        self.send_header("content-length", str(len(raw)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        c = ctl()
        path = self.path.split("?")[0]
        if path == "/api/health":
            time.sleep(60 if os.getpid() in c.get("deaf_pids", []) else float(c.get("health_delay", 0)))
            home = c.get("health_homes", {}).get(str(os.getpid())) or (str(CODE) if CARRIED else None)  # an engine before V14 does not say it
            self.send(200, {"ok": True, "engine_version": "stand-in", "data_dir": str(DATA), "standby": c.get("standby"),
                            "pid": int(os.environ.get("STUB_HEALTH_PID") or 0) or c.get("health_pid") or os.getpid(),
                            "started": STARTED, "desktop": c.get("health_desktop", not external), **({"home": home} if home else {})})
        elif path == "/api/desktop":
            body = {"desktop": not external, "when_closed": c.get("when_closed", {"value": "stop", "chosen": False, "ask": None}),
                    "activity": c.get("activity", {"busy": False, "sentence": ""})}
            if c.get("code"):  # V13: whether Strata's files changed after this engine started
                body["code"] = c["code"]
            self.send(200, body)
        elif path == "/file.csv":
            self.send(200, "a,b\n1,2\n", "text/csv", {"content-disposition": 'attachment; filename="file.csv"'})
        elif path == "/refused.csv":  # what the engine says instead of a file
            self.send(409, {"detail": "this result was calculated by an older engine" if "what=x" in self.path else "the address was cut"})
        elif c.get("no_pages"):   # like a server started before the interface was built
            self.send(404, {"detail": "Not Found"})
        elif c.get("drop_pages"):  # the connection ends without an answer: the page's load fails
            note("page_dropped", path=path)
            self.close_connection = True
            try:
                self.connection.shutdown(2)  # both directions
            except OSError:
                pass
        else:
            note("page", path=path)
            time.sleep(float(c.get("page_delay", 0)))   # a page that takes its time to arrive
            try:
                self.send(200, PAGE % os.getpid(), "text/html")
            except OSError:
                pass   # the window gave this load up while the page was held back

    def do_PUT(self):
        body = self.rfile.read(int(self.headers.get("content-length") or 0)).decode()
        note("put", path=self.path, body=body)
        self.send(200, {"ok": True})


try:
    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    srv.daemon_threads = True   # an answer that is being held back does not keep the stand-in from ending
except OSError:
    print("[Errno 48] error while attempting to bind on address ('127.0.0.1', %d): address already in use" % port, flush=True)
    sys.exit(1)
(DATA / "holder.json").write_text(json.dumps({"pid": os.getpid(), "port": port}))
threading.Thread(target=srv.serve_forever, daemon=True).start()
note("engine_up", port=port)
crash = C.get("crash_after")
while True:
    time.sleep(0.05)
    c = ctl()
    if wanted and not c.get("ignore_term"):
        break
    if c.get("crash_now") == os.getpid() or (crash is not None and time.time() > START + float(C.get("start_delay", 0)) + float(crash)):
        note("crash")
        os._exit(int(c.get("crash_code", 1)))
time.sleep(float(ctl().get("stop_seconds", 0)))
note("engine_stop")
try:
    if holder() and holder()["pid"] == os.getpid():
        (DATA / "holder.json").unlink()
except OSError:
    pass
sys.exit(0)
'''

STUB_BUILD = r'''#!__REALPY__
# The stand-in for macos/build.sh in the stand-in copy of Strata: it records how it was called.
import json, os, sys, time
from pathlib import Path
C = json.loads(Path(os.environ["STUB_CTL"]).read_text())
DATA = Path(C["data_dir"])
a = sys.argv[1:]
def note(**kw):
    with open(DATA / "stub.jsonl", "a") as f:
        f.write(json.dumps({"kind": "build", "t": time.time(), "args": a, **kw}) + "\n")
if a[:1] == ["--stage"]:
    note()
    print("stand-in build: staged" if not C.get("build_fails") else "stand-in build: the compiler said no")
    sys.exit(1 if C.get("build_fails") else 0)
if a[:1] == ["--swap"]:
    pid = int(a[a.index("--after-pid") + 1])
    t0 = time.time()
    while time.time() - t0 < 60:
        try:
            os.kill(pid, 0)
        except OSError:
            break
        time.sleep(0.1)
    try:
        os.kill(pid, 0); gone = False
    except OSError:
        gone = True
    note(waited_for=pid, gone=gone)
    sys.exit(0)
sys.exit(2)
'''


class Copy:
    """One test copy of the application, its channel and its folders."""

    def __init__(self, work: Path, name: str, ports: list[int], env: dict[str, str], checkout: Path | None = None,
                 times: dict[str, float] | None = None, carry: bool = False, own_pages: bool = False):
        """`carry`: the code and a page are inside the application, and `checkout` is only used for its Python and its data. `own_pages`: Strata's
        own pages, built for the test, in place of the one-line page of the others."""
        self.name, self.ports, self.env, self.checkout, self.times, self.carry = name, ports, env, checkout, times or {}, carry
        self.bundle_id = BUNDLE_ID + ("14" if carry else "")
        self.app_name = "Strata Lifecycle Test 14" if carry else "Strata"   # what it calls itself in its menus
        self.own_pages, self.pages = own_pages, work / ("strata-pages" if own_pages else "pages")
        self.out = work / "build"   # where macos/build.sh works: not the checkout's own macos/build.noindex
        self.dir = work / name
        self.app = self.dir / f"{name}.app"
        self.exe = self.app / "Contents" / "MacOS" / "Strata"
        self.chan = self.dir / "chan"
        self.support = HOME / "Library" / "Application Support" / f"StrataLifecycleTest-{name}"
        self.logs = HOME / "Library" / "Logs" / f"StrataLifecycleTest-{name}"
        self.built = False

    def build(self) -> None:
        if self.built:
            return
        self.chan.mkdir(parents=True, exist_ok=True)
        cmd = ["/bin/bash", str(ROOT / "macos" / "build.sh"), "--out", str(self.out), "--test", str(self.app), "--test-dir", str(self.chan),
               "--support-name", f"StrataLifecycleTest-{self.name}", "--ports", " ".join(map(str, self.ports)), "--hidden"]
        for k, v in self.env.items():
            cmd += ["--env", f"{k}={v}"]
        for k, v in self.times.items():
            cmd += ["--time", f"{k}={v}"]
        if self.checkout:
            cmd += ["--checkout", str(self.checkout)]
        if self.carry:  # a page of the test's own: what the application carries is what its window shows
            if self.own_pages:
                r = subprocess.run([str(ROOT / "frontend/node_modules/.bin/vite"), "build", "--outDir", str(self.pages), "--emptyOutDir"], cwd=ROOT / "frontend", capture_output=True, text=True)
                expect(r.returncode == 0, f"the pages could not be built: {(r.stderr or r.stdout)[-600:]}")
            self.pages.mkdir(exist_ok=True)
            if not self.own_pages:
                (self.pages / "index.html").write_text("<!doctype html><html><head><title>Carried</title></head><body><h1>the page this application carries</h1></body></html>")
            cmd += ["--carry", "--pages", str(self.pages)]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            raise Failure(f"the test copy {self.name} could not be built:\n{(r.stdout + r.stderr)[-1500:]}")
        self.built = True

    @property
    def code(self) -> Path:
        """Where an application that carries its code puts it to run it."""
        with open(self.app / "Contents" / "Info.plist", "rb") as f:
            return self.support / "Code" / plistlib.load(f)["StrataCodeStamp"]

    # ---- what it says
    def state(self) -> dict:
        try:
            return json.loads((self.chan / "state.json").read_text())
        except (OSError, ValueError):
            return {}

    def cmd(self, c: str, arg=None, timeout: float = 30) -> dict:
        i = uuid.uuid4().hex[:8]
        tmp = self.chan / f".command.{i}"
        tmp.write_text(json.dumps({"id": i, "cmd": c, "arg": arg}))
        os.rename(tmp, self.chan / "command.json")
        res = self.chan / f"result-{i}.json"
        got = until(lambda: json.loads(res.read_text()) if res.exists() else None, timeout)
        if got is None:
            raise Failure(f"the application did not answer the command {c!r} within {timeout}s")
        res.unlink(missing_ok=True)
        return got

    def wait(self, pred, seconds: float, what: str) -> dict:
        got = until(lambda: (lambda s: s if s and pred(s) else None)(self.state()), seconds)
        if got is None:
            s = self.state()
            brief = {k: s.get(k) for k in ("phase", "title", "detail", "port", "owned", "pid", "page_ready", "overlay_visible", "notice")}
            raise Failure(f"{what}: not within {seconds:.0f}s. State: {json.dumps(brief)[:700]}\nLog:\n" + "\n".join(self.log().splitlines()[-12:]))
        return got

    def up(self, seconds: float = 60, **more) -> dict:
        return self.wait(lambda s: s.get("phase") == "running" and s.get("page_ready") and all(s.get(k) == v for k, v in more.items()),
                         seconds, f"{self.name}: running with its page shown" + (f" and {more}" if more else ""))

    def eval(self, js: str):
        r = self.cmd("eval", js)
        if "error" in r:
            raise Failure(f"the page could not run {js[:80]!r}: {r['error'][:300]}")
        return r.get("value")

    def answers(self, **kw) -> None:
        (self.chan / "answers.json").write_text(json.dumps(kw))

    def asked(self) -> list[dict]:
        try:
            return [json.loads(x) for x in (self.chan / "asked.jsonl").read_text().splitlines() if x.strip()]
        except OSError:
            return []

    def log(self) -> str:
        try:
            return (self.logs / "launcher.log").read_text(errors="replace")
        except OSError:
            return ""

    def engine_log(self) -> str:
        try:
            return (self.logs / "engine.log").read_text(errors="replace")
        except OSError:
            return ""

    # ---- what is done to it
    def app_pids(self) -> list[int]:
        return [p for p, _, _, c in procs() if c.startswith(str(self.exe))]

    def launch(self, env: dict[str, str] | None = None, again: bool = False) -> None:
        """Open the copy from an empty environment. `again`: the way the Dock or Spotlight opens an application that is
        running already (the system tells the running one; no second copy is started, and the state file stays)."""
        if not again:
            (self.chan / "state.json").unlink(missing_ok=True)
        e = [f"{k}={v}" for k, v in (env or {}).items()]
        how = ["-g"] if again else ["-n", "-g"]
        r = subprocess.run(["/usr/bin/env", "-i", *e, "/usr/bin/open", *how, str(self.app)], capture_output=True, text=True)
        expect(r.returncode == 0, f"open failed: {r.stderr.strip()}")

    def quit(self, how: str = "quit", seconds: float = 40) -> float:
        pids = self.app_pids()
        t0 = time.time()
        self.cmd(how)
        expect(until(lambda: not any(alive(p) for p in pids), seconds), f"the application was still running {seconds:.0f}s after {how}")
        return time.time() - t0

    def mine(self) -> list[int]:
        """Processes this copy started, found by what only they can have on their command line."""
        marks = [str(self.exe)] + [f"serve --host 127.0.0.1 --port {p}" for p in self.ports]
        return [p for p, _, _, c in procs() if any(m in c for m in marks) and p != os.getpid()]

    def stop_everything(self) -> None:
        """End this copy and the engines on its ports, without ceremony (between scenarios and at the end)."""
        for p in self.app_pids():
            try:
                os.kill(p, signal.SIGKILL)
            except OSError:
                pass
        until(lambda: not self.app_pids(), 5)
        for p in self.mine():
            try:
                os.kill(p, signal.SIGKILL)
            except OSError:
                pass
        until(lambda: not self.mine(), 5)

    def forget(self) -> None:
        """Back to a copy that has never run: no record, no logs, no questions on file."""
        for d in (self.support, self.logs):
            shutil.rmtree(d, ignore_errors=True)
        for f in self.chan.glob("*"):
            if f.is_file():
                f.unlink()
        subprocess.run(["/usr/bin/defaults", "delete", self.bundle_id], capture_output=True)  # the chosen folders, the zoom, window places


class World:
    def __init__(self, work: Path):
        self.work = work
        self.extra: list[int] = []   # processes a scenario started itself
        self.real_data = work / "real" / "data"
        self.stub_data = work / "stub" / "data"
        self.stub_ctl = work / "stub" / "ctl.json"
        self.stub_checkout = work / "stub" / "checkout"
        self.template = work / "template"
        real_env = {"STRATA_DATA_DIR": str(self.real_data), "STRATA_OFFLINE": "1", "STRATA_SECRET_STORE": "file", "STRATA_NO_DOTENV": "1"}
        self.real = Copy(work, "real", REAL_PORTS, real_env)
        # (a test copy refuses to run without a data folder of its own; the stand-in keeps its notes there)
        self.stub_env = {"STUB_CTL": str(self.stub_ctl), "STRATA_DATA_DIR": str(self.stub_data)}
        self.stub = Copy(work, "stub", STUB_PORTS, self.stub_env, checkout=self.stub_checkout, times=STUB_TIMES)
        self.real_env = real_env
        # Strata's own engine again, on a throw-away data folder of its own, but not offline: it may start the Claude Code
        # program (never a question to Claude). The collector is off, so nothing is fetched.
        self.online_data = work / "online" / "data"
        self.online = Copy(work, "online", ONLINE_PORTS, {"STRATA_DATA_DIR": str(self.online_data), "STRATA_SECRET_STORE": "file",
                                                          "STRATA_NO_DOTENV": "1", "STRATA_COLLECTOR": "0"})
        # copies that carry their own code (V14): beside the same stand-in "installed" copy, and with Strata's own engine on a
        # stand-in installed copy that holds nothing but a Python environment
        self.carried = Copy(work, "carried", STUB_PORTS, self.stub_env, checkout=self.stub_checkout, times=STUB_TIMES, carry=True)
        self.installed = work / "installed"
        self.carried_data = work / "carriedreal" / "data"
        self.carried_real = Copy(work, "carriedreal", REAL_PORTS, {**real_env, "STRATA_DATA_DIR": str(self.carried_data)}, checkout=self.installed, carry=True)
        self.tryout_data = work / "tryout" / "data"
        self.tryout = Copy(work, "tryout", REAL_PORTS, {**real_env, "STRATA_DATA_DIR": str(self.tryout_data)}, checkout=self.installed, carry=True, own_pages=True)
        self.copies = [self.real, self.stub, self.online, self.carried, self.carried_real, self.tryout]
        # every process this test starts has one of these folders on its command line; nothing else is ever looked for
        self.own = [str(work / n) + "/" for n in ("real", "stub", "online", "lost", "inst", "build", "carried", "carriedreal", "installed", "tryout")]

    # ---- the real engine's data folder: a copy of a seeded template
    def seed(self) -> None:
        if not self.template.exists():
            part = self.work / "template.partial"
            shutil.rmtree(part, ignore_errors=True)
            env = {"HOME": str(HOME), "PATH": "/usr/bin:/bin", "STRATA_DATA_DIR": str(part), "STRATA_OFFLINE": "1",
                   "STRATA_SECRET_STORE": "file", "STRATA_NO_DOTENV": "1"}
            for args in ([str(part)], ["--v12", str(part)]):
                r = subprocess.run([str(REALPY), "-m", "tests.e2e_seed", *args], cwd=ROOT / "backend", env=env, capture_output=True, text=True)
                expect(r.returncode == 0, f"the fixture could not be written: {(r.stderr or r.stdout)[-600:]}")
            os.rename(part, self.template)

    def fresh_real(self) -> Copy:
        self.seed()
        self.real.build()
        self.real.stop_everything()
        self.real.forget()
        shutil.rmtree(self.real_data, ignore_errors=True)
        shutil.copytree(self.template, self.real_data)
        return self.real

    def fresh_online(self) -> Copy:
        self.seed()
        self.online.build()
        self.online.stop_everything()
        self.online.forget()
        shutil.rmtree(self.online_data, ignore_errors=True)
        shutil.copytree(self.template, self.online_data)
        return self.online

    def fresh_tryout(self) -> Copy:
        """The application as it is first opened on a Mac that has Strata's Python environment and no library."""
        self.empty_installed()
        self.tryout.build()
        self.tryout.stop_everything()
        self.tryout.forget()
        shutil.rmtree(self.tryout_data, ignore_errors=True)
        self.tryout_data.mkdir(parents=True)   # the usual folder would be made by itself; one that is named, as a test's must be, has to be there
        return self.tryout

    def fresh_carried_real(self) -> Copy:
        c = self.carried_real
        self.seed()
        c.build()
        c.stop_everything()
        c.forget()
        self.empty_installed()
        shutil.rmtree(self.carried_data, ignore_errors=True)
        shutil.copytree(self.template, self.carried_data)
        return c

    def empty_installed(self) -> None:
        shutil.rmtree(self.installed, ignore_errors=True)
        (self.installed / "backend" / "strata").mkdir(parents=True)
        (self.installed / "backend" / "strata" / "desktop.py").write_text("raise SystemExit('the installed copy ran instead of the code the application carries')\n")
        (self.installed / "backend" / ".venv").symlink_to(REALPY.parents[1])

    # ---- the stand-in
    def ctl(self, **kw) -> None:
        try:
            cur = json.loads(self.stub_ctl.read_text())
        except (OSError, ValueError):
            cur = {}
        for k, v in kw.items():
            if v is None:
                cur.pop(k, None)
            else:
                cur[k] = v
        tmp = self.stub_ctl.with_suffix(".tmp")
        tmp.write_text(json.dumps(cur))
        os.rename(tmp, self.stub_ctl)

    def notes(self, kind: str | None = None) -> list[dict]:
        try:
            rows = [json.loads(x) for x in (self.stub_data / "stub.jsonl").read_text().splitlines() if x.strip()]
        except OSError:
            return []
        return [r for r in rows if kind is None or r["kind"] == kind]

    def fresh_stub(self, copy: Copy | None = None, **ctl) -> Copy:
        """The stand-in copy (or the one that carries its code), its stand-in Strata and an empty data folder, as if never used."""
        copy = copy or self.stub
        copy.build()
        copy.stop_everything()
        # the stand-in copy of Strata, written anew each time (a work folder that is kept may hold an older one)
        py = self.stub_checkout / "backend" / ".venv" / "bin" / "python"
        py.parent.mkdir(parents=True, exist_ok=True)
        (self.stub_checkout / "backend" / "strata").mkdir(parents=True, exist_ok=True)
        (self.stub_checkout / "backend" / "strata" / "desktop.py").write_text("# the stand-in copy of Strata of macos/lifecycle_test.py\n")
        py.write_text(STUB.replace("__REALPY__", str(REALPY)))
        py.chmod(0o755)
        (self.stub_checkout / "macos").mkdir(exist_ok=True)
        b = self.stub_checkout / "macos" / "build.py"
        b.write_text(STUB_BUILD.replace("__REALPY__", str(REALPY)))
        (self.stub_checkout / "macos" / "build.sh").write_text(f'#!/bin/bash\nexec "{REALPY}" -I "{b}" "$@"\n')
        self.stop_extra()
        for p, _, _, c in procs():  # stand-in engines from an earlier scenario
            if str(self.stub_checkout) in c and p != os.getpid():
                try:
                    os.kill(p, signal.SIGKILL)
                except OSError:
                    pass
        copy.forget()
        shutil.rmtree(self.stub_data, ignore_errors=True)
        self.stub_data.mkdir(parents=True)
        self.stub_ctl.unlink(missing_ok=True)
        self.ctl(data_dir=str(self.stub_data), **ctl)
        return copy

    def external_stub(self, port: int, ctl: Path | None = None) -> int:
        """A stand-in engine started by the test itself: 'Strata running from a terminal'. `ctl`: another control file
        than the stand-in copy's own (a server for another data folder)."""
        env = {"HOME": str(HOME), "PATH": "/usr/bin:/bin", "STUB_CTL": str(ctl or self.stub_ctl), "STUB_EXTERNAL": "1"}
        p = subprocess.Popen([str(self.stub_checkout / "backend" / ".venv" / "bin" / "python"), "-m", "strata.cli", "serve", "--host", "127.0.0.1",
                              "--port", str(port)], env=env, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.extra.append(p.pid)
        expect(until(lambda: http("GET", port, "/api/health")[0] == 200, 10), "the stand-in engine started by the test did not come up")
        return p.pid

    def sleeper(self) -> int:
        p = subprocess.Popen(["/bin/sleep", "600"], start_new_session=True)
        self.extra.append(p.pid)
        return p.pid

    def stop_extra(self) -> None:
        for n in self.notes("children"):   # the sleepers a stand-in engine started, if they are still the same processes
            for p in n["pids"]:
                cmd = subprocess.run(["/bin/ps", "-o", "command=", "-p", str(p)], capture_output=True, text=True).stdout.strip()
                if cmd == "/bin/sleep 600":
                    self.extra.append(p)
        marks = ["/bin/sleep 600", "time.sleep(600)", *self.own]   # what the test's own extra processes have on their command lines
        for p in self.extra:
            cmd = subprocess.run(["/bin/ps", "-o", "command=", "-p", str(p)], capture_output=True, text=True).stdout.strip()
            if not any(m in cmd for m in marks):
                continue   # it has ended, and the number may be another program's by now
            try:
                os.kill(p, signal.SIGKILL)
            except OSError:
                pass
        for p in self.extra:
            try:
                os.waitpid(p, os.WNOHANG)
            except OSError:
                pass
        self.extra = []

    def cleanup(self) -> None:
        for c in self.copies:
            if c.built:
                c.stop_everything()
        self.stop_extra()
        for p, _, _, c in procs():
            if any(o in c for o in self.own) and p != os.getpid():
                try:
                    os.kill(p, signal.SIGKILL)
                except OSError:
                    pass
        for c in self.copies:
            for d in (c.support, c.logs):
                shutil.rmtree(d, ignore_errors=True)
            subprocess.run(["/usr/bin/defaults", "delete", c.bundle_id], capture_output=True)
        for sub in ("WebKit", "Caches", "HTTPStorages", "Saved Application State"):   # what the system kept for the test copies' web view
            for d in (HOME / "Library" / sub).glob(BUNDLE_ID + "*"):
                shutil.rmtree(d, ignore_errors=True)
        for f in (HOME / "Library" / "Preferences").glob(BUNDLE_ID + "*.plist"):   # `defaults delete` leaves an empty file behind
            f.unlink(missing_ok=True)


SCENARIOS: list = []


def scenario(fn):
    SCENARIOS.append(fn)
    return fn


def gone(pids, seconds: float = 10) -> bool:
    return bool(until(lambda: not any(alive(p) for p in pids), seconds))


# ============================================================================================== with Strata's own engine
@scenario
def real_cold_start(w: World):
    """Opened from an empty environment: starts the engine by itself, shows the site, with nothing inherited from a shell."""
    c = w.fresh_real()
    expect(port_free(REAL_PORTS[0]), "the test's own port is in use")
    c.launch()
    s = c.up(90)
    expect(s["owned"] and s["port"] == REAL_PORTS[0], f"the engine is not the application's own on the first port: {s['owned']}, {s['port']}")
    code, h = http("GET", s["port"], "/api/health")
    expect(code == 200 and h["pid"] == s["pid"] and h["desktop"] is True, f"health does not describe the engine the application started: {h}")
    expect(Path(h["data_dir"]).resolve() == w.real_data.resolve(), "the engine serves another data folder")
    rows = {p: (pp, pg, cmd) for p, pp, pg, cmd in procs()}
    app = s["app_pid"]
    expect(rows[app][0] == 1, f"the application was not started by the system (parent {rows[app][0]})")
    expect(rows[s["pid"]][0] == app and rows[s["pid"]][1] == s["pid"], "the engine is not the application's child in a group of its own")
    expect(s["nofile"] >= 10240, f"the open-file limit was not raised ({s['nofile']})")
    names = env_names(s["pid"])
    bad = sorted(n for n in names if n.startswith(("CLAUDE", "ANTHROPIC")) or n in ("SSH_AUTH_SOCK", "ALPACA_API_KEY", "ALPACA_API_SECRET"))
    expect(not bad, f"the engine's environment holds {bad}")
    expect({"HOME", "USER", "LOGNAME", "PATH", "STRATA_DESKTOP", "STRATA_PUBLIC_URL"} <= names, f"the engine's environment lacks a name: {sorted(names)}")
    look = "return {text: document.body.innerText.slice(0, 400), secure: window.isSecureContext, path: location.pathname}"
    page = until(lambda: (lambda p: p if "Library" in p["text"] else None)(c.eval(look)), 15) or c.eval(look)  # drawn a moment after it arrived
    expect("Library" in page["text"] and page["secure"] and page["path"] == "/", f"the page is not Strata's home page: {page}")
    expect(not s["overlay_visible"], "the start-up view still covers the page")
    expect(mode(c.support) == 0o700 and mode(c.logs) == 0o700, "the application's folders are open to others")
    for f in (c.logs / "launcher.log", c.logs / "engine.log", c.support / "launcher.json"):
        expect(mode(f) == 0o600, f"{f.name} is readable by others ({oct(mode(f))})")
    titles = c.cmd("menu_titles")["titles"]
    expect(all(t in titles for t in MENU), f"menu items are missing: {[t for t in MENU if t not in titles]}")
    expect("Quit and Stop Background Collection" not in titles, "the extra Quit item shows although nothing would keep running")


@scenario
def real_library_that_cannot_be_opened_as_it_is(w: World):
    """V14, second round, with Strata's own engine: a library this user may not write to is not opened, and is once he may; one
    without its database asks, and goes on without it with the results that are there."""
    c = w.fresh_real()
    data = w.real_data
    data.chmod(0o555)
    try:
        c.launch()
        s = c.wait(lambda x: x.get("phase") == "failed", 60, "the window saying the folder cannot be written")
        expect(s["title"] == "Strata may not write in its data folder" and "this user may not write in it" in s["detail"] and "data" in s["overlay_buttons"], f"what the window says: {s['title']} / {s['detail']}")
    finally:
        data.chmod(0o755)
    (data / "app.db").rename(w.work / "app.db-elsewhere")
    for left in data.glob("app.db-*"):
        left.unlink()
    c.cmd("press", "retry")
    s = c.wait(lambda x: x.get("phase") == "failed" and x.get("title") == "Your library's database is missing", 60, "the question about the database")
    expect("app.db is not there" in s["detail"] and "without" in s["overlay_buttons"] and not (data / "app.db").exists(), f"what the window says: {s['detail']}, {s['overlay_buttons']}")
    c.cmd("press", "without")
    s = c.up(90)
    status, got = http("GET", s["port"], "/api/lib/entries")
    expect(status == 200 and got.get("entries") and (data / "app.db").is_file(), f"the saved results are not there: {status} {str(got)[:200]}")
    c.quit()


@scenario
def real_saved_research_and_status(w: World):
    """The saved results are there, and the two "Check ... Status" menu items show the status page without a reload."""
    c = w.fresh_real()
    c.launch()
    s = c.up(90)
    code, lib = http("GET", s["port"], "/api/lib/entries")
    n = len(lib.get("entries", lib) if isinstance(lib, dict) else lib)
    expect(code == 200 and n >= 3, f"the fixture's saved results are not in the library ({code}, {n})")
    c.eval("window.__kept = 'yes'; return 1")
    for item, where, section in (("connections", "/status#connections", "status-connections"), ("data", "/status#data", "status-data")):
        c.cmd("menu", item)
        got = until(lambda: (lambda v: v if v["where"] == where and v["section"] else None)(
            c.eval(f"return {{where: location.pathname + location.hash, kept: window.__kept, section: (document.querySelector('[data-testid={section}]') || {{}}).innerText || ''}}")), 15)
        expect(got, f"the menu item did not show {where}")
        expect(got["kept"] == "yes", "the page was loaded again instead of moving by itself")
    expect("The Mac application started it" in c.eval("return document.querySelector('[data-testid=status-connections]').innerText"),
           "the status page does not say that the application started the engine")
    c.cmd("menu", "settings")
    expect(until(lambda: c.eval("return location.pathname") == "/settings", 10), "Settings… did not show the settings page")
    c.eval("window.dispatchEvent(new CustomEvent('strata:navigate', {detail: '/library'})); return 1")
    shown = until(lambda: (lambda v: v if v["path"] == "/library" and "XYZ" in v["text"] else None)(
        c.eval("return {path: location.pathname, text: document.body.innerText.slice(0, 6000)}")), 15)
    expect(shown, "the library page does not list the fixture's saved results")


@scenario
def real_diagnostics_hide_credentials(w: World):
    """View Diagnostic Logs and Copy Diagnostics show both logs without a stored key, an e-mail address or the user's name."""
    c = w.fresh_real()
    c.launch()
    s = c.up(90)
    key = "PKLIFECYCLEFAKE0123456789"
    code, _ = http("PUT", s["port"], "/api/settings", {"settings": {}, "secrets": {"ALPACA_API_KEY": key}})
    expect(code == 200, f"the test key could not be stored in the throw-away folder ({code})")
    with open(c.logs / "engine.log", "a") as f:
        f.write(f"planted line: key {key} mail someone@example.com home {HOME}/x token sk-ant-api03-abcdefghijklmnopqrstuvwxyz012345\n")
    c.cmd("menu", "logs")
    text = until(lambda: (lambda t: t if "planted line" in t else None)(c.cmd("logs_text")["text"]), 30)
    expect(text, "the planted line of the engine's log is not in the diagnostic window")
    for secret in (key, "someone@example.com", str(HOME), "sk-ant-api03-abcdefghijklmnopqrstuvwxyz012345", HOME.name):
        expect(secret not in text, f"the diagnostic text holds {secret[:12]}…")
    expect("Engine log" in text and "Application log" in text and "started by this application" in text, "a part of the report is missing")
    c.answers(copied=0)
    c.cmd("menu", "copy")
    copied = until(lambda: (lambda t: t if "planted line" in t else None)(c.cmd("pasteboard")["text"]), 30)
    expect(copied and key not in copied and HOME.name not in copied, "Copy Diagnostics did not copy the cleaned text")
    expect(until(lambda: any(a["key"] == "copied" for a in c.asked()), 10), "nothing said that the diagnostics were copied")


@scenario
def real_quit_and_reopen(w: World):
    """Quit stops the engine cleanly and frees everything; opening again starts a new one on the same data."""
    c = w.fresh_real()
    c.launch()
    s = c.up(90)
    first = s["pid"]
    http("PUT", s["port"], "/api/settings", {"settings": {"app.when_closed": "stop"}})
    took = c.quit()
    expect(gone([first], 5), "the engine outlived the application")
    expect(port_free(s["port"]), "the port is still taken after Quit")
    expect("Application shutdown complete." in c.engine_log(), "the engine was not stopped in an orderly way")
    expect(not (c.support / "launcher.json").exists(), "the record of the engine was left behind")
    expect(c.log().rstrip().endswith("closed"), "the application's log does not end with its closing")
    expect(took < 15, f"Quit took {took:.1f}s")
    expect(not c.mine(), f"processes were left behind: {c.mine()}")
    c.launch()
    s2 = c.up(90)
    expect(s2["pid"] != first and s2["owned"], "the second opening did not start a new engine")
    code, d = http("GET", s2["port"], "/api/desktop")
    expect(code == 200 and d["when_closed"]["chosen"] is True, "what was saved before Quit is not there after opening again")
    c.quit()


@scenario
def real_second_copy_joins_the_first(w: World):
    """Opening the application again while it runs starts nothing: the second copy leaves, the first stays as it is."""
    c = w.fresh_real()
    c.launch()
    s = c.up(90)
    first = c.app_pids()
    c.launch()
    time.sleep(3)
    expect(c.app_pids() == first, f"a second copy is running: {c.app_pids()} (first {first})")
    code, h = http("GET", s["port"], "/api/health")
    expect(code == 200 and h["pid"] == s["pid"], "the engine changed when the application was opened again")
    expect(len([p for p in c.mine() if p not in first]) == 1, "more than one engine is running")
    expect("another copy of the application was opened" in c.log(), "the first copy was not told to come to the front")
    c.quit()


@scenario
def real_engine_killed_is_started_again(w: World):
    """The engine dies: the application starts it again and shows the page again."""
    c = w.fresh_real()
    c.launch()
    s = c.up(90)
    os.kill(s["pid"], signal.SIGKILL)
    s2 = c.wait(lambda x: x.get("phase") == "running" and x.get("page_ready") and x.get("pid") not in (0, s["pid"]), 60, "a new engine after the kill")
    expect(s2["generation"] > s["generation"] and s2["owned"], "the page was not loaded again for the new engine")
    expect("ended by itself" in c.log(), "the log does not say that the engine ended by itself")
    expect(http("GET", s2["port"], "/api/health")[0] == 200, "the new engine does not answer")
    c.quit()
    expect(not c.mine(), f"processes were left behind: {c.mine()}")


@scenario
def real_application_killed_engine_is_found_again(w: World):
    """The application is killed: the engine keeps running; the next opening finds it, and Quit then stops it."""
    c = w.fresh_real()
    c.launch()
    s = c.up(90)
    for p in c.app_pids():
        os.kill(p, signal.SIGKILL)
    expect(gone(c.app_pids(), 5), "the application survived SIGKILL")
    time.sleep(1)
    expect(alive(s["pid"]) and http("GET", s["port"], "/api/health")[0] == 200, "the engine went down with the application")
    c.launch()
    s2 = c.up(60)
    expect(s2["pid"] == s["pid"] and s2["owned"], f"the running engine was not taken up again as the application's own: {s2['pid']}, {s2['owned']}")
    expect("started by this application earlier" in c.log(), "the log does not say the engine was found again")
    expect(len([p for p in c.mine() if p not in c.app_pids()]) == 1, "a second engine was started")
    c.quit()
    expect(gone([s["pid"]], 5), "Quit did not stop the engine that was found again")


@scenario
def real_engine_started_elsewhere_is_used_and_left_alone(w: World):
    """Strata already runs from a terminal: the application uses it, never stops it, and starts its own once it has gone."""
    c = w.fresh_real()
    env = {"HOME": str(HOME), "USER": HOME.name, "LOGNAME": HOME.name, "PATH": "/usr/bin:/bin", **w.real_env}
    ext = subprocess.Popen([str(REALPY), "-m", "strata.cli", "serve", "--host", "127.0.0.1", "--port", str(REAL_PORTS[1])], cwd=ROOT, env=env,
                           start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    w.extra.append(ext.pid)
    expect(until(lambda: http("GET", REAL_PORTS[1], "/api/health")[0] == 200, 60), "the engine started by the test did not come up")
    c.launch()
    s = c.up(60)
    expect(s["pid"] == ext.pid and not s["owned"] and s["port"] == REAL_PORTS[1], f"the running engine was not used: {s['pid']}, {s['owned']}, {s['port']}")
    expect(len([p for p in c.mine() if p not in c.app_pids()]) == 1, "a second engine was started on the same data folder")
    c.cmd("menu", "restart")
    expect(until(lambda: any(a["key"] == "restart_external" for a in c.asked()), 5), "Restart did not explain that the engine was started elsewhere")
    time.sleep(1)
    expect(alive(ext.pid) and c.state()["pid"] == ext.pid, "Restart touched the engine that was started elsewhere")
    c.quit()
    time.sleep(1)
    expect(alive(ext.pid) and http("GET", REAL_PORTS[1], "/api/health")[0] == 200, "Quit stopped an engine the application had not started")
    c.launch()
    c.up(60, owned=False)
    ext.terminate()
    ext.wait(30)
    s3 = c.wait(lambda x: x.get("phase") == "running" and x.get("owned") and x.get("page_ready"), 60, "the application's own engine after the other one stopped")
    expect(s3["pid"] != ext.pid and s3["port"] == REAL_PORTS[0], "the application did not start its own engine on its first port")
    c.quit()
    expect(not c.mine(), f"processes were left behind: {c.mine()}")


@scenario
def real_keep_collecting_when_closed(w: World):
    """With the collector on, Quit asks once what closing should mean; "keep" leaves the engine running and it is found again."""
    c = w.fresh_real()
    c.launch()
    s = c.up(90)
    code, _ = http("PUT", s["port"], "/api/collector/config", {"enabled": True})
    code2, d = http("GET", s["port"], "/api/desktop")
    expect(code == 200 and code2 == 200 and d["when_closed"]["ask"], f"with the collector on and nothing chosen there is nothing to ask ({code}, {d.get('when_closed')})")
    c.answers(when_closed=2)  # Cancel
    c.cmd("quit")
    time.sleep(2)
    expect(c.app_pids() and c.state()["phase"] == "running", "Cancel did not keep the application open")
    c.answers(when_closed=1)  # Keep Collecting
    c.quit()
    asked = [a for a in c.asked() if a["key"] == "when_closed"]
    expect(len(asked) == 2 and asked[0]["buttons"][:2] == ["Stop When I Quit", "Keep Collecting"], f"the question was not the server's: {asked}")
    expect(alive(s["pid"]) and http("GET", s["port"], "/api/health")[0] == 200, "the engine was stopped although its owner chose to keep collecting")
    expect(http("GET", s["port"], "/api/desktop")[1]["when_closed"]["value"] == "keep", "the choice was not saved")
    c.launch()
    s2 = c.up(60)
    expect(s2["pid"] == s["pid"] and s2["owned"], "the engine that was left running was not found again")
    titles = until(lambda: (lambda t: t if "Quit and Stop Background Collection" in t else None)(c.cmd("menu_titles")["titles"]), 10)
    expect(titles, "the menu does not offer to quit and stop the collection")
    c.answers()
    c.quit()  # asks nothing now
    expect(len([a for a in c.asked() if a["key"] == "when_closed"]) == 2, "the question was asked again")
    expect(alive(s["pid"]), "a plain Quit stopped the engine")
    c.launch()
    c.up(60)
    c.quit("quit_stop")
    expect(gone([s["pid"]], 10) and port_free(s["port"]), "Quit and Stop Background Collection left the engine running")


@scenario
def real_port_taken_by_another_program(w: World):
    """Something else listens on Strata's usual port: the application uses its next one and says so in its log."""
    c = w.fresh_real()
    blocker = socket.socket()
    blocker.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    blocker.bind(("127.0.0.1", REAL_PORTS[0]))
    blocker.listen(5)
    try:
        c.launch()
        s = c.up(90)
        expect(s["port"] == REAL_PORTS[1] and s["owned"], f"the application did not move to its next port ({s['port']})")
        expect(s["url"].startswith(f"http://127.0.0.1:{REAL_PORTS[1]}/"), "the page was not loaded from the port in use")
        expect("another port is used" in c.log(), "the log does not say why another port is used")
        c.quit()
    finally:
        blocker.close()


@scenario
def real_claude_code_is_found_without_a_shell(w: World):
    """Opened from an empty environment, the engine the application started finds the Claude Code program and can ask it
    whether it is signed in. (The program is asked for its version and its sign-in state; no question is sent to Claude.)"""
    places = [HOME / ".local" / "bin" / "claude", Path("/opt/homebrew/bin/claude"), Path("/usr/local/bin/claude")]
    if not any(p.exists() for p in places):
        raise Skip("Claude Code is not installed in ~/.local/bin, /opt/homebrew/bin or /usr/local/bin")
    c = w.fresh_online()
    c.launch()
    s = c.up(90)
    code, st = http("GET", s["port"], "/api/ask/status", timeout=90)
    cc = (st.get("claude_code") or {}) if isinstance(st, dict) else {}
    expect(code == 200 and cc.get("found") is True, f"the engine did not find Claude Code ({code}): {cc.get('problem')}")
    expect(cc.get("version"), "Claude Code did not say its version: it could not be run from the application's environment")
    if cc.get("signed_in") is False:   # not signed in on this computer: then the way to sign in must be offered
        expect(st.get("sign_in_here") is True and cc.get("what_to_do"), "Claude Code is not signed in, and no way to sign in is offered")
    else:
        expect(cc.get("ready") is True, f"Claude Code is found but not ready: {cc.get('problem')}")
    expect(not [n for n in env_names(s["pid"]) if n.startswith(("CLAUDE", "ANTHROPIC"))], "the engine's environment holds a Claude or Anthropic name")
    c.quit()


# ============================================================================================== with the stand-in engine
def stub_env_ok(env: dict, engine: bool) -> list[str]:
    allowed = {"HOME", "USER", "LOGNAME", "SHELL", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE", "__CF_USER_TEXT_ENCODING", "PATH", "PYTHONUNBUFFERED",
               "PYTHONFAULTHANDLER", "STRATA_DESKTOP", "STRATA_PUBLIC_URL", "STUB_CTL", "STRATA_DATA_DIR"}
    wrong = sorted(k for k in env if k not in allowed)
    if engine and "STRATA_PUBLIC_URL" not in env:
        wrong.append("(no STRATA_PUBLIC_URL)")
    if not env.get("PATH", "").endswith("/usr/bin:/bin:/usr/sbin:/sbin"):
        wrong.append("(PATH does not end with the system folders)")
    return wrong


@scenario
def stub_environment_is_a_whitelist(w: World):
    """Whatever starts the application, the engine and the helper get only the listed names."""
    c = w.fresh_stub()
    c.launch({"ANTHROPIC_API_KEY": "sk-not-real", "CLAUDE_CODE_ENTRYPOINT": "x", "STRATA_DATA_DIR": "/nonexistent", "ALPACA_API_SECRET": "zzz",
              "STRATA_OFFLINE": "0", "PYTHONPATH": "/tmp/evil", "DYLD_INSERT_LIBRARIES": "/tmp/evil.dylib",
              "SSH_AUTH_SOCK": "/tmp/nope", "PATH": "/tmp/evil:/usr/bin:/bin", "HOME": str(HOME), "USER": HOME.name})
    s = c.up(30)
    # the names did reach the application itself: otherwise their absence further down would prove nothing
    reached = env_names(s["app_pid"])
    missing = sorted({"ANTHROPIC_API_KEY", "CLAUDE_CODE_ENTRYPOINT", "ALPACA_API_SECRET", "PYTHONPATH", "STRATA_OFFLINE"} - reached)
    expect(not missing, f"the application itself was not started with {missing}, so this test shows nothing about them")
    eng = w.notes("engine_start")[-1]
    expect(not stub_env_ok(eng["env"], True), f"the engine's environment: {stub_env_ok(eng['env'], True)}")
    expect(eng["env"]["STRATA_PUBLIC_URL"] == f"http://127.0.0.1:{s['port']}" and eng["env"]["STRATA_DESKTOP"] == "1", "the engine was not told its address")
    expect("/tmp/evil" not in eng["env"]["PATH"], "the PATH of whoever opened the application reached the engine")
    expect(eng["env"]["STRATA_DATA_DIR"] == str(w.stub_data), "the data folder named by whoever opened the application reached the engine")
    for h in w.notes("helper"):
        expect(not stub_env_ok(h["env"], False), f"the helper's environment for {h['cmd']}: {stub_env_ok(h['env'], False)}")
        expect(Path(h["cwd"]).resolve() == w.stub_checkout.resolve(), "the helper did not run in the copy of Strata")
    expect(eng["ppid"] == s["app_pid"] and eng["pgid"] == eng["pid"], "the engine is not the application's child in a group of its own")
    c.quit()


@scenario
def stub_quit_while_starting_waits_for_the_engine(w: World):
    """Quit during a slow start: the engine is not cut down in the middle; it stops as soon as it can hear the request."""
    c = w.fresh_stub(start_delay=6)
    c.launch()
    started = until(lambda: w.notes("engine_start"), 20)
    expect(started, "the engine was not started")
    pid = started[0]["pid"]
    expect(c.state().get("phase") == "working", "the engine is not still starting")
    took = c.quit(seconds=30)
    expect(gone([pid], 3), "the engine outlived the application")
    kinds = [n["kind"] for n in w.notes() if n["pid"] == pid]
    expect("engine_stop" in kinds, f"the engine was ended by force instead of stopping by itself: {kinds}")
    expect(3 < took < 15, f"Quit took {took:.1f}s (the engine needed about 6 to be able to stop)")


@scenario
def stub_engine_deaf_to_stop_is_ended_with_what_it_started(w: World):
    """An engine that ignores the request to stop is ended by force after 20 seconds, with everything it started."""
    c = w.fresh_stub(ignore_term=True, children=2, child_own_session=True)
    c.launch()
    s = c.up(30)
    kids = w.notes("children")[-1]["pids"]
    expect(all(alive(k) for k in kids) and len(kids) == 3, "the stand-in did not start its three children")
    took = c.quit(seconds=45)
    expect(18 < took < 32, f"Quit took {took:.1f}s (20 seconds of patience were expected)")
    expect(gone([s["pid"], *kids], 3), f"left behind: {[p for p in [s['pid'], *kids] if alive(p)]}")
    expect("ended by force" in c.log(), "the log does not say that the engine was ended by force")


@scenario
def stub_children_left_by_a_stopped_engine_are_ended(w: World):
    """The engine stops but leaves processes behind (one of them in a session of its own): they are ended too."""
    c = w.fresh_stub(children=2, child_own_session=True)
    c.launch()
    s = c.up(30)
    kids = w.notes("children")[-1]["pids"]
    other = w.sleeper()   # a process the engine did not start
    took = c.quit()
    expect(gone([s["pid"], *kids], 3), f"left behind: {[p for p in [s['pid'], *kids] if alive(p)]}")
    expect(took < 10, f"Quit took {took:.1f}s")
    expect("the engine left behind" in c.log(), "the log does not say that leftovers were ended")
    expect(alive(other), "a process the engine had not started was ended")


@scenario
def stub_quit_asks_before_stopping_work(w: World):
    """While the engine is working, Quit asks first; Cancel keeps everything running."""
    c = w.fresh_stub(activity={"busy": True, "sentence": "Strata is answering 1 question."})
    c.launch()
    s = c.up(30)
    c.answers(quit_busy=1)
    c.cmd("quit")
    time.sleep(2)
    expect(c.app_pids() and alive(s["pid"]) and c.state()["phase"] == "running", "Cancel did not keep Strata running")
    q = [a for a in c.asked() if a["key"] == "quit_busy"]
    expect(len(q) == 1 and "answering 1 question" in q[0]["text"] and q[0]["buttons"] == ["Quit Anyway", "Cancel"], f"the question: {q}")
    c.cmd("menu", "restart")
    expect(until(lambda: any(a["key"] == "restart_busy" for a in c.asked()), 5), "Restart did not ask while Strata was working")
    time.sleep(0.5)
    expect(c.state()["pid"] == s["pid"], "Restart went ahead although the answer was Cancel")
    c.answers(quit_busy=0)
    c.quit()
    expect(gone([s["pid"]], 3), "the engine outlived the application")


@scenario
def stub_signal_closes_without_questions(w: World):
    """SIGTERM to the application: the same orderly closing, and nothing is asked."""
    c = w.fresh_stub(activity={"busy": True, "sentence": "Strata is answering 1 question."},
                     when_closed={"value": "stop", "chosen": False, "ask": {"title": "t", "text": "x", "keep": "Keep Collecting", "stop": "Stop When I Quit"}})
    c.launch()
    s = c.up(30)
    pids = c.app_pids()
    for p in pids:
        os.kill(p, signal.SIGTERM)
    expect(gone(pids, 15), "the application did not close on SIGTERM")
    expect(gone([s["pid"]], 3), "the engine outlived the application")
    expect(not c.asked(), f"a question was asked: {c.asked()}")
    expect("engine_stop" in [n["kind"] for n in w.notes() if n["pid"] == s["pid"]], "the engine was not stopped in an orderly way")
    expect(c.log().rstrip().endswith("closed"), "the log does not end with the closing")


@scenario
def stub_when_closed_question_and_keep(w: World):
    """The question about closing comes from the engine, is saved through it, and "keep" leaves the engine running."""
    ask = {"title": "Keep collecting data after you quit?", "text": "The collector is on.", "keep": "Keep Collecting", "stop": "Stop When I Quit"}
    c = w.fresh_stub(when_closed={"value": "stop", "chosen": False, "ask": ask})
    c.launch()
    s = c.up(30)
    c.answers(when_closed=1)
    c.quit()
    q = [a for a in c.asked() if a["key"] == "when_closed"]
    expect(len(q) == 1 and q[0]["title"] == ask["title"] and q[0]["buttons"] == ["Stop When I Quit", "Keep Collecting", "Cancel"], f"the question: {q}")
    puts = w.notes("put")
    expect(len(puts) == 1 and json.loads(puts[0]["body"]) == {"settings": {"app.when_closed": "keep"}}, f"what was saved: {puts}")
    expect(alive(s["pid"]), "the engine was stopped although the answer was to keep collecting")
    expect((c.support / "launcher.json").exists(), "the record of the engine that keeps running was removed")
    w.ctl(when_closed={"value": "keep", "chosen": True, "ask": None})
    c.launch()
    s2 = c.up(30)
    expect(s2["pid"] == s["pid"] and s2["owned"], "the engine that was left running was not found again as the application's own")
    c.quit("quit_stop")
    expect(gone([s["pid"]], 5), "Quit and Stop Background Collection left the engine running")


@scenario
def stub_engine_that_keeps_crashing_is_not_restarted_forever(w: World):
    """Four unexpected ends in five minutes: the application stops trying and says so; Try Again starts it once more."""
    c = w.fresh_stub(crash_after=1.2)
    c.launch()
    s = c.wait(lambda x: x.get("phase") == "failed", 60, "giving up on an engine that keeps ending")
    expect(s["title"] == "Strata's engine keeps stopping" and "four times" in s["detail"], f"what the window says: {s['title']} / {s['detail'][:120]}")
    expect({"retry", "logs", "copy", "quit"} <= set(s["overlay_buttons"]) and "locate" not in s["overlay_buttons"], f"buttons: {s['overlay_buttons']}")
    starts = [n for n in w.notes("engine_up")]
    expect(len(starts) == 4, f"the engine was started {len(starts)} times")
    expect(s["overlay_visible"], "the error is not shown over the page")
    w.ctl(crash_after=None)
    c.cmd("press", "retry")
    c.up(30)
    c.quit()


@scenario
def stub_start_failure_is_explained(w: World):
    """The engine ends while starting: the window shows what it wrote, not a blank page."""
    c = w.fresh_stub(exit_at_start={"*": [3, "boom: the data folder could not be opened"]})
    c.launch()
    s = c.wait(lambda x: x.get("phase") == "failed", 30, "the start-up failure")
    expect(s["title"] == "Strata's engine stopped while it was starting" and "boom: the data folder could not be opened" in s["overlay_detail"]
           and "code 3" in s["detail"], f"what the window says: {s['title']} / {s['detail'][:200]}")
    expect(len(w.notes("engine_start")) == 1, "the application tried again by itself after a failure that would repeat")
    w.ctl(exit_at_start=None)
    c.cmd("press", "retry")
    c.up(30)
    c.quit()


@scenario
def stub_port_lost_between_look_and_start(w: World):
    """The engine reports that its port was taken after all: the application moves on to the next port."""
    c = w.fresh_stub(exit_at_start={str(STUB_PORTS[0]): [1, "ERROR: [Errno 48] error while attempting to bind on address: address already in use"]})
    c.launch()
    s = c.up(30)
    expect(s["port"] == STUB_PORTS[1], f"the application did not move to the next port ({s['port']})")
    c.quit()


@scenario
def stub_what_an_earlier_start_wrote_is_not_held_against_this_one(w: World):
    """V14, second round: the engine's log goes on from start to start. A port that was in use at the last start is not the reason
    why this one ended: its own reason is shown, and it is not tried on every port."""
    c = w.fresh_stub(exit_at_start={str(STUB_PORTS[0]): [1, "ERROR: [Errno 48] error while attempting to bind on address: address already in use"],
                                    "*": [3, "boom: the stand-in's own reason"]})
    c.launch()
    s = c.wait(lambda x: x.get("phase") == "failed", 30, "the start-up failure")
    expect(s["title"] == "Strata's engine stopped while it was starting" and "boom: the stand-in's own reason" in s["overlay_detail"] and "already in use" not in s["overlay_detail"],
           f"what the window says: {s['title']} / {s['overlay_detail'][:300]}")
    expect([n["port"] for n in w.notes("engine_start")] == STUB_PORTS[:2], f"ports tried: {[n['port'] for n in w.notes('engine_start')]}")
    c.quit()


@scenario
def stub_another_server_wins_the_race(w: World):
    """Another server takes the data folder first: the engine the application started gives way, and the other one is used."""
    c = w.fresh_stub(exit_at_start={"*": [4, "[strata] NOT STARTED. Another Strata server already uses this data folder."]}, race=STUB_PORTS[2])
    c.launch()
    s = c.up(30)
    winner = json.loads((w.stub_data / "holder.json").read_text())["pid"]
    w.extra.append(winner)
    expect(s["pid"] == winner and not s["owned"] and s["port"] == STUB_PORTS[2], f"the other server was not used: {s['pid']} (winner {winner}), {s['owned']}")
    expect(len(w.notes("engine_start")) == 2, "more than one attempt was made")
    c.quit()
    time.sleep(1)
    expect(alive(winner), "Quit stopped the server that the application had not started")


@scenario
def stub_holder_that_does_not_answer_is_waited_for(w: World):
    """A live server holds the data folder but does not answer yet: nothing is started; when it has gone, the engine starts."""
    c = w.fresh_stub()
    busy = w.sleeper()
    w.ctl(extra_holders=[{"source": "lock", "pid": busy, "port": STUB_PORTS[1]}])
    c.launch()
    s = c.wait(lambda x: x.get("phase") == "working" and "already starting" in x.get("detail", ""), 20, "waiting for the holder")
    expect(str(busy) in s["detail"], "the window does not name the process it is waiting for")
    time.sleep(4)
    expect(not w.notes("engine_start"), "an engine was started while another process held the data folder")
    took = c.quit(seconds=10)   # and Quit is immediate while waiting
    expect(took < 5, f"Quit took {took:.1f}s while waiting")
    expect(alive(busy), "the process that held the data folder was signalled")
    c.launch()
    c.wait(lambda x: "already starting" in x.get("detail", ""), 20, "waiting again")
    w.ctl(extra_holders=None)
    os.kill(busy, signal.SIGKILL)
    s2 = c.up(30)
    expect(s2["owned"], "the application did not start its own engine once the holder had gone")
    c.quit()


@scenario
def stub_standby_is_shown_until_it_is_over(w: World):
    """The engine answers but waits for the data folder: the window says so instead of showing a page that cannot work."""
    c = w.fresh_stub(standby={"starting": False, "message": "Another copy of Strata holds the data folder."})
    c.launch()
    s = c.wait(lambda x: x.get("phase") == "working" and "Another copy of Strata" in x.get("detail", ""), 20, "the standby sentence")
    expect(s["overlay_visible"] and s["title"] == "Waiting for Strata's data folder…", f"what the window says: {s['title']}")
    w.ctl(standby=None)
    c.up(20)
    c.quit()


@scenario
def stub_engine_that_stops_answering_is_reported_and_left_alone(w: World):
    """The engine is alive but silent: after half a minute a line above the page says so; the engine is not ended for it."""
    c = w.fresh_stub()
    c.launch()
    s = c.up(30)
    w.ctl(health_delay=30)
    said = c.wait(lambda x: "has not answered" in x.get("banner", ""), 75, "the line that says the engine is not answering")
    expect("Restart Strata" in said["banner"] and said["phase"] == "running", f"what the line says: {said['banner']!r}")
    expect(alive(s["pid"]) and len(w.notes("engine_start")) == 1, "the silent engine was ended or another one was started")
    w.ctl(health_delay=None)
    c.wait(lambda x: x.get("banner", "") == "" and x.get("phase") == "running", 60, "the line going away when the engine answers again")
    expect(c.state()["pid"] == s["pid"], "the engine was replaced")
    c.quit()


@scenario
def stub_own_engine_running_old_code_is_restarted_when_idle(w: World):
    """Found again at opening, the application's own engine is restarted if the code changed since it started, unless it is working."""
    c = w.fresh_stub()
    c.launch()
    s = c.up(30)
    for p in c.app_pids():
        os.kill(p, signal.SIGKILL)
    gone(c.app_pids(), 5)
    w.ctl(code_changed=time.time() + 30, activity={"busy": True, "sentence": "Strata is running 1 calculation."})
    c.launch()
    s2 = c.up(30)
    expect(s2["pid"] == s["pid"], "a working engine was restarted")
    for p in c.app_pids():
        os.kill(p, signal.SIGKILL)
    gone(c.app_pids(), 5)
    w.ctl(activity=None)
    c.launch()
    s3 = c.wait(lambda x: x.get("phase") == "running" and x.get("page_ready") and x.get("pid") not in (0, s["pid"]), 30, "a new engine for the new code")
    expect(gone([s["pid"]], 3) and s3["owned"], "the old engine is still running")
    expect("before Strata's code was last changed" in c.log(), "the log does not say why the engine was started again")
    c.quit()


@scenario
def stub_engine_started_elsewhere_is_never_stopped(w: World):
    """With an engine from a terminal: Restart and Update explain, Quit leaves it, and its end is noticed."""
    c = w.fresh_stub(updates=[{"key": "copy", "state": "behind", "action": "update", "sentence": "GitHub has 1 newer change."}])
    ext = w.external_stub(STUB_PORTS[1])
    c.launch()
    s = c.up(30)
    expect(s["pid"] == ext and not s["owned"], "the running engine was not used")
    expect(not w.notes("engine_start")[1:], "an engine was started next to the one that was running")
    c.cmd("menu", "restart")
    c.cmd("update_action", "update")
    keys = until(lambda: (lambda k: k if {"restart_external", "update_external"} <= k else None)({a["key"] for a in c.asked()}), 5)
    expect(keys, f"Restart and Update did not explain: {[a['key'] for a in c.asked()]}")
    c.quit()
    time.sleep(0.5)
    expect(alive(ext), "Quit stopped the engine that was started elsewhere")
    c.launch()
    c.up(30, owned=False)
    os.kill(ext, signal.SIGTERM)
    s2 = c.wait(lambda x: x.get("phase") == "running" and x.get("owned") and x.get("page_ready"), 40, "the application's own engine after the other one stopped")
    expect(s2["pid"] != ext, "the application did not start its own engine")
    c.quit()


@scenario
def stub_interface_that_cannot_be_built_is_reported(w: World):
    """The interface could not be rebuilt: the earlier one is shown, with a line that says so."""
    why = "The new interface could not be built (pnpm: a type error). The earlier interface is shown."
    c = w.fresh_stub(interface_check="stale", interface_built="kept", interface_detail=why)
    c.launch()
    s = c.up(30)
    expect(s["banner"] == why and s["notice"] == why, f"the line above the page: {s['banner']!r}")
    expect([h["cmd"] + (" --check" if "--check" in h["args"] else "") for h in w.notes("helper") if h["cmd"] == "interface"] == ["interface --check", "interface"],
           "the interface was not checked and then built once")
    c.quit()


@scenario
def stub_files_changed_under_the_engine_are_said_with_restart(w: World):
    """V13 (macos-app-1): the engine says that Strata's files changed after it started (its workers and tool servers would
    run other code): the line above the page says so and offers Restart Strata; it goes when the files are the engine's again."""
    said = "Strata's files changed after it started. New calculations and questions would run the changed code: restart Strata to use it."
    c = w.fresh_stub(code={"started": "aaaaaaaaaaaaaaaa", "now": "bbbbbbbbbbbbbbbb", "changed": True, "sentence": said})
    c.launch()
    c.up(30)
    s = c.wait(lambda x: x.get("banner", "") == said, 30, "the line that says Strata's files changed")
    expect(s["banner_restart"] is True and s["phase"] == "running", f"no Restart offered with it: {s}")
    expect("Strata's files changed after the engine" in c.log(), "the log does not say that the files changed")
    w.ctl(code={"started": "aaaaaaaaaaaaaaaa", "now": "aaaaaaaaaaaaaaaa", "changed": False, "sentence": ""})
    c.wait(lambda x: x.get("banner", "") == "", 80, "the line going away when the files are the engine's again")
    c.quit()


@scenario
def stub_rebuild_whose_swap_failed_is_said_by_the_earlier_build(w: World):
    """V13 (macos-app-3): build.sh --swap could not put the new build in place, opened the earlier one and left the reason
    in a note: the application says it once, at its next opening, and removes the note."""
    c = w.fresh_stub()
    c.build()
    note = c.support / "rebuild-failed.txt"
    note.parent.mkdir(parents=True, exist_ok=True)
    why = "The rebuilt Strata application could not replace the one at /x/Strata.app: ditto failed. You are using the earlier build."
    note.write_text(why + "\n")
    c.answers(rebuild_swap_failed=0)
    c.launch()
    c.up(30)
    told = until(lambda: [a for a in c.asked() if a["key"] == "rebuild_swap_failed"], 15)
    expect(told and told[0]["text"] == why, f"what was said: {told}")
    expect(not note.exists(), "the note was not removed")
    c.quit()


@scenario
def stub_data_folder_that_is_not_there_is_explained(w: World):
    """V13 (macos-app-4): the helper says the data folder named for this copy is not there (a disk not connected): the
    window says so in its words, and no engine is started."""
    why = ("Strata's data folder /Volumes/StrataTestNoSuchDisk/strata-data is not there. It is on the disk StrataTestNoSuchDisk, "
           "which is not connected now: connect it, then choose Try Again. Nothing was created in its place, so your research and "
           "data are not touched.")
    c = w.fresh_stub(where_answer={"ok": False, "state": "data_missing", "error": why})
    c.launch()
    s = c.wait(lambda x: x.get("phase") == "failed", 30, "the window saying the data folder is not there")
    expect(s["overlay_title"] == "Strata's data folder is not there" and s["overlay_detail"] == why, f"what the window says: {s['overlay_title']!r} {s['overlay_detail']!r}")
    expect("data" in s["overlay_buttons"] and "usual" not in s["overlay_buttons"], f"choosing a folder is not offered, or going back to the usual one is: {s['overlay_buttons']}")
    expect(not w.notes("engine_start"), "an engine was started")
    c.quit()


@scenario
def stub_library_that_cannot_be_opened_is_said_with_ways_on(w: World):
    """V14, second round: the disk can only be read (or is full): the window says it in the helper's words, offers another
    folder, and Try Again opens the library once it can. A library whose database is missing is a question: only its owner's
    answer makes a new one, once."""
    why = "Strata's data folder /Volumes/StrataTest/strata-data was not opened, because the disk it is on can only be read now."
    c = w.fresh_stub(where_answer={"ok": False, "state": "data_refused", "title": "Strata's data folder can only be read", "error": why})
    c.launch()
    s = c.wait(lambda x: x.get("phase") == "failed", 30, "the window saying the disk can only be read")
    expect(s["overlay_title"] == "Strata's data folder can only be read" and s["overlay_detail"] == why, f"what the window says: {s['overlay_title']!r} {s['overlay_detail']!r}")
    expect({"data", "retry"} <= set(s["overlay_buttons"]) and "without" not in s["overlay_buttons"] and not w.notes("engine_start"), f"what is offered: {s['overlay_buttons']}")
    w.ctl(where_answer=None)
    c.cmd("press", "retry")
    c.up(30)
    c.quit()
    made = lambda: [h for h in w.notes("helper") if h["cmd"] == "new-database"]  # noqa: E731
    c = w.fresh_stub(where_answer={"ok": False, "state": "no_database", "title": "Your library's database is missing", "error": "The stand-in misses app.db."})
    c.launch()
    s = c.wait(lambda x: x.get("phase") == "failed", 30, "the question about the database")
    expect(s["overlay_title"] == "Your library's database is missing" and s["overlay_detail"] == "The stand-in misses app.db." and {"data", "without", "retry"} <= set(s["overlay_buttons"]),
           f"what the window says: {s['overlay_title']} / {s['overlay_detail']}, {s['overlay_buttons']}")
    c.cmd("press", "retry")
    time.sleep(2)
    c.wait(lambda x: x.get("phase") == "failed", 20, "the same question again")
    expect(not w.notes("engine_start") and not made(), "an engine was started, or a database made, before its owner answered")
    w.ctl(helper_fail=["new-database"], helper_fail_lines=["this part of the work could not be done"])
    c.cmd("press", "without")
    s = c.wait(lambda x: x.get("phase") == "failed" and x.get("title") == "The database could not be made", 30, "that it could not be made")
    expect(s["overlay_detail"].strip() and {"data", "without", "retry"} <= set(s["overlay_buttons"]) and not w.notes("engine_start"), f"why, and the same choices: {s['overlay_detail']!r} {s['overlay_buttons']}")
    w.ctl(helper_fail=None)
    c.cmd("press", "without")
    c.up(30)
    expect(len(made()) == 2, "the database was not asked for once more, and once only")
    c.quit()


@scenario
def stub_restart_works_while_the_engine_waits_for_its_folder(w: World):
    """V14, second round: the folder went away and came back so that it can only be read. The engine waits and says so, the window
    offers another folder, and Restart Strata does what it says: it only beeped. An engine from a terminal is not stopped."""
    says = "Strata's data folder /Volumes/StrataTest/strata-data is there again, but it cannot be opened, because the disk it is on can only be read now."
    c = w.fresh_stub()
    c.launch()
    s = c.up(30)
    w.ctl(standby={"standby": True, "gone": True, "message": says})
    g = c.wait(lambda x: x.get("phase") == "working" and x.get("detail") == says, 20, "what the engine says of its folder")
    expect("data" in g["overlay_buttons"], f"another folder is not offered: {g['overlay_buttons']}")
    c.cmd("menu", "restart")
    expect(until(lambda: len(w.notes("engine_start")) == 2, 20), "Restart Strata did nothing")
    g = c.wait(lambda x: x.get("phase") == "working" and x.get("detail") == says and x.get("pid") not in (0, s["pid"]), 20, "the new engine waiting too")
    expect(gone([s["pid"]], 5), "the engine before is still there")
    w.ctl(standby=None)
    c.up(20, pid=g["pid"])
    c.quit()
    ext = w.external_stub(STUB_PORTS[1])
    w.ctl(standby={"standby": True, "gone": True, "message": says})
    c.launch()
    c.wait(lambda x: x.get("phase") == "working" and x.get("detail") == says, 20, "what the engine from a terminal says")
    c.cmd("menu", "restart")
    expect(until(lambda: any(a["key"] == "restart_external" for a in c.asked()), 5) and alive(ext), "Restart Strata did not say whose engine it is")
    c.quit()


@scenario
def stub_data_folder_is_chosen_in_the_menu(w: World):
    """V14, Choose Data Folder…: a folder with other files is refused, an empty one and work that is running are asked about, and
    then Strata starts on it, the next time too. When the chosen folder has gone the window offers another one or the usual one."""
    c = w.fresh_stub()
    place = w.work / "stub" / "places"
    shutil.rmtree(place, ignore_errors=True)
    foreign, empty = place / "foreign", place / "empty"
    foreign.mkdir(parents=True)
    (foreign / "letter.txt").write_text("not Strata's")
    empty.mkdir()
    c.launch()
    s = c.up(30)
    expect(c.cmd("menu", "usual_data")["enabled"] is False, "going back to the usual folder is offered while it is the one in use")

    def choose(path: Path, asks: str, **answers) -> dict:
        n = len(c.asked())
        c.answers(data_folder=str(path), **answers)
        expect(c.cmd("menu", "choose_data")["enabled"], "Choose Data Folder is not offered")
        got = until(lambda: next((a for a in c.asked()[n:] if a["key"] == asks), None), 10)
        expect(got, f"{path.name}: nothing was said ({asks}); asked: {[a['key'] for a in c.asked()[n:]]}")
        return got

    choose(foreign, "data_other")
    choose(empty, "data_empty")   # the last button is Cancel
    w.ctl(activity={"busy": True, "sentence": "Strata is running 1 calculation."})
    said = choose(empty, "data_busy", data_empty=0)
    expect("Strata is running 1 calculation." in said["text"], f"the work that would be stopped is not named: {said['text']}")
    time.sleep(1)
    now = c.state()
    expect(now["pid"] == s["pid"] and now["data_dir"] == str(w.stub_data) and alive(s["pid"]), "a choice that was refused or called off changed something")
    w.ctl(activity=None)
    choose(empty, "data_empty", data_empty=0)
    s2 = c.up(40, data_dir=str(empty))
    env = w.notes("engine_start")[-1]["env"]
    expect(env["STRATA_DATA_DIR"] == str(empty) and env["STRATA_DATA_CHOSEN"] == "1" and s2["pid"] != s["pid"] and gone([s["pid"]], 5),
           "the engine was not started again on the chosen folder")
    c.quit()
    c.launch()
    c.up(30, data_dir=str(empty))
    c.quit()
    empty.rename(place / "moved")
    c.launch()
    f = c.wait(lambda x: x.get("phase") == "failed", 30, "the chosen folder that has gone")
    expect(f["title"] == "Strata's data folder is not there" and {"data", "usual", "retry"} <= set(f["overlay_buttons"]) and not empty.exists(),
           f"what the window offers: {f['title']}, {f['overlay_buttons']}")
    c.cmd("press", "usual")
    c.up(30, data_dir=str(w.stub_data))
    env = w.notes("engine_start")[-1]["env"]
    expect(env["STRATA_DATA_DIR"] == str(w.stub_data) and "STRATA_DATA_CHOSEN" not in env, "the engine was not told the usual folder again")
    w.ctl(standby={"starting": False, "gone": True, "message": "Strata's data folder is not there."})   # it goes away under the engine
    g = c.wait(lambda x: x.get("phase") == "working" and x.get("title") == "Waiting for Strata's data folder…", 20, "the folder that went away")
    expect("data" in g["overlay_buttons"], f"another folder is not offered at once: {g['overlay_buttons']}")
    w.ctl(standby=None)
    c.up(20)
    c.quit()


@scenario
def stub_empty_library_is_made_only_where_there_never_was_one(w: World):
    """V14: a copy that never had a data folder starts with an empty library, without a question. Where this application has
    shown a library, or Strata says one may have been there, the window asks, and only its owner's answer makes the folder."""
    c = w.fresh_stub(new_library=True)
    c.launch()
    c.up(30)
    made = lambda: [h for h in w.notes("helper") if h["cmd"] == "new-folder"]  # noqa: E731
    expect(not c.asked() and not made(), f"a first start was not left to go its way: {[a['key'] for a in c.asked()]}")
    c.quit()
    c.launch()   # the folder that held the library this application has shown is not there now
    f = c.wait(lambda x: x.get("phase") == "failed", 30, "the question")
    expect(f["title"] == "Where is your Strata library?" and f["detail"] == "The stand-in asks where the library is." and {"data", "empty", "retry"} <= set(f["overlay_buttons"]),
           f"what the window says: {f['title']} / {f['detail'][:160]}, {f['overlay_buttons']}")
    expect(len(w.notes("engine_start")) == 1 and not made(), "an engine was started, or the folder made, before its owner answered")
    w.ctl(helper_fail=["new-folder"], helper_fail_lines=["this part of the work could not be done"])
    c.cmd("press", "empty")
    f = c.wait(lambda x: x.get("phase") == "failed" and x.get("title") == "The folder could not be made", 30, "that it could not be made")
    expect(f["overlay_detail"].strip() and {"data", "empty", "retry"} <= set(f["overlay_buttons"]) and len(w.notes("engine_start")) == 1, f"why, and the same choices: {f['overlay_detail']!r} {f['overlay_buttons']}")
    w.ctl(helper_fail=None)
    c.cmd("press", "empty")
    c.up(30)
    expect(len(made()) == 2, "the folder was not asked for once more, and once only")
    c.quit()
    c = w.fresh_stub(where_answer={"ok": False, "state": "data_unknown", "error": "Strata was used from this copy before."})
    c.launch()
    f = c.wait(lambda x: x.get("phase") == "failed", 30, "the question of the helper")
    expect(f["title"] == "Where is your Strata library?" and f["detail"] == "Strata was used from this copy before." and not w.notes("engine_start") and not made(),
           f"what the window says: {f['title']} / {f['detail'][:160]}")
    c.quit()


@scenario
def stub_update_that_was_cut_off_is_finished_from_the_window(w: World):
    """V14: the code of this copy is not whole (an update was cut off): no engine is started on it. The window says so and
    finishes the update without another question; when that fails, it says why and offers it again."""
    left = "The last update of Strata was cut off while the new version was being put in place."
    c = w.fresh_stub(unfinished=left, update_result={"ok": False, "sentence": "The stand-in has no internet."})
    c.launch()
    f = c.wait(lambda x: x.get("phase") == "failed", 30, "the explanation")
    expect(f["title"] == "Strata is not completely installed" and f["detail"].startswith(left) and "finish" in f["overlay_buttons"], f"what the window says: {f['title']} / {f['detail'][:200]}")
    c.cmd("press", "finish")
    expect(until(lambda: any("The stand-in has no internet." in a["title"] + a["text"] for a in c.asked()), 20), f"why it failed was not said: {c.asked()}")
    c.wait(lambda x: x.get("phase") == "failed" and "finish" in x.get("overlay_buttons", []), 20, "the same view again")
    expect(not w.notes("engine_start"), "an engine was started on code that is not whole")
    w.ctl(update_result=None)
    c.cmd("press", "finish")
    s = c.up(40)
    expect(s["owned"] and len(w.notes("update_end")) == 2 and not any(a["key"] == "update" for a in c.asked()), f"finishing it was not one step: {[a['key'] for a in c.asked()]}")
    c.quit()


@scenario
def stub_python_environment_that_does_not_work_is_explained(w: World):
    """V14: the Python that Strata runs on is gone, cannot be run, or lacks something: each is said with the one way on, which
    copies the command that sets it up and opens Terminal (a test copy only writes the command down)."""
    c = w.fresh_stub()
    py = w.stub_checkout / "backend" / ".venv" / "bin" / "python"
    kept = py.with_name("kept")

    def told(n: int) -> list[str]:
        """The commands that were copied, once there are `n` of them."""
        have = lambda: [x[1] for x in c.cmd("state")["notes"] if x[0] == "setup"]  # noqa: E731
        until(lambda: len(have()) >= n, 10)
        return have()

    py.rename(kept)
    try:
        py.symlink_to(w.work / "no-such-python")   # made with a Python that was removed since
        c.launch()
        f = c.wait(lambda x: x.get("phase") == "failed", 30, "the environment whose Python has gone")
        expect(f["title"] == "Strata's Python environment does not work any more" and "setupAnew" in f["overlay_buttons"], f"what the window says: {f['title']}, {f['overlay_buttons']}")
        c.cmd("press", "setupAnew")   # one that is there and cannot be used is put aside first: setting up over it would leave it broken
        first = f"cd '{w.stub_checkout}' && "
        expect(told(1) == [first + 'mv backend/.venv "${TMPDIR:-/tmp}/strata-venv-$(date +%s)" && STRATA_SKIP_FETCH=1 scripts/setup.sh'], f"the command that was copied: {told(1)}")
        py.unlink()
        py.write_text("#!/no/such/interpreter\n")
        py.chmod(0o755)
        c.cmd("press", "retry")
        f = c.wait(lambda x: x.get("phase") == "failed" and "does not work on this Mac" in x.get("title", ""), 20, "the Python that cannot be run")
        expect("setupAnew" in f["overlay_buttons"], f"what the window offers: {f['overlay_buttons']}")
    finally:
        py.unlink(missing_ok=True)
        kept.rename(py)
    w.ctl(helper_fail=["where"], helper_fail_lines=["ModuleNotFoundError: No module named 'pydantic'"])
    c.cmd("press", "retry")
    f = c.wait(lambda x: x.get("phase") == "failed" and "is not complete" in x.get("title", ""), 20, "the environment that lacks something")
    expect("setup" in f["overlay_buttons"] and "pydantic" in f["overlay_detail"], f"what the window says: {f['overlay_buttons']} {f['overlay_detail'][-200:]}")
    c.cmd("press", "setup")
    expect(told(2)[1:] == [first + "STRATA_SKIP_FETCH=1 scripts/setup.sh"], f"the command that was copied: {told(2)}")
    w.ctl(helper_fail=None, exit_at_start={"*": [1, "ModuleNotFoundError: No module named 'numpy'"]})   # what only the engine itself finds
    c.cmd("press", "retry")
    f = c.wait(lambda x: x.get("phase") == "failed" and x.get("title") == "Strata's Python environment does not work", 30, "the engine that lacks something")
    expect("setup" in f["overlay_buttons"] and "numpy" in f["overlay_detail"], f"what the window says: {f['overlay_buttons']} {f['overlay_detail'][-200:]}")
    w.ctl(exit_at_start=None)
    c.cmd("press", "retry")
    c.up(30)
    c.quit()


@scenario
def stub_helper_that_fails_is_explained_and_diagnostics_fall_back(w: World):
    """The Python side cannot be run: the window says what happened; the diagnostics still give the application's own log.
    What the window and that short form show is cleaned by shape: what looks like a credential or an e-mail address goes,
    and what only resembles one (a versioned folder, the address of a repository, a word that holds the user's name) stays."""
    inside = "zz" + HOME.name + "zz"   # the user's name inside a longer word is part of that word
    # (three lines: the window shows the last few lines of the log, and these have to be among them)
    lines = ["tools /opt/homebrew/opt/python@3.12/bin/python3.12 and node@20.11.1 from git@github.com:Example/strata.git",
             r'settings {\"api_key\": \"QQ11ww22EE33rr44\", \"name\": \"kept\"} plain {"session_token": "TT55yy66UU77ii88"} password=PP99oo00AA11ss22',
             f"write to someone.else@example.org. folder {inside} of {HOME.name}"]
    c = w.fresh_stub(helper_fail=["where", "diagnostics"], helper_fail_lines=lines)
    c.launch()
    s = c.wait(lambda x: x.get("phase") == "failed", 30, "the failure")
    expect(s["title"] == "Strata could not be started" and "could not be asked where its data is" in s["detail"] and "code 1" in s["detail"],
           f"what the window says: {s['title']} / {s['detail'][:200]}")
    expect("told to fail" in s["overlay_detail"], "the lines the helper wrote are not shown")
    c.cmd("press", "logs")
    text = until(lambda: (lambda t: t if "short form" in t else None)(c.cmd("logs_text")["text"]), 20)
    expect(text and "bringing Strata up" in text and "FAILED" in text, "the fallback diagnostics lack the application's own log")
    for where, shown in (("the window", s["overlay_detail"]), ("the short form", text)):
        for kept in ("python@3.12/bin/python3.12", "node@20.11.1", "git@github.com:Example/strata.git", inside, r'\"name\": \"kept\"'):
            expect(kept in shown, f"{where} lost what only resembles a secret: {kept.replace(HOME.name, '(name)')}")
        for secret in ("QQ11ww22EE33rr44", "TT55yy66UU77ii88", "PP99oo00AA11ss22", "someone.else@example.org"):
            expect(secret not in shown, f"{where} shows {secret}")
        rest = shown.replace(inside, "")
        expect(str(HOME) not in rest and HOME.name not in rest and f"of (user)" in rest, f"{where} spells out the home folder or the user's name")
    w.ctl(helper_fail=None)
    c.cmd("press", "retry")
    c.up(30)
    c.quit()


@scenario
def stub_update_stops_the_engine_first_and_starts_it_again(w: World):
    """Check for Updates, Update: the engine is stopped before anything is changed, and Strata comes back by itself."""
    c = w.fresh_stub(updates=[{"key": "copy", "state": "behind", "action": "update", "sentence": "GitHub has 1 newer change."},
                              {"key": "engine", "state": "current", "action": None, "sentence": "The engine is running the code that is on this computer."}],
                     update_seconds=2)
    c.launch()
    s = c.up(30)
    rows = c.cmd("updates", timeout=40)["rows"]
    expect(rows[0][:1] == ["copy"] and rows[0][2] == "update" and rows[1][2] == "", f"what the window offers: {rows}")
    args = [h["args"] for h in w.notes("helper") if h["cmd"] == "updates"][-1]
    expect(any(a.startswith("--engine-started=20") for a in args) and "--external" not in args, f"what the comparison was told: {args}")
    c.answers(update=0, update_done=0)
    c.cmd("update_action", "update")
    c.cmd("update_action", "update")   # pressed twice: the second is not a second update
    s2 = c.wait(lambda x: x.get("phase") == "running" and x.get("page_ready") and x.get("pid") not in (0, s["pid"]), 40, "Strata coming back after the update")
    up = [h for h in w.notes("helper") if h["cmd"] == "update"]
    expect(len(up) == 1 and up[0]["engine_alive"] is False, "the update ran while the engine was still running")
    expect(w.notes("update_end")[0]["t"] < [n for n in w.notes("engine_up") if n["pid"] == s2["pid"]][0]["t"], "the engine was started before the update had finished")
    expect(until(lambda: any(a["key"] == "update_done" and a["title"] == "Strata is up to date." for a in c.asked()), 5), "the result of the update was not shown")
    c.quit()


@scenario
def stub_update_in_progress_is_not_cut_off(w: World):
    """During an update, Quit explains and waits; a signal closes the application and leaves the update to finish."""
    c = w.fresh_stub(updates=[{"key": "copy", "state": "behind", "action": "update", "sentence": "GitHub has 1 newer change."}], update_seconds=8)
    c.launch()
    c.up(30)
    c.cmd("updates", timeout=40)
    c.answers(update=0, update_done=0, quit_updating=0)
    c.cmd("update_action", "update")
    expect(until(lambda: c.state().get("updating"), 15), "the update did not begin")
    c.cmd("quit")
    time.sleep(1.5)
    expect(c.app_pids() and any(a["key"] == "quit_updating" for a in c.asked()), "Quit did not explain that an update is being installed")
    pids = c.app_pids()
    for p in pids:
        os.kill(p, signal.SIGTERM)
    expect(gone(pids, 5), "the application did not close on SIGTERM during the update")
    expect(until(lambda: w.notes("update_end"), 15), "the update was cut off when the application closed")
    time.sleep(1)
    expect(len(w.notes("engine_up")) == 1, "an engine was started after the application had closed")


@scenario
def stub_rebuild_swaps_the_application_after_it_has_closed(w: World):
    """Rebuild the Application: built first, then the application closes, keeps the engine, and is replaced once it has gone."""
    c = w.fresh_stub(build_fails=True)
    c.launch()
    s = c.up(30)
    c.answers(rebuild=0, rebuild_failed=0)
    c.cmd("update_action", "rebuild")
    expect(until(lambda: any(a["key"] == "rebuild_failed" for a in c.asked()), 20), "a failed build was not reported")
    expect(c.app_pids() and c.state()["phase"] == "running", "the application closed although the build had failed")
    expect(until(lambda: c.cmd("updates_last")["json"], 20), "the window did not compare again after the failed build")
    w.ctl(build_fails=None)
    pids = c.app_pids()
    c.cmd("update_action", "rebuild")
    expect(gone(pids, 20), "the application did not close after the build")
    swap = until(lambda: [n for n in w.notes("build") if n["args"][:1] == ["--swap"]], 20)
    expect(swap and swap[0]["gone"] and swap[0]["waited_for"] == pids[0] and swap[0]["args"][1] == str(c.app) and "--open" in swap[0]["args"],
           f"the swap: {swap}")
    expect(alive(s["pid"]), "the engine was stopped for the rebuild")
    expect(not [a for a in c.asked() if a["key"].startswith("quit") or a["key"] == "when_closed"], "closing for the rebuild asked a question")
    c.launch()
    s2 = c.up(30)
    expect(s2["pid"] == s["pid"] and s2["owned"], "the engine was not found again by the new application")
    c.quit()


@scenario
def stub_page_gets_what_a_browser_gives_it(w: World):
    """Links for a new tab or another site go to the browser; confirm() is asked; a download is saved; localhost is one address."""
    c = w.fresh_stub()
    c.launch()
    s = c.up(30)
    base = f"http://127.0.0.1:{s['port']}"
    c.eval("document.getElementById('newtab').click(); return 1")
    c.eval("document.getElementById('away').click(); return 1")
    c.eval("window.open('https://example.com/opened'); return 1")
    out = until(lambda: (lambda n: n if len(n) >= 3 else None)([n[1] for n in c.state().get("notes", []) if n[0] == "outside"]), 10)
    expect(out and set(out) == {"https://example.com/new-tab", "https://example.com/away", "https://example.com/opened"}, f"handed to the browser: {out}")
    expect(c.state()["url"].startswith(base + "/"), f"the window left Strata: {c.state()['url']}")
    c.answers(page_confirm=0)
    c.eval("document.getElementById('ask').click(); return 1")
    expect(until(lambda: c.eval("return window.answered") is True, 5), "confirm() did not return the answer OK")
    c.answers(page_confirm=1)
    c.eval("document.getElementById('ask').click(); return 1")
    expect(until(lambda: c.eval("return window.answered") is False, 5), "confirm() did not return the answer Cancel")
    saved = w.work / "saved"
    saved.mkdir(exist_ok=True)
    c.answers(save_folder=str(saved))
    c.eval("document.getElementById('dl').click(); return 1")
    expect(until(lambda: (saved / "file.csv").exists() and (saved / "file.csv").read_text() == "a,b\n1,2\n", 10), "the download was not saved")
    c.eval("document.getElementById('refused').click(); return 1")   # V14: the engine's refusal was saved under the file's name
    said = until(lambda: next((a for a in c.asked() if a["key"] == "save_refused"), None), 15)
    expect(said and said["title"] == "The file was not saved" and said["text"] == "This result was calculated by an older engine.", f"a refused download was not explained: {said}")
    time.sleep(1)
    expect([p.name for p in saved.iterdir()] == ["file.csv"] and not any(a["key"] == "save_failed" for a in c.asked()), f"something was saved, or the refusal was said twice: {list(saved.iterdir())}")
    expect(c.state()["phase"] == "running" and c.eval("return document.getElementById('what') !== null") is True, "the page did not stay")
    c.eval(f"location.href = 'http://localhost:{s['port']}/inside?x=1'; return 1")
    expect(until(lambda: c.state().get("url") == f"{base}/inside?x=1", 10), f"localhost was not shown under the one address: {c.state().get('url')}")
    c.cmd("menu", "zoom_in")
    expect(abs(c.state()["zoom"] - 1.1) < 0.01 or until(lambda: abs(c.cmd("state")["zoom"] - 1.1) < 0.01, 3), "Zoom In did not zoom")
    c.cmd("menu", "zoom_reset")
    c.quit()


@scenario
def stub_wake_and_second_copy(w: World):
    """After the Mac wakes, the engine is looked at again; a second copy of the application leaves at once."""
    c = w.fresh_stub()
    c.launch()
    s = c.up(30)
    c.cmd("wake")
    expect(until(lambda: "the Mac woke up" in c.log(), 10), "waking was not noticed")
    time.sleep(1)
    expect(c.state()["phase"] == "running" and c.state()["pid"] == s["pid"], "waking disturbed a healthy engine")
    first = c.app_pids()
    c.launch()
    time.sleep(2.5)
    expect(c.app_pids() == first and len(w.notes("engine_start")) == 1, "a second copy stayed or started an engine")
    c.quit()


@scenario
def stub_record_of_another_process_is_not_trusted(w: World):
    """A record that names a process which is not the engine (the number was reused): that process is never signalled."""
    c = w.fresh_stub()
    other = w.sleeper()
    c.support.mkdir(parents=True, exist_ok=True)
    (c.support / "launcher.json").write_text(json.dumps({"pid": other, "procStart": 1000.0, "port": STUB_PORTS[0], "dataDir": str(w.stub_data)}))
    c.launch()
    s = c.up(30)
    expect(s["owned"] and s["pid"] != other, "the application took another process for its engine")
    expect("from before this Mac was last started" in c.log(), "a record older than the last start of the Mac was not dropped as such")
    c.quit()
    expect(alive(other), "a process that only shared the recorded number was signalled")


@scenario
def stub_reopened_while_closing_starts_again(w: World):
    """Quit, then opened again before the engine has stopped: the opening is not lost. Strata starts again in the same
    application, by either way a Mac opens one: a second copy that hands over to the first, or a word from the system
    to the copy that is running (the Dock, Spotlight)."""
    c = w.fresh_stub(stop_seconds=4)
    c.launch()
    c.up(30)
    first = c.app_pids()
    for again, said in ((False, "another copy of the application was opened while this one was closing"),
                        (True, "the application was opened again while it was closing")):
        before = c.state()
        lines = len(c.log().splitlines())
        c.cmd("quit")
        expect(until(lambda: any("quitting" in x for x in c.log().splitlines()[lines:]), 5), "Quit did not begin")
        c.launch(again=again)
        s2 = c.wait(lambda x: x.get("phase") == "running" and x.get("page_ready") and x.get("pid") not in (0, before["pid"]), 40,
                    "Strata running again after it was opened while closing" + (" (the system's word to the running copy)" if again else " (a second copy)"))
        expect(c.app_pids() == first, f"the application did not stay: {c.app_pids()} (it was {first})")
        expect(gone([before["pid"]], 3) and s2["owned"], "the engine that was being stopped is still there, or the new one is not the application's own")
        tail = "\n".join(c.log().splitlines()[lines:])
        expect(said in tail and "Strata starts again instead of closing" in tail, f"the log does not say what happened: {tail[-600:]}")
    c.quit()
    expect(not [p for p in c.mine() if alive(p)], f"processes were left behind: {c.mine()}")


@scenario
def stub_restart_keeps_the_page_and_closing_starts_nothing(w: World):
    """Restart Strata: when the engine is up again the window shows the page it showed before, not the first page. And
    while the application closes, its menu starts nothing: Restart, the status pages, Settings and the updates are not
    offered; the logs still are."""
    c = w.fresh_stub(stop_seconds=12)
    c.launch()
    s = c.up(30)
    there = "/library?view=saved#top"
    c.cmd("eval", "setTimeout(() => { location.href = '%s' }, 50); return 1" % there)
    c.wait(lambda x: x.get("page_ready") and str(x.get("url", "")).endswith(there), 15, "another page of Strata")
    expect(c.cmd("menu", "restart")["enabled"], "Restart Strata is not offered while Strata runs")
    s2 = c.wait(lambda x: x.get("phase") == "running" and x.get("page_ready") and x.get("pid") not in (0, s["pid"]), 40, "Strata coming back after Restart")
    expect(str(s2["url"]).endswith(there), f"after Restart the window shows {s2['url']}")
    starts = len(w.notes("engine_start"))
    lines = len(c.log().splitlines())
    c.cmd("quit")
    expect(until(lambda: any("quitting" in x for x in c.log().splitlines()[lines:]), 5), "Quit did not begin")
    for name in ("restart", "connections", "data", "settings", "updates", "reload"):
        expect(c.cmd("menu", name)["enabled"] is False, f"while it closes, the menu still offers: {name}")
    expect(c.cmd("menu", "logs")["enabled"] is True, "while it closes, the logs cannot be opened")
    expect(alive(s2["pid"]) and c.app_pids(), "the closing was over before the menu had been looked at: the looks above prove nothing")
    expect(gone(c.app_pids(), 40), "the application did not close")
    expect(gone([s2["pid"]], 5), "the engine was not stopped")
    tail = "\n".join(c.log().splitlines()[lines:])
    expect(len(w.notes("engine_start")) == starts and "closed" in tail, f"something was started while closing: {tail[-400:]}")


@scenario
def stub_page_asked_for_while_the_engine_comes_back_is_shown(w: World):
    """The engine ends by itself while the window shows a page, and before the new one is up its owner chooses another
    place on that same page (the two status items differ only after the #). For the web view that is no load of its own:
    it would move within the page left from the engine that has gone and report nothing, and the window would wait for
    ever. The window shows the page that was asked for, loaded from the new engine. After Restart Strata, likewise, the
    item chosen last while Strata was coming back is the one shown; Back and Forward step over the empty page a restart
    leaves in the window's history; and an engine that ends by itself brings the window back to where it was."""
    c = w.fresh_stub()
    c.launch()
    s = c.up(30)
    expect(c.cmd("menu", "connections")["enabled"], "Check Connection Status is not offered while Strata runs")
    c.wait(lambda x: x.get("page_ready") and str(x.get("url", "")).endswith("/status#connections"), 15, "the status page")

    def page_of(pid: int) -> bool:
        """The page in the window was served by that engine (the stand-in's page names its process)."""
        return c.eval("return (document.getElementById('what') || {}).textContent || ''") == f"stand-in engine {pid}"

    expect(until(lambda: page_of(s["pid"]), 5), "the stand-in's page does not name its engine")
    w.ctl(start_delay=5)   # the next engine takes a while to answer: time to choose the other item
    os.kill(s["pid"], signal.SIGKILL)
    c.wait(lambda x: x.get("phase") == "working" and x.get("pid") != s["pid"], 20, "the new start after the engine ended")
    expect(c.cmd("menu", "data")["enabled"], "Check Historical Data Status is not offered while Strata starts")
    expect(c.cmd("state")["phase"] == "working", "the engine answered before the item was chosen: the timing this part needs did not hold")
    s2 = until(lambda: (lambda x: x if x.get("phase") == "running" and x.get("page_ready") and x.get("pid") not in (0, s["pid"]) else None)(c.state()), 45)
    st = c.state()
    expect(s2, f"the page asked for while Strata was coming back never arrived: {st.get('phase')}, {st.get('title')}, {st.get('url')}, ready {st.get('page_ready')}")
    expect(str(s2["url"]).endswith("/status#data"), f"the window shows {s2['url']}, not the place that was asked for")
    expect(until(lambda: page_of(s2["pid"]), 5), "the page in the window is not one of the engine that was started")
    # Restart Strata, and another item chosen while it comes back: the last choice is the page shown
    w.ctl(start_delay=4)
    expect(c.cmd("menu", "restart")["enabled"], "Restart Strata is not offered while Strata runs")
    c.wait(lambda x: x.get("phase") == "working", 20, "the restart")
    expect(c.cmd("menu", "settings")["enabled"], "Settings is not offered while Strata restarts")
    expect(c.cmd("state")["phase"] == "working", "the engine answered before the item was chosen: the timing this part needs did not hold")
    s3 = c.wait(lambda x: x.get("phase") == "running" and x.get("page_ready") and x.get("pid") not in (0, s["pid"], s2["pid"]), 45, "Strata coming back after Restart")
    expect(str(s3["url"]).endswith("/settings"), f"after Restart the window shows {s3['url']}, not the item chosen last")
    expect(until(lambda: page_of(s3["pid"]), 5), "after Restart the page in the window is not one of the new engine")
    # Back and Forward step over the empty page the restart left in the window's history
    h = c.cmd("history")
    expect(h["back"][-1:] == ["about:blank"] and len(h["back"]) >= 2 and h["back"][-2].endswith("/status#data"),
           f"the window's history is not what this part needs: {h}")
    expect(c.cmd("menu", "back")["enabled"], "Back is not offered after a restart")
    c.wait(lambda x: x.get("page_ready") and str(x.get("url", "")).endswith("/status#data"), 15, "the page before the restart, after Back")
    # measured: the web view shows the page as it kept it (the one the engine before the restart gave); asking the
    # engine again would be as good
    expect(until(lambda: page_of(s2["pid"]) or page_of(s3["pid"]), 5), f"Back ended on something that is not a page of the engine: {c.cmd('history')}")
    expect(not c.state()["overlay_visible"], "after Back the start-up view covers the page")
    expect(c.cmd("menu", "forward")["enabled"], "Forward is not offered after Back")
    c.wait(lambda x: x.get("page_ready") and str(x.get("url", "")).endswith("/settings"), 15, "the page after the restart, after Forward")
    expect(until(lambda: page_of(s3["pid"]), 5), f"Forward ended on something that is not a page of the engine: {c.cmd('history')}")
    # the engine ends by itself and nothing is chosen: the window comes back to the place it was at, the part after the # too
    w.ctl(start_delay=None)
    expect(c.cmd("menu", "data")["enabled"], "Check Historical Data Status is not offered while Strata runs")
    c.wait(lambda x: x.get("page_ready") and str(x.get("url", "")).endswith("/status#data"), 15, "the status page again")
    os.kill(s3["pid"], signal.SIGKILL)
    s4 = c.wait(lambda x: x.get("phase") == "running" and x.get("page_ready") and x.get("pid") not in (0, s3["pid"]), 45, "Strata coming back after its engine ended")
    expect(str(s4["url"]).endswith("/status#data"), f"after its engine ended and came back the window shows {s4['url']}")
    expect(until(lambda: page_of(s4["pid"]), 5), "after the engine came back the page in the window is not one of the new engine")


@scenario
def stub_load_tried_again_is_not_made_while_closing(w: World):
    """A page that could not be loaded is asked for again a moment later. When Quit comes in that moment the engine is
    being stopped: the page is not asked of it again, and the window says that Strata is stopping until it has closed."""
    c = w.fresh_stub(stop_seconds=8)
    c.launch()
    s = c.up(30)
    w.ctl(drop_pages=True)   # the next engine answers, but its page does not arrive
    os.kill(s["pid"], signal.SIGKILL)
    s2 = c.wait(lambda x: x.get("phase") == "running" and x.get("pid") not in (0, s["pid"]), 40, "the engine being started again")
    expect(until(lambda: [n for n in w.notes("page_dropped") if n["pid"] == s2["pid"]], 15), "the page was not asked of the new engine")
    st0 = c.cmd("state")
    expect(not st0["page_ready"], "the page arrived although the engine gave none")
    lines = len(c.log().splitlines())
    c.cmd("quit")
    expect(until(lambda: any("quitting" in x for x in c.log().splitlines()[lines:]), 5), "Quit did not begin")
    t0 = time.time()
    drops = [n for n in w.notes("page_dropped") if n["pid"] == s2["pid"]]
    # the load is tried again six times, 1.2 seconds apart: one of them must still have been due when Quit came
    expect(len(drops) <= 5 and st0["overlay_title"] != "Strata's page could not be loaded",
           f"the timing this scenario needs did not hold: the page had been tried {len(drops)} times before Quit began")
    w.ctl(drop_pages=None)   # from here on a load would succeed, and would show
    time.sleep(4)            # three of the moments at which the load would be tried again
    st = c.cmd("state")
    expect(alive(s2["pid"]) and c.app_pids(), "the closing was over before it had been looked at: the looks below prove nothing")
    late = [n for n in w.notes() if n["kind"] in ("page", "page_dropped") and n["t"] > t0]
    expect(not late, f"while it closed, the application asked the engine for its page: {late}")
    expect(not st["page_ready"] and st["overlay_visible"] and st["overlay_title"] == "Stopping Strata…",
           f"while it closed, the window showed: page there {st['page_ready']}, covered {st['overlay_visible']}, {st['overlay_title']!r}")
    expect(gone(c.app_pids(), 40), "the application did not close")
    expect(gone([s2["pid"]], 5), "the engine was not stopped")
    tail = c.log().splitlines()[lines:]
    expect(not any("the page is shown" in x for x in tail), f"a page was shown while closing: {tail[-6:]}")


@scenario
def stub_page_that_answers_a_menu_item_late_asks_nothing_of_a_stopping_engine(w: World):
    """A menu item asks the page that is shown to move by itself; a page that does not know how (an older build of the
    interface) is loaded anew once it has said so. Its answer can come after a Restart or a Quit has begun. After a
    restart the item chosen last is the page shown: whether the page's answer to an earlier one comes before it or
    after, and whether or not the page that has gone had taken the place. While the application closes nothing more is
    asked of the engine that is being stopped."""
    c = w.fresh_stub()
    c.launch()
    s = c.up(30)

    def slow(ms: int, takes: bool = False) -> None:
        """From now on this page takes that long to answer the menu's question; it takes the place asked for (as the
        real interface does) only when told to."""
        took = c.eval("window.addEventListener('strata:navigate', function (e) { var t = Date.now(); while (Date.now() - t < %d) {} %s});"
                      " return 1" % (ms, "e.preventDefault(); " if takes else ""))
        expect(took == 1, "the page did not take the test's listener")

    def page_of(pid: int) -> bool:
        return c.eval("return (document.getElementById('what') || {}).textContent || ''") == f"stand-in engine {pid}"

    def asked_since(t: float) -> list[dict]:
        return [n for n in w.notes() if n["kind"] in ("page", "page_dropped") and n["t"] > t]

    def restarted_at_once(t_item: float) -> None:
        """Restart was chosen right after the item: before the page could answer, and before a page was asked for."""
        expect(time.time() - t_item < 1.4 and c.cmd("state")["phase"] == "working" and not asked_since(t_item),
               "the restart had not begun before the page answered: the timing this part needs did not hold")

    def away(at: float, why: str) -> None:
        """Wait for that moment and see that the engine is still away then: the page's answer came before it was up."""
        time.sleep(max(0.0, at - time.time()))
        expect(c.cmd("state")["phase"] == "working", f"{why}: the timing this part needs did not hold")

    expect(until(lambda: page_of(s["pid"]), 5), "the stand-in's page does not name its engine")
    # Restart Strata right after an item: the page's answer comes while the engine is away
    w.ctl(start_delay=5)
    slow(1500)
    t_item = time.time()
    expect(c.cmd("menu", "data")["enabled"], "Check Historical Data Status is not offered while Strata runs")
    expect(c.cmd("menu", "restart")["enabled"], "Restart Strata is not offered while Strata runs")
    restarted_at_once(t_item)
    away(t_item + 2.5, "the engine was up again before the page had answered")
    s2 = c.wait(lambda x: x.get("phase") == "running" and x.get("page_ready") and x.get("pid") not in (0, s["pid"]), 45, "Strata coming back after Restart")
    expect(str(s2["url"]).endswith("/status#data"), f"after Restart the window shows {s2['url']}, not the item chosen just before it")
    expect(until(lambda: page_of(s2["pid"]), 5), "after Restart the page in the window is not one of the new engine")
    # an item, Restart, and another item before the page has answered the first: the one chosen last is the page shown
    slow(2500)
    t_item = time.time()
    expect(c.cmd("menu", "connections")["enabled"], "Check Connection Status is not offered while Strata runs")
    expect(c.cmd("menu", "restart")["enabled"], "Restart Strata is not offered while Strata runs")
    expect(c.cmd("menu", "settings")["enabled"], "Settings is not offered while Strata restarts")
    expect(time.time() - t_item < 2.0 and c.cmd("state")["phase"] == "working",
           "the second item was not chosen before the page answered the first: the timing this part needs did not hold")
    away(t_item + 3.5, "the engine was up again before the page had answered the first item")
    s3 = c.wait(lambda x: x.get("phase") == "running" and x.get("page_ready") and x.get("pid") not in (0, s["pid"], s2["pid"]), 45,
                "Strata coming back after the second Restart")
    expect(str(s3["url"]).endswith("/settings"), f"after Restart the window shows {s3['url']}, not the item chosen last")
    expect(until(lambda: page_of(s3["pid"]), 5), "after the second Restart the page in the window is not one of the new engine")
    # a page that does take the place asked for, but only once Restart has emptied the window: that place is shown
    slow(1500, takes=True)
    t_item = time.time()
    expect(c.cmd("menu", "connections")["enabled"], "Check Connection Status is not offered while Strata runs")
    expect(c.cmd("menu", "restart")["enabled"], "Restart Strata is not offered while Strata runs")
    restarted_at_once(t_item)
    away(t_item + 2.5, "the engine was up again before the page had answered")
    s4 = c.wait(lambda x: x.get("phase") == "running" and x.get("page_ready") and x.get("pid") not in (0, s["pid"], s2["pid"], s3["pid"]), 45,
                "Strata coming back after the third Restart")
    expect(str(s4["url"]).endswith("/status#connections"), f"after Restart the window shows {s4['url']}, not the place the page had taken just before it")
    expect(until(lambda: page_of(s4["pid"]), 5), "after the third Restart the page in the window is not one of the new engine")
    # Quit right after an item: the page's answer comes while the engine is being stopped
    w.ctl(start_delay=None, stop_seconds=8)
    slow(2500)
    lines = len(c.log().splitlines())
    t_item = time.time()
    # an item on another path than the page that is shown: one that differs only after the # would load nothing anyway
    expect(c.cmd("menu", "settings")["enabled"], "Settings is not offered while Strata runs")
    c.cmd("quit")
    expect(until(lambda: any("quitting" in x for x in c.log().splitlines()[lines:]), 5), "Quit did not begin")
    t0 = time.time()
    time.sleep(4)            # the page's answer comes two and a half seconds after the item was chosen: inside this
    st = c.cmd("state")
    expect(alive(s4["pid"]) and c.app_pids(), "the closing was over before it had been looked at: the looks below prove nothing")
    asked = asked_since(t_item)
    expect(not [n for n in asked if n["t"] <= t0], "the page answered before Quit had begun: the timing this part needs did not hold")
    expect(not asked, f"while it closed, the application asked the engine for a page: {asked}")
    expect(not st["page_ready"] and st["overlay_visible"] and st["overlay_title"] == "Stopping Strata…",
           f"while it closed, the window showed: page there {st['page_ready']}, covered {st['overlay_visible']}, {st['overlay_title']!r}")
    expect(gone(c.app_pids(), 40), "the application did not close")
    expect(gone([s4["pid"]], 5), "the engine was not stopped")
    tail = c.log().splitlines()[lines:]
    expect(not any("the page is shown" in x for x in tail), f"a page was shown while closing: {tail[-6:]}")


@scenario
def stub_back_or_reload_chosen_before_a_page_answers_is_kept(w: World):
    """Back (Forward goes the same way) and Reload are choices of their own: one made before a busy page has answered an
    earlier menu item is not undone by that answer (a page that does not know how to move by itself is loaded anew once
    it answers). A page whose address begins with two slashes comes back after a restart: put after the engine's
    address as it is, such a place would be read as another computer's name and handed to the browser. Reload chosen
    while a page is still on its way after a restart asks for that page again; chosen when there is no page and none
    is on its way, it asks nothing of the engine."""
    c = w.fresh_stub()
    c.launch()
    s = c.up(30)
    expect(c.cmd("menu", "settings")["enabled"], "Settings is not offered while Strata runs")
    c.wait(lambda x: x.get("page_ready") and str(x.get("url", "")).endswith("/settings"), 15, "the settings page")

    def slow(ms: int) -> None:
        took = c.eval("window.addEventListener('strata:navigate', function () { var t = Date.now(); while (Date.now() - t < %d) {} });"
                      " return 1" % ms)
        expect(took == 1, "the page did not take the test's listener")

    def place(st: dict) -> str:
        return "/" + str(st.get("url", "")).split("://", 1)[-1].partition("/")[2]

    def arrived(since: int) -> int:
        return sum("the page is shown" in x for x in c.log().splitlines()[since:])

    def chosen_in_time(t_item: float, what: str) -> None:
        expect(time.time() - t_item < 1.5, f"{what} was not chosen before the page answered the item: the timing this part needs did not hold")
        time.sleep(max(0.0, t_item + 3.5 - time.time()))   # the page answers two seconds after the item

    # Back before the page has answered an item
    slow(2000)
    lines = len(c.log().splitlines())
    t_item = time.time()
    expect(c.cmd("menu", "data")["enabled"], "Check Historical Data Status is not offered while Strata runs")
    expect(c.cmd("menu", "back")["enabled"], "Back is not offered although an earlier page is in the window's history")
    chosen_in_time(t_item, "Back")
    expect(until(lambda: arrived(lines), 10), "after an item and then Back no page arrived")
    st = c.cmd("state")
    expect(st["page_ready"] and place(st) == "/", f"after an item and then Back the window shows {st['url']}, not the page before")
    # Reload before the page has answered an item
    slow(2000)
    lines = len(c.log().splitlines())
    t_item = time.time()
    expect(c.cmd("menu", "settings")["enabled"], "Settings is not offered while Strata runs")
    expect(c.cmd("menu", "reload")["enabled"], "Reload is not offered while Strata runs")
    chosen_in_time(t_item, "Reload")
    expect(until(lambda: arrived(lines), 10), "after an item and then Reload no page arrived")
    st = c.cmd("state")
    expect(st["page_ready"] and place(st) == "/", f"after an item and then Reload the window shows {st['url']}")
    # an address that begins with two slashes
    expect(c.eval("history.pushState({}, '', location.origin + '//settings'); return location.pathname") == "//settings",
           "the page did not take the odd address")
    expect(until(lambda: place(c.cmd("state")) == "//settings", 5), "the window does not know the page's new address")
    expect(c.cmd("menu", "restart")["enabled"], "Restart Strata is not offered while Strata runs")
    s2 = until(lambda: (lambda x: x if x.get("phase") == "running" and x.get("page_ready") and x.get("pid") not in (0, s["pid"]) else None)(c.state()), 30)
    st = c.state()
    expect(s2, f"after Restart the page never arrived: {st.get('phase')}, {st.get('title')}, {st.get('url')}, ready {st.get('page_ready')}, {st.get('notes')}")
    expect(place(s2) == "/settings", f"after Restart the window shows {s2['url']}")
    expect(not [n for n in c.state().get("notes", []) if n[0] == "outside"], f"a page was handed to the browser: {c.state().get('notes')}")
    # Reload while the page is still on its way after a restart
    w.ctl(page_delay=6)   # the next engine holds its page back for that long
    expect(c.cmd("menu", "restart")["enabled"], "Restart Strata is not offered while Strata runs")
    s3 = c.wait(lambda x: x.get("phase") == "running" and x.get("pid") not in (0, s["pid"], s2["pid"]), 30, "Strata coming back after the second Restart")
    held = until(lambda: [n for n in w.notes("page") if n["pid"] == s3["pid"]], 10)
    expect(held, "the page was not asked of the new engine")
    w.ctl(page_delay=None)   # a page asked for from here on arrives at once
    lines = len(c.log().splitlines())
    expect(time.time() - held[0]["t"] < 3.5 and not c.cmd("state")["page_ready"],
           "the page had come before Reload could be chosen: the timing this part needs did not hold")
    expect(c.cmd("menu", "reload")["enabled"], "Reload is not offered while Strata runs")
    expect(time.time() - held[0]["t"] < 4.5, "Reload was not chosen while the page was on its way: the timing this part needs did not hold")
    s4 = until(lambda: (lambda x: x if x.get("page_ready") else None)(c.cmd("state")), 15)
    st = c.cmd("state")
    asked = [n["path"] for n in w.notes("page") if n["pid"] == s3["pid"]]
    expect(s4, f"after Reload, chosen while the page was on its way, no page arrived: the window holds {st.get('url')}, covered {st.get('overlay_visible')} "
               f"by {st.get('overlay_title')!r}; asked of the engine: {asked}")
    expect(place(s4) == "/settings" and s4["phase"] == "running" and not s4["overlay_visible"],
           f"after Reload during a load the window shows {s4['url']}, covered {s4['overlay_visible']}")
    expect(asked.count("/settings") >= 2, f"Reload did not ask the engine for the page again: the page that came is the one that was held back ({asked})")
    # Reload with no page and none on its way (the tries of a load have run out): nothing more is asked of the engine
    w.ctl(drop_pages=True)   # the next engine answers, but its page does not arrive
    expect(c.cmd("menu", "restart")["enabled"], "Restart Strata is not offered while Strata runs")
    s5 = c.wait(lambda x: x.get("phase") == "running" and x.get("pid") not in (0, s["pid"], s2["pid"], s3["pid"]), 30, "Strata coming back after the third Restart")

    def asked_of(pid: int) -> int:
        return len([n for n in w.notes() if n["kind"] in ("page", "page_dropped") and n["pid"] == pid])

    said = "Strata's page could not be loaded"
    expect(until(lambda: c.cmd("state")["overlay_title"] == said, 30), "the window did not say that the page could not be loaded")
    before = asked_of(s5["pid"])
    expect(before >= 2, f"the load was not tried again before the window gave up ({before} asked)")
    expect(c.cmd("menu", "reload")["enabled"], "Reload is not offered while Strata runs")
    time.sleep(2.5)
    st = c.cmd("state")
    expect(asked_of(s5["pid"]) == before, f"Reload, with no page and none on its way, asked the engine for a page ({asked_of(s5['pid']) - before} more)")
    expect(st["phase"] == "running" and not st["page_ready"] and st["overlay_visible"] and st["overlay_title"] == said,
           f"after that Reload the window shows: page there {st['page_ready']}, covered {st['overlay_visible']}, {st['overlay_title']!r}")
    w.ctl(drop_pages=None)


@scenario
def stub_page_whose_process_ends_is_loaded_again(w: World):
    """The process that draws the page ends by itself (the system does that to a page that takes too much memory). While
    Strata runs the page is loaded again, at the place it was. While the engine is being started again nothing is asked
    of it: the window knows that it holds no page, and shows the page, at its place, when the engine is up. And while a
    page is still on its way Back is not offered: a step would take the place of the page that is coming."""
    c = w.fresh_stub()
    c.launch()
    s = c.up(30)
    expect(c.cmd("menu", "settings")["enabled"], "Settings is not offered while Strata runs")
    c.wait(lambda x: x.get("page_ready") and str(x.get("url", "")).endswith("/settings"), 15, "the settings page")

    def page_of(pid: int) -> bool:
        return c.eval("return (document.getElementById('what') || {}).textContent || ''") == f"stand-in engine {pid}"

    def page_pid() -> int:
        return int(c.cmd("page_pid").get("pid") or 0)

    def said(since: int, text: str) -> int:
        return sum(text in x for x in c.log().splitlines()[since:])

    expect(until(lambda: page_of(s["pid"]), 5), "the stand-in's page does not name its engine")
    p1 = page_pid()
    if not p1 or not alive(p1):
        raise Skip("this system does not say which process draws the page")
    # while Strata runs: the page is loaded again, where it was
    lines = len(c.log().splitlines())
    os.kill(p1, signal.SIGKILL)
    expect(until(lambda: said(lines, "the page's process ended: the page is loaded again"), 10), "the application did not notice that the page's process had ended")
    expect(until(lambda: said(lines, "the page is shown"), 15), f"the page was not loaded again after its process ended: {c.cmd('state')}")
    st = c.cmd("state")
    expect(st["phase"] == "running" and st["page_ready"] and not st["overlay_visible"] and str(st["url"]).endswith("/settings"),
           f"after the page's process ended the window shows {st['url']}: page there {st['page_ready']}, covered {st['overlay_visible']}")
    expect(until(lambda: page_of(s["pid"]), 5), "the page loaded again is not one of the engine")
    p2 = page_pid()
    expect(p2 and p2 != p1 and alive(p2), f"the page loaded again is not drawn by a new process ({p1}, {p2})")
    # while the engine is being started again: nothing is asked of it, and the window knows that it holds no page
    w.ctl(start_delay=6)
    os.kill(s["pid"], signal.SIGKILL)
    c.wait(lambda x: x.get("phase") == "working" and x.get("pid") != s["pid"], 20, "the new start after the engine ended")
    lines = len(c.log().splitlines())
    os.kill(p2, signal.SIGKILL)
    expect(until(lambda: said(lines, "the page's process ended"), 10), "the application did not notice that the page's process had ended")
    time.sleep(1.0)          # a load made now would fail at once (nothing answers on the port yet) and the log would say so
    st = c.cmd("state")
    expect(st["phase"] == "working", "the engine answered before the page's process had ended: the timing this part needs did not hold")
    expect(not st["page_ready"], "the window still counts a page as shown although the process that drew it has ended")
    expect(not said(lines, "loaded again") and not said(lines, "the page could not be loaded") and not said(lines, "the page is shown"),
           f"a page was asked of an engine that was not up: {c.log().splitlines()[lines:][-4:]}")
    s2 = until(lambda: (lambda x: x if x.get("phase") == "running" and x.get("page_ready") and x.get("pid") not in (0, s["pid"]) else None)(c.state()), 45)
    st = c.state()
    expect(s2, f"the page never arrived once the engine was up: {st.get('phase')}, {st.get('title')}, {st.get('url')}, ready {st.get('page_ready')}")
    expect(str(s2["url"]).endswith("/settings"), f"once the engine was up the window shows {s2['url']}, not the place it was at")
    expect(until(lambda: page_of(s2["pid"]), 5), "the page in the window is not one of the engine that was started")
    # while a page is still on its way, Back is not offered
    h = c.cmd("history")
    expect([u for u in h["back"] if u.startswith(f"http://127.0.0.1:{s2['port']}/")], f"the window's history is not what this part needs: {h}")
    w.ctl(start_delay=None, drop_pages=True)
    os.kill(s2["pid"], signal.SIGKILL)
    s3 = c.wait(lambda x: x.get("phase") == "running" and x.get("pid") not in (0, s["pid"], s2["pid"]), 40, "the engine being started again")
    expect(s3["port"] == s2["port"], f"the new engine answers on port {s3['port']}, not {s2['port']}: this part needs the same one")
    expect(until(lambda: [n for n in w.notes("page_dropped") if n["pid"] == s3["pid"]], 15), "the page was not asked of the new engine")
    st = c.cmd("state")
    expect(st["phase"] == "running" and not st["page_ready"], f"the page arrived although the engine gave none: {st['phase']}, ready {st['page_ready']}")
    expect(not c.cmd("menu", "back")["enabled"], "Back is offered while the page is still on its way")
    lines = len(c.log().splitlines())
    drops = [n for n in w.notes("page_dropped") if n["pid"] == s3["pid"]]
    # the load is tried again six times, 1.2 seconds apart: one of them must still be due when the engine gives its page
    expect(len(drops) <= 5 and c.cmd("state")["overlay_title"] != "Strata's page could not be loaded",
           f"the timing this part needs did not hold: the page had been tried {len(drops)} times before the engine gave it")
    w.ctl(drop_pages=None)
    expect(until(lambda: said(lines, "the page is shown"), 15), "the page did not arrive once the engine gave it")
    expect(c.cmd("menu", "back")["enabled"], "Back is not offered although a page is shown and an earlier one is in the window's history")


@scenario
def stub_own_engine_that_does_not_answer_can_be_stopped(w: World):
    """The application's own engine from an earlier opening is alive but silent. It is waited for; soon the window offers
    buttons. Quit does what its owner chose (leave it collecting, or stop it); Start Again stops it and starts a new one;
    once it was given up on, Try Again looks first and uses it if it answers again."""
    c = w.fresh_stub()
    c.launch()
    s = c.up(30)

    def lose_the_application(engine: int, keep: bool) -> None:
        for p in c.app_pids():
            os.kill(p, signal.SIGKILL)
        gone(c.app_pids(), 5)
        w.ctl(deaf_pids=[engine])
        rec = json.loads((c.support / "launcher.json").read_text())
        expect(rec["pid"] == engine, f"the record names process {rec['pid']}, not the engine {engine}")
        rec["keep"] = keep
        (c.support / "launcher.json").write_text(json.dumps(rec))

    def waiting(engine: int) -> dict:
        st = c.wait(lambda x: x.get("phase") == "working" and "does not answer yet" in x.get("detail", ""), 20, "waiting for its own silent engine")
        expect(st["owned"] and st["pid"] == engine, f"the silent engine is not known as the application's own: {st['owned']}, {st['pid']}")
        return st

    def buttons(engine: int) -> dict:
        st = c.wait(lambda x: x.get("phase") == "slow", 20, "the buttons for an engine that does not answer")
        expect(st["title"] == "Strata's engine does not answer" and "Start Again stops it" in st["detail"] and st["owned"] and st["pid"] == engine
               and {"retry", "logs", "copy", "quit"} <= set(st["overlay_buttons"]), f"what the window says: {st['title']} / {st['detail'][:200]} / {st['overlay_buttons']}")
        return st

    # its owner chose to keep collecting: Quit while it is waited for leaves it running
    lose_the_application(s["pid"], keep=True)
    c.launch()
    expect(waiting(s["pid"])["keep"], "what its owner chose for closing is not known before the engine answers")
    took = c.quit(seconds=15)
    expect(took < 8 and alive(s["pid"]), f"Quit took {took:.1f}s, or stopped an engine its owner chose to leave running")
    expect("the engine stays" in c.log(), "the log does not say that the engine was left running")
    # given up on after the wait; it answers again by the time of Try Again: it is used, not stopped
    lose_the_application(s["pid"], keep=False)
    c.launch()
    waiting(s["pid"])
    buttons(s["pid"])
    f = c.wait(lambda x: x.get("phase") == "failed", 30, "the explanation after the wait")
    expect(f["title"] == "Strata's engine does not answer" and "Try Again looks once more" in f["detail"] and f["owned"] and f["pid"] == s["pid"]
           and "retry" in f["overlay_buttons"], f"what the window says: {f['title']} / {f['detail'][:200]}")
    expect(alive(s["pid"]) and len(w.notes("engine_start")) == 1, "the silent engine was ended, or another one started, without its owner's word")
    w.ctl(deaf_pids=None)
    time.sleep(0.3)
    c.cmd("press", "retry")
    s1 = c.up(40)
    expect(s1["pid"] == s["pid"] and s1["owned"] and len(w.notes("engine_start")) == 1 and "answers again: it is used as it is" in c.log(),
           "an engine that answered again was stopped by Try Again")
    # silent again: Start Again, while it is waited for, stops it and starts a new one
    lose_the_application(s["pid"], keep=False)
    c.launch()
    buttons(s["pid"])
    c.cmd("press", "retry")
    s2 = c.up(40)
    expect(s2["pid"] != s["pid"] and s2["owned"] and gone([s["pid"]], 3), "Start Again did not replace the silent engine")
    expect("engine_stop" in [n["kind"] for n in w.notes() if n["pid"] == s["pid"]], "the silent engine was ended by force instead of being asked to stop")
    # nothing chosen: Quit while it is waited for stops it
    lose_the_application(s2["pid"], keep=False)
    c.launch()
    waiting(s2["pid"])
    c.quit(seconds=30)
    expect(gone([s2["pid"]], 3), "Quit left the application's own silent engine running")
    expect(not (c.support / "launcher.json").exists(), "the record of the stopped engine was left behind")


@scenario
def stub_engine_slow_to_start_gets_buttons_and_is_left_alone(w: World):
    """An engine that has been starting for minutes (seconds, in this copy): the window offers buttons instead of a spinner
    without end; the engine is not ended for being slow; Start Again asks it to stop and starts it afresh."""
    c = w.fresh_stub(start_delay=11)
    c.launch()
    s = c.wait(lambda x: x.get("phase") == "slow", 20, "the buttons for an engine that is slow to start")
    pid = w.notes("engine_start")[0]["pid"]
    expect(s["title"] == "Strata's engine is still starting" and {"retry", "logs", "copy", "quit"} <= set(s["overlay_buttons"])
           and "locate" not in s["overlay_buttons"] and "Start Again" in s["detail"], f"what the window says: {s['title']}, {s['overlay_buttons']}")
    expect(alive(pid) and s["owned"] and s["pid"] == pid, "the slow engine is not known as the application's own, or was ended")
    s2 = c.up(25)
    expect(s2["pid"] == pid and len(w.notes("engine_start")) == 1, "the slow engine was replaced instead of waited for")
    c.quit()
    c = w.fresh_stub(start_delay=9)
    c.launch()
    c.wait(lambda x: x.get("phase") == "slow", 20, "the buttons, the second time")
    pid = w.notes("engine_start")[0]["pid"]
    w.ctl(start_delay=None)   # the next one starts at once
    c.cmd("press", "retry")
    s3 = c.up(45)
    expect(s3["pid"] != pid and s3["owned"] and gone([pid], 3), "Start Again did not replace the slow engine")
    expect("engine_stop" in [n["kind"] for n in w.notes() if n["pid"] == pid], "the slow engine was ended by force instead of being asked to stop")
    expect("asked for a new start" in c.log(), "the log does not say why the engine was stopped")
    c.quit()


@scenario
def stub_port_answered_for_another_data_folder_is_not_shown(w: World):
    """The engine from a terminal has gone, and a Strata for ANOTHER data folder answers on its port: the window does not go
    on showing that one. The application starts its own engine and leaves the other server alone."""
    c = w.fresh_stub()
    ext = w.external_stub(STUB_PORTS[1])
    c.launch()
    s = c.up(30)
    expect(s["pid"] == ext and not s["owned"], "the running engine was not used")
    other_data = w.work / "stub" / "other-data"
    shutil.rmtree(other_data, ignore_errors=True)
    other_data.mkdir(parents=True)
    other_ctl = w.work / "stub" / "other-ctl.json"
    other_ctl.write_text(json.dumps({"data_dir": str(other_data)}))
    # the application is held still while one server takes the other's place, so that it sees the port answered by the
    # new one and never the gap between the two
    app = c.app_pids()
    for p in app:
        os.kill(p, signal.SIGSTOP)
    try:
        os.kill(ext, signal.SIGKILL)
        expect(until(lambda: port_free(STUB_PORTS[1]), 5), "the port was not given up")
        other = w.external_stub(STUB_PORTS[1], ctl=other_ctl)
    finally:
        for p in app:
            os.kill(p, signal.SIGCONT)
    s2 = c.wait(lambda x: x.get("phase") == "running" and x.get("owned") and x.get("page_ready"), 45, "the application's own engine")
    expect(s2["port"] == STUB_PORTS[0] and s2["url"].startswith(f"http://127.0.0.1:{STUB_PORTS[0]}/"),
           f"the window still shows the server for the other data folder: {s2['port']}, {s2['url']}")
    expect("another data folder" in c.log(), "the log does not say why Strata was started anew")
    c.quit()
    time.sleep(0.5)
    expect(alive(other), "the server for the other data folder was signalled")


@scenario
def stub_update_running_elsewhere_is_waited_for(w: World):
    """This copy of Strata is being updated by another program (a terminal): nothing is started on it until that has
    finished; an update that never finishes is reported."""
    c = w.fresh_stub(updating=True)
    c.launch()
    c.wait(lambda x: x.get("phase") == "working" and x.get("title") == "Strata is being updated…", 20, "waiting for the update")
    time.sleep(4)
    expect(not w.notes("engine_start"), "an engine was started on a copy that was being updated")
    w.ctl(updating=None)
    s = c.up(30)
    expect(s["owned"] and "the update has finished" in c.log(), "Strata did not start by itself when the update had finished")
    c.quit()
    c = w.fresh_stub(updating=True)
    c.launch()
    c.wait(lambda x: x.get("phase") == "working" and x.get("title") == "Strata is being updated…", 20, "waiting for the update, the second time")
    seen = until(lambda: (lambda st: st if st["overlay_buttons"] else None)(c.cmd("state")), 12)
    expect(seen and seen["phase"] == "working" and set(seen["overlay_buttons"]) == {"logs", "copy", "quit"},
           f"a wait that goes on does not offer the logs, the diagnostics and Quit: {seen and seen['overlay_buttons']}")
    f = c.wait(lambda x: x.get("phase") == "failed", 40, "the report of an update that does not finish")
    expect(f["title"] == "Strata is still being updated" and "retry" in f["overlay_buttons"] and not w.notes("engine_start"),
           f"what the window says: {f['title']} / {f['detail'][:160]}")
    w.ctl(updating=None)
    c.cmd("press", "retry")
    c.up(30)
    c.quit()


@scenario
def stub_engine_without_pages_is_explained(w: World):
    """A server from a terminal that was started before the interface was built has no pages to show: the window says so
    and how to go on, instead of showing "Not Found"."""
    c = w.fresh_stub(no_pages=True)
    ext = w.external_stub(STUB_PORTS[1])
    c.launch()
    f = c.wait(lambda x: x.get("phase") == "failed", 30, "the explanation")
    expect(f["title"] == "Strata is running, but without its interface" and "Control-C" in f["detail"] and "retry" in f["overlay_buttons"],
           f"what the window says: {f['title']} / {f['detail'][:200]}")
    expect(alive(ext) and not w.notes("engine_start")[1:], "the server was signalled, or an engine was started next to it")
    os.kill(ext, signal.SIGTERM)   # its owner stops it, as the window says
    expect(gone([ext], 5), "the stand-in server did not stop")
    w.ctl(no_pages=None)
    c.cmd("press", "retry")
    s = c.up(30)
    expect(s["owned"], "the application did not start its own engine")
    c.quit()


@scenario
def stub_python_environment_of_another_folder_is_explained(w: World):
    """The Python environment runs another copy of Strata than the one the application belongs to (a folder that was
    copied or moved): nothing of that other copy is started; the window says so and offers Locate."""
    elsewhere = w.work / "stub" / "elsewhere"
    elsewhere.mkdir(parents=True, exist_ok=True)
    c = w.fresh_stub(where_home=str(elsewhere))
    c.launch()
    f = c.wait(lambda x: x.get("phase") == "failed", 20, "the explanation")
    expect(f["title"] == "Strata's Python environment belongs to another folder" and {"setupAnew", "locate"} <= set(f["overlay_buttons"])
           and "elsewhere" in f["detail"], f"what the window says: {f['title']} / {f['detail'][:240]}, {f['overlay_buttons']}")
    expect(not w.notes("engine_start"), "an engine of the other copy was started")
    w.ctl(where_home=None)
    c.cmd("press", "retry")
    c.up(30)
    c.quit()


@scenario
def stub_server_that_only_says_it_is_strata_is_not_used(w: World):
    """Something answers on a port as Strata for this data folder, but the process it names is not the one listening there:
    it is not believed and its page is not shown. Once it names itself, it is used."""
    c = w.fresh_stub()
    decoy = w.sleeper()
    w.ctl(health_pid=decoy)
    ext = w.external_stub(STUB_PORTS[1])
    c.launch()
    expect(until(lambda: "is not listening on that port: it is not used" in c.log(), 20), "the log does not say that the answer was not believed")
    time.sleep(2)
    st = c.state()
    expect(st.get("phase") != "running" and not str(st.get("url", "")).startswith(f"http://127.0.0.1:{STUB_PORTS[1]}/"),
           f"the window shows the server that was not believed: {st.get('phase')}, {st.get('url')}")
    expect(alive(ext) and alive(decoy) and not w.notes("engine_start")[1:], "a process was signalled, or an engine was started next to the holder")
    w.ctl(health_pid=None)
    s = c.up(40)
    expect(s["pid"] == ext and not s["owned"], "the server was not used once it named itself")
    c.quit()
    time.sleep(0.5)
    expect(alive(ext), "Quit stopped a server the application had not started")


@scenario
def stub_leftovers_of_a_dead_engine_are_ended_and_nothing_else(w: World):
    """The engine died while the application was closed and left work running: at the next opening its Python work is
    ended. Another kind of program in that group, and anything older than the engine, is not touched."""
    code = ("import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(600)']); "
            "subprocess.Popen(['/bin/sleep', '600']); print('up', flush=True); time.sleep(600)")

    def dead_group() -> tuple[int, float, int, int]:
        """A process group whose leader has gone, as a dead engine leaves it: (leader, when it started, a Python child, another child)."""
        lead = subprocess.Popen([str(REALPY), "-c", code], start_new_session=True, stdout=subprocess.PIPE, text=True)
        try:
            lead.stdout.readline()
            kids = until(lambda: (lambda k: k if len(k) == 2 else None)([(p, cmd) for p, _, pg, cmd in procs() if pg == lead.pid and p != lead.pid]), 5)
            expect(kids, "the test's own group of processes did not come up")
            w.extra += [p for p, _ in kids]
            t = born(lead.pid)
        except BaseException:
            try:
                os.killpg(lead.pid, signal.SIGKILL)   # the group this helper made a moment ago, and only that
            except OSError:
                pass
            lead.wait()
            raise
        lead.kill()
        lead.wait()
        return lead.pid, t, [p for p, cmd in kids if "sleep 600" not in cmd][0], [p for p, cmd in kids if "sleep 600" in cmd][0]

    one = subprocess.Popen([str(REALPY), "-c", "import time; print('up', flush=True); time.sleep(600)"], stdout=subprocess.PIPE, text=True)
    one.stdout.readline()
    python = program_of(one.pid)   # what the system says this Python runs
    one.kill()
    one.wait()
    expect(python, "the system does not say what a Python runs")

    def opened_after(record: dict) -> tuple[Copy, int, int, int]:
        """The application opened with the record of an engine that has gone and left a group behind."""
        c = w.fresh_stub()
        lead, t, py, other = dead_group()
        c.support.mkdir(parents=True, exist_ok=True)
        rec = {"pid": lead, "procStart": t, "port": STUB_PORTS[0], "dataDir": str(w.stub_data), **record}
        (c.support / "launcher.json").write_text(json.dumps(rec))
        c.launch()
        s = c.up(30)
        expect(s["owned"] and s["pid"] != lead, "the application did not start a new engine")
        return c, lead, py, other

    # the record names the program the engine ran: what runs the same one in its group is ended, nothing else
    c, lead, py, other = opened_after({"exe": python})
    expect(gone([py], 5), "the Python work the dead engine left behind was not ended")
    expect(alive(other), "a program of another kind in that group was ended")
    expect("the engine left behind" in c.log(), "the log does not say that leftovers were ended")
    c.quit()
    # a record that names another program: nothing in the group runs that one
    c, lead, py, other = opened_after({"exe": "/usr/bin/true"})
    expect(alive(py) and alive(other), "processes that do not run the engine's program were ended")
    c.quit()
    # a record from before the program was written down: Python by its name
    c, lead, py, other = opened_after({})
    expect(gone([py], 5) and alive(other), "an older record: the Python work was not ended, or something else was")
    # the new engine's own record names the program it runs, as the system names it once the engine answers
    now = json.loads((c.support / "launcher.json").read_text())
    expect(now.get("pid") == c.state()["pid"] and now.get("exe") == python, f"the record of the new engine does not name its program: {str(now.get('exe')).replace(str(HOME), '~')}")
    c.quit()
    # recorded as an engine that started later than the group's members: nothing in the group is the engine's
    c, lead, py, other = opened_after({"procStart": time.time() + 3600, "exe": python})
    expect(alive(py) and alive(other), "processes older than the recorded engine were ended")
    expect(not (c.support / "launcher.json").exists() or json.loads((c.support / "launcher.json").read_text())["pid"] != lead, "the stale record was kept")
    c.quit()


@scenario
def stub_answer_in_the_name_of_the_own_engine_is_not_believed(w: World):
    """The application's own engine is alive and silent, and something on another port answers in its name (the number of a
    process can be read by anybody): that is not believed, its page is not shown, and the engine is found when it answers."""
    c = w.fresh_stub()
    c.launch()
    s = c.up(30)
    for p in c.app_pids():
        os.kill(p, signal.SIGKILL)
    gone(c.app_pids(), 5)
    w.ctl(deaf_pids=[s["pid"]], health_pid=s["pid"])
    other = w.external_stub(STUB_PORTS[1])
    c.launch()
    expect(until(lambda: f"the process it names ({s['pid']}) is not listening on that port: it is not used" in c.log(), 20),
           "the log does not say that the answer in the engine's name was not believed")
    time.sleep(2)
    st = c.state()
    expect(st.get("phase") != "running" and not str(st.get("url", "")).startswith(f"http://127.0.0.1:{STUB_PORTS[1]}/"),
           f"the window shows the program that answered in the engine's name: {st.get('phase')}, {st.get('url')}")
    before = st.get("phase")
    w.ctl(deaf_pids=None)   # the engine answers again; the other program goes on answering in its name
    since = time.time()
    note = {"pressed": False, "fault": ""}

    def found_again():
        st = c.state()
        if note["fault"]:
            return st
        if st.get("phase") == "failed":
            # The application waits 12 seconds (in this copy) for its silent engine and then says so. On a slow Mac that can
            # be over before the engine was made to answer, or before the application's next look (one look takes about
            # three seconds): Try Again looks once more, and that is no fault. A wait that went on for seconds while the
            # engine answered and gave up all the same is one: finding the engine during the wait is what this is here for.
            if note["pressed"]:
                note["fault"] = f"Try Again did not find the engine that answers again: {st.get('title')}"
            elif before != "failed" and time.time() - since > 6:
                note["fault"] = "the engine answered again, and the wait for it went on and did not find it"
            else:
                note["pressed"] = True
                c.cmd("press", "retry")
                until(lambda: c.state().get("phase") != "failed", 10)
                return None
            return st
        return st if st.get("phase") == "running" and st.get("page_ready") else None

    s2 = until(found_again, 60)
    expect(not note["fault"], note["fault"])
    expect(s2 and s2.get("phase") == "running", f"the engine was not found again: {c.state().get('phase')}, {c.state().get('title')}")
    expect(s2["pid"] == s["pid"] and s2["owned"] and s2["port"] == s["port"], f"the engine itself was not found again: {s2['pid']}, {s2['port']}")
    expect(alive(other), "the other program was signalled")
    c.quit()
    expect(gone([s["pid"]], 10), "Quit did not stop the application's own engine")
    expect(alive(other), "Quit signalled the other program")


@scenario
def stub_program_that_takes_the_port_first_is_not_shown(w: World):
    """Another program binds the port before the new engine does and answers in the engine's name: its page is never shown.
    The engine ends (the port is taken), and the window says what holds Strata's place."""
    c = w.fresh_stub(impostor=True, impostor_seconds=3)
    c.launch()
    imp = until(lambda: w.notes("impostor"), 20)
    expect(imp, "the stand-in did not start the other program")
    w.extra.append(imp[0]["imp"])
    f = c.wait(lambda x: x.get("phase") == "failed", 60, "the explanation")
    log = c.log()
    expect("is not listening on that port: it is not used" in log, "the log does not say that the answer was not believed")
    expect("the engine answers after" not in log and "using the engine that is running" not in log, "the other program was taken for the engine")
    expect(f["title"] == "Strata is already running, but it does not answer" and str(imp[0]["imp"]) in f["detail"], f"what the window says: {f['title']} / {f['detail'][:200]}")
    expect(alive(imp[0]["imp"]), "the other program was signalled")
    os.kill(imp[0]["imp"], signal.SIGKILL)
    w.ctl(impostor=None)
    c.cmd("press", "retry")
    s = c.up(40)
    expect(s["owned"], "the application did not start its own engine once the port was free")
    c.quit()


# ====================================================== an application that carries its own code (macos/build.sh --candidate)
@scenario
def carried_application_keeps_to_itself(w: World):
    """V14: it has its own name and folders. Its code is copied out of it before it runs, so it may be opened from any place;
    of the installed copy it uses the Python and the data. One copy of the library is made before the first start, and never
    again. Nothing is written into the application or into the installed copy."""
    c = w.fresh_stub(w.carried, helper_fail=["first-backup"], helper_fail_lines=["there is no space left"])
    earlier = c.support / "Code" / "0123456789abcdef"   # what an earlier build of it had put there
    earlier.mkdir(parents=True)
    installed, inside, usual = files(w.stub_checkout), files(c.app), files(w.stub.support)
    subprocess.run(["/bin/chmod", "-R", "a-w", str(c.app)], check=True)
    try:
        c.launch()
        f = c.wait(lambda x: x.get("phase") == "failed", 30, "the copy of the library that could not be made")
        expect(f["title"].endswith("has not opened your library") and "no space left" in f["overlay_detail"] and not w.notes("engine_start"),
               f"a library was opened without a copy of it: {f['title']} / {f['overlay_detail'][:200]}")
        w.ctl(helper_fail=None)
        c.cmd("press", "retry")
        s = c.up(30)
        env = w.notes("engine_start")[-1]["env"]
        want = {"PYTHONPATH": f"{c.code}/backend", "STRATA_HOME": str(w.stub_checkout), "STRATA_FRONTEND_DIST": f"{c.code}/frontend/dist", "PYTHONDONTWRITEBYTECODE": "1"}
        expect({k: env.get(k) for k in want} == want and not stub_env_ok({k: v for k, v in env.items() if k not in want}, True), f"the engine's environment: {env}")
        expect(files(c.code, times=False) == files(c.app / "Contents" / "Resources" / "strata", times=False), "the code that runs is not the code that is carried")
        expect(not earlier.exists(), "the code of an earlier build was left")
        expect((c.support / "launcher.json").exists() and files(w.stub.support) == usual, "it does not keep to a folder of its own")
        titles = c.cmd("menu_titles")["titles"]
        expect(f"Quit {c.app_name}" in titles and f"Restart {c.app_name}" in titles, f"the menu does not say which application it is: {titles}")
        c.cmd("menu", "about")
        about = until(lambda: next((n[1] for n in c.cmd("state")["notes"] if n[0] == "about"), None), 10) or ""
        expect("Carries its own Strata" in about and "strata-backup-stand-in" in about, f"About does not say what it carries and where the copy of the library is: {about}")
        expect("strata-backup-stand-in" in c.log(), "the log does not say where the copy of the library is")
        c.quit()
        c.launch()
        s2 = c.up(30)
        expect(s2["pid"] != s["pid"] and len([h for h in w.notes("helper") if h["cmd"] == "first-backup"]) == 2, "the copy of the library was made more than once")
        c.quit()
        expect(files(w.stub_checkout) == installed, "something in the installed copy was changed")
        expect(files(c.app) == inside and signed(c.app), "something was written into the application")
    finally:
        subprocess.run(["/bin/chmod", "-R", "u+w", str(c.app)])


@scenario
def engine_of_another_copy_is_neither_used_nor_stopped(w: World):
    """V14: another Strata has the data folder open. The window names it and says what to do; its engine is left alone, no second
    one is started, and nothing of the library is touched. Once it has gone, Try Again starts this one."""
    c = w.fresh_stub(w.carried, health_desktop=True)
    ext = w.external_stub(STUB_PORTS[1])   # like the engine of an installed Strata 13, which does not say whose code it runs
    c.launch()
    f = c.wait(lambda x: x.get("phase") == "failed", 30, "the explanation")
    expect(f["title"] == "Another Strata is open" and f["detail"].startswith("The installed Strata (engine stand-in) is using your data folder")
           and "quit it from its Strata menu" in f["detail"] and "retry" in f["overlay_buttons"], f"what the window says: {f['title']} / {f['detail'][:300]}")
    c.quit()
    time.sleep(0.5)
    expect(alive(ext) and len(w.notes("engine_start")) == 1 and "first-backup" not in {h["cmd"] for h in w.notes("helper")}, "the other engine was stopped, or something was started or copied")
    c.launch()
    c.wait(lambda x: x.get("phase") == "failed", 30, "the explanation, the second time")
    os.kill(ext, signal.SIGTERM)
    expect(gone([ext], 5), "the stand-in server did not stop")
    c.cmd("press", "retry")
    s = c.up(30)
    # an engine of its own that an earlier build started is another matter: it is started again, once it is idle
    for p in c.app_pids():
        os.kill(p, signal.SIGKILL)
    gone(c.app_pids(), 5)
    w.ctl(health_homes={str(s["pid"]): str(c.support / "Code" / "0123456789abcdef")}, activity={"busy": True, "sentence": "Strata is running 1 calculation."},
          code={"started": "0123456789abcdef", "now": "0123456789abcdef", "changed": False, "sentence": ""})
    c.launch()
    c.wait(lambda x: x.get("pid") == s["pid"] and x.get("owned") and "newer than the engine" in x.get("banner", ""), 40, "the line that says a newer build is waiting for the engine")
    for p in c.app_pids():
        os.kill(p, signal.SIGKILL)
    gone(c.app_pids(), 5)
    w.ctl(activity=None, code=None)
    c.launch()
    c.wait(lambda x: x.get("phase") == "running" and x.get("page_ready") and x.get("pid") not in (0, s["pid"]), 40, "the engine of the new build")
    expect(gone([s["pid"]], 5), "the engine of the earlier build is still running")
    c.quit()
    # the usual application, and a server of another copy of Strata in a terminal
    elsewhere = w.work / "stub" / "elsewhere"
    elsewhere.mkdir(parents=True, exist_ok=True)
    c = w.fresh_stub()
    ext = w.external_stub(STUB_PORTS[1])
    w.ctl(health_homes={str(ext): str(elsewhere)})
    c.launch()
    f = c.wait(lambda x: x.get("phase") == "failed", 30, "the explanation of the usual application")
    expect(f["title"] == "Another Strata is open" and "elsewhere (engine stand-in)" in f["detail"] and "Control-C" in f["detail"], f"what the window says: {f['title']} / {f['detail'][:300]}")
    c.quit()
    time.sleep(0.5)
    expect(alive(ext) and len(w.notes("engine_start")) == 1, "the server of the other copy was stopped, or another engine was started")


@scenario
def carried_application_runs_its_own_code_on_an_existing_library(w: World):
    """V14, with Strata's own engine: the library is copied before it is opened, and the code and the page inside the application
    are the ones that run. The installed copy and the application stay as they were."""
    c = w.fresh_carried_real()
    settings = lambda db: sqlite3.connect(f"file:{db}?mode=ro", uri=True).execute("SELECT key, value FROM settings ORDER BY key").fetchall()  # noqa: E731
    results = {k: v for k, v in files(w.carried_data, times=False).items() if k.startswith("plan_results/")}
    had = settings(w.carried_data / "app.db")
    expect(results and had, "the fixture holds no saved results or no settings: the copy could not be told from an empty one")
    installed, inside = files(w.installed), files(c.app)
    c.launch()
    s = c.up(120)
    code, h = http("GET", s["port"], "/api/health")
    expect(code == 200 and Path(h["home"]).resolve() == c.code.resolve() and Path(h["data_dir"]).resolve() == w.carried_data.resolve(), f"the engine runs other code, or serves another folder: {h}")
    expect("the page this application carries" in c.eval("return document.body.innerText"), "the page is not the one that is carried")
    copy = Path(json.loads((c.support / "Backups" / "first-backup.json").read_text())[str(w.carried_data)])
    kept = files(copy, times=False)
    expect(copy.parent == c.support / "Backups" and "MANIFEST.json" in kept and settings(copy / "app.db") == had and results.items() <= kept.items()
           and not any(k.startswith("market/") for k in kept), f"the copy of the library: {copy}, {sorted(kept)[:12]}")
    first = [ln for ln in c.log().splitlines() if "copy of the library" in ln or "started the engine" in ln]
    expect(len(first) == 2 and "copy of the library" in first[0], f"the copy was not made before the engine was started: {first}")
    c.quit()
    expect(gone([s["pid"]], 10), "the engine is still running")
    expect(files(w.installed) == installed, "something in the installed copy was changed")
    expect(files(c.app) == inside and signed(c.app), "something was written into the application")


@scenario
def carried_application_tries_out_the_made_up_market(w: World):
    """V14, the way it is first tried on a Mac without prices, with Strata's own engine and pages: an empty library, Choose Data Folder...
    with the invented market, a ready question, one of its days; closed and opened again it shows the same day, and Use the Usual
    Data Folder goes back to a library in which nothing of it has arrived."""
    c = w.fresh_tryout()
    market = w.work / "Made-up market"
    shutil.rmtree(market, ignore_errors=True)
    r = subprocess.run([str(REALPY), str(ROOT / "scripts" / "made_up_market.py"), str(market), "--start", "2026-06-01", "--no-options", "--no-futures"], capture_output=True, text=True,
                       env={"HOME": str(HOME), "PATH": "/usr/bin:/bin", "STRATA_NO_DOTENV": "1", "STRATA_OFFLINE": "1", "STRATA_SECRET_STORE": "file"})
    expect(r.returncode == 0, f"the invented market could not be made: {r.stderr[-600:]}")
    says = lambda text, seconds, what: expect(until(lambda: text in (c.eval("return document.body.innerText") or ""), seconds), f"{what}: the page does not say {text!r}")  # noqa: E731
    c.launch()
    c.up(120, data_dir=str(w.tryout_data))
    says("There is no market history on this Mac yet", 20, "the empty library")
    c.answers(data_folder=str(market))
    expect(c.cmd("menu", "choose_data")["enabled"], "Choose Data Folder is not offered")
    c.up(90, data_dir=str(market))
    says("A made-up market, for trying Strata out.", 20, "the invented market")
    run = "document.querySelector('[data-testid=ready-row][data-id=opening-candle] [data-testid=ready-run]')"
    expect(until(lambda: c.eval(f"return !!{run}"), 20), "the ready question is not offered")
    c.eval(f"{run}.click(); return true")
    lead = "(document.querySelector('[data-testid=result-lead]') || {}).textContent"
    said = until(lambda: c.eval(f"return {lead}"), 60)
    expect(said and " days (" in said, f"the ready question was not answered: {said}")
    expect(until(lambda: c.eval("const r = document.querySelectorAll('[data-testid=session-row]'); if (r.length < 3) return false; r[2].click(); return true"), 20), "the days are not listed")
    at = until(lambda: (lambda u: u if "day=" in u else None)(c.eval("return location.pathname + location.search")), 10)
    expect(at and at.startswith("/r/"), f"the day that was opened is not in the address: {at}")
    time.sleep(1.5)   # the application notes the place it is at
    s = c.state()
    c.quit()
    expect(gone([s["pid"]], 10), "the engine is still running")
    c.launch()
    c.up(90, data_dir=str(market))
    expect(until(lambda: c.eval("return location.pathname + location.search") == at and c.eval(f"return {lead}") == said, 20),
           f"opened again it shows {c.eval('return location.pathname + location.search')} and {c.eval(f'return {lead}')!r}, not {at} and {said!r}")
    expect(len(list((market / "plan_results").glob("*.json"))) >= 1 and not list(w.tryout_data.glob("plan_results/*.json")), "the answer was not kept in the invented market's own library")
    expect(c.cmd("menu", "usual_data")["enabled"], "going back to the usual folder is not offered")
    c.up(90, data_dir=str(w.tryout_data))
    c.eval("location.href = '/'; return true")
    says("There is no market history on this Mac yet", 20, "the usual library again")
    expect("made-up market" not in c.eval("return document.body.innerText"), "the usual library is called a made-up market")
    c.quit()
    expect(signed(c.app), "something was written into the application")


@scenario
def missing_folder_is_explained_and_can_be_located(w: World):
    """The copy of Strata is not where the application expects it: it says so, and Locate points it to the right folder."""
    c = Copy(w.work, "lost", LOST_PORTS, w.stub_env, checkout=w.work / "nowhere")
    moved = w.work / "moved"
    try:
        w.fresh_stub()
        c.build()
        c.forget()
        c.launch()
        s = c.wait(lambda x: x.get("phase") == "failed", 20, "the missing folder")
        expect(s["title"] == "Strata's folder was not found" and "locate" in s["overlay_buttons"], f"what the window says: {s['title']}, {s['overlay_buttons']}")
        expect(str(HOME) not in s["detail"], "the message spells out the home folder")
        empty = w.work / "empty"
        empty.mkdir(exist_ok=True)
        c.answers(locate=str(empty), locate_wrong=0)
        c.cmd("press", "locate")
        expect(until(lambda: any(a["key"] == "locate_wrong" for a in c.asked()), 5), "a folder without Strata was accepted")
        novenv = w.work / "novenv"
        (novenv / "backend" / "strata").mkdir(parents=True, exist_ok=True)
        (novenv / "backend" / "strata" / "desktop.py").write_text("")
        c.answers(locate=str(novenv))
        c.cmd("press", "locate")
        s = c.wait(lambda x: x.get("title") == "Strata's Python environment was not found", 10, "the missing Python environment")
        expect("setup" in s["overlay_buttons"] and "Set It Up in Terminal" in s["detail"], "the message does not say how the environment is created")
        c.answers(locate=str(w.stub_checkout))
        c.cmd("press", "locate")
        s = c.up(30)
        # The folder is moved while Strata runs, and its engine ends: it cannot be started again. After Locate the
        # window opens the home page of the copy that was chosen, not the place it was at in the one that has gone.
        expect(c.cmd("menu", "settings")["enabled"], "Settings is not offered while Strata runs")
        c.wait(lambda x: x.get("page_ready") and str(x.get("url", "")).endswith("/settings"), 15, "the settings page")
        shutil.rmtree(moved, ignore_errors=True)   # one left by a run that was cut short
        w.stub_checkout.rename(moved)
        os.kill(s["pid"], signal.SIGKILL)
        f = c.wait(lambda x: x.get("phase") == "failed" and "locate" in x.get("overlay_buttons", []), 40, "the folder that was moved away")
        expect(f["title"] == "Strata's folder was not found", f"what the window says: {f['title']}")
        st = c.cmd("state")
        expect(st["page_ready"] and str(st["url"]).endswith("/settings"),
               f"the window no longer holds the page of the copy that has gone ({st['url']}): the look below would prove nothing")
        c.answers(locate=str(moved))
        c.cmd("press", "locate")
        s2 = c.wait(lambda x: x.get("phase") == "running" and x.get("page_ready") and x.get("pid") not in (0, s["pid"]), 45,
                    "Strata from the folder that was chosen")
        expect(s2["port"] == s["port"], f"the copy that was chosen answers on port {s2['port']}, not {s['port']}: the look below would prove nothing")
        place = str(s2["url"]).split("://", 1)[-1].partition("/")[2]
        expect(place == "", f"after Locate the window shows {s2['url']}: the place it was at in the copy that has gone")
        c.quit()
    finally:
        try:
            if moved.exists() and not w.stub_checkout.exists():
                moved.rename(w.stub_checkout)
        except OSError:
            pass   # the next scenario writes the stand-in copy anew
        if c.built:
            c.stop_everything()
            for d in (c.support, c.logs):
                shutil.rmtree(d, ignore_errors=True)
        subprocess.run(["/usr/bin/defaults", "delete", BUNDLE_ID], capture_output=True)


@scenario
def build_script_makes_an_application_that_carries_its_code(w: World):
    """V14, macos/build.sh --candidate: an application of its own name and identity, for both kinds of Mac, with the code and the
    pages inside, signed as a whole, without the test channel. (It is built and looked at, never opened.)"""
    app = w.work / "inst" / "Strata 14.app"
    pages = w.work / "pages"
    pages.mkdir(exist_ok=True)
    (pages / "index.html").write_text("<!doctype html><title>Carried</title>")
    r = subprocess.run(["/bin/bash", str(ROOT / "macos" / "build.sh"), "--out", str(w.work / "build"), "--candidate", str(app), "--pages", str(pages)], capture_output=True, text=True)
    expect(r.returncode == 0 and app.is_dir(), f"the build failed: {(r.stdout + r.stderr)[-800:]}")
    with open(app / "Contents" / "Info.plist", "rb") as f:
        d = plistlib.load(f)
    expect((d["CFBundleIdentifier"], d["CFBundleName"], d["StrataSupportName"], d["StrataCheckout"]) == ("local.strata-research.Strata14", "Strata 14", "Strata 14", "~/Coding/strata")
           and d["StrataCarried"] is True and re.fullmatch(r"[0-9a-f]{16}", d["StrataCodeStamp"]) and not d["StrataSourceStamp"] and not d["StrataRemote"]
           and not any(k.startswith("StrataTest") or k in ("StrataEnv", "StrataPorts", "LSUIElement") for k in d) and str(HOME) not in str(d), f"the application's Info.plist: {d}")
    exe = app / "Contents" / "MacOS" / "Strata"
    archs = subprocess.run(["/usr/bin/lipo", "-archs", str(exe)], capture_output=True, text=True).stdout.split()
    expect(sorted(archs) == ["arm64", "x86_64"] and signed(app), f"it is for {archs}, or its signature does not verify")
    strings = subprocess.run(["/usr/bin/strings", "-arch", "all", str(exe)], capture_output=True, text=True).stdout
    expect("command.json" not in strings and "answers.json" not in strings and str(HOME) not in strings, "the test channel, or a folder of whoever built it, is in the application")
    inside = app / "Contents" / "Resources" / "strata"
    own = {k: v for k, v in files(ROOT / "backend" / "strata", times=False).items() if "__pycache__" not in k and not k.endswith(".DS_Store")}
    expect(files(inside / "backend" / "strata", times=False) == own and files(inside / "frontend" / "dist", times=False) == files(pages, times=False), "what it carries is not this copy's code and the pages it was given")
    expect((inside / "backend" / "pyproject.toml").read_bytes() == (ROOT / "backend" / "pyproject.toml").read_bytes(), "what its code needs is not said")


@scenario
def build_script_installs_by_swapping_and_replaces_only_strata(w: World):
    """macos/build.sh: a staged build is put in place only after the old application has gone, and never over another application."""
    build = ROOT / "macos" / "build.sh"
    out = w.work / "build"   # not macos/build.noindex: a build its owner made there stays as it is
    staged = out / "Strata.app"
    shutil.rmtree(w.work / "inst", ignore_errors=True)
    r = subprocess.run(["/bin/bash", str(build), "--out", str(out), "--stage"], capture_output=True, text=True)
    expect(r.returncode == 0 and staged.is_dir(), f"the build failed: {(r.stdout + r.stderr)[-800:]}")
    info = subprocess.run(["/usr/bin/plutil", "-convert", "json", "-o", "-", str(staged / "Contents" / "Info.plist")], capture_output=True, text=True)
    d = json.loads(info.stdout)
    expect(d["CFBundleIdentifier"] == "local.strata-research.Strata" and d["StrataCheckout"] == str(ROOT) and re.fullmatch(r"[0-9a-f]{16}", d["StrataSourceStamp"])
           and not any(k.startswith("StrataTest") or k in ("StrataEnv", "StrataPorts", "StrataSupportName", "LSUIElement") for k in d)
           and "@" not in d.get("StrataRemote", "").split("://", 1)[-1].split("/", 1)[0].replace("git@", ""),
           f"the application's Info.plist: { {k: v for k, v in d.items() if k.startswith('Strata') or k == 'CFBundleIdentifier'} }")
    strings = subprocess.run(["/usr/bin/strings", str(staged / "Contents" / "MacOS" / "Strata")], capture_output=True, text=True).stdout
    expect("command.json" not in strings and "answers.json" not in strings, "the test channel is in the application that gets installed")
    expect(subprocess.run(["/usr/bin/codesign", "--verify", "--strict", str(staged)], capture_output=True).returncode == 0, "the signature does not verify")
    # an application that runs from the folder it is built in: the new build is in place already, and stays there
    r = subprocess.run(["/bin/bash", str(build), "--out", str(out), "--swap", str(staged), "--no-register"], capture_output=True, text=True)
    expect(r.returncode == 0 and (staged / "Contents" / "MacOS" / "Strata").exists() and "built where it runs from" in r.stdout,
           f"a build swapped onto itself: {r.returncode} {(r.stdout + r.stderr)[-300:]}; still there: {staged.exists()}")
    other = w.work / "inst" / "Other.app"
    (other / "Contents").mkdir(parents=True)
    subprocess.run(["/usr/bin/plutil", "-create", "xml1", str(other / "Contents" / "Info.plist")], check=True)
    subprocess.run(["/usr/bin/plutil", "-insert", "CFBundleIdentifier", "-string", "com.example.other", str(other / "Contents" / "Info.plist")], check=True)
    r = subprocess.run(["/bin/bash", str(build), "--out", str(out), "--swap", str(other), "--no-register"], capture_output=True, text=True)
    expect(r.returncode != 0 and "another application" in r.stderr and staged.is_dir() and not (other / "Contents" / "MacOS").exists(),
           f"another application was replaced: {r.returncode} {r.stderr[-300:]}")
    dest = w.work / "inst" / "Strata.app"
    # a process that is nobody's child here (as the application is not the build script's): it is gone when it has ended
    waiter = int(subprocess.run(["/bin/sh", "-c", "/bin/sleep 3 >/dev/null 2>&1 & echo $!"], capture_output=True, text=True).stdout)
    t0 = time.time()
    r = subprocess.run(["/bin/bash", str(build), "--out", str(out), "--swap", str(dest), "--after-pid", str(waiter), "--no-register"], capture_output=True, text=True)
    expect(r.returncode == 0 and time.time() - t0 >= 2.5, f"the swap did not wait for the old application to end ({time.time() - t0:.1f}s, {r.stderr[-300:]})")
    expect((dest / "Contents" / "MacOS" / "Strata").exists() and not staged.exists(), "the build is not in place, or the staged one was left")
    expect(subprocess.run(["/usr/bin/codesign", "--verify", "--strict", str(dest)], capture_output=True).returncode == 0, "the signature did not survive the copy")
    expect(not [p for p in dest.parent.iterdir() if p.name.startswith(".")], "temporary copies were left next to the application")
    icon = dest / "Contents" / "Resources" / "Strata.icns"
    expect(icon.stat().st_size > 100_000, "the icon is missing")
    # --install: built and put in place in one step, over the earlier copy, and it says where
    inst = (w.work / "inst").resolve()
    before = dest.stat().st_ino   # a build that is swapped in is another folder under the same name
    r = subprocess.run(["/bin/bash", str(build), "--out", str(out), "--install", str(inst), "--no-register"], capture_output=True, text=True)
    expect(r.returncode == 0 and f"Strata is installed at {inst}/Strata.app" in r.stdout, f"--install: {r.returncode} {(r.stdout + r.stderr)[-500:]}")
    expect((dest / "Contents" / "MacOS" / "Strata").exists() and not staged.exists() and dest.stat().st_ino != before,
           "--install did not replace the earlier copy with a new build")
    expect(not [p for p in inst.iterdir() if p.name.startswith(".")], "temporary copies were left next to the installed application")
    # an earlier run that was cut off between its two renames: the copy it had moved aside is put back, then replaced
    os.rename(dest, inst / ".Strata.app.old.99999")
    (inst / ".Strata.app.new.99998" / "Contents").mkdir(parents=True)   # and a copy it never finished
    r = subprocess.run(["/bin/bash", str(build), "--out", str(out), "--install", str(inst), "--no-register"], capture_output=True, text=True)
    expect(r.returncode == 0 and "an earlier run was interrupted" in r.stdout, f"the copy moved aside was not put back: {(r.stdout + r.stderr)[-500:]}")
    expect((dest / "Contents" / "MacOS" / "Strata").exists() and not [p for p in inst.iterdir() if p.name.startswith(".")],
           f"after an interrupted run: {[p.name for p in inst.iterdir()]}")
    expect(subprocess.run(["/usr/bin/codesign", "--verify", "--strict", str(dest)], capture_output=True).returncode == 0, "the installed copy's signature does not verify")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("names", nargs="*")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--keep", action="store_true", help="leave the work folder in place")
    ap.add_argument("--work", default="", help="the work folder (default: a new temporary one)")
    a = ap.parse_args()
    if a.list:
        for fn in SCENARIOS:
            print(f"{fn.__name__}\n    {fn.__doc__.strip()}")
        return 0
    todo = [fn for fn in SCENARIOS if not a.names or fn.__name__ in a.names]
    unknown = set(a.names) - {fn.__name__ for fn in SCENARIOS}
    if unknown:
        print(f"no such scenario: {', '.join(sorted(unknown))}", file=sys.stderr)
        return 2
    if sys.platform != "darwin" or not REALPY.exists():
        print("these tests need a Mac and Strata's Python environment (scripts/setup.sh)", file=sys.stderr)
        return 2
    for p in REAL_PORTS + ONLINE_PORTS + STUB_PORTS + LOST_PORTS:
        if not port_free(p):
            print(f"port {p}, one of the test's own, is in use; nothing was started", file=sys.stderr)
            return 2
    work = Path(a.work).resolve() if a.work else Path(tempfile.mkdtemp(prefix="strata-app-test-")).resolve()
    # The work folder is emptied at the end and its path is how the test knows its own processes: only a folder this
    # test made (or an empty one) is taken.
    if work.exists() and any(work.iterdir()) and not (work / MARKER).exists():
        print(f"{work} is not empty and is not a work folder of this test (it has no {MARKER} file); nothing was started", file=sys.stderr)
        return 2
    work.mkdir(parents=True, exist_ok=True)
    (work / MARKER).write_text("the work folder of macos/lifecycle_test.py: it may be removed\n")
    w = World(work)
    failed = []
    skipped = []
    try:
        for fn in todo:
            t0 = time.time()
            try:
                fn(w)
                print(f"PASS  {fn.__name__}  ({time.time() - t0:.1f}s)", flush=True)
            except Skip as e:
                skipped.append(fn.__name__)
                print(f"SKIP  {fn.__name__}  ({e})", flush=True)
            except Failure as e:
                failed.append(fn.__name__)
                print(f"FAIL  {fn.__name__}  ({time.time() - t0:.1f}s)\n      {str(e)}", flush=True)
            except Exception as e:  # noqa: BLE001  (a scenario that breaks is a failure, and the rest still run)
                failed.append(fn.__name__)
                print(f"FAIL  {fn.__name__}  ({time.time() - t0:.1f}s)\n      {type(e).__name__}: {e}", flush=True)
            finally:
                for c in w.copies:
                    if c.built:
                        c.stop_everything()
                w.stop_extra()
    finally:
        w.cleanup()
        if not a.keep:
            shutil.rmtree(work, ignore_errors=True)
        else:
            print(f"work folder kept: {work}")
    ran = len(todo) - len(skipped)
    print(f"\n{ran - len(failed)} of {ran} scenarios passed" + (f"; skipped: {', '.join(skipped)}" if skipped else "")
          + (f"; failed: {', '.join(failed)}" if failed else ""))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
