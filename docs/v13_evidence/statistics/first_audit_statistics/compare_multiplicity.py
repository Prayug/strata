"""strata.plan.compare.view: how often does a comparison of strategies that are ALL pure noise (no real difference between any
two) tell the reader that some pair's difference "is unlikely to be chance alone"?

Synthetic fixture. K strategies each trade once on each of 250 sessions; every trade's profit is an independent draw from the
same distribution (normal, mean 0, sd $100). So there is no real difference between any two. With one pair the sentence should
appear in about 5% of comparisons (a 95% interval). A comparison page shows every pair: K*(K-1)/2 tests, none corrected.
Expected if the page's statements held at the 5% level as a whole: about 5% of pages with at least one such sentence."""
import sys

import numpy as np

from strata.plan import compare as CP

SESSIONS = [f"2023-{m:02d}-{d:02d}" for m in range(1, 13) for d in range(1, 22)][:250]


def record(i: int, pnl: np.ndarray) -> dict:
    trades = [{"id": j + 1, "entry_date": d, "strategy": f"S{i}", "pnl": float(p), "commissions": 0.0, "slippage": 0.0} for j, (d, p) in enumerate(zip(SESSIONS, pnl))]
    return {"result_id": f"r{i:02d}", "kind": "backtest", "status": "confirmed", "question": f"Strategy {i}", "plan": {"symbol": "SPY", "legs": [{"side": "buy", "right": "call"}]},
            "_trades": trades}


def run(K: int, reps: int, seed: int) -> None:
    rng = np.random.default_rng(seed)
    pages = total = 0
    npairs = K * (K - 1) // 2
    example = None
    for _ in range(reps):
        recs = [record(i, rng.normal(0, 100, len(SESSIONS))) for i in range(K)]
        v = CP.view(recs)
        hits = [p for p in v["pairs"] if "unlikely to be chance alone" in p["verdict"]]
        pages += bool(hits)
        total += len(hits)
        if hits and example is None:
            example = hits[0]["verdict"]
    print(f"K={K:2d} strategies, {npairs:2d} pairs: pages with at least one 'unlikely to be chance alone' = {pages}/{reps} = {100 * pages / reps:.0f}% "
          f"(expected about 5% if the page controlled its error rate); such sentences per page on average {total / reps:.2f} (5% of {npairs} = {0.05 * npairs:.2f})")
    return example


ex = None
for K in (2, 5, 12):
    e = run(K, int(sys.argv[1]) if len(sys.argv) > 1 else 200, 7)
    ex = ex or e
print()
print("an example sentence shown for two strategies that differ only by noise:")
print("  ", ex)
v = CP.view([record(i, np.random.default_rng(1).normal(0, 100, len(SESSIONS))) for i in range(3)])
print("notes of the page:", v["notes"])
