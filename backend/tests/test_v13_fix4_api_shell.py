"""V13 fix round 4 (shell): what the Data page's provider box says when no Alpaca key is stored.

Simulated users r1 #341 and #344: a red "BLOCKED" alarm under the coverage table read as something broken to people who only
study stored prices. The key is optional; the server's sentence must say so, and still say that no key is stored."""
from __future__ import annotations

import pytest

from tests.test_v2_research import tmp_settings  # noqa: F401  (fixture)


@pytest.fixture
def no_alpaca_key(monkeypatch):
    from strata.data.providers import sources as S
    monkeypatch.setattr(S.Alpaca, "available", lambda self: (False, "no key (test)"))


def test_without_a_key_the_provider_box_says_optional_and_not_blocked(tmp_settings, no_alpaca_key, monkeypatch):
    from fastapi.testclient import TestClient

    from strata.api.app import app
    # What a copy that may reach its providers says. The suite itself runs in offline mode, and since the final walk an offline
    # copy says first that nothing was checked (tests/test_v13_fix9_shell_offline_access.py); reading the stored report sends nothing.
    from strata.data.providers import access as A
    monkeypatch.setattr(A, "offline", lambda: False)
    rep = TestClient(app).get("/api/data/access/alpaca").json()
    assert rep["key_stored"] is False and rep["verified"] is False
    said = " ".join(rep["summary"])
    assert "BLOCKED" not in said and "nothing about this account" not in said
    assert said.startswith("Optional, not set up: no Alpaca key is stored.")
    assert "works without one" in said and "download more history" in said
    # the steps to set one up are still given, and the machine-readable status is unchanged for the pages that read it
    assert rep["status"] == "blocked" and rep["needs"] == ["ALPACA_API_KEY", "ALPACA_API_SECRET"] and rep["how"]
