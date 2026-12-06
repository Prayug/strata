"""Reference: SPY, per calendar year from 2020 on, the number of sessions whose close was at least 2 percent below
the previous session's close (close-to-close change <= -2%)."""
import argparse
import json
from datetime import date

import numpy as np
import polars as pl

DAILY = "/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet"

ap = argparse.ArgumentParser()
ap.add_argument("--start", default="2020-01-01")
ap.add_argument("--end", default=None)
a = ap.parse_args()
start = date.fromisoformat(a.start)
end = date.fromisoformat(a.end) if a.end else None

d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
dates = d["date"].to_list()
close = np.round(d["close"].to_numpy().astype(float), 4)

# change from the previous session of the whole stored record (may lie before the period)
prev = np.full_like(close, np.nan)
prev[1:] = close[:-1]
chg = (close / prev - 1.0) * 100.0

idx = [i for i, dt in enumerate(dates) if dt >= start and (end is None or dt <= end)]
per_year_n = {}
per_year_k = {}
hits = []
no_prev = 0
for i in idx:
    y = str(dates[i].year)
    if np.isnan(prev[i]):
        no_prev += 1
        continue
    per_year_n[y] = per_year_n.get(y, 0) + 1
    per_year_k.setdefault(y, 0)
    if np.round(chg[i], 6) <= np.round(-2.0, 6):
        per_year_k[y] += 1
        hits.append(dates[i].isoformat())

total = sum(per_year_k.values())
n_eval = sum(per_year_n.values())
years = sorted(per_year_k)
figures = {f"drops of 2% or more in {y}": per_year_k[y] for y in years}
figures["total drops of 2% or more"] = total
figures["sessions evaluated"] = n_eval
figures["percent of sessions"] = round(100.0 * total / n_eval, 4) if n_eval else None
def _complete(y):
    yi = int(y)
    first_ok = dates[idx[0]].year < yi or dates[idx[0]] <= date(yi, 1, 5)
    last_ok = dates[idx[-1]].year > yi or dates[idx[-1]] >= date(yi, 12, 24)
    return first_ok and last_ok


full_years = [y for y in years if _complete(y)]
avg_all = total / len(years) if years else None
avg_full = (sum(per_year_k[y] for y in full_years) / len(full_years)) if full_years else None

out = {
    "what": "SPY: per calendar year, the number of sessions whose close was at least 2% below the previous session's close (close/prev_close - 1 <= -2%), with the total.",
    "period": [dates[idx[0]].isoformat(), dates[idx[-1]].isoformat()] if idx else [None, None],
    "sessions_in_period": len(idx),
    "sessions_meeting_conditions": total,
    "figures": figures,
    "alternatives": {
        "single total": {"figures": {"total": total}},
        "average per year (every year in the period, the last possibly partial)": {"figures": {"average per year": round(avg_all, 4) if avg_all is not None else None, "years": len(years)}},
        "average per complete calendar year": {"figures": {"average per full year": round(avg_full, 4) if avg_full is not None else None, "full years": len(full_years)}},
    },
    "hit_dates": hits,
    "conventions": [
        "daily record closes rounded to 4 decimals before use",
        "change = (close / previous session's close - 1) * 100; the previous close of the period's first session is taken from before the period",
        "'at least 2 percent below' = change <= -2, compared after rounding both sides to 6 decimals",
        "default period: 2020-01-01 to the last stored session",
    ],
}
print(json.dumps(out))
