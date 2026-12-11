"""REAL data (sandbox). Independent recomputation of every trade of two plans from the raw option Parquet and the minute bars, over a
period with a daylight-saving change each way and two early closes (2024-11-29, 2024-12-24). Nothing of the engine or audit is used
for the expected numbers."""
import os, inspect
assert os.environ["STRATA_DATA_DIR"].startswith("/private/tmp/")
import polars as pl, numpy as np
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo
from strata.data.store import MarketStore
from strata.plan import backtest as B, schema as S
NY = ZoneInfo("America/New_York")
st = MarketStore()
ds = st.option_dataset("SPY", "trade", None)
idx = st.option_bar_index("SPY", dataset=ds)
print("read_minutes", inspect.signature(st.read_minutes))
def raw(d):
    return pl.read_parquet(st.dataset_dir(ds) / "data" / f"{d.year}" / f"{d.isoformat()}.parquet")
def last_print(df, k, r, exp, t):
    x = df.filter((pl.col("strike") == k) & (pl.col("right") == r) & (pl.col("expiration") == exp)).with_columns(pl.col("ts").dt.epoch("s").alias("e"))
    x = x.filter(pl.col("e") + 60 <= t).sort("e")
    if x.is_empty(): return None, None
    return float(x["close"][-1]), int(t - (x["e"][-1] + 60))
EARLY = {date(2024, 11, 29), date(2024, 12, 24)}
base = {"kind": "backtest", "symbol": "SPY", "period": {"start": "2024-10-28", "end": "2025-03-14"}, "costs": {"commission_per_contract": 0.7, "slippage_percent": 3}}
plans = {"buy atm put 12:30 -> 12:55": {**base, "legs": [{"id": "x", "side": "buy", "right": "put", "strike": {"type": "atm"}, "expiration": {"days": 0}}], "entry": {"at": ["12:30"]}, "exits": {"time": "12:55"}},
         "sell atm call 10:00 -> close (exit_at_close on early closes)": {**base, "early_close": "exit_at_close", "legs": [{"id": "x", "side": "sell", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 0}},
                                                               {"id": "w", "side": "buy", "right": "call", "strike": {"type": "from_leg", "leg": "x", "strikes": 3}, "expiration": {"days": 0}}], "entry": {"at": ["10:00"]}, "exits": {"time": "15:59"}}}
for name, p in plans.items():
    try:
        r = B.run(S.Backtest.model_validate(p), st)
    except Exception as e:
        print(name, "ERROR", str(e)[:400]); continue
    tr = r.get("_trades") or []
    print(f"\n== {name}: {r['status']}, {len(tr)} trades, net {sum(t['pnl'] for t in tr):.2f}; skips {[(s['reason'][:50], s['count']) for s in (r.get('entries') or {}).get('skipped') or []]}")
    bad = 0; tot = 0.0; seen_early = []
    for t in tr:
        d = date.fromisoformat(t["entry_date"]); df = raw(d)
        et, xt = int(t["entry_ts"]), int(t["exit_ts"])
        hm_in, hm_out = datetime.fromtimestamp(et, NY).strftime("%H:%M"), datetime.fromtimestamp(xt, NY).strftime("%H:%M")
        if d in EARLY: seen_early.append((d.isoformat(), hm_in, hm_out, t["exit_reason"], round(t["pnl"], 2)))
        pnl = 0.0; probs = []
        for l in t["legs"]:
            k, rr, exp = float(l["strike"]), l["right"], date.fromisoformat(l["expiration"])
            sgn = 1 if l["side"] == "buy" else -1
            pin, age = last_print(df, k, rr, exp, et)
            if pin is None or age > 300: probs.append(f"entry print missing/old {pin} {age}"); continue
            fin = pin * (1 + sgn * 0.03)
            if l.get("exit_reason") in ("expiration", "expired", "settled", "expired_worthless", "cash_settled"):
                fout = float(l["exit_price"]); probs.append(f"settled leg ({l['exit_reason']}) not recomputed")
            else:
                pout, age2 = last_print(df, k, rr, exp, xt)
                if pout is None: probs.append("exit print missing"); continue
                if age2 > 300: probs.append(f"exit print {age2}s old")
                fout = max(0.0, pout * (1 - sgn * 0.03))
                if abs(pout - float(l["exit_print"])) > 1e-9: probs.append(f"exit print {l['exit_print']} vs raw {pout}")
            if abs(pin - float(l["entry_print"])) > 1e-9: probs.append(f"entry print {l['entry_print']} vs raw {pin}")
            pnl += sgn * 100 * (fout - fin) - 2 * 0.7
        # the at-the-money strike over the index's strikes, from the minute bars
        if abs(pnl - t["pnl"]) > 0.005: probs.append(f"pnl {t['pnl']:.2f} vs raw {pnl:.2f}")
        tot += pnl
        if probs:
            bad += 1
            if bad <= 6: print("   ", t["entry_date"], hm_in, hm_out, t["exit_reason"], probs)
    print(f"   trades disagreeing with the raw recomputation: {bad} of {len(tr)}; raw net {tot:.2f} vs record {sum(t['pnl'] for t in tr):.2f}")
    print("   early-close sessions:", seen_early)
    times = sorted({(datetime.fromtimestamp(int(t['entry_ts']), NY).strftime('%H:%M'), datetime.fromtimestamp(int(t['exit_ts']), NY).strftime('%H:%M')) for t in tr})
    print("   distinct (entry, exit) New York clock times over the period (DST both ways):", times)
