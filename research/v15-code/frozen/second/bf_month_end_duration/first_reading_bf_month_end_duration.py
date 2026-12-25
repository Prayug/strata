"""Second, separate implementation of family bf_month_end_duration (written from the rule in words and the raw tables only).

Rule: buy the ten-year at the close of the third session before the month's last session, sell at the close of the last session. Every month, no price input.
Bond: par bond rebuilt every day from the H.15 ten-year yield. Buy at yesterday's close a new ten-year with coupon = yesterday's par yield (price 100); today it is n calendar days
older and worth its dirty price at today's yield (street convention, semi-annual). That one number holds coupon carry and repricing. Financing: H.15 three-month bill yield of
the evening before, simple interest over the same n days.
Sessions: days with an H.15 ten-year yield (bond-market days: the index is marked on them and the proxy has no other price). A month is used only when its last session is certain.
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

def last_month_complete(d, root):
    """Is the table's last date the last session of its month? Use the exchange calendar if it is there, otherwise count the weekdays left."""
    end = d[-1]; nxt = (end.astype("datetime64[M]") + 1).astype("datetime64[D]")
    rest = np.arange(end + 1, nxt); rest = rest[np.is_busday(rest)] if rest.size else rest
    f = f"{ext_dir(root)}/part2/clean/nyse_sessions_2010_2026.parquet"
    if rest.size and os.path.isfile(f):
        cal = pl.read_parquet(f, columns=["date"])["date"].to_numpy().astype("datetime64[D]")
        if cal.max() >= nxt - 5: rest = rest[np.isin(rest, cal)]
    return rest.size == 0

def run(root, ext_splits=("dev",), sessions=None):
    d, y10, m3, n_missing = load_yields(root, ext_splits)
    n = (d[1:] - d[:-1]).astype(int)
    bond = np.full(d.size, np.nan); bill = np.full(d.size, np.nan)
    bond[1:] = (dirty_price(y10[:-1], y10[1:], n) / 100.0 - 1.0) * 1e4
    bill[1:] = m3[:-1] / 100.0 * n / 365.0 * 1e4
    ex = bond - bill
    month = d.astype("datetime64[M]")
    net, bench, held = np.zeros(d.size), np.zeros(d.size), np.zeros(d.size, bool)
    trades, skipped = [], []
    months = np.unique(month)
    for m in months:
        idx = np.flatnonzero(month == m)                                       # this month's bond sessions
        cal = d[idx] if sessions is None else sessions[sessions.astype("datetime64[M]") == m]
        first_ok = idx[0] > 0                                                  # first month of the table may be cut
        last_ok = m != months[-1] or last_month_complete(d, root)
        if not (first_ok and last_ok) or cal.size < SPEC["enter"] + 2:
            skipped.append((str(m), "month cut by the table")); continue
        din, dout = cal[-1 - SPEC["enter"]], cal[-1 - SPEC["exit"]]
        i, j = np.searchsorted(d, din), np.searchsorted(d, dout)
        if i >= d.size or j >= d.size or d[i] != din or d[j] != dout or np.isnan(ex[i + 1:j + 1]).any():
            skipped.append((str(m), "no yield at entry or exit")); continue
        hold = np.arange(i + 1, j + 1); other = np.setdiff1d(idx, hold)
        net[hold] += ex[hold]; net[i] -= COST_SIDE; net[j] -= COST_SIDE; held[hold] = True
        n_other = cal.size - (SPEC["enter"] - SPEC["exit"])
        bench[other] += ex[other] * (SPEC["enter"] - SPEC["exit"]) / n_other
        trades.append({"month": str(m), "entry": str(d[i]), "exit": str(d[j]), "y_in": float(y10[i]), "y_out": float(y10[j]), "sessions": int(hold.size), "days": int((d[j] - d[i]).astype(int)),
                       "gross": float(ex[hold].sum()), "bond": float(bond[hold].sum()), "bill": float(bill[hold].sum()), "cost": 2 * COST_SIDE, "net": float(ex[hold].sum() - 2 * COST_SIDE),
                       "bench": float(bench[other].sum())})
    return {"dates": d, "net": net, "bench": bench, "traded": held, "trades": trades, "skipped": skipped, "ex_bond": ex, "bond": bond, "bill": bill, "yield_rows_missing": n_missing}
