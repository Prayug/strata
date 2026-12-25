# last attacks on what passed; all stored as diagnostics and printed from the register
import sys; W = "@V15_WORK@/work/bond-flow"; sys.path.insert(0, W)
import numpy as np, polars as pl, v15kit as K, bf
import lead_bf_duration_flow_calendar as C, lead_bf_auction_cycle_bond as A, lead_bf_month_end_duration as M, lead_bf_month_end_duration_long_bond as L
from b_register import FAM2; from c_register import FAM4, VAR4; from a_register import FAM
from b_diag import st, ols
LONGONLY = VAR4[3]; assert LONGONLY["instrument"] == "UST10" and LONGONLY["hold_after"] == 8
f = K.ext("part1/french_ff3_daily").sort("date"); fd = f["date"].to_numpy().astype("datetime64[D]"); lv = np.concatenate([[0], np.cumsum(np.log1p(f["Mkt_RF"].to_numpy() / 100))]); at = lambda d: lv[np.searchsorted(fd, d, side="right")]
ERA = {"all": (1981, 2021), "1981-1989": (1981, 1989), "1990-2008": (1990, 2008), "2009-2021": (2009, 2021), "2019-2021": (2019, 2021)}


def store(fam, spec, name, o, extra=None, note=""):
    return K.evaluate_series(bf.TEAM, fam, {**spec, "diag": name}, o["dates"], o["net"], o["bench"], gross=o["gross"], net2x=o["net2x"], net4x=o["net4x"], traded=o["traded"], kind="diagnostic", bets=o["bets"], audit_result=o["audit"], extra=extra, note=note)


def late(o, spec_args, s):
    """every trade s sessions late: the position vector moved, priced again"""
    P = K.load_bonds(); inst = spec_args[0]; xs = np.where(np.isfinite(P["UST20.xs"]), P["UST20.xs"], P["UST30.xs"]) if inst == "USTL" else P[inst + ".xs"]; d = P["dates"]; k = d >= o["dates"][0]; p = np.r_[np.zeros(s), o["position"][:-s]]; v = bf.vectors(d[k], xs[k], p, d[k].astype("datetime64[M]").astype(int) // 3, 1.5); return {**v, "dates": d[k], "bets": bf.runs(p), "audit": bf.AUD}


out = {}
for nme, fam, spec, args in (("month end, ten-year", FAM, M.SPEC, None), ("month end, long bond", FAM, L.SPEC, None), ("eight sessions after ten-year auctions", FAM2, A.SPEC, ("UST10", "10y", 0, 0, 8)), ("both flows, long bond", FAM4, C.SPEC, ("USTL", "30y", 3, 5, 5)), ("month end and eight after ten-year auctions, ten-year, long only", FAM4, LONGONLY, ("UST10", "10y", 3, 0, 8))):
    o = C.portfolio(*args) if args else M.run(spec); d = o["dates"]; y = d.astype("datetime64[Y]").astype(int) + 1970; mk = np.r_[np.nan, at(d[1:]) - at(d[:-1])] * 1e4; n = np.nan_to_num(o["net"]); e = n - np.nan_to_num(o["bench"]); ex = {}
    for g, (a, b) in ERA.items():
        k = (y >= a) & (y <= b) & np.isfinite(mk); X = np.stack([np.ones(k.sum()), mk[k]], 1); h = k & o["traded"]; r = ols(n[k], X, ["alpha", "beta"]); ex[g] = {"net bp a year": round(float(n[k].mean() * 252), 1), "Sharpe": round(float(n[k].mean() / n[k].std(ddof=1) * np.sqrt(252)), 2), "t": round(float(n[k].mean() / n[k].std(ddof=1) * np.sqrt(k.sum())), 2), "excess bp a year": round(float(e[k].mean() * 252), 1), "excess t": round(float(e[k].mean() / e[k].std(ddof=1) * np.sqrt(k.sum())), 2), "share of days held": round(float(o["traded"][k].mean()), 3), "alpha to the stock market, bp a year": round(r["alpha"][0] * 252, 1), "alpha t": r["alpha"][2], "beta": r["beta"][0], "years positive": [int(sum(n[k & (y == q)].mean() > 0 for q in range(a, b + 1))), b - a + 1]}
    x = store(fam, spec, "eras and stock-market beta", o, ex)["metrics"]["extra"]; print(nme); [print("    ", a, b) for a, b in x.items()]; out[nme] = n
    if args:
        for s in (1, 2): bf.show(store(fam, spec, f"every trade {s} session(s) late", late(o, args, s)))
bf.show(store(FAM4, C.SPEC, "short leg starts one session after the announcement", C.portfolio("USTL", "30y", 3, 5, 5, late=1)))
nm = list(out); print("correlation of the daily net returns:", np.round(np.corrcoef(np.stack([out[q][-10084:] for q in nm])), 2).tolist())
# the long-only pair of flows on the official value of a real long Treasury fund and of an intermediate one
import e_run as E
S = K.load_daily(("SPY",))["dates"]
for t, proxy in (("SPTL", "USTL"), ("SPTI", "UST5")): dd, xs = E.fund(t, S); m, v, i, _ = E.legs(dd, LONGONLY, "nyse"); E.one(FAM4, LONGONLY, t + " NAV", dd, xs, np.clip(m + v, -1, 1), proxy, E.quarter)
for t, term in (("SPTL", "10y"),): dd, xs = E.fund(t, S); m, v, i, _ = E.legs(dd, {**LONGONLY, "month_end": 0}, "nyse"); E.one(FAM4, {**LONGONLY, "month_end": 0}, t + " NAV", dd, xs, v, "USTL", E.quarter)
