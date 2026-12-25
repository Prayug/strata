# differences by class, counted
import json, numpy as np
H = "@V15_WORK@/work/repl-B"; V = "@V15_WORK@/registry/vec"; out = {}
for f, i in {"month_end_rebalance": "dev-2fe814b560ed99fe-cc4ebe2b", "expiry_settlement": "dev-75800616107e739d-0cbcb9af", "known_clock_book": "dev-b049394fdbb75288-a85cc764"}.items():
    a, b = np.load(f"{H}/own_{f}_whole_table.npz"), np.load(f"{V}/{i}.npz"); D = b["dates"].astype("datetime64[D]"); x = np.searchsorted(a["dates"], D); d = a["net"][x] - b["net"]; m = D >= np.datetime64("2016-01-04")
    clo = np.isin(D, np.array(["2007-01-05", "2007-01-08", "2018-12-06", "2018-12-07"], "datetime64[D]")) & (f != "expiry_settlement"); op = D == np.datetime64("2016-10-21") if f == "expiry_settlement" else np.zeros(len(D), bool); r = ~clo & ~op
    out[f] = {k: dict(days_over_0p1=int((abs(d[s]) > .1).sum()), largest=float(abs(d[s]).max()) if s.any() else 0.0, sum_bp=float(d[s].sum())) for k, s in (("closures", clo), ("wrong open", op), ("rest (bond formula)", r), ("rest since 2016", r & m))}; print(f, out[f], [(str(q), round(float(v), 3)) for q, v in zip(D[clo], d[clo])])
    out[f]["mean_without_closures_and_open"] = dict(here=float(a["net"][x][r].sum() / len(D)), there=float(b["net"][r].sum() / len(D))); print("   means with those days left out:", out[f]["mean_without_closures_and_open"], "| traded since 2016 here/there", int(a["traded"][x][m].sum()), int(b["traded"][m].sum()))
json.dump(out, open(f"{H}/classes.json", "w"), indent=1)
