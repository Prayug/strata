"""SPY: sessions opening more than 0.5% above the previous close, after a previous session that closed below its own
prior close; how often the session trades back down to (at or below) the previous close.

Default period: 2016-01-04 (start of the one-minute history) to the last stored session.
"""
import argparse
import datetime as dt
import glob
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "SPY"
EARLY = [dt.date(2016, 11, 25), dt.date(2017, 7, 3), dt.date(2017, 11, 24), dt.date(2018, 7, 3), dt.date(2018, 11, 23),
         dt.date(2018, 12, 24), dt.date(2019, 7, 3), dt.date(2019, 11, 29), dt.date(2019, 12, 24), dt.date(2020, 11, 27),
         dt.date(2020, 12, 24), dt.date(2021, 11, 26), dt.date(2022, 11, 25), dt.date(2023, 7, 3), dt.date(2023, 11, 24),
         dt.date(2024, 7, 3), dt.date(2024, 11, 29), dt.date(2024, 12, 24), dt.date(2025, 7, 3), dt.date(2025, 11, 28),
         dt.date(2025, 12, 24), dt.date(2026, 11, 27), dt.date(2026, 12, 24)]


def r6(x):
    return float(np.round(x, 6))


def load_daily():
    d = pl.read_parquet(f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet")
    d = d.filter(pl.col("close").is_not_null()).sort("date")
    return d.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")])


def minute_sessions():
    files = sorted(glob.glob(f"{DATA}/alpaca/{SYM}/underlying/trade/1m/v1/data/*.parquet"))
    m = pl.concat([pl.read_parquet(f) for f in files])
    m = m.drop_nulls(["open", "high", "low", "close"])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(ny.dt.date().alias("d"), (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
    m = m.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")])
    m = m.with_columns(pl.when(pl.col("d").is_in(EARLY)).then(780).otherwise(960).alias("C"))
    m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort("ts")
    g = m.group_by("d").agg(
        pl.col("m").min().alias("mn"), pl.col("m").max().alias("mx"), pl.col("C").first().alias("C"),
        pl.col("open").first().alias("mopen"), pl.col("low").min().alias("mlow"),
    )
    return g.filter((pl.col("mn") <= 585) & (pl.col("mx") + 1 >= pl.col("C") - 15))


def study(t, red_rule, use_minutes):
    """t: daily rows (whole history) with minute columns joined; returns (selected, k, n, unknown, hits, misses)."""
    rows = t.to_dicts()
    sel, hits, misses, unk = [], [], [], []
    for i, r in enumerate(rows):
        if not r["in_period"]:
            continue
        if i < 2:
            continue  # previous sessions needed; unknown -> not evaluable
        p, pp = rows[i - 1], rows[i - 2]
        whole = use_minutes and r["mn"] is not None
        op = r["mopen"] if whole else r["open"]
        if op is None or p["close"] in (None, 0):
            continue
        gap = (op / p["close"] - 1) * 100
        if not r6(gap) > r6(0.5):
            continue
        if red_rule == "prev_close":
            red = r6(p["close"]) < r6(pp["close"])
        else:
            popen = p["mopen"] if (use_minutes and p["mn"] is not None) else p["open"]
            if popen is None:
                continue
            red = r6(p["close"]) < r6(popen)
        if not red:
            continue
        sel.append(r["date"])
        lvl = round(p["close"], 4)
        if whole:
            lo = min(r["mlow"], r["close"])  # session close is an observation at the last minute
        else:
            lo = r["low"]
        if lo is None:
            unk.append(r["date"])
            continue
        (hits if r6(lo) <= r6(lvl) else misses).append(r["date"])
    k, n = len(hits), len(hits) + len(misses)
    return sel, k, n, unk, hits, misses


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(2016, 1, 4)
    end = dt.date.fromisoformat(a.end) if a.end else None
    D = load_daily()
    g = minute_sessions()
    t = D.join(g, left_on="date", right_on="d", how="left").sort("date")
    inp = pl.col("date") >= start
    if end:
        inp = inp & (pl.col("date") <= end)
    t = t.with_columns(inp.alias("in_period"))
    per = t.filter(pl.col("in_period"))
    sel, k, n, unk, hits, misses = study(t, "prev_close", True)
    pct = 100 * k / n if n else None

    # alternatives
    _, k2, n2, _, _, _ = study(t, "own_open", True)
    # daily-only over the longer daily history (whole stored daily record unless --start given)
    t3 = t.with_columns((((pl.col("date") >= dt.date.fromisoformat(a.start)) if a.start else pl.lit(True)) & ((pl.col("date") <= end) if end else pl.lit(True))).alias("in_period"))
    _, k3, n3, _, _, _ = study(t3, "prev_close", False)
    p3 = t3.filter(pl.col("in_period"))

    out = {
        "what": "SPY: among sessions that open >0.5% above the previous close after a previous session that closed below its own prior close, the share that trade at or below the previous close during the regular session.",
        "period": [str(per["date"].min()), str(per["date"].max())],
        "sessions_in_period": per.height,
        "sessions_meeting_conditions": len(sel),
        "figures": {"faded_to_prev_close": k, "qualifying_days": n, "percent": pct, "unknown_outcome": len(unk)},
        "alternatives": {
            "red day = previous session closed below its own open": {"figures": {"faded_to_prev_close": k2, "qualifying_days": n2, "percent": 100 * k2 / n2 if n2 else None}},
            "daily opens and lows over the whole daily history": {"figures": {"faded_to_prev_close": k3, "qualifying_days": n3, "percent": 100 * k3 / n3 if n3 else None, "period": [str(p3["date"].min()), str(p3["date"].max())]}},
        },
        "conventions": [
            "Default period 2016-01-04 (first one-minute session) to the last stored session.",
            "Prices rounded to 4 decimals; comparisons at 6 decimals.",
            "Open = first regular-session one-minute bar's open on whole-minute sessions, else the daily open; previous closes from the daily record.",
            "Gap: (open / previous close - 1) * 100 > 0.5 (strict).",
            "Fade = some regular-session observation (bars 09:30 to the close, plus the daily close) has low <= previous close (at or below, i.e. touch).",
            "Early closes end at 13:00; non-whole-minute sessions use the daily low.",
        ],
    }
    print(json.dumps(out, default=str))


main()
