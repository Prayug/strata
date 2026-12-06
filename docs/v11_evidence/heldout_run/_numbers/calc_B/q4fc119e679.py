"""Reference: SPY, after three consecutive closes each below the prior close, the percent change over the next 5
sessions from the third down day's close: the mean and how often it was higher.

Every session i of the period whose close and the two before it are each below their prior close is counted (a
longer streak counts on every day from its third on). Outcome: (close[i+5] / close[i] - 1) * 100; the later close may
lie after the period's end; sessions with no session i+5 in the store have no value and are counted apart.
Daily record closes rounded to 4 decimals, compared at 6 decimals.
"""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

SYM = "SPY"
DAILY = f"/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet"
H = 5


def stats(v):
    v = np.asarray(v, dtype=float)
    n = len(v)
    if n == 0:
        return {"n": 0}
    r = np.round(v, 6)
    return {"n": n, "mean_pct": float(v.mean()), "median_pct": float(np.median(v)),
            "higher": int((r > 0).sum()), "lower": int((r < 0).sum()), "unchanged": int((r == 0).sum()),
            "percent_higher": float(100.0 * (r > 0).sum() / n)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    dates = d["date"].to_list()
    c = np.round(d["close"].to_numpy(), 4)
    N = len(c)
    down = np.zeros(N, dtype=bool)
    down[1:] = np.round(c[1:], 6) < np.round(c[:-1], 6)
    s = dt.date.fromisoformat(a.start) if a.start else None
    e = dt.date.fromisoformat(a.end) if a.end else None
    idx = [i for i in range(N) if (s is None or dates[i] >= s) and (e is None or dates[i] <= e)]
    sig, exact, first = [], [], []
    no_value = 0
    for i in idx:
        if not (i >= 3 and down[i] and down[i - 1] and down[i - 2]):
            continue
        if i + H >= N:
            no_value += 1
            continue
        r = (c[i + H] / c[i] - 1) * 100
        sig.append((i, r))
        if not down[i - 3]:
            first.append(r)
            if i + 1 < N and not down[i + 1]:
                exact.append(r)
    # the first session has no prior close (down[0] is False), so three downs need i >= 3
    vals = [r for _, r in sig]
    st = stats(vals)
    res = {
        "what": f"{SYM}: on every session closing below the prior close for the third (or later) session in a row, the percent change from that close to the close 5 sessions later: mean, median, and share higher.",
        "period": [str(dates[idx[0]]), str(dates[idx[-1]])] if idx else [None, None],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": len(sig) + no_value,
        "figures": {
            "occurrences_with_value_n": st["n"],
            "mean_5_session_change_pct": st.get("mean_pct"),
            "median_5_session_change_pct": st.get("median_pct"),
            "times_higher": st.get("higher"),
            "percent_higher": st.get("percent_higher"),
            "times_lower": st.get("lower"),
            "times_unchanged": st.get("unchanged"),
            "occurrences_without_5_later_sessions": no_value,
        },
        "alternatives": {
            "only streaks of exactly three down days (the 4th session not down; the day before the streak not down)": {"figures": stats(exact)},
            "each streak counted once, on its third down day": {"figures": stats(first)},
        },
        "conventions": [
            "down day: daily close strictly below the previous session's close (closes rounded to 4 decimals, compared at 6)",
            "overlapping: every session that is the 3rd or later down close in a row is counted",
            "a week = 5 sessions; the close 5 sessions later may lie after the period's end; occurrences with no such session are counted apart",
            "higher = change > 0 after rounding to 6 decimals",
        ],
    }
    print(json.dumps(res))


if __name__ == "__main__":
    main()
