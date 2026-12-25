"""The same rule on ETHER (registered variation): long or cash, slow trend from an ensemble of five averages, scaled to 40% volatility. Read ETH/USD for BTC/USD below; there are no rows before 2016.
Every day at 00:00 UTC compare the last traded price of BTC/USD with its averages over the last 5, 10, 20, 50 and 100 midnight prices (the current one included). s = share of the five averages below the price.
Weight = s times min(1, 40% / yearly volatility of the last 30 daily returns). Trade the difference at the first price from 01:00 UTC, every day, 10 bp of the traded amount; the rest of the capital earns nothing.
Before 2016 Kraken's hourly file has too many holes: those rows use the Bitstamp daily file and trade a full day after the decision, at the next daily close. They are history in any later window.
Benchmark: bitcoin held all the time at the rule's own average weight in the counted window, free of cost. In `trades` one row is one day: size is the share of capital, cost and net are in bp of capital.
Written from the words above, without the desk's library: it must print the register's figure."""
import numpy as np, polars as pl, v15kit as K

FAMILY = "crypto_trend_ensemble"; KIND = "series"
SPEC = {"coin": "ETH", "signal": "ma", "days": [5, 10, 20, 50, 100], "vol_target": 0.40, "vol_days": 30, "cap": 1.0, "short": False, "band": 0.0, "every": "day", "delay_h": 1, "early": "close", "cost_bp": 10}
DENSE = int(np.datetime64("2016-01-01").astype("datetime64[D]").astype(int))      # first day on which Kraken's hourly files have few holes
name = lambda day, hour: f"{np.datetime64(int(day), 'D')} {hour:02d}:00 UTC"


def bars(coin):
    x = K.ext(f"part1/kraken_spot_{coin}USD_1h").select("ts", "open", "close").sort("ts"); return x["ts"].dt.epoch("s").to_numpy() // 3600, x["open"].to_numpy(), x["close"].to_numpy()


def known(b, hours):
    """Close of the last bar that began before the hour: what is known at that hour."""
    i = np.searchsorted(b[0], hours, "left") - 1; return np.where(i >= 0, b[2][np.maximum(i, 0)], np.nan)


def fill(b, hours):
    """Open of the first bar at or after the hour: what an order sent at that hour gets."""
    i = np.searchsorted(b[0], hours, "left"); return np.where(i < b[0].size, b[1][np.minimum(i, b[0].size - 1)], np.nan)


def weight(p, spec):
    """p: the midnight prices up to the decision, the newest last."""
    n = max(max(spec["days"]), spec["vol_days"] + 1); p = p[-n:]
    if p.size < n or not np.isfinite(p).all(): return np.nan
    s = np.mean([p[-1] > p[-k:].mean() for k in spec["days"]]); v = np.std(p[-spec["vol_days"]:] / p[-spec["vol_days"] - 1:-1] - 1, ddof=1) * np.sqrt(365); return float(s * min(spec["cap"], spec["vol_target"] / v))


def run(spec):
    b = bars(spec["coin"]); days = np.arange(DENSE, b[0][-1] // 24 + 1); H = 24 * np.arange(DENSE - 120, days[-1] + 1); mid = known(b, H); w = [weight(mid[:120 + i + 1], spec) for i in range(days.size)]; p0, p1 = fill(b, 24 * days + 1), fill(b, 24 * days + 25); first = 0; f = K.ROOT / "btc_daily.parquet"
    if spec["coin"] == "BTC" and f.exists():
        x = pl.read_parquet(f).sort("date"); dn = x["date"].to_numpy().astype("datetime64[D]").astype(int); c = x["close"].to_numpy().astype(float); e = dn < DENSE; dn, c, nxt = dn[e], c[e], c[1:e.sum() + 1]                 # row t: decided with the closes up to t-1, traded at the close of t, sold at the close of t+1
        we = [weight(c[:i], spec) for i in range(dn.size)]; nxt = np.where(dn == DENSE - 1, c, nxt); days, w, p0, p1, first = np.concatenate([dn, days]), we + w, np.concatenate([c, p0]), np.concatenate([nxt, p1]), dn.size     # the last early day would overlap with the first hourly one: flat price
    w = np.array(w); r = p1 / p0 - 1; start = int(np.argmax(np.isfinite(w))); days, w, p0, p1, r = days[start:], w[start:], p0[start:], p1[start:], r[start:]; first = max(0, first - start); ok = np.isfinite(w) & np.isfinite(r)
    net = {m: np.full(days.size, np.nan) for m in (0, 1, 2, 4)}; held = 0.0; trades = []
    for i, t in enumerate(days):                                                    # the account, day by day: trade from the drifted holding to the new weight, then earn the day
        if not ok[i]: held = 0.0; continue
        cost = abs(w[i] - held) * spec["cost_bp"] / 1e4; gain = w[i] * r[i]
        for m in net: net[m][i] = gain - m * cost
        if w[i] != 0 or cost > 0: hr, lag = (1, 0) if i >= first else (0, 1); trades.append({"open": name(t + lag, hr), "close": name(t + 1 + lag, hr), "instrument": f"{spec['coin']}/USD spot", "side": "long", "size": float(w[i]), "entry": float(p0[i]), "exit": float(p1[i]), "cost_bp": float(cost * 1e4), "net_bp": float((gain - cost) * 1e4)})
        held = w[i] * (1 + r[i]) / (1 + gain)
    d = days.astype("datetime64[D]"); lo, hi = K.window(); k = ok & (d >= np.datetime64(lo)) & (d <= np.datetime64(hi)); bench = np.where(ok, w[k].mean() * np.nan_to_num(r), 0.0)
    rng = np.random.default_rng(5); late = np.flatnonzero(k & (days >= DENSE)); pick = rng.choice(late, 40, replace=False); bad = [str(d[i]) for i in pick if not np.isclose(weight(known(tuple(z[b[0] < 24 * days[i]] for z in b), 24 * np.arange(days[i] - 120, days[i] + 1)), spec), w[i], atol=1e-12)]
    return {"dates": d, "net": net[1] * 1e4, "bench": bench * 1e4, "gross": net[0] * 1e4, "net2x": net[2] * 1e4, "net4x": net[4] * 1e4, "traded": ok & (w > 1e-9), "trades": trades, "ann": 365, "bets": int((np.diff((w[k] > 1e-9).astype(int)) == 1).sum()), "audit": {"passed": not bad, "cuts": 40, "failed": len(bad), "note": "decision replayed on raw bars cut at the decision hour"}}


def report(o, block):
    lo, hi = K.window(); k = (o["dates"] >= np.datetime64(lo)) & (o["dates"] <= np.datetime64(hi)); x = np.nan_to_num(o["net"][k]); e = np.where(np.isfinite(o["net"][k]), x - o["bench"][k], 0); a, b = K.boot_mean(x, block), K.boot_mean(e, block)
    print(FAMILY, SPEC["coin"], "| days", int(k.sum()), "| net bp/day", round(a["mean"], 5), "p", round(a["p"], 5), "| excess", round(b["mean"], 5), "p", round(b["p"], 5), "| 20 bp", round(float(np.nanmean(o["net2x"][k])), 5), "| 40 bp", round(float(np.nanmean(o["net4x"][k])), 5), "| audit", o["audit"], "| trades", len(o["trades"]), "sum of trades equals sum of days:", bool(np.isclose(sum(t["net_bp"] for t in o["trades"]), np.nansum(o["net"]))))


if __name__ == "__main__": report(run(SPEC), 60)
