"""Reference: IWM mean open-to-close percent change by weekday, calendar years 2016-2025 (default).

open = first one-minute bar's open on a whole minute session, else the daily record's open (PLAN_CALCULATION 3);
close = the daily record's close. Prices rounded to 4 decimals when loaded."""
import argparse
import datetime as dt
import json
import glob

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "IWM"


def early_close(d: dt.date) -> bool:
    wd = d.weekday()
    if d.month == 11 and wd == 4:
        # Friday after the fourth Thursday of November
        first = dt.date(d.year, 11, 1)
        first_thu = first + dt.timedelta(days=(3 - first.weekday()) % 7)
        return d == first_thu + dt.timedelta(days=22)
    if d.month == 12 and d.day == 24 and wd <= 3:
        return True
    if d.month == 7 and d.day == 3 and wd <= 3:
        return True
    return False


def load_daily(sym):
    d = pl.read_parquet(f"{DATA}/yahoo/{sym}/underlying/trade/1d/v1/data/daily.parquet")
    d = d.filter(pl.col("close").is_not_null()).sort("date")
    return d.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")])


def minute_first_open(sym):
    """date -> first bar open, for whole minute sessions only."""
    files = sorted(glob.glob(f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data/*.parquet"))
    m = pl.concat([pl.read_parquet(f) for f in files])
    m = m.drop_nulls(["open", "high", "low", "close"])
    m = m.with_columns(t=pl.col("ts").dt.convert_time_zone("America/New_York"))
    m = m.with_columns(d=pl.col("t").dt.date(), mm=pl.col("t").dt.hour().cast(pl.Int32) * 60 + pl.col("t").dt.minute().cast(pl.Int32))
    dates = m["d"].unique().to_list()
    cmap = pl.DataFrame({"d": dates, "C": [780 if early_close(x) else 960 for x in dates]}, schema={"d": pl.Date, "C": pl.Int32})
    m = m.join(cmap, on="d").filter((pl.col("mm") >= 570) & (pl.col("mm") < pl.col("C"))).sort("ts")
    g = m.group_by("d").agg(pl.col("mm").first().alias("first_m"), pl.col("mm").last().alias("last_m"),
                            pl.col("open").first().alias("mopen"), pl.col("C").first())
    g = g.filter((pl.col("first_m") <= 585) & (pl.col("last_m") + 1 >= pl.col("C") - 15))
    return g.select(pl.col("d").alias("date"), pl.col("mopen").round(4))


def weekday_stats(df, col):
    out = {}
    groups = []
    for wd, name in enumerate(["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"], start=1):
        v = df.filter(pl.col("wd") == wd)[col].to_numpy()
        groups.append(v)
        out[name] = {"n": int(len(v)), "mean_pct": float(np.mean(v)) if len(v) else None,
                     "median_pct": float(np.median(v)) if len(v) else None,
                     "std_pct": float(np.std(v, ddof=1)) if len(v) > 1 else None,
                     "share_up_pct": float(100 * np.mean(np.round(v, 6) > 0)) if len(v) else None}
    allv = np.concatenate(groups)
    k = len(groups)
    grand = allv.mean()
    ssb = sum(len(g) * (g.mean() - grand) ** 2 for g in groups)
    ssw = sum(((g - g.mean()) ** 2).sum() for g in groups)
    F = (ssb / (k - 1)) / (ssw / (len(allv) - k))
    return out, float(F), float(grand), int(len(allv))


def run(df, start, end, col):
    p = df.filter((pl.col("date") >= start) & (pl.col("date") <= end))
    stats, F, grand, n = weekday_stats(p, col)
    return p, stats, F, grand, n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(2016, 1, 1)
    end = dt.date.fromisoformat(a.end) if a.end else dt.date(2025, 12, 31)

    d = load_daily(SYM)
    mo = minute_first_open(SYM)
    d = d.join(mo, on="date", how="left").with_columns(
        o=pl.coalesce(pl.col("mopen"), pl.col("open")),
        wd=pl.col("date").dt.weekday())
    d = d.filter(pl.col("o").is_not_null() & (pl.col("o") != 0))
    d = d.with_columns(oc=(pl.col("close") / pl.col("o") - 1) * 100,
                       oc_daily=(pl.col("close") / pl.col("open") - 1) * 100)

    p, stats, F, grand, n = run(d, start, end, "oc")
    figures = {f"{k} mean open-to-close %": v["mean_pct"] for k, v in stats.items()}
    figures.update({f"{k} sessions": v["n"] for k, v in stats.items()})
    figures.update({f"{k} median open-to-close %": v["median_pct"] for k, v in stats.items()})
    figures["all days mean open-to-close %"] = grand
    figures["one-way ANOVA F statistic (4, n-5)"] = F

    alternatives = {}
    last = d["date"].max()
    alt_start = dt.date(last.year - 10, last.month, last.day) + dt.timedelta(days=1)
    _, s2, F2, g2, n2 = run(d, alt_start, last, "oc")
    alt_fig = {f"{k} mean open-to-close %": v["mean_pct"] for k, v in s2.items()}
    alt_fig.update({f"{k} sessions": v["n"] for k, v in s2.items()})
    alt_fig["one-way ANOVA F statistic"] = F2
    alternatives[f"most recent ten years up to the latest stored day ({alt_start} to {last})"] = {"figures": alt_fig, "sessions": n2}
    _, s3, F3, _, _ = run(d, start, end, "oc_daily")
    alternatives["(convention check, not an also_fine reading) open taken from the daily record for every session"] = {
        "figures": {f"{k} mean open-to-close %": v["mean_pct"] for k, v in s3.items()}}

    print(json.dumps({
        "what": "IWM: mean (and median) percent change from the session's open to its close, per weekday Monday-Friday, over the sessions of the period; ANOVA F to gauge whether weekdays differ.",
        "period": [str(p["date"].min()), str(p["date"].max())],
        "sessions_in_period": int(p.height),
        "sessions_meeting_conditions": n,
        "figures": figures,
        "alternatives": alternatives,
        "conventions": [
            "open = first one-minute bar's open (09:30 bar) on a whole minute session, else the daily record's open; close = daily record's close",
            "prices rounded to 4 decimals on load",
            "default period = calendar years 2016-2025 as the intent states",
            "change in percent = (close/open - 1) * 100; every session of the period counted, no filter",
        ],
    }))


if __name__ == "__main__":
    main()
