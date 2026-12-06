"""Reference: SPY gap-down (open <= -0.75% vs previous close) days since 2016-01-01, grouped by the previous session's
VIX close: per group n and the share that trade back at or above the previous close during the same session."""
import argparse
import datetime as dt
import json
from pathlib import Path

import numpy as np
import polars as pl

DATA = Path("/Users/prayugsigdel/Coding/strata/data/market/datasets")
SYMBOL = "SPY"
DEFAULT_START = "2016-01-01"
GAP = -0.75

# NYSE early closes (13:00 New York) 2016-2026; the session closes at minute 780 on these dates, else 960.
EARLY = {dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03",
    "2019-11-29", "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03",
    "2023-11-24", "2024-07-03", "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24",
    "2026-11-27", "2026-12-24"]}


def r4(c):
    return pl.col(c).round(4)


def load_daily(sym):
    d = pl.read_parquet(DATA / "yahoo" / sym / "underlying/trade/1d/v1/data/daily.parquet")
    d = d.with_columns([pl.Series(c, np.round(d[c].to_numpy().astype(float), 4)) for c in ("open", "high", "low", "close")])
    d = d.filter(pl.col("close").is_not_null() & pl.col("close").is_not_nan()).sort("date")
    return d.with_columns(pl.col("close").shift(1).alias("prev_close"), pl.col("date").shift(1).alias("prev_date"))


def load_minutes(sym):
    folder = DATA / "alpaca" / sym / "underlying/trade/1m/v1/data"
    files = sorted(folder.glob("*.parquet"))
    m = pl.concat([pl.read_parquet(f) for f in files])
    m = m.drop_nulls(["open", "high", "low", "close"])
    m = m.with_columns([pl.Series(c, np.round(m[c].to_numpy().astype(float), 4)) for c in ("open", "high", "low", "close")])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(ny.dt.date().alias("d"),
                       (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
    m = m.with_columns(pl.col("d").is_in(list(EARLY)).alias("early"))
    m = m.with_columns(pl.when(pl.col("early")).then(780).otherwise(960).cast(pl.Int32).alias("C"))
    m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort("ts")
    return m


def session_table(sym, start, end):
    d = load_daily(sym)
    m = load_minutes(sym)
    agg = m.group_by("d").agg(pl.col("m").first().alias("fm"), pl.col("m").last().alias("lm"),
                              pl.col("open").first().alias("m_open"), pl.col("C").first().alias("C"))
    agg = agg.with_columns(((pl.col("fm") <= 585) & (pl.col("lm") + 1 >= pl.col("C") - 15)).alias("whole"))
    t = d.join(agg.rename({"d": "date"}), on="date", how="left").with_columns(pl.col("whole").fill_null(False))
    t = t.with_columns(pl.when(pl.col("C").is_null())
                       .then(pl.when(pl.col("date").is_in(list(EARLY))).then(780).otherwise(960))
                       .otherwise(pl.col("C")).alias("C"))
    t = t.with_columns(pl.when(pl.col("whole")).then(pl.col("m_open")).otherwise(pl.col("open")).alias("s_open"))
    if start:
        t = t.filter(pl.col("date") >= dt.date.fromisoformat(start))
    if end:
        t = t.filter(pl.col("date") <= dt.date.fromisoformat(end))
    # gap condition: (open / prev_close - 1) * 100 <= -0.75, compared after rounding to 6 decimals
    t = t.with_columns(((pl.col("s_open") / pl.col("prev_close") - 1) * 100).alias("gap_pct"))
    t = t.with_columns((pl.col("gap_pct").round(6) <= GAP).alias("gap_cond"))
    # first minute at which an observation's high >= prev_close (bars 09:30..close, plus the close at C-1)
    whole_dates = t.filter(pl.col("whole") & pl.col("gap_cond").fill_null(False)).select("date", "prev_close", "close", "C")
    bars = m.join(whole_dates.rename({"date": "d", "C": "C2"}), on="d", how="inner")
    first_bar = bars.filter(pl.col("high").round(6) >= pl.col("prev_close").round(6)).group_by("d").agg(pl.col("m").min().alias("fb"))
    t = t.join(first_bar.rename({"d": "date"}), on="date", how="left")
    t = t.with_columns(
        pl.when(~pl.col("whole")).then(None)
        .when(pl.col("fb").is_not_null()).then(pl.col("fb"))
        .when(pl.col("close").round(6) >= pl.col("prev_close").round(6)).then(pl.col("C") - 1)
        .otherwise(None).alias("fill_minute"))
    t = t.with_columns(
        pl.when(pl.col("prev_close").is_null()).then(None)
        .when(pl.col("whole")).then(pl.col("fill_minute").is_not_null())
        .otherwise(pl.col("high").round(6) >= pl.col("prev_close").round(6)).alias("filled"))
    return t


def clock(x):
    if x is None:
        return None
    sec = int(round(x * 60))
    return f"{sec // 3600:02d}:{(sec % 3600) // 60:02d}" + (f":{sec % 60:02d}" if sec % 60 else "")


def gap_fill_figures(t):
    sel = t.filter(pl.col("gap_cond") == True)  # noqa: E712
    known = sel.filter(pl.col("filled").is_not_null())
    k = int(known["filled"].sum())
    n = known.height
    times = sel.filter(pl.col("filled") == True)["fill_minute"].drop_nulls().to_numpy()  # noqa: E712
    med = float(np.median(times)) if len(times) else None
    return sel, {
        "gap_days": sel.height,
        "filled_days": k,
        "days_with_outcome": n,
        "fill_percent": 100.0 * k / n if n else None,
        "fill_times_n": int(len(times)),
        "filled_without_minute_bars": int(sel.filter((pl.col("filled") == True) & pl.col("fill_minute").is_null()).height),  # noqa: E712
        "median_fill_minute_of_day": med,
        "median_fill_clock_NY": clock(med),
        "median_fill_minutes_after_open": (med - 570) if med is not None else None,
    }


def with_prev_vix(t):
    vx = pl.read_parquet(DATA / "cboe" / "VIX" / "underlying/index/1d/v1/data/daily.parquet")
    vx = vx.select("date", pl.Series("prev_vix", np.round(vx["close"].to_numpy().astype(float), 4)))
    vx = vx.filter(pl.col("prev_vix").is_not_null() & pl.col("prev_vix").is_not_nan()).unique("date", keep="first")
    return t.join(vx.rename({"date": "prev_date"}), on="prev_date", how="left")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default=None)
    ap.add_argument("--end", default=None)
    a = ap.parse_args()
    start = a.start or DEFAULT_START
    t = with_prev_vix(session_table(SYMBOL, start, a.end))
    sel = t.filter(pl.col("gap_cond") == True)  # noqa: E712
    v = pl.col("prev_vix").round(6)
    groups = {
        "VIX below 18": sel.filter(v < 18),
        "VIX 18 to 25 (inclusive)": sel.filter((v >= 18) & (v <= 25)),
        "VIX above 25": sel.filter(v > 25),
    }
    figures = {}
    for name, g in groups.items():
        known = g.filter(pl.col("filled").is_not_null())
        k, n = int(known["filled"].sum()), known.height
        figures[f"{name} days"] = n
        figures[f"{name} filled"] = k
        figures[f"{name} fill_percent"] = 100.0 * k / n if n else None
    figures["gap days with no previous-day VIX value"] = sel.filter(pl.col("prev_vix").is_null()).height
    # also-the-tool's bucket convention (25 itself in the top group), for reference only
    alt = {}
    for name, g in {"VIX below 18": sel.filter(v < 18), "VIX 18 to <25": sel.filter((v >= 18) & (v < 25)),
                    "VIX 25 or more": sel.filter(v >= 25)}.items():
        k, n = int(g["filled"].sum()), g.height
        alt[f"{name} days"] = n
        alt[f"{name} fill_percent"] = 100.0 * k / n if n else None
    out = {
        "what": "SPY sessions whose open is at least 0.75% below the previous close, grouped by the previous session's VIX close (<18, 18-25 inclusive, >25): per group the number of days and the share that trade at or above the previous close during the same regular session",
        "period": [str(t["date"].min()), str(t["date"].max())],
        "sessions_in_period": t.height,
        "sessions_meeting_conditions": sel.height,
        "figures": figures,
        "alternatives": {"tool split_by bucket edges [18, 25] (25 exactly goes to the top group)": {"figures": alt}},
        "conventions": [
            "VIX: CBOE daily close (rounded to 4 decimals) on the date of SPY's previous session; author's groups: below 18, 18 up to and including 25, above 25 (differs from the tool's bucket convention only for a VIX of exactly 25)",
            "prices rounded to 4 decimals on load; comparisons on values rounded to 6 decimals",
            "open = first one-minute bar's open on a whole minute session, else the daily open; previous close = daily close of the previous session",
            "gap: (open / previous close - 1) * 100 <= -0.75",
            "fill: some one-minute bar 09:30..close has high >= previous close, or the session's close >= previous close (counted at the last minute); on a session without whole minute bars the daily high is compared",
            "fill time = start minute (New York) of the first bar reaching the previous close; median over filled days with minute bars (numpy median; a .5 is shown as 30 seconds)",
            "early closes at 13:00 from the NYSE calendar; whole minute session: first bar <= 09:45 and last bar ends >= close - 15 min",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
