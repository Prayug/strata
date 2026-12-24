"""Backup and restore of a Strata data directory.

A backup is a folder: a consistent copy of the application database (taken with SQLite's
online backup, so it is safe while the application is running), the stored market data,
the reports, and a manifest listing every file with its size and SHA-256. Credentials are
NOT part of a backup: they live in the operating system's credential store (or a
permission-restricted file) and stay there.

    strata backup  /Volumes/disk/strata-backups            # everything
    strata backup  ~/backups --no-market                   # database and reports only (small)
    strata restore /Volumes/disk/strata-backups/strata-backup-20261125-171500

`restore` verifies every file against the manifest before anything is touched, refuses to
write into a data directory that already holds data unless told to (`--force`), refuses while
a server or the collector daemon works on that directory, keeps the database it replaces
beside the new one, and moves every other file it replaces to `before-restore-<stamp>/`
under the same relative path, so nothing is overwritten without a copy.
"""
from __future__ import annotations

import hashlib
import itertools
import json
import shutil
import sqlite3
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path

SKIP_DIRS = {"cache", "uploads", "tmp"}
SECRET_NAMES = {"secrets.json", ".env"}
# The state of the processes that were running when the backup was taken, not data: an old lease, an old lock description and
# an old heartbeat written back by a restore would describe processes that are not there. Left out of backups, and not copied
# back from an older backup that holds them.
RUNTIME_NAMES = {"instance.json", "server.lock", "collector.heartbeat"}
# A folder with nothing else in it is empty: the command itself has just written its lease there, and Finder and a new disk leave their own.
NOTHING = RUNTIME_NAMES | {"cache", ".DS_Store", ".localized", ".fseventsd", ".Spotlight-V100", ".Trashes", ".TemporaryItems"}


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _files(root: Path, market: bool) -> list[Path]:
    out = []
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if not p.is_file() or p.is_symlink() or rel.parts[0] in SKIP_DIRS or p.name in SECRET_NAMES or p.name.startswith(".") and p.suffix in (".tmp", ".lock") or p.name == ".write.lock":
            continue
        if p.name.startswith("app.db"):
            continue  # the database is copied through SQLite, not as a file that may be mid-write
        if len(rel.parts) == 1 and p.name in RUNTIME_NAMES:
            continue
        if not market and rel.parts[0] == "market":
            continue
        out.append(p)
    # the last line of a lab's file is covered by a small file beside it (`.head`), written after it: copied before it, it names a line that is there
    return sorted(out, key=lambda p: ((*p.parts[:-1], p.name.removesuffix(".head")), not p.name.endswith(".head")))


def _named_late(root: Path, market: bool, have: dict) -> Iterator[Path]:
    """The returns and the calendars that a lab stored since the files were listed. Each is written before the line that names it: listed when this is
    reached, after the lines were copied, every one they name is there."""
    for p in _files(root, market):
        rel = p.relative_to(root)
        if rel.parts[0].startswith("lab") and {"vectors", "calendars"} & set(rel.parts[1:-1]) and rel.as_posix() not in have:
            yield p


def backup(dest: str | Path, market: bool = True, data_dir: Path | None = None, progress=None) -> dict:
    from strata.config import get_settings
    root = Path(data_dir or get_settings().data_dir)
    if not root.exists():
        raise ValueError(f"there is no data directory at {root}")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    out = Path(dest).expanduser() / f"strata-backup-{stamp}"
    if root.resolve() == out.resolve() or root.resolve() in out.resolve().parents:
        raise ValueError("the backup folder must be outside the data directory it is a backup of")
    out.mkdir(parents=True, exist_ok=False)
    try:
        return _backup(root, out, market, progress)
    except BaseException:
        shutil.rmtree(out, ignore_errors=True)  # a partial folder without a manifest is no backup: leave nothing behind
        raise


def _backup(root: Path, out: Path, market: bool, progress) -> dict:
    from strata.config import ENGINE_VERSION
    manifest: dict = {"created": datetime.now(timezone.utc).isoformat(timespec="seconds"), "engine_version": ENGINE_VERSION, "source": str(root), "market_data": market, "files": {}, "database": None,
                      "credentials": "not included: they stay in the credential store of the machine they were entered on"}
    db = root / "app.db"
    if db.exists():
        src = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        dst = sqlite3.connect(out / "app.db")
        try:
            src.backup(dst)  # a consistent snapshot even while the application is writing
            ok = dst.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            dst.close()
            src.close()
        if ok != "ok":
            raise RuntimeError(f"the copied database failed its integrity check: {ok}")
        manifest["database"] = {"file": "app.db", "bytes": (out / "app.db").stat().st_size, "sha256": _sha(out / "app.db"), "integrity_check": ok}
    files = _files(root, market)   # after the database: a file it names is there before the row that names it
    total, before = 0, len(files)
    skipped: list[str] = []
    for i, p in enumerate(itertools.chain(files, _named_late(root, market, manifest["files"]))):
        rel = p.relative_to(root)
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        try:
            shutil.copy2(p, out / rel)
        except FileNotFoundError:
            # listed, then removed before its turn (a run deleted, a dataset version replaced while the application works):
            # the backup goes on with what still exists and says what it left out
            (out / rel).unlink(missing_ok=True)
            skipped.append(rel.as_posix())
            continue
        size = (out / rel).stat().st_size  # what was copied, which the checksum below is of
        total += size
        manifest["files"][rel.as_posix()] = {"bytes": size, "sha256": _sha(out / rel)}
        if progress and i % 200 == 0:
            progress(min(1.0, i / max(1, before)), f"{min(i, before):,} of {before:,} files")
    manifest["bytes"] = total + ((manifest["database"] or {}).get("bytes") or 0)
    manifest["skipped"] = skipped
    (out / "MANIFEST.json").write_text(json.dumps(manifest, indent=1, sort_keys=True))
    return {"path": str(out), "files": len(manifest["files"]), "bytes": manifest["bytes"], "database": bool(manifest["database"]), "market_data": market,
            "skipped": skipped}


def verify(src: str | Path) -> dict:
    """Every file of a backup against its manifest. Nothing is written."""
    src = Path(src).expanduser()
    mf = src / "MANIFEST.json"
    if not mf.exists():
        raise ValueError(f"{src} is not a Strata backup (no MANIFEST.json)")
    m = json.loads(mf.read_text())
    bad, missing = [], []
    items = dict(m.get("files") or {})
    if m.get("database"):
        items[m["database"]["file"]] = m["database"]
    for rel, info in items.items():
        if rel.startswith(("/", "\\")) or ".." in Path(rel).parts:
            bad.append(f"{rel}: a path outside the backup")  # a manifest is input too
            continue
        p = src / rel
        if not p.is_file():
            missing.append(rel)
        elif p.stat().st_size != info["bytes"] or _sha(p) != info["sha256"]:
            bad.append(f"{rel}: contents differ from the manifest")
    extra = [p.relative_to(src).as_posix() for p in src.rglob("*") if p.is_file() and p.name != "MANIFEST.json" and p.relative_to(src).as_posix() not in items]
    if m.get("database") and not bad and not missing:
        con = sqlite3.connect(f"file:{src / m['database']['file']}?mode=ro", uri=True)
        try:
            chk = con.execute("PRAGMA integrity_check").fetchone()[0]
        finally:
            con.close()
        if chk != "ok":
            bad.append(f"app.db: integrity check says {chk}")
    return {"ok": not bad and not missing, "files": len(items), "damaged": bad[:50], "missing": missing[:50], "not_in_manifest": extra[:50], "created": m.get("created"), "engine_version": m.get("engine_version"), "market_data": m.get("market_data")}


def _in_use(root: Path) -> str | None:
    """Why the data directory cannot be restored into right now, or None. A server holds `server.lock` (strata.core.single) for as
    long as it lives; the collector daemon touches `collector.heartbeat` at least every few minutes while it runs."""
    import time
    beat = root / "collector.heartbeat"
    try:
        if time.time() - beat.stat().st_mtime < 300:
            return ("the collector daemon is working on it (collector.heartbeat was written in the last five minutes). Stop it, "
                    "then restore.")
    except OSError:
        pass
    return None


def restore(src: str | Path, data_dir: Path | None = None, force: bool = False) -> dict:
    """Restore a verified backup into a data directory. Refused while a server or the collector daemon works on the directory: the
    server would go on with jobs and an open write-ahead log that no longer match the database under it. The server lock is held
    for the whole restore, so no server can start in the middle of the copy."""
    from strata.config import get_settings
    from strata.core import single
    src = Path(src).expanduser()
    root = Path(data_dir or get_settings().data_dir)
    chk = verify(src)
    if not chk["ok"]:
        raise ValueError("the backup did not verify, so nothing was restored: " + "; ".join((chk["damaged"] + [f"{x}: missing" for x in chk["missing"]])[:5]))
    m = json.loads((src / "MANIFEST.json").read_text())
    has_data = root.exists() and any(p.name not in NOTHING for p in root.iterdir())
    if has_data and not force:
        raise ValueError(f"{root} already holds data. Restoring would replace files in it: pass --force to do that (every file it replaces is kept under before-restore-<time>/ and the current database beside the restored one), or restore into an empty directory with --data-dir.")
    why = _in_use(root) if root.exists() else None
    if why:
        raise ValueError(f"{root} is in use: {why}")
    held = False
    if root.exists():
        try:
            held = single.acquire(root)  # raises Taken when a server holds the folder; False when the guard is off here
        except single.Taken as e:
            raise ValueError(f"{root} is in use, so nothing was restored. {e}") from None
    try:
        return _restore(src, root, m)
    finally:
        if held:
            single.release(root)


def _restore(src: Path, root: Path, m: dict) -> dict:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    root.mkdir(parents=True, exist_ok=True)
    kept = None
    if m.get("database"):
        cur = root / "app.db"
        if cur.exists():
            kept = root / f"app.db.before-restore-{stamp}"
            con = sqlite3.connect(f"file:{cur}?mode=ro", uri=True)
            dst = sqlite3.connect(kept)
            try:
                con.backup(dst)
            finally:
                dst.close()
                con.close()
            for extra in (root / "app.db-wal", root / "app.db-shm"):
                extra.unlink(missing_ok=True)
        shutil.copy2(src / "app.db", cur)
    # Every other file the restore would replace is MOVED aside first (a rename on the same volume), under the same relative path,
    # unless it already holds exactly the backup's bytes. Before V13 only the database was kept and the rest were overwritten.
    aside = root / f"before-restore-{stamp}"
    n = moved = 0
    files = m.get("files") or {}
    for rel, info in files.items():
        if len(Path(rel).parts) == 1 and Path(rel).name in RUNTIME_NAMES:
            continue  # an older backup's lease / lock / heartbeat: not data
        target = root / rel
        if target.is_file() and not target.is_symlink():
            if target.stat().st_size == info.get("bytes") and _sha(target) == info.get("sha256"):
                n += 1
                continue  # already the backup's version: nothing to replace
            (aside / rel).parent.mkdir(parents=True, exist_ok=True)
            target.replace(aside / rel)
            moved += 1
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / rel, target)
        n += 1
    return {"restored_to": str(root), "files": n, "database": bool(m.get("database")), "previous_database_kept_as": str(kept) if kept else None, "market_data": m.get("market_data"),
            "replaced_files_moved": moved, "replaced_files_kept_in": str(aside) if moved else None,
            "note": "Credentials are not part of a backup. Enter provider keys again in Settings on this machine."}
