# exact Treasury return implied by the other side's sizes (unclipped months), and what the remainder against a one-step reprice depends on
import runpy, numpy as np, datetime as dt
H = "@V15_WORK@/work/repl-B"; V = "@V15_WORK@/registry/vec"; ROOT = "@V15_WORK@/dev"
K = runpy.run_path(f"{H}/repl_month_end_rebalance.py"); t = K["Tables"](ROOT, ("dev",)); b = np.load(f"{V}/dev-2fe814b560ed99fe-cc4ebe2b.npz"); D = b["dates"].astype("datetime64[D]"); pos = {q: j for j, q in enumerate(D)}; R = []
def pv(c, y): q = (1 + y / 2) ** (-np.arange(1, 21)); return c / 2 * q.sum() + q[-1]
def dur(y): return (1 - (1 + y / 2) ** -20) / y
def cvx(y): k = np.arange(1, 21); q = (1 + y / 2) ** (-k); return ((y / 2 * k * (k + 1) * q).sum() + 20 * 21 * q[-1]) / 4 / (1 + y / 2) ** 2
for z in K["month_end"](t)[0]:
    if not z["key"].endswith("before") or abs(z["g"]) >= .0395 or len(z["held"]) < 4: continue
    ks = z["held"][1:-1]; h = ks[np.argmax(abs(t.r[ks]))]; y, m = map(int, z["key"][:7].split("-")); k0, k6 = t.upto(dt.date(y, m, 1) - K["DAY"]), t.upto(K["scheduled"](y, m)[-6])
    w = -b["net"][pos[t.d[h]]] / 1e4 / t.r[h]; eq = np.prod(1 + t.r[k0 + 1:k6 + 1]) - 1; eq2 = (t.c[k6] + t.v[k0 + 1:k6 + 1].sum()) / t.c[k0] - 1
    R.append((z["key"][:7], eq - .04 * w, t.ten_year(t.d[k0]), t.ten_year(t.d[k6]), (t.d[k6] - t.d[k0]).astype(int), k6 - k0, eq, eq2 - eq))
nm = [r[0] for r in R]; imp, y0, y1, n, s, eq, dd = (np.array([r[k] for r in R]) for k in range(1, 8)); dy = y1 - y0
for lab, base in (("full reprice", np.array([pv(a, c) - 1 for a, c in zip(y0, y1)])), ("duration", -np.array([dur(a) for a in y0]) * dy), ("duration + convexity", np.array([-dur(a) * q + .5 * cvx(a) * q * q for a, q in zip(y0, dy)]))):
    e = imp - base; X = np.c_[y0 * n, y0 * s, dy * n, dy, dy ** 2, dy ** 3, y0 * dy, dd]; beta, *_ = np.linalg.lstsq(X, e, rcond=None); u = 1e4 * (e - X @ beta)
    print(lab, "| coefficients", dict(zip(("y0 n (1/365=0.002740, 1/365.25=0.002738, 1/360=0.002778)", "y0 sessions", "dy n", "dy", "dy2", "dy3", "y0 dy", "dividend"), np.round(beta, 6))), "left over bp: rms", np.sqrt((u ** 2).mean()).round(5), "largest", abs(u).max().round(4), nm[abs(u).argmax()])
e = 1e4 * (imp - y0 * n / 365.25 - np.array([pv(a, c) - 1 for a, c in zip(y0, y1)])); o = np.argsort(-abs(e))[:12]; print("largest left over:", [(nm[j], round(float(e[j]), 3), "y0", round(1e2 * y0[j], 2), "dy bp", round(1e4 * dy[j], 1), "n", int(n[j])) for j in o])
