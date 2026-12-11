"""How often do Strata's significance statements call pure noise significant when outcomes overlap in time?

Synthetic fixture with a KNOWN answer: closes follow a driftless random walk with independent daily moves, so nothing known at
session t says anything about what follows it. The true difference between any group of sessions and the rest is exactly zero,
and the true average profit of any trade rule is exactly zero. A sound 5% test then says "significant" about 5 times in 100.

  A. V12 study (strata.plan.result.figures -> stats.two_proportions, the "against the other sessions" p-value)
       condition known at t: the close is below its 50-session average;  outcome: the close h sessions later is above today's
  B. the older research layer's week-resampling test for the same question (strata.research.evidence.compare -> robust.lift_test)
  C. V12 backtest (strata.plan.backtest.figures -> stats.mean_interval, the "could chance alone give this" p-value)
       one trade opened every session and held h sessions (max_open >= h), profit = $10,000 x the move over the hold
  D. V12 backtest with two entries in one session that close together (10:00 and 12:00, both closed at the close)
"""
import sys
from datetime import date, timedelta

import numpy as np

from strata.plan import stats as PS
from strata.research import evidence as EV

SIMS = int(sys.argv[1]) if len(sys.argv) > 1 else 300
N = 2500


def weekdays(n: int) -> np.ndarray:
    d, out = date(2014, 1, 2), []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return np.array(out)


DAYS = weekdays(N)


def rate(ps: list, a: float = 0.05) -> str:
    ps = [p for p in ps if p is not None]
    return f"{100 * np.mean(np.array(ps) < a):5.1f}%"


print(f"{SIMS} simulated histories of {N} sessions each; nominal rate of a 5% test: 5.0%\n")
print("A/B. a study: 'close below its 50-session average' against the other sessions, outcome 'close h sessions later is higher'")
print("   h   V12 plan two_proportions p<0.05   Wilson 95% misses the true 50%   research week-resampling p<0.05 (iid p<0.05)")
for h in (1, 5, 10, 20):
    rng = np.random.default_rng(100 + h)
    pa, pb, pb_iid, miss = [], [], [], 0
    for s in range(SIMS):
        r = rng.normal(0, 0.01, N)
        c = 100 * np.exp(np.cumsum(r))
        sma = np.convolve(c, np.ones(50) / 50, mode="full")[:N]
        ok = np.zeros(N, bool)
        ok[49:N - h] = True                       # has a 50-session average and a close h sessions later
        up = np.zeros(N, bool)
        up[:N - h] = c[h:] > c[:N - h]
        q = ok & (c < sma)
        k, n = int(up[q].sum()), int(q.sum())
        bk, bn = int(up[ok].sum()), int(ok.sum())
        # exactly what strata/plan/result.py:112 computes
        pa.append(PS.two_proportions(k, n, bk - k, bn - n)["p_value"])
        w = PS.wilson(k, n)
        miss += not (w[0] <= 50.0 <= w[1])
        if s < min(SIMS, 150):                   # the resampling test is slower: fewer histories
            code = np.where(ok, np.where(up, 0, 2), -1)
            e = EV.compare(DAYS, code, np.zeros(N), q, ok, "up", reps=400)
            pb.append(e["p_value"])
            pb_iid.append(e["p_iid"])
    print(f"  {h:2d}   {rate(pa)}                           {100 * miss / SIMS:5.1f}%                          {rate(pb)} ({rate(pb_iid)})   [{len(pb)} histories]")

print("\nC. a backtest: one trade every session, held h sessions; true average profit is zero")
print("   h   V12 mean_interval p<0.05   p<0.01   (the page then says 'would come up fewer than 1 time in 100 by chance')")
for h in (1, 2, 5, 10):
    rng = np.random.default_rng(200 + h)
    pc = []
    for s in range(SIMS):
        r = rng.normal(0, 0.01, 1000)
        c = 100 * np.exp(np.cumsum(r))
        pnl = 10_000 * (c[h:] / c[:-h] - 1)
        pc.append(PS.mean_interval(list(pnl))["p_value"])       # exactly what strata/plan/backtest.py:1184 computes
    print(f"  {h:2d}   {rate(pc)}                     {rate(pc, 0.01)}")

print("\nD. a backtest: two entries a session (10:00 and 12:00), both closed at the close; true average profit is zero")
rng = np.random.default_rng(300)
pd_ = []
for s in range(SIMS):
    am, pm = rng.normal(0, 0.006, 500), rng.normal(0, 0.008, 500)   # 10:00-12:00 move, 12:00-close move
    pnl = np.c_[10_000 * (am + pm), 10_000 * pm].ravel()            # the first trade holds through both, the second only the afternoon
    pd_.append(PS.mean_interval(list(pnl))["p_value"])
print(f"       V12 mean_interval p<0.05: {rate(pd_)}   p<0.01: {rate(pd_, 0.01)}")
