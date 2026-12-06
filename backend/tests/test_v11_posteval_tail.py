"""V11, after the evaluation: the older lab's answer to "how much is explained by volatility?" read in both directions.

Two sentences of strata.research.reasoning.volatility_explained were wrong when qualifying sessions fall in high volatility
LESS often than the other sessions do. It said they were "spread over volatility levels much like other sessions" (on the stored
history: at 28% against 100%), and, when the difference inside the bands has the opposite sign from the overall one, it gave a
share of the raw difference above 100% ("About 1181% of the raw difference is therefore explained ...").

A review of that correction found two more things, corrected here as well: a difference inside the bands of exactly zero came
out of the arithmetic as -1.1e-17 and was then read as one of the opposite sign, and the sentence that most of the raw difference
is explained by when the sessions occur named "(volatile periods)" also when the qualifying sessions fall in calm ones.

A second review found that the correction of the first of those two had taken every difference inside the bands that shows as
0.0 pts for none when the share was worked out, so that a small raw difference came out as explained in full.
"""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

from strata.research import reasoning as RS


class _Features:
    def __init__(self, dates, vix):
        self.dates, self._v = dates, np.array(vix, float)

    def col(self, name, kind):
        return self._v


def _study(groups):
    """groups: (qualifying?, volatility index, sessions, hits). Dates are dealt out in turn so that no group sits in one period."""
    days, d = [], date(2015, 1, 5)
    while len(days) < sum(g[2] for g in groups):
        if d.weekday() < 5:
            days.append(d.isoformat())
        d += timedelta(days=1)
    left = [[q, v, n, k, 0] for q, v, n, k in groups]
    rows = []
    while any(g[2] > g[4] for g in left):
        for g in left:
            if g[4] < g[2]:
                rows.append((g[0], g[1], g[4] < g[3]))  # the first k sessions of a group are hits
                g[4] += 1
    assert len(rows) == len(days)
    ses = [{"date": dt, "outcome": "target" if hit else "neither", "end_return_pct": 0.1, "vix_prev": float(v)} for dt, (q, v, hit) in zip(days, rows) if q]
    res = {"kind": "study", "symbol": "SPY", "sessions": ses, "sessions_truncated": False,
           "baseline_sessions": {"dates": days, "outcomes": "".join("t" if hit else "n" for _, _, hit in rows), "end_returns": [0.1] * len(days)},
           "stats": {"qualifying_sessions": len(ses)}, "config": {"entry_time": "open"}}
    return res, _Features(days, [v for _, v, _ in rows])


def _answer(monkeypatch, groups):
    from strata.research import features as FE
    res, feats = _study(groups)
    monkeypatch.setattr(FE, "get_features", lambda store, sym: feats)
    out = RS.volatility_explained(res, None, object())
    assert out.get("answerable", True), out
    return out


# in calm sessions the outcome is frequent, in volatile ones rare; inside each band the qualifying sessions do 10 points WORSE
# than the others, and overall they do 38 points better, only because nine in ten of them are calm sessions
OPPOSITE = [(True, 12, 90, 72), (False, 12, 20, 18), (True, 25, 10, 2), (False, 25, 180, 54)]


def test_fewer_qualifying_sessions_in_high_volatility_is_not_called_much_like_the_others(monkeypatch):
    a = _answer(monkeypatch, OPPOSITE)["answer"]
    assert "far less often than other sessions do (10% of them have the volatility index at 20 or more, against 90% of other sessions)" in a
    assert "much like other sessions" not in a and "far more often" not in a


def test_a_difference_of_the_opposite_sign_inside_the_bands_is_not_given_as_a_share_above_100_percent(monkeypatch):
    out = _answer(monkeypatch, OPPOSITE)
    a = out["answer"]
    assert "Overall the outcome is +38.0 pts more frequent on qualifying sessions" in a, a
    assert "the difference averages -10.0 pts" in a, a
    assert "Inside the volatility bands the difference has the opposite sign from the overall one: the overall difference does not hold when sessions at similar levels of volatility are compared." in a
    assert "% of the raw difference" not in a  # before: "About 126% of the raw difference is therefore explained by WHEN ..."
    assert [(r["band"], r["qualifying"], r["other_sessions"], round(r["difference"], 6)) for r in out["tables"][0]["rows"]] == [("below 15", 90, 20, -0.1), ("20 to 30", 10, 180, -0.1)]


def test_the_other_two_readings_are_unchanged(monkeypatch):
    # more qualifying sessions in high volatility, and most of the difference inside the bands gone: both sentences as before
    more = _answer(monkeypatch, [(True, 12, 10, 2), (False, 12, 180, 36), (True, 25, 90, 72), (False, 25, 20, 15)])["answer"]
    assert "far more often than other sessions do (90% of them have the volatility index at 20 or more, against 10% of other sessions)" in more
    assert "About 91% of the raw difference is therefore explained by WHEN these sessions occur (volatile periods), not by the condition itself." in more, more
    # spread alike, and the difference the same inside the bands: neither sentence
    same = _answer(monkeypatch, [(True, 12, 50, 30), (False, 12, 100, 40), (True, 25, 50, 30), (False, 25, 100, 40)])["answer"]
    assert "much like other sessions (50% versus 50% with the index at 20 or more)" in same
    assert "Volatility explains little of it: the difference is about the same within bands." in same
    assert "raw difference" not in same and "opposite sign" not in same


def test_the_fact_behind_the_answer_is_not_a_share_above_100_percent(monkeypatch):
    facts = {f["label"]: f["value"] for f in _answer(monkeypatch, OPPOSITE)["facts"]}
    assert facts == {"Raw difference": "+38.0 pts", "Within volatility bands": "-10.0 pts", "Explained by volatility": RS.MORE_THAN_ALL}  # before: "126%"


def test_the_challenge_counts_a_reversal_inside_the_bands_as_the_whole_difference(monkeypatch):
    # the challenge grades its regime finding from the answer's fact; "more than 100%" must read as all of the difference
    from strata.research import challenge as CH
    from strata.research import study as SY
    from tests.test_v11_posteval_capped_study import _study as older_study
    monkeypatch.setattr(SY, "run_study", lambda cfg, store, max_sessions_out=5: {"sessions": [], "stats": {"qualifying_sessions": 0, "probability": None, "lift": None}})
    whole = older_study(600, 200, 4000, 1300, amb=90)
    whole["config"].update(symbol="SPY", condition={"kind": "group", "op": "and", "children": []})
    whole["stats"].update(symbol="SPY", excluded_sessions=0, evaluated_sessions=4000, resolution_mix={}, probability_bounds=[0.3, 0.4], lift=0.05, avg_end_return_pct=0.1)
    whole["symbol"] = "SPY"

    def regime(fact):
        canned = {"answerable": True, "answer": "canned.", "facts": [{"label": "Explained by volatility", "value": fact}], "tables": []}
        monkeypatch.setattr(RS, "volatility_explained", lambda res, trades, store=None: canned)
        f = next(f for f in CH.challenge_study({"id": "x"}, whole, None)["findings"] if f["topic"] == "regime")
        return f["severity"], f["title"]

    assert regime(RS.MORE_THAN_ALL) == ("high", "Depends on the volatility regime")
    assert [regime(v)[0] for v in ("75%", "40%", "10%", "-80%", "n/a")] == ["high", "medium", "low", "low", "low"]
    # a fact that cannot be read as a share is no share: the finding is graded as when there is none
    assert [regime(v)[0] for v in ("garbage", "", "%")] == ["low", "low", "low"]


def test_a_difference_inside_the_bands_of_exactly_zero_is_not_read_as_one_of_the_opposite_sign(monkeypatch):
    # 10 points worse in one band and 10 points better in the other, ten qualifying sessions in each: the weighted mean is zero
    # and comes out of the arithmetic as -1.1e-17. That is no difference inside the bands, not one of the opposite sign
    out = _answer(monkeypatch, [(True, 12, 10, 1), (False, 12, 30, 6), (True, 25, 10, 5), (False, 25, 10, 4)])
    a = out["answer"]
    assert "Overall the outcome is +5.0 pts more frequent on qualifying sessions" in a, a
    assert "the difference averages +0.0 pts" in a, a
    assert "About 100% of the raw difference is therefore explained by WHEN these sessions occur (volatile periods), not by the condition itself." in a, a
    assert "opposite sign" not in a
    assert {f["label"]: f["value"] for f in out["facts"]} == {"Raw difference": "+5.0 pts", "Within volatility bands": "+0.0 pts", "Explained by volatility": "100%"}


def test_a_small_difference_inside_the_bands_is_not_taken_for_none_when_the_share_is_worked_out(monkeypatch):
    # one band holds every session, so volatility can explain nothing: the difference inside the band IS the raw difference
    # (+0.04 pts). For a time the share was worked out from the figure as it shows (0.0 pts), which made it 100%
    out = _answer(monkeypatch, [(True, 12, 2500, 1251), (False, 12, 2500, 1250)])
    assert "Volatility explains little of it: the difference is about the same within bands." in out["answer"], out["answer"]
    assert "raw difference" not in out["answer"]
    assert {f["label"]: f["value"] for f in out["facts"]} == {"Raw difference": "+0.0 pts", "Within volatility bands": "+0.0 pts", "Explained by volatility": "0%"}


def test_a_difference_of_the_opposite_sign_too_small_to_show_is_not_said_to_have_one(monkeypatch):
    # inside the calm band the qualifying sessions do 0.02 pts worse, which shows as 0.0 pts and is no rounding of zero: all of
    # the raw difference is explained, and no more than all of it
    out = _answer(monkeypatch, [(True, 12, 9000, 7198), (False, 12, 1000, 800), (True, 25, 1000, 300), (False, 25, 9000, 2700)])
    a = out["answer"]
    assert "Overall the outcome is +40.0 pts more frequent on qualifying sessions" in a and "the difference averages +0.0 pts" in a, a
    assert "About 100% of the raw difference is therefore explained by WHEN these sessions occur (calm periods), not by the condition itself." in a, a
    assert "opposite sign" not in a
    assert {f["label"]: f["value"] for f in out["facts"]} == {"Raw difference": "+40.0 pts", "Within volatility bands": "+0.0 pts", "Explained by volatility": "100%"}


def test_a_raw_difference_of_exactly_zero_has_no_share_and_raises_nothing(monkeypatch):
    # the outcome is as frequent on qualifying sessions as on the others: there is no raw difference to take a share of
    out = _answer(monkeypatch, [(True, 12, 100, 50), (False, 12, 100, 50)])
    assert {f["label"]: f["value"] for f in out["facts"]} == {"Raw difference": "+0.0 pts", "Within volatility bands": "+0.0 pts", "Explained by volatility": "n/a"}
    a = out["answer"]
    assert "Overall the outcome is +0.0 pts more frequent on qualifying sessions" in a and "the difference averages +0.0 pts" in a, a
    assert not any(x in a for x in ("raw difference", "opposite sign", "explains little", "larger within bands")), a


def test_the_periods_named_are_the_ones_the_qualifying_sessions_fall_in(monkeypatch):
    # most of the raw difference is explained by WHEN the sessions occur, and the qualifying sessions are far LESS often in high
    # volatility: those are calm periods ("(volatile periods)" was said whichever way the two shares differed)
    calm = _answer(monkeypatch, [(True, 12, 90, 74), (False, 12, 20, 16), (True, 25, 10, 3), (False, 25, 180, 54)])["answer"]
    assert "far less often than other sessions do (10% of them have the volatility index at 20 or more, against 90% of other sessions)" in calm
    assert "Overall the outcome is +42.0 pts more frequent on qualifying sessions" in calm and "the difference averages +2.0 pts" in calm, calm
    assert "About 95% of the raw difference is therefore explained by WHEN these sessions occur (calm periods), not by the condition itself." in calm, calm
    assert "volatile periods" not in calm
    # no session of either group has the index at 20 or more, and the two groups are still spread differently below it: no kind
    # of period is named
    alike = _answer(monkeypatch, [(True, 12, 90, 72), (False, 12, 20, 16), (True, 17, 10, 3), (False, 17, 180, 54)])["answer"]
    assert "much like other sessions (0% versus 0% with the index at 20 or more)" in alike
    assert "Overall the outcome is +40.0 pts more frequent on qualifying sessions" in alike and "the difference averages +0.0 pts" in alike, alike
    assert "About 100% of the raw difference is therefore explained by WHEN these sessions occur, not by the condition itself." in alike, alike
    assert "periods)" not in alike
