"""SYNTHETIC. Same-day daily loss limit, hand-computed: T1 long 100.25, T2 long 99.25; at the third bar's close (90) the open result is
(90-100.25)*20-2.25 + (90-99.25)*20-2.25 = -394.5 <= -300 -> both closed at 89.75: -214.5 and -194.5; later entries skipped."""
import sys; sys.path.insert(0, "<scratch>/code_w1/backend/tests")
from test_v13_futures_engine_cases import bars, plan, info, NQ
from strata.futures import engine
f = bars([(100, 100, 99, 99), (99, 99, 95, 95), (95, 95, 90, 90), (90, 91, 89, 90), (90, 120, 90, 120), (120, 120, 120, 120)])
p = plan(entry={"type": "every", "minutes": 5, "window": {"start": "09:30", "end": "10:00"}}, account={"max_open_trades": 2, "daily_loss_limit": 300})
o = engine.run(f, info(), NQ, p)
print(o["status"], [(t["entry_price"], t["exit_price"], t["exit_reason"], t["pnl"]) for t in o["conservative"]["trades"]], [(s["time"][11:16], s["reason"]) for s in o["conservative"]["skipped"]])
# zero trades / one trade / all losers figures
from strata.futures.engine import summarise
print("no trades:", {k: v for k, v in summarise({"trades": []}, p, NQ).items() if k in ("trades", "win_rate_percent", "profit_factor", "average_trade", "max_drawdown_dollars")})
one = engine.run(bars([(100, 101, 99, 100), (100, 100, 80, 80)]), info(), NQ, plan(exits={"stop": 10}))
print("one losing trade:", {k: v for k, v in one["figures"].items() if k in ("trades", "win_rate_percent", "profit_factor", "average_winner", "average_loser", "max_drawdown_dollars", "average_r")})
