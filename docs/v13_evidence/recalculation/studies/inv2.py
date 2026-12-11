import pandas as pd, json
D="<scratch>/sandbox/recompute-studies/market/datasets"
m=pd.read_parquet(f"{D}/alpaca/SPY/underlying/trade/1m/v1/data/2017.parquet"); ny=m.ts.dt.tz_convert("America/New_York")
m["date"]=ny.dt.date.astype(str); m["minute"]=ny.dt.hour*60+ny.dt.minute
s=m[m.date=="2017-01-03"].sort_values("minute"); o=s.open.iloc[0]
for k in ["tgt","stop"]:
    lv=o*1.001 if k=="tgt" else o*0.999
    hit=s[(s.high>=lv)] if k=="tgt" else s[(s.low<=lv)]
    print(k,lv,hit[["minute","open","high","low","close"]].head(3).values.tolist())
r=json.load(open("rec_14_tight_0.1.json"))
print(list(r.keys()))
mi=json.load(open("mine_14.json")); print(list(mi.keys())[:20])
