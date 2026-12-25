"""An honest walk-forward rule: it learns from the sessions before each day only, and starts to trade after its first three years. SYNTHETIC."""
from lib import *
S = 1512
g = np.random.default_rng(6); ret = g.normal(0, 4e-4, (S, M)); ret[:, 31:330] += np.sign(ret[:, :30].sum(axis=1))[:, None] * 12e-4 / 299
m = D.from_arrays(days(S, "2016-01-04"), {"SPY": bars_from(ret, g.normal(0, .004, S), 6)}, vix_prev=15 + 5 * g.random(S), label="SYNTHETIC walk")
def learner(first):
    def f(d, sym, p):
        """side of the first half hour, with or against it as it paid on all sessions before"""
        b = d.symbols[sym]; x = np.nan_to_num(b.close[:, 29] / b.open[:, 0] - 1); y = np.nan_to_num(b.open[:, 330] / b.open[:, 30] - 1)
        paid = np.cumsum(np.sign(x) * y); known = np.r_[0.0, paid[:-1]]
        side = np.where(np.sign(x) * np.sign(known) >= 0, 1, -1)
        return np.where((np.arange(len(d)) >= first) & (known != 0), 30, -1), side
    return f
for years, first in ((1, 252), (2, 504), (3, 756), (4, 1008)):
    St.register_signal(f"walk{years}")(learner(first))
    one({"symbol": "SPY", "entry": {"type": "custom", "name": f"walk{years}"}, "exit": {"at": "15:00"}}, m, f"a10_{years}y")
