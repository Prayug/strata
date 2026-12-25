# whole daily table (1993-2021) against the first implementation, and the bond return its size implies
import json, runpy, numpy as np, datetime as dt
H = "@V15_WORK@/work/repl-B"; V = "@V15_WORK@/registry/vec"; ROOT = "@V15_WORK@/dev"
ID = {"month_end_rebalance": "dev-2fe814b560ed99fe-cc4ebe2b", "expiry_settlement": "dev-75800616107e739d-0cbcb9af", "known_clock_book": "dev-b049394fdbb75288-a85cc764"}
K = runpy.run_path(f"{H}/repl_known_clock_book.py"); t = K["Tables"](ROOT, ("dev",)); out = {}
for f, i in ID.items():
    a = np.load(f"{H}/own_{f}_whole_table.npz"); b = np.load(f"{V}/{i}.npz"); D = b["dates"].astype("datetime64[D]"); x = np.searchsorted(a["dates"], D); assert (a["dates"][x] == D).all()
    na, nb, ta, tb = a["net"][x], b["net"], a["traded"][x], b["traded"]; d = na - nb; m16 = D >= np.datetime64("2016-01-04")
    print(f"\n== {f}: days {len(D)}, traded here {ta.sum()} there {tb.sum()}, mean net here {na.mean():.4f} there {nb.mean():.4f}; largest difference {abs(d).max():.2f}; days > 0.1 bp {(abs(d) > .1).sum()}, > 1 bp {(abs(d) > 1).sum()}; since 2016 there {nb[m16].mean():.4f} here {na[m16].mean():.4f}")
    print("  held here, not there:", [str(q) for q in D[ta & ~tb]], "| held there, not here:", [str(q) for q in D[tb & ~ta]])
    big = np.flatnonzero(abs(d) > 1); print("  days > 1 bp:", [(str(D[j]), round(float(na[j]), 1), round(float(nb[j]), 1)) for j in big])
    out[f] = dict(days=len(D), traded_here=int(ta.sum()), traded_there=int(tb.sum()), mean_here=na.mean(), mean_there=nb.mean(), largest=abs(d).max(), over_0p1=int((abs(d) > .1).sum()), over_1=[str(q) for q in D[big]], mean_here_2016=na[m16].mean(), mean_there_2016=nb[m16].mean())
json.dump(out, open(f"{H}/comparison.json", "w"), indent=1, default=float)
# size their record implies, month by month, from the days with the largest move of the first leg
b = np.load(f"{V}/{ID['month_end_rebalance']}.npz"); D = b["dates"].astype("datetime64[D]"); pos = {d: j for j, d in enumerate(D)}; tr, _ = K["month_end"](t); rows = []
for z in tr:
    if not z["key"].endswith("before") or abs(z["g"]) >= .0399: continue
    h = z["held"][1:-1]
    if len(h) == 0: continue
    h = h[np.argmax(abs(t.r[h]))]; j = pos.get(t.d[h])
    if j is None or abs(t.r[h]) < .002: continue
    y, m = map(int, z["key"][:7].split("-")); k0, k6 = t.upto(dt.date(y, m, 1) - K["DAY"]), t.upto(K["scheduled"](y, m)[-6]); w = -b["net"][j] / 1e4 / t.r[h]
    y0, y1 = t.ten_year(t.d[k0]), t.ten_year(t.d[k6]); eq = np.prod(1 + t.r[k0 + 1:k6 + 1]) - 1; n = (t.d[k6] - t.d[k0]).astype(int); Y = np.array([t.ten_year(t.d[k]) for k in range(k0, k6 + 1)])
    rows.append((y + m / 12, eq - w * .04, y0, y1, n, k6 - k0, K["bond_return"](y0, y1, n), Y))
imp = np.array([r[1] for r in rows]); y0, y1, n, s, mine = (np.array([r[k] for r in rows]) for k in range(2, 7)); print("\nmonths with an unclipped size:", len(rows), "| implied Treasury return there less mine, bp: mean", (1e4 * (imp - mine)).mean().round(3), "largest", abs(1e4 * (imp - mine)).max().round(2))
def par(y, dy, T=10):                                      # price change of a par bond of T years for a yield change
    q = (1 + (y + dy) / 2) ** (-np.arange(1, 2 * T + 1)); return y / 2 * q.sum() + q[-1] - 1
def dur(y): return (1 - (1 + y / 2) ** -20) / y
C = {"mine": mine, "duration, carry n/365": np.array([a * k / 365 - dur(a) * (b_ - a) for a, b_, k in zip(y0, y1, n)]),
     "daily: carry y/252 - duration(y prev) dy": np.array([np.prod(1 + r[7][:-1] / 252 - np.array([dur(q) for q in r[7][:-1]]) * np.diff(r[7])) - 1 for r in rows]),
     "daily: carry y/252 + par bond reprice": np.array([np.prod([1 + a / 252 + par(a, b_ - a) for a, b_ in zip(r[7][:-1], r[7][1:])]) - 1 for r in rows]),
     "daily: carry y/252 + par bond reprice, summed": np.array([sum(a / 252 + par(a, b_ - a) for a, b_ in zip(r[7][:-1], r[7][1:])) for r in rows]),
     "daily: carry y/252 - duration dy + convexity": np.array([np.prod([1 + a / 252 - dur(a) * (b_ - a) + .5 * 85 * (b_ - a) ** 2 for a, b_ in zip(r[7][:-1], r[7][1:])]) - 1 for r in rows]),
     "one step: y0 n/365 + par bond reprice": np.array([a * k / 365 + par(a, b_ - a) for a, b_, k in zip(y0, y1, n)]),
     "one step: y0 sessions/252 + par bond reprice": np.array([a * k / 252 + par(a, b_ - a) for a, b_, k in zip(y0, y1, s)])}
for k, v in C.items(): e = 1e4 * (imp - v); print(f"  {k:50s} mean {e.mean():7.3f} bp  rms {np.sqrt((e ** 2).mean()):7.3f}  largest {abs(e).max():7.3f}")
