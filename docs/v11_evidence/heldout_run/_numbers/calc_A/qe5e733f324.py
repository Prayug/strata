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
    s, e = args("2016-01-01", None)
    D = daily("QQQ")
    dates = D["date"]
    years = sorted({d.year for d in dates if in_period(d, s, e)})
    M = minutes("QQQ", years)
    idx = [i for i, d in enumerate(dates) if in_period(d, s, e)]
    sel = []
    sel_level = 0
    hits = []
    for i in idx:
        if i == 0:
            continue
        d = dates[i]
        o = M[d]["open"][0] if d in M else D["open"][i]
        pc = D["close"][i - 1]
        c = D["close"][i]
        if np.isnan(o) or np.isnan(pc) or pc == 0:
            continue
        pct = (o / pc - 1) * 100
        if r6(o) <= r6(np.round(pc * 0.99, 4)):
            sel_level += 1
        if r6(pct) <= -1:
            sel.append(d)
            if r6(c) > r6(o):
                hits.append(d)
    n, k = len(sel), len(hits)
    print(json.dumps({
        "what": "QQQ sessions whose open is at least 1% below the previous session's close: share whose close is above that session's open",
        "period": [str(dates[idx[0]]), str(dates[idx[-1]])] if idx else [None, None],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": n,
        "figures": {"gap_down_days": n, "closed_above_open": k, "closed_at_or_below_open": n - k,
                    "percent_closed_above_open": (100 * k / n) if n else None},
        "alternatives": {},
        "conventions": [
            "open = first one-minute bar's open (09:30) on whole minute sessions, else the daily open; close = daily close",
            "gap = (open / previous daily close - 1) * 100 <= -1, compared after rounding to 6 decimals",
            f"as a level (open <= round(prev close * 0.99, 4)) the gap-down count is {sel_level}",
            "prices rounded to 4 decimals on load; 'above the open' is strict (close > open)",
            "default period 2016-01-01 to the end of the stored history",
        ],
    }))


if __name__ == "__main__":
    main()
