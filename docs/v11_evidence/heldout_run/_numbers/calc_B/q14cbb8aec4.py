"""SPY: sessions opening above the previous session's high; how often the price trades below that high before 12:00 ET,
and the clock time of the first such trade."""
import argparse
import datetime as dt
import glob
import json

import numpy as np
import polars as pl

SYM = "SPY"
DAILY = f"/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet"
MIN_GLOB = f"/Users/prayugsigdel/Coding/strata/data/market/datasets/alpaca/{SYM}/underlying/trade/1m/v1/data/*.parquet"
EARLY = {dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03", "2019-11-29",
    "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03",
    "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27"]}
END_MIN = 720  # 12:00 New York


def r4(x):
    return np.round(np.asarray(x, dtype=float), 4)


def hhmm(t):
    if t is None:
        return None
    t = float(t)
    return f"{int(t // 60):02d}:{int(t % 60):02d}" + (":30" if t % 1 else "")


def load_daily():
    d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    for c in ["open", "high", "low", "close"]:
        d = d.with_columns(pl.Series(c, r4(d[c].to_numpy())))
    return d


def load_minutes():
    m = pl.concat([pl.read_parquet(f) for f in sorted(glob.glob(MIN_GLOB))])
    m = m.drop_nulls(["open", "high", "low", "close"])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(ny.dt.date().alias("d"), (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
    m = m.with_columns(pl.when(pl.col("d").is_in(list(EARLY))).then(780).otherwise(960).alias("C"))
    m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort("ts")
    g = m.group_by("d").agg(pl.col("m").first().alias("mn"), pl.col("m").last().alias("mx"), pl.col("C").first())
    whole = set(g.filter((pl.col("mn") <= 585) & (pl.col("mx") + 1 >= pl.col("C") - 15))["d"].to_list())
    out = {}
    for (date,), sub in m.filter(pl.col("d").is_in(list(whole))).group_by(["d"]):
        sub = sub.sort("m")
        out[date] = (sub["m"].to_numpy(), r4(sub["open"].to_numpy()), r4(sub["high"].to_numpy()), r4(sub["low"].to_numpy()))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(2016, 1, 1)
    end = dt.date.fromisoformat(a.end) if a.end else dt.date(2100, 1, 1)
    d = load_daily()
    M = load_minutes()
    dates = d["date"].to_list()
    hi = d["high"].to_list()
    cl = d["close"].to_list()

    def session_high(i):
        date = dates[i]
        if date in M:
            return max(float(M[date][2].max()), cl[i])
        return hi[i]

    n_period, n_minute = 0, 0
    first = last = None
    selected, hits, misses, not_eval = [], [], [], 0
    times = []
    for i, date in enumerate(dates):
        if date < start or date > end:
            continue
        n_period += 1
        first = first or date
        last = date
        if date not in M or i == 0:
            not_eval += 1  # open above previous high could be true, but the window needs minute bars -> unknown
            continue
        n_minute += 1
        mm, o, h, lo = M[date]
        ph = session_high(i - 1)
        if ph is None:
            not_eval += 1
            continue
        if not (np.round(o[0], 6) > np.round(ph, 6)):
            continue
        selected.append(date)
        w = mm < END_MIN
        below = np.round(lo[w], 6) < np.round(ph, 6)
        if below.any():
            hits.append(date)
            times.append(int(mm[w][np.argmax(below)]))
        else:
            misses.append(date)
    k, n = len(hits), len(hits) + len(misses)
    t = np.array(times)
    med = float(np.median(t)) if len(t) else None
    figs = {
        "sessions opening above previous high": n,
        "traded below previous high before 12:00": k,
        "did not": len(misses),
        "percent": 100 * k / n if n else None,
        "median first time (minute of day, bar start)": med,
        "mean first time (minute of day, bar start)": float(t.mean()) if len(t) else None,
        "p25 first time (minute of day)": float(np.percentile(t, 25)) if len(t) else None,
        "p75 first time (minute of day)": float(np.percentile(t, 75)) if len(t) else None,
        "share of hits in first bar 09:30 %": float(100 * (t == 570).mean()) if len(t) else None,
        "share of hits by 10:00 (t < 600) %": float(100 * (t < 600).mean()) if len(t) else None,
    }
    buckets = {}
    for b0 in range(570, 720, 30):
        buckets[f"{hhmm(b0)}-{hhmm(b0 + 30)}"] = int(((t >= b0) & (t < b0 + 30)).sum()) if len(t) else 0
    out = {
        "what": "SPY, whole minute sessions: among sessions whose first-bar open is above the previous session's high, the count and "
                "percent on which some one-minute bar from 09:30 to 11:59 (start) has a low below the previous high, and the "
                "median New York clock time (bar start) of the first such bar.",
        "period": [str(first), str(last)],
        "sessions_in_period": n_period,
        "sessions_meeting_conditions": n,
        "figures": figs,
        "median_first_time_clock": hhmm(med),
        "first_time_by_30min_bucket": buckets,
        "alternatives": {},
        "conventions": [
            "Default period: 2016-01-01 to the latest stored session; only whole minute sessions are evaluable "
            f"({n_minute} of {n_period}; {not_eval} not evaluable).",
            "open = first bar's open; previous high = highest bar high together with the close on a whole minute previous session, else daily high.",
            "Open above previous high: strictly greater after rounding to 6 decimals; 'trades under': a bar low strictly below the previous high.",
            "Window 09:30 to 12:00: bars starting at minute 570 to 719; the time of a bar is its start (09:30 = the first bar).",
            "Prices rounded to 4 decimals; early closes hard-coded from the NYSE calendar.",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
