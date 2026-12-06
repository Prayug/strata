"""SPY: distribution of the New York clock time at which the regular-session low of the day is made.

Reads only the price files. Conventions of PLAN_CALCULATION.md sections 1-5 are followed:
- one-minute bars (ts = bar start, UTC) belong to the session of their New York date; only bars with
  570 <= m < C(d) are used (C = 960, 780 on an early close);
- a session has minute bars only if it is a "whole minute session": first bar m <= 585 and last bar m + 1 >= C - 15;
- prices rounded to 4 decimals on load; comparisons on values rounded to 6 decimals;
- observations of the open-to-close window: every bar (its low) plus the session's daily close as one more observation
  at minute C - 1 (a bar at that minute has its low lowered to the close if the close is lower);
- time of the low = minute of the FIRST observation whose low equals the lowest low;
- buckets: floor((t - 570) / bucket) from 09:30 New York.
"""
import argparse
import datetime as dt
import glob
import json

import numpy as np
import polars as pl

DAILY = "/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet"
MINUTE_GLOB = "/Users/prayugsigdel/Coding/strata/data/market/datasets/alpaca/SPY/underlying/trade/1m/v1/data/*.parquet"

# NYSE 13:00 early closes, 2016 onward (checked against the stored bars: these are exactly the sessions whose bars stop at 12:59).
EARLY = {dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03", "2019-11-29",
    "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03",
    "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24",
    "2015-11-27", "2015-12-24", "2014-07-03", "2014-11-28", "2014-12-24",
]}


def hhmm(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(2016, 1, 1)  # the intent: the one-minute history, 2016 to now
    end = dt.date.fromisoformat(a.end) if a.end else None

    d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    d = d.with_columns(pl.col("close").map_batches(lambda s: pl.Series(np.round(s.to_numpy(), 4))))
    d = d.filter(pl.col("date") >= start)
    if end:
        d = d.filter(pl.col("date") <= end)
    sessions = d["date"].to_list()
    close_of = dict(zip(d["date"].to_list(), d["close"].to_list()))

    m = pl.concat([pl.read_parquet(f, columns=["ts", "open", "high", "low", "close"]) for f in sorted(glob.glob(MINUTE_GLOB))])
    m = m.drop_nulls(["open", "high", "low", "close"])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(ny.dt.date().alias("d"), (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
    m = m.filter(pl.col("d").is_in(sessions))
    m = m.with_columns(pl.col("d").map_elements(lambda x: 780 if x in EARLY else 960, return_dtype=pl.Int32).alias("C"))
    m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort(["d", "m"])

    values = {}
    for (day,), g in m.group_by(["d"], maintain_order=True):
        mins = g["m"].to_numpy()
        C = int(g["C"][0])
        if not (mins[0] <= 585 and mins[-1] + 1 >= C - 15):
            continue  # not a whole minute session
        lows = np.round(g["low"].to_numpy(), 4)
        cl = close_of[day]
        last = C - 1
        if mins[-1] == last:
            lows[-1] = min(lows[-1], cl)
        else:
            mins = np.append(mins, last)
            lows = np.append(lows, cl)
        r = np.round(lows, 6)
        idx = int(np.flatnonzero(r == r.min())[0])
        values[day] = int(mins[idx])

    in_period = len(sessions)
    vals = [values[s] for s in sessions if s in values]
    n = len(vals)
    no_value = in_period - n

    def buckets(width):
        out = {}
        for k in range((960 - 570 + width - 1) // width):
            lo = 570 + k * width
            hi = min(lo + width, 960)
            c = sum(1 for t in vals if lo <= t < hi)
            out[f"{hhmm(lo)}-{hhmm(hi)} NY ({hhmm(lo - 60)}-{hhmm(hi - 60)} CT)"] = (c, round(100 * c / n, 4) if n else None)
        return out

    b30 = buckets(30)
    b60 = buckets(60)
    figures = {"sessions with a time of low (n)": n, "sessions without minute bars (no value)": no_value}
    for k, (c, p) in b30.items():
        figures[f"count {k}"] = c
        figures[f"percent {k}"] = p
    if n:
        med = float(np.median(vals))
        figures["median minute of low (NY minute of day)"] = med
        figures["mean minute of low (NY minute of day)"] = round(float(np.mean(vals)), 4)
        figures["low in first 30 minutes, percent"] = b30[list(b30)[0]][1]
        figures["low in last 30 minutes of a 16:00 session (15:30-16:00 NY), percent"] = b30[list(b30)[-1]][1]
    alt60 = {}
    for k, (c, p) in b60.items():
        alt60[f"count {k}"] = c
        alt60[f"percent {k}"] = p
    out = {
        "what": "SPY, over sessions with whole one-minute bars: distribution of the New York clock time of the first minute at which the regular-session low (incl. the closing price) is made, in 30-minute buckets from 09:30 (Central = New York minus one hour).",
        "period": [str(sessions[0]) if sessions else None, str(sessions[-1]) if sessions else None],
        "sessions_in_period": in_period,
        "sessions_meeting_conditions": in_period,
        "figures": figures,
        "alternatives": {"hourly buckets": {"figures": alt60}},
        "conventions": [
            "No condition: every session of the period is selected; sessions that are not whole minute sessions (all before 2016-01-04, 2019-08-12 whose bars stop at 15:31) have no value and are counted apart.",
            "Bars kept: 09:30 <= bar start < close (16:00, 13:00 on early closes); whole minute session: first bar by 09:45 and last bar ending at or after close - 15 minutes.",
            "Observations: each bar's low (rounded to 4 dp) plus the daily close at minute close - 1; time = first minute whose low equals the lowest (compared at 6 dp); a low made only by the closing print is timed at 15:59 (12:59 on early closes).",
            "Times are bar START minutes in New York time; Central time labels are New York minus one hour.",
            "Default period starts 2016-01-01 (the one-minute history), as the intent says.",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
