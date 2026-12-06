"""Reference: SPY, days with a close-to-close decline of more than 2%; 5-session forward return percentiles,
split by the year of the down day: 1993-2009 and 2010-2025."""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

DAILY = "/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet"

ap = argparse.ArgumentParser()
ap.add_argument("--start")
ap.add_argument("--end")
a = ap.parse_args()
start = dt.date.fromisoformat(a.start) if a.start else dt.date(1993, 1, 1)
end = dt.date.fromisoformat(a.end) if a.end else dt.date(2025, 12, 31)

d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
dates = d["date"].to_list()
close = np.round(d["close"].to_numpy().astype(float), 4)
n = len(close)

idx = [i for i, x in enumerate(dates) if start <= x <= end]
groups = {"1993-2009": (1993, 2009), "2010-2025": (2010, 2025)}
res = {}
alln = 0
for name, (y0, y1) in groups.items():
    vals, novalue, cases = [], 0, 0
    for i in idx:
        if not (y0 <= dates[i].year <= y1) or i == 0:
            continue
        ch = (close[i] / close[i - 1] - 1) * 100
        if not (np.round(ch, 6) < -2):
            continue
        cases += 1
        if i + 5 >= n:
            novalue += 1
            continue
        vals.append((close[i + 5] / close[i] - 1) * 100)
    alln += cases
    v = np.array(vals)
    f = {"down_days": cases, "n": len(vals), "no_forward_value": novalue}
    if len(v):
        for p in (10, 25, 50, 75, 90):
            f[f"p{p}"] = round(float(np.percentile(v, p)), 6)
        f["mean"] = round(float(v.mean()), 6)
    res[name] = f

figs = {}
for g, f in res.items():
    for k, val in f.items():
        figs[f"{g} {k}"] = val

print(json.dumps({
    "what": "SPY: on sessions whose close is more than 2% below the previous close, percent change from that close to the close 5 sessions later; p10/p25/p50/p75/p90 and n, separately for down days in 1993-2009 and 2010-2025.",
    "period": [dates[idx[0]].isoformat(), dates[idx[-1]].isoformat()] if idx else [None, None],
    "sessions_in_period": len(idx),
    "sessions_meeting_conditions": alln,
    "figures": figs,
    "alternatives": {},
    "conventions": [
        "daily closes rounded to 4 decimals; decline compared as round(change,6) < -2 (strictly more than 2%)",
        "forward return = close of session i+5 / close of down day - 1, may reach past the period end",
        "overlapping cases kept; a case belongs to the group of its down day's year",
        "percentiles by numpy.percentile linear interpolation",
        "the previous close of the period's first session is used even if before the period",
    ],
}))
