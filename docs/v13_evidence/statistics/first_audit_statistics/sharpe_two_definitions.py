"""Three numbers called Sharpe on one results page, under two definitions.
  headline (analytics/metrics.py:58-62)            mean(daily return - risk-free per day) / sd * sqrt(252)
  'Rolling Sharpe (63 sessions)' (metrics.py:160-164)  mean(daily return) / sd * sqrt(252)      <- no risk-free rate
  Monte Carlo block bootstrap (montecarlo.py:94)       mean(daily return) / sd * sqrt(252)      <- no risk-free rate
Part 1: hand-built account (synthetic) that earns exactly the risk-free rate with a little noise: its Sharpe is 0 by the
headline's definition. Part 2: every stored engine result of the library SNAPSHOT (read-only): headline against the same
ratio without the risk-free rate, which is what its own rolling chart and Monte Carlo panel are built from."""
import json
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl

from strata.analytics.metrics import compute_metrics, series_payload
from strata.analytics.montecarlo import block_bootstrap

rng = np.random.default_rng(5)
n, rf = 504, 0.04
rf_d = (1 + rf) ** (1 / 252) - 1
noise = rng.normal(0, 0.0005, n)
r = rf_d + noise - noise.mean()                       # mean daily return exactly the risk-free rate; about 0.8% a year volatility
eq = 100_000 * np.cumprod(1 + r)
d, days = date(2022, 1, 3), []
while len(days) < n:
    if d.weekday() < 5:
        days.append(d)
    d += timedelta(days=1)
daily = pl.DataFrame({"date": days, "equity": eq, "bp_used": [0.0] * n, "open_positions": [0] * n, "benchmark": [1.0] * n, "delta": [0.0] * n, "gamma": [0.0] * n, "theta": [0.0] * n, "vega": [0.0] * n, "vix": [20.0] * n})
m = compute_metrics([], daily, 100_000.0, rf)
s = series_payload([], daily, 100_000.0, rf)
roll = [x for x in s["rolling_sharpe"] if x is not None]
mc = block_bootstrap(s["daily_return"], 100_000.0, 2000, 10, 7)
print(f"account earning exactly the risk-free rate ({rf:.0%}): headline Sharpe {m['sharpe']:+.3f} (expected 0)")
print(f"   its rolling chart: median {np.median(roll):+.2f}, range {min(roll):+.2f} to {max(roll):+.2f}  (expected: scattered around 0)")
print(f"   its Monte Carlo panel: median Sharpe {mc['sharpe']['p50']:+.2f}, chance of a Sharpe below 0: {100 * mc['prob_sharpe_below_0']:.1f}%  (expected: median near 0, chance near 50%)")

if len(sys.argv) > 1:
    gaps, n_res = [], 0
    for p in sorted((Path(sys.argv[1]) / "results").glob("*/result.json")):
        res = json.loads(p.read_text())
        rr = np.array([x for x in (res.get("series") or {}).get("daily_return") or [] if x is not None], float)
        h = (res.get("metrics") or {}).get("sharpe")
        if rr.size < 20 or h is None or rr.std(ddof=1) <= 0:
            continue
        n_res += 1
        raw = rr.mean() / rr.std(ddof=1) * np.sqrt(252)
        gaps.append((raw - h, p.parent.name, h, raw))
    g = np.array([x[0] for x in gaps])
    print(f"stored engine results with a Sharpe: {n_res}; the same account's ratio without the risk-free rate is higher by a median of {np.median(g):.2f} (largest {g.max():.2f});"
          f" higher by more than 0.5 in {int((g > 0.5).sum())}, by more than 1.0 in {int((g > 1.0).sum())}; headline below zero but the other above zero in {sum(1 for x in gaps if x[2] < 0 < x[3])}")
    for x in sorted(gaps, reverse=True)[:3]:
        print(f"   {x[1]}: headline {x[2]:+.2f}, rolling/Monte Carlo basis {x[3]:+.2f}")
