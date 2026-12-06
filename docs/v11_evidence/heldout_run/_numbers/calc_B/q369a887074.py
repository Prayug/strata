"""QQQ: on Fridays, how often the session closes above the previous session's close (daily record)."""
import argparse
import json

import numpy as np
import polars as pl

DAILY = "/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/QQQ/underlying/trade/1d/v1/data/daily.parquet"

ap = argparse.ArgumentParser()
ap.add_argument("--start")
ap.add_argument("--end")
a = ap.parse_args()

d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
dates = d["date"].to_list()
close = np.round(d["close"].to_numpy().astype(float), 4)
prev = np.concatenate([[np.nan], close[:-1]])

import datetime as dt

start = dt.date.fromisoformat(a.start) if a.start else None
end = dt.date.fromisoformat(a.end) if a.end else None
idx = [i for i, x in enumerate(dates) if (start is None or x >= start) and (end is None or x <= end)]

fri = [i for i in idx if dates[i].weekday() == 4]
k = n = 0
unknown = 0
for i in fri:
    if np.isnan(prev[i]):
        unknown += 1
        continue
    n += 1
    if np.round(close[i], 6) > np.round(prev[i], 6):
        k += 1
# baseline over all sessions of the period
bk = bn = 0
for i in idx:
    if np.isnan(prev[i]):
        continue
    bn += 1
    if np.round(close[i], 6) > np.round(prev[i], 6):
        bk += 1

out = {
    "what": "Among QQQ sessions falling on a Friday, the share whose daily close is strictly above the previous session's close.",
    "period": [str(dates[idx[0]]), str(dates[idx[-1]])] if idx else [None, None],
    "sessions_in_period": len(idx),
    "sessions_meeting_conditions": k,
    "figures": {
        "friday_sessions": len(fri),
        "friday_sessions_evaluable": n,
        "friday_close_up": k,
        "friday_close_up_percent": round(100 * k / n, 4) if n else None,
        "baseline_all_sessions_up": bk,
        "baseline_all_sessions_evaluable": bn,
        "baseline_all_sessions_up_percent": round(100 * bk / bn, 4) if bn else None,
    },
    "alternatives": {},
    "conventions": [
        "Daily record (yahoo) close, rounded to 4 decimals; comparison on values rounded to 6 decimals.",
        "'Previous close' is the previous row of the daily record (previous trading session), which may lie before the period start.",
        "Close up = strictly above the previous close; an unchanged close counts as not up.",
        "Friday = session date is a Friday; the first stored session has no previous close and is left out.",
    ],
}
print(json.dumps(out))
