"""V13 fix wave 2, engine parts of two first-wave findings, on SYNTHETIC hand-built price series (nothing here is market data):

- data-time-2: on a session with no VIX row, the legacy engine's `vix` value and the modeled-chain volatility fell back to the
  last VIX row of ANY age (a VIX record that stopped being updated answered every later session with its last close). They now
  use that close only when it is dated on or after the instrument's previous session, and give no value otherwise;
- statistics-12: each daily row carries the benchmark's close of the session before it (`benchmark_prev_close`), the base from
  which the benchmark's return over the test can count the first session's move as the strategy's equity does.
"""
from __future__ import annotations

import math
from datetime import date, datetime, time
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from strata.engine import engine as E
from strata.engine.market import UnderlyingSeries

NY = ZoneInfo("America/New_York")
MON, TUE, WED, THU = date(2024, 3, 4), date(2024, 3, 5), date(2024, 3, 6), date(2024, 3, 7)


def _series(closes: dict[date, float]) -> UnderlyingSeries:
    """Two one-minute bars a session (09:30 and 15:59), both closing at the session's close."""
    rows = []
    for d, c in closes.items():
        for hh, mm in ((9, 30), (15, 59)):
            rows.append({"ts": datetime.combine(d, time(hh, mm), NY), "open": c, "high": c, "low": c, "close": c, "volume": 1.0})
    df = pl.DataFrame(rows).with_columns(pl.col("ts").dt.convert_time_zone("UTC").cast(pl.Datetime("us", "UTC")))
    return UnderlyingSeries(df)


def _ctx(vix_days: dict[date, float]) -> E.Context:
    spy = _series({MON: 500.0, TUE: 501.0, WED: 502.0, THU: 503.0})
    bt = SimpleNamespace(events=None, series={"SPY": spy, "VIX": _series(vix_days)}, metas={"SPY": SimpleNamespace(vol_index="VIX")})
    return E.Context(bt)


def _noon(d: date) -> int:
    return int(datetime.combine(d, time(12, 0), NY).timestamp())


def test_the_vix_value_is_the_last_close_when_it_is_dated_the_previous_session():
    ctx = _ctx({MON: 14.0})  # no VIX row on Tuesday; Monday is SPY's previous session
    ctx.today = TUE
    assert ctx._feature("vix", "SPY", _noon(TUE)) == pytest.approx(14.0)


def test_the_vix_value_is_none_when_the_last_close_is_older_than_the_previous_session():
    ctx = _ctx({MON: 14.0})  # the VIX record stops on Monday; on Thursday the previous SPY session is Wednesday
    ctx.today = THU
    assert math.isnan(ctx._feature("vix", "SPY", _noon(THU)))


def _modeled_vix(monkeypatch, vix_days: dict[date, float], d: date) -> float:
    import strata.data.modeled as M
    seen = []
    monkeypatch.setattr(M, "base_vol", lambda pr, vix, rv: (seen.append(vix), (0.2, "test"))[1])
    monkeypatch.setattr(M, "modeled_chain", lambda *a, **k: pl.DataFrame())
    spy = _series({MON: 500.0, TUE: 501.0, WED: 502.0, THU: 503.0})
    fake = SimpleNamespace(cfg=SimpleNamespace(pricing=SimpleNamespace(snapshot_minutes=1, rate=0.0), strategies=[]),
                           series={"SPY": spy, "VIX": _series(vix_days)}, metas={"SPY": SimpleNamespace(vol_index="VIX")}, model_vol_note=None)
    E.Backtester._modeled_chain(fake, "SPY", d, [_noon(d)])
    (v,) = seen
    return v


def test_the_modeled_volatility_uses_the_previous_sessions_vix_close(monkeypatch):
    assert _modeled_vix(monkeypatch, {MON: 14.0}, TUE) == pytest.approx(14.0)


def test_the_modeled_volatility_ignores_a_vix_close_older_than_the_previous_session(monkeypatch):
    assert math.isnan(_modeled_vix(monkeypatch, {MON: 14.0}, THU))


def test_the_benchmark_close_of_the_session_before_is_recorded():
    spy = _series({MON: 500.0, TUE: 501.0, WED: 502.0})
    assert E.Backtester._bench_prev_close(spy, TUE) == pytest.approx(500.0)
    assert math.isnan(E.Backtester._bench_prev_close(spy, MON))  # nothing stored before the first session
    assert math.isnan(E.Backtester._bench_prev_close(None, TUE))
