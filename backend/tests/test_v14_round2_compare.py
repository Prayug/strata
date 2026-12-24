"""V14, the comparison and the names after the second review. Every expected number here is worked out by hand beside it.

Pins down: the rows without the best trades follow the slippage and the days that are chosen; a day on which a plan's own limit kept
it out is a day on which it made $0, and the other's profit of that day counts; a strategy without a trade is named and never
ranked; counts of days always belong to the stretch they are given for; a name never says another trade than the one tested."""
from __future__ import annotations

import copy
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from strata.core import calendar as cal
from strata.plan import compare as CP
from strata.plan import result as RS
from strata.plan import sidebyside as S
from strata.plan import starters as ST
from strata.plan import whatif as WF
from strata.plan import words as W
from strata.plan.toolkit import PLAN
from tests.test_v12_compare import _leg, _record, _trade

DAYS = ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08", "2024-01-09", "2024-01-10", "2024-01-11", "2024-01-12", "2024-01-16"]
CALENDAR = lambda _symbol: ["2023-12-29", *DAYS, "2024-01-17"]  # noqa: E731


def ts(day: str, clock: str) -> int:
    return int(datetime.fromisoformat(f"{day}T{clock}:00").replace(tzinfo=ZoneInfo("America/New_York")).timestamp())


def run_(rid: str, made: dict[str, float], asked: list[str] | None = None, days: list[str] = DAYS, skipped: list[dict] | None = None, sold: dict[str, float] | None = None, **plan) -> dict:
    """A finished backtest: what it made on each day, the days it asked for a trade on, and why some were not made. `sold`: the price each
    option bought at 1.00 was sold at, so that other slippage can be worked out from it."""
    trades = [_trade(k + 1, d, x, entry_ts=ts(d, "09:35"), exit_ts=ts(d, "15:30"), **({"legs": [_leg("buy", 1.0, sold[d])]} if sold else {})) for k, (d, x) in enumerate(made.items())]
    r = _record(rid, trades, **plan)
    r["period"] = {"tested": {"start": days[0], "end": days[-1], "sessions": len(days)}}
    r["entries"] = {"skipped": skipped or []}
    r["_raw"]["moments"] = [{"position": "only", "date": d, "minute": 575} for d in (asked or made)]
    r["_raw"]["equity"] = [[d, 100000.0] for d in days]
    return r


# ------------------------------------------------------------------------------------------------ without the best trades
# one option bought at 1.00 each day and sold at these prices, without a commission
SOLD = dict(zip(DAYS, [2.00, 1.50, 0.50, 1.00, 0.80]))
AS_RUN = {"2024-01-02": 100.0, "2024-01-03": 50.0, "2024-01-04": -50.0, "2024-01-05": 0.0, "2024-01-08": -20.0}   # +80 in all
# at 10%: bought at 1.10, sold at 1.80, 1.35, 0.45, 0.90 and 0.72: +70, +25, -65, -20, -38, which is -28 in all


def test_without_the_best_trades_follows_the_slippage_that_was_chosen():
    recs = [run_("a", AS_RUN, sold=SOLD), run_("b", AS_RUN, sold=SOLD)]
    v = S.page(recs, {"slippage_percent": 10.0}, calendar=CALENDAR)
    f = v["scopes"]["full"]["items"]["a"]
    assert f["net"] == pytest.approx(-28.0)
    fewer = {r["id"]: r for r in f["what_if"]["trades"]}
    assert fewer["best1"]["net"] == pytest.approx(-98.0) and fewer["best1"]["dates"] == ["2024-01-02"]   # -28 less 70
    assert fewer["best3"]["net"] == pytest.approx(-103.0) and fewer["best3"]["dates"] == ["2024-01-02", "2024-01-03", "2024-01-05"]  # -65 and -38 are left
    as_run = S.page(recs, calendar=CALENDAR)["scopes"]["full"]["items"]["a"]["what_if"]
    assert [round(r["net"], 2) for r in as_run["trades"]] == [-20.0, -70.0]
    # what was run and the rows of other slippage never move with the choice
    assert f["what_if"]["asked"] == as_run["asked"] and f["what_if"]["costs"] == as_run["costs"]


def test_taking_the_best_trade_away_never_looks_like_an_improvement():
    for slip in (0.0, 1.0, 3.0, 5.0, 10.0):
        f = S.page([run_("a", AS_RUN, sold=SOLD), run_("b", AS_RUN, sold=SOLD)], {"slippage_percent": slip}, calendar=CALENDAR)["scopes"]["full"]["items"]["a"]
        best = max((0.9 if slip == 10 else 1 - slip / 100) * SOLD[d] * 100 - (100 + slip) for d in SOLD)
        assert best > 0 and f["what_if"]["trades"][0]["net"] == pytest.approx(f["net"] - best)


def test_the_best_trades_are_not_taken_away_where_they_lost_money_together():
    """+5, -10, -40, -50 and -60 come to -155. Without the best three, which lost 45 together, -110 would be left: a better total than the whole."""
    ids = lambda *pnl: {t["id"]: t["net"] for t in WF.rows(run_("a", dict(zip(DAYS, pnl))))["trades"]}  # noqa: E731
    assert ids(5.0, -10.0, -40.0, -50.0, -60.0) == {"best1": pytest.approx(-160.0)}
    assert ids(50.0, 20.0, -10.0, -40.0, -60.0) == {"best1": pytest.approx(-90.0), "best3": pytest.approx(-100.0)}   # -40 in all: the three made 60
    assert ids(-5.0, -10.0, -40.0, -50.0, -60.0) == {}


def test_where_other_costs_cannot_be_worked_out_the_rows_stay_with_the_figures_shown():
    held = run_("b", AS_RUN, sold=SOLD, size={"type": "risk_percent", "value": 1})
    v = S.page([run_("a", AS_RUN, sold=SOLD), held], {"slippage_percent": 10.0}, calendar=CALENDAR)
    f = v["scopes"]["full"]["items"]["b"]
    assert not next(i for i in v["items"] if i["id"] == "b")["recosted"] and f["net"] == pytest.approx(80.0) and f["what_if"]["trades"][0]["net"] == pytest.approx(-20.0)


def test_other_costs_and_the_best_trades_of_only_the_days_all_traded():
    """B traded on the first, third and fifth day. A made +100, -50 and -20 on them as run, and +70, -65 and -38 at 10%."""
    three = ["2024-01-02", "2024-01-04", "2024-01-08"]
    b = run_("b", {d: AS_RUN[d] for d in three}, sold={d: SOLD[d] for d in three})
    v = S.page([run_("a", AS_RUN, sold=SOLD), b], calendar=CALENDAR)
    w = v["scopes"]["common"]["items"]["a"]["what_if"]
    assert v["scopes"]["common"]["sessions"] == 3 and v["scopes"]["common"]["items"]["a"]["net"] == pytest.approx(30.0)
    nets = {r["slippage_percent"]: r["net"] for r in w["costs"]}
    # at 0, 1, 3, 5 and 10%: three options bought at 1.00 and sold for 3.30 in all, which is 330(1 - s) - 300(1 + s)
    assert nets == pytest.approx({0.0: 30.0, 1.0: 23.7, 3.0: 11.1, 5.0: -1.5, 10.0: -33.0})
    assert [r["net"] for r in w["trades"]] == pytest.approx([-70.0])   # three trades: the best one can be taken away, not the best three
    ten = S.page([run_("a", AS_RUN, sold=SOLD), b], {"slippage_percent": 10.0}, calendar=CALENDAR)["scopes"]["common"]["items"]["a"]
    assert ten["net"] == pytest.approx(-33.0) and ten["what_if"]["trades"][0]["net"] == pytest.approx(-103.0)
    assert {r["slippage_percent"]: r["net"] for r in v["scopes"]["full"]["items"]["a"]["what_if"]["costs"]}[10.0] == pytest.approx(-28.0)


# ------------------------------------------------------------------------------------------------ the one line under the other costs
def one_trade(legs: list[dict], pnl: float, percent: float = 0.0, dollars: float = 0.0, **plan) -> dict:
    return _record("a", [_trade(1, "2024-01-02", pnl, legs=legs)], costs={"commission_per_contract": 0.0, "slippage_percent": percent, "slippage_dollars": dollars}, **plan)


def test_exactly_nothing_is_not_called_a_loss():
    settled = WF.rows(one_trade([_leg("buy", 2.0, None, exit_reason="cash_settled", exit_price=2.10)], 4.0, 3.0))   # 210 - 200(1 + s): 10, 8, 4, 0, -10
    assert [round(r["net"], 6) for r in settled["costs"]] == [10.0, 8.0, 4.0, 0.0, -10.0]
    assert WF.sentence(settled) == "It would have broken even at 5% slippage and lost money at 10% slippage."
    level = WF.rows(one_trade([_leg("buy", 2.0, 2.0)], -12.0, 3.0))                                                  # 200(1 - s) - 200(1 + s): 0, -4, -12, -20, -40
    assert [round(r["net"], 6) for r in level["costs"]] == [0.0, -4.0, -12.0, -20.0, -40.0]
    assert WF.sentence(level) == "It breaks even without slippage and loses at every other one shown."
    two = _record("a", [_trade(1, "2024-01-02", 100.0), _trade(2, "2024-01-03", 0.0)])
    assert WF.sentence(WF.rows(two)) == "One trade made all of the gain."


def test_slippage_in_dollars_is_named_on_every_row_that_still_charges_it():
    w = WF.rows(one_trade([_leg("buy", 1.0, 1.05)], -5.0, 0.0, 0.05))      # bought at 1.05, sold at 1.00: -5 at 0%, and +5 with no slippage at all
    assert w["costs"][0]["net"] == pytest.approx(-5.0) and [r["label"] for r in w["costs"][:2]] == ["0% plus $0.05 a share", "1% plus $0.05 a share"]
    assert WF.sentence(w) == "It loses at every slippage shown, each with its $0.05 a share on top."
    better = WF.rows(one_trade([_leg("buy", 1.0, 1.12)], -4.42, 5.0, 0.05))   # 107 - 105 = +2 at 0%, 105.88 - 106 = -0.12 at 1%
    assert WF.sentence(better) == "It would have made money at 0% slippage plus $0.05 a share."
    plain = WF.rows(one_trade([_leg("buy", 1.0, 1.01)], -5.0, 3.0))           # +1 at 0%, -1.01 at 1%
    assert WF.sentence(plain) == "It would have made money only without slippage."


def test_no_figure_at_a_slippage_that_turns_a_credit_into_a_debit():
    """Sold at 2.00 and bought at 1.80. At 5% that is 1.90 less 1.89, still a credit; at 10% 1.80 less 1.98, a debit, and a run gives no figure."""
    legs = [_leg("sell", 2.0, 1.0), _leg("buy", 1.8, 0.95)]
    r = one_trade(legs, 0.0, exits={"stop_loss": {"multiple": 3}, "time": {"clock": "15:00"}})
    r["_trades"][0]["trigger_basis"] = "recorded"
    w = WF.rows(r)
    assert [c["slippage_percent"] for c in w["costs"]] == [0.0, 1.0, 3.0, 5.0]
    assert w["why_not"] == "At 10% slippage, 1 of its trades would have opened for a debit where its target or stop is written for a credit (or the reverse). A run at that slippage gives no figure either."
    r["plan"]["exits"] = {"stop_loss": {"percent": 100}, "time": {"clock": "15:00"}}      # a percentage means the same for both
    assert [c["slippage_percent"] for c in WF.rows(r)["costs"]] == [0.0, 1.0, 3.0, 5.0, 10.0]


@pytest.mark.parametrize("exits, said", [
    ({"flat_at": "16:00"}, "Other costs of a futures backtest are not worked out on paper. Change its costs and run it again."),
    ({"stop": {"points": 20}, "flat_at": "16:00"}, "The stop and the target of a futures trade are placed from its filled price"),
])
def test_a_futures_plan_without_a_stop_is_not_told_about_its_stop(exits, said):
    r = {"result_id": "a", "kind": "backtest", "status": "confirmed", "asset_class": "future", "plan": {"exits": exits, "costs": {"slippage_ticks": 1}}, "_trades": [{"id": 1, "pnl": 10.0, "entry_date": "2024-01-02"}]}
    assert WF.rows(r)["why_not"].startswith(said)


# ------------------------------------------------------------------------------------------------ what kept a plan out of a day
POSITION = "a position was already open (the plan allows 1 at a time)"
ACCOUNT = "the account did not have the buying power for it"
NO_PRICE = "no recorded price within five minutes"
EARLY = "the entry time does not exist on this session, which closes early, at 13:00 (the plan's early-close policy is \"keep_times\", the default)"


def why(reason: str, on: list[str]) -> dict:
    """One line of a record's skipped entries: it counts all of them and names the first five days."""
    return {"reason": reason, "count": len(on), "examples": sorted(set(on))[:5]}


def holding(rid: str, trades: list[tuple[str, str, float]], skipped: list[dict], days: list[str] = DAYS, asked: list[str] | None = None, **plan) -> dict:
    """A plan that enters at 09:35 when it holds nothing and closes at 15:30 some days later: (entered on, closed on, made)."""
    r = run_(rid, {a: x for a, _, x in trades}, asked or days, days, skipped, **plan)
    for t, (a, b, _) in zip(r["_trades"], trades):
        t.update(entry_ts=ts(a, "09:35"), exit_ts=ts(b, "15:30"), exit_time=f"{b}T15:30:00", exit_date=b)
    return r


# A holds from the 1st to the 4th day, from the 5th to the 8th, and from the 9th to the 10th: +30, -12, +6, which is +24
WEEKLY = [(DAYS[0], DAYS[3], 30.0), (DAYS[4], DAYS[7], -12.0), (DAYS[8], DAYS[9], 6.0)]
BUSY = [DAYS[i] for i in (1, 2, 3, 5, 6, 7, 9)]
# B trades every day: +50, +10 and +10 on the days A enters, and -20 on each of the other seven, which is -70
DAILY = {d: {0: 50.0, 4: 10.0, 8: 10.0}.get(i, -20.0) for i, d in enumerate(DAYS)}


def pair(*recs: dict, **kw) -> dict:
    return S.page(list(recs), calendar=CALENDAR, **kw)["pairs"][0]["every"]


def test_a_day_inside_its_own_position_made_nothing_and_the_others_loss_of_that_day_counts():
    """On the three days both trade B is ahead by 70 - 24 = 46. Over all ten days A made 24 and B lost 70: A is ahead by 94, 9.40 a day."""
    v = S.page([holding("a", WEEKLY, [why(POSITION, BUSY)]), run_("b", DAILY)], calendar=CALENDAR)
    e = v["pairs"][0]["every"]
    assert (e["days"], e["left_out"], e["both"], e["a_only"], e["b_only"], e["neither"]) == (10, 0, 3, 0, 7, 0)
    assert e["total_difference"] == pytest.approx(94.0) and e["mean_difference"] == pytest.approx(9.4)
    assert e["words"].startswith("Over all 10 days both were tested on, A ended $9.40 a day ahead of B on average")
    assert v["days"]["state"]["a"] == "tllltllltl"
    a = v["items"][0]
    assert a["could_not"] == {"count": 0, "reasons": []} and a["held"] == {"count": 7, "reasons": [{"words": "still in an earlier position", "count": 7}]}


def test_a_price_that_was_missing_while_a_position_was_open_changes_nothing():
    """The engine looks for a price before it looks at what is open, so the day can carry either reason. It made nothing in both cases."""
    r = holding("a", WEEKLY, [why(POSITION, BUSY[:4]), why(NO_PRICE, BUSY[4:])])
    assert pair(r, run_("b", DAILY))["total_difference"] == pytest.approx(94.0)


def test_an_account_that_ran_out_made_nothing_afterwards_and_only_the_day_without_a_price_is_left_out():
    """A lost 40 on each of two days and could not pay for seven more; on 10 January there was no price. Without it B made -70 + 20 = -50:
    A made -80, so B is ahead by 30 over nine days."""
    broke = [d for d in DAYS[2:] if d != "2024-01-10"]
    r = run_("a", {DAYS[0]: -40.0, DAYS[1]: -40.0}, DAYS, skipped=[why(ACCOUNT, broke), why(NO_PRICE, ["2024-01-10"])])
    v = S.page([r, run_("b", DAILY)], calendar=CALENDAR)
    e = v["pairs"][0]["every"]
    assert (e["days"], e["left_out"]) == (9, 1) and e["total_difference"] == pytest.approx(-30.0)
    assert v["days"]["state"]["a"] == "ttllllxlll"
    assert v["conclusion"]["why"].startswith("A could not pay for every entry (7 left out), so its total stops short.")
    assert v["items"][0]["could_not"]["count"] == 1 and v["items"][0]["held"]["reasons"] == [{"words": "the account could not pay for it", "count": 7}]


def test_days_that_cannot_be_told_apart_are_not_guessed_and_the_reason_is_said():
    """Eight days without a price and eight the account could not pay for, of which the record names five each: six are not told apart."""
    days = [d.isoformat() for d in cal.trading_days(date(2024, 1, 2), date(2024, 1, 31))][:18]
    r = run_("a", {days[0]: -40.0, days[1]: -40.0}, days, days, [why(ACCOUNT, days[2:10]), why(NO_PRICE, days[10:18])])
    v = S.page([r, run_("b", {d: 1.0 for d in days}, days=days)], calendar=CALENDAR)
    p = v["pairs"][0]
    assert v["days"]["state"]["a"] == "tt" + "lllll" + "uuu" + "xxxxx" + "uuu" and p["every"] is None
    assert p["no_every"] == "It is not recorded on which days A could not trade and on which its own limits kept it out, so the two are compared only on the days both traded."


def test_a_day_left_out_takes_the_trade_held_from_it_along():
    """B has no price on the first day, on which A enters a trade it holds to the fourth. A's result of those four days is left out with the
    first, so the second to the fourth are left out as well: B's -20 on each would stand against nothing. Six days are left: A made -6, B 20 - 80."""
    b = run_("b", {d: x for d, x in DAILY.items() if d != DAYS[0]}, DAYS, skipped=[why(NO_PRICE, [DAYS[0]])])
    e = pair(holding("a", WEEKLY, [why(POSITION, BUSY)]), b)
    assert (e["days"], e["left_out"]) == (6, 4) and e["total_difference"] == pytest.approx(-6.0 + 60.0)
    assert e["left_out_dates"] == DAYS[:4]
    # the same when the page is asked to leave the first day out: "what if it had not happened"
    e = pair(holding("a", WEEKLY, [why(POSITION, BUSY)]), run_("b", DAILY), without=[DAYS[0]])
    assert (e["days"], e["left_out"]) == (6, 3) and e["total_difference"] == pytest.approx(54.0)


def test_a_range_allows_for_trades_that_stay_open_for_days_or_is_not_given():
    """A's trades cover three more days each, so ten days are only a few separate stretches: no chance is given, and it is said."""
    e = pair(holding("a", WEEKLY, [why(POSITION, BUSY)]), run_("b", DAILY))
    assert e["interval_95"] is None and e["p_value"] is None
    assert e["words"] == "Over all 10 days both were tested on, A ended $9.40 a day ahead of B on average. That is too few days to tell the gap from luck."
    long = {**e, "days": 40, "luck": None}
    assert S._pair_words(long, "A", "B").endswith("on average. Trades stay open for up to 3 more days here, which leaves too few separate stretches to say how often chance alone gives this.")


def test_an_entry_time_that_an_early_close_took_away_is_a_day_it_could_not_trade():
    """3 July 2024 closed at 13:00: A enters at 14:00, so it had no such moment that day. B lost 5 on it, which is left out."""
    days = ["2024-07-01", "2024-07-02", "2024-07-03", "2024-07-05"]
    a = run_("a", {days[0]: 1.0, days[1]: 2.0, days[3]: 3.0}, days=days, skipped=[why(EARLY, [days[2]])])
    v = S.page([a, run_("b", {days[0]: 1.0, days[1]: 1.0, days[2]: -5.0, days[3]: 1.0}, days=days)])
    assert v["days"]["state"]["a"] == "ttxt" and v["pairs"][0]["every"]["left_out"] == 1 and v["pairs"][0]["every"]["total_difference"] == pytest.approx(3.0)


def future(rid: str, trades: list[tuple[str, str, float]], days: list[str], skipped: dict[str, list[str]] | None = None, symbol: str = "ES", **plan) -> dict:
    p = {"kind": "futures_backtest", "symbol": symbol, "bar_minutes": 1, "entry": {"type": "at_time", "at": "09:30"}, "direction": "long", "exits": {"flat_at": "16:00"}, "size": {"contracts": 1}, "costs": {}, **plan}
    rows = [{"id": k + 1, "trade_date": b, "entry_trade_date": a, "entry_time": f"{a}T14:30:00+00:00", "exit_time": f"{b}T20:30:00+00:00", "pnl": x, "commission": 0.0, "slippage": 0.0} for k, (a, b, x) in enumerate(trades)]
    return CP.as_compared({"result_id": rid, "kind": "backtest", "asset_class": "future", "status": "confirmed", "symbol": symbol, "question": rid, "headline": "", "plan": p, "figures": {}, "period": {"first": days[0], "last": days[-1]},
                           "entries": {"due": len(days), "traded": len(rows), "skipped": {k: len(v) for k, v in (skipped or {}).items()}}, "skipped_dates": skipped or {}, "equity": [{"trade_date": d, "equity": 1.0} for d in days], "_trades": rows, "_raw": {}})


def test_a_futures_rule_that_holds_for_days_is_compared_over_every_day_too():
    a = future("a", WEEKLY, DAYS, {"max_open_trades": BUSY}, exits={"max_minutes": 5700, "overnight": True})
    v = S.page([a, future("b", [(d, d, x) for d, x in DAILY.items()], DAYS)])
    e = v["pairs"][0]["every"]
    assert (e["days"], e["left_out"]) == (10, 0) and e["total_difference"] == pytest.approx(94.0) and v["days"]["state"]["a"] == "tllltllltl"
    assert v["items"][0]["held"]["reasons"] == [{"words": "still in an earlier trade", "count": 7}]


def test_a_futures_account_that_was_wiped_out_is_said_beside_the_totals():
    a = future("a", [(DAYS[0], DAYS[0], -300.0), (DAYS[1], DAYS[1], -150.0), (DAYS[2], DAYS[2], 500.0), (DAYS[3], DAYS[3], 20.0)], DAYS, account={"equity": 400.0})
    b = future("b", [(DAYS[0], DAYS[0], 10.0)], DAYS, exits={"flat_at": "15:00"}, account={"equity": 400.0})
    v = S.page([a, b])
    assert v["items"][0]["wiped"] == {"on": DAYS[1], "later": 2} and v["items"][1]["wiped"] is None
    assert v["conclusion"]["why"].startswith(f"The account of A was wiped out on the way ({S.day_words(DAYS[1])}); its total counts 2 later trades that could not have been placed.")
    both = S.page([a, future("b", [(DAYS[0], DAYS[0], -410.0)], DAYS, exits={"flat_at": "15:00"}, account={"equity": 400.0})])["conclusion"]["why"]
    assert both.startswith(f"The accounts of A and B were wiped out on the way ({S.day_words(DAYS[1])} and {S.day_words(DAYS[0])}); their totals count 2 later trades that could not have been placed.")
    # on fewer days it is said of those days: without the first loss the account never stood at zero, and without a later trade one less could not have been placed
    assert [S.page([a, b], without=[d])["items"][0]["wiped"] for d in DAYS[:3]] == [None, None, {"on": DAYS[1], "later": 1}]
    assert "wiped out" not in (S.page([a, b], without=[DAYS[0]])["conclusion"]["why"] or "")


def test_two_futures_markets_are_compared_over_the_dates_each_was_tested_on():
    """NQ has bars on nine of the ten dates: over those nine ES made 1 + 2 + ... + 10 less 4, and NQ 1 on each."""
    days = [d for d in DAYS if d != DAYS[3]]
    v = S.page([future("a", [(d, d, float(i + 1)) for i, d in enumerate(DAYS)], DAYS), future("b", [(d, d, 1.0) for d in days], days, symbol="NQ")])
    e = v["pairs"][0]["every"]
    assert e["days"] == 9 and e["total_difference"] == pytest.approx(51.0 - 9.0) and v["tested"]["sessions"] == 9


# ------------------------------------------------------------------------------------------------ a strategy without a trade
def empty(rid: str, skipped: list[dict] | None = None, asked: list[str] | None = None, **plan) -> dict:
    """A backtest every check passed and in which nothing qualified."""
    r = run_(rid, {}, asked or [], skipped=skipped, **plan)
    return {**r, "status": "empty", "check": {"agree": True, "checks": []}, "figures": {}}


def test_a_strategy_whose_days_were_all_left_out_is_not_said_to_have_made_the_same():
    """A traded only on the first two days, which are left out. B lost 5 on each of the ten, so 40 on the eight that are left."""
    a, b = run_("a", {DAYS[0]: 10.0, DAYS[1]: 10.0}), run_("b", {d: -5.0 for d in DAYS})
    v = S.page([a, b], without=DAYS[:2], calendar=CALENDAR)
    said = v["conclusion"]
    assert said["lead"] == "Only B, test b, traded on these days: it lost $40.00 on 8 trades."
    assert said["why"].startswith("A made no trade: all its trades were on the days left out.") and "same" not in " ".join(x or "" for x in said.values())
    assert v["pairs"] == [] and [(i["letter"], i["trades"], i["net"]) for i in v["items"]] == [("A", 0, None), ("B", 8, -40.0)]
    assert v["items"][0]["none"] == "all its trades were on the days left out" and v["items"][1]["none"] is None
    assert v["scopes"]["full"]["items"]["a"]["trades"] == 0 and v["tested"]["sessions"] == 8


def test_a_strategy_without_a_trade_is_named_and_never_ranked():
    a, b, c = run_("a", {DAYS[0]: 10.0}), run_("b", {d: -5.0 for d in DAYS}), run_("c", {d: -2.0 for d in DAYS})
    v = S.page([a, b, c], without=[DAYS[0]], calendar=CALENDAR)
    said = v["conclusion"]
    assert said["lead"].startswith("C") and "lost less: $18.00, against $45.00." in said["lead"]
    assert said["why"].startswith("A made no trade: all its trades were on the days left out.")
    assert [(p["a"], p["b"]) for p in v["pairs"]] == [("b", "c")] and v["scopes"]["common"]["sessions"] == 9       # the days both of the others traded
    four = S.page([a, b, c, run_("d", {d: -1.0 for d in DAYS})], without=[DAYS[0]], calendar=CALENDAR)["conclusion"]
    assert four["lead"].startswith("All three that traded lost money. D") and four["why"].startswith("A made no trade")


def test_futures_and_options_are_not_set_side_by_side_whether_they_traded_or_not():
    with pytest.raises(ValueError, match="cannot be set side by side"):
        S.page([run_("a", DAILY), run_("b", {DAYS[0]: 3.0}), future("c", [], DAYS)], calendar=CALENDAR)


def test_a_run_in_which_nothing_qualified_is_compared_and_says_why():
    none, skipped = empty("a"), empty("c", [why(NO_PRICE, DAYS[:3])], DAYS[:3])
    v = S.page([none, run_("b", {DAYS[0]: 5.0}), skipped, run_("d", {DAYS[1]: 7.0})], calendar=CALENDAR)
    assert [(i["letter"], i["trades"], i["none"]) for i in v["items"]] == [("A", 0, "no day met its conditions"), ("B", 1, None), ("C", 0, "none of its 3 entries could be made (no recorded trade near the time)"), ("D", 1, None)]
    assert v["conclusion"]["lead"].endswith("made more: $7.00, against $5.00.")
    assert "A made no trade: no day met its conditions. C made no trade: none of its 3 entries could be made (no recorded trade near the time)." in v["conclusion"]["why"]
    nobody = S.page([none, skipped], calendar=CALENDAR)
    assert nobody["conclusion"]["lead"] == "None of these made a trade." and nobody["pairs"] == [] and "no day met its conditions" in nobody["conclusion"]["why"]


@pytest.fixture
def kept(tmp_path, monkeypatch):
    """Results as the library reads them: save(record) under a throw-away folder."""
    from strata.plan import library as L
    held = {}
    monkeypatch.setattr(L, "record", lambda rid: held[rid])
    monkeypatch.setattr(L, "subtitles", dict)
    monkeypatch.setattr(L, "stale_of", lambda rid, rec: None)
    return lambda *recs: ([held.update({r["result_id"]: r}) for r in recs], [r["result_id"] for r in recs])[1]


def test_only_a_result_whose_check_failed_is_called_withheld(kept):
    from strata.plan import library as L
    one, two, none = "a" * 12, "b" * 12, "c" * 12
    ids = kept(run_(one, {DAYS[0]: 5.0}), run_(two, {DAYS[0]: 7.0}), empty(none))
    assert [i["trades"] for i in L.compare_view(ids)["items"]] == [1, 1, 0]
    bad = {**run_("d" * 12, {DAYS[0]: 5.0}), "status": "withheld"}
    with pytest.raises(L.LibraryError, match="withheld"):
        L.compare_view(kept(run_(one, {DAYS[0]: 5.0}), bad))
    broken = {**empty("e" * 12), "check": {"agree": False, "checks": []}}      # nothing qualified, and a check did not agree
    with pytest.raises(L.LibraryError, match="withheld"):
        L.compare_view(kept(run_(one, {DAYS[0]: 5.0}), broken))


# ------------------------------------------------------------------------------------------------ how many days, and of which stretch
def test_days_are_counted_inside_the_stretch_both_were_tested_on():
    """A was tested on the first six days and B on the last seven, so on three together. Both traded every day of their own."""
    a = run_("a", {d: 4.0 for d in DAYS[:6]}, days=DAYS[:6])
    b = run_("b", {d: 1.0 for d in DAYS[3:]}, days=DAYS[3:])
    v = S.page([a, b], calendar=CALENDAR)
    assert v["tested"] == {"start": DAYS[3], "end": DAYS[5], "sessions": 3, "same": False}
    said = v["conclusion"]["why"]
    assert "only" not in said and said.startswith("They were not tested on the same days: A on 6, B on 7, and both on 3.")
    assert v["pairs"][0]["every"]["days"] == 3 and v["pairs"][0]["every"]["total_difference"] == pytest.approx(9.0)
    # one that acts on few days of the shared stretch is counted there: A has six trades of its own and one of them inside it
    rare = run_("a", {d: 4.0 for d in DAYS[:4]}, days=DAYS[:9])
    many = run_("b", {d: 1.0 for d in DAYS[3:]}, days=DAYS[3:])
    assert "A traded on only 1 of the 6 days both were tested on." in S.page([rare, many], calendar=CALENDAR)["conclusion"]["why"]


def test_two_stretches_without_a_common_day_say_so():
    v = S.page([run_("a", {d: 4.0 for d in DAYS[:4]}, days=DAYS[:4]), run_("b", {d: 1.0 for d in DAYS[6:]}, days=DAYS[6:])], calendar=CALENDAR)
    assert v["tested"] == {"start": None, "end": None, "sessions": 0, "same": False}
    assert v["pairs"][0]["every"] is None and v["pairs"][0]["no_every"] == "There is no day on which both were tested, so they cannot be set against each other day by day."
    assert "not recorded" not in " ".join(v["notes"]) and v["conclusion"]["why"].startswith("There is no day on which both were tested, so their totals come from different days.")


def test_days_that_are_left_out_are_not_counted_as_tested():
    v = S.page([run_("a", {DAYS[0]: 5.0, DAYS[4]: 5.0}), run_("b", {d: 1.0 for d in DAYS})], without=[DAYS[1], DAYS[2]], calendar=CALENDAR)
    assert v["tested"]["sessions"] == 8 and v["conclusion"]["why"].startswith("A traded on only 2 of 8 days.")
    every = S.page([run_("a", {d: 2.0 for d in DAYS}), run_("b", {d: 1.0 for d in DAYS})], calendar=CALENDAR)["conclusion"]["why"]
    assert "only" not in every


def test_a_rule_that_was_in_its_own_position_is_not_said_to_have_missed_the_days():
    v = S.page([holding("a", WEEKLY, [why(POSITION, BUSY)]), run_("b", DAILY)], calendar=CALENDAR)
    assert v["conclusion"]["why"].startswith("A traded on 3 of 10 days; on 7 more its own limits kept it out (still in an earlier position).")
    assert v["notes"][0] == "On a day a rule chose not to trade, or its own limits kept it out, it made $0. Days on which one of the two could not trade, for want of a price or an open market, are left out."


def test_a_position_held_through_an_early_close_was_open_on_it():
    """A enters at 14:00 on 2 July and closes on 5 July; on 3 July the market closed at 13:00. It was in its trade that day: B's -5 counts. Five
    early closes are named and one more is counted, so the sixth is found in the calendar."""
    days = ["2024-07-01", "2024-07-02", "2024-07-03", "2024-07-05"]
    a = run_("a", {days[0]: 1.0, days[1]: 2.0}, asked=[days[0], days[1], days[3]], days=days, skipped=[why(EARLY, [days[2]]), why(POSITION, [days[3]])])
    for m in a["_raw"]["moments"]:
        m["minute"] = 840
    a["_trades"][1].update(entry_ts=ts(days[1], "14:00"), exit_ts=ts(days[3], "15:30"), exit_time=f"{days[3]}T15:30:00", exit_date=days[3])
    a["_trades"][0].update(entry_ts=ts(days[0], "14:00"))
    v = S.page([a, run_("b", {days[0]: 1.0, days[1]: 1.0, days[2]: -5.0, days[3]: 1.0}, days=days)])
    e = v["pairs"][0]["every"]
    assert v["days"]["state"]["a"] == "ttll" and (e["days"], e["left_out"]) == (4, 0) and e["total_difference"] == pytest.approx(3.0 + 2.0)
    two = [d.isoformat() for d in cal.trading_days(date(2024, 1, 2), date(2025, 12, 31))]
    six = ["2024-07-03", "2024-11-29", "2024-12-24", "2025-07-03", "2025-11-28", "2025-12-24"]
    late = run_("a", {d: 1.0 for d in two if d not in six}, days=two, skipped=[why(EARLY, six)])
    v = S.page([late, run_("b", {d: 0.5 for d in two}, days=two)])
    assert [d for d, s in zip(v["days"]["dates"], v["days"]["state"]["a"]) if s == "x"] == six and v["pairs"][0]["every"]["left_out"] == 6


# ------------------------------------------------------------------------------------------------ a name says the trade that was tested
def L(side: str, right: str, strike: dict | None = None, n: int = 1, id: str = "a", **expires) -> dict:
    return {"id": id, "side": side, "right": right, "strike": strike or {"type": "atm"}, "expiration": expires or {"days": 0}, "quantity": n}


def otm(x: float) -> dict:
    return {"type": "percent_otm", "percent": x}


def off(points: float, leg: str = "a") -> dict:
    return {"type": "from_leg", "leg": leg, "points": points}


def delta(x: float) -> dict:
    return {"type": "delta", "delta": x}


def cond(left, op: str, right) -> dict:
    return {"type": "compare", "left": left, "op": op, "right": right}


GREEN, RED = (cond({"type": "price", "at": {"clock": "09:35"}}, op, "open") for op in (">", "<"))
UP, DOWN = cond("open", ">", "prev_close"), cond("open", "<", "prev_close")
MON, TUE = ({"type": "weekday", "days": [d]} for d in ("mon", "tue"))


def bt(*legs: dict, **more) -> dict:
    return {"kind": "backtest", "symbol": "SPY", **({"legs": list(legs)} if legs else {}), "entry": {"at": ["10:00"]}, "exits": {"time": "15:30"}, **more}


def two(*positions: tuple, **more) -> dict:
    """Several positions: (what it holds, its own conditions), what it holds being legs or a number of shares."""
    made = []
    for k, (what, when) in enumerate(positions):
        legs = [x for x in what if isinstance(x, dict)]
        made.append({"label": f"Position {'ABC'[k]}", "legs": legs, "shares": sum(x for x in what if isinstance(x, int)), "when": when})
    return bt(positions=made, **more)


C, P, SC, SP = L("buy", "call"), L("buy", "put"), L("sell", "call"), L("sell", "put")
CONDOR = [L("sell", "call", delta(0.3), id="sc"), L("buy", "call", off(5, "sc"), id="lc"), L("sell", "put", delta(0.3), id="sp"), L("buy", "put", off(-5, "sp"), id="lp")]
FLY = [L("buy", "call", off(-5, "m"), id="lo"), L("sell", "call", n=2, id="m"), L("buy", "call", off(5, "m"), id="hi")]

NAMES = [
    # one option, and what is held with it
    (bt(C), "Same-day ATM call"), (bt(P), "Same-day ATM put"), (bt(SC), "Sold same-day ATM call"), (bt(L("sell", "put", otm(1))), "Sold same-day 1% OTM put"),
    (bt(L("sell", "call", otm(1)), shares=100), "Same-day 1% OTM covered call"),
    (bt(L("sell", "call", otm(1), 2), shares=100), "100 shares and 2 sold same-day 1% OTM calls"),
    (bt(L("sell", "call", otm(1)), shares=50), "50 shares and a sold same-day 1% OTM call"),
    (bt(L("sell", "call", otm(1)), shares=200), "200 shares and a sold same-day 1% OTM call"),
    (bt(L("buy", "put", otm(1)), shares=100), "Same-day 1% OTM protective put"),
    (bt(L("buy", "put", otm(1)), shares=300), "300 shares and a bought same-day 1% OTM put"),
    (bt(C, shares=100), "100 shares and a bought same-day ATM call"), (bt(SP, shares=100), "100 shares and a sold same-day ATM put"),
    (bt(SP, shares=-100), "100 shares short and a sold same-day ATM put"), (bt(C, shares=-100), "100 shares short and a bought same-day ATM call"),
    (bt(SC, shares=-100), "100 shares short and a sold same-day ATM call"), (bt(P, shares=-100), "100 shares short and a bought same-day ATM put"),
    (bt(L("buy", "put", otm(1)), L("sell", "call", otm(1), id="b"), shares=100), "Same-day 1% OTM collar"),
    (bt(L("buy", "put", otm(2)), L("sell", "call", otm(1), id="b"), shares=100), "Same-day collar, 2% OTM put and 1% OTM call"),
    (bt(L("sell", "put", otm(1)), L("sell", "call", otm(1), id="b"), shares=100), "100 shares and a sold same-day 1% OTM strangle"),
    (bt(C, L("buy", "put", id="b"), shares=100), "100 shares and a bought same-day ATM straddle"),
    (bt(L("buy", "call", n=2)), "2 same-day ATM calls"), (bt(L("sell", "put", delta(0.2), 3)), "Sold 3 same-day 20-delta puts"), (bt(L("sell", "put", delta(0.2), 3, days=7)), "Sold 3 \u00d7 7-day 20-delta puts"),
    # two options
    (bt(C, L("buy", "put", off(-5), id="b")), "Same-day strangle, ATM call and put $5 lower"), (bt(SP, L("sell", "call", off(5), id="b")), "Sold same-day strangle, ATM put and call $5 higher"),
    (bt(C, L("buy", "put", id="b")), "Same-day ATM straddle"), (bt(SC, L("sell", "put", id="b")), "Sold same-day ATM straddle"),
    (bt(L("buy", "call", n=2), L("buy", "put", id="b")), "Same-day ATM straddle of 2 calls and 1 put"),
    (bt(L("sell", "call", otm(1)), L("sell", "put", otm(2), id="b")), "Sold same-day strangle, 1% OTM call and 2% OTM put"),
    (bt(L("buy", "call", otm(1)), L("sell", "put", otm(1), id="b")), "Bought same-day 1% OTM call and sold 1% OTM put"),
    (bt(SC, L("buy", "put", id="b")), "Sold same-day ATM call and bought ATM put"),
    (bt(C, L("buy", "put", id="b", days=7)), "Same-day ATM call and 7-day ATM put"),
    (bt(SC, L("sell", "put", id="b", days=7)), "Sold same-day ATM call and sold 7-day ATM put"),
    (bt(C, L("buy", "call", otm(1), id="b")), "Same-day ATM call and 1% OTM call"),
    (bt(C, L("sell", "call", off(5), id="b")), "Bought same-day ATM call spread $5 wide"), (bt(SC, L("buy", "call", off(5), id="b")), "Sold same-day ATM call spread $5 wide"),
    (bt(C, L("sell", "call", off(5), 2, "b")), "Same-day ATM call ratio spread $5 wide, 1 bought to 2 sold"),
    (bt(SC, L("buy", "call", off(5), 2, "b")), "Same-day ATM call ratio spread $5 wide, 1 sold to 2 bought"),
    (bt(SC, L("buy", "call", off(0), id="b", days=7)), "ATM call calendar, sold same-day and bought 7-day"),
    (bt(C, L("sell", "call", off(0), id="b", days=7)), "ATM call calendar, bought same-day and sold 7-day"),
    (bt(SC, L("buy", "call", otm(1), id="b", days=7)), "Call diagonal, sold same-day ATM and bought 7-day 1% OTM"),
    # three and more
    (bt(*FLY), "Same-day ATM call butterfly $5 wide"), (bt(FLY[0], {**FLY[1], "quantity": 3}, FLY[2]), "Same-day ATM 1-3-1 call butterfly $5 wide"),
    (bt(FLY[0], FLY[1], L("buy", "call", off(10, "m"), id="hi")), "Same-day ATM broken-wing call butterfly"),
    (bt(C, L("sell", "call", off(5), id="b"), L("sell", "call", off(10), id="c")), "Bought same-day ATM call, sold call $5 higher and sold call $10 higher"),
    (bt(L("buy", "call", off(-5, "b")), L("sell", "call", id="b"), L("sell", "put", id="c")), "Same-day 3-leg position, 1 bought and 2 sold"),   # two strikes of their own: "$5 lower" than which?
    (bt(*CONDOR), "Same-day 30-delta iron condor $5 wide"),
    (bt(*CONDOR[:2], *({**l, "quantity": 2} for l in CONDOR[2:])), "Same-day 30-delta iron condor $5 wide of 1 call spread and 2 put spreads"),
    (bt(*CONDOR[:2], *({**l, "expiration": {"days": 7}} for l in CONDOR[2:])), "30-delta iron condor $5 wide, same-day calls and 7-day puts"),
    (bt(*CONDOR, L("sell", "call", otm(3), id="x")), "Same-day 5-leg position, 2 bought and 3 sold"),
    # when it ends: trading sessions are not calendar days
    (bt(L("buy", "call", days=5)), "5-day ATM call"), (bt(L("buy", "call", sessions=5)), "5-session ATM call"), (bt(L("sell", "call", sessions=1)), "Sold next-session ATM call"),
    # two positions: both opened at every entry, unless their conditions leave out each other
    (two(([C], []), ([P], [])), "Same-day ATM call and ATM put, two positions"), (two(([SC], []), ([P], [])), "Sold same-day ATM call and bought ATM put, two positions"),
    (two(([C], [GREEN]), ([P], [])), "Same-day ATM call after a green 5-minute candle and ATM put at every entry"),
    (two(([C], [UP]), ([P], [UP])), "Same-day ATM call and ATM put, both after a gap up"),
    (two(([C], [UP]), ([P], [DOWN])), "Same-day ATM call after a gap up or ATM put after a gap down"),
    (two(([C], [UP]), ([P], [MON])), "Same-day ATM call after a gap up and ATM put on Mondays"),
    (two(([C], [MON]), ([P], [TUE])), "Same-day ATM call on Mondays or ATM put on Tuesdays"),
    (two(([SC], [UP]), ([SP], [DOWN])), "Sold same-day ATM call after a gap up or sold ATM put after a gap down"),
    (two(([SC], [GREEN]), ([P], [RED])), "Sold calls after a green 5-minute candle or bought puts after a red 5-minute candle"),   # the full words are too long with "same-day ATM"
    (two(([C], [GREEN]), ([P], [RED])), "Same-day ATM call after a green 5-minute candle, put after a red one"),
    (two(([L("sell", "call", otm(1)), 100], []), ([P], [UP])), "Same-day 1% OTM covered call at every entry and ATM put after a gap up"),
    (two(([C, 100], [UP]), ([P], [DOWN])), "100 shares and a bought same-day ATM call after a gap up, or bought ATM put after a gap down"),
    (two(([C], [UP]), ([SP], [DOWN]), ([SC], [MON])), "3 positions (bought ATM call, sold ATM put, sold ATM call), each on its own condition"),
    (two(([C], [UP]), ([SP], [DOWN]), ([SC], [])), "3 positions (bought ATM call, sold ATM put, sold ATM call), 2 of them on a condition"),
    (two(([C], [UP]), ([SP], [UP]), ([SC], [UP])), "3 positions (bought ATM call, sold ATM put, sold ATM call), all after a gap up"),
    (two(([C], []), ([SP], []), ([SC], [])), "3 positions (bought ATM call, sold ATM put, sold ATM call)"),
]


def named(p: dict) -> str:
    return W.title(RS.plan_json(PLAN.validate_python(p)))


@pytest.mark.parametrize("plan, name", NAMES, ids=[n for _, n in NAMES])
def test_a_name_says_the_trade_that_was_tested(plan, name):
    assert named(plan) == f"SPY: {name}, 10:00 to 15:30"


def test_no_two_of_these_trades_share_a_name_and_none_leaves_out_what_was_sold_or_held():
    names = [named(p) for p, _ in NAMES]
    assert len(NAMES) >= 40 and len(set(names)) == len(names)
    whole = ("covered call", "protective put", "collar")                         # words that say the shares themselves
    known = (*whole, "spread", "condor", "butterfly", "calendar", "diagonal")   # words for a trade with a sold part of its own
    for (p, _), name in zip(NAMES, names):
        for x in p.get("positions") or [p]:
            if n := abs(x.get("shares") or 0):
                assert f"{n} shares" in name or any(w in name for w in whole), name
                assert "short" in name.lower() if x["shares"] < 0 else "short" not in name.lower(), name
            if any(l["side"] == "sell" for l in x.get("legs") or []):
                assert "sold" in name.lower() or any(w in name for w in known), name
            elif x.get("legs"):
                assert "sold" not in name.lower() or "bought" in name.lower() or len(p.get("positions") or []) > 1, name


def test_one_trade_written_in_two_ways_has_one_name():
    first, second = L("sell", "call", off(5), id="b"), L("sell", "call", off(10), id="c")
    assert named(bt(C, first, second)) == named(bt(C, first, {**second, "strike": off(5, "b")}))


def test_a_name_changes_when_a_condition_a_position_or_the_shares_are_taken_away():
    for p, _ in NAMES:
        name = named(p)
        for k, x in enumerate(p.get("positions") or []):
            left = [y for j, y in enumerate(copy.deepcopy(p["positions"])) if j != k]
            fewer = {**p, "positions": left} if len(left) > 1 else bt(*left[0]["legs"], shares=left[0]["shares"], entry={"at": ["10:00"], "where": left[0]["when"]})   # one position alone is written at the top of a plan
            assert named(fewer) != name, name
            if x["when"]:
                loose = copy.deepcopy(p)
                loose["positions"][k]["when"] = []
                assert named(loose) != name, name
        if p.get("shares") and p.get("legs"):
            assert named({**p, "shares": 0}) != name and named({**p, "shares": -p["shares"]}) != name, name
        for l in range(len(p.get("legs") or [])):
            other = copy.deepcopy(p)
            other["legs"][l]["side"] = "sell" if other["legs"][l]["side"] == "buy" else "buy"
            assert named(other) != name, name
        only = named({**p, "entry": {"at": ["10:00"], "where": [MON]}})
        assert only != name and "Mondays" in only, only


def test_a_label_never_leads_a_name_when_the_plan_can_be_read():
    """Both positions carry the label of a plan they no longer are. The words are too long for the whole, and still come from the plan."""
    p = two(([L("buy", "call", otm(0.4))], [GREEN, UP, cond({"type": "price", "at": {"clock": "09:50"}}, ">", "prev_close")]), ([L("sell", "put", otm(0.4))], [RED, DOWN]), exits={"time": "15:30", "profit_target": {"percent": 50}, "stop_loss": {"percent": 50}})
    p["positions"][0]["label"], p["positions"][1]["label"] = "Put after a weak open", "Call after a strong open"
    name = named(p)
    assert "weak open" not in name and "strong open" not in name and "sold" in name and "bought" in name, name


# ------------------------------------------------------------------------------------------------ saved 11, 16 and the short names of a comparison
FOLLOW, AGAINST = two(([C], [GREEN]), ([P], [RED])), two(([P], [GREEN]), ([C], [RED]))
FIVE = next(x for x in ST.STARTERS if x["id"] == "five-ways")                    # the app's own five plans and the labels it gives them
FIVE_PLANS = dict(zip(FIVE["labels"], FIVE["build"]({**{f["key"]: f["default"] for f in FIVE["fields"]}, "symbol": "SPY"})))


def called(*plans: tuple, symbol: str = "SPY") -> list[str]:
    """The names in a comparison of these plans, each given with the label it was run under."""
    recs = [{"result_id": f"{k:012x}", "kind": "backtest", "symbol": p.get("symbol"), "plan": RS.plan_json(PLAN.validate_python(p)), "question": "", "origin": {"batch": {"label": label}} if label else {}}
            for k, (p, label) in enumerate(plans)]
    return list(S.names(recs).values())


@pytest.mark.parametrize("plan, label", [*((p, l) for l, p in FIVE_PLANS.items()), (FOLLOW, "Follow the candle"), (AGAINST, "Opposite of the candle"), (bt(SC), "Sell calls"), (bt(C), "Every day a call")])
def test_a_label_that_the_plan_bears_out_is_the_name(plan, label):
    assert called((plan, label), (bt(L("buy", "put", delta(0.1))), None))[0] == label


@pytest.mark.parametrize("plan, label", [
    (bt(C), "Call at 11:00, out at noon"), (bt(P), "Call"), (bt(C), "Always puts"), (bt(SP), "Buy puts"), (bt(C), "Short calls"), (bt(P), "Call at ten"), (bt(C), "Call until noon"), (bt(C), "Half the money"),
    (bt(C, entry={"at": ["10:00"], "where": [UP]}), "Always calls"), (bt(C), "Only big candles"), (FOLLOW, "Only big candles"), (AGAINST, "Follow the candle"), (FOLLOW, "Opposite of the candle"), (bt(C), "Follow the candle"),
    (two(([C], [UP]), ([P], [DOWN])), "Follow the candle"), (FOLLOW, "Calls after a red candle, puts after a green candle"), (bt(C, entry={"at": ["10:00"], "where": [MON]}), "Calls on Tuesdays"),
    (bt(C, entry={"at": ["10:00"], "where": [RED]}), "Call after a green candle"), (bt(C), "Iron condor"), (bt(L("sell", "call", otm(1)), shares=100), "Sell calls"), (bt(C), "Weekly calls"), (bt(C), "Calls with a stop"), (bt(C), "QQQ calls"),
])
def test_a_label_that_says_something_else_or_something_nobody_checked_is_not(plan, label):
    other = (bt(L("buy", "put", delta(0.1)), exits={"time": "14:00"}), None)
    assert called((plan, label), other) == called((plan, None), other), "the plan's own words instead"


def test_one_label_on_two_rules_tells_neither_apart():
    later = bt(C, entry={"at": ["11:00"]})
    assert called((bt(C), "Always calls"), (later, "Always calls")) == ["10:00 to 15:30", "11:00 to 15:30"]
    assert called((bt(C), "Always calls"), (bt(P), "Always puts")) == ["Always calls", "Always puts"]


def test_the_words_a_comparison_leaves_out_never_turn_a_trade_into_another():
    assert called((bt(C), None), (bt(P), None)) == ["Call", "Put"]                                # what both share says nothing here
    assert called((bt(SC), None), (bt(SP), None)) == ["Sold call", "Sold put"]
    assert called((bt(C, shares=100), None), (bt(SP, shares=100), None)) == ["100 shares and a bought same-day ATM call", "100 shares and a sold same-day ATM put"]
    assert called((bt(SC), None), (bt(SC, entry={"at": ["11:00"]}), None)) == ["Sold call, 10:00 to 15:30", "Sold call, 11:00 to 15:30"]
    assert called((bt(C), None), (bt(C, entry={"at": ["11:00"]}), None)) == ["10:00 to 15:30", "11:00 to 15:30"]
    up = {"at": ["10:00"], "where": [UP]}
    assert called((bt(C, entry=up), None), (bt(P, entry=up), None)) == ["Call, after a gap up", "Put, after a gap up"]
    assert called((two(([SC], [UP]), ([SP], [DOWN])), None), (two(([SC], [UP]), ([SP], [])), None)) == [
        "Sold same-day ATM call after a gap up or sold ATM put after a gap down", "Sold same-day ATM call after a gap up and sold ATM put at every entry"]


def test_a_futures_name_keeps_its_symbol_and_never_says_every_day_of_a_plan_with_days():
    a, b = future("a", [(DAYS[0], DAYS[0], 60.0)], DAYS, symbol="NQ"), future("b", [(DAYS[1], DAYS[1], 40.0)], DAYS)
    v = S.page([a, b], calendar=CALENDAR)
    assert [i["name"] for i in v["items"]] == ["NQ buy at 09:30", "ES buy at 09:30"]
    assert v["conclusion"]["lead"].startswith("A, NQ buy at 09:30, made more")
    monday, daily = S.names([future("a", [], DAYS, symbol="NQ", weekdays=["mon"]), future("b", [], DAYS, symbol="NQ")]).values()
    assert "Mondays" in monday and "every day" not in monday and daily.endswith("every day"), (monday, daily)


# ------------------------------------------------------------------------------------------------ pages 1, suspected saved 10: the days of a futures plan
def ft(entry: dict, days: list[str], **more) -> str:
    return W.title({"kind": "futures_backtest", "symbol": "NQ", "bar_minutes": 1, "entry": entry, "direction": "long", "exits": {"flat_at": {"clock": "16:00"}}, "weekdays": days, "costs": {}, **more})


@pytest.mark.parametrize("clock, zone, days, said", [
    ("18:30", "America/New_York", ["mon"], "on Sunday evenings (Monday's trading day)"),
    ("23:59", "America/New_York", ["mon", "tue"], "on Sunday and Monday evenings (Monday's and Tuesday's trading days)"),
    ("18:00", "America/New_York", ["fri"], "on Thursday evenings (Friday's trading day)"),
    ("15:30", "America/Los_Angeles", ["wed"], "on Tuesday evenings (Wednesday's trading day)"),   # 18:30 in New York
    ("09:00", "Asia/Tokyo", ["mon"], "on Sunday evenings in New York (Monday's trading day)"),                 # 19:00 in winter, 20:00 in summer
    ("05:00", "Asia/Tokyo", ["mon"], "on Monday's trading day"),                                   # 15:00 on Monday in New York, and Tuesday in Tokyo
    ("08:00", "Asia/Tokyo", ["mon"], "on Sunday evenings in New York (Monday's trading day)"),                 # 18:00 in winter, 19:00 in summer
    ("17:59", "America/New_York", ["mon"], "on Mondays"), ("00:00", "America/New_York", ["mon"], "on Mondays"), ("09:30", "America/New_York", ["mon", "wed"], "on Mondays and Wednesdays"),
    ("08:00", "Europe/London", ["mon"], "on Mondays"),                                             # 03:00 in New York
])
def test_an_evening_entry_is_named_by_the_evening_it_is_on(clock, zone, days, said):
    """A trade date begins at 18:00 New York the evening before: "Monday" at 18:30 is a Sunday evening."""
    name = ft({"type": "at_time", "at": {"clock": clock, "zone": zone}}, days)
    assert f", {said}" in name and len(name) <= W.MAX, name
    assert ("evenings" in name) == ("evenings" in said)


def test_a_stretch_that_begins_in_the_evening_says_where_its_day_begins():
    asia = {"type": "every", "minutes": 30, "window": {"session": "asia"}}
    assert ft(asia, ["mon"]) == "NQ: Buy every 30 min in Asia, flat by 16:00, on Monday's trading day (from 18:00 the evening before)"
    assert "on Monday's and Tuesday's trading days (from 18:00 the evening before)" in ft(asia, ["mon", "tue"])
    assert ft({**asia, "window": {"session": "london"}}, ["mon"]).endswith("on Mondays")
    of_asia = {"type": "on_break", "of": {"session": "asia"}, "side": "high", "watch": {"session": "london"}}   # the trade is in London, whatever the range is taken from
    assert ft(of_asia, ["mon"], direction="follow").endswith("on Mondays")
    study = lambda measure: W.title({"kind": "futures_study", "symbol": "NQ", "bar_minutes": 1, "weekdays": ["mon"], "measure": measure})  # noqa: E731
    assert study({"type": "excursion", "entries": {"type": "at_time", "at": {"clock": "18:30"}}}).endswith("on Sunday evenings (Monday's trading day)")
    assert study({"type": "time_profile", "bucket_minutes": 60, "window": {"session": "eth"}}).endswith("on Monday's trading day (from 18:00 the evening before)")
    assert study({"type": "opening_range", "minutes": 30, "start": {"clock": "09:30"}}).endswith("on Mondays")


def test_a_time_profile_of_a_part_of_the_day_says_which():
    study = lambda **w: W.title({"kind": "futures_study", "symbol": "NQ", "bar_minutes": 1, "measure": {"type": "time_profile", "bucket_minutes": 60, "window": {"session": "eth", **w}}})  # noqa: E731
    assert study() == "NQ: Movement by time of day"
    assert study(start={"clock": "09:30"}) == "NQ: Movement by time of day from 09:30"
    assert study(end={"clock": "12:00"}) == "NQ: Movement by time of day until 12:00"
    assert study(start={"clock": "09:30"}, end={"clock": "12:00"}) == "NQ: Movement by time of day from 09:30 to 12:00"


def test_the_headline_of_two_writes_both_amounts_alike_and_says_a_loss_once():
    def lead(a: float, b: float) -> str:
        items = [{"id": x, "letter": x, "name": "a name too long to be repeated in a headline", "net": net, "trades": 9, "sessions": 9, "inside": 9, "costs": 6.0}
                 for x, net in (("A", a), ("B", b))]
        both = {"sessions": 9, "items": {"A": {"net": a}, "B": {"net": b}}}
        return S.conclusion(items, [], both, 9)["lead"]
    assert lead(-13974.92, 959.24) == "B made $959 after costs; A lost $13,975."
    assert lead(-13974.92, -14255.10) == "A lost less: $13,975 after costs, against $14,255."
    assert lead(-13974.92, -13975.10) == "A lost less: $13,974.92 after costs, against $13,975.10."   # in whole dollars they would read the same
    assert lead(195, 510) == "B made more: $510.00 after costs, against $195.00."
    assert lead(-45, -45) == "Both lost the same: $45.00 after costs."
    assert lead(0, -45) == "A came out at exactly nothing after costs; B lost $45.00."
    assert lead(45, 0) == "A made $45.00 after costs; B came out at exactly nothing."
