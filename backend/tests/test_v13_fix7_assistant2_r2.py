"""V13 fix round 7, held-out users r2 (assistant): re-run provenance, the level of `stale`, the sessions only one result of a
comparison traded, a result run as one of several. SYNTHETIC records only."""
from __future__ import annotations

import json

from strata.plan import affected as AF
from strata.plan import library as L
from strata.plan import toolkit as T


def _facts(rid: str, parts: dict, created: str) -> dict:
    return {"id": rid, "kind": "backtest", "symbol": "SPY", "asset_class": None, "created": created, "parts": parts, "costs": {}, "size": {}}


def test_only_the_later_of_two_identical_runs_says_it_is_the_same_plan_run_again():
    # users r2 A9: two results each claimed to be "the same plan as <the other>, run again"
    parts = {"legs[0]": "sell 1 put", "exits.time": "close it at 15:55 New York time"}
    first = _facts("aaaaaaaaaaaa", parts, "2026-12-07T13:03:00")
    again = _facts("bbbbbbbbbbbb", parts, "2026-12-11T07:48:00")
    assert L._sibling(again, [first, again]) is first
    assert L.subtitle_between(again, L._sibling(again, [first, again])) == "the same plan as aaaaaaaaaaaa, run again"
    assert L._sibling(first, [first, again]) is None
    assert L.subtitle_between(first, L._sibling(first, [first, again])) == ""


def test_the_earlier_run_still_names_what_differs_from_a_changed_plan():
    base = {"legs[0]": "sell 1 put", "exits.time": "close it at 12:55 Los Angeles time (15:55 New York time) on the entry day"}
    first = _facts("aaaaaaaaaaaa", base, "2026-12-07T13:03:00")
    changed = _facts("cccccccccccc", {**base, "exits.time": "close it at 12:30 Los Angeles time (15:30 New York time) on the entry day"},
                     "2026-12-11T07:48:00")
    assert L._sibling(first, [first, changed]) is changed  # a different plan is a sibling either way: each says what it does differently


def test_stale_level_is_affected_when_a_named_correction_applies_and_older_when_only_the_version_sentence_does():
    version = "It was calculated by engine 7.1.0; the current engine is 7.2.4."
    fix = "May be affected: a session on which a condition could not be checked is now in neither the count nor the baseline."
    older = T.with_stale_level({"engine": "7.1.0", "current": "7.2.4", "reasons": [version], "can_rerun": True}, [version])
    assert older["level"] == "older" and older["reasons"] == [version]
    named = T.with_stale_level({"engine": "7.1.0", "current": "7.2.4", "reasons": [version, fix], "can_rerun": True}, [version, fix])
    assert named["level"] == "affected"
    data = "Its period has no end date, and 3 sessions were stored after its last one (2026-12-04)."
    added = T.with_stale_level({"engine": "7.2.4", "current": "7.2.4", "reasons": [data], "can_rerun": True}, [])
    # V13 fix9 contract C-C: running it again would change it (more sessions), but no correction applies: its own level, "data"
    assert added["level"] == "data"
    assert T.with_stale_level(None, []) is None


def test_stale_level_reaches_the_tool_and_the_library_from_the_stored_record(tmp_path, monkeypatch):
    # SYNTHETIC: a record stored by an engine with no recorded version; plan/affected.py decides its reasons, read and not changed
    rec = {"result_id": "dddddddddddd", "kind": "study", "symbol": "SPY", "status": "confirmed", "engine_version": None, "plan": {}}
    p = tmp_path / "dddddddddddd.json"
    p.write_text(json.dumps(rec))
    AF.clear()
    st = T.stale_with_level(p, None)
    assert st is not None and st["level"] in ("affected", "older")
    expect = "affected" if len(AF.engine_reasons(rec, None)) > 1 else "older"
    assert st["level"] == expect
    monkeypatch.setattr(L, "results_dir", lambda: tmp_path)
    monkeypatch.setattr(L, "_market_store", lambda: None)
    assert L.stale_of("dddddddddddd")["level"] == expect


def test_a_pair_that_matches_on_shared_sessions_says_where_its_totals_differ():
    # users r2 A5: $738 and $203, the same on 708 shared sessions, apart by one trade on 31 Mar 2025 (SYNTHETIC figures)
    from strata.plan import compare as C
    a = {"2025-03-28": 10.0, "2025-03-31": 535.0, "2025-04-01": -5.0}
    b = {"2025-03-28": 10.0, "2025-04-01": -5.0}
    p = C.paired(a, b, "a", "b", "Original", "Run again")
    assert p["alone"] == {"a": {"sessions": 1, "net": 535.0}, "b": {"sessions": 0, "net": 0.0}}
    assert "made exactly the same on every one" in p["verdict"]
    assert "Their totals differ only by what was traded alone: Original on 1 session the other did not trade ($535.00)." in p["verdict"]
    same = C.paired(b, dict(b), "a", "b", "A", "B")
    assert "differ only" not in same["verdict"]


def test_uncommon_lists_the_sessions_outside_the_shared_ones_with_their_net_and_one_sentence():
    from strata.plan import compare as C
    ps = {"x": {"2025-03-28": 10.0, "2025-03-31": 535.0, "2025-04-01": -5.0}, "y": {"2025-03-28": 10.0, "2025-04-01": -5.0}}
    common = ["2025-03-28", "2025-04-01"]
    names = {"x": "Original", "y": "Run again"}
    unc = C.uncommon(ps, common, names, names)
    assert [{k: u[k] for k in ("id", "label", "sessions", "net")} for u in unc] == [{"id": "x", "label": "Original", "sessions": 1, "net": 535.0}]
    words = C.uncommon_words(unc, ps, common, names)
    assert words.startswith("Outside the 2 sessions all of them traded, Original traded 1 session that not all the others did (on ")
    assert "for $535.00" in words and words.endswith("On the shared sessions they made the same, so their totals differ only by these.")
    assert "no session made a difference" not in words
    assert C.uncommon({}, [], {}, {}) == [] and C.uncommon_words([], {}, [], {}) is None
    assert C.uncommon({"x": dict(ps["y"]), "y": dict(ps["y"])}, common, names, names) == []


def test_a_result_run_as_one_of_several_settings_names_the_batch_and_links_the_comparison(tmp_path, monkeypatch):
    # users r2 A10 / C-6: SYNTHETIC heads of one run_backtests call of 3 settings (one withheld) and an unrelated result
    def head(rid: str, index: int | None, status: str = "confirmed", bid: str = "b1a235c4ceda") -> dict:
        h = {"result_id": rid, "kind": "backtest", "created": "2026-12-11T07:00:00", "question": "q", "symbol": "SPY", "status": status,
             "origin": {"batch": {"id": bid, "index": index, "of": 3, "label": f"setting {index}"}} if index is not None else {}}
        (tmp_path / f"{rid}.head.json").write_text(json.dumps(h))
        return h
    head("aaaaaaaaaaa1", 0)
    head("aaaaaaaaaaa2", 1, "withheld")
    head("aaaaaaaaaaa3", 2)
    head("bbbbbbbbbbbb", None)
    monkeypatch.setattr(L, "results_dir", lambda: tmp_path)
    rec = {"result_id": "aaaaaaaaaaa3", "kind": "backtest", "origin": {"batch": {"id": "b1a235c4ceda", "index": 2, "of": 3, "label": "setting 2"}}}
    assert L.batch_view(rec) == {"size": 3, "stored": 3, "compare": "/compare?ids=aaaaaaaaaaa1,aaaaaaaaaaa3"}
    assert L.batch_view({"result_id": "bbbbbbbbbbbb", "kind": "backtest", "origin": {}}) is None


def test_a_result_run_with_a_button_on_a_page_is_not_said_to_be_made_by_the_assistant(tmp_path):
    # users r2 A9: re-runs made with a button were labelled "Made in one session of the website's research assistant"
    import types
    kit = T.Toolkit(store=types.SimpleNamespace(root=tmp_path), results=tmp_path / "r", runner=object(), db_path=tmp_path / "db",
                    runs_dir=tmp_path / "runs", origin={"via": "website", "conversation": None})
    assert "by" not in kit._origin([])
    with kit.made_by("page"):
        o = kit._origin([], again="aaaaaaaaaaaa")
    assert o["by"] == "page" and o["run_again_from"] == "aaaaaaaaaaaa" and o["via"] == "website"
    assert "by" not in kit._origin([])  # only inside the block
    assert L._source_of(o) == ("website", "you, from a page of this website")
    assert L._source_of({"via": "website"}) == ("website", "the website's own research assistant")
    e = {"kind": "backtest", "title": "q", "_origin": o}
    assert L._group_words("session", [e], "website", "", "")[1] == "Made by you, from a page of this website."
    assert L._group_words("session", [{**e, "_origin": {"via": "website"}}], "website", "", "")[1] == \
        "Made in one session of the website's research assistant."
