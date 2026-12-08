"""V11, after the evaluation: a clock exit whose time EQUALS the session's close.

On the stored SPY history a same-day call bought at 10:00 with a time exit at 13:00 was, on the seven sessions that close at
13:00, not sold: the exit fired at the closing instant, no leg could be traded there, the call expired in the money and was
exercised into 100 shares that were sold at the next open. An exit time LATER than the close (14:00) was already sold at
the close. These tests hold the equal case to the same rule, on an early close and on a regular 16:00 close, and do the
same for the days-to-expiration exit and the maximum hold, which had the same defect.

The store is written here: SPY minute bars, flat at 500 until 12:00 and 505 after (so the 500 call ends in the money and
would be exercised if it were not sold), and same-day and next-day call trade prints whose bars end at 10:00, 12:00, 12:59,
13:00 and, on regular sessions, 14:00, 15:59 and 16:00."""
from __future__ import annotations

from datetime import date, datetime, timezone

import polars as pl
import pytest

from strata.core import calendar as cal
from strata.data.providers import sources as SRC
from strata.data.store import MarketStore, SymbolMeta
from strata.engine.engine import run_backtest
from tests.helpers import et_epoch, write_minutes

REGULAR = date(2024, 11, 27)  # closes at 16:00
EARLY = date(2024, 11, 29)  # the day after Thanksgiving: closes at 13:00
NEXT = date(2024, 12, 2)
DAYS = [REGULAR, EARLY, NEXT]
STRIKES = (495.0, 500.0, 505.0)


def spot(d: date, i: int) -> float:
    return 505.0 if i >= 150 else 500.0  # 505 from 12:00 on


def call_price(d: date, end_minute: int, k: float, exp: date) -> float:
    s = 505.0 if end_minute > 720 else 500.0
    return round(max(0.0, s - k) + 1.0 + (exp - d).days * 0.5 - (end_minute - 570) / 1000, 2)


def make_store(root) -> MarketStore:
    st = MarketStore(root)
    st.upsert_symbol(SymbolMeta(symbol="SPY", kind="etf", multiplier=100.0))
    write_minutes(st, "SPY", [cal.prev_trading_day(REGULAR)] + DAYS, spot)
    rows, index = [], []
    for d in DAYS:
        close_min = 570 + cal.session_minutes(d)
        prints = [m for m in (600, 720, 779, 780, 840, 959, 960) if m <= close_min]
        for exp in DAYS[DAYS.index(d):DAYS.index(d) + 2]:
            for k in STRIKES:
                occ = SRC.occ_symbol("SPY", exp, "C", k)
                for m in prints:
                    px = call_price(d, m, k, exp)
                    rows.append({"ts": datetime.fromtimestamp(et_epoch(d, f"{(m - 1) // 60:02d}:{(m - 1) % 60:02d}"), tz=timezone.utc), "occ": occ,
                                 "expiration": exp, "strike": k, "right": "C", "open": px, "high": px, "low": px, "close": px, "volume": 10})
                index.append({"date": d, "occ": occ, "expiration": exp, "strike": k, "right": "C", "bars": len(prints), "status": "ok", "pages": 1})
    st.write_option_bars("SPY", "testfeed", pl.DataFrame(rows).with_columns(pl.col("ts").cast(pl.Datetime("us", "UTC"))), index)
    return st


def config(day: date, exits: dict, dte: int = 0, entry: str = "10:00", end: date = NEXT, offset: float = 0.0) -> dict:
    off = {"profit_target": {"enabled": False}, "stop_loss": {"enabled": False}}
    return {"start": day.isoformat(), "end": end.isoformat(), "pricing": {"mode": "trades"}, "execution": {"signal_interval_minutes": 1},
            "strategies": [{"name": "one call", "symbol": "SPY",
                            "legs": [{"id": "c", "side": "buy", "right": "C", "quantity": 1, "dte": dte, "strike": {"method": "atm_offset", "value": offset}}],
                            "entry": {"conditions": {"kind": "group", "op": "and", "children": [{"kind": "cond", "type": "entry_times", "params": {"times": entry}}]},
                                      "max_entries_per_day": 1, "max_open_positions": 1},
                            "exits": {**off, **exits}}]}


def trade_on(res, day: date) -> dict:
    """The one trade entered on `day` (the plan enters every session; the others are not looked at here)."""
    ts = [t for t in res.trades if t["entry_time"].startswith(day.isoformat())]
    assert len(ts) == 1, [(t["entry_time"], t["exit_reason"]) for t in res.trades]
    return ts[0]


def sold_at(t: dict, day: date, hhmm: str, reason: str) -> None:
    assert t["exit_reason"] == reason
    assert t["exit_time"].startswith(f"{day.isoformat()}T{hhmm}")
    assert all(l.get("kind", "option") == "option" for l in t["legs"])  # no share position came out of an exercise
    assert all(l.get("exit_reason") not in ("exercised", "assigned", "expired") for l in t["legs"])


def bought_at_10_sold_at_the_close(day: date) -> float:
    """Gross P&L of 1 contract of the 500 call bought at its 10:00 print and sold at the close. At its own expiration close a
    contract is valued at its intrinsic value (Backtester._mark_leg), here 505 - 500."""
    return (5.0 - call_price(day, 600, 500.0, day)) * 100


@pytest.mark.parametrize("exit_time", ["13:00", "14:00"])  # equal to the early close (the defect), and later than it (already right)
def test_a_time_exit_at_or_after_an_early_close_is_a_sale_at_the_close(tmp_path, exit_time):
    res = run_backtest(config(EARLY, {"time_exit": {"enabled": True, "time": exit_time, "dte_lte": None}}), store=make_store(tmp_path / "market"))
    t = trade_on(res, EARLY)
    sold_at(t, EARLY, "13:00", "time_exit")
    assert t["gross_pnl"] == pytest.approx(bought_at_10_sold_at_the_close(EARLY))


def test_a_time_exit_at_a_regular_close_is_a_sale_at_the_close(tmp_path):
    res = run_backtest(config(REGULAR, {"time_exit": {"enabled": True, "time": "16:00", "dte_lte": None}}, end=EARLY), store=make_store(tmp_path / "market"))
    t = trade_on(res, REGULAR)
    sold_at(t, REGULAR, "16:00", "time_exit")
    assert t["gross_pnl"] == pytest.approx(bought_at_10_sold_at_the_close(REGULAR))


@pytest.mark.parametrize("day,hhmm", [(EARLY, "13:00"), (EARLY, "14:00"), (REGULAR, "16:00")])
def test_a_days_to_expiration_exit_at_or_after_the_close_is_a_sale_at_the_close(tmp_path, day, hhmm):
    # before this correction all three were exercised (the exit fired at the closing instant without the flag, or never)
    res = run_backtest(config(day, {"dte_exit": {"enabled": True, "dte": 0, "time": hhmm}}), store=make_store(tmp_path / "market"))
    t = trade_on(res, day)
    sold_at(t, day, "13:00" if day == EARLY else "16:00", "dte_exit")
    assert t["gross_pnl"] == pytest.approx(bought_at_10_sold_at_the_close(day))


@pytest.mark.parametrize("entry", ["13:00", "14:00"])  # one session later is the early close itself, or after it
def test_a_maximum_hold_that_ends_at_or_after_an_early_close_is_a_sale_at_the_close(tmp_path, entry):
    # a next-session 500 call (5 below the money at entry), held one session: it expires on the early close, 5 in the money.
    # Before this correction it was exercised instead of sold
    res = run_backtest(config(REGULAR, {"max_hold": {"enabled": True, "days": 1}}, dte=1, entry=entry, offset=-5.0), store=make_store(tmp_path / "market"))
    t = trade_on(res, REGULAR)
    assert [(l["strike"], l["expiration"]) for l in t["legs"]] == [(500.0, EARLY.isoformat())]
    sold_at(t, EARLY, "13:00", "max_hold")
    m = int(entry[:2]) * 60
    assert t["gross_pnl"] == pytest.approx((5.0 - call_price(REGULAR, m, 500.0, EARLY)) * 100)


# --------------------------------------------------------------------------------------------------------------------------
# V11, after the evaluation (second review, closing minute F1): the two clauses of rules.py that only matter when the session's
# last tick comes BEFORE its closing minute. A time exit at the close always has a tick at its own time; a days-to-expiration
# exit set later than an early close, and a maximum hold that ends at or after the close, do not. On a store whose last SPY
# bar of the early close (12:59-13:00) is missing, the last tick is 12:59 and without those clauses neither exit fired: the
# same-day 500 call, 5 in the money, was exercised at 13:00 instead of sold.

def make_store_without_the_closing_bar(root) -> MarketStore:
    """SPY minute bars on 11-26, 11-27, 11-29 (13:00 close, its last bar missing) and 12-02, flat at 500 and 505 from 12:00 on the
    early close. Call prints (strikes 495/500/505, all expiring on the early close) end at 10:00, 14:00 and three minutes before
    the close on 11-27, and at 10:00, 11:41 and 12:58 on the early close (each print is the strike's value at 505 plus 0.30)."""
    st = MarketStore(root)
    st.upsert_symbol(SymbolMeta(symbol="SPY", kind="etf", multiplier=100.0))
    days = [cal.prev_trading_day(REGULAR), REGULAR, EARLY, NEXT]
    rows = []
    for d in days:
        o = int(cal.session_bounds(d)[0].timestamp())
        prev = 500.0
        for i in range(cal.session_minutes(d) - (1 if d == EARLY else 0)):  # no 12:59-13:00 bar on the early close
            c = 505.0 if (d == EARLY and i >= 150) else 500.0
            rows.append((o + 60 * i, prev, max(prev, c), min(prev, c), c, 1000.0))
            prev = c
    df = pl.DataFrame(rows, schema=["ts", "open", "high", "low", "close", "volume"], orient="row").with_columns(
        pl.from_epoch("ts", time_unit="s").dt.replace_time_zone("UTC").cast(pl.Datetime("us", "UTC")))
    from strata.data.store import minutes_to_daily
    st.write_minutes("SPY", df)
    st.write_daily("SPY", minutes_to_daily(df))
    orows, index = [], []
    for d in (REGULAR, EARLY):
        close = 570 + cal.session_minutes(d)
        s = 505.0 if d == EARLY else 500.0
        for k in STRIKES:
            occ = SRC.occ_symbol("SPY", EARLY, "C", k)
            prints = {599: 1.00, 700: 1.00, close - 3: max(0.0, s - k) + 0.30} if d == EARLY else {599: 1.00, 839: 1.10, close - 3: max(0.0, s - k) + 0.30}
            for m, px in prints.items():
                orows.append({"ts": datetime.fromtimestamp(et_epoch(d, f"{m // 60:02d}:{m % 60:02d}"), tz=timezone.utc), "occ": occ, "expiration": EARLY,
                              "strike": k, "right": "C", "open": px, "high": px, "low": px, "close": px, "volume": 10})
            index.append({"date": d, "occ": occ, "expiration": EARLY, "strike": k, "right": "C", "bars": len(prints), "status": "ok", "pages": 1})
    st.write_option_bars("SPY", "testfeed", pl.DataFrame(orows).with_columns(pl.col("ts").cast(pl.Datetime("us", "UTC"))), index)
    return st


def sold_at_the_last_tick(t: dict, reason: str) -> None:
    """Sold at 12:59, the early close's last tick, at the 500 call's last print (5.30), not exercised at 13:00."""
    sold_at(t, EARLY, "12:59", reason)
    [l] = t["legs"]
    assert (l["strike"], l["expiration"], l["exit_reason"], l["exit_price"]) == (500.0, EARLY.isoformat(), reason, pytest.approx(5.30))
    assert l["exit_basis"] is None  # sold a minute before the contract's expiration close, at a recorded print


def test_a_days_to_expiration_exit_after_an_early_close_fires_on_a_last_tick_before_the_closing_minute(tmp_path):
    cfg = config(EARLY, {"dte_exit": {"enabled": True, "dte": 0, "time": "14:00"}}, end=EARLY)
    cfg["execution"]["expiring_legs_settle_at_close"] = False
    res = run_backtest(cfg, store=make_store_without_the_closing_bar(tmp_path / "market"))
    sold_at_the_last_tick(trade_on(res, EARLY), "dte_exit")


def test_a_maximum_hold_that_ends_after_an_early_close_fires_on_a_last_tick_before_the_closing_minute(tmp_path):
    # entered 11-27 at 14:00 and held one session: it ends at 14:00 on the early close, after its 13:00 close
    cfg = config(REGULAR, {"max_hold": {"enabled": True, "days": 1}}, dte=1, entry="14:00", end=EARLY)
    cfg["strategies"][0]["legs"][0]["dte_mode"] = "at_least"
    cfg["execution"]["expiring_legs_settle_at_close"] = False
    res = run_backtest(cfg, store=make_store_without_the_closing_bar(tmp_path / "market"))
    t = trade_on(res, REGULAR)
    sold_at_the_last_tick(t, "max_hold")
    assert t["gross_pnl"] == pytest.approx((5.30 - 1.10) * 100)


# --------------------------------------------------------------------------------------------------------------------------
# V11, after the evaluation (second review, closing minute F2): a leg closed at its expiration instant (settled, exercised,
# expired, or sold by a clock exit at the close of its expiration session) has as its exit value the contract's value by rule,
# not a recorded trade. Its record keeps every field it had (price_source "trade_print", exit_print, exit_price) and says so in
# one added field, exit_basis "expiration_value". It is null on an exit at the price the run used; a leg partly closed earlier
# ("partly_expiration_value", "partly_assignment_value") and an early assignment ("assignment_value") are in
# test_v11_posteval_exit_basis.

def option_legs(t: dict) -> list[dict]:
    return [l for l in t["legs"] if l.get("kind", "option") == "option"]


def test_an_ordinary_sale_before_the_close_has_no_exit_basis(tmp_path):
    res = run_backtest(config(REGULAR, {"time_exit": {"enabled": True, "time": "14:00", "dte_lte": None}}, end=EARLY), store=make_store(tmp_path / "market"))
    t = trade_on(res, REGULAR)
    sold_at(t, REGULAR, "14:00", "time_exit")
    [l] = option_legs(t)
    assert l["exit_basis"] is None
    assert (l["price_source"], l["exit_print"]) == ("trade_print", pytest.approx(call_price(REGULAR, 840, 500.0, REGULAR)))


@pytest.mark.parametrize("day,hhmm", [(REGULAR, "16:00"), (EARLY, "13:00")])
def test_a_clock_sale_at_the_close_of_the_expiration_session_is_an_expiration_value(tmp_path, day, hhmm):
    res = run_backtest(config(day, {"time_exit": {"enabled": True, "time": hhmm, "dte_lte": None}}, end=NEXT if day == EARLY else EARLY), store=make_store(tmp_path / "market"))
    t = trade_on(res, day)
    sold_at(t, day, hhmm, "time_exit")
    [l] = option_legs(t)
    assert l["exit_basis"] == "expiration_value"
    # the other fields are what they were: the value at the close, 505 - 500, still under exit_print with price_source trade_print
    assert (l["price_source"], l["exit_print"], l["exit_price"]) == ("trade_print", pytest.approx(5.0), pytest.approx(5.0))


@pytest.mark.parametrize("offset,leg_reason", [(5.0, "expired_worthless"), (0.0, "exercised")])  # the 505 call ends at the money, the 500 call 5 in it
def test_a_leg_left_to_expire_or_exercised_is_an_expiration_value(tmp_path, offset, leg_reason):
    cfg = config(REGULAR, {}, end=EARLY, offset=offset)
    cfg["execution"]["physical_settlement"] = "close_next_open"  # engine 7.1.0: intrinsic is the default; delivery is asked for explicitly
    res = run_backtest(cfg, store=make_store(tmp_path / "market"))
    t = trade_on(res, REGULAR)
    [l] = option_legs(t)
    assert (l["strike"], l["expiration"], l["exit_reason"]) == (500.0 + offset, REGULAR.isoformat(), leg_reason)
    assert l["exit_basis"] == "expiration_value"
    assert all(x["exit_basis"] is None for x in t["legs"] if x.get("kind") == "stock")


def test_a_leg_that_does_not_expire_on_the_exit_session_sold_at_the_close_has_no_exit_basis(tmp_path):
    # a next-session call sold by the clock at 16:00: it still trades there, and is sold at its recorded 16:00 print
    res = run_backtest(config(REGULAR, {"time_exit": {"enabled": True, "time": "16:00", "dte_lte": None}}, dte=1, end=EARLY), store=make_store(tmp_path / "market"))
    t = trade_on(res, REGULAR)
    sold_at(t, REGULAR, "16:00", "time_exit")
    [l] = option_legs(t)
    assert l["expiration"] == EARLY.isoformat()
    assert l["exit_basis"] is None
    assert l["exit_print"] == pytest.approx(call_price(REGULAR, 960, 500.0, EARLY))


def test_the_calendar_view_is_handed_the_exit_basis(tmp_path, monkeypatch):
    # the day view of a run (api/research_api.run_day) hands each leg's exit_basis to the lab's calendar view, which then says
    # "value at expiration, not a trade" instead of "trade print"
    import json
    import strata.api.research_api as R
    import strata.research.explain_day as XD
    import strata.research.study as STUDY
    cfg = config(REGULAR, {"time_exit": {"enabled": True, "time": "16:00", "dte_lte": None}}, end=EARLY)
    res = run_backtest(cfg, store=make_store(tmp_path / "market"))
    monkeypatch.setattr(R, "_run", lambda rid: ({"kind": "backtest"}, {"config": cfg, "meta": {}}))
    monkeypatch.setattr(R, "load_trades", lambda rid: res.trades)
    monkeypatch.setattr(R, "MarketStore", lambda: None)
    monkeypatch.setattr(XD, "explain_day", lambda *a, **k: {})
    monkeypatch.setattr(STUDY, "session_chart", lambda *a, **k: None)
    out = json.loads(R.run_day("r", REGULAR).body)
    [t] = out["trades"]
    assert [l["exit_basis"] for l in t["legs"]] == ["expiration_value"]
