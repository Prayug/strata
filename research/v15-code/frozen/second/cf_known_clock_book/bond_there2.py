# last candidates for the other side's ten-year return (one step, second order), then: my code with that formula against their record
import runpy, numpy as np, datetime as dt
H = "@V15_WORK@/work/repl-B"; V = "@V15_WORK@/registry/vec"; ROOT = "@V15_WORK@/dev"
K = runpy.run_path(f"{H}/repl_month_end_rebalance.py"); t = K["Tables"](ROOT, ("dev",)); b = np.load(f"{V}/dev-2fe814b560ed99fe-cc4ebe2b.npz"); D = b["dates"].astype("datetime64[D]"); x = np.searchsorted(t.d, D); m16 = D >= np.datetime64("2016-01-04")
def pv(y, dy, T=10.0): q = (1 + (y + dy) / 2) ** (-np.arange(1, 2 * T + 1)); return y / 2 * q.sum() + q[-1]
def dur(y): return (1 - (1 + y / 2) ** -20) / y
def cvx(y): k = np.arange(1, 21); q = (1 + y / 2) ** (-k); return ((y / 2 * k * (k + 1) * q).sum() + 20 * 21 * q[-1]) / 4 / (1 + y / 2) ** 2
C = {}
for nme, dc in (("365", 365.0), ("365.25", 365.25)):
    C[f"carry n/{nme}, full reprice"] = lambda a, c, n, dc=dc: a * n / dc + pv(a, c - a) - 1
    C[f"carry n/{nme}, duration + convexity"] = lambda a, c, n, dc=dc: a * n / dc - dur(a) * (c - a) + .5 * cvx(a) * (c - a) ** 2
    C[f"carry n/{nme}, duration at the average yield"] = lambda a, c, n, dc=dc: a * n / dc - dur((a + c) / 2) * (c - a)
    C[f"carry n/{nme}, annual coupons reprice"] = lambda a, c, n, dc=dc: a * n / dc + a * (1 - (1 + c) ** -10) / c + (1 + c) ** -10 - 1
    C[f"carry n/{nme}, reprice at 10y less elapsed"] = lambda a, c, n, dc=dc: a * n / dc + a / c * (1 - (1 + c / 2) ** (-2 * (10 - n / dc))) + (1 + c / 2) ** (-2 * (10 - n / dc)) - 1
    C[f"average-yield carry n/{nme}, full reprice"] = lambda a, c, n, dc=dc: (a + c) / 2 * n / dc + pv(a, c - a) - 1
for k, f in C.items():
    r = K["record"](t, *K["month_end"](t, f), True)["net"][x]; d = r - b["net"]; ok = ~np.isin(D, np.array(["2007-01-05", "2007-01-08", "2018-12-06", "2018-12-07"], "datetime64[D]"))
    print(f"{k:50s} days > 0.1 bp {int((abs(d[ok]) > .1).sum()):4d}  > 0.001 bp {int((abs(d[ok]) > .001).sum()):4d}  largest {abs(d[ok]).max():.5f}  since 2016 > 0.1 bp {int((abs(d[ok & m16]) > .1).sum())}")
