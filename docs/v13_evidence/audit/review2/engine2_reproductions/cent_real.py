"""REAL data (sandbox, read only). Every stored official close of SPY, QQQ, IWM: market.cent_close against the audit's own rule
(plan/audit.py line 281, copied here as written), and how many closes are NOT cent prices after the snap (settlement would then be
rounded to a cent that was never recorded)."""
import sys, os
sys.path.insert(0, "<scratch>/code_c2/backend")
import numpy as np
from pathlib import Path
from strata.data.store import MarketStore
from strata.engine.market import cent_close
st = MarketStore(Path(os.environ["STRATA_DATA_DIR"]) / "market")
aud = lambda v: round(v, 2) if abs(v - round(v, 2)) <= abs(v) * 2e-7 + 1e-12 else v
for sym in ("SPY", "QQQ", "IWM", "VIX"):
    try: df = st.official_closes(sym)
    except Exception as e: print(sym, "unreadable:", e); continue
    if df is None or df.is_empty(): print(sym, "no closes"); continue
    raw = df["close"].to_numpy().astype(float)
    eng = cent_close(raw)
    a = np.array([aud(float(v)) for v in raw])
    differ = int((eng != a).sum())
    off_cent = np.abs(eng * 100 - np.round(eng * 100)) > 1e-6
    moved = int((eng != raw).sum())
    print(f"{sym}: {len(raw)} official closes ({df['date'].min()} to {df['date'].max()}); engine and audit rule differ on {differ}; snapped {moved}; not a cent price after the snap: {int(off_cent.sum())}",
          [(str(d), float(v)) for d, v in zip(df["date"].to_numpy()[off_cent][:5], raw[off_cent][:5])])
# synthetic ties and noise: values the two implementations could treat differently
vals = [218.00999450683594, 0.005, 1.005, 2.675, 100.125, 548.6199951171875, 1e-9, 0.0, 123456.7890625, 99.99499999]
print("synthetic values:", [(v, float(cent_close(v)), aud(v), float(cent_close(v)) == aud(v)) for v in vals])
r = np.random.default_rng(1); x = np.float32(np.round(r.uniform(1, 900, 400000), 2)).astype(float)
print("400000 synthetic float32 cent prices: engine==audit", bool((cent_close(x) == np.array([aud(float(v)) for v in x])).all()), "all snapped to a cent", bool((np.abs(cent_close(x) * 100 - np.round(cent_close(x) * 100)) < 1e-6).all()))
y = r.uniform(1, 900, 400000)
print("400000 synthetic sub-cent prices: engine==audit", bool((cent_close(y) == np.array([aud(float(v)) for v in y])).all()), "moved", int((cent_close(y) != y).sum()))
