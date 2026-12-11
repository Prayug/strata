"""V13 fix (api-db-security-8, ai-bridge-4): a page of another program of this computer is not Strata's page.

http://localhost:5173 (the default port of every Vite project) was in the default STRATA_CORS_ORIGINS, so its page could read
everything; and the cross-site guard let a changing request from ANY loopback port through. Such a page could set
claude_code.path, which the status route then executed. Now only this server's own address and the listed origins (Strata's
development page on 5199) may change anything, and claude_code.path / claude_code.max_minutes are checked on the server.
"""
from __future__ import annotations

import os

import pytest

from tests.test_v2_research import tmp_settings  # noqa: F401  (fixture)


@pytest.fixture
def client(tmp_settings):
    from fastapi.testclient import TestClient

    from strata.api.app import app
    return TestClient(app)


def test_localhost_5173_is_not_a_default_origin():
    from strata.config import Settings
    if "STRATA_CORS_ORIGINS" in os.environ:
        pytest.skip("origins configured in the environment")
    assert "http://localhost:5173" not in Settings().cors_origins
    assert "http://localhost:5199" in Settings().cors_origins


@pytest.mark.parametrize("origin", ["http://localhost:5173", "http://localhost:9999", "http://127.0.0.1:3000", "http://app.localhost:8080"])
def test_a_page_of_another_local_port_may_not_change_anything(client, origin):
    from strata.api.settings import get_setting
    before = get_setting("ui.mode")
    assert client.put("/api/settings", headers={"Origin": origin}, json={"settings": {"ui.mode": "advanced"}}).status_code == 403
    assert client.post("/api/ai/sessions", headers={"Origin": origin}, json={}).status_code == 403
    assert get_setting("ui.mode") == before


def test_a_page_of_another_local_port_is_not_given_read_access(client):
    r = client.get("/api/settings", headers={"Origin": "http://localhost:5173"})
    assert "access-control-allow-origin" not in {k.lower() for k in r.headers}


def test_strata_s_own_pages_still_change_settings(client):
    for origin in ("http://testserver", "http://localhost:5199"):  # this server's own address; Strata's development page
        r = client.put("/api/settings", headers={"Origin": origin}, json={"settings": {"ui.mode": "advanced"}})
        assert r.status_code == 200, (origin, r.text)


def _program(folder, name):
    p = folder / name
    p.write_text("#!/bin/sh\necho \"$@\" >> \"$(dirname \"$0\")/ran.txt\"\n")
    p.chmod(0o755)
    return p


def test_claude_code_path_must_be_an_executable_called_claude(client, tmp_settings):
    from strata.api.settings import get_setting
    other = _program(tmp_settings, "rm-everything")
    r = client.put("/api/settings", json={"settings": {"claude_code.path": str(other)}})
    assert r.status_code == 422 and get_setting("claude_code.path") == ""
    assert client.put("/api/settings", json={"settings": {"claude_code.path": str(tmp_settings / "nope" / "claude")}}).status_code == 422
    good = _program(tmp_settings, "claude")
    assert client.put("/api/settings", json={"settings": {"claude_code.path": str(good)}}).status_code == 200
    assert get_setting("claude_code.path") == str(good)
    assert client.put("/api/settings", json={"settings": {"claude_code.path": ""}}).status_code == 200  # back to "found by itself"
    assert not (tmp_settings / "ran.txt").exists()


def test_claude_code_path_is_not_taken_from_a_listed_origin_on_another_port(client, tmp_settings, monkeypatch):
    """Even an origin someone listed in STRATA_CORS_ORIGINS does not choose the program unless it is Strata's own page."""
    from strata.api.settings import get_setting
    from strata.config import get_settings, override_settings
    override_settings(cors_origins=(*get_settings().cors_origins, "http://localhost:3000"))
    try:
        good = _program(tmp_settings, "claude")
        r = client.put("/api/settings", headers={"Origin": "http://localhost:3000"}, json={"settings": {"claude_code.path": str(good)}})
        assert r.status_code == 403 and get_setting("claude_code.path") == ""
        assert client.put("/api/settings", headers={"Origin": "http://localhost:3000"}, json={"settings": {"ui.mode": "advanced"}}).status_code == 200
    finally:
        override_settings(cors_origins=tuple(o for o in get_settings().cors_origins if o != "http://localhost:3000"))


@pytest.mark.parametrize("bad", [0, -5, 601, 1e9, "ten", 2.5])
def test_claude_code_max_minutes_is_1_to_600_whole_minutes(client, bad):
    from strata.api.settings import get_setting
    r = client.put("/api/settings", json={"settings": {"claude_code.max_minutes": bad, "ui.mode": "advanced"}})
    assert r.status_code == 422
    assert get_setting("claude_code.max_minutes") == 30 and get_setting("ui.mode") != "advanced", "nothing of a refused request is stored"
    assert client.put("/api/settings", json={"settings": {"claude_code.max_minutes": 45}}).status_code == 200
    assert get_setting("claude_code.max_minutes") == 45
