"""RULE A, family crypto_rotation: second, separate implementation, written from the words of the rule and the raw Kraken hourly tables only.

run(root, ext_splits=("dev",)) -> dates (days since 1970-01-01, UTC), net and bench (bp of the account per row), traded (bool), trades (list of dicts), and extras.
A row d is the account from 01:00 UTC of d, before any trade of that hour, to 01:00 UTC of d+1. The tables decide the last row; nothing here stops at a date.

How the words were read where they leave room:
 - price at midnight of d: close of the last hourly bar that ended by 00:00 UTC of d. Price at 01:00: open of the first hourly bar that begins at or after 01:00 UTC.
 - a switch sells everything, pays, and buys with what is left including the cost of buying (the account never pays from money it does not have):
   at 40 bp a full switch costs 2c/(1+c) = 79.68 bp of the account, not 80.
 - a vote of exactly zero counts as nothing. There is no band: the account trades when, and only when, the wished coin is not the one it already holds.
"""
import os
import numpy as np
import polars as pl

FAMILY = "crypto_rotation"
START = "2016-01-01"                       # first counted day, from the words; there is no last day
COST_BP = 40.0
LOOKBACKS, BETA_DAYS, BETA_LO, BETA_HI = (7, 14, 21, 28), 60, 0.2, 3.0
HOUR, DAY = 3600, 86400
COINS = ("ETH", "BTC")


def ext_folder(root):
    """The outside tables lie beside the root folder; the fixed place is the fallback."""
    root = os.path.abspath(root)
    for p in (os.path.join(root, "ext"), os.path.join(os.path.dirname(root), "ext"),
              os.path.join(os.environ.get("V15_W", "@V15_WORK@"), "ext")):
        if os.path.isdir(os.path.join(p, "part1", "clean")):
            return p
    raise FileNotFoundError("no ext/part1/clean beside " + root)


def bars(folder, coin, splits):
    """Start second, open and close of every hourly bar of the splits, in time order, each hour once."""
    sec, op, cl = [], [], []
    for s in splits:
        t = pl.read_parquet(os.path.join(folder, "part1", "clean", s, f"kraken_spot_{coin}USD_1h.parquet"), columns=["ts", "open", "close"])
        sec.append(t["ts"].dt.epoch("s").to_numpy().astype(np.int64)); op.append(t["open"].to_numpy().astype(float)); cl.append(t["close"].to_numpy().astype(float))
    sec, op, cl = np.concatenate(sec), np.concatenate(op), np.concatenate(cl)
    ok = np.isfinite(op) & np.isfinite(cl) & (op > 0) & (cl > 0)
    sec, op, cl = sec[ok], op[ok], cl[ok]
    sec, i = np.unique(sec, return_index=True)
    return sec, op[i], cl[i]


def day_prices(root, splits):
    """days, mid[day, coin], fill[day, coin], and the second at which the bar behind each price began."""
    folder = ext_folder(root); b = [bars(folder, c, splits) for c in COINS]
    days = np.arange(max(x[0][0] for x in b) // DAY, min(x[0][-1] for x in b) // DAY + 2)
    shape = (len(days), 2); mid, fill = np.full(shape, np.nan), np.full(shape, np.nan); mid_s, fill_s = np.full(shape, -1), np.full(shape, -1)
    for j, (sec, op, cl) in enumerate(b):
        i = np.searchsorted(sec, days * DAY - HOUR, side="right") - 1          # last bar that had ended by midnight
        k = i >= 0; mid[k, j] = cl[i[k]]; mid_s[k, j] = sec[i[k]]
        i = np.searchsorted(sec, days * DAY + HOUR, side="left")               # first bar that begins at or after 01:00
        k = i < len(sec); fill[k, j] = op[i[k]]; fill_s[k, j] = sec[i[k]]
    return days, mid, fill, mid_s, fill_s, folder


def votes(mid):
    """Votes for ether less votes for bitcoin, at every midnight (NaN without full history), and beta."""
    n = len(mid); r = np.full((n, 2), np.nan); r[1:] = mid[1:] / mid[:-1] - 1
    beta = np.full(n, np.nan)
    if n > BETA_DAYS:
        y = np.lib.stride_tricks.sliding_window_view(r[:, 0], BETA_DAYS); x = np.lib.stride_tricks.sliding_window_view(r[:, 1], BETA_DAYS)
        x = x - x.mean(1, keepdims=True); y = y - y.mean(1, keepdims=True)
        beta[BETA_DAYS - 1:] = (x * y).sum(1) / (x * x).sum(1)
    beta = np.clip(beta, BETA_LO, BETA_HI); v = np.zeros(n)
    for k in LOOKBACKS:
        c = np.full((n, 2), np.nan); c[k:] = mid[k:] / mid[:-k] - 1
        v += np.sign(c[:, 0] - beta * c[:, 1])
    return v, beta


def rebalance(units, cash, px, want, c):
    """Trade at prices px until the coins are the shares `want` of what is left after paying c per dollar of coins sold or bought."""
    have = units * px; total = have.sum() + cash; left = total
    for _ in range(60):
        new = total - c * np.abs(want * left - have).sum()
        if abs(new - left) <= 1e-16 * total: break
        left = new
    dollars = np.abs(want * left - have).sum()
    return want * left / px, (1.0 - want.sum()) * left, dollars / total, (total - left) / total


def run(root, ext_splits=("dev",), cost_bp=COST_BP, start=START):
    splits = (ext_splits,) if isinstance(ext_splits, str) else tuple(ext_splits)
    days, mid, fill, mid_s, fill_s, folder = day_prices(root, splits); v, beta = votes(mid); c = cost_bp / 1e4
    good = np.isfinite(v) & np.isfinite(fill).all(1); good[:-1] &= np.isfinite(fill[1:]).all(1); good[-1] = False
    first = int((np.datetime64(start, "D") - np.datetime64("1970-01-01", "D")).astype(int))
    rows = np.where(good & (days >= first))[0]
    if len(rows) == 0: raise ValueError("no day with full history")
    if (np.diff(rows) != 1).any(): raise ValueError("a hole in the calendar")                # cannot happen: prices carry over holes
    n = len(rows); net, bench, turn, share = (np.zeros(n) for _ in range(4)); traded = np.zeros(n, bool); trades = []
    units, cash = np.zeros(2), 1.0; b_units, b_cash = np.zeros(2), 1.0; holds = "dollars"
    month = days[rows].astype("datetime64[D]").astype("datetime64[M]"); newmonth = np.r_[True, month[1:] != month[:-1]]
    half, whole = np.array([0.5, 0.5]), {"ether": np.array([1.0, 0.0]), "bitcoin": np.array([0.0, 1.0])}
    for i, t in enumerate(rows):
        wish = "ether" if v[t] > 0 else "bitcoin" if v[t] < 0 else holds if holds != "dollars" else "half"     # 00:00 UTC
        px, nx = fill[t], fill[t + 1]; v0 = units @ px + cash                                                  # 01:00 UTC
        if wish != holds:
            old = units * px / v0; want = whole.get(wish, half)
            units, cash, turn[i], paid = rebalance(units, cash, px, want, c); traded[i] = True
            trades.append({"date": int(days[t]), "day": str(days[t].astype("datetime64[D]")), "from": holds, "to": wish, "eth_from": float(old[0]), "btc_from": float(old[1]),
                           "eth_to": float(want[0]), "btc_to": float(want[1]), "eth_price": float(px[0]), "btc_price": float(px[1]), "turnover": float(turn[i]), "cost_bp": float(paid * 1e4),
                           "hours_late": [int(x) for x in (fill_s[t] - days[t] * DAY - HOUR) // HOUR]})
            holds = wish
        share[i] = units[0] * px[0] / (units @ px + cash)
        net[i] = ((units @ nx + cash) / v0 - 1) * 1e4
        w0 = b_units @ px + b_cash
        if newmonth[i]: b_units, b_cash, _, _ = rebalance(b_units, b_cash, px, half, c)
        bench[i] = ((b_units @ nx + b_cash) / w0 - 1) * 1e4
    return {"dates": days[rows].astype(np.int64), "net": net, "bench": bench, "excess": net - bench, "traded": traded, "trades": trades, "eth_share": share, "turnover": turn,
            "votes": v[rows], "beta": beta[rows], "late_hours": (fill_s[rows] - days[rows][:, None] * DAY - HOUR) // HOUR, "family": FAMILY, "cost_bp": cost_bp, "ext": folder, "splits": splits}
