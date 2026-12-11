"""V12.1: the server side of the Mac application.

One server per data folder on a computer (strata.core.single), checked twice: by `strata serve` before anything is loaded,
and by the serving process's start-up before it marks anything as interrupted. The health answer says which process
answers; a server the application started serves a page instead of "Not Found" until the interface is built; closing the
server ends its job workers and records why; /api/desktop says in sentences what closing Strata does; the log of a server
the application started carries the time on every line and leaves out the application's own health questions.

Real processes are started here (a child that holds the lock, two real servers). Each is stopped by its own process id.
"""
from __future__ import annotations

import json
import logging
import logging.config
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
WHY = "Strata was closed while this was running. Run it again."
# Inside a Docker container the server lock is switched off by design (strata.core.instance.in_container reads /.dockerenv),
# so a child process started there takes no lock. In this process the check is made to read STRATA_IN_CONTAINER only.
in_children = pytest.mark.skipif(Path("/.dockerenv").exists(), reason="the server lock is off in a Docker container by design")


def _until(fn, seconds: float, every: float = 0.05):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if fn():
            return True
        time.sleep(every)
    return fn()


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture()
def folder(tmp_path, monkeypatch):
    """A throw-away data folder with the instance guard (and so the server lock) switched on."""
    from strata.config import get_settings, override_settings
    from strata.core import instance, single
    old = get_settings().data_dir
    override_settings(data_dir=tmp_path)
    monkeypatch.setenv("STRATA_INSTANCE_GUARD", "1")
    for name in ("STRATA_INSTANCE_KERNEL", "STRATA_IN_CONTAINER", "STRATA_SERVER_LOCK"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(instance, "in_container", lambda: bool(os.environ.get("STRATA_IN_CONTAINER")))
    single.forget()
    instance.forget()
    yield tmp_path
    single.forget()
    instance.forget()
    override_settings(data_dir=old)


HOLD = ("import sys, time\nfrom strata.core import single\n"
        "single.acquire(port=int(sys.argv[1]) if sys.argv[1] else None, url=sys.argv[2] or None)\n"
        "if sys.argv[3] == 'blank':\n"
        "    open(single._root(None) / single.FILE, 'r+').truncate()  # another descriptor: the lock stays with the first\n"
        "print('holding', flush=True)\ntime.sleep(120)\n")


def _holding_child(root: Path, port: int | None = None, url: str | None = None, blank: bool = False) -> subprocess.Popen:
    env = {**os.environ, "STRATA_DATA_DIR": str(root), "STRATA_INSTANCE_GUARD": "1"}
    for name in ("STRATA_INSTANCE_KERNEL", "STRATA_IN_CONTAINER", "STRATA_SERVER_LOCK"):
        env.pop(name, None)
    p = subprocess.Popen([sys.executable, "-c", HOLD, str(port or ""), url or "", "blank" if blank else "text"], cwd=BACKEND,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
    line = p.stdout.readline().strip()
    if line != "holding":
        p.kill()
        p.wait()
        raise AssertionError(f"the child did not take the lock: {p.stderr.read()[-600:]}")
    return p


def _kill(p: subprocess.Popen) -> None:
    if p.poll() is None:
        p.kill()
    p.wait(30)


# ------------------------------------------------------------------ S1: the lock in one process
def test_the_server_lock_describes_its_holder_counts_repeated_takes_and_is_emptied_on_release(folder):
    from strata.core import single
    assert single.holder(folder) is None
    assert single.acquire(folder, port=8123, url="http://localhost:8123") is True
    h = single.holder(folder)
    assert h["pid"] == os.getpid() and h["port"] == 8123 and h["url"] == "http://localhost:8123"
    assert json.loads((folder / single.FILE).read_text())["pid"] == os.getpid(), "the file itself describes the holder"
    # taken a second time in the same process: counted, so it takes two releases to let go
    assert single.acquire(folder) is True
    single.release(folder)
    assert single.holder(folder) is not None, "one release of two leaves the folder held"
    single.release(folder)
    assert single.holder(folder) is None
    assert (folder / single.FILE).read_text() == "", "a released folder's file describes nobody"
    single.release(folder)  # one release too many changes nothing


@pytest.mark.parametrize("name, value", [("STRATA_INSTANCE_GUARD", "0"), ("STRATA_INSTANCE_KERNEL", "linux:a-test-kernel"),
                                         ("STRATA_IN_CONTAINER", "1")])
def test_the_server_lock_is_not_used_with_the_guard_off_for_a_named_kernel_or_in_a_container(folder, monkeypatch, name, value):
    from strata.core import single
    monkeypatch.setenv(name, value)
    assert single.enabled() is False
    assert single.acquire(folder, port=8123) is False
    assert not (folder / single.FILE).exists(), "nothing was taken, not even the file was made"
    assert single.holder(folder) is None


# ------------------------------------------------------------------ S2: across processes
@in_children
def test_a_folder_held_by_another_process_is_refused_with_its_pid_and_port_and_freed_the_moment_it_is_killed(folder):
    from strata.core import single
    child = _holding_child(folder, port=8234)
    try:
        h = single.holder(folder)
        assert h is not None and h["pid"] == child.pid and h["port"] == 8234
        with pytest.raises(single.Taken) as e:
            single.acquire(folder, port=9999)
        assert f"process {child.pid}" in str(e.value) and "8234" in str(e.value) and "has not started" in str(e.value)
        assert e.value.holder["pid"] == child.pid
        child.send_signal(signal.SIGKILL)  # no clean-up of any kind
        child.wait(30)
        assert json.loads((folder / single.FILE).read_text())["pid"] == child.pid, "the dead process's text is still in the file"
        assert single.holder(folder) is None, "a description left by a killed process describes nobody"
        assert single.acquire(folder, port=9999) is True
        assert single.holder(folder)["pid"] == os.getpid()
    finally:
        _kill(child)


@in_children
def test_a_held_folder_whose_file_is_empty_is_still_taken_and_free_once_the_holder_is_killed(folder):
    from strata.core import single
    child = _holding_child(folder, port=8235, blank=True)
    try:
        assert (folder / single.FILE).read_text() == ""
        assert single.holder(folder) == {}, "held, by somebody the file does not describe"
        with pytest.raises(single.Taken) as e:
            single.acquire(folder)
        assert "another process" in str(e.value)
        child.send_signal(signal.SIGKILL)
        child.wait(30)
        assert single.holder(folder) is None
        assert single.acquire(folder) is True
    finally:
        _kill(child)


# ------------------------------------------------------------------ S3: two real servers on one folder
def _server_env(root: Path) -> dict:
    env = {k: v for k, v in os.environ.items()
           if k not in ("STRATA_INSTANCE_KERNEL", "STRATA_IN_CONTAINER", "STRATA_SERVER_LOCK", "STRATA_PUBLIC_URL", "STRATA_DESKTOP",
                        "STRATA_SERVE_PORT", "STRATA_SERVE_HOST", "STRATA_API_TOKEN")}
    env.update(STRATA_DATA_DIR=str(root), STRATA_INSTANCE_GUARD="1", STRATA_OFFLINE="1", STRATA_SECRET_STORE="file", STRATA_COLLECTOR="0")
    return env


def _health(port: int) -> dict | None:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2) as r:
            return json.loads(r.read())
    except (OSError, ValueError):
        return None


@in_children
def test_a_second_server_on_the_same_folder_exits_with_code_4_and_leaves_the_first_ones_work_alone(tmp_path):
    from strata.api import db
    from strata.config import get_settings, override_settings
    from strata.core import single
    root = tmp_path / "data"
    root.mkdir()
    port, port2 = _free_port(), _free_port()
    log = open(tmp_path / "first.log", "w")
    first = subprocess.Popen([sys.executable, "-m", "strata.cli", "serve", "--port", str(port)], cwd=BACKEND, stdout=log,
                             stderr=subprocess.STDOUT, env=_server_env(root))
    old = get_settings().data_dir
    try:
        assert _until(lambda: first.poll() is not None or _health(port) is not None, 60.0, every=0.2)
        h = _health(port)
        assert h is not None, (first.poll(), (tmp_path / "first.log").read_text()[-1500:])
        assert h["pid"] == first.pid and h["desktop"] is False and h["standby"] is None
        assert isinstance(h["started"], str) and h["started"].endswith("Z") and "T" in h["started"]
        assert single.holder(root)["pid"] == first.pid
        # a job the first server is in the middle of
        override_settings(data_dir=root)
        rid = db.create_run("backtest", "v12.1 probe", {})
        db.update_run(rid, status="running")
        t0 = time.monotonic()
        second = subprocess.run([sys.executable, "-m", "strata.cli", "serve", "--port", str(port2)], cwd=BACKEND, capture_output=True,
                                text=True, timeout=60, env=_server_env(root))
        took = time.monotonic() - t0
        assert second.returncode == 4, (second.returncode, second.stderr[-1500:])
        assert "NOT STARTED." in second.stderr and f"process {first.pid}" in second.stderr
        assert took < 20.0, f"the refusal took {took:.1f}s"
        assert db.get_run(rid)["status"] == "running", "the second server never ran its start-up"
        assert _health(port2) is None
        assert (_health(port) or {}).get("pid") == first.pid, "the first one still answers"
        first.send_signal(signal.SIGTERM)
        # a clean stop: the application's shutdown ran to the end. uvicorn then raises the signal it caught again (since 0.29),
        # so the exit status is "ended by SIGTERM" rather than 0
        code = first.wait(30)
        text = (tmp_path / "first.log").read_text()
        assert code in (0, -signal.SIGTERM) and "Application shutdown complete." in text and "Traceback" not in text, (code, text[-1500:])
        assert single.holder(root) is None, "the lock is free once the first server has stopped"
    finally:
        override_settings(data_dir=old)
        _kill(first)
        log.close()


# ------------------------------------------------------------------ S4: the second layer, the server's own start-up
@in_children
def test_the_start_up_refuses_a_held_folder_before_it_marks_anything_interrupted(folder, monkeypatch, capsys):
    from fastapi.testclient import TestClient

    from strata.api import app as A
    from strata.api import db
    from strata.core import single
    marked = []
    monkeypatch.setattr(db, "mark_interrupted", lambda: marked.append(1) or 0)
    monkeypatch.setenv("STRATA_SERVE_PORT", "8345")
    jobs_before = A.jobs
    child = _holding_child(folder, port=8346)  # taken between the look in `strata serve` and the start-up
    try:
        with pytest.raises(Exception) as e:
            with TestClient(A.app):
                pass
        assert isinstance(e.value, single.Taken) or "already running" in str(e.value), repr(e.value)
        out = capsys.readouterr().out
        assert "[strata] NOT STARTED." in out and f"process {child.pid}" in out and "8346" in out
        assert marked == [], "the start-up never reached db.mark_interrupted"
        assert A.jobs is jobs_before, "no job manager was made"
        assert not (folder / "app.db").exists(), "the database was not even opened"
        assert single.holder(folder)["pid"] == child.pid
    finally:
        _kill(child)


# ------------------------------------------------------------------ S5: the interface, built or not
def test_a_server_started_by_the_application_says_the_interface_is_not_built_and_serves_it_once_it_is(tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from strata.api.app import mount_frontend
    dist = tmp_path / "frontend" / "dist"
    application = FastAPI()

    @application.get("/api/known")
    def known():
        return {"ok": True}

    assert mount_frontend(application, dist, always=True) is False, "the build did not exist when it was called"
    c = TestClient(application)
    for path in ("/", "/library", "/library/some-result"):
        r = c.get(path)
        assert r.status_code == 503 and 'data-testid="no-interface"' in r.text and r.headers["cache-control"] == "no-store", path
    r = c.get("/api/nope")
    assert r.status_code == 404 and r.headers["content-type"].startswith("application/json")
    assert c.get("/api/known").json() == {"ok": True}
    # the build appears: served by the same application, no restart
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><title>shell</title>")
    (dist / "assets" / "app.js").write_text("console.log(1)")
    for path in ("/", "/index.html", "/library", "/library/some-result"):
        r = c.get(path)
        assert r.status_code == 200 and "shell" in r.text and r.headers["cache-control"] == "no-cache", path
    r = c.get("/assets/app.js")
    assert r.status_code == 200 and r.text == "console.log(1)" and "no-cache" not in r.headers.get("cache-control", "")
    assert c.get("/api/nope").status_code == 404


def test_without_always_and_without_a_build_nothing_is_mounted(tmp_path):
    from fastapi import FastAPI

    from strata.api.app import mount_frontend
    application = FastAPI()
    before = len(application.routes)
    assert mount_frontend(application, tmp_path / "missing") is False
    assert len(application.routes) == before


# ------------------------------------------------------------------ S6: closing the server ends its jobs
@pytest.fixture()
def tmp_db(tmp_path):
    from strata.api import db
    from strata.config import get_settings, override_settings
    old = get_settings().data_dir
    override_settings(data_dir=tmp_path)
    db.init_db()
    yield tmp_path
    override_settings(data_dir=old)


def test_closing_the_server_cancels_queued_and_running_jobs_with_the_reason_and_keeps_finished_ones(tmp_db):
    from strata.api import db
    from strata.api.jobs import JobManager
    jm = JobManager(max_concurrent=0)  # the scheduler starts nothing by itself: the jobs below are placed by hand
    procs = []
    try:
        queued = db.create_run("backtest", "queued", {})
        jm.submit(queued, "backtest", {})
        placed = {}
        for name, status in (("running", "running"), ("finished", "done")):
            rid = db.create_run("backtest", name, {})
            db.update_run(rid, status=status, started_at=db.now())
            proc = jm.ctx.Process(target=time.sleep, args=(60,), daemon=False)  # a worker that does not look at its cancel event
            proc.start()
            procs.append(proc)
            with jm.lock:  # the way _scheduler records a worker it started
                jm.running[rid] = (proc, jm.ctx.Event(), time.time())
                jm.state[rid] = {"id": rid, "kind": "backtest", "status": status, "message": ""}
            placed[name] = (rid, proc)
        t0 = time.monotonic()
        assert jm.shutdown(grace=0.5) == 3
        assert time.monotonic() - t0 < 0.5 + 5.0
        for _rid, proc in placed.values():
            assert not proc.is_alive()
        q = db.get_run(queued)
        assert q["status"] == "cancelled" and q["message"] == WHY and not q["started_at"], "the queued job never started"
        r = db.get_run(placed["running"][0])
        assert r["status"] == "cancelled" and r["message"] == WHY
        assert db.get_run(placed["finished"][0])["status"] == "done", "a worker that wrote its own result keeps it"
        assert jm.state[queued]["status"] == "cancelled" and jm.state[placed["running"][0]]["message"] == WHY
        assert not jm.running and not jm.pending
        # nothing starts after the shutdown, even with room for it
        jm.max_concurrent = 2
        late = db.create_run("backtest", "late", {})
        jm.submit(late, "backtest", {})
        time.sleep(1.0)
        assert not jm.running and db.get_run(late)["status"] == "queued"
    finally:
        jm._stop = True
        jm._tick.set()
        for proc in procs:
            if proc.is_alive():
                proc.kill()
            proc.join(5)


# ------------------------------------------------------------------ S7: GET /api/desktop
@pytest.fixture()
def desk(tmp_db, monkeypatch):
    """A Mac outside a container unless a test says otherwise, whatever computer runs the tests: the platform checks read
    sys.platform and STRATA_IN_CONTAINER only (not /.dockerenv)."""
    from fastapi.testclient import TestClient

    from strata.api import app as A
    from strata.core import instance
    for name in ("STRATA_DESKTOP", "STRATA_IN_CONTAINER", "STRATA_COLLECTOR"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(instance, "in_container", lambda: bool(os.environ.get("STRATA_IN_CONTAINER")))
    monkeypatch.setattr(A, "jobs", None)
    return TestClient(A.app)  # no lifespan: the route needs none


def _closed(c) -> dict:
    r = c.get("/api/desktop")
    assert r.status_code == 200
    return r.json()["when_closed"]


def test_the_desktop_route_has_its_shape(desk):
    d = desk.get("/api/desktop").json()
    assert set(d) == {"desktop", "platform", "pid", "started", "when_closed", "activity", "code"}
    assert set(d["code"]) == {"started", "now", "changed", "sentence"}  # V13, macos-app-1
    assert d["desktop"] is False and d["platform"] == sys.platform and d["pid"] == os.getpid() and d["started"].endswith("Z")
    w = d["when_closed"]
    assert set(w) == {"value", "chosen", "options", "collector_enabled", "engine", "collecting", "ask", "applies"}
    assert w["applies"] is True, "a Mac outside a container"
    assert [o["value"] for o in w["options"]] == ["stop", "keep"] and all(o["label"] for o in w["options"])
    assert set(d["activity"]) == {"answers", "calculations", "collecting", "busy", "sentence"}


@pytest.mark.parametrize("raw, value, chosen", [("", "stop", False), ("stop", "stop", True), ("keep", "keep", True),
                                                ("sometimes", "stop", False), ("KEEP ", "keep", True)])
def test_the_choice_when_closed_is_stop_unless_keep_was_chosen(desk, raw, value, chosen):
    from strata.api.settings import set_setting
    set_setting("app.when_closed", raw)
    w = _closed(desk)
    assert w["value"] == value and w["chosen"] is chosen


def test_the_engine_sentence_follows_the_choice_only_in_a_copy_the_application_started(desk, monkeypatch):
    from strata.api.settings import set_setting
    outside = []
    for v in ("stop", "keep"):
        set_setting("app.when_closed", v)
        outside.append(_closed(desk)["engine"])
    assert outside[0] == outside[1] and "started outside the Mac application" in outside[0]
    monkeypatch.setenv("STRATA_DESKTOP", "1")
    said = {}
    for v in ("stop", "keep"):
        set_setting("app.when_closed", v)
        said[v] = _closed(desk)["engine"]
    assert said["stop"] != said["keep"] and "outside the Mac application" not in said["stop"] + said["keep"]
    assert "stops its engine" in said["stop"] and "in the background" in said["keep"]


def test_the_question_is_asked_only_by_the_application_with_the_collector_on_and_nothing_chosen(desk, monkeypatch):
    from strata.api.settings import set_setting
    set_setting("app.when_closed", "")
    assert _closed(desk)["ask"] is None, "not the application, collector off"
    monkeypatch.setenv("STRATA_DESKTOP", "1")
    assert _closed(desk)["ask"] is None, "the collector is off"
    set_setting("collector.config", {"enabled": True})
    ask = _closed(desk)["ask"]
    assert ask is not None and set(ask) == {"title", "text", "keep", "stop"} and all(ask.values())
    set_setting("app.when_closed", "keep")
    assert _closed(desk)["ask"] is None, "already chosen"
    set_setting("app.when_closed", "nonsense")
    assert _closed(desk)["ask"] is not None, "a value that is not a choice is nothing chosen"
    monkeypatch.delenv("STRATA_DESKTOP")
    assert _closed(desk)["ask"] is None, "a copy started from a terminal does not ask"


def test_the_collecting_sentence_says_whether_the_collector_is_on_with_what_a_missed_session_costs(desk):
    from strata.api.settings import set_setting
    from strata.collector import service
    w = _closed(desk)
    assert w["collector_enabled"] is False and "switched off" in w["collecting"]
    set_setting("collector.config", {"enabled": True})
    w = _closed(desk)
    note = service.offline_note()
    assert note in (service.OFFLINE_KEEPS, service.OFFLINE_LOSES)
    assert w["collector_enabled"] is True and "switched on" in w["collecting"] and w["collecting"].endswith(note)


def _fake_jobs(entries: list[dict]):
    from strata.api.jobs import JobManager
    jm = JobManager.__new__(JobManager)  # no threads, no processes: only what activity() reads
    jm.lock = threading.Lock()
    jm.state = {str(i): {"id": str(i), **e} for i, e in enumerate(entries)}
    return jm


def test_activity_counts_what_would_be_cut_short_in_plain_words(desk, monkeypatch):
    from strata.ai import claude_code
    from strata.api import app as A
    monkeypatch.setattr(claude_code, "running_count", lambda: 0)
    a = desk.get("/api/desktop").json()["activity"]
    assert a == {"answers": 0, "calculations": 0, "collecting": False, "busy": False, "sentence": ""}
    monkeypatch.setattr(A, "jobs", _fake_jobs([{"kind": "backtest", "status": "running"}, {"kind": "backtest", "status": "done"}]))
    a = desk.get("/api/desktop").json()["activity"]
    assert a["busy"] is True and a["calculations"] == 1
    assert a["sentence"] == "1 calculation is still running. Stopping Strata now ends it."
    monkeypatch.setattr(claude_code, "running_count", lambda: 2)
    monkeypatch.setattr(A, "jobs", _fake_jobs([{"kind": "backtest", "status": "running"}, {"kind": "optimize", "status": "queued"},
                                               {"kind": "collector", "status": "running"}, {"kind": "backtest", "status": "error"}]))
    a = desk.get("/api/desktop").json()["activity"]
    assert a["answers"] == 2 and a["calculations"] == 2 and a["collecting"] is True and a["busy"] is True
    s = a["sentence"]
    assert s.startswith("2 questions are still being answered") and "2 calculations are still running" in s
    assert "historical data is being collected" in s and s.endswith("Stopping Strata now ends them.")
    monkeypatch.setattr(claude_code, "running_count", lambda: 1)
    monkeypatch.setattr(A, "jobs", None)
    a = desk.get("/api/desktop").json()["activity"]
    assert a["sentence"] == "1 question is still being answered. Stopping Strata now ends it."


# ------------------------------------------------------------------ S8: the log of a server the application started
def test_a_server_started_outside_the_application_logs_as_before(monkeypatch):
    from strata.cli import serve_log_config
    monkeypatch.delenv("STRATA_DESKTOP", raising=False)
    assert serve_log_config() is None


def test_the_applications_server_log_carries_the_time_and_leaves_out_its_health_questions(monkeypatch):
    from strata.cli import NoHealthLines, serve_log_config
    monkeypatch.setenv("STRATA_DESKTOP", "1")
    cfg = serve_log_config()
    assert cfg["formatters"] and all(f["fmt"].startswith("%(asctime)s ") for f in cfg["formatters"].values())
    assert cfg["handlers"]["access"]["filters"] == ["no_health"] and cfg["filters"]["no_health"]["()"] == "strata.cli.NoHealthLines"

    def line(path: str, status: int) -> logging.LogRecord:
        return logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d',
                                 ("127.0.0.1:50000", "GET", path, "1.1", status), None)
    f = NoHealthLines()
    assert f.filter(line("/api/health", 200)) is False
    assert f.filter(line("/api/health?from=app", 200)) is False
    assert f.filter(line("/api/health", 500)) is True
    assert f.filter(line("/api/desktop", 200)) is True
    assert f.filter(logging.LogRecord("x", logging.INFO, __file__, 1, "plain message", None, None)) is True
    names = ("uvicorn", "uvicorn.error", "uvicorn.access")
    saved = {n: (list(logging.getLogger(n).handlers), logging.getLogger(n).level, logging.getLogger(n).propagate) for n in names}
    try:
        logging.config.dictConfig(cfg)
        access = logging.getLogger("uvicorn.access")
        assert any(any(isinstance(x, NoHealthLines) for x in h.filters) for h in access.handlers)
    finally:
        for n, (handlers, level, propagate) in saved.items():
            lg = logging.getLogger(n)
            lg.handlers[:] = handlers
            lg.setLevel(level)
            lg.propagate = propagate


# ------------------------------------------------------------------ S9: health on standby
def test_health_keeps_answering_with_pid_and_start_time_while_on_standby(folder, monkeypatch):
    from fastapi.testclient import TestClient

    from strata.api import app as A
    from strata.core import instance, single
    from tests.test_v6_instance import Foreign
    monkeypatch.setattr(instance, "HEARTBEAT", 0.15)
    monkeypatch.setattr(instance, "TTL", 1.5)
    monkeypatch.setattr(instance, "RELEASED_TTL", 0.4)
    monkeypatch.setattr(instance, "DEFAULT_WAIT", 0.0)
    monkeypatch.setattr(instance, "RECHECK", 0.05)
    monkeypatch.setattr(instance, "CLAIM_MARGIN", 0.15)
    monkeypatch.delenv("STRATA_DESKTOP", raising=False)
    other = Foreign(folder).start()
    try:
        with TestClient(A.app) as c:
            h = c.get("/api/health").json()
            assert h["ok"] and h["standby"] and h["standby"]["holder"]["where"] == "a Docker container"
            assert h["pid"] == os.getpid() and h["started"] == A.STARTED and h["desktop"] is False
            assert single.holder(folder)["pid"] == os.getpid(), "the server lock is taken even while the lease is not"
        assert single.holder(folder) is None, "and given back when the server stops"
    finally:
        other.halt()
        A.standby = False


# ------------------------------------------------------------------ S10: /api/desktop on a server that is not the Mac application's
MAC_WORDS = ("Mac application", "the choice below", "terminal", "Quitting Strata", "the Mac")


@pytest.mark.parametrize("where", ["linux", "container", "windows"])
def test_off_a_mac_desktop_the_choice_does_not_apply_and_no_sentence_speaks_of_the_mac_application(desk, monkeypatch, where):
    from strata.api.settings import set_setting
    if where == "container":
        monkeypatch.setenv("STRATA_IN_CONTAINER", "1")
    else:
        monkeypatch.setattr(sys, "platform", "linux" if where == "linux" else "win32")
    monkeypatch.setenv("STRATA_DESKTOP", "1")  # even a copy that says it was started by the application: there is none here
    set_setting("collector.config", {"enabled": True})
    for collector in ("1", "0"):
        monkeypatch.setenv("STRATA_COLLECTOR", collector)
        w = _closed(desk)
        assert w["applies"] is False and w["ask"] is None
        said = w["engine"] + " " + w["collecting"]
        assert not [x for x in MAC_WORDS if x.lower() in said.lower()], said
        assert w["engine"].startswith("This copy of Strata runs as a server")
        if collector == "1":
            assert "while that server is running" in w["engine"] and "inside this server" in w["collecting"]
        else:
            assert "strata collect --daemon" in w["engine"] and "does not run inside this server" in w["collecting"]
            assert "runs inside" not in said


def test_on_a_mac_the_choice_applies_and_the_sentences_name_the_application_or_the_terminal(desk, monkeypatch):
    from strata.api.settings import set_setting
    set_setting("collector.config", {"enabled": True})
    w = _closed(desk)  # a Mac terminal
    assert w["applies"] is True and "from a terminal" in w["engine"] and "The choice below" in w["engine"]
    assert "runs inside Strata's engine" in w["collecting"]
    monkeypatch.setenv("STRATA_DESKTOP", "1")  # the Mac application
    w = _closed(desk)
    assert w["applies"] is True and "Quitting Strata" in w["engine"] and w["ask"] is not None


def test_on_a_mac_with_a_separate_collector_no_sentence_says_it_runs_inside_the_engine(desk, monkeypatch):
    from strata.api.settings import set_setting
    set_setting("collector.config", {"enabled": True})
    monkeypatch.setenv("STRATA_COLLECTOR", "0")
    for desktop in ("", "1"):
        monkeypatch.setenv("STRATA_DESKTOP", desktop)
        set_setting("app.when_closed", "keep" if desktop else "")
        w = _closed(desk)
        said = w["engine"] + " " + w["collecting"]
        assert w["applies"] is True and "runs inside" not in said and "keeps its schedule" not in said
        assert "strata collect --daemon" in w["collecting"]
        assert w["ask"] is None, "quitting does not touch a collector that runs elsewhere"


# ------------------------------------------------------------------ S11: the lock file must be an ordinary file
def _serve(monkeypatch, argv: list[str]) -> list[dict]:
    """Run `strata serve` up to uvicorn.run, which is replaced by a recorder; returns what it was called with."""
    import uvicorn

    from strata import cli
    calls: list[dict] = []
    monkeypatch.setattr(uvicorn, "run", lambda *args, **kw: calls.append({"args": args, "kw": kw, "env": dict(os.environ)}))
    for name in ("STRATA_PUBLIC_URL", "STRATA_SERVE_PORT", "STRATA_SERVE_HOST", "STRATA_RELOAD", "STRATA_DATA_DIR"):
        monkeypatch.setenv(name, "placeholder")  # restored after the test, whatever cmd_serve sets
        monkeypatch.delenv(name)
    cli.main(argv)
    return calls


@pytest.mark.parametrize("kind", ["link", "folder"])
def test_a_lock_name_that_is_a_link_or_a_folder_is_never_written_through_and_the_server_does_not_start(folder, monkeypatch, capsys, kind):
    from fastapi.testclient import TestClient

    from strata.api import app as A
    from strata.config import get_settings, override_settings
    from strata.core import single
    target = folder.parent / f"{folder.name}-target.txt"
    target.write_text("the owner's file")
    if kind == "link":
        (folder / single.FILE).symlink_to(target)
    else:
        (folder / single.FILE).mkdir()
    with pytest.raises(single.NotOrdinary) as e:
        single.acquire(folder, port=8123)
    assert isinstance(e.value, single.Taken) and "server.lock is not an ordinary file" in str(e.value) and "remove it" in str(e.value)
    assert target.read_text() == "the owner's file", "nothing was truncated or written through the link"
    assert single.holder(folder) is None, "a link is no holder that can be read"
    with pytest.raises(single.NotOrdinary):
        single.check(folder)
    # `strata serve`: its NOT STARTED line and its exit code, before uvicorn
    with pytest.raises(SystemExit) as ex:
        _serve(monkeypatch, ["--data-dir", str(folder), "serve", "--port", "1"])
    assert ex.value.code == 4
    err = capsys.readouterr().err
    assert err.startswith("NOT STARTED. ") and "is not an ordinary file" in err
    # the start-up refuses it the same way
    override_settings(data_dir=folder)
    jobs_before = A.jobs
    with pytest.raises(Exception):
        with TestClient(A.app):
            pass
    out = capsys.readouterr().out
    assert "[strata] NOT STARTED." in out and "is not an ordinary file" in out and A.jobs is jobs_before
    assert target.read_text() == "the owner's file" and get_settings().data_dir == folder


# ------------------------------------------------------------------ S12: a file system that cannot lock, a system without flock
def test_a_file_system_that_cannot_lock_runs_without_the_guard_and_says_so(folder, monkeypatch, capsys):
    import errno
    import fcntl

    from strata.core import single

    def no_locks(fd, op):
        raise OSError(errno.ENOLCK, "No locks available")
    monkeypatch.setattr(fcntl, "flock", no_locks)
    assert single.acquire(folder, port=8123) is False
    assert capsys.readouterr().out.strip() == single.CANNOT_LOCK
    assert (folder / single.FILE).read_text() == "", "nothing was written: no holder is described"
    assert single.holder(folder) is None, "the check cannot be made: nobody is reported"
    single.release(folder)  # nothing was taken: nothing to release


def test_only_a_lock_held_elsewhere_counts_as_taken(folder, monkeypatch):
    import errno
    import fcntl

    from strata.core import single
    monkeypatch.setattr(single, "TRY_SECONDS", 0.0)

    def busy(fd, op):
        raise OSError(errno.EWOULDBLOCK, "Resource temporarily unavailable")
    monkeypatch.setattr(fcntl, "flock", busy)
    with pytest.raises(single.Taken):
        single.acquire(folder)
    assert single.holder(folder) == {}


def test_without_fcntl_the_guard_is_off_and_nothing_fails(folder, monkeypatch):
    from strata.core import single
    (folder / single.FILE).write_text(json.dumps({"pid": 1}))
    monkeypatch.setitem(sys.modules, "fcntl", None)  # `import fcntl` raises ImportError, as on Windows
    assert single.enabled() is False
    assert single.acquire(folder) is False
    assert single.holder(folder) is None
    assert single._flock(0, exclusive=True) is None


# ------------------------------------------------------------------ S13: a job's worker and the processes it started
def _worker_with_a_child(pid_file: str) -> None:
    """A job worker that starts a process of its own (as a ProcessPoolExecutor does) and looks at no cancel event."""
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    Path(pid_file).write_text(str(child.pid))
    time.sleep(60)


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    try:  # Linux, also where there is no ps: "pid (name) state ..."
        with open(f"/proc/{pid}/stat") as f:
            return f.read().rsplit(")", 1)[1].split()[0] != "Z"
    except (OSError, IndexError):
        pass
    out = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True).stdout.strip()
    return bool(out) and not out.startswith("Z")


def test_closing_the_server_ends_a_workers_own_child_processes_too(tmp_db):
    from strata.api import db
    from strata.api.jobs import JobManager
    jm = JobManager(max_concurrent=0)
    pid_file = tmp_db / "child.pid"
    proc = jm.ctx.Process(target=_worker_with_a_child, args=(str(pid_file),), daemon=False)
    child = None
    try:
        rid = db.create_run("backtest", "with a child", {})
        db.update_run(rid, status="running", started_at=db.now())
        proc.start()
        with jm.lock:
            jm.running[rid] = (proc, jm.ctx.Event(), time.time())
            jm.state[rid] = {"id": rid, "kind": "backtest", "status": "running", "message": ""}
        assert _until(lambda: pid_file.exists() and pid_file.read_text().strip().isdigit(), 60.0)
        child = int(pid_file.read_text())
        assert _alive(child)
        assert jm.shutdown(grace=0.5) == 1
        assert _until(lambda: not proc.is_alive() and not _alive(child), 15.0), "neither the worker nor its child outlives the server"
        assert db.get_run(rid)["status"] == "cancelled"
    finally:
        jm._stop = True
        jm._tick.set()
        if proc.is_alive():
            proc.kill()
        proc.join(5)
        if child and _alive(child):
            os.kill(child, signal.SIGKILL)


def test_cancelling_a_job_ends_its_workers_own_child_processes_too(tmp_db, monkeypatch):
    from strata.api import db, jobs
    from strata.api.jobs import JobManager
    monkeypatch.setattr(jobs, "CANCEL_WAIT", 0.5)
    jm = JobManager(max_concurrent=0)
    pid_file = tmp_db / "child.pid"
    proc = jm.ctx.Process(target=_worker_with_a_child, args=(str(pid_file),), daemon=False)
    child = None
    try:
        rid = db.create_run("backtest", "with a child", {})
        db.update_run(rid, status="running", started_at=db.now())
        proc.start()
        with jm.lock:
            jm.running[rid] = (proc, jm.ctx.Event(), time.time())
            jm.state[rid] = {"id": rid, "kind": "backtest", "status": "running", "message": ""}
        assert _until(lambda: pid_file.exists() and pid_file.read_text().strip().isdigit(), 60.0)
        child = int(pid_file.read_text())
        assert _alive(child)
        assert jm.cancel(rid) is True
        assert _until(lambda: not proc.is_alive() and not _alive(child), 15.0), "neither the worker nor its child outlives the cancel"
        assert _until(lambda: (db.get_run(rid) or {}).get("status") == "cancelled", 5.0)
        assert db.get_run(rid)["message"] == "terminated" and jm.state[rid]["status"] == "cancelled"
    finally:
        jm._stop = True
        jm._tick.set()
        if proc.is_alive():
            proc.kill()
        proc.join(5)
        if child and _alive(child):
            os.kill(child, signal.SIGKILL)


def _ended_at_once():
    pass


def test_the_end_of_a_run_that_is_being_cancelled_is_recorded_by_the_cancel_not_by_the_scheduler(tmp_db):
    """A worker that is gone while its cancelling is under way: the scheduler takes it off its list and leaves the status
    to cancel(). (Both used to write it, and a cancelled run could end up recorded as an error.) One that is gone with no
    cancel under way is still recorded as an error."""
    from strata.api import db
    from strata.api.jobs import JobManager
    jm = JobManager(max_concurrent=0)
    try:
        rids = []
        for name in ("being cancelled", "gone by itself"):
            rid = db.create_run("backtest", name, {})
            db.update_run(rid, status="running", started_at=db.now())
            proc = jm.ctx.Process(target=_ended_at_once, daemon=False)
            proc.start()
            proc.join(60)
            assert not proc.is_alive()
            with jm.lock:
                if name == "being cancelled":
                    jm.cancelling.add(rid)
                jm.running[rid] = (proc, jm.ctx.Event(), time.time())
                jm.state[rid] = {"id": rid, "kind": "backtest", "status": "running", "message": ""}
            rids.append(rid)
        assert _until(lambda: not jm.running, 10.0), "the scheduler takes both off its list"
        assert _until(lambda: db.get_run(rids[1])["status"] == "error", 5.0)
        assert db.get_run(rids[0])["status"] == "running" and jm.state[rids[0]]["status"] == "running"
    finally:
        jm._stop = True
        jm._tick.set()


def _ends_when_told(ready, ev) -> None:
    ready.set()
    ev.wait(60)


def test_a_cancelled_worker_that_ends_without_a_word_is_recorded_as_cancelled(tmp_db, monkeypatch):
    """The worker ends during the wait a cancel gives it, without reporting: the run is cancelled, not an error. (The
    worker lives until it is told, so the scheduler cannot take it off its list before the cancel is asked for.)"""
    from strata.api import db, jobs
    from strata.api.jobs import JobManager
    monkeypatch.setattr(jobs, "CANCEL_WAIT", 20.0)
    jm = JobManager(max_concurrent=0)
    try:
        rid = db.create_run("backtest", "ends without a word", {})
        db.update_run(rid, status="running", started_at=db.now())
        ready, ev = jm.ctx.Event(), jm.ctx.Event()
        proc = jm.ctx.Process(target=_ends_when_told, args=(ready, ev), daemon=False)
        proc.start()
        assert ready.wait(60), "the worker did not start"
        with jm.lock:
            jm.running[rid] = (proc, ev, time.time())
            jm.state[rid] = {"id": rid, "kind": "backtest", "status": "running", "message": ""}
        time.sleep(0.5)  # two rounds of the scheduler: a living worker is left where it is
        assert rid in jm.running and jm.cancel(rid) is True
        assert _until(lambda: db.get_run(rid)["status"] == "cancelled" and rid not in jm.cancelling, 30.0)
        assert proc.exitcode == 0, "it was to end by itself, not to be ended"
        time.sleep(0.5)  # two more rounds: the scheduler adds nothing
        assert rid not in jm.running
        assert db.get_run(rid)["status"] == "cancelled" and not db.get_run(rid).get("error") and jm.state[rid]["status"] == "cancelled"
    finally:
        ev.set()
        jm._stop = True
        jm._tick.set()


def test_a_cancelled_worker_that_recorded_its_end_but_whose_last_word_was_lost_is_not_left_running_here(tmp_db, monkeypatch):
    """The worker wrote its own end into the record and ended; what it sent to the server about it never arrived. The
    scheduler leaves a run that is being cancelled alone, so the cancel itself puts the server's own picture right:
    otherwise the run would count as active (and Quit would ask about it) until the server is started again. No scheduler
    runs in this test, so nothing else can put it right."""
    from strata.api import db, jobs
    from strata.api.jobs import JobManager
    monkeypatch.setattr(jobs, "CANCEL_WAIT", 5.0)
    monkeypatch.setattr(JobManager, "_scheduler", lambda self: None)
    jm = JobManager(max_concurrent=0)
    try:
        rid = db.create_run("backtest", "recorded its end, said nothing", {})
        db.update_run(rid, status="running", started_at=db.now())
        proc = jm.ctx.Process(target=_ended_at_once, daemon=False)
        proc.start()
        proc.join(60)
        assert proc.exitcode == 0
        with jm.lock:
            jm.running[rid] = (proc, jm.ctx.Event(), time.time())
            jm.state[rid] = {"id": rid, "kind": "backtest", "status": "running", "message": "working"}
        db.update_run(rid, status="cancelled", finished_at=db.now(), message="cancelled by the user")
        assert jm.cancel(rid) is True
        assert _until(lambda: jm.state[rid]["status"] == "cancelled" and rid not in jm.cancelling, 10.0)
        assert jm.state[rid]["message"] == "cancelled by the user" and not jm.active()
        assert db.get_run(rid)["message"] == "cancelled by the user"   # the record is the worker's own, untouched
    finally:
        jm._stop = True
        jm._tick.set()


def test_a_cancel_that_cannot_reach_the_record_does_not_leave_the_run_counted_as_running(tmp_db, monkeypatch):
    """The record cannot be read when the cancel wants to write the end (a database that is busy): the scheduler has left
    the run to the cancel, so the cancel at least puts this server's own picture right, and lets go of the run."""
    from strata.api import db, jobs
    from strata.api.jobs import JobManager
    monkeypatch.setattr(jobs, "CANCEL_WAIT", 5.0)
    monkeypatch.setattr(JobManager, "_scheduler", lambda self: None)
    jm = JobManager(max_concurrent=0)
    try:
        rid = db.create_run("backtest", "the record cannot be read", {})
        db.update_run(rid, status="running", started_at=db.now())
        proc = jm.ctx.Process(target=_ended_at_once, daemon=False)
        proc.start()
        proc.join(60)
        with jm.lock:
            jm.running[rid] = (proc, jm.ctx.Event(), time.time())
            jm.state[rid] = {"id": rid, "kind": "backtest", "status": "running", "message": "working"}

        def busy(_rid):
            raise RuntimeError("database is locked")

        monkeypatch.setattr(db, "get_run", busy)
        assert jm.cancel(rid) is True
        assert _until(lambda: rid not in jm.cancelling, 10.0)
        assert jm.state[rid]["status"] == "cancelled" and not jm.active()
    finally:
        jm._stop = True
        jm._tick.set()


def test_a_process_that_has_ended_and_was_not_collected_counts_as_gone(tmp_path):
    from strata.api.jobs import _alive
    me = os.getpid()
    for state, alive in (("Z", False), ("S", True), ("R", True)):
        d = tmp_path / state / str(me)
        d.mkdir(parents=True)
        (d / "stat").write_text(f"{me} (python (x) y) {state} 1 {me} {me} 0 -1 4194304\n")
        assert _alive(me, str(tmp_path / state)) is alive
    assert _alive(me, str(tmp_path / "nothing here")) is True   # no /proc (a Mac): the signal alone decides


def test_the_processes_a_worker_started_are_read_from_proc_where_there_is_no_ps(tmp_path):
    from strata.api.jobs import _proc_descendants
    proc = tmp_path / "proc"
    for pid, ppid, name in ((10, 1, "python"), (11, 10, "python (pool)"), (12, 11, "a) b"), (13, 1, "other"), (14, 12, "x")):
        (proc / str(pid)).mkdir(parents=True)
        (proc / str(pid) / "stat").write_text(f"{pid} ({name}) S {ppid} {pid} {pid} 0 -1\n")
    (proc / "self").mkdir()
    (proc / "15").mkdir()  # a process that ended while /proc was read
    assert sorted(_proc_descendants(10, str(proc))) == [11, 12, 14]
    assert _proc_descendants(13, str(proc)) == []
    assert _proc_descendants(10, str(tmp_path / "none")) == []


# ------------------------------------------------------------------ S14: `strata serve --reload`
@pytest.mark.parametrize("reload, expected", [("1", []), (None, [1])])
def test_closing_a_reload_worker_leaves_running_jobs_alone_and_any_other_server_ends_them(folder, monkeypatch, reload, expected):
    """One start and stop per test: a second start in the same test would find the lease it just gave back and wait."""
    from fastapi.testclient import TestClient

    from strata.api import app as A
    monkeypatch.setenv("STRATA_COLLECTOR", "0")
    monkeypatch.setattr(A, "jobs", A.jobs)  # restored after the test
    monkeypatch.setattr(A, "standby", A.standby)
    if reload:
        monkeypatch.setenv("STRATA_RELOAD", reload)
    else:
        monkeypatch.delenv("STRATA_RELOAD", raising=False)
    before = A.jobs
    called: list[int] = []
    with TestClient(A.app):
        jm = A.jobs
        assert jm is not None and jm is not before and A.standby is False, "the start-up ran to the end"
        monkeypatch.setattr(jm, "shutdown", lambda grace=3.0: called.append(1) or 0)
    jm._stop = True
    jm._tick.set()
    assert called == expected


def test_serve_with_reload_tells_the_worker_its_folder_and_that_it_is_a_reload_worker(folder, monkeypatch):
    calls = _serve(monkeypatch, ["--data-dir", str(folder), "serve", "--port", "1", "--reload"])
    assert len(calls) == 1 and calls[0]["kw"]["reload"] is True
    env = calls[0]["env"]
    assert env["STRATA_RELOAD"] == "1" and env["STRATA_DATA_DIR"] == str(folder.resolve())
    assert Path(env["STRATA_DATA_DIR"]).is_absolute()


def test_serve_without_reload_or_without_data_dir_changes_no_folder_in_the_environment(folder, monkeypatch):
    calls = _serve(monkeypatch, ["--data-dir", str(folder), "serve", "--port", "1"])
    assert "STRATA_RELOAD" not in calls[0]["env"] and "STRATA_DATA_DIR" not in calls[0]["env"]
    calls = _serve(monkeypatch, ["serve", "--port", "1", "--reload"])
    assert calls[0]["env"]["STRATA_RELOAD"] == "1" and "STRATA_DATA_DIR" not in calls[0]["env"]
