import argparse
import datetime as dt
import glob
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
# NYSE early closes (13:00 New York) in the span of the one-minute store, 2016 onwards.
EARLY_CLOSES = {dt.date.fromisoformat(s) for s in (
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03",
    "2019-11-29", "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03",
    "2023-11-24", "2024-07-03", "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24",
    "2026-11-27", "2026-12-24")}


def close_minute(d):
    return 780 if d in EARLY_CLOSES else 960


def r6(x):
    return float(np.round(x, 6))


def args(default_start=None, default_end=None):
    p = argparse.ArgumentParser()
    p.add_argument("--start")
    p.add_argument("--end")
    a = p.parse_args()
    s = dt.date.fromisoformat(a.start) if a.start else default_start
    e = dt.date.fromisoformat(a.end) if a.end else default_end
    return s, e


def load_daily(sym):
    df = pl.read_parquet(f"{DATA}/yahoo/{sym}/underlying/trade/1d/v1/data/daily.parquet")
    df = df.filter(pl.col("close").is_not_null()).sort("date")
    df = df.with_columns([pl.Series(c, np.round(df[c].to_numpy(), 4)) for c in ("open", "high", "low", "close")])
    return df


def load_vix():
    p = glob.glob(f"{DATA}/cboe/VIX/underlying/*/1d/v1/data/daily.parquet")[0]
    df = pl.read_parquet(p).sort("date")
    return {d: (None if c is None else float(np.round(c, 4))) for d, c in zip(df["date"], df["close"])}


def load_minutes(sym):
    """Whole minute sessions only: {date: dict of numpy arrays m, open, high, low, close, volume}."""
    files = sorted(glob.glob(f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data/*.parquet"))
    m = pl.concat([pl.read_parquet(f) for f in files])
    m = m.drop_nulls(["open", "high", "low", "close"]).with_columns(pl.col("volume").fill_null(0.0))
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(ny.dt.date().alias("d"),
                       (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
    m = m.sort("ts")
    m = m.with_columns([pl.Series(c, np.round(m[c].to_numpy(), 4)) for c in ("open", "high", "low", "close")])
    out = {}
    for (d,), g in m.group_by("d", maintain_order=True):
        C = close_minute(d)
        g = g.filter((pl.col("m") >= 570) & (pl.col("m") < C))
        if g.height == 0:
            continue
        mm = g["m"].to_numpy()
        if mm[0] <= 585 and mm[-1] + 1 >= C - 15:
            out[d] = {"m": mm, "open": g["open"].to_numpy(), "high": g["high"].to_numpy(),
                      "low": g["low"].to_numpy(), "close": g["close"].to_numpy(), "volume": g["volume"].to_numpy()}
    return out


def main():
    start, end = args(None, None)
    D = load_daily("QQQ")
    dates = D["date"].to_list()
    c = D["close"].to_list()
    N = len(c)
    in_period, hits, misses, unknown = [], [], [], []
    days_to_recover = []
    for i, d in enumerate(dates):
        if (start and d < start) or (end and d > end):
            continue
        in_period.append(d)
        if i < 5:
            continue
        base = c[i - 5]
        if not r6((c[i] / base - 1) * 100) <= r6(-5.0):
            continue
        res = None
        for k in range(1, 11):
            if i + k >= N:
                break
            if r6(c[i + k]) >= r6(base):
                res = k
                break
        if res is not None:
            hits.append(d)
            days_to_recover.append(res)
        elif i + 10 < N:
            misses.append(d)
        else:
            unknown.append(d)
    k, n = len(hits), len(hits) + len(misses)
    out = {
        "what": "QQQ daily: sessions whose close is 5% or more below the close five sessions earlier; share of them on which a close within the next 10 sessions is at or above that close from five sessions earlier.",
        "period": [str(in_period[0]), str(in_period[-1])] if in_period else [None, None],
        "sessions_in_period": len(in_period),
        "sessions_meeting_conditions": n + len(unknown),
        "figures": {"drop_sessions_evaluable": n, "recovered_within_10": k, "not_recovered": len(misses),
                    "pct_recovered": (100 * k / n) if n else None, "drop_sessions_unknown_outcome": len(unknown),
                    "median_sessions_to_recover": float(np.median(days_to_recover)) if days_to_recover else None},
        "alternatives": {},
        "conventions": [
            "Each session meeting the condition counts separately (overlapping drops on consecutive sessions are not merged into one episode).",
            "Drop: (close[i] / close[i-5] - 1) * 100 <= -5, compared at 6 decimals; closes rounded to 4 decimals (daily record).",
            "Recovery: any of close[i+1..i+10] >= close[i-5]; sessions with fewer than 10 later sessions and no recovery yet are unknown and left out of the percentage.",
            "sessions_meeting_conditions counts every drop session in the period, including those with unknown outcome.",
        ],
    }
    print(json.dumps(out))


main()
