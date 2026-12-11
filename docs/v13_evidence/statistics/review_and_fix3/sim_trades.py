"""SYNTHETIC null: a driftless market, overlapping trades with no edge. How often does trade_mean_interval's 95% range miss zero?"""
import sys, numpy as np
from datetime import date, timedelta
from strata.plan import stats as S

def bdays(n):
    out, d = [], date(2015, 1, 5)
    while len(out) < n:
        if d.weekday() < 5: out.append(d.isoformat())
        d += timedelta(days=1)
    return out

def run(n, h, reps, kind="normal", every=1, per_day=1, seed=1):
    rng = np.random.default_rng(seed)
    days = bdays(n + h + 1)
    miss = wh = 0; meth = set(); lags = set()
    for _ in range(reps):
        if kind == "normal": r = rng.standard_normal(n + h + 1)
        elif kind == "t3": r = rng.standard_t(3, n + h + 1)
        elif kind == "garch":
            r = np.empty(n + h + 1); v = 1.0
            for i in range(len(r)):
                r[i] = np.sqrt(v) * rng.standard_normal(); v = 0.05 + 0.15 * r[i] ** 2 + 0.80 * v
        c = np.concatenate([[0], np.cumsum(r)])
        trades = []
        for i in range(0, n, every):
            for k in range(per_day):
                trades.append({"entry_date": days[i], "exit_date": days[i + h], "pnl": float(c[i + h] - c[i]) if k == 0 else float(c[i + h] - c[i]) + rng.standard_normal() * 0.1})
        out = S.trade_mean_interval(trades)
        meth.add(out["method"]); lags.add(out["overlap"]["lag"])
        if out.get("low") is None: wh += 1; continue
        if out["low"] > 0 or out["high"] < 0: miss += 1
    done = reps - wh
    print(f"{kind:7s} n_sessions={n:4d} hold={h:2d} every={every} per_day={per_day} lag={sorted(lags)} method={sorted(meth)} withheld={wh}/{reps}  95% range misses zero: {miss}/{done} = {100*miss/max(done,1):.1f}%  (nominal 5.0%)", flush=True)

if __name__ == "__main__":
    R = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
    pass
    run(250, 1, R)
    run(250, 5, R)
    run(72, 5, R)                        # the smallest sample that is tested at lag 5: 12 stretches
    run(132, 10, R)                      # the smallest at lag 10
    run(500, 10, R)
    run(250, 5, R, kind="t3")
    run(250, 5, R, kind="garch")
    run(504, 21, R, kind="normal")
    run(300, 5, R, every=3)              # gaps between entry sessions
    run(250, 5, R, per_day=4)
