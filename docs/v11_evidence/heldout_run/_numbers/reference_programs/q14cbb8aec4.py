"""SPY: sessions whose open is above the previous session's high; how often the price trades below that high
(a one-minute low strictly under it) between 09:30 and 12:00 New York time, and when it first does so."""
import argparse
import glob
import json
from datetime import date

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
DAILY = f"{DATA}/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet"
MINUTES = sorted(glob.glob(f"{DATA}/alpaca/SPY/underlying/trade/1m/v1/data/*.parquet"))

# NYSE early closes (13:00) 2016-2026, from the exchange calendar.
EARLY = {date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24",
    "2019-07-03", "2019-11-29", "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26",
    "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03", "2024-11-29", "2024-12-24",
    "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24"]}
WINDOW_END = 12 * 60  # 12:00 New York, minute of day
DEFAULT_START = "2016-01-01"  # the intent: one-minute data from 2016


def r6(x):
    return np.round(x, 6)


def hhmm(m):
    if m is None:
        return None
    m = float(m)
    h, mm = divmod(m, 60)
    return f"{int(h):02d}:{mm:04.1f}" if mm != int(mm) else f"{int(h):02d}:{int(mm):02d}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = date.fromisoformat(a.start or DEFAULT_START)
    end = date.fromisoformat(a.end) if a.end else None

    d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    for c in ("open", "high", "low", "close"):
        d = d.with_columns(pl.Series(c, np.round(d[c].to_numpy().astype(float), 4)))

    m = pl.concat([pl.read_parquet(f) for f in MINUTES])
    m = m.drop_nulls(["open", "high", "low", "close"])
    for c in ("open", "high", "low", "close"):
        m = m.with_columns(pl.Series(c, np.round(m[c].to_numpy().astype(float), 4)))
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(ny.dt.date().alias("date"),
                       (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
    early = pl.Series(sorted(EARLY), dtype=pl.Date)
    m = m.with_columns(pl.when(pl.col("date").is_in(early.implode())).then(780).otherwise(960).alias("C"))
    m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort("ts")

    per = m.group_by("date").agg(
        pl.col("m").min().alias("fm"), pl.col("m").max().alias("lm"), pl.col("C").first(),
        pl.col("open").first().alias("bar_open"), pl.col("high").max().alias("bar_high"))
    per = per.with_columns(((pl.col("fm") <= 585) & (pl.col("lm") + 1 >= pl.col("C") - 15)).alias("whole"))

    d = d.join(per.select("date", "whole", "bar_open", "bar_high"), on="date", how="left")
    d = d.with_columns(pl.col("whole").fill_null(False))
    d = d.with_columns(
        pl.when(pl.col("whole")).then(pl.col("bar_open")).otherwise(pl.col("open")).alias("o"),
        pl.when(pl.col("whole")).then(pl.max_horizontal("bar_high", "close")).otherwise(pl.col("high")).alias("h"),
    ).with_columns(pl.col("h").shift(1).alias("prev_high"))

    # sessions of the period
    p = d.filter(pl.col("date") >= start)
    if end:
        p = p.filter(pl.col("date") <= end)
    dates = p["date"].to_list()
    o = p["o"].to_list()
    ph = p["prev_high"].to_list()
    whole = p["whole"].to_list()

    # first minute before 12:00 whose low is under the previous high
    morning = m.filter(pl.col("m") < WINDOW_END).select("date", "m", "low")
    by_day = {k[0]: (g["m"].to_numpy(), g["low"].to_numpy()) for k, g in morning.group_by("date")}

    selected, hits, misses, no_value, cond_unknown = [], [], [], [], 0
    times = []
    for dt, op, prev, w in zip(dates, o, ph, whole):
        if op is None or prev is None:
            cond_unknown += 1
            continue
        if not (r6(op) > r6(prev)):
            continue
        selected.append(dt)
        if not w:
            no_value.append(dt)
            continue
        mins, lows = by_day.get(dt, (np.array([]), np.array([])))
        below = np.nonzero(r6(lows) < r6(prev))[0]
        if below.size:
            hits.append(dt)
            times.append(int(mins[below[0]]))
        else:
            misses.append(dt)

    k, n = len(hits), len(hits) + len(misses)
    t = np.array(times, dtype=float)
    buckets = {}
    for lo in range(570, WINDOW_END, 30):
        buckets[f"{hhmm(lo)}-{hhmm(lo + 30)}"] = int(((t >= lo) & (t < lo + 30)).sum())
    figures = {
        "gap_above_prev_high_sessions": len(selected),
        "evaluable_with_minute_bars": n,
        "traded_below_prev_high_before_noon": k,
        "held_above_until_noon": len(misses),
        "percent_traded_below": round(100 * k / n, 4) if n else None,
        "median_first_time_minutes_after_open": float(np.median(t)) - 570 if k else None,
        "mean_first_time_minutes_after_open": round(float(t.mean()) - 570, 4) if k else None,
        "p25_first_time_minutes_after_open": float(np.percentile(t, 25)) - 570 if k else None,
        "p75_first_time_minutes_after_open": float(np.percentile(t, 75)) - 570 if k else None,
        "share_first_in_0930_bar_percent": round(100 * float((t == 570).sum()) / k, 4) if k else None,
        "not_evaluable_no_minute_bars": len(no_value),
    }
    for name, cnt in buckets.items():
        figures[f"first_time_count_{name}"] = cnt
    out = {
        "what": "SPY sessions whose open (first one-minute bar's open) is above the previous session's high; share of "
                "them on which a one-minute low is below that high in a bar starting 09:30 to 11:59 NY, and the "
                "distribution of the first such bar's start time.",
        "period": [str(dates[0]), str(dates[-1])] if dates else [None, None],
        "sessions_in_period": len(dates),
        "sessions_meeting_conditions": len(selected),
        "figures": figures,
        "time_labels": {
            "median_first_time": hhmm(float(np.median(t))) if k else None,
            "mean_first_time": hhmm(round(float(t.mean()), 1)) if k else None,
            "p25_first_time": hhmm(float(np.percentile(t, 25))) if k else None,
            "p75_first_time": hhmm(float(np.percentile(t, 75))) if k else None,
        },
        "alternatives": {},
        "conventions": [
            "prices rounded to 4 decimals on load; comparisons on values rounded to 6 decimals",
            "open = first one-minute bar's open on a whole minute session (else the daily open)",
            "previous high = highest one-minute bar high of the previous session together with its daily close "
            "(whole minute session), else the daily high",
            "'trades back under' = a bar low strictly below the previous high (below, not at_or_below); the 09:30 bar counts",
            "window = bars starting 09:30 to 11:59 New York time (F=09:30, T=12:00, F<=m<T); time = start minute of the first such bar",
            "sessions without whole minute bars are counted apart (not evaluable)",
            "default period starts 2016-01-01 (all sessions with stored one-minute bars)",
        ],
        "dates": {"hits_first_5": [str(x) for x in hits[:5]], "misses_first_5": [str(x) for x in misses[:5]],
                  "not_evaluable": [str(x) for x in no_value]},
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
