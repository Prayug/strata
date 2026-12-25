"""A pair whose legs each carry the same ordinary filter (a gap of at least 10 bp of their own symbol). Every price is there. SYNTHETIC."""
from lib import *
S = 1540; g = np.random.default_rng(2); common, night = g.normal(0, 4e-4, (S, M)), g.normal(.001, .004, S)
a, b = common + g.normal(0, 2e-4, (S, M)), common + g.normal(0, 2e-4, (S, M)); a[:, 31:330] += 6e-4 / 299 * (night > 1e-3)[:, None]; b[:, 31:330] -= 6e-4 / 299 * (night > 1e-3)[:, None]
m = D.from_arrays(days(S, "2016-01-04"), {"SPY": bars_from(a, night, 2), "QQQ": bars_from(b, night + g.normal(0, 5e-4, S), 3)}, vix_prev=15 + 5 * g.random(S), label="SYNTHETIC pair filter")
leg = lambda s, side: {"symbol": s, "entry": {"type": "time", "at": "10:01"}, "direction": side, "filters": [{"feature": "gap_bp", "min": 10}], "exit": {"at": "15:00"}}
r = reg("a11"); row = E15.evaluate_pair(leg("SPY", "long"), leg("QQQ", "short"), m, registry=r, team="T", family="f")
ev = LB.evidence_from(r, "f", row["id"], {"stable": True}); c = LB.classify(ev)
print("missing bars", int(sum(np.isnan(x.bars[3]).sum() for x in m.symbols.values())), "| trades", row["metrics"]["trades"], "not together", row["metrics"]["pair"]["not_together"], "mean", round(row["metrics"]["mean_bp"], 2), "placebo", row["metrics"]["report"]["placebo"]["p"])
print("CLASS", c, "\nVERDICT", ev.verdict_15["verdict"], ev.verdict_15["reasons"][:1])
