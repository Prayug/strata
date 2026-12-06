"""QQQ, 2016 onward: sessions that trade below the previous session's low, split by when the first trade below it
happens (before 10:30 New York time, or at 10:30 or later); for each group, how many close above that low."""
import argparse
import datetime as dt
import glob
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "QQQ"
EARLY_CLOSES = {
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03", "2019-11-29",
    "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03",
    "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24",
}
CUT = 630  # 10:30 New York


def r6(x):
    return float(np.round(x, 6))


def load_daily(sym):
    d = pl.read_parquet(f"{DATA}/yahoo/{sym}/underlying/trade/1d/v1/data/daily.parquet")
    d = d.filter(pl.col("close").is_not_null()).sort("date")
    return [
        dict(date=r["date"], open=None if r["open"] is None else float(np.round(r["open"], 4)),
             high=None if r["high"] is None else float(np.round(r["high"], 4)),
             low=None if r["low"] is None else float(np.round(r["low"], 4)), close=float(np.round(r["close"], 4)))
        for r in d.iter_rows(named=True)
    ]


def load_minutes(sym):
    files = sorted(glob.glob(f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data/*.parquet"))
    m = pl.concat([pl.read_parquet(f) for f in files])
    m = m.drop_nulls(["open", "high", "low", "close"])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(ny.dt.date().alias("d"), (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
    m = m.with_columns(pl.when(pl.col("d").cast(pl.Utf8).is_in(list(EARLY_CLOSES))).then(780).otherwise(960).alias("C"))
    m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort("ts")
    out = {}
    for (d,), g in m.group_by(["d"]):
        mm = g["m"].to_numpy()
        C = int(g["C"][0])
        if mm.min() <= 585 and mm.max() + 1 >= C - 15:
            out[d] = dict(C=C, m=mm, open=np.round(g["open"].to_numpy(), 4), high=np.round(g["high"].to_numpy(), 4),
                          low=np.round(g["low"].to_numpy(), 4), close=np.round(g["close"].to_numpy(), 4))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2016-01-01")
    ap.add_argument("--end", default=None)
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start)
    end = dt.date.fromisoformat(a.end) if a.end else dt.date.max

    D = load_daily(SYM)
    M = load_minutes(SYM)

    def sess_low(row):
        b = M.get(row["date"])
        if b is not None:
            return float(min(b["low"].min(), row["close"]))
        return row["low"]

    period = [i for i, r in enumerate(D) if start <= r["date"] <= end]
    groups = {"early": [0, 0], "late": [0, 0]}  # [n, closed above]
    three = {"gap_open_below": [0, 0], "early_after_open": [0, 0], "late": [0, 0]}
    not_eval = 0
    with_min = 0
    selected = 0
    for i in period:
        row = D[i]
        b = M.get(row["date"])
        if b is not None:
            with_min += 1
        if i == 0 or b is None:
            not_eval += 1
            continue
        L = sess_low(D[i - 1])
        if L is None:
            not_eval += 1
            continue
        L = float(np.round(L, 4))
        Lr = r6(L)
        # observations: bars, plus the close at the last minute
        lows = b["low"].copy()
        mins = b["m"].copy()
        C = b["C"]
        close = row["close"]
        if mins[-1] == C - 1:
            lows[-1] = min(lows[-1], close)
        else:
            lows = np.append(lows, close)
            mins = np.append(mins, C - 1)
        hit = np.nonzero(np.round(lows, 6) < Lr)[0]
        if hit.size == 0:
            continue
        selected += 1
        t = int(mins[hit[0]])
        above = r6(close) > Lr
        g = "early" if t < CUT else "late"
        groups[g][0] += 1
        groups[g][1] += int(above)
        if t < CUT:
            gap = r6(b["open"][0]) < Lr
            k = "gap_open_below" if gap else "early_after_open"
        else:
            k = "late"
        three[k][0] += 1
        three[k][1] += int(above)

    def pct(k, n):
        return None if n == 0 else 100.0 * k / n

    first = D[period[0]]["date"].isoformat() if period else None
    last = D[period[-1]]["date"].isoformat() if period else None
    print(json.dumps({
        "what": "QQQ sessions whose price trades below the previous session's low, split by the minute of the first trade below it (before 10:30 ET incl. a gap open below, vs 10:30 or later); per group the number of sessions and the share whose close is above the previous session's low",
        "period": [first, last],
        "sessions_in_period": len(period),
        "sessions_meeting_conditions": selected,
        "figures": {
            "early_n": groups["early"][0], "early_closed_above": groups["early"][1],
            "early_percent_closed_above": pct(groups["early"][1], groups["early"][0]),
            "late_n": groups["late"][0], "late_closed_above": groups["late"][1],
            "late_percent_closed_above": pct(groups["late"][1], groups["late"][0]),
            "sessions_with_minute_bars": with_min, "not_evaluable": not_eval,
        },
        "alternatives": {
            "gap opens below the prior low as a separate third group": {"figures": {
                f"{k}_{f}": v for k, (n, c) in three.items() for f, v in (("n", n), ("closed_above", c), ("percent_closed_above", pct(c, n)))
            }},
        },
        "conventions": [
            "previous session's low = lowest one-minute bar low (with its close) on a whole minute session, else the daily low (PLAN_CALCULATION section 3)",
            "below = observation low < level strictly, compared after rounding to 6 decimals; prices rounded to 4 decimals on load",
            "first time below = start minute of the first bar (or the closing price at the last minute) whose low is below; early if that minute < 10:30, i.e. the 10:29 bar is early",
            "close = daily record close; closed above = close > previous low strictly",
            "only whole minute sessions evaluable; early closes end at 13:00",
        ],
    }))


main()
