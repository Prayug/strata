"""Reference: SPY average daily range (high - low) / open in percent, per weekday, over the last five years."""
import argparse
import datetime as dt
import json
import os

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
DAILY = DATA + "/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet"
MIN_DIR = DATA + "/alpaca/SPY/underlying/trade/1m/v1/data"
# NYSE early closes (13:00) from 2016 on; checked against the minute files (every one ends at 12:59 there).
EARLY = {dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03",
    "2019-11-29", "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03",
    "2023-11-24", "2024-07-03", "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24",
    "2026-11-27", "2026-12-24", "2027-11-26", "2027-12-24"]}
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]


def minute_ohl(dates_needed):
    """open/high/low from minute bars for whole minute sessions among dates_needed (high/low include the close later)."""
    years = sorted({d.year for d in dates_needed})
    frames = []
    for y in years:
        p = f"{MIN_DIR}/{y}.parquet"
        if os.path.exists(p):
            frames.append(pl.read_parquet(p))
    if not frames:
        return {}
    m = pl.concat(frames).drop_nulls(["open", "high", "low", "close"])
    m = m.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
    m = m.with_columns(pl.col("ny").dt.date().alias("d"),
                       (pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("m"))
    m = m.filter(pl.col("d").is_in(list(dates_needed)))
    m = m.with_columns(pl.when(pl.col("d").is_in(list(EARLY))).then(780).otherwise(960).alias("C"))
    m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort("ts")
    g = m.group_by("d").agg(pl.col("m").min().alias("f"), pl.col("m").max().alias("l"), pl.col("C").first(),
                            pl.col("open").first().alias("o"), pl.col("high").max().alias("h"), pl.col("low").min().alias("lo"))
    g = g.filter((pl.col("f") <= 585) & (pl.col("l") + 1 >= pl.col("C") - 15))
    return {r["d"]: (round(r["o"], 4), round(r["h"], 4), round(r["lo"], 4)) for r in g.iter_rows(named=True)}


def by_weekday(rows):
    res = {}
    for k, name in enumerate(DAYS, start=1):
        v = np.array([r for wd, r in rows if wd == k], dtype=float)
        res[name] = {"n": int(len(v)), "mean_pct": float(v.mean()) if len(v) else None,
                     "median_pct": float(np.median(v)) if len(v) else None}
    return res


def compute(d, idx, mins, use_minutes):
    rows = []
    for i in idx:
        r = d[i]
        o, h, lo, c = (float(np.round(r[k], 4)) for k in ("open", "high", "low", "close"))
        if use_minutes and r["date"] in mins:
            mo, mh, ml = (float(np.round(x, 4)) for x in mins[r["date"]])
            o, h, lo = mo, max(mh, c), min(ml, c)
        if o == 0:
            continue
        rows.append((r["date"].isoweekday(), (h - lo) / o * 100.0))
    return by_weekday(rows), len(rows)


def flat(res, prefix=""):
    f = {}
    for name, s in res.items():
        f[f"{prefix}{name}_mean_range_pct"] = s["mean_pct"]
        f[f"{prefix}{name}_median_range_pct"] = s["median_pct"]
        f[f"{prefix}{name}_n"] = s["n"]
    best = max((s["mean_pct"], name) for name, s in res.items() if s["mean_pct"] is not None)
    bestmed = max((s["median_pct"], name) for name, s in res.items() if s["median_pct"] is not None)
    f[f"{prefix}largest_by_mean"] = best[1]
    f[f"{prefix}largest_by_median"] = bestmed[1]
    return f


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    dd = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    d = dd.to_dicts()
    last = d[-1]["date"]
    default = not a.start and not a.end
    if a.start or a.end:
        start = dt.date.fromisoformat(a.start) if a.start else None
        end = dt.date.fromisoformat(a.end) if a.end else None
    else:
        end = last
        try:
            five = last.replace(year=last.year - 5)
        except ValueError:
            five = last.replace(year=last.year - 5, day=28)
        start = five + dt.timedelta(days=1)
    idx = [i for i in range(len(d)) if (start is None or d[i]["date"] >= start) and (end is None or d[i]["date"] <= end)]
    alt_idx = []
    if default:
        cy0, cy1 = dt.date(last.year - 5, 1, 1), dt.date(last.year - 1, 12, 31)
        alt_idx = [i for i in range(len(d)) if cy0 <= d[i]["date"] <= cy1]
    need = {d[i]["date"] for i in idx + alt_idx if d[i]["date"] >= dt.date(2016, 1, 1)}
    mins = minute_ohl(need)

    res, nval = compute(d, idx, mins, True)
    res_daily, _ = compute(d, idx, mins, False)
    alts = {"daily record open/high/low on every session (no minute bars)": {"figures": flat(res_daily)}}
    if default:
        res_cy, _ = compute(d, alt_idx, mins, True)
        alts[f"last five full calendar years ({last.year - 5}-{last.year - 1})"] = {"figures": flat(res_cy)}
    out = {
        "what": "SPY: daily range (high - low) / open * 100 for each session, averaged (mean, also median) per weekday; the weekday with the largest average range.",
        "period": [str(d[idx[0]]["date"]), str(d[idx[-1]]["date"])] if idx else [None, None],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": nval,
        "whole_minute_sessions_in_period": sum(1 for i in idx if d[i]["date"] in mins),
        "figures": flat(res),
        "alternatives": alts,
        "conventions": [
            "default period: the five years up to the last stored session (sessions dated after the same calendar date five years earlier)",
            "open, high, low per the published convention: on a whole minute session the first regular-session bar's open and the highest bar high / lowest bar low together with the session's close; otherwise the daily record's values (the daily-record-only result is given as an alternative)",
            "prices rounded to 4 decimals; early closes at 13:00 taken from a fixed NYSE list",
            "largest weekday decided by the mean range; median also reported",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
