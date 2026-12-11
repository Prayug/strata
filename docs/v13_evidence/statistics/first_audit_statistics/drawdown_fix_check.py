"""The proposed repair of strata.analytics.metrics.drawdown (peak starts at the starting capital), on the two hand-worked
fixtures of metrics_by_hand.py and on the existing test's fixture (tests/test_data_research_opt.py::test_metrics_hand_values)."""
import numpy as np


def drawdown_fixed(equity: np.ndarray, initial: float):
    peak = np.maximum.accumulate(np.r_[initial, equity])[1:]
    dd = equity / peak - 1
    longest = cur = 0
    for x in dd:
        cur = cur + 1 if x < 0 else 0
        longest = max(longest, cur)
    return dd, float(dd.min()), longest, float((equity - peak).min())


for name, init, eq, want in (
        ("falls first, never regains its capital", 100_000.0, [95_000.0, 94_000.0, 96_000.0, 97_000.0, 96_500.0], (-0.06, 5, -6000.0)),
        ("one loss then flat", 100_000.0, [99_546.0] * 5, (-0.00454, 5, -454.0)),
        ("existing test fixture (never below its capital first)", 1000.0, [1000.0, 1100.0, 990.0, 1089.0], (990 / 1100 - 1, 2, -110.0))):
    dd, mdd, ln, dollars = drawdown_fixed(np.array(eq), init)
    ok = abs(mdd - want[0]) < 1e-9 and ln == want[1] and abs(dollars - want[2]) < 1e-6
    print(f"{'OK  ' if ok else 'DIFF'} {name}: max drawdown {mdd:.5f} (hand {want[0]:.5f}), longest {ln} sessions (hand {want[1]}), dollars {dollars:.2f} (hand {want[2]:.2f})")
