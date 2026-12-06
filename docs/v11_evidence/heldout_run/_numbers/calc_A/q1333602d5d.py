"""QQQ: given the price at 12:15 New York time (10:15 Mountain) is below the session's open, how often does the
session close below the open; and the mirror (above at 12:15 -> close above the open). Default period 2018-01-01 to
the end of the stored history."""
import argparse
import datetime as dt
import json
import os

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
DAILY = f"{DATA}/yahoo/QQQ/underlying/trade/1d/v1/data/daily.parquet"
MINDIR = f"{DATA}/alpaca/QQQ/underlying/trade/1m/v1/data"
T = 12 * 60 + 15  # 12:15 New York = 10:15 Denver

# NYSE early closes (13:00) from 2016 on
EARLY = {dt.date.fromisoformat(s) for s in [
    "2016-11-25",
    "2017-07-03", "2017-11-24",
    "2018-07-03", "2018-11-23", "2018-12-24",
    "2019-07-03", "2019-11-29", "2019-12-24",
    "2020-11-27", "2020-12-24",
    "2021-11-26",
    "2022-11-25",
    "2023-07-03", "2023-11-24",
    "2024-07-03", "2024-11-29", "2024-12-24",
    "2025-07-03", "2025-11-28", "2025-12-24",
    "2026-11-27", "2026-12-24",
]}


def r6(x):
    return float(np.round(x, 6))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(2018, 1, 1)
    end = dt.date.fromisoformat(a.end) if a.end else None

    d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    d = d.with_columns(pl.Series("close", np.round(d["close"].to_numpy(), 4)))
    d = d.filter(pl.col("date") >= start)
    if end:
        d = d.filter(pl.col("date") <= end)
    dates = d["date"].to_list()
    if not dates:
        raise SystemExit("no sessions in period")
    closes = dict(zip(dates, d["close"].to_list()))

    frames = []
    for y in range(dates[0].year, dates[-1].year + 1):
        p = f"{MINDIR}/{y}.parquet"
        if os.path.exists(p):
            frames.append(pl.read_parquet(p))
    per = {}
    if frames:
        m = pl.concat(frames).drop_nulls(["open", "high", "low", "close"])
        m = m.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
        m = m.with_columns(
            pl.col("ny").dt.date().alias("d"),
            (pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("m"),
        )
        m = m.with_columns(
            pl.when(pl.col("d").is_in(list(EARLY))).then(780).otherwise(960).alias("C")
        ).filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C")) & pl.col("d").is_in(dates)).sort("ts")
        for (day,), g in m.group_by(["d"]):
            ms = g["m"].to_list()
            C = g["C"][0]
            if not (ms[0] <= 585 and ms[-1] + 1 >= C - 15):
                continue  # not a whole minute session
            before = g.filter(pl.col("m") < T)
            if before.height == 0:
                continue
            per[day] = (float(np.round(g["open"][0], 4)), float(np.round(before["close"][-1], 4)))

    below_n = below_k = above_n = above_k = equal = noval = 0
    for day in dates:
        if day not in per:
            noval += 1
            continue
        o, p = per[day]
        c = closes[day]
        if r6(p) < r6(o):
            below_n += 1
            below_k += r6(c) < r6(o)
        elif r6(p) > r6(o):
            above_n += 1
            above_k += r6(c) > r6(o)
        else:
            equal += 1

    pct = lambda k, n: round(100 * k / n, 4) if n else None
    out = {
        "what": "QQQ sessions: of those whose price at 12:15 New York (10:15 Mountain) is below the session's open, the share closing below the open; of those above the open at 12:15, the share closing above the open",
        "period": [str(dates[0]), str(dates[-1])],
        "sessions_in_period": len(dates),
        "sessions_meeting_conditions": below_n + above_n,
        "figures": {
            "below at 12:15: sessions": below_n,
            "below at 12:15: closed below open": below_k,
            "below at 12:15: percent closed below open": pct(below_k, below_n),
            "above at 12:15: sessions": above_n,
            "above at 12:15: closed above open": above_k,
            "above at 12:15: percent closed above open": pct(above_k, above_n),
            "equal to open at 12:15 (in neither group)": equal,
            "sessions without whole minute bars (no value)": noval,
        },
        "alternatives": {},
        "conventions": [
            "10:15 'my time' read as 10:15 Mountain = 12:15 New York, per the author",
            "price at 12:15 = close of the last one-minute bar starting before 12:15 (the 12:14 bar)",
            "open = first regular-session minute bar's open; close = daily record close",
            "only whole minute sessions (first bar by 09:45, last bar within 15 minutes of the close) have a price at 12:15",
            "prices rounded to 4 decimals, compared at 6; strict below/above; sessions exactly at the open at 12:15 are in neither group; a close equal to the open counts as neither below nor above",
            "default period starts 2018-01-01",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
