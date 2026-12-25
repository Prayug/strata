# this side against the first implementation's daily record; differences sorted by their cause
import json, numpy as np
H = "@V15_WORK@/work/repl-B"; V = "@V15_WORK@/registry/vec"
ID = {"month_end_rebalance": "dev-2fe814b560ed99fe-cc4ebe2b", "expiry_settlement": "dev-75800616107e739d-0cbcb9af", "known_clock_book": "dev-b049394fdbb75288-a85cc764"}
for f, i in ID.items():
    a = np.load(f"{H}/own_{f}.npz"); b = np.load(f"{V}/{i}.npz", allow_pickle=False); print("\n==", f, i, {k: (b[k].shape, str(b[k].dtype)) for k in b.files})
    da = a["dates"].astype("datetime64[D]"); db = b["dates"]; db = db.astype("datetime64[D]") if db.dtype.kind != "U" else db.astype("datetime64[D]")
    print("first side", db[0], db[-1], len(db), "traded", int(b["traded"].sum()), "mean net", b["net"].mean().round(4), "| this side", da[0], da[-1], len(da), "traded", int(a["traded"].sum()), "mean net", a["net"].mean().round(4))
    _, x, y = np.intersect1d(da, db, return_indices=True); na, nb, ta, tb = a["net"][x], b["net"][y], a["traded"][x], b["traded"][y].astype(bool); D = da[x]
    print("common days", len(x), "only here", len(da) - len(x), "only there", len(db) - len(x), "| traded here not there", [str(q) for q in D[ta & ~tb]][:12], (ta & ~tb).sum(), "| there not here", [str(q) for q in D[tb & ~ta]][:12], (tb & ~ta).sum())
    for name, mine in (("cost on held sessions", na), ("cost on the order's date", (a["gross"] - a["cost_at_trade"])[x]), ("gross here against net there", a["gross"][x])):
        d = mine - nb; print(f"  {name:30s} mean diff {d.mean():8.4f}  largest {abs(d).max():8.3f} on {D[abs(d).argmax()]}  days > 0.1 bp {int((abs(d) > .1).sum())}  > 1 bp {int((abs(d) > 1).sum())}  corr {np.corrcoef(mine, nb)[0, 1]:.6f}")
    d = na - nb; k = np.argsort(-abs(d))[:14]; print("  largest days: date, here, there, difference, position here, spy that day"); [print("   ", D[j], na[j].round(3), nb[j].round(3), d[j].round(3), a["position"][x][j].round(4), a["bench"][x][j].round(2)) for j in k]
    ex = b["excess"][y]; print("  their excess: mean", ex.mean().round(4), "equals net less a multiple of SPY?", np.round(np.polyfit(a["bench"][x], nb - ex, 1), 5))
