"""Reference: QQQ one-minute data 2018-2024: sessions where the price at 9:45 ET is more than 0.5% above the 9:30 open
and the price at 11:00 ET is below the session VWAP at 11:00; share of those that close below the open."""
import argparse
import datetime as dt
import json
from fractions import Fraction

import numpy as np
import polars as pl

BASE = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
DAILY = BASE + "/yahoo/QQQ/underlying/trade/1d/v1/data/daily.parquet"
MIN = BASE + "/alpaca/QQQ/underlying/trade/1m/v1/data/{}.parquet"

# NYSE early closes (13:00 ET) 2016-2026
EARLY = {dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03", "2019-11-29",
    "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03",
    "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24"]}

ap = argparse.ArgumentParser()
ap.add_argument("--start")
ap.add_argument("--end")
a = ap.parse_args()
start = dt.date.fromisoformat(a.start) if a.start else dt.date(2018, 1, 1)
end = dt.date.fromisoformat(a.end) if a.end else dt.date(2024, 12, 31)

d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
d = d.filter((pl.col("date") >= start) & (pl.col("date") <= end))
dates = d["date"].to_list()
dclose = dict(zip(dates, np.round(d["close"].to_numpy().astype(float), 4)))

frames = []
for y in range(start.year, end.year + 1):
    try:
        frames.append(pl.read_parquet(MIN.format(y)))
    except FileNotFoundError:
        pass
m = pl.concat(frames) if frames else None
bars = {}
if m is not None:
    m = (m.drop_nulls(["open", "high", "low", "close"])
         .with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
         .with_columns(pl.col("ny").dt.date().alias("d"),
                       (pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("m"),
                       pl.col("volume").fill_null(0.0))
         .filter((pl.col("m") >= 570) & (pl.col("m") < 960))
         .sort("ts"))
    for (day,), g in m.group_by(["d"]):
        bars[day] = g

def r4(x):
    return np.round(np.asarray(x, dtype=float), 4)

stats = {"in_period": len(dates), "whole_minute": 0, "c1_true": 0, "c2_true_after_c1": 0}
k = nn = 0
hits = []
for day in dates:
    C = 780 if day in EARLY else 960
    g = bars.get(day)
    if g is None:
        continue
    g = g.filter(pl.col("m") < C)
    if g.height == 0:
        continue
    mm = g["m"].to_numpy()
    if not (mm.min() <= 585 and mm.max() + 1 >= C - 15):
        continue
    stats["whole_minute"] += 1
    o = r4(g["open"].to_numpy()); h = r4(g["high"].to_numpy()); lo = r4(g["low"].to_numpy()); c = r4(g["close"].to_numpy())
    vol = g["volume"].to_numpy()
    first = int(np.argmin(mm))
    opn = o[first]
    s945 = mm < 585
    if not s945.any():
        continue
    p945 = c[np.where(s945)[0][np.argmax(mm[s945])]]
    ch = (p945 / opn - 1) * 100
    if not (np.round(ch, 6) > 0.5):
        continue
    stats["c1_true"] += 1
    s11 = mm < 660
    j = np.where(s11)[0]
    p11 = c[j[np.argmax(mm[j])]]
    w = np.round(vol[j]); w = np.where(w > 0, w, 1).astype(np.int64)
    H = np.round(h[j] * 10000).astype(np.int64); L = np.round(lo[j] * 10000).astype(np.int64); Cc = np.round(c[j] * 10000).astype(np.int64)
    N = sum(int(x) * int(y) for x, y in zip(H + L + Cc, w)); D = 3 * sum(int(y) for y in w)
    q, rem = divmod(N, D)
    if 2 * rem > D or (2 * rem == D and q % 2 == 1):
        q += 1
    vwap = q / 10000
    if not (np.round(p11, 6) < np.round(vwap, 6)):
        continue
    stats["c2_true_after_c1"] += 1
    cl = dclose[day]
    nn += 1
    if np.round(cl, 6) < np.round(opn, 6):
        k += 1
        hits.append(day.isoformat())

print(json.dumps({
    "what": "QQQ: whole one-minute sessions where the price at 9:45 ET is more than 0.5% above the session open and the price at 11:00 ET is below the VWAP from 9:30 to 11:00; how many and what share close below the open.",
    "period": [dates[0].isoformat(), dates[-1].isoformat()] if dates else [None, None],
    "sessions_in_period": len(dates),
    "sessions_meeting_conditions": nn,
    "figures": {"closed_below_open": k, "n": nn, "percent_closed_below_open": round(100 * k / nn, 6) if nn else None,
                "whole_minute_sessions": stats["whole_minute"], "up_more_than_0.5pct_at_945": stats["c1_true"]},
    "alternatives": {},
    "conventions": [
        "only whole minute sessions (first bar by 09:45, last bar within 15 minutes of the close) are evaluable",
        "open = first regular-session bar's open; close = daily record's close; prices rounded to 4 decimals",
        "price at 9:45 = close of the 09:44 bar (last bar starting before 09:45); price at 11:00 = close of the 10:59 bar",
        "VWAP at 11:00 over bars 09:30-10:59, typical price (H+L+C)/3, weights = rounded volume (min 1), exact integer arithmetic",
        "comparisons on values rounded to 6 decimals; 'more than 0.5%' strict, 'below VWAP' strict, 'close below open' strict",
        "early-close days (13:00) hardcoded from the NYSE calendar",
    ],
}))
