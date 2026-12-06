"""The permanent regression set: V10's held-out questions (the 234 turns V10 was scored on, 162 of which it failed in scope),
each with what its author meant, V10's verdict, and, where the V11 regression run answered it correctly, the plan it ran.

These questions have been seen, so nothing here is evidence of improvement. It is a floor: a plan that was a correct reading
of a real trader's question must stay a plan the language accepts, must still read back in words, and (with the real history)
must still give the result it gave.

    pytest tests/test_v11_regression.py                       the plans are still valid and still readable (no data needed)
    STRATA_REGRESSION=studies pytest tests/test_v11_regression.py -k history     re-runs the studies on the stored history
    STRATA_REGRESSION=all ...                                  the backtests too (about half an hour)

The history is read from the repository's data/market (or from the data folder STRATA_REGRESSION_DATA names).

The whole conversation set can be put to an assistant again with the run tool (docs/V11_REPORT.md says how).
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import pytest

from strata.plan import render as R, schema as S, validate as V

FILE = Path(__file__).parent / "data" / "v10_regression.jsonl"
ROWS = [json.loads(x) for x in FILE.read_text().splitlines() if x.strip()]
PLANS = [(f"{r['key']}|{i}", p) for r in ROWS for i, p in enumerate(r["gold_plans"])]


def test_the_set_is_the_whole_of_v10s_held_out_run():
    assert len(ROWS) == 234 and len({r["key"] for r in ROWS}) == 234
    assert all(r["user"].strip() and r["author"].get("intent") and r["author"].get("expected") in ("answer", "ask", "decline") for r in ROWS)
    failed = [r for r in ROWS if r["v10"]["failed"]]
    assert len(failed) == 162  # in scope by V10's judges, and not right at once nor after a reply
    # a known-right plan exists for most of what V10 failed; the rest are listed with the verdict the regression run got
    with_plan = [r for r in failed if r["gold_plans"]]
    assert len(with_plan) >= 120
    assert all(r["v11_regression_run"]["verdict"] for r in ROWS)


def _builds_on_a_result(p: dict) -> bool:
    return '"from_result"' in json.dumps(p["plan"])  # "the losing days of result X": needs that result, so it is not re-run alone


def _static(plan: dict) -> dict:
    """The toolkit resolves "the last N years" against the store before the plan is checked; here any fixed period will do."""
    out = json.loads(json.dumps(plan))
    if isinstance(out.get("period"), dict) and "last" in out["period"]:
        out["period"] = {"start": "2020-01-01"}
    return out


def test_few_plans_build_on_an_earlier_result():
    assert sum(1 for _, p in PLANS if _builds_on_a_result(p)) <= 8 and len(PLANS) >= 200


ALONE = [(t, p) for t, p in PLANS if not _builds_on_a_result(p)]


@pytest.mark.parametrize("tag, p", ALONE, ids=[t for t, _ in ALONE])
def test_a_plan_that_read_a_question_correctly_is_still_a_valid_plan_and_still_reads_back(tag, p):
    node = (S.Backtest if p["kind"] == "backtest" else S.Study).model_validate(_static(p["plan"]))
    V.require(node)
    text = R.sentence(node)
    assert isinstance(text, str) and len(text) > 20 and "could not be written" not in text


def _mode() -> str:
    return os.environ.get("STRATA_REGRESSION", "")


# The suite's own data folder is a throw-away one (conftest.py), so the stored history is named here: the repository's
# data/market, or the folder STRATA_REGRESSION_DATA names (a data folder, with market/ inside). It is only read; results
# go to a temporary folder.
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
    return T.Toolkit(store=store, results=Path(tempfile.mkdtemp(prefix="strata-regression-")))


WITH_RESULT = [(t, p) for t, p in PLANS if p.get("expect") and not p["expect"].get("error")]


@pytest.mark.skipif(_mode() not in ("studies", "all"), reason="set STRATA_REGRESSION=studies or all to re-run the plans on the stored history")
@pytest.mark.parametrize("tag, p", WITH_RESULT, ids=[t for t, _ in WITH_RESULT])
def test_on_the_stored_history_the_plan_still_gives_what_it_gave(kit, tag, p):
    if p["kind"] == "backtest" and _mode() != "all":
        pytest.skip("backtests are re-run with STRATA_REGRESSION=all")
    r = kit.call("run_backtest" if p["kind"] == "backtest" else "run_study", {"plan": p["plan"]})
    assert not r.get("error"), r.get("error")
    e = p["expect"]
    assert r.get("status") == e["status"]
    if e["status"] != "withheld":  # a withheld result has no figure to hold still
        assert r.get("headline") == e["headline"]
    assert r.get("reading") == e["reading"]
