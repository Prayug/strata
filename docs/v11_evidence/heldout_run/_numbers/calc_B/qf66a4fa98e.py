"""Reference: SPY weeks closing 3% or more below the prior week's close; the following week's close-to-close outcome,
for 1993-2009 and 2010 on."""
import argparse
import datetime as dt
import json

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
SYM = "SPY"
GROUPS = [("1993-2009", dt.date(1993, 1, 1), dt.date(2009, 12, 31)), ("2010-present", dt.date(2010, 1, 1), None)]


def r4(x):
    return None if x is None else float(np.round(x, 4))


def r6(x):
    return float(np.round(x, 6))


def summarize(pairs):
    """pairs: list of (date, next-period change %)."""
    vals = np.array([v for _, v in pairs])
    n = len(vals)
    up = int(sum(1 for v in vals if r6(v) > 0))
    return {
        "events": n,
        "next_up_count": up,
        "next_up_percent": 100 * up / n if n else None,
        "next_mean_change_pct": float(vals.mean()) if n else None,
        "next_median_change_pct": float(np.median(vals)) if n else None,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start) if a.start else None
    end = dt.date.fromisoformat(a.end) if a.end else None

    d = pl.read_parquet(f"{DATA}/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet").filter(pl.col("close").is_not_null()).sort("date")
    D = [(r["date"], r4(r["close"])) for r in d.iter_rows(named=True)]
    last_date = D[-1][0]
    in_period = [x for x in D if (start is None or x[0] >= start) and (end is None or x[0] <= end)]

    # calendar weeks Monday..Sunday: last session and its close; a week counts only once it has ended in the history
    weeks = {}
    for day, c in D:
        mon = day - dt.timedelta(days=day.weekday())
        weeks[mon] = (day, c)  # sorted input: the last one wins

    def wclose(mon, friday_ends=False):
        w = weeks.get(mon)
        if w is None:
            return None
        if not (last_date > mon + dt.timedelta(days=6)) and not (friday_ends and w[0].weekday() == 4):
            return None
        return w

    cand = [mon for mon, (day, _) in sorted(weeks.items())
            if (start is None or day >= start) and (end is None or day <= end)]
    events = []  # (last session date of the rough week, next week change %)
    no_value = 0
    rough = 0
    for mon in cand:
        cur, prev = wclose(mon), wclose(mon - dt.timedelta(days=7))
        if cur is None or prev is None:
            no_value += 1
            continue
        if r6((cur[1] / prev[1] - 1) * 100) <= -3:
            rough += 1
            nxt = wclose(mon + dt.timedelta(days=7))
            if nxt is None:
                continue
            events.append((cur[0], (nxt[1] / cur[1] - 1) * 100))

    figs = {"rough_weeks_all": rough, "rough_weeks_with_next_week": len(events)}
    for name, gs, ge in GROUPS:
        s = summarize([e for e in events if e[0] >= gs and (ge is None or e[0] <= ge)])
        for k, v in s.items():
            figs[f"{name} {k}"] = v
    for k, v in summarize(events).items():
        figs[f"all {k}"] = v

    # convention check: the last stored week ends on a Friday but has no later session, so period_close leaves it out
    ev_fri = []
    for mon in cand:
        cur, prev = wclose(mon, True), wclose(mon - dt.timedelta(days=7), True)
        if cur is None or prev is None:
            continue
        if r6((cur[1] / prev[1] - 1) * 100) <= -3:
            nxt = wclose(mon + dt.timedelta(days=7), True)
            if nxt is not None:
                ev_fri.append((cur[0], (nxt[1] / cur[1] - 1) * 100))
    alt_fri = {}
    for name, gs, ge in GROUPS:
        for k, v in summarize([e for e in ev_fri if e[0] >= gs and (ge is None or e[0] <= ge)]).items():
            alt_fri[f"{name} {k}"] = v

    # also_fine: any five-trading-day decline of 3% or more, then the next five trading days (overlapping windows)
    idx = [i for i, x in enumerate(D) if (start is None or x[0] >= start) and (end is None or x[0] <= end)]
    ev5 = []
    for i in idx:
        if i < 5 or i + 5 >= len(D):
            continue
        if r6((D[i][1] / D[i - 5][1] - 1) * 100) <= -3:
            ev5.append((D[i][0], (D[i + 5][1] / D[i][1] - 1) * 100))
    alt = {}
    for name, gs, ge in GROUPS:
        for k, v in summarize([e for e in ev5 if e[0] >= gs and (ge is None or e[0] <= ge)]).items():
            alt[f"{name} {k}"] = v

    print(json.dumps({
        "what": "SPY calendar weeks (Mon-Sun) whose last close is 3% or more below the previous week's last close: share of following weeks that closed higher (last close to last close) and their mean % change, for weeks ending 1993-2009 and 2010 on.",
        "period": [in_period[0][0].isoformat(), in_period[-1][0].isoformat()] if in_period else [None, None],
        "sessions_in_period": len(in_period),
        "weeks_in_period": len(cand),
        "weeks_without_value": no_value,
        "sessions_meeting_conditions": len(events),
        "figures": figs,
        "alternatives": {"a week whose last session is a Friday counted as ended even with no later session (takes in the last stored week)": {"figures": alt_fri},
                         "any five-trading-day decline of 3% or more, next five trading days (every session, overlapping windows)": {"figures": alt}},
        "rough_weeks": [[e[0].isoformat(), e[1]] for e in events],
        "conventions": [
            "a week is the calendar week Monday to Sunday; its close is the daily close of its last session (Thursday when Friday is a holiday)",
            "a week counts only when the history holds a session after its Sunday (the week has ended); the last stored week is therefore left out",
            "rough: (week close / previous calendar week's close - 1) * 100 <= -3, compared on 6 decimals",
            "next week up: next week's close strictly above the rough week's close; mean is the arithmetic mean of the % changes",
            "groups by the date of the rough week's last session: 1993-01-01..2009-12-31 and 2010-01-01 on; --start/--end select weeks by their last session",
        ],
    }))


if __name__ == "__main__":
    main()
