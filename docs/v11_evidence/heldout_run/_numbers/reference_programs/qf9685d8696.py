"""Reference: SPY, last five years up to the newest stored day: mean (and median) daily range (high - low) / open * 100
per weekday, and the weekday with the largest mean."""
import argparse
import datetime as dt
import json
import os

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "SPY"
NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]


def r4(a):
    return np.round(np.asarray(a, dtype=float), 4)


def years_back(d, n):
    try:
        return d.replace(year=d.year - n)
    except ValueError:  # 29 February
        return d.replace(year=d.year - n, day=28)


def minute_ohl(dates, closes):
    """open/high/low of whole minute sessions by section 3 (first bar open; highest high / lowest low with the close)."""
    res = {}
    years = sorted({x.year for x in dates})
    files = [f"{DATA}/alpaca/{SYM}/underlying/trade/1m/v1/data/{y}.parquet" for y in years]
    files = [f for f in files if os.path.exists(f)]
    if not files:
        return res
    m = pl.concat([pl.read_parquet(f) for f in files]).drop_nulls(["open", "high", "low", "close"])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(ny.dt.date().alias("d"), (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
    m = m.filter(pl.col("d").is_in(dates) & (pl.col("m") >= 570) & (pl.col("m") < 960)).sort("ts")
    for c in ("open", "high", "low"):
        m = m.with_columns(pl.Series(c, r4(m[c].to_numpy())))
    for (day,), g in m.group_by(["d"], maintain_order=True):
        mm = g["m"].to_numpy()
        C = 780 if mm.max() < 780 else 960  # early close inferred from no bar at/after 13:00
        sel = mm < C
        mm = mm[sel]
        if not (mm.min() <= 585 and mm.max() + 1 >= C - 15):
            continue
        c = closes[day]
        res[day] = (g["open"].to_numpy()[sel][0], max(g["high"].to_numpy()[sel].max(), c), min(g["low"].to_numpy()[sel].min(), c))
    return res


def by_weekday(rows):
    out = {}
    best = None
    for w in range(1, 6):
        v = [r for (dd, r) in rows if dd.isoweekday() == w]
        mean = float(np.mean(v)) if v else None
        out[NAMES[w - 1]] = (len(v), mean, float(np.median(v)) if v else None)
        if mean is not None and (best is None or mean > out[NAMES[best - 1]][1]):
            best = w
    return out, best


def figs_of(rows):
    wd, best = by_weekday(rows)
    f = {}
    for nm, (n, mean, med) in wd.items():
        f[f"{nm}_n"] = n
        f[f"{nm}_mean_range_pct_of_open"] = round(mean, 6) if mean is not None else None
        f[f"{nm}_median_range_pct_of_open"] = round(med, 6) if med is not None else None
    f["largest_mean_weekday_isoweekday"] = best
    f["largest_mean_range_pct"] = round(wd[NAMES[best - 1]][1], 6) if best else None
    meds = [(v[2], i + 1) for i, v in enumerate(wd.values()) if v[2] is not None]
    f["largest_median_weekday_isoweekday"] = max(meds)[1] if meds else None
    return f


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    d = pl.read_parquet(f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet").filter(pl.col("close").is_not_null()).sort("date")
    for c in ("open", "high", "low", "close"):
        d = d.with_columns(pl.Series(c, r4(d[c].to_numpy())))
    newest = d["date"].max()
    if a.start or a.end:
        start = dt.date.fromisoformat(a.start) if a.start else None
        end = dt.date.fromisoformat(a.end) if a.end else None
        per = d.filter((pl.col("date") >= start) if start else pl.lit(True)).filter((pl.col("date") <= end) if end else pl.lit(True))
    else:
        per = d.filter(pl.col("date") > years_back(newest, 5))
    dates = per["date"].to_list()
    closes = dict(zip(dates, per["close"].to_list()))
    mins = minute_ohl(dates, closes)

    conv_rows, daily_rows = [], []
    for dd, o, h, l in zip(dates, per["open"].to_list(), per["high"].to_list(), per["low"].to_list()):
        if o is not None and h is not None and l is not None and o != 0:
            daily_rows.append((dd, (h - l) / o * 100))
        if dd in mins:
            o2, h2, l2 = mins[dd]
        else:
            o2, h2, l2 = o, h, l
        if o2 is not None and h2 is not None and l2 is not None and o2 != 0:
            conv_rows.append((dd, (h2 - l2) / o2 * 100))

    alts = {"Daily record open/high/low (not minute-derived)": {"figures": figs_of(daily_rows)}}
    if not (a.start or a.end):
        full = d.filter((pl.col("date") >= dt.date(newest.year - 5, 1, 1)) & (pl.col("date") <= dt.date(newest.year - 1, 12, 31)))
        fd = full["date"].to_list()
        fm = minute_ohl(fd, dict(zip(fd, full["close"].to_list())))
        rows = []
        for dd, o, h, l in zip(fd, full["open"].to_list(), full["high"].to_list(), full["low"].to_list()):
            o2, h2, l2 = fm.get(dd, (o, h, l))
            rows.append((dd, (h2 - l2) / o2 * 100))
        alts[f"Last five full calendar years {newest.year - 5}-{newest.year - 1}"] = {"figures": figs_of(rows)}

    out = {
        "what": "SPY: mean (and median) of (high - low) / open * 100 per weekday over the sessions of the last five years up to the newest stored day; the weekday with the largest mean (1 = Monday ... 5 = Friday).",
        "period": [str(dates[0]) if dates else None, str(dates[-1]) if dates else None],
        "sessions_in_period": len(dates),
        "sessions_meeting_conditions": len(conv_rows),
        "figures": figs_of(conv_rows),
        "alternatives": alts,
        "conventions": [
            "default period: sessions dated after the newest stored date minus five calendar years",
            "open/high/low per the published convention: on whole minute sessions open = first bar's open, high/low = highest bar high / lowest bar low together with the daily close; else the daily record (the author said 'daily prices'; the daily-record version is given as an alternative)",
            "prices rounded to 4 decimals; weekday from the session date",
            f"sessions with minute-derived values: {len(mins)}",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
