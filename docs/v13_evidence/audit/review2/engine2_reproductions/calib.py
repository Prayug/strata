"""SYNTHETIC nulls (simulated, nothing from the market). Calibration of three corrected statistics: how often a nominal 5% is 5%."""
import sys, math
sys.path.insert(0, "<scratch>/code_c2/backend")
import numpy as np
from strata.plan import stats as ST
rng = np.random.default_rng(20261211)
days = np.arange("2019-01-01", "2026-12-01", dtype="datetime64[D]")
days = days[np.is_busday(days)]
def se_of(rate, reps): return 100 * math.sqrt(rate * (1 - rate) / reps)
# (b) block_mean_interval: share of sessions whose next `span` sessions rise, on a driftless walk; true share 0.5
for span, n_days, cond in ((5, 1500, False), (5, 1500, True), (21, 1500, False), (21, 1500, True), (5, 400, False), (63, 1900, False)):
    miss = wh = 0; reps = 1500
    for _ in range(reps):
        r = rng.standard_normal(n_days + span)
        c = np.concatenate([[0.0], np.cumsum(r)])
        fwd = c[span + 1:n_days + span + 1] - c[1:n_days + 1]  # sum of the next `span` returns after session i
        y = (fwd > 0).astype(float)
        keep = np.ones(n_days, bool) if not cond else (r[:n_days] < 0)  # condition: the session itself fell (known at its close)
        out = ST.block_mean_interval(list(y[keep]), [str(d) for d in days[:n_days][keep]], span)
        if out["low"] is None: wh += 1; continue
        if not (out["low"] <= 0.5 <= out["high"]): miss += 1
    got = reps - wh
    print(f"block_mean_interval span {span:2d}, {n_days} sessions{', condition (half kept)' if cond else ''}: 95% range missed the true 0.5 in {100 * miss / max(got, 1):.1f}% of {got} (sampling error +-{se_of(0.05, max(got, 1)):.1f}); withheld {wh}; blocks {out.get('blocks')} of {out.get('block_weeks')} weeks")
# (c) session_mean_interval: mean of overlapping `span`-session returns, lag span-1, true mean 0
for span, n in ((5, 250), (5, 1000), (21, 500), (21, 1500)):
    rej = wh = 0; reps = 600
    for _ in range(reps):
        r = rng.standard_normal(n + span)
        c = np.concatenate([[0.0], np.cumsum(r)])
        x = c[span:n + span] - c[:n]
        out = ST.session_mean_interval(list(x), span - 1)
        if out["p_value"] is None: wh += 1; continue
        rej += out["p_value"] < 0.05
    print(f"session_mean_interval overlapping {span}-session sums, n {n}: p < 0.05 in {100 * rej / max(reps - wh, 1):.1f}% of {reps - wh} (sampling error +-{se_of(0.05, reps - wh):.1f}); withheld {wh}")
# (a) k_proportions: 5 groups, one true rate
for ns, p in (([250] * 5, 0.55), ([60, 300, 300, 300, 300], 0.1), ([30] * 12, 0.2), ([12, 500, 500], 0.45)):
    rej = none = 0; reps = 4000
    for _ in range(reps):
        ks = [int(rng.binomial(n, p)) for n in ns]
        out = ST.k_proportions(ks, ns)
        if out is None: none += 1; continue
        rej += out["p_value"] < 0.05
    print(f"k_proportions groups {ns} rate {p}: p < 0.05 in {100 * rej / max(reps - none, 1):.1f}% of {reps - none} (sampling error +-{se_of(0.05, reps - none):.1f}); no test {none}")
