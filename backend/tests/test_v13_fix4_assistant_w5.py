"""V13 fix round 4, second pass (assistant): subtitles, exit reasons, a run with no trade, page addresses. SYNTHETIC records only."""
from __future__ import annotations

from strata.plan import insight as I
from strata.plan import library as L
from strata.plan import toolkit as T


def _empty_backtest() -> dict:
    # SYNTHETIC: the shape of a stored backtest in which every entry moment was skipped (status "empty", every check passed)
    return {"result_id": "aaaaaaaaaaaa", "kind": "backtest", "status": "empty", "symbol": "SPY", "headline": "SPY: no trade",
            "period": {"tested": {"start": "2024-11-19", "end": "2024-11-19"}}, "figures": {}, "_trades": [],
            "entries": {"moments": 16, "trades": 0, "sessions_meeting_conditions": 1,
                        "skipped": [{"reason": "the chosen contract had not traded in the five minutes before the entry", "count": 16}]},
            "check": {"agree": True, "checks": [{"name": "every entry moment is a trade or skipped with a reason", "ok": True}]}}


def test_a_run_with_no_trade_is_answered_as_no_trades_with_the_reasons_not_as_withheld():
    rec = _empty_backtest()
    assert I.no_result(rec)
    lead = I.answer(rec)["lead"]
    assert "withheld" not in lead.lower()
    assert lead.startswith("The rule made no trade") and "16 because the chosen contract had not traded" in lead
    titles = [f["title"] for f in I.backtest(rec)["findings"]]
    assert titles == ["No trade was made"]
    view = L._base_view(rec)
    assert view["status"] == "confirmed" and view["empty"] is True and view["unconfirmed"] is None
    assert view["backtest"]["exit_reasons"] == []


def test_an_empty_run_with_a_failed_check_stays_withheld():
    rec = _empty_backtest()
    rec["check"]["checks"].append({"name": "coverage", "ok": False})
    assert not I.no_result(rec)
    assert "withheld" in I.answer(rec)["lead"].lower()


def test_exit_reasons_count_each_stored_reason_with_a_label():
    trades = [{"exit_reason": "stop_loss"}, {"exit_reason": "profit_target"}, {"exit_reason": "stop_loss"}, {"exit_reason": "odd_reason"}]
    assert L.exit_reasons(trades) == [{"reason": "stop_loss", "label": "stop", "count": 2},
                                      {"reason": "odd_reason", "label": "odd reason", "count": 1},
                                      {"reason": "profit_target", "label": "profit target", "count": 1}]


def _facts(rid: str, parts: dict, costs: dict | None = None, size: dict | None = None) -> dict:
    return {"id": rid, "kind": "backtest", "symbol": "SPY", "asset_class": None, "created": "2026-12-11T06:00:00", "parts": parts,
            "costs": costs or {}, "size": size or {}}


def test_subtitle_names_what_differs_from_the_closest_sibling_in_the_plans_words():
    base = {"legs[0]": "sell 1 put", "exits.time": "close it at 12:55 Los Angeles time (15:55 New York time) on the entry day",
            "costs": "x", "size": "1 unit"}
    me = _facts("a", {**base, "costs": "y", "size": "5 units"}, {"slippage_dollars": 0.01, "commission_per_contract": 0.65},
                {"type": "contracts", "value": 5})
    near = _facts("b", base, {"slippage_dollars": 0.0, "commission_per_contract": 0.65}, {"type": "contracts", "value": 1})
    far = _facts("c", {"legs[0]": "buy 1 call", "exits.time": "other", "costs": "z", "size": "2 units"})
    sib = L._sibling(me, [me, near, far])
    assert sib is near
    assert L.subtitle_between(me, sib) == "slippage 1 cent a share · 5 contracts"
    assert L.subtitle_between(me, None) == ""
    other_exit = _facts("d", {**base, "exits.time": "close it at 12:30 Los Angeles time (15:30 New York time) on the entry day"})
    assert L.subtitle_between(other_exit, near) == "exit 15:30"


def test_compare_page_and_result_page_addresses_and_the_rule_to_link_them():
    assert T._with_page({"a": 1}, {"result_id": "abcdefabcdef"})["page"] == "/r/abcdefabcdef"
    # users r2 (fix7): the page is linked, and no figure is claimed to be on it (the assistant cannot see the pages)
    assert "Link the result's `page` (compare_results' `page` for a\n   comparison), but never say a figure is on a page" in T.INSTRUCTIONS
    src = open(T.__file__).read()
    assert 'out["page"] = ("/compare?ids=" + ",".join(' in src


# ----------------------------------------------------------------------------- patches of the first pass applied (studypage, shell)
def test_a_grouped_study_view_carries_each_groups_figure_and_the_named_test_of_the_difference():
    # SYNTHETIC grouped study record
    fig_a = {"type": "frequency", "k": 30, "n": 60, "percent": 50.0, "interval_95": [37.7, 62.3]}
    fig_b = {"type": "frequency", "k": 20, "n": 60, "percent": 33.3, "interval_95": [22.7, 45.9]}
    rec = {"result_id": "bbbbbbbbbbbb", "kind": "study", "status": "confirmed", "symbol": "SPY", "headline": "SPY.",
           "measure": "how often the close is above the open",
           "figures": {"measure": {"type": "frequency", "k": 50, "n": 120, "percent": 41.7},
                       "groups": [{"label": "green", "measure": fig_a}, {"label": "red", "measure": fig_b}],
                       "difference": {"between": ["green", "red"], "difference_points": 16.7, "p_value": 0.06, "method": "z"}},
           "_raw": {"first": {"measure": {"type": "frequency", "k": 50, "n": 120, "hits": [], "misses": [], "unknown": []}}}}
    m = I.study_measures(rec)[0]
    assert m["groups"] == [{"label": "green", "figure": fig_a}, {"label": "red", "figure": fig_b}]
    assert m["difference"]["test"] == "two-proportion z-test (two-sided)" and m["difference"]["p_value"] == 0.06
    withheld = {**rec, "figures": {**rec["figures"], "difference": {"between": ["green", "red"], "difference_points": 16.7, "p_value": None,
                                                                    "p_value_withheld": "overlap", "method": "z"}}}
    assert I.study_measures(withheld)[0]["difference"]["test"] is None      # no p-value given: no test named


def test_a_study_over_several_sessions_does_not_say_its_block_ranges_treat_sessions_as_independent():
    from strata.plan import result as R
    from strata.plan import schema as S
    one = S.Study.model_validate({"symbol": "SPY", "measure": {"type": "frequency", "outcome": {
        "type": "compare", "left": {"type": "close"}, "op": ">", "right": {"type": "open"}}}})
    six = S.Study.model_validate({"symbol": "SPY", "measure": {"type": "frequency", "outcome": {
        "type": "compare", "left": {"type": "close", "day": 5}, "op": ">", "right": {"type": "close"}}}})
    a = {"sessions": {"in_period": 100}, "measure": {"type": "frequency", "k": 50, "n": 100}, "selected": ["2024-01-02"]}
    assert R.notes(one, a)[-1].startswith("Intervals and p-values treat sessions as independent")
    assert R.notes(six, a)[-1].startswith("The 95% ranges come from whole blocks of sessions")


class _FakeStore:   # SYNTHETIC: a session before the one-minute history (daily bars only)
    def stored_symbols(self):
        return ["SPY"]

    def read_minutes(self, sym, a, b):
        import polars as pl
        return pl.DataFrame()

    def read_daily(self, sym):
        import polars as pl
        from datetime import date
        return pl.DataFrame({"date": [date(2008, 10, 9), date(2008, 10, 10)], "open": [95.0, 86.76], "high": [96.0, 93.94],
                             "low": [90.0, 83.58], "close": [90.7, 88.5], "volume": [1, 1]})


def test_a_session_before_the_minute_history_returns_its_daily_record():
    try:
        out = L.bars("SPY", "2008-10-10", store=_FakeStore())
    except Exception as e:   # the fake store lacks what _bars_list needs: say so rather than pass silently
        raise AssertionError(f"bars() on a daily-only session raised {e!r}")
    assert out["bars"] == [] and out["previous_close"] == 90.7
    assert out["day"] == {"open": 86.76, "high": 93.94, "low": 83.58, "close": 88.5}


def test_the_offline_notice_says_the_assistant_is_off_in_words_a_beginner_can_act_on():
    src = open(__import__("strata.ai.claude_code", fromlist=["x"]).__file__).read()
    assert "STRATA_OFFLINE is set" not in src and "The assistant is switched off in this copy of Strata" in src


def test_a_coin_flip_run_is_subtitled_as_a_baseline_with_its_seed_even_beside_another_seed():
    parts = {"instrument": "NQ", "entry": "every 60 minutes", "direction": "long or short by a seeded draw (seed 5)"}
    me = {**_facts("e", parts), "kind": "backtest", "asset_class": "future", "random_seed": 5}
    other = {**_facts("f", {**parts, "direction": "long or short by a seeded draw (seed 7)"}), "asset_class": "future", "random_seed": 7}
    assert L.subtitle_between(me, other) == "random direction (seed 5): a baseline, not a rule"


def test_slippage_averaging_under_a_cent_a_share_is_said_with_its_figure_and_a_cent_or_more_is_not():
    # SYNTHETIC: one bought leg filled 0.004 above its print on entry and 0.004 under on exit (3% of a $0.13 option)
    leg = {"kind": "option", "side": "buy", "contracts": 1, "multiplier": 100, "price_source": "trade_print",
           "entry_price": 0.134, "entry_print": 0.13, "exit_price": 0.096, "exit_print": 0.10, "exit_reason": "time_exit"}
    f = I.sub_tick_slippage([{"legs": [leg]}])
    assert f is not None and f["id"] == "slippage_under_a_tick"
    assert "$0.004 a share ($0.40 a contract of 100 shares), less than the one-cent tick" in f["text"]
    cent = {**leg, "entry_price": 0.14, "exit_price": 0.09}
    assert I.sub_tick_slippage([{"legs": [cent]}]) is None
    none = {**leg, "entry_price": 0.13, "exit_price": 0.10}
    assert I.sub_tick_slippage([{"legs": [none]}]) is None      # no slippage assumed: nothing to say here
