"""What Strata is calculating right now, in one place, whoever asked for it.

A plan can be run by a page (the web server), by Claude Code (its own MCP process), or from the command line, and each of them
has its own pool of workers. So the list is kept in files: one small JSON file for each piece of work, in DATA/work, written by
the process that does it. Any of them can be read by the web server (GET /api/work), and any of them can be stopped: asking is
writing an empty `<id>.stop` beside the file, which the process that owns the work looks for while it waits for its worker.

    w = begin("backtest", "Follow the opening candle", by="page", total=5)
    ... w.step(done=3, result="085e0cb73024") ...
    w.end("finished")          # finished | stopped | failed

An entry whose process has gone is not running: it is reported as `lost`, never as finished, and removed by the next `begin`.
Nothing here decides anything about a calculation, and a folder that cannot be written never stops one.

A job of the application (a fetch that ends by running a plan again) is in the list of the application's jobs already. Its process
gives its calculations a Work without a folder, `Work(None, ..., asked=...)`: they belong to that one entry, and cancelling the job
stops them.

The same folder holds `run-<plan>.lock` while that plan is calculated, for whoever asks for the same (strata.plan.worker.turn).
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import secrets
import threading
import time
from collections.abc import Callable
from pathlib import Path

WORK_ID = re.compile(r"^w[0-9a-f]{12}$")
BEAT_SECONDS = 5.0
SILENT_SECONDS = 60.0  # work that was touching its file and has not for this long is not running (its process number may be another's now)
KEEP_SECONDS = 15 * 60  # how long an ended piece of work stays in the list, so that a page opened again can say how it ended
_here = threading.local()  # the piece of work this thread is doing (a batch's threads are given their batch's)


def folder(root: Path | str | None = None) -> Path:
    if root is None:
        from strata.config import get_settings
        root = get_settings().data_dir
    return Path(root) / "work"


def _alive(pid: int) -> bool:
    """Whether a process of that number exists. A number is used again after a restart of the computer, so work that has a
    calculation under way also touches its file every few seconds (`beat`): see `_lost`."""
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True
    return True


def _lost(d: dict, touched: float) -> bool:
    return not _alive(int(d.get("pid") or 0)) or (bool(d.get("beats")) and time.time() - touched > SILENT_SECONDS)


class Work:
    """One piece of work, owned by this process. With no `root` it is kept in no list and cannot be stopped from elsewhere, unless `asked`
    says when it is to stop; `stopped` is then whether something of it was told to. `can_stop` False: nothing in it looks for a stop."""

    def __init__(self, root: Path | None, kind: str, title: str, by: str = "", total: int = 1, href: str | None = None, parent: str | None = None,
                 can_stop: bool = True, asked: Callable[[], bool] | None = None):
        self.id = "w" + secrets.token_hex(6)
        self.root = root
        self.stopped, self._asked = False, asked
        self._lock = threading.Lock()
        self._last = 0.0
        self.state = {"id": self.id, "pid": os.getpid(), "kind": kind, "title": (title or "").strip()[:200], "by": by, "status": "running", "started": time.time(),
                      "ended": None, "done": 0, "total": max(1, int(total)), "now": "", "results": [], "href": href, "parent": parent, "error": None,
                      "can_stop": can_stop}
        self._write()

    @property
    def path(self) -> Path:
        return self.root / f"{self.id}.json"

    def _write(self) -> None:
        if self.root is None:
            return
        with contextlib.suppress(OSError):
            self.root.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(f".{threading.get_ident()}.tmp")
            tmp.write_text(json.dumps(self.state))
            os.replace(tmp, self.path)
            self._last = time.time()

    def step(self, done: int | None = None, now: str | None = None, result: str | None = None, add: int = 0) -> None:
        with self._lock:
            if done is not None:
                self.state["done"] = done
            self.state["done"] += add
            if now is not None:
                self.state["now"] = now[:200]
            if result and result not in self.state["results"]:
                self.state["results"].append(result)
            self._write()

    def stopping(self) -> bool:
        """Whether a stop was asked for. Asked many times a second by the one waiting for a worker, so it is also the sign of life."""
        if self._asked is not None and self._asked():
            self.stopped = True
        if self.root is None:
            return self.stopped
        if time.time() - self._last > BEAT_SECONDS:
            with self._lock:
                self.state["beats"] = True
                self._write()
        return (self.root / f"{self.id}.stop").exists()

    def end(self, status: str, error: str | None = None) -> None:
        with self._lock:
            if self.state["status"] != "running":
                return
            self.state.update(status=status, ended=time.time(), error=(error or None) and error[:400])
            self._write()
        if self.root is not None:
            with contextlib.suppress(OSError):
                (self.root / f"{self.id}.stop").unlink()


def begin(kind: str, title: str, by: str = "", total: int = 1, root: Path | str | None = None, href: str | None = None, parent: str | None = None,
          listed: bool = True, can_stop: bool = True) -> Work:
    if not listed:
        return Work(None, kind, title, by, total, href, parent, can_stop)
    where = folder(root)
    sweep(where)
    return Work(where, kind, title, by, total, href, parent, can_stop)


def current() -> Work | None:
    """The piece of work this thread is part of, or None."""
    return getattr(_here, "work", None)


@contextlib.contextmanager
def doing(w: Work | None):
    """The calculations this thread asks for inside the block belong to `w`: stopping it stops them."""
    before = current()
    _here.work = w
    try:
        yield w
    finally:
        _here.work = before


def _read(f: Path) -> dict | None:
    try:
        d = json.loads(f.read_text())
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) and WORK_ID.match(str(d.get("id") or "")) else None


def listing(root: Path | str | None = None, recent_seconds: float = KEEP_SECONDS) -> list[dict]:
    """Every piece of work, newest first: the running ones, and those that ended in the last `recent_seconds`."""
    out, now = [], time.time()
    try:
        files = list(folder(root).glob("w*.json"))
    except OSError:
        return []
    for f in files:
        d = _read(f)
        if d is None:
            continue
        if d["status"] == "running":
            touched = now
            with contextlib.suppress(OSError):
                touched = f.stat().st_mtime
            if _lost(d, touched):
                d.update(status="lost", ended=touched)
        if d["status"] != "running" and now - float(d.get("ended") or d["started"]) > recent_seconds:
            continue
        d["stopping"] = d["status"] == "running" and f.with_suffix(".stop").exists()
        out.append(d)
    return sorted(out, key=lambda d: -float(d["started"]))


def stop(work_id: str, root: Path | str | None = None) -> bool:
    """Ask for a piece of work to stop. True when it was running and can be stopped (its owner stops it within a fraction of a second)."""
    if not WORK_ID.match(work_id or ""):
        return False
    where = folder(root)
    d = _read(where / f"{work_id}.json")
    if d is None or d["status"] != "running" or not d.get("can_stop", True) or not _alive(int(d.get("pid") or 0)):
        return False
    (where / f"{work_id}.stop").touch()
    return True


def stop_all_mine(root: Path | str | None = None) -> int:
    """Ask everything this process is doing to stop (the application is quitting). How many there were."""
    return sum(stop(d["id"], root) for d in listing(root) if d["status"] == "running" and d.get("pid") == os.getpid())


def sweep(where: Path) -> None:
    """Remove what ended long ago, and what a process that is gone left behind."""
    now = time.time()
    with contextlib.suppress(OSError):
        for f in [*where.glob("w*"), *where.glob("run-*.lock")]:
            with contextlib.suppress(OSError):
                if now - f.stat().st_mtime < KEEP_SECONDS:
                    continue
                d = _read(f) if f.suffix == ".json" else None
                if d is not None and d["status"] == "running" and _alive(int(d.get("pid") or 0)):
                    continue
                f.unlink()
