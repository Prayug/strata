# the calendar alone: no prices
import importlib.util, numpy as np
s=importlib.util.spec_from_file_location("r","@V15_WORK@/work/repl-O/repl_yen_tokyo_fix.py"); r=importlib.util.module_from_spec(s); s.loader.exec_module(r)
wdn="Mon Tue Wed Thu Fri Sat Sun".split()
for y in range(2010,2028):
    h=sorted(x for x in r.national_holidays(y,y) if str(x)[:4]==str(y)); print(y,len(h)," ".join(str(x)[5:]+wdn[r._wd(x)][0:2] for x in h))
# official list of the Cabinet Office page read today (2026, 2027)
off={2026:"01-01 01-12 02-11 02-23 03-20 04-29 05-03 05-04 05-05 05-06 07-20 08-11 09-21 09-22 09-23 10-12 11-03 11-23",2027:"01-01 01-11 02-11 02-23 03-21 03-22 04-29 05-03 05-04 05-05 07-19 08-11 09-20 09-23 10-11 11-03 11-23"}
for y,l in off.items():
    m=sorted(str(x)[5:] for x in r.national_holidays(y,y) if str(x)[:4]==str(y)); print(y,"equals the official list:",m==l.split())
days,bus,settle,lab=r.calendar(np.datetime64("2010-01-01"),np.datetime64("2021-12-31"))
y=days.astype("datetime64[Y]").astype(int)+1970; wd=r._wd(days)
for k in range(2010,2022):
    m=y==k; print(k,"business days",int((bus&m).sum()),"settlement days",int((settle&m).sum()),"Tue-Fri",int((settle&m&(wd>=1)&(wd<=4)).sum()),"other Tue-Fri",int((bus&~settle&m&(wd>=1)&(wd<=4)).sum()))
print("total", int(settle.sum()), int((settle&(wd>=1)&(wd<=4)).sum()))
print("rolled over the new year:",[ (str(days[k]),v) for k,v in lab.items() if str(days[k])[5:7]=="12" and "5" in v and int(str(days[k])[8:])>10])
