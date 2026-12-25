import sys, os, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import repl_band_gap_aligned as R
root, vec = sys.argv[1], sys.argv[2]
iso = lambda x: str(np.datetime64(int(x), "D"))
T = R._table(root, "proxy", "official", "any", 0); d = T["dates"]
z1, z0 = (np.load(os.path.join(vec, t + ".npz")) for t in ("dev-1c7ff56c31a2c80f-c7d63ad3", "dev-33be2005466ba6d0-dc857ddf"))
c = np.load(root + "/ix_24h/cal.npz"); k = {int(x): i for i, x in enumerate(c["dates"])}
nq = np.load(root + "/ix_24h/NQ.npy", mmap_mode="r")
span = (d >= z1["dates"][0]) & (d <= z1["dates"][-1]); theirs = set(z1["dates"].tolist()); inn = np.array([int(x) in theirs for x in d])
ix = np.array([k[int(x)] for x in d]); okes = c["ok_es"][ix].astype(bool); ok24 = c["ok24"][ix].astype(bool); cash = c["cash"][ix]
print("their list == ok_es:", bool((inn[span] == okes[span]).all()), "| ok_es false but in", int((span & ~okes & inn).sum()), "| ok_es true but out", int((span & okes & ~inn).sum()))
nb = np.array([(~np.isnan(np.array(nq[3, i, 930:1320]))).sum() for i in ix]); n24 = np.array([(~np.isnan(np.array(nq[3, i]))).sum() for i in ix])
print("min cash bars among days they keep", int(nb[span & inn].min()), "min 24h bars kept", int(n24[span & inn].min()), "max 24h bars dropped", int(n24[span & ~inn].max()))
# small differences
O = np.array(nq[0][ix][:, 930:1320])
allz = []
for z, g in ((z1, "aligned"), (z0, "complement")):
    t = np.where(z["traded"])[0]; j = np.searchsorted(d, z["dates"][t]); keep = T[g][j]; t, j = t[keep], j[keep]
    th = z["net"][t]; me = T["net"][j]; st = T["stopped"][j]; s = T["side"][j]; e = T["entry"][j]; x = T["exit"][j]
    flat = T["gross"][j] - 1.0
    print(g, "not stopped: max |theirs - mine| %.6f, max |theirs - (gross - 1.0)| %.6f" % (np.abs(th - me)[~st].max(), np.abs(th - flat)[~st].max()), "| stopped: %.6f, %.6f" % (np.abs(th - me)[st].max(), np.abs(th - flat)[st].max()))
    xt = e * (1 + s * (th + 1.0) / 1e4)                       # their exit price if the cost is a flat 1 bp
    stopt = xt / (1 - s * 0.5e-4); atrt = (e - stopt) * s / 0.15
    w = np.abs(T["exit"][j] / (1 - s * 0.5e-4) - T["stop"][j]) < 1e-6   # filled at the stop itself in mine
    q = st & w; r = atrt[q] - T["atr"][j][q]
    print("   implied ATR minus mine on trades filled at the stop: max %.4f, share over 0.001: %.3f, n %d" % (np.abs(r).max(), (np.abs(r) > 0.001).mean(), q.sum()))
    allz += [(int(d[a]), float(b)) for a, b in zip(j[q], r)]
allz.sort()
print("dates with an implied ATR difference over 0.001:", [(iso(a), round(b, 3)) for a, b in allz if abs(b) > 0.001])
