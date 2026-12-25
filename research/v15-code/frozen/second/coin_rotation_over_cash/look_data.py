"""Look at the two raw Kraken hourly development tables: stamps, gaps, bad values. No rule here."""
import polars as pl, numpy as np
D = "@V15_WORK@/ext/part1/clean/dev/"
H = 3600
for c in ("ETHUSD", "BTCUSD"):
    t = pl.read_parquet(D + f"kraken_spot_{c}_1h.parquet")
    print("=====", c, t.shape, t.schema)
    print(t.head(3)); print(t.tail(3))
    s = t["ts"].dt.epoch("s").to_numpy()
    print("sorted", bool((np.diff(s) > 0).all()), "off the hour", int((s % H != 0).sum()), "dups", int((np.diff(s) == 0).sum()))
    for f in ("open", "high", "low", "close", "volume"):
        x = t[f].to_numpy()
        print(f, "nan", int(np.isnan(x.astype(float)).sum()), "<=0", int((x <= 0).sum()), "min", float(np.nanmin(x)), "max", float(np.nanmax(x)))
    print("trades==0 rows", int((t["trades"].to_numpy() == 0).sum()))
    # gaps from 2015-08 on
    i = np.where(np.diff(s) > H)[0]
    g = (np.diff(s)[i] // H) - 1
    since16 = s[i] >= 1451606400
    print("holes since 2016-01-01:", int(since16.sum()), "missing hours", int(g[since16].sum()), "longest", int(g[since16].max()))
    order = np.argsort(-g * since16)[:12]
    for j in order:
        print("   hole after", np.datetime64(int(s[i[j]]), "s"), "missing hours", int(g[j]))
    # hour 23 and hour 1 presence per day since 2016-01-01
    d0 = 16801; d1 = int(s[-1] // 86400)
    days = np.arange(d0, d1 + 1)
    has = lambda h: np.isin(days * 86400 + h * H, s)
    for h in (22, 23, 0, 1, 2):
        m = ~has(h)
        yrs = (days[m].astype("datetime64[D]").astype("datetime64[Y]").astype(int) + 1970)
        print(f"   hour {h}: days without a trade {int(m.sum())}", dict(zip(*[a.tolist() for a in np.unique(yrs, return_counts=True)])))
