"""Reference: SPY sessions whose close is more than 2% below the previous session's close, total and per calendar year."""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

DAILY = "/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2000-01-01")
    ap.add_argument("--end", default=None)
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start)
    end = dt.date.fromisoformat(a.end) if a.end else None

    d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    dates = d["date"].to_list()
    close = np.round(d["close"].to_numpy().astype(float), 4)

    # previous session's close (reaches outside the period for its first session)
    prev = np.full(len(close), np.nan)
    prev[1:] = close[:-1]
    with np.errstate(invalid="ignore", divide="ignore"):
        chg = (close / prev - 1.0) * 100.0

    in_period = [i for i, x in enumerate(dates) if x >= start and (end is None or x <= end)]
    hits, unknown = [], []
    for i in in_period:
        if np.isnan(chg[i]) or prev[i] == 0:
            unknown.append(i)
        elif np.round(chg[i], 6) < np.round(-2.0, 6):
            hits.append(i)

    years = sorted({dates[i].year for i in in_period})
    per_year = {str(y): 0 for y in years}
    for i in hits:
        per_year[str(dates[i].year)] += 1
    sessions_per_year = {str(y): sum(1 for i in in_period if dates[i].year == y) for y in years}
    ranked = sorted(per_year.items(), key=lambda kv: (-kv[1], kv[0]))
    top = ranked[0][1] if ranked else 0

    figures = {"days down more than 2% (total)": len(hits)}
    figures["percent of evaluable sessions"] = (
        100.0 * len(hits) / (len(in_period) - len(unknown)) if len(in_period) - len(unknown) else None
    )
    for y, c in per_year.items():
        figures[f"days down more than 2% in {y}"] = c
    figures["most in one year (count)"] = top

    out = {
        "what": "Number of SPY sessions whose close is more than 2% below the previous session's close (close to close), in total and per calendar year, ranked by year.",
        "period": [str(dates[in_period[0]]), str(dates[in_period[-1]])] if in_period else [None, None],
        "sessions_in_period": len(in_period),
        "sessions_meeting_conditions": len(hits),
        "figures": figures,
        "alternatives": {},
        "years_ranked": [[y, c] for y, c in ranked],
        "years_with_most": [y for y, c in ranked if c == top and top > 0],
        "sessions_per_year": sessions_per_year,
        "not_evaluable": len(unknown),
        "hit_dates": [str(dates[i]) for i in hits],
        "conventions": [
            "Daily record of SPY (yahoo daily.parquet), closes rounded to 4 decimals on load; close is the daily record's close (not dividend adjusted).",
            "Change = (close / previous session's close - 1) * 100; 'more than 2%' is strict: change < -2, compared after rounding both sides to 6 decimals.",
            "The previous close of the period's first session is taken from the session before the period.",
            "Default period: 2000-01-01 (first session 2000-01-03) to the last stored session.",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
