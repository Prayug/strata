"""What could make the rule worthless: other fills, days that carry it, one market state, costs. My own record only (written before opening the first implementation)."""
import json, importlib.util
import numpy as np, polars as pl
W='@V15_WORK@/'; ROOT=W+'dev'; OUT=W+'work/repl-C/'
F=np.load(OUT+'fills.npz'); funds=('SPY','QQQ','IWM'); C=np.array([.5,.5,1.])
A=np.load(OUT+'my_repl_close_reversal_long_1550_thirds.npz'); V=np.load(OUT+'my_repl_close_reversal_high_vix_thirds.npz')
d=A['dates']; n=len(d); D=d.astype('datetime64[D]'); yr=D.astype('datetime64[Y]').astype(int)+1970; vix=F['vix']
off=np.stack([F[f+'_off'] for f in funds],1); lm=np.stack([F[f+'_lastmin'] for f in funds],1); nxt=np.stack([F[f+'_nxt'] for f in funds],1); div=np.stack([F[f+'_div'] for f in funds],1)
def t(x): x=np.asarray(x,float); return round(float(x.mean()/x.std(ddof=1)*np.sqrt(len(x))),2)
def nw(x,L=5):
    x=np.asarray(x,float); m=len(x); e=x-x.mean(); v=(e@e)/m
    for k in range(1,L+1): v+=2*(1-k/(L+1))*(e[k:]@e[:-k])/m
    return round(float(x.mean()/np.sqrt(v/m)),2)
def pnl(sig,buy,sell,cost=C,tradable=None):
    """thirds; entries at `buy`, exits at `sell`, kept nights marked at the official close; returns net per day per fund and exposure"""
    pos=sig.astype(float).copy()
    if tradable is not None: pos=pos*tradable
    out=np.zeros((n,3)); held=np.zeros((n,3)); held[1:]=pos[:-1]
    for j in range(3):
        for k in range(1,n):
            if pos[k-1,j]:
                a=buy[k-1,j] if (k<2 or not pos[k-2,j]) else off[k-1,j]
                b=sell[k,j] if not pos[k,j] else off[k,j]
                out[k,j]=1e4/3*((b+div[k,j])/a-1)
        ch=np.abs(np.diff(np.r_[0,pos[:,j]])); out[:,j]-=ch*cost[j]/3
    return out,held
ret=np.zeros((n,3)); ret[1:]=1e4*((off[1:]+div[1:])/off[:-1]-1)
def summ(out,held,w=None):
    w=np.ones(n,bool) if w is None else w
    net=out.sum(1); e=held[1:].mean(0)/3; b=np.r_[0,ret[1:]@e]; ex=net-b
    return {'net':round(float(net[w].mean()),3),'t_net':t(net[w]),'excess':round(float(ex[w].mean()),3),'t_excess':t(ex[w]),'nw5_excess':nw(ex[w]),'exposure':round(float(e.sum()),4)}
R={}
for name,Z in (('long_1550',A),('high_vix',V)):
    s=Z['signal']; r={}
    o,h=pnl(s,off,off); assert np.allclose(o.sum(1),Z['net'],atol=1e-9); r['base: official close both ways']=summ(o,h)
    r['last minute price both ways']=summ(*pnl(s,lm,lm)); r['first price after 15:50 both ways']=summ(*pnl(s,nxt,nxt))
    r['buy at first price after 15:50, sell at official close']=summ(*pnl(s,nxt,off)); r['buy at official close, sell at first price after 15:50']=summ(*pnl(s,off,nxt))
    late=(D>=np.datetime64('2018-10-29')); tr=np.ones((n,3)); tr[~late,1]=0
    r['no QQQ before 2018-10-29 (Nasdaq cut-off was 15:50:00)']=summ(*pnl(s,off,off,tradable=tr))
    for m in (0,1,2,4,8): r[f'cost x{m}']=summ(*pnl(s,off,off,cost=C*m))
    for j,f in enumerate(funds):
        tr=np.zeros((n,3)); tr[:,j]=1; r['only '+f]=summ(*pnl(s,off,off,tradable=tr))
    net=Z['net']; ex=net-Z['bench']; k=np.argsort(-net); kx=np.argsort(-ex); tot=net.sum(); totx=ex.sum()
    r['days that carry it']={'sum_net_bp':round(float(tot)),'sum_excess_bp':round(float(totx)),**{f'best {q} days':[round(float(net[k[:q]].sum())),round(float(ex[kx[:q]].sum()))] for q in (5,10,20,30)},
        'best 12':[(str(D[i]),round(float(net[i]),1)) for i in k[:12]],'worst 8':[(str(D[i]),round(float(net[i]),1)) for i in k[::-1][:8]],
        'days with a position held into them':int((Z['held_into']>0).any(1).sum()),'distinct entry days':int((Z['orders']&Z['signal']).any(1).sum())}
    w=~((D>=np.datetime64('2020-02-20'))&(D<=np.datetime64('2020-04-30'))); r['without 2020-02-20..04-30']=summ(o,h,w); r['without 2020']=summ(o,h,yr!=2020)
    r['only 2020-02-20..04-30']={'net sum bp':round(float(net[~w].sum())),'excess sum bp':round(float(ex[~w].sum())),'days':int((~w).sum())}
    prev=np.r_[np.nan,vix[1:]]
    # state known when the position was opened: VIX of the session before the entry day
    st=np.r_[np.nan,vix[:-1]]; sp=off[:,0]; ma=np.full(n,np.nan); cs=np.cumsum(np.r_[0,sp]); ma[199:]=(cs[200:]-cs[:-200])/200; up=np.r_[np.nan,(sp>ma)[:-1].astype(float)]; up[:200]=np.nan
    held=(Z['held_into']>0)
    def per(maskday):
        x=[];b=[]
        for j in range(3):
            q=held[:,j]&maskday; x.append(ret[q,j]); b.append(ret[maskday&~held[:,j]&(np.arange(n)>0),j])
        x=np.concatenate(x); b=np.concatenate(b); return {'fund nights':len(x),'gross bp a night after the signal':round(float(x.mean()),1) if len(x) else None,'gross bp a night without signal':round(float(b.mean()),1) if len(b) else None,'net bp of capital summed':round(float(net[maskday].sum())),'excess bp of capital summed':round(float(ex[maskday].sum()))}
    r['by VIX before the entry']={a:per(np.nan_to_num(st,nan=-1)>=lo if hi is None else (st>=lo)&(st<hi)) for a,lo,hi in (('under 13',0,13),('13-16',13,16),('16-20',16,20),('20-25',20,25),('25-35',25,35),('35 up',35,None))}
    r['by SPY against its 200-day mean']={'above':per(up==1),'below':per(up==0),'first 200 days':per(np.isnan(up)&(np.arange(n)>0))}
    r['by_year']={int(y):summ(o,h,yr==y) for y in np.unique(yr)}
    b=np.corrcoef(np.array([[0.]]) if False else (o[held.any(1)]).T); r['correlation of the three legs on held days']=np.round(b,2).tolist()
    sides=np.abs(np.diff(np.vstack([np.zeros(3),Z['signal'].astype(float)]),axis=0)).sum()/3
    g=net.sum()+Z['cost'].sum(); r['cost per side at which net is zero (bp)']=round(float(g/sides),1); r['cost per side at which excess is zero (bp)']=round(float((g-Z['bench'].sum())/sides),1); r['sides a year (of a third)']=round(float(sides*3/6),1)
    R[name]=r
json.dump(R,open(OUT+'worth.json','w'),indent=1); print(json.dumps(R,indent=1))
