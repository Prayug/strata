"""V13 (found by the page engineer at 07:24): the page of a futures result in which nothing qualified answered 500.

`futures.web.result_page` called `tools.empty_lead` before the line that imports `tools` inside the same function, so the
name was a local that had no value yet. The record below is synthetic; no market data is read."""
from __future__ import annotations

import pytest


def _empty_study():
    return {"result_id": "cccccccccccc", "kind": "study", "asset_class": "future", "status": "empty", "symbol": "NQ", "check": {"agree": True},
            "headline": "On 0 qualifying dates the later window rose on n/a, mean change n/a points.",
            "trade_dates": {"in_period": 67, "used": 0}, "left_out": {"windows_overlap": 67}, "figures": {"dates": 0}, "notes": ["Data: synthetic."]}


def test_the_page_of_a_futures_result_in_which_nothing_qualified_is_built_and_leads_with_the_reason(monkeypatch):
    from strata.futures import tools as FT
    from strata.futures import web
    rec = _empty_study()
    monkeypatch.setattr(web, "_record", lambda rid: dict(rec))
    page = web.result_page("cccccccccccc")
    assert page["empty"] is True and page["empty_lead"] == FT.empty_lead(rec)
    assert page["status"] == "empty", "the record's own status is kept"
    assert "n/a" not in page["empty_lead"]


def test_a_withheld_futures_result_is_not_called_empty(monkeypatch):
    from strata.futures import web
    rec = {**_empty_study(), "status": "withheld", "check": {"agree": False}}
    monkeypatch.setattr(web, "_record", lambda rid: dict(rec))
    page = web.result_page("cccccccccccc")
    assert not page.get("empty") and page.get("unconfirmed_note")
