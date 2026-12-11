"""False-positive rates of the resampling tests of strata.research (robust, matching, contrast) on synthetic data where the
null is true by construction. A sound test at level a rejects about a of the time."""
import sys
from datetime import date, timedelta

import numpy as np

from strata.research import contrast as CT
from strata.research import matching as MT
from strata.research import robust as R

SIMS = int(sys.argv[1]) if len(sys.argv) > 1 else 300


def weekdays(n: int) -> list[str]:
    d, out = date(2012, 1, 3), []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def rates(ps, levels=(0.05, 0.01, 0.001)) -> str:
    ps = np.array([1.0 if p is None else p for p in ps])
    return "  ".join(f"p<{a}: {100 * np.mean(ps < a):4.1f}%" for a in levels)


N = 1500
days = np.array(weekdays(N))

# 1. lift_test, independent draws (the plain case), at the 400 resamples study_block uses and at the default 2,000
for reps in (400, 2000):
    rng = np.random.default_rng(11)
    ps, pi = [], []
    for s in range(SIMS):
        y = (rng.random(N) < 0.3).astype(float)
        m = rng.random(N) < 0.1
        r = R.lift_test(y[m], days[m], y[~m], days[~m], "week", reps, seed=s)
        ps.append(r["p_value"])
        pi.append(r["p_iid"])
    print(f"lift_test, independent null, reps={reps}:   week-resampled {rates(ps)}   | iid z-test {rates(pi)}")

# 2. lift_test, hits and condition both arriving in runs (persistence 0.8, stronger than the repository's own test uses)
rng = np.random.default_rng(12)
ps, pi = [], []
for s in range(SIMS):
    y = R.simulate_clustered_binary(N, 0.3, 0.8, rng).astype(float)
    m = R.simulate_clustered_binary(N, 0.1, 0.8, rng).astype(bool)
    if m.sum() < 10:
        continue
    r = R.lift_test(y[m], days[m], y[~m], days[~m], "week", 400, seed=s)
    ps.append(r["p_value"])
    pi.append(r["p_iid"])
print(f"lift_test, runs (persistence 0.8), reps=400: week-resampled {rates(ps)}   | iid z-test {rates(pi)}")

# 3. paired_compare on independent differences with mean zero
rng = np.random.default_rng(13)
ps, miss = [], 0
for s in range(SIMS):
    a = {d: float(v) for d, v in zip(days[:500], rng.normal(0, 1, 500))}
    b = {d: float(v) for d, v in zip(days[:500], rng.normal(0, 1, 500))}
    r = R.paired_compare(a, b, seed=s)
    ps.append(r["p_value"])
    miss += not (r["ci"][0] <= 0 <= r["ci"][1])
print(f"paired_compare, independent null:           {rates(ps)}   | 95% interval misses zero {100 * miss / SIMS:.1f}%")

# 4. bootstrap_p / hac_mean_test / cluster_mean_ci on an AR(1) series with mean zero (rho 0.5)
rng = np.random.default_rng(14)
pb, ph, miss = [], [], 0
for s in range(SIMS):
    e = rng.normal(0, 1, 800)
    x = np.empty(800)
    x[0] = e[0]
    for i in range(1, 800):
        x[i] = 0.5 * x[i - 1] + e[i]
    pb.append(R.bootstrap_p(x, seed=s))
    ph.append(R.hac_mean_test(x)["p_value"])
    ci = R.bootstrap_ci(x, seed=s)["ci"]
    miss += not (ci[0] <= 0 <= ci[1])
print(f"bootstrap_p, AR(1) rho=0.5 null:            {rates(pb)}")
print(f"hac_mean_test, AR(1) rho=0.5 null:          {rates(ph)}")
print(f"bootstrap_ci (stationary), AR(1) rho=0.5:   95% interval misses zero {100 * miss / SIMS:.1f}%")

# 5. matched comparison: the outcome depends on a control only; the condition is more likely when the control is high.
#    After matching on the control there is NO difference left, so 'persists' should be rare.
rng = np.random.default_rng(15)
verd = {}
raw_sig = 0
M_SIMS = min(SIMS, 150)
for s in range(M_SIMS):
    z = rng.normal(0, 1, N)
    treated = rng.random(N) < 1 / (1 + np.exp(-(z * 1.2 - 2.0)))
    y = (rng.random(N) < 1 / (1 + np.exp(-(0.9 * z)))).astype(float)
    o = MT.matched_comparison(days, y, treated, ~treated, [{"name": "z", "label": "the control", "values": z}], reps=400)
    verd[o["verdict"]] = verd.get(o["verdict"], 0) + 1
    raw = o.get("ordinary") or {}
    raw_sig += bool(raw.get("p_value") is not None and raw["p_value"] < 0.05)
print(f"matched_comparison, no effect beyond the control ({M_SIMS} histories): verdicts {verd}; the plain difference was 'significant' in {100 * raw_sig / M_SIMS:.0f}%")

# 6. contrast.compare: a random group of trades against the rest; nothing sets the group apart
rng = np.random.default_rng(16)
low_any = low_wd = low_num = 0
C_SIMS = min(SIMS, 200)
for s in range(C_SIMS):
    n = 200
    feats = [{"gap": float(rng.normal()), "prev": float(rng.normal()), "vix": float(rng.normal(18, 4)), "weekday": CT.WEEKDAYS[int(rng.integers(5))], "year": int(2016 + rng.integers(8)),
              "entry_minute": 600} for _ in range(n)]
    pick = rng.random(n) < 0.3
    out = CT.compare([f for f, p in zip(feats, pick) if p], [f for f, p in zip(feats, pick) if not p])
    rows = {r["feature"]: r for r in out["rows"]}
    low_wd += rows["weekday"]["p"] < 0.05
    low_num += rows["gap"]["p"] < 0.05
    low_any += any(r["p"] < 0.05 for r in out["rows"] if r["known_at_entry"] and r["p"] == r["p"])
print(f"contrast.compare, a random group ({C_SIMS} runs): 'the weekday' row p<0.05 in {100 * low_wd / C_SIMS:.1f}%; 'the year' picks the best of 8; a numeric row (gap) p<0.05 in {100 * low_num / C_SIMS:.1f}%; "
      f"any entry-time row p<0.05 in {100 * low_any / C_SIMS:.0f}%  (the text says it compared {out['compared']} things)")
print("   last lines:", out["lines"][-1])
