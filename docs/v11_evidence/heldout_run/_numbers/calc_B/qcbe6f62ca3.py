"""Reference for qcbe6f62ca3.

QQQ, sessions from 2016 on (the sessions with one-minute bars): among sessions whose price at 10:00 New York
time is more than 0.4% above the 9:30 open ((p10 / open - 1) * 100 > 0.4), the share whose close is above the
10:00 price (close > p10), with counts. Baseline: the same share over every evaluable session.

Conventions (PLAN_CALCULATION.md sections 1-5): one-minute bars count only on whole minute sessions (first bar at
or before 09:45, last bar ending no earlier than 15 minutes before the close; 13:00 close on early-close days);
prices rounded to 4 decimals on load; comparisons on values rounded to 6 decimals; `open` is the first bar's open;
the price at 10:00 is the close of the last bar starting before 10:00 (the 09:59 bar); `close` is the daily
record's close.
"""
import argparse
import datetime as dt
import json
import os

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "QQQ"
DAILY = f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet"
MIN_DIR = f"{DATA}/alpaca/{SYM}/underlying/trade/1m/v1/data"


def early_close(d: dt.date) -> bool:
    if d.month == 7 and d.day == 3 and d.weekday() < 5:
        return True
    if d.month == 12 and d.day == 24 and d.weekday() < 5:
        return True
    if d.month == 11 and d.weekday() == 4:
        first = dt.date(d.year, 11, 1)
        first_thu = first + dt.timedelta(days=(3 - first.weekday()) % 7)
        return d - dt.timedelta(days=1) == first_thu + dt.timedelta(days=21)
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2016-01-01")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start)
    end = dt.date.fromisoformat(a.end) if a.end else None

    d = pl.read_parquet(DAILY).drop_nulls(["close"]).sort("date")
    d = d.filter((pl.col("date") >= start) & ((pl.col("date") <= end) if end else pl.lit(True)))
    dates = d["date"].to_list()
    dclose = dict(zip(dates, np.round(d["close"].to_numpy().astype(float), 4)))
    dopen = dict(zip(dates, np.round(d["open"].to_numpy().astype(float), 4)))

    years = sorted({x.year for x in dates})
    frames = [pl.read_parquet(f"{MIN_DIR}/{y}.parquet") for y in years if os.path.exists(f"{MIN_DIR}/{y}.parquet")]
    m = pl.concat(frames).drop_nulls(["open", "high", "low", "close"]) if frames else None
    bars = {}
    if m is not None:
        m = m.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
        m = m.with_columns(
            pl.col("ny").dt.date().alias("d"),
            (pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("m"),
        )
        for (day,), g in m.group_by(["d"]):
            bars[day] = g.sort("m")

    r6 = lambda x: float(np.round(x, 6))
    hits, misses, notev = [], [], []
    base_k = base_n = 0
    sel_rows = []
    alt_k = alt_n = 0  # alternative: last minute bar's close as the close
    alt_bk = alt_bn = 0
    with_min = 0
    for day in dates:
        g = bars.get(day)
        c = 780 if early_close(day) else 960
        whole = False
        if g is not None:
            g = g.filter((pl.col("m") >= 570) & (pl.col("m") < c))
            whole = g.height > 0 and g["m"][0] <= 585 and g["m"][-1] + 1 >= c - 15
        if not whole:
            notev.append(day)
            continue
        with_min += 1
        o = float(np.round(g["open"][0], 4))
        pre = g.filter(pl.col("m") < 600)
        if pre.height == 0 or o == 0:
            notev.append(day)
            continue
        p10 = float(np.round(pre["close"][-1], 4))
        cl = dclose[day]
        last_bar_close = float(np.round(g["close"][-1], 4))
        chg = (p10 / o - 1) * 100
        up = r6(cl) > r6(p10)
        up_alt = r6(last_bar_close) > r6(p10)
        base_n += 1
        base_k += up
        alt_bn += 1
        alt_bk += up_alt
        if r6(chg) > r6(0.4):
            alt_n += 1
            alt_k += up_alt
            (hits if up else misses).append(day)
            sel_rows.append((str(day), o, p10, cl, round(chg, 4)))

    k, n = len(hits), len(hits) + len(misses)
    pct = lambda a, b: (100 * a / b) if b else None
    print(json.dumps({
        "what": "QQQ: share of sessions with the 10:00 ET price more than 0.4% above the 9:30 open whose close is above the 10:00 price, and the same share over all sessions with minute bars.",
        "period": [str(dates[0]), str(dates[-1])] if dates else [None, None],
        "sessions_in_period": len(dates),
        "sessions_meeting_conditions": n,
        "figures": {
            "signal days": n,
            "signal days closing above 10:00 price": k,
            "P(close > 10:00 price | first 30 min up > 0.4%) %": pct(k, n),
            "baseline days": base_n,
            "baseline days closing above 10:00 price": base_k,
            "baseline P(close > 10:00 price) %": pct(base_k, base_n),
            "sessions without whole minute bars (not evaluable)": len(notev),
        },
        "alternatives": {
            "close taken as the last one-minute bar's close instead of the daily record's close": {"figures": {
                "signal days": alt_n, "hits": alt_k, "percent": pct(alt_k, alt_n),
                "baseline days": alt_bn, "baseline hits": alt_bk, "baseline percent": pct(alt_bk, alt_bn)}},
        },
        "sample_rows_first5": sel_rows[:5],
        "conventions": [
            "whole minute sessions only (all sessions from 2016-01-04 in this store); early closes at 13:00",
            "open = first one-minute bar's open (09:30 bar)",
            "price at 10:00 = close of the 09:59 bar (last bar starting before 10:00)",
            "close = daily record's close (for a 16:00 close)",
            "prices rounded to 4 decimals; comparisons (> 0.4, close > p10) on 6-decimal rounding; strict inequalities",
            "baseline = all evaluable sessions of the period",
        ],
    }))


if __name__ == "__main__":
    main()
