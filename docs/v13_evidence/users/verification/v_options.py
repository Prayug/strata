"""Re-derive sampled option-backtest trades from raw 1-minute option trade bars (PLAN_BACKTEST.md section 6-7)."""
import polars as pl, numpy as np, json, sys
from datetime import datetime, timezone
from vlib import DS, result, daily
OPT = DS + "/alpaca/SPY/options/trade/1m/v1/data"
closes = dict(daily("SPY").select("date", "close").iter_rows())
_cache = {}
def bars(day):
    if day not in _cache:
        _cache[day] = pl.read_parquet(f"{OPT}/{day[:4]}/{day}.parquet").select("ts", "occ", "close").with_columns((pl.col("ts").dt.epoch("s") + 60).alias("end"))
    return _cache[day]
def occ(leg):
    e = leg["expiration"].replace("-", "")[2:]
    return f"SPY{e}{leg['right']}{int(round(leg['strike'] * 1000)):08d}"
def prints(day, o):
    b = bars(day).filter(pl.col("occ") == o).sort("end")
    return b["end"].to_numpy(), b["close"].to_numpy()
def last_print(ends, cl, T):
    i = np.searchsorted(ends, T, side="right") - 1
    if i < 0 or T - ends[i] > 300: return None
    return cl[i]
def fill(p, buy, sp, sd):
    s = 1 if buy else -1
    return max(p * (1 + s * sp / 100) + s * sd, 0.0)
def check(rid, n_sample=20, path=True):
    r = result(rid); T = r["_trades"]; plan = r["plan"]; c = plan["costs"]; sp, sd, cm = c["slippage_percent"], c["slippage_dollars"], c["commission_per_contract"]
    ex = plan["exits"]
    tot = sum(t["pnl"] for t in T)
    print(f"== {rid}: {len(T)} stored trades, sum of stored pnl {tot:.2f}, figures net {r['figures']['net_pnl']:.2f}")
    idx = sorted(set([0, len(T) - 1, int(np.argmax([t['pnl'] for t in T])), int(np.argmin([t['pnl'] for t in T]))] + list(np.linspace(0, len(T) - 1, n_sample - 4).astype(int))))
    bad = 0; rows = []
    for i in idx:
        t = T[i]; day = t["entry_date"]; te, tx = t["entry_ts"], t["exit_ts"]
        legs = t["legs"]; ec = 0.0; xc = 0.0; ok = True; msgs = []
        series = {}
        for L in legs:
            o = occ(L); ends, cl = prints(day, o); series[L["id"]] = (ends, cl, L)
            buy = L["side"] == "buy"; q = L["contracts"] * L["multiplier"]
            p = last_print(ends, cl, te)
            if p is None: ok = False; msgs.append(f"{L['id']} no entry print"); continue
            f = fill(p, buy, sp, sd)
            if abs(f - L["entry_price"]) > 1e-6: ok = False; msgs.append(f"{L['id']} entry {f:.4f} vs stored {L['entry_price']:.4f}")
            ec += (-f if buy else f) * q
            if L.get("exit_reason") == "expiration" or t["exit_reason"] == "expiration":
                S = closes[datetime.fromisoformat(day).date()]
                v = max(S - L["strike"], 0) if L["right"] == "C" else max(L["strike"] - S, 0)
                v = 0.0 if v < 0.01 else v
                xp = v
            else:
                p2 = last_print(ends, cl, tx)
                if p2 is None: ok = False; msgs.append(f"{L['id']} no exit print at {tx}"); continue
                xp = fill(p2, not buy, sp, sd)
            if abs(xp - L["exit_price"]) > 1e-6: ok = False; msgs.append(f"{L['id']} exit {xp:.4f} vs stored {L['exit_price']:.4f}")
            xc += (xp if buy else -xp) * q
        ncontr = sum(L["contracts"] for L in legs)
        legs_closed = t["exit_reason"] not in ("expiration",)
        comm = cm * ncontr * (2 if legs_closed else 1)
        pnl = ec + xc - comm
        if abs(pnl - t["pnl"]) > 0.011: ok = False; msgs.append(f"pnl {pnl:.2f} vs stored {t['pnl']:.2f} (comm {comm} vs {t['commissions']})")
        # path: no earlier minute met the target/stop
        if path and (ex.get("profit_target") or ex.get("stop_loss")) and ok:
            prem = abs(ec) / 100  # per share-ish per unit/100
            credit = ec > 0
            tgt = ex.get("profit_target"); stp = ex.get("stop_loss")
            def pct(rule):
                if rule is None: return None
                return rule["percent"] if rule.get("percent") is not None else abs(rule["multiple"] - 1) * 100
            tp, slp = pct(tgt), pct(stp)
            first = None
            for T_ in range(te + 60, tx + 1, 60):
                val = 0.0; have = True
                for lid, (ends, cl, L) in series.items():
                    p = last_print(ends, cl, T_)
                    if p is None: have = False; break
                    buy = L["side"] == "buy"; q = L["contracts"] * L["multiplier"]
                    val += (fill(p, not buy, sp, sd) if buy else -fill(p, not buy, sp, sd)) * q
                if not have: continue
                g = ec + val  # gain before commissions
                if tp is not None and g >= tp / 100 * abs(ec) - 1e-9: first = (T_, "profit_target"); break
                if slp is not None and -g >= slp / 100 * abs(ec) - 1e-9: first = (T_, "stop_loss"); break
            if t["exit_reason"] in ("profit_target", "stop_loss"):
                if first is None or first[0] != tx or first[1] != t["exit_reason"]: ok = False; msgs.append(f"path: my first trigger {first} vs stored {tx} {t['exit_reason']}")
            elif first is not None: ok = False; msgs.append(f"path: I find a trigger {first} but stored exit is {t['exit_reason']}")
        bad += (not ok)
        rows.append(f"  #{t['id']} {day} {t['exit_reason']:<14} stored {t['pnl']:>9.2f} mine {pnl:>9.2f} {'OK' if ok else 'DIFF ' + '; '.join(msgs)}")
    print("\n".join(rows)); print(f"  sampled {len(idx)}, differing {bad}")
if __name__ == "__main__":
    for rid in sys.argv[1:]: check(rid)
