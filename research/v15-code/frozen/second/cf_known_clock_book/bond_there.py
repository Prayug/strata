# which ten-year return the other side's sizes imply: more candidates, now with calendar-day accrual between sessions
import runpy, numpy as np, datetime as dt
H = "@V15_WORK@/work/repl-B"; V = "@V15_WORK@/registry/vec"; ROOT = "@V15_WORK@/dev"
K = runpy.run_path(f"{H}/repl_known_clock_book.py"); t = K["Tables"](ROOT, ("dev",))
b = np.load(f"{V}/dev-2fe814b560ed99fe-cc4ebe2b.npz"); D = b["dates"].astype("datetime64[D]"); pos = {d: j for j, d in enumerate(D)}; rows = []
def price(c, y, T=10.0, k=20): u = T - np.arange(k)[::-1] / 2; q = (1 + y / 2) ** (-2 * u); return c / 2 * q.sum() + q[-1]
for z in K["month_end"](t)[0]:
    if not z["key"].endswith("before") or abs(z["g"]) >= .0399: continue
    h = z["held"][1:-1]
    if len(h) == 0: continue
    h = h[np.argmax(abs(t.r[h]))]; j = pos.get(t.d[h])
    if j is None or abs(t.r[h]) < .004: continue
    y, m = map(int, z["key"][:7].split("-")); k0, k6 = t.upto(dt.date(y, m, 1) - K["DAY"]), t.upto(K["scheduled"](y, m)[-6]); w = -b["net"][j] / 1e4 / t.r[h]
    eq = np.prod(1 + t.r[k0 + 1:k6 + 1]) - 1; Y = np.array([t.ten_year(t.d[k]) for k in range(k0, k6 + 1)]); n = np.diff(t.d[k0:k6 + 1]).astype(int); rows.append((z["key"][:7], eq - w * .04, Y, n, 1e4 * 1e-4 / abs(t.r[h])))
imp = np.array([r[1] for r in rows]); print("months", len(rows))
def chain(f): return np.array([np.prod([1 + f(a, c, k) for a, c, k in zip(Y[:-1], Y[1:], n)]) - 1 for _, _, Y, n, _ in rows])
def one(f): return np.array([f(Y[0], Y[-1], n.sum()) for _, _, Y, n, _ in rows])
fs = {"y n/365 + reprice": lambda a, c, k: a * k / 365 + price(a, c) - 1, "y n/365.25 + reprice": lambda a, c, k: a * k / 365.25 + price(a, c) - 1, "y n/360 + reprice": lambda a, c, k: a * k / 360 + price(a, c) - 1, "reprice (1 + y n/365)": lambda a, c, k: price(a, c) * (1 + a * k / 365) - 1,
      "new yield accrual": lambda a, c, k: c * k / 365 + price(a, c) - 1, "aged bond, dirty (mine)": lambda a, c, k: K["bond_return"](a, c, k), "aged bond 365": lambda a, c, k: price(a, c, 10 - k / 365) - 1}
for nme, how in (("one step", one), ("every session", chain)):
    for k, f in fs.items(): e = 1e4 * (imp - how(f)); print(f"  {nme:14s} {k:26s} mean {e.mean():7.4f} bp  rms {np.sqrt((e ** 2).mean()):7.4f}  largest {abs(e).max():7.4f}")
e = 1e4 * (imp - chain(fs["y n/365 + reprice"])); print("worst months", [(rows[j][0], round(float(e[j]), 3)) for j in np.argsort(-abs(e))[:8]])
