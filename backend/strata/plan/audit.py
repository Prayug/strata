"""The independent audit of a backtest: do these trades do what THIS PLAN says, on the recorded data?

Written from the plan schema, the engine's trade records and the stored data only. It never reads the code that compiled the
plan (`strata.plan.backtest`) and never calls the engine's own margin, payoff or sizing functions: a check written from the
code it checks repeats that code's mistakes. Every figure is recomputed here from first principles.

`audit(plan, trades, moments, store=None, prices="intraday", unresolved=None, coverage=None) -> dict`:
  {"ok": bool, "checks": [{"name", "ok", "checked", "failed", "detail", "examples"}], "trades": {id: {...}}, "summary": {...}}
`ok` is False when any check that can prove a mismatch failed. A check that could not look at an item counts it as "not
checkable" in its `detail` and never as passed: `checked` is the number of items actually looked at.

Rules learnt from the engine's trade records (stated here because the plan does not fix them):
  - an option's recorded price at minute T is the close of its last one-minute trade bar that ENDED by T (the bar starting at
    T-1 for T itself) and is at most 300 seconds old; a contract with no such bar has no price at T;
  - an order goes in at the plan's moment and is filled at the first minute at which every leg has such a price, at most
    300 seconds later (the record's `signal_ts` is the moment, `entry_ts` the fill);
  - commissions are charged per contract each time a contract is bought or sold by an order; nothing is charged when a leg
    expires or is settled at its value against the underlying's official close;
  - the engine's slippage of a trade is the distance between each fill and the middle of the recorded prices (the trade
    itself on trade prices), in dollars, summed over contracts; the cost figure of a result counts the distance from the price
    the fill was taken from instead (the trade; on quotes the ask when buying and the bid when selling).

From engine 7.1.0 (a record that carries `exit_kind`) the written execution convention (V12) is checked as well:
  - coverage: the (session, contract) pairs the trades and the unresolved positions were held through, recomputed from the
    records and the store's option-bar index; a pair not in the index fails, and so does a coverage block that differs;
  - entries are filled at the moment, each leg's entry print is the stored bar that ends at `entry_print_ts` (its close, the
    contract's last bar by the entry, at most 300 seconds old: on every trade, ruling R11), and strikes are counted over the
    strikes the index LISTS for the session, expiration and right;
  - `exit_sessions_late` is null when no exit was decided (`exit_requested_ts` null; rulings R4 and R12);
  - each exit kind (on_time, older_trade, delayed, settlement) against the earliest minute the rules allow: the record's own timing
    and the stored bars on every trade (which bar each leg's exit price comes from: its end and its close); a late exit labelled
    as one and the earliest the rules allow passes;
  - `unresolved` positions (no exit price): the stored data must end before any minute qualifies, and they are in no figure;
  - the plan's `early_close` policy, and the flag `held_through_partial_session`.
A record without `exit_kind` is judged by the older rules above, exactly as before.
"""
from __future__ import annotations

import math
import os
import statistics
import threading
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from strata.core import calendar as cal
from strata.core.ladder import SHORT_DAYS, Ladder, evidence, known_by, known_strikes
from strata.plan import schema as S

NY = ZoneInfo("America/New_York")
MAX_AGE = 300          # seconds a recorded option trade price stays usable
MAX_FILL_DELAY = 300   # seconds an entry may be filled after its moment
SAMPLE = 200           # trades whose option prices are read from the store
CENT = 0.01
EPS = 1e-6
SETTLED = ("expired_worthless", "cash_settled", "exercised", "assigned")
PRINTS_KEPT = 32  # (session, expiration) pairs of intraday prints one audit holds beside `KEPT` (about 0.2 MB each)
FRAMES_KEPT = 8  # sessions of stored option prices held in memory at a time (see `_Data.frame`)
EXIT_KINDS = ("on_time", "older_trade", "delayed", "settlement", "unavailable")
PARTIAL_FLAG = "held_through_partial_session"
MISSING_LISTED = 5000  # pairs a coverage block lists at most
SCAN_SESSIONS = 400  # sessions an exit that waits is followed at most
# The exchange lists every whole dollar of these symbols near the price in the expirations of the coming week. The check's own list: the engine
# reads strata.data.providers.sources.STRIKE_STEP, and neither looks at the other's. What follows from it for the stored strikes is the one
# rule that both read from the same place (strata.core.ladder)
EVERY_DOLLAR = ("SPY", "QQQ", "IWM")


# ----------------------------------------------------------------------------- small helpers
class _Check:
    def __init__(self, name: str):
        self.name, self.checked, self.failed, self.examples, self.notes, self.skipped = name, 0, 0, [], [], {}

    def ok_item(self):
        self.checked += 1

    def fail(self, example: str):
        self.checked += 1
        self.failed += 1
        if len(self.examples) < 5:
            self.examples.append(example)

    def skip(self, why: str):
        self.skipped[why] = self.skipped.get(why, 0) + 1

    def out(self, detail: str, ok: bool | None = None) -> dict:
        extra = [f"not checkable: {n} ({why})" for why, n in self.skipped.items()]
        text = " ".join(x for x in [detail, *self.notes, ("; ".join(extra) + ".") if extra else ""] if x)
        return {"name": self.name, "ok": (self.failed == 0) if ok is None else ok, "checked": self.checked, "failed": self.failed,
                "detail": text, "examples": self.examples[:5]}


def _num(x: Any) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _d(x: Any) -> date:
    return x if isinstance(x, date) and not isinstance(x, datetime) else date.fromisoformat(str(x)[:10])


def _ny(ts: int) -> datetime:
    return datetime.fromtimestamp(int(ts), tz=NY)


def _minute(ts: int) -> int:
    t = _ny(ts)
    return t.hour * 60 + t.minute


def _close_minute(d: date) -> int:
    c = cal.session_close_time(d)
    return c.hour * 60 + c.minute


def _at_minute(a: S.At, d: date) -> int:
    """The New York minute of day of a moment on session d (it may lie after that session's close)."""
    if a.anchor == "open":
        return 570 + a.minutes
    if a.anchor == "close":
        return _close_minute(d) + a.minutes
    h, m = (int(x) for x in a.clock.split(":"))
    t = datetime(d.year, d.month, d.day, h, m, tzinfo=ZoneInfo(a.zone)).astimezone(NY)
    return t.hour * 60 + t.minute + (1440 if t.date() > d else -1440 if t.date() < d else 0)


def _hhmm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def _ts(d: date, minute: int) -> int:
    return int(datetime(d.year, d.month, d.day, minute // 60, minute % 60, tzinfo=NY).timestamp())


def _session_on_or_before(d: date) -> date:
    while not cal.is_trading_day(d):
        d -= timedelta(days=1)
    return d


def _intrinsic(is_call: bool, k: float, s: float) -> float:
    return max(s - k, 0.0) if is_call else max(k - s, 0.0)


def _tid(t: dict) -> Any:
    return t.get("id")


def _sample(trades: list[dict], n: int | None = None) -> list[dict]:
    """Up to n (SAMPLE) trades spread evenly over the period (all of them when there are fewer)."""
    n = SAMPLE if n is None else n
    order = sorted(trades, key=lambda t: (int(t.get("entry_ts") or 0), str(t.get("id"))))
    if len(order) <= n:
        return order
    step = (len(order) - 1) / (n - 1)
    return [order[round(i * step)] for i in range(n)]


# ----------------------------------------------------------------------------- the stored data, read a day at a time
class _Prints:
    """One session's stored one-minute closes of one expiration, as this module reads them: for each (strike, right) its bars' start minutes and
    closes, in the order of the file. Raw observations only, read by the audit itself (never the engine's). Read-only."""
    __slots__ = ("where", "minute", "close", "nbytes")

    def __init__(self, f, d: date):
        """`f`: ts, strike, right, close of one expiration."""
        import numpy as np
        k, call = np.round(f["strike"].cast(float).to_numpy(), 4), (f["right"] == "C").to_numpy()
        order = np.lexsort((k, call))  # stable: a contract's rows stay in the order of the file
        k, call = k[order], call[order]
        # every minute of a session has the same distance from UTC (clocks change on Sundays at 02:00)
        midnight = int(datetime(d.year, d.month, d.day, 12, tzinfo=NY).timestamp()) - 43200
        self.minute = ((f["ts"].dt.epoch("s").to_numpy()[order] - midnight) // 60).astype(np.int16)
        self.close = f["close"].cast(float).to_numpy()[order]
        cut = np.flatnonzero(np.r_[True, (k[1:] != k[:-1]) | (call[1:] != call[:-1])]) if k.size else np.zeros(0, np.int64)
        self.where = {(float(k[a]), "C" if call[a] else "P"): (int(a), int(b)) for a, b in zip(cut, np.r_[cut[1:], k.size])}
        self.minute.flags.writeable = self.close.flags.writeable = False
        self.nbytes = self.minute.nbytes + self.close.nbytes + 260 * len(self.where) + 300

    def series(self, strike: float, right: str) -> dict[int, float]:
        at = self.where.get((round(strike, 4), right))
        return dict(zip(self.minute[at[0]:at[1]].tolist(), self.close[at[0]:at[1]].tolist())) if at else {}

    def strikes(self, right: str) -> list[float]:
        return sorted(k for k, r in self.where if r == right)


class _Kept:
    """What the audits of this process have read, for the next one: a batch of related plans asks for the same sessions again and again. Filed
    under the file and the expiration; the file's size, time (to the nanosecond) and number must still be the same, so a file written since
    is read again. At most `limit` bytes. When not everything fits, what is there stays while the audits still use it (dropping the oldest
    would drop each session just before the next audit asks for it): only what neither this audit nor the one before used is let go."""

    def __init__(self, limit: int | None = None):
        """`limit`: bytes, or None for what STRATA_AUDIT_CACHE_MB says when an audit starts (16 MB when it says nothing; more in a calculation
        worker, plan/worker._serve)."""
        self.fixed, self.limit, self.bytes, self.audits, self.kept, self.lock = limit is not None, int(limit or 16 * 2 ** 20), 0, 0, {}, threading.Lock()

    def begin(self) -> None:
        """An audit starts."""
        self.audits += 1
        if not self.fixed:
            self.limit = int(float(os.environ.get("STRATA_AUDIT_CACHE_MB") or 16) * 2 ** 20)

    def get(self, key: tuple, stamp: tuple):
        got = self.kept.get(key)
        if got is None or got[0] != stamp:
            return None
        got[3] = self.audits
        return got[1]

    def put(self, key: tuple, stamp: tuple, prints: "_Prints") -> None:
        with self.lock:
            old = self.kept.pop(key, None)
            self.bytes -= old[2] if old else 0
            if self.bytes + prints.nbytes > self.limit:
                for k in [k for k, v in self.kept.items() if v[3] < self.audits - 1]:
                    self.bytes -= self.kept.pop(k)[2]
            if self.bytes + prints.nbytes <= self.limit:
                self.kept[key] = [stamp, prints, prints.nbytes, self.audits]
                self.bytes += prints.nbytes


KEPT = _Kept()


class SharesAsTraded:
    """A store whose prices of one share are what was paid on the days of a stretch that begins on `day`: the stored ones are divided by every split since. For the second calculation
    of a plan's entry moments, so that a dollar in a condition is a dollar of that day (V14, round 3)."""

    def __init__(self, store, symbol: str, day: date):
        self.under, self.sym = store, symbol
        self.times = _Data(store, symbol, "intraday").shares_since(day)
        self.root = store.root.parent / f"{store.root.name} as traded from {day}"

    def __getattr__(self, name):
        return getattr(self.under, name)

    def _paid(self, frame):
        import polars as pl
        for name in ("open", "high", "low", "close"):
            stored = frame[name].cast(pl.Float64).to_list()
            paid = []
            for x in stored:
                y = None if x is None else x * self.times
                # a price is a whole number of cents, and a quotient is stored with four decimals: back to the cent when it can only be that one
                paid.append(y if y is None or y != y or abs(y * 100 - round(y * 100)) > 0.007 * self.times else round(y * 100) / 100)
            frame = frame.with_columns(pl.Series(name, paid, dtype=pl.Float64))
        return frame

    def read_daily(self, symbol, *a, **k):
        got = self.under.read_daily(symbol, *a, **k)
        return self._paid(got) if symbol == self.sym else got

    def read_minutes(self, symbol, *a, **k):
        got = self.under.read_minutes(symbol, *a, **k)
        return self._paid(got) if symbol == self.sym else got


class _Data:
    _splits: list[tuple[date, float]] | None = None  # (the day it took effect, new shares for one), once read

    def __init__(self, store, symbol: str, prices: str):
        self.store, self.sym, self.prices = store, symbol, prices
        self._bars: dict[date, dict[int, tuple]] = {}
        self._loaded: tuple[date, date] | None = None
        self._daily: dict[date, float] | None = None
        self._index: dict[date, dict[date, int]] | None = None
        self._opt: dict[date, Any] = {}
        self._series: dict[tuple, dict[int, float]] = {}
        self._ix: Any = False            # the whole option-bar index (False: not read yet; None: none stored)
        self._dir: Any = False
        self._day: dict[tuple, Any] = {}
        self._ahead: Any = None
        self._any: dict[date, bool] = {}
        self._ix_day: dict[date, dict[tuple, str]] = {}
        self._ix_asked: dict[date, dict[tuple, int]] = {}
        self._ix_ladders: dict[date, dict[tuple, dict[float, tuple]]] = {}
        self._names: dict | None = None  # what the store knows of the strikes listed (core.ladder), once read
        self._how: dict = {}
        self._ix_parts: dict[date, Any] | None = None
        self._partial: set[date] | None = None
        self.coverage: dict | None = None  # the coverage check's own count, for the summary

    # the option-bar index: which (session, contract) pairs were downloaded to completion --------------------------------
    def index_frame(self):
        """The store's option-bar index as read (every status), or None when there is none."""
        if self._ix is False:
            self._ix = None
            if self.store is not None:
                try:
                    ix = self.store.option_bar_index(self.sym)
                except Exception:  # noqa: BLE001  (no index: the checks that need it say "not checkable")
                    ix = None
                if ix is not None and not ix.is_empty():
                    self._ix = ix
        return self._ix

    def index_full(self) -> bool:
        """Whether the index names its contracts (strike and right), so that pairs and listed strikes can be read from it."""
        ix = self.index_frame()
        return ix is not None and all(c in ix.columns for c in ("date", "expiration", "strike", "right"))

    def index_last(self) -> date | None:
        ix = self.index_frame()
        return None if ix is None else ix["date"].max()

    def _index_day(self, d: date) -> dict[tuple, str]:
        if d not in self._ix_day:
            if self._ix_parts is None:
                ix = self.index_frame()
                self._ix_parts = {} if ix is None or not self.index_full() else {
                    k[0]: v for k, v in ix.partition_by("date", as_dict=True).items()}
            part = self._ix_parts.get(d)
            out: dict[tuple, str] = {}
            if part is not None:
                st = part["status"].to_list() if "status" in part.columns else ["ok"] * part.height
                for e, k, r, s in zip(part["expiration"].to_list(), part["strike"].to_list(), part["right"].to_list(), st):
                    out[(e, round(float(k), 3), r)] = s
            self._ix_day[d] = out
        return self._ix_day[d]

    def pair_status(self, d: date, exp: date, strike: float, right: str) -> str | None:
        """'ok' / 'empty' for a pair in the index, None when it is not in it, 'unknown' when the index does not name contracts."""
        if not self.index_full():
            return "unknown"
        return self._index_day(d).get((exp, round(float(strike), 3), right))

    def asked_later(self, d: date) -> dict[tuple, int]:
        """{(expiration, strike, right): the second of session d at which the contract was first asked for}, for the contracts that a
        moment of that session asked for. A contract known by the open, or stored without its moment (before V14), is not in it."""
        if d not in self._ix_asked:
            self._index_day(d)  # the day's rows of the index, split once
            part = (self._ix_parts or {}).get(d)
            self._ix_asked[d] = {} if part is None or "asked_ts" not in part.columns else {
                (e, round(float(k), 3), r): int(a) for e, k, r, a in part.select("expiration", "strike", "right", "asked_ts").iter_rows() if a}
        return self._ix_asked[d]

    def ladder(self, d: date, exp: date, right: str, at: int, spot: float | None) -> Ladder | None:
        """The strikes listed in the index for (session, expiration, right) that had been asked for by the second `at`, with what the store shows
        of how they came into it (strata.core.ladder, which the engine reads too). None: not readable, or none."""
        if not self.index_full():
            return None
        if self._names is None:
            con = told = None
            try:
                key = self.store.option_dataset(self.sym, "trade", res="1m")
                con, told = self.store.read_contracts(key), self.store.read_listed(key)
            except Exception:  # noqa: BLE001  (a store without definitions says nothing about them)
                pass
            self._names = known_strikes(self.index_frame(), con)
            self._how = evidence(self.index_frame(), con, told).partition_by("date", as_dict=True)
        if d not in self._ix_ladders:
            part, ladders = self._how.get((d,)), {}
            later = self.asked_later(d)
            for e, k, r, *how in () if part is None else part.select("expiration", "strike", "right", "above", "made_up", "below").iter_rows():
                k = round(float(k), 3)
                ladders.setdefault((e, r), {})[k] = later.get((e, k, r), 0), *how
            self._ix_ladders[d] = ladders
        of = lambda r: [(k, *x) for k, x in sorted(self._ix_ladders[d].get((exp, r), {}).items()) if x[0] <= at]  # noqa: E731
        mine, others = of(right), of("P" if right == "C" else "C")
        if not mine:
            return None
        return Ladder([x[0] for x in mine], spot or 0.0, 1.0 if self.sym in EVERY_DOLLAR and spot and (exp - d).days <= SHORT_DAYS else None,
                      [x[0] for x in others], [x[2] for x in mine], [x[2] for x in others], [x[3] for x in mine], [*known_by(self._names, exp, d, at), *(x[4] for x in mine + others)])

    def listed(self, d: date, exp: date, right: str, at: int) -> list[float] | None:
        """The strikes LISTED in the index for (session, expiration, right), whatever their status, that had been asked for by the
        second `at` (None: not readable, or none)."""
        got = self.ladder(d, exp, right, at, None)
        return None if got is None else got.lk.tolist()

    def partial_sessions(self) -> set[date]:
        """Sessions whose option record the store marks as stored only in part. Only the intraday trade record has such sessions
        for a plan: the engine marks a session partial (no entry on it; flag held_through_partial_session) only when it reads the
        intraday trade bars, so an end-of-day or modeled plan, which reads other prices, has none (V13 fix 4, users r1 A15: a
        six-year end-of-day backtest was withheld because three trades lacked a flag the engine never sets for its prices)."""
        if self._partial is None:
            self._partial = set()
            if self.prices != "intraday":
                return self._partial
            try:
                key = self.store.option_dataset(self.sym, "trade") if self.store is not None else None
                states = self.store.session_states(key) if key is not None else {}
                self._partial = {date.fromisoformat(str(k)[:10]) for k, v in (states or {}).items()
                                 if isinstance(v, dict) and v.get("status") == "partial"}
            except Exception:  # noqa: BLE001  (a store without session states marks none)
                self._partial = set()
        return self._partial

    # underlying -------------------------------------------------------------
    def load_bars(self, start: date, end: date):
        import polars as pl
        if self.store is None:
            return
        df = self.store.read_bars(self.sym, "1m", start, end)
        if df is None or df.is_empty():
            self._loaded = (start, end)
            return
        df = df.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
        minute = pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)
        df = df.with_columns(pl.col("ny").dt.date().alias("d"), minute.alias("m"))
        import numpy as np
        if not df["ts"].is_sorted():
            df = df.sort("ts", maintain_order=True)
        day = df["d"].to_physical().to_numpy()
        cut = np.flatnonzero(np.r_[True, day[1:] != day[:-1]]).tolist() + [len(day)]
        m, o, h, lo, c = (df[x].to_list() for x in ("m", "open", "high", "low", "close"))
        for a, b in zip(cut, cut[1:]):
            self._bars[date.fromordinal(719163 + int(day[a]))] = dict(zip(m[a:b], zip(o[a:b], h[a:b], lo[a:b], c[a:b])))
        self._loaded = (start, end)

    def bars(self, d: date) -> dict[int, tuple] | None:
        return self._bars.get(d)

    def shares_since(self, d: date) -> float:
        """How many of today's shares one share of session d has become. Some providers deliver share prices divided by every split since;
        strikes and option prices are written in the shares of their own day, so a stored price is multiplied by this before it is held
        against them. 1 where prices are stored as they were traded."""
        if self._splits is None:
            self._splits = []
            try:
                if any(self.store.descriptor(k).get("adjustment") == "split" for k in self.store.datasets(self.sym, "underlying")):
                    self._splits = [(r["ex_date"], float(r["ratio"])) for r in self.store.read_corporate_actions(self.sym).to_dicts() if r["action"] == "split" and r["ratio"]]
            except Exception:  # noqa: BLE001  (a store without descriptions or corporate actions says nothing of a split)
                pass
        return math.prod(ratio for day, ratio in self._splits if day > d)

    def spot(self, d: date, minute: int) -> float | None:
        """The underlying's last traded price at a minute, in the shares of that day: the close of the last bar that ended by then (the open at 09:30)."""
        b = self._bars.get(d)
        if not b:
            return None
        if minute <= 570:
            first = b.get(570)
            return first[0] * self.shares_since(d) if first else None
        for m in range(minute - 1, 569, -1):
            if m in b:
                return b[m][3] * self.shares_since(d)
        return None

    def official_close(self, d: date) -> float | None:
        if self._daily is None:
            self._daily = {}
            if self.store is not None:
                df = self.store.official_closes(self.sym)
                if df is not None:
                    # cent prices stored as float32 (218.00999450683594 for 218.01): snapped to the cent, as a settlement uses them.
                    # Only a value within float32's rounding of a cent (2e-7 of the price) is moved: a close with real fractions of
                    # a cent is kept (the engine's rule, written again here: nothing is imported from the engine)
                    self._daily = {r[0]: (lambda v: round(v, 2) if abs(v - round(v, 2)) <= abs(v) * 2e-7 + 1e-12 else v)(float(r[1]) * self.shares_since(r[0])) for r in df.iter_rows()}
        return self._daily.get(d)

    # options ----------------------------------------------------------------
    def expirations(self, d: date, at: int) -> list[date] | None:
        """The expirations stored for a session (from the trade-bar index, or the day's quotes): of the trade-bar index, those with a
        contract that had been asked for by the second `at`."""
        if self.prices == "intraday":
            if self._index is None:
                self._index = {}
                if self.store is not None:
                    ix = self.index_frame()  # read once, shared with the coverage and the listed strikes
                    if ix is not None and not ix.is_empty():
                        import polars as pl
                        if "status" in ix.columns:
                            ix = ix.filter(ix["status"] == "ok")
                        since = pl.col("asked_ts").fill_null(0).min() if "asked_ts" in ix.columns else pl.lit(0, dtype=pl.Int64)
                        for dd, e, a in ix.group_by("date", "expiration").agg(since.alias("a")).sort("date", "expiration").iter_rows():
                            self._index.setdefault(dd, {})[e] = int(a)
            known = [e for e, a in self._index.get(d, {}).items() if a <= at]
            return known or None
        f = self.frame(d)
        return None if f is None else sorted(set(f["expiration"].to_list()))

    def frame(self, d: date):
        """A session's end-of-day quotes (None: none stored, or not readable)."""
        if d in self._opt:
            self._opt[d] = self._opt.pop(d)  # most recently used last
            return self._opt[d]
        while len(self._opt) >= FRAMES_KEPT:
            # a session's stored option prices are several MB, and an audit of two years of trades reads hundreds of sessions:
            # kept without limit they came to more than a GB. The checks go through the trades in date order, so the few
            # sessions around the one being read are the ones asked for again.
            self._opt.pop(next(iter(self._opt)))
        f = None
        if self.store is not None and self.prices == "end_of_day":
            try:
                f = self.store.read_option_day(self.sym, d, obs="quote")
            except Exception:  # noqa: BLE001  (an unreadable day is "not checkable", never a pass)
                f = None
        if f is not None and f.is_empty():
            f = None
        self._opt[d] = f
        return f

    def _file(self, d: date) -> tuple[str, tuple] | None:
        """The file of a session's intraday trade bars and (size, time, number) of it as it is now; None when the store does not say."""
        try:
            if self._dir is False:
                from strata.data.store import MarketStore
                if type(self.store) is not MarketStore:  # another kind of store may answer with something else than the file
                    self._dir = None
            if self._dir is False:
                ds = self.store.option_dataset(self.sym, "trade") if self.store is not None else None
                self._dir = None if ds is None else self.store.dataset_dir(ds) / "data"
            if self._dir is None:
                return None
            p = self._dir / f"{d.year}" / f"{d.isoformat()}.parquet"
            st = p.stat()
            return str(p), (st.st_size, st.st_mtime_ns, st.st_ino)
        except (AttributeError, OSError, TypeError):  # a store without files of its own, or no file for the session: nothing is kept
            return None

    def prints(self, d: date, exp: date) -> "_Prints | None":
        """The session's stored trade bars of one expiration (with no contract in it when there are none), or None when the session has no stored
        price at all, or none that can be read. Read with one look at the file; kept for this audit and for the next (`KEPT`)."""
        key = (d, exp)
        if key in self._day:
            self._day[key] = self._day.pop(key)  # most recently used last
            return self._day[key]
        from strata.core.ahead import NOT_READ
        got = self._ahead.get(key, key) if self._ahead is not None else NOT_READ
        if got is NOT_READ:
            got = self._read(d, exp)
        while len(self._day) >= PRINTS_KEPT:
            self._day.pop(next(iter(self._day)))
        self._day[key] = got
        self._any[d] = got is not None
        return got

    def read_ahead(self, trades: list[dict]) -> None:
        """The entry sessions of these trades will be wanted, in this order."""
        from strata.core.ahead import Ahead
        asks: dict[tuple, None] = {}
        for t in trades:
            d = _ny(int(t["entry_ts"])).date()
            for l in _opt_legs(t):
                if l.get("expiration"):
                    asks[(d, _d(l["expiration"]))] = None
        if self.prices != "intraday":
            return
        new = [k for k in asks if (at := self._file(k[0])) is None or (at[0], k[1]) not in KEPT.kept]
        if len(new) > 4:
            self._ahead = Ahead(self._read, [(k, k) for k in new])

    def close(self) -> None:
        if self._ahead is not None:
            self._ahead.close()
            self._ahead = None

    def _read(self, d: date, exp: date) -> "_Prints | None":
        """The file itself, or what an audit of this process kept of it (`KEPT`)."""
        at = self._file(d)
        got = KEPT.get((at[0], exp), at[1]) if at else None
        if got is None and self.store is not None:
            import polars as pl
            cols = ["ts", "strike", "right", "close"]
            try:
                f = self.store.read_option_bars(self.sym, d, columns=["expiration", *cols], where=pl.col("expiration") == exp)
                if f is not None:
                    f = f.filter(pl.col("expiration") == exp)  # a store that does not know `where` gives the whole session
                    if f.height or self._anything(d):
                        got = _Prints(f.select(cols), d)
                        if at and self._file(d) == at:  # not replaced while it was read
                            KEPT.put((at[0], exp), at[1], got)
            except Exception:  # noqa: BLE001  (an unreadable day is "not checkable", never a pass)
                got = None
        return got

    def _anything(self, d: date) -> bool:
        f = self.store.read_option_bars(self.sym, d, columns=["expiration"])
        return f is not None and not f.is_empty()

    def stored(self, d: date, exp: date | None = None) -> bool:
        """Whether the session has stored option prices that can be read (of any expiration)."""
        if self.prices != "intraday":
            return self.frame(d) is not None
        if d not in self._any and exp is not None:
            self.prints(d, exp)
        if d not in self._any:
            try:
                self._any[d] = self.store is not None and self._anything(d)
            except Exception:  # noqa: BLE001
                self._any[d] = False
        return self._any[d]

    def series(self, d: date, exp: date, strike: float, right: str) -> dict[int, float] | None:
        """{bar start minute: close} of one contract on one session (intraday trade bars)."""
        key = (d, exp, round(strike, 4), right)
        if key not in self._series:
            day = self.prints(d, exp)
            self._series[key] = None if day is None else day.series(strike, right)
        return self._series[key]

    def price(self, d: date, exp: date, strike: float, right: str, minute: int) -> float | None:
        """The contract's recorded trade price at a minute: the last bar that ended by then, its trade at most 300 seconds old."""
        return (self.traded(d, exp, strike, right, minute) or (None, 0))[0]

    def traded(self, d: date, exp: date, strike: float, right: str, minute: int) -> tuple[float, int] | None:
        """(that price, the minute at which its bar ended)."""
        s = self.series(d, exp, strike, right)
        if not s:
            return None
        # a bar STARTING up to 300 seconds before the minute: its trade printed somewhere in that minute, so a bar that started
        # earlier (and ended 300 s before) holds a trade 301-360 s old (V13 fix 2)
        for m in range(minute - 1, minute - 1 - MAX_AGE // 60, -1):
            if m in s:
                return s[m], m + 1
        return None

    def whole(self) -> bool:
        """Whether the store says that it holds every contract, so that no strike can be missing from its ladders."""
        try:
            return bool(self.store.descriptor(self.store.option_dataset(self.sym, "trade", res="1m")).get("complete_chain"))
        except Exception:  # noqa: BLE001  (a store that does not say so)
            return False

    def last_price(self, d: date, exp: date, strike: float, right: str, minute: int) -> float | None:
        """The contract's last recorded trade price of the session by a minute, however old (None: it has not traded that session)."""
        s = self.series(d, exp, strike, right)
        ms = [m for m in (s or {}) if m < minute]
        return s[max(ms)] if ms else None

    def quote(self, d: date, exp: date, strike: float, right: str) -> dict | None:
        f = self.frame(d)
        if f is None:
            return None
        import polars as pl
        sub = f.filter((pl.col("expiration") == exp) & ((pl.col("strike") - strike).abs() < 1e-6) & (pl.col("right") == right))
        return sub.row(0, named=True) if sub.height else None

    def chain(self, d: date, exp: date, right: str, minute: int) -> tuple[list[float], list[float], dict[float, float]] | None:
        """(strikes listed by that minute, strikes listed that session, {strike: price or |delta| source row}) for one
        expiration and right. Intraday: listed = traded earlier in the session; prices = recorded prices at the minute."""
        if self.prices == "intraday":
            all_ = self.prints(d, exp)
            day = all_.strikes(right) if all_ is not None else []
            if not day:
                return None
            before, prices = set(), {}
            for k in day:
                s = self.series(d, exp, k, right) or {}
                if any(m <= minute - 1 for m in s):
                    before.add(k)
                p = self.price(d, exp, k, right, minute)
                if p is not None:
                    prices[k] = p
            return sorted(before), day, prices
        f = self.frame(d)
        if f is None:
            return None
        import polars as pl
        sub = f.filter((pl.col("expiration") == exp) & (pl.col("right") == right))
        if not sub.height:
            return None
        rows = {float(r["strike"]): r for r in sub.iter_rows(named=True)}
        day = sorted(rows)
        return day, day, rows


# ----------------------------------------------------------------------------- the plan
def _plan(plan) -> S.Backtest:
    if isinstance(plan, S.Backtest):
        return plan
    if isinstance(plan, dict):
        raw = dict(plan)
        if "early_close" in raw and "early_close" not in S.Backtest.model_fields:
            raw.pop("early_close")  # read apart by `_early_policy` when the schema does not carry it (yet)
        return S.Backtest.model_validate(raw)
    raise TypeError("the audit needs a backtest plan (strata.plan.schema.Backtest or its JSON form)")


EARLY_POLICIES = ("keep_times", "skip_day", "exit_at_close")


def _early_policy(raw, plan: S.Backtest) -> str:
    """The plan's early-close policy (section 5 of the convention): null means keep_times."""
    v = getattr(plan, "early_close", None)
    if v is None and isinstance(raw, dict):
        v = raw.get("early_close")
    v = v or "keep_times"
    if v not in EARLY_POLICIES:
        raise ValueError(f"early_close is one of {', '.join(EARLY_POLICIES)} or null, not {v!r}")
    return v


def _early(d: date) -> bool:
    return _close_minute(d) < 960


def _is_new(t: dict) -> bool:
    """A record of engine 7.1.0 or later: it carries `exit_kind`. Older records are judged by the older rules, unguessed."""
    return "exit_kind" in t


def _position_of(t: dict, positions: list[S.Position]) -> S.Position | None:
    """The plan position a trade belongs to: its strategy name is the position's label, possibly followed by a suffix that
    tells apart the engine strategies of one position (one per expiration grouping)."""
    name = str(t.get("strategy") or "").strip().lower()
    best = None
    for p in positions:
        lab = p.label.strip().lower()
        if name == lab or (name.startswith(lab) and not name[len(lab):len(lab) + 1].isalnum()):
            if best is None or len(lab) > len(best.label):
                best = p
    if best is None and len(positions) == 1:
        return positions[0]  # one position: every trade is that position, whatever the engine strategy is called
    return best


def _match_legs(pos: S.Position, t: dict) -> tuple[dict[str, dict] | None, str]:
    """{plan leg id: trade leg} or (None, why). A plan leg matches the trade leg with its id, or else an unused leg with its
    side and right (whether the side, right and size are the plan's is checked afterwards)."""
    opt = [l for l in (t.get("legs") or []) if l.get("kind", "option") == "option" and l.get("id") != "_hedge"]
    if len(opt) != len(pos.legs):
        return None, f"the trade has {len(opt)} option leg{'s' if len(opt) != 1 else ''}, the plan's position {len(pos.legs)}"
    ids = {str(l.get("id", "")).lower(): i for i, l in enumerate(opt)}
    out = {p.id: opt[ids[p.id.lower()]] for p in pos.legs if p.id.lower() in ids}
    used = {ids[p.id.lower()] for p in pos.legs if p.id.lower() in ids}
    for p in pos.legs:
        if p.id in out:
            continue
        right = "C" if p.right == "call" else "P"
        cand = [i for i, l in enumerate(opt) if i not in used and l.get("side") == p.side and l.get("right") == right]
        if not cand:
            return None, f"no trade leg for plan leg {p.id!r} ({p.side} {p.right})"
        used.add(cand[0])
        out[p.id] = opt[cand[0]]
    return out, ""


def _signed(l: dict) -> float:
    r = _num(l.get("ratio"))
    if r is not None and r != 0:
        return r
    return 1.0 if l.get("side") == "buy" else -1.0


def _qty(l: dict, units: int) -> float:
    """Signed contracts (shares for a stock leg) of the leg in the trade: + bought, - sold."""
    return math.copysign(abs(_signed(l)) * units, _signed(l))


def _mult(l: dict) -> float:
    if l.get("kind") == "stock":
        return 1.0
    return _num(l.get("multiplier")) or 100.0


# ----------------------------------------------------------------------------- payoff at expiration (first principles)
def max_loss_per_unit(legs: list[tuple[bool, float, float, float]], shares: float, cash: float) -> float | None:
    """The most one unit can lose at a single expiration: legs are (is_call, strike, signed contracts, multiplier), `shares`
    signed shares, `cash` the entry cash of one unit (+ received, - paid). The payoff is linear between strikes, so its
    minimum is at 0, at a strike, or beyond the highest strike when it falls there for ever (then None: unbounded)."""
    slope_up = shares + sum(q * m for c, _k, q, m in legs if c)
    if slope_up < -1e-12:
        return None
    pts = [0.0] + sorted({k for _c, k, _q, _m in legs})
    worst = min(cash + shares * s + sum(q * m * _intrinsic(c, k, s) for c, k, q, m in legs) for s in pts)
    return max(0.0, -worst)


TOP_RATE = 0.08  # interest a year on idle money: no short-term rate of the stored years came near it


def _priced_impossibly(t: dict) -> str:
    """"" or why the recorded entry prices of a trade's options cannot have been one price: two or more options of one expiration, each at
    its own last trade, that together leave the position nothing to lose wherever the underlying ends, or a loss wherever it ends. Worked
    out from the record alone: what the position is worth at each strike and at zero, and which way it goes above the highest strike.

    Between the entry and the expiration the money paid could have earned interest, and the money taken in does: that much is no gift
    and no loss. Shares held overnight can pay a dividend that is in the price and not in the record, so a price is not called too high
    for them."""
    opts = [l for l in (t.get("legs") or []) if l.get("kind", "option") == "option"]
    unit = _unit_legs(t, use_print=True)
    if unit is None or len(opts) < 2 or not _single_expiration(t) or not any(l.get("price_source") == "trade_print" for l in opts):
        return ""
    legs, shares, cash = unit
    ends = []
    for s in {0.0, *(k for _c, k, _q, _m in legs)}:
        ends.append(shares * s + sum(q * m * _intrinsic(c, k, s) for c, k, q, m in legs))
    above = shares + sum(q * m for c, _k, q, m in legs if c)  # what one more dollar adds above the highest strike
    half = CENT / 2
    nights = (_d(opts[0].get("expiration")) - (_d(t["entry_date"]) if t.get("entry_date") else _ny(int(t["entry_ts"])).date())).days
    interest = abs(cash) * TOP_RATE * nights / 365
    # amounts in whole cents: exactly nothing to lose is too good. With interest on what was paid they are not, and only more than a cent's rounding tells
    if above > -1e-9 and cash + min(ends) > (half + interest if cash < 0 and nights else -half):
        what = "at which it could not lose"
    elif above < 1e-9 and cash + max(ends) < -half - (interest if cash > 0 else 0) and not (shares and nights):
        what = "at which it could only lose"
    else:
        return ""
    return (f"its options' recorded entry prices {'bring in' if cash > 0 else 'cost'} {abs(cash):,.2f} a unit, {what}, wherever the underlying ends: "
            "a price no order could have had, so it is no trade")


# ----------------------------------------------------------------------------- the audit
def audit(plan, trades: list[dict], moments: list[dict], store=None, prices: str = "intraday", unresolved: list[dict] | None = None,
          coverage: dict | None = None) -> dict:
    """Check the trades of a backtest against the plan and the stored data; see the module's docstring for the result.

    `unresolved`: the record's `_unresolved` list (positions with no exit price, in no figure), or None for a record that has
    none (an older engine). `coverage`: the record's own coverage block, compared with the audit's own count, or None (then the
    pairs are only counted)."""
    if prices not in ("intraday", "end_of_day", "modeled"):
        raise ValueError(f"prices is one of intraday, end_of_day or modeled, not {prices!r}")
    raw = plan
    plan = _plan(plan)
    policy = _early_policy(raw, plan)
    trades = list(trades or [])
    unres = list(unresolved or [])
    positions = plan.alternatives()
    if store is None and (trades or unres):
        from strata.data.store import MarketStore
        store = MarketStore()
    data = _Data(store, plan.symbol, prices)
    costs = plan.costs
    per: dict[Any, dict] = {}
    info: dict[Any, dict] = {}  # what one check learns about a trade and the next uses

    for t in trades:
        per[_tid(t)] = {"problems": []}
    if trades or unres:
        both = trades + unres
        first = min(_d(t.get("entry_date") or _ny(t["entry_ts"]).date()) for t in both)
        last = max(_ny(int(t.get("exit_ts") or t["entry_ts"])).date() for t in both)
        if unres:
            last = max(last, data.index_last() or last)
        data.load_bars(first - timedelta(days=7), last + timedelta(days=1))
        KEPT.begin()
        data.read_ahead(trades)
    sample = _sample(trades)
    sampled = {_tid(t) for t in sample}

    checks = [
        _coverage(plan, trades, unres, data, coverage, unresolved is not None),
        _entries(plan, trades, moments, positions, per, info, data, policy),
        _structure(plan, trades, positions, per, info),
        _expirations(trades, per, info, data, sampled),
        _strikes(trades, per, info, data, sampled),
    ]
    # the stored prices are read before the exits are judged: the exits' search for the earliest minute the rules allow then
    # finds the sampled trades' contracts already read (the order of the checks in the result is unchanged)
    pr = _prices(plan, trades, per, info, data, sample, prices)
    ex, late = _exits(plan, trades, per, info, data, policy, sampled)
    checks += [ex, late,
               _missed(plan, trades, per, info, data, sample),
               _size(plan, trades, per, info),
               _pnl(plan, trades, per, info),
               _max_loss(trades, per, info, costs),
               pr,
               _costs(trades, per, info)]
    if unresolved is not None:
        checks.append(_unresolved(plan, trades, unres, moments, positions, data, policy))
    data.close()
    summary = _summary(trades)
    if unresolved is not None or any(_is_new(t) for t in trades):
        kinds = {k: 0 for k in EXIT_KINDS}
        for k in [t.get("exit_kind") for t in trades] + ["unavailable"] * len(unres):
            if k in kinds:
                kinds[k] += 1
        summary["exit_kinds"] = kinds  # the unresolved trades are counted here and in no other figure
        summary["unresolved"] = len(unres)
    if data.coverage is not None and (coverage is not None or unresolved is not None or any(_is_new(t) for t in trades)):
        summary["coverage"] = data.coverage
    over = [a["gain_past_most"] for a in per.values() if a.get("gain_past_most")]
    summary["trades_beyond_max_gain"], summary["gain_beyond_max_left_out"] = len(over), (round(sum(over), 2) if over else None)
    summary.update(_least_fills(costs, trades, per))
    past = [a["beyond_max_loss"] for a in per.values() if a.get("beyond_max_loss") is not None]
    summary["trades_beyond_max_loss"], summary["largest_loss_beyond_max"] = len(past), (max(past) if past else None)
    # the cash to open and to close one unit, from the legs' own fills (not from the record's totals); only when every trade's
    # legs could be added up
    # the largest fall of the account from its high, from the trades alone. Only when every trade is opened and closed within one
    # session: the account's value at each close is then its starting capital plus the trades closed so far. (A position held
    # overnight is worth something at the close that the trade records do not say.)
    own = [(t, per[_tid(t)].get("pnl")) for t in trades]
    if trades and all(p is not None and t.get("exit_ts") and _ny(int(t["entry_ts"])).date() == _ny(int(t["exit_ts"])).date() for t, p in own):
        by_day: dict = {}
        for t, p in own:
            d = _ny(int(t["exit_ts"])).date()
            by_day[d] = by_day.get(d, 0.0) + p
        value = peak = float(plan.account.capital)
        fall = fall_pct = 0.0
        for d in sorted(by_day):
            value += by_day[d]
            peak = max(peak, value)
            fall = max(fall, peak - value)
            if peak > 0:
                fall_pct = max(fall_pct, (peak - value) / peak * 100)
        summary["max_drawdown_dollars"], summary["max_drawdown_percent"] = fall, fall_pct
    comm_r = [per[_tid(t)].get("commissions") for t in trades]
    slip_r = [per[_tid(t)].get("slippage_from_taken_price") for t in trades]
    if trades and all(v is not None for v in comm_r) and all(v is not None for v in slip_r):
        summary["commissions_recomputed"], summary["slippage_recomputed"] = sum(comm_r), sum(slip_r)
    cash = [(per[_tid(t)].get("entry_cash"), per[_tid(t)].get("exit_cash"), int(t.get("units") or 0)) for t in trades]
    if cash and all(e is not None and x is not None and u > 0 for e, x, u in cash):
        summary["average_entry_cash_per_unit"] = sum(e / u for e, _, u in cash) / len(cash)
        summary["average_exit_cash_per_unit"] = sum(x / u for _, x, u in cash) / len(cash)
    checks.append(_Check("summary").out(
        f"recomputed from the {len(trades)} trade records alone: winners have a P&L above zero, losers below zero "
        f"({summary['flat']} at exactly zero); total costs are commissions plus slippage.", ok=True) | {"checked": len(trades)})
    for t in trades:  # every trade carries the same keys; a figure that could not be recomputed is None
        a = per[_tid(t)]
        for k in ("pnl", "max_loss", "units", "commissions", "slippage"):
            a.setdefault(k, None)
    return {"ok": all(c["ok"] for c in checks), "checks": checks, "trades": per, "summary": summary}


# ----------------------------------------------------------------------------- 1. entries
def _entries(plan, trades, moments, positions, per, info, data: "_Data | None" = None, policy: str = "keep_times") -> dict:
    c = _Check("entries")
    partial = data.partial_sessions() if data is not None else set()
    n_new = n_bars = 0
    want: dict[tuple, int] = {}
    labels = {p.label.strip().lower(): p.label for p in positions}
    for m in moments or []:
        lab = str(m.get("position") or positions[0].label).strip().lower()
        want[(labels.get(lab, lab), _d(m["date"]).isoformat(), int(m["minute"]))] = 0
    delayed = 0
    for t in sorted(trades, key=lambda x: int(x.get("entry_ts") or 0)):
        pos = _position_of(t, positions)
        info.setdefault(_tid(t), {})["position"] = pos
        if pos is None:
            c.fail(f"trade {_tid(t)}: its strategy {t.get('strategy')!r} is none of the plan's positions ({', '.join(p.label for p in positions)})")
            per[_tid(t)]["problems"].append("not one of the plan's positions")
            continue
        per[_tid(t)]["position"] = pos.label
        sig = int(t.get("signal_ts") or t.get("entry_ts"))
        fill = int(t.get("entry_ts") or sig)
        d, m = _ny(sig).date(), _minute(sig)
        key = (pos.label, d.isoformat(), m)
        why = ""
        if key not in want:
            why = f"opened on {d} at {_hhmm(m)}, which is not one of the plan's entry moments for {pos.label!r}"
        elif want[key]:
            why = f"a second trade at the moment {d} {_hhmm(m)}"
        elif fill - sig > MAX_FILL_DELAY or fill < sig:
            why = f"filled {fill - sig} seconds after its moment {d} {_hhmm(m)} (at most {MAX_FILL_DELAY} allowed)"
        elif m > _close_minute(d):  # the closing minute itself is the session's last, at 16:00 and on an early close at 13:00 alike
            why = f"opened on {d} at {_hhmm(m)}, after that session's close ({_hhmm(_close_minute(d))}): the moment does not exist that day"
        elif d in partial:
            why = f"opened on {d}, a session whose option record is stored only in part, where no entry is taken"
        elif policy == "skip_day" and _early(d):
            why = f"opened on {d}, an early-close session, which the plan's early_close skip_day leaves out"
        elif _is_new(t):
            n_new += 1
            why = _entry_prints(t, sig, fill, data.prices if data is not None else "intraday")
            if not why and data is not None and data.prices == "intraday":
                # ruling R11: the entry prints against the stored bars on EVERY trade, not only the price sample
                why, unread = _entry_bars(t, data, fill)
                if unread and not why:
                    c.skip(unread)
                    if key in want:
                        want[key] += 1
                    continue
                n_bars += not why
        if key in want:
            want[key] += 1
        if why:
            c.fail(f"trade {_tid(t)}: {why}")
            per[_tid(t)]["problems"].append(why)
        else:
            c.ok_item()
            delayed += fill > sig
    unused = sum(1 for v in want.values() if not v)
    if n_new:
        c.notes.append(f"{n_new} record{'s' if n_new != 1 else ''} of engine 7.1.0: filled at the moment itself (an entry is never "
                       "delayed), each option leg's entry_print_age_seconds equal to entry_ts minus entry_print_ts and at most "
                       f"{MAX_AGE} seconds. No entry on a session stored only in part or at a moment the session does not have.")
        if data is not None and data.prices == "intraday":
            c.notes.append(f"Ruling R11, on every trade (not only the price sample): {n_bars} trade{'s' if n_bars != 1 else ''} whose every "
                           "option leg's entry print is the stored bar that ends at entry_print_ts, the contract's last bar ending by the "
                           f"entry minute and at most {MAX_AGE} seconds before it, with that bar's close.")
    return c.out(f"every trade must start at one of the {len(want)} moments of its position (the order may fill up to "
                 f"{MAX_FILL_DELAY} seconds later, when the first recorded price of every leg exists), and no moment may hold two trades; "
                 f"{delayed} trade{'s' if delayed != 1 else ''} filled after the moment's minute; {unused} moment{'s' if unused != 1 else ''} "
                 f"without a trade (the run's own count of skipped entries explains them).")


# what an option leg's price must come from in each price mode: the audit takes the mode from the run, not from the record
SOURCE_OF = {"intraday": "trade_print", "end_of_day": "quote", "modeled": "model"}


def _source_problem(l: dict, prices: str, when: str) -> str:
    """'' or why an option leg of a run on end-of-day quotes or modeled prices is not priced the way that mode prices it. Such a leg
    has no trade print, so it carries no print time or age (its price is checked against the stored quotes by `prices`)."""
    want = SOURCE_OF.get(prices)
    if want and l.get("price_source") != want:
        return f"leg {l.get('id')} is priced from {l.get('price_source')!r}, but a run on {prices} prices prices it from {want!r}"
    if l.get(f"{when}_print_ts") is not None or l.get(f"{when}_print_age_seconds") is not None:
        return f"leg {l.get('id')} carries an {when} print time or age on {prices} prices, where no trade print is used"
    return ""


def _entry_prints(t: dict, sig: int, fill: int, prices: str = "intraday") -> str:
    """'' or the problem with a 7.1.0 record's entry timing, from the record alone. The print time and age are demanded only of a run
    on trade prints (intraday): a run on end-of-day quotes or modeled prices has none (V13 fix: every such run used to be withheld)."""
    if fill != sig:
        return f"filled {fill - sig} seconds after its moment: an entry of engine 7.1.0 is filled at the moment or not at all"
    if prices != "intraday":
        return next((w for w in (_source_problem(l, prices, "entry") for l in _opt_legs(t)) if w), "")
    for l in _opt_legs(t):
        ts, age = l.get("entry_print_ts"), l.get("entry_print_age_seconds")
        if ts is None or age is None:
            return f"leg {l.get('id')} carries no entry_print_ts / entry_print_age_seconds"
        if int(age) != fill - int(ts):
            return f"leg {l.get('id')}: entry_print_age_seconds {age} is not entry_ts minus entry_print_ts ({fill - int(ts)})"
        if not 0 <= int(age) <= MAX_AGE - 60 or int(age) % 60:
            # the age is counted from the END of the one-minute bar; its trade is up to 60 s older than that
            return (f"leg {l.get('id')}: its entry print's bar ended {age} seconds before the entry; a recent price's bar ends 0 to "
                    f"{MAX_AGE - 60} seconds before (its trade at most {MAX_AGE} seconds old), in whole minutes")
    return ""


def _entry_bars(t: dict, data: "_Data", fill: int) -> tuple[str, str]:
    """('' or the problem, '' or why not checkable) of a 7.1.0 record's entry prints against the stored bars (ruling R11), for
    every option leg: the stored bar that ENDS at entry_print_ts exists, it is the contract's last bar ending at or before the
    entry minute and started at most 300 seconds before it, its close is the record's entry_print, and entry_print_age_seconds is
    the entry time minus entry_print_ts."""
    d0, m0 = _ny(fill).date(), _minute(fill)
    for l in _opt_legs(t):
        if not l.get("expiration") or _num(l.get("strike")) is None or not l.get("right"):
            return f"leg {l.get('id')} does not name its contract (expiration, strike, right)", ""
        exp, k, right = _d(l["expiration"]), float(l["strike"]), str(l["right"])
        s = data.series(d0, exp, k, right)
        if s is None:
            if data.pair_status(d0, exp, k, right) != "empty":
                return "", "the stored prices of an entry session could not be read"
            s = {}
        pts, age = int(l["entry_print_ts"]), int(l["entry_print_age_seconds"])
        if age != fill - pts:
            return f"leg {l.get('id')}: entry_print_age_seconds {age} is not entry_ts minus entry_print_ts ({fill - pts})", ""
        if _ny(pts).date() != d0 or pts % 60:
            return f"leg {l.get('id')}: entry_print_ts {_ny(pts):%Y-%m-%d %H:%M:%S} is not the end of a bar of the entry session {d0}", ""
        b = _minute(pts) - 1
        last = max((x for x in s if x + 1 <= m0), default=None)
        if b not in s:
            had = f"its last bar by the entry ends {_hhmm(last + 1)}" if last is not None else "it has no bar by the entry that session"
            return f"leg {l.get('id')}: no stored bar ends at entry_print_ts {_ny(pts):%H:%M} ({had}) (ruling R11)", ""
        if last != b:
            return (f"leg {l.get('id')}: the bar ending at entry_print_ts {_ny(pts):%H:%M} is not its last by the entry {_hhmm(m0)} "
                    f"(one ends {_hhmm(last + 1)}) (ruling R11)"), ""
        if (m0 - b) * 60 > MAX_AGE:
            return (f"leg {l.get('id')}: its entry print, the bar {_hhmm(b)}-{_ny(pts):%H:%M}, is up to {(m0 - b) * 60} seconds old at the "
                    f"entry {_hhmm(m0)}, more than {MAX_AGE} (ruling R11)"), ""
        ep = _num(l.get("entry_print"))
        if ep is None:
            return f"leg {l.get('id')} carries no entry_print (ruling R11)", ""
        if abs(ep - s[b]) > CENT / 2:
            return (f"leg {l.get('id')}: entry_print {ep:.2f}, but the stored bar ending at entry_print_ts {_ny(pts):%H:%M} closed at "
                    f"{s[b]:.2f} (ruling R11)"), ""
    return "", ""


# ----------------------------------------------------------------------------- 1b. coverage
def _occ(sym: str, exp: date, strike: float, right: str) -> str:
    return f"{sym}{exp:%y%m%d}{right}{int(round(strike * 1000)):08d}"


def _needed(t: dict, end_cap: date | None, unresolved: bool) -> list[tuple]:
    """(session, expiration, strike, right) pairs a trade was held through: each option leg from the entry session through the
    session the position was closed on (a settled leg: the last session on or before its expiration). An unresolved trade:
    through its leg's last session or the last session the index holds, whichever comes first."""
    d0 = _d(t.get("entry_date") or _ny(int(t["entry_ts"])).date())
    out = []
    for l in t.get("legs") or []:
        if l.get("kind", "option") != "option" or not l.get("expiration"):
            continue
        exp = _d(l["expiration"])
        last = _session_on_or_before(exp)
        if unresolved:
            end = last if end_cap is None else min(last, end_cap)
        elif l.get("exit_reason") in SETTLED:
            end = last
        else:
            x = l.get("exit_ts") or t.get("exit_ts")
            end = min(last, _ny(int(x)).date()) if x else last
        for d in cal.trading_days(d0, end):
            out.append((d, exp, round(float(l["strike"]), 3), str(l.get("right"))))
    return out


def _coverage(plan: S.Backtest, trades, unres, data: _Data, block: dict | None, new_engine: bool) -> dict:
    c = _Check("coverage")
    if not (trades or unres):
        return c.out("no trade: no contract-day is needed.", ok=True)
    if data.prices != "intraday":
        c.skipped["the plan's prices are not the recorded one-minute option trades"] = 1
        return c.out("the option-bar index is about the one-minute option trades only.", ok=True)
    if not data.index_full():
        c.skipped["the store's option-bar index does not name the contracts (strike, right)"] = len(trades) + len(unres)
        return c.out("the needed (session, contract) pairs could not be compared with the index.", ok=True)
    import polars as pl
    cap = data.index_last()
    rows = []
    for i, t in enumerate(trades + unres):
        rows += [(d, e, k, r, i) for d, e, k, r in _needed(t, cap, i >= len(trades))]
    need = pl.DataFrame(rows, schema={"date": pl.Date, "expiration": pl.Date, "strike": pl.Float64, "right": pl.String, "i": pl.Int64},
                        orient="row")
    ix = data.index_frame().select("date", "expiration", pl.col("strike").cast(pl.Float64).round(3), "right").unique()
    keys = ["date", "expiration", "strike", "right"]
    miss = need.join(ix, on=keys, how="anti")
    distinct = need.select(keys).unique().height
    with_repeats = need.height
    gone = miss.select(keys).unique().sort(keys)
    sym = plan.symbol
    missing = sorted([d.isoformat(), _occ(sym, e, k, r)] for d, e, k, r in gone.iter_rows())
    hit = set(miss["i"].to_list())
    allt = trades + unres
    for i, t in enumerate(allt):
        if i in hit:
            n = miss.filter(pl.col("i") == i).height
            first = miss.filter(pl.col("i") == i).sort("date").row(0)
            c.fail(f"trade {_tid(t)}{' (unresolved)' if i >= len(trades) else ''}: {n} contract-day{'s' if n != 1 else ''} it was held "
                   f"through {'are' if n != 1 else 'is'} not stored, the first {first[0]} {_occ(sym, first[1], first[2], first[3])}")
        else:
            c.ok_item()
    mine = {"pairs_needed": distinct, "pairs_missing": len(missing), "trades_affected": len(hit),
            "missing": missing[:MISSING_LISTED], "truncated": len(missing) > MISSING_LISTED}
    said = ""
    if block is not None:
        probs = []
        if not isinstance(block, dict):
            probs.append("the record's coverage block is not an object")
        else:
            if block.get("pairs_needed") not in (distinct, with_repeats):
                probs.append(f"pairs_needed {block.get('pairs_needed')} recorded, {distinct} recomputed")
            for k in ("pairs_missing", "trades_affected", "truncated"):
                if block.get(k) != mine[k]:
                    probs.append(f"{k} {block.get(k)!r} recorded, {mine[k]!r} recomputed")
            got = {tuple(x) for x in (block.get("missing") or [])}
            want = {tuple(x) for x in mine["missing"]}
            if (got != want) if not mine["truncated"] else not got <= {tuple(x) for x in missing}:
                extra, lack = sorted(got - want)[:3], sorted(want - got)[:3]
                probs.append(f"the listed missing pairs differ (recorded only: {extra}; recomputed only: {lack})")
        if probs:
            c.fail("the record's coverage block: " + "; ".join(probs))
        else:
            c.ok_item()
        said = " The record's own block was compared and " + ("differs." if probs else "agrees.")
    elif new_engine:
        said = " The record carries no coverage block to compare."
    c.notes.append(said.strip())
    data.coverage = {k: v for k, v in mine.items() if k != "missing"}
    return c.out(f"{distinct} contract-days (session, contract) were needed by the {len(trades)} trades"
                 + (f" and {len(unres)} unresolved positions" if unres else "") +
                 f": each option leg from the entry session through the session the position was closed on (a settled leg: through "
                 f"its last session; an unresolved one: through the last session the index holds, {cap}); {len(missing)} "
                 f"{'are' if len(missing) != 1 else 'is'} not in the store's option-bar index, which means never downloaded (not "
                 "\"did not trade\"), affecting " f"{len(hit)} trade{'s' if len(hit) != 1 else ''}.")


# ----------------------------------------------------------------------------- 2. structure
def _structure(plan, trades, positions, per, info) -> dict:
    c = _Check("structure")
    for t in trades:
        i = info[_tid(t)]
        pos = i.get("position")
        if pos is None:
            c.skip("the trade is not one of the plan's positions")
            continue
        units = int(t.get("units") or 0)
        legs, why = _match_legs(pos, t)
        probs = [why] if why else []
        if legs:
            for pl_ in pos.legs:
                l = legs[pl_.id]
                want = pl_.quantity * units
                if l.get("side") != pl_.side:
                    probs.append(f"leg {pl_.id} was {'bought' if l.get('side') == 'buy' else 'sold'}, the plan says {pl_.side}")
                if l.get("right") != ("C" if pl_.right == "call" else "P"):
                    probs.append(f"leg {pl_.id} is a {'call' if l.get('right') == 'C' else 'put'}, the plan says {pl_.right}")
                if abs(int(l.get("contracts") or 0) - want) or abs(abs(_signed(l)) - pl_.quantity) > EPS:
                    probs.append(f"leg {pl_.id} has {l.get('contracts')} contracts, the plan says {pl_.quantity} x {units} units = {want}")
        stock = [l for l in (t.get("legs") or []) if l.get("kind") == "stock" and l.get("id") != "_hedge"]
        shares = sum(_signed(l) for l in stock)
        if abs(shares - pos.shares) > EPS or any(abs(int(l.get("contracts") or 0) - abs(_signed(l)) * units) for l in stock):
            probs.append(f"the trade holds {shares:g} shares a unit, the plan {pos.shares}")
        if probs:
            c.fail(f"trade {_tid(t)} ({pos.label}): " + "; ".join(probs))
            per[_tid(t)]["problems"] += probs
        else:
            c.ok_item()
            i["legs"] = legs
    return c.out("each trade must hold exactly its position's legs: the same number, each with its side, call or put, and "
                 "quantity x units contracts, and quantity x units shares when the plan has shares.")


# ----------------------------------------------------------------------------- 3. expirations
def _target_expiration(e: S.Expiration, d: date) -> date | None:
    if e.days is not None:
        return d + timedelta(days=e.days)
    if e.sessions is not None:
        return cal.next_trading_day(d, e.sessions) if e.sessions else d
    if e.weekday is not None:
        x = d - timedelta(days=d.weekday()) + timedelta(days=S.WEEKDAYS.index(e.weekday) + 7 * e.weeks_ahead)
        return x
    return e.date


def _expirations(trades, per, info, data: _Data, sampled) -> dict:
    c = _Check("expirations")
    for t in trades:
        i = info[_tid(t)]
        legs = i.get("legs")
        if not legs:
            c.skip("the trade's legs do not match the plan")
            continue
        d = _ny(int(t.get("signal_ts") or t["entry_ts"])).date()
        probs, unchecked = [], False
        for pl_ in i["position"].legs:
            l = legs[pl_.id]
            got = _d(l.get("expiration"))
            target = _target_expiration(pl_.expiration, d)
            pick = pl_.expiration.picked()
            if target < d:
                probs.append(f"leg {pl_.id}: the plan's expiration {target} had passed on the entry day {d}, so no trade may be opened")
                continue
            # A contract ends on its date, or on the session before when the market turned out to be closed that day (the series
            # dated 2025-01-09, a day of mourning, stopped trading at the close of the 8th and kept its symbol). Every distance
            # below is to the session a contract really ends on: two series that end together are equally far away.
            ends = _session_on_or_before(got)
            moved = "" if ends == got else f" (it ended on {ends}: the market was closed on its date)"
            if pick == "exact":
                # a date the plan names is the series of that date; a count of days or sessions, or a weekday, is when it really ends
                if (got != target) if pl_.expiration.date is not None else (ends != target):
                    probs.append(f"leg {pl_.id} expires {got}{moved}, the plan says exactly {target}")
                continue
            exps = data.expirations(d, int(t.get("entry_ts") or t["signal_ts"])) if (data.prices == "intraday" or _tid(t) in sampled) else None
            if not exps:
                unchecked = True
                continue
            # an option that ends at the very moment of the entry cannot be bought: at Friday's close, this Friday's is not "the one nearest 3 days out"
            gone = _minute(int(t.get("signal_ts") or t["entry_ts"])) >= _close_minute(d)
            exps = [x for x in exps if x >= d and not (gone and _session_on_or_before(x) == d)]
            if got not in exps:
                probs.append(f"leg {pl_.id} expires {got}, which is not stored for {d}")
                continue
            real = sorted({_session_on_or_before(x) for x in exps})
            if pick == "at_least":
                ok = ends >= target and not any(target <= x < ends for x in real)
            elif pick == "at_most":
                ok = ends <= target and not any(ends < x <= target for x in real)
            else:  # nearest, a tie to the later one
                best = min(real, key=lambda x: (abs((x - target).days), -x.toordinal()))
                ok = ends == best
            if not ok:
                probs.append(f"leg {pl_.id} expires {got}{moved}; {pick.replace('_', ' ')} {target} among the stored expirations is a different date")
        if probs:
            c.fail(f"trade {_tid(t)}: " + "; ".join(probs))
            per[_tid(t)]["problems"] += probs
        elif unchecked:
            c.skip("the stored expirations of the entry day were not read")
        else:
            c.ok_item()
    return c.out("each leg's expiration is recomputed from the entry date (calendar days; the n-th exchange session; the weekday of "
                 "the entry's week or a later one; the exact date) and must obey the plan's pick: exact equals it, at least / at most "
                 "is the nearest stored expiration on that side, nearest is the nearest stored one (a tie goes to the later). A "
                 "contract dated on a day the market was closed is measured by the session it really ended on, the one before.")


# ----------------------------------------------------------------------------- 4. strikes
def _strikes(trades, per, info, data: _Data, sampled) -> dict:
    c = _Check("strikes")
    for t in trades:
        i = info[_tid(t)]
        legs = i.get("legs")
        if not legs:
            c.skip("the trade's legs do not match the plan")
            continue
        fill = int(t.get("entry_ts") or t.get("signal_ts"))
        d, m = _ny(fill).date(), _minute(fill)
        spot = data.spot(d, m) if data.prices != "modeled" else None
        probs, unchecked = [], []
        for pl_ in i["position"].legs:
            l = legs[pl_.id]
            k = float(l["strike"])
            sk = pl_.strike
            right = "C" if pl_.right == "call" else "P"
            exp = _d(l["expiration"])
            asked = data.asked_later(d).get((exp, round(k, 3), right), 0) if data.prices == "intraday" and data.index_full() else 0
            if asked > fill:  # on every trade: where the price went later in the day must not offer an earlier entry a contract
                probs.append(f"leg {pl_.id}: the {k:g} {pl_.right} was first asked for at {_hhmm(_minute(asked))} of that session, after the entry at {_hhmm(m)}: "
                             "an earlier entry could not have known it")
                continue
            if isinstance(sk, S.LegStrike) and sk.points is not None:
                ref = float(legs[[x.id for x in i["position"].legs if x.id.lower() == sk.leg.lower()][0]]["strike"])
                if abs(k - (ref + sk.points)) > EPS:
                    probs.append(f"leg {pl_.id} strike {k:g} is {k - ref:+g} dollars from leg {sk.leg} ({ref:g}); the plan says {sk.points:+g}")
                continue
            if data.prices == "modeled":
                why = _modeled_strike(sk, l, k, data.spot(d, m), right)
                if why is None:
                    unchecked.append(f"leg {pl_.id}: modeled prices have no stored list of strikes to hold it against")
                elif why:
                    probs.append(f"leg {pl_.id}: {why}")
                continue
            if isinstance(sk, S.AtmStrike) and sk.strikes == 0 and sk.points == 0 and spot is None:
                unchecked.append(f"leg {pl_.id}: no underlying price at {_hhmm(m)}")
                continue
            ladder = None
            if _is_new(t) and data.prices == "intraday" and data.index_full():
                # review E1, on EVERY trade (it needs the index and the underlying only): no strike taken across a hole of the ladder
                ladder = data.ladder(d, exp, right, fill, spot)
                hole = _ladder_hole(sk, k, spot, ladder, legs, i["position"], pl_.right)
                if hole:
                    probs.append(f"leg {pl_.id}: {hole}")
                    continue
            if _tid(t) not in sampled:
                unchecked.append(f"leg {pl_.id}: option data not read for this trade")
                continue
            if _is_new(t) and data.prices == "intraday" and data.index_full():
                # engine 7.1.0: the strikes LISTED in the index for that session, expiration and right, whatever their status. A
                # contract chosen among them that had not traded gives no trade; a neighbour that had is never taken instead
                listed = data.listed(d, exp, right, fill)
                if not listed:
                    probs.append(f"leg {pl_.id}: no strike of {exp} {right} is listed in the index for {d}")
                    continue
                sets = [listed]
                if isinstance(sk, S.PremiumStrike | S.DeltaStrike):
                    if data.pair_status(d, exp, k, right) is None:  # the coverage check withholds the result for it, and says what to fetch
                        unchecked.append(f"leg {pl_.id}: the {k:g} {pl_.right} is not among the contracts downloaded for that session")
                        continue
                    why = _by_value(sk, l, data, d, m, exp, right, listed, ladder)
                    if why is None:
                        unchecked.append(f"leg {pl_.id}: its recorded price does not say how volatile the option was, so no delta follows from it")
                    elif why:
                        probs.append(f"leg {pl_.id}: {why}")
                    continue
                px = {}
            else:
                ch = data.chain(d, exp, right, m)
                if ch is None:
                    unchecked.append(f"leg {pl_.id}: no stored chain for {exp} on {d}")
                    continue
                before, whole, px = ch
                sets = [s for s in (before, whole) if s]
            why = _strike_rule(pl_, sk, k, spot, sets, px, legs, i["position"], data.prices)
            if why is None:
                unchecked.append(f"leg {pl_.id}: {sk.type} strikes cannot be checked on {data.prices} prices (no delta is stored)")
            elif why:
                probs.append(f"leg {pl_.id}: {why}")
        if probs:
            c.fail(f"trade {_tid(t)}: " + "; ".join(probs))
            per[_tid(t)]["problems"] += probs
        elif unchecked:
            c.skip(unchecked[0].split(": ", 1)[1])
        else:
            c.ok_item()
    c.notes.append(f"Strikes that need the listed chain (at the money, fixed, percent out of the money, a number of listed strikes, "
                   f"premium, delta) are checked on the {min(SAMPLE, len(trades))} sampled trades; a strike set in dollars from another "
                   f"leg on every trade. A listed strike is one that traded in the session by the entry minute (or at all that session)"
                   + ("; for a record of engine 7.1.0 it is every strike the option-bar index lists for that session, expiration and "
                      "right, whatever its status, so a neighbouring strike taken because the listed one had not traded fails."
                      if any(_is_new(t) for t in trades) else "."))
    return c.out("each strike must follow its rule: dollars or listed strikes from another leg; the listed strike nearest the "
                 "underlying's price at the entry, moved as written; the listed strike nearest a fixed number or a percentage out of the "
                 "money; the contract with the recorded price (or delta) nearest the plan's. Modeled prices have no list of strikes: there "
                 "a strike must lie where the plan puts it, measured from the share's stored price at the entry.")


def _ladder_hole(sk, k: float, spot: float | None, ladder: Ladder | None, legs: dict, pos, right: str) -> str:
    """Review E1 (engine 7.2.2): a strike is chosen over the LISTED ladder only where the store can show it. The money, a fixed strike and a
    percentage out of the money each need the nearest stored strike to be the nearest listed one; a count of listed strikes may not pass two
    neighbours with a listed strike missing between them. Otherwise the strike asked for is not stored, or may not be (a hole: a second download
    band, $5 wings beyond a $1 band), and the rule takes no trade: a nearer strike may exist that is not stored, so the words never say it was
    never downloaded (V13 fix 4, the lead's ruling). Whether one may be missing is told by strata.core.ladder, for the engine and for this check
    alike (7.4.0). The problem in words, or '' (also when the rule does not concern the leg: dollars from another leg, premium, delta, or nothing
    listed, which the strike rule itself reports)."""
    if ladder is None:
        return ""
    ks = ladder.lk.tolist()

    def why(missing: float, *at: float) -> str:
        if ladder.knows(missing):
            return f"{missing:g} is listed and is not stored"
        if ladder.near(*at):
            return (f"the exchange lists every whole dollar there and {missing:g} is not stored" if missing == int(missing) else
                    f"half dollars are listed for that expiration, and the stored strikes do not show that {missing:g} is not one of them")
        return f"more than half the usual spacing ({ladder.around(sum(at) / len(at)):g}) from each"

    def uncovered(x: float) -> str:
        if (missing := ladder.nearer(x)) is None:
            return ""
        below, above = [s for s in ks if s < x], [s for s in ks if s > x]
        where = (f"between the listed strikes {below[-1]:g} and {above[0]:g}" if below and above
                 else f"beyond the listed strikes {ks[0]:g}-{ks[-1]:g}")
        return f"{where}, {why(missing, x)}"

    def crossed(a: float, b: float) -> str:
        if (gap := ladder.crossing(a, b)) is None:
            return ""
        missing = ladder.unstored(*gap)[0]
        if ladder.near(*gap) or ladder.knows(missing):
            return f"between the listed strikes {gap[0]:g} and {gap[1]:g} {why(missing, *gap)}"
        return f"the listed strikes {gap[0]:g} and {gap[1]:g} are further apart than the usual spacing ({ladder.around(sum(gap) / 2):g})"

    if isinstance(sk, S.AtmStrike):
        if spot is None:
            return ""
        if w := uncovered(spot):
            return (f"the underlying ({spot:.3f}) lies {w}: the strike at the money is not stored (a nearer strike may exist that is not stored), "
                    "so the rule takes no trade there rather than a different contract (review E1)")
        if sk.strikes:
            atm = min(ks, key=lambda x: abs(x - spot))
            if w := crossed(atm, k):
                return f"strike {k:g} is counted {sk.strikes:+d} listed strikes from the money ({atm:g}) across a hole: {w} (review E1)"
        return ""
    if isinstance(sk, S.FixedStrike):
        if w := uncovered(float(sk.strike)):
            return (f"strike {sk.strike:g} lies {w}: it is not stored (a nearer strike may exist that is not stored), so the rule takes no "
                    f"trade there rather than a different contract (traded {k:g}) (review E1)")
        return ""
    if isinstance(sk, S.OtmStrike):
        if spot is None:
            return ""
        target = spot * (1 + sk.percent / 100) if right == "call" else spot * (1 - sk.percent / 100)
        if w := uncovered(target):
            return (f"{sk.percent:g}% out of the money from {spot:.2f} is {target:.2f}, which lies {w}: it is not stored (a nearer strike may "
                    f"exist that is not stored), so the rule takes no trade there rather than a different contract (traded {k:g}) (review E1)")
        return ""
    if isinstance(sk, S.LegStrike) and sk.points is None and sk.strikes:
        ref_id = [x.id for x in pos.legs if x.id.lower() == sk.leg.lower()]
        ref = _num((legs.get(ref_id[0]) or {}).get("strike")) if ref_id else None
        if ref is not None and (w := crossed(ref, k)):
            return f"strike {k:g} is counted {sk.strikes:+d} listed strikes from leg {sk.leg} ({ref:g}) across a hole: {w} (review E1)"
    return ""


# --- a strike named by its delta or its price (V14): the check's own arithmetic of an option without interest or dividends, which is what the
# plan's backtests assume. Its delta follows from its price, its strike and the underlying alone: the volatility and the time left come in
# only as one number, the usual move until the end (`move`: the volatility times the square root of the time)
def _option(s: float, k: float, move: float, call: bool) -> tuple[float, float]:
    """(price, size of the delta)."""
    if move <= 0:
        own = _intrinsic(call, k, s)
        return own, 1.0 if own > 0 else 0.0
    up = lambda x: math.erfc(-x / math.sqrt(2)) / 2  # noqa: E731
    d = math.log(s / k) / move + move / 2
    c = s * up(d) - k * up(d - move)
    return (c, up(d)) if call else (c - s + k, up(-d))


def _move_in(price: float, s: float, k: float, call: bool) -> float | None:
    """The usual move at which the option is worth `price`, found by halving; None when no move gives it (a price at or below what the
    option is worth if it ended now, or as high as the most it can ever be worth)."""
    if not _option(s, k, 0.0, call)[0] + EPS < price < (s if call else k):
        return None
    low, high = 0.0, 1.0
    while _option(s, k, high, call)[0] < price:
        high *= 2
    for _ in range(50):
        mid = (low + high) / 2
        low, high = (mid, high) if _option(s, k, mid, call)[0] < price else (low, mid)
    return (low + high) / 2


def _by_value(sk, l: dict, data: _Data, d: date, m: int, exp: date, right: str, listed: list[float], ladder: Ladder) -> str | None:
    """A leg named by its delta or its price: the problem in words, '' when there is none, None when it cannot be judged.

    The traded contract must have the nearest delta (or price) of the listed ones that had traded in the five minutes before the entry.
    And between it and the target no listed strike without such a trade, and none that may be listed and is not stored, may be nearer: of
    those the delta is not known, so the rule takes no trade there. Here they are given the traded contract's own usual move, and that of
    the first contract with a price on the target's other side: between two strikes that traded, the usual move lies between theirs, and so
    does the worth. Whatever is nearer by less than a hundredth (by a cent or 5% of a price) is let pass: that is within what such an
    estimate can tell."""
    call, k, by_delta = right == "C", round(float(l["strike"]), 3), isinstance(sk, S.DeltaStrike)
    target = float(sk.delta if by_delta else sk.dollars)
    margin = 0.01 if by_delta else max(CENT, 0.05 * target)
    seen: dict[float, tuple[float, float]] = {}  # strike: (its price, the underlying when it traded)
    for x in listed:
        if (p := data.traded(d, exp, x, right, m)) is not None and (s := data.spot(d, p[1])):
            seen[x] = p[0], s
    if k not in seen:
        return f"strike {k:g} has no recorded price at the entry"
    moves = {x: _move_in(p, s, x, call) for x, (p, s) in seen.items()} if by_delta else {}
    has = {x: _option(s, x, moves[x] or 0.0, call)[1] if by_delta else p for x, (p, s) in seen.items()}
    word = (lambda v: f"a delta of {v:.2f}") if by_delta else (lambda v: f"a price of {v:.2f}")
    if by_delta:
        told = _num(l.get("entry_delta"))
        last = _session_on_or_before(exp)
        years = max(_ts(last, _close_minute(last)) - _ts(d, m), 60) / (365 * 86400)
        if told is None or (moves[k] or 0.0) / math.sqrt(years) > 7.5:
            return None  # a price that would take a volatility of more than 750% says nothing about its delta
        if abs(abs(told) - has[k]) > margin:
            return f"the record gives strike {k:g} a delta of {abs(told):.2f}; its recorded price makes it {has[k]:.2f}"
    off = abs(has[k] - target)
    best = min(seen, key=lambda x: abs(has[x] - target))
    if abs(has[best] - target) < off - (margin if by_delta else EPS):
        return f"strike {k:g} has {word(has[k])}; another listed strike was nearer {target:g} ({best:g}, {word(has[best])})"
    # towards the target: a smaller delta and a lower price are further out of the money, a higher call and a lower put
    up = (has[k] > target) == call
    across = [x for x in seen if (x > k) == up and x != k and (has[x] <= target if has[k] > target else has[x] >= target)]
    end = (min(across) if up else max(across)) if across else None
    path = [x for x in (listed if up else listed[::-1]) if (x == k or (x > k) == up) and (end is None or x == end or (x < end) == up)]
    silent = [x for x in path if x not in seen]
    unstored: list[float] = []
    if not data.whole():
        for a, b in zip(path, path[1:]):
            unstored += ladder.unstored(min(a, b), max(a, b))
        if end is None:
            unstored.append(path[-1] + (1 if up else -1) * ladder.past(path[-1]))
    if not silent and not unstored:
        return ""
    near = sorted(seen, key=lambda x: abs(x - k))
    move = next((v for x in near if (v := moves[x] if by_delta else _move_in(seen[x][0], seen[x][1], x, call))), None)
    if move is None and by_delta:
        return None
    move = move or 0.0
    other = None if end is None else moves[end] if by_delta else _move_in(seen[end][0], seen[end][1], end, call)
    guess = lambda x, by: _option(seen[k][1], x, by, call)[1 if by_delta else 0]  # noqa: E731

    def nearest_worth(x: float) -> float:
        """The worth nearest the target that the strike can have."""
        one = guess(x, move)
        two = one if other is None else guess(x, other)
        return target if (one - target) * (two - target) <= 0 else min((one, two), key=lambda v: abs(v - target))
    for some, what in ((silent, "had not traded in the five minutes before the entry"), (unstored, "may be listed and is not stored")):
        x = min(some, key=lambda x: abs(nearest_worth(x) - target), default=None)
        if x is not None and abs(nearest_worth(x) - target) < off - margin:
            return (f"strike {k:g} has {word(has[k])} where the plan asks for {target:g}; {x:g}, which {what}, can have about {nearest_worth(x):.2f} and be nearer, "
                    "so the rule takes no trade there rather than a different contract")
    return ""


def _nearest_ok(k: float, target: float, strikes: list[float]) -> bool:
    if not strikes:
        return False
    best = min(abs(x - target) for x in strikes)
    return abs(abs(k - target) - best) <= EPS


def _past_the_end(target: float, strikes: list[float]) -> bool:
    """Does a place lie more than a whole step beyond the outermost strikes of a whole list? Then none of them is it, also not the nearest one."""
    s = sorted(strikes)
    steps = [b - a for a, b in zip(s, s[1:])]
    if not steps:
        return False
    usual = statistics.median(steps)
    return target < s[0] - max(steps[0], usual) or target > s[-1] + max(steps[-1], usual)


def _modeled_strike(sk, l, k, spot, right) -> str | None:
    """'' when a strike on modeled prices is where the plan puts it, the reason when not, None when that cannot be told. The prices are made for strikes half a
    dollar apart under 50 dollars, a dollar under 1,000 and five dollars above. The one taken therefore lies within half such a step of the place the plan names,
    and one chosen by its price costs within half a step of that price: between two strikes a dollar apart an option's price changes by a dollar at most."""
    if not spot:
        return None
    steps = {0.5 if x < 50 else 1.0 if x < 1000 else 5.0 for x in (spot * 0.97, spot, spot * 1.03)}  # they were made for the share's price up to five minutes earlier
    if isinstance(sk, S.PremiumStrike):
        cost = _num(l.get("entry_mid"))
        return None if cost is None else "" if abs(cost - sk.dollars) <= max(steps) * 0.6 + 0.02 else f"strike {k:g} costs {cost:.2f}; the plan asks for {sk.dollars:.2f}"
    if isinstance(sk, S.AtmStrike):
        places = [(spot + sk.points + sk.strikes * step, step / 2 + (max(0.5, abs(sk.points) / 10) if sk.points else 0.0)) for step in steps]
    elif isinstance(sk, S.OtmStrike):
        places = [(spot * (1 + sk.percent / 100 * (1 if right == "C" else -1)), step / 2) for step in steps]
    elif isinstance(sk, S.FixedStrike):
        places = [(float(sk.strike), step / 2) for step in steps]
    else:
        return None
    if any(abs(k - at) <= room + EPS for at, room in places):
        return ""
    return f"strike {k:g} is not the one nearest {places[0][0]:.2f}, where the plan puts it with the share at {spot:.2f}"


def _strike_rule(pl_, sk, k, spot, sets, px, legs, pos, prices) -> str | None:
    """'' when the strike obeys its rule under one of the listed-strike sets, the reason when not, None when not checkable."""
    if isinstance(sk, S.LegStrike):  # listed strikes from another leg
        ref = float(legs[[x.id for x in pos.legs if x.id.lower() == sk.leg.lower()][0]]["strike"])
        for s in sets:
            if ref in s and k in s and s.index(k) - s.index(ref) == sk.strikes:
                return ""
        return f"strike {k:g} is not {sk.strikes:+d} listed strikes from leg {sk.leg} ({ref:g})"
    if prices == "end_of_day" and isinstance(sk, S.FixedStrike | S.OtmStrike | S.AtmStrike):  # a whole list: beyond its end there is no such strike (V14)
        place = float(sk.strike) if isinstance(sk, S.FixedStrike) else spot if isinstance(sk, S.AtmStrike) else spot * (1 + sk.percent / 100 * (1 if pl_.right == "call" else -1))
        if all(_past_the_end(place, s) for s in sets):
            return f"strike {k:g} is not {place:.2f}, where the plan puts it: that is past the last strike quoted"
    if isinstance(sk, S.AtmStrike):
        for s in sets:
            best = min(abs(x - spot) for x in s)
            for atm in [x for x in s if abs(abs(x - spot) - best) <= EPS]:  # a tie: either strike is at the money
                if sk.strikes:
                    j = s.index(atm) + sk.strikes
                    if 0 <= j < len(s) and abs(s[j] - k) <= EPS:
                        return ""
                elif abs(atm + sk.points - k) <= EPS:
                    return ""
        how = f"{sk.strikes:+d} listed strikes" if sk.strikes else f"{sk.points:+g} dollars"
        atm = min(sets[-1], key=lambda x: abs(x - spot))
        return f"strike {k:g} is not the listed strike nearest the underlying ({spot:.3f}: {atm:g}) moved {how}"
    if isinstance(sk, S.FixedStrike):
        if any(_nearest_ok(k, sk.strike, s) for s in sets):
            return ""
        return f"strike {k:g} is not the listed strike nearest {sk.strike:g}"
    if isinstance(sk, S.OtmStrike):
        target = spot * (1 + sk.percent / 100) if pl_.right == "call" else spot * (1 - sk.percent / 100)
        if any(_nearest_ok(k, target, s) for s in sets):
            return ""
        return f"strike {k:g} is not the listed strike nearest {target:.2f} ({sk.percent:g}% out of the money from {spot:.2f})"
    if isinstance(sk, S.PremiumStrike):
        val = {kk: (v if prices == "intraday" else _num((_num(v.get("bid")) or 0) / 2 + (_num(v.get("ask")) or 0) / 2)) for kk, v in px.items()}
        val = {kk: v for kk, v in val.items() if v is not None}
        if k not in val:
            return f"strike {k:g} has no recorded price at the entry"
        best = min(abs(v - sk.dollars) for v in val.values())
        return "" if abs(abs(val[k] - sk.dollars) - best) <= EPS else f"strike {k:g} costs {val[k]:.2f}; another listed strike was nearer {sk.dollars:.2f}"
    if isinstance(sk, S.DeltaStrike):
        if prices != "end_of_day":
            return None
        val = {kk: abs(_num(v.get("delta"))) for kk, v in px.items() if _num(v.get("delta")) is not None}
        if k not in val:
            return f"strike {k:g} has no stored delta at the entry"
        best = min(abs(v - sk.delta) for v in val.values())
        return "" if abs(abs(val[k] - sk.delta) - best) <= EPS else f"strike {k:g} has delta {val[k]:.3f}; another listed strike was nearer {sk.delta:g}"
    return None


# ----------------------------------------------------------------------------- 5. exits
def _unit_gain(t: dict, at_prints: bool) -> float | None:
    """Gross gain of one unit at the exit (no commissions): from the exit fills, or from the recorded exit prices."""
    units = int(t.get("units") or 0)
    if units < 1:
        return None
    g = 0.0
    for l in t.get("legs") or []:
        q = _qty(l, units)
        e, x = _num(l.get("entry_price")), _num(l.get("exit_mid") if at_prints else l.get("exit_price"))
        if at_prints and l.get("exit_reason") in SETTLED:
            x = _num(l.get("exit_price"))
        if e is None or x is None:
            return None
        g += q * _mult(l) * (x - e)
    return g / units


def _rule_level(rule: S.PremiumRule, basis_u: float, kind: str, credit: bool) -> tuple[float, str]:
    """(dollars per unit, problem) of a target or stop: the gain (target) or loss (stop) at which it fires."""
    if rule.percent is not None:
        return rule.percent / 100 * basis_u, ""
    if rule.dollars is not None:
        return rule.dollars, ""
    m = rule.multiple
    want_above = (kind == "target") != credit  # a bought position's target and a sold one's stop are above the entry price
    if (m > 1) != want_above:
        return abs(m - 1) * basis_u, (f"a {kind} at {m:g} times the entry price is on the wrong side for a position "
                                      f"{'sold for a credit' if credit else 'bought for a debit'}")
    return abs(m - 1) * basis_u, ""


# ----------------------------------------------------------------------------- recorded prices for targets and stops (engine 7.2.3)
def _recorded(t: dict) -> bool:
    """Whether the record says its targets and stops were checked on recorded prices (engine 7.2.3, `trigger_basis` "recorded"). An
    older record checked them on the prices after slippage and is judged by that rule, unguessed."""
    return t.get("trigger_basis") == "recorded"


def _rec_in(l: dict) -> float | None:
    """The recorded price a leg's entry fill started from, before slippage, from the record's own recorded prices (never from the
    engine's `entry_rec_price`): the print on trade-print data, the ask of a bought and the bid of a sold leg on quotes (the plan's
    fills take the far side), the middle of a model price. The prices check compares these with the store for the sample."""
    if l.get("kind") == "stock":
        return _num(l.get("entry_mid"))
    if l.get("price_source") == "trade_print":
        return _num(l.get("entry_print"))
    if l.get("price_source") == "quote":
        return _num(l.get("entry_ask") if _signed(l) > 0 else l.get("entry_bid"))
    return _num(l.get("entry_mid"))


def _rec_out(l: dict) -> float | None:
    """The recorded price a leg's exit fill started from, before slippage (a settled leg: its settlement value)."""
    if l.get("exit_reason") in SETTLED or l.get("kind") == "stock":
        return _num(l.get("exit_price")) if l.get("exit_reason") in SETTLED else _num(l.get("exit_mid"))
    if l.get("price_source") == "trade_print":
        return _num(l.get("exit_print"))
    if l.get("price_source") == "quote":
        return _num(l.get("exit_bid") if _signed(l) > 0 else l.get("exit_ask"))
    return _num(l.get("exit_mid"))


def _trigger(t: dict) -> tuple[float, bool]:
    """(premium of one unit, sold for a credit) that the trade's targets and stops are measured against: at the recorded prices of its
    entry for a 7.2.3 record (worked out here from its legs), from its entry cash (after slippage) for an older one."""
    units = max(int(t.get("units") or 0), 1)
    if _recorded(t):
        cash = 0.0
        for l in t.get("legs") or []:
            p = _rec_in(l)
            if p is None:
                return abs(_num(t.get("entry_cash")) or 0.0) / units, (_num(t.get("entry_cash")) or 0) > 0
            cash -= _signed(l) * _mult(l) * p
        return (abs(cash) if abs(cash) > 1e-9 else max(_num(t.get("max_risk")) or 0.0, 1.0) / units), cash > 0
    credit = bool(t.get("credit")) if t.get("credit") is not None else (_num(t.get("entry_cash")) or 0) > 0
    return abs(_num(t.get("entry_cash")) or 0.0) / units, credit


def _unit_gain_rec(t: dict) -> float | None:
    """Gain of one unit at the exit at recorded prices against the entry at recorded prices: no slippage, no commissions (7.2.3)."""
    units = int(t.get("units") or 0)
    if units < 1:
        return None
    g = 0.0
    for l in t.get("legs") or []:
        e, x = _rec_in(l), _rec_out(l)
        if e is None or x is None:
            return None
        g += _qty(l, units) * _mult(l) * (x - e)
    return g / units


def _met(kind: str, g: float, lvl: float) -> bool:
    """A target (stop) is met when the gain (loss) of a unit at recorded prices is at or beyond its level (a hair of float noise)."""
    v = g if kind == "target" else -g
    return v >= lvl - EPS * max(1.0, abs(lvl))


def _price_exit_timing(plan: S.Backtest, t: dict, data: "_Data", sample: bool) -> tuple[list[str], str]:
    """(problems, why not checked) of what a 7.2.3 record says of a price exit's timing (`price_exit`), recomputed from the stored
    bars: the minute its condition was first met on the legs' LAST KNOWN prices of the session (each leg's last trade printed before
    that minute, never a later one), which legs had no recent trade then, and that the minute before it did not meet it. The record's
    own fields are checked on every trade; the bars for the sample on intraday prices."""
    pe = t.get("price_exit")
    reason = str(t.get("exit_reason") or "")
    if not isinstance(pe, dict):
        if _recorded(t) and reason in ("profit_target", "stop_loss", "trailing_stop") and t.get("exit_ts"):
            return [f"closed by {reason} with no price_exit in the record"], ""
        return [], ""
    probs: list[str] = []
    C, D = int(pe.get("condition_ts") or 0), int(pe.get("decided_ts") or 0)
    T = t.get("exit_requested_ts")
    if T is not None and int(T) != min(C, D):  # a late price exit is reported as decided when its condition was met (exit_kind "delayed")
        probs.append(f"price_exit condition at {_ny(C):%H:%M} and decision at {_ny(D):%H:%M}, the exit requested at {_ny(int(T)):%H:%M}")
    if _ny(C).date() != _ny(D).date():
        probs.append(f"price_exit condition on {_ny(C).date()}, a session before its decision on {_ny(D).date()}")
    if C > D:
        probs.append(f"price_exit condition at {_ny(C):%H:%M}, after its decision at {_ny(D):%H:%M}")
    late = bool(pe.get("late"))
    exit_ts = int(t.get("exit_ts") or 0)
    if late != (exit_ts > C):
        probs.append(f"price_exit late {late!r} with its condition at {_ny(C):%H:%M} and its fill at {_ny(exit_ts):%H:%M}")
    if C < D and not pe.get("waited_for"):
        probs.append("a price exit carried out after its condition was met names no leg it waited for")
    if probs or C >= D or not sample:
        return probs, ""
    if data.prices != "intraday":
        return probs, "a late price exit on end-of-day prices: the minute its condition was met is not recomputed"
    kind = {"profit_target": "target", "stop_loss": "stop"}.get(str(pe.get("reason")))
    rule = plan.exits.profit_target if kind == "target" else plan.exits.stop_loss if kind == "stop" else None
    if rule is None:
        return probs, "a late trailing stop: its minute is not recomputed"
    units = int(t.get("units") or 0)
    basis_u, credit = _trigger(t)
    lvl = _rule_level(rule, basis_u, kind, credit)[0]
    d = _ny(C).date()
    opts = _opt_legs(t)
    stock = [l for l in (t.get("legs") or []) if l.get("kind") == "stock"]

    def gain(minute: int) -> tuple[float | None, list[str]]:
        g, stale = 0.0, []
        # review2 E2-3 (engine 7.2.4 audit): the shares count, as in the engine's check of the legs' last known prices: each stock leg
        # at the underlying's last traded price at that minute against its recorded entry price (before, the options alone were judged)
        for l in stock:
            s_, e = data.spot(d, minute), _rec_in(l)
            if s_ is None or e is None:
                return None, []
            g += _qty(l, units) * (s_ - e)
        for l in opts:
            exp, k, right = _d(l["expiration"]), float(l["strike"]), l["right"]
            p = data.last_price(d, exp, k, right, minute)
            if p is None:
                return None, []
            if data.price(d, exp, k, right, minute) is None:
                stale.append(f"{k:g} {'call' if right == 'C' else 'put'}")
            e = _rec_in(l)
            if e is None:
                return None, []
            g += _qty(l, units) * _mult(l) * (p - e)
        return g / max(units, 1), stale

    m = _minute(C)
    g, stale = gain(m)
    if g is None:
        return probs, "a leg had not traded on that session by the minute the record names"
    if not _met(kind, g, lvl):
        probs.append(f"the record says the {kind} was met at {d} {_hhmm(m)}, but at the legs' last known prices then the "
                     f"{'gain' if kind == 'target' else 'loss'} was {g if kind == 'target' else -g:.2f} a unit, short of {lvl:.2f}")
    named = set(pe.get("waited_for") or [])
    if not stale:
        probs.append(f"the record says the {kind} at {d} {_hhmm(m)} waited for a leg, but every leg had traded in the five minutes before")
    elif not set(stale) <= named:
        probs.append(f"the legs without a recent trade at {_hhmm(m)} were {', '.join(stale)}; the record names {', '.join(sorted(named))}")
    else:
        # engine 7.2.4 (review2 E2-6): waited_for names every leg without a recent trade at ANY minute of the wait, from the minute the
        # condition was met to the minute before it was carried out; each leg named must have been one of them at some minute
        seen, m_d = set(stale), _minute(D) if _ny(D).date() == d else 960
        for mm in range(m + 1, m_d):
            if named <= seen:
                break
            seen |= set(gain(mm)[1])
        if not named <= seen:
            probs.append(f"the record says the {kind} waited for {', '.join(sorted(named - seen))}, which had a recent trade at every minute "
                         f"from {_hhmm(m)} to {_hhmm(m_d)}")
    e_d, e_m = _ny(int(t["entry_ts"])).date(), _minute(int(t["entry_ts"]))
    if (d, m - 1) > (e_d, e_m) and m - 1 > 570:
        g0, _ = gain(m - 1)
        if g0 is not None and _met(kind, g0, lvl):
            probs.append(f"the {kind} was already met at {d} {_hhmm(m - 1)} on the legs' last known prices, before the minute the record names")
    return probs, ""


def _time_rule(plan: S.Backtest, t: dict) -> tuple[date, int] | None:
    """The session and New York minute at which the plan's time rule closes this trade, or None (no time rule)."""
    x = plan.exits
    d0 = _ny(int(t.get("entry_ts"))).date()
    if x.time is not None:
        if x.on_expiration_day:
            exps = [_d(l["expiration"]) for l in (t.get("legs") or []) if l.get("kind", "option") == "option" and l.get("expiration")]
            if not exps:
                return None
            d = _session_on_or_before(min(exps))
        else:
            d = cal.next_trading_day(d0, x.sessions_later) if x.sessions_later else d0
        return d, _at_minute(x.time, d)
    if x.after_minutes is not None:
        ts = int(t["entry_ts"]) + 60 * x.after_minutes
        return _ny(ts).date(), _minute(ts)
    return None


def _decided_before_settlement(t: dict) -> bool:
    """A trade recorded as an expiration whose exit was decided earlier on the same session it ended on: a leg had no recorded
    price after the decision, the exit waited, and at the close the legs expiring that session were settled while the others
    (and the shares) were filled. The record calls the whole trade an expiration; the plan's rule that decided it closed it."""
    if str(t.get("exit_reason") or "") != "expiration" or not t.get("exit_signal_ts") or not t.get("exit_ts"):
        return False
    dec, ex = int(t["exit_signal_ts"]), int(t["exit_ts"])
    return dec < ex and _ny(dec).date() == _ny(ex).date()


def _same_session_rule(plan: S.Backtest, t: dict, tr: tuple[date, int] | None, data: "_Data") -> tuple[str, str, str]:
    """(the engine's name of the rule that decided the exit, a problem, why it cannot be checked) for a trade of
    `_decided_before_settlement`. The legs filled at the exit carry the name of the rule that closed them; with none left to fill,
    the rule is derived the way it is for any other exit: the plan's time rule when the decision is at its moment on that session,
    an exit on the underlying when the underlying had moved that far at the decision. Otherwise nothing in the record says which
    rule it was: ("", "", why) when a target or a stop could have, ("", "", "") when no rule of the plan could (judged as a
    settlement)."""
    x = plan.exits
    filled = {str(l.get("exit_reason") or "") for l in (t.get("legs") or [])
              if l.get("exit_reason") not in SETTLED and l.get("exit_reason") not in ("expiration", None, "")}
    dec_ts = int(t["exit_signal_ts"])
    dd, dm = _ny(dec_ts).date(), _minute(dec_ts)
    if len(filled) > 1:
        return "", (f"recorded as an expiration after an exit decided on {dd} at {_hhmm(dm)}, but the legs filled at that exit name "
                    f"different rules ({', '.join(sorted(filled))})"), ""
    if filled:
        return filled.pop(), "", ""
    if tr is not None and tr[0] == dd and dec_ts >= _ts(dd, min(tr[1], _close_minute(dd))):
        return "time_exit", "", ""
    if x.underlying_up is not None or x.underlying_down is not None:
        e_spot = data.spot(_ny(int(t["entry_ts"])).date(), _minute(int(t["entry_ts"])))
        s = data.spot(dd, dm)
        if e_spot is not None and s is not None:
            mv = (s / e_spot - 1) * 100
            if x.underlying_up is not None and mv >= x.underlying_up - 1e-9:
                return "underlying_target", "", ""
            if x.underlying_down is not None and -mv >= x.underlying_down - 1e-9:
                return "underlying_stop", "", ""
    if x.profit_target is not None or x.stop_loss is not None:
        return "", "", (f"an exit decided on {dd} at {_hhmm(dm)}, before the plan's time, and ended by the expiration of its legs that "
                         "session with no leg left to fill: the record does not say whether the target or the stop decided it, and the "
                         "prices at the decision are not in it")
    return "", "", ""


def _exits(plan: S.Backtest, trades, per, info, data: _Data, policy: str = "keep_times", sampled=frozenset()) -> tuple[dict, dict]:
    c, late = _Check("exits"), _Check("late_exits")
    x = plan.exits
    has_move = x.underlying_up is not None or x.underlying_down is not None
    n_late = 0
    kinds = {k: 0 for k in EXIT_KINDS}
    n_new = 0
    new_timed = [0, 0]  # 7.1.0 records closed by the time rule: how many, and how many filled after its minute
    for t in trades:
        i = info[_tid(t)]
        if i.get("position") is None:
            c.skip("the trade is not one of the plan's positions")
            continue
        if _is_new(t):
            # engine 7.1.0: the record says how the exit was made (`exit_kind`); a late exit labelled as one and the earliest the
            # rules allow passes, a kind the stored bars contradict fails
            n_new += 1
            kinds[t.get("exit_kind")] = kinds.get(t.get("exit_kind"), 0) + 1
            tr_ = _time_rule(plan, t)
            T_ = t.get("exit_requested_ts")
            if T_ is not None and tr_ is not None and int(T_) == _ts(tr_[0], _eff_minute(tr_, policy)):
                new_timed[0] += 1
                new_timed[1] += int(t.get("exit_ts") or 0) > int(T_)
            probs, unchecked, late_prob = _exit_new(plan, t, data, policy, _tid(t) in sampled)
            p2, u2 = _price_exit_timing(plan, t, data, _tid(t) in sampled)  # engine 7.2.3: when a price exit's condition was met
            pe = t.get("price_exit") if isinstance(t.get("price_exit"), dict) else {}
            if pe.get("late") and _tid(t) in sampled and not p2 and not u2 and data.prices == "intraday" and pe.get("reason") in ("profit_target", "stop_loss"):
                unchecked = ""  # the minute its condition was met is recomputed from the bars above: the late fill is checked by kind below
            probs, unchecked = probs + p2, unchecked or u2
            if probs:
                c.fail(f"trade {_tid(t)} ({t.get('exit_reason')}, {t.get('exit_kind')}): " + "; ".join(dict.fromkeys(probs)))
                per[_tid(t)]["problems"] += probs
            elif unchecked:
                c.skip(unchecked)
            else:
                c.ok_item()
            if late_prob:
                late.fail(f"trade {_tid(t)}: {late_prob}")
            else:
                late.ok_item()
            continue
        reason = str(t.get("exit_reason") or "")
        units = int(t.get("units") or 0)
        basis_u, credit = _trigger(t)
        dec_ts = int(t.get("exit_signal_ts") or t.get("exit_ts") or 0)
        exit_ts = int(t.get("exit_ts") or 0)
        dd, dm = _ny(dec_ts).date(), _minute(dec_ts)
        probs: list[str] = []
        unchecked = ""
        # a `multiple` rule must point the right way for what the trade actually was (bought for a debit, sold for a credit)
        for kind, rule in (("target", x.profit_target), ("stop", x.stop_loss)):
            if rule is not None:
                wrong = _rule_level(rule, basis_u, kind, credit)[1]
                if wrong:
                    probs.append(wrong)
        tr = _time_rule(plan, t)
        timed = False  # this exit is the plan's time rule, to be checked against its moment
        overtaken = False  # an exit decided on an earlier session, never filled, and ended by an expiration
        if _decided_before_settlement(t):
            # decided on the session the position ended on, and finished by the settlement of the legs expiring that session (the
            # published convention: "a position expiring that day may instead be settled at its expiration"): judged as the rule
            # that decided it. The fills and settlements themselves are checked in `prices`, the money in `profit_and_loss`
            rule_name, prob, why = _same_session_rule(plan, t, tr, data)
            if rule_name:
                reason = rule_name
            elif prob:
                probs.append(prob)
                reason = "expiration after an exit"
            elif why:
                unchecked = why
                reason = "expiration after an exit"
        if reason == "expiration after an exit":
            pass  # judged above: no rule of the plan can be named from the record
        elif reason in ("profit_target", "stop_loss"):
            rule = x.profit_target if reason == "profit_target" else x.stop_loss
            if rule is None:
                probs.append(f"closed by a {'profit target' if reason == 'profit_target' else 'stop'}, which the plan does not have")
            elif t.get("exit_signal_ts") and int(t["exit_signal_ts"]) != exit_ts:
                unchecked = "a target or stop whose fill was deferred: the prices at the decision are not in the record"
            else:
                lvl = _rule_level(rule, basis_u, "target" if reason == "profit_target" else "stop", credit)[0]
                tol = CENT + costs_per_unit(plan, t)
                g = _unit_gain(t, at_prints=reason == "profit_target")
                if g is None:
                    unchecked = "a leg has no exit price"
                elif reason == "stop_loss" and -g < lvl - tol:
                    probs.append(f"stopped out with a loss of {-g:.2f} a unit at the exit fills, short of the plan's stop of {lvl:.2f} a unit")
                elif reason == "profit_target" and g < lvl - tol:
                    probs.append(f"closed at the target with a gain of {g:.2f} a unit at the recorded prices, short of the plan's target of {lvl:.2f} a unit")
        elif reason in ("underlying_target", "underlying_stop", "custom_exit", "time_exit", "max_hold", "dte_exit"):
            # the engine's name for an exit says how it was compiled, not which rule of the plan it is: an exit on the
            # underlying must show the move, any other must happen at the moment of the plan's time rule
            mv = None
            if has_move:
                e_spot = data.spot(_ny(int(t["entry_ts"])).date(), _minute(int(t["entry_ts"])))
                s = data.spot(dd, dm)
                mv = None if (e_spot is None or s is None) else (s / e_spot - 1) * 100
            hit = mv is not None and ((x.underlying_up is not None and mv >= x.underlying_up - 1e-9)
                                      or (x.underlying_down is not None and -mv >= x.underlying_down - 1e-9))
            at_time = tr is not None and exit_ts >= _ts(tr[0], min(tr[1], _close_minute(tr[0])))
            if hit:
                pass
            elif tr is not None and reason not in ("underlying_target", "underlying_stop") and (at_time or not has_move):
                timed = True
            elif has_move and mv is None:
                unchecked = "no underlying price at the entry or the exit"
            elif has_move:
                probs.append(f"closed by {reason} when the underlying had moved {mv:+.3f}% from the entry, short of the plan's "
                             f"{' / '.join(f'{w} {v:g}%' for w, v in (('rise', x.underlying_up), ('fall', x.underlying_down)) if v is not None)}")
            else:
                probs.append(f"closed by {reason}, but the plan has no time rule and no exit on the underlying")
        elif reason == "expiration":
            exps = [_d(l["expiration"]) for l in (t.get("legs") or []) if l.get("kind", "option") == "option" and l.get("expiration")]
            front = _session_on_or_before(min(exps)) if exps else None
            at_close = tr is not None and x.time is not None and front == tr[0] and tr[1] >= _close_minute(front)
            # the options expire on a session before the one of the plan's time rule: nothing is left to close at that time
            # (the published convention: an option still open at its expiration is settled)
            gone = tr is not None and front is not None and front < tr[0]
            # an exit decided on an earlier session that could not be filled there (an option had no recorded price for the rest of
            # that session) and was then overtaken by the expiration of a leg: the record calls the whole trade an expiration. The
            # fault is a position held longer than the plan says, the same as any other exit filled on a later session
            held_over = bool(t.get("exit_signal_ts")) and dd < _ny(exit_ts).date()
            if held_over and tr is not None and dec_ts >= _ts(tr[0], min(tr[1], _close_minute(tr[0]))):
                timed = True  # it was the plan's time rule: judged against its moment below
            elif held_over:
                overtaken = True
                unchecked = "an exit decided on an earlier session and overtaken by an expiration: failed under late_exits"
            elif not (x.hold_to_expiration or at_close or gone):
                probs.append("settled at expiration, which only `hold_to_expiration` (or a time exit at the close of the expiration day, or one that "
                             "comes after the options have expired) allows")
            if not held_over and not timed:
                # with no exit decided before the settlement, a leg (or the shares) filled rather than settled can only have been
                # closed by the plan's time exit at the close of that same session, the moment of the settlement
                for l in t.get("legs") or []:
                    r = l.get("exit_reason")
                    if r in SETTLED or r in ("expiration", None, ""):
                        continue
                    lx = int(l.get("exit_ts") or exit_ts)
                    name = "the shares" if l.get("kind") == "stock" else f"leg {l.get('id')}"
                    if l.get("kind") == "stock" and all(o.get("exit_reason") in SETTLED for o in _opt_legs(t)):
                        probs.append(f"the shares were closed by {r} at {_ny(lx):%Y-%m-%d %H:%M} though every option they were held with was settled: "
                                     "they end with them, at the official close")
                    elif not at_close or r in ("profit_target", "stop_loss", "underlying_target", "underlying_stop"):
                        probs.append(f"{name} closed by {r} at {_ny(lx):%Y-%m-%d %H:%M} while the options were settled, with no exit decided "
                                     "before the settlement and no time exit of the plan at that close")
                    elif lx != _ts(front, _close_minute(front)):
                        probs.append(f"{name} closed by the time exit at {_ny(lx):%Y-%m-%d %H:%M}, not at the close of {front} with the settlement")
        else:
            probs.append(f"closed by {reason or 'an unnamed reason'}, which is not one of the plan's exits")
        if tr is not None:
            td, tm = tr
            close_m = _close_minute(td)
            t_eff = min(tm, close_m)
            if tm > close_m and policy != "exit_at_close":
                probs.append(f"the plan's exit time {_hhmm(tm)} does not exist on {td} (the session closes at {_hhmm(close_m)}), "
                             "so no trade may be taken that day")
            if policy == "skip_day" and _early(td):
                probs.append(f"its planned exit session {td} is an early close, which the plan's early_close skip_day leaves out")
            if timed:
                if exit_ts < _ts(td, t_eff):
                    probs.append(f"closed by its time rule on {_ny(exit_ts):%Y-%m-%d %H:%M}, before the plan's {td} {_hhmm(t_eff)}")
                elif dec_ts > _ts(td, t_eff):
                    # a fill may come after the moment (no recorded price yet), but the order must go in at the plan's time
                    probs.append(f"its time rule fired on {dd} {_hhmm(dm)}, after the plan's {td} {_hhmm(t_eff)}")
                elif dec_ts < _ts(td, t_eff):
                    # nor before it: a fill at or after the moment does not make an earlier decision the plan's time rule
                    probs.append(f"its time rule fired on {dd} {_hhmm(dm)}, before the plan's {td} {_hhmm(t_eff)}")
                elif exit_ts > _ts(td, close_m):
                    late.fail(f"trade {_tid(t)}: the plan closes it on {td} at {_hhmm(t_eff)}; it closed {_ny(exit_ts):%Y-%m-%d %H:%M}, "
                              "after that session's close")
                else:
                    late.ok_item()
                    n_late += exit_ts > _ts(td, t_eff)
            elif reason != "expiration" and (dd, dm) > (td, t_eff):
                probs.append(f"closed by {reason} on {dd} {_hhmm(dm)}, after the plan's time exit {td} {_hhmm(t_eff)} should have closed it")
        if overtaken:
            late.fail(f"trade {_tid(t)}: an exit was decided on {dd} at {_hhmm(dm)} and could not be filled on that session; the position was "
                      f"still open on {_ny(exit_ts):%Y-%m-%d}, a later session, when an option of it expired")
        elif not timed and reason != "expiration" and t.get("exit_signal_ts") and _ny(exit_ts).date() > dd:
            # decided on one session and filled on a later one: a leg had no recorded price at all for the rest of that session, so
            # the position was held longer than the plan says (the same fault as a time exit after its session's close)
            late.fail(f"trade {_tid(t)}: its exit ({reason.replace('_', ' ')}) was decided on {dd} at {_hhmm(dm)}; it closed "
                      f"{_ny(exit_ts):%Y-%m-%d %H:%M}, on a later session")
        if probs:
            said = str(t.get("exit_reason") or "")
            c.fail(f"trade {_tid(t)} ({said if said == reason else f'{said}, decided as {reason}'}): " + "; ".join(dict.fromkeys(probs)))
            per[_tid(t)]["problems"] += probs
        elif unchecked:
            c.skip(unchecked)
        else:
            c.ok_item()
    lout = late.out(f"{n_late} of {late.checked - n_new} time exits filled after the plan's time (a leg had no recorded price at that minute) "
                    f"but within the session; a time exit later than the session's close fails, and so does a target, a stop or an "
                    f"exit on the underlying filled on a later session than the one it was decided on, or never filled before an "
                    f"option of the position expired on a later session." if n_new < len(trades) or not trades else "")
    if n_new:
        c.notes.append(f"{n_new} record{'s' if n_new != 1 else ''} of engine 7.1.0 carry their exit kind ("
                       + ", ".join(f"{k} {v}" for k, v in kinds.items() if v) + "): its timing is checked on every trade from the record "
                       "(the fill minute against the decision, the age of each leg's price, the sessions late); against the stored bars "
                       "(the earliest minute at or after the decision at which every leg has a price at most 300 seconds old; failing "
                       "that, at the close of a session that is no leg's last, the legs' last trades of that session when each traded "
                       "that session, else the next session; on a leg's last session its last trades are never an exit, so that leg is "
                       "settled at its expiration while a leg that expires later is closed at that close from its own last trade of the "
                       "session if it traded, and by the same rules on a later session if it did not) on every trade, with each leg's exit_print_ts and exit_print against the stored bar the "
                       "rules use.")
        lout = _late_new_detail(lout, n_new, kinds, new_timed)
    return c.out("each exit must be one the plan contains and happen when the plan says: a time exit decided at the plan's time on the "
                 "right session, neither before nor after it (whatever the engine calls the rule); a target or stop only when the position's gain or loss had reached the "
                 "plan's level at the exit (engine 7.2.3 records: at the recorded prices of the exit against the recorded prices of the entry, "
                 "before slippage and commissions, with no tolerance; and the minute a late one's condition was first met on the legs' last "
                 "known prices recomputed from the bars for the sample. Older records: recomputed from the entry cash: percent of the premium, "
                 "multiple of the entry price, dollars a unit; the commissions of one unit are allowed as tolerance because the plan does not "
                 "say whether the level counts them); an exit on the underlying only when it had moved that far from its price at the entry; expiration "
                 "settlement only when the plan holds to expiration, closes at the close of the expiration day, or has its time exit "
                 "after the options have expired (a trade recorded as an expiration after an exit decided earlier on that session, its other "
                 "legs filled at the close, is judged by the rule that decided it); and nothing after "
                 "the plan's time rule."), lout


# ----------------------------------------------------------------------------- 5b. the exit kinds of engine 7.1.0
def _opt_legs(t: dict) -> list[dict]:
    return [l for l in (t.get("legs") or []) if l.get("kind", "option") == "option" and l.get("id") != "_hedge"]


def _recent(s: dict[int, float], m: int) -> tuple[float, int] | None:
    """(close, end minute) of the last bar that ended by minute m, when its trade is at most 300 seconds old (the bar started at
    most 300 seconds before m)."""
    for b in range(m - 1, m - 1 - MAX_AGE // 60, -1):
        if b in s:
            return s[b], b + 1
    return None


def _last_bar(s: dict[int, float], close_m: int) -> tuple[float, int] | None:
    """(close, end minute) of the last bar of the session that ended by its close, however old."""
    ms = [b for b in s if b + 1 <= close_m]
    if not ms:
        return None
    b = max(ms)
    return s[b], b + 1


def _scan_exit(data: _Data, legs: list[dict], d0: date, m0: int) -> dict:
    """Where the convention's rules 3a to 3f close a position whose exit is decided at (d0, m0), from the stored bars alone:
    {"how": "b" (every leg had a price at most 300 seconds old at minute m; at m0 itself this is case a) | "c" (at the close of a
    session that is no leg's last, every leg had traded that session) | "settle" (still waiting at the close of a leg's last
    session, amendment A1; "prints" holds the last trades of that session of the legs that expire later) | "ends" (the
    stored data ends first; "missing" says whether because a pair is not in the index) | "unread", "d", "m", "prints"}.
    When a leg that expires later did not trade on the session at whose close another is settled, the later ones cannot be sold there:
    they go on together, and "settled" is that first session (V14; until then the whole position was expected to end there, and one
    quiet day of a calendar's later option withheld the result)."""
    spec = [(_d(l["expiration"]), float(l["strike"]), str(l.get("right")), _session_on_or_before(_d(l["expiration"]))) for l in legs]
    last_ix = data.index_last() if data.index_full() else None
    d, m_start, n = d0, m0, 0
    settled: date | None = None
    while n < SCAN_SESSIONS:
        if not cal.is_trading_day(d):
            d += timedelta(days=1)
            m_start = 570
            continue
        n += 1
        live = [i for i, x in enumerate(spec) if x[3] >= d]
        if not live:
            return {"how": "settle", "d": d}
        if last_ix is not None and d > last_ix:
            return {"how": "ends", "d": d, "missing": False}
        ser = {}
        for i in live:
            exp, k, r, _ = spec[i]
            st = data.pair_status(d, exp, k, r)
            if st is None:
                return {"how": "ends", "d": d, "missing": True, "pair": _occ(data.sym, exp, k, r)}
            s = data.series(d, exp, k, r)
            if s is None:
                if st == "empty":
                    s = {}
                else:
                    return {"how": "unread", "d": d}
            ser[i] = s
        close_m = _close_minute(d)
        # on a leg's LAST session its close is the leg's settlement (ruling R1, amendment A1), never a fill from the bars that ended
        # by then: the scan for a minute with a recent price for every leg stops before that close (review E2: a waiting exit
        # that reached 16:00 of the expiration with fresh 15:59 prints was expected "delayed" at 16:00, and a correct run withheld)
        last_m = close_m - 1 if any(spec[i][3] == d for i in live) else close_m
        for m in range(max(m_start, 570), last_m + 1):
            got = []
            for i in live:
                p = _recent(ser[i], m)
                if p is None:
                    break
                got.append(p)
            else:
                return {"how": "b", "d": d, "m": m, "prints": dict(zip(live, got)), "settled": settled}
        lasts = {i: _last_bar(ser[i], close_m) for i in live}
        if any(spec[i][3] == d for i in live):
            # amendment A1: on a leg's LAST session its last trades of the session are not an exit (rule c never closes it
            # there): a waiting exit that reaches that close settles the leg. The legs of a later expiration are treated by c and d
            # among themselves: closed at this close from their last trades of the session when each traded this session ("prints"),
            # otherwise all of them are carried on
            later = {i: p for i, p in lasts.items() if spec[i][3] > d}
            if all(p is not None for p in later.values()):
                return {"how": "settle", "d": d, "m": close_m, "prints": later, "settled": settled}
            settled = settled or d
        elif all(p is not None for p in lasts.values()):
            return {"how": "c", "d": d, "m": close_m, "prints": lasts, "settled": settled}
        d += timedelta(days=1)
        m_start = 570
    return {"how": "unread", "d": d}


def _scan_words(res: dict, d0: date, m0: int) -> str:
    how, d = res["how"], res["d"]
    if res.get("settled"):
        return (f"a leg was settled at the close of {res['settled']}, its last session, on which a later option did not trade; of the options left, "
                + _scan_words({**res, "settled": None}, d0, m0))
    if how == "b":
        if (d, res["m"]) == (d0, m0):
            return f"every leg had a recorded price at most {MAX_AGE} seconds old at the decision {d} {_hhmm(m0)}"
        return f"the first minute from the decision on at which every leg had a recorded price at most {MAX_AGE} seconds old is {d} {_hhmm(res['m'])}"
    if how == "c":
        return (f"no minute from the decision on had a recent price for every leg before the close of {d}, where every leg had traded "
                "that session (its last trades of the session)")
    if how == "settle":
        return (f"no minute from the decision {d0} {_hhmm(m0)} to the close of {d}, a leg's last session, had a recent price for every "
                "leg, and on a leg's last session its last trades of the session are not an exit: the leg is settled (amendment A1)")
    if how == "ends":
        return (f"the pair {res.get('pair')} of {d} is not in the index" if res.get("missing")
                else f"the stored data ends before {d} with no minute qualifying")
    return f"the stored prices of {d} could not be read"


def _expected_kind(res: dict, d0: date, m0: int) -> tuple[str, int | None]:
    how, d = res["how"], res["d"]
    if res.get("settled") and how in ("b", "c"):
        return "settlement", _ts(d, res["m"])  # a leg was settled on the way: the kind is that, the end is where the others were sold
    if how == "b":
        if (d, res["m"]) == (d0, m0):
            return ("on_time" if all(e == m0 for _, e in res["prints"].values()) else "older_trade"), _ts(d, m0)
        return "delayed", _ts(d, res["m"])
    if how == "c":
        return ("older_trade" if d == d0 else "delayed"), _ts(d, res["m"])
    if how == "settle":
        return "settlement", _ts(d, _close_minute(d))
    return "unavailable", None


def _kind_record(t: dict, T: int | None, kind: str, exit_ts: int, prices: str = "intraday") -> list[str]:
    """What the record itself says about its exit kind, without the stored bars (checked on every trade). The exit print time and age
    are demanded only on trade prints (intraday); on end-of-day quotes or modeled prices a leg carries none (see _entry_prints)."""
    probs = []
    opts = _opt_legs(t)
    settled = [l for l in opts if l.get("exit_reason") in SETTLED]
    filled = [l for l in opts if l.get("exit_reason") not in SETTLED]
    ages = []
    for l in filled:
        pts, age = l.get("exit_print_ts"), l.get("exit_print_age_seconds")
        lx = int(l.get("exit_ts") or exit_ts)
        if lx != exit_ts:
            probs.append(f"leg {l.get('id')} closed at {_ny(lx):%Y-%m-%d %H:%M}, the position at {_ny(exit_ts):%Y-%m-%d %H:%M}: legs are closed together")
        if prices != "intraday":
            if w := _source_problem(l, prices, "exit"):
                probs.append(w)
            continue
        if pts is None or age is None:
            probs.append(f"leg {l.get('id')} carries no exit_print_ts / exit_print_age_seconds")
            continue
        if int(age) != lx - int(pts):
            probs.append(f"leg {l.get('id')}: exit_print_age_seconds {age} is not exit_ts minus exit_print_ts ({lx - int(pts)})")
        ages.append(int(age))
    for l in settled:
        if l.get("exit_print_ts") is not None or l.get("exit_print_age_seconds") is not None:
            probs.append(f"leg {l.get('id')} was settled but carries an exit print time or age")
    dX = _ny(exit_ts).date()
    close_x = _ts(dX, _close_minute(dX))
    if T is not None:
        dT = _ny(T).date()
        if exit_ts < T:
            probs.append(f"closed at {_ny(exit_ts):%Y-%m-%d %H:%M}, before its decision {_ny(T):%Y-%m-%d %H:%M}")
        late_s = max(0, len(cal.trading_days(dT, dX)) - 1)
        if t.get("exit_sessions_late") != late_s:
            probs.append(f"exit_sessions_late {t.get('exit_sessions_late')!r} recorded; {late_s} sessions lie between the decision "
                         f"({dT}) and the exit ({dX})")
    elif t.get("exit_sessions_late") is not None:
        # rulings R4 and R12: no exit was decided (the position simply reached expiration), so no session can be late
        probs.append(f"exit_sessions_late {t.get('exit_sessions_late')!r} recorded with no exit decided (exit_requested_ts is null): "
                     "it must be null (ruling R12, enforcing R4)")
    # engine 7.2.4 (review2 E2-5, docs/PLAN_BACKTEST.md): a leg settled at its own expiration on a session BEFORE the one on which a
    # rule decided to close the rest is not part of that exit; the kind is that of the rule's exit. A leg settled on the session of the
    # decision or later still makes the kind settlement
    settling = [l for l in settled if not (T is not None and l.get("exit_ts") and _ny(int(l["exit_ts"])).date() < _ny(T).date())]
    if kind in ("on_time", "older_trade", "delayed") and settling:
        probs.append(f"recorded as {kind}, but leg {settling[0].get('id')} was settled (the kind is then settlement)")
    if kind == "on_time":
        if T is None or exit_ts != T:
            probs.append("recorded as on time, but it was not closed at the minute its exit was decided")
        if any(a != 0 for a in ages):
            probs.append(f"recorded as on time, but a leg's price was {max(ages)} seconds old")
    elif kind == "older_trade":
        at_t = T is not None and exit_ts == T
        at_close = T is not None and exit_ts == close_x and dX == _ny(T).date()
        if not (at_t or at_close):
            probs.append("recorded as an older trade, but it was neither closed at its decision nor at the close of that session")
        elif at_t and not at_close and not any(60 <= a <= MAX_AGE - 60 for a in ages):
            probs.append(f"recorded as an older trade at its decision, but no leg's print bar ended 60 to {MAX_AGE - 60} seconds before it")
        # ages count from the end of the one-minute bar: its trade is up to 60 s older (V13 fix 2)
        if at_t and any(a + 60 > MAX_AGE for a in ages) and not at_close:
            probs.append(f"closed at its decision with a leg's price up to {max(ages) + 60} seconds old, more than {MAX_AGE}")
    elif kind == "delayed":
        if T is None or exit_ts <= T:
            probs.append("recorded as delayed, but it was not closed later than its decision")
        elif dX == _ny(T).date() and any(a + 60 > MAX_AGE for a in ages):
            probs.append("recorded as delayed on the session of its decision with a leg's price more than 300 seconds old: that is the "
                         "session's close at the last trades, an older trade")
    elif kind == "settlement":
        if not settled:
            probs.append("recorded as a settlement, but no leg was settled")
        else:
            last = min(_session_on_or_before(_d(l["expiration"])) for l in settled)
            if dX < last:
                probs.append(f"recorded as a settlement on {dX}, before the last session of its settled leg ({last})")
    return probs


def _close_of_expiration(t: dict, T: int | None, kind: str, exit_ts: int, opts: list[dict]) -> list[str]:
    """Ruling R1: an exit decided AT the close of a leg's last session is that leg's expiration. The position is settled
    (kind "settlement", exit_reason "expiration"), at that close (exit_ts = T), and every leg whose last session it is is settled
    against the official close (a settled exit_reason, exit_basis set): it is never priced from the last intraday bar and never
    on time. The other legs close by their own rules, as checked elsewhere."""
    if T is None:
        return []
    dT = _ny(T).date()
    if _minute(T) != _close_minute(dT) or not cal.is_trading_day(dT):
        return []
    expiring = [l for l in opts if l.get("expiration") and _session_on_or_before(_d(l["expiration"])) == dT]
    if not expiring:
        return []
    at = f"{dT} {_hhmm(_close_minute(dT))}"
    probs = []
    if kind != "settlement":
        probs.append(f"its exit was decided at the close of {at}, the last session of leg {expiring[0].get('id')}: that is the leg's "
                     f"expiration (ruling R1), so the kind is settlement, not {kind}")
    # a leg that expires later and did not trade that session cannot be sold at its close: the position goes on with it, and the bars say
    # until when (_kind_bars)
    goes_on = exit_ts > T and len(expiring) < len(opts)
    if exit_ts != T and not goes_on:
        probs.append(f"its exit was decided at the close of {at}, a leg's expiration, but it closed {_ny(exit_ts):%Y-%m-%d %H:%M}, "
                     "not at that close with the settlement")
    if str(t.get("exit_reason") or "") != "expiration" and not goes_on:
        probs.append(f"its exit was decided at the close of {at}, a leg's expiration, but its exit_reason is "
                     f"{t.get('exit_reason')!r}, not 'expiration'")
    for l in expiring:
        if l.get("exit_reason") not in SETTLED or not l.get("exit_basis"):
            probs.append(f"leg {l.get('id')} expires that session and was decided out at its close, but it was not settled against the "
                         f"official close (exit_reason {l.get('exit_reason')!r}, exit_basis {l.get('exit_basis')!r}): it was priced "
                         "from an intraday bar")
    return probs


def _exit_new(plan: S.Backtest, t: dict, data: _Data, policy: str, in_sample: bool) -> tuple[list[str], str, str]:
    """(problems, why not checkable, late-exit problem) of one 7.1.0 record's exit."""
    x = plan.exits
    has_move = x.underlying_up is not None or x.underlying_down is not None
    probs: list[str] = []
    unchecked = ""
    kind = t.get("exit_kind")
    reason = str(t.get("exit_reason") or "")
    units = int(t.get("units") or 0)
    basis_u, credit = _trigger(t)
    T = int(t["exit_requested_ts"]) if t.get("exit_requested_ts") is not None else None
    exit_ts = int(t.get("exit_ts") or 0)
    e_ts = int(t["entry_ts"])
    opts = _opt_legs(t)
    if kind not in EXIT_KINDS:
        return [f"exit_kind {kind!r} is none of {', '.join(EXIT_KINDS)}"], "", ""
    if kind == "unavailable":
        return ["an exit with no price (unavailable) is in the trades: it belongs in `_unresolved`, in no figure"], "", ""
    if not exit_ts:
        return ["the trade has no exit_ts"], "", ""
    for k_, rule in (("target", x.profit_target), ("stop", x.stop_loss)):
        if rule is not None:
            wrong = _rule_level(rule, basis_u, k_, credit)[1]
            if wrong:
                probs.append(wrong)
    tr = _time_rule(plan, t)
    front = min((_session_on_or_before(_d(l["expiration"])) for l in opts), default=None)
    timed = False
    # 1. the rule that decided the exit, and whether T is its moment
    if T is None:
        if kind != "settlement":
            probs.append(f"recorded as {kind} with no exit decided (exit_requested_ts is null)")
        at_close = tr is not None and x.time is not None and front == tr[0] and tr[1] >= _close_minute(front)
        gone = tr is not None and front is not None and front < tr[0]
        if not (x.hold_to_expiration or at_close or gone):
            probs.append("settled at expiration with no exit decided, which only `hold_to_expiration` (or a time exit at the close of the "
                         "expiration day, or one that comes after the options have expired) allows")
    else:
        dd, dm = _ny(T).date(), _minute(T)
        if T < e_ts:
            probs.append(f"its exit was decided at {dd} {_hhmm(dm)}, before the entry")
        rule: str | None = reason
        if reason in ("expiration", "") or reason in SETTLED:
            named = {str(l.get("exit_reason") or "") for l in (t.get("legs") or [])
                     if l.get("exit_reason") not in SETTLED and l.get("exit_reason") not in ("expiration", None, "")}
            rule = None
            if len(named) > 1:
                probs.append(f"the legs filled at the exit name different rules ({', '.join(sorted(named))})")
            elif named:
                rule = named.pop()
            elif tr is not None and dd == tr[0] and T == _ts(tr[0], _eff_minute(tr, policy)):
                rule = "time_exit"
            else:
                mv = _move(data, t, dd, dm) if has_move else None
                if mv is not None and ((x.underlying_up is not None and mv >= x.underlying_up - 1e-9)
                                       or (x.underlying_down is not None and -mv >= x.underlying_down - 1e-9)):
                    rule = "underlying_target" if mv > 0 else "underlying_stop"
                elif x.profit_target is not None or x.stop_loss is not None:
                    unchecked = (f"an exit decided on {dd} at {_hhmm(dm)} and ended by a settlement: the record does not say whether the "
                                 "target or the stop decided it")
                else:
                    probs.append(f"an exit decided on {dd} at {_hhmm(dm)} that no rule of the plan makes")
        if rule in ("profit_target", "stop_loss"):
            r_ = x.profit_target if rule == "profit_target" else x.stop_loss
            if r_ is None:
                probs.append(f"closed by a {'profit target' if rule == 'profit_target' else 'stop'}, which the plan does not have")
            elif exit_ts != T or kind not in ("on_time", "older_trade") or any(l.get("exit_reason") in SETTLED for l in opts):
                unchecked = unchecked or "a target or stop whose fill came after its decision: the prices at the decision are not in the record"
            elif _recorded(t):
                # engine 7.2.3: both at recorded prices, before slippage and commissions, so no tolerance beyond float noise: the
                # exit's own recorded prices must show the level reached (a stop that fired on slipped prices fails here)
                k_ = "target" if rule == "profit_target" else "stop"
                lvl = _rule_level(r_, basis_u, k_, credit)[0]
                g = _unit_gain_rec(t)
                if g is None:
                    unchecked = "a leg has no recorded exit price"
                elif not _met(k_, g, lvl):
                    probs.append(f"closed at the {k_} with a {'gain' if k_ == 'target' else 'loss'} of {g if k_ == 'target' else -g:.2f} a unit at the "
                                 f"recorded prices (entry and exit, before slippage), short of the plan's {k_} of {lvl:.2f} a unit")
            else:
                lvl = _rule_level(r_, basis_u, "target" if rule == "profit_target" else "stop", credit)[0]
                tol = CENT + costs_per_unit(plan, t)
                g = _unit_gain(t, at_prints=rule == "profit_target")
                if g is None:
                    unchecked = "a leg has no exit price"
                elif rule == "stop_loss" and -g < lvl - tol:
                    probs.append(f"stopped out with a loss of {-g:.2f} a unit at the exit fills, short of the plan's stop of {lvl:.2f} a unit")
                elif rule == "profit_target" and g < lvl - tol:
                    probs.append(f"closed at the target with a gain of {g:.2f} a unit at the recorded prices, short of the plan's target of {lvl:.2f} a unit")
        elif rule in ("underlying_target", "underlying_stop", "custom_exit", "time_exit", "max_hold", "dte_exit"):
            mv = _move(data, t, dd, dm) if has_move else None
            hit = mv is not None and ((x.underlying_up is not None and mv >= x.underlying_up - 1e-9)
                                      or (x.underlying_down is not None and -mv >= x.underlying_down - 1e-9))
            if hit:
                pass
            elif tr is not None and rule not in ("underlying_target", "underlying_stop"):
                timed = True
            elif has_move and mv is None:
                unchecked = "no underlying price at the entry or the decision"
            elif has_move:
                probs.append(f"closed by {rule} when the underlying had moved {mv:+.3f}% from the entry, short of the plan's "
                             f"{' / '.join(f'{w} {v:g}%' for w, v in (('rise', x.underlying_up), ('fall', x.underlying_down)) if v is not None)}")
            else:
                probs.append(f"closed by {rule}, but the plan has no time rule and no exit on the underlying")
        elif rule is not None:
            probs.append(f"closed by {rule or 'an unnamed reason'}, which is not one of the plan's exits")
        if tr is not None:
            td, tm = tr
            close_m = _close_minute(td)
            t_eff = _eff_minute(tr, policy)
            if tm > close_m and policy != "exit_at_close":
                probs.append(f"the plan's exit time {_hhmm(tm)} does not exist on {td} (the session closes at {_hhmm(close_m)}), "
                             "so no trade may be taken that day")
            if policy == "skip_day" and _early(td):
                probs.append(f"its planned exit session {td} is an early close, which the plan's early_close skip_day leaves out")
            if timed and T != _ts(td, t_eff):
                probs.append(f"its time rule decided the exit at {dd} {_hhmm(dm)}; the plan's moment is {td} {_hhmm(t_eff)}"
                             + (" (the session's close, under early_close exit_at_close)" if tm > close_m else ""))
            elif not timed and (dd, dm) > (td, t_eff):
                probs.append(f"decided by {rule or 'a rule'} on {dd} {_hhmm(dm)}, after the plan's time exit {td} {_hhmm(t_eff)} should have decided it")
    # 2. the kind against the record's own timing (every trade)
    probs += _kind_record(t, T, kind, exit_ts, data.prices)
    probs += _close_of_expiration(t, T, kind, exit_ts, opts)
    # 3. sessions stored only in part that the position was open on
    d0, dX = _ny(e_ts).date(), _ny(exit_ts).date()
    held = sorted(p for p in data.partial_sessions() if d0 <= p <= dX)
    flagged = PARTIAL_FLAG in (t.get("flags") or [])
    if held and not flagged:
        probs.append(f"open on {held[0]}, a session stored only in part, without the flag {PARTIAL_FLAG}")
    elif flagged and not held:
        probs.append(f"flagged {PARTIAL_FLAG}, but no session it was open on is stored only in part")
    # 4. the late-exit view: a late exit is no failure in itself, a late exit labelled as made at its decision is
    late_prob = ""
    if T is not None and exit_ts > T and kind == "on_time":
        late_prob = f"closed {_ny(exit_ts):%Y-%m-%d %H:%M}, after its decision {_ny(T):%Y-%m-%d %H:%M}, but labelled on time"
    elif T is not None and kind == "older_trade" and _ny(exit_ts).date() != _ny(T).date():
        late_prob = f"closed on {_ny(exit_ts).date()}, a later session than its decision ({_ny(T).date()}), but labelled an older trade"
    # 5. the stored bars, on EVERY trade (convention section 3: "on every trade for the timing"). Whether an exit made at its
    # decision is on_time or older_trade can only be told from the bars (the record's own exit_print_ts and age are what is
    # being checked), so the bars from the decision to the exit are read for every trade, not only the sample; once read, the
    # close of the bar each leg's price comes from is compared with its exit_print on every trade too (the sample's prices
    # check adds the fills after slippage). `in_sample` no longer narrows this.
    if T is not None and data.prices == "intraday" and opts:
        p, u = _kind_bars(t, T, kind, exit_ts, opts, data)
        probs += p
        unchecked = unchecked or u
    return probs, unchecked, late_prob


def _eff_minute(tr: tuple[date, int], policy: str) -> int:
    """The minute a time rule decides on its session: the plan's minute, or the close when that minute is later (under
    exit_at_close the close is the moment; under the other policies such a trade fails apart)."""
    return min(tr[1], _close_minute(tr[0]))


def _move(data: _Data, t: dict, d: date, m: int) -> float | None:
    e = data.spot(_ny(int(t["entry_ts"])).date(), _minute(int(t["entry_ts"])))
    s = data.spot(d, m)
    return None if (e is None or s is None) else (s / e - 1) * 100


def _kind_bars(t: dict, T: int, kind: str, exit_ts: int, opts: list[dict], data: _Data) -> tuple[list[str], str]:
    """The exit kind against the stored bars: the earliest minute the rules allow, from the decision on."""
    d0, m0 = _ny(T).date(), _minute(T)
    res = _scan_exit(data, opts, d0, m0)
    if res["how"] == "unread":
        return [], "the stored option prices of a session from the decision to the exit could not be read"
    if res["how"] == "ends" and res.get("missing"):
        return [], f"a contract-day from the decision on is not in the index ({_scan_words(res, d0, m0)}): judged under coverage"
    want, fill = _expected_kind(res, d0, m0)
    words = _scan_words(res, d0, m0)
    if kind == "settlement" and res["how"] == "settle" and res["d"] == d0 and exit_ts == T and any(
            m0 == _close_minute(d0) and _session_on_or_before(_d(l["expiration"])) == d0 for l in opts):
        # an exit decided at the close of the session a leg expires on IS that expiration: the leg is settled, not sold
        return [], ""
    if want != kind:
        return [f"recorded as {kind}, but the stored bars make it {want}: {words}"], ""
    if fill is not None and fill != exit_ts:
        return [f"closed {_ny(exit_ts):%Y-%m-%d %H:%M}; the earliest minute the rules allow is {_ny(fill):%Y-%m-%d %H:%M} ({words})"], ""
    probs = []
    if res["how"] in ("b", "c", "settle"):
        for i, l in enumerate(opts):
            got = (res.get("prints") or {}).get(i)
            if got is None or (res["how"] == "settle" and l.get("exit_reason") in SETTLED):
                continue
            px, end_m = got
            want_ts = _ts(res["d"], end_m)
            if l.get("exit_print_ts") is not None and int(l["exit_print_ts"]) != want_ts:
                probs.append(f"leg {l.get('id')}: exit_print_ts {_ny(int(l['exit_print_ts'])):%Y-%m-%d %H:%M}, but the bar the rules use "
                             f"ends {_ny(want_ts):%Y-%m-%d %H:%M}")
            ep = _num(l.get("exit_print"))
            if ep is not None and abs(ep - px) > CENT / 2:
                probs.append(f"leg {l.get('id')}: exit_print {ep:.2f}, the stored bar's close is {px:.2f}")
    return probs, ""


def _late_new_detail(lout: dict, n_new: int, kinds: dict, timed: list[int]) -> dict:
    head = (f"{timed[1]} of {timed[0]} time exits filled after the plan's time (a leg had no recorded price at that minute)." if not lout["detail"]
            else "")
    extra = head + " " + (f"{n_new} record{'s' if n_new != 1 else ''} of engine 7.1.0: a late exit is not a failure in itself ({kinds.get('delayed', 0)} "
             f"delayed, {kinds.get('older_trade', 0)} at an older trade or the session's close, {kinds.get('settlement', 0)} settled); one "
             "fails here only when it is labelled as made at its decision (on time, or an older trade on a later session). Whether "
             "each is the earliest the rules allow is judged under exits.")
    lout["detail"] = (lout["detail"] + " " + extra.strip()).strip()
    return lout


def _unresolved(plan: S.Backtest, trades, unres, moments, positions, data: _Data, policy: str) -> dict:
    """Positions with no exit price (case f): really unresolvable on the stored data, in no figure, and each from a planned moment."""
    c = _Check("unresolved")
    ids = {_tid(t) for t in trades}
    labels = {p.label.strip().lower(): p.label for p in positions}
    want = set()
    for m in moments or []:
        lab = str(m.get("position") or positions[0].label).strip().lower()
        want.add((labels.get(lab, lab), _d(m["date"]).isoformat(), int(m["minute"])))

    def key(t):
        pos = _position_of(t, positions)
        sig = int(t.get("signal_ts") or t.get("entry_ts"))
        return (pos.label if pos else None), _ny(sig).date().isoformat(), _minute(sig)

    used = {key(t) for t in trades}
    seen: set = set()
    for u in unres:
        probs, unchecked = [], ""
        k = key(u)
        if _tid(u) in ids:
            probs.append("its id is also in the trades")
        if u.get("exit_kind") != "unavailable":
            probs.append(f"exit_kind {u.get('exit_kind')!r}, not unavailable")
        for f in ("pnl", "gross_pnl", "exit_cash", "exit_ts", "exit_time"):
            if u.get(f) is not None:
                probs.append(f"{f} is {u.get(f)!r}; it must be null (no exit price exists)")
        for l in u.get("legs") or []:
            for f in ("exit_price", "exit_print"):
                if l.get(f) is not None:
                    probs.append(f"leg {l.get('id')}: {f} is {l.get(f)!r}; it must be null")
        if k[0] is None:
            probs.append(f"its strategy {u.get('strategy')!r} is none of the plan's positions")
        elif k not in want:
            probs.append(f"opened on {k[1]} at {_hhmm(k[2])}, not one of the plan's moments for {k[0]!r}")
        elif k in used:
            probs.append(f"the moment {k[1]} {_hhmm(k[2])} also holds a trade in the trades")
        elif k in seen:
            probs.append(f"a second unresolved position at the moment {k[1]} {_hhmm(k[2])}")
        seen.add(k)
        opts = _opt_legs(u)
        T = u.get("exit_requested_ts")
        if data.prices != "intraday" or not opts:
            unchecked = "only recorded one-minute option trades can show where the stored data ends"
        elif T is not None:
            res = _scan_exit(data, opts, _ny(int(T)).date(), _minute(int(T)))
            if res["how"] == "unread":
                unchecked = "the stored option prices of a session after the decision could not be read"
            elif res["how"] != "ends":
                want_k, fill = _expected_kind(res, _ny(int(T)).date(), _minute(int(T)))
                probs.append(f"the stored data allows an exit ({want_k}"
                             + (f" at {_ny(fill):%Y-%m-%d %H:%M}" if fill else "") + f"): {_scan_words(res, _ny(int(T)).date(), _minute(int(T)))}")
        else:
            # no exit decided: the stored data must end before the plan's time exit or the settlement of a leg
            tr = _time_rule(plan, u)
            front = min(_session_on_or_before(_d(l["expiration"])) for l in opts)
            end = min(tr[0], front) if tr is not None else front
            d0 = _ny(int(u["entry_ts"])).date()
            last_ix = data.index_last() if data.index_full() else None
            if last_ix is None:
                unchecked = "the store's option-bar index does not name its contracts"
            else:
                gap = next((d for d in cal.trading_days(d0, end) if d > last_ix or any(
                    data.pair_status(d, _d(l["expiration"]), float(l["strike"]), str(l.get("right"))) is None for l in opts)), None)
                if gap is None:
                    probs.append(f"no exit was decided, yet the stored data reaches {end}, where the plan's time exit or a settlement closes it")
        if probs:
            c.fail(f"unresolved trade {_tid(u)}: " + "; ".join(probs))
        elif unchecked:
            c.skip(unchecked)
        else:
            c.ok_item()
    return c.out(f"{len(unres)} position{'s' if len(unres) != 1 else ''} with no exit price (unavailable): each must be absent from the "
                 "trades, have null exit prices and P&L, come from one of the plan's moments that no trade holds, and the stored data "
                 "must really end (the store's last session, or a contract-day not in the index) before any minute from its decision "
                 "on has a recent price for every leg, before the close of a session that is no leg's last at which every leg had "
                 "traded that session, and before the close of a leg's last session (where that leg is settled). They are in no "
                 "figure: the audit's "
                 "summary leaves them out and counts them only under exit_kinds.unavailable.")


def costs_per_unit(plan: S.Backtest, t: dict) -> float:
    """Commissions of opening and closing one unit of the trade's options."""
    n = sum(abs(_signed(l)) for l in (t.get("legs") or []) if l.get("kind", "option") == "option")
    return 2 * n * plan.costs.commission_per_contract


# ----------------------------------------------------------------------------- 6. missed exits
def _close_side(data: _Data, d: date, m: int, l: dict, units: int, costs: S.Costs) -> tuple[float, float] | None:
    """(recorded price, closing fill, recorded price the closing fill starts from) of a leg at a minute: the trade print (all three from
    it), or the end-of-day quote's middle, its bid or ask made worse by the slippage, and that bid or ask."""
    exp, k, right = _d(l["expiration"]), float(l["strike"]), l["right"]
    side = -1 if _qty(l, units) > 0 else 1  # closing: a bought leg is sold
    if data.prices == "intraday":
        p = data.price(d, exp, k, right, m)
        return None if p is None else (p, _worse(p, side, costs), p)
    q = data.quote(d, exp, k, right)
    b, a = (_num(q.get("bid")), _num(q.get("ask"))) if q else (None, None)
    if b is None or a is None or a < b:
        return None
    return (a + b) / 2, _worse(a if side > 0 else b, side, costs), (a if side > 0 else b)


def _missed(plan: S.Backtest, trades, per, info, data: _Data, sample) -> dict:
    c = _Check("missed_exits")
    x = plan.exits
    rules = []
    if x.underlying_up is not None or x.underlying_down is not None:
        rules.append("underlying")
    if (x.profit_target or x.stop_loss) and data.prices in ("intraday", "end_of_day"):
        rules.append("premium")
    if not rules:
        return c.out("the plan has no target, stop or underlying exit that a trade could have missed" +
                     (" that recorded prices can follow" if (x.profit_target or x.stop_loss) else "") + ".", ok=True)
    for t in sample:
        i = info[_tid(t)]
        if i.get("position") is None:
            continue
        units = int(t.get("units") or 0)
        e_ts = int(t["entry_ts"])
        dec_ts = int(t.get("exit_requested_ts") or t.get("exit_signal_ts") or t.get("exit_ts") or e_ts)
        dec_d, dec_m = _ny(dec_ts).date(), _minute(dec_ts)
        d0, m0 = _ny(e_ts).date(), _minute(e_ts)
        e_spot = data.spot(d0, m0)
        basis_u, credit = _trigger(t)
        recd = _recorded(t)
        tol = CENT + costs_per_unit(plan, t)
        stop_l = _rule_level(x.stop_loss, basis_u, "stop", credit)[0] if x.stop_loss else None
        tgt_l = _rule_level(x.profit_target, basis_u, "target", credit)[0] if x.profit_target else None
        opt = [l for l in (t.get("legs") or []) if l.get("kind", "option") == "option"]
        stock = [l for l in (t.get("legs") or []) if l.get("kind") == "stock"]
        first_exp = min((_session_on_or_before(_d(l["expiration"])) for l in opt), default=None)
        found, unread = None, False
        d = d0
        while d <= dec_d and not found:
            if not cal.is_trading_day(d):
                d += timedelta(days=1)
                continue
            close_m = _close_minute(d)
            lo = m0 + 1 if d == d0 else 571
            hi = min(close_m, dec_m - 1) if d == dec_d else close_m
            if first_exp is not None and d == first_exp:
                hi = min(hi, close_m - 1)  # at the expiring legs' close nothing is traded any more
            if "underlying" in rules and e_spot is not None and data.bars(d):
                for m in range(lo, hi + 1):
                    s = data.spot(d, m)
                    if s is None:
                        continue
                    mv = (s / e_spot - 1) * 100
                    if x.underlying_up is not None and mv >= x.underlying_up - 1e-9:
                        found = f"the underlying was {mv:+.3f}% from the entry at {d} {_hhmm(m)}, at or past the plan's rise of {x.underlying_up:g}%"
                    elif x.underlying_down is not None and -mv >= x.underlying_down - 1e-9:
                        found = f"the underlying was {mv:+.3f}% from the entry at {d} {_hhmm(m)}, at or past the plan's fall of {x.underlying_down:g}%"
                    if found:
                        break
            elif "underlying" in rules:
                unread = True
            if "premium" in rules and not found and (first_exp is None or d <= first_exp):
                if not data.stored(d, _d(opt[0]["expiration"]) if opt else None):
                    unread = True
                minutes = range(lo, hi + 1) if data.prices == "intraday" else ([close_m] if lo <= close_m <= hi else [])
                for m in minutes:
                    g_print = g_fill = g_rec = 0.0
                    ok = True
                    for l in opt:
                        px = _close_side(data, d, m, l, units, plan.costs)
                        e_rec = _rec_in(l) if recd else None
                        if px is None or (recd and e_rec is None):
                            ok = False
                            break
                        q, mult, e = _qty(l, units), _mult(l), float(l["entry_price"])
                        g_print += q * mult * (px[0] - e)
                        g_fill += q * mult * (px[1] - e)
                        if recd:
                            g_rec += q * mult * (px[2] - e_rec)
                    s = data.spot(d, m) if stock else None
                    if not ok or (stock and s is None):
                        continue
                    for l in stock:
                        q = _qty(l, units)
                        g_print += q * (s - float(l["entry_price"]))
                        g_fill += q * (s - float(l["entry_price"]))
                        g_rec += q * (s - (_rec_in(l) or float(l["entry_price"])))
                    g_print, g_fill, g_rec = g_print / units, g_fill / units, g_rec / units
                    if recd:
                        # engine 7.2.3: the rule is on recorded prices from the recorded entry, so a minute before the exit at which they
                        # had reached a level is a missed exit (no tolerance for slippage or commissions, which never move a trigger). V14:
                        # a level met exactly is met; before, a target touched to the cent and not carried out was confirmed
                        if stop_l is not None and _met("stop", g_rec, stop_l):
                            found = f"at {d} {_hhmm(m)} the position had lost {-g_rec:.2f} a unit at the recorded prices, at or past the plan's stop of {stop_l:.2f}"
                        elif tgt_l is not None and _met("target", g_rec, tgt_l):
                            found = f"at {d} {_hhmm(m)} the position had gained {g_rec:.2f} a unit at the recorded prices, at or past the plan's target of {tgt_l:.2f}"
                    # older records: what the recorded prices show beyond doubt: a loss past the stop even before slippage, a gain past the target even after it
                    elif stop_l is not None and -g_print >= stop_l + tol:
                        found = f"at {d} {_hhmm(m)} the position had lost {-g_print:.2f} a unit at the recorded prices, past the plan's stop of {stop_l:.2f}"
                    elif tgt_l is not None and g_fill >= tgt_l + tol:
                        found = (f"at {d} {_hhmm(m)} the position had gained {g_fill:.2f} a unit even at the closing fills, "
                                 f"past the plan's target of {tgt_l:.2f}")
                    if found:
                        break
            d += timedelta(days=1)
        if found:
            why = f"closed by {t.get('exit_reason')} at {_ny(dec_ts):%Y-%m-%d %H:%M}, but {found}"
            c.fail(f"trade {_tid(t)}: {why}")
            per[_tid(t)]["problems"].append(why)
        elif unread:
            c.skip("prices of a session in the holding period are not stored")
        else:
            c.ok_item()
    what = " and ".join({"underlying": "the underlying's move", "premium": "the position's recorded prices against the target and stop"}[r] for r in rules)
    every = "minute by minute" if data.prices == "intraday" else "at every session's close"
    recd = bool(trades) and all(_recorded(t) for t in trades)
    return c.out(f"for {len(sample)} sampled trades (of {len(trades)}) {what} were followed {every} from the entry to the exit: none "
                 + ("may have reached one of the plan's levels before the minute the trade's exit was decided (targets and stops are checked "
                    "on recorded prices against the entry at recorded prices, before slippage and commissions, as engine 7.2.3 records them: "
                    "so the exit's minute is the first at which every leg had a recent trade and the level was reached)." if recd else
                    f"may have passed one of the plan's levels before the trade was closed (a stop counts when the loss at the recorded "
                    f"prices, before slippage, was past it by more than the commissions of a unit; a target when the gain after slippage was)."))


def _worse(p: float, side: int, costs: S.Costs) -> float:
    """A fill at recorded price p made worse by the plan's slippage (side +1 buy, -1 sell); never below zero."""
    least = costs.slippage_at_least or 0.0
    return max(0.0, p + side * max(p * costs.slippage_percent / 100 + costs.slippage_dollars, least))


# ----------------------------------------------------------------------------- 7. size
def _unit_legs(t: dict, use_print: bool) -> tuple[list, float, float] | None:
    """(option legs of one unit, shares of one unit, entry cash of one unit) from the record: at the fills or at the prints."""
    units = int(t.get("units") or 0)
    if units < 1:
        return None
    legs, shares, cash = [], 0.0, 0.0
    for l in t.get("legs") or []:
        r = _signed(l)
        p = _num(l.get("entry_mid") if use_print else l.get("entry_price"))
        if p is None:
            p = _num(l.get("entry_price"))
        if p is None:
            return None
        if l.get("kind") == "stock":
            shares += r
            cash -= r * p
        else:
            legs.append((l.get("right") == "C", float(l["strike"]), r, _mult(l)))
            cash -= r * _mult(l) * p
    return legs, shares, cash


def _single_expiration(t: dict) -> bool:
    return len({l.get("expiration") for l in (t.get("legs") or []) if l.get("kind", "option") == "option"}) <= 1


def _size(plan: S.Backtest, trades, per, info) -> dict:
    c = _Check("size")
    sz, acct = plan.size, plan.account
    order = sorted(trades, key=lambda t: int(t.get("entry_ts") or 0))
    for t in order:
        units = int(t.get("units") or 0)
        a = per[_tid(t)]
        if sz.type == "contracts":
            a["units"] = int(sz.value)
            if units != int(sz.value):
                c.fail(f"trade {_tid(t)}: {units} units, the plan says {int(sz.value)}")
                a["problems"].append(f"{units} units, the plan says {int(sz.value)}")
            else:
                c.ok_item()
            continue
        # the account at the entry: the starting amount plus what the trades closed by then made
        e_ts = int(t["entry_ts"])
        open_before = [o for o in order if int(o["entry_ts"]) < e_ts and int(o.get("exit_ts") or 0) > e_ts]
        if sz.type.endswith("percent") and acct.reinvest and open_before:
            c.skip("another position was open at the entry, so the account value then includes its unknown mark")
            continue
        closed = sum(_num(o.get("pnl")) or 0 for o in order if int(o.get("exit_ts") or 0) <= e_ts and o is not t)
        account = acct.capital + (closed if acct.reinvest else 0.0)
        budget = sz.value if sz.type.endswith("dollars") else sz.value / 100 * account
        slack = 1.0 if (sz.type.endswith("percent") and acct.reinvest) else 0.0  # cents of rounding in the account value
        lo_hi = _unit_risks(plan, t)
        if lo_hi is None:
            c.skip("the risk of one unit is not defined (unbounded or more than one expiration)")
            continue
        r_lo, r_hi, why = lo_hi
        if why:
            c.fail(f"trade {_tid(t)}: {why}")
            a["problems"].append(why)
            continue
        if r_hi <= 0:
            c.skip("the risk of one unit is zero")
            continue
        n_lo = math.floor((budget - slack) / r_hi + 1e-9)
        n_hi = math.floor((budget + slack) / r_lo + 1e-9) if r_lo > 0 else math.inf  # free at the recorded prices: no upper bound
        if sz.at_least_one:
            n_lo, n_hi = max(1, n_lo), max(1, n_hi)
        a["units"] = units if n_lo <= units <= n_hi else n_lo
        a["units_allowed"] = [n_lo, None if n_hi == math.inf else n_hi]
        if n_hi < 1:
            c.fail(f"trade {_tid(t)}: the budget {budget:,.2f} covers less than one unit (risk {r_lo:,.2f} to {r_hi:,.2f} a unit), so no trade may be opened")
            a["problems"].append("the budget covers less than one unit")
        elif not n_lo <= units <= n_hi:
            rng = f"{n_lo} to {n_hi}" if n_hi != math.inf else f"at least {n_lo}"
            c.fail(f"trade {_tid(t)}: {units} units; a budget of {budget:,.2f} over a risk of {r_lo:,.2f} to {r_hi:,.2f} a unit gives {rng}"
                   + (" (the engine cut the size to the displayed quantity: flag partial_fill)" if "partial_fill" in (t.get("flags") or []) else ""))
            a["problems"].append(f"{units} units, the plan's size gives {rng}")
        else:
            c.ok_item()
    return c.out("units must follow the plan's size: a fixed number; or the budget (dollars, or a percentage of the account: the "
                 "starting amount plus the P&L of the trades closed before the entry when reinvesting) over the risk of one unit, "
                 "rounded down (one unit with at_least_one). The risk of one unit is recomputed from the legs' strikes and entry "
                 "prices; because the plan does not say whether it is measured before or after slippage and commissions, any count "
                 "between the one from the recorded prices without costs and the one from the fills with opening and closing "
                 "commissions passes; a dollar of rounding in the account value is allowed when reinvesting. Sized by the loss at the "
                 "stop, the risk of one unit is the stop's level on the recorded entry prices plus the slippage of the entry fills and "
                 "of the closing fills at the stop's prices (or the maximum loss when smaller), plus the commissions at most.")


def _unit_risks(plan: S.Backtest, t: dict) -> tuple[float, float, str] | None:
    sz = plan.size
    comm = costs_per_unit(plan, t)
    a, b = _unit_legs(t, use_print=True), _unit_legs(t, use_print=False)
    if a is None or b is None:
        return None
    # a recorded price is known to a cent a share, so what a unit has at risk (or pays) is known to a cent on each share its contracts cover:
    # a smaller amount is a rounding, and a budget divided by it is any number of units (V14, defect A3)
    cents = CENT * sum(abs(q) * m for _c, _k, q, m in b[0])

    def rounding(x: float) -> str:
        return (f"one unit has only {x:,.2f} at risk, less than one cent on each share its contracts cover ({cents:,.2f}): no size follows from that"
                if x < cents - CENT / 2 and _is_new(t) else "")
    if sz.type.startswith("premium"):
        debits = [-a[2], -b[2]]
        if max(debits) <= 0:
            return 0.0, 0.0, "a position that takes in a credit cannot be sized by premium spent"
        return min(debits), max(debits) + comm / 2, rounding(max(debits))
    if not _single_expiration(t):
        return None
    ml = [max_loss_per_unit(*a), max_loss_per_unit(*b)]
    if None in ml:
        return None
    lo, hi = min(ml), max(ml) + comm
    if sz.basis == "stop_loss":
        x = plan.exits
        if x.stop_loss is None:
            return 0.0, 0.0, "sized on the loss at the stop, but the plan has no stop"
        at_stop = _loss_at_stop_unit(plan, t, b[2])
        if at_stop is not None:
            # engine 7.2.4 (review2 E2-1): the money one unit loses when the stop fires: its level at recorded prices plus the slippage
            # of the entry fills and of the closing fills at the stop's prices; that or the position's maximum loss, whichever is
            # smaller, plus the commissions at most. value% of the premium after slippage (the sizing until 7.2.4) is refused
            return min(at_stop, lo), at_stop + comm, rounding(min(at_stop, max(ml)))
        credit = b[2] > 0
        stops = [_rule_level(x.stop_loss, abs(cash), "stop", credit)[0] for cash in (a[2], b[2])]
        # the loss at the stop, or that capped at the position's maximum loss: either reading of "the loss at the stop"
        lo, hi = min(min(stops), lo), max(stops) + comm
    return lo, hi, rounding(hi - comm)


def _loss_at_stop_unit(plan: S.Backtest, t: dict, fill_cash: float) -> float | None:
    """The loss of one unit when its stop fires, for a record whose stops are on recorded prices (engine 7.2.3 and later), worked out
    from the record's own prices: the stop's level on the premium at the recorded prices the entry fills started from, plus the slippage
    those fills paid (recorded cash less the cash at the fills), plus the slippage the closing fills are charged at the stop's prices
    (the plan's dollars a share on every contract share, and its percentage of the value bought back or sold at the stop). None for an
    older record (its stops were on prices after slippage) or when a recorded entry price is missing."""
    if not _recorded(t):
        return None
    rec, shares = 0.0, 0.0
    for l in t.get("legs") or []:
        p = _rec_in(l)
        if p is None:
            return None
        rec -= _signed(l) * _mult(l) * p
        if l.get("kind", "option") == "option":
            shares += abs(_signed(l)) * _mult(l)
    basis = abs(rec) if abs(rec) > 1e-9 else max(_num(t.get("max_risk")) or 0.0, 1.0) / max(int(t.get("units") or 0), 1)
    level = _rule_level(plan.exits.stop_loss, basis, "stop", rec > 0)[0]
    if level <= 0:
        return None
    c = plan.costs
    return level + max(0.0, rec - fill_cash) + max(c.slippage_dollars * shares + c.slippage_percent / 100 * abs(level + rec), (c.slippage_at_least or 0.0) * shares)


# ----------------------------------------------------------------------------- 8. profit and loss
def _pnl(plan: S.Backtest, trades, per, info) -> dict:
    c = _Check("profit_and_loss")
    rate = plan.costs.commission_per_contract
    for t in trades:
        a = per[_tid(t)]
        units = int(t.get("units") or 0)
        if any(l.get("exit_reason") in ("exercised", "assigned") for l in t.get("legs") or []):
            c.skip("a leg was exercised or assigned into shares, whose later sale is not in the trade's legs")
            continue
        cash_in = cash_out = comm = 0.0
        bad = False
        for l in t.get("legs") or []:
            q, mult = _qty(l, units), _mult(l)
            e, xp = _num(l.get("entry_price")), _num(l.get("exit_price"))
            if e is None or xp is None:
                bad = True
                break
            cash_in -= q * mult * e
            cash_out += q * mult * xp
            if l.get("kind", "option") == "option":
                comm += rate * abs(q) * (1 if l.get("exit_reason") in SETTLED else 2)
        if bad:
            c.skip("a leg has no entry or exit price")
            continue
        over = _past_the_most(t, units, cash_out) if "gain_past_most" in t else 0.0
        cash_out -= over
        pnl = cash_in + cash_out - comm
        a["pnl"], a["commissions"], a["entry_cash"], a["exit_cash"] = round(pnl, 6), round(comm, 6), round(cash_in, 6), round(cash_out, 6)
        probs = []
        if over:
            a["gain_past_most"] = over
        if abs(over - (_num(t.get("gain_past_most")) or 0)) > CENT / 2:
            probs.append(f"{_num(t.get('gain_past_most')) or 0:,.2f} left out as more than the position can ever be worth, {over:,.2f} recomputed from its strikes")
        if abs(comm - (_num(t.get("commissions")) or 0)) > CENT / 2:
            probs.append(f"commissions {t.get('commissions'):.2f} recorded, {comm:.2f} recomputed from {rate:g} a contract")
        if abs(pnl - (_num(t.get("pnl")) or 0)) > CENT / 2:
            probs.append(f"P&L {(_num(t.get('pnl')) or 0):.2f} recorded, {pnl:.2f} recomputed from the legs' prices")
        if probs:
            c.fail(f"trade {_tid(t)}: " + "; ".join(probs))
            a["problems"] += probs
        else:
            c.ok_item()
    return c.out(f"each trade's P&L is recomputed from its legs (price x 100 x contracts in and out, shares likewise) less "
                 f"commissions of {plan.costs.commission_per_contract:g} a contract each time a contract is bought or sold; the engine "
                 f"charges nothing when a leg expires or is settled at expiration, and neither does this check. Both must equal the "
                 f"record to the cent. A position closed before its options ended brings in at most what it can be worth when they end (its legs' last "
                 f"trades can add up to more); the rest must be left out.")


def _past_the_most(t: dict, units: int, cash_out: float) -> float:
    """What the closing trades of a position add up to beyond the most it can be worth when its options end: at zero, at a strike, or above them all,
    where it may have no limit. Nothing for one that was settled, whose legs were closed at different times or end on different days."""
    legs = t.get("legs") or []
    opts = [l for l in legs if l.get("kind", "option") == "option"]
    if not opts or not _single_expiration(t) or any(l.get("exit_reason") in SETTLED for l in opts) or len({l.get("exit_ts") for l in legs}) > 1:
        return 0.0
    held = [(l["right"] == "C", float(l["strike"]), _qty(l, units) * _mult(l)) for l in opts]
    shares = sum(_qty(l, units) for l in legs if l.get("kind") == "stock")
    if shares + sum(n for call, _k, n in held if call) > EPS:
        return 0.0
    most = max(shares * s + sum(n * _intrinsic(call, k, s) for call, k, n in held) for s in (0.0, *(k for _c, k, _n in held)))
    return cash_out - most if cash_out - most > BEYOND else 0.0


def _least_fills(costs: S.Costs, trades, per) -> dict:
    """The option orders that were filled less than a cent worse than the price they were taken from (3% of a price under $0.34 is less than a cent,
    the smallest step of an option's price), those filled between two whole cents, and what all trades make when each of the first is filled a whole
    cent worse. Each trade is added up again from its legs."""
    orders = thin = odd = 0
    total: float | None = 0.0
    for t in trades:
        units, cash_in, cash_out = int(t.get("units") or 0), 0.0, 0.0
        for l in t.get("legs") or []:
            q, mult, got = _qty(l, units), _mult(l), {}
            for when, side in (("entry", 1 if q > 0 else -1), ("exit", -1 if q > 0 else 1)):
                px = got[when] = _num(l.get(f"{when}_price"))
                if l.get("kind", "option") != "option" or px is None or (when == "exit" and l.get("exit_reason") in SETTLED):
                    continue
                ref = _num(l.get(f"{when}_print")) if l.get("price_source") == "trade_print" else _num(l.get(f"{when}_ask" if side > 0 else f"{when}_bid"))
                if ref is None:
                    continue
                orders += 1
                odd += abs(px / CENT - round(px / CENT)) > 1e-6
                if abs(px - ref) < CENT - 1e-9:
                    thin += 1
                    got[when] = max(0.0, ref + side * CENT)
            if got["entry"] is None or got["exit"] is None:
                total = None
            else:
                cash_in, cash_out = cash_in - q * mult * got["entry"], cash_out + q * mult * got["exit"]
        comm = per[_tid(t)].get("commissions")
        if total is not None:
            total = None if comm is None else total + cash_in + cash_out - (_past_the_most(t, units, cash_out) if "gain_past_most" in t else 0.0) - comm
    if not trades or not (costs.slippage_percent or costs.slippage_dollars):
        return {}
    return {"fills_under_a_cent": thin, "fills_between_cents": odd, **({"net_pnl_at_least_a_cent": total if thin else None} if total is not None or not thin else {})}


# ----------------------------------------------------------------------------- 9. maximum loss
BEYOND = 0.005  # a loss counts as beyond the maximum when it is more than half a cent past it


def _max_loss(trades, per, info, costs: S.Costs) -> dict:
    """The stated maximum loss is a payoff AT EXPIRATION. A position held to expiration cannot lose more than it (plus the
    commissions it paid): one that did is a failure. A position closed BEFORE expiration is closed at recorded prices, which
    are each leg's last trade (not made at the same moment) made worse by the plan's slippage, and can lose more: that is a
    fact of the test, counted here trade by trade so that the record must state it (the count and the largest excess are
    compared with the record's own in `summary`). One whose options were all settled ended with them, its shares too, whatever rule
    of the plan fell on that close (V14, round 3), so it cannot."""
    c = _Check("maximum_loss")
    undefined = 0
    beyond: list[tuple[float, str]] = []
    for t in trades:
        a = per[_tid(t)]
        units = int(t.get("units") or 0)
        b = _unit_legs(t, use_print=False)
        if b is None:
            c.skip("the trade's legs have no entry prices")
            continue
        opts = [l for l in (t.get("legs") or []) if l.get("kind", "option") == "option"]
        settled = bool(opts) and all(l.get("exit_reason") in SETTLED for l in opts)
        # the commissions this trade paid: opening every contract, and closing those that were closed (expiry charges nothing)
        cost = sum(costs.commission_per_contract * abs(_qty(l, units)) * (1 if l.get("exit_reason") in SETTLED else 2) for l in opts)
        ml = max_loss_per_unit(*b) if (_single_expiration(t) and b[0]) else None
        if ml is None:
            undefined += 1
            a["max_loss"] = None
            rec = t.get("max_loss")
            if rec is not None and b[0] and _single_expiration(t):
                c.fail(f"trade {_tid(t)}: the record states a maximum loss of {rec:,.2f}, but sold calls or short shares are not "
                       "covered: the loss is unbounded")
                a["problems"].append("a maximum loss is stated for an unbounded position")
            else:
                c.ok_item()
            continue
        total = ml * units
        a["max_loss"] = round(total + cost, 6)
        no_price = _priced_impossibly(t)
        probs = [no_price] if no_price else []
        rec = _num(t.get("max_loss"))
        if t.get("max_loss") is not None and (rec is None or abs(rec - total) > CENT):
            probs.append(f"the record's maximum loss {t.get('max_loss')} differs from {total:,.2f} recomputed at expiration")
        loss = -(_num(t.get("pnl")) or 0.0)
        if loss > total + cost + BEYOND:
            if settled:
                probs.append(f"held to expiration and lost {loss:,.2f}, more than its maximum loss of {total + cost:,.2f} (its commissions included), "
                             "which a position settled at expiration cannot do")
            else:
                a["beyond_max_loss"] = round(loss - (total + cost), 2)
                beyond.append((loss - (total + cost), _tid(t)))
        if probs:
            c.fail(f"trade {_tid(t)}: " + "; ".join(probs))
            a["problems"] += probs
        else:
            c.ok_item()
    said = ""
    if beyond:
        worst = max(beyond)
        said = (f" {len(beyond)} trade{'s' if len(beyond) != 1 else ''} closed before expiration lost more than that (the largest by "
                f"{worst[0]:,.2f}, trade {worst[1]}): not a failure of the test, and the record must state the same count and the same amount.")
    return c.out("the most a trade can lose at expiration is recomputed from its legs' strikes and entry cash (the payoff at 0, at "
                 "every strike and above the highest; unbounded when sold calls or short shares are not covered; undefined with more "
                 f"than one expiration), plus the commissions the trade paid; {undefined} trade{'s' if undefined != 1 else ''} "
                 "had no defined maximum. It must equal the record's figure, and no trade held to expiration may have lost more than it. A position of "
                 "several options of one expiration must be able to lose and to earn back its cost at its recorded entry prices: legs that "
                 "traded at different moments can add up to a price nobody could have had." + said)


# ----------------------------------------------------------------------------- 10. prices
def _prices(plan: S.Backtest, trades, per, info, data: _Data, sample, prices: str) -> dict:
    c = _Check("prices")
    if prices == "modeled":
        c.skipped["modeled prices are theoretical: there is no recorded price to compare with"] = len(trades)
        return c.out("the fills are not compared with stored prices.")
    pc, pd_, least = plan.costs.slippage_percent, plan.costs.slippage_dollars, plan.costs.slippage_at_least or 0.0
    for t in sample:
        units = int(t.get("units") or 0)
        e_ts = int(t["entry_ts"])
        d0, m0 = _ny(e_ts).date(), _minute(e_ts)
        probs, unread = [], False
        for l in t.get("legs") or []:
            side = 1 if _qty(l, units) > 0 else -1
            if l.get("kind") == "stock":
                # shares are bought and sold with the options: at the underlying's price at that moment, and, when the options of the position
                # were all settled, at the official close they were settled at, whatever rule of the plan fell on that close: a
                # position has one price at its end, not the last minute's for its shares and the official close for its options (V14, round 3)
                opts = [o for o in (t.get("legs") or []) if o.get("kind", "option") == "option"]
                all_settled = bool(opts) and all(o.get("exit_reason") in SETTLED for o in opts)
                for when, ts, px in (("entry", e_ts, l.get("entry_price")), ("exit", int(l.get("exit_ts") or t.get("exit_ts")), l.get("exit_price"))):
                    if when == "exit" and all_settled:
                        last = max(_session_on_or_before(_d(o["expiration"])) for o in opts)
                        s = data.official_close(last)
                        if s is None:
                            unread = True
                        elif _ny(ts).date() != last:
                            probs.append(f"the options were settled on {last}, but the shares were closed on {_ny(ts).date()}: shares are bought and sold with the options")
                        elif abs(float(px) - s) > CENT / 2:
                            probs.append(f"shares closed at {float(px):.4f} when the options were settled; the official close of {last} is {s:.4f}")
                        continue
                    s = data.spot(_ny(ts).date(), _minute(ts))
                    if s is None:
                        unread = True
                    elif abs(float(px) - s) > CENT / 2:
                        probs.append(f"shares {when} filled at {float(px):.4f}, the underlying traded at {s:.4f} (the plan's slippage is for options only)")
                continue
            exp, k, right = _d(l["expiration"]), float(l["strike"]), l["right"]
            ref_in = _ref_price(data, prices, d0, m0, exp, k, right, side)
            if ref_in is None:
                unread = True if not data.stored(d0, exp) else unread
                if data.stored(d0, exp):
                    probs.append(f"leg {l.get('id')}: no recorded price at the entry {d0} {_hhmm(m0)}")
            else:
                probs += _fill_ok(l, "entry", ref_in, side, pc, pd_, least)
            if _is_new(t) and prices == "intraday" and l.get("entry_print_ts") is not None:
                probs += _entry_bar(data, l, d0, m0, exp, k, right)
            if l.get("exit_reason") in SETTLED:
                s = data.official_close(_session_on_or_before(exp))
                if s is None:
                    unread = True
                elif abs(float(l["exit_price"]) - _intrinsic(right == "C", k, s)) > CENT / 2:
                    probs.append(f"leg {l.get('id')} settled at {float(l['exit_price']):.2f}; its value against the official close "
                                 f"{s:.2f} is {_intrinsic(right == 'C', k, s):.2f}")
                continue
            x_ts = int(l.get("exit_ts") or t.get("exit_ts"))
            xd, xm = _ny(x_ts).date(), _minute(x_ts)
            ref_out = _ref_price(data, prices, xd, xm, exp, k, right, -side)
            if ref_out is None and prices == "intraday" and xm >= _close_minute(xd):
                # an exit made at the session's close for want of a recent trade: the leg's last trade of that session, however old
                ref_out = data.last_price(xd, exp, k, right, xm)
            if ref_out is None:
                if not data.stored(xd, exp):
                    unread = True
                else:
                    probs.append(f"leg {l.get('id')}: no recorded price at the exit {xd} {_hhmm(xm)}")
            else:
                probs += _fill_ok(l, "exit", ref_out, -side, pc, pd_, least)
        if probs:
            c.fail(f"trade {_tid(t)}: " + "; ".join(probs))
            per[_tid(t)]["problems"] += probs
        elif unread:
            c.skip("the stored prices of a day of the trade could not be read")
        else:
            c.ok_item()
    src = ("the one-minute option trade bars (the close of the last bar that ended by the fill minute, at most 300 seconds old; for an exit made at "
           "the session's close for want of a recent trade, the leg's last bar of that session)"
           if prices == "intraday" else "the end-of-day quotes (the ask when buying, the bid when selling)")
    return c.out(f"for {len(sample)} trades spread over the period (of {len(trades)}) each leg's recorded price at the entry and the exit "
                 f"was read from {src}; each fill must be that price made {pc:g}% and ${pd_:g} a share worse (either order of the two, as "
                 f"the plan does not fix it), a buy never cheaper and a sale never dearer; legs settled at expiration at their value "
                 f"against the underlying's official close.")


def _entry_bar(data: _Data, l: dict, d0: date, m0: int, exp: date, k: float, right: str) -> list[str]:
    """A 7.1.0 record's entry print: the stored bar that ENDS at entry_print_ts, with that close, and the leg's last bar ending
    by the entry."""
    s = data.series(d0, exp, k, right)
    if s is None:
        return []
    pts = int(l["entry_print_ts"])
    if _ny(pts).date() != d0:
        return [f"leg {l.get('id')}: entry_print_ts {_ny(pts):%Y-%m-%d %H:%M} is not on the entry session {d0}"]
    b = _minute(pts) - 1
    if b not in s:
        return [f"leg {l.get('id')}: no stored bar ends at entry_print_ts {_ny(pts):%H:%M}"]
    out = []
    if _num(l.get("entry_print")) is not None and abs(float(l["entry_print"]) - s[b]) > CENT / 2:
        out.append(f"leg {l.get('id')}: entry_print {float(l['entry_print']):.2f}, the stored bar ending {_ny(pts):%H:%M} closed at {s[b]:.2f}")
    later = [x for x in s if b < x <= m0 - 1]
    if later:
        out.append(f"leg {l.get('id')}: the bar ending {_ny(pts):%H:%M} is not its last by the entry (one ends {_hhmm(max(later) + 1)})")
    return out


def _ref_price(data: _Data, prices: str, d: date, m: int, exp: date, k: float, right: str, side: int) -> float | None:
    if prices == "intraday":
        return data.price(d, exp, k, right, m)
    q = data.quote(d, exp, k, right)
    if q is None:
        return None
    return _num(q.get("ask") if side > 0 else q.get("bid"))


def _fill_ok(l: dict, when: str, ref: float, side: int, pc: float, pd_: float, least: float = 0.0) -> list[str]:
    out = []
    fill = _num(l.get(f"{when}_price"))
    rec = _num(l.get(f"{when}_print")) if l.get("price_source") == "trade_print" else _num(l.get(f"{when}_ask" if side > 0 else f"{when}_bid"))
    if rec is not None and abs(rec - ref) > CENT / 2:
        out.append(f"leg {l.get('id')}: the record's {when} price {rec:.2f} is not the stored {ref:.2f}")
    if fill is None:
        return out + [f"leg {l.get('id')}: no {when} fill"]
    a = max(0.0, ref + side * max(ref * pc / 100 + pd_, least))
    b = max(0.0, (ref + side * pd_) * (1 + side * pc / 100)) if not least else a
    if min(abs(fill - a), abs(fill - b)) > 1e-6 + 1e-9 * abs(ref):
        out.append(f"leg {l.get('id')}: {when} {'bought' if side > 0 else 'sold'} at {fill:.4f}; the stored {ref:.2f} made {pc:g}% "
                   f"and ${pd_:g}{f', at least ${least:g},' if least else ''} worse is {a:.4f}")
    if (side > 0 and fill < ref - EPS) or (side < 0 and fill > ref + EPS):
        out.append(f"leg {l.get('id')}: {when} {'bought cheaper' if side > 0 else 'sold dearer'} ({fill:.4f}) than the recorded {ref:.2f}")
    return out


# ----------------------------------------------------------------------------- 11. costs
def _costs(trades, per, info) -> dict:
    c = _Check("costs_conformance")
    rc = rs = mc = ms = 0.0
    for t in trades:
        a = per[_tid(t)]
        units = int(t.get("units") or 0)
        slip = 0.0
        for l in t.get("legs") or []:
            q, mult = abs(_qty(l, units)), _mult(l)
            for when in ("entry", "exit"):
                if when == "exit" and l.get("exit_reason") in SETTLED:
                    continue
                ref = _num(l.get(f"{when}_mid"))
                px = _num(l.get(f"{when}_price"))
                if ref is not None and px is not None:
                    slip += abs(px - ref) * q * mult
        a["slippage"] = round(slip, 6)
        # the cost figure a result gives is measured otherwise: each option fill against the price it was taken from (the trade;
        # on quotes the ask when buying and the bid when selling), so that the half spread is part of the price, not of the cost
        taken = 0.0
        for l in t.get("legs") or []:
            if l.get("kind", "option") != "option":
                continue
            q, mult = abs(_qty(l, units)), _mult(l)
            for when in ("entry", "exit"):
                if when == "exit" and l.get("exit_reason") in SETTLED:
                    continue
                if l.get("price_source") == "trade_print":
                    ref = _num(l.get(f"{when}_print"))
                else:
                    buys = (_signed(l) > 0) == (when == "entry")
                    ref = _num(l.get(f"{when}_{'ask' if buys else 'bid'}"))
                px = _num(l.get(f"{when}_price"))
                if ref is not None and px is not None:
                    taken += abs(px - ref) * q * mult
        a["slippage_from_taken_price"] = round(taken, 6)
        rc += _num(t.get("commissions")) or 0.0
        rs += _num(t.get("slippage")) or 0.0
        mc += a.get("commissions", _num(t.get("commissions")) or 0.0)
        ms += slip
        if abs(slip - (_num(t.get("slippage")) or 0.0)) > CENT / 2:
            c.fail(f"trade {_tid(t)}: slippage {(_num(t.get('slippage')) or 0):.2f} recorded, {slip:.2f} recomputed from the fills and the recorded prices")
            a["problems"].append("slippage differs")
        else:
            c.ok_item()
    for what, rec, mine in (("commissions", rc, mc), ("slippage", rs, ms)):  # the totals are items of their own
        if abs(rec - mine) > CENT * max(1, len(trades)) / 2:
            c.fail(f"total {what}: {rec:,.2f} recorded over all trades, {mine:,.2f} recomputed")
        else:
            c.ok_item()
    return c.out(f"each trade's slippage and the two totals are compared: commissions {rc:,.2f} recorded against {mc:,.2f} "
                 f"recomputed from the plan's costs; slippage {rs:,.2f} recorded against {ms:,.2f} recomputed (each fill's distance "
                 f"from the middle of the recorded prices, which for a recorded trade is the trade itself, x 100 x contracts). The "
                 f"cost figure a result gives is recomputed apart and compared with the record's: each fill's distance from the price "
                 f"it was taken from (the trade; on quotes the ask when buying, the bid when selling).")


# ----------------------------------------------------------------------------- 12. summary
def _summary(trades) -> dict:
    p = [(_num(t.get("pnl")) or 0.0) for t in trades]
    comm = sum(_num(t.get("commissions")) or 0.0 for t in trades)
    slip = sum(_num(t.get("slippage")) or 0.0 for t in trades)
    return {"trades": len(p), "winners": sum(1 for x in p if x > 0), "losers": sum(1 for x in p if x < 0),
            "flat": sum(1 for x in p if x == 0), "net_pnl": round(sum(p), 2),
            "average_pnl": round(sum(p) / len(p), 2) if p else None, "median_pnl": round(statistics.median(p), 2) if p else None,
            "best_pnl": round(max(p), 2) if p else None, "worst_pnl": round(min(p), 2) if p else None,
            "commissions": round(comm, 2), "slippage": round(slip, 2), "total_costs": round(comm + slip, 2)}
