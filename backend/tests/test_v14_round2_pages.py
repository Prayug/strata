"""What the independent review of V14 found on the Library and on Lab findings, kept as tests: a filter looks through everything that is
saved and not only through the newest 500, and an option idea is not said to rest on years it was never tried on."""
from __future__ import annotations

import json

import pytest

from strata.api import lab_api
from strata.lab import protocol as P
from strata.plan import library as L
from tests.test_v12_lib_api import api  # noqa: F401  (the test client over a throw-away data folder)
from tests.test_v13_lab_app_api import _client, lab  # noqa: F401


@pytest.fixture()
def shelf(tmp_path, monkeypatch):
    """A Library of 40 results: 36 newer ones about SPY, made on a page, and four older ones, two about ES made by Claude Code."""
    monkeypatch.setenv("STRATA_DATA_DIR", str(tmp_path))
    root = tmp_path / "plan_results"
    root.mkdir()
    monkeypatch.setattr(L, "results_dir", lambda: root)
    monkeypatch.setattr(L, "db_path", lambda: tmp_path / "app.db")
    monkeypatch.setattr(L, "stale_of", lambda rid: {"level": "data", "reasons": ["The stored prices have grown."]} if rid.startswith("b") else None)
    for i in range(40):
        old = i >= 36
        rid = f"{'b' if i in (36, 37) else 'a'}{i:011x}"
        head = {"result_id": rid, "kind": "backtest", "status": "confirmed", "symbol": "ES" if old and i % 2 == 0 else "SPY", "question": f"synthetic {i}",
                "created": f"2026-{11 if old else 12}-{1 + i % 28:02d}T10:00:00+00:00", "headline": "synthetic",
                "origin": {"session": None, "via": "mcp" if old else "website", "by": None if old else "page", "uses": [], "consulted": [], "seq": 1}}
        (root / f"{rid}.json").write_text(json.dumps({**head, "plan": {}}))
        (root / f"{rid}.head.json").write_text(json.dumps(head))
    return root


def test_a_filter_of_the_library_looks_through_everything_that_is_saved(shelf):
    newest = L.entries(limit=10)
    assert newest["total"] == newest["found"] == 40 and {e["symbol"] for e in newest["entries"]} == {"SPY"}
    # what a filter offers is what the whole Library holds, the most frequent first, not what the first page of it happens to show
    assert newest["offers"]["symbols"] == ["SPY", "ES"] and newest["offers"]["states"] == ["current", "data"]
    es = L.entries(limit=10, symbol="ES")
    assert [e["symbol"] for e in es["entries"]] == ["ES", "ES"] and es["total"] == 2 and es["found"] == 40
    assert es["offers"] == newest["offers"], "a chosen filter does not take the other choices away"
    old = L.entries(limit=10, state="data")
    assert old["total"] == 2 and all(e["ref"].startswith("result:b") for e in old["entries"])
    assert newest["offers"]["makers"] == ["website", "claude_code"]
    assert L.entries(limit=10, by="claude_code")["total"] == 4 and L.entries(limit=10, by="claude_code", symbol="ES", state="data")["total"] == 1
    assert L.entries(symbol="IWM") == {"entries": [], "total": 0, "found": 40, "offers": newest["offers"], "groups": [], "earlier_looks": 0}
    # the groups are those of what was found
    assert {g["id"] for g in es["groups"]} == {e["group"] for e in es["entries"]}


def test_the_search_and_the_kind_come_before_what_a_filter_offers(shelf):
    got = L.entries(q="synthetic 36")
    assert got["total"] == 1 and got["offers"]["symbols"] == ["ES"]
    assert L.entries(kind="study")["offers"] == {"symbols": [], "makers": [], "states": []}


def test_the_route_takes_the_filters(api, monkeypatch):  # noqa: F811
    asked = {}
    monkeypatch.setattr(L, "entries", lambda *a, **k: asked.update(k) or {"entries": []})
    assert api.get("/api/lib/entries", params={"q": "x", "symbol": "ES", "by": "page", "state": "data", "limit": 5000}).status_code == 200
    assert asked == {"symbol": "ES", "by": "page", "state": "data", "recent": False, "beside": None}


def test_option_ideas_are_told_the_years_they_were_really_tried_on(monkeypatch, lab):  # noqa: F811
    # the lab's protocol has periods of its own for options: one year to choose on and the year after it, not 2016 to 2024
    c = _client(monkeypatch, lab)
    before = c.get("/api/lab/summary").json()
    assert before["option_ideas"] == 0
    assert before["option_years"] == {k: [str(a), str(b)] for k, (a, b) in P.SPLITS["options"].items()}
    assert before["option_years"]["development"] != before["years"]["development"]
    real = lab_api._listing_of
    monkeypatch.setattr(lab_api, "_listing_of", lambda *a, **k: (lambda got: {**got, "findings": [{**f, "unit": "usd"} if i == 0 else f for i, f in enumerate(got["findings"])]})(real(*a, **k)))
    assert lab_api.summary(lab)["option_ideas"] == 1
