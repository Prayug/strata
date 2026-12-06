"""SPY, daily prices, Mondays from 2010: the share of Mondays whose close is above that same day's open."""
import argparse
import datetime as dt
import glob
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
EARLY_CLOSES = {
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03", "2019-11-29",
    "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03",
    "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24",
}


def r6(x):
    return float(np.round(x, 6))


def first_bar_opens(sym):
    """Open of the first one-minute bar on each whole minute session (the tool's convention for `open`)."""
    files = sorted(glob.glob(f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data/*.parquet"))
    m = pl.concat([pl.read_parquet(f) for f in files]).drop_nulls(["open", "high", "low", "close"])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(ny.dt.date().alias("d"), (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
    m = m.with_columns(pl.when(pl.col("d").cast(pl.Utf8).is_in(list(EARLY_CLOSES))).then(780).otherwise(960).alias("C"))
    m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort("ts")
    g = m.group_by("d").agg(pl.col("m").min().alias("f"), pl.col("m").max().alias("l"), pl.col("C").first(),
                            pl.col("open").first().alias("o"))
    g = g.filter((pl.col("f") <= 585) & (pl.col("l") + 1 >= pl.col("C") - 15))
    return {d: float(np.round(o, 4)) for d, o in zip(g["d"], g["o"])}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2010-01-01")
    ap.add_argument("--end", default=None)
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start)
    end = dt.date.fromisoformat(a.end) if a.end else dt.date.max

    d = pl.read_parquet(f"{DATA}/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet").filter(pl.col("close").is_not_null()).sort("date")
    D = [dict(date=r["date"], open=None if r["open"] is None else float(np.round(r["open"], 4)),
              close=float(np.round(r["close"], 4))) for r in d.iter_rows(named=True)]
    period = [r for r in D if start <= r["date"] <= end]
    mons = [r for r in period if r["date"].weekday() == 0 and r["open"] is not None]
    up = sum(r6(r["close"]) > r6(r["open"]) for r in mons)

    fo = first_bar_opens("SPY")
    up_c = 0
    for r in mons:
        o = fo.get(r["date"], r["open"])
        up_c += int(r6(r["close"]) > r6(o))

    pct = lambda k, n: None if n == 0 else 100.0 * k / n
    print(json.dumps({
        "what": "SPY Mondays: number and share whose close is strictly above the same day's open",
        "period": [period[0]["date"].isoformat(), period[-1]["date"].isoformat()] if period else [None, None],
        "sessions_in_period": len(period),
        "sessions_meeting_conditions": len(mons),
        "figures": {"mondays": len(mons), "mondays_close_above_open": up_c, "percent_close_above_open": pct(up_c, len(mons))},
        "alternatives": {
            "open taken from the daily record on every session (no one-minute bars)": {
                "figures": {"mondays": len(mons), "mondays_close_above_open": up,
                            "percent_close_above_open": pct(up, len(mons))}},
        },
        "conventions": [
            "published convention: open = first one-minute bar's open on whole minute sessions (2016 on), else the daily record's open; close = daily record close. The intent says daily prices; the all-daily-record reading is given as an alternative and can differ on a few Mondays where the two feeds' opens differ",
            "prices rounded to 4 decimals, compared after rounding to 6; above = strictly",
            "Mondays = sessions whose date is a Monday (Monday holidays have no session)",
        ],
    }))


main()
