import numpy as np, sys
R="@V15_WORK@"; D=R+"/work/repl-A"; sys.path.insert(0,D)
import repl_bf_month_end_duration as B
r=B.run(R+"/dev"); d,y10,m3,_=B.load_yields(R+"/dev",("dev",)); z=np.load(D+"/cmp_bond_tmp.npz"); fn,fb,ft=z["fn"],z["fb"],z["ft"]
n=np.r_[0,(d[1:]-d[:-1]).astype(int)]; c=np.r_[np.nan,y10[:-1]]/100; y=y10/100; pm=np.r_[np.nan,m3[:-1]]/100
mid=ft&np.r_[False,ft[:-1]]&np.r_[ft[1:],False]
def closed(T): v=(1+y/2)**(-2*T); return c/y*(1-v)+v
best=None
for bn,basis in (("365",365.),("365.25",365.25)):
    for cn,coup in (("c n/365",c*n/365),("c n/365.25",c*n/365.25),("c n/360",c*n/360)):
        for fnm,fin in (("m3 n/365",pm*n/365),("m3 n/360",pm*n/360),("m3 n/365.25",pm*n/365.25),("(1+m3/2)^(2n/365)-1",(1+pm/2)**(2*n/365)-1)):
            x=(closed(10-n/basis)+coup-1-fin)*1e4; q=np.abs(fn[mid]-x[mid]); q=q[np.isfinite(q)]; k=(q.max(),basis,cn,fnm)
            if best is None or k<best: best=k
            print(f"closed form T=10-n/{bn}, coupon {cn}, bill {fnm}: max abs {q.max():.6f} mean {q.mean():.6f}")
print("best",best)
