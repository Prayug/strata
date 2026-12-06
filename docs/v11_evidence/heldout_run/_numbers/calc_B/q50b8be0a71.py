"""Reference for q50b8be0a71: IWM, each session's close as a start; (a) did the low of the next 15 sessions reach 5%
below it, (b) was the close 15 sessions later at least 5% below it."""
import argparse
import glob
import json
from datetime import date

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "IWM"
H = 15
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


def minute_lows(sym):
    """{date: lowest bar low} on whole minute sessions."""
    files = sorted(glob.glob(f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data/*.parquet"))
    df = pl.concat([pl.read_parquet(f) for f in files]).drop_nulls(["open", "high", "low", "close"])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    df = df.with_columns(ny.dt.date().alias("d"),
                         (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
    df = df.with_columns(pl.when(pl.col("d").is_in(list(EARLY))).then(780).otherwise(960).alias("C"))
    df = df.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).with_columns(pl.col("low").round(4))
    g = df.group_by("d").agg(pl.col("m").min().alias("a"), pl.col("m").max().alias("b"), pl.col("C").first(),
                             pl.col("low").min().alias("mlow"))
    g = g.filter((pl.col("a") <= 585) & (pl.col("b") + 1 >= pl.col("C") - 15))
    return dict(zip(g["d"].to_list(), g["mlow"].to_list()))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = date.fromisoformat(a.start) if a.start else None
    end = date.fromisoformat(a.end) if a.end else None

    d = load_daily(SYM)
    dates = d["date"].to_list()
    close = np.array(d["close"].to_list(), dtype=float)
    dlow = d["low"].to_list()
    ml = minute_lows(SYM)
    # session low by the convention: whole minute session -> min(bar lows, close); else daily low
    low = np.array([min(ml[x], c) if x in ml else lo for x, lo, c in zip(dates, dlow, close)], dtype=float)
    low_daily = np.array(dlow, dtype=float)
    N = len(dates)
    period = [i for i, x in enumerate(dates) if (start is None or x >= start) and (end is None or x <= end)]
    evaluable = [i for i in period if i + H < N]
    notev = len(period) - len(evaluable)

    def count(idx, lowarr, use_close_for_touch=False):
        ta = tb = 0
        for i in idx:
            lvl = np.round(close[i] * 0.95, 4)
            w = close[i + 1:i + H + 1] if use_close_for_touch else lowarr[i + 1:i + H + 1]
            if r6(w.min()) <= r6(lvl):
                ta += 1
            if r6(close[i + H]) <= r6(lvl):
                tb += 1
        n = len(idx)
        return {"n": n, "touched 5% below (k)": ta, "touched percent": 100 * ta / n if n else None,
                "closed 5% below on day 15 (k)": tb, "day-15 close percent": 100 * tb / n if n else None}

    main_f = count(evaluable, low)
    alt_close = count(evaluable, low, use_close_for_touch=True)
    nonover = evaluable[::H]
    alt_nonover = count(nonover, low)
    alt_daily = count(evaluable, low_daily)
    pd_ = [dates[i] for i in period]
    out = {
        "what": "IWM: over starting sessions in the period, share whose lowest low of the next 15 sessions is at or "
                "below 95% of the starting close, and share whose close 15 sessions later is at or below 95% of it.",
        "period": [str(pd_[0]), str(pd_[-1])] if pd_ else [None, None],
        "sessions_in_period": len(period),
        "sessions_meeting_conditions": len(evaluable),
        "figures": {
            "starting sessions with 15 sessions after (n)": main_f["n"],
            "touched 5% below within 15 sessions (k)": main_f["touched 5% below (k)"],
            "touched percent": main_f["touched percent"],
            "15th-session close 5% or more below (k)": main_f["closed 5% below on day 15 (k)"],
            "15th-session close percent": main_f["day-15 close percent"],
            "not evaluable (fewer than 15 sessions after)": notev,
        },
        "alternatives": {
            "touch on daily closes instead of lows": {"figures": alt_close},
            "non-overlapping 15-session windows (every 15th start from the period's first session)": {"figures": alt_nonover},
            "lows from the daily record only (no minute bars)": {"figures": alt_daily},
        },
        "conventions": [
            "Level = starting close * 0.95, rounded to 4 decimals; 'at least 5% below' read as <= (at_or_below), compared at 6 decimals.",
            "Next 15 trading days = sessions i+1 .. i+15 of the daily record; the 15th-day figure uses session i+15's close.",
            "Session low: on whole minute sessions (2016-01-04 on) the lowest one-minute bar low together with the close, else the daily record's low (PLAN_CALCULATION section 3).",
            "Starting sessions in the period with no session i+15 stored are not evaluable and left out; windows may run past the period's end.",
            "IWM's daily history starts 2000-05-26.",
            "Prices rounded to 4 decimals on load.",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
