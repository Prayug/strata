"""After the V11 evaluation: the independent re-pricing (strata.research.reference_options) prices an exit whose time is
exactly the session's close as it prices an exit after the close.

A small hand-written store: SPY minute bars over five sessions ending with the early close of 2024-07-03 (13:00), and
same-day call prints on 2024-07-02 (a regular session) and 2024-07-03. The underlying is 500 until late in the session and
501.50 for its last ten minutes; the last prints before the close (2.00) are above the intrinsic value at the close (1.50),
so the two rules give different prices."""
from __future__ import annotations

from datetime import date, datetime, timezone

import polars as pl
import pytest

from strata.core import calendar as cal
from strata.data.providers import sources as SRC
from strata.data.store import MarketStore, SymbolMeta
from strata.research.reference import Reference
from strata.research.reference_options import option_backtest
from tests.helpers import et_epoch, write_minutes

DAYS = [date(2024, 6, 27), date(2024, 6, 28), date(2024, 7, 1), date(2024, 7, 2), date(2024, 7, 3)]
REGULAR, EARLY = date(2024, 7, 2), date(2024, 7, 3)


def spot(d: date, i: int) -> float:
    return 501.5 if i >= cal.session_minutes(d) - 10 else 500.0


def prints(d: date) -> dict[int, float]:
    """Minute of day at which each one-minute bar STARTS -> its close."""
    close = 570 + cal.session_minutes(d)
    return {599: 1.00, close - 32: 1.20, close - 2: 2.00, close - 1: 2.00}


@pytest.fixture
def ref(tmp_path):
    st = MarketStore(tmp_path / "market")
    st.upsert_symbol(SymbolMeta(symbol="SPY", kind="etf", multiplier=100.0))
    write_minutes(st, "SPY", DAYS, spot)
    rows, index = [], []
    for d in (REGULAR, EARLY):
        for k in (499.0, 500.0, 501.0):
            occ = SRC.occ_symbol("SPY", d, "C", k)
            for m, px in prints(d).items():
                rows.append({"ts": datetime.fromtimestamp(et_epoch(d, f"{m // 60:02d}:{m % 60:02d}"), tz=timezone.utc), "occ": occ, "expiration": d,
                             "strike": k, "right": "C", "open": px, "high": px, "low": px, "close": px, "volume": 10})
            index.append({"date": d, "occ": occ, "expiration": d, "strike": k, "right": "C", "bars": len(prints(d)), "status": "ok", "pages": 1})
    st.write_option_bars("SPY", "alpaca", pl.DataFrame(rows).with_columns(pl.col("ts").cast(pl.Datetime("us", "UTC"))), index)
    return Reference(tmp_path / "market" / "datasets")


def trade(ref, d: date, exit_: str) -> dict:
    out = option_backtest({"symbol": "SPY", "right": "call", "entry": "10:00", "exit": exit_, "dte": 0, "contracts": 1}, ref)
    return next(t for t in out["per_trade"] if t["date"] == d.isoformat())


def test_the_store_is_what_the_test_assumes():
    assert cal.session_minutes(EARLY) == 210 and cal.session_minutes(REGULAR) == 390


@pytest.mark.parametrize("d,at_close,after_close", [(EARLY, "13:00", "14:00"), (REGULAR, "16:00", "16:05")])
def test_an_exit_at_the_close_is_priced_as_an_exit_after_it(ref, d, at_close, after_close):
    at, after = trade(ref, d, at_close), trade(ref, d, after_close)
    assert after["strike"] == 500.0 and after["exit_print"] == pytest.approx(1.50) and after["settled"] is False
    assert at == after  # the same sale at the same close: intrinsic value against the underlying's last minute, not the last print
    assert at["pnl"] == pytest.approx((1.50 - 1.00) * 100 - 2 * 0.65)


@pytest.mark.parametrize("d,before_close", [(EARLY, "12:30"), (REGULAR, "15:30")])
def test_an_exit_before_the_close_keeps_the_last_print(ref, d, before_close):
    t = trade(ref, d, before_close)
    assert t["exit_print"] == pytest.approx(1.20) and t["exit_minute"] == 570 + cal.session_minutes(d) - 30
