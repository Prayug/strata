"""IWM, regular sessions from 2016: distribution of the time of the session low in 30-minute bins (New York time),
as the percent of days in each bin. Time of the low = the first observation (minute bar, or the session's close at
the last minute) whose low equals the session's lowest low."""
import argparse
import datetime as dt
import glob
import json

import numpy as np
import polars as pl

SYM = "IWM"
BASE = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
DAILY = f"{BASE}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet"
MINDIR = f"{BASE}/alpaca/{SYM}/underlying/trade/1m/v1/data"
BUCKET = 30

ap = argparse.ArgumentParser()
ap.add_argument("--start")
ap.add_argument("--end")
a = ap.parse_args()
start = dt.date.fromisoformat(a.start) if a.start else dt.date(2016, 1, 1)
end = dt.date.fromisoformat(a.end) if a.end else None


def early_closes(y0, y1):
    s = set()
    for y in range(y0, y1 + 1):
        # day after Thanksgiving (4th Thursday of November)
        nov1 = dt.date(y, 11, 1)
        th = nov1 + dt.timedelta(days=(3 - nov1.weekday()) % 7 + 21)
        s.add(th + dt.timedelta(days=1))
        # July 3 when July 4 falls Tuesday..Friday
        j3 = dt.date(y, 7, 3)
        if j3.weekday() <= 3:
            s.add(j3)
        # Christmas Eve when Christmas falls Tuesday..Friday
        c24 = dt.date(y, 12, 24)
        if c24.weekday() <= 3:
            s.add(c24)
    return s


d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
d = d.with_columns(pl.Series("close", np.round(d["close"].to_numpy(), 4)))
d = d.filter((pl.col("date") >= start) & (pl.lit(end is None) | (pl.col("date") <= (end or dt.date(2100, 1, 1)))))
period_dates = d["date"].to_list()
close_of = dict(zip(period_dates, d["close"].to_list()))
EC = early_closes(2000, 2030)

files = sorted(glob.glob(f"{MINDIR}/*.parquet"))
m = pl.concat([pl.read_parquet(f) for f in files])
m = m.drop_nulls(["open", "high", "low", "close"])
ny = m["ts"].dt.convert_time_zone("America/New_York")
m = m.with_columns(ny.dt.date().alias("d"), (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
m = m.with_columns(pl.Series("low", np.round(m["low"].to_numpy(), 4)))
m = m.filter(pl.col("d").is_in(period_dates)).sort("ts")

times = {}
alt_times = {}
whole = 0
for (day,), g in m.group_by(["d"], maintain_order=True):
    C = 780 if day in EC else 960
    g = g.filter((pl.col("m") >= 570) & (pl.col("m") < C))
    if g.height == 0:
        continue
    mins = g["m"].to_numpy()
    if not (mins[0] <= 585 and mins[-1] + 1 >= C - 15):
        continue
    whole += 1
    lows = g["low"].to_numpy().copy()
    # alternative: bars only
    lr = np.round(lows, 6)
    alt_times[day] = int(mins[np.argmax(lr == lr.min())])
    # convention: the close is one more observation at minute C-1
    cl = close_of[day]
    if mins[-1] == C - 1:
        lows[-1] = min(lows[-1], cl)
        obs_m, obs_l = mins, lows
    else:
        obs_m = np.append(mins, C - 1)
        obs_l = np.append(lows, cl)
    r = np.round(obs_l, 6)
    times[day] = int(obs_m[np.argmax(r == r.min())])


def dist(tt):
    n = len(tt)
    edges = list(range(570, 960, BUCKET))
    counts = [0] * len(edges)
    for t in tt.values():
        counts[(t - 570) // BUCKET] += 1
    f = {}
    for e, c in zip(edges, counts):
        lab = f"{e // 60:02d}:{e % 60:02d}-{(e + BUCKET) // 60:02d}:{(e + BUCKET) % 60:02d}"
        f[f"{lab} count"] = c
        f[f"{lab} % of days"] = round(100 * c / n, 2) if n else None
    first_hour = sum(1 for t in tt.values() if t < 630)
    f["first hour 09:30-10:30 count"] = first_hour
    f["first hour 09:30-10:30 % of days"] = round(100 * first_hour / n, 2) if n else None
    f["days"] = n
    return f


figs = dist(times)
out = {
    "what": f"{SYM}: over the whole-minute regular sessions in the period, the time (New York) of the first minute at which the "
            "session's low was printed, counted in 30-minute bins from 09:30 to 16:00, as counts and percent of days.",
    "period": [str(period_dates[0]), str(period_dates[-1])] if period_dates else [None, None],
    "sessions_in_period": len(period_dates),
    "sessions_meeting_conditions": len(times),
    "figures": figs,
    "alternatives": {
        "minute bars only (the daily close not added as an observation)": {"figures": dist(alt_times)},
    },
    "conventions": [
        "only whole minute sessions (first bar by 09:45, last bar ending within 15 minutes of the close; bars 09:30 to the close) are counted; other sessions in the period are left out (sessions_in_period - sessions_meeting_conditions)",
        "early closes (13:00) on the day after Thanksgiving, July 3 and December 24 when they are early-close days; their bars stop at 13:00, so they only fill bins up to 12:30-13:00",
        "prices rounded to 4 decimals; ties compared at 6 decimals; if the low prints more than once the first minute is used",
        "the session's daily close is one more observation at the last minute (15:59 or 12:59); a low made only by the closing print falls in the last bin",
        "time of a bar = its start minute; bin = floor((t - 570) / 30)",
        "default period starts 2016-01-01 (the minute history starts 2016-01-04)",
    ],
}
print(json.dumps(out))
