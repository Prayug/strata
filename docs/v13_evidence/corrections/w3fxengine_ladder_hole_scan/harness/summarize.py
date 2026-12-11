"""Per plan: the trades only in the old tree / only in the new tree (keyed by strategy and entry time), their legs, and the skip counts."""
import json, sys
from datetime import datetime
from zoneinfo import ZoneInfo
NY = ZoneInfo("America/New_York")
for n in sys.argv[1:]:
    a = json.load(open(f"out/ref/{n}.json"))["record"]; b = json.load(open(f"out/work/{n}.json"))["record"]
    key = lambda t: (t["strategy"], t["entry_ts"])
    A = {key(t): t for t in a["_trades"]}; B = {key(t): t for t in b["_trades"]}
    def show(t):
        return (datetime.fromtimestamp(t["entry_ts"], NY).strftime("%Y-%m-%d %H:%M"), t["strategy"], round(t["entry_spot"], 2), [(l["right"], l["strike"]) for l in t["legs"] if l.get("kind", "option") == "option"], round(t["pnl"], 2))
    only_a = [show(A[k]) for k in sorted(set(A) - set(B))]; only_b = [show(B[k]) for k in sorted(set(B) - set(A))]
    same_changed = [k for k in set(A) & set(B) if json.dumps(A[k], sort_keys=True) != json.dumps(B[k], sort_keys=True)]
    sk = lambda r: {s["reason"][:60]: s["count"] for s in (r.get("entries") or {}).get("skipped") or []}
    ska, skb = sk(a), sk(b)
    print(f"== {n}: status {a['status']} -> {b['status']}; trades {len(A)} -> {len(B)}; net {sum(t['pnl'] for t in a['_trades']):.2f} -> {sum(t['pnl'] for t in b['_trades']):.2f}")
    print("   only old:", only_a); print("   only new:", only_b); print("   same entry, changed:", len(same_changed), [show(B[k]) for k in same_changed][:5])
    print("   skips changed:", {k: (ska.get(k), skb.get(k)) for k in set(ska) | set(skb) if ska.get(k) != skb.get(k)})
    print("   failed checks new:", [c["name"] for c in b["check"]["checks"] if not c["ok"]], "| coverage strike_not_stored:", (a.get("coverage") or {}).get("entries_strike_not_stored"), "->", (b.get("coverage") or {}).get("entries_strike_not_stored"))
