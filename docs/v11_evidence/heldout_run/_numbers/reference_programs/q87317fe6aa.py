"""Reference: IWM, the median absolute % change from 09:30 to 10:30 New York time (the author's 8:30 to 9:30 Central)."""
import argparse, datetime as dt, json
import numpy as np
import polars as pl

D = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "IWM"
# NYSE 13:00 early closes (checked against the minute files: the only sessions whose bars end at 12:59)
EARLY = {dt.date(*x) for x in [(2016,11,25),(2017,7,3),(2017,11,24),(2018,7,3),(2018,11,23),(2018,12,24),(2019,7,3),
    (2019,11,29),(2019,12,24),(2020,11,27),(2020,12,24),(2021,11,26),(2022,11,25),(2023,7,3),(2023,11,24),(2024,7,3),
    (2024,11,29),(2024,12,24),(2025,7,3),(2025,11,28),(2025,12,24),(2026,11,27),(2026,12,24)]}

ap = argparse.ArgumentParser()
ap.add_argument("--start"); ap.add_argument("--end")
a = ap.parse_args()
start = dt.date.fromisoformat(a.start) if a.start else dt.date(2016, 1, 1)
end = dt.date.fromisoformat(a.end) if a.end else None

r4 = lambda x: float(np.round(x, 4))

daily = pl.read_parquet(f"{D}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet").filter(pl.col("close").is_not_null()).sort("date")
dates = daily["date"].to_list()

m = pl.read_parquet(f"{D}/alpaca/{SYM}/underlying/trade/1m/v1/data/*.parquet")
m = m.drop_nulls(["open", "high", "low", "close"]).with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
m = m.with_columns(pl.col("ny").dt.date().alias("d"), (pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("mm"))
m = m.filter(pl.col("d") >= start)
if end: m = m.filter(pl.col("d") <= end)
bars = {}
for k, g in m.group_by("d"):
    d = k[0]
    C = 780 if d in EARLY else 960
    g = g.filter((pl.col("mm") >= 570) & (pl.col("mm") < C)).sort("mm")
    if g.height == 0: continue
    mm = g["mm"].to_list()
    if mm[0] <= 585 and mm[-1] + 1 >= C - 15:
        bars[d] = (mm, [r4(x) for x in g["open"].to_list()], [r4(x) for x in g["high"].to_list()],
                   [r4(x) for x in g["low"].to_list()], [r4(x) for x in g["close"].to_list()])

F, T = 570, 630
in_period = 0; first = last = None; not_eval = 0
chg = []; rng = []
for d in dates:
    if d < start or (end and d > end): continue
    in_period += 1; first = first or d; last = d
    if d not in bars:
        not_eval += 1; continue
    mm, op, hi, lo, cl = bars[d]
    idx = [j for j, x in enumerate(mm) if x < T]
    if not idx:
        not_eval += 1; continue
    p0 = op[0]; p1 = cl[idx[-1]]
    chg.append(abs(p1 / p0 - 1) * 100)
    w = [j for j, x in enumerate(mm) if F <= x < T]
    rng.append((max(hi[j] for j in w) - min(lo[j] for j in w)) / p0 * 100)

def st(v):
    v = np.array(v)
    return {"sessions": len(v), "median_pct": float(np.median(v)) if len(v) else None, "mean_pct": float(v.mean()) if len(v) else None,
            "p25_pct": float(np.percentile(v, 25)) if len(v) else None, "p75_pct": float(np.percentile(v, 75)) if len(v) else None}

out = {
    "what": "IWM: median absolute % change from 09:30 New York (session open) to 10:30 New York (close of the last 1-min bar starting before 10:30), over whole minute sessions",
    "period": [str(first) if first else None, str(last) if last else None],
    "sessions_in_period": in_period,
    "sessions_meeting_conditions": len(chg),
    "figures": {"median_abs_pct_change_0930_1030": st(chg)["median_pct"], **{k + "_abs_change": x for k, x in st(chg).items() if k != "median_pct"}},
    "alternatives": {"first-hour high-to-low range (highest high minus lowest low of the 09:30-10:29 bars) as % of the 09:30 open": {"figures": {"median_range_pct": st(rng)["median_pct"], **{k + "_range": x for k, x in st(rng).items() if k != "median_pct"}}}},
    "conventions": [
        "8:30-9:30 read as US Central time per the author, i.e. 09:30-10:30 New York",
        "default period 2016-01-01 to the last stored session (minute bars start 2016-01-04)",
        "price at 09:30 = the first bar's open; price at 10:30 = close of the last bar with minute < 630",
        f"whole minute sessions only (first bar <= 09:45, last bar ends >= close - 15 min); not evaluable in period: {not_eval}",
        "prices rounded to 4 decimals on load; early closes (13:00) from the NYSE calendar",
    ],
}
print(json.dumps(out))
