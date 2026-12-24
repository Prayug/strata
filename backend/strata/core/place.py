"""Give a finished file its name, if the name is free.

A record of the library is never replaced, and any number of programs may write at one moment. `once` therefore names a file that is already whole with a hard link:
the file system refuses it when the name is taken, so exactly one writer succeeds and nobody ever reads half a file. ExFAT, what external disks are sold with, and
some network disks have no hard links. There the name is claimed first, with a side file that only one writer can create, and the file is moved to it.
"""
from __future__ import annotations

import errno
import os
import time
from contextlib import contextmanager
from pathlib import Path

try:
    import fcntl
except ImportError:  # pragma: no cover - not a Unix system: the claim alone decides
    fcntl = None

NO_LINKS = {errno.ENOTSUP, errno.EOPNOTSUPP, errno.EPERM, errno.ENOSYS}   # what a disk without hard links answers (a Mac the first two, Linux the third)
LEFT = 5.0   # seconds: a claim stands for the moment between two calls; one that is older was left by a program that ended there


def once(whole: Path | str, path: Path | str) -> bool:
    """Name the finished file `whole` `path`: True when this call did it, False when the name was taken. `whole` may be left behind; the caller removes it."""
    path = Path(path)
    try:
        os.link(whole, path)
        return True
    except FileExistsError:
        return False
    except OSError as e:
        if e.errno not in NO_LINKS:
            raise
    claim = path.with_name(f".{path.name}.claim")
    with _one_at_a_time(path.parent):
        until = time.monotonic() + LEFT
        while not _new(claim):
            if path.exists():
                return False
            if time.monotonic() > until:
                claim.unlink(missing_ok=True)
                until = time.monotonic() + LEFT
            time.sleep(0.02)
        try:
            if path.exists():
                return False
            os.replace(whole, path)
            return True
        finally:
            claim.unlink(missing_ok=True)


def _new(claim: Path) -> bool:
    try:
        os.close(os.open(claim, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        return True
    except FileExistsError:
        return False


@contextmanager
def _one_at_a_time(folder: Path):
    """The writers of this Mac one after the other, so that no two of them take over one claim that was left; where the disk cannot lock, the claim alone decides."""
    f = open(folder / ".place.lock", "a")
    with f:
        if fcntl is not None:
            try:
                fcntl.flock(f, fcntl.LOCK_EX)
            except OSError:
                pass
        yield
