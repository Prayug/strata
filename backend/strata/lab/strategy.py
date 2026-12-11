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
masks the minute (event entries). Previous sessions are read for trailing windows (volatility, ATR, streaks, yesterday's
VIX) only. The execution kernel never looks at a bar before it is reached.
"""
from __future__ import annotations

import copy
import itertools
import math
import time
from typing import Callable

import numpy as np

from strata.lab import protocol as P
from strata.lab.data import MINUTES, LabData

try:  # numba makes the per-bar walk a few milliseconds over the whole history; the pure-numpy path gives the same numbers
    from numba import njit
except ImportError:  # pragma: no cover
    njit = None

ENTRY_TYPES = ("time", "or_break", "prev_day_break", "vwap_dev", "custom")
DIRECTIONS = ("long", "short", "follow", "fade")
SIGNALS = ("gap", "first_n", "rel_strength", "prev_return")
FEATURES = ("gap_bp", "first_n_bp", "rel_strength_bp", "or_width_bp", "prev_return_bp", "streak", "rv", "vix_prev")
STOP_KINDS = ("pct", "or", "atr", "or_edge")  # or_edge: a stop AT the far side of the opening range (its low for a long)
REASONS = ("none", "stop", "target", "time", "eod")


class SpecError(ValueError):
    """The spec cannot be evaluated as written (unknown field, a feature used before it is known, an exit before the entry)."""


# ----------------------------------------------------------------------------- spec
def clock(s: str | int) -> int:
    """'10:00' -> minute 30 of the session. An int is taken as a minute index already."""
    if isinstance(s, (int, np.integer)):
        return int(s)
    h, m = str(s).split(":")
    v = int(h) * 60 + int(m) - (9 * 60 + 30)
    if not 0 <= v <= MINUTES:
        raise SpecError(f"{s} is outside the regular session (09:30-16:00)")
    return v


def known_at(f: dict) -> int:
    """The first fill minute at which a feature is known from closed bars."""
    name = f["feature"]
    if name == "gap_bp":
        return 1  # the first bar's open is the gap; it is used once that bar has closed
    if name in ("first_n_bp", "rel_strength_bp", "or_width_bp"):
        return int(f.get("minutes", 30))
    return 0  # previous sessions only


def normalise(spec: dict, require_registered: bool = True) -> dict:
    """Check a spec and fill its defaults. The result is what is hashed and recorded: two specs that mean the same thing
    get the same hash. `require_registered=False` lays out a custom signal's spec without its function being registered in
    this process (a research team's signal lives in the process that ran it): enough to find recorded configurations and
    their neighbours by hash, never enough to evaluate one."""
    s = copy.deepcopy(spec)
    if s.get("kind", "intraday") != "intraday":
        raise SpecError("not an intraday spec")
    s["kind"] = "intraday"
    s["symbol"] = str(s.get("symbol", "SPY")).upper()
    if s["symbol"] not in P.COST_BP:
        raise SpecError(f"symbol {s['symbol']} has no cost in the protocol (SPY, QQQ, IWM)")
    e = s.get("entry") or {}
    if e.get("type") not in ENTRY_TYPES:
        raise SpecError(f"entry.type must be one of {ENTRY_TYPES}")
    if s.get("direction", "long") not in DIRECTIONS:
        raise SpecError(f"direction must be one of {DIRECTIONS}")
    s["direction"] = s.get("direction", "long")
    if e["type"] == "time":
        e["at"] = clock(e.get("at", 30))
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
        e["from"] = clock(e.get("from", 1))
        e["until"] = clock(e.get("until", "15:30"))
        if e["type"] == "or_break":
            e["minutes"] = int(e.get("minutes", 30))
        if e["type"] == "vwap_dev":
            e["bp"] = float(e.get("bp", 30))
        if e["type"] == "custom":
            if require_registered and e.get("name") not in CUSTOM:
                raise SpecError(f"no custom signal {e.get('name')!r} is registered")
            e["params"] = e.get("params", {})
    s["entry"] = e
    if s.get("signal") and s["signal"] not in SIGNALS:
        raise SpecError(f"signal must be one of {SIGNALS}")
    if s.get("signal") in ("first_n", "rel_strength"):
        s["signal_minutes"] = int(s.get("signal_minutes", 30))
    if s.get("signal") == "rel_strength" or any(f.get("feature") == "rel_strength_bp" for f in s.get("filters", [])):
        s["other"] = str(s.get("other", "QQQ" if s["symbol"] != "QQQ" else "SPY")).upper()
    filters = []
    for f in s.get("filters", []):
        f = dict(f)
        if f.get("feature") not in FEATURES:
            raise SpecError(f"filter feature must be one of {FEATURES}")
        if f["feature"] in ("first_n_bp", "rel_strength_bp", "or_width_bp"):
            f["minutes"] = int(f.get("minutes", 30))
        if f["feature"] == "rv":
            f["days"] = int(f.get("days", 20))
        if "min" not in f and "max" not in f:
            raise SpecError(f"filter {f['feature']} needs min or max")
        filters.append(f)
    s["filters"] = filters
    x = dict(s.get("exit") or {})
    x["at"] = "eod" if x.get("at", "eod") == "eod" else clock(x["at"])
    for k in ("stop", "target", "trail"):
        if x.get(k) is None:
            x.pop(k, None)
            continue
        v = dict(x[k])
        if v.get("kind") == "or_edge":  # a price level, not a distance: no value
            if k != "stop":
                raise SpecError("kind or_edge is a stop level (the far side of the opening range); a target or trail is a distance")
            v.pop("value", None)
            v["minutes"] = int(v.get("minutes", 30))
            x[k] = v
            continue
        if v.get("kind") not in STOP_KINDS or not float(v.get("value", 0)) > 0:
            raise SpecError(f"exit.{k} needs kind in {STOP_KINDS} and a positive value")
        v["value"] = float(v["value"])
        if v["kind"] == "or":
            v["minutes"] = int(v.get("minutes", 30))
        if v["kind"] == "atr":
            v["days"] = int(v.get("days", 14))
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
    close). Known only after the session closes; read here for later sessions."""
    def f():
        b = data.symbols[sym]
        S = len(data)
        r = np.arange(S)
        ok = b.last_bar >= 0
        o = np.where(ok, b.open[r, np.maximum(b.first_bar, 0)], np.nan)
        c = np.where(ok, b.close[r, np.maximum(b.last_bar, 0)], np.nan)
        with np.errstate(all="ignore"):
            h = np.where(ok, np.nanmax(np.where(np.isfinite(b.high), b.high, -np.inf), axis=1), np.nan)
            lo = np.where(ok, np.nanmin(np.where(np.isfinite(b.low), b.low, np.inf), axis=1), np.nan)
        return {"open": o, "high": h, "low": lo, "close": c, "prev_close": np.asarray(b.prev_close_adj, float)}
    return _feat(data, ("daily", sym), f)


def _shift(a: np.ndarray, k: int = 1) -> np.ndarray:
    out = np.full_like(a, np.nan, dtype=float)
    out[k:] = a[:-k]
    return out


def _trailing_mean(a: np.ndarray, days: int) -> np.ndarray:
    """Mean of a[i-days .. i-1] (previous sessions only), NaN until `days` finite values exist."""
    v = np.where(np.isfinite(a), a, 0.0)
    n = np.isfinite(a).astype(float)
    cv, cn = np.concatenate([[0], np.cumsum(v)]), np.concatenate([[0], np.cumsum(n)])
    i = np.arange(a.size)
    lo = np.maximum(i - days, 0)
    cnt = cn[i] - cn[lo]
    with np.errstate(all="ignore"):
        return np.where(cnt >= days, (cv[i] - cv[lo]) / cnt, np.nan)


def feature(data: LabData, sym: str, f: dict) -> np.ndarray:
    """A per-session feature, [S]. Its `known_at` says from which fill minute it may be used."""
    name = f["feature"]
    d = daily_from_minutes(data, sym)
    if name == "gap_bp":
        return (d["open"] / d["prev_close"] - 1) * 1e4
    if name == "first_n_bp":
        n = int(f.get("minutes", 30))
        return (data.symbols[sym].close[:, n - 1] / d["open"] - 1) * 1e4
    if name == "rel_strength_bp":
        n = int(f.get("minutes", 30))
        return feature(data, sym, {"feature": "first_n_bp", "minutes": n}) - feature(data, f["other"], {"feature": "first_n_bp", "minutes": n})
    if name == "or_width_bp":
        n = int(f.get("minutes", 30))
        hi, lo = opening_range(data, sym, n)
        return (hi / lo - 1) * 1e4
    if name == "prev_return_bp":  # yesterday's close against the close before it (both dividend-adjusted), known at the open
        return _shift((d["close"] / d["prev_close"] - 1) * 1e4)
    if name == "streak":  # +k: the last k sessions closed up; -k: down. Previous sessions only.
        def g():
            up = np.sign(d["close"] - d["prev_close"])
            out = np.zeros(up.size)
            run = 0.0
            for i in range(1, up.size):
                u = up[i - 1]
                run = (run + u if np.sign(run) == u and run != 0 else u) if np.isfinite(u) else 0.0
                out[i] = run
            return out
        return _feat(data, ("streak", sym), g)
    if name == "rv":  # annualised % volatility of close-to-close log returns over the previous `days` sessions
        days = int(f.get("days", 20))
        def g():
            r = np.log(d["close"] / d["prev_close"])
            m = _trailing_mean(r, days)
            m2 = _trailing_mean(r * r, days)
            return np.sqrt(np.maximum(m2 - m * m, 0) * days / max(days - 1, 1)) * math.sqrt(252) * 100
        return _feat(data, ("rv", sym, days), g)
    if name == "vix_prev":
        return np.asarray(data.vix_prev, float)
    raise SpecError(f"unknown feature {name}")


def opening_range(data: LabData, sym: str, n: int) -> tuple[np.ndarray, np.ndarray]:
    def g():
        b = data.symbols[sym]
        with np.errstate(all="ignore"):
            return np.nanmax(b.high[:, :n], axis=1), np.nanmin(b.low[:, :n], axis=1)
    return _feat(data, ("or", sym, n), g)


def atr(data: LabData, sym: str, days: int) -> np.ndarray:
    """Mean true range of the previous `days` sessions (from their minute bars), in price."""
    def g():
        d = daily_from_minutes(data, sym)
        tr = np.fmax(d["high"], d["prev_close"]) - np.fmin(d["low"], d["prev_close"])
        return _trailing_mean(tr, days)
    return _feat(data, ("atr", sym, days), g)


def vwap(data: LabData, sym: str) -> np.ndarray:
    """Running VWAP through the close of each bar, from typical price (h+l+c)/3. Bar t's value uses bars 0..t."""
    def g():
        b = data.symbols[sym]
        tp = (b.high + b.low + b.close) / 3
        v = np.where(np.isfinite(tp) & np.isfinite(b.volume), b.volume, 0.0)
        pv = np.cumsum(np.where(v > 0, tp * v, 0.0), axis=1)
        cv = np.cumsum(v, axis=1)
        with np.errstate(all="ignore"):
            return np.where(cv > 0, pv / cv, np.nan)
    return _feat(data, ("vwap", sym), g)


# ----------------------------------------------------------------------------- signals
CUSTOM: dict[str, Callable] = {}


def register_signal(name: str):
    """Register a custom signal: fn(data: LabData, symbol: str, params: dict) -> (entry_minute[S] int, direction[S] +1/-1/0).
    Entry minute -1 = no trade. Its output is checked by perturbation every time it is evaluated (see `check_custom`)."""
    def deco(fn):
        CUSTOM[name] = fn
        return fn
    return deco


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
        return CUSTOM[e["name"]](data, sym, e.get("params", {}))
    if e["type"] == "time":
        ent = np.where(e["at"] < nm, e["at"], -1)
        if spec["direction"] in ("long", "short"):
            d = np.full(S, 1 if spec["direction"] == "long" else -1)
        else:
            sig = spec["signal"]
            f = {"gap": {"feature": "gap_bp"}, "first_n": {"feature": "first_n_bp", "minutes": spec.get("signal_minutes", 30)},
                 "rel_strength": {"feature": "rel_strength_bp", "minutes": spec.get("signal_minutes", 30), "other": spec.get("other")},
                 "prev_return": {"feature": "prev_return_bp"}}[sig]
            v = feature(data, sym, f)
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
        ph, pl = _shift(dd["high"]), _shift(dd["low"])
        up, dn = c > ph[:, None], c < pl[:, None]
        start = 0
    else:  # vwap_dev
        vw = vwap(data, sym)
        dev = (c / vw - 1) * 1e4
        up, dn = dev > e["bp"], dev < -e["bp"]
        start = 0
    with np.errstate(invalid="ignore"):
        up, dn = np.nan_to_num(up, nan=False).astype(bool), np.nan_to_num(dn, nan=False).astype(bool)
    fill_min = max(e["from"], start + 1)
    window = (t + 1 >= fill_min) & (t + 1 <= e["until"]) & (t + 1 < nm[:, None])
    for f in spec["filters"]:  # an intraday filter becomes usable only from its known_at minute
        window &= t + 1 >= known_at(f)
    for k in ("stop", "target", "trail"):
        if k in spec["exit"] and spec["exit"][k]["kind"] in ("or", "or_edge"):
            window &= t + 1 >= spec["exit"][k]["minutes"]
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


def apply_filters(spec: dict, data: LabData, ent: np.ndarray) -> np.ndarray:
    ok = np.ones(len(data), bool)
    for f in spec["filters"]:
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


def _walk(O, H, L, C, last_bar, ent, dirn, xmin, sf, sa, tf, ta, rf, ra, slv):
    """Per session: walk the bars from the fill to the exit. Returns entry price, for the conservative (stop first) and
    optimistic (target first) bounds the exit price, exit minute and reason (codes in REASONS), and the fill minute."""
    S = ent.shape[0]
    epx = np.full(S, np.nan)
    fm = np.full(S, -1, np.int64)
    xpx = np.full((2, S), np.nan)
    xm = np.full((2, S), -1, np.int64)
    why = np.zeros((2, S), np.int64)
    for s in range(S):
        e = ent[s]
        lb = last_bar[s]
        if e < 0 or lb < 0 or e > lb:
            continue
        while e <= lb and not (O[s, e] == O[s, e]):  # the fill is the first bar at or after e that exists
            e += 1
        if e > lb:
            continue
        end = xmin[s] if xmin[s] >= 0 else 10_000
        if end <= e:
            continue
        p0 = O[s, e]
        d = dirn[s]
        epx[s] = p0
        fm[s] = e  # the minute actually filled: later than the signal's when bars are missing (a halt)
        sd = sf[s] * p0 + sa[s]
        td = tf[s] * p0 + ta[s]
        rd = rf[s] * p0 + ra[s]
        stop = p0 - d * sd if sd == sd and sd > 0 else np.nan
        if slv[s] == slv[s]:  # a stop level: if the fill is already through it, the fill bar's open takes it at once
            stop = slv[s]
        tgt = p0 + d * td if td == td and td > 0 else np.nan
        for bound in range(2):
            best = p0
            done = False
            t = e
            while t <= lb and t < end:
                o, h, lo = O[s, t], H[s, t], L[s, t]
                if not (o == o):
                    t += 1
                    continue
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
                    xpx[bound, s], xm[bound, s], why[bound, s], done = o, t, 1, True
                elif og:
                    xpx[bound, s], xm[bound, s], why[bound, s], done = o, t, 2, True
                elif hs and hg:
                    if bound == 0:
                        xpx[bound, s], xm[bound, s], why[bound, s], done = st, t, 1, True
                    else:
                        xpx[bound, s], xm[bound, s], why[bound, s], done = tgt, t, 2, True
                elif hs:
                    xpx[bound, s], xm[bound, s], why[bound, s], done = st, t, 1, True
                elif hg:
                    xpx[bound, s], xm[bound, s], why[bound, s], done = tgt, t, 2, True
                if done:
                    break
                best = max(best, h) if d > 0 else min(best, lo)
                t += 1
            if not done:
                t = end
                while t <= lb and not (O[s, t] == O[s, t]):
                    t += 1
                if end < 10_000 and t <= lb:
                    xpx[bound, s], xm[bound, s], why[bound, s] = O[s, t], t, 3
                else:  # end of day: the session's last bar close (13:00 on a shortened session)
                    xpx[bound, s], xm[bound, s], why[bound, s] = C[s, lb], lb, 4
    return epx, xpx, xm, why, fm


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
    slv = _stop_level(x.get("stop"), data, sym, dirn)
    # a stop/target that is needed but unknown for a session (no ATR yet) means no trade that session, not a trade without it
    need = np.ones(S, bool)
    for part, (f_, a_) in (("stop", (sf, sa)), ("target", (tf, ta)), ("trail", (rf, ra))):
        if part in x and x[part]["kind"] == "or_edge":
            need &= np.isfinite(slv)
        elif part in x:
            need &= np.isfinite(f_) & np.isfinite(a_) & (f_ * 1 + a_ > 0)
    ent = np.where(need, ent, -1).astype(np.int64)
    fn = _walk_fast if use_numba else _walk
    O, H, L, C = (np.ascontiguousarray(b.bars[i]) if not b.bars[i].flags.c_contiguous else b.bars[i] for i in range(4))
    epx, xpx, xm, why, fm = fn(O, H, L, C, b.last_bar.astype(np.int64), ent, dirn.astype(np.int64), xmin, sf, sa, tf, ta, rf, ra, slv)
    # entry_min is the minute filled (what the drift baseline and the placebo must use); signal_min the minute the signal
    # asked for (what a custom signal returned, compared by the perturbation check). They differ only when bars are missing.
    return {"entry_px": epx, "exit_px": xpx, "exit_min": xm, "reason": why, "entry_min": fm, "signal_min": ent, "direction": dirn}


def net_bp(spec: dict, ex: dict, cost_mult: float = 1.0, bound: int = 0) -> np.ndarray:
    """Net return per session in basis points of the entry notional, NaN where no trade. Costs per side of notional (the
    exit side on the exit notional), plus the stop surcharge on a stop fill."""
    c = P.COST_BP[spec["symbol"]] * cost_mult
    e, x, d = ex["entry_px"], ex["exit_px"][bound], ex["direction"]
    with np.errstate(all="ignore"):
        rel = x / e
        g = d * (rel - 1) * 1e4
        return g - c - c * rel - np.where(ex["reason"][bound] == 1, P.STOP_EXTRA_BP * cost_mult * rel, 0.0)


def drift_baseline(data: LabData, sym: str, mask: np.ndarray) -> np.ndarray:
    """M[k]: mean over the split's sessions of log(price at minute k / first open), where the price at minute k is the bar's
    open and k = 390 the session's last close. The unconditional long return from minute a to b is exp(M[b] - M[a]) - 1."""
    def g():
        b = data.symbols[sym]
        S = len(data)
        lc = np.where(b.last_bar >= 0, b.close[np.arange(S), np.maximum(b.last_bar, 0)], np.nan)
        px = np.concatenate([np.asarray(b.open), lc[:, None]], axis=1)[mask]
        o0 = daily_from_minutes(data, sym)["open"][mask]
        with np.errstate(all="ignore"):
            return np.nanmean(np.log(px / o0[:, None]), axis=0)
    return _feat(data, ("drift", sym, hash(np.packbits(mask).tobytes()), int(mask.size)), g)


def excess_bp(spec: dict, data: LabData, ex: dict, net: np.ndarray, mask: np.ndarray) -> np.ndarray:
    M = drift_baseline(data, spec["symbol"], mask)
    em, xm = ex["entry_min"], np.where(ex["reason"][0] == 4, MINUTES, ex["exit_min"][0])
    ok = np.isfinite(net)
    base = np.full(net.shape, np.nan)
    base[ok] = (np.exp(M[xm[ok]] - M[em[ok]]) - 1) * 1e4
    return net - ex["direction"] * base


# ----------------------------------------------------------------------------- custom signals: perturbation check
def check_custom(spec: dict, data: LabData, ent: np.ndarray, dirn: np.ndarray, seed: int = 11, cuts: int = 3) -> dict:
    """Run a custom signal again on histories where everything after each decision is noise, and refuse the result if any
    entry or direction changes. Two perturbations: (a) in every session with an entry at minute e, bars e..389 (and every
    other symbol's) are replaced by a random walk; (b) the history is cut after a few random sessions and the signal rerun
    on the cut history. A decision NOT to trade that depends on later bars of the same session is not caught by (a)."""
    rng = np.random.default_rng(seed)
    fn = CUSTOM[spec["entry"]["name"]]
    params, sym = spec["entry"].get("params", {}), spec["symbol"]
    syms = {}
    for k, sb in data.symbols.items():
        bars = np.array(sb.bars, copy=True)
        for s in np.flatnonzero(ent >= 0):
            e = int(ent[s])
            ref = bars[3, s, e - 1] if e > 0 and np.isfinite(bars[3, s, e - 1]) else 100.0
            walk = ref * np.exp(np.cumsum(rng.normal(0, 0.002, MINUTES - e)))
            bars[0, s, e:], bars[3, s, e:] = walk, walk * np.exp(rng.normal(0, 0.001, MINUTES - e))
            bars[1, s, e:] = np.maximum(bars[0, s, e:], bars[3, s, e:]) * 1.001
            bars[2, s, e:] = np.minimum(bars[0, s, e:], bars[3, s, e:]) * 0.999
            bars[4, s, e:] = rng.integers(1, 10_000, MINUTES - e)
        from strata.lab.data import SymbolBars
        syms[k] = SymbolBars(k, bars, sb.last_bar, sb.first_bar, sb.dividend, sb.split, sb.prev_close_adj, sb.daily, sb.adjustment)
    pert = LabData(data.dates, data.n_minutes, data.vix_prev, syms, data.fingerprint + ":perturbed", data.source)
    e2, d2 = (np.asarray(a) for a in fn(pert, sym, params))
    act = ent >= 0
    bad_a = np.flatnonzero(act & ((e2 != ent) | (d2 != dirn)))
    # (b) compares the signal on a cut history with the SAME signal on the whole history, before the split mask and the
    # filters. `ent` is the traded signal: on validation and holdout it is -1 on every earlier session the view keeps for
    # trailing windows (and on sessions a filter removed), while the rerun on a cut history is unmasked, so comparing the
    # two refused every custom signal that trades at all outside the split (2026-12-11: six candidates' validations).
    ref_e, ref_d = (np.asarray(a) for a in fn(data, sym, params))
    bad_b = []
    for cut in sorted(rng.choice(np.arange(max(1, len(data) // 4), len(data)), size=min(cuts, max(1, len(data) - 1)), replace=False)):
        v = data.upto(str(data.dates[cut]))
        e3, d3 = (np.asarray(a) for a in fn(v, sym, params))
        n = len(v)
        bad_b += list(np.flatnonzero((e3 != ref_e[:n]) | ((d3 != ref_d[:n]) & (ref_e[:n] >= 0))))
    return {"perturbed_sessions": int(act.sum()), "changed_after_noise": [str(data.dates[i]) for i in bad_a[:10]], "changed_after_cut": sorted({str(data.dates[i]) for i in bad_b})[:10],
            "passed": bad_a.size == 0 and not bad_b}


# ----------------------------------------------------------------------------- evaluation
def run(spec: dict, data: LabData, mask: np.ndarray, use_numba: bool = True, _via=None) -> dict:
    """Signals, filters, execution and per-session returns of one normalised spec, restricted to `mask` (no figures are
    recorded: the public entry points are `evaluate` and `evaluate_grid`)."""
    ent, dirn = signals(spec, data)
    ent = np.where(mask, apply_filters(spec, data, ent), -1)
    dirn = np.where(ent >= 0, dirn, 0)
    ex = execute(spec, data, ent, dirn, use_numba, _via)
    out = {"ex": ex, "net": {}, "mask": mask}
    for m in P.COST_STRESS:
        out["net"][m] = net_bp(spec, ex, m, 0)
    out["net_optimistic"] = net_bp(spec, ex, 1.0, 1)
    out["excess"] = excess_bp(spec, data, ex, out["net"][1.0], mask)
    return out


def quick_metrics(net: np.ndarray, net2: np.ndarray, net4: np.ndarray, opt: np.ndarray, excess: np.ndarray, reasons: np.ndarray, dates: np.ndarray) -> dict:
    """The figures recorded for every evaluation (the bootstrap and placebo are in stats.report, run for full evaluations)."""
    t = np.isfinite(net)
    n = int(t.sum())
    if n == 0:
        return {"trades": 0}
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
            "excess_mean_bp": float(np.nanmean(excess[t])), "per_10k_usd": float(x.mean()), "win_rate": float((x > 0).mean()), "profit_factor": float(wins / losses) if losses > 0 else None,
            "sharpe_annual": float(daily.mean() / sd * math.sqrt(252)) if sd > 0 else None, "max_drawdown_bp": float((np.maximum.accumulate(np.concatenate([[0], eq]))[1:] - eq).max()),
            "worst_day_bp": float(x.min()), "cvar5_bp": float(np.sort(x)[: max(1, int(math.ceil(P.CVAR_LEVEL * n)))].mean()), "t_naive": float(x.mean() / (x.std(ddof=1) / math.sqrt(n))) if n > 1 and x.std() > 0 else None,
            "exits": {REASONS[k]: int((rc == k).sum()) for k in range(1, 5)}, "sessions": int(dates.size), "by_year": years}


def _view(data: LabData, split: str, role: str, asset: str = "underlying"):
    v, mask = P.view(data, split, role, asset)
    return v, mask


def trade_list(spec: dict, data: LabData, r: dict, mask: np.ndarray) -> list[dict]:
    """The trades of a run, one dict each: session, fill minute and price, exit minute, price and reason (conservative
    bound), direction, net bp at 1x costs."""
    ex, net = r["ex"], r["net"][1.0]
    out = []
    for i in np.flatnonzero(np.isfinite(net) & mask):
        out.append({"date": str(data.dates[i]), "signal_min": int(ex["signal_min"][i]), "entry_min": int(ex["entry_min"][i]), "entry_px": float(ex["entry_px"][i]),
                    "exit_min": int(ex["exit_min"][0, i]), "exit_px": float(ex["exit_px"][0, i]), "reason": REASONS[int(ex["reason"][0, i])],
                    "direction": int(ex["direction"][i]), "net_bp": float(net[i])})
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
    try:
        r = run(s, v, mask, _via=_EVALUATOR)
        if s["entry"]["type"] == "custom":
            chk = check_custom(s, v, r["ex"]["signal_min"], r["ex"]["direction"])
            base["lookahead_check"] = chk
            if not chk["passed"]:
                raise P.ProtocolError(f"The custom signal {s['entry']['name']!r} changed its entries when bars after the decision were replaced: it reads the future ({chk}).")
        net, exc = r["net"][1.0][mask], r["excess"][mask]
        m = quick_metrics(net, r["net"][2.0][mask], r["net"][4.0][mask], r["net_optimistic"][mask], exc, r["ex"]["reason"][0][mask], sess)
        if full and m["trades"] > 1:
            m["report"] = LS.report(net, exc, sess, placebo_in=LS.placebo_inputs(v, s, r, mask))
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
        except SpecError as err:
            rows.append({**common, "spec": raw, "spec_hash": spec_hash(raw), "status": "invalid", "error": str(err)[:300]})
            vecs.append(np.full((2, int(mask.sum())), np.nan))
            continue
        try:
            r = run(s, v, mask, _via=_EVALUATOR)
        except Exception as err:  # one configuration that fails is a failed trial, not a lost grid
            rows.append({**common, "spec": s, "spec_hash": spec_hash(s), "status": "failed", "error": f"{type(err).__name__}: {err}"[:300]})
            vecs.append(np.full((2, int(mask.sum())), np.nan))
            continue
        net, exc = r["net"][1.0][mask], r["excess"][mask]
        rows.append({**common, "spec": s, "spec_hash": spec_hash(s), "status": "ok",
                     "metrics": quick_metrics(net, r["net"][2.0][mask], r["net"][4.0][mask], r["net_optimistic"][mask], exc, r["ex"]["reason"][0][mask], sess)})
        vecs.append(np.stack([net, exc]))
    stored = registry.record(rows, np.stack(vecs) if vecs else np.zeros((0, 2, int(mask.sum()))))
    g = registry.record_grid(family, team, split, base, axes, [r["id"] for r in stored])
    return {"rows": stored, "grid": g, "seconds": round(time.perf_counter() - t0, 3)}
