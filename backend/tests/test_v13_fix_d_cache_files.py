"""V13 fix (api-db-security-10): a cached run whose result files are gone is not handed back as the answer.

`db.find_cached` looks at the row only; the launch functions returned that run, and /api/runs/{id} then reported it as
"result files missing". A hit is now used only when its result file is on disk; otherwise the request is calculated again.
The rows here are synthetic.
"""
from __future__ import annotations

from tests.test_v2_research import tmp_settings  # noqa: F401  (fixture)


class _Jobs:
    def __init__(self):
        self.submitted = []

    def submit(self, rid, kind, payload):
        self.submitted.append((rid, kind))


class _Cfg:
    label = "synthetic"
    strategies: list = []

    def model_dump(self, mode=None):
        return {}

    def config_hash(self):
        return "h"


def _done_row(kind: str, key: str) -> str:
    from strata.api import db
    rid = db.create_run(kind, "synthetic", {}, None, key, "h", {}, "1", False)
    db.update_run(rid, status="done", summary={"outcome": "completed"})
    return rid


def test_a_cached_backtest_without_its_files_is_calculated_again(tmp_settings, monkeypatch):
    from strata.api import launch
    monkeypatch.setattr(launch, "backtest_cache_key", lambda cfg: ("key-bt", {}, False))
    old = _done_row("backtest", "key-bt")
    jobs = _Jobs()
    r = launch.launch_backtest(jobs, _Cfg())
    assert r["cached"] is False and r["id"] != old and jobs.submitted == [(r["id"], "backtest")]
    # with its result on disk the same request is answered from the cache
    (tmp_settings / "results" / old).mkdir(parents=True)
    (tmp_settings / "results" / old / "result.json").write_text("{}")
    from strata.api import db
    db.delete_run(r["id"])  # leave only the old row as the cache's candidate
    assert launch.launch_backtest(_Jobs(), _Cfg()) == {"id": old, "cached": True}


def test_has_result_files_reads_the_file_of_the_run_s_kind(tmp_settings):
    from strata.api.results import has_result_files
    rid = _done_row("study", "key-st")
    assert not has_result_files({"id": rid, "kind": "study"})
    (tmp_settings / "results" / rid).mkdir(parents=True)
    (tmp_settings / "results" / rid / "result.json").write_text("{}")
    assert not has_result_files({"id": rid, "kind": "study"}), "a study's result is study.json"
    (tmp_settings / "results" / rid / "study.json").write_text("{}")
    assert has_result_files({"id": rid, "kind": "study"})
    assert not has_result_files({"id": "..", "kind": "backtest"})
