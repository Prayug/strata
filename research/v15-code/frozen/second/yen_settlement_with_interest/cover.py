# presence and clock only: no returns of the rule
import polars as pl, numpy as np
f="@V15_WORK@/ext/part2/clean/dev/USDJPY_1m.parquet"
d=pl.read_parquet(f,columns=["ts_utc","ts_ny","open","close"])
t=d["ts_utc"].dt.epoch("s").to_numpy()//60
assert (np.diff(t)>0).all()
ny=d["ts_ny"].dt.epoch("s").to_numpy()//60
off=t-ny
print("utc minus ny offsets (min):",dict(zip(*np.unique(off,return_counts=True))))
# offsets vs the official NY zone
z=d.select((pl.col("ts_utc").dt.convert_time_zone("America/New_York").dt.replace_time_zone(None)==pl.col("ts_ny")).all())
print("ts_ny equals the official New York time of ts_utc:",z.item())
o=d["open"].to_numpy(); c=d["close"].to_numpy()
print("non finite / <=0:",(~np.isfinite(o)).sum(),(o<=0).sum(), "min max",o.min(),o.max())
# clock: mean absolute one minute move per UTC minute, by US season and era
tk=t+540; mod=tk%1440; day=tk//1440
wd=(day+3)%7  # 0=Mon
yr=(np.datetime64("1970-01-01")+day.astype("timedelta64[D]")).astype("datetime64[Y]").astype(int)+1970
r=np.abs(np.log(c/o))*1e4
for era,(a,b) in {"2010-15":(2010,2015),"2016-18":(2016,2018),"2019-21":(2019,2021)}.items():
  for name,of in (("US summer",240),("US winter",300)):
    m=(off==of)&(yr>=a)&(yr<=b)&(wd<5)
    s=np.bincount(mod[m],r[m],1440)/np.maximum(np.bincount(mod[m],minlength=1440),1)
    w=lambda h,mi:s[h*60+mi]
    print(era,name,"Tokyo 08:59 %.2f 09:00 %.2f | 09:53 %.2f 09:54 %.2f 09:55 %.2f 09:56 %.2f | 10:00 %.2f 11:00 %.2f"%(w(8,59),w(9,0),w(9,53),w(9,54),w(9,55),w(9,56),w(10,0),w(11,0)), "top minute 08:00-12:00:", "%02d:%02d"%divmod(480+int(s[480:720].argmax()),60))
# mismatch weeks from 2019: US summer/Europe winter
