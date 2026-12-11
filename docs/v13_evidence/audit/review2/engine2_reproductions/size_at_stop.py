"""SYNTHETIC (hand-chosen bid=ask quotes, one session). Sizing by the loss at the stop (risk_basis "stop") against the level the stop
fires at since engine 7.2.3. Spread sold at 0.09 / 0.01 (recorded credit 0.08 = $8), $0.01 a share of slippage a fill, stop 100% of premium,
risk budget $600 a trade. The stop fires at 11:00 exactly AT its level (0.17 / 0.01: $16 to buy back at recorded prices, recorded loss $8).
Money lost per unit at the stop: received 6 (0.08 / 0.02 fills), paid 18 (0.18 / 0.00 fills) = $12."""
import sys, tempfile
from pathlib import Path
sys.path.insert(0, "<scratch>/code_c2/backend")
from tests.test_v13_fix5_engine_recorded_triggers import SPREAD, SPREAD_MARKS, D1, OFF, ENTRY, _hm
from strata.engine.engine import run_backtest
from tests.helpers import chain, make_store, write_minutes, write_options
def run(slip, budget=600):
    with tempfile.TemporaryDirectory() as d:
        st = make_store(Path(d))
        write_minutes(st, "TST", [D1], lambda d_, i: 100.0)
        q = []
        for tm, spec in SPREAD_MARKS:
            q += chain(tm, {k: (px, px, -0.3) for k, px in spec.items()}, D1)
        write_options(st, "TST", D1, q)
        s = {"name": "s", "symbol": "TST", "legs": SPREAD, "entry": ENTRY, "sizing": {"method": "risk_dollars", "dollars": budget, "risk_basis": "stop", "max_contracts": 100000},
             "exits": {**OFF, "stop_loss": {"enabled": True, "mode": "pct", "value": 100}}}
        res = run_backtest({"start": D1.isoformat(), "end": D1.isoformat(), "capital": {"initial_capital": 1_000_000}, "strategies": [s], "execution": {"commission_per_contract": 0, "slippage_per_contract": slip}}, store=st)
        for t in res.trades:
            print(f"slippage {slip}: units {t['units']} exit {t['exit_reason']} {_hm(t)} entry_cash/unit {t['entry_cash'] / t['units']:.2f} recorded premium/unit {t['trigger_premium'] / t['units']:.2f} pnl {t['pnl']:.2f} = {t['pnl'] / budget:.2f} x the ${budget} risk budget; level_pnl {t['price_exit']['level_pnl']}, beyond_level {t['price_exit'].get('beyond_level_dollars')}")
        if not res.trades: print(f"slippage {slip}: no trade", getattr(res, "skipped", None))
for slip in (0.0, 0.01, 0.03): run(slip)
