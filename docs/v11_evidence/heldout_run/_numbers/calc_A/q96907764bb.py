"""Reference: SPY daily, every session as a starting point: how often the close 21 sessions later is more than 3%
above the starting close."""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "SPY"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    d = pl.read_parquet(f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet").filter(pl.col("close").is_not_null()).sort("date")
    dates = d["date"].to_list()
    close = np.round(d["close"].to_numpy().astype(float), 4)
    start = dt.date.fromisoformat(a.start) if a.start else None
    end = dt.date.fromisoformat(a.end) if a.end else None
    idx = [i for i, x in enumerate(dates) if (start is None or x >= start) and (end is None or x <= end)]

    def freq(h):
        k = n = unk = 0
        for i in idx:
            j = i + h
            if j >= len(dates):
                unk += 1
                continue
            chg = (close[j] / close[i] - 1) * 100
            n += 1
            if np.round(chg, 6) > np.round(3.0, 6):
                k += 1
        return k, n, unk

    k, n, unk = freq(21)
    figs = {"count_more_than_3pct_higher": k, "starting_days_evaluable": n, "percent": round(100 * k / n, 6) if n else None,
            "starting_days_without_21_later": unk, "one_in_every": round(n / k, 4) if k else None}
    alts = {}
    for h, nm in ((5, "one week (5 sessions)"), (10, "two weeks (10 sessions)"), (21, "one month (21 sessions)")):
        kk, nn, uu = freq(h)
        alts[f"Standard horizon: {nm}"] = {"figures": {"count": kk, "n": nn, "percent": round(100 * kk / nn, 6) if nn else None}}
    out = {
        "what": "SPY: share of starting sessions whose close 21 sessions later is more than 3% above the starting session's close (close to close, percent change > 3).",
        "period": [str(dates[idx[0]]) if idx else None, str(dates[idx[-1]]) if idx else None],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": n,
        "figures": figs,
        "alternatives": alts,
        "conventions": [
            "horizon 21 trading sessions (if_asked); every session of the period is a starting point",
            "the 21-later close may lie after the period's end (values may reach outside the period); starting days with no session 21 later have no value and are left out of n",
            "daily record closes rounded to 4 decimals; change in percent (to/from - 1) * 100 compared > 3 at 6 decimals",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
