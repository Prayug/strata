"""Stored engine backtests (results/<id>/result.json + trades.json in the library SNAPSHOT, read-only) put through
strata.research.stats.backtest_robustness as GET /api/runs/{id}/robustness does. Which of them get a significance verdict
from the trade-level t-test while their trades overlap in time or share a session (so are not independent draws)? For those,
the same average is re-tested on per-session totals (profit by entry date) with a Hansen-Hodrick error over the longest hold."""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from scipy import stats as st

from strata.research import stats as ST

D = Path(sys.argv[1]) / "results"


def hh_p(x: np.ndarray, lags: int) -> float:
    n = x.size
    d = x - x.mean()
    lags = min(lags, n - 2)
    s = float(d @ d) / (n - 1) + sum(2 * float(d[k:] @ d[:-k]) / n for k in range(1, lags + 1))
    se = np.sqrt(max(s, 1e-300) / n)
    return float(2 * st.t.sf(abs(x.mean()) / se, max(2.0, n / (lags + 1) - 1)))


n = dep = sig = sig_dep = changed = 0
levels = Counter()
for p in sorted(D.glob("*/result.json")):
    tp = p.parent / "trades.json"
    if not tp.exists():
        continue
    res, trades = json.loads(p.read_text()), json.loads(tp.read_text())
    trades = [t for t in trades if t.get("pnl") is not None and t.get("entry_date")]
    if len(trades) < 3:
        continue
    n += 1
    rob = ST.backtest_robustness(res, trades)
    levels[rob["level"]] += 1
    per_day = Counter(t["entry_date"] for t in trades)
    multi = sum(1 for v in per_day.values() if v > 1)
    held = [t for t in trades if (t.get("exit_date") or t["entry_date"]) > t["entry_date"]]
    days = sorted(per_day)
    idx = {d: i for i, d in enumerate(days)}
    span = max((sum(1 for d in days if t["entry_date"] < d <= (t.get("exit_date") or t["entry_date"])) for t in held), default=0)
    dependent = multi > 0 or span > 0
    dep += dependent
    is_sig = rob["level"] in ("supported", "mixed")
    sig += is_sig
    if dependent and is_sig:
        sig_dep += 1
        tot = defaultdict(float)
        for t in trades:
            tot[t["entry_date"]] += float(t["pnl"])
        x = np.array([tot[d] for d in days])
        p_new = hh_p(x, span) if len(x) > 3 else None
        flip = p_new is not None and p_new >= 0.05
        changed += flip
        print(f"  {p.parent.name}: {len(trades)} trades on {len(days)} sessions; sessions with several entries {multi}; longest hold reaches {span} later entry sessions; "
              f"trade-level p {rob['full']['p_value']:.4f} -> verdict [{rob['level']}]; per-session, overlap-aware p {p_new if p_new is None else round(p_new, 4)}" + ("   <- no longer below 0.05" if flip else ""))
print(f"stored engine backtests with at least 3 trades: {n}; verdict levels {dict(levels)}")
print(f"with trades that overlap or share a session: {dep}; with a significance verdict (supported or mixed): {sig}; both: {sig_dep}; of those, no longer significant on per-session totals with an overlap-aware error: {changed}")
