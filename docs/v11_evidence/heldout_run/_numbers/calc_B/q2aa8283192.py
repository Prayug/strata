"""Reference for q2aa8283192.

QQQ, whole daily history (from 1999-03-10): sessions i where the three previous closes each fell
(close[i-1] < close[i-2] < close[i-3] < close[i-4], i.e. three or more down closes ending the day before)
and that open below the previous close (open[i] < close[i-1]).
Measure (1) open-to-close of session i in percent, (2) close[i] to close[i+5] in percent.
Report n, mean, median and share positive of each.

Conventions (PLAN_CALCULATION.md sections 1-5): prices rounded to 4 decimals on load; comparisons on values
rounded to 6 decimals; `open` is the first one-minute bar's open on a whole minute session (2016-01-04 on),
else the daily record's open; `close` is always the daily record's close; previous closes may reach before
the period's first session; a session with no 5th following session has no value for measure (2).
"""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "QQQ"
DAILY = f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet"
MIN_DIR = f"{DATA}/alpaca/{SYM}/underlying/trade/1m/v1/data"


def early_close(d: dt.date) -> bool:
    if d.month == 7 and d.day == 3 and d.weekday() < 5:
        return True
    if d.month == 12 and d.day == 24 and d.weekday() < 5:
        return True
    if d.month == 11 and d.weekday() == 4:  # Friday after the 4th Thursday
        th = d - dt.timedelta(days=1)
        first = dt.date(d.year, 11, 1)
        first_thu = first + dt.timedelta(days=(3 - first.weekday()) % 7)
        return th == first_thu + dt.timedelta(days=21)
    return False


def minute_opens(years):
    import os
    frames = []
    for y in years:
        p = f"{MIN_DIR}/{y}.parquet"
        if os.path.exists(p):
            frames.append(pl.read_parquet(p))
    if not frames:
        return {}
    m = pl.concat(frames).drop_nulls(["open", "high", "low", "close"])
    m = m.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
    m = m.with_columns(
        pl.col("ny").dt.date().alias("d"),
        (pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("m"),
    ).sort("ts")
    out = {}
    for (d,), g in m.group_by(["d"]):
        c = 780 if early_close(d) else 960
        g = g.filter((pl.col("m") >= 570) & (pl.col("m") < c)).sort("m")
        if g.height == 0:
            continue
        if g["m"][0] <= 585 and g["m"][-1] + 1 >= c - 15:
            out[d] = float(np.round(g["open"][0], 4))
    return out


def stats(vals):
    a = np.array(vals, dtype=float)
    n = len(a)
    if n == 0:
        return {"n": 0, "mean_pct": None, "median_pct": None, "share_positive_pct": None}
    r = np.round(a, 6)
    return {
        "n": n,
        "mean_pct": float(np.mean(a)),
        "median_pct": float(np.median(a)),
        "positive": int((r > 0).sum()),
        "share_positive_pct": float(100 * (r > 0).sum() / n),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    d = pl.read_parquet(DAILY).drop_nulls(["close"]).sort("date")
    dates = d["date"].to_list()
    close = np.round(d["close"].to_numpy().astype(float), 4)
    dopen = np.round(d["open"].to_numpy().astype(float), 4)
    mo = minute_opens(range(min(x.year for x in dates), max(x.year for x in dates) + 1))
    opn = np.array([mo.get(x, dopen[i]) for i, x in enumerate(dates)])
    N = len(dates)
    r6 = lambda x: np.round(x, 6)
    start = dt.date.fromisoformat(a.start) if a.start else None
    end = dt.date.fromisoformat(a.end) if a.end else None
    idx = [i for i, x in enumerate(dates) if (start is None or x >= start) and (end is None or x <= end)]

    def run(open_arr, exactly_three):
        sel, notev = [], 0
        for i in idx:
            if i < 4:
                notev += 1
                continue
            down3 = all(r6(close[i - k]) < r6(close[i - k - 1]) for k in (1, 2, 3))
            gap = r6(open_arr[i]) < r6(close[i - 1])
            if not (down3 and gap):
                continue
            if exactly_three:
                if i < 5:
                    notev += 1
                    continue
                if r6(close[i - 4]) < r6(close[i - 5]):
                    continue
            sel.append(i)
        oc = [(close[i] / open_arr[i] - 1) * 100 for i in sel if open_arr[i] != 0]
        fwd = [(close[i + 5] / close[i] - 1) * 100 for i in sel if i + 5 < N]
        return sel, notev, oc, fwd

    sel, notev, oc, fwd = run(opn, False)
    s1, s2 = stats(oc), stats(fwd)
    figures = {
        "signal days": len(sel),
        "open_to_close n": s1["n"], "open_to_close mean %": s1["mean_pct"], "open_to_close median %": s1["median_pct"],
        "open_to_close positive": s1.get("positive"), "open_to_close share positive %": s1["share_positive_pct"],
        "next5 close_to_close n": s2["n"], "next5 mean %": s2["mean_pct"], "next5 median %": s2["median_pct"],
        "next5 positive": s2.get("positive"), "next5 share positive %": s2["share_positive_pct"],
        "next5 no value (fewer than 5 sessions after)": len(sel) - s2["n"],
    }
    alts = {}
    for name, oa, ex in (("exactly three down closes (the fourth-previous close not below the fifth-previous)", opn, True),
                         ("open taken from the daily record on every session (not the first minute bar)", dopen, False)):
        sa, _, oca, fwa = run(oa, ex)
        t1, t2 = stats(oca), stats(fwa)
        alts[name] = {"figures": {
            "signal days": len(sa),
            "open_to_close mean %": t1["mean_pct"], "open_to_close median %": t1["median_pct"],
            "open_to_close share positive %": t1["share_positive_pct"],
            "next5 n": t2["n"], "next5 mean %": t2["mean_pct"], "next5 median %": t2["median_pct"],
            "next5 share positive %": t2["share_positive_pct"]}}
    print(json.dumps({
        "what": "QQQ sessions after three (or more) consecutive lower closes that open below the previous close: "
                "open-to-close % that day and close-to-close % to the 5th following session; n, mean, median, share positive.",
        "period": [str(dates[idx[0]]), str(dates[idx[-1]])] if idx else [None, None],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": len(sel),
        "not_evaluable": notev,
        "figures": figures,
        "alternatives": alts,
        "signal_dates_last10": [str(dates[i]) for i in sel[-10:]],
        "conventions": [
            "prices rounded to 4 decimals on load; comparisons on 6-decimal rounding",
            "open = first one-minute bar's open on whole minute sessions (2016-01-04 on), daily record's open before",
            "close = daily record's close",
            "three or more down closes (as the author's if_asked says): only the last three are tested",
            "previous closes may reach before the period's first session; forward 5-session move has no value when the 5th session is not stored",
            "share positive = value > 0 after rounding to 6 decimals",
        ],
    }))


if __name__ == "__main__":
    main()
