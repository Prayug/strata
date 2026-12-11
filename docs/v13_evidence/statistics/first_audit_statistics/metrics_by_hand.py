"""strata.analytics.metrics.compute_metrics on a hand-built account (synthetic), every figure against a hand calculation.

Account: starts at $100,000. End-of-day equity over five sessions: 95,000  94,000  96,000  97,000  96,500.
The account never gets back to its starting $100,000, so by hand:
  largest fall from the highest value so far = 100,000 -> 94,000 = -6.0% (-$6,000), and it is under water on all 5 sessions.
"""
import math
from datetime import date

import numpy as np
import polars as pl

from strata.analytics import metrics as M

BAD = []


def chk(name, got, want, tol=1e-9):
    ok = (got is None and want is None) or (got is not None and want is not None and abs(float(got) - float(want)) <= tol * max(1.0, abs(float(want))))
    print(f"{'OK  ' if ok else 'DIFF'} {name}: observed {got} expected {want}")
    if not ok:
        BAD.append(name)


initial = 100_000.0
eq = [95_000.0, 94_000.0, 96_000.0, 97_000.0, 96_500.0]
days = [date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 4), date(2024, 1, 5), date(2024, 1, 8)]
daily = pl.DataFrame({"date": days, "equity": eq, "bp_used": [5000.0, 0.0, 4000.0, 0.0, 0.0], "open_positions": [0, 0, 0, 0, 0],
                      "benchmark": [470.0, 468.0, 469.0, 472.0, 474.0]})
pnl = [-5000.0, -1000.0, 2000.0, 1000.0, -500.0]
trades = [{"pnl": p, "max_risk": 5000.0, "return_on_risk": p / 5000.0, "holding_minutes": 60, "commissions": 1.3, "slippage": 2.0, "mfe": 0.0, "mae": 0.0, "flags": []} for p in pnl]
m = M.compute_metrics(trades, daily, initial, rf=0.0)

rets = np.array(eq) / np.array([initial] + eq[:-1]) - 1
sd = rets.std(ddof=1)
chk("sharpe = mean/std(n-1) * sqrt(252) of daily returns from the starting capital", m["sharpe"], rets.mean() / sd * math.sqrt(252))
chk("volatility", m["volatility"], sd * math.sqrt(252))
chk("sortino (downside deviation over all days)", m["sortino"], rets.mean() / math.sqrt((np.minimum(rets, 0) ** 2).mean()) * math.sqrt(252))
chk("total_return", m["total_return"], 96_500 / 100_000 - 1)
chk("net_pnl", m["net_pnl"], -3500.0)
chk("win_rate", m["win_rate"], 2 / 5)
chk("profit_factor = gross wins / gross losses", m["profit_factor"], 3000 / 6500)
chk("expectancy = mean trade", m["expectancy"], -700.0)
chk("t_stat of the mean trade", m["t_stat"], np.mean(pnl) / (np.std(pnl, ddof=1) / math.sqrt(5)))
chk("payoff_ratio", m["payoff_ratio"], 1500 / (6500 / 3))
chk("return_on_capital_at_risk", m["return_on_capital_at_risk"], -3500 / 25000)
print()
print("-- drawdown: the account starts at 100,000 and its lowest end-of-day value is 94,000")
chk("max_drawdown", m["max_drawdown"], 94_000 / 100_000 - 1)
chk("max_drawdown_dollars", m["max_drawdown_dollars"], -6000.0)
chk("longest_drawdown_sessions", m["longest_drawdown_sessions"], 5)
ser = M.series_payload(trades, daily.with_columns(pl.lit(0.0).alias(k) for k in ("delta", "gamma", "theta", "vega", "vix")), initial)
want_dd = [e / max([initial] + eq[:i + 1]) - 1 for i, e in enumerate(eq)]
print(f"{'OK  ' if np.allclose(ser['drawdown'], want_dd) else 'DIFF'} series drawdown curve: observed {[round(x, 4) for x in ser['drawdown']]} expected {[round(x, 4) for x in want_dd]}")

print()
print("-- a test that loses on its first day and never recovers: 100,000 -> 99,546 and flat")
eq2 = [99_546.0] * 4
d2 = pl.DataFrame({"date": days[:4], "equity": eq2, "bp_used": [454.0, 0.0, 0.0, 0.0], "open_positions": [0, 0, 0, 0], "benchmark": [470.0, 468.0, 469.0, 472.0]})
m2 = M.compute_metrics([{**trades[0], "pnl": -454.0, "return_on_risk": -1.0, "max_risk": 454.0}], d2, initial)
chk("max_drawdown", m2["max_drawdown"], 99_546 / 100_000 - 1)
chk("max_drawdown_dollars", m2["max_drawdown_dollars"], -454.0)
chk("calmar (cagr / |max drawdown|) is defined", None if m2["calmar"] is None else 1.0, 1.0)

print()
print("-- annualising: 5 daily returns span 5 sessions; the code divides by the calendar days from the first row to the last")
yrs_code = (days[-1] - days[0]).days / 365.25
print(f"     years used by the code {yrs_code:.5f} (6 calendar days); 5 sessions / 252 = {5 / 252:.5f}; cagr observed {m['cagr']:.4f}, with 5/252 years {(96_500 / 100_000) ** (252 / 5) - 1:.4f}")
print()
print("DIFFERENCES:", BAD if BAD else "none")
