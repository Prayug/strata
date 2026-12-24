"""Background job execution outside the HTTP request lifecycle.

Each job runs in its own spawned process (so a crash or a CPU-bound optimisation never
blocks the API). Workers report progress through a multiprocessing queue; a reader
thread fans updates out to Server-Sent-Event subscribers. Cancellation sets a shared
Event that the engine polls between sessions; unresponsive workers are terminated.
"""
from __future__ import annotations

import asyncio
import multiprocessing as mp
import os
import signal
import sqlite3
import sys
import threading
import time
import traceback
from collections import deque

from strata.api import db
from strata.config import get_settings
from strata.core import instance


def _worker(run_id: str, kind: str, payload: dict, data_dir: str, q, cancel_ev):
    from strata.config import override_settings
    override_settings(data_dir=data_dir)
    from strata.api import db as _db
    # V13 (macos-app-1): this process imported the code that is on disk now, which may not be the code its server loaded
    from strata.desktop import code_check
    chk = code_check()
    if not chk["same"]:
        _db.update_run(run_id, status="error", error=chk["sentence"], finished_at=_db.now(), message=chk["sentence"][:300])
        q.put({"id": run_id, "status": "error", "message": chk["sentence"][:300]})
        return
    from strata.api.tasks import execute
    from strata.plan import work

    last = [0.0]

    def progress(frac: float, msg: str = ""):
        t = time.time()
        if t - last[0] > 0.25 or frac >= 1:
            last[0] = t
            q.put({"id": run_id, "progress": max(0.0, min(1.0, float(frac))), "message": msg})

    _db.update_run(run_id, status="running", started_at=_db.now())
    q.put({"id": run_id, "status": "running", "progress": 0.0, "message": "started"})
    _watch_server(run_id, cancel_ev)
    # V14 (A16): this job is in the list of what Strata is doing already. A plan it runs is part of it, not a second entry, and cancelling
    # the job stops that calculation at once (before, it went on until this process was ended, CANCEL_WAIT later)
    mine = work.Work(None, kind, kind, asked=cancel_ev.is_set)
    try:
        with work.doing(mine):
            summary = execute(run_id, kind, payload, progress, cancel_ev.is_set)
        if mine.stopped:  # what it returned is what is left of a job whose calculation was stopped
            from strata.engine.engine import BacktestCancelled
            raise BacktestCancelled()
        # error=None: a record must never read done with an error text (V13, api-db-security-5)
        _db.update_run(run_id, status="done", progress=1.0, summary=summary, finished_at=_db.now(), message="complete", error=None)
        q.put({"id": run_id, "status": "done", "progress": 1.0, "message": "complete"})
    except Exception as e:  # noqa: BLE001
        from strata.engine.engine import BacktestCancelled
        if isinstance(e, BacktestCancelled) or cancel_ev.is_set():
            why = SERVER_GONE if _server_gone[0] else "cancelled"
            _db.update_run(run_id, status="cancelled", finished_at=_db.now(), message=why)
            q.put({"id": run_id, "status": "cancelled", "message": why})
        else:
            # A provider's error can carry the request it failed on, and an older provider sends its key in the address: the
            # text is scrubbed of credentials before it is stored, sent or logged, as settings.redact promises (V13,
            # api-db-security-16). The traceback goes to the server's log in full; the row keeps it with the home folder
            # written as ~, since the error is returned by /api/runs and /api/jobs.
            from strata.api.settings import redact
            from strata.core import disk
            err = disk.said(e) or redact(f"{type(e).__name__}: {e}")
            tb = redact(traceback.format_exc())
            print(f"[strata] job {run_id} ({kind}) failed:\n{tb}", file=sys.stderr, flush=True)
            home = os.path.expanduser("~")
            tb_row = tb.replace(home + os.sep, "~" + os.sep) if home and home != os.sep else tb
            try:
                _db.update_run(run_id, status="error", error=err + "\n" + tb_row[-4000:], finished_at=_db.now(), message=err[:300])
            finally:  # a disk that this job has filled does not take the record either: the page is told all the same
                q.put({"id": run_id, "status": "error", "message": err[:300]})


SERVER_GONE = "Strata's server stopped while this was running. Run it again."
SERVER_POLL = 0.5  # seconds between a worker's looks at whether its server is still there
_server_gone = [False]


def _watch_server(run_id: str, cancel_ev, wait: float | None = None) -> threading.Thread | None:
    """A worker outlived a server that was killed (or reloaded under `strata serve --reload`): nobody could see or cancel it,
    the next server marked its run interrupted while it went on, and the record ended as done with that error text. The worker
    now watches its server (the parent process). When the server has gone it asks the job to stop, as a cancel does, and
    ends itself and the processes it started if the job has not stopped after CANCEL_WAIT. (V13, api-db-security-5)"""
    parent = mp.parent_process()
    if parent is None:  # run in-process (a test calling _worker directly): there is no server to watch
        return None
    wait = CANCEL_WAIT if wait is None else wait

    def watch():
        while parent.is_alive():
            time.sleep(SERVER_POLL)
        _server_gone[0] = True
        cancel_ev.set()
        time.sleep(wait)
        try:  # the job did not stop by itself: record why, then end this process and what it started
            from strata.api import db as _db
            row = _db.get_run(run_id) or {}
            if row.get("status") in ("queued", "running"):
                _db.update_run(run_id, status="cancelled", finished_at=_db.now(), message=SERVER_GONE)
        except Exception:  # noqa: BLE001  (the next server's start marks the run in any case)
            pass
        for pid in _descendants(os.getpid()):
            try:
                os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))
            except OSError:
                pass
        os._exit(3)

    t = threading.Thread(target=watch, name="strata-server-watch", daemon=True)
    t.start()
    return t


def _alive(pid: int, proc_dir: str = "/proc") -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:  # it exists but belongs to someone else: not ours to signal
        return False
    # A process that has ended and was not collected by its parent still answers the signal. Where the server is the
    # first process (the Docker image has no init) the processes it ended stay like that: they count as gone.
    try:
        with open(os.path.join(proc_dir, str(pid), "stat")) as f:
            return f.read().rsplit(")", 1)[1].split()[0] != "Z"
    except (OSError, IndexError):
        return True


def _proc_descendants(pid: int, proc_dir: str = "/proc") -> list[int]:
    """Every process started, directly or not, by `pid`, read from /proc (Linux). The Docker image has no `ps`."""
    children: dict[int, list[int]] = {}
    try:
        names = os.listdir(proc_dir)
    except OSError:
        return []
    for name in names:
        if not name.isdigit():
            continue
        try:
            with open(os.path.join(proc_dir, name, "stat")) as f:
                ppid = int(f.read().rsplit(")", 1)[1].split()[1])  # "pid (name) state ppid ...": the name may hold spaces
        except (OSError, ValueError, IndexError):
            continue
        children.setdefault(ppid, []).append(int(name))
    found, todo = [], [pid]
    while todo:
        for c in children.get(todo.pop(), []):
            if c not in found and c != pid:
                found.append(c)
                todo.append(c)
    return found


def _descendants(pid: int) -> list[int]:
    """From ps; where it finds nothing and there is /proc (Linux, also without ps), from /proc."""
    from strata.ai.claude_code import _descendants as from_ps
    return from_ps(pid) or (_proc_descendants(pid) if os.path.isdir("/proc") else [])


def _end_tree(proc, wait: float = 2.0) -> None:
    """End a worker that did not stop in time, and every process it started. A worker that runs a ProcessPoolExecutor
    (an optimisation, a research execution) leaves its pool's processes behind when only it is signalled: they wait on
    their queue for ever. The tree is read while the worker is alive, so every pid in it is the worker's own descendant."""
    tree = [proc.pid, *_descendants(proc.pid)] if proc.pid else []
    for pid in tree:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    proc.join(wait)
    end = time.monotonic() + 0.5
    while time.monotonic() < end and any(_alive(p) for p in tree[1:]):
        time.sleep(0.05)
    if proc.is_alive():
        proc.kill()
    for pid in tree[1:]:
        if _alive(pid):
            try:
                os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))  # Windows has no SIGKILL
            except OSError:
                pass
    proc.join(1.0)


CANCEL_WAIT = 8.0  # seconds a cancelled worker has to stop by itself before it is ended


class JobManager:
    def __init__(self, max_concurrent: int = 2):
        self.ctx = mp.get_context("spawn")
        self.q = self.ctx.Queue()
        self.max_concurrent = max_concurrent
        self.pending: deque = deque()
        self.running: dict[str, tuple] = {}
        self.state: dict[str, dict] = {}
        self.subs: dict[str, set] = {}
        self.lock = threading.Lock()
        self.loop: asyncio.AbstractEventLoop | None = None
        self._stop = False
        # the scheduler waits on this, not on time.sleep: a test that switches sleeping off for the whole process (to skip a
        # provider's retry delays) would otherwise turn every scheduler still alive into a spinning thread that starves it
        self._tick = threading.Event()
        # runs whose cancelling is under way: their end is recorded by cancel(), never by the scheduler as a worker that
        # "died without reporting" (the two wrote the status at the same time, and a cancelled run could read as an error)
        self.cancelling: set[str] = set()
        self.unrecorded: dict[str, float] = {}  # ended jobs whose record could not be written (a full disk) -> when it is tried again
        threading.Thread(target=self._reader, daemon=True).start()
        threading.Thread(target=self._scheduler, daemon=True).start()

    def submit(self, run_id: str, kind: str, payload: dict) -> None:
        with self.lock:
            self.state[run_id] = {"id": run_id, "kind": kind, "status": "queued", "progress": 0.0, "message": "queued"}
            self.pending.append((run_id, kind, payload))
        self._publish(run_id)

    def cancel(self, run_id: str) -> bool:
        with self.lock:
            for i, (rid, *_rest) in enumerate(self.pending):
                if rid == run_id:
                    del self.pending[i]
                    db.update_run(run_id, status="cancelled", finished_at=db.now(), message="cancelled before start")
                    self.state[run_id] = {**self.state.get(run_id, {}), "status": "cancelled", "message": "cancelled"}
                    self._publish(run_id)
                    return True
            item = self.running.get(run_id)
            if item:
                self.cancelling.add(run_id)
        if not item:
            return False
        proc, ev, started = item
        ev.set()

        def killer():
            try:
                proc.join(CANCEL_WAIT)
                if proc.is_alive():
                    _end_tree(proc)  # with the processes it started: a pool's workers would wait for ever
                row = db.get_run(run_id) or {}
                if row.get("status") in (None, "queued", "running"):  # it did not report its own end: it was ended, or died on the way
                    db.update_run(run_id, status="cancelled", finished_at=db.now(), message="terminated")
                    self._on_msg({"id": run_id, "status": "cancelled", "message": "terminated"})
                else:
                    # it recorded its own end. Its last word to this process may have been lost on the way (it is not
                    # waited for): what is shown as running here is put right from the record, as the scheduler does
                    with self.lock:
                        st = self.state.get(run_id, {})
                        stale = st.get("status") in ("queued", "running")
                        if stale:
                            self.state[run_id] = {**st, "status": row["status"], "message": row.get("message") or "worker exited"}
                    if stale:
                        self._publish(run_id)
            except Exception:  # noqa: BLE001  (the record could not be read or written: a database that is busy or closed)
                # The scheduler has left this run to the cancel, so nothing else will look at it again: at least this
                # server must not go on counting it as running. The record is put right at the next start.
                traceback.print_exc()  # into the server's log, as it was when this ended the thread
                with self.lock:
                    st = self.state.get(run_id, {})
                    stale = st.get("status") in ("queued", "running")
                    if stale:
                        self.state[run_id] = {**st, "status": "cancelled", "message": "terminated"}
                if stale:
                    self._publish(run_id)
            finally:
                with self.lock:
                    self.cancelling.discard(run_id)
        threading.Thread(target=killer, daemon=True).start()
        return True

    def active(self) -> list[dict]:
        with self.lock:
            return [s for s in self.state.values() if s["status"] in ("queued", "running")]

    def shutdown(self, grace: float = 3.0) -> int:
        """The server is closing: no queued job starts any more, and every running worker is asked to stop, then ended
        together with every process it started (_end_tree).
        Each is recorded as cancelled with the reason, so it is not found "running" (and marked as an error) at the next
        start. Returns how many jobs were ended. A worker left alone would outlive the server: it is not a daemon process,
        so the server could not even exit while it runs."""
        why = "Strata was closed while this was running. Run it again."
        self._stop = True
        self._tick.set()
        with self.lock:
            queued = [rid for rid, *_rest in self.pending]
            self.pending.clear()
            running = list(self.running.items())
            self.running.clear()
        for rid in queued:
            self._closed(rid, why)
        for _rid, (_proc, ev, _started) in running:
            ev.set()
        deadline = time.time() + max(0.0, grace)
        for _rid, (proc, _ev, _started) in running:
            proc.join(max(0.0, deadline - time.time()))
        for _rid, (proc, _ev, _started) in running:
            if proc.is_alive():
                _end_tree(proc)
        for rid, _item in running:
            try:
                row = db.get_run(rid) or {}
            except (OSError, sqlite3.Error):  # a full disk: the next start marks the run
                continue
            if row.get("status") in (None, "queued", "running"):  # a worker that finished or cancelled in time wrote its own
                self._closed(rid, why)
        return len(queued) + len(running)

    def _closed(self, rid: str, why: str) -> None:
        try:
            db.update_run(rid, status="cancelled", finished_at=db.now(), message=why)
        except Exception:  # noqa: BLE001  (the database may already be closed to this process; the next start marks the run)
            pass
        with self.lock:
            self.state[rid] = {**self.state.get(rid, {}), "status": "cancelled", "message": why}

    def snapshot(self, run_id: str) -> dict | None:
        return self.state.get(run_id)

    # ---------------- internals
    def _scheduler(self):
        # One failure (a database locked past its timeout, a full disk, a process that cannot be started) used to end this
        # thread for the life of the server, and every later job then sat at "queued" without a word. A failed round is now
        # written to the server's log and the next round goes on (V13, api-db-security-6).
        while not self._stop:
            try:
                self._schedule_once()
            except Exception:  # noqa: BLE001
                traceback.print_exc()
            self._tick.wait(0.2)

    def _start(self, rid: str, kind: str, payload: dict) -> None:
        """Start one popped job's worker. If it cannot be started the run is recorded as an error with the reason, rather than
        left out of every queue while its record says queued."""
        ev = self.ctx.Event()
        proc = self.ctx.Process(target=_worker, args=(rid, kind, payload, str(get_settings().data_dir), self.q, ev), daemon=False)
        try:
            proc.start()
        except Exception as e:  # noqa: BLE001
            err = f"the job's process could not be started: {type(e).__name__}: {e}"
            self.state[rid] = {**self.state.get(rid, {}), "status": "error", "message": err[:300]}
            try:
                db.update_run(rid, status="error", error=err, finished_at=db.now(), message=err[:300])
            finally:
                self._publish(rid)
            return
        self.running[rid] = (proc, ev, time.time())
        self.state[rid] = {**self.state.get(rid, {}), "status": "running", "message": "starting"}

    def _schedule_once(self):
        with self.lock:
            for rid, (proc, ev, started) in list(self.running.items()):
                if not proc.is_alive():
                    proc.join(0.1)
                    if rid in self.cancelling or self._ended(rid, proc.exitcode):  # cancel() records how it ended
                        del self.running[rid]
            while self.pending and len(self.running) < self.max_concurrent:
                self._start(*self.pending.popleft())

    def _ended(self, rid: str, code: int | None) -> bool:
        """A job's process has ended: what is shown and what is recorded say how, also when it died without a word. False while the
        database cannot be used (the job has filled the disk): the page is told why at once, and the record follows when there is room."""
        if time.monotonic() < self.unrecorded.get(rid, 0.0):
            return False
        st = self.state.get(rid, {})
        silent = st.get("status") in ("queued", "running")
        try:
            run = db.get_run(rid) or {}
            still_open = run.get("status") in (None, "running", "queued")
            if still_open:
                db.update_run(rid, status="error", finished_at=db.now(), **({"error": f"worker exited with code {code}"} if silent else {"error": st.get("message"), "message": st.get("message")}))
        except instance.Busy:
            return True  # the data folder is away: this job's end is recorded when it is back (tasks.data_folder_back)
        except (OSError, sqlite3.Error) as e:
            self.unrecorded[rid] = time.monotonic() + 5.0
            if silent:
                from strata.core import disk
                self.state[rid] = {**st, "status": "error", "message": disk.said(e) or "worker exited"}
                self._publish(rid)
            return False
        self.unrecorded.pop(rid, None)
        if silent:
            self.state[rid] = {**st, "status": "error" if still_open else run["status"], "message": run.get("message") or "worker exited"}
            self._publish(rid)
        return True

    def _reader(self):
        while not self._stop:
            try:
                msg = self.q.get(timeout=0.5)
            except Exception:  # noqa: BLE001
                continue
            try:
                self._on_msg(msg)
            except Exception:  # noqa: BLE001  (a progress write that failed once must not end progress for the life of the server)
                traceback.print_exc()

    def _on_msg(self, msg: dict):
        rid = msg["id"]
        with self.lock:
            st = self.state.setdefault(rid, {"id": rid, "status": "running", "progress": 0.0, "message": ""})
            st.update({k: v for k, v in msg.items() if k != "id"})
        if "progress" in msg and st.get("status") == "running":
            db.update_run(rid, progress=st["progress"], message=st.get("message", ""))
        self._publish(rid)

    def _publish(self, rid: str):
        if self.loop is None:
            return
        st = dict(self.state.get(rid, {}))
        for q in list(self.subs.get(rid, set())) + list(self.subs.get("*", set())):
            self.loop.call_soon_threadsafe(q.put_nowait, st)

    def subscribe(self, rid: str) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        self.subs.setdefault(rid, set()).add(q)
        return q

    def unsubscribe(self, rid: str, q) -> None:
        self.subs.get(rid, set()).discard(q)
