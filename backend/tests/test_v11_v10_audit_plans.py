"""V10's independent audit, on the V11 plan path.

V10's audit had an agent who never saw Strata's code recalculate 26 of V10's answers from the raw files; it agreed with 13.
Here each of those 26 audited calculations is written as V11 research plans (57 of them), and what the plan path gives is set
beside the auditor's own figures (tests/data/v10_audit_plans.jsonl, one row for each audited answer):

    same                11   every figure the auditor reports that a plan can reach is identical
    convention          14   figures differ by a few sessions, each difference traced to a convention that
                             docs/PLAN_CALCULATION.md states, and reproduced on both sides by a program that does not import Strata
    no_auditor_figure    1   the auditor recalculated nothing for this answer (V10 showed no reading to check)

The four conventions, and the answers each one explains, are in the rows ("cause" and "why"). None is a defect of a calculator.
The comparison was made after V11's evaluation, on the stored history as it ended on 2026-11-27, and is no part of what the
evaluation measured.

    pytest tests/test_v11_v10_audit_plans.py                           the set is whole; every plan is valid and reads back
    STRATA_REGRESSION=studies pytest tests/test_v11_v10_audit_plans.py -k history
                                                                       every plan still gives what it gave (about a minute)

Every plan's period is closed at 2026-11-27 before it is run, so that sessions collected later do not move what is pinned.
The history is read from the repository's data/market, or from the data folder STRATA_REGRESSION_DATA names.
"""
from __future__ import annotations

import json
import os
import tempfile
from collections import Counter
from pathlib import Path

import pytest

from strata.plan import render as R, schema as S, validate as V

FILE = Path(__file__).parent / "data" / "v10_audit_plans.jsonl"
ROWS = [json.loads(x) for x in FILE.read_text().splitlines() if x.strip()]
PLANS = [(f"{r['key']}|{p['name']}", p) for r in ROWS for p in r["plans"]]
END = "2026-11-27"  # the last stored session when the audit was put on the plan path
CAUSES = {"ties": 8, "high_or_low_from_minute_bars": 3, "the_close_is_an_observation": 2, "early_closes_and_half_hour_boundaries": 1}


def capped(plan: dict) -> dict:
    out = json.loads(json.dumps(plan))
    period = dict(out.get("period") or {})
    period.setdefault("end", END)
    out["period"] = period
    return out


def test_the_set_is_the_whole_of_v10s_audit():
    assert len(ROWS) == 26 and len({r["key"] for r in ROWS}) == 26 and len(PLANS) == 57
    # V10's audit: the auditor agreed with 13 of V10's answers, disagreed with 12 and could not check one
    assert Counter(str(r["v10_audit"]["auditor_agreed_with_v10"]) for r in ROWS) == {"True": 13, "False": 12, "cannot_check": 1}
    assert Counter(r["on_the_plan_path"]["verdict"] for r in ROWS) == {"same": 11, "convention": 14, "no_auditor_figure": 1}
    assert all(r["plans"] and r["user"].strip() for r in ROWS)


def test_every_difference_has_a_stated_convention_and_no_agreement_hides_one():
    for r in ROWS:
        path, rows = r["on_the_plan_path"], r["on_the_plan_path"]["comparison"]
        differing = [c for c in rows if not c["same"]]
        if path["verdict"] == "convention":
            assert path["cause"] in CAUSES and "PLAN_CALCULATION.md" in path["why"] and differing, r["key"]
        elif path["verdict"] == "same":
            assert path["cause"] is None and rows, r["key"]
            # what is left unmatched is a side figure of the auditor's note that the plan language has no counterpart for
            assert all("no counterpart" in c["plan_path"] or "different method" in c["plan_path"] for c in differing), r["key"]
        else:
            assert path["verdict"] == "no_auditor_figure" and not rows and not r["v10_audit"]["auditor_figures"], r["key"]
    assert Counter(r["on_the_plan_path"]["cause"] for r in ROWS if r["on_the_plan_path"]["cause"]) == CAUSES


@pytest.mark.parametrize("tag, p", PLANS, ids=[t for t, _ in PLANS])
def test_an_audited_calculation_is_a_valid_plan_and_reads_back(tag, p):
    assert p["plan"]["kind"] == "study" and p["expect"]["status"] == "confirmed"
    node = S.Study.model_validate(capped(p["plan"]))
    V.require(node)
    text = R.sentence(node)
    assert isinstance(text, str) and len(text) > 20 and "could not be written" not in text


def _mode() -> str:
    return os.environ.get("STRATA_REGRESSION", "")


HISTORY = Path(os.environ.get("STRATA_REGRESSION_DATA") or Path(__file__).resolve().parents[2] / "data").expanduser() / "market"


@pytest.fixture(scope="module")
def kit():
    from strata.data.store import MarketStore
    from strata.plan import toolkit as T
    if not (HISTORY / "LAYOUT").is_file():
        pytest.skip(f"the stored market history is not here ({HISTORY})")
    store = MarketStore(HISTORY)
    if not store.has_daily("SPY") or store.read_minutes("SPY").is_empty():
        pytest.skip(f"the stored market history is not here ({HISTORY})")
    return T.Toolkit(store=store, results=Path(tempfile.mkdtemp(prefix="strata-audit-plans-")))


@pytest.mark.skipif(_mode() not in ("studies", "all"), reason="set STRATA_REGRESSION=studies to re-run the plans on the stored history")
@pytest.mark.parametrize("tag, p", PLANS, ids=[t for t, _ in PLANS])
def test_on_the_stored_history_the_audited_calculation_still_gives_what_it_gave(kit, tag, p):
    r = kit.call("run_study", {"plan": capped(p["plan"])})
    assert not r.get("error"), r.get("error")
    e = p["expect"]
    assert r.get("status") == e["status"] == "confirmed"  # the two calculators agree
    assert r.get("headline") == e["headline"]
    assert r.get("reading") == e["reading"]
