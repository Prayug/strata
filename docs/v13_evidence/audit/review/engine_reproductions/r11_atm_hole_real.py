"""REAL data (sandbox). At-the-money and percent-out-of-the-money entries on sessions where the underlying traded inside a hole of the
stored ladder (SPY 2025-04-10: stored 0DTE calls jump from 496 to 524; 2026-11-20; 2025-03-31)."""
import os
assert os.environ["STRATA_DATA_DIR"].startswith("/private/tmp/")
import polars as pl, numpy as np
from datetime import date
from strata.data.store import MarketStore
from strata.plan import backtest as B, schema as S
st = MarketStore()
idx = st.option_bar_index("SPY", dataset=st.option_dataset("SPY", "trade", None))
for d, right, strike in ((date(2025, 4, 10), "call", {"type": "atm"}), (date(2025, 4, 10), "put", {"type": "atm"}), (date(2026, 11, 20), "put", {"type": "atm"}), (date(2026, 11, 20), "call", {"type": "atm"}),
                         (date(2025, 3, 31), "call", {"type": "atm"}), (date(2025, 4, 10), "call", {"type": "percent_otm", "percent": 0.5})):
    lad = np.sort(np.unique(idx.filter((pl.col("date") == d) & (pl.col("expiration") == d) & (pl.col("right") == right[0].upper()))["strike"].to_numpy()))
    p = {"kind": "backtest", "symbol": "SPY", "period": {"start": d.isoformat(), "end": d.isoformat()}, "costs": {"commission_per_contract": 0, "slippage_percent": 0},
         "legs": [{"id": "x", "side": "buy", "right": right, "strike": strike, "expiration": {"days": 0}}],
         "entry": {"at": ["09:45", "10:15", "10:45", "11:15", "11:45", "12:15", "12:45", "13:15", "13:45", "14:15", "14:45", "15:15"], "max_open": 12}, "exits": {"time": "15:50"}}
    r = B.run(S.Backtest.model_validate(p), st)
    tr = r.get("_trades") or []
    rows = [(t["entry_time"][11:16], round(t["entry_spot"], 2), t["legs"][0]["strike"], round(abs(t["legs"][0]["strike"] - t["entry_spot"]), 2), round(t["pnl"], 2)) for t in tr]
    far = [x for x in rows if x[3] > 1.0]
    print(f"\n{d} {right} {strike}: status {r['status']}, {len(tr)} trades, net {sum(t['pnl'] for t in tr):.2f}; stored ladder {lad.min():g}-{lad.max():g}, gaps {[(float(a), float(b)) for a, b in zip(lad[:-1], lad[1:]) if b - a > 1.01][:4]}")
    print("   skips:", [(s['reason'][:70], s['count']) for s in (r.get('entries') or {}).get('skipped') or []])
    print("   (time, underlying, strike traded, distance, pnl) more than $1 from the money:", far)
    print("   failed checks:", [c["name"] for c in r["check"]["checks"] if not c["ok"]], "| notes:", [n[:160] for n in (r.get("notes") or [])][:3])
