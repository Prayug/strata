"""V11: the limits on a calculation asked for through the toolkit (strata.plan.worker): time, memory, concurrency, and an
environment without credentials. The jobs used here exist only for these tests (STRATA_PLAN_TEST_JOBS=1)."""
from __future__ import annotations

import threading
import time

import pytest

from strata.plan.worker import Inline, JobError, Pool, scrub_environment
from tests import v11_fixture as F


@pytest.fixture
def test_jobs(monkeypatch):
    monkeypatch.setenv("STRATA_PLAN_TEST_JOBS", "1")


@pytest.fixture
def pool(test_jobs):
    made = []

    def make(**kw):
        p = Pool(**kw)
        made.append(p)
        return p
    yield make
    for p in made:
        p.close()


def test_a_calculation_that_takes_too_long_is_killed_and_the_next_one_still_runs(pool):
    p = pool(workers=1, memory_mb=0)
    t0 = time.time()
    with pytest.raises(JobError) as e:
        p.run("sleep", {"seconds": 30}, seconds=1.5)
    assert e.value.kind == "timeout" and "stopped after" in e.value.message
    assert time.time() - t0 < 10 and p.killed == 1
    assert p.run("sleep", {"seconds": 0.01}, seconds=20) == {"slept": 0.01}  # a fresh worker took the slot


def test_a_calculation_that_needs_too_much_memory_is_stopped_with_that_reason(pool):
    p = pool(workers=1, memory_mb=400)
    with pytest.raises(JobError) as e:
        p.run("allocate", {"mb": 3000}, seconds=60)
    assert e.value.kind == "memory" and "400 MB" in e.value.message
    assert p.run("sleep", {"seconds": 0.01}, seconds=20) == {"slept": 0.01}


def test_no_more_calculations_run_at_once_than_there_are_workers(pool):
    p = pool(workers=1, memory_mb=0, wait_seconds=0.5)
    started, out = threading.Event(), {}

    def long():
        started.set()
        out["long"] = p.run("sleep", {"seconds": 4}, seconds=30)
    th = threading.Thread(target=long)
    th.start()
    started.wait(5)
    time.sleep(0.3)  # the long job holds the only worker by now
    with pytest.raises(JobError) as e:
        p.run("sleep", {"seconds": 0.01}, seconds=5)
    assert e.value.kind == "busy" and "busy" in e.value.message
    th.join(30)
    assert out["long"] == {"slept": 4}
    assert p.run("sleep", {"seconds": 0.01}, seconds=20) == {"slept": 0.01}  # free again


def test_a_worker_holds_no_credential_and_stays_offline(pool, monkeypatch):
    for name in ("POLYGON_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "DATABENTO_API_KEY", "MY_SECRET", "GH_TOKEN", "DB_PASSWORD", "AWS_CREDENTIALS", "X_AUTH"):
        monkeypatch.setenv(name, "planted-" + name)
    monkeypatch.setenv("STRATA_OFFLINE", "0")
    p = pool(workers=1, memory_mb=0)
    env = p.run("environment", {}, seconds=30)
    assert env == {"secret_names": [], "offline": "1"}


def test_scrubbing_removes_only_credential_looking_names():
    """On a COPY of the environment. Run on the test process's own, it removed STRATA_SECRET_STORE (the switch that keeps the
    suite's credentials in a file) for every test after it: the next test that saved a key wrote it to the real macOS
    Keychain, after deleting what was there under that name."""
    import os
    before = dict(os.environ)
    env = {**before, "SOME_API_KEY": "x", "GH_TOKEN": "y", "DB_PASSWORD": "z", "STRATA_API_TOKEN": "t", "STRATA_DATA_DIR_FOR_THIS_TEST": "kept", "STRATA_SECRET_STORE": "file"}
    gone = scrub_environment(env)
    assert {"SOME_API_KEY", "GH_TOKEN", "DB_PASSWORD", "STRATA_API_TOKEN"} <= set(gone) and not {"SOME_API_KEY", "GH_TOKEN", "DB_PASSWORD", "STRATA_API_TOKEN"} & set(env)
    assert env["STRATA_DATA_DIR_FOR_THIS_TEST"] == "kept" and env["STRATA_SECRET_STORE"] == "file" and "STRATA_SECRET_STORE" not in gone
    assert dict(os.environ) == before  # this process's own environment was not touched


def test_the_test_only_jobs_do_not_exist_in_normal_operation(monkeypatch):
    monkeypatch.delenv("STRATA_PLAN_TEST_JOBS", raising=False)
    with pytest.raises(JobError) as e:
        Inline().run("sleep", {"seconds": 0})
    assert e.value.kind == "unsupported"


def test_a_job_error_crosses_the_process_boundary_as_a_reason_not_a_crash(pool, tmp_path):
    st = F.build(tmp_path)
    p = pool(root=st.root, workers=1, memory_mb=0)
    with pytest.raises(JobError) as e:
        p.run("study", {"plan": {"kind": "study", "symbol": "SPY", "measure": {"type": "no_such_measure"}}}, seconds=60)
    assert e.value.kind == "invalid_plan"
    with pytest.raises(JobError) as e:
        p.run("no_such_job", {}, seconds=30)
    assert e.value.kind == "unsupported"
    out = p.run("study", {"plan": F.UP_DAY}, seconds=120)  # and the same worker goes on to do real work
    assert out["status"] == "confirmed" and out["figures"]["measure"]
