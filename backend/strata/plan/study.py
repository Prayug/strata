"""The first calculation of a price-history plan (`schema.Study`), whole columns at a time.

The meaning of every part of a plan is fixed by docs/PLAN_CALCULATION.md; this module follows it and nothing else. The
session table of an instrument is one row per session of its daily record; every value and every condition becomes one
array aligned to that table (NaN for "no value", and for a condition 1.0 true, 0.0 false, NaN unknown). A value of
`day` k is the day-0 array shifted by k; a value "looked at from" another session is the same array read at that
session, so `streak`, `rolling` and `on_day` are shifts and run-length / window arithmetic on whole arrays. Minute-bar
values come from segment reductions over the minute frame, which is sorted by (session, minute of day) so that every
window [F, T) of every session is one slice found with `searchsorted`; the frame holds each whole session's official close
as one more observation at its last minute, so a window that ends at the close sees the closing price (section 2).

Tables (rounded, indexed, with the whole-session rule applied) are loaded once per process, store root and symbol, and
cached on the modification times and sizes of the files read. `calculate(plan, store)` returns the dictionary of
section 8; `clear_cache()` empties the cache.
"""
from __future__ import annotations

import json
import threading
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl

from strata.audit.bars import MARKET_WIDE_HALTS
from strata.core import calendar as cal
from strata.data.store import MarketStore
from strata.plan import schema as S

OPEN = 570
NY = S.NY
_NYZ = ZoneInfo(NY)
KEYW = 2048  # bar key = session index * KEYW + minute of day
# A HOLE (section 2) is a stretch of HOLE_MINUTES or more consecutive minutes of [570, C) with no bar on a whole minute
# session, not counting the minutes of a market-wide trading halt (nothing traded then, so no bar is the truth). SPY, QQQ
# and IWM trade every minute; a few minutes in a row without a bar is a gap in the feed (QQQ 2016-02-22 lacks 10:26-11:11),
# and what the price did inside it is not known. One or two missing minutes are left as they are (a minute without a
# trade on a thin early tape). Holes are looked for only on a session that has a bar in at least DENSE_SHARE of its minutes
# (QQQ 2016-02-22, with its hole, still has 340 of 390): on a sparser session (a thin tape, a hand-made fixture) a minute
# without a bar is a minute without a trade, and nothing is unknown.
HOLE_MINUTES = 3
DENSE_SHARE = 0.75
WEEKDAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday")
WEEKDAY_NUM = {"mon": 1, "tue": 2, "wed": 3, "thu": 4, "fri": 5}

_ENTRY_MSG = ('a moment anchored on "entry" belongs to a backtest\'s entry conditions, where the real entry times are put in '
              'first; a study has no entry: write a time of day, "open" or "close" instead')

_CACHE: dict = {}
_LOCK = threading.Lock()


def clear_cache() -> None:
    with _LOCK:
        _CACHE.clear()


# ----------------------------------------------------------------------------- small helpers
def _r4(a):
    return np.round(a, 4)


def _r6(a):
    return np.round(a, 6)


VOLUME_SPAN, VOLUME_FLOOR = 10, 20  # section 3: a daily volume under 1/20 of the median of the 21 sessions around it
BAR_VOLUME_MAX = 1.5  # section 3: bars whose volumes sum to more than 1.5 times the daily volume give no vwap / volume_between


def _sound_volume(vol: np.ndarray) -> np.ndarray:
    """The daily volumes with no value where a row cannot be right (section 3, `volume`): 20 times the volume is below the
    median of the stored volumes of sessions i - 10 .. i + 10 (those that exist and have one, its own included). The
    daily record holds rows like IWM 2019-07-30 with 1,200 shares against about 19.5 million traded."""
    n = len(vol)
    pad = np.concatenate([np.full(VOLUME_SPAN, np.nan), vol, np.full(VOLUME_SPAN, np.nan)])
    win = np.lib.stride_tricks.sliding_window_view(pad, 2 * VOLUME_SPAN + 1)[:n]
    has = ~np.isnan(win).all(axis=1)
    med = np.full(n, np.nan)
    if has.any():
        med[has] = np.nanmedian(win[has], axis=1)
    with np.errstate(invalid="ignore"):
        bad = vol * VOLUME_FLOOR < med
    return np.where(bad, np.nan, vol)


def _shift(a: np.ndarray, k: int) -> np.ndarray:
    """out[i] = a[i + k], NaN where i + k is outside the history."""
    if k == 0:
        return a
    n = len(a)
    out = np.full(n, np.nan)
    if abs(k) >= n:
        return out
    if k > 0:
        out[: n - k] = a[k:]
    else:
        out[-k:] = a[: n + k]
    return out


def _seg(ufunc, arr: np.ndarray, lo: np.ndarray, hi: np.ndarray, ok: np.ndarray) -> np.ndarray:
    """ufunc-reduction of arr over [lo[s], hi[s]) for every session s with ok[s] and a non-empty slice; NaN elsewhere."""
    out = np.full(len(lo), np.nan)
    m = ok & (hi > lo)
    if arr.size == 0 or not m.any():
        return out
    ext = np.append(arr.astype(float), 0.0)
    ind = np.empty(2 * int(m.sum()), dtype=np.int64)
    ind[0::2] = lo[m]
    ind[1::2] = hi[m]
    out[m] = ufunc.reduceat(ext, ind)[0::2]
    return out


def _seg_int(arr: np.ndarray, lo: np.ndarray, hi: np.ndarray, m: np.ndarray) -> np.ndarray:
    """int64 sums of arr over [lo[s], hi[s]) for the sessions s with m[s] (each slice non-empty); exact while nothing
    overflows, which the caller guarantees."""
    ext = np.append(arr.astype(np.int64), np.int64(0))
    ind = np.empty(2 * int(m.sum()), dtype=np.int64)
    ind[0::2] = lo[m]
    ind[1::2] = hi[m]
    return np.add.reduceat(ext, ind)[0::2]


def _round_ratio(num: int, den: int) -> float:
    """num / den (den > 0) in ten-thousandths rounded to the nearest whole number, an exact tie to the even one, / 10000;
    NaN when den is 0."""
    if den == 0:
        return np.nan
    q, r = divmod(num, den)
    if 2 * r > den or (2 * r == den and q % 2 == 1):
        q += 1
    return q / 10000


def _cmp(a, op: str, b):
    """Three-valued comparison on values rounded to 6 decimals."""
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    ra, rb = _r6(a), _r6(b)
    with np.errstate(invalid="ignore"):
        r = {">": ra > rb, ">=": ra >= rb, "<": ra < rb, "<=": ra <= rb, "==": ra == rb, "!=": ra != rb}[op]
    out = r.astype(float)
    out[np.isnan(a) | np.isnan(b)] = np.nan
    return out


def _f(x):
    if x is None:
        return None
    x = float(x)
    return None if np.isnan(x) else x


def _label_num(x: float) -> str:
    s = repr(float(x))
    return s[:-2] if s.endswith(".0") else s


def _hhmm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def _key(node, drop: tuple = ()) -> str:
    d = node.model_dump(by_alias=True, mode="json")
    for k in drop:
        d.pop(k, None)
    return type(node).__name__ + json.dumps(d, sort_keys=True)


# ----------------------------------------------------------------------------- the tables of one instrument
def _files(store: MarketStore, sym: str) -> tuple:
    out = []
    for res in ("1d", "1m"):
        for k in store.datasets(sym, "underlying", res=res):
            d = store.dataset_dir(k) / "data"
            if d.exists():
                for f in sorted(d.glob("*.parquet")):
                    st = f.stat()
                    out.append((str(f), st.st_mtime_ns, st.st_size))
    return tuple(out)


class Tables:
    """The session table and the minute frame of one instrument, rounded and indexed (section 1)."""

    def __init__(self, store: MarketStore, sym: str):
        self.sym = sym
        d = store.read_daily(sym)
        d = d.filter(pl.col("close").is_not_null()).sort("date") if d.height else d
        if not d.height:
            raise ValueError(f"the store holds no daily record for {sym!r}: add its daily history first, or study one of the "
                             "instruments the store lists")
        self.n = n = d.height
        self.dates_pl = d["date"]
        self.dates = d["date"].to_numpy().astype("datetime64[D]")
        self.iso = d["date"].cast(pl.String).to_numpy().astype(object)
        self.d_open, self.d_high, self.d_low, self.d_close = (_r4(d[c].cast(pl.Float64).fill_null(np.nan).to_numpy()) for c in ("open", "high", "low", "close"))
        self.d_vol = _sound_volume(d["volume"].cast(pl.Float64).fill_null(np.nan).to_numpy())
        early = sorted({e for y in d["date"].dt.year().unique().to_list() for e in cal.early_closes(y)})
        self.C = np.where(d["date"].is_in(pl.Series(early, dtype=pl.Date).implode()).to_numpy(), 780, 960).astype(np.int64)
        cal_df = pl.DataFrame({"d": d["date"]}).with_columns(
            wd=pl.col("d").dt.weekday(), mo=pl.col("d").dt.month(), yr=pl.col("d").dt.year(), dom=pl.col("d").dt.day(),
            q=pl.col("d").dt.quarter())
        # the place in the EXCHANGE month (section 3), from the calendar's trading days of the month, not from the stored rows:
        # the last stored session is not the month's last when the month is still in progress, nor the first stored row
        # its month's first. A row whose date is not a trading day of the calendar has no value.
        place: dict = {}
        for y, mth in {(dd.year, dd.month) for dd in self.dates_pl.to_list()}:
            month_days = cal.trading_days(date(y, mth, 1), date(y + mth // 12, mth % 12 + 1, 1) - timedelta(days=1))
            place.update({dd: (k + 1, len(month_days) - k - 1) for k, dd in enumerate(month_days)})
        tdom_left = np.array([place.get(dd, (np.nan, np.nan)) for dd in self.dates_pl.to_list()], dtype=float).reshape(n, 2)
        self.cal = {
            "weekday": cal_df["wd"].to_numpy().astype(float), "month": cal_df["mo"].to_numpy().astype(float),
            "year": cal_df["yr"].to_numpy().astype(float), "day_of_month": cal_df["dom"].to_numpy().astype(float),
            "quarter": cal_df["q"].to_numpy().astype(float), "trading_day_of_month": tdom_left[:, 0],
            "trading_days_left_in_month": tdom_left[:, 1],
        }

        # The minute frame: the OBSERVATIONS of section 2, sorted by (session index, minute of day). Bars with a null price
        # are dropped first, then those outside [570, C); the whole-session test is made on what is left. Every whole
        # session then gets the official close as one more observation at minute C - 1 (`real` False: it has no volume
        # and no place in a VWAP). A window [F, T) reaches minute C - 1 only when T == C, i.e. only when it ends at the
        # close, so this one row gives every window that ends at the close its closing price and no other window sees it.
        # Kept beside a bar of that minute instead of merged into it: the highest high, the lowest low and the first
        # minute at which a level is met come out the same either way.
        cols = ("open", "high", "low", "close")
        schema = {"s": pl.Int64, "mm": pl.Int64, **{c: pl.Float64 for c in cols}, "volume": pl.Float64, "real": pl.Boolean}
        m = store.read_minutes(sym)
        sess = pl.DataFrame({"_d": d["date"], "s": np.arange(n, dtype=np.int64), "C": self.C})
        if m.height:
            ny = pl.col("ts").dt.convert_time_zone(NY)
            m = (m.filter(pl.all_horizontal([pl.col(c).is_not_null() for c in cols]))
                 .with_columns(_d=ny.dt.date(), mm=(ny.dt.hour().cast(pl.Int64) * 60 + ny.dt.minute().cast(pl.Int64)))
                 .join(sess, on="_d", how="inner")
                 .filter((pl.col("mm") >= OPEN) & (pl.col("mm") < pl.col("C"))))
            fl = m.group_by("s").agg(first=pl.col("mm").min(), last=pl.col("mm").max(), C=pl.col("C").first())
            whole_s = np.sort(fl.filter((pl.col("first") <= 585) & (pl.col("last") + 1 >= pl.col("C") - 15))["s"].to_numpy())
            m = (m.filter(pl.col("s").is_in(pl.Series(whole_s).implode()))
                 .select(pl.col("s"), pl.col("mm"), *[pl.col(c).cast(pl.Float64) for c in cols],
                         pl.col("volume").cast(pl.Float64).fill_null(0.0), real=pl.lit(True)))
            closes = pl.DataFrame({"s": whole_s, "mm": self.C[whole_s] - 1, "open": np.full(len(whole_s), np.nan),
                                   "high": self.d_close[whole_s], "low": self.d_close[whole_s], "close": self.d_close[whole_s],
                                   "volume": np.zeros(len(whole_s)), "real": np.zeros(len(whole_s), dtype=bool)}, schema=schema)
            m = pl.concat([m.select(list(schema)).cast(schema), closes]).sort(["s", "mm", "real"], descending=[False, False, True])
        else:
            m = pl.DataFrame(schema=schema)
        self.bs = m["s"].to_numpy().astype(np.int64)
        self.bm = m["mm"].to_numpy().astype(np.int64)
        self.bo, self.bh, self.bl, self.bc = (_r4(m[c].to_numpy().astype(float)) for c in cols)  # numpy's rounding, as section 1 says
        self.bv = m["volume"].to_numpy().astype(float)
        self.real = m["real"].to_numpy().astype(bool)
        self.bkey = self.bs * KEYW + self.bm
        self.holes = self._holes(m)
        idx = np.arange(n, dtype=np.int64)
        self.start = np.searchsorted(self.bs, idx, "left").astype(np.int64)
        self.end = np.searchsorted(self.bs, idx, "right").astype(np.int64)
        self.whole = self.end > self.start
        # section 3: the bars' volumes of a whole session are not used (no vwap, no volume_between) when they sum to more
        # than 1.5 times the daily record's volume: a feed whose minute volumes are several times the real figure (seen on
        # Yahoo's one-minute bars) would otherwise give every VWAP and window volume of the session. Unchecked when the
        # daily volume has no value.
        bar_vol = _seg(np.add, self.bv, self.start, self.end, self.whole)
        with np.errstate(invalid="ignore"):
            self.vol_ok = self.whole & ~(bar_vol > BAR_VOLUME_MAX * self.d_vol)
        nb = len(self.bs)

        first_open = np.full(n, np.nan)
        first_open[self.whole] = self.bo[self.start[self.whole]] if nb else np.nan  # a real bar: the first has m <= 585
        # the observations include the close, so these are the highest bar high / lowest bar low together with the close
        self.s_open = np.where(self.whole, first_open, self.d_open)
        self.s_high = np.where(self.whole, _seg(np.maximum, self.bh, self.start, self.end, self.whole), self.d_high)
        self.s_low = np.where(self.whole, _seg(np.minimum, self.bl, self.start, self.end, self.whole), self.d_low)
        days = d["date"].cast(pl.Int64).to_numpy()  # days since 1970-01-01, a Thursday
        yr, mo = self.cal["year"].astype(np.int64), self.cal["month"].astype(np.int64)
        self.period_id = {"week": (days + 3) // 7, "month": yr * 12 + mo - 1, "quarter": yr * 4 + (mo - 1) // 3, "year": yr}
        self.moments: dict = {}
        self.vix: dict = {}
        self._vwap_ints = None

    def _holes(self, m: pl.DataFrame) -> list[tuple[int, int, int]]:
        """The holes of every whole minute session as (session index, first missing minute, end): the minutes a <= x < end
        between two of its real bars that have none, outside a market-wide halt, in runs of HOLE_MINUTES or more, on the sessions with a bar
        in at least DENSE_SHARE of their minutes."""
        real = m.filter(pl.col("real"))
        if not real.height:
            return []
        halts: dict = {}
        for d, span in MARKET_WIDE_HALTS.items():
            a, b = ((int(x[:2]) * 60 + int(x[3:])) for x in span.split("-"))
            halts[d] = (a, b)  # the halt's minutes a..b (both ends) are not missing data
        out = []
        by_s = real.group_by("s").agg(pl.col("mm").unique().sort()).sort("s")
        for s_, mins in zip(by_s["s"].to_list(), by_s["mm"].to_list()):
            have = np.asarray(mins, dtype=np.int64)
            halt = halts.get(self.dates_pl[s_])
            if halt is not None:
                have = np.union1d(have, np.arange(halt[0], halt[1] + 1))
            C = int(self.C[s_])
            if len(mins) < DENSE_SHARE * (C - OPEN):
                continue  # a sparse session: its missing minutes are minutes without a trade
            # between two bars only: the minutes before the first bar and after the last are what the whole-session rule
            # allows (up to 15 at each end), and a window there keeps its section 2 meaning
            edges = have[(have >= OPEN) & (have < C)]
            for k in np.flatnonzero(np.diff(edges) - 1 >= HOLE_MINUTES):
                out.append((int(s_), int(edges[k]) + 1, int(edges[k + 1])))
        return out

    def vwap_ints(self):
        """The whole numbers of a VWAP (section 3), per observation: a = H + L + C in ten-thousandths, w = the volume rounded
        with numpy.round (1 when not positive; null counts 0), both 0 on the closing observation (not a bar); and per
        session whether every sum of a * w and of 3 * w over its bars stays far inside int64 (else Python integers are used);
        and a * w. Made once per table, on first use."""
        if self._vwap_ints is None:
            real = self.real
            a = np.where(real, np.rint(self.bh * 10000) + np.rint(self.bl * 10000) + np.rint(self.bc * 10000), 0.0)
            v = np.round(np.nan_to_num(self.bv, nan=0.0, posinf=0.0, neginf=0.0))
            w = np.where(real, np.where(v > 0, v, 1.0), 0.0)
            amax = _seg(np.maximum, np.abs(a), self.start, self.end, self.whole)
            wsum = _seg(np.add, w, self.start, self.end, self.whole)
            # bound on |sum(a * w)| and on 3 * sum(w) for any slice of the session; floats only to choose the exact route
            safe = ~self.whole | ((np.nan_to_num(amax) + 3.0) * np.nan_to_num(wsum) < 2.0 ** 61)
            if np.abs(a).max(initial=0.0) >= 2.0 ** 53 or w.max(initial=0.0) >= 2.0 ** 53:
                # a whole number this large is beyond what a float holds exactly: keep Python's for every session
                a = np.array([int(x) for x in a.tolist()], dtype=object)
                w = np.array([int(x) for x in w.tolist()], dtype=object)
                safe = np.zeros(self.n, dtype=bool)
                aw = None
            else:
                a, w = a.astype(np.int64), w.astype(np.int64)
                aw = a * w  # used only on the sessions marked safe, where no product can overflow
            self._vwap_ints = (a, w, aw, safe)
        return self._vwap_ints

    # ---------- moments (section 2), cached on the table since they depend only on the dates
    def moment(self, at: S.At) -> np.ndarray:
        if at.anchor == "entry":
            raise ValueError(_ENTRY_MSG)
        key = (at.anchor, at.minutes, at.clock, at.zone)
        if key in self.moments:
            return self.moments[key]
        C = self.C
        if at.anchor == "open":
            T = np.full(self.n, OPEN + at.minutes, dtype=np.int64)
        elif at.anchor == "close":
            T = C + at.minutes
        else:
            hh, mm = (int(x) for x in at.clock.split(":"))
            if at.zone == NY:
                T = np.full(self.n, hh * 60 + mm, dtype=np.int64)
            else:
                T = self._zone_minutes(hh, mm, at.zone)
        T = np.where((T >= OPEN) & (T <= C), T, -1).astype(np.int64)
        self.moments[key] = T
        return T

    def _zone_minutes(self, hh: int, mm: int, zone: str) -> np.ndarray:
        """The New York minute of day of HH:MM in `zone` on the local date (d, d - 1 or d + 1, tried in that order) that falls
        on New York date d; -1 when none does."""
        T = np.full(self.n, -1, dtype=np.int64)
        done = np.zeros(self.n, dtype=bool)
        df = pl.DataFrame({"d": self.dates_pl})
        for off in (0, -1, 1):
            local = (pl.col("d").cast(pl.Datetime("us")) + pl.duration(days=off, hours=hh, minutes=mm))
            ny = local.dt.replace_time_zone(zone, ambiguous="earliest", non_existent="null").dt.convert_time_zone(NY)
            r = df.select(nd=ny.dt.date(), m=ny.dt.hour().cast(pl.Int64) * 60 + ny.dt.minute().cast(pl.Int64), bad=ny.is_null())
            nd = r["nd"].to_numpy().copy()  # writable: a skipped wall time is filled in below
            mins = r["m"].fill_null(-1).to_numpy().copy()
            bad = r["bad"].to_numpy()
            if bad.any():  # a wall time skipped by a clock change: read it as Python does (fold=0, the offset before the change)
                z = ZoneInfo(zone)
                for i in np.flatnonzero(bad):
                    dd = self.dates_pl[int(i)] + timedelta(days=off)
                    t = datetime.combine(dd, time(hh, mm), tzinfo=z).astimezone(_NYZ)
                    nd[i] = np.datetime64(t.date())
                    mins[i] = t.hour * 60 + t.minute
            hit = (~done) & (nd.astype("datetime64[D]") == self.dates)
            T[hit] = mins[hit]
            done |= hit
        return T

    def vix_fields(self, store: MarketStore) -> dict:
        """The volatility index the instrument's metadata names (VIX when it names none), on each session's date: a row
        whose field is null gives no value for that field only, and no row gives none."""
        sym = store.symbol_meta(self.sym).vol_index or "VIX"
        key = (sym, _files(store, sym))
        if key not in self.vix:
            v = store.read_daily(sym)
            out = {}
            if v.height:
                j = pl.DataFrame({"date": self.dates_pl}).join(v.select("date", "open", "high", "low", "close"), on="date", how="left")
                for c in ("open", "high", "low", "close"):
                    out[c] = _r4(j[c].cast(pl.Float64).fill_null(np.nan).to_numpy())
            else:
                for c in ("open", "high", "low", "close"):
                    out[c] = np.full(self.n, np.nan)
            self.vix = {key: out}
        return self.vix[key]

    def period_close(self, unit: str, offset: int) -> np.ndarray:
        """`period_close`: the close of the last session dated in the period `offset` periods after the session's own, when
        that period holds a session and a later session exists (the period has ended in the stored history)."""
        pid = self.period_id[unit]
        ids = np.unique(pid)
        last = np.searchsorted(pid, ids, "right") - 1  # pid is non-decreasing: the last session of each period
        q = pid + offset
        pos = np.minimum(np.searchsorted(ids, q), len(ids) - 1)
        ok = (ids[pos] == q) & (q < pid[-1])
        out = np.full(self.n, np.nan)
        out[ok] = self.d_close[last[pos[ok]]]
        return out


def tables(store: MarketStore, sym: str) -> Tables:
    key = (str(store.root) if hasattr(store, "root") else str(id(store)), sym, _files(store, sym))
    with _LOCK:
        t = _CACHE.get(key)
    if t is None:
        t = Tables(store, sym)
        with _LOCK:
            for k in [k for k in _CACHE if k[:2] == key[:2]]:
                del _CACHE[k]
            _CACHE[key] = t
    return t


# ----------------------------------------------------------------------------- evaluation
class Evaluator:
    def __init__(self, t: Tables, store: MarketStore):
        self.t = t
        self.store = store
        self.n = t.n
        self.memo: dict = {}
        self.sidx = np.arange(t.n, dtype=np.int64)

    # ---------- bars
    def _idx(self, T: np.ndarray) -> np.ndarray:
        """Index of the first bar of each session with m >= T (the end of the slice of bars with m < T)."""
        return np.searchsorted(self.t.bkey, self.sidx * KEYW + np.maximum(T, 0), "left").astype(np.int64)

    def window(self, f: S.At, to: S.At):
        k = ("win", f.anchor, f.minutes, f.clock, f.zone, to.anchor, to.minutes, to.clock, to.zone)
        if k not in self.memo:
            F, T = self.t.moment(f), self.t.moment(to)
            ok = (F >= 0) & (T >= 0) & (F < T)
            lo, hi = self._idx(F), self._idx(T)
            self.memo[k] = (F, T, ok, lo, hi)
        return self.memo[k]

    def hole_from(self, F: np.ndarray, T: np.ndarray) -> np.ndarray:
        """Per session, the first minute of [F, T) that lies in a hole (section 2), or +inf when none does."""
        out = np.full(self.n, np.inf)
        for s_, a, b in self.t.holes:
            f, to = F[s_], T[s_]
            if f >= 0 and to >= 0 and a < to and b > f:
                out[s_] = min(out[s_], max(a, f))
        return out

    def unsure(self, f: S.At, to: S.At, *firsts: np.ndarray) -> np.ndarray:
        """True where a hole of the window [F, T) starts before the earliest of the events found (or where none was found
        and the window has a hole): the true first event could lie in the minutes without data."""
        F, T, *_ = self.window(f, to)
        h = self.hole_from(F, T)
        e = np.full(self.n, np.inf)
        for x in firsts:
            e = np.fmin(e, np.where(np.isnan(x), np.inf, x))
        return h < e

    def price_at(self, T: np.ndarray) -> np.ndarray:
        """`price` at minute T of each session (T = -1: none). No value when minute T - 1 lies in a hole: the last bar
        before T is then from before the hole, not the price at T."""
        t = self.t
        hi = self._idx(T)
        ok = t.whole & (T >= 0) & (hi > t.start)
        out = np.full(self.n, np.nan)
        if ok.any():
            out[ok] = t.bc[hi[ok] - 1]
        for s_, a, b in t.holes:
            if a <= T[s_] - 1 < b:
                out[s_] = np.nan
        out = np.where(T == OPEN, t.s_open, out)
        out = np.where((T == t.C) & (T >= 0), t.d_close, out)
        out[T < 0] = np.nan
        return out

    def first_event(self, ev: S.Reaches, f: S.At, to: S.At):
        """(first minute of the event in [F, T) or NaN, the level known and window resolved)."""
        k = ("first", _key(ev), _key(f), _key(to))
        if k in self.memo:
            return self.memo[k]
        t = self.t
        F, T, ok, lo, hi = self.window(f, to)
        L = _r4(self.val(ev.level))
        okL = ok & ~np.isnan(L)
        nb = len(t.bs)
        if nb:
            Lb = _r6(L[t.bs])
            with np.errstate(invalid="ignore"):
                if ev.side == "at_or_above":
                    hit = _r6(t.bh) >= Lb
                elif ev.side == "above":
                    hit = _r6(t.bh) > Lb
                elif ev.side == "at_or_below":
                    hit = _r6(t.bl) <= Lb
                else:
                    hit = _r6(t.bl) < Lb
            pos = np.where(hit, np.arange(nb), nb + 1).astype(float)
            first = _seg(np.minimum, pos, lo, hi, okL & t.whole)
            got = ~np.isnan(first) & (first <= nb)
            mins = np.full(self.n, np.nan)
            mins[got] = t.bm[first[got].astype(np.int64)]
        else:
            mins = np.full(self.n, np.nan)
        res = (mins, okL)
        self.memo[k] = res
        return res

    # ---------- values (section 3)
    def val(self, v) -> np.ndarray:
        k = _key(v)
        if k in self.memo:
            return self.memo[k]
        r = self._val(v)
        self.memo[k] = r
        return r

    def _day0(self, v, fn):
        k = ("day0", _key(v, ("day",)))
        if k not in self.memo:
            self.memo[k] = fn()
        return _shift(self.memo[k], getattr(v, "day", 0))

    def _val(self, v) -> np.ndarray:
        t, n = self.t, self.n
        if isinstance(v, S.Number):
            return np.full(n, float(v.value))
        if isinstance(v, S.SessionValue):
            base = {"open": t.s_open, "close": t.d_close, "high": t.s_high, "low": t.s_low, "volume": t.d_vol}[v.type]
            return _shift(base, v.day)
        if isinstance(v, S.Price):
            return self._day0(v, lambda: self.price_at(t.moment(v.at)))
        if isinstance(v, S.Extreme):
            return self._day0(v, lambda: self._extreme(v))
        if isinstance(v, S.Vwap):
            return self._day0(v, lambda: self._vwap(v))
        if isinstance(v, S.WindowVolume):
            def wv():
                F, T, ok, lo, hi = self.window(v.from_, v.to)
                ok = ok & t.vol_ok  # a whole session whose bar volumes can be used
                out = _seg(np.add, t.bv, lo, hi, ok)
                out[ok & (hi <= lo)] = 0.0
                return out
            return self._day0(v, wv)
        if isinstance(v, S.Change):
            a, b = self.val(v.from_), self.val(v.to)
            with np.errstate(divide="ignore", invalid="ignore"):
                if v.unit == "percent":
                    out = (b / a - 1.0) * 100.0
                    out[a == 0] = np.nan
                else:
                    out = b - a
            return out
        if isinstance(v, S.Level):
            b = self.val(v.base)
            return _r4(b * (1.0 + v.percent / 100.0) if v.percent is not None else b + v.points)
        if isinstance(v, S.Math):
            xs = [self.val(x) for x in v.of]
            with np.errstate(divide="ignore", invalid="ignore"):
                if v.op == "add":
                    out = np.sum(xs, axis=0)
                elif v.op == "multiply":
                    out = np.prod(xs, axis=0)
                elif v.op == "min":
                    out = np.min(xs, axis=0)
                elif v.op == "max":
                    out = np.max(xs, axis=0)
                elif v.op == "subtract":
                    out = xs[0] - xs[1]
                elif v.op == "divide":
                    out = xs[0] / xs[1]
                    out[xs[1] == 0] = np.nan
                elif v.op == "abs":
                    out = np.abs(xs[0])
                else:
                    out = -xs[0]
            out = np.array(out, dtype=float)
            out[np.isnan(np.array(xs)).any(axis=0)] = np.nan
            return out
        if isinstance(v, S.Vix):
            return _shift(t.vix_fields(self.store)[v.field], v.day)
        if isinstance(v, S.Clock):
            T = t.moment(v.at)
            return np.where(T >= 0, T, np.nan).astype(float)
        if isinstance(v, S.TimeOf):
            return self._day0(v, lambda: self._time_of(v))
        if isinstance(v, S.FirstTime):
            return self._day0(v, lambda: self._first_time(v))
        if isinstance(v, S.Streak):
            c = self.cond(v.of)
            good = c == 1.0
            i = np.arange(n)
            last_bad = np.maximum.accumulate(np.where(good, -1, i)) if n else i
            run = (i - last_bad).astype(float)
            return _shift(run, v.ending_day)
        if isinstance(v, S.Rolling):
            return _shift(self._rolling(self.val(v.value), v.stat, v.sessions), v.ending_day)
        if isinstance(v, S.Calendar):
            return _shift(t.cal[v.field], v.day)
        if isinstance(v, S.PeriodClose):
            return t.period_close(v.unit, v.offset)
        raise TypeError(f"not a value: {type(v).__name__}")

    def _first_time(self, v: S.FirstTime) -> np.ndarray:
        mins = self.first_event(v.event, v.from_, v.to)[0].copy()
        mins[self.unsure(v.from_, v.to, mins)] = np.nan  # the first time could lie in a hole before the one found
        return mins

    def _extreme(self, v: S.Extreme) -> np.ndarray:
        t = self.t
        F, T, ok, lo, hi = self.window(v.from_, v.to)
        full = ok & (F == OPEN) & (T == t.C)
        hi_ = v.type == "highest"
        obs = _seg(np.maximum if hi_ else np.minimum, t.bh if hi_ else t.bl, lo, hi, ok & t.whole)
        return np.where(full, t.s_high if hi_ else t.s_low, obs)

    def _vwap(self, v: S.Vwap) -> np.ndarray:
        """Section 3, `vwap`: N = sum((H + L + C) * w), D = 3 * sum(w) over the bars with m < T, in whole numbers (prices in
        ten-thousandths), and N / D rounded to the nearest whole number with an exact tie going to the even one."""
        t = self.t
        T = t.moment(v.at)
        hi = self._idx(T)
        lo = t.start
        ok = t.vol_ok & (T >= 0) & (hi > lo)  # a whole session whose bar volumes can be used
        out = np.full(self.n, np.nan)
        if not ok.any():
            return out
        a, w, aw, safe = t.vwap_ints()
        fast = ok & safe
        if fast.any():  # every sum of these sessions is far inside int64 (checked once per table): exact in int64
            N = _seg_int(aw, lo, hi, fast)
            D = 3 * _seg_int(w, lo, hi, fast)
            good = D > 0
            q, r = np.divmod(N[good], D[good])
            q = q + ((2 * r > D[good]) | ((2 * r == D[good]) & (q % 2 == 1)))
            res = np.full(len(N), np.nan)
            res[good] = q / 10000.0
            out[fast] = res
        for i in np.flatnonzero(ok & ~safe):  # sums that could pass 2**63: Python's whole numbers, exact at any size
            s0, s1 = int(lo[i]), int(hi[i])
            ws = [int(y) for y in w[s0:s1].tolist()]
            num = sum(int(x) * y for x, y in zip(a[s0:s1].tolist(), ws))
            out[i] = _round_ratio(num, 3 * sum(ws))
        return out

    def _time_of(self, v: S.TimeOf) -> np.ndarray:
        t = self.t
        F, T, ok, lo, hi = self.window(v.from_, v.to)
        ok = ok & t.whole
        hi_ = v.what == "high"
        arr = t.bh if hi_ else t.bl
        ext = _seg(np.maximum if hi_ else np.minimum, arr, lo, hi, ok)
        nb = len(t.bs)
        out = np.full(self.n, np.nan)
        if not nb:
            return out
        match = arr == ext[t.bs]
        pos = np.where(match, np.arange(nb), nb + 1).astype(float)
        first = _seg(np.minimum, pos, lo, hi, ok)
        got = ~np.isnan(first) & (first <= nb)
        out[got] = t.bm[first[got].astype(np.int64)]
        return out

    @staticmethod
    def _rolling(v: np.ndarray, stat: str, w: int) -> np.ndarray:
        n = len(v)
        out = np.full(n, np.nan)
        if n < w:
            return out
        win = np.lib.stride_tricks.sliding_window_view(v, w)
        good = ~np.isnan(win).any(axis=1)
        tmp = np.full(win.shape[0], np.nan)
        if good.any():
            g = win[good]
            tmp[good] = {"mean": lambda: g.mean(axis=1), "max": lambda: g.max(axis=1), "min": lambda: g.min(axis=1),
                         "sum": lambda: g.sum(axis=1), "median": lambda: np.median(g, axis=1),
                         "std": lambda: g.std(axis=1, ddof=1)}[stat]()
        out[w - 1:] = tmp
        return out

    # ---------- conditions (section 5)
    def cond(self, c) -> np.ndarray:
        k = _key(c)
        if k in self.memo:
            return self.memo[k]
        r = self._cond(c)
        self.memo[k] = r
        return r

    def known(self, c) -> np.ndarray:
        """Per session, whether every condition inside `c` has a value (section 6): a leaf when its truth is not unknown; an
        `all`, `any` or `not` when each part is known, whatever the three-valued result; an `on_day` when its condition is
        known looked at from that session (false when that session does not exist)."""
        if isinstance(c, (S.All, S.AnyOf)):
            return np.logical_and.reduce([self.known(x) for x in c.of])
        if isinstance(c, S.Not):
            return self.known(c.of)
        if isinstance(c, S.OnDay):
            return _shift(self.known(c.condition).astype(float), c.day) == 1.0
        return ~np.isnan(self.cond(c))

    def _cond(self, c) -> np.ndarray:
        t, n = self.t, self.n
        if isinstance(c, S.Compare):
            return _cmp(self.val(c.left), c.op, self.val(c.right))
        if isinstance(c, S.Between):
            lo_, x, hi_ = self.val(c.low), self.val(c.value), self.val(c.high)
            out = self._all([_cmp(lo_, "<=", x), _cmp(x, "<=", hi_)])
            out[np.isnan(lo_) | np.isnan(x) | np.isnan(hi_)] = np.nan  # unknown when any of the three has no value
            return out
        if isinstance(c, S.All):
            return self._all([self.cond(x) for x in c.of])
        if isinstance(c, S.AnyOf):
            xs = np.array([self.cond(x) for x in c.of])
            out = np.where((xs == 1.0).any(axis=0), 1.0, np.where(np.isnan(xs).any(axis=0), np.nan, 0.0))
            return out
        if isinstance(c, S.Not):
            return 1.0 - self.cond(c.of)
        if isinstance(c, S.Weekday):
            days = [WEEKDAY_NUM[d] for d in c.days]
            return _shift(np.isin(t.cal["weekday"], days).astype(float), c.day)
        if isinstance(c, S.Month):
            return _shift(np.isin(t.cal["month"], list(c.months)).astype(float), c.day)
        if isinstance(c, S.OnDay):
            return _shift(self.cond(c.condition), c.day)
        if isinstance(c, S.Touches):
            return self._day0(c, lambda: self._touches(c))
        if isinstance(c, S.Before):
            return self._day0(c, lambda: self._before(c))
        if isinstance(c, S.Dates):
            return _shift(np.isin(t.dates, np.array(c.dates, dtype="datetime64[D]")).astype(float), c.day)
        raise TypeError(f"not a condition: {type(c).__name__}")

    @staticmethod
    def _all(xs) -> np.ndarray:
        xs = np.array(xs)
        return np.where((xs == 0.0).any(axis=0), 0.0, np.where(np.isnan(xs).any(axis=0), np.nan, 1.0))

    def _touches(self, c: S.Touches) -> np.ndarray:
        t = self.t
        F, T, ok, lo, hi = self.window(c.from_, c.to)
        ev = S.Reaches(level=c.level, side=c.side)
        mins, okL = self.first_event(ev, c.from_, c.to)  # the observations include the close when the window ends at it
        L = _r4(self.val(c.level))
        op = {"at_or_above": ">=", "above": ">", "at_or_below": "<=", "below": "<"}[c.side]
        daily = _cmp(t.d_high if "above" in c.side else t.d_low, op, L)
        daily = np.where((F == OPEN) & (T == t.C), daily, np.nan)
        out = np.where(t.whole, np.where(np.isnan(mins), 0.0, 1.0), daily)
        out[t.whole & np.isnan(mins) & self.unsure(c.from_, c.to, mins)] = np.nan  # not seen, but the window has a hole
        out[~okL] = np.nan
        return out

    def _before(self, c: S.Before) -> np.ndarray:
        t = self.t
        t1, ok1 = self.first_event(c.first, c.from_, c.to)
        t2, ok2 = self.first_event(c.second, c.from_, c.to)
        out = np.full(self.n, np.nan)
        out = np.where(np.isnan(t1), 0.0, np.where(np.isnan(t2), 1.0, np.where(t1 < t2, 1.0, np.where(t1 == t2, np.nan, 0.0))))
        out[~(ok1 & ok2 & t.whole)] = np.nan
        out[self.unsure(c.from_, c.to, t1, t2)] = np.nan  # a hole before the earlier event: either could lie in it
        return out

    # ---------- measures (sections 6 and 8)
    def measure(self, m, sel: np.ndarray, per: np.ndarray, ne: np.ndarray) -> dict:
        """`m` over the selected sessions; baselines over the evaluable sessions of the period (`per` less `ne`)."""
        t = self.t
        iso = t.iso
        evl = per & ~ne
        if isinstance(m, S.Frequency):
            o = self.cond(m.outcome)
            hit, miss, unk = sel & (o == 1.0), sel & (o == 0.0), sel & np.isnan(o)
            k, nn = int(hit.sum()), int(hit.sum() + miss.sum())
            bk, bn = int((evl & (o == 1.0)).sum()), int((evl & ~np.isnan(o)).sum())
            return {"type": "frequency", "k": k, "n": nn, "percent": 100.0 * k / nn if nn else None,
                    "hits": iso[hit].tolist(), "misses": iso[miss].tolist(), "unknown": iso[unk].tolist(),
                    "baseline": {"k": bk, "n": bn, "percent": 100.0 * bk / bn if bn else None}}
        if isinstance(m, S.Statistics):
            v = self.val(m.value)
            has = sel & ~np.isnan(v)
            x = v[has]
            nn = len(x)
            r = _r6(x)
            bx = v[evl & ~np.isnan(v)]
            return {"type": "statistics", "n": nn,
                    "mean": _f(x.mean()) if nn else None, "median": _f(np.median(x)) if nn else None,
                    "std": _f(x.std(ddof=1)) if nn >= 2 else None,
                    "min": _f(x.min()) if nn else None, "max": _f(x.max()) if nn else None,
                    "percentiles": {_label_num(p): (_f(np.percentile(x, p)) if nn else None) for p in m.percentiles},
                    "share_positive": float((r > 0).sum() / nn) if nn else None,
                    "share_negative": float((r < 0).sum() / nn) if nn else None,
                    "share_zero": float((r == 0).sum() / nn) if nn else None,
                    "no_value": int((sel & np.isnan(v)).sum()),
                    "values": [[d, float(y)] for d, y in zip(iso[has].tolist(), x.tolist())],
                    "baseline": {"n": len(bx), "mean": _f(bx.mean()) if len(bx) else None, "median": _f(np.median(bx)) if len(bx) else None}}
        if isinstance(m, S.TimeDistribution):
            v = self.val(m.value)
            has = sel & ~np.isnan(v)
            x = v[has]
            nn = len(x)
            b = m.bucket_minutes
            buckets = []
            x6 = _r6(x)
            for s in range(OPEN, 960, b):
                e = min(s + b, 960)
                cnt = int(((x6 >= s) & (x6 < e)).sum())
                buckets.append({"start": _hhmm(s), "end": _hhmm(e), "count": cnt, "share": cnt / nn if nn else None})
            return {"type": "time_distribution", "n": nn, "no_value": int((sel & np.isnan(v)).sum()), "buckets": buckets,
                    "values": [[d, int(y)] for d, y in zip(iso[has].tolist(), x.tolist())]}
        if isinstance(m, S.Path):
            return self._path(m, sel)
        if isinstance(m, S.Race):
            ta, oka = self.first_event(m.a, m.from_, m.to)
            tb, okb = self.first_event(m.b, m.from_, m.to)
            ev = sel & t.whole & oka & okb & ~self.unsure(m.from_, m.to, ta, tb)  # a hole before both: not evaluable
            na, nb_ = np.isnan(ta), np.isnan(tb)
            with np.errstate(invalid="ignore"):
                a_first = ev & ~na & (nb_ | (ta < tb))
                b_first = ev & ~nb_ & (na | (tb < ta))
                same = ev & ~na & ~nb_ & (ta == tb)
            neither = ev & na & nb_
            return {"type": "race", "n": int(ev.sum()), "a_first": int(a_first.sum()), "b_first": int(b_first.sum()),
                    "same_minute": int(same.sum()), "neither": int(neither.sum()), "not_evaluable": int((sel & ~ev).sum()),
                    "dates": {"a_first": iso[a_first].tolist(), "b_first": iso[b_first].tolist(),
                              "same_minute": iso[same].tolist(), "neither": iso[neither].tolist()}}
        if isinstance(m, S.Rows):
            cols = [self.val(c.value) for c in m.columns]
            idx = np.flatnonzero(sel)
            if m.order == "date_desc":
                idx = idx[::-1]
            elif m.order in ("first_column", "first_column_desc") and cols:
                v = cols[0][idx]
                miss = np.isnan(v)
                key = np.where(miss, 0.0, v if m.order == "first_column" else -v)
                o = np.lexsort((idx, key, miss))  # missing last, then value, then date ascending
                idx = idx[o]
            rows = [{"date": iso[i], "values": [_f(c[i]) for c in cols]} for i in idx[: m.limit]]
            return {"type": "rows", "total": int(sel.sum()), "columns": [c.label for c in m.columns], "rows": rows}
        if isinstance(m, S.Count):
            ns, n_ev, n_ne = int(sel.sum()), int(evl.sum()), int((per & ne).sum())
            return {"type": "count", "selected": ns, "in_period": int(per.sum()), "not_evaluable": n_ne, "evaluable": n_ev,
                    "percent": 100.0 * ns / n_ev if n_ev else None}
        raise TypeError(f"not a measure: {type(m).__name__}")

    def _path(self, m: S.Path, sel: np.ndarray) -> dict:
        t = self.t
        F, T = t.moment(m.from_), t.moment(m.to)
        cand = sel & t.whole & (F >= 0) & (T >= 0) & (F < T)
        L = T - F
        out = {"type": "path", "n": 0, "left_out": int(sel.sum()), "length_minutes": None, "steps": []}
        if not cand.any():
            return out
        vals, cnts = np.unique(L[cand], return_counts=True)
        length = int(vals[cnts == cnts.max()].max())
        use = cand & (L == length)
        offs = list(range(0, length, m.step_minutes)) + [length]
        rel = self.val(m.relative_to) if m.relative_to is not None else self.price_at(F)
        use &= ~np.isnan(rel) & (rel != 0)
        prices = []
        for o in offs:
            p = self.price_at(np.where(F >= 0, F + o, -1))
            use &= ~np.isnan(p)
            prices.append(p)
        nu = int(use.sum())
        out.update(n=nu, left_out=int(sel.sum()) - nu, length_minutes=length)
        if not nu:
            return out
        Fu = F[use]
        same_f = bool((Fu == Fu[0]).all())
        steps = []
        for o, p in zip(offs, prices):
            x = (p[use] / rel[use] - 1.0) * 100.0
            q = np.percentile(x, [10, 25, 75, 90])
            steps.append({"offset_minutes": o, "label": _hhmm(int(Fu[0]) + o) if same_f else None, "n": nu,
                          "mean": _f(x.mean()), "median": _f(np.median(x)), "p10": _f(q[0]), "p25": _f(q[1]), "p75": _f(q[2]), "p90": _f(q[3])})
        out["steps"] = steps
        return out

    # ---------- a study
    def period_mask(self, p: S.Period | None) -> np.ndarray:
        m = np.ones(self.n, dtype=bool)
        if p is not None and p.start:
            m &= self.t.dates >= np.datetime64(p.start)
        if p is not None and p.end:
            m &= self.t.dates <= np.datetime64(p.end)
        return m

    def select(self, where, period):
        per = self.period_mask(period)
        cs = [self.cond(c) for c in where]
        ks = [self.known(c) for c in where]
        conds, cum = [], per.copy()
        for c, k in zip(cs, ks):
            cum = cum & (c == 1.0) & k  # true with every part of it checked, like the selected sessions
            conds.append({"true": int((per & (c == 1.0)).sum()), "false": int((per & (c == 0.0)).sum()),
                          "unknown": int((per & np.isnan(c)).sum()), "cumulative_true": int(cum.sum())})
        if cs:
            x = np.array(cs)
            # Evaluable: every condition (each one inside an all / any / not as well) has a value; selected: evaluable and every
            # condition true. A session on which one condition is false and another unknown could never have been selected,
            # and one on which an `any` is true through one part while another part is unknown would have been kept only
            # because of the part that could be checked: counting either would select the era without one condition's data
            # on the other condition alone (ANY(gap up, up at 10:00) on SPY: 90.5% of "checkable" sessions instead of 79.7%).
            known = np.logical_and.reduce(ks)
            sel = per & (x == 1.0).all(axis=0) & known
            ne = per & ~known
        else:
            sel, ne = per.copy(), np.zeros(self.n, dtype=bool)
        return per, conds, sel, ne

    def sessions(self, per: np.ndarray) -> dict:
        idx = np.flatnonzero(per)
        return {"in_period": int(len(idx)), "first": self.t.iso[idx[0]] if len(idx) else None,
                "last": self.t.iso[idx[-1]] if len(idx) else None, "with_minute_bars": int((per & self.t.whole).sum())}

    def study(self, where, period, measure) -> dict:
        per, conds, sel, ne = self.select(where, period)
        return {"sessions": self.sessions(per), "conditions": conds, "selected": self.t.iso[sel].tolist(),
                "not_evaluable": self.t.iso[ne].tolist(), "measure": self.measure(measure, sel, per, ne)}, (per, sel, ne)


def _has_entry(x) -> bool:
    if isinstance(x, dict):
        return x.get("anchor") == "entry" or any(_has_entry(v) for v in x.values())
    return isinstance(x, list) and any(_has_entry(v) for v in x)


def calculate(plan: S.Study, store: MarketStore | None = None) -> dict:
    """The plan calculated on the stored data, in the shape of docs/PLAN_CALCULATION.md section 8."""
    if _has_entry(plan.model_dump(by_alias=True, exclude={"more_measures", "assumptions"})):
        raise ValueError(_ENTRY_MSG)
    store = store or MarketStore()
    ev = Evaluator(tables(store, plan.symbol), store)
    t = ev.t
    out, (per, sel, ne) = ev.study(plan.where, plan.period, plan.measure)
    if plan.split_by is not None:
        sb = plan.split_by
        parts: list[tuple[str, np.ndarray]] = []
        if isinstance(sb, S.Buckets):
            v = ev.val(sb.value)
            r = _r6(v)
            edges = [float(e) for e in sb.edges]
            re = _r6(np.array(edges))
            known = ~np.isnan(v)
            with np.errstate(invalid="ignore"):
                parts.append((f"below {_label_num(edges[0])}", known & (r < re[0])))
                for a in range(len(edges) - 1):
                    parts.append((f"{_label_num(edges[a])} to {_label_num(edges[a + 1])}", known & (r >= re[a]) & (r < re[a + 1])))
                parts.append((f"{_label_num(edges[-1])} or more", known & (r >= re[-1])))
            out_no_value = int((sel & ~known).sum())
        else:
            f = {"weekday": "weekday", "month": "month", "quarter": "quarter", "year": "year"}[sb.type]
            col = t.cal[f]
            if sb.type == "weekday":
                parts = [(WEEKDAY_NAMES[i - 1], col == i) for i in range(1, 6)]
            elif sb.type == "month":
                parts = [(str(i), col == i) for i in range(1, 13)]
            elif sb.type == "quarter":
                parts = [(str(i), col == i) for i in range(1, 5)]
            else:
                parts = [(str(int(y)), col == y) for y in np.unique(col[per])]
            out_no_value = None
        # each group as if the period held only its sessions: its own baseline and its own count
        out["split"] = [{"group": lab, "selected": int((sel & g).sum()), "dates": t.iso[sel & g].tolist(),
                         "measure": ev.measure(plan.measure, sel & g, per & g, ne & g)} for lab, g in parts]
        if out_no_value is not None:
            out["split_no_value"] = out_no_value
    if plan.groups:
        gs = []
        for g in plan.groups:
            r, _ = ev.study(list(plan.where) + list(g.where), g.period if g.period is not None else plan.period, g.measure or plan.measure)
            gs.append({"label": g.label, **r})
        out["groups"] = gs
    return out
