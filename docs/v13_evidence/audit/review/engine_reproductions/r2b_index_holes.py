"""REAL data (sandbox). Holes inside the listed 0DTE ladder, and where the band sits on big-move days."""
import os
assert os.environ["STRATA_DATA_DIR"].startswith("/private/tmp/")
import polars as pl, numpy as np
from datetime import date
from strata.data.store import MarketStore
st = MarketStore()
sym = "SPY"
ds = st.option_dataset(sym, "trade", None)
idx = st.option_bar_index(sym, dataset=ds)
pl.Config.set_tbl_rows(60); print(idx.filter((pl.col("date") == date(2025, 12, 4)) & (pl.col("expiration") == date(2025, 12, 4)) & (pl.col("right") == "C") & (pl.col("strike") > 676) & (pl.col("strike") < 692)).select("strike", "bars", "status", "window").sort("strike"))
zero = idx.filter(pl.col("expiration") == pl.col("date"))
n_holes = 0; tot = 0; ex = []
for (d, r), g in zero.group_by(["date", "right"]):
    k = np.sort(g["strike"].to_numpy()); tot += 1
    if len(k) < 3: continue
    whole = k[np.abs(k - np.round(k)) < 1e-9]
    miss = sorted(set(np.arange(whole.min(), whole.max() + 1)) - set(whole))
    if miss:
        n_holes += 1; ex.append((d, r, miss[:6], float(k.min()), float(k.max())))
print("SPY 0DTE (date,right) ladders with a whole-dollar strike missing inside the band:", n_holes, "of", tot)
for e in sorted(ex)[-12:]: print("  ", e)
for d in (date(2025, 4, 9), date(2025, 4, 4), date(2025, 3, 10)):
    k = np.sort(zero.filter((pl.col("date") == d) & (pl.col("right") == "C"))["strike"].to_numpy())
    mp = st.dataset_dir(st.underlying_dataset(sym)) if hasattr(st, "underlying_dataset") else None
    print(d, "listed calls", k.min(), k.max(), len(k), "windows", zero.filter(pl.col("date") == d)["window"].unique().to_list()[:3])
