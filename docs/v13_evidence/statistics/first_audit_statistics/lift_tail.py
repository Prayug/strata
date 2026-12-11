"""strata.research.robust.lift_test: the small p-values that survive a correction for many hypotheses. Synthetic, true null.

Hits and the condition both arrive in runs (a two-state Markov chain, the repository's own simulate_clustered_binary). The
resampled p-value cannot go below 1/(draws+1); robust._p_from_draws then replaces a p-value near that floor by the SMALLER of
itself and a t-approximation. Shown: how often a true null gets below the levels a Holm/Bonferroni correction for 60
configurations needs (0.10/60 and 0.05/60), with the t-approximation (what the code returns) and without it (the plain
share of resamples, floored at 1/(draws+1))."""
import sys
from datetime import date, timedelta

import numpy as np

from strata.research import robust as R

SIMS = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
N = 1500
d, days = date(2012, 1, 3), []
while len(days) < N:
    if d.weekday() < 5:
        days.append(d.isoformat())
    d += timedelta(days=1)
days = np.array(days)
orig = R._p_from_draws
raw = []


def spy(draws, est, se, dof):
    raw.append(float((1 + (np.abs(draws - est) >= abs(est) - 1e-15).sum()) / (1 + draws.size)))
    return orig(draws, est, se, dof)


R._p_from_draws = spy
LEVELS = (0.05, 0.01, 0.10 / 60, 0.05 / 60)
for pers, reps in ((0.0, 1000), (0.5, 1000), (0.8, 1000)):
    rng = np.random.default_rng(int(pers * 10) + 40)
    fin, rw = [], []
    for s in range(SIMS):
        y = R.simulate_clustered_binary(N, 0.3, pers, rng).astype(float)
        m = R.simulate_clustered_binary(N, 0.1, pers, rng).astype(bool)
        raw.clear()
        r = R.lift_test(y[m], days[m], y[~m], days[~m], "week", reps, seed=s)
        if r["p_value"] is None:
            continue
        fin.append(r["p_value"])
        rw.append(raw[-1])
    fin, rw = np.array(fin), np.array(rw)
    print(f"persistence {pers}: {len(fin)} histories, {reps} resamples (as hypothesis.run_plan uses)")
    for a in LEVELS:
        print(f"    p < {a:.5f}: returned p-value {100 * np.mean(fin < a):5.2f}%   plain resampled share {100 * np.mean(rw < a):5.2f}%   nominal {100 * a:.2f}%")
