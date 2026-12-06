"""Reference: QQQ sessions opening at least 0.5% above the previous close; distribution of the time of the day's high."""
import argparse
import datetime as dt
import glob
import json
import os

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "QQQ"
DEFAULT_START = dt.date(2016, 1, 1)  # the intent names the one-minute data, 2016 to the present
EARLY = [dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03", "2019-11-29",
    "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03",
    "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24"]]


def r4(x):
    return None if x is None else float(np.round(x, 4))


def r6(x):
    return float(np.round(x, 6))


def hhmm(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else DEFAULT_START
    end = dt.date.fromisoformat(a.end) if a.end else None

    d = pl.read_parquet(f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet").filter(pl.col("close").is_not_null()).sort("date")
    D = [dict(date=r["date"], open=r4(r["open"]), close=r4(r["close"])) for r in d.iter_rows(named=True)]
    idx = [i for i, r in enumerate(D) if r["date"] >= start and (end is None or r["date"] <= end)]
    years = {D[i]["date"].year for i in idx}

    files = [f for f in sorted(glob.glob(f"{DATA}/alpaca/{SYM}/underlying/trade/1m/v1/data/*.parquet"))
             if int(os.path.basename(f)[:4]) in years]
    sess = {}
    if files:
        m = pl.concat([pl.read_parquet(f) for f in files]).drop_nulls(["open", "high", "low", "close"])
        m = m.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
        m = m.with_columns(pl.col("ny").dt.date().alias("d"),
                           (pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("m"))
        m = m.with_columns(pl.when(pl.col("d").is_in(pl.Series(EARLY, dtype=pl.Date).implode())).then(780).otherwise(960).alias("C"))
        m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort("ts")
        for (day,), g in m.group_by(["d"]):
            ms = g["m"].to_list()
            C = int(g["C"][0])
            if ms[0] <= 585 and ms[-1] + 1 >= C - 15:
                sess[day] = dict(C=C, m=ms, open=r4(g["open"][0]), high=[r4(x) for x in g["high"].to_list()])

    def time_of_high(i):
        s = sess.get(D[i]["date"])
        if s is None:
            return None
        close = D[i]["close"]
        obs = list(zip(s["m"], s["high"]))
        last = s["C"] - 1
        if obs and obs[-1][0] == last:
            obs[-1] = (last, max(obs[-1][1], close))
        else:
            obs.append((last, close))
        H = max(h for _, h in obs)
        return next(mm for mm, h in obs if r6(h) == r6(H))

    def opn(i):
        s = sess.get(D[i]["date"])
        return s["open"] if s else D[i]["open"]

    sel, not_eval, values, no_value = [], 0, [], 0
    for i in idx:
        if i == 0:
            not_eval += 1
            continue
        if not r6((opn(i) / D[i - 1]["close"] - 1) * 100) >= 0.5:
            continue
        sel.append(D[i]["date"])
        t = time_of_high(i)
        if t is None:
            no_value += 1
        else:
            values.append((D[i]["date"].isoformat(), t))

    def buckets(edges, labels=None):
        out = {}
        n = len(values)
        for j in range(len(edges) - 1):
            lo, hi = edges[j], edges[j + 1]
            c = sum(1 for _, t in values if lo <= t < hi)
            name = labels[j] if labels else f"{hhmm(lo)}-{hhmm(hi)}"
            out[f"{name} count"] = c
            out[f"{name} percent"] = 100 * c / n if n else None
        return out

    n = len(values)
    figs = {"sessions_with_time_of_high": n, "selected_without_minute_bars": no_value}
    figs.update(buckets(list(range(570, 961, 30))))
    ts = np.array([t for _, t in values])
    if n:
        figs["median_time_of_high_minute_of_day"] = float(np.median(ts))
    alts = {
        "hourly buckets": {"figures": buckets([570, 630, 690, 750, 810, 870, 930, 960])},
        "morning / midday / last hour": {"figures": buckets([570, 720, 900, 960],
                                                            ["morning 09:30-12:00", "midday 12:00-15:00", "last hour 15:00-16:00"])},
        "first half hour vs later": {"figures": buckets([570, 600, 960], ["09:30-10:00", "10:00-16:00"])},
    }
    print(json.dumps({
        "what": "QQQ sessions whose open is at least 0.5% above the previous close: distribution of the New York clock time of the session's high (first minute it is reached), in half-hour buckets.",
        "period": [D[idx[0]]["date"].isoformat(), D[idx[-1]]["date"].isoformat()] if idx else [None, None],
        "sessions_in_period": len(idx),
        "sessions_with_minute_bars": sum(1 for i in idx if D[i]["date"] in sess),
        "sessions_meeting_conditions": len(sel),
        "figures": figs,
        "alternatives": alts,
        "values": values,
        "conventions": [
            "open = first one-minute bar's open on a whole minute session (else the daily open); previous close = daily record's close",
            "gap = (open / previous close - 1) * 100 >= 0.5, compared on 6 decimals",
            "observations = regular-session bars 09:30 to the close (13:00 on early closes) plus the daily close at the last minute; time of high = the bar START minute of the first observation equal to the highest",
            "buckets [start, end) in New York time, 09:30 to 16:00; sessions that are not whole minute sessions have no value",
        ],
    }))


if __name__ == "__main__":
    main()
