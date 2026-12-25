"""The owner's own diagnostic of merged V14 (appendix A of the V15 brief), claim by claim. Each test shows one thing the old lab let through, and beside it a clean
control that must still work, so that a lab that refuses everything would fail here. Made-up bars, a temporary registry, no holdout: no figure describes a market.

The market of the diagnostic: forty sessions flat at 100 whose very last minute closes at 101 on every second day and at 99 on the others. Nothing before 15:59 says
which, so a rule entered at 09:35 that wins every time has read the future, and one that has not wins as often as it loses (less its costs of 1 bp)."""
from __future__ import annotations

import numpy as np
import pytest

from strata.core import calendar as cal
from strata.lab import data as D
from strata.lab import evidence15 as E15
from strata.lab import leaderboard as LB
from strata.lab import options as LO
from strata.lab import protocol as P
from strata.lab import strategy as St
from strata.lab.registry import Registry

N, M = 40, D.MINUTES
UP = np.arange(N) % 2 == 0
DAYS = [str(d) for d in np.busday_offset("2019-01-02", np.arange(N), roll="forward")]


def bars() -> np.ndarray:
    b = np.full((5, N, M), 100.0)
    b[3, :, -1] = np.where(UP, 101, 99)
    b[1, :, -1], b[2, :, -1] = np.maximum(b[3, :, -1], 100), np.minimum(b[3, :, -1], 100)
    return b


@pytest.fixture()
def flat():
    return D.from_arrays(DAYS, {"SPY": bars()}, label="SYNTHETIC appendix A")


@pytest.fixture()
def reg(tmp_path):
    return Registry(tmp_path / "lab")


def custom(name, exit_="eod"):
    return {"symbol": "SPY", "entry": {"type": "custom", "name": name, "params": {}}, "exit": {"at": exit_}}


@St.register_signal("appendix_a_daily")
def _daily(x, symbol, params):
    return np.full(len(x), 5), np.where(x.symbols[symbol].daily[3] > 100, 1, -1)  # today's close, from the daily figures


@St.register_signal("appendix_a_minute")
def _minute(x, symbol, params):
    return np.full(len(x), 5), np.where(x.symbols[symbol].close[:, 389] > 100, 1, -1)  # the same, from the minutes


@St.register_signal("appendix_a_yesterday")
def _yesterday(x, symbol, params):
    c = x.symbols[symbol].daily[3]
    return np.full(len(x), 5), np.where(np.r_[100.0, c[:-1]] > 100, 1, -1)  # clean: yesterday's close, from the same daily figures


@St.register_signal("appendix_a_so_far")
def _so_far(x, symbol, params):
    return np.full(len(x), 5), np.where(x.symbols[symbol].close[:, 4] >= 100, 1, -1)  # clean: the last closed minute, from the same minutes


PEEK_AND_CLEAN = [pytest.param("appendix_a_daily", "appendix_a_yesterday", id="the daily close"), pytest.param("appendix_a_minute", "appendix_a_so_far", id="the last minute")]


# ----------------------------------------------------------------------------- a signal that reads the close of its own day
@pytest.mark.parametrize("peek, clean", PEEK_AND_CLEAN)
def test_a_signal_that_reads_todays_close_is_refused_alone(flat, reg, peek, clean):
    """Merged V14 passed the daily one with a win rate of 1.0 (`daily_canary single ok`): its check changed the minutes and not the daily figures."""
    with pytest.raises(P.ProtocolError, match="it reads the future|reads the future"):
        St.evaluate(custom(peek), flat, registry=reg, team="t", family="f")
    row = reg.rows()[-1]
    assert row["status"] == "failed" and "metrics" not in row and row["lookahead_check"]["audited"] is True and row["lookahead_check"]["passed"] is False
    assert np.isnan(np.asarray(reg.vector(row), float)).all() and LB.lookahead_of(reg, row)[0] is False
    v = E15.verdict(reg, row["id"])  # and it says why there are no figures, not that the evidence is thin
    assert v["verdict"] == "failed a look-ahead check" and "before any figure" in v["reasons"][0] and v["splits"] == {}
    ok = St.evaluate(custom(clean), flat, registry=reg, team="t", family="g")  # clean control: figures of the same kind, read when they are known
    assert ok["status"] == "ok" and ok["lookahead_check"]["passed"] is True and ok["metrics"]["trades"] == N and ok["metrics"]["win_rate"] < 1


@pytest.mark.parametrize("peek, clean", PEEK_AND_CLEAN)
def test_a_signal_that_reads_todays_close_is_refused_in_a_grid(flat, reg, peek, clean):
    """Merged V14 ran grids without any check (`daily_canary grid [('ok', None, 1.0), ...]`, and the same for the minutes)."""
    grid = lambda name, fam: St.evaluate_grid(custom(name), {"entry.params.k": [1, 2]}, flat, registry=reg, team="t", family=fam)["rows"]
    for r in grid(peek, "f"):
        assert r["status"] == "failed" and "metrics" not in r and r["lookahead_check"]["audited"] is True and r["lookahead_check"]["passed"] is False
        assert E15.verdict(reg, r["id"])["verdict"] == "failed a look-ahead check"
    for r in grid(clean, "g"):  # clean control
        assert r["status"] == "ok" and r["lookahead_check"]["kind"] == "replay" and r["lookahead_check"]["passed"] is True and r["metrics"]["win_rate"] < 1
        assert E15.verdict(reg, r["id"])["verdict"] not in ("failed a look-ahead check", "not audited")


def test_a_row_without_a_recorded_check_is_never_read_as_passed(flat, reg):
    """What merged V14 recorded for a grid: no check at all. Such a row reads "not audited", in the class, in the verdict and in words."""
    row = St.evaluate_grid(custom("appendix_a_so_far"), {"entry.params.k": [1]}, flat, registry=reg, team="t", family="g")["rows"][0]
    assert LB.lookahead_of(reg, row)[0] is True and LB.look_ahead_word(row) == "passed"  # clean control: the check is recorded
    old = {k: v for k, v in row.items() if k not in ("id", "time", "vector", "lookahead_check", "signal", "signal_sha", "prev", "hash")}
    other = Registry(reg.path.parent / "old")
    bare = other.record([old], np.asarray(reg.vector(row))[None])[0]
    assert LB.lookahead_of(other, bare)[0] is None and LB.look_ahead_word(bare) == "not audited" and E15.verdict(other, bare["id"])["verdict"] in ("not audited", "insufficient evidence")


# ----------------------------------------------------------------------------- lengths of zero, and figures known after the entry
def moved(flat_bars: np.ndarray) -> D.LabData:
    """The same market, with a first five minutes that rise or fall by 10 bp on days that have nothing to do with the close."""
    b, first = flat_bars.copy(), np.where(np.arange(N) % 4 < 2, 100.1, 99.9)
    b[3, :, 4] = first
    b[1, :, 4], b[2, :, 4] = np.maximum(first, 100), np.minimum(first, 100)
    return D.from_arrays(DAYS, {"SPY": b}, label="SYNTHETIC appendix A, with an opening move")


def test_a_signal_over_zero_minutes_is_refused(flat, reg):
    """`zero_lookback ok 40 1.0`: the "first 0 minutes" were read from the end of the day, and the rule won forty trades of forty."""
    follow = lambda k: {"symbol": "SPY", "entry": {"type": "time", "at": 5}, "direction": "follow", "signal": "first_n", "signal_minutes": k}
    for k in (0, -1, 390):
        with pytest.raises(St.SpecError, match="signal_minutes"):
            St.evaluate(follow(k), flat, registry=reg, team="t", family="f")
    assert reg.count() == 0
    none = St.evaluate(follow(5), flat, registry=reg, team="t", family="f")  # clean control of the diagnostic: nothing moved in five minutes, so nothing is followed
    assert none["status"] == "ok" and none["metrics"]["trades"] == 0
    some = St.evaluate(follow(5), moved(bars()), registry=reg, team="t", family="g")["metrics"]  # and where they did move, the rule trades, and wins as a coin does
    assert some["trades"] == N and 0.4 < some["win_rate"] < 0.6


def test_a_filter_over_zero_minutes_is_refused(flat, reg):
    """`zero_filter ok 20 1.0`: the filter kept the twenty days that were going to rise."""
    keep = lambda k: {"symbol": "SPY", "entry": {"type": "time", "at": 5}, "filters": [{"feature": "first_n_bp", "minutes": k, "min": 1}]}
    with pytest.raises(St.SpecError, match="first_n_bp: minutes is 0"):
        St.evaluate(keep(0), flat, registry=reg, team="t", family="f")
    got = St.evaluate(keep(5), moved(bars()), registry=reg, team="t", family="g", trades=True)  # clean control: the days whose first five minutes rose, whatever came later
    assert [t["date"] for t in got["trades"]] == [d for i, d in enumerate(DAYS) if i % 4 < 2] and got["metrics"]["win_rate"] == 0.5


def test_a_filter_that_is_known_after_a_custom_entry_selects_nothing(flat, reg):
    """`late_filter ok 20 1.0`: a clean signal at 09:35, filtered by the move of the whole day. A clock entry was protected from this, a custom one was not."""
    keep = lambda k: {**custom("appendix_a_so_far"), "filters": [{"feature": "first_n_bp", "minutes": k, "min": 1}]}
    with pytest.raises(St.SpecError, match="minutes is 390"):
        St.evaluate(keep(390), flat, registry=reg, team="t", family="f")
    late = St.evaluate(keep(389), moved(bars()), registry=reg, team="t", family="f")["metrics"]  # a length that is allowed, and known long after the entry: no trade is made on it
    assert late["trades"] == 0 and late["tape"]["inputs_unknown"] == N
    known = St.evaluate(keep(5), moved(bars()), registry=reg, team="t", family="g", trades=True)  # clean control: known at the minute of the entry
    assert [t["date"] for t in known["trades"]] == [d for i, d in enumerate(DAYS) if i % 4 < 2]


# ----------------------------------------------------------------------------- a tape that stops at ten
def test_a_position_whose_tape_stops_before_its_exit_is_not_closed_at_the_end_of_the_day(reg):
    """`incomplete tape ok 40 [... 'exit_min': 30, 'reason': 'eod', 'net_bp': -1.0]`: an exit at 15:30 was made at 10:00 and called the end of the day."""
    rule = {"symbol": "SPY", "entry": {"type": "time", "at": 5}, "exit": {"at": "15:30"}}
    cut = bars()
    cut[:, :, 31:] = np.nan
    out = St.evaluate(rule, D.from_arrays(DAYS, {"SPY": cut}), registry=reg, team="t", family="short", trades=True, full=False)
    m, u = out["metrics"], out["metrics"]["tape"]["unresolved"]
    assert m["trades"] == 0 and "mean_bp" not in m and u["trades"] == N and m["exits"] == {"truncated": N}
    assert all(t["status"] == "unresolved" and t["exit_px"] is None and t["net_bp"] is None and t["last_min"] == 30 for t in out["trades"])
    cls, why = LB.classify(LB.evidence_from(reg, "short", out["id"]))
    assert cls == "Inconclusive" and "exit price" in why[0]  # neither a loss nor a result
    ok = St.evaluate(rule, D.from_arrays(DAYS, {"SPY": bars()}), registry=reg, team="t", family="whole", trades=True, full=False)  # clean control: the same rule on whole sessions
    assert ok["metrics"]["trades"] == N and ok["metrics"]["tape"]["unresolved"]["trades"] == 0 and {(t["reason"], t["exit_min"]) for t in ok["trades"]} == {("time", 360)}


# ----------------------------------------------------------------------------- what the best class says, and what it does not
PASSING = dict(dev_mean_bp=3, dev_trades=200, dev_p=.001, dev_excess_p=.003, placebo_p=.01, lookahead_ok=True, family_p=.02, stable=True, dev_mean_bp_2x=1, val_mean_bp=2, val_p_bh=.01,
               val_years_positive=3, val_trades=101, holdout_mean_bp=.01, holdout_ci=[-3, 4], holdout_trades=31)


def test_a_holdout_that_holds_a_loss_and_a_gain_is_not_evidence_of_a_positive_result():
    """`synthetic passing evidence, CI spanning zero ('Survived historical validation', ...)`: a holdout of 0.01 bp between -3 and +4. The class keeps its name and its old
    meaning and says so wherever it is shown; the verdict of evidence version 15 answers the question the name seems to answer."""
    assert LB.classify(LB.Evidence(**PASSING))[0] == "Survived historical validation" and "not evidence of a positive net value" in LB.CLASS_IS
    assert LB.classify(LB.Evidence(**{**PASSING, "lookahead_ok": None}))[0] == "Inconclusive"  # as the diagnostic builds it, without a look-ahead check
    g = np.random.default_rng(1)
    x = g.normal(0, 1, 200)
    x = (x - x.mean()) / x.std()
    judged = lambda net: E15.judge("holdout", net, net - g.normal(0, 0.5, net.size), unit="bp of the amount traded", meaningful=1.0, audited=True, min_trades=30, benchmark="synthetic")
    wide = judged(0.01 + 25 * x)
    lo, hi = wide["against_zero"]["ci_95"]
    assert lo < -2 and hi > 2 and wide["verdict"] == "insufficient evidence"
    assert judged(6 + 25 * x)["verdict"] == "positive net value"  # clean control: a result whose whole range is above zero, and above its benchmark


def test_one_year_of_options_data_is_not_asked_for_two_positive_years(tmp_path):
    """`(2025-01-02, 2025-12-31) (False, ['positive in 1 validation years ... (needs 2)'])`: the options validation is one calendar year, so no plan could ever pass. It is
    judged by its two half-years, in dollars; a share rule still needs two years. SYNTHETIC trades: no option price is read."""
    first, last = P.SPLITS["options"]["validation"]
    assert first.year == last.year and P.VALIDATION_YEARS_POSITIVE == 2
    ok, why = LB.validation_passed(LB.Evidence(**{**PASSING, "val_years_positive": 1}))
    assert not ok and "needs 2" in why[0] and LB.validation_passed(LB.Evidence(**PASSING)) == (True, [])

    class Engine:
        def __init__(self, second_half):
            self.second_half = second_half

        def tool_run_backtest(self, plan):
            ds = [d.isoformat() for d in cal.trading_days(*LO.split_period("development"))] + [d.isoformat() for d in cal.trading_days(*LO.split_period("validation"))]
            ts = [{"entry_date": d, "pnl": (30.0 if d < f"{last.year}-07-01" or self.second_half else -5.0) + 60.0 * (-1) ** i, "units": 1, "max_loss": 90.0} for i, d in enumerate(ds)
                  if plan["period"]["start"] <= d <= plan["period"]["end"]]
            self.rec = {"_trades": ts, "_unresolved": [], "entries": None, "_raw": None}
            return {"result_id": "r", "status": "confirmed", "figures": {"average_pnl": float(np.mean([t["pnl"] for t in ts])), "total_costs": 4.0 * len(ts), "average_units": 1.0}}

        def load(self, rid):
            return self.rec

        results = property(lambda self: self)
    said = {}
    for name, both in (("both", True), ("one", False)):
        plan = {"kind": "backtest", "symbol": "SPY", "legs": [], "entry": {"at": ["10:00"]}, "exits": {"time": "15:00"}}
        reg = Registry(tmp_path / name)
        dev = LO.run_plan(plan, "development", registry=reg, team="t", family="o", toolkit=Engine(both))
        reg.register_candidate("o", LO.candidate_spec(plan), "t")
        LO.run_plan(plan, "validation", registry=reg, team="t", family="o", toolkit=Engine(both))
        said[name] = LB.validation_passed(LB.evidence_from(reg, "o", dev["id"]))
    assert said["both"] == (True, []) and said["one"][0] is False and "1 of the 2 half-years" in said["one"][1][0]
