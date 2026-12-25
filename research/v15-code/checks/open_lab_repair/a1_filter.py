"""An honest custom signal (only reads closed bars) with an ordinary built-in filter that has the edge. SYNTHETIC market."""
from lib import *
S = 1540
def market(seed, bp):
    g = np.random.default_rng(seed)
    vix = np.empty(S); v = np.log(17)
    for i in range(S):
        v += 0.05 * (np.log(17) - v) + g.normal(0, .07); vix[i] = np.exp(v)
    sd = 0.0004 * vix / 17
    ret = g.normal(0, 1, (S, M)) * sd[:, None]
    ret[:, 60:330] += np.where(vix > 20, bp, 0)[:, None] * 1e-4 / 270  # on nervous days the price rises between 10:30 and 15:00
    return D.from_arrays(days(S, "2016-01-04"), {"SPY": bars_from(ret, g.normal(0, .004, S), seed)}, vix_prev=vix, label=f"SYNTHETIC filter {seed}")
def cross_up(d, sym, p):
    """long at the first close above the session's average price so far, from 10:30 on"""
    b = d.symbols[sym]; c = np.nan_to_num(b.close); n = np.arange(1, M + 1)
    avg = np.cumsum(c, axis=1) / n
    hit = (c > avg) & (np.arange(M) >= 60) & (np.arange(M) < 300) & np.isfinite(b.close)
    at = np.where(hit.any(axis=1), hit.argmax(axis=1) + 1, -1)
    return at, np.ones(len(d), int)
def first_hour(d, sym, p):
    """long at 10:31 when the first hour fell, a rule of its own"""
    b = d.symbols[sym]
    return np.where(b.close[:, 59] < b.open[:, 0], 61, -1), np.ones(len(d), int)
if __name__ == "__main__":
    St.register_signal("cross_up")(cross_up); St.register_signal("first_hour_down")(first_hour)
    for seed, bp in ((1, 25), (2, 25), (3, 25)):
        m = market(seed, bp)
        for name in ("cross_up", "first_hour_down"):
            one({"symbol": "SPY", "entry": {"type": "custom", "name": name}, "filters": [{"feature": "vix_prev", "min": 20}], "exit": {"at": "15:00"}}, m, f"a1_{name}_{seed}")
        one({"symbol": "SPY", "entry": {"type": "time", "at": "10:31"}, "direction": "long", "filters": [{"feature": "vix_prev", "min": 20}], "exit": {"at": "15:00"}}, m, f"a1_clock_{seed}")
    print(E15.VERSION)
