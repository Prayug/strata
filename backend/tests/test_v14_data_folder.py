"""V14: the data folder. It goes away while Strata runs (its disk is disconnected, or it is moved), or another computer holds it.

While it is away nothing may be made in its place: a later start would open that as an empty library, as if the research were
gone. Every request answers with one sentence that names the folder, and Strata goes on by itself when it is back.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from tests.test_v121_server import _until, folder  # noqa: F401  (a throw-away folder with the lease and the server lock on)

BACKEND = Path(__file__).resolve().parents[1]
GONE = "is not there any more"


@pytest.fixture
def library(folder, monkeypatch):  # noqa: F811
    """A data folder of its own inside the test's folder, so that it can be moved away."""
    from strata.config import override_settings
    from strata.core import instance
    root = (folder / "disk" / "strata-data").resolve()
    root.mkdir(parents=True)
    override_settings(data_dir=root)
    monkeypatch.setattr(instance, "LOOK", 0.05)
    return root


@pytest.fixture
def server(library):
    from fastapi.testclient import TestClient
    from strata.api.app import app
    with TestClient(app) as client:
        assert client.get("/api/health").json()["standby"] is None
        yield client


ROUTES = [("GET", "/api/backtests"), ("GET", "/api/library"), ("GET", "/api/data/readiness"), ("GET", "/api/desktop"), ("GET", "/api/data/coverage"), ("GET", "/api/collector"), ("GET", "/api/settings")]


def _makers(root: Path):
    """What makes folders or files below the data folder on its own, by name."""
    from strata.api import db
    from strata.core import instance
    from strata.data.providers import bench, databento
    from strata.data.providers import sources as S
    from strata.data.store import MarketStore
    return {"the database": db.connect, "the database's tables": db.init_db, "the market files": MarketStore, "a source's cache": lambda: S.get_source("cboe"),
            "a saved check": lambda: bench._save("x", {}), "a saved report": lambda: databento._finish({"status": "blocked", "stages": [], "unverified": "x", "run_at": "2026-01-01T00:00:00+00:00"}, True),
            "a folder": lambda: (root / "a" / "b").mkdir(parents=True), "a file": lambda: (root / "x.json").write_text("{}"),
            "the lease": lambda: (instance._write(instance._state(root), None))}


@pytest.mark.parametrize("what", ["the folder is not there", "an empty folder is in its place"])
def test_a_folder_that_goes_away_is_named_and_nothing_is_made_in_its_place(server, library, what):
    from strata.core import instance
    makers = _makers(library)
    server.get("/api/backtests").raise_for_status()
    away, empty = library.parent / "moved", library.parent / "empty"
    empty.mkdir()
    library.rename(away)
    if what.startswith("an empty"):  # a mount point stays when its disk goes
        empty.rename(library)
    for method, path in ROUTES:
        r = server.request(method, path)
        assert r.status_code == 503 and str(library) in r.json()["detail"] and GONE in r.json()["detail"], (path, r.status_code, r.text[:200])
        assert r.json()["detail"].count(". ") == 0 and r.json()["detail"].endswith("Strata continues by itself."), "one sentence"
    health = server.get("/api/health").json()
    assert health["ok"] is True and health["standby"]["gone"] is True and GONE in health["standby"]["message"]
    for name, make in makers.items():
        with pytest.raises(instance.Gone, match=GONE):
            make()
            pytest.fail(f"{name} was made")
    time.sleep(0.5)  # the threads that keep the lease and look for the folder have had their turns
    assert list(library.rglob("*")) == [] and library.exists() == what.startswith("an empty")
    if library.exists():
        library.rmdir()
    away.rename(library)
    assert _until(lambda: server.get("/api/backtests").status_code == 200, 10), "it goes on by itself"
    assert server.get("/api/health").json()["standby"] is None
    assert not (library / "a").exists() and (library / "app.db").is_file()


def test_what_is_stored_is_the_same_afterwards_and_new_work_is_stored(server, library):
    from strata.api import db
    before = db.create_run("backtest", "made before", {})
    away = library.parent / "moved"
    library.rename(away)
    assert server.get("/api/backtests").status_code == 503
    away.rename(library)
    assert _until(lambda: server.get("/api/backtests").status_code == 200, 10)
    after = db.create_run("backtest", "made after", {})
    assert {db.get_run(before)["name"], db.get_run(after)["name"]} == {"made before", "made after"}


@pytest.mark.parametrize("ended", ["without a word", "after it had recorded its end"])
def test_work_that_ended_while_the_folder_was_away_is_not_shown_as_running_for_ever(server, library, ended):
    """A worker that finds its folder gone cannot record how it ended, and nor can the server then."""
    from strata.api import app as A
    from strata.api import db
    rid = db.create_run("backtest", "a long one", {})
    A.jobs.state[rid] = {"id": rid, "kind": "backtest", "status": "running", "progress": 0.4, "message": "session 40"}  # as left by a worker that has gone
    db.update_run(rid, status="running")
    waiting = db.create_run("backtest", "the next one", {})
    if ended.startswith("after"):
        db.update_run(rid, status="done", message="complete")
    with A.jobs.lock:
        A.jobs.cancelling.add(waiting)  # still looked after by this server: not touched
        A.jobs.state[waiting] = {"id": waiting, "kind": "backtest", "status": "running"}
    db.update_run(waiting, status="running")
    away = library.parent / "moved"
    library.rename(away)
    assert server.get("/api/backtests").status_code == 503
    away.rename(library)
    assert _until(lambda: server.get("/api/backtests").status_code == 200, 10)
    row = db.get_run(rid)
    if ended.startswith("after"):
        assert row["status"] == "done" and A.jobs.state[rid]["status"] == "done"
    else:
        assert row["status"] == "cancelled" and row["message"] == "Strata's data folder went away while this was running. Run it again." and A.jobs.state[rid]["status"] == "cancelled"
    assert db.get_run(waiting)["status"] == "running"
    A.jobs.state.clear()


def _child(code: str, env: dict) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=120)


def test_a_process_the_server_starts_makes_nothing_either(server, library):
    """Workers are new processes: they start at any time, also while the folder is away."""
    env = {**os.environ, "STRATA_DATA_DIR": str(library)}
    code = "from strata.data.store import MarketStore; MarketStore(); print('made')"
    assert "made" in _child(code, env).stdout
    away = library.parent / "moved"
    library.rename(away)
    r = _child(code, env)
    assert r.returncode != 0 and GONE in r.stderr and "made" not in r.stdout and not library.exists()
    away.rename(library)
    assert "made" in _child(code, env).stdout


def _lines(p: subprocess.Popen) -> list[str]:
    """What the process prints, line by line, as it comes."""
    lines: list[str] = []
    threading.Thread(target=lambda: [lines.append(x) for x in p.stdout], daemon=True).start()
    return lines


def test_the_collector_that_runs_on_its_own_waits_for_the_folder(library):
    from strata.api import db
    db.init_db()
    code = ("import sys, time\nreal = time.sleep\ntime.sleep = lambda s: real(min(s, 0.05))\nfrom strata.core import instance\ninstance.LOOK = 0.05\n"
            "from strata.collector import service\nservice.run_once = None  # this test collects nothing: the collector is off, and there is nothing to start\n"
            "from strata import cli\ncli.main(['collect', '--daemon'])\n")
    env = {**os.environ, "STRATA_DATA_DIR": str(library), "STRATA_OFFLINE": "0"}
    p = subprocess.Popen([sys.executable, "-u", "-c", code], cwd=BACKEND, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    beat, said = library / "collector.heartbeat", _lines(p)
    try:
        assert _until(lambda: beat.is_file() and "until it is enabled" in "".join(said), 60), said
        away = library.parent / "moved"
        library.rename(away)
        assert _until(lambda: GONE in "".join(said), 20), said
        time.sleep(0.3)
        assert not library.exists() and p.poll() is None
        before = (away / "collector.heartbeat").read_text()
        away.rename(library)
        assert _until(lambda: beat.read_text() not in ("", before), 20), "it goes on by itself"
        assert "".join(said).count(GONE) == 1, "said once, not every few seconds"
    finally:
        p.kill()
        p.wait()


def test_the_assistants_tool_server_makes_nothing_either(library):
    from tests import v11_fixture as F
    F.build(library)
    code = ("import sys, os\nfrom pathlib import Path\nfrom strata import mcp_server as M\n"
            "async def serve(toolkit):\n    root = Path(os.environ['STRATA_DATA_DIR'])\n    root.rename(root.parent / 'moved')\n"
            "    toolkit.results.save('0' * 12, {}, {})\n"
            "M.serve = serve\nM.main([])\n")
    r = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env={**os.environ, "STRATA_DATA_DIR": str(library)}, capture_output=True, text=True, timeout=120)
    assert r.returncode != 0 and GONE in r.stderr and not library.exists(), r.stdout + r.stderr[-600:]


def test_without_a_running_server_a_new_folder_can_be_made(library):
    """Only a folder that was opened is missed: a first start makes one."""
    from strata.api import db
    shutil.rmtree(library)
    db.init_db()
    assert (library / "app.db").is_file()


def test_when_the_server_stops_while_the_folder_is_away_nothing_is_made_and_it_ends_quietly(library):
    from fastapi.testclient import TestClient
    from strata.api.app import app
    away = library.parent / "moved"
    with TestClient(app) as client:
        library.rename(away)
        assert client.get("/api/backtests").status_code == 503
    assert not library.exists()
    assert not [t for t in threading.enumerate() if t.name == "strata-data-folder" and t.is_alive() and _still(t)]


def _still(t: threading.Thread) -> bool:
    t.join(2.0)
    return t.is_alive()


HOLD = ("import sys, time\nfrom pathlib import Path\nfrom strata.core import single\n"
        "single.acquire(Path(sys.argv[1]), port=8123, url='http://localhost:8123')\nprint('held', flush=True)\ntime.sleep(60)\n")


def _on_a_new_disk(library: Path) -> Path:
    """The same library, on files of their own: what a disk that is connected again looks like to a lock held before."""
    away = library.parent / "moved"
    library.rename(away)
    copy = library.parent / "copy"
    shutil.copytree(away, copy)
    return copy


def test_a_folder_on_a_disk_connected_again_is_held_again(server, library):
    """The one-server lock is on the file as it was: another server could take the folder without anybody noticing."""
    from strata.core import single
    copy = _on_a_new_disk(library)
    assert server.get("/api/backtests").status_code == 503
    copy.rename(library)
    assert _until(lambda: server.get("/api/backtests").status_code == 200, 10)
    code = "import sys\nfrom pathlib import Path\nfrom strata.core import single\ntry:\n    single.acquire(Path(sys.argv[1]))\n    print('taken')\nexcept single.Taken as e:\n    print('refused', e.holder['pid'])\n"
    r = subprocess.run([sys.executable, "-c", code, str(library)], cwd=BACKEND, env=dict(os.environ), capture_output=True, text=True, timeout=60)
    assert r.stdout.split() == ["refused", str(os.getpid())], r.stdout + r.stderr
    assert single.holder(library)["pid"] == os.getpid()


def test_when_another_server_took_the_folder_meanwhile_this_one_waits_for_it(server, library):
    copy = _on_a_new_disk(library)
    assert server.get("/api/backtests").status_code == 503
    child = subprocess.Popen([sys.executable, "-c", HOLD, str(copy)], cwd=BACKEND, env=dict(os.environ), stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout.readline().strip() == "held"
        copy.rename(library)
        assert _until(lambda: f"process {child.pid}" in server.get("/api/backtests").json().get("detail", ""), 10), "it says who holds the folder"
        assert server.get("/api/backtests").status_code == 503
    finally:
        child.kill()
        child.wait()
    assert _until(lambda: server.get("/api/backtests").status_code == 200, 10), "and goes on when that one has stopped"


@pytest.mark.parametrize("command", [["init"], ["sandbox"], ["collect", "--status"], ["migrate"], ["futures", "list"], ["bars-audit"], ["backup", "a-copy"]], ids=lambda c: c[0])
def test_no_command_makes_a_library_where_the_named_folder_is_away(command, tmp_path):
    """The set-up of a Python environment ends with `strata init`, which used to make an empty library in the place of the owner's
    when its disk was not connected; so did every other command."""
    away = tmp_path / "disk" / "strata-data"
    env = {**os.environ, "STRATA_DATA_DIR": str(away), "PYTHONPATH": str(BACKEND)}
    r = subprocess.run([sys.executable, "-m", "strata.cli", *command], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 3 and "NOT RUN. Strata's data folder" in r.stderr and "is not there" in r.stderr and "run this again" in r.stderr, r.stderr[-800:]
    assert "Try Again" not in r.stderr and list(tmp_path.iterdir()) == []


def test_a_new_library_is_prepared_in_a_folder_its_owner_made(tmp_path):
    made = tmp_path / "strata-data"
    made.mkdir()
    env = {**os.environ, "STRATA_DATA_DIR": str(made), "PYTHONPATH": str(BACKEND)}
    r = subprocess.run([sys.executable, "-m", "strata.cli", "init"], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0 and (made / "app.db").is_file(), r.stderr[-800:]


# ----------------------------------------------------------------------------- a folder that another computer holds
def _lease(root: Path, machine: str, container: bool, holder: dict) -> None:
    (root / "instance.json").write_text(json.dumps({"kernel": "darwin:another", "machine": machine, "container": container, "seq": 7, "beat": time.time(), "released": False, "holder": holder}))


HOLDER = {"where": "the app running directly on this Mac", "pid": 4711, "role": "server", "url": "http://localhost:8765", "engine_version": "7.2.4", "started": "2026-12-23T10:00:00+00:00"}


def test_a_folder_held_by_another_computer_says_so_without_an_address_of_this_one(folder, monkeypatch):  # noqa: F811
    from strata.core import instance
    monkeypatch.setenv("STRATA_INSTANCE_MACHINE", "darwin:mine")
    _lease(folder, "darwin:theirs", False, HOLDER)
    s = instance.status(folder)
    assert s["standby"] is True and "Strata on another computer (engine 7.2.4, started 2026-12-23 10:00 UTC)" in s["message"]
    assert "Quit Strata on that computer" in s["message"] and "this Mac" not in s["message"] and "container" not in s["message"]
    assert "localhost" not in json.dumps(s) and s["holder"]["where"] == "Strata on another computer"


def test_a_folder_held_by_a_container_is_described_as_before(folder, monkeypatch):  # noqa: F811
    from strata.core import instance
    monkeypatch.setenv("STRATA_INSTANCE_MACHINE", "darwin:mine")
    _lease(folder, "", True, {**HOLDER, "where": "a Docker container", "url": "http://localhost:8000"})
    s = instance.status(folder)
    assert "a Docker container (engine 7.2.4, started 2026-12-23 10:00 UTC)" in s["message"] and "Use that copy at http://localhost:8000," in s["message"] and "container boundary" in s["message"]


def test_a_command_refused_for_another_computer_does_not_speak_of_a_container(folder, tmp_path):  # noqa: F811
    _lease(folder, "darwin:theirs", False, HOLDER)
    env = {**os.environ, "STRATA_DATA_DIR": str(folder), "STRATA_INSTANCE_MACHINE": "darwin:mine", "STRATA_INSTANCE_WAIT": "0.1"}
    r = subprocess.run([sys.executable, "-m", "strata.cli", "collect", "--status"], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 3 and "another computer" in r.stderr and "container" not in r.stderr and "localhost" not in r.stderr, r.stderr
