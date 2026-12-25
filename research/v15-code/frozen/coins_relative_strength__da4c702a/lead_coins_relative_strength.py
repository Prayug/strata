"""Relative strength of coins as a class.
List: every Monday 00:00 UTC the 15 largest coins without bitcoin by the market value (all coins issued) of 7 days before, with at least 90 days of prices; left out from their first day: whatever its issuer promises to
keep equal to a currency, gold, a share or another coin; two rows whose last 60 daily returns correlate above .99 count once (the larger).
Strength of a coin: for 7, 14, 21 and 28 days its log return less beta times bitcoin's; beta is the slope of its last 60 daily log returns on bitcoin's, kept between 0.2 and 3.
Rule: each listed coin has one slot (1/15 of the money, or 1/number listed if fewer). It gets its slot when the average sign of its four strengths is above zero (three or four of four positive); empty slots are held in bitcoin.
Trade: one full day after the decision, at the 00:00 UTC reference price of Tuesday; everything is brought back to target weights once a week. Cost 60 bp a side for coins, 40 bp for bitcoin. Returns in bp of capital a day over cash
(one night of the US policy rate is taken off the money held). Yardstick: the same list held equally in the rule's own average amount (measured over the years that are judged), the rest bitcoin, same days, same costs.
For a rebuild: a row of the table dated D is the price at 00:00 UTC of D+1, so Monday 00:00 is the row of Sunday s. Market value = row s-7 (a coin on several chains: values added). 90 prices up to and including row s. The 60 returns for beta and
for the test of doubles are those of rows s-59 to s; the return over h days is row s against row s-h. Trade at the price of row s+1, first return earned is that of row s+2. Fewer than 5 listed coins: all in bitcoin. First decision Monday
2016-01-04, the account starts in dollars and pays the first purchase. Cost = fee times the absolute change of each weight against the weight it had drifted to. A coin whose prices end is carried at its last price for up to 14 days and sold
at the next weekly trade. Interest: rate of the last business day before D, divided by 360, on the sum of coins and bitcoin held."""
import numpy as np, polars as pl, v15kit as K

FAMILY = "coins_relative_strength"
SPEC = {'rule': 'strength', 'n': 15, 'every': 'week', 'hold': 'positive', 'signal': 'beta', 'weights': 'equal', 'size': 'switch', 'neutral': False, 'days': [7, 14, 21, 28], 'beta_days': 60, 'beta_range': [0.2, 3.0], 'history': 90, 'list_lag': 7, 'min_coins': 5, 'delay': 1, 'cost_coin': 60, 'cost_btc': 40, 'cost_perp': 10, 'start': '2016-01-03'}
KIND = "series"

# Left out from their first day: whatever its issuer, on the day of launch, promises to redeem in or to hold equal to something else (a currency, gold, a fund share, another coin).
PEG = frozenset("""usdt usdt_omni usdt_eth usdt_trx usdt_avaxc usdc usdc_eth usdc_trx usdc_avaxc tusd tusd_eth tusd_trx gusd pax busd husd usdk sai dai frax_eth lusd_eth usdd_eth fdusd_eth
pyusd_eth crvusd_eth susde_eth usde_eth usdm_eth sdai_eth eurc_eth buidl_eth xaut paxg wbtc renbtc hbtc weth wnxm""".split())
ALIAS = {"avaxc": "avax", "avaxp": "avax", "avaxx": "avax", "leo_eth": "leo", "leo_eos": "leo"}      # one coin kept on several chains: market values added, first row's price
SAME = ("bnb_eth", "flow_native")                                                                    # the same series under a second name


def load():
    """Daily panel. The row of day D is the price at 00:00 UTC of D+1. rf: one night of the US policy rate of the day before."""
    d = K.ext("part8/cm_daily").filter(~pl.col("asset").is_in(list(SAME))).sort("date", "asset").with_columns(pl.col("asset").replace(ALIAS)).group_by("date", "asset", maintain_order=True).agg(pl.col("price").drop_nulls().first(), pl.col("cap").sum(), pl.col("cap").count().alias("k"))
    d = d.with_columns(pl.when(pl.col("k") > 0).then(pl.col("cap")).otherwise(None).alias("cap")).sort("date", "asset"); names = sorted(d["asset"].unique().to_list()); at = {x: j for j, x in enumerate(names)}
    day = d["date"].to_numpy().astype("datetime64[D]"); i = (day - day[0]).astype(int); j = np.array([at[x] for x in d["asset"].to_list()]); P = np.full((i[-1] + 1, len(names)), np.nan); C = P.copy(); P[i, j] = d["price"].to_numpy(); C[i, j] = d["cap"].to_numpy(); P[~(P > 0)] = np.nan
    dates = day[0] + np.arange(P.shape[0]); e = K.ext("part1/nyfed_effr").sort("date"); q = np.searchsorted(e["date"].to_numpy().astype("datetime64[D]"), dates, side="left") - 1
    return {"dates": dates, "P": P, "C": C, "names": np.array(names), "rf": np.where(q >= 0, e["rate"].to_numpy()[np.maximum(q, 0)], 0.0) / 36000}


def decision_rows(dates, spec):
    wd = (dates.astype("datetime64[D]").astype(int) + 3) % 7; ok = (dates >= np.datetime64(spec["start"])) & (np.arange(dates.size) >= 120)      # Monday 0, Sunday 6
    s = np.flatnonzero(ok & ((wd == 6) | (spec["every"] == "day"))); return s[s + 1 + spec["delay"] < dates.size], wd


def listed(p, s, spec, cnt, r, peg, with_btc):
    """Largest coins first: market value of 7 days before, 90 days of prices, no peg, no double (60 daily returns correlated above .99 with a larger one)."""
    P, C, names = p["P"], p["C"], p["names"]; b = int(np.flatnonzero(names == "btc")[0]); n = spec["n"]; c = C[s - spec["list_lag"]]; ok = np.isfinite(c) & (c > 0) & np.isfinite(P[s]) & (cnt[s] >= spec["history"]) & ~peg; ok[b] = False
    o = np.flatnonzero(ok); o = o[np.argsort(-c[o], kind="stable")][:n + 25]; Z = np.nan_to_num(r[s - 59:s + 1][:, np.concatenate([[b], o])]); Z = Z - Z.mean(0); Z = Z / np.maximum(np.sqrt((Z * Z).sum(0)), 1e-12); G = Z.T @ Z; keep = [0]
    for k in range(1, o.size + 1):
        if len(keep) - 1 + with_btc == n: break
        if G[k, keep].max() <= .99: keep.append(k)
    m = o[np.array(keep[1:], int) - 1] if len(keep) > 1 else np.zeros(0, int); return np.concatenate([[b], m]) if with_btc else m


def targets(p, spec, share=None):
    """Weights [T, N] of day t, from rows up to t - 1 - delay only. share: the whole list in this constant amount (the yardstick)."""
    P, C, names = p["P"], p["C"], p["names"]; T, N = P.shape; b = int(np.flatnonzero(names == "btc")[0]); eth = int(np.flatnonzero(names == "eth")[0]); W = np.zeros((T, N)); at = np.full(T, -1); peg = np.array([x in PEG for x in names])
    with np.errstate(all="ignore"): L = np.log(P)
    r = np.full_like(L, np.nan); r[1:] = L[1:] - L[:-1]; cnt = np.cumsum(np.isfinite(P), 0)
    for s in decision_rows(p["dates"], spec)[0]:
        w = np.zeros(N); f = s + 1 + spec["delay"]; at[f] = f
        if spec["rule"] == "breadth":
            m = listed(p, s, spec, cnt, r, peg, True); k = spec["avg"]; q = float((P[s, m] > P[s - k + 1:s + 1][:, m].mean(0)).mean()) > spec["thr"]; w[b] = w[eth] = (float(share) if share is not None else float(q)) / 2; W[f] = w; continue
        m = listed(p, s, spec, cnt, r, peg, False)
        if m.size < spec["min_coins"]: w[b] = 1.0; W[f] = w; continue
        y = np.nan_to_num(r[s - spec["beta_days"] + 1:s + 1][:, m]); x = r[s - spec["beta_days"] + 1:s + 1, b]; x = x - x.mean(); beta = np.clip((x[:, None] * (y - y.mean(0))).sum(0) / (x * x).sum(), *spec["beta_range"])
        z = np.stack([(L[s, m] - L[s - h, m]) - beta * (L[s, b] - L[s - h, b]) for h in spec["days"]])
        if share is not None: on = np.full(m.size, float(share))
        elif spec["rule"] == "basket": on = np.full(m.size, float(np.sign((z / m.size).sum(1)).mean() > 0))
        else: on = (np.sign(z).mean(0) > 0).astype(float)
        w[m] = on / m.size; w[b] = 1 - w[m].sum(); W[f] = w
    j = np.maximum.accumulate(np.where(at >= 0, np.arange(T), 0)); return np.where((j > 0)[:, None], W[j], 0.0)


def account(p, W, spec, want_trades=False):
    """Trades at the price of the row before t, earns row t. Weekly decisions trade everything back to target; between them (daily form) only what changed. A coin whose prices end keeps its last price for up to 14 days."""
    names = p["names"]; T, N = p["P"].shape; b = int(np.flatnonzero(names == "btc")[0]); P = p["P"].copy()
    for _ in range(14): h = np.isnan(P[1:]) & np.isfinite(P[:-1]); P[1:][h] = P[:-1][h]
    r = np.zeros((T, N)); r[1:] = np.nan_to_num(P[1:] / P[:-1] - 1); fee = np.full(N, spec["cost_coin"] / 1e4); fee[b] = spec["cost_btc"] / 1e4; rows, wd = decision_rows(p["dates"], spec); go = rows + 1 + spec["delay"]; first = go[0]; day = np.zeros(T, bool); day[go] = True; full = np.zeros(T, bool); full[go[wd[rows] == 6]] = True; full[first] = True
    h = np.zeros(N); gross, cost, money, own = np.zeros(T), np.zeros(T), np.zeros(T), np.zeros(T); tr, live = [], {}; skip = b if spec["rule"] != "breadth" else -1
    for t in range(first, T):
        if day[t] and (full[t] or np.any(W[t] != W[t - 1])):
            g = W[t]; d = np.abs(g - h); cost[t] = (d * fee).sum()
            if want_trades:
                for k in np.flatnonzero((g > 0) | (h > 0)):
                    if k == skip: continue
                    if g[k] > 0 and k not in live: live[k] = {"open": f"{p['dates'][t]} 00:00 UTC", "instrument": str(names[k]) + "-USD", "side": 1, "size": float(g[k]), "entry_price": float(P[t - 1, k]), "cost": 0.0, "net": 0.0}
                    if k in live:
                        live[k]["cost"] += d[k] * fee[k] * 1e4; live[k]["net"] -= d[k] * fee[k] * 1e4
                        if g[k] == 0: tr.append({**live.pop(k), "close": f"{p['dates'][t]} 00:00 UTC", "exit_price": float(P[t - 1, k])})
            h = g.copy()
        if want_trades:
            for k in live: live[k]["net"] += h[k] * r[t, k] * 1e4
        gross[t] = (h * r[t]).sum(); money[t] = h.sum() * p["rf"][t]; own[t] = h.sum() - (h[b] if skip == b else 0); h = h * (1 + r[t]) / (1 + gross[t])
    net = lambda k: (((1 - k * cost) * (1 + gross) - 1 - money) * 1e4)[first:]; tr += [{**v, "close": None, "exit_price": float(P[-1, k])} for k, v in live.items()]
    return {"first": first, "net": net, "gross": ((gross - money) * 1e4)[first:], "own": own[first:], "trades": tr}


def run(spec):
    p = load(); W = targets(p, spec); A = account(p, W, spec, True); f = A["first"]; D = p["dates"][f:]; lo, hi = K.window(); k = (D >= np.datetime64(lo)) & (D <= np.datetime64(hi)); amount = float(A["own"][k].mean() if k.any() else A["own"].mean())      # the rule's own average amount over the years that are judged
    Q = account(p, targets(p, spec, share=amount), spec); panel = {q: p[q] for q in ("dates", "P", "C", "names", "rf")}
    a = K.audit_weights(targets, panel, spec, known=-1 - spec["delay"], n=40 if spec["every"] == "week" else 12, start=2100)
    return {"dates": D, "net": A["net"](1), "bench": Q["net"](1), "net2x": A["net"](2), "net4x": A["net"](4), "gross": A["gross"], "traded": A["own"] > 1e-9, "trades": A["trades"], "ann": 365, "bets": len(A["trades"]), "audit": a, "average_amount": amount, "bench2x": Q["net"](2)}


if __name__ == "__main__":
    z = run(SPEC); e = z["net"] - z["bench"]; blk = 40; n, x = K.boot_mean(z["net"], blk), K.boot_mean(e, blk)
    print(FAMILY, str(z["dates"][0]), str(z["dates"][-1]), "days", e.size, "coin purchases", z["bets"], "net", round(n["mean"], 5), "p", round(n["p"], 5), "benchmark", round(float(z["bench"].mean()), 5), "excess", round(x["mean"], 5), "se", round(x["se"], 5), "p", round(x["p"], 5), "x2", round(float(z["net2x"].mean()), 5), "x4", round(float(z["net4x"].mean()), 5), "audit passed", z["audit"]["passed"], "failed", z["audit"]["failed"])
