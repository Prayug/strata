import sys, json; sys.path.insert(0, "<scratch>/code_w1/backend/tests")
from pathlib import Path
from test_v13_futures_engine_cases import bars, info, NQ
from strata.futures import studies, types as T
from strata.data.store import MarketStore
from strata.futures import tools
# ---- SYNTHETIC: level 100.00 set 09:30-09:45; the 09:45 bar comes up from 90 straight through the level and never comes back.
f = bars([(99, 100, 98, 99), (99, 100, 98, 99), (99, 99, 90, 90), (90, 100.25, 90, 100.25), (100.25, 110, 100.25, 110), (110, 111, 109, 110)])
p = T.FuturesStudy.model_validate({"kind": "futures_study", "symbol": "NQ", "bar_minutes": 5, "measure": {"type": "level_break", "of": {"start": "09:30", "end": "09:45"}, "side": "high",
     "watch": {"start": "09:45", "end": "10:00"}, "continuation": 5, "reversal_to": "distance", "reversal": 5}})
out = studies.run(f, info(), NQ, p)
print("SYNTHETIC level_break:", out["status"], [{k: r[k] for k in ("level", "other_level", "continuation_level", "break_time", "outcome", "minutes")} for r in out["result"]["rows"]])
print("  right: after the break at 100.25 the price went to 105 (continuation) and never back to 95; the 90 low came BEFORE the break")
# ---- real data
m = MarketStore(); assert "sandbox/review-futures" in str(m.root)
RES = Path(str(m.root)).parent / "plan_results_review"
Sx = {"kind": "futures_study", "symbol": "NQ", "bar_minutes": 5}
plans = {
 "fp": {**Sx, "measure": {"type": "first_passage", "entries": {"type": "every", "minutes": 30, "window": "london"}, "target": 150, "stop": 75, "side": "long", "horizon": {"minutes": 60}}},
 "lb5": {**Sx, "measure": {"type": "level_break", "of": "asia", "side": "high", "watch": {"start": {"clock": "15:00", "zone": "Asia/Tokyo"}, "end": "16:00"}, "continuation": 20, "reversal_to": "distance", "reversal": 20}},
 "lb1": {**Sx, "bar_minutes": 1, "measure": {"type": "level_break", "of": "asia", "side": "high", "watch": {"start": {"clock": "15:00", "zone": "Asia/Tokyo"}, "end": "16:00"}, "continuation": 20, "reversal_to": "distance", "reversal": 20}},
 "sess": {**Sx, "measure": {"type": "sessions", "windows": ["ny_morning"]}},
}
keep = {}
for k, pl_ in plans.items():
    r = tools.run(pl_, m, RES, question=k); rec = r["record"]; keep[k] = rec
    print("==", k, rec["status"], "|", rec["headline"]); print("   figures", json.dumps(rec["figures"], default=str)[:700]); print("   notes", [n for n in rec["notes"] if "Short" in n or "Only" in n], rec.get("left_out"))
for k in ("lb5", "lb1"):
    rows = [r for r in keep[k]["_rows"] if r["broken"]]
    bm = 5 if k == "lb5" else 1
    print(k, "breaks", len(rows), "reversal", sum(r["outcome"] == "reversal" for r in rows), "of which decided on the break bar itself", sum(r["outcome"] == "reversal" and r["minutes"] == bm for r in rows),
          "continuation", sum(r["outcome"] == "continuation" for r in rows), "both", sum(r["outcome"] == "both_in_one_bar" for r in rows))
a = {r["trade_date"]: r for r in keep["lb5"]["_rows"] if r["broken"]}; b = {r["trade_date"]: r for r in keep["lb1"]["_rows"] if r["broken"]}
dif = [(d, a[d]["outcome"], a[d]["minutes"], b[d]["outcome"], b[d]["minutes"]) for d in sorted(set(a) & set(b)) if a[d]["outcome"] != b[d]["outcome"]]
print("same dates, 5m outcome against 1m outcome, different on", len(dif), "of", len(set(a) & set(b))); print(dif[:12])
Path(sys.argv[0]).with_name("studies_out.json").write_text(json.dumps(keep, default=str))
