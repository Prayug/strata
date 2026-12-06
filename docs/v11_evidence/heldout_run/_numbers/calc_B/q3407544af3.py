"""Reference: SPY days with a close more than 2% below the previous close, since 2000: total and per year."""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

DAILY = "/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    dates = d["date"].to_list()
    c = np.round(d["close"].to_numpy().astype(float), 4)
    n = len(c)
    chg = np.full(n, np.nan)
    chg[1:] = (c[1:] / c[:-1] - 1.0) * 100.0

    start = dt.date.fromisoformat(a.start) if a.start else dt.date(2000, 1, 1)
    end = dt.date.fromisoformat(a.end) if a.end else None
    idx = [i for i in range(n) if dates[i] >= start and (end is None or dates[i] <= end)]
    evaluable = [i for i in idx if not np.isnan(chg[i])]
    hits = [i for i in evaluable if np.round(chg[i], 6) < -2.0]
    per_year = {}
    for i in idx:
        per_year.setdefault(str(dates[i].year), 0)
    for i in hits:
        per_year[str(dates[i].year)] += 1
    ranked = sorted(per_year.items(), key=lambda kv: (-kv[1], kv[0]))
    top = ranked[0][1] if ranked else 0
    figures = {"days_down_more_than_2pct": len(hits),
               "percent_of_sessions": 100.0 * len(hits) / len(evaluable) if evaluable else None}
    figures.update({f"count_{y}": k for y, k in sorted(per_year.items())})
    out = {
        "what": "SPY: number of sessions whose close is more than 2% below the previous session's close (close-to-close change < -2%), in total and per calendar year.",
        "period": [str(dates[idx[0]]), str(dates[idx[-1]])] if idx else [None, None],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": len(hits),
        "figures": figures,
        "years_ranked": [[y, k] for y, k in ranked],
        "years_with_most": [y for y, k in ranked if k == top and top > 0],
        "alternatives": {},
        "conventions": [
            "daily record closes rounded to 4 decimals; change = (close / previous close - 1) * 100, compared with -2 at 6 decimals, strictly below",
            "the first session of the period uses the previous stored close (1999-12-31 for the default period)",
            "default period: 2000-01-01 to the last stored session",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
