import polars as pl, numpy as np
R="@V15_WORK@"
h=pl.read_parquet(R+"/ext/part1/clean/dev/fed_h15_treasury_cmt.parquet",columns=["date","m3","y10"])
spy=pl.scan_parquet(R+"/dev/us_daily.parquet").filter(pl.col("symbol")=="SPY").select("date").collect()
n=pl.read_parquet(R+"/ext/part2/clean/nyse_sessions_2010_2026.parquet"); print(n.schema, n.head(2), n.tail(2))
H=set(h["date"].to_list()); S=set(spy["date"].to_list())
import datetime as dt
lo=dt.date(1993,2,1)
a=sorted(x for x in H-S if x>=lo); b=sorted(x for x in S-H if x>=lo)
print("H15 day, no SPY day",len(a),[str(x) for x in a]); print("SPY day, no H15", len(b)); 
print([str(x) for x in b if x>=dt.date(2004,1,1)])
nd=n.columns[0]
N=set(n.filter(pl.col(nd)<=pl.date(2021,12,31))[nd].to_list())
print("NYSE file vs SPY since 2010", sorted(N-S), sorted(x for x in S-N if x>=dt.date(2010,1,1)))
def ends(D):
    m={}
    for d in sorted(D): m.setdefault((d.year,d.month),[]).append(d)
    return {k:(v[-4],v[-1]) for k,v in m.items() if len(v)>=4}
eh,es=ends(x for x in H if x>=lo),ends(x for x in S if x>=lo)
for k in sorted(es):
    if eh.get(k)!=es[k]: print("differs",k,"H15",[str(q) for q in eh.get(k,())],"NYSE",[str(q) for q in es[k]])
# yields around those
print(h.filter(pl.col("date").is_between(pl.date(2012,10,22),pl.date(2012,11,2))))
