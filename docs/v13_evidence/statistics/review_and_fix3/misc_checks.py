import math, itertools, numpy as np, polars as pl
from datetime import date, timedelta
from strata.plan import stats as ST, compare as C
from strata.analytics import metrics as M

def bdays(n):
    out, d = [], date(2015, 1, 5)
    while len(out) < n:
        if d.weekday() < 5: out.append(d.isoformat())
        d += timedelta(days=1)
    return out

print("== 1. compare.paired on two strategies with overlapping trades and NO real difference (SYNTHETIC driftless walk) ==")
# A buys and holds 5 sessions, entered every session; B is the same position at half size. Neither has an edge: the true
# mean difference is zero. per_session books each trade's whole profit on its entry date, so the differences overlap.
for h in (1, 5, 10):
    rng = np.random.default_rng(5); R = 600; n = 250; days = bdays(n); rej = 0; ivmiss = 0
    for _ in range(R):
        c = np.r_[0, np.cumsum(rng.standard_normal(n + h))]
        a = {days[i]: float(c[i + h] - c[i]) for i in range(n)}
        b = {d: 0.5 * v + float(rng.standard_normal() * 0.05) for d, v in a.items()}
        pr = C.paired(a, b)
        rej += pr["p_value"] < 0.05; ivmiss += "unlikely to be chance alone" in pr["verdict"]
    print(f"  hold {h:2d} sessions: p < 0.05 in {100*rej/R:.1f}% of {R} histories; verdict says 'unlikely to be chance alone' in {100*ivmiss/R:.1f}%  (nominal 5%)")

print("== 2. two_proportions: Fisher switch ==")
from scipy.stats import fisher_exact, hypergeom
for k1, n1, k2, n2 in ((1, 1, 255, 8500), (9, 10, 1, 10), (9, 10, 2, 12), (3, 20, 30, 100), (0, 5, 0, 100), (5, 5, 100, 100), (4, 50, 96, 950), (5, 50, 95, 950), (6, 50, 94, 950)):
    r = ST.two_proportions(k1, n1, k2, n2)
    pool = (k1 + k2) / (n1 + n2); e = min(n * q for n in (n1, n2) for q in (pool, 1 - pool))
    # exact two-sided by its definition: the total probability of the tables no more likely than the observed one
    K = k1 + k2; N = n1 + n2; pm = [hypergeom.pmf(x, N, K, n1) for x in range(max(0, K - n2), min(K, n1) + 1)]
    obs = hypergeom.pmf(k1, N, K, n1); exact = sum(p for p in pm if p <= obs * (1 + 1e-7))
    print(f"  {k1}/{n1} v {k2}/{n2}: min expected {e:.3f} method={r['method']} p={r['p_value']} | exact by definition {exact:.6g}")

print("== 3. Holm ==")
rng = np.random.default_rng(0); bad = 0
for _ in range(2000):
    m = rng.integers(1, 12); ps = list(rng.random(m) ** 3)
    if rng.random() < 0.3: ps[rng.integers(0, m)] = None
    adj = C.holm(ps)
    live = [(p, a) for p, a in zip(ps, adj) if p is not None]
    srt = sorted(live); mm = len(live); run = 0; ref = []
    for r_, (p, a) in enumerate(srt):
        run = max(run, min(1, (mm - r_) * p)); ref.append(run)
    ok = all(abs(a - e) < 1e-12 for (p, a), e in zip(srt, ref)) and all(a >= p - 1e-15 and a <= 1 for p, a in live) and all(x[1] <= y[1] + 1e-15 for x, y in zip(srt, srt[1:])) and all(a is None for p, a in zip(ps, adj) if p is None)
    bad += not ok
print("  2000 random families: violations of (definition, >= raw, <= 1, monotone, None kept):", bad, "| ties:", C.holm([0.01, 0.01, 0.01]), "| one:", C.holm([0.03]))

print("== 4. drawdown and Calmar by hand (SYNTHETIC account) ==")
init = 100_000.0
eq = [94_000, 97_000, 99_000, 101_000, 100_000, 103_000, 90_000, 95_000]   # falls 6% from the capital first; later 103,000 -> 90,000 = -12.62%
days = [date.fromisoformat(d) for d in bdays(len(eq))]
daily = pl.DataFrame({"date": days, "equity": [float(x) for x in eq], "bp_used": [0.0] * len(eq), "open_positions": [0] * len(eq), "benchmark": [100.0] * len(eq)})
try:
    m = M.compute_metrics([], daily, init)
    cagr = (95_000 / init) ** (252 / len(eq)) - 1
    print(f"  max_drawdown {m['max_drawdown']:.6f} (hand {90000/103000-1:.6f}); dollars {m['max_drawdown_dollars']:.0f} (hand -13000); longest {m['longest_drawdown_sessions']} (hand 3 then 3: sessions 1-3, 5, 7-8 -> 3); cagr {m['cagr']:.6f} (hand {cagr:.6f}); calmar {m['calmar']:.6f} (hand {cagr/abs(90000/103000-1):.6f})")
except Exception as e:
    print("  compute_metrics raised", type(e).__name__, e)
dd, mdd, ln = M.drawdown(np.array([99_546.0]), 100_000.0); print("  one session 100,000 -> 99,546:", mdd, ln)
dd, mdd, ln = M.drawdown(np.array([]), 100_000.0); print("  no session:", mdd, ln)
dd, mdd, ln = M.drawdown(np.array([100_000.0, 100_000.0]), 100_000.0); print("  flat:", mdd, ln)
