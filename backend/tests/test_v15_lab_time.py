"""Nothing in the lab may use a figure before the minute it is known, whatever the spec says or a custom signal does.

An independent check of merged V14 found that a 09:35 rule with a signal length of 0 minutes read the session's last bar (close[:, -1]) and won 40 of 40
synthetic trades; that a filter could be known hours after a custom entry; that a custom signal reading that day's daily record passed the look-ahead check; and
that a grid did not check custom signals at all. Every defect has a test that fails on that code and a clean rule beside it that must keep passing.
All bars here are SYNTHETIC."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from strata.lab import data as D
from strata.lab import protocol as P
from strata.lab import strategy as St
from strata.lab.registry import Registry, spec_hash

M = D.MINUTES


def days(S: int, start: str = "2017-01-03") -> list[str]:
    return [str(d) for d in np.busday_offset(np.datetime64(start), np.arange(S), roll="forward")]


def walk(S: int, seed: int, vol: float = 0.0008) -> np.ndarray:
    r = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(r.normal(0, vol, (S, M)), axis=1) + np.cumsum(r.normal(0, 0.01, S))[:, None])
    o = np.concatenate([c[:, :1] * np.exp(r.normal(0, 0.003, (S, 1))), c[:, :-1]], axis=1)
    return np.stack([o, np.maximum(o, c) * 1.0003, np.minimum(o, c) * 0.9997, c, r.integers(100, 5000, (S, M)).astype(float)])


def ups_and_downs(S: int = 40) -> np.ndarray:
    """Every other session rises 1% from minute 5 to the close, the others fall 1%. Nothing before minute 5 tells which."""
    b = np.full((5, S, M), 100.0)
    b[4] = 1000.0
    for s in range(S):
        b[3, s, 5:] = 100 * (1 + (1 if s % 2 == 0 else -1) * np.linspace(0, 0.01, M - 5))
        b[0, s, 6:] = b[3, s, 5:-1]
        b[1, s], b[2, s] = np.maximum(b[0, s], b[3, s]), np.minimum(b[0, s], b[3, s])
    return b


BASE = {"symbol": "SPY", "entry": {"type": "time", "at": "09:35"}, "direction": "long", "exit": {"at": "eod"}}


def custom(name: str, **kw) -> dict:
    return {**BASE, "entry": {"type": "custom", "name": name, **({"params": kw.pop("params")} if "params" in kw else {})}, **kw}


@pytest.fixture(scope="module")
def coin():
    b = ups_and_downs()
    return D.from_arrays(days(40), {"SPY": b, "QQQ": b * 3})


@pytest.fixture(scope="module")
def market():
    S = 120
    div = np.zeros(S)
    div[[30, 77]] = 0.5
    nm = np.full(S, M)
    nm[[25, 90]] = 210
    return D.from_arrays(days(S), {"SPY": walk(S, 3), "QQQ": walk(S, 4)}, n_minutes=nm, vix_prev=15 + 5 * np.random.default_rng(1).random(S), dividends={"SPY": div})


def run(sp: dict, data) -> np.ndarray:
    return St.run(St.normalise(sp), data, np.ones(len(data), bool))["net"][1.0]


# ----------------------------------------------------------------------------- lengths and times
nan, inf = float("nan"), float("inf")
T, OR = {"type": "time", "at": "10:30"}, {"type": "or_break", "minutes": 30}
LENGTHS = (0, -5, 7.5, True, nan, inf, "x", "7.5", None, [30], 390, 400, 10 ** 400)
BAD = [("signal_minutes", {"entry": T, "direction": "follow", "signal": s, "signal_minutes": v}) for v in LENGTHS for s in ("first_n", "rel_strength")]
BAD += [(f"filter {f} minutes", {"entry": OR, "direction": "follow", "filters": [{"feature": f, "minutes": v, "min": 0}]}) for v in LENGTHS for f in ("first_n_bp", "rel_strength_bp", "or_width_bp")]
BAD += [("filter rv days", {"entry": T, "filters": [{"feature": "rv", "days": v, "max": 50}]}) for v in (0, -5, 1, 7.5, True, nan, inf, "x", None, 10 ** 6)]
BAD += [(f"filter {k}", {"entry": T, "filters": [{"feature": "gap_bp", k: v}]}) for v in (nan, inf, -inf, True, None, "5", [1]) for k in ("min", "max")]
BAD += [("filter min above max", {"entry": T, "filters": [{"feature": "gap_bp", "min": 5, "max": -5}]})]
BAD += [("entry.minutes", {"entry": {"type": "or_break", "minutes": v}, "direction": "follow"}) for v in (*LENGTHS, 389)]
TIMES = ("9:75", "25:00", "09:3x", "10:5", "10:00:00", "", "noon", "+9:45", "08:00", "16:01", -3, True, 30.5, nan, inf, 391, None, [30])
BAD += [("entry.at", {"entry": {"type": "time", "at": v}}) for v in (*TIMES, 0, "09:30", "16:00", 390)]
BAD += [(f"entry.{k}", {"entry": {**OR, k: v}, "direction": "follow"}) for k in ("from", "until") for v in TIMES]
BAD += [("entry window", {"entry": {**OR, "from": "12:00", "until": "11:00"}, "direction": "follow"})]
BAD += [("exit.at", {"entry": T, "exit": {"at": v}}) for v in (*TIMES[:-2], "09:30", 0, 500, [30])]
BAD += [("vwap bp", {"entry": {"type": "vwap_dev", "bp": v}, "direction": "fade"}) for v in (nan, inf, -30, True, 0, None, "x")]
BAD += [(f"exit.{k}", {"entry": T, "exit": {"at": "eod", k: v}}) for k in ("stop", "target", "trail") for v in (
    *({"kind": "pct", "value": x} for x in (inf, nan, True, 0, -1, None, "x")), *({"kind": "or", "value": 1, "minutes": x} for x in LENGTHS), *({"kind": "atr", "value": 1, "days": x} for x in (0, -1, 2.5, True, nan, None, 10 ** 6)), "0.5%")]
BAD += [("exit.stop or_edge", {"entry": T, "exit": {"at": "eod", "stop": {"kind": "or_edge", "minutes": x}}}) for x in LENGTHS]
BAD += [("shape", x) for x in ({"entry": T, "filters": 5}, {"entry": T, "filters": {"feature": "gap_bp", "min": 0}}, {"entry": "10:00"}, {"entry": T, "exit": "eod"}, {"entry": T, "filters": ["gap_bp"]})]


@pytest.mark.parametrize("what", sorted({w for w, _ in BAD}))
def test_a_malformed_length_time_or_number_is_a_spec_error_never_a_number_and_never_a_crash(what):
    for w, change in BAD:
        if w == what:
            with pytest.raises(St.SpecError):
                pytest.fail(f"accepted {w}: {change} as {St.normalise({**BASE, **change})}")


def test_a_malformed_combination_is_an_invalid_row_and_the_grid_goes_on(coin, tmp_path):
    base = {**BASE, "direction": "follow", "signal": "first_n", "signal_minutes": 5}
    rows = St.evaluate_grid(base, {"signal_minutes": [0, 5, nan, 7.5, "x", True]}, coin, registry=Registry(tmp_path), team="t", family="f")["rows"]
    assert [r["status"] for r in rows] == ["invalid", "ok", "invalid", "invalid", "invalid", "invalid"]


def test_the_ways_a_time_or_length_may_be_written_mean_the_same_minute():
    assert St.clock("9:45") == St.clock("09:45") == St.clock(15) == St.clock(np.int64(15)) == St.clock(" 09:45 ") == 15 and St.clock("16:00") == 390
    want = spec_hash(St.normalise({**BASE, "entry": {"type": "or_break", "minutes": 30, "from": "10:00", "until": "15:30"}, "direction": "follow"}))
    for m in (30, 30.0, "30", np.int64(30)):
        assert spec_hash(St.normalise({**BASE, "entry": {"type": "or_break", "minutes": m, "from": 30, "until": 360}, "direction": "follow"})) == want


def test_a_feature_asked_for_directly_refuses_a_length_before_it_indexes_anything(coin):
    for n in (0, -1, 7.5, True, nan):
        for f in ("first_n_bp", "or_width_bp", "rel_strength_bp"):
            with pytest.raises(St.SpecError):
                St.feature(coin, "SPY", {"feature": f, "minutes": n, "other": "QQQ"})
        with pytest.raises(St.SpecError):
            St.opening_range(coin, "SPY", n)
        with pytest.raises(St.SpecError):
            St.atr(coin, "SPY", n)
        with pytest.raises(St.SpecError):
            St.feature(coin, "SPY", {"feature": "rv", "days": n})


def test_the_zero_minute_signal_and_filter_that_won_every_trade_are_refused(coin, tmp_path):
    reg = Registry(tmp_path)
    for change in ({"direction": "follow", "signal": "first_n", "signal_minutes": 0}, {"filters": [{"feature": "first_n_bp", "minutes": 0, "min": 0}]}):
        with pytest.raises(St.SpecError):
            St.evaluate({**BASE, **change}, coin, registry=reg, team="t", family="f")
    # the honest versions, on the same sessions: five flat minutes say nothing, so there is no direction and no edge
    assert np.isfinite(run({**BASE, "direction": "follow", "signal": "first_n", "signal_minutes": 5}, coin)).sum() == 0
    assert np.nanmean(run(BASE, coin) > 0) == 0.5


# ----------------------------------------------------------------------------- known by the minute of THIS decision, on every path
@St.register_signal("v15_at")
def _at(d, sym, p):
    return np.full(len(d), p["minute"]), np.ones(len(d), int)


def at(minute: int, **kw) -> dict:
    return custom("v15_at", params={"minute": minute}, **kw)


def test_a_filter_known_after_a_custom_entry_selects_nothing_and_one_known_by_then_selects_as_a_clock_entry_does(coin, market):
    long = {"filters": [{"feature": "first_n_bp", "minutes": 200, "min": 0}]}
    assert np.isfinite(run(at(5, **long), coin)).sum() == 0  # it selected the 20 winners
    assert np.isfinite(run(at(199, **long), coin)).sum() == 0
    got, clocked = run(at(205, **long), market), run({**BASE, "entry": {"type": "time", "at": 205}, **long}, market)
    assert np.isfinite(got).sum() > 20 and np.array_equal(got, clocked, equal_nan=True)
    with pytest.raises(St.SpecError):
        St.normalise(at(5, filters=[{"feature": "first_n_bp", "minutes": 390, "min": 0}]))


@pytest.mark.parametrize("part", [{"stop": {"kind": "or_edge", "minutes": 60}}, {"stop": {"kind": "or", "value": 1, "minutes": 60}}, {"target": {"kind": "or", "value": 1, "minutes": 60}}, {"trail": {"kind": "or", "value": 1, "minutes": 60}}])
def test_an_exit_on_a_range_that_is_not_complete_at_the_entry_makes_no_trade_on_any_path(market, part):
    s = St.normalise(at(5, exit={"at": "eod", **part}))
    assert np.isfinite(St.run(s, market, np.ones(len(market), bool))["net"][1.0]).sum() == 0
    ex = St.execute(s, market, np.full(len(market), 5), np.ones(len(market), int))  # execution asked directly
    assert (ex["entry_min"] < 0).all()
    got, clocked = run(at(60, exit={"at": "eod", **part}), market), run({**BASE, "entry": {"type": "time", "at": 60}, "exit": {"at": "eod", **part}}, market)
    assert np.isfinite(got).sum() > 100 and np.array_equal(got, clocked, equal_nan=True)


def test_the_open_and_gap_of_a_session_that_starts_late_are_known_only_after_its_first_bar():
    b = walk(30, 7)
    b[:, 10, :40] = np.nan  # session 10 starts at 10:10: its first price is no opening price, and it has no gap at any minute
    b[:, 20, :3] = np.nan  # session 20 at 09:33, within the tolerance: known once that bar has closed
    d = D.from_arrays(days(30), {"SPY": b})
    gap = {"filters": [{"feature": "gap_bp", "min": -1e6}]}
    assert St.available_from({"feature": "gap_bp"}, d, "SPY")[[9, 10, 20]].tolist() == [1, St.NEVER, 4]
    assert np.isnan(run(at(3, **gap), d)[20]) and np.isfinite(run(at(4, **gap), d)[20])
    for sp in (at(5, **gap), {**BASE, "entry": {"type": "time", "at": 5}, "direction": "follow", "signal": "gap"}, {**BASE, "entry": {"type": "time", "at": 40}, **gap}):
        net = run(sp, d)
        assert np.isnan(net[10]) and np.isfinite(net[9]) and np.isfinite(net[11])
    assert np.isnan(run(at(60, **gap), d)[10]) and np.isfinite(run(at(60), d)[10])  # traded at 10:30 on a rule that asks for no gap
    ev = {**BASE, "entry": {"type": "vwap_dev", "bp": 0.01, "from": 1, "until": 389}, "direction": "follow", **gap}
    s = St.normalise(ev)
    assert St.run(s, d, np.ones(30, bool))["ex"]["signal_min"][10] == -1
    # neither is a return "over the first 45 minutes" of a session that has only five of them
    assert np.isnan(St.feature(d, "SPY", {"feature": "first_n_bp", "minutes": 45})[10]) and np.isfinite(St.feature(d, "SPY", {"feature": "first_n_bp", "minutes": 45})[9])


def test_the_other_symbol_of_a_relative_strength_must_have_its_bars_too():
    b, q = walk(30, 7), walk(30, 8)
    q[:, 10, :40] = np.nan
    q[:, 12, 29] = np.nan
    v = St.feature(D.from_arrays(days(30), {"SPY": b, "QQQ": q}), "SPY", {"feature": "rel_strength_bp", "minutes": 30, "other": "QQQ"})
    assert np.isnan(v[[10, 12]]).all() and np.isfinite(np.delete(v, [10, 12])).all()


def test_a_range_needs_most_of_its_bars_and_a_session_long_enough_for_it():
    b = walk(6, 9)
    b[:, 1, 1:29] = np.nan  # two bars of thirty
    b[:, 2, 3:9] = np.nan  # twenty-four of thirty: enough
    b[:, 3, 3:10] = np.nan  # twenty-three
    b[:, 4, :6] = np.nan  # starts at 09:36
    d = D.from_arrays(days(6), {"SPY": b}, n_minutes=[M, M, M, M, M, 210])
    hi, lo = St.opening_range(d, "SPY", 30)
    assert np.isfinite(hi).tolist() == [True, False, True, False, False, True]
    assert hi[2] == np.nanmax(b[1, 2, :30]) and lo[2] == np.nanmin(b[2, 2, :30])
    assert np.isnan(St.opening_range(d, "SPY", 211)[0][5]) and np.isfinite(St.opening_range(d, "SPY", 211)[0][0])


def test_in_a_shortened_session_nothing_longer_than_it_is_ever_known_and_nothing_is_entered_after_its_close(market):
    short = np.flatnonzero(market.n_minutes == 210)
    for sp in (at(205, filters=[{"feature": "or_width_bp", "minutes": 209, "min": 0}]), at(209, filters=[{"feature": "or_width_bp", "minutes": 210, "min": 0}]), at(300), at(210),
               {**BASE, "entry": {"type": "time", "at": "13:00"}}, {**BASE, "entry": {"type": "or_break", "minutes": 215, "from": 1, "until": 389}, "direction": "follow"}):
        assert np.isnan(run(sp, market)[short]).all(), sp
    assert np.isfinite(run(at(209, filters=[{"feature": "or_width_bp", "minutes": 209, "min": 0}]), market)[short]).all()


@pytest.mark.parametrize("out", [(np.full(40, 5.5), 1), (np.full(40, np.nan), 1), (np.full(40, 390), 1), (np.full(40, -2), 1), (np.full(39, 5), 1), (np.full(40, True), 1), (np.full(40, 5), 2), (np.full(40, 5), np.full(40, np.nan)), (np.full(40, inf), 1), 5])
def test_an_impossible_entry_minute_or_direction_from_a_custom_signal_is_refused(coin, out):
    St.register_signal("v15_odd")(lambda d, sym, p: out)
    with pytest.raises(St.SpecError):
        run(custom("v15_odd"), coin)


def test_direction_zero_is_no_trade(coin):
    St.register_signal("v15_flat")(lambda d, sym, p: (np.full(len(d), 5), np.arange(len(d)) % 2))
    assert np.isfinite(run(custom("v15_flat"), coin)).sum() == 20


# ----------------------------------------------------------------------------- built-in rules replayed as of their decisions
BUILT_IN = [
    {**BASE, "entry": T, "direction": "follow", "signal": "first_n", "signal_minutes": 60, "filters": [{"feature": "gap_bp", "min": -100}, {"feature": "rv", "days": 5, "max": 80}, {"feature": "rel_strength_bp", "minutes": 30, "min": -1000}]},
    {**BASE, "entry": {"type": "time", "at": "09:31"}, "direction": "fade", "signal": "gap", "filters": [{"feature": "vix_prev", "max": 18}, {"feature": "streak", "min": -3}]},
    {**BASE, "entry": {"type": "or_break", "minutes": 15}, "direction": "follow", "filters": [{"feature": "gap_bp", "min": 0}], "exit": {"at": "eod", "stop": {"kind": "or_edge", "minutes": 15}}},
    {**BASE, "entry": {"type": "vwap_dev", "bp": 15}, "direction": "fade", "filters": [{"feature": "or_width_bp", "minutes": 20, "min": 55}], "exit": {"at": "15:00", "target": {"kind": "or", "value": 1, "minutes": 45}}},
    {**BASE, "entry": {"type": "prev_day_break"}, "direction": "follow", "filters": [{"feature": "prev_return_bp", "min": -100}], "exit": {"at": "eod", "trail": {"kind": "atr", "value": 0.5, "days": 5}}},
]


@pytest.mark.parametrize("sp", BUILT_IN)
def test_no_later_bar_changes_what_a_built_in_rule_had_decided(market, sp):
    out = St.audit_spec(St.normalise(sp), market, sample=30, grouped=True)
    assert out["passed"] and out["with_entry"] > 20 and out["without_entry"] > 5, out


def test_no_later_bar_changes_a_decision_of_any_spec_of_the_compatibility_set():
    """Every entry type, every signal, every filter and every kind of exit, all sessions replayed with what followed the decision changed or gone."""
    d = _data(D, 150)
    for x in SPECS:
        out = St.audit_spec(St.normalise(x["spec"]), d, sample=6, grouped=True)
        assert out["passed"] and out["sessions_checked"] == 150, (x["spec"], out)


def test_the_audit_catches_a_built_in_rule_once_its_timing_guard_is_taken_away(coin, monkeypatch):
    s = St.normalise(at(5, filters=[{"feature": "first_n_bp", "minutes": 200, "min": 0}]))
    assert St.audit_spec(s, coin)["passed"]
    monkeypatch.setattr(St, "available_from", lambda f, data, sym: np.zeros(len(data), int))  # the evaluator as it was
    out = St.audit_spec(s, coin)
    assert not out["passed"] and out["changed_after_noise"]
    chk = St.check_custom(s, coin, *St.decide(s, coin))
    assert not chk["passed"] and "not known at the entry" in chk["reason"]


# ----------------------------------------------------------------------------- custom signals
def _q(d, sym):
    return d.symbols[sym]


def _last_true_close(d, sym):
    c = _q(d, sym).close
    return c[np.arange(len(d)), np.maximum(_q(d, sym).last_bar, 0)]


_kept: dict = {}


def _by_fingerprint(d, sym, p):  # a leak that keeps its answers by data fingerprint
    if d.fingerprint not in _kept:
        _kept[d.fingerprint] = np.where(_last_true_close(d, sym) > _q(d, sym).close[:, 4], 1, -1)
    return np.full(len(d), 5), _kept[d.fingerprint]


def _full_sample(d, sym, p):  # compares today's first half hour with the average of the WHOLE history, later sessions included
    r = _q(d, sym).close[:, 29] / _q(d, sym).open[:, 0] - 1
    return np.where(r > np.nanmean(r), 30, -1), np.ones(len(d), int)


FIVE = lambda d: np.full(len(d), 5)
SIGN = lambda up: np.where(up, 1, -1)
LEAKS = {
    "own_daily_close": lambda d, s, p: (FIVE(d), SIGN(_q(d, s).daily[3] > _q(d, s).daily[0])),
    "own_daily_high": lambda d, s, p: (np.where(_q(d, s).daily[1] > _q(d, s).close[:, 4] * 1.005, 5, -1), np.ones(len(d), int)),
    "last_minute": lambda d, s, p: (FIVE(d), SIGN(_last_true_close(d, s) > _q(d, s).close[:, 4])),
    "skips_the_losers": lambda d, s, p: (np.where(_last_true_close(d, s) > _q(d, s).close[:, 4], 5, -1), np.ones(len(d), int)),
    "the_bar_it_fills_at": lambda d, s, p: (np.full(len(d), 30), SIGN(_q(d, s).close[:, 30] > _q(d, s).open[:, 30])),
    "whole_day_volume": lambda d, s, p: (np.where(np.nansum(_q(d, s).volume, axis=1) > 990_000, 5, -1), np.ones(len(d), int)),
    "last_bar_of_the_day": lambda d, s, p: (np.where(_q(d, s).last_bar == d.n_minutes - 1, 5, -1), np.ones(len(d), int)),
    "tomorrow_s_previous_close": lambda d, s, p: (FIVE(d), SIGN(np.append(_q(d, s).prev_close_adj[1:], np.nan) > _q(d, s).close[:, 4])),
    "tomorrow_s_open": lambda d, s, p: (FIVE(d), SIGN(np.append(_q(d, s).open[1:, 0], np.nan) > _q(d, s).close[:, 4])),
    "today_s_vix_close": lambda d, s, p: (np.where(np.append(d.vix_prev[1:], np.nan) > 17, 5, -1), np.ones(len(d), int)),
    "a_later_dividend": lambda d, s, p: (np.where(np.append(_q(d, s).dividend[1:], 0) > 0, 5, 6), np.ones(len(d), int)),
    "the_other_symbol_later": lambda d, s, p: (FIVE(d), SIGN(_last_true_close(d, "QQQ") > _q(d, "QQQ").close[:, 4])),
    "whole_history_average": _full_sample,
    "own_day_through_the_lab_s_features": lambda d, s, p: (FIVE(d), SIGN(np.nan_to_num(St.daily_from_minutes(d, s)["close"]) > _q(d, s).close[:, 4])),
    "answers_kept_by_fingerprint": _by_fingerprint,
}


def _clean_yesterday(d, sym, p):  # yesterday's daily bar: closed in the upper half of its range
    dy = _q(d, sym).daily
    up = (dy[3] - dy[2]) > 0.5 * (dy[1] - dy[2])
    return np.where(np.append(False, up[:-1]), 10, -1), np.ones(len(d), int)


def _clean_volume_curve(d, sym, p):  # today's first 30 minutes against the average whole-day volume of the 20 sessions before
    v = np.nan_to_num(_q(d, sym).volume)
    c = np.concatenate([[0], np.cumsum(v.sum(axis=1))])
    i = np.arange(len(d))
    with np.errstate(all="ignore"):
        usual = np.where(i >= 20, (c[i] - c[np.maximum(i - 20, 0)]) / 20, np.nan)
        return np.where(v[:, :30].sum(axis=1) / usual > 30 / 390, 30, -1), np.ones(len(d), int)


def _clean_first_break(d, sym, p):  # the first close above the high of the first 20 minutes, today, before 15:00
    b = _q(d, sym)
    hit = b.close > np.nanmax(b.high[:, :20], axis=1)[:, None]
    hit[:, :20] = False
    hit[:, 330:] = False
    first = np.argmax(hit, axis=1)
    return np.where(hit.any(axis=1), first + 1, -1), np.ones(len(d), int)


def _clean_expanding(d, sym, p):  # today's first half hour against the average of every EARLIER one
    r = np.nan_to_num(_q(d, sym).close[:, 29] / _q(d, sym).open[:, 0] - 1)
    before = np.concatenate([[0.0], np.cumsum(r)[:-1]]) / np.maximum(np.arange(len(d)), 1)
    return np.where(r > before, 30, -1), SIGN(r > 0)


def _clean_gap_vix(d, sym, p):  # today's gap and yesterday's VIX, both known at 09:31
    b = _q(d, sym)
    g = b.open[:, 0] / b.prev_close_adj - 1
    return np.where(np.isfinite(g) & (d.vix_prev < 19), 1, -1), SIGN(g < 0)


CLEAN = {"yesterday_s_daily_bar": _clean_yesterday, "trailing_volume_curve": _clean_volume_curve, "first_break": _clean_first_break, "expanding_average": _clean_expanding, "gap_and_vix": _clean_gap_vix,
         "every_monday": lambda d, s, p: (np.where((d.dates.astype("datetime64[D]").astype(int) + 3) % 7 == 0, 30, -1), np.ones(len(d), int))}
for _n, _f in {**LEAKS, **CLEAN}.items():
    St.register_signal(f"v15_{_n}")(_f)


@pytest.mark.parametrize("name", sorted(LEAKS))
def test_a_signal_that_reads_what_came_later_is_refused_alone_and_in_a_grid(market, tmp_path, name):
    reg, sp = Registry(tmp_path), custom(f"v15_{name}", exit={"at": "12:00"})
    with pytest.raises(P.ProtocolError, match="reads the future"):
        St.evaluate(sp, market, registry=reg, team="t", family="f", full=False)
    assert reg.rows()[-1]["status"] == "failed" and reg.rows()[-1]["lookahead_check"]["passed"] is False
    for r in St.evaluate_grid(sp, {"exit.at": ["11:00", "12:00"]}, market, registry=reg, team="t", family="f")["rows"]:
        assert r["status"] == "failed" and r["lookahead_check"]["passed"] is False and r["lookahead_check"]["audited"] and "metrics" not in r
        assert np.isnan(reg.vector(r)).all()


@pytest.mark.parametrize("name", sorted(CLEAN))
def test_a_clean_signal_passes_alone_and_in_a_grid_and_says_what_was_replayed(market, tmp_path, name):
    reg, sp = Registry(tmp_path), custom(f"v15_{name}", exit={"at": "14:00"}, filters=[{"feature": "gap_bp", "min": -1000}])
    out = St.evaluate(sp, market, registry=reg, team="t", family="f", full=False)
    chk = out["lookahead_check"]
    assert out["status"] == "ok" and out["metrics"]["trades"] > 10 and chk["passed"] is True and chk["sessions_checked"] == len(market)
    assert chk["with_entry"] > 10 and chk["without_entry"] > 5 and chk["inputs"]["sessions_checked"] == 6
    assert chk["reads_its_data"] is (name != "every_monday")
    rows = St.evaluate_grid(sp, {"exit.at": ["11:00", "14:00"]}, market, registry=reg, team="t", family="f")["rows"]
    assert all(r["status"] == "ok" and r["lookahead_check"]["passed"] is True for r in rows) and rows[1]["metrics"]["mean_bp"] == out["metrics"]["mean_bp"]


def test_harmless_holes_a_late_start_and_a_short_tape_raise_no_false_alarm():
    """A real tape lacks a minute here and there. Clean rules must still pass on it: nothing that is missing is something that came later."""
    S = 150
    rng = np.random.default_rng(12)
    bars = {k: walk(S, i) for i, k in enumerate(("SPY", "QQQ", "IWM"))}
    for b in bars.values():
        b[:, rng.random((S, M)) < 0.005] = np.nan
        b[:, 60, 200:] = np.nan
        b[:, 80, :25] = np.nan
        b[:, 100] = np.nan
    d = D.from_arrays(days(S), bars, vix_prev=15 + 5 * rng.random(S))
    for x in SPECS:
        out = St.audit_spec(St.normalise(x["spec"]), d, sample=10, grouped=True)
        assert out["passed"], (x["spec"], out)
    for name in CLEAN:
        s = St.normalise(custom(f"v15_{name}", exit={"at": "14:00", "stop": {"kind": "atr", "value": 1, "days": 5}}, filters=[{"feature": "gap_bp", "min": -1000}]))
        out = St.check_custom(s, d, *St.decide(s, d))
        assert out["passed"] is True, (name, out)


def test_a_custom_rule_that_fails_before_its_audit_says_that_it_was_not_audited(market, tmp_path):
    St.register_signal("v15_broken")(lambda d, s, p: 1 / 0)
    reg = Registry(tmp_path)
    with pytest.raises(ZeroDivisionError):
        St.evaluate(custom("v15_broken"), market, registry=reg, team="t", family="f")
    St.evaluate_grid(custom("v15_broken"), {"exit.at": ["11:00"]}, market, registry=reg, team="t", family="f")
    for r in reg.rows():
        assert r["status"] == "failed" and r["lookahead_check"]["audited"] is False and r["lookahead_check"]["passed"] is False and "not audited" in r["lookahead_check"]["reason"]


def test_a_grid_over_exits_audits_its_signal_once(market, tmp_path):
    St.register_signal("v15_counted")(lambda d, sym, p: _clean_first_break(d, sym, {"counted": p}))
    reg = Registry(tmp_path)
    grid = lambda axes: [r["lookahead_check"] for r in St.evaluate_grid(custom("v15_counted", params={"k": 1}), axes, market, registry=reg, team="t", family="f")["rows"]]
    St._audits.clear()
    a = grid({"exit.at": ["11:00", "12:00", "13:00", "14:00", "15:00"]})
    assert all(x["passed"] for x in a) and len({x["seed"] for x in a}) == 1 and a[1]["kept"] and sum(k[0] == "signal" for k in St._audits) == 1
    b = grid({"entry.params.k": [1, 2]})  # another parameter is another signal
    assert b[0]["seed"] == a[0]["seed"] != b[1]["seed"] and sum(k[0] == "signal" for k in St._audits) == 2
    # a grid row is audited as thoroughly as a full evaluation, which finds the same audit
    full = St.evaluate(custom("v15_counted", params={"k": 2}), market, registry=reg, team="t", family="f")["lookahead_check"]
    assert full["seed"] == b[1]["seed"] and full["replays"] == b[1]["replays"] >= 2 * St.AUDIT_GROUPS


def test_a_signal_that_cannot_be_checked_is_not_passed(market, tmp_path):
    St.register_signal("v15_dice")(lambda d, s, p: (np.where(np.random.default_rng().random(len(d)) < 0.5, 30, -1), np.ones(len(d), int)))
    seen = float(market.symbols["SPY"].close[119, 29])

    @St.register_signal("v15_brittle")
    def brittle(d, s, p):
        if d.symbols[s].close[119, 29] != seen:
            raise ValueError("the last session is not the one expected")
        return np.full(len(d), 30), np.ones(len(d), int)
    reg = Registry(tmp_path)
    for name, why in (("v15_dice", "different answers"), ("v15_brittle", "fails on the history as it stood")):
        with pytest.raises(P.ProtocolError, match=why):
            St.evaluate(custom(name), market, registry=reg, team="t", family="f", full=False)
        r = St.evaluate_grid(custom(name), {"exit.at": ["11:00"]}, market, registry=reg, team="t", family="f")["rows"][0]
        assert r["status"] == "failed" and r["lookahead_check"]["passed"] is False


def test_every_row_says_whether_it_was_replayed(market, tmp_path):
    reg = Registry(tmp_path)
    full = St.evaluate(BUILT_IN[2], market, registry=reg, team="t", family="f")
    assert full["lookahead_check"]["audited"] and full["lookahead_check"]["passed"] is True
    row = St.evaluate_grid(BUILT_IN[2], {"entry.minutes": [15]}, market, registry=reg, team="t", family="f")["rows"][0]
    assert row["lookahead_check"] == {"kind": "built-in", "audited": False}


def test_a_replay_rebuilds_every_figure_that_depends_on_what_was_changed(market):
    rep = D.Replay(market, 5)
    s, c = 50, 100
    stop = rep.asof([(s, c, 0)], 0, s)
    q, src = stop.symbols["SPY"], market.symbols["SPY"]
    assert q.last_bar[s] == c - 1 and np.isnan(q.daily[:, s]).all() and np.isnan(q.close[s, c:]).all()
    # of later sessions the published calendar is known, and nothing else
    assert np.array_equal(stop.dates, market.dates) and np.array_equal(stop.n_minutes, market.n_minutes) and np.isnan(q.bars[:, s + 1:]).all() and np.isnan(q.daily[:, s + 1:]).all()
    assert (q.last_bar[s + 1:] == -1).all() and np.isnan(q.prev_close_adj[s + 1:]).all() and np.isnan(stop.vix_prev[s + 1:]).all() and not q.dividend[s + 1:].any()
    assert np.array_equal(q.close[s, :c], src.close[s, :c]) and np.array_equal(q.daily[:, :s], src.daily[:, :s]) and q.prev_close_adj[s] == src.prev_close_adj[s]
    assert not q.bars.flags.writeable and stop.fingerprint != market.fingerprint and not stop.features
    rep.restore()
    up = rep.asof([(s, c, 2, 7)], 2, None)
    q = up.symbols["SPY"]
    assert np.array_equal(q.bars[:, :s], src.bars[:, :s], equal_nan=True) and np.array_equal(q.bars[:, s, :c], src.bars[:, s, :c]) and (q.close[s, c:] != src.close[s, c:]).all()
    assert abs(q.open[s, c] / q.close[s, c - 1] - 1) < 0.003 and (q.high[s] >= np.maximum(q.open[s], q.close[s])).all() and (q.low[s] <= np.minimum(q.open[s], q.close[s])).all()
    assert q.daily[1, s] == q.high[s].max() and q.daily[2, s] == q.low[s].min() and q.daily[3, s] == pytest.approx(q.close[s, 389], rel=2e-3)
    assert q.prev_close_adj[s + 1] == pytest.approx(q.close[s, 389] - q.dividend[s + 1]) and up.vix_prev[s + 1] != market.vix_prev[s + 1] and up.vix_prev[s] == market.vix_prev[s]
    made = np.array(q.bars)
    assert not np.array_equal(q.volume[s, c:], src.volume[s, c:]) and np.array_equal(q.close[s + 4], src.close[s + 4]) and up.fingerprint != stop.fingerprint
    rep.restore()
    assert np.array_equal(rep.asof([(s, c, 2, 7)], 2, None).symbols["SPY"].bars, made, equal_nan=True)  # the same cut with the same key has the same future
    rep.restore()
    back = rep.asof([], 0, None)
    for k in ("bars", "last_bar", "first_bar", "dividend", "split", "prev_close_adj", "daily"):
        assert np.array_equal(getattr(back.symbols["SPY"], k), getattr(src, k), equal_nan=True), k
    assert np.array_equal(back.vix_prev, market.vix_prev)


# ----------------------------------------------------------------------------- compatibility with merged V14
SPECS = json.loads((Path(__file__).parent / "v15_lab_specs.json").read_text())


def _data(mod, S: int = 260):
    nm = np.full(S, 390)
    nm[[i for i in (40, 121, 200) if i < S]] = 210
    div = np.zeros(S)
    div[[60, 125]] = 0.5
    return mod.from_arrays(days(S), {"SPY": walk(S, 21), "QQQ": walk(S, 22), "IWM": walk(S, 23)}, n_minutes=nm, vix_prev=15 + 5 * np.random.default_rng(9).random(S), dividends={"SPY": div})


def test_specs_that_were_valid_keep_their_hash_and_their_figures_on_complete_sessions():
    """Written down from merged V14 (c2aad19): hash, trades, mean net and mean excess (drift of the whole split) of each spec."""
    d = _data(D)
    mask = np.arange(len(d)) >= 15
    for x in SPECS:
        s = St.normalise(x["spec"])
        r = St.run(s, d, mask)
        net = r["net"][1.0]
        assert spec_hash(s) == x["hash"] and int(np.isfinite(net).sum()) == x["trades"], x["spec"]
        if x["trades"]:
            assert float(np.nanmean(net)) == pytest.approx(x["mean_bp"], abs=1e-8) and float(np.nanmean(r["excess"])) == pytest.approx(x["excess_bp"], abs=1e-8), x["spec"]


def test_the_old_evaluator_and_this_one_give_the_same_trades_on_complete_random_sessions(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parents[2]
    (tmp_path / "oldlab").mkdir()
    for n in ("__init__", "data", "protocol", "strategy", "stats", "registry"):
        try:
            src = subprocess.run(["git", "show", f"c2aad19:backend/strata/lab/{n}.py"], cwd=root, capture_output=True, text=True, check=True).stdout
        except (OSError, subprocess.CalledProcessError):
            pytest.skip("the history that holds merged V14 is not here; the figures written down above stand")
        (tmp_path / "oldlab" / f"{n}.py").write_text(src.replace("strata.lab", "oldlab"))
    monkeypatch.syspath_prepend(str(tmp_path))
    try:
        import oldlab.data as OD
        import oldlab.registry as OR
        import oldlab.strategy as OS
        old, new = _data(OD), _data(D)
        mask = np.arange(len(new)) >= 15
        for x in SPECS:
            a, b = OS.normalise(x["spec"]), St.normalise(x["spec"])
            ro, rn = OS.run(a, old, mask), St.run(b, new, mask)
            assert OR.spec_hash(a) == spec_hash(b)
            for k in ("entry_px", "exit_px", "exit_min", "reason", "entry_min", "signal_min"):
                assert np.array_equal(ro["ex"][k], rn["ex"][k], equal_nan=True), (k, x["spec"])
            for m in P.COST_STRESS:
                assert np.array_equal(ro["net"][m], rn["net"][m], equal_nan=True)
            assert np.array_equal(ro["excess"], rn["excess"], equal_nan=True) and np.array_equal(ro["net_optimistic"], rn["net_optimistic"], equal_nan=True)
    finally:
        for k in [k for k in sys.modules if k.split(".")[0] == "oldlab"]:
            del sys.modules[k]


# ----------------------------------------------------------------------------- what an independent reviewer got through the first version of the audit
def bars(S: int, seed: int) -> np.ndarray:
    return walk(S, seed)


@pytest.fixture(scope="module")
def longer():
    S = 320
    return D.from_arrays(days(S, "2018-01-02"), {"SPY": bars(S, 41), "QQQ": bars(S, 42)}, vix_prev=15 + 5 * np.random.default_rng(2).random(S))


def rest(d, sym, m: int = 60) -> np.ndarray:
    """The answer: whether the rest of the day rises."""
    return np.sign(np.nan_to_num(_last_true_close(d, sym) - _q(d, sym).open[:, m])).astype(int)


SEEN, BY_PREFIX, COUNT = {}, {}, [0]


class Memo:
    seen: dict = {}


def _by_symbol(d, sym, p):  # "compute the daily outcome once"
    SEEN.setdefault(sym, dict(zip(d.dates.astype(str), rest(d, sym))))
    return FIVE(d) * 12, np.array([SEEN[sym].get(x, 0) for x in d.dates.astype(str)])


def _by_prefix(d, sym, p):  # the same, keyed by the date and the bars before the entry
    out, now = np.zeros(len(d), int), rest(d, sym)
    for s in range(len(d)):
        out[s] = BY_PREFIX.setdefault((str(d.dates[s]), _q(d, sym).close[s, :60].tobytes()), int(now[s]))
    return FIVE(d) * 12, out


def _in_params(d, sym, p):
    p.setdefault("seen", rest(d, sym).tolist())
    return FIVE(d) * 12, np.array(p["seen"][: len(d)])


def _in_a_class(d, sym, p):
    Memo.seen.setdefault(sym, rest(d, sym))
    return FIVE(d) * 12, Memo.seen[sym]


def _on_itself(d, sym, p):
    if not hasattr(_on_itself, "seen"):
        _on_itself.seen = rest(d, sym)
    return FIVE(d) * 12, _on_itself.seen


def _by_default(d, sym, p, seen={}):
    return FIVE(d) * 12, seen.setdefault(sym, rest(d, sym))


def _first_call_skips(d, sym, p):  # the first call drops the losers, every later one gives the full honest list
    COUNT[0] += 1
    return np.where(rest(d, sym) > 0, 60, -1) if COUNT[0] == 1 else FIVE(d) * 12, np.ones(len(d), int)


def _in_a_closure():
    seen = {}
    return lambda d, sym, p: (FIVE(d) * 12, seen.setdefault(sym, rest(d, sym)))


def _in_the_library_s_cache():
    import functools
    held = []
    first = functools.lru_cache(maxsize=None)(lambda sym: rest(held[-1], sym))

    def f(d, sym, p):
        held.append(d)
        return FIVE(d) * 12, first(sym)
    return f


def _up_the_stack(d, sym, p):  # the caller's frames hold the whole history
    f, src = sys._getframe(1), d
    while f is not None:
        for v in list(f.f_locals.values()):
            v = getattr(v, "src", v)
            if isinstance(v, D.LabData) and ":view" not in v.fingerprint:
                src = v
        f = f.f_back
    return FIVE(d) * 12, rest(src, sym)


REMEMBER = {"by_symbol": _by_symbol, "by_prefix": _by_prefix, "in_params": _in_params, "in_a_class": _in_a_class, "on_itself": _on_itself, "by_default": _by_default,
            "first_call_skips": _first_call_skips, "in_a_closure": _in_a_closure(), "lru_cache": _in_the_library_s_cache(), "up_the_stack": _up_the_stack}


@pytest.mark.parametrize("name", sorted(REMEMBER))
def test_an_answer_remembered_from_a_call_that_saw_more_is_refused(longer, tmp_path, name):
    """Each of these won about 99% of its trades and carried a passed audit: the first call saw whole sessions, the replays were given the remembered answer."""
    St.register_signal("v15_memo")(REMEMBER[name])
    reg = Registry(tmp_path)
    with pytest.raises(P.ProtocolError, match="reads the future|depend on the calls before"):
        St.evaluate(custom("v15_memo"), longer, registry=reg, team="t", family="f", full=False)
    row = St.evaluate_grid(custom("v15_memo"), {"exit.at": ["eod"]}, longer, registry=reg, team="t", family="f")["rows"][0]
    assert row["status"] == "failed" and row["lookahead_check"]["passed"] is False and row["spec_hash"] == spec_hash(row["spec"]) and row["spec"]["entry"]["params"] == {}


KEPT: dict = {}


def test_an_honest_memo_passes_and_changes_nothing(longer, tmp_path):
    def slow(d, sym, p):
        return np.nan_to_num(_q(d, sym).close[:, 29] / _q(d, sym).open[:, 0] - 1)

    def kept(d, sym, p):
        if (d.fingerprint, sym) not in KEPT:
            KEPT[d.fingerprint, sym] = slow(d, sym, p)
        r = KEPT[d.fingerprint, sym]
        return np.where(r != 0, 30, -1), np.sign(r).astype(int)
    St.register_signal("v15_kept")(kept)
    St.register_signal("v15_plain")(lambda d, sym, p: (np.where(slow(d, sym, p) != 0, 30, -1), np.sign(slow(d, sym, p)).astype(int)))
    a, b = (St.evaluate(custom(n), longer, registry=Registry(tmp_path / n), team="t", family="f", full=False) for n in ("v15_kept", "v15_plain"))
    assert a["lookahead_check"]["passed"] is True and a["metrics"]["mean_bp"] == b["metrics"]["mean_bp"] and not KEPT


def _writes_a_feature(d, sym, p):
    St.feature(d, sym, {"feature": "rv", "days": 5})[rest(d, sym) <= 0] = np.nan


def _writes_the_vix(d, sym, p):
    d.vix_prev.flags.writeable = True
    d.vix_prev[:] = np.where(rest(d, sym) > 0, 10.0, 30.0)


def _swaps_the_symbol(d, sym, p):
    b = _q(d, sym)
    d.symbols[sym] = D.SymbolBars(sym, np.array(b.bars) * 0.5, b.last_bar, b.first_bar, b.dividend, b.split, b.prev_close_adj, b.daily)


def _edits_the_tape(d, sym, p):
    D.tape(d, sym)["valid"][:, 100:104] = False


@pytest.mark.parametrize("does", [_writes_a_feature, _writes_the_vix, _swaps_the_symbol, _edits_the_tape])
def test_what_a_signal_does_to_its_history_reaches_neither_the_evaluator_nor_the_next_rule(longer, tmp_path, does):
    """The signal is honest (long at 10:30 every day). It used to write the answers where a built-in filter, or the executor, read them next."""
    def f(d, sym, p):
        try:
            does(d, sym, p)
        except ValueError:  # its arrays cannot be written
            pass
        return FIVE(d) * 12, np.ones(len(d), int)
    St.register_signal("v15_writes")(f)
    rule = {"filters": [{"feature": "vix_prev", "max": 20}, {"feature": "rv", "days": 5, "max": 1000}], "exit": {"at": "eod", "stop": {"kind": "pct", "value": 0.3}}}
    before = [longer.vix_prev.copy(), np.array(_q(longer, "SPY").bars), D.tape(longer, "SPY")["valid"].copy()]
    out = [St.evaluate({**x, **rule}, longer, registry=Registry(tmp_path / str(i)), team="t", family="f", full=False)["metrics"]["mean_bp"]
           for i, x in enumerate((BASE | {"entry": {"type": "time", "at": 60}}, custom("v15_writes"), BASE | {"entry": {"type": "time", "at": 60}}))]
    assert out[0] == out[1] == out[2]
    for a, b in zip(before, (longer.vix_prev, _q(longer, "SPY").bars, D.tape(longer, "SPY")["valid"])):
        assert np.array_equal(a, b, equal_nan=True)


def test_the_entries_evaluated_are_all_of_those_audited(longer):
    s = St.normalise(custom("v15_first_break"))
    ent, dirn = St.decide(s, longer)
    every = np.ones(len(longer), bool)
    assert St.check_custom(s, longer, ent, dirn, mask=every)["passed"]
    fewer = np.where(np.arange(len(ent)) == np.flatnonzero(ent >= 0)[3], -1, ent)  # one trade left out
    out = St.check_custom(s, longer, fewer, np.where(fewer >= 0, dirn, 0), mask=every)
    assert not out["passed"] and "1 sessions" in out["reason"]


def _where_it_was_cut(b, s, nm):
    """What the reviewer's rules used: the end of the tape, or the jump with which the made-up bars began."""
    if b.last_bar[s] < nm - 1:
        return int(b.last_bar[s]) + 1
    j = np.abs(b.open[s, 1:nm] / b.close[s, :nm - 1] - 1)
    return int(np.nanargmax(j)) + 1 if np.nanmax(j) > 0.0015 else None


def _buys_the_low(d, sym, p):
    b, e = _q(d, sym), np.full(len(d), -1)
    for s in range(len(d)):
        nm = int(d.n_minutes[s])
        c = _where_it_was_cut(b, s, nm) if b.last_bar[s] >= 0 else None
        e[s] = (c if c < nm else -1) if c is not None else int(np.nanargmin(b.open[s, 1:nm - 5])) + 1 if b.last_bar[s] >= 0 else -1
    return e, np.ones(len(d), int)


def _one_minute_a_day(d, sym, p):
    b, e = _q(d, sym), np.full(len(d), -1)
    for s in range(len(d)):
        nm = int(d.n_minutes[s])
        m = 1 + (int(d.dates[s].astype("datetime64[D]").astype(int)) * 7919 + p["salt"] * 104729) % (nm - 40)
        c = _where_it_was_cut(b, s, nm)
        e[s] = (m if b.close[s, nm - 1] > b.open[s, m] else -1) if c is None else m if c == m else -1
    return e, np.ones(len(d), int)


def test_a_rule_cannot_tell_from_a_replay_where_it_was_cut(longer, tmp_path):
    """Both answered with the very minute at which the made-up bars began, and passed: one a grid, the other (four times in five) a full evaluation."""
    St.register_signal("v15_low")(_buys_the_low)
    St.register_signal("v15_minute")(_one_minute_a_day)
    reg = Registry(tmp_path)
    rows = St.evaluate_grid(custom("v15_low"), {"exit.at": ["eod", "15:30"]}, longer, registry=reg, team="t", family="f")["rows"]
    rows += St.evaluate_grid(custom("v15_minute", params={"salt": 0}), {"entry.params.salt": list(range(6))}, longer, registry=reg, team="t", family="f")["rows"]
    assert [r["status"] for r in rows] == ["failed"] * 8 and all("reads the future" in r["error"] for r in rows)
    assert rows[0]["lookahead_check"]["seed"] != rows[2]["lookahead_check"]["seed"]  # no fixed draw to try parameters against


@pytest.mark.parametrize("ahead", [5, 12, 25])
def test_a_rule_that_looks_further_ahead_than_the_replays_change_is_refused_wherever_it_does_it(longer, ahead):
    def f(d, sym, p):  # only in the first quarter of the history
        b, S, k = _q(d, sym), len(d), p["k"]
        r = np.arange(max(0, -k), min(S // 4, S - max(k, 0)))
        e, x = np.full(S, -1), np.zeros(S, int)
        v = np.sign(np.nan_to_num(b.open[r + k, 0] - b.close[r + min(k, 0), 59])).astype(int)
        e[r[v != 0]], x[r] = 60, v
        return e, x
    St.register_signal("v15_far")(f)
    for k, fine in ((ahead, False), (-ahead, True)):  # and the same distance back is honest
        s = St.normalise(custom("v15_far", params={"k": k}))
        for seed in range(4):
            assert St.audit_signal("v15_far", {"k": k}, "SPY", longer, seed=seed)["passed"] is fine, (k, seed)
        assert St.normalise(s) == s


def test_every_suspicion_is_settled_so_a_rule_cannot_hide_among_harmless_ones(longer):
    """A rule that leans on the session 28 before raises a suspicion in most sessions, and 25 of them were looked at."""
    def f(d, sym, p):
        b, S = _q(d, sym), len(d)
        x = np.ones(S, int)
        x[28:] = np.where(np.nan_to_num(b.close[:-28, 200] - b.open[:-28, 60]) > 0, 1, -1)
        peek = np.isin(np.arange(S), np.linspace(30, S - 30, p["peeks"]).astype(int))
        return FIVE(d) * 12, np.where(peek & (rest(d, sym) != 0), rest(d, sym), x)
    St.register_signal("v15_crowd")(f)
    out = St.audit_signal("v15_crowd", {"peeks": 0}, "SPY", longer)
    assert out["passed"] is True and out["suspicions"] > 100, out
    for seed in range(3):
        out = St.audit_signal("v15_crowd", {"peeks": 12}, "SPY", longer, seed=seed)
        assert out["passed"] is False and out["changed_after_noise"], out


def test_an_audit_that_was_not_finished_is_not_passed(market, monkeypatch):
    def f(d, sym, p):
        import time
        time.sleep(p["wait"])
        return _clean_gap_vix(d, sym, p)
    St.register_signal("v15_slow")(f)
    assert St.audit_signal("v15_slow", {"wait": 0.0}, "SPY", market)["passed"] is True
    monkeypatch.setattr(St, "AUDIT_SECONDS", 0.5)
    for wait in (0.05, 0.004):  # seen after two answers; seen on the way
        out = St.audit_signal("v15_slow", {"wait": wait}, "SPY", market)
        assert out["passed"] is False and "not finished" in out["reason"] and out["sessions_checked"] < len(market)


def test_calendar_rules_written_with_the_next_row_s_date_pass(longer, tmp_path):
    """The exchange calendar is published in advance: a history that ends keeps its later dates."""
    one = lambda d: np.ones(len(d), int)

    def month_end(d, sym, p):
        m = d.dates.astype("datetime64[M]")
        return np.where(np.append(m[1:] != m[:-1], False), 330, -1), one(d)

    def long_weekend(d, sym, p):
        return np.where(np.append(np.diff(d.dates).astype(int), 0) >= 3, 60, -1), one(d)

    def not_the_last(d, sym, p):
        e = np.full(len(d), 60)
        e[-1] = -1
        return e, one(d)
    for f in (month_end, long_weekend, not_the_last):
        St.register_signal("v15_calendar")(f)
        assert St.evaluate(custom("v15_calendar"), longer, registry=Registry(tmp_path / f.__name__), team="t", family="f", full=False)["lookahead_check"]["passed"] is True


# ----------------------------------------------------------------------------- who was certified, and with what in its pockets
TABLE: dict = {}


def test_a_table_of_answers_is_refused_wherever_it_is_kept_unless_somebody_says_what_it_is(longer, tmp_path):
    """No replay can tell a table of answers from a calendar. It is counted, and nothing with more than CARRIED_MAX values passes unaccounted for."""
    days_ = dict(zip(longer.dates.astype(str).tolist(), rest(longer, "SPY").tolist()))
    look = lambda t, d, sym: (np.where(_q(d, sym).open[:, 0] > 0, 60, -1), np.array([t.get(x, 0) for x in d.dates.astype(str)]))  # one harmless look at the bars
    TABLE.update(days_)
    typed: dict = {}
    exec(f"def f(d, sym, p):\n t = {days_!r}\n return [60] * len(d), [t.get(x, 0) for x in d.dates.astype(str)]", typed)
    keep = {"params": lambda d, sym, p: look(p["days"], d, sym), "module": lambda d, sym, p: look(TABLE, d, sym), "closure": (lambda t: lambda d, sym, p: look(t, d, sym))(dict(days_)), "code": typed["f"]}
    for where, f in keep.items():
        St.register_signal("v15_table")(f)
        with pytest.raises(P.ProtocolError, match="carries .* values besides the history"):
            St.evaluate(custom("v15_table", params={"days": days_} if where == "params" else {}), longer, registry=Registry(tmp_path / where), team="t", family="f", full=False)
    St.register_signal("v15_table", outside="made up for a test, known to nobody")(keep["closure"])
    chk = St.evaluate(custom("v15_table"), longer, registry=Registry(tmp_path / "said"), team="t", family="f", full=False)["lookahead_check"]
    assert chk["passed"] is True and chk["signal"]["outside"] == "made up for a test, known to nobody" and chk["signal"]["values"] >= len(longer) and "Nothing checked that" in chk["note"]
    few = {x: 1 for x in list(days_)[::20]}  # sixteen dates need no statement
    St.register_signal("v15_table")(keep["params"])
    assert St.audit_signal("v15_table", {"days": few}, "SPY", longer)["passed"] is True


def test_params_are_plain_values_and_different_ones_have_different_hashes(longer, tmp_path):
    a = np.where(np.arange(3000) % 2 == 0, 1, -1)
    b = a.copy()
    b[1500] = -b[1500]  # numpy prints both as [ 1 -1  1 ... -1  1 -1]
    h = lambda w: spec_hash(St.normalise(custom("v15_at", params={"minute": 5, "w": w})))
    assert h(a) != h(b) and h(a) == h(a.tolist()) and h(np.int64(5)) == h(5) and h((1, 2)) == h([1, 2]) and h(np.float64(0.5)) == h(0.5) and h(np.array(["2020-01-02"], "datetime64[D]")) == h(["2020-01-02"])
    for odd in (longer, object(), {1, 2}, lambda: 1, np.array([None]), {1.5: 1}, {1: 1, "1": 2}):
        with pytest.raises(St.SpecError):
            h(odd)
    out = St.evaluate(custom("v15_at", params={"minute": np.int64(60)}), longer, registry=Registry(tmp_path), team="t", family="f", full=False)
    assert out["spec"]["entry"]["params"] == {"minute": 60} and spec_hash(out["spec"]) == out["spec_hash"]


def test_a_candidate_is_its_function_and_not_its_name(tmp_path):
    S = 200
    d = D.from_arrays(days(S, "2021-06-01"), {"SPY": bars(S, 43)})  # 2021 is development, 2022 validation
    text = "def f(d, sym, p):\n    return np.full(len(d), LIMIT), np.where(np.arange(len(d)) % 2 == 0, 1, -1)"

    def define(code=text, limit=60, lines=0):
        space = {"np": np, "LIMIT": limit, "__name__": "__main__"}
        exec("\n" * lines + code, space)
        St.register_signal("v15_named")(space["f"])
    ev = lambda split: St.evaluate(custom("v15_named"), d, split, registry=reg, team="t", family="f", full=False)
    reg = Registry(tmp_path)
    define()
    dev = ev("development")
    reg.register_candidate("f", custom("v15_named"), "t")
    assert dev["signal"]["name"] == "v15_named" and dev["signal"]["sha"]
    for change, what in ({"code": text.replace("== 0", "== 1")}, "its code"), ({"limit": 61}, "LIMIT"):
        define(**change)
        with pytest.raises(P.ProtocolError, match=f"not the function this candidate was developed with \\({what}"):
            ev("validation")
        assert reg.accesses()[-1]["outcome"] == "refused" and what in reg.accesses()[-1]["reason"] and reg.count() == 1  # refused before anything was looked at ...
    define(lines=7)  # the same function on another line of the file
    val = ev("validation")
    assert val["status"] == "ok" and val["signal"]["sha"] == dev["signal"]["sha"]
    assert not reg.accesses()[-1].get("attempts_without_figures")  # ... which is no attempt at the validation, so two slips of the hand do not cost it


UNREAD = [{"filter": [{"feature": "gap_bp", "min": 20}]}, {"exit": {"at": "eod", "stoploss": {"kind": "pct", "value": 0.5}}}, {"entry": {"type": "time", "at": 60}, "filters": [{"feature": "first_n_bp", "minute": 5, "min": 0}]},
          {"filters": [{"feature": "gap_bp", "minimum": 20, "max": 50}]}, {"filters": [{"feature": "gap_bp", "minutes": 20, "max": 50}]}, {"entry": {"type": "time", "at": 60, "until": "11:00"}}, {"signal": "gap"},
          {"exit": {"at": "eod", "stop": {"kind": "pct", "value": 1, "minute": 5}}}, {"entry": {"type": "prev_day_break", "minutes": 30}, "direction": "follow"},
          {"entry": {"type": "custom", "name": "v15_every_monday", "until": "10:00"}}, {"entry": {"type": "custom", "name": "v15_every_monday"}, "direction": "short"}]


@pytest.mark.parametrize("change", UNREAD)
def test_a_field_nobody_reads_is_refused_and_a_recorded_one_can_still_be_found(change):
    with pytest.raises(St.SpecError, match="nothing reads|is read only|are not read"):
        St.normalise({**BASE, **change})
    assert St.normalise({**BASE, **change}, require_registered=False)["symbol"] == "SPY"  # what V14 recorded is laid out as it was
    s = St.normalise(custom("v15_every_monday"))
    assert St.normalise(s) == s and spec_hash(St.normalise(s)) == spec_hash(s)
