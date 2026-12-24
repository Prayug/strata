"""V12: the routes of the Claude Code conversation (strata.api.ask_api).

Like tests/test_v12_claude_code.py these check the plumbing only, with a stand-in script named in claude_code.path in place of
the claude program. They are not evidence that the integration with the real Claude Code works.
"""
from __future__ import annotations

import json
import time

import pytest
from fastapi.testclient import TestClient

from strata.ai import claude_code as CC
from tests.test_v12_claude_code import FINAL, RID_B1, RID_B2, RID_STUDY, cc, configure, seen  # noqa: F401  (cc is a fixture)
from tests.test_v2_research import tmp_settings  # noqa: F401  (fixture)


@pytest.fixture
def client(cc):  # noqa: F811
    from strata.api.app import app
    return TestClient(app)


def _done(client, sid: str, seconds: float = 30.0) -> dict:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        c = client.get(f"/api/ask/{sid}").json()
        if not c["running"]:
            return c
        time.sleep(0.05)
    raise AssertionError("the turn did not finish")


def _events(client, sid: str) -> list[dict]:
    out = []
    with client.stream("GET", f"/api/ask/{sid}/stream") as r:
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
        for line in r.iter_lines():
            if line.startswith("data: "):
                out.append(json.loads(line[6:]))
    return out


def test_status_says_what_is_found_and_whether_it_is_chosen(client, cc):  # noqa: F811
    client.put("/api/settings", json={"settings": {"ai.engine": "auto"}})
    s = client.get("/api/ask/status").json()
    assert set(s) == {"engine", "claude_code", "chosen", "sign_in_here", "otherwise"} and s["chosen"] is False
    assert s["otherwise"] == {"kind": "built_in", "name": "Strata's own reader", "paid": False}  # V14: who answers when it is not Claude Code
    assert s["claude_code"]["found"] and s["claude_code"]["ready"] and s["claude_code"]["version"] == "9.9.9 (Stand-in)"
    client.put("/api/settings", json={"settings": {"ai.engine": "claude_code"}})
    assert client.get("/api/ask/status").json()["chosen"] is True and client.get("/api/ask/status").json()["otherwise"] is None
    settings = client.get("/api/settings").json()["settings"]
    assert settings["claude_code.model"] == "opus" and settings["claude_code.effort"] == "" and settings["claude_code.max_minutes"] == 30
    assert "example.com" not in client.get("/api/ask/status").text


def test_a_question_is_answered_streamed_and_kept(client, cc):  # noqa: F811
    r = client.post("/api/ask", json={"text": "Does the first candle predict the session?", "conversation": None})
    assert r.status_code == 200
    sid, n = r.json()["conversation"], r.json()["turn"]
    assert n == 1
    evs = _events(client, sid)
    kinds = [e["type"] for e in evs]
    assert kinds[0] == "start" and kinds[-1] == "done" and {"text", "step", "result"} <= set(kinds)
    assert [e["result_id"] for e in evs if e["type"] == "result"] == [RID_STUDY, RID_B1, RID_B2]
    final = evs[-1]["turn"]
    assert final["status"] == "done" and final["text"] == FINAL and final["figures_check"]["not_found"] == ["77.7%"]
    assert not any(k.startswith("_") for k in final)
    c = client.get(f"/api/ask/{sid}").json()
    assert set(c) == {"id", "title", "created", "running", "turns"} and c["title"] == "Does the first candle predict the session?"
    assert set(c["turns"][0]) == {"n", "question", "status", "text", "steps", "results", "error", "figures_check", "seconds", "started",
                                  "model", "usage", "rests_on", "changes", "labels", "figures_rule"}  # V14: the last four
    use = [e for e in evs if e["type"] == "usage"]
    assert len(use) == 1 and use[0]["windows"][0]["percent"] == 42 and c["turns"][0]["usage"]["status"] == "allowed_warning"
    assert c["turns"][0]["results"] == [RID_STUDY, RID_B1, RID_B2]
    # a page that connects after the turn finished gets the whole turn again and the stream ends
    assert [e["type"] for e in _events(client, sid)] == kinds
    r2 = client.post("/api/ask", json={"text": "And with costs?", "conversation": sid})
    assert r2.json() == {"conversation": sid, "turn": 2}
    assert len(_done(client, sid)["turns"]) == 2


def test_a_second_question_while_one_runs_is_refused_and_stop_ends_it(client, cc):  # noqa: F811
    configure(cc, mode="slow")
    sid = client.post("/api/ask", json={"text": "slow one"}).json()["conversation"]
    r = client.post("/api/ask", json={"text": "another", "conversation": sid})
    assert r.status_code == 409 and "still being written" in r.json()["detail"]
    end = time.monotonic() + 10
    while not any(e["type"] == "text" for e in CC.events_since(sid, 0)[0]) and time.monotonic() < end:
        time.sleep(0.05)
    assert client.get(f"/api/ask/{sid}").json()["running"] is True
    assert client.get(f"/api/ask/{sid}").json()["turns"][0]["text"] == "Working", "the running turn is read from memory"
    assert client.post(f"/api/ask/{sid}/stop").json() == {"stopped": True}
    evs = _events(client, sid)
    assert [e["type"] for e in evs][-2:] == ["error", "done"] and evs[-1]["turn"]["status"] == "stopped"
    assert client.post(f"/api/ask/{sid}/stop").json() == {"stopped": False}


def test_unknown_or_older_sessions_are_not_conversations(client):
    from strata.api import db
    nb = db.create_session("older notebook", {"exec_mode": "quick"})
    for sid in ("abcdefabcdef", nb["id"]):
        assert client.get(f"/api/ask/{sid}").status_code == 404
        assert client.get(f"/api/ask/{sid}/stream").status_code == 404
        assert client.post(f"/api/ask/{sid}/stop").status_code == 404
        assert client.post("/api/ask", json={"text": "q", "conversation": sid}).status_code == 404
    assert client.post("/api/ask", json={"text": "  "}).status_code == 422


def test_every_ask_route_refuses_another_machine_without_the_token(client, monkeypatch):
    from strata.api.app import app
    monkeypatch.delenv("STRATA_API_TOKEN", raising=False)
    remote = TestClient(app, client=("203.0.113.9", 50000))
    assert remote.get("/api/ask/status").status_code == 403
    assert remote.post("/api/ask", json={"text": "q"}).status_code == 403
    assert remote.get("/api/ask/abcdefabcdef").status_code == 403
    assert remote.get("/api/ask/abcdefabcdef/stream").status_code == 403
    assert remote.post("/api/ask/abcdefabcdef/stop").status_code == 403
    local = TestClient(app, client=("127.0.0.1", 50000))
    assert local.get("/api/ask/status", headers={"host": "evil.example"}).status_code in (401, 403), "DNS rebinding"


def test_a_changing_request_sent_by_a_page_of_another_site_is_refused(client, cc):  # noqa: F811
    """A page of another website can have the browser POST here without asking first (no body, no special header). The
    browser names the page in Origin: such a request is refused before it does anything. This computer's own pages, a
    request with no Origin (a command line) and plain reads are served as before."""
    configure(cc, mode="slow")
    sid = client.post("/api/ask", json={"text": "slow"}).json()["conversation"]
    for origin in ("https://evil.example", "http://localhost.evil.example", "null"):
        r = client.post(f"/api/ask/{sid}/stop", headers={"Origin": origin})
        assert r.status_code == 403 and "another site" in r.json()["detail"], origin
        assert client.post("/api/plan/results/0123456789ab/fill", headers={"Origin": origin}).status_code == 403
        assert client.post("/api/ask", json={"text": "q"}, headers={"Origin": origin}).status_code == 403
    assert client.get(f"/api/ask/{sid}").json()["running"] is True, "nothing was stopped"
    assert client.get(f"/api/ask/{sid}", headers={"Origin": "https://evil.example"}).status_code == 200, "a read changes nothing (and the browser keeps the answer from that page)"
    # V13: "this computer's own pages" are this server's own address (Origin equal to Host) and the listed development page;
    # a page of this computer on another port is another program's and is refused (api-db-security-8)
    for origin, host in (("http://localhost:5199", None), ("http://127.0.0.1:8765", "127.0.0.1:8765"), ("http://testserver", None)):
        h = {"Origin": origin, **({"host": host} if host else {})}
        assert client.post("/api/plan/results/0123456789ab/fill", headers=h).status_code == 404, origin  # served: no such result
    for origin in ("http://127.0.0.1:8765", "http://[::1]:5199", "http://localhost:5173"):
        assert client.post("/api/plan/results/0123456789ab/fill", headers={"Origin": origin}).status_code == 403, origin
    assert client.post(f"/api/ask/{sid}/stop", headers={"Origin": "http://localhost:5199"}).json() == {"stopped": True}
    _done(client, sid)


def test_status_fresh_forgets_the_remembered_sign_in_answer(client, cc):  # noqa: F811
    """GET /api/ask/status?fresh=1 asks the program again. Stand-in plumbing only, not the integration."""
    assert client.get("/api/ask/status").json()["claude_code"]["signed_in"] is True
    configure(cc, logged_in=False)
    assert client.get("/api/ask/status").json()["claude_code"]["signed_in"] is True, "remembered for a minute"
    s = client.get("/api/ask/status?fresh=1").json()["claude_code"]
    assert s["signed_in"] is False and s["ready"] is False


def test_a_stopping_server_ends_the_stream_and_the_turn_reads_as_stopped(client, cc):  # noqa: F811
    """While a turn runs, the server says it is stopping: the program is ended and the turn is kept as stopped with a plain
    sentence. Stand-in plumbing only, not the integration."""
    from strata.api import shutdown
    configure(cc, mode="spawn")
    sid = client.post("/api/ask", json={"text": "slow one"}).json()["conversation"]
    end = time.monotonic() + 10
    while not any(e["type"] == "text" for e in CC.events_since(sid, 0)[0]) and time.monotonic() < end:
        time.sleep(0.05)
    shutdown.mark()
    t = _done(client, sid)["turns"][0]
    assert t["status"] == "stopped" and t["text"] == "Working"
    assert t["error"]["message"] + " " + t["error"]["what_to_do"] == "The server restarted while this was being answered. Ask again."
    assert client.post("/api/ask", json={"text": "another"}).status_code == 409
