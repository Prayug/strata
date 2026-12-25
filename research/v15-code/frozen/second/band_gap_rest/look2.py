import sys, numpy as np, polars as pl
root=sys.argv[1]
def d(x): return str(np.datetime64(int(x),'D'))
u=np.load(root+'/us_1m/cal.npz',allow_pickle=False)
q=np.load(root+'/us_1m/QQQ.npy',mmap_mode='r'); dt=u['dates']; nm=u['nm']
A=np.array(q); O,H,L,C,V=A
ok=~np.isnan(C)
df=pl.read_parquet(root+'/us_daily.parquet').filter(pl.col('symbol')=='QQQ').sort('date')
off=df['date'].to_numpy().astype('datetime64[D]').astype(np.int64)
i0=np.searchsorted(off,dt); print('all minute sessions official:',bool((off[i0]==dt).all()),' official sessions in range missing from minutes:',[d(x) for x in off if dt[0]<=x<=dt[-1] and x not in set(dt.tolist())])
n=np.array([ok[i,:nm[i]].sum() for i in range(len(dt))]); print('sessions with missing minutes',int((n<nm).sum()), [(d(dt[i]),int(nm[i]),int(n[i])) for i in range(len(dt)) if n[i]<nm[i]][:40])
print('no price in first 5 min',[d(dt[i]) for i in range(len(dt)) if not ok[i,:5].any()],' first minute missing',[d(dt[i]) for i in range(len(dt)) if not ok[i,0]])
print('last minute missing',[d(dt[i]) for i in range(len(dt)) if not ok[i,nm[i]-1]][:20], 'prices after an early close', int(sum(ok[i,nm[i]:].sum() for i in range(len(dt)))))
bad=(H<np.maximum(O,C)-1e-9)|(L>np.minimum(O,C)+1e-9); print('impossible bars',int(bad.sum()))
oc=df['close'].to_numpy()[i0]; oo=df['open'].to_numpy()[i0]; oh=df['high'].to_numpy()[i0]; ol=df['low'].to_numpy()[i0]
lc=np.array([C[i,:nm[i]][ok[i,:nm[i]]][-1] for i in range(len(dt))]); fo=np.array([O[i,:5][ok[i,:5]][0] for i in range(len(dt))])
r=(lc/oc-1)*1e4; print('last minute close against the official close, bp: mean %.2f sd %.2f max|.| %.1f, days over 5 bp %d'%(r.mean(),r.std(),abs(r).max(),(abs(r)>5).sum()))
r=(fo/oo-1)*1e4; print('first printed open against the official open, bp: mean %.2f sd %.2f max|.| %.1f, days over 5 bp %d'%(r.mean(),r.std(),abs(r).max(),(abs(r)>5).sum()))
k=np.argsort(-abs(r))[:10]; print([(d(dt[i]),round(float(r[i]),1)) for i in k])
dq=u['div_QQQ']; dd=df['div'].to_numpy()[i0]; print('dividends in cal vs daily: ',int((dq>0).sum()),int((dd>0).sum()),'max diff',float(np.max(abs(dq-dd))))
print('half days',[d(x) for x in dt[nm==210]])
print('split days in QQQ minutes',[d(dt[i]) for i in range(len(dt)) if u['split_QQQ'][i]!=1])
