"""An honest entry whose exit rule (a trailing stop) also earns, on days that trend. And: does a label stay when the same thing is asked again (new seed)? SYNTHETIC."""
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
St.register_signal("half_hour")(half_hour)
for seed, k in ((1, .004), (2, .004), (3, .006)):
    m = market(seed, k)
    for name, x in (("clock", {"at": "15:55"}), ("trail", {"at": "15:55", "trail": {"kind": "pct", "value": 0.3}}), ("stop", {"at": "15:55", "stop": {"kind": "pct", "value": 0.3}})):
        r, row, c, v = one({"symbol": "SPY", "entry": {"type": "custom", "name": "half_hour"}, "exit": x}, m, f"a6_{name}_{seed}")
        print("   placebo p", row["metrics"]["report"]["placebo"].get("p"))
