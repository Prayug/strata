"""Reference: IWM daily 2010-2025, range_pct = (high - low) / open * 100 per session, grouped by weekday: mean, median,
count. Which weekday has the smallest typical range?

Main figures from the daily record (the author asks for daily data / regular daily bars). The tool's convention
(open, high, low from the one-minute bars on a whole minute session) is given as an alternative."""
import argparse
import datetime as dt
import json
from pathlib import Path

import numpy as np
import polars as pl

SYM = "IWM"
DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
DAILY = f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet"
MIN_DIR = f"{DATA}/alpaca/{SYM}/underlying/trade/1m/v1/data"
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]


def r4(a):
    return np.round(np.asarray(a, dtype=float), 4)


def close_minute(d: dt.date) -> int:
    nov1 = dt.date(d.year, 11, 1)
    first_thu = nov1 + dt.timedelta(days=(3 - nov1.weekday()) % 7)
    if d == first_thu + dt.timedelta(days=22):
        return 780
    if d.month == 12 and d.day == 24 and d.weekday() < 5:
        return 780
    if d.month == 7 and d.day == 3 and d.weekday() < 4:
        return 780
    return 960


def minute_sessions(first: dt.date, last: dt.date) -> dict:
    """date -> (open, high, low) of the whole minute sessions (PLAN_CALCULATION section 1); high/low before the close."""
    frames = []
    for y in range(first.year, last.year + 1):
        p = Path(f"{MIN_DIR}/{y}.parquet")
        if p.exists():
            frames.append(pl.read_parquet(p))
    if not frames:
        return {}
    m = pl.concat(frames).drop_nulls(["open", "high", "low", "close"])
    m = m.with_columns([pl.Series(c, r4(m[c].to_numpy())) for c in ("open", "high", "low", "close")])
    m = m.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
    m = m.with_columns(pl.col("ny").dt.date().alias("d"), (pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("m"))
    m = m.filter((pl.col("d") >= first) & (pl.col("d") <= last))
    dates = m.select("d").unique()["d"].to_list()
    cm = pl.DataFrame({"d": dates, "C": [close_minute(x) for x in dates]}, schema={"d": pl.Date, "C": pl.Int32})
    m = m.join(cm, on="d").filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort("ts")
    g = m.group_by("d").agg(pl.col("m").first().alias("m0"), pl.col("m").last().alias("m1"), pl.col("open").first().alias("o"),
                            pl.col("high").max().alias("h"), pl.col("low").min().alias("l"), pl.col("C").first())
    g = g.filter((pl.col("m0") <= 585) & (pl.col("m1") + 1 >= pl.col("C") - 15))
    return {d: (o, h, l) for d, o, h, l in zip(g["d"].to_list(), g["o"].to_list(), g["h"].to_list(), g["l"].to_list())}


def by_weekday(dates, rng):
    out = {}
    for w, name in enumerate(DAYS):
        v = np.array([x for d, x in zip(dates, rng) if d.weekday() == w and x is not None and np.isfinite(x)])
        out[f"{name} count"] = int(v.size)
        out[f"{name} mean range %"] = round(float(v.mean()), 6) if v.size else None
        out[f"{name} median range %"] = round(float(np.median(v)), 6) if v.size else None
    means = {n: out[f"{n} mean range %"] for n in DAYS if out[f"{n} mean range %"] is not None}
    meds = {n: out[f"{n} median range %"] for n in DAYS if out[f"{n} median range %"] is not None}
    out["Monday has the smallest mean (1 yes, 0 no)"] = int(bool(means) and min(means, key=means.get) == "Monday")
    out["Monday has the smallest median (1 yes, 0 no)"] = int(bool(meds) and min(meds, key=meds.get) == "Monday")
    out["weekday with smallest mean (1=Monday..5=Friday)"] = DAYS.index(min(means, key=means.get)) + 1 if means else None
    out["weekday with smallest median (1=Monday..5=Friday)"] = DAYS.index(min(meds, key=meds.get)) + 1 if meds else None
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    lo = dt.date.fromisoformat(a.start) if a.start else dt.date(2010, 1, 1)
    hi = dt.date.fromisoformat(a.end) if a.end else dt.date(2025, 12, 31)
    D = pl.read_parquet(DAILY).drop_nulls(["close"]).sort("date").filter((pl.col("date") >= lo) & (pl.col("date") <= hi))
    if D.height == 0:
        raise SystemExit("no session in the period")
    dates = D["date"].to_list()
    o, h, l, c = (r4(D[k].to_numpy()) for k in ("open", "high", "low", "close"))
    rng = [float((h[i] - l[i]) / o[i] * 100) if o[i] else None for i in range(len(dates))]
    main_f = by_weekday(dates, rng)

    ms = minute_sessions(dates[0], dates[-1])
    rng2 = []
    nm = 0
    for i, d in enumerate(dates):
        if d in ms:
            nm += 1
            oo, hh, ll = ms[d]
            hh, ll = max(hh, c[i]), min(ll, c[i])
        else:
            oo, hh, ll = o[i], h[i], l[i]
        rng2.append(float((hh - ll) / oo * 100) if oo else None)
    alt_f = by_weekday(dates, rng2)
    alt_f["sessions using one-minute bars"] = nm

    res = {
        "what": f"{SYM}: daily range (high - low) / open * 100 per session, mean, median and count by weekday",
        "period": [dates[0].isoformat(), dates[-1].isoformat()],
        "sessions_in_period": len(dates),
        "sessions_meeting_conditions": sum(1 for x in rng if x is not None),
        "figures": main_f,
        "alternatives": {"tool convention: open/high/low from the one-minute bars on whole minute sessions (2016 on), the daily record before": {"figures": alt_f}},
        "conventions": [
            "daily record open, high, low rounded to 4 decimals (numpy.round)",
            "the author asks for daily data, so open/high/low come from the daily record on every session; this departs from the tool's convention (first bar's open, bar high/low with the close on whole minute sessions), which is given as an alternative",
            "default period: calendar years 2010 through 2025 inclusive; weekday of the session's date",
            "median: numpy median (mean of the two middle values for an even count)",
        ],
    }
    print(json.dumps(res))


if __name__ == "__main__":
    main()
