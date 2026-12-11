"""V12.1: the helper the Mac application runs (strata.desktop).

Everything here runs on a fake copy of the repository in the test's own folder: desktop._repo is pointed at it, so no
build, no git command and no file of the real copy is touched. The build program is a stand-in (a small Python script
named pnpm, written into the test's folder) that writes a pretend build and records how it was called. The git tests use
real git on repositories made in the test's folder: an "origin" and a clone of it, so a fetch never leaves this computer.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

from strata import desktop

GIT = shutil.which("git") or "/usr/bin/git"
BACKEND = Path(__file__).resolve().parents[1]

PNPM = r'''#!{python}
"""A stand-in for pnpm: writes a pretend build. Never the real program."""
import json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
args = sys.argv[1:]
with open(os.path.join(here, "calls.jsonl"), "a") as f:
    f.write(json.dumps({"args": args, "cwd": os.getcwd(), "env": dict(os.environ)}) + "\n")
cfg = {}
if os.path.exists(os.path.join(here, "standin.json")):
    cfg = json.load(open(os.path.join(here, "standin.json")))
if args[:1] == ["install"]:
    if os.path.exists(os.path.join(here, "install_fails")):
        print("install went wrong", file=sys.stderr)
        sys.exit(1)
    os.makedirs(os.path.join(os.getcwd(), "node_modules", ".bin"), exist_ok=True)
    open(os.path.join(os.getcwd(), "node_modules", ".bin", "vite"), "w").close()
    sys.exit(0)
if os.path.exists(os.path.join(here, "build_fails")):
    print("vite: something in the sources is wrong", file=sys.stderr)
    sys.exit(1)
out = args[args.index("--outDir") + 1]
for name in cfg.get("touch", []):  # a source edited while the build runs
    os.utime(name, None)
os.makedirs(os.path.join(out, "assets"), exist_ok=True)
with open(os.path.join(out, "index.html"), "w") as f:
    f.write("<html>" + cfg.get("label", "build") + "</html>")
for name in cfg.get("assets", ["index-aaaa.js"]):
    with open(os.path.join(out, "assets", name), "w") as f:
        f.write("// " + name)
sys.exit(0)
'''

PAST = time.time() - 5000  # sources were written then


# ----------------------------------------------------------------------------- helpers
def _executable(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A fake copy of the repository, with the module pointed at it."""
    root = (tmp_path / "copy").resolve()
    root.mkdir()
    monkeypatch.setattr(desktop, "_repo", lambda: root)
    monkeypatch.delenv("STRATA_FRONTEND_DIST", raising=False)
    return root


def _frontend(root: Path, node_modules: bool = True) -> Path:
    fe = root / "frontend"
    (fe / "src").mkdir(parents=True)
    (fe / "src" / "main.ts").write_text("console.log('main')\n")
    (fe / "package.json").write_text('{"name": "pretend"}\n')
    (fe / "index.html").write_text("<html></html>\n")
    if node_modules:
        (fe / "node_modules" / ".bin").mkdir(parents=True)
        (fe / "node_modules" / ".bin" / "vite").write_text("")
    for p in (fe / "src" / "main.ts", fe / "package.json", fe / "index.html"):
        os.utime(p, (PAST, PAST))
    return fe


def _dist(root: Path, when: float, label: str = "old build", assets=("index-old.js",)) -> Path:
    dist = root / "frontend" / "dist"
    (dist / "assets").mkdir(parents=True, exist_ok=True)
    (dist / "index.html").write_text(f"<html>{label}</html>")
    for a in assets:
        (dist / "assets" / a).write_text("// " + a)
    os.utime(dist / "index.html", (when, when))
    return dist


class Standin:
    """The pnpm and node stand-ins, and what they were asked to do."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.pnpm = _executable(folder / "pnpm", PNPM.replace("{python}", sys.executable))
        self.node = _executable(folder / "node", "#!/bin/sh\nexit 0\n")

    def set(self, **cfg) -> None:
        (self.folder / "standin.json").write_text(json.dumps(cfg))

    def flag(self, name: str, on: bool = True) -> None:
        p = self.folder / name
        if on:
            p.write_text("yes")
        elif p.exists():
            p.unlink()

    def calls(self) -> list[dict]:
        p = self.folder / "calls.jsonl"
        return [json.loads(ln) for ln in p.read_text().splitlines()] if p.exists() else []


@pytest.fixture
def standin(tmp_path, monkeypatch):
    s = Standin((tmp_path / "tools").resolve())
    monkeypatch.setattr(desktop, "find_tool", lambda name: {"pnpm": s.pnpm, "node": s.node}.get(name))
    return s


def _stale(dist: Path) -> None:
    """Make the build older than the sources again."""
    os.utime(dist / "index.html", (PAST - 1000, PAST - 1000))


# ----------------------------------------------------------------------------- D1 interface without building
def test_interface_without_a_frontend_folder_is_missing_and_says_why(repo):
    st = desktop.interface()
    assert st["state"] == "missing" and st["ok"] is False
    assert "has no frontend folder" in st["detail"]


def test_interface_without_a_frontend_folder_but_with_a_build_is_current(repo):
    _dist(repo, PAST)
    st = desktop.interface()
    assert st["state"] == "current" and st["ok"] is True and st["detail"] == ""


def test_interface_newer_than_its_sources_is_current_and_nothing_is_run(repo, monkeypatch):
    _frontend(repo)
    _dist(repo, PAST + 100)
    ran = []
    monkeypatch.setattr(desktop, "_run", lambda *a, **k: ran.append(a) or (0, ""))
    monkeypatch.setattr(desktop, "find_tool", lambda name: ran.append(name))
    assert desktop.interface()["state"] == "current"
    assert ran == []


def test_interface_check_only_reports_stale_or_missing(repo, monkeypatch):
    _frontend(repo)
    ran = []
    monkeypatch.setattr(desktop, "_run", lambda *a, **k: ran.append(a) or (0, ""))
    assert desktop.interface(build=False)["state"] == "missing"
    _dist(repo, PAST - 100)
    st = desktop.interface(build=False)
    assert st["state"] == "stale" and st["ok"] is True
    assert ran == []


# ----------------------------------------------------------------------------- D2 building
def test_a_missing_interface_is_built_with_the_tool_in_a_clean_environment(repo, standin, monkeypatch):
    fe = _frontend(repo)
    monkeypatch.setenv("FAKE_PROVIDER_KEY", "planted-value-123")
    st = desktop.interface()
    assert st["state"] == "built" and st["ok"] is True
    assert (fe / "dist" / "index.html").is_file()
    calls = standin.calls()
    assert len(calls) == 1
    args = calls[0]["args"]
    assert args[:3] == ["exec", "vite", "build"] and args[3] == "--outDir" and args[5:] == ["--emptyOutDir"]
    assert Path(args[4]).parent == fe / "node_modules" / ".strata-build"
    assert Path(calls[0]["cwd"]).resolve() == fe
    env = calls[0]["env"]
    assert env.get("CI") == "1"
    assert env["PATH"].split(os.pathsep)[0] == str(standin.folder)
    assert "FAKE_PROVIDER_KEY" not in env
    assert "planted-value-123" not in json.dumps(env)
    # the build folder is gone; the build is in place
    assert not Path(args[4]).exists()


def test_a_build_just_made_is_current_and_the_tool_is_not_called_again(repo, standin):
    _frontend(repo)
    assert desktop.interface()["state"] == "built"
    assert desktop.interface()["state"] == "current"
    assert len(standin.calls()) == 1


# ----------------------------------------------------------------------------- D3 carried script files
def test_a_rebuild_keeps_the_script_files_of_the_build_before_for_one_more_build(repo, standin):
    fe = _frontend(repo)
    assets = fe / "dist" / "assets"
    standin.set(label="one", assets=["index-1111.js", "shared.css"])
    assert desktop.interface()["state"] == "built"
    _stale(fe / "dist")
    standin.set(label="two", assets=["index-2222.js", "shared.css"])
    assert desktop.interface()["state"] == "built"
    assert "two" in (fe / "dist" / "index.html").read_text()
    assert (assets / "index-1111.js").is_file() and (assets / "index-2222.js").is_file()
    assert (assets / desktop.CARRIED).read_text().split("\n") == ["index-1111.js"]
    _stale(fe / "dist")
    standin.set(label="three", assets=["index-3333.js", "shared.css"])
    assert desktop.interface()["state"] == "built"
    assert not (assets / "index-1111.js").exists()
    assert (assets / "index-2222.js").is_file() and (assets / "index-3333.js").is_file()
    assert (assets / desktop.CARRIED).read_text().split("\n") == ["index-2222.js"]


# ----------------------------------------------------------------------------- D4 a failed build
def test_a_failed_build_keeps_the_earlier_interface_and_is_not_tried_again_until_a_source_changes(repo, standin):
    fe = _frontend(repo)
    dist = _dist(repo, PAST - 100, label="the earlier one")
    standin.flag("build_fails")
    st = desktop.interface()
    assert st["state"] == "kept" and st["ok"] is True
    assert st["detail"].startswith("Building the interface failed")
    assert "something in the sources is wrong" in st["detail"]
    assert st["detail"].endswith("The interface built earlier is shown; it may be older than the code.")
    assert (dist / "index.html").read_text() == "<html>the earlier one</html>"
    assert (dist / "assets" / "index-old.js").is_file()
    assert len(standin.calls()) == 1
    again = desktop.interface()
    assert again["state"] == "kept" and "Not tried again until a source file or Node.js changes" in again["detail"]
    assert len(standin.calls()) == 1
    # a source file changes: tried again (and fails again)
    os.utime(fe / "src" / "main.ts", (PAST + 10, PAST + 10))
    assert desktop.interface()["state"] == "kept"
    assert len(standin.calls()) == 2
    # touched again, and the build works now: the memory of the failure is gone
    os.utime(fe / "src" / "main.ts", (PAST + 20, PAST + 20))
    standin.flag("build_fails", on=False)
    assert desktop.interface()["state"] == "built"
    assert not (fe / "node_modules" / ".strata-build" / "failed.json").exists()


def test_a_failed_build_with_no_earlier_one_is_missing(repo, standin):
    _frontend(repo)
    standin.flag("build_fails")
    st = desktop.interface()
    assert st["state"] == "missing" and st["ok"] is False
    assert st["detail"].endswith("There is no built interface to show.")
    assert not (repo / "frontend" / "dist").exists()


# ----------------------------------------------------------------------------- D5 no tools, no dependencies
@pytest.mark.parametrize("found", [{}, {"pnpm": True}, {"npm": True}])
def test_without_node_or_a_package_tool_nothing_is_run_and_nodejs_is_named(repo, monkeypatch, tmp_path, found):
    _frontend(repo)
    ran = []
    monkeypatch.setattr(desktop, "_run", lambda *a, **k: ran.append(a) or (0, ""))
    monkeypatch.setattr(desktop, "find_tool", lambda name: (tmp_path / name) if found.get(name) else None)
    st = desktop.interface()
    assert st["state"] == "missing" and "Node.js" in st["detail"]
    _dist(repo, PAST - 100)
    st = desktop.interface()
    assert st["state"] == "kept" and "Node.js" in st["detail"]
    assert st["detail"].endswith("The interface built earlier is shown; it may be older than the code.")
    assert ran == []


def test_missing_dependencies_are_installed_before_the_build(repo, standin):
    fe = _frontend(repo, node_modules=False)
    assert desktop.interface()["state"] == "built"
    calls = standin.calls()
    assert [c["args"][:2] for c in calls] == [["install", "--frozen-lockfile"], ["exec", "vite"]]
    assert Path(calls[0]["cwd"]).resolve() == fe and calls[0]["env"].get("CI") == "1"


def test_when_installing_fails_the_build_is_not_attempted(repo, standin):
    _frontend(repo, node_modules=False)
    standin.flag("install_fails")
    st = desktop.interface()
    assert st["state"] == "missing"
    assert st["detail"].startswith("Installing what the interface is built with failed") and "install went wrong" in st["detail"]
    assert [c["args"][0] for c in standin.calls()] == ["install"]


def test_a_failed_install_is_not_remembered_and_is_tried_again_once_it_works(repo, standin):
    fe = _frontend(repo, node_modules=False)
    standin.flag("install_fails")
    assert desktop.interface()["state"] == "missing"
    assert not (fe / "node_modules" / ".strata-build" / "failed.json").exists()
    st = desktop.interface()  # the sources did not change: tried again all the same (usually it was the network)
    assert st["state"] == "missing" and "Not tried again" not in st["detail"]
    standin.flag("install_fails", on=False)
    assert desktop.interface()["state"] == "built"
    assert [c["args"][0] for c in standin.calls()] == ["install", "install", "install", "exec"]


def test_a_node_modules_folder_without_the_build_program_is_installed_again(repo, standin):
    fe = _frontend(repo, node_modules=False)
    (fe / "node_modules" / ".strata-build").mkdir(parents=True)  # what a failed install used to leave behind
    assert desktop.interface()["state"] == "built"
    assert [c["args"][0] for c in standin.calls()] == ["install", "exec"]


# ----------------------------------------------------------------------------- D5a dependencies changed outside an update
def _marker(fe: Path) -> Path:
    return fe / "node_modules" / desktop.INSTALLED


def test_an_install_leaves_a_marker_and_a_package_json_changed_since_is_installed_before_the_build(repo, standin):
    fe = _frontend(repo, node_modules=False)
    assert desktop.interface()["state"] == "built"
    assert _marker(fe).read_text().strip() == desktop._dependency_hash(fe)
    (fe / "package.json").write_text('{"name": "pretend", "version": "2"}\n')  # pulled in a terminal
    os.utime(fe / "package.json", (PAST + 50, PAST + 50))
    assert desktop.interface()["state"] == "built"
    assert [c["args"][0] for c in standin.calls()] == ["install", "exec", "install", "exec"]
    assert _marker(fe).read_text().strip() == desktop._dependency_hash(fe)
    _stale(fe / "dist")
    assert desktop.interface()["state"] == "built"  # nothing changed since: built without installing
    assert [c["args"][0] for c in standin.calls()][4:] == ["exec"]


def test_a_lockfile_changed_after_a_remembered_failure_is_installed_and_the_build_tried_again(repo, standin):
    fe = _frontend(repo, node_modules=False)
    lock = fe / "pnpm-lock.yaml"
    lock.write_text("lock: 1\n")
    os.utime(lock, (PAST, PAST))
    assert desktop.interface()["state"] == "built"
    _stale(fe / "dist")
    standin.flag("build_fails")  # built on the old dependencies
    assert desktop.interface()["state"] == "kept"
    assert "Not tried again" in desktop.interface()["detail"]
    lock.write_text("lock: 2\n")  # new contents, the same time: the sources look unchanged
    os.utime(lock, (PAST, PAST))
    standin.flag("build_fails", on=False)
    assert desktop.interface()["state"] == "built"
    assert [c["args"][0] for c in standin.calls()] == ["install", "exec", "exec", "install", "exec"]


def test_a_failed_install_of_changed_dependencies_keeps_the_earlier_interface_and_builds_nothing(repo, standin):
    fe = _frontend(repo, node_modules=False)
    assert desktop.interface()["state"] == "built"
    earlier = (fe / "dist" / "index.html").read_text()
    (fe / "package.json").write_text('{"name": "pretend", "version": "2"}\n')
    os.utime(fe / "package.json", (PAST + 50, PAST + 50))
    standin.flag("install_fails")
    st = desktop.interface()
    assert st["state"] == "kept" and st["ok"] is True
    assert st["detail"].startswith("Installing what the interface is built with failed") and "install went wrong" in st["detail"]
    assert st["detail"].endswith("The interface built earlier is shown; it may be older than the code.")
    assert (fe / "dist" / "index.html").read_text() == earlier
    assert [c["args"][0] for c in standin.calls()] == ["install", "exec", "install"]
    assert _marker(fe).read_text().strip() != desktop._dependency_hash(fe), "the marker still names the old files"


@pytest.mark.parametrize("record", [".modules.yaml", ".package-lock.json", None])
@pytest.mark.parametrize("newer", [False, True])
def test_dependencies_installed_without_the_marker_are_installed_again_only_when_package_json_is_newer(repo, standin, record, newer):
    fe = _frontend(repo)  # installed by scripts/setup.sh or by hand: no marker
    modules = fe / "node_modules"
    if record:
        (modules / record).write_text("installed\n")
    os.utime(modules / record if record else modules, (PAST + 10, PAST + 10))
    if newer:
        os.utime(fe / "package.json", (PAST + 20, PAST + 20))
    assert desktop.interface()["state"] == "built"
    assert [c["args"][0] for c in standin.calls()] == (["install", "exec"] if newer else ["exec"])
    assert _marker(fe).read_text().strip() == desktop._dependency_hash(fe)


def test_the_check_installs_nothing_and_writes_no_marker(repo, standin):
    fe = _frontend(repo)
    (fe / "package.json").write_text('{"name": "pretend", "version": "2"}\n')  # newer than node_modules' record
    _dist(repo, PAST - 100)
    assert desktop.interface(build=False)["state"] == "stale"
    assert not _marker(fe).exists()
    _marker(fe).write_text("an older hash\n")
    assert desktop.interface(build=False)["state"] == "stale"
    assert _marker(fe).read_text() == "an older hash\n"
    assert standin.calls() == []


def test_a_build_that_ran_out_of_time_is_not_remembered(repo, standin, monkeypatch):
    fe = _frontend(repo)
    real = desktop._run
    times = []

    def run(cmd, cwd, env, seconds):
        if "vite" in [str(c) for c in cmd] and not times:
            times.append(1)
            return 124, "stopped after 900 s"
        return real(cmd, cwd, env, seconds)
    monkeypatch.setattr(desktop, "_run", run)
    st = desktop.interface()
    assert st["state"] == "missing" and "stopped after 900 s" in st["detail"]
    assert not (fe / "node_modules" / ".strata-build" / "failed.json").exists()
    assert desktop.interface()["state"] == "built"  # the same sources: tried again


# ----------------------------------------------------------------------------- D5b the time a build is stamped with
def test_a_build_is_stamped_with_the_time_of_its_sources_not_with_the_time_it_ended(repo, standin):
    fe = _frontend(repo)
    assert desktop.interface()["state"] == "built"
    index = fe / "dist" / "index.html"
    assert index.stat().st_mtime_ns == (fe / "src" / "main.ts").stat().st_mtime_ns
    assert desktop.interface(build=False)["state"] == "current"


def test_a_source_edited_while_the_build_runs_is_built_next_time(repo, standin):
    fe = _frontend(repo)
    standin.set(label="one", touch=[str(fe / "src" / "main.ts")])
    assert desktop.interface()["state"] == "built"
    assert desktop.interface(build=False)["state"] == "stale"
    standin.set(label="two")
    assert desktop.interface()["state"] == "built"
    assert "two" in (fe / "dist" / "index.html").read_text()
    assert desktop.interface()["state"] == "current"
    assert len(standin.calls()) == 2


# ----------------------------------------------------------------------------- D5c where the build is swapped in
def test_a_dist_that_is_a_link_keeps_its_link_and_the_folder_it_points_to_is_replaced(repo, standin, tmp_path):
    fe = _frontend(repo)
    target = (tmp_path / "elsewhere" / "built").resolve()
    _dist(repo, PAST - 100, label="the earlier one")
    shutil.move(str(fe / "dist"), str(target))
    (fe / "dist").symlink_to(target, target_is_directory=True)
    assert desktop.interface()["state"] == "built"
    assert (fe / "dist").is_symlink() and os.readlink(fe / "dist") == str(target)
    assert (target / "index.html").read_text() == "<html>build</html>"
    assert (target / "assets" / "index-old.js").is_file()  # carried for pages still open
    assert sorted(p.name for p in target.parent.iterdir()) == ["built"]
    assert desktop.interface()["state"] == "current"


def _exdev(monkeypatch, work: Path):
    """os.replace as it behaves when the build folder is on another volume than dist."""
    import errno
    real = os.replace

    def replace(src, dst, *a, **k):
        if Path(src).parent == work:
            raise OSError(errno.EXDEV, "Cross-device link")
        return real(src, dst, *a, **k)
    monkeypatch.setattr(os, "replace", replace)


def test_a_build_on_another_volume_is_copied_beside_dist_and_then_swapped_in(repo, standin, monkeypatch):
    fe = _frontend(repo)
    _dist(repo, PAST - 100, label="the earlier one")
    _exdev(monkeypatch, fe / "node_modules" / ".strata-build")
    assert desktop.interface()["state"] == "built"
    assert (fe / "dist" / "index.html").read_text() == "<html>build</html>"
    assert [p.name for p in fe.iterdir() if p.name.startswith(".dist")] == []
    assert [p.name for p in (fe / "node_modules" / ".strata-build").iterdir() if p.name.startswith("dist-")] == []


def test_a_copy_that_fails_keeps_the_previous_build_and_does_not_raise(repo, standin, monkeypatch):
    fe = _frontend(repo)
    _dist(repo, PAST - 100, label="the earlier one")
    _exdev(monkeypatch, fe / "node_modules" / ".strata-build")

    def full(src, dst, *a, **k):
        Path(dst).mkdir()
        (Path(dst) / "half").write_text("x")
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(shutil, "copytree", full)
    st = desktop.interface()
    assert st["state"] == "kept" and st["ok"] is True
    assert "could not be put in place" in st["detail"] and "No space left on device" in st["detail"]
    assert (fe / "dist" / "index.html").read_text() == "<html>the earlier one</html>"
    assert [p.name for p in fe.iterdir() if p.name.startswith(".dist")] == []


# ----------------------------------------------------------------------------- git repositories in the test's folder
class Repos:
    """An origin repository and a clone of it, both in the test's folder. The clone is the copy desktop looks at."""

    ID = ["-c", "user.name=Strata Test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false"]

    def __init__(self, base: Path):
        self.home = base / "home"
        self.home.mkdir()
        self.env = {"HOME": str(self.home), "PATH": "/usr/bin:/bin", "LC_ALL": "C", "GIT_CONFIG_NOSYSTEM": "1"}
        self.origin = base / "origin"
        self.clone = base / "clone"
        self.origin.mkdir()
        self.git(self.origin, "init", "-q", "-b", "main")
        self.write(self.origin, "README.md", "first\n")
        self.write(self.origin, "backend/strata/x.py", "X = 1\n")
        self.write(self.origin, "macos/Sources/App.swift", "// app\n")
        self.commit(self.origin, "First version")
        self.git(base, "clone", "-q", str(self.origin), str(self.clone))

    def git(self, where: Path, *args: str) -> str:
        assert not str(where.resolve()).startswith(str(BACKEND.parent) + os.sep), "git only in the test's folder"
        r = subprocess.run([GIT, "-C", str(where), *self.ID, *args], capture_output=True, text=True, env=self.env, timeout=30)
        assert r.returncode == 0, r.stderr
        return r.stdout.strip()

    @staticmethod
    def write(where: Path, name: str, text: str) -> None:
        p = where / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def commit(self, where: Path, subject: str, **files: str) -> None:
        for name, text in files.items():
            self.write(where, name.replace("__", "/"), text)
        self.git(where, "add", "-A")
        self.git(where, "commit", "-q", "-m", subject)

    def head(self, where: Path) -> str:
        return self.git(where, "rev-parse", "HEAD")


@pytest.fixture
def repos(tmp_path, monkeypatch):
    r = Repos(tmp_path.resolve())
    monkeypatch.setenv("HOME", str(r.home))  # git started by desktop reads no configuration of this computer's user
    monkeypatch.delenv("STRATA_FRONTEND_DIST", raising=False)
    monkeypatch.setattr(desktop, "_repo", lambda: r.clone)
    return r


# ----------------------------------------------------------------------------- D6 git_state
def test_a_copy_equal_to_its_origin_is_current(repos):
    st = desktop.git_state(fetch=True)
    assert st["state"] == "current" and st["action"] is None and st["reached"] is True
    assert (st["ahead"], st["behind"]) == (0, 0) and "the same as GitHub's" in st["sentence"]


def test_a_copy_behind_its_origin_offers_the_update_and_lists_the_change(repos):
    repos.commit(repos.origin, "Add the second thing", **{"backend__strata__y.py": "Y = 2\n"})
    st = desktop.git_state(fetch=True)
    assert st["state"] == "behind" and st["action"] == "update"
    assert st["behind"] == 1 and st["ahead"] == 0
    assert st["incoming"] == ["Add the second thing"]
    assert st["upstream"] == "origin/main" and st["branch"] == "main"
    assert "1 change this copy does not have" in st["sentence"]


def test_a_copy_with_a_local_commit_not_pushed_is_ahead(repos):
    repos.commit(repos.clone, "Local work", **{"notes.md": "mine\n"})
    st = desktop.git_state(fetch=True)
    assert st["state"] == "ahead" and st["action"] is None and st["ahead"] == 1


def test_a_copy_ahead_and_behind_has_diverged_and_is_not_updated(repos):
    repos.commit(repos.clone, "Local work", **{"notes.md": "mine\n"})
    repos.commit(repos.origin, "Their work", **{"theirs.md": "theirs\n"})
    st = desktop.git_state(fetch=True)
    assert st["state"] == "diverged" and st["action"] is None


def test_a_copy_behind_with_an_edited_file_is_not_updated_but_an_untracked_file_does_not_block(repos):
    repos.commit(repos.origin, "Their work", **{"theirs.md": "theirs\n"})
    (repos.clone / "scratch.txt").write_text("untracked\n")
    assert desktop.git_state(fetch=True)["state"] == "behind"
    (repos.clone / "README.md").write_text("edited here\n")
    st = desktop.git_state(fetch=True)
    assert st["state"] == "behind_dirty" and st["action"] is None and st["changed_files"] == 1


def test_a_copy_behind_on_another_branch_is_not_updated(repos):
    repos.git(repos.clone, "switch", "-q", "-c", "feature", "--track", "origin/main")
    repos.commit(repos.origin, "Their work", **{"theirs.md": "theirs\n"})
    st = desktop.git_state(fetch=True)
    assert st["state"] == "other_branch" and st["action"] is None and "feature" in st["sentence"]


def test_a_copy_following_another_repository_than_expected_is_not_updated(repos):
    repos.commit(repos.origin, "Their work", **{"theirs.md": "theirs\n"})
    st = desktop.git_state(fetch=True, expect_remote="https://github.com/somebody/other-project.git")
    assert st["state"] == "other_remote" and st["action"] is None
    st = desktop.git_state(fetch=True, expect_remote=str(repos.origin))
    assert st["state"] == "behind" and st["action"] == "update"


def test_two_spellings_of_one_github_repository_are_the_same_remote():
    assert desktop._same_remote("https://github.com/a/b.git", "git@github.com:a/b")
    assert desktop._same_remote("ssh://git@github.com/a/b", "https://github.com/A/B/")
    assert not desktop._same_remote("https://github.com/a/b.git", "git@github.com:a/c")
    assert not desktop._same_remote("https://github.com/a/b", "https://gitlab.com/a/b")


def test_a_folder_that_is_not_a_repository_is_not_git(tmp_path, monkeypatch):
    plain = (tmp_path / "plain").resolve()
    plain.mkdir()
    monkeypatch.setattr(desktop, "_repo", lambda: plain)
    st = desktop.git_state(fetch=True)
    assert st["state"] == "not_git" and st["action"] is None


def test_a_repository_without_upstream_has_nothing_to_compare(repos, monkeypatch):
    alone = repos.home.parent / "alone"
    alone.mkdir()
    repos.git(alone, "init", "-q", "-b", "main")
    repos.commit(alone, "Only commit", **{"a.txt": "a\n"})
    monkeypatch.setattr(desktop, "_repo", lambda: alone)
    st = desktop.git_state(fetch=True)
    assert st["state"] == "no_upstream" and st["action"] is None


def test_an_unreachable_origin_says_github_could_not_be_reached_and_does_not_raise(repos):
    shutil.rmtree(repos.origin)
    st = desktop.git_state(fetch=True)
    assert st["reached"] is False and st["state"] == "unknown" and st["action"] is None
    assert "GitHub could not be reached" in st["sentence"]


def test_an_unreachable_origin_after_an_earlier_fetch_still_reports_behind_and_says_so(repos):
    repos.commit(repos.origin, "Their work", **{"theirs.md": "theirs\n"})
    assert desktop.git_state(fetch=True)["state"] == "behind"
    shutil.rmtree(repos.origin)
    st = desktop.git_state(fetch=True)
    assert st["state"] == "behind" and st["reached"] is False
    assert "GitHub could not be reached just now" in st["sentence"]


# ----------------------------------------------------------------------------- D7 update
@pytest.fixture
def no_programs(monkeypatch):
    """update() runs pip and pnpm through _run, and builds the interface: both are recorded here instead."""
    ran: list[list[str]] = []
    monkeypatch.setattr(desktop, "_run", lambda cmd, cwd, env, seconds: ran.append([str(c) for c in cmd]) or (0, ""))
    monkeypatch.setattr(desktop, "interface", lambda build=True: {"state": "current", "detail": ""})
    return ran


def _refused(repos, ran):
    before = repos.head(repos.clone)
    out = desktop.update()
    assert out["changed"] is False and out["ok"] is False and out["rebuild_app"] is False
    assert out["sentence"].startswith("Nothing was changed.")
    assert repos.head(repos.clone) == before
    assert ran == []


def test_update_refuses_a_copy_that_is_current(repos, no_programs):
    _refused(repos, no_programs)


def test_update_refuses_a_copy_that_is_ahead(repos, no_programs):
    repos.commit(repos.clone, "Local work", **{"notes.md": "mine\n"})
    _refused(repos, no_programs)


def test_update_refuses_a_copy_that_has_diverged(repos, no_programs):
    repos.commit(repos.clone, "Local work", **{"notes.md": "mine\n"})
    repos.commit(repos.origin, "Their work", **{"theirs.md": "theirs\n"})
    _refused(repos, no_programs)


def test_update_refuses_a_copy_with_edited_files(repos, no_programs):
    repos.commit(repos.origin, "Their work", **{"theirs.md": "theirs\n"})
    (repos.clone / "README.md").write_text("edited here\n")
    _refused(repos, no_programs)
    assert (repos.clone / "README.md").read_text() == "edited here\n"


def test_update_refuses_a_copy_on_another_branch(repos, no_programs):
    repos.git(repos.clone, "switch", "-q", "-c", "feature", "--track", "origin/main")
    repos.commit(repos.origin, "Their work", **{"theirs.md": "theirs\n"})
    _refused(repos, no_programs)


def test_update_refuses_a_copy_following_another_repository(repos, no_programs):
    repos.commit(repos.origin, "Their work", **{"theirs.md": "theirs\n"})
    before = repos.head(repos.clone)
    out = desktop.update(expect_remote="https://github.com/somebody/other-project")
    assert out["changed"] is False and repos.head(repos.clone) == before and no_programs == []


def test_update_refuses_a_folder_that_is_not_a_repository(tmp_path, monkeypatch, no_programs):
    plain = (tmp_path / "plain").resolve()
    plain.mkdir()
    monkeypatch.setattr(desktop, "_repo", lambda: plain)
    out = desktop.update()
    assert out["changed"] is False and out["ok"] is False and no_programs == []


def test_update_fast_forwards_and_keeps_untracked_files_without_installing_anything(repos, no_programs):
    repos.commit(repos.origin, "Change the engine", **{"backend__strata__x.py": "X = 2\n", "macos__README.md": "about\n"})
    (repos.clone / "my-notes.txt").write_text("mine\n")
    out = desktop.update()
    assert out["ok"] is True and out["changed"] is True and out["rebuild_app"] is False
    assert repos.head(repos.clone) == repos.head(repos.origin)
    assert (repos.clone / "backend" / "strata" / "x.py").read_text() == "X = 2\n"
    assert (repos.clone / "my-notes.txt").read_text() == "mine\n"
    assert [s["name"] for s in out["steps"]] == ["Fetch the new version", "Build the interface"]
    assert all(s["ok"] for s in out["steps"])
    assert no_programs == []


@pytest.mark.parametrize("path", ["macos/Sources/App.swift", "macos/icon/icon.svg", "macos/build.sh"])
def test_update_asks_for_the_app_to_be_rebuilt_when_its_sources_change(repos, no_programs, path):
    repos.commit(repos.origin, "Change the application", **{path.replace("/", "__"): "// changed\n"})
    out = desktop.update()
    assert out["changed"] is True and out["rebuild_app"] is True


class Programs:
    """update() starts pip, uv, pnpm and npm through _run: recorded here, never started. `fail` maps a word of the command
    line to the (code, output) that command gives; everything else succeeds."""

    def __init__(self):
        self.ran: list[list[str]] = []
        self.fail: dict[str, tuple[int, str]] = {}
        self.built: list[bool] = []
        self.build_answer = {"state": "current", "detail": ""}

    def run(self, cmd, cwd, env, seconds):
        cmd = [str(c) for c in cmd]
        self.ran.append(cmd)
        for word, answer in self.fail.items():
            if word in cmd or word in " ".join(cmd):
                return answer
        return 0, ""

    def interface(self, build=True):
        self.built.append(build)
        return dict(self.build_answer)


@pytest.fixture
def programs(monkeypatch, tmp_path):
    p = Programs()
    monkeypatch.setattr(desktop, "_run", p.run)
    monkeypatch.setattr(desktop, "interface", p.interface)
    tools = Standin((tmp_path / "tools").resolve())
    p.tools = {"pnpm": tools.pnpm, "node": tools.node}
    monkeypatch.setattr(desktop, "find_tool", lambda name: p.tools.get(name))
    return p


def _steps(out) -> list[tuple[str, bool]]:
    return [(s["name"], s["ok"]) for s in out["steps"]]


def _put_back(out, repos, before) -> None:
    """An update whose install step failed is not applied: the copy is back at its commit and says so (V13, macos-app-2)."""
    assert out["ok"] is False and out["changed"] is False and out["put_back"] is True and out["rebuild_app"] is False
    assert out["steps"][-1] == {"name": "Put this copy back as it was", "ok": True, "detail": f"back at {before[:7]}"}
    assert out["sentence"].startswith("The update was not applied:") and f"put back to the version it had ({before[:7]})" in out["sentence"]
    assert repos.head(repos.clone) == before


def test_update_installs_when_the_dependency_files_change(repos, programs):
    repos.commit(repos.origin, "Dependencies", **{"frontend__pnpm-lock.yaml": "lock: 2\n", "backend__pyproject.toml": "[project]\nname = 'y'\n"})
    out = desktop.update()
    assert out["ok"] is True and out["changed"] is True
    probe, pip, pnpm = programs.ran
    assert probe == [sys.executable, "-m", "pip", "--version"]
    assert pip[:4] == [sys.executable, "-m", "pip", "install"] and pip[-2] == "-e" and pip[-1].startswith("backend")
    assert pnpm == [str(programs.tools["pnpm"]), "install", "--frozen-lockfile"]
    assert _steps(out) == [("Fetch the new version", True), ("Install what the engine needs", True),
                           ("Install what the interface is built with", True), ("Build the interface", True)]
    # there is no node_modules in this copy: the dependencies are installed all the same
    assert not (repos.clone / "frontend" / "node_modules").exists()


@pytest.mark.parametrize("fails", [False, True])
def test_update_marks_what_the_interface_dependencies_were_installed_from(repos, programs, fails):
    if fails:
        programs.fail["--frozen-lockfile"] = (1, "ERR_PNPM_FETCH_404\n")
    modules = repos.clone / "frontend" / "node_modules"
    modules.mkdir(parents=True)  # installed before, and not tracked
    repos.commit(repos.origin, "Interface dependencies", **{"frontend__pnpm-lock.yaml": "lock: 5\n", "frontend__package.json": "{}\n"})
    assert desktop.update()["ok"] is not fails
    marker = modules / desktop.INSTALLED
    if fails:
        assert not marker.exists()
    else:
        assert marker.read_text().strip() == desktop._dependency_hash(repos.clone / "frontend")


def test_update_installs_the_engine_with_uv_when_this_environment_has_no_pip(repos, programs, tmp_path):
    uv = _executable(tmp_path / "uvbin" / "uv", "#!/bin/sh\nexit 0\n")
    programs.tools["uv"] = uv
    programs.fail["--version"] = (1, "No module named pip")
    repos.commit(repos.origin, "Engine dependencies", **{"backend__pyproject.toml": "[project]\nname = 'y'\n"})
    out = desktop.update()
    assert out["ok"] is True
    cmd = programs.ran[-1]
    assert cmd[:4] == [str(uv), "pip", "install", "--quiet"] and cmd[4:6] == ["-p", sys.executable]
    assert cmd[-2] == "-e" and cmd[-1].startswith("backend")


def test_update_without_pip_or_uv_says_no_installer_was_found(repos, programs):
    programs.fail["--version"] = (1, "No module named pip")
    before = repos.head(repos.clone)
    repos.commit(repos.origin, "Engine dependencies", **{"backend__pyproject.toml": "[project]\nname = 'y'\n"})
    out = desktop.update()
    _put_back(out, repos, before)
    assert _steps(out) == [("Fetch the new version", True), ("Install what the engine needs", False), ("Put this copy back as it was", True)]
    assert "No installer was found for this Python environment" in out["steps"][1]["detail"]
    assert len(programs.ran) == 1  # only the question whether pip is there


def test_update_installs_the_interface_dependencies_with_npm_when_there_is_no_pnpm(repos, programs, tmp_path):
    npm = _executable(tmp_path / "npmbin" / "npm", "#!/bin/sh\nexit 0\n")
    programs.tools = {"npm": npm, "node": programs.tools["node"]}
    repos.commit(repos.origin, "Interface dependencies", **{"frontend__package.json": '{"name": "two"}\n'})
    out = desktop.update()
    assert out["ok"] is True
    assert programs.ran == [[str(npm), "ci"]]


@pytest.mark.parametrize("tools", [{}, {"pnpm": True}, {"npm": True}, {"node": True}])
def test_update_without_node_or_a_package_tool_fails_that_step_and_builds_nothing(repos, programs, tools):
    programs.tools = {k: v for k, v in programs.tools.items() if tools.get(k)}
    before = repos.head(repos.clone)
    repos.commit(repos.origin, "Interface dependencies", **{"frontend__pnpm-lock.yaml": "lock: 3\n"})
    out = desktop.update()
    _put_back(out, repos, before)
    assert _steps(out) == [("Fetch the new version", True), ("Install what the interface is built with", False), ("Put this copy back as it was", True)]
    assert "Node.js" in out["steps"][1]["detail"]
    assert programs.ran == [] and programs.built == []


# ----------------------------------------------------------------------------- D7b update when a step fails
def test_update_whose_merge_fails_changes_nothing_and_says_so(repos, programs, monkeypatch):
    repos.commit(repos.origin, "Their work", **{"theirs.md": "theirs\n"})
    before = repos.head(repos.clone)
    real = desktop._git

    def git(*args, **kw):
        if args[:1] == ("merge",):
            return 128, "fatal: Not possible to fast-forward, aborting."
        return real(*args, **kw)
    monkeypatch.setattr(desktop, "_git", git)
    out = desktop.update()
    assert out["ok"] is False and out["changed"] is False and out["rebuild_app"] is False
    assert _steps(out) == [("Fetch the new version", False)]
    assert "Not possible to fast-forward" in out["steps"][0]["detail"]
    # git's own reason is in the sentence the application shows, not only in the steps it logs (V13, macos-app-6)
    assert out["sentence"] == "The new version could not be applied (fatal: Not possible to fast-forward, aborting.); this copy is unchanged."
    assert repos.head(repos.clone) == before and programs.ran == [] and programs.built == []


def test_update_whose_engine_install_fails_puts_the_copy_back_and_offers_the_update_again(repos, programs):
    # macos-app-2: the copy used to stay on the new code with the old packages (an engine that cannot start), and a second
    # Update found it "the same as GitHub's" and never asked the installer again
    programs.fail["install"] = (1, "ERROR: could not find a version that satisfies the requirement\n")
    before = repos.head(repos.clone)
    repos.commit(repos.origin, "Engine dependencies", **{"backend__pyproject.toml": "[project]\nname = 'y'\n"})
    out = desktop.update()
    _put_back(out, repos, before)
    assert _steps(out) == [("Fetch the new version", True), ("Install what the engine needs", False), ("Put this copy back as it was", True)]
    assert "could not find a version" in out["steps"][1]["detail"] and "could not find a version" in out["sentence"]
    assert programs.built == []
    assert desktop.git_state(fetch=False)["action"] == "update"
    del programs.fail["install"]  # the network is back: the next Update installs and is applied
    again = desktop.update()
    assert again["ok"] is True and again["changed"] is True and repos.head(repos.clone) == repos.head(repos.origin)
    assert ("Install what the engine needs", True) in _steps(again)


def test_update_whose_put_back_fails_says_exactly_what_is_left_to_do(repos, programs, monkeypatch):
    programs.fail["install"] = (1, "ERROR: network unreachable\n")
    before = repos.head(repos.clone)
    repos.commit(repos.origin, "Engine dependencies", **{"backend__pyproject.toml": "[project]\nname = 'y'\n"})
    real = desktop._git

    def git(*args, **kw):
        if args[:1] == ("reset",):
            return 128, "fatal: Entry 'x' not uptodate. Cannot merge."
        return real(*args, **kw)
    monkeypatch.setattr(desktop, "_git", git)
    out = desktop.update()
    assert out["ok"] is False and out["changed"] is True and out["put_back"] is False
    assert out["steps"][-1]["name"] == "Put this copy back as it was" and out["steps"][-1]["ok"] is False
    assert "network unreachable" in out["sentence"] and f"git reset --keep {before[:7]}" in out["sentence"]


def test_update_whose_interface_install_fails_does_not_build_on_the_old_dependencies(repos, programs):
    programs.fail["--frozen-lockfile"] = (1, "ERR_PNPM_FETCH_404 the registry could not be reached\n")
    before = repos.head(repos.clone)
    repos.commit(repos.origin, "Interface dependencies", **{"frontend__pnpm-lock.yaml": "lock: 4\n"})
    out = desktop.update()
    _put_back(out, repos, before)
    assert _steps(out) == [("Fetch the new version", True), ("Install what the interface is built with", False), ("Put this copy back as it was", True)]
    assert "registry could not be reached" in out["steps"][1]["detail"]
    assert programs.built == []


def test_update_whose_interface_build_fails_says_a_step_failed(repos, programs):
    programs.build_answer = {"state": "kept", "detail": "Building the interface failed (vite: something is wrong)."}
    repos.commit(repos.origin, "Interface", **{"frontend__src__main.ts": "console.log(2)\n"})
    out = desktop.update()
    # the engine can start on the new code (nothing it needs failed): the copy stays forward and the sentence names the step
    assert out["ok"] is False and out["changed"] is True and "put_back" not in out
    assert out["sentence"].startswith("The new version is in place and the engine can start, but the interface could not be built")
    assert "vite: something is wrong" in out["sentence"]
    assert _steps(out) == [("Fetch the new version", True), ("Build the interface", False)]
    assert out["steps"][1]["detail"].startswith("Building the interface failed")


# ----------------------------------------------------------------------------- D7c files of the owner's in the way
@pytest.mark.parametrize("ignored", [True, False])
def test_update_refuses_when_the_new_version_adds_a_file_where_this_copy_has_an_untracked_one(repos, programs, ignored):
    repos.commit(repos.origin, "Add settings", **{"config__local.toml": "theirs\n", "theirs.md": "theirs\n"})
    if ignored:
        (repos.clone / ".git" / "info" / "exclude").write_text("config/\n")
    (repos.clone / "config").mkdir()
    (repos.clone / "config" / "local.toml").write_text("mine\n")
    before = repos.head(repos.clone)
    out = desktop.update()
    assert out["ok"] is False and out["changed"] is False and out["rebuild_app"] is False and out["steps"] == []
    assert "config/local.toml" in out["sentence"] and "Move them away first" in out["sentence"]
    assert out["sentence"].startswith("Nothing was changed.")
    assert (repos.clone / "config" / "local.toml").read_text() == "mine\n"
    assert repos.head(repos.clone) == before and programs.ran == []


def test_update_refuses_when_the_new_version_moves_a_file_to_where_this_copy_has_an_ignored_one(repos, programs):
    (repos.origin / "config").mkdir()
    repos.git(repos.origin, "mv", "README.md", "config/local.toml")
    repos.git(repos.origin, "commit", "-q", "-m", "Move the readme")
    repos.git(repos.clone, "fetch", "-q")
    assert repos.git(repos.clone, "diff", "--name-status", "HEAD", "origin/main").startswith("R"), "git sees a rename"
    (repos.clone / ".git" / "info" / "exclude").write_text("config/\n")
    (repos.clone / "config").mkdir()
    (repos.clone / "config" / "local.toml").write_text("mine\n")
    before = repos.head(repos.clone)
    out = desktop.update()
    assert out["ok"] is False and out["changed"] is False and out["steps"] == []
    assert "config/local.toml" in out["sentence"] and "Move them away first" in out["sentence"]
    assert (repos.clone / "config" / "local.toml").read_text() == "mine\n"
    assert repos.head(repos.clone) == before and programs.ran == []


def test_update_names_at_most_three_files_in_the_way(repos, programs):
    names = [f"extra/f{i}.txt" for i in range(5)]
    repos.commit(repos.origin, "Add five", **{n.replace("/", "__"): "theirs\n" for n in names})
    (repos.clone / "extra").mkdir()
    for n in names:
        (repos.clone / n).write_text("mine\n")
    out = desktop.update()
    assert out["changed"] is False
    assert sum(n in out["sentence"] for n in names) == 3 and "(and 2 more)" in out["sentence"]


def test_update_with_a_file_of_the_same_name_elsewhere_or_a_tracked_folder_goes_ahead(repos, programs):
    repos.commit(repos.origin, "Add a module", **{"backend__strata__z.py": "Z = 1\n"})
    (repos.clone / "z.py").write_text("mine, elsewhere\n")
    out = desktop.update()
    assert out["ok"] is True and out["changed"] is True
    assert (repos.clone / "z.py").read_text() == "mine, elsewhere\n"


# ----------------------------------------------------------------------------- D7d one update at a time
def _hold_update_lock(repos):
    import fcntl
    f = open(repos.clone / ".git" / desktop.UPDATE_LOCK, "a")
    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    return f


def test_an_update_while_another_runs_changes_nothing_and_says_it_is_busy(repos, programs):
    repos.commit(repos.origin, "Their work", **{"theirs.md": "theirs\n"})
    before = repos.head(repos.clone)
    with _hold_update_lock(repos):
        out = desktop.update()
        assert out == {"ok": False, "state": "busy", "steps": [], "changed": False, "rebuild_app": False,
                       "sentence": "An update of this copy of Strata is already running."}
        assert repos.head(repos.clone) == before and programs.ran == []
    out = desktop.update()  # the lock was let go: this one runs
    assert out["ok"] is True and repos.head(repos.clone) == repos.head(repos.origin)


def test_where_and_updates_say_whether_an_update_is_running(repos, data_folder):
    assert desktop.where()["updating"] is False  # no lock file yet
    assert desktop.updates(fetch=False)["updating"] is False
    with _hold_update_lock(repos):
        assert desktop.where()["updating"] is True
        assert desktop.updates(fetch=False)["updating"] is True
    assert desktop.where()["updating"] is False  # the file stays; nobody holds it
    assert desktop.updates(fetch=False)["updating"] is False


def test_update_takes_the_lock_for_its_whole_run(repos, programs, monkeypatch):
    repos.commit(repos.origin, "Their work", **{"theirs.md": "theirs\n"})
    seen = []
    programs.interface = lambda build=True: seen.append(desktop.updating()) or {"state": "current", "detail": ""}
    monkeypatch.setattr(desktop, "interface", programs.interface)
    assert desktop.update()["ok"] is True
    assert seen == [True]  # seen from another open file while the update ran
    assert desktop.updating() is False


def test_a_copy_without_a_git_folder_has_no_update_lock(repo, data_folder):
    assert desktop._update_lock_file() is None
    assert desktop.where()["updating"] is False


# ----------------------------------------------------------------------------- D8 updates
def _iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def test_updates_lists_copy_engine_interface_and_app_in_that_order(repos):
    out = desktop.updates(fetch=False)
    assert out["ok"] is True
    assert [it["key"] for it in out["items"]] == ["copy", "engine", "interface", "app"]


def test_updates_for_an_engine_started_in_a_terminal_offers_no_update_and_no_restart(repos):
    repos.commit(repos.origin, "Their work", **{"theirs.md": "theirs\n"})
    os.utime(repos.clone / "backend" / "strata" / "x.py", None)
    out = desktop.updates(engine_started=_iso(time.time() - 3600), external=True)
    items = {it["key"]: it for it in out["items"]}
    assert all(it["action"] not in ("update", "restart") for it in out["items"])
    assert items["copy"]["state"] == "behind"
    assert items["copy"]["sentence"].endswith("stop it there first, and the application can update this copy.")
    assert items["engine"]["state"] == "restart_needed"
    # the same copy seen by an engine the application started does offer both
    out = desktop.updates(engine_started=_iso(time.time() - 3600))
    items = {it["key"]: it for it in out["items"]}
    assert items["copy"]["action"] == "update" and items["engine"]["action"] == "restart"
    assert "stop it there first" not in items["copy"]["sentence"]


# ----------------------------------------------------------------------------- D9 engine_state
def _code(root: Path, when: float) -> Path:
    p = root / "backend" / "strata" / "core" / "thing.py"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("A = 1\n")
    os.utime(p, (when, when))
    return p


def test_engine_state_without_a_start_time_is_unknown(repo):
    assert desktop.engine_state(None)["state"] == "unknown"
    assert desktop.engine_state("")["state"] == "unknown"


def test_engine_started_after_every_source_file_is_current(repo):
    _code(repo, PAST)
    st = desktop.engine_state(_iso(PAST + 60))
    assert st["state"] == "current" and st["action"] is None


def test_engine_started_before_a_source_file_changed_needs_a_restart(repo):
    p = _code(repo, PAST)
    os.utime(p, (PAST + 120, PAST + 120))
    st = desktop.engine_state(_iso(PAST + 60))
    assert st["state"] == "restart_needed" and st["action"] == "restart"
    assert "Restart Strata" in st["sentence"]
    st = desktop.engine_state(_iso(PAST + 60), external=True)
    assert st["state"] == "restart_needed" and st["action"] is None
    assert "from a terminal" in st["sentence"] and "restart it there" in st["sentence"]


def test_engine_state_ignores_compiled_files(repo):
    _code(repo, PAST)
    cache = repo / "backend" / "strata" / "__pycache__" / "thing.py"
    cache.parent.mkdir()
    cache.write_text("")
    assert desktop.engine_state(_iso(PAST + 60))["state"] == "current"


def test_engine_state_with_a_time_that_cannot_be_read_is_unknown(repo):
    st = desktop.engine_state("not a time")
    assert st["state"] == "unknown" and st["action"] is None


# ----------------------------------------------------------------------------- D10 stamp and app_state
def _app_sources(root: Path) -> Path:
    src = root / "macos" / "Sources"
    src.mkdir(parents=True)
    (src / "x.swift").write_text("let a = 1\n")
    (root / "macos" / "build.sh").write_text("#!/bin/sh\n")
    return src


def test_stamp_is_empty_without_application_sources(repo):
    assert desktop.stamp() == ""


def test_stamp_is_stable_and_follows_every_change_of_the_sources(repo):
    src = _app_sources(repo)
    first = desktop.stamp()
    assert len(first) == 16 and desktop.stamp() == first
    (src / ".DS_Store").write_bytes(b"\0\1finder")
    assert desktop.stamp() == first
    (src / "x.swift").write_text("let a = 2\n")
    byte = desktop.stamp()
    assert byte != first
    (src / "x.swift").write_text("let a = 1\n")
    assert desktop.stamp() == first
    (src / "y.swift").write_text("let b = 1\n")
    added = desktop.stamp()
    assert added not in (first, byte)
    (src / "y.swift").rename(src / "z.swift")
    assert desktop.stamp() not in (first, byte, added)


def test_app_state_compares_the_installed_stamp_with_the_sources(repo):
    assert desktop.app_state("abc")["state"] == "unknown"  # no sources
    _app_sources(repo)
    now = desktop.stamp()
    assert desktop.app_state(None)["state"] == "unknown"
    assert desktop.app_state("")["state"] == "unknown"
    assert desktop.app_state(now)["state"] == "current"
    st = desktop.app_state("0123456789abcdef")
    assert st["state"] == "rebuild_needed" and st["action"] == "rebuild"


# ----------------------------------------------------------------------------- D11 _tidy
@pytest.fixture
def someone(tmp_path, monkeypatch):
    home = tmp_path / "Users" / "pretendowner"
    home.mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USER", "pretendowner")
    return home


@pytest.mark.parametrize("line,gone", [
    ("the key is s3cr3t-configured-value here", "s3cr3t-configured-value"),
    ("sent sk-ant-api03-abcdefGHIJKL_1234 to the provider", "sk-ant-api03-abcdefGHIJKL_1234"),
    ("token a1b2c3d4e5f6g7h8i9j0k1l2m3n4 in the header", "a1b2c3d4e5f6g7h8i9j0k1l2m3n4"),
    ("Authorization: Bearer xyz", "xyz"),
    ("ALPACA_API_SECRET=abc", "abc"),
    ("mail from owner.name@example.com today", "owner.name@example.com"),
    ("GET https://example.com/data?apikey=1234&symbol=SPY", "apikey=1234"),
])
def test_tidy_removes_credentials_addresses_and_query_strings(someone, line, gone):
    out = desktop._tidy(line, ["s3cr3t-configured-value"])
    assert gone not in out
    assert "[removed]" in out or "…" in out


def test_tidy_writes_the_home_folder_and_the_user_name_plainly(someone):
    out = desktop._tidy(f"opened {someone}/Coding/strata/data as pretendowner")
    assert out == "opened ~/Coding/strata/data as (user)"


@pytest.mark.parametrize("line", [
    "The engine was started at 09:30 and answered 12 questions.",
    "result 48f1880a8146 was stored",
    "~/Coding/strata/frontend/dist/index.html",
    "engine 7.0.3, Python 3.12.4",
])
def test_tidy_leaves_ordinary_text_alone(someone, line):
    assert desktop._tidy(line, ["s3cr3t-configured-value"]) == line


@pytest.mark.parametrize("line,gone", [
    ("refresh failed for eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.SflKxwRJSMeKKF2QT4fwpM", "eyJ"),
    ("refresh failed for eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.SflKxwRJSMeKKF2QT4fwpM", "SflKxwRJSMeKKF2QT4fwpM"),
    ("aws secret wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY", "K7MDENG"),
    ("base64 aGVsbG8gd29ybGQgdGhpcyBpcyBhIHRlc3Q+9/Ab== in the file", "aGVsbG8gd29ybGQ"),
    ("ValueError: invalid key 3f9a8c7d6e5b4a39281706f5e4d3c2b1a0.", "3f9a8c7d6e5b4a39281706f5e4d3c2b1a0"),
    ("refused (3f9a8c7d6e5b4a39281706f5e4d3c2b1a0) twice", "3f9a8c7d6e5b4a39281706f5e4d3c2b1a0"),
    ("refused 3f9a8c7d6e5b4a39281706f5e4d3c2b1a0, twice", "3f9a8c7d6e5b4a39281706f5e4d3c2b1a0"),
    ("refused '3f9a8c7d6e5b4a39281706f5e4d3c2b1a0' twice", "3f9a8c7d6e5b4a39281706f5e4d3c2b1a0"),
    ('body {"password": "hunter2hunter2"}', "hunter2"),
    ("settings {'api_secret': 'abcdEFGHijkl'}", "abcdEFGHijkl"),
    ('ACCESS_TOKEN="two words"', "two words"),
    ("Authorization: Token opensesame please", "opensesame"),
    ("headers {'Authorization': 'Basic dXNlcjpwYXNz'}", "dXNlcjpwYXNz"),
    ("connected from Pretendowners-MacBook-Pro.local", "Pretendowner"),
    ("signed in as PRETENDOWNER", "PRETENDOWNER"),
])
def test_tidy_removes_the_shapes_of_secrets_that_used_to_get_through(someone, line, gone):
    out = desktop._tidy(line)
    assert gone not in out and gone.lower() not in out.lower()
    assert "[removed]" in out or "(user)" in out


def test_tidy_keeps_the_quotes_and_punctuation_around_what_it_removes(someone):
    assert desktop._tidy('{"password": "hunter2hunter2"}') == '{"password": "[removed]"}'
    assert desktop._tidy("invalid key 3f9a8c7d6e5b4a39281706f5e4d3c2b1a0.") == "invalid key [removed]."
    assert desktop._tidy("from Pretendowners-MacBook") == "from (user)s-MacBook"


def test_tidy_cuts_a_huge_line_first_and_says_so(someone):
    out = desktop._tidy("a" * 50_000 + " key=" + "b" * 10)
    assert len(out) < 2100 and out.endswith("…[cut]")
    start = time.monotonic()
    desktop._tidy(("x" * 30 + "/") * 10_000)
    desktop._tidy("a." * 50_000)
    assert time.monotonic() - start < 2


def test_tidy_works_line_by_line_on_text_of_several_lines(someone):
    out = desktop._tidy("first line\npassword: hunter2hunter2\nlast line")
    assert out == "first line\npassword: [removed]\nlast line"


@pytest.mark.parametrize("line", [
    'INFO:     127.0.0.1:52344 - "GET /api/health HTTP/1.1" 200 OK',
    '  File "~/Coding/strata/backend/strata/desktop.py", line 123, in interface',
    "Traceback (most recent call last):",
    "engine 7.1.0, Python 3.12.4, macOS 26.5.2",
    "This copy (91e254e) is the same as GitHub's.",
    "Updating 48f1880..91e254e",
    "2026-12-10T09:30:12.123456+00:00",
    "started 2026-12-10 09:30 UTC on port 8766",
    "~/Coding/strata/frontend/node_modules/.strata-build/dist-12345",
    "frontend/src/components/Chart3DViewer.tsx",
    "macos/Sources/Window/PanelsView2",
    "built frontend/dist/assets/index-B3x9fA2kLmQ7.js in 4.2 s",
    "strata-7.0.3-py3-none-any.whl was installed",
    "ModuleNotFoundError: No module named 'strata.api.routes_something_long'",
    "A newer Strata is on GitHub: 2 changes this copy does not have.",
])
def test_tidy_leaves_ordinary_lines_unchanged(someone, line):
    assert desktop._tidy(line) == line


# ----------------------------------------------------------------------------- D12 diagnostics
@pytest.fixture
def data_folder(tmp_path):
    from strata.config import get_settings, override_settings
    old = get_settings().data_dir
    folder = (tmp_path / "data").resolve()
    folder.mkdir(exist_ok=True)  # where() refuses a named data folder that is not there (V13, macos-app-4)
    override_settings(data_dir=folder)
    yield folder
    override_settings(data_dir=old)


@pytest.fixture
def no_claude(monkeypatch):
    """The diagnostics ask for the Claude Code program; the real one is never looked for or started here."""
    from strata.ai import claude_code as CC
    monkeypatch.setattr(CC, "find_program", lambda *a, **k: None)


def test_diagnostics_leave_out_credentials_addresses_and_the_home_folder(repo, data_folder, someone, no_claude, tmp_path):
    from strata.api import settings
    secret = "Zq7-configured-alpaca-value"
    settings.set_secret("ALPACA_API_SECRET", secret)
    home = str(someone)
    launcher = tmp_path / "launcher.log"
    engine = tmp_path / "engine.log"
    launcher.write_text("".join(f"launcher line {i}\n" for i in range(1, 41))
                        + f"read the key {secret} from the store\nmail to helper@example.org\nstarted in {home}/strata\nlauncher last line\n")
    engine.write_text(f"engine first line\nkey {secret}\nengine at {home}/Coding\nengine last line\n")
    text = desktop.diagnostics(str(launcher), str(engine), notes=["the window was opened twice"], lines=10)["text"]
    assert secret not in text and "helper@example.org" not in text and home not in text and "pretendowner" not in text
    for title in ("Installed", "Interface", "Claude Code", "This copy", "Application", "Application log (latest lines)", "Engine log (latest lines)"):
        assert "\n" + title + "\n" in text
    assert "  launcher last line" in text and "  engine last line" in text and "  engine first line" in text
    assert "  started in ~/strata" in text
    assert "the window was opened twice" in text
    assert "launcher line 30" not in text  # only the last ten lines of that log
    after = text.split("Application log (latest lines)\n", 1)[1].split("\n\nEngine log", 1)[0]
    assert len(after.splitlines()) == 10
    assert "Claude Code: not found" in text


def test_diagnostics_say_empty_for_a_log_that_does_not_exist(repo, data_folder, no_claude, tmp_path):
    text = desktop.diagnostics(str(tmp_path / "nothing.log"), None)["text"]
    assert text.count("  (empty)") == 2


def test_diagnostics_report_a_part_that_cannot_be_read_and_keep_the_rest(repo, data_folder, no_claude, tmp_path, monkeypatch):
    def broken():
        raise PermissionError("no")
    monkeypatch.setattr(desktop, "where", broken)
    log = tmp_path / "engine.log"
    log.write_text("engine still here\n")
    out = desktop.diagnostics(None, str(log))
    assert out["ok"] is True
    text = out["text"]
    assert "Installed\n  could not be read (PermissionError)" in text
    assert "\nInterface\n" in text and "\nThis copy\n" in text and "  engine still here" in text


# ----------------------------------------------------------------------------- D13 where and running
def test_where_names_the_data_folder_of_the_settings_in_force(repo, data_folder):
    w = desktop.where()
    assert w["ok"] is True and w["data_dir"] == str(data_folder) and w["running"] == []
    assert w["interface_dir"] == str(repo / "frontend" / "dist")


HOLDER = r'''
import os, sys, time
from pathlib import Path
from strata.core import single
single.acquire(Path(sys.argv[1]), port=54321, url="http://127.0.0.1:54321")
print("held", flush=True)
time.sleep(60)
'''


@pytest.mark.skipif(Path("/.dockerenv").exists(), reason="the server lock is off in a Docker container by design")
def test_running_lists_the_server_that_holds_the_lock_and_nothing_once_it_has_ended(tmp_path):
    folder = (tmp_path / "data").resolve()
    folder.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith(("STRATA_INSTANCE_KERNEL", "STRATA_SERVER_LOCK", "STRATA_IN_CONTAINER"))}
    env.update(STRATA_INSTANCE_GUARD="1", STRATA_DATA_DIR=str(folder), PYTHONPATH=str(BACKEND))
    child = subprocess.Popen([sys.executable, "-c", HOLDER, str(folder)], cwd=str(BACKEND), env=env,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        assert child.stdout.readline().strip() == "held", child.stderr.read()
        got = desktop.running(folder)
        assert got == [{"source": "lock", "pid": child.pid, "port": 54321, "desktop": False}]
    finally:
        child.kill()
        child.wait(10)
    assert (folder / "server.lock").exists()
    assert desktop.running(folder) == []


def _lease(folder: Path, **change) -> None:
    from strata.core import instance
    rec = {"kernel": instance.kernel_id(), "seq": 1, "released": False,
           "holder": {"role": "server", "pid": os.getpid(), "url": "http://127.0.0.1:8123"}}
    holder = change.pop("holder", {})
    rec.update(change)
    rec["holder"].update(holder)
    (folder / instance.FILE).write_text(json.dumps(rec))


def test_running_lists_a_live_server_named_in_the_lease_of_this_kernel(tmp_path):
    folder = tmp_path.resolve()
    _lease(folder)
    assert desktop.running(folder) == [{"source": "lease", "pid": os.getpid(), "port": 8123, "desktop": False}]


def test_running_ignores_a_lease_of_another_kernel_a_released_one_and_one_of_an_ended_process(tmp_path):
    folder = tmp_path.resolve()
    _lease(folder, kernel="another:kernel")
    assert desktop.running(folder) == []
    _lease(folder, released=True)
    assert desktop.running(folder) == []
    _lease(folder, holder={"role": "collector"})
    assert desktop.running(folder) == []
    ended = subprocess.Popen([sys.executable, "-c", "pass"])
    ended.wait(10)
    _lease(folder, holder={"pid": ended.pid})
    assert desktop.running(folder) == []


@pytest.fixture
def sleeper():
    """A process of this user that is not a Strata server: what a reused process id belongs to."""
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        yield child
    finally:
        child.kill()
        child.wait(10)


# _process_started asks /bin/ps (macOS, and Linux with procps; a slim Docker image has none)
needs_ps = pytest.mark.skipif(not os.path.exists("/bin/ps"), reason="the start time of a process is read with /bin/ps, which is not here")


@needs_ps
def test_a_lease_naming_a_process_that_started_after_it_was_written_is_no_holder(tmp_path, sleeper):
    folder = tmp_path.resolve()
    _lease(folder, holder={"pid": sleeper.pid, "started": _iso(time.time() - 120)})
    assert desktop.running(folder) == []


@needs_ps
def test_a_lease_without_a_start_time_is_dated_by_its_file(tmp_path, sleeper):
    folder = tmp_path.resolve()
    _lease(folder, holder={"pid": sleeper.pid})
    from strata.core import instance
    old = time.time() - 120
    os.utime(folder / instance.FILE, (old, old))
    assert desktop.running(folder) == []
    _lease(folder, holder={"pid": sleeper.pid}, beat=old)  # a beat it records comes before the file's time
    assert desktop.running(folder) == []


def test_a_lease_naming_a_process_that_started_before_it_was_written_is_a_holder(tmp_path, sleeper):
    folder = tmp_path.resolve()
    time.sleep(0.2)
    _lease(folder, holder={"pid": sleeper.pid, "started": _iso(time.time())})
    assert desktop.running(folder) == [{"source": "lease", "pid": sleeper.pid, "port": 8123, "desktop": False}]


def test_a_process_whose_start_cannot_be_read_still_counts(tmp_path, sleeper, monkeypatch):
    folder = tmp_path.resolve()
    monkeypatch.setattr(desktop, "_process_started", lambda pid: None)
    _lease(folder, holder={"pid": sleeper.pid, "started": _iso(time.time() - 120)})
    assert [r["pid"] for r in desktop.running(folder)] == [sleeper.pid]


@needs_ps
def test_the_start_time_of_a_process_is_read(sleeper):
    began = desktop._process_started(sleeper.pid)
    assert began is not None and abs(began - time.time()) < 60


@needs_ps
@pytest.mark.skipif(not hasattr(time, "tzset"), reason="the time zone of a running process cannot be changed here")
@pytest.mark.parametrize("zone", ["Etc/GMT+12", "Etc/GMT-14", ""])
def test_the_start_time_is_right_when_this_process_has_a_time_zone_of_its_own(sleeper, monkeypatch, zone):
    """TZ set for this process only (a shell profile, a test run in UTC): ps is asked in the same zone the answer is read
    in. Two zones 26 hours apart, so that at least one differs from the computer's own; and TZ set but empty, which reads
    as UTC and must be passed on like any other."""
    monkeypatch.setenv("TZ", zone)
    time.tzset()
    try:
        began = desktop._process_started(sleeper.pid)
        assert began is not None and abs(began - time.time()) < 60
    finally:
        monkeypatch.undo()
        time.tzset()


def _first_process_is_mine() -> bool:
    """Process 1 is launchd or init, of root, except in a container that runs as one user (/proc says whose it is)."""
    if os.geteuid() == 0:
        return True
    try:
        return os.stat("/proc/1").st_uid == os.geteuid()
    except OSError:
        return False


@pytest.mark.skipif(_first_process_is_mine(), reason="process 1 is this user's (root, or a container of one user)")
def test_a_process_of_another_user_is_not_alive_for_this_one():
    assert desktop._alive(1) is False  # launchd or init: it exists, but it is not this user's
    assert desktop._alive(os.getpid()) is True


# ----------------------------------------------------------------------------- D14 tool_dirs and find_tool
def test_tool_dirs_put_path_first_and_the_newest_node_before_older_ones(tmp_path, monkeypatch):
    home = tmp_path / "home"
    for v in ("v9.1.0", "v20.2.0"):
        (home / ".nvm" / "versions" / "node" / v / "bin").mkdir(parents=True)
    first, second = tmp_path / "p1", tmp_path / "p2"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("PATH", os.pathsep.join([str(first), str(second), str(first)]))
    dirs = desktop.tool_dirs()
    assert dirs[:2] == [first, second]
    assert len(dirs) == len({str(d) for d in dirs})
    nvm = home / ".nvm" / "versions" / "node"
    assert dirs.index(nvm / "v20.2.0" / "bin") < dirs.index(nvm / "v9.1.0" / "bin")
    assert dirs.index(home / ".local" / "bin") > 1


def test_find_tool_returns_the_first_executable_file_and_skips_folders_and_plain_files(tmp_path, monkeypatch):
    home = tmp_path / "home"
    newer = home / ".nvm" / "versions" / "node" / "v20.2.0" / "bin"
    older = home / ".nvm" / "versions" / "node" / "v9.1.0" / "bin"
    newer.mkdir(parents=True)
    older.mkdir(parents=True)
    first, second = tmp_path / "p1", tmp_path / "p2"
    name = "strata-test-tool-no-such-program"
    (first / name).mkdir(parents=True)  # a folder of that name
    second.mkdir()
    (second / name).write_text("not executable\n")
    want = _executable(newer / name, "#!/bin/sh\nexit 0\n")
    _executable(older / name, "#!/bin/sh\nexit 0\n")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("PATH", os.pathsep.join([str(first), str(second)]))
    assert desktop.find_tool(name) == want
    assert desktop.find_tool(name + "-absent") is None


# ----------------------------------------------------------------------------- D15 main
@pytest.mark.parametrize("argv", [["where"], ["interface", "--check"], ["updates", "--no-fetch"], ["update"], ["diagnostics"], ["stamp"]])
def test_every_command_prints_one_json_object_and_returns_zero(repo, data_folder, no_claude, capsys, argv):
    assert desktop.main(argv) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 1
    assert isinstance(json.loads(lines[0]), dict)


@pytest.mark.parametrize("argv,name", [(["stamp"], "stamp"), (["where"], "where"), (["interface"], "interface"),
                                       (["updates"], "updates"), (["update"], "update"), (["diagnostics"], "diagnostics")])
def test_a_command_that_raises_still_prints_one_json_object_without_the_home_folder(repo, capsys, monkeypatch, argv, name):
    home = str(Path.home())

    def broken(*a, **k):
        raise RuntimeError(f"could not open {home}/Coding/strata/thing")
    monkeypatch.setattr(desktop, name, broken)
    assert desktop.main(argv) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    assert len(lines) == 1
    out = json.loads(lines[0])
    assert out["ok"] is False and out["error"].startswith("RuntimeError: could not open ~/Coding/strata/thing")
    assert home not in out["error"]
