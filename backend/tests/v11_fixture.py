"""A small store with a known answer to everything, for the tests of the V11 toolkit, worker pool and MCP server.

40 sessions of SPY (weekdays from 2024-09-03; no holiday and no early close among them), each with one-minute bars at
09:30, 10:00, 12:00 and 15:59 (enough to be a whole minute session). For session i (0-based):

    open      100 + i
    at 10:00  open + 0.50
    at 12:00  open - 1.00 when i is a multiple of 3, else open + 1.00         ("down at noon" on 14 sessions: i = 0, 3, ..., 39)
    close     open + 2.00 when i is even, else open - 2.00                     (closes above its open on the 20 even sessions)

So "down at noon and closed above the open" holds for i a multiple of 6: 7 of the 14. The VIX closes at 15 + (i % 10).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import polars as pl

from strata.core import calendar as cal
from tests.helpers import make_store

N = 40


def sessions() -> list[date]:
    out, d = [], date(2024, 9, 3)
    while len(out) < N:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def figures(i: int) -> dict:
    o = 100.0 + i
    noon = o - 1.0 if i % 3 == 0 else o + 1.0
    close = o + 2.0 if i % 2 == 0 else o - 2.0
    return {"open": o, "ten": o + 0.5, "noon": noon, "close": close, "high": max(o + 0.6, noon + 0.1, close + 0.1), "low": min(o - 0.1, noon - 0.1, close - 0.1)}


def _ts(d: date, hhmm: str) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return datetime(d.year, d.month, d.day, h, m, tzinfo=cal.ET).astimezone(timezone.utc)


def build(tmp_path):
    """The store under `tmp_path / "market"` (so `tmp_path` is a Strata data folder)."""
    st = make_store(tmp_path, "SPY", settlement="physical", exercise="american")
    days = sessions()
    daily, bars, vix = [], [], []
    for i, d in enumerate(days):
        f = figures(i)
        daily.append({"date": d, "open": f["open"], "high": f["high"], "low": f["low"], "close": f["close"], "volume": 1e6})
        prev = f["open"]
        for hhmm, px in (("09:30", f["open"]), ("10:00", f["ten"]), ("12:00", f["noon"]), ("15:59", f["close"])):
            # a bar's close is the price "at" the next minute; the bar that ENDS at 10:00 would be 09:59, so each bar carries its
            # price as open and close and the session's extremes come from the daily figures and these bars together
            bars.append({"ts": _ts(d, hhmm), "open": prev if hhmm != "09:30" else px, "high": max(prev, px) + 0.05, "low": min(prev, px) - 0.05, "close": px, "volume": 1000.0})
            prev = px
        vix.append({"date": d, "open": 15.0 + i % 10, "high": 16.0 + i % 10, "low": 14.0 + i % 10, "close": 15.0 + i % 10, "volume": 0.0})
    st.write_daily("SPY", pl.DataFrame(daily))
    st.write_minutes("SPY", pl.DataFrame(bars).with_columns(pl.col("ts").cast(pl.Datetime("us", "UTC"))))
    st.write_daily("VIX", pl.DataFrame(vix), provider="cboe", obs="index")
    return st


CMP = lambda l, op, r: {"type": "compare", "left": l, "op": op, "right": r}  # noqa: E731
UP_DAY = {"kind": "study", "symbol": "SPY", "measure": {"type": "frequency", "outcome": CMP("close", ">", "open")}}
NOON = {"kind": "study", "symbol": "SPY", "where": [CMP({"type": "price", "at": "12:01"}, "<", "open")], "measure": {"type": "frequency", "outcome": CMP("close", ">", "open")}}
