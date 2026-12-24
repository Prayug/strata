"""V14, second round of repairs of the options engine, its independent check and the store of option prices. All prices are made up; every
expected figure is worked out by hand or by separate code in this file, never taken from the program."""
from __future__ import annotations

from datetime import date
from pathlib import Path

import polars as pl
import pytest

from strata.core import calendar as cal
from strata.data.store import MarketStore, minutes_to_daily
from strata.engine import engine as E
from strata.plan import backtest as B
from tests import fix_a_fixture as fx
from tests.helpers import et_epoch

COSTLESS = {"commission_per_contract": 0, "slippage_percent": 0}


def leg(strike="atm", right="call", side="buy", days=0, id="call", **kw) -> dict:
    return {"id": id, "side": side, "right": right, "strike": {"type": "atm"} if strike == "atm" else strike, "expiration": {"days": days} if isinstance(days, int) else days, **kw}


def trades_of(rec: dict) -> list[tuple]:
    """(session, strike of the first option, profit in dollars) of each trade."""
    return [(t["entry_time"][5:10], next(x["strike"] for x in t["legs"] if x.get("strike")), round(t["pnl"], 2)) for t in rec["_trades"]]


# ============================================================================ a split of the shares, with prices stored split-adjusted (Yahoo, Alpaca)
MON, TUE, WED, THU = (date(2024, 3, x) for x in (4, 5, 6, 7))


def split_store(tmp_path: Path) -> MarketStore:
    """An ETF that split 2 for 1 on Wednesday. It traded at about 100 before and about 51 after; the stored share prices are divided by the split
    since, as those providers deliver them: 50.00, 50.50, 51.00, 51.50 at the four opens, half a dollar higher at each close. Every same-day option
    costs its intrinsic value plus 0.40, in the shares of its day: strikes 45 to 110 before the split and 20 to 56 after it.

    By hand, the at-the-money call bought at 10:00 (0.037 of the day's half dollar) and held to the close:
    Monday    100.07: the 100 call, 0.07 + 0.40 = 0.47, ends at 101.00 - 100 = 1.00: +53
    Tuesday   101.07: the 101 call, 0.47, ends at 102.00 - 101 = 1.00: +53
    Wednesday  51.04: the 51 call, 0.44, ends at 51.50 - 51 = 0.50: +6
    Thursday   51.54: the 52 call, 0.40, ends at 52.00: -40"""
    level = {MON: 50.0, TUE: 50.5, WED: 51.0, THU: 51.5}

    def spot(d, i):
        return round(level.get(d, 49.5) + 0.5 * max(i, 0) / 390, 4)
    prints = [(d, fx.hm(571 + i), k, "C", d, round(max(spot(d, i) * m - k, 0) + 0.40, 2))
              for d in level for m, strikes in [(2, range(45, 111)) if d < WED else (1, range(20, 57))] for i in range(cal.session_minutes(d)) for k in strikes]
    st = fx.build(tmp_path, list(level), spot, prints, symbol="TQQQ")
    for key in st.datasets("TQQQ", "underlying"):
        st.ensure_dataset(key.provider, "TQQQ", "underlying", key.obs, key.res, adjustment="split")
    st.write_corporate_actions("TQQQ", pl.DataFrame([{"ex_date": WED, "action": "split", "ratio": 2.0}]))
    return st


def ask_split(st: MarketStore, first: date, last: date, weekdays: list[str] | None = None) -> dict:
    return fx.run(st, fx.plan(symbol="TQQQ", period={"start": first.isoformat(), "end": last.isoformat()}, legs=[leg()], exits={"hold_to_expiration": True},
                              entry={"at": ["10:00"], **({"where": [{"type": "weekday", "days": weekdays}]} if weekdays else {})}), real_audit=True)


SPLIT_DAYS = [("03-04", 100.0, 53.0), ("03-05", 101.0, 53.0), ("03-06", 51.0, 6.0), ("03-07", 52.0, -40.0)]
SPLIT_SHAPES = {"the whole period": (MON, THU, None, [0, 1, 2, 3]), "no entry on the day of the split": (MON, THU, ["mon", "tue", "thu"], [0, 1, 3]),
                "it begins on the day of the split": (WED, THU, None, [2, 3]), "it begins after the split": (THU, THU, None, [3]), "it ends before the split": (MON, TUE, None, [0, 1])}


@pytest.fixture(scope="module")
def after_a_split(tmp_path_factory):
    return split_store(tmp_path_factory.mktemp("split"))


@pytest.mark.parametrize("plain", ["", "1"], ids=["fast", "plain loop"])
@pytest.mark.parametrize("shape", list(SPLIT_SHAPES))
def test_a_period_around_a_split_is_answered_with_the_strikes_of_each_day(after_a_split, monkeypatch, shape, plain):
    """The strikes and option prices are written in the shares of their day, the stored share prices in today's: engine and check both allow for that."""
    monkeypatch.setenv("STRATA_ENGINE_PLAIN_LOOP", plain) if plain else monkeypatch.delenv("STRATA_ENGINE_PLAIN_LOOP", raising=False)
    first, last, weekdays, which = SPLIT_SHAPES[shape]
    rec = ask_split(after_a_split, first, last, weekdays)
    assert (rec["status"], trades_of(rec)) == ("confirmed", [SPLIT_DAYS[k] for k in which]), [c for c in rec["check"]["checks"] if not c["ok"]]


def test_the_same_question_about_a_split_has_the_same_answer_every_time(after_a_split):
    """One program answers one question after the other, and keeps the share prices it has read."""
    E.SERIES.clear()
    answers = [trades_of(ask_split(after_a_split, MON, THU, days)) for days in (None, None, ["mon", "tue", "thu"], None)]
    assert answers == [SPLIT_DAYS, SPLIT_DAYS, [SPLIT_DAYS[k] for k in (0, 1, 3)], SPLIT_DAYS]


# ============================================================================ a minute in which the share did not trade, and the option did
FIVE = cal.trading_days(date(2024, 3, 4), date(2024, 3, 8))
WEDNESDAY, THURSDAY = FIVE[2], FIVE[3]


def without_minutes(st: MarketStore, days: list[date], price: float, missing: set[tuple[date, str]], symbol: str = "SPY") -> None:
    """One-minute prices of a share that stands still, without the bars that end at `missing` (session, "HH:MM")."""
    rows = [(et_epoch(d, fx.hm(570 + i)), price, price, price, price, 1000.0) for d in days for i in range(cal.session_minutes(d)) if (d, fx.hm(571 + i)) not in missing]
    df = pl.DataFrame(rows, schema=["ts", "open", "high", "low", "close", "volume"], orient="row").with_columns(
        pl.from_epoch("ts", time_unit="s").dt.replace_time_zone("UTC").cast(pl.Datetime("us", "UTC")))
    st.write_minutes(symbol, df)
    st.write_daily(symbol, minutes_to_daily(df))


def gap_store(tmp_path: Path, monkeypatch, missing: set[tuple[date, str]], quiet: dict | None = None) -> MarketStore:
    """The share stands at 500.11 on five sessions. Every same-day option costs 1.00 each minute; on Wednesday 1.50 at 11:00 alone and 1.10 from 11:40
    on, on Thursday 0.45 at 11:00 alone. `quiet`: {session: (from, to)}, the minutes in which no option trades."""
    def price(d, m):
        return 1.50 if (d, m) == (WEDNESDAY, 660) else 0.45 if (d, m) == (THURSDAY, 660) else 1.10 if d == WEDNESDAY and m >= 700 else 1.00
    silent = {d: range(fx.mk(a), fx.mk(b) + 1) for d, (a, b) in (quiet or {}).items()}
    prints = [(d, fx.hm(m), k, r, d, price(d, m)) for d in FIVE for m in range(571, 961) if m not in silent.get(d, ()) for k in range(497, 504) for r in "CP"]
    monkeypatch.setattr(fx, "write_minutes", lambda st, sym, days, spot: without_minutes(st, days, 500.11, missing, sym))
    return fx.build(tmp_path, FIVE, None, prints)


def ask_gap(st: MarketStore, **kw) -> dict:
    d = {"period": {"start": FIVE[0].isoformat(), "end": FIVE[-1].isoformat()}, "legs": [leg()], "entry": {"at": ["10:00"]}}
    return fx.run(st, fx.plan(**{**d, **kw}), real_audit=True)


def one(rec: dict, day: date) -> tuple:
    """(minute of the entry, minute of the exit, how it ended, profit) of the trade of a session."""
    t = next(t for t in rec["_trades"] if t["entry_time"].startswith(day.isoformat()))
    return t["entry_time"][11:16], t["exit_time"][11:16], t["exit_reason"], round(t["pnl"], 2)


@pytest.fixture(params=["", "1"], ids=["fast", "plain loop"])
def each_path(request, monkeypatch):
    monkeypatch.setenv("STRATA_ENGINE_PLAIN_LOOP", request.param) if request.param else monkeypatch.delenv("STRATA_ENGINE_PLAIN_LOOP", raising=False)


@pytest.mark.parametrize("missing", [set(), {(WEDNESDAY, "11:00"), (THURSDAY, "11:00")}, {(WEDNESDAY, "11:00"), (WEDNESDAY, "10:59"), (THURSDAY, "11:00")}], ids=["every bar", "one bar absent", "two in a row"])
def test_a_target_or_stop_reached_while_the_share_did_not_trade_is_carried_out(tmp_path, monkeypatch, each_path, missing):
    """Target and stop at half of the 1.00 paid: 1.50 on Wednesday at 11:00 is the target met exactly, +50; 0.45 on Thursday at 11:00 is past the stop,
    -55; Monday, Tuesday and Friday end at 15:45 where they began."""
    rec = ask_gap(gap_store(tmp_path, monkeypatch, missing), exits={"time": "15:45", "profit_target": {"percent": 50}, "stop_loss": {"percent": 50}})
    assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
    assert (one(rec, WEDNESDAY), one(rec, THURSDAY)) == (("10:00", "11:00", "profit_target", 50.0), ("10:00", "11:00", "stop_loss", -55.0))
    assert round(rec["figures"]["net_pnl"], 2) == -5.00


def test_an_exit_some_minutes_after_the_entry_does_not_wait_for_the_share(tmp_path, monkeypatch, each_path):
    rec = ask_gap(gap_store(tmp_path, monkeypatch, {(WEDNESDAY, "11:00"), (THURSDAY, "11:00")}), exits={"after_minutes": 60})
    assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
    assert (one(rec, WEDNESDAY)[1::2], one(rec, THURSDAY)[1::2]) == (("11:00", 50.0), ("11:00", -55.0))


def test_a_delayed_exit_is_made_at_the_option_s_first_trade(tmp_path, monkeypatch, each_path):
    """On Wednesday no option trades from 15:38 to 15:46, so the 15:45 exit is made at 15:47, a minute in which the share has no bar."""
    rec = ask_gap(gap_store(tmp_path, monkeypatch, {(WEDNESDAY, "15:47")}, quiet={WEDNESDAY: ("15:38", "15:46")}), exits={"time": "15:45"})
    assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
    assert (one(rec, WEDNESDAY), round(rec["figures"]["net_pnl"], 2)) == (("10:00", "15:47", "time_exit", 10.0), 10.0)  # 1.00 to 1.10


def test_the_check_finds_a_target_met_exactly_that_was_not_carried_out(tmp_path, monkeypatch):
    """The check is not the engine: an engine that passes over the 11:00 minute sells on Wednesday at 15:45 for 1.10, +10. The option was worth exactly the
    target at 11:00, so that result is not confirmed."""
    monkeypatch.setattr(E.Backtester, "_signal_ticks", lambda self, d, a, b: {a + 60 * k for k in range((b - a) // 60 + 1) if (d, k) != (WEDNESDAY, 90)})
    rec = ask_gap(gap_store(tmp_path, monkeypatch, {(WEDNESDAY, "11:00")}), exits={"time": "15:45", "profit_target": {"percent": 50}})
    assert one(rec, WEDNESDAY) == ("10:00", "15:45", "time_exit", 10.0)
    assert (rec["status"], [c["name"] for c in rec["check"]["checks"] if not c["ok"]]) == ("withheld", ["missed_exits"])


@pytest.mark.parametrize("rule, at, profit", [("underlying_up", "11:00", 50.0), ("underlying_down", "12:00", -50.0)])
def test_an_exit_on_the_share_s_own_move_met_exactly_is_carried_out(tmp_path, each_path, rule, at, profit):
    """From 100.00 to 100.50 (at 11:00 alone) is half a percent, and so is 100.00 to 99.50 (at 12:00 alone). The call bought at 1.00 trades at 1.50 and at
    0.50 in those minutes and at 1.00 in every other."""
    prints = [(MON, fx.hm(m), k, "C", MON, {660: 1.50, 720: 0.50}.get(m, 1.00)) for m in range(571, 961) for k in range(97, 104)]
    st = fx.build(tmp_path, [MON], lambda d, i: {660: 100.50, 720: 99.50}.get(571 + i, 100.00), prints)
    rec = fx.run(st, fx.plan(period={"start": MON.isoformat(), "end": MON.isoformat()}, legs=[leg()], entry={"at": ["10:00"]}, exits={"time": "15:45", rule: 0.5}), real_audit=True)
    assert rec["status"] == "confirmed", [c for c in rec["check"]["checks"] if not c["ok"]]
    assert one(rec, MON)[1::2] == (at, profit)
