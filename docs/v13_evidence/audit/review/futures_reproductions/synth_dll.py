"""SYNTHETIC bars. Daily loss limit with a trade carried from the day before; one-contract two-target; risk field."""
import sys; sys.path.insert(0, "<scratch>/code_w1/backend/tests")
from test_v13_futures_engine_cases import bars, plan, info, NQ, D1
from strata.futures import engine
# Day 1 (Tue): long 1 at 100.25; closes the day at 80 (open loss about -$405). Day 2: 80 -> 74 (a further -$120 only).
d1 = [(100, 101, 99, 100), (100, 100, 80, 80), (80, 81, 79, 80)]
d2 = [(80, 81, 79, 80), (80, 80, 74, 74), (74, 75, 73, 74), (74, 90, 74, 90)]
f = bars(d1, day2=d2)
p = plan(exits={"overnight": True}, weekdays=["tue"], account={"daily_loss_limit": 500})
out = engine.run(f, info(), NQ, p)
print("status", out["status"])
for t in out["conservative"]["trades"]:
    print({k: t[k] for k in ("entry_time", "exit_time", "exit_reason", "pnl", "trade_date")})
    print("  marks close", [round(m["close"], 2) for m in t["marks"]])
print("expected if the limit is a DAY's loss: day-2 loss at the 74 close is (74-80)*20 = -120, limit 500 not reached; trade runs to end of data at 90")
# one contract, two targets of half each
f2 = bars([(100, 101, 99, 100), (100, 112, 100, 111), (111, 125, 110, 124), (124, 124, 124, 124)])
p2 = plan(exits={"targets": [{"distance": 10, "fraction": 0.5}, {"distance": 20, "fraction": 0.5}]})
o2 = engine.run(f2, info(), NQ, p2)
t = o2["conservative"]["trades"][0]
print("1 contract, targets 50%@+10 and 50%@+20:", [(x["reason"], x["price"], x["contracts"]) for x in t["fills"]], "pnl", t["pnl"])
# risk field against the realised loss at the stop
f3 = bars([(100, 101, 99, 100), (100, 100, 80, 80), (80, 81, 79, 80)])
t = engine.run(f3, info(), NQ, plan(exits={"stop": 10}))["conservative"]["trades"][0]
print("stop trade: risk", t["risk"], "pnl", t["pnl"], "r", t["r"])
t = engine.run(f3, info(), NQ, plan(exits={"stop": 10}, size={"risk_dollars": 419}))["conservative"]
print("risk_dollars 419, a full stop loses 209.5 a contract -> 2 contracts fit; engine:", [x["contracts"] for x in t["trades"]], t["skipped"])
