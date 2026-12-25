"""Checks of my own two files, before the first implementation is opened. The later years used here are MADE UP (random walk with holes): they prove the program runs, nothing else.
1 later years join and leave the development rows unchanged; 2 no look-ahead; 3 a plain ledger in dollars, written differently, gives the same rows."""
import importlib.util, os, bisect, datetime as dt
import numpy as np, polars as pl
W = "@V15_WORK@"; ME = f"{W}/work/repl-P"; REAL = f"{W}/ext/part1/clean/dev"
def load(name):
    sp = importlib.util.spec_from_file_location(name, f"{ME}/{name}.py"); m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m
mods = {"B": load("repl_crypto_rotation_defensive"), "A": load("repl_crypto_rotation")}
FAKE = f"{ME}/fake"; rng = np.random.default_rng(7)
raw = {c: pl.read_parquet(f"{REAL}/kraken_spot_{c}USD_1h.parquet") for c in ("ETH", "BTC")}
def put(folder, split, coin, t):
    d = f"{FAKE}/{folder}/ext/part1/clean/{split}"; os.makedirs(d, exist_ok=True); os.makedirs(f"{FAKE}/{folder}/dev", exist_ok=True); t.write_parquet(f"{d}/kraken_spot_{coin}USD_1h.parquet")
def walk(coin, a, z, p0, unit):
    s = np.arange(int(np.datetime64(a, "s").astype(int)), int(np.datetime64(z, "s").astype(int)), 3600); r = rng.normal(0, .008, len(s)); cl = p0 * np.exp(np.cumsum(r)); op = np.r_[p0, cl[:-1]] * np.exp(rng.normal(0, .0005, len(s)))
    k = rng.random(len(s)) > .02; k[-1] = True
    return pl.DataFrame({"ts": s[k] * (10**6 if unit == "us" else 10**9), "open": op[k], "high": np.maximum(op, cl)[k], "low": np.minimum(op, cl)[k], "close": cl[k], "volume": np.ones(k.sum()), "trades": np.ones(k.sum(), dtype=np.int64)}).with_columns(pl.col("ts").cast(pl.Datetime(unit, "UTC")))
for c in raw:
    v = walk(c, "2022-01-01", "2025-01-01", raw[c]["close"][-1], "us"); f = walk(c, "2025-01-01", "2026-10-01", v["close"][-1], "ns")
    put("later", "dev", c, raw[c]); put("later", "val", c, v); put("later", "final", c, f)
base = {k: m.run(f"{W}/dev") for k, m in mods.items()}
D = lambda x: str(np.asarray(x).astype("datetime64[D]"))
for k, m in mods.items():
    b = base[k]; n = len(b["dates"])
    for sp in (("dev",), ("dev", "val"), ("dev", "val", "final"), ("val", "dev")):
        r = m.run(f"{FAKE}/later/dev", sp); same = max(np.abs(r[x][:n].astype(float) - b[x].astype(float)).max() for x in ("dates", "net", "bench", "traded"))
        print(k, "splits", sp, "rows", len(r["dates"]), D(r["dates"][0]), D(r["dates"][-1]), "trades", len(r["trades"]), "largest change of a development row", same, "finite", bool(np.isfinite(r["net"]).all() and np.isfinite(r["bench"]).all()))
    r = m.run(f"{FAKE}/later/dev", ("val",)); print(k, "val alone (history inside val only): first row", D(r["dates"][0]), "last", D(r["dates"][-1]))
    r = m.run(f"{FAKE}/later/dev", ("dev", "val"), start="2022-01-01"); print(k, "fresh account in 2022: first row", D(r["dates"][0]), "rows", len(r["dates"]))
    # 2 no look-ahead: everything from the cut on is replaced by nonsense; all rows whose exit is before the cut must stay, and the decision of the cut day too
    for cut in ("2017-03-10T01:00:00", "2019-06-15T01:00:00", "2021-05-19T01:00:00"):
        cs = int(np.datetime64(cut, "s").astype(int)); day = cs // 86400
        for c in raw:
            t = raw[c]; s = t["ts"].dt.epoch("s").to_numpy(); z = np.where(s >= cs, np.exp(rng.normal(0, .3, len(s))), 1.0)
            put("cut", "dev", c, t.with_columns(pl.Series("open", t["open"].to_numpy() * z), pl.Series("close", t["close"].to_numpy() * z)))
        r = m.run(f"{FAKE}/cut/dev"); q = b["dates"] < day - 1; q2 = b["dates"] <= day
        print(k, "cut", cut, "rows before", int(q.sum()), "max change net", np.abs(r["net"][q] - b["net"][q]).max(), "bench", np.abs(r["bench"][q] - b["bench"][q]).max(), "decisions to the cut day the same", bool((r["traded"][q2] == b["traded"][q2]).all()), "| later rows differ", int((np.abs(r["net"][~q2] - b["net"][~q2]) > 1).sum()))
# 3 a plain ledger with python floats and bisect, dollars and coins, written without looking at the arrays above
H = 3600; T = {c: raw[c]["ts"].dt.epoch("s").to_list() for c in raw}; O = {c: raw[c]["open"].to_list() for c in raw}; C = {c: raw[c]["close"].to_list() for c in raw}
sec = lambda d: int(dt.datetime(d.year, d.month, d.day, tzinfo=dt.timezone.utc).timestamp())
def midnight(c, d): return C[c][bisect.bisect_left(T[c], sec(d)) - 1]
def one(c, d): return O[c][bisect.bisect_left(T[c], sec(d) + H)]
def buy_sell(acct, px, tgt, c):
    """exact solution by trying the four sign cases of selling or buying each coin"""
    tot = acct["usd"] + sum(acct[k] * px[k] for k in px); best = None
    for se in (1, -1):
        for sb in (1, -1):
            sg = {"ETH": se, "BTC": sb}; left = (tot + c * sum(sg[k] * acct[k] * px[k] for k in px)) / (1 + c * sum(sg[k] * tgt[k] for k in px))
            if all(sg[k] * (tgt[k] * left - acct[k] * px[k]) >= -1e-9 * tot for k in px): best = left
    return {"ETH": tgt["ETH"] * best / px["ETH"], "BTC": tgt["BTC"] * best / px["BTC"], "usd": (1 - tgt["ETH"] - tgt["BTC"]) * best}
def ledger(rule, c=0.004):
    d = dt.date(2016, 1, 1); acct = {"ETH": 0.0, "BTC": 0.0, "usd": 1000.0}; res = []; holds = None; one_day = dt.timedelta(1)
    while d <= dt.date(2021, 12, 30):
        P = {k: [midnight(k, d - dt.timedelta(j)) for j in range(61)] for k in ("ETH", "BTC")}
        ry = [P["ETH"][j] / P["ETH"][j + 1] - 1 for j in range(60)]; rx = [P["BTC"][j] / P["BTC"][j + 1] - 1 for j in range(60)]
        mx, my = sum(rx) / 60, sum(ry) / 60; b = sum((x - mx) * (y - my) for x, y in zip(rx, ry)) / sum((x - mx) ** 2 for x in rx); b = min(3.0, max(0.2, b))
        plus = minus = up = 0
        for k in (7, 14, 21, 28):
            e, z = P["ETH"][0] / P["ETH"][k] - 1, P["BTC"][0] / P["BTC"][k] - 1; plus += e - b * z > 0; minus += e - b * z < 0; up += e + z > 0
        px = {k: one(k, d) for k in ("ETH", "BTC")}; nx = {k: one(k, d + one_day) for k in ("ETH", "BTC")}; v0 = acct["usd"] + sum(acct[k] * px[k] for k in px); tr = False
        if rule == "A":
            want = "ETH" if plus > minus else "BTC" if minus > plus else (holds or "both")
            if want != holds: acct = buy_sell(acct, px, {"ETH": 0.5, "BTC": 0.5} if want == "both" else {k: float(k == want) for k in px}, c); holds = want; tr = True
        else:
            m = {k: acct[k] * P[k][0] for k in px}; tot = acct["usd"] + sum(m.values()); e = up / 4 * (0.5 + 0.5 * (plus - minus) / 4); w = {"ETH": e, "BTC": up / 4 - e}
            if (abs(w["ETH"] - m["ETH"] / tot) + abs(w["BTC"] - m["BTC"] / tot) + abs(1 - up / 4 - acct["usd"] / tot)) / 2 >= 0.25 - 1e-9: acct = buy_sell(acct, px, w, c); tr = True
        res.append((((acct["usd"] + sum(acct[k] * nx[k] for k in nx)) / v0 - 1) * 1e4, tr)); d += one_day
    return np.array([x[0] for x in res]), np.array([x[1] for x in res])
for k in ("A", "B"):
    x, tr = ledger(k); print(k, "plain ledger: rows", len(x), "largest difference bp", float(np.abs(x - base[k]["net"]).max()), "trade days that differ", int((tr != base[k]["traded"]).sum()))
