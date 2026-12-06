"""SPY over the whole stored history: the percentage of sessions whose close is above the same session's open, and n.

Reads only the stored price files (absolute paths). Conventions of PLAN_CALCULATION.md sections 1 to 5: the session's
`open` is the first regular-session minute bar's open on a whole minute session, else the daily record's open; the
close is the daily record's close. The alternative reading uses the daily record's open on every session."""
import argparse
import datetime as dt
import glob
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "SPY"
DAILY = f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet"
MINUTES = f"{DATA}/alpaca/{SYM}/underlying/trade/1m/v1/data/*.parquet"

# NYSE early closes (13:00) in the span of the stored minute bars.
EARLY = [dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03", "2019-11-29",
    "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03",
    "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24"]]


def r6(x):
    return np.round(x, 6)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default=None)
    ap.add_argument("--end", default=None)
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(1, 1, 1)
    end = dt.date.fromisoformat(a.end) if a.end else dt.date(9999, 12, 31)

    d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    d = d.filter((pl.col("date") >= start) & (pl.col("date") <= end))
    dates = d["date"].to_list()
    closes = np.round(d["close"].to_numpy().astype(np.float64), 4)
    dopen = d["open"].to_list()

    years = {x.year for x in dates}
    files = [f for f in sorted(glob.glob(MINUTES)) if int(f.rsplit("/", 1)[1].split(".")[0]) in years]
    first_open = {}
    if files:
        m = pl.concat([pl.read_parquet(f) for f in files]).drop_nulls(["open", "high", "low", "close"])
        ny = pl.col("ts").dt.convert_time_zone("America/New_York")
        m = m.with_columns(ny.dt.date().alias("d"),
                           (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
        m = m.filter((pl.col("d") >= start) & (pl.col("d") <= end))
        m = m.with_columns(pl.when(pl.col("d").is_in(EARLY)).then(780).otherwise(960).alias("C"))
        m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort(["d", "m"])
        g = m.group_by("d").agg(pl.col("m").first().alias("f"), pl.col("m").last().alias("l"),
                                pl.col("C").first().alias("C"), pl.col("open").first().alias("o"))
        for row in g.iter_rows(named=True):
            if row["f"] <= 585 and row["l"] + 1 >= row["C"] - 15:
                first_open[row["d"]] = float(np.round(row["o"], 4))

    k = n = 0
    k_alt = n_alt = 0
    eq = 0
    minute_open_used = 0
    for date, c, od in zip(dates, closes, dopen):
        if date in first_open:
            o = first_open[date]
            minute_open_used += 1
        else:
            o = None if od is None else float(np.round(od, 4))
        if o is not None:
            n += 1
            k += int(r6(c) > r6(o))
            eq += int(r6(c) == r6(o))
        if od is not None:
            o2 = float(np.round(od, 4))
            n_alt += 1
            k_alt += int(r6(c) > r6(o2))

    res = {
        "what": "SPY: the share of sessions whose daily close is strictly above the same session's open, over the period (default: the whole stored history from 1993).",
        "period": [str(dates[0]), str(dates[-1])] if dates else [None, None],
        "sessions_in_period": len(dates),
        "sessions_meeting_conditions": k,
        "figures": {
            "sessions counted (n)": n,
            "sessions closing above open (k)": k,
            "percent closing above open": (100.0 * k / n) if n else None,
            "sessions closing equal to open": eq,
        },
        "alternatives": {
            "open taken from the daily record on every session (also after 2016)": {"figures": {
                "sessions counted (n)": n_alt,
                "sessions closing above open (k)": k_alt,
                "percent closing above open": (100.0 * k_alt / n_alt) if n_alt else None,
            }},
        },
        "conventions": [
            "close = the daily record's close (Yahoo), rounded to 4 decimals",
            f"open = the first regular-session minute bar's open on a whole minute session ({minute_open_used} sessions in the period, from 2016), else the daily record's open; PLAN_CALCULATION section 3. The alternative uses the daily open throughout",
            "close above open is strict (a close equal to the open does not count), compared after rounding to 6 decimals",
            "n = every session of the daily record in the period",
        ],
    }
    print(json.dumps(res))


if __name__ == "__main__":
    main()
