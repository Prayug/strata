"""QQQ: first-30-minute range divided by the full-session range, mean over the trailing three years."""
import argparse, datetime as dt, json
import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "QQQ"
DEFAULT_START = "2023-12-05"  # trailing three years before 2026-12-05, the date of the question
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



def ratios(dates, D, M):
    hi = dict(zip(D["date"].to_list(), D["close"].to_list()))
    first = M.filter(pl.col("mm") < 600).group_by("d").agg(h=pl.col("high").max(), l=pl.col("low").min())
    full = M.group_by("d").agg(h=pl.col("high").max(), l=pl.col("low").min())
    first = {r[0]: (r[1], r[2]) for r in first.iter_rows()}
    full = {r[0]: (r[1], r[2]) for r in full.iter_rows()}
    out, nov = [], 0
    for d in dates:
        if d not in full or d not in first:
            nov += 1
            continue
        c = hi[d]
        H, L = max(full[d][0], c), min(full[d][1], c)
        h, l = first[d]
        R = H - L
        if np.round(R, 6) == 0:
            nov += 1
            continue
        out.append((d, h - l, R, (h - l) / R))
    return out, nov


def summary(rows):
    r = np.array([x[3] for x in rows])
    a = np.array([x[1] for x in rows])
    b = np.array([x[2] for x in rows])
    if not len(r):
        return {"n": 0, "mean_ratio": None, "median_ratio": None, "ratio_of_mean_ranges": None}
    return {"n": int(len(r)), "mean_ratio": float(r.mean()), "median_ratio": float(np.median(r)),
            "mean_ratio_pct": float(r.mean() * 100), "median_ratio_pct": float(np.median(r) * 100),
            "ratio_of_mean_ranges": float(a.mean() / b.mean())}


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
    M = M.filter(pl.col("d").is_in(dates)) if M is not None else None
    rows, nov = ratios(dates, D, M) if M is not None else ([], len(dates))
    f = summary(rows)
    f["sessions_no_value"] = nov
    alt = {}
    if not a.start and not a.end:
        cal = [d for d in D["date"].to_list() if dt.date(2024, 1, 1) <= d <= dt.date(2026, 12, 31)]
        M2 = minutes(SYM, range(2024, 2027))
        M2 = M2.filter(pl.col("d").is_in(cal))
        r2, n2 = ratios(cal, D, M2)
        alt["calendar years 2024 to 2026 (sessions to the end of the stored history)"] = {"figures": dict(summary(r2), sessions_in_period=len(cal), sessions_no_value=n2)}
    alt["ratio of the average ranges (mean first-30-minute range / mean full-session range)"] = {"figures": {"ratio_of_mean_ranges": f.get("ratio_of_mean_ranges")}}
    alt["median of the daily ratios"] = {"figures": {"median_ratio": f.get("median_ratio")}}
    out = {
        "what": "QQQ: per session, (highest high - lowest low of the 09:30-09:59 one-minute bars) / (session high - session low), averaged (mean, also median) over the sessions of the trailing three years",
        "period": [str(dates[0]), str(dates[-1])] if dates else [None, None],
        "sessions_in_period": len(dates),
        "sessions_meeting_conditions": f["n"],
        "figures": f,
        "alternatives": alt,
        "conventions": [
            "trailing three years taken as sessions from 2023-12-05 (three years before 2026-12-05) to the last stored session",
            "first 30 minutes = bars starting 09:30 to 09:59 (window 09:30 to 10:00), highest high minus lowest low",
            "full-day range = session high minus low on a whole minute session: highest/lowest bar high/low together with the daily close",
            "only whole minute sessions; prices rounded to 4 decimals; early-close sessions included (window ends 13:00)",
            "ratio has no value when the full range is 0",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
