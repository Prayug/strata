"""What is said when the disk is the reason: it is full, it can only be read, or this user may not write there.

Python, SQLite and Polars each report it in their own way, and SQLite often says no more than that it could not open the database,
also when it was only to be read (it needs a small file beside it). A page, a research tool, a command and the application's window
say one sentence instead: `said(e)` for something that has failed, `refuses(folder)` before a library is opened."""
from __future__ import annotations

import errno
import os
import re
import shutil
import sqlite3
import threading
from pathlib import Path

ROOM = 1 << 20  # bytes: less than this free is a full disk (a library's database needs a few small files beside it to be opened at all)
LITTLE = 64 << 20  # bytes reported as free below which it is tried: a full disk of a Mac still reports about a megabyte
OWN = ("app.db", "instance.json", "server.lock")  # what every start writes to: one of them locked is as good as the whole folder

_SAYS = {errno.ENOSPC: "full", errno.EDQUOT: "full", errno.EROFS: "read_only"}
_IN_TEXT = re.compile(r"\(os error (\d+)\)")  # Polars gives the system's number in its text only, and not always as an OSError

STATE = {"full": "{disk} is full", "read_only": "{disk} can only be read now", "forbidden": "this user may not write in Strata's data folder"}
WAY = {"full": "Make some room on it", "read_only": "Eject it and connect it again",
       "forbidden": "In Finder, choose Get Info for the folder and look at Locked and at Sharing & Permissions"}
TITLE = {"full": "The disk is full", "read_only": "Strata's data folder can only be read", "forbidden": "Strata may not write in its data folder"}


def refuses(folder: Path | str, sure: bool = False) -> str:
    """Why nothing can be written in this folder now: "full", "read_only", "forbidden", or "". A small file is written, and removed,
    only when there is little room, when the folder is said not to be writable (some network disks say so wrongly), or when something
    has failed already (`sure`)."""
    folder = Path(folder)
    try:
        if not folder.exists():
            return ""
        if not os.access(folder, os.W_OK):
            _try(folder)
        elif any(p.exists() and not os.access(p, os.W_OK) for p in (folder / n for n in OWN)):
            return _rights(folder)
        elif sure or shutil.disk_usage(folder).free < LITTLE:
            _try(folder)
    except OSError as e:
        return _SAYS.get(e.errno) or (_rights(folder) if e.errno in (errno.EACCES, errno.EPERM) else "")
    return ""


def _rights(folder: Path) -> str:
    try:
        return "read_only" if hasattr(os, "statvfs") and os.statvfs(folder).f_flag & os.ST_RDONLY else "forbidden"
    except OSError:
        return "forbidden"


def _try(folder: Path) -> None:
    p = folder / f".strata-room-{os.getpid()}-{threading.get_ident()}"
    try:
        with open(p, "wb", buffering=0) as f:
            if f.write(bytes(ROOM)) < ROOM:  # what still fits is written without an error
                raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC), str(p))
    finally:
        try:
            p.unlink(missing_ok=True)
        except OSError:
            pass


def _library() -> Path:
    from strata.config import get_settings
    return get_settings().data_dir


def _tilde(path: Path | str) -> str:
    text, home = str(path), str(Path.home())
    return "~" + text[len(home):] if text == home or text.startswith(home + os.sep) else text


def reason(e: BaseException | None) -> str:
    """What this error, or one it came from, says of the disk: "full", "read_only", "forbidden", or "" when it is about something else."""
    for _ in range(6):
        if e is None:
            break
        got = ""
        if isinstance(e, sqlite3.Error):
            code = (getattr(e, "sqlite_errorcode", None) or 0) & 0xFF
            if code == sqlite3.SQLITE_FULL:
                return "full"
            if code in (sqlite3.SQLITE_CANTOPEN, sqlite3.SQLITE_IOERR, sqlite3.SQLITE_READONLY):
                got = refuses(_library(), sure=True)
        elif isinstance(e, PermissionError):
            got = refuses(_library())  # a library that may not be written to at all; one file that is locked is something else
        elif isinstance(e, OSError) and e.errno is not None:
            got = _SAYS.get(e.errno, "")
        elif m := _IN_TEXT.search(str(e)):
            got = _SAYS.get(int(m[1]), "")
        if got:
            return got
        e = e.__cause__ or e.__context__
    return ""


def said(e: BaseException) -> str:
    """The sentences for a page, a tool or a command when the disk is why this failed, else ""."""
    why = reason(e)
    if not why:
        return ""
    name = getattr(e, "filename2", None) or getattr(e, "filename", None)  # (a copy names both files, and the second is the one that is written)
    return sentence(why, Path(os.fsdecode(name)).parent if isinstance(name, (str, bytes, os.PathLike)) else None)


def sentence(why: str, at: Path | None = None) -> str:
    """The sentences for a reason, when what was to be written lies in the folder `at` (the library itself when it is not named)."""
    ours = at is None or at == _library() or _library() in at.parents
    what = STATE[why].format(disk="the disk your Strata library is on" if ours else f"the disk that holds {_tilde(at)}")
    return f"{what[0].upper()}{what[1:]}, so this could not be done. {WAY[why]}, then try again. What was saved before is not lost."


def state(why: str) -> str:
    """The reason as a part of a sentence about a folder: "the disk it is on is full"."""
    return STATE[why].format(disk="the disk it is on").replace("in Strata's data folder", "in it")


def not_opened(folder: Path | str, why: str, back: bool = False) -> str:
    """The sentences when a library is not opened for that reason: at a start, or by a server whose folder is `back` and which goes on by itself."""
    if back:
        return (f"Strata's data folder {_tilde(folder)} is there again, but it cannot be opened, because {state(why)}. {WAY[why]}, or choose another data folder in the Strata menu. "
                "Strata continues by itself as soon as it can write there.")
    return f"Strata's data folder {_tilde(folder)} was not opened, because {state(why)}. {WAY[why]}, then choose Try Again. Or choose another data folder. Nothing was changed."
