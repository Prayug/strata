import json, os
from pathlib import Path
from strata.data.store import MarketStore
from strata.plan.toolkit import Toolkit
SB="<scratch>/sandbox/recompute-studies"
assert os.environ["STRATA_DATA_DIR"]==SB
tk=Toolkit(store=MarketStore(Path(SB)/"market"), results=Path(__file__).parent/"results_inv")
P={"start":"2017-01-03","end":"2017-01-03"}
lv=lambda p:{"type":"level","base":"open","percent":p}
def run(meas):
    out=tk.call("run_study",{"plan":{"kind":"study","symbol":"SPY","period":P,"measure":meas}})
    print(out.get("status"), out.get("headline") or out.get("error")); print("  ",json.dumps(out.get("figures"))[:400])
run({"type":"race","a":{"type":"reaches","level":lv(0.1),"side":"at_or_above"},"b":{"type":"reaches","level":lv(-0.1),"side":"at_or_below"},"from":"open","to":"close"})
run({"type":"statistics","value":{"type":"first_time","event":{"type":"reaches","level":lv(-0.1),"side":"at_or_below"},"from":"open","to":"close"}})
run({"type":"statistics","value":{"type":"first_time","event":{"type":"reaches","level":lv(0.1),"side":"at_or_above"},"from":"open","to":"close"}})
run({"type":"statistics","value":lv(-0.1)})
run({"type":"statistics","value":"open"})
