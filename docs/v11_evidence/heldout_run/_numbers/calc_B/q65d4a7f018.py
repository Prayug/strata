"""SPY: distribution of the New York clock time at which the regular-session low is made (first minute reaching the
session low, the daily close counted as an observation at the last minute), over whole one-minute sessions."""
import argparse
import datetime as dt
import json
from collections import Counter

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "SPY"


def early_close(d: dt.date) -> bool:
    if d.month == 11 and d.weekday() == 4:
        first = dt.date(d.year, 11, 1)
        thanks = first + dt.timedelta(days=(3 - first.weekday()) % 7 + 21)
        return d == thanks + dt.timedelta(days=1)
    if d.month == 7 and d.day == 3 and d.weekday() <= 3:
        return True
    if d.month == 12 and d.day == 24 and d.weekday() <= 3:
        return True
    return False


def hm(t):
    return f"{t // 60:02d}:{t % 60:02d}"


def buckets(times, size):
    edges = list(range(570, 960, size))
    cnt = Counter((t - 570) // size for t in times)
    n = len(times)
    res = {}
    for b, s in enumerate(edges):
        e = min(s + size, 960)
        res[f"{hm(s)}-{hm(e)} NY"] = {"count": cnt.get(b, 0), "share_pct": 100 * cnt.get(b, 0) / n if n else None}
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    D = pl.read_parquet(f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet")
    D = D.filter(pl.col("close").is_not_null()).sort("date")
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(2016, 1, 1)
    end = dt.date.fromisoformat(a.end) if a.end else D["date"][-1]
    D = D.filter((pl.col("date") >= start) & (pl.col("date") <= end))
    sessions = D["date"].to_list()
    closes = {d: float(np.round(c, 4)) for d, c in zip(sessions, D["close"].to_list())}

    frames = []
    for y in range(start.year, end.year + 1):
        try:
            frames.append(pl.read_parquet(f"{DATA}/alpaca/{SYM}/underlying/trade/1m/v1/data/{y}.parquet"))
        except FileNotFoundError:
            pass
    M = pl.concat(frames).drop_nulls(["open", "high", "low", "close"])
    M = M.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
    M = M.with_columns(
        pl.col("ny").dt.date().alias("d"),
        (pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("m"),
    ).filter((pl.col("m") >= 570) & (pl.col("m") < 960))
    bars = {k[0]: g.sort("m") for k, g in M.group_by("d")}

    times = []
    dated = []
    no_value = 0
    for d in sessions:
        C = 780 if early_close(d) else 960
        g = bars.get(d)
        if g is None:
            no_value += 1
            continue
        g = g.filter(pl.col("m") < C)
        if not (g.height and g["m"][0] <= 585 and g["m"][-1] + 1 >= C - 15):
            no_value += 1
            continue
        ms = g["m"].to_list()
        lows = [float(np.round(x, 4)) for x in g["low"].to_list()]
        close = closes[d]
        obs = list(zip(ms, lows))
        if ms[-1] == C - 1:
            obs[-1] = (ms[-1], min(lows[-1], close))
        else:
            obs.append((C - 1, close))
        lo = min(np.round(x, 6) for _, x in obs)
        t = next(m for m, x in obs if np.round(x, 6) == lo)
        times.append(t)
        dated.append((d, t))

    n = len(times)
    arr = np.array(times)
    half = buckets(times, 30)
    hourly = buckets(times, 60)
    figures = {"sessions": n, "median_minute_NY": hm(int(np.median(arr))) if n else None}
    for k, v in half.items():
        figures[f"count {k}"] = v["count"]
        figures[f"pct {k}"] = v["share_pct"]
    first30 = sum(1 for t in times if t < 600)
    last30 = sum(1 for t in times if t >= 930)
    figures["pct low in first 30 min"] = 100 * first30 / n if n else None
    figures["pct low in last 30 min (from 15:30)"] = 100 * last30 / n if n else None
    out = {
        "what": "SPY: count and share of whole one-minute sessions whose regular-session low is first made in each half-hour (New York time; subtract one hour for Central)",
        "period": [str(sessions[0]), str(sessions[-1])] if sessions else [None, None],
        "sessions_in_period": len(sessions),
        "sessions_meeting_conditions": n,
        "figures": figures,
        "alternatives": {
            "hourly buckets (NY time)": {"figures": {f"count {k}": v["count"] for k, v in hourly.items()}
                                        | {f"pct {k}": v["share_pct"] for k, v in hourly.items()}},
            "same half-hour buckets in Central time": {"figures": {f"pct {hm(int(k[:2]) * 60 + int(k[3:5]) - 60)} CT bucket": v["share_pct"] for k, v in half.items()}},
        },
        "conventions": [
            "regular session 09:30-16:00 NY (13:00 on early closes); only whole one-minute sessions (first bar by 09:45, last bar within 15 min of the close)",
            "time of low = start minute of the first bar whose low equals the session low; the daily close counts as an observation at the last minute",
            "prices rounded to 4 decimals, compared at 6",
            f"sessions without whole minute bars left out: {no_value}",
            "the last half-hour bucket on early-close days is empty by construction (session ends 13:00)",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
