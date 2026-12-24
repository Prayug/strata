"""V12: what a stored result says in plain words (strata.plan.insight), on small hand-made records with exact numbers and on the
owner's real results when they are present (the real-data tests skip cleanly without them)."""
from __future__ import annotations

import json
import re
import pytest

from strata.plan import insight as I
from tests.conftest import REAL_DATA_DIR

RESULTS = REAL_DATA_DIR / "plan_results"
real = pytest.mark.skipif(not RESULTS.is_dir(), reason="the owner's stored results are not here")
FORBIDDEN = re.compile(r"\b(edge|edges|alpha|proven|works)\b", re.IGNORECASE)


# ----------------------------------------------------------------------------- hand-made records
def _trade(n: int, day: str, pnl: float, *, comm: float = 1.4, slip: float = 0.0, right: str = "C", side: str = "buy", flags=(), legs=None,
           entry_spot: float = 100.0, exit_spot: float = 101.0, **kw) -> dict:
    t = {"id": n, "strategy": "only", "entry_date": day, "entry_ts": 1705674900 + n * 86400, "exit_ts": 1705696200 + n * 86400,
         "exit_signal_ts": None, "exit_delay_seconds": 0, "pnl": pnl, "commissions": comm, "slippage": slip, "flags": list(flags),
         "entry_spot": entry_spot, "exit_spot": exit_spot,
         "max_risk": 100.0, "units": 1,
         "legs": legs if legs is not None else [{"id": "leg", "kind": "option", "right": right, "side": side, "contracts": 1,
                                                  "multiplier": 100.0, "price_source": "trade_print", "entry_print": 1.0,
                                                  "exit_print": 1.0, "exit_reason": "time_exit",
                                                  "exit_basis": None}]}
    t.update(kw)
    return t


def _backtest(trades: list[dict], status: str = "confirmed", **fig) -> dict:
    pnl = [t["pnl"] for t in trades]
    figures = {"trades": len(trades), "net_pnl": sum(pnl), "average_pnl_interval_95": [-50.0, 150.0], "p_value": 0.4, "t_stat": 0.9,
               "max_drawdown_dollars": 50.0, "max_drawdown_percent": 0.05, "underlying_change_percent": 12.5}
    figures.update(fig)
    return {"result_id": "abcdefabcdef", "kind": "backtest", "status": status, "symbol": "SPY", "question": "a hand-made test",
            "plan": {"kind": "backtest", "symbol": "SPY", "size": {"type": "contracts", "value": 1}, "exits": {},
                     "account": {"capital": 100000.0},
                     "costs": {"commission_per_contract": 0.7, "slippage_percent": 3.0, "slippage_dollars": 0.0}},
            "period": {"tested": {"start": "2024-01-18", "end": "2025-12-31", "sessions": 400}}, "headline": "SPY: a hand-made headline.",
            "figures": figures, "_trades": trades,
            "_raw": {"config": {"capital": {"initial_capital": 100000.0}, "execution": {"slippage_percent_first": True}},
                     "equity": [["2024-01-18", 100000.0], ["2024-01-19", 100100.0], ["2024-01-22", 100050.0], ["2024-01-23", 100340.0]]},
            "check": {"agree": True, "checks": []}}


FOUR = [_trade(1, "2024-01-19", 100.0, slip=6.0), _trade(2, "2024-01-22", -50.0, slip=3.0), _trade(3, "2025-02-03", 300.0, slip=9.0),
        _trade(4, "2025-03-04", -10.0, slip=1.0)]


def _texts(ins: dict) -> list[str]:
    return [f["title"] + " " + f["text"] for f in ins["findings"]]


# ----------------------------------------------------------------------------- single trades and shares
def test_leaving_out_the_best_and_the_best_three_trades_gives_exact_figures():
    c = I.concentration([100.0, -50.0, 300.0, -10.0])
    assert c["net"] == 340.0
    assert c["without_best"] == 40.0
    assert c["without_best_three"] == -50.0  # 340 - (300 + 100 - 10)
    assert c["without_worst"] == 390.0 and c["without_worst_three"] == 340.0 - (-50.0 - 10.0 + 100.0)
    # four trades: 1%, 5% and 10% of them round up to one trade, the best one, which made 300 of the 400 the winners made
    for k in ("1", "5", "10"):
        assert c["best_share"][k]["trades"] == 1 and c["best_share"][k]["share_percent"] == pytest.approx(75.0)
    assert c["worst_share"] is None  # the result is a profit: the losses' shares are not needed


def test_the_shares_of_the_best_one_five_and_ten_percent_count_trades_of_the_whole_test():
    wins = [50.0] * 10 + [10.0] * 90  # 200 trades in all, 100 of them winners summing 1,400
    assert I.top_share(wins, 0.01, 200) == {"trades": 2, "amount": 100.0, "share_percent": pytest.approx(100 * 100 / 1400)}
    assert I.top_share(wins, 0.05, 200)["trades"] == 10 and I.top_share(wins, 0.05, 200)["share_percent"] == pytest.approx(100 * 500 / 1400)
    assert I.top_share(wins, 0.10, 200)["trades"] == 20 and I.top_share(wins, 0.10, 200)["share_percent"] == pytest.approx(100 * 600 / 1400)


def test_a_loss_has_the_shares_of_its_worst_trades():
    c = I.concentration([-300.0, -100.0, 50.0, -50.0])
    assert c["worst_share"]["1"] == {"trades": 1, "amount": 300.0, "share_percent": pytest.approx(100 * 300 / 450)}


def test_a_result_that_one_trade_made_is_said_to_be_so():
    rec = _backtest([_trade(1, "2024-01-19", 500.0), _trade(2, "2024-01-22", -100.0), _trade(3, "2024-02-01", -100.0),
                     _trade(4, "2024-02-02", 50.0)])
    f = {x["id"]: x for x in I.backtest(rec)["findings"]}
    assert "one_trade" in f and f["one_trade"]["tone"] == "caution"
    assert "-$150.00" in f["one_trade"]["text"]
    assert "Removing one trade changes whether the test made or lost money." in f["one_trade"]["text"]


def test_a_result_that_three_trades_made_is_said_to_be_so():
    f = {x["id"]: x for x in I.backtest(_backtest(FOUR))["findings"]}
    assert "one_trade" not in f
    assert f["few_trades"]["numbers"]["without_one"] == 40.0 and f["few_trades"]["numbers"]["without_three"] == -50.0
    assert "Removing three trades" in f["few_trades"]["text"]


# ----------------------------------------------------------------------------- costs, years, sample, drift, chance
def test_costs_before_and_after_add_up_and_a_profit_lost_to_costs_is_named():
    trades = [_trade(1, "2024-01-19", -10.0, comm=1.4, slip=20.0), _trade(2, "2024-01-22", -5.0, comm=1.4, slip=10.0)]
    c = I.costs(trades)
    assert c == {"before_costs": pytest.approx(17.8), "slippage": 30.0, "commissions": 2.8, "net": -15.0,
                 "profitable_before_costs": True, "profitable_after_costs": False}
    f = {x["id"]: x for x in I.backtest(_backtest(trades))["findings"]}
    assert f["costs"]["title"] == "Costs turned a profit into a loss"
    assert f["costs"]["text"].startswith("Before costs it made $17.80. Costs took $32.80 ($2.80 in commissions and $30.00 in slippage), "
                                         "leaving a loss of $15.00.")


def test_years_samples_drift_and_chance_are_said_with_their_numbers():
    ins = I.backtest(_backtest(FOUR))
    f = {x["id"]: x for x in ins["findings"]}
    assert [(y["year"], y["pnl"], y["trades"], y["wins"]) for y in ins["by_year"]] == [(2024, 50.0, 2, 1), (2025, 290.0, 2, 1)]
    assert "Every year went the same way as the whole." in f["years"]["text"]
    assert "Fewer than 30 trades are too few to say much." in f["sample"]["text"] and f["sample"]["numbers"]["contains_zero"] is None  # no range from four trades
    assert "SPY rose 12.5% over the tested period. It rose during 4 of 4 holding periods (100.0%)." in f["drift"]["text"]
    assert "only buys calls, so a rising market alone helps it" in f["drift"]["text"]
    assert "chance" not in f                                     # nothing is said about chance from four trades
    assert ins["findings"][-1]["id"] == "not_an_edge"


def test_the_answer_of_a_backtest_states_the_result_before_and_after_costs():
    a = I.answer(_backtest(FOUR))
    # the lead runs from the first trade to the last (V13 fix8, users r2 D3), not from the tested period's first and last sessions
    assert a["lead"] == ("Over 4 trades from 19 Jan 2024 to 4 Mar 2025 this made $340.00 after costs. "
                         "Before costs it made $364.60; costs took $24.60.")
    assert a["points"][0] == "2 of 4 trades (50.0%) made money."
    assert "The best trade made $300.00 and the worst lost $50.00." in a["points"]


def test_the_series_of_a_backtest_are_built_from_its_record():
    s = I.series(_backtest(FOUR))
    assert s["account"] == {"start": 100000.0, "end": 100340.0}
    assert s["drawdown"][2] == ["2024-01-22", pytest.approx(-50 / 100100 * 100)]
    assert [m["month"] for m in s["monthly"]] == ["2024-01", "2025-02", "2025-03"] and s["monthly"][0]["pnl"] == 50.0
    assert sum(s["histogram"]["counts"]) == 4 and len(s["histogram"]["edges"]) == len(s["histogram"]["counts"]) + 1
    assert s["costs"]["net"] == 340.0


# ----------------------------------------------------------------------------- exit kinds
def _leg(**kw) -> dict:
    return {"id": "leg", "kind": "option", "side": "buy", "contracts": 1, "multiplier": 100.0, "exit_reason": "time_exit",
            "exit_basis": None, **kw}


@pytest.mark.parametrize("flags, legs, delay, kind", [
    (["closed_at_last_known_quote", "deferred_exit"], [_leg(exit_basis="expiration_value")], 60, "unavailable"),
    (["unfilled_at_end"], [_leg()], 0, "unavailable"),
    (["deferred_exit", "exit_at_last_session_price"], [_leg(exit_basis="expiration_value")], 60, "settlement"),
    ([], [_leg(exit_reason="expired_worthless")], 0, "settlement"),
    (["deferred_exit", "exit_at_last_session_price"], [_leg()], 0, "delayed"),
    ([], [_leg()], 120, "delayed"),
    (["exit_at_last_session_price"], [_leg()], 0, "older_trade"),
    (["stale_quotes", "trade_based_fill"], [_leg()], 0, "on_time"),
])
def test_exit_kinds_follow_their_order_of_precedence(flags, legs, delay, kind):
    t = _trade(1, "2024-01-19", 1.0, flags=flags, legs=legs, exit_delay_seconds=delay)
    assert I.exit_kind(t) == (kind, I.EXIT_LABELS[kind])


def test_an_exit_kind_the_trade_carries_is_used_with_the_age_of_its_price():
    t = _trade(1, "2024-01-19", 1.0, legs=[_leg(exit_print_age_seconds=0)], exit_kind="on_time", exit_requested_ts=1705696200, exit_ts=1705696200)
    d = I.exit_detail(t)
    assert d["kind"] == "on_time" and d["price_age_seconds"] == 0 and d["age_recorded"] is True
    assert d["note"] == "Closed at the planned time, 15:30, at a trade recorded in that minute."
    older = _trade(2, "2024-01-19", 1.0, legs=[_leg(exit_print_age_seconds=120)], exit_kind="older_trade", exit_requested_ts=1705696200,
                   exit_ts=1705696200)
    d = I.exit_detail(older)
    assert d["label"] == "from an earlier trade" and d["price_age_seconds"] == 120 and d["delay_seconds"] == 0
    # V13 recompute-backtests-2: the recorded age counts from the end of the trade's one-minute bar, so the sentence gives the range
    assert d["note"] == ("Closed at the planned time, 15:30, at the contract's last trade, made in the one-minute bar that ended 2 minutes "
                         "earlier (120-180 s before).")


def test_an_older_on_time_exit_never_claims_the_exact_time():
    d = I.exit_detail(_trade(1, "2024-01-19", 1.0))
    assert d["price_age_seconds"] is None and d["age_recorded"] is False
    assert "five minutes before" in d["note"] and "exact age is not known" in d["note"] and "recorded in that minute" not in d["note"]


def test_an_exit_at_the_close_from_the_last_trade_of_the_day_is_never_called_on_time():
    # the shape of a real engine-7.1.0 trade: asked for 15:30, closed at the 16:00 close at a trade 48 minutes old
    t = _trade(1, "2024-01-23", 1.0, legs=[_leg(exit_print_age_seconds=2880)], exit_kind="older_trade", exit_requested_ts=1706041800,
               exit_ts=1706043600, exit_delay_seconds=1800, exit_sessions_late=0, flags=["exit_at_last_session_price"])
    d = I.exit_detail(t)
    assert (d["kind"], d["requested_time"], d["filled_time"], d["delay_seconds"], d["sessions_late"]) == ("older_trade", "15:30", "16:00", 1800, 0)
    assert "planned time," not in d["note"] and "session's close (16:00)" in d["note"] and "made 48 minutes earlier" in d["note"]


def test_an_exit_carried_to_the_next_session_says_so():
    t = _trade(1, "2024-01-31", 1.0, legs=[_leg(exit_print_age_seconds=0)], exit_kind="delayed", exit_requested_ts=1706905800,
               exit_ts=1707143460, exit_delay_seconds=237660, exit_sessions_late=1)
    d = I.exit_detail(t)
    assert d["kind"] == "delayed" and d["sessions_late"] == 1 and d["requested_time"] == "2 Feb 2024 15:30"
    assert "carried over and closed on the next session, 5 Feb 2024 09:31" in d["note"] and "planned time," not in d["note"]


def test_a_settlement_after_a_decided_exit_and_a_position_with_no_exit_price():
    settled = _trade(1, "2024-08-01", -1.0, legs=[_leg(exit_basis="expiration_value", exit_print_age_seconds=None)], exit_kind="settlement",
                     exit_requested_ts=1722886200, exit_ts=1722974400, exit_sessions_late=1)
    d = I.exit_detail(settled)
    assert d["kind"] == "settlement" and "did not trade again before the last minute of its session" in d["note"] and "official close" in d["note"]
    open_ = _trade(2, "2026-12-04", 0.0, legs=[_leg()], exit_kind="unavailable", exit_requested_ts=1796416200)
    open_["exit_ts"] = None
    d = I.exit_detail(open_)
    assert d["kind"] == "unavailable" and d["filled_time"] is None and "in none of the figures" in d["note"]


def test_an_exit_due_at_the_moment_the_contract_expired_is_its_settlement_and_is_said_so():
    """A plan that closes at the close of the contract's last session: nothing went wrong, the exit IS the settlement (the
    time the exit was due equals the time it was settled). It is not said that the contract "did not trade again"."""
    t = _trade(1, "2024-08-06", -1.0, legs=[_leg(exit_basis="expiration_value", exit_print_age_seconds=None)], exit_kind="settlement",
               exit_requested_ts=1722974400, exit_ts=1722974400, exit_sessions_late=None)
    d = I.exit_detail(t)
    assert d["kind"] == "settlement" and d["delay_seconds"] == 0
    assert d["note"].startswith("The exit was due at 16:00, the moment this contract expired, so it was settled at expiration")
    assert "did not trade again" not in d["note"] and "official close" in d["note"]
    # a position the plan holds to expiration has no time asked for: the general sentence
    held = _trade(2, "2024-08-06", -1.0, legs=[_leg(exit_basis="expiration_value", exit_print_age_seconds=None)], exit_kind="settlement", exit_ts=1722974400)
    assert I.exit_detail(held)["note"].startswith("Settled at expiration at the option's value")


def test_a_delayed_exit_says_when_it_was_asked_for_and_when_it_was_filled():
    t = _trade(1, "2025-04-07", 1.0, flags=["deferred_exit"], exit_signal_ts=1744054200, exit_ts=1744054260, exit_delay_seconds=60)
    d = I.exit_detail(t)
    assert (d["kind"], d["requested_time"], d["filled_time"], d["delay_seconds"]) == ("delayed", "15:30", "15:31", 60)


# ----------------------------------------------------------------------------- studies
def _study(status: str = "confirmed") -> dict:
    hits = ["2024-01-01", "2024-01-02", "2025-01-06"]          # Mon, Tue, Mon
    misses = ["2024-01-03", "2025-01-07"]                       # Wed, Tue
    return {"result_id": "123456abcdef", "kind": "study", "status": status, "symbol": "SPY", "question": "how often",
            "plan": {"kind": "study", "symbol": "SPY", "where": [{"type": "x"}]},
            "headline": ("SPY. On 3 of 5 qualifying sessions (60.0%), the close is above the open. "
                         "On 2 of 5 qualifying sessions (40.0%), the close is below the open."),
            "measure": "how often the close is above the open",
            "figures": {"measure": {"type": "frequency", "k": 3, "n": 5, "percent": 60.0, "interval_95": [23.07, 88.24],
                                    "baseline": {"k": 4, "n": 8, "percent": 50.0}}},
            "_raw": {"first": {"measure": {"type": "frequency", "k": 3, "n": 5, "hits": hits, "misses": misses, "unknown": []}}},
            "more": [{"measure": "how often the close is below the open", "status": status,
                      "headline": "SPY. On 2 of 5 qualifying sessions (40.0%), the close is below the open.",
                      "figures": {"measure": {"type": "frequency", "k": 2, "n": 5, "percent": 40.0}},
                      "_raw": {"first": {"measure": {"type": "frequency", "k": 2, "n": 5, "hits": misses, "misses": hits,
                                                     "unknown": []}}}}],
            "check": {"agree": status == "confirmed", "differences": [{"date": "2024-01-02", "first": 1, "second": 2}],
                      "differences_total": 1}}


def test_the_measures_of_a_study_are_split_by_year_and_weekday_from_the_stored_dates():
    ms = I.study_measures(_study())
    assert [m["label"] for m in ms] == ["how often the close is above the open", "how often the close is below the open"]
    assert ms[0]["headline"] == "SPY. On 3 of 5 qualifying sessions (60.0%), the close is above the open."
    assert ms[0]["by_year"] == [{"year": 2024, "k": 2, "n": 3, "percent": pytest.approx(200 / 3)},
                                {"year": 2025, "k": 1, "n": 2, "percent": 50.0}]
    assert ms[0]["by_weekday"] == [{"weekday": "Mon", "k": 2, "n": 2, "percent": 100.0},
                                   {"weekday": "Tue", "k": 1, "n": 2, "percent": 50.0},
                                   {"weekday": "Wed", "k": 0, "n": 1, "percent": 0.0}]


def test_the_answer_of_a_study_compares_its_measures():
    a = I.answer(_study())
    assert a["lead"].startswith("On 3 of 5 qualifying sessions (60.0%), the close is above the open.")
    assert "That is higher than the 40.0% of qualifying sessions on which the close is below the open." in a["lead"]
    f = {x["id"]: x for x in I.study(_study())["findings"]}
    assert "20.0 points higher than the 40.0% of the other measure" in f["measures"]["text"]
    assert "too few to say much" in f["sample"]["text"]


AT5 = {"zone": "America/New_York", "anchor": "open", "minutes": 5}
P5 = {"type": "price", "at": AT5, "day": 0}
CLOSE_ABOVE_P5 = {"type": "compare", "left": {"type": "close", "day": 0}, "op": ">", "right": P5}
CLOSE_BELOW_P5 = {"type": "compare", "left": {"type": "close", "day": 0}, "op": "<", "right": P5}


def _freq_study(other_n: int | None = None) -> dict:
    """A study with a real plan: how often the close is above the 09:35 price, on sessions with a green first candle, with a
    second measure; `other_n` sets how many sessions the condition left out."""
    hits, misses = ["2024-01-02"] * 60, ["2024-01-03"] * 40
    fig = {"type": "frequency", "k": 60, "n": 100, "percent": 60.0, "interval_95": [50.2, 69.1],
           "baseline": {"k": 60, "n": 100, "percent": 60.0}}
    if other_n is not None:
        fig["baseline"] = {"k": 60 + other_n // 2, "n": 100 + other_n, "percent": 100 * (60 + other_n // 2) / (100 + other_n)}
        fig["against_other_sessions"] = {"other_k": other_n // 2, "other_n": other_n, "other_percent": 50.0, "difference_points": 10.0,
                                         "p_value": 0.04}
    return {"result_id": "abcdef123456", "kind": "study", "status": "confirmed", "symbol": "SPY", "question": "how often",
            "plan": {"kind": "study", "symbol": "SPY",
                     "where": [{"type": "compare", "left": P5, "op": ">", "right": {"type": "open", "day": 0}}],
                     "measure": {"type": "frequency", "outcome": CLOSE_ABOVE_P5},
                     "more_measures": [{"type": "frequency", "outcome": CLOSE_BELOW_P5}]},
            "conditions": [{"text": "the price 5 minutes after the open is above the open", "true": 100, "false": other_n or 0,
                            "unknown": 0}],
            "headline": "SPY. On 60 of 100 qualifying sessions (60.0%), the close is above the price 5 minutes after the open.",
            "measure": "how often the close is above the price 5 minutes after the open",
            "figures": {"measure": fig},
            "_raw": {"first": {"measure": {"type": "frequency", "k": 60, "n": 100, "hits": hits, "misses": misses, "unknown": []}}},
            "more": [{"measure": "how often the close is below the price 5 minutes after the open", "status": "confirmed",
                      "headline": "SPY. On 38 of 100 qualifying sessions (38.0%), the close is below the price 5 minutes after the open.",
                      "figures": {"measure": {"type": "frequency", "k": 38, "n": 100, "percent": 38.0}},
                      "_raw": {"first": {"measure": {"type": "frequency", "k": 38, "n": 100, "hits": [], "misses": [], "unknown": []}}}}]}


def test_the_short_answer_of_a_study_is_its_figure_one_comparison_and_the_wording_counted_once():
    a = I.answer(_freq_study())
    assert a["figure"] == {"value": "60.0%", "caption": "60 of 100 sessions"}
    # w5 (#195): the second measure is named, not only numbered
    # users_r2 A17: a measure without a baseline of its own says it is compared with the first measure ("22.0 points lower"
    # alone read as lower than ordinary days)
    assert a["short"] == ["A second measure on the same sessions, how often the close is below the price 5 minutes after the open, came to 38.0% "
                          "(38 of 100), 22.0 points lower than the first measure's 60.0%."]
    assert a["counted"] == ("Sessions on which the close is above the price 5 minutes after the open, out of the sessions on which "
                            "the price 5 minutes after the open is above the open.")
    assert a["lead"].startswith("On 60 of 100 qualifying sessions (60.0%), the close is above")   # kept for older readers


@pytest.mark.parametrize("other_n, shown, conclusion", [(26, False, None), (60, True, False), (250, True, True)])
def test_the_sessions_left_out_are_compared_only_when_there_are_enough_of_them(other_n, shown, conclusion):
    ins = I.study(_freq_study(other_n))
    f = {x["id"]: x for x in ins["findings"]}
    if not shown:
        assert "baseline" not in f                     # too few: no comparison, and none with every session either
    else:
        assert f["baseline"]["title"] == "Against the other sessions"
        assert ("by chance" in f["baseline"]["text"]) is conclusion
        assert ("too few to draw a conclusion" in f["baseline"]["text"]) is (not conclusion)
    assert not any("without the conditions" in p for p in I.answer(_freq_study(other_n))["points"])


def test_a_study_without_a_second_measure_says_its_range_or_its_comparison_in_short():
    rec = _freq_study(250)
    rec["more"], rec["plan"]["more_measures"] = [], []
    # users_r2 A17: the selected sessions are the subject ("it was 50.0%, 10.0 points lower" read as the selected days lower)
    assert I.answer(rec)["short"] == ["That is 10.0 points higher than the 50.0% on the 250 sessions the conditions left out; chance alone "
                                      "would give a gap this large about 4 times in 100."]
    rec = _freq_study(26)
    rec["more"], rec["plan"]["more_measures"] = [], []
    assert I.answer(rec)["short"] == ["The 95% range for the share is 50.2% to 69.1%."]


def test_a_value_measure_answers_with_its_average_in_its_own_unit():
    plan = {"kind": "study", "symbol": "SPY", "where": [],
            "measure": {"type": "statistics", "value": {"type": "change", "from": {"type": "open", "day": 0},
                                                         "to": {"type": "close", "day": 0}, "unit": "percent"}}}
    vals = [[f"2024-01-0{i + 1}", v] for i, v in enumerate([0.5, -0.2, 1.1, 0.3, 0.8])]
    rec = {"kind": "study", "status": "confirmed", "symbol": "SPY", "plan": plan, "headline": "SPY. Across 5 sessions ...", "measure": "x",
           "figures": {"measure": {"type": "statistics", "n": 5, "mean": 0.5, "median": 0.5, "min": -0.2, "max": 1.1,
                                   "share_positive": 0.8}},
           "_raw": {"first": {"measure": {"type": "statistics", "n": 5, "values": vals}}}}
    a = I.answer(rec)
    assert a["figure"] == {"value": "+0.50%", "caption": "the average over 5 sessions"}
    assert a["short"] == ["The median was +0.50%; the values ran from -0.20% to +1.10%.", "It was above zero on 80.0% of the sessions.",
                          "Fewer than 30 sessions are too few to say much."]
    assert a["counted"] == "The percent change from the open to the close on each session."
    assert I.study_measures(rec)[0]["value_kind"] == "percent"


def _group_study(n_red: int = 1328) -> dict:
    g = lambda label, k, n, op: {"label": label, "measure": {"type": "frequency", "k": k, "n": n, "percent": 100 * k / n},  # noqa: E731
                                 "where": [{"type": "compare", "left": P5, "op": op, "right": {"type": "open", "day": 0}}]}
    green, red = g("green", 765, 1392, ">"), g("red", round(n_red * 0.531), n_red, "<")
    return {"kind": "study", "status": "confirmed", "symbol": "SPY", "headline": "SPY. green: ...; red: ...",
            "plan": {"kind": "study", "symbol": "SPY", "measure": {"type": "frequency", "outcome": CLOSE_ABOVE_P5},
                     "groups": [{"label": x["label"], "where": x["where"]} for x in (green, red)]},
            "figures": {"measure": {"type": "frequency", "k": 1481, "n": 2746, "percent": 53.93},
                        "groups": [{k: v for k, v in x.items() if k != "where"} for x in (green, red)],
                        "difference": {"difference_points": 1.87, "p_value": 0.328}},
            "_raw": {"first": {"measure": {"type": "frequency", "k": 1481, "n": 2746, "hits": [], "misses": [], "unknown": []}}}}


def test_a_study_with_groups_answers_with_its_groups_and_no_figure():
    a = I.answer(_group_study())
    assert a["figure"] is None
    assert a["short"] == ["Green: 55.0% (765 of 1,392). Red: 53.1% (705 of 1,328).",
                          "The difference is 1.9 points, which chance alone would give about 33 times in 100."]
    assert a["counted"] == "Sessions on which the close is above the price 5 minutes after the open, counted separately in each group."
    gs = I.study(_group_study())["groups"]
    assert [(g["label"], g["k"], g["n"], g["small"]) for g in gs] == [("green", 765, 1392, False), ("red", 705, 1328, False)]
    assert gs[0]["definition"] == "sessions on which the price 5 minutes after the open is above the open"
    small = I.answer(_group_study(n_red=64))["short"][1]
    assert "chance" not in small and "too small a sample to draw a conclusion" in small


def test_a_split_names_its_bands_in_the_unit_of_the_split_value():
    assert I._band_label("-1 to -0.5", "percent") == "-1% to -0.5%"
    assert I._band_label("1 or more", "percent") == "1% or more"
    assert I._band_label("2016", None) == "2016"


# ----------------------------------------------------------------------------- withheld
def _digits(o) -> list[str]:
    return re.findall(r"\d", json.dumps(o))


def test_a_withheld_backtest_yields_no_number_anywhere():
    rec = _backtest(FOUR, status="withheld")
    rec["check"] = {"agree": False, "checks": [{"name": "late_exits", "ok": False, "failed": 3, "checked": 10, "detail": "3 of 10",
                                                "examples": [{"date": "2024-01-19"}]}]}
    a = I.answer(rec)
    assert "withheld" in a["lead"].lower() and a["points"] == [] and not _digits(a)
    assert not _digits(I.backtest(rec))
    assert I.series(rec) is None


def test_a_withheld_study_yields_no_number_anywhere():
    rec = _study(status="withheld")
    a = I.answer(rec)
    assert "withheld" in a["lead"].lower() and not _digits(a)
    assert (a["figure"], a["short"], a["counted"]) == (None, [], None)
    assert not _digits(I.study(rec))
    assert I.study_measures(rec) == []


def test_no_finding_calls_a_result_an_edge_or_proven():
    recs = [_backtest(FOUR), _backtest([_trade(1, "2024-01-19", 500.0), _trade(2, "2024-01-22", -100.0)]),
            _backtest(FOUR, status="withheld")]
    for r in recs:
        for t in _texts(I.backtest(r)) + [I.answer(r)["lead"]] + I.answer(r)["points"]:
            assert not FORBIDDEN.search(t), t
    for t in _texts(I.study(_study())) + [I.answer(_study())["lead"]]:
        assert not FORBIDDEN.search(t), t


# ----------------------------------------------------------------------------- the owner's real results
def _load(rid: str) -> dict:
    return json.loads((RESULTS / f"{rid}.json").read_text())


def _all() -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted(RESULTS.glob("*.json")) if not p.name.endswith(".head.json")]


@real
def test_every_real_backtest_adds_up_to_the_cent():
    n = 0
    for r in _all():
        if r.get("kind") != "backtest" or r.get("status") != "confirmed":
            continue
        n += 1
        f, c = r["figures"], I.costs(r["_trades"])
        assert round(sum(t["pnl"] for t in r["_trades"]), 2) == round(f["net_pnl"], 2), r["result_id"]
        assert round(c["before_costs"] - c["slippage"] - c["commissions"], 2) == round(f["net_pnl"], 2), r["result_id"]
        assert round(c["commissions"], 2) == round(f["commissions"], 2), r["result_id"]
        assert round(c["slippage"], 2) == round(f["slippage"], 2), r["result_id"]
        s = I.series(r)
        assert min(x[1] for x in s["drawdown"]) == pytest.approx(-f["max_drawdown_percent"]), r["result_id"]
    assert n >= 28


@real
def test_the_real_follow_the_candle_backtest_is_answered_in_plain_words():
    r = _load("a056957201e7")
    a = I.answer(r)
    # the first trade was entered on 19 Jan 2024, the tested period's first session was 18 Jan: the lead says the trades' span (users r2 D3)
    assert a["lead"] == ("Over 706 trades from 19 Jan 2024 to 4 Dec 2026 this lost $2,351.90 after costs. Before costs it made $5,988.00; "
                         "costs took $8,339.90.")
    assert a["points"][0] == "247 of 706 trades (35.0%) made money."
    f = {x["id"]: x for x in I.backtest(r)["findings"]}
    assert f["costs"]["title"] == "Costs turned a profit into a loss"
    # every exit of this test was at the planned time, from a trade recorded in the five minutes before it
    assert I.exit_kinds(r["_trades"]) == [{"kind": "on_time", "label": "on time", "count": 706}]   # w5: "on time" (A3)
    assert "exits" not in f


@real
def test_the_real_first_candle_study_is_answered_with_both_measures():
    r = _load("48f1880a8146")
    a = I.answer(r)
    assert a["lead"].startswith("On 1,385 of 2,720 qualifying sessions (50.9%), either (")
    assert ("That is lower than the 54.0% of qualifying sessions on which the close is above the price 5 minutes after the open."
            in a["lead"])
    ms = I.study_measures(r)
    assert [(sum(y["k"] for y in m["by_year"]), sum(y["n"] for y in m["by_year"])) for m in ms] == [(1385, 2720), (1470, 2720)]


@real
def test_no_real_finding_uses_the_forbidden_words():
    for r in _all():
        ins = I.backtest(r) if r.get("kind") == "backtest" else I.study(r)
        for t in _texts(ins) + [I.answer(r)["lead"]] + I.answer(r)["points"]:
            assert not FORBIDDEN.search(t), (r["result_id"], t)


@real
def test_the_real_first_candle_study_answers_with_its_figure_and_leaves_out_the_flat_candles():
    r = _load("48f1880a8146")
    a = I.answer(r)
    assert a["figure"] == {"value": "50.9%", "caption": "1,385 of 2,720 sessions"}
    # users_r2 A17: the second measure against ITS OWN baseline (every session with a value), not against the first measure:
    # "3.1 points higher" read as better than ordinary days, when ordinary days were 53.9%
    assert a["short"] == ["A second measure on the same sessions, how often the close is above the price 5 minutes after the open, came to 54.0% "
                          "(1,470 of 2,720), against 53.9% on every session with a value (2,746): 0.1 points higher."]
    assert a["counted"].startswith("Sessions on which either (") and a["counted"].endswith("differs from the open.")
    # the 26 sessions with a flat first candle are too few to compare with (the outcome cannot happen on them)
    assert "baseline" not in {f["id"] for f in I.study(r)["findings"]}
    assert not any("2,746" in p for p in a["points"])


@real
def test_the_real_green_and_red_study_answers_with_its_two_groups():
    a = I.answer(_load("848575d1b2e7"))
    assert a["figure"] is None
    assert a["short"] == ["first 5-min candle green: 55.0% (765 of 1,392). first 5-min candle red: 53.1% (705 of 1,328).",
                          "The difference is 1.9 points, which chance alone would give about 33 times in 100."]


@real
def test_every_real_study_has_a_short_answer_without_the_condition_tree():
    n = 0
    for r in _all():
        if r.get("kind") != "study" or r.get("status") != "confirmed":
            continue
        n += 1
        a = I.answer(r)
        assert a["short"] and a["counted"], r["result_id"]
        fs = r.get("figures") or {}
        assert (a["figure"] is None) == bool(fs.get("groups") or fs.get("split")), r["result_id"]
        for s in a["short"]:
            assert "either (" not in s and len(s) < 260 and not FORBIDDEN.search(s), (r["result_id"], s)
    assert n >= 11


# ----------------------------------------------------------------------------- how the exits were made, and one setting of the rule
def _finding_of(rec: dict, id_: str) -> dict | None:
    return next((f for f in I.backtest(rec)["findings"] if f["id"] == id_), None)


def test_an_exit_priced_from_an_earlier_trade_is_said_to_be_at_the_planned_time_and_a_late_one_is_not():
    T = 1705696200
    trades = [_trade(i, "2024-01-19", 10.0, legs=[_leg(exit_print_age_seconds=0)], exit_kind="on_time", exit_requested_ts=T, exit_ts=T)
              for i in range(1, 39)]
    trades.append(_trade(39, "2024-01-19", 5.0, legs=[_leg(exit_print_age_seconds=120)], exit_kind="older_trade", exit_requested_ts=T, exit_ts=T))
    trades.append(_trade(40, "2024-01-19", -5.0, legs=[_leg(exit_print_age_seconds=0)], exit_kind="delayed", exit_requested_ts=T, exit_ts=T + 120))
    f = _finding_of(_backtest(trades), "exits")
    assert f["title"] == "How the exits were made" and f["tone"] == "plain"
    assert f["text"] == ("Of 40 exits, 38 were made at the planned time at a trade recorded in that minute. 1 was made at the planned time "
                         "at the price of an earlier trade, because the contract had not traded in that minute; 1 was made later than "
                         "planned, at the first recent trade.")
    assert "not at the planned time" not in f["text"]
    # every exit a trade of that minute: nothing to say
    assert _finding_of(_backtest(trades[:38]), "exits") is None


def test_positions_held_to_expiration_as_planned_are_not_counted_as_exits_gone_wrong():
    T = 1705696200
    held = [_trade(i, "2024-01-19", 10.0, exit_kind="settlement", exit_requested_ts=None, exit_ts=T) for i in range(1, 31)]
    assert _finding_of(_backtest(held), "exits") is None
    waited = _trade(31, "2024-01-19", -10.0, exit_kind="settlement", exit_requested_ts=T - 3600, exit_ts=T)
    f = _finding_of(_backtest(held + [waited]), "exits")
    assert "30 were settled at expiration as the plan says (held to expiration, or due to close at the moment the contract expired)" in f["text"]
    assert "1 was settled at expiration because the contract did not trade again after the planned time" in f["text"]


def test_an_exit_due_at_the_moment_the_contract_expired_is_a_settlement_as_planned_in_the_findings():
    """A same-day option with its exit at the close: every exit is due at the moment the contract expires, so every one is a
    settlement, as planned. The findings used to say that none was made at the planned time and that all "were settled at
    expiration because the contract did not trade again"."""
    T = 1705696200
    due = [_trade(i, "2024-01-19", 10.0, exit_kind="settlement", exit_requested_ts=T, exit_ts=T) for i in range(1, 31)]
    assert I.settled_as_planned(due[0])
    assert _finding_of(_backtest(due), "exits") is None
    waited = _trade(31, "2024-01-19", -10.0, exit_kind="settlement", exit_requested_ts=T - 3600, exit_ts=T)
    assert not I.settled_as_planned(waited)
    f = _finding_of(_backtest(due + [waited]), "exits")
    assert f["numbers"]["settled_as_planned"] == 30
    assert "30 were settled at expiration as the plan says" in f["text"] and "1 was settled at expiration because the contract did not trade again" in f["text"]


def test_an_exit_closed_at_the_close_from_the_last_trade_of_the_day_is_never_counted_as_made_at_the_planned_time():
    T = 1705696200
    on = [_trade(i, "2024-01-19", 10.0, legs=[_leg(exit_print_age_seconds=0)], exit_kind="on_time", exit_requested_ts=T, exit_ts=T) for i in range(1, 30)]
    late = _trade(30, "2024-01-19", -5.0, legs=[_leg(exit_print_age_seconds=2880)], exit_kind="older_trade", flags=["exit_at_last_session_price"],
                  exit_requested_ts=T - 1800, exit_ts=T)
    assert I.closed_late(late) and not I.closed_late(on[0])
    f = _finding_of(_backtest(on + [late]), "exits")
    assert f["text"] == ("Of 30 exits, 29 were made at the planned time at a trade recorded in that minute. 1 was closed at the session's close, later "
                         "than planned, at the contract's last trade of the day, because no recent trade was recorded at the planned time or after it.")
    assert "made at the planned time at the price of an earlier trade" not in f["text"]
    assert f["numbers"]["closed_at_the_close_later_than_planned"] == 1


def test_in_an_older_record_a_deferred_exit_that_ended_in_settlement_is_not_called_planned():
    """Records made before engine 7.1.0 do not hold the time an exit was due. A settlement there is as the plan says unless the
    exit was deferred or delayed; that one waited for a trade that never came."""
    held = _trade(1, "2024-01-19", 1.0, legs=[_leg(exit_basis="expiration_value", exit_reason="expired_worthless")])
    deferred = _trade(2, "2024-01-22", -1.0, flags=["deferred_exit"], exit_delay_seconds=600,
                      legs=[_leg(exit_basis="expiration_value", exit_reason="expired_worthless")])
    assert I.settled_as_planned(held) and not I.settled_as_planned(deferred)
    f = _finding_of(_backtest(FOUR[:3] + [held, deferred]), "exits")
    assert f is not None and "1 was settled at expiration as the plan says" in f["text"]
    assert "1 was settled at expiration because the contract did not trade again after the planned time" in f["text"]
    assert "1 were" not in f["text"]
    assert "did not trade again between the planned time and the last minute before it expired" in I.exit_detail(deferred)["note"]


def test_a_note_never_holds_the_word_none_when_a_trade_has_no_times():
    for t in ({}, {"legs": None}, {"exit_kind": "older_trade"}, {"exit_kind": "older_trade", "flags": ["exit_at_last_session_price"]},
              {"exit_kind": "delayed"}, {"exit_kind": "delayed", "exit_sessions_late": 1}, {"exit_kind": "on_time"}, {"exit_kind": "settlement"}):
        note = I.exit_detail(t)["note"]
        assert "None" not in note and ", ," not in note and "  " not in note, (t, note)
    assert I.exit_detail({})["note"].startswith("Closed at the planned time at the contract's last trade of the five minutes before.")


def test_the_early_close_policy_is_not_listed_as_an_entry_setting():
    rec = _backtest(FOUR)
    rec["parts"] = [{"role": "entry", "path": "entry.at[0]", "text": "at 09:35 New York time"},
                    {"role": "entry", "path": "early_close", "text": "on a session that closes early (13:00) no position is opened"},
                    {"role": "exit", "path": "exits.time", "text": "close it at 15:30 New York time on the entry day"}]
    f = _finding_of(rec, "choices")
    assert f["numbers"]["choices"] == ["enter at 09:35 New York time", "close it at 15:30 New York time on the entry day"]


def test_a_record_made_before_ages_were_kept_does_not_claim_a_trade_in_that_minute():
    late = _trade(4, "2024-01-22", 1.0, exit_signal_ts=1705696200 + 4 * 86400, exit_delay_seconds=120, exit_ts=1705696200 + 4 * 86400 + 120,
                  flags=["exit_delayed_no_print"])
    f = _finding_of(_backtest(FOUR[:3] + [late]), "exits")
    assert f is not None and "the contract's last trade of the five minutes before" in f["text"] and "recorded in that minute" not in f["text"]


def test_the_plans_own_entry_and_exit_choices_are_named_as_one_setting():
    rec = _backtest(FOUR)
    assert _finding_of(rec, "choices") is None                      # no reading by parts: nothing is made up
    rec["parts"] = [{"path": "symbol", "role": "instrument", "text": "SPY"},
                    {"path": "entry.at[0]", "role": "entry", "text": "at 09:35 New York time"},
                    {"path": "entry.max_open", "role": "entry", "text": "at most 1 position open at a time"},
                    {"path": "exits.time", "role": "exit", "text": "close it at 15:30 New York time on the entry day"},
                    {"path": "costs", "role": "costs", "text": "$0.70 commission per contract"}]
    f = _finding_of(rec, "choices")
    assert f["tone"] == "plain" and f["numbers"]["choices"] == ["enter at 09:35 New York time", "close it at 15:30 New York time on the entry day"]
    assert f["text"].startswith("This is the result of one setting: enter at 09:35 New York time; close it at 15:30 New York time on the entry day.")
    assert "Neighbouring settings were not run" in f["text"] and not FORBIDDEN.search(f["text"])


def test_a_backtest_withheld_for_missing_prices_says_so_once_and_without_a_number():
    """Two failed checks share the name "coverage" (the plan layer's count and the audit's own). The lead used to read "a check
    of this backtest failed ... (failed: coverage, coverage)"."""
    rec = _backtest(FOUR, status="withheld")
    rec["figures"] = {}
    rec["coverage"] = {"pairs_needed": 40, "pairs_missing": 7, "trades_affected": 5, "missing": [], "truncated": False}
    rec["check"] = {"agree": False, "checks": [{"name": "coverage", "ok": False, "checked": 40, "failed": 7, "detail": "7 contract-days", "examples": []},
                                                {"name": "coverage", "ok": False, "checked": 5, "failed": 5, "detail": "5 trades", "examples": []},
                                                {"name": "stub", "ok": True, "checked": 4, "failed": 0, "detail": "", "examples": []}]}
    assert I.missing_prices_only(rec)
    lead = I.answer(rec)["lead"]
    assert lead.startswith("This result gives no answer yet: some recorded option prices") and "be run again" in lead and "not a fault in the plan" in lead
    assert "coverage" not in lead and not any(ch.isdigit() for ch in lead) and "a check of this backtest failed" not in lead
    assert I.withheld_reason(rec) == I.MISSING_PRICES_REASON and not any(ch.isdigit() for ch in I.MISSING_PRICES_REASON)
    # with another failed check as well, the general words, each name once
    rec["check"]["checks"].append({"name": "exits", "ok": False, "checked": 4, "failed": 1, "detail": "", "examples": []})
    assert not I.missing_prices_only(rec)
    said = I.withheld_reason(rec)
    assert said.count("coverage") == 1 and "exits" in said and I.answer(rec)["lead"].startswith("The figures of this result are withheld")

