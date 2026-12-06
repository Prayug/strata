"""IWM, all stored daily history: after sessions that closed 3% or more below the previous close, the next session's
close-to-close move: mean, median and how often it was up."""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"


def r6(x):
    return np.round(x, 6)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default=None)
    ap.add_argument("--end", default=None)
    a = ap.parse_args()
    d = pl.read_parquet(f"{DATA}/yahoo/IWM/underlying/trade/1d/v1/data/daily.parquet")
    d = d.filter(pl.col("close").is_not_null()).sort("date")
    d = d.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")])
    d = d.with_columns(pl.col("close").shift(1).alias("prev_close"), pl.col("close").shift(-1).alias("next_close"),
                       pl.col("open").shift(-1).alias("next_open"), pl.col("high").shift(-1).alias("next_high"),
                       pl.col("low").shift(-1).alias("next_low"))
    per = d
    if a.start:
        per = per.filter(pl.col("date") >= dt.date.fromisoformat(a.start))
    if a.end:
        per = per.filter(pl.col("date") <= dt.date.fromisoformat(a.end))
    rows = per.to_dicts()
    sel, no_next, unknown = [], 0, 0
    for r in rows:
        if r["prev_close"] is None:
            unknown += 1
            continue
        ch = (r["close"] / r["prev_close"] - 1) * 100
        if r6(ch) <= -3:
            if r["next_close"] is None:
                no_next += 1
                continue
            sel.append(r)
    nxt = np.array([(r["next_close"] / r["close"] - 1) * 100 for r in sel])
    n = len(nxt)
    up = int(np.sum(r6(nxt) > 0))
    down = int(np.sum(r6(nxt) < 0))
    flat = n - up - down
    gap = np.array([(r["next_open"] / r["close"] - 1) * 100 for r in sel if r["next_open"] is not None])
    rng = np.array([(r["next_high"] / r["next_low"] - 1) * 100 for r in sel
                    if r["next_high"] is not None and r["next_low"] is not None])
    out = {
        "what": "IWM sessions with a close-to-close change of -3% or worse; the next session's close vs that session's close (percent): mean, median and share up.",
        "period": [str(rows[0]["date"]), str(rows[-1]["date"])] if rows else [None, None],
        "sessions_in_period": len(rows),
        "sessions_meeting_conditions": n,
        "figures": {
            "down_3pct_days_with_next_day": n,
            "next_day_up": up, "next_day_down": down, "next_day_unchanged": flat,
            "percent_next_day_up": round(100 * up / n, 4) if n else None,
            "mean_next_day_change_pct": round(float(nxt.mean()), 6) if n else None,
            "median_next_day_change_pct": round(float(np.median(nxt)), 6) if n else None,
            "std_next_day_change_pct": round(float(nxt.std(ddof=1)), 6) if n > 1 else None,
            "down_3pct_days_without_next_session": no_next,
        },
        "alternatives": {
            "next day's opening gap and intraday range": {"figures": {
                "n": int(len(gap)),
                "mean_next_open_gap_pct": round(float(gap.mean()), 6) if len(gap) else None,
                "median_next_open_gap_pct": round(float(np.median(gap)), 6) if len(gap) else None,
                "percent_next_open_gap_up": round(100 * float(np.sum(r6(gap) > 0)) / len(gap), 4) if len(gap) else None,
                "mean_next_high_low_range_pct": round(float(rng.mean()), 6) if len(rng) else None,
            }}},
        "conventions": [
            "daily closes (yahoo, rounded to 4 decimals); change = (close / previous close - 1) * 100",
            "'down 3%+' selected when the change <= -3 after rounding to 6 decimals",
            "next day = next stored session; its close-to-close change; 'up' is > 0 after rounding to 6 decimals",
            "the period applies to the down days; the next session may lie after the period's end",
            "default period: the whole stored history",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
