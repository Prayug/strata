"""V13 R2 (proposal rank 3): one chance figure for three or more groups (stats.k_proportions, and the groups finding of
insight.study), worked out at read time from the stored counts.

The tables are SYNTHETIC (made up for the test, not market data), except QQQ_MONTHS: the per-month counts of a confirmed study
run on a sandbox copy of the real store tonight (QQQ, close above open, split by month, whole history; result aef2686f5a12),
copied here as plain numbers."""
from __future__ import annotations

import random

import pytest
from scipy.stats import chi2, chi2_contingency

from strata.plan import insight, stats

QQQ_MONTHS = ([290, 302, 297, 298, 326, 293, 319, 333, 287, 327, 308, 278], [547, 518, 606, 579, 592, 594, 592, 620, 568, 618, 572, 577])
FIVE = ([120, 101, 98, 131, 110], [230, 228, 226, 233, 229])  # synthetic weekday-like table


def _pearson(ks, ns):
    """Pearson's chi-square by hand, for the agreement test."""
    p = sum(ks) / sum(ns)
    x = sum((k - n * p) ** 2 / (n * p) + ((n - k) - n * (1 - p)) ** 2 / (n * (1 - p)) for k, n in zip(ks, ns))
    return x, float(chi2.sf(x, len(ks) - 1))


@pytest.mark.parametrize("table", [QQQ_MONTHS, FIVE])
def test_it_agrees_with_scipy_and_with_the_formula_by_hand(table):
    r = stats.k_proportions(*table)
    ref = chi2_contingency([[k, n - k] for k, n in zip(*table)], correction=False)
    hand = _pearson(*table)
    assert r["chi2"] == pytest.approx(ref[0]) == pytest.approx(hand[0])
    assert r["p_value"] == pytest.approx(ref[1]) == pytest.approx(hand[1])
    assert r["df"] == len(table[0]) - 1


def test_on_tables_with_one_true_rate_about_five_in_100_fall_below_five_percent():
    rng = random.Random(20261211)
    below = 0
    trials = 2000
    for _ in range(trials):
        ns = [rng.randint(150, 260) for _ in range(5)]
        ks = [sum(rng.random() < 0.53 for _ in range(n)) for n in ns]
        below += stats.k_proportions(ks, ns)["p_value"] < 0.05
    assert 0.04 <= below / trials <= 0.06


def test_an_expected_count_under_five_gives_no_figure():
    assert stats.k_proportions([1, 0, 2], [40, 40, 40]) is None  # 3 of 120 had it: 1 expected per group
    assert stats.k_proportions([0, 0, 0], [40, 40, 40]) is None


def _record(ks, ns, split="weekday", labels=None):
    labels = labels or [str(i + 1) for i in range(len(ks))]
    return {"kind": "study", "status": "confirmed", "symbol": "SPY", "question": "synthetic",
            "plan": {"kind": "study", "symbol": "SPY", "measure": {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": "open"}},
                     "split_by": {"type": split}},
            "figures": {"measure": {"type": "frequency", "k": sum(ks), "n": sum(ns), "percent": 100 * sum(ks) / sum(ns)},
                        "split": [{"group": lab, "selected": n, "measure": {"type": "frequency", "k": k, "n": n, "percent": 100 * k / n}}
                                  for lab, k, n in zip(labels, ks, ns)]}}


def _groups_text(rec):
    return next(f for f in insight.study(rec)["findings"] if f["id"] == "groups")


def test_three_or_more_groups_get_one_sentence_for_the_whole_table():
    rec = _record(*FIVE, labels=["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"])
    f = _groups_text(rec)
    p = stats.k_proportions(*FIVE)["p_value"]
    assert f"If all 5 weekdays had one underlying rate, a spread this wide would come up {insight.times_in_100(p)} by chance." in f["text"]
    assert "Pearson's chi-square test" in f["text"] and "independent draw" in f["text"]
    assert f["numbers"]["spread"]["p_value"] == pytest.approx(p)


def test_years_are_worded_as_whether_they_differed_more_than_chance():
    f = _groups_text(_record(*QQQ_MONTHS, split="year", labels=[str(2010 + i) for i in range(12)]))
    assert "If every year had one underlying rate" in f["text"]
    assert "so the years differed more than chance would explain" in f["text"]  # p = 0.037


def test_months_are_named_in_the_sentence():
    f = _groups_text(_record(*QQQ_MONTHS, split="month"))
    assert "(December, 278 of 577)" in f["text"] and "(February, 302 of 518)" in f["text"]


def test_a_group_under_100_sessions_withholds_the_figure():
    ks, ns = [50, 41, 47], [96, 99, 120]
    f = _groups_text(_record(ks, ns))
    assert "No chance figure is given for the spread across the 3 weekdays: a weekday has fewer than 100 sessions." in f["text"]
    assert "by chance" not in f["text"] and f["numbers"]["spread"]["withheld"] == "a weekday has fewer than 100 sessions"


def test_an_outcome_spanning_several_sessions_withholds_the_figure():
    rec = _record(*FIVE)
    rec["plan"]["measure"]["outcome"] = {"type": "compare", "left": {"type": "close", "day": 5}, "op": ">", "right": "close"}
    f = _groups_text(rec)
    assert "No chance figure is given for the spread" in f["text"] and "not independent" in f["text"]


def test_groups_that_share_sessions_get_no_figure():
    ks, ns = FIVE
    rec = {"kind": "study", "status": "confirmed", "symbol": "SPY", "question": "synthetic",
           "plan": {"kind": "study", "symbol": "SPY", "measure": {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": "open"}},
                    "groups": [{"label": f"g{i}", "where": []} for i in range(5)]},
           "figures": {"measure": {"type": "frequency", "k": 1, "n": 2, "percent": 50.0},
                       "groups": [{"label": f"g{i}", "selected": n, "measure": {"type": "frequency", "k": k, "n": n, "percent": 100 * k / n}}
                                  for i, (k, n) in enumerate(zip(ks, ns))]},
           "_raw": {"first": {"groups": [{"selected": [f"2024-01-{d:02d}" for d in range(1, 20)]} for _ in range(5)]}}}
    f = _groups_text(rec)
    assert "some sessions are in more than one group" in f["text"]
    del rec["_raw"]
    assert "is not stored" in _groups_text(rec)["text"]


def test_two_groups_keep_their_own_sentence():
    f = _groups_text(_record([120, 101], [230, 228]))
    assert "spread" not in f["text"] and "spread" not in f["numbers"]
