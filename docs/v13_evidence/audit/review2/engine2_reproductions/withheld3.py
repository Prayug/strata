"""SYNTHETIC store of diff_fast_plain.py. The three random plans whose result the audit withheld: the trade it names, in full."""
import sys, json, tempfile, os
from pathlib import Path
sys.argv = [sys.argv[0], "0"]
sys.path.insert(0, "<scratch>/review2/engine2")
import diff_fast_plain as D
from strata.core import calendar as cal
def hm(ts): return cal.to_et(int(ts) * 1_000_000_000).strftime("%m-%d %H:%M") if ts else None
P = {24: ({"legs": [{"id": "l0", "side": "sell", "right": "call", "quantity": 1, "strike": {"type": "atm", "strikes": -2}, "expiration": {"sessions": 1}}, {"id": "l1", "side": "buy", "right": "put", "quantity": 2, "strike": {"type": "premium", "dollars": 0.8}, "expiration": {"days": 0}}], "entry": {"at": ["09:31", "10:00", "12:55"], "max_open": 1}, "exits": {"profit_target": {"dollars": 20}, "stop_loss": {"dollars": 30}, "hold_to_expiration": True}, "size": {"type": "premium_percent", "value": 60, "at_least_one": False}, "shares": 100}, 4),
     96: ({"legs": [{"id": "l0", "side": "buy", "right": "call", "quantity": 1, "strike": {"type": "fixed", "strike": 500}, "expiration": {"days": 0}}, {"id": "l1", "side": "sell", "right": "call", "quantity": 1, "strike": {"type": "from_leg", "leg": "l0", "strikes": 2}, "expiration": {"sessions": 1}}], "entry": {"at": ["13:30"], "max_open": 1}, "exits": {"stop_loss": {"percent": 200}, "hold_to_expiration": True}, "account": {"capital": 20000, "reinvest": False}, "costs": {"commission_per_contract": 0.7, "slippage_percent": 3, "slippage_dollars": 0.01}}, 2),
     140: ({"legs": [{"id": "l0", "side": "buy", "right": "put", "quantity": 1, "strike": {"type": "delta", "delta": 0.6}, "expiration": {"sessions": 1}}, {"id": "l1", "side": "buy", "right": "call", "quantity": 1, "strike": {"type": "from_leg", "leg": "l0", "points": 3}, "expiration": {"days": 0}}], "entry": {"at": ["12:55"], "max_open": 5}, "exits": {"stop_loss": {"dollars": 80}, "underlying_down": 0.2, "hold_to_expiration": True}, "account": {"capital": 300, "reinvest": True, "daily_loss_limit": 50}, "early_close": "keep_times"}, 3)}
with tempfile.TemporaryDirectory() as tmp:
    st = D.fx.build(Path(tmp), D.DAYS, D.spot, D.prints)
    for j, (raw, n) in P.items():
        p = D.fx.plan(period={"start": D.DAYS[0].isoformat(), "end": D.DAYS[-1].isoformat()}, **raw)
        rec = D.fx.run(st, p, real_audit=True)
        t = rec["_trades"][n - 1]
        print(f"=== plan {j} trade {n}: status {rec['status']}; entry {hm(t['entry_ts'])} exit {hm(t['exit_ts'])} reason {t['exit_reason']} kind {t.get('exit_kind')} requested {hm(t.get('exit_requested_ts'))} units {t.get('units')} pnl {t['pnl']} shares {t.get('shares')}")
        print("   entry_cash", t.get("entry_cash"), "entry_rec_cash", t.get("entry_rec_cash"), "trigger_premium", t.get("trigger_premium"), "entry_spot", t.get("entry_spot"), "exit_spot", t.get("exit_spot"))
        pe = t.get("price_exit")
        if pe: print("   price_exit:", {k: (hm(v) if k.endswith('_ts') else v) for k, v in pe.items()})
        print("   why:", [e['text'] for e in (t.get('exit_explain') or [])])
        for l in t["legs"]:
            print("   leg", {k: (hm(v) if k.endswith('_ts') and v else v) for k, v in l.items() if k in ("id", "kind", "qty", "strike", "right", "expiration", "entry_price", "entry_rec_price", "exit_price", "exit_reason", "exit_basis", "exit_print_ts", "exit_print", "exit_ts", "exit_rec_price", "entry_print_ts")})
        json.dump(t, open(f"<scratch>/review2/engine2/withheld_plan{j}_trade{n}.json", "w"), default=str, indent=1)
