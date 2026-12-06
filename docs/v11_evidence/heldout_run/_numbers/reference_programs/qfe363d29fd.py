"""SPY, sessions from 2016: split by whether the price at 12:00 New York (10:00 Mountain) is above or below the
session VWAP at that minute; per group the share of days closing above the 12:00 price, the median return 12:00 -> close
in percent, and n. Reads only the stored price files."""
import argparse
import datetime as dt
import json
import os
from fractions import Fraction

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "SPY"
T = 12 * 60  # 12:00 New York = 10:00 Mountain (same offset all year: both zones observe DST together)

# NYSE 13:00 early closes (confirmed in the stored minute bars: these are exactly the sessions whose bars end at 12:59)
EARLY = {dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03", "2019-11-29",
    "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03",
    "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24"]}


def close_min(d):
    return 780 if d in EARLY else 960


def r6(x):
    return float(np.round(x, 6))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(2016, 1, 1)
    end = dt.date.fromisoformat(a.end) if a.end else None

    D = pl.read_parquet(f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet").filter(pl.col("close").is_not_null()).sort("date")
    D = D.with_columns([pl.Series(c, np.round(D[c].to_numpy(), 4)) for c in ("open", "high", "low", "close")])
    P = D.filter(pl.col("date") >= start)
    if end:
        P = P.filter(pl.col("date") <= end)
    dates = P["date"].to_list()
    closes = dict(zip(P["date"].to_list(), P["close"].to_list()))

    years = range(dates[0].year, dates[-1].year + 1)
    M = pl.concat([pl.read_parquet(f"{DATA}/alpaca/{SYM}/underlying/trade/1m/v1/data/{y}.parquet") for y in years
                   if os.path.exists(f"{DATA}/alpaca/{SYM}/underlying/trade/1m/v1/data/{y}.parquet")])
    M = M.drop_nulls(["open", "high", "low", "close"]).with_columns(t=pl.col("ts").dt.convert_time_zone("America/New_York"))
    M = M.with_columns(d=pl.col("t").dt.date(), m=pl.col("t").dt.hour().cast(pl.Int64) * 60 + pl.col("t").dt.minute().cast(pl.Int64),
                       volume=pl.col("volume").fill_null(0.0))
    M = M.with_columns([pl.Series(c, np.round(M[c].to_numpy(), 4)) for c in ("open", "high", "low", "close")])
    M = M.filter(pl.col("d").is_in(dates)).sort("ts")

    groups = {"above": [], "below": []}
    equal, no_minutes, whole = 0, 0, 0
    for (d,), g in M.group_by(["d"], maintain_order=True):
        C = close_min(d)
        g = g.filter((pl.col("m") >= 570) & (pl.col("m") < C))
        if g.height == 0:
            continue
        ms = g["m"].to_list()
        if not (ms[0] <= 585 and ms[-1] + 1 >= C - 15):
            continue
        whole += 1
        if T >= C:
            continue
        pre = g.filter(pl.col("m") < T)
        if pre.height == 0:
            continue
        price = pre["close"][-1]
        H = np.rint(pre["high"].to_numpy() * 10000).astype(np.int64).tolist()
        L = np.rint(pre["low"].to_numpy() * 10000).astype(np.int64).tolist()
        Cc = np.rint(pre["close"].to_numpy() * 10000).astype(np.int64).tolist()
        W = []
        for v in pre["volume"].to_numpy():
            w = int(np.round(v))
            W.append(w if w > 0 else 1)
        N = sum((h + l + c) * w for h, l, c, w in zip(H, L, Cc, W))
        Dn = 3 * sum(W)
        vwap = int(round(Fraction(N, Dn))) / 10000  # Python round on a Fraction: half to even
        close = closes[d]
        ret = (close / price - 1) * 100
        rec = (d, price, vwap, close, ret, r6(close) > r6(price))
        if r6(price) > r6(vwap):
            groups["above"].append(rec)
        elif r6(price) < r6(vwap):
            groups["below"].append(rec)
        else:
            equal += 1
    no_minutes = len(dates) - whole

    figs = {}
    for name, recs in groups.items():
        n = len(recs)
        k = sum(1 for r in recs if r[5])
        figs[f"{name} VWAP: days (n)"] = n
        figs[f"{name} VWAP: days closing above the 12:00 ET price"] = k
        figs[f"{name} VWAP: % closing above the 12:00 ET price"] = round(100 * k / n, 4) if n else None
        figs[f"{name} VWAP: median return 12:00 ET to close (%)"] = round(float(np.median([r[4] for r in recs])), 6) if n else None
    figs["sessions with price equal to VWAP (in neither group)"] = equal
    figs["sessions without whole minute bars (left out)"] = no_minutes

    out = {
        "what": "SPY sessions in the period with whole minute bars, split by whether the 12:00 New York price (close of the 11:59 bar; = 10:00 Mountain) is above or below the regular-session VWAP from 09:30 to that minute; per group the share of days whose close is above the 12:00 price, the median % return from 12:00 to the close, and n.",
        "period": [dates[0].isoformat(), dates[-1].isoformat()],
        "sessions_in_period": len(dates),
        "sessions_meeting_conditions": len(groups["above"]) + len(groups["below"]),
        "figures": figs,
        "alternatives": {},
        "conventions": [
            "10:00 Mountain = 12:00 New York all year; price at 12:00 = close of the last bar starting before 12:00 (the 11:59 bar)",
            "VWAP at 12:00 over bars 09:30-11:59, typical price (H+L+C)/3, weight = volume rounded (1 if not positive), exact integer arithmetic, rounded to 4 decimals half-even",
            "only whole minute sessions (first bar <= 09:45, last bar ends >= close - 15 min) count; e.g. 2019-08-12 is left out",
            "early closes at 13:00 still include 12:00; the close is the daily record's close",
            "above/below strict after rounding to 6 decimals; a price equal to VWAP is in neither group; 'close above' is strict",
            "prices rounded to 4 decimals on load",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
