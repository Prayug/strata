# MADE-UP prices for 2022-2024 appended to the development tables: do the three files run on later years, and does a plain second count agree? (proves arithmetic and calendar only)
import os, json, shutil, runpy, numpy as np, polars as pl, datetime as dt
H = "@V15_WORK@/work/repl-B"; S = H + "/scratch/synth"; DEV = "@V15_WORK@/dev"; os.environ["V15_EXT_CLEAN"] = S + "/ext"
K = runpy.run_path(f"{H}/repl_known_clock_book.py"); rng = np.random.default_rng(7)
new = [d for y in (2022, 2023, 2024) for m in range(1, 13) for d in K["scheduled"](y, m)]; n = len(new); print("made-up sessions", n, new[0], new[-1])
old = pl.read_parquet(DEV + "/us_daily.parquet"); c = 475 * np.exp(np.cumsum(rng.normal(0, .011, n))); prev = np.r_[474.96, c[:-1]]; o = prev * np.exp(rng.normal(0, .006, n)); v = np.zeros(n)
for y in (2022, 2023, 2024):
    for m in (3, 6, 9, 12): v[new.index(K["settlement_day"](y, m))] = 1.6
o1 = o.copy(); bad = rng.choice(n, 25, replace=False); bad = np.r_[bad, new.index(dt.date(2023, 3, 17))]; o[bad] = prev[bad] * 1.02          # wrong opens planted in the daily file, one on an expiry
add = pl.DataFrame({"symbol": ["SPY"] * n, "date": new, "open": o, "high": np.maximum(o1, c) * 1.001, "low": np.minimum(o1, c) * .999, "close": c, "volume": np.ones(n), "div": v, "split": np.ones(n)}); pl.concat([old, add.select(old.columns)]).write_parquet(S + "/root/us_daily.parquet")
z = dict(np.load(DEV + "/us_1m/cal.npz")); a = np.load(DEV + "/us_1m/SPY.npy", mmap_mode="r"); full = np.full((5, a.shape[1] + n, 390), np.nan); full[:, :a.shape[1], 0] = a[:, :, 0]; full[0, a.shape[1]:, 0] = o1; full[1, a.shape[1]:, 0] = o1 * 1.0004; full[2, a.shape[1]:, 0] = o1 * .9996; full[3, a.shape[1]:, 0] = o1
np.save(S + "/root/us_1m/SPY.npy", full); np.savez(S + "/root/us_1m/cal.npz", dates=np.r_[z["dates"], np.array(new, "datetime64[D]").astype(int)]); json.dump({"trade_from": "2022-01-03", "trade_to": "2024-12-31"}, open(S + "/root/meta.json", "w"))
f = "fed_h15_treasury_cmt.parquet"; shutil.copy(f"@V15_WORK@/ext/part1/clean/dev/{f}", f"{S}/ext/dev/{f}"); yy = 1.63 + np.cumsum(rng.normal(0, .06, n)); yy = np.clip(yy, .4, 7); hol = [i for i, d in enumerate(new) if (d.month, d.day) in ((10, 10), (11, 11))]
pl.DataFrame({"date": [d for i, d in enumerate(new) if i not in hol], "y10": [float(q) for i, q in enumerate(yy) if i not in hol]}).write_parquet(f"{S}/ext/val/{f}")
R = {f: runpy.run_path(f"{H}/repl_{f}.py")["run"](S + "/root", ("dev", "val")) for f in ("month_end_rebalance", "expiry_settlement", "known_clock_book")}
# plain second count, with lists and positions only
dates = [x for x in old.filter(pl.col("symbol") == "SPY").sort("date")["date"].to_list()] + new; C = np.r_[old.filter(pl.col("symbol") == "SPY").sort("date")["close"].to_numpy(), c]; V = np.r_[old.filter(pl.col("symbol") == "SPY").sort("date")["div"].to_numpy(), v]; O = np.r_[np.full(len(dates) - n, np.nan), o1]
yl = dict(zip(*[pl.concat([pl.read_parquet(f"{S}/ext/{p}/{f}", columns=["date", "y10"]) for p in ("dev", "val")]).drop_nulls()[k].to_list() for k in ("date", "y10")])); pos = {d: i for i, d in enumerate(dates)}; me, ex, bk = np.zeros(len(dates)), np.zeros(len(dates)), np.zeros(len(dates))
def yat(d):
    while d not in yl: d -= dt.timedelta(1)
    return yl[d] / 100
ym = [(2021, 12)] + [(y, m) for y in (2022, 2023, 2024) for m in range(1, 13)]
for y, m in ym:
    I = [i for i, d in enumerate(dates) if (d.year, d.month) == (y, m)]; b, s6 = I[0] - 1, I[-6]; tr = 1.0
    for i in range(I[0], s6 + 1): tr *= (C[i] + V[i]) / C[i - 1]
    y0, y1, tau = yat(dates[b]), yat(dates[s6]), (dates[s6] - dates[b]).days / 365.25; pv = sum(y0 / 2 / (1 + y1 / 2) ** (2 * (k / 2 - tau)) for k in range(1, 21)) + 1 / (1 + y1 / 2) ** (2 * (10 - tau)); w = max(-1, min(1, (tr - pv) / .04))
    for i, sg in [(i, -1) for i in I[-4:]] + [(i, 1) for i in range(I[-1] + 1, min(I[-1] + 5, len(dates)))]: me[i] += sg * w * ((C[i] + V[i]) / C[i - 1] - 1)
    for i in [I[-4], I[-1]] + ([I[-1] + 1, I[-1] + 4] if I[-1] + 4 < len(dates) else []): me[i] -= .5e-4 * abs(w)
    if y >= 2022:
        fr = [d for d in (dt.date(y, m, k) for k in range(15, 22)) if d.weekday() == 4][0]
        while fr not in pos: fr -= dt.timedelta(1)
        i = pos[fr]; q = (O[i] + V[i]) / C[i - 1] - C[i] / O[i] - 2e-4; ex[i] += q; bk[i] += q if m % 3 == 0 else 0
W = np.array([d >= dt.date(2022, 1, 1) for d in dates])
for f, mine in (("month_end_rebalance", me), ("expiry_settlement", ex), ("known_clock_book", me + bk)):
    r = R[f]; print(f, r["dates"][0], r["dates"][-1], "days", len(r["net"]), "traded", int(r["traded"].sum()), "trades", len(r["trades"]), "missing", r["missing"][-1:], "largest difference to the plain count, bp", f"{abs(r['net'] - 1e4 * mine[W]).max():.2e}")
print("Thursday or replaced opens:", [(z["leave"], z["note"]) for z in R["expiry_settlement"]["trades"] if z["note"] != "daily"])
s = K["scheduled"]; print("June 2022 sessions -6..-1:", [str(x) for x in s(2022, 6)[-6:]], "| quarterly settlement days:", [str(K["settlement_day"](y, m)) for y in (2022, 2023, 2024) for m in (3, 6, 9, 12)])
shutil.rmtree(S)
