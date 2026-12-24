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


def exact(hits: list[int], cases: list[int]) -> list[float] | None:
    """The exact 95% range of a share in percent (Clopper and Pearson), from its hits and its cases on each trade date. Cases of one day that lean on
    each other count for fewer: for as many as would give, independent of each other, the spread between the days that was measured (Korn and
    Graubard). Redrawing dates cannot do this near 0 or 100%: 39 of 40 redrawn is hardly ever less than 36, though a true 87% gives it."""
    from scipy.stats import beta
    k, n = np.asarray(hits, float), np.asarray(cases, float)
    k, n = k[n > 0], n[n > 0]
    if not n.size:
        return None
    share, total = k.sum() / n.sum(), n.sum()
    if k.sum() in (0.0, total):
        worth = n.size  # no spread to measure: one case a day
    else:
        worth = min(total, share * (1 - share) * total ** 2 / max(float(((k - share * n) ** 2).sum()), 1e-300))
    worth = max(1, math.floor(worth + 1e-6))
    few, many = math.floor(share * worth + 1e-6), math.ceil(share * worth - 1e-6)
    return [100.0 * float(beta.ppf(0.025, few, worth - few + 1)) if few else 0.0, 100.0 * float(beta.ppf(0.975, many + 1, worth - many)) if many < worth else 100.0]


def interval(n: int, figure: Callable[[np.ndarray], float | None], lowest: float | None = None, highest: float | None = None,
             share: list[float] | None = None) -> list[float] | None:
    """[low, high] of `figure`, a function of the positions of the trade dates drawn, over `n` trade dates in order; None when there are too few
    of them, or when they do not differ. `lowest` and `highest` hold what the figure can never pass. `share`: the `exact` range of a figure that is
    a share: the range is never narrower than it, and is it where the draws come out alike."""
    if n < LEAST_DATES:
        return None
    at = figure(np.arange(n))
    if at is None:
        return None
    if share is not None and at in (lowest, highest):
        return share
    from scipy.stats import t
    starts = np.random.default_rng(0).integers(0, n, size=(DRAWS, math.ceil(n / RUN)))
    picks = (starts[:, :, None] + np.arange(RUN)).reshape(DRAWS, -1)[:, :n] % n
    drawn = [v for v in map(figure, picks) if v is not None]
    if len(drawn) < DRAWS // 2 or min(drawn) == max(drawn):
        return share
    k = n / RUN
    wider = float(t.ppf(0.975, k - 1)) / 1.959964 * math.sqrt(k / (k - 1))
    low = at - max(0.0, at - float(np.percentile(drawn, 2.5))) * wider
    high = at + max(0.0, float(np.percentile(drawn, 97.5)) - at) * wider
    if share is not None:
        low, high = min(low, share[0]), max(high, share[1])
    return [low if lowest is None else max(low, lowest), high if highest is None else min(high, highest)]
