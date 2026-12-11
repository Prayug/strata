"""Independent loaders for verification (no strata import). Read-only on the sandbox."""
import polars as pl, numpy as np, glob, os, json
SB = "<scratch>/sandbox/users"
DS = SB + "/market/datasets"
PR = SB + "/plan_results"

def result(rid):
    return json.load(open(f"{PR}/{rid}.json"))

def daily(sym):
    d = pl.read_parquet(f"{DS}/yahoo/{sym}/underlying/trade/1d/v1/data/daily.parquet").drop_nulls("close").sort("date")
    return d.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")])

def minutes(sym):
    frames = []
    for prov in ("alpaca", "yahoo"):
        for f in sorted(glob.glob(f"{DS}/{prov}/{sym}/underlying/trade/1m/v1/data/*.parquet")):
            frames.append(pl.read_parquet(f).select("ts", "open", "high", "low", "close", "volume").with_columns(pl.lit(prov).alias("prov")))
    m = pl.concat(frames).drop_nulls(["open", "high", "low", "close"])
    m = m.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("et"))
    m = m.with_columns(pl.col("et").dt.date().alias("d"), (pl.col("et").dt.hour().cast(pl.Int32) * 60 + pl.col("et").dt.minute().cast(pl.Int32)).alias("m"))
    m = m.with_columns([pl.col(c).round(4) for c in ("open", "high", "low", "close")])
    # per session one provider: alpaca if it spans the session, else yahoo if it spans, else most bars
    per = m.filter((pl.col("m") >= 570) & (pl.col("m") < 960)).group_by("d", "prov").agg(pl.col("m").min().alias("f"), pl.col("m").max().alias("l"), pl.len().alias("n"))
    per = per.with_columns(pl.when(pl.col("l") < 800).then(780).otherwise(960).alias("C"))
    per = per.with_columns(((pl.col("f") <= 585) & (pl.col("l") + 1 >= pl.col("C") - 15)).alias("whole"),
                           pl.when(pl.col("prov") == "alpaca").then(0).otherwise(1).alias("r"))
    pick = per.sort(["d", "whole", "n", "r"], descending=[False, True, True, False]).group_by("d", maintain_order=True).first()
    m = m.join(pick.select("d", "prov", "C", "whole"), on=["d", "prov"], how="inner")
    m = m.filter((pl.col("m") >= 570) & (pl.col("m") < pl.col("C")))
    return m.sort("ts")
