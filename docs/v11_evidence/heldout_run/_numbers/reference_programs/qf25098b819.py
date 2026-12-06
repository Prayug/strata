"""Reference: IWM, 2016 on. Sessions whose open is at least 0.5% below the previous close: share on which the price
traded back up to the previous close before 12:00 New York time (one-minute bars starting 09:30 to 11:59).

open = first one-minute bar's open on a whole minute session, else the daily record's open (PLAN_CALCULATION 3);
the touch needs minute bars, so a session that is not a whole minute session is not evaluable."""
import argparse
import datetime as dt
import glob
import json

import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "IWM"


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


def load_daily(sym):
    d = pl.read_parquet(f"{DATA}/yahoo/{sym}/underlying/trade/1d/v1/data/daily.parquet")
    d = d.filter(pl.col("close").is_not_null()).sort("date")
    return d.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")])


def minutes(sym):
    files = sorted(glob.glob(f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data/*.parquet"))
    m = pl.concat([pl.read_parquet(f) for f in files])
    m = m.drop_nulls(["open", "high", "low", "close"])
    m = m.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")])
    m = m.with_columns(t=pl.col("ts").dt.convert_time_zone("America/New_York"))
    m = m.with_columns(date=pl.col("t").dt.date(),
                       mm=pl.col("t").dt.hour().cast(pl.Int32) * 60 + pl.col("t").dt.minute().cast(pl.Int32))
    dates = m["date"].unique().to_list()
    cmap = pl.DataFrame({"date": dates, "C": [780 if early_close(x) else 960 for x in dates]}, schema={"date": pl.Date, "C": pl.Int32})
    m = m.join(cmap, on="date").filter((pl.col("mm") >= 570) & (pl.col("mm") < pl.col("C"))).sort("ts")
    g = m.group_by("date").agg(pl.col("mm").first().alias("first_m"), pl.col("mm").last().alias("last_m"),
                               pl.col("open").first().alias("mopen"), pl.col("C").first())
    whole = g.filter((pl.col("first_m") <= 585) & (pl.col("last_m") + 1 >= pl.col("C") - 15)).select("date", "mopen")
    return m.join(whole.select("date"), on="date"), whole


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()

    d = load_daily(SYM)
    m, whole = minutes(SYM)
    d = d.join(whole, on="date", how="left").with_columns(
        o=pl.coalesce(pl.col("mopen"), pl.col("open")),
        prev_close=pl.col("close").shift(1),
        whole=pl.col("mopen").is_not_null())
    d = d.with_columns(gap=pl.when(pl.col("prev_close").is_not_null() & (pl.col("prev_close") != 0))
                       .then((pl.col("o") / pl.col("prev_close") - 1) * 100))

    start = dt.date.fromisoformat(a.start) if a.start else dt.date(2016, 1, 1)
    end = dt.date.fromisoformat(a.end) if a.end else d["date"].max()
    p = d.filter((pl.col("date") >= start) & (pl.col("date") <= end))

    cond = p.filter(pl.col("gap").is_not_null() & (pl.col("gap").round(6) <= -0.5))

    def highest_before(T):
        return (m.filter((pl.col("mm") >= 570) & (pl.col("mm") < T))
                .group_by("date").agg(pl.col("high").max().alias("hh")))

    res = {}
    for label, T in (("before 12:00", 720), ("at or before 12:00", 721)):
        x = cond.join(highest_before(T), on="date", how="left")
        ev = x.filter(pl.col("whole"))
        not_ev = x.height - ev.height
        hit = ev.filter(pl.col("hh").is_not_null() & (pl.col("hh").round(6) >= pl.col("prev_close").round(6)))
        k, n = hit.height, ev.height
        res[label] = ({"days meeting the gap condition (evaluable)": n,
                       "days that touched the previous close": k,
                       "touch %": 100 * k / n if n else None,
                       "gap days without whole minute bars (left out)": not_ev},
                      [str(x) for x in hit["date"].to_list()], [str(x) for x in ev["date"].to_list()])

    fig, hits, evs = res["before 12:00"]
    print(json.dumps({
        "what": "IWM sessions whose open is at least 0.5% below the previous session's close: share on which some one-minute bar from 09:30 up to 12:00 (bars starting 09:30-11:59) had a high at or above the previous close.",
        "period": [str(p["date"].min()), str(p["date"].max())],
        "sessions_in_period": int(p.height),
        "sessions_meeting_conditions": fig["days meeting the gap condition (evaluable)"],
        "figures": fig,
        "alternatives": {"counting touches at or before 12:00 (the 12:00-12:01 bar included)": {"figures": res["at or before 12:00"][0]}},
        "conventions": [
            "open = first one-minute bar's open (09:30 bar) on a whole minute session; previous close = daily record's close of the previous stored session",
            "gap condition (open / previous close - 1) * 100 <= -0.5, compared after rounding to 6 decimals",
            "touch = a bar's high >= previous close (at_or_above), bars with 09:30 <= start < 12:00 New York; the opening bar counts",
            "sessions that are not whole minute sessions have no minute bars: not evaluable, left out (counted apart)",
            "prices rounded to 4 decimals on load; default period from 2016-01-01 to the latest stored session",
        ],
    }))


if __name__ == "__main__":
    main()
