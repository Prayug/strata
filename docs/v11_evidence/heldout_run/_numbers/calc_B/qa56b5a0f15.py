"""Reference: SPY Fridays that closed 2% or more below the previous session's close; how often the next trading
session closed below that Friday's close. Daily record, default period 2020 to the present; with exact binomial tests against 50% and the base rates."""
import argparse
import datetime as dt
import json
import math

import numpy as np
import polars as pl

DAILY = "/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet"
THRESHOLD = 2.0          # Friday's loss, percent, at least this
DEFAULT_START = "2020-01-01"  # the period the author gives: 2020 to the present
LIST_ROWS = False
SIGNIFICANCE = True


def binom_two_sided(k, n, p):
    if n == 0:
        return None
    pmf = [math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(n + 1)]
    pk = pmf[k]
    return float(sum(x for x in pmf if x <= pk * (1 + 1e-7)))


def freq(sel):
    k = int(sel.filter(pl.col("down") == True).height)  # noqa: E712
    n = int(sel.filter(pl.col("down").is_not_null()).height)
    return k, n, (100.0 * k / n if n else None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    start = a.start or DEFAULT_START
    d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    for c in ("open", "high", "low", "close"):
        d = d.with_columns(pl.Series(c, np.round(d[c].to_numpy(), 4)))
    d = d.with_columns(
        prev_close=pl.col("close").shift(1),
        next_close=pl.col("close").shift(-1),
        next_open=pl.col("open").shift(-1),
        next_date=pl.col("date").shift(-1),
    )
    d = d.with_columns(
        chg=(pl.col("close") / pl.col("prev_close") - 1) * 100,
        next_chg=(pl.col("next_close") / pl.col("close") - 1) * 100,
        next_open_chg=(pl.col("next_open") / pl.col("close") - 1) * 100,
    )
    d = d.with_columns(
        cond=(pl.col("date").dt.weekday() == 5) & (pl.col("chg").round(6) <= -THRESHOLD),
        down=pl.col("next_close").round(6) < pl.col("close").round(6),
        open_down=pl.col("next_open").round(6) < pl.col("close").round(6),
        is_friday=pl.col("date").dt.weekday() == 5,
        next_is_monday=(pl.col("next_date") - pl.col("date")) == pl.duration(days=3),
    )
    p = d
    if start:
        p = p.filter(pl.col("date") >= dt.date.fromisoformat(start))
    if a.end:
        p = p.filter(pl.col("date") <= dt.date.fromisoformat(a.end))
    sel = p.filter(pl.col("cond") == True)  # noqa: E712
    not_eval = int(p.filter(pl.col("cond").is_null()).height)
    k, n, pct = freq(sel)
    unknown_outcome = int(sel.filter(pl.col("down").is_null()).height)
    evaluable = p.filter(pl.col("cond").is_not_null())
    bk, bn, bpct = freq(evaluable)
    fk, fn, fpct = freq(evaluable.filter(pl.col("is_friday")))
    nc = sel.filter(pl.col("next_chg").is_not_null())["next_chg"].to_numpy()
    figures = {
        "fridays_down_at_least_threshold": int(sel.height),
        "next_session_closed_below_friday_close": k,
        "fridays_with_known_next_session": n,
        "percent_next_session_lower": pct,
        "next_session_closed_at_or_above": n - k,
        "mean_next_session_change_pct": float(nc.mean()) if len(nc) else None,
        "median_next_session_change_pct": float(np.median(nc)) if len(nc) else None,
        "baseline_all_sessions_next_lower_k": bk,
        "baseline_all_sessions_next_lower_n": bn,
        "baseline_all_sessions_next_lower_pct": bpct,
        "all_fridays_next_lower_k": fk,
        "all_fridays_next_lower_n": fn,
        "all_fridays_next_lower_pct": fpct,
    }
    if SIGNIFICANCE:
        figures["binomial_two_sided_p_vs_50pct"] = binom_two_sided(k, n, 0.5)
        figures["binomial_two_sided_p_vs_all_fridays_rate"] = binom_two_sided(k, n, fk / fn) if fn else None
        figures["binomial_two_sided_p_vs_all_sessions_rate"] = binom_two_sided(k, n, bk / bn) if bn else None
        if n:
            ph = k / n
            se = math.sqrt(ph * (1 - ph) / n)
            figures["approx_95pct_interval_low_pct"] = 100 * (ph - 1.96 * se)
            figures["approx_95pct_interval_high_pct"] = 100 * (ph + 1.96 * se)
    ok, on, opct = freq(sel.with_columns(down=pl.col("open_down")))
    mon = sel.filter(pl.col("next_is_monday"))
    mk, mn, mpct = freq(mon)
    alternatives = {
        "next session opened below Friday's close": {"figures": {"k": ok, "n": on, "percent": opct}},
        "leaving out Fridays whose next session is not the Monday (Monday holiday)": {"figures": {"k": mk, "n": mn, "percent": mpct}},
    }
    out = {
        "what": f"SPY sessions dated Friday whose close was {THRESHOLD:g}% or more below the previous session's close; "
                "how often the next trading session closed below that Friday's close",
        "period": [str(p["date"].min()), str(p["date"].max())] if p.height else [None, None],
        "sessions_in_period": int(p.height),
        "sessions_meeting_conditions": int(sel.height),
        "figures": figures,
        "alternatives": alternatives,
        "conventions": [
            "daily record, prices rounded to 4 decimals on load, comparisons on values rounded to 6 decimals",
            f"Friday's change = (close / previous session's close - 1) * 100 <= -{THRESHOLD:g}",
            "next trading session = next row of the daily record (Tuesday after a Monday holiday); it may lie after the period's end",
            "outcome: next session close strictly below Friday's close; a Friday with no next session stored is counted apart",
            f"not evaluable sessions in period (no previous close): {not_eval}; Fridays with unknown outcome: {unknown_outcome}",
            "baseline: next-session-lower rate over every evaluable session of the period, as the tool's frequency baseline",
        ],
    }
    if LIST_ROWS:
        rows = sel.sort("date", descending=True)
        out["rows"] = [
            {"date": str(r["date"]), "friday_change_pct": r["chg"], "next_date": str(r["next_date"]) if r["next_date"] else None,
             "next_session_change_pct": r["next_chg"], "next_closed_lower": r["down"]}
            for r in rows.iter_rows(named=True)
        ]
    print(json.dumps(out))


if __name__ == "__main__":
    main()
