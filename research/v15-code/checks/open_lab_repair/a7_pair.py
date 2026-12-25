"""An ordinary relative-strength pair: long the stronger of SPY and QQQ after the first half hour, short the weaker, every session. Its sides change from day to day. SYNTHETIC."""
from lib import *
S = 1540
def market(seed, k):
    g = np.random.default_rng(seed); common = g.normal(0, 4e-4, (S, M)); a, b = common + g.normal(0, 2e-4, (S, M)), common + g.normal(0, 2e-4, (S, M))
    lead = np.sign((a - b)[:, :30].sum(axis=1))[:, None]
    a[:, 31:330] += lead * k * 1e-4 / 299; b[:, 31:330] -= lead * k * 1e-4 / 299  # who leads after half an hour goes on leading
    return D.from_arrays(days(S, "2016-01-04"), {"SPY": bars_from(a, g.normal(0, .004, S), seed), "QQQ": bars_from(b, g.normal(0, .004, S), seed + 1)}, vix_prev=15 + 5 * g.random(S), label=f"SYNTHETIC pair {seed}")
leg = lambda s, o: {"symbol": s, "other": o, "entry": {"type": "time", "at": "10:01"}, "direction": "follow", "signal": "rel_strength", "signal_minutes": 30, "exit": {"at": "15:00"}}
m = market(1, 4)
r = reg("a7")
row = E15.evaluate_pair(leg("SPY", "QQQ"), leg("QQQ", "SPY"), m, registry=r, team="T", family="f")
ev = LB.evidence_from(r, "f", row["id"], {"stable": True}); c = LB.classify(ev)
v, mask = P.view(m, "development", "research"); one_leg = St.run(St.normalise(leg("SPY", "QQQ")), v, mask, _via=St._EVALUATOR)["ex"]["direction"][mask]
print("trades", row["metrics"]["trades"], "SPY long on", int((one_leg > 0).sum()), "short on", int((one_leg < 0).sum()), "| same_every_session", row["metrics"].get("same_every_session"), "| mean", round(row["metrics"]["mean_bp"], 2), "excess", round(row["metrics"]["excess_mean_bp"], 2),
      "excess p", row["metrics"]["report"]["excess"]["p_one_sided"], "placebo p", row["metrics"]["report"]["placebo"]["p"])
print("CLASS", c, "\nVERDICT", ev.verdict_15["verdict"], ev.verdict_15["reasons"], "\nmay go to the holdout:", LB.validation_passed(ev)[1][:1])
