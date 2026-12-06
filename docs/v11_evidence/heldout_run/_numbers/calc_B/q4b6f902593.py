"""Reference: QQQ, over the whole history: is the share of up days after four (or more) consecutive lower closes
different from the share of up days on all days by more than chance would explain?

Conditional share: sessions completing 4+ lower closes (studied session = the 4th or later red day), outcome = next
session's close above that close. Baseline: the same outcome over every session of the period with a next session.
Tests: exact two-sided binomial test of k out of n against the baseline share (method of small p-values), and a
two-proportion z-test of the signal sessions against all other sessions."""
import argparse
import datetime as dt
import json
import math

import numpy as np
import polars as pl

N = 4
SYM = "QQQ"
DAILY = f"/Users/prayugsigdel/Coding/strata/data/market/datasets/yahoo/{SYM}/underlying/trade/1d/v1/data/daily.parquet"


def binom_two_sided(k, n, p):
    if n == 0:
        return None
    logs = [math.lgamma(n + 1) - math.lgamma(j + 1) - math.lgamma(n - j + 1) + j * math.log(p) + (n - j) * math.log1p(-p) for j in range(n + 1)]
    pk = logs[k]
    tot = sum(math.exp(l) for l in logs if l <= pk + 1e-7 * abs(pk) + 1e-12)
    return min(1.0, tot)


def norm_two_sided(z):
    return math.erfc(abs(z) / math.sqrt(2))


def analyse(c, dates, sig, out, lo, hi, T):
    idx = [i for i, d in enumerate(dates) if lo <= d <= hi]
    sel = [i for i in idx if sig[i]]
    k = sum(1 for i in sel if out[i] is True)
    n = sum(1 for i in sel if out[i] is not None)
    bk = sum(1 for i in idx if out[i] is True)
    bn = sum(1 for i in idx if out[i] is not None)
    rest_k, rest_n = bk - k, bn - n
    f = {
        "signal sessions": len(sel),
        "n (next day known)": n,
        "k (next day up)": k,
        "percent next day up": round(100 * k / n, 4) if n else None,
        "baseline n (all sessions with a next day)": bn,
        "baseline k": bk,
        "baseline percent up": round(100 * bk / bn, 4) if bn else None,
    }
    if n and bn:
        p0 = bk / bn
        f["difference, percentage points"] = round(100 * (k / n - p0), 4)
        f["binomial test p-value (two-sided, vs baseline share)"] = round(binom_two_sided(k, n, p0), 6)
        se = math.sqrt(p0 * (1 - p0) / n)
        z1 = (k / n - p0) / se
        f["z vs baseline (normal approximation)"] = round(z1, 4)
        f["p-value, normal approximation vs baseline"] = round(norm_two_sided(z1), 6)
        lo95 = k / n - 1.96 * math.sqrt((k / n) * (1 - k / n) / n)
        hi95 = k / n + 1.96 * math.sqrt((k / n) * (1 - k / n) / n)
        f["95% interval of the conditional share, lower, percent (Wald)"] = round(100 * lo95, 2)
        f["95% interval of the conditional share, upper, percent (Wald)"] = round(100 * hi95, 2)
        if rest_n:
            pp = bk / bn
            se2 = math.sqrt(pp * (1 - pp) * (1 / n + 1 / rest_n))
            z2 = (k / n - rest_k / rest_n) / se2
            f["other sessions percent up"] = round(100 * rest_k / rest_n, 4)
            f["two-proportion z (signal vs other sessions)"] = round(z2, 4)
            f["two-proportion p-value"] = round(norm_two_sided(z2), 6)
        f["significant at 5%"] = 1 if f["binomial test p-value (two-sided, vs baseline share)"] < 0.05 else 0
    return idx, sel, f


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start")
    ap.add_argument("--end")
    a = ap.parse_args()
    D = pl.read_parquet(DAILY).drop_nulls(["close"]).sort("date")
    dates = D["date"].to_list()
    c = np.round(np.round(D["close"].to_numpy().astype(float), 4), 6)
    lo = dt.date.fromisoformat(a.start) if a.start else dates[0]
    hi = dt.date.fromisoformat(a.end) if a.end else dates[-1]
    T = len(dates)
    red = [bool(i >= 1 and c[i] < c[i - 1]) for i in range(T)]
    sig = [bool(i >= N and all(red[i - j] for j in range(N))) for i in range(T)]
    out = [bool(c[i + 1] > c[i]) if i + 1 < T else None for i in range(T)]
    idx, sel, f = analyse(c, dates, sig, out, lo, hi, T)
    if not idx:
        raise SystemExit("no session in the period")
    lo22 = max(lo, dt.date(2022, 1, 1))
    _, sel22, f22 = analyse(c, dates, sig, out, lo22, hi, T)
    res = {
        "what": f"{SYM}: share of next-day up closes after 4+ consecutive lower closes vs the share of up days on all sessions, with an exact binomial test and a two-proportion z-test",
        "period": [dates[idx[0]].isoformat(), dates[idx[-1]].isoformat()],
        "sessions_in_period": len(idx),
        "sessions_meeting_conditions": len(sel),
        "figures": f,
        "alternatives": {"the check on the 2022-onward cases only": {"figures": f22}},
        "conventions": [
            "daily record close rounded to 4 decimals (numpy.round), compared after rounding to 6",
            "red = close strictly below the previous close; up = next close strictly above; unchanged counts as not up",
            "4 red days = the last four closes each lower (4 or more in a row), as in the earlier turns",
            "baseline = the next-day-up share over every session of the period with a next session (all days)",
            "main test: exact two-sided binomial (sum of outcomes no more likely than the one observed) against the baseline share taken as known",
            "consecutive signal sessions inside one long run overlap, so the cases are not fully independent; the test ignores that",
        ],
    }
    print(json.dumps(res))


if __name__ == "__main__":
    main()
