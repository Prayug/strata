"""Reference: SPY, 12:00 New York price (10:00 Mountain) above / below the session VWAP at that minute; per group the
share of days closing above the 12:00 price, the median return 12:00 -> close, and n."""
import argparse
import datetime as dt
import glob
import json
import os

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "SPY"
T = 12 * 60  # 12:00 New York = 10:00 Mountain


def r4(a):
    return np.round(np.asarray(a, dtype=float), 4)


def gt(a, b):
    return np.round(a, 6) > np.round(b, 6)


def lt(a, b):
    return np.round(a, 6) < np.round(b, 6)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(2016, 1, 1)
    end = dt.date.fromisoformat(a.end) if a.end else None

    d = pl.read_parquet(f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet").filter(pl.col("close").is_not_null()).sort("date")
    d = d.with_columns(pl.Series("close", r4(d["close"].to_numpy())))
    per = d.filter(pl.col("date") >= start)
    if end:
        per = per.filter(pl.col("date") <= end)
    dates = per["date"].to_list()
    closes = dict(zip(per["date"].to_list(), per["close"].to_list()))

    years = sorted({x.year for x in dates})
    files = [f"{DATA}/alpaca/{SYM}/underlying/trade/1m/v1/data/{y}.parquet" for y in years]
    files = [f for f in files if os.path.exists(f)]
    m = pl.concat([pl.read_parquet(f) for f in files]) if files else None

    groups = {"above": {"ret": [], "up": 0}, "below": {"ret": [], "up": 0}}
    equal = 0
    whole = 0
    if m is not None:
        m = m.drop_nulls(["open", "high", "low", "close"]).with_columns(pl.col("volume").fill_null(0))
        ny = pl.col("ts").dt.convert_time_zone("America/New_York")
        m = m.with_columns(ny.dt.date().alias("d"), (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
        m = m.filter(pl.col("d").is_in(dates) & (pl.col("m") >= 570) & (pl.col("m") < 960)).sort("ts")
        for c in ("open", "high", "low", "close"):
            m = m.with_columns(pl.Series(c, r4(m[c].to_numpy())))
        for (day,), g in m.group_by(["d"], maintain_order=True):
            mm = g["m"].to_numpy()
            C = 780 if mm.max() < 780 else 960  # early close: no bar at or after 13:00
            keep = mm < C
            g = g.filter(pl.Series(keep))
            mm = g["m"].to_numpy()
            if not (mm.min() <= 585 and mm.max() + 1 >= C - 15):
                continue
            whole += 1
            if T > C:
                continue
            before = g.filter(pl.col("m") < T)
            if before.height == 0:
                continue
            p = before["close"][-1]
            H = np.rint(before["high"].to_numpy() * 10000).astype(np.int64)
            L = np.rint(before["low"].to_numpy() * 10000).astype(np.int64)
            Cl = np.rint(before["close"].to_numpy() * 10000).astype(np.int64)
            w = np.round(before["volume"].to_numpy())
            w = np.where(w > 0, w, 1).astype(np.int64)
            N = sum(int(h + l + c) * int(ww) for h, l, c, ww in zip(H, L, Cl, w))
            D = 3 * sum(int(ww) for ww in w)
            q, r = divmod(N, D)
            if 2 * r > D or (2 * r == D and q % 2 == 1):
                q += 1
            vwap = q / 10000
            close = closes[day]
            if gt(p, vwap):
                k = "above"
            elif lt(p, vwap):
                k = "below"
            else:
                equal += 1
                continue
            groups[k]["ret"].append((close / p - 1) * 100)
            if gt(close, p):
                groups[k]["up"] += 1

    figs = {}
    for k, v in groups.items():
        n = len(v["ret"])
        figs[f"{k}_vwap_n"] = n
        figs[f"{k}_vwap_closed_above_1200_count"] = v["up"]
        figs[f"{k}_vwap_pct_closed_above_1200"] = round(100 * v["up"] / n, 4) if n else None
        figs[f"{k}_vwap_median_return_1200_to_close_pct"] = round(float(np.median(v["ret"])), 6) if n else None
        figs[f"{k}_vwap_mean_return_1200_to_close_pct"] = round(float(np.mean(v["ret"])), 6) if n else None
    figs["price_equal_vwap_sessions"] = equal

    out = {
        "what": "SPY whole minute sessions: price at 12:00 New York (close of the 11:59 bar) above vs below the regular-session VWAP over bars before 12:00; per group the % of days whose close is above the 12:00 price, the median % return 12:00 to close, and n.",
        "period": [str(dates[0]) if dates else None, str(dates[-1]) if dates else None],
        "sessions_in_period": len(dates),
        "sessions_meeting_conditions": len(groups["above"]["ret"]) + len(groups["below"]["ret"]),
        "figures": figs,
        "alternatives": {},
        "conventions": [
            "10:00 Mountain time = 12:00 New York time (minute 720); price at 12:00 = close of the last bar starting before 12:00",
            "VWAP per section 3: typical price (H+L+C)/3 of bars 09:30-11:59, weights = volume rounded (min 1), exact integer arithmetic, half-even",
            "close = daily record close; prices rounded to 4 decimals; comparisons at 6 decimals; 'above the 12:00 price' is strict",
            "only whole minute sessions (first bar <= 09:45, last bar reaches within 15 min of the close); early close at 13:00 inferred when no bar at or after 13:00",
            "sessions with price exactly equal to VWAP are in neither group (counted apart)",
            f"whole minute sessions in period: {whole}",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
