"""V11, after the evaluation: what a user or an AI client is shown of a WITHHELD result.

A withheld result is not an answer. Everything shown of it is either free of the values that the run or either calculation
produced, or inside ONE clearly labelled place for unconfirmed values: `unconfirmed` in what the tools return (and what the
MCP server serves), "TECHNICAL DETAILS" in what `python -m strata.plan run / show` prints. What may be said freely: that the
result is withheld, the names of the checks that failed, how many items failed a check and what share of those checked that
is, and what the two calculations differ in, in plain words. A check's `checked` count is never said: it is often the
withheld record's own count of trades. The stored record keeps everything.

Each record is made by the application's own code on the suite's synthetic stores, with one input of a check changed (the
audit's output, the second study calculation, or the second calculation of a backtest's entry moments), as
backend/tests/e2e_v11_states.py does. Records written by the code as it was evaluated (before these corrections) are below
as they were stored, cut down to what is read of them."""
from __future__ import annotations

import json
import re

import pytest

from strata.ai import toolagent as TA
from strata.plan import __main__ as CLI
from strata.plan import backtest as B, result as R, toolkit as T
from strata.plan.worker import Inline
from tests import v11_fixture as F
from tests.test_v11_backtest import DAYS, store  # noqa: F401 - the fixture of the option store
from tests.test_v11_toolkit_backtest import bt

pytest.importorskip("strata.plan.audit")

LATE_DETAIL = ("19 of 57 time exits filled after the plan's time (a leg had no recorded price at that minute) but within the session; a time exit "
               "later than the session's close fails")
MISSED_DETAIL = "for 109 sampled trades (of 109) the underlying's move and the position's recorded prices were followed minute by minute"
LATE_EXAMPLE = {"trade": 7, "exit_time": "2024-03-27T15:59:00-04:00", "note": "example text of late_exits"}
MISSED_EXAMPLE = {"trade": 3, "note": "example text of missed_exits"}
TOP = {"result_id", "kind", "status", "reading", "parts", "assumptions", "conventions", "headline", "notes", "check", "next", "unconfirmed"}
SHOWN = ("plan", "question", "created")  # what get_result adds: the plan as asked, the user's words, when
# V13 staleness contract (get_result): `stale` says in words why this engine on today's data would not calculate the same record, and
# `stale_next` what to do about it; neither carries a figure of the withheld result
SHOWN += ("stale", "stale_next")


def _kit(store, tmp_path):  # noqa: F811
    return T.Toolkit(store=store, results=tmp_path / "plan_results", runner=Inline(store.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results")


def _audit_with(monkeypatch, change):
    """The real audit, with its output changed by `change`; the backtest's own code then judges it."""
    real = B._default_auditor()

    def changed(*a, **kw):
        return change(dict(real(*a, **kw)))
    monkeypatch.setattr(B, "_default_auditor", lambda: changed)


def _agent_env(tmp_path, monkeypatch, kit):
    from strata.api import db
    from strata.api.settings import set_setting
    from strata.config import override_settings
    override_settings(data_dir=tmp_path)
    db.init_db()
    script = tmp_path / "scripted_llm.json"
    monkeypatch.setenv("STRATA_SCRIPTED_LLM", str(script))
    set_setting("llm.provider", "scripted")
    set_setting("ai.engine", "tools")
    return TA.ToolAgent(kit=kit), script, db.create_session("t")["id"]


def numbers(text: str) -> set[str]:
    """Every number written in a text, as written (without thousands separators)."""
    return {n.replace(",", "").rstrip(".") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}


def free_part(brief: dict) -> str:
    """What a tool hands over of a withheld result outside `unconfirmed` and outside what the plan itself says."""
    return json.dumps({k: brief.get(k) for k in ("headline", "notes", "check", "next")})


def cli_free_part(brief: dict) -> str:
    """What the command line prints of a withheld result after its WITHHELD line (which names the result's id) up to the line that
    opens the technical details."""
    lines = CLI._lines(brief)
    start = next(i for i, x in enumerate(lines) if x.startswith("WITHHELD"))
    end = next((i for i, x in enumerate(lines) if x.startswith("TECHNICAL DETAILS")), len(lines))
    return "\n".join(lines[start + 1:end])


def assert_withheld_shape(brief: dict) -> None:
    assert brief["status"] == "withheld"
    assert set(brief) <= TOP | set(SHOWN), set(brief) - TOP - set(SHOWN)
    assert list(brief["unconfirmed"])[0] == "what_this_is" and brief["unconfirmed"]["what_this_is"] == T.UNCONFIRMED
    assert brief["check"]["agree"] is False and set(brief["check"]) <= {"method", "agree", "differ_in", "differences_total", "failed"}
    assert not any(any(ch.isdigit() for ch in n) for n in brief["notes"])
    assert brief["headline"].endswith("the result's technical details (for an AI client: under `unconfirmed` in the result); none of those values is an answer.")


# ----------------------------------------------------------------------------- the words of a failed check
def test_a_failed_check_is_said_by_how_many_failed_and_their_share_never_by_the_count_checked():
    w = R.failed_check_in_words
    assert w({"name": "exits", "checked": 704, "failed": 1}) == "1 failed (under 1% of those checked)"
    assert w({"name": "exits", "checked": 71, "failed": 22}) == "22 failed (about 31% of those checked)"
    # V11, after the evaluation: when every item checked failed, the number failed IS the count checked: no number is said
    assert w({"name": "exits", "checked": 154, "failed": 154}) == "all of those checked failed" == R.ALL_FAILED
    assert w({"name": "late_exits", "checked": 1, "failed": 1}) == "all of those checked failed"
    assert w({"name": "exits", "checked": 1000, "failed": 996}) == "996 failed (over 99% of those checked)"
    assert w({"name": "exits", "checked": 0, "failed": 3}) == "3 failed" and w({"name": "exits", "checked": 42, "failed": 0}) == "failed"
    assert w({"name": "the audit's figures equal the record's", "checked": 42, "failed": 1}) == "1 figure differs"
    assert w({"name": "the audit's figures equal the record's", "checked": 42, "failed": 4}) == "4 figures differ"
    # the check of the entry moments: its `failed` counts differences and its `checked` was one calculation's disputed count
    assert w({"name": "the two calculations of the entry moments agree", "checked": 42, "failed": 3}) == "the two calculations pick different sessions or minutes"
    for c in ({"name": "exits", "checked": 704, "failed": 1}, {"name": "exits", "checked": 71, "failed": 22}, {"name": "exits", "checked": 42, "failed": 41}):
        assert str(c["checked"]) not in numbers(w(c)), w(c)
    assert w({"name": "exits", "checked": None, "failed": None}) == "failed" and w("not a check") == "failed"


# ----------------------------------------------------------------------------- a backtest: two failed audit checks
def test_a_withheld_backtest_headline_names_what_failed_with_its_own_words(store, tmp_path, monkeypatch):  # noqa: F811
    late = {"name": "late_exits", "ok": False, "checked": 57, "failed": 1, "detail": LATE_DETAIL, "examples": [LATE_EXAMPLE]}
    missed = {"name": "missed_exits", "ok": False, "checked": 108, "failed": 1, "detail": MISSED_DETAIL, "examples": [MISSED_EXAMPLE]}

    def two_failed(out):
        out["checks"] = [c for c in out.get("checks") or [] if c.get("name") not in ("late_exits", "missed_exits")] + [late, missed]
        return out
    _audit_with(monkeypatch, two_failed)
    kit = _kit(store, tmp_path)
    r = kit.call("run_backtest", {"plan": bt()})
    rec = kit.results.load(r["result_id"])
    h = rec["headline"]
    assert rec["status"] == "withheld" and r["headline"] == h
    assert h.startswith("Withheld: 2 checks of this backtest failed, so no figure is given.")
    assert '"late_exits": 1 failed (about 2% of those checked)' in h and '"missed_exits": 1 failed (under 1% of those checked)' in h
    assert "57" not in numbers(h) and "108" not in numbers(h) and "checked failed" not in h
    assert "19 of 57" not in h and "time exits" not in h and "109" not in h
    for c in rec["check"]["checks"]:
        if c["detail"]:
            assert c["detail"] not in h and c["detail"][:30] not in h
        for e in c["examples"]:
            assert json.dumps(e)[:30] not in h and str(e)[:30] not in h
    # what the tool hands over: the names and words at the top, the details and examples only under `unconfirmed`
    assert_withheld_shape(r)
    assert r["check"]["failed"] == [{"name": "late_exits", "in_words": "1 failed (about 2% of those checked)"},
                                    {"name": "missed_exits", "in_words": "1 failed (under 1% of those checked)"}]
    assert LATE_DETAIL[:30] not in free_part(r) and "example text" not in free_part(r)
    kept = {c["name"]: c for c in r["unconfirmed"]["checks"]}
    assert kept["late_exits"]["detail"] == LATE_DETAIL and kept["late_exits"]["examples"] == [LATE_EXAMPLE]
    # the record keeps every check as it was
    kept = {c["name"]: c for c in rec["check"]["checks"]}
    assert kept["late_exits"]["detail"] == LATE_DETAIL and kept["late_exits"]["examples"] == [LATE_EXAMPLE]
    assert kept["missed_exits"]["detail"] == MISSED_DETAIL and rec["unconfirmed_figures"]


def test_a_withheld_backtest_keeps_the_notes_that_hold_a_value_of_the_run_with_the_unconfirmed_values(store, tmp_path, monkeypatch):  # noqa: F811
    def one_failed(out):
        out["checks"] = list(out.get("checks") or []) + [{"name": "exits", "ok": False, "checked": 9, "failed": 1, "detail": "d", "examples": []}]
        return out
    _audit_with(monkeypatch, one_failed)
    kit = _kit(store, tmp_path)
    r = kit.call("run_backtest", {"plan": bt()})
    rec = kit.results.load(r["result_id"])
    assert rec["status"] == "withheld" and rec["notes"][0] == "A failed check is a defect to report, not a result."
    assert not any(any(ch.isdigit() for ch in n) for n in rec["notes"]), rec["notes"]
    assert any(n.startswith("The largest size taken was") for n in rec["unconfirmed_notes"]) and any(n.startswith("Costs:") for n in rec["unconfirmed_notes"])
    assert r["notes"] == rec["notes"] and r["unconfirmed"]["notes"] == rec["unconfirmed_notes"]


# ----------------------------------------------------------------------------- a backtest: the audit disputes the number of trades
def test_a_backtest_withheld_with_the_trade_count_in_dispute_never_states_it(store, tmp_path, monkeypatch):  # noqa: F811
    def one_more_trade(out):
        summ = dict(out.get("summary") or {})
        summ["trades"] = int(summ.get("trades") or 0) + 1
        out["summary"] = summ
        for c in out.get("checks") or []:
            if c.get("name") == "exits":
                c.update(ok=False, failed=1)
        return out
    _audit_with(monkeypatch, one_more_trade)
    kit = _kit(store, tmp_path)
    brief = kit.call("run_backtest", {"plan": bt()})
    rec = kit.results.load(brief["result_id"])
    n = rec["unconfirmed_figures"]["trades"]
    figs = next(c for c in rec["check"]["checks"] if c["name"] == "the audit's figures equal the record's")
    exits = next(c for c in rec["check"]["checks"] if c["name"] == "exits")
    assert n == len(DAYS) and f"trades: {n} against {n + 1}" in figs["detail"] and exits["checked"] == n, "the case of the review"
    disputed = {str(n), str(n + 1)}
    assert brief["headline"] == rec["headline"] == R.withheld_headline(rec)
    assert '"exits": 1 failed (about 11% of those checked)' in rec["headline"] and '"the audit\'s figures equal the record\'s": 1 figure differs' in rec["headline"]
    assert not disputed & numbers(rec["headline"]) and f"of {n}" not in rec["headline"]
    assert_withheld_shape(brief)
    assert not disputed & numbers(free_part(brief)), free_part(brief)
    assert not disputed & numbers(cli_free_part(brief)), cli_free_part(brief)
    # the values are kept, under `unconfirmed` and in the printed technical details
    assert brief["unconfirmed"]["figures"]["trades"] == n and brief["unconfirmed"]["entries"]["trades"] == n
    assert any(f"trades: {n} against {n + 1}" in c["detail"] for c in brief["unconfirmed"]["checks"])
    printed = "\n".join(CLI._lines(brief))
    assert f"trades: {n} against {n + 1}" in printed.split("TECHNICAL DETAILS", 1)[1]
    assert "UNCONFIRMED values of a result that failed its checks, not an answer" in printed


# ----------------------------------------------------------------------------- a backtest: the entry moments disagree
def test_a_backtest_whose_entry_moments_disagree_says_where_and_no_count(store, tmp_path, monkeypatch):  # noqa: F811
    first, second = B._calculators()

    def second_drops_the_last(p, s):
        out = dict(second(p, s))
        m = dict(out.get("measure") or {})
        m["rows"] = list(m.get("rows") or [])[:-1]
        m["total"] = len(m["rows"])
        out["measure"] = m
        out["selected"] = list(out.get("selected") or [])[:-1]
        return out
    monkeypatch.setattr(B, "_calculators", lambda: (first, second_drops_the_last))
    kit = _kit(store, tmp_path)
    brief = kit.call("run_backtest", {"plan": bt()})
    rec = kit.results.load(brief["result_id"])
    c = rec["check"]["checks"][0]
    assert rec["status"] == "withheld" and c["name"] == "the two calculations of the entry moments agree" and rec["entries"]["moments"] == len(DAYS)
    # the stored check counts nothing as checked: its `failed` is the number of differences, not of moments
    assert c["checked"] == 0 and c["failed"] == 3 and c["examples"][0]["first"] == len(DAYS)
    # nothing was compiled, read back, run or audited: the method says only what was done, and holds no digit
    assert rec["check"]["method"] == B.METHOD_MOMENTS == brief["check"]["method"]
    assert "nothing further was run" in B.METHOD_MOMENTS and "read back" not in B.METHOD_MOMENTS and "audit" not in B.METHOD_MOMENTS
    assert not any(ch.isdigit() for ch in B.METHOD_MOMENTS)
    assert f"verification: withheld, a check did not pass. {B.METHOD_MOMENTS}" in cli_free_part(brief)
    # a trade number it does not have: never "numbered 1 to 0", and (V11, after the evaluation) answered in the withheld shape,
    # with a warning that names the failed check: no check of its trades failed, since it has none
    missing = _kit(store, tmp_path).call("get_trade", {"result_id": brief["result_id"], "trade": 9999})
    assert list(missing) == ["result_id", "status", "warning", "trade_number", "unconfirmed"] and missing["unconfirmed"] == {"what_this_is": T.UNCONFIRMED, "trade": None}
    page = _kit(store, tmp_path).call("get_trades", {"result_id": brief["result_id"], "offset": 5000})
    assert missing["warning"] == page["warning"] == T.TRADES_WITHHELD_MOMENTS != T.TRADES_WITHHELD and "trades failed" not in T.TRADES_WITHHELD_MOMENTS
    assert "entry moments disagree" in T.TRADES_WITHHELD_MOMENTS and not any(ch.isdigit() for ch in T.TRADES_WITHHELD_MOMENTS + T.TRADES_WITHHELD)
    h = rec["headline"]
    assert h.startswith("Withheld: the two independent calculations of the entry moments do not agree, so nothing was run: they pick different sessions or minutes.")
    assert "The first difference is in the sessions selected: the two calculations pick different sessions." in h
    assert not any(ch.isdigit() for ch in h) and "entry.at" not in h and " / " not in h, h
    assert_withheld_shape(brief)
    assert brief["check"]["failed"] == [{"name": "the two calculations of the entry moments agree", "in_words": "the two calculations pick different sessions or minutes; "
                                         "the first difference is in the sessions selected: the two calculations pick different sessions"}]
    assert not any(ch.isdigit() for ch in free_part(brief)), free_part(brief)
    assert not numbers(cli_free_part(brief)), cli_free_part(brief)
    assert brief["unconfirmed"]["entries"]["moments"] == len(DAYS) and brief["unconfirmed"]["checks"][0]["examples"][0]["second"] == len(DAYS) - 1


# ----------------------------------------------------------------------------- a study
def _second_calculation(monkeypatch, change):
    first, second = R._calculators()

    def changed(p, s):
        return change(p, dict(second(p, s)))
    monkeypatch.setattr(R, "_calculators", lambda: (first, changed))


def test_a_withheld_study_says_what_differs_and_hands_its_counts_over_only_as_unconfirmed(tmp_path, monkeypatch):
    st = F.build(tmp_path)
    kit = T.Toolkit(store=st, results=tmp_path / "plan_results", runner=Inline(st.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results")
    _second_calculation(monkeypatch, lambda p, out: {**out, "selected": list(out.get("selected") or [])[:-1]})
    r = kit.call("run_study", {"plan": F.NOON})
    rec = kit.results.load(r["result_id"])
    h = rec["headline"]
    d = rec["check"]["differences"][0]
    assert rec["status"] == "withheld" and d["where"] == "selected" and isinstance(d["first"], int) and d["first"] == d["second"] + 1
    assert h.startswith("Withheld: two independent calculations of this plan do not agree, so no figure is given.")
    assert "the first is in the sessions selected: the two calculations pick different sessions" in h
    assert f"They differ in {rec['check']['differences_total']} place" in h and " against " not in h
    disputed = {str(d["first"]), str(d["second"])}
    assert not disputed & numbers(h)
    # the brief: the first calculation's counts are no longer in the fields a confirmed result uses
    assert_withheld_shape(r)
    assert not {"selected", "not_evaluable", "sessions", "conditions", "figures"} & set(r)
    assert r["check"]["differ_in"] == ["the sessions selected: the two calculations pick different sessions"]
    assert r["check"]["differences_total"] == rec["check"]["differences_total"]
    assert not disputed & numbers(free_part(r)) and not disputed & numbers(cli_free_part(r))
    un = r["unconfirmed"]
    assert un["selected"] == d["first"] and un["differences"][0] == d and set(un["figures"]) == {"first_calculation", "second_calculation"}
    # the record keeps both calculations and the differences with their values
    assert set(rec["figures"]) == {"first_calculation", "second_calculation"} and {"first", "second", "only_first"} <= set(d)


def test_the_place_of_a_difference_in_plain_words():
    w = R.difference_in_words
    assert w({"where": "conditions[1].true", "what": "the two calculations give different figures", "first": 3, "second": 4}) == \
        "the counts of condition 2: the two calculations give different figures"
    assert w({"where": "measure.percent", "what": "the two calculations give different figures", "first": 58.78, "second": 44.05}) == \
        "the measure: the two calculations give different figures"
    assert w({"where": "groups[after a fall].measure.k", "what": "x", "first": 1, "second": 2}) == "the measure (in one of the groups): x"
    assert w({"where": "measure.mean", "what": "x", "measure": 2}) == "measure 2 of the plan: x"
    assert w("a string") == "another part of the result"


def test_a_study_withheld_on_its_second_measure_holds_that_measures_differences_where_the_headline_says(tmp_path, monkeypatch):
    st = F.build(tmp_path)
    kit = T.Toolkit(store=st, results=tmp_path / "plan_results", runner=Inline(st.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results")

    def statistics_off(p, out):
        if (out.get("measure") or {}).get("type") == "statistics":
            out["measure"] = {**out["measure"], "mean": out["measure"]["mean"] + 0.25}
        return out
    _second_calculation(monkeypatch, statistics_off)
    plan = {**F.NOON, "more_measures": [{"type": "statistics", "value": {"type": "change", "from": "open", "to": "close"}}]}
    r = kit.call("run_study", {"plan": plan})
    rec = kit.results.load(r["result_id"])
    # measure 1 agreed: its ordinary notes follow the note that says the disagreement is a defect, which comes first
    assert rec["notes"][0] == R.WITHHELD_NOTE and r["notes"][0] == R.WITHHELD_NOTE
    mine = rec["more"][0]["check"]["differences"][0]
    assert rec["status"] == "withheld" and rec["more"][0]["status"] == "withheld" and mine["where"] == "measure.mean"
    # the record's own check: agree false, the second measure's differences, each saying which measure it belongs to
    assert rec["check"]["agree"] is False and rec["check"]["differences_total"] == 1
    assert rec["check"]["differences"] == [{**mine, "measure": 2}]
    assert "the first is in measure 2 of the plan: the two calculations give different figures" in rec["headline"]
    values = {repr(mine["first"]), repr(mine["second"]), f"{mine['first']:.4f}", f"{mine['second']:.4f}"}
    assert_withheld_shape(r)
    assert r["check"]["differ_in"] == ["measure 2 of the plan: the two calculations give different figures"]
    assert r["unconfirmed"]["differences"] == [{**mine, "measure": 2}] and r["unconfirmed"]["more"][0]["figures"]["second_calculation"]
    said = free_part(r) + cli_free_part(r)
    assert not any(v in said for v in values) and "first_calculation" not in said
    printed = "\n".join(CLI._lines(r))
    assert "verification: agreed" not in printed and "verification: withheld" in printed
    assert printed.index("TECHNICAL DETAILS") < printed.index("first_calculation")


# ----------------------------------------------------------------------------- records stored by the code as it was evaluated
# the method sentence of a backtest as the code that was evaluated stored it: the trades were not all checked against the stored prices
FROZEN_METHOD = ("The entry moments were worked out twice by two independently written programs and compared; the engine configuration was read "
                 "back and compared with the plan; the trades were checked by an independent audit against the plan and the stored prices.")
FROZEN_STUDY = {  # a study with two measures, withheld on the second (strata.plan.result before these corrections)
    "result_id": "91f43404d76a", "kind": "study", "status": "withheld", "reading": "On SPY, ... how often the close is above the open; and also the average ...",
    "assumptions": [], "sessions": {"in_period": 40, "first": "2024-09-03", "last": "2024-10-28", "with_minute_bars": 40},
    "conditions": [{"text": "the price at 12:01 is below the open", "true": 14, "false": 26, "unknown": 0, "cumulative_true": 14}], "selected": 14, "not_evaluable": 0,
    "check": {"method": R.METHOD, "agree": True, "differences": [], "differences_total": 0},
    "headline": ("Withheld: two independent calculations of this plan do not agree, so no figure is given. They differ in 1 place; the first is: measure.mean: "
                 "the two calculations give different figures: 0.02166646917680648 against 0.2716664691768065."),
    "figures": {"measure": {"type": "frequency", "k": 7, "n": 14, "percent": 50.0}},
    "notes": ["Period covered: 2024-09-03 to 2024-10-28, 40 sessions (40 of them with one-minute bars).", "Only 14 sessions are behind this figure: too few to rely on.",
              "Intervals and p-values treat sessions as independent; volatile days cluster, so the real uncertainty is larger."],
    "measure": "how often the close is above the open",
    "more": [{"measure": "the average and median of the percent change from the open to the close", "status": "withheld",
              "headline": ("Withheld: two independent calculations of this plan do not agree, so no figure is given. They differ in 1 place; the first is: "
                           "measure.mean: the two calculations give different figures: 0.02166646917680648 against 0.2716664691768065."),
              "figures": {"first_calculation": {"measure": {"type": "statistics", "n": 14, "mean": 0.02166646917680648, "median": 0.015869657215400457}},
                          "second_calculation": {"measure": {"type": "statistics", "n": 14, "mean": 0.2716664691768065, "median": 0.015869657215400457}}},
              "notes": ["The two calculations must agree session for session before a figure is shown. This disagreement is a defect to report, not a result."],
              "check": {"method": R.METHOD, "agree": False, "differences_total": 1,
                        "differences": [{"where": "measure.mean", "what": "the two calculations give different figures", "first": 0.02166646917680648, "second": 0.2716664691768065}]}}]}
FROZEN_MOMENTS = {  # a backtest whose entry moments disagreed (strata.plan.backtest before these corrections)
    "result_id": "206e1d9265b9", "kind": "backtest", "status": "withheld", "reading": "On SPY, ... Opened at 10:00 New York time ...", "assumptions": [],
    "prices": {"used": "intraday", "why": "every leg expires within 7 days of the entry, so the recorded intraday option trades are used"},
    "period": {"asked": {"start": None, "end": None}, "tested": {"start": "2024-03-25", "end": "2024-04-05", "sessions": 9}, "note": None},
    "entries": {"sessions_in_period": 9, "sessions_meeting_conditions": 9, "not_evaluable": 0, "moments": 9, "trades": 0, "skipped": []}, "figures": {},
    "notes": ["The two calculations of the entry moments must agree session for session before anything is run. This disagreement is a defect to report, not a result."],
    "headline": ("Withheld: the two independent calculations of the entry moments do not agree, so nothing was run. They differ in 3 places; the first is: "
                 "the position / entry.at[0]: selected: the two calculations pick different sessions."),
    "check": {"method": FROZEN_METHOD, "agree": False, "checks": [
        {"name": "the two calculations of the entry moments agree", "ok": False, "checked": 9, "failed": 3, "detail": "they pick different sessions or minutes",
         "examples": [{"where": "the position / entry.at[0]: selected", "what": "the two calculations pick different sessions", "first": 9, "second": 8,
                       "only_first": ["2024-04-05"], "only_second": [], "differing": 1},
                      {"where": "the position / entry.at[0]: measure.total", "what": "the two calculations give different figures", "first": 9, "second": 8}]}]}}
FROZEN_LATE = {  # a backtest withheld because exits could not be priced on their session
    "result_id": "0123456789ab", "kind": "backtest", "status": "withheld", "reading": "On SPY, ...", "assumptions": [], "figures": {}, "unconfirmed_figures": {"trades": 9},
    "headline": ("Withheld: 2 of the 9 trades could not be closed on the session the plan closes them on, because an option of the position has no stored price "
                 "at all on that session. No figure is given, rather than figures with positions held longer than the plan says."),
    "notes": ["This is a limit of the recorded prices, not a fault in the plan's wording: an option with no stored price on that session has no price to close it at.",
              "Only 9 trades: too few for the average to say much; the 95% interval of the average shows how wide the uncertainty is.",
              "The largest position tied up 0.1% of the account at its entry (2024-03-26, 1 unit, buying power $96.00)."],
    "check": {"method": FROZEN_METHOD, "agree": False, "checks": [{"name": "late_exits", "ok": False, "checked": 9, "failed": 2, "detail": "2 of 9 time exits ...", "examples": []}]}}
FROZEN_LATE_ALL = {  # the same, with every exit checked failing: the number failed is then the record's own count
    **FROZEN_LATE, "result_id": "0123456789ac",
    "check": {"method": FROZEN_METHOD, "agree": False, "checks": [{"name": "late_exits", "ok": False, "checked": 9, "failed": 9, "detail": "9 of 9 time exits ...", "examples": []}]}}
FROZEN_CONFIRMED = {  # a confirmed backtest of more trades than the audit's sample, stored with the evaluated code's method sentence
    "result_id": "0123456789ad", "kind": "backtest", "status": "confirmed", "reading": "On SPY, ...", "assumptions": [], "headline": "SPY. 274 trades ...",
    "prices": {"used": "end_of_day"}, "entries": {"trades": 274}, "figures": {"trades": 274}, "notes": [],
    "check": {"method": FROZEN_METHOD, "agree": True, "checks": [{"name": "prices", "ok": True, "checked": 200, "failed": 0, "detail": "", "examples": []},
                                                                {"name": "strikes", "ok": True, "checked": 200, "failed": 0, "detail": "", "examples": []},
                                                                {"name": "expirations", "ok": True, "checked": 200, "failed": 0, "detail": "", "examples": []}]}}


@pytest.mark.parametrize("rec, said, values", [
    (FROZEN_STUDY, "the first is in measure 2 of the plan: the two calculations give different figures", {"0.02166646917680648", "0.2716664691768065", "14", "40"}),
    (FROZEN_MOMENTS, "The first difference is in the sessions selected: the two calculations pick different sessions.", {"9", "8", "3"}),
    (FROZEN_LATE, "Withheld: 2 trades could not be closed on the session the plan closes them on (about 22% of those checked)", {"9", "96.00", "0.1"}),
    (FROZEN_LATE_ALL, "Withheld: trades could not be closed on the session the plan closes them on (all of those checked failed)", {"9", "96.00", "0.1"}),
], ids=["study_two_measures", "entry_moments", "late_exits", "late_exits_all_failed"])
def test_a_withheld_record_stored_by_older_code_is_served_in_the_current_words(rec, said, values, tmp_path):
    kit = T.Toolkit(store=object(), results=tmp_path / "plan_results", runner=object(), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results")
    rid = rec["result_id"]
    kit.results.save(rid, rec, {k: rec.get(k) for k in ("result_id", "kind", "status", "reading", "headline")})
    brief = kit.call("get_result", {"result_id": rid})
    assert "error" not in brief, brief
    assert brief["headline"] != rec["headline"] and said in brief["headline"], brief["headline"]
    assert_withheld_shape(brief)
    assert not values & numbers(free_part(brief)), free_part(brief)
    assert not values & numbers(cli_free_part(brief)), cli_free_part(brief)
    assert brief["headline"] == kit.call("get_research", {"ref": f"result:{rid}"})["headline"]
    # the listing never shows the stored headline of a withheld result
    item = kit.call("list_research", {"kind": "result"})["items"][0]
    assert item["summary"] == T.WITHHELD_SUMMARY and not values & numbers(item["summary"])
    assert kit.results.load(rid) == json.loads(json.dumps(rec)), "the stored record is not changed"
    # the method sentence is the current code's for that kind of record, not the stored one (V11, after the evaluation)
    if rec["kind"] == "backtest":
        assert brief["check"]["method"] == (B.METHOD_MOMENTS if rec is FROZEN_MOMENTS else B.METHOD) != FROZEN_METHOD
        assert FROZEN_METHOD not in "\n".join(CLI._lines(brief))
    else:
        assert brief["check"]["method"] == R.METHOD


def test_a_backtest_stored_by_older_code_is_handed_over_with_the_current_method_sentence(tmp_path):
    """The stored sentence said that the trades were checked against the stored prices; they were read for the audit's sample.
    What is handed over (the brief, and what the command line prints for run and show) is the sentence of the current code,
    together with what the audit covered; the stored record is not rewritten."""
    kit = T.Toolkit(store=object(), results=tmp_path / "plan_results", runner=object(), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results")
    rec = FROZEN_CONFIRMED
    kit.results.save(rec["result_id"], rec, {k: rec.get(k) for k in ("result_id", "kind", "status", "reading", "headline")})
    brief = kit.call("get_result", {"result_id": rec["result_id"]})
    assert brief["status"] == "confirmed" and brief["check"]["method"] == B.METHOD and "against the plan and the stored prices" not in json.dumps(brief)
    assert brief["check"]["coverage"] == {"trades": 274, "prices_read_for": 200, "prices": "recorded", "strikes_checked": 200, "expirations_checked": 200}
    printed = "\n".join(CLI._lines(brief))
    assert f"verification: agreed. {B.METHOD}" in printed and FROZEN_METHOD not in printed
    assert kit.results.load(rec["result_id"])["check"]["method"] == FROZEN_METHOD, "the stored record is not changed"
    # V11, after the evaluation: an empty backtest stored by older code (nothing compiled: no read-back check) is handed over
    # with the method of a backtest that was not run, known by what its record holds
    empty = {**FROZEN_CONFIRMED, "result_id": "0123456789ae", "status": "empty", "headline": "SPY: no trade, because no session met the entry conditions.",
             "entries": {"trades": 0}, "figures": {}, "check": {"method": FROZEN_METHOD, "agree": True, "checks": [
                 {"name": "the two calculations of the entry moments agree", "ok": True, "checked": 0, "failed": 0, "detail": "", "examples": []},
                 {"name": "no size was cut by the engine's cap on units", "ok": True, "checked": 0, "failed": 0, "detail": "", "examples": []}]}}
    kit.results.save(empty["result_id"], empty, {k: empty.get(k) for k in ("result_id", "kind", "status", "reading", "headline")})
    got = kit.call("get_result", {"result_id": empty["result_id"]})
    assert got["status"] == "empty" and got["check"]["method"] == B.METHOD_EMPTY and "read back" not in B.METHOD_EMPTY and "audit" not in B.METHOD_EMPTY
    assert "nothing was run" in B.METHOD_EMPTY and not any(ch.isdigit() for ch in B.METHOD_EMPTY)
    # one that was compiled and read back keeps the full method, whatever its trades
    ran = {**empty, "result_id": "0123456789af", "check": {**empty["check"], "checks": empty["check"]["checks"] + [
        {"name": "the engine configuration read back equals the plan", "ok": True, "checked": 1, "failed": 0, "detail": "", "examples": []}]}}
    kit.results.save(ran["result_id"], ran, {k: ran.get(k) for k in ("result_id", "kind", "status", "reading", "headline")})
    assert kit.call("get_result", {"result_id": ran["result_id"]})["check"]["method"] == B.METHOD


def test_every_item_of_a_check_failing_is_said_without_a_number(store, tmp_path, monkeypatch):  # noqa: F811
    """V11, after the evaluation: when every item checked fails a check, the number failed is the count checked (often the
    withheld record's own count of trades): "all of those checked failed", in the check's words, the headline and the command
    line, and the count only under `unconfirmed`."""
    def every_exit_failed(out):
        out["checks"] = [dict(c) for c in out.get("checks") or []]
        for c in out["checks"]:
            if c.get("name") == "exits":
                c.update(ok=False, failed=c["checked"])
        return out
    _audit_with(monkeypatch, every_exit_failed)
    kit = _kit(store, tmp_path)
    brief = kit.call("run_backtest", {"plan": bt()})
    rec = kit.results.load(brief["result_id"])
    exits = next(c for c in rec["check"]["checks"] if c["name"] == "exits")
    assert rec["status"] == "withheld" and exits["failed"] == exits["checked"] == len(DAYS)
    assert_withheld_shape(brief)
    assert brief["check"]["failed"] == [{"name": "exits", "in_words": "all of those checked failed"}]
    assert '"exits": all of those checked failed' in brief["headline"] and '"exits": all of those checked failed' in rec["headline"]
    n = str(len(DAYS))
    assert n not in numbers(free_part(brief)) and n not in numbers(cli_free_part(brief)), free_part(brief)
    assert 'failed check "exits": all of those checked failed' in cli_free_part(brief)
    assert next(c for c in brief["unconfirmed"]["checks"] if c["name"] == "exits")["failed"] == len(DAYS)


def test_the_trade_tools_hand_a_withheld_backtests_trades_over_only_as_unconfirmed(store, tmp_path, monkeypatch):  # noqa: F811
    def one_failed(out):
        out["checks"] = list(out.get("checks") or []) + [{"name": "exits", "ok": False, "checked": 9, "failed": 1, "detail": "d", "examples": []}]
        return out
    kit = _kit(store, tmp_path)
    ok = kit.call("run_backtest", {"plan": bt()})
    confirmed = kit.call("get_trades", {"result_id": ok["result_id"], "limit": 2})
    assert ok["status"] == "confirmed" and list(confirmed) == ["result_id", "which", "total", "offset", "returned", "trades", "columns", "more"]
    assert "numbered 1 to" in kit.call("get_trade", {"result_id": ok["result_id"], "trade": 9999})["error"]["message"], "a confirmed backtest: unchanged"
    _audit_with(monkeypatch, one_failed)
    rid = kit.call("run_backtest", {"plan": bt(exits={"time": "12:00"})})["result_id"]
    tr = kit.call("get_trades", {"result_id": rid, "which": "losers", "sort": "worst", "offset": 1, "limit": 2})
    assert {k: tr[k] for k in ("status", "which", "sort", "offset", "limit")} == {"status": "withheld", "which": "losers", "sort": "worst", "offset": 1, "limit": 2}
    assert set(tr) == {"result_id", "status", "warning", "which", "sort", "offset", "limit", "unconfirmed"}
    assert list(tr["unconfirmed"])[0] == "what_this_is" and tr["unconfirmed"]["what_this_is"] == T.UNCONFIRMED
    assert {"total", "returned", "trades", "columns"} <= set(tr["unconfirmed"])
    one = kit.call("get_trade", {"result_id": rid, "trade": 2})
    assert set(one) == {"result_id", "status", "warning", "trade_number", "unconfirmed"} and one["unconfirmed"]["trade"]["id"] == 2
    for r in (tr, one):
        top = json.dumps({k: v for k, v in r.items() if k != "unconfirmed"})
        assert not (numbers(top) - {"1", "2"} - numbers(rid)), top  # only what was asked (offset 1, limit 2, trade 2)
    d = next(t for t in T.TOOLS if t["name"] == "get_trades")["description"]
    assert "under `unconfirmed`" in d and "`which`, `sort`, `offset`, `limit`" in d
    assert "get_trades and get_trade hand over the trades of a withheld backtest the same way, under `unconfirmed`." in T.WITHHELD_SAID


def _disagreeing_runner(kit, change):
    """The kit's runner, with what the two calculations of a list of observations returned changed by `change`."""
    real = kit.runner

    class Runner:
        def run(self, kind, payload, seconds):
            got = real.run(kind, payload, seconds)
            return change(got) if kind == "rows" else got
    kit.runner = Runner()


def test_the_errors_of_unconfirmed_observations_say_where_and_hold_no_value(tmp_path):
    st = F.build(tmp_path)
    kit = T.Toolkit(store=st, results=tmp_path / "plan_results", runner=Inline(st.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results")
    rid = kit.call("run_study", {"plan": F.NOON})["result_id"]
    values = [102.0, 100.0, 99.0], [103.25, 101.25, 100.25]
    diff = {"where": "measure.rows", "what": "the two calculations give different values on the same sessions", "differing": 1,
            "examples": [{"date": "2024-09-03", "first": values[0], "second": values[1]}]}
    _disagreeing_runner(kit, lambda got: {**got, "agree": False, "differences": [diff]})
    for name, args in (("get_rows", {"result_id": rid}), ("get_bars", {"symbol": "SPY", "date": "2024-09-06"})):
        e = kit.call(name, args)["error"]
        assert e["kind"] == "unconfirmed" and "withheld" in e["message"], e
        assert "2024-09-03" not in json.dumps(e) and not {"102.0", "103.25", "101.25", "100.25"} & numbers(json.dumps(e)), e
        assert "unconfirmed" not in e and all(set(p) == {"path", "message"} for p in e["problems"])
        assert e["problems"][0]["message"].endswith(": the two calculations give different values on the same sessions")


# ----------------------------------------------------------------------------- a confirmed backtest says what its audit covered
def test_a_confirmed_backtest_says_how_many_trades_had_their_prices_read(store, tmp_path):  # noqa: F811
    kit = _kit(store, tmp_path)
    r = kit.call("run_backtest", {"plan": bt()})
    rec = kit.results.load(r["result_id"])
    prices = next(c for c in rec["check"]["checks"] if c["name"] == "prices")
    strikes = next(c for c in rec["check"]["checks"] if c["name"] == "strikes")
    exps = next(c for c in rec["check"]["checks"] if c["name"] == "expirations")
    assert r["status"] == "confirmed" and r["check"]["coverage"] == {"trades": len(DAYS), "prices_read_for": prices["checked"], "prices": "recorded",
                                                                      "strikes_checked": strikes["checked"], "expirations_checked": exps["checked"]}
    assert strikes["checked"] == exps["checked"] == len(DAYS)
    theoretical = {**rec, "prices": {"used": "modeled"}}
    assert T._coverage_of(theoretical) == {"trades": len(DAYS), "prices_read_for": 0, "prices": "theoretical", "strikes_checked": len(DAYS),
                                           "expirations_checked": len(DAYS)}
    assert T._coverage_of({"kind": "backtest", "status": "empty", "entries": {"trades": 0}, "check": {"checks": []}, "prices": {"used": "intraday"}}) == \
        {"trades": 0, "prices_read_for": 0, "prices": "recorded", "strikes_checked": None, "expirations_checked": None}
    # each count is its own check's: a delta strike on recorded intraday prices is checked on no trade while the prices are read
    # for every one, and the expirations of an end-of-day run are read for the sample only (V11, after the evaluation)
    def counted(prices: int, strikes: int, expirations: int, used: str) -> dict:
        return {"kind": "backtest", "status": "confirmed", "entries": {"trades": 274}, "prices": {"used": used}, "check": {"checks": [
            {"name": n, "ok": True, "checked": k, "failed": 0} for n, k in (("prices", prices), ("strikes", strikes), ("expirations", expirations))]}}
    assert T._coverage_of(counted(274, 0, 274, "intraday")) == {"trades": 274, "prices_read_for": 274, "prices": "recorded", "strikes_checked": 0,
                                                                 "expirations_checked": 274}
    assert T._coverage_of(counted(200, 274, 150, "end_of_day")) == {"trades": 274, "prices_read_for": 200, "prices": "recorded", "strikes_checked": 274,
                                                                     "expirations_checked": 150}
    # what the tool's description says of it
    desc = next(t for t in T.TOOLS if t["name"] == "run_backtest")["description"]
    assert "a sample of at most 200 trades" in desc and "check.coverage" in desc and "(legs, strikes," not in desc
    # V11, after the evaluation: the listed expirations are read for every trade only on recorded intraday prices
    assert "(legs, expirations," not in desc and "every trade is audited against the plan (legs, exits, size, profit and loss, maximum loss)" in desc
    assert ("The listed expirations are read for every trade on recorded intraday prices, for the sample on end-of-day prices, and for none on "
            "theoretical prices (an exact date is checked on every trade)") in desc and "for the sample otherwise" not in desc
    assert "a delta strike on recorded intraday prices is checked against the delta worked out from its recorded price" in desc  # V14: it was not checked at all
    assert "`strikes_checked`, `expirations_checked`" in desc


def test_the_tools_say_where_a_withheld_results_values_are():
    for name in ("run_study", "run_backtest", "get_result"):
        d = next(t for t in T.TOOLS if t["name"] == name)["description"]
        assert "`unconfirmed`" in d and "not an answer" in d, name
    assert "withheld" in next(t for t in T.TOOLS if t["name"] == "get_trades")["description"]
    assert "under `unconfirmed`" in T.INSTRUCTIONS


def test_a_leg_hands_over_how_its_exit_was_priced_when_the_record_says():
    leg = {"side": "buy", "right": "C", "strike": 500.0, "expiration": "2024-03-25", "contracts": 1, "entry_price": 1.0, "exit_price": 0.5, "price_source": "trade_print"}
    old = T._trade_full({"id": 1, "legs": [leg]})
    assert old["legs"][0]["price_source"] == "trade_print" and old["legs"][0]["exit_basis"] is None
    new = T._trade_full({"id": 1, "legs": [{**leg, "exit_basis": "expiration_value"}]})
    assert new["legs"][0]["exit_basis"] == "expiration_value"
    for basis in ("partly_expiration_value", "assignment_value", "partly_assignment_value"):
        assert T._trade_full({"id": 1, "legs": [{**leg, "exit_basis": basis}]})["legs"][0]["exit_basis"] == basis
    # what the tool says of it: the four values and null, each as the engine means it, true on theoretical prices too
    # (V11, after the evaluation: an earlier part was said to be sold "at recorded prices")
    d = next(t for t in T.TOOLS if t["name"] == "get_trade")["description"]
    assert ("null (the price the run used at the exit time: a recorded trade price on recorded prices, a theoretical price on theoretical prices)" in d
            and '"expiration_value" (the whole leg was closed at its expiration, at the contract\'s value there; not a trade)' in d)
    assert '"partly_expiration_value" (part of the leg was closed earlier at the prices the run used, the rest at its expiration' in d
    assert '"assignment_value" (the whole leg was closed by early assignment, at its intrinsic value against the session\'s close; not a trade)' in d
    assert '"partly_assignment_value" (part of the leg was closed earlier at the prices the run used, the rest by early assignment at its intrinsic value' in d
    assert d.count("the exit price is the average over the contracts") == 2 and "at recorded prices" not in d and "null otherwise" not in d


# ----------------------------------------------------------------------------- the size bound of the results folder
def test_the_size_refusal_states_the_true_threshold_and_no_path(tmp_path):
    import dataclasses
    root = tmp_path / "plan_results"
    kit = T.Toolkit(store=object(), results=root, runner=object(), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results")
    kit.limits = dataclasses.replace(kit.limits, results_mb=0.3)   # 314,572.8 bytes: a folder of 314,573 bytes holds it
    root.mkdir()
    (root / "a.json").write_bytes(b"x" * 314_572)
    kit._room_for_a_result()                                         # one byte under: not refused
    (root / "a.json").write_bytes(b"x" * 314_573)
    with pytest.raises(T.ToolError) as e:
        kit._room_for_a_result()
    msg = e.value.message
    assert "its limit is 0.3 MB (314,573 bytes; here 1 MB is 1,048,576 bytes)" in msg and "(314,573 bytes);" in msg
    assert str(root) not in msg and str(tmp_path) not in msg and "/" not in msg.replace("--results-dir", "")
    assert "the results folder (--results-dir; by default plan_results in the data folder)" in msg
    kit.limits = dataclasses.replace(kit.limits, results_mb=1e-300)  # the smallest limit is one byte, and said in the singular
    (root / "a.json").write_bytes(b"x")
    with pytest.raises(T.ToolError) as e:
        kit._room_for_a_result()
    assert "(1 byte);" in e.value.message and "(1 byte; here" in e.value.message
    assert "checked when a run starts" in T.Toolkit._room_for_a_result.__doc__ and "never" not in T.mb_text.__doc__
    assert T.mb_text(1e-05) == "1e-05" and "1e-05" in T.mb_text.__doc__


# ----------------------------------------------------------------------------- the agent, on what it is handed (its own reading of the new shape comes next)
def test_a_backtest_withheld_by_the_audits_figures_shows_no_unconfirmed_value_in_the_answer(store, tmp_path, monkeypatch):  # noqa: F811
    def one_dollar_off(out):
        summ = dict(out.get("summary") or {})
        summ["net_pnl"] = float(summ.get("net_pnl") or 0.0) + 1.0
        out["summary"] = summ
        return out
    _audit_with(monkeypatch, one_dollar_off)
    kit = _kit(store, tmp_path)
    agent, script, sid = _agent_env(tmp_path, monkeypatch, kit)
    rid = kit.call("run_backtest", {"plan": bt()})["result_id"]
    rec = kit.results.load(rid)
    v = float(rec["unconfirmed_figures"]["net_pnl"])
    shown = {repr(v), str(v), f"{v:.2f}", f"{v:.1f}", f"{v:,.2f}"}
    figs = next(c for c in rec["check"]["checks"] if c["name"] == "the audit's figures equal the record's")
    assert rec["status"] == "withheld" and not figs["ok"] and f"net_pnl: {v} against" in figs["detail"], "the record keeps the check's detail unchanged"

    script.write_text(json.dumps({"turns": [{"when": "net", "steps": [
        {"text": "", "tool_calls": [{"name": "run_backtest", "arguments": {"plan": bt()}}]},
        {"text": "", "tool_calls": [{"name": "finish", "arguments": {"result_ids": ["$LAST_RESULT"], "explanation": f"The net result was {v:.2f}."}}]}]}]}))
    content = agent.post(sid, "net result of that backtest")[-1]["content"]
    a = content["answer"]
    assert a["withheld"] is True and a["numbers"] == []
    said = [content["text"], a["headline"], a.get("matters") or "", a["check"]["title"], a["check"]["text"]] + list(a["happened"]) + list(a["limits"])
    said += [f["text"] + " " + f["why"] for f in a["followups"]]
    text = " ".join(said)
    for s in shown:
        assert s not in text, s
    assert "net_pnl" not in text
    said = f"{figs['failed']} figure{'s differ' if figs['failed'] != 1 else ' differs'}"
    assert f'"the audit\'s figures equal the record\'s": {said}' in a["headline"] and "checked failed" not in a["headline"]
    assert f"of {figs['checked']}" not in text
    assert a["matters"] is None, "the explanation stated the unconfirmed net result"
    again = kit.results.load(rid)
    assert again["unconfirmed_figures"]["net_pnl"] == v and again["check"]["checks"] == rec["check"]["checks"]


def test_a_withheld_study_answer_holds_no_value_of_either_calculation(tmp_path, monkeypatch):
    """The whole answer the agent builds for a withheld study: the model's explanation states the first calculation's count of
    selected sessions (a value of one side of the disagreement), and is dropped; nothing the user is shown holds either value."""
    st = F.build(tmp_path)
    kit = T.Toolkit(store=st, results=tmp_path / "plan_results", runner=Inline(st.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results")
    _second_calculation(monkeypatch, lambda p, out: {**out, "selected": list(out.get("selected") or [])[:-1]})
    agent, script, sid = _agent_env(tmp_path, monkeypatch, kit)
    rid = kit.call("run_study", {"plan": F.NOON})["result_id"]
    d = kit.results.load(rid)["check"]["differences"][0]
    assert d["where"] == "selected" and d["first"] > 12, "a count above twelve, which the check of the model's numbers does not let through as a small count"
    script.write_text(json.dumps({"turns": [{"when": "noon", "steps": [
        {"text": "", "tool_calls": [{"name": "run_study", "arguments": {"plan": F.NOON}}]},
        {"text": "", "tool_calls": [{"name": "finish", "arguments": {"result_ids": ["$LAST_RESULT"], "explanation": f"The first calculation selected {d['first']} sessions.",
                                                                     "followups": [{"text": "Run it again", "why": f"the second calculation selected {d['second']} sessions"}]}}]}]}]}))
    content = agent.post(sid, "how often after noon")[-1]["content"]
    a = content["answer"]
    assert a["withheld"] is True and a["numbers"] == [] and a["matters"] is None
    said = [content["text"], a["headline"], a.get("matters") or "", a["check"]["title"], a["check"]["text"]] + list(a["happened"]) + list(a["limits"])
    said += [f["text"] + " " + f["why"] for f in a["followups"]]
    words = " ".join(said).replace(".", " ").replace(",", " ").replace(";", " ").replace(":", " ").replace("(", " ").replace(")", " ").split()
    assert str(d["first"]) not in words and str(d["second"]) not in words
    rec = kit.results.load(rid)
    assert set(rec["figures"]) == {"first_calculation", "second_calculation"} and rec["check"]["differences"][0] == d


# ----------------------------------------------------------------------------- the agent's own reading of the new shape
def _review_store(tmp_path):
    """The store of the review's reproduction: 42 sessions, so that the disputed counts are above twelve (the number check lets a
    smaller whole number through as a small count, such as "two calculations")."""
    from datetime import date

    from strata.core import calendar as cal
    from tests.test_v11_backtest import make_store
    return make_store(tmp_path / "market42", days=cal.trading_days(date(2024, 3, 1), date(2024, 4, 30)))


def _answer_on(kit, tmp_path, monkeypatch, explanation_of):
    """Run bt() through the agent with the scripted model, which then explains the stored record in its own words."""
    agent, script, sid = _agent_env(tmp_path, monkeypatch, kit)
    rid = kit.call("run_backtest", {"plan": bt()})["result_id"]
    rec = kit.results.load(rid)
    script.write_text(json.dumps({"turns": [{"when": "go", "steps": [
        {"text": "", "tool_calls": [{"name": "run_backtest", "arguments": {"plan": bt()}}]},
        {"text": "", "tool_calls": [{"name": "finish", "arguments": {"result_ids": ["$LAST_RESULT"], "explanation": explanation_of(rec)}}]}]}]}))
    return rec, agent.post(sid, "go")[-1]["content"]


def _shown(content: dict) -> str:
    """Everything of the answer the page shows outside the technical block of unconfirmed values: the alert, headline, lines,
    explanation, limits, suggestions, the checks, the plan cards and the steps of the trace."""
    a = content["answer"]
    parts = [content["text"], a["headline"], a.get("matters") or "", a["check"]["title"], a["check"]["text"], json.dumps(a["check"].get("parts") or [])]
    parts += list(a["happened"]) + list(a["limits"]) + [f["text"] + " " + f["why"] for f in a["followups"]]
    parts += [t["summary"] for t in content["trace"]]
    parts += [json.dumps({k: v for k, v in p.items() if k != "json"}) for p in (content.get("plans") or [content["plan"]])]
    said = "\n".join(parts)
    for p in content.get("plans") or [content["plan"]]:  # the result's id is hexadecimal and may hold digits
        said = said.replace(str(p.get("result_id")), "<id>")
    return said


def test_f1_the_first_calculations_count_of_entry_moments_is_not_said_when_the_moments_disagree(tmp_path, monkeypatch):
    """F1 of the review, through the path it used: the second calculation of the entry moments drops a session; the model says
    "The first calculation found 42 entry moments." The sentence is dropped and 42 is said nowhere but among the unconfirmed values."""
    st = _review_store(tmp_path)
    first, second = B._calculators()

    def second_drops_the_last(p, s):
        out = dict(second(p, s))
        m = dict(out.get("measure") or {})
        m["rows"] = list(m.get("rows") or [])[:-1]
        m["total"] = len(m["rows"])
        out["measure"] = m
        out["selected"] = list(out.get("selected") or [])[:-1]
        return out
    monkeypatch.setattr(B, "_calculators", lambda: (first, second_drops_the_last))
    rec, content = _answer_on(_kit(st, tmp_path), tmp_path, monkeypatch, lambda rec: f"The first calculation found {rec['entries']['moments']} entry moments.")
    n = rec["entries"]["moments"]
    a = content["answer"]
    assert rec["status"] == "withheld" and n == 42 and rec["check"]["checks"][0]["name"] == R.MOMENTS_CHECK
    assert a["withheld"] is True and a["numbers"] == [] and a["matters"] is None
    assert a["happened"][1] == (f"Check failed: {R.MOMENTS_CHECK}: the two calculations pick different sessions or minutes; the first difference is in the sessions "
                                "selected: the two calculations pick different sessions.")
    shown = _shown(content)
    assert not {str(n), str(n - 1)} & numbers(shown), shown
    assert any(f'"first": {n}, "second": {n - 1}' in x for x in a["unconfirmed"])


def test_f2_the_disputed_trade_count_of_a_withheld_backtest_is_not_said(tmp_path, monkeypatch):
    """F2 of the review, through the path it used: the audit counts one trade more than the record and fails "exits" on one
    trade; the model says "The backtest made 42 trades." The sentence is dropped and neither count is said outside the
    unconfirmed values, while the failed checks are said with how many failed and their share."""
    st = _review_store(tmp_path)

    def one_more_trade(out):
        summ = dict(out.get("summary") or {})
        summ["trades"] = int(summ.get("trades") or 0) + 1
        out["summary"] = summ
        out["checks"] = [dict(c) for c in out.get("checks") or []]
        for c in out["checks"]:
            if c.get("name") == "exits":
                c.update(ok=False, failed=1)
        return out
    _audit_with(monkeypatch, one_more_trade)
    rec, content = _answer_on(_kit(st, tmp_path), tmp_path, monkeypatch, lambda rec: f"The backtest made {rec['unconfirmed_figures']['trades']} trades.")
    n = rec["unconfirmed_figures"]["trades"]
    a = content["answer"]
    assert rec["status"] == "withheld" and n == 42
    assert a["withheld"] is True and a["matters"] is None
    assert a["happened"][1:] == ["Check failed: exits: 1 failed (about 2% of those checked).", f"Check failed: {R.FIGURES_CHECK}: 1 figure differs."]
    shown = _shown(content)
    assert not {str(n), str(n + 1)} & numbers(shown), shown
    assert any(f"trades: {n} against {n + 1}" in x for x in a["unconfirmed"]) and any(x.startswith("Figures: ") and f'"trades": {n}' in x for x in a["unconfirmed"])


def test_f3_the_label_of_a_confirmed_backtest_says_for_how_many_trades_the_prices_were_read(store, tmp_path):  # noqa: F811
    """F3 of the review: the label said every trade passed an audit "against the plan and the stored prices"; the stored prices
    are read for a sample of at most 200 trades, and none when they are theoretical."""
    kit = _kit(store, tmp_path)
    brief = kit.call("get_result", {"result_id": kit.call("run_backtest", {"plan": bt()})["result_id"]})
    cov = brief["check"]["coverage"]
    assert brief["status"] == "confirmed" and cov == {"trades": len(DAYS), "prices_read_for": len(DAYS), "prices": "recorded", "strikes_checked": len(DAYS),
                                                      "expirations_checked": len(DAYS)}
    c = TA._check(brief)
    assert c["title"] == "All checks passed" and "stored prices." not in c["text"]
    # V11, after the evaluation (R1 of the second review): the strikes are said from their own count, never as "chosen from" the prices
    assert c["text"].endswith("every trade was audited against the plan by separately written code; the stored option prices were read, and the strikes checked, for every trade.")
    sampled = TA._check({**brief, "check": {**brief["check"], "coverage": {"trades": 704, "prices_read_for": 200, "prices": "recorded"}}})
    assert sampled["text"].endswith("were read for 200 of the 704 trades.")
    model = TA._check({**brief, "check": {**brief["check"], "coverage": {"trades": len(DAYS), "prices_read_for": 0, "prices": "theoretical"}}})
    assert model["text"].endswith("the option prices are theoretical, so they were not checked against recorded prices.")


def test_what_is_said_of_the_audits_sample_is_true_of_the_audit():
    """V11, after the evaluation: the method sentence of a backtest no longer says that the trades were checked against "the
    stored prices" (the audit reads them for a sample), and the tool description that names the size of that sample names the
    number the audit uses (strata.plan.audit.SAMPLE), so that changing the one cannot leave the other behind."""
    from strata.plan import audit as A
    assert "for a sample of the trades when the prices are recorded ones" in B.METHOD and "against the plan and the stored prices" not in B.METHOD
    assert not any(ch.isdigit() for ch in B.METHOD)  # it is shown with a withheld result, outside the unconfirmed values
    assert f"a sample of at most {A.SAMPLE} trades" in next(t for t in T.TOOLS if t["name"] == "run_backtest")["description"]


# ----------------------------------------------------------------------------- V11, after the evaluation: the second review of the repairs (the agent)
def _given(monkeypatch):
    """The turns the model inside the application is given, as it is given them: every call of the model, in order."""
    import copy
    seen = []
    real = TA.TC.chat
    monkeypatch.setattr(TA.TC, "chat", lambda llm, system, turns, tools, **k: (seen.append((system, copy.deepcopy(turns))), real(llm, system, turns, tools, **k))[1])
    return seen


def _without_ids(text: str, *rids) -> str:
    """The text with the result's id, and the times of day and moments it states, taken out: an id is hexadecimal and may hold
    digits, and a clock time ("13:00 on an early close") or when the result was made is not a value of the run."""
    for rid in rids:
        text = text.replace(str(rid), "<id>")
    text = re.sub(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[+-]\d{2}:\d{2}|Z)?", "<moment>", text)
    return re.sub(r"\b\d{1,2}:\d{2}\b", "<clock>", text)


def _one_exit_fails(monkeypatch, every=False):
    def exits_fail(out):
        out["checks"] = [dict(c) for c in out.get("checks") or []]
        for c in out["checks"]:
            if c.get("name") == "exits":
                c.update(ok=False, failed=c.get("checked") if every else 1)
        return out
    _audit_with(monkeypatch, exits_fail)


def test_the_model_is_given_no_value_of_a_withheld_backtest_in_any_tool_message_or_the_trace(tmp_path, monkeypatch):
    """D1 and D5 (R3 and R5 of the second review): after a withheld backtest the model inside the application reads, in every tool
    message of the turn (the run, get_result, get_trades, get_trade, get_research), none of the values of the stored record: its
    number of trades, its net result, its winners and losers, a trade's date, its P&L and its prices. Nor does the trace stored with
    the answer, nor what the next turn is told of this one. The answer still shows them under its technical details."""
    st = _review_store(tmp_path)
    _one_exit_fails(monkeypatch)
    kit = _kit(st, tmp_path)
    agent, script, sid = _agent_env(tmp_path, monkeypatch, kit)
    seen = _given(monkeypatch)
    script.write_text(json.dumps({"turns": [{"when": "go", "steps": [
        {"text": "", "tool_calls": [{"name": "run_backtest", "arguments": {"plan": bt()}}]},
        {"text": "", "tool_calls": [{"name": "get_result", "arguments": {"result_id": "$LAST_RESULT"}},
                                    {"name": "get_trades", "arguments": {"result_id": "$LAST_RESULT", "limit": 50}},
                                    {"name": "get_trade", "arguments": {"result_id": "$LAST_RESULT", "trade": 1}},
                                    {"name": "get_research", "arguments": {"ref": "result:$LAST_RESULT"}},
                                    {"name": "list_research", "arguments": {}}]},
        {"text": "", "tool_calls": [{"name": "finish", "arguments": {"result_ids": ["$LAST_RESULT"]}}]}]},
        {"when": "again", "steps": [{"text": "", "tool_calls": [{"name": "decline", "arguments": {"reason": "Nothing more to add"}}]}]}]}))
    content = agent.post(sid, "go")[-1]["content"]
    rid = content["plan"]["result_id"]
    rec = kit.results.load(rid)
    f, t1 = rec["unconfirmed_figures"], rec["_trades"][0]
    assert rec["status"] == "withheld" and f["trades"] == 42 and f["winners"] >= 1 and float(f["net_pnl"]) != 0
    agent.post(sid, "again")
    tools = [t for t in seen[-2][1] if t["role"] == "tool"]  # the last call of the first turn holds every tool message of it
    assert [t["name"] for t in tools] == ["run_backtest", "get_result", "get_trades", "get_trade", "get_research", "list_research"]
    raw = [t["content"] for t in tools] + [json.dumps(content["trace"]), seen[-1][0]]  # the tool messages, the trace, the next turn's system prompt
    for text in raw:
        # the first trade's date is also the first date of the stored prices, which the plan's reading names: a later trade's is searched
        assert t1["entry_time"] not in text and t1["exit_time"] not in text and rec["_trades"][4]["entry_date"] not in text
    texts = [_without_ids(x, rid) for x in raw]
    net = float(f["net_pnl"])
    values = {str(f["trades"]), str(f["trades"] - 1), f"{abs(net):g}", f"{abs(net):,.2f}".replace(",", ""), str(f["losers"]), f"{abs(float(t1['pnl'])):g}",
              f"{abs(float(t1['entry_cash'])):g}", f"{abs(float(t1['exit_cash'])):g}"}
    for text in texts:
        assert not values & numbers(text), (values & numbers(text), text[:400])
        for key in ('"net_pnl"', '"winners"', '"trades":', '"pnl"', '"entry_time"', '"sessions_in_period"', '"tested"'):
            assert key not in text, (key, text[:400])
    for t in tools[:5]:
        assert json.loads(t["content"])["unconfirmed"] == TA.NOT_FOR_THE_MODEL
    assert any(x.startswith("Figures: ") and f'"trades": {f["trades"]}' in x for x in content["answer"]["unconfirmed"]), "the user can still open them"


def test_the_model_is_given_no_value_of_a_withheld_study_in_any_tool_message(tmp_path, monkeypatch):
    """D1 and D5 for a study: the counts of the first and the second calculation (the sessions selected), and the sessions of the
    period, are not in what the model reads."""
    st = F.build(tmp_path)
    kit = T.Toolkit(store=st, results=tmp_path / "plan_results", runner=Inline(st.root), db_path=tmp_path / "app.db", runs_dir=tmp_path / "results")
    _second_calculation(monkeypatch, lambda p, out: {**out, "selected": list(out.get("selected") or [])[:-1]})
    agent, script, sid = _agent_env(tmp_path, monkeypatch, kit)
    seen = _given(monkeypatch)
    script.write_text(json.dumps({"turns": [{"when": "noon", "steps": [
        {"text": "", "tool_calls": [{"name": "run_study", "arguments": {"plan": F.NOON}}]},
        {"text": "", "tool_calls": [{"name": "get_result", "arguments": {"result_id": "$LAST_RESULT"}}, {"name": "get_rows", "arguments": {"result_id": "$LAST_RESULT"}}]},
        {"text": "", "tool_calls": [{"name": "finish", "arguments": {"result_ids": ["$LAST_RESULT"]}}]}]}]}))
    content = agent.post(sid, "how often after noon")[-1]["content"]
    rid = content["plan"]["result_id"]
    rec = kit.results.load(rid)
    d = rec["check"]["differences"][0]
    assert rec["status"] == "withheld" and d["where"] == "selected" and d["first"] > 12
    tools = [t for t in seen[-1][1] if t["role"] == "tool"]
    assert [t["name"] for t in tools] == ["run_study", "get_result", "get_rows"]
    values = {str(d["first"]), str(d["second"]), str(rec["sessions"]["in_period"])}
    for text in [_without_ids(t["content"], rid) for t in tools] + [_without_ids(json.dumps(content["trace"]), rid)]:
        found = values & numbers(text)
        assert not found, [text[max(0, text.find(v) - 150):text.find(v) + 50] for v in found]
        assert '"first_calculation"' not in text and '"selected"' not in text
    assert json.loads(tools[0]["content"])["unconfirmed"] == TA.NOT_FOR_THE_MODEL


def test_when_every_trade_fails_a_check_the_model_may_not_state_their_number(tmp_path, monkeypatch):
    """R2 of the second review, through its path: every trade fails "exits" (42 of 42); "The backtest made 42 trades." was kept
    because "exits: 42 failed" was among what the model may say."""
    st = _review_store(tmp_path)
    _one_exit_fails(monkeypatch, every=True)
    rec, content = _answer_on(_kit(st, tmp_path), tmp_path, monkeypatch, lambda rec: f"The backtest made {rec['unconfirmed_figures']['trades']} trades.")
    exits = next(c for c in rec["check"]["checks"] if c["name"] == "exits")
    a = content["answer"]
    assert rec["status"] == "withheld" and exits["failed"] == exits["checked"] == 42
    assert a["happened"][1] == "Check failed: exits: all of those checked failed."
    assert a["matters"] is None, "the explanation stated the withheld count of trades"
    assert "42" not in numbers(_shown(content))


def test_a_decline_after_a_withheld_backtest_leaves_none_of_its_values_in_the_trace(tmp_path, monkeypatch):
    """R4 of the second review, through its path: the decline's line in the trace showed the raw reason ("made 42 trades and lost
    $1,290") right above the note saying the numbers are not repeated."""
    st = _review_store(tmp_path)
    _one_exit_fails(monkeypatch)
    kit = _kit(st, tmp_path)
    agent, script, sid = _agent_env(tmp_path, monkeypatch, kit)
    script.write_text(json.dumps({"turns": [{"when": "go", "steps": [
        {"text": "", "tool_calls": [{"name": "run_backtest", "arguments": {"plan": bt()}}]},
        {"text": "", "tool_calls": [{"name": "decline", "arguments": {"reason": "The backtest made 42 trades and lost $1,290, but its exits check failed", "possible": "Ask again later."}}]}]}]}))
    out = agent.post(sid, "go")
    rec = kit.results.load(out[1]["content"]["plan"]["result_id"])
    assert rec["status"] == "withheld" and rec["unconfirmed_figures"]["trades"] == 42 and round(float(rec["unconfirmed_figures"]["net_pnl"])) == -1290
    for m in out[1:]:
        lines = [t["summary"] for t in m["content"]["trace"]]
        assert "declined: Ask again later." in lines and not {"42", "1290"} & numbers(_without_ids(" ".join(lines), rec["result_id"])), lines
