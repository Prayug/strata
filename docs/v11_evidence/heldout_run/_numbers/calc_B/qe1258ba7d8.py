"""SPY gap-down opens of at least 0.75% below the previous close: share of those sessions on which the price trades
back up to the previous close at any time from the open through the close.

Reads only the stored SPY daily record and SPY one-minute bars. Conventions of PLAN_CALCULATION.md sections 1-5:
prices rounded to 4 decimals on load, comparisons on values rounded to 6 decimals, the open of a whole minute session
is its first regular-session bar's open (else the daily open), the previous close is the daily close of the previous
stored session, and the touch is judged on the bars' highs from 09:30 to the close plus the session's closing price
(on a session without whole minute bars, the daily high)."""
import argparse
import datetime as dt
import glob
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
DAILY = f"{DATA}/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet"
MINUTE_GLOB = f"{DATA}/alpaca/SPY/underlying/trade/1m/v1/data/*.parquet"

# NYSE early closes (13:00 New York) in the years with stored minute bars.
EARLY = {dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03", "2019-11-29",
    "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03",
    "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24",
]}

GAP = -0.75


def r6(x):
    return np.round(x, 6)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(2016, 1, 1)
    end = dt.date.fromisoformat(a.end) if a.end else None

    d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    for c in ("open", "high", "low", "close"):
        d = d.with_columns(pl.col(c).round(4))
    d = d.with_columns(pl.col("close").shift(1).alias("prev_close"))

    m = pl.concat([pl.read_parquet(f, columns=["ts", "open", "high", "low", "close"]) for f in sorted(glob.glob(MINUTE_GLOB))])
    m = m.drop_nulls(["open", "high", "low", "close"])
    m = m.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
    m = m.with_columns(
        pl.col("ny").dt.date().alias("date"),
        (pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("m"),
        pl.col("open").round(4), pl.col("high").round(4),
    )
    early = pl.Series(sorted(EARLY), dtype=pl.Date)
    m = m.with_columns(pl.when(pl.col("date").is_in(early.implode())).then(780).otherwise(960).alias("C"))
    m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort("ts")
    ms = m.group_by("date").agg(
        pl.col("m").min().alias("fm"), pl.col("m").max().alias("lm"), pl.col("C").first(),
        pl.col("open").first().alias("m_open"), pl.col("high").max().alias("m_high"),
    )
    ms = ms.with_columns(((pl.col("fm") <= 585) & (pl.col("lm") + 1 >= pl.col("C") - 15)).alias("whole"))

    x = d.join(ms.select("date", "whole", "m_open", "m_high"), on="date", how="left").with_columns(pl.col("whole").fill_null(False))
    x = x.filter(pl.col("date") >= start)
    if end:
        x = x.filter(pl.col("date") <= end)

    rows = []
    rows_daily = []
    for r in x.iter_rows(named=True):
        pc = r["prev_close"]
        if r["whole"]:
            op = r["m_open"]
            hi = max(r["m_high"], r["close"])
        else:
            op, hi = r["open"], r["high"]
        # main reading
        if pc is None or op is None or pc == 0:
            cond = None
        else:
            cond = bool(r6((op / pc - 1) * 100) <= r6(GAP))
        out = None if (pc is None or hi is None) else bool(r6(hi) >= r6(pc))
        rows.append((r["date"], cond, out, op, pc, hi))
        # alternative: daily open and daily high only
        if pc is None or r["open"] is None or pc == 0:
            c2 = None
        else:
            c2 = bool(r6((r["open"] / pc - 1) * 100) <= r6(GAP))
        o2 = None if (pc is None or r["high"] is None) else bool(r6(r["high"]) >= r6(pc))
        rows_daily.append((r["date"], c2, o2))

    sel = [t for t in rows if t[1] is True]
    k = sum(1 for t in sel if t[2] is True)
    n = sum(1 for t in sel if t[2] is not None)
    base = [t for t in rows if t[1] is not None and t[2] is not None]
    bk = sum(1 for t in base if t[2])
    sel2 = [t for t in rows_daily if t[1] is True]
    k2 = sum(1 for t in sel2 if t[2] is True)
    n2 = sum(1 for t in sel2 if t[2] is not None)

    res = {
        "what": "SPY sessions whose open is at least 0.75% below the previous session's close, and the share of them on "
                "which the price trades back up to (at or above) the previous close at any time from the open through the close.",
        "period": [str(rows[0][0]), str(rows[-1][0])] if rows else [None, None],
        "sessions_in_period": len(rows),
        "sessions_meeting_conditions": len(sel),
        "figures": {
            "gap_down_sessions": len(sel),
            "reached_previous_close": k,
            "did_not_reach": n - k,
            "percent_reached": (100.0 * k / n) if n else None,
            "sessions_with_whole_minute_bars": sum(1 for r in x.iter_rows(named=True) if r["whole"]),
            "baseline_percent_all_sessions_reaching_previous_close": (100.0 * bk / len(base)) if base else None,
        },
        "alternatives": {
            "daily record only (daily open vs previous close, daily high vs previous close)": {
                "figures": {"gap_down_sessions": len(sel2), "reached_previous_close": k2,
                            "percent_reached": (100.0 * k2 / n2) if n2 else None}
            }
        },
        "conventions": [
            "default period 2016-01-01 to the last stored session ('2016 fwd')",
            "prices rounded to 4 decimals on load; comparisons on values rounded to 6 decimals",
            "open = first regular-session one-minute bar's open on a whole minute session, else the daily open",
            "previous close = daily-record close of the previous stored session (reaches before the period start)",
            "gap condition: (open / previous close - 1) * 100 <= -0.75",
            "reached = some bar high from 09:30 to the close, or the closing price itself, >= previous close (at_or_above); "
            "daily high on a session without whole minute bars",
            "early closes (13:00) from a hard-coded NYSE list; 2019-08-12 has incomplete minute bars and falls back to the daily record",
            "note: the author says daily highs give the same answer; on the stored data they do not: on 16 gap-down sessions the daily high reaches the previous close while no regular-session minute bar does (the daily high seems to include prints outside 09:30-16:00), so the daily-only reading is given as an alternative",
        ],
        "selected_dates": [str(t[0]) for t in sel],
        "hit_dates": [str(t[0]) for t in sel if t[2]],
    }
    print(json.dumps(res))


if __name__ == "__main__":
    main()
