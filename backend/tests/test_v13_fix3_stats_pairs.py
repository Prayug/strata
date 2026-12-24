"""V13 fix 3 (review findings S2, S6, S7): the paired comparison of two backtests whose positions overlap, the engine's
standard error of the average trade, and the optimizer's score for a configuration with too few trades.

All data is SYNTHETIC: driftless random walks generated here, or hand-made values and metrics.
- S2: `compare.paired` ran a plain t-test over per-entry-session differences; with positions held across later entries it
  called a no-difference pair unlikely to be chance in 38% (hold 5) and 53% (hold 10) of histories. It now takes the overlap
  of the two strategies' trades (`pair_lag`) and uses the Hansen-Hodrick test of `stats.session_mean_interval`.
- S6: `expectancy_std_err` was the independent-trades figure beside a per-session t-stat; it is now the same per-session one.
- S7: one winning trade scored the cap of 1000 inside the search; the cap now needs at least `min_trades` trades.
"""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest

from strata.analytics import metrics as M
from strata.optimize import optimizer as O
from strata.plan import compare as C
from strata.plan import stats as PS
from tests.test_v12_compare import _record, _trade


def _days(n: int) -> list[str]:
    out, d = [], date(2015, 1, 5)
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def _held(days: list[str], pnls: list[float], hold: int, every: int = 1) -> list[dict]:
    return [{"entry_date": days[i], "exit_date": days[i + hold], "exit_time": days[i + hold], "pnl": pnls[i]} for i in range(0, len(pnls), every)]


def test_session_mean_interval_is_the_hansen_hodrick_test_by_hand():
    """24 hand-made values, lag 1. By hand: mean 16/24 = 0.666667; gamma0 = 2.888889, gamma1 = -1.268519; variance
    gamma0 + 2 gamma1 = 0.351852; standard error sqrt(0.351852 / 23) = 0.123685; 12 stretches, t(11, 0.975) = 2.2009852;
    interval [0.394438, 0.938895]; t 5.390049, two-sided p 0.00021996."""
    xs = [3, -1, 2, 0, 1, -2, 4, 1, -3, 2, 0, 1, 2, -1, 1, 3, -2, 0, 1, 2, -1, 0, 2, 1]
    r = PS.session_mean_interval([float(x) for x in xs], 1)
    assert r["periods"] == 12 and r["standard_error"] == pytest.approx(0.123685, abs=1e-6)
    assert r["low"] == pytest.approx(0.394438, abs=1e-6) and r["high"] == pytest.approx(0.938895, abs=1e-6)
    assert r["t"] == pytest.approx(5.390049, abs=1e-6) and r["p_value"] == pytest.approx(0.00021996, rel=1e-4)
    short = PS.session_mean_interval([float(x) for x in xs[:23]], 1)  # 11 stretches: no test
    assert short["p_value"] is None and "11 non-overlapping stretches" in short["withheld"]
    plain = PS.session_mean_interval([float(x) for x in xs], 0)  # lag 0: the ordinary t-test
    mi = PS.mean_interval([float(x) for x in xs])
    assert plain["standard_error"] == pytest.approx(mi["standard_error"]) and plain["p_value"] == pytest.approx(mi["p_value"])


def test_pair_lag_counts_later_shared_sessions_a_position_was_open_on():
    days = _days(40)
    a = _held(days, [1.0] * 30, 5)               # held 5 sessions, an entry every session
    b = _held(days, [1.0] * 30, 1)
    assert C.pair_lag(a, b) == 5
    every3 = _held(days, [1.0] * 30, 5, every=3)  # entries 3 sessions apart, held 5: one later entry is still open
    assert C.pair_lag(every3, every3) == 1
    assert C.pair_lag([{"entry_date": d, "pnl": 1.0} for d in days], [{"entry_date": d, "pnl": 2.0} for d in days]) == 0


def test_a_no_difference_pair_of_overlapping_positions_is_called_unlikely_to_be_chance_about_five_percent_of_the_time():
    """SYNTHETIC null: A holds 5 sessions, entered every session, on a driftless walk; B is the same position at half size plus
    noise. The true mean difference is 0. 200 histories of 250 sessions. Before: 38% (lag ignored)."""
    rng = np.random.default_rng(5)
    days = _days(260)
    sims, called, ignored = 200, 0, 0
    for _ in range(sims):
        c = np.r_[0, np.cumsum(rng.standard_normal(255))]
        pa = [float(c[i + 5] - c[i]) for i in range(250)]
        ta = _held(days, pa, 5)
        tb = _held(days, [0.5 * x + float(rng.standard_normal() * 0.05) for x in pa], 5)
        a = C.per_session([{"date": t["entry_date"], "pnl": t["pnl"]} for t in ta])
        b = C.per_session([{"date": t["entry_date"], "pnl": t["pnl"]} for t in tb])
        pr = C.paired(a, b, lag=C.pair_lag(ta, tb))
        assert pr["lag"] == 5 and pr["method"] == "hansen_hodrick" and pr["sign_p_value"] is None
        called += "unlikely to be chance alone" in pr["verdict"]
        ignored += PS.mean_interval([a[d] - b[d] for d in sorted(set(a) & set(b))])["p_value"] < 0.05  # the old test, lag ignored
    assert ignored / sims > 0.25  # the defect
    assert called / sims <= 0.10, called


def test_the_comparison_page_passes_the_overlap_to_each_pair_and_says_so():
    rng = np.random.default_rng(8)
    days = _days(130)
    c = np.r_[0, np.cumsum(rng.standard_normal(130))]
    # held 5 sessions: closed on the fifth later session, after that session's entries (entry and exit moments in session order)
    held = [{"exit_time": days[i + 5] + "T15:30:00-05:00", "entry_ts": 1_420_000_000 + i * 86400, "exit_ts": 1_420_000_000 + (i + 5) * 86400 + 3600}
            for i in range(120)]
    ta = [_trade(i + 1, days[i], float(c[i + 5] - c[i]), **held[i]) for i in range(120)]
    tb = [_trade(i + 1, days[i], float(0.5 * (c[i + 5] - c[i]) + rng.normal(0, 0.1)), **held[i]) for i in range(120)]
    v = C.view([_record("a", ta), _record("b", tb)])
    p = v["pairs"][0]
    assert p["lag"] == 5 and p["method"] == "hansen_hodrick" and p["sign_p_value"] is None
    assert any("Hansen-Hodrick" in n for n in v["notes"])
    # 120 shared sessions over lag 5 give 20 stretches: a test is given
    assert p["p_value"] is not None and p["interval_95"] is not None


def test_a_pair_with_too_few_separate_stretches_gets_no_chance_figure_and_says_why():
    days = _days(80)
    rng = np.random.default_rng(1)
    pa = [float(x) for x in rng.normal(0, 1, 60)]
    ta, tb = _held(days, pa, 10), _held(days, [x + 1.0 + float(rng.normal(0, 0.1)) for x in pa], 10)
    a, b = C.per_session([{"date": t["entry_date"], "pnl": t["pnl"]} for t in ta]), C.per_session([{"date": t["entry_date"], "pnl": t["pnl"]} for t in tb])
    pr = C.paired(a, b, lag=C.pair_lag(ta, tb))  # 60 sessions // 11 = 5 stretches
    assert pr["p_value"] is None and pr["interval_95"] is None and pr["sign_p_value"] is None
    assert "No range or chance figure is given" in pr["verdict"] and "positions stay open" in pr["verdict"] and "chance alone" not in pr["verdict"]


def test_the_engine_standard_error_of_the_average_trade_is_the_one_its_t_stat_uses():
    """SYNTHETIC: 60 sessions x 5 entries that move together. Before: expectancy_std_err 5.28 (independent trades) beside a
    t-stat of -0.73 that implies 11.89."""
    rng = np.random.default_rng(1)
    days = [date.fromisoformat(d) for d in _days(60)]
    trades = []
    for d in days:
        x = float(rng.standard_normal() * 100)
        for _ in range(5):
            trades.append({"pnl": x + float(rng.standard_normal()), "entry_date": d.isoformat(), "exit_time": d.isoformat() + "T15:59:00-05:00",
                           "max_risk": 500.0, "return_on_risk": 0.0, "holding_minutes": 60, "commissions": 0.0, "slippage": 0.0, "mfe": 0.0,
                           "mae": 0.0, "flags": []})
    eq = 100_000 + np.cumsum([sum(t["pnl"] for t in trades if t["entry_date"] == d.isoformat()) for d in days])
    daily = pl.DataFrame({"date": days, "equity": eq, "bp_used": [0.0] * 60, "open_positions": [0] * 60, "benchmark": [100.0] * 60})
    m = M.compute_metrics(trades, daily, 100_000.0)
    assert m["t_stat_method"] == "sessions"
    assert m["expectancy"] / m["expectancy_std_err"] == pytest.approx(m["t_stat"])
    naive = np.std([t["pnl"] for t in trades], ddof=1) / np.sqrt(len(trades))
    assert m["expectancy_std_err"] > 2 * naive


def test_the_optimizer_cap_needs_at_least_the_minimum_number_of_trades():
    one = {"ok": True, "metrics": {"profit_factor": None, "trades": 1, "net_pnl": 5.0, "calmar": None, "max_drawdown": 0, "cagr": 0.0001}}
    forty = {"ok": True, "metrics": {"profit_factor": None, "trades": 40, "net_pnl": 2000.0, "calmar": None, "max_drawdown": 0.0, "cagr": 0.13}}
    good = {"ok": True, "metrics": {"profit_factor": 3.0, "trades": 20, "net_pnl": 400.0, "calmar": 4.0, "max_drawdown": -0.05, "cagr": 0.2}}
    for obj in ("profit_factor", "calmar"):
        assert O.objective_value(one, obj, 30) == -np.inf
        assert O.objective_value(forty, obj, 30) == O.UNBOUNDED_SCORE
        assert O.objective_value(good, obj, 30) == good["metrics"][obj]  # a finite score is the search's, whatever the trades
        assert O.objective_value(one, obj, 0) == O.UNBOUNDED_SCORE  # one trade is at least one
