"""V13 fix9 (the final walk, w9results): an older run whose own page says it may be out of date carries `stale` in the Library
(contract C-D), and a result made from a page is grouped with the result it was run again from, never by the browser's session.

SYNTHETIC: made-up run files and Library entries; no market data is involved."""
from __future__ import annotations

import json

import pytest

from strata.plan import library as L


@pytest.fixture
def data(tmp_path):
    from strata.api import db
    from strata.config import get_settings, override_settings
    old = get_settings().data_dir
    override_settings(data_dir=tmp_path)
    db.init_db()
    getattr(L, "_run_stale_memo", {}).clear()
    yield tmp_path
    override_settings(data_dir=old)
    getattr(L, "_run_stale_memo", {}).clear()


def _run(root, rid: str, result: dict) -> None:
    import sqlite3
    (root / "results" / rid).mkdir(parents=True, exist_ok=True)
    (root / "results" / rid / "result.json").write_text(json.dumps(result))
    from strata.config import get_settings
    con = sqlite3.connect(get_settings().db_path)
    con.execute("INSERT INTO runs (id, kind, status, name, summary, created_at) VALUES (?, 'backtest', 'done', ?, '{}', ?)",
                (rid, f"run {rid}", "2026-01-02T10:00:00"))
    con.commit()
    con.close()


def test_an_older_run_whose_page_says_it_may_be_out_of_date_carries_stale_in_the_library_and_a_current_one_does_not(data):
    from strata.api.results import load_result
    from strata.plan.affected import current
    # SYNTHETIC: a buy-and-hold figure of an engine before 7.2.1 (its page has a notice), one of the current engine (no notice), and one of
    # 7.2.1, which no correction touches: V14 (A13) names its engine in one line, with the weakest level
    _run(data, "aaaaaaaaaaaa", {"meta": {"engine_version": "7.1.0"}, "metrics": {"benchmark_return": 0.05}})
    _run(data, "bbbbbbbbbbbb", {"meta": {"engine_version": current()}, "metrics": {"benchmark_return": 0.05}})
    _run(data, "dddddddddddd", {"meta": {"engine_version": "7.2.1"}, "metrics": {"benchmark_return": 0.05}})
    got = {e["_id"]: e for e in L._db_entries() if e["kind"] == "run"}
    page = load_result("aaaaaaaaaaaa")["notices"]
    assert page and got["aaaaaaaaaaaa"]["stale"]["level"] == "affected" and got["aaaaaaaaaaaa"]["stale"]["reasons"] == page
    assert load_result("bbbbbbbbbbbb")["notices"] == [] and got["bbbbbbbbbbbb"]["stale"] is None
    assert got["dddddddddddd"]["stale"]["level"] == "older" and got["dddddddddddd"]["stale"]["reasons"] == load_result("dddddddddddd")["notices"]
    assert len(load_result("dddddddddddd")["notices"]) == 1
    listed = {e["ref"]: e for e in L.entries(kind="run")["entries"]}
    assert listed["run:aaaaaaaaaaaa"]["stale"]["reasons"] == page and listed["run:bbbbbbbbbbbb"]["stale"] is None


def test_an_older_run_with_no_stored_result_has_no_stale(data):
    import sqlite3
    from strata.config import get_settings
    con = sqlite3.connect(get_settings().db_path)
    con.execute("INSERT INTO runs (id, kind, status, name, summary, created_at) VALUES ('cccccccccccc', 'study', 'done', 'x', '{}', '2026-01-02')")
    con.commit()
    con.close()
    assert [e["stale"] for e in L._db_entries() if e["kind"] == "run"] == [None]


def _entry(rid: str, created: str, origin: dict | None = None, again: str | None = None, title: str = "") -> dict:
    return {"ref": f"result:{rid}", "kind": "study", "title": title or f"result {rid}", "headline": "", "symbol": "SPY", "status": "confirmed",
            "created": created, "source": "website", "source_label": "", "href": f"/r/{rid}", "group": "", "seq": None, "uses": [],
            "consulted": [], "_reading": "", "_id": rid, "_origin": origin, "_again": again}


def test_results_made_from_a_page_are_grouped_with_the_result_they_were_run_again_from_not_by_the_browser_session():
    page = {"by": "page", "session": "browser1"}
    items = [
        _entry("000000000001", "2026-12-01T10:00:00", title="Strategy A, gross"),                       # no origin: grouped by time
        _entry("000000000002", "2026-12-11T09:00:00", page, again="000000000001", title="Strategy A (changed)"),
        _entry("000000000003", "2026-12-11T09:05:00", page, again="000000000002", title="Strategy A (changed again)"),
        _entry("000000000004", "2026-12-11T09:10:00", page, title="An unrelated SPY study"),            # run from a page, no parent
        _entry("000000000005", "2026-12-10T09:00:00", {"conversation": "conv1"}, title="Asked in a conversation"),
        _entry("000000000006", "2026-12-11T09:15:00", page, again="000000000005", title="Asked in a conversation (changed)"),
    ]
    groups = {g["id"]: g for g in L._group_all(items)}
    g = {e["_id"]: e["group"] for e in items}
    assert g["000000000002"] == g["000000000003"] == "r000000000001", "a chain of page results goes under the result it started from"
    assert g["000000000001"].startswith("t") and groups[g["000000000001"]]["count"] == 1, "the time group is not stretched by page results"
    assert g["000000000004"] == "r000000000004" and groups["r000000000004"]["count"] == 1, "an unrelated page result stands alone"
    assert g["000000000006"] == g["000000000005"] == "cconv1", "a page result goes with the conversation its parent came from"
    assert groups["r000000000001"]["note"] == "Made by you, from a page of this website."
    assert all(L.GROUP_ID.match(gid) for gid in groups)
