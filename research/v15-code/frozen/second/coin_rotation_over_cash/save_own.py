"""Run both rules on the development tables at 10, 25, 40 and 80 bp and write the figures down BEFORE anything of the first implementation is opened."""
import importlib.util, json, os, sys, time
import numpy as np
W = "@V15_WORK@"; ME = f"{W}/work/repl-P"

def load(name):
    sp = importlib.util.spec_from_file_location(name, f"{ME}/{name}.py"); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m

def line(x):
    n = len(x); return {"mean_bp": round(float(x.mean()), 3), "sd_bp": round(float(x.std(ddof=1)), 1), "t_plain": round(float(x.mean() / x.std(ddof=1) * n ** 0.5), 2)}

out = {"written": time.strftime("%Y-%m-%d %H:%M:%S")}
for rule, name in (("B", "repl_crypto_rotation_defensive"), ("A", "repl_crypto_rotation")):
    m = load(name); o = {}
    for c in (40.0, 10.0, 25.0, 80.0):
        r = m.run(f"{W}/dev", ("dev",), cost_bp=c)
        d = r["dates"].astype("datetime64[D]")
        q = {"rows": len(d), "first": str(d[0]), "last": str(d[-1]), "trade_days": int(r["traded"].sum()), "net": line(r["net"]), "bench": line(r["bench"]), "excess": line(r["excess"]),
             "wealth_multiple": round(float(np.prod(1 + r["net"] / 1e4)), 2), "bench_multiple": round(float(np.prod(1 + r["bench"] / 1e4)), 2), "mean_turnover_per_trade": round(float(r["turnover"][r["traded"]].mean()), 3)}
        if c == 40.0:
            y = d.astype("datetime64[Y]").astype(int) + 1970
            q["by_year"] = {int(k): {"net": round(float(r["net"][y == k].mean()), 2), "bench": round(float(r["bench"][y == k].mean()), 2), "excess": round(float(r["excess"][y == k].mean()), 2), "trades": int(r["traded"][y == k].sum())} for k in np.unique(y)}
            late = np.array([max(z["hours_late"]) for z in r["trades"]]); q["trade_days_without_a_trade_in_the_01h_hour"] = int((late > 0).sum()); q["latest_fill_hours"] = int(late.max())
            np.savez(f"{ME}/own_{rule}.npz", **{k: v for k, v in r.items() if isinstance(v, np.ndarray)}); json.dump(r["trades"], open(f"{ME}/own_{rule}_trades.json", "w"), indent=0)
            if rule == "B":
                g = r["gap"]; q["days_within_1e-6_of_the_band"] = int((abs(g - 0.25) < 1e-6).sum()); q["days_within_1e-3_of_the_band"] = int((abs(g - 0.25) < 1e-3).sum())
                q["mean_coin_share"] = round(float(r["coin_share"].mean()), 4); q["mean_wished_u"] = round(float(r["u"].mean()), 4)
            q["days_beta_at_a_limit"] = int(((r["beta"] <= 0.2) | (r["beta"] >= 3)).sum())
        o[f"{c:g}bp"] = q
    out[rule] = o
json.dump(out, open(f"{ME}/own_figures.json", "w"), indent=1); print(json.dumps(out, indent=1))
