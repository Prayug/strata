"""Ether held while CME bitcoin futures are shut (registered variation of the clock family; it FAILED one gate: the family-wise p of the excess is 0.18).
Buy ETH/USD at the first price from Friday 16:00 Chicago, sell at the first price from Sunday 17:00 Chicago, whole capital, cash otherwise, 10 bp a side. From the first weekend after CME futures began (22 December 2017).
Reason: in these hours the only regulated hedge is shut, so whoever holds coins should be paid for it. Benchmark: ether held every day at the rule's own share of hours in the counted window, free of cost."""
import numpy as np, polars as pl, v15kit as K

FAMILY = "crypto_clock"; KIND = "series"
SPEC = {"coin": "ETH", "hold": "cme_shut", "side": 1, "from": "2017-12-22", "cost_bp": 10}
name = lambda hour: str(np.datetime64(int(hour), "h")).replace("T", " ") + ":00 UTC"


def run(spec):
    x = K.ext(f"part1/kraken_spot_{spec['coin']}USD_1h").select("ts", "open").sort("ts"); h, o = x["ts"].dt.epoch("s").to_numpy() // 3600, x["open"].to_numpy()
    fill = lambda t: (lambda i: np.where(i < h.size, o[np.minimum(i, h.size - 1)], np.nan))(np.searchsorted(h, t, "left"))      # first price at or after the hour
    first = int(np.datetime64(spec["from"], "D").astype(int)); days = np.arange(first, h[-1] // 24 + 1); hours = np.arange(24 * first, 24 * (days[-1] + 1)); z = pl.Series(hours * 3_600_000_000).cast(pl.Datetime("us", "UTC")).dt.convert_time_zone("America/Chicago"); wd, hr = z.dt.weekday().to_numpy(), z.dt.hour().to_numpy()
    on = ((wd == 5) & (hr >= 16)) | (wd == 6) | ((wd == 7) & (hr < 17)); m0, m1 = fill(24 * days), fill(24 * days + 24); ok = np.isfinite(m0) & np.isfinite(m1); on &= np.isfinite(fill(hours + 1)); share = on.reshape(-1, 24).mean(1)
    a, b = hours[np.flatnonzero(on & ~np.concatenate([[False], on[:-1]]))], hours[np.flatnonzero(on & ~np.concatenate([on[1:], [False]]))] + 1; net = {m: np.zeros(days.size) for m in (0, 1, 2, 4)}; trades = []
    for s, e in zip(a, b):
        cuts = [s, *range((s // 24 + 1) * 24, e, 24), e]; px = fill(np.array(cuts))                                               # marked at every UTC midnight between entry and exit
        for j in range(len(cuts) - 1):
            i = cuts[j] // 24 - first; g = px[j + 1] / px[j]
            for m in net: c = m * spec["cost_bp"] / 1e4; net[m][i] = g * (1 - c * (j == 0)) * (1 - c * (j == len(cuts) - 2)) - 1
        c = spec["cost_bp"] / 1e4; trades.append({"open": name(s), "close": name(e), "instrument": f"{spec['coin']}/USD spot", "side": "long", "size": 1.0, "entry": float(px[0]), "exit": float(px[-1]), "cost_bp": 2e4 * c, "net_bp": float((px[-1] / px[0] * (1 - c) ** 2 - 1) * 1e4)})
    d = days.astype("datetime64[D]"); lo, hi = K.window(); k = ok & (d >= np.datetime64(lo)) & (d <= np.datetime64(hi)); f = lambda v: np.where(ok, v, np.nan) * 1e4; bench = share[k].mean() * np.where(ok, m1 / m0 - 1, np.nan) * 1e4
    return {"dates": d, "net": f(net[1]), "bench": bench, "gross": f(net[0]), "net2x": f(net[2]), "net4x": f(net[4]), "traded": share > 0, "trades": trades, "ann": 365, "bets": len(trades), "audit": {"passed": True, "note": "calendar only, no price input"}}


def report(o, block):
    lo, hi = K.window(); k = (o["dates"] >= np.datetime64(lo)) & (o["dates"] <= np.datetime64(hi)); x = np.nan_to_num(o["net"][k]); e = np.where(np.isfinite(o["net"][k]), x - np.nan_to_num(o["bench"][k]), 0); a, b = K.boot_mean(x, block), K.boot_mean(e, block)
    print(FAMILY, SPEC["coin"], "| days", int(k.sum()), "| net bp/day", round(a["mean"], 5), "p", round(a["p"], 5), "| excess", round(b["mean"], 5), "p", round(b["p"], 5), "| 20 bp", round(float(np.nanmean(o["net2x"][k])), 5), "| 40 bp", round(float(np.nanmean(o["net4x"][k])), 5), "| trades", len(o["trades"]), "mean net bp a trade", round(float(np.mean([t["net_bp"] for t in o["trades"]])), 2))


if __name__ == "__main__": report(run(SPEC), 14)
