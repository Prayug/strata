import importlib.util, numpy as np, polars as pl
B="@V15_WORK@/"; W=B+"work/repl-Q/"
sp=importlib.util.spec_from_file_location("r",W+"repl_coins_relative_strength.py"); R=importlib.util.module_from_spec(sp); sp.loader.exec_module(R)
f=np.load(B+"registry/vec/dev-1d8c06846903a3fa-acf98588.npz"); fb=f["net"]-f["excess"]; fd=f["dates"].astype("datetime64[D]")
a=R.run(B+"dev")
d=pl.read_parquet(B+"ext/part8/clean/dev/cm_daily.parquet")
x=d.filter(pl.col("asset")=="leo_eth").select("date",pl.col("price").alias("pe"),pl.col("cap").alias("ce")).join(d.filter(pl.col("asset")=="leo_eos").select("date",pl.col("price").alias("po"),pl.col("cap").alias("co")),on="date").sort("date")
q=x.filter((pl.col("pe")/pl.col("po")-1).abs()>1e-9).with_columns(((pl.col("pe")/pl.col("po")-1)*1e4).alias("gap_bp"))
print("days LEO rows differ",len(q),q["date"].min(),q["date"].max())
with pl.Config(tbl_rows=60): print(q)
df=np.abs(fb-a["bench"]); big=fd[df>.1]; print("yardstick days off >0.1:",len(big),big[0],big[-1]); print([str(z) for z in big])
print("days off >1e-6:",(df>1e-6).sum(), [str(z) for z in fd[df>1e-6]][:3],[str(z) for z in fd[df>1e-6]][-3:])
print("LEO listed weeks 2019-11..2020-02:",[l["decision"] for l in a["lists"] if "leo" in l["listed"] and "2019-11"<l["decision"]<"2020-03"])
# try other prices for LEO, without touching my file
base=R.load
def variant(kind):
    def g(root,ext,last=None):
        days,names,P,C,rate,info=base(root,ext,last); j=names.index("leo")
        i=(x["date"].to_numpy().astype("datetime64[D]")-days[0]).astype(int)
        pe,po,ce,co=(x[k].to_numpy() for k in ("pe","po","ce","co"))
        P=P.copy(); P[i,j]={"eos":po,"capweighted":(ce+co)/(ce/pe+co/po),"mean":(pe+po)/2}[kind]
        return days,names,P,C,rate,info
    return g
for k in ("eos","capweighted","mean"):
    R.load=variant(k); b=R.run(B+"dev")
    print(k,"largest gap yardstick",np.abs(fb-b["bench"]).max(),"net",np.abs(f["net"]-b["net"]).max(),"days>0.1",(np.abs(fb-b["bench"])>.1).sum(),"bench mean",b["bench"].mean())
R.load=base
print("traded flag of the first equals coins held:",np.array_equal(f["traded"],a["coin_weight"]>0),(a["coin_weight"]>0).sum())
r=pl.read_parquet(B+"ext/part8/clean/dev/ranking_archive.parquet").filter(pl.col("slug").str.contains("leo")).filter((pl.col("ts").dt.date()>=pl.date(2019,11,1))&(pl.col("ts").dt.date()<=pl.date(2020,3,31))).select("ts","slug","price","cap").sort("ts")
print(r)
