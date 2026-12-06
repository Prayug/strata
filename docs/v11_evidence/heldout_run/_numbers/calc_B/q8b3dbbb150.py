"""Reference: SPY, absolute % change from the price at 15:00 ET to the session close (daily close), mean and median.
Sessions from 2016 (one-minute data) by default."""
import argparse
import datetime as dt
import glob
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "SPY"
EARLY_CLOSE = {dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03", "2019-11-29",
    "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03",
    "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24"]}


def close_minute(d):
    return 780 if d in EARLY_CLOSE else 960


def load_daily(sym):
    df = pl.read_parquet(f"{DATA}/yahoo/{sym}/underlying/trade/1d/v1/data/daily.parquet")
    df = df.filter(pl.col("close").is_not_null()).sort("date")
    return df.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")])


def load_minutes(sym):
    files = sorted(glob.glob(f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data/*.parquet"))
    df = pl.concat([pl.read_parquet(f) for f in files])
    df = df.drop_nulls(["open", "high", "low", "close"])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    df = df.with_columns(ny.dt.date().alias("d"),
                         (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
    df = df.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")])
    early = sorted(EARLY_CLOSE)
    df = df.with_columns(pl.when(pl.col("d").is_in(early)).then(780).otherwise(960).alias("C"))
    df = df.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort("ts")
    g = df.group_by("d").agg(pl.col("m").min().alias("mn"), pl.col("m").max().alias("mx"), pl.col("C").first())
    whole = set(g.filter((pl.col("mn") <= 585) & (pl.col("mx") + 1 >= pl.col("C") - 15))["d"].to_list())
    bars = {}
    for (d,), sub in df.group_by(["d"]):
        if d in whole:
            sub = sub.sort("m")
            bars[d] = {k: sub[k].to_numpy() for k in ("m", "open", "high", "low", "close")}
    return bars


def price_at(b, T):
    idx = np.nonzero(b["m"] < T)[0]
    return None if len(idx) == 0 else float(b["close"][idx[-1]])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(2016, 1, 1)
    end = dt.date.fromisoformat(a.end) if a.end else None
    daily = load_daily(SYM)
    bars = load_minutes(SYM)
    per = daily.filter(pl.col("date") >= start)
    if end:
        per = per.filter(pl.col("date") <= end)
    moves, ranges, dates = [], [], []
    for d, close in zip(per["date"].to_list(), per["close"].to_list()):
        b = bars.get(d)
        if b is None or 900 > close_minute(d):
            continue
        p15 = price_at(b, 900)
        if p15 is None or p15 == 0:
            continue
        moves.append(abs((close / p15 - 1) * 100))
        sel = b["m"] >= 900
        hi = max([close] + list(b["high"][sel]))
        lo = min([close] + list(b["low"][sel]))
        ranges.append((hi - lo) / p15 * 100)
        dates.append(d)
    mv = np.array(moves)
    rg = np.array(ranges)
    out = {
        "what": "SPY: over whole one-minute sessions, the absolute percentage change from the price at 15:00 ET (close of the last bar starting before 15:00) to the session close (daily close); mean and median.",
        "period": [str(per["date"][0]), str(per["date"][-1])],
        "sessions_in_period": per.height,
        "sessions_meeting_conditions": len(mv),
        "figures": {
            "mean_abs_move_pct": float(mv.mean()) if len(mv) else None,
            "median_abs_move_pct": float(np.median(mv)) if len(mv) else None,
            "n": len(mv),
        },
        "alternatives": {
            "also report the 15:00-16:00 high-low range (as % of the 15:00 price)": {"figures": {
                "mean_range_pct": float(rg.mean()) if len(rg) else None,
                "median_range_pct": float(np.median(rg)) if len(rg) else None,
                "n": len(rg),
            }},
        },
        "conventions": [
            "price at 15:00 = close of the last regular-session bar with start minute < 15:00 (PLAN 3)",
            "close = the daily record's close, rounded to 4 decimals",
            "only whole minute sessions (first bar <= 09:45, last bar ends >= close-15); 2019-08-12 is not whole for SPY",
            "early-close sessions (13:00 close) have no 15:00 moment and are left out",
            "default period starts 2016-01-01 (minute data starts 2016-01-04)",
            "high-low range of the hour: bar highs/lows from 15:00 plus the closing price",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
