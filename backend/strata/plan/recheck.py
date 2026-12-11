"""The second calculation of a price-history plan: the one that checks the first.

A plan (`strata.plan.schema.Study`) is calculated twice from one text, docs/PLAN_CALCULATION.md: by `strata.plan.study`,
a whole column at a time, and by this module, one session at a time. A figure is shown only when the two agree session
for session, so this module shares no code with the other and is written to be read beside the text: every rule names
the section it comes from and does what the sentence says, in the order the sentence says it.

It is a small recursive interpreter:

    value(node, i) -> float | None            the number a Value has for session i (None: it has no value)
    truth(node, i) -> True | False | None     whether a Condition holds for session i (None: unknown)

A `day` k written on a value or a condition moves the whole node to session i + k before its rule runs (section 3:
"exactly as if it were wrapped in on_day k"), so every rule below works on the session it is given and never looks at
`node.day` itself.

Polars is used only to read the store's frames. They are turned once per symbol into one small record per session (the
row of the daily record and, on a whole minute session, six arrays: minute of day, open, high, low, close, volume), and
everything after that is ordinary Python over those.

    calculate(plan, store=None) -> dict       the dictionary of section 8
    clear_cache() -> None                     forget what was loaded from any store
"""
from __future__ import annotations

import math
import statistics
from collections import Counter
from datetime import date, datetime, timedelta
from typing import Callable, Optional
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl
from pydantic import BaseModel

from strata.audit.bars import MARKET_WIDE_HALTS
from strata.core import calendar as cal
from strata.data.store import MarketStore
from strata.plan import schema as S

NEW_YORK = ZoneInfo(S.NY)
OPEN = 570  # 09:30 as a minute of the day
DAY_END = 960  # 16:00: where the buckets of a time distribution stop
EPOCH = date(1970, 1, 1)
WEEKDAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday")
ABOVE_SIDES = ("at_or_above", "above")
HOLE_MINUTES = 3  # section 2: this many consecutive minutes without a bar (outside a market-wide halt) are a hole ...
DENSE_SHARE = 0.75  # ... on a session with a bar in at least this share of its minutes (a sparser one has no holes)


# ============================================================================ section 1: the data
class Bars:
    """The one-minute bars of ONE whole minute session, in time order. `minute` is the New York minute of day at which
    each bar starts; the prices are already rounded to 4 decimals."""

    __slots__ = ("minute", "open", "high", "low", "close", "volume", "_vwap_sums")

    def __init__(self, minute, open_, high, low, close, volume):
        self.minute, self.open, self.high, self.low, self.close, self.volume = minute, open_, high, low, close, volume
        self._vwap_sums = None

    def vwap_sums(self) -> tuple[list[int], list[int]]:
        """The running whole-number sums of section 3, row `vwap`: after the first n bars, N[n] = sum((H + L + C) * w)
        and W[n] = sum(w) (so D = 3 * W[n]), with H, L, C each bar's (already rounded) high, low and close in
        ten-thousandths, round(price * 10000), and w its volume rounded to a whole number with numpy.round, 1 when that
        is not positive (a null volume is already 0 here, so 1). Whole numbers, so exact and the same whatever the
        order the bars are added in (64-bit only where no sum can overflow, Python integers otherwise). Worked out
        once per session, when a VWAP first asks for it; the values are Python ints either way."""
        if self._vwap_sums is None:
            # numpy.rint is numpy.round to 0 decimals (half to even); the prices are already rounded to 4 decimals, so
            # price * 10000 is within rounding noise of a whole number and rint gives round(price * 10000)
            ticks = sum(np.rint(a * 10000) for a in (self.high, self.low, self.close))  # H + L + C, whole numbers
            weights = np.rint(self.volume)
            weights[~(weights > 0)] = 1  # 1 when the rounded volume is not positive
            # 64-bit sums are exact only while nothing overflows: use them when even the largest product, times the
            # number of bars, stays below 2**62 (so every running sum fits); else Python integers, exact at any size
            bound = int(np.abs(ticks).max(initial=0)) * int(weights.max(initial=0)) * len(weights)
            if bound < 2 ** 62:
                t, w = ticks.astype(np.int64), weights.astype(np.int64)
                N = [0] + np.cumsum(t * w).tolist()
                W = [0] + np.cumsum(w).tolist()
            else:
                N, W = [0], [0]
                for t, w in zip((int(x) for x in ticks.tolist()), (int(x) for x in weights.tolist())):
                    N.append(N[-1] + t * w)
                    W.append(W[-1] + w)
            self._vwap_sums = (N, W)
        return self._vwap_sums

    def count_before(self, T: int) -> int:
        """How many bars have m < T. The bars are in time order, so they are the first that many."""
        return int(self.minute.searchsorted(T, side="left"))

    def window(self, F: int, T: int) -> slice:
        """The bars with F <= m < T, as a slice of the arrays (an empty slice when there are none)."""
        return slice(self.count_before(F), self.count_before(T))


class Session:
    """One session of the instrument: its row of the daily record (prices rounded to 4 decimals; None where the record
    holds nothing) and, when it is a whole minute session, its bars (None otherwise)."""

    __slots__ = ("date", "closing_minute", "daily_open", "daily_high", "daily_low", "daily_close", "daily_volume", "bars", "bar_volumes_usable", "holes",
                 "trading_day_of_month", "trading_days_left_in_month")


def _number(x) -> Optional[float]:
    """A stored number, or None where the store holds a null (a null arrives from Polars as NaN)."""
    if x is None:
        return None
    x = float(x)
    return None if math.isnan(x) else x


def _read_sessions(store: MarketStore, symbol: str) -> list[Session]:
    """The daily record D of the instrument, one Session per row, with the bars of every whole minute session."""
    daily = store.read_daily(symbol)
    close = pl.col("close").cast(pl.Float64)
    daily = daily.filter(close.is_not_null() & close.is_not_nan()).sort("date")  # rows with a null close are dropped
    days = daily["date"].to_list()
    # every stored price is rounded to 4 decimals when it is loaded, before anything is derived from it
    price = {name: np.round(daily[name].cast(pl.Float64).to_numpy(), 4) for name in ("open", "high", "low", "close")}
    volume = daily["volume"].cast(pl.Float64).to_numpy()
    sessions: list[Session] = []
    for k, day in enumerate(days):
        s = Session()
        s.date = day
        closing = cal.session_close_time(day)
        s.closing_minute = closing.hour * 60 + closing.minute  # C(d): 960, or 780 on an early close
        s.daily_open, s.daily_high = _number(price["open"][k]), _number(price["high"][k])
        s.daily_low, s.daily_close = _number(price["low"][k]), _number(price["close"][k])
        s.daily_volume = _number(volume[k])
        s.bars = None
        s.bar_volumes_usable = False
        s.holes = []
        sessions.append(s)
    # a daily volume that cannot be right has no value: 20 times it is below the median of the volumes of the 21 sessions
    # i - 10 .. i + 10 (those that exist and have one, its own included)
    stored = [s.daily_volume for s in sessions]
    for k, s in enumerate(sessions):
        around = [v for v in stored[max(0, k - 10):k + 11] if v is not None]
        if s.daily_volume is not None and around and s.daily_volume * 20 < statistics.median(around):
            s.daily_volume = None
    # the place of each session in its exchange month, counted day by day on the calendar (not over D, which may hold only
    # part of the first and the latest month): 1 for the month's first trading day, 0 left for its last; none for a date
    # that is not a trading day
    for s in sessions:
        s.trading_day_of_month = s.trading_days_left_in_month = None
        if not cal.is_trading_day(s.date):
            continue
        before = after = 0
        day = s.date.replace(day=1)
        while day.month == s.date.month:
            if day != s.date and cal.is_trading_day(day):
                if day < s.date:
                    before += 1
                else:
                    after += 1
            day += timedelta(days=1)
        s.trading_day_of_month, s.trading_days_left_in_month = before + 1, after
    _attach_bars(store, symbol, sessions)
    return sessions


def _attach_bars(store: MarketStore, symbol: str, sessions: list[Session]) -> None:
    """Give every whole minute session its bars. A bar with a null open, high, low or close is dropped before anything
    else and a null volume counts as 0; a bar belongs to the session of its New York date; only bars with
    570 <= m < C(d) are used; the session is whole when, of those, the first has m <= 585 and the last m + 1 >= C(d) - 15."""
    frame = store.read_minutes(symbol)
    if frame.height == 0:
        return
    frame = frame.drop_nulls(["ts", "open", "high", "low", "close"]).sort("ts")
    if frame.height == 0:
        return
    new_york = frame["ts"].dt.convert_time_zone(S.NY)
    day_number = new_york.dt.date().cast(pl.Int32).to_numpy()  # days since 1970-01-01, New York date
    minute = (new_york.dt.hour().cast(pl.Int32) * 60 + new_york.dt.minute().cast(pl.Int32)).to_numpy()
    open_, high, low, close = (np.round(frame[name].cast(pl.Float64).to_numpy(), 4) for name in ("open", "high", "low", "close"))
    volume = np.nan_to_num(frame["volume"].cast(pl.Float64).to_numpy(), nan=0.0)
    is_price = np.isfinite(open_) & np.isfinite(high) & np.isfinite(low) & np.isfinite(close)  # a NaN is a null too
    index_of = {s.date: k for k, s in enumerate(sessions)}
    # the frame is in time order, so the bars of one New York date are one run of rows
    run_starts = [0] + (np.flatnonzero(np.diff(day_number)) + 1).tolist() + [len(day_number)]
    for a, b in zip(run_starts, run_starts[1:]):
        k = index_of.get(EPOCH + timedelta(days=int(day_number[a])))
        if k is None:
            continue  # bars of a date that is not a session of the instrument
        s = sessions[k]
        m = minute[a:b]
        used = (m >= OPEN) & (m < s.closing_minute) & is_price[a:b]
        if not used.any():
            continue
        m = m[used]
        if m[0] <= 585 and m[-1] + 1 >= s.closing_minute - 15:
            s.bars = Bars(m.astype(np.int64), open_[a:b][used], high[a:b][used], low[a:b][used], close[a:b][used], volume[a:b][used])
            # the bars' volumes are not used when their sum is more than 1.5 times the daily volume (unchecked without one)
            s.bar_volumes_usable = s.daily_volume is None or not math.fsum(s.bars.volume.tolist()) > 1.5 * s.daily_volume
            s.holes = _holes_of(s)


def _holes_of(s: Session) -> list[tuple[int, int]]:
    """Section 2, holes: the runs of HOLE_MINUTES or more consecutive minutes x between the session's first bar and its last
    at which it has no bar, a minute of a market-wide halt counting as one that has (nothing traded, so no bar is the truth). Each run as
    (its first minute, the minute after its last). Only on a session with a bar in at least DENSE_SHARE of its minutes."""
    present = set(int(x) for x in s.bars.minute.tolist())
    if len(present) < DENSE_SHARE * (s.closing_minute - OPEN):
        return []  # a sparse session: a minute without a bar is a minute without a trade
    halt = MARKET_WIDE_HALTS.get(s.date)
    if halt is not None:
        start, end = halt.split("-")
        first = int(start[:2]) * 60 + int(start[3:])
        last = int(end[:2]) * 60 + int(end[3:])
        present.update(range(first, last + 1))
    # only between the first bar and the last: the minutes before and after them are what the whole-session rule allows
    first_bar, last_bar = int(s.bars.minute[0]), int(s.bars.minute[-1])
    holes, run_start = [], None
    for x in range(first_bar, last_bar + 1):
        missing = x not in present
        if missing and run_start is None:
            run_start = x
        elif not missing and run_start is not None:
            if x - run_start >= HOLE_MINUTES:
                holes.append((run_start, x))
            run_start = None
    return holes


def _read_vol_index(store: MarketStore, symbol: str) -> dict:
    """The volatility index's daily record: {date: {"open": .., "high": .., "low": .., "close": ..}}, rounded like every
    stored price; a null field is None (a row whose requested field is null gives no value)."""
    frame = store.read_daily(symbol)
    fields = {name: np.round(frame[name].cast(pl.Float64).to_numpy(), 4) for name in ("open", "high", "low", "close")}
    return {day: {name: _number(column[k]) for name, column in fields.items()} for k, day in enumerate(frame["date"].to_list())}


# ---------------------------------------------------------------------------- what was loaded, kept for the process
_LOADED: dict = {}  # (what, store root, symbol) -> (the files it was read from with their sizes and times, the loaded data)


def clear_cache() -> None:
    """Forget everything loaded from any store."""
    _LOADED.clear()


def _files_read(store: MarketStore, symbol: str) -> tuple:
    """Every file `read_daily(symbol)` and `read_minutes(symbol)` open, each with its size and modification time."""
    found = []
    for resolution in ("1d", "1m"):
        for key in store.datasets(symbol, "underlying", res=resolution):
            folder = store.dataset_dir(key) / "data"
            if not folder.exists():
                continue
            files = [folder / "daily.parquet"] if resolution == "1d" else [f for f in folder.glob("*.parquet") if f.stem.isdigit()]
            for f in sorted(files):
                if f.exists():
                    stat = f.stat()
                    found.append((str(f), stat.st_size, stat.st_mtime_ns))
    return tuple(found)


def _loaded(what: str, store: MarketStore, symbol: str, read: Callable):
    key = (what, str(store.root.resolve()), symbol)
    files = _files_read(store, symbol)
    held = _LOADED.get(key)
    if held is None or held[0] != files:
        held = (files, read(store, symbol))
        _LOADED[key] = held
    return held[1]


# ============================================================================ comparing and rounding (section 1)
def _round4(x: float) -> float:
    """How a price level is rounded: like a stored price."""
    return float(np.round(x, 4))


def _vwap_value(N: int, D: int) -> float:
    """Section 3, row `vwap` (and section 1, "Rounding"): N / D in ten-thousandths, rounded to the nearest whole
    number in exact integer arithmetic, an exact tie (2 * (N mod D) == D) going to the even one; then / 10000.
    D > 0 (every weight is at least 1), so divmod floors and 0 <= N mod D < D, whatever the sign of N."""
    q, r = divmod(N, D)
    if 2 * r > D or (2 * r == D and q % 2 == 1):
        q += 1
    return q / 10000  # int / int is correctly rounded: the nearest float to the 4-decimal value


def _six(x):
    """What a comparison is decided on: the number (or the array of numbers) rounded to 6 decimals."""
    return np.round(x, 6)


def _compare(a: float, op: str, b: float) -> bool:
    """`a op b`, decided on numpy.round(a, 6) and numpy.round(b, 6)."""
    a, b = _six(a), _six(b)
    if op == ">":
        return bool(a > b)
    if op == ">=":
        return bool(a >= b)
    if op == "<":
        return bool(a < b)
    if op == "<=":
        return bool(a <= b)
    if op == "==":
        return bool(a == b)
    if op == "!=":
        return bool(a != b)
    raise ValueError(f"unknown comparison {op!r}")


def _reaches(side: str, high, low, level: float):
    """Section 4: whether an observation with this high and this low meets the event at level L. Given arrays it
    answers for every observation at once."""
    if side == "at_or_above":
        return _six(high) >= _six(level)
    if side == "above":
        return _six(high) > _six(level)
    if side == "at_or_below":
        return _six(low) <= _six(level)
    if side == "below":
        return _six(low) < _six(level)
    raise ValueError(f"unknown side {side!r}")


_NOT_YET = object()  # in the memo of truths, where None already means "unknown"
_PERIOD_UNITS = ("week", "month", "quarter", "year")


def _period_number(d: date, unit: str) -> int:
    """The calendar period holding date d, as a whole number that grows by one from each period to the next: a week runs
    from Monday to Sunday (0001-01-01 was a Monday), then months, quarters and years."""
    if unit == "week":
        return (d.toordinal() - 1) // 7
    if unit == "month":
        return d.year * 12 + d.month - 1
    if unit == "quarter":
        return d.year * 4 + (d.month - 1) // 3
    if unit == "year":
        return d.year
    raise ValueError(f"unknown calendar period {unit!r}")


# ============================================================================ sections 2 to 5: one session at a time
class Interpreter:
    """Values and conditions of a plan for the sessions of one instrument. Everything is asked for one session `i` (an
    index into the daily record) and remembered, so a part of the plan is worked out once per session however often it
    is used (a streak or a rolling window asks for the same sessions again and again)."""

    def __init__(self, sessions: list[Session], vol_rows: Callable[[], dict]):
        self.sessions = sessions
        self._vol_rows = vol_rows  # read only if the plan uses the volatility index
        self._vol: Optional[dict] = None
        self._value_memo: dict = {}
        self._truth_memo: dict = {}
        self._moment_memo: dict = {}
        self._zone_memo: dict = {}
        self._run_memo: dict = {}
        self._seen_memo: dict = {}
        self._period_memo: dict = {}
        self._dates_memo: dict = {}
        self._value_rules = {
            "number": self._number, "open": self._session_value, "high": self._session_value, "low": self._session_value,
            "close": self._session_value, "volume": self._session_value, "price": self._price, "highest": self._extreme,
            "lowest": self._extreme, "vwap": self._vwap, "volume_between": self._volume_between, "change": self._change,
            "level": self._level, "math": self._math, "vix": self._vix_value, "clock": self._clock, "time_of": self._time_of,
            "first_time": self._first_time, "streak": self._streak, "rolling": self._rolling, "calendar": self._calendar,
            "period_close": self._period_close,
        }
        self._truth_rules = {
            "compare": self._compare, "between": self._between, "all": self._all, "any": self._any, "not": self._not,
            "weekday": self._weekday, "month": self._month, "on_day": self._on_day, "touches": self._touches, "before": self._before,
            "dates": self._dates,
        }

    # ------------------------------------------------------------------------ sessions
    def exists(self, j: int) -> bool:
        """Session j is a row of the daily record ("day k from session i" has no value when it is not)."""
        return 0 <= j < len(self.sessions)

    def iso(self, i: int) -> str:
        return self.sessions[i].date.isoformat()

    def session_open(self, j: int) -> Optional[float]:
        """`open`: the first bar's open on a whole minute session, else the daily record's open."""
        s = self.sessions[j]
        if s.bars is not None:
            return float(s.bars.open[0])
        return s.daily_open

    def session_close(self, j: int) -> Optional[float]:
        """`close`: the daily record's close (never null: rows with a null close are not sessions)."""
        return self.sessions[j].daily_close

    def session_high(self, j: int) -> Optional[float]:
        """`high`: on a whole minute session the highest bar high together with the session's close; else the daily
        record's high."""
        s = self.sessions[j]
        if s.bars is None:
            return s.daily_high
        return max(float(s.bars.high.max()), s.daily_close)

    def session_low(self, j: int) -> Optional[float]:
        """`low`: on a whole minute session the lowest bar low together with the session's close; else the daily
        record's low."""
        s = self.sessions[j]
        if s.bars is None:
            return s.daily_low
        return min(float(s.bars.low.min()), s.daily_close)

    # ------------------------------------------------------------------------ section 2: a moment of a session
    def moment(self, at: S.At, j: int) -> Optional[int]:
        """The New York minute of day T that a moment resolves to on session j, or None when it resolves to nothing."""
        key = (id(at), j)
        if key in self._moment_memo:
            return self._moment_memo[key]
        s = self.sessions[j]
        C = s.closing_minute
        if at.anchor == "open":
            T = OPEN + at.minutes
        elif at.anchor == "close":
            T = C + at.minutes
        elif at.anchor is not None:
            raise ValueError(f'a moment anchored at "{at.anchor}" cannot be calculated in a study: give a clock time, "open" or "close"')
        else:
            hh, mm = int(at.clock[:2]), int(at.clock[3:5])
            if at.zone == S.NY:
                T = 60 * hh + mm
            else:
                # the wall-clock time in that zone on the local date for which the moment falls on New York date d.
                # (Two local dates can do so only when both moments lie outside every session; then none is kept.)
                inside = [t for t in self._new_york_minutes(hh, mm, at.zone, s.date) if OPEN <= t <= C]
                T = inside[0] if inside else None
        if T is not None and (T < OPEN or T > C):
            T = None  # outside the session: it resolves to nothing
        self._moment_memo[key] = T
        return T

    def _new_york_minutes(self, hh: int, mm: int, zone: str, d: date) -> list[int]:
        """The New York minute of day of the wall-clock time hh:mm in `zone` on each local date (d - 1, d, d + 1) for
        which that moment falls on New York date d. A wall-clock time that does not exist, or occurs twice, on a day the
        zone changes its clocks is taken as zoneinfo takes it by default (fold=0)."""
        key = (hh, mm, zone, d)
        if key not in self._zone_memo:
            found = []
            for local_date in (d - timedelta(days=1), d, d + timedelta(days=1)):
                there = datetime(local_date.year, local_date.month, local_date.day, hh, mm, tzinfo=ZoneInfo(zone), fold=0)
                here = there.astimezone(NEW_YORK)
                if here.date() == d:
                    found.append(here.hour * 60 + here.minute)
            self._zone_memo[key] = found
        return self._zone_memo[key]

    def window(self, j: int, start: S.At, end: S.At) -> Optional[tuple[int, int]]:
        """(F, T) of a window on session j when it exists (both moments resolve and F < T), else None."""
        F, T = self.moment(start, j), self.moment(end, j)
        if F is None or T is None or not F < T:
            return None
        return F, T

    def observations(self, j: int, F: int, T: int) -> tuple:
        """The observations of the window F..T on whole minute session j, in time order, as three arrays (minute, high,
        low): the bars with F <= m < T and, when T is the close, the session's close as one more observation at minute
        C(d) - 1, merged into the bar at that minute if there is one (its high raised and its low lowered to contain
        the close)."""
        key = (j, F, T)
        held = self._seen_memo.get(key)
        if held is not None:
            return held
        s = self.sessions[j]
        bars = s.bars
        inside = bars.window(F, T)
        minutes, highs, lows = bars.minute[inside], bars.high[inside], bars.low[inside]
        if T == s.closing_minute:
            last, close = s.closing_minute - 1, s.daily_close
            if minutes.size and minutes[-1] == last:
                highs, lows = highs.copy(), lows.copy()
                highs[-1], lows[-1] = max(highs[-1], close), min(lows[-1], close)
            else:
                minutes = np.append(minutes, last)
                highs, lows = np.append(highs, close), np.append(lows, close)
        held = (minutes, highs, lows)
        self._seen_memo[key] = held
        return held

    def price_at(self, j: int, T: int) -> Optional[float]:
        """The `price` of session j at the resolved minute T. T == 570: its open. T is the close: its close. Otherwise
        (whole minute session only) the close of the last bar with m < T; no value if there is none."""
        s = self.sessions[j]
        if T == OPEN:
            return self.session_open(j)
        if T == s.closing_minute:
            return self.session_close(j)
        if s.bars is None:
            return None
        if any(a <= T - 1 < b for a, b in s.holes):
            return None  # minute T - 1 has no bar and lies in a hole: the last bar before T is not the price at T
        n = s.bars.count_before(T)
        return float(s.bars.close[n - 1]) if n else None

    def hole_start(self, j: int, F: int, T: int) -> Optional[int]:
        """The first minute of the window F..T that lies in a hole of session j, or None when no hole reaches into it."""
        starts = [max(a, F) for a, b in self.sessions[j].holes if a < T and b > F]
        return min(starts) if starts else None

    def hidden_by_hole(self, j: int, F: int, T: int, *found: Optional[int]) -> bool:
        """Whether a hole of the window comes before the earliest event found (or the window has a hole and no event was
        found): what happened first might then have happened in the minutes without data."""
        h = self.hole_start(j, F, T)
        if h is None:
            return False
        seen = [m for m in found if m is not None]
        return not seen or h < min(seen)

    # ------------------------------------------------------------------------ section 3: values
    def value(self, node, i: int) -> Optional[float]:
        """The number a value has for session i, or None when it has no value. A `day` k on the node moves it, all of
        it, to session i + k; it has no value when that session does not exist."""
        key = (id(node), i)
        if key in self._value_memo:
            return self._value_memo[key]
        j = i + getattr(node, "day", 0)
        v = self._value_rules[node.type](node, j) if self.exists(j) else None
        self._value_memo[key] = v
        return v

    # Every rule from here on is given the session `j` the node is looked at from: its own `day` is already applied.
    def _number(self, node: S.Number, j: int) -> Optional[float]:
        return float(node.value)  # the constant

    def _session_value(self, node: S.SessionValue, j: int) -> Optional[float]:
        if node.type == "open":
            return self.session_open(j)
        if node.type == "close":
            return self.session_close(j)
        if node.type == "high":
            return self.session_high(j)
        if node.type == "low":
            return self.session_low(j)
        return self.sessions[j].daily_volume  # `volume`: the daily record's volume

    def _price(self, node: S.Price, j: int) -> Optional[float]:
        T = self.moment(node.at, j)
        if T is None:
            return None
        return self.price_at(j, T)

    def _extreme(self, node: S.Extreme, j: int) -> Optional[float]:
        """`highest`, `lowest` from F to T: the window must exist."""
        s = self.sessions[j]
        window = self.window(j, node.from_, node.to)
        if window is None:
            return None
        F, T = window
        highest = node.type == "highest"
        if F == OPEN and T == s.closing_minute:
            return self.session_high(j) if highest else self.session_low(j)
        if s.bars is None:
            return None  # whole minute session only
        _, highs, lows = self.observations(j, F, T)
        if highs.size == 0:
            return None  # the window has no observation
        return float(highs.max()) if highest else float(lows.min())

    def _vwap(self, node: S.Vwap, j: int) -> Optional[float]:
        bars = self.sessions[j].bars
        if bars is None or not self.sessions[j].bar_volumes_usable:
            return None  # whole minute session only, with bar volumes that can be used
        T = self.moment(node.at, j)
        if T is None:
            return None
        n = bars.count_before(T)  # the bars with m < T
        if n == 0:
            return None
        sums_n, sums_w = bars.vwap_sums()
        return _vwap_value(sums_n[n], 3 * sums_w[n])

    def _volume_between(self, node: S.WindowVolume, j: int) -> Optional[float]:
        bars = self.sessions[j].bars
        if bars is None or not self.sessions[j].bar_volumes_usable:
            return None  # whole minute session only, with bar volumes that can be used
        window = self.window(j, node.from_, node.to)
        if window is None:
            return None  # the window must exist
        F, T = window
        return float(math.fsum(bars.volume[bars.window(F, T)].tolist()))  # the summed volume of the bars with F <= m < T; 0 for none

    def _change(self, node: S.Change, j: int) -> Optional[float]:
        start, end = self.value(node.from_, j), self.value(node.to, j)
        if start is None or end is None:
            return None
        if node.unit == "points":
            return end - start
        if start == 0:
            return None
        return (end / start - 1) * 100

    def _level(self, node: S.Level, j: int) -> Optional[float]:
        base = self.value(node.base, j)
        if base is None:
            return None
        if node.percent is not None:
            return _round4(base * (1 + node.percent / 100))
        return _round4(base + node.points)

    def _math(self, node: S.Math, j: int) -> Optional[float]:
        numbers = [self.value(part, j) for part in node.of]
        if any(x is None for x in numbers):
            return None  # no value if any input has none
        op = node.op
        if op == "add":
            total = numbers[0]
            for x in numbers[1:]:
                total = total + x
            return total
        if op == "multiply":
            product = numbers[0]
            for x in numbers[1:]:
                product = product * x
            return product
        if op == "min":
            return min(numbers)
        if op == "max":
            return max(numbers)
        if op == "subtract":
            return numbers[0] - numbers[1]
        if op == "divide":
            return None if numbers[1] == 0 else numbers[0] / numbers[1]
        if op == "abs":
            return abs(numbers[0])
        if op == "negate":
            return -numbers[0]
        raise ValueError(f"unknown arithmetic {op!r}")

    def _vix_value(self, node: S.Vix, j: int) -> Optional[float]:
        """The volatility index's daily row whose date is the date of session j of the instrument; no value when there
        is no such row or its field is null."""
        if self._vol is None:
            self._vol = self._vol_rows()
        row = self._vol.get(self.sessions[j].date)
        return None if row is None else row[node.field]

    def _clock(self, node: S.Clock, j: int) -> Optional[float]:
        T = self.moment(node.at, j)
        return None if T is None else float(T)

    def _time_of(self, node: S.TimeOf, j: int) -> Optional[float]:
        """The minute of the first of the window's observations whose high equals the highest high among them (low,
        lowest). When T is the close the closing price is one of them, at the last minute."""
        if self.sessions[j].bars is None:
            return None  # whole minute session only
        window = self.window(j, node.from_, node.to)
        if window is None:
            return None  # the window must exist
        minutes, highs, lows = self.observations(j, *window)
        prices = highs if node.what == "high" else lows
        if prices.size == 0:
            return None
        extreme = prices.max() if node.what == "high" else prices.min()
        first = int(np.flatnonzero(_six(prices) == _six(extreme))[0])
        return float(minutes[first])

    def level_of(self, event, j: int) -> Optional[float]:
        """The level L of an event (or of `touches`): a value of session j, rounded to 4 decimals."""
        level = self.value(event.level, j)
        return None if level is None else _round4(level)

    def first_minute(self, j: int, F: int, T: int, side: str, level: float) -> Optional[int]:
        """The minute of the first of the window's observations at which the event holds, or None when it never does."""
        minutes, highs, lows = self.observations(j, F, T)
        holds = np.flatnonzero(_reaches(side, highs, lows, level))
        return int(minutes[holds[0]]) if holds.size else None

    def _first_time(self, node: S.FirstTime, j: int) -> Optional[float]:
        if self.sessions[j].bars is None:
            return None  # whole minute session only
        window = self.window(j, node.from_, node.to)
        if window is None:
            return None  # the window must exist
        level = self.level_of(node.event, j)  # worked out for the session the node is looked at from
        if level is None:
            return None
        m = self.first_minute(j, *window, node.event.side, level)
        if self.hidden_by_hole(j, *window, m):
            return None
        return None if m is None else float(m)

    def _streak(self, node: S.Streak, i: int) -> Optional[float]:
        """With c[j] the truth of X looked at from session j: the number of consecutive sessions j = i + e, i + e - 1, ...
        with c[j] true, stopping at the first that is false or unknown or before the first session."""
        j = i + node.ending_day
        if not self.exists(j):
            return None
        return float(self._run_ending_at(node.of, j))

    def _run_ending_at(self, condition, j: int) -> int:
        """How many sessions in a row, ending with session j and counting back, the condition is true. The run ending at
        j is one longer than the run ending at j - 1 when c[j] is true and 0 otherwise, so each is remembered."""
        memo, name = self._run_memo, id(condition)
        k = j
        while k >= 0 and (name, k) not in memo:  # walk back to a session whose run is known, or to one that ends the run
            if self.truth(condition, k) is not True:
                memo[(name, k)] = 0  # false or unknown: the run stops here
                break
            k -= 1
        run = memo[(name, k)] if k >= 0 else 0  # before the first session there is nothing
        for later in range(k + 1, j + 1):  # every session walked over was true
            run += 1
            memo[(name, later)] = run
        return run

    def _rolling(self, node: S.Rolling, i: int) -> Optional[float]:
        """The statistic of v looked at from each of the sessions i + e - n + 1 ... i + e."""
        last = i + node.ending_day
        first = last - node.sessions + 1
        if not self.exists(first) or not self.exists(last):
            return None  # one of those sessions does not exist
        numbers = []
        for j in range(first, last + 1):
            v = self.value(node.value, j)
            if v is None:
                return None  # one of the n values is missing
            numbers.append(v)
        a = np.array(numbers, dtype=float)
        if node.stat == "mean":
            return float(a.mean())
        if node.stat == "max":
            return float(a.max())
        if node.stat == "min":
            return float(a.min())
        if node.stat == "sum":
            return float(a.sum())
        if node.stat == "median":
            return float(np.median(a))
        if node.stat == "std":
            return float(a.std(ddof=1))  # sample standard deviation, n - 1
        raise ValueError(f"unknown statistic {node.stat!r}")

    def _calendar(self, node: S.Calendar, j: int) -> Optional[float]:
        s = self.sessions[j]
        if node.field == "weekday":
            return float(s.date.isoweekday())  # 1 Monday to 5 Friday
        if node.field == "month":
            return float(s.date.month)
        if node.field == "year":
            return float(s.date.year)
        if node.field == "day_of_month":
            return float(s.date.day)
        if node.field == "quarter":
            return float((s.date.month - 1) // 3 + 1)
        if node.field == "trading_day_of_month":
            return None if s.trading_day_of_month is None else float(s.trading_day_of_month)
        if node.field == "trading_days_left_in_month":
            return None if s.trading_days_left_in_month is None else float(s.trading_days_left_in_month)
        raise ValueError(f"unknown calendar field {node.field!r}")

    def _period_close(self, node: S.PeriodClose, i: int) -> Optional[float]:
        """With P the calendar period holding the date of session i and Q the period `offset` periods after P: the close
        of the last session of D dated in Q, provided D has a session dated after the end of Q."""
        last_in, latest = self._periods(node.unit)
        Q = _period_number(self.sessions[i].date, node.unit) + node.offset
        if Q not in last_in or not latest > Q:
            return None  # no session in Q, or Q has not ended in the stored history
        return self.session_close(last_in[Q])

    def _periods(self, unit: str) -> tuple[dict, int]:
        """For one calendar unit: {period: index of its last session in D} and the period of D's last session."""
        if unit not in self._period_memo:
            last_in = {}
            for k, s in enumerate(self.sessions):
                last_in[_period_number(s.date, unit)] = k  # D is in date order: the last one written wins
            latest = _period_number(self.sessions[-1].date, unit) if self.sessions else -1
            self._period_memo[unit] = (last_in, latest)
        return self._period_memo[unit]

    # ------------------------------------------------------------------------ section 5: conditions
    def truth(self, node, i: int) -> Optional[bool]:
        """True or False, or None when the condition is unknown for session i. A `day` k on the node (and the `day` of an
        `on_day`) moves it to session i + k; it is unknown when that session does not exist."""
        key = (id(node), i)
        t = self._truth_memo.get(key, _NOT_YET)
        if t is _NOT_YET:
            j = i + getattr(node, "day", 0)
            t = self._truth_rules[node.type](node, j) if self.exists(j) else None
            self._truth_memo[key] = t
        return t

    def known(self, node, i: int) -> bool:
        """Whether every condition inside `node`, looked at from session i, has a truth (section 6): an `all`, `any` or
        `not` is known when each of its parts is, whatever its own three-valued truth; an `on_day` when its condition is
        known from session i + k, which must exist; any other condition when its truth is not unknown."""
        if node.type in ("all", "any"):
            return all(self.known(part, i) for part in node.of)
        if node.type == "not":
            return self.known(node.of, i)
        if node.type == "on_day":
            j = i + node.day
            return self.exists(j) and self.known(node.condition, j)
        return self.truth(node, i) is not None

    def _compare(self, node: S.Compare, j: int) -> Optional[bool]:
        left, right = self.value(node.left, j), self.value(node.right, j)
        if left is None or right is None:
            return None
        return _compare(left, node.op, right)

    def _between(self, node: S.Between, j: int) -> Optional[bool]:
        v, low, high = self.value(node.value, j), self.value(node.low, j), self.value(node.high, j)
        if v is None or low is None or high is None:
            return None
        return _compare(low, "<=", v) and _compare(v, "<=", high)

    def _all(self, node: S.All, j: int) -> Optional[bool]:
        parts = [self.truth(part, j) for part in node.of]
        if any(t is False for t in parts):
            return False
        if any(t is None for t in parts):
            return None
        return True

    def _any(self, node: S.AnyOf, j: int) -> Optional[bool]:
        parts = [self.truth(part, j) for part in node.of]
        if any(t is True for t in parts):
            return True
        if any(t is None for t in parts):
            return None
        return False

    def _not(self, node: S.Not, j: int) -> Optional[bool]:
        t = self.truth(node.of, j)
        return None if t is None else not t

    def _weekday(self, node: S.Weekday, j: int) -> Optional[bool]:
        day = self.sessions[j].date.weekday()  # 0 Monday
        return day < 5 and S.WEEKDAYS[day] in node.days

    def _month(self, node: S.Month, j: int) -> Optional[bool]:
        return self.sessions[j].date.month in node.months

    def _on_day(self, node: S.OnDay, j: int) -> Optional[bool]:
        return self.truth(node.condition, j)  # the truth of X looked at from session i + k

    def _dates(self, node: S.Dates, j: int) -> Optional[bool]:
        listed = self._dates_memo.get(id(node))
        if listed is None:
            listed = self._dates_memo[id(node)] = set(node.dates)
        return self.sessions[j].date in listed

    def _touches(self, node: S.Touches, j: int) -> Optional[bool]:
        s = self.sessions[j]
        window = self.window(j, node.from_, node.to)
        if window is None:
            return None  # the window does not exist
        level = self.level_of(node, j)
        if level is None:
            return None  # the level has no value
        F, T = window
        if s.bars is not None:
            _, highs, lows = self.observations(j, F, T)
            if _reaches(node.side, highs, lows, level).any():
                return True
            if self.hole_start(j, F, T) is not None:
                return None  # not seen, but the window has minutes without data: unknown, not false
            return False  # false also when the window holds no observation (and has no hole)
        # a session without minute bars: only the whole session can be answered, from the daily record's high or low
        if F == OPEN and T == s.closing_minute:
            extreme = s.daily_high if node.side in ABOVE_SIDES else s.daily_low
            if extreme is None:
                return None
            return bool(_reaches(node.side, extreme, extreme, level))
        return None

    def _before(self, node: S.Before, j: int) -> Optional[bool]:
        if self.sessions[j].bars is None:
            return None  # whole minute session only (else unknown)
        window = self.window(j, node.from_, node.to)
        if window is None:
            return None  # the window does not exist
        first_level, second_level = self.level_of(node.first, j), self.level_of(node.second, j)
        if first_level is None or second_level is None:
            return None  # a condition on a null is unknown, never false
        t1 = self.first_minute(j, *window, node.first.side, first_level)
        t2 = self.first_minute(j, *window, node.second.side, second_level)
        if self.hidden_by_hole(j, *window, t1, t2):
            return None  # a hole before the earlier of the two: either could have come first inside it
        if t1 is None:
            return False  # `first` never holds
        if t2 is None or t1 < t2:
            return True  # `second` never holds, or `first` came in an earlier minute
        if t1 == t2:
            return None  # both at the same minute: their order is unknown
        return False  # t2 < t1


# ============================================================================ section 6: which sessions, and what is reported
class Chosen:
    """The sessions of one study (the top level, one group, or one group of a split), as indices: those of its period,
    the selected ones and the not evaluable ones; the evaluable ones are the period's less the not evaluable."""

    __slots__ = ("in_period", "selected", "not_evaluable")

    def __init__(self, in_period: list[int], selected: list[int], not_evaluable: list[int]):
        self.in_period, self.selected, self.not_evaluable = in_period, selected, not_evaluable

    def evaluable(self) -> list[int]:
        left_out = set(self.not_evaluable)
        return [i for i in self.in_period if i not in left_out]

    def only(self, keep: set) -> "Chosen":
        """The same study as if the period held only the sessions in `keep`."""
        return Chosen([i for i in self.in_period if i in keep], [i for i in self.selected if i in keep],
                      [i for i in self.not_evaluable if i in keep])


def _choose(calc: Interpreter, period: S.Period, where: list) -> tuple[Chosen, list[dict]]:
    """The sessions of the period, the count of every condition over them, the sessions that are not evaluable (some
    condition, at any depth, has no value: even an `any` that is true through one part, because a session kept for the part
    that could be checked and dropped when it was false would choose the sessions by that part alone) and the selected
    sessions (evaluable, and every condition true)."""
    in_period = [i for i, s in enumerate(calc.sessions)
                 if (period.start is None or s.date >= period.start) and (period.end is None or s.date <= period.end)]
    counts = [{"true": 0, "false": 0, "unknown": 0, "cumulative_true": 0} for _ in where]
    selected, not_evaluable = [], []
    for i in in_period:
        truths = [calc.truth(condition, i) for condition in where]
        checked = [calc.known(condition, i) for condition in where]
        all_so_far = True
        for count, t, ok in zip(counts, truths, checked):
            count["true" if t is True else "false" if t is False else "unknown"] += 1
            all_so_far = all_so_far and t is True and ok
            if all_so_far:
                count["cumulative_true"] += 1  # this condition and every one written before it, each fully checked
        if not all(checked):
            not_evaluable.append(i)  # some condition has a part with no value: whether it would be chosen is not known
        elif all(t is True for t in truths):
            selected.append(i)
    return Chosen(in_period, selected, not_evaluable), counts


def _block(calc: Interpreter, chosen: Chosen, counts: list[dict], measure) -> dict:
    """What section 8 reports for one study (the top level, or one group)."""
    in_period = chosen.in_period
    return {
        "sessions": {"in_period": len(in_period),
                     "first": calc.iso(in_period[0]) if in_period else None,
                     "last": calc.iso(in_period[-1]) if in_period else None,
                     "with_minute_bars": sum(1 for i in in_period if calc.sessions[i].bars is not None)},
        "conditions": counts,
        "selected": [calc.iso(i) for i in chosen.selected],
        "not_evaluable": [calc.iso(i) for i in chosen.not_evaluable],
        "measure": _measure(calc, measure, chosen),
    }


def _measure(calc: Interpreter, measure, chosen: Chosen) -> dict:
    """The measurement over the selected sessions of `chosen`; a baseline is over its evaluable sessions, and `count`
    reports its own sessions."""
    selected = chosen.selected
    if measure.type == "frequency":
        return _frequency(calc, measure, selected, chosen.evaluable())
    if measure.type == "statistics":
        return _statistics(calc, measure, selected, chosen.evaluable())
    if measure.type == "time_distribution":
        return _time_distribution(calc, measure, selected)
    if measure.type == "path":
        return _path(calc, measure, selected)
    if measure.type == "race":
        return _race(calc, measure, selected)
    if measure.type == "rows":
        return _rows(calc, measure, selected)
    if measure.type == "count":
        evaluable = len(chosen.in_period) - len(chosen.not_evaluable)
        return {"type": "count", "selected": len(selected), "in_period": len(chosen.in_period), "not_evaluable": len(chosen.not_evaluable),
                "evaluable": evaluable, "percent": 100 * len(selected) / evaluable if evaluable else None}
    raise ValueError(f"unknown measure {measure.type!r}")


def _frequency(calc: Interpreter, measure: S.Frequency, selected: list[int], evaluable: list[int]) -> dict:
    hits, misses, unknown = [], [], []
    for i in selected:
        t = calc.truth(measure.outcome, i)
        (hits if t is True else misses if t is False else unknown).append(calc.iso(i))
    k, n = len(hits), len(hits) + len(misses)  # k: outcome true; n: outcome true or false
    base_k = base_n = 0  # the same over every evaluable session of the period, selected or not
    for i in evaluable:
        t = calc.truth(measure.outcome, i)
        if t is True:
            base_k += 1
        if t is not None:
            base_n += 1
    return {"type": "frequency", "k": k, "n": n, "percent": 100 * k / n if n else None, "hits": hits, "misses": misses, "unknown": unknown,
            "baseline": {"k": base_k, "n": base_n, "percent": 100 * base_k / base_n if base_n else None}}


def _plain(x: float) -> str:
    """A number as a key or in a label: repr of the float, stripped of a trailing ".0"."""
    text = repr(float(x))
    return text[:-2] if text.endswith(".0") else text


def _statistics(calc: Interpreter, measure: S.Statistics, selected: list[int], evaluable: list[int]) -> dict:
    values, no_value = [], 0
    for i in selected:
        v = calc.value(measure.value, i)
        if v is None:
            no_value += 1  # counted apart
        else:
            values.append([calc.iso(i), v])
    a = np.array([v for _, v in values], dtype=float)
    n = len(a)
    rounded = _six(a)  # the shares above, below and equal to zero are taken after rounding to 6 decimals
    base = np.array([v for v in (calc.value(measure.value, i) for i in evaluable) if v is not None], dtype=float)
    return {
        "type": "statistics", "n": n,
        "mean": float(a.mean()) if n else None,
        "median": float(np.median(a)) if n else None,
        "std": float(a.std(ddof=1)) if n >= 2 else None,
        "min": float(a.min()) if n else None,
        "max": float(a.max()) if n else None,
        "percentiles": {_plain(p): float(np.percentile(a, p)) if n else None for p in measure.percentiles},
        "share_positive": int((rounded > 0).sum()) / n if n else None,
        "share_negative": int((rounded < 0).sum()) / n if n else None,
        "share_zero": int((rounded == 0).sum()) / n if n else None,
        "no_value": no_value, "values": values,
        "baseline": {"n": len(base), "mean": float(base.mean()) if len(base) else None, "median": float(np.median(base)) if len(base) else None},
    }


def _hhmm(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


def _time_distribution(calc: Interpreter, measure: S.TimeDistribution, selected: list[int]) -> dict:
    values, no_value = [], 0
    for i in selected:
        t = calc.value(measure.value, i)
        if t is None:
            no_value += 1
        else:
            values.append([calc.iso(i), int(t) if t == int(t) else t])
    n = len(values)
    buckets = []
    start = OPEN
    while start < DAY_END:  # every bucket from 09:30 to 16:00, the last cut at 16:00
        end = min(start + measure.bucket_minutes, DAY_END)
        count = sum(1 for _, t in values if _compare(start, "<=", t) and _compare(t, "<", end))  # start <= t < end
        buckets.append({"start": _hhmm(start), "end": _hhmm(end), "count": count, "share": count / n if n else None})
        start = end
    return {"type": "time_distribution", "n": n, "no_value": no_value, "buckets": buckets, "values": values}


def _path(calc: Interpreter, measure: S.Path, selected: list[int]) -> dict:
    # every selected whole minute session on which the window exists, and its length
    candidates = []
    for i in selected:
        if calc.sessions[i].bars is None:
            continue
        window = calc.window(i, measure.from_, measure.to)
        if window is None:
            continue
        F, T = window
        candidates.append((i, F, T - F))
    if not candidates:
        return {"type": "path", "n": 0, "left_out": len(selected), "length_minutes": None, "steps": []}
    how_many = Counter(length for _, _, length in candidates)
    most = max(how_many.values())
    length = max(L for L, times in how_many.items() if times == most)  # the most common length, the largest on a tie
    offsets = list(range(0, length, measure.step_minutes)) + [length]  # 0, step, 2 * step, ... below the length, then the length
    used = []  # (session, F, the percentage change at every offset)
    for i, F, own_length in candidates:
        if own_length != length:
            continue  # a session with another length is left out
        prices = [calc.price_at(i, F + o) for o in offsets]
        if any(p is None for p in prices):
            continue  # a missing price at any offset
        start = prices[0] if measure.relative_to is None else calc.value(measure.relative_to, i)  # default: the price at F
        if start is None or start == 0:
            continue  # no `relative_to` value, or one equal to 0
        used.append((i, F, [(p / start - 1) * 100 for p in prices]))
    left_out = len(selected) - len(used)
    if not used:
        return {"type": "path", "n": 0, "left_out": left_out, "length_minutes": length, "steps": []}
    same_start = len({F for _, F, _ in used}) == 1
    steps = []
    for k, o in enumerate(offsets):
        a = np.array([changes[k] for _, _, changes in used], dtype=float)
        steps.append({
            "offset_minutes": o,
            "label": _hhmm(used[0][1] + o) if same_start else None,
            "n": len(a),
            "mean": float(a.mean()), "median": float(np.median(a)),
            "p10": float(np.percentile(a, 10)), "p25": float(np.percentile(a, 25)),
            "p75": float(np.percentile(a, 75)), "p90": float(np.percentile(a, 90)),
        })
    return {"type": "path", "n": len(used), "left_out": left_out, "length_minutes": length, "steps": steps}


def _race(calc: Interpreter, measure: S.Race, selected: list[int]) -> dict:
    dates = {"a_first": [], "b_first": [], "same_minute": [], "neither": []}
    not_evaluable = 0
    for i in selected:
        if calc.sessions[i].bars is None:
            not_evaluable += 1  # not a whole minute session
            continue
        window = calc.window(i, measure.from_, measure.to)
        level_a, level_b = calc.level_of(measure.a, i), calc.level_of(measure.b, i)
        if window is None or level_a is None or level_b is None:
            not_evaluable += 1  # the window does not exist, or a level has no value
            continue
        ta = calc.first_minute(i, *window, measure.a.side, level_a)
        tb = calc.first_minute(i, *window, measure.b.side, level_b)
        if calc.hidden_by_hole(i, *window, ta, tb):
            not_evaluable += 1  # a hole before the first event found: which came first is not known
            continue
        if ta is not None and (tb is None or ta < tb):
            outcome = "a_first"
        elif tb is not None and (ta is None or tb < ta):
            outcome = "b_first"
        elif ta is not None and ta == tb:
            outcome = "same_minute"
        else:
            outcome = "neither"
        dates[outcome].append(calc.iso(i))
    counts = {name: len(days) for name, days in dates.items()}
    return {"type": "race", "n": sum(counts.values()), **counts, "not_evaluable": not_evaluable, "dates": dates}


def _rows(calc: Interpreter, measure: S.Rows, selected: list[int]) -> dict:
    table = [(i, [calc.value(column.value, i) for column in measure.columns]) for i in selected]  # in date order

    def first(row) -> Optional[float]:
        return row[1][0] if row[1] else None

    if measure.order == "date_desc":
        table.reverse()
    elif measure.order == "first_column":  # ascending by value, missing values last, ties by date ascending
        table.sort(key=lambda row: (first(row) is None, first(row) if first(row) is not None else 0.0, row[0]))
    elif measure.order == "first_column_desc":  # descending by value, missing values last, ties by date ascending
        table.sort(key=lambda row: (first(row) is None, -first(row) if first(row) is not None else 0.0, row[0]))
    return {"type": "rows", "total": len(selected), "columns": [column.label for column in measure.columns],
            "rows": [{"date": calc.iso(i), "values": values} for i, values in table[:measure.limit]]}


def _split(calc: Interpreter, split, chosen: Chosen) -> tuple[list[tuple[str, Chosen]], Optional[int]]:
    """Each group of a `split_by`, in the order of section 8, as a study of its own whose period holds only the group's
    sessions; and (for buckets) how many selected sessions have no value and so form no group."""
    day = lambda i: calc.sessions[i].date  # noqa: E731
    in_period = chosen.in_period
    if split.type in ("weekday", "month", "quarter", "year"):
        if split.type == "weekday":
            names, key = list(WEEKDAY_NAMES), lambda i: WEEKDAY_NAMES[day(i).weekday()]  # noqa: E731
        elif split.type == "month":
            names, key = [str(m) for m in range(1, 13)], lambda i: str(day(i).month)  # noqa: E731
        elif split.type == "quarter":
            names, key = [str(q) for q in range(1, 5)], lambda i: str((day(i).month - 1) // 3 + 1)  # noqa: E731
        else:
            names, key = [str(y) for y in sorted({day(i).year for i in in_period})], lambda i: str(day(i).year)  # noqa: E731
        members: dict[str, set] = {name: set() for name in names}
        for i in in_period:
            members.get(key(i), set()).add(i)
        return [(name, chosen.only(members[name])) for name in names], None
    # buckets: value < e1, e1 <= value < e2, ..., value >= e_last; a session with no value is in no group
    edges = list(split.edges)
    labels = [f"below {_plain(edges[0])}"] + [f"{_plain(a)} to {_plain(b)}" for a, b in zip(edges, edges[1:])] + [f"{_plain(edges[-1])} or more"]
    members_of: list[set] = [set() for _ in labels]
    for i in in_period:
        v = calc.value(split.value, i)
        if v is None:
            continue
        group = 0
        while group < len(edges) and not _compare(v, "<", edges[group]):  # past every edge the value is not below
            group += 1
        members_of[group].add(i)
    no_value = sum(1 for i in chosen.selected if calc.value(split.value, i) is None)
    return [(label, chosen.only(m)) for label, m in zip(labels, members_of)], no_value


def _refuse_entry_moments(node) -> None:
    """Section 8 / brief: an `At` anchored at "entry" belongs to a backtest's entry conditions, where real times are
    put in its place before anything is calculated; it can never be calculated in a study."""
    if isinstance(node, S.At):
        if node.anchor == "entry":
            raise ValueError('this study uses a moment anchored at "entry", which only means something in a backtest\'s entry '
                             'conditions: give a clock time, "open" or "close" instead')
        return
    if isinstance(node, BaseModel):
        for name in type(node).model_fields:
            _refuse_entry_moments(getattr(node, name))
    elif isinstance(node, (list, tuple)):
        for part in node:
            _refuse_entry_moments(part)


# ============================================================================ section 8: what is returned
def calculate(plan: S.Study, store: MarketStore | None = None) -> dict:
    """Calculate a price-history plan, one session at a time. Returns the dictionary of section 8 of
    docs/PLAN_CALCULATION.md. The plan has already passed `strata.plan.validate.check`. Only `plan.measure` is
    calculated: the caller runs one plan per entry of `more_measures`."""
    if not isinstance(plan, S.Study):
        plan = S.Study.model_validate(plan)
    _refuse_entry_moments(plan)
    if store is None:
        store = MarketStore()
    sessions = _loaded("sessions", store, plan.symbol, _read_sessions)
    if not sessions:
        raise ValueError(f"the store has no daily record for {plan.symbol}: choose an instrument whose daily prices are stored")
    vol_symbol = store.symbol_meta(plan.symbol).vol_index or "VIX"  # the volatility index the instrument's metadata names
    calc = Interpreter(sessions, lambda: _loaded("vol_index", store, vol_symbol, _read_vol_index))

    chosen, counts = _choose(calc, plan.period, plan.where)
    result = _block(calc, chosen, counts, plan.measure)
    if plan.split_by is not None:
        groups, no_value = _split(calc, plan.split_by, chosen)
        result["split"] = [{"group": label, "selected": len(own.selected), "dates": [calc.iso(i) for i in own.selected],
                            "measure": _measure(calc, plan.measure, own)} for label, own in groups]
        if no_value is not None:
            result["split_no_value"] = no_value
    if plan.groups:
        result["groups"] = []
        for group in plan.groups:
            # a study of its own: the study's conditions followed by the group's; the group's period replaces the
            # study's entirely, and its measure is used when it has one
            period = group.period if group.period is not None else plan.period
            measure = group.measure if group.measure is not None else plan.measure
            own, own_counts = _choose(calc, period, list(plan.where) + list(group.where))
            result["groups"].append({"label": group.label, **_block(calc, own, own_counts, measure)})
    return result
