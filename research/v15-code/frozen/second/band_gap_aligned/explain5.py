"""Rebuild THEIR record from my code plus the three differences found; nothing should be left over."""
import sys, os, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import repl_band_gap_aligned as R
root, vec = sys.argv[1], sys.argv[2]
iso = lambda x: str(np.datetime64(int(x), "D"))
T = R._table(root, "proxy", "official", "any", 0); d = T["dates"]
_, n, (O, H, L, C) = R._bars(root, "proxy")
c = np.load(root + "/ix_24h/cal.npz"); ix = np.searchsorted(c["dates"], d); okes = c["ok_es"][ix].astype(bool)
Z = {g: np.load(os.path.join(vec, tid + ".npz")) for tid, g in (("dev-1c7ff56c31a2c80f-c7d63ad3", "aligned"), ("dev-33be2005466ba6d0-dc857ddf", "complement"))}
span = (d >= Z["aligned"]["dates"][0]) & (d <= Z["aligned"]["dates"][-1])
got = {"aligned": {}, "complement": {}}
for j in np.where(span & okes)[0]:                                  # (1) their calendar: ok_es
    op, pc, D, atr = T["openp"][j], T["prev"][j], T["D"][j], T["atr"][j]
    if np.isnan(pc) or np.isnan(atr): continue
    a, b = np.fmax(op, pc), np.fmin(op, pc)                          # (2) no first price: the band stands on the previous close alone
    for m in R.CHECKS:
        if m >= n[j]: break
        w = np.where(~np.isnan(C[j, :m]))[0]
        if len(w) == 0: continue
        cl = C[j, w[-1]]; r = D * np.sqrt(m / 390); s = 1 if cl > a * (1 + r) else -1 if cl < b * (1 - r) else 0
        if s == 0: continue
        q = m
        while q < n[j] and np.isnan(O[j, q]): q += 1                 # (2b) no price in the entry minute: the next one that has a price
        e = O[j, q]; st = e * (1 - s * 0.15 * atr / cl)              # (3) stop distance as a fraction of the last close
        out = None
        for u in range(q, n[j]):
            if (s > 0 and L[j, u] <= st) or (s < 0 and H[j, u] >= st): f = min(st, O[j, u]) if s > 0 else max(st, O[j, u]); out = f * (1 - s * 0.5e-4); break
        else: f = out = C[j][~np.isnan(C[j])][-1]
        gp = op / pc - 1; al = (not np.isnan(gp)) and np.sign(gp) == s and abs(gp) >= 0.0025
        got["aligned" if al else "complement"][int(d[j])] = (s * (out / e - 1) - 0.5e-4 * (1 + f / e)) * 1e4
        break
for g, z in Z.items():
    th = {int(a): float(b) for a, b, t in zip(z["dates"], z["net"], z["traded"]) if t}
    both = [x for x in th if x in got[g]]
    print(g, "their trades", len(th), "rebuilt", len(got[g]), "same days", set(th) == set(got[g]), "largest leftover difference %.7f bp" % max(abs(th[x] - got[g][x]) for x in both), "only theirs", [iso(x) for x in th if x not in got[g]], "only rebuilt", [iso(x) for x in got[g] if x not in th])
noopen = [x for x in Z["complement"]["dates"][Z["complement"]["traded"]] if np.isnan(T["openp"][np.searchsorted(d, x)])]
v = np.array([Z["complement"]["net"][np.searchsorted(Z["complement"]["dates"], x)] for x in noopen]); print("days without a first price in their control:", len(noopen), "mean net %.2f" % v.mean(), "without them %.3f" % (np.array([b for a, b in zip(Z["complement"]["dates"], Z["complement"]["net"]) if a not in set(noopen) and not np.isnan(b)]).mean()))
