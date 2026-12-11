from pathlib import Path
from strata.data.store import MarketStore
from strata.futures.store import FuturesStore
from strata.futures import providers
fs = FuturesStore(MarketStore())
assert "sandbox/review-futures" in str(fs.m.root), "refusing: not the sandbox"
keys = providers.ingest_scout_files(fs, Path("<scratch>/futures_raw"))
print("written", len(set(keys)))
f, info, spec = fs.load_plan("NQ", None, 5, None)
print(f.head(3)); print(f.tail(3)); print(info); print(spec)
print(f["trade_date"].n_unique(), f["segment"].n_unique(), f["contract"].unique().to_list())
