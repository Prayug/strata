"""Reference: SPY days with VIX above 25 and an open more than 1% below the previous close; open-to-close outcome."""
import argparse
import datetime as dt
import glob
import json
import os

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "SPY"
EARLY = {dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03", "2019-11-29",
    "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03",
    "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24"]}


def r4(x):
    return None if x is None else float(np.round(x, 4))


def r6(x):
    return float(np.round(x, 6))


def read_daily(path):
    d = pl.read_parquet(path).filter(pl.col("close").is_not_null()).sort("date")
    return [dict(date=r["date"], open=r4(r["open"]), high=r4(r["high"]), low=r4(r["low"]), close=r4(r["close"]))
            for r in d.iter_rows(named=True)]


def minute_opens(sym, years):
    """First-bar open of each whole minute session (regular session bars only)."""
    files = [f for f in sorted(glob.glob(f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data/*.parquet"))
             if int(os.path.basename(f)[:4]) in years]
    if not files:
        return {}
    m = pl.concat([pl.read_parquet(f) for f in files])
    m = m.drop_nulls(["open", "high", "low", "close"])
    m = m.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
    m = m.with_columns(pl.col("ny").dt.date().alias("d"),
                       (pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("m"))
    early = pl.Series(sorted(EARLY), dtype=pl.Date)
    m = m.with_columns(pl.when(pl.col("d").is_in(early.implode())).then(780).otherwise(960).alias("C"))
    m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort("ts")
    g = m.group_by("d").agg(pl.col("m").first().alias("mf"), pl.col("m").last().alias("ml"),
                            pl.col("open").first().alias("o"), pl.col("C").first().alias("C"))
    g = g.filter((pl.col("mf") <= 585) & (pl.col("ml") + 1 >= pl.col("C") - 15))
    return {r["d"]: r4(r["o"]) for r in g.iter_rows(named=True)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else None
    end = dt.date.fromisoformat(a.end) if a.end else None

    D = read_daily(f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet")
    vix = {}
    for p in glob.glob(f"{DATA}/cboe/VIX/underlying/*/1d/v1/data/daily.parquet"):
        for r in pl.read_parquet(p).iter_rows(named=True):
            vix[r["date"]] = (r4(r["open"]), r4(r["close"]))
    idx = [i for i, r in enumerate(D) if (start is None or r["date"] >= start) and (end is None or r["date"] <= end)]
    years = {D[i]["date"].year for i in idx}
    mo = minute_opens(SYM, years)

    def opn(i):
        return mo.get(D[i]["date"], D[i]["open"])

    def run(vix_of, outcome):
        k = n = 0
        unknown_sel = 0
        not_eval = 0
        sel = []
        moves = []
        for i in idx:
            v = vix_of(i)
            c1 = None if v is None else r6(v) > 25
            o = opn(i)
            if i == 0 or o is None:
                c2 = None
            else:
                pc = D[i - 1]["close"]
                c2 = r6((o / pc - 1) * 100) < -1
            if c1 is False or c2 is False:
                continue
            if c1 is None or c2 is None:
                not_eval += 1
                continue
            sel.append(D[i]["date"].isoformat())
            out = outcome(i)
            if out is None:
                unknown_sel += 1
            else:
                n += 1
                k += int(out)
            moves.append((D[i]["close"] / o - 1) * 100)
        mv = np.array(moves)
        figs = {
            "selected_days": len(sel),
            "days_meeting_outcome": k,
            "days_with_outcome_known": n,
            "percent_meeting_outcome": (100 * k / n) if n else None,
            "mean_open_to_close_pct": float(mv.mean()) if len(mv) else None,
            "median_open_to_close_pct": float(np.median(mv)) if len(mv) else None,
            "days_close_below_open": int(sum(1 for x in moves if r6(x) < 0)),
            "days_close_equal_open": int(sum(1 for x in moves if r6(x) == 0)),
        }
        return figs, sel, not_eval

    def vix_prev_close(i):
        if i == 0:
            return None
        r = vix.get(D[i - 1]["date"])
        return None if r is None else r[1]

    def vix_same_close(i):
        r = vix.get(D[i]["date"])
        return None if r is None else r[1]

    def vix_same_open(i):
        r = vix.get(D[i]["date"])
        return None if r is None else r[0]

    def close_above_open(i):
        return r6(D[i]["close"]) > r6(opn(i))

    def close_above_prev_close(i):
        return r6(D[i]["close"]) > r6(D[i - 1]["close"])

    figs, sel, ne = run(vix_prev_close, close_above_open)
    alts = {}
    for name, vf, of in [
        ("VIX close of the same day above 25 (bounce = close above open)", vix_same_close, close_above_open),
        ("VIX open of the same day above 25 (bounce = close above open)", vix_same_open, close_above_open),
        ("bounce read as closing above the previous close (VIX previous close above 25)", vix_prev_close, close_above_prev_close),
        ("bounce read as closing above the previous close (VIX same-day close above 25)", vix_same_close, close_above_prev_close),
    ]:
        f2, s2, _ = run(vf, of)
        alts[name] = {"figures": f2}

    print(json.dumps({
        "what": "SPY sessions where the VIX close of the previous session was above 25 and SPY opened more than 1% below the previous close: share closing above the open, and mean/median open-to-close % change.",
        "period": [D[idx[0]]["date"].isoformat(), D[idx[-1]]["date"].isoformat()] if idx else [None, None],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": len(sel),
        "sessions_not_evaluable": ne,
        "figures": figs,
        "alternatives": alts,
        "selected_dates": sel,
        "conventions": [
            "VIX taken as the close of the VIX row dated the previous SPY session (if_asked); same-day VIX given as alternatives",
            "open = first one-minute bar's open (09:30) on a whole minute session, else the daily record's open; close = daily record's close",
            "prices rounded to 4 decimals, comparisons on 6 decimals; 'more than 1%' is strict (< -1%), 'above 25' strict",
            "bounce = close strictly above the open; open-to-close move = (close/open - 1) * 100",
        ],
    }))


if __name__ == "__main__":
    main()
