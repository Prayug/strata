"""REAL data (sandbox). What the option-bar index 'lists' for a session: which strikes, their status, and where the band sits
relative to the session's own open / high / low / close (is the band something known at the decision time?)."""
import os
assert os.environ["STRATA_DATA_DIR"].startswith("/private/tmp/")
import polars as pl, numpy as np
from datetime import date
from strata.data.store import MarketStore
from strata.core import calendar as cal
st = MarketStore()
for sym in ("SPY", "IWM"):
    ds = st.option_dataset(sym, "trade", None)
    idx = st.option_bar_index(sym, dataset=ds)
    print(sym, ds, idx.shape, idx.columns)
    print(idx.group_by("status").len())
    zero = idx.filter(pl.col("expiration") == pl.col("date"))
    days = sorted(zero["date"].unique().to_list())
    print("sessions with 0DTE in index:", len(days), days[0], days[-1])
    rows = []
    for d in days[-400::8]:
        x = zero.filter((pl.col("date") == d) & (pl.col("right") == "C")).sort("strike")
        k = x["strike"].to_numpy()
        bars = st.read_bars(sym, d, d) if hasattr(st, "read_bars") else None
        rows.append((d, k.min(), k.max(), len(k), float(np.median(np.diff(k))) if len(k) > 1 else None, int((np.diff(k) > np.median(np.diff(k)) + 1e-9).sum()) if len(k) > 2 else 0, x.filter(pl.col("status") != "ok").height))
    for r in rows[:12]: print("  ", r)
    gaps = [r for r in rows if r[5]]
    print("  sessions (sampled) whose listed 0DTE call ladder has a gap wider than the median spacing:", len(gaps), "of", len(rows), gaps[:5])
