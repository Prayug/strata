"""The proposed repair for the comparison page, measured on the same synthetic null as compare_multiplicity.py (K strategies
that are all pure noise): the page's own pair p-values, Holm-adjusted over the pairs of the page
(strata.research.robust.adjust, already in the repository). Expected: at most about 5% of pages with any pair below 0.05."""
import sys

import numpy as np

from strata.plan import compare as CP
from strata.research import robust as R

from compare_multiplicity import SESSIONS, record  # noqa: F401  (the same fixture)

REPS = int(sys.argv[1]) if len(sys.argv) > 1 else 300
for K in (2, 5, 12):
    rng = np.random.default_rng(70 + K)
    now = fixed = 0
    for _ in range(REPS):
        v = CP.view([record(i, rng.normal(0, 100, len(SESSIONS))) for i in range(K)])
        ps = [p["p_value"] for p in v["pairs"]]
        now += any("unlikely to be chance alone" in p["verdict"] for p in v["pairs"])
        fixed += any(a is not None and a < 0.05 for a in R.adjust(ps, "holm"))
    print(f"K={K:2d} ({K * (K - 1) // 2:2d} pairs): pages with at least one pair called unlikely to be chance: now {100 * now / REPS:4.1f}%   with Holm over the page's pairs {100 * fixed / REPS:4.1f}%   (nominal 5%)")
