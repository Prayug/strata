"""Independent replication of crypto_eth_btc_relmom (scaled variation), written from the rule in words and the raw tables only (numpy, polars).
One record per DECISION midnight d (00:00 UTC of date d): price = last Kraken trade before 00:00 of d, each leg filled at ITS first Kraken trade from 01:00 of d,
profit runs to the next fill of the same leg. If one leg has no trade before the next midnight, neither leg is traded: the pair is kept, the day has no record and
is counted in `missing`; the profit of the gap belongs to the last filled record. net and bench in bp of capital per record (gross at most 1).
`first` and `last` (days since 1970) bound the counted window: it starts from cash and the benchmark uses the average size of exactly these records,
e.g. run(root, ("dev", "val"), first=18993, last=20088) for 2022-2024.
Options exist only to measure what an ambiguous word is worth; the defaults are my reading."""
import numpy as np, polars as pl
FIRST = 16801                        # 2016-01-01, "2016 on"
EXT = "@V15_WORK@/ext"

def _kraken(name, splits):
    f = pl.concat([pl.read_parquet(f"{EXT}/part1/clean/{s}/{name}.parquet", columns=["ts", "open", "close", "volume"]) for s in splits]).unique(subset="ts", keep="first").sort("ts")
    sec = f["ts"].dt.epoch("s").to_numpy(); assert (sec % 3600 == 0).all()
    return sec // 3600, f["open"].to_numpy(), f["close"].to_numpy(), f["volume"].to_numpy()

def run(root, ext_splits=("dev",), cost_bp=10.0, first=FIRST, last=None, beta_days=60, looks=(7, 14, 21, 28), vol_days=30, target=0.20, ddof=1, year=365.0,
        pair_vol="held", intercept=True, drift=True, max_delay=None, max_age=None, short_cost_bp_day=0.0):
    legs = [_kraken(x, ext_splits) for x in ("kraken_spot_ETHUSD_1h", "kraken_spot_BTCUSD_1h")]
    lo = max(int(-(-(x[0][0] + 1) // 24)) for x in legs); hi = min(int(-(-(x[0][-1] + 1) // 24)) for x in legs)
    d = np.arange(lo, hi + 1); n = len(d); lim = 22 if max_delay is None else max_delay
    P, age, F, delay, dol = [], [], [], [], []
    for h, o, c, v in legs:
        k = np.searchsorted(h, 24 * d, "left") - 1; P.append(c[k]); age.append(24 * d - h[k] - 1)
        j = np.searchsorted(h, 24 * d + 1, "left"); there = j < len(h); jj = np.minimum(j, len(h) - 1); dl = np.where(there, h[jj] - (24 * d + 1), 10**6)
        F.append(np.where(there & (dl <= lim), o[jj], np.nan)); delay.append(dl); dol.append(np.where(there, o[jj] * v[jj], 0.0))
    P, age, F, delay, dol = map(np.array, (P, age, F, delay, dol)); L = np.log(P); R = np.diff(L, axis=1)      # R[:, t] ends at midnight d[t+1]
    beta = np.full(n, np.nan); s = beta.copy(); vol = beta.copy(); W = np.lib.stride_tricks.sliding_window_view
    e, b = W(R[0], beta_days), W(R[1], beta_days)                                                                  # window t covers R[t .. t+beta_days-1], known at d[t+beta_days]
    if intercept: slope = ((e - e.mean(1, keepdims=True)) * (b - b.mean(1, keepdims=True))).sum(1) / ((b - b.mean(1, keepdims=True)) ** 2).sum(1)
    else: slope = (e * b).sum(1) / (b * b).sum(1)
    beta[beta_days:] = np.clip(slope, 0.2, 3.0)
    t = np.arange(beta_days, n); g = np.array([np.sign((L[0, t] - L[0, t - q]) - beta[t] * (L[1, t] - L[1, t - q])) for q in looks]); s[t] = g.mean(axis=0)
    e, b = W(R[0], vol_days), W(R[1], vol_days); bb = beta[vol_days:, None]
    if pair_vol == "own_beta":                                                                                     # every past day with the beta known the evening before
        u = np.full(n - 1, np.nan); u[beta_days:] = (R[0, beta_days:] - beta[beta_days:-1] * R[1, beta_days:]) / (1 + beta[beta_days:-1]); x = W(u, vol_days)
    elif pair_vol == "own_beta_end":                                                                               # every past day with the beta known at the end of that day
        u = np.full(n - 1, np.nan); u[beta_days - 1:] = (R[0, beta_days - 1:] - beta[beta_days:] * R[1, beta_days - 1:]) / (1 + beta[beta_days:]); x = W(u, vol_days)
    else: x = (e - bb * b) / ((1 + bb) if pair_vol == "held" else 1.0)
    vol[vol_days:] = x.std(axis=1, ddof=ddof) * np.sqrt(year)
    size = s * np.minimum(1.0, target / vol); w = np.array([size / (1 + beta), -size * beta / (1 + beta)])
    if max_age is not None: w = np.where((age > max_age).any(axis=0), np.nan, w)
    end = hi if last is None else last; count = d >= first; good = count & ~np.isnan(F).any(axis=0) & ~np.isnan(w).any(axis=0); idx = np.flatnonzero(good)
    rec = {q: [] for q in ("dates", "net", "pair", "size", "beta", "turn", "traded", "eth", "btc", "net_eth", "net_btc")}; trades = []; held = np.zeros(2)
    for a, i in enumerate(idx):
        if a + 1 == len(idx) or d[i] > end: break                                                                  # the last order of the table has no later fill yet: not counted
        q = idx[a + 1]; r = F[:, q] / F[:, i] - 1; ww = w[:, i]; diff = ww - held; fee = cost_bp * 1e-4 * np.abs(diff)
        carry = short_cost_bp_day * 1e-4 * np.maximum(-ww, 0) * (d[q] - d[i]); part = ww * r - fee - carry; net = part.sum(); did = np.abs(diff).sum() > 1e-9
        if did: trades.append(dict(date=int(d[i]), eth_price=float(F[0, i]), btc_price=float(F[1, i]), eth_before=float(held[0]), eth_after=float(ww[0]), btc_before=float(held[1]), btc_after=float(ww[1]),
                                   cost_bp=float(1e4 * fee.sum()), late_hours=(int(delay[0, i]), int(delay[1, i])), signal_age_hours=(int(age[0, i]), int(age[1, i])), dollars_in_bar=(float(dol[0, i]), float(dol[1, i]))))
        for key, val in zip(rec, (d[i], 1e4 * net, 1e4 * (r[0] - beta[i] * r[1]) / (1 + beta[i]), size[i], beta[i], np.abs(diff).sum(), did, 1e4 * r[0], 1e4 * r[1], 1e4 * part[0], 1e4 * part[1])): rec[key].append(val)
        held = ww * (1 + r) / (1 + net) if drift else ww.copy()
    out = {key: np.array(val) for key, val in rec.items()}
    out["bench"] = out["size"].mean() * out["pair"]
    out["trades"] = trades
    out["missing"] = [(int(d[i]), "no price" if np.isnan(F[:, i]).any() else "no decision") for i in np.flatnonzero(count & ~good & (d < hi) & (d <= end))]   # the midnight at which the table ends is not a missed trade
    out["signal"] = dict(d=d, P=P, beta=beta, s=s, vol=vol, size=size, age=age, delay=delay, fill=F)
    return out
