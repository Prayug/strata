"""The 'significant' mark of a sensitivity map (strata.research.sensitivity.underlying_map: week-resampled p-value from
evidence.compare, Holm over the cells, 400 resamples) on histories where NO cell has any effect. Synthetic, known answer:
closes follow a driftless random walk with independent daily moves. Cells as in the preset 'streak_vs_horizon': after at
least k consecutive lower closes (k = 1..6), is the close h sessions later higher (h = 1, 3, 5, 10)? 24 cells a map.
A sound family-wise 5% correction marks at least one cell in at most 5% of maps."""
import sys
from datetime import date, timedelta

import numpy as np

from strata.research import evidence as EV
from strata.research import robust as R

SIMS = int(sys.argv[1]) if len(sys.argv) > 1 else 300
N = 2500
d, days = date(2014, 1, 2), []
while len(days) < N:
    if d.weekday() < 5:
        days.append(d.isoformat())
    d += timedelta(days=1)
DAYS = np.array(days)
rng = np.random.default_rng(77)
maps_marked = cells_marked = 0
raw_small = 0
tot_cells = 0
for s in range(SIMS):
    r = rng.normal(0, 0.01, N)
    c = 100 * np.exp(np.cumsum(r))
    streak = np.zeros(N, int)
    for i in range(1, N):
        streak[i] = streak[i - 1] + 1 if c[i] < c[i - 1] else 0
    ps, thin = [], []
    for h in (1, 3, 5, 10):
        ok = np.zeros(N, bool)
        ok[10:N - h] = True
        up = np.zeros(N, bool)
        up[:N - h] = c[h:] > c[:N - h]
        code = np.where(ok, np.where(up, 0, 2), -1)
        end = np.zeros(N)
        end[:N - h] = (c[h:] / c[:N - h] - 1) * 100
        for k in range(1, 7):
            q = ok & (streak >= k)
            e = EV.compare(DAYS, code, end, q, ok, "up", reps=400, return_ci=True)
            ps.append(e["p_value"])
            thin.append(e["n"] < 30)
    adj = R.adjust(ps, "holm")
    marked = sum(1 for a, t in zip(adj, thin) if a is not None and a < 0.05 and not t)
    maps_marked += bool(marked)
    cells_marked += marked
    raw_small += sum(1 for p in ps if p is not None and p < 0.05 / 24)
    tot_cells += sum(1 for p in ps if p is not None)
print(f"{SIMS} maps of 24 cells with no effect anywhere: maps with at least one cell marked 'significant': {maps_marked} = {100 * maps_marked / SIMS:.1f}% (sound: at most 5%); cells marked in all: {cells_marked}")
print(f"single cells with p below 0.05/24 = {0.05 / 24:.5f}: {raw_small} of {tot_cells} = {100 * raw_small / max(tot_cells, 1):.3f}% (nominal {100 * 0.05 / 24:.3f}%)")
