"""IWM: on sessions up over the first 15 minutes (price at 09:45 New York above the session open), how often the price
later (09:45 to the close) trades back down to the opening price. Reference program; reads only the price files."""
import argparse
import datetime as dt
import glob
import json

import numpy as np
import polars as pl

DAILY = "/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/IWM/underlying/trade/1d/v1/data/daily.parquet"
MINUTE_GLOB = "/Users/prayugsigdel/Coding/strata/data/market/datasets/alpaca/IWM/underlying/trade/1m/v1/data/*.parquet"


def early_close(d: dt.date) -> bool:
    """NYSE 13:00 closes: day after Thanksgiving; Dec 24 Mon-Thu; Jul 3 Mon-Thu."""
    if d.month == 11 and d.weekday() == 4:
        first = dt.date(d.year, 11, 1)
        thu1 = first + dt.timedelta(days=(3 - first.weekday()) % 7)
        return d == thu1 + dt.timedelta(days=22)
    if d.month == 12 and d.day == 24 and d.weekday() <= 3:
        return True
    if d.month == 7 and d.day == 3 and d.weekday() <= 3:
        return True
    return False


def r6(x):
    return np.round(x, 6)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2016-01-01")
    ap.add_argument("--end", default=None)
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start)
    end = dt.date.fromisoformat(a.end) if a.end else dt.date(9999, 12, 31)

    daily = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    daily = daily.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")])
    daily = daily.filter((pl.col("date") >= start) & (pl.col("date") <= end))
    dclose = {r[0]: float(np.round(r[1], 4)) for r in daily.select("date", "close").iter_rows()}
    sessions = daily["date"].to_list()

    years = sorted({d.year for d in sessions})
    files = [f for f in sorted(glob.glob(MINUTE_GLOB)) if int(f.rsplit("/", 1)[1][:4]) in years]
    if files:
        m = pl.concat([pl.read_parquet(f) for f in files])
    else:
        m = pl.DataFrame(schema={"ts": pl.Datetime("us", "UTC"), "open": pl.Float64, "high": pl.Float64,
                                 "low": pl.Float64, "close": pl.Float64, "volume": pl.Float64})
    m = m.drop_nulls(["open", "high", "low", "close"])
    t = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(t.dt.date().alias("d"),
                       (t.dt.hour().cast(pl.Int32) * 60 + t.dt.minute().cast(pl.Int32)).alias("m"))
    m = m.filter((pl.col("d") >= start) & (pl.col("d") <= end)).sort("ts")
    bars = {}
    for (d,), g in m.group_by(["d"]):
        C = 780 if early_close(d) else 960
        g = g.filter((pl.col("m") >= 570) & (pl.col("m") < C)).sort("m")
        if g.height == 0:
            continue
        mm = g["m"].to_numpy()
        if not (mm[0] <= 585 and mm[-1] + 1 >= C - 15):
            continue  # not a whole minute session
        bars[d] = (C, mm, np.round(g["open"].to_numpy(), 4), np.round(g["low"].to_numpy(), 4),
                   np.round(g["close"].to_numpy(), 4))

    rows = []  # per session: (date, open, p945, up, touched_open, close)
    for d in sessions:
        if d not in bars:
            continue  # no minute bars: condition unknown, not evaluable
        C, mm, o, lo, c = bars[d]
        op = o[0]
        before = mm < 585
        if not before.any():
            continue  # no price at 09:45
        p945 = c[before][-1]
        close = dclose[d]
        win = mm >= 585
        lows = list(lo[win]) + [close]  # observations 09:45..close, plus the session close at the last minute
        touched = bool(any(r6(x) <= r6(op) for x in lows))
        rows.append((d, op, p945, close, touched))

    n_period = len(sessions)
    evaluable = rows
    up = [r for r in rows if r6(r[2]) > r6(r[1])]
    down = [r for r in rows if r6(r[2]) < r6(r[1])]
    k = sum(r[4] for r in up)
    n = len(up)
    bk = sum(r[4] for r in evaluable)
    bn = len(evaluable)

    up_rev = sum(1 for r in up if r6(r[3]) < r6(r[2]))
    down_rev = sum(1 for r in down if r6(r[3]) > r6(r[2]))

    def pct(x, y):
        return round(100.0 * x / y, 4) if y else None

    out = {
        "what": "IWM sessions (whole one-minute sessions) where the price at 09:45 New York (close of the 09:44 bar) is above the session open (first bar's open): share on which a bar from 09:45 to the close, or the closing price, has a low at or below the open.",
        "period": [str(sessions[0]) if sessions else None, str(sessions[-1]) if sessions else None],
        "sessions_in_period": n_period,
        "sessions_meeting_conditions": n,
        "figures": {
            "sessions_evaluable_with_minute_bars": bn,
            "up_first_15_min_sessions": n,
            "came_back_to_open": k,
            "did_not_come_back": n - k,
            "percent_came_back_to_open": pct(k, n),
            "baseline_all_evaluable_sessions_came_back_to_open_k": bk,
            "baseline_n": bn,
            "baseline_percent": pct(bk, bn),
        },
        "alternatives": {
            "rest of day (09:45 to close) moves opposite to first 15 min, up and down starts": {"figures": {
                "up_start_sessions": n,
                "up_start_close_below_0945_price": up_rev,
                "up_start_percent_reversed": pct(up_rev, n),
                "down_start_sessions": len(down),
                "down_start_close_above_0945_price": down_rev,
                "down_start_percent_reversed": pct(down_rev, len(down)),
                "all_starts_sessions": n + len(down),
                "all_starts_reversed": up_rev + down_rev,
                "all_starts_percent_reversed": pct(up_rev + down_rev, n + len(down)),
            }}
        },
        "conventions": [
            "830 Central read as the 09:30 New York open; first 15 minutes = 09:30 to 09:45 New York",
            "open = first one-minute bar's open; price at 09:45 = close of the last bar starting before 09:45 (the 09:44 bar)",
            "up = price at 09:45 strictly above the open; flat starts excluded",
            "came back = any bar from 09:45 to the close with low <= open, or the daily close <= open (at_or_below, rounded to 6 decimals)",
            "only whole one-minute sessions (first bar by 09:45, last bar within 15 min of the close); sessions without minute bars are not evaluable",
            "prices rounded to 4 decimals on load; closing price from the daily record",
            "early closes (13:00) by NYSE rule: day after Thanksgiving, Dec 24 and Jul 3 on Mon-Thu",
            "default period starts 2016-01-01 (one-minute history), runs to the last stored session",
            "alternative: reversal = daily close strictly on the other side of the 09:45 price; flat starts excluded",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
