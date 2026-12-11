"""REAL data (sandbox review-engine). Sessions whose stored 0DTE ladder has a hole: a plan asking for a FIXED strike inside the hole."""
import os
assert os.environ["STRATA_DATA_DIR"].startswith("/private/tmp/")
import polars as pl, numpy as np
from datetime import date
from strata.data.store import MarketStore
from strata.plan import backtest as B, schema as S
st = MarketStore()
idx = st.option_bar_index("SPY", dataset=st.option_dataset("SPY", "trade", None))
for d, right, k_ask in ((date(2026, 3, 19), "put", 652), (date(2026, 3, 19), "put", 653), (date(2025, 12, 4), "call", 702), (date(2026, 11, 20), "put", 688), (date(2026, 11, 20), "put", 687)):
    lad = np.sort(idx.filter((pl.col("date") == d) & (pl.col("expiration") == d) & (pl.col("right") == right[0].upper()))["strike"].to_numpy())
    near = lad[(lad > k_ask - 8) & (lad < k_ask + 8)]
    for at in ("10:00", "12:00", "14:00"):
        p = {"kind": "backtest", "symbol": "SPY", "period": {"start": d.isoformat(), "end": d.isoformat()}, "costs": {"commission_per_contract": 0, "slippage_percent": 0},
             "legs": [{"id": "x", "side": "buy", "right": right, "strike": {"type": "fixed", "strike": k_ask}, "expiration": {"days": 0}}], "entry": {"at": [at]}, "exits": {"time": "15:30"}}
        r = B.run(S.Backtest.model_validate(p), st)
        tr = r.get("_trades") or []
        print(f"{d} {right} fixed {k_ask} at {at}: stored strikes near it {near.tolist()} -> status {r['status']}, traded strike {[t['legs'][0]['strike'] for t in tr]}, pnl {[round(t['pnl'], 2) for t in tr]}, "
              f"skips {[(s['reason'][:60], s['count']) for s in (r.get('entries') or {}).get('skipped') or []]}")
