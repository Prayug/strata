"""QQQ: after three consecutive lower closes, how often the next session closes above the previous close."""
import argparse
import json

import numpy as np
import polars as pl

DAILY = "/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/QQQ/underlying/trade/1d/v1/data/daily.parquet"
RUN = 3


def load():
    d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    dates = [x.isoformat() for x in d["date"].to_list()]
    close = np.round(d["close"].to_numpy().astype(np.float64), 4)
    opn = d["open"].to_numpy().astype(np.float64)
    opn = np.round(opn, 4)
    return dates, close, opn


def cmp_sign(a, b):
    """1 if a > b, -1 if a < b, 0 if equal, None if either missing (compared at 6 decimals)."""
    if a is None or b is None or np.isnan(a) or np.isnan(b):
        return None
    a, b = np.round(a, 6), np.round(b, 6)
    return 1 if a > b else (-1 if a < b else 0)


def study(dates, close, opn, start, end, run, mode):
    """mode: 'cc' = close vs previous close; 'co' = close vs same session's open."""
    n_s = len(dates)
    sign = []
    for i in range(n_s):
        if mode == "cc":
            sign.append(cmp_sign(close[i], close[i - 1]) if i > 0 else None)
        else:
            sign.append(cmp_sign(close[i], opn[i]))
    # streak of red sessions ending at i (stops at false or unknown)
    streak = [0] * n_s
    for i in range(n_s):
        if sign[i] == -1:
            streak[i] = (streak[i - 1] if i > 0 else 0) + 1
    in_period = [i for i in range(n_s) if (start is None or dates[i] >= start) and (end is None or dates[i] <= end)]
    res = {}
    for label, test in (("at_least", lambda s: s >= run), ("exactly", lambda s: s == run)):
        sel = [i for i in in_period if test(streak[i])]
        k = n = unk = flat = red = 0
        hits = []
        for i in sel:
            o = sign[i + 1] if i + 1 < n_s else None
            if o is None:
                unk += 1
                continue
            n += 1
            if o == 1:
                k += 1
                hits.append(dates[i])
            elif o == 0:
                flat += 1
            else:
                red += 1
        # baseline: every session of the period whose next session's outcome is known
        bk = bn = 0
        for i in in_period:
            o = sign[i + 1] if i + 1 < n_s else None
            if o is None:
                continue
            bn += 1
            bk += o == 1
        res[label] = {
            "selected": len(sel), "next_green": k, "next_red": red, "next_flat": flat, "n": n,
            "unknown_next": unk, "percent_green": (100.0 * k / n) if n else None,
            "baseline_green": int(bk), "baseline_n": bn,
            "baseline_percent_green": (100.0 * bk / bn) if bn else None,
        }
    return in_period, res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    dates, close, opn = load()
    in_period, cc = study(dates, close, opn, a.start, a.end, RUN, "cc")
    _, co = study(dates, close, opn, a.start, a.end, RUN, "co")
    _, cc4 = study(dates, close, opn, a.start, a.end, 4, "cc")
    m = cc["at_least"]
    figures = {
        "signal sessions (3+ lower closes in a row)": m["selected"],
        "next session closed higher (green)": m["next_green"],
        "next session closed lower (red)": m["next_red"],
        "next session unchanged": m["next_flat"],
        "signals with a known next session (n)": m["n"],
        "percent next session green": m["percent_green"],
        "baseline: percent of all sessions green": m["baseline_percent_green"],
        "baseline green sessions": m["baseline_green"],
        "baseline n": m["baseline_n"],
    }
    def fig(r):
        return {"signal sessions": r["selected"], "next green": r["next_green"], "next red": r["next_red"],
                "next flat": r["next_flat"], "n": r["n"], "percent next green": r["percent_green"]}
    out = {
        "what": "QQQ: sessions that complete a run of at least 3 consecutive closes below the previous close; share of the "
                "following sessions that close above their previous close.",
        "period": [dates[in_period[0]], dates[in_period[-1]]] if in_period else [None, None],
        "sessions_in_period": len(in_period),
        "sessions_meeting_conditions": m["selected"],
        "figures": figures,
        "alternatives": {
            "exactly 3 lower closes in a row (the run ends at 3: the session before the run was not red)": {"figures": fig(cc["exactly"])},
            "red/green = close vs the same session's open, 3+ in a row": {"figures": fig(co["at_least"])},
            "red/green = close vs the same session's open, exactly 3": {"figures": fig(co["exactly"])},
            "for comparison: 4+ lower closes in a row": {"figures": fig(cc4["at_least"])},
        },
        "conventions": [
            "daily record closes rounded to 4 decimals, compared at 6 decimals",
            "red = close < previous session's close, green = close > previous close; an unchanged close is neither (counts in n, not in k)",
            "the run is counted on the whole daily record (overlapping: a 5-day run gives signals on its 3rd, 4th and 5th day)",
            "the session in the period is the signal session (third red day); its next session may lie after the period end",
            "a signal whose next session is not stored is left out (unknown)",
            "first session of the record has no previous close, so it is never red",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
