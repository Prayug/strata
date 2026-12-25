"""1) cut every table at a midnight: the decision of that midnight must not change (no look-ahead). 2) plain-Python arithmetic for random days. 3) equity rebuilt from units and cash."""
import sys; sys.path.insert(0, "@V15_WORK@/work/repl-I")
import numpy as np, polars as pl, statistics as st, math, repl_crypto_trend_ensemble as T, repl_crypto_eth_btc_relmom as E
ROOT = "@V15_WORK@/dev"; rng = np.random.default_rng(5)
rt, re_ = T.run(ROOT), E.run(ROOT); print("missing", rt["missing"], re_["missing"], "records", len(rt["dates"]), len(re_["dates"]))
full = T._kraken; bit = pl.read_parquet(ROOT + "/btc_daily.parquet"); realread = pl.read_parquet
def cut(day):
    def k(name, splits):
        h, o, c, v = full(name, splits); m = h < 24 * day; return h[m], o[m], c[m], v[m]
    return k
def readcut(day): return lambda p, **kw: (realread(p, **kw).filter(pl.col("date").cast(pl.Int32) < day) if "btc_daily" in str(p) else realread(p, **kw))
worst = [0, 0]; skipped = [0, 0]
for r, mod, first, q, col in ((rt, T, 16071, 0, "w"), (re_, E, 16801, 1, "size")):
    for day in rng.choice(np.arange(first, 18990), 40, replace=False):
        mod._kraken = cut(day); T.pl.read_parquet = readcut(day)
        try:
            # rows before 2016 need Kraken only for later days: keep one Kraken bar after the cut date by letting the table end at the midnight itself
            x = mod.run(ROOT)["signal"]
        finally: mod._kraken = full; T.pl.read_parquet = realread
        a, b = np.flatnonzero(x["d"] == day), np.flatnonzero(r["signal"]["d"] == day)
        if len(a) == 0:
            skipped[q] += 1; continue
        dd = abs(x[col][a[0]] - r["signal"][col][b[0]])
        worst[q] = max(worst[q], dd if not np.isnan(dd) else 9)
print("largest change of a decision when everything after its midnight is removed (weight):", worst, "days skipped because the cut Kraken table ends more than a day earlier:", skipped)
# plain arithmetic
S = re_["signal"]; dev = 0
for i in rng.choice(np.flatnonzero(S["d"] >= 16801), 60, replace=False):
    e, b = [math.log(z) for z in S["P"][0][: i + 1]], [math.log(z) for z in S["P"][1][: i + 1]]
    x, y = [b[-k] - b[-k - 1] for k in range(1, 61)], [e[-k] - e[-k - 1] for k in range(1, 61)]
    mx, my = sum(x) / 60, sum(y) / 60; be = min(3, max(.2, sum((p - mx) * (q - my) for p, q in zip(x, y)) / sum((p - mx) ** 2 for p in x)))
    s = sum((1 if (e[-1] - e[-1 - k]) > be * (b[-1] - b[-1 - k]) else -1) for k in (7, 14, 21, 28)) / 4
    v = st.stdev([(q - be * p) / (1 + be) for p, q in zip(x[:30], y[:30])]) * math.sqrt(365); dev = max(dev, abs(s * min(1, .2 / v) - S["size"][i]))
print("pair size, plain arithmetic against vectorised, largest gap", dev)
S = rt["signal"]; dev = 0
for i in rng.choice(np.flatnonzero(S["d"] >= 16071), 60, replace=False):
    p = list(S["price"][: i + 1]); s = sum(p[-1] > sum(p[-k:]) / k for k in (5, 10, 20, 50, 100)) / 5; v = st.stdev([p[-k] / p[-k - 1] - 1 for k in range(1, 31)]) * math.sqrt(365); dev = max(dev, abs(s * min(1, .4 / v) - S["w"][i]))
print("trend weight, plain arithmetic against vectorised, largest gap", dev)
# units and cash
cash, u, eq = 1.0, np.zeros(2), []
tr = {t["date"]: t for t in re_["trades"]}; pos = {int(x): i for i, x in enumerate(re_["signal"]["d"])}; F = re_["signal"]["fill"]
for k, day in enumerate(re_["dates"]):
    p = F[:, pos[int(day)]]; V = cash + (u * p).sum(); eq.append(V); s, b = re_["size"][k], re_["beta"][k]; w = np.array([s / (1 + b), -s * b / (1 + b)]); new = w * V / p; cash -= ((new - u) * p).sum() + 1e-3 * (np.abs(new - u) * p).sum(); u = new
print("pair: equity from units and cash against compounded net, largest relative gap", np.max(np.abs(np.array(eq[1:]) / np.cumprod(1 + re_["net"] / 1e4)[:-1] - 1)))
