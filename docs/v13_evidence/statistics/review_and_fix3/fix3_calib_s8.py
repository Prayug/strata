"""SYNTHETIC null for S8: two groups with one true rate; how often does two_proportions give p < 0.05? Same script on the frozen
copy (z at an expected count of 5-10) and on the live code (Fisher's exact test below 10)."""
import numpy as np
from strata.plan import stats as ST
rng = np.random.default_rng(4)
for n1, n2, p in ((10, 10, 0.5), (12, 12, 0.5), (50, 950, 0.1), (20, 500, 0.4), (30, 3000, 0.25)):
    R = 4000; rej = 0; meth = {}
    for _ in range(R):
        k1, k2 = rng.binomial(n1, p), rng.binomial(n2, p)
        r = ST.two_proportions(int(k1), n1, int(k2), n2)
        if r and r["p_value"] is not None:
            rej += r["p_value"] < 0.05; meth[r["method"]] = meth.get(r["method"], 0) + 1
    print(f"  n1={n1} n2={n2} rate {p}: expected min ~{min(n1, n2) * min(p, 1 - p):.1f}; p<0.05 in {100 * rej / R:.2f}% of {R}; methods {meth}")
