"""market of a6. SYNTHETIC."""
from lib import *
S = 1540
def market(seed, k):
    g = np.random.default_rng(seed); e = g.normal(0, 4e-4, (S, M)); r = np.empty((S, M)); r[:, 0] = e[:, 0]
    slow = np.zeros(S)
    for t in range(1, M):  # momentum inside the day: the return leans the way of the last hour or so
        slow = 0.985 * slow + r[:, t - 1]
        r[:, t] = e[:, t] + k * slow
    return D.from_arrays(days(S, "2016-01-04"), {"SPY": bars_from(r, g.normal(0, .004, S), seed)}, vix_prev=15 + 5 * g.random(S), label=f"SYNTHETIC trend {seed} {k}")
def half_hour(d, sym, p):
    b = d.symbols[sym]
    return np.full(len(d), 30), np.where(b.close[:, 29] > b.open[:, 0], 1, -1)
