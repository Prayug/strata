"""Independent replication of crypto_trend_ensemble, written from the rule in words and the raw tables only (numpy, polars).
One record per DECISION midnight d (00:00 UTC of date d).
  rows from 2016-01-01 : price = last Kraken trade before 00:00 of d; order filled at the first Kraken trade from 01:00 of d; profit runs to the next fill.
  rows before 2016     : price = Bitstamp close of date d-1 (= 00:00 of d); order filled at the Bitstamp close of date d (= 00:00 of d+1).
Missing hour = nobody traded: the last trade stays the last price, the order waits. Outage = no trade between 01:00 and the next midnight (Bitstamp: a day of
zero volume): the order lapses, the holding is kept, the day has no record and is counted in `missing`; the profit of the gap belongs to the last filled record.
net and bench in bp of capital per record. `first` and `last` (days since 1970) bound the counted window: it starts from cash and the benchmark uses the average weight
of exactly these records, e.g. run(root, ("dev", "val"), first=18993, last=20088) for 2022-2024. Options exist only to measure what an ambiguous word is worth; the defaults are my reading."""
import os
import numpy as np, polars as pl
SPLICE = 16801                       # 2016-01-01, the date in the rule itself (days since 1970-01-01)
FIRST = 16071                        # 2014-01-01, first day counted
EXT = "@V15_WORK@/ext"

def _kraken(name, splits):
    f = pl.concat([pl.read_parquet(f"{EXT}/part1/clean/{s}/{name}.parquet", columns=["ts", "open", "close", "volume"]) for s in splits]).unique(subset="ts", keep="first").sort("ts")
    sec = f["ts"].dt.epoch("s").to_numpy(); assert (sec % 3600 == 0).all()
    return sec // 3600, f["open"].to_numpy(), f["close"].to_numpy(), f["volume"].to_numpy()

def _means(p, n):
    out = np.full(len(p), np.nan)
    if len(p) >= n: out[n - 1:] = np.lib.stride_tricks.sliding_window_view(p, n).mean(axis=1)
    return out

def run(root, ext_splits=("dev",), cost_bp=10.0, first=FIRST, last=None, returns="simple", ddof=1, year=365.0, spans=(5, 10, 20, 50, 100), vol_days=30, target=0.40,
        drift=True, max_delay=None, max_age=None, history="spliced", stale_fill=False):
    h, o, c, v = _kraken("kraken_spot_BTCUSD_1h", ext_splits)
    b = pl.read_parquet(os.path.join(root, "btc_daily.parquet"), columns=["date", "close", "volume"]).drop_nulls("close").unique(subset="date", keep="first").sort("date")
    bd = b["date"].cast(pl.Int32).to_numpy().astype(np.int64); bc = b["close"].to_numpy(); bv = b["volume"].fill_null(0).to_numpy()
    lo, hi = int(bd[0]) + 1, int(-(-(h[-1] + 1) // 24))      # midnights that can be judged: the last one is the midnight at which the table ends
    d = np.arange(lo, hi + 1); n = len(d)
    # price at every midnight
    k = np.searchsorted(h, 24 * d, "left") - 1; kp = np.where(k >= 0, c[np.maximum(k, 0)], np.nan); kage = np.where(k >= 0, 24 * d - h[np.maximum(k, 0)] - 1, 10**6)
    bclose = np.full(n + 1, np.nan); bvol = np.zeros(n + 1)   # index i = Bitstamp date d[i]-1
    pos = bd + 1 - lo; m = (pos >= 0) & (pos <= n); bclose[pos[m]] = bc[m]; bvol[pos[m]] = bv[m]
    for i in range(1, n + 1):                                  # a date without a row keeps the last close
        if np.isnan(bclose[i]): bclose[i] = bclose[i - 1]
    late = d >= SPLICE
    price = np.where(late, kp, bclose[:n]); age = np.where(late, kage, 0)
    def signal(p):
        r = np.full(n, np.nan); r[1:] = p[1:] / p[:-1] - 1 if returns == "simple" else np.diff(np.log(p))
        s = np.mean([np.where(np.isnan(a), np.nan, p > a) for a in (_means(p, q) for q in spans)], axis=0)
        vol = np.full(n, np.nan); vol[vol_days:] = np.lib.stride_tricks.sliding_window_view(r[1:], vol_days).std(axis=1, ddof=ddof) * np.sqrt(year)
        return s, vol, s * np.minimum(1.0, target / vol)
    s, vol, w = signal(price)
    if history == "own":                                       # each exchange judged on its own past only
        sk, vk, wk = signal(kp); s, vol, w = np.where(late, sk, s), np.where(late, vk, vol), np.where(late, wk, w)
    if max_age is not None: w = np.where(age > max_age, np.nan, w)
    # fills
    j = np.searchsorted(h, 24 * d + 1, "left"); there = j < len(h); jj = np.minimum(j, len(h) - 1); delay = np.where(there, h[jj] - (24 * d + 1), 10**6)
    lim = 22 if max_delay is None else max_delay
    kfill = np.where(there & (delay <= lim), o[jj], np.nan)
    nb = np.arange(n) + 1; bfill = np.where((bvol[nb] > 0) | stale_fill, bclose[nb], np.nan)
    fill = np.where(late, kfill, bfill); fdelay = np.where(late, delay, 0); fdol = np.where(late, np.where(there, o[jj] * v[jj], 0.0), bclose[nb] * bvol[nb])
    ftime = np.where(late, np.where(there, h[jj], 0), 24 * (d + 1))
    end = hi if last is None else last; count = d >= first
    good = count & ~np.isnan(fill) & ~np.isnan(w); miss = count & ~good & (d < hi) & (d <= end)   # the midnight at which the table ends is not a missed trade
    idx = np.flatnonzero(good)
    rec = {q: [] for q in ("dates", "net", "ret", "weight", "turn", "traded")}; trades = []; held = 0.0
    for a, i in enumerate(idx):
        if a + 1 == len(idx) or d[i] > end: break              # the last order of the table has no later fill yet: not counted
        q = idx[a + 1]
        if late[i] == late[q]: r = fill[q] / fill[i] - 1
        else: r = fill[q] / kp[i + 1] - 1                      # Bitstamp 00:00 to Kraken 01:00: one hour, measured on Kraken alone
        diff = w[i] - held; fee = cost_bp * 1e-4 * abs(diff); net = w[i] * r - fee
        if abs(diff) > 1e-9:
            trades.append(dict(date=int(d[i]), fill_hour=int(ftime[i]), price=float(fill[i]), before=float(held), after=float(w[i]), amount=float(diff), cost_bp=1e4 * fee,
                               late_hours=int(fdelay[i]), signal_age_hours=int(age[i]), dollars_in_bar=float(fdol[i])))
        for key, val in zip(rec, (d[i], 1e4 * net, 1e4 * r, w[i], abs(diff), abs(diff) > 1e-9)): rec[key].append(val)
        held = w[i] * (1 + r) / (1 + net) if drift else w[i]
    out = {key: np.array(val) for key, val in rec.items()}
    out["bench"] = out["weight"].mean() * out["ret"]
    out["trades"] = trades
    out["missing"] = [(int(d[i]), "no price" if np.isnan(fill[i]) else "no decision") for i in np.flatnonzero(miss)]
    out["signal"] = dict(d=d, price=price, s=s, vol=vol, w=w, age=age, delay=fdelay, fill=fill)
    return out
