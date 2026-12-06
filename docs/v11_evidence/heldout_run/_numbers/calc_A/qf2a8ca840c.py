import argparse
import datetime as dt
import json
import math

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
DAILY = DATA + "/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet"
VIX = DATA + "/cboe/VIX/underlying/index/1d/v1/data/daily.parquet"
MIN_DIR = DATA + "/alpaca/SPY/underlying/trade/1m/v1/data"


def r4(x):
    return None if x is None else float(np.round(x, 4))


def r6(x):
    return float(np.round(x, 6))


def thanksgiving(y):
    d = dt.date(y, 11, 1)
    first_thu = d + dt.timedelta(days=(3 - d.weekday()) % 7)
    return first_thu + dt.timedelta(days=21)


def close_minute(d):
    """NYSE closing minute: 780 on an early close (day after Thanksgiving; July 3 and Dec 24 when Mon-Thu), else 960."""
    if d == thanksgiving(d.year) + dt.timedelta(days=1):
        return 780
    if (d.month, d.day) in ((7, 3), (12, 24)) and d.weekday() <= 3:
        return 780
    return 960


def parse_args(default_start="2016-01-01", default_end=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default=default_start)
    ap.add_argument("--end", default=default_end)
    a = ap.parse_args()
    s = dt.date.fromisoformat(a.start) if a.start else None
    e = dt.date.fromisoformat(a.end) if a.end else None
    return s, e


def load():
    """Daily record of SPY with session open/high/low/close by the published conventions (sections 1 and 3)."""
    D = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    import os
    frames = []
    for f in sorted(os.listdir(MIN_DIR)):
        if f.endswith(".parquet"):
            frames.append(pl.read_parquet(MIN_DIR + "/" + f))
    M = pl.concat(frames)
    M = M.drop_nulls(["open", "high", "low", "close"])
    M = M.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
    M = M.with_columns(
        pl.col("ny").dt.date().alias("d"),
        (pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("m"),
    ).sort("ts")
    cm = {d: close_minute(d) for d in M["d"].unique().to_list()}
    M = M.with_columns(pl.col("d").replace_strict(cm, return_dtype=pl.Int32).alias("C"))
    M = M.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C")))
    M = M.with_columns([pl.col(c).map_batches(lambda x: pl.Series(np.round(x.to_numpy(), 4)), return_dtype=pl.Float64) for c in ("open", "high", "low", "close")])
    g = M.group_by("d").agg(
        pl.col("m").first().alias("m0"),
        pl.col("m").last().alias("m1"),
        pl.col("C").first().alias("C"),
        pl.col("open").first().alias("bopen"),
        pl.col("high").max().alias("bhigh"),
        pl.col("low").min().alias("blow"),
    )
    g = g.filter((pl.col("m0") <= 585) & (pl.col("m1") + 1 >= pl.col("C") - 15))
    whole = {r[0]: r[1:] for r in g.select("d", "bopen", "bhigh", "blow").iter_rows()}
    out = []
    for date, o, h, l, c, v in D.select("date", "open", "high", "low", "close", "volume").iter_rows():
        c = r4(c)
        if date in whole:
            bo, bh, bl = whole[date]
            out.append(dict(date=date, open=bo, high=max(bh, c), low=min(bl, c), close=c, minute=True))
        else:
            out.append(dict(date=date, open=r4(o), high=r4(h), low=r4(l), close=c, minute=False))
    return out


def load_vix():
    V = pl.read_parquet(VIX)
    return {d: r4(c) for d, c in V.select("date", "close").iter_rows() if c is not None}


def in_period(date, s, e):
    return (s is None or date >= s) and (e is None or date <= e)


def gap_sessions(S, s, e):
    """For each session of the period: (index, opened below the previous low, closed above the previous low)."""
    res = []
    for i, x in enumerate(S):
        if not in_period(x["date"], s, e):
            continue
        if i == 0:
            res.append((i, None, None))
            continue
        pl_ = S[i - 1]["low"]
        res.append((i, r6(x["open"]) < r6(pl_), r6(x["close"]) > r6(pl_)))
    return res


def pct(k, n):
    return None if n == 0 else 100.0 * k / n


def main():
    s, e = parse_args()
    S = load()
    G = gap_sessions(S, s, e)
    per = [S[i]["date"] for i, _, _ in G]
    fails = []
    for i, c, o in G:
        if c and o is False:
            x, p = S[i], S[i - 1]
            fails.append({"date": str(x["date"]), "close_vs_prev_low_pct": (x["close"] / p["low"] - 1) * 100,
                          "close_to_close_pct": (x["close"] / p["close"] - 1) * 100,
                          "open": x["open"], "close": x["close"], "prev_low": p["low"]})
    a = sorted(fails, key=lambda r: (r["close_vs_prev_low_pct"], r["date"]))
    b = sorted(fails, key=lambda r: (r["close_to_close_pct"], r["date"]))
    def top(lst, key):
        return {f"#{j+1} {r['date']} {key}": r[key] for j, r in enumerate(lst[:10])}
    print(json.dumps({
        "what": "SPY: sessions that opened below the previous session's low and closed at or below it, worst first by how far the close ended below the previous low (percent).",
        "period": [str(per[0]), str(per[-1])] if per else [None, None],
        "sessions_in_period": len(per),
        "sessions_meeting_conditions": len(fails),
        "figures": {"days listed": len(fails),
                    "worst close vs previous low pct": a[0]["close_vs_prev_low_pct"] if a else None,
                    "least bad close vs previous low pct": a[-1]["close_vs_prev_low_pct"] if a else None,
                    **top(a, "close_vs_prev_low_pct")},
        "alternatives": {"sorted by close-to-close percent change": {"figures": {
                    "days listed": len(fails),
                    "worst close-to-close pct": b[0]["close_to_close_pct"] if b else None,
                    **top(b, "close_to_close_pct")}, "order": [r["date"] for r in b]}},
        "rows_worst_first": a,
        "conventions": [
            "open = first one-minute bar's open (09:30) on whole minute sessions, else daily open",
            "previous low = lowest one-minute bar low (with the close) of the previous session when it is a whole minute session, else the daily low",
            "'didn't make it back' = close at or below the previous low (complement of a strict 'above')",
            "worst = most negative (close / previous low - 1) * 100; ties by date",
            "default period 2016-01-01 to the last stored session",
        ],
    }))


main()
