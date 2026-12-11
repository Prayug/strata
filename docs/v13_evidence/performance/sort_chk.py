import os, sys, time
S = "<scratch>"
os.environ.update(STRATA_DATA_DIR=f"{S}/sandbox/perf", STRATA_NO_DOTENV="1", STRATA_OFFLINE="1", POLARS_MAX_THREADS="2")
sys.path.insert(0, f"{S}/perf/mine")
from pathlib import Path
import polars as pl
from strata.data.store import MarketStore
st = MarketStore(Path(f"{S}/sandbox/perf/market"))
for sym in ("SPY", "QQQ", "IWM"):
    ds = st.option_dataset(sym, "trade")
    days = sorted(st.option_bar_index(sym, dataset=ds)["date"].unique().to_list())[::20]
    srt = 0; ts_sort = ts_chk = 0.0
    for d in days:
        b = st.read_option_bars(sym, d, dataset=ds, columns=["ts", "occ", "expiration", "strike", "right", "close", "volume"], where=pl.col("expiration") == d)
        if b is None or b.is_empty(): continue
        t = time.perf_counter(); s1 = b.sort(["occ", "ts"]); ts_sort += time.perf_counter() - t
        t = time.perf_counter()
        o, ts = pl.col("occ"), pl.col("ts")
        ok = b.select(((o > o.shift(1)) | ((o == o.shift(1)) & (ts > ts.shift(1)))).slice(1).all()).item()
        ts_chk += time.perf_counter() - t
        srt += bool(ok)
        if ok: assert s1.equals(b)
    print(sym, "sessions already in (occ, ts) order:", srt, "of", len(days), "sort ms", round(ts_sort / len(days) * 1000, 2), "check ms", round(ts_chk / len(days) * 1000, 2))
