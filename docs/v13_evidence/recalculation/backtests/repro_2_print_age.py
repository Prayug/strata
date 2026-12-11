"""Finding recompute-backtests-2: a bar that ENDED 300 s before T is accepted (its trade is 300-359 s old) and described as
'5 minutes old'; a bar ending at T is described as 'printed 0s earlier'. Plan 6 trade 96 (QQQ 2024-06-20, exit 14:00)."""
import json, datetime as dt
import polars as pl
B = "<scratch>/sandbox/recompute-backtests/market/datasets/alpaca/QQQ/options/trade/1m/v1/data/2024/2024-06-20.parquet"
O = "<scratch>/findings/recompute-backtests"
m = pl.read_parquet(f"{O}/mine_6.parquet").filter(pl.col("date") == dt.date(2024, 6, 20)).row(0, named=True)
for occ in (m["occ"], m["occ2"]):
    df = pl.read_parquet(B, columns=["ts", "occ", "close"]).filter(pl.col("occ") == occ).with_columns(ny=pl.col("ts").dt.convert_time_zone("America/New_York"))
    last = df.filter(pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32) < 840).sort("ts").tail(1)
    st = last["ny"][0]
    print(f"{occ}: last bar before 14:00 starts {st.time()} -> its trades printed between {st.time()} and {(st + dt.timedelta(seconds=59)).time()}, "
          f"i.e. {(840 - (st.hour * 60 + st.minute)) * 60 - 59}-{(840 - (st.hour * 60 + st.minute)) * 60} s before 14:00; close {last['close'][0]}")
print("Strata get_trade 96 (f76cf1f6205a): price_age_seconds 300, note 'at the contract's last trade, which was 5 minutes old', kind older_trade")
print("Expected by the stated rule 'the last trade printed in the five minutes before the moment': no price from that bar (> 300 s old)")
