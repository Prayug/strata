"""SPY, one-minute data: on sessions where the VIX closed above 25 the session before and SPY at 10:30 New York time is
below the previous session's close, the percent change from the 10:30 price to the close: mean, and share positive."""
import argparse
import datetime as dt
import glob
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "SPY"
EARLY_CLOSES = {
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03", "2019-11-29",
    "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03",
    "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24",
}
T = 630  # 10:30 New York


def r6(x):
    return float(np.round(x, 6))


def load_daily(path):
    d = pl.read_parquet(path).filter(pl.col("close").is_not_null()).sort("date")
    return [dict(date=r["date"], open=None if r["open"] is None else float(np.round(r["open"], 4)),
                 close=float(np.round(r["close"], 4))) for r in d.iter_rows(named=True)]


def load_minutes(sym):
    files = sorted(glob.glob(f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data/*.parquet"))
    m = pl.concat([pl.read_parquet(f) for f in files]).drop_nulls(["open", "high", "low", "close"])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(ny.dt.date().alias("d"), (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
    m = m.with_columns(pl.when(pl.col("d").cast(pl.Utf8).is_in(list(EARLY_CLOSES))).then(780).otherwise(960).alias("C"))
    m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort("ts")
    out = {}
    for (d,), g in m.group_by(["d"]):
        mm = g["m"].to_numpy()
        C = int(g["C"][0])
        if mm.min() <= 585 and mm.max() + 1 >= C - 15:
            out[d] = dict(C=C, m=mm, open=np.round(g["open"].to_numpy(), 4), close=np.round(g["close"].to_numpy(), 4))
    return out


def stats(v):
    v = np.array(v, dtype=float)
    n = len(v)
    if n == 0:
        return {"n": 0, "mean_pct": None, "median_pct": None, "up_days": 0, "percent_up": None}
    up = int((np.round(v, 6) > 0).sum())
    return {"n": n, "mean_pct": float(v.mean()), "median_pct": float(np.median(v)), "up_days": up,
            "percent_up": 100.0 * up / n}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2016-01-01")
    ap.add_argument("--end", default=None)
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start)
    end = dt.date.fromisoformat(a.end) if a.end else dt.date.max

    D = load_daily(f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet")
    V = {r["date"]: r["close"] for r in load_daily(glob.glob(f"{DATA}/cboe/VIX/underlying/*/1d/v1/data/daily.parquet")[0])}
    M = load_minutes(SYM)

    period = [i for i, r in enumerate(D) if start <= r["date"] <= end]
    main_v, alt_same_vix, alt_open_red, alt_both = [], [], [], []
    not_eval = 0
    for i in period:
        row = D[i]
        b = M.get(row["date"])
        if b is None or i == 0:
            not_eval += 1
            continue
        k = np.nonzero(b["m"] < T)[0]
        if k.size == 0 or b["C"] < T:
            not_eval += 1
            continue
        p1030 = float(b["close"][k[-1]])
        close = row["close"]
        prev_close = D[i - 1]["close"]
        day_open = float(b["open"][0])
        chg = (close / p1030 - 1) * 100
        vix_prev = V.get(D[i - 1]["date"])
        vix_same = V.get(row["date"])
        red_prev = r6(p1030) < r6(prev_close)
        red_open = r6(p1030) < r6(day_open)
        if vix_prev is not None and r6(vix_prev) > 25:
            if red_prev:
                main_v.append(chg)
            if red_open:
                alt_open_red.append(chg)
        if vix_same is not None and r6(vix_same) > 25:
            if red_prev:
                alt_same_vix.append(chg)
            if red_open:
                alt_both.append(chg)

    first = D[period[0]]["date"].isoformat() if period else None
    last = D[period[-1]]["date"].isoformat() if period else None
    print(json.dumps({
        "what": "SPY sessions with the previous session's VIX close > 25 and the 10:30 ET price below the previous session's close: percent change from the 10:30 price to the session close; mean, median and share of sessions with a positive change",
        "period": [first, last],
        "sessions_in_period": len(period),
        "sessions_meeting_conditions": len(main_v),
        "figures": {**stats(main_v), "not_evaluable_no_minute_bars": not_eval},
        "alternatives": {
            "same-day VIX close > 25, red vs previous close": {"figures": stats(alt_same_vix)},
            "previous-day VIX close > 25, red = 10:30 price below the day's open": {"figures": stats(alt_open_red)},
            "same-day VIX close > 25, red = 10:30 price below the day's open": {"figures": stats(alt_both)},
        },
        "conventions": [
            "price at 10:30 = close of the last one-minute bar starting before 10:30 (the 10:29 bar)",
            "close = daily record close; previous close = previous session's daily close",
            "VIX = VIX daily close on the date of the previous SPY session; > 25 strictly",
            "red = 10:30 price < previous close strictly; up = change > 0 after rounding to 6 decimals",
            "only whole minute sessions (2016 on); prices rounded to 4 decimals on load; day's open = first one-minute bar's open",
        ],
    }))


main()
