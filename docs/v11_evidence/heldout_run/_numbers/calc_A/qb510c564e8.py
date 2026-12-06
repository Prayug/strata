"""IWM daily range by weekday: range_pct = (high - low) / open * 100 on the daily record, per weekday mean, median, count."""
import argparse
import json
from datetime import date

import numpy as np
import polars as pl

DAILY = "/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/IWM/underlying/trade/1d/v1/data/daily.parquet"
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]

ap = argparse.ArgumentParser()
ap.add_argument("--start", default="2010-01-01")
ap.add_argument("--end", default="2025-12-31")
a = ap.parse_args()
start, end = date.fromisoformat(a.start), date.fromisoformat(a.end)

d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
d = d.filter((pl.col("date") >= start) & (pl.col("date") <= end))
dates = d["date"].to_list()
o = np.round(d["open"].to_numpy().astype(float), 4)
h = np.round(d["high"].to_numpy().astype(float), 4)
lo = np.round(d["low"].to_numpy().astype(float), 4)
ok = ~(np.isnan(o) | np.isnan(h) | np.isnan(lo)) & (o != 0)
rng = np.full(len(o), np.nan)
rng[ok] = (h[ok] - lo[ok]) / o[ok] * 100
wd = np.array([x.isoweekday() for x in dates])

figures = {}
means, medians = {}, {}
for k, name in enumerate(DAYS, start=1):
    v = rng[(wd == k) & ok]
    figures[f"{name} count"] = int(len(v))
    m = float(np.mean(v)) if len(v) else None
    md = float(np.median(v)) if len(v) else None
    figures[f"{name} mean range_pct"] = m
    figures[f"{name} median range_pct"] = md
    means[name], medians[name] = m, md
allv = rng[ok]
figures["all days count"] = int(len(allv))
figures["all days mean range_pct"] = float(np.mean(allv)) if len(allv) else None
figures["all days median range_pct"] = float(np.median(allv)) if len(allv) else None
valid_means = {k: v for k, v in means.items() if v is not None}
valid_meds = {k: v for k, v in medians.items() if v is not None}
if valid_means:
    lowest_mean = min(valid_means, key=valid_means.get)
    lowest_med = min(valid_meds, key=valid_meds.get)
    figures["Monday has the smallest mean (1 yes, 0 no)"] = int(lowest_mean == "Monday")
    figures["Monday has the smallest median (1 yes, 0 no)"] = int(lowest_med == "Monday")
    figures["rank of Monday by mean, 1 = smallest"] = 1 + sorted(valid_means.values()).index(valid_means["Monday"]) if "Monday" in valid_means else None
    figures["rank of Monday by median, 1 = smallest"] = 1 + sorted(valid_meds.values()).index(valid_meds["Monday"]) if "Monday" in valid_meds else None

out = {
    "what": "IWM, daily record, sessions in the period: range_pct = (high - low) / open * 100 per session; mean, median and count per weekday Monday to Friday, and whether Monday has the smallest mean and median.",
    "period": [dates[0].isoformat() if dates else None, dates[-1].isoformat() if dates else None],
    "sessions_in_period": len(dates),
    "sessions_meeting_conditions": int(ok.sum()),
    "figures": figures,
    "alternatives": {},
    "conventions": [
        "Open, high and low taken from the daily record (yahoo daily bars) on every session, as the author asked for daily data and regular daily bars; this departs from the tool's convention (section 3) that on whole minute sessions (2016 on) open is the first minute bar's open and high/low the minute extremes with the close.",
        "Daily prices rounded to 4 decimals with numpy.round before use (section 1).",
        "Default period calendar 2010-01-01 to 2025-12-31 inclusive; every session of the daily record counts, no other filter.",
        "Weekday from the session's date (ISO, Monday = 1). Median is numpy.median (mean of the two middle values for an even count).",
    ],
}
print(json.dumps(out))
