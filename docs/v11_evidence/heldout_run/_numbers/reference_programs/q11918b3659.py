"""Reference program for turn q11918b3659. Run: python q11918b3659.py [--start YYYY-MM-DD] [--end YYYY-MM-DD]"""
import argparse
import datetime as dt
import glob
import json
import math

import numpy as np
import polars as pl

DATA = "/Users/prayugsigdel/Coding/strata/data/market/datasets"
# NYSE early closes (13:00) in the span of the stored one-minute bars; checked against the bars themselves
# (these are exactly the sessions whose regular-session bars stop at 12:59).
EARLY = {dt.date(*x) for x in [
    (2016, 11, 25), (2017, 7, 3), (2017, 11, 24), (2018, 7, 3), (2018, 11, 23), (2018, 12, 24), (2019, 7, 3),
    (2019, 11, 29), (2019, 12, 24), (2020, 11, 27), (2020, 12, 24), (2021, 11, 26), (2022, 11, 25), (2023, 7, 3),
    (2023, 11, 24), (2024, 7, 3), (2024, 11, 29), (2024, 12, 24), (2025, 7, 3), (2025, 11, 28), (2025, 12, 24),
    (2026, 11, 27), (2026, 12, 24)]}


def r4(x):
    return np.round(np.asarray(x, dtype=float), 4)


def r6(x):
    return np.round(np.asarray(x, dtype=float), 6)


def load(sym):
    """Daily record with the session open by the published convention: first bar's open on a whole minute session,
    else the daily open. Close always the daily close. prev_close = close of the previous row of the daily record."""
    d = pl.read_parquet(f"{DATA}/yahoo/{sym}/underlying/trade/1d/v1/data/daily.parquet")
    d = d.filter(pl.col("close").is_not_null()).sort("date")
    files = sorted(glob.glob(f"{DATA}/alpaca/{sym}/underlying/trade/1m/v1/data/*.parquet"))
    mopen = {}
    if files:
        m = pl.concat([pl.read_parquet(f) for f in files])
        m = m.drop_nulls(["open", "high", "low", "close"])
        m = m.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
        m = m.with_columns(pl.col("ny").dt.date().alias("d"),
                           (pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("m"))
        m = m.with_columns(pl.when(pl.col("d").is_in(list(EARLY))).then(780).otherwise(960).alias("C"))
        m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C"))).sort("ts")
        g = m.group_by("d").agg(pl.col("m").first().alias("mn"), pl.col("m").last().alias("mx"),
                                pl.col("open").first().alias("o"), pl.col("C").first().alias("C"))
        g = g.filter((pl.col("mn") <= 585) & (pl.col("mx") + 1 >= pl.col("C") - 15))
        mopen = dict(zip(g["d"].to_list(), r4(g["o"].to_numpy()).tolist()))
    dates = d["date"].to_list()
    dopen = r4(d["open"].fill_null(np.nan).to_numpy())
    close = r4(d["close"].to_numpy())
    whole = np.array([x in mopen for x in dates])
    opn = np.array([mopen[x] if x in mopen else dopen[i] for i, x in enumerate(dates)], dtype=float)
    prev = np.concatenate([[np.nan], close[:-1]])
    return dates, opn, close, prev, whole


def period_mask(dates, start, end):
    return np.array([(start is None or x >= start) and (end is None or x <= end) for x in dates])


def args():
    p = argparse.ArgumentParser()
    p.add_argument("--start")
    p.add_argument("--end")
    a = p.parse_args()
    s = dt.date.fromisoformat(a.start) if a.start else None
    e = dt.date.fromisoformat(a.end) if a.end else None
    return s, e


def gap_study(sym, start, end, threshold_pct=None, minute_only=False):
    """threshold_pct None: gap up = open > previous close. Else open/prev - 1 > threshold (percent change compared at
    6 decimals). Outcome: close > open. Returns dict of figures and the lists."""
    dates, opn, close, prev, whole = load(sym)
    pm = period_mask(dates, start, end)
    if minute_only:
        pm = pm & whole
    idx = np.where(pm)[0]
    known = ~np.isnan(prev) & ~np.isnan(opn)
    with np.errstate(invalid="ignore", divide="ignore"):
        chg = (opn / prev - 1) * 100
    if threshold_pct is None:
        cond = r6(opn) > r6(prev)
    else:
        cond = r6(chg) > r6(threshold_pct)
    up = r6(close) > r6(opn)
    ev = [i for i in idx if known[i]]
    sel = [i for i in ev if cond[i]]
    k = sum(1 for i in sel if up[i])
    n = len(sel)
    bk = sum(1 for i in ev if up[i])
    bn = len(ev)
    alt_level = None
    if threshold_pct is not None:
        lvl = r4(prev * (1 + threshold_pct / 100))
        sel2 = [i for i in ev if r6(opn[i]) > r6(lvl[i])]
        alt_level = (len(sel2), sum(1 for i in sel2 if up[i]), sel2 != sel)
    return {
        "dates": dates, "opn": opn, "close": close, "prev": prev, "chg": chg, "up": up, "whole": whole,
        "idx": idx, "ev": ev, "sel": sel, "k": k, "n": n, "bk": bk, "bn": bn, "alt_level": alt_level,
        "period": [str(dates[idx[0]]) if len(idx) else None, str(dates[idx[-1]]) if len(idx) else None],
        "in_period": int(len(idx)), "not_evaluable": int(len(idx) - len(ev)),
        "with_minute_bars": int(whole[idx].sum()) if len(idx) else 0,
    }


def pct(k, n):
    return round(100.0 * k / n, 4) if n else None


def binom_two_sided(k, n, p):
    """Exact two-sided binomial test p-value (sum of the probabilities of outcomes no more likely than k)."""
    if n == 0:
        return None
    lp = [math.lgamma(n + 1) - math.lgamma(j + 1) - math.lgamma(n - j + 1) + j * math.log(p) + (n - j) * math.log1p(-p)
          for j in range(n + 1)]
    pk = lp[k]
    tol = 1e-7
    return float(min(1.0, sum(math.exp(x) for x in lp if x <= pk + math.log1p(tol))))


def binom_upper(k, n, p):
    lp = [math.lgamma(n + 1) - math.lgamma(j + 1) - math.lgamma(n - j + 1) + j * math.log(p) + (n - j) * math.log1p(-p)
          for j in range(k, n + 1)]
    return float(min(1.0, sum(math.exp(x) for x in lp)))


CONV = [
    "Sessions are the dates of the daily record (Yahoo daily file); rows with a null close dropped.",
    "Prices rounded to 4 decimals on load; comparisons made on values rounded to 6 decimals.",
    "Session open = open of the first regular-session one-minute bar on a whole minute session (2016-01-04 on), else the daily record's open; close = daily record's close.",
    "Previous close = the daily close of the previous session of the daily record (may lie before the period).",
    "Gap up: open strictly above the previous close; 'closes above its open': close strictly above the session open.",
    "Baseline: the same share over every evaluable session of the period (every session with a previous close).",
]

def base_out(r, what, figs, conv_extra=()):
    return {
        "what": what,
        "period": r["period"],
        "sessions_in_period": r["in_period"],
        "sessions_meeting_conditions": r["n"],
        "figures": figs,
        "alternatives": {},
        "conventions": CONV + list(conv_extra) + [
            f"Sessions in period: {r['in_period']}, of which not evaluable (no previous close): {r['not_evaluable']}; with whole one-minute sessions: {r['with_minute_bars']}."],
    }


def freq_figs(r):
    return {
        "gap_up_days": r["n"], "gap_up_days_closing_above_open": r["k"], "percent_closing_above_open": pct(r["k"], r["n"]),
        "gap_up_days_closing_at_or_below_open": r["n"] - r["k"],
        "baseline_all_days": r["bn"], "baseline_days_closing_above_open": r["bk"], "baseline_percent": pct(r["bk"], r["bn"]),
    }


def level_note(r):
    a = r["alt_level"]
    if a is None:
        return []
    if a[2]:
        return [f"Reading 'more than 1%' as open > previous close * 1.01 rounded to 4 decimals instead selects {a[0]} days, {a[1]} closing above the open."]
    return ["Reading 'more than 1%' as open > previous close * 1.01 (rounded to 4 decimals) selects the same days."]

if __name__ == "__main__":
    s, e = args()
    r = gap_study("QQQ", s, e, threshold_pct=1.0)
    figs = freq_figs(r)
    k, n, bk, bn = r["k"], r["n"], r["bk"], r["bn"]
    p0 = bk / bn if bn else None
    if n and p0 is not None and 0 < p0 < 1:
        se = math.sqrt(p0 * (1 - p0) / n)
        figs["difference_percentage_points"] = round(100 * (k / n - p0), 4)
        figs["z_score_vs_baseline_rate"] = round((k / n - p0) / se, 4)
        figs["binomial_p_value_two_sided_vs_baseline_rate"] = binom_two_sided(k, n, p0)
        figs["binomial_p_value_one_sided_higher_vs_baseline_rate"] = binom_upper(k, n, p0)
        figs["normal_p_value_two_sided_vs_baseline_rate"] = math.erfc(abs((k / n - p0) / se) / math.sqrt(2))
    # also: gap days vs the other days (two-proportion z test), and vs a fair coin (50%)
    ok = bk - k
    on = bn - n
    alts = {}
    if n and on:
        p1, p2 = k / n, ok / on
        pp = bk / bn
        se2 = math.sqrt(pp * (1 - pp) * (1 / n + 1 / on))
        z2 = (p1 - p2) / se2 if se2 else None
        alts["Comparing the >1% gap-up days with all the other days (two-proportion z test)"] = {"figures": {
            "other_days": on, "other_days_closing_above_open": ok, "other_days_percent": pct(ok, on),
            "z_score": round(z2, 4) if z2 is not None else None,
            "p_value_two_sided": math.erfc(abs(z2) / math.sqrt(2)) if z2 is not None else None}}
    if n:
        alts["Against a coin flip (50%)"] = {"figures": {"binomial_p_value_two_sided_vs_50pct": binom_two_sided(k, n, 0.5)}}
    out = base_out(r, "QQQ: whether the share of >1% gap-up sessions that close above their open differs from chance: the share, the share on all days (the baseline rate), and an exact binomial test of the gap-up count against the baseline rate.", figs,
                   ["'More than 1%': (open / previous close - 1) * 100 > 1, compared at 6 decimals.",
                    "Test: exact two-sided binomial test of k successes in n gap-up days against the baseline rate of all evaluable days (which include the gap days); normal z-score given too."] + level_note(r))
    out["alternatives"] = alts
    print(json.dumps(out))
