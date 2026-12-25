# the auction calendar (dates, terms, announcements; no yield, price, size or bid figure) in the form K.ext reads, split by year. The later years are written without being looked at: only row counts are printed.
import json, polars as pl
from pathlib import Path
def rows(files): return pl.DataFrame([{k: (None if v in (None, "null", "") else v) for k, v in r.items()} for f in files for r in json.load(open(f))["data"]], infer_schema_length=None)
cols = ["cusip", "security_type", "reopening", "auction_date", "announcemt_date", "issue_date", "maturity_date", "inflation_index_security", "floating_rate"]
d = pl.concat([rows([f"raw/auctions_dev_{t}.json" for t in ("Note", "Bond")]).select(cols), rows([f"raw/later/calendar_{t}.json" for t in ("Note", "Bond")]).select(cols)]).with_columns([pl.col(c).str.to_date() for c in ("auction_date", "announcemt_date", "issue_date", "maturity_date")]).unique(["cusip", "auction_date"]).sort("auction_date", "maturity_date")
d = d.with_columns(((pl.col("maturity_date") - pl.col("issue_date")).dt.total_days() / 365.25).alias("years"), ((pl.col("inflation_index_security") != "Yes") & (pl.col("floating_rate") != "Yes")).alias("nominal")).drop("inflation_index_security", "floating_rate")
y = pl.col("auction_date").dt.year()
for s, k in (("dev", y <= 2021), ("val", (y >= 2022) & (y <= 2024)), ("final", y >= 2025)):
    q = d.filter(k); p = Path("for_ext/part4/clean") / s; p.mkdir(parents=True, exist_ok=True); q.write_parquet(p / "ust_auctions.parquet"); n = q.filter(pl.col("nominal")); print(s, q.height, "nominal", n.height, "ten-year", n.filter(pl.col("years").is_between(9, 10.2))["auction_date"].n_unique(), "thirty-year", n.filter(pl.col("years").is_between(28, 30.7))["auction_date"].n_unique(), "without announcement", q["announcemt_date"].null_count())
