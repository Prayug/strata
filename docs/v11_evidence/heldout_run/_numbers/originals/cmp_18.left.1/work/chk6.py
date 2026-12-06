import json, runpy, sys
# reuse program 06 functions by loading its namespace without running main
ns = runpy.run_path("/private/tmp/claude-501/-Users-prayugsigdel/933fc6e8-8ed8-4560-b611-d85a5d318c01/scratchpad/v11/inbox/23a851d6c7/cmp_18/programs/06.py", run_name="x")
DATA = ns["DATA"]
D = ns["read_daily"](f"{DATA}/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet")
import polars as pl, glob
vix = {}
for p in glob.glob(f"{DATA}/cboe/VIX/underlying/*/1d/v1/data/daily.parquet"):
    for r in pl.read_parquet(p).iter_rows(named=True):
        vix[r["date"]] = ns["r4"](r["close"])
mo = ns["minute_opens"]("SPY", set(range(2016, 2027)))
for i in range(1, len(D)):
    v = vix.get(D[i-1]["date"])
    if v is None or not v > 25: continue
    o = mo.get(D[i]["date"], D[i]["open"])
    g = (o / D[i-1]["close"] - 1) * 100
    if -1.05 <= g <= -0.95:
        print(D[i]["date"], round(g, 6), o, D[i]["close"], D[i]["close"] > o, "daily open", D[i]["open"])
