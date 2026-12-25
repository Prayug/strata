import numpy as np, sys
R="@V15_WORK@"; D=R+"/work/repl-A"; sys.path.insert(0,D)
import repl_bf_month_end_duration as B
d,*_=B.load_yields(R+"/dev",("dev",)); s=B.scheduled_sessions(1981,2021); s=s[(s>=d[0])&(s<=d[-1])]
a=np.setdiff1d(d,s); b=np.setdiff1d(s,d); print("yield on a day not scheduled",a.size,[str(x) for x in a]); print("scheduled day without a yield",b.size,[str(x) for x in b])
r=B.run(R+"/dev"); print(len(r["trades"]),r["skipped"],[ (t["entry"],t["exit"],t["sessions"],round(t["net"],2)) for t in r["trades"] if t["sessions"]!=3])
n=np.array([t["net"] for t in r["trades"]]); print("mean per trade",n.mean(),"n",n.size, "bench", np.mean([t["bench"] for t in r["trades"]]))
f=B.scheduled_sessions(2022,2027); m=f.astype("datetime64[M]"); print("later years sessions a year",{y:int((f.astype("datetime64[Y]").astype(int)+1970==y).sum()) for y in range(2022,2028)}, [str(x) for x in B.holidays(2024)], [str(x) for x in B.holidays(2026)])
