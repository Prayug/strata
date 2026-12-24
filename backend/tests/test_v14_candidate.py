"""V14: the Mac application's helper. An update that was cut off can be finished (D1); an application that carries its own, newer
Strata uses the installed copy's Python environment and data and changes nothing there (B1 to B7); its owner chooses the data
folder (C1), and a folder that is not there is never answered with an empty library unless there never was one.

Everything runs in the test's folder: stand-in repositories, a copy of the code, libraries made here. No installer can start: the
function that starts programs is replaced in every test that updates or installs."""
from __future__ import annotations

import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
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


def test_an_update_ended_while_its_files_were_being_written_is_put_back_and_done_again(two_versions, programs, packages, monkeypatch):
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
