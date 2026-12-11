"""SYNTHETIC. Plan 24: what the engine's _note_cross sees each minute of 2024-11-26 09:36-09:43 (wrapper only prints; no engine code changed)."""
import sys, tempfile, math
from pathlib import Path
sys.argv = [sys.argv[0], "0"]
sys.path.insert(0, "<scratch>/review2/engine2")
import diff_fast_plain as D
from strata.engine import rules as R
from strata.core import calendar as cal
def hm(ts): return cal.to_et(int(ts) * 1_000_000_000).strftime("%m-%d %H:%M")
orig = R.RuleStrategy._note_cross
def spy(self, ctx, pos, use_mid):
    orig(self, ctx, pos, use_mid)
    if hm(ctx.t).startswith("11-26 09:"):
        print(hm(ctx.t), "shares", pos.shares, "spot", ctx.price(pos.symbol), "cross", (hm(pos.price_cross["ts"]), round(pos.price_cross["pnl"], 2)) if pos.price_cross else None,
              [(l.kind, l.qty, l.strike, "stale" if l.stale else "fresh", l.bid, l.lk_bid, hm(l.lk_ts) if l.lk_ts and l.lk_ts > 0 else l.lk_ts, round(l.mid, 2) if math.isfinite(l.mid) else l.mid) for l in pos.legs])
R.RuleStrategy._note_cross = spy
raw = {"legs": [{"id": "l0", "side": "sell", "right": "call", "quantity": 1, "strike": {"type": "atm", "strikes": -2}, "expiration": {"sessions": 1}}, {"id": "l1", "side": "buy", "right": "put", "quantity": 2, "strike": {"type": "premium", "dollars": 0.8}, "expiration": {"days": 0}}], "entry": {"at": ["09:31", "10:00", "12:55"], "max_open": 1}, "exits": {"profit_target": {"dollars": 20}, "stop_loss": {"dollars": 30}, "hold_to_expiration": True}, "size": {"type": "premium_percent", "value": 60, "at_least_one": False}, "shares": 100}
with tempfile.TemporaryDirectory() as tmp:
    st = D.fx.build(Path(tmp), D.DAYS, D.spot, D.prints)
    rec = D.fx.run(st, D.fx.plan(period={"start": "2024-11-26", "end": "2024-11-26"}, **raw))
    for t in rec["_trades"]: print(t["exit_reason"], hm(t["entry_ts"]), hm(t["exit_ts"]), t["pnl"], (t.get("price_exit") or {}).get("condition_ts") and hm(t["price_exit"]["condition_ts"]))
