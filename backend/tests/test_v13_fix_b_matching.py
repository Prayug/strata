"""The matched comparison's verdict (strata.research.matching._verdict), on hand-made estimates: a matched estimate whose own
95% interval includes zero is 'not distinguishable', whatever the sign of its point estimate; only an interval wholly on the
other side is a reversal."""
from __future__ import annotations

from strata.research import matching as M


def _o(est: float, lo: float, hi: float) -> dict:
    return {"notes": [], "ordinary": {"estimate": 0.154}, "nearest": {"matched": M.MIN_MATCHED + 10, "estimate": est, "ci95": [lo, hi], "unmatched": 0},
            "stratified": None, "regression": None, "controls": [{"label": "the gap"}], "balance": []}


def test_a_matched_estimate_of_the_other_sign_whose_interval_includes_zero_is_not_distinguishable():
    v = M._verdict(_o(-0.016, -0.084, 0.052), binary=True)
    assert v["verdict"] == "not_distinguishable" and "changes sign" not in v["sentence"]


def test_an_interval_wholly_on_the_other_side_is_a_reversal():
    v = M._verdict(_o(-0.10, -0.16, -0.04), binary=True)
    assert v["verdict"] == "reverses" and "changes sign after matching" in v["sentence"]


def test_an_interval_on_the_same_side_persists():
    assert M._verdict(_o(0.10, 0.04, 0.16), binary=True)["verdict"] == "persists"
