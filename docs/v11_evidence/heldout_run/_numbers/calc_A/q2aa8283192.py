"""QQQ: sessions after three (or more) consecutive lower closes that open below the previous close.
Measures (1) open-to-close % of that session and (2) close-to-close % from that session's close to the close 5 sessions
later: mean, median, share positive. Default period: the whole stored QQQ history (it starts 1999-03-10)."""
import argparse
import datetime as dt
import json
from pathlib import Path

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "QQQ"
EARLY = {dt.date.fromisoformat(s) for s in (
    "2016-11-25 2017-07-03 2017-11-24 2018-07-03 2018-11-23 2018-12-24 2019-07-03 2019-11-29 2019-12-24 "
    "2020-11-27 2020-12-24 2021-11-26 2022-11-25 2023-07-03 2023-11-24 2024-07-03 2024-11-29 2024-12-24 "
    "2025-07-03 2025-11-28 2025-12-24 2026-11-27 2026-12-24").split()}


def r6(x):
    return np.round(x, 6)


def load_daily(sym):
    d = pl.read_parquet(f"{DATA}/yahoo/{sym}/underlying/trade/1d/v1/data/daily.parquet")
    d = d.filter(pl.col("close").is_not_null()).sort("date")
    return d.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")])


def minute_first_open(sym):
    """date -> first bar's open, for whole minute sessions only."""
    folder = Path(f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data")
    files = sorted(folder.glob("*.parquet"))
    if not files:
        return {}
    m = pl.concat([pl.read_parquet(f) for f in files])
    m = m.drop_nulls(["open", "high", "low", "close"])
    m = m.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
    m = m.with_columns(pl.col("ny").dt.date().alias("d"),
                       (pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("m"))
    out = {}
    for (d,), g in m.group_by(["d"]):
        C = 780 if d in EARLY else 960
        g = g.filter((pl.col("m") >= 570) & (pl.col("m") < C)).sort("m")
        if g.height == 0:
            continue
        if g["m"][0] <= 585 and g["m"][-1] + 1 >= C - 15:
            out[d] = float(np.round(g["open"][0], 4))
    return out


def stats(vals):
    a = np.array(vals, dtype=float)
    if len(a) == 0:
        return {"n": 0, "mean_pct": None, "median_pct": None, "share_positive_pct": None}
    return {"n": int(len(a)), "mean_pct": float(a.mean()), "median_pct": float(np.median(a)),
            "share_positive_pct": float(100 * (r6(a) > 0).sum() / len(a)),
            "positive_count": int((r6(a) > 0).sum())}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    D = load_daily(SYM)
    dates = D["date"].to_list()
    close = D["close"].to_numpy()
    dopen = D["open"].to_numpy()
    mo = minute_first_open(SYM)
    opn = np.array([mo.get(d, dopen[i]) for i, d in enumerate(dates)])
    start = dt.date.fromisoformat(a.start) if a.start else None
    end = dt.date.fromisoformat(a.end) if a.end else None
    idx = [i for i, d in enumerate(dates) if (start is None or d >= start) and (end is None or d <= end)]
    N = len(dates)

    def down(j):  # close of session j below close of j-1; None if unknown
        if j - 1 < 0:
            return None
        return bool(r6(close[j]) < r6(close[j - 1]))

    sel, sel_exact = [], []
    unknown = 0
    for i in idx:
        conds = [down(i - 1), down(i - 2), down(i - 3), (bool(r6(opn[i]) < r6(close[i - 1])) if i >= 1 else None)]
        if any(c is False for c in conds):
            continue
        if any(c is None for c in conds):
            unknown += 1
            continue
        sel.append(i)
        d4 = down(i - 4)
        if d4 is False:
            sel_exact.append(i)

    def measures(rows):
        oc = [(close[i] / opn[i] - 1) * 100 for i in rows]
        f5 = [(close[i + 5] / close[i] - 1) * 100 for i in rows if i + 5 < N]
        return oc, f5

    oc, f5 = measures(sel)
    so, s5 = stats(oc), stats(f5)
    eo, e5 = measures(sel_exact)
    xo, x5 = stats(eo), stats(e5)
    out = {
        "what": "QQQ sessions whose previous three closes were each below the close before (3 or more down closes) and "
                "whose open is below the previous close: (1) open-to-close % that session, (2) % change from that close "
                "to the close 5 sessions later; mean, median, share positive.",
        "period": [str(dates[idx[0]]), str(dates[idx[-1]])] if idx else [None, None],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": len(sel),
        "figures": {
            "open_to_close_n": so["n"], "open_to_close_mean_pct": so["mean_pct"],
            "open_to_close_median_pct": so["median_pct"], "open_to_close_share_positive_pct": so["share_positive_pct"],
            "open_to_close_positive_count": so.get("positive_count", 0),
            "next5_close_to_close_n": s5["n"], "next5_mean_pct": s5["mean_pct"], "next5_median_pct": s5["median_pct"],
            "next5_share_positive_pct": s5["share_positive_pct"], "next5_positive_count": s5.get("positive_count", 0),
            "next5_no_value": len(sel) - s5["n"],
        },
        "alternatives": {
            "exactly three down closes (the close four sessions back was not below the one before)": {"figures": {
                "sessions": len(sel_exact),
                "open_to_close_n": xo["n"], "open_to_close_mean_pct": xo["mean_pct"],
                "open_to_close_median_pct": xo["median_pct"], "open_to_close_share_positive_pct": xo["share_positive_pct"],
                "next5_n": x5["n"], "next5_mean_pct": x5["mean_pct"], "next5_median_pct": x5["median_pct"],
                "next5_share_positive_pct": x5["share_positive_pct"]}}},
        "conventions": [
            "prices rounded to 4 decimals on load; comparisons on values rounded to 6 decimals",
            "down close = close strictly below the previous session's close; gap down = open strictly below previous close",
            "open = first one-minute bar's open on whole minute sessions (2016 on), else the daily record's open",
            "close = daily record's close",
            "the 5-session move runs from the trigger day's close to the close of session i+5; no value when that session is not stored (counted as next5_no_value)",
            "share positive = strictly above 0 after rounding to 6 decimals",
            "sessions whose prior closes are not stored (start of history) are not evaluable: %d" % unknown,
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
