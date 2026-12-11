"""strata.research.contrast: the categorical row tests 'the most different category' with a max-statistic permutation, so a
random group (synthetic, seeded) makes the weekday row look different about 5% of the time, not 19%."""
from __future__ import annotations

import numpy as np

from strata.research import contrast as K


def test_random_groups_rarely_make_the_weekday_row_significant():
    rng = np.random.default_rng(9)
    days = ["Mon", "Tue", "Wed", "Thu", "Fri"]
    hits, runs = 0, 60
    for _ in range(runs):
        items = [{"weekday": days[i % 5], "gap": float(rng.normal())} for i in range(300)]
        pick = rng.random(300) < 0.2
        group = [x for x, s in zip(items, pick) if s]
        rest = [x for x, s in zip(items, pick) if not s]
        row = next(r for r in K.compare(group, rest)["rows"] if r["feature"] == "weekday")
        hits += row["p"] < 0.05
    assert hits / runs <= 0.12


def test_a_category_that_really_differs_is_still_found():
    group = [{"weekday": "Mon"} for _ in range(30)] + [{"weekday": "Tue"} for _ in range(5)]
    rest = [{"weekday": d} for d in ("Mon", "Tue", "Wed", "Thu", "Fri") for _ in range(40)]
    row = next(r for r in K.compare(group, rest)["rows"] if r["feature"] == "weekday")
    assert row["category"] == "Mon" and row["p"] < 0.01
