"""SPY daily: after a close-to-close decline of more than 2%, the 5-trading-day forward return (close to close),
percentiles p10/p25/p50/p75/p90 and n, separately for down days in 1993-2009 and in 2010-2025."""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

DAILY = "/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet"
DEFAULT_START = None            # whole stored history from its first session
DEFAULT_END = "2025-12-31"      # the intent's second period ends with 2025
GROUPS = [("1993-2009", dt.date(1993, 1, 1), dt.date(2009, 12, 31)), ("2010-2025", dt.date(2010, 1, 1), dt.date(2025, 12, 31))]
PCTS = [10, 25, 50, 75, 90]


def r6(x):
    return float(np.round(x, 6))


def stats(vals):
    if not vals:
        return {"n": 0, **{f"p{p}": None for p in PCTS}, "mean": None}
    a = np.array(vals)
    out = {"n": len(vals)}
    for p in PCTS:
        out[f"p{p}"] = float(np.percentile(a, p))
    out["mean"] = float(a.mean())
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else (dt.date.fromisoformat(DEFAULT_START) if DEFAULT_START else None)
    end = dt.date.fromisoformat(a.end) if a.end else (dt.date.fromisoformat(DEFAULT_END) if DEFAULT_END else None)

    d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    dates = d["date"].to_list()
    close = np.round(d["close"].to_numpy().astype(float), 4)
    N = len(dates)
    idx = [i for i in range(N) if (start is None or dates[i] >= start) and (end is None or dates[i] <= end)]

    selected, no_value = [], []
    fwd = {}
    for i in idx:
        if i == 0:
            continue
        ch = (close[i] / close[i - 1] - 1.0) * 100.0
        if r6(ch) < r6(-2.0):  # strictly more than 2%
            selected.append(i)
            if i + 5 < N:
                fwd[i] = (close[i + 5] / close[i] - 1.0) * 100.0
            else:
                no_value.append(str(dates[i]))

    figures, alt = {}, {}
    for name, g0, g1 in GROUPS:
        vals = [fwd[i] for i in selected if i in fwd and g0 <= dates[i] <= g1]
        sel_g = [i for i in selected if g0 <= dates[i] <= g1]
        st = stats(vals)
        for key, v in st.items():
            figures[f"{name} {key}"] = v
        figures[f"{name} down days selected"] = len(sel_g)
        # "at least 2%" reading for comparison
        vals2 = []
        for i in idx:
            if i == 0 or not (g0 <= dates[i] <= g1) or i + 5 >= N:
                continue
            if r6((close[i] / close[i - 1] - 1.0) * 100.0) <= r6(-2.0):
                vals2.append((close[i + 5] / close[i] - 1.0) * 100.0)
        alt.setdefault("decline of 2% or more (inclusive)", {"figures": {}})
        for key, v in stats(vals2).items():
            alt["decline of 2% or more (inclusive)"]["figures"][f"{name} {key}"] = v

    allv = [fwd[i] for i in selected if i in fwd]
    for key, v in stats(allv).items():
        figures[f"whole period {key}"] = v

    print(json.dumps({
        "what": "SPY daily: down days with close more than 2% below the previous close; percent return from that close to the close 5 trading days later; p10/p25/p50/p75/p90 and n for down days in 1993-2009 and in 2010-2025 (each intersected with the period studied).",
        "period": [str(dates[idx[0]]), str(dates[idx[-1]])] if idx else [None, None],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": len(selected),
        "figures": figures,
        "alternatives": alt,
        "conventions": [
            "prices rounded to 4 decimals on load; comparisons on values rounded to 6 decimals",
            "down day: (close/previous close - 1)*100 < -2, strict ('more than 2%')",
            "forward return: (close of session i+5 / close of session i - 1)*100; the forward close may lie after the period",
            "overlapping cases kept; a case belongs to the group of its down day's date",
            "percentiles by numpy.percentile linear interpolation",
            "a down day with no session 5 sessions later is counted apart (no value)",
            "default period: first stored session (1993-01-29) to 2025-12-31",
        ],
        "no_value": no_value,
    }))


if __name__ == "__main__":
    main()
