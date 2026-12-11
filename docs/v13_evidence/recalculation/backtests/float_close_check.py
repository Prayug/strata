"""Plan 7: is Strata's net (-9990.48) vs the sum of its displayed trades (-9990.51) explained by the float32-noisy official close?
Recompute the 720 trades with the RAW stored close (as Strata reads it) and with the close rounded to cents."""
import json, datetime as dt
import polars as pl
O = "<scratch>/findings/recompute-backtests"
B = "<scratch>/sandbox/recompute-backtests/market/datasets/yahoo/SPY/underlying/trade/1d/v1/data/daily.parquet"
raw = dict(zip(*pl.read_parquet(B).select("date", "close").to_dict(as_series=False).values()))
m = pl.read_parquet(f"{O}/mine_7.parquet").filter(pl.col("date") != dt.date(2026, 11, 5))
for name, close_of in (("raw stored close", lambda d: raw[d]), ("close rounded to cents", lambda d: round(raw[d], 2))):
    tot = 0.0; tot_rounded_trades = 0.0
    for t in m.iter_rows(named=True):
        v = max(close_of(t["date"]) - t["strike"], 0.0)
        v = v if v >= 0.01 - 1e-9 else 0.0
        p = (v - t["entry_fill"]) * 100 - 0.70
        tot += p; tot_rounded_trades += round(p, 2)
    print(f"{name:24s} net {tot:.4f}   sum of trades rounded to cents {tot_rounded_trades:.2f}")
s = json.load(open(f"{O}/strata_7_result.json"))["figures"]["net_pnl"]
print("strata figures net_pnl", s, " strata sum of displayed trades", round(sum(t["pnl"] for t in json.load(open(f"{O}/strata_7_trades.json"))), 2))
