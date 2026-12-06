"""Reference: IWM, three lower closes then an open at least 0.5% below the previous close; (a) close above own open,
(b) close five sessions later above that day's close."""
import argparse
import datetime as dt
import glob
import json
import os

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "IWM"
EARLY = [dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03", "2019-11-29",
    "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03",
    "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24"]]


def r4(x):
    return None if x is None else float(np.round(x, 4))


def r6(x):
    return float(np.round(x, 6))


def minute_opens(sym, years):
    files = [f for f in sorted(glob.glob(f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data/*.parquet"))
             if int(os.path.basename(f)[:4]) in years]
    if not files:
        return {}
    m = pl.concat([pl.read_parquet(f) for f in files]).drop_nulls(["open", "high", "low", "close"])
    m = m.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
    m = m.with_columns(pl.col("ny").dt.date().alias("d"),
                       (pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("m"))
    m = m.with_columns(pl.when(pl.col("d").is_in(pl.Series(EARLY, dtype=pl.Date).implode())).then(780).otherwise(960).alias("C"))
    m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort("ts")
    g = m.group_by("d").agg(pl.col("m").first().alias("mf"), pl.col("m").last().alias("ml"),
                            pl.col("open").first().alias("o"), pl.col("C").first().alias("C"))
    g = g.filter((pl.col("mf") <= 585) & (pl.col("ml") + 1 >= pl.col("C") - 15))
    return {r["d"]: r4(r["o"]) for r in g.iter_rows(named=True)}


def stats(xs):
    a = np.array(xs)
    return (float(a.mean()) if len(a) else None, float(np.median(a)) if len(a) else None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else None
    end = dt.date.fromisoformat(a.end) if a.end else None

    d = pl.read_parquet(f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet").filter(pl.col("close").is_not_null()).sort("date")
    D = [dict(date=r["date"], open=r4(r["open"]), close=r4(r["close"])) for r in d.iter_rows(named=True)]
    idx = [i for i, r in enumerate(D) if (start is None or r["date"] >= start) and (end is None or r["date"] <= end)]
    mo = minute_opens(SYM, {D[i]["date"].year for i in idx})

    def opn(i):
        return mo.get(D[i]["date"], D[i]["open"])

    c = [r["close"] for r in D]
    sel, not_eval = [], 0
    for i in idx:
        if i < 4:
            not_eval += 1
            continue
        down3 = all(r6(c[j]) < r6(c[j - 1]) for j in (i - 1, i - 2, i - 3))
        gap = r6((opn(i) / c[i - 1] - 1) * 100) <= -0.5
        if down3 and gap:
            sel.append(i)

    a_k = sum(1 for i in sel if r6(c[i]) > r6(opn(i)))
    a_ret = [(c[i] / opn(i) - 1) * 100 for i in sel]
    known = [i for i in sel if i + 5 < len(D)]
    b_k = sum(1 for i in known if r6(c[i + 5]) > r6(c[i]))
    b_ret = [(c[i + 5] / c[i] - 1) * 100 for i in known]
    bo_k = sum(1 for i in known if r6(c[i + 5]) > r6(opn(i)))
    bo_ret = [(c[i + 5] / opn(i) - 1) * 100 for i in known]
    am, amed = stats(a_ret)
    bm, bmed = stats(b_ret)
    bom, bomed = stats(bo_ret)
    figs = {
        "setup_days": len(sel),
        "a_close_above_open_count": a_k,
        "a_n": len(sel),
        "a_close_above_open_percent": 100 * a_k / len(sel) if sel else None,
        "b_close_5_sessions_later_above_day_close_count": b_k,
        "b_n": len(known),
        "b_close_5_sessions_later_above_day_close_percent": 100 * b_k / len(known) if known else None,
        "b_unknown_end_of_data": len(sel) - len(known),
        "a_mean_open_to_close_pct": am, "a_median_open_to_close_pct": amed,
        "b_mean_5_session_return_pct": bm, "b_median_5_session_return_pct": bmed,
    }
    alts = {
        "five-day outcome measured from the fourth day's open": {"figures": {
            "count": bo_k, "n": len(known), "percent": 100 * bo_k / len(known) if known else None,
            "mean_pct": bom, "median_pct": bomed}},
    }
    print(json.dumps({
        "what": "IWM sessions after three consecutive lower closes that open at least 0.5% below the previous close: share closing above their own open, and share whose close five sessions later is above that session's close.",
        "period": [D[idx[0]]["date"].isoformat(), D[idx[-1]]["date"].isoformat()] if idx else [None, None],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": len(sel),
        "sessions_not_evaluable": not_eval,
        "figures": figs,
        "alternatives": alts,
        "selected_dates": [D[i]["date"].isoformat() for i in sel],
        "conventions": [
            "three lower closes: close[i-1] < close[i-2] < close[i-3] < close[i-4] (strict, daily record closes)",
            "open = first one-minute bar's open on a whole minute session (2016 on), else the daily record's open",
            "gap = (open / previous close - 1) * 100 <= -0.5, compared on 6 decimals",
            "(b) close of session i+5 strictly above close of session i; setups without a session i+5 are unknown and left out of (b)",
            "outcomes reach beyond the period end when the data has them",
        ],
    }))


if __name__ == "__main__":
    main()
