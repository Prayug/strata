"""V14: the Mac application's helper. An update that was cut off can be finished (D1); an application that carries its own, newer
Strata uses the installed copy's Python environment and data and changes nothing there (B1 to B7); its owner chooses the data
folder (C1), and a folder that is not there is never answered with an empty library unless there never was one.

Everything runs in the test's folder: stand-in repositories, a copy of the code, libraries made here. No installer can start: the
function that starts programs is replaced in every test that updates or installs."""
from __future__ import annotations

import gc
import json
import os
import plistlib
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
from importlib import metadata
from pathlib import Path

import pytest

from strata import desktop
from tests.test_v121_desktop import Programs, Standin, _executable, programs, repos  # noqa: F401
from tests.test_v13_mac_app import settings_back  # noqa: F401

BACKEND = Path(__file__).resolve().parents[1]
NEW = "a-package-nobody-has"  # what version two of the stand-in copy needs
ONE = "[project]\nname = 'y'\ndependencies = []\n"
TWO = f"[project]\nname = 'y'\ndependencies = ['{NEW}>=2.1,<3']\n"


@pytest.fixture
def packages(monkeypatch):
    """What this Python environment is taken to have besides what it has: {name: version}."""
    have: dict[str, str] = {}
    real = metadata.version
    monkeypatch.setattr(metadata, "version", lambda name: have[name] if name in have else real(name))
    return have


@pytest.fixture
def two_versions(repos, programs):
    """A copy at version one, with version two on its origin: that one needs a package more, and changes four files."""
    repos.commit(repos.origin, "One", **{"backend__pyproject.toml": ONE, "backend__strata__a.py": "A = 1\n", "backend__strata__z.py": "Z = 1\n", "middle.cut": "1\n"})
    repos.git(repos.clone, "pull", "-q")
    repos.commit(repos.origin, "Two", **{"backend__pyproject.toml": TWO, "backend__strata__a.py": "A = 2\n", "backend__strata__z.py": "Z = 2\n", "middle.cut": "2\n",
                                         "backend__strata__added.py": "NEW = 1\n"})
    return repos


# ----------------------------------------------------------------------------- D1 an update that was cut off
CUT = r'''
import os, signal, sys
from pathlib import Path
from strata import desktop as D
D._repo = lambda: Path(sys.argv[1])
D._run = lambda *a, **k: sys.exit("a program was started")
D.interface = lambda *a, **k: sys.exit("the interface was built")
D._python_installer = lambda target: os.kill(os.getpid(), signal.SIGKILL)  # the power goes before the packages are installed
D.update()
'''


def _cut_off_at_the_packages(repos) -> None:
    env = {**os.environ, "HOME": str(repos.home), "STRATA_OFFLINE": "0", "PYTHONPATH": str(BACKEND)}  # its origin is a folder: nothing is sent
    p = subprocess.run([sys.executable, "-c", CUT, str(repos.clone)], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=60)
    assert p.returncode == -signal.SIGKILL, p.stderr[-800:]
    assert repos.head(repos.clone) == repos.head(repos.origin)  # the new version is in place


def test_an_update_cut_off_before_its_packages_are_installed_is_said_offered_and_finished(two_versions, programs, packages, data_folder_there):
    repos = two_versions
    _cut_off_at_the_packages(repos)
    copy = desktop.updates(fetch=False)["items"][0]
    assert copy["state"] == "unfinished" and copy["action"] == "update"
    assert copy["sentence"].startswith("The last update of Strata was cut off before everything the new version needs was installed (still to come: a-package-nobody-has).")
    assert desktop.where()["unfinished"] in copy["sentence"] != ""
    out = desktop.update()
    assert [s["name"] for s in out["steps"]] == ["Finish what was cut off", "Install what the engine needs", "Build the interface"]
    assert out["ok"] is True and out["changed"] is True and out["sentence"] == "Strata is up to date."
    assert sum("install" in c for c in programs.ran) == 1
    packages[NEW] = "2.4.0"  # what the installer brings
    assert desktop.unfinished() == "" and desktop.git_state(fetch=False)["state"] == "current"
    assert not (repos.clone / ".git" / desktop.UPDATE_NOTE).exists()


def test_when_finishing_fails_the_copy_goes_back_to_the_version_that_starts(two_versions, programs):
    repos = two_versions
    before = repos.head(repos.clone)
    _cut_off_at_the_packages(repos)
    programs.fail["install"] = (1, "ERROR: the network cannot be reached\n")
    out = desktop.update()
    assert out["ok"] is False and out["put_back"] is True and f"put back to the version it had ({before[:7]})" in out["sentence"]
    assert repos.head(repos.clone) == before and desktop.unfinished() == ""
    assert desktop.git_state(fetch=False)["action"] == "update"  # and it is offered again


def test_a_cut_off_update_whose_packages_were_installed_by_hand_since_is_not_unfinished(two_versions, packages):
    _cut_off_at_the_packages(two_versions)
    packages[NEW] = "2.1"
    assert desktop.unfinished() == "" and desktop.git_state(fetch=False)["state"] == "current"


def test_packages_missing_after_a_pull_in_a_terminal_are_installed_from_the_menu_too(two_versions, programs):
    repos = two_versions
    repos.git(repos.clone, "pull", "-q")
    item = desktop.git_state(fetch=False)
    assert item["action"] == "update" and "is not complete. What is missing or too old there: a-package-nobody-has." in item["sentence"]
    programs.fail["install"] = (1, "ERROR: the network cannot be reached\n")
    out = desktop.update()
    assert out["ok"] is False and out["changed"] is False and repos.head(repos.clone) == repos.head(repos.origin)  # nothing to go back to: it stays
    assert "Strata cannot start yet" in out["sentence"] and "the network cannot be reached" in out["sentence"]
    del programs.fail["install"]
    assert desktop.update()["ok"] is True


def _end_git_while_it_writes(repos) -> None:
    """git is ended by a signal at the file middle.cut, while it puts the files of the new version in place."""
    repos.git(repos.clone, "config", "filter.cut.smudge", "kill -9 $PPID")
    (repos.clone / ".git" / "info" / "attributes").write_text("*.cut filter=cut\n")


def _git_works_again(repos) -> None:
    repos.git(repos.clone, "config", "--unset", "filter.cut.smudge")
    (repos.clone / ".git" / "info" / "attributes").unlink()


@pytest.fixture(params=["as this computer is", "without lsof, as on Linux"])
def open_files(request, tmp_path, monkeypatch):
    """Who has a file open is asked of lsof on a Mac and of /proc on Linux: both ways are gone through wherever the tests run."""
    if request.param != "as this computer is":
        (tmp_path / "proc" / "12" / "fd").mkdir(parents=True)  # one process, which has nothing of this open
        (tmp_path / "proc" / "12" / "fd" / "0").symlink_to(os.devnull)
        monkeypatch.setattr(desktop, "LSOF", tmp_path / "no-lsof")
        monkeypatch.setattr(desktop, "PROC", tmp_path / "proc")


def test_an_update_ended_while_its_files_were_being_written_is_put_back_and_done_again(two_versions, programs, packages, monkeypatch, open_files):
    repos = two_versions
    before = repos.head(repos.clone)
    _end_git_while_it_writes(repos)
    out = desktop.update()
    assert out["ok"] is False and out["changed"] is False
    a = repos.clone / "backend" / "strata" / "a.py"
    assert repos.head(repos.clone) == before and a.read_text() == "A = 2\n"  # half of it is there: this copy must not run
    assert desktop.unfinished() == "The last update of Strata was cut off while the new version was being put in place."
    assert desktop.git_state(fetch=False)["action"] == "update"
    _git_works_again(repos)
    monkeypatch.setattr(desktop, "INDEX_LOCK_AGE", 0.0)  # the file git left is taken to be old enough
    monkeypatch.setenv("STRATA_OFFLINE", "1")
    monkeypatch.setattr(desktop.offline, "stand_ins", False)
    out = desktop.update()  # without the internet the new version waits, but the copy is whole again
    assert "offline mode" in out["sentence"] and a.read_text() == "A = 1\n" and desktop.unfinished() == ""
    assert not (repos.clone / "backend" / "strata" / "added.py").exists() and repos.git(repos.clone, "status", "--porcelain") == ""
    monkeypatch.setenv("STRATA_OFFLINE", "0")
    packages[NEW] = "2.1"
    out = desktop.update()
    assert out["ok"] is True and repos.head(repos.clone) == repos.head(repos.origin) and a.read_text() == "A = 2\n"


def test_a_file_changed_by_somebody_since_the_cut_off_is_never_overwritten(two_versions, programs, monkeypatch):
    repos = two_versions
    _end_git_while_it_writes(repos)
    desktop.update()
    _git_works_again(repos)
    monkeypatch.setattr(desktop, "INDEX_LOCK_AGE", 0.0)
    mine = repos.clone / "backend" / "strata" / "z.py"
    mine.write_text("Z = 'my own work'\n")
    out = desktop.update()
    assert out["ok"] is False and "1 file it brings has been changed here since (backend/strata/z.py)" in out["sentence"]
    assert mine.read_text() == "Z = 'my own work'\n" and (repos.clone / "backend" / "strata" / "a.py").read_text() == "A = 2\n"  # nothing was touched


def test_an_update_ended_before_it_changed_anything_left_nothing_to_finish(two_versions):
    repos = two_versions
    head = repos.head(repos.clone)
    desktop._write_note(head, repos.head(repos.origin))
    assert desktop.unfinished() == "" and desktop.git_state()["action"] == "update"


@pytest.mark.parametrize("have,wanted,met", [
    ("2.1.0", ">=2.0,<3", True), ("3.0", ">=2.0,<3", False), ("1.9.9", ">=2.0", False), ("2.0", ">=2.0.0", True), ("0.115.2", ">=0.115", True),
    ("0.99", ">=0.115", False), ("16", ">=16", True), ("2.0rc1", ">=2.0", True), ("1.2", "", True), ("1.2", "~=1.1", True), ("odd", ">=1", True), ("1.0", "==1.0", True)])
def test_versions_are_compared_by_their_numbers_and_a_doubt_stops_nobody(have, wanted, met):
    assert desktop._meets(have, wanted) is met


def test_this_environment_has_what_this_code_needs(monkeypatch):
    assert desktop.lacking() == []


# ----------------------------------------------------------------------------- the data folder
@pytest.fixture
def data_folder_there(tmp_path, monkeypatch, settings_back):
    from strata.config import override_settings
    d = tmp_path / "library"
    d.mkdir()
    override_settings(data_dir=d)
    return d


@pytest.fixture
def usual(tmp_path, monkeypatch, settings_back):
    """A Strata folder of its own whose usual data folder is not there: (the folder, its data folder)."""
    home = (tmp_path / "strata").resolve()
    (home / "backend" / "strata" / "api").mkdir(parents=True)
    monkeypatch.setattr(desktop, "_repo", lambda: home)
    monkeypatch.delenv(desktop.DATA_CHOSEN, raising=False)
    settings_back(data_dir=home / "data")
    return home, home / "data"


def _library(root: Path, research: str = "mine") -> Path:
    """A library with one saved strategy, one stored result and one market file."""
    from strata.api import db
    from strata.config import get_settings, override_settings
    root.mkdir(parents=True, exist_ok=True)
    old = get_settings().data_dir
    override_settings(data_dir=root)
    try:
        db.init_db()
        db.save_strategy({"name": research, "symbol": "SPY"}, sid="s1")
    finally:
        override_settings(data_dir=old)
    (root / "results" / "r1").mkdir(parents=True)
    (root / "results" / "r1" / "summary.json").write_text('{"pnl": 12.5}')
    (root / "market").mkdir()
    (root / "market" / "LAYOUT").write_text("3")
    gc.collect()  # a database connection of Python 3.12 is closed when Python tidies up, and closing one writes its log into app.db
    return root


def _files(root: Path) -> dict:
    """Every file with its time and contents. (Not what SQLite leaves beside a database that was only read: a note of who is
    reading, app.db-shm, and a log with nothing in it, app.db-wal.)"""
    return {p.relative_to(root).as_posix(): (p.stat().st_mtime_ns, p.read_bytes()) for p in sorted(root.rglob("*"))
            if p.is_file() and not p.name.endswith("-shm") and not (p.name.endswith("-wal") and p.stat().st_size == 0)}


def test_a_fresh_copy_that_never_had_a_data_folder_starts_with_an_empty_library_without_a_question(usual):
    home, data = usual
    w = desktop.where()
    assert w["ok"] is True and w["new_library"] is True and w["data_dir"] == str(data) and not data.exists()
    assert f"Strata's data folder {desktop._tilde(data)} is not there." in w["question"]  # what an application that has shown a library from there asks instead


def test_when_strata_was_used_from_a_copy_before_and_its_folder_is_not_there_the_owner_is_asked(usual):
    home, data = usual
    compiled = home / "backend" / "strata" / "api" / "__pycache__" / "db.cpython-312.pyc"
    compiled.parent.mkdir()
    compiled.write_bytes(b"")
    w = desktop.where()
    assert w["ok"] is False and w["state"] == "data_unknown" and not data.exists()
    assert f"Strata's data folder {desktop._tilde(data)} is not there." in w["error"] and "start with an empty library" in w["error"] and "Nothing has been created." in w["error"]
    assert desktop.new_folder() == {"ok": True, "data_dir": str(data)} and data.is_dir()  # its owner said so
    assert desktop.where()["ok"] is True and desktop.where()["new_library"] is False


def test_only_opening_a_library_loads_the_module_the_trace_is_left_by(tmp_path):
    """Python writes the compiled form of a module beside it when it loads it: asking where the data is must not look like using it."""
    def loads(code: str) -> bool:
        r = subprocess.run([sys.executable, "-c", f"import sys\n{code}\nprint('strata.api.db' in sys.modules)"], cwd=BACKEND, env={**os.environ, "STRATA_DATA_DIR": str(tmp_path / "data")},
                           capture_output=True, text=True, timeout=60)
        return {"True": True, "False": False}[r.stdout.splitlines()[-1]]
    assert loads("from strata import desktop\ndesktop.main(['where'])\ndesktop.main(['folder', '/'])\ndesktop.main(['updates', '--no-fetch'])") is False
    (tmp_path / "data").mkdir()
    assert loads("from strata import cli\ncli.main(['init'])") is True


def test_a_usual_folder_that_is_a_link_to_a_disk_that_is_away_is_not_made(usual, tmp_path):
    home, data = usual
    data.symlink_to(tmp_path / "disk" / "library")
    from strata.config import override_settings
    override_settings(data_dir=data.resolve())
    w = desktop.where()
    assert w["ok"] is False and w["state"] == "data_missing" and "is a link to it" in w["error"] and not (tmp_path / "disk").exists()
    assert desktop.new_folder()["ok"] is False and not (tmp_path / "disk").exists()


def test_a_missing_folder_that_was_chosen_in_the_application_does_not_blame_a_file(usual, tmp_path, monkeypatch):
    from strata.config import override_settings
    override_settings(data_dir=tmp_path / "disk" / "library")
    assert "STRATA_DATA_DIR in the .env file" in desktop.where()["error"]
    monkeypatch.setenv(desktop.DATA_CHOSEN, "1")
    said = desktop.where()["error"]
    assert said.startswith("Strata's data folder ") and "It was chosen in the menu, with Choose Data Folder." in said and ".env" not in said
    assert desktop.new_folder()["ok"] is False and not (tmp_path / "disk").exists()  # only the usual folder is ever made


def test_what_a_chosen_folder_holds_is_told_apart_and_nothing_is_written_there(tmp_path):
    lib = _library(tmp_path / "strata" / "data")
    before = _files(lib)
    got = desktop.folder(str(lib))
    assert (got["kind"], got["path"]) == ("library", str(lib.resolve())) and "holds a Strata library" in got["sentence"]
    got = desktop.folder(str(tmp_path / "strata"))  # the Strata folder itself: its library is in it
    assert (got["kind"], got["path"]) == ("library", str(lib.resolve()))
    assert _files(lib) == before

    empty = tmp_path / "new"
    empty.mkdir()
    (empty / ".DS_Store").write_bytes(b"x")
    got = desktop.folder(str(empty))
    assert got["kind"] == "empty" and "empty library" in got["sentence"] and "stays where it is, unchanged" in got["sentence"]

    photos = tmp_path / "photos"
    photos.mkdir()
    (photos / "a.jpg").write_bytes(b"x")
    got = desktop.folder(str(photos))
    assert got["kind"] == "other" and "holds other files and no Strata library" in got["sentence"]

    other = tmp_path / "another-program"
    other.mkdir()
    con = sqlite3.connect(other / "app.db")
    con.execute("CREATE TABLE songs (id INTEGER)")
    con.commit()
    con.close()
    assert desktop.folder(str(other))["kind"] == "other"  # a database of the same name that is not Strata's

    from strata.backup import backup
    kept = backup(tmp_path / "copies", market=False, data_dir=lib)["path"]
    got = desktop.folder(kept)
    assert got["kind"] == "other" and "is a backup of a library" in got["sentence"]
    assert desktop.folder(str(tmp_path / "nowhere"))["kind"] == "other"


def test_a_library_that_is_open_now_is_recognised_before_its_first_tables_reached_the_file(tmp_path):
    root = tmp_path / "data"
    (root / "market").mkdir(parents=True)
    con = sqlite3.connect(root / "app.db")
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE strategies (id TEXT)")
    con.commit()
    assert desktop.folder(str(root))["kind"] == "library"
    con.close()


# ----------------------------------------------------------------------------- B: an application that carries its own Strata
@pytest.fixture(scope="module")
def carried(tmp_path_factory):
    """The code and the pages as such an application places them: in no git checkout."""
    root = tmp_path_factory.mktemp("carried").resolve() / "strata"
    shutil.copytree(BACKEND / "strata", root / "backend" / "strata", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(BACKEND / "pyproject.toml", root / "backend" / "pyproject.toml")
    (root / "frontend" / "dist").mkdir(parents=True)
    (root / "frontend" / "dist" / "index.html").write_text("<html>the pages it carries</html>")
    return root


@pytest.fixture
def installed(tmp_path):
    """The owner's installed Strata: a checkout with other code, its own .env and its library."""
    home = (tmp_path / "installed").resolve()
    (home / "backend" / "strata").mkdir(parents=True)
    (home / "backend" / "strata" / "__init__.py").write_text("raise SystemExit('the installed code was loaded')\n")
    (home / ".git").mkdir()
    (home / ".env").write_text("STRATA_DATA_DIR=my-library\nSTRATA_MAX_WORKERS=1\n")
    _library(home / "my-library")
    return home


def _env(carried: Path, installed: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in ("STRATA_DATA_DIR", "STRATA_NO_DOTENV", "STRATA_ENGINE_CODE", "STRATA_FRONTEND_DIST")}
    return {**env, "PYTHONPATH": str(carried / "backend"), "STRATA_HOME": str(installed), "PYTHONDONTWRITEBYTECODE": "1", "STRATA_OFFLINE": "1", "STRATA_SECRET_STORE": "file"}


def _ask(carried: Path, installed: Path, code: str) -> dict:
    r = subprocess.run([sys.executable, "-c", code], cwd=installed, env=_env(carried, installed), capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-1500:]
    return json.loads(r.stdout.splitlines()[-1])


def test_carried_code_uses_the_data_and_the_settings_file_of_the_installed_copy_and_its_own_pages(carried, installed):
    got = _ask(carried, installed, """
import json, strata, strata.api.app as A
from strata import desktop as D
from strata.config import get_settings
from strata.plan import toolkit, worker
print(json.dumps({"code": strata.__file__, "data": str(get_settings().data_dir), "workers": get_settings().max_workers, "pages": str(A._dist), "where": D.where(),
                  "mark": worker.calculation_code(), "on_results": toolkit.code_fingerprint()}))""")
    assert got["code"].startswith(str(carried)) and got["pages"] == str(carried / "frontend" / "dist")
    assert got["data"] == str(installed / "my-library") and got["workers"] == 1
    w = got["where"]
    assert (w["ok"], w["home"], w["installed"], w["unfinished"]) == (True, str(carried), str(installed), "")
    assert len(got["mark"]) == 16 and got["on_results"] == got["mark"]  # B4: its results say which code made them


def test_the_tool_server_of_a_carried_copy_loads_the_carried_code(carried, installed):
    cfg = _ask(carried, installed, """
import json, os
from pathlib import Path
os.environ["STRATA_ENGINE_CODE"] = "0123456789abcdef"
from strata.ai import claude_code as CC
print(CC.write_mcp_config(Path("my-library").resolve(), "c1").read_text().replace(chr(10), ""))""")["mcpServers"]["strata"]
    assert cfg["env"].pop("PYTHONPATH").split(os.pathsep)[-1] == str(carried / "backend")
    assert cfg["env"] == {"STRATA_ENGINE_CODE": "0123456789abcdef", "STRATA_HOME": str(installed), "PYTHONDONTWRITEBYTECODE": "1"}
    r = subprocess.run([cfg["command"], "-c", "import strata; print(strata.__file__)"], cwd=installed, env={"PATH": "/usr/bin:/bin", "HOME": str(installed), "PYTHONPATH": str(carried / "backend"), **cfg["env"]},
                       capture_output=True, text=True, timeout=60)
    assert r.stdout.startswith(str(carried)), r.stdout + r.stderr


def test_nothing_of_the_installed_copy_is_changed_from_an_application_that_carries_its_code(carried, installed):
    before = _files(installed)
    got = _ask(carried, installed, """
import json
from strata import desktop as D
def never(*a, **k): raise SystemExit("a program was started")
D._run = D._git = never
D._importable = lambda m: m != "mcp"
D.offline.refused = lambda *a: False
print(json.dumps({"updates": D.updates(), "update": D.update(), "install": D.install_tools(), "interface": D.interface()}))""")
    assert [(i["key"], i["state"], i["action"]) for i in got["updates"]["items"]] == [("copy", "carried", None), ("engine", "unknown", None), ("tools", "missing", None)]
    for said in (got["updates"]["items"][0]["sentence"], got["update"]["sentence"], got["install"]["sentence"]):
        assert said.startswith("This application carries its own Strata, so ") and "is not changed from here." in said
    assert got["update"]["ok"] is False and got["update"]["changed"] is False and got["install"]["ok"] is False
    assert got["interface"]["state"] == "current"
    assert _files(installed) == before


def test_an_update_of_the_installed_copy_is_waited_for(carried, installed):
    import fcntl
    with open(installed / ".git" / desktop.UPDATE_LOCK, "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        assert _ask(carried, installed, "import json\nfrom strata import desktop as D\nprint(json.dumps(D.updating()))") is True


def test_health_names_the_folder_whose_code_runs(tmp_path):
    from fastapi.testclient import TestClient
    from strata.api.app import app
    from strata.config import REPO_ROOT
    assert TestClient(app).get("/api/health").json()["home"] == str(REPO_ROOT)


@pytest.mark.skipif(Path("/.dockerenv").exists(), reason="the server lock is off in a Docker container by design")
def test_a_second_strata_does_not_start_on_the_folder_a_carried_one_serves_and_disturbs_nothing(carried, installed):
    from tests.test_v121_server import _free_port, _health, _server_env, _until
    root, port = installed / "my-library", _free_port()
    log = installed / "server.log"
    env = {**_server_env(root), **{k: v for k, v in _env(carried, installed).items() if k in ("PYTHONPATH", "STRATA_HOME", "PYTHONDONTWRITEBYTECODE")}}
    with open(log, "w") as f:
        first = subprocess.Popen([sys.executable, "-m", "strata.cli", "serve", "--port", str(port)], cwd=installed, env=env, stdout=f, stderr=subprocess.STDOUT)
    try:
        assert _until(lambda: first.poll() is not None or _health(port), 60.0, every=0.2) and _health(port), log.read_text()[-1500:]
        assert _health(port)["home"] == str(carried) and _health(port)["pid"] == first.pid
        second = subprocess.run([sys.executable, "-m", "strata.cli", "serve", "--port", str(_free_port())], cwd=BACKEND, env=_server_env(root), capture_output=True, text=True, timeout=60)
        assert second.returncode == 4 and "NOT STARTED." in second.stderr and f"process {first.pid}" in second.stderr
        assert _health(port)["pid"] == first.pid
    finally:
        first.terminate()
        first.wait(30)


def test_a_library_is_copied_once_before_a_newer_strata_first_opens_it_and_never_again(carried, installed, tmp_path):
    from strata.backup import verify
    into = tmp_path / "support" / "Backups"
    (into / "strata-backup-20260101-000000").mkdir(parents=True)  # one that was cut off: it has no list of its files
    ask = f"import json\nfrom strata import desktop as D\nprint(json.dumps(D.first_backup({str(into)!r})))"
    lib = installed / "my-library"
    before = _files(lib)
    got = _ask(carried, installed, ask)
    copy = Path(got["backup"])
    assert got["ok"] is True and got["made"] is True and copy.parent == into and copy.name.startswith("strata-backup-20")
    assert verify(copy)["ok"] is True and not (into / "strata-backup-20260101-000000").exists()
    assert (copy / "results" / "r1" / "summary.json").read_text() == '{"pnl": 12.5}' and not (copy / "market").exists()
    con = sqlite3.connect(f"file:{copy / 'app.db'}?mode=ro", uri=True)
    assert json.loads(con.execute("SELECT config FROM strategies").fetchone()[0])["name"] == "mine"
    con.close()
    assert _files(lib) == before
    assert _ask(carried, installed, ask) == {"ok": True, "made": False, "backup": str(copy)}
    shutil.rmtree(copy)  # its owner threw it away: that is no reason for another one
    assert _ask(carried, installed, ask) == {"ok": True, "made": False, "backup": ""} and [p.name for p in into.iterdir()] == ["first-backup.json"]


def test_a_library_the_newer_strata_made_itself_is_never_copied(carried, installed, tmp_path):
    (installed / ".env").write_text("STRATA_DATA_DIR=new-library\n")
    (installed / "new-library").mkdir()
    ask = f"import json\nfrom strata import desktop as D\nprint(json.dumps(D.first_backup({str(tmp_path / 'Backups')!r})))"
    assert _ask(carried, installed, ask) == {"ok": True, "made": False, "backup": ""}
    _library(installed / "new-library", "made later")
    assert _ask(carried, installed, ask) == {"ok": True, "made": False, "backup": ""}


def test_the_commands_the_application_uses_answer_one_json_object(usual, tmp_path, capsys):
    home, data = usual
    for argv, key in ((["folder", str(tmp_path)], "kind"), (["new-folder"], "data_dir"), (["first-backup", "--into", str(tmp_path / "b")], "backup")):
        assert desktop.main(argv) == 0
        assert key in json.loads(capsys.readouterr().out)


@pytest.mark.skipif(sys.platform != "darwin", reason="macos/build.sh needs macOS")
def test_an_application_is_not_built_with_pages_that_are_missing_or_older_than_their_sources(tmp_path):
    """Refused before anything is compiled: new code with old pages would look like Strata and behave like neither."""
    script = tmp_path / "macos" / "build.sh"
    script.parent.mkdir()
    shutil.copy(BACKEND.parent / "macos" / "build.sh", script)
    (tmp_path / "frontend" / "src").mkdir(parents=True)

    def build(*more) -> str:
        r = subprocess.run(["/bin/bash", str(script), "--candidate", str(tmp_path / "out" / "Strata 14.app"), *more], capture_output=True, text=True, timeout=60,
                           env={"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "HOME": str(tmp_path)})
        assert r.returncode == 1 and not (tmp_path / "out").exists() and not (tmp_path / "macos" / "build.noindex").exists()
        return r.stderr
    assert "there are no built pages in" in build()
    dist = tmp_path / "frontend" / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("built")
    source = tmp_path / "frontend" / "src" / "App.tsx"
    source.write_text("changed since")
    os.utime(source, (time.time() + 10, time.time() + 10))
    assert "are older than their sources" in build()
    assert "there are no built pages in" in build("--pages", str(tmp_path / "nowhere"))


PLIST_BUDDY = "/usr/libexec/PlistBuddy"  # the program of macOS that build.sh reads an application's identity with


@pytest.mark.parametrize("reader", ["the program of macOS", "a stand-in", "nothing"])
def test_an_application_is_never_built_over_something_else(tmp_path, reader):
    """What is at the named place is replaced, so it may only be an earlier build of the same application: not a folder that was
    named by mistake, and not the installed Strata.

    The rule is the script's, the program it asks for the identity is Apple's. The build on GitHub runs on Linux, which has no such program: a
    stand-in reads the same file there (V15). And where nothing can read it, an earlier build is not told from anything else, and stays."""
    script = tmp_path / "macos" / "build.sh"
    script.parent.mkdir()
    text = (BACKEND.parent / "macos" / "build.sh").read_text()
    assert text.count(f"{PLIST_BUDDY} -c 'Print :CFBundleIdentifier' ") == 1
    if reader == "the program of macOS" and not Path(PLIST_BUDDY).exists():
        pytest.skip(f"{PLIST_BUDDY} is a program of macOS")
    if reader != "the program of macOS":
        text = text.replace(PLIST_BUDDY, f'"{tmp_path / "reader"}"')
    if reader == "a stand-in":
        read = "import plistlib, sys; ask, name, path = sys.argv[1:]; assert ask == '-c'; print(plistlib.load(open(path, 'rb'))[name.removeprefix('Print :')])"
        (tmp_path / "reader").write_text(f'#!/bin/sh\nexec "{sys.executable}" -I -c "{read}" "$@"\n')
        (tmp_path / "reader").chmod(0o755)
    script.write_text(text)
    desktop, installed = tmp_path / "Desktop", tmp_path / "Applications" / "Strata.app"
    desktop.mkdir()
    (desktop / "letter.txt").write_text("mine")
    (installed / "Contents").mkdir(parents=True)
    with open(installed / "Contents" / "Info.plist", "wb") as f:
        plistlib.dump({"CFBundleIdentifier": "local.strata-research.Strata"}, f)

    def build(place: Path) -> subprocess.CompletedProcess:  # (without built pages it could go no further than the next refusal)
        return subprocess.run(["/bin/bash", str(script), "--candidate", str(place)], capture_output=True, text=True, timeout=60,
                              env={"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "HOME": str(tmp_path)})
    r = build(desktop)
    assert r.returncode == 2 and "does not end in .app" in r.stderr
    r = build(installed)
    assert r.returncode == 1 and "is not an earlier build of Strata 14" in r.stderr
    assert (desktop / "letter.txt").read_text() == "mine" and (installed / "Contents" / "Info.plist").is_file()
    mine = tmp_path / "Strata 14.app"
    (mine / "Contents").mkdir(parents=True)
    with open(mine / "Contents" / "Info.plist", "wb") as f:
        plistlib.dump({"CFBundleIdentifier": "local.strata-research.Strata14"}, f)
    r = build(mine)
    assert r.returncode == 1 and (mine / "Contents" / "Info.plist").is_file()
    if reader == "nothing":
        assert "is not an earlier build of Strata 14. Nothing was built and nothing was replaced." in r.stderr
    else:
        assert "there are no built pages in" in r.stderr, "an earlier build of the same application is in the way of nothing"
