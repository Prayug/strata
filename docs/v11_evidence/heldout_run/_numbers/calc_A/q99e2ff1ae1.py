"""SPY, all stored one-minute history: sessions on which the price at 15:00 New York time is at least 1% above the
previous session's close. The absolute % move from the 15:00 price to the close: median and 90th percentile."""
import argparse
import datetime as dt
import json
from pathlib import Path

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "SPY"
EARLY = {dt.date.fromisoformat(s) for s in (
    "2016-11-25 2017-07-03 2017-11-24 2018-07-03 2018-11-23 2018-12-24 2019-07-03 2019-11-29 2019-12-24 "
    "2020-11-27 2020-12-24 2021-11-26 2022-11-25 2023-07-03 2023-11-24 2024-07-03 2024-11-29 2024-12-24 "
    "2025-07-03 2025-11-28 2025-12-24 2026-11-27 2026-12-24").split()}
T = 900  # 15:00


def r6(x):
    return float(np.round(x, 6))


def price_at_T():
    """date -> price at 15:00 (close of the last bar starting before 15:00), whole minute sessions on which 15:00 is
    inside the session; date -> None for other whole minute sessions (early close)."""
    folder = Path(f"{DATA}/alpaca/{SYM}/underlying/trade/1m/v1/data")
    m = pl.concat([pl.read_parquet(f) for f in sorted(folder.glob("*.parquet"))])
    m = m.drop_nulls(["open", "high", "low", "close"])
    m = m.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
    m = m.with_columns(pl.col("ny").dt.date().alias("d"),
                       (pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("m"))
    out = {}
    for (d,), g in m.group_by(["d"]):
        C = 780 if d in EARLY else 960
        g = g.filter((pl.col("m") >= 570) & (pl.col("m") < C)).sort("m")
        if g.height == 0 or not (g["m"][0] <= 585 and g["m"][-1] + 1 >= C - 15):
            continue
        if T > C:
            out[d] = None
            continue
        b = g.filter(pl.col("m") < T)
        out[d] = float(np.round(b["close"][-1], 4)) if b.height else None
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    D = pl.read_parquet(f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet")
    D = D.filter(pl.col("close").is_not_null()).sort("date").with_columns(pl.col("close").round(4))
    dates = D["date"].to_list()
    close = D["close"].to_numpy()
    p15 = price_at_T()
    start = dt.date.fromisoformat(a.start) if a.start else min(p15)
    end = dt.date.fromisoformat(a.end) if a.end else None
    idx = [i for i, d in enumerate(dates) if d >= start and (end is None or d <= end)]
    sel, absmv, signed = [], [], []
    no_value = 0
    for i in idx:
        p = p15.get(dates[i])
        if p is None or i == 0:
            no_value += 1
            continue
        chg = (p / close[i - 1] - 1) * 100
        if r6(chg) >= 1:
            sel.append(i)
            mv = (close[i] / p - 1) * 100
            signed.append(mv)
            absmv.append(abs(mv))
    A = np.array(absmv)
    S = np.array(signed)
    n = len(A)
    out = {
        "what": "SPY sessions with the 15:00 New York price at least 1% above the previous close: absolute % move from "
                "the 15:00 price to the session close, median and 90th percentile.",
        "period": [str(dates[idx[0]]), str(dates[idx[-1]])] if idx else [None, None],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": len(sel),
        "figures": {
            "n": n,
            "abs_move_median_pct": float(np.median(A)) if n else None,
            "abs_move_p90_pct": float(np.percentile(A, 90)) if n else None,
            "abs_move_mean_pct": float(A.mean()) if n else None,
            "sessions_without_15h_price": no_value,
        },
        "alternatives": {
            "signed move (adds to the gain vs gives some back)": {"figures": {
                "signed_mean_pct": float(S.mean()) if n else None,
                "signed_median_pct": float(np.median(S)) if n else None,
                "up_count": int((np.round(S, 6) > 0).sum()), "down_count": int((np.round(S, 6) < 0).sum()),
                "flat_count": int((np.round(S, 6) == 0).sum())}}},
        "conventions": [
            "prices rounded to 4 decimals on load; the 1% threshold compared on values rounded to 6 decimals (at least = >=)",
            "price at 15:00 = close of the last one-minute bar starting before 15:00 New York time (the 14:59 bar)",
            "only whole minute sessions have a 15:00 price; early-close days (13:00) have none and are left out",
            "previous close and close = daily record's close",
            "90th percentile by numpy linear interpolation",
            "default period: from the first session with one-minute bars (2016-01-04)",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
