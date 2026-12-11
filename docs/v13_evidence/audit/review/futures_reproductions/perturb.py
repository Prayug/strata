"""Real NQ 5m bars (sandbox). Bars after a cut are changed; nothing decided before the cut may change."""
import polars as pl, json
from strata.data.store import MarketStore
from strata.futures.store import FuturesStore
from strata.futures import engine, studies, types as T
fs = FuturesStore(MarketStore()); assert "sandbox/review-futures" in str(fs.m.root)
frame, info, spec = fs.load_plan("NQ", None, 5, None)
tds = sorted(set(frame["trade_date"].to_list())); cut_td = tds[len(tds) // 2]
cut_ts = frame.filter(pl.col("trade_date") == cut_td)["ts"][0]
f2 = frame.with_columns([pl.when(pl.col("ts") >= cut_ts).then(pl.col(c) * 1.03 + 7.25).otherwise(pl.col(c)).alias(c) for c in ("open", "high", "low", "close")])
cut_iso = cut_ts.strftime("%Y-%m-%dT%H:%M:%SZ")
B = {"kind": "futures_backtest", "symbol": "NQ", "bar_minutes": 5, "size": {"contracts": 1}}
plans = {
 "on_break": {**B, "entry": {"type": "on_break", "of": "asia", "watch": "london", "side": "either"}, "direction": "follow", "exits": {"stop": {"atr": 2, "atr_bars": 14}, "targets": [{"distance": {"atr": 3}}], "trail": {"distance": {"atr": 2}}, "flat_at": "16:00"}, "account": {"max_open_trades": 2}},
 "on_move": {**B, "entry": {"type": "on_move", "move": 60, "within_minutes": 30, "window": "rth"}, "direction": "fade", "exits": {"stop": {"atr": 1.5, "atr_of": "day", "atr_bars": 5}, "break_even": {"after": 30}, "max_minutes": 90}, "adds": [{"after": 20, "when": "adverse", "contracts": 1}], "account": {"max_open_trades": 3, "daily_loss_limit": 1500}},
 "risk_pct": {**B, "entry": {"type": "every", "minutes": 90, "window": "eth"}, "direction": "alternate", "exits": {"stop": {"percent": 0.2}, "targets": [{"distance": {"percent": 0.2}, "fraction": 0.5}, {"distance": {"percent": 0.4}, "fraction": 0.5}], "overnight": True, "max_minutes": 600}, "size": {"risk_percent": 2}, "account": {"max_open_trades": 4, "max_contracts": 5}},
}
for k, pj in plans.items():
    p = T.FuturesBacktest.model_validate(pj)
    full = engine.run(frame, info, spec, p)
    print(k, "status", full["status"], "trades", len(full["conservative"]["trades"]), full["conservative"]["skipped_counts"], "diffs", full["check"]["differences_total"])
    a = full["conservative"]; b = engine.simulate(f2, info, spec, p)
    drop = ("marks", "id", "linked_to")
    ea = [{x: v for x, v in t.items() if x not in drop} for t in a["trades"] if t["exit_time"] <= cut_iso]
    eb = [{x: v for x, v in t.items() if x not in drop} for t in b["trades"] if t["exit_time"] <= cut_iso]
    print("   trades closed before the cut:", len(ea), len(eb), "identical" if ea == eb else "DIFFERENT")
    na = [(t["entry_time"], t["side"], t["contracts"], t["entry_price"], t["stop_price"]) for t in a["trades"] if t["entry_time"] < cut_iso]
    nb = [(t["entry_time"], t["side"], t["contracts"], t["entry_price"], t["stop_price"]) for t in b["trades"] if t["entry_time"] < cut_iso]
    print("   entries before the cut:", len(na), len(nb), "identical" if na == nb else "DIFFERENT")
    if na != nb: print([x for x in zip(na, nb) if x[0] != x[1]][:3])
    sa = [(s["time"], s["reason"]) for s in a["skipped"] if s["time"] < cut_iso]; sb = [(s["time"], s["reason"]) for s in b["skipped"] if s["time"] < cut_iso]
    print("   skips before the cut", "identical" if sa == sb else "DIFFERENT")
# studies: rows of trade dates before the cut
Sx = {"kind": "futures_study", "symbol": "NQ", "bar_minutes": 5}
for k, mj in {"cond_sigma": {"type": "session_conditional", "given": "asia", "move": {"op": ">=", "sigma": 1}, "then": "london"},
              "lb": {"type": "level_break", "of": "asia", "watch": "london", "continuation": {"atr": 2}, "reversal_to": "midpoint"},
              "ttm": {"type": "time_to_move", "entries": {"type": "every", "minutes": 60, "window": "rth"}, "moves": [50]},
              "profile": {"type": "time_profile", "bucket_minutes": 60}}.items():
    p = T.FuturesStudy.model_validate({**Sx, "measure": mj})
    try:
        a = studies.calculate(frame, info, spec, p); b = studies.calculate(f2, info, spec, p)
    except Exception as e:
        print(k, "ERROR", type(e).__name__, e); continue
    ra = [r for r in a["rows"] if r.get("trade_date", "9") < str(cut_td)]; rb = [r for r in b["rows"] if r.get("trade_date", "9") < str(cut_td)]
    print(k, "rows before cut", len(ra), len(rb), "identical" if ra == rb else "DIFFERENT", "| keys", list(a["rows"][0].keys())[:8] if a["rows"] else None)
    if ra != rb: print("   ", [x for x in zip(ra, rb) if x[0] != x[1]][:2])
