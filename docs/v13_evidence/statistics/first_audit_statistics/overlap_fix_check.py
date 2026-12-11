"""Does the proposed repair restore the stated error rate? Same synthetic null as overlap_significance.py part C (one trade
every session held h sessions; true average profit zero). Compared: the t-test over trades (what the page uses now) and a
Newey-West standard error with h-1 lags on the same series (strata.research.robust.hac_se, already in the repository),
with the effective sample size as degrees of freedom."""
import numpy as np
from scipy import stats as st

from strata.plan import stats as PS
from strata.research import robust as R

SIMS = 1000
for h in (1, 2, 5, 10):
    rng = np.random.default_rng(200 + h)
    now, fixed = 0, 0
    for s in range(SIMS):
        c = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 1000)))
        pnl = 10_000 * (c[h:] / c[:-h] - 1)
        now += PS.mean_interval(list(pnl))["p_value"] < 0.05
        se = R.hac_se(pnl, lags=h - 1) if h > 1 else pnl.std(ddof=1) / np.sqrt(len(pnl))
        dof = max(2.0, len(pnl) / h - 1)          # about one independent observation per holding period
        fixed += 2 * st.t.sf(abs(pnl.mean()) / se, dof) < 0.05
    print(f"hold {h:2d} sessions: p<0.05 now {100 * now / SIMS:5.1f}%   with Newey-West (h-1 lags) {100 * fixed / SIMS:5.1f}%   nominal 5.0%")
