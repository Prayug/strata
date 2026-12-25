"""What the Mac application (macos/) asks of Python. Nothing of the research engine is imported here, so every command
answers quickly and works while the server is down.

    python -m strata.desktop where          the data folder, and any server already running on it
    python -m strata.desktop interface      is the built interface as new as its sources? build it when it is not
    python -m strata.desktop updates        this copy against GitHub; the running engine against the code; the app against its source
    python -m strata.desktop update         bring this copy up to date (fast-forward only, never over local changes)
    python -m strata.desktop diagnostics    versions, states and the ends of the logs, with credentials and names removed
    python -m strata.desktop stamp          the fingerprint of the application's own sources
    python -m strata.desktop install-tools  install the research tools Claude Code uses (the extras mcp and ml)
    python -m strata.desktop folder PATH    what a folder chosen for the data holds: a library, nothing, or something else
    python -m strata.desktop new-folder     make the usual data folder, once its owner has said to start with an empty library
    python -m strata.desktop new-database   make an empty database in a library that lost its own, once its owner has said to go on without it
    python -m strata.desktop first-backup   one copy of a library before an application with a newer Strata inside first opens it

Every command prints one JSON object. The application shows the sentences found in it as they are, so the wording lives
here, where it is tested, and not in the application."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from strata.core import offline

SYSTEM_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"


# ----------------------------------------------------------------------------- where
def _alive(pid) -> bool:
    """Whether a process of this user has that id now. A process that exists but belongs to another user (PermissionError)
    cannot be this user's server, so it counts as not alive, just like a process that does not exist."""
    try:
        os.kill(int(pid), 0)
        return True
    except PermissionError:
        return False
    except ProcessLookupError:
        return False
    except (OSError, ValueError, TypeError, OverflowError):
        return False


LEASE_SLACK = 5.0  # seconds: ps reports whole seconds and the lease records its start time to the second


def _process_started(pid) -> float | None:
    """When the process with that id started (seconds since the epoch), or None when that cannot be told."""
    try:
        # ps writes the time in its own time zone and mktime reads it in this process's: ps is given the same one
        zone = {"TZ": os.environ["TZ"]} if "TZ" in os.environ else {}  # an empty TZ is a zone too (UTC)
        r = subprocess.run(["/bin/ps", "-o", "lstart=", "-p", str(int(pid))], capture_output=True, text=True, timeout=5,
                           env={"LC_ALL": "C", "PATH": SYSTEM_PATH, **zone}, stdin=subprocess.DEVNULL)
        return time.mktime(time.strptime(r.stdout.strip(), "%a %b %d %H:%M:%S %Y"))
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, OverflowError):
        return None


def _lease_time(d: dict, holder: dict, path: Path) -> float | None:
    """The latest time the holder named in the lease can have started: the start time the lease records for it, else the
    last beat, else the file's modification time."""
    started = holder.get("started")
    if started:
        try:
            t = datetime.fromisoformat(str(started).replace("Z", "+00:00"))
            return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).timestamp()
        except ValueError:
            pass
    try:
        if d.get("beat"):
            return float(d["beat"])
    except (TypeError, ValueError):
        pass
    try:
        return path.stat().st_mtime
    except OSError:
        return None


def _same_process(pid, lease_time: float | None) -> bool:
    """A lease outlives a server that was killed, and its process id may since have been given to another program. That
    program started after the lease was written, so a process that started later than the lease is not the server it
    names. When the start time cannot be read, the process is taken to be the server, as before."""
    if lease_time is None:
        return True
    began = _process_started(pid)
    return began is None or began <= lease_time + LEASE_SLACK


def _port_of(url) -> int | None:
    try:
        from urllib.parse import urlsplit
        return urlsplit(str(url or "")).port
    except ValueError:
        return None


def running(data_dir: Path) -> list[dict]:
    """Servers that hold this data folder now. First the one that holds the server lock (strata.core.single): the lock is
    released by the kernel when its process ends, so this is never a stale description. Then the server named in the lease
    of this kernel, if its process is alive (a server that runs without the lock: an older version, or one started with the
    guard switched off). Each names a port to ask; whether anything answers there is for the caller to find out. The
    application starts no engine of its own while this list is not empty."""
    from strata.core import instance, single
    out: list[dict] = []
    try:
        h = single.holder(data_dir)
    except OSError:
        h = None
    if h is not None:
        out.append({"source": "lock", "pid": h.get("pid"), "port": h.get("port") or _port_of(h.get("url")), "desktop": bool(h.get("desktop"))})
    try:
        lease = data_dir / instance.FILE
        d = json.loads(lease.read_text())
        h = d.get("holder") or {}
        if (d.get("kernel") == instance.kernel_id() and not d.get("released") and h.get("role") == "server" and _alive(h.get("pid"))
                and not any(o["pid"] == h.get("pid") for o in out) and _same_process(h.get("pid"), _lease_time(d, h, lease))):
            out.append({"source": "lease", "pid": h.get("pid"), "port": _port_of(h.get("url")), "desktop": False})
    except (OSError, ValueError, AttributeError):
        pass
    return out


def _repo() -> Path:
    from strata.config import REPO_ROOT
    return REPO_ROOT


def _carried() -> bool:
    """Whether this code is carried by an application of its own (macos/build.sh --candidate) and is not the installed copy's."""
    from strata.config import CARRIED
    return CARRIED


def _home() -> Path:
    """The installed copy, whose Python environment, .env file and data folder are used: this one, unless the code is carried."""
    from strata.config import HOME_ROOT
    return HOME_ROOT if _carried() else _repo()


def _tilde(path) -> str:
    text, home = str(path), str(Path.home())
    return "~" + text[len(home):] if text == home or text.startswith(home + os.sep) else text


def _carries(what: str) -> str:
    return f"This application carries its own Strata, so {what}. The Strata installed in {_tilde(_home())} is not changed from here."


def _newest_code() -> float:
    newest = 0.0
    for root, dirs, files in os.walk(_repo() / "backend" / "strata"):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for f in files:
            if f.endswith(".py"):
                try:
                    newest = max(newest, os.stat(os.path.join(root, f)).st_mtime)
                except OSError:
                    pass
    return newest


UPDATE_LOCK = "strata-update.lock"  # in .git: held by update() for its whole run


def _update_lock_file() -> Path | None:
    """The file an update holds a lock on. Only a checkout with a .git folder can be updated, so only it has one. (Code carried by
    an application runs on the installed copy's packages, which an update of that copy changes: it waits for that one.)"""
    git = _home() / ".git"
    return git / UPDATE_LOCK if git.is_dir() else None


def updating() -> bool:
    """Whether an update of this copy is running now in another process (or through another open file of this one). It is
    told by trying a shared lock and letting go of it at once, so asking never delays the update."""
    try:
        import fcntl
    except ImportError:  # Windows: no lock is taken, so there is nothing to see
        return False
    try:
        path = _update_lock_file()
        if path is None:
            return False
        fd = os.open(path, os.O_RDONLY)
    except OSError:  # no lock file: no update has ever run here
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except OSError:
        return False
    else:
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    finally:
        os.close(fd)


UPDATE_NOTE = "strata-update.json"  # in .git: the commit an update starts from and the one it goes to, until its packages are in


def _note() -> dict:
    """What an update that did not reach its end (a power cut, a kill) left behind: {"before", "to"}, or {}."""
    try:
        d = json.loads((_repo() / ".git" / UPDATE_NOTE).read_text())
        return d if all(re.fullmatch(r"[0-9a-f]{40}", str(d.get(k))) for k in ("before", "to")) else {}
    except (OSError, ValueError, AttributeError):
        return {}


def _write_note(before: str, to: str) -> None:
    try:
        (_repo() / ".git" / UPDATE_NOTE).write_text(json.dumps({"before": before, "to": to}))
    except OSError:
        pass  # .git cannot be written to; the merge will say so


def _drop_note() -> None:
    try:
        (_repo() / ".git" / UPDATE_NOTE).unlink()
    except OSError:
        pass


def _half_way() -> tuple[list[str], list[str]]:
    """An update that was ended while git was writing the new files: the commit is still the old one, and some files are new
    already. Returns the paths it had begun to change, and those among the ones it brings that hold something else (changed by
    somebody since). A file is the update's when it holds the new version, is empty or is not there."""
    note = _note()
    if not note or _git("rev-parse", "HEAD")[1] != note["before"]:
        return [], []

    def tree(commit: str) -> dict:
        _, out = _git("ls-tree", "-r", "-z", commit)
        return {path: about.split()[2] for about, path in (x.split("\t", 1) for x in out.split("\0") if "\t" in x)}

    def blob(p: Path) -> str:  # the name git gives to the contents of a file; "" when it is not there
        try:
            b = os.readlink(p).encode() if p.is_symlink() else p.read_bytes()
        except OSError:
            return ""
        return hashlib.sha1(b"blob %d\0" % len(b) + b).hexdigest()

    old, new = tree(note["before"]), tree(note["to"])
    begun, others = [], []
    for path in sorted({*old, *new}):
        was, will = old.get(path, ""), new.get(path, "")
        if was != will and (now := blob(_repo() / path)) != was:
            (begun if now in (will, "", hashlib.sha1(b"blob 0\0").hexdigest()) else others).append(path)
    return begun, others


def _undo_half_way() -> str | None:
    """Put back what such an update had begun to change, so that it can start afresh. None: there was nothing to do; "": done;
    else the sentence that says why not (nothing was touched then)."""
    begun, others = _half_way()
    if others:
        return (f"The last update was cut off while its files were being put in place, and {_plural(len(others), 'file')} it brings "
                f"{'has' if len(others) == 1 else 'have'} been changed here since ({', '.join(others[:3])}). Move {'it' if len(others) == 1 else 'them'} "
                "to another place, then try again.")
    if not begun:
        return None
    lock_note = _clear_stale_index_lock()
    if lock_note and not lock_note.startswith("removed"):
        return lock_note
    before = _note()["before"]
    _, out = _git("ls-tree", "-r", "-z", "--name-only", before)
    had = set(out.split("\0"))
    code, said = _git("reset", "--quiet", before)  # git's own list only: no file is touched
    back = [x for x in begun if x in had]
    if code == 0 and back:
        code, said = _git("checkout", "--quiet", before, "--", *back, seconds=120)
    if code != 0:
        return f"The files of the update that was cut off could not be put back ({_last_line(said, code)})."
    for x in begun:
        if x not in had:
            (_repo() / x).unlink(missing_ok=True)
    return ""


def _meets(have: str, wanted: str) -> bool:
    """Whether a version meets what is asked for, such as ">=2.0,<3". What is not understood counts as met: a doubt stops nobody."""
    def number(v: str) -> list[int]:
        return [int(x) for x in re.match(r"\d+(?:\.\d+)*", v.strip()).group(0).split(".")]
    try:
        for part in filter(None, (x.strip() for x in wanted.split(","))):
            op, v = re.fullmatch(r"(>=|<=|==|>|<)\s*([\d.]+)", part).groups()
            a, b = number(have), number(v)
            n = max(len(a), len(b))
            a, b = a + [0] * (n - len(a)), b + [0] * (n - len(b))
            if not {">=": a >= b, "<=": a <= b, "==": a == b, ">": a > b, "<": a < b}[op]:
                return False
    except (AttributeError, ValueError):
        pass
    return True


def lacking() -> list[str]:
    """The packages this code needs (backend/pyproject.toml) and this Python environment does not have, or has too old: an update
    that was cut off before it installed them, new code pulled in a terminal, or an environment that was never finished."""
    import tomllib
    from importlib import metadata
    try:
        project = tomllib.loads((_repo() / "backend" / "pyproject.toml").read_text())["project"]
    except (OSError, ValueError, KeyError):
        return []
    extras = project.get("optional-dependencies") or {}
    out = []
    for needed, reqs in ((True, project.get("dependencies") or []), (False, [r for e in ("mcp", "ml") for r in extras.get(e) or []])):
        for r in reqs:
            m = re.match(r"\s*([A-Za-z0-9._-]+)\s*(?:\[[^\]]*\])?\s*([^;]*)(;.*)?$", r)
            if m is None or m.group(3):
                continue
            try:
                there = _meets(metadata.version(m.group(1)), m.group(2))
            except metadata.PackageNotFoundError:
                there = not needed  # an extra that was never installed is no fault: tools_state speaks of it
            if not there:
                out.append(m.group(1))
    return out


def unfinished() -> str:
    """Why this code cannot be run as it stands, in a sentence, or "": an update was cut off, or packages it needs are not installed."""
    if updating():
        return ""
    if any(_half_way()):
        return "The last update of Strata was cut off while the new version was being put in place."
    need = lacking()
    if not need:
        return ""
    names = ", ".join(need[:4]) + (f" and {len(need) - 4} more" if len(need) > 4 else "")
    if _note() and _note()["to"] == _git("rev-parse", "HEAD")[1]:
        return f"The last update of Strata was cut off before everything the new version needs was installed (still to come: {names})."
    return f"Strata's Python environment in {_tilde(_home())} is not complete. What is missing or too old there: {names}."


def _ran_here(home: Path) -> bool:
    """Whether a library was ever opened by the code in this folder, as far as its files tell: Python leaves the compiled form of
    the module every library is opened with (strata/api/db.py) beside it the first time."""
    return any((home / "backend" / "strata" / "api" / "__pycache__").glob("db.*.pyc"))


def data_missing(data: Path, repo: Path) -> str:
    """A sentence when the data folder this copy is told to use is not there and must not be made, else "". Only the default
    folder (<checkout>/data) is ever created by a start: a folder named in STRATA_DATA_DIR that is missing is usually on a
    disk that is not connected, and starting there would make an empty folder in its place (or end in a traceback under
    /Volumes) and save the owner's new work where their library is not (V13, macos-app-4)."""
    if data.is_dir():
        return ""
    usual = repo / "data"
    linked = usual.is_symlink()  # `data` may be a link to a folder on another disk: that one is never made either
    try:
        if data.resolve() == usual.resolve() and not linked:
            return ""
    except OSError:
        linked = False
    shown = _tilde(data)
    disk = ""
    parts = data.parts
    if len(parts) > 2 and parts[1] == "Volumes":
        disk = f" It is on the disk {parts[2]}, which is not connected now: connect it, then choose Try Again."
    else:
        disk = " If it is on an external disk, connect it, then choose Try Again."
    named = ("It was chosen in the menu, with Choose Data Folder." if os.environ.get(DATA_CHOSEN) == "1"
             else f"The folder data in {_tilde(repo)} is a link to it." if linked and data == usual.resolve()
             else "The folder is named by STRATA_DATA_DIR in the .env file of this copy of Strata.")
    return (f"Strata's data folder {shown} is not there.{disk} Nothing was created in its place, so your research and data are "
            f"not touched. {named}")


DATA_CHOSEN = "STRATA_DATA_CHOSEN"  # "1" beside STRATA_DATA_DIR when that folder was chosen in the application, not in .env


def where() -> dict:
    from strata.config import ENGINE_VERSION, REPO_ROOT, get_settings
    data = get_settings().data_dir
    out = {"ok": True, "home": str(REPO_ROOT), "installed": str(_home()), "data_dir": str(data), "engine_version": ENGINE_VERSION,
           "python": sys.version.split()[0], "interface_dir": str(interface_dir()), "running": running(data),
           "code_changed": round(_newest_code(), 3), "updating": updating(), "unfinished": unfinished(), "new_library": False}
    missing = data_missing(data, _home())
    if missing:
        return {**out, "ok": False, "state": "data_missing", "error": missing}
    if not data.is_dir():
        # the usual folder, which a first start makes. It is made without a question only where no library was ever opened:
        # a folder that was moved, or is on a disk that is away, must not be answered with an empty library in its place
        question = NO_LIBRARY.format(folder=_tilde(data))
        if _ran_here(_home()):
            return {**out, "ok": False, "state": "data_unknown", "error": question}
        out.update(new_library=True, question=question)  # an application that has shown a library from there asks it
    if not out["running"]:  # a server that is running on it is asked, whatever the disk is like
        out.update(unusable(data))
    return out


def unusable(data: Path) -> dict:
    """What an answer says instead of ok when the library in this folder cannot be opened, or must not be without its owner's word: the
    disk is full or can only be read, or its database is missing. {} when there is nothing to say. Nothing is changed."""
    from strata.core import disk
    why = disk.refuses(data)
    if why:
        return {"ok": False, "state": "data_refused", "title": disk.TITLE[why], "error": disk.not_opened(data, why)}
    if without_database(data):
        return {"ok": False, "state": "no_database", "title": "Your library's database is missing", "error": NO_DATABASE.format(folder=_tilde(data))}
    return {}


NO_LIBRARY = ("Strata's data folder {folder} is not there. Strata has been used from this copy before, so its library may have been moved, or "
              "be on a disk that is not connected. Choose the folder it is in now, or start with an empty library. Nothing has been created.")


# what a library holds besides its database and the market files, all of it made by its owner's work
RESEARCH = ("plan_results", "results", "lab", "practice", "account")
NO_DATABASE = ("Strata's data folder {folder} holds saved research, but the file app.db is not there. It keeps your conversations, notes, runs and settings. "
               "If it was moved, or you have a copy of it, put it back in that folder, then choose Try Again. If you go on without it, Strata makes a new, "
               "empty one: your saved results stay, and what the missing file kept is not there. Nothing has been changed.")


def without_database(data: Path) -> bool:
    """Whether saved research is in this folder and the library's database is not. (Market files alone are no question: a first
    download makes them before anything else is there.)"""
    if (data / "app.db").exists():
        return False
    return any(f for name in RESEARCH for _, _, files in os.walk(data / name) for f in files if not f.startswith("."))


def new_database() -> dict:
    """An empty database for a library that lost its own, made because its owner said to go on without it."""
    from strata.config import get_settings
    data = get_settings().data_dir
    if without_database(data):
        said = unusable(data)
        if said["state"] != "no_database":
            return said
        from strata.api import db
        from strata.core import instance
        try:
            instance.ensure(data, wait=25.0)  # as a command does: whoever is named as holding the folder may have gone long ago
            db.init_db()
        except instance.Busy as e:
            return {"ok": False, "error": str(e)}
        finally:
            instance.release(data)
    return {"ok": (data / "app.db").is_file(), "data_dir": str(data), "error": f"There is no library in {_tilde(data)}."}


# ----------------------------------------------------------------------------- the data folder its owner chooses (V14)
def _is_library(p: Path) -> bool:
    """A folder Strata keeps its library in: its database is there, or stored market data or saved research without one."""
    import sqlite3
    db = p / "app.db"
    try:
        with open(db, "rb") as f:
            if f.read(16) != b"SQLite format 3\0":
                return False
    except FileNotFoundError:
        return (p / "market" / "LAYOUT").is_file() or without_database(p)
    except OSError:
        return False
    try:  # immutable: nothing is written beside a database that another program may be using
        con = sqlite3.connect(f"file:{db}?mode=ro&immutable=1", uri=True)
        try:
            names = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        finally:
            con.close()
    except sqlite3.Error:
        names = set()
    return {"strategies", "runs", "settings"} <= names or (not names and (p / "market").is_dir())  # the tables of a new one may still be in its log


def folder(path: str) -> dict:
    """What a folder chosen for the data holds: "library" (used as it is), "empty" (asked about first) or "other" (refused, and why).
    Nothing is changed."""
    from strata.core import disk
    p = Path(path).expanduser().resolve()

    def is_(kind: str, sentence: str, at: Path = p) -> dict:
        return {"ok": True, "kind": kind, "path": str(at), "shown": _tilde(at), "sentence": sentence}
    try:
        names = [n for n in os.listdir(p) if n not in (".DS_Store", ".localized", ".fseventsd", ".Spotlight-V100", ".Trashes", ".TemporaryItems")]
    except OSError as e:
        return is_("other", f"{_tilde(p)} cannot be read ({e.strerror or type(e).__name__}).")
    if (p / "MANIFEST.json").is_file():
        return is_("other", f"{_tilde(p)} is a backup of a library. Opening it would change it, so it is not used. Restore it into an empty folder first.")
    for at in (p, p / "data"):  # the folder itself, or the Strata folder it is in
        if _is_library(at):
            if why := disk.refuses(at):
                return is_("other", f"{_tilde(at)} holds a Strata library, but {disk.state(why)}, so it cannot be used.")
            return is_("library", f"{_tilde(at)} holds a Strata library.", at)
    if names:
        return is_("other", f"{_tilde(p)} holds other files and no Strata library. Choose the folder your library is in, or an empty folder.")
    if why := disk.refuses(p):
        return is_("other", f"{_tilde(p)} is empty, but {disk.state(why)}, so no library can be made there.")
    return is_("empty", f"{_tilde(p)} is empty. Strata starts there with an empty library: no research, no results and no market data. "
                        "The library used until now stays where it is, unchanged.")


def new_folder() -> dict:
    """The usual data folder, made because its owner said to start with an empty library."""
    from strata.config import get_settings
    data = get_settings().data_dir
    if data_missing(data, _home()):  # not the usual one: never made
        return {"ok": False, "error": data_missing(data, _home())}
    data.mkdir(exist_ok=True)
    return {"ok": True, "data_dir": str(data)}


FIRST_BACKUPS = "first-backup.json"  # beside the backups: which libraries this application has opened, and the copy made before


def first_backup(into: str) -> dict:
    """An application that carries a newer Strata opens the owner's library for the first time: one copy of the database and the
    research is made first (not of the market files, which are large and which the earlier version goes on reading and writing),
    so that the library as the earlier version left it can be put back. Once for each library: what was done is written down
    beside the copies. Market files without a database are not settled that way: the database may still be put back."""
    from strata.backup import _files, backup
    from strata.config import get_settings
    data, place = get_settings().data_dir, Path(into).expanduser()
    book = place / FIRST_BACKUPS
    try:
        done = dict(json.loads(book.read_text()))
    except (OSError, ValueError, TypeError):
        done = {}
    if str(data) in done:
        had = done[str(data)]
        if not had or not Path(had).is_dir() or (Path(had) / "app.db").is_file() or not (data / "app.db").is_file():
            return {"ok": True, "made": False, "backup": had if had and Path(had).is_dir() else ""}
        # that copy was made while the library's database was missing, and it is there now: it is copied too
    place.mkdir(parents=True, exist_ok=True, mode=0o700)
    for half in place.glob("strata-backup-*"):  # one that was cut off has no list of its files yet
        if not (half / "MANIFEST.json").exists():
            shutil.rmtree(half, ignore_errors=True)
    made = backup(place, market=False, data_dir=data)["path"] if (data / "app.db").is_file() or _files(data, market=False) else ""
    if made or not (data / "market").is_dir():
        tmp = book.with_suffix(".tmp")
        tmp.write_text(json.dumps({**done, str(data): made}, indent=1))
        tmp.replace(book)
    return {"ok": True, "made": bool(made), "backup": made}


# ----------------------------------------------------------------------------- the code a process runs (V13, macos-app-1)
# The application runs Strata from the working tree. A server that is running starts every worker (spawn) and every
# Claude Code tool server (python -m strata.mcp_server) as a new Python process, and each of those imports whatever is on
# disk at that moment: after an edit, a pull or an update, the work of a running server is done by other code than the
# server loaded, and would be stored under the server's ENGINE_VERSION. The server therefore records a fingerprint of the
# code it loaded, in its own environment so that every process it starts inherits it, and a child compares it with the
# code it finds (code_check). The fingerprint is of the contents (not the times), so a file that is only touched or saved
# unchanged does not count as a change.
CODE_ENV = "STRATA_ENGINE_CODE"


def code_fingerprint(root: Path | None = None) -> str:
    """16 hex characters naming every .py file under the strata package (its path and its contents)."""
    base = Path(root) if root is not None else Path(__file__).resolve().parent
    found: list[str] = []
    for r, dirs, files in os.walk(base):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        found += [os.path.join(r, f) for f in files if f.endswith(".py")]
    h = hashlib.sha256()
    for p in sorted(found):
        try:
            body = hashlib.sha256(Path(p).read_bytes()).digest()
        except OSError:
            body = b"unreadable"
        h.update(os.path.relpath(p, base).replace(os.sep, "/").encode() + b"\0" + body)
    return h.hexdigest()[:16]


def remember_engine_code() -> str:
    """Called once by the server as it starts: the fingerprint of the code it loaded, kept in its environment. A process it
    starts inherits the value and keeps it (it is never replaced here), so the value always names the server's code."""
    if not os.environ.get(CODE_ENV):
        os.environ[CODE_ENV] = code_fingerprint()
    return os.environ[CODE_ENV]


CODE_CHANGED = ("Strata's files changed after its engine started, so this would be calculated by other code than the engine "
                "runs and could not be told apart from its results. Nothing was calculated. Restart Strata (Strata menu, Restart "
                "Strata) to use the current code.")


def code_check(root: Path | None = None) -> dict:
    """For a worker or a tool server, before it calculates anything: is the code on disk the code its server started with?
    `same` is True when no server fingerprint is known (a process started by hand, a test) or when both agree. `code` names
    the code this process runs, for the result to carry."""
    engine = os.environ.get(CODE_ENV) or None
    here = code_fingerprint(root)
    same = engine is None or engine == here
    return {"engine_code": engine, "code": here, "same": same, "sentence": "" if same else CODE_CHANGED}


def engine_code_state(root: Path | None = None) -> dict:
    """For GET /api/desktop (read by the application about once a minute): has the code on disk changed since this server
    started? The application then says so above the page and offers Restart."""
    started = os.environ.get(CODE_ENV) or None
    now = code_fingerprint(root)
    changed = started is not None and started != now
    return {"started": started, "now": now, "changed": changed,
            "sentence": ("Strata's files changed after it started. New calculations and questions would run the changed code: "
                         "restart Strata to use it." if changed else "")}


# ----------------------------------------------------------------------------- programs outside a shell
def tool_dirs() -> list[Path]:
    """Folders where command-line programs usually live, for a process started without a shell profile (its PATH is the
    system's bare /usr/bin:/bin:/usr/sbin:/sbin). PATH itself comes first."""
    home = Path.home()
    dirs = [Path(p) for p in os.environ.get("PATH", "").split(os.pathsep) if p]
    dirs += [home / ".local" / "bin", home / "Library" / "pnpm", Path("/opt/homebrew/bin"), Path("/usr/local/bin"), home / ".volta" / "bin",
             home / ".npm-global" / "bin", home / ".bun" / "bin"]
    nvm = home / ".nvm" / "versions" / "node"
    if nvm.is_dir():
        def number(p: Path):
            try:
                return tuple(int(x) for x in p.name.lstrip("v").split("."))
            except ValueError:
                return (0,)
        dirs += [v / "bin" for v in sorted((d for d in nvm.iterdir() if d.is_dir()), key=number, reverse=True)]
    seen: set[str] = set()
    return [d for d in dirs if not (str(d) in seen or seen.add(str(d)))]


def find_tool(name: str) -> Path | None:
    for d in tool_dirs():
        p = d / name
        if p.is_file() and os.access(p, os.X_OK):
            return p
    return None


def tool_env(*first: Path, ssh: bool = False) -> dict:
    """The environment of a build or version-control program this module starts: who the user is, a PATH, and nothing else.
    In particular none of the provider keys that strata.config may have read from .env into this process."""
    env = {k: os.environ[k] for k in ("HOME", "USER", "LOGNAME", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE", "SHELL") if os.environ.get(k)}
    parts = [str(p) for p in first] + [p for p in os.environ.get("PATH", "").split(os.pathsep) if p] + SYSTEM_PATH.split(":")
    seen: set[str] = set()
    env["PATH"] = os.pathsep.join(p for p in parts if not (p in seen or seen.add(p)))
    if ssh and os.environ.get("SSH_AUTH_SOCK"):
        env["SSH_AUTH_SOCK"] = os.environ["SSH_AUTH_SOCK"]
    if offline.refused():
        env.update(offline.PROGRAMS)
    return env


def _run(cmd: list[str], cwd: Path, env: dict, seconds: float) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, cwd=str(cwd), env=env, capture_output=True, text=True, timeout=seconds, stdin=subprocess.DEVNULL)
        return r.returncode, ((r.stdout or "") + (r.stderr or ""))[-2000:]
    except subprocess.TimeoutExpired:
        return 124, f"stopped after {seconds:.0f} s"
    except OSError as e:
        return 127, f"{type(e).__name__}: {e}"


def _last_line(said: str, code: int) -> str:
    lines = [ln.strip() for ln in said.strip().splitlines() if ln.strip()]
    return _tidy(lines[-1])[:300] if lines else f"exit code {code}"


# ----------------------------------------------------------------------------- the built interface
SOURCES = ("src", "public", "index.html", "package.json", "pnpm-lock.yaml", "vite.config.ts", "tsconfig.json")
CARRIED = ".carried"  # in assets/: the files of the build before, kept one more round for pages that are still open


def interface_dir() -> Path:
    """Where the server looks for the built interface (strata.api.app)."""
    return Path(os.environ.get("STRATA_FRONTEND_DIST") or _repo() / "frontend" / "dist")


def _newest_source_stat(frontend: Path) -> tuple[float, int]:
    """The modification time of the newest source file, as seconds and as nanoseconds. The nanoseconds are what a build is
    stamped with: a time set from them reads back as exactly the same seconds, so the build compares equal, not older."""
    newest, newest_ns = 0.0, 0

    def see(s: os.stat_result) -> None:
        nonlocal newest, newest_ns
        if s.st_mtime_ns > newest_ns:
            newest, newest_ns = s.st_mtime, s.st_mtime_ns

    for name in SOURCES:
        p = frontend / name
        if p.is_file():
            see(p.stat())
        elif p.is_dir():
            for root, _dirs, files in os.walk(p):
                for f in files:
                    if f != ".DS_Store":
                        try:
                            see(os.stat(os.path.join(root, f)))
                        except OSError:
                            pass
    return newest, newest_ns


def newest_source(frontend: Path) -> float:
    return _newest_source_stat(frontend)[0]


def _dependencies_installed(frontend: Path) -> bool:
    """Whether the program the build runs is installed. An empty or half-filled node_modules (a failed install leaves one)
    does not count, so the install is tried again."""
    bin_dir = frontend / "node_modules" / ".bin"
    return any((bin_dir / name).exists() for name in ("vite", "vite.cmd"))


INSTALLED = ".strata-installed"  # in node_modules: a hash of the files the dependencies were last installed from here
LOCKFILES = ("pnpm-lock.yaml", "package-lock.json")
INSTALL_RECORDS = (".modules.yaml", ".package-lock.json")  # in node_modules: what pnpm and npm write at each install


def _dependency_hash(frontend: Path) -> str:
    h = hashlib.sha256()
    for name in ("package.json", *LOCKFILES):
        try:
            data = (frontend / name).read_bytes()
        except OSError:
            continue
        h.update(name.encode() + b"\0" + data + b"\0")
    return h.hexdigest()


def _mark_installed(frontend: Path) -> None:
    """Remember what the dependencies were installed from. Only into a node_modules that is there; never made for it."""
    try:
        (frontend / "node_modules" / INSTALLED).write_text(_dependency_hash(frontend) + "\n")
    except OSError:
        pass


def _install_needed(frontend: Path) -> bool:
    """Whether the dependencies must be installed before a build: they are missing, or package.json or a lockfile changed
    since they were installed (the owner pulled in a terminal). Without the marker (an install made by scripts/setup.sh or
    by hand), a package.json or lockfile newer than the package manager's own record of its last install counts as changed;
    otherwise what is there is taken as installed and the marker written."""
    if not _dependencies_installed(frontend):
        return True
    modules = frontend / "node_modules"
    try:
        return (modules / INSTALLED).read_text().strip() != _dependency_hash(frontend)
    except FileNotFoundError:
        pass
    except OSError:
        return True
    records = [modules / r for r in INSTALL_RECORDS if (modules / r).is_file()] or [modules]
    try:
        installed = max(r.stat().st_mtime for r in records)
    except OSError:
        return True
    for name in ("package.json", *LOCKFILES):
        try:
            if (frontend / name).stat().st_mtime > installed:
                return True
        except OSError:
            continue
    _mark_installed(frontend)
    return False


def _carry(old_assets: Path, new_assets: Path) -> None:
    """A page that is open keeps asking for the script files of the build it was loaded from. Those of the build being
    replaced are copied into the new one (their names carry a hash, so nothing is overwritten) and dropped one build later."""
    if not old_assets.is_dir() or not new_assets.is_dir():
        return
    try:
        before = set((old_assets / CARRIED).read_text().split("\n"))
    except OSError:
        before = set()
    kept = []
    for f in sorted(old_assets.iterdir()):
        if f.is_file() and f.name != CARRIED and f.name not in before and not (new_assets / f.name).exists():
            try:
                shutil.copy2(f, new_assets / f.name)
                kept.append(f.name)
            except OSError:
                pass
    (new_assets / CARRIED).write_text("\n".join(kept))


def _tools_identity(*programs: Path) -> list:
    """What a remembered build failure was made with: each program's real path and modification time. Installing another
    Node.js or pnpm (or another version through nvm) changes it, and a failure remembered with other tools is tried again
    (V13, macos-app-7). No program is run for this, so a check stays quick."""
    out = []
    for p in programs:
        try:
            real = os.path.realpath(p)
            out.append([real, round(os.stat(real).st_mtime, 3)])
        except OSError:
            out.append([str(p), None])
    return out


def _failed_build(frontend: Path, newest: float, tools: list | None) -> str | None:
    """The reason of a remembered build failure that still applies (same sources, same tools), else None. A memo written
    before V13 has no tools and still applies to the same sources only when the tools are not known either."""
    try:
        failed = json.loads((frontend / "node_modules" / ".strata-build" / "failed.json").read_text())
        if abs(float(failed.get("sources", 0)) - newest) >= 1e-6:
            return None
        if tools is not None and failed.get("tools") != tools:
            return None
        return str(failed.get("why") or "The last build of the interface failed.")
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def _forget_failed_build(frontend: Path) -> None:
    try:
        (frontend / "node_modules" / ".strata-build" / "failed.json").unlink()
    except OSError:
        pass


def interface(build: bool = True, retry: bool = False) -> dict:
    """Is the built interface at least as new as its sources? When it is not (or there is none) and `build` is set, build
    it: into a folder beside the dependencies, then swapped in by renaming, so a running server never serves half a build.
    A build that fails leaves the previous one in place, and is not tried again until a source file changes. The
    dependencies are installed first when they are missing or package.json or a lockfile changed since (_install_needed)."""
    t0 = time.time()
    frontend = _repo() / "frontend"
    dist = interface_dir()
    index = dist / "index.html"
    have = index.is_file()

    def out(state: str, detail: str = "", ok: bool | None = None) -> dict:
        return {"ok": have if ok is None else ok, "state": state, "dist": str(dist), "seconds": round(time.time() - t0, 2), "detail": detail}

    if not frontend.is_dir():
        return out("current" if have else "missing", "" if have else "This copy of Strata has no frontend folder, so there is no interface to show.")
    newest = newest_source(frontend)
    if have and index.stat().st_mtime >= newest:
        return out("current")
    if not build:
        return out("stale" if have else "missing")

    def kept(why: str) -> dict:
        return out("kept" if have else "missing", why + (" The interface built earlier is shown; it may be older than the code." if have
                                                         else " There is no built interface to show."))

    work = frontend / "node_modules" / ".strata-build"
    memo = work / "failed.json"
    install = _install_needed(frontend)
    pnpm = find_tool("pnpm")
    npm = None if pnpm else find_tool("npm")
    tool, node = pnpm or npm, find_tool("node")
    if tool is None or node is None:
        return kept("Node.js with pnpm (or npm) was not found on this computer, so the interface could not be built.")
    tools = _tools_identity(tool, node)
    if retry:
        _forget_failed_build(frontend)
    blocked = _failed_build(frontend, newest, tools)
    # a failure remembered on dependencies that are about to be installed again may not happen on the new ones
    if blocked is not None and not install:
        return kept(blocked + " (Not tried again until a source file or Node.js changes, or Try Building Again is chosen.)")
    env = tool_env(tool.parent, node.parent)
    env["CI"] = "1"  # no prompts, no progress animation

    def fail(why: str) -> dict:
        try:
            work.mkdir(parents=True, exist_ok=True)
            memo.write_text(json.dumps({"sources": newest, "why": why, "tools": tools}))
        except OSError:
            pass
        return kept(why)

    if install and offline.refused():
        return kept(offline.sentence("installing what the interface is built with"))
    if install:
        code, said = _run([str(tool), "install", "--frozen-lockfile"] if pnpm else [str(tool), "ci"], frontend, env, 900)
        if code != 0:  # usually the network: not remembered, so the next start tries again
            return kept(f"Installing what the interface is built with failed ({_last_line(said, code)}).")
        _mark_installed(frontend)
    work.mkdir(parents=True, exist_ok=True)
    import fcntl
    with open(work / "lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)  # one build at a time; a second caller waits and then finds the build current
        # The sources as they are before the build starts: the build is stamped with this time, not with the time it ends,
        # so a source edited while it runs is newer than the build and the next call builds again.
        built_from, built_from_ns = _newest_source_stat(frontend)
        if index.is_file() and index.stat().st_mtime >= built_from:
            have = True
            return out("current")
        new = work / f"dist-{os.getpid()}"
        shutil.rmtree(new, ignore_errors=True)
        cmd = [str(tool), "exec", "vite", "build", "--outDir", str(new), "--emptyOutDir"] if pnpm else \
              [str(tool), "exec", "--", "vite", "build", "--outDir", str(new), "--emptyOutDir"]
        code, said = _run(cmd, frontend, env, 900)
        if code != 0 or not (new / "index.html").is_file():
            shutil.rmtree(new, ignore_errors=True)
            why = f"Building the interface failed ({_last_line(said, code)})."
            return kept(why) if code == 124 else fail(why)  # a build that ran out of time may well succeed next time
        placed = _swap_in(new, dist)
        if placed:
            return kept(f"The new build of the interface could not be put in place ({placed}).")
        stamped = Path(os.path.realpath(dist)) / "index.html"
        try:
            os.utime(stamped, ns=(built_from_ns, built_from_ns))
            if stamped.stat().st_mtime < built_from:  # a file system with coarser times: never leave the build looking stale
                os.utime(stamped, None)
        except OSError:
            pass
        try:
            memo.unlink()
        except OSError:
            pass
    have = True
    return out("built")


def _swap_in(new: Path, dist: Path) -> str:
    """Put the build in `new` where `dist` is, by renaming, so a running server never serves half a build. When dist is a
    symbolic link, the folder it points to is replaced and the link is left as it is (a running server resolved the link
    when it started). When the build is on another volume, it is first copied beside dist and then renamed. Returns "" when
    the build is in place, else what went wrong; the previous build is then still in place."""
    real = Path(os.path.realpath(dist))
    pid = os.getpid()
    staged = real.parent / f".{real.name}.new-{pid}"
    old = real.parent / f".{real.name}.old-{pid}"
    try:
        real.parent.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        shutil.rmtree(new, ignore_errors=True)
        return _tidy(f"{type(e).__name__}: {e}")
    shutil.rmtree(staged, ignore_errors=True)
    shutil.rmtree(old, ignore_errors=True)
    _carry(real / "assets", new / "assets")
    try:
        os.replace(new, staged)
    except OSError:  # another volume (STRATA_FRONTEND_DIST): copy it there first, while the previous build is still served
        try:
            shutil.copytree(new, staged)
        except (OSError, shutil.Error) as e:
            shutil.rmtree(staged, ignore_errors=True)
            return _tidy(f"{type(e).__name__}: {e}")[:300]
        finally:
            shutil.rmtree(new, ignore_errors=True)
    try:
        if real.exists():
            os.replace(real, old)
        os.replace(staged, real)
    except OSError as e:
        if not real.exists() and old.exists():
            try:
                os.replace(old, real)
            except OSError:
                pass
        shutil.rmtree(staged, ignore_errors=True)
        return _tidy(f"{type(e).__name__}: {e}")[:300]
    shutil.rmtree(old, ignore_errors=True)
    return ""


# ----------------------------------------------------------------------------- updates
APP_SOURCES = ("macos/Sources", "macos/icon", "macos/build.sh")


def stamp() -> str:
    """A fingerprint of the application's own sources. The build writes it into the application; when the two differ, the
    installed application was built from other sources than the ones beside it."""
    h = hashlib.sha256()
    root = _repo()
    files: list[Path] = []
    for name in APP_SOURCES:
        p = root / name
        if p.is_file():
            files.append(p)
        elif p.is_dir():
            files += [f for f in p.rglob("*") if f.is_file() and f.name != ".DS_Store"]
    for f in sorted(files):
        h.update(str(f.relative_to(root)).encode())
        h.update(b"\0")
        h.update(f.read_bytes())
        h.update(b"\0")
    return h.hexdigest()[:16] if files else ""


def _git(*args: str, seconds: float = 20) -> tuple[int, str]:
    env = tool_env(ssh=True)
    env.update(GIT_TERMINAL_PROMPT="0", GIT_ASKPASS="/usr/bin/true", SSH_ASKPASS="/usr/bin/true", LC_ALL="C",
               GIT_SSH_COMMAND="ssh -oBatchMode=yes -oConnectTimeout=10")  # never a question nobody can answer
    try:
        r = subprocess.run(["git", "-C", str(_repo()), *args], capture_output=True, text=True, timeout=seconds, env=env, stdin=subprocess.DEVNULL)
        return r.returncode, (r.stdout or "").strip() if r.returncode == 0 else ((r.stderr or r.stdout or "").strip())
    except subprocess.TimeoutExpired:
        return 124, "timed out"
    except OSError as e:
        return 127, type(e).__name__


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _same_remote(a: str, b: str) -> bool:
    def norm(u: str) -> str:
        u = u.strip().lower().removesuffix("/").removesuffix(".git")
        u = re.sub(r"^(ssh://)?git@([^:/]+)[:/]", r"\2/", u)
        return re.sub(r"^https?://([^@/]+@)?", "", u)
    return norm(a) == norm(b)


def git_state(fetch: bool = True, expect_remote: str | None = None) -> dict:
    """This copy against the branch it follows. Never changes a file of the working tree: a fetch only records what the
    remote has. `action` is "update" only when updating is safe by every test here: on the main branch, following the
    expected remote, strictly behind it, and with no edited file."""
    if _carried():
        return {"key": "copy", "state": "carried", "action": None, "sentence": _carries("it is not updated here: a newer one comes as a new application")}
    left = unfinished()
    if left:
        return {"key": "copy", "state": "unfinished", "action": "update", "local": _git("rev-parse", "--short", "HEAD")[1],
                "sentence": f"{left} Finish the Update installs what is missing: it takes about a minute and needs the internet."}
    code, _ = _git("rev-parse", "--is-inside-work-tree")
    if code != 0:
        return {"key": "copy", "state": "not_git", "action": None,
                "sentence": "This copy of Strata is not a git checkout, so it cannot be compared with GitHub."}
    _, head = _git("rev-parse", "--short", "HEAD")
    _, branch = _git("symbolic-ref", "--short", "-q", "HEAD")
    code, upstream = _git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    if code != 0:
        return {"key": "copy", "state": "no_upstream", "action": None, "local": head,
                "sentence": f"This copy ({head}) does not follow a branch on GitHub, so there is nothing to compare it with."}
    remote = upstream.split("/", 1)[0]
    _, url = _git("remote", "get-url", remote)
    off = fetch and offline.refused()
    reached = not off
    if fetch and not off:
        code, _ = _git("fetch", "--quiet", remote, seconds=45)
        reached = code == 0
    code, counts = _git("rev-list", "--left-right", "--count", f"HEAD...{upstream}")
    try:
        ahead, behind = (int(x) for x in counts.split())
    except ValueError:
        ahead = behind = 0
    _, dirty_out = _git("status", "--porcelain", "--untracked-files=no")
    dirty = len([ln for ln in dirty_out.splitlines() if ln.strip()])
    incoming = []
    if behind:
        _, log = _git("log", "--format=%s", f"HEAD..{upstream}", "-n", "8")
        incoming = [_tidy(ln)[:140] for ln in log.splitlines() if ln.strip()]
    d = {"key": "copy", "local": head, "branch": branch, "upstream": upstream, "ahead": ahead, "behind": behind, "changed_files": dirty,
         "incoming": incoming, "reached": reached, "action": None}
    asked = ("" if reached else " Strata is in offline mode, so GitHub was not asked: this is as of the last time it was." if off
             else " GitHub could not be reached just now, so this is as of the last time it was.")
    newer = f"A newer Strata is on GitHub: {_plural(behind, 'change')} this copy does not have."
    if behind and expect_remote and not _same_remote(expect_remote, url):
        d.update(state="other_remote",
                 sentence=newer + " This copy now follows another repository than the one the application was built from, so it is not updated automatically." + asked)
    elif behind and branch not in ("main", "master"):
        d.update(state="other_branch",
                 sentence=newer + f" This copy is on the branch {branch or '(none)'}, not the main one, so it is not updated automatically." + asked)
    elif behind and ahead:
        d.update(state="diverged",
                 sentence=(f"This copy and GitHub have gone separate ways ({ahead} here only, {behind} there only), so it is not "
                           f"updated automatically.{asked}"))
    elif behind and dirty:
        d.update(state="behind_dirty",
                 sentence=(newer + f" But {_plural(dirty, 'file')} of this copy {'has' if dirty == 1 else 'have'} been edited and not "
                           f"committed, so it is not updated automatically.{asked}"))
    elif behind:
        d.update(state="behind", action="update", sentence=newer + asked)
    elif ahead:
        d.update(state="ahead", sentence=f"This copy ({head}) is newer than GitHub by {_plural(ahead, 'change')}: nothing to fetch.{asked}")
    else:
        d.update(state="current" if reached else "unknown",
                 sentence=(f"This copy ({head}) is the same as GitHub's." if reached
                           else f"GitHub {'was not asked (Strata is in offline mode)' if off else 'could not be reached'}. This copy ({head}) matched it the last time it was."))
    if dirty and not behind:
        d["sentence"] += f" {_plural(dirty, 'file')} of this copy {'has' if dirty == 1 else 'have'} been edited and not committed."
    return d


def engine_state(started: str | None, external: bool = False) -> dict:
    """Whether the running engine was started before the code now on disk was last changed."""
    if not started:
        return {"key": "engine", "state": "unknown", "action": None, "sentence": "The engine is not running, so there is nothing to compare."}
    try:
        t = datetime.fromisoformat(started.replace("Z", "+00:00"))
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
    except ValueError:
        return {"key": "engine", "state": "unknown", "action": None, "sentence": "The engine did not say when it was started."}
    if _newest_code() > t.timestamp() + 1:
        if external:
            return {"key": "engine", "state": "restart_needed", "action": None,
                    "sentence": "Strata's code was changed after the engine was started. That engine was started outside this application "
                                "(from a terminal): restart it there to run the current code."}
        return {"key": "engine", "state": "restart_needed", "action": "restart",
                "sentence": "Strata's code was changed after the engine was started. Restart Strata to run the current code."}
    return {"key": "engine", "state": "current", "action": None, "sentence": "The engine is running the code that is on this computer."}


def app_state(installed: str | None) -> dict:
    now = stamp()
    if not installed or not now:
        return {"key": "app", "state": "unknown", "action": None, "sentence": "The application could not be compared with its source."}
    if installed != now:
        return {"key": "app", "state": "rebuild_needed", "action": "rebuild",
                "sentence": "The Strata application was built from other sources than the ones in this copy. Rebuild it to bring it up to date."}
    return {"key": "app", "state": "current", "action": None, "sentence": "The Strata application matches its source."}


def interface_state() -> dict:
    st = interface(build=False)
    if st["state"] == "current":
        return {"key": "interface", "state": "current", "action": None, "sentence": "The interface is built from the current sources."}
    # a build that failed is not tried again by a restart while its memo applies, so a restart is not offered then: the
    # owner is told why and offered a build that disregards the memo (V13, macos-app-7)
    frontend = _repo() / "frontend"
    pnpm = find_tool("pnpm")
    tool, node = pnpm or find_tool("npm"), find_tool("node")
    why = _failed_build(frontend, newest_source(frontend), _tools_identity(tool, node) if tool and node else None) \
        if frontend.is_dir() else None
    if why is not None:
        what = "The interface has not been built" if st["state"] == "missing" else "The interface shown is older than its sources"
        return {"key": "interface", "state": st["state"], "action": "retry_interface",
                "sentence": f"{what}: the last build failed. {why} If you have fixed its cause, try building it again."}
    if st["state"] == "missing":
        return {"key": "interface", "state": "missing", "action": "restart",
                "sentence": "The interface has not been built. Restart Strata to build it." + (f" {st['detail']}" if st["detail"] else "")}
    return {"key": "interface", "state": "stale", "action": "restart",
            "sentence": "The interface shown is older than its sources. Restart Strata to build the current one."}


def tools_state() -> dict | None:
    """Strata's research tools for Claude Code need the package mcp, an extra that the documented setup did not install
    (macos-app-5). Without it every question ends with "could not start Strata's research tools", which a restart cannot
    fix. None when it is installed (nothing to say)."""
    if _importable("mcp"):
        return None
    why = ("The research tools that Claude Code uses to answer questions are not installed in Strata's Python "
           "environment (the package mcp is missing), so questions to Claude Code cannot be answered. ")
    if _carried():
        return {"key": "tools", "state": "missing", "action": None, "sentence": why + "Install them from the installed Strata: Check for Updates in its menu."}
    return {"key": "tools", "state": "missing", "action": "install_tools",
            "sentence": why + "Install them here: it takes about a minute and needs the internet."}


def install_tools() -> dict:
    """Install the extras the application needs (mcp for Claude Code's research tools, ml), keeping what is installed."""
    if _carried():  # this code would be installed in the place of the installed copy's
        return {"ok": False, "sentence": _carries("it installs nothing")}
    if offline.refused():
        return {"ok": False, "sentence": offline.sentence("installing the research tools")}
    cmd, env = _python_installer("backend[mcp,ml]")
    if cmd is None:
        return {"ok": False, "sentence": "No installer was found for this Python environment (neither pip nor uv), so nothing was installed."}
    code, said = _run(cmd, _repo(), env, 900)
    if code != 0:
        return {"ok": False, "sentence": f"Installing the research tools failed ({_last_line(said, code)}). Check the internet connection, then try again."}
    ok = _importable("mcp")
    return {"ok": ok, "sentence": ("The research tools are installed. Restart Strata so that its engine uses them." if ok else
                                   "The installer finished, but the package mcp still cannot be found in this environment.")}


def updates(app_stamp: str | None = None, engine_started: str | None = None, fetch: bool = True, expect_remote: str | None = None,
            external: bool = False) -> dict:
    items = [git_state(fetch=fetch, expect_remote=expect_remote), engine_state(engine_started, external)]
    if not _carried():  # an application that carries its code and pages was built from them
        items += [interface_state(), app_state(app_stamp)]
    tools = tools_state()
    if tools is not None:
        items.append(tools)
    if external:  # an engine the application did not start is not restarted or updated from the application
        for it in items:
            if it["action"] in ("update", "restart"):
                it["action"] = None
                if it["key"] == "copy":
                    it["sentence"] += " Strata is running from a terminal now: stop it there first, and the application can update this copy."
    return {"ok": True, "items": items, "updating": updating()}


BUSY = {"ok": False, "state": "busy", "steps": [], "changed": False, "rebuild_app": False,
        "sentence": "An update of this copy of Strata is already running."}


def update(expect_remote: str | None = None) -> dict:
    """Fast-forward this copy to the branch it follows, then bring what depends on the changed files up to date. Refuses
    unless git_state says "update": nothing of the owner's is ever overwritten or merged. The caller stops the engine first.

    The whole run holds a lock on .git/strata-update.lock, so a second update waits for nothing and changes nothing, and
    the application can see (where, updates) that one is running before it starts an engine on a copy being rewritten."""
    try:
        import fcntl
    except ImportError:  # Windows: no lock
        return _update(expect_remote)
    path = None if _carried() else _update_lock_file()  # carried code refuses, and leaves nothing in the installed copy
    if path is None:
        return _update(expect_remote)
    try:
        lock = open(path, "a")
    except OSError:  # .git cannot be written to; the merge will say so
        return _update(expect_remote)
    with lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return dict(BUSY)
        except OSError:
            pass
        return _update(expect_remote)


def _in_the_way(upstream: str) -> list[str]:
    """Files of this copy that git does not track (ignored or untracked) at a place where the incoming commits add a file.
    git treats an ignored file as expendable and overwrites it in a merge without a word, so these are found first. Renames
    are not detected, so a file the incoming commits move to a new place counts as added there."""
    code, out = _git("diff", "--name-only", "-z", "--no-renames", "--diff-filter=A", "HEAD", upstream)
    if code != 0:
        return []
    root = _repo()
    found: list[str] = []
    looked: set[str] = set()
    for name in (n for n in out.split("\0") if n):
        parts = name.split("/")
        for i in range(1, len(parts) + 1):
            here = "/".join(parts[:i])
            if here in looked:
                continue
            looked.add(here)
            p = root / here
            if i < len(parts):  # a folder on the way: only a file or a link there is in the way
                if not (p.is_symlink() or (p.exists() and not p.is_dir())):
                    continue
            elif not os.path.lexists(p):
                continue
            code, _ = _git("--literal-pathspecs", "ls-files", "--error-unmatch", "--", here)
            if code != 0:
                found.append(here)
    return found


def _python_installer(target: str) -> tuple[list[str] | None, dict]:
    """The command that installs the engine's packages into this Python: pip when this environment has it, else uv (an
    environment made by uv has no pip), else None."""
    code, _ = _run([sys.executable, "-m", "pip", "--version"], _repo(), tool_env(), 60)
    if code == 0:
        return [sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "-e", target], tool_env()
    uv = find_tool("uv")
    if uv is not None:
        return [str(uv), "pip", "install", "--quiet", "-p", sys.executable, "-e", target], tool_env(uv.parent)
    return None, {}


def _update(expect_remote: str | None) -> dict:
    steps: list[dict] = []

    def refused(why: str) -> dict:
        return {"ok": False, "steps": steps, "changed": False, "rebuild_app": False, "sentence": why}
    if _carried():
        return refused(_carries("it is not updated here: a newer one comes as a new application"))
    undone = _undo_half_way()  # needs no internet, and gives back a copy that starts
    if undone:
        return refused(undone)
    if undone == "":
        steps.append({"name": "Put back what an update that was cut off had begun to change", "ok": True, "detail": ""})
    if offline.refused():
        return refused(offline.sentence("the update"))
    need, note = lacking(), _note()
    if need:  # the new code is in place already: what is left is what it needs
        before = note["before"] if note and note["to"] == _git("rev-parse", "HEAD")[1] else ""
        steps.append({"name": "Finish what was cut off", "ok": True, "detail": f"still to come: {', '.join(need)}"})
    else:
        st = git_state(fetch=True, expect_remote=expect_remote)
        if st.get("action") != "update":
            return refused("Nothing was changed. " + st.get("sentence", ""))
        blocked = _in_the_way(st["upstream"])
        if blocked:
            named = ", ".join(_tidy(b) for b in blocked[:3]) + (f" (and {len(blocked) - 3} more)" if len(blocked) > 3 else "")
            return refused(f"Nothing was changed. The new version adds files where this copy has files of its own that git does not "
                           f"track, and updating would overwrite them: {named}. Move them away first, then update again.")
        lock_note = _clear_stale_index_lock()
        if lock_note and not lock_note.startswith("removed"):
            steps.append({"name": "Fetch the new version", "ok": False, "detail": lock_note})
            return refused("Nothing was changed. " + lock_note)
        if lock_note:
            steps.append({"name": "Remove a file left by an interrupted git", "ok": True, "detail": lock_note})
        _, before = _git("rev-parse", "HEAD")
        _write_note(before, _git("rev-parse", st["upstream"])[1])
        code, said = _git("merge", "--ff-only", st["upstream"], seconds=120)
        steps.append({"name": "Fetch the new version", "ok": code == 0, "detail": "" if code == 0 else _tidy(said)[-300:]})
        if code != 0:
            left = _undo_half_way()  # git may have been ended while it was writing
            if left:
                return refused(left)
            _drop_note()
            return refused(f"The new version could not be applied ({_last_line(said, code)}); this copy is unchanged.")
    changed = set(_git("diff", "--name-only", before, "HEAD")[1].splitlines()) if before else set()
    ok = True
    if need or "backend/pyproject.toml" in changed:
        extras = [e for e, mod in (("mcp", "mcp"), ("ml", "sklearn")) if _importable(mod)]
        target = "backend" + (f"[{','.join(extras)}]" if extras else "")
        cmd, env = _python_installer(target)
        if cmd is None:
            code, detail = 127, "No installer was found for this Python environment (neither pip nor uv), so its packages could not be installed."
        else:
            code, said = _run(cmd, _repo(), env, 900)
            detail = "" if code == 0 else _last_line(said, code)
        steps.append({"name": "Install what the engine needs", "ok": code == 0, "detail": detail})
        if code != 0 and not before:  # which version this copy had is not known: it stays, and the way on is said
            return refused(f"Installing what the engine needs failed ({detail or 'no reason was given'}), so Strata cannot start yet. "
                           "Check the internet connection, then try again.")
        if code != 0:  # the new code would not start on the old packages: the copy goes back to where it was
            return _put_back(before, steps, "installing what the engine needs")
    if {"frontend/pnpm-lock.yaml", "frontend/package-lock.json", "frontend/package.json"} & changed:
        pnpm = find_tool("pnpm")
        npm = None if pnpm else find_tool("npm")
        tool, node = pnpm or npm, find_tool("node")
        if tool is None or node is None:
            code, detail = 127, ("Node.js with pnpm (or npm) was not found on this computer, so what the interface is built with "
                                 "could not be installed.")
        else:
            env = tool_env(tool.parent, node.parent)
            env["CI"] = "1"
            code, said = _run([str(tool), "install", "--frozen-lockfile"] if pnpm else [str(tool), "ci"], _repo() / "frontend", env, 900)
            detail = "" if code == 0 else _last_line(said, code)
            if code == 0:
                _mark_installed(_repo() / "frontend")
        steps.append({"name": "Install what the interface is built with", "ok": code == 0, "detail": detail})
        if code != 0:  # new pages on old dependencies cannot be built: the copy goes back to where it was
            return _put_back(before, steps, "installing what the interface is built with")
    _drop_note()  # everything the new version needs is in; pages that cannot be built are a matter of their own
    built = interface(build=True)
    good = built["state"] in ("current", "built") or not (_repo() / "frontend").is_dir()
    steps.append({"name": "Build the interface", "ok": good, "detail": built.get("detail", "")})
    ok = ok and good
    failed = [x["detail"] or f"{x['name']} failed." for x in steps if not x["ok"]]
    return {"ok": ok, "steps": steps, "changed": True, "rebuild_app": any(n == a or n.startswith(a + "/") for n in changed for a in APP_SOURCES),
            "sentence": ("Strata is up to date." if ok else
                         "The new version is in place and the engine can start, but the interface could not be built, so the "
                         "interface built earlier is shown and may be older than the code. " + " ".join(failed)
                         + " Choose Check for Updates to try building it again.")}


def _put_back(before: str, steps: list[dict], what: str) -> dict:
    """An update whose install step failed: the new code would not run on what is installed (macos-app-2), so the copy is
    moved back to the commit it had. `git reset --keep` refuses rather than touch a file edited meanwhile (there is none:
    an update starts only on a clean copy). When even that fails, the sentence says exactly what is left to do."""
    detail = next((x["detail"] for x in reversed(steps) if not x["ok"]), "") or "no reason was given"
    code, said = _git("reset", "--keep", before, seconds=120)
    short = before[:7]
    if code == 0:
        _drop_note()
        steps.append({"name": "Put this copy back as it was", "ok": True, "detail": f"back at {short}"})
        # the engine's packages may have been installed for the new version before the step that failed: they are kept (an
        # install is not undone), and the sentence says so instead of "nothing was changed"
        kept = any(x["name"] == "Install what the engine needs" and x["ok"] for x in steps)
        return {"ok": False, "steps": steps, "changed": False, "rebuild_app": False, "put_back": True,
                "sentence": ((f"The update was not applied: {what} failed ({detail}), so this copy was put back to the version it "
                              f"had ({short})" + (", with the engine's packages already installed for the new version kept" if kept
                                                  else "") + ". Strata starts as before. Check the internet connection, then "
                              "choose Update again."))}
    steps.append({"name": "Put this copy back as it was", "ok": False, "detail": _last_line(said, code)})
    return {"ok": False, "steps": steps, "changed": True, "rebuild_app": False, "put_back": False,
            "sentence": (f"The update is not finished: {what} failed ({detail}), and this copy could not be put back to the version "
                         f"it had ({short}): {_last_line(said, code)}. Strata may not start until it is finished. In Terminal, in "
                         f"the Strata folder: git reset --keep {short}")}


INDEX_LOCK_AGE = 10.0  # seconds: a git that is working holds its index.lock open, and for far less than this


LSOF = Path("/usr/sbin/lsof")  # where macOS has it
PROC = Path("/proc")  # Linux's own list of the running processes, with what each has open


def _git_holds(path: Path) -> bool | None:
    """Whether a running process has that file open, or None when that cannot be told. macOS is asked through lsof; Linux, where that
    program may be missing or in another place, through its own list."""
    if not LSOF.is_file():
        return _open_in(PROC, path)
    try:
        r = subprocess.run([str(LSOF), "-t", "--", str(path)], capture_output=True, text=True, timeout=10,
                           env={"PATH": SYSTEM_PATH, "LC_ALL": "C"}, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    return bool(r.stdout.strip())


def _open_in(proc: Path, path: Path) -> bool | None:
    """The same from Linux's list: PID/fd holds one link for each file that process has open. The processes of another user cannot be looked
    into, so of a file another user made nothing is said."""
    try:
        wanted = path.stat()
        processes = [p for p in proc.iterdir() if p.name.isdigit()]
    except OSError:
        return None
    if not processes or wanted.st_uid != os.getuid():
        return None
    for p in processes:
        try:
            files = list((p / "fd").iterdir())
        except OSError:
            continue  # it has ended since, or is another user's
        for f in files:
            try:
                s = f.stat()
            except OSError:
                continue  # closed since
            if (s.st_dev, s.st_ino) == (wanted.st_dev, wanted.st_ino):
                return True
    return False


def _clear_stale_index_lock() -> str:
    """A .git/index.lock left by a git that was ended (a crash, a power cut, a killed editor) makes every merge fail
    (macos-app-6). It is removed only when it is older than INDEX_LOCK_AGE and no process has it open; otherwise the reason is
    said in words. Returns "" when there is no lock, a sentence starting with "removed" when one was removed."""
    lock = _repo() / ".git" / "index.lock"
    try:
        age = time.time() - lock.stat().st_mtime
    except OSError:
        return ""
    held = _git_holds(lock)
    if age >= INDEX_LOCK_AGE and held is False:
        try:
            lock.unlink()
            return f"removed .git/index.lock, left {int(age // 60)} min ago by a git that was interrupted (no program had it open)"
        except OSError as e:
            return f"A file left by an interrupted git (.git/index.lock) blocks the update and could not be removed ({e.strerror})."
    if held:
        return "Another git program is working in this copy of Strata now (it holds .git/index.lock). Wait until it has finished, then update again."
    if held is None:  # it is not removed by itself, so that is not promised
        return ("A file left by git (.git/index.lock) blocks the update, and whether a git program is still using it could not be found out. Choose "
                "Update again in a moment. If this is said again and no git program is running, delete that file.")
    return ("A file left by git (.git/index.lock) blocks the update. If no git program is running, choose Update again in a "
            "moment: the file is then removed.")


def _importable(module: str) -> bool:
    import importlib.util
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


# ----------------------------------------------------------------------------- diagnostics
_QUERY = re.compile(r"(\?)[^\s\"'<>]+")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_LOGIN = re.compile(r"""(?i)\b([a-z][a-z0-9+.-]*://)[^/\s@"']+@""")  # an address with a name and a password in it (a proxy's, a git remote's)
_BEARER = re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]+")
_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]*")
_VALUE = r"""("[^"]*"|'[^']*'|[^\s"']+)"""  # a quoted value with its quotes, else everything up to a space or a quote
_HEADER = re.compile(r"""(?i)\b((?:proxy-)?authorization)(["']?\s*[:=]\s*)("[^"]*"|'[^']*'|[^"',}\]]+)""")
_ASSIGNED = re.compile(r"""(?i)\b([A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|AUTH)[A-Z0-9_]*)(["']?\s*[=:]\s*)""" + _VALUE)
# A run of the characters of keys and of base64 (with "." so that a dotted name is seen whole, and padding at its end). Which
# runs are secrets is decided by _secretish: file names, paths, host names and versions are not.
_RUN = re.compile(r"(?<![\w/.~+-])[A-Za-z0-9_+/.-]{24,}={0,2}")
_KEYS = re.compile(r"\b(sk-[A-Za-z0-9_\-]{6,}|AIza[0-9A-Za-z_\-]{20,}|PK[A-Z0-9]{16,}|AK[A-Z0-9]{16,})")
LINE_LIMIT = 2000  # a line is cut to this many characters before any pattern runs, so none can take long


def _hide(m: re.Match) -> str:
    v = m.group(3)
    q = v[0] if len(v) >= 2 and v[0] in "\"'" and v[-1] == v[0] else ""
    return m.group(1) + m.group(2) + q + "[removed]" + q


def _mixed(s: str) -> float:
    """How often neighbouring characters change between lower case, upper case and digit. Random key material changes all
    the time; words and paths, even in camelCase, rarely."""
    kinds = ["u" if c.isupper() else "l" if c.islower() else "d" if c.isdigit() else "" for c in s]
    return sum(1 for a, b in zip(kinds, kinds[1:]) if a and b and a != b) / max(1, len(s))


def _secretish(m: re.Match) -> str:
    run = m.group(0)
    core = run.rstrip(".")  # the full stop of a sentence is not part of the key
    body = core.rstrip("=")
    if len(body) < 24 or "." in body or body.startswith("/") or "//" in body:
        return run  # a file name, a path, a host name, a version or a module: never a key (tokens with dots are _JWT's)
    if not (any(c.isdigit() for c in body) and any(c.isalpha() for c in body)):
        return run
    if ("/" in body or "+" in body) and not (any(c.isupper() for c in body) and any(c.islower() for c in body) and _mixed(body) >= 0.25):
        return run  # a relative path such as frontend/src/components/Chart3D
    return "[removed]" + run[len(core):]


def _tidy(line: str, secrets: list[str] | None = None) -> str:
    """Text made safe to copy into a message to somebody else: no configured credential, nothing shaped like a key, a
    token or an e-mail address, no query string, and the home folder and the user's name written as ~ and (user)."""
    t = str(line)
    for v in secrets or ():
        if v and v in t:
            t = t.replace(v, "[removed]")
    return "\n".join(_tidy_line(x) for x in t.split("\n"))


def _tidy_line(t: str) -> str:
    if len(t) > LINE_LIMIT:
        t = t[:LINE_LIMIT] + " …[cut]"
    t = _LOGIN.sub(r"\1", t)
    t = _QUERY.sub(r"\1…", t)
    t = _JWT.sub("[removed]", t)
    t = _HEADER.sub(_hide, t)
    t = _BEARER.sub(r"\1 [removed]", t)
    t = _ASSIGNED.sub(_hide, t)
    t = _KEYS.sub("[removed]", t)
    t = _RUN.sub(_secretish, t)
    t = _EMAIL.sub("[removed]", t)
    home = str(Path.home())
    if len(home) > 1:
        t = t.replace(home, "~")
    user = os.environ.get("USER") or Path.home().name
    if user and len(user) >= 3:  # in any letter case, and also with a possessive s (as in a computer's name)
        t = re.sub(r"(?i)(?<![A-Za-z0-9_])" + re.escape(user) + r"(?=s?(?![A-Za-z0-9_]))", "(user)", t)
    return t


def _tail(path: str | None, lines: int) -> list[str]:
    if not path:
        return []
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - 200_000))
            text = f.read().decode("utf-8", "replace")
    except OSError:
        return []
    return text.splitlines()[-lines:]


def diagnostics(launcher_log: str | None = None, engine_log: str | None = None, notes: list[str] | None = None, lines: int = 150) -> dict:
    """The text behind "Copy Diagnostics": what is installed, what is running, and the ends of both logs. Every line goes
    through _tidy, with the configured credentials among what it removes (they are read only to be removed)."""
    try:
        from strata.api.settings import known_secret_values
        secrets = known_secret_values()
    except Exception:  # noqa: BLE001  (the shapes of keys are still removed)
        secrets = []
    out: list[str] = [f"Strata diagnostics, {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')} UTC"]

    def part(title: str, fn) -> None:
        try:
            got = fn()
        except Exception as e:  # noqa: BLE001  (a part that cannot be read says so; the rest is still worth having)
            got = [f"could not be read ({type(e).__name__})"]
        out.append("")
        out.append(title)
        out.extend("  " + x for x in got)

    def versions() -> list[str]:
        import platform
        w = where()
        run = [f"server process {r['pid']} on port {r['port']} (found by its {r['source']}" + (", started by the application)" if r["desktop"] else ")")
               for r in w["running"]] or ["no server holds the data folder"]
        return [f"engine {w['engine_version']}, Python {w['python']}, macOS {platform.mac_ver()[0] or platform.platform()}",
                f"copy of Strata: {w['home']}" + (f", carried by the application; installed copy: {w['installed']}" if _carried() else ""),
                f"data folder: {w['data_dir']}" + ("" if w["ok"] else " (not there)"), *([w["unfinished"]] if w["unfinished"] else []), *run]

    def built() -> list[str]:
        st = interface(build=False)
        return [f"interface: {st['state']}" + (f" ({st['detail']})" if st["detail"] else "")]

    def claude() -> list[str]:
        from strata.ai import claude_code as CC
        p = CC.find_program()
        if p is None:
            return ["Claude Code: not found"]
        if offline.offline():  # offline, the program is not started at all: not even to ask its version
            return [f"Claude Code: {p} (Strata is running offline, so the program was not asked for its version or sign-in)"]
        s = CC.signed_in(p)
        return [f"Claude Code: {p}, {CC.version(p) or 'version unknown'}, " + {True: "signed in", False: "NOT signed in", None: "sign-in state unknown"}[s]]

    def code() -> list[str]:
        g = git_state(fetch=False)
        return [g.get("sentence", "")]

    part("Installed", versions)
    part("Interface", built)
    part("Claude Code", claude)
    part("This copy", code)
    if notes:
        out.append("")
        out.append("Application")
        out.extend("  " + str(n) for n in notes)
    for title, path in (("Application log (latest lines)", launcher_log), ("Engine log (latest lines)", engine_log)):
        out.append("")
        out.append(title)
        tail = _tail(path, lines)
        out.extend("  " + x for x in tail) if tail else out.append("  (empty)")
    return {"ok": True, "text": "\n".join(_tidy(x, secrets) for x in out)}


# ----------------------------------------------------------------------------- command line
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m strata.desktop", description=(__doc__ or "").split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("where")
    p = sub.add_parser("interface")
    p.add_argument("--check", action="store_true", help="only report; build nothing")
    p.add_argument("--retry", action="store_true", help="build even when the last build failed on the same sources")
    for name in ("updates", "update"):
        p = sub.add_parser(name)
        p.add_argument("--expect-remote", default="")
        if name == "updates":
            p.add_argument("--app-stamp", default="")
            p.add_argument("--engine-started", default="")
            p.add_argument("--external", action="store_true", help="the running engine was not started by the application")
            p.add_argument("--no-fetch", action="store_true")
    p = sub.add_parser("diagnostics")
    p.add_argument("--launcher-log", default="")
    p.add_argument("--engine-log", default="")
    p.add_argument("--note", action="append", default=[])
    sub.add_parser("stamp")
    sub.add_parser("install-tools")
    sub.add_parser("folder").add_argument("path")
    sub.add_parser("new-folder")
    sub.add_parser("new-database")
    sub.add_parser("first-backup").add_argument("--into", required=True)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "where":
            out = where()
        elif a.cmd == "interface":
            out = interface(build=not a.check, retry=a.retry and not a.check)
        elif a.cmd == "updates":
            out = updates(a.app_stamp or None, a.engine_started or None, fetch=not a.no_fetch, expect_remote=a.expect_remote or None, external=a.external)
        elif a.cmd == "update":
            out = update(expect_remote=a.expect_remote or None)
        elif a.cmd == "diagnostics":
            out = diagnostics(a.launcher_log or None, a.engine_log or None, a.note)
        elif a.cmd == "install-tools":
            out = install_tools()
        elif a.cmd == "folder":
            out = folder(a.path)
        elif a.cmd == "new-folder":
            out = new_folder()
        elif a.cmd == "new-database":
            out = new_database()
        elif a.cmd == "first-backup":
            out = first_backup(a.into)
        else:
            out = {"ok": True, "stamp": stamp()}
    except Exception as e:  # noqa: BLE001  (the application shows this sentence; a traceback would tell its user nothing)
        from strata.core import disk
        out = {"ok": False, "error": disk.said(e) or _tidy(f"{type(e).__name__}: {e}")[:400]}
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
