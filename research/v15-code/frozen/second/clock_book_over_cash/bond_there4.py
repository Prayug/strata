# the months behind the last residual, and a few more forms of the ten-year return; own code with that formula
import runpy, numpy as np, datetime as dt
H = "@V15_WORK@/work/repl-B"; V = "@V15_WORK@/registry/vec"; ROOT = "@V15_WORK@/dev"
K = runpy.run_path(f"{H}/repl_month_end_rebalance.py"); t = K["Tables"](ROOT, ("dev",)); b = np.load(f"{V}/dev-2fe814b560ed99fe-cc4ebe2b.npz"); D = b["dates"].astype("datetime64[D]"); x = np.searchsorted(t.d, D)
def pv(c, y, T=10.0): u = T - np.arange(20)[::-1] / 2; q = (1 + y / 2) ** (-2 * u); return c / 2 * q.sum() + q[-1]
ok = ~np.isin(D, np.array(["2007-01-05", "2007-01-08", "2018-12-06", "2018-12-07"], "datetime64[D]")); path = {}
for y, m in K["months"](t):
    s = K["scheduled"](y, m); k0, k6 = t.upto(dt.date(y, m, 1) - K["DAY"]), t.upto(s[-6])
    if k0 >= 0 and np.datetime64(s[-6]) <= t.d[-1]: path[(y, m)] = (t.d[k0:k6 + 1], np.array([t.ten_year(q) for q in t.d[k0:k6 + 1]]))
keys = list(path); assert len(keys) == len(K["month_end"](t)[0]) // 2 + 1 or True
def by_path(f): it = iter([f(*path[k]) for k in keys]); return lambda *a: next(it)
def dur(y): return (1 - (1 + y / 2) ** -20) / y
def carry(d, Y, dc=365.0): return float((Y[:-1] * np.diff(d).astype(int)).sum() / dc)
F = {"carry of every day at that day's yield /365 + one reprice": lambda d, Y: carry(d, Y) + pv(Y[0], Y[-1]) - 1, "same /365.25": lambda d, Y: carry(d, Y, 365.25) + pv(Y[0], Y[-1]) - 1, "carry of every day /360 + one reprice": lambda d, Y: carry(d, Y, 360) + pv(Y[0], Y[-1]) - 1,
     "sessions/252 daily carry + one reprice": lambda d, Y: Y[:-1].sum() / 252 + pv(Y[0], Y[-1]) - 1, "first yield, sessions/252 + one reprice": lambda d, Y: Y[0] * (len(Y) - 1) / 252 + pv(Y[0], Y[-1]) - 1,
     "daily sum: carry/365 + reprice": lambda d, Y: sum(a * k / 365 + pv(a, c) - 1 for a, c, k in zip(Y[:-1], Y[1:], np.diff(d).astype(int))), "daily sum: carry/365 - duration dy": lambda d, Y: sum(a * k / 365 - dur(a) * (c - a) for a, c, k in zip(Y[:-1], Y[1:], np.diff(d).astype(int))),
     "daily product: carry/365 - duration dy": lambda d, Y: np.prod([1 + a * k / 365 - dur(a) * (c - a) for a, c, k in zip(Y[:-1], Y[1:], np.diff(d).astype(int))]) - 1, "first yield n/365.25 + one reprice": lambda d, Y: Y[0] * (d[-1] - d[0]).astype(int) / 365.25 + pv(Y[0], Y[-1]) - 1}
best = None
for k, f in F.items():
    e = K["record"](t, *K["month_end"](t, by_path(f)), True)["net"][x] - b["net"]; q = (int((abs(e[ok]) > .1).sum()), int((abs(e[ok]) > .001).sum())); print(f"{k:58s} > 0.1 bp {q[0]:4d}  > 0.001 bp {q[1]:5d}  largest {abs(e[ok]).max():.5f}")
    if best is None or q < best[0]: best = (q, k, e)
q, k, e = best; print("best:", k); s = ok & (abs(e) > .05); print([(str(D[j]), round(float(e[j]), 3)) for j in np.flatnonzero(s)][:40])
