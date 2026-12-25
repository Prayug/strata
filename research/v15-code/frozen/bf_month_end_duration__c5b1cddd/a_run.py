# family 1: long duration into the month-end index mark. usage: a_run.py check | primary | variations | table
import sys; sys.path.insert(0, "@V15_WORK@/work/bond-flow")
import numpy as np, v15kit as K, bf
from a_register import FAM, PRIMARY, VAR
P = bf.bonds()


def month_end(P, spec, kind="bond", inst=None):
    """dates, position, excess return of the instrument, month label; trimmed to the days on which the instrument has a return."""
    xs = P[(inst or spec["instrument"]) + ".xs"]; ok = np.flatnonzero(np.isfinite(xs)); d = P["dates"]
    cal, T = bf.month_ends(d, kind)
    if spec["months"] == "refunding": T = T[np.isin(cal[T].astype("datetime64[M]").astype(int) % 12 + 1, (2, 5, 8, 11))]
    p = bf.hold(d, cal, T - spec["enter"] + 1, T + spec["exit"]).astype(float); k = np.arange(ok[0], d.size)
    return d[k], p[k], xs[k], d[k].astype("datetime64[M]").astype(int)


def run(spec, kind, extra=None, note=""):
    d, p, xs, g = month_end(P, spec); v = bf.vectors(d, xs, p, g, bf.COST[spec["instrument"]])
    return K.evaluate_series(bf.TEAM, FAM, spec, d, v["net"], v["bench"], gross=v["gross"], net2x=v["net2x"], net4x=v["net4x"], traded=v["traded"], kind=kind, bets=bf.runs(p), audit_result=bf.AUD, extra=extra, note=note)


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "check":
        d, p, xs, g = month_end(P, PRIMARY); print(d[0], d[-1], d.size, "bets", bf.runs(p))
        n = np.array([p[g == q].sum() for q in np.unique(g)]); print("held rows a month:", {int(a): int((n == a).sum()) for a in np.unique(n)}, "odd months:", [str(np.datetime64(int(q), "M")) for q, a in zip(np.unique(g), n) if a != 3])
        # brute force, independent of the code: the last three weekdays with a yield in each month
        bad = 0
        for q in np.unique(g):
            rows = np.flatnonzero(g == q)
            if str(np.datetime64(int(q), "M")) == "2012-10": print("2012-10 held:", d[rows][p[rows] > 0]); continue
            if not np.array_equal(rows[-3:], rows[p[rows] > 0]): bad += 1
        print("months where the brute force disagrees:", bad); w = bf.control(p, g); print("control exposure equals rule exposure:", np.allclose([w[g == q].sum() for q in np.unique(g)], n), "control on held rows:", w[p > 0].max())
        c = bf.costs(p, 1.5); print("cost per month:", np.unique([c[g == q].sum() for q in np.unique(g)]))
    if mode == "primary": bf.show(run(PRIMARY, "primary"))
    if mode == "variations":
        for s in VAR:
            if s["instrument"] in ("IEF", "TLT"): continue
            bf.show(run(s, "variation"))
    if mode == "table":
        for r in K.family_table(FAM): print(r["family_p"], r["kind"], r["spec"], "per_day", r["per_day"], "p", r["p"], "excess", r["excess"], "p_exc", r["p_exc"], "x2", r["x2"])
        print("on the matched excess:"); [print("  ", r["family_p"], r["spec"]["instrument"], r["spec"]["enter"], r["spec"]["months"]) for r in K.family_table(FAM, use="excess")]
