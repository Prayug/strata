"""Files that must survive anything: written whole to a temporary file, flushed to the disk itself, and only then given their name.

`once` gives the name only when it is free (`strata.core.place`, also on a disk without hard links): of any number of writers at any moment exactly one succeeds,
and what is there is never replaced. `latest` replaces: only for what can be calculated again.
"""
from __future__ import annotations

import json
import os
import secrets
import threading
from contextlib import contextmanager
from pathlib import Path

from strata.core import place

try:
    import fcntl
except ImportError:  # pragma: no cover - not a Unix system: one server at a time is then all there is
    fcntl = None

_ONE = threading.RLock()


class NotSaved(Exception):
    """The file could not be written. Nothing may be told that depended on it."""


def _flush(fd: int) -> None:
    """To the disk itself: on a Mac fsync alone leaves the data in the drive's own memory."""
    if fcntl is not None and hasattr(fcntl, "F_FULLFSYNC"):
        try:
            fcntl.fcntl(fd, fcntl.F_FULLFSYNC)
            return
        except OSError:
            pass
    os.fsync(fd)


def _flush_folder(folder: Path) -> None:
    fd = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _temporary(path: Path, data: dict) -> Path:
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(6)}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False))
        f.flush()
        _flush(f.fileno())
    return tmp


def once(path: Path, data: dict) -> bool:
    """True when this call wrote the file, False when it was there already. The file exists whole or not at all."""
    tmp = None
    try:
        tmp = _temporary(path, data)
        if not place.once(tmp, path):
            return False
        _flush_folder(path.parent)
        return True
    except OSError as e:
        raise NotSaved(type(e).__name__) from None
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def latest(path: Path, data: dict) -> None:
    tmp = None
    try:
        tmp = _temporary(path, data)
        os.replace(tmp, path)
        _flush_folder(path.parent)
    except OSError as e:
        raise NotSaved(type(e).__name__) from None
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def folder(path: Path) -> Path:
    """The folder, made if it is not there, readable by its owner alone."""
    try:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    except OSError as e:
        raise NotSaved(type(e).__name__) from None
    return path


@contextmanager
def alone(root: Path):
    """One set is drawn, decided on or ended at a time, in this process and in any other on the same data folder: two at once could hold the same date."""
    with _ONE:
        try:
            f = open(folder(root) / ".sets.lock", "a")
        except OSError as e:
            raise NotSaved(type(e).__name__) from None
        with f:
            if fcntl is not None:
                fcntl.flock(f, fcntl.LOCK_EX)
            yield
