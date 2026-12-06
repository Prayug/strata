"""Reference: IWM, sessions after three consecutive lower closes that open >= 0.5% below the previous close.
(a) how often the session closes above its own open; (b) how often the close 5 sessions later is above that session's close."""
import argparse
import datetime as dt
import glob
import json
import os

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "IWM"


def r6(x):
    return np.round(x, 6)


def early_close(d: dt.date) -> bool:
    """NYSE 13:00 closes: day after Thanksgiving; July 3 and Dec 24 when they fall Monday to Thursday."""
    if d.month == 11 and d.weekday() == 4 and 23 <= d.day <= 29:
        return True
    if d.month == 7 and d.day == 3 and d.weekday() <= 3:
        return True
    if d.month == 12 and d.day == 24 and d.weekday() <= 3:
        return True
    return False


def minute_open():
    """First regular-session bar open on whole minute sessions: {date: open}."""
    files = sorted(glob.glob(f"{DATA}/alpaca/{SYM}/underlying/trade/1m/v1/data/*.parquet"))
    if not files:
        return {}
    m = pl.concat([pl.read_parquet(f, columns=["ts", "open", "high", "low", "close"]) for f in files])
    m = m.drop_nulls(["open", "high", "low", "close"])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(ny.dt.date().alias("d"), (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
    m = m.with_columns(pl.col("d").map_elements(lambda d: 780 if early_close(d) else 960, return_dtype=pl.Int32).alias("C"))
    m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort("ts")
    g = m.group_by("d").agg(pl.col("m").first().alias("f"), pl.col("m").last().alias("l"), pl.col("C").first(), pl.col("open").first().alias("o"))
    g = g.filter((pl.col("f") <= 585) & (pl.col("l") + 1 >= pl.col("C") - 15))
    return {r["d"]: float(np.round(r["o"], 4)) for r in g.iter_rows(named=True)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    d = pl.read_parquet(f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet").filter(pl.col("close").is_not_null()).sort("date")
    dates = d["date"].to_list()
    close = np.round(d["close"].to_numpy().astype(float), 4)
    dopen = np.round(d["open"].to_numpy().astype(float), 4)
    mo = minute_open()
    opn = np.array([mo.get(x, dopen[i]) for i, x in enumerate(dates)])
    whole = sum(1 for x in dates if x in mo)
    start = dt.date.fromisoformat(a.start) if a.start else None
    end = dt.date.fromisoformat(a.end) if a.end else None
    N = len(dates)
    idx = [i for i in range(N) if (start is None or dates[i] >= start) and (end is None or dates[i] <= end)]

    sel = []
    for i in range(N):
        if i < 4:
            continue
        lower3 = all(r6(close[j]) < r6(close[j - 1]) for j in (i - 1, i - 2, i - 3))
        gap = (opn[i] / close[i - 1] - 1) * 100
        if lower3 and r6(gap) <= r6(-0.5):
            sel.append(i)
    inper = set(idx)
    sel = [i for i in sel if i in inper]

    a_k = sum(1 for i in sel if r6(close[i]) > r6(opn[i]))
    a_n = len(sel)
    a_ret = [(close[i] / opn[i] - 1) * 100 for i in sel]
    b = [i for i in sel if i + 5 < N]
    b_k = sum(1 for i in b if r6(close[i + 5]) > r6(close[i]))
    b_ret = [(close[i + 5] / close[i] - 1) * 100 for i in b]
    alt_k = sum(1 for i in b if r6(close[i + 5]) > r6(opn[i]))
    alt_ret = [(close[i + 5] / opn[i] - 1) * 100 for i in b]
    # daily-record open throughout (not the minute-bar open), for comparison
    seld = [i for i in idx if i >= 4 and all(r6(close[j]) < r6(close[j - 1]) for j in (i - 1, i - 2, i - 3))
            and r6((dopen[i] / close[i - 1] - 1) * 100) <= r6(-0.5)]
    bd = [i for i in seld if i + 5 < N]

    pct = lambda k, n: (100.0 * k / n) if n else None
    mean = lambda v: float(np.mean(v)) if v else None
    out = {
        "what": "IWM sessions that follow three consecutive lower closes and open at least 0.5% below the previous close: "
                "(a) share closing above their own open; (b) share whose close 5 sessions later is above that session's close.",
        "period": [str(dates[idx[0]]), str(dates[idx[-1]])] if idx else [None, None],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": len(sel),
        "figures": {
            "setup_days": len(sel),
            "a_closed_above_open_count": a_k,
            "a_n": a_n,
            "a_closed_above_open_percent": pct(a_k, a_n),
            "a_mean_open_to_close_percent": mean(a_ret),
            "b_higher_5_days_later_count": b_k,
            "b_n": len(b),
            "b_higher_5_days_later_percent": pct(b_k, len(b)),
            "b_mean_5_day_change_percent": mean(b_ret),
            "b_median_5_day_change_percent": float(np.median(b_ret)) if b_ret else None,
            "b_no_value_too_recent": len(sel) - len(b),
        },
        "alternatives": {
            "five-day outcome measured from the fourth day's open": {"figures": {
                "count": alt_k, "n": len(b), "percent": pct(alt_k, len(b)), "mean_change_percent": mean(alt_ret)}},
            "daily-record open used on every session (not the first minute bar's open)": {"figures": {
                "setup_days": len(seld),
                "a_closed_above_open_count": sum(1 for i in seld if r6(close[i]) > r6(dopen[i])),
                "a_closed_above_open_percent": pct(sum(1 for i in seld if r6(close[i]) > r6(dopen[i])), len(seld)),
                "b_higher_5_days_later_count": sum(1 for i in bd if r6(close[i + 5]) > r6(close[i])),
                "b_n": len(bd),
                "b_higher_5_days_later_percent": pct(sum(1 for i in bd if r6(close[i + 5]) > r6(close[i])), len(bd))}},
        },
        "conventions": [
            "prices rounded to 4 decimals, compared at 6 decimals",
            "open = first one-minute bar's open on whole minute sessions (2016 on, %d sessions), else the daily record's open" % whole,
            "three lower closes = closes of sessions i-3, i-2, i-1 each strictly below the close before it",
            "gap: (open / previous close - 1) * 100 <= -0.5",
            "(a) close strictly above open; (b) close 5 sessions later strictly above the setup day's close; setups without 5 later sessions are left out of (b)",
            "close = daily record's close",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
