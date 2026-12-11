"""Lab finding i20261211-de27c8-orb15-plain, development 2016-2021, recomputed from SPY 1-minute bars per LAB.md 'Execution'."""
import polars as pl, numpy as np
from vlib import minutes
m = minutes("SPY").filter((pl.col("d") >= pl.date(2016, 1, 1)) & (pl.col("d") <= pl.date(2021, 12, 31)))
out = []
for (d,), g in m.sort("ts").group_by(["d"], maintain_order=True):
    mm = g["m"].to_numpy() - 570; o, h, l, c = (g[x].to_numpy() for x in ("open", "high", "low", "close"))
    rng = mm < 15
    if rng.sum() == 0: continue
    hi, lo = h[rng].max(), l[rng].min()
    tr = None
    for i in range(len(mm)):
        if mm[i] < 14: continue
        side = 1 if c[i] > hi else (-1 if c[i] < lo else 0)
        if side == 0: continue
        j = i + 1
        if j >= len(mm) or mm[j] < 1 or mm[j] > 360: break
        e = o[j]; stop = lo if side > 0 else hi
        x, why = None, None
        if side * (e - stop) <= 0: x, why = e, "stop"
        else:
            for k in range(j, len(mm)):
                if side * (o[k] - stop) <= 0 and k > j: x, why = o[k], "stop"; break
                if (side > 0 and l[k] <= stop) or (side < 0 and h[k] >= stop): x, why = stop, "stop"; break
            if x is None: x, why = c[-1], "eod"
        gross = side * (x / e - 1) * 1e4
        cost = 0.5 + 0.5 * x / e + (0.5 * x / e if why == "stop" else 0)
        tr = (str(d), int(d.year), side, e, x, why, gross - cost); break
    if tr: out.append(tr)
t = pl.DataFrame(out, schema=["d", "y", "side", "e", "x", "why", "bp"], orient="row")
print("trades", t.height, "mean bp", round(t["bp"].mean(), 4), "win", round((t["bp"] > 0).mean() * 100, 1), t.group_by("why").len().rows())
print(t.group_by("y").agg(pl.len(), pl.col("bp").mean().round(3)).sort("y").rows())
