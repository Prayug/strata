"""Reference: QQQ, sessions closing at least 2% below the previous close: median (and mean) percent change from that
close to the close five sessions later, and the number of cases."""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

DAILY = "/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/QQQ/underlying/trade/1d/v1/data/daily.parquet"

ap = argparse.ArgumentParser()
ap.add_argument("--start")
ap.add_argument("--end")
a = ap.parse_args()
start = dt.date.fromisoformat(a.start) if a.start else None
end = dt.date.fromisoformat(a.end) if a.end else None

d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
dates = d["date"].to_list()
close = np.round(d["close"].to_numpy().astype(float), 4)
n = len(close)
idx = [i for i, x in enumerate(dates) if (start is None or x >= start) and (end is None or x <= end)]

cases, novalue, vals = 0, 0, []
for i in idx:
    if i == 0:
        continue
    ch = (close[i] / close[i - 1] - 1) * 100
    if not (np.round(ch, 6) <= -2):
        continue
    cases += 1
    if i + 5 >= n:
        novalue += 1
        continue
    vals.append((close[i + 5] / close[i] - 1) * 100)
v = np.array(vals)
print(json.dumps({
    "what": "QQQ: sessions closing 2% or more below the previous close; median percent change from that close to the close 5 sessions later, with the count of cases.",
    "period": [dates[idx[0]].isoformat(), dates[idx[-1]].isoformat()] if idx else [None, None],
    "sessions_in_period": len(idx),
    "sessions_meeting_conditions": cases,
    "figures": {
        "down_days": cases,
        "n_with_t_plus_5": len(vals),
        "no_t_plus_5_value": novalue,
        "median_5d_return_pct": round(float(np.median(v)), 6) if len(v) else None,
    },
    "alternatives": {"mean shown next to median": {"figures": {"mean_5d_return_pct": round(float(v.mean()), 6) if len(v) else None}}},
    "conventions": [
        "daily closes rounded to 4 decimals; decline compared as round(change,6) <= -2",
        "T+5 = close of the 5th session after the down day; may reach past the period end",
        "overlapping cases kept; down days too recent to have a T+5 close are counted apart",
    ],
}))
