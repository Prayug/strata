"""Prints every figure this desk quotes, copied from the register (nothing is computed here but unit changes: bp a day times 3.65 is percent a year, simple sum). usage: v15run 80_tables.py"""
import json, v15kit as K
R = [r for r in K.rows() if r["team"] == "crypto-direction"]; ok = [r for r in R if r["status"] == "ok"]; last = {}
for r in ok:
    if r["kind"] != "diagnostic": last[(r["family"], r["spec_hash"])] = r
def chg(s, b): return json.dumps({k: v for k, v in s.items() if b.get(k, "-") != v}) if s != b else "PRIMARY"
def fam(f): return sorted([r for (g, _), r in last.items() if g == f], key=lambda r: r["kind"] != "primary")
print("evaluations:", {k: sum(r["kind"] == k for r in R) for k in ("primary", "variation", "diagnostic")}, "refused or failed:", len(R) - len(ok))
for f in ("crypto_eth_btc_relmom", "crypto_trend_ensemble", "crypto_clock", "crypto_weekend_fade"):
    rs = fam(f); base = rs[0]["spec"]; fp = {z["id"]: z["family_p"] for z in K.family_table(f, use="excess")}; fn = {z["id"]: z["family_p"] for z in K.family_table(f, use="net")}; print(f"\n=== {f}: {len(rs)} registered rules. bp of capital per calendar day; p one-sided")
    print("net | p | excess | p | se | family p of excess | of net | net at 20 bp | at 40 bp | years net>0 | Sharpe | hold | worst day | max drawdown (sum of bp) | bets | id | rule")
    for r in rs: m = r["metrics"]; y = m["by_year"].values(); print(" | ".join(str(z) for z in (round(m["per_day"], 2), m["net"]["p"], round(m["excess"], 2), m["exc"]["p"], round(m["exc"]["se"], 2), fp.get(r["id"]), fn.get(r["id"]), round(m["x2"], 2), round(m["x4"], 2), f"{sum(v[1] > 0 for v in y)}/{len(y)}", m["path"]["sharpe"], m["bench_path"]["sharpe"], round(m["path"]["worst_day"]), round(m["path"]["maxdd"]), m["bets"], r["id"], chg(r["spec"], base))))
print("\n=== eras, percent a year (simple), own words: excess = over the same coin (or pair) at the rule's whole-sample average exposure; own = at its average exposure inside the era")
for f, pick in (("crypto_trend_ensemble", lambda s: s["coin"] != "BTC+ETH" and s["vol_target"] == .4 and s["days"] == [5, 10, 20, 50, 100] and not s["short"] and not s["band"] and s["every"] == "day"), ("crypto_eth_btc_relmom", lambda s: s["signal"] == "beta_adjusted" and len(s["days"]) == 4 and s["every"] == "day")):
    for r in fam(f):
        if not pick(r["spec"]): continue
        e = r["metrics"]["extra"]; print(f, r["spec"].get("coin", "vol target " + str(r["spec"]["vol_target"])), "| mean exposure", e["mean_exposure"], "| turnover a day", e["turnover_per_day"], "| timing control", e["timing"], "| same volatility", e["volmatched"], "| excess at 40 bp", e["cost40_excess"], "| 80 bp excess % a year", e["cost80_excess_ann_pct"])
        for n in ("2011-2013", "2014-2017", "2018-2021", "2019-2021"):
            if e.get(n): z = e[n]; print("  ", n, "days", z["days"], "net", z["net_ann"], "excess", z["excess_ann"], "own", z["excess_own_exposure_ann"], "p", z["p_excess"], "Sharpe", z["sharpe"], "hold", z["sharpe_hold"], "| excess at 40 bp", z["cost40_excess_ann"])
        print("   share of all excess:", {n: e[n]["share_of_total_excess"] for n in ("bear 2013-15", "bear 2018", "crash 2020-03", "fall 2021") if e.get(n)}, "| without the best bear", e["without_best_bear"], "| without all four", e["without_all_bears"])
print("\n=== clock, per round trip"); [print(r["spec"]["coin"], r["spec"]["hold"], r["kind"], r.get("note", ""), {k: r["metrics"]["extra"].get(k) for k in ("round_trips", "hours_per_trip", "gross_per_trip_bp", "se_bp", "excess_per_trip_bp", "t_excess", "smallest_effect_seen_with_80pct_power_bp")}) for r in ok if r["family"] == "crypto_clock"]
print("\n=== weekend fade, per trade"); [print(chg(r["spec"], fam("crypto_weekend_fade")[0]["spec"]), c, {k: v for k, v in e.items() if k not in ("by_year", "win")}) for r in fam("crypto_weekend_fade") for c, e in r["metrics"]["extra"].items()]
print("\n=== diagnostics"); [print(r["family"][7:], r["id"][-8:], json.dumps({k: v for k, v in r["spec"].items() if fam(r["family"])[0]["spec"].get(k, "-") != v}), "| net", round(r["metrics"]["per_day"], 2), "p", r["metrics"]["net"]["p"], "| excess", round(r["metrics"]["excess"], 2), "p", r["metrics"]["exc"]["p"], "|", r["note"]) for r in ok if r["kind"] == "diagnostic"]
