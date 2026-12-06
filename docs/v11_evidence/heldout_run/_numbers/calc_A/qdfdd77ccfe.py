"""Reference: SPY power hour (15:00 -> 16:00 New York), how often up, and the typical move, over the one-minute history."""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "SPY"
# NYSE early closes (13:00) in the span of the stored one-minute bars (checked against the bars: last bar 12:59).
EARLY = {dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03", "2019-11-29",
    "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03",
    "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24"]}


def r4(s: pl.Series) -> pl.Series:
    return pl.Series(s.name, np.round(s.to_numpy().astype(float), 4))


def load_daily(sym):
    d = pl.read_parquet(f"{DATA}/yahoo/{sym}/underlying/trade/1d/v1/data/daily.parquet")
    d = d.filter(pl.col("close").is_not_null()).sort("date")
    return d.with_columns([r4(d[c]) for c in ("open", "high", "low", "close")])


def load_minutes(sym):
    m = pl.read_parquet(f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data/*.parquet")
    m = m.drop_nulls(["open", "high", "low", "close"])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(ny.dt.date().alias("d"),
                       (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
    m = m.with_columns(pl.col("d").is_in(list(EARLY)).alias("early"))
    m = m.with_columns(pl.when(pl.col("early")).then(780).otherwise(960).alias("C"))
    m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort("ts")
    m = m.with_columns([r4(m[c]) for c in ("open", "high", "low", "close")])
    g = m.group_by("d").agg(pl.col("m").min().alias("first"), pl.col("m").max().alias("last"), pl.col("C").first())
    whole = set(g.filter((pl.col("first") <= 585) & (pl.col("last") + 1 >= pl.col("C") - 15))["d"].to_list())
    return m, whole


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    D = load_daily(SYM)
    M, whole = load_minutes(SYM)
    start = dt.date.fromisoformat(a.start) if a.start else M["d"].min()
    end = dt.date.fromisoformat(a.end) if a.end else D["date"].max()
    P = D.filter((pl.col("date") >= start) & (pl.col("date") <= end))
    # price at 15:00 = close of the last bar with m < 900 ; end = the session's close (daily record)
    p15 = (M.filter(pl.col("m") < 900).group_by("d").agg(pl.col("close").last().alias("p15"),
                                                          pl.col("C").first()))
    last_bar = M.group_by("d").agg(pl.col("close").last().alias("lastbar"))
    rows = []
    for date, close in zip(P["date"].to_list(), P["close"].to_list()):
        rows.append((date, close))
    p15m = {d: (p, c) for d, p, c in p15.iter_rows()}
    lbm = dict(last_bar.iter_rows())
    vals, vals_alt, up, down, flat, up_alt = [], [], 0, 0, 0, 0
    no_value = 0
    for date, close in rows:
        if date not in whole or date in EARLY or date not in p15m:
            no_value += 1
            continue
        s = p15m[date][0]
        ch = (close / s - 1) * 100
        vals.append(ch)
        a_, b_ = np.round(close, 6), np.round(s, 6)
        up += a_ > b_
        down += a_ < b_
        flat += a_ == b_
        lb = lbm[date]
        vals_alt.append((lb / s - 1) * 100)
        up_alt += np.round(lb, 6) > b_
    n = len(vals)
    v = np.array(vals)
    va = np.array(vals_alt)
    out = {
        "what": "SPY, each whole one-minute session with a 15:00 New York price (early closes excluded): % change from the price at 15:00 (close of the 14:59 bar) to the session close; count/percent of sessions ending higher, and mean/median change.",
        "period": [str(P["date"].min()), str(P["date"].max())],
        "sessions_in_period": P.height,
        "sessions_meeting_conditions": n,
        "figures": {
            "sessions_up": int(up), "sessions_down": int(down), "sessions_flat": int(flat), "n": n,
            "percent_up": 100 * up / n if n else None,
            "mean_change_pct": float(v.mean()) if n else None,
            "median_change_pct": float(np.median(v)) if n else None,
            "median_abs_change_pct": float(np.median(np.abs(v))) if n else None,
            "mean_abs_change_pct": float(np.mean(np.abs(v))) if n else None,
            "sessions_no_value": no_value,
        },
        "alternatives": {
            "end price = close of the last one-minute bar (15:59) instead of the daily close": {"figures": {
                "sessions_up": int(up_alt), "n": n, "percent_up": 100 * up_alt / n if n else None,
                "mean_change_pct": float(va.mean()) if n else None,
                "median_change_pct": float(np.median(va)) if n else None}},
        },
        "conventions": [
            "price at 15:00 = close of the last bar starting before 15:00 (the 14:59 bar)",
            "session close = daily record's close (PLAN_CALCULATION section 3)",
            "only whole minute sessions; early-close days (13:00) have no 15:00 price and are excluded",
            "prices rounded to 4 decimals on load; up/down compared on 6-decimal rounding",
            "default period: from the first session with one-minute bars (2016-01-04) to the latest stored session",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
