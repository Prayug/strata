"""What could make it worthless in practice. The rule itself is untouched; only fills, delay, cost and the slicing of its days change."""
import sys, os, json, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import repl_band_gap_aligned as R
root = sys.argv[1]; rng = np.random.default_rng(7); res = {}
def between(t, a, b): return (t["dates"] >= np.datetime64(a, "D").astype(np.int64)) & (t["dates"] <= np.datetime64(b, "D").astype(np.int64))
def again(T, bars, delay=0, slip=0.5e-4, cost=0.5e-4, trig=0.0):
    """same signals; enter `delay` minutes later, other slippage on stops, other cost, stop order triggered `trig` (fraction) earlier (the other side of the quote)"""
    _, n, (O, H, L, C) = bars; S, M = C.shape; r = np.arange(S); mins = np.arange(M)[None]
    m = np.minimum(T["minute"] + delay, M - 1); e = O[r, m]; s = T["side"]; st = e - s * 0.15 * T["atr"]; aft = (mins >= m[:, None]) & (mins < n[:, None])
    with np.errstate(invalid="ignore"): hit = aft & np.where((s > 0)[:, None], L <= (st * (1 + trig))[:, None], H >= (st * (1 - trig))[:, None])
    stp = hit.any(1); x = hit.argmax(1); ox = O[r, x]; f = np.where(s > 0, np.fmin(st, ox), np.fmax(st, ox)); last = np.array([c[~np.isnan(c)][-1] if (~np.isnan(c)).any() else np.nan for c in C])
    out = np.where(stp, f * (1 - s * slip), last); return (s * (out / e - 1) - cost * (1 + out / e)) * 1e4
def boot(a, b, x, L=20, B=20000):
    S = len(x); k = int(np.ceil(S / L)); x = np.nan_to_num(x); col = np.stack([a * x, a * 1.0, b * x, b * 1.0]); cs = np.concatenate([np.zeros((4, 1)), np.cumsum(np.concatenate([col, col[:, :L]], 1), 1)], 1)
    blk = cs[:, L:L + S] - cs[:, :S]; t = blk[:, rng.integers(0, S, (B, k))].sum(2); q = t[0] / t[1] - t[2] / t[3]; return [round(float(v), 2) for v in np.percentile(q, [2.5, 97.5])]
for name, data, a, b in (("proxy_2011_2015", "proxy", "2011-01-01", "2015-12-31"), ("qqq_2016_2021", "us", "2016-01-01", "2021-12-31")):
    T = R._table(root, data, "official", "any", 0); bars = R._bars(root, data); sel = between(T, a, b); A, K = sel & T["aligned"], sel & T["complement"]; o = {}
    line = lambda x: dict(aligned=round(float(np.nanmean(x[A])), 2), complement=round(float(np.nanmean(x[K])), 2), diff=round(float(np.nanmean(x[A]) - np.nanmean(x[K])), 2), ci95=boot(A[sel], K[sel], x[sel]))
    o["as written"] = line(again(T, bars)); assert np.nanmax(np.abs(again(T, bars) - T["net"])[A | K]) < 1e-9
    o["entry 1 minute later"] = line(again(T, bars, delay=1)); o["entry 5 minutes later"] = line(again(T, bars, delay=5))
    o["stop fills 3 bp worse"] = line(again(T, bars, slip=3e-4)); o["cost 2 bp a side"] = line(again(T, bars, cost=2e-4)); o["stop triggered 1 bp earlier (other side of the quote)"] = line(again(T, bars, trig=1e-4))
    dist = np.abs(T["entry"] - T["stop"]) / T["entry"] * 1e4; o["mean stop distance bp"] = [round(float(dist[A].mean()), 1), round(float(dist[K].mean()), 1)]
    o["in units of the stop distance"] = line(T["net"] / dist)
    m = T["minute"]; o["by check, aligned [trades, mean, sum]"] = {k: [int((A & q).sum()), round(float(T["net"][A & q].mean()), 2), round(float(T["net"][A & q].sum()), 0)] for k, q in (("10:00", m == 30), ("10:15-11:00", (m > 30) & (m <= 90)), ("after 11:00", m > 90))}
    o["by check, complement"] = {k: [int((K & q).sum()), round(float(T["net"][K & q].mean()), 2)] for k, q in (("10:00", m == 30), ("10:15-11:00", (m > 30) & (m <= 90)), ("after 11:00", m > 90))}
    g, s = T["gap"], T["side"]; big, same = np.abs(g) >= .0025, np.sign(g) == s
    o["control split"] = {k: [int((K & q).sum()), round(float(T["net"][K & q].mean()), 2)] for k, q in (("gap under 25 bp, same way", ~big & same), ("gap under 25 bp, against", ~big & ~same), ("gap of 25 bp or more, against", big & ~same))}
    cal = np.load(root + ("/us_1m/cal.npz" if data == "us" else "/ix_24h/cal.npz")); vix = cal["vix_prev"][np.searchsorted(cal["dates"], T["dates"])]
    o["by VIX of the evening before [aligned n, mean, complement n, mean]"] = {k: [int((A & q).sum()), round(float(T["net"][A & q].mean()), 2), int((K & q).sum()), round(float(T["net"][K & q].mean()), 2)] for k, q in (("under 15", vix < 15), ("15-20", (vix >= 15) & (vix < 20)), ("20 and over", vix >= 20))}
    x = np.sort(T["net"][A])[::-1]; o["share of the aligned total from its best 10 trades"] = round(float(x[:10].sum() / x.sum()), 2); y = np.sort(T["net"][K])[::-1]
    o["difference without the best 10 of each side"] = round(float(x[10:].mean() - y[10:].mean()), 2); p = x[x > 0]; o["share of trades that pays for all"] = [int(np.argmax(np.cumsum(x) >= x.sum())) + 1, len(x)]
    top = np.where(A)[0][np.argsort(-T["net"][A])[:10]]; o["best 10 days"] = [(str(np.datetime64(int(T["dates"][j]), "D")), round(float(T["net"][j]), 0), "long" if s[j] > 0 else "short") for j in top]
    ser = np.where(A, T["net"], 0.0)[sel]; o["per session: mean, sd, yearly Sharpe"] = [round(float(ser.mean()), 2), round(float(ser.std()), 1), round(float(ser.mean() / ser.std() * 252 ** .5), 2)]; cu = np.cumsum(ser); o["deepest loss from a peak bp"] = round(float((np.maximum.accumulate(cu) - cu).max()), 0)
    j = np.where(A)[0]; lc = np.array([C_ for C_ in [bars[2][3][q, T["minute"][q] - 1] for q in j]]); jump = (T["entry"][j] / lc - 1) * s[j] * 1e4; o["entry open against the last close bp (positive = worse): mean, 95th percentile, max"] = [round(float(np.nanmean(jump)), 2), round(float(np.nanpercentile(jump, 95)), 1), round(float(np.nanmax(jump)), 1)]
    res[name] = o
json.dump(res, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "stress.json"), "w"), indent=1)
for k, o in res.items():
    print("==", k)
    for a, v in o.items(): print("  ", a, v)
