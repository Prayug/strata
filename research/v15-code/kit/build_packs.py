"""Cuts the private clone of Strata's store into packs. Development packs hold nothing after the development window; validation packs are
sealed for the evaluator; SPY, QQQ, IWM and index futures from 2025-01-02 to 2026-12-10 are never written anywhere."""
import glob, json, os, shutil, sys
from datetime import date
from pathlib import Path
import numpy as np, polars as pl
from strata.core import calendar as cal

W = Path(os.environ["V15_W"]); STORE = W / "vault/data/market"; DS = STORE / "datasets"
SYMS = ("SPY", "QQQ", "IWM"); FIELDS = ("open", "high", "low", "close", "volume")
END = {"dev": date(2021, 12, 31), "val": date(2024, 12, 31)}

def minutes(root: Path, last: date):
    raw = {}
    for s in SYMS:
        files = [f for f in sorted(glob.glob(str(DS / f"alpaca/{s}/underlying/trade/1m/v1/data/*.parquet"))) if int(Path(f).stem[:4]) <= last.year]
        d = pl.concat([pl.read_parquet(f) for f in files]).with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("et"))
        d = d.with_columns(pl.col("et").dt.date().alias("d"), (pl.col("et").dt.hour().cast(pl.Int32) * 60 + pl.col("et").dt.minute().cast(pl.Int32) - 570).alias("m"))
        raw[s] = d.filter((pl.col("m") >= 0) & (pl.col("m") < 390) & (pl.col("d") <= last)).unique(["d", "m"], keep="first").sort("d", "m")
    days = sorted(set().union(*[set(r["d"].unique().to_list()) for r in raw.values()]))
    nm = np.array([cal.session_minutes(x) for x in days], np.int64); idx = {x: i for i, x in enumerate(days)}
    out = root / "us_1m"; out.mkdir(parents=True, exist_ok=True); small = {}
    for s, d in raw.items():
        B = np.full((5, len(days), 390), np.nan); r = d["d"].replace_strict(idx, return_dtype=pl.Int64).to_numpy(); m = d["m"].to_numpy(); ok = m < nm[r]
        for j, c in enumerate(FIELDS): B[j, r[ok], m[ok]] = d[c].to_numpy()[ok]
        np.save(out / f"{s}.npy", B)
        ca = pl.read_parquet(STORE / f"reference/corporate_actions/{s}.parquet"); dv, sp = np.zeros(len(days)), np.ones(len(days))
        for ex, act, ratio, amt in ca.select("ex_date", "action", "ratio", "amount").iter_rows():
            if ex in idx:
                if act == "dividend" and amt: dv[idx[ex]] += amt
                if act == "split" and ratio: sp[idx[ex]] *= ratio
        small[f"div_{s}"], small[f"split_{s}"] = dv, sp
    v = pl.read_parquet(glob.glob(str(DS / "cboe/VIX/underlying/index/1d/v1/data/**/*.parquet"), recursive=True)).select("date", "close"); vd = dict(v.iter_rows())
    vix_prev = np.array([np.nan] + [vd.get(days[i - 1], np.nan) for i in range(1, len(days))])
    np.savez(out / "cal.npz", dates=np.array(days, "datetime64[D]").astype(np.int64), nm=nm, vix_prev=vix_prev, **small)
    return len(days)

def daily(root: Path, last: date):
    rows = []
    for s in (*SYMS, "VIX"):
        src = "yahoo/%s/underlying/trade/1d/v1" % s if s != "VIX" else "cboe/VIX/underlying/index/1d/v1"
        d = pl.read_parquet(glob.glob(str(DS / src / "data/**/*.parquet"), recursive=True)).filter(pl.col("date") <= last)
        d = d.select(pl.lit(s).alias("symbol"), "date", *[pl.col(c).cast(pl.Float64) if c in d.columns else pl.lit(None, pl.Float64).alias(c) for c in FIELDS])
        if s != "VIX":
            ca = pl.read_parquet(STORE / f"reference/corporate_actions/{s}.parquet")
            dv = ca.filter(pl.col("action") == "dividend").group_by("ex_date").agg(pl.col("amount").sum().alias("div")).rename({"ex_date": "date"})
            sp = ca.filter(pl.col("action") == "split").group_by("ex_date").agg(pl.col("ratio").product().alias("split")).rename({"ex_date": "date"})
            d = d.join(dv, on="date", how="left").join(sp, on="date", how="left").with_columns(pl.col("div").fill_null(0.0), pl.col("split").fill_null(1.0))
        else: d = d.with_columns(pl.lit(0.0).alias("div"), pl.lit(1.0).alias("split"))
        rows.append(d)
    pl.concat(rows).sort("symbol", "date").write_parquet(root / "us_daily.parquet")
    f = [pl.read_parquet(glob.glob(str(DS / f"cnbc/{r}.c/futures/trade/1d/v1/data/**/*.parquet"), recursive=True)).select(pl.lit(r).alias("root"), pl.col("ts" if False else "date"), *FIELDS).filter(pl.col("date") <= last) for r in ("ES", "NQ", "RTY", "YM")]
    pl.concat(f).sort("root", "date").write_parquet(root / "fut_daily.parquet")
    b = pl.read_parquet(glob.glob(str(DS / "bitstamp/BTC.spot/spot/trade/1d/v1/data/**/*.parquet"), recursive=True)).filter(pl.col("date") <= last); b.write_parquet(root / "btc_daily.parquet")

def chains(root: Path, first: date, last: date):
    out = root / "spy_chains_eod"; out.mkdir(parents=True, exist_ok=True); n = 0
    cols = ["ts", "expiration", "strike", "right", "bid", "ask", "bid_size", "ask_size", "last", "volume", "open_interest", "iv", "delta", "underlying_price"]
    for y in range(first.year, last.year + 1):
        fs = [f for f in sorted(glob.glob(str(DS / f"github_eod/SPY/options/quote/EOD/v1/data/{y}/*.parquet"))) if first <= date.fromisoformat(Path(f).stem) <= last]
        d = pl.concat([pl.read_parquet(f, columns=cols) for f in fs]).with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").dt.date().alias("date")).drop("ts").sort("date", "expiration", "strike", "right")
        d.write_parquet(out / f"{y}.parquet", compression="zstd", row_group_size=200_000); n += d.height; del d
    return n

def opt(root: Path, y0: str, y1: str):
    n = 0
    for s in SYMS:
        o = root / "opt_1m" / s; o.mkdir(parents=True, exist_ok=True)
        for f in sorted(glob.glob(str(DS / f"alpaca/{s}/options/trade/1m/v1/data/*/*.parquet"))):
            if y0 <= Path(f).stem <= y1: shutil.copyfile(f, o / Path(f).name); n += 1
    return n

if __name__ == "__main__":
    which = sys.argv[1]; root = W / ("dev" if which == "dev" else "sealed/val"); root.mkdir(parents=True, exist_ok=True); last = END[which]
    print("sessions", minutes(root, last)); daily(root, last)
    print("chain rows", chains(root, date(2020, 1, 2), date(2022, 12, 30) if which == "dev" else date(2024, 12, 31)))
    print("option files", opt(root, "2024-01-18", "2024-12-31") if which == "dev" else opt(root, "2025-01-02", "2025-12-31"))
    d = np.load(root / "us_1m/cal.npz")["dates"].astype("datetime64[D]"); first = np.datetime64("2016-01-04") if which == "dev" else d[d >= np.datetime64("2022-01-03")][5]
    (root / "meta.json").write_text(json.dumps({"split": which, "trade_from": str(first), "trade_to": str(last), "intraday_sessions": int(d.size), "last_session": str(d[-1])}))
    print(json.loads((root / "meta.json").read_text()))
