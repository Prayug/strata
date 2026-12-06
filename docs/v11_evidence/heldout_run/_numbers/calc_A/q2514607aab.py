"""SPY Fridays down THRESHOLD% or more close to close: how often the next trading day closed below Friday's close."""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

DAILY = "/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet"
THRESHOLD = 2.0          # percent decline, inclusive ("X% or more")
DEFAULT_START = "2020-01-01"  # None = whole stored history
DEFAULT_END = None
LIST_ROWS = True


def r6(x):
    return float(np.round(x, 6))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else (dt.date.fromisoformat(DEFAULT_START) if DEFAULT_START else None)
    end = dt.date.fromisoformat(a.end) if a.end else (dt.date.fromisoformat(DEFAULT_END) if DEFAULT_END else None)

    d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    dates = d["date"].to_list()
    close = np.round(d["close"].to_numpy().astype(float), 4)
    opn = d["open"].to_numpy().astype(float)
    opn = np.where(np.isnan(opn), np.nan, np.round(opn, 4))
    N = len(dates)

    def chg(a_, b_):  # percent from a_ to b_
        return (b_ / a_ - 1.0) * 100.0

    idx = [i for i in range(N) if (start is None or dates[i] >= start) and (end is None or dates[i] <= end)]
    fridays = [i for i in idx if dates[i].weekday() == 4]
    selected, not_eval = [], []
    for i in fridays:
        if i == 0:
            not_eval.append(i)
            continue
        c = chg(close[i - 1], close[i])
        if r6(c) <= r6(-THRESHOLD):
            selected.append(i)

    k = n = unknown = 0
    hits, misses, unk = [], [], []
    next_chg, rows = [], []
    k_open = n_open = 0
    k_mon = n_mon = 0
    for i in selected:
        fri_chg = chg(close[i - 1], close[i])
        if i + 1 >= N:
            unknown += 1
            unk.append(str(dates[i]))
            rows.append({"date": str(dates[i]), "friday_change_pct": round(fri_chg, 4), "next_session": None, "next_change_pct": None})
            continue
        nc = chg(close[i], close[i + 1])
        next_chg.append(nc)
        n += 1
        down = r6(close[i + 1]) < r6(close[i])
        if down:
            k += 1
            hits.append(str(dates[i]))
        else:
            misses.append(str(dates[i]))
        rows.append({"date": str(dates[i]), "friday_change_pct": round(fri_chg, 4), "next_session": str(dates[i + 1]),
                     "next_change_pct": round(nc, 4), "next_closed_lower": down})
        if not np.isnan(opn[i + 1]):
            n_open += 1
            if r6(opn[i + 1]) < r6(close[i]):
                k_open += 1
        if dates[i + 1].weekday() == 0:
            n_mon += 1
            if down:
                k_mon += 1

    # baseline: every session of the period with a next session, next close below its close
    bk = bn = 0
    for i in idx:
        if i + 1 < N:
            bn += 1
            if r6(close[i + 1]) < r6(close[i]):
                bk += 1
    # baseline over every Friday of the period
    fk = fn = 0
    for i in fridays:
        if i + 1 < N:
            fn += 1
            if r6(close[i + 1]) < r6(close[i]):
                fk += 1

    pct = lambda a_, b_: (100.0 * a_ / b_) if b_ else None
    figures = {
        "fridays_down_selected": len(selected),
        "next_session_closed_lower_count": k,
        "evaluable_count": n,
        "next_session_closed_lower_percent": pct(k, n),
        "next_session_closed_higher_or_equal_count": n - k,
        "mean_next_session_change_pct": float(np.mean(next_chg)) if next_chg else None,
        "median_next_session_change_pct": float(np.median(next_chg)) if next_chg else None,
        "baseline_all_sessions_next_lower_count": bk,
        "baseline_all_sessions_n": bn,
        "baseline_all_sessions_next_lower_percent": pct(bk, bn),
        "baseline_all_fridays_next_lower_count": fk,
        "baseline_all_fridays_n": fn,
        "baseline_all_fridays_next_lower_percent": pct(fk, fn),
    }
    out = {
        "what": f"SPY daily: Fridays whose close was {THRESHOLD}% or more below the previous session's close; share of them whose next trading day closed below the Friday close.",
        "period": [str(dates[idx[0]]), str(dates[idx[-1]])] if idx else [None, None],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": len(selected),
        "figures": figures,
        "alternatives": {
            "next session OPEN below Friday's close": {"figures": {"count": k_open, "n": n_open, "percent": pct(k_open, n_open)}},
            "only Fridays followed directly by a Monday session (Monday holidays left out)": {"figures": {"count": k_mon, "n": n_mon, "percent": pct(k_mon, n_mon)}},
        },
        "conventions": [
            "prices rounded to 4 decimals on load; comparisons made on values rounded to 6 decimals",
            f"Friday selected when (close/previous close - 1)*100 <= -{THRESHOLD} (inclusive: 'or more')",
            "Friday = calendar weekday Friday of a stored session; next trading day = next stored session (Tuesday after a Monday holiday)",
            "previous close may come from before the period; next session may lie after it",
            "'closed below' is strict: next close < Friday close; an equal close counts as not lower",
            "a selected Friday with no next session stored is counted apart (unknown)",
            "daily record close used as stored (not dividend adjusted)",
        ],
        "unknown_count": unknown,
    }
    if LIST_ROWS:
        out["rows"] = rows
    print(json.dumps(out))


if __name__ == "__main__":
    main()
