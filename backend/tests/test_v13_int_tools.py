"""V13 integration: futures plans, the account simulator and the research lab reached through the assistant's tools.

Every futures bar here is SYNTHETIC (built in the test, labelled synthetic in the store), not market data."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import polars as pl
import pytest

from strata.data.store import MarketStore
from strata.futures import providers
from strata.futures.store import FuturesStore
from strata.plan import guide as G
from strata.plan import jobs as J
from strata.plan import toolkit as T


def _bars(days: int = 12) -> pl.DataFrame:
    """SYNTHETIC 5-minute bars, 18:00 to 17:00 New York (EST, December 2026), a slow zig-zag so that stops and targets are reached."""
    rows, p = [], 20000.0
    start = datetime(2026, 11, 29, 23, 0, tzinfo=timezone.utc)  # 18:00 New York on Sunday 2026-11-29
    for d in range(days):
        day0 = start + timedelta(days=d)
        if day0.weekday() in (4, 5):  # no session opens on Friday or Saturday evening
            continue
        for i in range(23 * 12):
            t = day0 + timedelta(minutes=5 * i)
            step = 6.0 if (i // 18) % 2 == 0 else -5.5
            o, c = p, p + step
            rows.append({"ts": t, "open": o, "high": max(o, c) + 2.0, "low": min(o, c) - 2.0, "close": c, "volume": 100.0})
            p = c
    return pl.DataFrame(rows).with_columns(pl.col("ts").dt.cast_time_unit("us"))


BT = {"kind": "futures_backtest", "symbol": "NQ", "bar_minutes": 5, "entry": {"type": "at_time", "at": {"clock": "06:30", "zone": "America/Los_Angeles"}},
      "direction": "random", "seed": 1, "exits": {"stop": 20, "targets": [{"distance": 40}], "flat_at": "16:00"}, "size": {"contracts": 1}}
ST = {"kind": "futures_study", "symbol": "NQ", "bar_minutes": 5,
      "measure": {"type": "first_passage", "entries": {"type": "every", "minutes": 30, "window": "london"}, "target": 50, "stop": 25, "side": "both"}}
RULES = {"starting_balance": 50000, "profit_target": 3000, "drawdown": {"kind": "trailing_intraday", "amount": 2000}}


@pytest.fixture()
def tk(tmp_path):
    m = MarketStore(tmp_path / "market")
    FuturesStore(m).write_bars("synthetic", "NQZ2026", "5m", _bars(), root="NQ", asset_class="future", series_kind="contract", contract="NQZ2026",
                               expiration="2026-12-18", synthetic=True, adjustment="none")
    return T.Toolkit(store=m, results=tmp_path / "plan_results", db_path=tmp_path / "none.db", runs_dir=tmp_path / "runs")


def _ok(out: dict) -> dict:
    assert "error" not in out, out
    return out


def test_a_futures_study_and_backtest_go_through_the_same_tools_and_are_stored_and_listed(tk):
    s = _ok(tk.call("run_study", {"plan": ST, "question": "+50 before -25 in London"}))
    b = _ok(tk.call("run_backtest", {"plan": BT, "question": "random 06:30 entries"}))
    assert s["asset_class"] == b["asset_class"] == "future" and s["kind"] == "study" and b["kind"] == "backtest"
    assert b["status"] == "confirmed" and b["figures"]["trades"] > 0 and "synthetic" in b["reading"].lower()
    assert b["sample"].startswith("A short sample")  # a few synthetic days: the brief says it is a short sample
    listed = _ok(tk.call("list_research", {"kind": "result"}))["items"]
    assert {i["kind"] for i in listed} == {"futures study result", "futures backtest result"}
    assert _ok(tk.call("get_result", {"result_id": b["result_id"]}))["result_id"] == b["result_id"]
    assert _ok(tk.call("get_research", {"ref": f"result:{s['result_id']}"}))["asset_class"] == "future"
    trades = _ok(tk.call("get_trades", {"result_id": b["result_id"], "sort": "best", "limit": 2}))
    assert trades["total"] == b["figures"]["trades"] and len(trades["items"]) <= 2
    first = trades["items"][0]["id"]
    assert _ok(tk.call("get_trade", {"result_id": b["result_id"], "trade": first}))["trade"]["id"] == first
    assert _ok(tk.call("chart_data", {"result_id": b["result_id"]}))["type"] == "line"
    assert _ok(tk.call("get_rows", {"result_id": s["result_id"], "limit": 3}))["total"] > 0
    head = json.loads((tk.results.root / f"{b['result_id']}.head.json").read_text())
    assert head["asset_class"] == "future"


def test_a_futures_kind_sent_to_the_wrong_tool_is_refused_in_words(tk):
    e = tk.call("run_study", {"plan": BT})["error"]
    assert e["kind"] == "invalid_arguments" and "run it with run_backtest" in e["message"]
    e = tk.call("run_backtest", {"plan": ST})["error"]
    assert e["kind"] == "invalid_arguments" and "run it with run_study" in e["message"]
    batch = _ok(tk.call("run_backtests", {"plans": [ST, ST]}))
    assert all("run_backtests runs backtest plans only" in x["error"]["message"] for x in batch["results"])
    b = _ok(tk.call("run_backtest", {"plan": BT}))
    assert "get_trades" in tk.call("get_rows", {"result_id": b["result_id"]})["error"]["message"]
    s = _ok(tk.call("run_study", {"plan": ST}))
    assert "get_rows" in tk.call("get_trades", {"result_id": s["result_id"]})["error"]["message"]
    bad = tk.call("check_plan", {"plan": {**ST, "bar_minutes": 1440}})
    assert bad["valid"] is False and "daily bars" in bad["problems"][0]["message"]
    assert "futures_study" in tk.call("check_plan", {"plan": {"kind": "future"}})["problems"][0]["message"]


def test_check_plan_reads_a_futures_plan_and_names_the_tool_that_runs_it(tk):
    out = _ok(tk.call("check_plan", {"plan": BT}))
    assert out["valid"] and out["kind"] == "futures_backtest" and out["next"].endswith("run_backtest.")
    assert _ok(tk.call("check_plan", {"plan": ST}))["next"].endswith("run_study.")


def test_futures_backtests_are_compared_with_futures_backtests_only(tk):
    two = [BT, {**BT, "exits": {"stop": 20, "targets": [{"distance": 20}], "flat_at": "16:00"}}]
    batch = _ok(tk.call("run_backtests", {"plans": two, "labels": ["1:2", "1:1"]}))
    ids = [x["result_id"] for x in batch["results"]]
    assert all(ids) and "items" in batch["comparison"]
    cmp = _ok(tk.call("compare_results", {"result_ids": ids}))
    assert cmp["asset_class"] == "future" and len(cmp["items"]) == 2 and "common_trade_dates" in cmp


def test_the_account_tools_take_a_futures_backtest_with_its_per_bar_marks(tk):
    b = _ok(tk.call("run_backtest", {"plan": BT}))
    sim = _ok(tk.call("account_simulate", {"result_id": b["result_id"], "rules": RULES}))
    assert sim["input"]["source"] == f"stored futures backtest {b['result_id']}" and sim["level_of_detail"] == "marks"
    assert sim["input"]["sample"].startswith("A short sample")
    pr = _ok(tk.call("account_pass_rate", {"result_id": b["result_id"], "rules": RULES}))
    assert pr["starts"] > 0
    mc = _ok(tk.call("account_monte_carlo", {"result_id": b["result_id"], "rules": RULES, "n_sims": 50, "horizon_days": 10, "block_days": 2}))
    assert mc["simulated_accounts"] == 50
    assert b["result_id"] in tk._consulted  # an account tool reads a stored result: it is noted as consulted


def test_option_tools_never_take_futures_datasets_for_instruments_and_describe_data_lists_them_apart(tk):
    assert tk.store.stored_symbols() == set()  # hook P1: NQZ2026 is a futures dataset, not an ETF
    d = _ok(tk.call("describe_data", {}))
    assert d["instruments"] == [] and [i["root"] for i in d["futures"]["instruments"]][:1] in (["MNQ"], ["NQ"])
    nq = next(i for i in d["futures"]["instruments"] if i["root"] == "NQ")
    assert all(isinstance(line, str) for line in nq["series"]) and "[SYNTHETIC]" in nq["series"][0]
    # V13 fix4: the way to import is the Futures page's form (people use the application, not a terminal)
    assert any("import form at the bottom of the Futures page" in x for x in d["futures"]["data"]) and any("QQQ" in x for x in d["futures"]["data"])
    assert d["not_stored"][0] == "any other ticker, index, currency or crypto"


def test_plan_guide_has_a_futures_and_an_account_topic_that_load_on_demand(tk):
    f = _ok(tk.call("plan_guide", {"topic": "futures"}))["guide"]
    a = _ok(tk.call("plan_guide", {"topic": "account"}))["guide"]
    assert "futures_backtest" in f and "the form at the bottom of the Futures page" in f and "short sample" in f
    assert "starting_balance" in a and "USER'S OWN numbers" in a and "No firm's rules are built in" in a
    assert "futures_backtest" not in _ok(tk.call("plan_guide", {"topic": "all"}))["guide"]  # not part of "all": loaded only when asked


def test_the_tool_list_stays_under_24_kb_and_the_instructions_carry_the_new_rules():
    from mcp import types
    dumped = [types.Tool(name=s["name"], description=s["description"], input_schema=s["parameters"],
                         annotations=types.ToolAnnotations(title=s["name"].replace("_", " "), read_only_hint=True, destructive_hint=False,
                                                           idempotent_hint=True, open_world_hint=False)).model_dump(mode="json", exclude_none=True) for s in T.TOOLS]
    assert len(json.dumps(dumped, separators=(",", ":"))) < 24_000
    ins = T.INSTRUCTIONS
    assert "Never use\n   QQQ, SPY or any ETF in place of NQ, ES" in ins and "file import" in ins and "short sample" in ins
    assert "never a named firm's" in ins and "account_pass_rate" in ins
    assert "`lab` tool" in ins and "decided by the tool, never by you" in ins


def test_the_lab_is_one_tool_and_the_holdout_is_never_an_action(tk):
    names = [t["name"] for t in T.TOOLS]
    assert "lab" in names and not [n for n in names if n.startswith("lab_")]
    assert not any("holdout" in a for a in T.LAB_ACTIONS)
    assert "`action` is one of" in tk.call("lab", {"action": "holdout"})["error"]["message"]
    assert tk.call("lab", {"action": "start", "title": "t"})["error"]["message"] == '`lab` (action "start") needs `question`.'
    assert "guide" in _ok(tk.call("lab", {"action": "guide"}))
    from strata import mcp_server as M
    assert "lab" in M._STORES_A_RESULT and M._TEXT_TOOLS["lab"] == "guide"


def test_cnbc_is_never_requested_by_the_product(monkeypatch, capsys):
    def no_network(*a, **k):
        raise AssertionError("a request was made")
    monkeypatch.setattr(providers._Http, "get", no_network)
    monkeypatch.delenv("STRATA_OFFLINE", raising=False)
    with pytest.raises(providers.ProviderError, match="terms forbid automated collection"):
        providers.CnbcFutures().fetch("NQ", "5m", datetime(2026, 12, 1).date(), datetime(2026, 12, 2).date())
    assert providers.cli(["fetch", "NQ"]) == 2 and "Strata does not fetch from CNBC" in capsys.readouterr().out
    assert not hasattr(providers, "CNBC_URL")
    assert any("sample collected once on 2026-12-11" in x for x in providers.CNBC_LIMITS)


def test_the_worker_jobs_include_both_futures_kinds():
    assert J.JOBS["futures_study"] is J.JOBS["futures_backtest"] is J.futures


def test_the_guide_says_an_expiring_leg_closed_at_the_close_is_settled_not_sold():
    g = G.backtest_guide()
    assert "(sold at the last recorded price)" not in g
    assert '"time": "close" (a leg\n     expiring that day settles so, no costs; others sell at the last recorded price)' in g


def test_the_library_routes_show_a_futures_result_with_its_own_block_and_refuse_option_layouts(tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from strata.api.lib_api import router
    from strata.config import get_settings, override_settings
    old = get_settings().data_dir
    override_settings(data_dir=tmp_path)
    try:
        m = MarketStore(tmp_path / "market")
        FuturesStore(m).write_bars("synthetic", "NQZ2026", "5m", _bars(), root="NQ", asset_class="future", series_kind="contract", contract="NQZ2026",
                                   expiration="2026-12-18", synthetic=True, adjustment="none")
        kit = T.Toolkit(store=m, results=tmp_path / "plan_results", db_path=tmp_path / "none.db", runs_dir=tmp_path / "runs")
        rid = _ok(kit.call("run_backtest", {"plan": BT}))["result_id"]
        app = FastAPI()
        app.include_router(router)
        c = TestClient(app, raise_server_exceptions=False)
        view = c.get(f"/api/lib/results/{rid}")
        assert view.status_code == 200 and view.json()["asset_class"] == "future" and view.json()["futures"]["headline"]
        assert view.json()["futures_page"] == f"/api/futures/results/{rid}"
        refused = c.get(f"/api/lib/results/{rid}/trades")
        assert refused.status_code == 422 and f"/api/futures/results/{rid}" in refused.json()["detail"]
    finally:
        override_settings(data_dir=old)
