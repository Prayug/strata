"""REAL data (sandbox). Raw bars of the two legs of 2025-01-06 (598C, 601C) and of 2025-01-24 (610C, 612.5C) from 15:50 on."""
import os
assert os.environ["STRATA_DATA_DIR"].startswith("/private/tmp/")
import polars as pl
from datetime import date
from strata.data.store import MarketStore
st = MarketStore(); ds = st.option_dataset("SPY", "trade", None)
pl.Config.set_tbl_rows(40)
for d, ks in ((date(2025, 1, 6), (598.0, 601.0)), (date(2025, 1, 24), (610.0, 612.5)), (date(2025, 2, 7), (608.0, 611.0))):
    df = pl.read_parquet(st.dataset_dir(ds) / "data" / f"{d.year}" / f"{d.isoformat()}.parquet")
    x = df.filter((pl.col("expiration") == d) & (pl.col("right") == "C") & pl.col("strike").is_in(ks)).with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").dt.strftime("%H:%M").alias("hm"))
    x = x.filter(pl.col("hm") >= "15:50").select("hm", "strike", "close", "volume").sort("strike", "hm")
    print(d, {k: x.filter(pl.col("strike") == k)["hm"].to_list() for k in ks})
