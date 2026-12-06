"""Reference: SPY days with the VIX above 25 (previous session's VIX close) and an open more than 1% below the previous
close: how often the session closed above its open, and the open-to-close move. All stored daily history by default.

open = first one-minute bar's open on a whole minute session, else the daily record's open (PLAN_CALCULATION 3)."""
import argparse
import datetime as dt
import glob
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "SPY"


def early_close(d: dt.date) -> bool:
    wd = d.weekday()
    if d.month == 11 and wd == 4:
        first = dt.date(d.year, 11, 1)
        first_thu = first + dt.timedelta(days=(3 - first.weekday()) % 7)
        return d == first_thu + dt.timedelta(days=22)
    if d.month == 12 and d.day == 24 and wd <= 3:
        return True
    if d.month == 7 and d.day == 3 and wd <= 3:
        return True
    return False


def load_daily(path):
    d = pl.read_parquet(path)
    d = d.filter(pl.col("close").is_not_null()).sort("date")
    return d.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")])


def minute_first_open(sym):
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


def measure(df, vix_col, outcome):
    """df: period rows. condition: vix_col > 25 and gap < -1. Returns dict."""
    cond_known = df.filter(pl.col(vix_col).is_not_null() & pl.col("gap").is_not_null())
    # a session where the gap condition is false is evaluable even if the VIX is missing
    unknown = df.filter((pl.col(vix_col).is_null() | pl.col("gap").is_null())
                        & ~(pl.col("gap").is_not_null() & (pl.col("gap").round(6) >= -1)))
    sel = cond_known.filter((pl.col(vix_col).round(6) > 25) & (pl.col("gap").round(6) < -1))
    if outcome == "close_above_open":
        hit = sel["close"].round(6) > sel["o"].round(6)
    elif outcome == "close_at_or_above_prev_close":
        hit = sel["close"].round(6) >= sel["prev_close"].round(6)
    k = int(hit.sum())
    n = sel.height
    oc = sel["oc"].to_numpy()
    return sel, unknown.height, {
        "sessions selected": n,
        "bounce sessions": k,
        "bounce %": 100 * k / n if n else None,
        "mean open-to-close %": float(np.mean(oc)) if n else None,
        "median open-to-close %": float(np.median(oc)) if n else None,
        "closed below open": int((sel["close"].round(6) < sel["o"].round(6)).sum()),
        "closed equal to open": int((sel["close"].round(6) == sel["o"].round(6)).sum()),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()

    d = load_daily(f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet")
    vix_files = glob.glob(f"{DATA}/cboe/VIX/underlying/*/1d/v1/data/daily.parquet")
    v = load_daily(vix_files[0]).select("date", pl.col("close").alias("vix_close"))
    mo = minute_first_open(SYM)
    d = d.join(mo, on="date", how="left").join(v, on="date", how="left")
    d = d.with_columns(
        o=pl.coalesce(pl.col("mopen"), pl.col("open")),
        prev_close=pl.col("close").shift(1),
        vix_prev=pl.col("vix_close").shift(1),
    )
    d = d.with_columns(
        gap=pl.when(pl.col("prev_close").is_not_null() & (pl.col("prev_close") != 0))
        .then((pl.col("o") / pl.col("prev_close") - 1) * 100),
        oc=(pl.col("close") / pl.col("o") - 1) * 100,
    )
    start = dt.date.fromisoformat(a.start) if a.start else d["date"].min()
    end = dt.date.fromisoformat(a.end) if a.end else d["date"].max()
    p = d.filter((pl.col("date") >= start) & (pl.col("date") <= end))

    sel, unk, fig = measure(p, "vix_prev", "close_above_open")
    _, _, alt1 = measure(p, "vix_close", "close_above_open")
    _, _, alt2 = measure(p, "vix_prev", "close_at_or_above_prev_close")
    _, _, alt3 = measure(p, "vix_close", "close_at_or_above_prev_close")

    print(json.dumps({
        "what": "SPY sessions where the previous session's VIX close is above 25 and the open is more than 1% below the previous close: share that closed above the open, and the mean and median open-to-close % change.",
        "period": [str(p["date"].min()), str(p["date"].max())],
        "sessions_in_period": int(p.height),
        "sessions_meeting_conditions": fig["sessions selected"],
        "figures": fig,
        "alternatives": {
            "VIX close on the day itself instead of the previous day": {"figures": alt1},
            "bounce = close at or above the previous close (previous day's VIX)": {"figures": alt2},
            "VIX close on the day itself, bounce = close at or above the previous close": {"figures": alt3},
        },
        "conventions": [
            "open = first one-minute bar's open on a whole minute session (2016 on), else the daily record's open; close = daily record's close",
            "gap = (open / previous session's close - 1) * 100 < -1, compared after rounding to 6 decimals; VIX > 25 likewise",
            "VIX = CBOE daily close on the date of SPY's previous session; a missing VIX row leaves the session not evaluable (" + str(unk) + " such sessions in the period)",
            "bounce = close strictly above open (if_asked); prices rounded to 4 decimals on load",
            "the period's first session uses the previous stored session for its previous close",
        ],
    }))


if __name__ == "__main__":
    main()
