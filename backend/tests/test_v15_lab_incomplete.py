"""Sessions whose tape has holes, stops early or lacks the exit price must never look like clean completed trades, and must never be dropped quietly.

An independent check of merged V14 found that a full session with bars 0 to 30 only turned a 15:30 exit into an "end of day" exit on the 10:00 bar, inside
the mean. The rule since V15 (HOLE_TOLERANCE, five minutes): a price printed within it is used and the trade counted as tolerated; an exit due during a longer
halt is made at the first price after it, in the mean and flagged (`delayed`); with no later price at all the trade is `truncated` or `unpriceable`, is in no
mean, and stands beside the mean with its date, its last price and what it could have made. All bars here are SYNTHETIC."""
from __future__ import annotations

import numpy as np
import pytest

from strata.lab import data as D
from strata.lab import protocol as P
from strata.lab import strategy as St
from strata.lab.registry import Registry

M, TOL = D.MINUTES, D.HOLE_TOLERANCE
LONG = {"symbol": "SPY", "entry": {"type": "time", "at": "09:45"}, "direction": "long", "exit": {"at": "15:30"}}
DUE = 360


def days(S: int, start: str = "2017-01-03") -> list[str]:
    return [str(d) for d in np.busday_offset(np.datetime64(start), np.arange(S), roll="forward")]


def flat(S: int, px: float = 100.0) -> np.ndarray:
    b = np.full((5, S, M), px)
    b[4] = 1000.0
    return b


def walk(S: int, seed: int, vol: float = 0.0008) -> np.ndarray:
    r = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(r.normal(0, vol, (S, M)), axis=1) + np.cumsum(r.normal(0, 0.01, S))[:, None])
    o = np.concatenate([c[:, :1] * np.exp(r.normal(0, 0.003, (S, 1))), c[:, :-1]], axis=1)
    return np.stack([o, np.maximum(o, c) * 1.0003, np.minimum(o, c) * 0.9997, c, r.integers(100, 5000, (S, M)).astype(float)])


def evaluated(b, sp, tmp_path, nm=None, **kw):
    d = D.from_arrays(days(b.shape[1]), {"SPY": b}, n_minutes=nm)
    out = St.evaluate(sp, d, registry=Registry(tmp_path), team="t", family="f", trades=True, full=False, **kw)
    return out["metrics"], {t["date"]: t for t in out["trades"]}, days(b.shape[1])


def test_a_tape_that_stops_at_ten_is_not_an_end_of_day_exit(tmp_path):
    b = walk(8, 1)
    b[:, 3, 31:] = np.nan
    whole, _, _ = evaluated(np.delete(b, 3, axis=1), LONG, tmp_path / "a")
    for sp in (LONG, {**LONG, "exit": {"at": "eod"}}):
        m, t, day = evaluated(b, sp, tmp_path / sp["exit"]["at"].replace(":", ""))
        row, u = t[day[3]], m["tape"]["unresolved"]
        assert row["reason"] == "truncated" and row["status"] == "unresolved" and row["net_bp"] is None and row["exit_px"] is None and not row["early_close"]
        assert m["trades"] == 7 and m["exits"]["truncated"] == 1 and m["exits"]["eod"] + m["exits"]["time"] == 7
        assert u["trades"] == 1 and u["dates"] == [day[3]] and u["reasons"] == {"truncated": 1} and row["last_min"] == 30 and row["last_px"] == b[3, 3, 30]
    m, _, _ = evaluated(b, LONG, tmp_path / "b")
    assert m["mean_bp"] == pytest.approx(whole["mean_bp"]) and m["tape"]["clean"] == 7


def test_the_loss_a_truncated_tape_hides_is_shown_beside_the_mean_with_bounds(tmp_path):
    """Nothing is dropped quietly: the last price known, and the most adverse and most favourable move of any whole session over the same minutes."""
    b = flat(6)
    for s, move in enumerate((0.01, -0.02, 0.0, 0.005, 0.0, 0.0)):  # what each session does between 10:01 and 15:30
        b[0:4, s, 31:] = 100 * (1 + move)
    b[0:4, 4, 20:31] = 98.0  # this one is 2% down when its tape stops
    b[:, 4, 31:] = np.nan
    m, t, day = evaluated(b, LONG, tmp_path)
    c, row, u = P.COST_BP["SPY"], t[day[4]], m["tape"]["unresolved"]
    net = lambda px: (px / 100 - 1) * 1e4 - c - c * px / 100
    assert row["bp_at_last_price"] == pytest.approx(net(98)) and row["bp_worst"] == pytest.approx(net(98 * 0.98)) and row["bp_best"] == pytest.approx(net(98 * 1.01))
    done = [t[x]["net_bp"] for x in day if x != day[4]]
    assert m["mean_bp"] == pytest.approx(np.mean(done)) and "In no mean" in u["rule"]
    for k, v in (("mean_bp_at_last_price", 98), ("mean_bp_worst", 98 * 0.98), ("mean_bp_best", 98 * 1.01)):
        assert u[k] == pytest.approx(np.mean([*done, net(v)]))
    assert u["mean_bp_worst"] < u["mean_bp_at_last_price"] < m["mean_bp"]
    # with a stop the worst is the stop, and it pays the stop surcharge
    m, t, _ = evaluated(b, {**LONG, "exit": {"at": "15:30", "stop": {"kind": "pct", "value": 3.0}}}, tmp_path / "stop")
    assert t[day[4]]["bp_worst"] == pytest.approx(net(97) - P.STOP_EXTRA_BP * 0.97)
    # a short position in the same session has them the other way round
    m, t, _ = evaluated(b, {**LONG, "direction": "short"}, tmp_path / "short")
    assert t[day[4]]["bp_worst"] < t[day[4]]["bp_at_last_price"] < t[day[4]]["bp_best"]


@pytest.mark.parametrize("gap,reason,status", [(0, "time", "clean"), (1, "time", "tolerated"), (TOL, "time", "tolerated"), (TOL + 1, "delayed", "delayed_exit"), (25, "delayed", "delayed_exit")])
def test_a_late_exit_is_made_at_the_first_price_there_is_and_counted_by_how_late_it_was(tmp_path, gap, reason, status):
    b = walk(5, 2)
    b[:, 2, DUE:DUE + gap] = np.nan
    m, t, day = evaluated(b, LONG, tmp_path)
    row = t[day[2]]
    assert (row["reason"], row["status"]) == (reason, status) and m["trades"] == 5 and m["tape"]["tolerated"] == (status == "tolerated")
    assert row["exit_min"] == DUE + gap and row["exit_px"] == b[0, 2, DUE + gap] and m["tape"]["unresolved"] == {"trades": 0} and row["missing_minutes"] == gap
    assert m["mean_bp"] == pytest.approx(np.mean([x["net_bp"] for x in t.values()]))
    if reason == "delayed":
        assert m["exits"]["delayed"] == 1 and m["tape"]["delayed_exit"] == {"trades": 1, "dates": [day[2]]}
        assert m["tape"]["mean_bp_without"] == pytest.approx(np.mean([t[x]["net_bp"] for x in day if x != day[2]]))


@pytest.mark.parametrize("missing,reason", [(0, "eod"), (1, "eod"), (TOL, "eod"), (TOL + 1, "truncated")])
def test_a_tape_that_ends_a_few_minutes_before_the_close_is_tolerated_and_no_more(tmp_path, missing, reason):
    """Real tapes miss 15:58 or 15:59 harmlessly."""
    b = walk(5, 3)
    if missing:
        b[:, 2, M - missing:] = np.nan
    m, t, day = evaluated(b, {**LONG, "exit": {"at": "eod"}}, tmp_path)
    assert t[day[2]]["reason"] == reason and m["trades"] == (5 if reason == "eod" else 4) and m["tape"]["tolerated"] == (0 < missing <= TOL)
    if reason == "eod":
        assert t[day[2]]["exit_px"] == b[3, 2, M - 1 - missing]


def test_a_single_missing_minute_changes_nothing_but_the_count(tmp_path):
    b = walk(5, 4)
    want, _, _ = evaluated(b, LONG, tmp_path / "a")
    b[:, 1, 200] = np.nan
    b[:, 3, 388] = np.nan  # after the exit: not even counted
    m, t, day = evaluated(b, LONG, tmp_path / "b")
    assert m["mean_bp"] == want["mean_bp"] and m["tape"]["tolerated"] == 1 and m["tape"]["clean"] == 4 and t[day[1]]["status"] == "tolerated" and t[day[3]]["status"] == "clean"


def test_a_scheduled_early_close_is_a_real_exit_and_is_told_from_a_truncated_tape(tmp_path):
    b = walk(6, 5)
    nm = [M, M, 210, M, 210, M]
    b[:, 3, 210:] = np.nan  # the same bars as an early close, in a session that was scheduled to 16:00
    b[:, 4, 150:] = np.nan  # an early close whose own tape stops at noon
    m, t, day = evaluated(b, LONG, tmp_path, nm)
    assert t[day[2]]["reason"] == "eod" and t[day[2]]["early_close"] and t[day[2]]["status"] == "clean" and t[day[2]]["exit_px"] == b[3, 2, 209]
    assert t[day[3]]["reason"] == "truncated" and not t[day[3]]["early_close"] and t[day[4]]["reason"] == "truncated"
    assert m["trades"] == 4 and m["tape"]["early_close"] == 1 and m["tape"]["unresolved"]["dates"] == [day[3], day[4]]


def test_a_halt_held_through_keeps_its_real_exit_and_is_flagged(tmp_path):
    """Leaving halted sessions out would choose days by what happened after the entry; their exit was real. They stay in the mean, named, with the mean
    without them beside it."""
    b = walk(6, 6)
    b[:, 2, 100:130] = np.nan
    m, t, day = evaluated(b, LONG, tmp_path)
    assert t[day[2]]["status"] == "held_through_hole" and t[day[2]]["reason"] == "time" and np.isfinite(t[day[2]]["net_bp"]) and m["trades"] == 6
    assert m["tape"]["held_through_hole"] == {"trades": 1, "dates": [day[2]]} and m["tape"]["clean"] == 5
    assert m["tape"]["mean_bp_without"] == pytest.approx(np.mean([t[x]["net_bp"] for x in day if x != day[2]]))
    # a stop crossed during the halt is taken at the first price after it, not at the stop
    b = flat(6)
    b[:, 2, 100:130] = np.nan
    b[:4, 2, 130:] = 95.0
    _, t, _ = evaluated(b, {**LONG, "exit": {"at": "15:30", "stop": {"kind": "pct", "value": 1.0}}}, tmp_path / "s")
    assert t[day[2]]["reason"] == "stop" and t[day[2]]["exit_min"] == 130 and t[day[2]]["exit_px"] == b[0, 2, 130]


def test_a_fill_after_a_halt_is_flagged_and_a_signal_no_bar_can_fill_is_counted(tmp_path):
    b = walk(6, 7)
    b[:, 1, 15:35] = np.nan  # no price from 09:45 to 10:05
    b[:, 3, 15:] = np.nan  # none at all from 09:45 on
    b[:, 4, 15:18] = np.nan  # three minutes: tolerated
    m, t, day = evaluated(b, LONG, tmp_path)
    assert t[day[1]]["entry_min"] == 35 and t[day[1]]["status"] == "late_fill" and m["tape"]["late_fill"] == {"trades": 1, "dates": [day[1]]} and t[day[4]]["status"] == "tolerated"
    assert day[3] not in t and m["tape"]["no_fill"] == {"signals": 1, "dates": [day[3]]} and m["trades"] == 5


def test_bars_without_a_usable_price_are_unpriceable_not_a_short_tape(tmp_path):
    b = walk(5, 8)
    b[0:4, 2, 200:] = 0.0  # the tape goes on, at a price of zero
    b[3, 3, DUE - 3] = -1.0  # one bad bar: skipped like a missing one
    m, t, day = evaluated(b, LONG, tmp_path)
    assert t[day[2]]["reason"] == "unpriceable" and m["exits"]["unpriceable"] == 1 and m["trades"] == 4 and t[day[3]]["status"] == "tolerated"
    assert t[day[2]]["last_px"] == b[3, 2, 199]


def test_a_stop_or_target_hit_before_the_tape_stops_is_a_completed_trade(tmp_path):
    b = flat(4)
    b[2, 1, 20], b[1, 2, 25] = 98.0, 102.0
    b[:, 1:3, 31:] = np.nan
    m, t, day = evaluated(b, {**LONG, "exit": {"at": "15:30", "stop": {"kind": "pct", "value": 1.0}, "target": {"kind": "pct", "value": 1.0}}}, tmp_path)
    assert [t[x]["reason"] for x in day] == ["time", "stop", "target", "time"] and m["trades"] == 4 and m["tape"]["clean"] == 4


def test_when_no_trade_can_be_resolved_there_is_no_mean_and_the_report_says_why(tmp_path):
    b = walk(4, 9)
    b[:, :, 40:] = np.nan
    m, t, day = evaluated(b, LONG, tmp_path)
    u = m["tape"]["unresolved"]
    assert m["trades"] == 0 and m["exits"] == {"truncated": 4} and u["trades"] == 4 and u["dates"] == day and "mean_bp" not in m
    assert u["mean_bp_at_last_price"] == pytest.approx(np.mean([x["bp_at_last_price"] for x in t.values()])) and u["mean_bp_worst"] is None  # no whole session to say how far prices move


def test_a_grid_row_says_the_same_and_its_vectors_hold_no_price_for_an_unresolved_trade(tmp_path):
    b = walk(8, 1)
    b[:, 3, 31:] = np.nan
    d, reg = D.from_arrays(days(8), {"SPY": b}), Registry(tmp_path)
    rows = St.evaluate_grid(LONG, {"exit.at": ["10:00", "15:30"]}, d, registry=reg, team="t", family="f")["rows"]
    assert [r["metrics"]["tape"]["unresolved"]["trades"] for r in rows] == [0, 1] and [r["metrics"]["trades"] for r in rows] == [8, 7]
    assert np.isnan(reg.vector(rows[1])[:, 3]).all() and np.isfinite(np.delete(reg.vector(rows[1])[0], 3)).all()


# ----------------------------------------------------------------------------- incomplete sessions as yesterday
def test_a_session_whose_tape_stopped_is_no_yesterday_for_the_next_one():
    b = walk(40, 10)
    b[:, 20, 31:] = np.nan
    d = D.from_arrays(days(40), {"SPY": b})
    for f in ("gap_bp", "prev_return_bp"):
        v = St.feature(d, "SPY", {"feature": f})
        assert np.isnan(v[21]) and np.isfinite(v[[19, 20, 23]]).all(), f
    s = St.normalise({**LONG, "entry": {"type": "prev_day_break"}, "direction": "follow"})
    assert St.signals(s, d)[0][21] == -1 and (np.delete(St.signals(s, d)[0], [0, 21]) >= 0).sum() > 15
    # one missing minute at 15:58 leaves everything known
    b = walk(40, 10)
    b[:, 20, 388] = np.nan
    v = St.feature(D.from_arrays(days(40), {"SPY": b}), "SPY", {"feature": "gap_bp"})
    assert np.isfinite(v[1:]).all()


def test_missing_sessions_cannot_stretch_a_one_day_figure_across_the_gap():
    S = 60
    b = walk(S, 11)
    b[:4, 33:] *= 1.05  # 5% higher after four sessions the store does not hold
    keep = np.r_[0:29, 33:S]
    d = D.from_arrays(np.array(days(S))[keep], {"SPY": b[:, keep]}, vix_prev=np.full(keep.size, 15.0))
    assert D.missing_before(d)[29] == 4 and D.missing_before(d).sum() == 4 and not D.tape(d, "SPY")["prev_ok"][29]
    for f in ("gap_bp", "vix_prev"):
        v = St.feature(d, "SPY", {"feature": f})
        assert np.isnan(v[29]) and np.isfinite(np.delete(v, [0, 29])).all(), f
    assert np.isnan(St.feature(d, "SPY", {"feature": "prev_return_bp"})[30]) and np.isfinite(St.feature(d, "SPY", {"feature": "prev_return_bp"})[32])
    # weekends and exchange holidays are no missing sessions (2017-01-16 is Martin Luther King day)
    ok = D.from_arrays(["2017-01-12", "2017-01-13", "2017-01-17", "2017-01-18"], {"SPY": walk(4, 1)})
    assert D.missing_before(ok).tolist() == [0, 0, 0, 0]


def test_a_broken_session_leaves_the_split_s_average_path_and_the_trailing_windows_alone():
    b = walk(80, 12)
    whole = D.from_arrays(days(80), {"SPY": b.copy()})
    b[:, 70, 31:] = np.nan
    b[0:4, 70, :31] *= 3.0  # and nonsense prices before it stopped
    d = D.from_arrays(days(80), {"SPY": b})
    mask = np.ones(80, bool)
    assert np.allclose(St.drift_baseline(d, "SPY", mask), St.drift_baseline(whole, "SPY", mask & (np.arange(80) != 70)))
    assert np.isfinite(St.atr(d, "SPY", 14)[71]) and np.isfinite(St.feature(d, "SPY", {"feature": "rv", "days": 20})[75])


# ----------------------------------------------------------------------------- what an independent reviewer found in the first version
def test_a_rule_whose_exit_is_due_in_a_halt_keeps_the_days_that_fell_during_it(tmp_path):
    """One session in five falls 4% during a halt over the exit minute. Those trades were taken out of the mean, the stored vector and every p-value."""
    S = 60
    b = flat(S)
    b[:4, :, DUE:] *= 1.001
    b[:4, 4::5, DUE + 8:] *= 0.96
    b[:, 4::5, DUE - 8:DUE + 8] = np.nan
    d, reg = D.from_arrays(days(S), {"SPY": b}), Registry(tmp_path)
    out = St.evaluate(LONG, d, registry=reg, team="t", family="f", trades=True)
    m, net = out["metrics"], np.array([t["net_bp"] for t in out["trades"]], float)
    assert m["trades"] == S and m["mean_bp"] == pytest.approx(net.mean()) and m["mean_bp"] < -60 and m["worst_day_bp"] < -380 and np.isfinite(reg.vector(out)[0]).sum() == S
    assert m["tape"]["delayed_exit"]["trades"] == 12 and m["tape"]["mean_bp_without"] == pytest.approx(net[net > -100].mean()) and m["report"]["net"]["p_one_sided"] > 0.5
    from strata.lab import controls as C
    table = C.outcomes(St.normalise(LONG), d, np.array([15]), np.arange(S))  # the controls meet the same halts at the same prices
    assert np.allclose(table[0, 0], net)


@pytest.mark.parametrize("volume", [0.0, np.nan])
def test_a_feed_that_repeats_its_last_price_with_nothing_traded_has_stopped(tmp_path, volume):
    b = walk(6, 21)
    b[:4, 2, 150:] = b[3, 2, 149]
    b[4, 2, 150:] = volume  # frozen at noon
    b[:4, 3, 200] = b[3, 3, 199]
    b[4, 3, 200] = volume  # one quiet minute
    b[:4, 4, 250:300] = b[3, 4, 249]  # fifty minutes at one price, with trades: a real price
    b[4, 5, 220:260] = volume  # no volume and a moving price: still a price
    m, t, day = evaluated(b, LONG, tmp_path)
    assert t[day[2]]["status"] == "unresolved" and t[day[2]]["last_min"] == 149 and m["trades"] == 5
    assert [t[day[i]]["status"] for i in (0, 1, 3, 4, 5)] == ["clean", "clean", "tolerated", "clean", "clean"]
    d = D.from_arrays(days(6), {"SPY": b})
    assert D.tape(d, "SPY")["last"][2] == 149 and np.isnan(St.daily_from_minutes(d, "SPY")["close"][2]) and not D.tape(d, "SPY")["prev_ok"][3]
    # whether a minute counts is known when it has passed: nothing later changes it
    cut = b.copy()
    cut[:, 2, 180:] = np.nan
    assert np.array_equal(D.tape(D.from_arrays(days(6), {"SPY": cut}), "SPY")["valid"][2, :180], D.tape(d, "SPY")["valid"][2, :180])


def test_many_small_holes_are_a_thin_tape_not_a_tolerated_one(tmp_path):
    """Five minutes in six are missing, never more than five in a row: a stop hit in one of them cannot be seen."""
    b = walk(6, 22)
    b[:, 2, np.arange(M) % 6 != 0] = np.nan
    b[:, 3, 40:200:10] = np.nan  # 16 single minutes of 345: under a twentieth
    m, t, day = evaluated(b, LONG, tmp_path)
    assert [t[x]["status"] for x in day] == ["clean", "clean", "thin", "tolerated", "clean", "clean"] and m["trades"] == 6
    assert m["tape"]["thin"] == {"trades": 1, "dates": [day[2]]} and m["tape"]["missing_minutes"]["missing"] == t[day[2]]["missing_minutes"] + 16 and t[day[2]]["missing_minutes"] > 280
    assert m["tape"]["mean_bp_without"] == pytest.approx(np.mean([t[x]["net_bp"] for x in day if x != day[2]]))


def test_a_session_that_starts_late_is_not_a_clean_one(tmp_path):
    b = walk(6, 23)
    b[:, 2, :10] = np.nan
    b[:, 3, :3] = np.nan
    m, t, day = evaluated(b, LONG, tmp_path)
    assert t[day[2]]["status"] == "late_start" and t[day[3]]["status"] == "clean" and m["tape"]["late_start"] == {"trades": 1, "dates": [day[2]]} and m["trades"] == 6


def test_a_bar_whose_high_is_below_its_low_is_no_price(tmp_path):
    b = walk(4, 24)
    b[1, 1, 100:140], b[2, 1, 100:140] = b[2, 1, 100:140] * 0.97, b[1, 1, 100:140] * 1.03
    m, t, day = evaluated(b, LONG, tmp_path)
    assert t[day[1]]["status"] == "held_through_hole" and t[day[1]]["missing_minutes"] == 40 and m["tape"]["clean"] == 3
