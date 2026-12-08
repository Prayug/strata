"""An open live-update stream must never keep the server from stopping or reloading.

Found on the owner's own machine while V12 was being built: one page with the library's event stream open kept the
development server's reload waiting for ever ("Waiting for connections to close"), so the site stopped answering. These
tests pin the three protections: the stream ends when the server says it is stopping, it ends by itself after a bounded
time, and the stopping flag is set by chaining onto the server's own signal handler.
"""
from __future__ import annotations

import asyncio
import json
import signal
import time

import pytest

from strata.api import shutdown
from strata.plan import library as L


def _collect(agen, limit: int = 50) -> list[str]:
    async def run():
        out = []
        async for chunk in agen:
            out.append(chunk)
            if len(out) >= limit:
                break
        return out
    return asyncio.run(run())


async def _never_gone() -> bool:
    return False


def test_the_library_stream_ends_when_the_server_is_stopping(tmp_path):
    calls = {"n": 0}

    def stopping() -> bool:
        calls["n"] += 1
        return calls["n"] > 3  # running for a moment, then asked to stop

    t0 = time.monotonic()
    chunks = _collect(L.stream_events(_never_gone, root=tmp_path, every=0.01, stopping=stopping, max_seconds=None))
    assert time.monotonic() - t0 < 2.0
    assert chunks[0].startswith("retry:")  # the page is told how soon to connect again
    assert json.loads(chunks[1].removeprefix("data: "))["type"] == "hello"


def test_the_library_stream_ends_by_itself_after_a_bounded_time(tmp_path):
    t0 = time.monotonic()
    chunks = _collect(L.stream_events(_never_gone, root=tmp_path, every=0.01, max_seconds=0.05))
    assert 0.04 <= time.monotonic() - t0 < 2.0
    assert len(chunks) == 2  # the retry line and the hello, nothing else happened


def test_the_library_stream_still_reports_a_new_result_before_it_ends(tmp_path):
    async def run():
        out = []
        agen = L.stream_events(_never_gone, root=tmp_path, every=0.01, max_seconds=1.0)
        async for chunk in agen:
            out.append(chunk)
            if len(out) == 2:
                (tmp_path / "0123456789ab.head.json").write_text(json.dumps(
                    {"result_id": "0123456789ab", "kind": "study", "created": "2026-12-07T00:00:00Z", "question": "q", "symbol": "SPY",
                     "status": "confirmed", "reading": "r", "headline": "h"}))
            if len(out) == 3:
                break
        return out
    chunks = asyncio.run(run())
    ev = json.loads(chunks[2].removeprefix("data: "))
    assert ev["type"] == "result" and ev["head"]["result_id"] == "0123456789ab"


def test_the_stopping_flag_is_set_by_chaining_onto_the_servers_own_signal_handler(monkeypatch):
    seen = []
    original = signal.getsignal(signal.SIGTERM)
    monkeypatch.setattr(shutdown, "_hooked", False)
    shutdown._stopping.clear()
    try:
        signal.signal(signal.SIGTERM, lambda signum, frame: seen.append(signum))  # what a server installs when it starts serving
        assert shutdown.hook() is True
        assert shutdown.stopping() is False
        signal.raise_signal(signal.SIGTERM)
        assert shutdown.stopping() is True       # the stream loops see this and return
        assert seen == [signal.SIGTERM]          # and the server's own handler still ran
    finally:
        signal.signal(signal.SIGTERM, original)
        signal.signal(signal.SIGINT, signal.default_int_handler)
        shutdown._stopping.clear()
        shutdown._hooked = False


def test_no_handler_is_touched_when_no_server_installed_one(monkeypatch):
    monkeypatch.setattr(shutdown, "_hooked", False)
    before = (signal.getsignal(signal.SIGINT), signal.getsignal(signal.SIGTERM))
    try:
        shutdown.hook()
        assert (signal.getsignal(signal.SIGINT), signal.getsignal(signal.SIGTERM)) == before
    finally:
        shutdown._hooked = False


def test_the_serve_command_limits_how_long_stopping_waits_for_open_connections():
    import inspect

    from strata import cli
    assert "timeout_graceful_shutdown" in inspect.getsource(cli.cmd_serve)


@pytest.mark.parametrize("module, name", [("strata.api.lib_api", "lib_stream"), ("strata.api.ask_api", "ask_stream")])
def test_every_endless_stream_route_looks_at_the_stopping_flag(module, name):
    import importlib
    import inspect
    src = inspect.getsource(getattr(importlib.import_module(module), name))
    assert "shutdown.hook()" in src and "shutdown.stopping" in src
