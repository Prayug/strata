"""IWM: sessions whose 09:35 price is below the 09:30 open and whose 10:30 price is below the session VWAP at 10:30;
the median percent move from the 10:30 price to the close and the share of those sessions closing below the 10:30
price. Reads only the stored price files."""
import argparse
import datetime as dt
import json
import os

import numpy as np
import polars as pl

SYM = "IWM"
DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
DAILY = f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet"
MINDIR = f"{DATA}/alpaca/{SYM}/underlying/trade/1m/v1/data"
EARLY = {dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03", "2019-11-29",
    "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03",
    "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24"]}


def r6(x):
    return float(np.round(x, 6))


def close_min(d):
    return 780 if d in EARLY else 960


def vwap_exact(hi, lo, cl, vol):
    N = 0
    W = 0
    for h, l, c, v in zip(hi, lo, cl, vol):
        w = 0 if v is None or (isinstance(v, float) and np.isnan(v)) else int(np.round(v))
        if w <= 0:
            w = 1
        N += (int(round(h * 10000)) + int(round(l * 10000)) + int(round(c * 10000))) * w
        W += w
    Dn = 3 * W
    q, r = divmod(N, Dn)
    if 2 * r > Dn or (2 * r == Dn and q % 2 == 1):
        q += 1
    return q / 10000


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(2018, 1, 1)
    end = dt.date.fromisoformat(a.end) if a.end else dt.date(2025, 12, 31)

    D = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    dates = D["date"].to_list()
    dclose = dict(zip(dates, [float(x) for x in np.round(D["close"].to_numpy(), 4)]))
    per = [d for d in dates if start <= d <= end]

    years = sorted({d.year for d in per})
    files = [f"{MINDIR}/{y}.parquet" for y in years if os.path.exists(f"{MINDIR}/{y}.parquet")]
    sess = {}
    if files:
        M = pl.concat([pl.read_parquet(f) for f in files]).drop_nulls(["open", "high", "low", "close"])
        t = pl.col("ts").dt.convert_time_zone("America/New_York")
        M = M.with_columns(d=t.dt.date(), m=t.dt.hour().cast(pl.Int32) * 60 + t.dt.minute().cast(pl.Int32))
        M = M.filter((pl.col("m") >= 570) & (pl.col("m") < 960))
        for (d,), g in M.group_by(["d"]):
            if d not in dclose:
                continue
            C = close_min(d)
            g = g.filter(pl.col("m") < C).sort("m")
            if g.height == 0:
                continue
            ms = g["m"].to_list()
            if ms[0] <= 585 and ms[-1] + 1 >= C - 15:
                sess[d] = dict(m=ms, o=[float(x) for x in np.round(g["open"].to_numpy(), 4)],
                               h=[float(x) for x in np.round(g["high"].to_numpy(), 4)],
                               l=[float(x) for x in np.round(g["low"].to_numpy(), 4)],
                               c=[float(x) for x in np.round(g["close"].to_numpy(), 4)],
                               v=g["volume"].to_list())

    def price_at(s, T):
        k = [i for i, m in enumerate(s["m"]) if m < T]
        return s["c"][k[-1]] if k else None

    moves = []
    lower = 0
    cond1_true = cond2_true = 0
    not_eval = 0
    sel = []
    for d in per:
        if d not in sess:
            not_eval += 1
            continue
        s = sess[d]
        op = s["o"][0]
        p935 = price_at(s, 575)
        p1030 = price_at(s, 630)
        k = [i for i, m in enumerate(s["m"]) if m < 630]
        if p935 is None or p1030 is None or not k:
            not_eval += 1
            continue
        vw = vwap_exact([s["h"][i] for i in k], [s["l"][i] for i in k], [s["c"][i] for i in k], [s["v"][i] for i in k])
        c1 = r6(p935) < r6(op)
        c2 = r6(p1030) < r6(vw)
        cond1_true += c1
        cond2_true += c2
        if c1 and c2:
            cl = dclose[d]
            moves.append((cl / p1030 - 1) * 100)
            lower += r6(cl) < r6(p1030)
            sel.append(d)

    n = len(moves)
    mv = np.array(moves)
    out = {
        "what": f"{SYM}: sessions with the 09:35 price below the 09:30 open and the 10:30 price below the session VWAP "
                "at 10:30; median % move from the 10:30 price to the close, and % of those sessions closing below the 10:30 price.",
        "period": [str(per[0]), str(per[-1])] if per else [None, None],
        "sessions_in_period": len(per),
        "sessions_meeting_conditions": n,
        "figures": {
            "n": n,
            "median_move_pct": float(np.median(mv)) if n else None,
            "mean_move_pct": float(np.mean(mv)) if n else None,
            "closed_lower_k": int(lower),
            "closed_lower_pct": 100.0 * lower / n if n else None,
            "not_evaluable_sessions": not_eval,
            "red_first_5min_sessions": int(cond1_true),
            "below_vwap_at_1030_sessions": int(cond2_true),
        },
        "alternatives": {},
        "conventions": [
            "Whole minute sessions only (first bar by 09:45, last bar within 15 minutes of the close); others not evaluable.",
            "Open = first one-minute bar's open; price at 09:35 = close of the last bar starting before 09:35 (the 09:34 bar); "
            "price at 10:30 = close of the last bar starting before 10:30 (the 10:29 bar).",
            "Session VWAP at 10:30 = volume-weighted mean of (high+low+close)/3 over bars 09:30..10:29, weights = volume rounded "
            "to whole shares (1 if not positive), computed exactly and rounded to 4 decimals (half to even).",
            "'Red' and 'under VWAP' are strict (<); close = daily record's close; finishing lower = close < 10:30 price (strict).",
            "Move = (close / 10:30 price - 1) * 100; prices rounded to 4 decimals, compared at 6.",
            "Default period 2018-01-01 to 2025-12-31.",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
