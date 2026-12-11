"""No strata import. Plan A's trades (5m bars): reported MFE against the best running result seen on raw 1m bars up to and including the minute of the exit."""
import json, polars as pl
from datetime import datetime, timedelta
S = "<scratch>"
tr = json.load(open(f"{S}/review/futures/run_plans_out.json"))["A"]["record"]["_trades"]
d = pl.read_parquet(f"{S}/futures_raw/NQ_cnbc_front_1m_cnbc.parquet").sort("ts")
idx = {t: (h, l) for t, h, l in d.select("ts", "high", "low").iter_rows()}
over = []; n = 0
for t in tr:
    if t["exit_reason"] != "stop": continue
    s = 1 if t["side"] == "long" else -1; e = t["entry_price"]; stop = t["stop_price"]
    t0 = datetime.fromisoformat(t["entry_time"].replace("Z", "+00:00")); t1 = datetime.fromisoformat(t["exit_time"].replace("Z", "+00:00"))
    best = 0.0; x = t0; ok = True
    while x < t1:
        if x not in idx: ok = False; break
        h, l = idx[x]; fav = (h - e) * s if s > 0 else (e - l); adv_hit = (l <= stop) if s > 0 else (h >= stop)
        best = max(best, fav)           # generous: the whole minute of the stop is counted
        if adv_hit: break
        x += timedelta(minutes=1)
    if not ok: continue
    n += 1
    true_mfe = best * 20 - 2.25
    if t["mfe"] > true_mfe + 0.01: over.append((t["id"], t["entry_time"], t["mfe"], round(true_mfe, 2)))
print("stopped trades checked", n, "| reported MFE above the 1m bound on", len(over)); print(over[:6])
print("sum of excess dollars", round(sum(a[2] - a[3] for a in over), 2))
