"""Reference program (see "what" in its output)."""
import argparse
import datetime as dt
import glob
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "SPY"
EARLY_CLOSE = {dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03", "2019-11-29",
    "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03",
    "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24"]}


def close_minute(d):
    return 780 if d in EARLY_CLOSE else 960


def load_daily(sym):
    df = pl.read_parquet(f"{DATA}/yahoo/{sym}/underlying/trade/1d/v1/data/daily.parquet")
    df = df.filter(pl.col("close").is_not_null()).sort("date")
    return df.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")])


def load_minutes(sym):
    files = sorted(glob.glob(f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data/*.parquet"))
    df = pl.concat([pl.read_parquet(f) for f in files])
    df = df.drop_nulls(["open", "high", "low", "close"])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    df = df.with_columns(ny.dt.date().alias("d"),
                         (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
    df = df.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")])
    early = sorted(EARLY_CLOSE)
    df = df.with_columns(pl.when(pl.col("d").is_in(early)).then(780).otherwise(960).alias("C"))
    df = df.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort("ts")
    g = df.group_by("d").agg(pl.col("m").min().alias("mn"), pl.col("m").max().alias("mx"), pl.col("C").first())
    whole = set(g.filter((pl.col("mn") <= 585) & (pl.col("mx") + 1 >= pl.col("C") - 15))["d"].to_list())
    bars = {}
    for (d,), sub in df.group_by(["d"]):
        if d in whole:
            sub = sub.sort("m")
            bars[d] = {k: sub[k].to_numpy() for k in ("m", "open", "high", "low", "close")}
    return bars


def price_at(b, T):
    idx = np.nonzero(b["m"] < T)[0]
    return None if len(idx) == 0 else float(b["close"][idx[-1]])



def load_vix_close():
    v = pl.read_parquet(f"{DATA}/cboe/VIX/underlying/index/1d/v1/data/daily.parquet")
    v = v.filter(pl.col("close").is_not_null()).with_columns(pl.col("close").round(4))
    return dict(zip(v["date"].to_list(), v["close"].to_list()))


def stats(x):
    x = np.array(x)
    return {"mean_abs_move_pct": float(x.mean()) if len(x) else None,
            "median_abs_move_pct": float(np.median(x)) if len(x) else None, "n": int(len(x))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(2016, 1, 1)
    end = dt.date.fromisoformat(a.end) if a.end else None
    daily = load_daily(SYM)
    bars = load_minutes(SYM)
    vix = load_vix_close()
    all_dates = daily["date"].to_list()
    prev = {all_dates[i]: (all_dates[i - 1] if i > 0 else None) for i in range(len(all_dates))}
    per = daily.filter(pl.col("date") >= start)
    if end:
        per = per.filter(pl.col("date") <= end)
    prev_sel, same_sel = [], []
    for d, close in zip(per["date"].to_list(), per["close"].to_list()):
        b = bars.get(d)
        if b is None or 900 > close_minute(d):
            continue
        p15 = price_at(b, 900)
        if p15 is None or p15 == 0:
            continue
        mv = abs((close / p15 - 1) * 100)
        pv = vix.get(prev[d]) if prev[d] is not None else None
        if pv is not None and np.round(pv, 6) > 20:
            prev_sel.append((d, mv))
        sv = vix.get(d)
        if sv is not None and np.round(sv, 6) > 20:
            same_sel.append((d, mv))
    report(per, prev_sel, same_sel)


CONV = [
    "price at 15:00 = close of the last regular-session bar with start minute < 15:00 (PLAN 3)",
    "close = the daily record's close, rounded to 4 decimals",
    "VIX filter: CBOE VIX daily close on the date of SPY's previous session, strictly above 20 (compared at 6 decimals); a session with no such VIX row is left out",
    "weekday of the session itself (Monday to Friday), each group measured separately",
    "only whole minute sessions; early-close sessions (13:00 close) have no 15:00 moment and are left out",
    "default period starts 2016-01-01 (minute data starts 2016-01-04)",
]
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]


def by_weekday(sel):
    figs = {}
    for k, name in enumerate(DAYS):
        s = stats([m for d, m in sel if d.weekday() == k])
        for key, val in s.items():
            figs[f"{name}_{key}"] = val
    return figs


def report(per, prev_sel, same_sel):
    out = {
        "what": "SPY: absolute percentage change from the price at 15:00 ET to the session close, mean and median per weekday, on whole one-minute sessions whose previous session's VIX close was above 20.",
        "period": [str(per["date"][0]), str(per["date"][-1])],
        "sessions_in_period": per.height,
        "sessions_meeting_conditions": len(prev_sel),
        "figures": by_weekday(prev_sel),
        "alternatives": {"same day's VIX close above 20 (not in also_fine; carried from the previous turn)": {"figures": by_weekday(same_sel)}},
        "conventions": CONV,
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
