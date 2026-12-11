"""Compare plans 7 and 8: reference (mine_7/8.parquet) against Strata trades."""
import json, re, datetime as dt
import polars as pl
O = "<scratch>/findings/recompute-backtests"
LEG = re.compile(r"(buy|sell) (\d+) (\S+) ([\d.]+) (call|put) @ ([\d.]+) -> (\S+)")
def strata(n):
    rows = []
    for t in json.load(open(f"{O}/strata_{n}_trades.json")):
        e = dt.datetime.fromisoformat(t["entry"]); x = dt.datetime.fromisoformat(t["exit"])
        g = LEG.match(t["legs"][0]).groups()
        rows.append({"date": e.date(), "entry_min": e.hour * 60 + e.minute, "s_exit_min": x.hour * 60 + x.minute, "s_units": t["units"], "s_pnl": t["pnl"],
                     "s_strike": float(g[3]), "s_qty": int(g[1]), "s_efill": float(g[5]), "s_x": g[6], "s_reason": t["exit_reason"], "s_kind": t.get("exit_kind")})
    return pl.DataFrame(rows)
for n, key in (("7", ["date"]), ("8", ["date", "entry_min"])):
    m = pl.read_parquet(f"{O}/mine_{n}.parquet"); s = strata(n)
    if n == "7": s = s.drop("entry_min")
    j = m.join(s, on=key, how="full", coalesce=True)
    print(f"== plan {n}: mine {m.height} strata {s.height}")
    print(j.filter(pl.col("s_pnl").is_null() | pl.col("pnl").is_null()).select([c for c in key + ["occ", "strike", "pnl", "s_strike", "s_pnl"] if c in j.columns]))
    both = j.filter(pl.col("s_pnl").is_not_null() & pl.col("pnl").is_not_null())
    bad = both.filter(((pl.col("pnl") - pl.col("s_pnl")).abs() > 0.011) | (pl.col("strike") != pl.col("s_strike")))
    print("  common", both.height, "disagree", bad.height)
    print(bad.head(15))
    r = json.load(open(f"{O}/strata_{n}_result.json"))
    f = r["figures"]
    print("  strata fig net", round(f["net_pnl"], 2), "sum trades", round(s["s_pnl"].sum(), 2), "dd", round(f["max_drawdown_dollars"], 2), "comm", round(f["commissions"], 2), "slip", round(f["slippage"], 2))
    print("  mine common net", round(both["pnl"].sum(), 2), "strata common", round(both["s_pnl"].sum(), 2))
    print("  skipped:", [(k["reason"][:90], k["count"], k["examples"]) for k in r["entries"]["skipped"]])
    print("  notes:", [x[:300] for x in r["notes"] if "download" in x or "strike" in x])
