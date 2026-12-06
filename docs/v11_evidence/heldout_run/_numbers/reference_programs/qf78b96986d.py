"""IWM: clock time (New York) of the low of the regular session, distribution over whole minute sessions.

Reads only the IWM daily record and the IWM one-minute bars. Conventions of PLAN_CALCULATION.md sections 1-5:
prices rounded to 4 decimals on load; a bar belongs to the session of its New York date with minute of day m and is
used when 570 <= m < C(d) (C = 960, 780 on an early close); whole minute session = first bar m <= 585 and last bar
m + 1 >= C - 15; the observations of the open-to-close window are the bars plus the session's daily close as one
more observation at minute C - 1; the time of the low is the minute of the FIRST observation whose low equals the
lowest low (compared after rounding to 6 decimals). Buckets of 30 minutes from 09:30.
"""
import argparse
import datetime as dt
import glob
import json

import numpy as np
import polars as pl

DAILY = "/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/IWM/underlying/trade/1d/v1/data/daily.parquet"
MINUTE_GLOB = "/Users/prayugsigdel/Coding/strata/data/market/datasets/alpaca/IWM/underlying/trade/1m/v1/data/*.parquet"

# NYSE early closes (13:00) 2016-2026
EARLY = {dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03",
    "2019-11-29", "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03",
    "2023-11-24", "2024-07-03", "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24",
    "2026-11-27", "2026-12-24"]}


def close_minute(d):
    return 780 if d in EARLY else 960


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(2016, 1, 1)
    end = dt.date.fromisoformat(a.end) if a.end else None

    daily = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    daily = daily.with_columns(pl.col("close").round(4))
    closes = dict(zip(daily["date"].to_list(), np.round(daily["close"].to_numpy(), 4).tolist()))
    sessions = [d for d in daily["date"].to_list() if d >= start and (end is None or d <= end)]

    m = pl.concat([pl.read_parquet(f) for f in sorted(glob.glob(MINUTE_GLOB))])
    m = m.drop_nulls(["open", "high", "low", "close"])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(ny.dt.date().alias("d"),
                       (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
    m = m.filter((pl.col("d") >= sessions[0]) & (pl.col("d") <= sessions[-1])).sort("ts")
    groups = {}
    for (d,), g in m.group_by(["d"]):
        groups[d] = g.sort("m")

    values = {}
    no_value = 0
    for d in sessions:
        C = close_minute(d)
        g = groups.get(d)
        if g is None:
            no_value += 1
            continue
        g = g.filter((pl.col("m") >= 570) & (pl.col("m") < C))
        if g.height == 0:
            no_value += 1
            continue
        mins = g["m"].to_numpy()
        if not (mins[0] <= 585 and mins[-1] + 1 >= C - 15):
            no_value += 1
            continue
        lows = np.round(g["low"].to_numpy(), 4)
        cl = closes[d]
        mins = list(mins)
        lows = list(lows)
        if mins[-1] == C - 1:
            lows[-1] = min(lows[-1], cl)
        else:
            mins.append(C - 1)
            lows.append(cl)
        r = np.round(np.array(lows, dtype=float), 6)
        lo = r.min()
        idx = int(np.nonzero(r == lo)[0][0])
        values[d] = int(mins[idx])

    n = len(values)
    edges = list(range(570, 960, 30)) + [960]
    buckets = {}
    for b0, b1 in zip(edges[:-1], edges[1:]):
        lab = f"{b0 // 60:02d}:{b0 % 60:02d}-{b1 // 60:02d}:{b1 % 60:02d}"
        c = sum(1 for t in values.values() if b0 <= t < b1)
        buckets[lab] = c
    figures = {"sessions with a time of the low (whole minute sessions)": n}
    for lab, c in buckets.items():
        figures[f"count {lab}"] = c
        figures[f"percent {lab}"] = round(100 * c / n, 4) if n else None
    # most common single minute
    from collections import Counter
    cnt = Counter(values.values())
    if cnt:
        best_t, best_c = max(cnt.items(), key=lambda kv: (kv[1], -kv[0]))
        figures["most common minute (minute of day)"] = best_t
        figures["most common minute count"] = best_c
    first_hour = sum(1 for t in values.values() if t < 630)
    last_hour_clock = sum(1 for t in values.values() if 900 <= t < 960)
    last_hour_sess = sum(1 for d, t in values.items() if t >= close_minute(d) - 60)
    figures["percent in first hour 09:30-10:30"] = round(100 * first_hour / n, 4) if n else None
    figures["percent in last 60 minutes of the session"] = round(100 * last_hour_sess / n, 4) if n else None

    b15 = {}
    for b0 in range(570, 960, 15):
        b15[f"{b0 // 60:02d}:{b0 % 60:02d}"] = sum(1 for t in values.values() if b0 <= t < b0 + 15)
    b60 = {}
    for b0 in range(570, 960, 60):
        b60[f"{b0 // 60:02d}:{b0 % 60:02d}"] = sum(1 for t in values.values() if b0 <= t < min(b0 + 60, 960))

    out = {
        "what": "IWM, regular session: distribution of the New York clock time of the first minute that holds the session's low (bars plus the daily close), whole minute sessions, 30-minute buckets from 09:30",
        "period": [sessions[0].isoformat(), sessions[-1].isoformat()],
        "sessions_in_period": len(sessions),
        "sessions_meeting_conditions": n,
        "figures": figures,
        "alternatives": {
            "15-minute buckets (counts)": {"figures": b15},
            "60-minute buckets (counts; the last is 15:30-16:00)": {"figures": b60},
            "last hour by clock 15:00-16:00 (early closes never in it)": {"figures": {
                "percent in 15:00-16:00": round(100 * last_hour_clock / n, 4) if n else None,
                "count in 15:00-16:00": last_hour_clock}},
        },
        "conventions": [
            "prices rounded to 4 decimals on load; lows compared after rounding to 6",
            "bars used with 570 <= m < C(d); C = 780 on NYSE early closes (hard-coded list), else 960",
            "whole minute sessions only (first bar <= 09:45, last bar ends >= C - 15); others counted apart",
            f"sessions without a value (no whole minute bars): {no_value}",
            "the daily close is an extra observation at minute C - 1; time = first observation at the lowest low",
            "default period starts 2016-01-01 (first one-minute bars 2016-01-04)",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
