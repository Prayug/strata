"""V11: the comparison of the two calculations of a plan (strata.plan.agree).

A figure is given as the answer only when `compare` finds no difference, so what is tested is that it cannot be made to
miss one: every single field of a real result is changed in turn, and each change must be reported."""
from __future__ import annotations

import copy
import json

import pytest

from strata.plan import agree, recheck, study
from strata.plan import schema as S
from tests import v11_fixture as F

CMP = F.CMP
PLANS = {
    "frequency": F.NOON,
    "statistics": {**F.NOON, "measure": {"type": "statistics", "value": {"type": "change", "from": "open", "to": "close"}}},
    "count": {**F.NOON, "measure": {"type": "count"}},
    "rows": {**F.NOON, "measure": {"type": "rows", "columns": [{"label": "close", "value": "close"}], "limit": 5}},
    "split": {**F.NOON, "split_by": {"type": "weekday"}},
    "groups": {"kind": "study", "symbol": "SPY", "measure": F.NOON["measure"],
               "groups": [{"label": "down at noon", "where": F.NOON["where"]}, {"label": "every session", "where": []}]},
    "time": {"kind": "study", "symbol": "SPY", "measure": {"type": "time_distribution", "value": {"type": "time_of", "what": "low"}, "bucket_minutes": 60}},
    "path": {"kind": "study", "symbol": "SPY", "where": F.NOON["where"], "measure": {"type": "path", "from": "open", "to": "close", "step_minutes": 30}},
}


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    return F.build(tmp_path_factory.mktemp("agree"))


def _leaves(o, path=()):
    if isinstance(o, dict):
        for k, v in o.items():
            yield from _leaves(v, path + (k,))
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from _leaves(v, path + (i,))
    else:
        yield path, o


def _set(o, path, v):
    for k in path[:-1]:
        o = o[k]
    o[path[-1]] = v


def _changed(v):
    if isinstance(v, bool):
        return not v
    if isinstance(v, (int, float)):
        return v + 1
    if isinstance(v, str):
        return v + "x"
    return 0  # a null becomes a number


@pytest.mark.parametrize("name", list(PLANS))
def test_two_calculations_of_a_plan_agree_and_no_single_changed_field_is_missed(store, name):
    plan = S.Study.model_validate(PLANS[name])
    a, b = study.calculate(plan, store), recheck.calculate(plan, store)
    assert agree.compare(a, b) == {"agree": True, "differences": []}, name
    assert json.dumps(a, default=str, sort_keys=True) == json.dumps(b, default=str, sort_keys=True)
    missed = []
    leaves = list(_leaves(a))
    assert len(leaves) > 20
    for path, v in leaves:
        other = copy.deepcopy(b)
        _set(other, path, _changed(v))
        if agree.compare(a, other)["agree"]:
            missed.append(path)
    assert not missed, f"{len(missed)} of {len(leaves)} changed fields were not reported: {missed[:5]}"


def test_a_field_only_one_side_has_and_a_list_of_another_length_are_differences(store):
    plan = S.Study.model_validate(PLANS["frequency"])
    a = study.calculate(plan, store)
    b = copy.deepcopy(a)
    b["extra"] = 1
    assert not agree.compare(a, b)["agree"] and not agree.compare(b, a)["agree"]
    b = copy.deepcopy(a)
    b["selected"] = b["selected"][:-1]
    d = agree.compare(a, b)
    assert not d["agree"] and d["differences"][0]["what"] == "the two calculations pick different sessions"


def test_not_a_number_is_never_agreement():
    nan, inf = float("nan"), float("inf")
    assert not agree.same_number(nan, nan) and not agree.same_number(inf, inf) and not agree.same_number(nan, None) and not agree.same_number(1.0, nan)
    assert agree.same_number(None, None) and agree.same_number(1.0, 1.0 + 1e-12) and not agree.same_number(1.0, 1.0001) and not agree.same_number(None, 0)
    a = {"measure": {"type": "statistics", "n": 3, "mean": nan}, "sessions": {}, "selected": [], "not_evaluable": [], "conditions": []}
    assert not agree.compare(a, copy.deepcopy(a))["agree"]  # the same NaN on both sides: two mistakes, not a confirmation


def test_a_yes_or_no_is_not_a_number():
    assert agree.same_number(True, True) and not agree.same_number(True, 1) and not agree.same_number(0, False) and not agree.same_number(True, False)


def test_a_repeated_session_or_another_order_is_a_difference():
    out: list = []
    agree._dates("x", ["2024-01-02", "2024-01-03"], ["2024-01-02", "2024-01-03"], out)
    assert out == []
    agree._dates("x", ["2024-01-02", "2024-01-03"], ["2024-01-02", "2024-01-03", "2024-01-03"], out)
    agree._dates("y", ["2024-01-02", "2024-01-03"], ["2024-01-03", "2024-01-02"], out)
    assert [d["where"] for d in out] == ["x", "y"] and all("differently" in d["what"] for d in out)


def test_results_that_do_not_say_what_they_measured_are_never_confirmed_and_never_crash_the_comparison():
    base = {"sessions": {"in_period": 3}, "selected": ["2024-01-02"], "not_evaluable": [], "conditions": []}
    d = agree.compare({**base, "measure": {}}, {**base, "measure": {}})
    assert not d["agree"] and "no rule for comparing" in d["differences"][0]["what"]
    assert not agree.compare({**base, "measure": {}}, {**base, "measure": {"n": 1}})["agree"]
    assert not agree.compare({**base}, {**base})["agree"]


def test_a_note_about_sessions_left_out_gives_examples_and_no_cause_that_may_be_untrue(store):
    """A race against a level taken from the session before cannot be evaluated on the first stored session, and a path measured
    from the previous close is left out there: that session has its one-minute bars and its whole window, and the notes said "no
    one-minute bars for that session, or a time of day outside it" and "an early close, missing bars, or another window length".
    Each now says that something needed does not exist, with examples that include what was missing here."""
    from strata.plan import result as RS
    race = S.Study.model_validate({"kind": "study", "symbol": "SPY", "measure": {"type": "race", "from": "open", "to": "close",
        "a": {"type": "reaches", "level": {"type": "high", "day": -1}, "side": "at_or_above"},
        "b": {"type": "reaches", "level": {"type": "level", "base": "open", "percent": -50}, "side": "at_or_below"}}})
    out = RS.run_study(race, store)
    assert out["status"] == "confirmed" and out["sessions"]["with_minute_bars"] == out["sessions"]["in_period"] == F.N
    assert [x for x in out["notes"] if "could not be evaluated" in x] == [
        "1 session that met the conditions could not be evaluated and is not in the counts: something the race needs does not exist for it, for example "
        "one-minute bars for that session, a time of day outside it, or the value of a level (one taken from an earlier session that is not stored, or "
        "from a time of day that session did not have)."]
    path = S.Study.model_validate({"kind": "study", "symbol": "SPY", "measure": {"type": "path", "from": "open", "to": "close", "step_minutes": 30, "relative_to": "prev_close"}})
    out = RS.run_study(path, store)
    assert out["status"] == "confirmed" and [x for x in out["notes"] if "left out of the path" in x] == [
        "1 session that met the conditions is left out of the path: something it needs is missing for it, for example a whole window of one-minute "
        "bars of the common length (an early close, missing bars, or another window length), or a usable price to measure the path from."]
    # the number agrees in every such note
    plan = S.Study.model_validate(F.UP_DAY)
    base = {"sessions": {"in_period": 9, "first": "2024-09-03", "last": "2024-09-13", "with_minute_bars": 9}}
    many = RS.notes(race, {**base, "measure": {"type": "race", "n": 5, "not_evaluable": 3}})
    assert any("3 sessions that met the conditions could not be evaluated and are not in the counts: something the race needs does not exist for them, for example" in x for x in many)
    many = RS.notes(path, {**base, "measure": {"type": "path", "n": 5, "left_out": 2}})
    assert any("2 sessions that met the conditions are left out of the path: something it needs is missing for them, for example" in x for x in many)
    one = RS.notes(plan, {**base, "measure": {"type": "frequency", "n": 5, "unknown": ["2024-09-04"]}, "split_no_value": 1})
    assert "On 1 session that met the conditions the outcome could not be determined; it is in neither count." in one
    assert "1 session has no value to be grouped by and is in no group." in one
    two = RS.notes(plan, {**base, "measure": {"type": "frequency", "n": 5, "unknown": ["2024-09-04", "2024-09-05"]}, "split_no_value": 2})
    assert "On 2 sessions that met the conditions the outcome could not be determined; they are in neither count." in two
    assert "2 sessions have no value to be grouped by and are in no group." in two


def test_a_negated_zero_agrees_with_zero_and_is_never_shown_with_a_minus_sign(store):
    """One calculator negates a zero and gets -0.0, the other gets 0.0: one number, so they agree; but the result that is
    stored and shown must not say "-0.0", and a figure that rounds to zero is written without a sign."""
    from strata.plan import result as RS
    from strata.plan import validate as V
    a = {"measure": {"type": "statistics", "n": 2, "mean": -0.0, "max": -0.0, "values": [["2025-01-02", -0.0], ["2025-01-03", 1.5]]}, "selected": ["2025-01-02", "2025-01-03"]}
    b = json.loads(json.dumps(a).replace("-0.0", "0.0"))
    assert agree.compare(a, b)["agree"] and json.dumps(a) != json.dumps(b)
    assert json.dumps(RS.no_negative_zero(a)) == json.dumps(b) and "-0.0" not in json.dumps(RS.no_negative_zero(a))
    assert RS.no_negative_zero({"k": (-0.0, True, None, 0, "x", -1.5)}) == {"k": (0.0, True, None, 0, "x", -1.5)}
    # the same on a real plan: the largest "minus the rise from the open to the high" is a negated zero on a session that opened at its high
    plan = S.Study.model_validate({"kind": "study", "symbol": "SPY", "measure": {"type": "statistics", "value": {"type": "math", "op": "negate", "of": [
        {"type": "math", "op": "subtract", "of": ["close", "close"]}]}}})
    out = RS.run_study(plan, store)
    assert out["status"] == "confirmed" and "-0.0" not in json.dumps(out, default=str)
    assert [RS.fmt(-0.001, V.PERCENT), RS.fmt(-0.001, V.PERCENT, True), RS.fmt(-0.0, V.POINTS, True), RS.pct(-0.01), RS.fmt(-0.004, V.PRICE)] == \
        ["0.00%", "0.00%", "0.00 points", "0.0%", "$0.00"]
    assert [RS.fmt(-0.25, V.PERCENT, True), RS.fmt(0.25, V.PERCENT, True), RS.fmt(-5, V.PRICE), RS.fmt(1234.5, V.PRICE)] == ["-0.25%", "+0.25%", "-$5.00", "$1,234.50"]
