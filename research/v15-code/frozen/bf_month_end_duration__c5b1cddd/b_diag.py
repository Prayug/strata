# diagnostics of families 2 and 3, and of the overlap with family 1; stored in the register first, printed from there
import sys; sys.path.insert(0, "@V15_WORK@/work/bond-flow")
import numpy as np, v15kit as K, bf
from scipy import stats
from b_register import FAM2, PRIMARY2, FAM3, PRIMARY3
from b_run import auctions, position, bond, equity, spy, quarter
P = bf.bonds(); D = P["dates"]; Y = D.astype("datetime64[Y]").astype(int) + 1970; OK = D >= np.datetime64("1981-09-02")
def st(v):
    v = np.asarray(v, float); v = v[np.isfinite(v)]; n = v.size
    if n < 3: return {"n": int(n)}
    s = v.std(ddof=1) / np.sqrt(n); return {"n": int(n), "mean": round(float(v.mean()), 2), "se": round(float(s), 2), "t": round(float(v.mean() / s), 2), "p1": round(float(stats.t.sf(v.mean() / s, n - 1)), 4)}
def ols(y, X, names):
    """least squares with heteroskedasticity-robust errors"""
    C = np.linalg.pinv(X.T @ X); b = C @ X.T @ y; r = y - X @ b; V = C @ (X * r[:, None] ** 2).T @ X @ C; se = np.sqrt(np.diag(V)); return {n: [round(float(b[i]), 3), round(float(se[i]), 3), round(float(b[i] / se[i]), 2)] for i, n in enumerate(names)}
def place(d):
    """place of a session in its month: -9..0 for the last ten sessions, 1, 2, ... for the earlier ones"""
    m = d.astype("datetime64[M]").astype(int); out = np.zeros(d.size, int)
    for q in np.unique(m): r = np.flatnonzero(m == q); f = np.arange(1, r.size + 1); b = np.arange(r.size) - r.size + 1; out[r] = np.where(b >= -9, b, f)
    return out
def dummies(d, term, hold):
    ad, an, _ = auctions(term); i = np.searchsorted(d, ad); k = i < d.size; i = i[k]; i = i[d[i] == ad[k]]; a, b = np.zeros(d.size), np.zeros(d.size)
    for q in i: a[q + 1:q + 1 + hold] = 1; b[max(0, q - hold + 1):q + 1] = 1
    return a, b, i
def store2(name, extra): return bond({**PRIMARY2, "diag": name}, "diagnostic", P, extra=extra)["metrics"]["extra"]
def store3(name, extra): return equity({**PRIMARY3, "diag": name}, "diagnostic", extra=extra)["metrics"]["extra"]
CASES = (("10y", "UST10"), ("30y", "USTL"), ("5y", "UST5"), ("7y", "UST10"), ("2y", "UST2"))


def windows():
    """per auction, bp before cost: five sessions before, after, eight after, and the average five sessions of the rest of the quarter"""
    out = {}
    for term, inst in CASES:
        x = P[inst + ".xs"] * 1e4; a, b, i = dummies(D, term, 5); q = quarter(D); i = i[(OK[i]) & (i + 5 < D.size)]; rest = {g: np.nanmean(x[(q == g) & (a == 0)]) * 5 for g in np.unique(q[i])}; s = lambda n0, n1: np.array([np.nansum(x[j + n0:j + n1 + 1]) for j in i])
        for e, (y0, y1) in {"all": (1981, 2021), "1981-2008": (1981, 2008), "1981-1992": (1981, 1992), "1993-2008": (1993, 2008), "2009-2021": (2009, 2021)}.items():
            k = (Y[i] >= y0) & (Y[i] <= y1); c = np.array([rest[g] for g in q[i]])
            out[f"{term} on {inst}, {e}"] = {"before": st(s(-4, 0)[k]), "after": st(s(1, 5)[k]), "after less before": st((s(1, 5) - s(-4, 0))[k]), "after less rest of quarter": st((s(1, 5) - c)[k]), "before less rest of quarter": st((s(-4, 0) - c)[k])}
    x = store2("windows", out)
    for i, v in x.items(): print(i); [print("    ", a, b) for a, b in v.items()]


def profile():
    out = {}
    for term, inst in CASES[:3]:
        x = P[inst + ".xs"] * 1e4; _, _, i = dummies(D, term, 5); i = i[OK[i] & (i > 12)]
        for e, (y0, y1) in {"all": (1981, 2021), "2009-2021": (2009, 2021)}.items():
            j = i[(Y[i] >= y0) & (Y[i] <= y1)]; out[f"{term} {inst} {e}"] = {f"{k:+d}": [round(float(np.nanmean(x[j[j + k < D.size] + k])), 2), round(float(np.nanstd(x[j[j + k < D.size] + k], ddof=1) / np.sqrt(j.size)), 2)] for k in range(-7, 11)}
    x = store2("profile", out)
    for i, v in x.items(): print(i, " ".join(f"{k}:{a[0]:+.1f}({a[1]:.1f})" for k, a in v.items()))


def monthend_bonds():
    """is the recovery after auctions the month-end purchase, or the month-end purchase the recovery after auctions? Daily regressions with every place of the month held fixed, and clean splits"""
    out = {}; pl_ = place(D); me = ((pl_ >= -2) & (pl_ <= 0)).astype(float); post, pre = {}, {}
    for t in ("2y", "3y", "5y", "7y", "10y", "20y", "30y"): post[t], pre[t], _ = dummies(D, t, 5)
    belly = np.maximum.reduce([post["5y"], post["7y"]]); any_ = np.maximum.reduce([post[t] for t in post]); anypre = np.maximum.reduce([pre[t] for t in pre])
    for inst in ("UST5", "UST10", "USTL"):
        x = P[inst + ".xs"] * 1e4
        for e, (y0, y1) in {"1981-2021": (1981, 2021), "1981-2008": (1981, 2008), "2009-2021": (2009, 2021)}.items():
            k = OK & np.isfinite(x) & (Y >= y0) & (Y <= y1); one = np.ones(k.sum()); FE = np.stack([(pl_[k] == v).astype(float) for v in np.unique(pl_[k])], 1); nm = [f"place{v}" for v in np.unique(pl_[k])]
            r1 = ols(x[k], np.stack([one, me[k]], 1), ["const", "month_end"]); r2 = ols(x[k], np.stack([one, me[k], any_[k], anypre[k]], 1), ["const", "month_end", "after_any_auction", "before_any_auction"]); r3 = ols(x[k], np.column_stack([me[k], *[post[t][k] for t in ("2y", "5y", "7y", "10y", "30y")], one]), ["month_end", *["after_" + t for t in ("2y", "5y", "7y", "10y", "30y")], "const"])
            r4 = ols(x[k], np.column_stack([post["5y"][k], post["10y"][k], post["30y"][k], FE]), ["after_5y", "after_10y", "after_30y", *nm]); out[f"{inst} {e}"] = {"bp a day: month end alone": r1["month_end"], "with any auction window": {a: r2[a] for a in ("month_end", "after_any_auction", "before_any_auction")}, "with each auction window": {a: r3[a] for a in r3 if a != "const"}, "auction windows with every place of the month held fixed": {a: r4[a] for a in ("after_5y", "after_10y", "after_30y")}}
    x5 = P["UST5.xs"] * 1e4; k = OK & (post["5y"] > 0); out["UST5, five sessions after 5y auctions, bp a day"] = {"sessions that are among the last three of a month": st(x5[k & (me > 0)]), "all other sessions": st(x5[k & (me == 0)]), "sessions of no auction window and no month end": st(x5[OK & (any_ == 0) & (me == 0)])}
    cal, T = bf.month_ends(D); i5 = np.zeros(D.size); [i5.__setitem__(slice(max(0, a), a + 1), 1) for t in ("5y", "7y", "4y") if t != "4y" for a in dummies(D, t, 5)[2]]
    row = np.searchsorted(D, cal[T]); keep = OK[row - 21]; row = row[keep]; near = np.array([i5[r - 8:r + 1].any() for r in row]); yr = Y[row]
    for inst in ("UST5", "UST10", "USTL"):
        x = P[inst + ".xs"] * 1e4; g = np.array([np.nansum(x[r - 2:r + 1]) for r in row]); o = np.array([(np.nansum(x[r - 19:r - 2])) * 3 / 17 for r in row]); f = lambda q: {"held": st(g[q]), "less control": st((g - o)[q])}
        out[f"month end on {inst}, months with a five- or seven-year auction in the last nine sessions"] = f(near); out[f"month end on {inst}, months without"] = f(~near); out[f"month end on {inst}, months without, 1981-2008"] = f(~near & (yr <= 2008)); out[f"month end on {inst}, months with, 1981-2008"] = f(near & (yr <= 2008))
    x = store2("overlap_with_month_end", out)
    for i, v in x.items(): print(i); [print("    ", a, b) for a, b in v.items()]


def monthend_spy():
    """the two-year auction effect in SPY with every place of the month held fixed, and the same comparison made from the month's shape alone"""
    d, xs = spy(); k = np.isfinite(xs); d, x = d[k], xs[k] * 1e4; y = d.astype("datetime64[Y]").astype(int) + 1970; pl_ = place(d); a, b, i = dummies(d, "2y", 5); out = {}
    for e, (y0, y1) in {"2009-2021": (2009, 2021), "1993-2008": (1993, 2008), "1993-2021": (1993, 2021)}.items():
        q = (y >= y0) & (y <= y1); n0, n1 = a[q].sum() / max(1, ((y[i] >= y0) & (y[i] <= y1)).sum()), 5; one = np.ones(q.sum()); FE = np.stack([(pl_[q] == v).astype(float) for v in np.unique(pl_[q])], 1); names = [f"p{v}" for v in np.unique(pl_[q])]
        raw = ols(x[q], np.stack([a[q] - b[q], np.maximum(a[q], b[q]), one], 1), ["half", "level", "const"]); fe = ols(x[q], np.column_stack([a[q], b[q], FE]), ["after", "before", *names])
        A = np.column_stack([a[q] - b[q], np.maximum(a[q], b[q]), FE]); dif = ols(x[q], A, ["half", "level", *names]); shape = {v: x[q & (a == 0) & (b == 0) & (pl_ == v)].mean() if (q & (a == 0) & (b == 0) & (pl_ == v)).sum() >= 8 else x[q & (pl_ == v)].mean() for v in np.unique(pl_[q])}; full = {v: x[q & (pl_ == v)].mean() for v in np.unique(pl_[q])}
        j = i[(y[i] >= y0) & (y[i] <= y1) & (i + 5 < d.size)]; act = np.array([x[r + 1:r + 6].sum() - x[r - 4:r + 1].sum() for r in j]); by_shape = np.array([sum(full[v] for v in pl_[r + 1:r + 6]) - sum(full[v] for v in pl_[r - 4:r + 1]) for r in j]); tom = np.isin(pl_, (0, 1, 2, 3))
        out[e] = {"after less before, five sessions, bp": st(act), "the same difference predicted from the average return of each place of the month": st(by_shape), "what is left": st(act - by_shape), "after less before with the place of the month held fixed (five sessions, bp: estimate, se, t)": [round(10 * dif["half"][0], 1), round(10 * dif["half"][1], 1), dif["half"][2]], "same without holding it fixed": [round(10 * raw["half"][0], 1), round(10 * raw["half"][1], 1), raw["half"][2]],
                  "share of the after sessions inside the turn of the month (last session to third)": round(float(tom[q & (a > 0)].mean()), 3), "after sessions inside the turn, bp a day": st(x[q & (a > 0) & tom]), "after sessions outside it": st(x[q & (a > 0) & ~tom]), "turn sessions not after an auction": st(x[q & (a == 0) & tom]), "before sessions": st(x[q & (b > 0)]), "all sessions": st(x[q])}
    z = store3("month_end_explains_it", out)
    for i_, v in z.items(): print(i_); [print("    ", a_, b_) for a_, b_ in v.items()]


if __name__ == "__main__":
    for n in sys.argv[1:]: print("=====", n); globals()[n]()
