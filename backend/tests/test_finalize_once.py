"""Finished runs are turned into result messages once, however many requests ask at the same moment.

A page asks the server to finalize a notebook about once a second while a run is in flight. On a busy machine the answer
takes longer than that, a second request arrives while the first is still writing, and both used to find the same finished
run "not yet turned into a result": the notebook then showed the result twice (seen in the browser tests under load)."""
from __future__ import annotations

import threading
import time

from strata.ai import agent as A


def test_two_requests_for_one_notebook_never_finalize_at_the_same_time(monkeypatch):
    inside, overlaps, calls = [], [], []
    guard = threading.Lock()

    def slow(self, sid):
        with guard:
            if sid in inside:
                overlaps.append(sid)
            inside.append(sid)
        time.sleep(0.05)
        with guard:
            inside.remove(sid)
            calls.append(sid)
        return []
    monkeypatch.setattr(A.Agent, "_finalize", slow)
    agents = [A.Agent(jobs=None, store=object(), llm_factory=lambda: (None, None)) for _ in range(6)]  # one per request, as the API makes them
    threads = [threading.Thread(target=a.finalize, args=("nb-1",)) for a in agents]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(calls) == 6 and overlaps == []


def test_two_notebooks_do_not_wait_for_each_other(monkeypatch):
    started = {"a": threading.Event(), "b": threading.Event()}
    release = threading.Event()

    def held(self, sid):
        started[sid].set()
        assert release.wait(5)
        return []
    monkeypatch.setattr(A.Agent, "_finalize", held)
    mk = lambda: A.Agent(jobs=None, store=object(), llm_factory=lambda: (None, None))  # noqa: E731
    ta, tb = threading.Thread(target=mk().finalize, args=("a",)), threading.Thread(target=mk().finalize, args=("b",))
    ta.start()
    tb.start()
    assert started["a"].wait(5) and started["b"].wait(5), "the second notebook waited for the first one's lock"
    release.set()
    ta.join()
    tb.join()
    assert A._finalize_lock("a") is A._finalize_lock("a") and A._finalize_lock("a") is not A._finalize_lock("b")
