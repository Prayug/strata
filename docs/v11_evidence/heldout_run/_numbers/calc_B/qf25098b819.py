"""Reference: IWM, 2016 on. Days opening at least 0.5% below the previous close: share of days on which price trades
back up to the previous close before 12:00 New York time."""
import argparse
import datetime as dt
import glob
import json
import os

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "IWM"
EARLY = {dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03", "2019-11-29",
    "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03",
    "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24"]}


def r4(x):
    return None if x is None else float(np.round(x, 4))


def r6(x):
    return float(np.round(x, 6))


def load_minutes():
    files = sorted(glob.glob(os.path.join(DATA, "alpaca", SYM, "underlying", "trade", "1m", "v1", "data", "*.parquet")))
    m = pl.concat([pl.read_parquet(f) for f in files]).drop_nulls(["open", "high", "low", "close"])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(ny.dt.date().alias("d"),
                       (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
    out = {}
    for (d,), g in m.group_by(["d"]):
        c = 780 if d in EARLY else 960
        g = g.filter((pl.col("m") >= 570) & (pl.col("m") < c)).sort("m")
        if g.height == 0:
            continue
        ms = g["m"].to_list()
        if not (ms[0] <= 585 and ms[-1] + 1 >= c - 15):
            continue
        out[d] = (ms, [r4(v) for v in g["open"].to_list()], [r4(v) for v in g["high"].to_list()])
    return out


def touched(bars, level, t_end):
    ms, _, hi = bars
    for mm, h in zip(ms, hi):
        if mm >= t_end:
            break
        if r6(h) >= r6(level):
            return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(2016, 1, 1)
    end = dt.date.fromisoformat(a.end) if a.end else None

    d = pl.read_parquet(os.path.join(DATA, "yahoo", SYM, "underlying", "trade", "1d", "v1", "data", "daily.parquet"))
    d = d.filter(pl.col("close").is_not_null()).sort("date")
    dates = d["date"].to_list()
    dopen = [r4(v) for v in d["open"].to_list()]
    dclose = [r4(v) for v in d["close"].to_list()]
    M = load_minutes()

    idx = [i for i, x in enumerate(dates) if x >= start and (end is None or x <= end)]
    hits, misses, ne = [], [], []
    hits_incl = 0
    alt_level_sel = 0
    for i in idx:
        if i == 0:
            ne.append(dates[i])
            continue
        prev = dclose[i - 1]
        bars = M.get(dates[i])
        op = bars[1][0] if bars else dopen[i]
        if op is None:
            ne.append(dates[i])
            continue
        chg = (op / prev - 1) * 100
        lvl = r4(prev * 0.995)
        if r6(op) <= r6(lvl):
            alt_level_sel += 1
        if not (r6(chg) <= r6(-0.5)):
            continue
        if bars is None:
            ne.append(dates[i])
            continue
        if touched(bars, prev, 720):
            hits.append(dates[i])
        else:
            misses.append(dates[i])
        if touched(bars, prev, 721):
            hits_incl += 1

    k, n = len(hits), len(hits) + len(misses)
    pd_ = [dates[i] for i in idx]
    out = {
        "what": "IWM sessions whose open is at least 0.5% below the previous session's close: percentage on which some "
                "one-minute bar from 09:30 up to (not including) 12:00 New York time has a high at or above that previous close.",
        "period": [str(pd_[0]), str(pd_[-1])] if pd_ else [None, None],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": n,
        "figures": {"percent touching previous close before 12:00": (100.0 * k / n) if n else None,
                    "days touching": k, "days gapped down >= 0.5%": n,
                    "gap-down days without whole one-minute sessions (left out)": len(ne)},
        "alternatives": {
            "at or before 12:00 (12:00 bar included)": {"figures": {
                "percent touching previous close": (100.0 * hits_incl / n) if n else None,
                "days touching": hits_incl, "days gapped down >= 0.5%": n}},
        },
        "conventions": [
            "Prices rounded to 4 decimals on load; comparisons on values rounded to 6 decimals.",
            "Open = first one-minute bar's open on a whole minute session; previous close = previous daily-record (Yahoo) close.",
            "Gap condition: (open / previous close - 1) * 100 <= -0.5.",
            "Window 09:30 to 12:00: bars starting 09:30 through 11:59; a touch is a bar high >= previous close (it need not hold).",
            "Sessions without whole one-minute sessions are not evaluable and left out (none before 2016-01-04 are in the period).",
            "Gap days counted with a level rule open <= round(prev*0.995,4): " + str(alt_level_sel) + " (incl. any not evaluable).",
        ],
    }
    print(json.dumps(out, default=str))


if __name__ == "__main__":
    main()
