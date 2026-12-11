import os, sys, time
S = "<scratch>"
os.environ.update(STRATA_DATA_DIR=f"{S}/sandbox/perf", STRATA_NO_DOTENV="1", STRATA_OFFLINE="1", POLARS_MAX_THREADS="2")
sys.path.insert(0, f"{S}/perf/mine")
from pathlib import Path
import polars as pl
from strata.data.store import MarketStore
from zoneinfo import ZoneInfo
st = MarketStore(Path(f"{S}/sandbox/perf/market"))
ds = st.option_dataset("SPY", "trade")
days = sorted(st.option_bar_index("SPY", dataset=ds)["date"].unique().to_list())[::10][:60]
cols = ["ts", "expiration", "strike", "right", "close"]
t = time.perf_counter(); fs = [st.read_option_bars("SPY", d, columns=cols) for d in days]; t1 = time.perf_counter() - t
t = time.perf_counter(); gs = [st.read_option_bars("SPY", d, columns=cols, where=pl.col("expiration") == d) for d in days]; t2 = time.perf_counter() - t
print("full read per day ms", round(t1 / len(days) * 1000, 2), "rows", sum(f.height for f in fs) // len(days), "| one expiration ms", round(t2 / len(days) * 1000, 2), "rows", sum(g.height for g in gs) // len(days))
print(fs[0].schema)
# per-row astimezone vs vectorised minute
NY = ZoneInfo("America/New_York")
f = fs[0]
t = time.perf_counter(); a = [(ts.astimezone(NY).hour * 60 + ts.astimezone(NY).minute) for ts in f["ts"].to_list()]; t3 = time.perf_counter() - t
t = time.perf_counter(); ny = f["ts"].dt.convert_time_zone("America/New_York"); b = (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).to_list(); t4 = time.perf_counter() - t
print("rows", f.height, "python minutes ms", round(t3 * 1000, 1), "polars ms", round(t4 * 1000, 2), "equal", a == b)
bad = 0
for f in fs:
    ny = f["ts"].dt.convert_time_zone("America/New_York")
    b = (ny.dt.hour().cast(pl.Int32) * 60 + ny.dt.minute().cast(pl.Int32)).to_list()
    a = [ts.astimezone(NY).hour * 60 + ts.astimezone(NY).minute for ts in f["ts"].to_list()]
    bad += a != b
print("days where python and polars minutes differ:", bad, "of", len(fs))
