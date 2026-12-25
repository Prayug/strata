# calendar facts only, no prices
import polars as pl, numpy as np, v15kit as K
a = pl.read_parquet("auctions_dev.parquet").filter((pl.col("inflation_index_security") != "Yes") & (pl.col("floating_rate") != "Yes"))
P = K.load_bonds(); dt = P["dates"]
spy = K.load_daily(("SPY",))["dates"]
def group(o):
    o = o or ""
    y = o.split("-")[0]
    return y
a = a.with_columns(pl.col("original_security_term").map_elements(group, return_dtype=pl.Utf8).alias("g"), pl.col("auction_date").dt.year().alias("yr"))
piv = a.filter(pl.col("g").is_in(["2","3","4","5","7","10","15","20","30"])).group_by("yr","g").len().pivot(on="g", index="yr", values="len").sort("yr").fill_null(0)
with pl.Config(tbl_rows=60, tbl_cols=20): print(piv)
for g in ("2","10","30"):
    x = a.filter(pl.col("g") == g); ad = x["auction_date"].to_numpy().astype("datetime64[D]"); an = x["announcemt_date"].to_numpy().astype("datetime64[D]")
    k = ad >= np.datetime64("1981-09-01"); ad, an = ad[k], an[k]
    print(g, "n", ad.size, "unique dates", np.unique(ad).size, "not in H15:", [str(z) for z in ad if z not in set(dt)], "SPY missing since 1993:", [str(z) for z in ad if z >= np.datetime64("1993-02-01") and z not in set(spy)])
    lead = np.searchsorted(dt, ad) - np.searchsorted(dt, an); print("  sessions from announcement to auction:", {int(v): int((lead == v).sum()) for v in np.unique(lead)})
    for era in ((1981, 2008), (2009, 2021)):
        q = (ad.astype("datetime64[Y]").astype(int) + 1970 >= era[0]) & (ad.astype("datetime64[Y]").astype(int) + 1970 <= era[1]); dom = (ad[q] - ad[q].astype("datetime64[M]").astype("datetime64[D]")).astype(int) + 1
        print("  ", era, int(q.sum()), "day of month quantiles", np.quantile(dom, [0, .1, .25, .5, .75, .9, 1]), "gap to next auction (sessions) min", int(np.diff(np.searchsorted(dt, np.unique(ad[q]))).min()))
print(a.filter(pl.col("g") == "2")["closing_time_comp"].value_counts().sort("count", descending=True).head(6)); print(a.filter(pl.col("g") == "10")["closing_time_comp"].value_counts().sort("count", descending=True).head(6))
print(a.filter(pl.col("g") == "10").select("auction_date","announcemt_date","issue_date","security_term","offering_amt","closing_time_comp").sort("auction_date").filter(pl.col("auction_date").dt.year().is_in([1981,1982,1990,1997,2003,2008])))
# sessions from the 2-year auction day to the month's last session
x = a.filter(pl.col("g") == "2"); ad = np.unique(x["auction_date"].to_numpy().astype("datetime64[D]")); m = dt.astype("datetime64[M]"); last = np.flatnonzero(np.r_[m[1:] != m[:-1], True])
i = np.searchsorted(dt, ad); T = last[np.searchsorted(last, i)]; r = i - T
for era in ((1981, 1992), (1993, 2008), (2009, 2021)):
    y = ad.astype("datetime64[Y]").astype(int) + 1970; q = (y >= era[0]) & (y <= era[1]); print("2y auction day relative to the month's last session", era, {int(v): int((r[q] == v).sum()) for v in np.unique(r[q])})
