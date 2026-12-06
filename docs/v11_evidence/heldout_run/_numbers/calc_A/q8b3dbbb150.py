"""SPY: absolute % change from the price at 15:00 ET to the 16:00 close; mean and median, sessions from 2016."""
import argparse, datetime as dt, json
import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "SPY"
DEFAULT_START = "2016-01-01"
# NYSE early closes (13:00) in the minute-bar years; checked against the bars (these sessions end at 12:59)
EARLY = {dt.date.fromisoformat(s) for s in [
    "2016-11-25", "2017-07-03", "2017-11-24", "2018-07-03", "2018-11-23", "2018-12-24", "2019-07-03", "2019-11-29",
    "2019-12-24", "2020-11-27", "2020-12-24", "2021-11-26", "2022-11-25", "2023-07-03", "2023-11-24", "2024-07-03",
    "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24", "2026-11-27", "2026-12-24"]}


def daily(sym):
    d = pl.read_parquet(f"{DATA}/yahoo/{sym}/underlying/trade/1d/v1/data/daily.parquet")
    d = d.filter(pl.col("close").is_not_null()).sort("date")
    return d.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")])


def minutes(sym, years):
    fr = []
    for y in years:
        try:
            fr.append(pl.read_parquet(f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data/{y}.parquet"))
        except FileNotFoundError:
            pass
    if not fr:
        return None
    m = pl.concat(fr).drop_nulls(["open", "high", "low", "close"])
    m = m.with_columns(t=pl.col("ts").dt.convert_time_zone("America/New_York"))
    m = m.with_columns(d=pl.col("t").dt.date(), mm=pl.col("t").dt.hour().cast(pl.Int32) * 60 + pl.col("t").dt.minute().cast(pl.Int32))
    m = m.with_columns(C=pl.when(pl.col("d").is_in(list(EARLY))).then(780).otherwise(960))
    m = m.filter((pl.col("mm") >= 570) & (pl.col("mm") < pl.col("C")))
    m = m.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")])
    whole = m.group_by("d").agg(f=pl.col("mm").min(), l=pl.col("mm").max(), C=pl.col("C").first())
    whole = whole.filter((pl.col("f") <= 585) & (pl.col("l") + 1 >= pl.col("C") - 15))
    return m.filter(pl.col("d").is_in(whole["d"].implode())).sort("ts")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start or DEFAULT_START)
    end = dt.date.fromisoformat(a.end) if a.end else None
    D = daily(SYM)
    P = D.filter(pl.col("date") >= start)
    if end:
        P = P.filter(pl.col("date") <= end)
    dates = P["date"].to_list()
    M = minutes(SYM, range(dates[0].year, dates[-1].year + 1)) if dates else None
    closes = dict(zip(P["date"].to_list(), P["close"].to_list()))
    vals, rng, no_value = [], [], 0
    if M is not None:
        M = M.filter(pl.col("d").is_in(dates))
        # price at 15:00 = close of the last bar with m < 900; window 15:00..close observations
        p15 = M.filter(pl.col("mm") < 900).group_by("d").agg(p=pl.col("close").last(), C=pl.col("C").first())
        hr = M.filter(pl.col("mm") >= 900).group_by("d").agg(h=pl.col("high").max(), l=pl.col("low").min())
        p15 = dict((r[0], (r[1], r[2])) for r in p15.iter_rows())
        hr = dict((r[0], (r[1], r[2])) for r in hr.iter_rows())
    else:
        p15, hr = {}, {}
    for d in dates:
        x = p15.get(d)
        if x is None or x[1] != 960 or x[0] == 0:  # 15:00 is outside an early-close session
            no_value += 1
            continue
        p, c = x[0], closes[d]
        vals.append(abs((c / p - 1) * 100))
        h, l = hr.get(d, (c, c))
        h, l = max(h, c), min(l, c)
        rng.append((h - l) / p * 100)
    v = np.array(vals)
    r = np.array(rng)
    out = {
        "what": "SPY regular sessions: |close (16:00) / price at 15:00 ET (close of the 14:59 bar) - 1| * 100; mean and median over sessions with whole minute bars",
        "period": [str(dates[0]), str(dates[-1])] if dates else [None, None],
        "sessions_in_period": len(dates),
        "sessions_meeting_conditions": len(vals),
        "figures": {"n": len(vals), "mean_abs_pct": float(v.mean()) if len(v) else None,
                    "median_abs_pct": float(np.median(v)) if len(v) else None,
                    "sessions_no_value": no_value},
        "alternatives": {"high-low range of 15:00-16:00 as % of the 15:00 price": {"figures": {
            "n": len(r), "mean_range_pct": float(r.mean()) if len(r) else None,
            "median_range_pct": float(np.median(r)) if len(r) else None}}},
        "conventions": [
            "price at 15:00 = close of the last one-minute bar starting before 15:00 (the 14:59 bar)",
            "16:00 close = daily record close (Yahoo), prices rounded to 4 decimals",
            "only whole minute sessions (first bar by 09:45, last bar within 15 minutes of the close); before 2016 no minute bars",
            "early-close days (13:00) have no 15:00 price and are counted as no value",
            "hour range includes the daily close as the last observation",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
