"""The research toolkit: the small set of typed tools a language model drives Strata with.

A model (the one inside the application, or any assistant connected through the local MCP server) is given these tools and
nothing else. It reads the user's request, writes a research plan (`strata.plan.schema`), and the tools check the plan, run
it, and hand back figures, the sessions or trades behind them, and data for a chart. The tools interpret no English: a plan
says exactly what is calculated, and what a plan cannot say is refused, never approximated.

Every tool takes plain JSON and returns plain JSON. A failure is returned, not raised, as {"error": {"kind", "message",
"problems": [{"path", "message"}], "hint"}}; `problems` name the place in the plan and say what to write instead.

What a tool can reach is fixed here (the module `worker` holds the limits on time, memory and concurrency):
  - the market store, read only; the application's saved research, read only (the database is opened read-only)
  - its own folder of results, `<data>/plan_results`, addressed by a 12-character id and never by a path
    (`Limits.results_mb` bounds its size, 1 MB being 1,048,576 bytes: a run_study or run_backtest that starts when the folder
    holds the limit is refused; the bound is checked when a run starts, so runs already in progress still store their
    results; nothing is ever deleted)
  - no brokerage, no network, no credentials, no file named by the caller
"""
from __future__ import annotations

import difflib
import hashlib
import json
import logging
import math
import re
import secrets
import sqlite3
import tempfile
import threading
import time as _time
from dataclasses import dataclass
import calendar as _cal
import contextlib
import errno
import copy
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter, ValidationError

from strata.plan import guide as G
from strata.plan import render as R
from strata.plan import result as RS
from strata.plan import schema as S
from strata.plan import stats as ST
from strata.plan import validate as V
from strata.plan import words, work
from strata.plan.worker import CODE_AT_IMPORT, CODE_PACKAGES, NOT_CALCULATION, STOPPED, Inline, JobError, calculation_code, turn  # noqa: F401  (the names are this module's too)

PLAN = TypeAdapter(S.Plan)
RESULT_ID = re.compile(r"^[0-9a-f]{12}$")
NOTHING_RAN = ("Nothing was calculated. Correct the plan and send it again (`plan_guide` describes every field). If the request needs "
               "something the plan has no place for, do not leave it out and do not replace it with something close: tell the user what cannot be calculated.")


@dataclass(frozen=True)
class Limits:
    study_seconds: float = 60.0
    backtest_seconds: float = 240.0
    rows_per_call: int = 500
    bars_per_call: int = 400
    list_per_call: int = 50
    text_chars: int = 2000
    results_mb: float = 2048.0  # the folder of stored results (1 MB = 1,048,576 bytes): a run that starts when the folder holds this much is
    # refused (nothing is deleted). It is checked when a run starts, so runs already in progress still store their results.


class ToolError(Exception):
    def __init__(self, kind: str, message: str, problems: list | None = None, hint: str = ""):
        super().__init__(message)
        self.kind, self.message, self.problems, self.hint = kind, message, problems or [], hint

    def body(self) -> dict:
        e: dict = {"kind": self.kind, "message": self.message}
        if self.problems:
            e["problems"] = self.problems
        if self.hint:
            e["hint"] = self.hint
        return {"error": e}


# ----------------------------------------------------------------------------- saying what is wrong with a plan
def _models() -> dict:
    by: dict = {}
    for name in dir(S):
        cls = getattr(S, name)
        if isinstance(cls, type) and issubclass(cls, S.Node) and cls is not S.Node:
            f = cls.model_fields.get("type")
            for tag in (getattr(f.annotation, "__args__", ()) if f is not None else ()):
                by.setdefault(tag, []).append(cls)
    return by


BY_TAG = _models()
BY_KEY = {"at": "At", "from": "At", "to": "At", "time": "At", "period": "Period", "columns": "Column", "groups": "Group", "legs": "Leg", "entry": "Entry",
          "exits": "Exits", "size": "Size", "account": "Account", "costs": "Costs", "expiration": "Expiration", "trigger": "Trigger",
          "profit_target": "PremiumRule", "stop_loss": "PremiumRule", "positions": "Position", "event": "Reaches", "first": "Reaches", "second": "Reaches",
          "a": "Reaches", "b": "Reaches"}
ALIASES = {  # what a model writes for a type that has another name here
    "average": "statistics", "mean": "statistics", "avg": "statistics", "median": "statistics", "stats": "statistics", "distribution": "statistics", "summary": "statistics",
    "probability": "frequency", "rate": "frequency", "how_often": "frequency", "odds": "frequency", "percent": "frequency", "share": "frequency",
    "list": "rows", "table": "rows", "sessions": "rows", "days": "rows", "histogram": "statistics",
    "sma": "rolling", "ma": "rolling", "moving_average": "rolling", "and": "all", "or": "any", "gap": "change", "return": "change", "pct_change": "change",
    "percent_change": "change", "time": "clock", "crosses": "touches", "cross": "touches", "hits": "touches", "reach": "touches", "day_of_week": "weekday", "dow": "weekday",
    "date": "dates", "range": "between", "vertical": "legs", "spread": "legs",
}
NOT_EXPRESSIBLE = {  # asked for often, and deliberately not in the plan language
    "rsi": "the RSI", "macd": "the MACD", "ema": "an exponential moving average", "adx": "the ADX", "obv": "on-balance volume",
    "implied_volatility": "implied volatility as a series", "iv": "implied volatility as a series", "iv_rank": "IV rank", "iv_percentile": "IV percentile",
    "event": "scheduled events", "earnings": "earnings dates", "news": "news", "fomc": "Fed meeting dates", "cpi": "CPI release dates",
}
WHAT = {"value": "a value", "left": "a value", "right": "a value", "low": "a value", "high": "a value", "level": "a value", "base": "a value", "relative_to": "a value",
        "outcome": "a condition", "condition": "a condition", "where": "a condition", "of": "a value or a condition", "measure": "a measure", "split_by": "a split",
        "strike": "a strike"}


def _fields(cls) -> list[str]:
    return [(f.alias or n) for n, f in cls.model_fields.items()]


def _class_of(obj: Any, key: str | None) -> type | None:
    """The plan class an object was meant to be: by its `kind`, its `type`, or the field it sits in."""
    if isinstance(obj, dict):
        if obj.get("kind") in ("study", "backtest"):
            return S.Study if obj["kind"] == "study" else S.Backtest
        found = BY_TAG.get(obj.get("type"))
        if found:
            if len(found) > 1:
                return S.GroupBy if key == "split_by" else next((c for c in found if c is not S.GroupBy), found[0])
            return found[0]
    return getattr(S, BY_KEY.get(key or "", ""), None)


def _walk(loc: tuple, data: Any) -> tuple[str, Any, str | None, Any]:
    """A pydantic error location, with the union tags and class names it carries removed: the path as the plan's author
    wrote it, the object the error is in, the key under which that object sits, and the value at the path."""
    path, cur, parent, parent_key, key = "", data, None, None, None
    for i, el in enumerate(loc):
        last = i == len(loc) - 1
        if isinstance(el, int) and isinstance(cur, (list, tuple)):
            path += f"[{el}]"
            cur = cur[el] if el < len(cur) else None
        elif isinstance(el, str) and isinstance(cur, dict) and (el in cur or last):
            parent, parent_key = cur, key
            key = el
            path += ("." if path else "") + el
            cur = cur.get(el)
    return path, parent, parent_key, cur


def explain(e: ValidationError, data: Any) -> list[dict]:
    """Each validation error as {"path", "message"}, worded for the author of the plan."""
    out, seen = [], set()
    for err in e.errors():
        path, parent, parent_key, value = _walk(tuple(err.get("loc") or ()), data)
        name = path.rsplit(".", 1)[-1].split("[")[0] if path else ""
        kind, msg, ctx = err.get("type", ""), err.get("msg", ""), err.get("ctx") or {}
        if kind == "extra_forbidden":
            cls = _class_of(parent, parent_key)
            fields = _fields(cls) if cls else []
            near = difflib.get_close_matches(name, fields, n=1, cutoff=0.6)
            msg = f"`{name}` is not a field here" + (f" (a {cls.__name__} has: {', '.join(fields)})" if fields else "") + "."
            msg += f" Did you mean `{near[0]}`?" if near else " If it was meant to say something the request needs, the plan has no place for it: tell the user that part cannot be calculated instead of leaving it out."
        elif kind == "missing":
            cls = _class_of(parent, parent_key)
            f = cls.model_fields.get(name) or next((x for n, x in cls.model_fields.items() if x.alias == name), None) if cls else None
            msg = f"`{name}` is required here" + (f": {f.description}" if f is not None and f.description else ".")
        elif kind == "union_tag_invalid":
            what = WHAT.get(name, "this")
            given = ctx.get("tag")
            tags = [t.strip().strip("'") for t in str(ctx.get("expected_tags", "")).split(",") if t.strip()]
            low = str(given).strip().lower()
            near = [ALIASES[low]] if ALIASES.get(low) in tags else difflib.get_close_matches(str(given), tags, n=1, cutoff=0.6)
            if low in NOT_EXPRESSIBLE:
                msg = (f"{NOT_EXPRESSIBLE[low][:1].upper() + NOT_EXPRESSIBLE[low][1:]} cannot be calculated here: the plan language has no such value "
                       "(a simple moving average is `rolling` with stat \"mean\"). Tell the user this part of the request cannot be calculated; do not replace it with something else.")
            else:
                msg = f"{given!r} is not a type of {what.split(' ', 1)[-1]}. " + (f"Did you mean {near[0]!r}? " if near else "") + f"The types are: {', '.join(tags)}."
        elif kind == "union_tag_not_found":
            tags = [t.strip().strip("'") for t in str(ctx.get("expected_tags", "")).split(",") if t.strip()] if ctx.get("expected_tags") else []
            msg = f"{WHAT.get(name, 'this')} is written as an object with a `{ctx.get('discriminator', 'type').strip(chr(39))}`" + (f": one of {', '.join(tags)}" if tags else "") + "."
        elif kind == "literal_error":
            msg = f"{value!r} is not allowed here; it must be one of: {ctx.get('expected', '')}."
        elif kind in ("value_error", "assertion_error"):
            msg = re.sub(r"^(Value error|Assertion failed),\s*", "", msg)
            msg = msg[:1].upper() + msg[1:] + ("" if msg.endswith(".") else ".")
        elif kind in ("model_type", "model_attributes_type", "dict_type"):
            msg = f"{WHAT.get(name, 'this')} is written as a JSON object, not {json.dumps(value)[:60]}."
        elif kind == "list_type":
            msg = f"`{name}` is a list (write [ ... ] even for one entry), not {json.dumps(value)[:60]}."
        elif kind.startswith(("float", "int", "bool", "string", "date", "greater", "less", "too_", "multiple")):
            msg = f"{json.dumps(value, default=str)[:60]}: {msg[:1].lower() + msg[1:]}."
        key = (path, msg)
        if key not in seen:
            seen.add(key)
            out.append({"path": path or "(the plan)", "message": msg})
    return out[:20]


# ----------------------------------------------------------------------------- results kept between calls
class ResultStore:
    """One JSON file per result under one folder, named by the result's id; a small file beside it for listings. Nothing
    here deletes a result."""

    def __init__(self, root: Path):
        self.root = Path(root)

    def _path(self, rid: str, part: str = "") -> Path:
        if not isinstance(rid, str) or not RESULT_ID.match(rid):
            raise ToolError("not_found", f"{rid!r} is not a result id. A result id is the 12-character `result_id` a run_study, run_backtest "
                                         "or run_backtests call returned.")
        return self.root / f"{rid}{part}.json"

    def save(self, rid: str, record: dict, head: dict) -> None:
        """Write a result and its listing entry, each through a temporary file of this writer's own (two runs of one plan at
        once, in one process or in two, write the same id: each file is replaced whole, and the last complete writer wins).
        The toolkit itself stores through `create`, which never replaces a record."""
        self.root.mkdir(parents=True, exist_ok=True)
        for part, obj in (("", record), (".head", head)):
            self._write(rid, part, obj)

    def _write(self, rid: str, part: str, obj: dict) -> None:
        p = self._path(rid, part)
        fd, name = tempfile.mkstemp(dir=self.root, prefix=f".{rid}{part}.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w") as f:
                f.write(json.dumps(obj, default=str, separators=(",", ":")))
            os.replace(name, p)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(name)
            raise

    def create(self, rid: str, record: dict, head: dict) -> bool:
        """Store a NEW result: False, with nothing written, when a record of this id is already stored. A stored record is never
        replaced (V13, saved-results-1). The record is written whole and then given its name, which fails when the name exists
        (`strata.core.place`, also on a disk without hard links), so two writers of one id (two processes, two threads) cannot both
        succeed and cannot leave a mixed record; the listing entry is written after it, by the writer whose record it is."""
        self.root.mkdir(parents=True, exist_ok=True)
        p = self._path(rid)
        fd, name = tempfile.mkstemp(dir=self.root, prefix=f".{rid}.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w") as f:
                f.write(json.dumps(record, default=str, separators=(",", ":")))
            from strata.core import place
            if not place.once(name, p):
                return False
        finally:
            with contextlib.suppress(OSError):
                os.unlink(name)
        with contextlib.suppress(OSError):  # the result is stored: an entry that cannot be written now is written from it later (`complete`)
            self._write(rid, ".head", head)
        return True

    def complete(self, rid: str | None = None, damaged: bool = False) -> None:
        """Write the listing entry of every stored record that has none (or of this one, also when it has one that is `damaged`), from the record
        itself. A program that ended between the two files, or a disk that was full for the second, left a result that was handed back when
        asked for again and was never listed (V14). A record that cannot be read is left as it is, and so is its entry."""
        try:
            names = {e.name for e in os.scandir(self.root)}
        except OSError:
            return
        for name in sorted(names) if rid is None else [f"{rid}.json"]:
            one = name.removesuffix(".json")
            if name not in names or not RESULT_ID.match(one) or f"{one}.head.json" in names and not damaged:
                continue
            with contextlib.suppress(OSError):  # no room for the entry yet, or a record that cannot be reached now: tried again at the next list
                at = (str(self.root / name), (self.root / name).stat().st_mtime_ns)
                if at in _UNREADABLE:
                    continue
                try:
                    entry = _listing(json.loads((self.root / name).read_text()))
                except (ValueError, AttributeError):
                    _UNREADABLE.add(at)  # a damaged record is looked at once, not at every list
                    continue
                self._write(one, ".head", entry)

    def note_asked_again(self, rid: str, entry: dict) -> None:
        """Record that a stored result was asked for again (a reference beside it, one JSON line per repeat; the record and its
        listing entry are not touched). Lines are short and appended in one write, so two writers do not mix them."""
        p = self.root / f"{self._path(rid).stem}.asked.jsonl"
        line = json.dumps(entry, default=str, separators=(",", ":"))[:4000] + "\n"
        fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
        try:
            os.write(fd, line.encode())
        finally:
            os.close(fd)

    def asked_again(self, rid: str, most: int = 50) -> list[dict]:
        p = self.root / f"{self._path(rid).stem}.asked.jsonl"
        out: list[dict] = []
        try:
            lines = p.read_text().splitlines()
        except OSError:
            return out
        for line in lines[-most:]:
            with contextlib.suppress(ValueError):
                out.append(json.loads(line))
        return out

    def size(self) -> int:
        """Bytes held by the folder's *.json files (results and their listing entries); a missing folder holds nothing."""
        if not self.root.is_dir():
            return 0
        total = 0
        for f in self.root.glob("*.json"):
            try:
                total += f.stat().st_size
            except OSError:  # removed while being counted
                continue
        return total

    def says(self, rid: str) -> str | None:
        """What the record stored under this id says was calculated (`_said_by`); None when it cannot be read."""
        try:
            return _said_by(json.loads(self._path(rid).read_text()))
        except (OSError, ValueError):
            return None

    def load(self, rid: str) -> dict:
        p = self._path(rid)
        if not p.is_file():
            raise ToolError("not_found", f"There is no stored result {rid!r}. `list_research` lists the stored results.")
        try:
            rec = json.loads(p.read_text())
        except (OSError, ValueError):  # half of a file, or a disk that does not give it (V14: said as a failure of Strata to try again)
            raise ToolError("unreadable", f"The stored result {rid} cannot be read: its file is damaged or the disk does not give it. Calling again does not help; "
                                          "its plan can be run again, which is stored as a new result.") from None
        return RS.read_units(rec)  # users r2 A1 (C-1): a scaled percent change is said in its unit when read

    def heads(self, limit: int | None = 50) -> list[dict]:
        """Listing entries, newest first by the time each result was made (`created`; a stored record's file time is not its
        age). limit=None reads every one (list_research searches all of them, V13 saved-results-3); each is parsed once per
        file and kept, keyed by its size and modification time."""
        if not self.root.is_dir():
            return []
        self.complete()
        out = []
        for f in self.root.glob("*.head.json"):
            h = self._head(f)
            if h is None:
                self.complete(f.name.removesuffix(".head.json"), damaged=True)
                h = self._head(f)
            if h is not None:
                out.append(h)
        out.sort(key=lambda h: (str(h.get("created") or ""), str(h.get("result_id") or "")), reverse=True)
        return out if limit is None else out[:limit]

    def _head(self, f: Path) -> dict | None:
        try:
            st = f.stat()
        except OSError:
            return None
        sig = (st.st_size, st.st_mtime_ns)
        hit = _HEADS.get(str(f))
        if hit is not None and hit[0] == sig:
            return hit[1]
        try:
            h = json.loads(f.read_text())
        except (OSError, ValueError):
            return None
        if not isinstance(h, dict):
            return None
        h = RS.head_units(h, f.with_name(f.name.replace(".head.json", ".json")))  # users r2 A1 (C-1): list_research says the unit too
        _HEADS[str(f)] = (sig, h)
        return h


_HEADS: dict = {}  # head file -> ((size, mtime_ns), parsed head): heads are small and never change once written
_UNREADABLE: set = set()  # (record file, mtime_ns) of the records no listing entry could be made from


def _listing(rec: dict) -> dict:
    """The listing entry of a stored record: the few parts of it that a list shows."""
    return {"result_id": rec.get("result_id"), "kind": rec.get("kind"), **{k: rec.get(k) for k in ("created", "question", "symbol", "status", "reading", "headline")},
            **{k: rec[k] for k in ("asset_class", "engine_version", "origin") if rec.get(k) is not None}}  # V13: a futures result is listed as one


NOT_SAVED_WHY = {**dict.fromkeys((errno.ENOSPC, errno.EDQUOT), ("there is no space left on the disk", "Make room on it")),
                 **dict.fromkeys((errno.EACCES, errno.EPERM, errno.EROFS), ("the folder Strata keeps its results in cannot be written", "Make it writable"))}


def _not_saved(code: int | None, done: str = "The calculation finished, but") -> ToolError:
    """A result that cannot be written, said with its cause (V14: the page told its reader to "call it again")."""
    why, then = NOT_SAVED_WHY.get(code, ("the disk Strata keeps its results on reported an error", "Check that it is connected"))
    return ToolError("not_saved", f"{done} its result could not be saved: {why}. {then} and run this again. The results saved before are untouched.",
                     hint="Tell the user this. Calling again gives the same answer until it is put right.")


def instrument_set(store: MarketStore, symbol: str) -> dict:
    """What is set for an instrument, its volatility index and their stored datasets, and is read by a calculation from beside the bars (V14: a
    contract that settles in cash since, or prices declared adjusted, give other figures from the same files). Part of what names a result, and
    kept in its record: plan/affected.py tells by it what is set otherwise now."""
    out = {}
    for sym in dict.fromkeys((symbol, store.symbol_meta(symbol).vol_index or "VIX")):
        meta = store.symbol_meta(sym)
        out[sym] = {**{k: getattr(meta, k) for k in ("kind", "exercise", "settlement", "settlement_time", "multiplier", "synthetic")}, "vol_index": meta.vol_index or "VIX",
                    "datasets": {k.id: {x: d.get(x) for x in ("adjustment", "complete_chain", "format", "synthetic")} for k in store.datasets(sym) for d in [store.descriptor(k)]}}
    return out


CALCULATED = ("status", "headline", "figures", "unconfirmed", "intervals", "period", "entries", "sessions", "selected", "not_evaluable", "conditions", "measure", "more", "groups",
              "trade_dates", "left_out", "difference", "baseline", "bounds", "ambiguous", "sizing", "equity", "_rows", "_trades", "_trades_optimistic", "_optimistic_ids", "_unresolved")


def _said_by(rec: dict) -> str:
    """Everything a result says was calculated, in one text to compare: not when it was made, in how many seconds, or what is noted beside it. A stored
    result is handed back in place of a calculation just made only when both say the same (V14), so that nothing a result depends on can be
    forgotten in its id and an old answer be given for a new one."""
    as_stored = json.loads(json.dumps({k: rec.get(k) for k in CALCULATED}, default=str))
    return json.dumps(as_stored, sort_keys=True)


# ----------------------------------------------------------------------------- what a calculation is (V13, saved-results-1)
NO_REUSE_ENV = "STRATA_NO_RESULT_CACHE"  # "1": every run calculates again (and is stored under a new id beside the old one)
REUSED_NOTE = ("The same plan was calculated before on the same stored data by the same code; this is that stored result (made {created}), "
               "returned without calculating it again.")
DATA_CHANGE_TRIES = 3  # R2-1: a run whose data changed while it ran is calculated again, at most this many runs in all
DATA_CHANGED_NOTE = ("The stored data of {symbol} changed while this was being calculated, each of the times it was calculated, so these figures may "
                     "mix the data as it was before and after a write. This result is kept under an id of its own and is never returned for a later "
                     "identical request: run it again once nothing is being stored.")


NOT_BEGUN = "Not begun: the batch was stopped before this one's turn. Nothing of it was calculated or saved."
# V14 (A16): what an assistant is to do about a stop. Beside the sentence a person reads, never in it. Without it a model takes a
# stop for a failure and asks for the same calculation again
STOPPED_NEXT = ("Somebody stopped this on purpose, or Strata was closed: it is not a failure to work around. Do not run it again, nor what was "
                "still to come, unless the user asks for it. Say what was stopped, and which results are already stored.")
HINTS = {"invalid_plan": NOTHING_RAN, "stopped": STOPPED_NEXT}  # by the kind of the error


def code_fingerprint() -> str:
    """In a development tree (the package runs from a git checkout, as the installed application does) a hash of the calculation
    sources; "" outside a checkout (ENGINE_VERSION alone). ENGINE_VERSION is not moved for every change to them, and a stored
    result is reused only when the code that would calculate it again is the code that did.

    V13 fix7 (R2-2): worked out ONCE, when this module is imported, never later from the files on disk: a process that imported
    code A and first asked after the files had become B labelled its results "code B". A pool worker, which imports the files
    as they are when its job starts, refuses the job unless they still give this value (strata.plan.worker.code_refusal)."""
    return _CODE_AT_IMPORT


_CODE_AT_IMPORT = CODE_AT_IMPORT
_work_out_code_fingerprint = calculation_code  # the files as they are now (the name the tests and scripts of V13 used)


def _reuse_off() -> bool:
    return os.environ.get(NO_REUSE_ENV) == "1"


def _nth_id(node, key: str, n: int) -> str:
    """The id of a calculation: the plan's id with its identity; when that is taken by a record that is not reused (withheld, or
    stored with reuse off), the n-th one given after it. A stored record is never replaced, so a new one needs a new id."""
    return RS.plan_id(node, key if n == 1 else f"{key}|stored again {n}")


# ----------------------------------------------------------------------------- small helpers
def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


VIA = ("mcp", "website", "command_line")
CONSULTING = ("get_result", "get_rows", "get_trades", "get_trade", "chart_data", "compare_results", "get_research", "account_simulate", "account_pass_rate",
              "account_monte_carlo")  # they read a stored result
FUTURES_KINDS = ("futures_study", "futures_backtest")  # V13: futures plans go through the same tools (strata.futures)


def _ft():
    """strata.futures.tools, imported only when a futures plan or record is handled: a defect there cannot stop the option tools."""
    from strata.futures import tools as FT
    return FT


def _is_future(rec: Any) -> bool:
    return isinstance(rec, dict) and rec.get("asset_class") == "future"


def _futures_node(node: Any) -> bool:
    return getattr(node, "kind", None) in FUTURES_KINDS
CONVERSATION_ID = re.compile(r"^[0-9a-f]{12}$")


def _origin_of(origin: Any) -> dict | None:
    """The caller's part of a result's origin (CONTRACT B): how this toolkit is reached, and the website conversation it
    serves. None when not given; a value it does not know is refused rather than stored."""
    if origin is None:
        return None
    if not isinstance(origin, dict) or origin.get("via") not in VIA:
        raise ValueError(f"origin must be {{'via': one of {', '.join(VIA)}, 'conversation': a 12-character id or None}}, not {origin!r}")
    conv = origin.get("conversation")
    if conv is not None and not (isinstance(conv, str) and CONVERSATION_ID.match(conv)):
        raise ValueError(f"origin conversation must be 12 lowercase hexadecimal characters, not {conv!r}")
    return {"via": origin["via"], "conversation": conv}


def _uses_of(plan: Any) -> list[str]:
    """The result ids a plan's days come from, each once: those it names in `dates.from_result`, in order (read from the plan as
    sent, before the dates are filled in), then, in a stored plan sent again with the days in it, those its days are labelled with."""
    from strata.plan import affected as AF
    if isinstance(plan, str):
        try:
            plan = json.loads(plan)
        except ValueError:
            return []
    found: list[str] = []

    def walk(node: Any) -> None:
        if isinstance(node, list):
            for v in node:
                walk(v)
        elif isinstance(node, dict):
            rid = node.get("from_result")
            if node.get("type") == "dates" and isinstance(rid, str) and RESULT_ID.match(rid) and rid not in found:
                found.append(rid)
            for v in node.values():
                walk(v)
    walk(plan)
    return AF.days_from(plan, found)


def _text(v: Any, limit: int) -> str:
    return (v if isinstance(v, str) else "" if v is None else str(v))[:limit]


MAX_CHANGES, CHANGE_CHARS = 12, 160


def _changes(v: Any) -> list[str]:
    """What a page says it changed in a plan before running it again ("commission per contract ($): 0.65 to 1"): a few short texts."""
    said = [" ".join(x.split())[:CHANGE_CHARS].strip() for x in v if isinstance(x, str)] if isinstance(v, (list, tuple)) else []
    return [x for x in said if x][:MAX_CHANGES]


_titles: dict[str, tuple[tuple[int, int], str]] = {}  # a stored record's file -> (its size and time, the name of the result)


def _title_at(path: Path) -> str:
    """What a stored result is called: its plan in words (plan/words.py), worked out once for each state of its file."""
    st = path.stat()
    sig, hit = (st.st_size, st.st_mtime_ns), _titles.get(str(path))
    if hit is None or hit[0] != sig:
        hit = _titles[str(path)] = (sig, words.title(json.loads(path.read_text()).get("plan")))
    return hit[1]


def _int(v: Any, name: str, lo: int, hi: int, default: int) -> int:
    if v is None or v == "":
        return default
    try:
        n = int(v)
    except (TypeError, ValueError):
        raise ToolError("invalid_arguments", f"`{name}` is a whole number, not {v!r}.") from None
    if not lo <= n <= hi:
        raise ToolError("invalid_arguments", f"`{name}` must be between {lo} and {hi}; {n} was given.")
    return n


def _choice(v: Any, name: str, allowed: tuple, default: str) -> str:
    if v is None or v == "":
        return default
    s = str(v).strip().lower()
    if s not in allowed:
        raise ToolError("invalid_arguments", f"`{name}` must be one of: {', '.join(allowed)}; {v!r} was given.")
    return s


UNIT = {V.PRICE: "$", V.PERCENT: "%", V.POINTS: "$ (points)", V.TIME: "time of day (New York)", V.COUNT: "count", V.VOLUME: "shares", V.VIX: "VIX points", V.NUMBER: ""}


def _cell(x: Any, kind: str) -> Any:
    if x is None:
        return None
    if kind == V.TIME:
        return V.hhmm(int(round(x)))
    if kind in (V.COUNT, V.VOLUME) or kind.startswith("calendar"):
        return int(round(x))
    return round(float(x), 2 if kind in (V.PRICE, V.POINTS, V.VIX) else 3 if kind == V.PERCENT else 4)


def _round(x: Any) -> Any:
    """A figure as a model reads it: money to the cent, a small number (a p-value) to four places."""
    if isinstance(x, list):
        return [_round(v) for v in x]
    if isinstance(x, float):
        if x != 0 and abs(x) < 0.0001 and math.isfinite(x):
            # two significant figures, never 0.0: a sign test's p of 3e-07 came out "p 0.0", which the assistant read as "rules out
            # chance" with a p of zero (users_r1 impatient); and never -0.0 (shown as "-0.00%")
            return float(f"{x:.2g}")
        r = round(x, 2) if abs(x) >= 1 else round(x, 4)
        return r + 0.0 if r == 0 else r
    return x


BATCH_WITHHELD = "Withheld as unconfirmed: a check of this result failed, so it has no figure. get_result says why."
# V12: the one cause that is no fault of the plan and has a way out, said at once (still without a digit)
BATCH_WITHHELD_MISSING = ("Withheld: recorded prices its trades were held through were never downloaded, so it has no figure. get_result "
                          "says how many are missing and how the user can have them fetched.")
BATCH_FIGURES = ("trades", "net_pnl", "win_rate_percent", "total_costs", "max_drawdown_dollars")


def _missing_only(rec: dict) -> bool:
    """Whether a withheld backtest is withheld for missing recorded prices and nothing else: every failed check is the coverage
    check, and the record's own coverage block counts at least one contract-day that was never downloaded (so `get_result`
    has a `missing_prices` block to show, and fetching them is the whole way out)."""
    cov = rec.get("coverage") if isinstance(rec.get("coverage"), dict) else {}
    return (rec.get("kind") != "study" and isinstance(cov.get("pairs_missing"), int) and cov["pairs_missing"] > 0
            and {c.get("name") for c in RS.failed_checks(rec)} == {"coverage"})


def _batch_item(rec: dict) -> dict:
    """What run_backtests says of one stored result: a withheld one has its digit-free headline and no figure."""
    if rec.get("status") == "withheld":
        # no digit at all, as in list_research: the count of failed checks in the stored headline is said by get_result
        return {"result_id": rec.get("result_id"), "status": "withheld", "headline": BATCH_WITHHELD_MISSING if _missing_only(rec) else BATCH_WITHHELD, "figures": None}
    fig = rec.get("figures") or {}
    return {"result_id": rec.get("result_id"), "status": rec.get("status"), "headline": rec.get("headline"),
            "figures": {k: _round(fig.get(k)) for k in BATCH_FIGURES} if rec.get("status") == "confirmed" else None}


def _analysis(rec: dict) -> list[dict]:
    """The findings of plan/insight.py for a confirmed result, as words only: [{"id", "title", "text"}] (no lists of figures).
    Empty when they cannot be worked out: the result itself stands without them."""
    try:
        from strata.plan import insight as IN
        got = IN.backtest(rec) if rec.get("kind") == "backtest" else IN.study(rec)
    except Exception:  # noqa: BLE001  (a record this code cannot read further is still a result)
        return []
    return [{"id": f.get("id"), "title": f.get("title"), "text": f.get("text")} for f in got.get("findings") or [] if isinstance(f, dict)]


# ----------------------------------------------------------------------------- the toolkit
MAX_BATCH = 24     # plans in one run_backtests call
MAX_COMPARED = 12  # results in one compare_results call
EVIDENCE_KEPT = 6            # lists of observations kept between the pages of get_rows
EVIDENCE_KEPT_SECONDS = 300
MB = 1024 * 1024  # here 1 MB is 1,048,576 bytes (a MiB)


def mb_text(mb: float) -> str:
    """A size in MB as a person reads it, to ten significant digits, with thousands separated: 2,048 or 0.001 or 1,500,000.
    A size below 0.0001 or of 10,000,000,000 and more is written with an exponent (1e-05, 1e+11)."""
    return f"{mb:,.10g}"


def _limit_bytes(mb: float) -> int | None:
    """The size limit as a whole number of bytes: a folder holding this many bytes or more is at its limit. None for a limit
    that is not a finite number (no folder reaches it)."""
    import math
    x = mb * MB
    return math.ceil(x) if math.isfinite(x) else None


class Toolkit:
    """The tools, bound to one market store and one folder of results. `runner` does the heavy work: `worker.Pool` in the
    application and the MCP server (limits enforced), `worker.Inline` in tests."""

    def __init__(self, store=None, results: Path | None = None, runner=None, limits: Limits | None = None, db_path: Path | None = None,
                 runs_dir: Path | None = None, origin: dict | None = None, listed: bool = True):
        from strata.config import get_settings
        from strata.data.store import MarketStore
        settings = get_settings()
        self.store = store or MarketStore()
        self.results = ResultStore(results or settings.data_dir / "plan_results")
        self.runner = runner or Inline(self.store.root)
        self.limits = limits or Limits()
        self.db_path = db_path if db_path is not None else settings.db_path
        self.runs_dir = runs_dir if runs_dir is not None else settings.results_dir
        self._lock = threading.Lock()
        self._described: tuple | None = None
        self._evidence_kept: dict[str, tuple[float, dict]] = {}
        # V12: where the results of this toolkit come from (CONTRACT B). Written with every result only when the caller said
        # how it is reached (`origin={"via": ...}`); a toolkit built without one records nothing it would have to guess.
        self.origin = _origin_of(origin)
        self.session = secrets.token_hex(6)
        self._seq = 0
        self._consulted: list[str] = []
        self._by = threading.local()  # who asked, when it is not the assistant this toolkit serves: see `made_by`
        self.listed = listed  # whether its runs appear in the list of what Strata is doing: no for a folder that is a record of its own (the lab)

    @contextlib.contextmanager
    def made_by(self, who: str):
        """Results stored inside this block record `origin.by` = `who` ("page": a person's button on a page of the website). The
        website's assistant and its pages share one toolkit, so without it a re-run made with a button was said to be made by
        the assistant (users r2 A9). Per thread: the two are served at once."""
        before = getattr(self._by, "who", None)
        self._by.who = who
        try:
            yield self
        finally:
            self._by.who = before

    @contextlib.contextmanager
    def working(self, kind: str, title: str, total: int = 1, can_stop: bool = True):
        """One line in the list of what Strata is doing (strata.plan.work), from the start of the block to its end; stopping that
        line stops the calculations of the block. Inside other work (a batch, a job of the application) it is that work's."""
        held = work.current()
        if held is not None:
            yield held
            return
        o = self.origin or {}
        by = getattr(self._by, "who", None) or ("claude" if o.get("via") == "mcp" else o.get("via") or "")
        w = work.begin(kind, title, by=by, total=total, root=self.results.root.parent, listed=self.listed, can_stop=can_stop,
                       href=f"/c/{o['conversation']}" if o.get("conversation") else None)
        try:
            with work.doing(w):
                yield w
        except (JobError, ToolError) as e:
            w.end("stopped" if e.kind == "stopped" else "failed", e.message)
            raise
        except BaseException as e:
            w.end("failed", type(e).__name__)
            raise
        else:
            w.end("stopped" if w.stopping() else "finished")

    def _turn(self, name: str | None, seconds: float):
        """Its turn to calculate what `name` stands for: while another request, here or in another process, calculates the same thing, this
        one waits for it (strata.plan.worker.turn), at most as long as a run can take. No lock for a run that is never shared (None), nor
        in a folder that is a record of its own (the lab)."""
        shared = name is not None and self.listed and not _reuse_off()
        return turn(work.folder(self.results.root.parent) / f"run-{name}.lock" if shared else None, seconds * DATA_CHANGE_TRIES + 60)

    # ------------------------------------------------------------------ dispatch
    def call(self, name: str, args: dict | None = None) -> dict:
        """Run one tool. Never raises for anything a caller can cause: the failure is the returned value."""
        fn = getattr(self, f"tool_{name}", None) if isinstance(name, str) and re.fullmatch(r"[a-z_]+", name or "") else None
        if fn is None:
            return ToolError("unknown_tool", f"There is no tool called {name!r}. The tools are: {', '.join(t['name'] for t in TOOLS)}.").body()
        args = args or {}
        if not isinstance(args, dict):
            return ToolError("invalid_arguments", "The arguments of a tool are one JSON object.").body()
        spec = next(t for t in TOOLS if t["name"] == name)
        known = spec["parameters"].get("properties", {})
        extra = [k for k in args if k not in known]
        if extra:
            return ToolError("invalid_arguments", f"`{name}` has no argument called {', '.join(repr(k) for k in extra)}. Its arguments are: {', '.join(known) or 'none'}.").body()
        missing = [k for k in spec["parameters"].get("required", []) if args.get(k) in (None, "")]
        if missing:
            return ToolError("invalid_arguments", f"`{name}` needs {', '.join('`' + k + '`' for k in missing)}.").body()
        try:
            out = fn(**args)
            if name in CONSULTING and isinstance(out, dict) and "error" not in out:
                self._note_read(name, args)
            from strata.core import madeup
            return {**out, "made_up_market": madeup.SENTENCE} if isinstance(out, dict) and madeup.made_up() else out
        except ToolError as e:
            return e.body()
        except JobError as e:
            return ToolError(e.kind, e.message, e.problems, HINTS.get(e.kind, "")).body()
        except V.PlanError as e:
            return ToolError("invalid_plan", "The plan cannot be calculated as written.", [{"path": p.path, "message": p.message} for p in e.problems], NOTHING_RAN).body()
        except Exception as e:  # noqa: BLE001  (a tool call is answered in words, never as a protocol error carrying a path)
            logging.getLogger("strata.plan").exception("tool %s failed", name)
            from strata.core import disk
            if words := disk.said(e):  # a disk that is full or can only be read is said to be one
                return ToolError("disk", words).body()
            return ToolError("internal", f"`{name}` failed inside Strata ({type(e).__name__}); nothing was changed by this call. "
                                         "Call it again; if it fails again, say so rather than answering without it.").body()

    # ------------------------------------------------------------------ provenance (V12, CONTRACT B)
    def _note_read(self, name: str, args: dict) -> None:
        """Remember the stored results this session has read: they are the `consulted` of every later result."""
        if name == "compare_results":
            ids = [str(r) for r in args.get("result_ids") or []]
        elif name == "get_research":
            kind, _, rid = str(args.get("ref") or "").strip().partition(":")
            ids = [rid] if kind == "result" else [kind] if not rid else []
        else:
            ids = [str(args.get("result_id") or "")]
        with self._lock:
            for rid in ids:
                if RESULT_ID.match(rid) and rid not in self._consulted:
                    self._consulted.append(rid)

    def _origin(self, uses: list[str], batch: dict | None = None, again: str | None = None, changes: list[str] | None = None) -> dict | None:
        """The origin of a result about to be stored (None when this toolkit was given none): counts `seq` up. `again` is the
        result this one was run again from (`run_again`) and `changes` what was changed in its plan; the keys `run_again_from` and
        `changes` are there only then. The question stays as it was typed (V14: a page used to write the changes behind it)."""
        if self.origin is None:
            return None
        with self._lock:
            self._seq += 1
            origin = {**self.origin, "session": self.session, "seq": self._seq, "consulted": list(self._consulted), "uses": list(uses), "batch": batch}
        if again:
            origin["run_again_from"] = again
            if changes:
                origin["changes"] = list(changes)
        if getattr(self._by, "who", None):
            origin["by"] = self._by.who
        return origin

    def _store(self, rec: dict, uses: list[str], batch: dict | None = None, again: str | None = None, node=None, key: str = "",
               question: Any = None, reuse: bool | None = None, changes: list[str] | None = None) -> dict:
        """Store one NEW result and its listing entry, with its provenance, and return the record as stored (V13).

        A stored record is never replaced. When its id is taken (the same plan, data and code were stored by another writer
        meanwhile), the stored one is returned if it may be reused and says what this one says; otherwise (it is withheld, its figures are
        others, reuse is switched off, or this is a run_again that always calculates) this result is stored under a new id, the plan's id
        with the identity and a count, beside the old one. `reuse` as in `_run` (None: reuse only when this is not a run again)."""
        from strata.config import ENGINE_VERSION
        origin = self._origin(uses, batch, again, changes)
        rec["engine_version"] = ENGINE_VERSION
        rid, n = rec["result_id"], 1
        while True:
            if origin is not None:
                if again and again != rid:  # a result never names itself as the one it was run again from
                    origin["run_again_from"] = again
                else:
                    origin.pop("run_again_from", None)
                    origin.pop("changes", None)
                rec["origin"] = origin
            rec["result_id"] = rid
            try:
                made = self.results.create(rid, rec, _listing(rec))
            except OSError as e:
                raise _not_saved(e.errno) from e
            if made:
                return rec
            if (again is None if reuse is None else reuse) and not _reuse_off():
                old = self._reusable(rid)
                if old is not None and self.results.says(rid) == _said_by(rec):
                    return self._reused(old, question, uses, batch, again, changes)
            n += 1
            if node is None or n > 1000:
                raise ToolError("internal", "A result of this id is already stored and no other id could be given to this one; nothing was replaced.")
            rid = _nth_id(node, key, n)

    def _stored_identical(self, node, key: str) -> dict | None:
        """A stored record of this very calculation that may be reused: under the plan's id, or under the ids given when that one
        was taken (a withheld record, a run with reuse off), in the order they were given; None at the first id not stored."""
        if _reuse_off():
            return None
        for n in range(1, 51):
            rid = _nth_id(node, key, n)
            try:
                if not self.results._path(rid).is_file():
                    return None
            except ToolError:
                return None
            old = self._reusable(rid)
            if old is not None:
                return old
        return None

    def _identity(self, node) -> str:
        """What a result is a calculation of, besides its plan: the data it reads (uncommitted writes included: dataset_version
        commits them first), the engine version, in a development tree the calculation sources (`code_fingerprint`), and what is set for the instrument
        and its datasets."""
        from strata.config import ENGINE_VERSION
        code = code_fingerprint()
        return self._mark(node.symbol) + "|engine " + ENGINE_VERSION + (f"|code {code}" if code else "") + f"|set {self._facts_set(node.symbol)}"

    def _facts_set(self, symbol: str) -> str:
        return hashlib.sha256(json.dumps(instrument_set(self.store, symbol), sort_keys=True, default=str).encode()).hexdigest()[:16]

    def _reusable(self, rid: str) -> dict | None:
        """The stored record of this id when it may be returned instead of calculating again: confirmed (or a backtest that made
        no trade), by this engine and this code. A withheld record is never reused (it is calculated again)."""
        from strata.config import ENGINE_VERSION
        if _reuse_off():
            return None
        try:
            rec = self.results.load(rid)
        except (ToolError, OSError, ValueError):
            return None
        if not isinstance(rec, dict) or rec.get("status") not in ("confirmed", "empty") or rec.get("engine_version") != ENGINE_VERSION:
            return None
        if rec.get("code_fingerprint", "") != code_fingerprint():
            return None
        if rec.get("data_changed_during_run"):  # R2-1: calculated on data that changed under it: it names no one state of the data
            return None
        return rec

    def _reused(self, rec: dict, question: Any, uses: list[str], batch: dict | None, again: str | None = None, changes: list[str] | None = None) -> dict:
        """Hand back a stored record for an identical request. Nothing of it is changed: the repeat is noted beside it (with the
        result it was asked again from and what was changed, when a page's "run again" asked it: the stored record's own link is
        never rewritten)."""
        entry = {"created": _now(), "question": _text(question, self.limits.text_chars)}
        if self.origin is not None:
            with self._lock:
                self._seq += 1
                entry["origin"] = {**self.origin, "session": self.session, "seq": self._seq, "consulted": list(self._consulted), "uses": list(uses), "batch": batch}
                if again:
                    entry["origin"]["run_again_from"] = again
                    if changes:
                        entry["origin"]["changes"] = list(changes)
            if getattr(self._by, "who", None):
                entry["origin"]["by"] = self._by.who  # asked again by a person's button on a page, as `_origin` says of a stored one
        with contextlib.suppress(OSError):
            self.results.note_asked_again(rec["result_id"], entry)
        self.results.complete(rec["result_id"])
        return {**rec, "_reused": True}

    # ------------------------------------------------------------------ what is stored
    def _fingerprint(self, *symbols: str) -> str:
        # the content version of what is stored (it commits a dataset written since its last manifest), never the HEAD file's
        # times: between a write and its commit the same plan on different data must not get the same result id
        h = hashlib.sha256()
        for sym in symbols:
            h.update(f"{sym}:{self.store.dataset_version(sym)};".encode())
        return h.hexdigest()[:16]

    def _mark(self, symbol: str) -> str:
        """What the stored data a plan on this instrument can read looked like: part of a result's identity."""
        vol = None
        try:
            vol = self.store.symbol_meta(symbol).vol_index
        except Exception:  # an instrument that is not stored: the plan is refused elsewhere
            pass
        return self._fingerprint(symbol, vol or "VIX")

    def instruments(self) -> dict:
        """Every instrument a plan may name, with what is stored for it."""
        return {i["symbol"]: i for i in self.tool_describe_data()["instruments"]}

    def tool_describe_data(self) -> dict:
        import polars as pl
        st = self.store
        symbols = sorted(st.stored_symbols())
        mark = self._fingerprint(*symbols) + self._futures_mark()
        with self._lock:
            if self._described and self._described[0] == mark:
                return self._described[1]
        instruments, vol = [], {}
        for sym in symbols:
            meta = st.symbol_meta(sym)
            daily = st.read_daily(sym) if st.has_daily(sym) else None
            if daily is None or daily.is_empty():
                continue
            d = {"first": str(daily["date"][0]), "last": str(daily["date"][-1]), "sessions": daily.height}
            if meta.kind in ("index", "volatility_index"):
                vol[sym] = {"symbol": sym, "name": meta.name, "daily_values": d, "intraday": "not stored: only one value a day (open, high, low, close)"}
                continue
            item: dict = {"symbol": sym, "name": meta.name, "daily_bars": d}
            if meta.synthetic:
                item["synthetic"] = "generated demonstration data, NOT market history"
            mins = st.read_minutes(sym)
            if not mins.is_empty():
                days = mins.select(pl.col("ts").dt.convert_time_zone(S.NY).dt.date().alias("d")).unique().sort("d")["d"]
                item["one_minute_bars"] = {"first": str(days[0]), "last": str(days[-1]), "sessions": len(days), "hours": "regular session only, 09:30 to 16:00 New York time"}
            else:
                item["one_minute_bars"] = None
            opts: dict = {}
            from strata.plan import backtest as _bt  # the datasets a backtest reads, and no other: see option_sessions
            from strata.plan import prices as _pr    # which expirations the stored trades hold, from the store's index
            for mode, label in (("intraday", "intraday_trades"), ("end_of_day", "end_of_day_quotes")):
                key, days = _bt.option_sessions(st, sym, mode)
                if not days:
                    continue
                o = {"first": str(days[0]), "last": str(days[-1]), "sessions": len(days)}
                if mode == "intraday":
                    partial = sorted(k for k, v in st.session_states(key).items() if (v or {}).get("status") == "partial")
                    o["what"] = "one-minute bars of option trades (prices actually traded; no bid/ask, no open interest)"
                    # what the index holds, and nothing it does not say: the band of strikes a store was collected with is not recorded
                    o["contracts"] = _pr.reach_brief(_pr.stored(st, sym, key))
                    if partial:
                        o["incomplete_sessions"] = partial
                else:
                    o["what"] = "bid and ask of the whole option chain once a day, at the 16:00 close"
                opts[label] = o
            item["options"] = opts or None
            item["volatility_index"] = meta.vol_index or "VIX"  # checked against what is stored once every symbol has been seen
            instruments.append(item)
        for item in instruments:
            if item["volatility_index"] not in vol:
                del item["volatility_index"]
        instruments.sort(key=lambda i: (bool(i.get("synthetic")), i["symbol"]))
        futures = self._futures_described()
        out = {
            "instruments": instruments,
            "volatility_indexes": list(vol.values()),
            "not_stored": [
                "any other ticker, index, currency or crypto" if futures else "any other ticker, index, future, currency or crypto",
                "prices before 09:30 or after 16:00 New York time (no premarket, no after-hours)",
                "one-minute bars before the first date shown above (only daily bars exist before it)",
                "the VIX during the day (one value a day)",
                "scheduled events and news: Fed meetings, CPI, payrolls, earnings, option-expiration calendars",
                "indicators that need them, and fundamentals; implied volatility of an underlying as a series",
                "option bid/ask during the day; option trades during the day for expirations other than those each instrument's `contracts` line gives; options on anything but the instruments above",
                "live or delayed current prices: the history ends on the last date shown above",
            ],
            "what_can_be_asked": [
                "a study: on which sessions something was true and what the price did then (frequencies, averages, distributions, typical paths, times of day, which of two levels was reached first, lists of days, comparisons between groups of days)",
                "a backtest: an options position (any legs) opened by fixed rules and closed by fixed rules, tested on the recorded option prices",
            ],
            "how": "Call `plan_guide` before writing a plan. A plan is checked, calculated and returned with the sentence that says what was calculated.",
            "limits": {"rows_per_call": self.limits.rows_per_call, "seconds_per_study": self.limits.study_seconds, "seconds_per_backtest": self.limits.backtest_seconds,
                       "plan_size": f"at most {V.MAX_NODES} parts",
                       "stored_results": f"at most {mb_text(self.limits.results_mb)} MB in all; at that size run_study, run_backtest and "
                                         "run_backtests are refused until results are deleted or the limit is raised "
                                         "(1 MB is 1,048,576 bytes; the size is checked when a run starts, so runs already in progress still store their results)"},
        }
        if futures:
            out["futures"] = futures
            out["what_can_be_asked"].append("futures (the `futures` block): studies and backtests of index futures on the stored bars; plan_guide topic \"futures\"")
        with self._lock:
            self._described = (mark, out)
        return out

    def _futures_symbol(self, sym: str) -> bool:
        try:
            from strata.futures import specs as _fsp
            return _fsp.asset_class(sym, self.store) in ("future", "crypto")
        except Exception:  # noqa: BLE001  (not a futures symbol)
            return False

    def _futures_mark(self) -> str:
        """The futures and spot datasets' versions (hook P8): stored_symbols no longer sees them, and describe_data's cache must."""
        try:
            return _ft().mark(self.store)
        except Exception:  # noqa: BLE001  (no futures package data, or a store without futures: the option tools go on)
            return ""

    def _futures_described(self) -> dict | None:
        try:
            got = _ft().describe(self.store)
        except Exception:  # noqa: BLE001
            logging.getLogger("strata.plan").exception("describing the stored futures failed")
            return None
        if not got.get("instruments"):
            return None
        for inst in got["instruments"]:  # one short line per series: describe_data is read before most questions, so it is kept small
            inst["series"] = _ft().series_lines(inst.get("series") or [])
        return got

    def stored_options(self) -> str:
        """Which option prices are stored, for which instrument, in one sentence for the guide: from the store, never from
        fixed words."""
        inst = [i for i in self.tool_describe_data()["instruments"] if i.get("options")]
        real = [i for i in inst if not i.get("synthetic")] or inst
        each = []
        for i in real:
            o = i["options"]
            kinds = [f"{word} {o[k]['first']} to {o[k]['last']}" for k, word in (("intraday_trades", "intraday trades"), ("end_of_day_quotes", "end-of-day quotes")) if o.get(k)]
            each.append(f"{i['symbol']}{' (synthetic demonstration data)' if i.get('synthetic') else ''}: {' and '.join(kinds)}")
        if not each:
            return "no option prices are stored for any instrument, so no backtest can be run."
        return "; ".join(each) + ". Nothing else."

    def tool_plan_guide(self, topic: str | None = None) -> dict:
        topic = _choice(topic, "topic", ("study", "backtest", "all", "futures", "account"), "all")
        return {"topic": topic, "guide": G.guide(topic, self.stored_options() if topic in ("backtest", "all") else None)}

    # ------------------------------------------------------------------ a plan, checked
    def _scope(self, plan) -> list[dict]:
        """What only the store can say about a plan: the instrument is stored, and the period overlaps what is stored."""
        inst = self.instruments()
        if plan.symbol not in inst:
            return [{"path": "symbol", "message": f"{plan.symbol} is not stored. The stored instruments are {', '.join(inst)}. A question about another instrument cannot be answered here: tell the user."}]
        me, out = inst[plan.symbol], []
        first, last = date.fromisoformat(me["daily_bars"]["first"]), date.fromisoformat(me["daily_bars"]["last"])
        periods = [("period", plan.period)] + [(f"groups[{i}].period", g.period) for i, g in enumerate(getattr(plan, "groups", []) or []) if g.period is not None]
        for path, p in periods:
            if p.start and p.start > last:
                out.append({"path": path + ".start", "message": f"The stored {plan.symbol} history ends on {last}; this period starts after it."})
            if p.end and p.end < first:
                out.append({"path": path + ".end", "message": f"The stored {plan.symbol} history begins on {first}; this period ends before it."})
            if isinstance(plan, S.Study) and V.uses_minutes(plan):
                m = me.get("one_minute_bars")
                if not m:
                    out.append({"path": path, "message": f"This plan looks inside the trading day, and no one-minute bars are stored for {plan.symbol}."})
                elif p.end and p.end < date.fromisoformat(m["first"]):
                    out.append({"path": path + ".end", "message": f"This plan looks inside the trading day, and one-minute bars are stored from {m['first']}; the period ends before that. Only whole-session figures (open, high, low, close, volume) exist earlier."})
        if V.uses_vix(plan) and not me.get("volatility_index"):
            out.append({"path": "(the plan)", "message": f"No volatility index is stored for {plan.symbol}."})
        if isinstance(plan, S.Study) and not out:   # a backtest is asked the same where its option prices are looked up (backtest.coverage)
            from strata.plan.affected import _reach
            from strata.plan.backtest import raw_across_a_split
            reach = _reach(plan.model_dump(mode="json", by_alias=True, exclude_none=True))
            for path, p in periods if any(reach) else []:   # what is read inside one day only is the same whether its prices were adjusted or not
                if raw := raw_across_a_split(plan, self.store, max(p.start or first, first), min(p.end or last, last), reach):
                    out.append({"path": path, "message": f"The stored prices of {plan.symbol} were not adjusted for {raw[0]}, so that day would look like {raw[1]}. Import them again, adjusted for "
                                                         "splits, or ask about a period that does not reach across that day."})
                    break
        if isinstance(plan, S.Backtest) and not out:
            out += [{"path": p.get("path") or "(the plan)", "message": p.get("message", "")} for p in _backtest().scope(plan, self.store)]
        return out

    # ------------------------------------------------------------------ what a plan may leave to the tools
    def _prepare(self, plan: dict) -> dict:
        """Two things a plan may say that only the stored data can turn into dates: a period given as "the last N years",
        and "the sessions of an earlier result". Both are replaced by the dates themselves before anything checks the plan,
        so that the reading shows exactly which dates were used."""
        plan = copy.deepcopy(plan)
        sym = plan.get("symbol") if isinstance(plan.get("symbol"), str) else None
        holders = [("period", plan)] + [(f"groups[{i}].period", g) for i, g in enumerate(plan.get("groups") or []) if isinstance(g, dict)]
        for path, holder in holders:
            per = holder.get("period")
            if isinstance(per, dict) and "last" in per:
                holder["period"] = self._last(sym, per, path)
        return self._fill_dates(plan, "")

    def _last(self, symbol: str | None, per: dict, path: str) -> dict:
        last = per["last"]
        how = '`last` is written {"years": N}, {"months": N} or {"sessions": N}: the most recent stretch of the stored history.'
        if set(per) != {"last"}:
            raise ToolError("invalid_plan", "The plan is not written correctly.", [{"path": path, "message": "A period is either `start` / `end` dates or `last`, not both."}], NOTHING_RAN)
        if not isinstance(last, dict) or len(last) != 1 or next(iter(last)) not in ("years", "months", "sessions"):
            raise ToolError("invalid_plan", "The plan is not written correctly.", [{"path": path + ".last", "message": how}], NOTHING_RAN)
        unit, n = next(iter(last.items()))
        if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= {"years": 100, "months": 1200, "sessions": 20000}[unit]:
            raise ToolError("invalid_plan", "The plan is not written correctly.", [{"path": f"{path}.last.{unit}", "message": f"{n!r} is not a whole number of {unit} (1 or more). " + how}], NOTHING_RAN)
        inst = self.instruments().get((symbol or "").strip().upper())
        if inst is None:
            return {}  # the instrument is not stored: `_scope` says so
        end = date.fromisoformat(inst["daily_bars"]["last"])
        if unit == "sessions":
            days = self.store.read_daily(inst["symbol"])["date"]
            start = days[-n] if n <= len(days) else days[0]
        else:
            months = n * (12 if unit == "years" else 1)
            y, m = divmod(end.year * 12 + end.month - 1 - months, 12)
            start = date(y, m + 1, min(end.day, _cal.monthrange(y, m + 1)[1])) + timedelta(days=1)
        return {"start": start.isoformat(), "end": end.isoformat()}

    def _fill_dates(self, node: Any, path: str) -> Any:
        if isinstance(node, list):
            return [self._fill_dates(v, f"{path}[{i}]") for i, v in enumerate(node)]
        if not isinstance(node, dict):
            return node
        if node.get("type") == "dates" and "from_result" in node:
            if "dates" in node:
                raise ToolError("invalid_plan", "The plan is not written correctly.", [{"path": path, "message": "Give either the `dates` themselves or `from_result`, not both."}], NOTHING_RAN)
            try:
                dates, label = self._dates_of(node.get("from_result"), node.get("which"), node.get("group"))
            except ToolError as e:
                raise ToolError("invalid_plan", "The plan cannot be calculated as written.", [{"path": path, "message": e.message}], NOTHING_RAN) from None
            out = {k: v for k, v in node.items() if k not in ("from_result", "which", "group")}
            out["dates"] = dates
            out.setdefault("label", label)
            return out
        return {k: self._fill_dates(v, f"{path}.{k}" if path else k) for k, v in node.items()}

    def _dates_of(self, rid: Any, which: Any, group: Any) -> tuple[list[str], str]:
        """The sessions an earlier result names: (dates, a few words saying what they are)."""
        rec = self.results.load(rid if isinstance(rid, str) else "")
        if rec.get("status") == "withheld":
            raise ToolError("unconfirmed", f"Result {rid} is withheld (the two calculations disagree), so it has no confirmed list of sessions to build on.")
        if rec.get("kind") == "backtest":
            which = _choice(which, "which", ("all", "winners", "losers"), "all")
            trades = [t for t in rec.get("_trades") or [] if which == "all" or ((t.get("pnl") or 0) > 0) == (which == "winners")]
            dates = sorted({str(t.get("entry_date") or t.get("entry_time") or "")[:10] for t in trades} - {""})
            word = {"all": "the entry days", "winners": "the entry days of the winning trades", "losers": "the entry days of the losing trades"}[which]
        else:
            plan = S.Study.model_validate(rec["plan"])
            m, selected, not_evaluable, _, _ = self._block(rec, plan, group if isinstance(group, str) else None)
            kinds = {"frequency": ("hits", "misses", "unknown"), "race": ("a_first", "b_first", "same_minute", "neither")}.get(m.get("type"), ())
            which = _choice(which, "which", ("all", "not_evaluable") + kinds, "all")
            dates = selected if which == "all" else not_evaluable if which == "not_evaluable" else (m.get(which) if m.get("type") == "frequency" else (m.get("dates") or {}).get(which)) or []
            word = {"all": "the sessions", "hits": "the sessions on which it happened", "misses": "the sessions on which it did not happen", "unknown": "the sessions with an unknown outcome",
                    "not_evaluable": "the sessions that could not be evaluated", "a_first": "the sessions on which the first event came first", "b_first": "the sessions on which the second event came first",
                    "same_minute": "the sessions on which both came in the same minute", "neither": "the sessions on which neither happened"}[which]
            if group:
                word += f" of the group {group!r}"
        if not dates:
            raise ToolError("not_found", f"Result {rid} has none of {word}: there is nothing to build a condition on.")
        if len(dates) > 10000:
            raise ToolError("limit", f"Result {rid} has {len(dates):,} such sessions; a list of dates holds at most 10,000. Narrow the earlier result first.")
        return list(dates), f"{word[:100]} of result {rid}"  # whatever a group is called, the id stays: `affected.days_from` reads it

    def parse(self, plan: Any):
        """The plan as an object, or a ToolError that says where it is wrong. Nothing is run."""
        if isinstance(plan, str):
            try:
                plan = json.loads(plan)
            except ValueError:
                raise ToolError("invalid_plan", "`plan` must be a JSON object; the text given is not valid JSON.", hint=NOTHING_RAN) from None
        if isinstance(plan, dict) and set(plan) == {"plan"} and isinstance(plan["plan"], dict):
            plan = plan["plan"]
        if not isinstance(plan, dict):
            raise ToolError("invalid_plan", "`plan` must be a JSON object.", hint=NOTHING_RAN)
        if plan.get("kind") in FUTURES_KINDS:
            from strata.futures import plan as _fp
            try:
                return _fp.parse(plan, self.store)
            except V.PlanError as e:
                raise ToolError("invalid_plan", "The plan cannot be calculated as written.", [{"path": p.path or "(the plan)", "message": p.message} for p in e.problems],
                                NOTHING_RAN) from None
        if plan.get("kind") not in ("study", "backtest"):
            raise ToolError("invalid_plan", "The plan does not say what kind it is.", [{"path": "kind", "message": 'Write "kind": "study" for a question about what the price did, or "kind": "backtest" for an options trade tested on history '
                                                                                                                     '("futures_study" / "futures_backtest" for futures: plan_guide topic "futures").'}], NOTHING_RAN)
        if isinstance(plan.get("symbol"), str):
            plan = {**plan, "symbol": plan["symbol"].strip().upper()}
        plan = self._prepare(plan)
        try:
            node = PLAN.validate_python(plan)
        except ValidationError as e:
            raise ToolError("invalid_plan", "The plan is not written correctly.", explain(e, plan), NOTHING_RAN) from None
        found = V.check(node)
        if not found and isinstance(node, S.Backtest):
            # what the compiler cannot execute as written, whatever the data (`backtest.refusals`): said when the plan is checked, so
            # that a reading is never shown, or a go-ahead asked, for a plan the run would then refuse
            found = _backtest().refusals(node, self.store)
        problems = [{"path": p.path or "(the plan)", "message": p.message} for p in found] + self._scope(node)
        if problems:
            raise ToolError("invalid_plan", "The plan cannot be calculated as written.", problems, NOTHING_RAN)
        return node

    def coverage(self, symbol: str) -> dict:
        """The first and last dates of what is stored for an instrument: with them a reading says "over the whole stored
        history (1993-01-29 to 2026-12-03)" and from when one-minute prices exist, in place of an open-ended phrase."""
        i = self.instruments().get(symbol) or {}
        out: dict = {}
        if i.get("daily_bars"):
            out["daily_first"], out["daily_last"] = i["daily_bars"]["first"], i["daily_bars"]["last"]
        if i.get("one_minute_bars"):
            out["minutes_first"] = i["one_minute_bars"]["first"]
        trades = (i.get("options") or {}).get("intraday_trades")
        if trades:
            out["option_trades_first"] = trades["first"]
        return out

    def describe_plan(self, node) -> dict:
        if _futures_node(node):
            return _ft().describe_plan(node, self.store)
        cov = self.coverage(node.symbol)
        if isinstance(node, S.Backtest):
            # the price source as this toolkit's own store decides it (an "auto" plan at the close reads the store), never the
            # application's default store, which a toolkit started on another folder does not use
            from strata.plan import prices as _pr
            cov = {**cov, "price_mode": _pr.price_mode(node, self.store)}
        return {"kind": node.kind, "reading": R.sentence(node, cov), "parts": R.parts(node, cov), "assumptions": list(node.assumptions),
                "conventions": R.conventions(node, cov)}

    def tool_check_plan(self, plan: Any, question: str | None = None) -> dict:
        try:
            node = self.parse(plan)
        except ToolError as e:
            if e.kind != "invalid_plan":
                raise
            return {"valid": False, "message": e.message, "problems": e.problems, "hint": e.hint}
        out = {"valid": True, **self.describe_plan(node)}
        out["next"] = ("Compare `reading` with the request word for word: every condition, time, number and unit the user gave must be in it, and nothing else. "
                       + ("Then run it with run_study." if node.kind in ("study", "futures_study") else "Then run it with run_backtest."))
        return out

    def _fetch_here(self) -> bool:
        """Whether the application's own fetch of missing prices (the result's page, `strata fill-result`) can find this toolkit's
        results: it reads the application's own results folder and store, and a tool server may have been started on others."""
        from strata.config import get_settings
        settings = get_settings()
        try:
            return (self.results.root.resolve() == (settings.data_dir / "plan_results").resolve()
                    and Path(self.store.root).resolve() == settings.market_dir.resolve())
        except OSError:
            return False

    # ------------------------------------------------------------------ studies
    def _brief(self, rec: dict) -> dict:
        """What a model is shown of a result: everything it may quote, none of the per-session or per-trade lists. A withheld
        result is not an answer, and is handed over as `_withheld_brief` says."""
        if _is_future(rec):
            return _ft().brief(rec)
        if rec.get("status") == "withheld":
            return _withheld_brief(rec, fetch_here=self._fetch_here())
        study = rec.get("kind") == "study"
        keys = ("result_id", "kind", "status", "reading", "assumptions", "headline", "figures") + (
            ("conditions", "sessions", "selected", "not_evaluable") if study else ("prices", "period", "entries")) + ("notes",)
        out = {k: rec.get(k) for k in keys}
        if rec.get("more"):
            out["measure"] = rec.get("measure")
            out["more"] = [{k: m.get(k) for k in ("measure", "status", "headline", "figures", "notes")} for m in rec["more"]]
        chk = rec.get("check") or {}
        out["check"] = {"agree": chk.get("agree"), "method": _method_of(rec)}
        failed = [c for c in chk.get("checks") or [] if not c.get("ok")]
        if failed:
            out["check"]["failed"] = [{k: c.get(k) for k in ("name", "checked", "failed", "detail", "examples")} for c in failed[:8]]
        if not study:
            out["check"]["coverage"] = _coverage_of(rec)
        if rec.get("status") == "confirmed":
            out["analysis"] = _analysis(rec)
            if not study:
                from strata.plan import insight as IN
                tb = IN.trigger_basis_words(rec)  # engine 7.2.3: what targets and stops were checked on (lead's decision on rank 1)
                if tb:
                    out["trigger_basis"] = tb
        if study:
            out["next"] = ("Check `reading` against the request before answering: it is what was calculated. Report only figures that appear here. "
                           "`get_rows` lists the sessions behind them; `chart_data` gives one chart.")
        else:
            out["next"] = ("Check `reading` against the request before answering: it is what was tested. Report only figures that appear here, with the period tested "
                           "and the number of trades. `get_trades` lists the trades; `chart_data` gives the running profit or loss.")
        return out

    def _answer(self, rec: dict) -> dict:
        """The brief of a run's result, saying so when it is a stored result returned for an identical request (V13)."""
        out = _with_page(self._brief(rec), rec)
        if rec.get("_reused"):
            out["reused"] = REUSED_NOTE.format(created=rec.get("created"))
            out["reused_created"] = rec.get("created")  # when the stored record was made (a page says it: contract C-E)
            self._marked(out, self._stale(rec))  # the engine and the data are the present ones; a result its days come from may not be
        if rec.get("_not_linked"):
            out["not_linked"] = rec["_not_linked"]  # R2-7: the result it was to be run again from was not named
        return {**out, **self._changed(rec)}

    def _changed(self, rec: dict, batch: str | None = None) -> dict:
        """What this plan changed from the result before it in the same conversation (V14). The result stands also when that cannot be said."""
        try:
            from strata.plan import followup as FU
            return FU.note(self.results, {**(self.origin or {}), "session": self.session, "consulted": self._consulted}, rec, batch)
        except Exception:  # noqa: BLE001
            return {}

    def _stale(self, rec: dict) -> dict | None:
        """The staleness contract (plan/affected.py), worked out now; the stored record is not changed."""
        from strata.plan import affected as AF
        try:
            p = self.results._path(str(rec.get("result_id") or ""))
        except ToolError:
            p = None
        return stale_with_level(p, self.store, rec) if p is not None and p.is_file() else AF.stale(rec, self.store)

    @staticmethod
    def _marked(out: dict, *stale: dict | None) -> dict:
        """An answer read from stored results: with the `stale` of the one it was read from (each item of a comparison carries its own) and
        STALE_NEXT, when a result is not what this engine on the data as it is now would calculate; unchanged otherwise."""
        if len(stale) == 1 and stale[0]:
            out["stale"] = stale[0]
        if any(stale):
            out["stale_next"] = STALE_NEXT
        return out

    def _run_stale(self, ref: str) -> dict | None:
        """The same for an older run (`run:...`), decided from what it stored: the sentences its own page shows."""
        from strata.plan import affected as AF
        try:
            return AF.run_stale(json.loads((Path(self.runs_dir) / str(ref).strip().partition(":")[2] / "result.json").read_text()))
        except (OSError, ValueError):
            return None

    def _period_data(self, raw: dict, symbol: str) -> dict:
        """The marks of the stored data inside the result's period (plan/affected.py), so that a price corrected or filled there later is
        noticed when the result is read. A result whose marks cannot be made is stored without them: it only says nothing of it."""
        from strata.plan import affected as AF
        try:
            marks = AF.period_data({**raw, "symbol": symbol}, self.store)
        except Exception:  # noqa: BLE001  (never lose a finished calculation for want of a mark)
            logging.getLogger("strata.plan").exception("marking the stored data of a result on %s", symbol)
            marks = None
        return {"period_data": marks} if marks else {}

    def _parent_notes(self, uses: list[str]) -> list[str]:
        """What a new result says of the results its days come from, when one of them is out of date in a way that can change its days."""
        from strata.plan import affected as AF
        return [said for level, said in AF.parent_reasons(self.results.root, uses, self.store) if level in ("affected", "data")]

    def _room_for_a_result(self) -> None:
        """Refuse, before anything is calculated, when the folder of results already holds its limit or cannot be written. Nothing is deleted.

        The bound is checked when a run starts, and only then: a run already in progress (or waiting for a worker) still
        stores its result, so the folder can end up above the limit by the results of the runs that were under way.

        V11, after the evaluation: the folder is compared with a whole number of bytes, the one the message states (the limit
        in MB times 1,048,576, rounded up), and the message names the folder without its path on this machine, which an AI
        client would read."""
        if self.results.root.is_dir() and not os.access(self.results.root, os.W_OK):
            raise _not_saved(errno.EACCES, "Nothing was calculated, because")
        limit = _limit_bytes(self.limits.results_mb)
        held = self.results.size()
        if limit is not None and held >= limit:
            raise ToolError("limit", f"The folder of stored results holds {held / MB:,.1f} MB ({held:,} byte{'s' if held != 1 else ''}); its limit is "
                                     f"{mb_text(self.limits.results_mb)} MB ({limit:,} byte{'s' if limit != 1 else ''}; here 1 MB is 1,048,576 bytes), so nothing "
                                     "was calculated. Strata never deletes a result by itself: delete results that are no longer needed from the results "
                                     "folder (--results-dir; by default plan_results in the data folder). If Strata runs as the MCP server, it can instead be "
                                     "started again with a larger `--results-mb`. Results already stored can still be read.")

    def _run(self, node, kind: str, question: Any, uses: list[str], batch: dict | None = None, again: str | None = None,
             reuse: bool | None = None, changes: list[str] | None = None) -> dict:
        """Run one checked plan, store its result with its provenance, and return the stored record.

        V13 (saved-results-1): the id is the plan's, the data's and the code's (`_identity`). When a record of that id is stored
        and may be reused (`_reusable`), it is returned at once and nothing is calculated; run_again always calculates.

        V13 fix7 (R2-1): a record is filed only under the identity its calculation read. When the identity is not the same after
        the run as before it (data was stored meanwhile), what the worker read is neither state of the data: it is calculated
        again on the data as it is now, up to DATA_CHANGE_TRIES runs in all; if the data never stays the same through a run, the
        last calculation is stored marked `data_changed_during_run`, under an id of its own, said so in its notes, and never
        reused. (R2-7) `again` must name a stored result of the same kind with a plan; otherwise the plan is run as an ordinary
        request, without the link, and the answer says so (`_not_linked`).

        V13 fix9 (contract C-E): `reuse` None reuses only when this is not a run again (the toolkit's run_again after missing prices
        were fetched always calculates); True (a page's "Change and run again" or "Run it again") returns an identical current
        record (same plan, data, engine version and code: `_stored_identical`, `_reusable`) instead of calculating and storing a
        copy beside it. The rules of R2-1 are unchanged: a record made on data that changed during its run is never reused.

        V14 (A19): when the same calculation is under way for another request, this one waits for it and is given its result."""
        not_linked = ""
        if again is not None:
            again, not_linked = self._again_source(again, kind)
        reuse = again is None if reuse is None else reuse
        key = self._identity(node)
        if reuse:
            old = self._stored_identical(node, key)
            if old is not None:
                return self._linked(self._reused(old, question, uses, batch, again, changes), not_linked)
        self._room_for_a_result()
        seconds = self.limits.study_seconds if kind == "study" else self.limits.backtest_seconds
        with self.working(kind, words.title(RS.plan_json(node))) as w, self._turn(RS.plan_id(node, key) if reuse else None, seconds):
            old = None
            if reuse:  # stored since the look above: by the request this one waited for
                key = self._identity(node)
                old = self._stored_identical(node, key)
            rec = (self._reused(old, question, uses, batch, again, changes) if old is not None
                   else self._calculate(node, kind, question, uses, batch, again, reuse, key, changes, seconds))
            w.step(add=0 if batch else 1, result=rec["result_id"])
        return self._linked(rec, not_linked)

    def _calculate(self, node, kind: str, question: Any, uses: list[str], batch: dict | None, again: str | None, reuse: bool, key: str,
                   changes: list[str] | None, seconds: float) -> dict:
        """The calculation of `_run`, from an empty desk: run in a worker, again when the data changed under it, stored."""
        changed = False
        for tries in range(1, DATA_CHANGE_TRIES + 1):
            start = key
            raw = self.runner.run(kind, {"plan": RS.plan_json(node)}, seconds)
            marks = {**self._period_data(raw, node.symbol), "instrument_set": instrument_set(self.store, node.symbol)}
            key = self._identity(node)  # read after the marks: data stored between the two would be named as what was calculated on (V14)
            if key == start:
                break
            if tries == DATA_CHANGE_TRIES:
                changed = True
            elif reuse:  # the data as it is now may have been calculated meanwhile by another request
                old = self._stored_identical(node, key)
                if old is not None:
                    return self._reused(old, question, uses, batch, again, changes)
        raw.update({k: v for k, v in self.describe_plan(node).items() if k in ("reading", "parts")})  # the same words as check_plan gave, dates included
        inst = self.instruments()[node.symbol]
        if inst.get("synthetic"):
            raw["notes"] = [f"{node.symbol} is {inst['synthetic']}."] + list(raw.get("notes") or [])
        raw["notes"] = list(raw.get("notes") or []) + self._parent_notes(uses)
        mark = key.split("|engine ", 1)[0]
        if changed:
            raw["notes"] = [DATA_CHANGED_NOTE.format(symbol=node.symbol)] + list(raw.get("notes") or [])
            raw["data_changed_during_run"] = True
            raw["data_fingerprint_at_start"] = start.split("|engine ", 1)[0]  # of the last run; `data_fingerprint` is at its end
            key = f"{key}|data changed during the run"  # never an id a request is looked up under (`_stored_identical`)
        else:
            raw.update(marks)
        rec = {"result_id": RS.plan_id(node, key), "created": _now(), "question": _text(question, self.limits.text_chars), "symbol": node.symbol, **raw,
               "data_fingerprint": mark, "code_fingerprint": code_fingerprint()}
        return self._store(rec, uses, batch, again, node=node, key=key, question=question, reuse=reuse, changes=changes)

    def _again_source(self, source: str, kind: str) -> tuple[str | None, str]:
        """(source, "") when `source` names a stored result of this kind of plan ("study", "backtest", "futures_study" or
        "futures_backtest"), the only thing a run may name as the result it was changed from; (None, the sentence saying why it is
        not named) otherwise (R2-7: a link is stored for good, so it must lead to the result it says)."""
        why = ""
        try:
            path = self.results._path(str(source)) if isinstance(source, str) and RESULT_ID.match(source) else None
        except ToolError:
            path = None
        if path is None or not path.is_file():
            why = "no stored result has that id"
        else:
            try:
                old = self.results.load(source)
            except (ToolError, OSError, ValueError):
                old = None
            if not isinstance(old, dict) or not isinstance(old.get("plan"), dict):
                why = "the stored result of that id could not be read as a plan's result"
            else:  # a futures record is stored as a "study" or "backtest" too: only its plan says which kind it is
                was = str(old["plan"].get("kind") or old.get("kind") or "result")
                if was != kind:
                    why = f"that stored result is a {was.replace('_', ' ')}, not a {kind.replace('_', ' ')}"
        if not why:
            return source, ""
        return None, (f"This was not stored as run again from {str(source)[:40]!s}: {why}. It was run as an ordinary request, so its page does not "
                      "link to another result.")

    @staticmethod
    def _linked(rec: dict, not_linked: str) -> dict:
        """The record as returned, with the sentence of `_again_source` when the result it was to be run again from was not named."""
        return {**rec, "_not_linked": not_linked} if not_linked else rec

    def _run_futures(self, node, question: Any, uses: list[str], batch: dict | None = None, again: str | None = None, changes: list[str] | None = None) -> dict:
        """Run one checked futures plan in a worker (hook P5), store it like any result and return the stored record. Its id is the plan's (the
        series choice included), that of all it read (`futures.tools.identity`) and the engine version. `again` and `changes` as in `_run`:
        the result it was changed from on a page, and what was changed (V14, A15: before, a changed futures plan lost that link)."""
        from strata.config import ENGINE_VERSION
        from strata.futures import plan as _fp
        not_linked = ""
        if again is not None:
            again, not_linked = self._again_source(again, node.kind)
        self._room_for_a_result()
        seconds = self.limits.study_seconds if node.kind == "futures_study" else self.limits.backtest_seconds
        code = code_fingerprint()  # R2-2: the code that calculates is the code at the start of the run (a worker refuses any other)
        by = "|engine " + ENGINE_VERSION + (f"|code {code}" if code else "")
        # what it reads is known only once the run has read it, so a futures plan is calculated each time (an identical one already
        # stored is returned in place of the new calculation when it says the same, never written over), but for a request that waited
        # for the same plan: it is told which result that made
        with self.working(node.kind, words.title(_fp.job_payload(node).get("plan"))) as w, self._turn(RS.plan_id(node, by), seconds) as mine:
            old = self._just_made(mine.before)
            if old is not None:
                rec = self._reused(old, question, uses, batch, again, changes)
            else:
                for _ in range(DATA_CHANGE_TRIES):
                    raw = self.runner.run(node.kind, _fp.job_payload(node), seconds)
                    marks = self._period_data(raw, node.symbol)
                    steady = _ft().still_stored(raw, self.store)  # read, and marked, as it is stored now (as `_run` does for the others: R2-1)
                    if steady:
                        break
                raw["notes"] = list(raw.get("notes") or []) + self._parent_notes(uses)
                read = _ft().identity(raw, self.store)
                key = read + by
                if not steady:
                    raw["notes"] = [DATA_CHANGED_NOTE.format(symbol=node.symbol)] + raw["notes"]
                    marks, key = {"data_changed_during_run": True}, f"{key}|data changed during the run"
                rec = {"result_id": RS.plan_id(node, key), "created": _now(), "question": _text(question, self.limits.text_chars), "symbol": node.symbol, **raw,
                       "contract_set": _ft().terms(node.symbol, self.store), "data_fingerprint": read, "code_fingerprint": code, **marks}
                rec = self._store(rec, uses, batch, again, node=node, key=key, question=question, reuse=True, changes=changes)
            mine.leave(rec["result_id"])
            w.step(add=0 if batch else 1, result=rec["result_id"])
        return self._linked(rec, not_linked)

    def _just_made(self, rid: str) -> dict | None:
        """The futures result a request waited for, when it may be returned to it: reusable, and on the bars as they are stored now."""
        from strata.plan import affected as AF
        rec = self._reusable(rid) if RESULT_ID.match(rid) else None
        return rec if rec is not None and AF.same_series(rec, self.store) else None

    def run_again(self, record: dict) -> dict:
        """Run a stored backtest's plan again with its stored question, as run_backtest would (used after the prices it was
        missing have been fetched). The new result names the one it was run again from in its origin (`run_again_from`), so
        that each one's page leads to the other; the stored record itself is not changed. Never raises for anything the
        record can cause: {"error": ...} when nothing could be run."""
        plan, old = record.get("plan"), record.get("result_id")

        def go():
            node = self.parse(plan)
            if not isinstance(node, S.Backtest):
                raise ToolError("invalid_arguments", "Only a backtest is run again this way.")
            return self._run(node, "backtest", record.get("question"), _uses_of(plan),
                             again=old if isinstance(old, str) and RESULT_ID.match(old) else None)
        out = self._safely(go)
        return self._brief(out["record"]) if "record" in out else out

    def tool_run_study(self, plan: Any, question: str | None = None) -> dict:
        node = self.parse(plan)
        if _futures_node(node):
            if node.kind != "futures_study":
                raise ToolError("invalid_arguments", 'This is a futures backtest plan ("kind": "futures_backtest"): run it with run_backtest.')
            return self._answer(self._run_futures(node, question, _uses_of(plan)))
        if not isinstance(node, S.Study):
            raise ToolError("invalid_arguments", 'This is a backtest plan ("kind": "backtest"): run it with run_backtest.')
        return self._answer(self._run(node, "study", question, _uses_of(plan)))

    def tool_run_backtest(self, plan: Any, question: str | None = None) -> dict:
        node = self.parse(plan)
        if _futures_node(node):
            if node.kind != "futures_backtest":
                raise ToolError("invalid_arguments", 'This is a futures study plan ("kind": "futures_study"): run it with run_study.')
            return self._answer(self._run_futures(node, question, _uses_of(plan)))
        if not isinstance(node, S.Backtest):
            raise ToolError("invalid_arguments", 'This is a study plan ("kind": "study"): run it with run_study.')
        return self._answer(self._run(node, "backtest", question, _uses_of(plan)))

    def tool_run_backtests(self, plans: Any, labels: Any = None, question: str | None = None) -> dict:
        """Several backtests in one call (V12): each plan checked and run exactly as run_backtest does and stored as an
        ordinary result, as many at once as the runner has workers. Identical plans are run once. A plan that is refused or
        fails is an item with its error; the others go on."""
        if not isinstance(plans, list) or not 2 <= len(plans) <= MAX_BATCH:
            raise ToolError("invalid_arguments", f"`plans` is a list of 2 to {MAX_BATCH} backtest plans. For one plan use run_backtest.")
        if labels is not None and (not isinstance(labels, list) or len(labels) != len(plans) or not all(isinstance(x, str) for x in labels)):
            raise ToolError("invalid_arguments", "`labels` is a list of short texts, one for each plan, in the same order (or leave it out).")
        names = [(_text(labels[i], 120).strip() if labels else "") or f"plan {i + 1}" for i in range(len(plans))]
        batch_id = secrets.token_hex(6)
        items: list[dict] = [{"label": names[i], "result_id": None, "status": None, "headline": None, "figures": None, "error": None} for i in range(len(plans))]
        todo: dict[str, tuple[int, Any]] = {}  # the plan as calculated -> (the first item that asked for it, the parsed plan)
        same: dict[int, str] = {}
        for i, plan in enumerate(plans):
            try:
                node = self.parse(plan)
                if getattr(node, "kind", None) == "futures_study":
                    raise ToolError("invalid_arguments", 'This is a futures study plan ("kind": "futures_study"): run_backtests runs backtest plans only; run it with run_study.')
                if not isinstance(node, S.Backtest) and not _futures_node(node):
                    raise ToolError("invalid_arguments", 'This is a study plan ("kind": "study"): run_backtests runs backtest plans only; run it with run_study.')
            except ToolError as e:
                items[i]["error"] = e.body()["error"]
                continue
            key = json.dumps(_ft_plan_json(node) if _futures_node(node) else RS.plan_json(node), sort_keys=True, default=str)
            same[i] = key
            todo.setdefault(key, (i, node))

        def one(i: int, node, w: work.Work) -> dict:
            if w.stopping():  # what had finished before the stop is kept; what had not begun is not begun
                return {"error": {"kind": "stopped", "message": NOT_BEGUN}}
            batch = {"id": batch_id, "index": i, "of": len(plans), "label": names[i]}
            with work.doing(w):
                w.step(now=names[i] if labels and labels[i].strip() else words.title(json.loads(same[i])))
                if _futures_node(node):
                    got = self._safely(lambda: self._run_futures(node, question, _uses_of(plans[i]), batch))
                else:
                    got = self._safely(lambda: self._run(node, "backtest", question, _uses_of(plans[i]), batch))
                w.step(add=1, result=(got.get("record") or {}).get("result_id"))
            return got

        runs = list(todo.values())
        at_once = getattr(self.runner, "at_once", None)
        workers = max(1, min(len(runs), int(at_once() if at_once else getattr(self.runner, "workers", 1) or 1))) if runs else 1
        done: dict[int, dict] = {}
        with self.working("batch", _text(question, 160) or f"{len(runs)} backtests", total=len(runs)) if runs else contextlib.nullcontext() as w:
            if workers == 1:
                for i, node in runs:
                    done[i] = one(i, node, w)
            else:
                from concurrent.futures import ThreadPoolExecutor
                with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="strata-batch") as ex:
                    futures = {i: ex.submit(one, i, node, w) for i, node in runs}
                done = {i: f.result() for i, f in futures.items()}
        first_of = {key: i for key, (i, _) in todo.items()}
        recs: list[dict] = []
        for i, key in same.items():
            got = done[first_of[key]]
            if "error" in got:
                items[i]["error"] = got["error"]
                continue
            rec = got["record"]
            if first_of[key] == i:
                recs.append(rec)
            items[i].update(_batch_item(rec))
            items[i].update(self._changed(rec, batch_id))
            if rec.get("_reused"):
                items[i]["reused"] = REUSED_NOTE.format(created=rec.get("created"))
            if first_of[key] != i:
                items[i]["same_as"] = names[first_of[key]]
        out: dict = {"batch": batch_id, "results": items}
        confirmed = [r for r in recs if r.get("status") == "confirmed"]
        futures_n = sum(1 for r in confirmed if _is_future(r))
        if len(confirmed) >= 2 and futures_n == len(confirmed):
            out["comparison"] = _ft().compare(confirmed)
        elif len(confirmed) >= 2 and futures_n:
            out["comparison"] = {"note": "Futures and options backtests are not set side by side: compare each kind on its own with compare_results."}
        elif len(confirmed) >= 2:
            label_of: dict[str, str] = {}
            for x in items:
                if x["result_id"]:
                    label_of.setdefault(x["result_id"], x["label"])
            out["comparison"] = self._comparison(confirmed, label_of)
        stopped = sum(1 for x in items if (x["error"] or {}).get("kind") == "stopped")
        failed = sum(1 for x in items if x["error"]) - stopped
        withheld = sum(1 for x in items if x["status"] == "withheld")
        out["next"] = ("Each result is stored under its `result_id`: get_result gives one in full with its `analysis`. "
                       + ("`comparison` sets the confirmed ones side by side (over every session each traded, and over the sessions all of them traded); "
                          "compare_results gives the same for any other set. " if "scopes" in (out.get("comparison") or {}) else "")
                       + (f"There is no comparison: {out['comparison']['note']} compare_results takes at most 12 of these result ids at a time. "
                          if "note" in (out.get("comparison") or {}) else "")
                       + (f"{stopped} of the plans {'was' if stopped == 1 else 'were'} stopped or not begun. {STOPPED_NEXT} " if stopped else "")
                       + ("Some plans were not run: each says why under `error`; correct them and run them again. " if failed else "")
                       + ("A withheld result is unconfirmed and has no figures to report. " if withheld else "")
                       + "A profitable result over the tested period is not evidence that the rule will make money in future.")
        return out

    def _safely(self, fn) -> dict:
        """{"record": ...} or {"error": {...}}: a failure of one plan of a batch never stops the others."""
        try:
            return {"record": fn()}
        except ToolError as e:
            return e.body()
        except JobError as e:
            return ToolError(e.kind, e.message, e.problems, HINTS.get(e.kind, "")).body()
        except V.PlanError as e:
            return ToolError("invalid_plan", "The plan cannot be calculated as written.", [{"path": p.path, "message": p.message} for p in e.problems], NOTHING_RAN).body()
        except Exception as e:  # noqa: BLE001  (a defect in one run is that item's error, not the batch's)
            return ToolError("internal", f"The calculation failed ({type(e).__name__}). Nothing was stored for this plan.").body()

    def _comparison(self, recs: list[dict], names: dict[str, str] | None = None) -> dict | None:
        """The comparison of plan/compare.py for confirmed backtests, without its long lists (no equity, no histograms, no
        months, no sessions): both scopes' figures for each result, the paired tests and the cost grid. Each is named by its
        label in the batch it was run in, else by its plan (compare.view reads the name from `question`)."""
        from strata.plan import compare as CP
        named = [{**r, "question": (names or {}).get(r["result_id"]) or words.title(r.get("plan"))} for r in recs]
        try:
            v = CP.view(named)
        except ValueError as e:
            return {"note": str(e)}
        scopes = {k: {"sessions": s["sessions"], "first": s["first"], "last": s["last"], "what": s["what"],
                      "results": {i: {f: _round(x) for f, x in fig.items() if f not in ("equity", "monthly", "histogram")} for i, fig in s["items"].items()}}
                  for k, s in v["scopes"].items()}
        pairs = [{k: _round(p.get(k)) for k in ("a", "b", "n", "mean_difference", "interval_95", "t", "p_value", "p_adjusted", "a_better", "b_better", "ties", "sign_p_value", "lag", "method", "withheld", "verdict")}
                 for p in v["pairs"]]
        grid = v.get("cost_grid")
        out = {"results": [{"result_id": it["id"], "label": it["label"], "costs": it["costs_setting"], "costs_can_be_recalculated": it["recost"]["ok"],
                            "why": it["recost"]["why"]} for it in v["items"]],
               "scopes": scopes, "pairs": pairs,
               "cost_grid": None if grid is None else {"commission_per_contract": grid["commission"], "slippage_percent": grid["slippage_percent"],
                                                       "net_pnl": {i: [[_round(x) for x in row] for row in rows] for i, rows in grid["net"].items()},
                                                       "how": grid["how"] + " Rows are the commissions, columns the slippage percentages. A result whose costs can change its trades is left out: it needs a new run."},
               "notes": v["notes"]}
        if v.get("uncommon"):  # the sessions the shared-sessions scope leaves out, and the sentence that says so (users r2 A5, C-4)
            out["uncommon"] = [{k: u[k] for k in ("id", "label", "sessions", "net")} for u in v["uncommon"]]
            out["uncommon_words"] = v["uncommon_words"]
        return out

    def tool_get_result(self, result_id: str) -> dict:
        rec = self.results.load(result_id)
        out = _with_page(self._brief(rec), rec)
        if rec.get("status") != "withheld":  # a withheld answer keeps to its few keys
            out["title"] = words.title(rec.get("plan"))
        out["plan"], out["question"], out["created"] = rec.get("plan"), rec.get("question"), rec.get("created")
        # the stated conventions (how stops are checked, prices chosen, exits labelled), as the result's page shows them: without
        # them the assistant guessed the mechanics and called a stated rule undocumented (users_r1 quant, ALL_ISSUES 57)
        if rec.get("conventions"):
            out["conventions"] = rec.get("conventions")
        out["stale"] = self._stale(rec)  # V13 staleness contract: null when this engine on the data as it is now would calculate it
        return self._marked(out, out["stale"])

    def tool_compare_results(self, result_ids: Any) -> dict:
        if not isinstance(result_ids, list) or not 2 <= len(result_ids) <= MAX_COMPARED or len(set(map(str, result_ids))) != len(result_ids):
            raise ToolError("invalid_arguments", f"`result_ids` is a list of 2 to {MAX_COMPARED} different result ids.")
        recs = [self.results.load(r) for r in result_ids]
        bad = [r["result_id"] for r in recs if r.get("status") == "withheld"]
        if bad:
            raise ToolError("unconfirmed", f"{', '.join(bad)} {'is' if len(bad) == 1 else 'are'} withheld (unconfirmed), so there is nothing reliable to compare.")
        if len({r.get("kind") for r in recs}) > 1:
            raise ToolError("invalid_arguments", "A study and a backtest cannot be set side by side figure by figure: compare results of the same kind.")
        futures_n = sum(1 for r in recs if _is_future(r))
        if futures_n and futures_n != len(recs):
            raise ToolError("invalid_arguments", "A futures result and an options or shares result cannot be set side by side figure by figure: compare futures results with futures results.")
        if futures_n:
            if recs[0].get("kind") != "backtest":
                raise ToolError("unsupported", "Futures studies are not compared figure by figure here: get_result gives each one; report them one by one.")
            out = {"kind": "backtest", "asset_class": "future", **_ft().compare(recs)}
            stale = [self._stale(r) for r in recs]
            for it, st in zip(out["items"], stale):  # one item a result, in the order they were named
                it["stale"] = st
            return self._marked(out, *stale)
        texts = [{p["path"]: p["text"] for p in r.get("parts") or [] if not str(p.get("path", "")).startswith("assumptions")} for r in recs]
        paths = list(dict.fromkeys(k for tx in texts for k in tx))
        stale = [self._stale(r) for r in recs]
        out: dict = {"kind": recs[0].get("kind"),
                     "results": [{"result_id": r["result_id"], "reading": r.get("reading"), "headline": r.get("headline"), "status": r.get("status"), "stale": st}
                                 for r, st in zip(recs, stale)],
                     "plans_differ_in": [{"part": k, "in_each": [tx.get(k, "(not in this plan)") for tx in texts]} for k in paths if len({tx.get(k) for tx in texts}) > 1]}
        if recs[0].get("kind") == "backtest":
            figs = [r.get("figures") or {} for r in recs]
            out["figures"] = {k: [f.get(k) for f in figs] for k in figs[0] if all(isinstance(f.get(k), (int, float)) and not isinstance(f.get(k), bool) for f in figs)}
            out["periods_tested"] = [(r.get("period") or {}).get("tested") for r in recs]
            if all(r.get("status") == "confirmed" for r in recs):
                out["comparison"] = self._comparison(recs)
            else:
                out["comparison"] = None
                out["note_on_comparison"] = "A result that is not confirmed (one with no trades) is in the list, so there is no session-by-session comparison."
        else:
            ms = [((r.get("_raw") or {}).get("first") or {}).get("measure") or {} for r in recs]
            types = {m.get("type") for m in ms}
            if types == {"frequency"}:
                out["figures"] = {"happened": [m.get("k") for m in ms], "out_of": [m.get("n") for m in ms], "percent": [m.get("percent") for m in ms]}
                if len(ms) == 2 and (tp := ST.two_proportions(ms[0]["k"], ms[0]["n"], ms[1]["k"], ms[1]["n"])):
                    out["difference"] = {"percentage_points": tp["difference_points"], "p_value": tp["p_value"], "method": tp["method"]}
            elif types == {"statistics"}:
                out["figures"] = {k: [m.get(k) for m in ms] for k in ("n", "mean", "median", "std")}
                if len(ms) == 2 and (tm := ST.two_means([v for _, v in ms[0].get("values") or []], [v for _, v in ms[1].get("values") or []])):
                    out["difference"] = {"of_means": tm["difference"], "p_value": tm["p_value"], "method": "welch"}
            elif types == {"count"}:
                out["figures"] = {k: [m.get(k) for m in ms] for k in ("selected", "evaluable", "percent")}
            else:
                out["figures"] = None
                out["note_on_figures"] = "These results measure different kinds of thing, so there is no figure to set side by side; their headlines are above."
            if types == {"frequency"} and all(r.get("status") == "confirmed" for r in recs):
                from strata.plan import together
                try:
                    tv = together.view(recs)  # V14: "compare only the dates both had": like for like, and the page that shows it
                except ValueError as e:       # a record that kept its counts and not its days: the rest of the comparison stands
                    tv, out["note_on_common_days"] = None, str(e)
                out["on_common_days"] = tv and {**tv["common"], "results": [{"result_id": i["id"], "called": i["who"], "shares": [{"name": c["name"], **c["common"], "on_all_its_own_days": c["own"]} for c in i["counts"]], "days_only_here": i["only_here"]} for i in tv["items"]],
                                         **({"right_and_wrong": tv["pair"]} if tv["pair"] else {}), "words": " ".join(x for x in tv["conclusion"].values() if x)}
            if isinstance(out.get("difference"), dict):
                # V13 (statistics-review S5): the same rule as run_study: no independent-samples test for an outcome several sessions
                # long, nor for two results that share sessions (one result's sessions inside the other's are not an independent sample)
                ST.withhold_difference(out["difference"], max(ST.horizon((r.get("plan") or {}).get("measure")) for r in recs))
                days = [set((m.get("hits") or []) + (m.get("misses") or [])) | {str(v[0]) for v in m.get("values") or []} for m in ms]
                shared = len(days[0] & days[1]) if len(days) == 2 else 0
                if shared and out["difference"].get("p_value") is not None:
                    out["difference"]["p_value"] = None
                    out["difference"]["p_value_withheld"] = f"the two results share {shared:,} sessions, so they are not independent samples"
            if any((r.get("plan") or {}).get("groups") or (r.get("plan") or {}).get("split_by") for r in recs):
                out["note_on_groups"] = "A result with groups or a split is compared here on its measure over all its selected sessions; its own groups are in get_result."
        # the note says what is true of the p-values actually given: a general "treats them as independent" beside a withheld
        # p-value (or beside the backtests' paired tests, which pair the shared sessions) said something false (w4-INT-B NOT done)
        diff = out.get("difference") if isinstance(out.get("difference"), dict) else None
        if diff and diff.get("p_value") is not None:
            how = " Its p-value treats the two results as independent samples: they share no session."
        elif diff:
            how = " No p-value is given for the difference: `p_value_withheld` says why."
        elif out.get("comparison"):
            how = " The tests in `comparison` pair two results at a time, session by session, each pair over the sessions both of that pair traded (its `n`)."
        else:
            how = ""
        out["note"] = ("`plans_differ_in` lists every part in which the plans differ. A difference between the figures can come from any of them." + how)
        # the comparison page of exactly these results (frontend Compare.tsx reads /compare?ids=a,b,...; it sets backtests side by
        # side): the figures quoted from here must be on a page the answer links; studies that count no share have no comparison page, so each one's own
        out["page"] = ("/compare?ids=" + ",".join(str(r["result_id"]) for r in recs) if out["kind"] == "backtest" or out.get("on_common_days") else None)
        if out["page"] is None:
            out["pages"] = [f"/r/{r['result_id']}" for r in recs]
        return self._marked(out, *stale)

    def _measure_of(self, rec: dict, plan: S.Study, measure: Any) -> tuple[dict, S.Study]:
        """A study result narrowed to one of its measures (1 = the first): the record and the plan with that measure alone."""
        n = _int(measure, "measure", 1, 1 + len(plan.more_measures), 1)
        if n == 1:
            return rec, plan.model_copy(update={"more_measures": []})
        sub = (rec.get("more") or [])[n - 2]
        return {**rec, "_raw": sub.get("_raw"), "status": sub.get("status")}, plan.model_copy(update={"measure": plan.more_measures[n - 2], "more_measures": []})

    def _block(self, rec: dict, plan: S.Study, group: str | None) -> tuple[dict, list, list, int | None, S.Node]:
        """The part of a study result a group label names: its measure's raw figures, its selected and unevaluable sessions."""
        raw = (rec.get("_raw") or {}).get("first") or {}
        if not group:
            return raw.get("measure") or {}, raw.get("selected") or [], raw.get("not_evaluable") or [], None, plan.measure
        if not isinstance(group, str):
            raise ToolError("invalid_arguments", f"`group` is the label of one group of the result, written as text, not {json.dumps(group, default=str)[:60]}.")
        want = group.strip().lower()
        for i, (g, r) in enumerate(zip(plan.groups, raw.get("groups") or [])):
            if g.label.strip().lower() == want:
                return r.get("measure") or {}, r.get("selected") or [], r.get("not_evaluable") or [], i, (g.measure or plan.measure)
        for r in raw.get("split") or []:
            if str(r.get("group", "")).strip().lower() == want:
                m = r.get("measure") or {}
                dates = r.get("dates")
                if dates is None:
                    raise ToolError("unsupported", "The sessions of this group were not kept with the result; run the study again.")
                return m, dates, [], None, plan.measure
        names = [g.label for g in plan.groups] + [str(r.get("group")) for r in raw.get("split") or []]
        raise ToolError("invalid_arguments", f"This result has no group called {group!r}." + (f" Its groups are: {', '.join(names)}." if names else " It has no groups: leave `group` out."))

    def _evidence(self, ev: S.Study) -> dict:
        """The observations behind a result, calculated twice. A list is read a page at a time, so the last few lists are
        kept for a few minutes: the next page of the same list is not calculated again (and belongs to the same calculation
        as the page before it). Only a list the two calculations agree on is kept."""
        return self._kept("rows", ev, lambda got: got.get("agree"))

    def _kept(self, job: str, ev: S.Study, good) -> dict:
        """One calculation on the data as it is now, handed back for EVIDENCE_KEPT_SECONDS while the data stays what it is."""
        payload = RS.plan_json(ev)
        key = hashlib.sha256(json.dumps([job, payload, self._mark(ev.symbol)], sort_keys=True, default=str).encode()).hexdigest()
        now = _time.monotonic()
        with self._lock:
            hit = self._evidence_kept.get(key)
            if hit and now - hit[0] < EVIDENCE_KEPT_SECONDS:
                return hit[1]
        got = self.runner.run(job, {"plan": payload}, self.limits.study_seconds)
        if good(got):
            with self._lock:
                self._evidence_kept[key] = (now, got)
                for k in [k for k, (t, _) in self._evidence_kept.items() if now - t >= EVIDENCE_KEPT_SECONDS]:
                    del self._evidence_kept[k]
                while len(self._evidence_kept) > EVIDENCE_KEPT:
                    del self._evidence_kept[next(iter(self._evidence_kept))]
        return got

    def _made_as_now(self, rec: dict, symbol: str) -> bool:
        """Is a stored study what would be calculated now: this engine and code, and the data of its period as it was?"""
        from strata.config import ENGINE_VERSION
        from strata.plan import affected as AF
        if rec.get("engine_version") != ENGINE_VERSION or rec.get("code_fingerprint", "") != code_fingerprint() or rec.get("data_changed_during_run"):
            return False
        return rec.get("data_fingerprint") == self._mark(symbol) or AF.same_data(rec, self.store) is True

    @staticmethod
    def _said_of(m: dict, selected: list, not_evaluable: list) -> dict[str, Any]:
        """{session: what a study's stored lists say of it}: its outcome, its value, or that it was selected or left out."""
        out: dict[str, Any] = {**{d: "left out" for d in not_evaluable}, **{d: "selected" for d in selected}}
        for k, word in (("hits", "yes"), ("misses", "no"), ("unknown", "unknown")):
            out.update({d: word for d in m.get(k) or []})
        for k, days in (m.get("dates") or {}).items():
            out.update({d: k for d in days or []})
        out.update({str(x[0]): _round(x[1]) for x in m.get("values") or [] if isinstance(x, (list, tuple)) and len(x) >= 2})
        return out

    def _still_says(self, rec: dict, plan: S.Study, group: str | None, days: list[str]) -> str:
        """The prices beside a stored outcome are read now. When the data or the calculation is not what it was, the study is calculated
        again and what it says of the sessions shown must be what the result says of them: "" or a sentence saying that it is so; a
        refusal otherwise, never an outcome beside prices that contradict it."""
        if self._made_as_now(rec, plan.symbol):
            return ""
        now = self._kept("study", plan, lambda got: got.get("status") != "withheld")
        if now.get("status") == "withheld":
            raise ToolError("data_changed", "What this result was calculated on changed since, and on the data as it is now its two calculations do not agree, so its "
                                            "sessions are not listed. Its stored figures are unchanged.")
        then = self._said_of(*self._block(rec, plan, group)[:3])
        try:
            new = self._said_of(*self._block(now, plan, group)[:3])
        except ToolError:  # a group that has no session now
            new = {}
        differ = [d for d in days if then.get(d) != new.get(d)]
        moved = rec.get("data_fingerprint") != self._mark(plan.symbol)
        what = "The stored data changed since this result was calculated" if moved else "What calculates this result changed since it was made"
        if not differ:
            return f"{what}. The values are read from the data as it is now; every session listed here is still what the result says it was."
        d = differ[0]
        raise ToolError("data_changed", f"{what}: {len(differ):,} of the {len(days):,} sessions asked for are not what it says of them (on {d} it says "
                                        f"{then.get(d, 'nothing')}; now it is {new.get(d, 'not one of its sessions')}). Their prices would contradict the stored outcomes, so they are not listed. "
                                        "Run its plan again and list the sessions of the new result; this one stays as it is.")

    def tool_get_rows(self, result_id: str, which: str | None = None, group: str | None = None, sort: str | None = None, offset: int | None = None,
                      limit: int | None = None, measure: int | None = None, by: str | None = None) -> dict:
        rec = self.results.load(result_id)
        if rec.get("kind") != "study":
            raise ToolError("invalid_arguments", "This is a backtest result: its trades are listed by get_trades.")
        if _is_future(rec):
            if rec.get("status") == "withheld":
                raise ToolError("unconfirmed", "This result is withheld: its two calculations do not agree, so there is no confirmed list of rows to show.")
            if _int(measure, "measure", 1, 1_000, 1) != 1:
                raise ToolError("invalid_arguments", "A futures study has one measure: leave `measure` out.")
            got = _ft().rows(rec, which, group, sort, by)
            if "error" in got:
                raise ToolError(got["error"]["kind"], got["error"]["message"])
            offset, limit, total = _int(offset, "offset", 0, 1_000_000, 0), _int(limit, "limit", 1, self.limits.rows_per_call, 50), len(got["items"])
            page = _fits(got["items"][offset:offset + limit])
            return self._marked({"result_id": result_id, "total": total, "offset": offset, "returned": len(page), **{k: v for k, v in got.items() if k == "sorted_by"}, "items": page,
                                 **_more(total, offset, len(page))}, self._stale(rec))
        if rec.get("status") == "withheld":
            raise ToolError("unconfirmed", "This result is withheld: the two calculations do not agree on it, so there is no confirmed list of sessions to show.")
        stale = self._stale(rec)
        rec, plan = self._measure_of(rec, S.Study.model_validate(rec["plan"]), measure)
        m, selected, not_evaluable, gi, measure = self._block(rec, plan, group)
        kinds = {"frequency": ("hits", "misses", "unknown"), "race": ("a_first", "b_first", "same_minute", "neither")}.get(m.get("type"), ())
        which = _choice(which, "which", ("all", "not_evaluable") + kinds, "all")
        sort = _choice(sort, "sort", ("date", "date_desc", "value", "value_desc"), "date")
        offset = _int(offset, "offset", 0, 1_000_000, 0)
        limit = _int(limit, "limit", 1, self.limits.rows_per_call, 50)
        label: dict = {}
        if m.get("type") == "frequency":
            for k, word in (("hits", "yes"), ("misses", "no"), ("unknown", "unknown")):
                label.update({d: word for d in m.get(k) or []})
        elif m.get("type") == "race":
            for k in ("a_first", "b_first", "same_minute", "neither"):
                label.update({d: k for d in (m.get("dates") or {}).get(k) or []})
        dates = selected if which == "all" else not_evaluable if which == "not_evaluable" else (m.get(which) if m.get("type") == "frequency" else (m.get("dates") or {}).get(which)) or []
        ev = RS.evidence_plan(plan, group=gi, every_session=True)
        got = self._evidence(ev)
        if not got.get("agree"):
            raise ToolError("unconfirmed", "The two calculations do not agree on the observations behind this result, so they are withheld.",
                            _places_in_words(got.get("differences"), "the observations"))
        kinds_ = [V.shown_kind(c.value) for c in ev.measure.columns]  # users r2 A1: a scaled percent is not a %
        by_date = {r["date"]: r["values"] for r in (got.get("measure") or {}).get("rows") or []}
        rows = [{"date": d, **({"outcome": label[d]} if d in label else {}), "values": [_cell(x, k) for x, k in zip(by_date.get(d) or [None] * len(kinds_), kinds_)]} for d in dates]
        if which == "not_evaluable":  # users r2 B5: each left-out session with the condition it could not check and the value it lacks
            why = RS.not_evaluable_why(plan, ev, by_date, dates, gi)
            rows = [{**r, "why": why.get(r["date"])} for r in rows]
        labels, sorted_by = [c.label for c in ev.measure.columns], None
        if sort in ("value", "value_desc") and kinds_:
            c0 = [x.lower() for x in labels].index(_choice(by, "by", tuple(x.lower() for x in labels), labels[0].lower()))
            sorted_by = labels[c0]
            raw0 = {d: (by_date.get(d) or [None] * len(labels))[c0] for d in dates}
            have = sorted((r for r in rows if raw0[r["date"]] is not None), key=lambda r: (raw0[r["date"]], r["date"]) if sort == "value" else (-raw0[r["date"]], r["date"]))
            rows = have + [r for r in rows if raw0[r["date"]] is None]
        elif sort == "date_desc":
            rows = rows[::-1]
        page = _fits(rows[offset:offset + limit])
        read_now = self._still_says(rec, plan, group, [r["date"] for r in page])
        out = {"result_id": result_id, "which": which, "total": len(rows), "offset": offset, "returned": len(page), **({"read_now": read_now} if read_now else {}), **({"sorted_by": sorted_by} if sorted_by else {}),
               "columns": [{"label": c.label, "what": R.value(c.value), "unit": UNIT.get(k, "")} for c, k in zip(ev.measure.columns, kinds_)], "rows": page}
        if group:
            out["group"] = group
        if label:
            out["outcome_means"] = R.condition(measure.outcome) if isinstance(measure, S.Frequency) else {"a_first": R.reaches(measure.a), "b_first": R.reaches(measure.b)} if isinstance(measure, S.Race) else None
        return self._marked({**out, **_more(len(rows), offset, len(page))}, stale)

    def tool_get_bars(self, symbol: str, date: str, start: str | None = None, end: str | None = None, step_minutes: int | None = None) -> dict:
        import polars as pl
        sym = str(symbol).strip().upper()
        inst = self.instruments()
        if sym not in inst and self._futures_symbol(sym):
            # V13 (hook P7): a futures root, a dated contract or BTC: its bars of one trade date, from strata.futures
            got = _ft().bars(self.store, sym, str(date).strip()[:10], start, end, _int(step_minutes, "step_minutes", 1, 60, 5))
            if "error" in got:
                raise ToolError(got["error"]["kind"], got["error"]["message"])
            return got
        if sym not in inst:
            raise ToolError("invalid_arguments", f"{sym} is not stored. The stored instruments are {', '.join(inst)}.")
        try:
            d = datetime.strptime(str(date).strip()[:10], "%Y-%m-%d").date()
        except ValueError:
            raise ToolError("invalid_arguments", f"`date` is written YYYY-MM-DD, not {date!r}.") from None
        step = _int(step_minutes, "step_minutes", 1, 390, 5)
        try:
            a, b = S.At.model_validate(start or "open"), S.At.model_validate(end or "close")
        except ValidationError as e:
            raise ToolError("invalid_arguments", "`start` and `end` are moments of the session, written like \"10:30\", \"open\" or \"close\".", explain(e, start or end)) from None
        day = S.Study(symbol=sym, period=S.Period(start=d, end=d), measure=S.Rows(columns=[S.Column(label=n, value=S.SessionValue(type=n)) for n in ("open", "high", "low", "close", "volume")]
                                                                                    + [S.Column(label="previous close", value=S.SessionValue(type="close", day=-1))]))
        got = self.runner.run("rows", {"plan": RS.plan_json(day)}, self.limits.study_seconds)
        facts = ((got.get("measure") or {}).get("rows") or [None])[0]
        if not facts:
            raise ToolError("not_found", f"{d} is not a stored {sym} session (a weekend, a holiday, or outside {inst[sym]['daily_bars']['first']} to {inst[sym]['daily_bars']['last']}).")
        if not got.get("agree"):
            raise ToolError("unconfirmed", "The two calculations do not agree on this session's figures, so they are withheld.",
                            _places_in_words(got.get("differences"), "the session's figures"))
        from strata.core import calendar as C
        close = C.parse_hhmm(C.session_close_time(d).strftime("%H:%M"))
        f, t = V.minute_on(a, d, close), V.minute_on(b, d, close)
        session = dict(zip(("open", "high", "low", "close", "volume", "previous_close"), [_cell(x, V.VOLUME if i == 4 else V.PRICE) for i, x in enumerate(facts["values"])]))
        session.update({"date": str(d), "closes_at": V.hhmm(close)})
        out: dict = {"symbol": sym, "session": session, "step_minutes": step, "bars": []}
        bars = self.store.read_minutes(sym, d, d)
        if bars.is_empty():
            out["note"] = f"No one-minute bars are stored for {sym} on {d} (they begin on {(inst[sym].get('one_minute_bars') or {}).get('first', 'no date')}); only the session's own figures are shown."
            return out
        if f is None or t is None or f >= t:
            raise ToolError("invalid_arguments", f"The window from {start or 'open'} to {end or 'close'} holds no part of the session of {d} (09:30 to {V.hhmm(close)} New York time).")
        local = pl.col("ts").dt.convert_time_zone(S.NY)
        bars = bars.with_columns((local.dt.hour().cast(pl.Int32) * 60 + local.dt.minute().cast(pl.Int32)).alias("m")).filter((pl.col("m") >= f) & (pl.col("m") < t))
        bars = bars.with_columns((((pl.col("m") - f) // step) * step + f).alias("b")).group_by("b", maintain_order=True).agg(
            pl.col("open").first(), pl.col("high").max(), pl.col("low").min(), pl.col("close").last(), pl.col("volume").sum()).sort("b")
        if bars.height > self.limits.bars_per_call:
            raise ToolError("limit", f"That is {bars.height} bars; one call returns at most {self.limits.bars_per_call}. Use a larger `step_minutes` or a shorter window.")
        out["bars"] = [{"time": V.hhmm(int(r["b"])), "open": round(r["open"], 4), "high": round(r["high"], 4), "low": round(r["low"], 4), "close": round(r["close"], 4), "volume": int(r["volume"] or 0)}
                       for r in bars.iter_rows(named=True)]
        out["note"] = "Times are New York time and mark the start of each bar. The session's close is the official close, which can differ by a cent or two from the last bar's."
        return out

    # ------------------------------------------------------------------ a chart
    def tool_chart_data(self, result_id: str, group: str | None = None, measure: int | None = None) -> dict:
        rec = self.results.load(result_id)
        if rec.get("status") == "withheld":
            raise ToolError("unconfirmed", "This result is withheld: there is no confirmed figure to draw.")
        if _is_future(rec):
            got = _ft().chart(rec)
            if "rows" in got:  # a table: as many of its rows as one answer holds, and how many there are
                page, total = _fits(got["rows"][:self.limits.rows_per_call]), len(got["rows"])
                got.update({"total": total, "returned": len(page), "rows": page, **({"more": f"{total - len(page):,} more rows by date: `get_rows` gives them, or the largest."} if total > len(page) else {})})
            return got
        if rec.get("kind") != "study":
            return {"result_id": result_id, **{k: v for k, v in _backtest().chart(rec).items() if k != "result_id"}}
        rec, plan = self._measure_of(rec, S.Study.model_validate(rec["plan"]), measure)
        raw = (rec.get("_raw") or {}).get("first") or {}
        title = rec.get("reading") or ""
        if not group and raw.get("groups"):
            return {"result_id": result_id, "title": title, **_bars_of([(g.label, r.get("measure") or {}) for g, r in zip(plan.groups, raw["groups"])], [g.measure or plan.measure for g in plan.groups])}
        if not group and raw.get("split"):
            return {"result_id": result_id, "title": title, **_bars_of([(str(r["group"]), r.get("measure") or {}) for r in raw["split"]], [plan.measure] * len(raw["split"]))}
        m, _, _, _, measure = self._block(rec, plan, group)
        return {"result_id": result_id, "title": title, **_chart_of(m, measure)}

    # ------------------------------------------------------------------ what is already known
    def _db(self) -> sqlite3.Connection | None:
        p = Path(self.db_path)
        if not p.is_file():
            return None
        con = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=2.0)
        con.row_factory = sqlite3.Row
        return con

    def tool_list_research(self, kind: str | None = None, search: str | None = None, limit: int | None = None) -> dict:
        kind = _choice(kind, "kind", ("all", "result", "strategy", "backtest", "study", "finding"), "all")
        limit = _int(limit, "limit", 1, self.limits.list_per_call, 20)
        needle = _text(search, 200).strip().lower()
        items: list[dict] = []
        if kind in ("all", "result"):
            for h in self.results.heads(None):  # every stored result (V13: not only the 500 most recent)
                word = ("futures " if h.get("asset_class") == "future" else "") + ("study result" if h.get("kind") == "study" else "backtest result")
                item = {"ref": f"result:{h.get('result_id')}", "kind": word, "when": h.get("created"), "title": "", "question": _text(h.get("question"), 200),
                        "reading": h.get("reading"), "status": h.get("status"),  # the reading is searched and not listed
                        # a withheld result's stored headline may hold values (one stored by older code did): never listed
                        "summary": WITHHELD_SUMMARY if h.get("status") == "withheld" else h.get("headline")}
                items.append(item)
        con = self._db()
        if con is not None:
            try:
                if kind in ("all", "strategy"):
                    for r in con.execute("SELECT id, name, symbol, notes, updated_at FROM strategies ORDER BY updated_at DESC LIMIT 200"):
                        items.append({"ref": f"strategy:{r['id']}", "kind": "saved strategy", "when": r["updated_at"], "title": r["name"], "summary": f"{r['symbol']}" + (f": {r['notes']}" if r["notes"] else "")})
                for k, word in (("backtest", "backtest run"), ("study", "study run")):
                    if kind in ("all", k):
                        for r in con.execute("SELECT id, name, summary, finished_at FROM runs WHERE kind = ? AND status = 'done' ORDER BY created_at DESC LIMIT 300", (k,)):
                            items.append({"ref": f"run:{r['id']}", "kind": word, "when": r["finished_at"], "title": r["name"], "summary": _run_summary(k, r["summary"])})
                if kind in ("all", "finding"):
                    for r in con.execute("SELECT id, symbol, statement, evidence, created_at FROM findings ORDER BY id DESC LIMIT 200"):
                        items.append({"ref": f"finding:{r['id']}", "kind": "finding", "when": r["created_at"], "title": f"{r['symbol']} ({r['evidence']})", "summary": r["statement"]})
            finally:
                con.close()
        if needle:  # a result is found by its name too, which only its plan says (each file is read for it once)
            items = [i for i in items if needle in json.dumps(i, default=str).lower() or needle in self._name_of(i).lower()]
        items.sort(key=lambda i: str(i.get("when") or ""), reverse=True)
        for i in items:
            i["title"], i["summary"] = _text(i.get("title"), 200), _text(i.get("summary"), 400)
        shown = items[:limit]
        for i in shown:  # name and staleness only for the results returned: worked out from each record once per process
            reading = _text(i.pop("reading", ""), 200)
            if str(i.get("ref") or "").startswith("result:"):
                i["title"] = self._name_of(i) or i["question"] or reading
                try:
                    i["stale"] = self._stale_of_id(i["ref"][7:])
                except Exception:  # noqa: BLE001  (a record that cannot be read is listed without it, never hidden)
                    i["stale"] = None
        return {"total": len(items), "returned": len(shown), "items": shown, "next": "get_research with a `ref` shows one of these in full."
                + (" An item whose `stale` is not null is not what would be calculated now: `stale.reasons` says why, and only the levels affected "
                   "and data can change its figures. Running its plan again stores a new result beside it." if any(i.get("stale") for i in shown) else "")}

    def _name_of(self, item: dict) -> str:
        """The name of a listed result; "" for another kind of item and for a record that cannot be read."""
        ref = str(item.get("ref") or "")
        try:
            return _title_at(self.results._path(ref[7:])) if ref.startswith("result:") else ""
        except Exception:  # noqa: BLE001
            return ""

    def _stale_of_id(self, rid: str) -> dict | None:
        return stale_with_level(self.results._path(rid), self.store)

    def tool_get_research(self, ref: str) -> dict:
        kind, _, rid = str(ref).strip().partition(":")
        if kind == "result" or (not rid and RESULT_ID.match(kind)):
            return self.tool_get_result(rid or kind)
        if kind not in ("strategy", "run", "finding") or not re.fullmatch(r"[0-9a-zA-Z_-]{1,40}", rid):
            raise ToolError("not_found", f"{ref!r} is not a reference from list_research (they look like result:1a2b3c4d5e6f, run:..., strategy:..., finding:12).")
        con = self._db()
        if con is None:
            raise ToolError("not_found", "The application has no saved research yet.")
        try:
            if kind == "strategy":
                r = con.execute("SELECT * FROM strategies WHERE id = ?", (rid,)).fetchone()
                if r is None:
                    raise ToolError("not_found", f"There is no saved strategy {rid!r}.")
                return {"ref": ref, "kind": "saved strategy", "name": r["name"], "symbol": r["symbol"], "notes": r["notes"], "tags": json.loads(r["tags"] or "[]"), "updated": r["updated_at"],
                        "settings": _strategy_brief(json.loads(r["config"] or "{}")), "note": "This is a strategy saved in the application's own format. To test it or a variant, write it as a backtest plan."}
            if kind == "finding":
                r = con.execute("SELECT * FROM findings WHERE id = ?", (rid,)).fetchone()
                if r is None:
                    raise ToolError("not_found", f"There is no finding {rid!r}.")
                return {"ref": ref, "kind": "finding", "symbol": r["symbol"], "statement": r["statement"], "evidence": r["evidence"], "figures": json.loads(r["numbers"] or "{}"),
                        "period": [r["period_start"], r["period_end"]], "tags": json.loads(r["tags"] or "[]"), "created": r["created_at"], "run": f"run:{r['run_id']}" if r["run_id"] else None}
            r = con.execute("SELECT * FROM runs WHERE id = ?", (rid,)).fetchone()
            if r is None:
                raise ToolError("not_found", f"There is no run {rid!r}.")
            cfg = json.loads(r["config"] or "{}")
            out = {"ref": ref, "kind": f"{r['kind']} run", "name": r["name"], "status": r["status"], "finished": r["finished_at"], "engine_version": r["engine_version"],
                   "synthetic_data": bool(r["synthetic"]), "figures": _numbers_only(json.loads(r["summary"] or "{}")),
                   "note": "A run made in the application before the plan tools existed: its figures were not calculated from a plan. "
                           + ("get_trades lists its trades." if r["kind"] == "backtest" else "")}
            if r["kind"] == "backtest":
                out["strategies"] = [_strategy_brief(s) for s in (cfg.get("strategies") or [])[:4]]
            return out
        finally:
            con.close()

    # ------------------------------------------------------------------ trades of a backtest
    def _trades(self, ref: str) -> tuple[list[dict], dict]:
        kind, _, rid = str(ref).strip().partition(":")
        if not rid:
            kind, rid = "result", kind
        if kind == "result":
            rec = self.results.load(rid)
            if rec.get("kind") != "backtest":
                raise ToolError("invalid_arguments", "This is a study result: the sessions behind it are listed by get_rows.")
            return rec.get("_trades") or [], rec
        if kind != "run" or not RESULT_ID.match(rid):
            raise ToolError("not_found", f"{ref!r} names no backtest. Give the `result_id` of a run_backtest call, or a `run:...` reference from list_research.")
        p = Path(self.runs_dir) / rid / "trades.json"
        if not p.is_file():
            raise ToolError("not_found", f"No trades are stored for run {rid!r}.")
        return json.loads(p.read_text()), {}

    def tool_get_trades(self, result_id: str, which: str | None = None, sort: str | None = None, offset: int | None = None, limit: int | None = None) -> dict:
        trades, rec = self._trades(result_id)
        if _is_future(rec):
            if rec.get("status") == "withheld":
                raise ToolError("unconfirmed", "This futures backtest is withheld: its two calculations do not agree, so its trades are not an answer. get_result says why.")
            which = _choice(which, "which", ("all", "winners", "losers", "ambiguous"), "all")
            sort = _choice(sort, "sort", ("date", "date_desc", "best", "worst"), "date")
            out = _ft().trades(rec, which, {"best": "-pnl", "worst": "pnl"}.get(sort, "entry"), _int(offset, "offset", 0, 1_000_000, 0),
                               _int(limit, "limit", 1, self.limits.rows_per_call, 50))
            if sort == "date_desc":  # the same list from its end: a page of it holds at most 500 trades, so the last ones are asked for by their place
                end = max(0, out["total"] - out["offset"])
                n = min(end, _int(limit, "limit", 1, self.limits.rows_per_call, 50))
                out["items"] = _ft().trades(rec, which, "entry", end - n, n)["items"][::-1] if n else []
            out["items"] = _fits(out["items"])
            return self._marked({**out, **_more(out["total"], out["offset"], len(out["items"])), "which": which, "sort": sort,
                                 "columns": "pnl, costs, mfe and mae are dollars for the whole position after costs; times are UTC."}, self._stale(rec))
        which = _choice(which, "which", ("all", "winners", "losers"), "all")
        sort = _choice(sort, "sort", ("date", "date_desc", "best", "worst"), "date")
        offset = _int(offset, "offset", 0, 1_000_000, 0)
        limit = _int(limit, "limit", 1, self.limits.rows_per_call, 50)
        rows = [t for t in trades if which == "all" or (t.get("pnl") or 0) > 0 and which == "winners" or (t.get("pnl") or 0) <= 0 and which == "losers"]
        if sort in ("best", "worst"):
            rows = sorted(rows, key=lambda t: (t.get("pnl") or 0), reverse=sort == "best")
        elif sort == "date_desc":
            rows = rows[::-1]
        page = _fits([_trade_row(t) for t in rows[offset:offset + limit]])
        out = {"result_id": result_id, "which": which, "total": len(rows), "offset": offset, "returned": len(page), "trades": page,
               "columns": "pnl and the cash figures are dollars for the whole position, after costs; prices are per share (x100 for one contract). " + exit_kinds_words(trades) + "."}
        out.update(_more(len(rows), offset, len(page)))
        if rec.get("status") == "withheld":
            return _unconfirmed({"result_id": result_id, "which": which, "sort": sort, "offset": offset, "limit": limit},
                                {k: v for k, v in out.items() if k not in ("result_id", "which", "offset")}, rec)
        return self._marked(out, self._stale(rec) if rec else self._run_stale(result_id))

    def tool_get_trade(self, result_id: str, trade: int) -> dict:
        trades, rec = self._trades(result_id)
        n = _int(trade, "trade", 1, 10_000_000, 1)
        if _is_future(rec):
            if rec.get("status") == "withheld":
                raise ToolError("unconfirmed", "This futures backtest is withheld: its two calculations do not agree, so its trades are not an answer. get_result says why.")
            got = _ft().trade(rec, n)
            if "error" in got:
                raise ToolError("not_found", f"This futures backtest has no trade number {n}; get_trades lists its trades.")
            return self._marked(got, self._stale(rec))
        t = next((x for x in trades if x.get("id") == n), None)
        withheld = rec.get("status") == "withheld"
        if withheld:
            # V11, after the evaluation: the range of a withheld backtest's trade numbers is its count of trades, a withheld value.
            # A number it does not have is answered in the same shape as one it has, with the trade null under `unconfirmed`, so
            # that nothing at the top level tells whether the number exists.
            return _unconfirmed({"result_id": result_id, "trade_number": n}, {"trade": None if t is None else _trade_full(t)}, rec)
        if t is None:
            if not trades:
                raise ToolError("not_found", f"This backtest has no trade number {n}: it has no trades.")
            raise ToolError("not_found", f"This backtest has no trade number {n}; its trades are numbered 1 to {len(trades)}.")
        return self._marked({"result_id": result_id, "trade": _trade_full(t)}, self._stale(rec) if rec else self._run_stale(result_id))

    # V13: accounts with rules over a trade path or a stored backtest's trades (strata.account); they read stored results only
    def tool_account_simulate(self, **kw) -> dict:
        from strata.account import tools as AT
        return AT.account_simulate(self, **kw)

    def tool_account_pass_rate(self, **kw) -> dict:
        from strata.account import tools as AT
        return AT.account_pass_rate(self, **kw)

    def tool_account_monte_carlo(self, **kw) -> dict:
        from strata.account import tools as AT
        return AT.account_monte_carlo(self, **kw)

    # V13: the research lab (strata.lab.tools) as ONE tool with an `action`, so that its seven functions cost the tool list one
    # entry; each action's arguments are checked against that function's own schema (lab.tools.LAB_TOOLS). The holdout is not an action.
    def tool_lab(self, action: str, **kw) -> dict:
        from strata import own_lab as OL
        from strata.lab import tools as LT
        from strata.lab.investigate import LabError
        if action not in LAB_ACTIONS:
            raise ToolError("invalid_arguments", f"`action` is one of: {', '.join(LAB_ACTIONS)}.")
        what = LAB_WORK.get(action)  # V14 (A16): what calculates is in the list of what Strata is doing. It runs in this process, bounded by the
        # investigation's seconds, and nothing in it looks for a stop
        title = f"Lab {what}: {_text(kw.get('name') or kw.get('family'), 60)}"
        with self.working("lab", title, can_stop=False) if what else contextlib.nullcontext():
            # where the lab's record is closed, new research goes into the owner's own beside it and is counted with it
            lab = OL.for_action(LT.lab_for(self), action, kw)
            needs = next(t for t in LT.LAB_TOOLS if t["name"] == f"lab_{action}")["parameters"].get("required", [])
            if action in ("start", "run_family", "validate") and all(kw.get(k) not in (None, "") for k in needs):  # what the call itself lacks is said first, below
                try:
                    OL.prices(lab)
                except LabError as e:
                    raise ToolError("no_data", e.message) from None
            out = LT.call(lab, f"lab_{action}", kw)
            if isinstance(out, dict) and "error" in out:
                e = out["error"]
                from strata.core import disk
                if e.get("kind") == "internal" and (why := disk.refuses(self.store.root.parent, sure=True)):
                    raise ToolError("disk", disk.sentence(why))  # the lab's own files say only that something failed; they are not edited (their code is stamped into the record)
                said = str(e.get("message", "the lab refused")).replace(f"`lab_{action}`", f'`lab` (action "{action}")')
                raise ToolError(e.get("kind", "invalid_arguments"), said, e.get("problems"), e.get("hint", ""))
        return out


# ----------------------------------------------------------------------------- what is handed over of a WITHHELD result
# V11, after the evaluation. A withheld result is not an answer. Its top level holds only what is free of the values that
# the run or either calculation produced: what the plan asked (the reading, its parts, assumptions, conventions), the
# headline (built again from the check by strata.plan.result every time, so a record stored by older code is said in the
# same words), why it is withheld in words, and what to do next. Every value (counts of sessions or trades, figures of
# either calculation, the differences with their values, the failed checks' details and examples, notes that hold a
# number) is under ONE key, `unconfirmed`, whose first field says what it is. The stored record is unchanged.
def stale_with_level(path: Path, store=None, rec: dict | None = None) -> dict | None:
    """`stale` of the record stored at `path`, with its `level` (plan/affected.py says what each level means); the record is only read."""
    from strata.plan import affected as AF
    return AF.stale_of_facts(AF.facts_of(path, rec, store), store)


STALE_NEXT = ("`stale` is not null: what calculates this result, or what it was calculated on, is not what it was (`stale.reasons` says which, and "
              "what of it may differ; `stale.level`: affected and data can change its figures, recheck and report cannot, older says only that an "
              "earlier engine made it, or the result its days come from). Say so when you report it. Its figures are those stored; running its plan again stores a new result "
              "beside this one, which is never changed (where `stale.can_rerun` is false it would say the same again).")
WITHHELD_SUMMARY = "Withheld as unconfirmed: a check of this result failed, so it has no figure. get_research says why."
UNCONFIRMED = ("Values of a result that failed its checks. They are not an answer: do not report them as one. They are here only to look "
               "into the failure.")
WITHHELD_NEXT = ("Tell the user that this result is withheld as unconfirmed, and why (`check` says it in words). Report no value from "
                 "`unconfirmed`, and no figure worked out from them, as an answer.")
# V12: a backtest withheld because recorded prices its trades were held through were never downloaded. Nothing is wrong with
# the plan, and there is a way out that only the user can take (the fetch uses the data provider's key, which no AI client
# is given): the result's page offers it, and so does the command line. `{id}` is the result's id.
MISSING_NEXT = ("This one is withheld because recorded prices are missing from the store, not because the plan is wrong (`missing_prices` "
                "says how many). Tell the user that the page of this result in Strata offers to fetch exactly those prices from the data "
                "provider and run the plan again, and that `strata fill-result {id}` does the same from a terminal. You cannot fetch them "
                "yourself. Never put a theoretical price or another contract in their place.")
# the same cause, on a tool server started on another results folder or store than the application's: the application's page and
# command look in its own folders, so they would not find this result
MISSING_NEXT_ELSEWHERE = ("This one is withheld because recorded prices are missing from the store, not because the plan is wrong "
                          "(`missing_prices` says how many). Only the user can have them fetched from the data provider, with Strata's "
                          "collector; this tool server keeps its results or its data in another folder than the application, whose page and "
                          "`strata fill-result` command would not find this result. Tell the user which prices are missing. You cannot "
                          "fetch them yourself. Never put a theoretical price or another contract in their place.")
# recorded prices are missing AND another check failed: fetching is needed, and is not enough
MISSING_ALSO = ("Recorded prices are also missing from the store (`missing_prices` says how many), but another check failed as well, so "
                "fetching them would not by itself make this result an answer: report both. Never put a theoretical price or another "
                "contract in their place.")


def _has_digit(text: Any) -> bool:
    return any(ch.isdigit() for ch in str(text))


def _withheld_brief(rec: dict, fetch_here: bool = True) -> dict:
    """What a model is shown of a withheld result. `fetch_here`: whether the application's fetch of missing prices can find this
    result (`Toolkit._fetch_here`)."""
    study = rec.get("kind") == "study"
    chk = rec.get("check") if isinstance(rec.get("check"), dict) else {}
    out: dict = {k: rec.get(k) for k in ("result_id", "kind", "status", "reading", "parts", "assumptions", "conventions")}
    out["headline"] = RS.withheld_headline(rec)
    notes = [str(n) for n in rec.get("notes") or [] if str(n).strip()]
    out["notes"] = [n for n in notes if not _has_digit(n)]
    check: dict = {"method": _method_of(rec), "agree": False}
    un: dict = {"what_this_is": UNCONFIRMED}
    if study:
        diffs, total = RS.withheld_differences(rec)
        check["differ_in"] = RS.withheld_reasons(rec)
        check["differences_total"] = total
        for k in ("sessions", "conditions", "selected", "not_evaluable", "figures"):
            un[k] = rec.get(k)
        if rec.get("more"):
            un["measure"] = rec.get("measure")
            un["more"] = [{k: m.get(k) for k in ("measure", "status", "headline", "figures", "notes", "check")} for m in rec["more"] if isinstance(m, dict)]
        un["differences"] = diffs
        un["differences_total"] = total
    else:
        check["failed"] = RS.withheld_reasons(rec)
        for k in ("prices", "period", "entries"):
            un[k] = rec.get(k)
        un["figures"] = rec.get("unconfirmed_figures") or rec.get("figures") or {}
        un["checks"] = [{k: c.get(k) for k in ("name", "checked", "failed", "detail", "examples")} for c in RS.failed_checks(rec)]
    # a note that holds a number is a value of the run: with the values (a record stored by older code kept it in `notes`)
    un["notes"] = list(rec.get("unconfirmed_notes") or []) + [n for n in notes if _has_digit(n)]
    out["check"] = check
    out["unconfirmed"] = un
    out["next"] = WITHHELD_NEXT
    cov = rec.get("coverage") if isinstance(rec.get("coverage"), dict) else {}
    if not study and isinstance(cov.get("pairs_missing"), int) and cov["pairs_missing"] > 0:
        # the store's gaps (which contracts on which sessions), not values of the withheld run
        out["missing_prices"] = {"contract_days": cov["pairs_missing"], "trades_held_through_them": cov.get("trades_affected"),
                                 "first": [f"{m[0]} {m[1]}" for m in (cov.get("missing") or [])[:5] if isinstance(m, (list, tuple)) and len(m) >= 2],
                                 "what_a_contract_day_is": "one option contract on one trading day"}
        if not _missing_only(rec):
            out["next"] = WITHHELD_NEXT + " " + MISSING_ALSO
        elif fetch_here:
            out["next"] = WITHHELD_NEXT + " " + MISSING_NEXT.format(id=rec.get("result_id") or "<result id>")
        else:
            out["next"] = WITHHELD_NEXT + " " + MISSING_NEXT_ELSEWHERE
    return out


def _coverage_of(rec: dict) -> dict:
    """What the audit of a confirmed or empty backtest covered, from the record's own checks: every trade is audited against
    the plan, but stored option prices are read for a sample of at most 200 trades spread over the period (strata.plan.audit,
    SAMPLE), and for none when the prices are theoretical.

    V11, after the evaluation: also on how many trades the strikes, and the expirations, were checked, each its check's own
    `checked`. The audit counts a trade there (never a leg) only when it checked every leg of it. Strikes that need the
    listed chain are checked on the sample only (a delta strike on recorded intraday prices by the delta its price gives, V14),
    while a strike set in dollars from another leg is checked on every trade without reading prices. The listed
    expirations are read for every trade on recorded intraday prices, for the sample on end-of-day prices, and for none on
    theoretical prices (an exact date is checked on every trade). None for a check the record does not hold."""
    chk = rec.get("check") if isinstance(rec.get("check"), dict) else {}

    def checked(name: str) -> int | None:
        c = next((c for c in chk.get("checks") or [] if isinstance(c, dict) and c.get("name") == name), None)
        return None if c is None else int(c.get("checked") or 0)
    theoretical = (rec.get("prices") or {}).get("used") == "modeled"
    trades = (rec.get("entries") or {}).get("trades")
    if not isinstance(trades, int):
        trades = (rec.get("figures") or {}).get("trades") or 0
    read = (checked("prices") or 0) if not theoretical else 0
    return {"trades": int(trades), "prices_read_for": read, "prices": "theoretical" if theoretical else "recorded",
            "strikes_checked": checked("strikes"), "expirations_checked": checked("expirations")}


TRADES_WITHHELD = ("This backtest is withheld as unconfirmed: an independent check of its trades failed. What was asked of its trades is under "
                   "`unconfirmed` so that the failed check can be looked into. Do not report them, or any figure worked out from them, as a result.")
# V11, after the evaluation: the warning of a backtest withheld because its two calculations of the entry moments disagree. It
# was never run and has no trades, so no check of its trades failed. No digit in either warning.
TRADES_WITHHELD_MOMENTS = ("This backtest is withheld as unconfirmed: its two calculations of the entry moments disagree, so nothing was run and it "
                           "has no trades. Do not report anything under `unconfirmed`, or any figure worked out from it, as a result.")


CONFIG_CHECK = "the engine configuration read back equals the plan"  # strata.plan.backtest: present only when a configuration was compiled


def _moments_withheld(rec: dict) -> bool:
    """Whether a backtest is withheld because its two calculations of the entry moments disagree (then nothing was run)."""
    return rec.get("status") == "withheld" and any(c.get("name") == RS.MOMENTS_CHECK for c in RS.failed_checks(rec))


def _with_page(out: dict, rec: dict) -> dict:
    """A result's answer with `page`: the address of its result page, the page every figure quoted from it must be on. A withheld
    result gives no figure to quote and keeps its fixed shape (`_withheld_brief`)."""
    rid = rec.get("result_id")
    if not isinstance(out, dict) or not isinstance(rid, str) or not rid or rec.get("status") == "withheld":
        return out
    return {**out, "page": f"/r/{rid}"}


def _unconfirmed(asked: dict, values: dict, rec: dict) -> dict:
    """The trades of a withheld backtest can be looked at (that is how a failed check is understood), but never as a result
    (V11, after the evaluation): the top level holds only what holds no value (the result's id, its status, the warning and
    what was asked), and the trades, their number and every other value are under `unconfirmed`, as in _withheld_brief. The
    warning is chosen by the failed check of the record, never by its values."""
    return {"result_id": asked.get("result_id"), "status": "withheld", "warning": TRADES_WITHHELD_MOMENTS if _moments_withheld(rec) else TRADES_WITHHELD,
            **{k: v for k, v in asked.items() if k != "result_id"}, "unconfirmed": {"what_this_is": UNCONFIRMED, **values}}


def _places_in_words(differences: Any, what: str) -> list[dict]:
    """Where two calculations differ, as error problems in plain words with none of their values (V11, after the evaluation:
    the differences themselves carry both calculations' values, which are withheld). `what` names what a difference in the
    measure is a difference in."""
    said = [RS.difference_in_words(d, what) for d in differences or [] if isinstance(d, dict)]
    return [{"path": what, "message": m} for m in dict.fromkeys(said)]


def _method_of(rec: dict) -> Any:
    """How a result was checked, in the words of the current code (V11, after the evaluation). A backtest's method is not
    read from the record: a record stored by older code holds an older sentence, which said the trades were checked against
    the stored prices (they are read for a sample). A backtest withheld because its two calculations of the entry moments
    disagree was not run: its method says only that. So was one with no entry moment left to trade, known by what its record
    holds, whatever code stored it: the comparison of the entry moments and no read-back of an engine configuration. A
    study's method is the one it was stored with."""
    chk = rec.get("check") if isinstance(rec.get("check"), dict) else {}
    if rec.get("kind") != "backtest":
        return chk.get("method")
    try:
        from strata.plan import backtest as B
    except ImportError:
        return chk.get("method")
    if _moments_withheld(rec):
        return B.METHOD_MOMENTS
    names = {c.get("name") for c in chk.get("checks") or [] if isinstance(c, dict)}
    return B.METHOD_EMPTY if RS.MOMENTS_CHECK in names and CONFIG_CHECK not in names else B.METHOD


def _ft_plan_json(node) -> dict:
    from strata.futures import plan as _fp
    return _fp.plan_json(node)


def _backtest():
    """The backtest runner, loaded when first needed (a study never pays for the engine's imports)."""
    try:
        from strata.plan import backtest
    except ImportError as e:
        raise ToolError("unsupported", f"Backtest plans cannot be run by this build ({e}).") from None
    return backtest


# ----------------------------------------------------------------------------- shaping stored things for a reader
def _numbers_only(d: dict) -> dict:
    return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in d.items() if isinstance(v, (int, float, str)) and not isinstance(v, bool)}


def _run_summary(kind: str, summary: str | None) -> str:
    try:
        s = json.loads(summary or "{}")
    except ValueError:
        return ""
    if kind == "backtest" and "net_pnl" in s:
        return f"{int(s.get('trades') or 0)} trades, net P&L ${s['net_pnl']:,.0f}, win rate {100 * (s.get('win_rate') or 0):.1f}%"
    if kind == "study" and s.get("n") is not None:
        p = s.get("probability")
        return f"{s.get('n')} sessions" + (f", {100 * p:.1f}%" if isinstance(p, (int, float)) else "")
    return ""


def _strategy_brief(cfg: dict) -> dict:
    legs = [{"side": l.get("side"), "right": {"C": "call", "P": "put"}.get(l.get("right"), l.get("right")), "quantity": l.get("quantity"), "days_to_expiration": l.get("dte"),
             "strike": l.get("strike")} for l in cfg.get("legs") or [] if l.get("kind", "option") == "option"]
    return {"name": cfg.get("name"), "symbol": cfg.get("symbol"), "legs": legs, "exits": {k: v for k, v in (cfg.get("exit") or {}).items() if isinstance(v, dict) and v.get("enabled")}}


def _leg_brief(l: dict) -> dict:
    return {"side": l.get("side"), "right": {"C": "call", "P": "put"}.get(l.get("right"), l.get("right")), "strike": l.get("strike"), "expiration": l.get("expiration"),
            "contracts": l.get("contracts"), "entry_price": l.get("entry_price"), "exit_price": l.get("exit_price")}


# V12: how a trade's exit was really made, said with every trade. A delayed exit is never to be reported as made on time.
EXIT_KINDS = ("`exit_kind`: on_time = closed at the planned time at {on_time}; reach_not_recorded = closed by a target or stop of a result that does "
              "not say when its level was reached: never call it on time; older_trade = closed at the price of an earlier trade "
              "because the contract had not traded in that minute: at the planned time, or, where `exit_later_than_planned` is true, at "
              "the session's close because no recent trade was recorded at the planned time or after it; delayed = closed later than "
              "planned, at the first recent trade; settlement = settled at expiration, not at a trade; unavailable = no exit price (in "
              "none of the figures); `exit_late` = a target or stop carried out after the minute its level was reached because a leg had "
              "not traded: say when it was reached and how much later it was carried out (`exit_words`). A target or stop of a result made "
              "before engine 7.2.3 has no record of when its level was reached: say only when it was carried out, as `exit_words` does. "
              "`exit_words` that begin \"stop reached\" or \"target reached ... never carried out\" = a price rule met on last known prices "
              "that was never carried out (engine 7.2.4): say it. Never describe a delayed, "
              "settled or older_trade exit as made at the planned time at that minute's price")
ON_TIME_RECORDED = "a trade recorded in that minute"
# a record made before engine 7.1.0 does not hold how old each price was: its on-time exits are within five minutes, no nearer
ON_TIME_OLDER_RECORD = ("the contract's last trade of the five minutes before (this result was made before each price's age was "
                        "recorded, so no exit of it is known to be at a trade of that very minute)")


def exit_kinds_words(trades: list[dict]) -> str:
    """The legend of `exit_kind` for a result's trades, in the words that are true of that record."""
    from strata.plan import insight as IN
    recorded = any(t.get("exit_kind") in IN.EXIT_LABELS for t in trades)
    return EXIT_KINDS.format(on_time=ON_TIME_RECORDED if recorded or not trades else ON_TIME_OLDER_RECORD)


PAGE_CHARS = 50_000  # a page of trades or sessions ends here too (V14): Claude Code cuts a longer answer of a tool short, in the middle of a trade


def _fits(rows: list) -> list:
    """The rows from the first on that one answer has room for: at least one."""
    size = 0
    for i, r in enumerate(rows):
        size += len(json.dumps(r, default=str)) + 1
        if i and size > PAGE_CHARS:
            return rows[:i]
    return rows


def _more(total: int, offset: int, given: int) -> dict:
    left = total - offset - given
    return {"more": f"{left} more: call again with offset {offset + given}."} if given and left > 0 else {}


def _trade_row(t: dict) -> dict:
    """One trade of get_trades: the brief, how its exit was made, and a mark on an exit that was closed at the session's close
    later than planned (an "older_trade" exit that was not at the planned time)."""
    from strata.plan import insight as IN
    row = {**_trade_brief(t), "exit_kind": _exit_kind(t), "exit_words": IN.exit_words(t)}
    if IN.closed_late(t):
        row["exit_later_than_planned"] = True
    late = IN.late_exit(t)
    if late:  # a target or stop that waited for a leg (engine 7.2.3): when it was reached and which leg had not traded (users r1 A2)
        row["exit_late"] = late
    unf = IN.unfilled_exit(t)
    if unf:  # a target or stop reached on last known prices and never carried out (engine 7.2.4, review 2 E2-4)
        row["exit_unfilled"] = unf
    return row


def _exit_kind(t: dict) -> str:
    from strata.plan import insight as IN
    return IN.exit_kind(t)[0]


def _trade_brief(t: dict) -> dict:
    from strata.plan import insight as IN
    return {"trade": t.get("id"), "entry": t.get("entry_time"), "exit": t.get("exit_time"), "exit_reason": IN.exit_rule(t) or None, "units": t.get("units"),
            "pnl": round(t.get("pnl") or 0.0, 2), "entry_underlying": t.get("entry_spot"), "exit_underlying": t.get("exit_spot"),
            "legs": [f"{l.get('side')} {l.get('contracts')} {l.get('expiration')} {l.get('strike'):g} {'call' if l.get('right') == 'C' else 'put'} @ {_px(l.get('entry_price'))} -> {_px(l.get('exit_price'))}"
                     for l in t.get("legs") or [] if l.get("kind", "option") == "option"]}


def _px(v: Any) -> Any:
    """A price per share as it is stored, without the noise of binary fractions (0.029099999999999997 is 0.0291)."""
    return float(f"{v:.6g}") if isinstance(v, float) else v


def _trade_full(t: dict) -> dict:
    keep = ("id", "entry_time", "exit_time", "exit_reason", "units", "entry_cash", "exit_cash", "commissions", "slippage", "gross_pnl", "pnl", "max_loss", "max_profit",
            "max_risk", "entry_spot", "exit_spot", "entry_dte", "entry_vix", "holding_minutes", "mfe", "mae")
    out = {k: (round(t[k], 4) if isinstance(t.get(k), float) else t.get(k)) for k in keep if k in t}
    # `exit_basis` (V11, after the evaluation): how a leg's exit price was arrived at. null: it is the price the run used at
    # the exit time (a recorded trade price on recorded prices, a theoretical price on theoretical prices);
    # "expiration_value": the whole leg was closed at its expiration, at the contract's value there, not at a trade;
    # "partly_expiration_value": part of the leg was closed earlier at the prices the run used and the rest at its expiration,
    # at the contract's value there, so the exit price is the average over the contracts; "assignment_value": the whole leg was
    # closed by early assignment, at its intrinsic value against the session's close, not at a trade;
    # "partly_assignment_value": part of the leg was closed earlier at the prices the run used and the rest by early assignment,
    # at its intrinsic value, so the exit price is the average over the contracts. A trade stored before it existed has none.
    out["legs"] = [{**_leg_brief(l), "price_source": l.get("price_source"), "exit_basis": l.get("exit_basis"), "entry_delta": l.get("entry_delta"), "pnl": l.get("pnl")}
                   for l in t.get("legs") or []]
    out["why_entered"] = [x.get("text") for x in t.get("entry_explain") or [] if x.get("text")][:12]
    out["why_exited"] = [x.get("text") for x in t.get("exit_explain") or [] if x.get("text")][:6]
    # V12: how the exit was really made (strata.plan.insight.exit_detail): its kind, when the rule asked for it and when it was
    # filled, how old the price used was when the record holds that, and one sentence that says it
    from strata.plan import insight as IN
    out["how_it_was_closed"] = IN.exit_detail(t)
    # V14: the rule by its name, and the costs as the page counts them: `before_costs` - `slippage` - `commissions` = `pnl`
    out.update(exit_reason=IN.exit_rule(t) or None, before_costs=round(IN.before_costs(t), 4), slippage=round(IN.trade_slippage(t), 4))
    if t.get("audit"):
        out["audit"] = t["audit"]
    return out


def _chart_of(m: dict, measure) -> dict:
    """One chart for one measured block, as plain series a client can draw."""
    t = m.get("type")
    if t == "frequency":
        return {"chart": "bars", "unit": "sessions", "what": R.condition(measure.outcome), "x": ["yes", "no"] + (["unknown"] if m.get("unknown") else []),
                "values": [m.get("k"), (m.get("n") or 0) - (m.get("k") or 0)] + ([len(m["unknown"])] if m.get("unknown") else []),
                "rate_percent": m.get("percent"), "baseline_percent": (m.get("baseline") or {}).get("percent"),
                "baseline_is": "the same rate over every session of the period that could be evaluated, whether or not it met the conditions"}
    if t == "statistics":
        vals = sorted(v for _, v in m.get("values") or [])
        if not vals:
            return {"chart": "none", "why": "no session has a value"}
        lo, hi = vals[0], vals[-1]
        bins = min(30, max(5, int(len(vals) ** 0.5)))
        width = (hi - lo) / bins or 1.0
        counts = [0] * bins
        for v in vals:
            counts[min(bins - 1, int((v - lo) / width))] += 1
        return {"chart": "histogram", "unit": UNIT.get(V.shown_kind(measure.value), ""), "what": R.value(measure.value), "bin_start": [round(lo + i * width, 4) for i in range(bins)],
                "bin_width": round(width, 4), "counts": counts, "mean": m.get("mean"), "median": m.get("median")}
    if t == "time_distribution":
        return {"chart": "bars", "unit": "share of sessions (%)", "what": R.value(measure.value), "x": [b["start"] for b in m.get("buckets") or []],
                "values": [round(100 * (b.get("share") or 0), 2) for b in m.get("buckets") or []], "counts": [b.get("count") for b in m.get("buckets") or []]}
    if t == "path":
        steps = m.get("steps") or []
        return {"chart": "lines", "unit": "% from the start", "x": [s.get("label") or s.get("offset_minutes") for s in steps],
                "series": [{"name": k, "values": [round(s[k], 4) if s.get(k) is not None else None for s in steps]} for k in ("p10", "p25", "median", "mean", "p75", "p90")], "sessions": m.get("n")}
    if t == "race":
        return {"chart": "bars", "unit": "sessions", "x": [R.reaches(measure.a) + " first", R.reaches(measure.b) + " first", "same minute", "neither"],
                "values": [m.get("a_first"), m.get("b_first"), m.get("same_minute"), m.get("neither")]}
    if t == "rows":
        return {"chart": "table", "columns": ["date"] + list(m.get("columns") or []), "rows": [[r["date"]] + r["values"] for r in (m.get("rows") or [])[:200]]}
    if t == "count":
        return {"chart": "bars", "unit": "sessions", "x": ["meet the conditions", "do not"], "values": [m.get("selected"), (m.get("in_period") or 0) - (m.get("selected") or 0) - (m.get("not_evaluable") or 0)]}
    return {"chart": "none", "why": "nothing to draw for this result"}


def _bars_of(blocks: list[tuple[str, dict]], measures: list) -> dict:
    """One bar per group, on the figure the groups are compared by."""
    types = {m.get("type") for _, m in blocks}
    if types == {"frequency"}:
        return {"chart": "bars", "unit": "% of sessions", "what": R.condition(measures[0].outcome), "x": [g for g, _ in blocks], "values": [m.get("percent") for _, m in blocks], "sessions": [m.get("n") for _, m in blocks]}
    if types == {"statistics"}:
        return {"chart": "bars", "unit": UNIT.get(V.shown_kind(measures[0].value), ""), "what": "average of " + R.value(measures[0].value), "x": [g for g, _ in blocks],
                "values": [m.get("mean") for _, m in blocks], "medians": [m.get("median") for _, m in blocks], "sessions": [m.get("n") for _, m in blocks]}
    if types == {"count"}:
        return {"chart": "bars", "unit": "sessions", "x": [g for g, _ in blocks], "values": [m.get("selected") for _, m in blocks]}
    if types == {"race"}:
        return {"chart": "grouped_bars", "unit": "sessions", "x": [g for g, _ in blocks], "series": [{"name": k, "values": [m.get(k) for _, m in blocks]} for k in ("a_first", "b_first", "same_minute", "neither")]}
    return {"chart": "none", "why": "the groups are measured in a way that has no single figure each; ask for the chart of one group with `group`"}


# ----------------------------------------------------------------------------- the tool definitions a model is given
WITHHELD_SAID = ("A result whose status is `withheld` is not an answer. Its top level holds only what is free of its values: what the plan "
                 "asked (`reading`, `parts`, `assumptions`, `conventions`), the `headline`, notes without a number, `check` (why, in words: "
                 "`differ_in` for a study, `failed` with each check's name and `in_words` for a backtest) and `next`. Every value of it (counts "
                 "of sessions or trades, the figures of either calculation, the differences, the failed checks' details and examples, notes "
                 "with a number) is under the one key `unconfirmed`: those are not an answer, so do not report them as one. get_trades "
                 "and get_trade hand over the trades of a withheld backtest the same way, under `unconfirmed`.")
WITHHELD_SHORT = ("A result with status `withheld` is unconfirmed and not an answer: it has no figures, every value of it is under the one key `unconfirmed` "
                  "(not an answer: do not report any of it), and `check` says why in words.")
_PLAN_ARG = {"type": "object", "description": "A research plan: one JSON object, written as `plan_guide` describes."}
_RID = {"type": "string", "description": "The `result_id` a run_study or run_backtest call returned."}

TOOLS: list[dict] = [
    {"name": "describe_data",
     "description": "What Strata has stored and can calculate from: the instruments, the dates of their daily bars, one-minute bars and option prices, the futures "
                    "(`futures`: series, provider, dates, limits), and what is NOT stored. Call it when unsure whether a request can be answered at all.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "plan_guide",
     "description": "How to write a research plan: every field, the rules, worked examples. Read it before your first plan of that kind. topic: \"study\" (what the price "
                    "did), \"backtest\" (an options strategy on history), \"futures\" (futures studies and backtests), \"account\" (the rules of the account_* tools); "
                    "\"all\" is study + backtest and twice as long.",
     "parameters": {"type": "object", "properties": {"topic": {"type": "string", "enum": ["study", "backtest", "futures", "account", "all"]}}}},
    {"name": "check_plan",
     "description": "Check a plan (any kind) without running it: the sentence that says exactly what would be calculated (`reading`), or what is wrong and how to write it. "
                    "Use it to show the user how a request was read before a long or uncertain run.",
     "parameters": {"type": "object", "properties": {"plan": _PLAN_ARG, "question": {"type": "string", "description": "The user's request in their own words. Optional; the check does not use it."}}, "required": ["plan"]}},
    {"name": "run_study",
     "description": "Run a study plan: which sessions meet the conditions and what is measured on them (how often, how much on average, the distribution, the typical path, the time of day, which of two levels is reached first, the list of days, a comparison between groups). "
                    "Also a futures_study plan. Calculated twice by independent programs; figures are returned only if both agree, else the result is `withheld`. "
                    "Returns `result_id`, `reading` (what was calculated), `headline`, `figures`, the count of each condition, and notes. Report only figures this returns. "
                    + WITHHELD_SHORT,
     "parameters": {"type": "object", "properties": {"plan": _PLAN_ARG, "question": {"type": "string", "description": "The user's request in their own words; kept with the result."}}, "required": ["plan"]}},
    {"name": "run_backtest",
     "description": "Run a backtest plan: an options position (every leg written out) opened at the plan's entry moments and closed by its exit rules, on the recorded "
                    "option prices, after costs; also a futures_backtest plan. Entry moments are worked out twice (if they disagree nothing is run); the compiled settings "
                    "are read back; every trade is audited against the plan (legs, exits, size, profit and loss, maximum loss). Stored option prices and listed-chain strikes "
                    "are re-read for a sample of at most 200 trades (none on theoretical prices; a delta strike on recorded intraday prices is checked against the delta "
                    "worked out from its recorded price; a strike set in dollars from another leg is checked on every trade). The listed expirations are read for every trade on recorded intraday "
                    "prices, for the sample on end-of-day prices, and for none on theoretical prices (an exact date is checked on every trade). `check.coverage` says how "
                    "many trades there are, for how many the prices were read (`prices_read_for`), and on how many every leg's strike and expiration were checked "
                    "(`strikes_checked`, `expirations_checked`). If a check fails the result is `withheld`. Returns "
                    "`result_id`, `reading` (what was tested), `headline`, `figures`, the period tested, how many entry moments became trades and why not, and notes. "
                    "Report only figures this returns. " + WITHHELD_SHORT + " "
                    "Money is dollars for whole trades after costs. `average_entry_cash_per_unit` / `average_exit_cash_per_unit`: cash to open / to close or settle ONE "
                    "unit (all legs, before commissions), positive received, negative paid (a 1.25 debit is -125). `underlying_change_per_100_shares`: 100 shares held "
                    "over the tested period (price only).",
     "parameters": {"type": "object", "properties": {"plan": _PLAN_ARG, "question": {"type": "string", "description": "The user's request in their own words; kept with the result."}}, "required": ["plan"]}},
    {"name": "run_backtests",
     "description": "Run 2 to 24 backtest plans in one call: strategies to compare, or one strategy under several assumptions (costs, exit times, periods). "
                    "Each plan is checked, run and audited as run_backtest does and stored as its own result; identical plans run once; a refused or failed plan gets its "
                    "`error` and does not stop the others. Returns per plan its `label`, `result_id`, `status`, `headline` and a few `figures` (none for a withheld result), "
                    "and `comparison` (as compare_results) when two or more confirmed results came out. Prefer this to several run_backtest calls.",
     "parameters": {"type": "object", "properties": {"plans": {"type": "array", "items": _PLAN_ARG, "description": "The backtest plans, 2 to 24."},
                                                     "labels": {"type": "array", "items": {"type": "string"}, "description": "A short name for each plan, in the same order (optional)."},
                                                     "question": {"type": "string", "description": "The user's request in their own words; kept with every result."}}, "required": ["plans"]}},
    {"name": "compare_results",
     "description": "Set 2 to 12 stored results of the same kind side by side: their figures, the difference between two studies with a significance test where one applies, and every part in which their plans differ. For \"is A better than B\" after running both. "
                    "For studies that count how often something happened `on_common_days` gives each one's share on only the days all of them counted (\"compare only the dates both had\") and, for two, on how many days one was right and the other wrong. "
                    "For confirmed backtests `comparison` adds, without new runs: each result's figures over every session it traded (`scopes.full`) and over only the sessions all of them traded (`scopes.common`, the like-for-like one); "
                    "for each pair, the average difference a session with its 95% range, a paired t-test and a sign test; and a `cost_grid`: the net result at other commissions and slippage. "
                    "Other costs are recalculated only where they cannot change which trades are made or when they close: a fixed number of contracts priced from recorded option trades, closed by time, "
                    "at expiration, or at a target or stop checked on the recorded prices. Each result says whether that holds and why (`costs_can_be_recalculated`, `why`); the others need a new run "
                    "(for example a size worked out from a budget, an exit on a move of the underlying, a daily loss limit, exits in stages, shares). Futures backtests are compared with futures backtests only (over the trade dates all of them traded; no cost grid).",
     "parameters": {"type": "object", "properties": {"result_ids": {"type": "array", "items": {"type": "string"}, "description": "The `result_id`s to compare."}}, "required": ["result_ids"]}},
    {"name": "get_rows",
     "description": "The sessions behind a study result, one row each, with the observed values the figures rest on (prices, changes, times). `which`: all | hits | misses | unknown (a frequency) | a_first | b_first | same_minute | neither (a race) | not_evaluable (each row carries `why`: what could not be checked). `group`: the label of one group of a comparison or split. `sort`: date | date_desc | value | value_desc (by the first column, or by the one named in `by`; the answer's `sorted_by` says which). At most 500 rows a call; use `offset` for more. "
                    "Of a futures study `which` is how a row came out (target | stop | continuation | reached ...), `group` its window, side, move or time (ny_morning, long, high ...) and `by` a value of its rows (range_points, down_points, minutes ...); a word it does not have is answered with those it has.",
     "parameters": {"type": "object", "properties": {"result_id": _RID, "which": {"type": "string"}, "group": {"type": "string"}, "sort": {"type": "string", "enum": ["date", "date_desc", "value", "value_desc"]},
                                                     "by": {"type": "string", "description": "Which value `sort` goes by, when a row has several."}, "offset": {"type": "integer"}, "limit": {"type": "integer"},
                                                     "measure": {"type": "integer", "description": "For a study with several measures: which one (1 = the first)."}}, "required": ["result_id"]}},
    {"name": "get_bars",
     "description": "The recorded prices of one session of one instrument: the session's open, high, low, close and previous close, and its bars between two moments (`start`, `end`: \"10:30\", \"open\", \"close\"; New York time) at `step_minutes` (default 5). For looking at what happened on a particular day.",
     "parameters": {"type": "object", "properties": {"symbol": {"type": "string"}, "date": {"type": "string", "description": "YYYY-MM-DD"}, "start": {"type": "string"}, "end": {"type": "string"}, "step_minutes": {"type": "integer"}},
                    "required": ["symbol", "date"]}},
    {"name": "chart_data",
     "description": "The data of the one chart that shows a result best (bars, a histogram, lines, or a table), ready to draw. `group`: one group of a comparison or split.",
     "parameters": {"type": "object", "properties": {"result_id": _RID, "group": {"type": "string"},
                                                     "measure": {"type": "integer", "description": "For a study with several measures: which one (1 = the first)."}}, "required": ["result_id"]}},
    {"name": "get_result",
     "description": "A stored result again (options or futures): its plan, what was calculated, and its figures. " + WITHHELD_SAID,
     "parameters": {"type": "object", "properties": {"result_id": _RID}, "required": ["result_id"]}},
    {"name": "list_research",
     "description": "What has already been researched here: results of earlier plans, the application's saved strategies, finished backtests and studies, and recorded findings. The `title` of a result says what was run, its `question` what was asked. `kind`: all | result | strategy | backtest | study | finding. `search`: words to look for.",
     "parameters": {"type": "object", "properties": {"kind": {"type": "string"}, "search": {"type": "string"}, "limit": {"type": "integer"}}}},
    {"name": "get_research",
     "description": "One item from list_research in full, by its `ref` (for example result:1a2b3c4d5e6f, run:..., strategy:..., finding:12).",
     "parameters": {"type": "object", "properties": {"ref": {"type": "string"}}, "required": ["ref"]}},
    {"name": "get_trades",
     "description": "The trades of a backtest, one row each: entry and exit time, the legs with their strikes and prices, why it was closed, and its profit or loss after costs. `which`: all | winners | losers. `sort`: date | date_desc | best | worst. Takes a `result_id`, or a `run:...` reference from list_research. "
                    "Of a withheld backtest the top level holds only `result_id`, `status` \"withheld\", a `warning` and what was asked (`which`, `sort`, `offset`, `limit`); the trades, their total and every other value are under `unconfirmed`: "
                    "they are unconfirmed values, there only to look into the failed check, and not an answer: do not report them, or any figure worked out from them, as one.",
     "parameters": {"type": "object", "properties": {"result_id": _RID, "which": {"type": "string"}, "sort": {"type": "string"}, "offset": {"type": "integer"}, "limit": {"type": "integer"}}, "required": ["result_id"]}},
    {"name": "get_trade",
     "description": "One trade of a backtest in full: every leg with its fills, the cash in and out, the costs, why it was opened and closed, and the independent recalculation of its profit or loss. "
                    "`before_costs` is the profit at the recorded prices; less `slippage` and `commissions` it is `pnl`, the profit after all costs. `gross_pnl` is after slippage and before commissions: never give it as the profit before costs. "
                    "A leg's `exit_basis` says how its exit price was arrived at: null (the price the run used at the exit time: a recorded trade price on recorded prices, a theoretical price on theoretical prices), "
                    "\"expiration_value\" (the whole leg was closed at its expiration, at the contract's value there; not a trade), "
                    "\"partly_expiration_value\" (part of the leg was closed earlier at the prices the run used, the rest at its expiration at the contract's value there: the exit price is the average over the contracts), "
                    "\"assignment_value\" (the whole leg was closed by early assignment, at its intrinsic value against the session's close; not a trade), "
                    "\"partly_assignment_value\" (part of the leg was closed earlier at the prices the run used, the rest by early assignment at its intrinsic value: the exit price is the average over the contracts). "
                    "Of a withheld backtest the trade is under `unconfirmed` (null when there is none), as for get_trades.",
     "parameters": {"type": "object", "properties": {"result_id": _RID, "trade": {"type": "integer", "description": "The trade's number in get_trades."}}, "required": ["result_id", "trade"]}},
]

# V13: the account simulator's three tools (strata.account.tools; no circular import: it imports this module lazily)
from strata.account.tools import ACCOUNT_TOOLS as _ACCOUNT_TOOLS  # noqa: E402
TOOLS.extend(_ACCOUNT_TOOLS)

# V13: the research lab (strata.lab.tools) as one tool; `tool_lab` checks each action's arguments against lab.tools.LAB_TOOLS.
# The holdout is not a tool: only the user spends it, from the findings page.
LAB_ACTIONS = ("guide", "start", "run_family", "validate", "conclude", "findings", "finding")
LAB_WORK = {"run_family": "search", "validate": "check"}  # the actions that calculate for seconds or minutes, and what the owner sees them as
_S = {"type": "string"}
TOOLS.append(
    {"name": "lab",
     "description": "The research lab: bounded investigations that find and test intraday strategies on SPY, QQQ or IWM shares under a fixed protocol "
                    "(development 2016-2021, validation 2022-2024, every configuration counted; the holdout's figures are never given to you: only the user spends it, on the findings page). `action`: guide (read it first: "
                    "the spec language, the protocol, the arguments of each action), start (question, title, symbols?, limits?), run_family (investigation, name, "
                    "hypothesis, mechanism, refutation, base, grid), validate (investigation, family, spec), conclude (investigation: classifies every family; the "
                    "tool decides the classes), findings (class?, search?), finding (id).",
     "parameters": {"type": "object", "properties": {"action": {"type": "string", "enum": list(LAB_ACTIONS)}, "question": _S, "title": _S,
                                                     "symbols": {"type": "array", "items": _S}, "limits": {"type": "object"}, "investigation": _S, "name": _S,
                                                     "hypothesis": _S, "mechanism": _S, "refutation": _S, "base": {"type": "object"}, "grid": {"type": "object"},
                                                     "family": _S, "spec": {"type": "object"}, "class": _S, "search": _S, "id": _S},
                    "required": ["action"]}})

INSTRUCTIONS = """\
Strata is a historical market research engine for SPY, QQQ and IWM (and a short sample of index futures): recorded prices
and option prices, and tools that calculate from them. It answers two kinds of request. A STUDY is a question about what the price did (how often, how
much, when, one group against another): `run_study`. A BACKTEST is an options strategy tested on history as simulated
trades (the legs, when it is entered and closed, its size, an account and costs): `run_backtest`. You do the
understanding; the tools do every calculation. Everything is a simulation on recorded history. Nothing here can place an
order or reach a broker.

How to work:
1. Read the user's request and decide what it asks to be calculated. If you have not written a plan in this conversation,
   call `plan_guide` first. Call `describe_data` when unsure whether the data exists.
2. If the request cannot be calculated from what is stored, or the plan language has no place for a part of it, say so
   plainly and stop. Never run something close instead. A butterfly is not a single call; a comparison is not one merged
   condition; an average is not a frequency.
3. If the request can honestly mean two materially different calculations, or lacks a number it needs, ask ONE short
   question and wait. If one reading is clearly the natural one, use it and state it in the plan's `assumptions`.
4. Write the plan and run it. Then read the `reading` that comes back: it is exactly what was calculated. If it does not say
   what the user asked, the plan is wrong: fix it and run again before you answer.
5. Answer first, in one or two sentences, with the figures the tool returned and no others, a count beside each share
   ("29 of 64 days"). Then: how the request was read (the reading and any assumptions), what supports it (counts, the
   sessions or trades), and what limits it (sample size, period covered, anything left out). Asked for a short answer or
   just the number, give at most three sentences: the answer, its main limit, its page. Say any statistical term you use in
   plain words. Never state a number that a tool did not return. Link the result's `page` (compare_results' `page` for a
   comparison), but never say a figure is on a page. Talk in plain market words,
   never of plans, tools, checkers, field names or error text. You cannot see Strata's pages: describe one only as a tool
   or the guide describes it.
6. A result with status `withheld` is unconfirmed: two independent calculations disagreed, or a check of a backtest failed.
   Say that, and why (its `check` says it in words). It has no figures: its values are under `unconfirmed`, which are not
   an answer; do not present any of them, or anything worked out from them, as the answer.
7. When the user changes one part of an earlier request, change that part of the plan and keep the rest; say what changed.
   A correction to one part does not confirm the others: if anything else was uncertain, it still is.
8. For several backtests (strategies to compare, or one strategy under several costs), use `run_backtests` once, not
   `run_backtest` many times. `compare_results` then gives the comparison over the sessions all of them traded, paired
   tests, and the net result at other commissions and slippage without more runs (where costs cannot change the trades).
9. A confirmed result carries `analysis`: what to be careful about (costs, single trades that decide the result, the
   years, the size of the sample, the market's own drift, chance, late exits). Report what matters of it in plain words.
   A profitable past result is not an edge and not proof that a rule works: say what happened in the tested period.
10. FUTURES (NQ, ES, RTY, YM and micros): plans of kind "futures_study" / "futures_backtest" go through the same tools; read
   plan_guide topic "futures" first. What is stored is in describe_data's `futures` block: a CNBC sample collected once on
   2026-12-11 (delay unknown, the front contract only, about three months; micros priced from the minis' bars). Never use
   QQQ, SPY or any ETF in place of NQ, ES or another future. Futures history that is not stored cannot be answered: say so
   and that it would need a file import (the Import form on the Futures page). A futures result on this sample is a short
   sample: report it as one.
11. ACCOUNTS (funded or evaluation accounts, daily loss limits, trailing drawdowns, pass rates): run the backtest, then
   account_simulate, account_pass_rate or account_monte_carlo on its result_id (rules: plan_guide topic "account"). The rules
   are the user's own numbers, never a named firm's: ask for any that are missing.
12. When the user asks Strata to find or test trading ideas on its own, use the `lab` tool: action "guide" first. The
   classes of its findings are decided by the tool, never by you.
"""
