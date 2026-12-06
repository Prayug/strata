"""SPY daily: next-day close-to-close return (percent) after three or more consecutive lower closes, versus all days."""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

PATH = "/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet"


def stats(v):
    v = np.asarray(v, dtype=float)
    n = len(v)
    if n == 0:
        return {"n": 0, "mean percent": None, "median percent": None, "percent positive": None}
    r = np.round(v, 6)
    return {
        "n": n,
        "mean percent": float(np.mean(v)),
        "median percent": float(np.median(v)),
        "percent positive": 100.0 * int((r > 0).sum()) / n,
        "positive count": int((r > 0).sum()),
        "zero count": int((r == 0).sum()),
        "std percent": float(np.std(v, ddof=1)) if n > 1 else None,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default=None)
    ap.add_argument("--end", default=None)
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else dt.date(1, 1, 1)
    end = dt.date.fromisoformat(a.end) if a.end else dt.date(9999, 12, 31)

    d = pl.read_parquet(PATH).filter(pl.col("close").is_not_null()).sort("date")
    dates = d["date"].to_list()
    c = np.round(d["close"].to_numpy(), 4)
    N = len(c)
    down = np.zeros(N, dtype=bool)
    down[1:] = np.round(c[1:], 6) < np.round(c[:-1], 6)
    streak = np.zeros(N, dtype=int)
    for i in range(N):
        streak[i] = streak[i - 1] + 1 if (down[i] and i > 0) else 0
    nxt = np.full(N, np.nan)
    nxt[:-1] = (c[1:] / c[:-1] - 1) * 100

    idx = [i for i in range(N) if start <= dates[i] <= end]
    sel = [i for i in idx if streak[i] >= 3]
    sel_v = [nxt[i] for i in sel if not np.isnan(nxt[i])]
    first = [i for i in idx if streak[i] == 3]
    first_v = [nxt[i] for i in first if not np.isnan(nxt[i])]
    base_v = [nxt[i] for i in idx if not np.isnan(nxt[i])]

    sf = stats(sel_v)
    bf = stats(base_v)
    figures = {f"after 3+ lower closes: {k}": v for k, v in sf.items()}
    figures.update({f"all days: {k}": v for k, v in bf.items()})
    figures["after 3+ lower closes: no value (no next session)"] = len(sel) - len(sel_v)
    ff = stats(first_v)
    alt = {f"after 3+ lower closes: {k}": v for k, v in ff.items()}
    alt.update({f"all days: {k}": v for k, v in bf.items()})

    out = {
        "what": "SPY daily: for each session that ends a run of 3 or more consecutive lower closes, the next session's "
                "close-to-close return in percent (mean, median, % positive, n); the same over every session of the "
                "period as the control.",
        "period": [dates[idx[0]].isoformat(), dates[idx[-1]].isoformat()] if idx else [None, None],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": len(sel),
        "figures": figures,
        "alternatives": {
            "each streak counted once, on the day it reaches exactly three lower closes": {
                "sessions_meeting_conditions": len(first), "figures": alt},
        },
        "conventions": [
            "closes rounded to 4 decimals; a lower close is close < previous close compared at 6 decimals (an equal close breaks the streak)",
            "the streak may count closes before the period's first session; the return is from the signal session's close to the next session's close (which may lie after the period)",
            "control: every session of the period with a next session, its next-day return",
            "% positive: return > 0 after rounding to 6 decimals; zero returns are not positive",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
