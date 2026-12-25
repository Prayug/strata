import sys, os, json, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import repl_band_gap_aligned as R
root, vec = sys.argv[1], sys.argv[2]
iso = lambda x: str(np.datetime64(int(x), "D"))
T = R._table(root, "proxy", "official", "any", 0)
for g, tid in (("aligned", "dev-1c7ff56c31a2c80f-c7d63ad3"), ("complement", "dev-33be2005466ba6d0-dc857ddf")):
    z = np.load(os.path.join(vec, tid + ".npz"), allow_pickle=False)
    print("==", g, tid, {k: (z[k].dtype.str, z[k].shape) for k in z.files})
    d, net, ex, tr = z["dates"], z["net"].astype(float), z["excess"].astype(float), z["traded"].astype(bool)
    d = d.astype("datetime64[D]").astype(np.int64) if d.dtype.kind == "M" else d.astype(np.int64)
    print("first/last", iso(d[0]), iso(d[-1]), "days", len(d), "trades", int(tr.sum()), "mean per trade %.3f" % net[tr].mean(), "mean per day %.4f" % np.nanmean(net), "nan", int(np.isnan(net).sum()), "excess==net", bool(np.allclose(ex, net, equal_nan=True)), "nonzero net without trade", int(((net != 0) & ~tr).sum()))
    r = R.run(root, data="proxy", group=g)
    a, b = r["dates"], d
    common = np.intersect1d(a, b); ia = np.searchsorted(a, common); ib = np.searchsorted(b, common)
    print("days in theirs not in mine", [iso(x) for x in b if x not in set(a.tolist())][:20], "| my sessions in their span missing there", [iso(x) for x in a if b[0] <= x <= b[-1] and x not in set(b.tolist())][:20])
    m, o = r["net"][ia], net[ib]; mt, ot = r["traded"][ia], tr[ib]
    m0 = np.nan_to_num(m)
    diff = m0 - np.nan_to_num(o)
    big = np.abs(diff) > 0.1
    print("mine on their days: trades", int(mt.sum()), "mean per trade %.3f" % m0[mt].mean(), "mean per day %.4f" % m0.mean(), "| both traded", int((mt & ot).sum()), "only mine", int((mt & ~ot).sum()), "only theirs", int((ot & ~mt).sum()))
    print("days that differ by more than 0.1 bp:", int(big.sum()), "largest daily difference %.4f" % np.abs(diff).max(), "| over 0.01 bp:", int((np.abs(diff) > 0.01).sum()), "| largest where both trade %.5f" % (np.abs(diff[mt & ot]).max()), "mean diff where both trade %.5f" % diff[mt & ot].mean())
    for k in np.argsort(-np.abs(diff))[:40]:
        if abs(diff[k]) <= 0.01: break
        j = ia[k]
        print("  ", iso(common[k]), "mine", round(float(m[k]), 3), bool(mt[k]), "theirs", round(float(o[k]), 3), bool(ot[k]), "| gap bp %.2f side %d check %d exitmin %d stopped %s broke %s reason '%s' entry %.2f stop %.2f exit %.2f atr %.2f" % (T["gap"][j] * 1e4, T["side"][j], T["minute"][j], T["exit_minute"][j], T["stopped"][j], T["broke"][j], T["reason"][j], T["entry"][j], T["stop"][j], T["exit"][j], T["atr"][j]))
