"""Point-in-time market data access for the engine.

All accessors take the current decision time `t` (epoch seconds, UTC) and only return
information that was observable at or before `t`:
  * underlying price = close of the last 1-minute bar that *ended* at or before t
  * indicator values = value on the last aggregated bar that ended at or before t
  * daily indicators/features = values as of the previous completed session
  * option chain = the latest stored snapshot with ts <= t
"""
from __future__ import annotations

import copy
import json
import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import numpy as np
import polars as pl

from strata.core import calendar as cal
from strata.core import indicators as ind
from strata.core.pricing import bs_greeks_scalar, bs_greeks_serial, bs_greeks_vec, implied_vol_scalar, implied_vol_serial, implied_vol_vec
from strata.data.derived import constant_maturity_iv
from strata.data.store import MarketStore

EPOCH = date(1970, 1, 1)
# a chain built from one-minute trade bars knows each print only to its minute: `quote_ts` is the END of the bar, and the trade
# whose close prices the row may have printed anywhere in the 60 s before it. An age limit ("a trade at most 300 s old") is
# applied to the bar's START, the oldest the print can be (V13 fix 2: the bar end let 301-360 s old trades through)
TRADE_BAR_SECONDS = 60


def day_num(d: date) -> int:
    return (d - EPOCH).days


def from_day_num(n: int) -> date:
    return EPOCH + timedelta(days=int(n))


def contract_key(exp_days, right_is_call, strike):
    """int64 key ordered like the stored files: expiration, then calls before puts, then strike."""
    return (np.asarray(exp_days, np.int64) * 2 + (1 - np.asarray(right_is_call, np.int64))) * 1_000_000_000 + np.round(np.asarray(strike, float) * 1000).astype(np.int64)


def exp_close_epoch(exp_days: np.ndarray) -> np.ndarray:
    """Epoch seconds of 16:00 ET (or the early close) on each expiration date."""
    out = np.empty(exp_days.shape[0], np.int64)
    cache: dict[int, int] = {}
    for i, e in enumerate(exp_days.tolist()):
        if e not in cache:
            d = from_day_num(e)
            cache[e] = int(cal.session_bounds(d)[1].timestamp())
        out[i] = cache[e]
    return out


class DayChain:
    """All option snapshots of one symbol for one session as sorted numpy arrays."""

    def __init__(self, df: pl.DataFrame, r: float = 0.04):
        df = df.with_columns(
            pl.col("ts").dt.epoch("s").alias("_t"),
            pl.col("expiration").cast(pl.Int32).alias("_e"),
            pl.when(pl.col("quote_ts").is_null()).then(pl.col("ts")).otherwise(pl.col("quote_ts")).dt.epoch("s").alias("_q"),
        )
        is_call = (df["right"] == "C").to_numpy()
        key = contract_key(df["_e"].to_numpy(), is_call, df["strike"].to_numpy())
        t_raw = df["_t"].to_numpy()
        dt, dk = np.diff(t_raw), np.diff(key)
        if np.all((dt > 0) | ((dt == 0) & (dk > 0))):
            order = np.arange(len(key))  # files are written pre-sorted; skip the sort
        else:
            order = np.lexsort((key, t_raw))
        g = lambda c, dt=float: np.nan_to_num(df[c].to_numpy().astype(dt), nan=np.nan)[order] if c in df.columns else None
        self.ts = df["_t"].to_numpy()[order].astype(np.int64)
        self.exp = df["_e"].to_numpy()[order].astype(np.int64)
        self.strike = df["strike"].to_numpy()[order].astype(float)
        self.is_call = is_call[order]
        self.key = key[order]
        self.bid = g("bid")
        self.ask = g("ask")
        last = df["last"].to_numpy().astype(float)[order] if "last" in df.columns else np.full(len(order), np.nan)
        # rows with a trade print but no quote: priced at the print, flagged trade-based.
        # A bid/ask spread is never invented for them.
        self.trade_based = (~np.isfinite(self.bid) | ~np.isfinite(self.ask)) & np.isfinite(last)
        if self.trade_based.any():
            self.bid = np.where(self.trade_based, last, self.bid)
            self.ask = np.where(self.trade_based, last, self.ask)
        self.bid_size = df["bid_size"].fill_null(-1).to_numpy()[order].astype(np.int64)
        self.ask_size = df["ask_size"].fill_null(-1).to_numpy()[order].astype(np.int64)
        self.volume = df["volume"].fill_null(-1).to_numpy()[order].astype(np.int64)
        self.oi = df["open_interest"].fill_null(-1).to_numpy()[order].astype(np.int64)
        self.quote_ts = df["_q"].to_numpy()[order].astype(np.int64)
        # the oldest moment the price can be from: the quote time for a quote, the start of the bar for a trade print
        self.print_start = self.quote_ts - np.where(self.trade_based, TRADE_BAR_SECONDS, 0)
        self.under = df["underlying_price"].to_numpy()[order].astype(float) if "underlying_price" in df.columns else np.full(len(order), np.nan)
        self.mid = (self.bid + self.ask) / 2
        # implied volatility and greeks: what the provider gave, and for the rest a column that works itself out for the rows
        # that are read (see _LazyGreek). A chain built from trade bars has none of them and several hundred thousand rows a
        # session; a run reads a few hundred.
        self._iv = df["iv"].to_numpy()[order].astype(float)
        self._delta = df["delta"].to_numpy()[order].astype(float)
        self._gamma = df["gamma"].to_numpy()[order].astype(float)
        self._theta = df["theta"].to_numpy()[order].astype(float)
        self._vega = df["vega"].to_numpy()[order].astype(float)
        self.r = r
        self.kind = "quotes"  # "trades" when built from trade bars (set by the engine)
        self.contract_stats: dict = {}  # trade bars: per-contract session statistics (reporting only)
        self.multipliers: dict = {}  # contract key -> multiplier from the provider's contract definition
        self.snap_ts, self.snap_start = np.unique(self.ts, return_index=True)
        self.snap_end = np.r_[self.snap_start[1:], len(self.ts)]
        # the same bounds as plain ints: `find` runs for every open leg at every minute, and reading a numpy scalar and converting
        # it costs more than the search itself (V13 performance; the values are identical)
        self._ss, self._se = self.snap_start.tolist(), self.snap_end.tolist()
        self.greeks_computed = False
        # rows whose implied volatility and delta the provider supplied need nothing; the others are worked out when read
        self._filled = np.isfinite(self._iv) & np.isfinite(self._delta)
        self._unfilled = int(self._filled.size - self._filled.sum())  # rows still to work out: read on every access, so it is a count and not a scan
        self._exp_close: dict[int, int] = {}

    @classmethod
    def from_trade_arrays(cls, a: dict, r: float = 0.04) -> "DayChain":
        """The chain __init__ builds from expand_trade_bars' data frame, built from its arrays (`_expand_trade_core`) without the
        data frame: trade-bar rows carry a print and nothing else (no bid/ask, sizes, open interest or provider greeks), so each of
        those columns is what __init__ reads from the frame's null column. V13 performance: the frame's construction and its
        conversion back to arrays were ~40% of a chain's build. tests/test_v13_perf_identity.py holds the two equal."""
        self = cls.__new__(cls)
        t_raw = np.asarray(a["ts"], np.int64)
        e = np.asarray(a["expiration"])
        strike_raw = np.asarray(a["strike"])
        # `_trade_chain_arrays` gives the calls as booleans (one comparison a contract); `_expand_trade_core` gives the letters
        is_call = np.asarray(a["is_call"], bool) if "is_call" in a else np.asarray(a["right"] == "C", bool)
        key = contract_key(e, is_call, strike_raw)
        dt, dk = np.diff(t_raw), np.diff(key)
        if np.all((dt > 0) | ((dt == 0) & (dk > 0))):
            order = slice(None)  # already in the chain's order: every row is taken as it is (the same values as indexing by 0..n-1)
        else:
            order = np.lexsort((key, t_raw))
        n = len(key)
        self.ts = t_raw[order].astype(np.int64)
        self.exp = e[order].astype(np.int64)
        self.strike = strike_raw[order].astype(float)
        self.is_call = is_call[order]
        self.key = key[order]
        nan = np.full(n, np.nan)
        last = np.asarray(a["last"]).astype(float)[order]
        self.trade_based = (~np.isfinite(nan) | ~np.isfinite(nan)) & np.isfinite(last)
        self.bid, self.ask = nan, nan.copy()
        if self.trade_based.any():
            self.bid = np.where(self.trade_based, last, self.bid)
            self.ask = np.where(self.trade_based, last, self.ask)
        self.bid_size = np.full(n, -1, np.int64)
        self.ask_size = np.full(n, -1, np.int64)
        self.volume = np.asarray(a["volume"])[order].astype(np.int64)
        self.oi = np.full(n, -1, np.int64)
        self.quote_ts = np.asarray(a["quote_ts"], np.int64)[order].astype(np.int64)
        self.print_start = self.quote_ts - np.where(self.trade_based, TRADE_BAR_SECONDS, 0)
        self.under = np.asarray(a["underlying_price"])[order].astype(float)
        self.mid = (self.bid + self.ask) / 2
        self._iv, self._delta, self._gamma, self._theta, self._vega = (np.full(n, np.nan) for _ in range(5))
        self.r = r
        self.kind = "quotes"
        self.contract_stats = {}
        self.multipliers = {}
        # np.unique(ts, return_index=True) of a column that is in time order: the first row of each run of equal times
        self.snap_start = np.flatnonzero(np.r_[True, self.ts[1:] != self.ts[:-1]]) if n else np.zeros(0, np.intp)
        self.snap_ts = self.ts[self.snap_start]
        self.snap_end = np.r_[self.snap_start[1:], len(self.ts)]
        self._ss, self._se = self.snap_start.tolist(), self.snap_end.tolist()
        self.greeks_computed = False
        self._filled = np.isfinite(self._iv) & np.isfinite(self._delta)
        self._unfilled = int(self._filled.size - self._filled.sum())
        self._exp_close = {}
        return self

    _COLUMNS = ("ts", "exp", "strike", "is_call", "key", "bid", "ask", "trade_based", "bid_size", "ask_size", "volume", "oi", "quote_ts", "print_start",
                "under", "mid", "_iv", "_delta", "_gamma", "_theta", "_vega", "_filled")

    def known_at(self, t: int, keys: np.ndarray, asked: np.ndarray) -> tuple["DayChain | None", int]:
        """(the chain as it was known at `t`, its latest snapshot). `keys` are the contracts the store holds for the session and
        `asked` the second each was first asked for (0: by the session's open, or not recorded; store.INDEX_SCHEMA `asked_ts`).

        Trade bars are downloaded selectively, and a signal later in the day asks for the strikes around ITS price. Those rows are in
        the store when an earlier entry of the same day is worked out, but nobody could have known then where the price would go. An
        entry is therefore offered the contracts that had been asked for by its own minute and no others, exactly as if the later
        ones were not stored: (None, -1) when none of the session was known yet (V14, defect A1)."""
        si = self.snapshot_at(t)
        late = asked > t
        if not late.any():
            return self, si
        if late.all():
            return None, -1
        if si < 0:
            return self, si
        s = self.rows(si)
        rows = s.start + np.flatnonzero(~np.isin(self.key[s], keys[late]))
        return (self._snapshot_part(si, rows), 0) if rows.size else (self, -1)

    def _snapshot_part(self, si: int, rows: np.ndarray) -> "DayChain":
        """A chain that holds only `rows` of snapshot `si`, as its one snapshot (number 0)."""
        out = DayChain.__new__(DayChain)
        for c in self._COLUMNS:
            setattr(out, c, getattr(self, c)[rows])
        out.r, out.kind, out.contract_stats, out.multipliers = self.r, self.kind, self.contract_stats, self.multipliers
        if hasattr(self, "complete"):
            out.complete = self.complete
        n = int(rows.size)
        out.snap_ts, out.snap_start, out.snap_end = self.snap_ts[si:si + 1], np.zeros(1, np.intp), np.array([n], np.intp)
        out._ss, out._se = [0], [n]
        out.greeks_computed = False
        out._unfilled = int(n - out._filled.sum())
        out._exp_close = {}
        return out

    # The lazy columns are made on each read and never stored on the chain: stored, each pointed back at the chain that held it,
    # and a chain in such a cycle (several hundred MB of arrays for a session of trade bars) was not freed when the engine moved
    # to the next session but only when Python's cycle collector next ran. A run over a few hundred sessions held several GB.
    @property
    def iv(self) -> "_LazyGreek":
        return _LazyGreek(self, "_iv")

    @property
    def delta(self) -> "_LazyGreek":
        return _LazyGreek(self, "_delta")

    @property
    def gamma(self) -> "_LazyGreek":
        return _LazyGreek(self, "_gamma")

    @property
    def theta(self) -> "_LazyGreek":
        return _LazyGreek(self, "_theta")

    @property
    def vega(self) -> "_LazyGreek":
        return _LazyGreek(self, "_vega")

    def _fill_missing_greeks(self, rows=None):
        """Compute IV/Greeks from observed mid quotes where the provider omitted them, for `rows` (all rows when None).
        Row by row the result is what computing the whole chain at once gave: each row depends on nothing but itself."""
        rows = np.flatnonzero(~self._filled) if rows is None else rows[~self._filled[rows]]
        if rows.size == 0:
            return
        self.greeks_computed = True
        iv, dl = self._iv[rows], self._delta[rows]
        need_iv, need_g = ~np.isfinite(iv), ~np.isfinite(dl)
        T = np.maximum((exp_close_epoch(self.exp[rows]) - self.ts[rows]) / (365 * 86400.0), 0.0)
        S, K, call = self.under[rows], self.strike[rows], self.is_call[rows]
        small = rows.size < 512  # a few rows: the serial kernels (identical arithmetic, no thread start-up)
        if need_iv.any():
            iv = np.where(need_iv, (implied_vol_serial if small else implied_vol_vec)(self.mid[rows], S, K, T, self.r, 0.0, call), iv)
            self._iv[rows] = iv
        if need_g.any():
            sig = np.where(np.isfinite(iv), iv, 0.0)
            G = (bs_greeks_serial if small else bs_greeks_vec)(S, K, T, self.r, 0.0, sig, call)
            self._delta[rows] = np.where(need_g, G[:, 1], dl)
            for name, col in (("_gamma", 2), ("_theta", 3), ("_vega", 4)):
                cur = getattr(self, name)[rows]
                getattr(self, name)[rows] = np.where(~np.isfinite(cur), G[:, col], cur)
        self._filled[rows] = True
        self._unfilled = int(self._filled.size - self._filled.sum()) if rows.size > 64 else self._unfilled - int(np.unique(rows).size)

    def _fill_row(self, i: int) -> None:
        """One row, with the scalar kernels the array kernels call for each row: the same arithmetic, without building the
        arrays. An open position reads its own row at every tick of the session, so this is the path that is taken most."""
        e = int(self.exp[i])
        close = self._exp_close.get(e)
        if close is None:
            close = self._exp_close[e] = int(exp_close_epoch(self.exp[i:i + 1])[0])
        T = max((close - int(self.ts[i])) / (365 * 86400.0), 0.0)
        S, K, call = float(self.under[i]), float(self.strike[i]), bool(self.is_call[i])
        iv = float(self._iv[i])
        if not math.isfinite(iv):
            iv = float(implied_vol_scalar(float(self.mid[i]), S, K, T, self.r, 0.0, call))
            self._iv[i] = iv
        if not math.isfinite(self._delta[i]):
            _p, dl, g, th, v = bs_greeks_scalar(S, K, T, self.r, 0.0, iv if math.isfinite(iv) else 0.0, call)
            self._delta[i] = dl
            for name, val in (("_gamma", g), ("_theta", th), ("_vega", v)):
                col = getattr(self, name)
                if not math.isfinite(col[i]):
                    col[i] = val
        self.greeks_computed = True
        self._filled[i] = True
        self._unfilled -= 1

    def snapshot_at(self, t: int) -> int:
        """Index of the latest snapshot with ts <= t, or -1."""
        return int(self.snap_ts.searchsorted(t, side="right")) - 1

    def rows(self, si: int) -> slice:
        return slice(int(self.snap_start[si]), int(self.snap_end[si]))

    def find(self, si: int, key: int) -> int:
        a, b = self._ss[si], self._se[si]
        j = int(self.key[a:b].searchsorted(key))
        if j < b - a and self.key[a + j] == key:
            return a + j
        return -1

    def row_dict(self, i: int) -> dict:
        return {
            "expiration": from_day_num(self.exp[i]).isoformat(), "strike": float(self.strike[i]), "right": "C" if self.is_call[i] else "P",
            "bid": float(self.bid[i]), "ask": float(self.ask[i]), "mid": float(self.mid[i]), "iv": _f(self.iv[i]), "delta": _f(self.delta[i]),
            "gamma": _f(self.gamma[i]), "theta": _f(self.theta[i]), "vega": _f(self.vega[i]), "volume": int(self.volume[i]),
            "open_interest": int(self.oi[i]), "bid_size": int(self.bid_size[i]), "ask_size": int(self.ask_size[i]),
            "quote_age": int(self.ts[i] - self.quote_ts[i]),
        }


class _LazyGreek:
    """One of a chain's implied-volatility or greek columns. Reading rows from it first works out the rows that were not
    supplied, so nothing else in the engine has to know which rows have been computed: `ch.delta[idx]` is always complete."""
    __slots__ = ("ch", "name")

    def __init__(self, ch: "DayChain", name: str):
        self.ch, self.name = ch, name

    def __getitem__(self, idx):
        ch = self.ch
        if ch._unfilled:
            if isinstance(idx, (int, np.integer)):
                if not ch._filled[idx]:
                    ch._fill_row(int(idx))
            else:
                if isinstance(idx, slice):
                    rows = np.arange(*idx.indices(ch._filled.size))
                else:
                    rows = np.atleast_1d(np.asarray(idx))
                    if rows.dtype == bool:
                        rows = np.flatnonzero(rows)
                ch._fill_missing_greeks(rows.astype(np.int64))
        return getattr(ch, self.name)[idx]

    def __array__(self, dtype=None, copy=None):  # the whole column was asked for
        if self.ch._unfilled:
            self.ch._fill_missing_greeks()
        a = getattr(self.ch, self.name)
        return a.astype(dtype) if dtype is not None else a

    def __len__(self) -> int:
        return int(self.ch._filled.size)


def _f(x) -> float | None:
    x = float(x)
    return x if math.isfinite(x) else None


def expand_trade_bars(bars: pl.DataFrame, ticks: list[int], ser: "UnderlyingSeries", d: date) -> tuple[pl.DataFrame, dict]:
    """Per-contract option TRADE bars -> the chain as it could be observed at each engine tick.

    At tick T a contract appears only if it has printed today in a bar that ENDED at or
    before T, and it is priced at that bar's close; `quote_ts` is the end of that bar, so the
    age of the print is known to its minute (from `t - quote_ts` to 60 s more) and stale prints are refused by the bar's
    start (DayChain.print_start). Nothing is carried
    over from earlier sessions, no bid/ask is created (rows carry `last` only) and a
    contract that has not traded yet does not exist in the chain. The underlying price
    attached to each row is the one at the print, not at the tick.

    Returns the snapshot frame and per-contract statistics for the whole session (used for
    reporting only, never for decisions)."""
    cols, stats = _expand_trade_core(bars, ticks, ser, d)
    if cols is None:
        return pl.DataFrame(), stats
    df = pl.DataFrame({
        "ts": pl.from_epoch(pl.Series(cols["ts"]), time_unit="s").dt.replace_time_zone("UTC").cast(pl.Datetime("us", "UTC")),
        "expiration": pl.Series(cols["expiration"]).cast(pl.Date),
        "strike": cols["strike"],
        "right": cols["right"],
        "last": cols["last"],
        "volume": cols["volume"],
        "underlying_price": cols["underlying_price"],
        "quote_ts": pl.from_epoch(pl.Series(cols["quote_ts"]), time_unit="s").dt.replace_time_zone("UTC").cast(pl.Datetime("us", "UTC")),
    })
    null = lambda t: pl.lit(None, dtype=t)
    df = df.with_columns(null(pl.Float64).alias("bid"), null(pl.Float64).alias("ask"), null(pl.Int32).alias("bid_size"), null(pl.Int32).alias("ask_size"), null(pl.Int64).alias("open_interest"),
                         null(pl.Float32).alias("iv"), null(pl.Float32).alias("delta"), null(pl.Float32).alias("gamma"), null(pl.Float32).alias("theta"), null(pl.Float32).alias("vega"))
    return df, stats


def _expand_trade_core(bars: pl.DataFrame, ticks: list[int], ser: "UnderlyingSeries", d: date) -> tuple[dict | None, dict]:
    """expand_trade_bars' calculation: the snapshot rows as numpy arrays (None when there are none) and the per-contract statistics.
    The engine builds its chain from these arrays directly (DayChain.from_trade_arrays); expand_trade_bars makes the data frame."""
    if bars is None or bars.is_empty() or not ticks:
        return None, {}
    T = np.asarray(sorted(ticks), np.int64)
    open_dt, close_dt = cal.session_bounds(d)
    open_t, close_t = int(open_dt.timestamp()), int(close_dt.timestamp())
    # only bars that START inside the regular session: a bar stamped at or after the close (options trade until 16:15) would
    # otherwise be clamped to end AT the close and priced there with an age of 0 s, a print made after the decision (V13 fix);
    # one stamped before the open is not a print of the session either. The present store holds neither.
    t0 = bars["ts"].dt.epoch("s")
    b = bars.filter((t0 >= open_t) & (t0 < close_t)).sort(["occ", "ts"])
    if b.is_empty():
        return None, {}
    # every column once, as arrays in (contract, time) order: the per-contract work below is then a handful of array
    # operations for the whole session instead of a data-frame slice per contract (measured on SPY: 0.21 s -> 0.02 s a session)
    occ = b["occ"].to_numpy()
    end = np.minimum(b["ts"].dt.epoch("s").to_numpy().astype(np.int64) + 60, close_t)
    px = b["close"].to_numpy().astype(float)
    vol = b["volume"].fill_null(0).to_numpy().astype(np.int64)
    e_all = b["expiration"].cast(pl.Int32).to_numpy().astype(np.int32)
    k_all = b["strike"].to_numpy().astype(float)
    r_all = b["right"].to_numpy()
    n = end.size
    start = np.flatnonzero(np.r_[True, occ[1:] != occ[:-1]])  # first row of each contract
    stop = np.r_[start[1:], n]
    C, nt = start.size, T.size
    # the last bar of contract c that ended at or before tick t: one search over (contract, end) keys
    BIG = np.int64(1) << 40
    cid = np.repeat(np.arange(C, dtype=np.int64), stop - start)
    idx = np.searchsorted(cid * BIG + end, (np.arange(C, dtype=np.int64)[:, None] * BIG + T[None, :]).ravel(), side="right").reshape(C, nt) - 1
    ok = idx >= start[:, None]  # a row of an earlier contract means this one has not printed yet
    cum_all = np.cumsum(vol)
    base = np.r_[0, cum_all][start]  # volume before the contract's first row
    ci, ti = np.nonzero(ok)  # contract-major, ticks in order: the order the per-contract loop produced
    ii = idx[ci, ti]
    ui = np.searchsorted(ser.end, end[ii], side="right") - 1
    und = np.where(ui >= 0, ser.c[np.maximum(ui, 0)], np.nan)
    cols = {"ts": [T[ti]], "expiration": [e_all[start][ci]], "strike": [k_all[start][ci]], "right": [r_all[start][ci]], "last": [px[ii]], "volume": [cum_all[ii] - base[ci]], "underlying_price": [und], "quote_ts": [end[ii]]}
    if ci.size == 0:
        cols = {k: [] for k in cols}
    keys = contract_key(e_all[start], r_all[start] == "C", k_all[start])
    tot = cum_all[stop - 1] - base
    stats: dict[int, dict] = {int(keys[j]): {"occ": occ[start[j]], "bars": int(stop[j] - start[j]), "volume": int(tot[j]), "first_print": int(end[start[j]]), "last_print": int(end[stop[j] - 1])} for j in range(C)}
    if not cols["ts"]:
        return None, stats
    return {k: np.concatenate(v) for k, v in cols.items()}, stats


def _trade_chain_arrays(bars: pl.DataFrame, ticks: list[int], ser: "UnderlyingSeries", d: date) -> tuple[dict | None, dict] | None:
    """What `_expand_trade_core` gives, for DayChain.from_trade_arrays alone, without sorting the session's rows by their contract
    symbols and without the lexical sort of the expanded rows: the rows are grouped by the contract's numbers (expiration, right,
    strike: `contract_key`) and the snapshot rows come out in the chain's own order (time, then key). V13 performance: the two
    sorts were about half of a session's chain build.

    The rows of the result are the rows of `_expand_trade_core`, each with the same values; only their order differs, and
    from_trade_arrays puts either into the same order (time, then key: no two rows share both here). The statistics are the same
    dict, contracts in the order of their symbols. Returns None, and the caller takes `_expand_trade_core`, for any file this
    reading cannot be shown to treat the same: a missing time, symbol, expiration, strike or right; two bars of one contract at
    one time; a symbol that is not one contract's numbers or numbers that are not one symbol's."""
    if bars is None or bars.is_empty() or not ticks:
        return None, {}
    T = np.asarray(sorted(ticks), np.int64)
    open_dt, close_dt = cal.session_bounds(d)
    open_t, close_t = int(open_dt.timestamp()), int(close_dt.timestamp())
    t0 = bars["ts"].dt.epoch("s")
    inside = (t0 >= open_t) & (t0 < close_t)  # as _expand_trade_core: only bars that start inside the regular session
    b = bars if inside.all(ignore_nulls=False) is True else bars.filter(inside)
    if b.is_empty():
        return None, {}
    if any(b[c].null_count() for c in ("ts", "occ", "expiration", "strike", "right")):
        return None
    t_exact = b["ts"].to_physical().to_numpy()  # the stored time in its own unit: what the sort by ["occ", "ts"] compares
    e_raw = b["expiration"].cast(pl.Int32).to_numpy().astype(np.int32)
    k_raw = b["strike"].to_numpy().astype(float)
    c_raw = (b["right"] == "C").to_numpy()
    key_raw = contract_key(e_raw, c_raw, k_raw)
    # contract by contract, each in time order. A file is stored in time order, and then keeping the rows of a contract as they
    # come is that order; any other file is sorted by both
    perm = np.argsort(key_raw, kind="stable") if np.all(t_exact[1:] >= t_exact[:-1]) else np.lexsort((t_exact, key_raw))
    key_s, t_s = key_raw[perm], t_exact[perm]
    same = key_s[1:] == key_s[:-1]
    if np.any(same & (t_s[1:] == t_s[:-1])):
        return None  # which of two bars at one time comes last is the other sort's to say
    n = key_s.size
    start = np.flatnonzero(np.r_[True, ~same])  # first row of each contract
    stop = np.r_[start[1:], n]
    C, nt = start.size, T.size
    occ_s = b["occ"].gather(perm)
    if not np.array_equal(np.flatnonzero((occ_s.slice(1) != occ_s.slice(0, n - 1)).to_numpy()) + 1, start[1:]):
        return None  # the symbols do not change exactly where the numbers do
    occ_c = occ_s.gather(start).to_list()
    if len(set(occ_c)) != C:
        return None  # one symbol under two sets of numbers
    end = np.minimum(b["ts"].dt.epoch("s").to_numpy().astype(np.int64)[perm] + 60, close_t)
    px = b["close"].to_numpy().astype(float)[perm]
    vol = b["volume"].fill_null(0).to_numpy().astype(np.int64)[perm]
    # the last bar of contract c that ended at or before tick t (what _expand_trade_core finds with one search over (contract,
    # end) keys): a bar is first seen at the first tick at or after its end, so the number of the contract's bars seen by tick t
    # is a running count over the ticks, and the last one seen is the contract's first row plus that count less one
    cid = np.repeat(np.arange(C, dtype=np.int64), stop - start)
    seen_at = np.searchsorted(T, end, side="left")  # nt for a bar that ends after the last tick: counted nowhere
    seen = np.cumsum(np.bincount(seen_at * C + cid, minlength=(nt + 1) * C)[:nt * C].reshape(nt, C), axis=0)  # [tick, contract]
    cum_all = np.cumsum(vol)
    base = np.r_[0, cum_all][start]  # volume before the contract's first row
    ti, ci = np.nonzero(seen)  # tick by tick, the contracts of a tick in key order: the chain's order (a contract not yet printed is not there)
    ii = start[ci] + seen[ti, ci] - 1
    # the underlying at each print: the last underlying bar that ended at or before the option bar's end. Searched once a bar, in
    # the stretch of the series the session's bar ends fall in (every bar before it ended earlier, every bar after it later)
    lo, hi = (int(x) for x in np.searchsorted(ser.end, [end.min(), end.max()], side="right"))
    lo = max(lo - 1, 0)
    ui_bar = lo + np.searchsorted(ser.end[lo:hi], end, side="right") - 1
    und = np.where(ui_bar >= 0, ser.c[np.maximum(ui_bar, 0)], np.nan)[ii]
    keys = key_s[start]
    tot = cum_all[stop - 1] - base
    stats: dict[int, dict] = {int(keys[j]): {"occ": occ_c[j], "bars": int(stop[j] - start[j]), "volume": int(tot[j]), "first_print": int(end[start[j]]), "last_print": int(end[stop[j] - 1])}
                              for j in sorted(range(C), key=occ_c.__getitem__)}  # in the order of the symbols, as the sort by symbol gave them
    if ci.size == 0:
        return None, stats
    first = perm[start]  # each contract's first bar: where _expand_trade_core reads its expiration, strike and right
    return {"ts": T[ti], "expiration": e_raw[first][ci], "strike": k_raw[first][ci], "is_call": c_raw[first][ci], "last": px[ii], "volume": cum_all[ii] - base[ci],
            "underlying_price": und, "quote_ts": end[ii]}, stats


def cent_close(x):
    """A close stored as float32 snapped to the cent it stands for (218.00999450683594 -> 218.01): only a value within float32's
    rounding of a cent (2e-7 of the price, three times its resolution) is moved. A close that really has fractions of a cent (an
    adjusted or a synthetic series) is a price of its own and is kept as it is: V13 fix 6, the rounding of every close by fix 2
    moved such closes by up to half a cent, and the study engine no longer agreed with the session features that read them
    unrounded (tests/test_v4_research.py). Works on a number or an array; plan/audit.py applies the same rule independently."""
    a = np.asarray(x, dtype=float)
    c = np.round(a, 2)
    out = np.where(np.abs(a - c) <= np.abs(a) * 2e-7 + 1e-12, c, a)
    return float(out) if out.ndim == 0 else out


SCALE_BAND = 0.2  # an official close more than 20% from the last intraday bar means different price scales (an unadjusted split), not a late print
CLOSE_GAP_PCT = 0.25  # a gap larger than this between the last intraday bar and the official close is reported as a data-quality finding


class UnderlyingSeries:
    """Price bars for the whole run (+warmup) with point-in-time lookups.

    Bars may have mixed resolution (the finest stored per session: 1m ... 60m, or a single
    daily bar). Every bar carries its own end time; a bar is only visible once t >= end.
    """

    def __init__(self, df: pl.DataFrame, bar_seconds: int = 60, official: pl.DataFrame | None = None):
        df = df.sort("ts").with_columns(
            pl.col("ts").dt.epoch("s").alias("_t"),
            pl.col("ts").dt.convert_time_zone("America/New_York").dt.date().cast(pl.Int32).alias("_d"),
        )
        self.ts = df["_t"].to_numpy().astype(np.int64)
        self.end = df["end"].dt.epoch("s").to_numpy().astype(np.int64) if "end" in df.columns else self.ts + bar_seconds
        self.o = df["open"].to_numpy().astype(float)
        self.h = df["high"].to_numpy().astype(float)
        self.l = df["low"].to_numpy().astype(float)
        self.c = df["close"].to_numpy().astype(float)
        self.v = df["volume"].fill_null(0).to_numpy().astype(float)
        self.day = df["_d"].to_numpy().astype(np.int64)
        self.volume_artefacts = 0
        self.bar_seconds = bar_seconds
        # nominal resolution of each bar in seconds (86400 marks a daily bar)
        self.res = df["res"].to_numpy().astype(np.int64) if "res" in df.columns else (self.end - self.ts)
        self.days, self.day_start = np.unique(self.day, return_index=True)
        self.day_end = np.r_[self.day_start[1:], len(self.ts)]
        n = len(self.ts)
        if n:
            # a bar that carries the day's running total instead of its own volume gets no weight (in VWAP, in volume sums): its volume is unknown
            # (only on feeds that can produce it: the consolidated tape's own volume is kept as it is, large blocks included)
            from strata.data.quality import artefact_prone, cumulative_volume_artefacts
            prov = df["provider"].to_list() if "provider" in df.columns else None
            fine = np.flatnonzero(self.res[self.day_start] <= 300)
            if fine.size:
                self.v = self.v.copy()
                for k in fine:
                    a, b = int(self.day_start[k]), int(self.day_end[k])
                    if prov is not None and not artefact_prone(prov[a]):
                        continue
                    bad = cumulative_volume_artefacts(self.v[a:b], int(self.res[a]))
                    if bad.any():
                        self.v[a:b][bad] = 0.0
                        self.volume_artefacts += int(bad.sum())
        self.d_o = self.o[self.day_start] if n else np.array([])
        self.d_c = self.c[self.day_end - 1] if n else np.array([])
        self.d_h = np.maximum.reduceat(self.h, self.day_start) if n else np.array([])
        self.d_l = np.minimum.reduceat(self.l, self.day_start) if n else np.array([])
        self.d_v = np.add.reduceat(self.v, self.day_start) if n else np.array([])
        self.d_end = self.end[self.day_end - 1] if n else np.array([], np.int64)
        self.d_open_t = self.ts[self.day_start] if n else np.array([], np.int64)
        # finest bar length (seconds) available in each session
        self.d_res = np.minimum.reduceat(self.res, self.day_start) if n else np.array([], np.int64)
        self.official_closes = 0
        self.close_gaps: list[tuple[int, float, float]] = []  # (day number, close of the last intraday bar, official close) where they differ by more than CLOSE_GAP_PCT
        self.scale_mismatches = 0
        if official is not None and n and not official.is_empty():
            # Session closes come from the daily record (the official closing print) wherever one exists: day-over-day
            # returns, "fell 3% yesterday" and expiration settlement must match the published close. The last intraday
            # bar usually agrees to a few cents, but not always: free intraday feeds can end before the closing auction
            # (SPY, 2025-04-09: last hourly bar 542.84, official close 548.62). The official close wins unless the two are
            # on different price scales (an unadjusted split), which only a large ratio can indicate. Intraday bars are untouched.
            od = official["date"].cast(pl.Int32).to_numpy().astype(np.int64)
            # official closes are cent prices, but the daily file stores them as float32 (IWM 2025-07-01 is 218.00999450683594):
            # snapped to the cent here, or a $0.01 settlement against X.01 comes out below the cent and is paid as worthless
            oc = cent_close(official["close"].to_numpy().astype(float))
            idx = np.searchsorted(od, self.days)
            ok = (idx < len(od)) & (self.d_res < 86400)
            ok[ok] &= od[idx[ok]] == self.days[ok]
            ok[ok] &= np.isfinite(oc[idx[ok]])
            ratio = np.ones(len(self.days))
            ratio[ok] = oc[idx[ok]] / self.d_c[ok]
            same_scale = np.abs(ratio - 1) < SCALE_BAND
            self.scale_mismatches = int((ok & ~same_scale).sum())
            ok &= same_scale
            for i in np.flatnonzero(ok & (np.abs(ratio - 1) * 100 > CLOSE_GAP_PCT)):
                self.close_gaps.append((int(self.days[i]), float(self.d_c[i]), float(oc[idx[i]])))
            self.d_c = self.d_c.copy()
            self.d_c[ok] = oc[idx[ok]]
            # the official close is a print of the session: its range cannot exclude it
            self.d_h = np.where(ok, np.maximum(self.d_h, self.d_c), self.d_h)
            self.d_l = np.where(ok, np.minimum(self.d_l, self.d_c), self.d_l)
            self.official_closes = int(ok.sum())
        self._tf_cache: dict = {}
        self._ind_cache: dict = {}
        self._ind_days: dict = {}
        self._memo: dict = {}

    def empty(self) -> bool:
        return len(self.ts) == 0

    def rescale(self, k: float) -> None:
        """Re-express all prices in different share terms (used across stock splits so
        history stays continuous while today's prices match as-traded option strikes)."""
        if abs(k - 1.0) < 1e-12:
            return
        for name in ("o", "h", "l", "c", "d_o", "d_h", "d_l", "d_c"):
            setattr(self, name, getattr(self, name) * k)
        self.d_c = cent_close(self.d_c)  # a close was a price in cents in the shares of its day: a settlement against it is exact
        self._tf_cache.clear()
        self._ind_cache.clear()
        self._memo.clear()

    def in_other_shares(self, k: float) -> "UnderlyingSeries":
        """`rescale` as a series of its own: this one stays as it is, for another run may be reading it (engine.SERIES)."""
        out = copy.copy(self)
        out._tf_cache, out._ind_cache, out._ind_days, out._memo = {}, {}, {}, {}
        out.rescale(k)
        return out

    # ----- index helpers
    def day_index(self, d: date) -> int:
        # asked several times at every minute of a run (each price lookup): remembered per date. The sessions never change after
        # the series is built; the memo is tied to the array it was computed from all the same (V13 performance)
        m = self.__dict__.get("_di")
        if m is None or m[0] is not self.days:
            m = self._di = (self.days, {})
        i = m[1].get(d)
        if i is None:
            n = day_num(d)
            i = int(self.days.searchsorted(n))
            i = m[1][d] = i if i < len(self.days) and self.days[i] == n else -1
        return i

    def prev_day_index(self, d: date) -> int:
        """Index of the last session strictly before d."""
        return int(np.searchsorted(self.days, day_num(d))) - 1

    def completed_day(self, t: int) -> int:
        """Index of the last session whose final bar has ended by t."""
        return int(np.searchsorted(self.d_end, t, side="right")) - 1

    def resolution(self, d: date) -> int:
        di = self.day_index(d)
        return int(self.d_res[di]) if di >= 0 else 0

    def last_bar(self, t: int) -> int:
        return int(self.end.searchsorted(t, side="right")) - 1

    def price_at(self, t: int, d: date | None = None) -> float:
        # the same (t, d) is asked several times at each minute (marks, exits, the entry rule): the last answer is kept, tied to the
        # price arrays it was read from (`rescale` replaces them) (V13 performance)
        m = self.__dict__.get("_pa")
        if m is not None and m[0] == t and m[1] == d and m[2] is self.c and m[3] is self.o:
            return m[4]
        i = self.last_bar(t)
        v = None
        if d is not None:
            di = self.day_index(d)
            if di >= 0:
                s = self.day_start[di]
                if i < s and self.ts[s] <= t:
                    v = float(self.o[s])  # first trade of the session is known at the open
        if v is None:
            v = float(self.c[i]) if i >= 0 else float("nan")
        self._pa = (t, d, self.c, self.o, v)
        return v

    def session_open(self, d: date) -> float:
        di = self.day_index(d)
        return float(self.o[self.day_start[di]]) if di >= 0 else float("nan")

    def session_close(self, d: date) -> float:
        """The session's closing price: the official close where a daily record exists (settlement uses this), else the last bar's close."""
        di = self.day_index(d)
        return float(self.d_c[di]) if di >= 0 else float("nan")

    def range_between(self, t0: int, t1: int) -> tuple[float, float]:
        """High/low of bars that completed in (t0, t1]."""
        a = int(np.searchsorted(self.end, t0, side="right"))
        b = int(np.searchsorted(self.end, t1, side="right"))
        if b <= a:
            return float("nan"), float("nan")
        return float(self.h[a:b].max()), float(self.l[a:b].min())

    def today_slice(self, d: date, t: int) -> tuple[int, int]:
        """[start, stop) of today's bars that have completed by t."""
        di = self.day_index(d)
        if di < 0:
            return 0, 0
        s, e = self.day_start[di], self.day_end[di]
        return int(s), int(s + np.searchsorted(self.end[s:e], t, side="right"))

    def session_range_until(self, d: date, t: int, minutes: int | None = None) -> tuple[float, float, bool]:
        """High/low of today's bars that ended by t (optionally only the first `minutes`).
        Returns (high, low, complete) where complete means the window has fully elapsed."""
        di = self.day_index(d)
        if di < 0:
            return float("nan"), float("nan"), False
        s, e = self.day_start[di], self.day_end[di]
        lim = self.ts[s] + minutes * 60 if minutes else None
        b = int(np.searchsorted(self.end[s:e], t if lim is None else min(t, lim), side="right"))
        if b == 0:
            return float("nan"), float("nan"), False
        complete = lim is not None and t >= lim
        return float(self.h[s:s + b].max()), float(self.l[s:s + b].min()), complete

    # ----- aggregated bars + indicators -----
    def _tf(self, minutes: int):
        if minutes in self._tf_cache:
            return self._tf_cache[minutes]
        mins_from_open = (self.ts - self.ts[np.repeat(self.day_start, self.day_end - self.day_start)]) // 60
        bucket = self.day * 10_000 + mins_from_open // max(minutes, 1)
        uniq, start = np.unique(bucket, return_index=True)
        end_idx = np.r_[start[1:], len(self.ts)]
        res = (self.ts[start], self.end[end_idx - 1], self.o[start], np.maximum.reduceat(self.h, start), np.minimum.reduceat(self.l, start),
               self.c[end_idx - 1], np.add.reduceat(self.v, start), self.day[start])
        self._tf_cache[minutes] = res
        return res

    @staticmethod
    def tf_minutes(tf: str) -> int:
        return int(tf[:-1]) * (60 if tf.endswith("h") else 1)

    def indicator(self, name: str, params: dict, tf: str, field: str | None, t: int, d: date, offset: int = 0) -> float:
        key = (name, json.dumps(params or {}, sort_keys=True), tf)
        if key not in self._ind_cache:
            if tf == "1d":
                vals = ind.compute(name, params, self.d_o, self.d_h, self.d_l, self.d_c, self.d_v, np.zeros(len(self.d_c), np.int64))
                self._ind_cache[key] = (self.d_end, vals)
            else:
                ts, end, o, h, l, c, v, dd = self._tf(self.tf_minutes(tf))
                vals = ind.compute(name, params, o, h, l, c, v, dd)
                self._ind_cache[key] = (end, vals)
                self._ind_days[key] = dd
        end, vals = self._ind_cache[key]
        if tf != "1d" and self.resolution(d) > self.tf_minutes(tf) * 60:
            return float("nan")  # the session's bars are coarser than the requested timeframe
        fld = field or next(iter(vals))
        arr = vals[fld]
        i = int(np.searchsorted(end, t, side="right")) - 1 - offset
        if i < 0 or i >= len(arr):
            return float("nan")
        # a session-anchored indicator has no value before the session's first bar has completed: at the opening tick the
        # last completed bar belongs to the PREVIOUS session, and its VWAP is not "today's VWAP so far"
        if name in ind.SESSION_ANCHORED and tf != "1d" and int(self._ind_days[key][i]) != day_num(d):
            return float("nan")
        return float(arr[i])

    def daily_sma(self, d: date, n: int) -> float:
        i = self.prev_day_index(d)
        if i + 1 < n:
            return float("nan")
        return float(self.d_c[i - n + 1:i + 1].mean())


@dataclass
class IvHistory:
    dates: np.ndarray  # day numbers
    iv: np.ndarray

    @classmethod
    def load(cls, store: MarketStore, sym: str, dataset=None) -> "IvHistory":
        df = store.read_iv_history(sym, dataset)
        if df.is_empty():
            return cls(np.array([], np.int64), np.array([]))
        df = df.filter(pl.col("atm_iv_30d").is_not_null())
        return cls(df["date"].cast(pl.Int32).to_numpy().astype(np.int64), df["atm_iv_30d"].to_numpy().astype(float))

    def window(self, d: date, lookback: int = 252) -> np.ndarray:
        i = int(np.searchsorted(self.dates, day_num(d)))  # strictly before d
        return self.iv[max(0, i - lookback):i]


def atm_iv_from_chain(ch: DayChain, si: int, spot: float, target_days: float = 30.0) -> float | None:
    s = ch.rows(si)
    t = ch.snap_ts[si]
    exps = np.unique(ch.exp[s])
    pts = []
    closes = exp_close_epoch(exps)
    for e, ce in zip(exps, closes):
        days = (ce - t) / 86400.0
        if days <= 0.05:
            continue
        m = (ch.exp[s] == e) & np.isfinite(ch.iv[s]) & (ch.bid[s] > 0)
        if not m.any():
            continue
        ks = ch.strike[s][m]
        k = ks[np.argmin(np.abs(ks - spot))]
        sel = m & (ch.strike[s] == k)
        pts.append((days, float(np.nanmean(ch.iv[s][sel]))))
    return constant_maturity_iv(pts, target_days)


class Events:
    def __init__(self, df: pl.DataFrame):
        self.by_date: dict[date, list[dict]] = {}
        for r in df.iter_rows(named=True):
            self.by_date.setdefault(r["date"], []).append(r)

    def on(self, d: date, types: list[str] | None = None) -> list[dict]:
        evs = self.by_date.get(d, [])
        if types:
            evs = [e for e in evs if e["event_type"] in types]
        return evs

    def within(self, d: date, n_sessions: int, types: list[str] | None = None) -> list[dict]:
        out, dd = [], d
        for _ in range(n_sessions + 1):
            out += self.on(dd, types)
            dd = cal.next_trading_day(dd)
        return out
