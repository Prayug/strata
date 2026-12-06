"""Reference: SPY, every session on which the VIX closes above 30: change from SPY's close to its close 10 sessions later
(percent): share higher, mean, worst."""
import argparse
import datetime as dt
import glob
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "SPY"


def r6(x):
    return np.round(x, 6)


def stats(v):
    v = np.array(v, dtype=float)
    n = len(v)
    if n == 0:
        return {"n": 0}
    rv = r6(v)
    k = int((rv > 0).sum())
    return {"n": n, "higher_count": k, "higher_percent": 100.0 * k / n, "mean_percent": float(v.mean()),
            "median_percent": float(np.median(v)), "worst_percent": float(v.min()), "best_percent": float(v.max())}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    d = pl.read_parquet(f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet").filter(pl.col("close").is_not_null()).sort("date")
    vf = glob.glob(f"{DATA}/cboe/VIX/underlying/*/1d/v1/data/daily.parquet")[0]
    v = pl.read_parquet(vf, columns=["date", "close"]).filter(pl.col("close").is_not_null())
    vix = {r[0]: float(np.round(r[1], 4)) for r in v.iter_rows()}
    dates = d["date"].to_list()
    close = np.round(d["close"].to_numpy().astype(float), 4)
    N = len(dates)
    start = dt.date.fromisoformat(a.start) if a.start else None
    end = dt.date.fromisoformat(a.end) if a.end else None
    idx = [i for i in range(N) if (start is None or dates[i] >= start) and (end is None or dates[i] <= end)]

    def cond(i):
        x = vix.get(dates[i])
        return None if x is None else bool(r6(x) > r6(30.0))

    sel = [i for i in idx if cond(i) is True]
    no_vix = sum(1 for i in idx if cond(i) is None)
    rets = [(close[i + 10] / close[i] - 1) * 100 for i in sel if i + 10 < N]
    worst_i = min((i for i in sel if i + 10 < N), key=lambda i: close[i + 10] / close[i], default=None)
    first = [i for i in sel if not (i - 1 >= 0 and cond(i - 1) is True)]
    rets_first = [(close[i + 10] / close[i] - 1) * 100 for i in first if i + 10 < N]

    f = stats(rets)
    f["no_value_too_recent"] = len(sel) - len(rets)
    out = {
        "what": "SPY sessions on which the VIX closed above 30: percent change from SPY's close to its close 10 sessions later; share higher, mean, worst.",
        "period": [str(dates[idx[0]]), str(dates[idx[-1]])] if idx else [None, None],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": len(sel),
        "figures": f,
        "alternatives": {
            "first day of each run of VIX closes above 30 only": {"figures": dict(stats(rets_first), runs=len(first))},
        },
        "conventions": [
            "SPY daily closes and VIX closes (cboe index file) rounded to 4 decimals, compared at 6 decimals",
            "VIX matched to SPY session by date; %d sessions of the period have no VIX row (condition unknown, left out)" % no_vix,
            "VIX close strictly above 30",
            "change = (close 10 sessions later / close - 1) * 100; 'higher' means strictly above 0; sessions without 10 later sessions left out",
            "worst case date: %s" % (str(dates[worst_i]) if worst_i is not None else None),
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
