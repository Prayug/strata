"""V13 fix 8 (backend integration of users r2, contract C-1): the Library list and list_research read the HEAD file of a stored
result, not the record, so a study stored with "%" on a scaled percent change still said "+14.79%" on its Library card and in the
assistant's list while its own page said "+14.79 $ per $10,000" (seen on the users' sandbox, result 1d81bf227a57). A head is now
read in the measure's unit, as the record is (result.head_units).

The records and figures below are SYNTHETIC (made up for the test); they are not market data."""
from __future__ import annotations

import json

from strata.plan import library as L, result as RS, schema as S, toolkit as T

CHANGE = {"type": "change", "from": {"type": "open", "day": 0}, "to": {"type": "close", "day": 0}, "unit": "percent"}
SCALED = {"type": "math", "op": "multiply", "of": [CHANGE, {"type": "number", "value": 100}]}
FIG = {"type": "statistics", "n": 992, "mean": -0.4, "median": 0.17, "std": 30.0, "min": -135.23, "max": 192.49,
       "percentiles": {"10": -30.0, "25": -10.0, "75": 10.0, "90": 30.0}, "share_positive": 0.501, "share_negative": 0.499,
       "share_zero": 0.0, "no_value": 0, "values": [["2019-01-02", 1.0], ["2019-01-03", -2.0]], "baseline": None}
OLD = "SPY. Across 992 sessions, x averages -0.40% (median +0.17%; from -135.23% to +192.49%); it is above zero on 50.1% of them."


def _write(root, rid: str, value: dict, headline: str = OLD) -> None:
    plan = S.Study.model_validate({"symbol": "SPY", "measure": {"type": "statistics", "value": value},
                                   "assumptions": ["the rule's return in basis points"]})
    rec = {"result_id": rid, "kind": "study", "status": "confirmed", "symbol": "SPY", "plan": RS.plan_json(plan), "headline": headline,
           "assumptions": list(plan.assumptions), "figures": {"measure": FIG}, "more": [],
           "_raw": {"first": {"measure": FIG, "selected": ["2019-01-02"]}}, "created": "2026-12-11T00:00:00+00:00"}
    head = {k: rec[k] for k in ("result_id", "kind", "status", "symbol", "headline", "created")} | {"question": "q", "reading": "r"}
    (root / f"{rid}.json").write_text(json.dumps(rec))
    (root / f"{rid}.head.json").write_text(json.dumps(head))


def test_a_stored_head_of_a_scaled_measure_is_read_in_its_unit_and_the_file_is_not_rewritten(tmp_path):
    _write(tmp_path, "aaaaaaaaaaa1", SCALED)
    before = (tmp_path / "aaaaaaaaaaa1.head.json").read_text()
    h = RS.head_units(json.loads(before), tmp_path / "aaaaaaaaaaa1.json")
    assert "-0.40 bp" in h["headline"] and "%" not in h["headline"].replace("50.1%", "")
    assert (tmp_path / "aaaaaaaaaaa1.head.json").read_text() == before


def test_a_head_of_a_plain_percent_change_keeps_its_percent(tmp_path):
    _write(tmp_path, "aaaaaaaaaaa2", CHANGE)
    h = json.loads((tmp_path / "aaaaaaaaaaa2.head.json").read_text())
    assert RS.head_units(h, tmp_path / "aaaaaaaaaaa2.json") is h


def test_the_library_list_and_the_assistants_list_say_the_unit_of_an_older_scaled_study(tmp_path, monkeypatch):
    _write(tmp_path, "aaaaaaaaaaa3", SCALED)
    monkeypatch.setattr(L, "results_dir", lambda: tmp_path)
    L._heads.clear()
    got = [h for h in L.heads() if h["result_id"] == "aaaaaaaaaaa3"][0]
    assert "-0.40 bp" in got["headline"] and "-0.40%" not in got["headline"]
    T._HEADS.clear()
    store = T.ResultStore(tmp_path)
    got = [h for h in store.heads(None) if h["result_id"] == "aaaaaaaaaaa3"][0]
    assert "-0.40 bp" in got["headline"] and "-0.40%" not in got["headline"]
