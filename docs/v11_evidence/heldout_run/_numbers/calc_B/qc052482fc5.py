"""IWM: distribution of the time of the session low in 30-minute bins, 2016 onward."""
import argparse
import datetime as dt
import glob
import json

import numpy as np
import polars as pl

SYM = "IWM"
DAILY = f"/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet"
MIN_GLOB = f"/Users/prayugsigdel/Coding/strata/data/market/datasets/alpaca/{SYM}/underlying/trade/1m/v1/data/*.parquet"
EARLY = {dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03", "2019-11-29",
    "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03",
    "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27"]}


def r4(x):
    return np.round(np.asarray(x, dtype=float), 4)


def hhmm(t):
    return f"{t // 60:02d}:{t % 60:02d}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(2016, 1, 1)
    end = dt.date.fromisoformat(a.end) if a.end else dt.date(2100, 1, 1)
    d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    d = d.filter((pl.col("date") >= start) & (pl.col("date") <= end))
    close = dict(zip(d["date"].to_list(), r4(d["close"].to_numpy()).tolist()))

    m = pl.concat([pl.read_parquet(f) for f in sorted(glob.glob(MIN_GLOB))])
    m = m.drop_nulls(["open", "high", "low", "close"])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(ny.dt.date().alias("d"), (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
    m = m.filter(pl.col("d").is_in(list(close.keys())))
    m = m.with_columns(pl.when(pl.col("d").is_in(list(EARLY))).then(780).otherwise(960).alias("C"))
    m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort("ts")

    values = []
    for (date,), sub in m.group_by(["d"]):
        sub = sub.sort("m")
        mm = sub["m"].to_numpy()
        C = int(sub["C"][0])
        if not (mm[0] <= 585 and mm[-1] + 1 >= C - 15):
            continue
        lo = r4(sub["low"].to_numpy())
        c = close[date]
        obs_m = list(mm)
        obs_l = list(lo)
        # the session close is one more observation at minute C - 1
        if obs_m[-1] == C - 1:
            obs_l[-1] = min(obs_l[-1], c)
        else:
            obs_m.append(C - 1)
            obs_l.append(c)
        ol = np.round(np.array(obs_l), 6)
        t = int(obs_m[int(np.argmin(ol))])  # first observation reaching the lowest low
        values.append((date, t))
    values.sort()
    t = np.array([v[1] for v in values])
    n = len(t)
    figs = {"sessions": n}
    for b0 in range(570, 960, 30):
        b1 = min(b0 + 30, 960)
        cnt = int(((t >= b0) & (t < b1)).sum())
        figs[f"{hhmm(b0)}-{hhmm(b1)} count"] = cnt
        figs[f"{hhmm(b0)}-{hhmm(b1)} percent"] = 100 * cnt / n if n else None
    k1 = int((t < 630).sum())
    figs["first hour 09:30-10:30 count"] = k1
    figs["first hour 09:30-10:30 percent"] = 100 * k1 / n if n else None
    out = {
        "what": "IWM, whole minute sessions: the New York time (bar start minute) of the first observation reaching the session low "
                "(bars' lows plus the session close at the last minute), counted in 30-minute bins from 09:30 to 16:00, as a percent of sessions.",
        "period": [str(d["date"].min()), str(d["date"].max())],
        "sessions_in_period": d.height,
        "sessions_meeting_conditions": n,
        "figures": figs,
        "alternatives": {},
        "conventions": [
            "Default period 2016-01-01 to the latest stored session; sessions without whole minute bars are left out "
            f"({d.height - n} of {d.height}).",
            "time_of low: first observation whose low equals the lowest; the close counts as an observation at minute C-1 (15:59, or 12:59 on an early close).",
            "A bar's time is its start minute; bins are [start, end).",
            "Prices rounded to 4 decimals, compared at 6; early closes hard-coded from the NYSE calendar.",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
