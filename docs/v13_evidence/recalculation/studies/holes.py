"""Census of holes (consecutive regular-session bars more than 1 minute apart) inside sessions that Strata treats as whole
(first bar <= 09:45, last bar >= close-16). Raw parquet only."""
import glob, pandas as pd
D = "<scratch>/sandbox/recompute-studies/market/datasets"
for sym in ["SPY", "QQQ", "IWM"]:
    m = pd.concat([pd.read_parquet(f, columns=["ts"]) for f in sorted(glob.glob(f"{D}/alpaca/{sym}/underlying/trade/1m/v1/data/*.parquet"))])
    ny = m.ts.dt.tz_convert("America/New_York"); m["date"] = ny.dt.date.astype(str); m["mi"] = ny.dt.hour * 60 + ny.dt.minute
    m = m[(m.mi >= 570) & (m.mi < 960)].sort_values(["date", "mi"])
    m["gap"] = m.groupby("date").mi.diff() - 1
    h = m[m.gap >= 3]
    print(sym, "holes of 3+ missing minutes:", len(h))
    for _, r in h.iterrows():
        print(f"   {r.date} missing {int(r.gap)} min before {int(r.mi)//60:02d}:{int(r.mi)%60:02d}")
