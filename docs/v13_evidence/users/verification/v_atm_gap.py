"""ATM legs whose traded strike is more than half a dollar from the spot (SPY lists $1 strikes near the money): a nearer strike existed."""
import sys
from vlib import result
for rid in sys.argv[1:]:
    r = result(rid); bad = []
    for t in r["_trades"]:
        for L in t["legs"]:
            if abs(L["strike"] - t["entry_spot"]) > 0.5 + 1e-9: bad.append((t["entry_date"], L["right"], L["strike"], t["entry_spot"], round(t["pnl"], 2)))
    print(rid, len(r["_trades"]), "trades; strike > $0.50 from spot:", bad)
