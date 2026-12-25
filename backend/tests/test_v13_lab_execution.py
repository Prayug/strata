"""The lab's execution rules on hand-built (synthetic) bars whose answers are worked out by hand: fills, stops, targets,
same-bar collisions, trailing stops, costs, shortened sessions, missing bars, and look-ahead."""
from __future__ import annotations

import numpy as np
import pytest

from strata.lab import data as D
from strata.lab import protocol as P
from strata.lab import strategy as St

C_SPY = P.COST_BP["SPY"]
STOP = P.STOP_EXTRA_BP


def flat(S: int = 3, price: float = 100.0) -> np.ndarray:
    b = np.full((5, S, D.MINUTES), price)
    b[4] = 1000.0
    return b


def days(S: int, start: str = "2017-01-03") -> list[str]:
    return [str(d) for d in np.busday_offset(np.datetime64(start), np.arange(S), roll="forward")]


def bar(b, s, m, o, h, lo, c):
    b[0, s, m], b[1, s, m], b[2, s, m], b[3, s, m] = o, h, lo, c


def whole(b):
    """The same bars with every open and close inside its high and low: a test sets the one price it is about, and version 15 leaves out a bar that opens or closes outside its range."""
    b = b.copy()
    b[1], b[2] = np.fmax(b[1], np.fmax(b[0], b[3])), np.fmin(b[2], np.fmin(b[0], b[3]))
    return b


def one(spec: dict, b: np.ndarray, n_minutes=None, s: int = 1, use_numba: bool = True):
    data = D.from_arrays(days(b.shape[1]), {"SPY": whole(b)}, n_minutes=n_minutes)
    spec = St.normalise(spec)
    r = St.run(spec, data, np.ones(len(data), bool), use_numba=use_numba)
    ex = r["ex"]
    return {"entry": ex["entry_px"][s], "exit": ex["exit_px"][:, s], "reason": [St.REASONS[k] for k in ex["reason"][:, s]], "exit_min": ex["exit_min"][:, s],
            "net": r["net"][1.0][s], "net2": r["net"][2.0][s], "opt": r["net_optimistic"][s], "r": r}


def spec(**kw) -> dict:
    s = {"symbol": "SPY", "entry": {"type": "time", "at": "10:00"}, "direction": "long", "exit": {"at": "11:00"}}
    for k, v in kw.items():
        s[k] = v
    return s


@pytest.mark.parametrize("use_numba", [True, False])
def test_time_entry_fills_at_the_open_of_the_entry_minute_and_exits_at_the_open_of_the_exit_minute(use_numba):
    b = flat()
    b[0, 1, 30] = 100.0
    b[0, 1, 90] = 101.0
    o = one(spec(), b, use_numba=use_numba)
    assert o["entry"] == 100.0 and o["exit"][0] == 101.0 and o["reason"][0] == "time" and o["exit_min"][0] == 90
    assert o["net"] == pytest.approx(100.0 - C_SPY - C_SPY * 1.01)  # 98.995 bp
    assert o["net2"] == pytest.approx(100.0 - 2 * C_SPY - 2 * C_SPY * 1.01)


@pytest.mark.parametrize("use_numba", [True, False])
def test_stop_fills_at_the_stop_price_and_pays_the_stop_surcharge(use_numba):
    b = flat()
    bar(b, 1, 40, 99.5, 99.6, 98.5, 99.0)
    o = one(spec(exit={"at": "11:00", "stop": {"kind": "pct", "value": 1.0}}), b, use_numba=use_numba)
    assert o["exit"][0] == pytest.approx(99.0) and o["reason"][0] == "stop" and o["exit_min"][0] == 40
    assert o["net"] == pytest.approx(-100.0 - C_SPY - C_SPY * 0.99 - STOP * 0.99)


def test_a_bar_that_opens_beyond_the_stop_fills_at_its_open():
    b = flat()
    bar(b, 1, 40, 98.0, 98.2, 97.5, 98.0)
    o = one(spec(exit={"at": "11:00", "stop": {"kind": "pct", "value": 1.0}}), b)
    assert o["exit"][0] == 98.0 and o["reason"][0] == "stop"


def test_target_is_a_limit_at_the_target_price_or_the_open_beyond_it():
    b = flat()
    bar(b, 1, 50, 100.2, 101.5, 100.1, 101.2)
    o = one(spec(exit={"at": "11:00", "target": {"kind": "pct", "value": 1.0}}), b)
    assert o["exit"][0] == pytest.approx(101.0) and o["reason"][0] == "target"
    assert o["net"] == pytest.approx(100.0 - C_SPY - C_SPY * 1.01)  # no surcharge on a target
    b = flat()
    bar(b, 1, 50, 102.0, 102.5, 101.8, 102.0)
    assert one(spec(exit={"at": "11:00", "target": {"kind": "pct", "value": 1.0}}), b)["exit"][0] == 102.0


def test_stop_and_target_in_one_bar_is_stopped_with_the_target_as_the_optimistic_bound():
    b = flat()
    bar(b, 1, 40, 100.0, 101.5, 98.5, 100.0)
    o = one(spec(exit={"at": "11:00", "stop": {"kind": "pct", "value": 1.0}, "target": {"kind": "pct", "value": 1.0}}), b)
    assert o["reason"] == ["stop", "target"]
    assert o["exit"][0] == pytest.approx(99.0) and o["exit"][1] == pytest.approx(101.0)
    assert o["opt"] == pytest.approx(100.0 - C_SPY - C_SPY * 1.01)


def test_short_trades_mirror_long_ones():
    b = flat()
    bar(b, 1, 40, 100.5, 101.5, 100.4, 101.0)
    o = one(spec(direction="short", exit={"at": "11:00", "stop": {"kind": "pct", "value": 1.0}}), b)
    assert o["exit"][0] == pytest.approx(101.0) and o["reason"][0] == "stop"
    assert o["net"] == pytest.approx(-100.0 - C_SPY - C_SPY * 1.01 - STOP * 1.01)


def test_trailing_stop_follows_the_best_price_of_closed_bars():
    b = flat()
    bar(b, 1, 31, 100.0, 103.0, 100.5, 102.8)  # best becomes 103 after this bar closes
    bar(b, 1, 32, 102.5, 102.6, 101.5, 101.8)  # trail 1% of the fill = 1.00 -> level 102.0, touched by the low
    o = one(spec(exit={"at": "11:00", "trail": {"kind": "pct", "value": 1.0}}), b)
    assert o["reason"][0] == "stop" and o["exit"][0] == pytest.approx(102.0) and o["exit_min"][0] == 32


def test_opening_range_multiple_stop_uses_the_range_of_the_first_n_bars():
    b = flat()
    b[1, 1, 5], b[2, 1, 6] = 101.0, 99.0  # range 2.00 over the first 30 bars
    bar(b, 1, 45, 99.5, 99.6, 98.9, 99.2)  # half the range below the fill (100 - 1.00 = 99.0) is touched
    o = one(spec(exit={"at": "11:00", "stop": {"kind": "or", "value": 0.5, "minutes": 30}}), b)
    assert o["reason"][0] == "stop" and o["exit"][0] == pytest.approx(99.0)


def test_shortened_session_ends_at_its_last_bar_close():
    b = flat()
    b[3, 1, 209] = 100.5  # 12:59 bar closes at 13:00
    nm = [390, 210, 390]
    o = one(spec(exit={"at": "eod"}), b, n_minutes=nm)
    assert o["reason"][0] == "eod" and o["exit_min"][0] == 209 and o["exit"][0] == 100.5
    o = one(spec(exit={"at": "15:00"}), b, n_minutes=nm)  # a time exit after the early close is the close of the last bar
    assert o["reason"][0] == "eod" and o["exit"][0] == 100.5
    data = D.from_arrays(days(3), {"SPY": b}, n_minutes=nm)
    assert np.isnan(data.symbols["SPY"].close[1, 210:]).all() and data.shortened.tolist() == [False, True, False]


def test_a_missing_entry_bar_fills_at_the_next_bar_that_exists():
    b = flat()
    b[:4, 1, 30] = np.nan
    b[0, 1, 31] = 100.3
    o = one(spec(), b)
    assert o["entry"] == 100.3


def test_gap_signal_direction_and_costs_for_iwm():
    b = flat(3)
    b[:4, 0] = 100.0
    b[:4, 1] = 99.0  # session 1 opens 100 bp below the previous close: fade -> long
    b[0, 1, 90] = 99.99
    data = D.from_arrays(days(3), {"IWM": whole(b)})
    s = St.normalise({"symbol": "IWM", "entry": {"type": "time", "at": "10:00"}, "direction": "fade", "signal": "gap", "exit": {"at": "11:00"}})
    r = St.run(s, data, np.ones(3, bool))
    assert r["ex"]["direction"][1] == 1
    c = P.COST_BP["IWM"]
    assert r["net"][1.0][1] == pytest.approx((99.99 / 99.0 - 1) * 1e4 - c - c * 99.99 / 99.0)


def test_a_feature_used_before_it_is_known_is_refused():
    with pytest.raises(St.SpecError, match="look-ahead"):
        St.normalise(spec(entry={"type": "time", "at": "09:45"}, filters=[{"feature": "first_n_bp", "minutes": 30, "min": 10}]))
    with pytest.raises(St.SpecError):
        St.normalise(spec(entry={"type": "time", "at": "09:30"}))
    with pytest.raises(St.SpecError, match="after the entry"):
        St.normalise(spec(exit={"at": "09:45"}))


def _random_walk(S: int, seed: int) -> np.ndarray:
    """Synthetic random-walk minute bars (not market data)."""
    rng = np.random.default_rng(seed)
    r = rng.normal(0, 0.0008, (S, D.MINUTES))
    c = 100 * np.exp(np.cumsum(r, axis=1) + np.cumsum(rng.normal(0, 0.01, S))[:, None])
    o = np.concatenate([c[:, :1] * np.exp(rng.normal(0, 0.003, (S, 1))), c[:, :-1]], axis=1)
    hi = np.maximum(o, c) * (1 + rng.uniform(0, 0.0006, (S, D.MINUTES)))
    lo = np.minimum(o, c) * (1 - rng.uniform(0, 0.0006, (S, D.MINUTES)))
    return np.stack([o, hi, lo, c, rng.integers(100, 5000, (S, D.MINUTES)).astype(float)])


LOOKAHEAD_SPECS = [
    {"symbol": "SPY", "entry": {"type": "or_break", "minutes": 15}, "direction": "follow", "exit": {"at": "eod", "stop": {"kind": "or", "value": 1.0, "minutes": 15}}},
    {"symbol": "SPY", "entry": {"type": "vwap_dev", "bp": 15, "from": "10:00"}, "direction": "fade", "exit": {"at": "15:00", "target": {"kind": "pct", "value": 0.3}}},
    {"symbol": "SPY", "entry": {"type": "prev_day_break", "side": "both"}, "direction": "follow", "exit": {"at": "eod", "trail": {"kind": "atr", "value": 0.5, "days": 5}}},
    {"symbol": "SPY", "entry": {"type": "time", "at": "10:30"}, "direction": "follow", "signal": "first_n", "signal_minutes": 60,
     "filters": [{"feature": "gap_bp", "min": -100}, {"feature": "rv", "days": 5, "max": 80}, {"feature": "rel_strength_bp", "minutes": 30, "min": -1000}], "exit": {"at": "eod"}},
]


@pytest.mark.parametrize("sp", LOOKAHEAD_SPECS)
def test_changing_bars_after_the_decision_never_changes_an_entry_or_a_fill_decided_before_them(sp):
    S = 60
    b, q = _random_walk(S, 1), _random_walk(S, 2)
    d0 = D.from_arrays(days(S), {"SPY": b, "QQQ": q})
    s = St.normalise(sp)
    r0 = St.run(s, d0, np.ones(S, bool))
    ent, xm, why = r0["ex"]["entry_min"], r0["ex"]["exit_min"][0], r0["ex"]["reason"][0]
    assert (ent >= 0).sum() > 5
    rng = np.random.default_rng(9)
    entered = np.flatnonzero(ent >= 0)
    for i in rng.choice(entered, size=min(12, entered.size), replace=False):
        e = int(ent[i])
        b2, q2 = b.copy(), q.copy()  # noise in every bar after the fill bar, in this session only, of both symbols
        for arr in (b2, q2):
            arr[:, i, e + 1:] *= np.exp(rng.normal(0, 0.01, (1, D.MINUTES - e - 1)))
        r1 = St.run(s, D.from_arrays(days(S), {"SPY": b2, "QQQ": q2}), np.ones(S, bool))
        upto = slice(0, i + 1)  # this session and every earlier one: later sessions may legitimately read this one
        assert np.array_equal(r1["ex"]["entry_min"][upto], ent[upto])
        assert np.array_equal(r1["ex"]["direction"][upto], r0["ex"]["direction"][upto])
        assert np.allclose(r1["ex"]["entry_px"][upto], r0["ex"]["entry_px"][upto], equal_nan=True)
        # the exit, decided on bars up to its minute, does not change when only bars after that minute change
        if why[i] != 4:  # an end-of-day exit is the last close, which is not after itself
            b3 = b.copy()
            b3[:, i, xm[i] + 1:] *= 1.05
            r3 = St.run(s, D.from_arrays(days(S), {"SPY": b3, "QQQ": q}), np.ones(S, bool))
            assert r3["ex"]["exit_px"][0][i] == pytest.approx(r0["ex"]["exit_px"][0][i])
            assert r3["ex"]["exit_min"][0][i] == xm[i]


def test_grid_of_a_thousand_configurations_runs_in_seconds_on_synthetic_bars():
    import time
    S = 400
    d0 = D.from_arrays(days(S), {"SPY": _random_walk(S, 3)})
    base = LOOKAHEAD_SPECS[0]
    specs = St.expand(base, {"entry.minutes": [5, 10, 15, 30, 60], "exit.stop.value": [0.25, 0.5, 1.0, 2.0], "direction": ["follow", "fade"]})
    St.run(St.normalise(specs[0]), d0, np.ones(S, bool))
    t = time.perf_counter()
    for sp in specs:
        St.run(St.normalise(sp), d0, np.ones(S, bool))
    assert (time.perf_counter() - t) / len(specs) < 0.05


@pytest.mark.parametrize("sp", LOOKAHEAD_SPECS + [{"symbol": "SPY", "entry": {"type": "or_break", "minutes": 5}, "direction": "fade",
                                                   "exit": {"at": "12:00", "stop": {"kind": "pct", "value": 0.1}, "target": {"kind": "pct", "value": 0.1}, "trail": {"kind": "pct", "value": 0.05}}}])
def test_the_compiled_kernel_and_the_python_kernel_agree(sp):
    S = 80
    d0 = D.from_arrays(days(S), {"SPY": _random_walk(S, 4), "QQQ": _random_walk(S, 5)})
    s = St.normalise(sp)
    a, b = St.run(s, d0, np.ones(S, bool), use_numba=True), St.run(s, d0, np.ones(S, bool), use_numba=False)
    for k in ("entry_px", "exit_px", "exit_min", "reason"):
        assert np.array_equal(np.nan_to_num(a["ex"][k], nan=-1), np.nan_to_num(b["ex"][k], nan=-1)), k
    assert np.isfinite(a["net"][1.0]).sum() > 5


@pytest.mark.parametrize("use_numba", [True, False])
def test_a_fill_delayed_by_missing_bars_records_the_minute_actually_filled(use_numba):
    """2020-03-16 on the real history: a 09:30 print, then a halt until 09:45. A 09:31 entry fills at 09:45; the trade's entry
    minute (used by the drift baseline and the placebo) must be 15, not the 1 the signal asked for."""
    b = flat()
    b[:, 1, 1:15] = np.nan
    b[0, 1, 15] = 99.0
    b[3, 1, 389] = 99.99
    o = one(spec(entry={"type": "time", "at": "09:31"}, exit={"at": "eod"}), b, use_numba=use_numba)
    ex = o["r"]["ex"]
    assert ex["entry_min"][1] == 15 and ex["signal_min"][1] == 1 and o["entry"] == 99.0
    assert ex["entry_min"][0] == 1 and ex["entry_min"][2] == 1  # sessions with every bar: fill minute = signal minute


@pytest.mark.parametrize("use_numba", [True, False])
def test_an_or_edge_stop_sits_at_the_range_low_for_a_long_and_the_range_high_for_a_short(use_numba):
    b = flat()
    for m in range(15):  # opening range 99..101
        bar(b, 1, m, 100.0, 101.0, 99.0, 100.0)
    bar(b, 1, 20, 100.5, 101.6, 100.4, 101.5)  # closes above the range: fill at the open of minute 21
    b[0, 1, 21] = 101.6
    bar(b, 1, 30, 100.0, 100.1, 98.9, 99.2)  # trades through the range low
    sp = {"symbol": "SPY", "entry": {"type": "or_break", "minutes": 15, "side": "up"}, "direction": "long", "exit": {"at": "eod", "stop": {"kind": "or_edge", "minutes": 15}}}
    o = one(sp, b, use_numba=use_numba)
    assert o["entry"] == 101.6 and o["exit"][0] == 99.0 and o["reason"][0] == "stop" and o["exit_min"][0] == 30
    # the same break faded: short at 101.6, the stop is the range HIGH (101), already through at the fill: out at the fill bar's open
    o = one({**sp, "direction": "fade"}, b, use_numba=use_numba)
    assert o["entry"] == 101.6 and o["exit"][0] == 101.6 and o["reason"][0] == "stop" and o["exit_min"][0] == 21


def test_an_or_edge_stop_is_a_stop_only_and_is_not_known_before_its_range_is_complete():
    with pytest.raises(St.SpecError, match="stop level"):
        St.normalise(spec(exit={"at": "eod", "target": {"kind": "or_edge", "minutes": 15}}))
    with pytest.raises(St.SpecError, match="look-ahead"):
        St.normalise(spec(entry={"type": "time", "at": "09:40"}, exit={"at": "eod", "stop": {"kind": "or_edge", "minutes": 15}}))
    assert St.normalise(spec(entry={"type": "time", "at": "09:45"}, exit={"at": "eod", "stop": {"kind": "or_edge", "minutes": 15}}))["exit"]["stop"] == {"kind": "or_edge", "minutes": 15}
