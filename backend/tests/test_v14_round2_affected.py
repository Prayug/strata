"""V14, second round: which results of Strata 13 are told that a correction of the options engine touches them (strata.plan.affected).

Each case is a record as Strata 13 would have left it: a real one of today, with the engine's version put back and the wrong fact put in, or a few
made fields where the fact is a sum. A record without the fact must not be told: a warning on everything is no warning."""
from __future__ import annotations

import copy

import polars as pl
import pytest

from strata.plan import affected as AF
from tests import test_v14_round2_options as R2
from tests.test_v14_round2_options import MON, THU, WED, after_a_split  # noqa: F401  (a fixture)


@pytest.fixture(autouse=True)
def fresh():
    AF.clear()
    yield
    AF.clear()


def of_13(rec: dict, **changes) -> dict:
    return {**copy.deepcopy(rec), "symbol": rec["plan"]["symbol"], "engine_version": "7.2.4", **changes}  # what a saved record holds beside what the run gives


def said(rec: dict, store, about: str) -> list[tuple[str, str]]:
    """(level, sentence) of what is said of a record that holds these words."""
    AF.clear()
    return [x for x in AF.corrections(rec, store) if about in x[1]]


# ============================================================================ strikes further out than there were prices for
def with_strike(rec: dict, rule: dict, strike: float | None = None) -> dict:
    out = of_13(rec)
    out["plan"]["legs"][0]["strike"] = rule
    for t in out["_trades"] if strike else ():
        t["legs"][0]["strike"] = strike
    return out


@pytest.mark.parametrize("asked, was, told", [
    ({"type": "percent_otm", "percent": 10}, 104.0, True), ({"type": "fixed", "strike": 160}, 104.0, True), ({"type": "atm", "strikes": 40}, 104.0, True), ({"type": "atm", "points": 40}, 104.0, True),
    ({"type": "percent_otm", "percent": 2}, 102.0, False), ({"type": "fixed", "strike": 102}, 102.0, False), ({"type": "atm", "strikes": 2}, 102.0, False), ({"type": "atm", "points": 2}, 102.0, False),
    ({"type": "atm"}, None, False)], ids=lambda x: " ".join(map(str, x.values())) if isinstance(x, dict) else "")
def test_a_strike_the_modeled_prices_did_not_reach(after_a_split, asked, was, told):  # noqa: F811
    """The share stands at 100.07; prices were made up to the 104."""
    rec = with_strike(R2.ask_modeled(after_a_split, last=MON), asked, was)
    got = said(rec, after_a_split, "modeled prices are made for the strikes near the share's price")
    assert [x[0] for x in got] == (["affected"] if told else []), got
    assert not told or got[0][1].startswith("Its only entry was on another strike than the plan asks for (on 2024-03-04 at 10:00")
    assert not said(rec, after_a_split, "end-of-day quotes")  # another kind of price


def test_a_modeled_option_chosen_by_its_price_that_cost_another(after_a_split):  # noqa: F811
    rec = R2.ask_modeled(after_a_split, {"type": "premium", "dollars": 2})
    words = "modeled prices are made for the strikes near the share's price"
    assert len(rec["_trades"]) == 4 and not said(of_13(rec), after_a_split, words)
    [got] = said(with_strike(rec, {"type": "premium", "dollars": 30}), after_a_split, words)
    assert got[1].startswith("4 of its 4 entries were on another strike")


def test_end_of_day_quotes_do_not_say_what_was_quoted():
    leg = {"id": "c", "kind": "option", "right": "C", "strike": 540.0, "expiration": "2024-04-19"}
    rec = {"kind": "backtest", "engine_version": "7.2.4", "prices": {"used": "end_of_day"}, "plan": {"legs": [{"id": "c", "strike": {"type": "percent_otm", "percent": 8}}]},
           "_trades": [{"entry_date": "2024-03-04", "entry_spot": 500.0, "legs": [leg]}]}
    words = "on end-of-day quotes the last strike quoted"
    assert not said(rec, None, words)  # 8% out of the money is 540: that is the one it had
    rec["plan"]["legs"][0]["strike"]["percent"] = 12
    [got] = said(rec, None, words)
    assert got[0] == "affected" and got[1].startswith("May be affected: ")
    rec["prices"]["used"] = "intraday"  # recorded trades: the engine never took a neighbour there
    assert not said(rec, None, words)


# ============================================================================ a split
def test_modeled_prices_made_for_the_shares_of_another_day(after_a_split):  # noqa: F811
    """Monday's 100.07 taken as 50.04, as the prices stand in the store since the split."""
    rec, words = R2.ask_modeled(after_a_split), "in the shares of another day"
    assert not said(of_13(rec), after_a_split, words)
    wrong = of_13(rec)
    for t in wrong["_trades"][:2]:
        t["entry_spot"] /= 2
    [got] = said(wrong, after_a_split, words)
    assert got[0] == "affected" and got[1].startswith("2 of its 4 entries were worked out from a share price in the shares of another day (the first on 2024-03-04 at 10:00")
    later = of_13(R2.ask_modeled(after_a_split, first=THU))  # begins after the split
    later["_trades"][0]["entry_spot"] /= 2
    assert not said(later, after_a_split, words)


# ============================================================================ a minute in which the share did not trade
SILENT = "a waiting exit is now carried out also in a minute in which the share itself did not trade"


@pytest.mark.parametrize("missing, exits, told", [
    ({(WED, "11:00")}, {"time": "15:00", "profit_target": {"percent": 50}}, True), ({(WED, "09:45")}, {"time": "15:00", "profit_target": {"percent": 50}}, False),
    (set(), {"time": "15:00", "profit_target": {"percent": 50}}, False), ({(WED, "11:00")}, {"time": "15:00"}, False)], ids=["while a target waited", "before the entry", "no bar absent", "no target"])
def test_a_target_that_waited_through_a_minute_without_a_share_bar(tmp_path, monkeypatch, missing, exits, told):
    """The option doubles at 14:00; the position is bought at 10:00."""
    monkeypatch.setattr(R2, "FIVE", [WED])
    prints = [(WED, R2.fx.hm(m), k, "C", WED, 1.00) for m in range(571, 961) for k in range(498, 503)]
    monkeypatch.setattr(R2.fx, "write_minutes", lambda st, sym, days, spot: R2.without_minutes(st, days, 500.11, missing, sym))
    st = R2.fx.build(tmp_path, [WED], None, prints)
    rec = R2.fx.run(st, R2.fx.plan(period={"start": WED.isoformat(), "end": WED.isoformat()}, legs=[R2.leg()], entry={"at": ["10:00"]}, exits=exits), real_audit=True)
    assert len(rec["_trades"]) == 1
    got = said(of_13(rec), st, SILENT)
    assert [x[1][:18] for x in got] == (["May be affected: a"] if told else [])


@pytest.mark.parametrize("percent, told", [(0.5, True), (0.503, False)])
def test_a_move_of_the_share_that_could_be_met_exactly(percent, told):
    """From 100.00, half a percent up is 100.50: a price. 0.503% is 100.503, which no price in cents can be."""
    rec = {"kind": "backtest", "engine_version": "7.2.4", "prices": {"used": "intraday"}, "plan": {"exits": {"time": "15:00", "underlying_up": percent}},
           "_trades": [{"entry_date": "2024-03-04", "entry_minute": 600, "exit_time": "2024-03-04T15:00:00-05:00", "entry_spot": 100.0, "legs": [{"id": "c", "kind": "option", "strike": 100.0}]}]}

    class Whole:  # a store in which no share bar is missing
        root = "nowhere"
    AF_holes, AF._holes = AF._holes, lambda *a: {}
    try:
        assert bool(said(rec, Whole(), SILENT)) is told
    finally:
        AF._holes = AF_holes


# ============================================================================ budgets, the end of the stored prices, even trades
def bought(units: int, size: dict, cash: float = -110.00000000000001, account: dict | None = None, **trade) -> dict:
    t = {"entry_date": "2024-03-04", "entry_ts": 10, "exit_ts": 20, "units": units, "entry_cash": units * cash, "max_risk": units * -cash, "pnl": 5.0, "legs": [{"id": "c", "kind": "option", "strike": 100.0}], **trade}
    return {"kind": "backtest", "engine_version": "7.2.4", "prices": {"used": "intraday"}, "plan": {"size": size, "account": account or {}}, "_trades": [t]}


@pytest.mark.parametrize("rec, told", [
    (bought(9, {"type": "premium_dollars", "value": 1100}), True), (bought(10, {"type": "premium_dollars", "value": 1100}), False), (bought(9, {"type": "premium_dollars", "value": 1099}), False),
    (bought(9, {"type": "risk_dollars", "value": 1100}), True), (bought(9, {"type": "premium_percent", "value": 1.1}), True), (bought(9, {"type": "premium_percent", "value": 1.1}, account={"capital": 50_000}), False),
    (bought(1, {"type": "contracts", "value": 1}), False)], ids=["premium", "all bought", "a dollar short", "risk", "percent", "percent of less", "contracts"])
def test_a_budget_that_paid_for_one_unit_more(rec, told):
    """1.10 a share is 110.00000000000001 a contract in the computer; 1,100 dollars are ten of them."""
    got = said(rec, None, "one unit smaller than its budget pays for")
    assert [x[0] for x in got] == (["affected"] if told else [])


def test_a_percentage_is_taken_of_the_account_as_it_stood():
    """1% of 100,000 and of the 1,000 won before: 1,010 dollars, ten contracts at 101."""
    rec = bought(9, {"type": "premium_percent", "value": 1}, cash=-101.00000000000001, entry_ts=30, exit_ts=40)
    first = {**rec["_trades"][0], "entry_ts": 10, "exit_ts": 20, "pnl": 1000.0, "units": 3, "entry_cash": -300.0}
    rec["_trades"].insert(0, first)
    assert len(said(rec, None, "one unit smaller than its budget pays for")) == 1
    rec["plan"]["account"] = {"reinvest": False}  # then 1,000 dollars are nine
    assert not said(rec, None, "one unit smaller than its budget pays for")


def test_a_size_from_the_loss_at_the_stop_cannot_be_told():
    rec = bought(9, {"type": "risk_dollars", "value": 1100, "basis": "stop_loss"})
    [got] = said(rec, None, "udget that pays for a whole number of units")
    assert got[1].startswith("May be affected: ")


@pytest.mark.parametrize("expiration, reason, told", [
    ({"days": 14}, "the position would still be open when the stored option prices end (2024-07-12)", True), ({"days": 14, "pick": "exact"}, "the position would still be open when the stored option prices end (2024-07-12)", False),
    ({"days": 7, "pick": "at_least"}, "the position would still be open when the stored option prices end (2024-07-12)", True), ({"days": 14}, "the daily loss limit was reached", False)])
def test_entries_left_out_near_the_end_of_the_prices(expiration, reason, told):
    rec = {"kind": "backtest", "engine_version": "7.2.4", "prices": {"used": "intraday"}, "plan": {"legs": [{"id": "c", "expiration": expiration}]}, "_trades": [], "entries": {"skipped": [{"reason": reason, "count": 2}]}}
    assert bool(said(rec, None, "is now a trade when its option ends inside them")) is told


def test_an_even_trade_counted_as_a_winner():
    rec = bought(1, {"type": "contracts", "value": 1})
    rec["_trades"] = [{**rec["_trades"][0], "pnl": x} for x in (6e-14, -6e-14, 0.0, 12.0)]
    [got] = said(rec, None, "came out exactly even")
    assert got == ("affected", "2 of its 4 trades came out exactly even and were counted as a gain or a loss. They are neither now, so its winners, losers and share of winning trades change; its result in "
                               "dollars does not.")
    rec["_trades"] = rec["_trades"][2:]
    assert not said(rec, None, "came out exactly even")


def test_a_result_of_today_is_told_nothing(after_a_split):  # noqa: F811
    rec = R2.ask_modeled(after_a_split)
    assert AF.corrections(of_13(rec, engine_version=AF.current()), after_a_split) == []
    assert [x[0] for x in AF.corrections(of_13(rec), after_a_split)] == ["older"]


def test_a_study_and_a_futures_result_are_not_asked():
    for rec in ({"kind": "study", "engine_version": "7.2.4", "plan": {}}, {"kind": "backtest", "asset_class": "future", "engine_version": "7.2.4", "plan": {}, "_trades": [{"pnl": 6e-14}]}):
        assert not [f.key for f in AF.FIXES if f.key.startswith("options-") and ("future" if rec.get("asset_class") else rec["kind"]) in f.kinds]


# ============================================================================ the runs of the older tools
@pytest.mark.parametrize("mode, engine, told", [("trades", "7.2.4", True), ("trades", None, True), ("trades", "7.3.0", False), ("quotes", "7.2.4", False)])
def test_an_older_run_on_recorded_option_trades(mode, engine, told):
    run = {"meta": {"engine_version": engine}, "config": {"pricing": {"mode": mode}, "strategies": [{"legs": [{"id": "lc", "kind": "option", "strike": {"method": "atm_offset", "value": 0}}]}]}}
    got = [x for x in AF.notices(run) if "a strike that was downloaded only for a later moment of the same day" in x]
    assert len(got) == int(told) and all(x.startswith("May be affected: ") for x in got)
    run["config"]["strategies"][0]["legs"][0]["kind"] = "stock"
    assert not [x for x in AF.notices(run) if "a strike that was downloaded" in x]


# ============================================================================ futures: joined histories without a roll table, and ranges from a few trades
def futures_13(rec: dict | None = None, **changes) -> dict:
    """A futures record of Strata 13 with the few fields these two notices are read from."""
    base = {"kind": "backtest", "asset_class": "future", "status": "confirmed", "symbol": "NQ", "engine_version": "7.2.4",
            "series": {"kind": "provider_continuous", "rolls": "detected"},
            "plan": {"kind": "futures_backtest", "symbol": "NQ", "bar_minutes": 1, "entry": {"type": "at_time", "at": {"clock": "09:30"}}, "exits": {"flat_at": {"clock": "16:00"}}},
            "figures": {"trades": 30}, "equity": [{"trade_date": f"2026-10-{d:02d}", "trades": 1, "realised": 1.0} for d in range(1, 31)], "intervals": {}}
    return {**base, **(rec or {}), **changes}


def told_of_futures(rec: dict, about: str) -> list[tuple[str, str]]:
    return [(f.changes, said) for f, said in ((f, f.test(rec)) for f in AF.FIXES if f.key == about) if said is not False]


@pytest.mark.parametrize("series, exits, told", [
    ({"kind": "provider_continuous", "rolls": "detected"}, {"overnight": True}, True),
    ({"kind": "provider_continuous", "rolls": "detected"}, {"flat_at": {"clock": "16:00"}}, False),        # nothing is held over a night
    ({"kind": "provider_continuous", "rolls": "detected"}, {"flat_at": {"clock": "16:00"}, "stop": {"unit": "atr", "value": 2}}, True),  # its distance is measured over nights
    ({"kind": "provider_continuous", "rolls": "declared"}, {"overnight": True}, True),                      # a second file's table replaced the first's: the store decides
    ({"kind": "provider_continuous", "rolls": "declared"}, {"flat_at": {"clock": "16:00"}}, False),
    ({"kind": "contract", "rolls": "none"}, {"overnight": True}, False), ({"kind": "built_continuous", "rolls": "known"}, {"overnight": True}, False)])
def test_a_joined_history_whose_changes_were_found_by_size(series, exits, told):
    rec = futures_13(series=series)
    rec["plan"]["exits"] = exits
    got = told_of_futures(rec, "v14-futures-change-by-size")
    assert got == ([("figures", None)] if told else []), got  # None: it may be affected, it is not known to be


@pytest.mark.parametrize("with_a_trade, interval, told", [(9, [-10.0, 12.0], True), (10, [-10.0, 12.0], False), (2, [-10.0, 12.0], True), (2, None, False)])
def test_a_range_from_a_few_trades(with_a_trade, interval, told):
    days = [{"trade_date": f"2026-10-{d:02d}", "trades": int(d <= with_a_trade), "realised": 1.0} for d in range(1, 31)]
    rec = futures_13(equity=days, intervals={"net_pnl": interval} if interval else {})
    got = told_of_futures(rec, "v14-futures-few-trades")
    assert got == ([("report", True)] if told else []), got
    assert not told_of_futures({**rec, "kind": "study"}, "v14-futures-few-trades")  # a study counts days, not trades
    assert bool(told_of_futures(rec, "v14-futures-interval")) == (interval is not None and not told)  # one figure, one sentence: wider now, or no longer given


@pytest.mark.parametrize("key", ["v14-futures-change-by-size", "v14-futures-few-trades"])
def test_the_new_futures_notices_reach_the_page(key, after_a_split):  # noqa: F811
    """Through the whole path: from the stored record to the sentence and the level its page shows."""
    if key.endswith("size"):
        rec, level, words = futures_13(), "affected", "history joins contract months without saying when one follows the other"
        rec["plan"]["exits"] = {"overnight": True}
    else:
        rec, level, words = futures_13(equity=[{"trades": 1, "realised": 1.0}] * 4, figures={"trades": 4}, intervals={"net_pnl": [-1.0, 2.0]}, series={"kind": "contract"}), "report", "Its trades came on fewer than ten trading days"
    [got] = said(rec, after_a_split, words)
    assert got[0] == level, got
    assert ("May be affected: " in got[1]) == key.endswith("size")


HALF_DAY = "trade 9: opened on 2024-11-29 at 13:00, at or after that session's close (13:00): the moment does not exist that day"


@pytest.mark.parametrize("failed, level, told", [
    ({"entries": HALF_DAY}, "recheck", "the last minute of a day that closes at 13:00"),
    ({"each trade was a credit or a debit": "20: debit"}, "recheck", "The calculation and its check have both been corrected in places since, so a new run may confirm it."),
    ({"coverage": "2024-12-17 SPY241217P00515000"}, "older", None),                       # only prices that were never downloaded: a new run finds the same
    ({"entries": HALF_DAY, "coverage": "2024-12-17 SPY241217P00515000"}, "older", None),  # and beside another cause they are still missing
])
def test_a_withheld_result_says_that_a_new_run_may_confirm_it(after_a_split, failed, level, told):  # noqa: F811
    """A result withheld by an earlier version was only called old, and "Check the numbers" passed it over (V14)."""
    checks = [{"name": k, "ok": False, "failed": 1, "detail": "", "examples": [v]} for k, v in failed.items()] + [{"name": "cash", "ok": True}]
    got = AF.corrections(of_13(R2.ask_modeled(after_a_split), status="withheld", check={"checks": checks}), after_a_split)
    assert [x for x, _ in got] == (["older", "recheck"] if level == "recheck" else ["older"])
    assert told is None or told in got[1][1]


def test_of_a_withheld_result_nothing_is_said_to_stand(monkeypatch):
    """It shows no figure: a correction that changes only what is said beside the figures is not told of it."""
    monkeypatch.setattr(AF, "FIXES", [AF.Fix("x", "7.3.0", ("backtest",), lambda rec: True, "It says more now.", changes="report")])
    levels = lambda status: [x for x, _ in AF.corrections({"kind": "backtest", "status": status, "engine_version": "7.2.4", "check": {"checks": [{"name": "coverage", "ok": False}]}})]  # noqa: E731
    assert levels("confirmed") == ["older", "report"] and levels("withheld") == ["older"]
