"""ETH against BTC, relative momentum over one to four weeks, beta-neutral, scaled to 20% volatility.
Every day at 00:00 UTC take the last traded prices of ETH/USD and BTC/USD at this and all earlier midnights. beta = slope of ETH's daily log return on BTC's over the last 60 days (kept within 0.2 and 3).
For 7, 14, 21 and 28 days: +1 if ETH rose by more than beta times BTC, -1 if by less; s = mean of the four. Scale s by min(1, 20% / the pair's own yearly volatility over the last 30 days).
Hold s/(1+beta) of the capital in ETH and -s*beta/(1+beta) in BTC (gross never above 1); trade the difference at the first price from 01:00 UTC, every day, 10 bp of each traded amount.
Benchmark: the same pair held all the time at the rule's own average signed size in the counted window, free of cost. In `trades` one row is one leg for one day: size is the share of capital, cost and net are in bp of capital.
Written from the words above, without the desk's library: it must print the register's figure."""
import numpy as np, polars as pl, v15kit as K

FAMILY = "crypto_eth_btc_relmom"; KIND = "series"
SPEC = {"pair": "ETH/BTC", "signal": "beta_adjusted", "days": [7, 14, 21, 28], "beta_days": 60, "neutral": "beta", "vol_target": 0.20, "every": "day", "cost_bp": 10}
DENSE = int(np.datetime64("2016-01-01").astype("datetime64[D]").astype(int))      # first day on which Kraken's hourly files have few holes: earlier days are history for the look-backs only
name = lambda day, hour: f"{np.datetime64(int(day), 'D')} {hour:02d}:00 UTC"


def bars(coin):
    x = K.ext(f"part1/kraken_spot_{coin}USD_1h").select("ts", "open", "close").sort("ts"); return x["ts"].dt.epoch("s").to_numpy() // 3600, x["open"].to_numpy(), x["close"].to_numpy()


def known(b, hours):
    """Close of the last bar that began before the hour: what is known at that hour."""
    i = np.searchsorted(b[0], hours, "left") - 1; return np.where(i >= 0, b[2][np.maximum(i, 0)], np.nan)


def fill(b, hours):
    """Open of the first bar at or after the hour: what an order sent at that hour gets."""
    i = np.searchsorted(b[0], hours, "left"); return np.where(i < b[0].size, b[1][np.minimum(i, b[0].size - 1)], np.nan)


def decide(E, B, day, spec):
    """(s, beta) for the UTC day `day` from prices known at its midnight; loops on purpose, no shared code."""
    n, look, hist = spec["beta_days"], max(spec["days"]), 100; m = 24 * np.arange(day - hist, day + 1); pe, pb = np.log(known(E, m)), np.log(known(B, m)); a, b = np.diff(pe), np.diff(pb)
    if not np.isfinite(a).all() or not np.isfinite(b).all(): return np.nan, np.nan
    slope = lambda end: float(np.clip(np.cov(a[end - n:end], b[end - n:end], ddof=0)[0, 1] / np.var(b[end - n:end]), .2, 3.0)); be = slope(hist)
    s = np.mean([np.sign((pe[-1] - pe[-1 - k]) - (be if spec["signal"] == "beta_adjusted" else 1.0) * (pb[-1] - pb[-1 - k])) for k in spec["days"]])
    if spec["vol_target"]:
        hs = np.array([slope(e) for e in range(hist - 29, hist + 1)]); v = np.std((a[-30:] - hs * b[-30:]) / (1 + hs), ddof=1) * np.sqrt(365); s = s * min(1.0, spec["vol_target"] / v)
    return float(s), be


def run(spec):
    E, B = bars("ETH"), bars("BTC"); last = min(E[0][-1], B[0][-1]) // 24; days = np.arange(DENSE, last + 1); sb = np.array([decide(E, B, t, spec) for t in days]); s, h = sb[:, 0], sb[:, 1]
    p0 = np.stack([fill(E, 24 * days + 1), fill(B, 24 * days + 1)], 1); p1 = np.stack([fill(E, 24 * days + 25), fill(B, 24 * days + 25)], 1); r = p1 / p0 - 1; w = np.stack([s / (1 + h), -s * h / (1 + h)], 1); ok = np.isfinite(r).all(1) & np.isfinite(w).all(1)
    net = {m: np.full(days.size, np.nan) for m in (0, 1, 2, 4)}; held = np.zeros(2); trades = []
    for i, t in enumerate(days):                                                    # the account, day by day: trade from the drifted holding to the new one, then earn the day
        if not ok[i]: held = np.zeros(2); continue
        cost = np.abs(w[i] - held) * spec["cost_bp"] / 1e4; gain = w[i] * r[i]
        for m in net: net[m][i] = gain.sum() - m * cost.sum()
        for j, c in enumerate(("ETH/USD", "BTC/USD")):
            if w[i, j] != 0 or cost[j] > 0: trades.append({"open": name(t, 1), "close": name(t + 1, 1), "instrument": c, "side": "long" if w[i, j] >= 0 else "short", "size": abs(float(w[i, j])), "entry": float(p0[i, j]), "exit": float(p1[i, j]), "cost_bp": float(cost[j] * 1e4), "net_bp": float((gain[j] - cost[j]) * 1e4)})
        held = w[i] * (1 + r[i]) / (1 + gain.sum())
    d = days.astype("datetime64[D]"); lo, hi = K.window(); k = ok & (d >= np.datetime64(lo)) & (d <= np.datetime64(hi)); bench = np.where(ok, np.mean(s[k]) * (r[:, 0] - h * r[:, 1]) / (1 + h), 0.0)
    rng = np.random.default_rng(5); cut = lambda b, hour: tuple(z[b[0] < hour] for z in b); pick = rng.choice(np.flatnonzero(k), 40, replace=False); bad = [str(d[i]) for i in pick if not np.allclose(decide(cut(E, 24 * days[i]), cut(B, 24 * days[i]), days[i], spec), sb[i], atol=1e-12)]
    return {"dates": d, "net": net[1] * 1e4, "bench": bench * 1e4, "gross": net[0] * 1e4, "net2x": net[2] * 1e4, "net4x": net[4] * 1e4, "traded": ok & (np.abs(w).sum(1) > 1e-9), "trades": trades, "ann": 365, "bets": int((np.diff(np.sign(s[k])) != 0).sum()),
            "audit": {"passed": not bad, "cuts": 40, "failed": len(bad), "note": "decision replayed on raw bars cut at the decision hour"}}


def report(o, block):
    lo, hi = K.window(); k = (o["dates"] >= np.datetime64(lo)) & (o["dates"] <= np.datetime64(hi)); x = np.nan_to_num(o["net"][k]); e = np.where(np.isfinite(o["net"][k]), x - o["bench"][k], 0); a, b = K.boot_mean(x, block), K.boot_mean(e, block)
    print(FAMILY, "| days", int(k.sum()), "| net bp/day", round(a["mean"], 5), "p", round(a["p"], 5), "| excess", round(b["mean"], 5), "p", round(b["p"], 5), "| 20 bp", round(float(np.nanmean(o["net2x"][k])), 5), "| 40 bp", round(float(np.nanmean(o["net4x"][k])), 5), "| audit", o["audit"], "| trades", len(o["trades"]), "sum of trades equals sum of days:", bool(np.isclose(sum(t["net_bp"] for t in o["trades"]), np.nansum(o["net"]))))


if __name__ == "__main__": report(run(SPEC), 40)
