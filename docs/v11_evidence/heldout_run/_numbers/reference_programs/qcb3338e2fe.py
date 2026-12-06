"""SPY Mondays from 2010 to the latest stored date: share of Mondays whose close is strictly above that day's open."""
import argparse
import datetime as dt
import json
from pathlib import Path

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "SPY"
EARLY = {dt.date.fromisoformat(s) for s in (
    "2016-11-25 2017-07-03 2017-11-24 2018-07-03 2018-11-23 2018-12-24 2019-07-03 2019-11-29 2019-12-24 "
    "2020-11-27 2020-12-24 2021-11-26 2022-11-25 2023-07-03 2023-11-24 2024-07-03 2024-11-29 2024-12-24 "
    "2025-07-03 2025-11-28 2025-12-24 2026-11-27 2026-12-24").split()}
DEFAULT_START = dt.date(2010, 1, 1)


def minute_first_open():
    folder = Path(f"{DATA}/alpaca/{SYM}/underlying/trade/1m/v1/data")
    m = pl.concat([pl.read_parquet(f) for f in sorted(folder.glob("*.parquet"))])
    m = m.drop_nulls(["open", "high", "low", "close"])
    m = m.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
    m = m.with_columns(pl.col("ny").dt.date().alias("d"),
                       (pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("m"))
    out = {}
    for (d,), g in m.group_by(["d"]):
        C = 780 if d in EARLY else 960
        g = g.filter((pl.col("m") >= 570) & (pl.col("m") < C)).sort("m")
        if g.height and g["m"][0] <= 585 and g["m"][-1] + 1 >= C - 15:
            out[d] = float(np.round(g["open"][0], 4))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    D = pl.read_parquet(f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet")
    D = D.filter(pl.col("close").is_not_null()).sort("date").with_columns(pl.col("open").round(4), pl.col("close").round(4))
    mo = minute_first_open()
    start = dt.date.fromisoformat(a.start) if a.start else DEFAULT_START
    end = dt.date.fromisoformat(a.end) if a.end else None
    rows = [(d, o, c) for d, o, c in zip(D["date"].to_list(), D["open"].to_list(), D["close"].to_list())
            if d >= start and (end is None or d <= end)]
    mondays = [r for r in rows if r[0].weekday() == 0]
    k = sum(1 for d, o, c in mondays if np.round(c, 6) > np.round(mo.get(d, o), 6))
    kd = sum(1 for d, o, c in mondays if np.round(c, 6) > np.round(o, 6))
    n = len(mondays)
    out = {
        "what": "SPY Mondays: share with the close strictly above the same day's open.",
        "period": [str(rows[0][0]), str(rows[-1][0])] if rows else [None, None],
        "sessions_in_period": len(rows),
        "sessions_meeting_conditions": n,
        "figures": {"mondays": n, "close_above_open": k, "percent": (100 * k / n) if n else None},
        "alternatives": {
            "open taken from the daily record on every Monday (not the first one-minute bar)": {"figures": {
                "mondays": n, "close_above_open": kd, "percent": (100 * kd / n) if n else None}}},
        "conventions": [
            "prices rounded to 4 decimals on load; compared on values rounded to 6 decimals; above = strictly above",
            "open = first one-minute bar's open on whole minute sessions (2016 on), else the daily record's open (published convention)",
            "close = daily record's close",
            "Monday = a session dated on a Monday (Monday holidays have no session)",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
