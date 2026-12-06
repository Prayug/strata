"""IWM: on sessions where the price at 09:45 NY is above the session open, how often the price later (09:45 to the
close) trades back down to the open (a low at or below the open)."""
import argparse
import datetime as dt
import glob
import json

import numpy as np
import polars as pl

DAILY = "/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/IWM/underlying/trade/1d/v1/data/daily.parquet"
MIN_GLOB = "/Users/prayugsigdel/Coding/strata/data/market/datasets/alpaca/IWM/underlying/trade/1m/v1/data/*.parquet"


def thanksgiving(y):
    d = dt.date(y, 11, 1)
    first_thu = d + dt.timedelta(days=(3 - d.weekday()) % 7)
    return first_thu + dt.timedelta(days=21)


def closing_minute(d):
    """NYSE early closes (13:00): July 3 Mon-Thu, the day after Thanksgiving, Dec 24 Mon-Thu."""
    if d == thanksgiving(d.year) + dt.timedelta(days=1):
        return 780
    if (d.month, d.day) in ((7, 3), (12, 24)) and d.weekday() <= 3:
        return 780
    return 960


ap = argparse.ArgumentParser()
ap.add_argument("--start")
ap.add_argument("--end")
a = ap.parse_args()

D = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
dclose = dict(zip(D["date"].to_list(), np.round(D["close"].to_numpy().astype(float), 4)))

M = pl.concat([pl.read_parquet(f) for f in sorted(glob.glob(MIN_GLOB))])
M = M.drop_nulls(["open", "high", "low", "close"])
M = M.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
M = M.with_columns(
    (pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("m"),
    pl.col("ny").dt.date().alias("d"),
).sort("ts")
first_minute_date = M["d"].min()

start = dt.date.fromisoformat(a.start) if a.start else first_minute_date
end = dt.date.fromisoformat(a.end) if a.end else None
period = [x for x in D["date"].to_list() if x >= start and (end is None or x <= end)]
pset = set(period)

M = M.filter(pl.col("d").is_in(list(pset)))
bars = {}
for (day,), g in M.group_by(["d"]):
    bars[day] = g.sort("m")

r6 = lambda x: np.round(x, 6)

whole = 0
up_n = up_back = 0
down_n = 0
alt_up_n = alt_up_rev = alt_dn_n = alt_dn_rev = 0
flat_start = 0
not_eval = 0
hits = []
for day in period:
    g = bars.get(day)
    C = closing_minute(day)
    if g is None:
        not_eval += 1
        continue
    g = g.filter((pl.col("m") >= 570) & (pl.col("m") < C))
    if g.height == 0:
        not_eval += 1
        continue
    m = g["m"].to_numpy()
    if not (m[0] <= 585 and m[-1] + 1 >= C - 15):
        not_eval += 1
        continue
    whole += 1
    o = np.round(g["open"].to_numpy(), 4)
    h = np.round(g["high"].to_numpy(), 4)
    lo = np.round(g["low"].to_numpy(), 4)
    c = np.round(g["close"].to_numpy(), 4)
    op = o[0]
    before = m < 585
    if not before.any():
        not_eval += 1
        continue
    p945 = c[before][-1]
    close = dclose[day]
    # observations 09:45 -> close: bars with 585 <= m < C, plus the session close at C-1
    w = m >= 585
    low_win = min(lo[w].min() if w.any() else np.inf, close)
    if r6(p945) > r6(op):
        up_n += 1
        if r6(low_win) <= r6(op):
            up_back += 1
            hits.append(str(day))
        alt_up_n += 1
        if r6(close) < r6(p945):
            alt_up_rev += 1
    elif r6(p945) < r6(op):
        down_n += 1
        alt_dn_n += 1
        if r6(close) > r6(p945):
            alt_dn_rev += 1
    else:
        flat_start += 1

pct = lambda k, n: round(100 * k / n, 4) if n else None
out = {
    "what": "IWM sessions with one-minute bars: among those where the price at 09:45 NY (close of the 09:44 bar) is above the session open (first bar's open), the share on which the price later, from 09:45 to the close, trades at or below the open.",
    "period": [str(period[0]), str(period[-1])] if period else [None, None],
    "sessions_in_period": len(period),
    "sessions_meeting_conditions": up_n,
    "figures": {
        "whole_minute_sessions": whole,
        "up_first_15_sessions": up_n,
        "up_first_15_back_to_open": up_back,
        "up_first_15_back_to_open_percent": pct(up_back, up_n),
        "down_first_15_sessions": down_n,
        "flat_first_15_sessions": flat_start,
    },
    "alternatives": {
        "rest of day (09:45 to close) moves opposite to the first 15 minutes, up and down starts": {
            "figures": {
                "up_starts": alt_up_n,
                "up_starts_close_below_0945": alt_up_rev,
                "up_starts_reverse_percent": pct(alt_up_rev, alt_up_n),
                "down_starts": alt_dn_n,
                "down_starts_close_above_0945": alt_dn_rev,
                "down_starts_reverse_percent": pct(alt_dn_rev, alt_dn_n),
                "all_starts": alt_up_n + alt_dn_n,
                "all_starts_reverse": alt_up_rev + alt_dn_rev,
                "all_starts_reverse_percent": pct(alt_up_rev + alt_dn_rev, alt_up_n + alt_dn_n),
            }
        }
    },
    "conventions": [
        "Only whole minute sessions (first bar by 09:45, last bar ending within 15 minutes of the close) are evaluable; others (and all sessions without stored minute bars) are left out.",
        "Session open = first one-minute bar's open; price at 09:45 = close of the last bar starting before 09:45.",
        "Up over the first 15 minutes = price at 09:45 strictly above the open; flat starts are in neither group.",
        "'Gives it back' = some observation from 09:45 to the close has low <= open (at_or_below), the session's daily close counted as the last observation.",
        "Prices rounded to 4 decimals on load, compared at 6 decimals; early closes (13:00) on July 3 / Dec 24 Mon-Thu and the day after Thanksgiving.",
        "Default period: from the first session with stored minute bars to the end of the history.",
        "Alternative: reversal = daily close strictly on the other side of the 09:45 price; an unchanged rest of day is not a reversal.",
    ],
}
print(json.dumps(out))
