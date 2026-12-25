# Treasury Fiscal Data "auctions_query" (dates, terms and sizes only) -> auctions_dev.parquet. Development years only.
import json, polars as pl, numpy as np
from collections import Counter
rows = []
for t in ("Note", "Bond"):
    j = json.load(open(f"raw/auctions_dev_{t}.json")); print(t, len(j["data"]), {k: j["meta"][k] for k in ("count", "total-count", "total-pages") if k in j["meta"]}); rows += j["data"]
n = lambda v: None if v in (None, "null", "") else v
df = pl.DataFrame([{k: n(v) for k, v in r.items()} for r in rows], infer_schema_length=None)
df = df.with_columns([pl.col(c).str.to_date() for c in ("auction_date", "announcemt_date", "issue_date", "maturity_date")] + [pl.col("offering_amt").cast(pl.Float64), pl.col("total_accepted").cast(pl.Float64)]).sort("auction_date", "maturity_date")
print(df.height, df["auction_date"].min(), df["auction_date"].max(), "no announcement:", df["announcemt_date"].null_count(), "dups", df.height - df.unique(["cusip", "auction_date"]).height)
df.write_parquet("auctions_dev.parquet")
print(Counter(df["security_term"].to_list()).most_common(60))
print("orig", Counter(df["original_security_term"].to_list()).most_common(40))
print("tips", Counter(df["inflation_index_security"].to_list()), "frn", Counter(df["floating_rate"].to_list()))
