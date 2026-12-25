import sys, datetime as dt, numpy as np
R="@V15_WORK@"; D=R+"/work/repl-A"; sys.path.insert(0,D)
import repl_eurusd_moved_fixing as E
ts,op,cl=E.load_minutes(R+"/dev",("dev",)); a=np.load(D+"/own_euro.npz"); b=np.load(f"{R}/registry/vec/dev-f4fb874d4de38b6d-8c74ed16.npz"); fb=dict(zip(b["dates"].tolist(),b["traded"].tolist()))
late=[]
for x,t in zip(a["dates"],a["traded"]):
    day=dt.date.fromisoformat(str(x)); row=[]
    for u in (E.utc_minute(day,2,0,E.NY),E.utc_minute(day,14,15 if day<E.MOVE else 0,E.FRA)):
        i=np.searchsorted(ts,u); row.append((int(u-ts[i-1]) if i>0 else None,int(ts[i]-u) if i<ts.size else None))
    if not t or row[0][1]>0 or row[1][1]>0: print(day,"mine",bool(t),"first",fb.get(int(np.datetime64(x,'D').astype(int)),"absent"),"minutes since last quote / to next: entry",row[0],"exit",row[1])
