"""Independent MFE/MAE for two plan-1 trades from the raw option bars (no strata import)."""
import polars as pl
B = "<scratch>/sandbox/recompute-backtests/market/datasets/alpaca/SPY/options/trade/1m/v1/data"
for d, occ, ef, smfe, smae in [("2024-01-19", "SPY240119C00477000", 1.6583, 0.0, -51.53), ("2024-01-25", "SPY240125C00488000", 0.8343, 9.87, -36.13)]:
    df = pl.read_parquet(f"{B}/2024/{d}.parquet", columns=["ts", "occ", "close", "high", "low"]).filter(pl.col("occ") == occ)
    df = df.with_columns(ny=pl.col("ts").dt.convert_time_zone("America/New_York")).with_columns(m=pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).sort("ts")
    w = df.filter((pl.col("m") >= 575) & (pl.col("m") <= 634))  # bars ending 09:36 .. 10:35 (start 09:35 .. 10:34)
    w0 = df.filter((pl.col("m") >= 574) & (pl.col("m") <= 634))  # include the entry bar too
    for name, frame in (("bars ending after entry", w), ("incl entry bar", w0)):
        c = frame["close"]
        print(d, name, "mid-mark close: mfe", round((c.max() - ef) * 100, 2), "mae", round((c.min() - ef) * 100, 2),
              "| with exit slippage: mfe", round((c.max() * 0.97 - ef) * 100, 2), "mae", round((c.min() * 0.97 - ef) * 100, 2))
    print("   strata mfe", smfe, "mae", smae)
