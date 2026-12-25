"""V13: the seven defects of the Mac application's audit (findings/macos-app), each pinned down without the real application.

Everything runs on stand-ins: copies of a small package in the test's folder, stand-in git repositories (tests.test_v121_desktop),
stand-in pnpm/node programs, and for build.sh a pretend application bundle in the test's folder. Nothing here names
/Applications, port 8765 or the real data folder."""
from __future__ import annotations

import json
import multiprocessing as mp
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from strata import desktop
from tests.test_v121_desktop import (PAST, Programs, Standin, _dist, _executable, _frontend, programs, repo, repos,  # noqa: F401
                                     standin)

BUILD_SH = Path(__file__).resolve().parents[2] / "macos" / "build.sh"


def _package(root: Path) -> Path:
    """A small stand-in for backend/strata: what the fingerprint is taken of."""
    pkg = root / "pkg"
    (pkg / "engine").mkdir(parents=True)
    (pkg / "__init__.py").write_text("")
    (pkg / "config.py").write_text('ENGINE_VERSION = "7.2.0"\n')
    (pkg / "engine" / "run.py").write_text("def run():\n    return 1\n")
    (pkg / "__pycache__").mkdir()
    (pkg / "__pycache__" / "config.cpython-312.pyc").write_bytes(b"compiled")
    return pkg


def _check_in_a_spawned_child(pkg: Path, q) -> None:
    from strata import desktop as D
    q.put(D.code_check(pkg))


def _spawned_check(pkg: Path) -> dict:
    """code_check as a worker of the server runs it: a spawn process, which inherits the server's environment."""
    ctx = mp.get_context("spawn")
    q = ctx.Queue()
    p = ctx.Process(target=_check_in_a_spawned_child, args=(pkg, q))
    p.start()
    try:
        return q.get(timeout=60)
    finally:
        p.join(30)


# ----------------------------------------------------------------------------- macos-app-1 the code a worker runs
def test_the_code_fingerprint_follows_the_contents_and_not_the_times(tmp_path):
    pkg = _package(tmp_path)
    first = desktop.code_fingerprint(pkg)
    assert len(first) == 16 and first == desktop.code_fingerprint(pkg)
    os.utime(pkg / "config.py", (time.time() + 50, time.time() + 50))  # saved unchanged: the same code
    (pkg / "__pycache__" / "config.cpython-312.pyc").write_bytes(b"compiled again")  # not source
    (pkg / "notes.txt").write_text("not python")
    assert desktop.code_fingerprint(pkg) == first
    (pkg / "config.py").write_text('ENGINE_VERSION = "9.9.9-edited-on-disk"\n')
    assert desktop.code_fingerprint(pkg) != first
    (pkg / "config.py").write_text('ENGINE_VERSION = "7.2.0"\n')
    assert desktop.code_fingerprint(pkg) == first
    (pkg / "engine" / "new.py").write_text("")  # a file added is a change too
    assert desktop.code_fingerprint(pkg) != first


def test_a_spawned_worker_finds_the_code_on_disk_changed_since_its_server_started_and_says_so(tmp_path, monkeypatch):
    # the audit's d1: the server loaded 7.1.0, config.py was edited on disk, and a spawn worker ran the edited code under
    # the server's label. Now the worker can tell, because the server's fingerprint reaches it through the environment.
    pkg = _package(tmp_path)
    monkeypatch.setenv(desktop.CODE_ENV, desktop.code_fingerprint(pkg))
    same = _spawned_check(pkg)
    assert same["same"] is True and same["sentence"] == "" and same["code"] == same["engine_code"]
    (pkg / "config.py").write_text('ENGINE_VERSION = "9.9.9-edited-on-disk"\n')
    changed = _spawned_check(pkg)
    assert changed["same"] is False and changed["engine_code"] == same["engine_code"] and changed["code"] != same["code"]
    assert changed["sentence"] == desktop.CODE_CHANGED
    assert "Strata's files changed after its engine started" in changed["sentence"] and "Restart Strata" in changed["sentence"]


def test_a_process_started_without_a_server_fingerprint_is_not_refused(tmp_path, monkeypatch):
    monkeypatch.delenv(desktop.CODE_ENV, raising=False)
    got = desktop.code_check(_package(tmp_path))
    assert got["same"] is True and got["engine_code"] is None and len(got["code"]) == 16


def test_remember_engine_code_records_once_and_keeps_what_a_child_inherited(monkeypatch):
    monkeypatch.delenv(desktop.CODE_ENV, raising=False)
    fp = desktop.remember_engine_code()
    assert fp == os.environ[desktop.CODE_ENV] == desktop.code_fingerprint()
    monkeypatch.setenv(desktop.CODE_ENV, "from-the-server")
    assert desktop.remember_engine_code() == "from-the-server"


def test_the_server_records_the_code_it_loaded_when_its_routes_are_imported(monkeypatch):
    monkeypatch.delenv(desktop.CODE_ENV, raising=False)
    import importlib

    import strata.api.desktop_api as api
    importlib.reload(api)
    assert os.environ[desktop.CODE_ENV] == desktop.code_fingerprint()


def test_the_desktop_route_says_when_the_files_changed_after_the_server_started(tmp_path, monkeypatch):
    pkg = _package(tmp_path)
    monkeypatch.setenv(desktop.CODE_ENV, desktop.code_fingerprint(pkg))
    st = desktop.engine_code_state(pkg)
    assert st["changed"] is False and st["sentence"] == "" and st["started"] == st["now"]
    (pkg / "engine" / "run.py").write_text("def run():\n    return 2\n")
    st = desktop.engine_code_state(pkg)
    assert st["changed"] is True and st["started"] != st["now"]
    assert st["sentence"] == ("Strata's files changed after it started. New calculations and questions would run the changed code: "
                              "restart Strata to use it.")


def test_get_api_desktop_carries_the_code_state(monkeypatch):
    from fastapi.testclient import TestClient

    from strata.api.desktop_api import router
    from fastapi import FastAPI
    import strata.api.desktop_api as api
    monkeypatch.setattr(api, "when_closed", lambda: {})
    monkeypatch.setattr(api, "activity", lambda: {})
    import strata.api.app as A
    monkeypatch.setattr(A, "STARTED", "2026-12-11T00:00:00Z", raising=False)
    monkeypatch.setenv(desktop.CODE_ENV, "0000000000000000")
    app = FastAPI()
    app.include_router(router)
    got = TestClient(app).get("/api/desktop").json()
    assert got["code"]["started"] == "0000000000000000" and got["code"]["changed"] is True and got["code"]["now"] == desktop.code_fingerprint()


# ----------------------------------------------------------------------------- macos-app-4 a data folder that is not there
@pytest.fixture
def settings_back():
    from strata.config import get_settings, override_settings
    old = get_settings().data_dir
    yield override_settings
    override_settings(data_dir=old)


def test_where_refuses_a_data_folder_on_a_disk_that_is_not_connected_and_creates_nothing(settings_back):
    folder = Path("/Volumes/StrataAuditNoSuchDisk/strata-data")
    assert not Path("/Volumes/StrataAuditNoSuchDisk").exists()
    settings_back(data_dir=folder)
    w = desktop.where()
    assert w["ok"] is False and w["state"] == "data_missing" and w["data_dir"] == str(folder)
    assert w["error"].startswith("Strata's data folder /Volumes/StrataAuditNoSuchDisk/strata-data is not there.")
    assert "on the disk StrataAuditNoSuchDisk, which is not connected now: connect it, then choose Try Again" in w["error"]
    assert "Nothing was created in its place" in w["error"]
    assert not Path("/Volumes/StrataAuditNoSuchDisk").exists()


def test_where_refuses_a_named_data_folder_whose_parent_exists_instead_of_starting_on_an_empty_one(tmp_path, settings_back):
    mount = tmp_path / "mount_point"
    mount.mkdir()
    settings_back(data_dir=mount / "strata-data")
    w = desktop.where()
    assert w["ok"] is False and w["state"] == "data_missing"
    assert "If it is on an external disk, connect it, then choose Try Again." in w["error"]
    assert list(mount.iterdir()) == []


def test_the_default_data_folder_of_a_fresh_copy_may_still_be_created(tmp_path):
    assert desktop.data_missing(tmp_path / "data", tmp_path) == ""
    assert desktop.data_missing(tmp_path, tmp_path / "elsewhere") == ""  # a folder that is there
    assert desktop.data_missing(tmp_path / "gone", tmp_path) != ""


def test_the_where_command_answers_a_missing_data_folder_with_a_sentence_not_a_traceback(settings_back, capsys):
    settings_back(data_dir=Path("/Volumes/StrataAuditNoSuchDisk/strata-data"))
    assert desktop.main(["where"]) == 0
    out = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert out["ok"] is False and out["error"].startswith("Strata's data folder ") and "Traceback" not in out["error"]


# ----------------------------------------------------------------------------- macos-app-5 the research tools are missing
def test_updates_say_when_the_research_tools_are_missing_and_offer_to_install_them(repos, monkeypatch):
    real = desktop._importable
    monkeypatch.setattr(desktop, "_importable", lambda m: False if m == "mcp" else real(m))
    items = desktop.updates(fetch=False)["items"]
    tools = [i for i in items if i["key"] == "tools"]
    assert len(tools) == 1 and tools[0]["action"] == "install_tools" and "package mcp is missing" in tools[0]["sentence"]
    monkeypatch.setattr(desktop, "_importable", lambda m: True)
    assert not [i for i in desktop.updates(fetch=False)["items"] if i["key"] == "tools"]


def test_install_tools_installs_the_mcp_and_ml_extras_with_the_installer_of_this_environment(repos, programs, monkeypatch, tmp_path):
    uv = _executable(tmp_path / "uvbin" / "uv", "#!/bin/sh\nexit 0\n")
    programs.tools["uv"] = uv
    programs.fail["--version"] = (1, "No module named pip")  # a uv-made environment has no pip
    monkeypatch.setattr(desktop, "_importable", lambda m: True)
    out = desktop.install_tools()
    assert out["ok"] is True and "Restart Strata" in out["sentence"]
    assert programs.ran[-1] == [str(uv), "pip", "install", "--quiet", "-p", sys.executable, "-e", "backend[mcp,ml]"]
    programs.fail["install"] = (1, "error: Failed to fetch: https://pypi.org/simple/mcp/\n")
    out = desktop.install_tools()
    assert out["ok"] is False and "Failed to fetch" in out["sentence"]


# ----------------------------------------------------------------------------- macos-app-6 a stale .git/index.lock
def _lock(repos, age: float) -> Path:
    lock = repos.clone / ".git" / "index.lock"
    lock.write_text("")
    os.utime(lock, (time.time() - age, time.time() - age))
    return lock


def test_an_index_lock_left_by_an_interrupted_git_is_removed_and_the_update_is_applied(repos, programs, monkeypatch):
    repos.commit(repos.origin, "Their work", **{"theirs.md": "theirs\n"})
    lock = _lock(repos, 3600)
    monkeypatch.setattr(desktop, "_git_holds", lambda p: False)
    out = desktop.update()
    assert out["ok"] is True and out["changed"] is True and not lock.exists()
    assert out["steps"][0]["name"] == "Remove a file left by an interrupted git" and out["steps"][0]["ok"] is True
    assert repos.head(repos.clone) == repos.head(repos.origin)


def test_an_index_lock_a_git_still_holds_is_left_alone_and_the_reason_is_said(repos, programs, monkeypatch):
    repos.commit(repos.origin, "Their work", **{"theirs.md": "theirs\n"})
    before = repos.head(repos.clone)
    lock = _lock(repos, 3600)
    monkeypatch.setattr(desktop, "_git_holds", lambda p: True)
    out = desktop.update()
    assert out["ok"] is False and out["changed"] is False and lock.exists() and repos.head(repos.clone) == before
    assert out["sentence"] == ("Nothing was changed. Another git program is working in this copy of Strata now (it holds "
                               ".git/index.lock). Wait until it has finished, then update again.")


def test_a_fresh_index_lock_is_not_removed(repos, programs, monkeypatch):
    repos.commit(repos.origin, "Their work", **{"theirs.md": "theirs\n"})
    lock = _lock(repos, 5)
    monkeypatch.setattr(desktop, "_git_holds", lambda p: False)
    out = desktop.update()
    assert out["ok"] is False and lock.exists() and "(.git/index.lock) blocks the update" in out["sentence"]


def test_git_holds_sees_an_open_file(tmp_path):
    if not desktop.LSOF.is_file() and not desktop.PROC.is_dir():
        pytest.skip("neither lsof nor /proc here")
    f = tmp_path / "index.lock"
    f.write_text("")
    assert desktop._git_holds(f) is False
    with open(f):
        assert desktop._git_holds(f) is True


def test_without_lsof_the_list_of_open_files_linux_keeps_is_read(tmp_path, monkeypatch):
    """The build on GitHub runs on Linux, where /usr/sbin/lsof is not. Nothing could be told there, so the file was never removed, while the
    sentence promised that it would be (V15)."""
    proc, lock, other = tmp_path / "proc", tmp_path / "index.lock", tmp_path / "other"
    lock.write_text("")
    other.write_text("")
    monkeypatch.setattr(desktop, "LSOF", tmp_path / "no-lsof")
    monkeypatch.setattr(desktop, "PROC", proc)
    assert desktop._git_holds(lock) is None  # neither of the two
    (proc / "self").mkdir(parents=True)
    assert desktop._git_holds(lock) is None  # a list without processes says nothing
    (proc / "12" / "fd").mkdir(parents=True)
    (proc / "12" / "fd" / "3").symlink_to(other)
    (proc / "12" / "fd" / "4").symlink_to(tmp_path / "closed-since")
    (proc / "99").mkdir()  # one that has ended: its list is gone
    assert desktop._git_holds(lock) is False
    (proc / "12" / "fd" / "5").symlink_to(lock)
    assert desktop._git_holds(lock) is True
    monkeypatch.setattr(desktop.os, "getuid", lambda: lock.stat().st_uid + 1)  # another user's file: that user's processes cannot be looked into
    assert desktop._git_holds(lock) is None


def test_a_lock_nothing_can_be_told_about_stays_and_its_removal_is_not_promised(repos, programs, monkeypatch):
    repos.commit(repos.origin, "Their work", **{"theirs.md": "theirs\n"})
    before, lock = repos.head(repos.clone), _lock(repos, 3600)
    monkeypatch.setattr(desktop, "_git_holds", lambda p: None)
    out = desktop.update()
    assert out["ok"] is False and out["changed"] is False and lock.exists() and repos.head(repos.clone) == before
    assert "(.git/index.lock) blocks the update" in out["sentence"] and "could not be found out" in out["sentence"] and "is then removed" not in out["sentence"]


# ----------------------------------------------------------------------------- macos-app-7 a failed interface build
def test_a_failed_interface_build_is_tried_again_once_node_changes(repo, standin, monkeypatch, tmp_path):
    # the audit's h1: the build failed with an old Node.js, a good one was installed, and the failure stayed remembered
    _frontend(repo)
    standin.flag("build_fails")
    assert desktop.interface()["state"] == "missing"
    assert desktop.interface()["state"] == "missing" and len(standin.calls()) == 1  # remembered: same sources, same tools
    newer = _executable(tmp_path / "node-v25" / "node", "#!/bin/sh\nexit 0\n")
    monkeypatch.setattr(desktop, "find_tool", lambda name: {"pnpm": standin.pnpm, "node": newer}.get(name))
    standin.flag("build_fails", on=False)
    assert desktop.interface()["state"] == "built" and len(standin.calls()) == 2


def test_while_a_remembered_failure_blocks_a_build_the_updates_window_offers_try_building_again_not_restart(repo, standin):
    fe = _frontend(repo)
    standin.flag("build_fails")
    assert desktop.interface()["state"] == "missing"
    st = desktop.interface_state()
    assert st["action"] == "retry_interface" and st["state"] == "missing"
    assert "the last build failed" in st["sentence"] and "something in the sources is wrong" in st["sentence"]
    standin.flag("build_fails", on=False)  # its cause is fixed (nothing the memo can see)
    assert desktop.interface()["state"] == "missing" and len(standin.calls()) == 1
    assert desktop.interface(retry=True)["state"] == "built" and len(standin.calls()) == 2
    assert not (fe / "node_modules" / ".strata-build" / "failed.json").exists()
    assert desktop.interface_state()["action"] is None


def test_the_interface_command_takes_retry(repo, standin, capsys):
    _frontend(repo)
    standin.flag("build_fails")
    desktop.interface()
    standin.flag("build_fails", on=False)
    assert desktop.main(["interface", "--retry"]) == 0
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["state"] == "built"


def test_a_stale_interface_without_a_remembered_failure_is_still_offered_a_restart(repo, standin):
    _frontend(repo)
    _dist(repo, PAST - 100)
    st = desktop.interface_state()
    assert st["state"] == "stale" and st["action"] == "restart"


# ----------------------------------------------------------------------------- macos-app-3 a Rebuild whose swap fails
PLIST = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict><key>CFBundleIdentifier</key><string>local.strata-research.StrataSwapTest</string>
<key>Which</key><string>{which}</string></dict></plist>
"""


def _bundle(path: Path, which: str) -> None:
    (path / "Contents").mkdir(parents=True)
    (path / "Contents" / "Info.plist").write_text(PLIST.format(which=which))


@pytest.fixture
def swap_place(tmp_path):
    if sys.platform != "darwin" or not Path("/usr/libexec/PlistBuddy").exists():
        pytest.skip("build.sh --swap needs macOS")
    stage, dest, support = tmp_path / "stage", tmp_path / "dest", tmp_path / "support"
    _bundle(stage / "Strata.app", "new")
    _bundle(dest / "Strata.app", "old")
    opened = tmp_path / "opened.txt"
    opener = _executable(tmp_path / "opener.sh", f'#!/bin/sh\necho "$@" >> {opened}\n')
    yield {"stage": stage, "dest": dest / "Strata.app", "note": support / "rebuild-failed.txt", "opened": opened, "opener": opener}
    dest.chmod(0o755)


def _swap(p: dict) -> subprocess.CompletedProcess:
    env = {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "HOME": str(p["stage"].parent), "STRATA_BUILD_OPENER": str(p["opener"])}
    return subprocess.run(["/bin/bash", str(BUILD_SH), "--out", str(p["stage"]), "--swap", str(p["dest"]), "--open", "--note", str(p["note"]),
                           "--no-register"], capture_output=True, text=True, env=env, timeout=60)


def test_a_rebuild_whose_swap_fails_opens_the_earlier_build_and_leaves_the_reason_for_it(swap_place):
    p = swap_place
    p["dest"].parent.chmod(0o555)  # the place cannot be written: the audit's run_c case 4
    r = _swap(p)
    assert r.returncode == 1
    assert p["opened"].read_text().split() == [str(p["dest"])]  # the earlier copy is opened again
    assert "<string>old</string>" in (p["dest"] / "Contents" / "Info.plist").read_text()
    note = p["note"].read_text()
    assert note.startswith(f"The rebuilt Strata application could not replace the one at {p['dest']}: the new copy could not be written")
    assert "You are using the earlier build." in note


def test_a_rebuild_whose_swap_succeeds_opens_the_new_build_and_leaves_no_note(swap_place):
    p = swap_place
    r = _swap(p)
    assert r.returncode == 0, r.stderr
    assert p["opened"].read_text().split() == [str(p["dest"])]
    assert "<string>new</string>" in (p["dest"] / "Contents" / "Info.plist").read_text()
    assert not p["note"].exists() and not (p["stage"] / "Strata.app").exists()


def test_a_rebuild_waits_for_the_application_to_close_before_it_swaps(swap_place):
    p = swap_place
    sleeper = subprocess.Popen(["/bin/sleep", "300"])
    try:
        env = {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "HOME": str(p["stage"].parent), "STRATA_BUILD_OPENER": str(p["opener"])}
        # the application is a sleeper here: build.sh waits while it lives and swaps once it has ended
        proc = subprocess.Popen(["/bin/bash", str(BUILD_SH), "--out", str(p["stage"]), "--swap", str(p["dest"]), "--after-pid", str(sleeper.pid),
                                 "--open", "--note", str(p["note"]), "--no-register"], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        time.sleep(1.0)
        assert proc.poll() is None  # still waiting for the application to close
        sleeper.kill()
        sleeper.wait()
        out, err = proc.communicate(timeout=30)
        assert proc.returncode == 0, err  # it closed: the swap goes on
    finally:
        if sleeper.poll() is None:
            sleeper.kill()
    assert "<string>new</string>" in (p["dest"] / "Contents" / "Info.plist").read_text()
