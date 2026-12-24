"""V14 performance: one session's option prints as a compact read-only TAPE, and the chain a run reads from it, made row by row as it is read.

What was slow (measured, docs/v14_evidence/performance): for every session and every configuration the engine built the whole chain, a row for
every contract at every minute (about 30,000 rows, 4.6 MB for SPY's same-day expiration), of which a plan reads the contracts at its entry
minutes and, at the other minutes, the one or two contracts it holds.

  SessionTape   the stored prints of the expirations a run reads, grouped by contract and in time order, with nothing that depends on the run
                (no ticks, no underlying price, no rate): the same tape serves every configuration, so a worker keeps it (TapeCache).
  TapeChain     a DayChain whose rows exist when they are read: `rows(si)` makes the snapshot of one minute (every contract that has printed),
                `find(si, key)` makes one contract's path through the session. A row holds what DayChain.from_trade_arrays puts in it.

Everything here is an optimisation and nothing more: STRATA_ENGINE_PLAIN_LOOP=1 leaves it out, and the results must be equal to the last digit."""
from __future__ import annotations

import math
import os
import threading
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

from strata.core import calendar as cal
from strata.data.store import MarketStore
from strata.engine.market import TRADE_BAR_SECONDS, DayChain, contract_key

COLUMNS = ["ts", "occ", "expiration", "strike", "right", "close", "volume"]  # what a tape is made from


class SessionTape:
    """Per contract (ascending key): key, exp, strike, is_call, occ and its bars [start, stop); per bar: `end` (seconds after the open at which the
    bar ended), `px` (its close) and `cum` (the contract's volume so far). The arrays are marked read-only."""
    __slots__ = ("open_t", "key", "exp", "strike", "is_call", "occ", "start", "stop", "end", "px", "cum", "first_end", "last_end", "nbytes")

    def __init__(self, open_t: int, key, exp, strike, is_call, occ: list, start, stop, end, px, cum):
        self.open_t = int(open_t)
        self.key, self.exp, self.strike, self.is_call, self.occ = key, exp, strike, is_call, occ
        self.start, self.stop, self.end, self.px, self.cum = start, stop, end, px, cum
        self.first_end = self.open_t + int(end.min())
        self.last_end = self.open_t + int(end.max())
        arrays = (key, exp, strike, is_call, start, stop, end, px, cum)
        for a in arrays:
            a.flags.writeable = False
        self.nbytes = sum(a.nbytes for a in arrays) + 90 * len(occ) + 400


def _by_contract(key: np.ndarray, e: np.ndarray, c: np.ndarray, k: np.ndarray) -> np.ndarray:
    """np.argsort(key, kind="stable"). The keys of a session are few and close together, so they are first written as small numbers in the same order
    (expiration, calls first, strike), which numpy sorts by their digits instead of by comparing them."""
    s = np.round(k * 1000).astype(np.int64)
    s -= s.min()
    step = next(q for q in (1000, 500, 250, 100, 50, 10, 1) if not (s % q).any())
    s //= step
    code = ((e - e.min()) * 2 + (1 - c.astype(np.int64))) * (int(s.max()) + 1) + s
    return np.argsort(code.astype(np.uint16) if int(code.max()) < 65536 else key, kind="stable")


def make_tape(bars: pl.DataFrame, d: date) -> SessionTape | str | None:
    """The tape of one session's stored bars. "empty" when no bar starts inside the session. None for any file this reading cannot be shown to
    treat as the sorted reading does (the same list as market._trade_chain_arrays: a missing time, symbol, expiration, strike or right; two bars
    of one contract at one time; a symbol that is not one contract's numbers, or numbers that are not one symbol's): the caller builds the
    whole chain as before."""
    open_t, close_t = (int(x.timestamp()) for x in cal.session_bounds(d))
    if bars is None or bars.is_empty():
        return "empty"
    if bars["right"].null_count() or bars["ts"].dtype != pl.Datetime("us", "UTC"):
        return None
    # the times and dates as the numbers they are stored as (microseconds, days): one array each, no expression per column
    if bars["ts"].null_count():
        return None
    t_exact = bars["ts"].to_physical().to_numpy()
    if int(t_exact.min()) < open_t * 1_000_000 or int(t_exact.max()) >= close_t * 1_000_000:  # only bars that start inside the regular session
        keep = (t_exact // 1_000_000 >= open_t) & (t_exact // 1_000_000 < close_t)
        if not keep.any():
            return "empty"
        bars = bars.filter(pl.Series(keep))
        t_exact = t_exact[keep]
    if any(bars[c].null_count() for c in ("occ", "expiration", "strike")):
        return None
    e_raw = bars["expiration"].to_physical().to_numpy().astype(np.int64)
    k_raw = bars["strike"].to_numpy().astype(float)
    c_raw = (bars["right"] == "C").to_numpy()
    key_raw = contract_key(e_raw, c_raw, k_raw)
    perm = _by_contract(key_raw, e_raw, c_raw, k_raw) if np.all(t_exact[1:] >= t_exact[:-1]) else np.lexsort((t_exact, key_raw))
    key_s, t_s = key_raw[perm], t_exact[perm]
    same = key_s[1:] == key_s[:-1]
    if np.any(same & (t_s[1:] == t_s[:-1])):
        return None
    n = key_s.size
    start = np.flatnonzero(np.r_[True, ~same])
    stop = np.r_[start[1:], n]
    occ_s = bars["occ"].gather(perm)
    if not np.array_equal(np.flatnonzero((occ_s.slice(1) != occ_s.slice(0, n - 1)).to_numpy()) + 1, start[1:]):
        return None
    occ = occ_s.gather(start).to_list()
    if len(set(occ)) != start.size:
        return None
    px = bars["close"].to_numpy().astype(float)[perm]
    if not np.isfinite(px).all():
        return None  # a bar without a price: the whole chain says what such a row means
    end = (np.minimum(t_s // 1_000_000 + 60, close_t) - open_t).astype(np.int32)
    run = np.cumsum(bars["volume"].fill_null(0).to_numpy().astype(np.int64)[perm])
    cum = run - np.repeat(np.r_[0, run][start], stop - start)
    if cum.size and int(cum.max()) < 2 ** 31 and int(cum.min()) >= -2 ** 31:
        cum = cum.astype(np.int32)
    first = perm[start]
    return SessionTape(open_t, key_s[start], e_raw[first], k_raw[first], c_raw[first], occ, start.astype(np.int64), stop.astype(np.int64), end, px, cum)


class TapeCache:
    """The tapes a process has made, up to `limit` bytes. A run reads its sessions in order and the next configuration reads them again in the same
    order: when they do not all fit, dropping the oldest would drop each one just before it is asked for. So a tape is let go only when
    neither this run nor the one before used it, and what does not fit is read each time. A tape is filed under the file it was read from and
    the expirations read, with the file's size, time (to the nanosecond) and number: a file that was replaced is read again."""

    def __init__(self, limit: int | None = None):
        """`limit`: bytes, or None for what STRATA_TAPE_CACHE_MB says when a run starts (32 MB when it says nothing: a process that serves pages
        keeps little; a calculation worker makes room for a whole history, plan/worker._serve)."""
        self.fixed, self.limit, self.bytes, self.run, self.kept, self.lock = limit is not None, int(limit or 32 * 2 ** 20), 0, 0, {}, threading.Lock()
        self.hits = self.misses = 0

    @staticmethod
    def stamp(path: Path) -> tuple | None:
        try:
            s = path.stat()
        except OSError:
            return None
        return s.st_size, s.st_mtime_ns, s.st_ino

    def begin(self) -> None:
        """A run starts."""
        self.run += 1
        if not self.fixed:
            self.limit = int(float(os.environ.get("STRATA_TAPE_CACHE_MB") or 32) * 2 ** 20)

    def get(self, key: tuple, stamp: tuple | None):
        got = self.kept.get(key)
        if got is not None and stamp is not None and got[0] == stamp:
            got[3] = self.run
            self.hits += 1
            return got[1]
        self.misses += 1
        return None

    def put(self, key: tuple, stamp: tuple | None, tape, size: int) -> None:
        if stamp is None or size > self.limit:
            return
        with self.lock:
            old = self.kept.pop(key, None)
            if old is not None:
                self.bytes -= old[2]
            if self.bytes + size > self.limit:
                for k in [k for k, v in self.kept.items() if v[3] < self.run - 1]:
                    self.bytes -= self.kept.pop(k)[2]
            if self.bytes + size <= self.limit:
                self.kept[key] = [stamp, tape, size, self.run]
                self.bytes += size


TAPES = TapeCache()


class _Stats:
    """contract_stats of a TapeChain: what _expand_trade_core counts for each contract, for the ones asked for."""

    def __init__(self, tape: SessionTape):
        self.tape = tape

    def get(self, key: int, default=None):
        tp = self.tape
        c = int(tp.key.searchsorted(key))
        if c >= tp.key.size or int(tp.key[c]) != key:
            return default
        a, b = int(tp.start[c]), int(tp.stop[c])
        return {"occ": tp.occ[c], "bars": b - a, "volume": int(tp.cum[b - 1]), "first_print": tp.open_t + int(tp.end[a]), "last_print": tp.open_t + int(tp.end[b - 1])}


_COLS = ("ts", "exp", "strike", "is_call", "key", "trade_based", "bid", "ask", "bid_size", "ask_size", "volume", "oi", "quote_ts", "print_start", "under", "mid",
         "_iv", "_delta", "_gamma", "_theta", "_vega", "_filled")


class TapeChain(DayChain):
    """The chain market._trade_chain_arrays and DayChain.from_trade_arrays build, with its rows made when they are read. The row numbers are
    not the whole chain's: a number means a row of this object, and stays valid for the session."""

    def __init__(self, tape: SessionTape, ticks: list[int], ser, r: float):
        self.tape, self.ser, self.r = tape, ser, r
        T = np.asarray(sorted(ticks), np.int64)
        self.snap_ts = T[int(T.searchsorted(tape.first_end)):]  # the ticks at which some contract has printed: the whole chain's snapshots
        self._off = (self.snap_ts - tape.open_t).astype(np.int64)
        for c in _COLS:
            setattr(self, c, np.zeros(0, np.int64 if c in ("ts", "exp", "key", "bid_size", "ask_size", "volume", "oi", "quote_ts", "print_start") else bool if c in ("is_call", "trade_based", "_filled") else float))
        self._n = 0
        self._snaps: dict[int, tuple[int, int]] = {}
        self._paths: dict[int, tuple[int, int] | None] = {}
        self.kind = "quotes"
        self.multipliers: dict = {}
        self.contract_stats = _Stats(tape)
        self.greeks_computed = False
        self._unfilled = 0
        self._exp_close: dict[int, int] = {}
        # the stretch of the underlying's bars this session's prints can reach (market._trade_chain_arrays)
        lo, hi = (int(x) for x in np.searchsorted(ser.end, [tape.first_end, tape.last_end], side="right"))
        self._lo = max(lo - 1, 0)
        self._ends, self._closes = ser.end[self._lo:hi], ser.c

    def _add(self, ts: np.ndarray, c: np.ndarray, ii: np.ndarray) -> tuple[int, int]:
        """Rows for bar `ii` of contract `c` as seen at `ts`: each column as from_trade_arrays fills it for a print."""
        tp, n = self.tape, ii.size
        end = tp.open_t + tp.end[ii].astype(np.int64)
        last = tp.px[ii]
        ui = self._lo + self._ends.searchsorted(end, side="right") - 1
        under = np.where(ui >= 0, self._closes[np.maximum(ui, 0)], np.nan)
        nan, none = np.full(n, np.nan), np.full(n, -1, np.int64)
        yes = np.ones(n, bool)
        new = {"ts": ts, "exp": tp.exp[c], "strike": tp.strike[c], "is_call": tp.is_call[c], "key": tp.key[c], "trade_based": yes, "bid": last, "ask": last, "bid_size": none, "ask_size": none,
               "volume": tp.cum[ii].astype(np.int64), "oi": none, "quote_ts": end, "print_start": end - TRADE_BAR_SECONDS, "under": under, "mid": (last + last) / 2,
               "_iv": nan, "_delta": nan, "_gamma": nan, "_theta": nan, "_vega": nan, "_filled": ~yes}
        a = self._n
        for k, v in new.items():
            setattr(self, k, np.concatenate((getattr(self, k), v)))
        self._n = a + n
        self._unfilled += n
        return a, a + n

    def rows(self, si: int) -> slice:
        b = self._snaps.get(si)
        if b is None:
            tp = self.tape
            seen = np.add.reduceat(tp.end <= self._off[si], tp.start, dtype=np.int64)  # how many bars of each contract had ended
            c = np.flatnonzero(seen)
            b = self._snaps[si] = self._add(np.full(c.size, self.snap_ts[si], np.int64), c, tp.start[c] + seen[c] - 1)
        return slice(*b)

    def path(self, key: int) -> tuple[int, int] | None:
        """(si, row): the first snapshot at which the contract has printed and its row there; the row of a later snapshot follows it one by one.
        None when it has no print this session, or none by the last tick."""
        got = self._paths.get(key, 0)
        if got == 0:
            tp = self.tape
            c = int(tp.key.searchsorted(key))
            got = None
            if c < tp.key.size and int(tp.key[c]) == key:
                a, b = int(tp.start[c]), int(tp.stop[c])
                j = tp.end[a:b].searchsorted(self._off, side="right") - 1
                f = int(j.searchsorted(0))  # j never falls: the first snapshot with a print
                if f < j.size:
                    m = j.size - f
                    got = (f, self._add(self.snap_ts[f:], np.full(m, c, np.int64), a + j[f:])[0])
            self._paths[key] = got
        return got

    def find(self, si: int, key: int) -> int:
        p = self._paths.get(key, 0)
        if p == 0:
            p = self.path(int(key))
        if p is None or si < p[0]:
            return -1
        return p[1] + si - p[0]


def tape_key(store, d: date, ds, play) -> tuple:
    path = store.dataset_dir(ds) / "data" / f"{d.year}" / f"{d.isoformat()}.parquet"
    return str(path), None if play is None else (tuple(sorted(play[0])), tuple(sorted(set(play[1]))))


def session_tape(store, sym: str, d: date, ds, play):
    """The tape of what Backtester._trade_chain reads for this session (the expirations in play; the whole file when none of them is stored), from
    the cache when the same file was read for the same expirations before. "none" when no file is stored for the session."""
    key = tape_key(store, d, ds, play)
    path = Path(key[0])
    st = TAPES.stamp(path) if type(store) is MarketStore else None  # another kind of store may answer with something else than the file
    got = TAPES.get(key, st)
    if got is not None:
        return got
    bars = None
    if play is not None:
        exact, spans = play
        keep = pl.col("expiration").is_in(sorted(exact)) if exact else pl.lit(False)
        for a_, b_ in spans:
            keep = keep | ((pl.col("expiration") >= a_) & (pl.col("expiration") <= b_))
        bars = store.read_option_bars(sym, d, dataset=ds, columns=COLUMNS, where=keep)
        if bars is not None and bars.is_empty():
            bars = None
    if bars is None:
        bars = store.read_option_bars(sym, d, dataset=ds, columns=COLUMNS)
    if bars is None:
        return "none"
    tape = make_tape(bars, d)
    if tape is not None and TAPES.stamp(path) == st:
        TAPES.put(key, st, tape, tape.nbytes if isinstance(tape, SessionTape) else 200)
    return tape
