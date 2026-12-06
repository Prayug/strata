"""Reference: SPY, day after three or more consecutive lower closes: next day's close-to-close return
(mean, median, % positive, n), against the same four figures over all sessions."""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

DAILY = "/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet"


def stats(r):
    r = np.asarray(r, dtype=float)
    n = len(r)
    if n == 0:
        return {"n": 0, "mean_pct": None, "median_pct": None, "pct_positive": None}
    pos = int((np.round(r, 6) > 0).sum())
    return {"n": n, "mean_pct": float(np.mean(r)), "median_pct": float(np.median(r)),
            "positive": pos, "pct_positive": 100.0 * pos / n}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    dates = d["date"].to_list()
    c = np.round(d["close"].to_numpy().astype(float), 4)
    n = len(c)
    # down[i]: close[i] < close[i-1] (compared at 6 decimals)
    down = np.zeros(n, dtype=bool)
    down[1:] = np.round(c[1:], 6) < np.round(c[:-1], 6)
    streak = np.zeros(n, dtype=int)
    for i in range(n):
        streak[i] = streak[i - 1] + 1 if down[i] and i > 0 else 0
    nxt = np.full(n, np.nan)
    nxt[:-1] = (c[1:] / c[:-1] - 1.0) * 100.0

    start = dt.date.fromisoformat(a.start) if a.start else None
    end = dt.date.fromisoformat(a.end) if a.end else None
    idx = [i for i in range(n) if (start is None or dates[i] >= start) and (end is None or dates[i] <= end)]
    sel = [i for i in idx if streak[i] >= 3]
    sel_v = [nxt[i] for i in sel if not np.isnan(nxt[i])]
    once = [i for i in idx if streak[i] == 3]
    once_v = [nxt[i] for i in once if not np.isnan(nxt[i])]
    all_v = [nxt[i] for i in idx if not np.isnan(nxt[i])]

    s_sel, s_all, s_once = stats(sel_v), stats(all_v), stats(once_v)
    figures = {f"after_3plus_down_{k}": v for k, v in s_sel.items()}
    figures.update({f"all_days_{k}": v for k, v in s_all.items()})
    out = {
        "what": "SPY: for each session that ends a run of 3 or more consecutive lower closes (streak >= 3, so the 4th, 5th... down day also counts), the next session's close-to-close return in percent: mean, median, % positive, n; and the same over every session of the period that has a next close (control).",
        "period": [str(dates[idx[0]]), str(dates[idx[-1]])] if idx else [None, None],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": len(sel),
        "figures": figures,
        "alternatives": {
            "each streak counted once, on the session it reaches exactly 3 lower closes": {
                "figures": {f"after_streak_reaches_3_{k}": v for k, v in s_once.items()}},
        },
        "conventions": [
            "daily record closes rounded to 4 decimals; 'lower close' = close < previous close compared at 6 decimals (an equal close breaks the streak)",
            "the condition is judged on the signal session (in the period); the return runs from its close to the next session's close, which may lie after the period's end; a signal on the last stored session has no next close and is left out of n",
            "the streak may look back before the period's first session",
            "control group: every session of the period with a next close (next-day return, same alignment as the condition group), the convention's baseline",
            "positive = return > 0 after rounding to 6 decimals",
        ],
        "no_value_selected": len(sel) - len(sel_v),
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
