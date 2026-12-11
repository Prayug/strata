import polars as pl, numpy as np, json, sys
from vlib import *
d = daily("SPY")
m = minutes("SPY")
first = m.filter(pl.col("whole")).group_by("d").agg(pl.col("open").sort_by("m").first().alias("mopen"), pl.col("m").min().alias("fm"))
d = d.join(first.rename({"d": "date"}), on="date", how="left")
d = d.with_columns(pl.when(pl.col("mopen").is_not_null()).then(pl.col("mopen")).otherwise(pl.col("open")).alias("O"))
d = d.with_columns(pl.col("close").shift(1).alias("pc"))
d = d.with_columns(((pl.col("O") / pl.col("pc") - 1) * 100).round(6).alias("gap"), ((pl.col("close") / pl.col("pc") - 1) * 100).alias("chg"))
print("sessions", d.height, d["date"].min(), d["date"].max(), "with minute open", d["mopen"].is_not_null().sum())
# 1 impatient gap
g = d.filter(pl.col("gap") > 0.5)
print("GAP>0.5:", g.height, "close<pc:", (g["close"] < g["pc"]).sum(), "close<open:", (g["close"].round(6) < g["O"].round(6)).sum())
st = result("c0d77bed199d")["_raw"]["first"]
sel = set(st["selected"]); mine = set(str(x) for x in g["date"].to_list())
print("  selected diff: strata-only", sorted(sel - mine)[:10], "mine-only", sorted(mine - sel)[:10])
gy = g.with_columns(pl.col("date").dt.year().alias("y"), (pl.col("close") < pl.col("pc")).alias("red")).group_by("y").agg(pl.col("red").sum(), pl.len()).with_columns((pl.col("red")/pl.col("len")*100).alias("p")).sort("p")
print("  min year", gy.head(1).rows(), "max year", gy.tail(1).rows())
# 2 weekday
w = d.filter(pl.col("chg").is_not_null()).with_columns(pl.col("date").dt.weekday().alias("wd"))
print("WEEKDAY")
for wd, sub in sorted(w.group_by("wd")):
    c = sub["chg"].to_numpy(); up = (sub["close"] > sub["pc"]).sum()
    print(" ", wd, len(c), f"mean {c.mean():.4f}", "up", up, f"{up/len(c)*100:.2f}")
c = w["chg"].to_numpy(); print("  all", len(c), f"{c.mean():.4f}", (w["close"] > w["pc"]).sum())
# Welch t / two-prop z for Friday mean vs others and Monday up share
from scipy import stats
fr = w.filter(pl.col("wd") == 5)["chg"].to_numpy(); ot = w.filter(pl.col("wd") != 5)["chg"].to_numpy()
print("  Fri vs other Welch p", stats.ttest_ind(fr, ot, equal_var=False).pvalue, "student p", stats.ttest_ind(fr, ot).pvalue)
mo = w.filter(pl.col("wd") == 1); mo_o = w.filter(pl.col("wd") != 1)
k1, n1 = (mo["close"] > mo["pc"]).sum(), mo.height; k2, n2 = (mo_o["close"] > mo_o["pc"]).sum(), mo_o.height
p = (k1+k2)/(n1+n2); z = (k1/n1-k2/n2)/np.sqrt(p*(1-p)*(1/n1+1/n2)); print("  Mon up z-test p", 2*stats.norm.sf(abs(z)))
# 3 big down
cl = d["close"].to_numpy(); n = len(cl)
f5 = np.full(n, np.nan); f5[:-5] = cl[5:] / cl[:-5] * 100 - 100
hi = np.full(n, np.nan); hi[:-5] = (np.round(cl[5:], 6) > np.round(cl[:-5], 6)).astype(float)
chg = d["chg"].to_numpy()
big = np.round(chg, 6) <= -2
ok = ~np.isnan(f5)
print("BIGDOWN all", big.sum(), "with result", (big & ok).sum(), f"mean {np.nanmean(f5[big & ok]):.4f} median {np.median(f5[big&ok]):.4f}", "higher", int(hi[big & ok].sum()))
oth = (~big) & ~np.isnan(chg) & ok
print("  other", oth.sum(), f"mean {f5[oth].mean():.4f}", "higher", int(hi[oth].sum()), "pooled", (ok & ~np.isnan(chg)).sum(), int(hi[ok & ~np.isnan(chg)].sum()))
ep = np.array([big[i] and not big[max(0, i-5):i].any() for i in range(n)])
print("  episodes", ep.sum(), "with result", (ep & ok).sum(), f"mean {f5[ep & ok].mean():.4f}", "higher", int(hi[ep & ok].sum()))
# 4 years
for sym in ("SPY", "QQQ"):
    dd = daily(sym).with_columns(pl.col("date").dt.year().alias("y")).group_by("y").agg(pl.col("close").sort_by("date").last()).sort("y")
    dd = dd.with_columns((pl.col("close") / pl.col("close").shift(1) * 100 - 100).alias("r")).filter(pl.col("r").is_not_null() & (pl.col("y") < 2026))
    r = dd["r"].to_numpy()
    print("YEARS", sym, len(r), "up", (r > 0).sum(), "down", (r < 0).sum(), f"mean {r.mean():.2f} median {np.median(r):.2f}", "worst", dd.sort("r").head(1).rows(), "best", dd.sort("r").tail(1).rows())
    print("   down years", [(y, round(x, 2)) for y, _, x in dd.filter(pl.col("r") < 0).sort("r").rows()])
# 5 red open, 10:00 -> close
p10 = m.filter(pl.col("whole") & (pl.col("m") < 600)).group_by("d").agg(pl.col("close").sort_by("m").last().alias("p10"))
r = d.join(p10.rename({"d": "date"}), on="date", how="inner").filter(pl.col("pc").is_not_null())
r = r.with_columns((pl.col("O").round(6) < pl.col("pc").round(6)).alias("red"), ((pl.col("close")/pl.col("p10")-1)*100).alias("aft"), (pl.col("close").round(6) > pl.col("p10").round(6)).alias("bounce"), (pl.col("close") > pl.col("pc")).alias("rec"))
for lab, sub in (("2024-01-18..2026-12-10", r.filter((pl.col("date") >= pl.date(2024,1,18)) & (pl.col("date") <= pl.date(2026,12,10)))), ("since 2016", r)):
    for red in (True, False):
        s = sub.filter(pl.col("red") == red)
        print("REDOPEN", lab, "red" if red else "other", s.height, f"mean {s['aft'].mean():.4f} median {s['aft'].median():.4f}", "bounce", s["bounce"].sum(), f"{s['bounce'].mean()*100:.1f}", "recover", s["rec"].sum())
