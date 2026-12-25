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
negative, fractional, boolean, NaN and infinite values, "9:75" and "09:3x" are a SpecError.

Incomplete tapes (data.tape). A fill or a clock exit may wait up to HOLE_TOLERANCE minutes for the next bar, and the last bar
may be that many minutes before the close: harmless holes, counted. Beyond that a trade is not a clean one:
  delayed      the first price after the due exit came later than that (a halt, or a hole in the data)
  truncated    the tape stops before the exit was due: no later price exists
  unpriceable  bars exist after the due exit, but none with a usable price
Such a trade is UNRESOLVED: it has no net figure, it is in no mean, and `metrics["tape"]` says beside the mean how many there are,
when, the last price known, and what the mean would be with them at that price, at worst and at best (`_bounds`). Trades held
through a longer hole and closed on time, and fills that came late, keep their real prices, stay in the mean and are listed.
"""
from __future__ import annotations

import copy
import hashlib
import itertools
import math
import re
import time
import warnings
from typing import Callable

import numpy as np

from strata.lab import protocol as P
from strata.lab.data import HOLE_TOLERANCE, MINUTES, LabData, Replay, content_key, missing_before, tape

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
UNRESOLVED = 5  # reasons from here on have no usable exit price: they are in no mean and are reported beside it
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
    whose first bar comes at minute 40 has no open, and no gap, before minute 41, and a range longer than a shortened session is never complete in it."""
    n = known_at(f)
    if f["feature"] == "gap_bp":
        first = tape(data, sym)["first"]
        return np.where(first >= 0, first + 1, NEVER)
    return np.where(n < data.n_minutes, n, NEVER) if n else np.zeros(len(data), np.int64)


def normalise(spec: dict, require_registered: bool = True) -> dict:
    """Check a spec and fill its defaults. The result is what is hashed and recorded: two specs that mean the same thing
    get the same hash. `require_registered=False` lays out a custom signal's spec without its function being registered in
    this process (a research team's signal lives in the process that ran it): enough to find recorded configurations and
    their neighbours by hash, never enough to evaluate one."""
    if not isinstance(spec, dict):
        raise SpecError("a spec is an object")
    s = copy.deepcopy(spec)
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
    return s


# ----------------------------------------------------------------------------- features
def _feat(data: LabData, key, fn):
    if key not in data.features:
        data.features[key] = fn()
    return data.features[key]


def daily_from_minutes(data: LabData, sym: str) -> dict:
    """Each session's open, high, low and close from its own minute bars, and the previous session's (dividend-adjusted
    close). Known only after the session closes (the open: once its first bar has); read here for later sessions.
    What an incomplete tape does not say is NaN: no close when the tape stops early, no high or low when it starts late or stops early, no previous close
    when the row before is not the previous exchange session or its own tape stopped early (a close from 10:00, or from three sessions ago, is not
    yesterday's close). `whole` and `return_ok` say where the range and the one-day return are known."""
    def f():
        b, q = data.symbols[sym], tape(data, sym)
        r = np.arange(len(data))
        o = np.where(q["first"] >= 0, b.open[r, np.maximum(q["first"], 0)], np.nan)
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


def register_signal(name: str):
    """Register a custom signal: fn(data: LabData, symbol: str, params: dict) -> (entry_minute[S] int, direction[S] +1/-1/0).
    Entry minute -1 = no trade, and so is direction 0. `data` may be a history cut short or changed after a moment: the signal is replayed on such
    histories before any figure of it counts, alone or in a grid (see `check_custom`)."""
    def deco(fn):
        CUSTOM[name] = fn
        return fn
    return deco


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
        return custom_entries(CUSTOM[e["name"]](data, sym, e.get("params", {})), data, e["name"])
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
    minutes the position was held through, how many minutes after the due exit its price was printed (negative: the last close before it was used), and the
    column of the minute-price table its exit belongs to (390: the close). A minute exists when V says so. An unresolved exit has a reason and no price."""
    n = ent.shape[0]
    epx = np.full(n, np.nan)
    fm = np.full(n, -1, np.int64)
    xpx = np.full((2, n), np.nan)
    xm = np.full((2, n), -1, np.int64)
    why = np.zeros((2, n), np.int64)
    hole = np.zeros(n, np.int64)
    late = np.zeros(n, np.int64)
    col = np.full(n, -1, np.int64)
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
            lag = 0
            c = -1
            t = e
            while t <= lb and t < end:
                if not V[s, t]:
                    run += 1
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
                    xm[bound, i], c = t, t
                    if lag <= tol:
                        xpx[bound, i], why[bound, i] = O[s, t], 3
                    else:
                        why[bound, i] = 5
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
                hole[i], late[i], col[i] = longest, lag, c
    return epx, xpx, xm, why, fm, hole, late, col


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
    epx, xpx, xm, why, fm, hole, late, col = fn(O, H, L, C, q["valid"], q["last"], nm, np.arange(S), ent, dirn, xmin, sf, sa, tf, ta, rf, ra, slv, HOLE_TOLERANCE, 2)
    due = np.where(xmin >= 0, xmin, nm)
    why = np.where((why == 6) & (b.last_bar >= np.minimum(due, nm - 1 - HOLE_TOLERANCE)) & (b.last_bar > q["last"]), 7, why)  # the tape goes on, without a usable price
    # entry_min is the minute filled (what the drift baseline and the placebo must use); signal_min the minute the signal
    # asked for (what a custom signal returned, compared by the replay audit). They differ only when bars are missing.
    return {"entry_px": epx, "exit_px": xpx, "exit_min": xm, "reason": why, "entry_min": fm, "signal_min": ent, "direction": dirn, "hole": hole, "late": late, "exit_col": col,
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
AUDIT_SAMPLE = 12  # sessions replayed on a history that ends with them, whatever the grouped replays say
AUDIT_CONFIRM = 24  # suspicious sessions replayed one by one on a history that ends with them
AUDIT_SECONDS = 120.0  # after this no new grouped replay is started, and after twice this no suspicion is replayed; the result says how many were covered
_audits: dict = {}  # (signal function, params, symbol, data, rounds) -> result: a grid over exits audits its signal once


def _keep(key, value: dict) -> dict:
    if len(_audits) >= 256:
        _audits.clear()
    _audits[key] = value
    return value


def _differs(e0, d0, e1, d1, cut):
    """Whether two answers disagree about what was decided by minute `cut`: an entry at or before it that appears, vanishes, moves or turns round."""
    f0, f1 = (e0 >= 0) & (e0 <= cut), (e1 >= 0) & (e1 <= cut)
    return (f0 != f1) | (f0 & f1 & ((e0 != e1) | (d0 != d1)))


def _audit(ask, data: LabData, rounds: int, sample: int, seed: int, grouped: bool, only: np.ndarray | None = None) -> dict:
    """Replay a decision rule on histories whose future was taken away or replaced, and compare what it had decided by then.

    ask(history) -> (entry minutes, directions). For a session with an entry the cut is its entry minute (and, in later rounds, a random minute before it);
    for one without, a minute at which the rule trades on other days, or a random one. What was decided by the cut must be the same; nothing may appear at or
    before it, and nothing may vanish. Three kinds of future: the tape stops at the cut; a strong move up; a strong move down (with other volumes, later
    sessions, dividends, splits and VIX, and every aggregate computed again: data.Replay).
      1. `sample` sessions, half without an entry, each alone: on a history that ENDS with that session, or one that goes on with only what follows the cut
         changed. Every earlier session must also keep its answer.
      2. all sessions (`grouped`), 1 in AUDIT_GROUPS changed per replay. A difference here is a suspicion only: a rule that averages yesterday's bars
         rightly answers otherwise when yesterday was changed.
      3. up to AUDIT_CONFIRM of the suspicions, one by one as in 1. Only a difference when nothing before the cut was touched is a failure."""
    t0 = time.perf_counter()
    S, nm, rng = len(data), data.n_minutes.astype(np.int64), np.random.default_rng(seed)
    out = {"kind": "replay", "audited": True, "passed": False, "sessions": S}
    e0, d0 = ask(data)
    e1, d1 = ask(data)
    out.update(_e=e0, _d=d0)
    if not (np.array_equal(e0, e1) and np.array_equal(d0, d1)):
        return {**out, "reason": "it gives different answers on the same history, so nothing about it can be checked", "changed_after_noise": [], "changed_after_cut": [], "perturbed_sessions": 0}
    pool = np.arange(S) if only is None else np.flatnonzero(only)
    fired = e0[pool][e0[pool] >= 0]
    rep, runs, checked, noise, cutoff, errors = Replay(data, seed), 0, np.zeros(S, bool), set(), set(), []

    def cuts(rnd: int) -> np.ndarray:
        c = np.minimum(rng.choice(fired, S), nm - 1) if fired.size else rng.integers(1, nm)
        c = np.where(rng.random(S) < 1 / 3, rng.integers(1, nm), c)
        return np.where(e0 >= 0, e0 if rnd % 2 == 0 else rng.integers(0, np.maximum(e0, 0) + 1), np.maximum(c, 1))

    def replay(changes, ahead, end):
        """The rule's answer on one changed history; a rule that cannot take a tape that stops is asked again with one that goes on."""
        nonlocal runs
        for soft in (False, True):
            runs += 1
            try:
                return ask(rep.asof([(s, c, (h or 1) if soft else h) for s, c, h in changes], ahead, end))
            except Exception as err:
                last = f"{type(err).__name__}: {err}"[:160]
            finally:
                rep.restore()
        raise SpecError(last)

    def alone(s: int, c: int, how: int, goes_on: bool = False) -> bool:
        """One session on the history that ends with it, or on one that goes on with that session's later bars and the sessions after it changed and nothing
        before the cut touched. True when something decided by then came out otherwise."""
        try:
            e, d = replay([(s, c, how)], AUDIT_AHEAD if goes_on else 0, None if goes_on else s)
        except SpecError as err:
            if s >= BASELINE_MIN_SESSIONS or s >= S // 4:  # with a few weeks of history a rule may have nothing to work with
                errors.append({"date": str(data.dates[s]), "error": str(err)})
            return False
        checked[s] = True
        before = np.flatnonzero((e[:s] != e0[:s]) | (d[:s] != d0[:s]))
        if before.size:
            cutoff.update(int(i) for i in before[-3:])
        if bool(_differs(e0[s], d0[s], e[s], d[s], c)):
            noise.add(s)
        return bool(before.size) or s in noise

    c0 = cuts(0)
    late = pool[pool >= min(S // 4, S - 1)]
    for part in (late[e0[late] >= 0], late[e0[late] < 0]):
        for k, s in enumerate(rng.choice(part, size=min(sample // 2, part.size), replace=False)):
            alone(int(s), int(c0[s]), (0, 1, -1)[k % 3], goes_on=bool(k % 2))
    suspicious: list[tuple] = []
    tried = 0
    if grouped and not (noise or cutoff or errors):
        for rnd in range(rounds):
            c = c0 if rnd == 0 else cuts(rnd)
            for g in range(min(AUDIT_GROUPS, S)):
                if time.perf_counter() - t0 > AUDIT_SECONDS:
                    break
                rows = np.arange(g, S, AUDIT_GROUPS)
                how = rng.choice([0, 1, -1], rows.size, p=[0.2, 0.4, 0.4])
                try:
                    e, d = replay([(int(s), int(c[s]), int(h)) for s, h in zip(rows, how)], AUDIT_AHEAD, None)
                except SpecError as err:
                    errors.append({"date": None, "error": str(err)})
                    break
                checked[rows] = True
                bad = _differs(e0[rows], d0[rows], e[rows], d[rows], c[rows])
                suspicious += [(int(s), int(c[s]), int(h)) for s, h in zip(rows[bad], how[bad]) if only is None or only[s]]
        order = rng.permutation(len(suspicious))[:AUDIT_CONFIRM]
        for i in ([int(np.argmin([s for s, _, _ in suspicious]))] if suspicious else []) + [int(x) for x in order]:
            if tried and time.perf_counter() - t0 > 2 * AUDIT_SECONDS:
                break
            (s, cut, how), tried = suspicious[i], tried + 1
            if alone(s, cut, how, goes_on=True) or alone(s, cut, how) or alone(s, cut, -how if how else 1):
                break
    ok = not (noise or cutoff or errors)
    out.update(passed=ok, sessions_checked=int(checked[pool].sum()), with_entry=int((checked & (e0 >= 0))[pool].sum()), without_entry=int((checked & (e0 < 0))[pool].sum()), perturbed_sessions=int(checked.sum()),
               replays=runs, suspicions=len(suspicious), suspicions_replayed_alone=tried, changed_after_noise=[str(data.dates[i]) for i in sorted(noise)[:10]], changed_after_cut=[str(data.dates[i]) for i in sorted(cutoff)[:10]])
    if errors:
        out.update(errors=errors[:3], reason=f"it fails on the history as it stood on {errors[0]['date'] or 'some days'} ({errors[0]['error']})")
    if ok and grouped and fired.size:  # does it read what it is given at all?
        try:
            e, d = replay([(int(s), 0, int(h)) for s, h in zip(range(0, S, 7), rng.choice([1, -1], S))], 0, None)
            out["reads_its_data"] = bool((e != e0).any() or (d != d0).any())
            if not out["reads_its_data"]:
                out["note"] = "Its entries did not react to any change of the bars it is given: it is a calendar rule, or it reads data from somewhere else, which no replay can see."
        except SpecError:
            out["reads_its_data"] = None
    out["seconds"] = round(time.perf_counter() - t0, 3)
    return out


def audit_signal(name: str, params: dict, sym: str, data: LabData, rounds: int = 2, sample: int = AUDIT_SAMPLE, seed: int = 11) -> dict:
    """The audit of a custom signal's own entries (before masks and filters), kept per function, params, symbol and data."""
    fn = CUSTOM[name]
    key = (fn, repr(sorted((params or {}).items(), key=lambda x: str(x[0]))) if isinstance(params, dict) else repr(params), sym, content_key(data), sample, seed)
    for r in range(4, rounds - 1, -1):  # a more thorough audit already made also answers
        kept = _audits.get((key, r))
        if kept is not None:
            return {**kept, "kept": True}

    def ask(d: LabData):
        with np.errstate(all="ignore"), warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return custom_entries(fn(d, sym, copy.deepcopy(params)), d, name)
    return _keep((key, rounds), _audit(ask, data, rounds, sample, seed, grouped=True))


def decide(spec: dict, data: LabData) -> tuple[np.ndarray, np.ndarray]:
    """What a normalised spec decides in every session of a history: its signal, filters, and the figures its exits need, each as known at that minute."""
    ent, dirn = signals(spec, data)
    ent = apply_filters(spec, data, ent)
    ent = np.where(_ready(spec, data, ent, dirn), ent, -1)
    return ent.astype(np.int64), np.where(ent >= 0, dirn, 0).astype(np.int64)


def audit_spec(spec: dict, data: LabData, sample: int = AUDIT_SAMPLE, seed: int = 11, grouped: bool = False, only: np.ndarray | None = None) -> dict:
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
            then = decision_inputs(spec, rep.asof([(int(s), int(ent[s]), 0)], 0, int(s)), ent[: s + 1])
            bad += [f"{k} on {data.dates[s]}" for k in now if not np.isclose(now[k][s], then[k][s], rtol=1e-9, atol=1e-9, equal_nan=True)]
            rep.restore()
        kept = _keep(key, {"passed": not bad, "inputs": sorted(now), "sessions_checked": int(rows.size), **({"changed": bad[:10]} if bad else {})})
    return kept


def check_custom(spec: dict, data: LabData, ent: np.ndarray, dirn: np.ndarray, seed: int = 11, cuts: int = 3, rounds: int = 2) -> dict:
    """The look-ahead audit of an evaluation with a custom signal: the signal itself replayed as of its decisions, with and without an entry (`_audit`; kept
    per signal, params and data, so the rows of a grid over exits share it); that the entries evaluated are the ones it gives; and the filters' and exits'
    own figures as of each entry. `passed` is True only when all of it was done and nothing changed. What it cannot see: a rule that takes its
    answers from outside the history it is given (`reads_its_data` False says that nothing it was given mattered)."""
    a = audit_signal(spec["entry"]["name"], spec["entry"].get("params", {}), spec["symbol"], data, rounds, max(2, 4 * cuts), seed)
    out = {k: v for k, v in a.items() if not k.startswith("_")}
    ent, dirn = np.asarray(ent).astype(np.int64), np.asarray(dirn).astype(np.int64)
    other = (ent >= 0) & ((ent != a["_e"]) | (dirn != a["_d"]))
    if out["passed"] and other.any():
        out.update(passed=False, reason=f"the entries evaluated are not the ones it gives when it is asked again ({int(other.sum())} sessions, first {data.dates[np.flatnonzero(other)[0]]})")
    if out["passed"]:
        out["inputs"] = audit_inputs(spec, data, ent, seed=seed)
        if not out["inputs"]["passed"]:
            out.update(passed=False, reason=f"a filter or an exit reads a figure not known at the entry: {', '.join(out['inputs']['changed'][:3])}")
    return out


def _refusal(name: str, chk: dict) -> str:
    if chk.get("reason"):
        return f"The custom signal {name!r} did not pass the look-ahead audit: {chk['reason']} ({chk})."
    return f"The custom signal {name!r} changed its entries when bars after the decision were replaced or removed: it reads the future ({chk})."


# ----------------------------------------------------------------------------- evaluation
def run(spec: dict, data: LabData, mask: np.ndarray, use_numba: bool = True, _via=None) -> dict:
    """Signals, filters, execution and per-session returns of one normalised spec, restricted to `mask` (no figures are
    recorded: the public entry points are `evaluate` and `evaluate_grid`)."""
    asked, dirn = signals(spec, data)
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
      later_px          the first price printed after the due exit, when there is one (reason delayed), and bp_at_later_price: worst and best cover it too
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
        if t["reason"] == "delayed":
            m = int(ex["exit_min"][0, i])
            t.update(later_min=m, later_px=float(b.open[i, m]), bp_at_later_price=bp(float(b.open[i, m]), p0, d))
            if t["bp_worst"] is not None:
                t.update(bp_worst=min(t["bp_worst"], t["bp_at_later_price"]), bp_best=max(t["bp_best"], t["bp_at_later_price"]))
        out.append(t)
    return out


def tape_report(spec: dict, data: LabData, r: dict, detail: int = 5) -> dict:
    """What the tape did to the trades of a run: figures that stand beside the mean, never inside it.
    clean / tolerated     trades priced on time; tolerated ones met a hole of at most HOLE_TOLERANCE minutes (at the fill, while held, or at the exit)
    early_close           trades closed by a scheduled 13:00 close
    held_through_hole     closed on time after a longer halt or hole; late_fill: filled at the first bar after one. Both are in the mean; `mean_bp_without` is it without them
    unresolved            no usable exit price: in no mean. How many, why, when, and the mean with them at the last price, at worst and at best (`_bounds`)
    no_fill               signals at a minute after which the tape has no bar before the exit: no trade was made of them
    inputs_unknown        signals whose filter or exit figure was not known by then"""
    ex, net, mask, tol = r["ex"], r["net"][1.0], r["mask"], HOLE_TOLERANCE
    done, open_ = np.isfinite(net) & mask, (ex["reason"][0] >= UNRESOLVED) & mask
    delay = ex["entry_min"] - ex["signal_min"]
    late, held = done & (delay > tol), done & (ex["hole"] > tol)
    touched = done & ~late & ~held & ((delay > 0) | (ex["hole"] > 0) | (ex["late"] != 0))
    early = done & (ex["reason"][0] == 4) & (data.n_minutes < MINUTES)
    none = mask & (ex["signal_min"] >= 0) & (ex["entry_min"] < 0) & (ex["signal_min"] < ex["due_min"])
    when = lambda m: [str(x) for x in data.dates[m][:50]]
    out = {"tolerance_minutes": tol, "clean": int((done & ~late & ~held & ~touched).sum()), "tolerated": int(touched.sum()), "unresolved": {"trades": int(open_.sum())}}
    if early.any():
        out["early_close"] = int(early.sum())
    if late.any() or held.any():
        rest = done & ~late & ~held
        out.update(late_fill={"trades": int(late.sum()), "dates": when(late)}, held_through_hole={"trades": int(held.sum()), "dates": when(held)},
                   mean_bp_without=float(net[rest].mean()) if rest.any() else None)
    if none.any():
        out["no_fill"] = {"signals": int(none.sum()), "dates": when(none)}
    if r["inputs_unknown"].any():
        out["inputs_unknown"] = int(r["inputs_unknown"].sum())
    if open_.any():
        rows = np.flatnonzero(open_)
        b = _bounds(spec, data, r, rows)
        total, n = float(net[done].sum()), int(done.sum())
        mean = lambda k: None if any(t[k] is None for t in b) else (total + sum(t[k] for t in b)) / (n + len(b))
        out["unresolved"].update(reasons={k: sum(t["reason"] == k for t in b) for k in REASONS[UNRESOLVED:] if any(t["reason"] == k for t in b)}, dates=when(open_),
                                 mean_bp_at_last_price=mean("bp_at_last_price"), mean_bp_worst=mean("bp_worst"), mean_bp_best=mean("bp_best"), detail=b[:detail],
                                 rule=("In no mean. At the last price: closed at the last bar before the due exit. Worst and best: that price moved by the most adverse and most favourable "
                                       "move any whole session of the split made over the same minutes, stopped at the rule's own stop or target when nearer."))
    return out


def quick_metrics(net: np.ndarray, net2: np.ndarray, net4: np.ndarray, opt: np.ndarray, excess: np.ndarray, reasons: np.ndarray, dates: np.ndarray, trailing: np.ndarray | None = None) -> dict:
    """The figures recorded for every evaluation (the bootstrap and placebo are in stats.report, run for full evaluations). `excess_mean_bp` is measured
    against the whole split's average path, `excess_trailing_mean_bp` against that of the sessions before each trade (over the trades that have one)."""
    t = np.isfinite(net)
    n = int(t.sum())
    odd = {REASONS[k]: int((reasons == k).sum()) for k in range(UNRESOLVED, len(REASONS)) if (reasons == k).any()}  # unresolved: named only when there are any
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
            "exits": {**{REASONS[k]: int((rc == k).sum()) for k in range(1, UNRESOLVED)}, **odd}, "sessions": int(dates.size), "by_year": years,
            **({} if trailing is None else {"excess_trailing_mean_bp": float(np.nanmean(trailing[t])) if np.isfinite(trailing[t]).any() else None, "excess_trailing_trades": int(np.isfinite(trailing[t]).sum())})}


def _view(data: LabData, split: str, role: str, asset: str = "underlying"):
    v, mask = P.view(data, split, role, asset)
    return v, mask


def trade_list(spec: dict, data: LabData, r: dict, mask: np.ndarray) -> list[dict]:
    """The trades of a run, one dict each: session, fill minute and price, exit minute, price and reason (conservative
    bound), direction, net bp at 1x costs. `status` is clean, tolerated, late_fill, held_through_hole or unresolved; `early_close` says a scheduled 13:00
    close ended it. An unresolved trade has no exit price and no net figure: it carries what `_bounds` knows about it instead."""
    ex, net, tol, out = r["ex"], r["net"][1.0], HOLE_TOLERANCE, []
    rows = np.flatnonzero((np.isfinite(net) | (ex["reason"][0] >= UNRESOLVED)) & mask)
    marks = {b["date"]: b for b in _bounds(spec, data, r, rows[ex["reason"][0][rows] >= UNRESOLVED])}
    for i in rows:
        delay, hole, t = int(ex["entry_min"][i] - ex["signal_min"][i]), int(ex["hole"][i]), str(data.dates[i])
        row = {"date": t, "signal_min": int(ex["signal_min"][i]), "entry_min": int(ex["entry_min"][i]), "entry_px": float(ex["entry_px"][i]),
               "exit_min": int(ex["exit_min"][0, i]), "exit_px": float(ex["exit_px"][0, i]), "reason": REASONS[int(ex["reason"][0, i])],
               "direction": int(ex["direction"][i]), "net_bp": float(net[i]),
               "status": "late_fill" if delay > tol else "held_through_hole" if hole > tol else "tolerated" if delay or hole or ex["late"][i] else "clean",
               "early_close": bool(ex["reason"][0, i] == 4 and data.n_minutes[i] < MINUTES)}
        if t in marks:
            row.update(exit_min=None, exit_px=None, net_bp=None, status="unresolved", **{k: v for k, v in marks[t].items() if k not in row})
        out.append(row)
    return out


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
    cand = registry.authorize(split, role, family, h, team, token)  # records the request, allowed or refused, before anything runs
    v, mask = _view(data, split, role)
    sess = v.dates[mask]
    base = {"team": team, "family": family, "role": role, "split": split, "asset": "underlying", "spec": s, "spec_hash": h, "candidate": (cand or {}).get("candidate"),
            "data_fingerprint": data.fingerprint, "protocol": P.fingerprint(), "code": code_fingerprint(), "note": note, "kind": "single"}
    # what the row says if nothing below replaces it. A built-in figure is masked until the minute it is known, and replayed on full evaluations only
    base["lookahead_check"] = {"kind": "built-in", "audited": False} if s["entry"]["type"] != "custom" else {"kind": "replay", "audited": False, "passed": False, "reason": NOT_AUDITED}
    try:
        r = run(s, v, mask, _via=_EVALUATOR)
        if s["entry"]["type"] == "custom":
            chk = base["lookahead_check"] = check_custom(s, v, r["ex"]["signal_min"], r["ex"]["direction"])
            if chk.get("passed") is not True:
                raise P.ProtocolError(_refusal(s["entry"]["name"], chk))
        elif full:
            chk = base["lookahead_check"] = audit_spec(s, v, only=mask)
            if chk.get("passed") is not True:
                raise P.ProtocolError(f"This rule decided otherwise when what came after its decisions was replaced or removed: it reads the future ({chk}).")
        net, exc, exct = r["net"][1.0][mask], r["excess"][mask], r["excess_trailing"][mask]
        m = quick_metrics(net, r["net"][2.0][mask], r["net"][4.0][mask], r["net_optimistic"][mask], exc, r["ex"]["reason"][0][mask], sess, exct)
        m["tape"] = tape_report(s, v, r, detail=50)
        if full and m["trades"] > 1:
            from strata.lab import controls
            pi = LS.placebo_inputs(v, s, r, mask)
            m["report"] = LS.report(net, exc, sess, placebo_in=pi)
            m["controls"] = controls.policy_controls(pi["table"])
            m["report"]["excess_trailing"] = {**LS.bootstrap_mean(exct, draws=2_000, seed=9), "basis": f"against the average path of earlier sessions only (at least {BASELINE_MIN_SESSIONS}); `excess` uses the whole split, later sessions included"}
        m["seconds"] = round(time.perf_counter() - t0, 4)
        row = registry.record([{**base, "status": "ok", "metrics": m}], np.stack([net, exc])[None])[0]
    except Exception as err:
        registry.record([{**base, "status": "failed", "error": f"{type(err).__name__}: {err}"[:500]}], np.full((1, 2, int(mask.sum())), np.nan))
        if split != "development":
            registry.aborted(split, role, family, h, team, (cand or {}).get("candidate"), str(err))
        raise
    out = {**row, "sessions": [str(x) for x in sess]}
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
    from strata.lab.registry import code_fingerprint, spec_hash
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
            rows.append({**common, "spec": raw, "spec_hash": spec_hash(raw), "status": "invalid", "error": str(err)[:300]})
            vecs.append(np.full((2, int(mask.sum())), np.nan))
            continue
        chk = {"kind": "built-in", "audited": False}
        try:
            if s["entry"]["type"] == "custom":
                chk = {"kind": "replay", "audited": False, "passed": False, "reason": NOT_AUDITED}
            r = run(s, v, mask, _via=_EVALUATOR)
            if s["entry"]["type"] == "custom":  # every row with a custom signal is audited; the replays are kept per signal, params and data
                chk = {**chk, "reason": "not audited: the audit itself failed"}
                chk = check_custom(s, v, r["ex"]["signal_min"], r["ex"]["direction"], rounds=1)
                if chk.get("passed") is not True:
                    raise P.ProtocolError(_refusal(s["entry"]["name"], chk))
            net, exc = r["net"][1.0][mask], r["excess"][mask]
            m = quick_metrics(net, r["net"][2.0][mask], r["net"][4.0][mask], r["net_optimistic"][mask], exc, r["ex"]["reason"][0][mask], sess, r["excess_trailing"][mask])
            m["tape"] = tape_report(s, v, r)
        except Exception as err:  # one configuration that fails is a failed trial, not a lost grid
            rows.append({**common, "spec": s, "spec_hash": spec_hash(s), "status": "failed", "error": f"{type(err).__name__}: {err}"[:300], "lookahead_check": chk})
            vecs.append(np.full((2, int(mask.sum())), np.nan))
            continue
        rows.append({**common, "spec": s, "spec_hash": spec_hash(s), "status": "ok", "lookahead_check": chk, "metrics": m})
        vecs.append(np.stack([net, exc]))
    stored = registry.record(rows, np.stack(vecs) if vecs else np.zeros((0, 2, int(mask.sum()))))
    g = registry.record_grid(family, team, split, base, axes, [r["id"] for r in stored])
    return {"rows": stored, "grid": g, "seconds": round(time.perf_counter() - t0, 3)}
