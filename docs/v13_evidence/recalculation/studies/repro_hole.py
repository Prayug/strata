"""recompute-studies-1: a data hole inside a session Strata treats as whole is counted as 'the event did not happen'.
Run (cwd backend/): STRATA_DATA_DIR=<sandbox> STRATA_NO_DOTENV=1 STRATA_OFFLINE=1 STRATA_SECRET_STORE=file .venv/bin/python repro_hole.py
QQQ 2016-02-22: Alpaca has no bar from 10:26 to 11:11 (a QQQ-only gap; QQQ trades every minute). A level 50% below the open is
reached by ANY bar, so 'touches at_or_above between 10:30 and 11:00' is true on every session that has data in the window."""
import json, os
from pathlib import Path
import polars as pl
SB = "<scratch>/sandbox/recompute-studies"
assert os.environ.get("STRATA_DATA_DIR") == SB
f = f"{SB}/market/datasets/alpaca/QQQ/underlying/trade/1m/v1/data/2016.parquet"
m = pl.read_parquet(f).with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").alias("ny"))
day = m.filter(pl.col("ny").dt.date() == pl.date(2016, 2, 22)).with_columns((pl.col("ny").dt.hour().cast(pl.Int32) * 60 + pl.col("ny").dt.minute().cast(pl.Int32)).alias("mi"))
inwin = day.filter((pl.col("mi") >= 630) & (pl.col("mi") < 660))
print("raw: QQQ 2016-02-22 bars", day.height, "| bars in 10:30-11:00:", inwin.height, "| last bar before 11:00 starts at minute",
      day.filter(pl.col("mi") < 660)["mi"].max())
from strata.data.store import MarketStore
from strata.plan.toolkit import Toolkit
tk = Toolkit(store=MarketStore(Path(SB) / "market"), results=Path(__file__).parent / "results_inv")
lvl = {"type": "level", "base": "open", "percent": -50}
out = tk.call("run_study", {"plan": {"kind": "study", "symbol": "QQQ", "period": {"start": "2016-02-19", "end": "2016-02-23"}, "measure": {
    "type": "frequency", "outcome": {"type": "touches", "level": lvl, "side": "at_or_above", "from": "10:30", "to": "11:00"}}}})
fm = out["figures"]["measure"]
print(f"touches   observed: {fm['k']} of {fm['n']}, outcome_unknown {fm['outcome_unknown']} ({out['status']})   expected: 2 of 2, outcome_unknown 1")
out2 = tk.call("run_study", {"plan": {"kind": "study", "symbol": "QQQ", "period": {"start": "2016-02-22", "end": "2016-02-22"}, "measure": [
    {"type": "statistics", "value": {"type": "highest", "from": "10:30", "to": "11:00"}}, {"type": "statistics", "value": {"type": "price", "at": "11:00"}}]}})
h = out2["figures"]["measure"]; p = out2["more"][0]["figures"]["measure"] if out2.get("more") else None
print(f"highest   observed: n {h['n']}, no_value {h['no_value']}   (same empty window: no value)")
print(f"price@11  observed: {p and p['mean']} with no note   expected: no value or a stated staleness (last bar 10:25)")
