# the lead files against the vectors in the register, value by value; and the lead run on histories cut at random days (a window already closed must not move)
import sys; sys.path.insert(0, "@V15_WORK@/work/bond-flow")
import numpy as np, v15kit as K
import lead_bf_month_end_duration as A, lead_bf_month_end_duration_long_bond as B
R = K.rows()
for m in (A, B):
    row = [r for r in R if r["family"] == m.FAMILY and r["kind"] != "diagnostic" and r["spec_hash"] == K.spec_hash(m.SPEC)][-1]; d, net, exc, tr = K.load_vec(row); o = m.run(m.SPEC)
    print(m.SPEC["instrument"], row["id"], "same dates", np.array_equal(d, o["dates"]), "max difference net", np.abs(np.nan_to_num(net) - o["net"]).max(), "excess", np.abs(exc - np.where(np.isfinite(o["bench"]), o["net"] - np.nan_to_num(o["bench"]), 0)).max(), "register per_day", row["metrics"]["per_day"], "lead", round(float(np.nanmean(o["net"])), 5), "trades", len(o["trades"]), "sum of trades equals sum of days", abs(sum(t["net_bp"] for t in o["trades"]) - np.nansum(o["net"])) < 3)
full = A.run(A.SPEC); load = K.load_bonds; P = load(); rng = np.random.default_rng(1); bad = 0
for t in rng.integers(5200, P["dates"].size - 1, 30):
    K.load_bonds = lambda t=t: {k: v[:t + 1] for k, v in P.items()}; o = A.run(A.SPEC); n = o["dates"].size; last = o["dates"][-1].astype("datetime64[M]"); k = o["dates"].astype("datetime64[M]") < last; bad += not (np.allclose(o["net"][k], full["net"][:n][k], equal_nan=True) and np.array_equal(o["traded"][k], full["traded"][:n][k]))
    if o["dates"][-1] + np.timedelta64(8, "D") < (last + np.timedelta64(1, "M")).astype("datetime64[D]"): bad += bool(o["traded"][~k].any())   # month still running: nothing held
print("cut histories that changed a finished month or traded an unfinished one:", bad, "of 30")

K.load_bonds = load   # give the kit its own function back
