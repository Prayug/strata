"""Builds a session's chain both ways (data frame / arrays) from the sandbox's real trade bars and compares every attribute (PERF-engine)."""
import os, sys
S = "<scratch>"
os.environ.update(STRATA_DATA_DIR=f"{S}/sandbox/perf", STRATA_NO_DOTENV="1", STRATA_OFFLINE="1", POLARS_MAX_THREADS="2")
sys.path.insert(0, f"{S}/perf/mine")
from datetime import timedelta
from pathlib import Path
import numpy as np
from strata.core import calendar as cal
from strata.data.store import MarketStore
from strata.engine import market as M
st = MarketStore(Path(f"{S}/sandbox/perf/market"))
n_ok = 0
for sym in ("SPY", "QQQ", "IWM"):
    ds = st.option_dataset(sym, "trade")
    days = sorted(st.option_bar_index(sym, dataset=ds)["date"].unique().to_list())
    ser = M.UnderlyingSeries(st.read_best_bars(sym, days[0] - timedelta(days=5), days[-1]), official=st.official_closes(sym, days[0] - timedelta(days=5), days[-1]))
    for d in days[:: max(1, len(days) // 25)]:
        o, c = cal.session_bounds(d)
        ticks = list(range(int(o.timestamp()), int(c.timestamp()) + 1, 60))
        bars = st.read_option_bars(sym, d, dataset=ds, columns=["ts", "occ", "expiration", "strike", "right", "close", "volume"])
        df, s1 = M.expand_trade_bars(bars, ticks, ser, d)
        a, s2 = M._expand_trade_core(bars, ticks, ser, d)
        assert s1 == s2
        if df.is_empty():
            assert a is None; continue
        c1, c2 = M.DayChain(df, 0.04), M.DayChain.from_trade_arrays(a, 0.04)
        assert set(c1.__dict__) == set(c2.__dict__), set(c1.__dict__) ^ set(c2.__dict__)
        for k, v in c1.__dict__.items():
            w = c2.__dict__[k]
            if isinstance(v, np.ndarray):
                assert v.dtype == w.dtype and v.shape == w.shape and np.array_equal(v, w, equal_nan=v.dtype.kind == "f"), (sym, d, k, v.dtype, w.dtype)
            else:
                assert v == w, (k, v, w)
        # the lazily worked-out greeks of a few rows too
        rows = np.linspace(0, len(c1.ts) - 1, 7).astype(int)
        for i in rows:
            assert all(float(getattr(c1, g)[int(i)]) == float(getattr(c2, g)[int(i)]) or (np.isnan(float(getattr(c1, g)[int(i)])) and np.isnan(float(getattr(c2, g)[int(i)]))) for g in ("iv", "delta", "gamma", "theta", "vega"))
        n_ok += 1
print("sessions compared, every attribute identical:", n_ok)
