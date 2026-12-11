"""Finding recompute-backtests-1: official closes carry float32 noise and are used unrounded at settlement.
Reads stored Strata outputs of this folder (plans 7, 10, 11, run on the sandbox) and the raw daily close; prints observed vs expected."""
import json, datetime as dt
import polars as pl
O = "<scratch>/findings/recompute-backtests"
D = "<scratch>/sandbox/recompute-backtests/market/datasets/yahoo/{}/underlying/trade/1d/v1/data/daily.parquet"
iwm = pl.read_parquet(D.format("IWM")).filter(pl.col("date") == dt.date(2025, 7, 1))["close"][0]
print(f"IWM official close 2025-07-01 stored as {iwm!r}; rounded {round(iwm, 2)}")
t10 = json.load(open(f"{O}/strata_10_trades.json"))[0]; r10 = json.load(open(f"{O}/strata_10_result.json"))
print("plan 10 (that one day): leg", t10["legs"][0], "| expected exit value 0.01 (218.01 - 218)  | status:", r10["status"])
t11 = [t for t in json.load(open(f"{O}/strata_11_trades.json")) if t["entry"].startswith("2025-07-01")][0]
r11 = json.load(open(f"{O}/strata_11_result.json"))
print("plan 11 (2024-2026): trade", t11["trade"], t11["legs"][0], "| status:", r11["status"], "| audit prices read for", r11["check"]["coverage"]["prices_read_for"], "of", r11["check"]["coverage"]["trades"])
f7 = json.load(open(f"{O}/strata_7_result.json"))["figures"]["net_pnl"]; s7 = sum(t["pnl"] for t in json.load(open(f"{O}/strata_7_trades.json")))
print(f"plan 7: figures net_pnl {f7:.4f}; sum of the 720 displayed trades {s7:.2f}; exact with closes rounded to cents -9990.51 (float_close_check.py)")
