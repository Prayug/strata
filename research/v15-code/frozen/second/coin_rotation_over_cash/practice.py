"""What could make the two rules worthless in practice. Development tables only, my own code only. Every configuration looked at is printed and saved."""
import importlib.util, json, numpy as np, polars as pl
W = "@V15_WORK@"; ME = f"{W}/work/repl-P"; DEV = f"{W}/ext/part1/clean/dev"; H, DAY = 3600, 86400
def load(name):
    sp = importlib.util.spec_from_file_location(name, f"{ME}/{name}.py"); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
NAME = {"B": "repl_crypto_rotation_defensive", "A": "repl_crypto_rotation"}; out = {}
def st(x): return [round(float(x.mean()), 2), round(float(x.mean() / x.std(ddof=1) * len(x) ** .5), 2)]
raw = {c: pl.read_parquet(f"{DEV}/kraken_spot_{c}USD_1h.parquet") for c in ("ETH", "BTC")}
sec = {c: raw[c]["ts"].dt.epoch("s").to_numpy() for c in raw}; usd = {c: raw[c]["volume"].to_numpy() * raw[c]["close"].to_numpy() for c in raw}
bn = {c: pl.read_parquet(f"{DEV}/binance_spot_{c}USDT_1h.parquet", columns=["ts", "open", "close"]) for c in raw}
def fills(kind):
    """other fill prices: next hour's first trade, the worst price of the hour in which the fill lies, or Binance's 01:00 price from its first day on"""
    def f(root, splits, _dp):
        days, mid, fill, mid_s, fill_s, folder = _dp(root, splits); g = fill.copy()
        for j, c in enumerate(("ETH", "BTC")):
            if kind == "two":
                i = np.searchsorted(sec[c], days * DAY + 2 * H, side="left"); k = i < len(sec[c]); g[k, j] = raw[c]["open"].to_numpy()[i[k]]
            if kind == "binance":
                b = bn[c]["ts"].dt.epoch("s").to_numpy(); i = np.searchsorted(b, days * DAY + H, side="left"); k = (days * DAY > b[0]) & (i < len(b)); g[k, j] = bn[c]["open"].to_numpy()[i[k]]
        return days, mid, g, mid_s, fill_s, folder
    return f
for k, name in NAME.items():
    m = load(name); r = m.run(f"{W}/dev"); o = {}; e, n, d = r["excess"], r["net"], r["dates"].astype("datetime64[D]"); y = d.astype("datetime64[Y]").astype(int) + 1970; T = len(e)
    # days that carry it
    s = np.sort(e)[::-1]; o["excess mean,t all"] = st(e); o["excess sum bp"] = round(float(e.sum())); o["share of the excess sum from its best 10, 20, 44 days (2%)"] = [round(float(s[:q].sum() / e.sum()), 2) for q in (10, 20, 44)]
    o["mean excess without best 10 / best and worst 10"] = [round(float(s[10:].mean()), 2), round(float(s[10:-10].mean()), 2)]
    for a, z in ((2016, 2017), (2018, 2018), (2018, 2021), (2019, 2021)): o[f"excess {a}-{z} mean,t"] = st(e[(y >= a) & (y <= z)])
    r80 = m.run(f"{W}/dev", cost_bp=80.0); o["80bp: excess all; 2018-2021; 2019-2021"] = [st(r80["excess"]), st(r80["excess"][y >= 2018]), st(r80["excess"][y >= 2019])]
    o["log growth excess per day bp all; 2018-2021; 2019-2021"] = [round(float((np.log1p(n[q] / 1e4) - np.log1p(r["bench"][q] / 1e4)).mean() * 1e4), 2) for q in (y > 0, y >= 2018, y >= 2019)]
    # market state: regression of the excess on the two coins' own returns 01:00 to 01:00, and up days against down days of the pair
    days, mid, fill, _, fs, _ = m.day_prices(f"{W}/dev", ("dev",)); i = np.searchsorted(days, r["dates"]); R = (fill[i + 1] / fill[i] - 1) * 1e4; X = np.c_[np.ones(T), R[:, 0], R[:, 1]]
    for lab, q in (("all", y > 0), ("2018-2021", y >= 2018), ("2019-2021", y >= 2019)):
        b, *_ = np.linalg.lstsq(X[q], e[q], rcond=None); res = e[q] - X[q] @ b; xi = np.linalg.inv(X[q].T @ X[q]); V = xi @ ((X[q] * res[:, None] ** 2).T @ X[q]) @ xi; o[f"alpha,t and slopes on ether, bitcoin ({lab})"] = [round(float(b[0]), 2), round(float(b[0] / V[0, 0] ** .5), 2), round(float(b[1]), 3), round(float(b[2]), 3)]
    p = R.mean(1); o["mean excess on days the pair rose / fell"] = [round(float(e[p > 0].mean()), 1), round(float(e[p <= 0].mean()), 1)]
    # fills
    tr = np.where(r["traded"])[0]; vol = np.zeros((T, 2))
    for j, c in enumerate(("ETH", "BTC")):
        q = np.searchsorted(sec[c], r["dates"] * DAY + H); q = np.minimum(q, len(sec[c]) - 1); vol[:, j] = np.where(sec[c][q] == r["dates"] * DAY + H, usd[c][q], 0)
    o["dollars traded on Kraken in the 01h hour on trade days, ether: median by year"] = {int(a): int(np.median(vol[tr][y[tr] == a, 0])) for a in np.unique(y)}
    o["same, bitcoin"] = {int(a): int(np.median(vol[tr][y[tr] == a, 1])) for a in np.unique(y)}
    o["trade days with under 10,000 dollars of ether in that hour"] = {int(a): int((vol[tr][y[tr] == a, 0] < 1e4).sum()) for a in np.unique(y)}
    o["late fills (day, hours ether, bitcoin)"] = [(z["day"], *z["hours_late"]) for z in r["trades"] if max(z["hours_late"]) > 0]
    keep = m.day_prices
    for kind in ("two", "binance"):
        g = fills(kind); m.day_prices = lambda root, sp, g=g: g(root, sp, keep); q = m.run(f"{W}/dev"); m.day_prices = keep; since = d >= np.datetime64("2017-08-18")
        o[f"fills '{kind}': excess all; from 2017-08-18 (mine there)"] = [st(q["excess"]), st(q["excess"][since]), st(e[since])]
    # start date: an account that continues from 2016 against one that starts from dollars later
    for a in ("2018-01-01", "2020-01-01"):
        q = m.run(f"{W}/dev", start=a); w = d >= np.datetime64(a); dn, db = q["net"] - n[w], q["bench"] - r["bench"][w]; z = np.where(np.abs(dn) > .1)[0]
        o[f"start {a} instead of 2016: rows that differ, last such day, mean net difference, mean bench difference, mean excess fresh / continued"] = [int(len(z)), str(q["dates"][z[-1]].astype("datetime64[D]")) if len(z) else None, round(float(dn.mean()), 3), round(float(db.mean()), 3), round(float(q["excess"].mean()), 2), round(float(e[w].mean()), 2)]
    if k == "B":
        g = r["gap"]; tie = np.abs(g - .25) < 1e-6; o["exact ties at 0.25: days, traded, computed value below 0.25 in floating point"] = [int(tie.sum()), int(r["traded"][tie].sum()), int((g[tie] < .25).sum())]; o["lowest and highest computed tie"] = [repr(float(g[tie].min() - .25)), repr(float(g[tie].max() - .25))]
        m.BAND, m.TINY = .25, -1e-9; q = m.run(f"{W}/dev"); m.TINY = 1e-9; o["ties NOT traded: trades, net, excess"] = [int(q["traded"].sum()), st(q["net"]), st(q["excess"])]
        m.TINY = 0.0; q = m.run(f"{W}/dev"); m.TINY = 1e-9; o["ties left to floating point: trades, rows that differ"] = [int(q["traded"].sum()), int((np.abs(q["net"] - n) > .1).sum())]
        o["mean coin share of B; days all in dollars; days all in coins"] = [round(float(r["coin_share"].mean()), 3), int((r["coin_share"] < 1e-9).sum()), int((r["coin_share"] > 1 - 1e-9).sum())]
    else: o["mean ether share of A; days on ether, on bitcoin"] = [round(float(r["eth_share"].mean()), 3), int((r["eth_share"] > .99).sum()), int((r["eth_share"] < .01).sum())]
    out[k] = o; print("=====", k); [print("  ", a, "|", b) for a, b in o.items()]
json.dump(out, open(f"{ME}/practice.json", "w"), indent=1, default=str)
