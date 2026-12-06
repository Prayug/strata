"""Reference for q7c1fd2ea2b: SPY open-to-close move by weekday on sessions whose previous session's VIX close was
above 25; mean move in percent and share closing above the open. 2008 to the present by default."""
import argparse
import glob
import json
from datetime import date

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "SPY"
EARLY = {date.fromisoformat(s) for s in [
    "2015-11-27", "2015-12-24", "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24",
    "2019-07-03", "2019-11-29", "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03",
    "2023-11-24", "2024-07-03", "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27",
    "2026-12-24"]}
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]


def r6(x):
    return np.round(x, 6)


def load_daily(sym):
    df = pl.read_parquet(f"{DATA}/yahoo/{sym}/underlying/trade/1d/v1/data/daily.parquet")
    df = df.filter(pl.col("close").is_not_null()).sort("date")
    return df.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")])


def load_vix():
    files = glob.glob(f"{DATA}/cboe/VIX/underlying/*/1d/v1/data/daily.parquet")
    df = pl.read_parquet(files[0]).filter(pl.col("close").is_not_null())
    df = df.with_columns(pl.col("close").round(4))
    return dict(zip(df["date"].to_list(), df["close"].to_list()))


def minute_opens(sym):
    """{date: first bar's open} on whole minute sessions."""
    files = sorted(glob.glob(f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data/*.parquet"))
    df = pl.concat([pl.read_parquet(f) for f in files]).drop_nulls(["open", "high", "low", "close"])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    df = df.with_columns(ny.dt.date().alias("d"),
                         (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
    df = df.with_columns(pl.when(pl.col("d").is_in(list(EARLY))).then(780).otherwise(960).alias("C"))
    df = df.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).with_columns(pl.col("open").round(4)).sort("ts")
    g = df.group_by("d").agg(pl.col("m").min().alias("a"), pl.col("m").max().alias("b"), pl.col("C").first(),
                             pl.col("open").first().alias("mopen"))
    g = g.filter((pl.col("a") <= 585) & (pl.col("b") + 1 >= pl.col("C") - 15))
    return dict(zip(g["d"].to_list(), g["mopen"].to_list()))


def by_weekday(rows):
    """rows: list of (weekday 0-4, move percent, green bool)."""
    out = {}
    for wd, name in enumerate(DAYS):
        mv = [m for w, m, _ in rows if w == wd]
        g = sum(1 for w, _, gr in rows if w == wd and gr)
        n = len(mv)
        out[f"{name} n"] = n
        out[f"{name} mean move %"] = float(np.mean(mv)) if n else None
        out[f"{name} green (k)"] = g
        out[f"{name} green %"] = 100 * g / n if n else None
    mv = [m for _, m, _ in rows]
    g = sum(1 for _, _, gr in rows if gr)
    out["All n"] = len(mv)
    out["All mean move %"] = float(np.mean(mv)) if mv else None
    out["All green %"] = 100 * g / len(mv) if mv else None
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = date.fromisoformat(a.start) if a.start else date(2008, 1, 1)
    end = date.fromisoformat(a.end) if a.end else None

    d = load_daily(SYM)
    vix = load_vix()
    mo = minute_opens(SYM)
    dates = d["date"].to_list()
    dopen = d["open"].to_list()
    close = d["close"].to_list()
    period = [i for i, x in enumerate(dates) if x >= start and (end is None or x <= end)]

    def run(vix_offset, minute_open=True):
        rows, notev = [], 0
        for i in period:
            j = i + vix_offset
            v = vix.get(dates[j]) if j >= 0 else None
            if v is None:
                notev += 1
                continue
            if not (r6(v) > r6(25.0)):
                continue
            op = mo.get(dates[i], dopen[i]) if minute_open else dopen[i]
            if op is None or op == 0:
                notev += 1
                continue
            mv = (close[i] / op - 1) * 100
            rows.append((dates[i].weekday(), mv, bool(r6(close[i]) > r6(op))))
        return rows, notev

    rows, notev = run(-1)
    rows_same, _ = run(0)
    rows_daily_open, _ = run(-1, minute_open=False)
    pd_ = [dates[i] for i in period]
    figs = by_weekday(rows)
    figs["not evaluable (no VIX row for previous session)"] = notev
    out = {
        "what": "SPY sessions whose previous session's VIX close was above 25: per weekday, the mean open-to-close move "
                "(close/open - 1, percent) and the share of sessions closing above their open.",
        "period": [str(pd_[0]), str(pd_[-1])] if pd_ else [None, None],
        "sessions_in_period": len(period),
        "sessions_meeting_conditions": len(rows),
        "figures": figs,
        "alternatives": {
            "same session's VIX close instead of the previous session's": {"figures": by_weekday(rows_same)},
            "daily-record open throughout (not the first minute bar's open)": {"figures": by_weekday(rows_daily_open)},
        },
        "conventions": [
            "VIX of the previous session = the VIX daily close dated on SPY's previous session (session i-1); strictly above 25, compared at 6 decimals; a missing VIX row makes the session not evaluable.",
            "Open = first one-minute bar's open on a whole minute session (2016-01-04 on), else the daily record's open (PLAN_CALCULATION section 3); close = daily record's close.",
            "Move = (close / open - 1) * 100; green = close strictly above open.",
            "Default period 2008-01-01 to the last stored session.",
            "Prices rounded to 4 decimals on load.",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
