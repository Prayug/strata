"""IWM, every session's close as a start: (a) how often the lowest low of the next 15 sessions is at or below
close * 0.95, (b) how often the close 15 sessions later is at or below close * 0.95.

Reads only the IWM daily record and the IWM one-minute bars. Conventions of PLAN_CALCULATION.md sections 1-5:
prices rounded to 4 decimals on load; level = round(close * 0.95, 4); comparisons after rounding to 6 decimals;
"at least 5% below" = at or below the level (<=); a session's low is, on a whole minute session, the lowest bar low
(bars with 570 <= m < C(d)) together with the daily close, else the daily record's low; a start whose 15th following
session does not exist has no value and is left out (not evaluable).
"""
import argparse
import datetime as dt
import glob
import json

import numpy as np
import polars as pl

DAILY = "/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/IWM/underlying/trade/1d/v1/data/daily.parquet"
MINUTE_GLOB = "/Users/prayugsigdel/Coding/strata/data/market/datasets/alpaca/IWM/underlying/trade/1m/v1/data/*.parquet"
N = 15
PCT = 5.0

EARLY = {dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03",
    "2019-11-29", "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03",
    "2023-11-24", "2024-07-03", "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24",
    "2026-11-27", "2026-12-24"]}


def r6(x):
    return np.round(x, 6)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else None
    end = dt.date.fromisoformat(a.end) if a.end else None

    daily = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    dates = daily["date"].to_list()
    close = np.round(daily["close"].to_numpy().astype(float), 4)
    dlow = np.round(daily["low"].to_numpy().astype(float), 4)  # NaN if null

    # minute-based session lows on whole minute sessions
    m = pl.concat([pl.read_parquet(f) for f in sorted(glob.glob(MINUTE_GLOB))])
    m = m.drop_nulls(["open", "high", "low", "close"])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(ny.dt.date().alias("d"),
                       (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"),
                       pl.col("low").round(4).alias("low4"))
    m = m.with_columns(pl.when(pl.col("d").is_in(list(EARLY))).then(780).otherwise(960).alias("C"))
    m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C")))
    agg = m.group_by("d").agg(pl.col("m").min().alias("f"), pl.col("m").max().alias("l"),
                              pl.col("C").first().alias("C"), pl.col("low4").min().alias("mlow"))
    agg = agg.filter((pl.col("f") <= 585) & (pl.col("l") + 1 >= pl.col("C") - 15))
    mlow = dict(zip(agg["d"].to_list(), agg["mlow"].to_list()))

    low = dlow.copy()
    whole = 0
    for i, d in enumerate(dates):
        if d in mlow:
            low[i] = min(round(mlow[d], 4), close[i])
            whole += 1

    idx = [i for i, d in enumerate(dates) if (start is None or d >= start) and (end is None or d <= end)]
    n_all = len(dates)

    def run(use_low, closes_touch=False, step=1):
        k_touch = k_end = n = 0
        unknown = 0
        sel = idx[::step]
        for i in sel:
            if i + N >= n_all:
                unknown += 1
                continue
            level = np.round(close[i] * (1 - PCT / 100), 4)
            fut = (close if closes_touch else use_low)[i + 1:i + N + 1]
            if np.isnan(fut).any():
                unknown += 1
                continue
            n += 1
            if r6(fut.min()) <= r6(level):
                k_touch += 1
            if r6(close[i + N]) <= r6(level):
                k_end += 1
        return {
            "starts evaluated": n,
            "starts not evaluable (no 15th session or missing low)": unknown,
            "touched 5% below within 15 sessions (count)": k_touch,
            "touched 5% below within 15 sessions (percent)": round(100 * k_touch / n, 4) if n else None,
            "close 15 sessions later 5% or more below (count)": k_end,
            "close 15 sessions later 5% or more below (percent)": round(100 * k_end / n, 4) if n else None,
            "of touches, share still 5% below at day 15 (percent)": round(100 * k_end / k_touch, 4) if k_touch else None,
        }

    main_f = run(low)
    out = {
        "what": "IWM: over every session of the period as a start, the share whose lowest low of the next 15 sessions is at or below 95% of the start close, and the share whose close 15 sessions later is at or below it",
        "period": [dates[idx[0]].isoformat(), dates[idx[-1]].isoformat()] if idx else [None, None],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": main_f["starts evaluated"],
        "figures": main_f,
        "alternatives": {
            "daily record lows only (no minute bars)": {"figures": run(dlow)},
            "touch judged on daily closes instead of lows": {"figures": run(low, closes_touch=True)},
            "non-overlapping windows (every 15th session of the period as a start)": {"figures": run(low, step=N)},
        },
        "conventions": [
            "prices rounded to 4 decimals; level = round(close * 0.95, 4); compared after rounding to 6; at or below counts",
            "session low = lowest one-minute bar low with the daily close on whole minute sessions (2016 on), else the daily record's low",
            "early closes (13:00) from a hard-coded NYSE list; whole minute session = first bar <= 09:45, last bar ends >= C - 15",
            "the 15 following sessions may lie after the period's end; starts whose 15th following session is not stored are left out",
            "both figures share one denominator: the starts evaluated",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
