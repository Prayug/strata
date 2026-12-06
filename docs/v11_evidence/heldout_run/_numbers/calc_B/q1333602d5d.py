"""Reference: QQQ, regular sessions from 2018 on. The price at 10:15 Mountain time (12:15 New York) compared with the
session's open. Group 'below': price at 12:15 < open; share that close < open. Group 'above': price at 12:15 > open;
share that close > open. Counts per group.

Conventions (PLAN_CALCULATION.md sections 1 to 5): prices rounded to 4 decimals when loaded; comparisons on values
rounded to 6 decimals; the open is the first one-minute bar's open on a whole minute session; the close is the daily
record's close; the price at 12:15 is the close of the last bar starting before 12:15 (the bar 12:14-12:15); only whole
minute sessions have minute values, others are not evaluable.
"""
import argparse
import datetime as dt
import json
import os
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
DAILY = f"{DATA}/yahoo/QQQ/underlying/trade/1d/v1/data/daily.parquet"
MIN_DIR = f"{DATA}/alpaca/QQQ/underlying/trade/1m/v1/data"

# NYSE early closes (13:00) 2016-2026; checked against the minute files (the last bar of each of these is 12:59).
EARLY = {dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03", "2019-11-29",
    "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03",
    "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24"]}

NY = ZoneInfo("America/New_York")
DEN = ZoneInfo("America/Denver")


def close_min(d):
    return 780 if d in EARLY else 960


def target_minute(d):
    """10:15 Denver wall clock on New York date d, as a New York minute of day."""
    t = dt.datetime(d.year, d.month, d.day, 10, 15, tzinfo=DEN).astimezone(NY)
    return t.hour * 60 + t.minute


def r6(x):
    return float(np.round(x, 6))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2018-01-01")
    ap.add_argument("--end", default=None)
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start)
    end = dt.date.fromisoformat(a.end) if a.end else None

    d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    d = d.filter(pl.col("date") >= start)
    if end:
        d = d.filter(pl.col("date") <= end)
    dates = d["date"].to_list()
    dclose = np.round(d["close"].to_numpy(), 4)

    years = range(dates[0].year, dates[-1].year + 1)
    m = pl.concat([pl.read_parquet(f"{MIN_DIR}/{y}.parquet") for y in years
                   if os.path.exists(f"{MIN_DIR}/{y}.parquet")])
    m = m.drop_nulls(["open", "high", "low", "close"])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(ny.dt.date().alias("d"),
                       (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
    m = m.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")])
    m = m.filter(pl.col("d").is_in(dates)).sort("ts")
    byday = {k[0]: g for k, g in m.group_by(["d"])}

    in_period = len(dates)
    whole = 0
    below = {"n": 0, "k": 0, "hits": []}
    above = {"n": 0, "k": 0, "hits": []}
    equal_at_1215 = 0
    not_evaluable = 0
    for i, day in enumerate(dates):
        g = byday.get(day)
        C = close_min(day)
        if g is None:
            not_evaluable += 1
            continue
        g = g.filter((pl.col("m") >= 570) & (pl.col("m") < C)).sort("m")
        if g.height == 0 or not (g["m"][0] <= 585 and g["m"][-1] + 1 >= C - 15):
            not_evaluable += 1
            continue
        whole += 1
        T = target_minute(day)
        if T < 570 or T > C:
            not_evaluable += 1
            continue
        op = float(np.round(g["open"][0], 4))
        if T == 570:
            p = op
        elif T == C:
            p = float(dclose[i])
        else:
            prior = g.filter(pl.col("m") < T)
            if prior.height == 0:
                not_evaluable += 1
                continue
            p = float(prior["close"][-1])
        c = float(dclose[i])
        if r6(p) < r6(op):
            below["n"] += 1
            if r6(c) < r6(op):
                below["k"] += 1
        elif r6(p) > r6(op):
            above["n"] += 1
            if r6(c) > r6(op):
                above["k"] += 1
        else:
            equal_at_1215 += 1

    def pct(k, n):
        return 100.0 * k / n if n else None

    out = {
        "what": "QQQ: among sessions where the price at 10:15 Mountain (12:15 New York) is below the open, the share "
                "closing below the open; among those where it is above the open, the share closing above the open.",
        "period": [str(dates[0]), str(dates[-1])],
        "sessions_in_period": in_period,
        "sessions_meeting_conditions": below["n"] + above["n"],
        "figures": {
            "below_at_1215_n": below["n"],
            "below_at_1215_close_below_open_k": below["k"],
            "below_at_1215_close_below_open_percent": pct(below["k"], below["n"]),
            "above_at_1215_n": above["n"],
            "above_at_1215_close_above_open_k": above["k"],
            "above_at_1215_close_above_open_percent": pct(above["k"], above["n"]),
            "equal_to_open_at_1215": equal_at_1215,
            "whole_minute_sessions": whole,
            "not_evaluable_sessions": not_evaluable,
        },
        "alternatives": {},
        "conventions": [
            "'my time' read as Mountain (Denver) per the author's if_asked: 10:15 MT = 12:15 New York",
            "price at 12:15 = close of the last 1-minute bar starting before 12:15 (bar 12:14)",
            "open = first 1-minute bar's open (whole minute session); close = daily record close",
            "prices rounded to 4 decimals, compared at 6 decimals; strict < and > (ties at 12:15 in neither group; "
            "a close equal to the open counts as a miss)",
            "only whole minute sessions evaluated; sessions without one-minute bars are not evaluable",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
