import sys, os, shutil, numpy as np, polars as pl
here = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, here)
import repl_band_gap_aligned as R
root, vec = sys.argv[1], sys.argv[2]
iso = lambda x: str(np.datetime64(int(x), "D")); num = lambda s: int(np.datetime64(s, "D").astype(np.int64))
T = R._table(root, "proxy", "official", "any", 0); d = T["dates"]; _, n, (O, H, L, C) = R._bars(root, "proxy")
z = {g: np.load(os.path.join(vec, t + ".npz")) for t, g in (("dev-1c7ff56c31a2c80f-c7d63ad3", "aligned"), ("dev-33be2005466ba6d0-dc857ddf", "complement"))}
print("1. last cash minute missing, and what they do")
for day in ("2013-12-31", "2015-12-18"):
    j = int(np.searchsorted(d, num(day))); g = np.where(~np.isnan(C[j]))[0]
    for grp in z: q = int(np.searchsorted(z[grp]["dates"], num(day))); print("  ", day, "bars", len(g), "first", g[0], "last", g[-1], grp, "theirs traded", bool(z[grp]["traded"][q]), "net", z[grp]["net"][q], "| mine", "aligned" if T["aligned"][j] else "control" if T["complement"][j] else "none", T["reason"][j])
    pc, D = T["prev"][j], T["D"][j]
    for m in R.CHECKS:
        w = g[g < m]
        if len(w) == 0: continue
        cl = C[j, w[-1]]; r = D * np.sqrt(m / 390)
        if cl > pc * (1 + r) or cl < pc * (1 - r):
            s = 1 if cl > pc else -1; e = O[j, m]; st = e - s * .15 * T["atr"][j]; hit = [u for u in g if u >= m and ((s > 0 and L[j, u] <= st) or (s < 0 and H[j, u] >= st))]
            print("     band on the previous close alone: first break at", m, "side", s, "entry", e, "stop hit at", hit[:1], "last price of the day", C[j, g[-1]], "15:59 bar", C[j, 389]); break
print("2. official QQQ open-to-close against the proxy's own, 2011-2015 (is D sound?)")
q = pl.read_parquet(root + "/us_daily.parquet").filter(pl.col("symbol") == "QQQ").sort("date"); qd = q["date"].to_numpy().astype("datetime64[D]").astype(np.int64); i = np.searchsorted(qd, d)
a = (q["close"].to_numpy() / q["open"].to_numpy() - 1)[i] * 1e4; b = (T["hold"] * 0 + 1) * np.nan; last = np.array([c[~np.isnan(c)][-1] if (~np.isnan(c)).any() else np.nan for c in C]); b = (last / T["openp"] - 1) * 1e4
s = (d >= num("2011-01-01")) & (d <= num("2015-12-31")) & ~np.isnan(b); df = (a - b)[s]; print("   corr %.4f, sd of the difference %.1f bp, days over 30 bp:" % (np.corrcoef(a[s], b[s])[0, 1], df.std()), [(iso(x), round(float(v), 0)) for x, v in zip(d[s], df) if abs(v) > 30][:12])
print("3. the same function on a folder with other years only (2019-2021), no date constant")
tmp = os.path.join(here, "tmp_root"); os.makedirs(tmp + "/us_1m", exist_ok=True)
cal = np.load(root + "/us_1m/cal.npz"); k = cal["dates"] >= num("2019-01-01"); np.savez(tmp + "/us_1m/cal.npz", **{x: (cal[x][k] if cal[x].ndim else cal[x]) for x in cal.files}); np.save(tmp + "/us_1m/QQQ.npy", np.load(root + "/us_1m/QQQ.npy", mmap_mode="r")[:, k]); shutil.copy(root + "/us_daily.parquet", tmp + "/us_daily.parquet")
for g in ("aligned", "complement"):
    x, y = R.run(tmp, ext_splits=("dev", "later"), group=g), R.run(root, group=g); w = x["warmup"]; j = np.searchsorted(y["dates"], x["dates"])
    print("  ", g, "sessions", len(x["dates"]), "warm-up", w, "trades", int(x["traded"].sum()), "identical after the warm-up:", bool((x["traded"][w:] == y["traded"][j][w:]).all() and np.allclose(x["net"][w:], y["net"][j][w:])), "keys", sorted(x))
shutil.rmtree(tmp)
