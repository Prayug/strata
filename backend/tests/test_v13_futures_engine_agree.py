"""Strata Futures (V13), the execution engine: the fast engine and the plain-loop reference agree trade for trade on random
SYNTHETIC bars (gaps, missing bars, a roll, several trade dates) and random strategies, under both conventions."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import polars as pl
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from strata.futures import engine, engine_ref
from strata.futures import types as T

NY = ZoneInfo("America/New_York")


def random_frame(draw, minutes: int, tick: float):
    n_days = draw(st.integers(1, 3))
    first = date(2026, 3, 2) + timedelta(days=draw(st.integers(0, 3)))
    roll_day = draw(st.integers(0, n_days))  # the trade date at whose first bar the segment changes (n_days: none)
    px = 1000.0
    rows = []
    d, done = first, 0
    while done < n_days:
        if d.weekday() < 5:
            t = datetime.combine(d, time(8, 50), NY).astimezone(timezone.utc)
            seg = 1 if done >= roll_day else 0
            for _ in range(draw(st.integers(4, 36))):
                step = draw(st.sampled_from([1, 1, 1, 1, 2, 3]))    # 2 or 3: a missing bar
                t += timedelta(minutes=minutes * step)
                gap = draw(st.integers(-12, 12)) if draw(st.integers(0, 6)) == 0 else 0
                o = round((px + gap * tick) / tick) * tick
                c = o + draw(st.integers(-16, 16)) * tick
                h = max(o, c) + draw(st.integers(0, 12)) * tick
                lo = min(o, c) - draw(st.integers(0, 12)) * tick
                rows.append({"ts": t, "open": o, "high": h, "low": lo, "close": c, "volume": None, "open_interest": None, "trade_date": d,
                             "series": "NQ.b", "contract": f"C{seg}", "segment": seg, "adj": 0.0, "bar_seconds": minutes * 60})
                px = c
            done += 1
        d += timedelta(days=1)
    return pl.DataFrame(rows, schema=T.FRAME_SCHEMA)


def finer_of(frame: pl.DataFrame, draw) -> pl.DataFrame:
    """1-minute bars inside every 5-minute bar, drawn inside its range (a synthetic finer view, not a resampling)."""
    rows = []
    for r in frame.iter_rows(named=True):
        lo, hi = r["low"], r["high"]
        n = 5
        for k in range(n):
            a = draw(st.sampled_from([lo, hi, r["open"], r["close"]]))
            b = draw(st.sampled_from([lo, hi, r["open"], r["close"]]))
            rows.append(dict(r, ts=r["ts"] + timedelta(minutes=k), open=a if k else r["open"], high=max(a, b, r["open"] if not k else a),
                             low=min(a, b, r["open"] if not k else a), close=b, bar_seconds=60))
    return pl.DataFrame(rows, schema=T.FRAME_SCHEMA)


def distance(draw):
    kind = draw(st.sampled_from(["points", "ticks", "percent", "atr", "atr_day"]))
    if kind == "points":
        return {"points": draw(st.sampled_from([1, 2.5, 4, 6.25]))}
    if kind == "ticks":
        return {"ticks": draw(st.integers(2, 30))}
    if kind == "percent":
        return {"percent": draw(st.sampled_from([0.1, 0.25, 0.5]))}
    if kind == "atr":
        return {"atr": draw(st.sampled_from([0.5, 1, 2])), "atr_bars": draw(st.integers(2, 6))}
    return {"atr": 1, "atr_bars": 1 + 1, "atr_of": "day"}


@st.composite
def case(draw, carry: bool = False):
    root = draw(st.sampled_from(["NQ", "MNQ", "RTY", "YM"]))
    spec = T.BUILTIN_SPECS[root]
    frame = random_frame(draw, 5, spec.tick_size)
    ex: dict = {}
    if draw(st.booleans()):
        ex["stop"] = distance(draw)
    n_t = draw(st.integers(0, 3))
    if n_t:
        fr = draw(st.sampled_from([[1.0], [0.5, 0.5], [0.3, 0.3, 0.4], [0.5]]))[:n_t]
        ex["targets"] = [{"distance": distance(draw), "fraction": f} for f in fr]
    if draw(st.integers(0, 3)) == 0:
        ex["trail"] = {"distance": distance(draw)} | ({"after": distance(draw)} if draw(st.booleans()) else {})
    if draw(st.integers(0, 3)) == 0:
        ex["break_even"] = {"after": distance(draw), "offset_ticks": draw(st.integers(0, 3))}
    if not carry and draw(st.booleans()):
        ex["max_minutes"] = draw(st.integers(3, 90))
    if not carry and draw(st.booleans()):
        ex["flat_at"] = draw(st.sampled_from(["10:00", "10:30", "11:00"]))
    ex["overnight"] = carry or draw(st.booleans())
    sizing = draw(st.sampled_from(["contracts", "risk_dollars", "risk_percent"])) if "stop" in ex else "contracts"
    size = {"contracts": draw(st.integers(1, 5))} if sizing == "contracts" else (
        {"risk_dollars": draw(st.sampled_from([50, 300, 2000]))} if sizing == "risk_dollars" else {"risk_percent": draw(st.sampled_from([0.1, 1.0]))})
    kind = draw(st.sampled_from(["at_time", "every", "on_move", "on_break"]))
    window = {"start": draw(st.sampled_from(["09:00", "09:20"])), "end": draw(st.sampled_from(["10:00", "11:00"]))}
    if kind == "at_time":
        entry = {"type": "at_time", "at": draw(st.sampled_from(["09:15", "09:30", "09:45", "10:10"]))}
    elif kind == "every":
        entry = {"type": "every", "minutes": draw(st.sampled_from([5, 10, 15, 30])), "window": window}
    elif kind == "on_move":
        entry = {"type": "on_move", "move": draw(st.sampled_from([{"points": 2}, {"ticks": 12}, {"points": 5}])),
                 "within_minutes": draw(st.sampled_from([5, 10, 15])), "window": window}
    else:
        entry = {"type": "on_break", "of": {"start": "09:00", "end": draw(st.sampled_from(["09:15", "09:30"]))},
                 "side": draw(st.sampled_from(["high", "low", "either"])), "watch": {"start": "09:30", "end": draw(st.sampled_from(["10:30", "11:30"]))}}
    sides = ["long", "short", "random", "alternate"] + (["follow", "fade"] if kind in ("on_move", "on_break") else [])
    acct = {"max_open_trades": draw(st.integers(1, 3)), "equity": 20000}
    if draw(st.booleans()):
        acct["daily_loss_limit"] = draw(st.sampled_from([50, 200, 600]))
    if draw(st.integers(0, 2)) == 0:
        acct["max_contracts"] = draw(st.integers(1, 8))
    if draw(st.integers(0, 2)) == 0:
        acct["max_trades_per_day"] = draw(st.integers(1, 4))
    adds = []
    if draw(st.integers(0, 2)) == 0:
        adds = [{"after": distance(draw), "when": draw(st.sampled_from(["favourable", "adverse"])), "contracts": draw(st.integers(1, 3))}
                for _ in range(draw(st.integers(1, 2)))]
        acct.pop("max_contracts", None)  # scaling in with max_contracts is refused by this build
    plan = T.FuturesBacktest.model_validate({
        "symbol": root, "bar_minutes": 5, "entry": entry, "direction": draw(st.sampled_from(sides)),
        "seed": draw(st.integers(0, 50)), "exits": ex, "size": size, "account": acct, "adds": adds,
        "costs": {"slippage_ticks": draw(st.integers(0, 2)), "slippage_ticks_target": draw(st.integers(0, 1)),
                  "commission_per_side": draw(st.sampled_from([None, 0.0, 1.5]))},
        "finer_bars": draw(st.booleans()), "roll": draw(st.sampled_from(["flat", "reopen"])) if carry else "flat"})
    finer = finer_of(frame, draw) if draw(st.booleans()) else None
    info = T.SeriesInfo(provider="synthetic", series_id="NQ.b", root=root, kind="built_continuous", res="5m", bar_seconds=300, synthetic=True)
    fi = T.SeriesInfo(provider="synthetic", series_id="NQ.b", root=root, kind="built_continuous", res="1m", bar_seconds=60, synthetic=True)
    return frame, info, spec, plan, ((finer, fi) if finer is not None else None)


SETTINGS = settings(max_examples=250, deadline=None, suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large])


@SETTINGS
@given(case())
def test_engine_and_reference_agree_on_random_bars_and_strategies(c):
    check(*c)


@SETTINGS
@given(case(carry=True))
def test_engine_and_reference_agree_when_positions_are_held_overnight_into_a_roll(c):
    check(*c)


def check(frame, info, spec, plan, finer):
    if engine.refusals(plan, info, spec):
        return
    for conv in ("conservative", "optimistic"):
        a = engine.simulate(frame, info, spec, plan, conv, finer)
        b = engine_ref.simulate(frame, info, spec, plan, conv, finer)
        cmp = engine.compare(a, b)
        assert cmp["agree"], (conv, cmp["differences"][:3])
        for t in a["trades"]:  # accounting identities, checked on every trade
            assert abs(t["pnl"] - (t["gross"] - t["commission"])) < 1e-6
            assert t["mae"] <= 0 <= t["mfe"] and len(t["marks"]) == t["bars"]
            assert abs(t["marks"][-1]["close"] - t["pnl"]) < 1e-9
            ins = [f for f in t["fills"] if f["reason"] in ("add",) or f is t["fills"][0]]
            assert sum(f["contracts"] for f in t["fills"] if f not in ins) == sum(f["contracts"] for f in ins) >= t["contracts"]
            for f in t["fills"]:
                assert abs(f["price"] / spec.tick_size - round(f["price"] / spec.tick_size)) < 1e-6
        assert a["entries_due"] == len(a["trades"]) + len(a["skipped"])
