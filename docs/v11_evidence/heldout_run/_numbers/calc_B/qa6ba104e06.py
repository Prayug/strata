"""Reference: SPY sessions on which the VIX closes above 30; SPY's percent change from that session's close to the
close 10 SPY sessions later: share higher, mean, worst (min). Daily data only."""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

SPY = "/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet"
VIX = "/Users/prayugsigdel/Coding/strata/data/market/datasets/cboe/VIX/underlying/index/1d/v1/data/daily.parquet"
H = 10
THRESH = 30.0


def r6(x):
    return np.round(x, 6)


def stats(vals):
    v = np.array(vals, dtype=float)
    n = len(v)
    if n == 0:
        return {"n": 0}
    rv = r6(v)
    return {
        "n": n,
        "higher_count": int((rv > 0).sum()),
        "higher_percent": 100.0 * int((rv > 0).sum()) / n,
        "lower_count": int((rv < 0).sum()),
        "unchanged_count": int((rv == 0).sum()),
        "mean_change_percent": float(v.mean()),
        "median_change_percent": float(np.median(v)),
        "worst_change_percent": float(v.min()),
        "best_change_percent": float(v.max()),
        "std_change_percent": float(v.std(ddof=1)) if n > 1 else None,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()

    spy = pl.read_parquet(SPY).select("date", "close").filter(pl.col("close").is_not_null()).sort("date")
    vix = pl.read_parquet(VIX).select("date", pl.col("close").alias("vix"))
    d = spy.join(vix, on="date", how="left").sort("date")
    dates = d["date"].to_list()
    close = np.round(d["close"].to_numpy().astype(float), 4)
    vixc = d["vix"].to_list()
    vixv = [None if x is None or (isinstance(x, float) and np.isnan(x)) else float(np.round(x, 4)) for x in vixc]
    N = len(dates)

    def cond(i):  # True / False / None
        x = vixv[i]
        if x is None:
            return None
        return bool(r6(x) > r6(THRESH))

    start = dt.date.fromisoformat(a.start) if a.start else None
    end = dt.date.fromisoformat(a.end) if a.end else None
    idx = [i for i in range(N) if (start is None or dates[i] >= start) and (end is None or dates[i] <= end)]

    selected, unknown = [], []
    for i in idx:
        c = cond(i)
        if c is True:
            selected.append(i)
        elif c is None:
            unknown.append(i)

    def outcome(i):
        j = i + H
        if j >= N:
            return None
        return (close[j] / close[i] - 1.0) * 100.0

    vals, no_val, worst = [], [], None
    for i in selected:
        o = outcome(i)
        if o is None:
            no_val.append(i)
        else:
            vals.append(o)
            if worst is None or o < worst[1]:
                worst = (i, o)

    # alternative: first session of each run of VIX closes above 30 (previous SPY session's VIX close not above 30)
    firsts = [i for i in selected if i == 0 or cond(i - 1) is not True]
    fvals = [outcome(i) for i in firsts if outcome(i) is not None]

    s = stats(vals)
    out = {
        "what": "Over SPY's daily sessions in the period on which the VIX daily close (same date) is above 30, the percent change from that session's SPY close to SPY's close 10 sessions later: count, share higher, mean, median, worst.",
        "period": [str(dates[idx[0]]), str(dates[idx[-1]])] if idx else [None, None],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": len(selected),
        "figures": {
            "sessions_vix_close_above_30": len(selected),
            "sessions_with_10_day_outcome": s.get("n", 0),
            "sessions_without_10_day_outcome_yet": len(no_val),
            "sessions_with_no_vix_row": len(unknown),
            **{k: v for k, v in s.items() if k != "n"},
            "worst_date": str(dates[worst[0]]) if worst else None,
            "worst_exit_date": str(dates[worst[0] + H]) if worst else None,
        },
        "alternatives": {
            "first day of each run of VIX closes above 30 only (run start = previous SPY session's VIX close not above 30)": {
                "figures": {"run_starts": len(firsts), **{("sessions_with_10_day_outcome" if k == "n" else k): v for k, v in stats(fvals).items()}}
            }
        },
        "conventions": [
            "Sessions are SPY daily-record dates; VIX close taken from the VIX row of the same date (VIX rows on SPY holidays ignored); no VIX row = unknown, left out.",
            "Prices rounded to 4 decimals on load; VIX > 30 compared after rounding to 6 decimals (strictly above 30).",
            "10 trading days later = the 10th following SPY session in the stored history (may lie beyond the period end); sessions without it are counted apart.",
            "Higher = change > 0 after rounding to 6 decimals; worst = minimum percent change.",
            "Default period: the whole stored SPY history (starts 1993-01-29).",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
