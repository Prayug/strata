"""Independent reference (no strata import), plan 9: QQQ 0DTE put credit spread.
Sell the at-the-money put, buy the put 5 points lower, at 11:00; target 50% of the credit, stop when buying back costs 2x the
credit (multiple 2), else hold to expiration (both legs settled at intrinsic against the official close, no costs).
Credit C = sell_fill(short) - buy_fill(long); cost to close at t = buy_fill(short_t) - sell_fill(long_t); looked at once a
minute only when both legs have a recent print. LAST_LOOK: 'before_close' looks at minutes T_in+1 .. C-1, 'at_close' to C."""
import sys
import polars as pl
sys.path.insert(0, "<scratch>/findings/recompute-backtests")
import ref as R

def run9(S, last_look):
    trades, skips = [], {}
    first, last = S.opt_dates[0], S.opt_dates[-1]
    T_in = 660
    for d in S.sessions:
        if d < first or d > last: continue
        sk = lambda w: skips.setdefault(w, []).append(d.isoformat())
        C = S.close_minute(d)
        if d in S.partial: sk("partial session"); continue
        if S.listed(d, d, "P").is_empty(): sk("no 0DTE"); continue
        px = S.und_price(d, T_in); k, occ, tie = S.atm(d, d, "P", px)
        ls = S.listed(d, d, "P")["strike"].sort().to_list()
        half = (sorted([b - a for a, b in zip(ls, ls[1:])])[len(ls) // 2 - 1 if len(ls) % 2 == 0 else len(ls) // 2] if len(ls) > 1 else 1.0) / 2
        if not (ls[0] - half - 1e-9 <= px <= ls[-1] + half + 1e-9): sk("outside stored strikes"); continue
        rec1 = S.recorded(d, occ, T_in)
        if rec1 is None: sk("chosen contract not traded in 5 min before entry"); continue
        occ2 = S.occ_at(d, d, "P", k - 5.0)
        if occ2 is None: sk("second leg strike not listed"); continue
        rec2 = S.recorded(d, occ2, T_in)
        if rec2 is None: sk("second leg no usable price"); continue
        credit = R.sell_fill(rec1[0]) - R.buy_fill(rec2[0])
        if credit <= 0: sk("no credit"); continue
        reason, ex = "expiration", None
        for t in range(T_in + 1, (C if last_look == "at_close" else C - 1) + 1):
            a, b = S.recorded(d, occ, t), S.recorded(d, occ2, t)
            if a is None or b is None: continue
            cost = R.buy_fill(a[0]) - R.sell_fill(b[0])
            gain = credit - cost
            if gain >= 0.5 * credit - 1e-9:
                reason, ex = "target", (t, a[0], b[0]); break
            if cost >= 2 * credit - 1e-9:
                reason, ex = "stop", (t, a[0], b[0]); break
        if ex:
            t, p1, p2 = ex
            x1, x2 = R.buy_fill(p1), R.sell_fill(p2)
            comm = 0.70 * 4
            pnl = (credit - (x1 - x2)) * 100 - comm
            slip = (abs(R.sell_fill(rec1[0]) - rec1[0]) + abs(R.buy_fill(rec2[0]) - rec2[0]) + abs(x1 - p1) + abs(x2 - p2)) * 100
        else:
            t = C; off = S.daily[d]
            v1 = max(k - off, 0.0); v1 = v1 if v1 >= 0.01 - 1e-9 else 0.0
            v2 = max(k - 5.0 - off, 0.0); v2 = v2 if v2 >= 0.01 - 1e-9 else 0.0
            x1, x2, comm = v1, v2, 0.70 * 2
            pnl = (credit - (v1 - v2)) * 100 - comm
            slip = (abs(R.sell_fill(rec1[0]) - rec1[0]) + abs(R.buy_fill(rec2[0]) - rec2[0])) * 100
        trades.append({"date": d, "occ": occ, "occ2": occ2, "strike": k, "strike2": k - 5.0, "und_at_entry": px, "credit": credit,
                       "entry_print": rec1[0], "entry_print2": rec2[0], "exit_min": t, "exit_reason": reason, "exit_short": x1, "exit_long": x2,
                       "commissions": comm, "slippage": slip, "pnl": pnl, "exit_date": d})
    return trades, skips

if __name__ == "__main__":
    S = R.Sym("QQQ")
    for v, n in (("before_close", 9), ("at_close", 90)):
        t, s = run9(S, v)
        R.save(n, t, s)
