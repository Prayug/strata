"""Reference: QQQ, regular session, one-minute data from 2016 on: at what New York clock time is the day's low made?
Distribution by half-hour bucket (09:30-10:00, ..., 15:30-16:00) and the bucket with the low most often."""
import argparse
import datetime as dt
import glob
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
DAILY = f"{DATA}/yahoo/QQQ/underlying/trade/1d/v1/data/daily.parquet"
MINUTES = f"{DATA}/alpaca/QQQ/underlying/trade/1m/v1/data"

# NYSE 13:00 early closes 2016-2026 (checked against the stored bars: on exactly these dates the bars stop at 12:59).
EARLY = {dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03",
    "2019-11-29", "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03",
    "2023-11-24", "2024-07-03", "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24",
    "2026-11-27", "2026-12-24"]}
BUCKET = 30


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(2016, 1, 1)  # the intent: from 2016 on
    end = dt.date.fromisoformat(a.end) if a.end else None

    d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    d = d.filter(pl.col("date") >= start)
    if end:
        d = d.filter(pl.col("date") <= end)
    sessions = d["date"].to_list()
    dclose = dict(zip(sessions, np.round(d["close"].to_numpy(), 4)))

    years = sorted({s.year for s in sessions})
    files = [f for y in years for f in glob.glob(f"{MINUTES}/{y}.parquet")]
    m = pl.concat([pl.read_parquet(f) for f in files]) if files else None
    by = {}
    if m is not None:
        m = (m.drop_nulls(["open", "high", "low", "close"])
             .with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
             .with_columns(pl.col("ny").dt.date().alias("d"),
                           (pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("m"))
             .sort("ts"))
        for (day,), g in m.group_by(["d"]):
            by[day] = g

    values = {}  # session -> minute of day of the low
    whole = 0
    changed_by_close = 0
    for s in sessions:
        g = by.get(s)
        if g is None:
            continue
        C = 780 if s in EARLY else 960
        g = g.filter((pl.col("m") >= 570) & (pl.col("m") < C)).sort("m")
        if g.height == 0:
            continue
        mins = g["m"].to_numpy()
        if not (mins[0] <= 585 and mins[-1] + 1 >= C - 15):
            continue
        whole += 1
        lows = np.round(g["low"].to_numpy(), 4)
        mins = list(mins)
        lows = list(lows)
        close = dclose[s]
        # the session's close is one more observation at minute C-1 (merged into the bar at that minute if present)
        if mins[-1] == C - 1:
            lows[-1] = min(lows[-1], close)
        else:
            mins.append(C - 1)
            lows.append(close)
        r = np.round(np.array(lows, dtype=float), 6)
        lo = r.min()
        t = int(mins[int(np.nonzero(r == lo)[0][0])])
        values[s] = t
        # how often the daily close (rather than a bar) decided the time
        rb = np.round(np.round(g["low"].to_numpy(), 4), 6)
        tb = int(g["m"].to_numpy()[int(np.argmin(rb))])
        if tb != t:
            changed_by_close += 1

    n = len(values)
    nb = (960 - 570) // BUCKET
    counts = [0] * nb
    for t in values.values():
        counts[(t - 570) // BUCKET] += 1

    def lab(x):
        return f"{x // 60:02d}:{x % 60:02d}"

    figures = {"n sessions with a low time": n}
    for k in range(nb):
        s0, s1 = 570 + k * BUCKET, 570 + (k + 1) * BUCKET
        figures[f"count {lab(s0)}-{lab(s1)}"] = counts[k]
        figures[f"percent {lab(s0)}-{lab(s1)}"] = round(100 * counts[k] / n, 4) if n else None
    best = max(range(nb), key=lambda k: counts[k]) if n else None
    if best is not None:
        figures["most common bucket start (minutes after 09:30)"] = best * BUCKET
        figures["most common bucket percent"] = round(100 * counts[best] / n, 4)
    first_hour = sum(1 for t in values.values() if t < 630)
    last_hour = sum(1 for t in values.values() if 900 <= t)
    figures["count first hour 09:30-10:30"] = first_hour
    figures["percent first hour 09:30-10:30"] = round(100 * first_hour / n, 4) if n else None
    figures["count last hour 15:00-16:00"] = last_hour
    figures["percent last hour 15:00-16:00"] = round(100 * last_hour / n, 4) if n else None
    figures["median minute of day of the low"] = float(np.median(list(values.values()))) if n else None

    out = {
        "what": "QQQ regular sessions with whole one-minute data: the New York minute at which the session's low is first made, "
                "counted by half-hour bucket from 09:30 to 16:00, with the most common bucket "
                f"(most common: {lab(570 + best * BUCKET) if best is not None else None}).",
        "period": [str(sessions[0]) if sessions else None, str(sessions[-1]) if sessions else None],
        "sessions_in_period": len(sessions),
        "sessions_meeting_conditions": n,
        "figures": figures,
        "alternatives": {},
        "conventions": [
            "Default period: sessions of the daily record from 2016-01-01 (the intent) to the last stored session.",
            "Only bars with 09:30 <= bar start < close (16:00, 13:00 on early-close days) are used; only whole minute sessions count.",
            f"Whole minute sessions in period: {whole}.",
            "Prices rounded to 4 decimals; equality on 6 decimals.",
            "Time of the low: the first observation (bar start minute) whose low equals the lowest; the daily record's close is "
            "an extra observation at the session's last minute (PLAN_CALCULATION section 2).",
            f"Sessions where that close observation changed the time versus bars alone: {changed_by_close}.",
            "Buckets: floor((t - 570) / 30); a bucket holds start <= t < end.",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
