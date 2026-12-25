import sys, os, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import repl_band_gap_aligned as R
root, vec = sys.argv[1], sys.argv[2]
iso = lambda x: str(np.datetime64(int(x), "D"))
T = R._table(root, "proxy", "official", "any", 0); d = T["dates"]
c = np.load(root + "/ix_24h/cal.npz"); k = {int(x): i for i, x in enumerate(c["dates"])}
nq = np.load(root + "/ix_24h/NQ.npy", mmap_mode="r")
rows = []
for tid, g in (("dev-1c7ff56c31a2c80f-c7d63ad3", "aligned"), ("dev-33be2005466ba6d0-dc857ddf", "complement")):
    z = np.load(os.path.join(vec, tid + ".npz")); t = np.where(z["traded"])[0]; j = np.searchsorted(d, z["dates"][t]); keep = T[g][j]; t, j = t[keep], j[keep]
    n, s, e = z["net"][t] / 1e4, T["side"][j], T["entry"][j]; cc = 0.5e-4
    xt = e * (n + s + cc) / (s - cc); dx = xt - T["exit"][j]
    big = np.where(np.abs(z["net"][t] - T["net"][j]) > 1e-6)[0]
    print(g, "trades compared", len(t), "identical to 1e-6 bp:", len(t) - len(big), "not identical:", len(big))
    for q in big:
        jj = j[q]; rows.append((iso(d[jj]), g, int(s[q]), round(float(e[q]), 3), round(float(T["stop"][jj]), 4), round(float(T["exit"][jj]), 4), round(float(xt[q]), 4), round(float(dx[q]), 5), round(float(z["net"][t][q] - T["net"][jj]), 5), int(T["exit_minute"][jj])))
rows.sort()
for r in rows: print("  ", r)
# are the bars of those exit minutes gapping through the stop?  look at the bar for the first ones
for r in rows[:12]:
    i = k[int(np.datetime64(r[0], "D").astype(np.int64))]; m = r[9]; print(r[0], "bars", np.round(np.array(nq[:4, i, 930 + m - 1:930 + m + 1]).T, 4).tolist())
