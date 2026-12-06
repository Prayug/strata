"""QQQ: sessions that trade below the previous session's low, split by the minute of the first such trade
(before 10:30 New York time, or at/after 10:30); per group the number of days and the share whose close is above the
previous session's low. Reads only the stored price files."""
import argparse
import datetime as dt
import json
import os

import numpy as np
import polars as pl

SYM = "QQQ"
DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
DAILY = f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet"
MINDIR = f"{DATA}/alpaca/{SYM}/underlying/trade/1m/v1/data"
EARLY = {dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03", "2019-11-29",
    "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03",
    "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24"]}
CUT = 630  # 10:30 New York (minute of day)


def r6(x):
    return float(np.round(x, 6))


def close_min(d):
    return 780 if d in EARLY else 960


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(2016, 1, 1)
    end = dt.date.fromisoformat(a.end) if a.end else None

    D = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    dates = D["date"].to_list()
    drow = {r["date"]: r for r in D.iter_rows(named=True)}
    for r in drow.values():  # numpy rounding as the convention says
        for c in ("open", "high", "low", "close"):
            if r[c] is not None:
                r[c] = float(np.round(r[c], 4))

    per = [i for i, d in enumerate(dates) if d >= start and (end is None or d <= end)]
    years = sorted({dates[i].year for i in per} | {dates[per[0] - 1].year if per and per[0] > 0 else start.year})
    files = [f"{MINDIR}/{y}.parquet" for y in years if os.path.exists(f"{MINDIR}/{y}.parquet")]
    bars = {}
    if files:
        M = pl.concat([pl.read_parquet(f) for f in files])
        M = M.drop_nulls(["open", "high", "low", "close"])
        t = pl.col("ts").dt.convert_time_zone("America/New_York")
        M = M.with_columns(d=t.dt.date(), m=t.dt.hour().cast(pl.Int32) * 60 + t.dt.minute().cast(pl.Int32))
        M = M.filter((pl.col("m") >= 570) & (pl.col("m") < 960)).sort("ts")
        for (d,), g in M.group_by(["d"]):
            C = close_min(d)
            g = g.filter(pl.col("m") < C).sort("m")
            if g.height == 0:
                continue
            ms = g["m"].to_list()
            if ms[0] <= 585 and ms[-1] + 1 >= C - 15:
                bars[d] = (ms, [float(x) for x in np.round(g["open"].to_numpy(), 4)],
                           [float(x) for x in np.round(g["high"].to_numpy(), 4)],
                           [float(x) for x in np.round(g["low"].to_numpy(), 4)])

    def observations(d):
        """(minute, high, low) of the window open->close: bars plus the session's close at the last minute."""
        ms, op, hi, lo = bars[d]
        C = close_min(d)
        cl = drow[d]["close"]
        obs = [[m, h, l] for m, h, l in zip(ms, hi, lo)]
        if obs[-1][0] == C - 1:
            obs[-1][1] = max(obs[-1][1], cl)
            obs[-1][2] = min(obs[-1][2], cl)
        else:
            obs.append([C - 1, cl, cl])
        return obs

    def sess_low(d):
        if d in bars:
            return min(o[2] for o in observations(d))
        return drow[d]["low"]

    early_k = early_n = late_k = late_n = 0
    gap_k = gap_n = 0
    not_eval = 0
    touched_daily_only = 0
    early_dates, late_dates = [], []
    for i in per:
        d = dates[i]
        if i == 0:
            not_eval += 1
            continue
        pl_ = sess_low(dates[i - 1])
        L = float(np.round(pl_, 4))
        if d not in bars:
            # no minute bars: the touch is decidable from the daily low, the time of the first break is not
            not_eval += 1
            if r6(drow[d]["low"]) < r6(L):
                touched_daily_only += 1
            continue
        obs = observations(d)
        ft = next((o[0] for o in obs if r6(o[2]) < r6(L)), None)
        if ft is None:
            continue
        above = r6(drow[d]["close"]) > r6(L)
        if ft < CUT:
            early_n += 1
            early_k += above
            early_dates.append(str(d))
            if r6(bars[d][1][0]) < r6(L):
                gap_n += 1
                gap_k += above
        else:
            late_n += 1
            late_k += above
            late_dates.append(str(d))

    pc = lambda k, n: (100.0 * k / n) if n else None
    ne_k, ne_n = early_k - gap_k, early_n - gap_n
    out = {
        "what": f"{SYM}: sessions whose price trades below the previous session's low, grouped by the first such minute "
                "(before 10:30 New York vs 10:30 or later); per group n and % whose close is above that previous low.",
        "period": [str(dates[per[0]]), str(dates[per[-1]])] if per else [None, None],
        "sessions_in_period": len(per),
        "sessions_meeting_conditions": early_n + late_n,
        "figures": {
            "early_break_days_n": early_n, "early_close_above_prior_low_k": early_k,
            "early_close_above_prior_low_pct": pc(early_k, early_n),
            "late_break_days_n": late_n, "late_close_above_prior_low_k": late_k,
            "late_close_above_prior_low_pct": pc(late_k, late_n),
            "not_evaluable_sessions": not_eval,
        },
        "alternatives": {
            "gap-open below the prior low as a separate third group": {"figures": {
                "gap_open_below_n": gap_n, "gap_open_below_close_above_k": gap_k,
                "gap_open_below_close_above_pct": pc(gap_k, gap_n),
                "early_not_gap_n": ne_n, "early_not_gap_close_above_k": ne_k,
                "early_not_gap_close_above_pct": pc(ne_k, ne_n),
                "late_break_days_n": late_n, "late_close_above_prior_low_k": late_k,
                "late_close_above_prior_low_pct": pc(late_k, late_n)}},
        },
        "conventions": [
            "Previous low = previous session's low: on a whole minute session the lowest one-minute low together with "
            "the session close (regular session 09:30 to the close); else the daily record's low.",
            "First break = first observation (bars 09:30..close, plus the close at the last minute) with low < previous "
            "low (strict 'below'); early group: that minute < 10:30 (bar starting 10:29 or earlier), so a gap open below counts as early.",
            "Close = daily record's close; 'above' strict; prices rounded to 4 decimals, compared at 6.",
            "Sessions without whole one-minute bars (and the first stored session) are not evaluable and left out.",
            "Default period 2016-01-01 to the last stored session; the previous session may lie before the period.",
            "Early closes (13:00) hardcoded from the NYSE calendar; they match the stored minute bars.",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
