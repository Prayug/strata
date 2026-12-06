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


def wilson(k, n, z=1.959963984540054):
    if n == 0:
        return None, None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return 100 * (c - h), 100 * (c + h)


def binom_two_sided(k, n, p=0.5):
    if n == 0:
        return None
    lp = [math.lgamma(n + 1) - math.lgamma(j + 1) - math.lgamma(n - j + 1) + j * math.log(p) + (n - j) * math.log(1 - p) for j in range(n + 1)]
    obs = lp[k]
    return min(1.0, sum(math.exp(v) for v in lp if v <= obs + 1e-7))


def main():
    s, e = parse_args()
    S = load()
    G = gap_sessions(S, s, e)
    per = [S[i]["date"] for i, _, _ in G]
    sel = [(i, o) for i, c, o in G if c]
    k = sum(1 for _, o in sel if o)
    n = len(sel)
    bk = sum(1 for _, c, o in G if o)
    bn = sum(1 for _, c, o in G if o is not None)
    lo, hi = wilson(k, n)
    years = {}
    for i, o in sel:
        y = S[i]["date"].year
        yk, yn = years.get(y, (0, 0))
        years[y] = (yk + (1 if o else 0), yn + 1)
    fig = {"days in sample": n, "closed above previous low": k, "percent": pct(k, n),
           "wilson 95% CI low": lo, "wilson 95% CI high": hi,
           "baseline percent all sessions closing above previous low": pct(bk, bn), "baseline sessions": bn,
           "years with at least one such day": len(years),
           "years with percent above 50": sum(1 for yk, yn in years.values() if yk * 2 > yn)}
    for y in sorted(years):
        yk, yn = years[y]
        fig[f"{y} days"] = yn
        fig[f"{y} percent"] = pct(yk, yn)
    print(json.dumps({
        "what": "SPY: number of sessions opening below the previous session's low, share closing above it, with a 95% interval, an all-sessions baseline and the share by year.",
        "period": [str(per[0]), str(per[-1])] if per else [None, None],
        "sessions_in_period": len(per),
        "sessions_meeting_conditions": n,
        "figures": fig,
        "alternatives": {"coin flip test": {"figures": {"two-sided exact binomial p vs 50%": binom_two_sided(k, n)}},
                         "baseline test": {"figures": {"two-sided exact binomial p vs baseline rate": binom_two_sided(k, n, bk / bn) if bn and 0 < bk < bn else None}}},
        "conventions": [
            "open = first one-minute bar's open (09:30) on whole minute sessions, else daily open",
            "previous low = lowest one-minute bar low (with the close) of the previous session when it is a whole minute session, else the daily low",
            "baseline = every session of the period, close above previous low",
            "interval = Wilson score 95%; years with no such day are absent",
            "default period 2016-01-01 to the last stored session",
        ],
    }))


main()
