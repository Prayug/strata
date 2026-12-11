"""V13 fix 7 (users r2, B5): the sessions a study's conditions left out are named with the reason each was left out.

`get_rows which=not_evaluable` listed the dates only (or nothing a reader could use); a user asked which dates were dropped and
why. result.not_evaluable_why says, from the observations the two calculations gave for each such session, which condition
could not be checked and which value it has none of. The rows below are SYNTHETIC (made up for the test), not market data."""
from __future__ import annotations

from strata.plan import result as RS, schema as S

AT10 = {"type": "price", "at": "10:00"}
GAP = {"type": "change", "from": {"type": "close", "day": -1}, "to": AT10, "unit": "percent"}
DAY = {"type": "change", "from": {"type": "open", "day": 0}, "to": {"type": "close", "day": 0}, "unit": "percent"}


def _plan() -> S.Study:
    return S.Study.model_validate({"symbol": "SPY", "measure": {"type": "statistics", "value": DAY},
                                   "where": [{"type": "compare", "left": GAP, "op": "<=", "right": {"type": "number", "value": -1}},
                                             {"type": "compare", "left": {"type": "open", "day": 0}, "op": ">", "right": {"type": "close", "day": -1}}]})


def test_each_left_out_session_names_the_condition_it_could_not_check_and_the_value_it_lacks():
    plan = _plan()
    ev = RS.evidence_plan(plan, every_session=True)
    labels = [c.label for c in ev.measure.columns]
    gap = labels.index(next(lb for lb in labels if "previous close to the price" in lb))
    row = [1.0] * len(labels)
    row[gap] = None  # synthetic: no trade at 10:00 on this session
    why = RS.not_evaluable_why(plan, ev, {"2019-08-12": row}, ["2019-08-12"])
    assert list(why) == ["2019-08-12"]
    assert why["2019-08-12"].startswith("condition 1 (")
    assert "has no value for the percent change from the previous close to the price at 10:00" in why["2019-08-12"]
    assert "condition 2" not in why["2019-08-12"]  # the condition that could be checked is not blamed


def test_a_session_whose_missing_value_is_not_listed_still_gets_a_reason_and_never_an_empty_one():
    plan = _plan()
    ev = RS.evidence_plan(plan, every_session=True)
    full = [1.0] * len(ev.measure.columns)
    why = RS.not_evaluable_why(plan, ev, {"2020-01-02": full}, ["2020-01-02", "2020-01-03"])
    assert "does not have" in why["2020-01-02"]
    assert why["2020-01-03"].startswith("condition 1 (") and "condition 2 (" in why["2020-01-03"]  # no observations at all
