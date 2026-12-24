"""V14, options backtests: what a result says about itself. Costs that add up, positions without an exit price, how each exit was made and which
rule made it, why an entry was not taken, dividends that are not known.

All data here is made up. Every expected number is worked out by hand in the test, never by the function under test.
"""
from __future__ import annotations

from datetime import date

import polars as pl
import pytest

from strata.core import calendar as cal
from strata.plan import backtest as B, insight as I, library as L, toolkit as K
from tests import fix_a_fixture as fx, test_v11_backtest as T

D, NEXT, SHORT = date(2024, 11, 26), date(2024, 11, 27), date(2024, 11, 29)  # the 28th is Thanksgiving; the 29th closes at 13:00


def every(d: date, k: float, right: str, exp: date, price: float, first: str, last: str, step: int = 5) -> list[tuple]:
    """The same price in a one-minute bar every `step` minutes, from the bar that ends at `first` to the one that ends at `last`."""
    return [(d, fx.hm(m), k, right, exp, price) for m in range(fx.mk(first), fx.mk(last) + 1, step)]


def one_day(d: date = D) -> dict:
    return {"start": d.isoformat(), "end": d.isoformat()}


def call(strike: dict | float = 100.0, days: int = 0, side: str = "buy") -> dict:
    strike = strike if isinstance(strike, dict) else {"type": "fixed", "strike": strike}
    return {"id": "c", "side": side, "right": "call", "strike": strike, "expiration": {"days": days}}


def said(r: dict, id_: str) -> str:
    """The text of one finding of a backtest ("" when it is not there)."""
    return " ".join(f["text"] for f in I.backtest(r)["findings"] if f["id"] == id_)


# ============================================================================ A13: what other costs change
SAME = "costs change only what each fill paid"
COSTS = {"commission_per_contract": 1.0, "slippage_percent": 10}
STOP = {"time": "15:00", "stop_loss": {"percent": 90}}


def risen(root, size: dict, costs: dict = COSTS, exits: dict = STOP, **kw) -> dict:
    """A 100 call at 1.00 from 09:35 to 14:55, then at 1.50 until 15:55, bought at 10:00 and sold at 15:00. SPY stands at 100.00."""
    st = fx.build(root, [D], lambda d, i: 100.0, every(D, 100.0, "C", D, 1.00, "09:35", "14:55") + every(D, 100.0, "C", D, 1.50, "15:00", "15:55"))
    return fx.run(st, fx.plan(period=one_day(), legs=[call()], entry={"at": ["10:00"]}, exits=exits, size=size, costs=costs, **kw), real_audit=True)


def test_a_plan_sized_by_a_budget_is_not_said_to_be_the_same_at_other_costs(tmp_path):
    """$1,000 of premium. At 10% slippage a call costs 1.10 and a $1 commission: $111 a unit, so 9 units. At no costs $100 a unit, so 10 units. The 9
    made 9 x $50 = $450 before costs; a run without costs makes 10 x $50 = $500. "Costs change only what each fill paid" is false here."""
    size = {"type": "premium_dollars", "value": 1000}
    r, free = risen(tmp_path / "a", size), risen(tmp_path / "b", size, {"commission_per_contract": 0, "slippage_percent": 0})
    assert [r["_trades"][0]["units"], free["_trades"][0]["units"]] == [9, 10]
    assert round(I.before_costs(r["_trades"][0]), 2) == 450.0 and round(free["_trades"][0]["pnl"], 2) == 500.0
    rule = said(r, "trigger_basis")
    assert rule and SAME not in rule and "has the same exits" not in rule
    assert "from a budget" in rule and "at other costs" in rule
    assert "from a budget" in said(r, "costs")  # said beside the $450 itself, also for a plan without a stop


@pytest.mark.parametrize("size", [{"type": "risk_dollars", "value": 1000}, {"type": "risk_percent", "value": 1}, {"type": "premium_percent", "value": 1}])
def test_every_size_worked_out_from_a_budget_says_so(tmp_path, size):
    r = risen(tmp_path, size)
    assert r["_trades"] and SAME not in said(r, "trigger_basis") and "from a budget" in said(r, "trigger_basis") and "from a budget" in said(r, "costs")


def test_a_fixed_number_of_contracts_is_the_same_test_at_any_cost(tmp_path):
    size = {"type": "contracts", "value": 2}
    r, free = risen(tmp_path / "a", size), risen(tmp_path / "b", size, {"commission_per_contract": 0, "slippage_percent": 0})
    assert round(I.before_costs(r["_trades"][0]), 2) == round(free["_trades"][0]["pnl"], 2) == 100.0  # 2 x 0.50 x 100
    assert SAME in said(r, "trigger_basis") and "budget" not in said(r, "trigger_basis") + said(r, "costs")


def test_a_daily_loss_limit_counts_money_after_costs_and_the_sentence_says_so(tmp_path):
    r = risen(tmp_path, {"type": "contracts", "value": 2}, account={"daily_loss_limit": 50})
    assert SAME not in said(r, "trigger_basis") and "daily loss limit" in said(r, "trigger_basis")


# ============================================================================ A7: opened, and no price to close it at
EXPIRY = date(2024, 12, 20)
WEEK = cal.trading_days(date(2024, 11, 18), date(2024, 11, 22))
MON, TUE, WED = WEEK[:3]


def silent_after(root, prints: list[tuple], start: date, end: date, side: str = "buy", max_open: int = 5) -> dict:
    """A 100 call that ends on 20 December, bought (or sold) at 10:00 and to be closed at 15:00 of the next session. It trades as `prints` says and
    never again; another call shows that the store goes on until Friday the 22nd."""
    others = [p for d in WEEK for p in every(d, 101.0, "C", EXPIRY, 2.5, "09:35", "15:55")]
    st = fx.build(root, WEEK, lambda d, i: 100.0, prints + others, [(d, 100.0, "C", EXPIRY) for d in WEEK])
    leg = {"id": "c", "side": side, "right": "call", "strike": {"type": "fixed", "strike": 100}, "expiration": {"date": EXPIRY.isoformat()}}
    return fx.run(st, fx.plan(period={"start": start.isoformat(), "end": end.isoformat()}, legs=[leg], entry={"at": ["10:00"], "max_open": max_open},
                              exits={"time": "15:00", "sessions_later": 1}), real_audit=True)


def told(r: dict) -> list[str]:
    """What the pages and the assistant say of a result in a sentence: its headline, its findings, its answer."""
    return [r["headline"], *(f["text"] for f in I.backtest(r)["findings"]), I.answer(r)["lead"]]


def test_a_position_without_an_exit_price_is_never_called_a_skipped_moment(tmp_path):
    r = silent_after(tmp_path, every(MON, 100.0, "C", EXPIRY, 3.00, "09:35", "15:55"), MON, MON)
    assert r["status"] == "empty" and len(r["_unresolved"]) == 1 and not r["entries"]["skipped"]
    for s in told(r):
        assert "skipped" not in s and "1 position was opened and has no exit price" in s, s
    assert any("$300.00" in s for s in told(r))  # 3.00 for 100 shares was paid


def test_opened_and_skipped_moments_are_counted_apart(tmp_path):
    """It trades at 10:00 on Monday and never again: bought once, and not to be had at 10:00 on Tuesday and Wednesday."""
    r = silent_after(tmp_path, [(MON, "10:00", 100.0, "C", EXPIRY, 3.00)], MON, WED)
    assert r["status"] == "empty" and len(r["_unresolved"]) == 1 and r["entries"]["skipped"][0]["count"] == 2
    for s in told(r):
        assert "1 position was opened and has no exit price" in s and "the other 2 entry moments were skipped" in s and "all 3" not in s, s


@pytest.mark.parametrize("side,words", [("buy", "$350.00 was paid"), ("sell", "$350.00 was taken in")])
def test_a_result_with_trades_says_how_many_more_have_no_exit_price_and_what_they_cost(tmp_path, side, words):
    """Bought at 3.00 on Monday and sold at 3.50 on Tuesday, at the call's last trade: +$50. Bought again on Tuesday at 3.50, and it never trades
    again: $350 was paid, and what became of it is not known."""
    r = silent_after(tmp_path, every(MON, 100.0, "C", EXPIRY, 3.00, "09:35", "15:55") + [(TUE, "10:00", 100.0, "C", EXPIRY, 3.50)], MON, TUE, side)
    assert r["status"] == "confirmed" and [round(t["pnl"], 2) for t in r["_trades"]] == [50.0 if side == "buy" else -50.0] and len(r["_unresolved"]) == 1
    assert "1 more position was opened and has no exit price" in r["headline"]
    f = next(f for f in I.backtest(r)["findings"] if f["id"] == "no_exit_price")
    assert f["tone"] == "caution" and "1 more position was opened" in f["text"] and words in f["text"] and "19 Nov 2024" in f["text"]
    assert f["numbers"]["positions"] == 1 and "in none of the figures" in f["text"]


def test_a_result_whose_every_position_was_closed_says_nothing_of_it(tmp_path):
    r = risen(tmp_path, {"type": "contracts", "value": 1})
    assert "no exit price" not in " ".join(told(r))


def test_an_entry_time_after_an_early_close_is_a_skipped_moment_in_the_headline_too(tmp_path):
    """The session met the plan's conditions; 14:00 does not exist on it."""
    st = fx.build(tmp_path, [SHORT], lambda d, i: 100.0, every(SHORT, 100.0, "C", SHORT, 1.0, "09:35", "12:55"))
    r = fx.run(st, fx.plan(period=one_day(SHORT), legs=[call()], entry={"at": ["14:00"]}, exits={"time": "close"}), real_audit=True)
    assert r["status"] == "empty" and r["entries"]["moments"] == 1
    for s in told(r):
        assert "its only entry moment was skipped" in s and "closes early" in s, s


# ============================================================================ A9: a stop whose reach was never recorded is not "on time"
def old_trade(n: int, reason: str = "stop_loss") -> dict:
    """A trade as engine 7.2.2 wrote it: it says "on_time", and nothing of when its stop was reached."""
    return {"id": n, "entry_date": "2024-08-01", "exit_reason": reason, "exit_kind": "on_time", "exit_ts": 1722535980.0, "exit_requested_ts": 1722535980.0,
            "exit_delay_seconds": 0, "pnl": -50.0, "units": 1, "legs": [{"kind": "option", "strike": 575, "right": "P", "exit_print_age_seconds": 30}]}


SEVEN_AND_THREE = [old_trade(n) for n in range(1, 8)] + [old_trade(n, "time_exit") for n in range(8, 11)]


def test_stops_whose_reach_was_not_recorded_are_counted_apart_from_exits_on_time():
    kinds = {k["kind"]: (k["count"], k["label"]) for k in I.exit_kinds(SEVEN_AND_THREE)}
    assert kinds.keys() == {"on_time", "reach_not_recorded"}
    assert kinds["on_time"][0] == 3 and kinds["reach_not_recorded"][0] == 7 and "on time" not in kinds["reach_not_recorded"][1]
    # the filter of the trades keeps what the count says, for the owner and for the assistant
    assert [L.trade_row(t)["exit_kind"] for t in SEVEN_AND_THREE].count("on_time") == 3
    assert [K._trade_row(t)["exit_kind"] for t in SEVEN_AND_THREE].count("on_time") == 3


def test_a_stop_that_was_recorded_as_on_time_stays_on_time():
    new = {**old_trade(1), "trigger_basis": "recorded", "price_exit": {"reason": "stop_loss", "condition_ts": 1722535980, "late": False, "waited_for": []}}
    late = {**old_trade(2), "exit_kind": "delayed"}  # a wait that was recorded is still told as what it is
    assert I.exit_kind(new) == ("on_time", "on time") and I.exit_kind(late)[0] == "delayed"


# ============================================================================ A10: the plan's own rule closed it, and it is named
def test_the_rule_that_closed_a_trade_is_read_from_the_condition_that_was_met():
    """The engine keeps the plan's clock time on a later day and its exits on a move of the underlying as one "custom exit", and writes down which of
    their conditions was met."""
    def t(*texts, reason="custom_exit"):
        return {"exit_reason": reason, "exit_explain": [{"reason": "custom_exit", "text": x} for x in texts]}
    clock = "time: position.sessions_held=1 > 1; position.sessions_held=1 >= 1; time=900 >= 900"
    up, down = "underlying_up: position.underlying_move_pct=1.5 >= 1.0", "underlying_down: position.underlying_move_pct=-1.5 <= -1.0"
    assert [I.exit_rule(t(x)) for x in (clock, up, down)] == ["time_exit", "underlying_up", "underlying_down"]
    assert I.exit_rule(t(f"{up}; {clock}")) == "underlying_up"  # both in one minute: the price rule is named, as for a stop at the closing minute
    assert I.exit_rule(t(clock, reason="stop_loss")) == "stop_loss"  # another rule closed it
    assert I.exit_rule(t()) == I.exit_rule(t("something else")) == "custom_exit" and I.exit_rule({}) == ""


# ============================================================================ A6: a contract that is not stored is counted as not stored
AROUND = [p for k in range(495, 505) for p in ((D, "10:00", float(k), "C", D, max(500.2 - k, 0) + 1.0), (D, "15:00", float(k), "C", D, .5))]


def asked(root, prints: list[tuple], legs: list[dict], listed: list[tuple] = ()) -> dict:
    st = fx.build(root, [D], lambda d, i: 500.2, prints, listed)
    return fx.run(st, fx.plan(period=one_day(), legs=legs, entry={"at": ["10:00"]}, exits={"time": "15:00"}), real_audit=True)


def wing(points: float) -> list[dict]:
    return [call({"type": "atm"}, side="sell"), {**call({"type": "from_leg", "leg": "c", "points": points}), "id": "w"}]


@pytest.mark.parametrize("legs", [[call({"type": "atm", "points": 5})], [call({"type": "atm", "strikes": 5})], wing(5)], ids=["$5 above the money", "5 strikes above the money", "a wing $5 away"])
def test_a_strike_beyond_the_stored_ones_is_never_downloaded_however_the_plan_asks_for_it(tmp_path, legs):
    """495 to 504 are stored and SPY is at 500.20: the 505 call was never downloaded."""
    r = asked(tmp_path, AROUND, legs)
    assert [(s["reason"], s["count"]) for s in r["entries"]["skipped"]] == [(B.STRIKE_NOT_STORED, 1)]
    assert r["coverage"]["entries_strike_not_stored"] == 1 and "never downloaded" in r["headline"]


@pytest.mark.parametrize("legs", [[call({"type": "atm", "points": 2})], wing(2)], ids=["$2 above the money", "a wing $2 away"])
def test_a_dollar_offset_into_a_hole_of_the_stored_strikes_says_so(tmp_path, legs):
    """The 502 call is missing between 501 and 503. SPY lists every dollar there, so it exists and is not stored."""
    r = asked(tmp_path, [p for p in AROUND if p[2] != 502.0], legs)
    assert [(s["reason"], s["count"]) for s in r["entries"]["skipped"]] == [(B.STRIKE_IN_GAP, 1)] and r["coverage"]["entries_strike_not_stored"] == 1


def test_a_dollar_offset_to_a_strike_the_exchange_does_not_list_is_no_gap_of_the_store(tmp_path):
    r = asked(tmp_path, AROUND, [call({"type": "atm", "points": 2.5})])  # 502.50, among whole dollars
    assert [s["reason"] for s in r["entries"]["skipped"]] == ["no strike near enough"] and not r["coverage"].get("entries_strike_not_stored")


@pytest.mark.parametrize("missing,reason", [((500.0,), B.STRIKE_IN_GAP), (range(499, 505), B.STRIKE_NOT_STORED)], ids=["a hole", "beyond the last"])
def test_a_strike_counted_from_a_leg_of_another_expiration_is_looked_for_there(tmp_path, missing, reason):
    """Sold today at the money (500), bought one strike higher for tomorrow, where the 500 is not stored: the count has nothing to start from. This
    read "no contract with that expiration", with that expiration stored."""
    later = [(d, m, k, r, NEXT, px + 1) for d, m, k, r, _e, px in AROUND if k not in missing]
    legs = [call({"type": "atm"}, side="sell"), {**call({"type": "from_leg", "leg": "c", "strikes": 1}, days=1), "id": "w"}]
    r = asked(tmp_path, AROUND + later, legs)
    assert [(s["reason"], s["count"]) for s in r["entries"]["skipped"]] == [(reason, 1)] and r["coverage"]["entries_strike_not_stored"] == 1


@pytest.mark.parametrize("right,other", [("call", "P"), ("put", "C")])
@pytest.mark.parametrize("strike", [{"type": "atm"}, {"type": "fixed", "strike": 500}, {"type": "delta", "delta": 0.5}], ids=lambda s: s["type"])
def test_an_expiration_stored_with_one_side_only_says_which_side_is_missing(tmp_path, right, other, strike):
    """The puts of that day are stored and its calls are not, or the reverse: the expiration is there, the side the plan trades is not."""
    r = asked(tmp_path, [(d, m, k, other, e, px) for d, m, k, _r, e, px in AROUND], [{**call(strike), "right": right}])
    assert [s["reason"] for s in r["entries"]["skipped"]] == [f"no {right}s with that expiration are stored for this session (never downloaded)"]
    assert r["coverage"]["entries_strike_not_stored"] == 1


# ============================================================================ A11: dividends that are not stored are not known
def covered_call(store) -> dict:
    """100 shares and a sold call, from Monday 25 March 2024 at 10:00 to its end on Tuesday, and again from Wednesday to Thursday the 28th."""
    sold = {"id": "c", "side": "sell", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 1}}
    return B.run(T.plan([sold], shares=100, entry={"at": ["10:00"], "max_open": 1}, exits={"hold_to_expiration": True}, period={"start": "2024-03-25", "end": "2024-03-28"}),
                 store, auditor=T.stub_audit)


def paid(*days: str) -> pl.DataFrame:
    return pl.DataFrame({"ex_date": [date.fromisoformat(d) for d in days], "action": ["dividend"] * len(days), "ratio": [None] * len(days), "amount": [1.5] * len(days)})


QUARTERS = ("2022-12-16", "2023-03-17", "2023-06-16", "2023-09-15", "2023-12-15")
MONTHS = ("2023-10-02", "2023-11-01", "2023-12-01", "2023-12-18", "2024-02-01")
STORED = {  # what the store holds, and what the result may say of the dividends missed while the shares were held
    "nothing": (None, "holds no dividends of SPY"),
    "splits only": (pl.DataFrame({"ex_date": [date(2020, 8, 31)], "action": ["split"], "ratio": [4.0], "amount": [None]}), "holds no dividends of SPY"),
    "quarters, the last in December": (paid(*QUARTERS), "end on 15 Dec 2023"),
    "months, the last in February": (paid(*MONTHS), "end on 1 Feb 2024"),
    "the first one two years later": (paid("2026-02-20", "2026-05-20"), "begin on 20 Feb 2026"),
}


@pytest.mark.parametrize("name", STORED)
def test_dividends_the_store_does_not_hold_are_not_known_and_not_none(tmp_path, name):
    st = T.make_store(tmp_path / "m")
    actions, why = STORED[name]
    if actions is not None:
        st.write_corporate_actions("SPY", actions)
    r = covered_call(st)
    d = r["dividends_left_out"]
    assert len(r["_trades"]) == 2 == d["trades_with_shares"] and why in d["unknown"] and d["counted_in_figures"] is False
    assert d["trades"] is None and d["ex_dates"] is None and d["dollars"] is None
    (note,) = [n for n in r["notes"] if "ividend" in n]
    assert why in note and "not known" in note and "2 trades held shares" in note


@pytest.mark.parametrize("actions", [paid(*QUARTERS, "2024-03-15"), paid(*QUARTERS, "2024-06-21"), paid(*MONTHS, "2024-03-01")], ids=["ten days before", "goes on after", "a month before"])
def test_dividends_stored_up_to_the_days_held_say_that_there_was_none(tmp_path, actions):
    st = T.make_store(tmp_path / "m")
    st.write_corporate_actions("SPY", actions)
    r = covered_call(st)
    d = r["dividends_left_out"]
    assert (d["trades"], d["ex_dates"], d["dollars"]) == (0, 0, 0.0) and "unknown" not in d and not any("ividend" in n for n in r["notes"])


def test_a_dividend_that_is_stored_is_counted_and_the_unknown_rest_is_said(tmp_path):
    """Monthly dividends stored until Tuesday the 26th, over which the first trade held 100 shares at $1.50. The next session held is within a month."""
    st = T.make_store(tmp_path / "m")
    st.write_corporate_actions("SPY", paid(*MONTHS, "2024-03-26"))
    d = covered_call(st)["dividends_left_out"]
    assert (d["trades"], d["dollars"]) == (1, 150.0) and "unknown" not in d
    st.write_corporate_actions("SPY", paid("2024-03-24", "2024-03-25", "2024-03-26"))  # one a day, by its own rhythm the next was due on the 27th
    r = covered_call(st)
    d = r["dividends_left_out"]
    assert (d["trades"], d["dollars"]) == (1, 150.0) and "end on 26 Mar 2024" in d["unknown"]
    (note,) = [n for n in r["notes"] if "ividend" in n]
    assert "$150.00" in note and "may be more" in note


def test_shares_that_were_never_held_overnight_have_no_dividend_to_miss(tmp_path):
    st = T.make_store(tmp_path / "m")
    sold = {"id": "c", "side": "sell", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 1}}
    r = B.run(T.plan([sold], shares=100, entry={"at": ["10:00"]}, exits={"time": "15:00"}, period={"start": "2024-03-25", "end": "2024-03-28"}), st, auditor=T.stub_audit)
    assert r["_trades"] and any(l["kind"] == "stock" for t in r["_trades"] for l in t["legs"])
    assert r["dividends_left_out"]["trades"] == 0 and "unknown" not in r["dividends_left_out"] and not any("ividend" in n for n in r["notes"])
    r = risen(tmp_path / "b", {"type": "contracts", "value": 1})  # nor has a position without shares
    assert r["dividends_left_out"]["trades"] == 0 and "unknown" not in r["dividends_left_out"]


# ============================================================================ the lists, the filters and the assistant (library.py, toolkit.py)
def quoted(root) -> dict:
    """One put bought and sold at end-of-day quotes (tests/test_v11_backtest.py), at $0.50 a contract, 2% and $0.03 a share."""
    st = T.make_store(root / "m")
    T.eod_quotes(st)
    return B.run(T.plan([{"id": "p", "side": "buy", "right": "put", "strike": {"type": "atm"}, "expiration": {"date": T.EOD_EXP.isoformat()}}], prices="end_of_day",
                        entry={"at": ["close"], "max_open": 1}, exits={"time": "close", "sessions_later": 1}, period={"start": "2024-03-25", "end": "2024-03-26"},
                        costs={"commission_per_contract": 0.5, "slippage_percent": 2, "slippage_dollars": 0.03}), st)


def fills(t: dict) -> tuple[float, float]:
    """(what the trade made at the prices its fills were taken from, the distance of the fills from them) by hand, from the legs of the record: a leg
    bought at the ask and sold at the bid when quotes were used, at the recorded trades otherwise."""
    made = slip = 0.0
    for l in t["legs"]:
        buy, n = l["side"] == "buy", l["contracts"] * 100
        into, out = (l["entry_print"], l["exit_print"]) if l["price_source"] == "trade_print" else (l["entry_ask" if buy else "entry_bid"], l["exit_bid" if buy else "exit_ask"])
        made += (out - into) * n * (1 if buy else -1)
        slip += (abs(l["entry_price"] - into) + abs(l["exit_price"] - out)) * n
    return round(made, 2), round(slip, 2)


@pytest.mark.parametrize("prices", ["quotes", "recorded trades"])
def test_what_a_trade_made_before_costs_less_its_costs_is_its_profit(tmp_path, prices):
    r = quoted(tmp_path) if prices == "quotes" else risen(tmp_path, {"type": "contracts", "value": 2})
    assert r["_trades"]
    for t in r["_trades"]:
        made, slip = fills(t)
        row, full = L.trade_row(t), K._trade_full(t)
        assert row["before_costs"] == pytest.approx(made, abs=0.01) and row["costs"] == pytest.approx(slip + t["commissions"], abs=0.01)
        assert row["before_costs"] - row["costs"] == pytest.approx(row["pnl"], abs=0.01)
        # what the assistant is given: every cost by itself, and the profit before any of them
        assert full["before_costs"] == pytest.approx(made, abs=0.01) and full["slippage"] == pytest.approx(slip, abs=0.01)
        assert full["before_costs"] - full["slippage"] - full["commissions"] == pytest.approx(full["pnl"], abs=0.01)
        assert full["gross_pnl"] == pytest.approx(full["pnl"] + full["commissions"], abs=0.01)  # after slippage, before commissions


def test_the_assistant_is_told_what_each_profit_figure_is():
    get_trade = next(t for t in K.TOOLS if t["name"] == "get_trade")
    text = get_trade["description"]
    assert "`gross_pnl`" in text and "after slippage" in text and "`before_costs`" in text


def test_the_assistant_is_told_what_a_reach_that_was_not_recorded_means():
    assert "reach_not_recorded" in K.exit_kinds_words(SEVEN_AND_THREE)


RULES = {  # the plan's exits, where SPY goes on the next day at 11:00, the rule as the pages name it, the minute of the exit
    "a clock time on a later day": ({"time": "15:00", "sessions_later": 1}, 100.0, "time_exit", "planned closing time", "15:00"),
    "a rise": ({"time": "15:00", "sessions_later": 1, "underlying_up": 1.0}, 101.5, "underlying_up", "exit on a rise of the underlying", "11:01"),
    "a fall": ({"time": "15:00", "sessions_later": 1, "underlying_down": 1.0}, 98.5, "underlying_down", "exit on a fall of the underlying", "11:01"),
    "no rise": ({"time": "15:00", "sessions_later": 1, "underlying_up": 1.0}, 100.0, "time_exit", "planned closing time", "15:00"),
}


@pytest.mark.parametrize("name", RULES)
def test_an_exit_is_named_by_the_plans_own_rule_and_never_custom(tmp_path, name):
    exits, goes_to, reason, label, at = RULES[name]
    st = fx.build(tmp_path, WEEK, lambda d, i: goes_to if d == TUE and i >= 90 else 100.0, [p for d in WEEK for p in every(d, 100.0, "C", WEEK[-1], 2.0, "09:35", "15:55")])
    r = fx.run(st, fx.plan(period=one_day(MON), legs=[call(days=4)], entry={"at": ["10:00"], "max_open": 1}, exits=exits), real_audit=True)
    assert r["status"] == "confirmed", [c for c in r["check"]["checks"] if not c["ok"]]
    (t,) = r["_trades"]
    row, one, mine = L.trade_row(t), K._trade_row(t), L.exit_reasons([t])
    # the row, the filter of the page and the assistant say the same rule
    assert I.exit_words(t).startswith(label) and row["exit_words"].startswith(label) and one["exit_words"].startswith(label)
    assert [(x["reason"], x["label"], x["count"]) for x in mine] == [(reason, label, 1)]
    assert row["exit_reason"] == reason and one["exit_reason"] == reason and K._trade_full(t)["exit_reason"] == reason
    everything = str((row, one, mine, I.exit_detail(t), L._why_exited(r, t), K._trade_full(t)["how_it_was_closed"])).lower()
    assert "custom" not in everything
    note = I.exit_detail(t)["note"]
    assert f"19 Nov 2024 {at}" in note and ("planned time" in note) == (reason == "time_exit")
    # the plan's own words of the rule stand beside it
    assert L._exit_rule(r, t).startswith("It was closed by the plan's") and "(" in L._exit_rule(r, t)


def test_an_exit_a_number_of_minutes_after_the_entry_is_named_by_the_plans_words(tmp_path):
    st = fx.build(tmp_path, [D], lambda d, i: 100.0, every(D, 100.0, "C", D, 2.0, "09:35", "15:55"))
    r = fx.run(st, fx.plan(period=one_day(), legs=[call()], entry={"at": ["10:00"]}, exits={"after_minutes": 60}), real_audit=True)
    s = L._exit_rule(r, r["_trades"][0])
    assert "max hold" not in s and s.startswith("It was closed by the plan's") and "60 minutes" in s
