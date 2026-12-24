"""The 95% interval of a futures result: one rule for money, shares, averages and a correlation (T.INTERVAL says it in words).

The trade dates are redrawn 1,000 times in runs of five neighbouring dates (a block bootstrap, seed 0), so that dates that lean on the one
before are not taken for independent ones. The runs wrap round from the last date to the first; otherwise those at either end are hardly ever
drawn. The spread of the draws is too small when they are made of few runs, so each end is moved away from the result by Student's t for
their number k = dates / 5: by t(0.975, k - 1) / 1.96 x sqrt(k / (k - 1)). Without both (V13) the interval held the true value of independent
results 83 times in 100 at 20 dates, 58 at 10.
"""
from __future__ import annotations

import math
from typing import Callable

import numpy as np

RUN, DRAWS = 5, 1000
LEAST_DATES = 15  # three runs: with fewer there is nothing to tell their spread from
LEAST_TRADED = 10  # trade dates with a trade that a backtest's range needs: redrawing sixty dates of which two traded only repeats those two


def interval(n: int, figure: Callable[[np.ndarray], float | None], lowest: float | None = None, highest: float | None = None,
             deciding: int | None = None) -> list[float] | None:
    """[low, high] of `figure`, a function of the positions of the trade dates drawn, over `n` trade dates in order; None when there are too few
    of them, or when they do not differ. `lowest` and `highest` hold what the figure can never pass. A share of exactly 0 or 100% has no spread
    to draw: it gets the exact bound for `deciding` dates that all came out one way."""
    if n < LEAST_DATES:
        return None
    at = figure(np.arange(n))
    if at is None:
        return None
    if deciding and lowest is not None and highest is not None and at in (lowest, highest):
        least = 0.025 ** (1.0 / deciding)  # the smallest true share that still gives this many of the same in a row 2.5% of the time
        return [lowest + (highest - lowest) * least, highest] if at == highest else [lowest, highest - (highest - lowest) * least]
    from scipy.stats import t
    starts = np.random.default_rng(0).integers(0, n, size=(DRAWS, math.ceil(n / RUN)))
    picks = (starts[:, :, None] + np.arange(RUN)).reshape(DRAWS, -1)[:, :n] % n
    drawn = [v for v in map(figure, picks) if v is not None]
    if len(drawn) < DRAWS // 2 or min(drawn) == max(drawn):
        return None
    k = n / RUN
    wider = float(t.ppf(0.975, k - 1)) / 1.959964 * math.sqrt(k / (k - 1))
    low = at - max(0.0, at - float(np.percentile(drawn, 2.5))) * wider
    high = at + max(0.0, float(np.percentile(drawn, 97.5)) - at) * wider
    return [low if lowest is None else max(low, lowest), high if highest is None else min(high, highest)]
