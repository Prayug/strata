"""Reference: QQQ sessions whose close is 5% or more below the close five sessions earlier; how often a close within the
next 10 sessions is at or above that earlier close (the close just before the drop)."""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "QQQ"


def r6(x):
    return np.round(x, 6)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    d = pl.read_parquet(f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet").filter(pl.col("close").is_not_null()).sort("date")
    dates = d["date"].to_list()
    close = np.round(d["close"].to_numpy().astype(float), 4)
    N = len(dates)
    start = dt.date.fromisoformat(a.start) if a.start else None
    end = dt.date.fromisoformat(a.end) if a.end else None
    idx = [i for i in range(N) if (start is None or dates[i] >= start) and (end is None or dates[i] <= end)]

    sel, hits, misses, unknown, days_to = [], [], [], [], []
    for i in idx:
        if i < 5:
            continue  # no close five sessions earlier: condition unknown
        chg = (close[i] / close[i - 5] - 1) * 100
        if not r6(chg) <= r6(-5.0):
            continue
        sel.append(i)
        ref = close[i - 5]
        hit = None
        for k in range(1, 11):
            if i + k < N and r6(close[i + k]) >= r6(ref):
                hit = k
                break
        if hit is not None:
            hits.append(i)
            days_to.append(hit)
        elif i + 10 < N:
            misses.append(i)
        else:
            unknown.append(i)
    # first day of each episode (previous session not itself meeting the condition), for reference
    selset = set(sel)
    first = [i for i in sel if (i - 1) not in selset]
    fh = [i for i in first if i in set(hits)]
    fm = [i for i in first if i in set(misses)]

    k, n = len(hits), len(hits) + len(misses)
    out = {
        "what": "QQQ sessions closing at least 5% below the close 5 sessions earlier: share on which some close within the next 10 sessions is at or above that earlier close.",
        "period": [str(dates[idx[0]]), str(dates[idx[-1]])] if idx else [None, None],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": len(sel),
        "figures": {
            "drop_days": len(sel),
            "recovered_within_10_count": k,
            "n_with_known_outcome": n,
            "recovered_within_10_percent": (100.0 * k / n) if n else None,
            "not_recovered_count": len(misses),
            "outcome_unknown_too_recent": len(unknown),
            "median_sessions_to_recover_when_recovered": float(np.median(days_to)) if days_to else None,
        },
        "alternatives": {
            "first day of each run of qualifying days only (non-overlapping episodes)": {"figures": {
                "episodes": len(first), "recovered_count": len(fh), "n": len(fh) + len(fm),
                "recovered_percent": (100.0 * len(fh) / (len(fh) + len(fm))) if (len(fh) + len(fm)) else None}},
        },
        "conventions": [
            "daily closes rounded to 4 decimals, compared at 6 decimals",
            "drop: (close / close 5 sessions earlier - 1) * 100 <= -5; every qualifying session counts (overlapping)",
            "recovered: any of the next 10 sessions' closes >= the close 5 sessions before the drop day",
            "drop days with fewer than 10 later sessions and no recovery yet are unknown and left out of the percentage",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
