"""Reference: QQQ, on Fridays, how often the close is above the previous session's close (all daily history)."""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "QQQ"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    d = pl.read_parquet(f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet").filter(pl.col("close").is_not_null()).sort("date")
    dates = d["date"].to_list()
    close = np.round(d["close"].to_numpy().astype(float), 4)
    start = dt.date.fromisoformat(a.start) if a.start else None
    end = dt.date.fromisoformat(a.end) if a.end else None
    idx = [i for i, x in enumerate(dates) if (start is None or x >= start) and (end is None or x <= end)]

    k = n = unk = 0
    bk = bn = 0
    fridays = 0
    for i in idx:
        if i == 0:
            if dates[i].isoweekday() == 5:
                fridays += 1
                unk += 1
            continue
        up = np.round(close[i], 6) > np.round(close[i - 1], 6)
        bn += 1
        bk += int(up)
        if dates[i].isoweekday() == 5:
            fridays += 1
            n += 1
            k += int(up)
    figs = {"fridays_up": k, "fridays_evaluable": n, "percent_fridays_up": round(100 * k / n, 6) if n else None,
            "fridays_no_previous_close": unk,
            "baseline_all_days_up": bk, "baseline_all_days_n": bn, "baseline_percent_up": round(100 * bk / bn, 6) if bn else None}
    out = {
        "what": "QQQ: share of Friday sessions whose close is above the previous session's close (strictly), over all stored daily history; baseline over all sessions.",
        "period": [str(dates[idx[0]]) if idx else None, str(dates[idx[-1]]) if idx else None],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": fridays,
        "figures": figs,
        "alternatives": {},
        "conventions": [
            "reading from if_asked: Fridays only, close up = close > previous session's close (an unchanged close is not up)",
            "previous session may lie before the period's start; the very first stored session has no previous close and is left out",
            "daily record closes rounded to 4 decimals, compared at 6 decimals; Friday holidays have no session",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
