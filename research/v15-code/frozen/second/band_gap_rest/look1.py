import sys, numpy as np, polars as pl
root=sys.argv[1]
def d(x): return str(np.datetime64(int(x),'D'))
c=np.load(root+'/ix_24h/cal.npz',allow_pickle=False)
nq=np.load(root+'/ix_24h/NQ.npy',mmap_mode='r')
dt=c['dates']; cash=c['cash']
df=pl.read_parquet(root+'/us_daily.parquet').filter(pl.col('symbol')=='QQQ').sort('date')
off=df['date'].to_numpy().astype('datetime64[D]').astype(np.int64)
offs=set(off.tolist())
lo,hi=dt[0],dt[-1]
o_in=[x for x in off if lo<=x<=hi]
have=set(dt[cash>0].tolist())
print('official QQQ sessions in range',len(o_in),'proxy cash sessions',len(have))
print('official but not in the proxy (or cash==0):',[d(x) for x in o_in if x not in have][:60])
print('proxy cash sessions that are not official:',[d(x) for x in sorted(have) if x not in offs][:60])
z=dt[cash==0]; print('cash==0 rows on official days:',[d(x) for x in z if x in offs])
C=np.array(nq[:, :, 930:1320])     # cash window
ok=~np.isnan(C[3])
n=ok.sum(1)
yr=np.array([np.datetime64(int(x),'D').astype('datetime64[Y]').astype(int)+1970 for x in dt])
for y in range(2010,2022):
    m=(yr==y)&(cash==390); mm=(yr==y)&(cash==210)
    full=n[m]
    print(y,'full days',m.sum(),'complete',(full==390).sum(),'min minutes',full.min() if len(full) else None,'median',np.median(full) if len(full) else None,'half days',mm.sum(),n[mm].tolist()[:4],'cash0',((yr==y)&(cash==0)).sum())
short=[(d(dt[i]),int(cash[i]),int(n[i])) for i in range(len(dt)) if cash[i]>0 and ok[i,:cash[i]].sum()<cash[i]*0.98]
print('sessions with under 98% of the minutes:',len(short),short[:80])
# first 5 minutes and the last minute
f5=ok[:,:5].any(1); print('no price 09:30-09:34:',[d(dt[i]) for i in range(len(dt)) if cash[i]>0 and not f5[i]])
last=[ (d(dt[i]), int(cash[i]), int(np.where(ok[i,:cash[i]])[0].max()) if ok[i,:cash[i]].any() else -1) for i in range(len(dt)) if cash[i]>0]
print('last price not in the last minute:',[x for x in last if x[2]!=x[1]-1][:60])
# half days: prices after 13:00?
print('half days:',[d(x) for x in dt[cash==210]])
# OHLC sanity
O,H,L,Cl=C[0],C[1],C[2],C[3]
bad=(H<np.maximum(O,Cl)-1e-9)|(L>np.minimum(O,Cl)+1e-9)
print('bars with impossible high/low',int(bad.sum()))
print('nan pattern equal across fields',all((np.isnan(C[k])==np.isnan(C[3])).all() for k in range(4)))
