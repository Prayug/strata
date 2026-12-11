"""V13 fix (api-db-security-1): the local-only guard cannot be switched off by a header.

The guard skipped every check for `request.client.host == "testclient"` (Starlette's in-process test client). uvicorn's default
proxy-header support copies `X-Forwarded-For` from a loopback peer into that field, so a DNS-rebinding page (loopback peer,
Host evil.example) that sent `X-Forwarded-For: testclient` got the whole API. These tests go through a real uvicorn on a socket.
"""
from __future__ import annotations

import socket
import threading
import time

import httpx
import pytest

from tests.test_v2_research import tmp_settings  # noqa: F401  (fixture)


def _free_socket() -> socket.socket:
    for port in range(8870, 8900):  # the range this repository's checks use for servers of their own
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
            return s
        except OSError:
            s.close()
    pytest.skip("no free port in 8870-8899")


def _serve(proxy_headers: bool):
    import uvicorn

    from strata.api.app import app
    sock = _free_socket()
    cfg = uvicorn.Config(app, lifespan="off", log_level="warning", proxy_headers=proxy_headers)
    server = uvicorn.Server(cfg)
    t = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    t.start()
    for _ in range(200):
        if server.started:
            break
        time.sleep(0.02)
    return server, t, f"http://127.0.0.1:{sock.getsockname()[1]}"


@pytest.mark.parametrize("proxy_headers", [True, False], ids=["uvicorn-default-proxy-headers", "as-strata-serve-starts-it"])
def test_x_forwarded_for_testclient_does_not_open_the_api_to_a_rebinding_page(tmp_settings, monkeypatch, proxy_headers):
    monkeypatch.delenv("STRATA_API_TOKEN", raising=False)
    monkeypatch.delenv("STRATA_LOOPBACK_PUBLISHED", raising=False)
    server, t, base = _serve(proxy_headers)
    try:
        forged = {"host": "evil.example", "x-forwarded-for": "testclient"}
        with httpx.Client(base_url=base, timeout=10) as c:
            assert c.get("/api/settings", headers={"host": "evil.example"}).status_code == 403  # the control
            assert c.get("/api/settings", headers=forged).status_code == 403
            r = c.put("/api/settings", headers={**forged, "origin": "http://evil.example"}, json={"settings": {"ui.mode": "advanced"}})
            assert r.status_code == 403
            assert c.post("/api/research/sql", headers=forged, json={"sql": "select 1"}).status_code == 403
            # this computer's own page still works
            assert c.get("/api/settings", headers={"host": "localhost:8765"}).status_code == 200
    finally:
        server.should_exit = True
        t.join(10)
    from strata.api import settings
    assert settings.get_setting("ui.mode") != "advanced"


def test_strata_serve_starts_uvicorn_without_proxy_headers(monkeypatch, tmp_path):
    import argparse

    import uvicorn

    from strata import cli
    from strata.core import single
    seen = {}
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: seen.update(k))
    monkeypatch.setattr(single, "enabled", lambda: False)
    for k in ("STRATA_PUBLIC_URL", "STRATA_SERVE_PORT", "STRATA_SERVE_HOST", "STRATA_RELOAD"):
        monkeypatch.delenv(k, raising=False)
    cli.cmd_serve(argparse.Namespace(host="127.0.0.1", port=8899, reload=False, data_dir=None))
    assert seen.get("proxy_headers") is False


def test_the_in_process_test_client_is_known_by_its_scope_not_its_name():
    from starlette.requests import Request

    from strata.api import peer
    real = Request({"type": "http", "client": ("testclient", 50000), "server": ("testserver", 80), "headers": []})
    forged = Request({"type": "http", "client": ("testclient", 0), "server": ("127.0.0.1", 8765), "headers": []})
    assert peer.in_process(real) and peer.local_peer(real)
    assert not peer.in_process(forged) and not peer.local_peer(forged)
