"""IWM, 2018-2025: days whose 09:30-09:35 bar is red (price at 09:35 below the session open) and whose price at 10:30
is below the session VWAP (anchored 09:30, bars before 10:30); median % move from the 10:30 price to the close, and the
share of those days that close below the 10:30 price."""
import argparse
import datetime as dt
import json
from fractions import Fraction

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "IWM"


def early_close(d: dt.date) -> bool:
    # NYSE 13:00 closes: day after Thanksgiving, July 3 (Mon-Thu), December 24 (Mon-Thu)
    if d.month == 11 and d.weekday() == 4:
        first = dt.date(d.year, 11, 1)
        thanks = first + dt.timedelta(days=(3 - first.weekday()) % 7 + 21)
        return d == thanks + dt.timedelta(days=1)
    if d.month == 7 and d.day == 3 and d.weekday() <= 3:
        return True
    if d.month == 12 and d.day == 24 and d.weekday() <= 3:
        return True
    return False


def r4(x):
    return float(np.round(x, 4))


def r6(x):
    return float(np.round(x, 6))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(2018, 1, 1)
    end = dt.date.fromisoformat(a.end) if a.end else dt.date(2025, 12, 31)

    D = pl.read_parquet(f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet")
    D = D.filter(pl.col("close").is_not_null()).sort("date")
    D = D.filter((pl.col("date") >= start) & (pl.col("date") <= end))
    sessions = D["date"].to_list()
    closes = {d: r4(c) for d, c in zip(D["date"].to_list(), D["close"].to_list())}

    frames = []
    for y in range(start.year, end.year + 1):
        p = f"{DATA}/alpaca/{SYM}/underlying/trade/1m/v1/data/{y}.parquet"
        try:
            frames.append(pl.read_parquet(p))
        except FileNotFoundError:
            pass
    M = pl.concat(frames) if frames else None
    bars = {}
    if M is not None:
        M = M.drop_nulls(["open", "high", "low", "close"]).with_columns(pl.col("volume").fill_null(0))
        M = M.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
        M = M.with_columns(
            pl.col("ny").dt.date().alias("d"),
            (pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("m"),
        ).filter((pl.col("m") >= 570) & (pl.col("m") < 960)).sort("ts")
        for key, g in M.group_by("d"):
            bars[key[0]] = g.sort("m")

    n_whole = 0
    sel = []
    values = []
    lower = 0
    not_eval = 0
    for d in sessions:
        C = 780 if early_close(d) else 960
        g = bars.get(d)
        whole = False
        if g is not None:
            g = g.filter(pl.col("m") < C)
            if g.height and g["m"][0] <= 585 and g["m"][-1] + 1 >= C - 15:
                whole = True
        if not whole:
            not_eval += 1
            continue
        n_whole += 1
        m = g["m"].to_list()
        o = [r4(x) for x in g["open"].to_list()]
        h = [r4(x) for x in g["high"].to_list()]
        l = [r4(x) for x in g["low"].to_list()]
        c = [r4(x) for x in g["close"].to_list()]
        v = g["volume"].to_list()
        sess_open = o[0]

        def price(T):
            idx = [k for k in range(len(m)) if m[k] < T]
            return c[idx[-1]] if idx else None

        p935 = price(575)
        p1030 = price(630)
        # VWAP exact
        N = 0
        Dn = 0
        for k in range(len(m)):
            if m[k] >= 630:
                break
            w = int(np.round(v[k]))
            if w <= 0:
                w = 1
            H, L, Cc = round(h[k] * 10000), round(l[k] * 10000), round(c[k] * 10000)
            N += (H + L + Cc) * w
            Dn += 3 * w
        vw = None
        if Dn:
            vw = round(Fraction(N, Dn)) / 10000  # Fraction round: half to even
        if p935 is None or p1030 is None or vw is None:
            not_eval += 1
            continue
        if not (r6(p935) < r6(sess_open)):
            continue
        if not (r6(p1030) < r6(vw)):
            continue
        close = closes[d]
        chg = (close / p1030 - 1) * 100
        sel.append(d)
        values.append(chg)
        if r6(close) < r6(p1030):
            lower += 1

    arr = np.array(values)
    n = len(values)
    out = {
        "what": "IWM sessions where price at 09:35 < session open and price at 10:30 < VWAP(09:30-10:30): % change from 10:30 price to daily close (median, mean) and share closing below the 10:30 price",
        "period": [str(sessions[0]), str(sessions[-1])] if sessions else [None, None],
        "sessions_in_period": len(sessions),
        "sessions_with_minute_bars": n_whole,
        "sessions_meeting_conditions": n,
        "figures": {
            "median_pct_move_1030_to_close": float(np.median(arr)) if n else None,
            "mean_pct_move_1030_to_close": float(np.mean(arr)) if n else None,
            "days_closing_below_1030_price": lower,
            "days": n,
            "percent_closing_below_1030_price": 100 * lower / n if n else None,
        },
        "alternatives": {},
        "conventions": [
            "red first 5-min bar = price at 09:35 (close of the 09:34 bar) below the session open (first bar's open)",
            "price at 10:30 = close of the last bar starting before 10:30",
            "VWAP: bars 09:30-10:29, typical price (H+L+C)/3, volume weights, rounded to 4 decimals exactly",
            "close = daily record close (Yahoo), prices rounded to 4 decimals, comparisons at 6 decimals",
            "only whole one-minute sessions; 'closes lower' strictly below the 10:30 price",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
