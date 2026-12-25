"""Independent replica of the rule family yen_tokyo_fix, written from the words (briefs/words/O.txt) and the raw minute table only.

run(root, ext_splits=("dev",))            first form : buy dollars at the first quote of 03:00 Tokyo, sell at the first quote of 09:55 Tokyo of the same date
run(root, ext_splits, form="second")      second form: the same, then sell dollars at 09:55 and buy them back at 12:00 Tokyo (two more fills)
run_second(root, ext_splits)              the same thing under its own name

Returned: dates (Tokyo dates as days since 1970-01-01, every business day of the Japanese banks covered by the table, Monday to Friday),
net (bp of notional, 0 when no trade is planned, NaN when a planned trade has no price),
bench (bp, on traded days only), traded (bool), trades (one dict a trade), plus: skipped, gross, bench_run, bench_all, other (bool), calendar counts.
The minute table is looked for in root/ext, then in ext beside root, then in the run's own ext folder.

Choices the words leave open, and what is done here
- the broken feed of 2023-02-20 to 2023-07-28 (README): the words do not say to drop it, so a trade is taken whenever both quotes exist.
- quote: OPEN of the one-minute bar stamped 03:00 (09:55, 12:00). The table's stamp is the start of the minute, so nothing used is older than the decision.
- "within a few minutes": the first bar stamped 0 to 5 minutes after the wanted time; none = the trade does not exist, it is listed in `skipped`, never a zero.
- return: price out / price in - 1 on the yen notional of the entry, in bp. Cost 0.6 bp a fill.
- benchmark: mean of the same hours, before cost, on the other business days (Tuesday to Friday, not settlement days) of the SAME CALENDAR YEAR, placed on each
  settlement day traded: its yearly sum is (mean of the other days) x (number of settlement days traded). bench_all = one mean over the whole table,
  bench_run = running mean of all earlier Tuesday-to-Friday business days, settlement days included.
"""
import os
import numpy as np
import polars as pl

COST = 0.6                                   # bp of notional a fill
LATE = 5                                     # minutes a first quote may be late
T_IN, T_OUT, T_BACK = 3 * 60, 9 * 60 + 55, 12 * 60   # minutes of the Tokyo day
TOKYO = 540                                  # minutes ahead of UTC, all year (no summer time)
_D = np.timedelta64(1, "D")


# ------------------------------------------------------------------------------------------------ calendar of the Japanese banks
def _d(y, m, d):
    return np.datetime64(f"{y:04d}-{m:02d}-{d:02d}", "D")


def _wd(d):                                  # 0 = Monday
    return (d.astype("datetime64[D]").astype(np.int64) + 3) % 7


def _nth_monday(y, m, n):
    first = _d(y, m, 1)
    return first + np.timedelta64(int((7 - _wd(first)) % 7 + 7 * (n - 1)), "D")


def national_holidays(y0, y1):
    """National holidays of Japan by the law as it stands since 2007, with substitute days and days between two holidays. Valid for 2007 to 2099."""
    base = set()
    for y in range(max(y0, 2007), y1 + 1):
        leap = (y - 1980) // 4
        base |= {_d(y, 1, 1), _nth_monday(y, 1, 2), _d(y, 2, 11), _d(y, 4, 29), _d(y, 5, 3), _d(y, 5, 4), _d(y, 5, 5), _d(y, 11, 3), _d(y, 11, 23),
                 _nth_monday(y, 9, 3), _d(y, 3, int(20.8431 + 0.242194 * (y - 1980) - leap)), _d(y, 9, int(23.2488 + 0.242194 * (y - 1980) - leap))}
        if y <= 2018: base.add(_d(y, 12, 23))            # Emperor's birthday, none in 2019
        if y >= 2020: base.add(_d(y, 2, 23))
        marine, sports, mountain = _nth_monday(y, 7, 3), _nth_monday(y, 10, 2), _d(y, 8, 11)
        if y == 2020: marine, sports, mountain = _d(y, 7, 23), _d(y, 7, 24), _d(y, 8, 10)      # Olympic years
        if y == 2021: marine, sports, mountain = _d(y, 7, 22), _d(y, 7, 23), _d(y, 8, 8)
        base |= {marine, sports}
        if y >= 2016: base.add(mountain)
        if y == 2019: base |= {_d(y, 5, 1), _d(y, 10, 22)}                                     # accession and enthronement
    out = set(base)
    for h in base:
        if _wd(h) == 6:                                  # Sunday: the next day that is not itself a national holiday
            s = h + _D
            while s in base: s = s + _D
            out.add(s)
        if (h + 2 * _D) in base and (h + _D) not in base: out.add(h + _D)                      # a day between two national holidays
    return out


def calendar(first, last):
    """All days first..last with: business day of the banks, settlement day, and the nominal dates that landed on it."""
    y0, y1 = int(str(first)[:4]) - 1, int(str(last)[:4]) + 1
    hol = national_holidays(y0, y1)
    days = np.arange(_d(y0, 1, 1), _d(y1, 12, 31) + _D)
    md = np.array([str(x)[5:] for x in days])
    bus = (_wd(days) < 5) & ~np.isin(md, ["12-31", "01-01", "01-02", "01-03"]) & ~np.isin(days, np.array(sorted(hol)))
    dom = np.array([int(x[3:]) for x in md]); month = days.astype("datetime64[M]")
    eom = np.r_[month[1:] != month[:-1], True]
    nominal = np.isin(dom, [5, 10, 15, 20, 25, 30]) | eom
    lastbus = np.maximum.accumulate(np.where(bus, np.arange(len(days)), -1))                   # the day itself or the business day before
    settle = np.zeros(len(days), bool); labels = {}
    for i in np.flatnonzero(nominal):
        j = lastbus[i]
        if j < 0: continue
        settle[j] = True
        labels.setdefault(int(j), []).append("EOM" if eom[i] and dom[i] != 30 else str(dom[i]))
    keep = (days >= first) & (days <= last); off = int(np.flatnonzero(keep)[0])
    return days[keep], bus[keep], settle[keep], {k - off: v for k, v in labels.items() if off <= k < off + int(keep.sum())}


# ------------------------------------------------------------------------------------------------ prices
def _table(root, ext_splits, name="USDJPY_1m"):
    root = os.path.abspath(root)
    for base in (os.path.join(root, "ext"), os.path.join(os.path.dirname(root), "ext"), "@V15_WORK@/ext"):
        files = [os.path.join(base, "part2", "clean", s, name + ".parquet") for s in ext_splits]
        if all(os.path.exists(f) for f in files): break
    else: raise FileNotFoundError(f"{name} for {ext_splits}")
    d = pl.concat([pl.read_parquet(f, columns=["ts_utc", "open"]) for f in files]).unique(subset="ts_utc", keep="first").sort("ts_utc")
    return d["ts_utc"].dt.epoch("s").to_numpy() // 60, d["open"].to_numpy()


def first_quote(t, px, want, late=LATE):
    """First quote at or after the wanted minute, at most `late` minutes after it. Returns price (NaN if none) and minutes late (-1 if none)."""
    i = np.searchsorted(t, want); ok = i < len(t); j = np.minimum(i, len(t) - 1)
    wait = t[j] - want; ok &= (wait <= late) & np.isfinite(px[j]) & (px[j] > 0)
    return np.where(ok, px[j], np.nan), np.where(ok, wait, -1)


# ------------------------------------------------------------------------------------------------ the rule
def run(root, ext_splits=("dev",), form="first", cost=COST, late=LATE, shift_in=0, shift_out=0):
    """shift_in / shift_out: minutes by which the first and the second fill are taken late (for the stress test only)."""
    t, px = _table(root, ext_splits)
    tok = t + TOKYO
    first = np.datetime64(int(tok[0] // 1440), "D"); last = np.datetime64(int(tok[-1] // 1440), "D")
    days, bus, settle, labels = calendar(first, last)
    # the last days of a table are only judged if the table reaches the exit time
    n = days.astype("datetime64[D]").astype(np.int64); start = n * 1440 - TOKYO
    reach = (start + T_IN >= t[0]) & (start + T_OUT <= t[-1])
    wd = _wd(days); midweek = bus & (wd >= 1) & (wd <= 4) & reach
    pin, win = first_quote(t, px, start + T_IN + shift_in, late); pout, wout = first_quote(t, px, start + T_OUT + shift_out, late)
    gross = (pout / pin - 1) * 1e4; fills = np.where(np.isfinite(gross), 2.0, 0.0)
    second = np.full(len(days), np.nan); pback = second.copy(); wback = np.full(len(days), -1)
    if form == "second":
        pback, wback = first_quote(t, px, start + T_BACK, late)
        second = (1 - pback / pout) * 1e4                                                       # dollars sold at the exit quote, bought back at 12:00
        have = np.isfinite(second) & np.isfinite(gross)
        gross = np.where(have, gross + second, gross); fills = np.where(have, 4.0, fills)
    elif form != "first": raise ValueError(form)
    has = np.isfinite(gross); want = midweek & settle; traded = want & has; other = midweek & ~settle & has
    net = np.where(traded, gross - fills * cost, 0.0)
    year = days.astype("datetime64[Y]").astype(int) + 1970
    bench = np.zeros(len(days))
    for y in np.unique(year[traded]):
        o = other & (year == y)
        bench[traded & (year == y)] = gross[o].mean() if o.any() else 0.0
    bench_all = np.where(traded, gross[other].mean() if other.any() else 0.0, 0.0)
    pool = traded | other; g0 = np.where(pool, gross, 0.0); c = np.cumsum(pool) - pool; s = np.cumsum(g0) - g0
    bench_run = np.where(traded & (c > 0), s / np.maximum(c, 1), 0.0)
    stamp = lambda k, T, w: str(np.datetime64(int(start[k] + TOKYO + T + w), "m"))
    trades = [dict(date=str(days[k]), nominal="+".join(labels.get(int(k), [])), t_in=stamp(k, T_IN + shift_in, win[k]), p_in=float(pin[k]), t_out=stamp(k, T_OUT + shift_out, wout[k]),
                   p_out=float(pout[k]), **(dict(t_back=stamp(k, T_BACK, wback[k]) if wback[k] >= 0 else None, p_back=float(pback[k])) if form == "second" else {}),
                   gross=float(gross[k]), fills=int(fills[k]), net=float(net[k])) for k in np.flatnonzero(traded)]
    miss = want & ~has
    skipped = [dict(date=str(days[k]), nominal="+".join(labels.get(int(k), [])), no_entry_quote=bool(win[k] < 0), no_exit_quote=bool(wout[k] < 0)) for k in np.flatnonzero(miss)]
    no_back = [str(days[k]) for k in np.flatnonzero(traded & (fills < 4))] if form == "second" else []
    net = np.where(miss, np.nan, net)                                                          # a trade without a price is missing, never a zero
    b = bus                                                                                    # rows handed over: business days of the banks
    return dict(dates=n[b], net=net[b], bench=bench[b], traded=traded[b], trades=trades, skipped=skipped, no_buy_back_quote=no_back, gross=np.where(has, gross, np.nan)[b],
                bench_all=bench_all[b], bench_run=bench_run[b], other=other[b], settle=settle[b], midweek=midweek[b],
                wait_in=win[b], wait_out=wout[b], per_year={int(y): dict(settlement_days=int((settle & bus & (year == y)).sum()), tuesday_to_friday=int((want & (year == y)).sum()),
                traded=int((traded & (year == y)).sum()), skipped=int((miss & (year == y)).sum()), other=int((other & (year == y)).sum())) for y in np.unique(year[bus])})


def run_second(root, ext_splits=("dev",), **k):
    return run(root, ext_splits, form="second", **k)


if __name__ == "__main__":
    import sys
    R = sys.argv[1] if len(sys.argv) > 1 else "@V15_WORK@/dev"
    for f in ("first", "second"):
        r = run(R, ("dev",), form=f); x = r["net"][r["traded"]]; b = r["bench"][r["traded"]]
        print(f, "trades", len(x), "skipped", len(r["skipped"]), "net mean %.3f bp" % x.mean(), "t %.2f" % (x.mean() / x.std(ddof=1) * len(x) ** .5), "bench %.3f" % b.mean())
