"""QQQ: average monthly percent return by calendar month over the stored daily history; the worst month is the one
with the lowest average. Reads only the stored daily price file."""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

SYM = "QQQ"
DAILY = f"/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet"
NAMES = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
         "November", "December"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else None
    end = dt.date.fromisoformat(a.end) if a.end else None

    D = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    dates = D["date"].to_list()
    close = [float(x) for x in np.round(D["close"].to_numpy(), 4)]
    last_date = dates[-1]

    # last session of each calendar month in the stored history
    month_last = {}
    for i, d in enumerate(dates):
        month_last[(d.year, d.month)] = i
    keys = sorted(month_last)

    per = [i for i, d in enumerate(dates) if (start is None or d >= start) and (end is None or d <= end)]
    rets = {m: [] for m in range(1, 13)}
    used = []
    for j, k in enumerate(keys):
        i = month_last[k]
        d = dates[i]
        if (start is not None and d < start) or (end is not None and d > end):
            continue  # a month is counted when its last session lies in the period
        # month must have ended in the stored history (a session dated after the month's end)
        if i == len(dates) - 1:
            continue
        if j == 0:
            continue  # first stored month: no previous month-end close
        prev = keys[j - 1]
        py, pm = (k[0], k[1] - 1) if k[1] > 1 else (k[0] - 1, 12)
        if prev != (py, pm):
            continue
        r = (close[i] / close[month_last[prev]] - 1) * 100
        rets[k[1]].append(r)
        used.append((k, r))

    figs, alt = {}, {}
    for m in range(1, 13):
        v = rets[m]
        if v:
            figs[f"{NAMES[m-1]}_mean_pct"] = float(np.mean(v))
            figs[f"{NAMES[m-1]}_median_pct"] = float(np.median(v))
            figs[f"{NAMES[m-1]}_n_years"] = len(v)
            down = sum(1 for x in v if np.round(x, 6) < 0)
            alt[f"{NAMES[m-1]}_down_k"] = down
            alt[f"{NAMES[m-1]}_down_pct"] = 100.0 * down / len(v)
            alt[f"{NAMES[m-1]}_n_years"] = len(v)
    have = [m for m in range(1, 13) if rets[m]]
    if have:
        worst = min(have, key=lambda m: np.mean(rets[m]))
        figs["worst_month_number"] = worst
        figs["worst_month_mean_pct"] = float(np.mean(rets[worst]))
        figs["worst_month_median_pct"] = float(np.median(rets[worst]))
        figs["worst_month_n_years"] = len(rets[worst])
        wd = max(have, key=lambda m: alt[f"{NAMES[m-1]}_down_pct"])
        alt["most_often_down_month_number"] = wd
        alt["most_often_down_month_pct"] = alt[f"{NAMES[wd-1]}_down_pct"]
    out = {
        "what": f"{SYM}: for each calendar month, the mean (and median) close-to-close monthly percent return "
                "(last close of the month vs last close of the previous month) over all years; worst = lowest mean.",
        "period": [str(dates[per[0]]), str(dates[per[-1]])] if per else [None, None],
        "sessions_in_period": len(per),
        "sessions_meeting_conditions": len(used),
        "figures": figs,
        "alternatives": {"rank months by how often they were down (share of years with a negative return)": {"figures": alt}},
        "conventions": [
            "Monthly return = (close of the month's last session / close of the previous month's last session - 1) * 100 "
            "(period_close of the month vs the previous month); daily closes rounded to 4 decimals.",
            "sessions_meeting_conditions counts the month returns used (one per month), not sessions.",
            "A month counts when its last session lies in the period; the previous month-end close may lie before it.",
            "The first stored month (March 1999, partial) has no previous month-end close and is left out; the "
            "current month is left out until it has ended in the stored history.",
            "Down = return < 0 after rounding to 6 decimals.",
        ],
    }
    out["what"] += f" Worst month: {NAMES[figs['worst_month_number'] - 1] if have else 'none'}."
    print(json.dumps(out))


if __name__ == "__main__":
    main()
