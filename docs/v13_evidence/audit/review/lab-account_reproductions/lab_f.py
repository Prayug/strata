"""REAL option prices through the sandbox, DEVELOPMENT split only. options.run_plan: does the per-session vector hold every trade, inside the split?"""
import json, tempfile, numpy as np
from pathlib import Path
from strata.lab import options as LO, protocol as P, leaderboard as LB, stats as LS
from strata.lab.registry import Registry
from strata.plan.toolkit import Toolkit
from strata.core import calendar as cal
plans = json.loads(Path("<scratch>/lab_run/E1-options-directional/plans/f10_f30follow.json").read_text())
plan = plans[0]["plan"]
reg = Registry(Path(tempfile.mkdtemp(prefix="lab_f_")))
tk = Toolkit(results=reg.path / "plan_results")
row = LO.run_plan(plan, "development", registry=reg, team="review", family="opt-review", toolkit=tk)
m = row["metrics"]; rec = tk.results.load(m["result_id"]); trades = rec.get("_trades") or rec.get("trades") or []
start, end = LO.split_period("development"); days = [d.isoformat() for d in cal.trading_days(start, end)]
vec = np.asarray(reg.vector(row)[0], float)
print("plan:", plans[0]["name"], "| status", row["status"], "| trades", m["trades"], "| net_usd (vector sum)", round(m["net_usd"], 2), "| figures:", {k: v for k, v in (m.get("figures") or {}).items() if "pnl" in k or "net" in k or "trades" in k})
print("sum of trade pnl:", round(sum(float(t.get("pnl") or 0) for t in trades), 2), "| sessions in vector", vec.size, "| sessions with a trade", int((vec != 0).sum()), "| zero-filled sessions", int((vec == 0).sum()), "| NaN", int(np.isnan(vec).sum()))
keys = sorted(trades[0].keys()) if trades else []
print("trade keys:", keys[:30])
ed = [str(t.get("entry_time") or t.get("entry_date"))[:10] for t in trades]; xd = [str(t.get("exit_time") or "")[:10] for t in trades]
print("entries outside the split's days:", sum(d not in days for d in ed), "| exits after", end, ":", sum(x > end.isoformat() for x in xd if x), "| first entry", min(ed), "last", max(ed))
b = LS.bootstrap_mean(vec)
print("bootstrap_mean on the stored vector: 'trades' =", b["trades"], "(the plan made", m["trades"], "), mean", round(b["mean"], 3), "USD per SESSION (zeros counted), p", round(b["p_one_sided"], 4))
ev = LB.evidence_from(reg, "opt-review", row["id"], {"stable": True})
print("evidence_from:", {"dev_mean_bp": ev.dev_mean_bp, "dev_trades": ev.dev_trades, "dev_p": ev.dev_p, "dev_excess_p": ev.dev_excess_p}, "->", LB.classify(ev))
print("vector[1] ('in excess of drift') equals vector[0]:", bool(np.array_equal(reg.vector(row)[0], reg.vector(row)[1])))
# the 2x slippage stress is another spec hash: can a candidate's stress be run on validation?
c = reg.register_candidate("opt-review", LO.candidate_spec(plan), "review")
try:
    LO.run_plan(plan, "validation", registry=reg, team="review", family="opt-review", toolkit=type("T", (), {"tool_run_backtest": lambda s, p: (_ for _ in ()).throw(RuntimeError("stopped by the reviewer before the engine ran: no validation figure was computed")), "results": None})(), slippage_mult=2.0)
except Exception as e:
    print("validation at 2x slippage for the registered candidate:", type(e).__name__, str(e)[:200])
print("access log:", [(a["split"], a["outcome"], (a.get("reason") or "")[:60]) for a in reg.accesses()])
