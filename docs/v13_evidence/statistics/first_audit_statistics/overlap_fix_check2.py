"""Which standard error restores the stated error rate for trades that overlap? Same synthetic null (one trade every session
held h sessions; true average profit zero), 1,000 histories each. Candidates:
  NW(h-1)   Newey-West, Bartlett weights, h-1 lags (robust.hac_se)        -> known to under-correct an h-session overlap
  NW(2h)    the same with 2h lags
  HH(h-1)   Hansen-Hodrick: equal weights on the first h-1 autocovariances (the textbook estimator for overlapping horizons)
Degrees of freedom: sessions / h - 1 (about one independent observation per holding period)."""
import numpy as np
from scipy import stats as st

from strata.plan import stats as PS
from strata.research import robust as R


def hh_se(x: np.ndarray, lags: int) -> float:
    n = x.size
    d = x - x.mean()
    s = float(d @ d) / n + sum(2 * float(d[k:] @ d[:-k]) / n for k in range(1, lags + 1))
    return float(np.sqrt(max(s, 1e-300) / n))


SIMS = 1000
for h in (2, 5, 10):
    rng = np.random.default_rng(200 + h)
    r = {"t-test over trades (now)": 0, "NW(h-1)": 0, "NW(2h)": 0, "HH(h-1)": 0}
    for s in range(SIMS):
        c = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 1000)))
        pnl = 10_000 * (c[h:] / c[:-h] - 1)
        dof = max(2.0, len(pnl) / h - 1)
        r["t-test over trades (now)"] += PS.mean_interval(list(pnl))["p_value"] < 0.05
        for name, se in (("NW(h-1)", R.hac_se(pnl, lags=h - 1)), ("NW(2h)", R.hac_se(pnl, lags=2 * h)), ("HH(h-1)", hh_se(pnl, h - 1))):
            r[name] += 2 * st.t.sf(abs(pnl.mean()) / se, dof) < 0.05
    print(f"hold {h:2d} sessions: " + "   ".join(f"{k} {100 * v / SIMS:4.1f}%" for k, v in r.items()) + "   (nominal 5.0%)")
