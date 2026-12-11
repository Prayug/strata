# SYNTHETIC: a stop-loss trade as an engine 7.2.2 record stores it (exit_kind "on_time", no price_exit: the engine before 7.2.3 did not
# record the minute the stop's level was reached, though it also waited for every leg to trade before carrying a stop out).
from strata.plan import insight as I
t = {"id": 7, "entry_date": "2024-08-01", "exit_reason": "stop_loss", "exit_kind": "on_time", "exit_ts": 1722535980.0,
     "exit_requested_ts": 1722535980.0, "exit_delay_seconds": 0, "legs": [{"kind": "option", "strike": 575, "right": "P", "exit_age_seconds": 30}]}
print("exit_words      :", I.exit_words(t))
d = I.exit_detail(t)
print("exit_detail     :", {k: d.get(k) for k in ("kind", "label", "note", "late_price_exit")})
print("late_exit       :", I.late_exit(t))
rec = {"engine_version": "7.2.2", "plan": {"exits": {"stop_loss": {"percent": 200}, "time": {"clock": "15:45"}}, "costs": {"slippage_percent": 0, "slippage_dollars": 0}},
       "kind": "backtest", "status": "confirmed", "_trades": [t], "symbol": "SPY"}
from strata.plan import affected as A
print("stale reasons   :", A.engine_reasons(rec))
