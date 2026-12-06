"""SPY, daily closes from 1993 (start of the stored history, 1993-01-29): the number of runs of five or more consecutive
sessions each closing below the previous close, each run counted once (on the session where it reaches five)."""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "SPY"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    D = pl.read_parquet(f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet")
    D = D.filter(pl.col("close").is_not_null()).sort("date").with_columns(pl.col("close").round(4))
    dates = D["date"].to_list()
    c = np.round(D["close"].to_numpy(), 6)
    N = len(c)
    down = [False] + [bool(c[j] < c[j - 1]) for j in range(1, N)]  # session 0: unknown, stops a streak
    streak = [0] * N
    for j in range(N):
        streak[j] = (streak[j - 1] + 1 if j > 0 else 1) if down[j] else 0
    start = dt.date.fromisoformat(a.start) if a.start else None
    end = dt.date.fromisoformat(a.end) if a.end else None
    idx = [i for i, d in enumerate(dates) if (start is None or d >= start) and (end is None or d <= end)]
    reach5 = [i for i in idx if streak[i] == 5]
    days_ge5 = [i for i in idx if streak[i] >= 5]
    # runs of exactly five: reached 5 in the period and the next session (if stored) is not a lower close
    exact5 = [i for i in reach5 if not (i + 1 < N and down[i + 1])]
    # longest run length for each counted run (followed to its end, even past the period)
    lengths = []
    for i in reach5:
        j = i
        while j + 1 < N and down[j + 1]:
            j += 1
        lengths.append(streak[j])
    out = {
        "what": "SPY: number of runs of 5 or more consecutive sessions each closing strictly below the previous "
                "session's close, each run counted once, on the session where it reaches 5 (that session in the period).",
        "period": [str(dates[idx[0]]), str(dates[idx[-1]])] if idx else [None, None],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": len(reach5),
        "figures": {"runs_of_5_or_more": len(reach5),
                    "longest_run": max(lengths) if lengths else None},
        "alternatives": {
            "count every session on which the run stood at 5 or more": {"figures": {"sessions_with_run_5_or_more": len(days_ge5)}},
            "count only runs of exactly five": {"figures": {"runs_of_exactly_5": len(exact5)}},
        },
        "conventions": [
            "closes rounded to 4 decimals on load; compared on values rounded to 6 decimals",
            "a lower close = strictly below the previous session's close; an unchanged close ends the run",
            "the run is counted at the session where it reaches five; the earlier sessions of the run may lie before the period start",
            "the first stored session has no previous close and cannot be a lower close",
        ],
        "dates_reaching_5": [str(dates[i]) for i in reach5],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
