import numpy as np, polars as pl, sys
R='@V15_WORK@/dev'
c=np.load(R+'/us_1m/cal.npz')
for k in c.files:
    a=c[k]; print(k,a.shape,a.dtype,a[:3],a[-3:])
d=c['dates'].astype('datetime64[D]')
print(d[0],d[-1],len(d))
nm=c['nm']; u,n=np.unique(nm,return_counts=True); print('nm',dict(zip(u.tolist(),n.tolist())))
print('short days',[str(x) for x in d[nm<390]])
for s in ('SPY','QQQ','IWM'):
    a=np.load(R+f'/us_1m/{s}.npy',mmap_mode='r'); print(s,a.shape,a.dtype)
u=pl.read_parquet(R+'/us_daily.parquet'); print(u.schema); print(u.group_by('symbol').agg(pl.col('date').min().alias('a'),pl.col('date').max().alias('b'),pl.len()))
