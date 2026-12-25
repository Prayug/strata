"""My record against the first implementation's daily record. Run only after my_figures.json exists."""
import json, os, sys
import numpy as np
W='@V15_WORK@/'; OUT=W+'work/repl-C/'
assert os.path.exists(OUT+'my_figures.json')
tid=sys.argv[1]; name=sys.argv[2]
Z=np.load(W+f'registry/vec/{tid}.npz',allow_pickle=False)
print({k:(Z[k].shape,str(Z[k].dtype)) for k in Z.files})
D=lambda k:str(np.datetime64(int(k),'D'))
fd=Z['dates'].astype(np.int64); fn=Z['net'].astype(float); fe=Z['excess'].astype(float); ft=Z['traded']
print('first: days',len(fd),D(fd[0]),D(fd[-1]),'nan net',int(np.isnan(fn).sum()),'nan excess',int(np.isnan(fe).sum()),'traded sum',float(np.nansum(ft)),'traded values',np.unique(ft)[:6],'mean net',np.nanmean(fn),'mean excess',np.nanmean(fe),'mean net on traded days',float(np.nanmean(fn[ft>0])))
for acc in ('thirds','shares'):
    A=np.load(OUT+f'my_{name}_{acc}.npz'); md=A['dates']
    both=np.intersect1d(fd,md); print(acc,'sessions only in first',[D(x) for x in np.setdiff1d(fd,md)][:10],'only in mine',[D(x) for x in np.setdiff1d(md,fd)][:10])
    i=np.searchsorted(fd,both); k=np.searchsorted(md,both); a=fn[i]; b=A['net'][k]; diff=b-a; ex=(A['net']-A['bench'])[k]; de=ex-fe[i]
    print('  mean net first',round(float(a.mean()),5),'mine',round(float(b.mean()),5),'| largest daily difference',round(float(np.abs(diff).max()),5),'on',D(both[np.argmax(np.abs(diff))]),'| days > 0.1 bp',int((np.abs(diff)>0.1).sum()),'> 0.01',int((np.abs(diff)>0.01).sum()),'> 1e-6',int((np.abs(diff)>1e-6).sum()))
    print('  mean excess first',round(float(fe[i].mean()),5),'mine',round(float(ex.mean()),5),'| largest daily difference',round(float(np.abs(de).max()),5),'on',D(both[np.argmax(np.abs(de))]),'| days > 0.1 bp',int((np.abs(de)>0.1).sum()),'| corr',np.corrcoef(a,b)[0,1])
    for q in np.argsort(-np.abs(diff))[:15]: print('    ',D(both[q]),'first',round(float(a[q]),4),'mine',round(float(b[q]),4),'diff',round(float(diff[q]),4),'orders',A['orders'][k[q]].astype(int),'held',np.round(A['held_into'][k[q]],3),'cost',round(float(A['cost'][k[q]]),4))
    mt=A['traded'][k]; hd=(A['held_into'][k]>0).any(1); od=A['orders'][k].any(1); f1=ft[i]>0
    print('  traded: mine (held or order)',int(mt.sum()),'held into',int(hd.sum()),'orders',int(od.sum()),'first',int(f1.sum()),'first==held',int((f1==hd).sum()),'first==order',int((f1==od).sum()),'first==either',int((f1==mt).sum()))
