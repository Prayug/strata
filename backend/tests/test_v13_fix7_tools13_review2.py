"""V13 fix7, second adversarial review (review2), the tools13 findings: R2-6 (the assistant saw the figures of a holdout the user
had spent), R2-8 (the Account page address rounded the size), R2-9 (futures store_record returned a stored record of any status).
Every finding, bar and trade here is SYNTHETIC (built in the test), not market data or a real result."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from strata.account import tools as AT
from strata.futures import tools as FT
from strata.lab import tools as LT
from strata.plan import toolkit as T

# reuse the futures plan tests' SYNTHETIC bars and plan (one place for them)
from tests.test_v13_futures_plan_tools import BT, store  # noqa: F401  (store is a fixture)


# ----------------------------------------------------------------------------- R2-6
SPENT = {"id": "F-synthetic-spent", "hypothesis": "synthetic hypothesis", "classification": "Rejected", "family": "fam", "team": "t",
         "configurations_tested_family": 3, "configurations_tested_program": 3,
         "classification_reasons": ["holdout has the opposite sign"],
         "development": {"id": "e1", "metrics": {"trades": 100, "mean_bp": 4.0}}, "validation": {"id": "e2", "metrics": {"trades": 50, "mean_bp": 3.0}},
         "holdout": {"id": "e3", "metrics": {"trades": 40, "mean_bp": -7.25, "win_rate": 0.41}},
         "holdout_status": "evaluated once on 2026-12-01 (evaluation e3); it is not evaluated again",
         "reviewer_assessment": "Automatic check by the lab from the recorded figures (not an independent human review). Class Rejected: holdout has the opposite "
                                "sign. Validation: 3.0 bp per trade. Holdout (evaluated once): -7.25 bp, interval [-12.5, -2.0]."}


@pytest.fixture()
def kit_with_spent_holdout(tmp_path):
    kit = T.Toolkit(store=None, results=tmp_path / "plan_results")
    lab = LT.lab_for(kit)
    root = lab.registry.path
    (root / "findings").mkdir(parents=True, exist_ok=True)
    (root / "findings" / f"{SPENT['id']}.json").write_text(json.dumps(SPENT))
    return kit, lab


def test_the_assistant_gets_no_figure_of_a_holdout_the_user_spent(kit_with_spent_holdout):
    kit, _ = kit_with_spent_holdout
    one = kit.call("lab", {"action": "finding", "id": SPENT["id"]})
    assert "error" not in one
    assert one["holdout"] == "evaluated once; its figures are shown to the user only, never to the assistant"
    assert one["holdout_status"].startswith("evaluated once")
    text = json.dumps(one)
    assert "-7.25" not in text and "-12.5" not in text and "0.41" not in text
    assert "Holdout: evaluated once (its figures are shown to the user only" in one["reviewer_assessment"]
    assert one["class"] == "Rejected"  # the protocol's verdict stays
    rows = kit.call("lab", {"action": "findings"})["findings"]
    row = next(r for r in rows if r["id"] == SPENT["id"])
    assert "holdout_mean_bp" not in row and row["holdout"] == "evaluated" and "-7.25" not in json.dumps(rows)


def test_the_discover_page_still_shows_the_user_the_holdout_figures(kit_with_spent_holdout):
    from strata.api.lab_api import listing
    _, lab = kit_with_spent_holdout
    row = next(r for r in listing(lab, None, None, 50)["findings"] if r["id"] == SPENT["id"])
    assert row["holdout_mean_bp"] == -7.25


def test_a_holdout_trade_count_in_a_class_reason_is_not_given_to_the_assistant(kit_with_spent_holdout):
    kit, lab = kit_with_spent_holdout
    d = {**SPENT, "id": "F-synthetic-few", "classification": "Promising but unvalidated",
         "classification_reasons": ["12 trades in the holdout (fewer than 30): too few to confirm or refute validation"]}
    (lab.registry.path / "findings" / f"{d['id']}.json").write_text(json.dumps(d))
    one = kit.call("lab", {"action": "finding", "id": d["id"]})
    assert one["reasons"] == ["too few trades in the holdout: too few to confirm or refute validation"]


# ----------------------------------------------------------------------------- R2-8
@pytest.mark.parametrize("size, written", [(1.2345678, "1.2345678"), (0.3333333, "0.3333333"), (2.5e6, "2500000"), (1.0, "1"), (1e-5, "0.00001"),
                                           (1 / 3, "0.3333333333333333")])
def test_the_account_address_carries_the_size_exactly_as_computed(size, written):
    page = AT.account_page("0123456789ab", {"max_loss": 1000}, size)
    got = page.split("&size=")[1]
    assert got == written and float(got) == size and "e" not in got.lower()


# ----------------------------------------------------------------------------- R2-9
def test_a_withheld_stored_futures_record_is_never_returned_for_a_new_calculation(store, tmp_path, monkeypatch):  # noqa: F811
    from strata.futures import engine_ref
    results = tmp_path / "plan_results"
    real = engine_ref.simulate

    def boom(*a, **k):
        raise RuntimeError("synthetic failure")
    monkeypatch.setattr(engine_ref, "simulate", boom)
    first = FT.run(BT, store, results)["record"]
    assert first["status"] == "withheld"
    monkeypatch.setattr(engine_ref, "simulate", real)
    second = FT.run(BT, store, results)["record"]
    # the withheld record is kept as it was and the new calculation is stored beside it under the plan's next id
    assert second["status"] in ("confirmed", "empty") and second["result_id"] != first["result_id"]
    assert json.loads((results / f"{first['result_id']}.json").read_text())["status"] == "withheld"
    assert json.loads((results / f"{second['result_id']}.json").read_text())["status"] == second["status"]
    # and asked a third time, the confirmed one is the one reused
    third = FT.run(BT, store, results)["record"]
    assert third["result_id"] == second["result_id"] and third.get("_reused") is True


def test_a_futures_record_of_other_code_is_not_returned_by_store_record(tmp_path, monkeypatch):
    rec = {"result_id": "0123456789ab", "kind": "backtest", "asset_class": "future", "status": "confirmed", "question": "first", "symbol": "NQ",
           "code_fingerprint": "other-code"}
    FT.store_record(dict(rec), Path(tmp_path))
    monkeypatch.setattr(T, "code_fingerprint", lambda: "this-code")
    with pytest.raises(T.ToolError):  # no plan given, so no other id: refused rather than handing back the other code's record
        FT.store_record({**rec, "question": "second", "code_fingerprint": "this-code"}, Path(tmp_path))
    assert json.loads((tmp_path / "0123456789ab.json").read_text())["question"] == "first"
