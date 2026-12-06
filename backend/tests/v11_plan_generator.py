"""Random study plans and a store made for trouble, for differential fuzzing of the two study calculators.

`strata.plan.study` and `strata.plan.recheck` are written from the same definition (docs/PLAN_CALCULATION.md) by different
hands; `tests/test_v11_fuzz.py` runs both on the plans made here and asserts they agree. The generator covers the whole
study language (every value, condition and measure, `day` offsets, windows with anchors, clock times and other zones,
`rolling`, `streak`, `on_day`, `period_close`, `dates`, `split_by`, `groups`, periods) and leans on the edges: windows that
end at the close or do not exist on an early close, `day` beyond either end of the history, levels and thresholds exactly
equal to an observed price or change, ties for the high or low.

    build_store(root)        the trouble store (SPY, QQQ minute-only, IWM across 2016-01-04, VIX with gaps) under root/market
    NullStore                the same store read through a wrapper that puts nulls into minute bars and daily rows
    hints(store)             observed prices, changes, volumes and dates of a store, so that plans hit them exactly
    Gen(seed, hints).study() one random study plan, as a JSON-shaped dict (validate it before use)
"""
from __future__ import annotations

import random
from datetime import date, datetime, timedelta, timezone

import numpy as np
import polars as pl

from strata.core import calendar as cal
from strata.data.store import MarketStore, SymbolMeta
from strata.plan import schema as S, validate

# ----------------------------------------------------------------------------- the store
SPY_DAYS = cal.trading_days(date(2024, 10, 14), date(2025, 2, 21))   # 89 sessions: Europe changes clocks 27 Oct, New York 3 Nov
QQQ_DAYS = cal.trading_days(date(2024, 10, 28), date(2024, 12, 31))  # minute bars only: its daily record is derived from them
IWM_DAYS = cal.trading_days(date(2015, 12, 21), date(2016, 1, 29))   # minute bars on both sides of 2016-01-04

NO_BARS = date(2024, 11, 12)          # daily row only, and its open is null
NO_BARS_2 = date(2024, 12, 2)         # daily row only
NULL_CLOSE = date(2024, 11, 15)       # daily row with a null close (so not a session), minute bars stored anyway
NULL_VOLUME = date(2024, 11, 19)      # daily volume null
CLOSE_ABOVE = date(2024, 10, 28)      # the official close above every bar's high (Europe has just changed its clocks)
CLOSE_BELOW = date(2024, 11, 4)       # the official close below every bar's low (New York has just changed its clocks)
FLAT = date(2024, 12, 11)             # every bar the same price: ties everywhere
ZERO_VOLUME = date(2024, 12, 10)      # every bar has volume 0
SPARSE = {                            # sessions with a few bars only: (minutes of day, whole minute session?)
    date(2024, 10, 21): [570, 600, 720, 779, 944],          # last bar 15:44: whole (944 + 1 >= 960 - 15)
    date(2024, 10, 22): [585, 600, 959],                     # first bar 09:45: whole
    date(2024, 10, 23): list(range(586, 960)),               # first bar 09:46: not whole
    date(2024, 10, 24): list(range(570, 944)),               # last bar 15:43: not whole
    date(2024, 12, 24): [570, 600, 720, 764],                # early close, last bar 12:44: whole (765 >= 780 - 15)
    date(2025, 1, 2): [540, 555, 570, 571, 959, 960, 961],   # bars before 09:30 and from 16:00 are not the session's
}
EARLY_STRAYS = date(2024, 11, 29)     # early close with stray bars from 13:00 to 13:20 and at 09:00
VIX_MISSING = {date(2024, 10, 16), date(2024, 11, 6), date(2024, 12, 26), date(2025, 1, 21), date(2025, 2, 3)}
VIX_NULL_CLOSE = date(2024, 11, 20)
VIX_EXTRA = [date(2024, 11, 28), date(2024, 11, 16), date(2025, 1, 9), NULL_CLOSE]   # Thanksgiving, a Saturday, a closure


def _f32(x: float) -> float:
    """A price as a single-precision store holds it (280.68 -> 280.679993...)."""
    return float(np.float32(x))


def _utc(d: date, m: int) -> datetime:
    return datetime(d.year, d.month, d.day, m // 60, m % 60, tzinfo=cal.ET).astimezone(timezone.utc)


def _session_bars(rng: random.Random, d: date, start_price: float, minutes: list[int], f32: bool) -> list[dict]:
    """A random walk on a 5-cent grid (so equal highs and lows are common), one bar per listed minute."""
    out, px = [], start_price
    for m in minutes:
        o = px
        c = round(o + rng.choice((-0.10, -0.05, 0.0, 0.0, 0.05, 0.10)), 2)
        h = round(max(o, c) + rng.choice((0.0, 0.0, 0.05)), 2)
        lo = round(min(o, c) - rng.choice((0.0, 0.0, 0.05)), 2)
        vol = 0.0 if rng.random() < 0.05 else float(rng.choice((100, 500, 1000, 2500)))
        conv = _f32 if f32 else float
        out.append({"ts": _utc(d, m), "open": conv(o), "high": conv(h), "low": conv(lo), "close": conv(c), "volume": vol})
        px = c
    return out


def _write(st: MarketStore, sym: str, daily: list[dict] | None, bars: list[dict]) -> None:
    if daily is not None:
        st.write_daily(sym, pl.DataFrame(daily, schema={"date": pl.Date, "open": pl.Float64, "high": pl.Float64, "low": pl.Float64,
                                                        "close": pl.Float64, "volume": pl.Float64}))
    if bars:
        st.write_minutes(sym, pl.DataFrame(bars).with_columns(pl.col("ts").cast(pl.Datetime("us", "UTC"))))


def _spy(st: MarketStore, rng: random.Random) -> None:
    daily, bars, px = [], [], 580.0
    main_rng = rng
    for d in SPY_DAYS:
        # the day with a null close draws from its own generator and leaves the walk where it was, so that adding or changing
        # it does not move any other session's prices (the pinned findings in test_v11_fuzz.py name exact figures)
        rng = random.Random(d.toordinal()) if d == NULL_CLOSE else main_rng
        keep_px = px
        close_m = cal.session_close_time(d).hour * 60
        f32 = d.day % 3 == 0
        if d in (NO_BARS, NO_BARS_2):
            o = px
            c = round(o + rng.choice((-1.5, -0.25, 0.0, 0.75, 2.0)), 2)
            daily.append({"date": d, "open": None if d == NO_BARS else _f32(o), "high": _f32(max(o, c) + 0.5), "low": _f32(min(o, c) - 0.5),
                          "close": _f32(c), "volume": 1e6})
            px = c
            continue
        if d == FLAT:
            mins = list(range(570, close_m))
            b = [{"ts": _utc(d, m), "open": 600.0, "high": 600.0, "low": 600.0, "close": 600.0, "volume": 1000.0} for m in mins]
        else:
            mins = SPARSE.get(d, list(range(570, close_m)))
            b = _session_bars(rng, d, px, mins, f32)
            if d == EARLY_STRAYS:
                b += _session_bars(rng, d, px, [540] + list(range(780, 801)), f32)
            if d == ZERO_VOLUME:
                for r in b:
                    r["volume"] = 0.0
        bars += b
        inside = [r for r in b if 570 <= (r["ts"].astimezone(cal.ET).hour * 60 + r["ts"].astimezone(cal.ET).minute) < close_m] or b
        hi, lo, last = max(r["high"] for r in inside), min(r["low"] for r in inside), inside[-1]["close"]
        if d == CLOSE_ABOVE:
            c = round(hi + 0.37, 2)
        elif d == CLOSE_BELOW:
            c = round(lo - 0.41, 2)
        else:
            c = round(last + rng.choice((0.0, 0.0, 0.0, 0.01, -0.01, 0.05)), 2)
        # the daily record comes from another feed: its high and low may be a little outside the bars'
        daily.append({"date": d, "open": _f32(inside[0]["open"] + rng.choice((0.0, 0.0, 0.02))),
                      "high": _f32(max(hi, c) + rng.choice((0.0, 0.0, 0.03))),
                      "low": _f32(min(lo, c) - rng.choice((0.0, 0.0, 0.03))), "close": None if d == NULL_CLOSE else _f32(c),
                      "volume": None if d == NULL_VOLUME else float(sum(r["volume"] for r in inside))})
        px = keep_px if d == NULL_CLOSE else (c if d != FLAT else 600.0)
    _write(st, "SPY", daily, bars)


def _vix(st: MarketStore, rng: random.Random) -> None:
    rows = []
    for d in sorted(set(SPY_DAYS + IWM_DAYS + VIX_EXTRA) - VIX_MISSING):
        v = round(rng.uniform(12, 30), 2)
        close = _f32(round(v + rng.choice((-0.5, 0.0, 0.5)), 2))
        rows.append({"date": d, "open": _f32(v), "high": _f32(v + 1.25), "low": _f32(v - 0.75), "close": None if d == VIX_NULL_CLOSE else close,
                     "volume": 0.0})
    st.write_daily("VIX", pl.DataFrame(rows, schema={"date": pl.Date, "open": pl.Float64, "high": pl.Float64, "low": pl.Float64, "close": pl.Float64,
                                                     "volume": pl.Float64}), provider="cboe", obs="index")


def _minute_only(st: MarketStore, rng: random.Random, sym: str, days: list[date], px: float, daily: bool) -> None:
    bars, rows = [], []
    for i, d in enumerate(days):
        close_m = cal.session_close_time(d).hour * 60
        mins = list(range(570, close_m)) if i % 7 else [560, 565] + list(range(575, close_m - 5))   # some with premarket bars
        b = _session_bars(rng, d, px, mins, False)
        bars += b
        px = b[-1]["close"]
        if daily:
            rows.append({"date": d, "open": b[0]["open"], "high": max(r["high"] for r in b), "low": min(r["low"] for r in b), "close": px,
                         "volume": float(sum(r["volume"] for r in b))})
    _write(st, sym, rows if daily else None, bars)


def build_store(root) -> MarketStore:
    """The trouble store under `root / "market"` (so `root` is a Strata data folder). Deterministic."""
    rng = random.Random(20261204)
    st = MarketStore(root / "market")
    st.upsert_symbol(SymbolMeta(symbol="SPY", kind="etf", vol_index="VIX", provider="test"))
    st.upsert_symbol(SymbolMeta(symbol="QQQ", kind="etf", vol_index=None, provider="test"))
    st.upsert_symbol(SymbolMeta(symbol="IWM", kind="etf", vol_index="VIX", provider="test"))
    st.upsert_symbol(SymbolMeta(symbol="VIX", kind="volatility_index", settlement="cash", exercise="european", has_options=False, provider="test"))
    _spy(st, rng)
    _vix(st, rng)
    _minute_only(st, rng, "QQQ", QQQ_DAYS, 500.0, daily=False)
    _minute_only(st, rng, "IWM", IWM_DAYS, 110.0, daily=True)
    return st


# Nulls cannot be written through the store (it drops minute bars with a null price), so this variant puts them in on reading.
NULL_HIGH_DAY, NULL_VOL_DAY, NULL_DAILY_HIGH_DAY = date(2024, 10, 30), date(2024, 11, 7), NO_BARS_2


class NullStore(MarketStore):
    """The trouble store read with nulls: on NULL_HIGH_DAY the 10:00 bar's high and the 15:59 bar's close are null (those bars
    must be dropped), on NULL_VOL_DAY every bar from 10:00 to 10:59 has a null volume (counted as 0), and on the session
    without bars NULL_DAILY_HIGH_DAY the daily high is null (no value)."""

    def read_bars(self, sym, res, start=None, end=None, provider=None, with_provider=False):
        df = super().read_bars(sym, res, start, end, provider, with_provider)
        if sym != "SPY" or df.is_empty():
            return df
        et = pl.col("ts").dt.convert_time_zone("America/New_York")
        day, mod = et.dt.date(), et.dt.hour().cast(pl.Int32) * 60 + et.dt.minute().cast(pl.Int32)
        return df.with_columns(
            pl.when((day == NULL_HIGH_DAY) & (mod == 600)).then(None).otherwise(pl.col("high")).alias("high"),
            pl.when((day == NULL_HIGH_DAY) & (mod == 959)).then(None).otherwise(pl.col("close")).alias("close"),
            pl.when((day == NULL_VOL_DAY) & (mod >= 600) & (mod < 660)).then(None).otherwise(pl.col("volume")).alias("volume"),
        )

    def read_daily(self, sym, provider=None, with_provider=False):
        df = super().read_daily(sym, provider, with_provider)
        if sym != "SPY":
            return df
        return df.with_columns(pl.when(pl.col("date") == NULL_DAILY_HIGH_DAY).then(None).otherwise(pl.col("high")).alias("high"))


def hints(store: MarketStore, sym: str = "SPY") -> dict:
    """Numbers that occur in the store, so that generated levels and thresholds hit them exactly."""
    d = store.read_daily(sym).drop_nulls("close")
    m = store.read_minutes(sym)
    r4 = lambda xs: sorted({round(float(x), 4) for x in xs if x is not None})  # noqa: E731
    closes = [round(float(x), 4) for x in d["close"]]
    opens = [None if x is None else round(float(x), 4) for x in d["open"]]
    changes = set()
    for i in range(1, len(closes)):
        changes.add(round((closes[i] / closes[i - 1] - 1) * 100, 6))
        if opens[i] is not None:
            changes.add(round((opens[i] / closes[i - 1] - 1) * 100, 6))
            changes.add(round(closes[i] - opens[i], 4))
    vix = store.read_daily("VIX")
    return {
        "prices": r4(list(d["close"]) + list(d["high"]) + list(d["low"]) + list(m["high"].sample(min(200, m.height), seed=1)) + [600.0]),
        "changes": sorted(changes),
        "volumes": sorted({float(x) for x in d["volume"] if x is not None})[:40] + [0.0],
        "vix": r4(vix["close"]) if vix.height else [15.0],
        "dates": [x for x in d["date"]],
        "first": d["date"][0] if d.height else date(2024, 1, 2),
        "last": d["date"][-1] if d.height else date(2024, 12, 31),
    }


# ----------------------------------------------------------------------------- the plan generator
NY_CLOCKS = ["09:30", "09:31", "09:45", "10:00", "10:30", "11:00", "12:00", "12:44", "12:59", "13:00", "13:01", "13:30", "15:44", "15:45",
             "15:59", "16:00"]
# Times said in other zones: London and Berlin change clocks a week before New York in autumn (21:00 London is 17:00 New York
# that week), Tokyo is a calendar day ahead, Sydney changes in the other direction.
ZONE_CLOCKS = [("Europe/London", "14:30"), ("Europe/London", "15:00"), ("Europe/London", "20:59"), ("Europe/London", "21:00"),
               ("Europe/Berlin", "15:30"), ("Europe/Berlin", "16:00"), ("Europe/Berlin", "21:59"), ("America/Chicago", "08:30"),
               ("America/Chicago", "12:00"), ("America/Chicago", "15:00"), ("America/Los_Angeles", "06:30"), ("America/Los_Angeles", "12:59"),
               ("Asia/Tokyo", "00:00"), ("Asia/Tokyo", "23:30"), ("Asia/Tokyo", "05:59"), ("UTC", "14:30"), ("UTC", "15:00"), ("UTC", "20:59"),
               ("Asia/Kolkata", "20:00"), ("Australia/Sydney", "01:30"), ("Australia/Sydney", "07:59")]
OPEN_MIN = [0, 1, 15, 29, 30, 60, 209, 210, 211, 389, 390]
CLOSE_MIN = [0, -1, -15, -16, -180, -181, -389, -390]
DAYS = [0] * 8 + [-1] * 4 + [1, 1, -2, 2, 5, -5, -20, -60, 60, 100, -100, 200, -260, 260]
PRICE_TYPES = ["open", "high", "low", "close", "price", "highest", "lowest", "vwap", "level", "math", "rolling", "period_close", "number"]


class Gen:
    def __init__(self, seed: int, hint: dict, symbols=("SPY",), focus: bool = False):
        """`focus`: fewer conditions and small `day` offsets, so that most plans select sessions and the measure itself is
        exercised; without it the edges (offsets beyond the history, three conditions) are as common as the middle."""
        self.r = random.Random(seed)
        self.h = hint
        self.symbols = symbols
        self.focus = focus

    def pick(self, xs):
        return self.r.choice(xs)

    def chance(self, p: float) -> bool:
        return self.r.random() < p

    def day(self) -> int:
        return self.pick(DAYS) if not self.focus or self.chance(0.1) else self.pick([0, 0, 0, -1, -1, 1, -2])

    # moments ------------------------------------------------------------------
    def at(self, role: str = "point"):
        k = self.r.random()
        if k < 0.30:
            m = self.pick(OPEN_MIN if role != "to" else OPEN_MIN[1:])
            return "open" if m == 0 and self.chance(0.5) else {"anchor": "open", "minutes": m}
        if k < 0.55:
            m = self.pick(CLOSE_MIN if role != "from" else CLOSE_MIN[1:])
            return "close" if m == 0 and self.chance(0.5) else {"anchor": "close", "minutes": m}
        if k < 0.85:
            c = self.pick(NY_CLOCKS)
            return c if self.chance(0.6) else {"clock": c}
        z, c = self.pick(ZONE_CLOCKS)
        return {"clock": c, "zone": z}

    def window(self) -> dict:
        """A window that exists on at least one day of the year (most of the time: a few that never exist are kept, the validator
        refuses those)."""
        for _ in range(6):
            w = self._window()
            f, t = S.At.model_validate(w.get("from", "open")), S.At.model_validate(w.get("to", "close"))
            if validate._window(f, t) is None:
                return w
        return w

    def _window(self) -> dict:
        k = self.r.random()
        if k < 0.25:
            return {}                                                         # open to close (the defaults)
        if k < 0.40:
            return {"from": "open", "to": self.at("to")}
        if k < 0.60:
            return {"from": self.at("from"), "to": "close"}
        return {"from": self.at("from"), "to": self.at("to")}

    def win(self, required: bool = False) -> dict:
        w = self.window()
        if required:
            w.setdefault("from", "open")
            w.setdefault("to", "close")
        return w

    # values -------------------------------------------------------------------
    def number(self, kind: str) -> dict:
        h = self.h
        if kind == "price":
            v = self.pick(h["prices"]) if self.chance(0.8) else self.pick([0.0, 1.0, 100.0, 600.0])
        elif kind == "percent":
            v = self.pick(h["changes"]) if self.chance(0.6) else self.pick([0.0, 0.5, -0.5, 1.0, -1.0, 0.25])
        elif kind == "points":
            v = self.pick([0.0, 0.05, -0.05, 0.5, 1.0, -1.0, 2.0])
        elif kind == "volume":
            v = self.pick(h["volumes"])
        elif kind == "vix":
            v = self.pick(h["vix"]) if self.chance(0.7) else self.pick([15.0, 20.0, 25.0])
        elif kind == "count":
            v = float(self.pick([0, 1, 2, 3, 5]))
        elif kind.startswith("calendar:"):
            f = kind.split(":")[1]
            lo, hi = {"weekday": (1, 5), "month": (1, 12), "year": (2015, 2025), "day_of_month": (1, 31), "quarter": (1, 4),
                      "trading_day_of_month": (1, 23), "trading_days_left_in_month": (0, 22)}[f]
            v = float(self.r.randint(lo, hi))
        else:
            v = self.pick([0.0, 1.0, 0.5, 2.0, -1.0])
        return {"type": "number", "value": v} if self.chance(0.7) else v

    def price(self, depth: int):
        t = self.pick(PRICE_TYPES if depth < 3 else ["open", "high", "low", "close", "price", "highest", "number"])
        if t in ("open", "high", "low", "close"):
            if self.chance(0.2):
                return self.pick(["open", "high", "low", "close", "prev_close", "prev_high", "prev_low", "prev_open", "next_open", "next_close"])
            return {"type": t, "day": self.day()}
        if t == "price":
            if self.chance(0.1):
                return self.pick(NY_CLOCKS)
            return {"type": "price", "at": self.at(), "day": self.day()}
        if t in ("highest", "lowest"):
            return {"type": t, **self.win(True), "day": self.day()}
        if t == "vwap":
            return {"type": "vwap", "at": self.at("to"), "day": self.day()}
        if t == "level":
            lv = {"type": "level", "base": self.price(depth + 1)}
            if self.chance(0.6):
                lv["percent"] = self.pick([0.5, -0.5, 1.0, -1.0, 0.1, 0.0, -0.25])
            else:
                lv["points"] = self.pick([0.05, -0.05, 1.0, -1.0, 0.0])
            return lv
        if t == "math":
            op = self.pick(["add", "min", "max", "multiply", "abs", "subtract2", "divide"])
            if op == "add":
                return {"type": "math", "op": "add", "of": [self.price(depth + 1), self.points(depth + 1)]}
            if op == "subtract2":
                return {"type": "math", "op": "subtract", "of": [self.price(depth + 1), self.points(depth + 1)]}
            if op in ("min", "max"):
                return {"type": "math", "op": op, "of": [self.price(depth + 1) for _ in range(self.r.randint(2, 3))]}
            if op == "multiply":
                return {"type": "math", "op": "multiply", "of": [self.price(depth + 1), self.pick([1.0, 0.99, 1.01])]}
            if op == "divide":
                return {"type": "math", "op": "divide", "of": [self.price(depth + 1), self.pick([1.0, 2.0])]}
            return {"type": "math", "op": "abs", "of": [self.price(depth + 1)]}
        if t == "rolling":
            return {"type": "rolling", "stat": self.pick(["mean", "max", "min", "median"]), "value": self.price(depth + 2),
                    "sessions": self.pick([2, 3, 5, 20, 60, 100]), "ending_day": self.pick([-1, 0, -1, 1, -5, 30])}
        if t == "period_close":
            return {"type": "period_close", "unit": self.pick(["week", "month", "quarter", "year"]), "offset": self.pick([-1, -1, 0, 1, -2, -12, 2])}
        return self.number("price")

    def percent(self, depth: int):
        k = self.r.random()
        if k < 0.6 or depth >= 3:
            if self.chance(0.15):
                return self.pick(["gap_percent", "day_change_percent", "open_to_close_percent", "prev_day_change_percent"])
            return {"type": "change", "from": self.price(depth + 1), "to": self.price(depth + 1)}
        if k < 0.7:
            src = self.pick(["volume", "vix"])
            return {"type": "change", "from": self.value(src, depth + 1, no_number=True), "to": self.value(src, depth + 1, no_number=True)}
        if k < 0.8:
            return {"type": "math", "op": self.pick(["abs", "negate"]), "of": [self.percent(depth + 1)]}
        if k < 0.9:
            return {"type": "math", "op": self.pick(["subtract", "max", "min", "add"]), "of": [self.percent(depth + 1), self.percent(depth + 1)]}
        return {"type": "rolling", "stat": self.pick(["mean", "max", "min", "sum", "median", "std"]), "value": self.percent(depth + 2),
                "sessions": self.pick([2, 3, 5, 10, 20]), "ending_day": self.pick([-1, 0, -2])}

    def points(self, depth: int):
        k = self.r.random()
        if k < 0.5 or depth >= 3:
            return {"type": "change", "from": self.price(depth + 1), "to": self.price(depth + 1), "unit": "points"}
        if k < 0.7:
            return {"type": "math", "op": "subtract", "of": [self.price(depth + 1), self.price(depth + 1)]}
        if k < 0.85:
            return {"type": "rolling", "stat": "std", "value": self.price(depth + 2), "sessions": self.pick([2, 5, 20]),
                    "ending_day": self.pick([-1, 0])}
        return self.number("points")

    def time(self, depth: int):
        k = self.r.random()
        if k < 0.25:
            return {"type": "clock", "at": self.at()}
        if k < 0.6:
            return {"type": "time_of", "what": self.pick(["high", "low"]), **self.win(), "day": self.pick([0, 0, 0, -1, 1])}
        return {"type": "first_time", "event": self.reaches(depth + 1), **self.win(), "day": self.pick([0, 0, 0, -1, 1])}

    def reaches(self, depth: int) -> dict:
        return {"type": "reaches", "level": self.price(depth + 1), "side": self.pick(["at_or_above", "above", "at_or_below", "below"])}

    def value(self, kind: str, depth: int = 0, no_number: bool = False):
        if kind == "price":
            return self.price(depth)
        if kind == "percent":
            return self.percent(depth)
        if kind == "points":
            return self.points(depth)
        if kind == "time":
            return self.time(depth)
        if kind == "volume":
            if self.chance(0.5):
                return {"type": "volume", "day": self.day()} if self.chance(0.8) else self.pick(["volume", "prev_volume"])
            if self.chance(0.7):
                return {"type": "volume_between", **self.win(True), "day": self.day()}
            return {"type": "rolling", "stat": self.pick(["sum", "mean", "max"]), "value": {"type": "volume", "day": 0},
                    "sessions": self.pick([2, 5]), "ending_day": -1}
        if kind == "vix":
            if not self.chance(0.85):
                return "vix"
            return {"type": "vix", "field": self.pick(["close", "open", "high", "low"]), "day": self.pick([-1, -1, 0, 1, -2, -5])}
        if kind == "count":
            return {"type": "streak", "of": self.cond(depth + 2), "ending_day": self.pick([-1, 0, 0, -3, 2])}
        if kind.startswith("calendar:"):
            return {"type": "calendar", "field": kind.split(":")[1], "day": self.pick([0, 0, -1, 1, 5])}
        if kind == "ratio":
            return {"type": "math", "op": "divide", "of": [self.price(depth + 1), self.price(depth + 1)]}
        return self.number(kind)

    KINDS = ["price"] * 5 + ["percent"] * 5 + ["points", "time", "time", "volume", "vix", "count", "ratio"] + \
        [f"calendar:{f}" for f in ("weekday", "month", "year", "day_of_month", "quarter", "trading_day_of_month", "trading_days_left_in_month")]

    def measurable(self, depth: int):
        """(value, kind) for something that changes from session to session."""
        k = self.pick(self.KINDS)
        return self.value(k, depth, no_number=True), k

    # conditions ---------------------------------------------------------------
    def compare(self, depth: int) -> dict:
        left, k = self.measurable(depth)
        if k == "ratio":
            k = "number"
        right = self.value(k, depth + 1) if (self.chance(0.6) or k == "time") else self.number(k)
        op = self.pick([">", ">=", "<", "<=", "==", "!="] if k != "percent" else [">", ">=", "<", "<="])
        if self.chance(0.5):
            left, right = right, left
        return {"type": "compare", "left": left, "op": op, "right": right}

    def cond(self, depth: int = 0) -> dict:
        if depth >= 4:
            return self.compare(depth)
        k = self.r.random()
        if k < 0.30:
            return self.compare(depth)
        if k < 0.36:
            v, kd = self.measurable(depth)
            kd = "number" if kd == "ratio" else kd
            if kd == "time":
                return {"type": "between", "value": v, "low": {"type": "clock", "at": self.at()}, "high": {"type": "clock", "at": self.at()}}
            lo, hi = self.number(kd), self.number(kd)
            lv = lambda x: x["value"] if isinstance(x, dict) else x  # noqa: E731
            if lv(lo) > lv(hi):
                lo, hi = hi, lo
            return {"type": "between", "value": v, "low": lo, "high": hi}
        if k < 0.42:
            return {"type": self.pick(["all", "any"]), "of": [self.cond(depth + 1) for _ in range(self.r.randint(1, 3))]}
        if k < 0.46:
            return {"type": "not", "of": self.cond(depth + 1)}
        if k < 0.51:
            return {"type": "weekday", "days": self.r.sample(["mon", "tue", "wed", "thu", "fri"], self.r.randint(1, 3)),
                    "day": self.pick([0, 0, -1, 1])}
        if k < 0.55:
            return {"type": "month", "months": self.r.sample(range(1, 13), self.r.randint(1, 4)), "day": self.pick([0, 0, -1, 1, 20])}
        if k < 0.62:
            return {"type": "on_day", "day": self.pick([-1, -1, 1, -2, 2, -5, 100, -100]), "condition": self.cond(depth + 2)}
        if k < 0.78:
            return {"type": "touches", "level": self.price(depth + 1), "side": self.pick(["at_or_above", "above", "at_or_below", "below"]),
                    **self.win(),
                    "day": self.pick([0, 0, 0, -1, 1])}
        if k < 0.88:
            return {"type": "before", "first": self.reaches(depth), "second": self.reaches(depth), **self.win(), "day": self.pick([0, 0, 0, -1, 1])}
        ds = self.h["dates"]
        picked = self.r.sample(ds, min(len(ds), self.r.randint(1, 8)))
        if self.chance(0.3):
            picked.append(self.pick([date(2024, 11, 16), date(2024, 11, 28), date(2030, 1, 2), NULL_CLOSE]))
        return {"type": "dates", "dates": [d.isoformat() for d in picked], "day": self.pick([0, 0, -1, 1]), "label": "picked dates"}

    # measures -----------------------------------------------------------------
    def measure(self, kind: str | None = None) -> dict:
        t = kind or self.pick(["frequency"] * 3 + ["statistics"] * 3 + ["time_distribution", "path", "race", "rows", "count"])
        if t == "frequency":
            return {"type": "frequency", "outcome": self.cond(1)}
        if t == "statistics":
            v, _ = self.measurable(1)
            m = {"type": "statistics", "value": v}
            if self.chance(0.4):
                m["percentiles"] = sorted(set(self.r.sample([1, 5, 10, 25, 33.3, 50, 75, 90, 95, 99], self.r.randint(1, 4))))
            return m
        if t == "time_distribution":
            v = self.time(1)
            while v["type"] == "clock":
                v = self.time(1)
            return {"type": "time_distribution", "value": v, "bucket_minutes": self.pick([5, 10, 15, 30, 60])}
        if t == "path":
            m = {"type": "path", **self.win(), "step_minutes": self.pick([1, 5, 10, 15, 30])}
            if self.chance(0.4):
                m["relative_to"] = self.price(2)
            return m
        if t == "race":
            return {"type": "race", "a": self.reaches(1), "b": self.reaches(1), **self.win()}
        if t == "rows":
            cols = [{"label": f"c{i}", "value": self.measurable(1)[0]} for i in range(self.r.randint(0, 3))]
            order = self.pick(["date", "date_desc", "first_column", "first_column_desc"]) if cols else self.pick(["date", "date_desc"])
            return {"type": "rows", "columns": cols, "order": order, "limit": self.pick([1, 5, 200, 10000])}
        return {"type": "count"}

    def period(self) -> dict:
        h = self.h
        first, last = h["first"], h["last"]
        k = self.r.random()
        if k < 0.25:
            return {}
        if k < 0.35:
            d = self.pick(h["dates"])
            return {"start": d.isoformat(), "end": d.isoformat()}
        if k < 0.40:
            return self.pick([{"start": "2030-01-01"}, {"end": "2001-01-01"}, {"start": "2000-01-01", "end": "2000-12-31"},
                              {"start": "2024-11-16", "end": "2024-11-17"}])   # outside the history; a weekend
        if k < 0.55:
            if self.chance(0.5):
                return {"start": (first - timedelta(days=self.r.randint(0, 30))).isoformat()}
            return {"end": (last + timedelta(days=self.r.randint(-60, 30))).isoformat()}
        a, b = sorted(self.r.sample(h["dates"], 2))
        return {"start": a.isoformat(), "end": b.isoformat()}

    def study(self) -> dict:
        p = {"kind": "study", "symbol": self.pick(self.symbols), "measure": self.measure()}
        per = self.period()
        if per:
            p["period"] = per
        if self.chance(0.85):
            p["where"] = [self.cond(0) for _ in range(self.r.randint(1, 3) if not self.focus else self.r.randint(0, 1))]
        k = self.r.random()
        if k < 0.15:
            p["split_by"] = {"type": self.pick(["weekday", "month", "quarter", "year"])}
        elif k < 0.25:
            v, kd = self.measurable(1)
            while kd == "time":
                v, kd = self.measurable(1)
            num = lambda: self.number("number" if kd == "ratio" else kd)  # noqa: E731
            edges = sorted({float(x["value"] if isinstance(x, dict) else x) for x in (num() for _ in range(self.r.randint(1, 3)))})
            p["split_by"] = {"type": "buckets", "value": v, "edges": edges}
        elif k < 0.35:
            mtype = p["measure"]["type"]
            groups = []
            for i in range(self.r.randint(2, 3)):
                g = {"label": f"g{i}", "where": [self.cond(0) for _ in range(self.r.randint(0, 2))]}
                if self.chance(0.4):
                    g["period"] = self.period()
                if self.chance(0.4):
                    g["measure"] = self.measure(mtype)
                groups.append(g)
            p["groups"] = groups
        if self.chance(0.03):
            p["more_measures"] = [self.measure()]
        return p
