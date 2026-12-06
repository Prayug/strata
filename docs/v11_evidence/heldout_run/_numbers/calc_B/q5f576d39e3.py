"""Reference: QQQ, day after a close-to-close decline of 2% or more: how often the next close is above the down day's
close, and the mean next-day close-to-close change."""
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
opn = np.round(d["open"].to_numpy().astype(float), 4)
n = len(close)
idx = [i for i, x in enumerate(dates) if (start is None or x >= start) and (end is None or x <= end)]

cases, novalue, up, chg, oc = 0, 0, 0, [], []
for i in idx:
    if i == 0:
        continue
    ch = (close[i] / close[i - 1] - 1) * 100
    if not (np.round(ch, 6) <= -2):
        continue
    cases += 1
    if i + 1 >= n:
        novalue += 1
        continue
    if np.round(close[i + 1], 6) > np.round(close[i], 6):
        up += 1
    chg.append((close[i + 1] / close[i] - 1) * 100)
    oc.append((close[i + 1] / opn[i + 1] - 1) * 100)
m = len(chg)
chg = np.array(chg)
oc = np.array(oc)
print(json.dumps({
    "what": "QQQ: sessions closing 2% or more below the previous close; on the next session, the count and share closing above the down day's close, and the mean next-day close-to-close percent change.",
    "period": [dates[idx[0]].isoformat(), dates[idx[-1]].isoformat()] if idx else [None, None],
    "sessions_in_period": len(idx),
    "sessions_meeting_conditions": cases,
    "figures": {
        "down_days": cases,
        "with_next_day": m,
        "next_day_up": up,
        "percent_up": round(100 * up / m, 6) if m else None,
        "mean_next_day_change_pct": round(float(chg.mean()), 6) if m else None,
    },
    "alternatives": {
        "median next-day close-to-close change": {"figures": {"median_next_day_change_pct": round(float(np.median(chg)), 6) if m else None}},
        "next day open to close": {"figures": {
            "next_day_open_to_close_up": int(np.sum(np.round(oc, 6) > 0)),
            "percent_open_to_close_up": round(100 * float(np.sum(np.round(oc, 6) > 0)) / m, 6) if m else None,
            "mean_next_day_open_to_close_pct": round(float(oc.mean()), 6) if m else None}},
    },
    "conventions": [
        "daily closes rounded to 4 decimals; decline compared as round(change,6) <= -2 (2% or worse)",
        "'up' = next close strictly above the down day's close",
        "the next session may lie past the period end; a down day on the last stored session has no value and is counted apart",
        "open-to-close alternative uses the daily record's open",
    ],
}))
