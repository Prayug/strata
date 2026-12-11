"""V13 (saved-results-1..4): the same question again, staleness, every result listed, one writer per new id.

- The same plan on unchanged data with unchanged code is answered from its stored record: nothing is calculated, and the stored
  record (figures, engine, date, question, conversation) and its listing entry are not changed; the repeat is noted beside them.
- When the data, the engine version or the calculation code differ, the new calculation is stored under a new id and the old
  record stays as it was. A withheld record is not reused. STRATA_NO_RESULT_CACHE=1 switches reuse off.
- `stale` (the staleness contract) is worked out when a record is read and never written into it.
- list_research reads every stored result, not only the 500 most recent.
- Two writers of one new id: exactly one record is stored, whole, with its own listing entry.
- An older run's notices: the maximum drawdown that left out the fall from the starting capital.

Every store here is a temporary one holding SYNTHETIC prices."""
from __future__ import annotations

import json
import threading
from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest

from strata.core import calendar as cal
from strata.data.store import MarketStore, SymbolMeta
from strata.plan import affected as AF
from strata.plan import toolkit as T
from strata.plan.worker import Inline

SYM = "AUDR"
DAYS = [d for d in (date(2024, 1, 2) + timedelta(days=i) for i in range(140)) if cal.is_trading_day(d)][:61]
PLAN = {"kind": "study", "symbol": SYM, "measure": {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": "open"}}}


def _daily(days: list[date]) -> pl.DataFrame:
    o = np.full(len(days), 100.0)
    c = np.where(np.arange(len(days)) % 3 == 0, 99.0, 101.0)
    return pl.DataFrame({"date": days, "open": o, "high": np.maximum(o, c) + 0.5, "low": np.minimum(o, c) - 0.5, "close": c, "volume": np.full(len(days), 1e6)})


@pytest.fixture
def kit(tmp_path, monkeypatch) -> T.Toolkit:
    monkeypatch.delenv(T.NO_REUSE_ENV, raising=False)
    AF.clear()
    s = MarketStore(tmp_path / "market")
    s.upsert_symbol(SymbolMeta(symbol=SYM, name="synthetic fixture", has_options=False))
    s.write_daily(SYM, _daily(DAYS[:60]), provider="import")
    s.rebuild_manifest(SYM)
    tk = T.Toolkit(store=s, results=tmp_path / "plan_results", runner=Inline(s.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results",
                   origin={"via": "mcp", "conversation": "aaaaaaaaaaaa"})
    return tk


def counting(tk) -> list:
    asked, run = [], tk.runner.run
    tk.runner.run = lambda name, payload, seconds: (asked.append(name), run(name, payload, seconds))[1]
    return asked


def files(tk) -> dict:
    return {p.name: p.read_bytes() for p in tk.results.root.iterdir()}


def test_the_same_plan_asked_again_is_answered_from_the_stored_record_which_is_not_changed(kit):
    asked = counting(kit)
    first = kit.call("run_study", {"plan": PLAN, "question": "first question"})
    before = files(kit)
    kit.origin = {"via": "mcp", "conversation": "bbbbbbbbbbbb"}
    again = kit.call("run_study", {"plan": PLAN, "question": "another question"})
    assert asked == ["study"], "the second request calculated nothing"
    assert again["result_id"] == first["result_id"] and again["figures"] == first["figures"] and "made " in again["reused"]
    assert "reused" not in first
    after = files(kit)
    assert {k: v for k, v in after.items() if not k.endswith(".asked.jsonl")} == before, "record and listing entry byte for byte unchanged"
    rec = json.loads(before[f"{first['result_id']}.json"])
    assert rec["question"] == "first question" and rec["origin"]["conversation"] == "aaaaaaaaaaaa" and rec["code_fingerprint"] == T.code_fingerprint()
    noted = kit.results.asked_again(first["result_id"])
    assert [(n["question"], n["origin"]["conversation"]) for n in noted] == [("another question", "bbbbbbbbbbbb")]


def test_a_changed_engine_or_code_is_calculated_again_and_stored_beside_the_old_record(kit, monkeypatch):
    import strata.config as C
    asked = counting(kit)
    first = kit.call("run_study", {"plan": PLAN, "question": "q"})
    kept = files(kit)
    monkeypatch.setattr(C, "ENGINE_VERSION", C.ENGINE_VERSION + "-next")
    newer = kit.call("run_study", {"plan": PLAN, "question": "q"})
    # the fingerprint is worked out once, when the toolkit is imported (V13 fix7, review 2 R2-2): another code is another value of it
    monkeypatch.setattr(T, "_CODE_AT_IMPORT", "another-code-fingerprint")
    other_code = kit.call("run_study", {"plan": PLAN, "question": "q"})
    assert asked == ["study"] * 3
    assert len({first["result_id"], newer["result_id"], other_code["result_id"]}) == 3
    now = files(kit)
    assert all(now[k] == v for k, v in kept.items()), "the older records are unchanged"


def test_data_stored_since_gives_a_new_id_even_before_it_is_committed_and_the_old_record_stays(kit):
    asked = counting(kit)
    first = kit.call("run_study", {"plan": PLAN})
    kept = files(kit)
    kit.store.write_daily(SYM, _daily(DAYS[:61]), provider="import")  # one more session, written and not committed
    second = kit.call("run_study", {"plan": PLAN})
    assert asked == ["study", "study"] and second["result_id"] != first["result_id"]
    assert all(files(kit)[k] == v for k, v in kept.items())


def test_a_withheld_record_is_never_reused_and_stays_as_it_was(kit, monkeypatch):
    from strata.plan import recheck
    real = recheck.calculate

    def wrong(plan, store=None):
        out = real(plan, store)
        out["measure"] = {**out["measure"], "k": out["measure"]["k"] + 1}
        return out
    monkeypatch.setattr(recheck, "calculate", wrong)
    held = kit.call("run_study", {"plan": PLAN, "question": "held"})
    assert held["status"] == "withheld"
    kept = files(kit)
    monkeypatch.setattr(recheck, "calculate", real)
    asked = counting(kit)
    again = kit.call("run_study", {"plan": PLAN, "question": "again"})
    assert asked == ["study"] and again["status"] == "confirmed" and "reused" not in again
    assert again["result_id"] != held["result_id"], "the confirmed calculation is stored beside the withheld one"
    assert all(files(kit)[k] == v for k, v in kept.items())
    third = kit.call("run_study", {"plan": PLAN, "question": "third"})
    assert asked == ["study"] and third["result_id"] == again["result_id"] and "reused" in third


def test_reuse_switched_off_calculates_again_and_never_replaces(kit, monkeypatch):
    asked = counting(kit)
    first = kit.call("run_study", {"plan": PLAN, "question": "one"})
    kept = files(kit)
    monkeypatch.setenv(T.NO_REUSE_ENV, "1")
    second = kit.call("run_study", {"plan": PLAN, "question": "two"})
    assert asked == ["study", "study"] and second["result_id"] != first["result_id"] and "reused" not in second
    assert all(files(kit)[k] == v for k, v in kept.items())
    assert json.loads((kit.results.root / f"{second['result_id']}.json").read_text())["question"] == "two"


def test_run_again_always_calculates_and_names_the_record_it_came_from(kit):
    first = kit.call("run_study", {"plan": PLAN, "question": "one"})
    rec = kit.results.load(first["result_id"])
    rec["kind"], rec["plan"] = "backtest", PLAN  # run_again takes backtests only: refused in words, nothing stored
    assert "error" in kit.run_again(rec)
    assert sorted(p.name for p in kit.results.root.glob("*.json")) == sorted([f"{first['result_id']}.json", f"{first['result_id']}.head.json"])


def test_two_writers_of_one_new_id_store_exactly_one_whole_record_with_its_own_listing_entry(tmp_path):
    store = T.ResultStore(tmp_path / "plan_results")
    rid = "0123456789ab"
    won: list[str] = []

    def write(q: str) -> None:
        if store.create(rid, {"result_id": rid, "question": q, "rows": list(range(50_000))}, {"result_id": rid, "question": q}):
            won.append(q)

    threads = [threading.Thread(target=write, args=(q,)) for q in ("a", "b", "c", "d")]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(won) == 1
    rec = json.loads((tmp_path / "plan_results" / f"{rid}.json").read_text())
    head = json.loads((tmp_path / "plan_results" / f"{rid}.head.json").read_text())
    assert rec["question"] == head["question"] == won[0] and len(rec["rows"]) == 50_000
    assert not store.create(rid, {"result_id": rid, "question": "late"}, {"result_id": rid, "question": "late"})
    assert json.loads((tmp_path / "plan_results" / f"{rid}.json").read_text())["question"] == won[0]
    assert [p.name for p in (tmp_path / "plan_results").iterdir() if p.suffix == ".tmp"] == []


def test_list_research_finds_and_counts_every_stored_result_not_only_the_500_most_recent(kit):
    root = kit.results.root
    root.mkdir(parents=True, exist_ok=True)
    for i in range(520):
        rid = f"{i:012x}"
        head = {"result_id": rid, "kind": "study", "created": f"2026-01-01T00:{i // 60:02d}:{i % 60:02d}+00:00", "question": f"synthetic question number {i:04d}",
                "symbol": SYM, "status": "confirmed", "headline": "synthetic", "engine_version": AF.current()}
        (root / f"{rid}.json").write_text(json.dumps({**head, "plan": PLAN, "sessions": {"last": DAYS[59].isoformat()}}))
        (root / f"{rid}.head.json").write_text(json.dumps(head))
    out = kit.call("list_research", {"kind": "result", "limit": 50})
    assert out["total"] == 520 and out["items"][0]["ref"] == f"result:{519:012x}", "newest first, by when each was made"
    found = kit.call("list_research", {"kind": "result", "search": "number 0007"})
    assert [i["ref"] for i in found["items"]] == [f"result:{7:012x}"]
    assert found["items"][0]["stale"] is None


def test_stale_is_null_for_a_current_result_and_says_how_many_sessions_were_stored_since(kit):
    first = kit.call("run_study", {"plan": PLAN})
    got = kit.call("get_result", {"result_id": first["result_id"]})
    assert got["stale"] is None and "stale_next" not in got
    kept = files(kit)
    kit.store.write_daily(SYM, _daily(DAYS[:61]), provider="import")
    kit.store.rebuild_manifest(SYM)
    AF.clear()
    got = kit.call("get_result", {"result_id": first["result_id"]})
    # users r2 C-3: `level` is "affected" when running it again would change it (here: a session stored after its open period)
    assert got["stale"] == {"engine": AF.current(), "current": AF.current(), "can_rerun": True, "level": "affected",
                            "reasons": [f"Its period has no end date, and 1 session was stored after its last one ({DAYS[59].isoformat()})."]}
    assert "stale_next" in got and files(kit) == kept, "staleness is never written into the record"
    listed = kit.call("list_research", {"kind": "result"})
    assert listed["items"][0]["stale"] == got["stale"]


def _bt(engine, trades, **extra) -> dict:
    return {"result_id": "abcdefabcdef", "kind": "backtest", "status": "confirmed", "engine_version": engine, "symbol": "SPY",
            "plan": {"kind": "backtest", "symbol": "SPY", "period": {"start": "2024-01-02", "end": "2024-01-31"}, "legs": [{"strike": {"type": "delta"}}], "positions": []},
            "period": {"tested": {"end": "2024-01-31"}}, "_trades": trades, **extra}


def test_reasons_come_from_the_table_of_fixes_decided_from_the_record_when_they_can_be():
    lone = [{"entry_date": "2024-01-02", "entry_time": "2024-01-02T10:00", "exit_time": "2024-01-02T11:00", "exit_kind": "on_time"},
            {"entry_date": "2024-01-03", "entry_time": "2024-01-03T10:00", "exit_time": "2024-01-03T11:00", "exit_kind": "on_time"}]
    shared = lone + [{"entry_date": "2024-01-03", "entry_time": "2024-01-03T10:30", "exit_time": "2024-01-03T12:00", "exit_kind": "on_time"}]
    assert AF.stale(_bt(AF.current(), shared)) is None
    old_lone, old_shared = AF.stale(_bt("7.1.0", lone)), AF.stale(_bt("7.1.0", shared))
    # the engine is now 7.2.1 (fixes/w2-ED patch 1, applied by INT-A), so the 7.2.1 entries apply: the print-age correction
    # (recompute-backtests-2) cannot be decided from stored trades, so any record with trades "may be affected" by it
    assert old_lone["reasons"][0] == f"It was calculated by engine 7.1.0; the current engine is {AF.current()}."
    assert old_lone["reasons"][1:] == ([] if AF._v(AF.current()) < (7, 2, 1) else
                                       ["May be affected: the age of a recorded price is now measured from the start of its bar, which can "
                                        "change which prices count as recent."])
    assert any(r.startswith("Its trades overlap or share a session") for r in old_shared["reasons"])
    unrecorded = AF.stale(_bt(None, [{k: v for k, v in t.items() if k != "exit_kind"} for t in lone]))
    assert unrecorded["engine"] is None and unrecorded["reasons"][0] == AF.NOT_RECORDED
    assert any("do not record how each one was closed" in r for r in unrecorded["reasons"])
    atm = _bt("7.0.3", lone)
    atm["plan"]["legs"] = [{"strike": {"type": "atm"}}]
    assert any(r.startswith("May be affected: \"At the money\"") for r in AF.stale(atm)["reasons"])
    # a correction is applied only once the current engine carries it
    later = [f for f in AF.FIXES if AF._v(f.fixed_in) > AF._v(AF.current())]
    for f in later:
        assert all(f.sentence not in r for r in unrecorded["reasons"])


def test_the_library_lists_and_shows_stale_without_writing_anything(kit, monkeypatch):
    from strata.plan import library as L
    first = kit.call("run_study", {"plan": PLAN, "question": "library"})
    monkeypatch.setattr(L, "results_dir", lambda: kit.results.root)
    monkeypatch.setattr(L, "_market_store", lambda: kit.store)
    monkeypatch.setattr(L, "_db_entries", lambda: [])
    L.clear_cache()
    rec_path = kit.results.root / f"{first['result_id']}.json"
    old = json.loads(rec_path.read_text())
    old.update(result_id="0000000000aa", engine_version=None)
    (kit.results.root / "0000000000aa.json").write_text(json.dumps(old))
    (kit.results.root / "0000000000aa.head.json").write_text(json.dumps({"result_id": "0000000000aa", "kind": "study", "created": "2025-01-01T00:00:00+00:00",
                                                                           "status": "confirmed", "question": "older"}))
    kept = files(kit)
    by = {e["ref"]: e for e in L.entries(kind="result")["entries"]}
    assert by[f"result:{first['result_id']}"]["stale"] is None
    assert by["result:0000000000aa"]["stale"]["reasons"][0] == AF.NOT_RECORDED and by["result:0000000000aa"]["stale"]["can_rerun"] is True
    view = L.result_view("0000000000aa")
    assert view["stale"] == by["result:0000000000aa"]["stale"] and view["asked_again"] == []
    kit.call("run_study", {"plan": PLAN, "question": "asked again"})
    assert [a["question"] for a in L.result_view(first["result_id"])["asked_again"]] == ["asked again"]
    assert {k: v for k, v in files(kit).items() if not k.endswith(".asked.jsonl")} == kept
    L.clear_cache()


def test_the_lab_tool_is_never_answered_from_a_stored_result(kit, monkeypatch):
    def no(*a, **k):
        raise AssertionError("the lab must not go through plan-result reuse")
    monkeypatch.setattr(kit, "_reusable", no)
    monkeypatch.setattr(kit, "_reused", no)
    out = kit.call("lab", {"action": "guide"})
    assert "error" not in out


def test_an_older_run_notes_a_drawdown_that_left_out_the_fall_from_the_starting_capital():
    eq = [99_000.0, 99_500.0, 98_000.0, 99_000.0]
    peak_from_first = np.maximum.accumulate(np.array(eq))
    old_dd = float((np.array(eq) / peak_from_first - 1).min())  # how engines before 7.2.0 worked it out: -1.51%
    run = {"metrics": {"max_drawdown": old_dd, "max_drawdown_dollars": -1500.0}, "series": {"equity": eq},
           "config": {"capital": {"initial_capital": 100_000.0}}}
    (n,) = AF.notices(run)
    assert "(-1.51%, -$1,500)" in n and "gives -2.00% (largest fall -$2,000)" in n and "not changed" in n
    run["metrics"]["max_drawdown"] = -0.02
    assert AF.notices(run) == []
    assert AF.notices({"metrics": {}, "series": {}}) == []


def test_run_backtests_answers_each_identical_plan_from_its_stored_record(tmp_path, monkeypatch):
    from strata.plan import backtest as B
    from tests.test_v11_backtest import CALL, FREE, make_store, stub_audit
    monkeypatch.delenv(T.NO_REUSE_ENV, raising=False)
    monkeypatch.setattr(B, "_default_auditor", lambda: stub_audit)
    st = make_store(tmp_path / "market")  # SYNTHETIC option prices
    tk = T.Toolkit(store=st, results=tmp_path / "plan_results", runner=Inline(st.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results")
    asked = counting(tk)
    one = {"kind": "backtest", "symbol": "SPY", "legs": [CALL], "entry": {"at": ["10:00"]}, "exits": {"time": "15:55"}, "costs": FREE}
    two = {**one, "exits": {"time": "15:00"}}
    first = tk.call("run_backtests", {"plans": [one, two]})
    assert asked == ["backtest", "backtest"] and all(x["status"] == "confirmed" and "reused" not in x for x in first["results"])
    kept = files(tk)
    again = tk.call("run_backtests", {"plans": [two, one]})
    assert asked == ["backtest", "backtest"], "nothing calculated again"
    assert [x["result_id"] for x in again["results"]] == [x["result_id"] for x in reversed(first["results"])]
    assert all("reused" in x for x in again["results"]) and again["comparison"]["results"]
    assert {k: v for k, v in files(tk).items() if not k.endswith(".asked.jsonl")} == kept
    old_id = first["results"][0]["result_id"]
    rerun = tk.run_again(tk.results.load(old_id))
    assert asked == ["backtest"] * 3, "run_again always calculates"
    assert rerun["result_id"] != old_id and files(tk)[f"{old_id}.json"] == kept[f"{old_id}.json"], "stored beside, the old record unchanged"
