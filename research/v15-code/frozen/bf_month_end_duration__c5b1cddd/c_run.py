# family 4 (learned): both dated flows in one portfolio. usage: c_run.py main | attack
import sys; sys.path.insert(0, "@V15_WORK@/work/bond-flow")
import numpy as np, v15kit as K, bf
from c_register import FAM4, PRIMARY4, VAR4
from b_run import auctions, position, quarter
from b_diag import st


def legs(d, spec, kind="bond"):
    ad, an, _ = auctions(spec["auction"]); v, i = position(d, ad, an, spec["hold_after"], spec["short_before"]); cal, T = bf.month_ends(d, kind); m = bf.hold(d, cal, T - spec["month_end"] + 1, T).astype(float) if spec["month_end"] else np.zeros(d.size); return m, v, i, T


def flow(spec, kind, P=None, cal="bond", extra=None, note="", shift=0):
    P = P or bf.bonds(); xs = P[spec["instrument"] + ".xs"]; d = P["dates"]; m, v, i, T = legs(d, spec, cal); p = np.clip(m + v, -1, 1); p = np.r_[np.zeros(shift), p[:-shift]] if shift else p; k0 = np.flatnonzero(np.isfinite(xs))[0]; k = np.arange(k0, d.size)
    u = bf.vectors(d[k], xs[k], p[k], quarter(d[k]), bf.COST[spec["instrument"]]); return K.evaluate_series(bf.TEAM, FAM4, spec if not shift else {**spec, "diag": f"every trade {shift} session late"}, d[k], u["net"], u["bench"], gross=u["gross"], net2x=u["net2x"], net4x=u["net4x"], traded=u["traded"], kind=kind, bets=bf.runs(p[k]), audit_result={"passed": True, "note": "calendar only, no price input; the short leg starts at the announcement"}, extra=extra, note=note)


def table(f):
    for u in ("net", "excess"): [print("  ", u, r["family_p"], r["kind"], {k: v for k, v in r["spec"].items() if k != "rule"}, "per day", r["per_day"], "p", r["p"], "p_exc", r["p_exc"]) for r in K.family_table(f, use=u)]


def placebo_months(P):
    """1981-2008: the same place of the neighbouring months that had neither a ten- nor a thirty-year auction"""
    D = P["dates"]; Y = D.astype("datetime64[Y]").astype(int) + 1970; mo = D.astype("datetime64[M]").astype(int); start = {q: np.flatnonzero(mo == q)[0] for q in np.unique(mo)}; row = lambda t: np.searchsorted(D, auctions(t)[0][auctions(t)[0] <= D[-1]]); busy = {mo[j] for t in ("10y", "30y") for j in row(t)}; out = {}
    for t, inst in (("10y", "UST10"), ("30y", "USTL")):
        x = P[inst + ".xs"] * 1e4; ok = lambda j: 1981 <= Y[j] <= 2008 and j > 5 and np.isfinite(x[j - 4:j + 9]).all(); f = lambda j: (x[j - 4:j + 1].sum(), x[j + 1:j + 6].sum(), x[j + 1:j + 9].sum()); real = [f(j) for j in row(t) if ok(j)]; fake = [f(start[mo[j] + s] + j - start[mo[j]]) for j in row(t) for s in (-1, 1) if mo[j] + s in start and mo[j] + s not in busy and ok(start[mo[j] + s] + j - start[mo[j]])]; R, F = np.array(real), np.array(fake)
        for n, a in (("before", 0), ("after five", 1), ("after eight", 2)): out[f"{t} {inst} {n}"] = {"auction months": st(R[:, a]), "same place, months without": st(F[:, a]), "difference": [round(float(R[:, a].mean() - F[:, a].mean()), 1), round(float(np.sqrt(R[:, a].var(ddof=1) / len(R) + F[:, a].var(ddof=1) / len(F))), 1)]}
        out[f"{t} {inst} V"] = {"auction months": st(R[:, 1] - R[:, 0]), "same place, months without": st(F[:, 1] - F[:, 0])}
    return out


if __name__ == "__main__":
    P = bf.bonds()
    if sys.argv[1] == "main":
        bf.show(flow(PRIMARY4, "primary", P)); [bf.show(flow(s, "variation", P)) for s in VAR4 if s["instrument"] not in ("TLT", "IEF")]; print(FAM4); table(FAM4)
    if sys.argv[1] == "attack":
        D = P["dates"]; x = P["USTL.xs"] * 1e4; m, v, i, T = legs(D, PRIMARY4); Y = D.astype("datetime64[Y]").astype(int) + 1970; ok = (D >= np.datetime64("1981-09-02")) & np.isfinite(x); era = {"all": (1981, 2021), "1981-1989": (1981, 1989), "1990-2008": (1990, 2008), "2009-2021": (2009, 2021), "2019-2021": (2019, 2021)}; cal, _ = bf.month_ends(D); q = np.clip(m + v, -1, 1); net = q * x - 1.5 * (bf.costs(q, 1.0) - bf.BORROW * (q < 0)) - bf.BORROW * (q < 0); ann = lambda z: {"bp a year": round(float(z.mean() * 252), 1), "t": round(float(z.mean() / z.std(ddof=1) * np.sqrt(z.size)), 2), "Sharpe": round(float(z.mean() / z.std(ddof=1) * np.sqrt(252)), 2)}
        ex = {"by leg, bp a held day": {e: {"month end": st(x[ok & (m > 0) & (Y >= a) & (Y <= b)]), "short before": st(-x[ok & (v < 0) & (Y >= a) & (Y <= b)]), "long after": st(x[ok & (v > 0) & (Y >= a) & (Y <= b)])} for e, (a, b) in era.items()}, "portfolio net": {e: ann(net[ok & (Y >= a) & (Y <= b)]) for e, (a, b) in era.items()}, "same place of months without an auction": placebo_months(P)}
        r = flow({**PRIMARY4, "diag": "legs, eras, months without an auction"}, "diagnostic", P, extra=ex)["metrics"]["extra"]
        for a, b in r.items(): print(a); [print("    ", c, e) for c, e in b.items()]
        for s in (1, 2): bf.show(flow(PRIMARY4, "diagnostic", P, shift=s))
