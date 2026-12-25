# writes this side's own figures (before the register is opened): own_<family>.npz, own_<family>_trades.csv, own_summary.json; also checks the calendar
import runpy, json, os, sys, datetime as dt, numpy as np, polars as pl
H = "@V15_WORK@/work/repl-B"; ROOT = "@V15_WORK@/dev"
mod = {f: runpy.run_path(f"{H}/repl_{f}.py") for f in ("month_end_rebalance", "expiry_settlement", "known_clock_book")}
core = mod["known_clock_book"]; t = core["Tables"](ROOT, ("dev",))
# calendar against the days that traded and against the exchange-day list (dates only)
mine = lambda a, b: {d for y in range(a.year, b.year + 1) for m in range(1, 13) for d in core["scheduled"](y, m) if a <= d <= b}
have = set(t.d.astype(object)); a, b = min(have), max(have); s = mine(a, b)
print("scheduled but closed:", sorted(map(str, s - have)), "| traded but not scheduled:", sorted(map(str, have - s)))
n = set(pl.read_parquet("@V15_WORK@/ext/part2/clean/nyse_sessions_2010_2026.parquet", columns=["date"])["date"].to_list())
s = mine(min(n), max(n)); print("2010-2026 list, scheduled but not listed:", sorted(map(str, s - n)), "| listed but not scheduled:", sorted(map(str, n - s)))
print("settlement days that are not a Friday, 1993-2026:", [str(core["settlement_day"](y, m)) for y in range(1993, 2027) for m in range(1, 13) if core["settlement_day"](y, m).weekday() != 4])
# the bond formula against a textbook case: yield unchanged for a year of 365.25/2 days earns half the coupon; +10 bp from 2% loses about 0.90
print("bond checks", core["bond_return"](.02, .02, 365.25 / 2 - 1e-9) - .01, core["bond_return"](.02, .021, 0))
def tstat(x): x = np.asarray(x); return float(x.mean() / x.std(ddof=1) * np.sqrt(len(x))) if len(x) > 2 else float("nan")
S = {}
for f, m in mod.items():
    for full in (False, True):
        r = m["run"](ROOT, ("dev",), full); k = f + (" (whole daily table)" if full else ""); u = r["traded"]; x = np.array([z["net_bp"] for z in r["trades"]]); yr = r["dates"].astype("datetime64[Y]").astype(int) + 1970
        S[k] = dict(first=str(r["dates"][0]), last=str(r["dates"][-1]), days=len(u), traded_days=int(u.sum()), trades=len(x), missing=r["missing"], net_per_day=r["net"].mean(), net_per_traded_day=r["net"][u].mean(), t_day=tstat(r["net"]), net_per_trade=x.mean(), t_trade=tstat(x),
                    share_won=float((x > 0).mean()), sum_net=r["net"].sum(), cost_per_trade=float(np.mean([z["cost_bp"] for z in r["trades"]])), sharpe_year=float(r["net"].mean() / r["net"].std(ddof=1) * np.sqrt(252)),
                    corr_with_spy=float(np.corrcoef(r["net"], r["bench"])[0, 1]), by_year={int(y): round(float(r["net"][yr == y].sum()), 1) for y in np.unique(yr)}, check_cost_at_trade=float(r["cost_at_trade"].sum() - r["cost"].sum()))
        tag = f"{H}/own_{f}" + ("_whole_table" if full else "")
        np.savez(tag + ".npz", **{q: r[q] for q in ("dates", "net", "bench", "traded", "gross", "cost", "cost_at_trade", "position")}); pl.DataFrame(r["trades"], infer_schema_length=None).write_csv(tag + "_trades.csv")
json.dump(S, open(f"{H}/own_summary.json", "w"), indent=1, default=float)
for k, v in S.items(): print("\n" + k); print({q: (round(z, 3) if isinstance(z, float) else z) for q, z in v.items() if q not in ("missing",)}, "missing", v["missing"][:4])
