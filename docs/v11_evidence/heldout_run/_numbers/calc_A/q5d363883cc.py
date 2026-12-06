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


def study(rows, st, en, mode="close_to_close", period_on="down_day"):
    in_p = [i for i, r in enumerate(rows) if in_period(r["date"], st, en)]
    down, no_next, not_eval = [], [], 0
    below, above, both, neither = [], [], [], []
    cand = in_p
    if period_on == "next_day":
        cand = [i - 1 for i in in_p]
    for i in cand:
        if i < 0 or (mode == "close_to_close" and i == 0):
            not_eval += 1
            continue
        r = rows[i]
        if mode == "close_to_close":
            ch = (r["close"] / rows[i - 1]["close"] - 1) * 100
        else:
            ch = (r["close"] / r["open"] - 1) * 100
        if not r6(ch) <= r6(-1.5):
            continue
        if i + 1 >= len(rows):
            no_next.append(i)
            continue
        down.append(i)
        n = rows[i + 1]
        b = r6(n["low"]) < r6(r["low"])
        a = r6(n["high"]) > r6(r["high"])
        if b:
            below.append(i)
        if a:
            above.append(i)
        if a and b:
            both.append(i)
        if not a and not b:
            neither.append(i)
    n = len(down)
    f = {"down_days_with_next_session": n, "next_traded_below_down_day_low": len(below),
         "next_traded_above_down_day_high": len(above), "next_did_both": len(both), "next_did_neither": len(neither),
         "percent_below_low": pct(len(below), n), "percent_above_high": pct(len(above), n),
         "percent_both": pct(len(both), n), "percent_neither": pct(len(neither), n),
         "down_days_without_next_session": len(no_next)}
    return in_p, down, f


def main():
    st, en = args(default_start=dt.date(2016, 1, 1))
    rows = load("QQQ")
    in_p, down, f = study(rows, st, en)
    _, d2, f2 = study(rows, st, en, mode="open_to_close")
    _, d3, f3 = study(rows, st, en, period_on="next_day")
    out = {
        "what": "QQQ, 2016 to the latest stored session: of the sessions that closed at least 1.5 percent below the previous close, the share whose next session trades below the down day's low, above its high, and both (regular session).",
        "period": [rows[in_p[0]]["date"].isoformat(), rows[in_p[-1]]["date"].isoformat()] if in_p else [None, None],
        "sessions_in_period": len(in_p),
        "sessions_meeting_conditions": len(down),
        "figures": f,
        "alternatives": {
            "down day measured open to close (close / open - 1 <= -1.5%)": {"figures": f2, "sessions_meeting_conditions": len(d2)},
            "period applied to the following session instead of the down day": {"figures": f3, "sessions_meeting_conditions": len(d3)},
        },
        "conventions": [
            "Prices rounded to 4 decimals with numpy.round on load; comparisons made on values rounded to 6 decimals.",
            "Down day: (close / previous close - 1) * 100 <= -1.5 (at least 1.5 percent), daily record closes; the period selects the down day; its previous close may lie before the period.",
            "High and low of a session: on a whole minute session, the highest bar high / lowest bar low of the regular-session one-minute bars (09:30 to the close, 13:00 on an early close) together with the daily close; else the daily record's high/low (SPY 2019-08-12-type partial sessions fall back to the daily record).",
            "Trading through is strict: next low below the down day's low; next high above the down day's high. A down day with no next stored session is counted apart.",
        ],
    }
    print(json.dumps(out))


main()
