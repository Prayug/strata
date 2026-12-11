"""trade_mean_interval: degenerate inputs, and a SYNTHETIC null where every session's trade is held to that week's Friday close."""
import numpy as np
from datetime import date, timedelta
from strata.plan import stats as S
def bdays(n):
    out, d = [], date(2015, 1, 5)
    while len(out) < n:
        if d.weekday() < 5: out.append(d)
        d += timedelta(days=1)
    return out
T = lambda d, x, p: {"entry_date": d, "exit_date": x, "pnl": p}
print("zero trades:", S.trade_mean_interval([]))
print("one trade:", S.trade_mean_interval([T("2024-01-02", "2024-01-02", 5.0)]))
print("all losses, one a session, same amount:", {k: v for k, v in S.trade_mean_interval([T(d.isoformat(), d.isoformat(), -10.0) for d in bdays(30)]).items() if k != "overlap"})
r = S.trade_mean_interval([T("2024-01-02", "2024-01-02", float(i)) for i in range(30)]); print("30 trades all on one day:", {k: v for k, v in r.items() if k != "overlap"}, r["overlap"])
r = S.trade_mean_interval([T("2024-01-02", "2024-01-02", 1.0), T("2024-01-02", "2024-01-02", 2.0)] + [T(d.isoformat(), d.isoformat(), float(i % 3 - 1)) for i, d in enumerate(bdays(40)[5:])])
print("one crowded session among 36:", {k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items() if k != "overlap"})
# one long position among 300 one-session trades
ds = bdays(300); tr = [T(d.isoformat(), d.isoformat(), float(np.sin(i))) for i, d in enumerate(ds)]; tr[10] = T(ds[10].isoformat(), ds[45].isoformat(), 3.0)
r = S.trade_mean_interval(tr); print("300 one-session trades, ONE held 35 sessions:", r["overlap"], "periods", r["periods"], "| p:", r["p_value"], "|", r.get("withheld"))
# an open trade with no exit date among overlapping entries
tr = [T(d.isoformat(), None, 1.0) for d in ds[:50]]
print("50 trades never closed (no exit date), entered on consecutive sessions:", S.overlap(tr))

def weekly(n, R, kind, seed=2):
    rng = np.random.default_rng(seed); days = bdays(n); miss = wh = 0; lag = set()
    for _ in range(R):
        r = rng.standard_normal(n)
        trades = []
        for i, d in enumerate(days):
            j = i + (4 - d.weekday())
            if j >= n: continue
            x = r[i:j + 1].sum()                       # entered at the open, held to Friday's close
            pnl = x if kind == "long" else min(1.0, 1.0 + x) - 1.0 + 0.4   # 'short put': gains capped, losses not; then centred below
            trades.append(T(d.isoformat(), days[j].isoformat(), float(pnl)))
        if kind != "long":
            mu = np.mean([t["pnl"] for t in trades]); 
        o = S.trade_mean_interval(trades); lag.add(o["overlap"]["lag"])
        if o["low"] is None: wh += 1; continue
        miss += o["low"] > 0 or o["high"] < 0
    print(f"held to Friday ({kind}), {n} sessions: lag {sorted(lag)}, withheld {wh}, 95% range misses zero {100*miss/max(R-wh,1):.1f}% of {R-wh}  (nominal 5%)")
weekly(250, 1000, "long"); weekly(120, 1000, "long")
