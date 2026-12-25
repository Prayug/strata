# what is left after the other side's bond formula: which months, and does the way SPY's dividend is added explain it
import runpy, numpy as np, datetime as dt
H = "@V15_WORK@/work/repl-B"; V = "@V15_WORK@/registry/vec"; ROOT = "@V15_WORK@/dev"
K = runpy.run_path(f"{H}/repl_month_end_rebalance.py"); t = K["Tables"](ROOT, ("dev",)); b = np.load(f"{V}/dev-2fe814b560ed99fe-cc4ebe2b.npz"); D = b["dates"].astype("datetime64[D]"); x = np.searchsorted(t.d, D)
def pv(a, c): q = (1 + c / 2) ** (-np.arange(1, 21)); return a / 2 * q.sum() + q[-1]
ok = ~np.isin(D, np.array(["2007-01-05", "2007-01-08", "2018-12-06", "2018-12-07"], "datetime64[D]")); mo = D.astype("datetime64[M]").astype(int) % 12 + 1
def go(label, bond, r6=None):
    keep = t.r.copy(); tr = K["month_end"](t, bond) if r6 is None else r6(bond); t.r = keep
    d = K["record"](t, *tr, True)["net"][x] - b["net"]; s = abs(d) > .001; print(f"{label:62s} > 0.1 bp {int((abs(d) > .1)[ok].sum()):4d}  > 0.001 bp {int((s & ok).sum()):5d}  largest {abs(d[ok]).max():.5f}  by month {[int((s & ok & (mo == m)).sum()) for m in range(1, 13)]}"); return d
for dc in (365.0, 365.25):
    go(f"simple carry n/{dc}", lambda a, c, n: a * n / dc + pv(a, c) - 1); go(f"compound carry (1+y/2)^(2n/{dc})", lambda a, c, n: (1 + a / 2) ** (2 * n / dc) - 1 + pv(a, c) - 1); go(f"price times (1 + y n/{dc})", lambda a, c, n: pv(a, c) * (1 + a * n / dc) - 1)
def simple_div(bond):                                       # SPY: (last close + dividends) / first close, dividends not reinvested
    tr = K["month_end"](t, bond); out = []
    for z in tr[0]:
        y, m = map(int, z["key"][:7].split("-")); k0, k6 = t.upto(dt.date(y, m, 1) - K["DAY"]), t.upto(K["scheduled"](y, m)[-6]); g0 = z["g"]; e0 = np.prod(1 + t.r[k0 + 1:k6 + 1]) - 1; e1 = (t.c[k6] + t.v[k0 + 1:k6 + 1].sum()) / t.c[k0] - 1
        w = float(np.clip((g0 - e0 + e1) / .04, -1, 1)); s = -1 if z["key"].endswith("before") else 1; z["weight"] = s * w; z["ret"] = s * w * t.r[z["held"]]; z["sides"] = {k: abs(w) * (v > 0) for k, v in z["sides"].items()}; z["at"] = {k: abs(w) for k in z["at"]}; out.append(z)
    return out, tr[1]
for dc in (365.0, 365.25): go(f"simple carry n/{dc}, SPY's dividend not reinvested", lambda a, c, n: a * n / dc + pv(a, c) - 1, simple_div)
