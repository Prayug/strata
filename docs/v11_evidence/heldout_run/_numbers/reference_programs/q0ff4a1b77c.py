"""Reference: QQQ, 2016 on. Days after two down closes in a row that open below the prior close: share of days
where the 09:30->10:00 direction equals the 10:00->close direction; overall and split by VIX > 20 vs <= 20."""
import argparse
import datetime as dt
import glob
import json
import os

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "QQQ"
EARLY = {dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03", "2019-11-29",
    "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03",
    "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24"]}


def r4(x):
    return None if x is None else float(np.round(x, 4))


def r6(x):
    return float(np.round(x, 6))


def load_daily(path):
    d = pl.read_parquet(path).filter(pl.col("close").is_not_null()).sort("date")
    return {"date": d["date"].to_list(), "open": [r4(v) for v in d["open"].to_list()],
            "close": [r4(v) for v in d["close"].to_list()]}


def load_minutes():
    files = sorted(glob.glob(os.path.join(DATA, "alpaca", SYM, "underlying", "trade", "1m", "v1", "data", "*.parquet")))
    m = pl.concat([pl.read_parquet(f) for f in files])
    m = m.drop_nulls(["open", "high", "low", "close"])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(ny.dt.date().alias("d"),
                       (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
    m = m.sort("ts")
    out = {}
    for (d,), g in m.group_by(["d"]):
        c = 780 if d in EARLY else 960
        g = g.filter((pl.col("m") >= 570) & (pl.col("m") < c)).sort("m")
        if g.height == 0:
            continue
        ms = g["m"].to_list()
        if not (ms[0] <= 585 and ms[-1] + 1 >= c - 15):
            continue  # not a whole minute session
        out[d] = (ms, [r4(v) for v in g["open"].to_list()], [r4(v) for v in g["close"].to_list()])
    return out


def price_at(bars, t):
    ms, _, cl = bars
    v = None
    for mm, c in zip(ms, cl):
        if mm < t:
            v = c
        else:
            break
    return v


def sign(a, b):
    a, b = r6(a), r6(b)
    return (b > a) - (b < a)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(2016, 1, 1)
    end = dt.date.fromisoformat(a.end) if a.end else None

    D = load_daily(os.path.join(DATA, "yahoo", SYM, "underlying", "trade", "1d", "v1", "data", "daily.parquet"))
    vixf = glob.glob(os.path.join(DATA, "cboe", "VIX", "underlying", "*", "1d", "v1", "data", "daily.parquet"))[0]
    V = pl.read_parquet(vixf)
    vix = {d: r4(c) for d, c in zip(V["date"].to_list(), V["close"].to_list()) if c is not None}
    M = load_minutes()

    dates = D["date"]
    idx = [i for i, d in enumerate(dates) if d >= start and (end is None or d <= end)]
    stats = {"selected": 0, "not_evaluable": 0, "flat_excluded": 0}
    rows = []
    for i in idx:
        d = dates[i]
        if i < 3:
            stats["not_evaluable"] += 1
            continue
        cl = D["close"]
        c1 = r6(cl[i - 1]) < r6(cl[i - 2])
        c2 = r6(cl[i - 2]) < r6(cl[i - 3])
        bars = M.get(d)
        op = bars[1][0] if bars else D["open"][i]  # convention: first bar's open on a whole minute session
        c3 = r6(op) < r6(cl[i - 1])
        if not (c1 and c2 and c3):
            continue
        if bars is None:
            stats["not_evaluable"] += 1  # 10:00 price needs minute bars
            continue
        p10 = price_at(bars, 600)
        if p10 is None:
            stats["not_evaluable"] += 1
            continue
        stats["selected"] += 1
        s1 = sign(op, p10)
        s2 = sign(p10, cl[i])
        rows.append({"date": d, "s1": s1, "s2": s2, "vix_prev": vix.get(dates[i - 1]), "vix_same": vix.get(d),
                     "open": op, "p10": p10, "close": cl[i]})

    def freq(rs):
        valid = [r for r in rs if r["s1"] != 0 and r["s2"] != 0]
        k = sum(1 for r in valid if r["s1"] == r["s2"])
        n = len(valid)
        return {"k_same_direction": k, "n_days": n, "percent_same_direction": (100.0 * k / n) if n else None,
                "flat_leg_days_left_out": len(rs) - n}

    def vix_split(key):
        hi = [r for r in rows if r[key] is not None and r6(r[key]) > 20]
        lo = [r for r in rows if r[key] is not None and r6(r[key]) <= 20]
        nov = sum(1 for r in rows if r[key] is None)
        f_hi, f_lo = freq(hi), freq(lo)
        return {"VIX above 20: percent same direction": f_hi["percent_same_direction"],
                "VIX above 20: k": f_hi["k_same_direction"], "VIX above 20: n": f_hi["n_days"],
                "VIX at or below 20: percent same direction": f_lo["percent_same_direction"],
                "VIX at or below 20: k": f_lo["k_same_direction"], "VIX at or below 20: n": f_lo["n_days"],
                "days with no VIX value": nov}

    allf = freq(rows)
    figures = {"all days: percent same direction": allf["percent_same_direction"],
               "all days: k same direction": allf["k_same_direction"],
               "all days: n (both legs non-flat)": allf["n_days"],
               "days meeting filter with a flat leg (left out)": allf["flat_leg_days_left_out"],
               "days meeting the filter, flat legs included": stats["selected"]}
    figures.update(vix_split("vix_prev"))

    # alternatives
    def freq_flat_counts_as_mismatch(rs):
        k = sum(1 for r in rs if r["s1"] != 0 and r["s1"] == r["s2"])
        return {"k": k, "n": len(rs), "percent": (100.0 * k / len(rs)) if rs else None}

    alt_same = vix_split("vix_same")
    alt_same.update({"all days: percent same direction": allf["percent_same_direction"]})
    fm = freq_flat_counts_as_mismatch(rows)
    period_dates = [dates[i] for i in idx]
    out = {
        "what": "QQQ sessions where the prior two sessions each closed below their own prior close and the open is below the prior close: "
                "percentage where sign(price at 10:00 - open) equals sign(close - price at 10:00), days with a flat leg left out; "
                "split by the previous session's VIX close > 20 vs <= 20.",
        "period": [str(period_dates[0]), str(period_dates[-1])] if period_dates else [None, None],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": allf["n_days"],
        "figures": figures,
        "alternatives": {
            "VIX of the same day's close instead of the previous day's": {"figures": alt_same},
            "flat legs kept in the denominator, counted as not matching": {"figures": {
                "all days: percent same direction": fm["percent"], "all days: k": fm["k"], "all days: n": fm["n"]}},
        },
        "conventions": [
            "Prices rounded to 4 decimals on load; comparisons on values rounded to 6 decimals.",
            "Open = first one-minute bar's open on a whole minute session (else daily open); close = daily record close (Yahoo).",
            "Price at 10:00 = close of the last bar starting before 10:00 (the 09:59 bar).",
            "Only whole minute sessions have a 10:00 price; filtered sessions without them counted as not evaluable: "
            + str(stats["not_evaluable"]) + ".",
            "Closed down = close below the prior session's close (daily record).",
            "VIX split on the previous session's CBOE VIX close (author's if_asked); above 20 is strictly > 20.",
            "Days on which either leg is exactly flat are left out (author's if_asked).",
            "Early-close sessions (13:00) use a 13:00 session close for the whole-minute-session test.",
        ],
    }
    print(json.dumps(out, default=str))


if __name__ == "__main__":
    main()
