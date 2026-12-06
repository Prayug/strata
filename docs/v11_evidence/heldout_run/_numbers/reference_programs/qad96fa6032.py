"""SPY, all daily history: share of sessions whose close is strictly above the same session's open, with n."""
import argparse
import datetime as dt
import json
import os

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "SPY"
EARLY = {dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03", "2019-11-29",
    "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03",
    "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24"]}


def r6(x):
    return np.round(x, 6)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default=None)
    ap.add_argument("--end", default=None)
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(1, 1, 1)
    end = dt.date.fromisoformat(a.end) if a.end else dt.date(9999, 12, 31)

    d = pl.read_parquet(f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet")
    d = d.filter(pl.col("close").is_not_null()).sort("date")
    d = d.filter((pl.col("date") >= start) & (pl.col("date") <= end))
    dates = d["date"].to_list()
    dclose = np.round(d["close"].to_numpy(), 4)
    dopen_raw = d["open"].to_numpy()

    # first-bar open of each whole minute session
    folder = f"{DATA}/alpaca/{SYM}/underlying/trade/1m/v1/data"
    years = sorted({x.year for x in dates})
    frames = [pl.read_parquet(f"{folder}/{y}.parquet") for y in years if os.path.exists(f"{folder}/{y}.parquet")]
    mopen = {}
    if frames:
        m = pl.concat(frames).drop_nulls(["open", "high", "low", "close"])
        ny = pl.col("ts").dt.convert_time_zone("America/New_York")
        m = m.with_columns(ny.dt.date().alias("d"),
                           (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
        m = m.filter((pl.col("d") >= start) & (pl.col("d") <= end)).sort("ts")
        m = m.with_columns(pl.col("d").map_elements(lambda x: 780 if x in EARLY else 960, return_dtype=pl.Int32).alias("C"))
        m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C")))
        g = m.group_by("d").agg(pl.col("m").first().alias("mn"), pl.col("m").last().alias("mx"),
                                pl.col("open").first().alias("o"), pl.col("C").first().alias("C"))
        for day, mn, mx, o, C in g.iter_rows():
            if mn <= 585 and mx + 1 >= C - 15:
                mopen[day] = float(np.round(o, 4))

    k = eq = n = 0
    k_d = eq_d = n_d = 0
    used_minute = 0
    for i, day in enumerate(dates):
        c = dclose[i]
        if day in mopen:
            o = mopen[day]
            used_minute += 1
        elif not np.isnan(dopen_raw[i]):
            o = float(np.round(dopen_raw[i], 4))
        else:
            o = None
        if o is not None:
            n += 1
            k += int(r6(c) > r6(o))
            eq += int(r6(c) == r6(o))
        if not np.isnan(dopen_raw[i]):
            od = float(np.round(dopen_raw[i], 4))
            n_d += 1
            k_d += int(r6(c) > r6(od))
            eq_d += int(r6(c) == r6(od))

    def figs(k, eq, n):
        return {"days close > open": k, "days counted": n, "percent close > open": 100 * k / n if n else None,
                "days close == open": eq, "percent close == open": 100 * eq / n if n else None,
                "days close < open": n - k - eq}

    out = {
        "what": "SPY: the percentage of sessions on which the close was strictly above the same session's open, with n.",
        "period": [dates[0].isoformat(), dates[-1].isoformat()] if dates else [None, None],
        "sessions_in_period": len(dates),
        "sessions_meeting_conditions": k,
        "figures": figs(k, eq, n),
        "alternatives": {
            "open from the daily record on every session (not the first one-minute bar's open)": {"figures": figs(k_d, eq_d, n_d)},
        },
        "conventions": [
            "open = first one-minute bar's open on whole minute sessions (from 2016), else the daily record's open "
            f"(the tool's published convention; {used_minute} sessions used the minute open); close = daily record's close",
            "prices rounded to 4 decimals, compared at 6 decimals; close equal to open is not above (shown separately)",
            "the convention's minute-bar open differs from the daily open on many post-2016 days; the daily-open count is given as an alternative",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
