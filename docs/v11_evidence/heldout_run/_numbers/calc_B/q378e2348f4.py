"""QQQ: mean (and median) over sessions of (09:30-10:00 high-low range) / (full regular-session high-low range).

Default period: the trailing three years up to 2026-12-05 (start 2023-12-05) to the end of the stored history.
"""
import argparse
import datetime as dt
import glob
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "QQQ"
EARLY = {dt.date(2016, 11, 25), dt.date(2017, 7, 3), dt.date(2017, 11, 24), dt.date(2018, 7, 3), dt.date(2018, 11, 23),
         dt.date(2018, 12, 24), dt.date(2019, 7, 3), dt.date(2019, 11, 29), dt.date(2019, 12, 24), dt.date(2020, 11, 27),
         dt.date(2020, 12, 24), dt.date(2021, 11, 26), dt.date(2022, 11, 25), dt.date(2023, 7, 3), dt.date(2023, 11, 24),
         dt.date(2024, 7, 3), dt.date(2024, 11, 29), dt.date(2024, 12, 24), dt.date(2025, 7, 3), dt.date(2025, 11, 28),
         dt.date(2025, 12, 24), dt.date(2026, 11, 27), dt.date(2026, 12, 24)}


def r6(x):
    return np.round(x, 6)


def load_daily():
    d = pl.read_parquet(f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet")
    d = d.filter(pl.col("close").is_not_null()).sort("date")
    return d.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")])


def load_minutes(start, end):
    files = sorted(glob.glob(f"{DATA}/alpaca/{SYM}/underlying/trade/1m/v1/data/*.parquet"))
    keep = [f for f in files if (start is None or int(f[-12:-8]) >= start.year) and (end is None or int(f[-12:-8]) <= end.year)]
    m = pl.concat([pl.read_parquet(f) for f in keep])
    m = m.drop_nulls(["open", "high", "low", "close"])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(ny.dt.date().alias("d"), (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
    m = m.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")])
    m = m.with_columns(pl.when(pl.col("d").is_in(sorted(EARLY))).then(780).otherwise(960).alias("C"))
    m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C")))
    return m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(2023, 12, 5)
    end = dt.date.fromisoformat(a.end) if a.end else None
    D = load_daily()
    D = D.filter(pl.col("date") >= start)
    if end:
        D = D.filter(pl.col("date") <= end)
    M = load_minutes(start, end)
    g = M.group_by("d").agg(
        pl.col("m").min().alias("mn"), pl.col("m").max().alias("mx"), pl.col("C").first().alias("C"),
        pl.col("high").filter(pl.col("m") < 600).max().alias("h30"),
        pl.col("low").filter(pl.col("m") < 600).min().alias("l30"),
        pl.col("high").max().alias("hb"), pl.col("low").min().alias("lb"),
    )
    g = g.filter((pl.col("mn") <= 585) & (pl.col("mx") + 1 >= pl.col("C") - 15))
    t = D.join(g, left_on="date", right_on="d", how="left").sort("date")
    rows = []
    n_whole = 0
    for r in t.iter_rows(named=True):
        if r["mn"] is None:
            continue
        n_whole += 1
        if r["h30"] is None:
            continue
        hi = max(r["hb"], r["close"])  # session high includes the daily close as an observation
        lo = min(r["lb"], r["close"])
        r30 = r["h30"] - r["l30"]
        full = hi - lo
        if r6(full) == 0:
            continue
        rows.append((r["date"], r30, full, r30 / full))
    ratios = np.array([x[3] for x in rows])
    r30s = np.array([x[1] for x in rows])
    fulls = np.array([x[2] for x in rows])
    dates = [x[0] for x in rows]

    def figs(mask):
        rr = ratios[mask]
        return {
            "n_days": int(mask.sum()),
            "mean_ratio": float(np.mean(rr)) if len(rr) else None,
            "mean_ratio_pct": float(100 * np.mean(rr)) if len(rr) else None,
            "median_ratio": float(np.median(rr)) if len(rr) else None,
            "ratio_of_average_ranges": float(np.mean(r30s[mask]) / np.mean(fulls[mask])) if len(rr) else None,
        }

    allmask = np.ones(len(rows), dtype=bool)
    f = figs(allmask)
    cal = np.array([d >= dt.date(2024, 1, 1) and d <= dt.date(2026, 12, 31) for d in dates], dtype=bool)
    fc = figs(cal)
    out = {
        "what": "QQQ: for each whole-minute session, (high-low of 09:30-10:00 bars) / (regular-session high-low), averaged (mean; median also given).",
        "period": [str(D["date"].min()), str(D["date"].max())],
        "sessions_in_period": D.height,
        "sessions_meeting_conditions": len(rows),
        "figures": {
            "mean_ratio": f["mean_ratio"],
            "mean_ratio_percent": f["mean_ratio_pct"],
            "median_ratio": f["median_ratio"],
            "days_used": f["n_days"],
            "whole_minute_sessions": n_whole,
        },
        "alternatives": {
            "median instead of mean": {"figures": {"median_ratio": f["median_ratio"]}},
            "ratio of the average ranges": {"figures": {"ratio_of_average_ranges": f["ratio_of_average_ranges"]}},
            "calendar years 2024 to 2026 (within the period)": {"figures": {"mean_ratio": fc["mean_ratio"], "median_ratio": fc["median_ratio"], "days_used": fc["n_days"], "ratio_of_average_ranges": fc["ratio_of_average_ranges"]}},
        },
        "conventions": [
            "Default period: trailing three years up to 2026-12-05, i.e. sessions from 2023-12-05 to the last stored session.",
            "Prices rounded to 4 decimals on load; only whole-minute sessions (first bar <= 09:45, last bar reaches within 15 min of the close) are used.",
            "First 30 minutes = bars starting 09:30 to 09:59 (highest high - lowest low).",
            "Full-day range = session high/low from all regular-session bars together with the daily record's close; early closes end at 13:00.",
            "Sessions with a zero full-day range would be dropped (none expected).",
        ],
    }
    print(json.dumps(out))


main()
