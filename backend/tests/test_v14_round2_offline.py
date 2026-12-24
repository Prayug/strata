"""V14, second round: the disk and the library's folder. A disk that is full or can only be read is said to be so, everywhere, with a
way out that works; a library whose database is missing is not opened as if it were a new one, and its first copy is made all the
same; a backup goes back into an empty folder; Strata's own settings file always counts; nothing is loaded from elsewhere offline.

What a full disk and a read-only one look like to Python, SQLite and Polars was looked at on small disks of their own; the errors made
here are the ones seen there. No test needs a disk image, reaches another computer or starts an installer."""
from __future__ import annotations

import errno
import gc
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import polars as pl
import pytest

from strata import desktop
from strata.core import disk, offline
from tests.test_v2_research import tmp_settings  # noqa: F401
from tests.test_v121_server import _until, folder  # noqa: F401
from tests.test_v13_mac_app import settings_back  # noqa: F401
from tests.test_v14_candidate import _files, _library, usual  # noqa: F401
from tests.test_v14_data_folder import GONE, _lines, _on_a_new_disk, library, server  # noqa: F401
from tests.test_v14_offline import as_the_app, client  # noqa: F401

BACKEND = Path(__file__).resolve().parents[1]


def _strata(*command: str, cwd: Path, data: Path, seconds: float = 60, **env: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "strata.cli", *command], cwd=cwd, env={**os.environ, "STRATA_DATA_DIR": str(data), "PYTHONPATH": str(BACKEND), **env},
                          capture_output=True, text=True, timeout=seconds)


# ----------------------------------------------------------------------------- a disk that can only be read, or not written to by this user
@pytest.fixture
def locked(monkeypatch):
    """locked(folder, "read_only" | "forbidden"): nothing can be written in it any more; locked(folder, "") takes that back."""
    done = []
    real = os.statvfs

    def lock(at: Path, how: str) -> None:
        at.chmod(0o555 if how else 0o755)
        done.append(at)
        monkeypatch.setattr(os, "statvfs", (lambda p: SimpleNamespace(f_flag=real(p).f_flag | os.ST_RDONLY)) if how == "read_only" else real)
    yield lock
    for at in done:
        at.chmod(0o755)


CANNOT = {"read_only": ("the disk it is on can only be read now", "Eject it and connect it again"),
          "forbidden": ("this user may not write in it", "choose Get Info for the folder and look at Locked and at Sharing & Permissions")}


@pytest.mark.parametrize("how", list(CANNOT))
def test_a_folder_that_comes_back_and_cannot_be_written_is_said_for_what_it_is_until_it_can(server, library, locked, how):  # noqa: F811
    """It used to say "is being opened. If this stays, choose Restart Strata" for as long as it lasted."""
    server.get("/api/backtests").raise_for_status()
    disk_again = _on_a_new_disk(library)
    assert _until(lambda: GONE in server.get("/api/backtests").json().get("detail", ""), 10)
    locked(disk_again, how)
    library.symlink_to(disk_again)  # (a folder that is locked cannot be moved back)
    what, way = CANNOT[how]
    assert _until(lambda: what in server.get("/api/backtests").text, 10), server.get("/api/backtests").text
    r = server.get("/api/backtests")
    said = r.json()["detail"]
    assert r.status_code == 503 and "is there again, but it cannot be opened" in said and str(library) in said and way in said
    assert "or choose another data folder in the Strata menu" in said and "continues by itself as soon as it can write there" in said and "Restart Strata" not in said
    assert server.get("/api/health").json()["standby"]["gone"] is True, "the window goes on offering another folder"
    locked(disk_again, "")
    assert _until(lambda: server.get("/api/backtests").status_code == 200, 10), "it goes on by itself"


@pytest.mark.parametrize("how", list(CANNOT))
def test_a_library_that_cannot_be_written_is_not_opened_and_the_window_can_say_why(usual, locked, how):  # noqa: F811
    home, data = usual
    _library(data)
    assert desktop.where()["ok"] is True
    before = _files(data)
    locked(data, how)
    w = desktop.where()
    what, way = CANNOT[how]
    assert w["ok"] is False and w["state"] == "data_refused" and w["title"] == disk.TITLE[how]
    assert w["error"].startswith(f"Strata's data folder {desktop._tilde(data)} was not opened, because {what}. ") and way in w["error"]
    assert "then choose Try Again. Or choose another data folder. Nothing was changed." in w["error"] and _files(data) == before


def test_a_network_disk_that_is_wrong_about_rights_is_used_when_it_can_be_written(tmp_path, monkeypatch):
    """Such a disk may answer "not writable" for a folder in which writing works: only a file that could not be written counts."""
    _library(tmp_path / "library")
    before = _files(tmp_path / "library")
    monkeypatch.setattr(os, "access", lambda *a, **k: False)
    assert disk.refuses(tmp_path / "library") == "" and _files(tmp_path / "library") == before


def test_a_database_moved_away_under_a_running_server_is_said_to_be_the_file(server, library):  # noqa: F811
    """Its folder is where it was: "the data folder is not there any more" was not true. Nothing is made in its place."""
    server.get("/api/backtests").raise_for_status()
    (library / "plan_results").mkdir(exist_ok=True)
    aside = library.parent / "app.db"
    (library / "app.db").rename(aside)
    assert _until(lambda: server.get("/api/backtests").status_code == 503, 10)
    assert server.get("/api/backtests").json()["detail"] == f"The file app.db is not in Strata's data folder {library} any more: put it back, and Strata continues by itself."
    assert not (library / "app.db").exists()
    aside.rename(library / "app.db")
    assert _until(lambda: server.get("/api/backtests").status_code == 200, 10), "it goes on by itself"


def test_one_locked_file_of_the_library_is_enough(usual):  # noqa: F811
    home, data = usual
    _library(data)
    (data / "app.db").chmod(0o444)
    assert desktop.where()["state"] == "data_refused"
    (data / "app.db").chmod(0o644)
    assert desktop.where()["ok"] is True


def test_a_server_that_runs_on_a_disk_that_filled_up_is_still_found(usual, monkeypatch):  # noqa: F811
    home, data = usual
    _library(data)
    monkeypatch.setattr(disk, "refuses", lambda *a, **k: "full")
    assert desktop.where()["state"] == "data_refused"
    monkeypatch.setattr(desktop, "running", lambda data_dir: [{"source": "lock", "pid": 1, "port": 1, "desktop": True}])
    assert desktop.where()["ok"] is True


@pytest.mark.parametrize("command", [["serve", "--port", "0"], ["init"], ["collect", "--status"], ["--data-dir", "HERE", "init"]], ids=lambda c: " ".join(c))
def test_no_command_ends_in_an_error_report_on_a_library_it_cannot_write(tmp_path, command):
    root = _library(tmp_path / "library")
    root.chmod(0o555)
    try:
        before = _files(root)
        r = _strata(*(str(root) if x == "HERE" else x for x in command), cwd=tmp_path, data=root)
        assert r.returncode == 3 and "this user may not write in it" in r.stderr and "Traceback" not in r.stderr, r.stderr[-900:]
        assert _files(root) == before
        if command[0] != "serve":
            assert r.stderr.startswith("NOT RUN. ") and "then run this again" in r.stderr and "Try Again" not in r.stderr
        else:
            assert "NOT STARTED" not in r.stderr, "the application reads that as: another server has the folder"
    finally:
        root.chmod(0o755)


# ----------------------------------------------------------------------------- what the errors of a full or read-only disk look like
def _sqlite(*, full: bool = False, at: Path | None = None) -> sqlite3.Error:
    try:
        con = sqlite3.connect(":memory:" if at is None else f"file:{at}?mode=ro", uri=at is not None)
        con.execute("CREATE TABLE t (x)")
        if full:
            con.execute("PRAGMA max_page_count = 2")
            con.execute("INSERT INTO t VALUES (zeroblob(100000))")
    except sqlite3.Error as e:
        return e
    raise AssertionError("no error")


def _raised(e: BaseException, cause: BaseException) -> BaseException:
    try:
        raise e from cause
    except type(e) as got:
        return got


CUT_OFF = "parquet: File out of specification: underlying IO error: No space left on device (os error 28)"  # what Polars said on a small disk of its own, and no OSError


def test_every_way_a_full_disk_is_reported_is_recognised(tmp_path, monkeypatch, settings_back):  # noqa: F811
    settings_back(data_dir=tmp_path)
    cannot_open = _sqlite(at=tmp_path / "not-there.db")
    assert cannot_open.sqlite_errorcode == sqlite3.SQLITE_CANTOPEN, "what SQLite says on a full disk, and for ten other reasons"
    assert disk.reason(cannot_open) == "", "the disk is well: it is about something else"
    seen = {"python": (OSError(errno.ENOSPC, "No space left on device", str(tmp_path / "x.json")), "full"),
            "a folder's quota": (OSError(errno.EDQUOT, "Disc quota exceeded"), "full"),
            "sqlite": (_sqlite(full=True), "full"),
            "polars": (OSError("No space left on device (os error 28): /x/p.parquet"), "full"),
            "polars, in the middle of a file": (pl.exceptions.ComputeError(CUT_OFF), "full"),
            "inside another error": (_raised(RuntimeError("not saved"), OSError(errno.ENOSPC, "No space left on device")), "full"),
            "python, only readable": (OSError(errno.EROFS, "Read-only file system"), "read_only"),
            "polars, only readable": (OSError("Read-only file system (os error 30): /x/p.parquet"), "read_only"),
            "a file that is not there": (FileNotFoundError(errno.ENOENT, "No such file or directory"), ""),
            "polars, a column that is not there": (pl.exceptions.ColumnNotFoundError("price"), ""),
            "something else": (ValueError("No space left on device"), "")}
    assert {k: disk.reason(e) for k, (e, _) in seen.items()} == {k: why for k, (_, why) in seen.items()}

    def no_room(folder):
        raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(disk, "_try", no_room)
    assert disk.reason(cannot_open) == "full", "SQLite's sentence says nothing, so the disk is tried"


def test_the_disk_that_is_named_is_the_one_that_is_written(tmp_path, settings_back):  # noqa: F811
    lib = tmp_path / "library"
    lib.mkdir()
    settings_back(data_dir=lib)
    ours, theirs = str(lib / "results" / "a.json"), "/Volumes/Backups/copy/a.json"
    says = {name: disk.said(OSError(errno.ENOSPC, "No space left on device", *files)) for name, files in
            {"a file of the library": (ours,), "a copy of it elsewhere": (ours, None, theirs), "a copy that is put back": (theirs, None, ours), "no name": ()}.items()}
    assert [k for k, v in says.items() if v.startswith("The disk your Strata library is on is full, so this could not be done.")] == ["a file of the library", "a copy that is put back", "no name"]
    assert says["a copy of it elsewhere"].startswith("The disk that holds /Volumes/Backups/copy is full, so this could not be done. Make some room on it, then try again.")
    denied = PermissionError(errno.EACCES, "Permission denied", ours)
    assert disk.said(denied) == "", "one file that is locked"
    lib.chmod(0o555)
    try:
        assert disk.said(denied).startswith("This user may not write in Strata's data folder, so this could not be done. In Finder, choose Get Info for the folder")
        _library(tmp_path / "other")
        (tmp_path / "other").chmod(0o555)
        assert desktop.folder(str(tmp_path / "other"))["sentence"].endswith("holds a Strata library, but this user may not write in it, so it cannot be used.")
    finally:
        lib.chmod(0o755)
        (tmp_path / "other").chmod(0o755)


def test_the_disk_is_tried_with_a_small_file_that_does_not_stay(tmp_path, monkeypatch):
    assert disk.refuses(tmp_path, sure=True) == "" and list(tmp_path.iterdir()) == []
    monkeypatch.setattr(disk, "_try", lambda folder: (_ for _ in ()).throw(AssertionError("tried without a reason")))
    assert disk.refuses(tmp_path) == "" and disk.refuses(tmp_path / "not-there") == "", "with room enough nothing is written at a start"
    monkeypatch.setattr(shutil, "disk_usage", lambda p: SimpleNamespace(free=1 << 20))
    with pytest.raises(AssertionError, match="tried"):
        disk.refuses(tmp_path)


@pytest.fixture
def full(client, monkeypatch):  # noqa: F811
    """The application on a disk that has filled up: SQLite cannot open the database (seen on a full disk also when it is only to be read)."""
    from strata.api import db

    def no_room(folder):
        raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(disk, "_try", no_room)
    failed = _sqlite(at=Path("/not-there/app.db"))

    def connect(*a, **k):
        raise failed
    monkeypatch.setattr(db, "connect", connect)
    return client


@pytest.mark.parametrize("method,path,body", [
    ("GET", "/api/backtests", None), ("GET", "/api/ai/sessions", None), ("GET", "/api/strategies", None), ("GET", "/api/collector", None), ("GET", "/api/jobs", None),
    ("PUT", "/api/settings", {"settings": {"llm.ollama_url": "http://127.0.0.1:11434"}}), ("POST", "/api/ai/sessions", {}), ("PUT", "/api/collector/config", {"enabled": False}),
    ("DELETE", "/api/strategies/s1", None), ("DELETE", "/api/runs/abcdef012345", None)], ids=lambda x: x if isinstance(x, str) else "")
def test_a_full_disk_is_said_to_be_full_on_every_route(full, method, path, body):
    """It was "Internal Server Error"."""
    r = full.request(method, path, json=body)
    assert r.status_code == 507, (path, r.status_code, r.text[:300])
    assert r.json()["detail"] == ("The disk your Strata library is on is full, so this could not be done. Make some room on it, then try again. "
                                  "What was saved before is not lost.")


def test_a_price_file_that_could_not_be_finished_is_said_too(client, monkeypatch):  # noqa: F811
    from fastapi.testclient import TestClient

    from strata.api import db
    from strata.api.app import app
    quiet = TestClient(app, client=("127.0.0.1", 50000), base_url="http://127.0.0.1:8765", raise_server_exceptions=False)
    for text, code in ((CUT_OFF, 507), ("cannot compare string with numeric type (i32)", 500)):
        monkeypatch.setattr(db, "connect", lambda *a, _t=text, **k: (_ for _ in ()).throw(pl.exceptions.ComputeError(_t)))
        r = quiet.get("/api/backtests")
        assert r.status_code == code and ("is full, so this could not be done" in r.text) is (code == 507), (text, r.text[:200])


def test_an_error_that_is_not_the_disks_stays_an_error(client, monkeypatch):  # noqa: F811
    from fastapi.testclient import TestClient

    from strata.api import db
    from strata.api.app import app
    quiet = TestClient(app, client=("127.0.0.1", 50000), base_url="http://127.0.0.1:8765", raise_server_exceptions=False)
    for e in (sqlite3.OperationalError("no such table: x"), FileNotFoundError(errno.ENOENT, "No such file or directory"), PermissionError(errno.EACCES, "Permission denied")):
        monkeypatch.setattr(db, "connect", lambda *a, _e=e, **k: (_ for _ in ()).throw(_e))
        assert quiet.get("/api/backtests").status_code == 500, e


def test_a_command_that_meets_a_full_disk_says_so(tmp_path):
    code = ("import sys\nfrom strata import cli\nfrom strata.api import db\n"
            "def no_room(*a, **k):\n    raise OSError(28, 'No space left on device', '/x/app.db')\n"
            "db.init_db = no_room\ncli.main(sys.argv[1:])\n")
    (tmp_path / "library").mkdir()
    r = subprocess.run([sys.executable, "-c", code, "init"], cwd=BACKEND, env={**os.environ, "STRATA_DATA_DIR": str(tmp_path / "library")}, capture_output=True, text=True, timeout=60)
    assert r.returncode == 3 and "NOT FINISHED. The disk that holds /x is full, so this could not be done. Make some room on it" in r.stderr and "Traceback" not in r.stderr, r.stderr


def test_a_research_tool_on_a_full_disk_says_so(client, monkeypatch):  # noqa: F811
    """"failed inside Strata (OSError) … Call it again": calling again does not help."""
    from strata.plan import jobs as plan_jobs
    from strata.plan.toolkit import Toolkit
    words = "The disk your Strata library is on is full, so this could not be done. Make some room on it, then try again. What was saved before is not lost."

    def no_room(*a, **k):
        raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(Toolkit, "tool_describe_data", no_room)
    monkeypatch.setattr(Toolkit, "tool_run_study", no_room)
    assert Toolkit().call("describe_data") == {"error": {"kind": "disk", "message": words}}
    r = client.post("/api/plan/run", json={"plan": {"kind": "study"}})
    assert r.status_code == 507 and r.json()["error"]["message"] == words, r.text[:300]
    assert plan_jobs.describe(OSError(errno.ENOSPC, "No space left on device")) == {"kind": "disk", "message": words}
    assert plan_jobs.describe(ValueError("x"))["kind"] == "internal"
    # the lab's own files are left as they are, since their code is stamped into its record: they only say that something failed, and the tool looks at the disk
    from strata.core import disk
    from strata.lab import tools as lab_tools
    failed = {"error": {"kind": "internal", "message": "`lab_findings` failed inside Strata (OSError: [Errno 28] No space left on device). Say so rather than answering without it."}}
    monkeypatch.setattr(lab_tools, "call", lambda *a, **k: failed)
    assert Toolkit().call("lab", {"action": "findings"})["error"]["kind"] == "internal"
    monkeypatch.setattr(disk, "refuses", lambda *a, **k: "full")
    assert Toolkit().call("lab", {"action": "findings"}) == {"error": {"kind": "disk", "message": words}}


def test_a_job_that_fills_the_disk_is_over_and_says_so(tmp_settings, monkeypatch):  # noqa: F811
    """A download that fills the disk was shown as running until Strata was started anew: neither the job nor the server could write
    down that it had ended. The page is told at once, and the record follows when there is room again."""
    import queue
    import threading

    from strata.api import db, jobs, tasks
    db.init_db()
    told, silent = (db.create_run("demo_data", "made-up prices", {}) for _ in range(2))
    write, full, words = db.update_run, [True], "The disk your Strata library is on is full, so this could not be done."

    def no_room(rid, **k):
        if full[0] and k.get("status") == "error":
            raise _sqlite(full=True)
        return write(rid, **k)
    monkeypatch.setattr(db, "update_run", no_room)
    monkeypatch.setattr(tasks, "execute", lambda *a: (_ for _ in ()).throw(pl.exceptions.ComputeError(CUT_OFF)))
    q = queue.Queue()
    with pytest.raises(sqlite3.Error):
        jobs._worker(told, "demo_data", {}, str(tmp_settings), q, threading.Event())
    last = list(q.queue)[-1]
    assert last["status"] == "error" and last["message"].startswith(words), last
    write(silent, status="running")
    jm = jobs.JobManager()
    ended = SimpleNamespace(is_alive=lambda: False, join=lambda t: None, exitcode=1)
    try:
        with jm.lock:
            jm.state.update({told: {"id": told, **last}, silent: {"id": silent, "status": "running", "message": "NVDA chains 3/9"}})
            jm.running.update({told: (ended, None, 0.0), silent: (ended, None, 0.0)})
        assert _until(lambda: not jm.active(), 10) and jm.state[told]["message"].startswith(words), jm.state
        assert {db.get_run(r)["status"] for r in (told, silent)} == {"running"} and set(jm.running) == {told, silent}
        full[0] = False
        assert _until(lambda: not jm.running, 20) and not jm.unrecorded, "the record follows by itself"
        a, b = db.get_run(told), db.get_run(silent)
        assert all(r["status"] == "error" and r["message"].startswith(words) and r["error"].startswith(words) and r["finished_at"] for r in (a, b)), (a, b)
        from strata.core import instance
        away = db.create_run("demo_data", "made-up prices", {})
        monkeypatch.setattr(db, "get_run", lambda rid: (_ for _ in ()).throw(instance.Gone("Strata's data folder is not there any more.")))
        with jm.lock:
            jm.state[away] = {"id": away, "status": "running", "message": "NVDA chains 3/9"}
            jm.running[away] = (ended, None, 0.0)
        assert _until(lambda: not jm.running, 10) and jm.state[away]["status"] == "running", "with the folder away its end is recorded when the folder is back"
    finally:
        jm._stop = True


# ----------------------------------------------------------------------------- a library without its database
@pytest.fixture
def lost(usual):  # noqa: F811
    """A library whose database was moved away: (its folder, where the database is)."""
    home, data = usual
    _library(data)
    aside = home / "app.db-somewhere-else"
    (data / "app.db").rename(aside)
    for left in data.glob("app.db-*"):
        left.unlink()
    return data, aside


def test_a_library_without_its_database_is_a_question_and_nothing_is_made_in_its_place(lost):
    data, aside = lost
    before = _files(data)
    w = desktop.where()
    assert w["ok"] is False and w["state"] == "no_database" and w["title"] == "Your library's database is missing"
    for part in (f"{desktop._tilde(data)} holds saved research, but the file app.db is not there", "your conversations, notes, runs and settings", "put it back in that folder, then choose Try Again",
                 "Strata makes a new, empty one: your saved results stay", "Nothing has been changed."):
        assert part in w["error"], w["error"]
    assert _files(data) == before
    aside.rename(data / "app.db")
    assert desktop.where()["ok"] is True, "put back, it is the library it was"


def test_its_owner_can_go_on_without_it_and_keeps_the_results(lost, capsys):
    data, aside = lost
    before = _files(data)
    assert desktop.main(["new-database"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True
    after = _files(data)
    assert {k: v for k, v in after.items() if k in before} == before and desktop.where()["ok"] is True
    from strata.api import db
    assert db.list_strategies() == []
    db.save_strategy({"name": "new", "symbol": "SPY"}, sid="s2")
    assert desktop.new_database()["ok"] is True and [x["id"] for x in db.list_strategies()] == ["s2"], "a database that is there is never replaced"


def test_a_note_left_by_a_copy_that_has_gone_does_not_stop_it_and_one_that_runs_does(lost, monkeypatch):
    """The folder's note of who holds it is that of another machine: it is watched for a while, as every command does."""
    from strata.core import instance
    data, aside = lost
    monkeypatch.setenv("STRATA_INSTANCE_GUARD", "1")
    monkeypatch.setattr(instance, "RECHECK", 0.0)
    monkeypatch.setattr(instance, "TTL", 0.5)
    monkeypatch.setattr(instance, "HEARTBEAT", 0.1)
    monkeypatch.setattr(instance, "CLAIM_MARGIN", 0.1)
    instance.forget()

    def note(seq: int) -> None:
        (data / "instance.json").write_text(json.dumps({"kernel": "another", "machine": "", "container": False, "seq": seq, "beat": time.time(), "holder": {"where": "a copy in a container"}}))
    ensure = instance.ensure
    note(1)
    beats = iter(range(2, 1000))
    monkeypatch.setattr(instance, "ensure", lambda root=None, wait=None: (note(next(beats)), ensure(root, wait=0.0))[1])  # it goes on beating
    got = desktop.new_database()
    assert got["ok"] is False and "in use by another copy of Strata: a copy in a container" in got["error"] and not (data / "app.db").exists()
    monkeypatch.setattr(instance, "ensure", ensure)
    try:
        assert desktop.new_database()["ok"] is True and (data / "app.db").is_file(), "it has fallen silent"
        assert json.loads((data / "instance.json").read_text())["released"] is True, "and the folder is let go again for the engine"
    finally:
        instance.forget()


def test_a_process_with_a_bare_path_is_on_the_same_computer():
    """One started by cron, or by another program, could not ask which computer this is and took the running application for another one's."""
    code = "from strata.core import instance\nprint(instance.kernel_id(), instance.machine_id() or '-')"
    env = {k: v for k, v in os.environ.items() if not k.startswith("STRATA_INSTANCE")}
    said = {subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env={**env, "PATH": path}, capture_output=True, text=True, timeout=60).stdout for path in ("/usr/bin:/bin:/usr/sbin:/sbin", "/usr/bin:/bin")}
    assert len(said) == 1 and len(said.pop().split()) == 2


def test_an_empty_folder_and_market_files_alone_are_no_question(usual):  # noqa: F811
    """A first download makes market files before anything else is there."""
    home, data = usual
    (data / "market").mkdir(parents=True)
    (data / "market" / "LAYOUT").write_text("3")
    (data / "results").mkdir()
    (data / "results" / ".DS_Store").write_bytes(b"x")
    assert desktop.where()["ok"] is True and desktop.new_database()["ok"] is False and not (data / "app.db").exists()


def test_the_first_copy_is_made_of_a_library_without_its_database_too(lost, tmp_path):
    from strata.backup import verify
    data, aside = lost
    into = tmp_path / "Backups"
    got = desktop.first_backup(str(into))
    assert got["made"] is True and verify(got["backup"])["ok"] is True and (Path(got["backup"]) / "results" / "r1" / "summary.json").read_text() == '{"pnl": 12.5}'
    assert desktop.first_backup(str(into)) == {"ok": True, "made": False, "backup": got["backup"]}
    aside.rename(data / "app.db")  # found again: what it keeps has not been copied yet
    time.sleep(1.1)  # a copy is named by the second
    whole = desktop.first_backup(str(into))
    assert whole["made"] is True and (Path(whole["backup"]) / "app.db").is_file() and Path(got["backup"]).is_dir()
    assert desktop.first_backup(str(into)) == {"ok": True, "made": False, "backup": whole["backup"]}


def test_market_files_without_a_database_do_not_settle_the_first_copy(usual, tmp_path):  # noqa: F811
    home, data = usual
    into = tmp_path / "Backups"
    (data / "market").mkdir(parents=True)
    (data / "market" / "LAYOUT").write_text("3")
    assert desktop.first_backup(str(into)) == {"ok": True, "made": False, "backup": ""}
    shutil.rmtree(data)
    _library(data)  # the database is put back
    got = desktop.first_backup(str(into))
    assert got["made"] is True and (Path(got["backup"]) / "app.db").is_file()


def test_a_folder_of_results_without_a_database_can_be_chosen(lost):
    data, aside = lost
    shutil.rmtree(data / "market")
    assert desktop.folder(str(data))["kind"] == "library"


@pytest.mark.parametrize("command", [["serve", "--port", "0"], ["init"], ["collect", "--status"], ["--data-dir", "HERE", "init"], ["backtest", "x.py", "--save"]], ids=lambda c: " ".join(c))
def test_no_command_makes_an_empty_database_in_the_place_of_the_one_that_is_missing(lost, command):
    data, aside = lost
    r = _strata(*(str(data) if x == "HERE" else x for x in command), cwd=aside.parent, data=data)
    assert r.returncode == 3 and "the file app.db is not there" in r.stderr and r.stderr.strip().endswith("To go on without it: strata init --new-database"), r.stderr[-900:]
    assert not (data / "app.db").exists()


def test_a_command_that_needs_no_database_works_without_one_and_makes_none(lost, monkeypatch, capsys):
    """The research and the prices are there, so what only reads or adds to them is not refused."""
    from strata import cli
    from strata.api import db, settings
    data, aside = lost
    before, seen = _files(data), []
    monkeypatch.setattr(cli, "cmd_migrate", lambda a: seen.append((settings.get_setting("llm.provider"), (data / "app.db").exists())))
    cli.main(["migrate"])
    assert seen == [(settings.DEFAULTS["llm.provider"], False)], "it goes on with the usual settings"
    monkeypatch.setattr(cli, "cmd_migrate", lambda a: db.list_strategies())
    with pytest.raises(SystemExit) as end:
        cli.main(["migrate"])
    said = capsys.readouterr().err
    assert end.value.code == 3 and "NOT FINISHED. " in said and "the file app.db is not there" in said and said.strip().endswith("To go on without it: strata init --new-database"), said
    assert _files(data) == before
    db.init_db()  # what is no command is not held to this
    assert (data / "app.db").is_file()


def test_a_terminal_can_go_on_without_the_database_and_can_copy_what_is_there(lost, tmp_path):
    data, aside = lost
    r = _strata("backup", str(tmp_path / "copies"), cwd=tmp_path, data=data)
    assert r.returncode == 0 and "The library's database (app.db) is not in its folder, so it is not in this copy either." in r.stdout and not (data / "app.db").exists(), r.stdout + r.stderr
    r = _strata("init", "--new-database", cwd=tmp_path, data=data)
    assert r.returncode == 0 and (data / "app.db").is_file(), r.stdout + r.stderr


# ----------------------------------------------------------------------------- the way back
@pytest.mark.parametrize("there", ["an empty folder", "a new disk", "no folder"])
def test_a_backup_goes_back_into_an_empty_folder(tmp_path, there):
    """The command wrote its own note of who holds the folder there, and then refused it for not being empty."""
    from strata.backup import backup
    lib = _library(tmp_path / "library")
    copy = backup(tmp_path / "copies", data_dir=lib)["path"]
    empty = tmp_path / "empty"
    if there != "no folder":
        empty.mkdir()
    if there == "a new disk":
        (empty / ".DS_Store").write_bytes(b"x")
        (empty / ".Trashes").mkdir()
    r = _strata("--data-dir", str(empty), "restore", copy, cwd=tmp_path, data=tmp_path / "another", STRATA_INSTANCE_GUARD="1")
    assert r.returncode == 0 and "restored" in r.stdout, r.stdout + r.stderr
    assert (empty / "results" / "r1" / "summary.json").read_text() == '{"pnl": 12.5}' and (empty / "market" / "LAYOUT").read_text() == "3"
    con = sqlite3.connect(f"file:{empty / 'app.db'}?mode=ro", uri=True)
    assert con.execute("SELECT id FROM strategies").fetchall() == [("s1",)]
    con.close()


def test_a_folder_with_anything_of_its_owners_is_still_refused(tmp_path):
    from strata.backup import backup
    copy = backup(tmp_path / "copies", data_dir=_library(tmp_path / "library"))["path"]
    own = tmp_path / "own"
    own.mkdir()
    (own / "letter.txt").write_text("mine")
    r = _strata("--data-dir", str(own), "restore", copy, cwd=tmp_path, data=tmp_path / "another", STRATA_INSTANCE_GUARD="1")
    assert r.returncode == 1 and "already holds data" in r.stdout and not (own / "app.db").exists() and (own / "letter.txt").read_text() == "mine"


def test_going_back_puts_the_database_back_and_leaves_the_results_saved_since(tmp_path):
    """What docs/MAC_APP.md says of the way back to Strata 13."""
    from strata.api import db
    from strata.backup import backup, restore
    from strata.config import get_settings, override_settings
    lib = _library(tmp_path / "library")
    copy = backup(tmp_path / "copies", market=False, data_dir=lib)["path"]
    old = get_settings().data_dir
    override_settings(data_dir=lib)
    try:
        db.save_strategy({"name": "made since", "symbol": "SPY"}, sid="s2")
        gc.collect()  # a connection of this process is closed when Python tidies up; a restore replaces the database only when nothing has it open
        (lib / "plan_results").mkdir()
        (lib / "plan_results" / "since.json").write_text("{}")
        (lib / "market" / "new.parquet").write_bytes(b"bars")
        out = restore(copy, data_dir=lib, force=True)
        assert [x["id"] for x in db.list_strategies()] == ["s1"], "the conversations, notes, runs and settings of that day"
    finally:
        override_settings(data_dir=old)
    assert (lib / "plan_results" / "since.json").is_file() and (lib / "market" / "new.parquet").is_file(), "results and prices saved since stay"
    kept = Path(out["previous_database_kept_as"])
    assert kept.parent == lib and kept.name.startswith("app.db.before-restore-")
    con = sqlite3.connect(f"file:{kept}?mode=ro", uri=True)
    assert con.execute("SELECT id FROM strategies ORDER BY id").fetchall() == [("s1",), ("s2",)]
    con.close()


# ----------------------------------------------------------------------------- Strata's own settings file
def test_stratas_own_settings_file_counts_wherever_a_command_is_typed(tmp_path):
    """The first file found used to end the search: in another project's folder the offline switch and the data folder were not seen."""
    home, elsewhere = tmp_path / "strata", tmp_path / "another-project"
    home.mkdir()
    elsewhere.mkdir()
    (home / ".env").write_text("STRATA_OFFLINE=1\nSTRATA_DATA_DIR=my-library\nSTRATA_MAX_WORKERS=2\n")
    (elsewhere / ".env").write_text("SOMETHING=1\nSTRATA_MAX_WORKERS=3\n")
    env = {k: v for k, v in os.environ.items() if not k.startswith("STRATA_")} | {"STRATA_HOME": str(home), "PYTHONPATH": str(BACKEND)}
    ask = "import json, os\nfrom strata.core import offline\nfrom strata.config import get_settings\nprint(json.dumps([offline.offline(), str(get_settings().data_dir), get_settings().max_workers, os.environ.get('SOMETHING')]))"

    def read(cwd: Path, **more: str) -> list:
        r = subprocess.run([sys.executable, "-c", ask], cwd=cwd, env={**env, **more}, capture_output=True, text=True, timeout=60)
        return json.loads(r.stdout)
    data = str((home / "my-library").resolve())
    assert read(tmp_path) == [True, data, 2, None] and read(home) == [True, data, 2, None]
    assert read(elsewhere) == [True, data, 3, "1"], "both are read, and the folder's own comes first"
    assert read(elsewhere, STRATA_NO_DOTENV="1")[0] is False, "and none where no file may be read"


# ----------------------------------------------------------------------------- offline, and what is copied for somebody else
@pytest.mark.parametrize("path", ["/docs", "/redoc"])
def test_a_page_that_loads_parts_from_other_computers_is_not_opened_offline(client, monkeypatch, path):  # noqa: F811
    r = client.get(path)
    assert r.status_code == 409 and r.json()["detail"].startswith("Strata is in offline mode, so ") and "was not opened and nothing was sent." in r.json()["detail"] and "http" not in r.text
    monkeypatch.setenv("STRATA_OFFLINE", "0")
    monkeypatch.setattr(offline, "stand_ins", True)
    r = client.get(path)
    assert r.status_code == 200 and "/openapi.json" in r.text and "Strata API" in r.text


def test_a_name_and_a_password_inside_an_address_are_removed_from_the_diagnostics():
    said = desktop._tidy("could not reach http://someone:hunter2-hunter2@localhost:3128/x and https://git-user:pw@example.com/a.git but http://127.0.0.1:8765/api/health answers")
    assert "hunter2" not in said and "someone" not in said and "git-user" not in said and ":pw@" not in said
    assert "http://localhost:3128/x" in said and "https://example.com/a.git" in said and "http://127.0.0.1:8765/api/health answers" in said


# ----------------------------------------------------------------------------- the collector that runs on its own
AWAY = '''
import sys, time
real = time.sleep
time.sleep = lambda s: real(min(s, 0.05))
from pathlib import Path
from strata.core import instance
instance.LOOK = 0.05
from strata.collector import service
service.run_once = None  # this test collects nothing: the collector is off, and there is nothing to start
root, moment, asked = Path(sys.argv[1]), sys.argv[2], [0]


def leaves(fn, when):
    """The folder goes away right after this function's answer to the daemon's loop, once that has gone round a few times."""
    def ask(*a, **k):
        got = fn(*a, **k)
        if sys._getframe(1).f_globals["__name__"] == "strata.cli":  # (the thread that waits for the folder asks as well)
            asked[0] += 1
            if asked[0] == when:
                root.rename(root.parent / "moved")
        return got
    return ask


if moment == "after its look":
    instance.gone = leaves(instance.gone, 4)
else:
    service.load_config = leaves(service.load_config, 6)
from strata import cli
cli.main(["collect", "--daemon"])
'''


@pytest.mark.parametrize("moment", ["after its look", "during its work"])
def test_the_collector_outlives_a_folder_that_goes_away_at_any_moment_and_says_it_once(library, moment):  # noqa: F811
    """Between its look at the folder and its sign of life the loop had no net: the collector ended. During its work it said the same
    thing twice, which is what a test of round one met once in a long run."""
    from strata.api import db
    db.init_db()
    p = subprocess.Popen([sys.executable, "-u", "-c", AWAY, str(library), moment], cwd=BACKEND, env={**os.environ, "STRATA_DATA_DIR": str(library), "STRATA_OFFLINE": "0"},
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    said, away = _lines(p), library.parent / "moved"
    try:
        assert _until(lambda: GONE in "".join(said), 60), said
        time.sleep(0.5)
        assert p.poll() is None and not library.exists(), "".join(said)[-600:]
        assert "".join(said).count(GONE) == 1, "said once: " + "".join(said)[-900:]
        before = (away / "collector.heartbeat").read_text()
        away.rename(library)
        assert _until(lambda: (library / "collector.heartbeat").read_text() not in ("", before), 20), "it goes on by itself: " + "".join(said)[-900:]
    finally:
        p.kill()
        p.wait()
