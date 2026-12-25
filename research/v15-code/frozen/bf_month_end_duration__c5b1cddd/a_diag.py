# diagnostics of family 1; every table is stored in the register (kind="diagnostic", field extra) and printed from there
import sys; sys.path.insert(0, "@V15_WORK@/work/bond-flow")
import numpy as np, polars as pl, v15kit as K, bf
from scipy import stats
from a_register import FAM, PRIMARY
from a_run import P, month_end, run
D = P["dates"]; CAL, T = bf.month_ends(D); POS = np.searchsorted(CAL, D); ROW = np.full(CAL.size, -1); ROW[POS] = np.arange(D.size); YR = CAL[T].astype("datetime64[Y]").astype(int) + 1970; MO = CAL[T].astype("datetime64[M]").astype(int) % 12 + 1
def win(series, a, b, ends=T):
    """sum over cal sessions T+a..T+b of a daily return in bp, one value per month (NaN when a value is missing on an existing session)"""
    x = series * 1e4; out = np.full(ends.size, np.nan)
    for i, t in enumerate(ends):
        r = [ROW[j] for j in range(t + a, t + b + 1) if 0 <= j < CAL.size]; r = [q for q in r if q >= 0]
        if len(range(t + a, t + b + 1)) and t + b < CAL.size and t + a >= 0: out[i] = np.sum(x[r])
    return out
def other(series, a, b):
    """matched control: mean daily return of the month's other sessions times the number of held sessions"""
    x = series * 1e4; out = np.full(T.size, np.nan); m = D.astype("datetime64[M]").astype(int); mt = CAL[T].astype("datetime64[M]").astype(int)
    for i, t in enumerate(T):
        h = [ROW[j] for j in range(t + a, t + b + 1) if ROW[j] >= 0]; r = np.flatnonzero(m == mt[i]); o = np.setdiff1d(r, h); out[i] = x[o].mean() * len(h)
    return out
def st(v):
    v = v[np.isfinite(v)]; n = v.size
    if n < 3: return {"n": int(n), "mean": float(v.mean()) if n else None}
    s = v.std(ddof=1) / np.sqrt(n); return {"n": int(n), "mean": round(float(v.mean()), 2), "se": round(float(s), 2), "t": round(float(v.mean() / s), 2), "p1": round(float(stats.t.sf(v.mean() / s, n - 1)), 4), "win": round(float((v > 0).mean()), 3)}
def store(name, extra, note=""): r = run({**PRIMARY, "diag": name}, "diagnostic", extra=extra, note=note); return r["metrics"]["extra"]
ERAS = {"1981-1989 before the paper": (1981, 1989), "1990-2018 the paper": (1990, 2018), "2019-2021 after": (2019, 2021), "1990s": (1990, 1999), "2000s": (2000, 2009), "2010s": (2010, 2019), "2020-2021": (2020, 2021), "2009-2021": (2009, 2021), "all": (1981, 2021)}
era = lambda e: (YR >= ERAS[e][0]) & (YR <= ERAS[e][1])


def profile():
    out = {}
    for inst in ("UST2", "UST5", "UST10", "USTL"):
        out[inst] = {}
        for e in ("all", "1981-1989 before the paper", "1990-2018 the paper", "2019-2021 after"):
            if inst != "UST10" and e != "all": continue
            out[inst][e] = {f"T{a:+d}": [round(float(np.nanmean(v)), 2), round(float(np.nanstd(v, ddof=1) / np.sqrt(np.isfinite(v).sum())), 2)] for a in range(-10, 6) for v in [win(P[inst + ".xs"], a, a)[era(e)]]}
    x = store("profile", out)
    for i in x:
        for e in x[i]: print(i, e, " ".join(f"{k}:{v[0]:+.1f}({v[1]:.1f})" for k, v in x[i][e].items()))


def eras():
    out = {}
    for inst in ("UST5", "UST10", "USTL"):
        g = win(P[inst + ".xs"], -2, 0); o = other(P[inst + ".xs"], -2, 0); out[inst] = {e: {"net": st((g - 3)[era(e)]), "control": st(o[era(e)])["mean"], "excess": st((g - 3 - o)[era(e)])} for e in ERAS}
    x = store("eras", out)
    for i in x:
        for e, v in x[i].items(): print(i, e, "net", v["net"], "| control", v["control"], "| excess", v["excess"])


def refunding():
    out = {}
    for inst in ("UST10", "USTL"):
        g = win(P[inst + ".xs"], -2, 0) - 3; o = other(P[inst + ".xs"], -2, 0); q = np.isin(MO, (2, 5, 8, 11)); qe = np.isin(MO, (3, 6, 9, 12))
        out[inst] = {e: {"refunding": st((g - o)[era(e) & q]), "others": st((g - o)[era(e) & ~q]), "quarter ends": st((g - o)[era(e) & qe]), "first months": st((g - o)[era(e) & ~q & ~qe]), "net refunding": st(g[era(e) & q]), "net others": st(g[era(e) & ~q])} for e in ("all", "1981-1989 before the paper", "1990-2018 the paper", "2009-2021")}
        out[inst]["by month of the year, excess"] = {str(m): st((g - o)[MO == m]) for m in range(1, 13)}
    x = store("refunding", out)
    for i in x:
        for e in x[i]: print(i, e); [print("    ", k, v) for k, v in x[i][e].items()]


def placebo():
    """same three-session window at every other place of the month, and the one that ends on the last session on or before the 15th"""
    out = {}
    for inst in ("UST10", "USTL"):
        x = P[inst + ".xs"]; m = CAL.astype("datetime64[M]").astype(int); dom = (CAL - CAL.astype("datetime64[M]").astype("datetime64[D]")).astype(int) + 1; mid = np.array([np.flatnonzero((m == mm) & (dom <= 15))[-1] for mm in m[T]])
        out[inst] = {"month end": st(win(x, -2, 0) - 3), "ending on the 15th": st(win(x, -2, 0, mid) - 3), "ending on the 15th, 1990-2018": st((win(x, -2, 0, mid) - 3)[era("1990-2018 the paper")]), "by offset of the last held session": {str(k): st(win(x, k - 2, k) - 3) for k in range(-16, 4)}}
        rng = np.random.default_rng(3); ok = np.isfinite(win(x, -2, 0)); W = np.stack([win(x, k - 2, k) for k in range(-17, 0)], 1)[ok] - 3; a = np.nanmean(win(x, -2, 0)[ok] - 3); sims = np.array([np.nanmean(W[np.arange(W.shape[0]), rng.integers(0, W.shape[1], W.shape[0])]) for _ in range(5000)]); out[inst]["random three-session window of the same month"] = {"mean": round(float(sims.mean()), 2), "sd": round(float(sims.std()), 2), "p": float((1 + (sims >= a).sum()) / 5001)}
    x = store("placebo", out)
    for i in x: print(i, "month end", x[i]["month end"]); print("   15th", x[i]["ending on the 15th"], x[i]["ending on the 15th, 1990-2018"]); print("   offsets", {k: (v["mean"], v["t"]) for k, v in x[i]["by offset of the last held session"].items()}); print("   random window", x[i]["random three-session window of the same month"])


def equity():
    """does the stock market's return on the same sessions explain it? Kenneth French's market excess return, whole development period"""
    f = K.ext("part1/french_ff3_daily").sort("date"); fd = f["date"].to_numpy().astype("datetime64[D]"); lv = np.concatenate([[0], np.cumsum(np.log1p(f["Mkt_RF"].to_numpy() / 100))]); at = lambda d: lv[np.searchsorted(fd, d, side="right")]   # cumulative to the close of d
    mk = np.concatenate([[np.nan], at(D[1:]) - at(D[:-1])]); out = {}
    for inst in ("UST10", "USTL"):
        x = P[inst + ".xs"]; g = win(x, -2, 0) - 3 - other(x, -2, 0); s = win(mk, -2, 0); so = other(mk, -2, 0)
        for e in ("all", "1981-1989 before the paper", "1990-2018 the paper", "2009-2021", "2019-2021 after"):
            k = era(e) & np.isfinite(g) & np.isfinite(s); A = np.stack([np.ones(k.sum()), s[k] - so[k]], 1); b, *_ = np.linalg.lstsq(A, g[k], rcond=None); r = g[k] - A @ b; C = np.linalg.inv(A.T @ A); V = C @ (A * r[:, None] ** 2).T @ A @ C; se = np.sqrt(np.diag(V))
            up = s[k] > 0; out[f"{inst} {e}"] = {"stock market on the same sessions, bp": st(s[k]), "bond excess": st(g[k]), "alpha": round(float(b[0]), 2), "alpha_t": round(float(b[0] / se[0]), 2), "beta": round(float(b[1]), 4), "beta_t": round(float(b[1] / se[1]), 2), "corr": round(float(np.corrcoef(s[k], g[k])[0, 1]), 3), "bond excess when stocks rose": st(g[k][up]), "when stocks fell": st(g[k][~up])}
    x = store("equity", out)
    for i, v in x.items(): print(i); [print("    ", a, b) for a, b in v.items()]


def before1981():
    """total return, held minus control, before a three-month yield exists; the paper's index demand did not exist for most of it"""
    out = {}
    for inst in ("UST10", "UST5"):
        c = P[inst + ".cc"]; g = win(c, -2, 0) - other(c, -2, 0); out[inst] = {f"{a}-{b}": st(g[(YR >= a) & (YR <= b) & (CAL[T] < np.datetime64("1981-09-01"))]) for a, b in ((1962, 1972), (1973, 1981), (1962, 1981))}
    x = store("before1981", out, note="gross total return less control; no cost"); [print(i, x[i]) for i in x]


def episodes():
    out = {}
    for inst in ("UST10", "USTL"):
        g = win(P[inst + ".xs"], -2, 0) - 3; k = np.isfinite(g); v, t = g[k], CAL[T][k]; o = np.argsort(-v); f = lambda n: round(float(np.delete(v, o[:n]).mean()), 2); vol = np.array([np.nanstd(P[inst + ".xs"][max(0, ROW[a] - 62):ROW[a] - 2]) for a in T[k]]) * 1e4 * np.sqrt(3)
        half = np.arange(v.size) < v.size // 2; out[inst] = {"best months": [[str(t[i]), round(float(v[i]), 1)] for i in o[:8]], "worst months": [[str(t[i]), round(float(v[i]), 1)] for i in o[::-1][:8]], "without the best 1, 3, 5": [f(1), f(3), f(5)], "without the top 1, 5, 10%": [f(round(.01 * v.size)), f(round(.05 * v.size)), f(round(.10 * v.size))], "median": round(float(np.median(v)), 2), "first half": st(v[half]), "second half": st(v[~half]), "without 2008-09 to 2009-06 and 2020-02 to 2020-04": st(v[~(((t >= np.datetime64("2008-09-01")) & (t <= np.datetime64("2009-06-30"))) | ((t >= np.datetime64("2020-02-01")) & (t <= np.datetime64("2020-04-30"))))]), "per unit of trailing volatility (mean of return / 60-day volatility)": st(v / vol)}
    x = store("episodes", out)
    for i in x: print(i); [print("    ", a, b) for a, b in x[i].items()]


if __name__ == "__main__":
    for n in sys.argv[1:]: print("=====", n); globals()[n]()
