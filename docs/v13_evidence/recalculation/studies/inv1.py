import pandas as pd, glob
D="<scratch>/sandbox/recompute-studies/market/datasets"
d=pd.read_parquet(f"{D}/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet"); d["date"]=pd.to_datetime(d["date"]).dt.date
print(d.dtypes)
def mins(y):
    m=pd.read_parquet(f"{D}/alpaca/SPY/underlying/trade/1m/v1/data/{y}.parquet"); ny=m.ts.dt.tz_convert("America/New_York")
    m["date"]=ny.dt.date; m["minute"]=ny.dt.hour*60+ny.dt.minute; return m
m=mins(2017); m19=mins(2019)
for day,mm in [("2017-01-25",m),("2017-04-17",m),("2019-01-11",m19)]:
    day=pd.Timestamp(day).date(); s=mm[mm.date==day]; dc=d[d.date==day].close.iloc[0]
    top=s.nlargest(3,"high")[["minute","high"]]
    print(day,"daily close",repr(float(dc)),"top bars",top.values.tolist())
day=pd.Timestamp("2017-01-03").date(); s=m[m.date==day].sort_values("minute"); o=s.open.iloc[0]
print("2017-01-03 open",o,"tgt",o*1.001,round(o*1.001,6),"stop",o*0.999,round(o*0.999,6))
print(s.head(8)[["minute","open","high","low","close"]].to_string())
print(m.dtypes)
