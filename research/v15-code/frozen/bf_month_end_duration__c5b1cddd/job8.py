import sys; W = "@V15_WORK@/work/bond-flow"; sys.path.insert(0, W)
import polars as pl, numpy as np, v15kit as K
a = pl.read_parquet("auctions_dev.parquet").filter((pl.col("inflation_index_security") != "Yes") & (pl.col("floating_rate") != "Yes")).with_columns(((pl.col("maturity_date") - pl.col("issue_date")).dt.total_days() / 365.25).alias("yrs"))
print("small sizes:", a.filter(pl.col("offering_amt") < 5e8).select("auction_date", "announcemt_date", "security_term", "offering_amt").rows())
t = a.filter(pl.col("yrs").is_between(9, 10.2)).with_columns(pl.col("auction_date").dt.strftime("%Y-%m").alias("ym")); print("months with two ten-year auctions:", t.group_by("ym").agg(pl.col("auction_date"), pl.col("security_term"), pl.col("offering_amt")).filter(pl.col("auction_date").list.len() > 1).sort("ym").rows())
last = {}
for r in K.rows():
    if r["team"] == "bond-flow" and r["kind"] != "diagnostic": last[(r["family"], r["spec_hash"])] = r
for (f, h), r in last.items():
    m = r["metrics"]; n = m["bets"]; q = m["days_total"] / n; y = m["by_year"]; print(f, r["kind"][:4], {k: v for k, v in r["spec"].items() if k != "rule"}, r["id"], "bets", n, "net", round(m["per_day"] * q, 2), "p", m["net"]["p"], "exc", round(m["excess"] * q, 2), "p", m["exc"]["p"], "x2", round(m["x2"] * q, 2), "x4", round(m["x4"] * q, 2), "yrs+", round(sum(v[1] > 0 for v in y.values()) / len(y), 2), "Sh", round(m["path"]["sharpe"], 2), "bp/yr", round(m["per_day"] * 252, 0))
from bf import TEAM
for f in ("bf_month_end_duration", "bf_auction_cycle_bond", "bf_auction_cycle_equity", "bf_duration_flow_calendar"): print(f, [(r["family_p"], tuple(v for k, v in r["spec"].items() if k != "rule")) for r in K.family_table(f)])
print("rows:", sum(r["team"] == TEAM for r in K.rows()))
