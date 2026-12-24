"""Which stored prices a set reads, which dates can be practised, and the bars of one date.

Which dates can be practised is told from the PRESENCE of bars alone: what is kept here for it holds times and contracts and no price, so it cannot depend on
one. The names of a stored series and of its contract give the months away: they stay in this package and in the set's own private file.

What was read is kept in memory for the state of the stored data (`mark`): any futures dataset written since makes it read again.
"""
from __future__ import annotations

import hashlib
import json
import threading
from collections import OrderedDict
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Iterable

import numpy as np
import polars as pl

from strata.data.store import MarketStore
from strata.futures import sessions, specs
from strata.futures import types as T
from strata.futures.store import FuturesStore
from strata.futures.tools import mark
from strata.practice.settings import SESSIONS, SIZES, NoPrices, moments
from strata.practice.words import many

MINUTE = 60_000_000  # microseconds
EDGE = 5             # a day that goes on to its flat time has a bar in the last five minutes before it
FROM = {"import": "imported by you", "cnbc": "from CNBC", "yahoo": "from Yahoo"}
MOVED = {  # a ready-made history whose older prices are not the ones that traded: said wherever its prices are named
    "difference": " Its older prices were moved up or down to join the contracts, so they are not the prices of the day.",
    "ratio": " Its older prices were multiplied to join the contracts, so they are not the prices of the day, and results in dollars are only about right.",
}
WHY = {  # why a stored date is left out: the code, and the words the page prints
    "half_day_or_early_end": "The day ended before your flat time, or its stored prices do.",
    "missing_bars_before": "Minutes are missing in the warm-up.",
    "missing_bars_after": "Minutes are missing between the decision and the flat time.",
    "no_bar_at_the_time": "No price is stored at the decision time.",
    "clocks_apart": "The clocks of the two cities differ by another hour in these weeks, so the flat time falls outside the trading day.",
    "two_contracts": "The stored prices change from one contract to the next in the middle of the day.",
    "not_over": "The trading day is not over yet.",
    "not_calculated": "The two calculations of this day did not agree, so it has no result.",
}


class Memo:
    """The last few things read, each made once however many ask for it at the same time."""

    def __init__(self, keep: int):
        self.keep, self.items, self.lock, self.making = keep, OrderedDict(), threading.Lock(), {}

    def get(self, key: Any, make: Callable) -> Any:
        with self.lock:
            if key in self.items:
                self.items.move_to_end(key)
                return self.items[key]
            mine = self.making.setdefault(key, threading.Lock())
        with mine:
            with self.lock:
                if key in self.items:
                    return self.items[key]
            try:
                value = make()
                self.put(key, value)
            finally:
                with self.lock:
                    self.making.pop(key, None)
        return value

    def has(self, key: Any) -> Any:
        """The value kept, or ... when there is none."""
        with self.lock:
            if key in self.items:
                self.items.move_to_end(key)
            return self.items.get(key, ...)

    def put(self, key: Any, value: Any) -> None:
        with self.lock:
            self.items[key] = value
            self.items.move_to_end(key)
            while len(self.items) > self.keep:
                self.items.popitem(last=False)

    def clear(self) -> None:
        with self.lock:
            self.items.clear()


_FOUND, _STAMPS, _DATES, _DAYS = Memo(64), Memo(4), Memo(64), Memo(100)


def forget() -> None:
    for memo in (_FOUND, _STAMPS, _DATES, _DAYS):
        memo.clear()


def state() -> tuple[FuturesStore, tuple]:
    """The futures store and the state of its data: every dataset's version, and the user's own instrument file."""
    fs = FuturesStore(MarketStore())
    own = fs.m.root.joinpath(*T.SPECS_FILE)
    return fs, (str(fs.m.root), mark(fs), own.stat().st_mtime_ns if own.exists() else 0)


# ----------------------------------------------------------------------------- which prices
@dataclass(frozen=True)
class Prices:
    """What is read for one symbol at one bar size. `series` is what an engine plan is given: it can name a contract, so it is never told."""
    symbol: str
    price: str         # NQ for NQ and for MNQ: one price, whatever its size
    name: str
    tick: float
    point_value: float
    commission: float
    series: str        # JSON
    kind: str
    unit: int          # minutes of one stored bar
    bar_minutes: int
    words: str
    first: date        # the first and last trade date read
    last: date

    def kept(self) -> dict:
        """What a set keeps of them, so that it reads the same prices to its end."""
        return {k: getattr(self, k) for k in ("symbol", "price", "name", "tick", "point_value", "series", "kind", "unit", "bar_minutes", "words")}


def symbols() -> list[str]:
    fs, _ = state()
    return [r for r, s in specs.all_specs(fs.m).items() if s.asset_class == "future"]


def find(symbol: str, bar_minutes: int) -> Prices:
    fs, now = state()
    got = _FOUND.get((now, symbol, bar_minutes), lambda: _find(fs, now, symbol, bar_minutes))
    if isinstance(got, tuple):
        raise NoPrices(*got)
    return got


def _find(fs: FuturesStore, now: tuple, symbol: str, bar_minutes: int) -> Prices | tuple[str, str]:
    """The series the futures engine would read for this symbol, unless it is made up: then the longest real one. Words when there is none."""
    try:
        spec = specs.get(symbol, fs.m)
    except KeyError:
        spec = None
    if spec is None or spec.asset_class != "future":
        return "symbol", f"{symbol} is not a futures contract Strata knows."
    rows = [r for root in (symbol, spec.mini) if root for r in fs.series(root) if r["trade_dates"]]
    fit = [r for r in rows if T.BAR_SIZES[r["res"]] <= bar_minutes * 60 and bar_minutes * 60 % T.BAR_SIZES[r["res"]] == 0]
    if not fit:
        if any(T.BAR_SIZES[r["res"]] <= SIZES[-1] * 60 for r in rows):
            return "bar_minutes", f"No {bar_minutes}-minute prices of {symbol} are stored. Choose another bar size."
        return "symbol", f"No one-minute or five-minute prices of {symbol} are stored on this Mac. They can be loaded or imported on the Futures page."

    def of(series: T.Series) -> tuple[Prices, Stamps] | None:
        """What the engine reads for this, said in words. None when it reads nothing: a contract that is stored only from before it is the one mostly traded."""
        ch = fs.choose(symbol, series, bar_minutes)
        unit, built = T.BAR_SIZES[ch["res"]] // 60, ch["kind"] == "built_continuous"
        chosen = {"provider": ch["provider"], **({"roll": T.RollRule().model_dump()} if built else {"id": ch["id"]})}
        p = Prices(symbol=symbol, price=spec.mini or symbol, name=spec.name, tick=spec.tick_size, point_value=spec.multiplier, commission=spec.commission_per_side,
                   series=json.dumps(chosen, sort_keys=True), kind=ch["kind"], unit=unit, bar_minutes=bar_minutes, words="", first=date.min, last=date.min)
        try:
            read = _stamps(fs, now, p)
        except LookupError as e:
            if type(e) is not LookupError:  # a KeyError or an IndexError is a fault
                raise
            return None
        what = {"contract": "of one contract", "built_continuous": f"of {many(len(np.unique(read.contract)), 'contract')}, one after the other"}.get(
            ch["kind"], "of a ready-made continuous history, which does not say which contract a day belongs to")
        words = f"{'One-minute' if unit == 1 else f'{unit}-minute'} prices {what}, {FROM.get(ch['provider'], 'as stored')}.{MOVED.get(read.adjustment, '')}"
        if ch.get("priced_from"):
            words += f" {symbol} is read from {ch['priced_from']}'s prices: they move together, and {symbol} is a smaller size of the same thing."
        return replace(p, words=words, first=read.days[0], last=read.days[-1]), read
    usual = of(T.Series())
    if usual and not usual[1].synthetic:
        return usual[0]
    named = [T.Series(provider=r["provider"], id=r["series_id"]) for r in fit if not r["synthetic"]]
    real = [x for x in map(of, [*(T.Series(provider=o) for o in dict.fromkeys(n.provider for n in named)), *named]) if x and not x[1].synthetic]
    if real:
        return max(real, key=lambda x: len(x[1].days))[0]
    return "symbol", f"The stored prices of {symbol} are made-up prices, so there is nothing real to practise on." if usual else \
        f"The stored prices of {symbol} are from before their contract was the one mostly traded, so there is nothing to practise on yet."


# ----------------------------------------------------------------------------- which dates
@dataclass(frozen=True)
class Stamps:
    """When bars exist, and of which contract. No price."""
    ts: np.ndarray        # the start of every stored bar, microseconds
    contract: np.ndarray  # a number that changes where the prices change from one contract to the next
    days: list[date]
    first: np.ndarray     # the rows of a date: first[k] up to first[k + 1]
    synthetic: bool
    adjustment: str       # what was done to the stored prices to join contracts, as it was declared


def _stamps(fs: FuturesStore, now: tuple, p: Prices) -> Stamps:
    def make() -> Stamps:
        frame, info, _ = fs.load_plan(p.symbol, T.Series(**json.loads(p.series)), p.unit, T.Period())
        by = frame.group_by("trade_date", maintain_order=True).len()
        return Stamps(frame["ts"].dt.epoch("us").to_numpy().copy(), frame["segment"].to_numpy().astype(np.int32), by["trade_date"].to_list(),
                      np.concatenate([[0], np.cumsum(by["len"].to_numpy())]).astype(np.int64), info.synthetic, info.adjustment)
    return _STAMPS.get((now, p.price, p.series, p.unit), make)


def _us(t: datetime) -> int:
    return int((t - datetime(1970, 1, 1, tzinfo=timezone.utc)) // timedelta(microseconds=1))


def dates(p: Prices, s: dict) -> list[tuple[date, str | None]]:
    """Every stored trade date and why it cannot be practised with these settings (None: it can)."""
    (fs, now), zone = state(), SESSIONS[s["session"]].zone

    def make() -> list:
        st, out = _stamps(fs, now, p), []
        for k, d in enumerate(st.days):
            a, b = st.first[k], st.first[k + 1]
            at, flat = moments(s, d)
            opens, closes = sessions.session_span(d)
            out.append((d, _why(st.ts[a:b], st.contract[a:b], _us(at), _us(flat), _us(opens), _us(closes), s["warmup_minutes"] * MINUTE, p.unit * MINUTE)))
        return out
    return _DATES.get((now, p.price, p.series, p.unit, zone, s["at"], s["flat_at"], s["warmup_minutes"]), make)


def _why(ts: np.ndarray, contract: np.ndarray, at: int, flat: int, opens: int, closes: int, warmup: int, unit: int) -> str | None:
    """The rule for one date (CONTRACT: which dates can be practised). Whole numbers only, so that 80% and 90% are exact."""
    if not opens < at < closes:
        return "no_bar_at_the_time"
    if not at < flat <= closes:
        return "clocks_apart"
    edge = max(EDGE * MINUTE, unit)
    if ts[-1] < flat - edge:
        return "half_day_or_early_end"
    w, t, f = (int(np.searchsorted(ts, x)) for x in (at - warmup, at, flat))
    if t == len(ts) or ts[t] != at:
        return "no_bar_at_the_time"
    if t == 0 or ts[t - 1] != at - unit or 100 * (t - w) * unit < 80 * warmup:
        return "missing_bars_before"
    if 100 * (f - t) * unit < 90 * (flat - at) or ts[f - 1] < flat - edge:
        return "missing_bars_after"
    return None if contract[w] == contract[f - 1] else "two_contracts"


# ----------------------------------------------------------------------------- the bars of a date
@dataclass(frozen=True)
class Day:
    frame: pl.DataFrame   # every bar of the trade date at the set's bar size, as the engine takes them
    info: T.SeriesInfo
    spec: T.InstrumentSpec
    finer: tuple[pl.DataFrame, T.SeriesInfo] | None  # the date's stored bars when they are shorter than these: they say whether a stop or a target came first
    print: str            # a hash of every stored bar of the date

    def rows(self, at: datetime, first: datetime, last: datetime) -> list[list]:
        """[minutes from `at`, open, high, low, close, volume] of the bars that start at or after `first` and END by `last`."""
        size = timedelta(seconds=self.info.bar_seconds)
        f = self.frame.filter((pl.col("ts") >= first) & (pl.col("ts") + size <= last))
        minute = ((f["ts"].dt.epoch("us") - _us(at)) // MINUTE).to_list()
        volume = [None if v is None else int(v) if v == int(v) else v for v in f["volume"].to_list()]
        return [list(r) for r in zip(minute, *(f[c].to_list() for c in ("open", "high", "low", "close")), volume)]


def _hash(frame: pl.DataFrame) -> str:
    rows = frame.select(pl.col("ts").dt.epoch("us").cast(pl.Float64), *[pl.col(c).cast(pl.Float64).fill_null(float("nan")) for c in ("open", "high", "low", "close", "volume")])
    return hashlib.sha256(rows.to_numpy(order="c").tobytes() + "|".join(sorted({str(c) for c in frame["contract"].unique()})).encode()).hexdigest()


def days(prices: dict, wanted: Iterable[date]) -> dict[date, Day | None]:
    """The bars of these dates; None for a date that is not stored any more. `prices`: symbol, series, unit and bar_minutes, as a set keeps them."""
    fs, now = state()
    key = (now, prices["symbol"], prices["series"], prices["unit"], prices["bar_minutes"])
    out = {d: _DAYS.has((*key, d)) for d in wanted}
    missing = [d for d, x in out.items() if x is ...]
    if missing:
        series, span = T.Series(**json.loads(prices["series"])), T.Period(start=min(missing), end=max(missing))

        def cut(size: int):
            frame, info, spec = fs.load_plan(prices["symbol"], series, size, span)
            return {k[0]: f for k, f in frame.filter(pl.col("trade_date").is_in(missing)).partition_by("trade_date", as_dict=True).items()}, info, spec
        try:
            frames, info, spec = cut(prices["bar_minutes"])
            finest, fine, _ = (frames, info, spec) if prices["unit"] == prices["bar_minutes"] else cut(prices["unit"])
        except LookupError:
            frames, finest, info, fine, spec = {}, {}, None, None, None
        for d in missing:
            out[d] = Day(frames[d], info, spec, None if finest is frames else (finest[d], fine), _hash(finest[d])) if d in frames and d in finest else None
            _DAYS.put((*key, d), out[d])
    return out
