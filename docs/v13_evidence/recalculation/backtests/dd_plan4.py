"""Plan 4: reproduce Strata's drawdown with the overnight position marked at each session close (independent of strata)."""
import polars as pl, json, datetime as dt
from pathlib import Path
O = Path(__file__).parent
B = Path("<scratch>/sandbox/recompute-backtests/market/datasets/alpaca/SPY/options/trade/1m/v1/data")
m = pl.read_parquet(O / "mine_4.parquet")
drop = [dt.date.fromisoformat(x) for x in ["2025-03-10", "2025-04-04", "2025-04-09", "2025-04-21", "2026-11-05"]]
m = m.filter(~pl.col("date").is_in(drop)).sort("date")
def last_close(d, occ):
    df = pl.read_parquet(B / str(d.year) / f"{d}.parquet", columns=["ts", "occ", "close"]).filter(pl.col("occ") == occ)
    df = df.with_columns(ny=pl.col("ts").dt.convert_time_zone("America/New_York")).filter(pl.col("ny").dt.date() == d).sort("ts")
    return df["close"][-1] if df.height else None
realized = {}
for t in m.iter_rows(named=True):
    realized[t["exit_date"]] = realized.get(t["exit_date"], 0) + t["pnl"]
days = sorted(set(m["date"].to_list()) | set(realized))
for variant in ("mark_less_entry_comm", "mark_no_comm"):
    cum = 0; v_hi = 1e5; dd = 0; peak_day = trough_day = None
    for d in days:
        cum += realized.get(d, 0)
        op = m.filter(pl.col("date") == d)
        unreal = 0
        for t in op.iter_rows(named=True):
            mk = last_close(d, t["occ"])
            unreal += (mk - t["entry_fill"]) * 100 - (0.70 if variant == "mark_less_entry_comm" else 0)
        v = 1e5 + cum + unreal
        if v_hi - v > dd: dd = v_hi - v; trough_day = d
        v_hi = max(v_hi, v)
    print(variant, "max drawdown", round(dd, 2), "trough", trough_day)
print("strata", json.load(open(O / "strata_4_result.json"))["figures"]["max_drawdown_dollars"])
