"""The plans measured: one at-the-money same-day call, and sets of related configurations."""
C = {"id": "call", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 0}}
ZERO = {"commission_per_contract": 0, "slippage_percent": 0}


def bt(entry="09:35", exits=None, k=0, costs=None, legs=None, **kw):
    leg = dict(C, strike={"type": "atm", "strikes": k}) if k else C
    return {"kind": "backtest", "symbol": "SPY", "legs": legs or [leg], "entry": {"at": [entry]}, "exits": exits or {"time": "15:30"}, **({"costs": costs} if costs else {}), **kw}


BASE, SECOND = bt("09:35"), bt("10:00")
TIMES = ["09:35", "10:00", "10:30", "11:00", "13:00"]
EXITS = [{"time": "15:30"}, {"profit_target": {"percent": 50}, "stop_loss": {"percent": 50}, "time": "15:30"}]
SETS = {
    "mixed": [(f"{t} exits{i}", bt(t, x)) for t in TIMES for i, x in enumerate(EXITS)],                                      # half time-only, half with a target and a stop
    "timeonly": [(f"{t} to {x}", bt(t, {"time": x})) for t in TIMES for x in ("15:00", "15:45")],
    "costs": [(f"slip {s} comm {c}", bt("10:00", costs={"commission_per_contract": c, "slippage_percent": s})) for s in (0, 0.5, 1, 2, 3) for c in (0, 0.65)],
    "v13grid20": [(f"{t} atm{k:+d} exits{i}", bt(t, x, k)) for t in TIMES for k in (0, 1) for i, x in enumerate(EXITS)],
}
EXITS4 = [{"time": "15:30"}, {"profit_target": {"percent": 50}, "time": "15:30"}, {"profit_target": {"percent": 50}, "stop_loss": {"percent": 50}, "time": "15:30"},
          {"profit_target": {"percent": 100}, "stop_loss": {"percent": 30}, "time": "15:45"}]
SETS["grid100"] = [(f"{t} atm{k:+d} exits{i}", bt(t, x, k)) for t in TIMES for k in (-2, -1, 0, 1, 2) for i, x in enumerate(EXITS4)]  # the shape of V13's 100
