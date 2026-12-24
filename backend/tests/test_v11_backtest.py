"""V11: a backtest plan compiled to the engine, read back, run in memory and accounted for moment by moment.

Everything runs on a small hand-written store whose prices are known: SPY minute bars over two weeks with Good Friday
(2024-03-29) in the middle, same-day to eight-day option trade prints at six times of the day, and end-of-day quotes."""
from __future__ import annotations

import copy
from datetime import date, datetime, timedelta, timezone

import polars as pl
import pytest

from strata.core import calendar as cal
from strata.data.providers import sources as SRC
from strata.data.store import MarketStore, SymbolMeta
from strata.plan import backtest as B, schema as S, validate as V
from strata.plan.validate import PlanError
from tests.helpers import et_epoch, write_minutes

DAYS = cal.trading_days(date(2024, 3, 25), date(2024, 4, 5))  # Good Friday 2024-03-29 is not a session
PREV = cal.prev_trading_day(DAYS[0])
UP, DOWN = DAYS[1], DAYS[2]  # the underlying jumps 1.2% up (down) at 11:30 on these sessions
PRINTS = (600, 630, 691, 720, 955, 960)  # minutes of day at which the option bars END (the bar starts a minute earlier)
STRIKES = range(490, 511)


def spot(d: date, i: int) -> float:
    """The close of the underlying's i-th one-minute bar (i = -1: the session's open). Even sessions open 1 above the previous
    close of 500, odd ones 1 below."""
    if d not in DAYS:
        return 500.0
    if i < 0:
        return 501.0 if DAYS.index(d) % 2 == 0 else 499.0
    if i >= 120 and d in (UP, DOWN):
        return 506.0 if d == UP else 494.0
    return 500.0


def option_price(d: date, end_minute: int, k: float, right: str, exp: date) -> float:
    s = spot(d, end_minute - 571)
    intrinsic = max(0.0, s - k) if right == "C" else max(0.0, k - s)
    tv = (1.0 + 0.25 * (exp - d).days) * (1 - 0.5 * (end_minute - 570) / 390)
    return round(intrinsic + tv, 2)


def expirations(d: date) -> list[date]:
    return [x for x in cal.trading_days(d, d + timedelta(days=8))]


@pytest.fixture
def store(tmp_path):
    return make_store(tmp_path / "market")


def make_store(root, drop=None, days=None, drop_exp=None):
    """`drop(d, k, right, end_minute)`: a print to leave out (a contract that did not trade in that minute). `days`: the sessions
    stored, when not DAYS (a session outside DAYS is flat at 500). `drop_exp(d, expiration, end_minute)`: the same for every
    contract of one expiration (its index rows stay "ok")."""
    days = days or DAYS
    st = MarketStore(root)
    st.upsert_symbol(SymbolMeta(symbol="SPY", kind="etf", multiplier=100.0))
    write_minutes(st, "SPY", [PREV] + days, spot)
    rows, index = [], []
    for d in days:
        for exp in expirations(d):
            for k in STRIKES:
                for r in ("C", "P"):
                    occ = SRC.occ_symbol("SPY", exp, r, float(k))
                    for m in PRINTS:
                        if (drop is not None and drop(d, k, r, m)) or (drop_exp is not None and drop_exp(d, exp, m)):
                            continue
                        px = option_price(d, m, k, r, exp)
                        rows.append({"ts": datetime.fromtimestamp(et_epoch(d, f"{(m - 1) // 60:02d}:{(m - 1) % 60:02d}"), tz=timezone.utc), "occ": occ, "expiration": exp,
                                     "strike": float(k), "right": r, "open": px, "high": px, "low": px, "close": px, "volume": 10})
                    index.append({"date": d, "occ": occ, "expiration": exp, "strike": float(k), "right": r, "bars": len(PRINTS), "status": "ok", "pages": 1})
    st.write_option_bars("SPY", "testfeed", pl.DataFrame(rows).with_columns(pl.col("ts").cast(pl.Datetime("us", "UTC"))), index)
    return st


EOD_EXP = date(2024, 4, 26)


def eod_quotes(st: MarketStore, size: int = 500) -> None:
    """One 16:00 snapshot a session of puts and calls expiring 2024-04-26: bid/ask 0.10 apart around the model's price."""
    for d in DAYS:
        rows = []
        for k in STRIKES:
            for r in ("C", "P"):
                mid = round(max(0.0, (500 - k) if r == "C" else (k - 500)) + 0.1 * (EOD_EXP - d).days, 2)
                ts = datetime.fromtimestamp(et_epoch(d, "16:00"), tz=timezone.utc)
                rows.append({"ts": ts, "expiration": EOD_EXP, "strike": float(k), "right": r, "bid": mid - 0.05, "ask": mid + 0.05, "bid_size": size, "ask_size": size,
                             "volume": 100, "open_interest": 1000, "iv": 0.2, "delta": (0.5 - (k - 500) * 0.04) * (1 if r == "C" else -1), "gamma": 0.0, "theta": 0.0, "vega": 0.0,
                             "underlying_price": 500.0, "quote_ts": ts})
        df = pl.DataFrame(rows).with_columns(pl.col("ts").cast(pl.Datetime("us", "UTC")), pl.col("quote_ts").cast(pl.Datetime("us", "UTC")))
        st.write_option_day("SPY", d, df, provider="testeod", res="EOD")


def stub_audit(plan, trades, moments, store=None, prices="intraday"):
    return {"ok": True, "checks": [{"name": "stub audit", "ok": True, "checked": len(trades), "failed": 0, "detail": "", "examples": []}], "trades": {}, "summary": {}}


CALL = {"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 0}}
PUT = {"id": "p", "side": "buy", "right": "put", "strike": {"type": "atm"}, "expiration": {"days": 0}}
FREE = {"commission_per_contract": 0, "slippage_percent": 0}


def plan(legs=None, entry=None, exits=None, **kw) -> S.Backtest:
    d = {"kind": "backtest", "symbol": "SPY", "legs": legs or [CALL], "entry": entry or {"at": ["10:00"]}, "exits": exits or {"time": "15:55"}, "costs": FREE}
    if "positions" in kw:
        d.pop("legs")
    d.update(kw)
    return S.Backtest.model_validate(d)


def run(store, p, **kw):
    return B.run(p, store, auditor=kw.pop("auditor", stub_audit), **kw)


def by_day(rec) -> dict:
    return {t["entry_date"]: t for t in rec["_trades"]}


def skipped(rec) -> dict:
    return {s["reason"]: s for s in rec["entries"]["skipped"]}


# ----------------------------------------------------------------------------- the engine leaf and the engine's new options
def test_the_plan_moments_leaf_holds_only_at_the_minutes_of_its_sessions():
    from types import SimpleNamespace

    from strata.engine.conditions import eval_leaf, explicit_minutes
    from strata.engine.models import CondNode
    leaf = CondNode.model_validate({"kind": "cond", "type": "plan_moments", "params": {"moments": {"2024-03-25": [600, 720], "2024-03-26": [691]}}})
    at = lambda d, m: eval_leaf(leaf, SimpleNamespace(today=d, minute=m, close_minute=960))[0]  # noqa: E731
    assert at(date(2024, 3, 25), 600) and at(date(2024, 3, 25), 720) and at(date(2024, 3, 26), 691)
    assert not at(date(2024, 3, 25), 601) and not at(date(2024, 3, 26), 600) and not at(date(2024, 3, 27), 600)
    assert explicit_minutes(CondNode.model_validate({"kind": "group", "children": [leaf.model_dump()]})) == {600, 720, 691}


def test_the_engine_options_a_plan_needs_are_off_by_default():
    from strata.engine.engine import fill_price
    from strata.engine.models import Execution, Sizing
    ex, s = Execution(), Sizing()
    assert not ex.slippage_percent_first and not ex.ignore_displayed_size and not s.at_least_one and not s.daily_loss_account
    old = Execution(extra_slippage_pct=3, slippage_per_contract=0.05)
    new = Execution(extra_slippage_pct=3, slippage_per_contract=0.05, slippage_percent_first=True)
    assert fill_price(1.0, 1.2, 1, old) == pytest.approx((1.2 + 0.05) * 1.03)  # unchanged when the option is off
    assert fill_price(1.0, 1.2, 1, new) == pytest.approx(1.2 * 1.03 + 0.05)  # the plan's wording: the percentage, then the dollars
    assert fill_price(1.0, 1.2, -1, new) == pytest.approx(1.0 * 0.97 - 0.05)


# ----------------------------------------------------------------------------- moments, scope and the price source
def test_moments_come_from_both_calculators_and_agree(store):
    p = plan(entry={"at": ["10:00", "close"], "max_open": 2})
    mo = B.moments(p, store)
    assert mo["agree"] and mo["sessions_in_period"] == len(DAYS) and mo["sessions_meeting_conditions"] == len(DAYS)
    assert len(mo["moments"]) == 2 * len(DAYS) and {m["minute"] for m in mo["moments"]} == {600, 960}
    assert mo["moments"][0] == {"position": "the position", "date": DAYS[0].isoformat(), "minute": 600}


def test_every_half_hour_from_ten_to_two_is_nine_entries_a_day(store):
    """"Every half hour from 10 to 2" is nine times: a cap of eight made an assistant drop the last one."""
    times = ["10:00", "10:30", "11:00", "11:30", "12:00", "12:30", "13:00", "13:30", "14:00"]
    m = B.moments(plan(entry={"at": times, "max_open": 1}, exits={"after_minutes": 20}), store)
    assert m["agree"] and len(m["moments"]) == len(times) * len(DAYS)
    assert sorted({x["minute"] for x in m["moments"]}) == [600 + 30 * i for i in range(9)]
    with pytest.raises(ValueError, match="at most 16"):
        plan(entry={"at": [f"{9 + (30 + 15 * i) // 60:02d}:{(30 + 15 * i) % 60:02d}" for i in range(17)], "max_open": 1}, exits={"after_minutes": 10})


def test_a_disagreement_of_the_calculators_withholds_before_anything_runs(store):
    from strata.plan import recheck, study

    def lying(st_plan, st):
        out = recheck.calculate(st_plan, st)
        out["selected"] = out["selected"][1:]
        out["measure"]["rows"] = out["measure"]["rows"][1:]
        out["measure"]["total"] -= 1
        return out
    rec = run(store, plan(), calculators=(study.calculate, lying))
    assert rec["status"] == "withheld" and rec["headline"].startswith("Withheld") and rec["_trades"] == [] and rec["_raw"]["config"] is None


def test_scope_refuses_what_the_stored_data_cannot_serve(store):
    assert B.scope(plan(), store) == []
    out = B.scope(plan(period={"start": "2020-01-02", "end": "2020-12-31"}), store)
    assert out and out[0]["path"] == "period" and "2024-03-25" in out[0]["message"]
    out = B.scope(plan(prices="end_of_day", entry={"at": ["close"]}, exits={"hold_to_expiration": True}), store)
    assert out and out[0]["path"] == "prices" and "end-of-day option quotes" in out[0]["message"]
    # the refusal says the request cannot be tested; it does not send the plan's writer to the other kind of price, which prices
    # a different trade (the two refusals used to point at each other)
    assert "cannot be tested on SPY as asked: tell the user" in out[0]["message"] and 'Write "prices"' not in out[0]["message"]
    assert "a nearer expiration is a different trade" in out[0]["message"]  # this store has the intraday trades: said as a fact
    with pytest.raises(PlanError):
        B.run(plan(period={"start": "2020-01-02", "end": "2020-12-31"}), store, auditor=stub_audit)


def test_a_period_longer_than_the_stored_prices_is_cut_and_said_first(store):
    rec = run(store, plan(period={"start": "2024-03-01", "end": "2024-04-30"}))
    assert rec["period"]["tested"] == {"start": DAYS[0].isoformat(), "end": DAYS[-1].isoformat(), "sessions": len(DAYS)}
    assert rec["headline"].startswith("SPY, tested only from 2024-03-25 to 2024-04-05") and rec["notes"][0] == rec["period"]["note"]


# ----------------------------------------------------------------------------- strike rules
@pytest.mark.parametrize("leg,strike", [
    ({"right": "call", "strike": {"type": "atm"}}, 500), ({"right": "call", "strike": {"type": "atm", "points": 2}}, 502),
    ({"right": "put", "strike": {"type": "atm", "strikes": -3}}, 497), ({"right": "call", "strike": {"type": "percent_otm", "percent": 1}}, 505),
    ({"right": "put", "strike": {"type": "percent_otm", "percent": 1}}, 495), ({"right": "call", "strike": {"type": "fixed", "strike": 503.4}}, 503),
    ({"right": "call", "strike": {"type": "premium", "dollars": 3.0}}, 498)])
def test_every_strike_rule_picks_its_strike(store, leg, strike):
    rec = run(store, plan([{"id": "x", "side": "buy", "expiration": 0, **leg}], period={"start": "2024-03-25", "end": "2024-03-25"}))
    t = rec["_trades"][0]
    assert t["legs"][0]["strike"] == strike and t["legs"][0]["right"] == ("C" if leg["right"] == "call" else "P")


def test_strikes_from_another_leg_and_by_delta(store):
    legs = [{"id": "mid", "side": "sell", "right": "call", "quantity": 2, "strike": {"type": "delta", "delta": 0.5}, "expiration": 0},
            {"id": "lo", "side": "buy", "right": "call", "strike": {"type": "from_leg", "leg": "MID", "points": -5}, "expiration": 0},
            {"id": "hi", "side": "buy", "right": "call", "strike": {"type": "from_leg", "leg": "mid", "strikes": 3}, "expiration": 0}]
    rec = run(store, plan(legs, period={"start": "2024-03-25", "end": "2024-03-25"}))
    legs_ = {l["id"]: l for l in rec["_trades"][0]["legs"]}
    m = legs_["mid"]["strike"]
    assert 499 <= m <= 501 and legs_["lo"]["strike"] == m - 5 and legs_["hi"]["strike"] == m + 3
    assert legs_["mid"]["side"] == "sell" and legs_["mid"]["contracts"] == 2 and legs_["lo"]["contracts"] == 1


def test_a_dollar_offset_to_a_strike_that_is_not_listed_is_skipped_not_moved(store):
    # the store lists whole-dollar strikes only: 2.5 dollars above the money (502.5) and 1.5 dollars from another leg do not exist
    one = {"start": "2024-03-25", "end": "2024-03-25"}
    rec = run(store, plan([{**CALL, "strike": {"type": "atm", "points": 2.5}}], period=one))
    assert rec["_trades"] == [] and skipped(rec).get("no strike near enough", {}).get("count") == 1, rec["entries"]["skipped"]
    legs = [CALL, {"id": "w", "side": "sell", "right": "call", "strike": {"type": "from_leg", "leg": "c", "points": 1.5}, "expiration": 0}]
    assert skipped(run(store, plan(legs, period=one)))["no strike near enough"]["count"] == 1
    # without the option the engine still takes a neighbour within its tolerance, as before
    p = plan([{**CALL, "strike": {"type": "atm", "points": 2.5}}], period=one)
    cfg = B.compile(p, B.moments(p, store)["moments"], store)
    cfg["execution"]["exact_strike_offsets"] = False
    from strata.engine.engine import run_backtest
    from strata.engine.models import BacktestConfig
    res = run_backtest(BacktestConfig.model_validate(cfg), store)
    assert [l["strike"] for t in res.trades for l in t["legs"]] in ([502.0], [503.0])


def test_a_percentage_out_of_the_money_is_the_listed_strike_nearest_it_or_no_trade(tmp_path):
    """Found by the audit on real data: the engine took the next strike when the nearest one to "2% out of the money" had not
    traded in the last five minutes, and the reading says "the listed strike nearest". A plan now gets that strike or no trade."""
    one = {"start": "2024-03-25", "end": "2024-03-25"}
    leg = {"id": "sp", "side": "sell", "right": "put", "strike": {"type": "percent_otm", "percent": 0.92}, "expiration": {"days": 0}}  # 495.4: the 495 put
    p = plan([leg], entry={"at": ["10:30"]}, exits={"hold_to_expiration": True}, period=one)
    rec = run(make_store(tmp_path / "whole"), p)
    assert [l["strike"] for l in rec["_trades"][0]["legs"]] == [495.0]
    gap = make_store(tmp_path / "gap", drop=lambda d, k, r, m: k == 495 and r == "P" and m == 630)  # the 495 put last traded at 10:00
    rec = run(gap, p)
    # V13: a percentage out of the money is chosen over the listed strikes like "at the money", so the skip has the same words
    assert rec["_trades"] == [] and skipped(rec).get("the chosen contract had not traded in the five minutes before the entry", {}).get("count") == 1, \
        rec["entries"]["skipped"]
    # without the option the engine takes the neighbour that did trade, as it always has
    cfg = B.compile(p, B.moments(p, gap)["moments"], gap)
    cfg["execution"]["exact_strike_offsets"] = False
    from strata.engine.engine import run_backtest
    from strata.engine.models import BacktestConfig
    res = run_backtest(BacktestConfig.model_validate(cfg), gap)
    assert [l["strike"] for t in res.trades for l in t["legs"]] == [496.0]
    assert any("percentage out of the money" in str(d) for d in B.read_back(p, cfg, B.moments(p, gap)["moments"]))


def test_options_that_expire_before_the_time_exit_end_at_expiration_and_the_record_says_so(tmp_path):
    """"This week's Friday expiration, out at the next session's close", entered on a Friday: the option expires first. Settled,
    counted, said; the real audit agrees. (Found on real data: every Friday entry of such a plan failed the audit.)"""
    from strata.plan import audit as A
    st = make_store(tmp_path / "m", days=DAYS + [date(2024, 4, 8)])  # the Monday after the last Friday
    leg = {**CALL, "expiration": {"weekday": "fri"}}
    out = {"time": "close", "sessions_later": 1}
    p = plan([leg], entry={"at": ["10:00"], "max_open": 1}, exits=out, period={"start": "2024-04-05", "end": "2024-04-05"})
    rec = B.run(p, st, auditor=A.audit)
    assert rec["status"] == "confirmed", (rec["entries"], rec["check"])
    t = rec["_trades"][0]
    assert t["exit_reason"] == "expiration" and t["legs"][0]["expiration"] == "2024-04-05" and t["plan_check"].get("expired_before_time_exit")
    assert any(n.startswith("1 trade ended at expiration before the plan's time exit came") for n in rec["notes"]), rec["notes"]
    # entered on the Thursday, the plan's close IS the expiration day's close: an expiration like any other, and no such note
    p = plan([leg], entry={"at": ["10:00"], "max_open": 1}, exits=out, period={"start": "2024-04-04", "end": "2024-04-04"})
    rec = B.run(p, st, auditor=A.audit)
    assert rec["status"] == "confirmed" and rec["_trades"][0]["exit_reason"] == "expiration", rec["check"]
    assert not rec["_trades"][0]["plan_check"].get("expired_before_time_exit") and not any("before the plan's time exit" in n for n in rec["notes"])


def test_an_exit_with_no_recent_price_waits_until_the_close_of_its_session_and_no_longer(tmp_path):
    """Found by the audit on real data: an exit at 15:55 on a leg that had not traded since noon was filled the next morning, and
    one on a leg that never traded again was held for days. A plan's exit now ends with its session: at the close, at the leg's
    last trade of that session (counted, said, and checked by the audit against that bar)."""
    from strata.engine.engine import run_backtest
    from strata.engine.models import BacktestConfig
    from strata.plan import audit as A
    mon, tue, wed = DAYS[0], DAYS[1], DAYS[2]
    leg = {**CALL, "expiration": {"sessions": 2}}  # the 500 call expiring on the Wednesday
    one = {"start": mon.isoformat(), "end": mon.isoformat()}
    # 1. it last traded at 12:00 on the day of the exit: closed at 16:00 at that trade
    quiet = make_store(tmp_path / "quiet", drop=lambda d, k, r, m: d == mon and k == 500 and r == "C" and m in (955, 960))
    p = plan([leg], exits={"time": "15:55"}, period=one)
    rec = B.run(p, quiet, auditor=A.audit)
    assert rec["status"] == "confirmed", rec["check"]
    t = rec["_trades"][0]
    assert t["exit_time"].startswith(f"{mon.isoformat()}T16:00") or t["exit_time"].startswith(f"{mon.isoformat()} 16:00"), t["exit_time"]
    assert {"deferred_exit", "exit_at_last_session_price"} <= set(t["flags"])
    assert t["legs"][0]["exit_price"] == pytest.approx(option_price(mon, 720, 500, "C", wed))
    # V12: said by its exit kind (engine 7.1.0): an exit at the close of the session it was decided on, from the leg's last trade there
    assert t["exit_kind"] == "older_trade"
    assert any(n.startswith("1 of the 1 exits were not made at the planned minute") and "1 at the close of the session the exit was decided on" in n
               for n in rec["notes"]), rec["notes"]
    late = next(c for c in rec["check"]["checks"] if c["name"] == "late_exits")
    assert late["ok"] and late["detail"].startswith("1 of 1 time exits filled after the plan's time")
    # without the option the engine waits for the next trade, which is the next morning's
    cfg = B.compile(p, B.moments(p, quiet)["moments"], quiet)
    assert any("waits until that session's close" in str(d) for d in B.read_back(p, {**cfg, "execution": {**cfg["execution"], "pending_exits_end_with_session": False}}))
    cfg["execution"]["pending_exits_end_with_session"] = False
    res = run_backtest(BacktestConfig.model_validate(cfg), quiet)
    assert res.trades[0]["exit_time"][:10] == tue.isoformat()
    # 2. it did not trade at all on the session of the exit. Until V12 the result was withheld (a late exit). V12 convention,
    # section 3 d: the exit is carried to the next session and made at the first minute every leg has a recent trade; the trade
    # says so ("delayed", one session late), a note counts it, and nothing is counted as on time
    silent = make_store(tmp_path / "silent", drop=lambda d, k, r, m: d == tue and k == 500 and r == "C")
    p = plan([leg], entry={"at": ["10:00"], "max_open": 1}, exits={"time": "10:30", "sessions_later": 1}, period=one)
    rec = B.run(p, silent, auditor=A.audit)
    t = rec["_trades"][0]
    assert t["exit_time"][:10] == wed.isoformat() and t["exit_kind"] == "delayed" and t["exit_sessions_late"] == 1, t
    assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
    assert rec["figures"]["exit_kinds"] == {"on_time": 0, "older_trade": 0, "delayed": 1, "settlement": 0, "unavailable": 0}
    assert any("1 later than planned" in n and "(1 of them on a later session)" in n for n in rec["notes"]), rec["notes"]
    assert rec["coverage"]["pairs_missing"] == 0 and rec["coverage"]["pairs_needed"] == 3  # Monday, Tuesday and Wednesday of the 500 call


# ----------------------------------------------------------------------------- expirations
def test_days_and_sessions_across_the_holiday(store):
    rec = run(store, plan([{**CALL, "expiration": {"sessions": 1}}], exits={"time": "15:55"}, period={"start": "2024-03-27", "end": "2024-04-01"}))
    t = by_day(rec)
    assert t["2024-03-27"]["legs"][0]["expiration"] == "2024-03-28"
    assert t["2024-03-28"]["legs"][0]["expiration"] == "2024-04-01"  # the next session after Thursday is Monday: Good Friday is a holiday
    assert rec["figures"]["days_to_expiration_used"]["c"] == {"1": 2, "4": 1}
    rec = run(store, plan([{**CALL, "expiration": {"days": 3}}], period={"start": "2024-03-25", "end": "2024-03-28"}))
    # 3 days from Tuesday is Good Friday: nothing expires then, so with "exact" there is no trade that day
    t = by_day(rec)
    assert t["2024-03-25"]["legs"][0]["expiration"] == "2024-03-28" and "2024-03-26" not in t
    # V12: no contract can end on a closed day, so the calendar decided it, not what the store holds: the engine's own words stand
    assert skipped(rec)["no contract with that expiration"]["examples"][0] == "2024-03-26"


def test_nearest_ties_go_to_the_later_expiration(store):
    # from Tuesday 2024-03-26, 3 days is Good Friday: 2024-03-28 (2 days) and 2024-04-01 (6 days) are not tied, 2024-03-28 is nearer
    rec = run(store, plan([{**CALL, "expiration": {"days": 3, "pick": "nearest"}}], period={"start": "2024-03-26", "end": "2024-03-26"}))
    assert rec["_trades"][0]["legs"][0]["expiration"] == "2024-03-28"
    # from Wednesday 2024-03-27, 3 days is Saturday: Thursday (1 day short... 2 days) and Monday (5 days) - and from Thursday 2024-03-28 one day out is
    # Good Friday, equally far from Thursday itself (0) and from Saturday: the stored neighbours are 2024-03-28 (0 days) and 2024-04-01 (4 days)
    from strata.engine.models import LegSpec
    from strata.engine.selection import _choose_expiration
    import numpy as np
    from strata.engine.market import day_num
    today = day_num(date(2024, 4, 1))
    exps = np.array([day_num(date(2024, 4, 2)), day_num(date(2024, 4, 4))])
    leg = LegSpec(id="x", side="buy", dte=2, dte_mode="nearest")  # 1 day and 3 days away: a tie
    assert _choose_expiration(exps, today, leg) == day_num(date(2024, 4, 4))


def test_weekday_expirations_in_a_week_with_a_holiday(store):
    rec = run(store, plan([{**CALL, "expiration": {"weekday": "fri"}}]))
    s = skipped(rec)
    # Good Friday: no contract expires on 2024-03-29, so the four entries of that week are skipped; the next week's Friday exists
    # V12: a closed day, so the calendar decided it, not what the store holds: never said as a gap in the store
    assert s["no contract with that expiration"]["count"] == 4
    assert not any(k.startswith("no option trades are stored for an expiration") for k in s)
    assert {t["legs"][0]["expiration"] for t in rec["_trades"]} == {"2024-04-05"}
    rec = run(store, plan([{**CALL, "expiration": {"weekday": "wed"}}]))
    s = skipped(rec)
    assert s["the expiration's weekday had already passed in the entry's week"]["examples"] == ["2024-03-28", "2024-04-04", "2024-04-05"]
    assert {t["entry_date"]: t["legs"][0]["expiration"] for t in rec["_trades"]}["2024-04-01"] == "2024-04-03"
    rec = run(store, plan([{**CALL, "expiration": {"weekday": "mon", "weeks_ahead": 1}}], prices="intraday", period={"start": "2024-03-25", "end": "2024-03-25"}))
    assert rec["_trades"][0]["legs"][0]["expiration"] == "2024-04-01"


def test_a_fixed_expiration_date_has_no_entry_after_it(store):
    rec = run(store, plan([{**CALL, "expiration": {"date": "2024-04-02"}}], exits={"time": "15:55"}, prices="intraday"))
    assert {t["legs"][0]["expiration"] for t in rec["_trades"]} == {"2024-04-02"}
    s = skipped(rec)["the expiration date had already passed"]
    assert s["count"] == 3 and s["examples"] == ["2024-04-03", "2024-04-04", "2024-04-05"]
    assert rec["entries"]["moments"] == rec["entries"]["trades"] + sum(x["count"] for x in rec["entries"]["skipped"])


# ----------------------------------------------------------------------------- exits
def test_a_same_day_call_from_the_print_at_the_moment_to_the_exit_time(store):
    rec = run(store, plan(period={"start": "2024-03-25", "end": "2024-03-25"}))
    t = rec["_trades"][0]
    leg = t["legs"][0]
    assert t["entry_time"].startswith("2024-03-25T10:00") and t["exit_time"].startswith("2024-03-25T15:55") and t["fill_delay_seconds"] == 0
    assert leg["entry_print"] == option_price(DAYS[0], 600, 500, "C", DAYS[0]) == 0.96 and leg["exit_print"] == 0.51
    assert t["pnl"] == pytest.approx(-45.0) and rec["figures"]["exit_reasons"] == {"the plan's time of day": 1}
    assert rec["status"] == "confirmed" and rec["headline"] == ("SPY, 2024-03-25 to 2024-03-25: 1 trade, 0.0% profitable, net loss of $45.00 with no costs "
                                                                "assumed (commissions and slippage would only add to the loss) (average -$45.00 a trade).")


@pytest.mark.parametrize("exits,legs,exit_at,reason", [
    ({"profit_target": {"percent": 50}, "time": "15:55"}, [CALL], "11:31", "profit target"),
    ({"profit_target": {"multiple": 2}, "time": "15:55"}, [CALL], "11:31", "profit target"),
    ({"profit_target": {"dollars": 100}, "time": "15:55"}, [CALL], "11:31", "profit target"),
    ({"stop_loss": {"multiple": 2}, "time": "15:55"}, [{**CALL, "side": "sell"}], "11:31", "stop loss"),
    ({"underlying_up": 1, "time": "15:55"}, [CALL], "11:31", "the underlying rose"),
    ({"after_minutes": 30}, [CALL], "10:30", "the plan's minutes after the entry"),
    ({"time": "close-5"}, [CALL], "15:55", "the plan's time of day"),
])
def test_every_exit_on_the_session_the_underlying_jumps(store, exits, legs, exit_at, reason):
    rec = run(store, plan(legs, exits=exits, period={"start": UP.isoformat(), "end": UP.isoformat()}))
    t = rec["_trades"][0]
    assert t["exit_time"][11:16] == exit_at and rec["figures"]["exit_reasons"] == {reason: 1}, (t["exit_time"], t["exit_reason"])
    if "multiple" in str(exits):
        assert t["plan_check"]["multiple_agrees"]


def test_underlying_down_closes_a_put(store):
    rec = run(store, plan([PUT], exits={"underlying_down": 1, "time": "15:55"}, period={"start": DOWN.isoformat(), "end": DOWN.isoformat()}))
    assert rec["_trades"][0]["exit_time"][11:16] == "11:31" and rec["figures"]["exit_reasons"] == {"the underlying fell": 1}


def test_exits_on_later_sessions_and_at_expiration(store):
    one = {"at": ["10:00"], "max_open": 1}
    rec = run(store, plan([{**CALL, "expiration": {"days": 4}}], entry=one, exits={"time": "10:00", "sessions_later": 1}, period={"start": "2024-03-28", "end": "2024-03-28"}))
    t = rec["_trades"][0]
    assert t["exit_time"].startswith("2024-04-01T10:00") and t["legs"][0]["expiration"] == "2024-04-01"
    rec = run(store, plan([{**CALL, "expiration": {"days": 2}}], entry=one, exits={"time": "15:55", "on_expiration_day": True}, period={"start": "2024-03-25", "end": "2024-03-25"}))
    assert rec["_trades"][0]["exit_time"].startswith("2024-03-27T15:55")
    rec = run(store, plan([CALL], entry=one, exits={"hold_to_expiration": True}, period={"start": DAYS[0].isoformat(), "end": UP.isoformat()}))
    t = by_day(rec)
    assert t[UP.isoformat()]["legs"][0]["exit_reason"] == "cash_settled" and t[UP.isoformat()]["legs"][0]["exit_price"] == pytest.approx(6.0)
    assert t[DAYS[0].isoformat()]["legs"][0]["exit_reason"] == "expired_worthless" and rec["figures"]["exit_reasons"] == {"expiration": 2}
    assert any("no shares are delivered" in n for n in rec["notes"])


def test_a_target_and_a_stop_that_cannot_both_hold_are_refused():
    out = B.refusals(plan(exits={"profit_target": {"multiple": 0.5}, "stop_loss": {"multiple": 0.8}, "time": "15:55"}))
    assert len(out) == 1 and "cannot both hold" in out[0].message and out[0].path.startswith("exits")


def test_an_exit_time_that_is_two_new_york_times_inside_the_session_is_refused_and_says_which():
    """11:30 in Arizona is 14:30 New York time in summer and 13:30 in winter, both inside the session: the engine closes at one New
    York time, so the plan is refused, and the refusal names the two times and when each holds. A time that is inside the session at
    one New York time only (10:30 in Hawaii: 15:30, or 16:30 after the close) is run, and its other sessions are skipped with a reason."""
    out = B.refusals(plan(exits={"time": {"clock": "11:30", "zone": "America/Phoenix"}}))
    assert len(out) == 1 and out[0].path == "exits.time", out
    m = out[0].message
    assert "14:30 New York time while New York is on daylight time" in m and "13:30 the rest of the year" in m, m
    assert "inside the session at more than one New York time" in m and "cannot be tested as one plan" in m and "tell the user" in m, m
    assert "each stretch of the period" in m and "each year's stretches separately" in m and "one plan for each part of the year" not in m, m
    assert "nothing to test" not in m, m  # both times are inside the session
    # 06:30 in Sydney is 14:30, 15:30 or 16:30 New York time: two stretches can be tested, the third is after the close
    m = B.refusals(plan(exits={"time": {"clock": "06:30", "zone": "Australia/Sydney"}}))[0].message
    assert "inside the session at more than one New York time" in m and "a stretch at 16:30 is outside the regular session: it has no such moment and nothing to test" in m, m
    assert B.refusals(plan(exits={"time": {"clock": "10:30", "zone": "Pacific/Honolulu"}})) == []
    assert B.refusals(plan(exits={"time": {"clock": "12:30", "zone": "America/Los_Angeles"}})) == []  # one New York time all year


def test_a_multiple_that_does_not_fit_the_trade_is_never_traded(store, monkeypatch):
    monkeypatch.setattr(V, "require", lambda plan: None)  # the static checks refuse this plan; the run must not trade it either
    # a target at half the entry price is for a position sold for a credit; this one is bought, so the moment is not traded
    p = plan([CALL], exits={"profit_target": {"multiple": 0.5}, "time": "15:55"}, period={"start": "2024-03-25", "end": "2024-03-25"})
    assert B.cash_side(p) == "credit" and B.cash_side(plan([CALL], exits={"stop_loss": {"multiple": 0.5}, "time": "15:55"})) == "debit"
    assert B.cash_side(plan([CALL], exits={"stop_loss": {"percent": 50}, "time": "15:55"})) is None
    rec = run(store, p)
    assert rec["status"] == "empty" and not rec["_trades"]
    why = [x["reason"] for x in rec["entries"]["skipped"]]
    assert len(why) == 1 and why[0].startswith("the recorded prices at that moment gave no credit"), why
    mo = B.moments(p, store)["moments"]
    cfg = B.compile(p, mo, store)
    assert all(s_["entry"]["cash_side"] == "credit" for s_ in cfg["strategies"]) and not B.read_back(p, cfg, mo)
    # the configuration is read back: one that lost the rule is not run as the plan
    for s_ in cfg["strategies"]:
        s_["entry"]["cash_side"] = None
    assert any("credit or debit" in str(d) for d in B.read_back(p, cfg, mo))
    # the run-time check of every trade stays as the last line: a trade on the wrong side withholds the result
    monkeypatch.setattr(B, "cash_side", lambda plan: None)
    rec = run(store, p)
    assert rec["status"] == "withheld" and not rec["_trades"][0]["plan_check"]["multiple_agrees"]
    assert any(c["name"].startswith("each trade was a credit or a debit") and not c["ok"] for c in rec["check"]["checks"])


# ----------------------------------------------------------------------------- moments that cannot be entered
def test_skip_reasons_of_the_plan_itself():
    early = date(2024, 7, 3)  # closes at 13:00
    p = plan(exits={"time": "15:55"})
    pos = p.alternatives()[0]
    # V12: the reason names the plan's early-close policy
    assert B.skip_reason(p, pos, {"position": "x", "date": early.isoformat(), "minute": 600}, None)[0] == \
        'the exit time does not exist on the exit session, which closes early, at 13:00 (the plan\'s early-close policy is "keep_times", the default)'
    # 04:00 in Hawaii is 10:00 New York time in summer and 09:00, before the open, in winter: that is not an early close
    p = plan(exits={"time": {"clock": "04:00", "zone": "Pacific/Honolulu"}, "sessions_later": 1})
    assert B.skip_reason(p, pos, {"position": "x", "date": "2024-01-22", "minute": 600}, None)[0] == \
        "the exit time is outside the regular session on the exit session (said in another zone, it is a different New York time in part of the year)"
    assert B.skip_reason(p, pos, {"position": "x", "date": "2024-07-08", "minute": 600}, None)[0] is None
    p = plan(exits={"after_minutes": 200})
    assert B.skip_reason(p, pos, {"position": "x", "date": early.isoformat(), "minute": 600}, None)[0].startswith("closing 200 minutes after the entry")
    assert B.skip_reason(p, pos, {"position": "x", "date": "2024-07-05", "minute": 600}, None)[0] is None
    p = plan(exits={"time": "10:00"})
    assert B.skip_reason(p, pos, {"position": "x", "date": "2024-07-05", "minute": 600}, None)[0] == "the exit time is not after the entry time on that session"
    p = plan([{**CALL, "expiration": 30}], exits={"hold_to_expiration": True})
    assert "still be open" in B.skip_reason(p, p.alternatives()[0], {"position": "x", "date": "2024-07-05", "minute": 600}, date(2024, 7, 31))[0]


def test_every_moment_is_a_trade_or_a_counted_skip(store):
    rec = run(store, plan([{**CALL, "expiration": {"weekday": "fri"}}], entry={"at": ["09:45", "10:00"], "max_open": 2}))
    e = rec["entries"]
    assert e["moments"] == 2 * len(DAYS) and e["moments"] == e["trades"] + sum(s["count"] for s in e["skipped"])
    s = skipped(rec)
    # V12 (engine 7.1.0): nothing had printed in the five minutes before 09:45. On the five sessions whose Friday expiration is
    # listed, the reason names the chosen contract; on the four where it is not (Good Friday, a closed day), both moments are
    # "no contract with that expiration": the calendar decided it, not what the store holds
    assert s["the chosen contract had not traded in the five minutes before the entry"]["count"] == 5
    assert "no recorded price within five minutes" not in s
    assert s["no contract with that expiration"]["count"] == 8
    assert not any(k.startswith("no option trades are stored for an expiration") for k in s)
    assert rec["check"]["checks"][2]["ok"] and rec["check"]["checks"][2]["name"] == "every entry moment is a trade or skipped with a reason"


def test_max_open_is_the_number_of_positions_open_across_the_account(store):
    p = lambda n: plan(entry={"at": ["10:00", "12:00"], "max_open": n}, exits={"time": "15:55"}, period={"start": "2024-03-25", "end": "2024-03-26"})  # noqa: E731
    one, two = run(store, p(1)), run(store, p(2))
    assert len(one["_trades"]) == 2 and skipped(one)["a position was already open (the plan allows 1 at a time)"]["count"] == 2
    assert len(two["_trades"]) == 4 and not two["entries"]["skipped"]


def test_an_overlap_the_static_checks_let_through_is_a_failed_check(store, monkeypatch):
    monkeypatch.setattr(V, "require", lambda plan: None)  # as if the static checks had missed that the two entries overlap
    rec = run(store, plan(entry={"at": ["10:00", "12:00"]}, period={"start": "2024-03-25", "end": "2024-03-25"}))
    assert rec["status"] == "withheld"
    bad = [c for c in rec["check"]["checks"] if not c["ok"]]
    assert bad and bad[0]["name"].startswith("no moment was skipped because a position was still open") and bad[0]["failed"] == 1


# ----------------------------------------------------------------------------- entries
def test_a_trigger_enters_at_the_end_of_the_minute_it_happened(store):
    p = plan(entry={"trigger": {"event": {"type": "reaches", "level": "prev_high", "side": "at_or_above"}, "from": "open", "to": "15:00"}})
    mo = B.moments(p, store)
    assert {m["date"]: m["minute"] for m in mo["moments"]}[UP.isoformat()] == 691  # the 11:30 bar reached the previous high: in at 11:31
    rec = run(store, p)
    assert [t["entry_time"][:16] for t in rec["_trades"]] == [f"{UP.isoformat()}T11:31"]
    # the others happened at 09:30, before any print (V12: the reason names the chosen, listed contract)
    assert skipped(rec)["the chosen contract had not traded in the five minutes before the entry"]["count"] == len(mo["moments"]) - 1


def test_a_condition_anchored_to_the_entry_is_read_at_each_entry_time(store):
    rise = {"type": "compare", "left": {"type": "price", "at": "entry"}, "op": ">", "right": {"type": "price", "at": "entry-60"}}
    p = plan(entry={"at": ["11:00", "12:00"], "where": [rise], "max_open": 2})
    mo = B.moments(p, store)
    assert mo["moments"] == [{"position": "the position", "date": UP.isoformat(), "minute": 720}]
    with pytest.raises(PlanError, match="anchored"):
        B.moments(plan(entry={"trigger": {"event": {"type": "reaches", "level": "prev_high", "side": "at_or_above"}}, "where": [rise]}), store)


def test_alternative_positions_each_enter_on_their_own_sessions(store):
    p = plan(positions=[{"label": "call after a gap down", "legs": [CALL], "when": [{"type": "compare", "left": "gap_percent", "op": "<", "right": 0}]},
                        {"label": "put after a gap up", "legs": [PUT], "when": [{"type": "compare", "left": "gap_percent", "op": ">", "right": 0}]}],
             entry={"at": ["10:00"], "max_open": 1})
    rec = run(store, p)
    right = {t["entry_date"]: t["legs"][0]["right"] for t in rec["_trades"]}
    gaps = {d: spot(d, -1) - spot(cal.prev_trading_day(d), 389) for d in DAYS}  # the open against the previous session's close
    want = {d.isoformat(): ("P" if g > 0 else "C") for d, g in gaps.items() if g}
    assert right == want
    bp = {r["label"]: r["trades"] for r in rec["figures"]["by_position"]}
    assert bp == {"call after a gap down": list(want.values()).count("C"), "put after a gap up": list(want.values()).count("P")}
    assert set(rec["figures"]["days_to_expiration_used"]) == {"call after a gap down.c", "put after a gap up.p"}
    assert len(rec["_raw"]["config"]["strategies"]) == 2


# ----------------------------------------------------------------------------- size and account
@pytest.mark.parametrize("size,units", [
    ({"type": "contracts", "value": 3}, 3), ({"type": "risk_dollars", "value": 300}, 3), ({"type": "risk_percent", "value": 1}, 10),
    ({"type": "premium_dollars", "value": 500}, 5), ({"type": "premium_percent", "value": 0.2}, 2),
    ({"type": "premium_dollars", "value": 50, "at_least_one": True}, 1), ({"type": "risk_dollars", "value": 300, "basis": "stop_loss"}, 6)])
def test_every_size(store, size, units):
    exits = {"time": "15:55", **({"stop_loss": {"percent": 50}} if size.get("basis") == "stop_loss" else {})}
    rec = run(store, plan(size=size, exits=exits, period={"start": "2024-03-25", "end": "2024-03-25"}))
    assert rec["_trades"][0]["units"] == units and rec["figures"]["average_units"] == units


def test_a_budget_below_one_unit_is_a_counted_skip(store):
    rec = run(store, plan(size={"type": "premium_dollars", "value": 50}, period={"start": "2024-03-25", "end": "2024-03-25"}))
    assert rec["status"] == "empty" and skipped(rec)["the size came to less than one unit"]["count"] == 1
    assert rec["headline"].endswith("its only entry moment was skipped, because the size came to less than one unit.")


def test_a_risk_size_needs_a_defined_maximum_loss():
    p = plan([{**CALL, "side": "sell"}], size={"type": "risk_dollars", "value": 500})
    assert any("maximum loss" in x.message for x in B.refusals(p))
    assert not B.refusals(plan([{**PUT, "side": "sell"}], size={"type": "risk_dollars", "value": 500}))  # a sold put loses at most its strike


def test_the_daily_loss_limit_counts_every_position_of_the_account(store):
    lower = {"type": "compare", "left": {"type": "price", "at": "entry"}, "op": "<", "right": 501}
    higher = {"type": "compare", "left": {"type": "price", "at": "entry"}, "op": ">", "right": 501}
    p = plan(positions=[{"label": "call", "legs": [CALL], "when": [lower]}, {"label": "put", "legs": [PUT], "when": [higher]}],
             entry={"at": ["10:00", "12:00"], "max_open": 2}, exits={"after_minutes": 30}, account={"daily_loss_limit": 1},
             period={"start": UP.isoformat(), "end": UP.isoformat()})
    rec = run(store, p)
    assert [t["legs"][0]["right"] for t in rec["_trades"]] == ["C"] and rec["_trades"][0]["pnl"] < -1
    assert skipped(rec)["the daily loss limit was reached"]["count"] == 1  # the put's 12:00 entry, another engine strategy


# ----------------------------------------------------------------------------- costs
def test_costs_change_the_cash_by_exactly_what_the_plan_says_on_prints(store):
    costs = {"commission_per_contract": 0.65, "slippage_percent": 3, "slippage_dollars": 0.05}
    a = run(store, plan(period={"start": "2024-03-25", "end": "2024-03-25"}))["_trades"][0]
    rec = run(store, plan(costs=costs, size={"type": "contracts", "value": 2}, period={"start": "2024-03-25", "end": "2024-03-25"}))
    b = rec["_trades"][0]
    ins, out = 0.96 * 1.03 + 0.05, 0.51 * 0.97 - 0.05
    assert b["legs"][0]["entry_price"] == pytest.approx(ins) and b["legs"][0]["exit_price"] == pytest.approx(out)
    assert b["commissions"] == pytest.approx(4 * 0.65) and b["pnl"] == pytest.approx(2 * 100 * (out - ins) - 4 * 0.65)
    assert rec["figures"]["slippage"] == pytest.approx(2 * 100 * ((ins - 0.96) + (0.51 - out))) and rec["figures"]["commissions"] == pytest.approx(2.6)
    assert rec["figures"]["total_costs"] == pytest.approx(2 * a["pnl"] - b["pnl"])


def test_end_of_day_quotes_fill_at_the_ask_and_bid_made_worse_and_need_the_close(store):
    eod_quotes(store, size=1)  # one contract displayed: the plan says nothing about displayed size, so five are still filled
    legs = [{"id": "p", "side": "buy", "right": "put", "strike": {"type": "atm"}, "expiration": {"date": EOD_EXP.isoformat()}}]
    p = plan(legs, prices="end_of_day", entry={"at": ["close"], "max_open": 1}, exits={"time": "close", "sessions_later": 1}, size={"type": "contracts", "value": 5},
             costs={"commission_per_contract": 0.5, "slippage_percent": 2, "slippage_dollars": 0.03}, period={"start": "2024-03-25", "end": "2024-03-26"})
    rec = run(store, p)
    assert rec["prices"]["used"] == "end_of_day" and rec["_raw"]["config"]["pricing"]["mode"] == "historical"
    t = rec["_trades"][0]
    l = t["legs"][0]
    mid0, mid1 = round(0.1 * (EOD_EXP - DAYS[0]).days, 2), round(0.1 * (EOD_EXP - DAYS[1]).days, 2)
    assert t["units"] == 5 and t["entry_time"][11:16] == "16:00" and t["exit_time"][:16] == f"{DAYS[1].isoformat()}T16:00"
    assert l["entry_price"] == pytest.approx((mid0 + 0.05) * 1.02 + 0.03) and l["exit_price"] == pytest.approx((mid1 - 0.05) * 0.98 - 0.03)
    with pytest.raises(PlanError, match="close"):
        B.compile(plan(legs, prices="end_of_day"), [], store)


# ----------------------------------------------------------------------------- the configuration read back
def _compiled(store):
    p = plan([{"id": "sp", "side": "sell", "right": "put", "strike": {"type": "delta", "delta": 0.3}, "expiration": {"days": 1}},
              {"id": "lp", "side": "buy", "right": "put", "quantity": 2, "strike": {"type": "from_leg", "leg": "sp", "points": -5}, "expiration": {"days": 1}}],
             entry={"at": ["10:00"]}, exits={"profit_target": {"percent": 50}, "stop_loss": {"multiple": 2}, "underlying_down": 1, "time": "15:55"},
             size={"type": "risk_dollars", "value": 1000}, costs={"commission_per_contract": 0.7, "slippage_percent": 3})
    mo = B.moments(p, store)["moments"]
    return p, mo, B.compile(p, mo, store)


def test_a_compiled_configuration_reads_back_as_the_plan(store):
    p, mo, cfg = _compiled(store)
    assert B.read_back(p, cfg, mo) == []
    s = cfg["strategies"][0]
    assert s["exits"]["profit_target"] == {"enabled": True, "mode": "pct", "value": 50.0} and s["exits"]["stop_loss"]["value"] == pytest.approx(100.0)
    assert s["exits"]["time_exit"] == {"enabled": True, "time": "15:55", "dte_lte": None} and s["sizing"]["max_contracts"] == B.MAX_UNITS
    assert cfg["execution"]["signal_interval_minutes"] == 1 and cfg["execution"]["max_fill_delay_minutes"] == 0 and cfg["execution"]["early_assignment"] is False


def _leg0(c):
    return c["strategies"][0]["legs"][0]


@pytest.mark.parametrize("what,change,path", [
    ("side", lambda c: _leg0(c).update(side="buy"), "legs[0].side"),
    ("right", lambda c: _leg0(c).update(right="C"), "legs[0].right"),
    ("quantity", lambda c: c["strategies"][0]["legs"][1].update(quantity=1), "legs[1].quantity"),
    ("strike rule", lambda c: _leg0(c)["strike"].update(value=0.25), "legs[0].strike"),
    ("strike method", lambda c: c["strategies"][0]["legs"][1]["strike"].update(unit="strikes"), "legs[1].strike"),
    ("expiration", lambda c: _leg0(c).update(dte=2), "legs[0].expiration"),
    ("pick", lambda c: _leg0(c).update(dte_mode="nearest"), "legs[0].expiration"),
    ("profit target", lambda c: c["strategies"][0]["exits"]["profit_target"].update(value=40), "exits.profit_target"),
    ("stop", lambda c: c["strategies"][0]["exits"]["stop_loss"].update(enabled=False), "exits.stop_loss"),
    ("underlying exit", lambda c: c["strategies"][0]["exits"]["custom"]["children"][0]["params"].update(expr="position.underlying_move_pct <= -2.0"), "exits"),
    # V11, after the evaluation: only the compiler's own form of an exit is accepted. The comparison under "not", or joined to
    # a different comparison, is a different exit; the comparison joined to itself means the same, and it is refused as well
    ("underlying exit negated", lambda c: c["strategies"][0]["exits"]["custom"]["children"][0]["params"].update(expr="not position.underlying_move_pct <= -1.0"), "exits"),
    ("underlying exit joined to another", lambda c: c["strategies"][0]["exits"]["custom"]["children"][0]["params"].update(
        expr="position.underlying_move_pct <= -1.0 and position.underlying_move_pct <= -2.0"), "exits"),
    ("underlying exit joined to itself", lambda c: c["strategies"][0]["exits"]["custom"]["children"][0]["params"].update(
        expr="position.underlying_move_pct <= -1.0 and position.underlying_move_pct <= -1.0"), "exits"),
    ("time exit", lambda c: c["strategies"][0]["exits"]["time_exit"].update(time="15:50"), "exits.time"),
    ("size", lambda c: c["strategies"][0]["sizing"].update(dollars=900), "size.value"),
    ("size cap", lambda c: c["strategies"][0]["sizing"].update(max_contracts=100), "size"),
    ("commission", lambda c: c["execution"].update(commission_per_contract=0.65), "costs.commission_per_contract"),
    ("slippage", lambda c: c["execution"].update(trade_bar_slippage_pct=3), "costs.slippage_percent"),
    ("moment dropped", lambda c: c["strategies"][0]["entry"]["conditions"]["children"][0]["params"]["moments"].pop(DAYS[3].isoformat()), "entry"),
    ("moment moved", lambda c: c["strategies"][0]["entry"]["conditions"]["children"][0]["params"]["moments"].update({DAYS[3].isoformat(): [630]}), "entry"),
    ("entry limit", lambda c: c["strategies"][0]["entry"].update(max_entries_per_day=0 + 1, cooldown_minutes=5), "strategies[0].entry"),
    ("price source", lambda c: c["pricing"].update(mode="historical"), "prices"),
    ("account", lambda c: c["capital"].update(initial_capital=50_000), "account.capital"),
    ("exact strikes", lambda c: c["execution"].update(exact_strike_offsets=False), "execution"),
])
def test_the_read_back_catches_a_corrupted_configuration(store, what, change, path):
    p, mo, cfg = _compiled(store)
    bad = copy.deepcopy(cfg)
    change(bad)
    diffs = B.read_back(p, bad, mo)
    assert any(d["path"] == path for d in diffs), (what, diffs)


def _underlying_exit(c: dict) -> dict:
    [leaf] = [ch for ch in c["strategies"][0]["exits"]["custom"]["children"] if ch["params"]["label"] == "underlying_down"]
    return leaf["params"]


@pytest.mark.parametrize("depth", [60, 1000, 3000])
def test_the_read_back_reports_an_exit_too_deeply_nested_to_read_and_does_not_crash(store, depth):
    """V11, after the evaluation: an exit with a thousand "not" took the read-back's walk past Python's recursion limit, and
    the read-back raised RecursionError instead of naming a difference."""
    p, mo, cfg = _compiled(store)
    bad = copy.deepcopy(cfg)
    _underlying_exit(bad)["expr"] = "not " * depth + "position.underlying_move_pct <= -1.0"
    diffs = B.read_back(p, bad, mo)
    assert [d["path"] for d in diffs] == ["exits", "exits"], diffs
    assert "an engine exit expression cannot be read" in diffs[0]["message"] and len(diffs[0]["message"]) < 400, diffs[0]["message"]
    assert "underlying_down" not in diffs[1]["message"].split("; the plan's exits are")[0]  # the exit is missing, not read as something


def test_the_read_back_writes_every_digit_of_a_number_that_differs_in_the_seventh(store):
    """V11, after the evaluation: the numbers of a read-back difference were written with six significant digits, so an engine
    exit at -1.0000001 and the plan's at -1 read the same."""
    p, mo, cfg = _compiled(store)
    bad = copy.deepcopy(cfg)
    _underlying_exit(bad)["expr"] = "position.underlying_move_pct <= -1.0000001"
    [d] = B.read_back(p, bad, mo)
    engine, plan_ = d["message"].split("; the plan's exits are ")
    assert "position.underlying_move_pct <= -1.0000001" in engine and "position.underlying_move_pct <= -1'" in plan_, d["message"]
    bad = copy.deepcopy(cfg)
    bad["strategies"][0]["exits"]["profit_target"]["value"] = 50.0000001
    [d] = B.read_back(p, bad, mo)
    assert d["path"] == "exits.profit_target" and "pct 50.0000001;" in d["message"] and "says 50%" in d["message"], d["message"]
    assert B._num(1.2345679) != B._num(1.2345678) and B._num(960.0) == "960" and B._num(-0.5) == "-0.5"


@pytest.mark.parametrize("path,change,said", [
    ("costs.commission_per_contract", lambda c: c["execution"].update(commission_per_contract=0.70000001), "charges 0.70000001 + 0"),
    ("costs.slippage_percent", lambda c: c["execution"].update(extra_slippage_pct=3.0000001), "makes fills 3.0000001%"),
    ("costs.slippage_dollars", lambda c: c["execution"].update(slippage_per_contract=0.01000001), "adds $0.01000001 a share"),
    ("account.capital", lambda c: c["capital"].update(initial_capital=c["capital"]["initial_capital"] + 1e-5), "starts with 100000.00001;"),
    ("size.value", lambda c: c["strategies"][0]["sizing"].update(dollars=1000.0000001), "sizes by $1000.0000001;"),
    ("legs[0].strike", lambda c: c["strategies"][0]["legs"][0]["strike"].update(value=0.30000001), "by delta 0.30000001 ("),
])
def test_every_kind_of_read_back_message_writes_every_digit(store, path, change, said):
    """V11, after the evaluation: the strike, costs, slippage, capital and size messages write a number with every digit
    (_num), as the exit messages do; six significant digits wrote each of these engine values as the plan's."""
    p, mo, cfg = _compiled(store)
    assert p.account.capital == 100000
    bad = copy.deepcopy(cfg)
    change(bad)
    diffs = B.read_back(p, bad, mo)
    assert [d["path"] for d in diffs] == [path] and said in diffs[0]["message"], diffs


def test_a_long_flat_exit_expression_gives_a_short_message_quickly(store):
    """V11, after the evaluation: only the message of an exit that cannot be read was cut short. An exit of thousands of
    comparisons joined by "or" (flat, so within the depth limit) was written out whole: megabytes for a long one."""
    import time
    p, mo, cfg = _compiled(store)
    bad = copy.deepcopy(cfg)
    _underlying_exit(bad)["expr"] = " or ".join(["position.underlying_move_pct <= -1.0000001"] * 20000)
    t0 = time.monotonic()
    [d] = B.read_back(p, bad, mo)
    assert time.monotonic() - t0 < 10
    assert d["path"] == "exits" and len(d["message"]) < 1500 and "characters)" in d["message"], len(d["message"])


def test_a_difference_found_by_the_read_back_stops_the_run(store, monkeypatch):
    real = B.compile

    def broken(plan_, moments_, store_=None):
        cfg = real(plan_, moments_, store_)
        cfg["strategies"][0]["legs"][0]["side"] = "sell"
        return cfg
    monkeypatch.setattr(B, "compile", broken)
    with pytest.raises(B.CompileDefect, match="side"):
        run(store, plan(period={"start": "2024-03-25", "end": "2024-03-25"}))


# ----------------------------------------------------------------------------- the record
def test_the_record_and_its_chart(store):
    import json
    rec = run(store, plan(entry={"at": ["10:00"], "max_open": 1}))
    json.dumps(rec, allow_nan=False)  # stored and sent between processes as it is
    for k in ("kind", "plan", "reading", "parts", "assumptions", "conventions", "status", "headline", "prices", "period", "entries", "figures", "notes", "check",
              "seconds", "_trades", "_raw"):
        assert k in rec, k
    f = rec["figures"]
    for k in ("trades", "winners", "losers", "win_rate_percent", "net_pnl", "average_pnl", "median_pnl", "best_pnl", "worst_pnl", "average_winner", "average_loser",
              "profit_factor", "average_pnl_interval_95", "t_stat", "p_value", "total_costs", "commissions", "slippage", "return_percent", "max_drawdown_dollars",
              "max_drawdown_percent", "largest_max_loss", "largest_realized_loss", "average_units", "exit_reasons", "days_to_expiration_used", "underlying_change_percent"):
        assert k in f, k
    assert f["trades"] == f["winners"] + f["losers"] and f["net_pnl"] == pytest.approx(sum(t["pnl"] for t in rec["_trades"]))
    assert f["underlying_change_percent"] == pytest.approx(0.0) and any(n.startswith("Only 9 trades") for n in rec["notes"])
    c = B.chart({**rec, "result_id": "abc"})
    assert c["chart"] == "lines" and c["unit"] == "$" and c["trades"] == 9 and c["series"][0]["values"][-1] == pytest.approx(f["net_pnl"], abs=0.01)
    assert B.chart({"_trades": [], "status": "empty"})["chart"] == "none"


def test_the_audit_figures_must_equal_the_records(store):
    def disagreeing(plan_, trades, moments, store=None, prices="intraday"):
        return {"ok": True, "checks": [], "trades": {t["id"]: {"pnl": t["pnl"]} for t in trades}, "summary": {"trades": len(trades), "net_pnl": 12345.0}}
    rec = run(store, plan(period={"start": "2024-03-25", "end": "2024-03-26"}), auditor=disagreeing)
    assert rec["status"] == "withheld" and rec["figures"] == {} and rec["unconfirmed_figures"]["trades"] == 2
    assert rec["_trades"][0]["audit"] == {"pnl": rec["_trades"][0]["pnl"]}


def test_the_cash_to_open_and_to_close_a_unit_is_a_figure_and_the_audit_adds_it_up_too(store):
    """A trader's "average debit" and "average payout": the cash paid or received for ONE unit, all legs together, at the
    fills. And what 100 shares simply held over the same sessions did, for the comparison a covered-call question asks for."""
    pytest.importorskip("strata.plan.audit")
    from strata.plan import audit as A
    p = plan(period={"start": "2024-03-25", "end": "2024-03-26"})  # buys the at-the-money call at 10:00 (0.96), sells it at 15:55; no costs
    rec = B.run(p, store)
    assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
    f, ts = rec["figures"], rec["_trades"]
    assert len(ts) == 2 and all(t["units"] == 1 for t in ts)
    assert f["average_entry_cash_per_unit"] == pytest.approx(-96.0)  # a debit: negative
    # 15:55 on the flat day: 0.51; on the day the underlying jumped to 506: 6.51
    assert f["average_exit_cash_per_unit"] == pytest.approx((51.0 + 651.0) / 2)
    assert f["average_pnl"] == pytest.approx(f["average_entry_cash_per_unit"] + f["average_exit_cash_per_unit"])
    assert (f["underlying_first_close"], f["underlying_last_close"]) == (500.0, 506.0)
    assert f["underlying_change_percent"] == pytest.approx(1.2) and f["underlying_change_per_100_shares"] == pytest.approx(600.0)
    # the audit adds the legs' fills up itself: a record whose figure is not what the legs say is withheld
    def off(plan_, trades, moments, store=None, prices="intraday"):
        out = A.audit(plan_, trades, moments, store=store, prices=prices)
        assert out["summary"]["average_entry_cash_per_unit"] == pytest.approx(-96.0)
        out["summary"]["average_entry_cash_per_unit"] -= 5
        return out
    rec = B.run(p, store, auditor=off)
    bad = [c for c in rec["check"]["checks"] if not c["ok"]]
    assert rec["status"] == "withheld" and len(bad) == 1 and "average_entry_cash_per_unit" in bad[0]["detail"]


def test_describe_data_lists_the_option_prices_a_backtest_reads_and_no_other(store, tmp_path, monkeypatch):
    """The listing and the backtest ask one function which dataset holds the option prices. A store whose only quotes are not
    end-of-day ones (a demonstration instrument's 15-minute quotes) was listed as having "end-of-day quotes", and the backtest
    then refused it for having none and sent the model back to the listing."""
    from strata.plan import toolkit as T
    from strata.plan.worker import Inline
    eod_quotes(store)

    def options():
        tk = T.Toolkit(store=store, results=tmp_path / "plan_results", runner=Inline(store.root))
        return next(i for i in tk.tool_describe_data()["instruments"] if i["symbol"] == "SPY")["options"]
    o = options()
    for mode, label in (("intraday", "intraday_trades"), ("end_of_day", "end_of_day_quotes")):
        days = B.option_sessions(store, "SPY", mode)[1]
        assert days and (o[label]["first"], o[label]["last"], o[label]["sessions"]) == (str(days[0]), str(days[-1]), len(days))
    real = type(store).option_dataset

    def no_eod(self, sym, obs="quote", provider=None, res=None):  # the quotes exist, but not as an end-of-day dataset
        return None if (obs == "quote" and res == "EOD") else real(self, sym, obs, provider, res)
    monkeypatch.setattr(type(store), "option_dataset", no_eod)
    assert "end_of_day_quotes" not in options() and "intraday_trades" in options()
    far = [{"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 30}}]
    out = B.scope(plan(far, entry={"at": ["close"], "max_open": 2}, exits={"hold_to_expiration": True}), store)
    assert out and "No end-of-day option quotes are stored for SPY" in out[0]["message"] and "cannot be tested on SPY as asked" in out[0]["message"]


def test_a_time_before_the_open_with_no_zone_is_sent_back_with_the_zone_rule_not_as_premarket():
    early = V.check(plan(entry={"at": ["07:00"]}))
    assert early and "premarket and after-hours prices are not stored" in early[0].message and '{"clock": "07:00", "zone": "America/Los_Angeles"}' in early[0].message
    assert "say in `assumptions` that it was taken as Pacific time" in early[0].message  # the only mainland zone with 07:00 in the session
    eight = V.check(plan(entry={"at": ["08:00"]}))  # inside the session in two mainland zones: ask, the Pacific form is not THE answer
    assert eight and "ask the user which zone they meant" in eight[0].message and '"zone": "America/Los_Angeles"}' not in eight[0].message
    late = V.check(plan(entry={"at": ["17:00"]}))
    assert late and "premarket and after-hours prices are not stored" in late[0].message and "zone" not in late[0].message


def test_a_loss_on_the_first_day_is_a_drawdown_from_the_starting_capital_and_the_audit_recomputes_it(store):
    """The first trade loses $45 (bought at 0.96, sold at 0.51), the second gains: the account fell $45 from where it started.
    A peak that began at the first day's close reported 0."""
    pytest.importorskip("strata.plan.audit")
    from strata.plan import audit as A
    p = plan(period={"start": "2024-03-25", "end": "2024-03-26"})
    rec = B.run(p, store)
    assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
    f = rec["figures"]
    assert [round(t["pnl"], 2) for t in rec["_trades"]] == [-45.0, 555.0]
    assert f["max_drawdown_dollars"] == pytest.approx(45.0) and f["max_drawdown_percent"] == pytest.approx(0.045)
    assert B._drawdown([("2024-03-25", 99955.0), ("2024-03-26", 100510.0)]) == (0.0, 0.0)  # what it said without the starting capital
    assert B._drawdown([("2024-03-25", 99955.0), ("2024-03-26", 100510.0)], 100000.0) == (pytest.approx(45.0), pytest.approx(0.045))
    seen = {}

    def off(plan_, trades, moments, store=None, prices="intraday"):
        out = A.audit(plan_, trades, moments, store=store, prices=prices)
        seen.update(out["summary"])
        out["summary"]["max_drawdown_dollars"] += 10
        return out
    rec = B.run(p, store, auditor=off)
    bad = [c for c in rec["check"]["checks"] if not c["ok"]]
    assert seen["max_drawdown_dollars"] == pytest.approx(45.0) and seen["max_drawdown_percent"] == pytest.approx(0.045)
    assert rec["status"] == "withheld" and len(bad) == 1 and "max_drawdown_dollars" in bad[0]["detail"]


def test_the_cost_figures_are_recomputed_by_the_audit_and_a_difference_withholds(store):
    """"After $X of costs" is a figure like any other: the audit works the commissions out from the plan's rate and the slippage
    from each fill against the price it was taken from, and a record that says otherwise is withheld."""
    pytest.importorskip("strata.plan.audit")
    from strata.plan import audit as A
    p = plan(period={"start": "2024-03-25", "end": "2024-03-26"}, costs={"commission_per_contract": 0.65, "slippage_percent": 2})
    rec = B.run(p, store)
    assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
    f = rec["figures"]
    assert f["commissions"] == pytest.approx(4 * 0.65) and f["slippage"] > 0 and f["total_costs"] == pytest.approx(f["commissions"] + f["slippage"])
    seen = {}

    def off(plan_, trades, moments, store=None, prices="intraday"):
        out = A.audit(plan_, trades, moments, store=store, prices=prices)
        seen.update(out["summary"])
        out["summary"]["slippage_recomputed"] += 1.0
        return out
    rec = B.run(p, store, auditor=off)
    bad = [c for c in rec["check"]["checks"] if not c["ok"]]
    assert seen["slippage_recomputed"] == pytest.approx(f["slippage"]) and seen["commissions_recomputed"] == pytest.approx(f["commissions"])
    assert rec["status"] == "withheld" and len(bad) == 1 and "slippage" in bad[0]["detail"]


def test_with_the_independent_audit(store):
    pytest.importorskip("strata.plan.audit")
    rec = B.run(plan(period={"start": "2024-03-25", "end": "2024-03-28"}), store)
    names = [c["name"] for c in rec["check"]["checks"]]
    assert len(names) > 6 and rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]


def test_a_covered_call_sells_its_shares_when_the_call_is_settled(store):
    """The shares of a position are bought and sold with its options. Held to expiration, the call is settled against the
    official close and the shares are sold at that same close: the position ends there and the next one can be opened, instead
    of the shares living on until the stored prices end (which made one trade of the whole period, and a withheld result)."""
    pytest.importorskip("strata.plan.audit")
    sold = {"id": "c", "side": "sell", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 1}}
    p = plan([sold], shares=100, entry={"at": ["10:00"], "max_open": 1}, exits={"hold_to_expiration": True}, period={"start": "2024-03-25", "end": "2024-03-28"})
    assert "its shares are sold at that close" in B.render.sentence(p)
    rec = B.run(p, store)
    assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
    t = by_day(rec)
    assert sorted(t) == ["2024-03-25", "2024-03-27"] and rec["figures"]["exit_reasons"] == {"expiration": 2}
    first, second = t["2024-03-25"], t["2024-03-27"]
    legs = {l["id"]: l for l in first["legs"]}
    # entered at 10:00 with the underlying at 500: the call sold at its print, 100 shares bought at 500; the underlying closes
    # the expiration day (the session it jumps) at 506, so the call costs 6.00 to settle and the shares are sold at 506
    premium = option_price(DAYS[0], 600, 500, "C", DAYS[1])
    assert legs["c"]["exit_reason"] == "cash_settled" and legs["c"]["exit_price"] == pytest.approx(6.0) and legs["c"]["entry_price"] == pytest.approx(premium)
    assert legs[B.SHARES]["entry_price"] == pytest.approx(500.0) and legs[B.SHARES]["exit_price"] == pytest.approx(506.0) and legs[B.SHARES]["exit_reason"] == "expiration"
    assert first["exit_time"].startswith(f"{DAYS[1].isoformat()}T16:00") and first["pnl"] == pytest.approx((premium - 6.0) * 100 + 600.0)
    # the second call expires worthless with the underlying back at 500: the premium is kept and the shares come out flat
    legs = {l["id"]: l for l in second["legs"]}
    assert legs["c"]["exit_reason"] == "expired_worthless" and legs[B.SHARES]["exit_price"] == pytest.approx(500.0)
    assert second["pnl"] == pytest.approx(option_price(DAYS[2], 600, 500, "C", DAYS[3]) * 100)
    assert skipped(rec)["a position was already open (the plan allows 1 at a time)"]["examples"] == ["2024-03-26"]
    assert rec["entries"]["trades"] + sum(s["count"] for s in rec["entries"]["skipped"]) == rec["entries"]["moments"] == 4
    assert any("closed at that same official close" in n for n in rec["notes"])
    # the engine's own default is unchanged: without the plan's option the shares stay until the data ends
    cfg = copy.deepcopy(rec["_raw"]["config"])
    assert cfg["execution"]["stock_ends_with_options"] is True
    cfg["execution"]["stock_ends_with_options"] = False
    assert [d["path"] for d in B.read_back(p, cfg)] == ["exits"]


def test_an_exit_at_the_close_of_a_short_session_is_an_expiration_like_on_any_other_day(tmp_path):
    """"Close it at the close" of the day an option expires is its expiration: it is settled against the official close. On a
    session that closes at 13:00 the engine used to SELL such an option at the close instead (its rule for a clock exit that a
    short session cuts off), at a price of zero, while on every other day it let the option expire. The audit then found a
    sale at 0.00 where the last recorded trade was 0.01 and withheld the whole backtest (seen on a same-day put spread held
    to the close: three sessions of 694)."""
    pytest.importorskip("strata.plan.audit")
    full, short = date(2024, 11, 27), date(2024, 11, 29)  # the Friday after Thanksgiving closes at 13:00
    assert cal.session_minutes(short) == 210 and cal.session_minutes(full) == 390
    st = MarketStore(tmp_path / "market")
    st.upsert_symbol(SymbolMeta(symbol="SPY", kind="etf", multiplier=100.0))
    write_minutes(st, "SPY", [date(2024, 11, 26), full, short], lambda d, i: 500.0)
    rows, index = [], []
    for d in (full, short):
        close = 570 + cal.session_minutes(d)
        for k in (495.0, 500.0, 505.0):
            for r in ("C", "P"):
                occ = SRC.occ_symbol("SPY", d, r, k)
                for m, tv in ((600, 0.80), (close - 1, 0.01), (close, 0.01)):  # still trading at a cent in the last minutes
                    px = round(max(0.0, 500 - k if r == "P" else k - 500) * 0 + (max(0.0, k - 500) if r == "P" else max(0.0, 500 - k)) + tv, 2)
                    rows.append({"ts": datetime.fromtimestamp(et_epoch(d, f"{(m - 1) // 60:02d}:{(m - 1) % 60:02d}"), tz=timezone.utc), "occ": occ, "expiration": d,
                                 "strike": k, "right": r, "open": px, "high": px, "low": px, "close": px, "volume": 10})
                index.append({"date": d, "occ": occ, "expiration": d, "strike": k, "right": r, "bars": 3, "status": "ok", "pages": 1})
    st.write_option_bars("SPY", "testfeed", pl.DataFrame(rows).with_columns(pl.col("ts").cast(pl.Datetime("us", "UTC"))), index)
    p = plan([PUT], exits={"time": "close"}, costs={"commission_per_contract": 0.7, "slippage_percent": 3}, period={"start": full.isoformat(), "end": short.isoformat()})
    rec = B.run(p, st)
    assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
    t = by_day(rec)
    assert sorted(t) == [full.isoformat(), short.isoformat()]
    for d in (full, short):
        leg = t[d.isoformat()]["legs"][0]
        assert t[d.isoformat()]["exit_reason"] == "expiration" and leg["exit_reason"] == "expired_worthless" and leg["exit_price"] == 0.0
        assert t[d.isoformat()]["pnl"] == pytest.approx(-(0.80 * 1.03) * 100 - 0.7)  # the premium with its slippage and one commission: nothing is paid to expire
    assert t[short.isoformat()]["exit_time"].startswith(f"{short.isoformat()}T13:00")
    # the engine's own rule for a short session is unchanged unless the plan's option is set
    cfg = copy.deepcopy(rec["_raw"]["config"])
    assert cfg["execution"]["expiring_legs_settle_at_close"] is True
    cfg["execution"]["expiring_legs_settle_at_close"] = False
    assert [d["path"] for d in B.read_back(p, cfg)] == ["exits"]


def test_a_session_chain_is_freed_as_soon_as_the_engine_lets_go_of_it(store):
    """A chain of option prices for one session is several hundred MB when built from trade bars. It used to hold objects that
    pointed back at it, so letting go of it did not free it until Python's cycle collector ran: a run over 700 sessions grew
    past 4 GB and was stopped by the worker's memory limit (the overnight example of the guide)."""
    import gc
    import weakref

    from strata.engine.market import DayChain
    eod_quotes(store)
    df = store.read_option_day("SPY", DAYS[0], "quote")
    gc.disable()
    try:
        ch = DayChain(df)
        assert float(ch.delta[0]) == pytest.approx(float(df["delta"][0])) and len(ch.iv) == df.height  # the lazy columns still read
        ref = weakref.ref(ch)
        del ch
        assert ref() is None, "the chain is still alive after its last reference went: something it holds points back at it"
    finally:
        gc.enable()


def test_the_audit_keeps_only_a_few_sessions_of_stored_prices_in_memory(store, monkeypatch):
    """One audit holds PRINTS_KEPT sessions of one expiration, and all audits of a process together (`KEPT`) at most a number of bytes."""
    from strata.plan import audit as A
    monkeypatch.setattr(A, "PRINTS_KEPT", 3)
    one = A._Data(store, "SPY", "intraday").prints(DAYS[0], DAYS[0]).nbytes
    monkeypatch.setattr(A, "KEPT", A._Kept(int(one * 2.5)))
    data = A._Data(store, "SPY", "intraday")
    for d in DAYS:
        assert data.prints(d, d) is not None and 0 < A.KEPT.bytes <= A.KEPT.limit
    assert list(data._day) == [(d, d) for d in DAYS[-3:]] and len(A.KEPT.kept) < len(DAYS)
    assert data.prints(DAYS[-3], DAYS[-3]) is not None and list(data._day)[-1] == (DAYS[-3], DAYS[-3])  # asked for again: not the next to go
    assert data.price(DAYS[0], DAYS[0], 500.0, "C", 600) == pytest.approx(option_price(DAYS[0], 600, 500, "C", DAYS[0]))  # a dropped session is read again


def test_the_settlement_note_says_how_the_shares_were_closed_trade_by_trade():
    """The note said "The shares of a position whose options were settled were closed at that same official close" for every
    plan with shares; on a covered call closed by a time exit at the close (or one decided at 15:58 and finished by the
    settlement) the shares were sold at the underlying's price at 16:00, which differs from the official close."""
    sold = {"id": "c", "side": "sell", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 0}}

    def trade(stock_reason, day):
        return {"entry_date": day, "legs": [{"id": "c", "kind": "option", "exit_reason": "expired_worthless"},
                                            {"id": B.SHARES, "kind": "stock", "exit_reason": stock_reason}]}
    p = plan([sold], shares=100, exits={"time": "close"})
    note = B._settled_shares(p, [trade("time_exit", "2025-01-02"), trade("time_exit", "2025-01-03")])
    assert "In 2 of them the plan's exit sold the shares at the close at which the options were settled (for example the trade entered 2025-01-02)" in note
    assert "official close, by the settlement" not in note and "closed at that same official close" not in note
    hold = plan([sold], shares=100, exits={"hold_to_expiration": True})
    note = B._settled_shares(hold, [trade("expiration", "2025-01-02"), trade("time_exit", "2025-01-03")])
    assert "In 1 of them the shares were closed at that same official close, by the settlement." in note and "In 1 of them the plan's exit" in note
    assert B._settled_shares(plan([sold]), [trade("time_exit", "2025-01-02")]) == ""  # no shares in the plan: nothing to say
    # a trade with a leg left unsettled (sold by the exit) is not one whose options were settled
    t = trade("time_exit", "2025-01-02")
    t["legs"].insert(1, {"id": "d", "kind": "option", "exit_reason": "time_exit"})
    assert B._settled_shares(p, [t]) == ""
