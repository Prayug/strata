"""Reference for q609ecd2897: gap up > 0.7%, price at 10:00 below the 09:30 open; how often the close is below the
price at 10:00. QQQ (the author's answer when asked); SPY and IWM as alternatives."""
import argparse
import glob
import json
import os
from datetime import date

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
# NYSE early closes (13:00) inside the stored minute history; checked against the minute files (last bar 12:59).
EARLY = {date.fromisoformat(s) for s in [
    "2015-11-27", "2015-12-24", "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24",
    "2019-07-03", "2019-11-29", "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03",
    "2023-11-24", "2024-07-03", "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27",
    "2026-12-24"]}


def r6(x):
    return np.round(x, 6)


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
    df = df.with_columns(pl.when(pl.col("d").is_in(list(EARLY))).then(780).otherwise(960).alias("C"))
    df = df.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C")))
    df = df.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")]).sort("ts")
    return df


def session_values(sym):
    m = load_minutes(sym)
    g = m.group_by("d").agg(
        pl.col("m").min().alias("first_m"), pl.col("m").max().alias("last_m"), pl.col("C").first().alias("C"),
        pl.col("open").first().alias("m_open"),
        pl.col("close").filter(pl.col("m") < 600).last().alias("p1000"),
    )
    g = g.with_columns(((pl.col("first_m") <= 585) & (pl.col("last_m") + 1 >= pl.col("C") - 15)).alias("whole"))
    g = g.filter(pl.col("whole"))
    return {r["d"]: r for r in g.to_dicts()}


def study(sym, start, end):
    d = load_daily(sym)
    mv = session_values(sym)
    dates = d["date"].to_list()
    closes = d["close"].to_list()
    dopen = d["open"].to_list()
    period = [i for i, x in enumerate(dates) if (start is None or x >= start) and (end is None or x <= end)]
    sel, hits, misses, notev = [], [], [], 0
    with_min = 0
    for i in period:
        x = dates[i]
        w = mv.get(x)
        if w:
            with_min += 1
        op = w["m_open"] if w else dopen[i]
        prev = closes[i - 1] if i > 0 else None
        # condition 1: open > prev close * 1.007  (gap more than 0.7%): change percent > 0.7
        c1 = None if (prev is None or op is None or prev == 0) else bool(r6((op / prev - 1) * 100) > r6(0.7))
        # condition 2: price at 10:00 < 09:30 open (needs minute bars)
        p10 = w["p1000"] if w else None
        c2 = None if p10 is None else bool(r6(p10) < r6(op))
        if c1 is False or c2 is False:
            continue
        if c1 is None or c2 is None:
            notev += 1
            continue
        sel.append(i)
        out = bool(r6(closes[i]) < r6(p10))
        (hits if out else misses).append(str(x))
    k, n = len(hits), len(hits) + len(misses)
    pd_ = [dates[i] for i in period]
    return {
        "period": [str(pd_[0]), str(pd_[-1])] if pd_ else [None, None],
        "sessions_in_period": len(period), "with_minute_bars": with_min, "not_evaluable": notev,
        "selected": len(sel), "k": k, "n": n, "percent": (100 * k / n) if n else None,
        "hits": hits, "misses": misses,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = date.fromisoformat(a.start) if a.start else None
    end = date.fromisoformat(a.end) if a.end else None
    res = {s: study(s, start, end) for s in ("QQQ", "SPY", "IWM")}
    q = res["QQQ"]
    out = {
        "what": "QQQ: sessions that open more than 0.7% above the previous close and whose price at 10:00 ET is below "
                "the 09:30 open; share of them whose 16:00 close is below the 10:00 price.",
        "period": q["period"],
        "sessions_in_period": q["sessions_in_period"],
        "sessions_meeting_conditions": q["selected"],
        "figures": {"closes below 10:00 price (k)": q["k"], "days (n)": q["n"],
                    "percent closing below 10:00 price": q["percent"],
                    "sessions with minute bars in period": q["with_minute_bars"],
                    "not evaluable (no minute bars)": q["not_evaluable"]},
        "alternatives": {
            "SPY, QQQ and IWM side by side": {"figures": {
                f"{s} {f}": res[s][key] for s in ("SPY", "QQQ", "IWM")
                for f, key in (("k", "k"), ("n", "n"), ("percent", "percent"))}},
        },
        "conventions": [
            "Gap: session open vs previous session's daily close, (open/prev_close - 1)*100 > 0.7, compared at 6 decimals.",
            "Open = first one-minute bar's open (09:30) on a whole minute session, per PLAN_CALCULATION section 3.",
            "Price at 10:00 = close of the last bar starting before 10:00 (the 09:59 bar).",
            "'First 30 min red' read as price at 10:00 strictly below the 09:30 open.",
            "Outcome: daily-record close strictly below the 10:00 price.",
            "Only whole minute sessions (2016-01-04 on) can be evaluated; earlier sessions are not evaluable and left out.",
            "Prices rounded to 4 decimals on load.",
        ],
        "hits_QQQ": q["hits"], "misses_QQQ": q["misses"],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
