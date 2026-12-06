"""IWM calendar-month returns since 2000: for each of the twelve months, the average month return (previous month's
last close to the month's last close, percent) and the share of years it finished higher. Reads only the stored
daily price file."""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

DAILY = "/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/IWM/underlying/trade/1d/v1/data/daily.parquet"
NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2000-01-01")
    ap.add_argument("--end", default=None)
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start)
    end = dt.date.fromisoformat(a.end) if a.end else None

    d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    dates = d["date"].to_list()
    close = np.round(d["close"].to_numpy(), 4)
    opn = d["open"].to_numpy()
    opn = np.where(np.isnan(opn), np.nan, np.round(opn, 4))
    last_date = dates[-1]

    # month -> (first index, last index)
    months = {}
    for i, x in enumerate(dates):
        k = (x.year, x.month)
        if k not in months:
            months[k] = [i, i]
        months[k][1] = i
    keys = sorted(months)

    period = [x for x in dates if x >= start and (end is None or x <= end)]

    rows = []  # (year, month, ret_prev_close, ret_first_open, month_end_date)
    for j, k in enumerate(keys):
        fi, li = months[k]
        y, mo = k
        month_end = (dt.date(y + (mo == 12), mo % 12 + 1, 1) - dt.timedelta(days=1))
        if not last_date > month_end:
            continue  # the month has not ended in the stored history
        md = dates[li]
        if md < start or (end is not None and md > end):
            continue  # the month's last session must lie in the period
        if j == 0 or keys[j - 1] != ((y, mo - 1) if mo > 1 else (y - 1, 12)):
            continue  # no previous month-end close
        pli = months[keys[j - 1]][1]
        r1 = (close[li] / close[pli] - 1) * 100
        r2 = (close[li] / opn[fi] - 1) * 100 if not np.isnan(opn[fi]) and opn[fi] != 0 else np.nan
        rows.append((y, mo, r1, r2, md))

    figures, alt_med, alt_open = {}, {}, {}
    means = {}
    for mo in range(1, 13):
        r = np.array([x[2] for x in rows if x[1] == mo])
        r2 = np.array([x[3] for x in rows if x[1] == mo and not np.isnan(x[3])])
        n = len(r)
        up = int(np.sum(np.round(r, 6) > 0)) if n else 0
        nm = NAMES[mo - 1]
        figures[f"{nm} years"] = n
        figures[f"{nm} mean return %"] = round(float(np.mean(r)), 6) if n else None
        figures[f"{nm} years higher"] = up
        figures[f"{nm} percent higher"] = round(100 * up / n, 6) if n else None
        means[nm] = float(np.mean(r)) if n else None
        alt_med[f"{nm} median return %"] = round(float(np.median(r)), 6) if n else None
        n2 = len(r2)
        up2 = int(np.sum(np.round(r2, 6) > 0)) if n2 else 0
        alt_open[f"{nm} mean return % (first open to last close)"] = round(float(np.mean(r2)), 6) if n2 else None
        alt_open[f"{nm} percent higher (first open to last close)"] = round(100 * up2 / n2, 6) if n2 else None
        alt_open[f"{nm} years (first open to last close)"] = n2
    ranked = sorted([k for k in means if means[k] is not None], key=lambda k: -means[k])
    if "Jan" in ranked:
        figures["January rank by mean (1 = best of 12)"] = ranked.index("Jan") + 1
    all_r = np.array([x[2] for x in rows])
    if len(all_r):
        figures["all months mean return %"] = round(float(np.mean(all_r)), 6)
        figures["all months percent higher"] = round(100 * float(np.sum(np.round(all_r, 6) > 0)) / len(all_r), 6)

    print(json.dumps({
        "what": "IWM: for each calendar month, the mean percent return from the previous month's last close to the month's last "
                "close, and the count and percentage of years the month finished higher; January compared with the rest.",
        "period": [str(period[0]), str(period[-1])] if period else [None, None],
        "sessions_in_period": len(period),
        "sessions_meeting_conditions": len(rows),
        "figures": figures,
        "alternatives": {
            "median instead of mean": {"figures": alt_med},
            "month's first open to last close": {"figures": alt_open},
        },
        "conventions": [
            "IWM daily record starts 2000-05-26, so the first full month return is June 2000 (May 2000 has no previous month-end close)",
            "a month counts only once it has ended in the stored history (a session dated after its last calendar day exists); the current partial month is excluded",
            "a month is in the period when its last session lies in the period; the previous month-end close may lie before the period",
            "closes rounded to 4 decimals; 'higher' = return > 0 after rounding to 6 decimals",
            "sessions_meeting_conditions = number of month returns counted",
        ],
    }))


if __name__ == "__main__":
    main()
