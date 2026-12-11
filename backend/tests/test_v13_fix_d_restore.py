"""V13 fixes (api-db-security-3, -4, -11): restoring and backing up a data folder that is, or was, in use.

-3: `strata restore --force` replaced the database under a running server; it now refuses while a server holds the folder's
    server lock (or the collector daemon's heartbeat is fresh), and holds the lock itself during the copy.
-4: restore overwrote every file except the database without a copy; each replaced file is now moved to
    before-restore-<stamp>/<same path>, and the lease, lock and heartbeat files are no longer part of a backup.
-11: a file that disappeared between listing and copying stopped the backup with a traceback and left a folder without a
    manifest; it is now skipped and named in the manifest.
All folders here are synthetic and throw-away.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from tests.test_v121_server import BACKEND, _holding_child, _kill, folder  # noqa: F401  (fixture)


def _make_folder(root: Path) -> None:
    from strata.api import db
    from strata.config import override_settings
    override_settings(data_dir=root)
    db.init_db()
    (root / "results" / "aaaaaaaaaaaa").mkdir(parents=True, exist_ok=True)
    (root / "results" / "aaaaaaaaaaaa" / "result.json").write_text('{"v": 1}')
    (root / "market").mkdir(exist_ok=True)
    (root / "market" / "reference_v.txt").write_text("v1")
    (root / "market" / "same.txt").write_text("unchanged")
    (root / "instance.json").write_text('{"kernel": "old"}')
    (root / "collector.heartbeat").write_text("old")
    os.utime(root / "collector.heartbeat", (time.time() - 3600, time.time() - 3600))


def test_a_backup_leaves_out_the_lease_lock_and_heartbeat(folder):  # noqa: F811
    from strata import backup as BK
    from strata.core import single
    _make_folder(folder)
    assert single.acquire(folder) is True  # server.lock exists and describes this process
    try:
        out = BK.backup(folder.parent / f"bk-{folder.name}", data_dir=folder)
    finally:
        single.release(folder)
    files = json.loads((Path(out["path"]) / "MANIFEST.json").read_text())["files"]
    assert not {"instance.json", "server.lock", "collector.heartbeat"} & set(files)
    assert "results/aaaaaaaaaaaa/result.json" in files


def test_restore_moves_every_file_it_replaces_aside_and_keeps_the_database(folder):  # noqa: F811
    from strata import backup as BK
    _make_folder(folder)
    out = BK.backup(folder.parent / f"bk2-{folder.name}", data_dir=folder)
    (folder / "results" / "aaaaaaaaaaaa" / "result.json").write_text('{"v": 2}')
    (folder / "market" / "reference_v.txt").write_text("v2")
    r = BK.restore(out["path"], data_dir=folder, force=True)
    assert (folder / "results" / "aaaaaaaaaaaa" / "result.json").read_text() == '{"v": 1}'
    assert (folder / "market" / "reference_v.txt").read_text() == "v1"
    aside = Path(r["replaced_files_kept_in"])
    assert aside.parent == folder and aside.name.startswith("before-restore-") and r["replaced_files_moved"] == 2
    assert (aside / "results" / "aaaaaaaaaaaa" / "result.json").read_text() == '{"v": 2}'
    assert (aside / "market" / "reference_v.txt").read_text() == "v2"
    assert not (aside / "market" / "same.txt").exists(), "a file that already holds the backup's bytes is left where it is"
    assert r["previous_database_kept_as"] and Path(r["previous_database_kept_as"]).exists()


def test_an_older_backup_s_lease_and_heartbeat_are_not_written_back(folder):  # noqa: F811
    from strata import backup as BK
    _make_folder(folder)
    out = Path(BK.backup(folder.parent / f"bk3-{folder.name}", data_dir=folder)["path"])
    # play a backup made before V13, which held instance.json
    (out / "instance.json").write_text('{"kernel": "from the backup"}')
    m = json.loads((out / "MANIFEST.json").read_text())
    m["files"]["instance.json"] = {"bytes": (out / "instance.json").stat().st_size, "sha256": BK._sha(out / "instance.json")}
    (out / "MANIFEST.json").write_text(json.dumps(m))
    BK.restore(out, data_dir=folder, force=True)
    assert (folder / "instance.json").read_text() == '{"kernel": "old"}'


def test_restore_is_refused_while_a_server_holds_the_folder(folder):  # noqa: F811
    from strata import backup as BK
    from strata.api import settings
    _make_folder(folder)
    out = BK.backup(folder.parent / f"bk4-{folder.name}", data_dir=folder)
    settings.set_setting("ui.mode", "advanced")  # written after the backup, through "the server"
    child = _holding_child(folder, port=8765, url="http://localhost:8765")
    try:
        with pytest.raises(ValueError, match="in use.*already running"):
            BK.restore(out["path"], data_dir=folder, force=True)
    finally:
        _kill(child)
    assert settings.get_setting("ui.mode") == "advanced", "nothing was restored"
    assert not list(folder.glob("before-restore-*")) and not list(folder.glob("app.db.before-restore-*"))
    # once the server has gone the restore goes ahead, and holds the lock while it copies
    from strata.core import single
    seen = []
    real = BK._restore
    BK._restore = lambda *a: (seen.append(single.holder(folder)), real(*a))[1]
    try:
        BK.restore(out["path"], data_dir=folder, force=True)
    finally:
        BK._restore = real
    assert seen and seen[0] and seen[0].get("pid") == os.getpid()
    assert single.holder(folder) is None, "released afterwards"


def test_restore_is_refused_while_the_collector_daemon_reports(folder):  # noqa: F811
    from strata import backup as BK
    _make_folder(folder)
    out = BK.backup(folder.parent / f"bk5-{folder.name}", data_dir=folder)
    (folder / "collector.heartbeat").write_text("alive")
    with pytest.raises(ValueError, match="collector daemon"):
        BK.restore(out["path"], data_dir=folder, force=True)


def test_strata_restore_says_not_restored_while_a_server_runs(folder):  # noqa: F811
    from strata import backup as BK
    _make_folder(folder)
    out = BK.backup(folder.parent / f"bk6-{folder.name}", data_dir=folder)
    child = _holding_child(folder, port=8765)
    try:
        env = {**os.environ, "STRATA_DATA_DIR": str(folder), "STRATA_INSTANCE_GUARD": "1", "STRATA_NO_DOTENV": "1"}
        for name in ("STRATA_INSTANCE_KERNEL", "STRATA_IN_CONTAINER", "STRATA_SERVER_LOCK"):
            env.pop(name, None)
        p = subprocess.run([sys.executable, "-m", "strata.cli", "restore", out["path"], "--force"], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=120)
    finally:
        _kill(child)
    assert p.returncode == 1 and "not restored" in p.stdout and "already running" in p.stdout, (p.stdout, p.stderr[-800:])


def test_a_file_that_disappears_during_a_backup_is_skipped_and_named(folder, monkeypatch):  # noqa: F811
    from strata import backup as BK
    _make_folder(folder)
    gone = folder / "results" / "aaaaaaaaaaaa" / "result.json"
    real = BK.shutil.copy2

    def copy_then_delete(a, b, *k, **kw):
        out = real(a, b, *k, **kw)
        gone.unlink(missing_ok=True)  # a run deleted while the backup copies
        return out
    monkeypatch.setattr(BK.shutil, "copy2", copy_then_delete)
    out = BK.backup(folder.parent / f"bk7-{folder.name}", data_dir=folder)
    m = json.loads((Path(out["path"]) / "MANIFEST.json").read_text())
    assert m["skipped"] == ["results/aaaaaaaaaaaa/result.json"] and "results/aaaaaaaaaaaa/result.json" not in m["files"]
    assert out["skipped"] == ["results/aaaaaaaaaaaa/result.json"]
    monkeypatch.setattr(BK.shutil, "copy2", real)
    assert BK.verify(out["path"])["ok"]


def test_a_backup_that_fails_otherwise_leaves_no_partial_folder(folder, monkeypatch):  # noqa: F811
    from strata import backup as BK
    _make_folder(folder)

    def broken(a, b, *k, **kw):
        raise PermissionError("synthetic: not readable")
    monkeypatch.setattr(BK.shutil, "copy2", broken)
    dest = folder.parent / f"bk8-{folder.name}"
    with pytest.raises(PermissionError):
        BK.backup(dest, data_dir=folder)
    assert not dest.exists() or not list(dest.iterdir())
