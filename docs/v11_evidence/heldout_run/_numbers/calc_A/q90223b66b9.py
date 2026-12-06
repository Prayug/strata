"""Reference: SPY from 2016, sessions where the price at 12:00 New York is at least 1% above the previous close: how
often the close is above / below the 12:00 price, and the mean and median noon-to-close move. Reads only the stored
price files."""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "SPY"
DEFAULT_START = dt.date(2016, 1, 1)
NOON = 720


def r6(x):
    return float(np.round(x, 6))


def early_closes(y0, y1):
    """NYSE 13:00 closes: day after Thanksgiving; July 3 and Dec 24 when on Mon-Thu (checked against the minute files)."""
    out = set()
    for y in range(y0, y1 + 1):
        thu = [dt.date(y, 11, d) for d in range(1, 31) if dt.date(y, 11, d).weekday() == 3][3]
        out.add(thu + dt.timedelta(1))
        for d in (dt.date(y, 7, 3), dt.date(y, 12, 24)):
            if d.weekday() <= 3:
                out.add(d)
    return out


def read_minutes(sym, years, dates):
    frames = []
    for y in years:
        try:
            frames.append(pl.read_parquet(f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data/{y}.parquet"))
        except FileNotFoundError:
            pass
    if not frames:
        return {}
    m = pl.concat(frames).drop_nulls(["open", "high", "low", "close"])
    m = m.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
    m = m.with_columns(
        pl.col("ny").dt.date().alias("d"),
        (pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("m"),
        *[pl.col(c).round(4) for c in ("open", "high", "low", "close")],
    ).filter(pl.col("d").is_in(list(dates)))
    E = early_closes(min(years), max(years))
    m = m.with_columns(pl.when(pl.col("d").is_in(list(E))).then(780).otherwise(960).alias("C"))
    m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort("ts")
    out = {}
    for (d,), g in m.group_by(["d"]):
        mins = g["m"].to_list()
        if mins[0] <= 585 and mins[-1] + 1 >= g["C"][0] - 15:
            out[d] = g
    return out


def summ(vals):
    n = len(vals)
    above = sum(r6(v) > 0 for v in vals)
    below = sum(r6(v) < 0 for v in vals)
    return {
        "n": n,
        "closed_above_entry": int(above),
        "closed_below_entry": int(below),
        "closed_equal_entry": int(n - above - below),
        "percent_closed_above": round(100 * above / n, 4) if n else None,
        "percent_closed_below": round(100 * below / n, 4) if n else None,
        "mean_move_to_close_pct": round(float(np.mean(vals)), 6) if n else None,
        "median_move_to_close_pct": round(float(np.median(vals)), 6) if n else None,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    D = pl.read_parquet(f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet")
    D = D.filter(pl.col("close").is_not_null()).sort("date")
    dates = D["date"].to_list()
    closes = [float(np.round(x, 4)) for x in D["close"].to_list()]
    N = len(dates)
    start = dt.date.fromisoformat(a.start) if a.start else DEFAULT_START
    end = dt.date.fromisoformat(a.end) if a.end else dates[-1]
    idx = [i for i in range(N) if start <= dates[i] <= end]
    pdates = [dates[i] for i in idx]
    years = sorted({d.year for d in pdates})
    M = read_minutes(SYM, years, pdates) if pdates else {}
    vals, sel, alt = [], [], []
    notev = 0
    for i in idx:
        d = dates[i]
        g = M.get(d)
        if g is None or i == 0:
            notev += 1
            continue
        prev = closes[i - 1]
        close = closes[i]
        b = g.filter(pl.col("m") < NOON)
        p12 = float(b["close"][-1])
        if r6((p12 / prev - 1) * 100) >= 1:
            sel.append(str(d))
            vals.append((close / p12 - 1) * 100)
        # alternative: first minute the session is up 1% on the prior close, to the close
        lvl = float(np.round(prev * 1.01, 4))
        hs = g["high"].to_list()
        cs = g["close"].to_list()
        hit = next((k for k, h in enumerate(hs) if r6(h) >= r6(lvl)), None)
        if hit is not None:
            alt.append((close / cs[hit] - 1) * 100)
        elif r6(close) >= r6(lvl):  # only the closing price reaches the level
            alt.append(0.0)
    f = summ(vals)
    f["sessions_with_minute_bars"] = len(idx) - notev
    print(json.dumps({
        "what": "SPY sessions on which the price at 12:00 New York (close of the 11:59 bar) is at least 1% above the previous session's close; how many close above / below that 12:00 price, and the mean and median percent change from 12:00 to the close.",
        "period": [str(pdates[0]), str(pdates[-1])] if pdates else [None, None],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": len(sel),
        "figures": f,
        "alternatives": {
            "from the first minute SPY is up 1% on the prior close (entry = close of the first bar whose high reaches prior close * 1.01) to the close": {"figures": summ(alt)},
        },
        "conventions": [
            "only whole minute sessions are evaluable (" + str(notev) + " sessions of the period are not)",
            "price at 12:00 = close of the last one-minute bar starting before 12:00",
            "previous close and close = daily record close; prices rounded to 4 decimals, comparisons at 6",
            "'up 1%' = (price/previous close - 1)*100 >= 1 (at least, per the author's if_asked)",
            "default period 2016-01-01 to the last stored session",
        ],
        "first_selected": sel[:5],
    }))


if __name__ == "__main__":
    main()
