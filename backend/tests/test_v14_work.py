"""V14: one list of what Strata is doing, whoever asked, and a Stop that ends exactly that."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time

import pytest

from strata.plan import work, worker


@pytest.fixture
def test_jobs(monkeypatch):
    monkeypatch.setenv("STRATA_PLAN_TEST_JOBS", "1")


def _pool(tmp_path, **kw):
    return worker.Pool(root=tmp_path, workers=kw.pop("workers", 1), memory_mb=2048, code=worker.calculation_code(), **kw)


def test_running_work_is_listed_and_says_how_it_ended(tmp_path):
    w = work.begin("backtest", "SPY: Same-day ATM call", by="page", root=tmp_path)
    [seen] = work.listing(tmp_path)
    assert (seen["id"], seen["title"], seen["status"], seen["by"], seen["done"], seen["total"]) == (w.id, "SPY: Same-day ATM call", "running", "page", 0, 1)
    w.step(add=1, result="085e0cb73024")
    w.end("finished")
    [seen] = work.listing(tmp_path)
    assert (seen["status"], seen["done"], seen["results"]) == ("finished", 1, ["085e0cb73024"]) and seen["ended"] >= seen["started"]
    w.end("failed")  # an end is final
    assert work.listing(tmp_path)[0]["status"] == "finished"


def test_stop_ends_the_worker_quickly_and_the_next_calculation_still_runs(tmp_path, test_jobs):
    pool = _pool(tmp_path)
    try:
        assert pool.run("sleep", {"seconds": 0}, 30) == {"slept": 0}  # the worker is warm: what is timed below is the stop
        pid = pool._procs[0][0].pid
        w, got = work.begin("backtest", "a long one", root=tmp_path), {}

        def go():
            with work.doing(w):
                try:
                    pool.run("sleep", {"seconds": 60}, 60)
                except worker.JobError as e:
                    got["error"], got["at"] = e.kind, time.monotonic()
        t = threading.Thread(target=go)
        t.start()
        time.sleep(0.4)
        asked = time.monotonic()
        assert work.stop(w.id, tmp_path) is True
        t.join(10)
        assert got["error"] == "stopped" and got["at"] - asked < 0.5, "a stop is answered within half a second"
        with pytest.raises(ProcessLookupError):
            os.kill(pid, 0)  # the calculation's own process is gone, not left to run on
        assert pool.run("sleep", {"seconds": 0}, 30) == {"slept": 0}
    finally:
        pool.close()


def test_a_stop_reaches_only_the_work_it_names(tmp_path, test_jobs):
    pool = _pool(tmp_path, workers=2)
    try:
        a, b, out = work.begin("study", "a", root=tmp_path), work.begin("study", "b", root=tmp_path), {}

        def go(w, name):
            with work.doing(w):
                try:
                    out[name] = pool.run("sleep", {"seconds": 2}, 30)
                except worker.JobError as e:
                    out[name] = e.kind
        ts = [threading.Thread(target=go, args=x) for x in ((a, "a"), (b, "b"))]
        [t.start() for t in ts]
        time.sleep(1.0)
        work.stop(a.id, tmp_path)
        [t.join(30) for t in ts]
        assert out == {"a": "stopped", "b": {"slept": 2}}
    finally:
        pool.close()


def test_work_whose_process_has_gone_is_lost_never_finished(tmp_path):
    code = f"from strata.plan import work; import os; work.begin('batch', '100 backtests', total=100, root={str(tmp_path)!r}).step(done=40); os._exit(1)"
    subprocess.run([sys.executable, "-c", code], cwd=os.path.dirname(os.path.dirname(__file__)), check=False)
    [seen] = work.listing(tmp_path)
    assert (seen["status"], seen["done"], seen["total"]) == ("lost", 40, 100)
    assert work.stop(seen["id"], tmp_path) is False


def test_a_reused_process_number_does_not_keep_old_work_alive(tmp_path):
    w = work.begin("backtest", "x", root=tmp_path)
    w._last = 0
    w.stopping()  # what a waiting calculation does: it also shows it is alive
    assert json.loads(w.path.read_text())["beats"] is True and work.listing(tmp_path)[0]["status"] == "running"
    old = time.time() - work.SILENT_SECONDS - 5
    os.utime(w.path, (old, old))
    assert work.listing(tmp_path)[0]["status"] == "lost"


def test_a_folder_that_cannot_be_written_never_stops_a_calculation(tmp_path):
    blocked = tmp_path / "file"
    blocked.write_text("not a folder")
    w = work.begin("study", "x", root=blocked)
    w.step(add=1)
    w.end("finished")
    assert work.listing(blocked) == []


def test_a_record_of_its_own_gets_no_list_of_work(tmp_path):
    """The lab keeps its options backtests in its own folder, which is a sealed record: nothing else may be written into it."""
    from strata.plan.toolkit import Toolkit
    kit = Toolkit(store=object(), results=tmp_path / "lab" / "plan_results", runner=object(), listed=False)
    with kit.working("backtest", "a lab candidate") as w:
        w.step(done=1)
        assert not w.stopping()
    assert w.state["status"] == "finished" and not (tmp_path / "lab" / "work").exists()


def test_a_batch_keeps_to_two_workers_while_the_computer_is_short_of_memory(monkeypatch):
    from strata.core import machine
    from strata.plan.worker import Pool
    for left, expected in ((60.0, 4), (None, 4), (machine.SHORT_OF_MEMORY - 1.0, 2)):
        monkeypatch.setattr(machine, "memory_left", lambda left=left: left)
        assert Pool(None, workers=4).at_once() == expected
        assert Pool(None, workers=2).at_once() == 2 and Pool(None, workers=1).at_once() == 1
