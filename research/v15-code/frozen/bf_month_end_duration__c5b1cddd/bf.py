"""Shared code of the desk "bond-flow". Calendar windows only: no price decides anything. Row t of every return vector is earned from the close of the previous row to the close of row t."""
import numpy as np, polars as pl, v15kit as K
from pathlib import Path
HERE = Path("@V15_WORK@/work/bond-flow"); TEAM = "bond-flow"
D1 = np.timedelta64(1, "D"); AUD = {"passed": True, "note": "calendar only, no price input"}
UNSCHEDULED = {"bond": ("2012-10-30",), "nyse": ("2012-10-29", "2012-10-30")}   # closures decided after the entry would have been made: they stay in the calendar as sessions without a price
COST = {"UST2": 1.5, "UST5": 1.5, "UST10": 1.5, "USTL": 1.5, "IEF": 1.5, "TLT": 1.5, "SPY": 0.5}; BORROW = 30 / 252   # bp a side; bp a day for a short


def bonds():
    P = K.load_bonds(); P["USTL.xs"] = np.where(np.isfinite(P["UST20.xs"]), P["UST20.xs"], P["UST30.xs"]); P["USTL.cc"] = np.where(np.isfinite(P["UST20.cc"]), P["UST20.cc"], P["UST30.cc"])   # 20-year; the 30-year for 1987-01 to 1993-10, when no 20-year yield exists
    return P


def holiday(d):
    """True for a weekday on which the bond market has a fixed holiday (only used to decide whether the last month in the data is complete)."""
    y, m, day = int(str(d)[:4]), int(str(d)[5:7]), int(str(d)[8:10]); return (m, day) in ((12, 25), (12, 26)) and (day == 25 or (np.datetime64(d, "D").astype(int) + 3) % 7 == 0)


def month_ends(dates, kind="bond"):
    """cal (sessions as scheduled), index in cal of the last session of every COMPLETE month."""
    cal = np.unique(np.concatenate([dates, np.array([x for x in UNSCHEDULED[kind] if dates[0] <= np.datetime64(x) <= dates[-1]], "datetime64[D]")])); m = cal.astype("datetime64[M]"); T = np.flatnonzero(np.r_[m[1:] != m[:-1], True])
    rest = np.arange(cal[-1] + D1, (m[-1] + np.timedelta64(1, "M")).astype("datetime64[D]")); left = [x for x in rest if (x.astype(int) + 3) % 7 < 5 and not holiday(x)]
    return cal, (T[:-1] if left else T)


def hold(dates, cal, first, last):
    """Rows of `dates` whose return lies between the closes of cal[first-1] and cal[last]."""
    pos = np.searchsorted(cal, dates); p = np.zeros(dates.size, bool)
    for a, b in zip(first, last): p |= (pos >= a) & (pos <= b)
    return p


def costs(p, c):
    """c bp a side: the entry is charged to the first held row of a run, the exit to the last."""
    q = np.r_[0.0, p, 0.0]; into = np.abs(np.where(q[1:-1] != q[:-2], q[1:-1], 0)); out = np.abs(np.where(q[1:-1] != q[2:], q[1:-1], 0)); return c * (into + out) + BORROW * (p < 0)


def control(p, group):
    """Weights of the matched control: the same instrument on the OTHER rows of the same month or quarter, with the same number of position-days, spread evenly. No cost is charged to it."""
    w = np.zeros(p.size)
    for g in np.unique(group):
        k = group == g; o = k & (p == 0)
        if o.any(): w[o] = p[k].sum() / o.sum()
    return w


def vectors(dates, xs, p, group, cost, bench=None):
    """All in bp of capital per day; xs is the instrument's excess return over bills as a fraction."""
    x = xs * 1e4; g = p * x; b = control(p, group) * x if bench is None else bench; c = costs(p, 1.0); short = BORROW * (p < 0); c1 = c - short; return {"gross": g, "net": g - cost * c1 - short, "net2x": g - 2 * cost * c1 - short, "net4x": g - 4 * cost * c1 - short, "bench": b, "traded": p != 0}


def runs(p): q = np.r_[0.0, p]; return int(((q[1:] != q[:-1]) & (p != 0)).sum())


def show(row, per=1.0):
    m = row["metrics"]; n = max(1, m["bets"] or 1); f = m["days_total"] / n; y = m["by_year"]; pos = sum(v[1] > 0 for v in y.values()); posx = sum(v[2] > 0 for v in y.values())
    print(f"{row['kind'][:4]} {row['spec']}\n   {row['id']} bets {n} days {m['days_total']} | per bet: gross {m['gross']*f:+.2f} net {m['per_day']*f:+.2f} (se {m['net']['se']*f:.2f}, p {m['net']['p']:.4f}) x2 {m['x2']*f:+.2f} x4 {m['x4']*f:+.2f} | control {m['bench']*f:+.2f} excess {m['excess']*f:+.2f} (se {m['exc']['se']*f:.2f}, p {m['exc']['p']:.4f}) | Sharpe {m['path']['sharpe']:.2f} maxDD {m['path']['maxdd']:.0f} | years net>0 {pos}/{len(y)}, excess>0 {posx}/{len(y)}")
