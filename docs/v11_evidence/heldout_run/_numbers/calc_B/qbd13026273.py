"""Reference program (see "what" in its output)."""
import argparse
import datetime as dt
import glob
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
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



def time_of_high(b, close, C):
    """Minute of the first observation (bars from 09:30, then the close at C-1) whose high equals the highest."""
    highs = list(b["high"])
    mins = list(b["m"])
    if len(mins) and mins[-1] == C - 1:
        highs[-1] = max(highs[-1], close)
    else:
        highs.append(close)
        mins.append(C - 1)
    h = np.round(np.array(highs), 6)
    top = h.max()
    return int(mins[int(np.nonzero(h == top)[0][0])])


def study(sym, start, end):
    daily = load_daily(sym)
    bars = load_minutes(sym)
    per = daily.filter(pl.col("date") >= start)
    if end:
        per = per.filter(pl.col("date") <= end)
    sel, hits, not_eval = 0, 0, 0
    whole = 0
    for d, close in zip(per["date"].to_list(), per["close"].to_list()):
        b = bars.get(d)
        if b is None:
            not_eval += 1
            continue
        whole += 1
        C = close_minute(d)
        op = float(b["open"][0])
        p1030 = price_at(b, 630)
        lvl = float(np.round(op * 1.01, 4))
        if p1030 is None:
            not_eval += 1
            continue
        if not (np.round(p1030, 6) > np.round(lvl, 6)):
            continue
        sel += 1
        t = time_of_high(b, close, C)
        if t >= 900:
            hits += 1
    return per, whole, not_eval, sel, hits


def figs(sel, hits):
    return {"days_up_more_than_1pct_at_1030": sel, "days_high_after_1500": hits,
            "percent": (100.0 * hits / sel) if sel else None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(2016, 1, 1)
    end = dt.date.fromisoformat(a.end) if a.end else None
    per, whole, not_eval, sel, hits = study("QQQ", start, end)
    alts = {}
    for s in ("SPY", "IWM"):
        _, _, _, s_sel, s_hits = study(s, start, end)
        alts[f"{s} (side by side with QQQ)"] = {"figures": figs(s_sel, s_hits)}
    out = {
        "what": "QQQ: among whole one-minute sessions whose price at 10:30 ET is more than 1% above the 09:30 open, the share whose regular-session high is first made at or after 15:00 ET.",
        "period": [str(per["date"][0]), str(per["date"][-1])],
        "sessions_in_period": per.height,
        "sessions_meeting_conditions": sel,
        "figures": figs(sel, hits),
        "alternatives": alts,
        "conventions": [
            "ticker QQQ, as the author's if_asked says",
            "open = first one-minute bar's open; price at 10:30 = close of the last bar starting before 10:30 (PLAN 3)",
            "'more than 1%': price at 10:30 > round(open * 1.01, 4), strict, compared at 6 decimals",
            "time of the high = start minute of the first observation reaching the session high (bars plus the daily close as the last minute's observation); 'after 3pm' read as that minute >= 15:00 (the 15:00-15:01 bar counts)",
            "only whole minute sessions; early-close sessions stay in and cannot have a high after 15:00",
            "default period starts 2016-01-01 (minute data starts 2016-01-04)",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
