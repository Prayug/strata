"""V13 fix 9: the first listing of the research library after a start took about a second (every record's staleness facts, the
heads, the subtitles were worked out by that request). The serving engine now works them out once in a background thread right
after it first answered /api/health over a socket (strata.plan.library.warm, started by strata.api.app.health), into the same
memos a request fills. A request that arrives meanwhile waits for the warm-up instead of repeating its work; a warm-up that fails
leaves no memo behind and the request works everything out as before. No answer changes by a byte.

The records below are SYNTHETIC (made up for the test); they are not market data."""
from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from strata.plan import affected as AF
from strata.plan import library as L
from strata.plan import result as RS
from strata.plan import schema as S

CHANGE = {"type": "change", "from": {"type": "open", "day": 0}, "to": {"type": "close", "day": 0}, "unit": "percent"}
FIG = {"type": "statistics", "n": 3, "mean": 0.1, "median": 0.1, "std": 1.0, "min": -1.0, "max": 1.0,
       "percentiles": {"10": -1.0, "25": 0.0, "75": 0.5, "90": 1.0}, "share_positive": 0.6, "share_negative": 0.4,
       "share_zero": 0.0, "no_value": 0, "values": [["2019-01-02", 1.0], ["2019-01-03", -1.0]], "baseline": None}


def _write(root: Path, rid: str, engine: str | None = "6.0.0", created: str = "2026-12-11T00:00:00+00:00") -> None:
    plan = S.Study.model_validate({"symbol": "SPY", "measure": {"type": "statistics", "value": CHANGE}})
    rec = {"result_id": rid, "kind": "study", "status": "confirmed", "symbol": "SPY", "plan": RS.plan_json(plan),
           "headline": "SPY. A synthetic headline.", "figures": {"measure": FIG}, "more": [], "engine_version": engine,
           "sessions": {"first": "2019-01-02", "last": "2019-01-03"}, "_raw": {"first": {"measure": FIG, "selected": ["2019-01-02"]}},
           "created": created}
    head = {k: rec[k] for k in ("result_id", "kind", "status", "symbol", "headline", "created")} | {"question": f"q {rid}", "reading": "r"}
    (root / f"{rid}.json").write_text(json.dumps(rec))
    (root / f"{rid}.head.json").write_text(json.dumps(head))


IDS = ("aaaaaaaaaa01", "aaaaaaaaaa02", "aaaaaaaaaa03")


@pytest.fixture
def lib(tmp_path, monkeypatch):
    root = tmp_path / "plan_results"
    root.mkdir()
    for i, rid in enumerate(IDS):
        _write(root, rid, created=f"2026-12-1{i}T00:00:00+00:00")
    monkeypatch.setattr(L, "results_dir", lambda: root)
    L.clear_cache()
    L._subs.clear()
    yield root
    L.clear_cache()
    L._subs.clear()


def _body(fn) -> str:
    return json.dumps(fn(), sort_keys=False, default=str)


def _cold(fn) -> str:
    """The answer worked out from nothing, as the first request after a start did before fix 9."""
    L.clear_cache()
    L._subs.clear()
    out = _body(fn)
    L.clear_cache()
    L._subs.clear()
    return out


def _counting(monkeypatch, delay: float = 0.0, started: threading.Event | None = None) -> dict:
    """AF.corrections (what a record's staleness facts are worked out with; engine_reasons until V14), counted per result (and slowed by `delay` seconds, `started` set at its first call)."""
    real, n = AF.corrections, {}

    def slow(rec, store=None):
        n[rec.get("result_id")] = n.get(rec.get("result_id"), 0) + 1
        if started is not None:
            started.set()
        time.sleep(delay)
        return real(rec, store)
    monkeypatch.setattr(AF, "corrections", slow)
    return n


def test_the_warm_up_fills_the_memos_a_request_fills_and_every_answer_is_the_same(lib):
    listing = _cold(lambda: L.entries(None, None, 200, 0))
    view = _cold(lambda: L.result_view(IDS[1]))
    assert '"reasons"' in listing, "the synthetic records are of an older engine: the listing says they are out of date"
    assert L.warm() is True
    assert {Path(k).name for k in AF._kept} == {f"{r}.json" for r in IDS}, "every record's staleness facts are kept"
    assert _body(lambda: L.entries(None, None, 200, 0)) == listing
    assert _body(lambda: L.result_view(IDS[1])) == view
    for kind in ("study", "backtest", "result", "conversation"):
        assert _body(lambda: L.entries(None, kind, 500, 0)) == _cold(lambda: L.entries(None, kind, 500, 0))


def test_a_request_during_the_warm_up_waits_for_it_and_nothing_is_worked_out_twice(lib, monkeypatch):
    expected_list = _cold(lambda: L.entries(None, None, 200, 0))
    expected_view = _cold(lambda: L.result_view(IDS[0]))
    started = threading.Event()
    n = _counting(monkeypatch, delay=0.4, started=started)
    t = L.start_warm()
    assert t is not None and t.daemon and t.name == "strata-library-warm"
    assert started.wait(5), "the warm-up is working out the first record"
    assert L.start_warm() is None, "a second warm-up is not started beside the first"
    got: dict = {}

    def ask(key, fn):
        got[key] = (_body(fn), time.monotonic())
    asks = [threading.Thread(target=ask, args=("list", lambda: L.entries(None, None, 200, 0))),
            threading.Thread(target=ask, args=("view", lambda: L.result_view(IDS[0])))]
    for a in asks:
        a.start()
    t.join(30)
    done = time.monotonic()
    for a in asks:
        a.join(30)
    assert not t.is_alive()
    assert got["list"][0] == expected_list and got["view"][0] == expected_view
    assert got["list"][1] >= done - 0.05 and got["view"][1] >= done - 0.05, "both requests answered after the warm-up ended"
    assert n == {r: 1 for r in IDS}, f"each record's facts were worked out once, by the warm-up: {n}"
    assert L._warm["thread"] is None


def test_a_warm_up_that_fails_leaves_no_memo_and_a_request_works_it_out_as_before(lib, monkeypatch):
    expected = _cold(lambda: L.entries(None, None, 200, 0))
    real = L._db_entries
    monkeypatch.setattr(L, "_db_entries", lambda: (_ for _ in ()).throw(RuntimeError("the database went away")))
    failed = L._warm["failed"]
    assert L.warm() is False
    assert L._warm["failed"] == failed + 1 and L._warm["thread"] is None
    assert not AF._kept and not L._heads and not L._records, "nothing the failed warm-up worked out is left behind"
    monkeypatch.setattr(L, "_db_entries", real)
    n = _counting(monkeypatch)
    assert _body(lambda: L.entries(None, None, 200, 0)) == expected
    assert n == {r: 1 for r in IDS}, "the request worked everything out itself"


def test_a_failing_warm_up_in_its_thread_stops_nothing(lib, monkeypatch):
    monkeypatch.setattr(L, "_all", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    t = L.start_warm()
    t.join(10)
    assert not t.is_alive() and L._warm["thread"] is None
    L._await_warm(0.01)  # returns at once: nobody is warming


def test_a_result_stored_after_the_warm_up_is_listed_with_its_out_of_date_state(lib):
    assert L.warm() is True
    _write(lib, "bbbbbbbbbb01", engine="6.0.0", created="2026-12-20T00:00:00+00:00")
    _write(lib, "bbbbbbbbbb02", engine=None, created="2026-12-21T00:00:00+00:00")
    got = L.entries(None, None, 200, 0)
    by = {e["ref"]: e for e in got["entries"]}
    assert by["result:bbbbbbbbbb01"]["stale"]["engine"] == "6.0.0" and by["result:bbbbbbbbbb01"]["stale"]["reasons"]
    assert by["result:bbbbbbbbbb02"]["stale"]["engine"] is None and by["result:bbbbbbbbbb02"]["stale"]["reasons"][0] == AF.NOT_RECORDED
    assert json.dumps(got, default=str) == _cold(lambda: L.entries(None, None, 200, 0))
    # a record changed after the warm-up (another size or time) is judged again, as before
    _write(lib, IDS[0], engine=AF.current(), created="2026-12-10T00:00:00+00:00")
    again = {e["ref"]: e for e in L.entries(None, None, 200, 0)["entries"]}
    assert again[f"result:{IDS[0]}"]["stale"] is None


def test_the_in_process_test_client_never_starts_the_warm_up(monkeypatch):
    from fastapi.testclient import TestClient

    from strata.api import app as A
    calls = []
    monkeypatch.setattr(L, "start_warm", lambda: calls.append(1))
    with TestClient(A.app) as c:
        assert A.library_warm["due"] is True
        assert c.get("/api/health").status_code == 200
        assert c.get("/api/health").status_code == 200
    assert calls == [] and A.library_warm["due"] is False, "stopped: nothing is due any more"


def test_the_first_health_answered_over_a_socket_starts_it_once_after_the_answer(monkeypatch):
    from fastapi import BackgroundTasks
    from starlette.requests import Request

    from strata.api import app as A
    calls = []
    monkeypatch.setattr(L, "start_warm", lambda: calls.append(1))
    monkeypatch.setitem(A.library_warm, "due", True)
    real = Request({"type": "http", "client": ("127.0.0.1", 50000), "server": ("127.0.0.1", 8765), "headers": []})
    bt = BackgroundTasks()
    body = A.health(real, bt)
    assert body["ok"] is True and calls == [], "nothing runs before the answer is sent"
    assert len(bt.tasks) == 1 and A.library_warm["due"] is False
    bt.tasks[0].func()
    assert calls == [1]
    bt2 = BackgroundTasks()
    A.health(real, bt2)
    assert not bt2.tasks, "only the first answer starts it"


def test_switched_off_or_in_standby_nothing_is_due(monkeypatch):
    from fastapi import BackgroundTasks
    from starlette.requests import Request

    from strata.api import app as A
    real = Request({"type": "http", "client": ("127.0.0.1", 50000), "server": ("127.0.0.1", 8765), "headers": []})
    monkeypatch.setitem(A.library_warm, "due", True)
    monkeypatch.setattr(A, "standby", True)
    bt = BackgroundTasks()
    A.health(real, bt)
    assert not bt.tasks and A.library_warm["due"] is True, "in standby the library is not read: it is warmed once this copy starts"
    from fastapi.testclient import TestClient
    monkeypatch.setattr(A, "standby", False)
    monkeypatch.setenv("STRATA_LIBRARY_WARM", "0")
    with TestClient(A.app):
        assert A.library_warm["due"] is False


def test_importing_the_application_or_the_library_starts_no_thread_and_a_warm_up_never_delays_the_exit(tmp_path):
    code = ("import threading, time\n"
            "import strata.api.app, strata.plan.library as L, strata.plan.affected as AF\n"
            "assert not [t for t in threading.enumerate() if t.name == 'strata-library-warm']\n"
            "real = AF.corrections\n"
            "AF.corrections = lambda rec, store=None: (time.sleep(30), real(rec, store))[1]\n"
            "import pathlib, json\n"
            f"root = pathlib.Path({str(tmp_path)!r})\n"
            "L.results_dir = lambda: root\n"
            "t = L.start_warm()\n"
            "time.sleep(0.5)\n"
            "assert t.is_alive() and t.daemon\n"
            "print('exiting', flush=True)\n")
    for rid in IDS:
        _write(tmp_path, rid)
    t0 = time.monotonic()
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60,
                       cwd=str(Path(__file__).resolve().parents[1]))
    assert r.returncode == 0, r.stderr
    assert "exiting" in r.stdout and time.monotonic() - t0 < 20, "the process ended without waiting for the 30-second warm-up"


def test_a_stop_ends_the_warm_up_after_the_record_it_is_on_and_leaves_no_memo(lib, monkeypatch):
    started = threading.Event()
    n = _counting(monkeypatch, delay=0.5, started=started)
    t = L.start_warm()
    assert started.wait(5)
    t0 = time.monotonic()
    L.stop_warm()
    t.join(10)
    assert not t.is_alive() and time.monotonic() - t0 < 1.0, "it ended after the record it was on, not after all of them"
    assert len(n) == 1, f"only the record it was on was worked out: {n}"
    assert not AF._kept and not L._heads and not L._subs and not L._facts_of_file
    assert L._warm["thread"] is None
    assert L.warm() is True, "the next warm-up (a later start) runs to its end"
    assert len(AF._kept) == len(IDS)


def test_the_lifespan_stop_asks_a_running_warm_up_to_end(monkeypatch):
    from fastapi.testclient import TestClient

    from strata.api import app as A
    asked = []
    monkeypatch.setattr(L, "stop_warm", lambda: asked.append(1))
    with TestClient(A.app):
        pass
    assert asked == [1]
