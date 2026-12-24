"""V13 performance (PERF-engine): the engine's fast paths give the same result as the plain ones, to the last digit.

The option chain of a session is built from its trade bars straight from arrays (DayChain.from_trade_arrays) instead of through a
data frame; STRATA_ENGINE_PLAIN_LOOP=1 builds it the old way. A covered position's margin requirement is kept while its contracts do
not change; the fill price of a research plan is worked out without copying the settings; index lookups are remembered. Each test
below holds one of them equal to what it replaced: a whole plan backtest trade for trade (every field, every figure, the equity
curve and the audit's verdict), or the replaced formula on its own.

Every price in this file is SYNTHETIC: a hand-made store of SPY one-minute bars and option trade prints (tests/fix_a_fixture.py),
nothing from the market.
"""
from __future__ import annotations

import json
import math
import random
from datetime import date

import numpy as np
import pytest

from strata.core import calendar as cal
from strata.engine import execution as X
from strata.engine import market as M
from strata.engine.engine import fill_price
from strata.engine.margin import MLeg, requirement, spot_independent
from strata.engine.models import Execution
from tests import fix_a_fixture as fx

DAYS = cal.trading_days(date(2024, 3, 4), date(2024, 3, 15))  # two full weeks, no holiday
STRIKES = range(496, 505)


def _spot(d: date, i: int) -> float:
    """SYNTHETIC: a slow wave around 500 that differs by session, so that targets, stops and underlying moves are reached on some
    sessions and not on others."""
    k = DAYS.index(d) if d in DAYS else 0
    i = max(i, 0)
    return round(500.0 + (k % 3 - 1) * 0.8 + 2.2 * math.sin(i / (25.0 + 7 * (k % 4))) + 0.004 * i * (1 if k % 2 else -1), 2)


def _premium(spot: float, k: float, right: str, minutes_left: float) -> float:
    """SYNTHETIC option price: intrinsic value plus a time value that shrinks toward the close."""
    intr = max(spot - k, 0.0) if right == "C" else max(k - spot, 0.0)
    return round(intr + 0.6 * math.sqrt(max(minutes_left, 1.0) / 390.0) * math.exp(-abs(spot - k) / 3.0) + 0.02, 2)


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    prints = []
    for di, d in enumerate(DAYS):
        nxt = DAYS[di + 1] if di + 1 < len(DAYS) else None
        n = cal.session_minutes(d)
        for i in range(n):
            # a print every 2 minutes for most contracts, every 7 for the outer strikes: stale marks and gaps happen
            end_minute = 570 + i + 1
            s = _spot(d, i)
            for k in STRIKES:
                if i % (7 if abs(k - 500) >= 4 else 2):
                    continue
                for r in ("C", "P"):
                    prints.append((d, fx.hm(end_minute), k, r, d, _premium(s, k, r, n - i - 1)))
                    if nxt is not None and i % 4 == 0:
                        prints.append((d, fx.hm(end_minute), k, r, nxt, _premium(s, k, r, n - i - 1 + 390)))
    return fx.build(tmp_path_factory.mktemp("perf_identity"), DAYS, _spot, prints)


C = {"id": "call", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 0}}
P = {"id": "put", "side": "buy", "right": "put", "strike": {"type": "atm"}, "expiration": {"days": 0}}
PLANS = {
    "time exit": dict(legs=[C], entry={"at": ["09:35"]}, exits={"time": "15:30"}),
    "target and stop": dict(legs=[C], entry={"at": ["10:00"]}, exits={"profit_target": {"percent": 30}, "stop_loss": {"percent": 20}, "time": "15:00"}),
    "credit spread to expiration": dict(legs=[{"id": "sp", "side": "sell", "right": "put", "strike": {"type": "atm"}, "expiration": {"days": 0}},
                                              {"id": "lp", "side": "buy", "right": "put", "strike": {"type": "from_leg", "leg": "sp", "points": -3}, "expiration": {"days": 0}}],
                                        entry={"at": ["11:00"]}, exits={"profit_target": {"multiple": 0.5}, "stop_loss": {"dollars": 60}, "hold_to_expiration": True}),
    "naked short put": dict(legs=[{"id": "sp", "side": "sell", "right": "put", "strike": {"type": "atm", "strikes": -1}, "expiration": {"days": 0}}],
                            entry={"at": ["10:30"]}, exits={"profit_target": {"percent": 50}, "hold_to_expiration": True}),
    "two entries, premium size": dict(legs=[P], entry={"at": ["10:00", "10:20"], "max_open": 2}, exits={"stop_loss": {"percent": 25}, "after_minutes": 30},
                                      size={"type": "premium_dollars", "value": 300}),
    "next session, one open": dict(legs=[{"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"sessions": 1}}],
                                   entry={"at": ["15:00"], "max_open": 1}, exits={"time": "15:00", "sessions_later": 1}),
    "straddle, underlying exits": dict(legs=[C, {"id": "put", "side": "buy", "right": "put", "strike": {"type": "from_leg", "leg": "call", "points": 0}, "expiration": {"days": 0}}],
                                       entry={"at": ["09:45"]}, exits={"underlying_up": 0.3, "underlying_down": 0.3, "time": "14:00"}),
}


def _clean(o):
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items() if k not in ("runtime", "seconds", "created")}
    if isinstance(o, list):
        return [_clean(v) for v in o]
    return o


def _record(store, plan, monkeypatch, plain: bool) -> tuple[dict, int]:
    calls = []
    real = M.DayChain.from_trade_arrays.__func__

    def counting(cls, a, r=0.04):
        calls.append(1)
        return real(cls, a, r)
    monkeypatch.setattr(M.DayChain, "from_trade_arrays", classmethod(counting))
    from strata.engine import engine as E
    tape = E.session_tape
    monkeypatch.setattr(E, "session_tape", lambda *a, **k: (calls.append(1), tape(*a, **k))[1])
    if plain:
        monkeypatch.setenv("STRATA_ENGINE_PLAIN_LOOP", "1")
    else:
        monkeypatch.delenv("STRATA_ENGINE_PLAIN_LOOP", raising=False)
    rec = fx.run(store, fx.plan(period={"start": DAYS[0].isoformat(), "end": DAYS[-1].isoformat()}, **plan), real_audit=True)
    return _clean(json.loads(json.dumps(rec, default=str, sort_keys=True))), len(calls)


@pytest.mark.parametrize("name", list(PLANS))
def test_a_plan_backtest_on_the_fast_paths_equals_the_plain_loop_trade_for_trade(store, monkeypatch, name):
    fast, n_fast = _record(store, PLANS[name], monkeypatch, plain=False)
    plain, n_plain = _record(store, PLANS[name], monkeypatch, plain=True)
    assert n_fast > 0 and n_plain == 0  # the fast path was taken, and the plain one did not take it
    assert fast["status"] == plain["status"]
    assert len(fast["_trades"]) == len(plain["_trades"]) > 0
    for a, b in zip(fast["_trades"], plain["_trades"]):
        assert a == b
    assert fast == plain  # every figure, the equity curve, the entries and skips, the audit's checks


def test_the_chain_built_from_arrays_equals_the_chain_built_from_the_frame_attribute_for_attribute(store):
    ser_df = store.read_best_bars("SPY", DAYS[0], DAYS[-1])
    ser = M.UnderlyingSeries(ser_df, official=store.official_closes("SPY", DAYS[0], DAYS[-1]))
    for d in DAYS[:4]:
        o, c = cal.session_bounds(d)
        ticks = list(range(int(o.timestamp()), int(c.timestamp()) + 1, 60))
        bars = store.read_option_bars("SPY", d, columns=["ts", "occ", "expiration", "strike", "right", "close", "volume"])
        df, s1 = M.expand_trade_bars(bars, ticks, ser, d)
        arrs, s2 = M._expand_trade_core(bars, ticks, ser, d)
        assert s1 == s2
        a, b = M.DayChain(df, 0.04), M.DayChain.from_trade_arrays(arrs, 0.04)
        assert set(a.__dict__) == set(b.__dict__)
        for k, v in a.__dict__.items():
            w = b.__dict__[k]
            if isinstance(v, np.ndarray):
                assert v.dtype == w.dtype and v.shape == w.shape, k
                assert np.array_equal(v, w, equal_nan=v.dtype.kind == "f"), k
            else:
                assert v == w, k
        for i in (0, len(a.ts) // 3, len(a.ts) - 1):  # the greeks worked out when a row is read
            for g in ("iv", "delta", "gamma", "theta", "vega"):
                x, y = float(getattr(a, g)[i]), float(getattr(b, g)[i])
                assert x == y or (math.isnan(x) and math.isnan(y))


def _old_fill_price(bid, ask, side, ex):
    """engine.fill_price as it was before V13 wave 2 (a copy of the settings at every call)."""
    if not ex.slippage_percent_first:
        return X.fill_price(bid, ask, side, ex)
    base = X.fill_price(bid, ask, side, ex.model_copy(update={"slippage_per_contract": 0.0, "extra_slippage_pct": 0.0}))
    return max(0.0, base * (1 + side * ex.extra_slippage_pct / 100.0) + side * ex.slippage_per_contract)


@pytest.mark.parametrize("model", ["conservative", "midpoint", "custom"])
def test_a_plan_fill_price_without_a_copy_of_the_settings_equals_the_copy(model):
    rnd = random.Random(7)
    ex = Execution(fill_model=model, custom_fraction=0.3, slippage_per_contract=0.02, extra_slippage_pct=3.0, slippage_percent_first=True)
    for _ in range(3000):
        bid = rnd.choice([0.0, 0.01, round(rnd.uniform(0, 8), 2)])
        ask = bid + rnd.choice([0.0, 0.01, round(rnd.uniform(0, 1), 2)])
        for side in (1, -1, 0):
            a, b = fill_price(bid, ask, side, ex), _old_fill_price(bid, ask, side, ex)
            assert a == b and math.copysign(1, a) == math.copysign(1, b)


def test_a_requirement_said_not_to_depend_on_the_spot_does_not_change_with_the_spot_or_the_premiums():
    rnd = random.Random(11)
    kept = 0
    for _ in range(4000):
        legs = [MLeg(rnd.random() < 0.5, float(rnd.choice(range(90, 111, 5))), rnd.choice([-2, -1, 0, 1, 2]), 100.0, round(rnd.uniform(0, 5), 2))
                for _ in range(rnd.randint(0, 4))]
        shares = rnd.choice([0.0, 0.0, 100.0, -100.0, 50.0])
        model = rnd.choice(["regt", "cash"])
        if not spot_independent(legs, shares, model):
            continue
        kept += 1
        want = requirement(legs, shares, 100.0, model)
        for spot in (1.0, 80.0, 123.45, 400.0, float("nan")):
            moved = [MLeg(l.is_call, l.strike, l.qty, l.multiplier, round(rnd.uniform(0, 9), 2)) for l in legs]
            got = requirement(moved, shares, spot, model)
            assert got == want or (math.isinf(got) and math.isinf(want))
    assert kept > 500  # the property was tried on many covered positions


def test_the_remembered_session_index_equals_the_search():
    ser = M.UnderlyingSeries.__new__(M.UnderlyingSeries)
    ser.days = np.array(sorted({M.day_num(d) for d in DAYS[::2]}), np.int64)
    for d in cal.trading_days(date(2024, 2, 26), date(2024, 3, 22)) * 2:
        n = M.day_num(d)
        i = int(np.searchsorted(ser.days, n))
        assert ser.day_index(d) == (i if i < len(ser.days) and ser.days[i] == n else -1)
