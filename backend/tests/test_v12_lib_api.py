"""V12: the library routes (strata.api.lib_api) through the application, on hand-made records in a throw-away data folder.

What each route answers, the status of each refusal (404 unknown, 409 withheld, 422 a request that cannot be answered), and
that nothing in a request is used as a path. The calculations behind the answers are tested in test_v12_library.py.
"""
from __future__ import annotations

import asyncio
import json
import re

import pytest

from strata.plan import library as L
from tests.test_v12_library import backtest_record, make_market, save, study_record, three_trades, withheld_backtest, withheld_study


@pytest.fixture
def api(tmp_path):
    from fastapi.testclient import TestClient

    from strata.api import db
    from strata.config import get_settings, override_settings
    old = get_settings().data_dir
    override_settings(data_dir=tmp_path)
    db.init_db()
    L.clear_cache()
    make_market(tmp_path)
    root = tmp_path / "plan_results"
    save(root, backtest_record("aaaaaaaaaaa1", created="2026-12-07T20:00:00+00:00"))
    save(root, backtest_record("aaaaaaaaaaa2", trades=three_trades()[:2], created="2026-12-07T20:10:00+00:00", question="Only two"))
    save(root, study_record("bbbbbbbbbbb1", created="2026-12-07T20:20:00+00:00"))
    save(root, withheld_backtest("ccccccccccc1"))
    save(root, withheld_study("ccccccccccc2"))
    from strata.api import app as appmod
    yield TestClient(appmod.app)
    L.clear_cache()
    override_settings(data_dir=old)


def test_the_list_and_a_group(api):
    r = api.get("/api/lib/entries")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 5 and {e["kind"] for e in body["entries"]} == {"backtest", "study"} and body["groups"]
    assert api.get("/api/lib/entries", params={"q": "only two"}).json()["total"] == 1
    assert api.get("/api/lib/entries", params={"kind": "study", "limit": 1}).json()["total"] == 2
    gid = body["entries"][0]["group"]
    g = api.get(f"/api/lib/groups/{gid}").json()
    assert g["group"]["id"] == gid and len(g["entries"]) == g["group"]["count"]
    assert api.get("/api/lib/entries", params={"kind": "nonsense"}).status_code == 422
    assert api.get("/api/lib/entries", params={"limit": 0}).status_code == 422
    assert api.get("/api/lib/groups/xnothing").status_code == 404 and api.get("/api/lib/groups/tffffffffffff").status_code == 404


def test_a_result_view_through_the_route(api):
    r = api.get("/api/lib/results/aaaaaaaaaaa1")
    assert r.status_code == 200
    v = r.json()
    assert v["id"] == "aaaaaaaaaaa1" and v["backtest"]["equity"] and v["answer"]["lead"] and "_trades" not in r.text
    assert v["neighbours"]["group"]["how"] == "time"
    s = api.get("/api/lib/results/bbbbbbbbbbb1").json()
    assert s["study"]["measures"][0]["by_year"] and s["backtest"] is None


def test_an_unknown_or_malformed_id_is_a_404_and_never_a_path(api):
    for path in ("/api/lib/results/0123456789ab", "/api/lib/results/ABCDEFABCDEF", "/api/lib/results/..%2F..%2Fapp.db",
                 "/api/lib/results/0123456789ab/trades", "/api/lib/results/0123456789ab/sessions"):
        r = api.get(path)
        assert r.status_code == 404, path
        assert "detail" in r.json() and "/" not in r.json()["detail"].replace("0-9 and a-f", ""), r.json()


def test_a_withheld_result_is_shown_as_withheld_and_its_trades_sessions_and_comparison_are_refused_with_409(api):
    v = api.get("/api/lib/results/ccccccccccc1").json()
    assert v["status"] == "withheld" and v["backtest"] is None and v["unconfirmed"]["figures"]["trades"] == 9
    assert not re.search(r"\d", v["check"]["line"])
    for path in ("/api/lib/results/ccccccccccc1/trades", "/api/lib/results/ccccccccccc1/trades/1", "/api/lib/results/ccccccccccc2/sessions",
                 "/api/lib/compare?ids=aaaaaaaaaaa1,ccccccccccc1"):
        r = api.get(path)
        assert r.status_code == 409, path
        detail = r.json()["detail"]
        assert detail.endswith(".") and "withheld" in detail and not re.search(r"\d", detail)
    assert api.get("/api/lib/results/ccccccccccc2").json()["study"] is None


def test_trades_one_trade_and_sessions(api):
    t = api.get("/api/lib/results/aaaaaaaaaaa1/trades").json()
    assert t["total"] == 3 and t["rows"][0]["what"] == "486 call"
    one = api.get("/api/lib/results/aaaaaaaaaaa1/trades/1").json()
    assert len(one["underlying"]["bars"]) == 390 and one["contracts"][0]["bars"] and one["why"]["entered"] and one["why"]["exited"]
    assert api.get("/api/lib/results/aaaaaaaaaaa1/trades/99").status_code == 404
    assert api.get("/api/lib/results/aaaaaaaaaaa1/trades/x").status_code == 422
    assert api.get("/api/lib/results/bbbbbbbbbbb1/trades").status_code == 422
    s = api.get("/api/lib/results/bbbbbbbbbbb1/sessions", params={"outcome": "hit"}).json()
    assert s["total"] == 5 and {r["outcome"] for r in s["rows"]} == {"hit"}
    assert api.get("/api/lib/results/bbbbbbbbbbb1/sessions", params={"measure": 3}).status_code == 422
    assert api.get("/api/lib/results/aaaaaaaaaaa1/sessions").status_code == 422


def test_bars_of_a_session(api):
    b = api.get("/api/lib/bars", params={"symbol": "SPY", "date": "2024-02-01"}).json()
    assert len(b["bars"]) == 390 and b["previous_close"] == 482.88 and len(b["bars"][0]) == 6
    assert api.get("/api/lib/bars", params={"symbol": "IWM", "date": "2024-02-01"}).status_code == 404
    assert api.get("/api/lib/bars", params={"symbol": "../../etc", "date": "2024-02-01"}).status_code == 422
    assert api.get("/api/lib/bars", params={"symbol": "SPY", "date": "yesterday"}).status_code == 422


def test_the_comparison_route_with_and_without_other_costs(api):
    c = api.get("/api/lib/compare", params={"ids": "aaaaaaaaaaa1,aaaaaaaaaaa2"}).json()
    assert set(c["scopes"]) == {"full", "common"} and c["scopes"]["common"]["sessions"] == 2 and c["pairs"][0]["n"] == 2
    r = api.get("/api/lib/compare", params={"ids": "aaaaaaaaaaa1,aaaaaaaaaaa2", "commission": 0, "slippage_percent": 3}).json()
    assert all(i["recosted"] for i in r["items"])
    assert api.get("/api/lib/compare", params={"ids": "aaaaaaaaaaa1"}).status_code == 422
    assert api.get("/api/lib/compare", params={"ids": "aaaaaaaaaaa1,bbbbbbbbbbb1"}).status_code == 422
    assert api.get("/api/lib/compare", params={"ids": "aaaaaaaaaaa1,aaaaaaaaaaa2", "slippage_percent": -1}).status_code == 422
    assert api.get("/api/lib/compare", params={"ids": "aaaaaaaaaaa1,0123456789ab"}).status_code == 404


def test_every_library_route_only_reads(api):
    from strata.api.lib_api import router
    assert {m for r in router.routes for m in r.methods} == {"GET"}
    assert all(r.path.startswith("/api/lib/") for r in router.routes)


def test_the_stream_route_says_hello_and_ends_when_the_client_has_gone(api):
    from strata.api import lib_api

    class Gone:
        async def is_disconnected(self):
            return True

    async def run():
        resp = await lib_api.lib_stream(Gone())
        assert resp.media_type == "text/event-stream" and resp.headers["cache-control"] == "no-cache"
        return [chunk async for chunk in resp.body_iterator]
    chunks = asyncio.run(run())
    assert len(chunks) == 2 and chunks[0] == "retry: 1000\n\n" and json.loads(chunks[1][len("data: "):]) == {"type": "hello", "count": 5}


def test_the_cards_of_a_whole_group_in_one_request_and_one_card_alone(api):
    gid = api.get("/api/lib/results/bbbbbbbbbbb1").json()["neighbours"]["group"]["id"]
    r = api.get(f"/api/lib/groups/{gid}/cards")
    assert r.status_code == 200
    body = r.json()
    ids = [e["ref"].split(":", 1)[1] for e in body["entries"]]
    assert body["group"]["id"] == gid and body["group"]["title"] and body["group"]["note"] and set(body["cards"]) == set(ids)
    assert "offer" in body
    card = api.get("/api/lib/results/bbbbbbbbbbb1/card").json()
    assert card["id"] == "bbbbbbbbbbb1" and card["answer"]["figure"]["value"] and card == body["cards"].get("bbbbbbbbbbb1", card)
    w = api.get("/api/lib/results/ccccccccccc1/card").json()
    assert w["status"] == "withheld" and w["why"] and w["picture"] is None
    # what to compare of a set of results (the results of one answer): the same choice, asked by ids
    o = api.get("/api/lib/offer", params={"ids": ",".join(ids)})
    assert o.status_code == 200 and o.json() == {"offer": body["offer"]}
    assert api.get("/api/lib/offer").json() == {"offer": None}
    assert api.get("/api/lib/offer", params={"ids": "bbbbbbbbbbb1,not-an-id"}).status_code == 404
    assert api.get("/api/lib/groups/tffffffffffff/cards").status_code == 404
    assert api.get("/api/lib/results/..%2f..%2fetc/card").status_code == 404
