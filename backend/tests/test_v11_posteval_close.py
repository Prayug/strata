"""V11, after the evaluation: the older path's check of an exit "at the close".

strata.ai.draft compiles an exit "close" as a time exit at 16:00, and the engine carries that out at the session's own
close (13:00 on an early close). strata.research.verify.backtest hands the same strategy to the independent re-pricing.
Until V11's evaluation it asked the re-pricing for 15:55, another time than the one that was run, so the two could not
agree and every such answer was reported as a disagreement (on the stored SPY history 703 of 711 trades "priced
differently" on the code as it was evaluated, and 700 of 711 once the engine and the re-pricing had been corrected at the
closing minute). The check now asks for the exit that was run.

The engine and the re-pricing are run here on one small hand-written store (the one of test_v11_posteval_engine.py, written
under the provider name the re-pricing reads), and must agree trade by trade on a regular session and on an early close.
"""
from __future__ import annotations

from datetime import datetime, timezone

import polars as pl
import pytest

from strata.core import calendar as cal
from strata.data.providers import sources as SRC
from strata.data.store import MarketStore, SymbolMeta
from strata.engine.engine import run_backtest
from strata.research import reference_options as RO
from strata.research import verify
from strata.research.reference import Reference
from tests import test_v11_posteval_engine as E
from tests.helpers import et_epoch, write_minutes

DRAFT = {"symbol": "SPY", "structure": "long_call", "entry_time": "10:00", "exit_time": "close", "dte": 0, "quantity": 1,
         "strike": {"method": "atm", "value": 0}}


def make_store(root, minutes: dict | None = None) -> MarketStore:
    """E.make_store, with the option prints stored as the provider whose history the re-pricing reads. `minutes` replaces the
    minutes with a print on the sessions it names."""
    st = MarketStore(root)
    st.upsert_symbol(SymbolMeta(symbol="SPY", kind="etf", multiplier=100.0))
    before = [cal.prev_trading_day(E.REGULAR)]
    for _ in range(2):  # the re-pricing takes a session only when sessions before it are stored
        before.insert(0, cal.prev_trading_day(before[0]))
    write_minutes(st, "SPY", before + E.DAYS, E.spot)
    rows, index = [], []
    for d in E.DAYS:
        close_min = 570 + cal.session_minutes(d)
        prints = [m for m in (minutes or {}).get(d, (600, 720, 779, 780, 840, 959, 960)) if m <= close_min]
        for k in E.STRIKES:
            occ = SRC.occ_symbol("SPY", d, "C", k)
            for m in prints:
                px = E.call_price(d, m, k, d)
                rows.append({"ts": datetime.fromtimestamp(et_epoch(d, f"{(m - 1) // 60:02d}:{(m - 1) % 60:02d}"), tz=timezone.utc), "occ": occ,
                             "expiration": d, "strike": k, "right": "C", "open": px, "high": px, "low": px, "close": px, "volume": 10})
            index.append({"date": d, "occ": occ, "expiration": d, "strike": k, "right": "C", "bars": len(prints), "status": "ok", "pages": 1})
    st.write_option_bars("SPY", "alpaca", pl.DataFrame(rows).with_columns(pl.col("ts").cast(pl.Datetime("us", "UTC"))), index)
    return st


CLOSE_NOTE = ("Each exit at the close was valued in both calculations by the application's rule (the contract's intrinsic value against the "
              "underlying's last price), not from an option print, so their agreement on the exits checks the arithmetic and not that rule.")
RULE = "the application's rule (the contract's intrinsic value against the underlying's last price), not from an option print"
WHY = "the session closed at or before the exit time, or the contract had no recorded price from the exit time to the close"
# V11, after the evaluation: when some but not all exits were at the close, no sentence says that all trades were re-priced
# from the prints (the text of the stored SPY history at 15:59 said "Re-priced independently from the stored option prints:
# all 711 trades ..." and "On 7 of the 711 trades ..." where 8 exits were valued by the rule)
SOME_NOTE = (f"On those 1 trades the exit was at the session's close ({WHY}): there both calculations valued it by {RULE}, and their agreement on "
             "those exits checks the arithmetic and not that rule.")
SAME_SOME = "Re-priced independently from the stored option prints, except the exits of 1 of the 2 trades: all 2 trades and the -$9.50 total are the same. "
DIFFERS_SOME = (f"The re-pricing read the stored option prints, except for the exits of 1 of the 2 trades: on those the exit was at the session's close "
                f"({WHY}), where it is valued by {RULE}, and agreement on those exits checks the arithmetic and not that rule.")


def test_the_check_of_an_exit_at_the_close_says_what_was_re_priced_from_prints(monkeypatch):
    """V11, after the evaluation: "Re-priced independently from the stored option prints: all 711 trades ... are the same" was
    said of a sale at the close, whose exits neither calculation takes from a print. The status and every number are kept."""
    out = {}
    monkeypatch.setattr(RO, "option_backtest", lambda args, ref: {"per_trade": [], "trades": 0, "pnl": 0.0})
    monkeypatch.setattr(RO, "compare_trades", lambda trades, ref: out["cmp"])
    monkeypatch.setattr(verify, "_ref", lambda: None)
    trades = [{"entry_date": "2024-11-27", "pnl": -12.5, "legs": [{}]}, {"entry_date": "2024-11-29", "pnl": 3.0, "legs": [{}]}]
    out["cmp"] = {"same": 2, "different": [], "only_app": [], "only_reference": []}
    v = verify.backtest({"config": {}}, trades, DRAFT)
    assert (v["status"], v["trades"], v["pnl"]) == ("same", 2, -9.5)
    assert v["text"] == "Re-priced independently, with the entries priced from the stored option prints: all 2 trades and the -$9.50 total are the same. " + CLOSE_NOTE
    # an exit before every session's close is priced from the prints at both ends: its text is as it was
    v = verify.backtest({"config": {}}, trades, {**DRAFT, "exit_time": "12:30"})
    assert v["text"] == "Re-priced independently from the stored option prints: all 2 trades and the -$9.50 total are the same."
    # 2024-11-29 closes at 13:00, so an exit at 15:30 (or at 13:00) is at the close on that session and on no other
    for at in ("15:30", "13:00"):
        v = verify.backtest({"config": {}}, trades, {**DRAFT, "exit_time": at})
        assert (v["status"], v["trades"], v["pnl"]) == ("same", 2, -9.5)
        assert v["text"] == SAME_SOME + SOME_NOTE
    # a disagreement at the close keeps its figures and says the same of the exits
    out["cmp"] = {"same": 1, "different": [{"date": "2024-11-29"}], "only_app": [], "only_reference": []}
    v = verify.backtest({"config": {}}, trades, DRAFT)
    assert (v["status"], v["trades"], v["pnl"], v["ref_pnl"]) == ("differs", 2, -9.5, 0.0)
    assert v["text"] == ("An independent re-pricing matched 1 of 2 trades; 1 trade(s) priced differently (2024-11-29). "
                         "The entries were re-priced from the stored option prints. " + CLOSE_NOTE)
    v = verify.backtest({"config": {}}, trades, {**DRAFT, "exit_time": "12:30"})
    assert v["text"] == "An independent re-pricing matched 1 of 2 trades; 1 trade(s) priced differently (2024-11-29)."
    v = verify.backtest({"config": {}}, trades, {**DRAFT, "exit_time": "15:30"})
    assert v["text"] == "An independent re-pricing matched 1 of 2 trades; 1 trade(s) priced differently (2024-11-29). " + DIFFERS_SOME


def test_an_exit_at_the_close_is_re_priced_at_the_time_that_was_run(monkeypatch):
    asked = []

    def fake(args, ref):
        asked.append(dict(args))
        return {"per_trade": [], "trades": 0, "pnl": 0.0}

    monkeypatch.setattr(RO, "option_backtest", fake)
    monkeypatch.setattr(RO, "compare_trades", lambda trades, ref: {"same": 0, "different": [], "only_app": [], "only_reference": []})
    monkeypatch.setattr(verify, "_ref", lambda: None)
    trade = [{"entry_date": "2024-11-27", "pnl": 1.0, "legs": [{}]}]
    verify.backtest({"config": {}}, trade, DRAFT)
    verify.backtest({"config": {}}, trade, {**DRAFT, "exit_time": "15:30"})
    assert [a["exit"] for a in asked] == ["16:00", "15:30"]  # "close" is what strata.ai.draft compiles it to, not 15:55


def test_the_engine_and_the_re_pricing_agree_on_a_sale_at_the_close(tmp_path, monkeypatch):
    st = make_store(tmp_path / "market")
    # what strata.ai.draft makes of DRAFT's exit: a time exit at 16:00 (13:00 is where it lands on the early close)
    cfg = E.config(E.REGULAR, {"time_exit": {"enabled": True, "time": "16:00", "dte_lte": None}}, end=E.EARLY)
    res = run_backtest(cfg, store=st)
    regular, early = E.trade_on(res, E.REGULAR), E.trade_on(res, E.EARLY)
    E.sold_at(regular, E.REGULAR, "16:00", "time_exit")
    E.sold_at(early, E.EARLY, "13:00", "time_exit")
    ref = Reference(tmp_path / "market" / "datasets")
    monkeypatch.setattr(verify, "_ref", lambda: ref)
    v = verify.backtest({"config": cfg}, res.trades, DRAFT)
    assert v["status"] == "same", v["text"]
    assert v["trades"] == 2
    # V11, after the evaluation: the exits at the close are valued by the application's rule in both calculations, not from an
    # option print, and the text says that only the entries were re-priced from prints
    assert v["text"] == ("Re-priced independently, with the entries priced from the stored option prints: all 2 trades and the "
                         f"{'-' if v['pnl'] < 0 else '+'}${abs(v['pnl']):,.2f} total are the same. " + CLOSE_NOTE)
    # and the time the check used to ask for is a different price on this store: the last print before the close is above
    # the contract's value at the close, so a re-pricing at 15:55 cannot agree with a sale at the close
    at_close = RO.option_backtest({"symbol": "SPY", "right": "call", "entry": "10:00", "exit": "16:00", "dte": 0, "contracts": 1}, ref)
    before = RO.option_backtest({"symbol": "SPY", "right": "call", "entry": "10:00", "exit": "15:55", "dte": 0, "contracts": 1}, ref)
    day = E.REGULAR.isoformat()
    a = next(t for t in at_close["per_trade"] if t["date"] == day)
    b = next(t for t in before["per_trade"] if t["date"] == day)
    assert a["pnl"] == pytest.approx(regular["pnl"], abs=0.011)
    assert b["exit_print"] > a["exit_print"] and b["pnl"] > a["pnl"] + 1


@pytest.mark.parametrize("basis", ["expiration_value", "partly_expiration_value"])
def test_an_exit_the_engine_records_as_valued_at_the_close_is_counted_on_a_full_session(monkeypatch, basis):
    """V11, after the evaluation: on a full session whose contract has no print from the exit time on, both calculations sell it
    at the close (2026-11-05, the 754 call, at 15:59). The calendar alone did not see it; the engine's leg says so."""
    out = {}
    monkeypatch.setattr(RO, "option_backtest", lambda args, ref: {"per_trade": [], "trades": 0, "pnl": 0.0})
    monkeypatch.setattr(RO, "compare_trades", lambda trades, ref: out["cmp"])
    monkeypatch.setattr(verify, "_ref", lambda: None)
    trades = [{"entry_date": "2024-11-26", "pnl": -12.5, "legs": [{"exit_basis": None}]},
              {"entry_date": "2024-11-27", "pnl": 3.0, "legs": [{"exit_basis": basis}]}]
    out["cmp"] = {"same": 2, "different": [], "only_app": [], "only_reference": []}
    v = verify.backtest({"config": {}}, trades, {**DRAFT, "exit_time": "15:59"})
    assert (v["status"], v["trades"], v["pnl"]) == ("same", 2, -9.5)
    assert v["text"] == SAME_SOME + SOME_NOTE
    out["cmp"] = {"same": 1, "different": [{"date": "2024-11-26"}], "only_app": [], "only_reference": []}
    v = verify.backtest({"config": {}}, trades, {**DRAFT, "exit_time": "15:59"})
    assert (v["status"], v["trades"], v["pnl"], v["ref_pnl"]) == ("differs", 2, -9.5, 0.0)
    assert v["text"] == "An independent re-pricing matched 1 of 2 trades; 1 trade(s) priced differently (2024-11-26). " + DIFFERS_SOME
    # no exit of the run at the close: the text is as it was
    trades[1]["legs"] = [{"exit_basis": None}]
    out["cmp"] = {"same": 2, "different": [], "only_app": [], "only_reference": []}
    v = verify.backtest({"config": {}}, trades, {**DRAFT, "exit_time": "15:59"})
    assert v["text"] == "Re-priced independently from the stored option prints: all 2 trades and the -$9.50 total are the same."


@pytest.mark.parametrize("record", [{"exit_minute": 960, "settled": True}, {"exit_minute": 780, "settled": False}])
def test_an_exit_the_re_pricing_records_as_valued_at_the_close_is_counted(monkeypatch, record):
    """A trade whose leg carries no exit_basis (a result stored before the engine recorded it) is counted when the re-pricing's
    own record says that it valued the exit at the close: "settled" (no print left to the close) or an exit minute before the
    exit time (the close of a session that ends before it)."""
    monkeypatch.setattr(RO, "option_backtest", lambda args, ref: {"per_trade": [
        {"date": "2024-11-26", "exit_minute": 900, "settled": False, "pnl": -12.5},
        {"date": "2024-11-27", "pnl": 3.0, **record}], "trades": 2, "pnl": -9.5})
    monkeypatch.setattr(RO, "compare_trades", lambda trades, ref: {"same": 2, "different": [], "only_app": [], "only_reference": []})
    monkeypatch.setattr(verify, "_ref", lambda: None)
    trades = [{"entry_date": "2024-11-26", "pnl": -12.5, "legs": [{}]}, {"entry_date": "2024-11-27", "pnl": 3.0, "legs": [{}]}]
    v = verify.backtest({"config": {}}, trades, {**DRAFT, "exit_time": "15:00"})
    assert (v["status"], v["trades"], v["pnl"]) == ("same", 2, -9.5)
    assert v["text"] == SAME_SOME + SOME_NOTE


def test_the_engine_and_the_re_pricing_both_say_an_exit_with_no_print_left_was_at_the_close(tmp_path, monkeypatch):
    """On the hand-written store the regular session's contracts have no print after 14:00: a sale at 14:30 is not made from a
    print by either calculation, each records that, and the text counts it with the early close (13:00, before 14:30). The
    two calculations do not agree on the value of that exit here (the engine exercises the call that ends in the money, the
    re-pricing settles it in cash), which is why the check is a disagreement; the count of the exits is what is tested."""
    st = make_store(tmp_path / "market", {E.REGULAR: (600, 720, 779, 780, 840)})
    cfg = E.config(E.REGULAR, {"time_exit": {"enabled": True, "time": "14:30", "dte_lte": None}}, end=E.NEXT)
    cfg["execution"]["physical_settlement"] = "close_next_open"  # engine 7.1.0: the default is now "intrinsic"; the exercise is asked for
    res = run_backtest(cfg, store=st)
    regular = E.trade_on(res, E.REGULAR)
    assert regular["legs"][0]["exit_basis"] == "expiration_value"
    ref = Reference(tmp_path / "market" / "datasets")
    rp = RO.option_backtest({"symbol": "SPY", "right": "call", "entry": "10:00", "exit": "14:30", "dte": 0, "contracts": 1}, ref)
    assert next(t for t in rp["per_trade"] if t["date"] == E.REGULAR.isoformat())["settled"] is True
    monkeypatch.setattr(verify, "_ref", lambda: ref)
    v = verify.backtest({"config": cfg}, res.trades, {**DRAFT, "exit_time": "14:30"})
    assert (v["status"], v["trades"]) == ("differs", 3)
    assert v["text"] == ("An independent re-pricing matched 2 of 3 trades; 1 trade(s) priced differently (2024-11-27). The re-pricing read the stored option "
                         f"prints, except for the exits of 2 of the 3 trades: on those the exit was at the session's close ({WHY}), where it is valued by "
                         f"{RULE}, and agreement on those exits checks the arithmetic and not that rule.")


@pytest.mark.parametrize("exit_time", ["close", "16:00"])
def test_an_older_result_sold_at_the_close_is_said_to_be_valued_at_the_close(monkeypatch, exit_time):
    """V11, after the evaluation: a result stored before the engine recorded exit_basis (legs without it), sold at the close of
    full sessions. The re-pricing's records are then the only evidence: each gives the exit minute 960, the exit time itself,
    and settled False. An exit valued at that minute is valued at the close, so every trade counts, and the text must not say
    that the exits were re-priced from the prints."""
    monkeypatch.setattr(RO, "option_backtest", lambda args, ref: {"per_trade": [
        {"date": "2024-11-26", "exit_minute": 960, "settled": False, "pnl": -12.5},
        {"date": "2024-11-27", "exit_minute": 960, "settled": False, "pnl": 3.0}], "trades": 2, "pnl": -9.5})
    monkeypatch.setattr(RO, "compare_trades", lambda trades, ref: {"same": 2, "different": [], "only_app": [], "only_reference": []})
    monkeypatch.setattr(verify, "_ref", lambda: None)
    trades = [{"entry_date": "2024-11-26", "pnl": -12.5, "legs": [{}]}, {"entry_date": "2024-11-27", "pnl": 3.0, "legs": [{}]}]
    v = verify.backtest({"config": {}}, trades, {**DRAFT, "exit_time": exit_time})
    assert (v["status"], v["trades"], v["pnl"]) == ("same", 2, -9.5)
    assert v["text"] == "Re-priced independently, with the entries priced from the stored option prints: all 2 trades and the -$9.50 total are the same. " + CLOSE_NOTE


@pytest.mark.parametrize("basis, record", [(None, {"exit_minute": 959, "settled": True}),
                                           ("expiration_value", {"exit_minute": 959, "settled": False})],
                         ids=["the re-pricing alone says so", "the engine alone says so"])
def test_a_trade_counts_when_either_record_says_its_exit_was_at_the_close(monkeypatch, basis, record):
    """V11, after the evaluation: when the engine's leg and the re-pricing's record of the same trade disagree on whether its
    exit was valued at the close, the trade counts. Here the first trade is the one they disagree on (at 15:59 on a full
    session, so neither the calendar nor the exit minute decides it) and neither record says so of the second: K is 1."""
    monkeypatch.setattr(RO, "option_backtest", lambda args, ref: {"per_trade": [
        {"date": "2024-11-26", "pnl": -12.5, **record},
        {"date": "2024-11-27", "exit_minute": 959, "settled": False, "pnl": 3.0}], "trades": 2, "pnl": -9.5})
    monkeypatch.setattr(RO, "compare_trades", lambda trades, ref: {"same": 2, "different": [], "only_app": [], "only_reference": []})
    monkeypatch.setattr(verify, "_ref", lambda: None)
    trades = [{"entry_date": "2024-11-26", "pnl": -12.5, "legs": [{"exit_basis": basis}]},
              {"entry_date": "2024-11-27", "pnl": 3.0, "legs": [{"exit_basis": None}]}]
    v = verify.backtest({"config": {}}, trades, {**DRAFT, "exit_time": "15:59"})
    assert (v["status"], v["trades"], v["pnl"]) == ("same", 2, -9.5)
    assert v["text"] == SAME_SOME + SOME_NOTE
