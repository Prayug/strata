"""One server per data folder on a computer.

The lease (strata.core.instance) keeps two KERNELS apart: a copy in a container and a copy on the computer itself. Processes
of one kernel share the lease, rightly, since SQLite coordinates them. That leaves one gap: two SERVERS on the same computer.
The second one's start-up marks the first one's running jobs as interrupted, and both then run a job manager and a collector
schedule. (Nothing stopped that before V12.1; the Mac application made it likely: a window opened while a terminal still
runs `strata serve`.)

The guard is an advisory lock (flock) on `server.lock` in the data folder, held by the serving process for as long as it
lives and released by the kernel however that process ends. The file holds a description of the holder for whoever finds
the folder taken: which process, on which port. Whether the description is CURRENT is decided by the lock, never by the
text: `holder()` tries the lock, and a file that can be locked describes nobody.

Not used inside a container (one server by construction, and a lock that may or may not cross the folder share would only
confuse the lease), nor when a test names its kernel (STRATA_INSTANCE_KERNEL: such a test plays two computers on one).

The file is opened without following a symbolic link and must be an ordinary file: the data folder may be shared with a
container, and a link planted there would otherwise make every start and stop of a server on the computer empty and
overwrite whatever file it points to. A folder whose file system cannot lock files at all (some network and FUSE mounts),
and a system without flock (Windows), run without the guard rather than not at all.
"""
from __future__ import annotations

import errno
import json
import os
import stat
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

FILE = "server.lock"
TRIES = 8  # a reader holds the lock for an instant to see whether it is free: a taker tries again before it believes "taken"
TRY_SECONDS = 0.1
# Only these mean "another process holds the lock". Any other error (ENOLCK, ENOTSUP, EOPNOTSUPP, ...) says that this file
# system cannot lock files, which is no evidence of another server.
HELD_ERRNOS = frozenset({errno.EWOULDBLOCK, errno.EAGAIN, errno.EACCES})
CANNOT_LOCK = "[strata] this data folder's file system cannot lock files: the one-server check is off"
# Not following a link, not inherited by a child, and never blocking on something that is not a file (a FIFO).
_NO_LINK = getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NONBLOCK", 0)

_held: dict[str, list] = {}  # data folder -> [file descriptor, how many times taken in this process, how it was described]
_guard = threading.Lock()


class Taken(RuntimeError):
    """Another server holds the data folder. `holder` describes it (possibly empty)."""

    def __init__(self, holder: dict | None, text: str | None = None):
        self.holder = holder or {}
        super().__init__(text or message(self.holder))


class NotOrdinary(Taken):
    """The lock's name in the data folder is a link or something else that is not an ordinary file. It is refused the way a
    taken folder is, so that every caller that stops for Taken (`strata serve`, the start-up) stops for this too."""

    def __init__(self, path: Path):
        self.path = Path(path)
        super().__init__({}, f"{self.path} is not an ordinary file (a link or something else was put there), so this server "
                             "has not started: remove it and start Strata again.")


def message(holder: dict) -> str:
    who = f"process {holder['pid']}" if holder.get("pid") else "another process"
    at = f" at {holder['url']}" if holder.get("url") else (f" on port {holder['port']}" if holder.get("port") else "")
    return (f"Strata is already running on this data folder ({who}{at}). Two servers on one folder would each mark the other's "
            "running work as interrupted, so this one has not started. Use the copy that is running, or stop it first.")


def _has_flock() -> bool:
    try:
        import fcntl  # noqa: F401  (absent on Windows)
    except ImportError:
        return False
    return True


def enabled() -> bool:
    from strata.core import instance
    if os.environ.get("STRATA_SERVER_LOCK", "1").lower() in ("0", "off", "false", "no"):
        return False
    if not _has_flock():
        return False
    return instance.enabled() and not os.environ.get("STRATA_INSTANCE_KERNEL") and not instance.in_container()


def _root(root: Path | None) -> Path:
    if root is None:
        from strata.config import get_settings
        root = get_settings().data_dir
    return Path(root)


def _flock(fd: int, exclusive: bool) -> bool | None:
    """True when locked, False when another process holds the lock, None when the lock cannot be tried at all (no flock on
    this system, or a file system that does not lock)."""
    try:
        import fcntl
    except ImportError:
        return None
    try:
        fcntl.flock(fd, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)
        return True
    except OSError as e:
        return False if e.errno in HELD_ERRNOS else None


def _ordinary(path: Path) -> bool:
    """Whether the name is free or an ordinary file (never following a link)."""
    try:
        return stat.S_ISREG(os.lstat(path).st_mode)
    except FileNotFoundError:
        return True


def check(root: Path | None = None) -> None:
    """Raise NotOrdinary when the lock's name is taken by a link or by something that is not an ordinary file."""
    path = _root(root) / FILE
    if not _ordinary(path):
        raise NotOrdinary(path)


def _open(path: Path, flags: int) -> int:
    """Open the lock file without following a link, and only if it is an ordinary file; NotOrdinary otherwise."""
    try:
        fd = os.open(path, flags | _NO_LINK, 0o644)
    except OSError:
        if not _ordinary(path):  # a link (ELOOP), a folder (EISDIR), ...
            raise NotOrdinary(path) from None
        raise
    try:
        ok = stat.S_ISREG(os.fstat(fd).st_mode)
    except OSError:
        ok = False
    if not ok:
        os.close(fd)
        raise NotOrdinary(path)
    return fd


def _read(fd: int) -> dict:
    try:
        raw = os.pread(fd, 4096, 0).decode("utf-8", "replace").strip()
        d = json.loads(raw) if raw else {}
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def acquire(root: Path | None = None, port: int | None = None, url: str | None = None, host: str | None = None) -> bool:
    """Take the folder for this process, or raise Taken. True when taken (or already held here); False when the guard is off."""
    if not enabled():
        return False
    root = _root(root)
    key = str(root)
    with _guard:
        if key in _held:
            _held[key][1] += 1
            return True
        root.mkdir(parents=True, exist_ok=True)
        fd = _open(root / FILE, os.O_RDWR | os.O_CREAT)
        try:
            for i in range(TRIES):
                got = _flock(fd, exclusive=True)
                if got is None:
                    # the check cannot be made here: serving without it is what every version before V12.1 did
                    os.close(fd)
                    print(CANNOT_LOCK, flush=True)
                    return False
                if got:
                    break
                if i + 1 < TRIES:
                    time.sleep(TRY_SECONDS)
            else:
                raise Taken(_read(fd))
            from strata.config import ENGINE_VERSION
            rec = {"pid": os.getpid(), "port": port, "host": host, "url": url, "engine_version": ENGINE_VERSION,
                   "started": datetime.now(timezone.utc).isoformat(timespec="seconds"), "desktop": os.environ.get("STRATA_DESKTOP") == "1"}
            os.ftruncate(fd, 0)
            os.pwrite(fd, json.dumps(rec).encode(), 0)  # written in place: replacing the file would leave the lock on the old one
        except BaseException:
            os.close(fd)
            raise
        _held[key] = [fd, 1, (port, url, host)]
        return True


def again(root: Path | None = None) -> None:
    """The folder was away and is back. On a disk that was connected anew the lock held here is on a file that is no longer that one:
    take the one that is there now, or raise Taken when another server was quicker."""
    root = _root(root)
    with _guard:
        old = _held.get(str(root))
    if old is None:
        return
    try:
        a, b = os.fstat(old[0]), os.stat(root / FILE)
        if (a.st_dev, a.st_ino) == (b.st_dev, b.st_ino):
            return
    except OSError:
        pass
    with _guard:
        _held.pop(str(root), None)
    try:
        acquire(root, *old[2])
    finally:
        with _guard:
            now = _held.setdefault(str(root), old)  # not taken: it stays known as held here, so that it is tried again
            if now is not old:
                now[1] = old[1]
                try:
                    os.close(old[0])
                except OSError:
                    pass


def release(root: Path | None = None) -> None:
    key = str(_root(root))
    with _guard:
        item = _held.get(key)
        if item is None:
            return
        item[1] -= 1
        if item[1] > 0:
            return
        del _held[key]
        try:
            os.ftruncate(item[0], 0)  # nobody holds the folder now, and the file says so even before the next reader tries the lock
        except OSError:
            pass
        try:
            os.close(item[0])  # closing releases the lock
        except OSError:
            pass


def holder(root: Path | None = None) -> dict | None:
    """The server that holds the folder right now, or None. Decided by the lock: a description left by a process that was
    killed describes nobody. A holder in THIS process is reported too. A link, something that is not an ordinary file, and a
    file system that cannot lock all mean that no holder can be read: None."""
    root = _root(root)
    with _guard:
        mine = _held.get(str(root))
        if mine is not None:
            return _read(mine[0]) or {"pid": os.getpid()}
    try:
        fd = _open(root / FILE, os.O_RDONLY)
    except (OSError, NotOrdinary):
        return None
    try:
        got = _flock(fd, exclusive=False)
        if got is None or got:  # nobody holds it exclusively (closing the descriptor lets go of this look at once)
            return None
        return _read(fd) or {}
    finally:
        os.close(fd)


def forget() -> None:
    """Drop every lock this process holds (tests)."""
    with _guard:
        for fd, *_ in _held.values():
            try:
                os.close(fd)
            except OSError:
                pass
        _held.clear()
