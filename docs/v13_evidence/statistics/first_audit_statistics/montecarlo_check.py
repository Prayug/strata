"""strata.analytics.montecarlo against closed forms and an independent numpy simulation (synthetic trades and returns)."""
import math

import numpy as np
from scipy import stats as st

from strata.analytics import montecarlo as MC

rng = np.random.default_rng(5)
BAD = []


def near(name, got, want, tol):
    ok = abs(got - want) <= tol
    print(f"{'OK  ' if ok else 'DIFF'} {name}: observed {got:.4f} expected {want:.4f} (tolerance {tol:g})")
    if not ok:
        BAD.append(name)


# ---- trade bootstrap: 200 trades, mean +$12, sd $150, account $10,000
pnl = rng.normal(12, 150, 200)
initial = 10_000.0
out = MC.trade_bootstrap(list(pnl), initial, n_sims=20000, seed=7, ruin_pct=0.2)
n, mu, sd = len(pnl), pnl.mean(), pnl.std()
near("trade bootstrap median final equity = start + n*mean", out["final_equity"]["p50"], initial + n * mu, 66)  # 3.5 Monte Carlo standard errors of a median (18.8 each)
near("trade bootstrap p05 final equity (normal approx)", out["final_equity"]["p05"], initial + n * mu - 1.645 * sd * math.sqrt(n), 60)
near("trade bootstrap p95 final equity (normal approx)", out["final_equity"]["p95"], initial + n * mu + 1.645 * sd * math.sqrt(n), 60)
near("trade bootstrap prob_loss = Phi(-mean*sqrt(n)/sd)", out["prob_loss"], st.norm.cdf(-mu * math.sqrt(n) / sd), 0.01)
# independent simulation of the drawdown from the highest value so far (the path starts at the starting capital) and of ruin
idx = np.random.default_rng(99).integers(0, n, (20000, n))
eq = np.c_[np.full(20000, initial), initial + np.cumsum(pnl[idx], axis=1)]
dd = (eq / np.maximum.accumulate(eq, axis=1) - 1).min(axis=1)
near("trade bootstrap median max drawdown (independent simulation)", out["max_drawdown"]["p50"], float(np.median(dd)), 0.004)
near("trade bootstrap 5th percentile max drawdown", out["max_drawdown"]["p05"], float(np.quantile(dd, 0.05)), 0.008)
near("trade bootstrap prob_ruin (equity ever at or below 80% of start)", out["prob_ruin"], float((eq.min(axis=1) <= 0.8 * initial).mean()), 0.01)

# ---- block bootstrap: AR(1) daily returns; the spread of resampled mean returns should match a Newey-West standard error
e = rng.normal(0.0004, 0.01, 1500)
r = np.empty(1500)
r[0] = e[0]
for i in range(1, 1500):
    r[i] = 0.3 * r[i - 1] + e[i]
bb = MC.block_bootstrap(list(r), 100_000.0, n_sims=4000, block=20, seed=7)
paths = MC._block_paths(r, 4000, 1500, 20, 7)
from strata.research.robust import hac_se

near("block bootstrap spread of the mean return vs Newey-West SE (ratio)", paths.mean(axis=1).std() / hac_se(r, 20), 1.0, 0.12)
near("iid spread would be smaller (ratio to Newey-West)", (r.std() / math.sqrt(1500)) / hac_se(r, 20), 1 / math.sqrt((1 + 0.3) / (1 - 0.3)), 0.08)
near("block bootstrap median Sharpe = sample Sharpe", bb["sharpe"]["p50"], r.mean() / r.std(ddof=1) * math.sqrt(252), 0.12)
eq_end = 100_000 * np.prod(1 + paths, axis=1)
near("block bootstrap median CAGR = (final/start)^(252/h) - 1", bb["cagr"]["p50"], float(np.median((eq_end / 100_000) ** (252 / 1500) - 1)), 1e-9)
w = np.bincount(np.clip(np.arange(1500), 0, 1499), minlength=1500)
first, mid = (paths == r[0]).mean() * 1500, (paths == r[750]).mean() * 1500
print(f"note block bootstrap edge weights: the first day's return is drawn {first:.2f}x as often as an average day, a mid-sample day {mid:.2f}x (blocks never wrap, so the first and last block-1 days are under-drawn)")
print()
print("DIFFERENCES:", BAD if BAD else "none")
