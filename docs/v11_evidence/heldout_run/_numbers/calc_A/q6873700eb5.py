"""IWM: after sessions that closed 3% or more below the previous close, the next session's close-to-close move:
mean (and median) percent change and how often it closed up."""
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
THRESH = -3.0

ap = argparse.ArgumentParser()
ap.add_argument("--start")
ap.add_argument("--end")
a = ap.parse_args()
start = dt.date.fromisoformat(a.start) if a.start else None
end = dt.date.fromisoformat(a.end) if a.end else None


def early_closes(y0, y1):
    s = set()
    for y in range(y0, y1 + 1):
        nov1 = dt.date(y, 11, 1)
        th = nov1 + dt.timedelta(days=(3 - nov1.weekday()) % 7 + 21)
        s.add(th + dt.timedelta(days=1))
        j3 = dt.date(y, 7, 3)
        if j3.weekday() <= 3:
            s.add(j3)
        c24 = dt.date(y, 12, 24)
        if c24.weekday() <= 3:
            s.add(c24)
    return s


d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
dates = d["date"].to_list()
close = np.round(d["close"].to_numpy(), 4)
dopen = np.round(d["open"].to_numpy(), 4)
dhigh = np.round(d["high"].to_numpy(), 4)
dlow = np.round(d["low"].to_numpy(), 4)
N = len(dates)

# session open/high/low by the convention (minute bars on whole minute sessions), used only for the alternatives
EC = early_closes(2000, 2030)
m = pl.concat([pl.read_parquet(f) for f in sorted(glob.glob(f"{MINDIR}/*.parquet"))]).drop_nulls(["open", "high", "low", "close"])
ny = m["ts"].dt.convert_time_zone("America/New_York")
m = m.with_columns(ny.dt.date().alias("d"), (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
m = m.with_columns([pl.Series(c, np.round(m[c].to_numpy(), 4)) for c in ("open", "high", "low")])
mopen, mhigh, mlow = {}, {}, {}
for (day,), g in m.sort("ts").group_by(["d"], maintain_order=True):
    C = 780 if day in EC else 960
    g = g.filter((pl.col("m") >= 570) & (pl.col("m") < C))
    if g.height == 0:
        continue
    mm = g["m"].to_numpy()
    if not (mm[0] <= 585 and mm[-1] + 1 >= C - 15):
        continue
    mopen[day] = g["open"][0]
    mhigh[day] = g["high"].max()
    mlow[day] = g["low"].min()
idx_of = {x: i for i, x in enumerate(dates)}


def sess_open(i):
    return mopen.get(dates[i], dopen[i])


def sess_high(i):
    x = dates[i]
    return max(mhigh[x], close[i]) if x in mhigh else dhigh[i]


def sess_low(i):
    x = dates[i]
    return min(mlow[x], close[i]) if x in mlow else dlow[i]


period = [i for i in range(N) if (start is None or dates[i] >= start) and (end is None or dates[i] <= end)]
sel = []
for i in period:
    if i == 0:
        continue
    ch = (close[i] / close[i - 1] - 1) * 100
    if np.round(ch, 6) <= np.round(THRESH, 6):
        sel.append(i)

nxt = [i for i in sel if i + 1 < N]
no_next = len(sel) - len(nxt)
r = np.array([(close[i + 1] / close[i] - 1) * 100 for i in nxt])
up = int(sum(np.round(close[i + 1], 6) > np.round(close[i], 6) for i in nxt))
down = int(sum(np.round(close[i + 1], 6) < np.round(close[i], 6) for i in nxt))
n = len(nxt)

# baseline: every session of the period with a next session
base = [i for i in period if i + 1 < N]
br = np.array([(close[i + 1] / close[i] - 1) * 100 for i in base])
bup = int(sum(np.round(close[i + 1], 6) > np.round(close[i], 6) for i in base))

gap = np.array([(sess_open(i + 1) / close[i] - 1) * 100 for i in nxt])
gup = int(sum(np.round(sess_open(i + 1), 6) > np.round(close[i], 6) for i in nxt))
rng = np.array([(sess_high(i + 1) - sess_low(i + 1)) / close[i] * 100 for i in nxt])

figs = {
    "ugly days (close <= -3% vs previous close)": len(sel),
    "ugly days with a next session": n,
    "next day mean close-to-close %": round(float(r.mean()), 4) if n else None,
    "next day median close-to-close %": round(float(np.median(r)), 4) if n else None,
    "next day up count": up,
    "next day down count": down,
    "next day % up": round(100 * up / n, 2) if n else None,
    "baseline all days mean next-day %": round(float(br.mean()), 4) if len(base) else None,
    "baseline all days % up": round(100 * bup / len(base), 2) if len(base) else None,
    "baseline days": len(base),
}
out = {
    "what": f"{SYM}: sessions in the period whose close was 3% or more below the previous session's close; for each, the next "
            "session's close-to-close percent change: mean, median and the share that closed up (strictly above the ugly day's close).",
    "period": [str(dates[period[0]]), str(dates[period[-1]])] if period else [None, None],
    "sessions_in_period": len(period),
    "sessions_meeting_conditions": len(sel),
    "figures": figs,
    "alternatives": {
        "next day opening gap and intraday range": {"figures": {
            "next day mean opening gap % (open vs ugly day close)": round(float(gap.mean()), 4) if n else None,
            "next day median opening gap %": round(float(np.median(gap)), 4) if n else None,
            "next day gap up count": gup,
            "next day % gapped up": round(100 * gup / n, 2) if n else None,
            "next day mean high-low range % of ugly day close": round(float(rng.mean()), 4) if n else None,
            "next day median high-low range %": round(float(np.median(rng)), 4) if n else None,
        }},
    },
    "conventions": [
        "daily record (yahoo) closes rounded to 4 decimals; the change is (close / previous close - 1) * 100, compared with -3 at 6 decimals (<= -3 counts)",
        "the first stored session (2000-05-26) has no previous close and cannot qualify; the previous close may lie before the period and the next session after it",
        "an ugly day with no next session in the stored history is left out of the next-day figures",
        "'up' means next close strictly above the ugly day's close; a tie is neither up nor down",
        "alternatives: the session open, high and low come from the minute bars on whole minute sessions (2016 on; high/low include the close), else from the daily record",
    ],
}
print(json.dumps(out))
