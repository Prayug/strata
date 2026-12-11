"""SYNTHETIC null (driftless walk, true rate 50%). Miss rate of candidate corrections to plan.stats.block_mean_interval.
 current : percentile of resampled blocks, ceil(span/5)-week blocks
 cluster-t: mean +- t(G-1) * cluster-robust s.e. of the ratio (sum of block residual sums squared), blocks of ceil(k*span/5) weeks"""
import numpy as np
from datetime import date, timedelta
from scipy import stats as st
from strata.plan import stats as S
def bdays(n):
    out, d = [], date(2015, 1, 5)
    while len(out) < n:
        if d.weekday() < 5: out.append(d)
        d += timedelta(days=1)
    return out
def cluster_t(vals, days, weeks):
    ref = date(2000, 1, 3).toordinal()
    keys = np.array([(d.toordinal() - ref) // (7 * weeks) for d in days]); vals = np.asarray(vals, float)
    m = vals.mean(); u, inv = np.unique(keys, return_inverse=True); G = len(u)
    if G < 12: return None
    e = np.bincount(inv, weights=vals - m)
    se = np.sqrt(G / (G - 1) * (e ** 2).sum()) / len(vals)
    q = st.t.ppf(0.975, G - 1)
    return m - q * se, m + q * se
def run(n, span, R=600, seed=3):
    rng = np.random.default_rng(seed); days = bdays(n); iso = [d.isoformat() for d in days]
    miss = {"current": 0, "pct 3x": 0, "t 1x": 0, "t 2x": 0, "t 3x": 0}; done = dict.fromkeys(miss, 0)
    for _ in range(R):
        c = np.cumsum(rng.standard_normal(n + span)); v = (c[span:] > c[:-span]).astype(float)[:n]
        r = S.block_mean_interval(v.tolist(), iso, span)
        if r["low"] is not None: done["current"] += 1; miss["current"] += r["low"] > .5 or r["high"] < .5
        r = S.block_mean_interval(v.tolist(), iso, 3 * span)   # same routine, blocks three times as long
        if r["low"] is not None: done["pct 3x"] += 1; miss["pct 3x"] += r["low"] > .5 or r["high"] < .5
        for k in (1, 2, 3):
            iv = cluster_t(v, days, max(1, -(-k * span // 5)))
            if iv: done[f"t {k}x"] += 1; miss[f"t {k}x"] += iv[0] > .5 or iv[1] < .5
    print(f"n={n:5d} span={span:2d}: " + " | ".join(f"{k}: {100*miss[k]/done[k]:.1f}% ({done[k]})" if done[k] else f"{k}: none given" for k in miss), flush=True)
for n, span in ((2500, 5), (2500, 10), (2500, 21), (60, 5), (120, 10), (300, 21), (180, 5), (360, 10)):
    run(n, span)
