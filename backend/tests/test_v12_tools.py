"""V12: the changes to the research tools an assistant is given (strata.plan.toolkit, strata.mcp_server).

What is held here: every stored result says where it came from (the way in, the session, its order, what was read before it,
which earlier results its plan builds on) without its id changing; a record stored before that still loads; a confirmed
result carries its analysis in words and a withheld one never does; several backtests run in one call, each stored as an
ordinary result, identical plans once, a bad plan never stopping the rest; and the comparison of backtests over the
sessions they share comes back without the long lists."""
from __future__ import annotations

import copy
import json
import os
import threading
import time

import pytest

from strata import mcp_server as M
from strata.config import ENGINE_VERSION
from strata.plan import toolkit as T
from strata.plan.worker import Inline
from tests.test_v11_backtest import CALL, DAYS, FREE, store  # noqa: F401 - `store` is the fixture of the option store

pytest.importorskip("strata.plan.audit")

BASE = {"kind": "backtest", "symbol": "SPY", "legs": [CALL], "entry": {"at": ["10:00"]}, "exits": {"time": "15:55"}, "costs": FREE}
CONVERSATION = "0123456789ab"


def bt(**kw) -> dict:
    p = copy.deepcopy(BASE)
    p.update(kw)
    return p


class Counting:
    """Inline, counting the calculations and how many were under way at once. `workers` is what the batch reads."""

    def __init__(self, root, workers: int = 1):
        self.inner, self.workers = Inline(root), workers
        self.calls, self.active, self.peak = 0, 0, 0
        self._count, self._work = threading.Lock(), threading.Lock()

    def run(self, name, payload, seconds=0):
        with self._count:
            self.calls += 1
            self.active += 1
            self.peak = max(self.peak, self.active)
        try:
            time.sleep(0.3)  # long enough for every thread of the batch to arrive before the first finishes
            with self._work:  # the calculations themselves one after the other: Inline shares the process's caches
                return self.inner.run(name, payload, seconds)
        finally:
            with self._count:
                self.active -= 1

    def close(self):
        pass


def kit(store, tmp_path, origin=None, runner=None):  # noqa: F811
    return T.Toolkit(store=store, results=tmp_path / "plan_results", runner=runner or Inline(store.root), db_path=tmp_path / "app.db",
                     runs_dir=tmp_path / "results", origin=origin)


@pytest.fixture
def tk(store, tmp_path):  # noqa: F811
    return kit(store, tmp_path, origin={"via": "mcp", "conversation": CONVERSATION})


def stored(tk, rid: str) -> tuple[dict, dict]:
    return (json.loads((tk.results.root / f"{rid}.head.json").read_text()), json.loads((tk.results.root / f"{rid}.json").read_text()))


def fail_the_audit(monkeypatch):
    from strata.plan import audit as A
    real = A.audit

    def failing(plan, trades, moments, store=None, prices="intraday"):
        out = real(plan, trades, moments, store, prices=prices)
        out["ok"] = False
        out["checks"][0] = dict(out["checks"][0], ok=False, failed=1, examples=["made to fail by the test"])
        return out
    monkeypatch.setattr(A, "audit", failing)


# ----------------------------------------------------------------------------- what is stored, from the store
def test_describe_data_says_which_expirations_the_stored_trades_hold_from_the_index_and_names_no_fixed_number(tk):
    d = tk.tool_describe_data()
    spy = next(i for i in d["instruments"] if i["symbol"] == "SPY")
    assert spy["options"]["intraday_trades"]["contracts"] == "expirations 0 to 8 days out (from 2024-03-25)"
    assert not any("7 days" in line for line in d["not_stored"]) and any("`contracts`" in line for line in d["not_stored"])


def test_check_plan_reads_the_price_source_and_its_refusals_from_the_toolkits_own_store(tk, monkeypatch):
    """An "auto" plan at the close reads the store for its price source. check_plan reads the toolkit's own store (here the
    test's option store), never the application's default one (here an empty folder, where the same plan would go to the
    end-of-day quotes): the reading says the source the run will use."""
    from strata.plan import backtest as B, prices as P
    from tests.test_v11_backtest import plan as make_plan
    d = bt(legs=[{**CALL, "expiration": {"days": 3}}], entry={"at": ["close"], "max_open": 1}, exits={"time": "close", "sessions_later": 1})
    node = make_plan(d["legs"], entry=d["entry"], exits=d["exits"])
    assert P.price_mode(node)[0] == "end_of_day" and P.price_mode(node, tk.store)[0] == "intraday"
    seen = []
    real = B.refusals
    monkeypatch.setattr(B, "refusals", lambda p, store=None: seen.append(store) or real(p, store))
    out = tk.tool_check_plan(d)
    assert out["valid"] and seen and all(s is tk.store for s in seen)
    assert "Prices: the recorded intraday option trades" in out["reading"] and "end-of-day option quotes are used" not in out["reading"]
    assert any("stored on 4 of the period's 4 sessions" in p["text"] for p in out["parts"])
    assert any("last recorded trade (from one-minute bars)" in c for c in out["conventions"])


# ----------------------------------------------------------------------------- provenance
def test_every_stored_result_says_where_it_came_from_in_its_head_and_its_record(tk, store, tmp_path):  # noqa: F811
    a = tk.call("run_backtest", {"plan": bt(), "question": "a call at ten"})
    head, rec = stored(tk, a["result_id"])
    assert head["origin"] == rec["origin"] and head["engine_version"] == rec["engine_version"] == ENGINE_VERSION
    o = head["origin"]
    assert o["via"] == "mcp" and o["conversation"] == CONVERSATION and o["seq"] == 1 and o["consulted"] == [] and o["uses"] == [] and o["batch"] is None
    assert len(o["session"]) == 12 and all(c in "0123456789abcdef" for c in o["session"])
    tk.call("get_result", {"result_id": a["result_id"]})
    tk.call("get_trades", {"result_id": a["result_id"]})  # read twice: named once
    tk.call("get_result", {"result_id": "0123456789ab"})  # not stored: not consulted
    study = {"kind": "study", "symbol": "SPY", "where": [{"type": "dates", "from_result": a["result_id"], "which": "winners"}], "measure": {"type": "count"}}
    s = tk.call("run_study", {"plan": study})
    o2 = stored(tk, s["result_id"])[0]["origin"]
    assert o2["seq"] == 2 and o2["session"] == o["session"] and o2["consulted"] == [a["result_id"]] and o2["uses"] == [a["result_id"]]
    b = tk.call("run_backtest", {"plan": bt(exits={"time": "12:00"})})
    assert stored(tk, b["result_id"])[1]["origin"]["seq"] == 3


def test_the_id_of_a_result_is_its_plan_and_its_data_alone_whoever_runs_it(store, tmp_path):  # noqa: F811
    by_mcp = kit(store, tmp_path / "one", origin={"via": "mcp", "conversation": None}).call("run_backtest", {"plan": bt()})
    plain_kit = kit(store, tmp_path / "two")
    plain = plain_kit.call("run_backtest", {"plan": bt()})
    assert by_mcp["result_id"] == plain["result_id"]
    head, rec = stored(plain_kit, plain["result_id"])
    assert "origin" not in head and "origin" not in rec and head["engine_version"] == ENGINE_VERSION  # nothing guessed when nobody said
    website = kit(store, tmp_path / "three", origin={"via": "website", "conversation": None})
    assert stored(website, website.call("run_backtest", {"plan": bt()})["result_id"])[0]["origin"]["via"] == "website"


def test_a_result_run_again_names_the_one_it_was_run_again_from_and_never_itself(tk, store, tmp_path):  # noqa: F811
    """`run_again` (used after a result's missing prices were fetched): the stored plan and question run as run_backtest
    runs them, and the new result's origin names the old one. A record that is not a backtest, or whose plan no longer checks, is an error and nothing is stored."""
    a = tk.call("run_backtest", {"plan": bt(), "question": "a call at ten"})
    old = stored(tk, a["result_id"])[1]
    same = tk.run_again(old)
    # V13 (saved-results, w2-RS): running again always calculates and stores a NEW record beside the old one, which stays exactly as it was
    assert same["result_id"] != a["result_id"] and stored(tk, same["result_id"])[0]["origin"]["run_again_from"] == a["result_id"]
    assert "run_again_from" not in stored(tk, a["result_id"])[0]["origin"] and stored(tk, a["result_id"])[1] == old
    # as if the data had changed since: the ids differ. V13 fix7 (review 2, R2-7): the result named must be a stored result of the
    # same kind, so the record is stored under that id first; an id that names no stored result is not linked (the plan still runs)
    tk.results.create("0123456789ab", {**old, "result_id": "0123456789ab"}, {**stored(tk, a["result_id"])[0], "result_id": "0123456789ab"})
    other = tk.run_again({**old, "result_id": "0123456789ab"})
    head, rec = stored(tk, other["result_id"])
    assert head["origin"]["run_again_from"] == rec["origin"]["run_again_from"] == "0123456789ab"
    unlinked = tk.run_again({**old, "result_id": "fedcba987654"})
    assert "run_again_from" not in stored(tk, unlinked["result_id"])[0]["origin"]
    assert rec["question"] == "a call at ten" and head["origin"]["uses"] == [] and head["origin"]["via"] == "mcp"
    n = len(list(tk.results.root.glob("*.head.json")))
    assert tk.run_again({"result_id": "0123456789ab", "plan": {"kind": "study", "symbol": "SPY", "measure": {"type": "count"}}})["error"]["kind"] == "invalid_arguments"
    assert tk.run_again({"result_id": "0123456789ab", "plan": {"kind": "backtest", "symbol": "SPY"}})["error"]["kind"] == "invalid_plan"
    assert tk.run_again({"result_id": "0123456789ab"})["error"]
    assert len(list(tk.results.root.glob("*.head.json"))) == n, "nothing stored for them"
    plain = kit(store, tmp_path / "plain")  # a toolkit that was told no origin stores none, run again or not
    assert "origin" not in stored(plain, plain.run_again({**old, "result_id": "0123456789ab"})["result_id"])[0]


@pytest.mark.parametrize("origin", [{"via": "elsewhere"}, {"via": "mcp", "conversation": "not-an-id"}, "mcp"])
def test_an_origin_the_toolkit_does_not_know_is_refused(store, tmp_path, origin):  # noqa: F811
    with pytest.raises(ValueError):
        kit(store, tmp_path, origin=origin)


def test_a_record_stored_before_provenance_still_loads_and_is_briefed(tk):
    rid = tk.call("run_backtest", {"plan": bt()})["result_id"]
    for part in (".head", ""):
        p = tk.results.root / f"{rid}{part}.json"
        old = json.loads(p.read_text())
        old.pop("origin"), old.pop("engine_version")
        p.write_text(json.dumps(old))
    got = tk.call("get_result", {"result_id": rid})
    assert got["status"] == "confirmed" and got["figures"]["trades"] == len(DAYS) and "origin" not in got
    assert any(i["ref"] == f"result:{rid}" for i in tk.call("list_research", {"kind": "result"})["items"])


# ----------------------------------------------------------------------------- the analysis
def test_a_confirmed_backtest_carries_its_analysis_in_words(tk):
    out = tk.call("run_backtest", {"plan": bt()})
    assert out["status"] == "confirmed" and out["analysis"]
    assert all(set(f) == {"id", "title", "text"} and isinstance(f["text"], str) for f in out["analysis"])
    ids = [f["id"] for f in out["analysis"]]
    assert ids[-1] == "not_an_edge" and "sample" in ids  # no costs in this plan: no finding on costs
    assert tk.call("get_result", {"result_id": out["result_id"]})["analysis"] == out["analysis"]
    study = tk.call("run_study", {"plan": {"kind": "study", "symbol": "SPY", "measure": {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": "open"}}}})
    assert study["status"] == "confirmed" and study["analysis"][-1]["id"] == "not_an_edge"


def test_the_trade_list_says_how_every_exit_was_made_and_one_trade_says_it_in_words(tk):
    """The five kinds of exit travel with every trade an assistant is given, so that a late exit, a settlement or an exit at
    the price of an earlier trade is never reported as made on time (V12)."""
    from strata.plan import insight as IN
    rid = tk.call("run_backtest", {"plan": bt()})["result_id"]
    tr = tk.call("get_trades", {"result_id": rid})
    assert tr["trades"] and all(t["exit_kind"] in IN.EXIT_LABELS for t in tr["trades"])
    assert "`exit_kind`: on_time" in tr["columns"] and "Never describe a delayed" in tr["columns"]
    one = tk.call("get_trade", {"result_id": rid, "trade": 1})["trade"]["how_it_was_closed"]
    assert one["kind"] == tr["trades"][0]["exit_kind"] and one["note"] and one["requested_time"]
    assert all(isinstance(x, str) and "99999" not in x and "00000" not in x for t in tr["trades"] for x in t["legs"])  # prices without binary noise


def test_the_exit_legend_follows_the_record_and_marks_an_exit_closed_late_at_the_close():
    """A record made before each price's age was kept cannot say "a trade recorded in that minute" of its on-time exits; and an
    exit "from an earlier trade" that was closed at the session's close, later than planned, is marked as such."""
    from strata.plan import toolkit as T
    old = {"id": 1, "legs": [], "flags": []}
    new = {"id": 2, "legs": [], "exit_kind": "on_time", "exit_requested_ts": 1705696200, "exit_ts": 1705696200}
    late = {"id": 3, "legs": [], "exit_kind": "older_trade", "flags": ["exit_at_last_session_price"], "exit_requested_ts": 1705694400, "exit_ts": 1705696200}
    older = {"id": 4, "legs": [], "exit_kind": "older_trade", "exit_requested_ts": 1705696200, "exit_ts": 1705696200}
    assert "at a trade recorded in that minute" in T.exit_kinds_words([new]) and "five minutes before" not in T.exit_kinds_words([new])
    words = T.exit_kinds_words([old])
    assert "the contract's last trade of the five minutes before" in words and "at a trade recorded in that minute" not in words
    assert "older_trade = closed at the planned time" not in T.exit_kinds_words([new])       # an older_trade exit is not always on time
    assert T._trade_row(late)["exit_later_than_planned"] is True and T._trade_row(late)["exit_kind"] == "older_trade"
    assert "exit_later_than_planned" not in T._trade_row(older) and "exit_later_than_planned" not in T._trade_row(new)


def test_the_way_out_for_missing_prices_is_offered_only_where_it_is_the_whole_cause_and_can_work(store, tmp_path):  # noqa: F811
    """`get_result` tells the assistant that fetching the missing prices clears a withheld result only when nothing else failed,
    and names the application's page and command only when they can find the result (a tool server on another results folder
    than the application's cannot be served by them)."""
    from strata.plan import toolkit as T
    rec = {"result_id": "0123456789ab", "kind": "backtest", "status": "withheld",
           "coverage": {"pairs_needed": 9, "pairs_missing": 2, "trades_affected": 1, "missing": [["2024-03-26", "SPY240327C00500000"]], "truncated": False},
           "check": {"agree": False, "checks": [{"name": "coverage", "ok": False, "checked": 9, "failed": 2, "detail": "", "examples": []}]}}
    b = T._withheld_brief(rec)
    assert "strata fill-result 0123456789ab" in b["next"] and "not because the plan is wrong" in b["next"]
    assert T._batch_item(rec)["headline"] == T.BATCH_WITHHELD_MISSING
    # another check failed as well: fetching is needed and is not enough, and nobody is told the plan is fine
    both = {**rec, "check": {"agree": False, "checks": rec["check"]["checks"] + [{"name": "exits", "ok": False, "checked": 4, "failed": 2, "detail": "", "examples": []}]}}
    b = T._withheld_brief(both)
    assert b["missing_prices"]["contract_days"] == 2 and b["next"] == T.WITHHELD_NEXT + " " + T.MISSING_ALSO
    assert "fill-result" not in b["next"] and "not because the plan is wrong" not in b["next"]
    assert T._batch_item(both)["headline"] == T.BATCH_WITHHELD
    # only the audit's own coverage check failed and the record counts nothing missing: no promise of a `missing_prices` block
    none = {**rec, "coverage": {**rec["coverage"], "pairs_missing": 0, "missing": []}}
    assert T._batch_item(none)["headline"] == T.BATCH_WITHHELD and "missing_prices" not in T._withheld_brief(none)
    # a tool server on its own results folder: the application's page and command would not find the result
    elsewhere = kit(store, tmp_path)
    assert elsewhere._fetch_here() is False
    b = T._withheld_brief(rec, fetch_here=False)
    assert "does the same from a terminal" not in b["next"] and "would not find this result" in b["next"] and b["missing_prices"]["contract_days"] == 2


def test_a_withheld_backtest_never_carries_an_analysis(tk, monkeypatch):
    fail_the_audit(monkeypatch)
    out = tk.call("run_backtest", {"plan": bt()})
    assert out["status"] == "withheld" and "analysis" not in out and "analysis" not in out["unconfirmed"]
    assert "analysis" not in tk.call("get_result", {"result_id": out["result_id"]})


# ----------------------------------------------------------------------------- several backtests in one call
def test_several_backtests_run_in_one_call_each_stored_identical_ones_once_and_a_bad_one_alone(store, tmp_path):  # noqa: F811
    runner = Counting(store.root, workers=1)
    tk = kit(store, tmp_path, origin={"via": "mcp", "conversation": None}, runner=runner)
    plans = [bt(), bt(exits={"time": "12:00"}), bt(), bt(symbol="TSLA"), {"kind": "study", "symbol": "SPY", "measure": {"type": "count"}}]
    out = tk.call("run_backtests", {"plans": plans, "labels": ["to the close", "to noon", "to the close again", "elsewhere", "a study"], "question": "close or noon?"})
    assert runner.calls == 2 and runner.peak == 1, "two different plans, each calculated once, one at a time on one worker"
    items = out["results"]
    assert [i["label"] for i in items] == ["to the close", "to noon", "to the close again", "elsewhere", "a study"]
    assert items[0]["result_id"] == items[2]["result_id"] != items[1]["result_id"] and items[2]["same_as"] == "to the close"
    assert all(i["status"] == "confirmed" and i["error"] is None and i["figures"]["trades"] == len(DAYS) for i in items[:3])
    assert set(items[0]["figures"]) == {"trades", "net_pnl", "win_rate_percent", "total_costs", "max_drawdown_dollars"}
    assert items[3]["result_id"] is None and items[3]["error"]["kind"] == "invalid_plan" and "not stored" in json.dumps(items[3]["error"])
    assert items[4]["error"]["kind"] == "invalid_arguments" and "run_study" in items[4]["error"]["message"]
    assert sorted(p.name for p in tk.results.root.iterdir()) == sorted(f"{r}{x}.json" for r in (items[0]["result_id"], items[1]["result_id"]) for x in ("", ".head"))
    for idx in (0, 1):
        head, rec = stored(tk, items[idx]["result_id"])
        assert head["origin"]["batch"] == rec["origin"]["batch"] == {"id": out["batch"], "index": idx, "of": 5, "label": items[idx]["label"]}
        assert rec["question"] == "close or noon?" and rec["status"] == "confirmed" and len(rec["_trades"]) == len(DAYS)
    assert {stored(tk, items[i]["result_id"])[0]["origin"]["seq"] for i in (0, 1)} == {1, 2}
    cmp = out["comparison"]
    assert set(cmp["scopes"]) == {"full", "common"} and len(cmp["pairs"]) == 1 and cmp["pairs"][0]["n"] == len(DAYS)
    assert [r["label"] for r in cmp["results"]] == ["to the close", "to noon"]
    text = json.dumps(out)
    assert '"equity"' not in text and '"histogram"' not in text and '"monthly"' not in text and '"_trades"' not in text and "top_sessions" not in text
    assert "run_backtests" in out["next"] or "get_result" in out["next"]


def test_a_batch_never_runs_more_plans_at_once_than_the_runner_has_workers(store, tmp_path):  # noqa: F811
    runner = Counting(store.root, workers=2)
    tk = kit(store, tmp_path, runner=runner)
    out = tk.call("run_backtests", {"plans": [bt(), bt(exits={"time": "12:00"}), bt(exits={"time": "14:00"})]})
    assert runner.calls == 3 and runner.peak == 2 and all(i["status"] == "confirmed" for i in out["results"])
    assert len({i["result_id"] for i in out["results"]}) == 3 and len(out["comparison"]["pairs"]) == 3


def test_the_figures_of_a_withheld_result_in_a_batch_are_never_shown(tk, monkeypatch):
    fail_the_audit(monkeypatch)
    out = tk.call("run_backtests", {"plans": [bt(), bt(exits={"time": "12:00"})]})
    assert all(i["status"] == "withheld" and i["figures"] is None and i["error"] is None for i in out["results"])
    assert not any(ch.isdigit() for i in out["results"] for ch in i["headline"]) and "comparison" not in out


@pytest.mark.parametrize("args", [{"plans": [BASE]}, {"plans": BASE}, {"plans": [BASE] * 25}, {"plans": [BASE, BASE], "labels": ["one"]}])
def test_a_batch_takes_two_to_twenty_four_plans_and_one_label_each(tk, args):
    assert tk.call("run_backtests", args)["error"]["kind"] == "invalid_arguments"


# ----------------------------------------------------------------------------- comparing backtests
def test_comparing_backtests_gives_both_scopes_the_pairs_and_the_cost_grid_without_the_long_lists(tk):
    ids = [tk.call("run_backtest", {"plan": bt(exits={"time": t})})["result_id"] for t in ("15:55", "12:00", "14:00")]
    out = tk.call("compare_results", {"result_ids": ids})
    cmp = out["comparison"]
    assert out["figures"]["trades"] == [len(DAYS)] * 3 and [r["result_id"] for r in cmp["results"]] == ids
    for scope in ("full", "common"):
        s = cmp["scopes"][scope]
        assert s["sessions"] == len(DAYS) and set(s["results"]) == set(ids) and s["what"]
        assert {"trades", "net", "before_costs", "costs", "win_rate_percent", "max_drawdown_dollars"} <= set(s["results"][ids[0]])
    assert s["results"][ids[0]]["net"] == pytest.approx(stored(tk, ids[0])[1]["figures"]["net_pnl"], abs=0.01)
    assert [(p["a"], p["b"]) for p in cmp["pairs"]] == [(ids[0], ids[1]), (ids[0], ids[2]), (ids[1], ids[2])]
    assert all({"mean_difference", "interval_95", "p_value", "sign_p_value", "verdict"} <= set(p) for p in cmp["pairs"])
    grid = cmp["cost_grid"]
    assert grid["commission_per_contract"] == [0, 0.35, 0.7, 1.0] and grid["slippage_percent"] == [0, 1, 2, 3, 5]
    assert grid["net_pnl"][ids[0]][0][0] == pytest.approx(stored(tk, ids[0])[1]["figures"]["net_pnl"], abs=0.01)  # no costs: the run's own costs
    text = json.dumps(out)
    assert '"equity"' not in text and '"histogram"' not in text and "top_sessions" not in text
    assert tk.call("compare_results", {"result_ids": ids + [f"{i:012x}" for i in range(10)]})["error"]["kind"] == "invalid_arguments"  # 13
    assert stored(tk, tk.call("run_backtest", {"plan": bt(exits={"time": "13:00"})})["result_id"])[0]["origin"]["consulted"] == ids


# ----------------------------------------------------------------------------- the MCP server
def test_the_mcp_server_lists_the_new_tool_and_keeps_the_conversation_with_every_result(tmp_path):
    pytest.importorskip("mcp")
    import anyio
    from mcp import Client

    from tests import v11_fixture as F
    from tests.test_v11_mcp import params
    F.build(tmp_path)

    async def session():
        async with Client(params(tmp_path, "--conversation", CONVERSATION, "--workers", "1")) as c:
            listed = {t.name: t for t in (await c.list_tools()).tools}
            assert "run_backtests" in listed and listed["run_backtests"].annotations.read_only_hint is False
            assert listed["run_backtests"].input_schema["required"] == ["plans"]
            r = await c.call_tool("run_study", {"plan": F.UP_DAY})
            assert not r.is_error and r.structured_content["analysis"]
            return r.structured_content["result_id"]
    rid = anyio.run(session)
    head = json.loads((tmp_path / "plan_results" / f"{rid}.head.json").read_text())
    assert head["origin"]["via"] == "mcp" and head["origin"]["conversation"] == CONVERSATION and head["origin"]["seq"] == 1


def test_the_conversation_flag_takes_a_conversation_id_and_nothing_else():
    assert M._parse(["--conversation", CONVERSATION]).conversation == CONVERSATION and M._parse([]).conversation is None
    for bad in ("0123456789AB", "0123456789a", "../etc/passwd"):
        with pytest.raises(SystemExit):
            M._parse(["--conversation", bad])


@pytest.mark.parametrize("stubborn", [False, True])
def test_a_tool_server_ends_the_program_that_started_it_once_its_owner_is_gone(stubborn):
    """--owner-pid. The website gives its own process when it starts an answer. When that process is killed (so that nothing
    of its own can stop the program any more), the tool server ends the program that started it within a few seconds,
    by force if the polite signal is ignored. While the owner lives nothing happens. Real processes; the program and the
    owner are stand-ins that only wait."""
    import signal
    import subprocess
    import sys
    assert M._parse(["--owner-pid", "4242"]).owner_pid == 4242 and M._parse([]).owner_pid is None
    for bad in ("0", "1", "-5", "abc"):
        with pytest.raises(SystemExit):
            M._parse(["--owner-pid", bad])
    owner = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    server = ("import os, time\n"
              "from strata import mcp_server as M\n"
              "parent = os.getppid()\n"
              f"M.watch_owner({owner.pid}, every=0.1, grace=1.5)\n"
              "while os.getppid() == parent:\n"  # the real server ends when its client's pipes close
              "    time.sleep(0.05)\n")
    program = ("import signal, subprocess, sys, time\n"
               + ("signal.signal(signal.SIGTERM, signal.SIG_IGN)\n" if stubborn else "")
               + f"child = subprocess.Popen([sys.executable, '-c', {server!r}])\n"
               "print(child.pid, flush=True)\n"
               "time.sleep(120)\n")
    # the watcher ends its parent only when that parent is the claude program: the stand-in is given the name on its command line
    prog = subprocess.Popen([sys.executable, "-c", program, "claude"], stdout=subprocess.PIPE, text=True)
    try:
        child = int(prog.stdout.readline())
        time.sleep(1.0)
        assert prog.poll() is None, "the owner lives: nothing is ended"
        owner.kill()
        owner.wait()
        t0 = time.monotonic()
        code = prog.wait(timeout=15)
        assert code == -(signal.SIGKILL if stubborn else signal.SIGTERM)
        assert time.monotonic() - t0 < 10 and (not stubborn or time.monotonic() - t0 >= 1.0)
        end = time.monotonic() + 5
        while time.monotonic() < end:
            try:
                os.kill(child, 0)
            except ProcessLookupError:
                break
            time.sleep(0.05)
        else:
            raise AssertionError("the tool server's stand-in outlived the program")
    finally:
        for p in (owner, prog):
            if p.poll() is None:
                p.kill()
                p.wait()


def test_half_the_cores_calculate_at_once_with_16_gb_and_two_on_a_smaller_computer(monkeypatch):
    from strata.ai import toolagent
    from strata.core import machine as C
    n = C.default_workers
    assert [n(16 * C.GB, c) for c in (2, 4, 6, 8, 10, 32)] == [2, 2, 3, 4, 4, 4] and n(15.6 * C.GB, 10) == 4
    assert n(8 * C.GB, 10) == 2 and n(15 * C.GB, 32) == 2
    # the application, the assistant's server and the command line ask the same function
    monkeypatch.setattr(C, "memory_bytes", lambda: 64 * C.GB)
    monkeypatch.setattr(C.os, "cpu_count", lambda: 6)
    assert M._parse([]).workers == 3 and toolagent.make_runner(None).workers == 3 and M._parse(["--workers", "5"]).workers == 5
    with pytest.raises(SystemExit):
        M._parse(["--workers", "9"])


# ----------------------------------------------------------------------------- the command line
def test_the_command_line_runs_a_list_of_backtest_plans_together_and_says_it_made_them(store, tmp_path):  # noqa: F811
    from tests.test_v11_plan_cli import run
    r = run(tmp_path, "run", "-", "--question", "close or noon?", stdin=json.dumps([bt(), bt(exits={"time": "12:00"})]))
    assert r.returncode == 0, r.stdout + r.stderr
    out = json.loads(r.stdout)
    assert [i["status"] for i in out["results"]] == ["confirmed", "confirmed"] and out["comparison"]["pairs"][0]["n"] == len(DAYS)
    heads = [json.loads((tmp_path / "plan_results" / f"{i['result_id']}.head.json").read_text()) for i in out["results"]]
    assert all(h["origin"]["via"] == "command_line" and h["origin"]["batch"]["id"] == out["batch"] and h["question"] == "close or noon?" for h in heads)
    one = run(tmp_path, "--json", "run", "-", stdin=json.dumps(bt(exits={"time": "14:00"})))
    assert one.returncode == 0 and "analysis" in json.loads(one.stdout)
