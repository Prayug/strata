"""Every closed-form statistic of the area against scipy/numpy or a hand calculation. Synthetic fixtures only.
Prints one line per check: name, observed, expected, OK/DIFF."""
import math

import numpy as np
from scipy import stats as st

rng = np.random.default_rng(20261211)
BAD = []


def chk(name, got, want, tol=1e-9):
    if got is None or want is None:
        ok = got is None and want is None
    else:
        g, w = np.asarray(got, float), np.asarray(want, float)
        ok = g.shape == w.shape and np.allclose(g, w, rtol=tol, atol=tol, equal_nan=True)
    print(f"{'OK  ' if ok else 'DIFF'} {name}: observed {got} expected {want}")
    if not ok:
        BAD.append(name)


# ---------------------------------------------------------------- strata.plan.stats
from strata.plan import stats as PS

for k, n in [(0, 10), (10, 10), (3, 7), (57, 240), (1, 1), (499, 5000)]:
    ci = st.binomtest(k, n).proportion_ci(0.95, method="wilson")
    chk(f"plan.wilson({k},{n})", PS.wilson(k, n), (100 * ci.low, 100 * ci.high), 1e-7)
chk("plan.wilson(0,0)", PS.wilson(0, 0), None)

k1, n1, k2, n2 = 57, 240, 610, 3100
tp = PS.two_proportions(k1, n1, k2, n2)
chi2, p_chi, _, _ = st.chi2_contingency([[k1, n1 - k1], [k2, n2 - k2]], correction=False)
chk("plan.two_proportions p (== chi-square without correction)", tp["p_value"], p_chi, 1e-9)
chk("plan.two_proportions z^2 == chi2", tp["z"] ** 2, chi2, 1e-9)
chk("plan.two_proportions difference", tp["difference_points"], 100 * (k1 / n1 - k2 / n2))

x = rng.normal(0.3, 2.0, 37)
mi = PS.mean_interval(list(x))
t1 = st.ttest_1samp(x, 0.0)
lo, hi = st.t.interval(0.95, len(x) - 1, loc=x.mean(), scale=st.sem(x))
chk("plan.mean_interval t", mi["t"], t1.statistic)
chk("plan.mean_interval p", mi["p_value"], t1.pvalue)
chk("plan.mean_interval low/high", (mi["low"], mi["high"]), (lo, hi))
chk("plan.mean_interval se (n-1)", mi["standard_error"], x.std(ddof=1) / math.sqrt(len(x)))

a, b = rng.normal(0.2, 1.0, 25), rng.normal(0.0, 3.0, 60)
tm = PS.two_means(list(a), list(b))
w = st.ttest_ind(a, b, equal_var=False)
chk("plan.two_means t (Welch)", tm["t"], w.statistic)
chk("plan.two_means p (Welch)", tm["p_value"], w.pvalue)

# ---------------------------------------------------------------- strata.research.robust / stats
from strata.research import robust as R
from strata.research import stats as RS

pv = list(rng.uniform(0, 1, 12) ** 3)
chk("research.stats.bh_adjust", RS.bh_adjust(pv), st.false_discovery_control(pv, method="bh"))
chk("robust.adjust bh", R.adjust(pv, "bh"), st.false_discovery_control(pv, method="bh"))
chk("robust.adjust by", R.adjust(pv, "by"), st.false_discovery_control(pv, method="by"))
# Holm by its definition
order = np.argsort(pv)
holm = np.empty(len(pv))
run = 0.0
for rank, i in enumerate(order):
    run = max(run, min(1.0, pv[i] * (len(pv) - rank)))
    holm[i] = run
chk("robust.adjust holm", R.adjust(pv, "holm"), holm)
chk("robust.adjust bonferroni", R.adjust(pv, "bonferroni"), np.minimum(1, np.array(pv) * len(pv)))
chk("research.stats.bonferroni", RS.bonferroni(0.01, 7), 0.07)

for k, n in [(3, 7), (57, 240)]:
    z = 1.96
    p = k / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    chk(f"robust.wilson({k},{n}) (z=1.96)", R.wilson(k, n), [c - h, c + h])
chk("robust.two_prop_p", R.two_prop_p(k1, n1, k2, n2), p_chi)

# Newey-West: an independent matrix form of the Bartlett-kernel long-run variance
y = np.cumsum(rng.normal(0, 1, 300)) * 0.05 + rng.normal(0, 1, 300)
L = R.nw_lags(len(y))
d = y - y.mean()
g = [float(d[k:] @ d[:len(d) - k]) / len(y) for k in range(L + 1)]
lrv = g[0] + 2 * sum((1 - k / (L + 1)) * g[k] for k in range(1, L + 1))
chk("robust.hac_se (Bartlett, lag rule 4(n/100)^(2/9))", R.hac_se(y), math.sqrt(lrv / len(y)))
chk("robust.nw_lags(300)", L, math.floor(4 * (300 / 100) ** (2 / 9)))

mt = RS.mean_test(list(x))
chk("research.stats.mean_test p (t, n-1)", mt["p_value"], t1.pvalue)
dt = RS.diff_test(list(a), list(b))
chk("research.stats.diff_test p (Welch)", dt["p_value"], w.pvalue)

ah = {f"2024-01-{i + 1:02d}": bool(v) for i, v in enumerate([1, 1, 0, 1, 0, 1, 1, 1, 0, 1, 1, 1])}
bh_ = {f"2024-01-{i + 1:02d}": bool(v) for i, v in enumerate([0, 1, 0, 0, 0, 1, 0, 1, 0, 0, 1, 0])}
mc = R.mcnemar(ah, bh_)
chk("robust.mcnemar exact", mc["p_value"], st.binomtest(mc["a_only"], mc["a_only"] + mc["b_only"], 0.5).pvalue)
chk("robust.mcnemar discordant counts", (mc["a_only"], mc["b_only"]), (5, 0))

# uniqueness by hand: three observations spanning sessions [0,1], [1,2], [5,5]
u = R.uniqueness([0, 1, 5], [1, 2, 5])
chk("robust.uniqueness hand", u, [(1 + 0.5) / 2, (0.5 + 1) / 2, 1.0])

# ---------------------------------------------------------------- strata.plan.compare.paired
from strata.plan import compare as CP

da = {f"2024-02-{i + 1:02d}": float(v) for i, v in enumerate(rng.normal(20, 100, 25))}
db = {f"2024-02-{i + 1:02d}": float(v) for i, v in enumerate(rng.normal(0, 100, 25))}
pr = CP.paired(da, db)
diffs = np.array([da[k] - db[k] for k in sorted(da)])
tt = st.ttest_rel([da[k] for k in sorted(da)], [db[k] for k in sorted(da)])
chk("compare.paired t", pr["t"], tt.statistic)
chk("compare.paired p", pr["p_value"], tt.pvalue)
chk("compare.paired sign test", pr["sign_p_value"], st.binomtest(int((diffs > 0).sum()), int((diffs != 0).sum()), 0.5).pvalue)

# ---------------------------------------------------------------- strata.optimize.overfitting
from strata.optimize import overfitting as OF

# expected maximum of N independent standard normals, by simulation (the closed form is an approximation)
for N in (10, 100, 1000):
    sim = rng.standard_normal((20000, N)).max(axis=1).mean()
    got = OF.expected_max_sharpe(N, 1.0)
    print(f"{'OK  ' if abs(got - sim) < 0.05 else 'DIFF'} overfitting.expected_max_sharpe(N={N}, var=1): observed {got:.4f} simulated E[max] {sim:.4f}")
    if abs(got - sim) >= 0.05:
        BAD.append(f"expected_max_sharpe {N}")

r = rng.standard_t(5, 750) * 0.01 + 0.0006
trial = rng.normal(0.0, 0.03, 40)
ds = OF.deflated_sharpe(r, 40, trial)
sr = r.mean() / r.std(ddof=1)
g3, g4 = st.skew(r), st.kurtosis(r, fisher=False)
sr0 = math.sqrt(trial.var(ddof=1)) * ((1 - np.euler_gamma) * st.norm.ppf(1 - 1 / 40) + np.euler_gamma * st.norm.ppf(1 - 1 / (40 * math.e)))
want = st.norm.cdf((sr - sr0) * math.sqrt(len(r) - 1) / math.sqrt(1 - g3 * sr + (g4 - 1) / 4 * sr * sr))
chk("overfitting.deflated_sharpe (Bailey & Lopez de Prado 2014)", ds["dsr"], want, 1e-9)
chk("overfitting sharpe_annual = per-day * sqrt(252)", ds["sharpe_annual"], sr * math.sqrt(252))

# PBO: pure noise -> about 0.5; one configuration with a real edge among noise -> near 0
M = rng.normal(0, 0.01, (500, 20))
p_noise = OF.pbo_cscv(M, 10)["pbo"]
M2 = M.copy()
M2[:, 3] += 0.004
p_edge = OF.pbo_cscv(M2, 10)["pbo"]
print(f"{'OK  ' if 0.3 < p_noise < 0.7 else 'DIFF'} overfitting.pbo_cscv on pure noise: observed {p_noise:.3f} expected about 0.5")
print(f"{'OK  ' if p_edge < 0.05 else 'DIFF'} overfitting.pbo_cscv with one real edge: observed {p_edge:.3f} expected near 0")
chk("overfitting.pbo_cscv combinations C(10,5)", OF.pbo_cscv(M, 10)["combinations"], math.comb(10, 5))

print()
print("DIFFERENCES:", BAD if BAD else "none")
