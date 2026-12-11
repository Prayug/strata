"""Two more independent references (no strata import), built on ref.py's raw-Parquet readers.
  7: SPY, buy the at-the-money 0DTE call at 12:00, hold to expiration (settled at the official close, intrinsic).
  8: SPY, buy the at-the-money 0DTE put at 10:00 and at 11:00 (max_open 2), target +25%, stop -25%... see PLAN8.
     size: premium_dollars 500 -> units = floor(500 / (entry fill * 100)); after_minutes 20.
"""
import json, math, sys
import datetime as dt
import polars as pl
sys.path.insert(0, "<scratch>/findings/recompute-backtests")
import ref as R

def run7(S):
    trades, skips = [], {}
    first, last = S.opt_dates[0], S.opt_dates[-1]
    for d in S.sessions:
        if d < first or d > last: continue
        sk = lambda w: skips.setdefault(w, []).append(d.isoformat())
        if d in S.partial: sk("partial session"); continue
        if S.listed(d, d, "C").is_empty(): sk("no 0DTE"); continue
        px = S.und_price(d, 720); k, occ, tie = S.atm(d, d, "C", px)
        rec = S.recorded(d, occ, 720)
        if rec is None: sk("chosen contract not traded in 5 min before entry"); continue
        off = S.daily[d]; val = max(off - k, 0.0); val = val if val >= 0.01 else 0.0
        ef = R.buy_fill(rec[0]); pnl = (val - ef) * 100 - 0.70
        trades.append({"date": d, "occ": occ, "strike": k, "und_at_entry": px, "atm_tie": tie, "entry_print": rec[0], "entry_fill": ef,
                       "official_close": off, "settle_value": val, "pnl": pnl, "commissions": 0.70, "slippage": (ef - rec[0]) * 100, "exit_date": d})
    return trades, skips

def run8(S, target=25.0, stop=25.0, budget=500.0, hold=20):
    trades, skips = [], {}
    first, last = S.opt_dates[0], S.opt_dates[-1]
    for d in S.sessions:
        if d < first or d > last: continue
        for T_in in (600, 660):
            sk = lambda w: skips.setdefault(w, []).append(f"{d.isoformat()} {T_in}")
            if d in S.partial: sk("partial session"); continue
            if S.listed(d, d, "P").is_empty(): sk("no 0DTE"); continue
            px = S.und_price(d, T_in); k, occ, tie = S.atm(d, d, "P", px)
            rec = S.recorded(d, occ, T_in)
            if rec is None: sk("chosen contract not traded in 5 min before entry"); continue
            ef = R.buy_fill(rec[0]); n = math.floor(budget / (ef * 100) + 1e-9)
            if n < 1: sk("size below one unit"); continue
            T_out = T_in + hold; reason = "time"; ex = None
            for t in range(T_in + 1, T_out + 1):
                r = S.recorded(d, occ, t)
                if r is None: continue
                gain = R.sell_fill(r[0]) - ef
                if gain >= ef * target / 100 - 1e-9:
                    ex = {"t": t, "prints": [r[0]], "print_m": [r[1]], "kind": "x", "settled": False}; reason = "target"; break
                if -gain >= ef * stop / 100 - 1e-9:
                    ex = {"t": t, "prints": [r[0]], "print_m": [r[1]], "kind": "x", "settled": False}; reason = "stop"; break
            if ex is None:
                ex = R.exit_legs(S, d, [{"occ": occ, "strike": k, "right": "P", "side": 1}], T_out, expiring=True)
                if ex["settled"]: reason = "expiration"
            pn = R.pnl_of([{"occ": occ, "strike": k, "right": "P", "side": 1}], [rec[0]], ex)
            trades.append({"date": d, "entry_min": T_in, "occ": occ, "strike": k, "units": n, "entry_print": rec[0], "entry_fill": ef,
                           "exit_min": ex["t"], "exit_print": ex["prints"][0], "exit_fill": pn["exit_fills"][0], "exit_reason": reason,
                           "commissions": pn["commissions"] * n, "slippage": pn["slippage"] * n, "pnl": pn["pnl"] * n, "exit_date": d})
    return trades, skips

if __name__ == "__main__":
    S = R.Sym("SPY")
    for n, f in (("7", run7), ("8", run8)):
        if n in (sys.argv[1:] or ["7", "8"]):
            t, s = f(S)
            R.save(int(n), t, s)
