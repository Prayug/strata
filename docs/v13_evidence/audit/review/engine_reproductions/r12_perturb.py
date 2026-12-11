"""SYNTHETIC (hand-built store, not market data). Perturbing the future must not change an earlier decision.
Base: SPY flat at 505.40; calls 500..510 expiring that day print in the bar ending 10:00 (price 6 - (k-500)*0.5... by hand) and again
at 11:00. Plan: buy the at-the-money call at 10:00, sell at 11:00. Variants change only what happens AFTER the decision."""
import tempfile
from datetime import date
from pathlib import Path
from tests import fix_a_fixture as fx
MON = date(2024, 3, 4)
def base():
    p = [(MON, "10:00", k, "C", MON, round(6.0 - 0.5 * (k - 500), 2)) for k in range(500, 511)]
    p += [(MON, "11:00", k, "C", MON, round(6.5 - 0.5 * (k - 500), 2)) for k in range(500, 511)]
    return p
variants = {
 "base": base(),
 "a bar STARTING at 10:00 (ends 10:01) at 99.00 on the 505 call": base() + [(MON, "10:01", 505, "C", MON, 99.0)],
 "a bar starting 11:00 (ends 11:01) at 0.01 on the 505 call": base() + [(MON, "11:01", 505, "C", MON, 0.01)],
 "every print after 11:00 doubled / new prints at 15:00": base() + [(MON, "15:00", k, "C", MON, 50.0) for k in range(500, 511)],
 "a 505.5 call that prints ONLY at 15:00 (so it is in the session's index)": base() + [(MON, "15:00", 505.5, "C", MON, 0.05)],
 "a 506 PUT ladder printing only at 15:00": base() + [(MON, "15:00", k, "P", MON, 1.0) for k in range(500, 511)],
}
for name, prints in variants.items():
    with tempfile.TemporaryDirectory() as tmp:
        st = fx.build(Path(tmp), [MON], lambda d, i: 505.40, prints)
        leg = {"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 0}}
        rec = fx.run(st, fx.plan(legs=[leg], entry={"at": ["10:00"]}, exits={"time": "11:00"}), real_audit=True)
        tr = rec.get("_trades") or []
        print(f"{name:75s} -> {rec['status']}, trades {[(t['legs'][0]['strike'], t['legs'][0]['entry_price'], t['legs'][0]['exit_price'], round(t['pnl'], 2)) for t in tr]}, skips {[(s['reason'][:60], s['count']) for s in (rec.get('entries') or {}).get('skipped') or []]}")
print("right in every row: one trade, the 505 call, in at 3.50, out at 4.00, +50.00")
