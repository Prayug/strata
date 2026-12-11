"""V13 fix7 (second review, R2-1, R2-2, R2-7): a stored result names the data, the code and the source it really came from.

- R2-1: when the stored data changes while a plan is being calculated, the calculation read neither state of the data. It is
  calculated again on the data as it is now (at most DATA_CHANGE_TRIES runs); a record is filed only under the identity its
  calculation read. If the data never stays the same through a run, the record is marked `data_changed_during_run`, kept under
  an id of its own, says so in its notes, and is never returned for a later request.
- R2-2: the toolkit's code fingerprint is worked out when it is imported, never later from the files on disk; a pool worker
  refuses a job (the CODE_CHANGED sentence) when the code on disk is not the code whose fingerprint the server puts on results.
- R2-7: "run again from" must name a stored result of the same kind with a plan; otherwise the plan runs as an ordinary request,
  without the link, and the answer says so.

Every store here is a temporary one holding SYNTHETIC prices."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import textwrap
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from strata.core import calendar as cal
from strata.data.store import MarketStore, SymbolMeta
from strata.desktop import CODE_CHANGED, CODE_ENV
from strata.desktop import code_fingerprint as engine_code
from strata.plan import affected as AF
from strata.plan import toolkit as T
from strata.plan.worker import Inline, JobError, Pool
from tests.test_v11_plan_api import PLAN as API_PLAN
from tests.test_v11_plan_api import api  # noqa: F401  (the fixture: a real toolkit over a small synthetic store)

SYM = "AUDR"
DAYS = [d for d in (date(2024, 1, 2) + timedelta(days=i) for i in range(160)) if cal.is_trading_day(d)][:70]
PLAN = {"kind": "study", "symbol": SYM, "measure": {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": "open"}}}
BACKEND = Path(__file__).resolve().parents[1]


def _daily(days: list[date]) -> pl.DataFrame:
    o = np.full(len(days), 100.0)
    c = np.where(np.arange(len(days)) % 3 == 0, 99.0, 101.0)
    return pl.DataFrame({"date": days, "open": o, "high": np.maximum(o, c) + 0.5, "low": np.minimum(o, c) - 0.5, "close": c, "volume": np.full(len(days), 1e6)})


def _write(s: MarketStore, n: int) -> None:
    s.write_daily(SYM, _daily(DAYS[:n]), provider="import")
    s.rebuild_manifest(SYM)


@pytest.fixture
def kit(tmp_path, monkeypatch) -> T.Toolkit:
    monkeypatch.delenv(T.NO_REUSE_ENV, raising=False)
    AF.clear()
    s = MarketStore(tmp_path / "market")
    s.upsert_symbol(SymbolMeta(symbol=SYM, name="synthetic fixture", has_options=False))
    _write(s, 60)
    return T.Toolkit(store=s, results=tmp_path / "plan_results", runner=Inline(s.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results",
                     origin={"via": "mcp", "conversation": "aaaaaaaaaaaa"})


def writing_during(tk, writes: int) -> list:
    """The runner of `tk`, with a write of one more session to the store as each of the first `writes` runs ends (the write a
    re-download or an append makes while a long run is under way): what the run read is the data as it was before the write."""
    asked, run, held = [], tk.runner.run, {"n": 60}

    def go(name, payload, seconds):
        out = run(name, payload, seconds)
        asked.append(name)
        if len(asked) <= writes:
            held["n"] += 1
            _write(tk.store, held["n"])
        return out
    tk.runner.run = go
    return asked


def fresh_figures(tk, tmp_path) -> dict:
    """The figures of the plan calculated now, on the store as it is, by a toolkit of its own (nothing reused)."""
    other = T.Toolkit(store=tk.store, results=tmp_path / "fresh_results", runner=Inline(tk.store.root), db_path=tmp_path / "fresh.db",
                      runs_dir=tmp_path / "fresh_runs")
    out = other.call("run_study", {"plan": PLAN})
    assert "reused" not in out
    return out["figures"]


# ----------------------------------------------------------------------------- R2-1
def test_data_written_during_a_run_is_calculated_again_and_never_filed_under_data_it_did_not_read(kit, tmp_path):
    asked = writing_during(kit, writes=1)
    first = kit.call("run_study", {"plan": PLAN, "question": "during a write"})
    assert asked == ["study", "study"], "the run whose data changed under it was calculated again on the data as it is now"
    rec = kit.results.load(first["result_id"])
    assert not rec.get("data_changed_during_run") and rec["data_fingerprint"] == kit._mark(SYM)
    fresh = fresh_figures(kit, tmp_path)
    assert first["figures"] == fresh, "the stored figures are those of the data its identity names"
    again = kit.call("run_study", {"plan": PLAN, "question": "after the write"})
    assert again["result_id"] == first["result_id"] and "reused" in again and again["figures"] == fresh


def test_data_that_never_stays_still_through_a_run_is_stored_marked_under_its_own_id_and_never_reused(kit, tmp_path):
    tries = getattr(T, "DATA_CHANGE_TRIES", 3)
    asked = writing_during(kit, writes=tries)
    first = kit.call("run_study", {"plan": PLAN, "question": "during writes"})
    assert asked == ["study"] * tries
    rec = kit.results.load(first["result_id"])
    assert rec["data_changed_during_run"] is True and rec["data_fingerprint"] == kit._mark(SYM) != rec["data_fingerprint_at_start"]
    assert T.DATA_CHANGED_NOTE.format(symbol=SYM) in first["notes"], "the answer says so in words"
    assert first["result_id"] != T.RS.plan_id(kit.parse(PLAN), kit._identity(kit.parse(PLAN))), "never the id of a calculation of the data as it is now"
    assert kit._reusable(first["result_id"]) is None
    again = kit.call("run_study", {"plan": PLAN, "question": "nothing written now"})
    assert asked == ["study"] * (tries + 1) and "reused" not in again, "the marked record was not handed back: it was calculated"
    assert again["result_id"] != first["result_id"] and again["figures"] == fresh_figures(kit, tmp_path)
    assert not kit.results.load(again["result_id"]).get("data_changed_during_run")


# ----------------------------------------------------------------------------- R2-2
@pytest.fixture
def test_jobs(monkeypatch, tmp_path):
    monkeypatch.setenv("STRATA_PLAN_TEST_JOBS", "1")
    monkeypatch.delenv(CODE_ENV, raising=False)
    made: list[Pool] = []

    def make(**kw):
        p = Pool(tmp_path / "market", workers=1, memory_mb=0, **kw)
        made.append(p)
        return p
    yield make
    for p in made:
        p.close()


def test_a_pool_worker_refuses_a_job_when_its_code_is_not_the_code_the_server_puts_on_results(test_jobs):
    with pytest.raises(JobError) as e:
        test_jobs(code="0" * 16).run("sleep", {"seconds": 0.01}, seconds=60)
    assert e.value.kind == "code_changed" and e.value.message == CODE_CHANGED
    assert test_jobs().run("sleep", {"seconds": 0.01}, seconds=60) == {"slept": 0.01}, "the same code: no refusal"


def test_a_pool_worker_refuses_a_job_when_the_files_are_not_those_the_engine_started_with(test_jobs, monkeypatch):
    monkeypatch.setenv(CODE_ENV, "f" * 16)  # the fingerprint of the code the engine started with, inherited by the worker
    with pytest.raises(JobError) as e:
        test_jobs().run("sleep", {"seconds": 0.01}, seconds=60)
    assert e.value.kind == "code_changed" and e.value.message == CODE_CHANGED
    monkeypatch.setenv(CODE_ENV, engine_code())
    assert test_jobs().run("sleep", {"seconds": 0.01}, seconds=60) == {"slept": 0.01}, "nothing changed: no refusal"


EDIT_AFTER_IMPORT = textwrap.dedent("""
    import json, sys
    from pathlib import Path
    import strata
    from strata.plan import toolkit as T
    from strata.plan import worker as W
    from strata.plan.worker import JobError, Pool
    calculation_code = getattr(W, "calculation_code", None) or T._work_out_code_fingerprint  # the files as they are now
    target = Path(strata.__file__).parent / "engine" / "engine.py"
    loaded = calculation_code()  # the files as the toolkit was imported
    original = target.read_text()
    target.write_text(original + "\\n# an edit saved after the server started\\n")
    out = {"package": strata.__file__, "loaded": loaded, "label": T.code_fingerprint(), "on_disk": calculation_code()}
    pool = Pool(sys.argv[1], workers=1, memory_mb=0)
    try:
        out["ran"] = pool.run("sleep", {"seconds": 0.01}, seconds=60)
    except JobError as e:
        out["refused"] = [e.kind, e.message]
    target.write_text(original)
    pool.close()
    pool = Pool(sys.argv[1], workers=1, memory_mb=0)
    out["after_revert"] = pool.run("sleep", {"seconds": 0.01}, seconds=60)
    pool.close()
    print(json.dumps(out))
""")


def test_a_result_can_no_longer_carry_the_fingerprint_of_code_that_did_not_calculate_it(tmp_path):
    """A scratch copy of the package (with a .git folder, as a checkout has) imports the toolkit, then a calculation file is
    saved: the fingerprint it puts on results stays that of the code it loaded, and a worker started now (it would import the
    saved file) refuses the job instead of calculating with code the label does not name."""
    copy = tmp_path / "tree"
    shutil.copytree(BACKEND / "strata", copy / "backend" / "strata", ignore=shutil.ignore_patterns("__pycache__"))
    (copy / ".git").mkdir()
    env = {k: v for k, v in os.environ.items() if k != CODE_ENV}
    env.update(PYTHONPATH=str(copy / "backend"), STRATA_PLAN_TEST_JOBS="1", STRATA_DATA_DIR=str(tmp_path / "data"), STRATA_NO_DOTENV="1",
               STRATA_OFFLINE="1", STRATA_SECRET_STORE="file")
    done = subprocess.run([sys.executable, "-c", EDIT_AFTER_IMPORT, str(tmp_path / "market")], cwd=copy / "backend", env=env,
                          capture_output=True, text=True, timeout=300)
    assert done.returncode == 0, done.stderr[-3000:]
    out = json.loads(done.stdout.strip().splitlines()[-1])
    assert out["package"].startswith(str(copy)), "the copy was imported"
    assert out["label"] == out["loaded"] != out["on_disk"], "the label names the code that was loaded, not the files saved later"
    assert out.get("refused") == ["code_changed", CODE_CHANGED] and "ran" not in out
    assert out["after_revert"] == {"slept": 0.01}


# ----------------------------------------------------------------------------- R2-7
def test_run_again_from_an_id_that_is_not_stored_runs_without_the_link_and_says_so(kit):
    from strata.api.plan_api import _run_from
    out = _run_from(kit, PLAN, "changed", "abcdefabcdef")
    assert "error" not in out and "no stored result has that id" in out["not_linked"]
    rec = kit.results.load(out["result_id"])
    assert "run_again_from" not in rec["origin"]


def test_run_again_from_a_result_of_another_kind_runs_without_the_link(kit):
    rid = "0123456789ab"
    kit.results.create(rid, {"result_id": rid, "kind": "futures_study", "plan": {"kind": "futures_study"}, "status": "confirmed"},
                       {"result_id": rid, "kind": "futures_study"})
    out = kit._answer(kit._run(kit.parse(PLAN), "study", "changed", [], again=rid))
    assert "futures study, not a study" in out["not_linked"]
    assert "run_again_from" not in kit.results.load(out["result_id"])["origin"]


def test_run_again_from_a_stored_result_of_the_same_kind_is_linked(kit):
    first = kit.call("run_study", {"plan": PLAN})
    other = {**PLAN, "measure": {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": "<", "right": "open"}}}
    out = kit._answer(kit._run(kit.parse(other), "study", "changed", [], again=first["result_id"]))
    assert "not_linked" not in out
    assert kit.results.load(out["result_id"])["origin"]["run_again_from"] == first["result_id"]


def test_a_stored_link_to_a_result_of_another_kind_is_not_drawn(api):  # noqa: F811
    """A link stored before this fix could name any id: one between a study and a backtest is not drawn on either page."""
    from strata.api.plan_api import _kit
    from strata.plan import library as L
    r = api.post("/api/plan/run", json={"plan": API_PLAN, "question": "Synthetic question"})
    assert r.status_code == 200, r.text[:300]
    first = r.json()["result_id"]
    kit = _kit()
    head = json.loads((kit.results.root / f"{first}.head.json").read_text())
    rid = "0a1b2c3d4e5f"
    origin = {**(head.get("origin") or {"via": "website", "conversation": None}), "run_again_from": first}
    kit.results.create(rid, {**kit.results.load(first), "result_id": rid, "kind": "backtest", "origin": origin},
                       {**head, "result_id": rid, "kind": "backtest", "origin": origin})
    assert L._neighbours(rid)["run_again_from"] is None
    assert [e["ref"] for e in L._neighbours(first)["run_again_as"]] == []
