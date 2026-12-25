import numpy as np, polars as pl
R='@V15_WORK@/dev'
c=np.load(R+'/us_1m/cal.npz'); d=c['dates']; nm=c['nm'].astype(int); D=d.astype('datetime64[D]')
u=pl.read_parquet(R+'/us_daily.parquet')
for s in ('SPY','QQQ','IWM'):
    t=u.filter(pl.col('symbol')==s).sort('date'); day=t['date'].cast(pl.Int32).to_numpy()
    inside=day[(day>=d[0])&(day<=d[-1])]
    cl=t['close'].to_numpy(); dv=t['div'].to_numpy()
    k=np.searchsorted(day,d)
    print(s,'daily rows in range',len(inside),'same sessions',np.array_equal(inside,d),'nan close',int(np.isnan(cl[k]).sum()),'div same as cal',np.allclose(dv[k],c['div_'+s]),'n div',int((dv[k]>0).sum()),'splits',set(t['split'].to_numpy()[k].tolist()))
    a=np.load(R+f'/us_1m/{s}.npy',mmap_mode='r')
    fin=np.isfinite(a[3]); dec=nm-10
    k2=np.array([np.isfinite(a[3][i,:dec[i]]).sum() for i in range(len(d))])
    print('   sessions without any bar',int((fin.sum(1)==0).sum()),'min bars before decision',int(k2.min()),'sessions with < decision bars',int((k2<dec).sum()),
          'last bar (nm-1) missing',int((~fin[np.arange(len(d)),nm-1]).sum()),'bar before decision missing',int((~fin[np.arange(len(d)),dec-1]).sum()),'bars after the end of short days',int(fin[nm==210][:,210:].sum()))
    miss=np.where(k2<dec)[0]; print('   ',[(str(D[i]),int(dec[i]-k2[i])) for i in miss[:14]])
    # sanity: high >= max(open,close), low <= min
    bad=((a[1]<np.fmax(a[0],a[3])-1e-9)|(a[2]>np.fmin(a[0],a[3])+1e-9))&fin; print('   bars with high/low not enclosing open/close',int(bad.sum()))
v=u.filter(pl.col('symbol')=='VIX').sort('date'); vd=v['date'].cast(pl.Int32).to_numpy()
vin=vd[(vd>=d[0])&(vd<=d[-1])]; print('VIX rows in range',len(vin),'VIX days that are no session',[str(np.datetime64(int(x),'D')) for x in np.setdiff1d(vin,d)],'sessions without VIX',[str(np.datetime64(int(x),'D')) for x in np.setdiff1d(d,vin)])
