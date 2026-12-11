"""V13 fix 7 (users r2, A1; contract C-1): a percent change the plan scales by a constant is not a percent.

A plan that multiplies a percent change by 100 (to say basis points, or dollars on $10,000) was shown with "%" everywhere: "+14.79%"
for the average of dollars per $10,000, "-0.40%" for basis points. The unit is now worked out from the plan where it is read:
value_kind "number" with a `unit_label` ("bp" when the plan calls it basis points, "$ per $10,000" when it names that sum, or the
plan's own `unit`), and every server sentence of such a measure prints that label, never "%". Stored records are not rewritten:
`result.read_units` says their sentences again from the stored figures when they are read.

The records and figures below are SYNTHETIC (made up for the test); they are not market data."""
from __future__ import annotations

import copy

import pytest
from pydantic import ValidationError

from strata.plan import insight as I, result as RS, schema as S, validate as V

CHANGE = {"type": "change", "from": {"type": "open", "day": 0}, "to": {"type": "close", "day": 0}, "unit": "percent"}
PREV = {"type": "change", "from": {"type": "close", "day": -1}, "to": {"type": "open", "day": 0}, "unit": "percent"}


def _times(v: dict, c: float) -> dict:
    return {"type": "math", "op": "multiply", "of": [v, {"type": "number", "value": c}]}


def _value(d: dict) -> S.Node:
    return S.Study.model_validate({"symbol": "SPY", "measure": {"type": "statistics", "value": d}}).measure.value


def _plan(value: dict, assumptions=(), unit: str | None = None, more=()) -> S.Study:
    m = {"type": "statistics", "value": value, **({"unit": unit} if unit is not None else {})}
    return S.Study.model_validate({"symbol": "SPY", "measure": m, "assumptions": list(assumptions),
                                   "more_measures": [{"type": "statistics", "value": v} for v in more]})


# a synthetic calculation result of one statistics measure (what study.calculate returns under "measure")
FIG = {"type": "statistics", "n": 992, "mean": -0.4, "median": 0.17, "std": 30.0, "min": -135.23, "max": 192.49,
       "percentiles": {"10": -30.0, "25": -10.0, "75": 10.0, "90": 30.0}, "share_positive": 0.501, "share_negative": 0.499,
       "share_zero": 0.0, "no_value": 0, "values": [["2019-01-02", 1.0], ["2019-01-03", -2.0]], "baseline": None}


def test_a_bare_percent_change_is_a_percent_and_a_scaled_one_is_a_number():
    assert V.shown_kind(_value(CHANGE)) == V.PERCENT
    assert V.shown_kind(_value({"type": "math", "op": "abs", "of": [CHANGE]})) == V.PERCENT
    assert V.percent_scale(_value(_times(CHANGE, 100))) == 100.0
    assert V.shown_kind(_value(_times(CHANGE, 100))) == V.NUMBER
    assert V.percent_scale(_value({"type": "math", "op": "divide", "of": [CHANGE, {"type": "number", "value": 2}]})) == 0.5
    # the checks of a plan still see a percent (a scaled change may be compared with a scaled threshold as before)
    assert V.kind(_value(_times(CHANGE, 100))) == V.PERCENT


def test_a_sign_times_a_percent_change_times_100_minus_a_cost_is_on_the_scale_of_100():
    sign = {"type": "math", "op": "divide", "of": [PREV, {"type": "math", "op": "abs", "of": [PREV]}]}
    ruled = {"type": "math", "op": "multiply", "of": [CHANGE, sign, {"type": "number", "value": 100}]}
    net = {"type": "math", "op": "subtract", "of": [ruled, {"type": "number", "value": 1}]}
    assert V.percent_scale(_value(ruled)) == 100.0
    assert V.percent_scale(_value(net)) == 100.0
    assert V.shown_kind(_value(net)) == V.NUMBER


def test_the_unit_label_is_bp_when_the_plan_says_basis_points_and_the_bare_number_otherwise():
    bp = _plan(_times(CHANGE, 100), ["the return in basis points: the percent change times 100"])
    assert RS.measure_unit(bp.measure, bp) == (V.NUMBER, "bp")
    assert RS.measure_unit(bp.measure, RS.plan_json(bp)) == (V.NUMBER, "bp")  # the stored JSON reads the same
    bare = _plan(_times(CHANGE, 100), ["times 100 to make it bigger"])
    assert RS.measure_unit(bare.measure, bare) == (V.NUMBER, None)
    dollars = _plan(_times(CHANGE, 100), ["buy $10,000 of shares at the open: dollars made = percent change x 100"])
    assert RS.measure_unit(dollars.measure, dollars) == (V.NUMBER, "$ per $10,000")
    declared = _plan(_times(CHANGE, 100), ["basis points"], unit="pts x100")
    assert RS.measure_unit(declared.measure, declared) == (V.NUMBER, "pts x100")
    plain = _plan(CHANGE, ["basis points"])
    assert RS.measure_unit(plain.measure, plain) == (V.PERCENT, None)


def test_the_plan_field_unit_is_short_and_never_a_percent():
    assert _plan(_times(CHANGE, 100), unit="  bp ").measure.unit == "bp"
    for bad in ("", "   ", "x" * 17, "%", "percent points", "b\x07p"):
        with pytest.raises(ValidationError):
            _plan(_times(CHANGE, 100), unit=bad)
    # a plan without the field keeps its identity (the stored results' ids do not change)
    assert "unit" not in RS.plan_json(_plan(_times(CHANGE, 100)))["measure"]


def test_the_sentence_of_a_scaled_measure_prints_its_unit_and_never_a_percent_sign_for_its_values():
    plan = _plan(_times(CHANGE, 100), ["the values are basis points"])
    text = RS.headline(plan, {"measure": FIG, "selected": ["2019-01-02"]})
    assert "-0.40 bp" in text and "+0.17 bp" in text and "-135.23 bp" in text and "+192.49 bp" in text
    assert "-0.40%" not in text and "192.49%" not in text
    assert "above zero on 50.1% of them" in text  # a share is a percent, and stays one
    # a bare percent change is still written with "%"
    assert "-0.40%" in RS.headline(_plan(CHANGE), {"measure": FIG, "selected": ["2019-01-02"]})


def _stored(plan: S.Study, old_headline: str) -> dict:
    """A synthetic record as an engine before this fix stored it: its headline written with "%"."""
    more = [{"measure": "", "status": "confirmed", "headline": "SPY. Across 992 sessions, the cost averages -1.40% (median -0.83%).",
             "figures": {"measure": dict(FIG, mean=-1.4)}, "_raw": {"first": {"measure": dict(FIG, mean=-1.4), "selected": ["2019-01-02"]}}}
            ] if plan.more_measures else []
    head = old_headline + (" Across 992 sessions, the cost averages -1.40% (median -0.83%)." if more else "")
    return {"result_id": "synthetic0001", "kind": "study", "status": "confirmed", "symbol": "SPY", "plan": RS.plan_json(plan),
            "assumptions": list(plan.assumptions), "headline": head, "figures": {"measure": FIG}, "more": more,
            "_raw": {"first": {"measure": FIG, "selected": ["2019-01-02"]}}}


def test_a_stored_record_is_read_in_its_unit_without_being_rewritten():
    plan = _plan(_times(CHANGE, 100), ["the rule's return in basis points"], more=[_times(CHANGE, 100)])
    rec = _stored(plan, "SPY. Across 992 sessions, x averages -0.40% (median +0.17%; from -135.23% to +192.49%); it is above zero on 50.1% of them.")
    before = copy.deepcopy(rec)
    read = RS.read_units(rec)
    assert rec == before  # the stored record (and so the file it came from) is untouched
    assert "%" not in read["headline"].replace("50.1%", "")
    assert "-0.40 bp" in read["headline"] and "-1.40 bp" in read["headline"]
    assert "-1.40 bp" in read["more"][0]["headline"] and "%" not in read["more"][0]["headline"].replace("50.1%", "")
    assert read["figures"] == rec["figures"]  # no figure changes
    ms = I.study_measures(read)
    assert [(m["value_kind"], m["unit_label"]) for m in ms] == [(V.NUMBER, "bp"), (V.NUMBER, "bp")]
    assert "bp" in ms[0]["headline"] and "-0.40%" not in ms[0]["headline"]


def test_a_record_with_no_scaled_measure_is_read_as_it_was_stored():
    plan = _plan(CHANGE)
    rec = _stored(plan, "SPY. as stored, whatever it says.")
    assert RS.read_units(rec) is rec
    assert RS.read_units({"kind": "backtest", "status": "confirmed"}) == {"kind": "backtest", "status": "confirmed"}
    withheld = dict(_stored(_plan(_times(CHANGE, 100), ["bp"]), "SPY. withheld."), status="withheld")
    assert RS.read_units(withheld) is withheld
    assert I.study_measures(rec)[0]["value_kind"] == V.PERCENT and I.study_measures(rec)[0]["unit_label"] is None
