"""The one look at 2011-2015: the registered primary and five variations, then the diagnostics named in the register beforehand. Same code as 20_gate.py. A second run only repeats it."""
import os, sys, json; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from measure import *
g = json.load(open(os.path.join(HERE, "gate.json"))); assert g["passed"], "gate failed: no look"
if any(r["family"] == FAMILY and r["kind"] == "primary" for r in K.rows()): print("the look has been taken: this run only repeats it")
X = cash_pack(*NEW); print("sessions", int(X.eligible().sum()), "of", int((X.dates >= np.datetime64(NEW[2])).sum()), "| flagged by the proxy's outage list", int((~X.meta["ok"] & (X.dates >= np.datetime64(NEW[2]))).sum()))
M, ids, out, v = measure(X, {}, True, Xn=cash_pack(*NEW, name="NQ"), Xall=cash_pack(*NEW, all_sessions=True), cents=.5)
z = np.load(os.path.join(HERE, "known_years.npz")); s = lambda a: (lambda w: (float(w.mean()), float(w.std(ddof=1) / np.sqrt(w.size)), int(w.size)))(a[np.isfinite(a)]); (a1, e1, n1), (r1, f1, m1), (a0, e0, n0), (r0, f0, m0) = s(v["aligned"]), s(v["rest"]), s(z["aligned"]), s(z["rest"])
d1, d0, s1, s0 = a1 - r1, a0 - r0, np.hypot(e1, f1), np.hypot(e0, f0); w1, w0 = 1 / s1 ** 2, 1 / s0 ** 2
t = {"aligned, new and known years": [a1, a0], "rest, new and known years": [r1, r0], "difference, new and known years": [d1, d0], "their standard errors": [float(s1), float(s0)], "z of new less known, aligned": float((a1 - a0) / np.hypot(e1, e0)), "z of new less known, difference": float((d1 - d0) / np.hypot(s1, s0)), "z if the true difference were the known one": float((d1 - d0) / s1), "z if it were half the known one": float((d1 - d0 / 2) / s1), "z against no difference": float(d1 / s1), "share of the known difference found again": float(d1 / d0), "share of the known aligned mean found again": float(a1 / a0)}
r = store("new against known years", X, v["aligned"], np.nan_to_num(v["aligned"]) * 0, t); print("\n== new against known years", r["id"]); [print("   ", a, "|", b) for a, b in r["metrics"]["extra"].items()]; ids["table new against known"] = r["id"]; out["new against known"] = r["metrics"]["extra"]
json.dump({"ids": ids, "tables": out}, open(os.path.join(HERE, "look.json"), "w"), indent=1); np.savez(os.path.join(HERE, "new_years.npz"), **v)
