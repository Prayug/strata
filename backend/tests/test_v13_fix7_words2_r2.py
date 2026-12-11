"""Round r2 of the held-out users, the words of a result (strata.plan.insight): one year cutoff (A3), the selected days as the subject
and differences from the figures as shown (A17), closes priced past the maximum loss said and counted, never capped (A13), and the
method of a range kept out of the short view's large sentence (B2). Every record here is SYNTHETIC, made by hand with exact numbers;
the A13 trade copies the shape (not the data) of an engine 7.2.3 iron condor trade."""
from __future__ import annotations

import copy

from strata.plan import insight as I

P5 = {"type": "price", "at": {"zone": "America/New_York", "anchor": "open", "minutes": 5}, "day": 0}
ABOVE = {"type": "compare", "left": {"type": "close", "day": 0}, "op": ">", "right": P5}
BELOW = {"type": "compare", "left": {"type": "close", "day": 0}, "op": "<", "right": P5}


def _dates(year: int, n: int) -> list[str]:
    return [f"{year}-{1 + i // 28:02d}-{1 + i % 28:02d}" for i in range(n)]


def _study(fig: dict, hits: list[str], misses: list[str], more: list[dict] | None = None) -> dict:
    """A confirmed frequency study (SYNTHETIC) whose by-year split comes from the dates of its hits and misses."""
    return {"result_id": "abcdef123456", "kind": "study", "status": "confirmed", "symbol": "SPY", "question": "how often",
            "plan": {"kind": "study", "symbol": "SPY", "where": [{"type": "compare", "left": P5, "op": ">", "right": {"type": "open", "day": 0}}],
                     "measure": {"type": "frequency", "outcome": ABOVE},
                     "more_measures": [{"type": "frequency", "outcome": BELOW}] if more else []},
            "headline": "SPY. synthetic", "measure": "how often the close is above the price 5 minutes after the open",
            "figures": {"measure": fig},
            "_raw": {"first": {"measure": {"type": "frequency", "k": fig["k"], "n": fig["n"], "hits": hits, "misses": misses, "unknown": []}}},
            "more": more or []}


# ----------------------------------------------------------------------------- A3: one cutoff for a year's rate
def test_one_year_cutoff_of_twenty_sessions_is_the_constant_others_import():
    assert I.YEAR_MIN_SESSIONS == 20


def test_a_year_of_nineteen_sessions_is_left_out_of_the_year_range_and_named():
    # 2001: 30 of 30; 2002: 10 of 20; 2003: 10 of 19 (left out: under 20)
    hits = _dates(2001, 30) + _dates(2002, 10) + _dates(2003, 10)
    misses =[f"2002-{m[5:]}" for m in _dates(2002, 20)[10:]] + [f"2003-{m[5:]}" for m in _dates(2003, 19)[10:]]
    fig = {"type": "frequency", "k": 50, "n": 69, "percent": 100 * 50 / 69}
    f = {x["id"]: x for x in I.study(_study(fig, hits, misses))["findings"]}
    assert f["years"]["text"] == ("By calendar year it ranged from 50.0% in 2002 (10 of 20) to 100.0% in 2001 (30 of 30), "
                                  "over the years with at least 20 sessions (2003 had fewer).")
    assert f["years"]["numbers"]["min_sessions"] == 20


def test_when_only_one_year_qualifies_the_sentence_names_that_year_alone():
    # users_r2 A17: "from 57.1% in 2008 (16 of 28) to 57.1% in 2008 (16 of 28)"
    hits = _dates(2008, 16) + _dates(2009, 3)
    misses = [f"2008-{m[5:]}" for m in _dates(2008, 28)[16:]] + [f"2009-{m[5:]}" for m in _dates(2009, 5)[3:]]
    fig = {"type": "frequency", "k": 19, "n": 33, "percent": 100 * 19 / 33}
    f = {x["id"]: x for x in I.study(_study(fig, hits, misses))["findings"]}
    text = f["years"]["text"]
    assert text == "Only 2008 had 20 sessions or more: 57.1% (16 of 28); the other 1 year had fewer, too few to give a year's rate."
    assert "from" not in text and "2,008" not in text
    pts = I.answer(_study(fig, hits, misses))["points"]
    assert "Only 2008 had 20 sessions or more: 57.1%; the other 1 year had fewer, too few to give a year's rate." in pts


def test_a_split_by_year_uses_the_same_twenty_session_cutoff_and_one_year_alone_is_no_range():
    rows = [{"label": "2008", "k": 16, "n": 28, "percent": 100 * 16 / 28, "small": True},
            {"label": "2009", "k": 3, "n": 5, "percent": 60.0, "small": True},
            {"label": "2010", "k": 2, "n": 4, "percent": 50.0, "small": True}]
    said, lo, hi = I._range_sentences(rows, "years")
    assert said == ["Only 2008 had 20 sessions or more: 57.1% (16 of 28).",
                    "The other 2 have fewer than 20 sessions each, too few to say much."]
    rows.append({"label": "2011", "k": 12, "n": 25, "percent": 48.0, "small": True})
    said, lo, hi = I._range_sentences(rows, "years")
    assert said[0].startswith("Across the 2 years with 20 sessions or more, the share ran from 48.0% (2011")
    # other splits keep their own cutoff (SMALL_SAMPLE)
    said, _, _ = I._range_sentences(rows, "bands")
    assert "30 sessions" in " ".join(said)


# ----------------------------------------------------------------------------- A17: the subject, and differences as shown
def test_the_selected_sessions_are_the_subject_of_the_comparison_with_the_other_sessions():
    hits, misses = ["2024-01-02"] * 60, ["2024-01-03"] * 40
    fig = {"type": "frequency", "k": 60, "n": 100, "percent": 60.0, "interval_95": [50.2, 69.1],
           "baseline": {"k": 185, "n": 350, "percent": 100 * 185 / 350},
           "against_other_sessions": {"other_k": 125, "other_n": 250, "other_percent": 50.0, "difference_points": 10.0, "p_value": 0.04}}
    f = {x["id"]: x for x in I.study(_study(fig, hits, misses))["findings"]}
    assert f["baseline"]["text"].startswith("Here it was 60.0%, against 50.0% on the 250 other sessions with a value: 10.0 points higher.")
    short = I.answer(_study(fig, hits, misses))["short"]
    assert short == ["That is 10.0 points higher than the 50.0% on the 250 sessions the conditions left out; chance alone would give a gap "
                     "this large about 4 times in 100."]


def test_a_difference_is_worked_out_from_the_rounded_figures_shown_beside_it():
    # 46.14% against 46.26%: shown as 46.1% and 46.3%, so 0.2 points (the unrounded 0.12 printed "0.1" beside them)
    assert I._points(46.26, 46.14) == 0.2 and I._gap_words(46.14, 46.26) == "0.2 points lower"
    hits, misses = ["2024-01-02"] * 60, ["2024-01-03"] * 40
    fig = {"type": "frequency", "k": 60, "n": 130, "percent": 46.14, "baseline": {"k": 60, "n": 130, "percent": 46.14},
           "against_other_sessions": {"other_k": 125, "other_n": 250, "other_percent": 46.26, "difference_points": -0.12, "p_value": 0.9}}
    f = {x["id"]: x for x in I.study(_study(fig, hits, misses))["findings"]}
    assert "Here it was 46.1%, against 46.3% on the 250 other sessions with a value: 0.2 points lower." in f["baseline"]["text"]


def test_each_further_measure_in_the_short_view_is_set_against_its_own_baseline():
    hits, misses = ["2024-01-02"] * 506, ["2024-01-03"] * 494
    fig = {"type": "frequency", "k": 506, "n": 1000, "percent": 50.6, "baseline": {"k": 506, "n": 1000, "percent": 50.6}}
    more = [{"measure": "how often the close is below the price 5 minutes after the open", "status": "confirmed", "headline": "x",
             "figures": {"measure": {"type": "frequency", "k": 543, "n": 1000, "percent": 54.3,
                                     "baseline": {"k": 1086, "n": 2000, "percent": 54.3}}},
             "_raw": {"first": {"measure": {"type": "frequency", "k": 543, "n": 1000, "hits": [], "misses": [], "unknown": []}}}}]
    short = I.answer(_study(fig, hits, misses, more))["short"]
    # users_r2 A17: "54.3%: 3.7 points higher" was higher than the FIRST measure, read as higher than ordinary days
    assert short == ["A second measure on the same sessions, how often the close is below the price 5 minutes after the open, came to 54.3% "
                     "(543 of 1,000), against 54.3% on every session with a value (2,000): the same to one decimal."]


# ----------------------------------------------------------------------------- B2: the method goes to the small print
def test_the_block_method_stays_in_the_small_print_and_out_of_the_short_sentence():
    hits, misses = ["2024-01-02"] * 60, ["2024-01-03"] * 40
    fig = {"type": "frequency", "k": 60, "n": 100, "percent": 60.0, "interval_95": [45.0, 75.0],
           "interval_method": "whole 3-week blocks taken as the independent draws, 34 of them, with a cluster-robust standard error, because x"}
    rec = _study(fig, hits, misses)
    rec["plan"]["measure"]["outcome"] = {"type": "compare", "left": {"type": "close", "day": 3}, "op": ">", "right": {"type": "close", "day": 0}}
    short = " ".join(I.answer(rec)["short"])
    assert "The 95% range for the share is 45.0% to 75.0%; it allows for neighbouring sessions sharing the outcome." in short
    assert "cluster-robust" not in short and "independent draws" not in short
    f = {x["id"]: x for x in I.study(rec)["findings"]}
    assert "cluster-robust standard error" in f["sample"]["text"]


# ----------------------------------------------------------------------------- A13: closes priced past the maximum loss
def _condor(gross: float, exit_cash: float, reason: str = "stop_loss") -> dict:
    """A SYNTHETIC iron condor trade, $5 wide, sold for $221.47, maximum loss $278.53, in the shape engine 7.2.3 records."""
    legs = [{"id": i, "kind": "option", "right": r, "strike": k, "side": s, "contracts": 1, "multiplier": 100.0, "exit_price": p}
            for i, r, k, s, p in (("short_put", "P", 564.0, "sell", 7.7147), ("long_put", "P", 559.0, "buy", 2.5996),
                                  ("short_call", "C", 570.0, "sell", 0.0103), ("long_call", "C", 575.0, "buy", 0.0097))]
    return {"id": 244, "entry_date": "2025-03-10", "entry_ts": 1741615200, "exit_ts": 1741633500, "units": 1, "credit": True,
            "entry_cash": 221.47, "exit_cash": exit_cash, "commissions": 5.2, "gross_pnl": gross, "pnl": gross - 5.2, "max_loss": 278.53,
            "exit_reason": reason, "exit_kind": "on_time", "trigger_basis": "recorded", "legs": legs,
            "price_exit": {"reason": "stop_loss", "condition_ts": 1741633500, "carried_out_ts": 1741633500, "late": False, "late_seconds": 0}}


def test_a_close_priced_past_the_maximum_loss_is_said_in_the_trades_own_words_and_never_changed():
    t = _condor(-290.10, -511.57)
    before = copy.deepcopy(t)
    b = I.beyond_max_loss(t)
    assert b == {"beyond_dollars": 11.57, "max_loss": 278.53, "exit_debit_per_share": 5.1157, "width": 5.0}
    words = I.exit_words(t)
    assert words.endswith("; bought back for $5.12 a share on a $5.00-wide spread, $11.57 past its maximum loss of $278.53 before commissions")
    d = I.exit_detail(t)
    assert d["beyond_max_loss"] == b and "is not capped" in d["note"] and "were not at the same moment" in d["note"]
    assert t == before   # no fill, price or figure is touched


def test_a_close_within_the_maximum_loss_or_a_settlement_is_not_flagged():
    assert I.beyond_max_loss(_condor(-278.53, -500.00)) is None
    assert I.beyond_max_loss(_condor(-278.534, -500.004)) is None            # under half a cent: rounding of the stored prices
    assert I.beyond_max_loss(_condor(-290.10, -511.57, reason="expired_worthless")) is None
    assert I.beyond_max_loss({"pnl": -500.0, "commissions": 1.0}) is None    # no maximum loss recorded: nothing said


def test_the_closes_past_the_maximum_loss_are_counted_in_a_careful_about_finding_with_their_dollars():
    trades = [_condor(-290.10, -511.57), {**_condor(-353.40, -574.87), "id": 245, "entry_date": "2025-04-07"}, _condor(-100.0, -321.47)]
    f = I.beyond_max_loss_finding(trades)
    assert f["id"] == "beyond_max_loss" and f["tone"] == "caution"
    assert f["numbers"]["trades"] == 2 and f["numbers"]["of"] == 3 and f["numbers"]["beyond_dollars"] == round(11.57 + 74.87, 2)
    assert f["text"].startswith("2 of the 3 trades were closed at prices past their maximum loss, $86.44 beyond it in all before commissions "
                                "(2 bought back for more than the spread's width); the largest was the trade entered 7 Apr 2025")
    assert "no fill is capped or changed" in f["text"]
    assert I.beyond_max_loss_finding([_condor(-100.0, -321.47)]) is None
