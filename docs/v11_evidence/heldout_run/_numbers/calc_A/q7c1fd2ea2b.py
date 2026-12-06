"""Reference: SPY 2008 to now, sessions whose previous session's VIX close is above 25: per weekday, the mean
open-to-close move in percent and the share of sessions closing above the open. Reads only the stored price files."""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "SPY"
DEFAULT_START = dt.date(2008, 1, 1)
WD = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]


def r6(x):
    return float(np.round(x, 6))


def early_closes(y0, y1):
    """NYSE 13:00 closes: day after Thanksgiving; July 3 and Dec 24 when on Mon-Thu (checked against the minute files)."""
    out = set()
    for y in range(y0, y1 + 1):
        thu = [dt.date(y, 11, d) for d in range(1, 31) if dt.date(y, 11, d).weekday() == 3][3]
        out.add(thu + dt.timedelta(1))
        for d in (dt.date(y, 7, 3), dt.date(y, 12, 24)):
            if d.weekday() <= 3:
                out.add(d)
    return out


def minute_opens(sym, years, dates):
    """First bar's open of every whole minute session (per PLAN_CALCULATION section 1)."""
    frames = []
    for y in years:
        try:
            frames.append(pl.read_parquet(f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data/{y}.parquet"))
        except FileNotFoundError:
            pass
    if not frames:
        return {}
    m = pl.concat(frames).drop_nulls(["open", "high", "low", "close"])
    m = m.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
    m = m.with_columns(
        pl.col("ny").dt.date().alias("d"),
        (pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("m"),
        pl.col("open").round(4),
    ).filter(pl.col("d").is_in(list(dates)))
    E = early_closes(min(years), max(years))
    m = m.with_columns(pl.when(pl.col("d").is_in(list(E))).then(780).otherwise(960).alias("C"))
    m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort("ts")
    g = m.group_by("d").agg(pl.col("m").first().alias("mn"), pl.col("m").last().alias("mx"),
                            pl.col("C").first(), pl.col("open").first().alias("o"))
    g = g.filter((pl.col("mn") <= 585) & (pl.col("mx") + 1 >= pl.col("C") - 15))
    return dict(zip(g["d"].to_list(), g["o"].to_list()))


def summarize(rows):
    out = {}
    for k, name in enumerate(WD):
        v = [x for (w, x) in rows if w == k]
        n = len(v)
        green = sum(r6(x) > 0 for x in v)
        out[name] = {
            "n": n,
            "mean_open_to_close_pct": round(float(np.mean(v)), 6) if n else None,
            "median_open_to_close_pct": round(float(np.median(v)), 6) if n else None,
            "green_days": int(green),
            "percent_green": round(100 * green / n, 4) if n else None,
        }
    v = [x for (_, x) in rows]
    g = sum(r6(x) > 0 for x in v)
    out["All weekdays"] = {"n": len(v), "mean_open_to_close_pct": round(float(np.mean(v)), 6) if v else None,
                           "green_days": int(g), "percent_green": round(100 * g / len(v), 4) if v else None}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    D = pl.read_parquet(f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet")
    D = D.filter(pl.col("close").is_not_null()).sort("date")
    V = pl.read_parquet(f"{DATA}/cboe/VIX/underlying/index/1d/v1/data/daily.parquet").filter(pl.col("close").is_not_null())
    vix = {d: float(np.round(c, 4)) for d, c in zip(V["date"].to_list(), V["close"].to_list())}
    dates = D["date"].to_list()
    opens = [float(np.round(x, 4)) for x in D["open"].to_list()]
    closes = [float(np.round(x, 4)) for x in D["close"].to_list()]
    N = len(dates)
    start = dt.date.fromisoformat(a.start) if a.start else DEFAULT_START
    end = dt.date.fromisoformat(a.end) if a.end else dates[-1]
    idx = [i for i in range(N) if start <= dates[i] <= end]
    pdates = [dates[i] for i in idx]
    years = sorted({d.year for d in pdates if d.year >= 2016})
    mo = minute_opens(SYM, years, pdates) if years else {}
    main_rows, same_day_rows, daily_open_rows = [], [], []
    sel = 0
    unknown = 0
    for i in idx:
        d = dates[i]
        op = mo.get(d, opens[i])
        move = (closes[i] / op - 1) * 100
        prev_v = vix.get(dates[i - 1]) if i >= 1 else None
        if prev_v is None:
            unknown += 1
        elif r6(prev_v) > 25:
            sel += 1
            main_rows.append((d.weekday(), move))
            daily_open_rows.append((d.weekday(), (closes[i] / opens[i] - 1) * 100))
        sv = vix.get(d)
        if sv is not None and r6(sv) > 25:
            same_day_rows.append((d.weekday(), move))
    print(json.dumps({
        "what": "SPY sessions whose previous SPY session's VIX close is strictly above 25; by weekday, the mean (and median) open-to-close change in percent ((close/open - 1) * 100) and the percent of those sessions closing above the open.",
        "period": [str(pdates[0]), str(pdates[-1])] if pdates else [None, None],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": sel,
        "figures": summarize(main_rows),
        "alternatives": {
            "same day's VIX close above 25 instead of the previous session's": {"figures": summarize(same_day_rows)},
            "open taken from the daily record on every session (not the first one-minute bar's open)": {"figures": summarize(daily_open_rows)},
        },
        "conventions": [
            "the VIX value is the VIX daily row dated the previous SPY session (a VIX row on a market holiday is never used); strictly above 25, compared at 6 decimals",
            "open = first one-minute bar's open on whole minute sessions (2016 on), else the daily record's open; close = daily record close; prices rounded to 4 decimals",
            "green = close strictly above the open",
            "sessions with no VIX row for the previous session: " + str(unknown) + " (not evaluable)",
            "default period 2008-01-01 to the last stored session",
        ],
    }))


if __name__ == "__main__":
    main()
