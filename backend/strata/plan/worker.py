"""Where the toolkit's heavy calculations run: a small, fixed number of child processes.

A calculation asked for by a language model must not be able to hang the application, exhaust the machine's memory or be
multiplied without bound. So every study and every backtest of the toolkit runs in one of `workers` child processes:

  time         the caller waits at most `seconds`; a calculation still running then is killed with its process
  memory       a worker that has used more than `memory_mb` ends itself; the calculation in it fails with that reason
  concurrency  at most `workers` calculations at once; a further one waits `wait_seconds` for a free worker, then is refused
  credentials  a worker's environment is cleared of every key, token and secret before it loads anything, and it is told to
               stay offline; it is given the market store's folder and nothing else
  code         a worker runs a job only when the code on disk is the code of the server that sent it, and still is when the job
               ends (`code_refusal`), so a result never carries the fingerprint of code that did not calculate it
  server       a worker ends itself when the process that started it has gone, which could no longer stop it
  twins        the same calculation asked for twice at one moment is done once (`turn`)

A worker keeps what it has loaded, so the second question about an instrument is fast. `Inline` runs the same jobs in the
calling process, without the limits; it is what the tests of everything else use.
"""
from __future__ import annotations

import contextlib
import hashlib
import multiprocessing as mp
import os
import re
import resource
import signal
import sys
import threading
import time
from pathlib import Path

from strata.core import machine

MEMORY_EXIT, SERVER_GONE_EXIT = 86, 87
SECRET_NAME = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|AUTH)", re.I)
KEEP = frozenset({"STRATA_SECRET_STORE"})  # where credentials are KEPT (a word, not a credential): see scrub_environment
LOOK_SECONDS = 0.1  # how often a waiting caller looks whether it was asked to stop
STOPPED = "Stopped. The calculation that was running was ended and nothing of it was saved."
STOPPED_WAITING = "Stopped. This was waiting for the same calculation, which is already running and goes on."
WAITING = "Waiting for the same calculation, which is already running"
CODE_PACKAGES = ("plan", "engine", "research", "analytics", "futures", "data", "core")  # the sources a stored figure comes from
CODE_FILES = ("audit/bars.py",)  # and one of a package that is otherwise read-time: the times at which the whole market was halted (V14)
NOT_CALCULATION = frozenset({"plan/library.py", "plan/guide.py", "plan/affected.py", "plan/__main__.py", "plan/work.py", "plan/words.py", "plan/starters.py", "plan/moves.py", "plan/whatif.py",
                             "plan/sidebyside.py", "plan/followup.py", "plan/drift.py", "plan/checkup.py", "plan/follow.py", "core/machine.py", "core/offline.py", "core/instance.py", "core/single.py"})  # read-time only


def calculation_code() -> str:
    """In a development tree (the package runs from a git checkout, as the installed application does) and in an application that
    carries its own code, a hash of the calculation sources AS THEY ARE ON DISK NOW; "" elsewhere. The toolkit puts the value it
    worked out when it was imported on every result (strata.plan.toolkit.code_fingerprint); a worker compares that value with
    this one before each job."""
    from strata.config import CARRIED, REPO_ROOT
    if not CARRIED and not (REPO_ROOT / ".git").exists():
        return ""
    root = Path(__file__).resolve().parents[1]
    h = hashlib.sha256()
    for f in (*(x for pkg in CODE_PACKAGES for x in sorted((root / pkg).rglob("*.py"))), *(root / x for x in CODE_FILES)):
        rel = f.relative_to(root).as_posix()
        if rel in NOT_CALCULATION:
            continue
        try:
            h.update(rel.encode() + b"\0" + f.read_bytes() + b"\0")
        except OSError:
            continue
    return h.hexdigest()[:16]


CODE_AT_IMPORT = calculation_code()  # what `Inline` compares with: the code this process started with


def code_refusal(expected: str | None) -> str:
    """The sentence that refuses a job in a worker whose code is not the code of the server that sent it; "" when it is.

    V13 fix7 (R2-2): a worker is a new process (spawn), started when first needed and again after one is killed, and it imports
    what is on disk at that moment; the owner's application runs from a working tree that is edited while it runs. Before each
    job and again after it (a worker imports the calculation modules lazily, so a file saved while a job runs can be part of
    what it ran: V14, A20) two checks, both of the contents, never the times: the code the engine started with (STRATA_ENGINE_CODE, `strata.desktop.code_check`, as
    api/jobs.py does), and the calculation sources against `expected`, the fingerprint the server puts on the result (None: not
    sent, nothing to compare). Either one different refuses with the same CODE_CHANGED sentence: nothing is calculated."""
    from strata.desktop import CODE_CHANGED, code_check
    chk = code_check()
    if not chk["same"]:
        return chk["sentence"]
    if expected is not None and calculation_code() != expected:
        return CODE_CHANGED
    return ""


class JobError(Exception):
    """A calculation that did not produce a result. `kind`: busy | timeout | memory | invalid_plan | unsupported | internal |
    code_changed (the worker's code is not the server's: `code_refusal`) | stopped (the owner pressed Stop: `strata.plan.work`)."""

    def __init__(self, kind: str, message: str, problems: list | None = None):
        super().__init__(message)
        self.kind, self.message, self.problems = kind, message, problems or []


def scrub_environment(environ=None) -> list[str]:
    """Remove every variable that looks like a credential from an environment (this process's own when none is given);
    returns their names. Strata's own switches that merely have such a word in their name (`KEEP`) stay: they hold no
    credential, and without STRATA_SECRET_STORE a process falls back to the operating system's keychain."""
    env = os.environ if environ is None else environ
    gone = [k for k in env if SECRET_NAME.search(k) and k not in KEEP]
    for k in gone:
        env.pop(k, None)
    return gone


_FOOTPRINT: list = []  # (the system call, its buffer), looked up once
_PROC_STATUS = "/proc/self/status"  # Linux: what this process holds, line by line, in kB


def _footprint_bytes() -> int:
    """The memory this process is charged for, counting what the system has compressed or swapped out. The resident size
    alone is not enough: under memory pressure macOS compresses a process's pages, its resident size falls, and a
    calculation could then take far more than its limit without ever being seen to."""
    try:
        if sys.platform == "darwin":
            if not _FOOTPRINT:
                import ctypes
                import ctypes.util
                lib = ctypes.CDLL(ctypes.util.find_library("proc") or "/usr/lib/libproc.dylib")
                _FOOTPRINT.append((lib.proc_pid_rusage, (ctypes.c_uint64 * 40)(), ctypes.byref))
            call, buf, ref = _FOOTPRINT[0]
            # struct rusage_info_v0: 16 bytes of uuid, then 64-bit counters; the eighth of them is ri_phys_footprint
            return int(buf[9]) if call(os.getpid(), 0, ref(buf)) == 0 else 0
        total = 0
        with open(_PROC_STATUS) as f:  # Linux: resident plus swapped out, in kB
            for line in f:
                if line.startswith(("VmRSS:", "VmSwap:")):
                    total += int(line.split()[1]) * 1024
        return total
    except Exception:  # noqa: BLE001  (a platform without either: the resident peak below still applies)
        return 0


def _own_peak_bytes() -> int | None:
    """The most this process itself has held, where /proc says so (Linux); None elsewhere."""
    try:
        with open(_PROC_STATUS) as f:
            for line in f:
                if line.startswith("VmHWM:"):
                    return int(line.split()[1]) * 1024
    except Exception:  # noqa: BLE001  (no such file, or not in this form: the figure of getrusage is used)
        pass
    return None


def memory_used_bytes() -> int:
    """The most memory this process is known to have used: the larger of its peak resident size and what it is charged for now."""
    peak = None
    if sys.platform != "darwin":
        # Linux keeps resource usage across exec (getrusage(2)), and a worker is started by fork or vfork followed by exec,
        # so getrusage would charge a worker that has only just started with memory of the process that started it: under
        # a large parent it would end itself at once
        peak = _own_peak_bytes()
    if peak is None:
        r = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss  # the most the process has ever held: bytes on macOS, kilobytes elsewhere
        peak = int(r) if sys.platform == "darwin" else int(r) * 1024
    return max(peak, _footprint_bytes())


def _watch(limit_bytes: int) -> None:
    """Ends this worker when it holds more than its limit (0: no limit), and when the process that started it has gone. The time limit of
    a calculation and the stop are kept by that process: after a crash or a Force Quit a worker went on for as long as its calculation
    took, on this machine's memory, with nobody to see it or stop it (V14, A17)."""
    server = mp.parent_process()
    while True:
        if limit_bytes and memory_used_bytes() > limit_bytes:
            os._exit(MEMORY_EXIT)
        if server is not None and not server.is_alive():
            os._exit(SERVER_GONE_EXIT)
        time.sleep(0.2)


def _serve(conn, root: str | None, memory_mb: int) -> None:
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:  # a worker's standard output is not the caller's: an MCP server speaks its protocol on that stream
        os.dup2(2, 1)
    except OSError:
        pass
    try:  # the pages and the person at the computer come first
        os.nice(5)
    except (AttributeError, OSError):
        pass
    scrub_environment()
    os.environ["STRATA_NO_DOTENV"] = "1"  # set before anything of Strata that reads settings is imported
    os.environ["STRATA_SEALED"] = "1"  # and no stored key can be looked up from here either
    os.environ["STRATA_OFFLINE"] = "1"
    from strata.core import offline
    offline.net()
    os.environ["STRATA_INSTANCE_GUARD"] = "0"
    room = (memory_mb or 4096) // 12  # a third of a worker's memory at most for the session files kept between its jobs (engine/tape, plan/audit)
    os.environ.setdefault("STRATA_TAPE_CACHE_MB", str(min(320, 2 * room)))
    os.environ.setdefault("STRATA_AUDIT_CACHE_MB", str(min(160, room)))
    threading.Thread(target=_watch, args=(memory_mb * 1024 * 1024,), daemon=True).start()
    from strata.plan import jobs
    while True:
        try:
            msg = conn.recv()
        except (EOFError, OSError):
            return
        if msg is None:
            return
        name, payload, code = (tuple(msg) + (None,))[:3]  # code: the fingerprint the server puts on the result (R2-2)
        try:
            refusal = code_refusal(code)
            out = None if refusal else ("ok", jobs.run(name, payload, root))
            refusal = refusal or code_refusal(code)
            if refusal:
                out = ("error", {"kind": "code_changed", "message": refusal})
        except BaseException as e:  # a worker never dies of a job's error; it reports it
            out = ("error", jobs.describe(e))
        try:
            conn.send(out)
        except (BrokenPipeError, OSError):
            return


class Turn:
    """What `turn` gives: `before` is what the calculation this one waited for left behind ("" when it waited for none, or that one
    was stopped or failed). `file`: the file whose lock is held (None: no lock)."""

    def __init__(self, file=None, before: str = ""):
        self.file, self.before = file, before

    def leave(self, text: str) -> None:
        """Tell whoever is waiting for this calculation what came of it: the id its result is stored under."""
        if self.file is not None:
            with contextlib.suppress(OSError):
                self.file.write(text)


def _hold(f, until: float, task) -> bool | None:
    """Wait for the lock on an open file. True: another held it first. False: it was free. None: it was still held at `until`."""
    import fcntl
    waited, said = False, None
    try:
        while True:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return waited
            except BlockingIOError:
                pass
            if task is not None and not waited:
                said = task.state["now"]
                task.step(now=WAITING)
            waited = True
            if task is not None and task.stopping():
                raise JobError("stopped", STOPPED_WAITING)
            if time.monotonic() >= until:
                return None
            time.sleep(LOOK_SECONDS)
    finally:
        if said is not None:
            task.step(now=said)


def _is_at(path: Path, f) -> bool:
    try:
        return os.path.samestat(os.stat(path), os.fstat(f.fileno()))
    except FileNotFoundError:
        return False


def _my_turn(path: Path, until: float, task) -> Turn:
    while True:
        f = open(path, "a+")
        try:
            waited = _hold(f, until, task)
            if waited is None:
                break
            f.seek(0)
            before = f.read().strip()
            if waited and before:  # the one that held it has finished: its result is stored
                f.close()
                return Turn(before=before)
            if _is_at(path, f):
                f.truncate(0)  # what a process left that ended before it could remove the file
                return Turn(f)
        except BaseException:
            f.close()
            raise
        f.close()  # the one that held it was stopped or failed, and removed it: there is another round, on a new file
    f.close()
    return Turn()


@contextlib.contextmanager
def turn(path: Path | None, seconds: float):
    """The same calculation asked for twice at one moment is done once (V14, A19): a page and an assistant can ask the same thing together,
    in two processes. The first holds a lock on `path` while it calculates; one that comes meanwhile waits, at most `seconds`, then
    has its turn, and finds the result stored. The lock is the operating system's: it ends with the process that holds it, and a
    calculation that is stopped or fails gives it up, so the one waiting then calculates for itself. Stopping the one that waits ends
    its waiting and nothing else. `path` None, or a disk without such locks: everyone calculates, as if there were no other."""
    from strata.plan import work
    mine = Turn()
    if path is not None:
        with contextlib.suppress(ImportError, OSError):
            path.parent.mkdir(parents=True, exist_ok=True)
            mine = _my_turn(path, time.monotonic() + seconds, work.current())
    try:
        yield mine
    finally:
        if mine.file is not None:
            with contextlib.suppress(OSError):  # removed before it is let go: who waits has this file open, and who comes later makes a new one
                path.unlink()
            mine.file.close()


class Inline:
    """Runs a job in the calling process: no time limit, no memory limit. For tests and one-off scripts. Refused, as in a worker, when the
    calculation's files are not those this process started with, before the job or after it (a module can be loaded in between); a
    script that changes them on purpose says `check_code=False`."""

    def __init__(self, root: Path | str | None = None, check_code: bool = True):
        self.root, self.check_code = str(root) if root is not None else None, check_code

    def run(self, name: str, payload: dict, seconds: float = 0) -> object:
        from strata.plan import jobs
        self._same_code()
        try:
            out = jobs.run(name, payload, self.root)
        except JobError:
            raise
        except Exception as e:
            d = jobs.describe(e)
            raise JobError(d["kind"], d["message"], d.get("problems")) from e
        self._same_code()
        return out

    def _same_code(self) -> None:
        if self.check_code and calculation_code() != CODE_AT_IMPORT:
            from strata.desktop import CODE_CHANGED
            raise JobError("code_changed", CODE_CHANGED)

    def close(self) -> None:
        pass


class Pool:
    """A fixed number of worker processes, started when first needed and replaced when one is killed."""

    def __init__(self, root: Path | str | None = None, workers: int = 2, memory_mb: int = 4096, wait_seconds: float = 30.0,
                 code: str | None = None):
        self.root = str(root) if root is not None else None
        self.code = code  # the fingerprint of the server's calculation code; None: the toolkit's (`_server_code`)
        self.workers, self.memory_mb, self.wait_seconds = max(1, int(workers)), int(memory_mb), float(wait_seconds)
        self._ctx = mp.get_context("spawn")
        self._free = threading.BoundedSemaphore(self.workers)
        self._lock = threading.Lock()
        self._idle: list[int] = list(range(self.workers))
        self._procs: dict[int, tuple] = {}  # slot -> (process, connection)
        self.killed = 0

    def _worker(self, slot: int) -> tuple:
        held = self._procs.get(slot)
        if held is not None and held[0].is_alive():
            return held
        if held is not None:
            self._drop(slot)
        ours, theirs = self._ctx.Pipe()
        p = self._ctx.Process(target=_serve, args=(theirs, self.root, self.memory_mb), daemon=True, name=f"strata-plan-worker-{slot}")
        p.start()
        theirs.close()
        self._procs[slot] = (p, ours)
        return self._procs[slot]

    def at_once(self) -> int:
        """How many workers a batch that starts now may use: all of them, or two while the computer is short of memory."""
        left = machine.memory_left() if self.workers > 2 else None
        return 2 if left is not None and left < machine.SHORT_OF_MEMORY else self.workers

    def warm(self) -> threading.Thread:
        """Start a worker now and let it load what a backtest needs, so that the first question does not wait for it. A failure is met again, and said,
        by the first job."""
        def go():
            try:
                self.run("ready", {}, 60)
            except JobError:
                pass
        t = threading.Thread(target=go, daemon=True, name="strata-plan-warm")
        t.start()
        return t

    def _drop(self, slot: int) -> int | None:
        held = self._procs.pop(slot, None)
        if held is None:
            return None
        p, conn = held
        try:
            conn.close()
        except OSError:
            pass
        if p.is_alive():
            p.terminate()
            p.join(2)
            if p.is_alive():
                p.kill()
                p.join(2)
        else:
            p.join(0.5)
        return p.exitcode

    def _worker_free(self, task) -> bool:
        """Wait for a free worker, at most `wait_seconds`. A stop asked for meanwhile is noticed within a tenth of a second."""
        until = time.monotonic() + self.wait_seconds
        while not self._free.acquire(timeout=max(0.0, min(LOOK_SECONDS, until - time.monotonic()))):
            if task is not None and task.stopping():
                raise JobError("stopped", STOPPED)
            if time.monotonic() >= until:
                return False
        return True

    @staticmethod
    def _answered(conn, seconds: float, task) -> str:
        """"ready" when the worker has answered (or has gone), "timeout" after `seconds`, "stopped" when a stop was asked for."""
        until = time.monotonic() + seconds
        while True:
            left = until - time.monotonic()
            if left <= 0:
                return "timeout"
            if conn.poll(min(LOOK_SECONDS, left)):
                return "ready"
            if task is not None and task.stopping():
                return "stopped"

    def run(self, name: str, payload: dict, seconds: float = 60.0) -> object:
        from strata.plan import work
        task = work.current()  # what this calculation is part of, when it is shown in the list of running work: it can be stopped
        if not self._worker_free(task):
            raise JobError("busy", f"All {self.workers} calculation workers are busy. Wait for a running calculation to finish, then ask again.")
        slot = None
        try:
            with self._lock:
                slot = self._idle.pop()
            p, conn = self._worker(slot)
            try:
                conn.send((name, payload, self._server_code()))  # the worker refuses the job when its code is not this one
                got = self._answered(conn, seconds, task)
            except (BrokenPipeError, OSError):
                got = "ready"  # the worker is gone: the read below finds out why
            if got == "stopped":  # the calculation ends with its process; the next one is given a new process
                self._drop(slot)
                raise JobError("stopped", STOPPED)
            if got == "timeout":
                self._drop(slot)
                self.killed += 1
                raise JobError("timeout", f"The calculation was stopped after {seconds:.0f} seconds, the limit for one request. Narrow it: a shorter period, fewer positions a day, or fewer conditions that look far back.")
            try:
                status, out = conn.recv()
            except (EOFError, OSError):
                code = self._drop(slot)
                self.killed += 1
                if code == MEMORY_EXIT:
                    raise JobError("memory", f"The calculation needed more than {self.memory_mb:,} MB of memory, the limit for one worker, and was stopped. Narrow it: a shorter period or fewer columns.") from None
                raise JobError("internal", f"The calculation process ended unexpectedly (exit code {code}). Nothing was calculated.") from None
            if status == "error":
                raise JobError(out.get("kind", "internal"), out.get("message", "the calculation failed"), out.get("problems"))
            return out
        finally:
            if slot is not None:
                with self._lock:
                    self._idle.append(slot)
            self._free.release()

    def _server_code(self) -> str:
        """The code fingerprint this server puts on the results it stores: the one the toolkit worked out when it was imported."""
        if self.code is not None:
            return self.code
        from strata.plan.toolkit import code_fingerprint
        return code_fingerprint()

    def close(self) -> None:
        for slot in list(self._procs):
            self._drop(slot)

    def __del__(self):  # pragma: no cover
        try:
            self.close()
        except Exception:
            pass
