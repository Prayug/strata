"""QQQ, whole history: is the share of up days after four consecutive lower closes different from the share of up days
on all days by more than chance? Exact binomial test against the all-days rate, and a two-proportion z-test."""
import argparse
import json
import math

import numpy as np
import polars as pl

DAILY = "/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/QQQ/underlying/trade/1d/v1/data/daily.parquet"
RUN = 4


def sgn(a, b):
    if np.isnan(a) or np.isnan(b):
        return None
    a, b = np.round(a, 6), np.round(b, 6)
    return 1 if a > b else (-1 if a < b else 0)


def binom_two_sided(k, n, p):
    """Exact two-sided binomial p-value: sum of the probabilities of outcomes no more likely than k."""
    if n == 0:
        return None
    def lp(j):
        return math.lgamma(n + 1) - math.lgamma(j + 1) - math.lgamma(n - j + 1) + j * math.log(p) + (n - j) * math.log(1 - p)
    lk = lp(k)
    tot = 0.0
    for j in range(n + 1):
        lj = lp(j)
        if lj <= lk + 1e-7 * abs(lk):
            tot += math.exp(lj)
    return min(1.0, tot)


def normal_two_sided(z):
    return math.erfc(abs(z) / math.sqrt(2))


def analyse(sign, in_period, n_s, streak):
    sel = [i for i in in_period if streak[i] >= RUN]
    k = n = 0
    for i in sel:
        if i + 1 < n_s and sign[i + 1] is not None:
            n += 1
            k += sign[i + 1] == 1
    bk = bn = 0
    for i in in_period:
        if i + 1 < n_s and sign[i + 1] is not None:
            bn += 1
            bk += sign[i + 1] == 1
    # rest = all evaluable sessions not selected
    rk, rn = bk - k, bn - n
    p0 = bk / bn if bn else None
    f = {
        "signal sessions (4+ lower closes)": len(sel), "next green after signal": int(k), "n after signal": n,
        "percent green after signal": 100.0 * k / n if n else None,
        "all sessions: next green": int(bk), "all sessions: n": bn,
        "percent green all sessions (baseline)": 100.0 * p0 if p0 is not None else None,
        "difference, percentage points": (100.0 * k / n - 100.0 * p0) if n and bn else None,
    }
    if n and p0 is not None and 0 < p0 < 1:
        f["exact binomial p-value vs baseline rate (two-sided)"] = binom_two_sided(int(k), n, p0)
        se = math.sqrt(p0 * (1 - p0) / n)
        f["z vs baseline rate"] = (k / n - p0) / se
        f["normal-approx p-value vs baseline (two-sided)"] = normal_two_sided(f["z vs baseline rate"])
        f["95% CI low, percent green after signal (Wilson)"], f["95% CI high, percent green after signal (Wilson)"] = wilson(k, n)
    if n and rn:
        pp = (k + rk) / (n + rn)
        se2 = math.sqrt(pp * (1 - pp) * (1 / n + 1 / rn))
        z2 = (k / n - rk / rn) / se2 if se2 else None
        f["percent green after non-signal sessions"] = 100.0 * rk / rn
        f["two-proportion z (signal vs other sessions)"] = z2
        f["two-proportion p-value (two-sided)"] = normal_two_sided(z2) if z2 is not None else None
    return sel, f


def wilson(k, n, z=1.959963984540054):
    ph = k / n
    den = 1 + z * z / n
    c = (ph + z * z / (2 * n)) / den
    h = z * math.sqrt(ph * (1 - ph) / n + z * z / (4 * n * n)) / den
    return 100 * (c - h), 100 * (c + h)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    d = pl.read_parquet(DAILY).filter(pl.col("close").is_not_null()).sort("date")
    dates = [x.isoformat() for x in d["date"].to_list()]
    close = np.round(d["close"].to_numpy().astype(np.float64), 4)
    n_s = len(dates)
    sign = [None] + [sgn(close[i], close[i - 1]) for i in range(1, n_s)]
    streak = [0] * n_s
    for i in range(n_s):
        if sign[i] == -1:
            streak[i] = (streak[i - 1] if i > 0 else 0) + 1

    def period(s, e):
        return [i for i in range(n_s) if (s is None or dates[i] >= s) and (e is None or dates[i] <= e)]

    in_period = period(a.start, a.end)
    sel, figs = analyse(sign, in_period, n_s, streak)
    s22 = max(a.start or "2022-01-01", "2022-01-01")
    p22 = period(s22, a.end)
    _, f22 = analyse(sign, p22, n_s, streak)
    out = {
        "what": "QQQ: share of next sessions closing above the previous close after a session completing 4+ consecutive lower "
                "closes, against the same share over all sessions; exact binomial test of the difference.",
        "period": [dates[in_period[0]], dates[in_period[-1]]] if in_period else [None, None],
        "sessions_in_period": len(in_period),
        "sessions_meeting_conditions": len(sel),
        "figures": figs,
        "alternatives": {"same check on the cases from 2022-01-01 only": {"figures": f22}},
        "conventions": [
            "daily record closes rounded to 4 decimals, compared at 6 decimals",
            "red = close < previous close; green = close > previous close; unchanged counts in n, not as green",
            "4+ in a row, overlapping (a 5-day run gives two signals); the signals are not independent",
            "baseline: every session of the period whose next session is stored (the tool's baseline), signal sessions included",
            "p-value: exact two-sided binomial (outcomes no more likely than the observed), against the baseline rate taken as known",
        ],
    }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
