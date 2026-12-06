import argparse
import datetime as dt
import glob
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
# NYSE early closes (13:00 New York) in the span of the stored one-minute bars; checked against the bars themselves.
EARLY = {dt.date(*x) for x in [
    (2016, 11, 25), (2017, 7, 3), (2017, 11, 24), (2018, 7, 3), (2018, 11, 23), (2018, 12, 24), (2019, 7, 3),
    (2019, 11, 29), (2019, 12, 24), (2020, 11, 27), (2020, 12, 24), (2021, 11, 26), (2022, 11, 25), (2023, 7, 3),
    (2023, 11, 24), (2024, 7, 3), (2024, 11, 29), (2024, 12, 24), (2025, 7, 3), (2025, 11, 28), (2025, 12, 24),
    (2026, 11, 27), (2026, 12, 24)]}


def r4(x):
    return None if x is None else float(np.round(x, 4))


def r6(x):
    return float(np.round(x, 6))


def load(sym):
    """Per session: daily record rounded to 4 dp, plus the session open/high/low by the published conventions
    (whole minute session: first bar's open; highest bar high / lowest bar low together with the close)."""
    d = pl.read_parquet(f"{DATA}/yahoo/{sym}/underlying/trade/1d/v1/data/daily.parquet")
    d = d.filter(pl.col("close").is_not_null()).sort("date")
    d = d.with_columns([pl.Series(c, np.round(d[c].to_numpy(), 4)) for c in ["open", "high", "low", "close"]])
    files = sorted(glob.glob(f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data/*.parquet"))
    m = pl.concat([pl.read_parquet(f) for f in files]) if files else None
    mins = {}
    if m is not None:
        m = m.drop_nulls(["open", "high", "low", "close"])
        m = m.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
        m = m.with_columns(pl.col("ny").dt.date().alias("d"),
                           (pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("m"))
        m = m.with_columns(pl.when(pl.col("d").is_in(list(EARLY))).then(780).otherwise(960).alias("C"))
        m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C")))
        m = m.with_columns([pl.Series(c, np.round(m[c].to_numpy(), 4)) for c in ["open", "high", "low", "close"]]).sort("ts")
        g = m.group_by("d").agg(pl.col("open").sort_by("m").first().alias("mopen"), pl.col("high").max().alias("mhigh"),
                                pl.col("low").min().alias("mlow"), pl.col("m").min().alias("first"),
                                pl.col("m").max().alias("last"), pl.col("C").first().alias("C"))
        g = g.filter((pl.col("first") <= 585) & (pl.col("last") + 1 >= pl.col("C") - 15))
        mins = {r["d"]: r for r in g.to_dicts()}
    rows = []
    for r in d.to_dicts():
        w = mins.get(r["date"])
        s = dict(date=r["date"], close=r["close"], dopen=r["open"], dhigh=r["high"], dlow=r["low"], whole=w is not None)
        if w is not None:
            s["open"] = w["mopen"]
            s["high"] = max(w["mhigh"], r["close"])
            s["low"] = min(w["mlow"], r["close"])
        else:
            s["open"], s["high"], s["low"] = r["open"], r["high"], r["low"]
        rows.append(s)
    return rows


def args(default_start=None, default_end=None):
    p = argparse.ArgumentParser()
    p.add_argument("--start")
    p.add_argument("--end")
    a = p.parse_args()
    st = dt.date.fromisoformat(a.start) if a.start else default_start
    en = dt.date.fromisoformat(a.end) if a.end else default_end
    return st, en


def in_period(date, st, en):
    return (st is None or date >= st) and (en is None or date <= en)


def pct(k, n):
    return None if n == 0 else 100.0 * k / n


def gap_study(rows, st, en, thresh, open_key="open", minute_only=False, start_floor=None):
    """Sessions of the period (with a previous session) whose open is above the previous close (thresh None) or
    more than thresh percent above it; outcome: close above that open."""
    in_p = [i for i, r in enumerate(rows) if in_period(r["date"], st, en)
            and (start_floor is None or r["date"] >= start_floor) and (not minute_only or r["whole"])]
    sel, hits, eq, below = [], [], [], []
    not_eval = 0
    for i in in_p:
        if i == 0:
            not_eval += 1
            continue
        pc = rows[i - 1]["close"]
        o = rows[i][open_key]
        if thresh is None:
            cond = r6(o) > r6(pc)
        else:
            cond = r6((o / pc - 1) * 100) > r6(thresh)
        if not cond:
            continue
        sel.append(i)
        c = rows[i]["close"]
        if r6(c) > r6(o):
            hits.append(i)
        elif r6(c) == r6(o):
            eq.append(i)
        else:
            below.append(i)
    # baseline: every evaluable session of the period, close above the same open
    base_n = len([i for i in in_p if i > 0])
    base_k = len([i for i in in_p if i > 0 and r6(rows[i]["close"]) > r6(rows[i][open_key])])
    return dict(in_p=in_p, sel=sel, hits=hits, eq=eq, below=below, not_eval=not_eval, base_n=base_n, base_k=base_k)


def figs(res):
    n = len(res["sel"])
    return {"gap_days": n, "closed_above_open": len(res["hits"]), "closed_equal_open": len(res["eq"]),
            "closed_below_open": len(res["below"]), "percent_closed_above_open": pct(len(res["hits"]), n),
            "percent_closed_below_open": pct(len(res["below"]), n),
            "baseline_all_days_n": res["base_n"], "baseline_all_days_closed_above_open": res["base_k"],
            "baseline_percent_closed_above_open": pct(res["base_k"], res["base_n"])}


def period_of(rows, res):
    if not res["in_p"]:
        return [None, None]
    return [rows[res["in_p"][0]]["date"].isoformat(), rows[res["in_p"][-1]]["date"].isoformat()]


CONVENTIONS = [
    "Prices rounded to 4 decimals with numpy.round on load; comparisons made on values rounded to 6 decimals.",
    "Session open: the first one-minute bar's open (09:30 bar) on a whole minute session (2016 on), else the daily record's open; close: the daily record's close.",
    "Previous close: the daily record's close of the previous stored session, even when that session lies before the period.",
    "Gap condition strict (open above, or change more than the threshold); outcome strict: close above open; a close equal to the open counts as not above (reported apart).",
    "The first stored session has no previous close and is left out (not evaluable).",
]


def main():
    st, en = args()
    rows = load("QQQ")
    res = gap_study(rows, st, en, 1.0)
    alt_daily = gap_study(rows, st, en, 1.0, open_key="dopen")
    days = []
    for i in reversed(res["sel"]):
        r = rows[i]
        o, pc, c = r["open"], rows[i - 1]["close"], r["close"]
        days.append({"date": r["date"].isoformat(), "prev_close": pc, "open": o, "close": c,
                     "gap_percent": round((o / pc - 1) * 100, 4),
                     "closed_above_open": r6(c) > r6(o)})
    out = {
        "what": "QQQ, all stored daily history: the individual sessions that opened more than 1 percent above the previous close, most recent first, each with whether it closed above its open (counts in figures, days in 'days').",
        "period": period_of(rows, res),
        "sessions_in_period": len(res["in_p"]),
        "sessions_meeting_conditions": len(res["sel"]),
        "figures": figs(res),
        "alternatives": {
            "open taken from the daily record on every session (no one-minute open)": {"figures": figs(alt_daily), "sessions_meeting_conditions": len(alt_daily["sel"])},
        },
        "conventions": CONVENTIONS + ["Gap = (open / previous close - 1) * 100, strictly more than 1.", "Days listed most recent first; every day is listed."],
        "days": days,
    }
    print(json.dumps(out))


main()
