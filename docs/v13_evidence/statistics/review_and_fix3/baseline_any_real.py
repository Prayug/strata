"""REAL SPY (sandbox clone). where: ANY(gap up, price at 10:00 above the open). The second condition needs minute bars (stored from 2016);
the first only the daily record (1993 on). Whole history against the same plan limited to the sessions that have minute bars."""
import os
assert os.environ["STRATA_DATA_DIR"].startswith("/private/tmp/")
from strata.data.store import MarketStore
from strata.plan import result, schema as S, study
st = MarketStore()
GAP_UP = {"type": "compare", "left": "open", "op": ">", "right": "prev_close"}
UP_AT_10 = {"type": "compare", "left": {"type": "price", "at": "10:00"}, "op": ">", "right": "open"}
OUTCOME = {"type": "compare", "left": "close", "op": ">", "right": "open"}
where = [{"type": "any", "of": [GAP_UP, UP_AT_10]}]
a = study.calculate(S.Study.model_validate({"symbol": "SPY", "where": [UP_AT_10], "measure": {"type": "count"}}), st)
first_bar = min(a["selected"]); print("first session with a 10:00 price:", first_bar)
for label, period in (("whole history", None), (f"from {first_bar}", {"start": first_bar})):
    for meas in ({"type": "count"}, {"type": "frequency", "outcome": OUTCOME}):
        plan = {"symbol": "SPY", "where": where, "measure": meas}
        if period: plan["period"] = period
        r = result.run_study(S.Study.model_validate(plan), st)
        f = r.get("figures") or {}; f = f.get("measure", f)
        sel = r.get("selected") or []
        print(f"{label:18s} {meas['type']:9s} status={r.get('status')} | {r.get('headline')}")
        print("     figures:", {k: (round(v, 3) if isinstance(v, float) else v) for k, v in f.items() if k in ("k", "n", "percent", "evaluable", "count", "baseline", "against_other_sessions", "interval_95")})
