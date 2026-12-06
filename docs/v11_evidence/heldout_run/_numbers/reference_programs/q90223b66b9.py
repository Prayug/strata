"""Reference: SPY, sessions on which the 12:00 New York price is at least 1% above the previous close;
how often the session closes above / below its 12:00 price, and the mean / median % move from 12:00 to the close."""
import argparse, datetime as dt, json
import numpy as np
import polars as pl

D = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "SPY"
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
r6 = lambda x: float(np.round(x, 6))

daily = pl.read_parquet(f"{D}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet").filter(pl.col("close").is_not_null()).sort("date")
dates = daily["date"].to_list()
closes = [r4(x) for x in daily["close"].to_list()]

m = pl.read_parquet(f"{D}/alpaca/{SYM}/underlying/trade/1m/v1/data/*.parquet")
m = m.drop_nulls(["open", "high", "low", "close"]).with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
m = m.with_columns(pl.col("ny").dt.date().alias("d"), (pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("mm"))
if end: m = m.filter(pl.col("d") <= end)
m = m.filter(pl.col("d") >= start - dt.timedelta(days=10)).sort("ts")
bars = {}
for k, g in m.group_by("d"):
    d = k[0]
    C = 780 if d in EARLY else 960
    g = g.filter((pl.col("mm") >= 570) & (pl.col("mm") < C)).sort("mm")
    if g.height == 0: continue
    mm = g["mm"].to_list()
    if mm[0] <= 585 and mm[-1] + 1 >= C - 15:
        bars[d] = (mm, [r4(x) for x in g["high"].to_list()], [r4(x) for x in g["close"].to_list()])

T = 720
in_period = 0; first = last = None
sel = []; not_eval = 0; base_up = base_n = 0
alt = []
for i, d in enumerate(dates):
    if d < start or (end and d > end): continue
    in_period += 1; first = first or d; last = d
    if i == 0 or d not in bars:
        not_eval += 1; continue
    mm, hi, cl = bars[d]
    prev = closes[i - 1]; close = closes[i]
    lvl = r4(prev * 1.01)
    idx = [j for j, x in enumerate(mm) if x < T]
    if not idx:
        not_eval += 1; continue
    p12 = cl[idx[-1]]
    if r6(close) > r6(p12): base_up += 1
    base_n += 1
    if r6(p12) >= r6(lvl):
        sel.append((d, prev, p12, close, (close / p12 - 1) * 100))
    # alternative: first minute whose closing price is at least 1% above the previous close
    for j in range(len(mm)):
        if r6(cl[j]) >= r6(lvl):
            alt.append((d, cl[j], close, (close / cl[j] - 1) * 100)); break

def summ(rows, pi, ei, ci):
    n = len(rows)
    up = sum(1 for r in rows if r6(r[ci]) > r6(r[pi])); dn = sum(1 for r in rows if r6(r[ci]) < r6(r[pi]))
    ch = np.array([r[ei] for r in rows]) if n else np.array([])
    return {"sessions": n, "closed_above_entry": up, "closed_below_entry": dn, "closed_equal_entry": n - up - dn,
            "pct_closed_above": 100 * up / n if n else None, "pct_closed_below": 100 * dn / n if n else None,
            "mean_pct_change_to_close": float(ch.mean()) if n else None,
            "median_pct_change_to_close": float(np.median(ch)) if n else None}

fig = summ(sel, 2, 4, 3)
fig["baseline_pct_close_above_noon_all_minute_sessions"] = 100 * base_up / base_n if base_n else None
fig["baseline_sessions"] = base_n
out = {
    "what": "SPY sessions whose 12:00 New York price (close of the last 1-min bar starting before 12:00) is >= 1% above the previous session's close: count closing above/below the 12:00 price, and mean/median % change from 12:00 to the close",
    "period": [str(first) if first else None, str(last) if last else None],
    "sessions_in_period": in_period,
    "sessions_meeting_conditions": len(sel),
    "figures": fig,
    "alternatives": {"from the first minute whose close is >= 1% above the previous close, to the session close": {"figures": summ(alt, 1, 3, 2)}},
    "conventions": [
        "default period 2016-01-01 to the last stored session (minute bars start 2016-01-04)",
        "price at 12:00 = close of the last bar with minute < 720 New York; whole minute sessions only (first bar <= 09:45, last bar ends >= close - 15 min); others not evaluable",
        f"not evaluable sessions in period: {not_eval}",
        "previous close and session close = daily record close rounded to 4 decimals; level = round(prev close * 1.01, 4); compared after rounding to 6 decimals, >=",
        "early closes (13:00) taken from the NYSE calendar",
    ],
}
print(json.dumps(out))
