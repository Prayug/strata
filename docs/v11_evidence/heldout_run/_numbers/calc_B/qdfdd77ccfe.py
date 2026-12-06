"""Reference: SPY power hour (15:00 to 16:00 New York). How often the session's close is above the price at 15:00,
and the typical percentage move over that hour, over the sessions that have one-minute bars."""
import argparse
import datetime as dt
import json
import os

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
DAILY = f"{DATA}/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet"
MIN_DIR = f"{DATA}/alpaca/SPY/underlying/trade/1m/v1/data"

# NYSE early closes (13:00) from 2016 on; checked against the minute files, where exactly these sessions end at 12:59.
EARLY = {dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03", "2019-11-29",
    "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03",
    "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24",
]}
FROM_T = 15 * 60  # 15:00


def r6(x):
    return float(np.round(x, 6))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()

    d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    years = sorted(int(f[:4]) for f in os.listdir(MIN_DIR) if f.endswith(".parquet") and f[:4].isdigit())
    first_min_year = years[0]
    # default period: the one-minute history (first stored minute year) to the last session
    start = dt.date.fromisoformat(a.start) if a.start else None
    end = dt.date.fromisoformat(a.end) if a.end else None
    per = d
    if start:
        per = per.filter(pl.col("date") >= start)
    else:
        per = per.filter(pl.col("date") >= dt.date(first_min_year, 1, 1))
    if end:
        per = per.filter(pl.col("date") <= end)
    dates = per["date"].to_list()
    closes = dict(zip(dates, np.round(per["close"].to_numpy(), 4).tolist()))

    y0, y1 = dates[0].year, dates[-1].year
    frames = [pl.read_parquet(f"{MIN_DIR}/{y}.parquet") for y in years if y0 <= y <= y1]
    m = pl.concat(frames) if frames else None
    price15 = {}
    whole = set()
    if m is not None:
        m = (m.drop_nulls(["open", "high", "low", "close"])
             .with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
             .with_columns(pl.col("ny").dt.date().alias("d"),
                           (pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("m"))
             .with_columns(pl.col("d").map_elements(lambda x: 780 if x in EARLY else 960, return_dtype=pl.Int32).alias("C"))
             .filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C")))
             .sort("ts"))
        g = m.group_by("d").agg(
            pl.col("m").min().alias("first"), pl.col("m").max().alias("last"), pl.col("C").first().alias("C"),
            pl.col("close").filter(pl.col("m") < FROM_T).last().alias("p15"),
        )
        for row in g.iter_rows(named=True):
            if row["first"] <= 585 and row["last"] + 1 >= row["C"] - 15:
                whole.add(row["d"])
                # 15:00 must lie inside the session (it does not on an early close)
                if FROM_T <= row["C"] and row["p15"] is not None:
                    price15[row["d"]] = float(np.round(row["p15"], 4))

    up = down = flat = 0
    changes = []
    no_value = 0
    for day in dates:
        if day not in price15:
            no_value += 1
            continue
        p0, p1 = price15[day], closes[day]
        a_, b_ = r6(p1), r6(p0)
        if a_ > b_:
            up += 1
        elif a_ < b_:
            down += 1
        else:
            flat += 1
        changes.append((p1 / p0 - 1) * 100)
    n = up + down + flat
    ch = np.array(changes)
    out = {
        "what": "SPY: share of sessions whose close (16:00) is above the price at 15:00 (close of the 14:59 bar), and the mean and median percent change from 15:00 to the close, over sessions with whole one-minute bars",
        "period": [dates[0].isoformat(), dates[-1].isoformat()],
        "sessions_in_period": len(dates),
        "sessions_meeting_conditions": up,
        "figures": {
            "sessions_with_value": n,
            "sessions_up": up,
            "sessions_down": down,
            "sessions_flat": flat,
            "percent_up": round(100 * up / n, 4) if n else None,
            "mean_change_pct": round(float(ch.mean()), 6) if n else None,
            "median_change_pct": round(float(np.median(ch)), 6) if n else None,
            "std_change_pct": round(float(ch.std(ddof=1)), 6) if n > 1 else None,
            "mean_abs_change_pct": round(float(np.abs(ch).mean()), 6) if n else None,
            "sessions_no_value": no_value,
            "whole_minute_sessions": sum(1 for x in dates if x in whole),
        },
        "alternatives": {},
        "conventions": [
            "price at 15:00 = close of the last one-minute bar starting before 15:00 (the 14:59 bar); the end of the hour is the daily record's close",
            "prices rounded to 4 decimals on load, compared at 6 decimals; 'higher' is strictly above, a tie counted as flat (not up)",
            "only whole minute sessions (first bar by 09:45, last bar ending within 15 minutes of the close); others have no value",
            "early-close sessions (13:00) have no value: 15:00 lies outside the session",
            "default period: from the first stored minute-bar year (2016) to the last stored session; sessions without minute bars are counted as no value",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
