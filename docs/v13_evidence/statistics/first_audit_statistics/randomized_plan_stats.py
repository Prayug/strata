"""Randomized comparison of strata.plan.stats and strata.research.robust closed forms with scipy over thousands of random
inputs, edge cases included (k=0, k=n, n=1, constant samples, tiny and huge values). Prints the worst disagreement of each."""
import math

import numpy as np
from scipy import stats as st

from strata.plan import stats as PS
from strata.research import robust as R

rng = np.random.default_rng(1)
worst = {"wilson": 0.0, "two_proportions p": 0.0, "mean_interval p": 0.0, "mean_interval bounds": 0.0, "two_means p": 0.0, "robust.two_prop_p": 0.0, "holm": 0.0, "bh": 0.0, "sign test": 0.0}
odd = []
for i in range(4000):
    n = int(rng.integers(1, 3000))
    k = int(rng.integers(0, n + 1)) if rng.random() > 0.2 else (0 if rng.random() < 0.5 else n)
    ci = st.binomtest(k, n).proportion_ci(0.95, method="wilson")
    w = PS.wilson(k, n)
    worst["wilson"] = max(worst["wilson"], abs(w[0] - 100 * ci.low), abs(w[1] - 100 * ci.high))
    n2 = int(rng.integers(1, 9000))
    k2 = int(rng.integers(0, n2 + 1))
    tp = PS.two_proportions(k, n, k2, n2)
    pooled = (k + k2) / (n + n2)
    if 0 < pooled < 1:
        want = st.chi2_contingency([[k, n - k], [k2, n2 - k2]], correction=False)[1]
        worst["two_proportions p"] = max(worst["two_proportions p"], abs(tp["p_value"] - want))
        worst["robust.two_prop_p"] = max(worst["robust.two_prop_p"], abs(R.two_prop_p(k, n, k2, n2) - want))
    elif tp["p_value"] is not None:
        odd.append(("two_proportions gave a p with a pooled rate of 0 or 1", k, n, k2, n2))
    m = int(rng.integers(2, 400))
    scale = 10 ** rng.uniform(-6, 6)
    x = rng.standard_t(3, m) * scale + rng.normal() * scale
    mi = PS.mean_interval(list(x))
    t1 = st.ttest_1samp(x, 0)
    lo, hi = st.t.interval(0.95, m - 1, loc=x.mean(), scale=st.sem(x))
    worst["mean_interval p"] = max(worst["mean_interval p"], abs(mi["p_value"] - t1.pvalue))
    worst["mean_interval bounds"] = max(worst["mean_interval bounds"], abs(mi["low"] - lo) / scale, abs(mi["high"] - hi) / scale)
    y = rng.normal(0, 1, int(rng.integers(2, 200))) * scale
    tm = PS.two_means(list(x), list(y))
    worst["two_means p"] = max(worst["two_means p"], abs(tm["p_value"] - st.ttest_ind(x, y, equal_var=False).pvalue))
    pv = list(rng.uniform(0, 1, int(rng.integers(1, 40))) ** rng.integers(1, 6))
    worst["bh"] = max(worst["bh"], float(np.abs(np.array(R.adjust(pv, "bh")) - st.false_discovery_control(pv)).max()))
    from strata.plan import compare as CP
    a_, b_ = int(rng.integers(0, 60)), int(rng.integers(0, 60))
    if a_ + b_:
        worst["sign test"] = max(worst["sign test"], abs(CP.sign_test(a_, b_) - st.binomtest(a_, a_ + b_, 0.5).pvalue))
for name, v in worst.items():
    if name == "holm":
        continue
    print(f"{'OK  ' if v < 1e-7 else 'DIFF'} {name}: largest disagreement with scipy over 4,000 random inputs {v:.3g}")
print("constant sample:", PS.mean_interval([5.0, 5.0, 5.0]), "| one value:", PS.mean_interval([5.0]), "| all-or-none:", PS.two_proportions(0, 5, 0, 9), PS.two_proportions(5, 5, 9, 9))
print("odd cases:", odd[:3] if odd else "none")
