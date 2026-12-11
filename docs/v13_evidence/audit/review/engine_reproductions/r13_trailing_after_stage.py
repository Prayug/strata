"""SYNTHETIC (hand quotes, bid = ask; engine-configuration path, adapted from tests/test_v13_fix_a_dollar_stop_after_stage.py).
4 calls bought at 1.00. 11:00: 1.50, the stage (+50% of premium) sells 2 (+100 realised). Trailing stop in dollars: activate 80 a unit,
trail 30 a unit. No unit ever gains 80 (the best is +50 at 11:00, +60 at 13:00), so by the per-unit-open meaning the commit gave the dollar
target and stop, the trailing stop is never armed. 12:00: 1.15 (the two units left are +15 each)."""
import tempfile
from datetime import date
from pathlib import Path
from strata.engine.engine import run_backtest
from tests.helpers import chain, make_store, write_minutes, write_options
D1 = date(2024, 3, 4)
def run(exits, marks):
    with tempfile.TemporaryDirectory() as tmp:
        st = make_store(Path(tmp))
        write_minutes(st, "TST", [D1], lambda d, i: 100.0)
        q = []
        for tm, px in marks:
            q += chain(tm, {(100, "C"): (px, px, 0.5)}, D1)
        write_options(st, "TST", D1, q)
        s = {"name": "long call", "symbol": "TST", "legs": [{"id": "c", "side": "buy", "right": "C", "dte": 0, "strike": {"method": "atm_offset", "value": 0}}],
             "entry": {"conditions": {"kind": "group", "op": "and", "children": [{"kind": "cond", "type": "entry_times", "params": {"times": "10:00"}}]}},
             "sizing": {"method": "fixed", "contracts": 4}, "exits": exits}
        res = run_backtest({"start": D1.isoformat(), "end": D1.isoformat(), "strategies": [s], "execution": {"commission_per_contract": 0}}, store=st)
        (t,) = res.trades
        return t
marks = [("10:00", 1.00), ("11:00", 1.50), ("12:00", 1.15), ("13:00", 1.60), ("15:30", 1.60)]
ts = {"enabled": True, "mode": "dollars", "activate": 80, "trail": 30}
off = {"profit_target": {"enabled": False}, "stop_loss": {"enabled": False}}
a = run({"stages": [{"name": "half", "profit_pct": 50, "close_pct": 50}], "trailing_stop": ts, **off}, marks)
b = run({"trailing_stop": ts, **off}, marks)
for lab, t in (("with the stage", a), ("without a stage (control)", b)):
    print(f"{lab}: exit {t['exit_reason']} at {t['exit_time'][11:16]}, pnl {t['pnl']:.2f}, stages {[(x['stage'], x['units']) for x in t['stage_exits']]}")
    for e in (t.get("exit_explain") or [])[:2]: print("     ", str(e.get("text"))[:200])
print("right with the stage: no trailing stop at 12:00 (no unit ever gained 80); the engine's own rule without a stage never arms it either")
