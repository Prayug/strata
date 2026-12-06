"""IWM calendar-month returns: for each of the 12 months, mean (and median) return from the previous month's last
close to the month's last close, and the share of years the month finished higher. Daily record only."""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

DAILY = "/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/IWM/underlying/trade/1d/v1/data/daily.parquet"

ap = argparse.ArgumentParser()
ap.add_argument("--start")
ap.add_argument("--end")
a = ap.parse_args()
start = dt.date.fromisoformat(a.start) if a.start else None
end = dt.date.fromisoformat(a.end) if a.end else None

d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
dates = d["date"].to_list()
close = np.round(d["close"].to_numpy(), 4)
opn = np.round(d["open"].to_numpy(), 4)  # daily open (before 2016 the only open; first-month open used only as an alternative)
last_date = dates[-1]

# group sessions by (year, month)
months = {}
for i, x in enumerate(dates):
    months.setdefault((x.year, x.month), []).append(i)
keys = sorted(months)

def month_end(y, m):
    return (dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1))

in_period = [x for x in dates if (start is None or x >= start) and (end is None or x <= end)]

rows = []  # (year, month, ret, ret_open_to_close, last session date)
for k_idx, (y, m) in enumerate(keys):
    idx = months[(y, m)]
    li = idx[-1]
    ld = dates[li]
    if (start is not None and ld < start) or (end is not None and ld > end):
        continue
    if not last_date > month_end(y, m):  # the month has not ended in the stored history
        continue
    if k_idx == 0:
        continue  # no previous month close
    py, pm = keys[k_idx - 1]
    # previous calendar month must be the immediately preceding month
    if (py * 12 + pm) != (y * 12 + m) - 1:
        continue
    prev_close = close[months[(py, pm)][-1]]
    r = (close[li] / prev_close - 1) * 100
    r_oc = (close[li] / opn[idx[0]] - 1) * 100
    up = bool(np.round(close[li], 6) > np.round(prev_close, 6))
    up_oc = bool(np.round(close[li], 6) > np.round(opn[idx[0]], 6))
    rows.append((y, m, r, r_oc, up, up_oc, ld))

names = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
         "November", "December"]
figs = {}
alt_med = {}
alt_oc = {}
for m in range(1, 13):
    rs = [r for r in rows if r[1] == m]
    n = len(rs)
    k = sum(r[4] for r in rs)
    v = np.array([r[2] for r in rs])
    voc = np.array([r[3] for r in rs])
    koc = sum(r[5] for r in rs)
    nm = names[m - 1]
    figs[f"{nm} mean return %"] = round(float(v.mean()), 4) if n else None
    figs[f"{nm} months higher"] = int(k)
    figs[f"{nm} months counted"] = n
    figs[f"{nm} % higher"] = round(100 * k / n, 2) if n else None
    alt_med[f"{nm} median return %"] = round(float(np.median(v)), 4) if n else None
    alt_oc[f"{nm} mean first-open-to-last-close %"] = round(float(voc.mean()), 4) if n else None
    alt_oc[f"{nm} % higher open-to-close"] = round(100 * koc / n, 2) if n else None
    alt_oc[f"{nm} median first-open-to-last-close %"] = round(float(np.median(voc)), 4) if n else None

means = {m: figs[f"{names[m-1]} mean return %"] for m in range(1, 13) if figs[f"{names[m-1]} mean return %"] is not None}
rank = sorted(means, key=lambda m: -means[m])
if 1 in means:
    figs["January rank by mean (1 = best of 12)"] = rank.index(1) + 1
    others = [r[2] for r in rows if r[1] != 1]
    figs["mean of all other months %"] = round(float(np.mean(others)), 4)
    ko = sum(r[4] for r in rows if r[1] != 1)
    figs["% higher, all other months"] = round(100 * ko / len(others), 2)
ranks_up = sorted([m for m in range(1, 13) if figs[f"{names[m-1]} % higher"] is not None],
                  key=lambda m: -figs[f"{names[m-1]} % higher"])
if 1 in ranks_up:
    figs["January rank by % higher (1 = best of 12)"] = ranks_up.index(1) + 1

out = {
    "what": "IWM: for each calendar month, the mean percent return from the previous month's last close to the month's "
            "last close and the share of years the month closed above the previous month's last close; months counted "
            "are those whose last session lies in the period and that have ended in the stored history.",
    "period": [str(in_period[0]), str(in_period[-1])] if in_period else [None, None],
    "sessions_in_period": len(in_period),
    "sessions_meeting_conditions": len(rows),
    "figures": figs,
    "alternatives": {
        "median instead of mean": {"figures": alt_med},
        "month's first open to its last close": {"figures": alt_oc},
    },
    "conventions": [
        "daily record (yahoo), prices rounded to 4 decimals on load",
        "a month is counted when its last session lies in the period; the previous month's last close may lie before the period",
        "a month is counted only if it has ended in the stored history (a session exists after its last calendar day), as period_close does; the current incomplete month is left out",
        "the first stored month (May 2000, from 2000-05-26) has no previous month-end close and is left out",
        "'higher' means month-end close strictly above the previous month-end close (compared at 6 decimals); a tie counts as not higher",
        "sessions_meeting_conditions = number of month returns counted (all twelve months together)",
        "the open-to-close alternative uses the daily record's open of the month's first session",
    ],
}
print(json.dumps(out))
