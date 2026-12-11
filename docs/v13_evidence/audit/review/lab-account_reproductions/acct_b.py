"""SYNTHETIC. (a) overnight position under 24 h; (b) the iid refusal rule on histories whose dependence is in the SIZE of results."""
import numpy as np
from datetime import date, timedelta
from strata.account.simulate import simulate, compile_path
from strata.account.passrate import pass_rate
from strata.account.montecarlo import monte_carlo, dependence
from strata.account import tools as AT
import sys; sys.path.insert(0, "<scratch>/review/lab-account")
S = 50000
print("== (a) entered 15:30 on 03-03, closed 10:00 on 03-04, worst unrealised -700; an earlier trade lost 800 on 03-03; daily limit 1000 (fail)")
stored = [{"id": "a", "entry_time": "2025-03-03T15:30:00-05:00", "exit_time": "2025-03-04T10:00:00-05:00", "pnl": 200.0, "mae": -700.0, "mfe": 300.0, "legs": [{"kind": "option", "contracts": 1}]},
          {"id": "b", "entry_time": "2025-03-03T10:00:00-05:00", "exit_time": "2025-03-03T11:00:00-05:00", "pnl": -800.0, "mae": -800.0, "mfe": 0.0, "legs": [{"kind": "option", "contracts": 1}]}]
path = AT.trades_from_stored(stored)
o = simulate({"starting_balance": S, "daily_loss_limit": {"amount": 1000, "on_breach": "fail"}}, path)
print(" by hand: if the -700 came before the 03-03 close, 03-03 stood at -800-700 = -1500 and the account failed that day; if it came on 03-04 it did not. Not knowable from mae.")
print(" simulate:", {k: o.get(k) for k in ("decided", "status", "rule", "day", "balance")}, "| notes:", o["notes"], "| daily:", [(d["day"], d["day_result"]) for d in o["daily"]])

print("== (b) regime-switching sizes, independent signs: how often does `dependence` call it not material, and what does iid then report?")
def make(seed, n=500):
    rng = np.random.default_rng(seed); wild = False; pn = []
    for i in range(n):
        if rng.random() < (0.10 if wild else 0.03): wild = not wild   # calm spells ~33 days, wild spells ~10 days
        pn.append(float((1 if rng.random() < 0.55 else -1) * (900 if wild else 80)))
    return pn
from acct_a_helpers import tr
R9 = {"starting_balance": S, "profit_target": 1500, "drawdown": {"kind": "static", "amount": 2000}}
rows = []
for seed in range(30):
    pn = make(seed); path = [tr(str(date(2023, 1, 2) + timedelta(days=i)), x, min(0, x), max(0, x)) for i, x in enumerate(pn)]
    dep = dependence(compile_path(path)); a = np.abs(np.array(pn)); a = a - a.mean(); ac = float(a[:-1] @ a[1:] / (a @ a))
    rows.append((seed, dep["material"], round(ac, 2)))
nm = [r for r in rows if r[1] is False]
print(f" 'not material' in {len(nm)} of {len(rows)} histories; lag-1 autocorrelation of |pnl| in those: {[r[2] for r in nm][:12]}")
for seed, _, ac in nm[:4]:
    pn = make(seed); path = [tr(str(date(2023, 1, 2) + timedelta(days=i)), x, min(0, x), max(0, x)) for i, x in enumerate(pn)]
    mi = monte_carlo(R9, path, method="iid_trades", n_sims=3000, horizon_days=120, seed=3)
    mb = monte_carlo(R9, path, method="block_days", block_days=20, n_sims=3000, horizon_days=120, seed=3)
    hp = pass_rate(R9, path)
    f = lambda m: (m["conservative"]["pass_percent"], m["conservative"]["fail_percent"], m["conservative"]["censored_percent"], m["conservative"]["mean_trading_days_to_resolve"])
    print(f" seed {seed} |pnl| acf {ac}: iid_appropriate={mi.get('iid_appropriate')} iid (pass, fail, censored, days) {f(mi)} | block_days(20) {f(mb)} | historical pass {hp['conservative']['pass_rate_percent']} of {hp['conservative']['passed'] + hp['conservative']['failed']} resolved, median days {(hp.get('trading_days_to_pass') or {}).get('median')}")
