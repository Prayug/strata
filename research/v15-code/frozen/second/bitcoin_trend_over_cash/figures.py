"""My own figures and what every ambiguous word is worth. Written before the registry is opened."""
import sys, json, datetime; sys.path.insert(0, "@V15_WORK@/work/repl-I")
import numpy as np, repl_crypto_trend_ensemble as T, repl_crypto_eth_btc_relmom as E
ROOT = "@V15_WORK@/dev"; OUT = "@V15_WORK@/work/repl-I/"
D = lambda n: str(np.datetime64(int(n), "D")); Y = lambda a: a.astype("datetime64[D]").astype("datetime64[Y]").astype(int) + 1970
PER = {"2014-2017": (2014, 2017), "2018-2019": (2018, 2019), "2020-2021": (2020, 2021), "all": (2014, 2021)}
def nw(x, lags=10):
    x = np.asarray(x); n = len(x); e = x - x.mean(); s = (e * e).sum() / n
    for l in range(1, lags + 1): s += 2 * (1 - l / (lags + 1)) * (e[l:] * e[:-l]).sum() / n
    return x.mean() / np.sqrt(s / n)
def table(r, size):
    y = Y(r["dates"]); out = {}
    for name, (a, b) in PER.items():
        m = (y >= a) & (y <= b)
        if not m.any(): continue
        net, ben, ex, tu = r["net"][m], r["bench"][m], (r["net"] - r["bench"])[m], r["turn"][m]; eq = np.cumprod(1 + net / 1e4); gross = net.sum() + 0
        out[name] = dict(days=int(m.sum()), trades=int(r["traded"][m].sum()), missing=sum(1 for q, _ in r["missing"] if a <= int(D(q)[:4]) <= b), net=round(net.mean(), 3), bench=round(ben.mean(), 3), excess=round(ex.mean(), 3),
            t_excess=round(nw(ex), 2), t_net=round(nw(net), 2), sharpe=round(net.mean() / net.std(ddof=1) * 365 ** .5, 2), growth=round(float(eq[-1]), 3), max_drawdown=round(float((eq / np.maximum.accumulate(np.r_[1, eq])[1:] - 1).min()), 3),
            avg_size=round(float(r[size][m].mean()), 3), turnover_per_day=round(float(tu.mean()), 4))
    return out
if __name__ == "__main__":
    print(datetime.datetime.now()); res = {}
    for nm, mod, size, var in (
        ("crypto_trend_ensemble", T, "weight", {"log returns": dict(returns="log"), "ddof 0": dict(ddof=0), "year 252": dict(year=252.0), "difference to old target, no drift": dict(drift=False), "each exchange judged on its own past": dict(history="own"),
            "order dead if 01:00 hour has no trade": dict(max_delay=0), "order dead after 6h": dict(max_delay=6), "no decision on a last price older than 0h": dict(max_age=0), "no decision on a last price older than 6h": dict(max_age=6),
            "Bitstamp zero-volume close counts as a fill": dict(stale_fill=True), "cost 0": dict(cost_bp=0.0), "cost 26": dict(cost_bp=26.0), "cost 40": dict(cost_bp=40.0), "cost 80": dict(cost_bp=80.0)}),
        ("crypto_eth_btc_relmom", E, "size", {"ddof 0": dict(ddof=0), "year 252": dict(year=252.0), "volatility of ETH minus beta BTC, not divided": dict(pair_vol="spread"), "volatility with each day's own beta": dict(pair_vol="own_beta"), "beta without intercept": dict(intercept=False),
            "difference to old target, no drift": dict(drift=False), "order dead if 01:00 hour has no trade": dict(max_delay=0), "order dead after 6h": dict(max_delay=6), "no decision on a last price older than 0h": dict(max_age=0), "no decision on a last price older than 6h": dict(max_age=6),
            "cost 0": dict(cost_bp=0.0), "cost 26": dict(cost_bp=26.0), "cost 40": dict(cost_bp=40.0), "cost 80": dict(cost_bp=80.0), "short leg pays 2 bp a day": dict(short_cost_bp_day=2.0), "short leg pays 12 bp a day": dict(short_cost_bp_day=12.0)})):
        r = mod.run(ROOT); base = table(r, size); res[nm] = {"base": base, "missing": [(D(a), b) for a, b in r["missing"]], "first": D(r["dates"][0]), "last": D(r["dates"][-1])}
        np.savez(OUT + f"mine_{nm}.npz", **{k: v for k, v in r.items() if isinstance(v, np.ndarray)})
        print("\n==", nm, res[nm]["first"], res[nm]["last"], "missing", res[nm]["missing"])
        for p, q in base.items(): print("  ", p, q)
        res[nm]["variants"] = {}
        for k, kw in var.items():
            t = table(mod.run(ROOT, **kw), size); res[nm]["variants"][k] = t
            print("   %-52s" % k, " | ".join(f"{p}: net {q['net']:+.2f} ex {q['excess']:+.2f} (t {q['t_excess']:+.2f}) n {q['days']}" for p, q in t.items()))
    json.dump(res, open(OUT + "my_figures.json", "w"), indent=1); print("saved", datetime.datetime.now())
