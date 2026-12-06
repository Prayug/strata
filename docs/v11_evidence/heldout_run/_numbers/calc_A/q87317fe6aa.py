"""Reference: IWM first hour of the session (09:30 -> 10:30 New York = 08:30 -> 09:30 Central), median absolute % change."""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "IWM"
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
    m = m.with_columns(pl.when(pl.col("d").is_in(list(EARLY))).then(780).otherwise(960).alias("C"))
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
    agg = M.group_by("d").agg(
        pl.col("open").first().alias("o"),
        pl.col("close").filter(pl.col("m") < 630).last().alias("p1030"),
        pl.col("high").filter(pl.col("m") < 630).max().alias("hi"),
        pl.col("low").filter(pl.col("m") < 630).min().alias("lo"),
    )
    A = {r[0]: r[1:] for r in agg.iter_rows()}
    chg, rng, rng_o, no_value = [], [], [], 0
    for date in P["date"].to_list():
        if date not in whole or date not in A or A[date][1] is None:
            no_value += 1
            continue
        o, p, hi, lo = A[date]
        chg.append((p / o - 1) * 100)
        rng.append((hi / lo - 1) * 100)
        rng_o.append((hi - lo) / o * 100)
    rg_o = np.array(rng_o)
    v = np.array(chg)
    av = np.abs(v)
    rg = np.array(rng)
    n = len(v)
    out = {
        "what": "IWM, each whole one-minute session: absolute % change from the session open (09:30 New York, first bar's open) to the price at 10:30 New York (close of the 10:29 bar), i.e. 08:30-09:30 Central; median (and mean) over all minute sessions.",
        "period": [str(P["date"].min()), str(P["date"].max())],
        "sessions_in_period": P.height,
        "sessions_meeting_conditions": n,
        "figures": {
            "n": n,
            "median_abs_change_pct": float(np.median(av)) if n else None,
            "mean_abs_change_pct": float(av.mean()) if n else None,
            "median_signed_change_pct": float(np.median(v)) if n else None,
            "sessions_no_value": no_value,
        },
        "alternatives": {
            "the hour's high-to-low range instead of its start-to-end change": {"figures": {
                "n": n,
                "median_range_pct_high_over_low": float(np.median(rg)) if n else None,
                "mean_range_pct_high_over_low": float(rg.mean()) if n else None,
                "median_range_pct_of_open": float(np.median(rg_o)) if n else None}},
        },
        "conventions": [
            "the times are read as Central (author's intent): 08:30-09:30 Central = 09:30-10:30 New York",
            "start = the session's open = first one-minute bar's open (price at 09:30 = open)",
            "end = price at 10:30 = close of the last bar starting before 10:30 (the 10:29 bar)",
            "only whole minute sessions (2016-01-04 on); prices rounded to 4 decimals on load",
            "range alternative: highest high / lowest low of the bars 09:30-10:29, as (high/low - 1) * 100, or (high - low) / open * 100",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
