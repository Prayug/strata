"""Independent replication of "the gap-aligned noise band on QQQ" (family band_gap_aligned), built from the words and the raw tables only.

run(root, ext_splits=("dev",), data="us"|"proxy", group="aligned"|"complement"|"all") returns
  dates   int64 days since 1970-01-01, every cash session of the data set
  net     bp of capital per day after cost; 0 on a day without a trade of this group; NaN on a day whose trade cannot be priced (counted in "missing")
  bench   bp per day of holding the same instrument from close to close (with the dividend for the fund; index price only for the proxy). The words name no
          benchmark, their control is the complement: use group="complement" for it.
  traded  bool, a trade of this group was made
  trades  one dict per trade; missing: list of (date, reason); warmup: number of sessions before every average exists

How the words were read where they leave a choice (each one is a keyword, the default is my reading, the other value is there only to size the ambiguity):
  prev_close   fund: the official daily close ("official"); "minute" = close of the last one-minute bar. Proxy: always its own last cash minute.
  last_check   early closes: every 15-minute check that still has a next minute inside the session, so 12:45 is the last ("any"); "30" = stop 30 minutes before the close.
  proxy_div    0: the proxy is a price index and does not go ex on the fund's day; 1 = take the fund's dividend yield off the proxy's previous close.
  A check uses the last one-minute close that exists at that time. Outside a band is a strict inequality. The stop is live from the entry minute on.
  Bands use sqrt(minutes / 390) on short days too. Costs are 0.5 bp of the notional of each side. Missing entry minute = missing trade.
No constant in here stops it from running on later years; outside tables are not needed (ext_splits is accepted and ignored)."""
import os
import sys

import numpy as np
import polars as pl

COST = 0.5e-4      # of notional, each side
SLIP = 0.5e-4      # on a stop fill
MINGAP = 0.0025
STOP_ATR = 0.15
N_D, N_ATR = 20, 14
CHECKS = np.arange(30, 361, 15)      # 10:00 ... 15:30, minutes since 09:30


def _daily(root):
    d = pl.read_parquet(os.path.join(root, "us_daily.parquet"), columns=["symbol", "date", "open", "close", "div"]).filter(pl.col("symbol") == "QQQ").sort("date")
    days = d["date"].to_numpy().astype("datetime64[D]").astype(np.int64)
    o, c, dv = (d[k].to_numpy().astype(float) for k in ("open", "close", "div"))
    move = np.abs(c / o - 1)
    cs = np.concatenate([[0.0], np.cumsum(move)])
    D = np.full(len(days), np.nan)
    D[N_D:] = (cs[N_D:-1] - cs[:-N_D - 1]) / N_D            # mean of the 20 sessions BEFORE day i
    return days, c, dv, D


def _bars(root, data):
    if data == "us":
        cal = np.load(os.path.join(root, "us_1m", "cal.npz"), allow_pickle=False)
        a = np.load(os.path.join(root, "us_1m", "QQQ.npy"), mmap_mode="r")
        dates, n = cal["dates"].astype(np.int64), cal["nm"].astype(np.int64)
        b = np.array(a[:4])
    else:
        cal = np.load(os.path.join(root, "ix_24h", "cal.npz"), allow_pickle=False)
        a = np.load(os.path.join(root, "ix_24h", "NQ.npy"), mmap_mode="r")
        keep = np.where(cal["cash"] > 0)[0]
        dates, n = cal["dates"][keep].astype(np.int64), cal["cash"][keep].astype(np.int64)
        b = np.array(a[:4, :, 930:1320])[:, keep]
    out = np.arange(b.shape[2])[None, :] >= n[:, None]      # the proxy goes on quoting after an early close
    b[:, out] = np.nan
    return dates, n, b


def _table(root, data, prev_close, last_check, proxy_div):
    dates, n, (O, H, L, C) = _bars(root, data)
    S, M = C.shape
    rows, mins = np.arange(S), np.arange(M)[None, :]
    has = ~np.isnan(C)
    lastix = np.maximum.accumulate(np.where(has, mins, -1), axis=1)            # index of the last bar that exists, up to each minute
    CF = np.where(lastix >= 0, C[rows[:, None], np.maximum(lastix, 0)], np.nan)
    close = CF[:, -1]                                                          # last price of the session
    f5 = ~np.isnan(O[:, :5])
    openp = np.where(f5.any(1), O[rows, f5.argmax(1)], np.nan)                 # first printed price of 09:30 to 09:34
    with np.errstate(all="ignore"):
        hi = np.where(has.any(1), np.nanmax(np.where(has, H, -np.inf), axis=1), np.nan)
        lo = np.where(has.any(1), np.nanmin(np.where(has, L, np.inf), axis=1), np.nan)

    days, dclose, ddiv, DD = _daily(root)
    i = np.searchsorted(days, dates)
    if (i >= len(days)).any() or (days[np.minimum(i, len(days) - 1)] != dates).any():
        raise ValueError("a cash session is not in us_daily")
    D = DD[i]
    # the session before must be the official session before; otherwise its close and range do not exist here
    follows = np.zeros(S, bool)
    follows[1:] = i[1:] - i[:-1] == 1
    pm = np.full(S, np.nan)
    pm[1:] = np.where(follows[1:], close[:-1], np.nan)
    if data == "us":
        div = ddiv[i]
        po = np.where(i > 0, dclose[np.maximum(i - 1, 0)], np.nan)
        prev = (po if prev_close == "official" else pm) - div
    else:
        div = np.zeros(S)
        if proxy_div:
            div = pm * ddiv[i] / dclose[np.maximum(i - 1, 0)]
        prev = pm - div
    base = pm - div                                                            # for the true range: same minutes, dividend taken off
    tr = np.maximum(hi, base) - np.minimum(lo, base)
    atr = np.full(S, np.nan)
    if S > N_ATR:
        w = np.lib.stride_tricks.sliding_window_view(tr, N_ATR)                # w[k] = tr[k .. k+13]
        atr[N_ATR:] = w[:S - N_ATR].mean(1)                                    # sessions s-14 .. s-1

    gap = openp / prev - 1
    c = CF[:, CHECKS - 1]
    k = np.sqrt(CHECKS / 390.0)[None, :] * D[:, None]
    top, bot = np.maximum(openp, prev)[:, None] * (1 + k), np.minimum(openp, prev)[:, None] * (1 - k)
    live = CHECKS[None, :] < n[:, None] if last_check == "any" else CHECKS[None, :] <= n[:, None] - 30
    with np.errstate(invalid="ignore"):
        up, dn = (c > top) & live, (c < bot) & live
    brk = up | dn
    first = brk.argmax(1)
    broke = brk.any(1)
    side = np.where(broke, np.where(up[rows, first], 1, -1), 0)
    m = CHECKS[first]
    entry = np.where(broke, O[rows, np.minimum(m, M - 1)], np.nan)             # open of the minute that starts at the check
    dist = STOP_ATR * atr
    stop = entry - side * dist
    after = (mins >= m[:, None]) & (mins < n[:, None])
    with np.errstate(invalid="ignore"):
        hit = after & np.where((side > 0)[:, None], L <= stop[:, None], H >= stop[:, None])
    stopped = hit.any(1) & broke
    x = np.where(stopped, hit.argmax(1), lastix[:, -1])
    ox = O[rows, np.maximum(x, 0)]
    worse = np.where(side > 0, np.fmin(stop, ox), np.fmax(stop, ox))
    exitp = np.where(stopped, worse * (1 - side * SLIP), close)
    gross = side * (exitp / entry - 1)
    net = (gross - COST * (1 + exitp / entry)) * 1e4

    reason = np.full(S, "", dtype=object)
    warm = np.zeros(S, bool)
    warm[:N_ATR + 1] = True                                                    # 14 true ranges need 15 sessions of the table
    warm |= np.isnan(D)
    reason[np.isnan(openp)] = "no price 09:30-09:34"
    reason[np.isnan(prev) & ~np.isnan(openp)] = "no previous close"
    reason[np.isnan(atr) & (reason == "")] = "no ATR"
    reason[broke & np.isnan(entry) & (reason == "")] = "no price in the entry minute"
    reason[warm] = "warm-up"
    ok = reason == ""
    aligned = ok & broke & (np.sign(gap) == side) & (np.abs(gap) >= MINGAP)
    comp = ok & broke & ~aligned
    hold = np.full(S, np.nan)
    if data == "us":
        hold = np.where(i > 0, (dclose[i] + ddiv[i]) / dclose[np.maximum(i - 1, 0)] - 1, np.nan) * 1e4
    else:
        hold = (close / pm - 1) * 1e4
    return dict(dates=dates, n=n, openp=openp, prev=prev, gap=gap, D=D, atr=atr, side=side, minute=m, entry=entry, stop=stop, exit=exitp, exit_minute=x, stopped=stopped,
                gross=gross * 1e4, net=net, aligned=aligned, complement=comp, reason=reason, hold=hold, broke=broke)


def run(root, ext_splits=("dev",), data="us", group="aligned", prev_close="official", last_check="any", proxy_div=0):
    t = _table(root, data, prev_close, last_check, proxy_div)
    pick = t["aligned"] if group == "aligned" else t["complement"] if group == "complement" else t["aligned"] | t["complement"]
    lost = (t["reason"] != "") & (t["reason"] != "warm-up")
    net = np.where(pick, t["net"], 0.0)
    net[lost] = np.nan
    iso = t["dates"].astype("datetime64[D]").astype(str)
    trades = [dict(date=str(iso[j]), side=int(t["side"][j]), check_minute=int(t["minute"][j]), gap_bp=float(t["gap"][j] * 1e4), D=float(t["D"][j]), atr=float(t["atr"][j]),
                   entry=float(t["entry"][j]), stop=float(t["stop"][j]), exit=float(t["exit"][j]), exit_minute=int(t["exit_minute"][j]), stopped=bool(t["stopped"][j]),
                   gross_bp=float(t["gross"][j]), net_bp=float(t["net"][j]), group="aligned" if t["aligned"][j] else "complement") for j in np.where(pick)[0]]
    return dict(dates=t["dates"], net=net, bench=t["hold"], traded=pick, trades=trades, missing=[(str(iso[j]), str(t["reason"][j])) for j in np.where(lost)[0]],
                warmup=int((t["reason"] == "warm-up").sum()))


if __name__ == "__main__":
    root = sys.argv[1]
    for data in ("us", "proxy"):
        for g in ("aligned", "complement"):
            r = run(root, data=data, group=g)
            v = r["net"][r["traded"]]
            print(data, g, "sessions", len(r["dates"]), "trades", int(r["traded"].sum()), "mean net bp %.3f" % v.mean(), "missing", len(r["missing"]), "warm-up", r["warmup"])
