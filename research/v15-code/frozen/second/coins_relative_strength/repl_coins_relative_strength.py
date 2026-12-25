"""Independent rebuild of the rule "coins_relative_strength" from its words (briefs/words/Q.txt) and the raw tables.

run(root, ext_splits=("dev",), judge=None) -> {"dates", "net", "bench", "traded", "trades", ...}

Tables: ext/part8/clean/<split>/cm_daily.parquet (date, asset, price, cap; the row of day D is the price at 00:00 UTC of D+1)
        ext/part1/clean/<split>/nyfed_effr.parquet (date, rate in percent)
Nothing in `root` itself is needed; it only shows where the folder `ext` lies.

My reading of the clock. Decision Monday 00:00 UTC knows the rows up to Sunday s. The trade is done at the price of row s+1, that is Tuesday
00:00 UTC, the first instant of the calendar day s+2. The row of the result dated D covers 00:00 UTC of D to 00:00 UTC of D+1, so the cost
of the trade and the first return of the new weights both stand in the row s+2 (a Tuesday). First row of the result: 2016-01-05.

Account: capital 1 before the trade, cost c = sum of rate x |target weight - weight drifted to|, the remaining (1 - c) is held in the
target weights. The account borrows nothing, so its weights drift with the prices alone; the interest is what cash would have earned.
"""
from pathlib import Path

import numpy as np
import polars as pl

TOP = 15                      # places on the list
MIN_LIST = 5                  # below this everything is in bitcoin
MIN_PRICES = 90               # prices up to and including row s
NRET = 60                     # daily returns for beta and for the test of doubles
DOUBLE = 0.99                 # correlation above which two rows are one coin
HORIZONS = (7, 14, 21, 28)
BETA_LO, BETA_HI = 0.2, 3.0
COST_COIN, COST_BTC = 60e-4, 40e-4
CARRY = 14                    # days a price that has ended is carried
FIRST_DECISION = np.datetime64("2016-01-04")   # a Monday; earlier days are history only
EXT_FALLBACK = Path("@V15_WORK@/ext")
DAY = np.timedelta64(1, "D")

# ---------------------------------------------------------------- which rows are one coin, which are promises to equal something else
CHAINS = {"eth", "eos", "trx", "omni", "avaxc", "avaxp", "avaxx", "sol", "bsc", "bnb", "matic", "pol", "base", "arb", "op", "algo",
          "near", "ton", "xlm", "xrp", "celo", "apt", "sui", "hbar", "neo", "waves", "vet", "ont", "icx", "ftm", "heco", "okc", "tron",
          "ethereum", "solana", "polygon", "arbitrum", "optimism", "statemint", "xtz", "kava", "klay", "zksync", "linea"}
SAME = {"avaxc": "avax", "avaxp": "avax", "avaxx": "avax"}
ORIGINALS = {"btc", "eth", "sol"}
PEGS = {
    # a currency
    "dai", "sai", "frax", "pax", "usdp", "ust", "ustc", "wust", "mim", "fei", "gho", "dola", "rsv", "xsgd", "xidr", "idrt", "bidr", "brz",
    "tryb", "cadc", "gyen", "jpyc", "cnht", "nzds", "bkrw", "ageur", "eurc", "eurt", "eurs", "eurcv", "float", "bean", "sbd", "nbt", "bitcny",
    # claims on treasury bills or money funds, quoted at or near one dollar
    "buidl", "ousg", "usyc", "ustb", "benji", "stbt", "tbill", "ustbl", "wtgxx", "jtrsy",
    # gold and silver
    "paxg", "xaut", "kau", "kag", "dgx", "pmgt", "cache", "gldt", "xaum",
    # another coin
    "wnxm", "btcb", "wbnb", "wtrx", "wavax", "savax", "wmatic", "stmatic", "maticx", "wftm", "whbar", "wbch", "wxrp", "wltc", "wdoge", "wzec",
    "cdai", "sdai", "adai", "stdot", "ldot", "stkaave", "stxtz", "bfbtc", "clbtc", "wstx", "slisbnb", "bnbx", "stapt", "stsui",
    # a share
    "tslax", "nvdax", "spyx", "qqqx", "aaplx", "googlx", "metax", "coinx", "hoodx", "mstrx", "crclx", "amznx"}


def coin_of(asset):
    """Name of the coin a row belongs to: the chain at the end of the name is cut off."""
    a = asset.lower()
    if a in SAME:
        return SAME[a]
    head, sep, tail = a.partition("_")
    if sep and tail.split(".")[0] in CHAINS:
        return SAME.get(head, head)
    return a


def is_peg(asset):
    for h in {coin_of(asset), asset.lower().split("_")[0].split(".")[0]}:
        if h in ORIGINALS:
            continue
        if h in PEGS or "usd" in h or h.startswith("eur") or h.endswith("eur") or h.startswith("xau"):
            return True
        if h.endswith(("btc", "eth", "sol")):
            return True
    return False


# ---------------------------------------------------------------- tables
def _ext(root, part, split, name):
    root = Path(root)
    for base in (root / "ext", root.parent / "ext", root.parent.parent / "ext", EXT_FALLBACK):
        p = base / part / "clean" / split / (name + ".parquet")
        if p.exists():
            return p
    raise FileNotFoundError(f"{part}/clean/{split}/{name}.parquet")


def load(root, ext_splits, last_day=None):
    """-> days [T], names [N] (0 = btc), price [T,N], value [T,N] (NaN = none), rate [T] (fraction a year), info"""
    d = pl.concat([pl.read_parquet(_ext(root, "part8", s, "cm_daily"), columns=["date", "asset", "price", "cap"]) for s in ext_splits])
    e = pl.concat([pl.read_parquet(_ext(root, "part1", s, "nyfed_effr"), columns=["date", "rate"]) for s in ext_splits])
    d = d.unique(subset=["date", "asset"], keep="first", maintain_order=True)
    if last_day is not None:                       # only for my own test that nothing looks ahead
        d = d.filter(pl.col("date") <= pl.lit(str(last_day)).str.to_date())
    assets = sorted(d["asset"].unique().to_list())
    pegs = [a for a in assets if is_peg(a)]
    rows = [a for a in assets if a not in set(pegs)]
    if "btc" not in rows:
        raise ValueError("no bitcoin in the table")
    names = ["btc"] + sorted({coin_of(a) for a in rows} - {"btc"})
    d0, d1 = d["date"].min(), d["date"].max()
    days = np.arange(np.datetime64(d0), np.datetime64(d1) + DAY, DAY)
    T, N = len(days), len(names)

    def column(a):
        x = d.filter(pl.col("asset") == a)
        i = (x["date"].to_numpy().astype("datetime64[D]") - days[0]).astype(int)
        p, c = np.full(T, np.nan), np.full(T, np.nan)
        p[i] = x["price"].cast(pl.Float64).fill_null(float("nan")).to_numpy()
        c[i] = x["cap"].cast(pl.Float64).fill_null(float("nan")).to_numpy()
        p[~(p > 0)] = np.nan
        c[~(c > 0)] = np.nan                       # a zero is not a value
        return p, c

    P, C = np.full((T, N), np.nan), np.full((T, N), np.nan)
    merged = {}
    for j, nm in enumerate(names):
        parts = {a: column(a) for a in rows if coin_of(a) == nm}
        total = parts.pop(nm, None)                # a row without a chain in its name is already the sum of its chains
        if parts:
            merged[nm] = sorted(parts) + (["(sum: " + nm + ")"] if total is not None else [])
            order = sorted(parts, key=lambda a: -np.nansum(parts[a][1]))
            stack = np.array([parts[a][1] for a in order])
            C[:, j] = np.where(np.isfinite(stack).any(axis=0), np.nansum(stack, axis=0), np.nan)
            P[:, j] = parts[order[0]][0]           # the price of the largest part
        if total is not None:
            p, c = total
            P[:, j] = np.where(np.isfinite(p), p, P[:, j])
            C[:, j] = np.where(np.isfinite(c), c, C[:, j])
    e = e.drop_nulls("rate").unique(subset=["date"], keep="first").sort("date")
    ed, er = e["date"].to_numpy().astype("datetime64[D]"), e["rate"].to_numpy() / 100.0
    k = np.searchsorted(ed, days, side="left") - 1  # last business day strictly before D
    rate = np.where(k >= 0, er[np.clip(k, 0, None)], np.nan)
    return days, names, P, C, rate, {"pegs": pegs, "merged": merged}


# ---------------------------------------------------------------- the list and the slots of one Monday
def decide(s, P, C):
    """s = index of the row of Sunday. -> (columns of the listed coins in order of size, their average signs, columns dropped as doubles)"""
    if s - 7 < 0 or s - NRET < 0:
        return [], np.array([]), []
    count = np.isfinite(P[: s + 1]).sum(axis=0)
    lp = np.log(P[s - NRET: s + 1])
    ret = np.diff(lp, axis=0)                      # rows s-59 .. s
    ok = (count >= MIN_PRICES) & np.isfinite(P[s]) & np.isfinite(C[s - 7]) & np.isfinite(ret).all(axis=0)
    ok[0] = False
    order = [j for j in np.argsort(np.where(ok, -np.where(ok, C[s - 7], 0.0), np.inf), kind="stable") if ok[j]]
    z = ret - ret.mean(axis=0)
    norm = np.sqrt((z * z).sum(axis=0))
    kept, doubles = [], []
    for j in order:
        same = False
        for m in kept + [0]:
            if norm[j] > 0 and norm[m] > 0 and (z[:, j] @ z[:, m]) / (norm[j] * norm[m]) > DOUBLE:
                same = True
                break
        if same:
            doubles.append(j)
            continue
        kept.append(j)
        if len(kept) == TOP:
            break
    b = z[:, 0]
    signs = []
    for j in kept:
        beta = min(max((z[:, j] @ b) / (b @ b), BETA_LO), BETA_HI)
        x = [np.log(P[s, j] / P[s - h, j]) - beta * np.log(P[s, 0] / P[s - h, 0]) for h in HORIZONS]
        signs.append(np.mean(np.sign(x)))
    return kept, np.array(signs), doubles


# ---------------------------------------------------------------- the account
def carry(P):
    """Last price carried for up to CARRY days."""
    Q = P.copy()
    age = np.zeros(P.shape[1], int)
    for t in range(1, len(P)):
        gone = ~np.isfinite(P[t])
        age = np.where(gone, age + 1, 0)
        use = gone & (age <= CARRY)
        Q[t, use] = Q[t - 1, use]
    return Q


def account(targets, Q, P, rate, first, names, days, log=None):
    """targets: {row of the trade: weights}. Returns (net, coin weight held, cost, sum held) for rows first .. end; first = first trade + 1."""
    T, N = Q.shape
    rates = np.full(N, COST_COIN)
    rates[0] = COST_BTC
    w = np.zeros(N)
    net, coins, cost, held = (np.zeros(T - first) for _ in range(4))
    missing = 0
    for t in range(first, T):
        c = 0.0
        if t - 1 in targets:                       # trade at the price of row t-1 = first instant of day t
            tgt = targets[t - 1].copy()
            for j in np.flatnonzero(tgt[1:] > 0) + 1:
                if not np.isfinite(P[t - 1, j]):   # nothing can be bought without a price: the slot stays in bitcoin
                    missing += 1
                    tgt[0] += tgt[j]
                    tgt[j] = 0.0
            change = tgt - w
            c = float(np.abs(change) @ rates)
            if log is not None:
                for j in np.flatnonzero(np.abs(change) > 1e-12):
                    log.append({"row": str(days[t - 1]), "asset": names[j], "from": float(w[j]), "to": float(tgt[j]),
                                "price": float(Q[t - 1, j]), "carried": bool(not np.isfinite(P[t - 1, j])),
                                "cost_bp": float(abs(change[j]) * rates[j] * 1e4)})
            w = tgt
        on = np.flatnonzero(w)
        r = np.zeros(N)
        r[on] = Q[t, on] / Q[t - 1, on] - 1.0
        lost = on[~np.isfinite(r[on])]             # held, without a price for longer than CARRY days: cannot happen with a weekly sale
        if len(lost):
            missing += len(lost)
            r[lost] = 0.0
        g = float(w @ r)
        k = t - first
        net[k] = (1.0 - c) * (1.0 + g) - 1.0 - rate[t] / 360.0 * w.sum()
        coins[k], cost[k], held[k] = w[1:].sum(), c, w.sum()
        w = w * (1.0 + r) / (1.0 + g)
    return net, coins, cost, held, missing


def run(root, ext_splits=("dev",), judge=None, last_day=None):
    days, names, P, C, rate, info = load(root, ext_splits, last_day)
    T, N = P.shape
    Q = carry(P)
    monday = max(FIRST_DECISION, days[0] + 8 * DAY)
    while (monday.astype("datetime64[D]").astype(int) + 3) % 7 != 0:     # 1970-01-01 was a Thursday
        monday += DAY
    rule, even, lists = {}, {}, []
    s = int((monday - days[0]).astype(int)) - 1
    first = s + 2
    while s + 1 < T:
        kept, sg, doubles = decide(s, P, C)
        w = np.zeros(N)
        q = np.zeros(N)                            # the yardstick's coins, summing to one; scaled below
        if len(kept) >= MIN_LIST:
            slot = 1.0 / len(kept)
            for j, x in zip(kept, sg):
                q[j] = slot
                if x > 0:
                    w[j] = slot
        w[0] = 1.0 - w[1:].sum()
        rule[s + 1], even[s + 1] = w, q
        lists.append({"decision": str(days[s] + DAY), "listed": [names[j] for j in kept], "sign": [float(x) for x in sg],
                      "doubles": [names[j] for j in doubles], "coins": float(w[1:].sum())})
        s += 7
    trades = []
    net, coins, cost, held, miss = account(rule, Q, P, rate, first, names, days, trades)
    dates = days[first:]
    j0, j1 = (dates[0], dates[-1]) if judge is None else (np.datetime64(judge[0]), np.datetime64(judge[1]))
    inside = (dates >= j0) & (dates <= j1)
    amount = float(coins[inside].mean())           # average weight outside bitcoin over the judged days
    for t in even:
        q = even[t] * amount
        q[0] = 1.0 - q[1:].sum()
        even[t] = q
    bnet, bcoins, bcost, _, bmiss = account(even, Q, P, rate, first, names, days)
    traded = np.zeros(len(dates), bool)
    traded[[t + 1 - first for t in rule if t + 1 < T]] = True
    return {"dates": dates, "net": net * 1e4, "bench": bnet * 1e4, "traded": traded, "trades": trades,
            "in_coins": coins > 0,   # days with any coin besides bitcoin; "traded" marks the days that begin with the weekly trade
            "coin_weight": coins, "cost": cost * 1e4, "bench_cost": bcost * 1e4, "amount": amount, "lists": lists,
            "missing": {"rule": miss, "bench": bmiss}, "pegs": info["pegs"], "merged": info["merged"], "names": names}


if __name__ == "__main__":
    import json
    import sys
    out = Path(sys.argv[1])
    r = run("@V15_WORK@/dev", tuple(sys.argv[2:]) or ("dev",))
    np.savez(out / "own_daily.npz", dates=r["dates"], net=r["net"], bench=r["bench"], traded=r["traded"], coin_weight=r["coin_weight"],
             cost=r["cost"], bench_cost=r["bench_cost"])
    (out / "own_lists.json").write_text(json.dumps(r["lists"]))
    (out / "own_trades.json").write_text(json.dumps(r["trades"]))
    n, b = r["net"], r["bench"]
    x = n - b
    yr = r["dates"].astype("datetime64[Y]").astype(int) + 1970
    summary = {"days": len(n), "first": str(r["dates"][0]), "last": str(r["dates"][-1]), "weekly_trades": int(r["traded"].sum()),
               "single_changes": len(r["trades"]), "mean_net_bp": n.mean(), "mean_bench_bp": b.mean(), "mean_excess_bp": x.mean(),
               "t_net": n.mean() / n.std(ddof=1) * len(n) ** .5, "t_excess": x.mean() / x.std(ddof=1) * len(n) ** .5,
               "amount_outside_bitcoin": r["amount"], "mean_cost_bp_day": r["cost"].mean(), "mean_bench_cost_bp_day": r["bench_cost"].mean(),
               "by_year_net_bench": {int(y): [n[yr == y].mean(), b[yr == y].mean()] for y in np.unique(yr)},
               "missing": r["missing"], "pegs": r["pegs"], "merged": r["merged"]}
    (out / "own_summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))
