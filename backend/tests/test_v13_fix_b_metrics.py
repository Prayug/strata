"""Engine-result metrics (strata.analytics.metrics) measured from the capital the account started with.

Hand-built, synthetic accounts. The engine's daily frame holds the account AFTER each session; the starting capital is not
one of its rows, so the drawdown has to start its peak at the capital, and CAGR covers every session of the test."""
from datetime import date

import numpy as np
import polars as pl
import pytest


def _daily(equity: list[float]) -> pl.DataFrame:
    n = len(equity)
    days = [date.fromordinal(date(2024, 1, 2).toordinal() + i) for i in range(n)]
    return pl.DataFrame({"date": days, "equity": equity, "bp_used": [0.0] * n, "open_positions": [0] * n,
                         "benchmark": [1.0] * n, **{g: [0.0] * n for g in ("delta", "gamma", "theta", "vega")}, "vix": [20.0] * n})


def test_drawdown_counts_the_fall_from_the_starting_capital():
    from strata.analytics.metrics import compute_metrics, series_payload
    daily = _daily([95_000.0, 94_000.0, 96_000.0, 97_000.0, 96_500.0])
    m = compute_metrics([], daily, 100_000.0)
    assert m["max_drawdown"] == pytest.approx(-0.06)
    assert m["max_drawdown_dollars"] == pytest.approx(-6_000.0)
    assert m["longest_drawdown_sessions"] == 5
    s = series_payload([], daily, 100_000.0, rf=0.0)
    assert s["drawdown"] == pytest.approx([-0.05, -0.06, -0.04, -0.03, -0.035])


def test_an_account_that_only_lost_has_a_drawdown_and_a_calmar():
    from strata.analytics.metrics import compute_metrics
    m = compute_metrics([], _daily([99_546.0, 99_546.0, 99_546.0]), 100_000.0)
    assert m["max_drawdown"] == pytest.approx(-0.00454)
    assert m["max_drawdown_dollars"] == pytest.approx(-454.0)
    assert m["calmar"] is not None and m["calmar"] < 0


def test_drawdown_without_a_starting_capital_is_unchanged():
    from strata.analytics.metrics import drawdown
    dd, mdd, longest = drawdown(np.array([100.0, 90.0, 110.0]))
    assert mdd == pytest.approx(-0.1) and longest == 1 and dd[0] == 0.0


def test_cagr_annualises_over_the_sessions_tested():
    from strata.analytics.metrics import TRADING_DAYS, compute_metrics
    n = TRADING_DAYS
    eq = list(np.linspace(100_000.0 * 2 ** (1 / n), 200_000.0, n))
    days = [date.fromordinal(date(2023, 1, 2).toordinal() + i) for i in range(n)]  # calendar days: 251 apart, not 365
    daily = pl.DataFrame({"date": days, "equity": eq, "bp_used": [0.0] * n, "open_positions": [0] * n, "benchmark": [1.0] * n, **{g: [0.0] * n for g in ("delta", "gamma", "theta", "vega")}, "vix": [20.0] * n})
    m = compute_metrics([], daily, 100_000.0)
    assert m["years"] == pytest.approx(1.0)
    assert m["cagr"] == pytest.approx(1.0)


def test_rolling_and_monte_carlo_sharpe_subtract_the_risk_free_rate_as_the_headline_does():
    from strata.analytics.metrics import compute_metrics, series_payload
    from strata.analytics.montecarlo import block_bootstrap
    rng = np.random.default_rng(4)
    n, rf = 504, 0.04
    rets = (1 + rf) ** (1 / 252) - 1 + rng.normal(0, 0.008 / np.sqrt(252), n)   # earns the risk-free rate, nothing more (synthetic)
    rets -= rets.mean() - ((1 + rf) ** (1 / 252) - 1)
    eq = list(100_000.0 * np.cumprod(1 + rets))
    days = [date.fromordinal(date(2022, 1, 3).toordinal() + i) for i in range(n)]
    daily = pl.DataFrame({"date": days, "equity": eq, "bp_used": [0.0] * n, "open_positions": [0] * n, "benchmark": [1.0] * n,
                          **{g: [0.0] * n for g in ("delta", "gamma", "theta", "vega")}, "vix": [20.0] * n})
    assert abs(compute_metrics([], daily, 100_000.0, rf)["sharpe"]) < 1e-6
    rolling = [x for x in series_payload([], daily, 100_000.0, rf=rf, risk_free=rf)["rolling_sharpe"] if x is not None]
    assert abs(float(np.median(rolling))) < 1.0          # it was +5.5 without the rate
    mc = block_bootstrap(list(rets), 100_000.0, 2000, 10, 7, risk_free=rf)
    assert abs(mc["sharpe"]["p50"]) < 1.0 and 0.3 < mc["prob_sharpe_below_0"] < 0.7


def test_the_engine_t_stat_of_trades_entered_together_uses_the_session_sums():
    from strata.analytics.metrics import compute_metrics
    from strata.plan import stats as PS
    rng = np.random.default_rng(5)
    trades = []
    for i in range(40):
        common = float(rng.normal(5, 50))
        for k in range(3):   # three entries a session that share the session's move (synthetic)
            trades.append({"pnl": common + float(rng.normal(0, 5)), "entry_date": f"2024-{1 + i // 20:02d}-{1 + i % 20:02d}",
                           "entry_ts": i * 86400 + k * 60, "exit_ts": i * 86400 + 20000, "max_risk": 100, "return_on_risk": None,
                           "holding_minutes": 30, "commissions": 0, "slippage": 0, "mfe": 0, "mae": 0, "flags": []})
    m = compute_metrics(trades, _daily([100_000.0 + 10 * i for i in range(40)]), 100_000.0)
    assert m["t_stat_method"] == "sessions" and m["t_stat"] == pytest.approx(PS.trade_mean_interval(trades)["t"])
