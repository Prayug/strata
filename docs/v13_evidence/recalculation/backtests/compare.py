"""Trade-by-trade comparison of mine_<n>.parquet (independent reference) against strata_<n>_trades.json."""
import json, re, sys, datetime as dt
import polars as pl
OUT = "<scratch>/findings/recompute-backtests"
LEG = re.compile(r"(buy|sell) (\d+) (\S+) ([\d.]+) (call|put) @ ([\d.]+) -> ([\d.]+|\?|None|-)")

def strata(n):
    rows = []
    for t in json.load(open(f"{OUT}/strata_{n}_trades.json")):
        e = dt.datetime.fromisoformat(t["entry"]); x = dt.datetime.fromisoformat(t["exit"]) if t.get("exit") else None
        legs = [LEG.match(l).groups() for l in t["legs"]]
        rows.append({"date": e.date(), "s_entry_min": e.hour*60+e.minute, "s_exit_date": x.date() if x else None,
                     "s_exit_min": (x.hour*60+x.minute) if x else None, "s_pnl": t["pnl"], "s_kind": t.get("exit_kind"),
                     "s_reason": t.get("exit_reason"), "s_exp": dt.date.fromisoformat(legs[0][2]), "s_strike": float(legs[0][3]),
                     "s_efill": float(legs[0][5]), "s_xfill": float(legs[0][6]) if legs[0][6][0].isdigit() else None,
                     "s_strike2": float(legs[1][3]) if len(legs) > 1 else None,
                     "s_efill2": float(legs[1][5]) if len(legs) > 1 else None, "s_und": t.get("entry_underlying")})
    return pl.DataFrame(rows)

def main(n):
    m = pl.read_parquet(f"{OUT}/mine_{n}.parquet")
    s = strata(n)
    j = m.join(s, on="date", how="full", coalesce=True)
    only_m = j.filter(pl.col("s_pnl").is_null()); only_s = j.filter(pl.col("pnl").is_null())
    both = j.filter(pl.col("s_pnl").is_not_null() & pl.col("pnl").is_not_null())
    cols = [("strike", "s_strike"), ("expiration", "s_exp"), ("exit_date", "s_exit_date"), ("exit_min", "s_exit_min")]
    print(f"== plan {n}: mine {m.height}, strata {s.height}, both {both.height}, only mine {only_m.height}, only strata {only_s.height}")
    for c in only_m.iter_rows(named=True):
        print("  ONLY MINE", c["date"], c["occ"], "pnl", round(c["pnl"], 2), "kind", c["exit_kind"], "und", c["und_at_entry"])
    for c in only_s.iter_rows(named=True):
        print("  ONLY STRATA", c["date"], c["s_strike"], c["s_pnl"])
    bad = both.filter((pl.col("strike") != pl.col("s_strike")) | (pl.col("expiration") != pl.col("s_exp")) | (pl.col("exit_date") != pl.col("s_exit_date"))
                      | (pl.col("exit_min") != pl.col("s_exit_min")) | ((pl.col("entry_fill") - pl.col("s_efill")).abs() > 1e-3)
                      | ((pl.col("pnl") - pl.col("s_pnl")).abs() > 0.011))
    print("  disagreements among common trades:", bad.height)
    for c in bad.head(20).iter_rows(named=True):
        print("   ", c["date"], "mine", c["strike"], c["expiration"], c["exit_date"], c["exit_min"], round(c["entry_fill"], 4), round(c["exit_fill"], 4), round(c["pnl"], 2), c["exit_kind"],
              "| strata", c["s_strike"], c["s_exp"], c["s_exit_date"], c["s_exit_min"], c["s_efill"], c["s_xfill"], c["s_pnl"], c["s_kind"], "und", c["und_at_entry"], c["s_und"])
    if "strike2" in m.columns:
        b2 = both.filter(pl.col("strike2") != pl.col("s_strike2"))
        print("  second-leg strike disagreements:", b2.height)
    r = json.load(open(f"{OUT}/strata_{n}_result.json"))["figures"]
    print("  strata sum of trade pnl", round(s["s_pnl"].sum(), 2), "strata figures net_pnl", round(r["net_pnl"], 2), "mine", round(m["pnl"].sum(), 2))
    print("  strata dd", round(r["max_drawdown_dollars"], 2), round(r["max_drawdown_percent"], 4), "mine", json.load(open(f"{OUT}/mine_{n}_skips.json"))["summary"]["max_drawdown_dollars"])
    print("  strata comm/slip", round(r["commissions"], 2), round(r["slippage"], 2), "winners", r["winners"], "losers", r["losers"])
    return j

if __name__ == "__main__":
    for n in sys.argv[1:] or "123456":
        main(n)
