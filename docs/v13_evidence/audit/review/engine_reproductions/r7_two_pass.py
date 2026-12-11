"""REAL data (sandbox). The two-pass tick. (a) one engine strategy: the trades with phases must equal the trades with on_snapshot
called whole (phases patched to None), i.e. the pre-V13 loop. (b) several engine strategies (1DTE: Friday's group differs), an exit
and an entry at the same minute, a small account: what the entry sees."""
import os, copy
assert os.environ["STRATA_DATA_DIR"].startswith("/private/tmp/")
from strata.data.store import MarketStore
from strata.engine.rules import RuleStrategy
from strata.plan import backtest as B, schema as S
st = MarketStore()
base = {"kind": "backtest", "symbol": "SPY", "period": {"start": "2025-09-02", "end": "2025-10-31"}, "costs": {"commission_per_contract": 0.7, "slippage_percent": 3}}
call0 = [{"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 0}}]
call1 = [{"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 1}}]
plans = {
  "(a) 0DTE, entries 10:00/11:00/12:00, exit after 60 min, max_open 1": {**base, "legs": call0, "entry": {"at": ["10:00", "11:00", "12:00"], "max_open": 1}, "exits": {"after_minutes": 60}},
  "(a2) same with a daily loss limit of 50": {**base, "account": {"daily_loss_limit": 50}, "legs": call0, "entry": {"at": ["10:00", "11:00", "12:00"], "max_open": 1}, "exits": {"after_minutes": 60}},
  "(b) 1DTE, entry 15:00, exit 15:00 next session, max_open 1, capital 100000": {**base, "legs": call1, "entry": {"at": ["15:00"], "max_open": 1}, "exits": {"time": "15:00", "sessions_later": 1}},
  "(b2) same, capital 700": {**base, "account": {"capital": 700}, "legs": call1, "entry": {"at": ["15:00"], "max_open": 1}, "exits": {"time": "15:00", "sessions_later": 1}},
  "(b3) same as (b) with a daily loss limit of 100": {**base, "account": {"daily_loss_limit": 100}, "legs": call1, "entry": {"at": ["15:00"], "max_open": 1}, "exits": {"time": "15:00", "sessions_later": 1}},
}
orig = RuleStrategy.phases
def key(r): return [(t["entry_ts"], t["exit_ts"], t["legs"][0]["strike"], round(t["pnl"], 2), t["exit_reason"]) for t in r.get("_trades") or []]
for name, p in plans.items():
    out = {}
    for mode in ("two-pass", "whole (pre-V13 order)"):
        RuleStrategy.phases = orig if mode == "two-pass" else (lambda self: None)
        try:
            r = B.run(S.Backtest.model_validate(p), st)
        finally:
            RuleStrategy.phases = orig
        out[mode] = r
        tr = r.get("_trades") or []
        print(f"{name} | {mode}: {r['status']}, {r['entries'].get('moments')} moments, {len(tr)} trades, net {sum(t['pnl'] for t in tr):.2f}, engine strategies {sorted({t.get('engine_strategy') for t in tr})}, "
              f"skips {[(s['reason'][:55], s['count']) for s in r['entries'].get('skipped') or []]}, failed {[c['name'] for c in r['check']['checks'] if not c['ok']]}")
    a, b = key(out["two-pass"]), key(out["whole (pre-V13 order)"])
    print("   identical trades:", a == b, "| only two-pass:", len(set(a) - set(b)), "| only whole:", len(set(b) - set(a)))
