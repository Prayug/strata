"""V11: the plan schema's own rules that no other test file pins."""
from __future__ import annotations

from datetime import date

import pydantic
import pytest

from strata.plan import schema as S


def test_an_expiration_can_be_one_exact_date():
    # the field is named `date`; inside the class that name used to hide the type, and only null was accepted
    e = S.Expiration.model_validate({"date": "2025-01-17"})
    assert e.date == date(2025, 1, 17) and e.picked() == "exact"
    assert pydantic.TypeAdapter(S.Expiration).json_schema()["properties"]["date"]["anyOf"][0] == {"format": "date", "type": "string"}
    with pytest.raises(pydantic.ValidationError):
        S.Expiration.model_validate({"date": "next friday"})


def test_an_expiration_is_exactly_one_thing():
    assert S.Expiration.model_validate(30).days == 30 and S.Expiration.model_validate(30).picked() == "nearest"
    assert S.Expiration.model_validate({"days": 0}).picked() == "exact" and S.Expiration.model_validate({"days": 7}).picked() == "exact"
    assert S.Expiration.model_validate({"weekday": "Friday", "weeks_ahead": 1}).weekday == "fri"
    for bad in ({}, {"days": 1, "sessions": 1}, {"date": "2025-01-17", "days": 3}, {"days": 2, "weeks_ahead": 1}):
        with pytest.raises(pydantic.ValidationError):
            S.Expiration.model_validate(bad)


def _study(**extra) -> dict:
    return {"kind": "study", "symbol": "SPY", "measure": {"type": "count"}, **extra}


THU = {"label": "thursdays", "where": [{"type": "weekday", "days": ["thu"]}]}
FRI = {"label": "fridays", "where": [{"type": "weekday", "days": ["fri"]}]}


def test_a_comparison_is_two_or_more_groups_kept_apart():
    # "compare Thursdays with Fridays" is two groups side by side; the schema has no way to hold a comparison of one group,
    # and a study cannot be both split by a unit and compared between named groups
    two = S.Study.model_validate(_study(groups=[THU, FRI]))
    assert [g.label for g in two.groups] == ["thursdays", "fridays"]
    with pytest.raises(pydantic.ValidationError, match="a comparison needs at least two groups"):
        S.Study.model_validate(_study(groups=[THU]))
    with pytest.raises(pydantic.ValidationError, match="not both"):
        S.Study.model_validate(_study(groups=[THU, FRI], split_by={"type": "weekday"}))
    with pytest.raises(pydantic.ValidationError, match="its own label"):
        S.Study.model_validate(_study(groups=[THU, {**FRI, "label": " Thursdays "}]))
    with pytest.raises(pydantic.ValidationError, match="every group is measured the same way"):
        S.Study.model_validate(_study(measure=[{"type": "count"}, {"type": "count"}], groups=[{**THU, "measure": {"type": "count"}}, FRI]))
