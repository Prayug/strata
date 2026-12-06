"""Tiny hand-built stores for the edge tests of docs/PLAN_CALCULATION.md (tests/test_v11_edges.py).

A session is written as a dict: {"date": date, "daily": {...} | None, "bars": [...] | None}. Bars are given in New York
wall-clock time as (hhmm, open, high, low, close, volume); `flat(hhmm, px)` is a bar that trades at one price. Every test
runs both calculations (`strata.plan.study` and `strata.plan.recheck`) through `CALCS` and checks the figure worked out
by hand beside it.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import polars as pl
import pytest

from strata.core import calendar as cal
from strata.data.store import MarketStore, SymbolMeta
from strata.plan import recheck, study, validate
from strata.plan import schema as S

CALCS = {"study": study, "recheck": recheck}


def calcs(study_xfail: str | None = None, recheck_xfail: str | None = None):
    """Parametrize a test over both calculations; a reason marks that calculation's case as a strict expected failure."""
    def one(name, why):
        return pytest.param(name, marks=pytest.mark.xfail(strict=True, reason=why), id=name) if why else pytest.param(name, id=name)
    return pytest.mark.parametrize("calc", [one("study", study_xfail), one("recheck", recheck_xfail)])


def weekdays(n: int, start: date = date(2024, 9, 3)) -> list[date]:
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def bar(hhmm: str, o: float, h: float, l: float, c: float, v: float | None = 1000.0) -> tuple:
    return (hhmm, o, h, l, c, v)


def flat(hhmm: str, px: float, v: float | None = 1000.0) -> tuple:
    return (hhmm, px, px, px, px, v)


def daily(o, h, l, c, v=1e6) -> dict:
    return {"open": o, "high": h, "low": l, "close": c, "volume": v}


def sess(d: date, o=None, h=None, l=None, c=None, v=1e6, bars=None, no_daily=False) -> dict:
    """A session; the daily row is given by o/h/l/c/v (None stays null), the bars by `bars`."""
    return {"date": d, "daily": None if no_daily else daily(o, h, l, c, v), "bars": bars}


def whole(o: float, c: float, *middle: tuple, first: str = "09:30", last: str = "15:59") -> list[tuple]:
    """Bars of a whole minute session: a flat bar at `first` (price o), the bars given, a flat bar at `last` (price c)."""
    return [flat(first, o), *middle, flat(last, c)]


def _ts(d: date, hhmm: str) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return datetime(d.year, d.month, d.day, h, m, tzinfo=cal.ET).astimezone(timezone.utc)


def build(tmp_path, sessions: list[dict], vix: dict | None = None, symbol: str = "SPY", vol_index: str | None = None,
          extra_index: dict | None = None) -> MarketStore:
    """A store under tmp_path/market. vix: {date: {"open":..,"high":..,"low":..,"close":..}} written as VIX (or as
    `vol_index` when the symbol's metadata names one); extra_index: {symbol: rows} for more index records."""
    st = MarketStore(tmp_path / "market")
    st.upsert_symbol(SymbolMeta(symbol=symbol, kind="etf", exercise="american", settlement="physical", multiplier=100.0, provider="test",
                                vol_index=vol_index))
    rows = [{"date": s["date"], **s["daily"]} for s in sessions if s.get("daily") is not None]
    if rows:
        st.write_daily(symbol, pl.DataFrame(rows, schema={"date": pl.Date, "open": pl.Float64, "high": pl.Float64, "low": pl.Float64,
                                                          "close": pl.Float64, "volume": pl.Float64}))
    bars = []
    for s in sessions:
        for (hhmm, o, h, l, c, v) in s.get("bars") or []:
            bars.append({"ts": _ts(s["date"], hhmm), "open": o, "high": h, "low": l, "close": c, "volume": v})
    if bars:
        st.write_minutes(symbol, pl.DataFrame(bars, schema={"ts": pl.Datetime("us", "UTC"), "open": pl.Float64, "high": pl.Float64,
                                                             "low": pl.Float64, "close": pl.Float64, "volume": pl.Float64}))
    idx = {}
    if vix:
        idx[vol_index or "VIX"] = vix
    idx.update(extra_index or {})
    for sym, recs in idx.items():
        df = pl.DataFrame([{"date": d, "open": r.get("open"), "high": r.get("high"), "low": r.get("low"), "close": r.get("close"), "volume": 0.0}
                           for d, r in sorted(recs.items())],
                          schema={"date": pl.Date, "open": pl.Float64, "high": pl.Float64, "low": pl.Float64, "close": pl.Float64, "volume": pl.Float64})
        st.write_daily(sym, df, provider="cboe", obs="index")
    return st


def plan(measure: dict, where: list | None = None, symbol: str = "SPY", **extra) -> dict:
    return {"kind": "study", "symbol": symbol, "where": where or [], "measure": measure, **extra}


def run(calc: str, store: MarketStore, p: dict, check: bool = True) -> dict:
    model = S.Study.model_validate(p)
    if check:
        problems = validate.check(model)
        assert not problems, f"the plan does not pass validation, so the test itself is wrong: {[str(x) for x in problems]}"
    return CALCS[calc].calculate(model, store)


def column(calc: str, store: MarketStore, value, **extra) -> dict[str, float | None]:
    """The value on every session of the period: {iso date: value}."""
    r = run(calc, store, plan({"type": "rows", "columns": [{"label": "v", "value": value}], "limit": 10000}, **extra))
    return {row["date"]: row["values"][0] for row in r["measure"]["rows"]}


def columns(calc: str, store: MarketStore, values: list, **extra) -> dict[str, list]:
    r = run(calc, store, plan({"type": "rows", "columns": [{"label": f"c{i}", "value": v} for i, v in enumerate(values)], "limit": 10000}, **extra))
    return {row["date"]: row["values"] for row in r["measure"]["rows"]}


def truth(calc: str, store: MarketStore, cond: dict, **extra) -> dict[str, bool | None]:
    """The truth of a condition on every session of the period: True, False, or None for unknown."""
    m = run(calc, store, plan({"type": "frequency", "outcome": cond}, **extra))["measure"]
    out = {d: True for d in m["hits"]} | {d: False for d in m["misses"]} | {d: None for d in m["unknown"]}
    return dict(sorted(out.items()))


def iso(d: date) -> str:
    return d.isoformat()


def cmp(l, op, r) -> dict:
    return {"type": "compare", "left": l, "op": op, "right": r}


def price(at, day: int = 0) -> dict:
    return {"type": "price", "at": at, "day": day}


def num(x: float) -> dict:
    return {"type": "number", "value": x}


def approx_dict(got: dict, want: dict, tol: float = 1e-9) -> bool:
    if set(got) != set(want):
        return False
    for k, w in want.items():
        g = got[k]
        if w is None or g is None:
            if not (w is None and g is None):
                return False
        elif isinstance(w, (int, float)) and not isinstance(w, bool):
            if abs(float(g) - float(w)) > tol * max(1.0, abs(float(w))):
                return False
        elif g != w:
            return False
    return True
