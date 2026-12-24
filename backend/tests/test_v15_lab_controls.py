"""The comparisons a rule is judged against must share everything with it but its reason for trading.

An independent check of merged V14 found that the random-entry placebo moved the exit minutes OBSERVED on the real days onto other days, without
replaying the stop and target: a rule that simply buys every session (nothing to time) then differed from "itself on random sessions" because of its own stop.
It also found that the drift baseline of a past session changes when later sessions change. All bars here are SYNTHETIC."""
from __future__ import annotations

import numpy as np
import pytest

from strata.lab import controls as C
from strata.lab import data as D
from strata.lab import protocol as P
from strata.lab import stats as LS
from strata.lab import strategy as St
from strata.lab.registry import Registry

M = D.MINUTES


def days(S: int, start: str = "2017-01-03") -> list[str]:
    return [str(d) for d in np.busday_offset(np.datetime64(start), np.arange(S), roll="forward")]


def walk(S: int, seed: int, vol: float = 0.0008, drift: np.ndarray | float = 0.0) -> np.ndarray:
    r = np.random.default_rng(seed)
    x = r.normal(0, vol, (S, M)) + (np.asarray(drift)[..., None] if np.ndim(drift) else drift) / M
    c = 100 * np.exp(np.cumsum(x, axis=1) + np.cumsum(r.normal(0, 0.005, S))[:, None])
    o = np.concatenate([c[:, :1] * np.exp(r.normal(0, 0.003, (S, 1))), c[:, :-1]], axis=1)
    return np.stack([o, np.maximum(o, c) * 1.0003, np.minimum(o, c) * 0.9997, c, r.integers(100, 5000, (S, M)).astype(float)])


BUY = {"symbol": "SPY", "entry": {"type": "time", "at": "09:35"}, "direction": "long", "exit": {"at": "eod", "stop": {"kind": "pct", "value": 0.3}, "target": {"kind": "pct", "value": 1.5}}}
EXITS = [{"at": "15:00"}, {"at": "eod", "stop": {"kind": "pct", "value": 0.4}}, {"at": "eod", "stop": {"kind": "or_edge", "minutes": 15}}, {"at": "15:30", "target": {"kind": "or", "value": 1, "minutes": 15}},
         {"at": "eod", "trail": {"kind": "atr", "value": 0.4, "days": 5}}, {"at": "14:00", "stop": {"kind": "pct", "value": 0.2}, "target": {"kind": "pct", "value": 0.2}, "trail": {"kind": "pct", "value": 0.15}}]


def table(sp: dict, d, mask=None):
    s = St.normalise(sp)
    mask = np.ones(len(d), bool) if mask is None else mask
    r = St.run(s, d, mask)
    return C.table(s, d, r, mask), r, s


@pytest.fixture(scope="module")
def market():
    nm = np.full(160, M)
    nm[[50, 111]] = 210
    b = walk(160, 5)
    b[:, 70, 40:] = np.nan  # a tape that stops at 10:10
    b[:, 90, 14:40] = np.nan  # a halt over many entries
    return D.from_arrays(days(160), {"SPY": b}, n_minutes=nm)


# ----------------------------------------------------------------------------- the replayed exits
@pytest.mark.parametrize("ex", EXITS)
@pytest.mark.parametrize("entry,direction", [({"type": "or_break", "minutes": 15}, "follow"), ({"type": "time", "at": "10:00"}, "short")])
def test_the_control_makes_the_rule_s_own_trade_on_the_rule_s_own_day(market, ex, entry, direction):
    tb, r, _ = table({**BUY, "entry": entry, "direction": direction, "exit": ex}, market, np.arange(160) >= 20)
    assert tb["actual"].size > 100 and np.allclose(tb["net"][tb["k"], tb["j"], tb["i"]], tb["actual"], rtol=0, atol=1e-9)


@pytest.mark.parametrize("ex", EXITS)
def test_every_cell_of_the_table_is_what_a_clock_rule_with_the_same_exits_makes_there(market, ex):
    """Against an independent path: the same minute and direction written as a rule of its own and run through the evaluator's `run`."""
    tb, _, s = table({**BUY, "entry": {"type": "or_break", "minutes": 15}, "direction": "follow", "exit": ex}, market)
    rng = np.random.default_rng(1)
    for k in rng.choice(tb["minutes"].size, 4, replace=False):
        for j, side in enumerate(("long", "short")):
            r = St.run(St.normalise({**BUY, "entry": {"type": "time", "at": int(tb["minutes"][k])}, "direction": side, "exit": ex}), market, np.ones(160, bool))
            assert np.allclose(tb["net"][k, j], r["net"][1.0], rtol=0, atol=1e-9, equal_nan=True)


def test_a_rule_with_nothing_to_time_equals_its_placebo_whatever_its_stop_does():
    """It buys every session. Any session drawn at random is one it bought: the honest answer is "no better than itself" (it was p = 0.067)."""
    d = D.from_arrays(days(300), {"SPY": walk(300, 1)})
    s = St.normalise(BUY)
    mask = np.ones(300, bool)
    r = St.run(s, d, mask)
    assert (r["ex"]["reason"][0] == 1).sum() > 60  # the stop matters
    pl = LS.placebo(LS.placebo_inputs(d, s, r, mask))
    assert pl["p"] == 1.0 and pl["placebo_mean_bp"] == pytest.approx(float(np.nanmean(r["net"][1.0]))) and pl["draws"] == P.PLACEBO_DRAWS
    c = C.policy_controls(C.table(s, d, r, mask))
    assert 0.3 < c["matched_entries"]["p"] < 0.7 and c["matched_entries"]["mean_bp"] == pytest.approx(c["rule_mean_bp"], abs=1.0)
    assert c["always_long"]["mean_bp"] == pytest.approx(c["rule_mean_bp"]) and c["always_long"]["rule_minus_mean_bp"] == pytest.approx(0) and c["always_long"]["p"] == 1.0


def test_a_clock_rule_on_complete_sessions_keeps_the_placebo_it_had():
    """The older input form (prices, entry minute, exit minute) and the replay agree where there is no stop, target or trail to replay."""
    d = D.from_arrays(days(200), {"SPY": walk(200, 2)})
    s = St.normalise({**BUY, "entry": {"type": "time", "at": "10:30"}, "direction": "follow", "signal": "first_n", "signal_minutes": 60, "filters": [{"feature": "gap_bp", "min": 0}], "exit": {"at": "14:00"}})
    mask = np.ones(200, bool)
    r = St.run(s, d, mask)
    t = np.isfinite(r["net"][1.0])
    old = {"px": St.minute_prices(d, "SPY"), "entry": r["ex"]["entry_min"][t], "exit": r["ex"]["exit_min"][0][t], "dir": r["ex"]["direction"][t], "cost_bp": P.COST_BP["SPY"], "actual": float(r["net"][1.0][t].mean())}
    a, b = LS.placebo(old), LS.placebo(LS.placebo_inputs(d, s, r, mask))
    assert a["p"] == b["p"] and a["placebo_mean_bp"] == pytest.approx(b["placebo_mean_bp"]) and a["placebo_95"] == pytest.approx(b["placebo_95"])


# ----------------------------------------------------------------------------- what each control says
def test_always_long_and_always_short_are_the_same_clock_and_exits_in_every_eligible_session(market):
    sp = {**BUY, "direction": "follow", "signal": "gap", "filters": [{"feature": "gap_bp", "min": 10}]}
    tb, r, _ = table(sp, market)
    c = C.policy_controls(tb)
    for side in ("long", "short"):
        net = St.run(St.normalise({**BUY, "direction": side}), market, np.ones(160, bool))["net"][1.0]
        assert c[f"always_{side}"]["mean_bp"] == pytest.approx(float(np.nanmean(net))) and c[f"always_{side}"]["sessions"] == int(np.isfinite(net).sum())
        mine = np.isfinite(r["net"][1.0])
        assert c[f"always_{side}"]["same_entries_mean_bp"] == pytest.approx(float(np.nanmean(net[mine])))
    # the session whose tape stops: the long was stopped out before that, the short has no exit price. It counts for the side that has a result
    assert (c["always_long"]["sessions"], c["always_short"]["sessions"], c["eligible_sessions"], c["split_sessions"]) == (160, 159, 160, 160)
    assert 0 < c["trades"] < 100


def test_a_signal_that_knows_something_beats_every_control_and_p_is_never_zero():
    S = 400
    side = np.random.default_rng(3).choice([-1, 1], S)
    b = walk(S, 6, drift=0.04 * side)
    d = D.from_arrays(days(S), {"SPY": b})
    sp = {**BUY, "entry": {"type": "time", "at": "10:30"}, "direction": "follow", "signal": "first_n", "signal_minutes": 60, "exit": {"at": "eod", "stop": {"kind": "pct", "value": 1.0}}}
    tb, _, _ = table(sp, d)
    c = C.policy_controls(tb, draws=500)
    assert c["rule_mean_bp"] > 15
    for k in ("matched_entries", "random_direction"):
        assert c[k]["p"] == 1 / 501 and c[k]["draws"] == 500
    assert c["always_long"]["p"] < 0.01 and c["always_short"]["p"] < 0.01
    assert LS.placebo(LS.placebo_inputs(d, *_spec_run(sp, d)), draws=200)["p"] == 1 / 201


def _spec_run(sp, d):
    s, mask = St.normalise(sp), np.ones(len(d), bool)
    return s, St.run(s, d, mask), mask


def test_in_a_market_that_only_rises_being_long_is_no_skill():
    """Always long earns the drift, so a rule that is long on random days beats a coin, but not `matched_entries` or `always_long`."""
    S = 400
    d = D.from_arrays(days(S), {"SPY": walk(S, 7, drift=0.006)})
    St.register_signal("v15_some_days")(lambda dd, sym, p: (np.where(np.random.default_rng(1).random(len(dd)) < 0.4, 30, -1), np.ones(len(dd), int)))
    c = C.policy_controls(table({**BUY, "entry": {"type": "custom", "name": "v15_some_days"}, "exit": {"at": "eod"}}, d)[0])
    assert c["rule_mean_bp"] > 30 and c["random_direction"]["p"] < 0.01 and c["always_short"]["p"] < 0.01
    assert c["matched_entries"]["p"] > 0.05 and c["always_long"]["p"] > 0.05


def test_the_controls_hold_their_level_when_there_is_no_edge():
    """Eighty markets without an edge: each one-sided p is below 0.1 in roughly one market in ten, not more than twice that."""
    low = {k: 0 for k in ("matched_entries", "random_direction", "always_long", "placebo")}
    for seed in range(80):
        d = D.from_arrays(days(120), {"SPY": walk(120, 1000 + seed)})
        sp = {**BUY, "entry": {"type": "time", "at": "10:00"}, "direction": "follow", "signal": "first_n", "signal_minutes": 30, "filters": [{"feature": "gap_bp", "min": 0}]}
        s, r, mask = _spec_run(sp, d)
        pi = LS.placebo_inputs(d, s, r, mask)
        c = C.policy_controls(pi["table"], draws=199)
        for k in ("matched_entries", "random_direction", "always_long"):
            low[k] += c[k]["p"] <= 0.1
        low["placebo"] += LS.placebo(pi, draws=199)["p"] <= 0.1
    assert all(1 <= v <= 16 for v in low.values()), low


def test_blocks_widen_the_control_when_neighbouring_sessions_move_together():
    """Regimes of about twenty sessions: single draws understate how much a run of trades can differ by luck."""
    S = 400
    regime = np.repeat(np.random.default_rng(4).choice([-1, 1], S // 20), 20) * 0.01
    d = D.from_arrays(days(S), {"SPY": walk(S, 8, drift=regime)})
    s, r, mask = _spec_run({**BUY, "exit": {"at": "eod"}, "filters": [{"feature": "gap_bp", "min": 0}]}, d)
    tb = C.table(s, d, r, mask)
    width = lambda x: x[1] - x[0]
    single, blocks = C.policy_controls(tb, block=1.0)["matched_entries"]["range_95"], C.policy_controls(tb, block=20.0)["matched_entries"]["range_95"]
    assert width(blocks) > 1.3 * width(single)


def test_an_unresolved_or_impossible_trade_is_no_outcome_for_a_control_either(market):
    tb, _, s = table({**BUY, "exit": {"at": "15:00"}}, market)
    assert np.isnan(tb["net"][:, :, 70]).all()  # the tape stops at 10:10 and the exit is due at 15:00
    late = C.outcomes(s, market, np.array([5, 20, 209, 210, 380]), np.arange(160))
    assert late[1, 0, 90] == C.outcomes(s, market, np.array([40]), np.array([90]))[0, 0, 0] and np.isfinite(late[0, :, 90]).all()  # 09:50 is in the halt: filled at its first bar, as the rule's own trade would be
    assert np.isnan(late[3, :, 50]).all() and np.isfinite(late[2, :, 50]).all()  # the shortened session is over at minute 210
    assert np.isnan(late[4]).all()  # 15:50 is after the exit
    rng = St.normalise({**BUY, "entry": {"type": "time", "at": "10:00"}, "exit": {"at": "eod", "stop": {"kind": "or_edge", "minutes": 30}}})
    assert np.isnan(C.outcomes(rng, market, np.array([29]), np.arange(160))).all() and np.isfinite(C.outcomes(rng, market, np.array([30]), np.arange(40))).all()


def test_controls_of_the_stored_history_go_through_the_recording_evaluator_only(market):
    d = D.LabData(market.dates, market.n_minutes, market.vix_prev, market.symbols, "0123456789abcdef", {})
    with pytest.raises(P.ProtocolError):
        C.outcomes(St.normalise(BUY), d, np.array([5]), np.arange(10))
    later = D.from_arrays(days(20, "2022-01-03"), {"SPY": walk(20, 1)})
    with pytest.raises(P.ProtocolError):
        C.outcomes(St.normalise(BUY), later, np.array([5]), np.arange(20))


def test_two_trades_are_needed_and_the_same_seed_gives_the_same_answer(market):
    tb, _, _ = table({**BUY, "filters": [{"feature": "gap_bp", "min": 1e5}]}, market)
    assert C.policy_controls(tb)["matched_entries"] is None and C.random_entries(tb) == {"p": None, "draws": 0}
    tb, _, _ = table(BUY, market)
    assert C.policy_controls(tb) == C.policy_controls(tb) and C.policy_controls(tb, seed=1) != C.policy_controls(tb, seed=2)


# ----------------------------------------------------------------------------- the drift baseline
def test_the_trailing_drift_of_a_session_uses_earlier_sessions_only_and_the_whole_split_one_does_not():
    S = 200
    a, b = walk(S, 9), walk(S, 9)
    b[0:4, 150:] *= np.linspace(1, 1.05, M)  # only the last fifty sessions differ
    da, db = D.from_arrays(days(S), {"SPY": a}), D.from_arrays(days(S), {"SPY": b})
    x, y = St.drift_trailing(da, "SPY"), St.drift_trailing(db, "SPY")
    assert np.array_equal(x[:151], y[:151], equal_nan=True) and not np.allclose(x[160], y[160])
    assert np.isnan(x[: St.BASELINE_MIN_SESSIONS]).all() and np.isfinite(x[St.BASELINE_MIN_SESSIONS:]).all()
    px = np.concatenate([a[0], a[3][:, -1:]], axis=1)
    assert np.allclose(x[100], np.log(px[:100] / a[0][:100, :1]).mean(axis=0))
    s = St.normalise(BUY)
    mask = np.ones(S, bool)
    ra, rb = St.run(s, da, mask), St.run(s, db, mask)
    assert np.array_equal(ra["excess_trailing"][:150], rb["excess_trailing"][:150], equal_nan=True)
    assert not np.allclose(ra["excess"][:150], rb["excess"][:150])  # the whole split's average is a description, not something known at the time


def test_a_full_evaluation_says_which_baseline_each_figure_uses_and_carries_the_controls(tmp_path):
    d = D.from_arrays(days(200), {"SPY": walk(200, 10)})
    out = St.evaluate(BUY, d, registry=Registry(tmp_path), team="t", family="f")["metrics"]
    assert out["excess_trailing_trades"] == 140 and np.isfinite(out["excess_trailing_mean_bp"]) and "earlier sessions only" in out["report"]["excess_trailing"]["basis"]
    assert set(out["controls"]) >= {"matched_entries", "random_direction", "always_long", "always_short", "method", "eligible_sessions"} and out["report"]["placebo"]["exits"] == "replayed"
    quick = St.evaluate(BUY, d, registry=Registry(tmp_path / "q"), team="t", family="f", full=False)["metrics"]
    assert "controls" not in quick and quick["excess_trailing_mean_bp"] == out["excess_trailing_mean_bp"]
