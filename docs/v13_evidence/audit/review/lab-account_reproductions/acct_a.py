"""SYNTHETIC trade paths with hand-computed expectations for the account simulator."""
import json, math, numpy as np
from datetime import date, datetime, timedelta, timezone
from strata.account.simulate import simulate, compile_path
from strata.account.passrate import pass_rate
from strata.account.montecarlo import monte_carlo, dependence
from strata.account import tools as AT

def tr(day, pnl, mae=None, mfe=None, h0=14, h1=15, marks=None, contracts=1, exit_day=None):
    d = date.fromisoformat(day); x = date.fromisoformat(exit_day) if exit_day else d
    t = {"entry_time": datetime(d.year, d.month, d.day, h0, tzinfo=timezone.utc).isoformat(), "exit_time": datetime(x.year, x.month, x.day, h1, tzinfo=timezone.utc).isoformat(),
         "trade_date": day, "pnl": pnl, "costs": 0, "contracts": contracts}
    if mae is not None: t["mae"], t["mfe"] = mae, mfe
    if marks: t["marks"] = marks
    return t
def show(name, o, keys=("decided", "status", "rule", "day", "balance", "threshold", "trading_days")):
    print(name, {k: o.get(k) for k in keys}, {k: (o[k]["status"], o[k]["rule"], o[k]["day"]) if o.get(k) else None for k in ("conservative", "optimistic")} if not o.get("decided") else "")
S = 50000

print("== 1. trailing end-of-day: an intraday high must NOT raise the threshold; the closing balance does")
R = {"starting_balance": S, "drawdown": {"kind": "trailing_end_of_day", "amount": 2000}}
p = [tr("2025-03-03", 500, mae=-100, mfe=3000), tr("2025-03-04", -2400, mae=-2450, mfe=0)]
o = simulate(R, p); show(" EOD", o)   # by hand: close d1 50500 -> threshold 48500; d2 low 50500-2450=48050 <= 48500 -> fails d2 at 48500
o = simulate({**R, "drawdown": {"kind": "trailing_intraday", "amount": 2000}}, p[:1]); show(" intraday, same first trade", o)  # hand: high 53000 -> thr 51000; if high first, low 49900 fails; if low first, close 50500 <= 51000 fails too -> decided failed
print("== 2. stops_rising_at 0: the threshold locks at the starting balance")
R2 = {"starting_balance": S, "drawdown": {"kind": "trailing_end_of_day", "amount": 2000, "stops_rising_at": 0}}
p = [tr("2025-03-03", 1500), tr("2025-03-04", 1500), tr("2025-03-05", 1500), tr("2025-03-06", -2000, mae=-2000, mfe=0)]
o = simulate(R2, [{**t, "mae": min(0, t["pnl"]), "mfe": max(0, t["pnl"])} for t in p]); show(" lock", o); print("  daily thresholds:", [d["threshold"] for d in o["daily"]])  # hand: 49500, 50000 (capped), 50000, 50000; bal 54500-2000=52500 no fail
print("== 3. one day: target reached by trade 1, daily loss breached by trade 2 / and the reverse")
R3 = {"starting_balance": S, "profit_target": 3000, "daily_loss_limit": {"amount": 1000, "on_breach": "fail"}, "drawdown": {"kind": "static", "amount": 2500}}
show(" target then loss", simulate(R3, [tr("2025-03-03", 3000, 0, 3000, 14, 15), tr("2025-03-03", -1500, -1500, 0, 16, 17)]))   # hand: passed at first exit
show(" loss then target", simulate(R3, [tr("2025-03-03", -1500, -1500, 0, 14, 15), tr("2025-03-03", 4500, 0, 4500, 16, 17)]))   # hand: failed daily_loss_limit
show(" ONE trade: mae -1200 then closes +3000 (mae/mfe)", simulate(R3, [tr("2025-03-03", 3000, -1200, 3200)]))   # hand: unrealised -1200 breaches the 1000 limit: failed, whatever the order
show(" ONE trade: mae -900, +3000", simulate(R3, [tr("2025-03-03", 3000, -900, 3200)]))   # hand: passed
show(" ONE trade exit-only +3000 (path unknown)", simulate(R3, [tr("2025-03-03", 3000)]))   # hand: unknown -> not decided
print("== 4. consistency 50% and minimum days")
R4 = {"starting_balance": S, "profit_target": 3000, "consistency": {"max_day_percent": 50}, "min_trading_days": 2}
o = simulate(R4, [tr("2025-03-03", 2500), tr("2025-03-04", 600), tr("2025-03-05", 1900)]); show(" cons", o); print("  blocked:", o.get("target_reached_but_not_counted"))
# hand: d2 total 3100, best day 2500 > 1550 -> blocked; d3 total 5000, best 2500 <= 2500 -> passes on d3
print("== 5. degenerate inputs")
print(" zero trades:", simulate(R3, [])["status"], "| pass_rate:", pass_rate(R3, []).get("status"))
pr = pass_rate(R3, [tr("2025-03-03", -100, -100, 0)]); print(" one losing trade pass_rate:", pr["conservative"], pr["interval_95"])
pr = pass_rate(R3, [tr(str(date(2025, 3, 3) + timedelta(days=i)), -600, -600, 0) for i in range(30)]); print(" all losses:", pr["conservative"], pr["interval_95"])
pr = pass_rate(R3, [tr(str(date(2025, 3, 3) + timedelta(days=i)), 800, 0, 800) for i in range(30)]); print(" all wins:", pr["conservative"], pr["interval_95"])

print("== 6. naive loop against simulate(): random paths, static drawdown + target, mae/mfe = own result")
rng = np.random.default_rng(5); bad = 0
for k in range(300):
    n = int(rng.integers(1, 40)); pn = rng.choice([-700, -300, 250, 500, 900], n).astype(float)
    path = [tr(str(date(2025, 1, 6) + timedelta(days=i)), float(x), min(0.0, float(x)), max(0.0, float(x))) for i, x in enumerate(pn)]
    o = simulate({"starting_balance": S, "profit_target": 3000, "drawdown": {"kind": "static", "amount": 2000}}, path)
    bal, st = S, "unresolved"
    for x in pn:
        bal += x
        if bal <= S - 2000: st = "failed"; break
        if bal - S >= 3000: st = "passed"; break
    bad += (o["status"] != st) or not o["decided"]
print(" disagreements in 300 random paths:", bad)

print("== 7. Monte Carlo and max_calendar_days: a strategy that trades one day a week")
mond = [date(2024, 1, 1) + timedelta(days=7 * i) for i in range(100)]
wk = [tr(str(d), 300.0, 0.0, 300.0) for d in mond]   # +$300 every Monday, never a loss
R7 = {"starting_balance": S, "profit_target": 3000, "max_calendar_days": 30, "drawdown": {"kind": "static", "amount": 2000}}
h = pass_rate(R7, wk)
print(" by hand: 10 winning Mondays are needed = 64 calendar days > 30, so no account can pass")
print(" historical pass_rate:", h["conservative"]["pass_rate_percent"], h["failed_by_rule"])
m = monte_carlo(R7, wk, method="block_days", n_sims=500, horizon_days=250, seed=1)
print(" monte_carlo block_days: pass_percent", m["conservative"]["pass_percent"], "failed_by_rule", m["conservative"]["failed_by_rule"], "| assumptions:", [a for a in m["assumptions"] if "calendar" in a or "without trades" in a])
m = monte_carlo(R7, method="parametric", win_rate=0.999, avg_win=300, avg_loss=1, n_sims=500, seed=1)
print(" (parametric always trades every weekday: stated)")
R7b = {"starting_balance": S, "profit_target": 3000, "drawdown": {"kind": "static", "amount": 2000}, "fees": {"evaluation": {"amount": 150, "billing": "monthly"}}}
print(" simulate fees over the real calendar (64 days -> 3 monthly fees):", simulate(R7b, wk)["fees"])

print("== 8. a position held overnight for less than 24 hours (stored-backtest adapter)")
stored = [{"id": "a", "entry_time": "2025-03-03T15:30:00-05:00", "exit_time": "2025-03-04T10:00:00-05:00", "pnl": 200.0, "mae": -1500.0, "mfe": 300.0, "legs": [{"kind": "option", "contracts": 1}]},
          {"id": "b", "entry_time": "2025-03-03T10:00:00-05:00", "exit_time": "2025-03-03T11:00:00-05:00", "pnl": -800.0, "mae": -800.0, "mfe": 0.0, "legs": [{"kind": "option", "contracts": 1}]}]
path = AT.trades_from_stored(stored)
print(" trade_dates:", [(t["source_trade"], t["trade_date"]) for t in path])
o = simulate({"starting_balance": S, "daily_loss_limit": {"amount": 1000, "on_breach": "fail"}}, path)
show(" daily limit 1000 'fail'", o); print("  notes:", o["notes"], "| longer_than_a_day:", compile_path(path).longer_than_a_day, "| overlapping:", compile_path(path).overlapping)
# hand: on 03-03 the account realised -800 at 11:00 and from 15:30 carried an open position; if its -1500 low came before the 16:00 close the day was down 2300: unknowable from mae alone -> must be 'not decided' or flagged

print("== 9. the iid refusal rule against volatility clustering (dependence in size, not in sign)")
rng = np.random.default_rng(11); days = []; d = date(2023, 1, 2); pn = []
for i in range(400):
    wild = (i // 20) % 2 == 1                      # 20 calm days, 20 wild days, alternating
    pn.append(float(rng.choice([-1, 1]) * (1200 if wild else 60)))
path = [tr(str(date(2023, 1, 2) + timedelta(days=i)), x, min(0, x), max(0, x)) for i, x in enumerate(pn)]
dep = dependence(compile_path(path))
print(" dependence:", {k: dep[k] for k in ("daily_pnl_autocorrelation", "ljung_box", "runs_test", "material", "findings")})
a = np.abs(np.array(pn)); a = a - a.mean(); print(" lag-1 autocorrelation of |pnl| (not measured by the rule):", round(float(a[:-1] @ a[1:] / (a @ a)), 3))
R9 = {"starting_balance": S, "profit_target": 1500, "drawdown": {"kind": "static", "amount": 2500}}
mi = monte_carlo(R9, path, method="iid_trades", n_sims=2000, horizon_days=60, seed=3)
mb = monte_carlo(R9, path, method="block_days", block_days=20, n_sims=2000, horizon_days=60, seed=3)
hp = pass_rate(R9, path)
for nm, m in (("iid_trades", mi), ("block_days(20)", mb)):
    print(f" {nm}: status {m['status']} iid_appropriate {m.get('iid_appropriate')} ->", {k: m["conservative"][k] for k in ("pass_percent", "fail_percent", "censored_percent")} if m.get("conservative") else None, "| days to resolve", (m.get("conservative") or {}).get("mean_trading_days_to_resolve"))
print(" historical:", hp["conservative"], "| days to pass", (hp.get("trading_days_to_pass") or {}).get("median"))
