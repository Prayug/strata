"""The static checks of a plan (`strata.plan.validate.check`): for every rule a plan that breaks it (the place and a key
phrase of the message, and exactly one message) and the nearest plan that does not."""
from __future__ import annotations

import copy
import json
import re

import pytest
from pydantic import TypeAdapter

from strata.plan import schema as S
from strata.plan import validate as V
from strata.plan.guide import STUDY_EXAMPLES

PLAN = TypeAdapter(S.Plan)


def problems(d: dict) -> list[V.Problem]:
    return V.check(PLAN.validate_python(d))


def leg(i, side="buy", right="call", strike=None, exp=0, q=1):
    return {"id": i, "side": side, "right": right, "quantity": q, "strike": strike or {"type": "atm"},
            "expiration": exp if isinstance(exp, dict) else {"days": exp}}


def bt(legs=None, at=("10:00",), exits=None, where=(), **kw):
    d = {"kind": "backtest", "symbol": "SPY", "legs": legs if legs is not None else [leg("c")],
         "entry": {"at": list(at), "where": list(where)}, "exits": exits or {"time": "15:55"}}
    for k, v in kw.items():
        if k in ("max_open", "trigger"):
            d["entry"][k] = v
        else:
            d[k] = v
    if "trigger" in kw:
        d["entry"].pop("at")
    return d


def study(**kw):
    d = {"kind": "study", "symbol": "SPY", "measure": {"type": "count"}}
    d.update(kw)
    return d


def cmp(left, op, right):
    return {"type": "compare", "left": left, "op": op, "right": right}


DOWN_PREV = cmp("prev_day_change_percent", "<", 0)
NEXT = {"time": "close", "sessions_later": 1}  # a close entry held to the next close


def close_bt(where=(), legs=None, **kw):
    """Entered at the close and closed at the next close, on a leg the intraday trades cover."""
    return bt(legs=legs or [leg("c", exp=1)], at=("close",), exits=NEXT, where=where, max_open=1, **kw)


# ----------------------------------------------------------------------------- plans that must pass
CONDOR = bt(legs=[leg("sp", "sell", "put", {"type": "delta", "delta": 0.2}), leg("lp", "buy", "put", {"type": "from_leg", "leg": "sp", "points": -5}),
                  leg("sc", "sell", "call", {"type": "delta", "delta": 0.2}), leg("lc", "buy", "call", {"type": "from_leg", "leg": "sc", "points": 5})],
            exits={"time": "15:55", "profit_target": {"percent": 50}, "stop_loss": {"multiple": 2}})
FLY = bt(legs=[leg("lo", strike={"type": "atm", "points": -5}), leg("body", "sell", q=2), leg("hi", strike={"type": "from_leg", "leg": "body", "points": 5})])
PCS = [leg("sp", "sell", "put", {"type": "delta", "delta": 30}, 30), leg("lp", "buy", "put", {"type": "from_leg", "leg": "sp", "points": -5}, 30)]
ALTS = {"kind": "backtest", "symbol": "SPY",
        "positions": [{"label": "call", "legs": [leg("c")], "when": [cmp("gap_percent", "<", 0)]},
                      {"label": "put", "legs": [leg("p", right="put")], "when": [cmp("gap_percent", ">=", 0)]}],
        "entry": {"at": ["10:00"], "max_open": 1}, "exits": {"time": "15:55"}}
TRIGGER = bt(trigger={"event": {"type": "reaches", "level": "prev_high", "side": "above"}, "from": "open", "to": "15:00"})
AT_ENTRY = bt(where=[cmp({"type": "price", "at": "entry"}, "<", {"type": "vwap", "at": "entry"})])

PASSING = {
    "same-day long call 10:00 to 15:55": bt(),
    "same-day iron condor, 50% target, stop at 2x": CONDOR,
    "call butterfly": FLY,
    "30-day put credit spread at the close after a down day": bt(legs=PCS, at=("close",), where=[DOWN_PREV], max_open=5,
                                                                exits={"hold_to_expiration": True, "profit_target": 50}),
    "the same, on the session's own close": bt(legs=PCS, at=("close",), where=[cmp("day_change_percent", "<", 0)], max_open=5, exits={"hold_to_expiration": True}),
    "two alternative positions with opposite when": ALTS,
    "trigger on the previous day's high": TRIGGER,
    "price at entry below the VWAP at entry": AT_ENTRY,
}


@pytest.mark.parametrize("name", list(PASSING))
def test_backtests_that_pass(name):
    assert problems(PASSING[name]) == []


@pytest.mark.parametrize("i", range(len(STUDY_EXAMPLES)))
def test_guide_examples_pass(i):
    from tests.test_v11_guide import _fill  # "the last 5 years" and "the sessions of an earlier result" are written out by the tools before the schema sees them
    assert problems(_fill(STUDY_EXAMPLES[i][1])) == []


# ----------------------------------------------------------------------------- refused: (plan, path, phrase)
def _with(d, f):
    d = copy.deepcopy(d)
    f(d)
    return d


REFUSED = {
    # look-ahead
    "own close at 10:00": (bt(where=[cmp("close", ">", "prev_close")]), "entry.where[0].left", "the session's close is not known yet at the entry at 10:00"),
    "day change at 10:00": (bt(where=[cmp("day_change_percent", ">", 0)]), "entry.where[0].left.to", "price at the entry"),
    "own high at 10:00": (bt(where=[cmp("high", ">", "prev_high")]), "entry.where[0].left", "the session's high"),
    "own volume at 10:00": (bt(where=[cmp("volume", ">", "prev_volume")]), "entry.where[0].left", "volume_between"),
    "price later than the entry": (bt(where=[cmp({"type": "price", "at": "10:30"}, ">", "open")]), "entry.where[0].left", "the price at 10:30"),
    "a London time that is 11:00 New York for part of the year": (bt(where=[cmp({"type": "price", "at": {"clock": "15:00", "zone": "Europe/London"}}, ">", "open")]),
                                                                   "entry.where[0].left", "15:00 Europe/London time"),
    "vwap later than the entry": (bt(where=[cmp("open", "<", {"type": "vwap", "at": "11:00"})]), "entry.where[0].right", "the VWAP at 11:00"),
    "window ends after the entry": (bt(where=[cmp({"type": "highest", "from": "open", "to": "10:30"}, ">", "prev_high")]), "entry.where[0].left", "end the window"),
    "touches to the close": (bt(where=[{"type": "touches", "level": "prev_high", "side": "above"}]), "entry.where[0]", "whether the price touches"),
    "a later session": (bt(where=[cmp({"type": "close", "day": 1}, ">", "prev_close")]), "entry.where[0].left", "looks 1 session ahead"),
    "on_day +1": (bt(where=[{"type": "on_day", "day": 1, "condition": cmp("close", ">", "open")}]), "entry.where[0]", "looks 1 session ahead"),
    "vix close of the day": (bt(where=[cmp({"type": "vix", "day": 0}, ">", 20)]), "entry.where[0].left", "the VIX close of the entry session"),
    "vix close of the day at the close": (close_bt(where=[cmp({"type": "vix", "day": 0}, ">", 20)]), "entry.where[0].left", "VIX close"),
    "this month's close": (bt(where=[cmp({"type": "period_close", "unit": "month", "offset": 0}, ">", "open")]), "entry.where[0].left", "offset\": -1"),
    "streak including today": (bt(where=[cmp({"type": "streak", "of": cmp("close", ">", "prev_close"), "ending_day": 0}, ">=", 2)]),
                               "entry.where[0].left.of.left", "the session's close"),
    "rolling including today": (bt(where=[cmp("open", ">", {"type": "rolling", "stat": "mean", "value": "close", "sessions": 20, "ending_day": 0})]),
                                "entry.where[0].right.value", "the session's close"),
    "a position's when": (_with(ALTS, lambda d: d["positions"][0]["when"].append(cmp("close", ">", "open"))), "positions[0].when[1].left", "the session's close"),
    "trigger level not known at its start": (bt(trigger={"event": {"type": "reaches", "level": "high", "side": "above"}, "from": "open", "to": "15:00"}),
                                             "entry.trigger.event.level", "the trigger's level must be known"),
    "condition after a trigger's start": (_with(TRIGGER, lambda d: d["entry"]["where"].append(cmp({"type": "price", "at": "10:30"}, ">", "open"))),
                                          "entry.where[0].left", "the start of the trigger window"),
    "two entry times, one message": (bt(at=("10:00", "11:00"), max_open=1, where=[cmp("close", ">", "open")]), "entry.where[0].left", "10:00 and 11:00"),
    # the anchor "entry"
    "entry anchor in a study": (study(where=[cmp({"type": "price", "at": "entry"}, ">", "open")]), "where[0].left.at", "a study has no entry"),
    "entry anchor with a trigger": (_with(TRIGGER, lambda d: d["entry"]["where"].append(cmp({"type": "price", "at": "entry"}, ">", "open"))),
                                    "entry.where[0].left.at", "cannot be used with a trigger"),
    "entry anchor in the trigger": (bt(trigger={"event": {"type": "reaches", "level": "prev_high", "side": "above"}, "from": "open", "to": "entry"}),
                                    "entry.trigger.to", "only in the entry conditions"),
    "entry-15 before the open": (bt(at=("09:35",), where=[cmp({"type": "price", "at": "entry-15"}, ">", "open")]), "entry.where[0].left.at", "outside the session"),
    "an empty window at an entry at the open": (bt(at=("open",), prices="modeled", where=[{"type": "touches", "level": "prev_high", "side": "above", "from": "open", "to": "entry"}]),
                                                "entry.where[0]", "ends at or before the moment it starts"),
    # recorded option prices are trades of the five minutes before the moment: at 09:30 there is none, on any session
    "an entry at the open on recorded option trades": (bt(at=("open",)), "entry.at[0]", 'write "open+1"'),
    "an entry at 09:30 said in another zone": (bt(at=({"clock": "08:30", "zone": "America/Chicago"},)), "entry.at[0]", "09:31"),
    "an exit at the next open on recorded option trades": (bt(legs=[leg("c", exp=1)], exits={"time": "open", "sessions_later": 1}, max_open=1), "exits.time", 'write "open+1"'),
    "a rolling window moved onto the entry session": (bt(where=[cmp("open", ">", {"type": "rolling", "stat": "max", "value": {"type": "close", "day": 1}, "sessions": 5})]),
                                                      "entry.where[0].right.value", "the session's close"),
    # times
    "the same entry time twice": (bt(at=("10:00", "10:00")), "entry.at[1]", "written twice"),
    "exit before the entry": (bt(at=("10:30",), exits={"time": "10:00"}), "exits.time", "not after the entry at 10:30"),
    "exit at the close with an entry at the close": (bt(legs=[leg("c", exp=1)], at=("close",), exits={"time": "close"}), "exits.time", "sessions_later"),
    "exit before the trigger window ends": (_with(TRIGGER, lambda d: d["exits"].update(time="14:00")), "exits.time", "before the trigger window ends"),
    "after_minutes past the close": (bt(exits={"after_minutes": 400}), "exits.after_minutes", "sessions_later"),
    # positions open together
    "two entry times": (bt(at=("10:00", "11:00")), "entry.max_open", "skipped"),
    "held to a later session": (bt(legs=[leg("c", exp=5)], exits={"time": "15:55", "sessions_later": 1}), "entry.max_open", "held for 1 session"),
    "held to a later expiration": (bt(legs=[leg("c", exp=3)], exits={"hold_to_expiration": True}), "entry.max_open", "expiration"),
    "alternative positions": (_with(ALTS, lambda d: d["entry"].pop("max_open")), "entry.max_open", "alternative positions"),
    # legs
    "the same leg twice": (bt(legs=[leg("a"), leg("b")]), "legs[1]", "`quantity` 2"),
    "two legs that cancel": (bt(legs=[leg("a"), leg("b", "sell")]), "legs[1]", "cancel"),
    "a from_leg 0 away on the other side": (bt(legs=[leg("a"), leg("b", "sell", strike={"type": "from_leg", "leg": "a", "points": 0})]), "legs[1]", "0 away"),
    "expired at a close entry": (bt(at=("close",), exits={"hold_to_expiration": True}), "legs[0].expiration", "already expired"),
    "expires before the exit session": (bt(legs=[leg("c", exp={"sessions": 1})], exits={"time": "15:55", "sessions_later": 3}, max_open=1),
                                        "legs[0].expiration", "before the position is closed 3 sessions later"),
    # targets and stops
    "bought: stop of 100 percent": (bt(exits={"time": "15:55", "stop_loss": {"percent": 100}}), "exits.stop_loss.percent", "never reached"),
    "bought: stop multiple above 1": (bt(exits={"time": "15:55", "stop_loss": {"multiple": 2}}), "exits.stop_loss.multiple", "would be a gain"),
    "bought: target multiple below 1": (bt(exits={"time": "15:55", "profit_target": {"multiple": 0.5}}), "exits.profit_target.multiple", "would be a loss"),
    "sold: target above 100 percent": (bt(legs=[leg("p", "sell", "put")], exits={"time": "15:55", "profit_target": 150}), "exits.profit_target.percent", "at most the credit"),
    "sold: target multiple above 1": (bt(legs=[leg("p", "sell", "put")], exits={"time": "15:55", "profit_target": {"multiple": 2}}), "exits.profit_target.multiple", "below the credit"),
    "sold: stop multiple below 1": (bt(legs=[leg("p", "sell", "put")], exits={"time": "15:55", "stop_loss": {"multiple": 0.5}}), "exits.stop_loss.multiple", "above the credit"),
    # size
    "max-loss size on a naked call": (bt(legs=[leg("c", "sell")], size={"type": "risk_dollars", "value": 1000}), "size", "no limit"),
    "max-loss size on a calendar": (bt(legs=[leg("n", "sell", exp=0), leg("f", exp=3)], size={"type": "risk_dollars", "value": 1000}), "size", "different dates"),
    "stop-loss size without a stop": (bt(size={"type": "risk_dollars", "value": 1000, "basis": "stop_loss"}), "size.basis", "no stop"),
    "premium size on a sold position": (bt(legs=[leg("p", "sell", "put")], size={"type": "premium_dollars", "value": 1000}), "size.type", "costs nothing"),
    # prices
    "end-of-day quotes with a 10:00 entry": (bt(legs=[leg("c", exp=30)]), "entry.at[0]", "leg 'c'"),
    "end-of-day asked with a 10:00 entry": (bt(prices="end_of_day"), "entry.at[0]", "asks for the end-of-day"),
    "intraday with a leg 10 days out": (bt(legs=[leg("c", exp=10)], prices="intraday"), "legs[0].expiration", "up to 7 days out"),
    "intraday with a leg two weeks ahead": (bt(legs=[leg("c", exp={"weekday": "fri", "weeks_ahead": 2})], prices="intraday"), "legs[0].expiration", "up to 7 days out"),
    # conditions that do not look at the data
    "entry condition on fixed numbers": (bt(where=[cmp(1, "<", 2)]), "entry.where[0]", "fixed numbers"),
    "entry dates all on a weekend": (bt(where=[{"type": "dates", "dates": ["2024-06-01", "2024-06-02"]}]), "entry.where[0]", "Saturday or a Sunday"),
    # studies
    "period_close is a price": (study(where=[cmp({"type": "period_close", "unit": "month"}, ">", "day_change_percent")]), "where[0]", "is a price"),
    "rows with a split, in more_measures": (study(more_measures=[{"type": "rows"}], split_by={"type": "year"}), "split_by", "cannot be split"),
    "a time distribution of a price, in more_measures": (study(more_measures=[{"type": "time_distribution", "value": "close"}]), "more_measures[0]", "must be a time of day"),
    "rows ordered by a missing column": (study(measure={"type": "rows", "order": "first_column_desc"}), "measure.order", "no column"),
    "study dates all on a weekend": (study(where=[{"type": "dates", "dates": ["2024-06-01"]}]), "where[0]", "Saturday or a Sunday"),
    "study dates outside the period": (study(period={"start": "2024-01-01"}, where=[{"type": "dates", "dates": ["2023-06-05"]}]), "where[0]", "none of these dates"),
    "both sides the same": (study(where=[cmp("close", ">", "close")]), "where[0]", "the same value"),
    "a change from a value to itself": (study(measure={"type": "statistics", "value": {"type": "change", "from": "open", "to": "open"}}), "measure.value", "always 0"),
    "a level 100% below": (study(where=[cmp("low", "<", {"type": "level", "base": "open", "percent": -100})]), "where[0].right", "at or below zero"),
    "divide by 0": (study(measure={"type": "statistics", "value": {"type": "math", "op": "divide", "of": ["close", 0]}}), "measure.value", "divides by 0"),
    "a race of one event against itself": (study(measure={"type": "race", "a": {"type": "reaches", "level": "prev_high", "side": "above"},
                                                          "b": {"type": "reaches", "level": "prev_high", "side": "above"}}), "measure", "the same event"),
    "statistics of a constant": (study(measure={"type": "statistics", "value": 5}), "measure", "fixed number"),
    "weekday 6": (study(where=[cmp({"type": "calendar", "field": "weekday"}, "==", 6)]), "where[0]", "never holds"),
    "the outcome is a condition": (study(where=[cmp("close", ">", "open")], measure={"type": "frequency", "outcome": cmp("close", ">", "open")}), "measure.outcome", "100%"),
    "the same measure twice": (study(more_measures=[{"type": "count"}]), "more_measures[0]", "written twice"),
    "the same group twice": (study(groups=[{"label": "a", "where": [{"type": "weekday", "days": ["mon"]}]}, {"label": "b", "where": [{"type": "weekday", "days": ["mon"]}]}]),
                             "groups[1]", "same conditions"),
    "a streak of a constant": (study(where=[cmp({"type": "streak", "of": cmp(1, "<", 2)}, ">", 2)]), "where[0].left.of", "fixed numbers"),
    "a frequency of a constant": (study(measure={"type": "frequency", "outcome": cmp(1, "<", 2)}), "measure.outcome", "fixed numbers"),
}


@pytest.mark.parametrize("name", list(REFUSED))
def test_refused(name):
    plan, path, phrase = REFUSED[name]
    ps = problems(plan)
    assert len(ps) == 1, [str(p) for p in ps]
    assert ps[0].path == path, str(ps[0])
    assert phrase in ps[0].message, str(ps[0])


# ----------------------------------------------------------------------------- the nearest plans that pass
NEAREST = {
    "previous close at 10:00": bt(where=[cmp("prev_close", ">", {"type": "close", "day": -2})]),
    "own close at the close": close_bt(where=[cmp("close", ">", "prev_close")]),
    "own high, low and volume at the close": close_bt(where=[cmp("high", ">", "prev_high"), cmp("low", "<", "prev_low"), cmp("volume", ">", "prev_volume")]),
    "open at 10:00": bt(where=[cmp("open", ">", "prev_close")]),
    "price at the entry minute": bt(where=[cmp({"type": "price", "at": "10:00"}, ">", "open")]),
    "a Chicago time that is 10:00 New York all year": bt(where=[cmp({"type": "price", "at": {"clock": "09:00", "zone": "America/Chicago"}}, ">", "open")]),
    "window ending at the entry": bt(where=[cmp({"type": "highest", "from": "open", "to": "10:00"}, ">", "prev_high")]),
    "window ending at entry, written so": bt(where=[{"type": "touches", "level": "prev_high", "side": "above", "from": "open", "to": "entry"}]),
    "window from entry-30 to entry": bt(where=[cmp({"type": "lowest", "from": "entry-30", "to": "entry"}, ">", "prev_low")]),
    "touches to the close at a close entry": close_bt(where=[{"type": "touches", "level": "prev_high", "side": "above"}]),
    "a calendar fact of the next session": bt(where=[{"type": "weekday", "days": ["fri"], "day": 1}]),
    "previous session's close, through on_day": bt(where=[{"type": "on_day", "day": -1, "condition": cmp("close", ">", "open")}]),
    "a 16:00 entry is at the close": bt(legs=[leg("c", exp=1)], at=("16:00",), exits=NEXT, max_open=1, where=[cmp("close", ">", "open")]),
    "an entry one minute after the open": bt(at=("open+1",)),
    "an entry at the open on modeled prices": bt(at=("open",), prices="modeled"),
    "a trigger window from the open (entered at the end of the minute it happens)": bt(trigger={"event": {"type": "reaches", "level": "prev_high", "side": "at_or_above"}, "from": "open", "to": "11:00"}),
    "vix open of the day": bt(where=[cmp({"type": "vix", "day": 0, "field": "open"}, ">", 20)]),
    "vix of the previous session": bt(where=[cmp("vix", ">", 20)]),
    "last month's close": bt(where=[cmp("open", ">", {"type": "period_close", "unit": "month"})]),
    "streak up to yesterday": bt(where=[cmp({"type": "streak", "of": cmp("close", ">", "prev_close")}, ">=", 2)]),
    "rolling up to yesterday; today's open in it": bt(where=[cmp("open", ">", {"type": "rolling", "stat": "mean", "value": "open", "sessions": 5, "ending_day": 0})]),
    "trigger at the open level": bt(trigger={"event": {"type": "reaches", "level": {"type": "level", "base": "open", "percent": 1}, "side": "at_or_above"}, "from": "open", "to": "15:00"}),
    "entry-15 after a 10:00 entry": bt(where=[cmp({"type": "price", "at": "entry-15"}, ">", "open")]),
    "two different entry times": bt(at=("10:00", "11:00"), max_open=2),
    "exit after the entry": bt(at=("10:30",), exits={"time": "10:31"}),
    "exit at the end of the trigger window": _with(TRIGGER, lambda d: d["exits"].update(time="15:00")),
    "after_minutes to the close": bt(exits={"after_minutes": 360}),
    "held to a later session with max_open": bt(legs=[leg("c", exp=5)], exits={"time": "15:55", "sessions_later": 1}, max_open=1),
    "held to a same-day expiration": bt(exits={"hold_to_expiration": True}),
    "two legs one strike apart": bt(legs=[leg("a"), leg("b", "sell", strike={"type": "from_leg", "leg": "a", "strikes": 1})]),
    "same strike, other right (a straddle)": bt(legs=[leg("a"), leg("b", right="put")]),
    "next-day leg at a close entry": close_bt(),
    "a leg that lasts to the exit session": bt(legs=[leg("c", exp=5)], exits={"time": "15:55", "sessions_later": 3}, max_open=1),
    "bought: stop at half": bt(exits={"time": "15:55", "stop_loss": {"percent": 50}, "profit_target": {"multiple": 2}}),
    "bought: stop multiple 0.5": bt(exits={"time": "15:55", "stop_loss": {"multiple": 0.5}}),
    "sold: target 100 percent, stop at 2x": bt(legs=[leg("p", "sell", "put")], exits={"time": "15:55", "profit_target": 100, "stop_loss": {"multiple": 2}}),
    "spread: any rule": bt(legs=[leg("a"), leg("b", "sell", strike={"type": "from_leg", "leg": "a", "points": 5})],
                           exits={"time": "15:55", "profit_target": {"multiple": 0.5}, "stop_loss": {"multiple": 2}}),
    "max-loss size on a covered call": bt(legs=[leg("c", "sell")], shares=100, size={"type": "risk_dollars", "value": 1000}),
    "max-loss size on a sold put": bt(legs=[leg("p", "sell", "put")], size={"type": "risk_dollars", "value": 1000}),
    "calendar with a fixed size": bt(legs=[leg("n", "sell", exp=0), leg("f", exp=3)]),
    "stop-loss size with a stop": bt(size={"type": "risk_dollars", "value": 1000, "basis": "stop_loss"}, exits={"time": "15:55", "stop_loss": 50}),
    "premium size on a bought call": bt(size={"type": "premium_dollars", "value": 1000}),
    "end-of-day quotes at the close": bt(legs=[leg("c", exp=30)], at=("close",), exits={"hold_to_expiration": True}, max_open=3),
    "intraday asked, five sessions out": bt(legs=[leg("c", exp={"sessions": 5})], prices="intraday"),
    "entry dates on weekdays": bt(where=[{"type": "dates", "dates": ["2024-06-03", "2024-06-04"]}]),
    "period_close against a price": study(where=[cmp({"type": "period_close", "unit": "month"}, "<", "close")]),
    "period_close alone looks at the data": study(where=[cmp({"type": "period_close", "unit": "month"}, ">", 400)]),
    "dates look at the data": study(where=[{"type": "dates", "dates": ["2024-06-03"]}]),
    "rows with a split as count": study(more_measures=[{"type": "frequency", "outcome": cmp("close", ">", "open")}], split_by={"type": "year"}),
    "rows ordered by a column": study(measure={"type": "rows", "columns": [{"label": "gap", "value": "gap_percent"}], "order": "first_column"}),
    "rows with a constant column (as the entry moments are built)": study(measure={"type": "rows", "columns": [{"label": "t", "value": {"type": "clock", "at": "10:00"}}]}),
    "weekday 5": study(where=[cmp({"type": "calendar", "field": "weekday"}, "==", 5)]),
    "fourteen groups": study(groups=[{"label": f"g{i}", "where": [cmp("gap_percent", ">", i)]} for i in range(14)]),
}


@pytest.mark.parametrize("name", list(NEAREST))
def test_nearest_passes(name):
    assert [str(p) for p in problems(NEAREST[name])] == []


def test_entry_anchor_is_not_a_minute():
    """The walk over every node must not try to place "entry" on the clock (it has no minute of its own)."""
    assert problems(AT_ENTRY) == []
    assert V.kind(PLAN.validate_python(study(measure={"type": "statistics", "value": {"type": "period_close", "unit": "week"}})).measure.value) == V.PRICE


def test_one_mistake_one_message():
    """A where condition read at 10:00 on two entry times, inside two positions: one message per place."""
    d = _with(ALTS, lambda d: (d["entry"]["at"].append("11:00"), d["entry"].update(where=[cmp("day_change_percent", ">", 0)])))
    ps = problems(d)
    assert [p.path for p in ps] == ["entry.where[0].left.to"], [str(p) for p in ps]


def _dated(day: str):
    return PLAN.validate_python(bt(legs=[leg("c", exp={"date": day})], period={"start": "2024-06-01"}, prices="modeled"))


def test_expiration_date_before_the_period():
    ps = V.check(_dated("2024-03-15"))
    assert [p.path for p in ps] == ["legs[0].expiration.date"] and "before the period starts" in ps[0].message, [str(p) for p in ps]
    assert V.check(_dated("2024-07-19")) == []


HIGH_TIME, LOW_TIME = {"type": "time_of", "what": "high"}, {"type": "time_of", "what": "low"}


def test_a_time_distribution_counts_whole_minutes_only():
    """A time averaged over sessions, or moved by a fraction, is not a minute of any session: both calculators list a
    time as an integer (PLAN_CALCULATION.md section 8), so only times as they happened are accepted."""
    td = lambda v: study(measure={"type": "time_distribution", "value": v})  # noqa: E731
    assert problems(td(HIGH_TIME)) == [] and problems(td({"type": "first_time", "event": {"type": "reaches", "level": "prev_high", "side": "above"}})) == []
    ps = problems(td({"type": "rolling", "value": HIGH_TIME, "sessions": 5, "stat": "mean"}))
    assert len(ps) == 1 and ps[0].path == "measure" and "as it happened" in ps[0].message, [str(p) for p in ps]
    for v in ({"type": "math", "op": "min", "of": [HIGH_TIME, LOW_TIME]}, {"type": "math", "op": "divide", "of": [HIGH_TIME, 2]}):
        assert problems(td(v)), v  # arithmetic on times other than a difference is refused where it is written


def test_a_fixed_expiration_date_is_counted_from_the_first_day_of_the_period():
    """One exact date is within reach of the recorded intraday trades when no entry is more than 7 days before it. It was always
    taken as beyond 7 days, so a 10:00 entry three days before the date was refused with a statement that was not true."""
    from strata.plan.prices import price_mode
    dated = [leg("c", exp={"date": "2025-01-10"})]
    near = bt(dated, period={"start": "2025-01-03", "end": "2025-01-10"})
    assert problems(near) == [] and price_mode(PLAN.validate_python(near))[0] == "intraday"
    out = problems(bt(dated, period={"start": "2025-01-02", "end": "2025-01-10"}))
    assert len(out) == 1 and out[0].path == "entry.at[0]" and "8 days after the first day of the plan's period (2025-01-02)" in out[0].message
    assert "start the period on a day from 2025-01-03 to 2025-01-10" in out[0].message and "days of the entry, for which" not in out[0].message
    out = problems(bt(dated, period={"end": "2025-01-10"}))
    assert len(out) == 1 and "the plan's period has no first day" in out[0].message and "start the period on a day from 2025-01-03 to 2025-01-10" in out[0].message
    # the range is bounded as said: its last day is accepted, the day after it is not (the leg would have expired before the period)
    assert problems(bt(dated, period={"start": "2025-01-10", "end": "2025-01-10"})) == []
    assert problems(bt(dated, period={"start": "2025-01-13", "end": "2025-01-17"}))
    # at the close, on the end-of-day quotes, it is tested as before
    assert problems(bt(dated, at=("close",), exits={"hold_to_expiration": True}, max_open=30)) == []


def test_a_same_day_leg_is_not_counted_among_the_far_ones_when_the_ways_out_are_listed():
    """`max_days(...) or 99` took a leg expiring the same day (0 days) for one with no bound, and the way out by
    `"prices": "intraday"` was then left out of the message."""
    mixed = bt([leg("a"), leg("b", side="sell", strike={"type": "atm", "points": 5}, exp={"sessions": 5})])
    out = problems(mixed)
    assert len(out) == 1 and out[0].path == "entry.at[0]" and 'or write `"prices": "intraday"`' in out[0].message, out


def _follow(d: dict, start: str, **legs) -> dict:
    """The plan with its period started on `start` and some legs' expirations replaced, as a message's advice says."""
    d = copy.deepcopy(d)
    d["period"]["start"] = start
    for lid, exp in legs.items():
        next(l for l in d["legs"] if l["id"] == lid)["expiration"] = exp
    return d


def test_a_later_start_of_the_period_is_offered_only_when_following_it_makes_the_plan_acceptable():
    """The way out "start the period on D or later" took the EARLIEST dated leg: with two far dates the later one was still beyond
    7 days and the plan was refused again; with the dates more than 7 days apart no start works at all; and with a leg counted
    from the entry (30 days) a later start alone never helps. Every piece of advice is followed here and must be accepted."""
    put, hedge = leg("a", "sell", "put"), leg("b", "buy", "put", {"type": "from_leg", "leg": "a", "points": -3})
    hold = {"hold_to_expiration": True}
    # two far dates 7 days apart: the start is counted from the LATER one
    two = bt([{**put, "expiration": {"date": "2025-03-21"}}, {**hedge, "expiration": {"date": "2025-03-28"}}], exits=hold, max_open=10,
             period={"start": "2025-03-03", "end": "2025-03-28"})
    out = problems(two)
    assert len(out) == 1 and "start the period on 2025-03-21 (it can start no later: leg 'a' expires that day)" in out[0].message, out
    assert "2025-03-14" not in out[0].message and "or later" not in out[0].message, out
    assert problems(_follow(two, "2025-03-21")) == []
    assert problems(_follow(two, "2025-03-24")), "a later start is refused (leg a has expired), which is why the advice names one day"
    assert problems(_follow(two, "2025-03-20")), "a day earlier is still refused: the advice names the first start that works"
    # two dates more than 7 days apart (reproduction 1): no start works, and none is offered
    apart = bt([{**put, "expiration": {"date": "2025-03-14"}}, {**hedge, "expiration": {"date": "2025-03-28"}}], exits=hold, max_open=10,
               period={"start": "2025-03-03", "end": "2025-03-28"})
    out = problems(apart)
    assert len(out) == 1 and "start the period on" not in out[0].message, out
    assert "A later start of the period does not help: leg 'a' expires on 2025-03-14 and leg 'b' on 2025-03-28, more than 7 days apart" in out[0].message
    for day in ("2025-03-07", "2025-03-14", "2025-03-21"):  # what the old message said, the latest start allowed, the later date minus 7
        assert problems(_follow(apart, day)), day
    assert problems({**apart, "entry": {"at": ["close"], "max_open": 10}}) == []  # the way out that is offered works
    # the earlier date inside the window, the later one far: the later date decides, and the earlier must not be before the start
    near_far = _follow(apart, "2025-03-10")
    out = problems(near_far)
    assert len(out) == 1 and "start the period on" not in out[0].message and "does not help" in out[0].message, out
    # a dated leg with a leg counted from the entry (reproduction 2): the start alone is refused, so the counted leg is named too
    d30 = bt([{**put, "expiration": {"date": "2025-03-21"}}, {**hedge, "expiration": {"days": 30}}], exits=hold, max_open=10,
             period={"start": "2025-03-03", "end": "2025-03-21"})
    out = problems(d30)
    assert len(out) == 1 and "start the period on a day from 2025-03-14 to 2025-03-21 and also give leg 'b' an expiration within 7 days of the entry" in out[0].message, out
    assert problems(_follow(d30, "2025-03-14")), "the start alone: still refused, as the message says"
    assert problems(_follow(d30, "2025-03-14", b={"days": 7})) == []
    # one far date (the case the way out was written for) is unchanged
    one = bt([{**put, "expiration": {"date": "2025-03-21"}}, {**hedge, "expiration": {"date": "2025-03-21"}}], exits=hold, max_open=10,
             period={"start": "2025-03-13", "end": "2025-03-21"})
    out = problems(one)
    assert len(out) == 1 and "start the period on a day from 2025-03-14 to 2025-03-21" in out[0].message and problems(_follow(one, "2025-03-14")) == []
    assert problems(_follow(one, "2025-03-21")) == [], "the last day of the range it names is accepted too"
    # the period's end bounds the range when it comes before the first leg's date
    ends_early = _follow(one, "2025-03-13")
    ends_early["period"]["end"] = "2025-03-18"
    out = problems(ends_early)
    assert len(out) == 1 and "start the period on a day from 2025-03-14 to 2025-03-18" in out[0].message, out
    ends_early["period"]["end"] = "2025-03-14"
    out = problems(ends_early)
    assert len(out) == 1 and "start the period on 2025-03-14 (it can start no later: the period ends that day)" in out[0].message, out
    # a period that ends more than 7 days before the date: no start inside it helps, and that is said
    early = _follow(one, "2025-03-03")
    early["period"]["end"] = "2025-03-07"
    out = problems(early)
    assert len(out) == 1 and "start the period on" not in out[0].message and "the period ends on 2025-03-07, more than 7 days before 2025-03-21" in out[0].message, out


def test_every_way_out_of_end_of_day_prices_works_when_followed_as_written():
    """The verifier's three cases: "enter and exit at the close" with `"time": "close"` taken literally is refused (an exit at the
    close of the entry day is not after an entry at the close); the close way was offered on an instrument with no end-of-day quotes
    as if it surely worked; and "choose expirations within 7 days" applied only to the counted leg left a dated leg 18 days out."""
    put, hedge = leg("a", "sell", "put"), leg("b", "buy", "put", {"type": "from_leg", "leg": "a", "points": -3})
    apart = bt([{**put, "expiration": {"date": "2025-03-14"}}, {**hedge, "expiration": {"date": "2025-03-28"}}], exits={"time": "15:00"},
               max_open=10, period={"start": "2025-03-03", "end": "2025-03-28"})
    msg = problems(apart)[0].message
    assert '`"time": "close"` with `"sessions_later"` of 1 or more, or `hold_to_expiration`' in msg, msg
    at_close = {**apart, "entry": {"at": ["close"], "max_open": 10}}
    assert problems({**at_close, "exits": {"time": "close"}}), "the literal reading the old message allowed: refused"
    assert problems({**at_close, "exits": {"time": "close", "sessions_later": 1}}) == []
    assert problems({**at_close, "exits": {"hold_to_expiration": True}}) == []
    # the check cannot see the stored data: the close way says what it needs and what to do where it is missing
    assert "which needs end-of-day option quotes of SPY (describe_data says which instruments have them; where there are none, this cannot be tested as asked: tell the user)" in msg
    assert "end-of-day option quotes of IWM" in problems({**apart, "symbol": "IWM"})[0].message
    # a dated far leg beside a counted one: "expirations within 7 days" names the dated leg too, and following it so is accepted
    d30 = bt([{**put, "expiration": {"date": "2025-03-21"}}, {**hedge, "expiration": {"days": 30}}], exits={"hold_to_expiration": True},
             max_open=10, period={"start": "2025-03-03", "end": "2025-03-21"})
    msg = problems(d30)[0].message
    assert "choose expirations within 7 days of the entry for every leg, including leg 'a' (now dated 2025-03-21)" in msg, msg
    assert problems(_follow(d30, "2025-03-03", b={"days": 7})), "the counted leg alone: still refused"
    both = copy.deepcopy(d30)
    both["legs"][0]["expiration"] = both["legs"][1]["expiration"] = {"days": 7}
    assert problems(both) == []
    # with no counted leg the way is not offered (only exact dates: changing them is not "choosing" within the plan's own rule)
    assert "choose expirations within" not in problems(apart)[0].message


def _zone_example(message: str) -> dict | None:
    import json
    import re
    m = re.search(r'\{"clock": "[0-9:]+", "zone": "[A-Za-z_/]+"\}', message)
    return None if m is None else json.loads(m.group(0))


def test_a_time_before_the_open_with_no_zone_shows_only_a_zone_that_is_accepted():
    """For every clock time before 09:30 with no zone the message showed {"clock": <it>, "zone": "America/Los_Angeles"}: for 05:00
    that is itself refused, and for 08:00 or 09:00 (inside the session in several zones) it was shown as the thing to write."""
    for hh in range(0, 10):
        for mm in (0, 15, 29, 30, 45):
            clock = f"{hh:02d}:{mm:02d}"
            if hh * 60 + mm >= 570:
                continue
            out = problems(bt(at=(clock,)))
            assert len(out) == 1 and out[0].path == "entry.at[0]" and "premarket and after-hours prices are not stored" in out[0].message, clock
            msg = out[0].message
            assert "A time written with no zone is New York time" in msg and "it was said in their own zone" in msg, clock
            inside = V.zones_inside(clock)
            ex = _zone_example(msg)
            if not inside:
                assert ex is None, (clock, msg)
                part = V.zones_partly_inside(clock)
                if part:  # inside the session at a New York time that changes with the season: no example, ask
                    assert "No US zone puts" in msg and "ask the user which zone they meant" in msg and "by the season" in msg, (clock, msg)
                    assert "an exit time that is inside the session at two different New York times is refused" in msg, (clock, msg)
                    for zone, name, ms in part:  # what it says of each such zone is so
                        assert f"{name} time it is {' or '.join(V.hhmm(m) for m in ms)} New York time by the season" in msg, (clock, msg)
                        assert len(set(V.ny_clock_minutes(S.At(clock=clock, zone=zone)))) > 1
                else:
                    assert "No US zone from Central to Hawaii puts" in msg and "cannot be tested" in msg, (clock, msg)
                    for zone, _, _ in V.US_ZONES:  # true: writing it in any of them is refused
                        assert problems(bt(at=({"clock": clock, "zone": zone},))), (clock, zone)
                continue
            main = [z for z in inside if z[2]]
            if len(main) == 1:
                # one mainland zone only: the guide's rule (V10's lesson of a zone question nobody needed): taken as that zone and said
                assert "ask the user" not in msg and f"take it as {main[0][1]} time (the guide's rule)" in msg, (clock, msg)
                assert f"say in `assumptions` that it was taken as {main[0][1]} time" in msg, (clock, msg)
                if main[0][3] == 570:  # that zone gives the open itself (06:30 Pacific): the open is written, "open+1" for an option trade
                    assert 'write "open+1" for an option trade' in msg and '"open" where the underlying' in msg, (clock, msg)
                    assert problems(bt(at=("open+1",))) == []
                    assert problems(study(where=[cmp({"type": "price", "at": "open"}, ">", "prev_close")])) == []
            else:  # every other branch tells the writer to ask the user
                assert "ask the user which zone they meant" in msg, (clock, msg)
            shown = [json.loads(m) for m in re.findall(r'\{"clock": "[0-9:]+", "zone": "[A-Za-z_/]+"\}', msg)]
            usable = [z for z in inside if z[3] > 570]
            assert bool(shown) == bool(usable), (clock, msg)
            for ex in shown:  # every example shown is accepted when written: as an entry, as an exit time and as a condition
                assert ex["zone"] in [z[0] for z in usable], (clock, ex)
                entry = problems(bt(at=(ex,)))
                assert entry == [], (clock, ex, [str(p) for p in entry])
                assert problems(bt(legs=[leg("c", exp=3)], at=("09:45",), exits={"time": ex, "sessions_later": 1}, max_open=2)) == [], (clock, ex)
                cond = cmp({"type": "price", "at": ex}, ">", "open")
                assert problems(bt(at=("15:00",), exits={"time": "15:55"}, where=[cond])) == [], (clock, ex)
            if not [z for z in inside if z[2]]:  # no mainland zone: "only" is said of the zones with one New York time all year
                assert "at one New York time all year only" in msg, (clock, msg)
                for zone, name, ms in V.zones_partly_inside(clock):
                    if all(570 <= m <= 960 for m in ms):  # Hawaii puts it inside the session all year too, by the season: said
                        assert f"in {name} time it is {' or '.join(V.hhmm(m) for m in ms)} New York time by the season" in msg, (clock, msg)
            for z in inside:
                if z[3] == 570:  # the open itself: named, never shown as something to write, and "open+1" (what it says instead) is accepted
                    assert f'"zone": "{z[0]}"' not in msg and f"In {z[1]} time {clock} is 09:30 New York time, the open itself" in msg, (clock, msg)
                    assert problems(bt(at=("open+1",))) == []
    # the cases of the finding
    msg = problems(bt(at=("05:00",)))[0].message
    assert _zone_example(msg) is None and "America/Los_Angeles" not in msg
    for clock in ("08:00", "09:00"):
        msg = problems(bt(at=(clock,)))[0].message
        assert "do not guess: ask the user which zone they meant" in msg and '"zone": "<that zone>"' in msg, msg
    msg = problems(bt(at=("07:00",)))[0].message
    assert '{"clock": "07:00", "zone": "America/Los_Angeles"} (10:00 New York time)' in msg and "only Pacific time" in msg
    assert "take it as Pacific time (the guide's rule)" in msg and "ask the user" not in msg  # one mainland zone: as the guide says
    # the verifier's cases: the zone that gives 09:30 (the open) is not the example; the one after the open is
    for clock, zone, gone in (("07:30", "America/Los_Angeles", "America/Denver"), ("08:30", "America/Denver", "America/Chicago"),
                              ("06:30", "America/Anchorage", "America/Los_Angeles"), ("05:30", None, "America/Anchorage")):
        msg = problems(bt(at=(clock,)))[0].message
        assert f'"zone": "{gone}"' not in msg and '"open+1"' in msg, (clock, msg)
        assert (_zone_example(msg) or {}).get("zone") == zone, (clock, msg)
    # a time after the close says nothing about zones
    assert "zone" not in problems(bt(at=("17:00",)))[0].message


def test_a_zone_time_that_is_the_open_in_part_of_the_year_only_is_not_moved_to_the_first_minute():
    """07:30 in Arizona is 09:30 New York time in winter, the open itself, and 10:30 in summer. The message said to write "open+1":
    followed, the plan entered (or closed) at 09:31 all year, an hour before the time asked for on every summer session."""
    for what, d in (("entry", bt(at=({"clock": "07:30", "zone": "America/Phoenix"},))),
                    ("exit", bt(legs=[leg("c", exp=7)], at=("10:00",), exits={"time": {"clock": "07:30", "zone": "America/Phoenix"}, "sessions_later": 1}, max_open=3)),
                    ("entry", bt(at=({"clock": "03:30", "zone": "Pacific/Honolulu"},)))):  # the open in summer, before the open in winter
        out = problems(d)
        assert len(out) == 1 and out[0].path == ("entry.at[0]" if what == "entry" else "exits.time"), [str(p) for p in out]
        m = out[0].message
        assert f"the {what} at" in m and "is not one New York time all year" in m and "depending on the date" in m, m
        assert 'Do not write "open+1" in its place' in m and "tell the user" in m and "each stretch of the period" in m, m
        assert "say in `assumptions` that the open was taken as 09:31" not in m, m
    az = problems(bt(at=({"clock": "07:30", "zone": "America/Phoenix"},)))[0].message
    hi = problems(bt(at=({"clock": "03:30", "zone": "Pacific/Honolulu"},)))[0].message
    assert "(09:30 or 10:30, depending on the date)" in az and "(08:30 or 09:30, depending on the date)" in hi
    # a stretch before the open has nothing to test: the advice does not send the model to write a plan at 08:30, which is refused
    # as outside the session (19:00 in India, 21:30 in Singapore: the open in summer, an hour before it in winter)
    assert "a stretch at 08:30 is outside the regular session: it has no such moment and nothing to test" in hi and "is outside the regular session" not in az
    for a in ({"clock": "19:00", "zone": "Asia/Kolkata"}, {"clock": "21:30", "zone": "Asia/Singapore"}):
        assert "a stretch at 08:30 is outside the regular session" in problems(bt(at=(a,)))[0].message
    assert "outside the regular session" in problems(bt(at=("08:30",), period={"start": "2025-01-02", "end": "2025-03-07"}))[0].message
    assert problems(bt(at=("open+1",), period={"start": "2025-03-10", "end": "2025-10-31"})) == []  # the one stretch there is to test
    # the open on every session (06:30 Pacific; 09:30 New York) keeps the plain advice, and following it is accepted
    for at in ({"clock": "06:30", "zone": "America/Los_Angeles"}, "09:30", "open"):
        m = problems(bt(at=(at,)))[0].message
        assert 'write "open+1" (or a later time)' in m and "is not one New York time" not in m, m
    assert problems(bt(at=("open+1",))) == []
    # the way out it names works: one stretch of one year, the time written as New York's
    assert problems(bt(at=("10:30",), period={"start": "2025-03-10", "end": "2025-10-31"})) == []
    assert problems(bt(at=("open+1",), period={"start": "2025-11-03", "end": "2026-03-06"})) == []
