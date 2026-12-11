"""Exact check of Strata's statistics block (Q2 overall + Monday, Q10) against my own numbers from the daily record.
day change = close / previous close - 1 in percent, prices rounded to 4 decimals (single precision widened)."""
import json, numpy as np, pandas as pd
from scipy import stats
D = "<scratch>/sandbox/recompute-studies/market/datasets"
d = pd.read_parquet(f"{D}/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet"); d["date"] = pd.to_datetime(d.date); d = d.sort_values("date").set_index("date")
c = d.close.round(4); r = (c / c.shift(1) - 1) * 100
P = r.loc["2016-01-04":"2026-12-10"]
def block(x):
    x = np.asarray(x, float); n = len(x); se = x.std(ddof=1) / np.sqrt(n); tq = stats.t.ppf(0.975, n - 1)
    return {"n": n, "mean": x.mean(), "median": float(np.median(x)), "std_ddof1": x.std(ddof=1), "std_ddof0": x.std(ddof=0), "min": x.min(), "max": x.max(),
            "p10": np.percentile(x, 10), "p25": np.percentile(x, 25), "p75": np.percentile(x, 75), "p90": np.percentile(x, 90),
            "share_zero": float((np.round(x, 6) == 0).mean()), "ci95": [x.mean() - tq * se, x.mean() + tq * se], "t": x.mean() / se}
S2 = json.load(open("strata_2_weekday.json"))["figures"]
def show(name, mine, st):
    print("==", name)
    for k, sk in [("n", "n"), ("mean", "mean"), ("median", "median"), ("std_ddof1", "std"), ("min", "min"), ("max", "max"), ("share_zero", "share_zero"), ("t", "t_against_zero")]:
        print(f"   {k:10s} mine {mine[k]!r:24} strata {st.get(sk)!r}")
    for p in ["10", "25", "75", "90"]:
        print(f"   p{p:9s} mine {mine['p'+p]!r:24} strata {st['percentiles'][p]!r}")
    print(f"   ci95       mine {mine['ci95']} strata {st.get('mean_interval_95')}")
show("Q2 all", block(P), S2["measure"])
show("Q2 Monday", block(P[P.index.dayofweek == 0]), S2["split"][0]["measure"])
prev = r.shift(1).loc["2016-01-04":"2026-12-10"]
S10 = json.load(open("strata_10_after_2pct_down.json"))
st10 = [m for m in [S10["figures"]["measure"]] + [x["figures"]["measure"] for x in S10.get("more", [])] if m["type"] == "statistics"][0]
show("Q10 after <=-2%", block(P[np.round(prev, 6) <= -2]), st10)
