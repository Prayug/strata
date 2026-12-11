"""No strata import. Moving-block bootstrap over trade dates (blocks of 5, 2000 draws, seed 0) of each backtest's net result: what the headline does not say."""
import json, numpy as np, math
o = json.load(open("<scratch>/review/futures/run_plans_out.json"))
for k in "ABCD":
    r = o[k]["record"]; by = {e["trade_date"]: e["realised"] for e in r["equity"]}
    d = sorted(by); x = np.array([by[q] for q in d]); n = len(x); rng = np.random.default_rng(0); nb = math.ceil(n / 5); v = []
    for _ in range(2000):
        st = rng.integers(0, n - 4, size=nb); v.append(x[np.concatenate([np.arange(s, s + 5) for s in st])[:n]].sum())
    print(k, "net", round(x.sum(), 2), "trade dates", n, "95% interval of the net over resampled dates", [round(float(np.percentile(v, q))) for q in (2.5, 97.5)], "| headline:", r["headline"][:70], "| short-history note:", any(s.startswith("Short") for s in r["notes"]))
