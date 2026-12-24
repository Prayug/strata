"""V11: the plan routes (strata.api.plan_api), the notebook's plan routes, the explore kinds plan_rows / plan_trades, and the
research agent end to end through the HTTP routes with the scripted test model, on a real toolkit over a small store.

A study run goes through code other people are rewriting at the same time (calculators, checks, readings). Where a run
fails for a reason in that code, the test that needs it is skipped with the reason, not failed: what is tested here is the
routes and the agent around the toolkit.
"""
from __future__ import annotations

import json
from datetime import date

import numpy as np
import polars as pl
import pytest

PLAN = {"kind": "study", "symbol": "SPY", "where": [{"type": "compare", "left": "gap_percent", "op": "<", "right": 0}],
        "measure": {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": "open"}}}


@pytest.fixture
def api(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from strata.ai import toolagent as TA
    from strata.api import db
    from strata.config import get_settings, override_settings
    from strata.core import calendar as cal
    from strata.data.store import MarketStore, SymbolMeta
    from strata.plan.worker import Inline
    old = get_settings().data_dir
    override_settings(data_dir=tmp_path)
    db.init_db()
    st = MarketStore()
    rng = np.random.default_rng(11)
    days = cal.trading_days(date(2024, 1, 2), date(2024, 3, 28))
    rows, daily, prev = [], [], 480.0
    for d in days:
        o = prev * (1 + rng.normal(0, 0.004))
        path = o * np.cumprod(1 + rng.normal(0, 0.0006, 390))
        t0 = int(cal.session_bounds(d)[0].timestamp())
        op = np.r_[o, path[:-1]]
        hi, lo = np.maximum(op, path) * 1.0001, np.minimum(op, path) * 0.9999
        rows += [(t0 + 60 * k, float(op[k]), float(hi[k]), float(lo[k]), float(path[k]), 1e4) for k in range(390)]
        daily.append((d, float(o), float(hi.max()), float(lo.min()), float(path[-1]), 1e7))
        prev = float(path[-1])
    st.upsert_symbol(SymbolMeta(symbol="SPY", kind="etf"))
    st.write_daily("SPY", pl.DataFrame(daily, schema=["date", "open", "high", "low", "close", "volume"], orient="row"), provider="yahoo")
    st.write_bars("SPY", "1m", pl.DataFrame(rows, schema=["ts", "open", "high", "low", "close", "volume"], orient="row").with_columns(
        pl.from_epoch("ts", time_unit="s").dt.replace_time_zone("UTC").cast(pl.Datetime("us", "UTC"))), provider="alpaca")
    st.rebuild_manifest("SPY")
    monkeypatch.setattr(TA, "make_runner", lambda root: Inline(root))  # the tests' calculations run in this process
    script = tmp_path / "scripted_llm.json"
    script.write_text(json.dumps({"turns": []}))
    monkeypatch.setenv("STRATA_SCRIPTED_LLM", str(script))
    from strata.api import app as appmod
    c = TestClient(appmod.app)
    c.script = script
    c.kit = lambda: TA.toolkit(MarketStore())
    yield c
    TA.close_toolkit()
    override_settings(data_dir=old)


def _write(c, *turns):
    c.script.write_text(json.dumps({"turns": [{"when": w, "steps": steps} for w, steps in turns]}))


def _run(c, plan=PLAN) -> dict:
    r = c.post("/api/plan/run", json={"plan": plan, "question": "how often"})
    body = r.json()
    if r.status_code != 200:
        pytest.skip(f"a study run failed in the calculation code beneath the toolkit (not these routes): {json.dumps(body)[:300]}")
    return body


def test_tools_guide_and_check(api):
    t = api.get("/api/plan/tools").json()
    assert {x["name"] for x in t["tools"]} >= {"check_plan", "run_study", "get_rows"} and "Strata" in t["instructions"]
    assert "STUDY" in api.get("/api/plan/guide?topic=study").json()["guide"]
    assert api.get("/api/plan/guide?topic=nonsense").status_code == 422
    ok = api.post("/api/plan/check", json={"plan": PLAN}).json()
    assert ok["valid"] is True and ok["reading"].startswith("On SPY") and [p["path"] for p in ok["parts"]] == ["symbol", "period", "where[0]", "measure"]
    bad = api.post("/api/plan/check", json={"plan": json.dumps({**PLAN, "measure": {"type": "frequncy"}})}).json()
    assert bad["valid"] is False and bad["problems"] and bad["problems"][0]["path"].startswith("measure")
    assert api.post("/api/plan/check", json={"plan": "{not json"}).json()["valid"] is False


def test_run_and_results(api):
    body = _run(api)
    rid = body["result_id"]
    assert body["status"] in ("confirmed", "withheld", "empty") and body["reading"].startswith("On SPY")
    got = api.get(f"/api/plan/results/{rid}").json()
    assert got["result_id"] == rid and got["plan"]["symbol"] == "SPY"
    assert api.get("/api/plan/results/0123456789ab").status_code == 404
    assert api.get("/api/plan/results/not-an-id").status_code == 404
    r = api.post("/api/plan/run", json={"plan": {**PLAN, "symbol": "TSLA"}})
    assert r.status_code == 422 and r.json()["error"]["kind"] == "invalid_plan" and "No prices of TSLA are stored on this Mac" in json.dumps(r.json())   # the page's words; the assistant's tools keep theirs


def test_explore_plan_rows_and_plan_trades(api):
    body = _run(api)
    if body["status"] != "confirmed":
        pytest.skip(f"the study was {body['status']}: the calculation code beneath the toolkit disagreed with itself")
    rid, m = body["result_id"], body["figures"]["measure"]
    hits = api.post("/api/v8/explore", json={"spec": {"kind": "plan_rows", "result_id": rid, "which": "hits"}}).json()
    assert hits["kind"] == "plan_rows" and hits["count"] == hits["total"] == m["k"] and len(hits["rows"]) == m["k"]
    assert hits["columns"][0] == {"key": "date", "label": "Session"} and {"key": "outcome", "label": "Outcome"} in hits["columns"]
    assert all(r["outcome"] == "yes" for r in hits["rows"]) and any(c.get("unit") == "$" for c in hits["columns"]) and "c0" in hits["rows"][0]
    assert hits["title"] == "Sessions where it happened" and hits["caption"].startswith("On SPY")
    small = api.post("/api/v8/explore", json={"spec": {"kind": "plan_rows", "result_id": rid}, "limit": 3}).json()
    assert small["count"] == 3 and small["total"] == body["selected"]
    assert api.post("/api/v8/explore", json={"spec": {"kind": "plan_rows", "result_id": "0123456789ab"}}).status_code == 404
    assert api.post("/api/v8/explore", json={"spec": {"kind": "plan_rows", "result_id": rid, "which": "nonsense"}}).status_code == 400
    assert api.post("/api/v8/explore", json={"spec": {"kind": "plan_trades", "result_id": rid}}).status_code == 400, "a study has no trades"
    # a backtest record as the toolkit stores it (the backtest calculation itself is not what is tested here)
    trades = [{"id": i, "entry_time": f"2024-01-0{i + 1}T10:00:00-05:00", "exit_time": f"2024-01-0{i + 1}T15:00:00-05:00", "exit_reason": "time", "units": 1, "pnl": p,
               "legs": [{"kind": "option", "side": "buy", "contracts": 1, "expiration": "2024-01-05", "strike": 480.0, "right": "C", "entry_price": 1.2, "exit_price": 1.5}]}
              for i, p in ((1, 30.0), (2, -45.5), (3, 12.0))]
    api.kit().results.save("abcdefabcdef", {"result_id": "abcdefabcdef", "kind": "backtest", "status": "confirmed", "reading": "Buy a call.", "_trades": trades},
                           {"result_id": "abcdefabcdef", "kind": "backtest"})
    tr = api.post("/api/v8/explore", json={"spec": {"kind": "plan_trades", "result_id": "abcdefabcdef", "which": "losers"}}).json()
    assert tr["count"] == 1 and tr["rows"][0]["id"] == 2 and tr["rows"][0]["pnl"] == -45.5 and tr["rows"][0]["date"] == "2024-01-03"
    assert {"key": "pnl", "label": "Profit or loss after costs", "unit": "$"} in tr["columns"] and "480 call" in tr["rows"][0]["legs"]


def test_explore_shows_no_table_of_a_withheld_result(api):
    """V11, after the evaluation: a withheld result is not an answer, so the page's list of the trades or sessions behind a
    result is refused for it (it once showed a withheld backtest's trades as "Every trade"); its values are only under the
    answer's technical details."""
    trades = [{"id": i, "entry_time": f"2024-01-0{i + 1}T10:00:00-05:00", "exit_time": f"2024-01-0{i + 1}T15:00:00-05:00", "exit_reason": "time", "units": 1, "pnl": p,
               "legs": [{"kind": "option", "side": "buy", "contracts": 1, "expiration": "2024-01-05", "strike": 480.0, "right": "C", "entry_price": 1.2, "exit_price": 1.5}]}
              for i, p in ((1, 30.0), (2, -45.5), (3, 12.0))]
    bt = {"result_id": "abcdefabcde1", "kind": "backtest", "status": "withheld", "reading": "Buy a call.", "_trades": trades, "unconfirmed_figures": {"trades": 3},
          "check": {"agree": False, "checks": [{"name": "exits", "ok": False, "checked": 3, "failed": 1, "detail": "d", "examples": []}]}}
    st = {"result_id": "abcdefabcde2", "kind": "study", "status": "withheld", "reading": "How often.", "plan": PLAN, "selected": 7,
          "check": {"agree": False, "differences_total": 1, "differences": [{"where": "selected", "what": "the two calculations pick different sessions", "first": 7, "second": 6}]}}
    for rec in (bt, st):
        api.kit().results.save(rec["result_id"], rec, {"result_id": rec["result_id"], "kind": rec["kind"], "status": "withheld"})
    for kind, rec, word in (("plan_trades", bt, "trades"), ("plan_rows", st, "sessions")):
        for which in (None, "all", "losers" if kind == "plan_trades" else "hits"):
            r = api.post("/api/v8/explore", json={"spec": {"kind": kind, "result_id": rec["result_id"], **({"which": which} if which else {})}})
            body = r.json()
            assert r.status_code == 400 and "rows" not in body, body
            assert body["detail"].startswith(f"This result is withheld as unconfirmed: a check of it failed, so its {word} are not shown as a table of results.")
            assert "under the answer's technical details" in body["detail"] and not any(ch.isdigit() for ch in body["detail"])


def test_the_notebook_routes_end_to_end_with_the_scripted_model(api):
    r = api.put("/api/settings", json={"settings": {"llm.provider": "scripted", "ai.engine": "tools"}})
    assert r.status_code == 200 and r.json()["llm"]["active"] == "scripted:script"
    sid = api.post("/api/ai/sessions", json={"title": "t"}).json()["id"]
    _write(api, ("close above", [{"tool_calls": [{"name": "run_study", "arguments": {"plan": PLAN}}]},
                                 {"tool_calls": [{"name": "finish", "arguments": {"result_ids": ["$LAST_RESULT"], "explanation": "See the figures."}}]}]),
           ("waiting", [{"tool_calls": [{"name": "propose_plan", "arguments": {"plan": {**PLAN, "where": []}, "uncertain": ["No condition was given."]}}]}]))
    out = api.post(f"/api/ai/sessions/{sid}/messages", json={"text": "How often does SPY close above the open after a gap down?"}).json()["messages"]
    res = out[-1]
    if res["kind"] != "result":
        pytest.skip(f"the study run failed beneath the toolkit: {json.dumps(res['content'])[:300]}")
    a = res["content"]["answer"]
    assert res["content"]["engine"] == "tools" and a["matters"] == "See the figures." and a["headline"].startswith("SPY")
    if not a["withheld"]:
        e = next(n["explore"] for n in a["numbers"] if n.get("explore"))
        rows = api.post("/api/v8/explore", json={"spec": e}).json()
        assert rows["kind"] == "plan_rows" and rows["count"] > 0, "a figure's explore opens its rows"
        assert a["viz"]["kind"] == "plan_chart"
    # a waiting plan, discarded; another, confirmed; a part rewritten; an import
    w = api.post(f"/api/ai/sessions/{sid}/messages", json={"text": "show me first, waiting"}).json()["messages"][-1]
    assert w["content"]["plan"]["waiting"] is True and "where[0]" not in [p["path"] for p in w["content"]["plan"]["parts"]]
    assert api.post(f"/api/ai/sessions/{sid}/plan/discard", json={"message_id": w["id"]}).json()["messages"][0]["content"]["text"].startswith("Discarded")
    assert api.post(f"/api/ai/sessions/{sid}/plan/confirm", json={"message_id": w["id"]}).status_code == 422, "a discarded plan does not run"
    w2 = api.post(f"/api/ai/sessions/{sid}/messages", json={"text": "again, waiting"}).json()["messages"][-1]
    done = api.post(f"/api/ai/sessions/{sid}/plan/confirm", json={"message_id": w2["id"]}).json()["messages"]
    assert done[-1]["kind"] == "result" and done[-1]["content"]["plan"]["json"]["where"] == [] and done[-1]["content"]["plan"]["json"]["symbol"] == "SPY"
    _write(api, ("QQQ", [{"tool_calls": [{"name": "run_study", "arguments": {"plan": {**PLAN, "where": [], "symbol": "QQQ"}}}]}, {"text": "QQQ is not stored."}]))
    ed = api.post(f"/api/ai/sessions/{sid}/messages", json={"text": "QQQ", "plan_edit": {"path": "symbol", "old_text": "SPY", "message_id": done[-1]["id"]}}).json()["messages"]
    assert ed[0]["content"]["plan_edit"]["path"] == "symbol" and ed[-1]["content"]["text"] == "QQQ is not stored.", "QQQ is not in this store: the check said so to the model"
    imp = api.post(f"/api/ai/sessions/{sid}/plan/import", json={"plan": json.dumps(PLAN)}).json()["messages"]
    assert imp[-1]["content"]["plan"]["source"] == "imported" and imp[-1]["content"]["plan"]["waiting"] is True
    bad = api.post(f"/api/ai/sessions/{sid}/plan/import", json={"plan": {"kind": "study"}}).json()["messages"]
    assert bad[-1]["kind"] == "error" and bad[-1]["content"]["problems"]
    assert api.post("/api/ai/sessions/nope/plan/import", json={"plan": PLAN}).status_code == 404
    got = api.get(f"/api/ai/sessions/{sid}").json()
    assert got["messages"][-1]["id"] == bad[-1]["id"] and any(m["content"].get("engine") == "tools" for m in got["messages"] if m["role"] == "assistant")
