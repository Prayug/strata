import sys, os, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import repl_band_gap_aligned as R
root, vec = sys.argv[1], sys.argv[2]
iso = lambda x: str(np.datetime64(int(x), "D"))
T = R._table(root, "proxy", "official", "any", 0); d = T["dates"]
z1, z0 = (np.load(os.path.join(vec, t + ".npz")) for t in ("dev-1c7ff56c31a2c80f-c7d63ad3", "dev-33be2005466ba6d0-dc857ddf"))
c = np.load(root + "/ix_24h/cal.npz"); cd = c["dates"]; k = {int(x): i for i, x in enumerate(cd)}
nq = np.load(root + "/ix_24h/NQ.npy", mmap_mode="r")
theirs = set(z1["dates"].tolist())
print("1. sessions I have and they do not")
for j in np.where((d >= z1["dates"][0]) & (d <= z1["dates"][-1]))[0]:
    if int(d[j]) in theirs: continue
    i = k[int(d[j])]; row = np.array(nq[3, i]); 
    print("  ", iso(d[j]), "cash", int(c["cash"][i]), "ok24", bool(c["ok24"][i]), "ok_es", bool(c["ok_es"][i]), "| bars in the cash session", int((~np.isnan(row[930:930 + int(c["cash"][i])])).sum()), "bars before 09:30", int((~np.isnan(row[:930])).sum()), "bars after 16:00", int((~np.isnan(row[1320:])).sum()),
          "| mine:", "aligned" if T["aligned"][j] else "complement" if T["complement"][j] else "no trade " + T["reason"][j], round(float(T["net"][j]), 2))
sel = (d >= z1["dates"][0]) & (d <= z1["dates"][-1])
ok = np.array([bool(c["ok24"][k[int(x)]]) for x in d]); cash = np.array([int(c["cash"][k[int(x)]]) for x in d])
inn = np.array([int(x) in theirs for x in d])
print("in their list == ok24 & full day:", bool((inn[sel] == (ok & (cash == 390))[sel]).all()), "| == ok24 alone:", bool((inn[sel] == ok[sel]).all()), "| ok24 false among full days", int((sel & ~ok & (cash == 390)).sum()), "| half days", int((sel & (cash == 210)).sum()))
drop = sel & ~inn
print("my trades on those sessions: aligned", int((drop & T["aligned"]).sum()), "mean %.2f" % T["net"][drop & T["aligned"]].mean(), "sum %.1f" % T["net"][drop & T["aligned"]].sum(), "| complement", int((drop & T["complement"]).sum()), "mean %.2f" % T["net"][drop & T["complement"]].mean())
print("\n2. what is 'excess' in their record")
for z, g in ((z1, "aligned"), (z0, "complement")):
    t = z["traded"]; e = z["net"][t] - z["excess"][t]; print("  ", g, "net - excess on traded days: mean %.3f sd %.3f min %.3f max %.3f" % (e.mean(), e.std(), e.min(), e.max()), "| mean excess per trade %.3f" % z["excess"][t].mean(), "nan excess", int(np.isnan(z["excess"][t]).sum()))
    j = np.searchsorted(d, z["dates"][t]); 
    for nm, v in (("cash close-to-close", T["hold"][j]), ("open to close", (np.array([T["exit"][q] for q in j]) * 0)),): 
        ok_ = ~np.isnan(v) & ~np.isnan(e); 
        if nm == "cash close-to-close": print("     correlation with my close-to-close", round(float(np.corrcoef(v[ok_], e[ok_])[0, 1]), 3))
