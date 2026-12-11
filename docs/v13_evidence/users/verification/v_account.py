"""Replay stored trades against the prop-trader's stated rules (ACCOUNT.md): $50,000 start, $3,000 target on the closed balance,
$2,000 trailing drawdown from the highest end-of-day balance, stops rising at $50,000, ends the account when equity (open P&L,
via each trade's mae) touches it; $1,000 daily loss = stop for the day; at least 5 trading days. One account per trade date."""
import numpy as np, sys
from collections import OrderedDict
from vlib import result
def trades(rid, size=1):
    out = []
    for t in result(rid)["_trades"]:
        d = t.get("trade_date") or t.get("entry_date")
        mae = t.get("mae"); mae = min(mae, 0) if mae is not None else min(t["pnl"], 0)
        out.append((d, t["pnl"] * size, mae * size, (t.get("exit_time") or "")))
    return out
def run(T, start, verbose=False):
    bal, peak, days, daily_stops = 50000.0, 50000.0, [], 0
    by_day = OrderedDict()
    for d, p, m, x in T:
        if d >= start: by_day.setdefault(d, []).append((p, m))
    for d, ts in by_day.items():
        thr = min(peak - 2000, 50000.0); day_pnl = 0.0; stopped = False
        days.append(d)
        for p, m in ts:
            if stopped: break
            if bal + m <= thr + 1e-9: return ("fail", d, len(days), daily_stops)
            if day_pnl + m <= -1000 + 1e-9: daily_stops += 1; stopped = True  # (never reached here; reported if so)
            bal += p; day_pnl += p
            if bal - 50000 >= 3000 - 1e-9 and len(days) >= 5: return ("pass", d, len(days), daily_stops)
        peak = max(peak, bal)
    return ("running", None, len(days), daily_stops)
for rid, size in [(a, float(b)) for a, b in (x.split("x") if "x" in x else (x, "1") for x in sys.argv[1:])]:
    T = trades(rid, size); starts = sorted(set(t[0] for t in T))
    R = {s: run(T, s) for s in starts}
    P = [s for s in starts if R[s][0] == "pass"]; F = [s for s in starts if R[s][0] == "fail"]; U = [s for s in starts if R[s][0] == "running"]
    dp = [R[s][2] for s in P]
    print(f"== {rid} x{size}: starts {len(starts)} pass {len(P)} fail {len(F)} running {len(U)} rate {len(P)/(len(P)+len(F))*100:.2f}% "
          f"days-to-pass median {np.median(dp) if dp else None} min {min(dp) if dp else None} max {max(dp) if dp else None}; daily-limit stops {sum(R[s][3] for s in starts)}")
    print("   pass starts:", P[:20])
    for s in sys.stdin.readline().split() if False else []: pass
    globals()["R_" + rid] = R
    for s in ("2026-09-10", "2026-10-01", "2026-10-28", "2026-11-05", "2026-11-12", "2024-01-19", "2025-01-02", "2025-06-02", "2026-01-02", "2026-06-01", "2026-11-02", "2026-09-01", "2026-10-15", "2024-04-01", "2025-08-01", "2026-04-01", "2025-03-03"):
        if s in R: print(f"   start {s}: {R[s]}")
