import argparse
import datetime as dt
import json
import math

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
DAILY = DATA + "/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet"
MINUTES = DATA + "/alpaca/SPY/underlying/trade/1m/v1/data/*.parquet"
VIX = DATA + "/cboe/VIX/underlying/index/1d/v1/data/daily.parquet"

# NYSE 13:00 early closes from 2016 on (minute bars start in 2016); checked against the minute files.
EARLY = {dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03",
    "2019-11-29", "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03",
    "2023-11-24", "2024-07-03", "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24",
    "2026-11-27", "2026-12-24"]}


def r6(x):
    return None if x is None else float(np.round(x, 6))


def sessions():
    """One row per SPY session: date, open, high, low, close (4-decimal), whole (has whole minute bars)."""
    d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    d = d.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")])
    m = pl.read_parquet(MINUTES).drop_nulls(["open", "high", "low", "close"])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(ny.dt.date().alias("date"),
                       (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
    early = pl.Series("e", sorted(EARLY), dtype=pl.Date)
    m = m.with_columns(pl.when(pl.col("date").is_in(early.to_list())).then(780).otherwise(960).alias("C"))
    m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C")))
    m = m.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")])
    g = (m.sort("ts").group_by("date")
         .agg(pl.col("open").first().alias("m_open"), pl.col("high").max().alias("m_high"),
              pl.col("low").min().alias("m_low"), pl.col("m").min().alias("f"), pl.col("m").max().alias("l"),
              pl.col("C").first().alias("C")))
    g = g.with_columns(((pl.col("f") <= 585) & (pl.col("l") + 1 >= pl.col("C") - 15)).alias("whole"))
    d = d.join(g, on="date", how="left").with_columns(pl.col("whole").fill_null(False))
    d = d.with_columns(
        pl.when(pl.col("whole")).then(pl.col("m_open")).otherwise(pl.col("open")).alias("o"),
        pl.when(pl.col("whole")).then(pl.max_horizontal("m_high", "close")).otherwise(pl.col("high")).alias("h"),
        pl.when(pl.col("whole")).then(pl.min_horizontal("m_low", "close")).otherwise(pl.col("low")).alias("lo"),
        pl.col("close").alias("c"),
    )
    d = d.with_columns(pl.col("lo").shift(1).alias("prev_low"), pl.col("c").shift(1).alias("prev_close"),
                       pl.col("date").shift(1).alias("prev_date"))
    return d.select("date", "o", "h", "lo", "c", "whole", "prev_low", "prev_close", "prev_date")


def vix_close():
    v = pl.read_parquet(VIX).filter(pl.col("close").is_not_null())
    return {r[0]: float(np.round(r[1], 4)) for r in v.select("date", "close").iter_rows()}


def period(d, default_start="2016-01-01", default_end=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    s = dt.date.fromisoformat(a.start or default_start)
    e = a.end or default_end
    e = dt.date.fromisoformat(e) if e else None
    p = d.filter(pl.col("date") >= s)
    if e is not None:
        p = p.filter(pl.col("date") <= e)
    return p


def gap_rows(p):
    """Rows of the period with truth of 'open below previous low' (None = unknown) and outcome close > prev low."""
    out = []
    for r in p.iter_rows(named=True):
        pl_ = r["prev_low"]
        if pl_ is None or r["o"] is None:
            cond = None
        else:
            cond = r6(r["o"]) < r6(pl_)
        out.append(dict(r, cond=cond, above=None if pl_ is None else r6(r["c"]) > r6(pl_)))
    return out


def pct(k, n):
    return None if n == 0 else 100.0 * k / n


CONV = [
    "open = first one-minute bar's open (09:30) on a whole minute session, else the daily record's open",
    "previous day's low = previous session's low: lowest minute-bar low together with the close on a whole minute session, else the daily low",
    "close = the daily record's close; prices rounded to 4 decimals, compared at 6 decimals",
    "VIX the day before = the VIX daily close dated on SPY's previous session; above 25 is strict (> 25); no VIX row -> not evaluable",
    "open below previous low is strict (<); close above previous low is strict (>)",
]


def main():
    d = sessions()
    vix = vix_close()
    p = period(d)
    rows = gap_rows(p)
    allsel = [r for r in rows if r["cond"] is True]
    vsel, unk = [], 0
    for r in allsel:
        v = vix.get(r["prev_date"]) if r["prev_date"] is not None else None
        if v is None:
            unk += 1
        elif r6(v) > 25:
            vsel.append(r)
    k = sum(1 for r in allsel if r["above"])
    vk = sum(1 for r in vsel if r["above"])
    print(json.dumps({
        "what": "SPY sessions opening below the previous session's low: share closing above that low, for all such days and for those with the previous session's VIX close above 25",
        "period": [str(rows[0]["date"]), str(rows[-1]["date"])],
        "sessions_in_period": len(rows),
        "sessions_meeting_conditions": len(allsel),
        "figures": {"no VIX filter: days": len(allsel), "no VIX filter: closed above": k,
                    "no VIX filter: percent": pct(k, len(allsel)),
                    "prior VIX close > 25: days": len(vsel), "prior VIX close > 25: closed above": vk,
                    "prior VIX close > 25: percent": pct(vk, len(vsel)),
                    "prior VIX close > 25: not evaluable (no VIX row)": unk},
        "alternatives": {},
        "conventions": CONV,
    }))


main()
