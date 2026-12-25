"""Compare my saved rows with the first implementation's daily record (only the vec files, no code, no explanation)."""
import numpy as np, json
W = "@V15_WORK@"; ME = f"{W}/work/repl-P"
ID = {"B": "dev-8ab74cda4aedd05d-72561643", "A": "dev-388305def672858b-66b5f624"}
D = lambda x: np.asarray(x).astype("datetime64[D]")
for k, i in ID.items():
    f = np.load(f"{W}/registry/vec/{i}.npz", allow_pickle=False); own = np.load(f"{ME}/own_{k}.npz")
    print("=====", k, i, {x: (f[x].shape, str(f[x].dtype)) for x in f.files})
    d2 = f["dates"]; print("  first impl dates raw", d2[:2], d2[-2:])
    d2 = (d2.astype("datetime64[D]").astype(np.int64) if d2.dtype.kind in "MU" else d2.astype(np.int64)); d1 = own["dates"]
    print("  days mine", len(d1), D(d1[0]), D(d1[-1]), "| theirs", len(d2), D(d2[0]), D(d2[-1]), "| only mine", len(np.setdiff1d(d1, d2)), "only theirs", len(np.setdiff1d(d2, d1)))
    c, a, b = np.intersect1d(d1, d2, return_indices=True)
    n1, n2 = own["net"][a], f["net"][b]; e1, e2 = own["excess"][a], f["excess"][b]; t1, t2 = own["traded"][a].astype(bool), f["traded"][b].astype(bool)
    print(f"  trades mine {t1.sum()} theirs {t2.sum()} | only mine {(t1 & ~t2).sum()} only theirs {(t2 & ~t1).sum()}")
    print(f"  mean net mine {n1.mean():.4f} theirs {n2.mean():.4f} | mean bench mine {(n1-e1).mean():.4f} theirs {(n2-e2).mean():.4f} | mean excess mine {e1.mean():.4f} theirs {e2.mean():.4f}")
    dn, de, db = n1 - n2, e1 - e2, (n1 - e1) - (n2 - e2)
    for nm, x in (("net", dn), ("bench", db), ("excess", de)):
        j = np.argsort(-np.abs(x))[:6]
        print(f"  {nm}: largest |diff| {np.abs(x).max():.6f} bp; days > 0.1 bp {int((np.abs(x) > .1).sum())}; > 0.001 bp {int((np.abs(x) > .001).sum())}; largest on", [(str(D(c[q])), round(float(x[q]), 4), bool(t1[q]), bool(t2[q])) for q in j])
    big = np.abs(dn) > .1
    print("  of the net days > 0.1: on a day both traded", int((big & t1 & t2).sum()), "only one traded", int((big & (t1 ^ t2)).sum()), "neither traded", int((big & ~t1 & ~t2).sum()))
    np.savez(f"{ME}/cmp_{k}.npz", dates=c, net1=n1, net2=n2, bench1=n1 - e1, bench2=n2 - e2, t1=t1, t2=t2)
