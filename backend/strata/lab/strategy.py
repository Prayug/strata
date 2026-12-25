"""Intraday strategies on the underlying: a declarative spec, its signals, and the evaluator that executes them under the
protocol's rules and writes every evaluation to the registry.

A spec is plain JSON (see docs/LAB.md for every field):

  {"symbol": "SPY",
   "entry": {"type": "time", "at": "10:00"}                         clock entry
            {"type": "or_break", "minutes": 30, "side": "both"}       close beyond the opening range of the first n bars
            {"type": "prev_day_break", "side": "up"}                 close beyond the previous session's high / low
            {"type": "vwap_dev", "bp": 30, "side": "both"}            close more than bp away from the session's running VWAP
            {"type": "custom", "name": "<registered>", "params": {}}  a registered Python signal (checked by perturbation)
            events also take "from" / "until" (clock times: the first and last fill minute allowed)
   "direction": "long" | "short" | "follow" | "fade"      follow/fade: with or against the event, or the sign of
   "signal": "gap" | "first_n" | "rel_strength" | "prev_return"     (time entries: the feature whose sign gives the direction)
   "filters": [{"feature": "gap_bp", "min": 20}, {"feature": "rv", "days": 20, "max": 15}, ...],
   "exit": {"at": "15:00" | "eod", "stop": {"kind": "pct", "value": 0.5}, "target": {"kind": "or", "value": 1, "minutes": 30},
            "trail": {"kind": "atr", "value": 0.5, "days": 14}}}
         a stop may also be {"kind": "or_edge", "minutes": 15}: the stop price is the range's low for a long, its high for a short

Timing. Column m of the arrays is the bar that starts at 09:30 + m minutes. A decision taken "at minute e" uses bars 0..e-1
(closed) and fills at the open of bar e. Every built-in feature declares the first fill minute at which it is known
(`known_at`); a filter or signal whose feature is not yet known at the fill minute makes the spec invalid (time entries) or
masks the minute (event entries). The same is asked again of every session at the minute its own decision is taken
(`available_from`), on every path: clock, event and custom entries, filters, directions and range stops alike. A session whose
input is not known by then is not traded. Previous sessions are read for trailing windows (volatility, ATR, streaks,
yesterday's VIX) only. The execution kernel never looks at a bar before it is reached.

Lengths and times are checked before anything is indexed: whole minutes inside the session, whole days, finite numbers. Zero,
negative, fractional, boolean, NaN and infinite values, "9:75" and "09:3x" are a SpecError. So is a field nothing would read
("stoploss", "minute" for "minutes"): the rule evaluated is the rule written, or nothing is.

Custom signals. A signal is a function of the history it is given, the symbol and its params, and of nothing else. It is asked
on private copies, each time from the state it had at the start (`Signal`): what it writes or remembers reaches neither the
evaluator nor its next answer. The entries that are evaluated are the ones the look-ahead audit was given (`audit_signal`). Its
code and whatever else it carries are recorded with the row (`signal`), and a candidate is evaluated after development only
with the function it was developed with.

Incomplete tapes (data.tape). A fill or a clock exit may wait up to HOLE_TOLERANCE minutes for the next bar, and the last bar
may be that many minutes before the close: harmless holes, counted. Beyond that a trade is not a clean one:
  delayed      the first price after the due exit came later than that (a halt, or a hole in the data). Whoever held the position
               got out there, so that price is the exit: in the mean, in every test, counted and dated. Leaving these trades out
               would drop the days that fell during a halt
  truncated    the tape stops before the exit was due: no later price exists
  unpriceable  bars exist after the due exit, but none with a usable price
The last two are UNRESOLVED: no net figure, in no mean, and `metrics["tape"]` says beside the mean how many there are, when, the
last price known, and what the mean would be with them at that price, at worst and at best (`_bounds`). Trades held through a
longer hole and closed on time, fills that came late, and trades whose tape lacks more than THIN_SHARE of the minutes held (a stop
hit in one of them cannot be seen) keep their real prices, stay in the mean and are listed, with the mean without them.
"""
from __future__ import annotations

import collections
import copy
import dis
import functools
import hashlib
import importlib
import itertools
import json
import math
import os
import re
import secrets
import sys
import sysconfig
import threading
import time
import types
import warnings
from datetime import date
from typing import Callable

import numpy as np

from strata.lab import protocol as P
from strata.lab.data import HOLE_TOLERANCE, MINUTES, LabData, Replay, SymbolBars, content_key, missing_before, seal, tape

try:  # numba makes the per-bar walk a few milliseconds over the whole history; the pure-numpy path gives the same numbers
    from numba import njit
except ImportError:  # pragma: no cover
    njit = None

ENTRY_TYPES = ("time", "or_break", "prev_day_break", "vwap_dev", "custom")
DIRECTIONS = ("long", "short", "follow", "fade")
SIGNALS = ("gap", "first_n", "rel_strength", "prev_return")
FEATURES = ("gap_bp", "first_n_bp", "rel_strength_bp", "or_width_bp", "prev_return_bp", "streak", "rv", "vix_prev")
STOP_KINDS = ("pct", "or", "atr", "or_edge")  # or_edge: a stop AT the far side of the opening range (its low for a long)
REASONS = ("none", "stop", "target", "time", "eod", "delayed", "truncated", "unpriceable")
DELAYED, UNRESOLVED = 5, 6  # an exit at the first price after a halt; reasons from UNRESOLVED on have no usable exit price: in no mean, reported beside it
AT_WORST_MAX = 250  # unresolved trades a row names one by one with their worst case; a rule with more of them is not judged at all
THIN_SHARE = 0.05  # a trade whose tape lacks more than this share of the minutes it was held (and more than HOLE_TOLERANCE) is flagged as thin
MAX_DAYS = 2520  # the longest trailing window, in sessions: ten years
RANGE_MIN_SHARE = 0.8  # an opening range needs at least this share of its bars (rounded up), or it is not known
NEVER = 10_000  # "known from minute NEVER": not known in this session
BASELINE_MIN_SESSIONS = 60  # earlier sessions the trailing drift baseline needs before it says anything


class SpecError(ValueError):
    """The spec cannot be evaluated as written (unknown field, a feature used before it is known, an exit before the entry)."""


# ----------------------------------------------------------------------------- spec
_CLOCK = re.compile(r"([0-9]{1,2}):([0-9]{2})")


def _whole(v, what: str, lo: int, hi: int, unit: str = "minutes") -> int:
    """A whole number from lo to hi. True is not one minute, 7.5 is not seven, and NaN is not a length: refused, never rounded."""
    n = None
    if isinstance(v, (bool, np.bool_)):
        pass
    elif isinstance(v, (int, np.integer)):
        n = int(v)
    elif isinstance(v, (float, np.floating)):
        n = int(v) if math.isfinite(v) and v == int(v) else None
    elif isinstance(v, str) and re.fullmatch(r"[0-9]{1,6}", v.strip()):
        n = int(v)
    if n is None:
        raise SpecError(f"{what} must be a whole number of {unit}, not {v!r}")
    if not lo <= n <= hi:
        raise SpecError(f"{what} is {n} {unit}: it must be from {lo} to {hi}")
    return n


def _plain(v, what: str):
    """A value as the record can hold it, exactly: numbers, text, dates, true/false, lists and tables of them. numpy arrays become lists (the text of a long
    one is cut with "...", so two different ones had one hash); any other object is refused: its text does not say what it is."""
    if v is None or type(v) in (bool, int, float, str, date) or isinstance(v, np.datetime64):
        return v
    if isinstance(v, (np.bool_, np.integer, np.floating, np.str_)):
        return v.item() if not isinstance(v, np.str_) else str(v)
    if isinstance(v, np.ndarray) and v.dtype != object:
        return [_plain(x, what) for x in v.tolist()] if v.dtype.kind in "biufU" else [str(x) for x in v.ravel()] if v.dtype.kind == "M" and v.ndim == 1 else _plain(object(), what)
    if type(v) in (list, tuple):
        return [_plain(x, what) for x in v]
    if type(v) is dict and all(isinstance(k, (str, int, np.integer)) and not isinstance(k, bool) for k in v) and len({str(k) for k in v}) == len(v):
        return {str(k) if isinstance(k, np.str_) else int(k) if isinstance(k, np.integer) else k: _plain(x, f"{what}.{k}") for k, x in v.items()}
    raise SpecError(f"{what} holds a {type(v).__module__}.{type(v).__name__}: a spec is recorded, and identified, by plain values only (numbers, text, dates, true/false, lists, tables)")


_FIELDS = {"spec": ("kind", "symbol", "entry", "direction", "signal", "signal_minutes", "other", "filters", "exit", "overnight"), "exit": ("at", "stop", "target", "trail"),
           "time": ("type", "at"), "or_break": ("type", "side", "from", "until", "minutes"), "prev_day_break": ("type", "side", "from", "until"),
           "vwap_dev": ("type", "side", "from", "until", "bp"), "custom": ("type", "name", "params", "from", "until")}
_WITH = {"first_n_bp": ("minutes",), "rel_strength_bp": ("minutes", "other"), "or_width_bp": ("minutes",), "rv": ("days",), "pct": ("value",), "or": ("value", "minutes"), "atr": ("value", "days"), "or_edge": ("minutes", "value")}


def _unread(d: dict, known: tuple, what: str) -> None:
    odd = [k for k in d if k not in known]
    if odd:
        raise SpecError(f"{what}: nothing reads {', '.join(repr(k) for k in odd)}, so the rule evaluated would not be the rule written (known here: {', '.join(known)})")


def _check_fields(s: dict) -> None:
    """Refuse what no part of the evaluator would read: a misspelt field changes the hash and not the rule. Called on a spec that is otherwise valid."""
    e, dirn = s["entry"], s["direction"]
    _unread(s, _FIELDS["spec"], "spec")
    _unread(e, _FIELDS[e["type"]], f"a {e['type']} entry")
    _unread(s["exit"], _FIELDS["exit"], "exit")
    for f in s["filters"]:
        _unread(f, ("feature", "min", "max", *_WITH.get(f["feature"], ())), f"filter {f['feature']}")
    for k in ("stop", "target", "trail"):
        if k in s["exit"]:
            _unread(s["exit"][k], ("kind", *_WITH[s["exit"][k]["kind"]]), f"exit.{k} of kind {s['exit'][k]['kind']}")
    if s.get("signal") and not (e["type"] == "time" and dirn in ("follow", "fade")):
        raise SpecError(f"signal {s['signal']!r} is read only by a clock entry with direction follow or fade; this one is {e['type']}, {dirn}")
    if e["type"] == "custom" and (dirn != "long" or (e["from"], e["until"]) != (1, 360)):
        raise SpecError("a custom signal returns its own entry minutes and directions: direction, entry.from and entry.until are not read (put them in its params)")


def _number(v, what: str, positive: bool = False, text: bool = False) -> float:
    """A finite number (positive if asked). `text`: "0.5" is read as 0.5."""
    x = None
    if not isinstance(v, (bool, np.bool_)) and (isinstance(v, (int, float, np.integer, np.floating)) or (text and isinstance(v, str))):
        try:
            x = float(v)
        except (ValueError, OverflowError):
            x = None
    if x is None or not math.isfinite(x) or (positive and not x > 0):
        raise SpecError(f"{what} must be a {'positive ' if positive else ''}finite number, not {v!r}")
    return x


def clock(s: str | int, what: str = "a time") -> int:
    """'10:00' -> minute 30 of the session. A whole number is taken as a minute index already. Anything else is refused."""
    if isinstance(s, str):
        m = _CLOCK.fullmatch(s.strip())
        if not m or int(m[1]) > 23 or int(m[2]) > 59:
            raise SpecError(f"{what} is written HH:MM (24-hour, New York), not {s!r}")
        v = int(m[1]) * 60 + int(m[2]) - (9 * 60 + 30)
        if not 0 <= v <= MINUTES:
            raise SpecError(f"{s} is outside the regular session (09:30-16:00)")
        return v
    return _whole(s, f"{what} given as a minute of the session", 0, MINUTES)


def _length(d: dict, key: str, default: int, what: str) -> int:
    """`minutes` of a feature: known when that many bars have closed, so at most 389 (the last fill is the open of the 15:59 bar)."""
    return _whole(d.get(key, default), what, 1, MINUTES - 1)


def known_at(f: dict) -> int:
    """The first fill minute at which a feature is known from closed bars."""
    name = f["feature"]
    if name == "gap_bp":
        return 1  # the first bar's open is the gap; it is used once that bar has closed
    if name in ("first_n_bp", "rel_strength_bp", "or_width_bp"):
        return _length(f, "minutes", 30, f"filter {name}: minutes")
    return 0  # previous sessions only


def available_from(f: dict, data: LabData, sym: str) -> np.ndarray:
    """[S] the first fill minute at which a feature is known in EACH session (NEVER: not in this one). `known_at` is the same for every session; a session
    whose tape starts more than HOLE_TOLERANCE minutes late has no open and no gap (the price of 10:10 is not an opening price), and a range longer than a
    shortened session is never complete in it."""
    n = known_at(f)
    if f["feature"] == "gap_bp":
        q = tape(data, sym)
        return np.where(q["open_ok"], q["first"] + 1, NEVER)
    return np.where(n < data.n_minutes, n, NEVER) if n else np.zeros(len(data), np.int64)


def normalise(spec: dict, require_registered: bool = True) -> dict:
    """Check a spec and fill its defaults. The result is what is hashed and recorded: two specs that mean the same thing
    get the same hash. `require_registered=False` lays out a custom signal's spec without its function being registered in
    this process (a research team's signal lives in the process that ran it): enough to find recorded configurations and
    their neighbours by hash, never enough to evaluate one. Only then are fields nobody reads let through: they are part of what was recorded."""
    if not isinstance(spec, dict):
        raise SpecError("a spec is an object")
    s = _plain(spec, "the spec") if require_registered else copy.deepcopy(spec)
    if s.get("kind", "intraday") != "intraday":
        raise SpecError("not an intraday spec")
    s["kind"] = "intraday"
    s["symbol"] = str(s.get("symbol", "SPY")).upper()
    if s["symbol"] not in P.COST_BP:
        raise SpecError(f"symbol {s['symbol']} has no cost in the protocol (SPY, QQQ, IWM)")
    e = s.get("entry") or {}
    listed = s.get("filters") or []
    if not isinstance(e, dict) or not isinstance(s.get("exit") or {}, dict) or not isinstance(listed, (list, tuple)) or not all(isinstance(f, dict) for f in listed):
        raise SpecError("entry and exit are objects, and filters a list of objects")
    if e.get("type") not in ENTRY_TYPES:
        raise SpecError(f"entry.type must be one of {ENTRY_TYPES}")
    if s.get("direction", "long") not in DIRECTIONS:
        raise SpecError(f"direction must be one of {DIRECTIONS}")
    s["direction"] = s.get("direction", "long")
    if e["type"] == "time":
        e["at"] = clock(e.get("at", 30), "entry.at")
        if e["at"] < 1 or e["at"] >= MINUTES:
            raise SpecError("a clock entry fills at the open of a bar from 09:31 to 15:59")
        if s["direction"] in ("follow", "fade"):
            if s.get("signal") not in SIGNALS:
                raise SpecError(f"a clock entry with direction {s['direction']} needs signal: one of {SIGNALS}")
    else:
        if e["type"] != "custom":
            e["side"] = e.get("side", "both")
            if e["side"] not in ("up", "down", "both"):
                raise SpecError("entry.side must be up, down or both")
        e["from"] = clock(e.get("from", 1), "entry.from")
        e["until"] = clock(e.get("until", "15:30"), "entry.until")
        if e["from"] > e["until"] or e["from"] >= MINUTES:
            raise SpecError(f"entry.from (minute {e['from']}) must not come after entry.until (minute {e['until']}) or the last fill (15:59): no entry could ever be made")
        if e["type"] == "or_break":  # the break is the close of a later bar and the fill the open of the one after: 388 is the last length that leaves room for both
            e["minutes"] = _whole(e.get("minutes", 30), "entry.minutes", 1, MINUTES - 2)
        if e["type"] == "vwap_dev":
            e["bp"] = _number(e.get("bp", 30), "entry.bp", positive=True, text=True)
        if e["type"] == "custom":
            if require_registered and e.get("name") not in CUSTOM:
                raise SpecError(f"no custom signal {e.get('name')!r} is registered")
            e["params"] = e.get("params", {})
    s["entry"] = e
    if s.get("signal") and s["signal"] not in SIGNALS:
        raise SpecError(f"signal must be one of {SIGNALS}")
    if s.get("signal") in ("first_n", "rel_strength"):
        s["signal_minutes"] = _length(s, "signal_minutes", 30, "signal_minutes")
    if s.get("signal") == "rel_strength" or any(f.get("feature") == "rel_strength_bp" for f in s.get("filters") or []):
        s["other"] = str(s.get("other", "QQQ" if s["symbol"] != "QQQ" else "SPY")).upper()
    filters = []
    for f in s.get("filters") or []:
        f = dict(f)
        if f.get("feature") not in FEATURES:
            raise SpecError(f"filter feature must be one of {FEATURES}")
        if f["feature"] in ("first_n_bp", "rel_strength_bp", "or_width_bp"):
            f["minutes"] = _length(f, "minutes", 30, f"filter {f['feature']}: minutes")
        if f["feature"] == "rv":  # one session has no dispersion: a volatility needs two
            f["days"] = _whole(f.get("days", 20), "filter rv: days", 2, MAX_DAYS, "sessions")
        if "min" not in f and "max" not in f:
            raise SpecError(f"filter {f['feature']} needs min or max")
        for k in ("min", "max"):  # the value itself is kept as it was written: it is part of the hash
            if k in f:
                _number(f[k], f"filter {f['feature']}: {k}")
        if "min" in f and "max" in f and f["min"] > f["max"]:
            raise SpecError(f"filter {f['feature']}: min {f['min']} is above max {f['max']}, so no session could pass")
        filters.append(f)
    s["filters"] = filters
    x = dict(s.get("exit") or {})
    x["at"] = "eod" if isinstance(x.get("at", "eod"), str) and x.get("at", "eod") == "eod" else clock(x["at"], "exit.at")
    if x["at"] == 0:
        raise SpecError("exit.at 09:30 is the open itself: no position exists before it")
    for k in ("stop", "target", "trail"):
        if x.get(k) is None:
            x.pop(k, None)
            continue
        if not isinstance(x[k], dict):
            raise SpecError(f"exit.{k} is an object with a kind and a value")
        v = dict(x[k])
        if v.get("kind") == "or_edge":  # a price level, not a distance: no value
            if k != "stop":
                raise SpecError("kind or_edge is a stop level (the far side of the opening range); a target or trail is a distance")
            v.pop("value", None)
            v["minutes"] = _length(v, "minutes", 30, f"exit.{k}: minutes")
            x[k] = v
            continue
        if v.get("kind") not in STOP_KINDS:
            raise SpecError(f"exit.{k} needs kind in {STOP_KINDS} and a positive value")
        v["value"] = _number(v.get("value", 0), f"exit.{k}: value", positive=True, text=True)
        if v["kind"] == "or":
            v["minutes"] = _length(v, "minutes", 30, f"exit.{k}: minutes")
        if v["kind"] == "atr":
            v["days"] = _whole(v.get("days", 14), f"exit.{k}: days", 1, MAX_DAYS, "sessions")
        x[k] = v
    s["exit"] = x
    if e["type"] == "time":
        need = [known_at(f) for f in filters] + [s.get("signal_minutes", 0) if s.get("signal") in ("first_n", "rel_strength") else (1 if s.get("signal") == "gap" else 0)]
        need += [x[k]["minutes"] for k in ("stop", "target", "trail") if k in x and x[k]["kind"] in ("or", "or_edge")]
        if max(need) > e["at"]:
            raise SpecError(f"a feature of this spec is known only from minute {max(need)}, after the entry at minute {e['at']}: that would be look-ahead")
        if x["at"] != "eod" and x["at"] <= e["at"]:
            raise SpecError("the time exit must come after the entry")
    s["overnight"] = bool(s.get("overnight", False))
    if s["overnight"]:
        raise SpecError("overnight holding is not implemented in this version of the lab")
    if require_registered:
        _check_fields(s)
    return s


# ----------------------------------------------------------------------------- features
def _feat(data: LabData, key, fn):
    if key not in data.features:
        data.features[key] = fn()
    return data.features[key]


def daily_from_minutes(data: LabData, sym: str) -> dict:
    """Each session's open, high, low and close from its own minute bars, and the previous session's (dividend-adjusted
    close). Known only after the session closes (the open: once its first bar has); read here for later sessions.
    What an incomplete tape does not say is NaN: no open when the tape starts late, no close when it stops early, no high or low in either case, no previous close
    when the row before is not the previous exchange session or its own tape stopped early (a close from 10:00, or from three sessions ago, is not
    yesterday's close). `whole` and `return_ok` say where the range and the one-day return are known."""
    def f():
        b, q = data.symbols[sym], tape(data, sym)
        r = np.arange(len(data))
        o = np.where(q["open_ok"], b.open[r, np.maximum(q["first"], 0)], np.nan)
        c = np.where(q["close_ok"], b.close[r, np.maximum(q["last"], 0)], np.nan)
        whole = q["open_ok"] & q["close_ok"]
        h = np.where(whole, np.max(np.where(q["valid"], b.high, -np.inf), axis=1), np.nan)
        lo = np.where(whole, np.min(np.where(q["valid"], b.low, np.inf), axis=1), np.nan)
        return {"open": o, "high": h, "low": lo, "close": c, "prev_close": np.where(q["prev_ok"], np.asarray(b.prev_close_adj, float), np.nan), "whole": whole, "return_ok": q["close_ok"] & q["prev_ok"]}
    return _feat(data, ("daily", sym), f)


def _shift(a: np.ndarray, k: int = 1) -> np.ndarray:
    out = np.full_like(a, np.nan, dtype=float)
    out[k:] = a[:-k]
    return out


def _trailing_mean(a: np.ndarray, days: int, broken: np.ndarray | None = None) -> np.ndarray:
    """Mean of a[i-days .. i-1] (previous sessions only), NaN until `days` finite values exist. Sessions marked `broken` (an incomplete tape) are left out
    of the window, up to a fifth of it: one bad tape does not take the next `days` sessions away, and more than a fifth makes the figure unknown."""
    v = np.where(np.isfinite(a), a, 0.0)
    n = np.isfinite(a).astype(float)
    cv, cn = np.concatenate([[0], np.cumsum(v)]), np.concatenate([[0], np.cumsum(n)])
    i = np.arange(a.size)
    lo = np.maximum(i - days, 0)
    cnt = cn[i] - cn[lo]
    need = days
    if broken is not None and broken.any():
        cb = np.concatenate([[0], np.cumsum(broken)])
        need = days - np.minimum(cb[i] - cb[lo], days // 5)
    with np.errstate(all="ignore"):
        return np.where(cnt >= need, (cv[i] - cv[lo]) / cnt, np.nan)


def feature(data: LabData, sym: str, f: dict) -> np.ndarray:
    """A per-session feature, [S]. Its `known_at` says from which fill minute it may be used."""
    name = f["feature"]
    d = daily_from_minutes(data, sym)
    if name == "gap_bp":
        return (d["open"] / d["prev_close"] - 1) * 1e4
    if name == "first_n_bp":
        n, q = _length(f, "minutes", 30, "filter first_n_bp: minutes"), tape(data, sym)
        return (np.where(q["valid"][:, n - 1] & q["open_ok"], data.symbols[sym].close[:, n - 1], np.nan) / d["open"] - 1) * 1e4
    if name == "rel_strength_bp":
        n = _length(f, "minutes", 30, "filter rel_strength_bp: minutes")
        return feature(data, sym, {"feature": "first_n_bp", "minutes": n}) - feature(data, f["other"], {"feature": "first_n_bp", "minutes": n})
    if name == "or_width_bp":
        n = _length(f, "minutes", 30, "filter or_width_bp: minutes")
        hi, lo = opening_range(data, sym, n)
        return (hi / lo - 1) * 1e4
    if name == "prev_return_bp":  # yesterday's close against the close before it (both dividend-adjusted), known at the open
        return np.where(tape(data, sym)["prev_ok"], _shift((d["close"] / d["prev_close"] - 1) * 1e4), np.nan)
    if name == "streak":  # +k: the last k sessions closed up; -k: down. Previous sessions only. Unknown right after an incomplete or missing session.
        def g():
            up, known = np.sign(d["close"] - d["prev_close"]), tape(data, sym)["prev_ok"]
            out = np.zeros(up.size)
            run = 0.0
            for i in range(1, up.size):
                u = up[i - 1]
                if not known[i] or (i > 1 and not np.isfinite(u)):
                    run, out[i] = 0.0, np.nan
                    continue
                run = (run + u if np.sign(run) == u and run != 0 else u) if np.isfinite(u) else 0.0
                out[i] = run
            return out
        return _feat(data, ("streak", sym), g)
    if name == "rv":  # annualised % volatility of close-to-close log returns over the previous `days` sessions
        days = _whole(f.get("days", 20), "filter rv: days", 2, MAX_DAYS, "sessions")
        def g():
            r = np.log(d["close"] / d["prev_close"])
            m = _trailing_mean(r, days, ~d["return_ok"])
            m2 = _trailing_mean(r * r, days, ~d["return_ok"])
            return np.sqrt(np.maximum(m2 - m * m, 0) * days / max(days - 1, 1)) * math.sqrt(252) * 100
        return _feat(data, ("rv", sym, days), g)
    if name == "vix_prev":  # the store gives the close of the row before: across a missing session that is not yesterday's
        return np.where(missing_before(data) == 0, np.asarray(data.vix_prev, float), np.nan)
    raise SpecError(f"unknown feature {name}")


def opening_range(data: LabData, sym: str, n: int) -> tuple[np.ndarray, np.ndarray]:
    """High and low of the first n minutes, known when they have passed. NaN when the session is shorter than n minutes, starts late, or has fewer than
    RANGE_MIN_SHARE of those bars: the range of two bars is not a 30-minute range."""
    n = _whole(n, "an opening range", 1, MINUTES)

    def g():
        b, q = data.symbols[sym], tape(data, sym)
        V = q["valid"][:, :n]
        ok = q["open_ok"] & (V.sum(axis=1) >= math.ceil(RANGE_MIN_SHARE * n - 1e-9)) & (n <= data.n_minutes)
        return (np.where(ok, np.max(np.where(V, b.high[:, :n], -np.inf), axis=1), np.nan), np.where(ok, np.min(np.where(V, b.low[:, :n], np.inf), axis=1), np.nan))
    return _feat(data, ("or", sym, n), g)


def atr(data: LabData, sym: str, days: int) -> np.ndarray:
    """Mean true range of the previous `days` sessions (from their minute bars), in price."""
    days = _whole(days, "atr: days", 1, MAX_DAYS, "sessions")

    def g():
        d = daily_from_minutes(data, sym)
        tr = np.fmax(d["high"], d["prev_close"]) - np.fmin(d["low"], d["prev_close"])
        return _trailing_mean(tr, days, ~d["whole"])
    return _feat(data, ("atr", sym, days), g)


def vwap(data: LabData, sym: str) -> np.ndarray:
    """Running VWAP through the close of each bar, from typical price (h+l+c)/3. Bar t's value uses bars 0..t."""
    def g():
        b = data.symbols[sym]
        tp = (b.high + b.low + b.close) / 3
        v = np.where(tape(data, sym)["valid"] & np.isfinite(b.volume), b.volume, 0.0)
        pv = np.cumsum(np.where(v > 0, tp * v, 0.0), axis=1)
        cv = np.cumsum(v, axis=1)
        with np.errstate(all="ignore"):
            return np.where(cv > 0, pv / cv, np.nan)
    return _feat(data, ("vwap", sym), g)


# ----------------------------------------------------------------------------- signals
CUSTOM: dict[str, Callable] = {}
OUTSIDE: dict[str, str] = {}  # what a signal is said to know besides the history it is given (register_signal(..., outside=...))
CARRIED_MAX = 64  # values a signal may carry (params, constants, tables its code reads) without saying what they are
CALENDAR: dict[str, str] = {}  # the calendar a signal is said to go by (register_signal(..., calendar=...))
CALENDAR_MAX = 16  # values a rule that is said to go by the calendar may carry
CALENDAR_MOVES = (10_227, 146_097)  # 28 and 400 years in days: the same weekdays, days of the month and leap years, so a calendar answers the same there; a table of single years or days does not
KNOWS_T = 2.5  # what a signal answered on two markets with other prices earns on the real one: from this t on, both times, it knows the days and not the prices
FIXED_AGREEMENT = 0.5  # beyond chance (Cohen's kappa): from here on the answers of a signal on a market with other prices are the same ones, not other ones


def register_signal(name: str, outside: str | None = None, calendar: str | None = None):
    """Register a custom signal: fn(data: LabData, symbol: str, params: dict) -> (entry_minute[S] int, direction[S] +1/-1/0).
    Entry minute -1 = no trade, and so is direction 0. It is a function of what it is given and of nothing else: it is asked on private copies, each time from
    the state it has now (`Signal`), on histories cut short or changed after a moment, before any figure of it counts (`audit_signal`).
    `outside`: what it knows besides the history, and when that was known ("FOMC dates, published a year ahead"). A signal that carries a table of more than
    CARRIED_MAX values (in its params, its constants or the names its code reads) must say so: the answers for single days can be written into a table, and no
    replay can tell. The statement is recorded with every evaluation; nothing checks it, so such a rule is at best called one that cannot be judged by the
    audit (`evidence15.CARRIED`), and so is one whose answers stay the same when every price is replaced.
    `calendar`: the dates it goes by when these come from the calendar and not from the prices ("long in the last three sessions of a month"). This is checked
    (`_a_calendar`): few values, and the same answers 28 and 400 years later. The verdict of such a rule stands, and says that its dates come from the program."""
    def deco(fn):
        CUSTOM[name] = fn
        for kept, said in ((OUTSIDE, outside), (CALENDAR, calendar)):
            kept.pop(name, None)
            if str(said or "").strip():
                kept[name] = str(said).strip()
        return fn
    return deco


_LIBRARY = tuple({os.path.realpath(p) + os.sep for p in (sys.prefix, sys.base_prefix, *(sysconfig.get_paths().get(k) for k in ("stdlib", "platstdlib", "purelib", "platlib"))) if p})
_ATOMS = (bool, int, float, complex, str, bytes, np.generic, date, type(None), type(...), range, slice)
_LRU = type(functools.lru_cache(lambda: None))
_HOME = os.path.realpath(os.path.join(os.path.dirname(__file__), os.pardir)) + os.sep  # Strata's own files
_TABLES = (dict, list, tuple, set, frozenset, collections.deque, np.ndarray, str, bytes, int, float)
_REACH = frozenset(("globals", "vars", "locals", "eval", "exec", "__globals__", "__dict__", "__import__", "import_module", "modules"))  # with one of these a name can be put together at run time
_BY_NAME = frozenset(("getattr", "attrgetter", "__getattribute__"))  # and with one of these a table is reached by a name written as text
_FRAMES = frozenset(("_current_frames", "_getframe", "currentframe", "f_back", "f_locals", "f_globals", "tb_frame", "get_objects", "get_referrers", "settrace", "setprofile"))


def _own(g: dict) -> bool:
    """Whether a module (by its namespace) is the researcher's: not the standard library, an installed package or Strata. What a namespace calls itself says
    nothing: it is the library's or Strata's only when it is the very module of that name and its file lies there."""
    name, file = str(g.get("__name__") or ""), g.get("__file__")
    m = sys.modules.get(name)
    if name == "__main__" or m is None or getattr(m, "__dict__", None) is not g:
        return True
    top = name.split(".")[0]
    if not file:
        return top not in sys.stdlib_module_names
    return not os.path.realpath(file).startswith(_HOME if top == "strata" else _LIBRARY)


def _weight(v) -> int:
    """How many single values a plain value can hold: a number is one, and a long whole number, bytes or a long word can be a table written as one."""
    if type(v) is int:
        return 1 if v.bit_length() <= 64 else v.bit_length()
    if isinstance(v, bytes):
        return 1 if len(v) <= 8 else 8 * len(v)
    if isinstance(v, str):
        return max(1, len(v) // 16) + sum(6 * len(w) for w in v.split() if len(w) > 40)
    return 1


@functools.lru_cache(maxsize=4096)
def _reads(c: types.CodeType) -> tuple[frozenset, frozenset]:
    """(the names a piece of code reads from its module, the modules it imports while it runs). `x.size` is an attribute of x and not the module's `size`."""
    ops = [(i.opname, i.argval) for i in dis.get_instructions(c)]
    return frozenset(n for op, n in ops if op == "LOAD_NAME" or "GLOBAL" in op), frozenset(n for op, n in ops if op == "IMPORT_NAME")


def _module(name: str):
    """The module of this name, imported now if it is not yet: the code that names it imports it anyway. None when there is none."""
    try:
        return importlib.import_module(name)
    except Exception:  # noqa: BLE001 - a relative or a missing import is the signal's own error, when it is asked
        return None


def _codes(c: types.CodeType):
    yield c
    for x in c.co_consts:
        if isinstance(x, types.CodeType):
            yield from _codes(x)


class Signal:
    """A signal's function with everything it carries besides what it is given: its code, closure, defaults and attributes, and of its own module(s) the
    names its code mentions, through every function of its own it calls.

    `fresh()` is a copy of the function and of all that, as it was when this object was made: a memo, a counter or a table it changes while it is asked is
    gone the next time, so an answer cannot be remembered from a call that saw more. `ask` runs such a copy, in a thread of its own (the frames that call it
    hold the whole history). `describe` is its identity: a hash of the code and of each thing carried, and how many values those are.
    Not seen: state inside installed packages, files, other processes, and what is looked up by a name put together at run time."""

    def __init__(self, fn: Callable):
        self.fn, self.names, before = fn, set(), -1
        self.reaches = False  # its code can put a name together while it runs: then everything its module holds is counted
        while before != len(self.names):  # a function found late may mention names of a module visited early
            before = len(self.names)
            self._visit(fn, {})

    # ---- what is reachable
    def _parts(self, v) -> list[tuple[str, object]]:
        if isinstance(v, types.FunctionType):
            if not _own(v.__globals__):
                return []
            out = [(n, c.cell_contents) for n, c in zip(v.__code__.co_freevars, v.__closure__ or ()) if _filled(c)]
            out += [(f"default {i}", x) for i, x in enumerate(v.__defaults__ or ())] + list((v.__kwdefaults__ or {}).items()) + list(vars(v).items())
            codes = [_reads(c) for c in _codes(v.__code__)]
            read = {k for k in v.__globals__ if not k.startswith("__")} if self.reaches else set().union(*(g for g, _ in codes))
            out += [(n, v.__globals__[n]) for n in sorted(read) if n in v.__globals__]
            return out + [(n, m) for n in sorted(set().union(*(i for _, i in codes))) if (m := _module(n)) is not None]
        if isinstance(v, types.ModuleType):
            named = [(n, vars(v)[n]) for n in sorted(self.names) if n in vars(v)]
            if _own(vars(v)):
                return named
            # of the library's and Strata's modules only the tables the code names, and what somebody put there that is not theirs
            return [(n, x) for n, x in named if not n.startswith("__") and (isinstance(x, (*_TABLES, types.ModuleType)) or isinstance(x, types.FunctionType) and _own(x.__globals__))]
        if isinstance(v, functools.partial):
            return [("function", v.func), *((f"argument {i}", x) for i, x in enumerate(v.args)), *v.keywords.items()]
        if isinstance(v, types.MethodType):
            return [("function", v.__func__), ("self", v.__self__)]
        if isinstance(v, _LRU):
            return [("function", v.__wrapped__)]
        if isinstance(v, type):
            return [(k, x) for k, x in sorted(vars(v).items()) if k not in ("__dict__", "__weakref__", "__doc__", "__module__", "__qualname__", "__firstlineno__", "__static_attributes__")] if _own_class(v) else []
        if isinstance(v, (staticmethod, classmethod)):
            return [("function", v.__func__)]
        if isinstance(v, property):
            return [("get", v.fget)]
        if isinstance(v, dict):
            return [(str(k), x) for k, x in sorted(v.items(), key=lambda kx: repr(kx[0]))]
        if isinstance(v, (set, frozenset)):
            return [("", x) for x in sorted(v, key=repr)]
        if isinstance(v, (list, tuple, collections.deque)):
            return [("", x) for x in v]
        if isinstance(v, (*_ATOMS, np.ndarray, types.BuiltinFunctionType)):
            return []
        if isinstance(v, (np.random.Generator, np.random.RandomState)):
            return []
        if isinstance(getattr(v, "py_func", None), types.FunctionType):  # compiled by numba: what it carries is what the function it was made of carries
            return [("function", v.py_func)]
        slots = [(k, getattr(v, k)) for c in type(v).__mro__ for k in getattr(c, "__slots__", ()) or () if isinstance(k, str) and hasattr(v, k)]
        inside = getattr(v, "__dict__", None)
        return [("class", type(v)), *slots, *(sorted(inside.items()) if isinstance(inside, dict) else [])]

    def _visit(self, v, seen: dict) -> None:
        if isinstance(v, (*_ATOMS, np.ndarray)) or id(v) in seen:
            return
        seen[id(v)] = v
        if isinstance(v, types.FunctionType) and _own(v.__globals__):
            for c in _codes(v.__code__):
                self.names.update(c.co_names)
                if _BY_NAME.intersection(c.co_names):
                    self.names.update(x for k in c.co_consts for x in (k if isinstance(k, (tuple, frozenset)) else (k,)) if isinstance(x, str) and x.isidentifier())
                self.reaches = self.reaches or bool(_REACH.intersection(c.co_names))
        for _, x in self._parts(v):
            self._visit(x, seen)

    # ---- identity
    def _feed(self, v, h, seen: dict) -> int:
        """Put a value into a hash; returns how many single values it holds."""
        if isinstance(v, _ATOMS):
            h.update(f"{type(v).__name__} {v!r};".encode())
            return _weight(v)
        if id(v) in seen:
            h.update(b"again;")
            return 0
        seen[id(v)] = v
        if isinstance(v, np.ndarray):
            h.update(f"array {v.dtype} {v.shape};".encode() + (np.ascontiguousarray(v).tobytes() if v.dtype != object else repr(v.tolist()).encode()))
            return int(v.size)
        if isinstance(v, (np.random.Generator, np.random.RandomState)):
            h.update(repr(v.bit_generator.state if isinstance(v, np.random.Generator) else v.get_state()).encode())
            return 1
        n = 0
        if isinstance(v, types.FunctionType) and _own(v.__globals__):
            for c in _codes(v.__code__):
                h.update(c.co_code + repr((c.co_names, c.co_varnames, c.co_freevars, [x for x in c.co_consts if not isinstance(x, (types.CodeType, tuple, frozenset))])).encode())
                for x in c.co_consts:
                    if isinstance(x, (tuple, frozenset)):  # a table typed into the code; a few words are the names of keyword arguments
                        m = self._feed(x, h, {})
                        n += m if len(x) > 8 or not all(isinstance(y, str) for y in x) else 0
                n += max(0, sum(not isinstance(x, (types.CodeType, tuple, frozenset)) for x in c.co_consts) - CARRIED_MAX // 2)  # a long {day: answer} is compiled to single constants
                words = c.co_consts[0] if c.co_consts and isinstance(c.co_consts[0], str) and not c.co_name.startswith("<") and "__doc__" not in c.co_names else None  # its description
                n += sum(w for x in c.co_consts if x is not words and not isinstance(x, (types.CodeType, tuple, frozenset)) and (w := _weight(x)) > CARRIED_MAX // 2)  # one constant that is a table
        parts = self._parts(v)
        h.update(f"{type(v).__module__}.{type(v).__qualname__} {getattr(v, '__module__', '')}.{getattr(v, '__qualname__', '')} {len(parts)};".encode() if not isinstance(v, types.FunctionType) or not parts
                 else f"function {len(parts)};".encode())
        for k, x in parts:
            h.update(f"{k}=".encode())
            n += max(1, self._feed(x, h, seen)) if isinstance(v, (dict, list, tuple, set, frozenset, collections.deque)) else self._feed(x, h, seen)
        return n

    def describe(self) -> dict:
        """{sha, code, carries: {name: [values, hash]}, values}: the function's identity, whatever file and line it stands on."""
        code, carries, todo, seen = hashlib.sha256(f"py{sys.version_info[0]}.{sys.version_info[1]};".encode()), {}, [("signal", self.fn)], {}
        values = 0
        while todo:
            name, v = todo.pop(0)
            if isinstance(v, types.FunctionType) and _own(v.__globals__):
                if id(v) in seen:
                    continue
                seen[id(v)] = v
                bare = types.FunctionType(v.__code__, {"__name__": "__main__", "__builtins__": {}}, "f", None, tuple(types.CellType() for _ in v.__closure__ or ()) or None)
                values += Signal._feed(_NAMELESS, bare, code, {})
                todo += [(k, x) for k, x in self._parts(v)]
                continue
            h = hashlib.sha256()
            n = self._feed(v, h, {})
            if n or isinstance(v, (dict, list, set, collections.deque)):
                k = name if name not in carries or carries[name][1] == h.hexdigest()[:12] else f"{name} ({len(carries)})"
                values += n if k not in carries else 0
                carries[k] = [n, h.hexdigest()[:12]]
            else:
                code.update(name.encode() + h.digest())
        c = code.hexdigest()[:16]
        return {"sha": hashlib.sha256((c + json.dumps(carries, sort_keys=True)).encode()).hexdigest()[:16], "code": c, "carries": carries, "values": values}

    # ---- a copy that has never been asked
    def _copy(self, v, memo: dict):
        if isinstance(v, (*_ATOMS, types.BuiltinFunctionType, type)):
            return v
        if id(v) in memo:
            return memo[id(v)][1]

        def keep(new):
            memo[id(v)] = (v, new)
            return new
        if isinstance(v, types.FunctionType):
            if not _own(v.__globals__):
                return keep(v)
            cells = [memo[id(c)][1] if id(c) in memo else memo.setdefault(id(c), (c, types.CellType()))[1] for c in v.__closure__ or ()]
            new = keep(types.FunctionType(v.__code__, self._space(v.__globals__, memo), v.__name__, None, tuple(cells) or None))
            for c, old in zip(cells, v.__closure__ or ()):
                if _filled(old) and not _filled(c):
                    c.cell_contents = self._copy(old.cell_contents, memo)
            new.__defaults__ = self._copy(v.__defaults__, memo)
            new.__kwdefaults__ = self._copy(v.__kwdefaults__, memo)
            new.__qualname__, new.__module__ = v.__qualname__, v.__module__
            for k, x in vars(v).items():
                setattr(new, k, self._copy(x, memo))
            return new
        if isinstance(v, types.ModuleType):
            if not _own(vars(v)):
                return keep(v)
            new = keep(types.ModuleType(v.__name__))
            vars(new).update(self._space(vars(v), memo))
            return new
        if isinstance(v, functools.partial):
            return keep(functools.partial(self._copy(v.func, memo), *(self._copy(x, memo) for x in v.args), **{k: self._copy(x, memo) for k, x in v.keywords.items()}))
        if isinstance(v, _LRU):
            return keep(functools.lru_cache(**v.cache_parameters())(self._copy(v.__wrapped__, memo)))
        if isinstance(v, types.MethodType):
            return keep(types.MethodType(self._copy(v.__func__, memo), self._copy(v.__self__, memo)))
        if isinstance(getattr(v, "py_func", None), types.FunctionType):  # compiled: its tables were fixed when it was
            return keep(v)
        if type(v) is tuple:
            return keep(tuple(self._copy(x, memo) for x in v))
        if isinstance(v, np.ndarray) and v.dtype != object:
            return keep(np.array(v))
        if isinstance(v, (dict, list, collections.deque)):
            try:
                new = keep(copy.copy(v))
                for k in list(v) if isinstance(v, dict) else range(len(v)):
                    new[k] = self._copy(v[k], memo)
                return new
            except Exception:
                return keep(v)
        try:
            return keep(copy.deepcopy(v))
        except Exception:  # a lock, a file, a generator: it stays the same object, and `describe` sees whether it changes
            return keep(v)

    def _space(self, g: dict, memo: dict) -> dict:
        """A module's namespace with the names the signal mentions copied."""
        if id(g) in memo:
            return memo[id(g)][1]
        new = dict(g)
        memo[id(g)] = (g, new)
        for n in self.names:
            if n in g and n != "__builtins__":
                new[n] = self._copy(g[n], memo)
        return new

    def fresh(self) -> Callable:
        return self._copy(self.fn, {})

    def ask(self, data: LabData, sym: str, params: dict):
        return _apart(self.fresh(), data, sym, copy.deepcopy(params))


def _filled(c) -> bool:
    try:
        c.cell_contents
        return True
    except ValueError:
        return False


def _own_class(c: type) -> bool:
    m = sys.modules.get(c.__module__)
    return c.__module__ == "__main__" or (m is not None and _own(vars(m)))


_NAMELESS = Signal(len)  # hashes a function's code alone


def _apart(fn, *args):
    """Call a function in a thread of its own. Its frames lead to nothing of the caller's."""
    box: dict = {}

    def go():
        try:
            with np.errstate(all="ignore"), warnings.catch_warnings():
                warnings.simplefilter("ignore")
                box["value"] = fn(*args)
        except BaseException as err:
            box["error"] = err
    t = threading.Thread(target=go, daemon=True)
    t.start()
    t.join()
    if "error" in box:
        raise box["error"]
    return box["value"]


def custom_entries(out, data: LabData, name: str) -> tuple[np.ndarray, np.ndarray]:
    """What a custom signal returned, checked: one whole minute per session (-1: no trade, 0-389 otherwise) and a direction of -1, 0 or +1. An entry in a
    session that has closed by then (minute 240 of a shortened one) and a direction of 0 are no trade."""
    S = len(data)
    try:
        e, d = (np.asarray(a) for a in out)
        d = np.broadcast_to(d, (S,))
        ef, df = e.astype(float), d.astype(float)
    except (TypeError, ValueError):
        raise SpecError(f"the custom signal {name!r} must return (entry minutes, directions), one of each per session") from None
    if e.shape != (S,) or e.dtype == bool:
        raise SpecError(f"the custom signal {name!r} returned entry minutes of shape {e.shape} and type {e.dtype}: one whole minute per session ({S}) is needed")
    bad = ~np.isfinite(ef) | (ef != np.floor(ef)) | (ef < -1) | (ef >= MINUTES)
    if bad.any():
        raise SpecError(f"the custom signal {name!r} returned the entry minute {ef[bad][0]} on {data.dates[np.flatnonzero(bad)[0]]}: a whole minute from 0 to 389, or -1 for no trade, is needed")
    wrong = (ef >= 0) & ~np.isin(df, (-1.0, 0.0, 1.0))
    if wrong.any():
        raise SpecError(f"the custom signal {name!r} returned the direction {df[wrong][0]} on {data.dates[np.flatnonzero(wrong)[0]]}: +1, -1 or 0 is needed")
    trade = (ef >= 0) & (df != 0) & (ef < data.n_minutes)
    return np.where(trade, ef, -1).astype(np.int64), np.where(trade, df, 0).astype(np.int64)


def _first_true(cond: np.ndarray) -> np.ndarray:
    has = cond.any(axis=1)
    return np.where(has, np.argmax(cond, axis=1), -1)


def signals(spec: dict, data: LabData) -> tuple[np.ndarray, np.ndarray]:
    """(entry minute [S], direction [S]) of a normalised spec, before the split mask and filters' NaNs. -1 = no entry."""
    sym, e = spec["symbol"], spec["entry"]
    b = data.symbols[sym]
    S = len(data)
    nm = data.n_minutes.astype(int)
    if e["type"] == "custom":
        return custom_entries(Signal(CUSTOM[e["name"]]).ask(seal(data), sym, e.get("params", {})), data, e["name"])
    if e["type"] == "time":
        ent = np.where(e["at"] < nm, e["at"], -1)
        if spec["direction"] in ("long", "short"):
            d = np.full(S, 1 if spec["direction"] == "long" else -1)
        else:
            sig = spec["signal"]
            f = {"gap": {"feature": "gap_bp"}, "first_n": {"feature": "first_n_bp", "minutes": spec.get("signal_minutes", 30)},
                 "rel_strength": {"feature": "rel_strength_bp", "minutes": spec.get("signal_minutes", 30), "other": spec.get("other")},
                 "prev_return": {"feature": "prev_return_bp"}}[sig]
            v = np.where(available_from(f, data, sym) <= ent, feature(data, sym, f), np.nan)  # known in this session at this minute, or not used
            d = np.where(np.isfinite(v), np.sign(v), 0).astype(int) * (1 if spec["direction"] == "follow" else -1)
            ent = np.where(d != 0, ent, -1)
        return ent.astype(np.int64), d.astype(np.int64)
    # events: a condition on the CLOSE of bar t, filled at the open of bar t+1
    t = np.arange(MINUTES)[None, :]
    c = b.close
    if e["type"] == "or_break":
        n = e["minutes"]
        hi, lo = opening_range(data, sym, n)
        up, dn = c > hi[:, None], c < lo[:, None]
        start = n  # the range is complete when bar n-1 has closed; the first bar that can break it is bar n
    elif e["type"] == "prev_day_break":
        dd = daily_from_minutes(data, sym)
        known = tape(data, sym)["prev_ok"]
        ph, pl = np.where(known, _shift(dd["high"]), np.nan), np.where(known, _shift(dd["low"]), np.nan)
        up, dn = c > ph[:, None], c < pl[:, None]
        start = 0
    else:  # vwap_dev
        vw = vwap(data, sym)
        dev = (c / vw - 1) * 1e4
        up, dn = dev > e["bp"], dev < -e["bp"]
        start = 0
    with np.errstate(invalid="ignore"):
        valid = tape(data, sym)["valid"]
        up, dn = np.nan_to_num(up, nan=False).astype(bool) & valid, np.nan_to_num(dn, nan=False).astype(bool) & valid
    fill_min = max(e["from"], start + 1)
    window = (t + 1 >= fill_min) & (t + 1 <= e["until"]) & (t + 1 < nm[:, None])
    for f in spec["filters"]:  # an intraday filter becomes usable only from the minute it is known in that session
        window &= t + 1 >= available_from(f, data, sym)[:, None]
    window &= t + 1 >= _range_known(spec, data)[:, None]
    if e["side"] == "up":
        dn = np.zeros_like(dn)
    elif e["side"] == "down":
        up = np.zeros_like(up)
    hit = (up | dn) & window
    first = _first_true(hit)
    rows = np.arange(S)
    side = np.where(first >= 0, np.where(up[rows, np.maximum(first, 0)], 1, -1), 0)
    ent = np.where(first >= 0, first + 1, -1)
    dirn = spec["direction"]
    d = side if dirn == "follow" else -side if dirn == "fade" else np.full(S, 1 if dirn == "long" else -1) * (side != 0)
    return ent.astype(np.int64), d.astype(np.int64)


def _range_known(spec: dict, data: LabData) -> np.ndarray:
    """[S] the first fill minute at which every opening range the exits need is complete (NEVER where the session is too short for it)."""
    need = [x["minutes"] for k, x in spec["exit"].items() if k in ("stop", "target", "trail") and x["kind"] in ("or", "or_edge")]
    n = max(need, default=0)
    return np.where(n < data.n_minutes, n, NEVER)


def apply_filters(spec: dict, data: LabData, ent: np.ndarray) -> np.ndarray:
    """The entries whose filters all hold. A filter counts only if its feature is known at the minute THIS session's decision is taken, whatever
    produced the entry: a 200-minute return cannot select entries at minute 5."""
    ok = np.ones(len(data), bool)
    for f in spec["filters"]:
        ok &= available_from(f, data, spec["symbol"]) <= ent
        v = feature(data, spec["symbol"], {**f, "other": spec.get("other")})
        with np.errstate(invalid="ignore"):
            if "min" in f:
                ok &= v >= f["min"]
            if "max" in f:
                ok &= v <= f["max"]
        ok &= np.isfinite(v)
    return np.where(ok, ent, -1)


# ----------------------------------------------------------------------------- execution
def _distance(spec_part: dict | None, data: LabData, sym: str) -> tuple[np.ndarray, np.ndarray]:
    """(fraction of the entry price, absolute price) of a stop/target/trail distance, per session; NaN = none."""
    S = len(data)
    if not spec_part or spec_part["kind"] == "or_edge":  # a level, passed to the kernel separately (`_stop_level`)
        return np.full(S, np.nan), np.full(S, np.nan)
    k, v = spec_part["kind"], spec_part["value"]
    if k == "pct":
        return np.full(S, v / 100.0), np.zeros(S)
    if k == "or":
        hi, lo = opening_range(data, sym, spec_part["minutes"])
        return np.zeros(S), v * (hi - lo)
    return np.zeros(S), v * atr(data, sym, spec_part["days"])


def _stop_level(spec_part: dict | None, data: LabData, sym: str, dirn: np.ndarray) -> np.ndarray:
    """The stop PRICE per session for a level stop (or_edge: the opening range's low for a long, its high for a short); NaN
    for distance stops."""
    if not spec_part or spec_part["kind"] != "or_edge":
        return np.full(len(data), np.nan)
    hi, lo = opening_range(data, sym, spec_part["minutes"])
    return np.where(dirn > 0, lo, np.where(dirn < 0, hi, np.nan))


def _walk(O, H, L, C, V, last, nm, row, ent, dirn, xmin, sf, sa, tf, ta, rf, ra, slv, tol, bounds):
    """Per trade i, in session row[i]: walk the bars from the fill to the exit. Returns entry price, for the conservative (stop first) and optimistic
    (target first) bounds the exit price, exit minute and reason (codes in REASONS), the fill minute, and of the conservative one the longest run of missing
    minutes the position was held through, how many minutes after the due exit its price was printed (negative: the last close before it was used), the
    column of the minute-price table its exit belongs to (390: the close), and how many minutes were missing in all while it was held. A minute exists when V
    says so. An unresolved exit has a reason and no price."""
    n = ent.shape[0]
    epx = np.full(n, np.nan)
    fm = np.full(n, -1, np.int64)
    xpx = np.full((2, n), np.nan)
    xm = np.full((2, n), -1, np.int64)
    why = np.zeros((2, n), np.int64)
    hole = np.zeros(n, np.int64)
    late = np.zeros(n, np.int64)
    col = np.full(n, -1, np.int64)
    gone = np.zeros(n, np.int64)
    for i in range(n):
        s = row[i]
        e = ent[i]
        lb = last[s]
        if e < 0 or lb < 0 or e > lb:
            continue
        while e <= lb and not V[s, e]:  # the fill is the first bar at or after e that exists
            e += 1
        if e > lb:
            continue
        end = xmin[i] if xmin[i] >= 0 else 10_000
        if end <= e:
            continue
        p0 = O[s, e]
        d = dirn[i]
        epx[i] = p0
        fm[i] = e  # the minute actually filled: later than the signal's when bars are missing (a halt)
        sd = sf[i] * p0 + sa[i]
        td = tf[i] * p0 + ta[i]
        rd = rf[i] * p0 + ra[i]
        stop = p0 - d * sd if sd == sd and sd > 0 else np.nan
        if slv[i] == slv[i]:  # a stop level: if the fill is already through it, the fill bar's open takes it at once
            stop = slv[i]
        tgt = p0 + d * td if td == td and td > 0 else np.nan
        for bound in range(bounds):
            best = p0
            done = False
            run = 0
            longest = 0
            missed = 0
            lag = 0
            c = -1
            t = e
            while t <= lb and t < end:
                if not V[s, t]:
                    run += 1
                    missed += 1
                    t += 1
                    continue
                if run > longest:
                    longest = run
                run = 0
                o, h, lo = O[s, t], H[s, t], L[s, t]
                st = stop
                if rd == rd and rd > 0:  # the trailing level uses the best price of bars already closed (and the fill)
                    tr = best - d * rd
                    if not (st == st) or (d > 0 and tr > st) or (d < 0 and tr < st):
                        st = tr
                hs = st == st and ((d > 0 and lo <= st) or (d < 0 and h >= st))
                hg = tgt == tgt and ((d > 0 and h >= tgt) or (d < 0 and lo <= tgt))
                os_ = st == st and ((d > 0 and o <= st) or (d < 0 and o >= st))
                og = tgt == tgt and ((d > 0 and o >= tgt) or (d < 0 and o <= tgt))
                if os_:
                    xpx[bound, i], xm[bound, i], why[bound, i], done = o, t, 1, True
                elif og:
                    xpx[bound, i], xm[bound, i], why[bound, i], done = o, t, 2, True
                elif hs and hg:
                    if bound == 0:
                        xpx[bound, i], xm[bound, i], why[bound, i], done = st, t, 1, True
                    else:
                        xpx[bound, i], xm[bound, i], why[bound, i], done = tgt, t, 2, True
                elif hs:
                    xpx[bound, i], xm[bound, i], why[bound, i], done = st, t, 1, True
                elif hg:
                    xpx[bound, i], xm[bound, i], why[bound, i], done = tgt, t, 2, True
                if done:
                    c = t
                    break
                best = max(best, h) if d > 0 else min(best, lo)
                t += 1
            if not done and end < 10_000:  # a clock exit: the open of its minute, or of the first bar within the tolerance after it
                t = end
                while t <= lb and not V[s, t]:
                    t += 1
                if t <= lb:
                    lag = t - end
                    longest = max(longest, run + lag)
                    missed += lag
                    xm[bound, i], c = t, t
                    xpx[bound, i], why[bound, i] = O[s, t], (3 if lag <= tol else 5)
                else:  # nothing printed from the exit minute on: the close of the last bar, if that is recent enough
                    lag = -(end - lb)
                    xm[bound, i], c = lb, lb + 1
                    if end - (lb + 1) <= tol:
                        xpx[bound, i], why[bound, i] = C[s, lb], 3
                    else:
                        why[bound, i] = 6
            elif not done:  # end of day: the session's last bar close (13:00 on a shortened session), if the tape reaches it
                lag = -(nm[s] - 1 - lb)
                xm[bound, i], c = lb, 390
                if -lag <= tol:
                    xpx[bound, i], why[bound, i] = C[s, lb], 4
                else:
                    why[bound, i] = 6
            if bound == 0:
                hole[i], late[i], col[i], gone[i] = longest, lag, c, missed
    return epx, xpx, xm, why, fm, hole, late, col, gone


_walk_fast = njit(cache=True, nogil=True)(_walk) if njit else _walk


_EVALUATOR = object()  # passed by evaluate / evaluate_grid only: their calls are authorised and recorded


def _guard(data: LabData, ent: np.ndarray, via) -> None:
    """Outside the recording evaluator the lab executes synthetic histories only, and of those development sessions only.
    The protocol records every evaluation of every configuration, development included: an unrecorded run on the stored
    history would be a trial the family-wise test and the trial counts never see. (Procedure, not security: the bars
    themselves are readable.) Trade-by-trade detail of a recorded evaluation: `evaluate(..., trades=True)`."""
    if via is _EVALUATOR:
        return
    if not str(data.fingerprint).startswith("synthetic:"):
        raise P.ProtocolError("The stored history is evaluated through strategy.evaluate or evaluate_grid, which record every evaluation; run/execute called "
                              "directly take synthetic data (data.from_arrays) only.")
    last = np.datetime64(P.bounds("development")[1], "D")
    if (data.dates[np.asarray(ent) >= 0] > last).any():
        raise P.ProtocolError("Sessions after development are evaluated through strategy.evaluate, which records them; run/execute called directly cover development only.")


def _ready(spec: dict, data: LabData, ent: np.ndarray, dirn: np.ndarray) -> np.ndarray:
    """[S] whether everything the exits need is known when the position is opened. A stop/target that is needed but unknown for a session (no ATR yet, a
    range that is not complete by the entry) means no trade that session, not a trade without it."""
    x, sym = spec["exit"], spec["symbol"]
    need = _range_known(spec, data) <= ent
    for part in ("stop", "target", "trail"):
        if part in x and x[part]["kind"] == "or_edge":
            need &= np.isfinite(_stop_level(x[part], data, sym, dirn))
        elif part in x:
            f_, a_ = _distance(x[part], data, sym)
            need &= np.isfinite(f_) & np.isfinite(a_) & (f_ * 1 + a_ > 0)
    return need


def execute(spec: dict, data: LabData, ent: np.ndarray, dirn: np.ndarray, use_numba: bool = True, _via=None) -> dict:
    _guard(data, ent, _via)
    sym = spec["symbol"]
    b = data.symbols[sym]
    x = spec["exit"]
    S = len(data)
    xmin = np.full(S, -1, np.int64) if x["at"] == "eod" else np.where(x["at"] < data.n_minutes, x["at"], -1).astype(np.int64)
    sf, sa = _distance(x.get("stop"), data, sym)
    tf, ta = _distance(x.get("target"), data, sym)
    rf, ra = _distance(x.get("trail"), data, sym)
    dirn = np.asarray(dirn).astype(np.int64)
    slv = _stop_level(x.get("stop"), data, sym, dirn)
    ent = np.where(_ready(spec, data, np.asarray(ent), dirn), ent, -1).astype(np.int64)
    fn, q = _walk_fast if use_numba else _walk, tape(data, sym)
    O, H, L, C = (np.ascontiguousarray(b.bars[i]) if not b.bars[i].flags.c_contiguous else b.bars[i] for i in range(4))
    nm = data.n_minutes.astype(np.int64)
    epx, xpx, xm, why, fm, hole, late, col, gone = fn(O, H, L, C, q["valid"], q["last"], nm, np.arange(S), ent, dirn, xmin, sf, sa, tf, ta, rf, ra, slv, HOLE_TOLERANCE, 2)
    due = np.where(xmin >= 0, xmin, nm)
    why = np.where((why == 6) & (b.last_bar >= np.minimum(due, nm - 1 - HOLE_TOLERANCE)) & (b.last_bar > q["last"]), 7, why)  # the tape goes on, without a usable price
    # entry_min is the minute filled (what the drift baseline and the placebo must use); signal_min the minute the signal
    # asked for (what a custom signal returned, compared by the replay audit). They differ only when bars are missing.
    return {"entry_px": epx, "exit_px": xpx, "exit_min": xm, "reason": why, "entry_min": fm, "signal_min": ent, "direction": dirn, "hole": hole, "late": late, "exit_col": col, "missing": gone,
            "due_min": due, "levels": (sf, sa, tf, ta, rf, ra, slv)}


def net_bp(spec: dict, ex: dict, cost_mult: float = 1.0, bound: int = 0) -> np.ndarray:
    """Net return per session in basis points of the entry notional, NaN where no trade. Costs per side of notional (the
    exit side on the exit notional), plus the stop surcharge on a stop fill."""
    c = P.COST_BP[spec["symbol"]] * cost_mult
    e, x, d = ex["entry_px"], ex["exit_px"][bound], ex["direction"]
    with np.errstate(all="ignore"):
        rel = x / e
        g = d * (rel - 1) * 1e4
        return g - c - c * rel - np.where(ex["reason"][bound] == 1, P.STOP_EXTRA_BP * cost_mult * rel, 0.0)


def minute_prices(data: LabData, sym: str) -> np.ndarray:
    """[S, 391] the open of each minute's bar, and the session's close in column 390. NaN where the tape has none."""
    def g():
        b, q = data.symbols[sym], tape(data, sym)
        lc = np.where(q["close_ok"], b.close[np.arange(len(data)), np.maximum(q["last"], 0)], np.nan)
        return np.concatenate([np.where(q["valid"], b.open, np.nan), lc[:, None]], axis=1)
    return _feat(data, ("minute_prices", sym), g)


def drift_baseline(data: LabData, sym: str, mask: np.ndarray) -> np.ndarray:
    """M[k]: mean over the split's sessions of log(price at minute k / first open), where the price at minute k is the bar's
    open and k = 390 the session's last close. The unconditional long return from minute a to b is exp(M[b] - M[a]) - 1.
    It is a description of the whole split: for any one trade it also averages sessions that came LATER (`excess_mean_bp`, the second stored vector).
    `drift_trailing` is the version known at the time. A session whose tape starts late or stops early is left out of both."""
    def g():
        d = daily_from_minutes(data, sym)
        use = mask & d["whole"]
        with np.errstate(all="ignore"), warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            return np.nanmean(np.log(minute_prices(data, sym)[use] / d["open"][use][:, None]), axis=0) if use.any() else np.full(MINUTES + 1, np.nan)
    return _feat(data, ("drift", sym, hash(np.packbits(mask).tobytes()), int(mask.size)), g)


def drift_trailing(data: LabData, sym: str) -> np.ndarray:
    """[S, 391] for each session the same mean path over EARLIER sessions only (expanding, from the start of the history held; full-length sessions with a
    whole tape), NaN until BASELINE_MIN_SESSIONS of them exist. Nothing of the session itself or after it is in its row."""
    def g():
        d = daily_from_minutes(data, sym)
        with np.errstate(all="ignore"):
            x = np.log(minute_prices(data, sym) / d["open"][:, None])
        ok = np.isfinite(x) & (d["whole"] & (data.n_minutes == MINUTES))[:, None]
        n, c = np.cumsum(ok, axis=0), np.cumsum(np.where(ok, x, 0.0), axis=0)
        out = np.full(x.shape, np.nan)
        out[1:] = np.where(n[:-1] >= BASELINE_MIN_SESSIONS, c[:-1] / np.maximum(n[:-1], 1), np.nan)
        return out
    return _feat(data, ("drift_trailing", sym), g)


def excess_bp(spec: dict, data: LabData, ex: dict, net: np.ndarray, mask: np.ndarray, trailing: bool = False) -> np.ndarray:
    """Net return less what the symbol's average path earned between the same two minutes, signed by the direction. The average is the split's
    (`drift_baseline`, later sessions included) or, with `trailing`, that of the sessions before each trade (`drift_trailing`; NaN while there are too few)."""
    ok = np.isfinite(net)
    base = np.full(net.shape, np.nan)
    em, xm = ex["entry_min"], ex["exit_col"]
    if trailing:
        M, s = drift_trailing(data, spec["symbol"]), np.flatnonzero(ok)
        to = np.where((ex["reason"][0] == 4) & (data.n_minutes < MINUTES), data.n_minutes, xm)  # a shortened session is held to 13:00, not to 16:00
        base[ok] = (np.exp(M[s, to[ok]] - M[s, em[ok]]) - 1) * 1e4
    else:
        M = drift_baseline(data, spec["symbol"], mask)
        base[ok] = (np.exp(M[xm[ok]] - M[em[ok]]) - 1) * 1e4
    return net - ex["direction"] * base


# ----------------------------------------------------------------------------- the look-ahead audit
NOT_AUDITED = "not audited: the evaluation failed before the audit"
AUDIT_GROUPS = 30  # sessions changed in one replay are this many apart, so that windows of up to 24 earlier sessions stay as they were
AUDIT_AHEAD = 4  # sessions after each audited one that are changed with it
AUDIT_SAMPLE = 40  # sessions, spread over the whole history, replayed on a history that ends with them: nothing later is known, however far ahead a rule looks
AUDIT_ROUNDS = 2  # replays of every session: one cut at the entry, one elsewhere. The same for a grid row and for a full evaluation: either can become a candidate
AUDIT_SECONDS = 300.0  # an audit that cannot be finished in this time is not passed
_audits: dict = {}  # (the signal's identity, params, symbol, data, rounds, sample) -> result: a grid over exits audits its signal once


def _keep(key, value: dict) -> dict:
    if len(_audits) >= 256:
        _audits.clear()
    _audits[key] = value
    return value


def _differs(e0, d0, e1, d1, cut):
    """Whether two answers disagree about what was decided by minute `cut`: an entry at or before it that appears, vanishes, moves or turns round."""
    f0, f1 = (e0 >= 0) & (e0 <= cut), (e1 >= 0) & (e1 <= cut)
    return (f0 != f1) | (f0 & f1 & ((e0 != e1) | (d0 != d1)))


def _alike(e0, d0, e, d) -> float:
    """How far two answers agree beyond chance (Cohen's kappa), in the reading in which they agree most: which sessions have an entry and on which side; where both have one, on
    which side; and at which minute. 0 where a reading always has the same value: that carries nothing."""
    a, b = np.where(e0 >= 0, d0, 0), np.where(e >= 0, d, 0)
    both, best = (e0 >= 0) & (e >= 0), 0.0
    for x, y in ((a, b), (a[both], b[both]), (e0[both], e[both])):
        if x.size < 30:
            continue
        chance = float(sum(np.mean(x == v) * np.mean(y == v) for v in np.unique(x)))
        if chance < 1 - 1e-6:
            best = max(best, (float(np.mean(x == y)) - chance) / (1 - chance))
    return best


def _audit(ask, data: LabData, rounds: int, sample: int, seed: int | None, grouped: bool, only: np.ndarray | None = None, elsewhere: bool = False) -> dict:
    """Replay a decision rule on histories whose future was taken away or replaced, and compare what it had decided by then.

    ask(history) -> (entry minutes, directions), always on a private copy (data.Replay). Its answer on the whole history, asked the same way, is what the
    evaluation uses (`_e`, `_d`). Every session is cut once per round: at its entry in one round; in the other shortly or long after it, where the entry must
    still stand, or before it, where nothing may be said yet. A session without an entry is cut where a session with one would be. So neither the cut nor
    what follows it (another real day, joined on) tells a rule whether it had traded. What was decided by the cut must be the same.
      1. `sample` sessions spread over the whole history, half with an entry, each alone: nothing at all is known after it, or it goes on otherwise.
      2. all sessions (`grouped`), 1 in AUDIT_GROUPS changed per replay. A difference here is a suspicion only: a rule that averages yesterday's bars rightly
         answers otherwise when yesterday was changed.
      3. every suspicion again, with the same future and fewer and fewer sessions changed with it, until it is gone or stands with nothing before it changed.
         Only the latter is a failure, and none is left open.
    `passed` is True only when all of this was done. The seed is new each time and recorded: a rule cannot be tried until it slips through one fixed draw.
    `elsewhere`: it is also asked, twice, on a market of which only the dates and the lengths of the sessions are left. `same_every_day`: it does the same in every
    session, which carries nothing. `fixed_pattern`: it does not, and its answers there are the same ones: they do not come from the prices."""
    t0 = time.perf_counter()
    seed = secrets.randbits(32) if seed is None else int(seed)
    S, nm, rng, rep = len(data), data.n_minutes.astype(np.int64), np.random.default_rng(seed), Replay(data, seed)
    out = {"kind": "replay", "audited": True, "passed": False, "sessions": S, "seed": seed}
    e0, d0 = ask(rep.asof([]))
    t1 = time.perf_counter()
    e1, d1 = ask(rep.asof([]))
    one = time.perf_counter() - t1
    out.update(_e=e0, _d=d0)
    if not (np.array_equal(e0, e1) and np.array_equal(d0, d1)):
        return {**out, "reason": "it gives different answers on the same history, so nothing about it can be checked", "changed_after_noise": [], "changed_after_cut": [], "perturbed_sessions": 0}
    pool = np.arange(S) if only is None else np.flatnonzero(only)
    fired = e0[pool][e0[pool] >= 0]
    runs, seen, alone_, noise, cutoff, errors, unfinished = 0, np.zeros(S, int), np.zeros(S, bool), set(), set(), [], None
    least = sample + (rounds * min(AUDIT_GROUPS, S) if grouped else 0)
    if one * least > AUDIT_SECONDS:
        unfinished = f"one answer takes {one:.2g} s and the audit needs at least {least} of them, in {AUDIT_SECONDS:.0f} s"
    half = rng.random(S) < 0.5

    def cuts(rnd: int) -> np.ndarray:
        at = np.minimum(np.where(e0 >= 0, e0, rng.choice(fired, S) if fired.size else rng.integers(1, nm)), nm - 1)
        after = at + np.ceil(np.exp(rng.random(S) * np.log(np.maximum(nm - at, 1)))).astype(np.int64)  # one minute later as likely as an hour later; nm: only later sessions are changed
        before = np.where(e0 >= 0, rng.integers(0, at + 1), rng.integers(1, nm + 1))
        there = half if rnd % 2 == 0 else ~half
        if rounds == 1:
            there = rng.random(S) < 0.6
        return np.where(there, at, np.where(rng.random(S) < 0.7, np.minimum(after, nm), before))

    def late() -> bool:
        nonlocal unfinished
        if unfinished is None and time.perf_counter() - t0 > AUDIT_SECONDS:
            unfinished = f"{int((seen[pool] >= rounds).sum())} of {pool.size} sessions were replayed in {AUDIT_SECONDS:.0f} s"
        return unfinished is not None

    def replay(changes, ahead, end):
        """The rule's answer on one changed history; a rule that cannot take a tape that stops is asked again with one that goes on."""
        nonlocal runs
        for soft in (False, True):
            runs += 1
            then = rep.asof([(s, c, (h or 1) if soft else h, *key) for s, c, h, *key in changes], AUDIT_AHEAD if soft else ahead, None if soft else end)
            try:
                return ask(then)
            except Exception as err:
                last = f"{type(err).__name__}: {err}"[:160]
            finally:
                rep.restore()
        raise SpecError(last)

    def compare(changes, e, d) -> np.ndarray:
        """Which of the changed sessions came out otherwise. No session before the first of them may have moved at all."""
        first = changes[0][0]
        moved = np.flatnonzero((e[:first] != e0[:first]) | (d[:first] != d0[:first]))
        cutoff.update(int(i) for i in moved[-3:])
        r, c = np.array([x[0] for x in changes]), np.array([x[1] for x in changes])
        return _differs(e0[r], d0[r], e[r], d[r], c)

    c0 = cuts(0)
    for part in (pool[e0[pool] >= 0], pool[e0[pool] < 0]):
        k = min((sample + 1) // 2, part.size)
        edges = np.linspace(0, part.size, k + 1).astype(int)
        for i in range(k):
            if noise or cutoff or late():
                break
            s = int(part[rng.integers(edges[i], edges[i + 1])])
            x = [(s, int(c0[s]), (0, 1, -1, 2, 0, -2)[i % 6], rounds)]
            try:
                bad = compare(x, *replay(x, AUDIT_AHEAD if i % 4 == 1 else 0, None if i % 4 == 1 else s))
            except SpecError as err:
                errors.append({"date": str(data.dates[s]), "error": str(err)})
                break
            alone_[s] = True
            if bad[0]:
                noise.add(s)
    suspicious: dict[tuple, tuple] = {}
    raised = again = 0
    if grouped and not (noise or cutoff or errors):
        for rnd in range(rounds):
            c = c0 if rnd == 0 else cuts(rnd)
            for g in rng.permutation(min(AUDIT_GROUPS, S)):
                if cutoff or errors or late():
                    break
                rows = np.arange(g, S, AUDIT_GROUPS)
                how = rng.choice([0, 1, -1, 2, -2], rows.size, p=[0.16, 0.21, 0.21, 0.21, 0.21])
                x = [(int(s), int(c[s]), int(h), rnd) for s, h in zip(rows, how)]
                try:
                    bad = compare(x, *replay(x, AUDIT_AHEAD, None))
                except SpecError as err:
                    errors.append({"date": None, "error": str(err)})
                    break
                seen[rows] += 1
                suspicious.update({(q[0], rnd): q for q, b in zip(x, bad) if b and (only is None or only[q[0]])})
        raised, width = len(suspicious), 2 * AUDIT_GROUPS
        while suspicious and not (noise or cutoff or errors):  # each pass changes sessions twice as far apart as the one before; at the end, one at a time
            todo = sorted(suspicious.values())
            while todo and not (noise or cutoff or errors or late()):
                pick, rest = [], []
                for q in todo:
                    (pick if not pick or q[0] - pick[-1][0] >= width else rest).append(q)
                todo, again = rest, again + 1
                try:
                    bad = compare(pick, *replay(pick, AUDIT_AHEAD, None))
                except SpecError as err:
                    errors.append({"date": None, "error": str(err)})
                    break
                if bad[0]:  # nothing before this one was changed
                    noise.add(pick[0][0])
                for q, b in zip(pick, bad):
                    if not b:
                        del suspicious[(q[0], q[3])]
            if unfinished is not None:
                break
            width *= 2
    checked = (seen >= rounds) if grouped else alone_
    ok = not (noise or cutoff or errors or suspicious or unfinished) and (not grouped or bool(checked[pool].all()))
    out.update(passed=ok, sessions_checked=int(checked[pool].sum()), with_entry=int((checked & (e0 >= 0))[pool].sum()), without_entry=int((checked & (e0 < 0))[pool].sum()), perturbed_sessions=int((alone_ | (seen > 0)).sum()),
               replays=runs, suspicions=raised, suspicions_replayed_alone=again, changed_after_noise=[str(data.dates[i]) for i in sorted(noise)[:10]], changed_after_cut=[str(data.dates[i]) for i in sorted(cutoff)[:10]])
    if errors:
        out["errors"] = errors[:3]
    if not ok and not (noise or cutoff):
        out["reason"] = (f"it fails on the history as it stood on {errors[0]['date'] or 'some days'} ({errors[0]['error']})" if errors else
                         f"the audit was not finished: {unfinished}. A slow rule needs a longer limit (strategy.AUDIT_SECONDS), or fewer computations per call")
    if ok and grouped and fired.size:  # does it read what it is given at all?
        try:
            e, d = replay([(int(s), 0, int(h)) for s, h in zip(range(0, S, 7), rng.choice([1, -1], S))], 0, None)
            out["reads_its_data"] = bool((e != e0).any() or (d != d0).any())
            if not out["reads_its_data"]:
                out["note"] = "Its entries did not react to any change of the bars it is given: it is a calendar rule, or it takes them from what it carries."
        except SpecError:
            out["reads_its_data"] = None
    if ok and elsewhere and fired.size:
        body = np.flatnonzero((nm == MINUTES) & (np.arange(S) >= min(60, S // 10)))
        out["same_every_day"] = bool(body.size >= 30 and (e0[body] == e0[body[0]]).all() and (d0[body] == d0[body[0]]).all() and e0[body[0]] >= 0)
        found, other = [], []
        for k in range(2):
            then = rep.asof([(s, 0, int(h), rounds + 1 + k) for s, h in enumerate(rng.choice([1, -1], S))], 0, None)
            rep.vix[:] = rng.permutation(rep.vix)
            try:
                e, d = ask(then)
                found.append(_alike(e0[body], d0[body], e[body], d[body]))
                other.append((e, d))
                out["reads_its_data"] = bool(out.get("reads_its_data") or (e != e0).any() or (d != d0).any())
            except Exception:  # noqa: BLE001 - it cannot take such a market: nothing is known, and `reads_its_data` stands
                break
            finally:
                rep.restore()
        if len(found) == 2:
            out.update(agreement_on_other_prices=round(min(found), 3), fixed_pattern=min(found) >= FIXED_AGREEMENT and not out["same_every_day"], _other=other)
    out["seconds"] = round(time.perf_counter() - t0, 3)
    return out


def _a_calendar(ask, data: LabData, a: dict, carried: int) -> dict:
    """Whether the dates a signal is said to go by are a calendar and not a table of single days: {holds, why}. It may carry CALENDAR_MAX values, and must answer
    the same when the same history lies CALENDAR_MOVES days later and, if it reads no price, when the history starts later. (Up to 3 in 100 of its entries may
    differ: a holiday that was introduced or moved.)"""
    if carried > CALENDAR_MAX:
        return {"holds": False, "why": f"it carries {carried} values, and a calendar needs at most {CALENDAR_MAX}"}
    e0, d0 = a["_e"], a["_d"]

    def differs(e, d, k: int = 0, skip: int = 0) -> bool:
        x, y, u, w = e0[k + skip:], d0[k + skip:], e[skip:], d[skip:]
        either = (x >= 0) | (u >= 0)
        return bool((((x != u) | (y != w)) & either).sum() > 0.03 * max(1, either.sum()))
    try:
        for days in CALENDAR_MOVES:
            if differs(*ask(LabData(data.dates.astype("datetime64[D]") + np.timedelta64(days, "D"), data.n_minutes, data.vix_prev, data.symbols, data.fingerprint, data.source))):
                return {"holds": False, "why": f"on the same history {days // 365} years later its answers are others: it goes by single years or days"}
        k = min(40, len(data) // 4)
        tail = {s: SymbolBars(s, b.bars[:, k:], b.last_bar[k:], b.first_bar[k:], b.dividend[k:], b.split[k:], b.prev_close_adj[k:], b.daily[:, k:], b.adjustment) for s, b in data.symbols.items()}
        if a.get("reads_its_data") is not True and differs(*ask(LabData(data.dates[k:], data.n_minutes[k:], data.vix_prev[k:], tail, data.fingerprint, data.source)), k, 25):
            return {"holds": False, "why": "its answers depend on the day the history starts"}
    except Exception as err:  # noqa: BLE001 - a table has no answer for a year it does not hold
        return {"holds": False, "why": f"it has no answer when the same history lies some years later ({type(err).__name__}: {err})"[:200]}
    return {"holds": True}


def audit_signal(name: str, params: dict, sym: str, data: LabData, rounds: int = AUDIT_ROUNDS, sample: int = AUDIT_SAMPLE, seed: int | None = None) -> dict:
    """The audit of a custom signal's own entries (before masks and filters), kept per identity of the signal (code and everything it carries), params, symbol
    and data. `_e` and `_d` are its answers: the evaluation trades these, so what is evaluated is what was audited. `signal` is that identity."""
    sig = Signal(CUSTOM[name])
    who, own = sig.describe(), Signal._feed(_NAMELESS, params or {}, hashlib.sha256(), {})
    who = {"name": name, **who, "in_params": own, **({"outside": OUTSIDE[name]} if name in OUTSIDE else {}), **({"calendar": CALENDAR[name]} if name in CALENDAR else {})}
    key = ("signal", who["sha"], json.dumps(params, sort_keys=True, default=str), sym, content_key(data), rounds, sample, OUTSIDE.get(name), CALENDAR.get(name), seed)  # a seed asked for is a new audit; without one the first result stands
    kept = _audits.get(key)
    if kept is not None:
        return {**kept, "kept": True}
    total = who["values"] + own
    if (looks := sorted(sig.names & _FRAMES)):
        return {"kind": "replay", "audited": False, "passed": False, "signal": who,
                "reason": f"its code names {', '.join(looks)}: a program that looks into the calls around it reads the future, because they hold the whole history, and no replay shows it"}
    if total > CARRIED_MAX and name not in OUTSIDE:
        where = sorted([("its params", own), *((k, n) for k, (n, _) in who["carries"].items())], key=lambda x: -x[1])[0]
        return {"kind": "replay", "audited": False, "passed": False, "signal": who, "reason": f"it carries {total} values besides the history ({where[1]} of them in {where[0]}). The answers for single days can be "
                f"written into a table, and no replay can tell. Say what it is and when it was known: register_signal({name!r}, outside=\"...\"); up to {CARRIED_MAX} values need no statement"}
    ask = lambda d: custom_entries(sig.ask(d, sym, params), d, name)
    a = {**_audit(ask, data, rounds, sample, seed, grouped=True, elsewhere=True), "signal": who}
    if name in CALENDAR and a["passed"]:
        a["calendar"] = {"stated": CALENDAR[name], **_a_calendar(lambda d: ask(seal(d)), data, a, total)}
    if Signal(CUSTOM[name]).describe()["sha"] != who["sha"]:
        a.update(passed=False, reason="it changed something it carries while it was asked, so its answers depend on the calls before")
    if total > CARRIED_MAX:
        a["note"] = f"It carries {total} values besides the history, stated to be: {OUTSIDE[name]}. Nothing checked that. " + a.get("note", "")
    return _keep(key, a)


def decide(spec: dict, data: LabData) -> tuple[np.ndarray, np.ndarray]:
    """What a normalised spec decides in every session of a history: its signal, filters, and the figures its exits need, each as known at that minute."""
    ent, dirn = signals(spec, data)
    ent = _narrow(spec, data, ent, dirn)
    return ent, np.where(ent >= 0, dirn, 0).astype(np.int64)


def _narrow(spec: dict, data: LabData, ent: np.ndarray, dirn: np.ndarray) -> np.ndarray:
    """The entries of a signal that the filters leave and whose exits are ready."""
    ent = apply_filters(spec, data, ent)
    return np.where(_ready(spec, data, ent, dirn), ent, -1).astype(np.int64)


def audit_spec(spec: dict, data: LabData, sample: int = 12, seed: int | None = None, grouped: bool = False, only: np.ndarray | None = None) -> dict:
    """The same audit of a whole spec, built-in entries included: signal, direction, filters and the ranges its exits need. A full evaluation runs it."""
    used = [spec["symbol"]] + ([spec["other"]] if spec.get("other") in data.symbols else [])
    if spec["entry"]["type"] == "custom":
        used = list(data.symbols)
    small = LabData(data.dates, data.n_minutes, data.vix_prev, {k: data.symbols[k] for k in dict.fromkeys(used)}, data.fingerprint, data.source)

    def ask(d: LabData):
        with np.errstate(all="ignore"), warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return decide(spec, d)
    return {k: v for k, v in _audit(ask, small, 1, sample, seed, grouped, only).items() if not k.startswith("_")}


def decision_inputs(spec: dict, data: LabData, ent: np.ndarray) -> dict[str, np.ndarray]:
    """Every built-in figure the filters and the exits of a spec read, per session, as known at that session's entry (NaN: not known by then)."""
    sym, out = spec["symbol"], {}
    for f in spec.get("filters") or []:
        g = {**f, "other": spec.get("other")}
        out[":".join(str(g.get(k)) for k in ("feature", "minutes", "days"))] = np.where(available_from(g, data, sym) <= ent, feature(data, sym, g), np.nan)
    for part in ("stop", "target", "trail"):
        p = (spec.get("exit") or {}).get(part)
        if p and p["kind"] in ("or", "or_edge"):
            n = p["minutes"]
            for side, v in zip(("high", "low"), opening_range(data, sym, n)):
                out[f"range:{n}:{side}"] = np.where(np.where(n < data.n_minutes, n, NEVER) <= ent, v, np.nan)
        elif p and p["kind"] == "atr":
            out[f"atr:{p['days']}"] = atr(data, sym, p["days"])
    return out


def audit_inputs(spec: dict, data: LabData, ent: np.ndarray, sample: int = 6, seed: int = 11) -> dict:
    """The filters' and the exits' figures of a few traded sessions, computed again on a history that stops at the entry: each must come out the same."""
    now = decision_inputs(spec, data, ent)
    if not now or not (ent >= 0).any():
        return {"passed": True, "inputs": sorted(now), "sessions_checked": 0}
    key = ("inputs", tuple(sorted(now)), spec.get("other"), spec["symbol"], content_key(data), hashlib.sha256(ent.tobytes()).hexdigest()[:16], sample, seed)
    kept = _audits.get(key)
    if kept is None:
        rng, rep, bad = np.random.default_rng(seed), Replay(data, seed), []
        rows = np.flatnonzero(ent >= 0)
        rows = rng.choice(rows, size=min(sample, rows.size), replace=False)
        for s in rows:
            then = decision_inputs(spec, rep.asof([(int(s), int(ent[s]), 0)], 0, int(s)), ent)
            bad += [f"{k} on {data.dates[s]}" for k in now if not np.isclose(now[k][s], then[k][s], rtol=1e-9, atol=1e-9, equal_nan=True)]
            rep.restore()
        kept = _keep(key, {"passed": not bad, "inputs": sorted(now), "sessions_checked": int(rows.size), **({"changed": bad[:10]} if bad else {})})
    return kept


def check_custom(spec: dict, data: LabData, ent: np.ndarray, dirn: np.ndarray, seed: int | None = None, rounds: int = AUDIT_ROUNDS, mask: np.ndarray | None = None) -> dict:
    """The look-ahead audit of an evaluation with a custom signal: the signal itself replayed as of its decisions, with and without an entry (`audit_signal`;
    kept, so the rows of a grid over exits share it); that the entries evaluated are the ones it gives, none other and, within `mask`, none left out but by
    the filters; and the filters' and exits' own figures as of each entry. `passed` is True only when all of it was done and nothing changed. What it cannot
    see is what a signal knows from outside the history: it says how much it carries (`signal`) and refuses a table nobody accounts for."""
    a = audit_signal(spec["entry"]["name"], spec["entry"].get("params", {}), spec["symbol"], data, rounds, seed=seed)
    out = {k: v for k, v in a.items() if not k.startswith("_")}
    ent, dirn = np.asarray(ent).astype(np.int64), np.asarray(dirn).astype(np.int64)
    if out["passed"]:
        other = (ent >= 0) & ((ent != a["_e"]) | (dirn != a["_d"]))
        if mask is not None:
            want = _narrow(spec, data, a["_e"], a["_d"])
            other |= mask & (want >= 0) & (ent < 0)
        if other.any():
            out.update(passed=False, reason=f"the entries evaluated are not the ones it gives when it is asked again ({int(other.sum())} sessions, first {data.dates[np.flatnonzero(other)[0]]})")
    if out["passed"]:
        out["inputs"] = audit_inputs(spec, data, ent)
        if not out["inputs"]["passed"]:
            out.update(passed=False, reason=f"a filter or an exit reads a figure not known at the entry: {', '.join(out['inputs']['changed'][:3])}")
    if out["passed"] and mask is not None and a.get("_other") and not out.get("same_every_day"):
        out["knows_the_days"] = _knows_the_days(spec, data, mask, a["_other"])
    return out


def _knows_the_days(spec: dict, data: LabData, mask: np.ndarray, others: list) -> bool:
    """Whether what a signal answered on markets with other prices still earns on the real one, over the average session between the same minutes: a rule that reads the
    day from its prices knows nothing about these days there, and one that carries the days, in a table mixed with a real look at the prices, does. No figure is kept."""
    for e, d in others:
        x = run(spec, data, mask, _via=_EVALUATOR, entries=(e, d))["excess"][mask]
        x = x[np.isfinite(x)]
        if x.size < 30 or not x.std() > 0 or x.mean() / (x.std(ddof=1) / math.sqrt(x.size)) < KNOWS_T:
            return False
    return True


def _refusal(name: str, chk: dict) -> str:
    if chk.get("reason"):
        return f"The custom signal {name!r} did not pass the look-ahead audit: {chk['reason']} ({chk})."
    return f"The custom signal {name!r} changed its entries when bars after the decision were replaced or removed: it reads the future ({chk})."


# ----------------------------------------------------------------------------- evaluation
def run(spec: dict, data: LabData, mask: np.ndarray, use_numba: bool = True, _via=None, entries: tuple | None = None) -> dict:
    """Signals, filters, execution and per-session returns of one normalised spec, restricted to `mask` (no figures are
    recorded: the public entry points are `evaluate` and `evaluate_grid`). `entries`: the signal's answers, when they have already been given (audited)."""
    asked, dirn = signals(spec, data) if entries is None else entries
    ent = np.where(mask, apply_filters(spec, data, asked), -1)
    dirn = np.where(ent >= 0, dirn, 0)
    ex = execute(spec, data, ent, dirn, use_numba, _via)
    out = {"ex": ex, "net": {}, "mask": mask}
    # sessions with a signal whose filters or exits read something not known by then (no 20 earlier sessions yet, an incomplete tape): not traded, counted
    known = np.ones(len(data), bool)
    for v in decision_inputs(spec, data, asked).values():
        known &= np.isfinite(v)
    out["inputs_unknown"] = mask & (asked >= 0) & ~known
    for m in P.COST_STRESS:
        out["net"][m] = net_bp(spec, ex, m, 0)
    out["net_optimistic"] = net_bp(spec, ex, 1.0, 1)
    out["excess"] = excess_bp(spec, data, ex, out["net"][1.0], mask)
    out["excess_trailing"] = excess_bp(spec, data, ex, out["net"][1.0], mask, trailing=True)
    return out


def _bounds(spec: dict, data: LabData, r: dict, rows: np.ndarray) -> list[dict]:
    """What is known, and what could have been, of each unresolved trade. The rule, for a trade whose last bar before its due exit ended at minute a:
      bp_at_last_price  as if it had been closed at that bar's close
      bp_worst, bp_best that price moved by the most adverse and the most favourable move ANY whole, full-length session of the split made from its own close
                        of that bar to the due exit (or not moved, if all went one way), stopped at the rule's own stop (or trailing level) or target when that is nearer
    All net of the usual costs. The moves come from the whole split, later sessions too: this says how much is not known, it is no signal."""
    sym, ex, out = spec["symbol"], r["ex"], []
    b, q, nm = data.symbols[sym], tape(data, sym), data.n_minutes.astype(int)
    sf, sa, tf, ta, rf, ra, slv = ex["levels"]
    use = np.flatnonzero(r["mask"] & daily_from_minutes(data, sym)["whole"] & (nm == MINUTES))
    px = minute_prices(data, sym)
    c = P.COST_BP[sym]

    def bp(p: float, p0: float, d: int, stopped: bool = False) -> float:
        rel = p / p0
        return float(d * (rel - 1) * 1e4 - c - c * rel - (P.STOP_EXTRA_BP * rel if stopped else 0.0))
    for i in rows:
        p0, d, e = float(ex["entry_px"][i]), int(ex["direction"][i]), int(ex["entry_min"][i])
        due = min(int(ex["due_min"][i]), int(nm[i]))
        have = np.flatnonzero(q["valid"][i, :due])
        a = int(have[-1])
        last = float(b.close[i, a])
        to = MINUTES if due == MINUTES else due
        with np.errstate(all="ignore"):
            mv = px[use, to] / np.where(q["valid"][use, a], b.close[use, a], np.nan) - 1  # from the close, so that a jump right after it counts
        mv = mv[np.isfinite(mv)]
        t = {"date": str(data.dates[i]), "reason": REASONS[int(ex["reason"][0, i])], "direction": d, "entry_min": e, "entry_px": p0, "due_min": due, "last_min": a, "last_px": last,
             "bp_at_last_price": bp(last, p0, d), "bp_worst": None, "bp_best": None}
        if mv.size:
            down, up = min(0.0, float(mv.min())), max(0.0, float(mv.max()))
            bad, good = last * (1 + (down if d > 0 else up)), last * (1 + (up if d > 0 else down))
            level = slv[i] if np.isfinite(slv[i]) else p0 - d * (sf[i] * p0 + sa[i])
            if np.isfinite(rf[i]):
                held = have[have >= e]
                top = max(p0, float(b.high[i, held].max())) if d > 0 else min(p0, float(b.low[i, held].min()))
                tr = top - d * (rf[i] * p0 + ra[i])
                level = tr if not np.isfinite(level) or d * (tr - level) > 0 else level
            stopped = bool(np.isfinite(level) and d * (level - bad) > 0)
            goal = p0 + d * (tf[i] * p0 + ta[i])
            t["bp_worst"] = bp(float(level) if stopped else bad, p0, d, stopped)
            t["bp_best"] = bp(float(goal) if np.isfinite(goal) and d * (good - goal) > 0 else good, p0, d)
        out.append(t)
    return out


STATUSES = ("clean", "tolerated", "late_start", "thin", "held_through_hole", "delayed_exit", "late_fill", "unresolved")


def _status(spec: dict, data: LabData, ex: dict) -> np.ndarray:
    """[S] what the tape did to each trade, as an index into STATUSES (the last one that applies); -1 where there is none."""
    q, tol, why = tape(data, spec["symbol"]), HOLE_TOLERANCE, ex["reason"][0]
    delay, held = ex["entry_min"] - ex["signal_min"], np.maximum(ex["exit_min"][0] - ex["entry_min"], 0)
    out = np.where(why > 0, 0, -1)
    for k, hit in enumerate(((delay > 0) | (ex["hole"] > 0) | (ex["late"] != 0), ~q["open_ok"], ex["missing"] > np.maximum(tol, THIN_SHARE * held), ex["hole"] > tol,
                             why == DELAYED, delay > tol, why >= UNRESOLVED), start=1):
        out = np.where((why > 0) & hit, k, out)
    return out


def tape_report(spec: dict, data: LabData, r: dict, detail: int = 5) -> dict:
    """What the tape did to the trades of a run: figures that stand beside the mean, never inside it.
    clean / tolerated     trades priced on time; tolerated ones met holes of at most HOLE_TOLERANCE minutes (at the fill, while held, or at the exit)
    late_start            priced on time in a session whose tape starts late
    early_close           trades closed by a scheduled 13:00 close
    held_through_hole     closed on time after a longer halt or hole; late_fill: filled at the first bar after one; delayed_exit: due during one and closed at the first
                          price after it; thin: more than THIN_SHARE of the minutes held are missing, in holes of any size, and a stop hit in one of them cannot be
                          seen. All are in the mean, at prices that were printed; `mean_bp_without` is it without them
    missing_minutes       how many of the minutes held have no bar, over all trades
    unresolved            no usable exit price: in no mean. How many, why, when, and the mean with them at the last price, at worst and at best (`_bounds`)
    impossible_bars       bars of the split whose open or close lies outside their low and high: left out as if they were missing (`data.tape`)
    no_fill               signals at a minute after which the tape has no bar before the exit: no trade was made of them
    inputs_unknown        signals whose filter or exit figure was not known by then"""
    ex, net, mask, tol = r["ex"], r["net"][1.0], r["mask"], HOLE_TOLERANCE
    done, open_, state = np.isfinite(net) & mask, (ex["reason"][0] >= UNRESOLVED) & mask, _status(spec, data, ex)
    at = {k: done & (state == i) for i, k in enumerate(STATUSES)}
    early = done & (ex["reason"][0] == 4) & (data.n_minutes < MINUTES)
    none = mask & (ex["signal_min"] >= 0) & (ex["entry_min"] < 0) & (ex["signal_min"] < ex["due_min"])
    when = lambda m: [str(x) for x in data.dates[m][:50]]
    out = {"tolerance_minutes": tol, "clean": int(at["clean"].sum()), "tolerated": int(at["tolerated"].sum()), "unresolved": {"trades": int(open_.sum())}}
    if early.any():
        out["early_close"] = int(early.sum())
    if at["late_start"].any():
        out["late_start"] = {"trades": int(at["late_start"].sum()), "dates": when(at["late_start"])}
    real = ("thin", "held_through_hole", "delayed_exit", "late_fill")
    if any(at[k].any() for k in real):
        rest = done & ~np.logical_or.reduce([at[k] for k in real])
        out.update({k: {"trades": int(at[k].sum()), "dates": when(at[k])} for k in real}, mean_bp_without=float(net[rest].mean()) if rest.any() else None)
    if (done & (ex["missing"] > 0)).any():
        out["missing_minutes"] = {"missing": int(ex["missing"][done].sum()), "of": int(np.maximum(ex["exit_min"][0] - ex["entry_min"], 0)[done].sum())}
    if none.any():
        out["no_fill"] = {"signals": int(none.sum()), "dates": when(none)}
    if r["inputs_unknown"].any():
        out["inputs_unknown"] = int(r["inputs_unknown"].sum())
    if (odd := tape(data, spec["symbol"])["impossible"][mask]).any():
        out["impossible_bars"] = {"bars": int(odd.sum()), "sessions": int((odd > 0).sum())}
    if open_.any():
        rows = np.flatnonzero(open_)
        b = _bounds(spec, data, r, rows)
        total, n = float(net[done].sum()), int(done.sum())
        mean = lambda k: None if any(t[k] is None for t in b) else (total + sum(t[k] for t in b)) / (n + len(b))
        if len(b) <= AT_WORST_MAX:  # each of them, for the verdict to judge the rule with them in it
            out["unresolved"]["at_worst"] = [[t["date"], None if t["bp_worst"] is None else round(t["bp_worst"], 3)] for t in b]
        out["unresolved"].update(
                                 reasons={k: sum(t["reason"] == k for t in b) for k in REASONS[UNRESOLVED:] if any(t["reason"] == k for t in b)}, dates=when(open_),
                                 mean_bp_at_last_price=mean("bp_at_last_price"), mean_bp_worst=mean("bp_worst"), mean_bp_best=mean("bp_best"), detail=b[:detail],
                                 rule=("In no mean. At the last price: closed at the last bar before the due exit. Worst and best: that price moved by the most adverse and most favourable "
                                       "move any whole session of the split made over the same minutes, stopped at the rule's own stop or target when nearer."))
    return out


def same_every_session(r: dict, data: LabData) -> float | None:
    """The share of the split's full-length sessions traded between the same two minutes and on the same side, at the commonest of these: near 1 the rule is the average
    session itself, and a benchmark made of average sessions says nothing about it (`evidence15.is_its_benchmark`). None when nothing was traded."""
    ex, use = r["ex"], r["mask"] & (data.n_minutes == MINUTES)
    got = use & (ex["entry_min"] >= 0)
    if not got.any():
        return None
    _, n = np.unique(np.stack([ex["entry_min"][got], ex["exit_min"][0][got], ex["direction"][got]]), axis=1, return_counts=True)
    return round(float(n.max() / use.sum()), 4)


def quick_metrics(net: np.ndarray, net2: np.ndarray, net4: np.ndarray, opt: np.ndarray, excess: np.ndarray, reasons: np.ndarray, dates: np.ndarray, trailing: np.ndarray | None = None) -> dict:
    """The figures recorded for every evaluation (the bootstrap and placebo are in stats.report, run for full evaluations). `excess_mean_bp` is measured
    against the whole split's average path, `excess_trailing_mean_bp` against that of the sessions before each trade (over the trades that have one)."""
    t = np.isfinite(net)
    n = int(t.sum())
    odd = {REASONS[k]: int((reasons == k).sum()) for k in range(DELAYED, len(REASONS)) if (reasons == k).any()}  # delayed or unresolved: named only when there are any
    if n == 0:
        return {"trades": 0, **({"exits": odd} if odd else {})}
    x = net[t]
    daily = np.where(t, net, 0.0)
    sd = daily.std(ddof=1) if daily.size > 1 else 0.0
    wins, losses = x[x > 0].sum(), -x[x < 0].sum()
    years = {}
    yr = dates.astype("datetime64[Y]").astype(int) + 1970
    for y in np.unique(yr[t]):
        sel = t & (yr == y)
        years[str(int(y))] = {"trades": int(sel.sum()), "mean_bp": round(float(net[sel].mean()), 3)}
    eq = np.cumsum(daily)
    rc = reasons[t]
    return {"trades": n, "mean_bp": float(x.mean()), "mean_bp_2x": float(net2[t].mean()), "mean_bp_4x": float(net4[t].mean()), "mean_bp_optimistic": float(opt[t].mean()),
            "excess_mean_bp": float(np.nanmean(excess[t])) if np.isfinite(excess[t]).any() else None, "per_10k_usd": float(x.mean()), "win_rate": float((x > 0).mean()), "profit_factor": float(wins / losses) if losses > 0 else None,
            "sharpe_annual": float(daily.mean() / sd * math.sqrt(252)) if sd > 0 else None, "max_drawdown_bp": float((np.maximum.accumulate(np.concatenate([[0], eq]))[1:] - eq).max()),
            "worst_day_bp": float(x.min()), "cvar5_bp": float(np.sort(x)[: max(1, int(math.ceil(P.CVAR_LEVEL * n)))].mean()), "t_naive": float(x.mean() / (x.std(ddof=1) / math.sqrt(n))) if n > 1 and x.std() > 0 else None,
            "exits": {**{REASONS[k]: int((rc == k).sum()) for k in range(1, DELAYED)}, **odd}, "sessions": int(dates.size), "by_year": years,
            **({} if trailing is None else {"excess_trailing_mean_bp": float(np.nanmean(trailing[t])) if np.isfinite(trailing[t]).any() else None, "excess_trailing_trades": int(np.isfinite(trailing[t]).sum())})}


def _view(data: LabData, split: str, role: str, asset: str = "underlying"):
    v, mask = P.view(data, split, role, asset)
    return v, mask


def trade_list(spec: dict, data: LabData, r: dict, mask: np.ndarray) -> list[dict]:
    """The trades of a run, one dict each: session, fill minute and price, exit minute, price and reason (conservative
    bound), direction, net bp at 1x costs, and how many of the minutes held have no bar. `status` is one of STATUSES; `early_close` says a scheduled 13:00
    close ended it. An unresolved trade has no exit price and no net figure: it carries what `_bounds` knows about it instead."""
    ex, net, state, out = r["ex"], r["net"][1.0], _status(spec, data, r["ex"]), []
    rows = np.flatnonzero((np.isfinite(net) | (ex["reason"][0] >= UNRESOLVED)) & mask)
    marks = {b["date"]: b for b in _bounds(spec, data, r, rows[ex["reason"][0][rows] >= UNRESOLVED])}
    for i in rows:
        t = str(data.dates[i])
        row = {"date": t, "signal_min": int(ex["signal_min"][i]), "entry_min": int(ex["entry_min"][i]), "entry_px": float(ex["entry_px"][i]),
               "exit_min": int(ex["exit_min"][0, i]), "exit_px": float(ex["exit_px"][0, i]), "reason": REASONS[int(ex["reason"][0, i])],
               "direction": int(ex["direction"][i]), "net_bp": float(net[i]), "status": STATUSES[int(state[i])], "missing_minutes": int(ex["missing"][i]),
               "early_close": bool(ex["reason"][0, i] == 4 and data.n_minutes[i] < MINUTES)}
        if t in marks:
            row.update(exit_min=None, exit_px=None, net_bp=None, status="unresolved", **{k: v for k, v in marks[t].items() if k not in row})
        out.append(row)
    return out


def _another_signal(registry, candidate: dict | None, who: dict | None) -> str | None:
    """A candidate is a function, not a name: after development it is evaluated only with the code, and everything the code carries, that its development
    evaluation had. Returns why this one is not it, or None. (A row recorded before signals had an identity says nothing about it; then there is nothing to
    compare.)"""
    if who is None:
        return None
    dev = registry.get(candidate["development_evaluation"]) if candidate and candidate.get("development_evaluation") else {}
    was = dev.get("signal")
    if was and was.get("sha") != who["sha"]:
        a, b = was.get("carries") or {}, who["carries"]
        odd = [k for k in sorted({*a, *b}) if (a.get(k) or [0, None])[1] != (b.get(k) or [0, None])[1]] + (["its code"] if was.get("code") != who["code"] else [])
        return (f"The custom signal {who['name']!r} is not the function this candidate was developed with ({', '.join(odd)} changed since {dev['id']}): "
                "evaluate it on development and put it forward as a candidate of its own.")
    return None


def _who(s: dict) -> dict | None:
    """The identity of a custom spec's signal, None for a built-in entry."""
    e = s["entry"]
    return {"name": e["name"], **Signal(CUSTOM[e["name"]]).describe()} if e["type"] == "custom" else None


def _entries(s: dict, v: LabData, row: dict) -> tuple | None:
    """The audited answers of a custom signal (None for a built-in entry). `row` gets the signal's identity and the audit; one that does not pass raises, so
    no figure of it is ever computed."""
    e = s["entry"]
    if e["type"] != "custom":
        return None
    row["signal"] = row.get("signal") or _who(s)
    row["signal_sha"] = row["signal"]["sha"]  # the hash the registry counts programs and matches look-ahead checks by
    a = audit_signal(e["name"], e.get("params", {}), s["symbol"], v)
    row["lookahead_check"] = {k: x for k, x in a.items() if not k.startswith("_")}
    if a.get("passed") is not True:
        raise P.ProtocolError(_refusal(e["name"], row["lookahead_check"]))
    return a["_e"], a["_d"]


def evaluate(spec: dict, data: LabData, split: str = "development", *, registry, team: str, family: str, role: str = "research", token: str | None = None,
             full: bool = True, note: str = "", trades: bool = False) -> dict:
    """Evaluate one spec on one split and record it. The registry decides first whether the split may be evaluated (and
    writes that decision down); the evaluation is recorded before its figures are returned. A failure is recorded too.
    `trades=True` also returns the trade list (not stored: the registry keeps the per-session vector it is made of)."""
    from strata.lab import stats as LS
    from strata.lab.registry import code_fingerprint, spec_hash
    t0 = time.perf_counter()
    s = normalise(spec)
    h = spec_hash(s)
    who = _who(s)
    other = None if split == "development" else _another_signal(registry, registry.candidate_of(family, h), who)
    cand = registry.authorize(split, role, family, h, team, token, objection=other)  # records the request, allowed or refused, before anything runs
    v, mask = _view(data, split, role)
    sess = v.dates[mask]
    days = [str(x) for x in sess]  # kept beside the vectors, so that two evaluations can be laid side by side day by day
    base = {"team": team, "family": family, "role": role, "split": split, "asset": "underlying", "spec": s, "spec_hash": h, "candidate": (cand or {}).get("candidate"),
            "data_fingerprint": data.fingerprint, "protocol": P.fingerprint(), "code": code_fingerprint(), "note": note, "kind": "single"}
    # what the row says if nothing below replaces it. A built-in figure is masked until the minute it is known, and replayed on full evaluations only
    base["lookahead_check"] = {"kind": "built-in", "audited": False} if who is None else {"kind": "replay", "audited": False, "passed": False, "reason": NOT_AUDITED}
    if who is not None:
        base.update(signal=who, signal_sha=who["sha"])
    try:
        r = run(s, v, mask, _via=_EVALUATOR, entries=_entries(s, v, base))
        if s["entry"]["type"] == "custom":
            chk = base["lookahead_check"] = check_custom(s, v, r["ex"]["signal_min"], r["ex"]["direction"], mask=mask)
            if chk.get("passed") is not True:
                raise P.ProtocolError(_refusal(s["entry"]["name"], chk))
        elif full:
            chk = base["lookahead_check"] = audit_spec(s, v, only=mask)
            if chk.get("passed") is not True:
                raise P.ProtocolError(f"This rule decided otherwise when what came after its decisions was replaced or removed: it reads the future ({chk}).")
        net, exc, exct = r["net"][1.0][mask], r["excess"][mask], r["excess_trailing"][mask]
        m = quick_metrics(net, r["net"][2.0][mask], r["net"][4.0][mask], r["net_optimistic"][mask], exc, r["ex"]["reason"][0][mask], sess, exct)
        m["tape"] = tape_report(s, v, r, detail=50)
        m["same_every_session"] = same_every_session(r, v)
        if full and m["trades"] > 1:
            from strata.lab import controls
            pi = LS.placebo_inputs(v, s, r, mask)
            m["report"] = LS.report(net, exc, sess, placebo_in=pi)
            m["controls"] = controls.policy_controls(pi["table"])
            m["report"]["excess_trailing"] = {**LS.bootstrap_mean(exct, seed=LS.TRAILING_SEED), "basis": f"against the average path of earlier sessions only (at least {BASELINE_MIN_SESSIONS}); `excess` uses the whole split, later sessions included"}
        m["seconds"] = round(time.perf_counter() - t0, 4)
        row = registry.record([{**base, "status": "ok", "metrics": m}], np.stack([net, exc, exct])[None], dates=days)[0]
    except Exception as err:
        registry.record([{**base, "status": "failed", "error": f"{type(err).__name__}: {err}"[:500]}], np.full((1, 2, int(mask.sum())), np.nan), dates=days)
        if split != "development":
            registry.aborted(split, role, family, h, team, (cand or {}).get("candidate"), str(err))
        raise
    out = {**row, "sessions": days}
    if trades:
        out["trades"] = trade_list(s, v, r, mask)
    return out


def _set(d: dict, path: str, value):
    keys = path.split(".")
    cur = d
    for k in keys[:-1]:
        if isinstance(cur, list):
            k = int(k)
        cur = cur[k]
    last = keys[-1]
    if isinstance(cur, list):
        cur[int(last)] = value
    else:
        cur[last] = value


def expand(base: dict, axes: dict[str, list]) -> list[dict]:
    """Every combination of the axes (dotted paths into the spec, e.g. "entry.minutes" or "exit.stop.value")."""
    out = []
    names = list(axes)
    for combo in itertools.product(*(axes[n] for n in names)):
        s = copy.deepcopy(base)
        for n, val in zip(names, combo):
            _set(s, n, val)
        out.append(s)
    return out


def evaluate_grid(base: dict, axes: dict[str, list], data: LabData, split: str = "development", *, registry, team: str, family: str, role: str = "research",
                  note: str = "") -> dict:
    """Evaluate every combination on development (a grid is a search: only development allows it) and record every one,
    including those that fail to normalise. Returns the rows as stored and the grid record."""
    from strata.lab.registry import code_fingerprint, recordable, spec_hash
    if split != "development":
        raise P.ProtocolError("A grid is a search and runs on development only. Validation is evaluated per registered candidate.")
    P.check_role(split, role)
    t0 = time.perf_counter()
    v, mask = _view(data, split, role)
    sess = v.dates[mask]
    common = {"team": team, "family": family, "role": role, "split": split, "asset": "underlying", "data_fingerprint": data.fingerprint, "protocol": P.fingerprint(),
              "code": code_fingerprint(), "note": note, "kind": "grid"}
    rows, vecs = [], []
    for raw in expand(base, axes):
        try:
            s = normalise(raw)
        except (ValueError, TypeError, KeyError, AttributeError) as err:  # a malformed combination is an invalid row, never the end of the grid
            raw = recordable(raw)  # an object among its values has no text of its own: the row names its type
            rows.append({**common, "spec": raw, "spec_hash": spec_hash(raw), "status": "invalid", "error": str(err)[:300]})
            vecs.append(np.full((3, int(mask.sum())), np.nan))
            continue
        it = {"lookahead_check": {"kind": "built-in", "audited": False} if s["entry"]["type"] != "custom" else {"kind": "replay", "audited": False, "passed": False, "reason": NOT_AUDITED}}
        try:
            r = run(s, v, mask, _via=_EVALUATOR, entries=_entries(s, v, it))
            if s["entry"]["type"] == "custom":  # every row with a custom signal is audited, as thoroughly as a full evaluation; the replays are kept per signal, params and data
                chk = it["lookahead_check"] = check_custom(s, v, r["ex"]["signal_min"], r["ex"]["direction"], mask=mask)
                if chk.get("passed") is not True:
                    raise P.ProtocolError(_refusal(s["entry"]["name"], chk))
            net, exc, exct = r["net"][1.0][mask], r["excess"][mask], r["excess_trailing"][mask]
            m = quick_metrics(net, r["net"][2.0][mask], r["net"][4.0][mask], r["net_optimistic"][mask], exc, r["ex"]["reason"][0][mask], sess, exct)
            m["tape"] = tape_report(s, v, r)
            m["same_every_session"] = same_every_session(r, v)
        except Exception as err:  # one configuration that fails is a failed trial, not a lost grid
            rows.append({**common, "spec": s, "spec_hash": spec_hash(s), "status": "failed", "error": f"{type(err).__name__}: {err}"[:300], **it})
            vecs.append(np.full((3, int(mask.sum())), np.nan))
            continue
        rows.append({**common, "spec": s, "spec_hash": spec_hash(s), "status": "ok", **it, "metrics": m})
        vecs.append(np.stack([net, exc, exct]))
    stored = registry.record(rows, np.stack(vecs) if vecs else np.zeros((0, 3, int(mask.sum()))), dates=[str(x) for x in sess])
    g = registry.record_grid(family, team, split, recordable(base), recordable(axes), [r["id"] for r in stored])
    return {"rows": stored, "grid": g, "seconds": round(time.perf_counter() - t0, 3)}
