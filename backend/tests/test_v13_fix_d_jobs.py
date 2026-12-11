"""V13 fixes (api-db-security-5, -6): the job manager's threads survive a failure, and a worker does not outlive its server.

-6: one exception (a failed progress write, a worker that could not be started) ended the reader or scheduler thread for the
    life of the server; every later job then sat at "queued". All failures here are injected once, on throw-away folders.
-5: a worker went on after its server was killed; the next server marked its run interrupted while it ran, and the record
    ended as done WITH the error text. A worker now watches its server and stops when it has gone; done clears the error.
"""
from __future__ import annotations

import multiprocessing as mp
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

from tests.test_v2_research import tmp_settings  # noqa: F401  (fixture)

BACKEND = Path(__file__).resolve().parents[1]


def _wait(cond, seconds=8.0):
    end = time.time() + seconds
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return cond()


def test_the_reader_thread_survives_a_failed_progress_write(tmp_settings, monkeypatch):
    from strata.api import db
    from strata.api.jobs import JobManager
    jm = JobManager(max_concurrent=0)
    try:
        real = db.update_run
        fail = {"n": 1}

        def flaky(rid, **f):
            if fail["n"] and "progress" in f:
                fail["n"] -= 1
                raise sqlite3.OperationalError("database or disk is full (synthetic)")
            return real(rid, **f)
        monkeypatch.setattr(db, "update_run", flaky)
        rid = db.create_run("demo", "synthetic", {})
        jm.q.put({"id": rid, "status": "running", "progress": 0.1, "message": "one"})
        assert _wait(lambda: fail["n"] == 0)
        jm.q.put({"id": rid, "status": "running", "progress": 0.9, "message": "two"})
        assert _wait(lambda: (jm.snapshot(rid) or {}).get("progress") == 0.9), jm.snapshot(rid)
        assert _wait(lambda: db.get_run(rid)["progress"] == 0.9)
    finally:
        jm._stop = True
        jm._tick.set()


def test_a_worker_that_cannot_be_started_is_an_error_and_the_scheduler_goes_on(tmp_settings):
    from strata.api import db
    from strata.api.jobs import JobManager
    jm = JobManager(max_concurrent=1)
    try:
        real_ctx = jm.ctx  # the process-wide spawn context: never changed itself, only wrapped for this manager

        class Ctx:
            boom = 1

            def Event(self):
                return real_ctx.Event()

            def Process(self, *a, **k):
                p = real_ctx.Process(*a, **k)
                if Ctx.boom:
                    Ctx.boom -= 1

                    def fail():
                        raise BlockingIOError(35, "Resource temporarily unavailable (synthetic)")
                    p.start = fail
                return p
        jm.ctx = Ctx()
        a = db.create_run("nope", "synthetic A", {})
        jm.submit(a, "nope", {})
        assert _wait(lambda: db.get_run(a)["status"] == "error")
        assert "could not be started" in db.get_run(a)["error"] and jm.snapshot(a)["status"] == "error"
        b = db.create_run("nope", "synthetic B", {})  # an unknown kind: a working scheduler starts it and it ends as an error
        jm.submit(b, "nope", {})
        assert _wait(lambda: db.get_run(b)["status"] == "error", 60), db.get_run(b)
        assert "could not be started" not in (db.get_run(b)["error"] or "") and "unknown job kind" in db.get_run(b)["error"]
        assert _wait(lambda: not jm.active(), 10), jm.active()
    finally:
        jm._stop = True
        jm._tick.set()


def test_done_clears_an_error_written_while_the_job_ran(tmp_settings, monkeypatch):
    from strata.api import db, jobs, tasks
    rid = db.create_run("demo", "synthetic", {})
    db.update_run(rid, status="error", error="interrupted: server restarted while the job was running")  # as the next server's start does

    monkeypatch.setattr(tasks, "execute", lambda *a, **k: {"ok": True})
    q = mp.get_context("spawn").Queue()
    jobs._worker(rid, "demo", {}, str(tmp_settings), q, mp.get_context("spawn").Event())
    r = db.get_run(rid)
    assert r["status"] == "done" and r["error"] is None


# a worker body for the spawned process below: watches its server like _worker does, then never looks at the cancel event
def _stubborn(rid, ev, data_dir):
    from strata.config import override_settings
    override_settings(data_dir=data_dir)
    from strata.api import db, jobs
    db.update_run(rid, status="running")
    jobs._watch_server(rid, ev, wait=1.0)
    while True:
        time.sleep(0.1)


def _polite(rid, ev, data_dir):
    from strata.config import override_settings
    override_settings(data_dir=data_dir)
    from strata.api import db, jobs
    db.update_run(rid, status="running")
    jobs._watch_server(rid, ev, wait=30.0)
    while not ev.is_set():
        time.sleep(0.05)
    db.update_run(rid, status="cancelled", message=jobs.SERVER_GONE if jobs._server_gone[0] else "cancelled")


SERVER = """
import os, sys, multiprocessing as mp
sys.path.insert(0, {backend!r})
from tests import test_v13_fix_d_jobs as T
ctx = mp.get_context("spawn")
ev = ctx.Event()  # kept, as JobManager keeps it: start() lets go of the args, and a collected Event's semaphore is gone
p = ctx.Process(target=getattr(T, sys.argv[1]), args=(sys.argv[2], ev, sys.argv[3]), daemon=False)
p.start()
print(p.pid, flush=True)
sys.stdin.readline()
os._exit(0)  # the "server" dies without stopping its worker, as under kill -9
"""


def _alive(pid):
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    # a process that ended but was not collected still answers: ps tells a zombie apart
    st = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return bool(st) and not st.startswith("Z")


@pytest.mark.parametrize("body", ["_stubborn", "_polite"])
def test_a_worker_stops_when_its_server_has_gone(tmp_settings, body):
    from strata.api import db, jobs
    rid = db.create_run("demo", "synthetic", {})
    env = {**os.environ, "STRATA_DATA_DIR": str(tmp_settings)}
    srv = subprocess.Popen([sys.executable, "-c", SERVER.format(backend=str(BACKEND)), body, rid, str(tmp_settings)], cwd=BACKEND, env=env,
                           stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    pid = int(srv.stdout.readline().strip())
    try:
        assert _wait(lambda: db.get_run(rid)["status"] == "running", 30)
        assert _alive(pid)
        srv.stdin.write("\n")
        srv.stdin.flush()
        srv.wait(10)
        assert _wait(lambda: not _alive(pid), 10), "the worker outlived its server"
        r = db.get_run(rid)
        assert r["status"] == "cancelled" and r["message"] == jobs.SERVER_GONE, r
    finally:
        if _alive(pid):
            os.kill(pid, 9)
        if srv.poll() is None:
            srv.kill()


def test_a_worker_run_in_process_has_no_server_to_watch():
    from strata.api import jobs
    assert jobs._watch_server("x", mp.get_context("spawn").Event()) is None


# ----------------------------------------------------------------------------- api-db-security-16
def test_a_job_s_error_is_scrubbed_of_credentials_before_it_is_stored_or_sent(tmp_settings, monkeypatch):
    from strata.api import db, jobs, settings, tasks
    settings.set_secret("POLYGON_API_KEY", "synthetic-placeholder-key-0123456789")
    settings._cache.clear()

    def failing(*a, **k):  # a provider error that echoes the request address, as Polygon's key-in-the-query would
        raise RuntimeError("GET https://api.polygon.io/v3/x?apiKey=synthetic-placeholder-key-0123456789 failed: 403")
    monkeypatch.setattr(tasks, "execute", failing)
    rid = db.create_run("ingest", "synthetic", {})
    ctx = mp.get_context("spawn")
    q = ctx.Queue()
    jobs._worker(rid, "ingest", {}, str(tmp_settings), q, ctx.Event())
    r = db.get_run(rid)
    assert r["status"] == "error" and "RuntimeError" in r["error"]
    assert "synthetic-placeholder-key-0123456789" not in r["error"] and "synthetic-placeholder-key-0123456789" not in r["message"]
    home = os.path.expanduser("~")
    assert f'File "{home}{os.sep}' not in r["error"], "the home folder is written as ~ in what the API returns"
    import queue as _queue
    msgs = []
    while True:  # the queue's feeder thread may still be delivering: read until nothing more comes
        try:
            msgs.append(q.get(timeout=1.0))
        except _queue.Empty:
            break
    assert msgs and all("synthetic-placeholder-key-0123456789" not in str(m) for m in msgs)
    settings.set_secret("POLYGON_API_KEY", None)
