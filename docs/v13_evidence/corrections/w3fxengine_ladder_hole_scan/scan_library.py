"""Scan the SANDBOX copy of the stored library: every stored plan backtest trade whose leg was chosen inside a hole of the listed
strike ladder (review E1), judged by the audit's own written rule (audit._ladder_hole) over the store's index. Read-only."""
import glob, json, os, sys
from datetime import date, datetime
from zoneinfo import ZoneInfo
assert os.environ["STRATA_DATA_DIR"].startswith("/private/tmp/")
from strata.data.store import MarketStore
from strata.plan import audit as A, schema as S

D = os.environ["STRATA_DATA_DIR"]
st = MarketStore()
NY = ZoneInfo("America/New_York")
datas = {}
hits, n_res, n_tr, older, unmapped = [], 0, 0, [], 0
for f in sorted(glob.glob(f"{D}/plan_results/*.json")):
    if f.endswith(".head.json"):
        continue
    r = json.load(open(f))
    p = r.get("plan") or {}
    if p.get("kind") != "backtest":
        continue
    n_res += 1
    plan = S.Backtest.model_validate(p)
    positions = plan.alternatives()
    sym = plan.symbol
    if sym not in datas:
        datas[sym] = A._Data(st, sym, "intraday")
    data = datas[sym]
    trades = r.get("_trades") or []
    if trades:
        ds = sorted(datetime.fromtimestamp(int(t.get("entry_ts") or t.get("signal_ts")), NY).date() for t in trades)
        data.load_bars(ds[0], ds[-1])
    new = sum(1 for t in trades if A._is_new(t))
    if trades and new < len(trades):
        older.append((r["result_id"], len(trades) - new))
    for t in trades:
        n_tr += 1
        pos = A._position_of(t, positions) if positions else None
        if pos is None:
            unmapped += 1
            continue
        legs = {l["id"]: l for l in t.get("legs") or [] if l.get("kind", "option") == "option"}
        fill = int(t.get("entry_ts") or t.get("signal_ts"))
        dt = datetime.fromtimestamp(fill, NY)
        d, m = dt.date(), dt.hour * 60 + dt.minute
        spot = data.spot(d, m)
        for pl_ in pos.legs:
            l = legs.get(pl_.id)
            if l is None:
                continue
            right = "C" if pl_.right == "call" else "P"
            exp = date.fromisoformat(str(l["expiration"])[:10])
            listed = data.listed(d, exp, right) or []
            why = A._ladder_hole(pl_.strike, float(l["strike"]), spot, listed, legs, pos, pl_.right)
            if why:
                ks = sorted(listed)
                hits.append({"result_id": r["result_id"], "status": r.get("status"), "trade": t.get("id"), "session": d.isoformat(),
                             "entry": f"{dt:%H:%M}", "leg": pl_.id, "rule": pl_.strike.model_dump(exclude_none=True), "underlying": spot,
                             "record_entry_spot": t.get("entry_spot"), "strike_traded": float(l["strike"]), "pnl": t.get("pnl"),
                             "new_record": A._is_new(t), "why": why})
print(f"plan backtests scanned: {n_res}, trades: {n_tr}; results holding records older than 7.1.0: {older}")
print(f"trades not matched to a plan position (not judged): {unmapped}"); print(f"trades entered inside a ladder hole: {len(hits)}")
for h in hits:
    print(json.dumps(h, default=str))
