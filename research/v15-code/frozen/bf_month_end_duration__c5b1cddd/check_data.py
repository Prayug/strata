# data checks only: dates, gaps, availability. No returns are printed.
import numpy as np, v15kit as K
import polars as pl
d = K.ext("part1/fed_h15_treasury_cmt").sort("date")
print(d.columns, d.height, d["date"].min(), d["date"].max())
for c in ("m1","m3","m6","y1","y2","y5","y7","y10","y20","y30"):
    q = d.filter(pl.col(c).is_not_null()); 
    g = q["date"].to_numpy().astype("datetime64[D]"); 
    gap = np.diff(g).astype(int); big = np.flatnonzero(gap > 20)
    print(c, q.height, g[0], g[-1], "holes>20d:", [(str(g[i]), str(g[i+1])) for i in big])
P = K.load_bonds(); dt = P["dates"]
print("rows", dt.size, "xs10 first", dt[np.isfinite(P["UST10.xs"])][0], "nan after first", int((~np.isfinite(P["UST10.xs"][dt >= np.datetime64("1981-10-01")])).sum()))
# weekdays missing in H.15 since 1981-09
a = np.arange(np.datetime64("1981-09-01"), np.datetime64("2022-01-01")); wd = (a.astype(int) + 3) % 7
miss = a[(wd < 5) & ~np.isin(a, dt)]
import datetime as D
def easter(y):
    a=y%19;b=y//100;c=y%100;d=b//4;e=b%4;f=(b+8)//25;g=(b-f+1)//3;h=(19*a+b-d-g+15)%30;i=c//4;k=c%4;l=(32+2*e+2*i-h-k)%7;m=(a+11*h+22*l)//451;mo=(h+l-7*m+114)//31;da=(h+l-7*m+114)%31+1
    return D.date(y,mo,da)
def nth(y,m,w,n):
    x=D.date(y,m,1); x+=D.timedelta((w-x.weekday())%7+7*(n-1)); return x
def last(y,m,w):
    x=D.date(y+(m==12),m%12+1,1)-D.timedelta(1); return x-D.timedelta((x.weekday()-w)%7)
def obs(x): return x-D.timedelta(1) if x.weekday()==5 else (x+D.timedelta(1) if x.weekday()==6 else x)
H={}
for y in range(1981,2023):
    for n,x in (("ny",obs(D.date(y,1,1))),("mlk",nth(y,1,0,3)),("pres",nth(y,2,0,3)),("gf",easter(y)-D.timedelta(2)),("mem",last(y,5,0)),("jun",obs(D.date(y,6,19))),("jul4",obs(D.date(y,7,4))),("lab",nth(y,9,0,1)),("col",nth(y,10,0,2)),("vet",obs(D.date(y,11,11))),("thx",nth(y,11,3,4)),("xmas",obs(D.date(y,12,25)))): H[np.datetime64(x)]=n
print("missing weekdays not a standard holiday:", [str(x) for x in miss if x not in H])
print("good fridays present in H15:", [str(x) for x,n in H.items() if n=="gf" and np.isin(x, dt)])
from collections import Counter
print(Counter(H[x] for x in miss if x in H)); 
print("holidays present:", [(str(x),n) for x,n in H.items() if n!="gf" and np.isin(x,dt) and x>=np.datetime64("1981-09-01")][:60])
# last row per month against last weekday
m = dt.astype("datetime64[M]"); lastrow = np.r_[m[1:]!=m[:-1], True]; T = dt[lastrow]
odd=[]
for x in T[T>=np.datetime64("1981-09-01")]:
    e=(x.astype("datetime64[M]")+1).astype("datetime64[D]")-1
    while (e.astype(int)+3)%7>4: e-=1
    if e!=x: odd.append((str(x),str(e),H.get(e)))
print("months whose last row is not the last weekday:", odd)
