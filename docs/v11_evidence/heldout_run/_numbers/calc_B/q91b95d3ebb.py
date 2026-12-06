"""IWM: sessions opening more than 1% below the previous close; how often the price reaches the previous close the same session."""
import argparse
import datetime as dt
import glob
import json

import numpy as np
import polars as pl

SYM = "IWM"
DAILY = f"/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet"
MIN_GLOB = f"/Users/prayugsigdel/Coding/strata/data/market/datasets/alpaca/{SYM}/underlying/trade/1m/v1/data/*.parquet"
EARLY = {dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03", "2019-11-29",
    "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03",
    "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27"]}


def r4(x):
    return np.round(np.asarray(x, dtype=float), 4)


def load_daily():
    d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    for c in ["open", "high", "low", "close"]:
        d = d.with_columns(pl.Series(c, r4(d[c].to_numpy())))
    return d


def minute_sessions():
    """Whole minute sessions: {date: (first open, max bar high)}."""
    m = pl.concat([pl.read_parquet(f) for f in sorted(glob.glob(MIN_GLOB))])
    m = m.drop_nulls(["open", "high", "low", "close"])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(ny.dt.date().alias("d"), (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
    m = m.with_columns(pl.when(pl.col("d").is_in(list(EARLY))).then(780).otherwise(960).alias("C"))
    m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort("ts")
    g = m.group_by("d").agg(pl.col("m").first().alias("mn"), pl.col("m").last().alias("mx"), pl.col("C").first(),
                            pl.col("open").first().alias("o"), pl.col("high").max().alias("h"))
    g = g.filter((pl.col("mn") <= 585) & (pl.col("mx") + 1 >= pl.col("C") - 15))
    return {r[0]: (float(r4(r[1])), float(r4(r[2]))) for r in g.select("d", "o", "h").iter_rows()}


def calc(d, ms, start, end):
    dates = d["date"].to_list()
    op = d["open"].to_list()
    hi = d["high"].to_list()
    cl = d["close"].to_list()
    hits, misses, unknown = [], [], []
    n_period = 0
    first = last = None
    n_minute = 0
    for i, date in enumerate(dates):
        if date < start or date > end:
            continue
        n_period += 1
        first = first or date
        last = date
        if i == 0:
            unknown.append(date)  # no previous close: condition unknown
            continue
        prev = cl[i - 1]
        if date in ms:
            n_minute += 1
            o, bh = ms[date]
            h = max(bh, cl[i])  # the session's close is one more observation
        else:
            o, h = op[i], hi[i]
        if o is None or prev == 0:
            unknown.append(date)
            continue
        gap = (o / prev - 1) * 100
        if not (np.round(gap, 6) < -1.0):
            continue
        if h is None:
            unknown.append(date)
            continue
        (hits if np.round(h, 6) >= np.round(prev, 6) else misses).append(date)
    k, n = len(hits), len(hits) + len(misses)
    figs = {"gap-down sessions": n, "filled (reached previous close)": k, "not filled": len(misses),
            "fill percent": 100 * k / n if n else None}
    return figs, [str(first), str(last)], n_period, n, n_minute, hits, misses, unknown


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(1900, 1, 1)
    end = dt.date.fromisoformat(a.end) if a.end else dt.date(2100, 1, 1)
    d = load_daily()
    ms = minute_sessions()
    figs, period, np_, n, nm, hits, misses, unk = calc(d, ms, start, end)
    alt = {}
    s2 = max(start, dt.date(2016, 1, 1))
    if s2 <= end:
        f2, p2, _, n2, _, _, _, _ = calc(d, ms, s2, end)
        alt["2016 onward only (minute data)"] = {"period": p2, "figures": f2}
    out = {
        "what": "IWM: among sessions whose open is more than 1% below the previous session's close, the number and percent "
                "on which the price reached (high >= ) the previous close at any time in the same regular session, close included.",
        "period": period,
        "sessions_in_period": np_,
        "sessions_meeting_conditions": n,
        "figures": figs,
        "alternatives": alt,
        "conventions": [
            "Gap: (open / previous close - 1) * 100 < -1, compared after rounding to 6 decimals.",
            "open = first one-minute bar's open on a whole minute session, else the daily open; previous close = daily close of the previous session.",
            "Filled: session high >= previous close; on a whole minute session the high is the highest bar high together with the session close, else the daily high.",
            f"{nm} sessions in the period are whole minute sessions; the rest use the daily record.",
            f"Not evaluable (no previous session): {len(unk)}.",
            "Prices rounded to 4 decimals on load; early closes hard-coded from the NYSE calendar.",
        ],
        "last_hits": [str(x) for x in hits[-5:]],
        "last_misses": [str(x) for x in misses[-5:]],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
