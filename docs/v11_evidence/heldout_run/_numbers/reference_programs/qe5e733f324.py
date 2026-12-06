"""QQQ, 2016 on: days whose open is at least 1% below the previous session's close; share that close above that day's open."""
import argparse
import datetime as dt
import glob
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "QQQ"
EARLY_CLOSE = {dt.date(*x) for x in [
    (2016, 11, 25), (2017, 7, 3), (2017, 11, 24), (2018, 7, 3), (2018, 11, 23), (2018, 12, 24), (2019, 7, 3),
    (2019, 11, 29), (2019, 12, 24), (2020, 11, 27), (2020, 12, 24), (2021, 11, 26), (2022, 11, 25), (2023, 7, 3),
    (2023, 11, 24), (2024, 7, 3), (2024, 11, 29), (2024, 12, 24), (2025, 7, 3), (2025, 11, 28), (2025, 12, 24),
    (2026, 11, 27), (2026, 12, 24)]}


def load_daily(sym):
    d = pl.read_parquet(f"{DATA}/yahoo/{sym}/underlying/trade/1d/v1/data/daily.parquet")
    d = d.filter(pl.col("close").is_not_null()).sort("date")
    return d.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")])


def minute_open(sym):
    """First regular-session bar open on whole minute sessions, by NY date."""
    files = sorted(glob.glob(f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data/*.parquet"))
    m = pl.concat([pl.read_parquet(f) for f in files])
    m = m.drop_nulls(["open", "high", "low", "close"])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(ny.dt.date().alias("date"),
                       (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
    m = m.with_columns(pl.when(pl.col("date").is_in(list(EARLY_CLOSE))).then(780).otherwise(960).alias("C"))
    m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort("ts")
    g = m.group_by("date").agg(pl.col("open").first().round(4).alias("mopen"), pl.col("m").min().alias("mn"),
                               pl.col("m").max().alias("mx"), pl.col("C").first())
    g = g.filter((pl.col("mn") <= 585) & (pl.col("mx") + 1 >= pl.col("C") - 15))
    return g.select("date", "mopen")


def r6(x):
    return np.round(x, 6)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2016-01-01")
    ap.add_argument("--end", default=None)
    a = ap.parse_args()
    d = load_daily(SYM)
    d = d.join(minute_open(SYM), on="date", how="left")
    d = d.with_columns(pl.col("close").shift(1).alias("prev_close"),
                       pl.coalesce("mopen", "open").alias("o"),
                       pl.col("mopen").is_not_null().alias("whole"))
    s = dt.date.fromisoformat(a.start)
    per = d.filter(pl.col("date") >= s)
    if a.end:
        per = per.filter(pl.col("date") <= dt.date.fromisoformat(a.end))
    rows = per.to_dicts()
    sel, hits, unknown = [], [], 0
    for r in rows:
        if r["prev_close"] is None or r["o"] is None:
            unknown += 1
            continue
        gap = (r["o"] / r["prev_close"] - 1) * 100
        if r6(gap) <= -1:
            sel.append(r["date"])
            if r6(r["close"]) > r6(r["o"]):
                hits.append(r["date"])
    n, k = len(sel), len(hits)
    out = {
        "what": "QQQ sessions whose open is >= 1% below the previous session's close; share of them whose close is above that session's open.",
        "period": [str(rows[0]["date"]), str(rows[-1]["date"])] if rows else [None, None],
        "sessions_in_period": len(rows),
        "sessions_meeting_conditions": n,
        "figures": {"gap_down_days": n, "closed_above_open": k, "closed_at_or_below_open": n - k,
                    "percent_closed_above_open": round(100 * k / n, 4) if n else None,
                    "not_evaluable_sessions": unknown,
                    "sessions_with_minute_bars": int(sum(1 for r in rows if r["whole"]))},
        "alternatives": {},
        "conventions": [
            "open = first one-minute bar's open (09:30 NY) on whole minute sessions, else the daily open",
            "gap = (open / previous session's daily close - 1) * 100, selected when <= -1 after rounding to 6 decimals",
            "close = daily close; 'above the open' is strict (>)",
            "prices rounded to 4 decimals on load; early closes at 13:00 from the NYSE calendar",
            "period default starts 2016-01-01 (first session 2016-01-04); its previous close is 2015-12-31",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
