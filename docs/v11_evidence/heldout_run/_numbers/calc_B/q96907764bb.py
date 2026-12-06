"""SPY, every session as a start: how often the close 21 sessions later is more than 3% above the start close.
Alternatives: 5 and 10 sessions later."""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

DAILY = "/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet"


def freq(dates, closes, in_period, k_ahead):
    n = 0
    k = 0
    for i in in_period:
        j = i + k_ahead
        if j >= len(closes):
            continue
        chg = (closes[j] / closes[i] - 1) * 100
        n += 1
        if np.round(chg, 6) > np.round(3.0, 6):
            k += 1
    return k, n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    D = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    dates = D["date"].to_list()
    closes = [float(np.round(x, 4)) for x in D["close"].to_list()]
    start = dt.date.fromisoformat(a.start) if a.start else dates[0]
    end = dt.date.fromisoformat(a.end) if a.end else dates[-1]
    idx = [i for i, d in enumerate(dates) if start <= d <= end]
    k, n = freq(dates, closes, idx, 21)
    alts = {}
    for h, name in ((5, "one week (5 sessions)"), (10, "two weeks (10 sessions)")):
        kk, nn = freq(dates, closes, idx, h)
        alts[name] = {"figures": {"days_above_3pct": kk, "days": nn, "percent": 100 * kk / nn if nn else None}}
    out = {
        "what": "SPY: share of start sessions whose close 21 sessions later is more than 3% above the start session's close",
        "period": [str(dates[idx[0]]), str(dates[idx[-1]])] if idx else [None, None],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": n,
        "figures": {"days_above_3pct": k, "days_with_21_session_outcome": n, "percent": 100 * k / n if n else None,
                    "one_in_x": n / k if k else None},
        "alternatives": alts,
        "conventions": [
            "daily record close (Yahoo, unadjusted as stored), rounded to 4 decimals; change compared at 6 decimals",
            "'more than 3%' = strictly greater than 3.0%",
            "21 trading sessions ahead in the daily record; start sessions within the period, the outcome close may lie after it; starts with no session 21 ahead are left out",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
