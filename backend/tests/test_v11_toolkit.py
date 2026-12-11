"""V11: the typed research tools (strata.plan.toolkit) on a small store whose answers are known (tests/v11_fixture.py).

What is tested is the contract a language model relies on: a plan that says something the tools cannot do is refused with
the place and the remedy, never run as something else; a result carries exactly what was calculated; and nothing a caller
sends can name a file, reach a credential or escape the results folder."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from strata.plan import toolkit as T
from strata.plan.worker import Inline
from tests import v11_fixture as F
from tests.test_v11_backtest import CALL, FREE, store  # noqa: F401 - `store` is the fixture of the option store

CMP = F.CMP


@pytest.fixture
def tk(tmp_path):
    st = F.build(tmp_path)
    return T.Toolkit(store=st, results=tmp_path / "plan_results", runner=Inline(st.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results")


def problems(out: dict) -> list[dict]:
    return (out.get("error") or {}).get("problems") or out.get("problems") or []


# ----------------------------------------------------------------------------- what is stored
def test_describe_data_says_what_is_stored_and_what_is_not(tk):
    d = tk.call("describe_data")
    spy = next(i for i in d["instruments"] if i["symbol"] == "SPY")
    days = F.sessions()
    assert spy["daily_bars"] == {"first": str(days[0]), "last": str(days[-1]), "sessions": F.N}
    assert spy["one_minute_bars"]["sessions"] == F.N and spy["volatility_index"] == "VIX" and spy["options"] is None
    assert [v["symbol"] for v in d["volatility_indexes"]] == ["VIX"]
    assert any("premarket" in x for x in d["not_stored"]) and d["limits"]["seconds_per_study"] == 60


def test_the_guide_is_text_a_model_can_read(tk):
    g = tk.call("plan_guide", {"topic": "study"})
    assert g["topic"] == "study" and len(g["guide"]) > 2000 and '"kind": "study"' in g["guide"]
    # which option prices exist is written into the backtest guide from this store, not in fixed words
    b = tk.call("plan_guide", {"topic": "backtest"})["guide"]
    assert "<<" not in b and ("STORED NOW: " + tk.stored_options()) in b and tk.stored_options().endswith(("Nothing else.", "no backtest can be run."))
    assert "error" in tk.call("plan_guide", {"topic": "poetry"})


# ----------------------------------------------------------------------------- a plan is checked before anything runs
def test_a_valid_plan_comes_back_as_the_sentence_that_will_be_calculated(tk):
    out = tk.call("check_plan", {"plan": F.NOON})
    assert out["valid"] is True and out["kind"] == "study"
    assert "12:01" in out["reading"] and "below the open" in out["reading"] and "how often the close is above the open" in out["reading"]
    assert [p["path"] for p in out["parts"]][:4] == ["symbol", "period", "where[0]", "measure"]
    # the user's words may come with it, as with a run (an assistant sent them three times in one evaluation run and was refused)
    assert tk.call("check_plan", {"plan": F.NOON, "question": "when it is down at noon, does it come back?"})["reading"] == out["reading"]


@pytest.mark.parametrize("change, path, says", [
    ({"measure": {"type": "average", "value": "close"}}, "measure", "Did you mean 'statistics'"),
    ({"measure": {"type": "rsi"}}, "measure", "cannot be calculated here"),
    ({"symbol": "TSLA"}, "symbol", "TSLA is not stored"),
    ({"where": [CMP("close", ">", {"type": "change", "from": "open", "to": "close"})]}, "where[0]", "mixes different kinds"),
    ({"where": [{"type": "compare", "left": "close", "opp": ">", "right": "open"}]}, "where[0].opp", "Did you mean `op`"),
    ({"period": {"start": "2031-01-01"}}, "period.start", "ends on"),
    ({"timezone": "America/Chicago"}, "timezone", "is not a field here"),
    ({"period": {"last": {"weeks": 3}}}, "period.last", "`last` is written"),
    ({"period": {"last": {"years": 2}, "start": "2024-01-01"}}, "period", "not both"),
])
def test_a_plan_that_cannot_be_calculated_is_refused_with_the_place_and_the_remedy(tk, change, path, says):
    plan = {**F.UP_DAY, **change}
    for tool in ("check_plan", "run_study"):
        out = tk.call(tool, {"plan": plan})
        found = problems(out)
        assert found, out
        assert any(p["path"] == path and says in p["message"] for p in found), found
    assert not (Path(tk.results.root).exists() and list(Path(tk.results.root).iterdir())), "a refused plan must leave no result"


def test_a_plan_may_be_sent_as_text_or_wrapped(tk):
    a = tk.call("check_plan", {"plan": json.dumps(F.UP_DAY)})
    b = tk.call("check_plan", {"plan": {"plan": F.UP_DAY}})
    assert a["valid"] and b["valid"] and a["reading"] == b["reading"]
    assert problems(tk.call("check_plan", {"plan": "not json"})) == [] and tk.call("check_plan", {"plan": "not json"})["valid"] is False
    assert "kind" in json.dumps(tk.call("check_plan", {"plan": {"symbol": "SPY"}}))


# ----------------------------------------------------------------------------- a study, end to end
def test_a_study_returns_the_figures_the_sessions_and_a_chart(tk):
    r = tk.call("run_study", {"plan": F.NOON, "question": "When SPY is down at noon, how often does it finish green?"})
    assert r["status"] == "confirmed" and r["check"]["agree"] is True and len(r["result_id"]) == 12
    assert r["selected"] == 14 and "7 of 14" in r["headline"] and "50.0%" in r["headline"]
    assert r["conditions"][0]["true"] == 14 and r["sessions"]["in_period"] == F.N
    rid = r["result_id"]
    days = [str(d) for d in F.sessions()]
    hits = tk.call("get_rows", {"result_id": rid, "which": "hits"})
    assert hits["total"] == 7 and [x["date"] for x in hits["rows"]] == [days[i] for i in range(0, F.N, 6)] and all(x["outcome"] == "yes" for x in hits["rows"])
    misses = tk.call("get_rows", {"result_id": rid, "which": "misses", "sort": "date_desc", "limit": 2})
    assert misses["total"] == 7 and misses["returned"] == 2 and misses["rows"][0]["date"] == days[39] and "more" in misses
    assert len(hits["columns"]) == len(hits["rows"][0]["values"]) >= 2  # the observations the figure rests on
    chart = tk.call("chart_data", {"result_id": rid})
    assert chart["chart"] == "bars" and chart["values"][:2] == [7, 7] and chart["baseline_percent"] == 50.0
    again = tk.call("get_result", {"result_id": rid})
    assert again["headline"] == r["headline"] and again["question"].startswith("When SPY") and again["plan"]["kind"] == "study"
    stored = sorted(p.name for p in Path(tk.results.root).iterdir())
    assert stored == [f"{rid}.head.json", f"{rid}.json"]
    listed = tk.call("list_research", {"kind": "result"})
    assert listed["total"] == 1 and listed["items"][0]["ref"] == f"result:{rid}"
    assert tk.call("get_research", {"ref": f"result:{rid}"})["headline"] == r["headline"]


def test_the_pages_of_one_list_come_from_one_calculation(tk):
    """A list is read a page at a time. Every page after the first is cut from the calculation the first page made:
    nothing is calculated again, and no page can belong to a different calculation than the one before it."""
    out = tk.call("run_study", {"plan": F.NOON})
    asked = []
    run = tk.runner.run
    tk.runner.run = lambda name, payload, seconds: (asked.append(name), run(name, payload, seconds))[1]
    first = tk.call("get_rows", {"result_id": out["result_id"], "limit": 3})
    second = tk.call("get_rows", {"result_id": out["result_id"], "limit": 3, "offset": 3})
    hits = tk.call("get_rows", {"result_id": out["result_id"], "which": "hits", "sort": "value_desc"})
    assert asked == ["rows"] and first["total"] == second["total"] and hits["total"] <= first["total"]
    assert [r["date"] for r in first["rows"]] + [r["date"] for r in second["rows"]] == [r["date"] for r in tk.call("get_rows", {"result_id": out["result_id"], "limit": 6})["rows"]]
    other = tk.call("run_study", {"plan": {**F.NOON, "symbol": "QQQ"}}) if "QQQ" in tk.instruments() else None
    if other and "result_id" in other:
        tk.call("get_rows", {"result_id": other["result_id"]})
        assert asked == ["rows", "rows"]          # another result is another calculation


def test_the_bars_of_one_session(tk):
    days = F.sessions()
    b = tk.call("get_bars", {"symbol": "spy", "date": str(days[6]), "start": "09:30", "end": "12:30", "step_minutes": 30})
    f = F.figures(6)
    assert b["session"]["open"] == f["open"] and b["session"]["close"] == f["close"] and b["session"]["previous_close"] == F.figures(5)["close"]
    assert [x["time"] for x in b["bars"]] == ["09:30", "10:00", "12:00"] and b["bars"][2]["close"] == f["noon"]
    assert "error" in tk.call("get_bars", {"symbol": "SPY", "date": "2024-09-01"})  # a Sunday
    assert "error" in tk.call("get_bars", {"symbol": "SPY", "date": "yesterday"})


def test_several_measures_are_each_calculated_and_reported(tk):
    plan = {**F.NOON, "measure": [F.NOON["measure"], {"type": "statistics", "value": "open_to_close_percent"}]}
    r = tk.call("run_study", {"plan": plan})
    assert r["status"] == "confirmed" and len(r["more"]) == 1 and r["more"][0]["status"] == "confirmed"
    stats = r["more"][0]["figures"]["measure"]
    assert "7 of 14" in r["headline"] and json.dumps(stats)
    rows = tk.call("get_rows", {"result_id": r["result_id"], "measure": 2, "sort": "value_desc", "limit": 3})
    assert rows["total"] == 14 and rows["rows"][0]["values"][0] > 0
    assert tk.call("chart_data", {"result_id": r["result_id"], "measure": 2})["chart"] == "histogram"
    assert "error" in tk.call("get_rows", {"result_id": r["result_id"], "measure": 3})


def test_the_last_n_sessions_and_years_become_explicit_dates(tk):
    days = F.sessions()
    r = tk.call("check_plan", {"plan": {**F.UP_DAY, "period": {"last": {"sessions": 10}}}})
    assert r["valid"] and f"from {days[-10]} to {days[-1]}" in r["reading"]
    r = tk.call("run_study", {"plan": {**F.UP_DAY, "period": {"last": {"sessions": 10}}}})
    assert r["sessions"]["in_period"] == 10 and r["sessions"]["first"] == str(days[-10])
    r = tk.call("check_plan", {"plan": {**F.UP_DAY, "period": {"last": {"years": 1}}}})
    assert r["valid"] and "2023-10-" in r["reading"] and str(days[-1]) in r["reading"]


def test_the_sessions_of_an_earlier_result_can_be_a_condition(tk):
    first = tk.call("run_study", {"plan": F.NOON})
    plan = {"kind": "study", "symbol": "SPY", "where": [{"type": "dates", "from_result": first["result_id"], "which": "misses"}],
            "measure": {"type": "statistics", "value": "open_to_close_percent"}}
    r = tk.call("run_study", {"plan": plan})
    assert r["status"] == "confirmed" and r["selected"] == 7 and first["result_id"] in r["reading"]
    bad = tk.call("run_study", {"plan": {**plan, "where": [{"type": "dates", "from_result": "0123456789ab", "which": "misses"}]}})
    assert problems(bad)[0]["path"] == "where[0]" and "no stored result" in problems(bad)[0]["message"]
    bad = tk.call("run_study", {"plan": {**plan, "where": [{"type": "dates", "from_result": first["result_id"], "which": "winners"}]}})
    assert "`which` must be one of" in problems(bad)[0]["message"]


def test_two_results_side_by_side(tk):
    a = tk.call("run_study", {"plan": F.NOON})
    b = tk.call("run_study", {"plan": {**F.NOON, "where": [CMP({"type": "price", "at": "12:01"}, ">", "open")]}})
    c = tk.call("compare_results", {"result_ids": [a["result_id"], b["result_id"]]})
    assert c["figures"]["out_of"] == [14, 26] and c["figures"]["happened"] == [7, 13]
    assert [d["part"] for d in c["plans_differ_in"]] == ["where[0]"] and "p_value" in c["difference"]
    assert "error" in tk.call("compare_results", {"result_ids": [a["result_id"]]})
    assert "error" in tk.call("compare_results", {"result_ids": [a["result_id"], "zzzzzzzzzzzz"]})


# ----------------------------------------------------------------------------- unconfirmed results are withheld everywhere
def test_when_the_two_calculations_disagree_nothing_is_presented_as_the_answer(tk, monkeypatch):
    from strata.plan import recheck
    real = recheck.calculate

    def wrong(plan, store=None):
        out = real(plan, store)
        out["measure"] = {**out["measure"], "k": out["measure"]["k"] + 1, "hits": out["measure"]["hits"] + ["2024-09-04"]}
        return out
    monkeypatch.setattr(recheck, "calculate", wrong)
    r = tk.call("run_study", {"plan": F.NOON})
    assert r["status"] == "withheld" and r["check"]["agree"] is False and r["check"]["differ_in"] and "differences" not in r["check"]
    assert r["headline"].startswith("Withheld") and "7 of 14" not in r["headline"] and "unconfirmed" in r["next"]
    # V11, after the evaluation: the values of both calculations only under `unconfirmed`, never at the top level
    assert "figures" not in r and set(r["unconfirmed"]["figures"]) == {"first_calculation", "second_calculation"} and r["unconfirmed"]["differences"]
    rid = r["result_id"]
    for tool, args in (("get_rows", {"result_id": rid}), ("chart_data", {"result_id": rid})):
        assert tk.call(tool, args)["error"]["kind"] == "unconfirmed"
    plan = {"kind": "study", "symbol": "SPY", "where": [{"type": "dates", "from_result": rid}], "measure": {"type": "count"}}
    assert "withheld" in problems(tk.call("run_study", {"plan": plan}))[0]["message"]
    monkeypatch.setattr(recheck, "calculate", real)
    ok = tk.call("run_study", {"plan": {**F.NOON, "assumptions": ["a second, confirmed result"]}})
    assert tk.call("compare_results", {"result_ids": [rid, ok["result_id"]]})["error"]["kind"] == "unconfirmed"


# ----------------------------------------------------------------------------- what a caller cannot do
def test_calls_that_are_not_tools_or_carry_unknown_arguments_are_refused(tk):
    assert tk.call("delete_everything")["error"]["kind"] == "unknown_tool"
    assert tk.call("__init__")["error"]["kind"] == "unknown_tool" and tk.call("parse", {"plan": {}})["error"]["kind"] == "unknown_tool"
    assert "no argument called 'path'" in tk.call("describe_data", {"path": "/etc/passwd"})["error"]["message"]
    assert "needs `plan`" in tk.call("run_study", {})["error"]["message"]
    assert tk.call("run_study", [1, 2])["error"]["kind"] == "invalid_arguments"
    assert tk.call("run_backtest", {"plan": F.UP_DAY})["error"]["message"].startswith("This is a study plan")


@pytest.mark.parametrize("rid", ["../../etc/passwd", "..", "/etc/passwd", "0123456789ab/../x", "", "0123456789AB", "0123456789abc", None, 7, {"a": 1}])
def test_a_result_is_addressed_by_its_id_and_never_by_a_path(tk, rid):
    for tool in ("get_result", "get_rows", "chart_data", "get_trades"):
        out = tk.call(tool, {"result_id": rid})
        assert out["error"]["kind"] in ("not_found", "invalid_arguments"), out
    assert tk.call("get_research", {"ref": f"result:{rid}"})["error"]["kind"] in ("not_found", "invalid_arguments")
    assert tk.call("get_research", {"ref": f"run:{rid}"})["error"]["kind"] == "not_found"


def test_no_tool_takes_a_file_a_folder_a_url_or_a_command():
    forbidden = ("path", "file", "dir", "folder", "url", "command", "sql", "code", "script", "host")
    for spec in T.TOOLS:
        for name in spec["parameters"].get("properties", {}):
            assert not any(w in name.lower() for w in forbidden), (spec["name"], name)
    assert not [t["name"] for t in T.TOOLS if any(w in t["name"] for w in ("order", "trade_now", "buy", "sell", "broker", "download", "write", "delete"))]
    # V13: three tools simulate account rules over stored backtest trades; no other tool may carry the word (it guarded against brokerage tools)
    assert {t["name"] for t in T.TOOLS if "account" in t["name"]} <= {"account_simulate", "account_pass_rate", "account_monte_carlo"}
    names = [t["name"] for t in T.TOOLS]
    assert len(names) == len(set(names)) <= 20 and all(callable(getattr(T.Toolkit, f"tool_{n}", None)) for n in names)
    assert "Nothing here can place an\norder or reach a broker" in T.INSTRUCTIONS and "simulation on recorded history" in T.INSTRUCTIONS


def test_the_applications_database_is_only_ever_opened_for_reading(tk, tmp_path, monkeypatch):
    import sqlite3
    con = sqlite3.connect(tmp_path / "app.db")
    con.executescript("CREATE TABLE strategies(id TEXT, name TEXT, symbol TEXT, notes TEXT, tags TEXT, config TEXT, updated_at TEXT);"
                      "CREATE TABLE runs(id TEXT, kind TEXT, status TEXT, name TEXT, summary TEXT, config TEXT, engine_version TEXT, synthetic INT, created_at TEXT, finished_at TEXT);"
                      "CREATE TABLE findings(id INTEGER, symbol TEXT, statement TEXT, evidence TEXT, numbers TEXT, period_start TEXT, period_end TEXT, tags TEXT, created_at TEXT, run_id TEXT);"
                      "INSERT INTO strategies VALUES('s1','Morning call','SPY','a note','[]','{\"name\":\"Morning call\",\"symbol\":\"SPY\",\"legs\":[]}','2026-01-01');"
                      "INSERT INTO findings VALUES(3,'SPY','SPY closed higher after down days','strong','{\"n\": 120}','2020-01-01','2024-01-01','[]','2026-01-02',NULL);")
    con.commit()
    con.close()
    opened = []
    real = sqlite3.connect
    monkeypatch.setattr(sqlite3, "connect", lambda *a, **k: (opened.append((a, k)), real(*a, **k))[1])
    listed = tk.call("list_research")
    assert {i["ref"] for i in listed["items"]} == {"strategy:s1", "finding:3"}
    assert tk.call("get_research", {"ref": "strategy:s1"})["name"] == "Morning call"
    assert tk.call("get_research", {"ref": "finding:3"})["figures"] == {"n": 120}
    assert tk.call("get_research", {"ref": "strategy:s1'; DROP TABLE strategies;--"})["error"]["kind"] == "not_found"
    assert opened and all("mode=ro" in str(a[0]) and k.get("uri") is True for a, k in opened)


# ----------------------------------------------------------------------------- the size limit of the folder of results
def counting(tk) -> list:
    """Every calculation the runner is asked for, by name; the real runner still does it."""
    asked, run = [], tk.runner.run
    tk.runner.run = lambda name, payload, seconds: (asked.append(name), run(name, payload, seconds))[1]
    return asked


def limited(tk, n_bytes: int) -> None:
    import dataclasses
    tk.limits = dataclasses.replace(tk.limits, results_mb=n_bytes / T.MB)


def held(tk) -> dict:
    return {p.name: p.stat().st_size for p in Path(tk.results.root).iterdir()}


def test_at_the_size_limit_nothing_is_calculated_and_stored_results_stay_readable(tk):
    rid = tk.call("run_study", {"plan": F.NOON})["result_id"]
    before = held(tk)
    size = sum(before.values())
    assert tk.results.size() == size and len(before) == 2
    limited(tk, size)                                   # exactly at the limit
    asked = counting(tk)
    out = tk.call("run_study", {"plan": F.UP_DAY})
    err = out["error"]
    assert err["kind"] == "limit" and asked == [], out   # refused before the runner was called
    assert f"({size:,} bytes)" in err["message"] and f"its limit is {size / T.MB:,.10g} MB ({size:,} bytes; here 1 MB is 1,048,576 bytes)" in err["message"]
    assert "never deletes a result" in err["message"] and "--results-mb" in err["message"]
    # V11, after the evaluation: the folder is named without its path on this machine (an AI client reads the message)
    assert str(tk.results.root) not in err["message"] and str(Path(tk.results.root).parent) not in err["message"]
    assert "the results folder (--results-dir; by default plan_results in the data folder)" in err["message"]
    # the same plan again is refused too: nothing is replaced, nothing is deleted
    # V13 (saved-results-1): the same plan on the same data and code is answered from its stored record, so nothing is
    # calculated even at the limit; the record and its listing entry are unchanged, the repeat is only noted beside them
    again = tk.call("run_study", {"plan": F.NOON})
    assert again["result_id"] == rid and "reused" in again and asked == []
    assert {k: v for k, v in held(tk).items() if not k.endswith(".asked.jsonl")} == before
    before = held(tk)
    assert tk.call("get_result", {"result_id": rid})["status"] == "confirmed"
    assert tk.call("get_rows", {"result_id": rid, "which": "hits"})["total"] == 7 and asked == ["rows"]
    assert tk.call("chart_data", {"result_id": rid})["chart"] == "bars"
    assert tk.call("list_research", {"kind": "result"})["items"][0]["ref"] == f"result:{rid}"
    assert tk.call("get_research", {"ref": f"result:{rid}"})["result_id"] == rid
    assert held(tk) == before


def test_under_the_size_limit_a_plan_runs(tk):
    tk.call("run_study", {"plan": F.NOON})
    limited(tk, tk.results.size() + 1)
    out = tk.call("run_study", {"plan": F.UP_DAY})
    assert out["status"] == "confirmed" and len(held(tk)) == 4
    assert tk.call("run_study", {"plan": {**F.UP_DAY, "assumptions": ["a third"]}})["error"]["kind"] == "limit" and len(held(tk)) == 4


def test_the_short_listing_files_count_toward_the_size(tk):
    rid = tk.call("run_study", {"plan": F.NOON})["result_id"]
    files = held(tk)
    assert files[f"{rid}.head.json"] > 0 and tk.results.size() == files[f"{rid}.json"] + files[f"{rid}.head.json"]
    limited(tk, files[f"{rid}.json"] + 1)               # room for the result alone, not with its listing entry
    assert tk.call("run_study", {"plan": F.UP_DAY})["error"]["kind"] == "limit"


def test_a_missing_folder_of_results_holds_nothing(tk):
    assert not Path(tk.results.root).exists() and tk.results.size() == 0
    limited(tk, 1)                                      # one byte: an empty folder is under it
    assert tk.call("run_study", {"plan": F.NOON})["status"] == "confirmed"
    assert tk.call("run_study", {"plan": F.UP_DAY})["error"]["kind"] == "limit"


def test_the_size_limit_is_told_to_the_model(tk):
    assert tk.call("describe_data")["limits"]["stored_results"].startswith(
        "at most 2,048 MB in all; at that size run_study, run_backtest and run_backtests are refused until results are deleted or the limit is raised")


def test_at_the_size_limit_a_backtest_is_refused_before_it_runs(store, tmp_path):  # noqa: F811
    tk = T.Toolkit(store=store, results=tmp_path / "plan_results", runner=Inline(store.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results")
    plan = {"kind": "backtest", "symbol": "SPY", "legs": [CALL], "entry": {"at": ["10:00"]}, "exits": {"time": "15:55"}, "costs": FREE}
    rid = tk.call("run_backtest", {"plan": plan})["result_id"]
    before = held(tk)
    limited(tk, tk.results.size())
    asked = counting(tk)
    out = tk.call("run_backtest", {"plan": {**plan, "exits": {"time": "12:00"}}})
    assert out["error"]["kind"] == "limit" and asked == [] and held(tk) == before
    assert tk.call("get_trades", {"result_id": rid})["total"] >= 1 and tk.call("get_result", {"result_id": rid})["result_id"] == rid


def test_an_infinite_limit_never_refuses_and_large_limits_read_plainly(tk):
    import dataclasses
    assert T.mb_text(1500000) == "1,500,000" and T.mb_text(2048) == "2,048" and T.mb_text(0.001) == "0.001"
    tk.limits = dataclasses.replace(tk.limits, results_mb=1500000.0)  # before the first describe_data (its answer is kept)
    assert tk.call("describe_data")["limits"]["stored_results"].startswith("at most 1,500,000 MB in all")
    tk.limits = dataclasses.replace(tk.limits, results_mb=float("inf"))
    assert tk.call("run_study", {"plan": F.NOON})["status"] == "confirmed"      # no OverflowError from int(inf)
    assert tk.call("run_study", {"plan": F.UP_DAY})["status"] == "confirmed"


def test_the_refusal_names_the_flag_only_for_the_mcp_server(tk):
    tk.call("run_study", {"plan": F.NOON})
    limited(tk, tk.results.size())
    msg = tk.call("run_study", {"plan": F.UP_DAY})["error"]["message"]
    assert "start Strata with a larger limit" not in msg
    assert "If Strata runs as the MCP server, it can instead be started again with a larger `--results-mb`." in msg
