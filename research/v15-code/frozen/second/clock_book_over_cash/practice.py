# what could make the rules worthless in practice: concentration, legs, states, costs, fills (development tables only; same parameters, nothing tuned)
import runpy, numpy as np, polars as pl, datetime as dt
H = "@V15_WORK@/work/repl-B"; ROOT = "@V15_WORK@/dev"
K = runpy.run_path(f"{H}/repl_known_clock_book.py"); t = K["Tables"](ROOT, ("dev",)); d = t.d; N = len(d); w16 = d >= np.datetime64("2016-01-04"); B = 1e4
vx = pl.read_parquet(ROOT + "/us_daily.parquet").filter(pl.col("symbol") == "VIX").sort("date"); vd = vx["date"].to_numpy().astype("datetime64[D]"); vix = vx["close"].to_numpy()[np.searchsorted(vd, d, "right") - 1]
ts = lambda x: x.mean() / x.std(ddof=1) * np.sqrt(len(x)) if len(x) > 2 else np.nan
def line(name, x): x = np.asarray(x, float); print(f"  {name:58s} n {len(x):4d}  mean {x.mean():8.2f} bp  median {np.median(x):8.2f}  t {ts(x):5.2f}  won {np.mean(x > 0):.2f}  sum {x.sum():9.0f}")
M, E, Q = K["month_end"](t)[0], K["expiry"](t)[0], K["expiry"](t, (3, 6, 9, 12))[0]; net = lambda z: B * (z["ret"].sum() - 0.5e-4 * sum(z["sides"].values()))
mon = {}
for z in M: mon.setdefault(z["key"][:7], []).append(z)
print("MONTH END, whole round trip by month (both legs)")
for nme, sel in (("1993-2015", lambda k: k < "2015-12"), ("2016-2021 (from the December 2015 signal)", lambda k: k >= "2015-12")):
    T = {k: sum(net(z) for z in v) for k, v in mon.items() if sel(k)}; x = np.array(list(T.values())); o = np.argsort(-x); ks = list(T); print(nme); line("months", x)
    line("leg before month end (4 sessions)", [net(z) for k, v in mon.items() if sel(k) for z in v if z["key"].endswith("before")]); line("leg after month end (4 sessions)", [net(z) for k, v in mon.items() if sel(k) for z in v if z["key"].endswith("after")])
    line("SPY ahead of bonds: short first, long after", [T[k] for k in T if mon[k][0]["g"] > 0]); line("SPY behind bonds: long first, short after", [T[k] for k in T if mon[k][0]["g"] < 0])
    v0 = np.array([vix[mon[k][0]["enter"]] for k in T]); line("VIX at entry 20 or more", x[v0 >= 20]); line("VIX at entry under 20", x[v0 < 20])
    print("  best months", [(ks[j], round(x[j])) for j in o[:6]], "worst", [(ks[j], round(x[j])) for j in o[-5:]]); print(f"  without the best 3 months: mean {np.sort(x)[:-3].mean():.2f}, t {ts(np.sort(x)[:-3]):.2f}; best 5 months are {x[o[:5]].sum() / x.sum():.0%} of the total; mean |size| {np.mean([abs(mon[k][0]['weight']) for k in T]):.2f}; full size in {np.mean([abs(mon[k][0]['g']) >= .04 for k in T]):.0%} of months")
    turn = np.array([sum(sum(z["sides"].values()) for z in mon[k]) for k in T]); g = x + .5 * turn; print(f"  cost a side at which the mean is zero {g.sum() / turn.sum():.1f} bp; net mean at 1 bp a side {np.mean(g - turn):.2f}, at 2 bp {np.mean(g - 2 * turn):.2f}")
print("EXPIRY, per event")
nd, dy = np.full(N, np.nan), np.full(N, np.nan)
op = np.array([t.opening(k)[0] for k in range(N)]); nd[1:] = B * ((op[1:] + t.v[1:]) / t.c[:-1] - 1); dy = B * (t.c / op - 1); isx = np.zeros(N, bool); isx[[z["leave"] for z in E]] = True; fri = np.array([x.astype(object).weekday() == 4 for x in d])
for nme, m in (("1993-2015", ~w16), ("2016-2021", w16)):
    s = [z for z in E if m[z["leave"]]]; q = [z for z in s if int(z["key"][5:7]) % 3 == 0]; r = [z for z in s if int(z["key"][5:7]) % 3]; x = np.array([net(z) for z in s]); o = np.argsort(-x); print(nme); line("all expiries, net", x); line("quarterly", [net(z) for z in q]); line("other months", [net(z) for z in r])
    line("night half, gross", [z["night"] for z in s]); line("day half (short), gross", [-z["day"] for z in s]); line("quarterly: night half", [z["night"] for z in q]); line("quarterly: dividend inside the night half", [z["dividend"] for z in q])
    u = m & ~isx & np.isfinite(nd); line("every other session, long night short day, gross", (nd - dy)[u]); line("every other Friday, long night short day, gross", (nd - dy)[u & fri])
    v0 = np.array([vix[z["enter"]] for z in s]); line("VIX the evening before 20 or more", x[v0 >= 20]); line("VIX under 20", x[v0 < 20]); print("  best", [(str(d[s[j]["leave"]]), round(x[j])) for j in o[:5]], "worst", [(str(d[s[j]["leave"]]), round(x[j])) for j in o[-4:]], f"| without the best 3: mean {np.sort(x)[:-3].mean():.2f}, t {ts(np.sort(x)[:-3]):.2f} | mean at 1 bp a side {x.mean() - 2:.2f}, at 2 bp {x.mean() - 6:.2f}")
# fills around the open, 2016-2021: the auction against prices a little later
md = np.load(ROOT + "/us_1m/cal.npz")["dates"].astype("datetime64[D]"); a = np.load(ROOT + "/us_1m/SPY.npy", mmap_mode="r"); print("fill of the middle order at another price, 2016-2021")
for sel, S in (("all monthly", [z for z in E if w16[z["leave"]]]), ("quarterly", [z for z in Q if w16[z["leave"]]])):
    for lab, c, f in (("auction (as written)", None, None), ("close of 09:30 minute", 0, 3), ("open of 09:35 minute", 5, 0), ("open of 09:45 minute", 15, 0), ("open of 10:00 minute", 30, 0)):
        x = []
        for z in S:
            k = z["leave"]; o = z["open"] if c is None else a[f, np.searchsorted(md, d[k]), c]; x.append(B * ((o + t.v[k]) / t.c[k - 1] - 1 - (t.c[k] / o - 1)) - 2)
        line(f"{sel}, {lab}", x)
print("BOOK 2016-2021: share of the net from the expiry part", round(sum(net(z) for z in Q if w16[z["leave"]]) / (sum(net(z) for z in Q if w16[z["leave"]]) + sum(net(z) for z in M if w16[z["held"][0]])), 3), "| single days: best", end=" ")
r = K["run"](ROOT); x = r["net"]; o = np.argsort(-x); print([(str(r["dates"][j]), round(x[j])) for j in o[:8]], "worst", [(str(r["dates"][j]), round(x[j])) for j in o[-5:]], "| best 10 days", round(x[o[:10]].sum()), "of", round(x.sum()), "| without 2020-02-24..2020-04-08:", round(x[(r["dates"] < np.datetime64("2020-02-24")) | (r["dates"] > np.datetime64("2020-04-08"))].sum()))
e = np.cumsum(x); print("deepest fall of the running sum, bp:", round((np.maximum.accumulate(np.r_[0, e])[1:] - e).max()))
