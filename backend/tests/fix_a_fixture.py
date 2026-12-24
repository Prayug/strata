"""SYNTHETIC hand-built stores for the V13 engine and plan-backtest fixes (tests/test_v13_fix_a_*.py). Nothing here is market data.

A store holds SPY one-minute bars from a function, option TRADE bars from an explicit list of prints, and the option-bar index, so
that every right answer can be worked out by hand. Adapted from the V13 audit's fixture builder.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path

import polars as pl

from strata.core import calendar as cal
from strata.data.providers import sources as SRC
from strata.data.store import MarketStore, SymbolMeta
from strata.plan import backtest as B, schema as S
from tests.helpers import et_epoch, write_minutes


def hm(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


def mk(s: str) -> int:
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def build(root: Path, days: list[date], spot, prints: list[tuple], listed: list[tuple] = (), raw_rows: list[dict] = (), symbol: str = "SPY") -> MarketStore:
    """prints: (session, "HH:MM" at which the one-minute bar ENDS, strike, "C"/"P", expiration, price). The bar is stored with
    ts = end - 1 minute, as a provider stores a bar (by its start). listed: (session, strike, right, expiration) put in the index as
    "empty" (downloaded, did not trade). spot(d, i): close of the underlying's i-th minute bar of session d (i = -1: the open)."""
    st = MarketStore(Path(root) / "market")
    st.upsert_symbol(SymbolMeta(symbol=symbol, kind="etf", multiplier=100.0))
    write_minutes(st, symbol, [cal.prev_trading_day(days[0])] + list(days), spot)
    rows, seen = list(raw_rows), {}
    for d, end, k, r, exp, px in prints:
        occ = SRC.occ_symbol(symbol, exp, r, float(k))
        rows.append({"ts": datetime.fromtimestamp(et_epoch(d, hm(mk(end) - 1)), tz=timezone.utc), "occ": occ, "expiration": exp, "strike": float(k),
                     "right": r, "open": px, "high": px, "low": px, "close": px, "volume": 10})
        seen[(d, occ)] = {"date": d, "occ": occ, "expiration": exp, "strike": float(k), "right": r, "bars": seen.get((d, occ), {}).get("bars", 0) + 1,
                          "status": "ok", "pages": 1}
    for d, k, r, exp in listed:
        occ = SRC.occ_symbol(symbol, exp, r, float(k))
        seen.setdefault((d, occ), {"date": d, "occ": occ, "expiration": exp, "strike": float(k), "right": r, "bars": 0, "status": "empty", "pages": 1})
    st.write_option_bars(symbol, "testfeed", pl.DataFrame(rows).with_columns(pl.col("ts").cast(pl.Datetime("us", "UTC"))), list(seen.values()))
    return st


def stub_audit(plan, trades, moments, store=None, prices="intraday", **kw):
    return {"ok": True, "checks": [{"name": "stub audit", "ok": True, "checked": len(trades), "failed": 0, "detail": "", "examples": []}], "trades": {}, "summary": {}}


def plan(**kw) -> S.Backtest:
    d = {"kind": "backtest", "symbol": "SPY", "costs": {"commission_per_contract": 0, "slippage_percent": 0}}
    d.update(kw)
    return S.Backtest.model_validate(d)


def run(store, p, real_audit: bool = False) -> dict:
    return B.run(p, store) if real_audit else B.run(p, store, auditor=stub_audit)
