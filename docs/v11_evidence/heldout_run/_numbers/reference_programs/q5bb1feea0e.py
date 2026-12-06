"""QQQ, regular sessions from 2016: the median percent change from the 09:30 open at every 30-minute mark through
the 16:00 close, separately for sessions whose previous session's VIX close was above 25 and below 15, with the number
of sessions in each group."""
import argparse
import datetime as dt
import glob
import json

import numpy as np
import polars as pl

SYM = "QQQ"
BASE = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
DAILY = f"{BASE}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet"
MINDIR = f"{BASE}/alpaca/{SYM}/underlying/trade/1m/v1/data"
VIXF = glob.glob(f"{BASE}/cboe/VIX/underlying/*/1d/v1/data/daily.parquet")[0]
STEP = 30

ap = argparse.ArgumentParser()
ap.add_argument("--start")
ap.add_argument("--end")
a = ap.parse_args()
start = dt.date.fromisoformat(a.start) if a.start else dt.date(2016, 1, 1)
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


EC = early_closes(2000, 2030)
d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
dates = d["date"].to_list()
close = np.round(d["close"].to_numpy(), 4)
v = pl.read_parquet(VIXF).filter(pl.col("close").is_not_null())
vix = dict(zip(v["date"].to_list(), np.round(v["close"].to_numpy(), 4).tolist()))

period = [i for i in range(len(dates)) if dates[i] >= start and (end is None or dates[i] <= end)]
pset = {dates[i] for i in period}

m = pl.concat([pl.read_parquet(f) for f in sorted(glob.glob(f"{MINDIR}/*.parquet"))]).drop_nulls(["open", "high", "low", "close"])
ny = m["ts"].dt.convert_time_zone("America/New_York")
m = m.with_columns(ny.dt.date().alias("d"), (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
m = m.filter(pl.col("d").is_in(list(pset))).sort("ts")
m = m.with_columns([pl.Series(c, np.round(m[c].to_numpy(), 4)) for c in ("open", "close")])

idx_of = {x: i for i, x in enumerate(dates)}
paths = {}  # date -> array of % changes at offsets 0..390 step 30 (full sessions only)
lengths = {}
whole = 0
for (day,), g in m.group_by(["d"], maintain_order=True):
    C = 780 if day in EC else 960
    g = g.filter((pl.col("m") >= 570) & (pl.col("m") < C))
    if g.height == 0:
        continue
    mm = g["m"].to_numpy()
    if not (mm[0] <= 585 and mm[-1] + 1 >= C - 15):
        continue
    whole += 1
    lengths[day] = C - 570
    if C != 960:
        continue  # an early close has another length: left out of the 09:30-16:00 path
    op = g["open"][0]
    cl = g["close"].to_numpy()
    prices = []
    for T in range(570, 961, STEP):
        if T == 570:
            prices.append(op)
        elif T == C:
            prices.append(close[idx_of[day]])
        else:
            k = np.searchsorted(mm, T, side="left") - 1  # last bar with m < T
            prices.append(cl[k] if k >= 0 else None)
    if any(p is None for p in prices):
        continue
    paths[day] = np.array([(p / op - 1) * 100 for p in prices])


def prev_vix(day):
    i = idx_of[day]
    if i == 0:
        return None
    return vix.get(dates[i - 1])


groups = {"previous VIX close above 25": lambda x: np.round(x, 6) > 25, "previous VIX close below 15": lambda x: np.round(x, 6) < 15}
labels = [f"{T // 60:02d}:{T % 60:02d}" for T in range(570, 961, STEP)]
figs = {}
alts_mean = {}
alts_iqr = {}
counts = {}
total_used = 0
no_vix = sum(1 for i in period if prev_vix(dates[i]) is None)
for gname, test in groups.items():
    sel = [dates[i] for i in period if prev_vix(dates[i]) is not None and test(prev_vix(dates[i]))]
    used = [x for x in sel if x in paths]
    total_used += len(used)
    counts[gname] = {"selected": len(sel), "used": len(used), "left_out": len(sel) - len(used)}
    figs[f"{gname}: sessions"] = len(used)
    figs[f"{gname}: selected sessions (incl. early closes / no minute bars)"] = len(sel)
    arr = np.array([paths[x] for x in used]) if used else np.zeros((0, len(labels)))
    for j, lab in enumerate(labels):
        if j == 0:
            continue
        col = arr[:, j]
        figs[f"{gname}: median % at {lab}"] = round(float(np.median(col)), 4) if len(col) else None
        alts_mean[f"{gname}: mean % at {lab}"] = round(float(np.mean(col)), 4) if len(col) else None
        alts_iqr[f"{gname}: p25 % at {lab}"] = round(float(np.percentile(col, 25)), 4) if len(col) else None
        alts_iqr[f"{gname}: p75 % at {lab}"] = round(float(np.percentile(col, 75)), 4) if len(col) else None

out = {
    "what": f"{SYM}: on whole-minute full-length sessions in the period, the median percent change from the 09:30 open to the price at "
            "each 30-minute mark (10:00 ... 15:30, and the 16:00 close), separately for sessions whose previous session's VIX close "
            "was above 25 and below 15, with the number of sessions behind each curve.",
    "period": [str(dates[period[0]]), str(dates[period[-1]])] if period else [None, None],
    "sessions_in_period": len(period),
    "sessions_meeting_conditions": total_used,
    "figures": figs,
    "alternatives": {
        "mean path": {"figures": alts_mean},
        "interquartile band (25th and 75th percentiles)": {"figures": alts_iqr},
    },
    "conventions": [
        "VIX condition: CBOE VIX daily close on the date of QQQ's previous session, rounded to 4 decimals, strictly above 25 / strictly below 15 (compared at 6 decimals); the previous session may lie before the period",
        "open = the 09:30 bar's open (first bar of a whole minute session); price at HH:MM = close of the last bar starting before HH:MM (the bar that ended by then); price at 16:00 = the daily record's close",
        "only whole minute sessions have minute bars; early-close (13:00) sessions have another path length and are left out, as path does with the most common length (390 minutes)",
        "prices rounded to 4 decimals on load; percent change = (price / open - 1) * 100; percentiles by numpy linear interpolation",
        "default period starts 2016-01-01 (the minute history starts 2016-01-04)",
        "sessions_meeting_conditions = sessions used in the two curves together",
        f"sessions of the period with no previous-session VIX value (counted in neither group): {no_vix}",
    ],
}
print(json.dumps(out))
