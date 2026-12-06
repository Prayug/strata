"""IWM: distribution of the New York clock time at which each regular session's low is made, half-hour buckets.

Default period: the whole one-minute history (2016-01-04 to the last stored session).
"""
import argparse
import datetime as dt
import glob
import json
from collections import Counter

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "IWM"
EARLY = [dt.date(2016, 11, 25), dt.date(2017, 7, 3), dt.date(2017, 11, 24), dt.date(2018, 7, 3), dt.date(2018, 11, 23),
         dt.date(2018, 12, 24), dt.date(2019, 7, 3), dt.date(2019, 11, 29), dt.date(2019, 12, 24), dt.date(2020, 11, 27),
         dt.date(2020, 12, 24), dt.date(2021, 11, 26), dt.date(2022, 11, 25), dt.date(2023, 7, 3), dt.date(2023, 11, 24),
         dt.date(2024, 7, 3), dt.date(2024, 11, 29), dt.date(2024, 12, 24), dt.date(2025, 7, 3), dt.date(2025, 11, 28),
         dt.date(2025, 12, 24), dt.date(2026, 11, 27), dt.date(2026, 12, 24)]


def hm(t):
    return f"{t // 60:02d}:{t % 60:02d}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else None
    end = dt.date.fromisoformat(a.end) if a.end else None

    D = pl.read_parquet(f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet")
    D = D.filter(pl.col("close").is_not_null()).sort("date").with_columns(pl.col("close").round(4))
    files = sorted(glob.glob(f"{DATA}/alpaca/{SYM}/underlying/trade/1m/v1/data/*.parquet"))
    files = [f for f in files if (start is None or int(f[-12:-8]) >= start.year) and (end is None or int(f[-12:-8]) <= end.year)]
    m = pl.concat([pl.read_parquet(f) for f in files]).drop_nulls(["open", "high", "low", "close"])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(ny.dt.date().alias("d"), (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
    m = m.with_columns(pl.col("low").round(4))
    m = m.with_columns(pl.when(pl.col("d").is_in(EARLY)).then(780).otherwise(960).alias("C"))
    m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C")))

    if start is None:
        start = m["d"].min()  # default: the whole one-minute history
    per = D.filter(pl.col("date") >= start)
    if end:
        per = per.filter(pl.col("date") <= end)

    g = m.group_by("d").agg(pl.col("m").min().alias("mn"), pl.col("m").max().alias("mx"), pl.col("C").first().alias("C"))
    g = g.filter((pl.col("mn") <= 585) & (pl.col("mx") + 1 >= pl.col("C") - 15))
    whole = set(g["d"].to_list())
    closes = dict(zip(per["date"].to_list(), per["close"].to_list()))
    cmap = dict(zip(g["d"].to_list(), g["C"].to_list()))

    mm = m.filter(pl.col("d").is_in(list(whole & set(closes)))).sort(["d", "m"])
    times = {}
    for (d,), grp in mm.group_by(["d"], maintain_order=True):
        ms = grp["m"].to_list()
        lows = np.round(np.array(grp["low"].to_list()), 6)
        C = cmap[d]
        cl = round(float(np.round(closes[d], 6)), 6)
        # the closing price is one more observation at minute C-1 (merged into a bar there if one exists)
        if ms[-1] == C - 1:
            lows[-1] = min(lows[-1], cl)
        else:
            ms.append(C - 1)
            lows = np.append(lows, cl)
        lo = lows.min()
        idx = int(np.nonzero(lows == lo)[0][0])
        times[d] = ms[idx]

    vals = [times[d] for d in sorted(times)]
    n = len(vals)
    buckets = Counter((t - 570) // 30 for t in vals)
    bfig = {}
    for b in range(13):
        s = 570 + 30 * b
        e = min(s + 30, 960)
        bfig[f"{hm(s)}-{hm(e)} count"] = buckets.get(b, 0)
        bfig[f"{hm(s)}-{hm(e)} percent"] = 100 * buckets.get(b, 0) / n if n else None
    mc = Counter(vals).most_common()
    top = max(c for _, c in mc) if mc else 0
    modal = min(t for t, c in mc if c == top) if mc else None
    first_hour = sum(1 for t in vals if t < 630)
    last_hour = sum(1 for t in vals if 900 <= t < 960)
    top_b = max(range(13), key=lambda b: (buckets.get(b, 0), -b)) if n else None

    figures = {"sessions_with_value": n}
    figures.update(bfig)
    figures["most_common_half_hour_start_minute_of_day"] = (570 + 30 * top_b) if n else None
    out = {
        "what": "IWM: for each whole-minute regular session, the New York minute at which the session low is first made (bars plus the closing price), counted in half-hour buckets from 09:30 to 16:00.",
        "period": [str(per["date"].min()), str(per["date"].max())],
        "sessions_in_period": per.height,
        "sessions_meeting_conditions": n,
        "figures": figures,
        "alternatives": {
            "single most common minute plus first/last hour shares": {"figures": {
                "most_common_minute_of_day": modal, "most_common_minute_count": top,
                "most_common_minute_percent": 100 * top / n if n else None,
                "low_in_first_hour_09:30-10:30_count": first_hour,
                "low_in_first_hour_percent": 100 * first_hour / n if n else None,
                "low_in_last_hour_15:00-16:00_count": last_hour,
                "low_in_last_hour_percent": 100 * last_hour / n if n else None}},
            "hourly buckets": {"figures": {f"{hm(570 + 60 * h)} bucket count": sum(1 for t in vals if 570 + 60 * h <= t < 570 + 60 * (h + 1)) for h in range(7)}},
        },
        "conventions": [
            "Default period: whole one-minute history (first session 2016-01-04) to the last stored session.",
            "Only whole-minute sessions (first bar <= 09:45, bars reaching within 15 min of the close); early closes end at 13:00.",
            "Lows rounded to 4 decimals; the daily close is an extra observation at the last minute; ties go to the earliest minute.",
            "Time = the start minute of the bar holding the low; bucket floor((t - 570) / 30).",
            "Last hour is the 15:00-16:00 clock hour (early-close sessions have none there).",
        ],
    }
    print(json.dumps(out))


main()
