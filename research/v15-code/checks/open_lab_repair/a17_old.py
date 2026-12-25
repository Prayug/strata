"""24 signs chosen in hindsight, one per quarter, traded when the first half hour moved: evaluated by the lab as it was before tonight, then read by the lab of tonight. SYNTHETIC noise."""
from lib import *
S = 1540; g = np.random.default_rng(12)
m = D.from_arrays(days(S, "2016-01-04"), {"SPY": bars_from(g.normal(0, 4e-4, (S, M)), g.normal(0, .004, S), 12)}, vix_prev=15 + 5 * g.random(S), label="SYNTHETIC noise 12")
b = m.symbols["SPY"]; q = lambda d: ((d.dates.astype("datetime64[M]").astype(int) - 552) // 3)
move = lambda d, sym: np.abs(d.symbols[sym].close[:, 29] / d.symbols[sym].open[:, 0] - 1) > 0.0008
gain = np.where(move(m, "SPY"), b.open[:, 330] / b.open[:, 30] - 1, 0)
SIGNS = [1 if gain[q(m) == k].sum() > 0 else -1 for k in range(24)]
@St.register_signal("regimes")
def f(d, sym, p):
    k = q(d); return np.where(move(d, sym), 30, -1), np.array([SIGNS[i] if 0 <= i < 24 else 1 for i in k])
RULE = {"symbol": "SPY", "entry": {"type": "custom", "name": "regimes"}, "exit": {"at": "15:00"}}
if sys.argv[1] == "write":
    r = reg("a17"); row = St.evaluate(RULE, m, registry=r, team="T", family="f"); print("written:", row["id"], round(row["metrics"]["mean_bp"], 2), {k: row["lookahead_check"].get(k) for k in ("passed", "reads_its_data", "fixed_pattern")})
else:
    r = Registry(f"{HERE}/reg/a17"); row = r.rows(family="f")[0]; ev = LB.evidence_from(r, "f", row["id"], {"stable": True})
    print("stored row read now:", LB.classify(ev), "|", ev.verdict_15["verdict"])
    r2 = reg("a17b"); row = St.evaluate(RULE, m, registry=r2, team="T", family="f"); ev = LB.evidence_from(r2, "f", row["id"], {"stable": True}); print("evaluated again now:", LB.classify(ev)[0], "|", ev.verdict_15["verdict"], "| fixed_pattern", row["lookahead_check"]["fixed_pattern"])
