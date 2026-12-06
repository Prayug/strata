"""SPY: on sessions where the 15:00 New York price is at least 1% above the previous session's close, the absolute
percent move from the 15:00 price to the session close: median and 90th percentile (plus signed-move extras)."""
import argparse
import datetime as dt
import glob
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
DAILY = f"{DATA}/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet"
MINUTES = f"{DATA}/alpaca/SPY/underlying/trade/1m/v1/data/*.parquet"


def thanksgiving(y):
    d = dt.date(y, 11, 1)
    first_thu = d + dt.timedelta(days=(3 - d.weekday()) % 7)
    return first_thu + dt.timedelta(days=21)


def early_closes(years):
    """NYSE 13:00 closes: July 3 (when a weekday and July 4 is a Tue-Fri), the day after Thanksgiving,
    Dec 24 (when Mon-Thu)."""
    out = set()
    for y in years:
        j3 = dt.date(y, 7, 3)
        if j3.weekday() <= 3 and dt.date(y, 7, 4).weekday() <= 4:  # Mon-Thu, July 4 Tue-Fri
            out.add(j3)
        out.add(thanksgiving(y) + dt.timedelta(days=1))
        c24 = dt.date(y, 12, 24)
        if c24.weekday() <= 3:
            out.add(c24)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()

    D = pl.read_parquet(DAILY).select("date", "close").drop_nulls("close").sort("date")
    dates = D["date"].to_list()
    closes = np.round(D["close"].to_numpy().astype(float), 4)
    prev_close = {dates[i]: (closes[i - 1] if i > 0 else None) for i in range(len(dates))}
    close_of = dict(zip(dates, closes))

    M = pl.concat([pl.read_parquet(f) for f in sorted(glob.glob(MINUTES))])
    M = M.drop_nulls(["open", "high", "low", "close"])
    M = M.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("t"))
    M = M.with_columns(pl.col("t").dt.date().alias("d"),
                       (pl.col("t").dt.hour().cast(pl.Int32) * 60 + pl.col("t").dt.minute().cast(pl.Int32)).alias("m"))
    first_min = M["d"].min()
    years = range(first_min.year, dates[-1].year + 1)
    ec = early_closes(years)
    M = M.with_columns(pl.col("d").is_in(sorted(ec)).alias("early"))
    M = M.with_columns(pl.when(pl.col("early")).then(780).otherwise(960).alias("C"))
    M = M.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort("ts")
    per = M.group_by("d").agg(
        pl.col("m").min().alias("mn"), pl.col("m").max().alias("mx"), pl.col("C").first().alias("C"),
        pl.col("close").filter(pl.col("m") < 900).last().alias("p1500_raw"))
    per = per.with_columns(((pl.col("mn") <= 585) & (pl.col("mx") + 1 >= pl.col("C") - 15)).alias("whole"))
    info = {r["d"]: r for r in per.iter_rows(named=True)}

    start = dt.date.fromisoformat(a.start) if a.start else first_min  # default: the one-minute history
    end = dt.date.fromisoformat(a.end) if a.end else dates[-1]
    period = [d for d in dates if start <= d <= end]

    sel, vals, signed = [], [], []
    not_eval = 0
    for d in period:
        r = info.get(d)
        pc = prev_close[d]
        if r is None or not r["whole"] or r["C"] != 960 or r["p1500_raw"] is None or pc is None or pc == 0:
            not_eval += 1  # 15:00 price has no value (no whole minute session, early close) or no previous close
            continue
        p = float(np.round(r["p1500_raw"], 4))
        chg = (p / pc - 1) * 100
        if np.round(chg, 6) >= np.round(1.0, 6):
            c = float(close_of[d])
            mv = (c / p - 1) * 100
            sel.append(d)
            signed.append(mv)
            vals.append(abs(mv))

    v = np.array(vals)
    s = np.array(signed)
    n = len(v)
    figs = {
        "n_sessions": n,
        "median_abs_move_pct": float(np.median(v)) if n else None,
        "p90_abs_move_pct": float(np.percentile(v, 90)) if n else None,
        "mean_abs_move_pct": float(v.mean()) if n else None,
    }
    alt = {
        "signed move 15:00 to close (extra)": {"figures": {
            "median_signed_move_pct": float(np.median(s)) if n else None,
            "mean_signed_move_pct": float(s.mean()) if n else None,
            "sessions_adding_to_gain": int((np.round(s, 6) > 0).sum()),
            "sessions_giving_back": int((np.round(s, 6) < 0).sum()),
            "sessions_flat": int((np.round(s, 6) == 0).sum()),
            "pct_adding_to_gain": float(100 * (np.round(s, 6) > 0).sum() / n) if n else None,
        }}
    }
    print(json.dumps({
        "what": "SPY sessions whose 15:00 NY price (close of the 14:59 bar) is >= 1% above the previous session's daily "
                "close: absolute % move from that 15:00 price to the session's daily close; median and 90th percentile.",
        "period": [str(period[0]), str(period[-1])] if period else [None, None],
        "sessions_in_period": len(period),
        "sessions_meeting_conditions": n,
        "figures": figs,
        "alternatives": alt,
        "conventions": [
            "price at 15:00 = close of the last one-minute bar starting before 15:00 (the 14:59 bar), whole minute sessions only",
            "previous close and the 16:00 close = daily record close (Yahoo daily), rounded to 4 decimals",
            "prices rounded to 4 decimals; the >= 1% test made on values rounded to 6 decimals",
            "early-close days (13:00) have no 15:00 price and are left out; sessions without whole minute bars left out",
            f"not evaluable sessions in period: {not_eval}",
            "percentile: numpy linear interpolation",
            "default period: first one-minute session (2016-01-04) to the last stored session",
        ],
    }))


if __name__ == "__main__":
    main()
