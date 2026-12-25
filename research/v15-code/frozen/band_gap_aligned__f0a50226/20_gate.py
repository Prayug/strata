"""Known years only (2016-2021): does this code find the reference desk's split again on QQQ, and does the index proxy sort the same days? No figure of 2011-2015 is computed here."""
import os, sys, json; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from measure import *
F = K.load_intraday(("QQQ",)); lab = {"window": ["2016-01-04", "2021-12-31"], "data": "QQQ one-minute, known years"}
print("QQQ 2016-2021"); Mf, idf, of, vf = measure(F, lab, False)
X = cash_pack(*OLD); labx = {**lab, "data": "index proxy NSXUSD, known years"}; print("\nPROXY 2016-2021")
Mx, idx, ox, vxx = measure(X, labx, False, Xn=cash_pack(*OLD, name="NQ"), Xall=cash_pack(*OLD, all_sessions=True), cents=.5)
vx = {k: daily(X, fn(X, {**PRIMARY, "keep": k}))[2]["net"] for k in ("aligned", "rest")}; dx = X.dates[X.eligible()]; c, i, j = np.intersect1d(vf["D"], dx, return_indices=True); a, b = np.isfinite(vf["aligned"][i]), np.isfinite(vx["aligned"][j]); share = (float(b[a].mean()), float(a[b].mean())); both = a & b
m = Mf[NAMES[0]]; mx = Mx[NAMES[0]]; ok = abs(m["trades"] / 451 - 1) <= .05 and abs(m["per_day_traded"] - 10.56) <= 1 and min(share) >= .9
print("aligned days of QQQ that the proxy has too, and the reverse:", share, "| correlation of the two results on common days", float(np.corrcoef(vf["aligned"][i][both], vx["aligned"][j][both])[0, 1]), "| means", m["per_day_traded"], mx["per_day_traded"])
# the 20-day move comes from official bars, which the kit's audit cannot change: change them from the date on (its own open excepted), the value of that date must not move
rng = np.random.default_rng(3); real = K.load_daily; panel = real(("QQQ",)); base = official(panel["dates"], "QQQ")["move20"].copy(); wrong = 0
for t in rng.choice(np.arange(3000, panel["dates"].size), 40, replace=False):
    z = {k: np.array(v) for k, v in panel.items()}
    for k in ("QQQ.h", "QQQ.l", "QQQ.c"): z[k][t:] *= np.exp(rng.normal(0, .1, z[k][t:].size))
    z["QQQ.o"][t + 1:] *= 1.3; K.load_daily = lambda s, z=z: z; import bg; bg._D.clear(); wrong += not np.isclose(official(panel["dates"], "QQQ")["move20"][t], base[t], rtol=1e-12, equal_nan=True)
K.load_daily = real; bg._D.clear(); print("20-day move moved by later data:", wrong, "of 40"); ok &= wrong == 0
json.dump({"passed": bool(ok), "fund": idf, "proxy": idx, "share": share, "tables": of, "tables_proxy": ox}, open(os.path.join(HERE, "gate.json"), "w"), indent=1); np.savez(os.path.join(HERE, "known_years.npz"), **{k: v for k, v in vf.items()}); print("GATE", "PASSED" if ok else "FAILED")
