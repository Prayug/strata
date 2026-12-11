"""V13 final walk D1: in an offline copy (STRATA_OFFLINE=1), Data > Readiness > "Re-check without a key" sent four real requests to
data.alpaca.markets and paper-api.alpaca.markets. In offline mode the access check sends nothing, saves nothing over the last report,
and the report the page reads says why it was not checked. (The whole suite runs with STRATA_OFFLINE=1; conftest.py sets it.)"""
import json

import pytest

from strata.api import tasks
from strata.data.providers import access as A
from strata.data.providers import sources as S


@pytest.fixture
def no_network(monkeypatch):
    sent: list[str] = []

    def refuse(*a, **k):
        sent.append("client")
        raise AssertionError("a request was about to leave the computer in offline mode")

    monkeypatch.setattr(S, "_client", refuse)
    monkeypatch.setattr(A, "probe", lambda *a, **k: refuse())
    return sent


def test_the_access_job_sends_no_request_in_offline_mode(monkeypatch, no_network):
    monkeypatch.setenv("STRATA_OFFLINE", "1")
    out = tasks.execute("t-offline", "alpaca_access", {"symbol": "SPY"}, lambda *a: None, lambda: False)
    assert no_network == []
    assert out["status"] == "offline" and out["requests"] == 0 and out["verified"] is False
    assert "offline mode" in out["summary"][0]


def test_the_access_job_keeps_the_last_report_made_online(monkeypatch, no_network, tmp_path):
    from strata.config import get_settings
    d = get_settings().data_dir / "access"
    d.mkdir(parents=True, exist_ok=True)
    before = {"provider": "alpaca", "symbol": "SPY", "status": "ran", "verified": True, "summary": ["an earlier report"], "requests": [], "matrix": []}
    (d / "alpaca.json").write_text(json.dumps(before))
    monkeypatch.setenv("STRATA_OFFLINE", "1")
    tasks.execute("t-offline-2", "alpaca_access", {"symbol": "SPY"}, lambda *a: None, lambda: False)
    assert json.loads((d / "alpaca.json").read_text()) == before


def test_the_readiness_report_says_it_was_not_checked_because_strata_is_offline(monkeypatch, no_network):
    from strata.api import v6_api
    monkeypatch.setattr(A, "saved", lambda provider="alpaca": None)
    monkeypatch.setenv("STRATA_OFFLINE", "1")
    rep = json.loads(v6_api.alpaca_access_report().body)
    assert rep["offline"] is True and rep["status"] == "offline"
    assert rep["summary"][0] == A.OFFLINE_SUMMARY
    monkeypatch.delenv("STRATA_OFFLINE")
    rep = json.loads(v6_api.alpaca_access_report().body)
    assert "offline" not in rep and rep["status"] != "offline"
