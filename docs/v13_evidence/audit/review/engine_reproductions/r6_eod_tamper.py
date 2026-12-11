"""REAL data (sandbox). End-of-day and modeled runs: is a wrong price still caught by the audit after the V13 change that lets these
runs pass? The engine's trades are handed to the REAL audit with one deliberate error at a time (the errors are mine, labelled)."""
import os, copy, json
assert os.environ["STRATA_DATA_DIR"].startswith("/private/tmp/")
from strata.data.store import MarketStore
from strata.plan import backtest as B, schema as S, audit as A
st = MarketStore()
F = "<scratch>/findings/verification-claims/"
eod = copy.deepcopy(json.load(open(F + "batch2.json"))["plans"][0]); eod["period"] = {"start": "2023-01-03", "end": "2023-03-31"}
mod = copy.deepcopy(json.load(open(F + "batch3.json"))["plans"][0]); mod["period"] = {"start": "2019-01-02", "end": "2019-03-29"}
def consistent(t, l, when, new):
    """change one leg's price and keep the trade's cash and pnl consistent with it"""
    sgn = 1 if l["side"] == "buy" else -1
    q = abs(l["contracts"]) * l["multiplier"]
    old = l[f"{when}_price"]; l[f"{when}_price"] = new
    d = (-sgn if when == "entry" else sgn) * q * (new - old)
    t[f"{when}_cash"] += d; t["pnl"] += d; t["gross_pnl"] = t.get("gross_pnl", 0) + d; l["pnl"] = l.get("pnl", 0) + d
def errors():
    yield "none (control)", lambda ts: None
    def e1(ts): t = ts[0]; l = t["legs"][0]; consistent(t, l, "entry", l["entry_price"] * 1.5)
    yield "trade 1 entry price x1.5, cash and pnl made consistent", e1
    def e2(ts): t = ts[len(ts) // 2]; l = t["legs"][0]; consistent(t, l, "exit", l["exit_price"] * 0.5)
    yield "middle trade exit price x0.5, cash and pnl made consistent", e2
    def e3(ts):
        for t in ts:
            for l in t["legs"]: l["price_source"] = "trade_print"
    yield "every leg relabelled price_source trade_print", e3
    def e4(ts): t = ts[0]; l = t["legs"][0]; l["entry_print"] = l.get("entry_print") and l["entry_print"] * 1.5
    yield "trade 1 entry_print (the reference price) x1.5 only", e4
for name, p in (("end_of_day 2023Q1", eod), ("modeled 2019Q1", mod)):
    for label, fn in errors():
        def auditor(plan, trades, moments, store=None, prices="intraday", **kw):
            trades = copy.deepcopy(trades); fn(trades)
            return A.audit(plan, trades, moments, store=store, prices=prices, **kw)
        r = B.run(S.Backtest.model_validate(p), st, auditor=auditor)
        bad = [(c["name"], c["failed"], c["checked"]) for c in r["check"]["checks"] if not c["ok"]]
        sk = [(c["name"], c.get("skipped")) for c in r["check"]["checks"] if c.get("skipped")]
        print(f"{name:18s} | error: {label:58s} -> status {r['status']}, trades {len(r.get('_trades') or [])}, failed checks {bad or 'none'}")
        if label.startswith("none"): print("     checks skipped in the control:", json.dumps(sk)[:600]); print("     price_source of a leg:", r["_trades"][0]["legs"][0].get("price_source"), "| entry_print:", r["_trades"][0]["legs"][0].get("entry_print"), "| prices used:", r["prices"]["used"])
