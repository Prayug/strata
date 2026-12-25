"""Second, separate implementation of family bf_month_end_duration (written from the rule in words and the raw tables only).

Rule: buy the ten-year at the close of the third session before the month's last session, sell at the close of the last session. Every month, no price input.
Bond: par bond rebuilt every day from the H.15 ten-year yield. Buy at yesterday's close a new ten-year with coupon = yesterday's par yield (price 100); today it is n calendar days
older and worth its dirty price at today's yield (street convention, semi-annual). That one number holds coupon carry and repricing. Financing: H.15 three-month bill yield of
the evening before, simple interest over the same n days.
Sessions: the bond market's SCHEDULED sessions (weekdays less the holidays known in advance, built by rule below), because the entry has to be known on the day. Marks: days with an
H.15 ten-year yield. A month is used only when its last scheduled session is inside the table and entry and exit both have a yield; otherwise it is skipped and listed.
(First reading, kept in first_reading_bf_month_end_duration.py: sessions = days that turned out to have a yield. That is hindsight in one month, October 2012, hurricane Sandy.)
Cost: 1.5 bp of notional at each fill, booked on the day of the fill (entry close, exit close).
Control: the same excess return on every other session of the month, weight 3 / (number of other sessions), no cost.
All returns in basis points of notional."""
import os, datetime as dt
import numpy as np, polars as pl

SPEC = {"rule": "month_end_long", "instrument": "UST10", "enter": 3, "exit": 0, "months": "all"}
COST_SIDE = 1.5
EXT_FALLBACK = "@V15_WORK@/ext"

def ext_dir(root):
    for p in (os.path.join(root, "ext"), os.path.join(os.path.dirname(os.path.abspath(root)), "ext"), EXT_FALLBACK):
        if os.path.isdir(p): return p
    raise FileNotFoundError("outside tables not found")

def load_yields(root, splits):
    parts = [pl.read_parquet(f"{ext_dir(root)}/part1/clean/{s}/fed_h15_treasury_cmt.parquet", columns=["date", "y10", "m3"]) for s in splits]
    t = pl.concat(parts).unique("date").sort("date")
    n_missing = t.filter(pl.col("y10").is_null()).height
    t = t.filter(pl.col("y10").is_not_null())
    first = t.filter(pl.col("m3").is_not_null())["date"].min()                 # bills start in September 1981
    t = t.filter(pl.col("date") >= first).with_columns(pl.col("m3").forward_fill())    # one bill yield is missing in 1981: the last published one finances the day
    return t["date"].to_numpy().astype("datetime64[D]"), t["y10"].to_numpy(), t["m3"].to_numpy(), n_missing

def dirty_price(coupon, y, days, years=10):
    """Price with accrued interest, per 100, of a bond issued `days` ago at par with `years` to run then. coupon and y in percent a year, semi-annual."""
    c, h, k = coupon / 2.0, y / 200.0, np.arange(1, 2 * years + 1)
    grid = (1.0 + h)[:, None] ** (-k[None, :])
    clean_at_issue_date = c * grid.sum(1) + 100.0 * grid[:, -1]
    return clean_at_issue_date * (1.0 + h) ** (days / 182.625)

def easter(y):
    a, b, c = y % 19, y // 100, y % 100; d, e = b // 4, b % 4; g = (8 * b + 13) // 25; h = (19 * a + b - d - g + 15) % 30
    j, k = c // 4, c % 4; m = (a + 11 * h) // 319; r = (2 * e + 2 * j - k - h + m + 32) % 7; n = (h - m + r + 90) // 25
    return dt.date(y, n, (h - m + r + n + 19) % 32)

def holidays(y):
    """US bond-market holidays known in advance. A Sunday holiday moves to Monday; a Saturday one to Friday, except New Year and Veterans Day (the bond market stays open)."""
    def nth(month, wd, k):                                                      # k-th weekday wd of the month, k = -1: the last
        first = dt.date(y, month, 1); x = first + dt.timedelta((wd - first.weekday()) % 7 + 7 * (k - 1 if k > 0 else 4))
        return x if x.month == month else x - dt.timedelta(7)
    def moved(x, saturday=True): return x + dt.timedelta(1) if x.weekday() == 6 else x - dt.timedelta(1) if x.weekday() == 5 and saturday else x
    out = [moved(dt.date(y, 1, 1), False), nth(2, 0, 3), easter(y) - dt.timedelta(2), nth(5, 0, -1), moved(dt.date(y, 7, 4)), nth(9, 0, 1), nth(10, 0, 2), moved(dt.date(y, 11, 11), False),
           nth(11, 3, 4), moved(dt.date(y, 12, 25))]
    if y >= 1986: out.append(nth(1, 0, 3))                                     # Martin Luther King
    if y >= 2022: out.append(moved(dt.date(y, 6, 19)))                         # Juneteenth
    return out

def scheduled_sessions(first_year, last_year):
    x = np.arange(np.datetime64(f"{first_year}-01-01"), np.datetime64(f"{last_year + 1}-01-01"))
    return x[np.is_busday(x, holidays=np.array([h for y in range(first_year, last_year + 1) for h in holidays(y)], dtype="datetime64[D]"))]

def run(root, ext_splits=("dev",)):
    d, y10, m3, n_missing = load_yields(root, ext_splits)
    n = (d[1:] - d[:-1]).astype(int)
    bond = np.full(d.size, np.nan); bill = np.full(d.size, np.nan)
    bond[1:] = (dirty_price(y10[:-1], y10[1:], n) / 100.0 - 1.0) * 1e4
    bill[1:] = m3[:-1] / 100.0 * n / 365.0 * 1e4
    ex = bond - bill
    month = d.astype("datetime64[M]")
    net, bench, held = np.zeros(d.size), np.zeros(d.size), np.zeros(d.size, bool)
    trades, skipped = [], []
    year = d.astype("datetime64[Y]").astype(int) + 1970; sched = scheduled_sessions(int(year[0]), int(year[-1]))
    for m in np.unique(month):
        idx = np.flatnonzero(month == m)                                       # this month's days with a yield
        cal = sched[sched.astype("datetime64[M]") == m]
        din, dout = cal[-1 - SPEC["enter"]], cal[-1 - SPEC["exit"]]
        if dout > d[-1] or din < d[0]: skipped.append((str(m), "month cut by the table")); continue
        i, j = np.searchsorted(d, din), np.searchsorted(d, dout)
        if i >= d.size or j >= d.size or d[i] != din or d[j] != dout or np.isnan(ex[i + 1:j + 1]).any():
            skipped.append((str(m), "no yield at entry or exit")); continue
        hold = np.arange(i + 1, j + 1); other = np.setdiff1d(idx, hold)
        net[hold] += ex[hold]; net[i] -= COST_SIDE; net[j] -= COST_SIDE; held[hold] = True
        bench[other] += np.nan_to_num(ex[other]) * hold.size / other.size      # as many position-days as the rule really had (only the table's first day has no return)
        trades.append({"month": str(m), "entry": str(d[i]), "exit": str(d[j]), "y_in": float(y10[i]), "y_out": float(y10[j]), "sessions": int(hold.size), "days": int((d[j] - d[i]).astype(int)),
                       "gross": float(ex[hold].sum()), "bond": float(bond[hold].sum()), "bill": float(bill[hold].sum()), "cost": 2 * COST_SIDE, "net": float(ex[hold].sum() - 2 * COST_SIDE),
                       "bench": float(bench[other].sum())})
    return {"dates": d, "net": net, "bench": bench, "traded": held, "trades": trades, "skipped": skipped, "ex_bond": ex, "bond": bond, "bill": bill, "yield_rows_missing": n_missing}
