"""strata.research.stats.study_robustness for a SIGNAL-timed study whose signal is pure noise (synthetic, known answer).

Each session is a driftless one-minute random walk (390 minutes, about 1% a day). The 'signal' fires at 14:30 (minute 300) on a
random fifth of the sessions, unrelated to anything. Outcome: +0.5% from the entry price is touched before the close.
  qualifying sessions: observed from the signal (90 minutes left)       baseline: every session observed from its OPEN (390)
which is how research/study.py:350 builds the baseline of a signal-timed study, and research/stats.py:109 tests the two
against each other. A like-for-like baseline (every session observed from 14:30) differs from the qualifying sessions by
chance only, so the honest verdict is 'not distinguishable'."""
from datetime import date, timedelta

import numpy as np

from strata.research import stats as RS

rng = np.random.default_rng(8)
d, days = date(2016, 1, 4), []
while len(days) < 2000:
    if d.weekday() < 5:
        days.append(d.isoformat())
    d += timedelta(days=1)
n = len(days)
steps = rng.normal(0, 0.01 / np.sqrt(390), (n, 390))
path = np.cumsum(steps, axis=1)                                        # log price against the open
touch_open = (path.max(axis=1) >= np.log(1.005))                       # +0.5% from the open, any time in the session
after = path[:, 300:] - path[:, [299]]
touch_sig = (after.max(axis=1) >= np.log(1.005))                       # +0.5% from the 14:30 price, before the close
qual = rng.random(n) < 0.2
sessions = [{"date": dd, "outcome": "target" if t else "neither", "end_return_pct": float((np.exp(a[-1]) - 1) * 100)} for dd, q, t, a in zip(days, qual, touch_sig, after) if q]
by_year = []
for y in sorted({dd[:4] for dd in days}):
    rows = [s for s in sessions if s["date"][:4] == y]
    by_year.append({"year": y, "n": len(rows), "probability": sum(s["outcome"] == "target" for s in rows) / max(len(rows), 1)})
res = {"stats": {"qualifying_sessions": len(sessions), "ambiguous": 0, "target_first": sum(s["outcome"] == "target" for s in sessions), "baseline_probability": float(touch_open.mean())},
       "sessions": sessions, "by_year": by_year, "config": {"entry_time": "signal", "target": {"kind": "pct", "value": 0.5}, "measure": "touch"},
       "baseline_sessions": {"dates": days, "outcomes": "".join("t" if t else "n" for t in touch_open), "end_returns": [float((np.exp(p[-1]) - 1) * 100) for p in path]}}
rob = RS.study_robustness(res)
print(f"qualifying (from the signal, 90 minutes): {100 * touch_sig[qual].mean():.1f}% of {qual.sum()};  baseline as built (from the open, 390 minutes): {100 * touch_open.mean():.1f}% of {n}")
print(f"like-for-like (every other session from 14:30): {100 * touch_sig[~qual].mean():.1f}% of {(~qual).sum()}")
for c in rob["checks"]:
    print(f"  check {c['name']!r}: ok={c['ok']}  {c['detail']}")
print(f"verdict observed: [{rob['level']}] {rob['verdict']}")
print("verdict expected: [none] Not distinguishable from the baseline (the signal is noise; only the length of the window differs)")
