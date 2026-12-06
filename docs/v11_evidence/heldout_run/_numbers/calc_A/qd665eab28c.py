"""QQQ: distribution of the New York clock time at which the regular session's low is made (one-minute bars, 2016 on),
in half-hour buckets from 09:30 to 16:00, and the bucket that holds the low most often."""
import argparse
import datetime as dt
import json
import os

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "QQQ"
# NYSE early closes (13:00 New York) in the span of the stored one-minute bars
EARLY = {dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03", "2019-11-29",
    "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03",
    "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24"]}


def r6(x):
    return np.round(x, 6)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2016-01-01")
    ap.add_argument("--end", default=None)
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start)
    end = dt.date.fromisoformat(a.end) if a.end else dt.date(9999, 12, 31)

    d = pl.read_parquet(f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet")
    d = d.filter(pl.col("close").is_not_null()).sort("date")
    d = d.filter((pl.col("date") >= start) & (pl.col("date") <= end))
    dates = d["date"].to_list()
    closes = dict(zip(dates, np.round(d["close"].to_numpy(), 4)))

    folder = f"{DATA}/alpaca/{SYM}/underlying/trade/1m/v1/data"
    years = sorted({x.year for x in dates})
    frames = [pl.read_parquet(f"{folder}/{y}.parquet") for y in years if os.path.exists(f"{folder}/{y}.parquet")]
    by_day = {}
    if frames:
        m = pl.concat(frames).drop_nulls(["open", "high", "low", "close"])
        ny = pl.col("ts").dt.convert_time_zone("America/New_York")
        m = m.with_columns(ny.dt.date().alias("d"),
                           (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
        m = m.filter((pl.col("d") >= start) & (pl.col("d") <= end)).sort("ts")
        for (day,), g in m.group_by(["d"], maintain_order=True):
            by_day[day] = (g["m"].to_numpy(), np.round(g["low"].to_numpy(), 4))

    edges = list(range(570, 960, 30))
    counts = [0] * len(edges)
    counts_bars = [0] * len(edges)
    n = 0
    no_minute = 0
    close_only = 0
    values = []
    for day in dates:
        C = 780 if day in EARLY else 960
        if day not in by_day:
            no_minute += 1
            continue
        mins, lows = by_day[day]
        keep = (mins >= 570) & (mins < C)
        mins, lows = mins[keep], lows[keep]
        if len(mins) == 0 or not (mins[0] <= 585 and mins[-1] + 1 >= C - 15):
            no_minute += 1
            continue
        # observations: the bars, and the session's close at the last minute C-1
        obs_m = list(mins)
        obs_l = list(lows)
        cl = closes[day]
        if obs_m[-1] == C - 1:
            obs_l[-1] = min(obs_l[-1], cl)
        else:
            obs_m.append(C - 1)
            obs_l.append(cl)
        lo = min(r6(x) for x in obs_l)
        t = next(mm for mm, x in zip(obs_m, obs_l) if r6(x) == lo)
        lo_b = min(r6(x) for x in lows)
        tb = next(mm for mm, x in zip(mins, lows) if r6(x) == lo_b)
        if t == C - 1 and r6(cl) < lo_b:
            close_only += 1
        n += 1
        counts[(t - 570) // 30] += 1
        counts_bars[(int(tb) - 570) // 30] += 1
        values.append((day.isoformat(), int(t)))

    def lab(e):
        return f"{e // 60:02d}:{e % 60:02d}-{(e + 30) // 60:02d}:{(e + 30) % 60:02d}"

    def figs(cs):
        f = {"n": sum(cs)}
        for e, c in zip(edges, cs):
            f[f"count {lab(e)}"] = c
            f[f"percent {lab(e)}"] = round(100 * c / sum(cs), 4) if sum(cs) else None
        top = int(np.argmax(cs))
        f["most common bucket start (minute of day)"] = edges[top]
        f["most common bucket percent"] = round(100 * cs[top] / sum(cs), 4) if sum(cs) else None
        return f

    out = {
        "what": "QQQ regular sessions with whole one-minute bars: the New York clock time of the session's low "
                "(first minute reaching the lowest observation, the closing price counted at the last minute), "
                "counted in half-hour buckets 09:30-16:00, and the bucket with the most lows.",
        "period": [dates[0].isoformat(), dates[-1].isoformat()] if dates else [None, None],
        "sessions_in_period": len(dates),
        "sessions_meeting_conditions": n,
        "figures": figs(counts),
        "alternatives": {
            "low taken from the one-minute bars only (closing price not added as an observation)": {"figures": figs(counts_bars)},
        },
        "conventions": [
            "only whole minute sessions (first bar by 09:45, last bar ending within 15 minutes of the close) count; "
            f"{no_minute} sessions of the period had none (all before 2016 or missing)",
            "bars with 09:30 <= start < close (16:00, 13:00 on early closes) only; bar time = bar start, New York time",
            "prices rounded to 4 decimals, compared at 6 decimals; ties go to the earliest minute",
            "the daily close is an observation at the session's last minute (15:59 or 12:59); "
            f"on {close_only} sessions the close alone was below every bar low, so the low is timed at the last minute",
            "half-hour buckets [start, start+30) by bar start minute",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
