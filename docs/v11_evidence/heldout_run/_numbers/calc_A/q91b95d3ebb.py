"""Reference: IWM gap downs of more than 1% (open vs previous close); how often the previous close is reached the same session."""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "IWM"
# NYSE early closes (13:00) in the span of the stored one-minute bars (checked against the bars: last bar 12:59).
EARLY = {dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03", "2019-11-29",
    "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03",
    "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24"]}


def r4(s: pl.Series) -> pl.Series:
    return pl.Series(s.name, np.round(s.to_numpy().astype(float), 4))


def load_daily(sym):
    d = pl.read_parquet(f"{DATA}/yahoo/{sym}/underlying/trade/1d/v1/data/daily.parquet")
    d = d.filter(pl.col("close").is_not_null()).sort("date")
    return d.with_columns([r4(d[c]) for c in ("open", "high", "low", "close")])


def load_minutes(sym):
    m = pl.read_parquet(f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data/*.parquet")
    m = m.drop_nulls(["open", "high", "low", "close"])
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    m = m.with_columns(ny.dt.date().alias("d"),
                       (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).alias("m"))
    m = m.with_columns(pl.when(pl.col("d").is_in(list(EARLY))).then(780).otherwise(960).alias("C"))
    m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort("ts")
    m = m.with_columns([r4(m[c]) for c in ("open", "high", "low", "close")])
    g = m.group_by("d").agg(pl.col("m").min().alias("first"), pl.col("m").max().alias("last"), pl.col("C").first())
    whole = set(g.filter((pl.col("first") <= 585) & (pl.col("last") + 1 >= pl.col("C") - 15))["d"].to_list())
    return m, whole


def tally(rows):
    n = len(rows)
    k = sum(1 for r in rows if r)
    return {"gap_down_days": n, "filled": k, "not_filled": n - k, "percent_filled": 100 * k / n if n else None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    D = load_daily(SYM)
    M, whole = load_minutes(SYM)
    mo = {d: (o, h) for d, o, h in M.group_by("d").agg(pl.col("open").first(), pl.col("high").max()).iter_rows()}
    dates = D["date"].to_list()
    O, H, C = D["open"].to_list(), D["high"].to_list(), D["close"].to_list()
    start = dt.date.fromisoformat(a.start) if a.start else dates[0]
    end = dt.date.fromisoformat(a.end) if a.end else dates[-1]
    idx = [i for i, d in enumerate(dates) if start <= d <= end]
    main_rows, since2016, daily_only = [], [], []
    for i in idx:
        if i == 0:
            continue
        pc = C[i - 1]
        L = float(np.round(pc, 4))
        d = dates[i]
        if d in whole:
            op = mo[d][0]
            hi = max(mo[d][1], C[i])  # observations include the session's close
        else:
            op, hi = O[i], H[i]
        if op is not None and np.round((op / pc - 1) * 100, 6) < -1:
            filled = bool(np.round(hi, 6) >= np.round(L, 6))
            main_rows.append(filled)
            if d >= dt.date(2016, 1, 1):
                since2016.append(filled)
        # daily-record-only reading
        if O[i] is not None and np.round((O[i] / pc - 1) * 100, 6) < -1:
            daily_only.append(bool(np.round(H[i], 6) >= np.round(L, 6)))
    f = tally(main_rows)
    out = {
        "what": "IWM: sessions whose open is more than 1% below the previous session's close; how many of them reach the previous close (high >= previous close) at any time in the same regular session; count and percent.",
        "period": [str(dates[idx[0]]), str(dates[idx[-1]])],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": f["gap_down_days"],
        "figures": f,
        "alternatives": {
            "limited to 2016 onward where minute data exists": {"figures": tally(since2016)},
            "daily record only (daily open and daily high on every session)": {"figures": tally(daily_only)},
        },
        "conventions": [
            "open = first one-minute bar's open on a whole minute session (2016 on), else the daily record's open",
            "the session's high = highest one-minute bar high together with the close on a whole minute session, else the daily record's high",
            "previous close = the daily record's close of the previous session",
            "note: the daily record's high sometimes exceeds the one-minute bars' high (e.g. 2021-01-15), so the daily-only reading counts a few more fills",
            "gap: (open / previous close - 1) * 100 < -1, strictly, compared on 6-decimal rounding",
            "filled: touches at_or_above the previous close (high >= level) in the window 09:30 to the close",
            "prices rounded to 4 decimals on load; IWM daily history starts 2000-05-26 (first session has no previous close)",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
