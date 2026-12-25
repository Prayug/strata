# fund NAVs instead of yields: SPTL (long Treasuries) and SPTI (intermediate), official daily value, 2007 to 2021. IEF and TLT closes could not be obtained (terms), so their registered variations stay unevaluated.
# A NAV is not a fill. It falls by the monthly distribution on the ex-date (the first session of a month), which is outside the held window but inside the control: those sessions are left out of the control.
import sys; sys.path.insert(0, "@V15_WORK@/work/bond-flow")
import numpy as np, polars as pl, v15kit as K, bf
from a_register import FAM, PRIMARY
from c_register import FAM4, PRIMARY4
from b_run import auctions, position, quarter
from b_diag import st
from c_run import legs
assert K.load_bonds.__module__ == "v15kit"
B = bf.bonds(); E = K.ext("part1/fed_h15_treasury_cmt").sort("date"); q = E.filter(pl.col("m3").is_not_null()); MD, M3 = q["date"].to_numpy().astype("datetime64[D]"), q["m3"].to_numpy().astype(float)
def bill(d): gap = np.concatenate([[np.nan], np.diff(d).astype(float)]); return np.concatenate([[np.nan], M3[np.maximum(np.searchsorted(MD, d[:-1], side="right") - 1, 0)]]) / 100 * gap / 365
def fund(t, sess):
    """NAV return over bills on exchange sessions; a missing NAV day is bridged by the next one"""
    f = K.ext("part2/etf_nav_ssga_other"); c = "symbol" if "symbol" in f.columns else ("ticker" if "ticker" in f.columns else f.columns[1]); f = f.filter(pl.col(c) == t).sort("date"); d = f["date"].to_numpy().astype("datetime64[D]"); r = f["ret_nav"].to_numpy().astype(float); n = f["nav"].to_numpy().astype(float); s = f["split_new_per_old"].to_numpy().astype(float) if "split_new_per_old" in f.columns else np.ones(n.size)
    r = np.where(np.isfinite(r), r, np.concatenate([[np.nan], n[1:] * np.nan_to_num(s[1:], nan=1.0) / n[:-1] - 1])); lv = np.concatenate([[0.0], np.cumsum(np.log1p(np.nan_to_num(r[1:])))]); k = (sess >= d[0]) & (sess <= d[-1]); sd = sess[k]; at = lv[np.searchsorted(d, sd, side="right") - 1]; ret = np.concatenate([[np.nan], np.expm1(np.diff(at))]); print(t, "rows", d.size, d[0], d[-1], "sessions", sd.size, "NAV days that are not sessions", int((~np.isin(d, sess)).sum()), "sessions without NAV", int((~np.isin(sd, d)).sum())); return sd, ret - bill(sd)
def first_session(d): m = d.astype("datetime64[M]").astype(int); return np.r_[True, m[1:] != m[:-1]]
def ols1(y, x): A = np.stack([np.ones(x.size), x], 1); b, *_ = np.linalg.lstsq(A, y, rcond=None); return [round(float(b[0]), 2), round(float(b[1]), 3)]


def one(fam, spec, name, d, xs, p, proxy, ctl_group, eras=((2007, 2021), (2009, 2021), (2019, 2021))):
    k = np.isfinite(xs); d, xs, p = d[k], xs[k], p[k]; fs = first_session(d); x = xs * 1e4; w = np.zeros(d.size)
    for g in np.unique(ctl_group(d)):
        s = ctl_group(d) == g; o = s & (p == 0) & ~fs
        if o.any(): w[o] = p[s].sum() / o.sum()
    v = bf.vectors(d, xs, p, None, 1.5, bench=w * x); px = np.full(d.size, np.nan); j = np.searchsorted(B["dates"], d); j2 = np.minimum(j, B["dates"].size - 1); hit = B["dates"][j2] == d; px[hit] = B[proxy + ".xs"][j2[hit]] * 1e4; h = p != 0; both = h & np.isfinite(px); y = d.astype("datetime64[Y]").astype(int) + 1970
    ex = {"fund on held sessions, bp a day": {f"{a}-{b}": st((p * x)[h & (y >= a) & (y <= b)]) for a, b in eras}, "yield proxy on the same sessions": {f"{a}-{b}": st((p * px)[both & (y >= a) & (y <= b)]) for a, b in eras}, "correlation with the proxy on held sessions": round(float(np.corrcoef(x[both], px[both])[0, 1]), 3), "fund = a + b x proxy, held sessions (bp)": ols1(x[both], px[both])}
    r = K.evaluate_series(bf.TEAM, fam, {**spec, "instrument": name, "diag": "fund NAV"}, d, v["net"], v["bench"], gross=v["gross"], net2x=v["net2x"], net4x=v["net4x"], traded=v["traded"], kind="diagnostic", bets=bf.runs(p), audit_result=bf.AUD, extra=ex, note="NAV, not a market close; ex-date sessions left out of the control"); bf.show(r); [print("    ", a, b) for a, b in r["metrics"]["extra"].items()]


if __name__ == "__main__":
    f = K.ext("part2/etf_nav_ssga_other"); print(f.columns, f.height); S = K.load_daily(("SPY",))["dates"]; month = lambda d: d.astype("datetime64[M]").astype(int)
    for t, proxy, auc in (("SPTL", "USTL", "30y"), ("SPTI", "UST5", "10y")):
        d, xs = fund(t, S); cal, T = bf.month_ends(d, "nyse"); p = bf.hold(d, cal, T - 2, T).astype(float); one(FAM, PRIMARY, t + " NAV", d, xs, p, proxy, month)
        p1 = bf.hold(d, cal, T, T).astype(float); one(FAM, {**PRIMARY, "enter": 1}, t + " NAV", d, xs, p1, proxy, month)
        sp = {**PRIMARY4, "auction": auc}; m, v, i, _ = legs(d, sp, "nyse"); one(FAM4, {**sp, "month_end": 0}, t + " NAV", d, xs, v, proxy, quarter); one(FAM4, sp, t + " NAV", d, xs, np.clip(m + v, -1, 1), proxy, quarter)
