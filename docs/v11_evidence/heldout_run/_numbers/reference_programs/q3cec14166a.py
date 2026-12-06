"""SPY: per calendar year (2020 onward by default), the number of sessions whose close is at least 2 percent below
the previous session's close (close to close), with the total and the mean per year."""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

PATH = "/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet"

ap = argparse.ArgumentParser()
ap.add_argument("--start", default="2020-01-01")
ap.add_argument("--end", default=None)
a = ap.parse_args()
start = dt.date.fromisoformat(a.start)
end = dt.date.fromisoformat(a.end) if a.end else None

d = pl.read_parquet(PATH).select("date", "close").filter(pl.col("close").is_not_null()).sort("date")
dates = d["date"].to_list()
close = np.round(d["close"].to_numpy().astype(float), 4)

prev = np.full_like(close, np.nan)
prev[1:] = close[:-1]
with np.errstate(invalid="ignore", divide="ignore"):
    chg = (close / prev - 1.0) * 100.0
chg_r = np.round(chg, 6)

idx = [i for i, x in enumerate(dates) if x >= start and (end is None or x <= end)]
per_year, per_year_strict, sessions_per_year = {}, {}, {}
hits, hits_strict, evaluable = [], [], 0
for i in idx:
    y = str(dates[i].year)
    sessions_per_year[y] = sessions_per_year.get(y, 0) + 1
    per_year.setdefault(y, 0)
    per_year_strict.setdefault(y, 0)
    if np.isnan(chg[i]):
        continue
    evaluable += 1
    if chg_r[i] <= -2.0:
        per_year[y] += 1
        hits.append(i)
    if chg_r[i] < -2.0:
        per_year_strict[y] += 1
        hits_strict.append(i)

n_years = len(per_year)
total = len(hits)
figures = {f"days down 2% or more in {y}": c for y, c in per_year.items()}
figures["total days down 2% or more"] = total
figures["mean days per calendar year"] = round(total / n_years, 4) if n_years else None
figures["percent of sessions"] = round(100.0 * total / evaluable, 4) if evaluable else None

alt_strict = {f"days down more than 2% in {y}": c for y, c in per_year_strict.items()}
alt_strict["total"] = len(hits_strict)

out = {
    "what": "SPY: count of sessions per calendar year whose close is at least 2% below the previous session's close "
            "(close-to-close percent change <= -2), plus the total and the mean per year.",
    "period": [dates[idx[0]].isoformat(), dates[idx[-1]].isoformat()] if idx else [None, None],
    "sessions_in_period": len(idx),
    "sessions_meeting_conditions": total,
    "figures": figures,
    "alternatives": {
        "strictly more than 2% down (< -2)": {"figures": alt_strict},
        "single total / average per year (also_fine)": {"figures": {
            "total": total, "mean per year": figures["mean days per calendar year"]}},
    },
    "sessions_per_year": sessions_per_year,
    "hit_dates": [(dates[i].isoformat(), round(float(chg[i]), 4)) for i in hits],
    "conventions": [
        "Daily record closes rounded to 4 decimals (numpy.round) before use; rows with null close dropped.",
        "Change = (close / previous session's close - 1) * 100; the previous close may lie before the period.",
        "Comparison on values rounded to 6 decimals; 'at least 2 percent' read as change <= -2.",
        "Default period: 2020-01-01 to the last stored session; the current year is partial.",
        "Mean per year divides by the number of calendar years with a session in the period (partial years included).",
    ],
}
print(json.dumps(out))
