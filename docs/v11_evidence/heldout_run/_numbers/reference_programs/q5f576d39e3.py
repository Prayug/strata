import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"


def args(default_start=None, default_end=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default=default_start)
    ap.add_argument("--end", default=default_end)
    a = ap.parse_args()
    s = dt.date.fromisoformat(a.start) if a.start else None
    e = dt.date.fromisoformat(a.end) if a.end else None
    return s, e


def r4(x):
    return np.round(np.asarray(x, dtype=float), 4)


def r6(x):
    return np.round(np.asarray(x, dtype=float), 6)


def daily(sym):
    p = f"{DATA}/yahoo/{sym}/underlying/trade/1d/v1/data/daily.parquet"
    d = pl.read_parquet(p).filter(pl.col("close").is_not_null()).sort("date")
    out = {"date": d["date"].to_list()}
    for c in ("open", "high", "low", "close"):
        out[c] = r4(d[c].cast(pl.Float64).fill_null(np.nan).to_numpy())
    return out


def vix():
    p = f"{DATA}/cboe/VIX/underlying/index/1d/v1/data/daily.parquet"
    d = pl.read_parquet(p).sort("date")
    res = {}
    for row in d.iter_rows(named=True):
        res[row["date"]] = {c: (None if row[c] is None else float(np.round(row[c], 4))) for c in ("open", "high", "low", "close")}
    return res


def _nth_weekday(y, m, wd, n):
    d = dt.date(y, m, 1)
    while d.weekday() != wd:
        d += dt.timedelta(1)
    return d + dt.timedelta(7 * (n - 1))


def early_close(d):
    """NYSE 13:00 closes: day after Thanksgiving; July 3 when July 4 is Tue-Fri; Dec 24 Mon-Thu."""
    if d == _nth_weekday(d.year, 11, 3, 4) + dt.timedelta(1):
        return True
    if d.month == 7 and d.day == 3 and d.weekday() <= 3:
        return True
    if d.month == 12 and d.day == 24 and d.weekday() <= 3:
        return True
    return False


def close_minute(d):
    return 780 if early_close(d) else 960


def minutes(sym, years):
    """Whole minute sessions only: date -> (m array, open, high, low, close arrays), rounded to 4 decimals."""
    import os
    frames = []
    for y in years:
        p = f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data/{y}.parquet"
        if os.path.exists(p):
            frames.append(pl.read_parquet(p))
    if not frames:
        return {}
    m = pl.concat(frames).drop_nulls(["open", "high", "low", "close"])
    m = m.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
    m = m.with_columns(
        pl.col("ny").dt.date().alias("d"),
        (pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("m"),
    ).sort("ts")
    out = {}
    for (d,), g in m.group_by(["d"]):
        C = close_minute(d)
        mm = g["m"].to_numpy()
        keep = (mm >= 570) & (mm < C)
        if not keep.any():
            continue
        mm = mm[keep]
        if not (mm[0] <= 585 and mm[-1] + 1 >= C - 15):
            continue
        out[d] = {
            "m": mm,
            "open": r4(g["open"].to_numpy()[keep]),
            "high": r4(g["high"].to_numpy()[keep]),
            "low": r4(g["low"].to_numpy()[keep]),
            "close": r4(g["close"].to_numpy()[keep]),
            "C": C,
        }
    return out


def in_period(d, s, e):
    return (s is None or d >= s) and (e is None or d <= e)


def main():
    s, e = args(None, None)
    D = daily("QQQ")
    dates = D["date"]
    idx = [i for i, d in enumerate(dates) if in_period(d, s, e)]
    years = sorted({dates[i + 1].year for i in idx if i + 1 < len(dates) and dates[i + 1].year >= 2016})
    M = minutes("QQQ", years)
    sel, up, chg, oc, no_next = [], 0, [], [], 0
    for i in idx:
        if i == 0:
            continue
        c0, c1 = D["close"][i - 1], D["close"][i]
        if c0 == 0 or np.isnan(c0) or np.isnan(c1):
            continue
        if not (r6((c1 / c0 - 1) * 100) <= -2):
            continue
        if i + 1 >= len(dates):
            no_next += 1
            continue
        sel.append(dates[i])
        c2 = D["close"][i + 1]
        if r6(c2) > r6(c1):
            up += 1
        chg.append((c2 / c1 - 1) * 100)
        dn = dates[i + 1]
        o2 = M[dn]["open"][0] if dn in M else D["open"][i + 1]
        if not np.isnan(o2) and o2 != 0:
            oc.append((c2 / o2 - 1) * 100)
    n = len(sel)
    chg = np.array(chg)
    oc = np.array(oc)
    print(json.dumps({
        "what": "QQQ sessions closing down 2% or more from the previous close: share of next sessions closing above the down day's close, and mean next-day close-to-close change in percent",
        "period": [str(dates[idx[0]]), str(dates[idx[-1]])] if idx else [None, None],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": n,
        "figures": {"down_2pct_days_with_next_day": n, "next_day_up": up, "next_day_not_up": n - up,
                    "percent_next_day_up": (100 * up / n) if n else None,
                    "mean_next_day_change_pct": float(chg.mean()) if n else None,
                    "down_days_without_next_session": no_next},
        "alternatives": {
            "median next-day close-to-close change": {"figures": {"median_next_day_change_pct": float(np.median(chg)) if n else None}},
            "next-day open-to-close change": {"figures": {
                "n": int(len(oc)),
                "mean_next_day_open_to_close_pct": float(oc.mean()) if len(oc) else None,
                "median_next_day_open_to_close_pct": float(np.median(oc)) if len(oc) else None,
                "percent_next_day_close_above_open": float(100 * (r6(oc) > 0).mean()) if len(oc) else None}},
        },
        "conventions": [
            "daily closes rounded to 4 decimals; down day: (close / previous close - 1) * 100 <= -2, rounded to 6 decimals",
            "next day up: next close > down day's close (strict)",
            "a down day on the last stored session has no next day and is left out",
            "next-day open (alternative only) = first one-minute bar's open on whole minute sessions, else daily open",
            "default period: the whole stored QQQ daily history (from 1999-03-10)",
        ],
    }))


if __name__ == "__main__":
    main()
