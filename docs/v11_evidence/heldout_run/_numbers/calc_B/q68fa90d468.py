"""Reference: SPY, share of sessions whose close is strictly above the same session's open, with n.

Conventions (PLAN_CALCULATION sections 1-5): prices rounded to 4 decimals on load, compared at 6 decimals;
`open` is the first one-minute bar's open on a whole minute session (sessions from 2016 on), else the daily record's
open; `close` is the daily record's close. The figure with the daily record's open on every session is reported too.
"""
import argparse
import datetime as dt
import glob
import json

import numpy as np
import polars as pl

SYM = "SPY"
DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
DAILY = f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet"
MINUTES = f"{DATA}/alpaca/{SYM}/underlying/trade/1m/v1/data/*.parquet"


def thanksgiving_friday(year):
    d = dt.date(year, 11, 1)
    first_thu = d + dt.timedelta(days=(3 - d.weekday()) % 7)
    return first_thu + dt.timedelta(days=22)


def close_minute(d):
    """960, or 780 on an early close (day after Thanksgiving, Dec 24, Jul 3 when they are sessions)."""
    if d == thanksgiving_friday(d.year) or (d.month == 12 and d.day == 24) or (d.month == 7 and d.day == 3):
        return 780
    return 960


def load_daily():
    d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    return d.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")])


def minute_opens():
    """{date: first bar open} for whole minute sessions."""
    files = sorted(glob.glob(MINUTES))
    if not files:
        return {}
    m = pl.concat([pl.read_parquet(f) for f in files])
    m = m.drop_nulls(["open", "high", "low", "close"])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(
        ny.dt.date().alias("d"),
        (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"),
    ).sort("ts")
    out = {}
    for (d,), g in m.group_by(["d"]):
        C = close_minute(d)
        g = g.filter((pl.col("m") >= 570) & (pl.col("m") < C)).sort("m")
        if g.height == 0:
            continue
        if g["m"][0] <= 585 and g["m"][-1] + 1 >= C - 15:
            out[d] = float(np.round(g["open"][0], 4))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    d = load_daily()
    if a.start:
        d = d.filter(pl.col("date") >= dt.date.fromisoformat(a.start))
    if a.end:
        d = d.filter(pl.col("date") <= dt.date.fromisoformat(a.end))
    mo = minute_opens()
    n = up = eq = down = 0
    n_d = up_d = eq_d = 0
    whole = 0
    for date, o_daily, c in zip(d["date"], d["open"], d["close"]):
        o = mo.get(date)
        if o is not None:
            whole += 1
        else:
            o = o_daily
        if o is not None and c is not None:
            n += 1
            ro, rc = np.round(o, 6), np.round(c, 6)
            if rc > ro:
                up += 1
            elif rc == ro:
                eq += 1
            else:
                down += 1
        if o_daily is not None and c is not None:
            n_d += 1
            ro, rc = np.round(o_daily, 6), np.round(c, 6)
            if rc > ro:
                up_d += 1
            elif rc == ro:
                eq_d += 1
    res = {
        "what": f"{SYM}: share of sessions in the period whose close is strictly above that session's open, and the number of sessions counted.",
        "period": [str(d["date"][0]), str(d["date"][-1])] if d.height else [None, None],
        "sessions_in_period": d.height,
        "sessions_meeting_conditions": up,
        "figures": {
            "sessions_counted_n": n,
            "sessions_close_above_open": up,
            "percent_close_above_open": 100.0 * up / n if n else None,
            "sessions_close_equal_open": eq,
            "sessions_close_below_open": down,
            "percent_close_equal_open": 100.0 * eq / n if n else None,
        },
        "alternatives": {
            "close equal to open shown as a separate bucket": {
                "figures": {"above": up, "equal": eq, "below": down, "n": n,
                            "percent_above": 100.0 * up / n if n else None,
                            "percent_equal": 100.0 * eq / n if n else None,
                            "percent_below": 100.0 * down / n if n else None}},
            "open taken from the daily record on every session (not the first minute bar)": {
                "figures": {"n": n_d, "above": up_d, "equal": eq_d,
                            "percent_above": 100.0 * up_d / n_d if n_d else None}},
        },
        "conventions": [
            "open = first one-minute bar's open on a whole minute session (from 2016-01-04), else the daily record's open; close = daily record's close",
            f"whole minute sessions in the period: {whole}; early closes at 13:00 on the day after Thanksgiving, Dec 24 and Jul 3",
            "prices rounded to 4 decimals on load; compared after rounding to 6 decimals",
            "strictly above: a close equal to the open is not counted as above; n is every session in the period",
        ],
    }
    print(json.dumps(res))


if __name__ == "__main__":
    main()
