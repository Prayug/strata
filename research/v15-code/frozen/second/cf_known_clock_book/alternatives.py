# how much each open reading of the words moves the figures (2016-2021, development tables; written before the register was opened)
import runpy, json, numpy as np, datetime as dt
H = "@V15_WORK@/work/repl-B"; ROOT = "@V15_WORK@/dev"
K = runpy.run_path(f"{H}/repl_known_clock_book.py"); t = K["Tables"](ROOT, ("dev",)); lo, hi = t.window; keep = (t.d >= lo) & (t.d <= hi)
rec = lambda tr: K["record"](t, tr[0], tr[1], False)["net"]
base_m, base_e = K["month_end"](t), K["expiry"](t); nm, ne = rec(base_m), rec(base_e); out = {}
def show(name, x, ref):
    d = x - ref; out[name] = dict(mean_net_per_day=x.mean(), change=x.mean() - ref.mean(), largest_day=float(abs(d).max()), days_over_0p1bp=int((abs(d) > .1).sum())); print(f"{name:75s} mean {x.mean():7.4f}  change {x.mean() - ref.mean():8.4f}  largest day {abs(d).max():8.2f}  days > 0.1 bp {int((abs(d) > .1).sum())}")
show("month end, as written", nm, nm)
def dur(y0, y1, days):                                   # carry less modified duration times the change, no convexity
    D = (1 - (1 + y0 / 2) ** -20) / y0; return y0 * days / 365.25 - D * (y1 - y0)
show("bond: duration only", rec(K["month_end"](t, dur)), nm)
def convex(y0, y1, days):
    D = (1 - (1 + y0 / 2) ** -20) / y0; q = (1 + y0 / 2) ** (-np.arange(1, 21)); n = np.arange(1, 21); C = ((y0 / 2 * n * (n + 1) * q).sum() + 20 * 21 * q[-1]) / 4 / (1 + y0 / 2) ** 2
    return y0 * days / 365.25 - D * (y1 - y0) + C / 2 * (y1 - y0) ** 2
show("bond: duration and convexity", rec(K["month_end"](t, convex)), nm)
def chained(day_count):
    seq = []
    for y, m in K["months"](t):
        s = K["scheduled"](y, m)
        if np.datetime64(s[-6]) > t.d[-1]: break
        k0, k6 = t.upto(dt.date(y, m, 1) - K["DAY"]), t.upto(s[-6]); Y = [t.ten_year(t.d[k]) for k in range(max(k0, 0), k6 + 1)]
        seq.append(np.prod([1 + K["bond_return"](Y[j], Y[j + 1], (t.d[k0 + j + 1] - t.d[k0 + j]).astype(int) if day_count else 365.25 / 252) for j in range(len(Y) - 1)]) - 1)
    return seq
for dc, nme in ((True, "calendar days"), (False, "1/252 a session")):
    it = iter(chained(dc)[1:]); show(f"bond: new ten-year par bond every session, {nme}", rec(K["month_end"](t, lambda *a: next(it))), nm)
show("bond: no Treasury leg (SPY's own return)", rec(K["month_end"](t, lambda *a: 0.0)), nm)
v = t.v.copy(); r = t.r.copy(); t.r = r.copy(); t.r[1:] = t.c[1:] / t.c[:-1] - 1; g_price = K["month_end"](t); t.r = r
for x, y in zip(g_price[0], base_m[0]): x["ret"] = x["weight"] * r[x["held"]]
show("g without SPY's dividend", rec(g_price), nm)
yd = t.yd.copy(); t.yd = yd + np.timedelta64(1, "D"); show("yield of the day before session -6 and before month end (H.15 as printed)", rec(K["month_end"](t)), nm); t.yd = yd
def shares(tr):                                          # one order at the start, no daily resizing: P&L on the entry price
    for x in tr[0]:
        h = x["held"]; x["ret"] = x["weight"] * (t.c[h] + t.v[h] - t.c[h - 1]) / t.c[x["enter"]]
    return tr
show("month end: fixed number of shares inside a leg", rec(shares(K["month_end"](t))), nm)
show("expiry, as written", ne, ne)
def exp_alt(fn):
    tr = K["expiry"](t)
    for x in tr[0]:
        k = x["leave"]; o, src = fn(k); x["ret"] = np.array([(o + t.v[k]) / t.c[k - 1] - 1 - (t.c[k] / o - 1)])
    return tr
show("opening: the daily file always", rec(exp_alt(lambda k: (t.o[k], ""))), ne)
show("opening: first price of the 09:30 minute always", rec(exp_alt(lambda k: (t.first[0, k], ""))), ne)
def fixed(tr, comp):
    for x in tr[0]:
        k = x["leave"]; o = x["open"]; n, d = (o + t.v[k]) / t.c[k - 1] - 1, t.c[k] / o - 1
        x["ret"] = np.array([(1 + n) * (1 - d) - 1 if comp else n - (t.c[k] - o) / t.c[k - 1]])
    return tr
show("expiry: same number of shares short as long", rec(fixed(K["expiry"](t), False)), ne)
show("expiry: second half on the morning's equity (compounded)", rec(fixed(K["expiry"](t), True)), ne)
t.v = np.zeros_like(v); show("expiry: dividend forgotten (raw prices)", rec(K["expiry"](t)), ne); t.v = v
f = K["nth"]; miss = sum(1 for x in base_e[0] if keep[x["leave"]] and "holiday" in x["note"]); print("expiries on a Thursday in the window:", miss)
rows = [(str(t.d[x["leave"]]), round(x["open"], 3), round(t.o[x["leave"]], 3), round(t.first[0, x["leave"]], 3), round(1e4 * (t.o[x["leave"]] / t.first[0, x["leave"]] - 1), 2), x["note"]) for x in base_e[0] if keep[x["leave"]]]
print("expiry opens: used, daily file, first minute, difference in bp"); [print(*z) for z in rows if abs(z[4]) > .5 or "first" in z[5]]
print("of", len(rows), "expiries, exact:", sum(abs(z[2] - z[3]) < .0051 for z in rows), "source counts", {k: sum(z[5].split(";")[0] == k for z in rows) for k in ("daily", "first minute", "daily, unchecked")})
early = [x for x in base_e[0] if not keep[x["leave"]]]; print("before 2016: expiries", len(early), "with open equal to the previous close:", [str(t.d[x["leave"]]) for x in early if abs(x["open"] - x["enter_price"]) < 1e-6])
json.dump(out, open(f"{H}/alternatives.json", "w"), indent=1, default=float)
