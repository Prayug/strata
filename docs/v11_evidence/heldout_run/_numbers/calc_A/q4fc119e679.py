"""Reference: SPY, after three consecutive down closes (each close below the prior close), the percent change from the
third down day's close to the close 5 sessions later: mean, median and how often higher. Reads only the stored price files."""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "SPY"
H = 5


def r6(x):
    return float(np.round(x, 6))


def stats(vals):
    a = np.array(vals, dtype=float)
    n = len(a)
    if n == 0:
        return {"n": 0, "mean_pct": None, "median_pct": None, "higher": 0, "lower": 0, "unchanged": 0, "percent_higher": None}
    hi = int(sum(r6(v) > 0 for v in vals))
    lo = int(sum(r6(v) < 0 for v in vals))
    return {"n": n, "mean_pct": round(float(a.mean()), 6), "median_pct": round(float(np.median(a)), 6),
            "higher": hi, "lower": lo, "unchanged": n - hi - lo, "percent_higher": round(100 * hi / n, 4)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    D = pl.read_parquet(f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet")
    D = D.filter(pl.col("close").is_not_null()).sort("date")
    dates = D["date"].to_list()
    close = [float(np.round(x, 4)) for x in D["close"].to_list()]
    N = len(dates)
    down = [None] + [r6(close[i]) < r6(close[i - 1]) for i in range(1, N)]
    streak = []
    for i in range(N):
        s = 0
        j = i
        while j >= 0 and down[j]:
            s += 1
            j -= 1
        streak.append(s)
    start = dt.date.fromisoformat(a.start) if a.start else dates[0]
    end = dt.date.fromisoformat(a.end) if a.end else dates[-1]
    idx = [i for i in range(N) if start <= dates[i] <= end]
    sel, vals, novalue = [], [], 0
    exact_end, exact_start = [], []  # alternatives
    base = []
    for i in idx:
        fwd = (close[i + H] / close[i] - 1) * 100 if i + H < N else None
        if fwd is not None:
            base.append(fwd)
        if streak[i] >= 3:
            sel.append(i)
            if fwd is None:
                novalue += 1
            else:
                vals.append(fwd)
                if streak[i] == 3:
                    exact_start.append(fwd)
                    # streak that ends at exactly three: the next session is not a down close
                    if i + 1 < N and not down[i + 1]:
                        exact_end.append(fwd)
    f = stats(vals)
    print(json.dumps({
        "what": "SPY sessions that are at least the third consecutive close below the prior close (every such day counted, overlapping); percent change from that close to the close 5 sessions later: mean, median, and share higher.",
        "period": [str(dates[idx[0]]), str(dates[idx[-1]])] if idx else [None, None],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": len(sel),
        "figures": {
            "occurrences_with_5day_value": f["n"],
            "mean_5day_change_pct": f["mean_pct"],
            "median_5day_change_pct": f["median_pct"],
            "times_higher": f["higher"],
            "times_lower": f["lower"],
            "times_unchanged": f["unchanged"],
            "percent_higher": f["percent_higher"],
            "occurrences_without_5day_value": novalue,
            "baseline_all_sessions_mean_5day_change_pct": round(float(np.mean(base)), 6) if base else None,
            "baseline_all_sessions_percent_higher": round(100 * sum(r6(v) > 0 for v in base) / len(base), 4) if base else None,
            "baseline_n": len(base),
        },
        "alternatives": {
            "only the third day of a streak (streak exactly 3 at that day; later days of longer streaks not counted)": {"figures": stats(exact_start)},
            "only streaks of exactly three down closes (the fourth session is not a down close)": {"figures": stats(exact_end)},
        },
        "conventions": [
            "down day = daily close strictly below the previous session's close, prices rounded to 4 decimals, compared at 6",
            "a week = 5 trading sessions; change measured from the third (or later) down day's close to the close of session i+5",
            "every session with a down streak of 3 or more counts (overlapping occurrences), per the author's if_asked",
            "session i+5 may lie after the period's end (values reach outside the period); occurrences with no i+5 session are counted apart",
            "'higher' = 5-day change > 0 after rounding to 6 decimals",
        ],
    }))


if __name__ == "__main__":
    main()
