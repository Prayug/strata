"""QQQ from 2016: among sessions whose 10:00 New York price is more than 0.4% above the session open, the share whose
close is above the 10:00 price; the same share over every evaluable session as a baseline.

Reads only the stored price files (absolute paths). Conventions of PLAN_CALCULATION.md sections 1 to 5."""
import argparse
import datetime as dt
import glob
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "QQQ"
DAILY = f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet"
MINUTES = f"{DATA}/alpaca/{SYM}/underlying/trade/1m/v1/data/*.parquet"

# NYSE early closes (13:00) in the span of the stored minute bars (checked against the bars: these are the sessions
# whose bars stop at 12:59).
EARLY = {dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03", "2019-11-29",
    "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03",
    "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24"]}

T10 = 600  # 10:00 New York, minute of day
THRESH = 0.4


def r6(x):
    return np.round(x, 6)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2016-01-01")
    ap.add_argument("--end", default=None)
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start)
    end = dt.date.fromisoformat(a.end) if a.end else dt.date(9999, 12, 31)

    d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    d = d.filter((pl.col("date") >= start) & (pl.col("date") <= end))
    dates = d["date"].to_list()
    closes = np.round(d["close"].to_numpy().astype(np.float64), 4)

    files = sorted(glob.glob(MINUTES))
    years = {x.year for x in dates}
    files = [f for f in files if int(f.rsplit("/", 1)[1].split(".")[0]) in years]
    info = {}
    if files:
        m = pl.concat([pl.read_parquet(f) for f in files])
        m = m.drop_nulls(["open", "high", "low", "close"])
        ny = pl.col("ts").dt.convert_time_zone("America/New_York")
        m = m.with_columns(ny.dt.date().alias("d"),
                           (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
        m = m.filter((pl.col("d") >= start) & (pl.col("d") <= end))
        m = m.with_columns(pl.when(pl.col("d").is_in(sorted(EARLY))).then(780).otherwise(960).alias("C"))
        m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort(["d", "m"])
        g = m.group_by("d").agg(
            pl.col("m").first().alias("first_m"), pl.col("m").last().alias("last_m"), pl.col("C").first().alias("C"),
            pl.col("open").first().alias("open1"),
            pl.col("close").filter(pl.col("m") < T10).last().alias("p10"))
        for row in g.iter_rows(named=True):
            whole = row["first_m"] <= 585 and row["last_m"] + 1 >= row["C"] - 15
            if whole:
                info[row["d"]] = (np.round(row["open1"], 4),
                                  None if row["p10"] is None else np.round(row["p10"], 4))

    k = n = k_b = n_b = 0
    not_eval = 0
    selected = 0
    for date, close in zip(dates, closes):
        if date not in info or info[date][1] is None:
            not_eval += 1  # no minute bars: the 10:00 price has no value
            continue
        op, p10 = info[date]
        chg = (p10 / op - 1) * 100
        cond = r6(chg) > r6(THRESH)
        out = r6(close) > r6(p10)
        n_b += 1
        k_b += int(out)
        if cond:
            selected += 1
            n += 1
            k += int(out)

    res = {
        "what": "QQQ: among sessions whose 10:00 NY price is more than 0.4% above the session open (first minute bar's open), the share whose daily close is above the 10:00 price; baseline: the same share over every session with whole minute bars.",
        "period": [str(dates[0]), str(dates[-1])] if dates else [None, None],
        "sessions_in_period": len(dates),
        "sessions_meeting_conditions": selected,
        "figures": {
            "signal days (n)": n,
            "signal days closing above 10:00 price (k)": k,
            "percent close above 10:00 price on signal days": (100.0 * k / n) if n else None,
            "baseline evaluable days (n)": n_b,
            "baseline days closing above 10:00 price (k)": k_b,
            "baseline percent close above 10:00 price": (100.0 * k_b / n_b) if n_b else None,
            "sessions not evaluable (no whole minute bars)": not_eval,
        },
        "alternatives": {},
        "conventions": [
            "price at 10:00 = close of the last one-minute bar starting before 10:00 NY (the 09:59 bar)",
            "open = the first regular-session minute bar's open on a whole minute session",
            "close = the daily record's close (Yahoo), rounded to 4 decimals",
            "first-30-minute change = (p10:00 / open - 1) * 100, compared > 0.4 after rounding to 6 decimals; close > p10:00 strictly",
            "only whole minute sessions (first bar by 09:45, last bar within 15 minutes of the close; 13:00 close on early-close days) are evaluable",
            "period default: 2016-01-01 to the last stored session",
        ],
    }
    print(json.dumps(res))


if __name__ == "__main__":
    main()
