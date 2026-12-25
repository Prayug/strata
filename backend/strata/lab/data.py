"""The stored one-minute history as dense arrays, for the research lab.

One array per symbol and field, shaped [sessions x 390]: row = a session of the lab's calendar, column = a minute of the
regular session (column 0 is the bar that STARTS at 09:30 New York time, column 389 the bar that starts at 15:59). A minute
without a bar is NaN, never a carried-forward price. A shortened session has 210 scheduled minutes (it closes at 13:00):
`n_minutes` says so and nothing is stored past it.

What is known when:
  bars[s, m]        known once minute m of session s has closed
  prev_close_adj    the previous session's last bar close, less a cash dividend that goes ex today (and divided by a split
                    ratio when the stored prices are not split-adjusted): an overnight gap measured against it is not a dividend
  vix_prev          the VIX close of the PREVIOUS session of this calendar. Today's VIX close is not loaded into the lab at all
  daily             the daily record's bars, for reference; a session's own daily bar is known only after its close

What the tape does not say (`tape`, `missing_before`): a session can start late, stop early or have holes, and a session can be missing from the store
altogether. A minute counts as a bar only when its four prices are positive numbers, its high is not below its low, and it is not the last price repeated with nothing traded: a feed that
stopped and goes on printing its last price at volume 0 is a tape that stopped. Up to HOLE_TOLERANCE missing minutes are harmless and are counted; more than
that is a halt or a hole, and what depended on it is said to be unknown instead of being read off a neighbouring price.

What was known at a moment (`Replay`): a private copy of a history in which everything after a minute of a session is taken away or replaced, and every
derived figure (first and last bar, daily record, later previous closes, dividends, splits, VIX) is rebuilt from what is left. The look-ahead audit runs on it.
What stays is the exchange calendar: the dates and lengths of later sessions are published in advance.

The arrays are cached on disk under <data folder>/cache/lab/<fingerprint>/ and memory-mapped read-only. The fingerprint is
built from the size and modification time of every store file the loader reads and from each dataset's HEAD manifest, so a
data revision gives a new fingerprint and the old cache is not used again. Reading never writes to the market store.
"""
from __future__ import annotations

import hashlib
import itertools
import json
import math
import os
import shutil
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

from strata.core import calendar as cal
from strata.data.store import MarketStore

MINUTES = 390
OPEN_MINUTE = 9 * 60 + 30
FIELDS = ("open", "high", "low", "close", "volume")
SYMBOLS = ("SPY", "QQQ", "IWM")
CACHE_VERSION = 3  # raise when the arrays or their meaning change: it is part of the fingerprint
HOLE_TOLERANCE = 5  # minutes: a fill, a clock exit or the last bar before the close may be this late (or early) and still count; longer is a halt or a hole


@dataclass
class SymbolBars:
    symbol: str
    bars: np.ndarray  # [5, S, 390]: open, high, low, close, volume
    last_bar: np.ndarray  # [S] the last minute with a bar inside the scheduled session; -1 when the symbol has none that session
    first_bar: np.ndarray  # [S] the first minute with a bar; -1 when none
    dividend: np.ndarray  # [S] cash dividend whose ex-date is this session (0 otherwise)
    split: np.ndarray  # [S] split ratio whose ex-date is this session (1 otherwise)
    prev_close_adj: np.ndarray  # [S] see the module text; NaN for the first session
    daily: np.ndarray  # [5, S] the daily record (open, high, low, close, volume); NaN where it has no row
    adjustment: str | None = None  # "split" when the stored prices are split-adjusted to today

    open = property(lambda self: self.bars[0])
    high = property(lambda self: self.bars[1])
    low = property(lambda self: self.bars[2])
    close = property(lambda self: self.bars[3])
    volume = property(lambda self: self.bars[4])

    def upto(self, n: int) -> "SymbolBars":
        return SymbolBars(self.symbol, self.bars[:, :n], self.last_bar[:n], self.first_bar[:n], self.dividend[:n], self.split[:n], self.prev_close_adj[:n], self.daily[:, :n], self.adjustment)


@dataclass
class LabData:
    dates: np.ndarray  # [S] datetime64[D]
    n_minutes: np.ndarray  # [S] scheduled minutes of the session: 390, or 210 when it is shortened
    vix_prev: np.ndarray  # [S] the VIX close of the previous session; NaN when the store has none for that date
    symbols: dict[str, SymbolBars]
    fingerprint: str
    source: dict = field(default_factory=dict)
    features: dict = field(default_factory=dict, repr=False)  # derived arrays, computed once per data object (strategy.py)

    @property
    def shortened(self) -> np.ndarray:
        return self.n_minutes < MINUTES

    def __len__(self) -> int:
        return int(self.dates.size)

    def index_of(self, d: date | str) -> int:
        """The row of a session date (an error when the date is not a session of this calendar)."""
        i = int(np.searchsorted(self.dates, np.datetime64(str(d), "D")))
        if i >= self.dates.size or str(self.dates[i]) != str(d):
            raise KeyError(f"{d} is not a session of the lab's calendar")
        return i

    def upto(self, last: date | str) -> "LabData":
        """The same history with every session after `last` removed (views, nothing copied). A research caller is handed
        this: sessions after its split do not exist in what it holds."""
        n = int(np.searchsorted(self.dates, np.datetime64(str(last), "D"), side="right"))
        return LabData(self.dates[:n], self.n_minutes[:n], self.vix_prev[:n], {k: v.upto(n) for k, v in self.symbols.items()}, self.fingerprint,
                       {**self.source, "truncated_after": str(last)})


# ----------------------------------------------------------------------------- what the tape does and does not say
def missing_before(data: LabData) -> np.ndarray:
    """[S] how many exchange sessions lie between the row before and this one that the history does not hold. 0 on a complete calendar. A close, a range or
    a VIX value of "yesterday" read across such a gap is several sessions old, so the features treat it as unknown."""
    key = ("missing_before",)
    if key not in data.features:
        out = np.zeros(len(data), np.int64)
        d = data.dates.astype("datetime64[D]")
        for i in np.flatnonzero(np.diff(d).astype(np.int64) > 1) + 1:
            a, b = date.fromisoformat(str(d[i - 1])), date.fromisoformat(str(d[i]))
            out[i] = sum(1 for x in (date.fromordinal(o) for o in range(a.toordinal() + 1, b.toordinal())) if cal.is_trading_day(x))
        data.features[key] = out
    return data.features[key]


def _repeats(b: SymbolBars, V: np.ndarray) -> np.ndarray:
    """[S, 390] minutes that only repeat the last price: one price all minute, equal to the close before it (or the first of the session), and nothing traded
    (volume 0 or missing). Whether a minute is one is known when it has passed: it is compared with earlier minutes only."""
    flat = V & ~(b.volume > 0) & (b.high == b.low) & (b.open == b.close)
    rows = np.flatnonzero(flat.any(axis=1))
    if rows.size:
        v, c = V[rows], np.asarray(b.close)[rows]
        last = np.maximum.accumulate(np.where(v, np.arange(MINUTES)[None, :], -1), axis=1)
        before = np.concatenate([np.full((rows.size, 1), -1), last[:, :-1]], axis=1)
        flat[rows] &= (before < 0) | (np.take_along_axis(c, np.maximum(before, 0), axis=1) == c)
    return flat


IMPOSSIBLE = 1e-6  # how far, as a share of the price, an open or a close may lie outside its bar's low and high: rounding only


def tape(data: LabData, sym: str) -> dict:
    """How complete each session of a symbol is, from its bars: `valid` [S, 390] (a price was made: see the module text), `first` and `last` valid minute (-1:
    none), `missing` scheduled minutes without a valid bar, `longest_hole` between the first and the last, and three yes/no answers per session:
    `open_ok` (the first bar is at most HOLE_TOLERANCE minutes after 09:30), `close_ok` (the last one reaches the scheduled close, 13:00 on a shortened
    session, within HOLE_TOLERANCE) and `prev_ok` (the row before is the previous exchange session and its tape reached its close). These describe the
    stored tape after the fact. A bar whose open or close lies outside its low and high is no price either: it is not `valid`, and `impossible` counts them
    per session (none of the owner's 1.76 million bars of 2016 to 2021 is one). `open_ok` is known a few minutes into the session, `prev_ok` before it; `close_ok` only after its close."""
    key = ("tape", sym)
    if key not in data.features:
        b, nm, S = data.symbols[sym], data.n_minutes.astype(np.int64), len(data)
        with np.errstate(invalid="ignore"):
            V = np.arange(MINUTES)[None, :] < nm[:, None]
            for i in range(4):
                V = V & (b.bars[i] > 0) & (b.bars[i] < np.inf)
            V = V & (b.high >= b.low)
            slack = IMPOSSIBLE * np.abs(b.high)
            possible = (b.open <= b.high + slack) & (b.open >= b.low - slack) & (b.close <= b.high + slack) & (b.close >= b.low - slack)
            impossible = V & ~possible  # an open or a close outside low..high was never made in that minute: the bar is left out, and counted
            V = V & possible
            V = V & ~_repeats(b, V)
        some = V.any(axis=1) if S else np.zeros(0, bool)
        first = np.where(some, np.argmax(V, axis=1), -1).astype(np.int64)
        last = np.where(some, MINUTES - 1 - np.argmax(V[:, ::-1], axis=1), -1).astype(np.int64)
        missing = nm - V.sum(axis=1)
        longest = np.zeros(S, np.int64)
        for s in np.flatnonzero(some & (V.sum(axis=1) < last - first + 1)):
            at = np.flatnonzero(V[s])
            longest[s] = int(np.diff(at).max()) - 1
        open_ok, close_ok = some & (first <= HOLE_TOLERANCE), some & (nm - 1 - last <= HOLE_TOLERANCE)
        prev_ok = np.ones(S, bool)
        prev_ok[1:] = close_ok[:-1] & (missing_before(data)[1:] == 0)
        data.features[key] = {"valid": V, "first": first, "last": last, "missing": missing, "longest_hole": longest, "open_ok": open_ok, "close_ok": close_ok, "prev_ok": prev_ok,
                              "impossible": impossible.sum(axis=1)}
    return data.features[key]


def content_key(data: LabData) -> str:
    """A hash of everything a signal can read except the bars themselves, which the fingerprint stands for (a synthetic fingerprint covers the bars only)."""
    key = ("content_key",)
    if key not in data.features:
        h = hashlib.sha256(f"{data.fingerprint}|{len(data)}".encode())
        for a in (data.dates.astype("datetime64[D]").astype(np.int64), data.n_minutes, data.vix_prev):
            h.update(np.ascontiguousarray(a).tobytes())
        for k in sorted(data.symbols):
            b = data.symbols[k]
            h.update(k.encode())
            for a in (b.last_bar, b.first_bar, b.dividend, b.split, b.prev_close_adj, b.daily):
                h.update(np.ascontiguousarray(a).tobytes())
        data.features[key] = h.hexdigest()[:16]
    return data.features[key]


_views = itertools.count(1)


def _read_only(a: np.ndarray) -> np.ndarray:
    """The same numbers through a read-only buffer: unlike a view, it cannot be made writable again."""
    return np.asarray(memoryview(a).toreadonly())


def seal(data: LabData) -> LabData:
    """The history as it is handed to a signal: an object of its own, with read-only bars, its own copy of every small array and of the table of symbols, and an
    empty feature cache. What the signal does to it reaches neither the evaluator nor the next signal. Its fingerprint is new each time and of one form for
    the whole history and for every replay, so that neither can be told from the other by it."""
    small = lambda a: _read_only(np.array(a))
    syms = {k: SymbolBars(k, _read_only(b.bars), small(b.last_bar), small(b.first_bar), small(b.dividend), small(b.split), small(b.prev_close_adj), small(b.daily), b.adjustment)
            for k, b in data.symbols.items()}
    return LabData(np.array(data.dates), small(data.n_minutes), small(data.vix_prev), syms, f"{data.fingerprint}:view{next(_views)}", dict(data.source))


class Replay:
    """A private copy of a history, to ask what a decision would have been had the future been different or not there yet.

    `asof(cuts, ahead, end)` returns a LabData in which, for each cut (session, minute, how[, key]), every symbol's bars from that minute on are gone (how 0:
    the tape stops there) or replaced, and so are the `ahead` sessions after it; every derived figure that depends on what was changed is computed again: first
    and last bar, the daily record of the session (gone when the tape stops), the previous close of the sessions after it, their dividends, splits and VIX.
    `end`: nothing is known after that session: later rows keep their date and scheduled length (the exchange calendar is public) and have no bars.

    What replaces the bars is what another whole session did over the same minutes, as it was (+1) or mirrored (-1), with a little noise, joined to the last
    price before the cut: the changed history looks like any other, and nothing in it says where the cut was. +2 and -2 add a drift of up to 5% over the rest
    of the day, other volumes, a dividend, a split and a jump of the VIX, for a rule that reacts to large moves only. The same (session, minute, how, key)
    always gives the same future.

    `asof([])` is the history itself. Each result has an empty feature cache and a fingerprint of its own (a signal that keeps results by fingerprint must not
    be handed its old ones). The arrays are shared with this object: use one result at a time and call `restore()` before the next."""

    def __init__(self, data: LabData, seed: int = 11):
        self.src, self.seed, self._key = data, int(seed), itertools.count(1)
        self.nm = data.n_minutes.astype(np.int64)
        self.vix = np.array(data.vix_prev, float)
        self.b = {k: {"bars": np.array(v.bars, dtype=np.float64, order="C"), "last": np.array(v.last_bar), "first": np.array(v.first_bar), "div": np.array(v.dividend, float),
                      "split": np.array(v.split, float), "prev": np.array(v.prev_close_adj, float), "daily": np.array(v.daily, float)} for k, v in data.symbols.items()}
        self.touched: set[int] = set()
        self.blank = len(data)
        whole = {k: (self.nm == MINUTES) & (tape(data, k)["missing"] == 0) for k in data.symbols}
        both = np.logical_and.reduce(list(whole.values())) if whole else np.zeros(0, bool)
        self.donors = {k: np.flatnonzero(both if both.sum() >= 5 else w) for k, w in whole.items()}  # the same day for every symbol, when there are enough: they move together

    def _path(self, k: str, c: int, n: int, how: int, rng, pick: float, push: float) -> tuple[np.ndarray, np.ndarray]:
        """(log of open, high, low, close against the last price, volume) of n made-up minutes from minute c on."""
        rows = self.donors[k]
        if rows.size:
            j = int(rows[int(pick * rows.size)])
            d = np.asarray(self.src.symbols[k].bars[:, j, max(c - 1, 0):c + n], float)
            x, v = np.log(d[:4, -n:] / (d[3, 0] if c else d[0, 0])), d[4, -n:]
        else:
            z = np.cumsum(rng.normal(0, 0.0008, n))
            o = np.concatenate([[0.0], z[:-1]])
            x, v = np.stack([o, np.maximum(o, z) + 1e-4, np.minimum(o, z) - 1e-4, z]), np.round(np.exp(rng.normal(8, 0.5, n)))
        if how < 0:
            x = np.stack([-x[0], -x[2], -x[1], -x[3]])
        x = x * rng.uniform(0.8, 1.25)
        add = np.cumsum(rng.normal(0, 5e-5, n)) + push * np.arange(1, n + 1) / n
        was = np.concatenate([[0.0], add[:-1]])
        return x + np.stack([was, np.maximum(was, add), np.minimum(was, add), add]), v

    def _change(self, k: str, s: int, c: int, how: int, rng, pick: float, push: float) -> None:
        """Bars c.. of session s of symbol k, and that session's own aggregates."""
        q, nm = self.b[k], int(self.nm[s])
        B = q["bars"]
        if how == 0:
            B[:, s, c:] = np.nan
        elif c < nm:
            n = nm - c
            known = B[3, s, :c][np.isfinite(B[3, s, :c])]
            prev = float(q["prev"][s]) if np.isfinite(q["prev"][s]) and q["prev"][s] > 0 else 100.0
            ref = float(known[-1]) if known.size else prev * math.exp(rng.normal(0, 0.004))
            x, v = self._path(k, c, n, how, rng, pick, push)
            own, theirs = B[4, s, :c][B[4, s, :c] > 0], v[v > 0]
            size = (float(np.median(own)) / float(np.median(theirs)) if own.size and theirs.size else 1.0) * (10 ** rng.uniform(-1.5, 1.5) if abs(how) > 1 else 1.0)
            B[:4, s, c:nm] = ref * np.exp(x)
            B[4, s, c:nm] = np.round(np.nan_to_num(v) * size) + 1
        have = np.flatnonzero(np.isfinite(B[3, s]))
        q["first"][s], q["last"][s] = (have[0], have[-1]) if have.size else (-1, -1)
        if not have.size or (how == 0 and c < nm):
            q["daily"][:, s] = np.nan
        elif c < nm:
            q["daily"][:, s] = [B[0, s, have[0]], np.nanmax(B[1, s]), np.nanmin(B[2, s]), B[3, s, have[-1]] * (1 + rng.normal(0, 2e-4)), np.nansum(B[4, s]) * rng.uniform(1.0, 1.02)]

    def asof(self, cuts, ahead: int = 0, end: int | None = None) -> LabData:
        S, first = len(self.src), next(iter(self.b))
        for s, c, how, *key in cuts:
            s, c, how = int(s), int(c), int(how)
            rng = np.random.default_rng((self.seed, s, c, how + 2, key[0] if key else next(self._key)))
            for j in range(s, min(S, s + 2 + ahead)):  # the session, those after it, and what is read off the last of them one day later
                self.touched.add(j)
                if j > s:
                    for k, q in self.b.items():
                        if j <= s + ahead:
                            at = int(rng.integers(S))
                            q["div"][j] = 0.0 if how == 0 else float(rng.choice([0.0, 0.9])) if abs(how) > 1 else float(self.src.symbols[k].dividend[at])
                            q["split"][j] = 1.0 if how == 0 else float(rng.choice([1.0, 2.0])) if abs(how) > 1 else float(self.src.symbols[k].split[at])
                        was = q["bars"][3, j - 1, q["last"][j - 1]] if q["last"][j - 1] >= 0 else np.nan
                        q["prev"][j] = (was if self.src.symbols[k].adjustment == "split" else was / q["split"][j]) - q["div"][j]
                    v = self.vix[j] if np.isfinite(self.vix[j]) else 20.0
                    self.vix[j] = np.nan if how == 0 else abs(v) * math.exp(rng.normal(0, 0.5 if abs(how) > 1 else 0.08))
                if j <= s + ahead:
                    side = how if j == s else abs(how) * int(rng.choice([-1, 1]))
                    pick, push = float(rng.random()), float(np.sign(side) * rng.uniform(0.003, 0.05)) if abs(how) > 1 else 0.0
                    for k in self.b:  # the other symbols go the same way, or, in one replay in four, their own
                        apart = k != first and how and rng.random() < 0.25
                        self._change(k, j, c if j == s else 0, -side if apart else side, rng, float(rng.random()) if apart else pick, -push if apart else push)
        if end is not None and end + 1 < S:
            self.blank = n = end + 1
            self.vix[n:] = np.nan
            for q in self.b.values():
                q["bars"][:, n:] = np.nan
                for name, v in (("daily", np.nan), ("last", -1), ("first", -1), ("div", 0.0), ("split", 1.0), ("prev", np.nan)):
                    q[name][..., n:] = v
        syms = {k: SymbolBars(k, *(_read_only(q[x]) for x in ("bars", "last", "first", "div", "split", "prev", "daily")), self.src.symbols[k].adjustment) for k, q in self.b.items()}
        return LabData(np.array(self.src.dates), _read_only(np.array(self.src.n_minutes)), _read_only(self.vix), syms, f"{self.src.fingerprint}:view{next(_views)}", dict(self.src.source))

    def restore(self) -> None:
        parts = [np.array(sorted(j for j in self.touched if j < self.blank), np.int64), slice(self.blank, None)]
        for rows in parts:
            self.vix[rows] = self.src.vix_prev[rows]
            for k, q in self.b.items():
                v = self.src.symbols[k]
                q["bars"][:, rows] = v.bars[:, rows]
                q["daily"][:, rows] = v.daily[:, rows]
                for name, a in (("last", v.last_bar), ("first", v.first_bar), ("div", v.dividend), ("split", v.split), ("prev", v.prev_close_adj)):
                    q[name][rows] = a[rows]
        self.touched.clear()
        self.blank = len(self.src)


# ----------------------------------------------------------------------------- fingerprint
def _files_read(store: MarketStore, symbols: tuple[str, ...]) -> list[Path]:
    out: list[Path] = []

    def ds(k) -> list[Path]:  # every data file (at any depth), the version pointer, and the whole/partial session marks
        base = store.dataset_dir(k)
        return sorted((base / "data").rglob("*.parquet")) + [base / "HEAD", base / "sessions.json"]

    for sym in symbols:
        for k in store.datasets(sym, "underlying", res="1m") + store.datasets(sym, "underlying", res="1d"):
            out += ds(k)
        out.append(store.root / "reference" / "corporate_actions" / f"{sym}.parquet")
    for k in store.datasets("VIX", "underlying", res="1d"):
        out += ds(k)
    return out


def fingerprint(store: MarketStore, symbols: tuple[str, ...] = SYMBOLS) -> str:
    """What the loader would read, as one short hash: file names, sizes and modification times, and each HEAD manifest's name."""
    h = hashlib.sha256(f"lab-cache-{CACHE_VERSION}|{','.join(symbols)}".encode())
    for f in _files_read(store, symbols):
        try:
            st = f.stat()
        except OSError:
            h.update(f"{f.relative_to(store.root)}|absent".encode())
            continue
        head = f.read_text().strip() if f.name == "HEAD" else ""
        h.update(f"{f.relative_to(store.root)}|{st.st_size}|{st.st_mtime_ns}|{head}".encode())
    return h.hexdigest()[:16]


# ----------------------------------------------------------------------------- building
def _dense(store: MarketStore, sym: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(session dates, minute index, values[5, rows]) of every stored regular-session one-minute bar of a symbol."""
    m = store.read_bars(sym, "1m")
    if m.is_empty():
        return np.empty(0, "datetime64[D]"), np.empty(0, np.int64), np.empty((5, 0))
    et = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(et.dt.date().alias("_d"), (et.dt.hour().cast(pl.Int32) * 60 + et.dt.minute().cast(pl.Int32) - OPEN_MINUTE).alias("_m"))
    m = m.filter((pl.col("_m") >= 0) & (pl.col("_m") < MINUTES))
    return m["_d"].to_numpy().astype("datetime64[D]"), m["_m"].to_numpy().astype(np.int64), np.vstack([m[c].to_numpy().astype(np.float64) for c in FIELDS])


def build(store: MarketStore, symbols: tuple[str, ...] = SYMBOLS) -> LabData:
    raw = {s: _dense(store, s) for s in symbols}
    days = np.unique(np.concatenate([r[0] for r in raw.values()])) if raw else np.empty(0, "datetime64[D]")
    if days.size == 0:
        raise LookupError(f"No one-minute bars are stored for {', '.join(symbols)}.")
    pydays = [date.fromisoformat(str(d)) for d in days]
    n_minutes = np.array([cal.session_minutes(d) for d in pydays], dtype=np.int16)
    S = days.size
    out: dict[str, SymbolBars] = {}
    dropped = {}
    for sym, (d, mi, vals) in raw.items():
        bars = np.full((5, S, MINUTES), np.nan)
        row = np.searchsorted(days, d)
        inside = mi < n_minutes[row]  # a print after an early close is not part of the session
        dropped[sym] = int((~inside).sum())
        bars[:, row[inside], mi[inside]] = vals[:, inside]
        have = np.isfinite(bars[3])
        any_bar = have.any(axis=1)
        last_bar = np.where(any_bar, MINUTES - 1 - np.argmax(have[:, ::-1], axis=1), -1).astype(np.int16)
        first_bar = np.where(any_bar, np.argmax(have, axis=1), -1).astype(np.int16)
        div, split = np.zeros(S), np.ones(S)
        for r in store.read_corporate_actions(sym).iter_rows(named=True):
            i = int(np.searchsorted(days, np.datetime64(r["ex_date"], "D")))
            if i < S and days[i] == np.datetime64(r["ex_date"], "D"):
                if r["action"] == "dividend" and r["amount"]:
                    div[i] += float(r["amount"])
                elif r["action"] == "split" and r["ratio"]:
                    split[i] *= float(r["ratio"])
        adj = store.price_adjustment(sym)
        last_close = np.where(any_bar, bars[3][np.arange(S), np.maximum(last_bar, 0)], np.nan)
        prev = np.concatenate([[np.nan], last_close[:-1]])
        prev_adj = (prev if adj == "split" else prev / split) - div
        daily = np.full((5, S), np.nan)
        dd = store.read_daily(sym) if store.has_daily(sym) else None
        if dd is not None and not dd.is_empty():
            ddates = dd["date"].to_numpy().astype("datetime64[D]")
            pos = np.searchsorted(ddates, days)
            ok = (pos < ddates.size) & (ddates[np.minimum(pos, ddates.size - 1)] == days)
            for j, c in enumerate(FIELDS):
                daily[j, ok] = dd[c].to_numpy().astype(np.float64)[pos[ok]]
        out[sym] = SymbolBars(sym, bars, last_bar, first_bar, div, split, prev_adj, daily, adj)
    vix_prev = np.full(S, np.nan)
    vd = store.read_daily("VIX") if store.has_daily("VIX") else None
    if vd is not None and not vd.is_empty():
        vdates, vclose = vd["date"].to_numpy().astype("datetime64[D]"), vd["close"].to_numpy().astype(np.float64)
        pos = np.searchsorted(vdates, days[:-1])
        ok = (pos < vdates.size) & (vdates[np.minimum(pos, vdates.size - 1)] == days[:-1])
        vix_prev[1:][ok] = vclose[pos[ok]]  # session i reads the close dated session i-1, and only that one
    versions = {s: (store.manifest(s) or {}).get("version") for s in (*symbols, "VIX")}  # read-only: None when a manifest is pending
    return LabData(days, n_minutes, vix_prev, out, fingerprint(store, symbols),
                   {"symbols": list(symbols), "store_versions": versions, "bars_after_early_close_dropped": dropped, "root": str(store.root)})


# ----------------------------------------------------------------------------- cache
_memory: dict[tuple[str, str], LabData] = {}


def _cache_root(cache_dir: Path | None) -> Path:
    if cache_dir is not None:
        return Path(cache_dir)
    from strata.config import get_settings
    return get_settings().cache_dir / "lab"


def _save(d: LabData, folder: Path) -> None:
    tmp = folder.with_name(f".{folder.name}.{os.getpid()}.tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    for sym, b in d.symbols.items():
        np.save(tmp / f"{sym}.bars.npy", b.bars)
        np.savez(tmp / f"{sym}.small.npz", last_bar=b.last_bar, first_bar=b.first_bar, dividend=b.dividend, split=b.split, prev_close_adj=b.prev_close_adj, daily=b.daily)
    np.savez(tmp / "calendar.npz", dates=d.dates.astype("datetime64[D]").astype(np.int64), n_minutes=d.n_minutes, vix_prev=d.vix_prev)
    (tmp / "meta.json").write_text(json.dumps({"fingerprint": d.fingerprint, "source": d.source, "adjustment": {s: b.adjustment for s, b in d.symbols.items()}}, indent=1))
    try:
        os.replace(tmp, folder)
    except OSError:  # another process finished the same cache first: its copy is the same content
        shutil.rmtree(tmp, ignore_errors=True)


def _open(folder: Path) -> LabData:
    meta = json.loads((folder / "meta.json").read_text())
    c = np.load(folder / "calendar.npz")
    syms = {}
    for sym in meta["source"]["symbols"]:
        s = np.load(folder / f"{sym}.small.npz")
        bars = np.load(folder / f"{sym}.bars.npy", mmap_mode="r")  # read-only: a signal cannot change the history it is given
        syms[sym] = SymbolBars(sym, bars, s["last_bar"], s["first_bar"], s["dividend"], s["split"], s["prev_close_adj"], s["daily"], meta["adjustment"].get(sym))
    return LabData(c["dates"].astype("datetime64[D]"), c["n_minutes"], c["vix_prev"], syms, meta["fingerprint"], meta["source"])


def load(symbols: tuple[str, ...] = SYMBOLS, store: MarketStore | None = None, cache_dir: Path | None = None, use_cache: bool = True) -> LabData:
    """The lab's arrays for these symbols, from the store Strata's settings name (or the one given). Built once per data
    revision; after that a load opens the cached arrays (measured on the real history: see docs/LAB.md)."""
    store = store or MarketStore()
    symbols = tuple(symbols)
    fp = fingerprint(store, symbols)
    key = (str(store.root), fp)
    if use_cache and key in _memory:
        return _memory[key]
    folder = _cache_root(cache_dir) / fp
    if use_cache and (folder / "meta.json").exists():
        try:
            d = _open(folder)
        except (OSError, ValueError, KeyError):  # a damaged cache is rebuilt, never trusted
            shutil.rmtree(folder, ignore_errors=True)
            d = None
        if d is not None:
            _memory[key] = d
            return d
    d = build(store, symbols)
    if use_cache:
        folder.parent.mkdir(parents=True, exist_ok=True)
        _save(d, folder)
        for old in folder.parent.iterdir():  # a revision leaves the previous cache behind: keep the current one only
            if old.is_dir() and old.name != fp and not old.name.startswith(".") and (old / "meta.json").exists():
                try:
                    if json.loads((old / "meta.json").read_text())["source"].get("root") == str(store.root):
                        shutil.rmtree(old, ignore_errors=True)
                except (OSError, ValueError, KeyError):
                    pass
        d = _open(folder)
        _memory[key] = d
    return d


def from_arrays(dates, bars: dict[str, np.ndarray], n_minutes=None, vix_prev=None, dividends: dict | None = None, label: str = "synthetic") -> LabData:
    """A LabData from arrays in memory (tests and synthetic studies). `bars[sym]` is [5, S, 390]. Anything built this way
    carries the fingerprint "synthetic:<hash>", so a registry row can never pass it off as stored history."""
    days = np.array(dates, dtype="datetime64[D]")
    S = days.size
    nm = np.full(S, MINUTES, np.int16) if n_minutes is None else np.asarray(n_minutes, np.int16)
    h = hashlib.sha256(label.encode())
    syms = {}
    for sym, b in bars.items():
        b = np.array(b, dtype=np.float64)
        b[:, np.arange(MINUTES)[None, :] >= nm[:, None]] = np.nan
        have = np.isfinite(b[3])
        any_bar = have.any(axis=1)
        last_bar = np.where(any_bar, MINUTES - 1 - np.argmax(have[:, ::-1], axis=1), -1).astype(np.int16)
        first_bar = np.where(any_bar, np.argmax(have, axis=1), -1).astype(np.int16)
        div = np.zeros(S) if not dividends or sym not in dividends else np.asarray(dividends[sym], float)
        last_close = np.where(any_bar, b[3][np.arange(S), np.maximum(last_bar, 0)], np.nan)
        prev_adj = np.concatenate([[np.nan], last_close[:-1]]) - div
        daily = np.vstack([np.where(any_bar, b[0][np.arange(S), np.maximum(first_bar, 0)], np.nan), np.nanmax(np.where(have, b[1], -np.inf), axis=1), np.nanmin(np.where(have, b[2], np.inf), axis=1),
                           last_close, np.nansum(b[4], axis=1)])
        h.update(np.nan_to_num(b).tobytes())
        syms[sym] = SymbolBars(sym, b, last_bar, first_bar, div, np.ones(S), prev_adj, daily, "split")
    vp = np.full(S, np.nan) if vix_prev is None else np.asarray(vix_prev, float)
    return LabData(days, nm, vp, syms, "synthetic:" + h.hexdigest()[:12], {"symbols": list(bars), "synthetic": True, "label": label})
