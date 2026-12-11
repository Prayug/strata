"""Strata plans for questions 17-21 and the data-hole probe (run after mine2.py). Same invocation as run_strata.py."""
import json, os, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
SB = "<scratch>/sandbox/recompute-studies"
assert os.environ.get("STRATA_DATA_DIR") == SB
from strata.data.store import MarketStore
from strata.plan.toolkit import Toolkit
tk = Toolkit(store=MarketStore(Path(SB) / "market"), results=HERE / "results")
PER = {"start": "2016-01-04", "end": "2026-12-10"}
def study(sym="SPY", per=PER, **kw): return {"kind": "study", "symbol": sym, "period": per, **kw}
def cmp(l, op, r): return {"type": "compare", "left": l, "op": op, "right": r}
def lvl(b, p): return {"type": "level", "base": b, "percent": p}
P10 = {"type": "price", "at": "10:00"}; P935 = {"type": "price", "at": "09:35"}
PLANS = {
 "17_long_1000_1to2": study(measure={"type": "race", "a": {"type": "reaches", "level": lvl(P10, 1.0), "side": "at_or_above"},
                                      "b": {"type": "reaches", "level": lvl(P10, -0.5), "side": "at_or_below"}, "from": "10:00", "to": "close"}),
 "18_mfe_mae": study(measure=[{"type": "statistics", "value": {"type": "change", "from": "open", "to": "high"}},
                              {"type": "statistics", "value": {"type": "change", "from": "open", "to": "low"}}]),
 "19_outside_day": study(where=[cmp("high", ">", "prev_high"), cmp("low", "<", "prev_low")],
                         measure=[{"type": "count"}, {"type": "frequency", "outcome": cmp("close", ">", "open")}]),
 "20_break_prev_low": study(where=[cmp("low", "<", "prev_low")], measure=[{"type": "count"}, {"type": "frequency", "outcome": cmp("close", ">", "prev_low")}]),
 "21_first5_up": study(where=[cmp({"type": "change", "from": "open", "to": P935}, ">=", 0.3)],
                       measure=[{"type": "count"}, {"type": "frequency", "outcome": cmp("close", ">", P935)}]),
 # probe: QQQ 2016-02-22 has no bar from 10:26 to 11:11; a level 50% below the open is reached by ANY bar
 "h1_hole_touch": study("QQQ", {"start": "2016-02-19", "end": "2016-02-23"}, measure={"type": "frequency", "outcome":
                   {"type": "touches", "level": lvl("open", -50), "side": "at_or_above", "from": "10:30", "to": "11:00"}}),
 "h2_hole_price": study("QQQ", {"start": "2016-02-22", "end": "2016-02-22"}, measure=[{"type": "statistics", "value": {"type": "price", "at": "11:00"}},
                   {"type": "statistics", "value": {"type": "highest", "from": "10:30", "to": "11:00"}}]),
}
for name in sys.argv[1:] or PLANS:
    out = tk.call("run_study", {"plan": PLANS[name]})
    (HERE / f"strata_{name}.json").write_text(json.dumps(out, indent=1, default=str))
    rid = out.get("result_id")
    if rid:
        (HERE / f"rec_{name}.json").write_text(json.dumps(tk.results.load(rid), indent=1, default=str))
    print(f"## {name}: {out.get('status')} {json.dumps(out.get('error'))[:600] if 'error' in out else ''}")
    print("   reading:", out.get("reading")); print("   headline:", out.get("headline"))
    for n in out.get("notes") or []: print("   note:", n)
    print("   figures:", json.dumps(out.get("figures"), default=str)[:900])
    for mm in out.get("more") or []: print("   more:", json.dumps(mm.get("figures"), default=str)[:700])
