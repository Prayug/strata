"""V13 fixes (ai-bridge-5, ai-bridge-11, data-time-1): the toolkit's result store and its dispatch.

- Two writers of one result id (two runs of one plan at once) each write through a temporary file of their own: no save raises
  and the stored file always reads back whole (before, both wrote and renamed `<id>.tmp` and one rename found no file).
- A tool call is never answered with an exception: a wrong JSON type for `group` is refused in words, and anything else that
  goes wrong inside a tool is returned as an "internal" error without the Python message or a path.
- A result id names the engine that calculated it: the same plan on the same data run after the engine changed is stored
  under a new id, and the record of the older engine stays as it was.

Every store here is a temporary one holding SYNTHETIC prices."""
from __future__ import annotations

import json
import threading
from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest

from strata.core import calendar as cal
from strata.data.store import MarketStore, SymbolMeta
from strata.plan import toolkit as T
from strata.plan.worker import Inline

SYM = "AUDE"
DAYS = [d for d in (date(2024, 1, 2) + timedelta(days=i) for i in range(120)) if cal.is_trading_day(d)][:60]
PLAN = {"kind": "study", "symbol": SYM, "measure": {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": "open"}}}


@pytest.fixture
def kit(tmp_path) -> T.Toolkit:
    s = MarketStore(tmp_path / "market")
    s.upsert_symbol(SymbolMeta(symbol=SYM, name="synthetic fixture", has_options=False))
    o = np.full(len(DAYS), 100.0)
    c = np.where(np.arange(len(DAYS)) % 3 == 0, 99.0, 101.0)
    s.write_daily(SYM, pl.DataFrame({"date": DAYS, "open": o, "high": np.maximum(o, c) + 0.5, "low": np.minimum(o, c) - 0.5, "close": c,
                                     "volume": np.full(len(DAYS), 1e6)}), provider="import")
    s.rebuild_manifest(SYM)
    return T.Toolkit(store=s, results=tmp_path / "plan_results", runner=Inline(s.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results")


def test_two_writers_of_one_result_id_never_fail_and_never_leave_a_broken_file(tmp_path):
    store = T.ResultStore(tmp_path / "plan_results")
    rid = "0123456789ab"
    big = {"result_id": rid, "rows": [{"i": i, "pnl": i * 1.5} for i in range(20_000)]}
    errors: list[BaseException] = []

    def write(question: str) -> None:
        for _ in range(15):
            try:
                store.save(rid, {**big, "question": question}, {"result_id": rid, "question": question})
            except BaseException as e:  # noqa: BLE001
                errors.append(e)

    threads = [threading.Thread(target=write, args=(q,)) for q in ("a" * 10, "b" * 5000)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    rec = json.loads((tmp_path / "plan_results" / f"{rid}.json").read_text())
    head = json.loads((tmp_path / "plan_results" / f"{rid}.head.json").read_text())
    assert rec["question"] in ("a" * 10, "b" * 5000) and len(rec["rows"]) == 20_000 and head["result_id"] == rid
    assert [p.name for p in (tmp_path / "plan_results").iterdir() if p.suffix == ".tmp"] == [], "no temporary file is left behind"


@pytest.mark.parametrize("tool", ["chart_data", "get_rows"])
def test_a_group_that_is_not_text_is_refused_in_words(kit, tool):
    rid = kit.call("run_study", {"plan": PLAN})["result_id"]
    out = kit.call(tool, {"result_id": rid, "group": 5})
    assert out["error"]["kind"] == "invalid_arguments" and "`group`" in out["error"]["message"]


@pytest.mark.parametrize("failure, kind", [(RuntimeError, "internal"), (FileNotFoundError, "not_saved")])
def test_an_unexpected_failure_inside_a_tool_is_returned_as_an_error_without_its_python_message(kit, monkeypatch, failure, kind):
    """V14: a result that cannot be written is no unexpected failure any more; it has a message of its own. Neither names a folder."""
    def boom(*a, **k):
        raise failure("/Users/someone/private/folder/x.tmp")
    # V13 (saved-results, w2-RS): results are stored with `create` (never replacing a record), not `save`
    monkeypatch.setattr(kit.results, "create", boom)
    out = kit.call("run_study", {"plan": PLAN})
    assert out["error"]["kind"] == kind and (failure.__name__ in out["error"]["message"]) == (kind == "internal")
    assert "/Users/someone" not in json.dumps(out)


def test_a_result_of_an_older_engine_is_not_written_over_by_the_same_plan_run_after_the_engine_changed(kit, monkeypatch, tmp_path):
    import strata.config as C
    first = kit.call("run_study", {"plan": PLAN, "question": "older engine"})
    again = kit.call("run_study", {"plan": PLAN, "question": "same engine"})
    assert again["result_id"] == first["result_id"], "the same plan, data and engine keep one id"
    monkeypatch.setattr(C, "ENGINE_VERSION", C.ENGINE_VERSION + "-next")
    newer = kit.call("run_study", {"plan": PLAN, "question": "newer engine"})
    assert newer["result_id"] != first["result_id"]
    kept = json.loads((tmp_path / "plan_results" / f"{first['result_id']}.json").read_text())
    # V13 (saved-results, w2-RS): the same plan asked again is answered from the stored record, which is never rewritten, so it
    # keeps the question it was first asked with ("older engine"); the repeat is noted beside it (<id>.asked.jsonl)
    assert kept["question"] == "older engine" and kept["engine_version"] != C.ENGINE_VERSION
