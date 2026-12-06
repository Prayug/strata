"""IWM: mean open-to-close percentage change per weekday, calendar years 2016-2025 by default."""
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
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]


def load_daily():
    d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    for c in ["open", "high", "low", "close"]:
        d = d.with_columns(pl.Series(c, np.round(d[c].to_numpy().astype(float), 4)))
    return d


def first_bar_open():
    """Open of the first bar on whole minute sessions: {date: open}."""
    m = pl.concat([pl.read_parquet(f) for f in sorted(glob.glob(MIN_GLOB))])
    m = m.drop_nulls(["open", "high", "low", "close"])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(ny.dt.date().alias("d"), (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
    m = m.with_columns(pl.col("d").is_in(list(EARLY)).alias("early"))
    m = m.with_columns(pl.when(pl.col("early")).then(780).otherwise(960).alias("C"))
    m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort("ts")
    g = m.group_by("d").agg(pl.col("m").first().alias("mn"), pl.col("m").last().alias("mx"), pl.col("C").first(),
                            pl.col("open").first().alias("o"))
    g = g.filter((pl.col("mn") <= 585) & (pl.col("mx") + 1 >= pl.col("C") - 15))
    return {r[0]: float(np.round(r[1], 4)) for r in g.select("d", "o").iter_rows()}


def calc(d, fo, start, end):
    rows = d.filter((pl.col("date") >= start) & (pl.col("date") <= end))
    groups = {k: [] for k in DAYS}
    n_minute = 0
    for date, o_daily, c in rows.select("date", "open", "close").iter_rows():
        o = fo.get(date)
        if o is not None:
            n_minute += 1
        else:
            o = o_daily
        if o is None or o == 0:
            continue
        groups[DAYS[date.weekday()]].append((c / o - 1) * 100)
    figs = {}
    for k in DAYS:
        a = np.array(groups[k])
        figs[f"{k} mean open-to-close %"] = float(a.mean()) if len(a) else None
        figs[f"{k} median open-to-close %"] = float(np.median(a)) if len(a) else None
        figs[f"{k} sessions"] = int(len(a))
        figs[f"{k} share of sessions closing above open %"] = float(100 * (np.round(a, 6) > 0).mean()) if len(a) else None
    allv = np.concatenate([np.array(groups[k]) for k in DAYS])
    figs["all days mean open-to-close %"] = float(allv.mean())
    try:
        from scipy import stats
        f, p = stats.f_oneway(*[groups[k] for k in DAYS])
        h, pk = stats.kruskal(*[groups[k] for k in DAYS])
        figs["ANOVA F"] = float(f)
        figs["ANOVA p-value"] = float(p)
        figs["Kruskal-Wallis p-value"] = float(pk)
    except Exception:
        pass
    dates = rows["date"]
    return figs, [str(dates.min()), str(dates.max())], rows.height, int(len(allv)), n_minute


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(2016, 1, 1)
    end = dt.date.fromisoformat(a.end) if a.end else dt.date(2025, 12, 31)
    d = load_daily()
    fo = first_bar_open()
    figs, period, n, k, nm = calc(d, fo, start, end)
    alt = {}
    if not a.start and not a.end:
        last = d["date"].max()
        s2 = dt.date(last.year - 10, last.month, last.day) + dt.timedelta(days=1)
        f2, p2, n2, k2, _ = calc(d, fo, s2, last)
        alt["most recent ten years up to the latest stored day"] = {"period": p2, "sessions": n2, "figures": f2}
    out = {
        "what": "IWM: for each weekday, the mean (and median) percentage change from the session's open to its close, "
                "(close / open - 1) * 100, over the sessions of the period, plus a one-way ANOVA / Kruskal-Wallis test of whether weekdays differ.",
        "period": period,
        "sessions_in_period": n,
        "sessions_meeting_conditions": k,
        "figures": figs,
        "alternatives": alt,
        "conventions": [
            "Default period: calendar years 2016 through 2025 (sessions 2016-01-04 to 2025-12-31).",
            "open = first one-minute bar's open on a whole minute session, else the daily record's open; close = daily record's close (PLAN_CALCULATION section 3).",
            f"{nm} of the period's sessions are whole minute sessions; the rest use the daily open.",
            "Prices rounded to 4 decimals on load; early closes (13:00) hard-coded from the NYSE calendar.",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
