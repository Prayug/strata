"""REAL SPY (sandbox). The analysis sentence for measure A of horizon_gaps.py (the month's final close above this close)."""
import os
assert os.environ["STRATA_DATA_DIR"].startswith("/private/tmp/")
from strata.data.store import MarketStore
from strata.plan import result, insight, schema as S
cond = {"type": "compare", "left": "prev_close", "op": "<", "right": {"type": "rolling", "stat": "mean", "value": "close", "sessions": 50, "ending_day": -1}}
m = {"type": "frequency", "outcome": {"type": "compare", "left": {"type": "period_close", "unit": "month", "offset": 0}, "op": ">", "right": "close"}}
r = result.run_study(S.Study.model_validate({"symbol": "SPY", "where": [cond], "measure": m}), MarketStore())
print(r.get("headline"))
for f in insight.study(r)["findings"]:
    if f.get("kind") in ("sample", "baseline") or "chance" in str(f.get("text")):
        print("-", f.get("kind"), "|", f.get("level"), "|", f.get("text"))
