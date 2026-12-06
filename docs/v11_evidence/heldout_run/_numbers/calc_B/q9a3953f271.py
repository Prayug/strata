"""IWM, sessions from 2016: among sessions whose open is at least 1% below the previous session's close, the share that
close above the previous close ('green' as the author meant it), with n; alternative: close above the open.
Reads only the stored price files."""
import argparse
import datetime as dt
import json
import os

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "IWM"

EARLY = {dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03", "2019-11-29",
    "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03",
    "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24"]}


def r6(x):
    return float(np.round(x, 6))


def pct(k, n):
    return round(100 * k / n, 4) if n else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(2016, 1, 1)
    end = dt.date.fromisoformat(a.end) if a.end else None

    D = pl.read_parquet(f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet").filter(pl.col("close").is_not_null()).sort("date")
    D = D.with_columns([pl.Series(c, np.round(D[c].to_numpy(), 4)) for c in ("open", "high", "low", "close")])
    all_dates = D["date"].to_list()
    all_close = D["close"].to_list()
    all_open = D["open"].to_list()
    idx = [i for i, d in enumerate(all_dates) if d >= start and (end is None or d <= end)]
    dates = [all_dates[i] for i in idx]

    # first-bar open on whole minute sessions
    years = range(dates[0].year, dates[-1].year + 1)
    files = [f"{DATA}/alpaca/{SYM}/underlying/trade/1m/v1/data/{y}.parquet" for y in years]
    files = [f for f in files if os.path.exists(f)]
    first_open = {}
    if files:
        M = pl.concat([pl.read_parquet(f) for f in files]).drop_nulls(["open", "high", "low", "close"])
        M = M.with_columns(t=pl.col("ts").dt.convert_time_zone("America/New_York"))
        M = M.with_columns(d=pl.col("t").dt.date(), m=pl.col("t").dt.hour().cast(pl.Int64) * 60 + pl.col("t").dt.minute().cast(pl.Int64))
        M = M.with_columns(C=pl.col("d").is_in(list(EARLY)).cast(pl.Int64) * -180 + 960)
        M = M.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort("ts")
        G = M.group_by("d").agg(o=pl.col("open").first(), mn=pl.col("m").first(), mx=pl.col("m").last(), C=pl.col("C").first())
        G = G.filter((pl.col("mn") <= 585) & (pl.col("mx") + 1 >= pl.col("C") - 15))
        first_open = dict(zip(G["d"].to_list(), np.round(G["o"].to_numpy(), 4).tolist()))

    sel, green, up_from_open, minute_open_used = [], 0, 0, 0
    sel_daily_open, green_daily_open = 0, 0
    for i in idx:
        if i == 0:
            continue
        d = all_dates[i]
        prev = all_close[i - 1]
        c = all_close[i]
        o = first_open.get(d)
        if o is not None:
            minute_open_used += 1
        else:
            o = all_open[i]
        if o is None or np.isnan(o) or prev == 0:
            continue
        gap = (o / prev - 1) * 100
        if r6(gap) <= r6(-1.0):
            sel.append(d)
            if r6(c) > r6(prev):
                green += 1
            if r6(c) > r6(o):
                up_from_open += 1
        # sensitivity: the daily record's open
        od = all_open[i]
        if od is not None and r6((od / prev - 1) * 100) <= r6(-1.0):
            sel_daily_open += 1
            if r6(c) > r6(prev):
                green_daily_open += 1

    n = len(sel)
    out = {
        "what": "IWM sessions in the period whose open is at least 1% below the previous session's close; how many and what share close above the previous close (net change positive).",
        "period": [dates[0].isoformat(), dates[-1].isoformat()],
        "sessions_in_period": len(dates),
        "sessions_meeting_conditions": n,
        "figures": {
            "gap-down days (n)": n,
            "green days (close above previous close)": green,
            "% green (close above previous close)": pct(green, n),
        },
        "alternatives": {
            "green = close above the open": {"figures": {
                "gap-down days (n)": n,
                "days closing above the open": up_from_open,
                "% closing above the open": pct(up_from_open, n),
            }},
        },
        "conventions": [
            "open = first one-minute bar's open (09:30 bar) on whole minute sessions, else the daily record's open; close = daily record's close",
            f"first-bar open used on {minute_open_used} of {len(dates)} sessions",
            "gap = (open / previous close - 1) * 100 <= -1, compared after rounding to 6 decimals; the previous close may lie before the period",
            "green = close strictly above the previous close; prices rounded to 4 decimals on load",
            f"sensitivity, not a reading: with the daily record's open instead, {sel_daily_open} gap-down days, {green_daily_open} green",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
