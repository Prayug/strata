"""SPY: number of runs of five or more consecutive lower closes (each run counted once), from 1993 to the latest
stored session by default.

A session is "lower" when its daily close is below the previous session's daily close (closes rounded to 4 decimals
on load, compared on values rounded to 6 decimals, strict <). The run length on a session is counted over the whole
stored history (the previous close of the period's first session, and earlier lower closes, are used). A run is
counted on the session where it reaches length five; that session must lie in the period.
"""
import argparse
import json
from datetime import date

import numpy as np
import polars as pl

DAILY = "/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default=None)
    ap.add_argument("--end", default=None)
    a = ap.parse_args()
    start = date.fromisoformat(a.start) if a.start else date(1993, 1, 1)
    end = date.fromisoformat(a.end) if a.end else None

    d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    dates = d["date"].to_list()
    close = np.round(d["close"].to_numpy().astype(float), 4)
    n = len(close)

    lower = np.zeros(n, dtype=bool)  # first session: unknown -> not lower (stops a streak)
    lower[1:] = np.round(close[1:], 6) < np.round(close[:-1], 6)
    streak = np.zeros(n, dtype=int)
    for i in range(n):
        streak[i] = (streak[i - 1] + 1 if i > 0 else 1) if lower[i] else 0

    in_p = np.array([(dt >= start) and (end is None or dt <= end) for dt in dates])
    idx = np.nonzero(in_p)[0]

    reach5 = [i for i in idx if streak[i] == 5]
    days_ge5 = [i for i in idx if streak[i] >= 5]
    # runs of exactly five: reached 5 on session i and session i+1 exists and is not lower
    exactly5 = [i for i in reach5 if i + 1 < n and not lower[i + 1]]
    ongoing = [i for i in reach5 if i + 1 >= n]

    # longest run among those reaching five in the period
    lengths = []
    for i in reach5:
        j = i
        while j + 1 < n and lower[j + 1]:
            j += 1
        lengths.append(int(streak[j]))

    out = {
        "what": "Number of runs of five or more consecutive SPY daily closes each below the previous session's close, each run counted once (on the session it reaches five).",
        "period": [str(dates[idx[0]]), str(dates[idx[-1]])] if len(idx) else [None, None],
        "sessions_in_period": int(len(idx)),
        "sessions_meeting_conditions": len(reach5),
        "figures": {
            "runs_of_5_or_more_lower_closes": len(reach5),
            "longest_such_run_sessions": max(lengths) if lengths else None,
        },
        "alternatives": {
            "every session on which the run stood at five or more": {"figures": {"sessions_with_run_at_5_or_more": len(days_ge5)}},
            "only runs of exactly five lower closes": {"figures": {"runs_of_exactly_5": len(exactly5), "run_reaching_5_still_open_at_end_of_data": len(ongoing)}},
        },
        "conventions": [
            "Daily record closes, rounded to 4 decimals on load; lower = close < previous session's close, compared at 6 decimals (an equal close breaks the run).",
            "The first stored session (1993-01-29) has no previous close and counts as not lower.",
            "Run length is counted over the whole stored history: a run is counted when the session on which it reaches five lies in the period, even if it began before the period.",
            "Default period: 1993-01-01 (data begin 1993-01-29) to the latest stored session.",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
