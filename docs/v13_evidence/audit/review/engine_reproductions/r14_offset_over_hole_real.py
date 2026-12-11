"""REAL data (sandbox). "N strikes below the money" counted across a hole of the stored ladder (SPY 2026-11-20 puts: 685, 690, 695, then $1 steps)."""
import os
assert os.environ["STRATA_DATA_DIR"].startswith("/private/tmp/")
import polars as pl, numpy as np
from datetime import date
from strata.data.store import MarketStore
from strata.plan import backtest as B, schema as S
st = MarketStore(); d = date(2026, 11, 20)
idx = st.option_bar_index("SPY", dataset=st.option_dataset("SPY", "trade", None))
lad = np.sort(np.unique(idx.filter((pl.col("date") == d) & (pl.col("expiration") == d) & (pl.col("right") == "P"))["strike"].to_numpy()))
print("stored put strikes up to 700:", lad[lad <= 700].tolist())
for n in (-8, -12, -16):
    p = {"kind": "backtest", "symbol": "SPY", "period": {"start": d.isoformat(), "end": d.isoformat()}, "costs": {"commission_per_contract": 0, "slippage_percent": 0},
         "legs": [{"id": "x", "side": "sell", "right": "put", "strike": {"type": "atm", "strikes": n}, "expiration": {"days": 0}}],
         "entry": {"at": ["09:45", "10:15", "10:45", "11:15", "11:45", "12:15", "12:45", "13:15", "13:45", "14:15"], "max_open": 12}, "exits": {"time": "15:50"}}
    r = B.run(S.Backtest.model_validate(p), st)
    rows = []
    for t in r.get("_trades") or []:
        spot, k = t["entry_spot"], t["legs"][0]["strike"]
        atm = float(lad[int(np.argmin(np.abs(lad - spot)))])
        rows.append((t["entry_time"][11:16], round(spot, 2), atm, k, atm - k))
    wrong = [x for x in rows if abs(x[4] - (-n)) > 1e-9]
    print(f"{n} strikes: status {r['status']}, {len(rows)} trades; (time, underlying, stored strike nearest, strike sold, dollars below) where the distance is not {-n} dollars: {wrong}")
    print("    skips:", [(s['reason'][:60], s['count']) for s in (r.get('entries') or {}).get('skipped') or []])
