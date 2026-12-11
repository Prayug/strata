"""strata.research.matching.matched_comparison when there is NOTHING left after matching (synthetic, known answer).

The outcome depends only on a control z; the condition is more likely when z is high. So the plain difference is large, and
against sessions matched on z the true difference is exactly zero. A sound verdict is 'no longer distinguishable from zero'
in about 95% of histories. 'reverses' ("the difference changes sign after matching") should be said only when the matched
estimate is distinguishable from zero on the other side."""
import sys
from datetime import date, timedelta

import numpy as np

from strata.research import matching as MT

SIMS = int(sys.argv[1]) if len(sys.argv) > 1 else 200
N = 1500
d, days = date(2012, 1, 3), []
while len(days) < N:
    if d.weekday() < 5:
        days.append(d.isoformat())
    d += timedelta(days=1)
days = np.array(days)
rng = np.random.default_rng(15)
verd, rev_incl_zero, example = {}, 0, None
for s in range(SIMS):
    z = rng.normal(0, 1, N)
    treated = rng.random(N) < 1 / (1 + np.exp(-(z * 1.2 - 2.0)))
    y = (rng.random(N) < 1 / (1 + np.exp(-(0.9 * z)))).astype(float)
    o = MT.matched_comparison(days, y, treated, ~treated, [{"name": "z", "label": "the control", "values": z}], reps=400)
    verd[o["verdict"]] = verd.get(o["verdict"], 0) + 1
    if o["verdict"] == "reverses":
        main = o["nearest"] if o["nearest"] and o["nearest"].get("matched", 0) >= MT.MIN_MATCHED else o["stratified"]
        lo, hi = main["ci95"]
        inc = lo is not None and lo <= 0 <= hi
        rev_incl_zero += inc
        if inc and example is None:
            example = o["sentence"]
print(f"{SIMS} histories with no difference left after matching: verdicts {verd}")
print(f"observed: 'reverses' in {100 * verd.get('reverses', 0) / SIMS:.0f}% of histories; in {rev_incl_zero} of those {verd.get('reverses', 0)} the matched estimate's own 95% interval includes zero")
print("expected: 'not_distinguishable' in about 95%; 'reverses' only when the interval excludes zero on the other side (about 2.5%)")
print("an example sentence:", example)
