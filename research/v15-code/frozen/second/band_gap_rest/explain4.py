import sys, os, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import repl_band_gap_aligned as R
root, vec = sys.argv[1], sys.argv[2]
iso = lambda x: str(np.datetime64(int(x), "D"))
T = R._table(root, "proxy", "official", "any", 0); d = T["dates"]
_, n, (O, H, L, C) = R._bars(root, "proxy")
c = np.load(root + "/ix_24h/cal.npz"); k = {int(x): i for i, x in enumerate(c["dates"])}
Z = {g: np.load(os.path.join(vec, tid + ".npz")) for tid, g in (("dev-1c7ff56c31a2c80f-c7d63ad3", "aligned"), ("dev-33be2005466ba6d0-dc857ddf", "complement"))}
# hypothesis: stop = entry x (1 -/+ 0.15 x ATR / last close at the check)
for g, z in Z.items():
    t = np.where(z["traded"])[0]; j = np.searchsorted(d, z["dates"][t]); keep = T[g][j] & T["stopped"][j]; t, j = t[keep], j[keep]
    s, e, m, x = T["side"][j], T["entry"][j], T["minute"][j], T["exit_minute"][j]; lc = C[j, m - 1]
    for name, ref in (("entry price (the words)", e), ("last close at the check", lc)):
        st = e - s * 0.15 * T["atr"][j] * e / ref; ox = O[j, x]; f = np.where(s > 0, np.fmin(st, ox), np.fmax(st, ox)); 
        net = (s * (f * (1 - s * 0.5e-4) / e - 1) - 0.5e-4 * (1 + f / e)) * 1e4
        print(g, name, "largest difference to theirs %.6f bp" % np.nanmax(np.abs(net - z["net"][t])), "stopped trades", len(t))
# the 14 days without a price at 09:30-09:34 (and 2011-02-11)
z = Z["complement"]; print("days they trade as control and I count as missing")
for q in np.where(z["traded"])[0]:
    jj = int(np.searchsorted(d, z["dates"][q]))
    if T["reason"][jj] == "": continue
    good = np.where(~np.isnan(O[jj]))[0]; fst = int(good[0]); op = O[jj, fst]; pc = T["prev"][jj]
    # with the first print of the day, whenever it comes, as the open
    D, atr = T["D"][jj], T["atr"][jj]; res = None
    for m in R.CHECKS:
        cl = C[jj, :m][~np.isnan(C[jj, :m])]
        if len(cl) == 0: continue
        up, lo = max(op, pc) * (1 + D * np.sqrt(m / 390)), min(op, pc) * (1 - D * np.sqrt(m / 390)); s = 1 if cl[-1] > up else -1 if cl[-1] < lo else 0
        if s:
            mm = m
            while np.isnan(O[jj, mm]): mm += 1
            e = O[jj, mm]; st = e - s * 0.15 * atr * e / cl[-1]; out = None
            for u in range(mm, n[jj]):
                if (s > 0 and L[jj, u] <= st) or (s < 0 and H[jj, u] >= st): out = (min if s > 0 else max)(st, O[jj, u]) * (1 - s * 0.5e-4); break
            stopped = out is not None
            if out is None: out = C[jj][~np.isnan(C[jj])][-1]
            res = (s, int(m), mm, round((s * (out / e - 1) - 0.5e-4 * (1 + out / e)) * 1e4, 3), stopped); break
    gp = (op / pc - 1) * 1e4; al = res is not None and np.sign(gp) == res[0] and abs(gp) >= 25
    print("  ", iso(d[jj]), "first bar at 09:30 +%d" % fst, "gap by that bar %.1f bp" % gp, "my rebuild with it (side, check, entry minute, net, stopped)", res, "would be aligned:", bool(al), "| theirs net %.3f" % z["net"][q], "| reason in mine:", T["reason"][jj])
print("no-open days that they do not trade at all:", [iso(d[j]) for j in np.where((T["reason"] == "no price 09:30-09:34") & (d >= z["dates"][0]) & (d <= z["dates"][-1]))[0] if not z["traded"][np.searchsorted(z["dates"], d[j])] or z["dates"][min(np.searchsorted(z["dates"], d[j]), len(z["dates"]) - 1)] != d[j]])
