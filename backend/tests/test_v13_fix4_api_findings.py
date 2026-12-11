"""V13 fix round (users r1 #107, #109): the knowledge base lists a finding a notebook recorded again (same configuration, statement,
grade and reasons) once, with how many times it was recorded; findings that differ in grade or reasons stay apart, each with its
own reasons. Synthetic findings in a throw-away data folder."""
from __future__ import annotations

import pytest


@pytest.fixture
def client(tmp_path):
    from fastapi.testclient import TestClient

    from strata.api import db
    from strata.config import get_settings, override_settings
    old = get_settings().data_dir
    override_settings(data_dir=tmp_path)
    db.init_db()
    from strata.api import app as appmod
    yield TestClient(appmod.app)
    override_settings(data_dir=old)


def _finding(evidence: str, why: str) -> dict:
    return {"kind": "pattern", "symbol": "SPY", "evidence": evidence, "why": [why], "fingerprint": "f" * 20,
            "statement": "SPY: synthetic finding, 58.9% of 197 sessions against 53.2%.", "numbers": {}, "config": {}, "tags": [],
            "period": ["1993-02-01", "2020-02-18"]}


def test_a_finding_recorded_again_is_listed_once_and_different_grades_stay_apart_with_their_reasons(client):
    from strata.research import memory as MEM
    for i in range(3):   # the same analysis recorded by three runs of one notebook
        MEM.record("sess1", f"run{i}", [_finding("suggestive", "distinguishable against matched sessions")])
    MEM.record("sess1", "run9", [_finding("not supported", "the difference is within what chance produces (p 0.107)")])
    out = client.get("/api/findings?limit=500").json()["findings"]
    assert sorted((f["evidence"], f["repeats"]) for f in out) == [("not supported", 1), ("suggestive", 3)]
    assert {f["evidence"]: f["why"] for f in out} == {"suggestive": ["distinguishable against matched sessions"],
                                                      "not supported": ["the difference is within what chance produces (p 0.107)"]}
