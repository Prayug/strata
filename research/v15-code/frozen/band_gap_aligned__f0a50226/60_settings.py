"""After the look: does the split depend on the band's own settings? The four registered neighbours only move the gap line and share most trades. Eight other settings of the band, 2011-2015, aligned and rest. Diagnostics, never candidates."""
import os, sys, json; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from measure import *
X = cash_pack(*NEW); tab = {}; ids = {}
for name, q in (("band x 0.75", {"k": .75}), ("band x 1.25", {"k": 1.25}), ("stop 0.10 ATR", {"stop_atr": .10}), ("stop 0.20 ATR", {"stop_atr": .20}), ("stop 1.0 ATR (almost none)", {"stop_atr": 1.0}), ("checks every 5 minutes", {"step": 5}), ("checks every 30 minutes", {"step": 30}), ("first check 10:30", {"first": 60})):
    v = {}
    for k in ("aligned", "rest"): r = K.evaluate(TEAM, FAMILY, {**PRIMARY, **q, "keep": k}, fn, X, kind="diagnostic", full=False, note=f"after the look: {name}, {k}"); ids[f"{name}, {k}"] = r["id"]; v[k] = K.load_vec(r)[1]; print(line(f"{name}, {k}", r["metrics"]), r["id"], flush=True)
    d = diff_boot(v["aligned"], v["rest"]); tab[name] = {"aligned": cell(v["aligned"]), "rest": cell(v["rest"]), "difference": d["difference"], "ci95": d["ci95"], "p": d["p_one_sided"]}
p = daily(X, fn(X, PRIMARY)); m = [z["aligned"]["mean"] for z in tab.values()]; tab["summary"] = {"settings with aligned above 0": int(sum(z > 0 for z in m)), "of": len(m), "median of the aligned means": float(np.median(m)), "primary over that median": float(np.nanmean(p[2]["net"]) / np.median(m)), "settings with a difference above 0": int(sum(z["difference"] > 0 for n, z in tab.items())), "with p below 0.05": int(sum(z["p"] < .05 for n, z in tab.items()))}
r = store("other settings of the band, after the look", X, p[2]["net"], p[2]["exc"], tab); print(r["id"]); [print("   ", a, "|", json.dumps(b)) for a, b in r["metrics"]["extra"].items()]; json.dump({"ids": ids, "table": r["id"], "extra": r["metrics"]["extra"]}, open(os.path.join(HERE, "settings.json"), "w"), indent=1)
