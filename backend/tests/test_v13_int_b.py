"""V13 second integration pass (INT-B): the patches applied to files that were locked during the fix waves.

All market data here is SYNTHETIC (a made-up symbol with a fixed pattern of up and down days)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from strata.core import calendar as cal
from strata.data.store import MarketStore, SymbolMeta
from strata.plan import affected as AF
from strata.plan import toolkit as T
from strata.plan.worker import Inline

BACKEND = Path(__file__).resolve().parents[1]
SYM = "AUDR"
DAYS = [d for d in (date(2024, 1, 2) + timedelta(days=i) for i in range(140)) if cal.is_trading_day(d)][:61]
UP = {"type": "compare", "left": "close", "op": ">", "right": "open"}


def _daily(days: list[date]) -> pl.DataFrame:
    o = np.full(len(days), 100.0)
    c = np.where(np.arange(len(days)) % 3 == 0, 99.0, 101.0)
    return pl.DataFrame({"date": days, "open": o, "high": np.maximum(o, c) + 0.5, "low": np.minimum(o, c) - 0.5, "close": c, "volume": np.full(len(days), 1e6)})


@pytest.fixture
def kit(tmp_path, monkeypatch) -> T.Toolkit:
    monkeypatch.delenv(T.NO_REUSE_ENV, raising=False)
    AF.clear()
    s = MarketStore(tmp_path / "market")
    s.upsert_symbol(SymbolMeta(symbol=SYM, name="synthetic fixture", has_options=False))
    s.write_daily(SYM, _daily(DAYS[:60]), provider="import")
    s.rebuild_manifest(SYM)
    return T.Toolkit(store=s, results=tmp_path / "plan_results", runner=Inline(s.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results")


# ----------------------------------------------------------------------------- the assistant's dispatch
def test_a_model_that_names_a_tool_it_was_not_offered_is_refused_in_words_and_nothing_runs():
    from strata.ai import toolagent as TA
    tools, instructions = TA._tools_of(None)
    known = {t["name"] for t in tools}
    assert "lab" not in known and "run_backtests" not in known and "`lab`" not in instructions
    for name in TA.NOT_OFFERED:
        said = TA.ToolAgent._bad_call(name, {}, known)
        assert said and f"{name!r} is not offered to this assistant" in said and "Nothing was run" in said
    assert TA.ToolAgent._bad_call("no_such_tool", {}, known).startswith("There is no tool called 'no_such_tool'")
    assert TA.ToolAgent._bad_call("run_study", {"plan": {}}, known) is None


# ----------------------------------------------------------------------------- the tool server and the code on disk
def _server(tmp_path: Path, code: str | None, *extra: str) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k != "STRATA_ENGINE_CODE"}
    env.update(STRATA_DATA_DIR=str(tmp_path), STRATA_NO_DOTENV="1", STRATA_OFFLINE="1")
    if code is not None:
        env["STRATA_ENGINE_CODE"] = code
    return subprocess.run([sys.executable, "-m", "strata.mcp_server", "--data-dir", str(tmp_path), *extra], cwd=BACKEND, env=env,
                          stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120)


def test_a_tool_server_whose_code_on_disk_differs_from_its_engines_refuses_in_words_before_anything_is_calculated(tmp_path):
    from strata.desktop import CODE_CHANGED
    r = _server(tmp_path, "0123456789abcdef")
    assert r.returncode == 4 and CODE_CHANGED in r.stderr and r.stdout == ""
    assert not (tmp_path / "plan_results").exists(), "nothing was stored"


# ----------------------------------------------------------------------------- compare_results of two studies (statistics-review S5)
def test_compare_results_of_two_studies_that_share_sessions_withholds_the_chance_figure_as_run_study_would(kit):
    a = kit.call("run_study", {"plan": {"kind": "study", "symbol": SYM, "measure": {"type": "frequency", "outcome": UP}}})
    b = kit.call("run_study", {"plan": {"kind": "study", "symbol": SYM, "where": [{"type": "compare", "left": "close", "op": ">", "right": 0}],
                                        "measure": {"type": "frequency", "outcome": UP}}})
    out = kit.call("compare_results", {"result_ids": [a["result_id"], b["result_id"]]})
    d = out["difference"]
    assert d["p_value"] is None and "share" in d["p_value_withheld"] and d["method"] in ("z", "fisher_exact")


def test_compare_results_of_studies_whose_outcome_spans_sessions_gives_no_independent_samples_test(kit):
    span = {"type": "compare", "left": {"type": "close", "day": 5}, "op": ">", "right": "close"}
    a = kit.call("run_study", {"plan": {"kind": "study", "symbol": SYM, "measure": {"type": "frequency", "outcome": span},
                                        "period": {"start": DAYS[0].isoformat(), "end": DAYS[25].isoformat()}}})
    b = kit.call("run_study", {"plan": {"kind": "study", "symbol": SYM, "measure": {"type": "frequency", "outcome": span},
                                        "period": {"start": DAYS[30].isoformat(), "end": DAYS[59].isoformat()}}})
    d = kit.call("compare_results", {"result_ids": [a["result_id"], b["result_id"]]}).get("difference")
    assert d is not None and d["p_value"] is None and "not independent draws" in d["p_value_withheld"]


# ----------------------------------------------------------------------------- futures records are stored like every result
def test_a_futures_record_is_created_never_written_over_and_the_stored_one_is_returned(tmp_path):
    from strata.futures import tools as FT
    # the record names the code that calculated it: store_record follows the toolkit's reuse rule (V13 fix7, review 2 R2-9), and a
    # record of other code is never handed back for this one
    rec = {"result_id": "0123456789ab", "kind": "backtest", "asset_class": "future", "status": "confirmed", "question": "first", "symbol": "NQ",
           "code_fingerprint": T.code_fingerprint()}
    got = FT.store_record(dict(rec), tmp_path)
    before = (tmp_path / "0123456789ab.json").read_bytes()
    again = FT.store_record({**rec, "question": "second"}, tmp_path)
    assert got["question"] == again["question"] == "first" and (tmp_path / "0123456789ab.json").read_bytes() == before


# ----------------------------------------------------------------------------- the older runs' cache keys carry the code (w2-M P8)
def test_the_older_runs_cache_keys_carry_the_calculation_code_when_there_is_one(monkeypatch):
    from strata.api import launch
    monkeypatch.setattr(T, "code_fingerprint", lambda: "")
    assert launch._code() == ""  # outside a checkout: ENGINE_VERSION alone, the keys of a packaged build are unchanged
    monkeypatch.setattr(T, "code_fingerprint", lambda: "abc")
    assert launch._code() == "|code abc"


# ----------------------------------------------------------------------------- the staleness table (plan/affected.py)
def test_the_exact_test_entry_is_decided_from_the_smallest_expected_count_of_the_test_against_the_other_sessions(monkeypatch):
    monkeypatch.setattr(AF, "current", lambda: "7.2.1")
    rec = {"kind": "study", "engine_version": "7.2.0", "plan": {"measure": {"type": "frequency", "outcome": UP}},
           "figures": {"measure": {"type": "frequency", "k": 9, "n": 22, "baseline": {"k": 6727, "n": 8520}}}}
    assert AF._small_counts_10(rec) is True  # smallest expected count 22 x (1 - 6736/8542) = 4.65
    big = {**rec, "figures": {"measure": {"type": "frequency", "k": 300, "n": 600, "baseline": {"k": 4000, "n": 8000}}}}
    assert AF._small_counts_10(big) is False
    alone = {**rec, "figures": {"measure": {"type": "frequency", "k": 3, "n": 4}}}
    assert AF._small_counts_10(alone) is False, "no comparison with the other sessions: no test to change"
    said = AF.engine_reasons(rec)
    assert any(s.startswith("A smallest expected count under 10") for s in said)
    assert not any("Its counts are small" in s for s in said), "the 7.2.0 entry is not said to a record of 7.2.0"


def test_a_selection_through_any_or_not_may_be_affected_and_one_without_is_not(monkeypatch):
    monkeypatch.setattr(AF, "current", lambda: "7.2.1")
    plain = {"kind": "study", "engine_version": "7.2.0", "plan": {"where": [UP], "measure": {"type": "count"}}}
    anyof = {**plain, "plan": {"where": [{"type": "any", "of": [UP, UP]}], "measure": {"type": "count"}}}
    assert AF._any_or_not(plain) is False and AF._any_or_not(anyof) is None
    assert any(s.startswith("May be affected: a session chosen through one part of an any") for s in AF.engine_reasons(anyof))


def test_a_futures_record_is_tested_only_against_the_futures_corrections(monkeypatch):
    monkeypatch.setattr(AF, "current", lambda: "7.2.1")
    rec = {"kind": "backtest", "asset_class": "future", "engine_version": "7.2.0",
           "plan": {"kind": "futures_backtest", "account": {"daily_loss_limit": 500}, "exits": {"overnight": True}}, "_trades": [{"entry_time": "x"}]}
    said = AF.engine_reasons(rec)
    assert said[0] == "It was calculated by engine 7.2.0; the current engine is 7.2.1."
    assert any(s.startswith("Its daily loss limit now counts a trade carried overnight") for s in said)
    assert not any("recorded price" in s or "settled at expiration" in s for s in said), "no option correction is said of a futures record"
    same_day = {**rec, "plan": {**rec["plan"], "exits": {"overnight": False}}}
    assert not any(s.startswith("Its daily loss limit") for s in AF.engine_reasons(same_day))


def test_an_older_run_with_a_buy_and_hold_figure_is_told_where_it_now_starts():
    run = {"meta": {"engine_version": "7.0.2"}, "metrics": {"benchmark_return": 0.1234}, "series": {}, "config": {}}
    said = AF.notices(run)
    assert len(said) == 1 and "(12.34%)" in said[0] and "close before the first session" in said[0]
    # V14 (A13): a run of an earlier engine that no correction touches names its engine in one line; it was shown as an ordinary run
    assert AF.notices({**run, "meta": {"engine_version": "7.2.1"}}) == [f"It was calculated by engine 7.2.1; the current engine is {AF.current()}."]
    assert AF.notices({**run, "metrics": {"benchmark_return": None}}) == [f"It was calculated by engine 7.0.2; the current engine is {AF.current()}."]
    assert AF.notices({**run, "meta": {"engine_version": AF.current()}}) == []
