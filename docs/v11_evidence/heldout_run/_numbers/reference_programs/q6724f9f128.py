"""Reference: QQQ days closing at least 2% below the previous close; median (and mean) close-to-close % change to T+5."""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "QQQ"


def load_daily(sym):
    d = pl.read_parquet(f"{DATA}/yahoo/{sym}/underlying/trade/1d/v1/data/daily.parquet")
    d = d.filter(pl.col("close").is_not_null()).sort("date")
    return d.with_columns([pl.Series(c, np.round(d[c].to_numpy().astype(float), 4)) for c in ("open", "high", "low", "close")])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    D = load_daily(SYM)
    dates = D["date"].to_list()
    c = D["close"].to_numpy()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(1999, 1, 1)
    end = dt.date.fromisoformat(a.end) if a.end else dates[-1]
    idx = [i for i, d in enumerate(dates) if start <= d <= end]
    signal, fwd, no_fwd, unknown = [], [], 0, 0
    for i in idx:
        if i == 0:
            unknown += 1
            continue
        ch = (c[i] / c[i - 1] - 1) * 100
        if np.round(ch, 6) <= -2:
            signal.append(dates[i])
            if i + 5 < len(c):
                fwd.append((c[i + 5] / c[i] - 1) * 100)
            else:
                no_fwd += 1
    v = np.array(fwd)
    n = len(v)
    out = {
        "what": "QQQ daily closes: days whose close is at least 2% below the previous close (close-to-close change <= -2%); the % change from that close to the close 5 sessions later (median, mean), and the counts.",
        "period": [str(dates[idx[0]]), str(dates[idx[-1]])],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": len(signal),
        "figures": {
            "down_days": len(signal),
            "cases_with_t_plus_5": n,
            "cases_without_t_plus_5_yet": no_fwd,
            "median_t_plus_5_pct": float(np.median(v)) if n else None,
            "mean_t_plus_5_pct": float(v.mean()) if n else None,
            "share_positive_t_plus_5": float((np.round(v, 6) > 0).mean()) if n else None,
        },
        "alternatives": {
            "showing the mean next to the median": {"figures": {"mean_t_plus_5_pct": float(v.mean()) if n else None,
                                                                "median_t_plus_5_pct": float(np.median(v)) if n else None,
                                                                "n": n}},
        },
        "conventions": [
            "daily record closes rounded to 4 decimals; the -2% test made on the change rounded to 6 decimals, inclusive (at least 2%)",
            "T+5 = the close of the 5th trading session after the down day (session i+5 of the daily record); overlapping cases kept",
            "the period selects the down days; the T+5 close may lie after the period's end",
            "QQQ history starts 1999-03-10; the first stored session has no previous close and is not evaluable",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
