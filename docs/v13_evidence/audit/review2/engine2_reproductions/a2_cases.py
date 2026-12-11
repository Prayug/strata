"""SYNTHETIC fixtures (hand-chosen bid=ask quotes, one session). A2: the record of a late price exit."""
import sys, tempfile, json, os
from pathlib import Path
sys.path.insert(0, "<scratch>/code_c2/backend")
from tests.test_v13_fix5_engine_recorded_triggers import _run, SPREAD, _hm
from strata.core import calendar as cal
def hm(ts): return cal.to_et(int(ts) * 1_000_000_000).strftime("%H:%M") if ts else None
def show(name, t):
    pe = t.get("price_exit")
    print(f"--- {name}: exit_reason={t['exit_reason']} exit={_hm(t)} pnl={t['pnl']} kind={t.get('exit_kind')} requested={hm(t.get('exit_requested_ts'))}")
    if pe: print("   price_exit:", {k: (hm(v) if k.endswith('_ts') else v) for k, v in pe.items()})
    print("   why:", [e['text'] for e in (t.get('exit_explain') or [])])
TGT = {"enabled": True, "mode": "pct", "value": 50}
STP = {"enabled": True, "mode": "pct", "value": 100}
# S1: credit 0.40 (0.50 - 0.10). 11:00..11:20 short leg prints 0.25 each minute, long leg silent since 10:00 (last known 0.10):
# value 0.15, profit +25 = +62% >= target 50% on last known prices; the STOP (-40) is never met there.
# 11:21 both print: short 1.00, long 0.10: value 0.90, profit -50 = -125% <= stop -100%. Right record: a stop met and carried out at 11:21, on time.
m = [("10:00", {(100, "P"): 0.50, (95, "P"): 0.10})] + [(f"11:{i:02d}", {(100, "P"): 0.25}) for i in range(0, 21)] + [("11:21", {(100, "P"): 1.00, (95, "P"): 0.10}), ("15:30", {(100, "P"): 1.00, (95, "P"): 0.10})]
with tempfile.TemporaryDirectory() as d:
    show("S1 target met on last known prices, then a stop when the leg trades", _run(Path(d), SPREAD, m, {"profit_target": TGT, "stop_loss": STP}, slip=0.0))
# S2: stop met on last known prices from 11:00 (short 0.95 -> value 0.85, loss 45 >= 40); the long leg never prints again; time exit 15:00.
m = [("10:00", {(100, "P"): 0.50, (95, "P"): 0.10})] + [(f"{h}:{i:02d}", {(100, "P"): 0.95}) for h in (11, 12, 13, 14, 15) for i in range(0, 60) if (h, i) <= (15, 59)]
with tempfile.TemporaryDirectory() as d:
    show("S2 stop met on last known prices, leg never trades again, time exit 15:00", _run(Path(d), SPREAD, m, {"stop_loss": STP, "time_exit": {"enabled": True, "time": "15:00"}}, slip=0.0))
with tempfile.TemporaryDirectory() as d:
    show("S2b same, no time exit (held to expiration)", _run(Path(d), SPREAD, m, {"stop_loss": STP}, slip=0.0))
# S3: two legs stale at different times. 11:00 short prints 0.95 (long stale) -> met, waited [95 put]. Short stops printing after 11:00.
# 11:10 long prints 0.10 (short now stale, last 0.95): still met on last known, now waiting for the 100 put. 11:30 both print 0.95/0.10: carried out.
m = [("10:00", {(100, "P"): 0.50, (95, "P"): 0.10}), ("11:00", {(100, "P"): 0.95}), ("11:10", {(95, "P"): 0.10}), ("11:30", {(100, "P"): 0.95, (95, "P"): 0.10}), ("15:30", {(100, "P"): 0.95, (95, "P"): 0.10})]
with tempfile.TemporaryDirectory() as d:
    show("S3 two legs stale at different times", _run(Path(d), SPREAD, m, {"stop_loss": STP}, slip=0.0))
# S4: met, unmet, met again while waiting: 11:00 short 0.95 (met), 11:05 short 0.60 (value .50 loss 10: unmet), 11:10 short 0.95 (met), 11:20 both.
m = [("10:00", {(100, "P"): 0.50, (95, "P"): 0.10}), ("11:00", {(100, "P"): 0.95}), ("11:05", {(100, "P"): 0.60}), ("11:10", {(100, "P"): 0.95}), ("11:19", {(100, "P"): 0.95}),("11:20", {(100, "P"): 0.95, (95, "P"): 0.10}), ("15:30", {(100, "P"): 0.95, (95, "P"): 0.10})]
with tempfile.TemporaryDirectory() as d:
    show("S4 met 11:00, unmet 11:05, met 11:10, carried out 11:20 (right: condition 11:10)", _run(Path(d), SPREAD, m, {"stop_loss": STP}, slip=0.0))
# S5: exit on the session's last minutes: met on last known at 15:50, both print at 15:59
m = [("10:00", {(100, "P"): 0.50, (95, "P"): 0.10}), ("15:50", {(100, "P"): 0.95}), ("15:58", {(100, "P"): 0.95}), ("15:59", {(100, "P"): 0.95, (95, "P"): 0.10}), ("16:00", {(100, "P"): 0.95, (95, "P"): 0.10})]
with tempfile.TemporaryDirectory() as d:
    show("S5 carried out at 15:59/16:00", _run(Path(d), SPREAD, m, {"stop_loss": STP}, slip=0.0))
