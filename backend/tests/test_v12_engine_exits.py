"""V12, engine 7.1.0: how a research plan's backtest exits, and what its records say about it.

Every test writes its own small SPY store: minute bars flat at 500.20 on 2024-03-01 and 2024-03-04 to 03-08, and one-minute
option trade bars (calls and puts at 499, 500 and 501, expiring on each of the next three sessions) that print every minute of
every session unless a test takes prints away. A print's bar ends at minute m (minutes of the day, New York) and its price is
the option's value against 500.20, plus 1, plus 0.25 per session left, plus (m - 570) / 1000, so a fill names its print.

The execution settings are a research plan's (strata.plan.backtest): exact strike offsets, exits that end with the session,
expiring legs settled at the close, no displayed-size limit, no partial fills, fills only at the moment from prints at most
300 seconds old; costs are zero so a fill is its print.

What is held here:
  - the exit kinds (on_time, older_trade both ways, delayed on the same and on a later session, settlement, unavailable),
    their precedence when the legs of one position ended differently, and that a position closes as a whole;
  - the print fields of each leg (entry_print_ts, entry_print_age_seconds, exit_print_ts, exit_print_age_seconds) and the trade
    fields exit_requested_ts and exit_sessions_late;
  - a position left without an exit price at the end of the data is in `unresolved` and in no figure or equity value;
  - a position open on a session stored in part is priced from what is stored and flagged; no entry is taken on that session;
  - "at the money" and offsets are counted over the strikes listed in the option-bar index, whatever their status, and a chosen
    contract that had not traded is said to be so in the same words whether or not other contracts of the chain had traded;
  - a profit target or a stop is met at equality, also where binary floats put an exactly equal gain a hair below it;
  - a leg valued at or after its last close is valued at the official (daily) close, not the last minute bar."""
from __future__ import annotations

from datetime import date, datetime, timezone

import polars as pl
import pytest

from strata.core import calendar as cal
from strata.data.providers import sources as SRC
from strata.data.store import MarketStore, SymbolMeta
from strata.engine.engine import EXIT_KIND_ORDER, run_backtest
from strata.plan.backtest import plain_reason
from tests.helpers import et_epoch, write_minutes

D0 = date(2024, 3, 1)
D1, D2, D3, D4, D5 = date(2024, 3, 4), date(2024, 3, 5), date(2024, 3, 6), date(2024, 3, 7), date(2024, 3, 8)
SESSIONS = [D1, D2, D3, D4, D5]
SPOT = 500.20
STRIKES = (499.0, 500.0, 501.0)
CAPITAL = 100_000.0


def px(d: date, m: int, k: float, right: str, exp: date) -> float:
    """The print of the bar that ends at minute `m` of session `d`."""
    intrinsic = max(0.0, SPOT - k) if right == "C" else max(0.0, k - SPOT)
    left = SESSIONS.index(exp) - SESSIONS.index(d)
    return round(intrinsic + 1.0 + 0.25 * left + (m - 570) / 1000, 4)


def hm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def make_store(root, drop=lambda d, exp, k, right, m: False, unlisted=lambda d, exp, k, right: False, official: dict | None = None,
               partial: tuple = (), price=None) -> MarketStore:
    """`drop(d, exp, k, right, m)`: the print ending at minute m is not stored. `price(d, exp, k, right, m)`: a print of a test's
    own in place of `px` (None keeps `px`). A contract that keeps no print on a session has an
    index row with status "empty" unless `unlisted(d, exp, k, right)`, which leaves it out of the index too. `official`:
    {session: close} written as the daily (official) close in place of the last minute bar. `partial`: sessions marked as
    stored only in part."""
    st = MarketStore(root)
    st.upsert_symbol(SymbolMeta(symbol="SPY", kind="etf", multiplier=100.0))
    write_minutes(st, "SPY", [D0] + SESSIONS[:4], lambda d, i: SPOT)
    for d, c in (official or {}).items():
        st.write_daily("SPY", pl.DataFrame({"date": [d], "open": [SPOT], "high": [max(SPOT, c)], "low": [min(SPOT, c)], "close": [c], "volume": [1000.0]}))
    rows, index = [], []
    for d in SESSIONS[:4]:
        close_min = 570 + cal.session_minutes(d)
        for exp in SESSIONS[SESSIONS.index(d):SESSIONS.index(d) + 3]:
            for right in ("C", "P"):
                for k in STRIKES:
                    if unlisted(d, exp, k, right):
                        continue
                    occ = SRC.occ_symbol("SPY", exp, right, k)
                    kept = [m for m in range(571, close_min + 1) if not drop(d, exp, k, right, m)]
                    for m in kept:
                        p = px(d, m, k, right, exp) if price is None or price(d, exp, k, right, m) is None else price(d, exp, k, right, m)
                        rows.append({"ts": datetime.fromtimestamp(et_epoch(d, hm(m - 1)), tz=timezone.utc), "occ": occ, "expiration": exp, "strike": k,
                                     "right": right, "open": p, "high": p, "low": p, "close": p, "volume": 10})
                    index.append({"date": d, "occ": occ, "expiration": exp, "strike": k, "right": right, "bars": len(kept),
                                  "status": "ok" if kept else "empty", "pages": 1})
    st.write_option_bars("SPY", "testfeed", pl.DataFrame(rows).with_columns(pl.col("ts").cast(pl.Datetime("us", "UTC"))), index)
    if partial:
        st.mark_sessions(st.option_dataset("SPY", "trade"), {d.isoformat(): {"status": "partial", "reason": "the provider's pages for this session stopped early"} for d in partial})
    return st


RESEARCH = {"fill_model": "conservative", "slippage_per_contract": 0.0, "commission_per_contract": 0.0, "fee_per_contract": 0.0, "commission_per_order": 0.0,
            "allow_partial_fills": False, "signal_interval_minutes": 1, "max_fill_delay_minutes": 0.0, "max_trade_age_seconds": 300, "max_quote_age_seconds": 300,
            "trade_bar_slippage_pct": 0.0, "extra_slippage_pct": 0.0, "physical_settlement": "intrinsic", "early_assignment": False,
            "slippage_percent_first": True, "ignore_displayed_size": True, "exact_strike_offsets": True, "stock_ends_with_options": True,
            "expiring_legs_settle_at_close": True, "pending_exits_end_with_session": True}


def leg(right: str = "C", dte: int = 0, side: str = "buy", value: float = 0.0, unit: str = "points", lid: str | None = None) -> dict:
    return {"id": lid or right.lower(), "side": side, "right": right, "quantity": 1, "dte": dte, "strike": {"method": "atm_offset", "value": value, "unit": unit}}


def strategy(legs: list[dict], exits: dict | None = None, entry: str = "10:00", name: str = "s", max_open: int = 1) -> dict:
    off = {"profit_target": {"enabled": False}, "stop_loss": {"enabled": False}}
    return {"name": name, "symbol": "SPY", "legs": legs,
            "entry": {"conditions": {"kind": "group", "op": "and", "children": [{"kind": "cond", "type": "entry_times", "params": {"times": entry}}]},
                      "max_entries_per_day": 1, "max_open_positions": max_open},
            "exits": {**off, **(exits or {})}}


def run(store, strategies: list[dict], start: date = D1, end: date = D1, research: bool = True):
    cfg = {"start": start.isoformat(), "end": end.isoformat(), "pricing": {"mode": "trades"},
           "capital": {"initial_capital": CAPITAL, "max_concurrent_positions": 10},
           "execution": dict(RESEARCH) if research else {"signal_interval_minutes": 1, "slippage_per_contract": 0.0, "commission_per_contract": 0.0},
           "strategies": strategies}
    return run_backtest(cfg, store=store)


def time_exit(at: str) -> dict:
    return {"time_exit": {"enabled": True, "time": at, "dte_lte": None}}


def one(res) -> dict:
    assert len(res.trades) == 1, [(t["entry_time"], t["exit_time"], t["exit_reason"]) for t in res.trades]
    return res.trades[0]


def skips(res) -> list[dict]:
    return res.diagnostics["skipped_signals"]


# ---------------------------------------------------------------------------------------------------------------- exit kinds

def test_an_exit_filled_at_its_moment_from_the_print_of_the_minute_before_is_on_time(tmp_path):
    t = one(run(make_store(tmp_path), [strategy([leg()], time_exit("11:00"))]))
    (l,) = t["legs"]
    assert l["strike"] == 500.0
    assert t["exit_kind"] == "on_time" and t["exit_sessions_late"] == 0
    assert t["exit_requested_ts"] == et_epoch(D1, "11:00")
    assert l["entry_print_ts"] == et_epoch(D1, "10:00") and l["entry_print_age_seconds"] == 0
    assert l["exit_print_ts"] == et_epoch(D1, "11:00") and l["exit_print_age_seconds"] == 0
    assert l["entry_price"] == pytest.approx(px(D1, 600, 500.0, "C", D1))
    assert l["exit_price"] == pytest.approx(px(D1, 660, 500.0, "C", D1))


def test_an_exit_filled_at_its_moment_from_a_print_two_minutes_old_is_an_older_trade(tmp_path):
    # the 500 call does not print in the two minutes that end at 10:59 and 11:00: its last print, 10:58, is 120 s old at 11:00
    st = make_store(tmp_path, drop=lambda d, exp, k, right, m: (k, right) == (500.0, "C") and m in (659, 660))
    t = one(run(st, [strategy([leg()], time_exit("11:00"))]))
    (l,) = t["legs"]
    assert t["exit_kind"] == "older_trade" and t["exit_sessions_late"] == 0
    assert t["exit_time"].startswith(f"{D1.isoformat()}T11:00")
    assert l["exit_print_ts"] == et_epoch(D1, "10:58") and l["exit_print_age_seconds"] == 120
    assert l["exit_price"] == pytest.approx(px(D1, 658, 500.0, "C", D1))


def test_an_exit_with_no_recent_print_until_the_close_is_made_at_the_close_from_the_last_print_and_is_an_older_trade(tmp_path):
    # a next-session call that stops printing after 15:00: the 15:30 exit finds no print of the last five minutes, waits, and is
    # made at the close from the 15:00 print (flag exit_at_last_session_price), an hour old
    st = make_store(tmp_path, drop=lambda d, exp, k, right, m: d == D1 and (exp, k, right) == (D2, 500.0, "C") and m > 900)
    t = one(run(st, [strategy([leg(dte=1)], time_exit("15:30"))]))
    (l,) = t["legs"]
    assert t["exit_kind"] == "older_trade" and t["exit_sessions_late"] == 0
    assert "exit_at_last_session_price" in t["flags"]
    assert t["exit_requested_ts"] == et_epoch(D1, "15:30")
    assert t["exit_time"].startswith(f"{D1.isoformat()}T16:00")
    assert l["exit_print_ts"] == et_epoch(D1, "15:00") and l["exit_print_age_seconds"] == 3600
    assert l["exit_price"] == pytest.approx(px(D1, 900, 500.0, "C", D2))


def test_an_exit_filled_later_in_its_session_at_a_new_print_is_delayed(tmp_path):
    # no print of the 500 call from the bar that ends at 10:51 to the one that ends at 11:29: the 11:00 exit is filled at 11:30
    st = make_store(tmp_path, drop=lambda d, exp, k, right, m: (k, right) == (500.0, "C") and 651 <= m <= 689)
    t = one(run(st, [strategy([leg()], time_exit("11:00"))]))
    (l,) = t["legs"]
    assert t["exit_kind"] == "delayed" and t["exit_sessions_late"] == 0
    assert t["exit_requested_ts"] == et_epoch(D1, "11:00")
    assert t["exit_time"].startswith(f"{D1.isoformat()}T11:30")
    assert l["exit_print_ts"] == et_epoch(D1, "11:30") and l["exit_print_age_seconds"] == 0
    assert l["exit_price"] == pytest.approx(px(D1, 690, 500.0, "C", D1))


def test_an_exit_whose_contract_does_not_trade_on_its_session_is_filled_on_a_later_session_and_is_delayed(tmp_path):
    # a call expiring on D3, bought on D1 at 10:00 and sold the next session at 11:00: it does not print on D2 at all, so the exit
    # waits and is filled at its first print of D3 (the bar that ends at 09:31)
    st = make_store(tmp_path, drop=lambda d, exp, k, right, m: d == D2 and (exp, k, right) == (D3, 500.0, "C"))
    t = one(run(st, [strategy([leg(dte=2)], {"time_exit": {"enabled": True, "time": "11:00", "dte_lte": 1}})], end=D3))
    (l,) = t["legs"]
    assert (l["strike"], l["expiration"]) == (500.0, D3.isoformat())
    assert t["exit_requested_ts"] == et_epoch(D2, "11:00")
    assert t["exit_kind"] == "delayed" and t["exit_sessions_late"] == 1
    assert t["exit_time"].startswith(f"{D3.isoformat()}T09:31")
    assert l["exit_print_ts"] == et_epoch(D3, "09:31") and l["exit_print_age_seconds"] == 0


def test_a_leg_held_to_its_expiration_is_a_settlement_at_the_official_close(tmp_path):
    # the last minute bar of D1 closes at 500.20 but the official close is 502: the 500 call is settled at 2.00, not 0.20
    st = make_store(tmp_path, official={D1: 502.0})
    t = one(run(st, [strategy([leg()])]))
    (l,) = t["legs"]
    assert t["exit_kind"] == "settlement"
    assert t["exit_requested_ts"] is None and t["exit_sessions_late"] is None
    assert l["exit_print_ts"] is None and l["exit_print_age_seconds"] is None
    assert l["exit_price"] == pytest.approx(2.0)
    assert t["gross_pnl"] == pytest.approx((2.0 - px(D1, 600, 500.0, "C", D1)) * 100)


def test_an_exit_that_finds_no_print_before_the_expiration_is_a_settlement_after_waiting(tmp_path):
    # a next-session call that does not print on D2: the 11:00 exit of D2 waits and the call is settled at D2's close
    st = make_store(tmp_path, drop=lambda d, exp, k, right, m: d == D2 and (exp, k, right) == (D2, 500.0, "C"), official={D2: 501.5})
    t = one(run(st, [strategy([leg(dte=1)], {"time_exit": {"enabled": True, "time": "11:00", "dte_lte": 0}})], end=D2))
    (l,) = t["legs"]
    assert t["exit_requested_ts"] == et_epoch(D2, "11:00")
    assert t["exit_kind"] == "settlement" and t["exit_sessions_late"] == 0
    assert l["exit_price"] == pytest.approx(1.5) and l["exit_print_ts"] is None


def test_a_clock_exit_at_the_close_of_the_expiration_is_valued_at_the_official_close(tmp_path):
    # the older path (no research flags): a time exit at 16:00 sells an expiring call at its value against the underlying, and
    # that value is the official close (502), not the last minute bar (500.20)
    st = make_store(tmp_path, official={D1: 502.0})
    t = one(run(st, [strategy([leg()], time_exit("16:00"))], research=False))
    (l,) = t["legs"]
    assert t["exit_reason"] == "time_exit"
    assert l["exit_price"] == pytest.approx(2.0, abs=0.011)


def test_the_exit_kinds_are_listed_in_their_order_of_precedence():
    assert EXIT_KIND_ORDER == ("unavailable", "settlement", "delayed", "older_trade", "on_time")


# -------------------------------------------------------------------------------------------- two legs: precedence, whole position

def test_a_two_leg_position_is_closed_as_a_whole_at_its_moment_and_takes_the_kind_of_its_older_leg(tmp_path):
    # the put's last print before 11:00 ends at 10:58 (120 s old), the call's at 11:00: both legs are sold at 11:00
    st = make_store(tmp_path, drop=lambda d, exp, k, right, m: (k, right) == (500.0, "P") and m in (659, 660))
    t = one(run(st, [strategy([leg("C"), leg("P")], time_exit("11:00"))]))
    c, p = t["legs"]
    assert {c["exit_print_age_seconds"], p["exit_print_age_seconds"]} == {0, 120} and p["exit_print_age_seconds"] == 120
    assert c["exit_ts"] == p["exit_ts"] == et_epoch(D1, "11:00")
    assert t["exit_kind"] == "older_trade"


def test_a_two_leg_position_with_one_leg_not_recently_traded_is_not_closed_in_part(tmp_path):
    # the put does not print from 10:51 to 11:29: at 11:00 the call has a print and the put does not. Nothing is sold at 11:00;
    # both legs are sold together at 11:30, and the position is delayed although the call alone could have been sold on time
    st = make_store(tmp_path, drop=lambda d, exp, k, right, m: (k, right) == (500.0, "P") and 651 <= m <= 689)
    t = one(run(st, [strategy([leg("C"), leg("P")], time_exit("11:00"))]))
    c, p = t["legs"]
    assert c["exit_ts"] == p["exit_ts"] == et_epoch(D1, "11:30")
    assert c["contracts"] == p["contracts"] == 1
    assert c["exit_print_age_seconds"] == p["exit_print_age_seconds"] == 0
    assert t["exit_kind"] == "delayed" and t["exit_requested_ts"] == et_epoch(D1, "11:00")
    assert "partial_exit" not in t["flags"]


def test_a_position_with_a_settled_leg_and_a_sold_leg_is_a_settlement(tmp_path):
    # a same-session call and a next-session put: the 16:00 exit cannot sell the expiring call (it settles at the close) and
    # sells the put; settlement comes before every other kind
    t = one(run(make_store(tmp_path), [strategy([leg("C"), leg("P", dte=1)], time_exit("16:00"))]))
    c, p = t["legs"]
    assert c["exit_print_ts"] is None and p["exit_print_ts"] == et_epoch(D1, "16:00")
    assert t["exit_kind"] == "settlement"


def test_legs_with_different_last_sessions_settle_the_expiring_leg_and_carry_the_other_to_the_next_session(tmp_path):
    # a call expiring on D2 and a put expiring on D3, bought on D1, out at the close of D2 (the call's last session); the put does
    # not trade at all on D2. The call is settled at D2's official close, the put's exit is carried to D3 and filled at its first
    # print there (the bar that ends at 09:31), and the trade is a settlement (docs/PLAN_BACKTEST.md section 7: the independent
    # check does not follow this case yet, so a plan's result that holds one is withheld)
    st = make_store(tmp_path, drop=lambda d, exp, k, right, m: d == D2 and (exp, k, right) == (D3, 500.0, "P"), official={D2: 501.5})
    t = one(run(st, [strategy([leg("C", dte=1), leg("P", dte=2)], {"time_exit": {"enabled": True, "time": "16:00", "dte_lte": 0}})], end=D3))
    c, p = t["legs"]
    assert (c["expiration"], p["expiration"]) == (D2.isoformat(), D3.isoformat())
    assert c["exit_print_ts"] is None and c["exit_ts"] == et_epoch(D2, "16:00") and c["exit_price"] == pytest.approx(1.5)
    assert p["exit_ts"] == p["exit_print_ts"] == et_epoch(D3, "09:31") and p["exit_price"] == pytest.approx(px(D3, 571, 500.0, "P", D3))
    assert t["exit_kind"] == "settlement" and t["exit_sessions_late"] == 1


# ------------------------------------------------------------------------------------------------------------------ unresolved

def test_a_position_left_without_an_exit_price_at_the_end_of_the_data_is_unresolved_and_in_no_figure(tmp_path):
    # strategy "sold" is a same-session call sold at 11:00; strategy "held" is a next-session call with no exit, open when the run
    # ends on D1. The held one is reported apart, every exit value null, and the equity is the capital plus the sold one's P&L
    res = run(make_store(tmp_path), [strategy([leg()], time_exit("11:00"), name="sold"), strategy([leg(dte=1)], name="held")])
    t = one(res)
    assert t["strategy"] == "sold"
    (u,) = res.unresolved
    assert u["strategy"] == "held" and u["exit_kind"] == "unavailable"
    assert u["pnl"] is None and u["exit_time"] is None and u["exit_sessions_late"] is None
    (ul,) = u["legs"]
    assert ul["contracts"] == 1 and ul["exit_price"] is None and ul["exit_print_ts"] is None and ul["exit_print_age_seconds"] is None
    assert ul["entry_print_age_seconds"] == 0
    last = res.daily.row(-1, named=True)
    assert last["equity"] == pytest.approx(CAPITAL + t["pnl"])
    assert last["open_positions"] == 0
    assert res.meta.get("final_equity", last["equity"]) == pytest.approx(CAPITAL + t["pnl"])


def test_without_the_research_flag_a_position_open_at_the_end_is_closed_and_counted_as_before(tmp_path):
    res = run(make_store(tmp_path), [strategy([leg(dte=1)])], research=False)
    assert res.unresolved == []
    t = one(res)
    assert t["exit_reason"] == "end_of_backtest" and t["exit_requested_ts"] is None


# ------------------------------------------------------------------------------------------------------------- partial sessions

def test_a_position_open_on_a_session_stored_in_part_is_priced_from_its_stored_prints_and_flagged(tmp_path):
    # D2 is stored in part. The call expiring on D3, bought on D1, is sold on D2 at 11:00 from the D2 print, as on any session;
    # no entry is taken on D2 (two positions may be open, so the 10:00 signal of D2 is not held back by the first)
    st = make_store(tmp_path, partial=(D2,))
    res = run(st, [strategy([leg(dte=2)], {"time_exit": {"enabled": True, "time": "11:00", "dte_lte": 1}}, max_open=2)], end=D2)
    t = one(res)
    (l,) = t["legs"]
    assert "held_through_partial_session" in t["flags"]
    assert t["exit_kind"] == "on_time" and t["exit_time"].startswith(f"{D2.isoformat()}T11:00")
    assert l["exit_price"] == pytest.approx(px(D2, 660, 500.0, "C", D3))
    sk = [s for s in skips(res) if cal.to_et(s["signal_t"] * 1_000_000_000).date() == D2]
    assert len(sk) == 1 and "stored only in part" in sk[0]["reason"] and sk[0]["kind"] == "no_option_data"


def test_a_position_on_complete_sessions_is_not_flagged(tmp_path):
    t = one(run(make_store(tmp_path), [strategy([leg(dte=2)], {"time_exit": {"enabled": True, "time": "11:00", "dte_lte": 1}})], end=D2))
    assert "held_through_partial_session" not in t["flags"]


# ---------------------------------------------------------------------------------------------------------- listed strikes

def test_at_the_money_is_the_nearest_listed_strike_even_when_it_has_not_traded_and_the_entry_is_skipped(tmp_path):
    # the 500 call (nearest to 500.20) first prints after 10:00: the entry is not moved to 501 or 499, it is skipped
    st = make_store(tmp_path, drop=lambda d, exp, k, right, m: d == D1 and (k, right) == (500.0, "C") and m <= 600)
    res = run(st, [strategy([leg()], time_exit("11:00"))])
    assert res.trades == []
    (s,) = skips(res)
    assert "had not traded in the five minutes before the entry" in s["reason"] and "500" in s["reason"]


def test_a_listed_strike_with_no_prints_that_session_still_counts_as_at_the_money(tmp_path):
    # the 500 call of D1 has an index row with status "empty" and no prints at all
    st = make_store(tmp_path, drop=lambda d, exp, k, right, m: d == D1 and (exp, k, right) == (D1, 500.0, "C"))
    res = run(st, [strategy([leg()], time_exit("11:00"))])
    assert res.trades == []
    (s,) = skips(res)
    assert "had not traded in the five minutes before the entry" in s["reason"]


def test_a_strike_that_is_not_listed_is_not_counted(tmp_path, monkeypatch):
    # no index row for the 500 call of D1: the strikes of the index are 499 and 501, and 501 is the nearer to 500.20
    st = make_store(tmp_path, unlisted=lambda d, exp, k, right: d == D1 and (exp, k, right) == (D1, 500.0, "C"))
    # of SPY it is known that every dollar near its price is listed for its next expirations: the 500 call existed and was never
    # downloaded, so the entry is not taken (V14, A4; until then this bought the 501)
    res = run(st, [strategy([leg()], time_exit("11:00"))])
    assert res.trades == []
    (s,) = skips(res)
    assert "a nearer strike may exist that is not stored" in s["reason"], s
    # of a symbol of which that is not known, the 500 put that is stored shows it: a strike is listed for calls and puts alike (V15; until then
    # this bought the 501, a contract further from the price than one the store itself knows to be listed)
    monkeypatch.setattr(SRC, "STRIKE_STEP", {})
    res = run(st, [strategy([leg()], time_exit("11:00"))])
    assert res.trades == [] and "a nearer strike may exist that is not stored (500)" in skips(res)[0]["reason"]
    # where nothing in the store names the 500, only what the index names is counted
    st = make_store(tmp_path / "neither", unlisted=lambda d, exp, k, right: (d, exp, k) == (D1, D1, 500.0))
    (l,) = one(run(st, [strategy([leg()], time_exit("11:00"))]))["legs"]
    assert l["strike"] == 501.0


@pytest.mark.parametrize("value,unit,strike", [(1, "strikes", 501.0), (-1, "strikes", 499.0), (1.0, "points", 501.0), (-1.0, "points", 499.0)])
def test_an_offset_is_counted_over_the_listed_strikes(tmp_path, value, unit, strike):
    (l,) = one(run(make_store(tmp_path), [strategy([leg(value=value, unit=unit)], time_exit("11:00"))]))["legs"]
    assert l["strike"] == strike


@pytest.mark.parametrize("value,unit", [(0.5, "points"), (2, "strikes"), (3.0, "points")])
def test_an_offset_that_lands_on_no_listed_strike_takes_no_other_strike(tmp_path, value, unit):
    res = run(make_store(tmp_path), [strategy([leg(value=value, unit=unit)], time_exit("11:00"))])
    assert res.trades == []
    assert len(skips(res)) == 1


@pytest.mark.parametrize("gap", [range(571, 601), range(590, 601)], ids=["nothing_traded_yet", "nothing_traded_for_ten_minutes"])
def test_a_chosen_contract_that_had_not_traded_is_said_to_be_so_when_no_contract_of_its_expiration_had_traded_either(tmp_path, gap):
    # every contract expiring on D1 is silent at 10:00 (SPY 2024-01-18 at 09:35: the same-day contracts first print at 11:36). The
    # reason is the listed-strike rule's, naming the contract chosen, as when the rest of the chain had traded (section 2)
    st = make_store(tmp_path, drop=lambda d, exp, k, right, m: d == D1 and exp == D1 and m in gap)
    res = run(st, [strategy([leg()], time_exit("11:00"))])
    assert res.trades == []
    (s,) = skips(res)
    assert "the chosen contract, the 500 call expiring 2024-03-04, had not traded in the five minutes before the entry" in s["reason"]
    assert plain_reason(s["kind"], s["reason"], 1) == "the chosen contract had not traded in the five minutes before the entry"


def test_an_expiration_with_no_listed_contract_is_said_so_when_no_contract_had_traded_either(tmp_path):
    # nothing expiring on D1 is in the index, and nothing at all has printed by 10:00: the moment is counted under the index's
    # reason (section 7), as it is when other contracts had traded, not as "no recorded price"
    st = make_store(tmp_path, drop=lambda d, exp, k, right, m: d == D1 and m <= 600, unlisted=lambda d, exp, k, right: d == D1 and exp == D1)
    res = run(st, [strategy([leg()], time_exit("11:00"))])
    assert res.trades == []
    (s,) = skips(res)
    assert s["kind"] == "contract_not_stored" and "no exact 0DTE expiration in the stored chain" in s["reason"]
    assert plain_reason(s["kind"], s["reason"], 1) == "no contract with that expiration"


def test_without_the_listed_strike_rule_a_silent_chain_keeps_the_older_words(tmp_path):
    st = make_store(tmp_path, drop=lambda d, exp, k, right, m: d == D1 and exp == D1 and m <= 600)
    res = run(st, [strategy([{**leg(), "strike": {"method": "delta", "value": 0.5}}], time_exit("11:00"))])
    assert res.trades == []
    (s,) = skips(res)
    assert "had not traded in the five minutes before the entry" not in s["reason"]


# ------------------------------------------------------------------------------------------------- targets and stops at equality

def _step(before: float, after: float, at: int):
    """The 500 call expiring on D1 prints `before` until the bar ending at minute `at`, and `after` from then on."""
    return lambda d, exp, k, right, m: (before if m < at else after) if (d, exp, k, right) == (D1, D1, 500.0, "C") else None


@pytest.mark.parametrize("entry,later", [(1.10, 1.65), (1.34, 2.01), (2.24, 3.36)])
def test_a_profit_target_is_met_at_a_gain_exactly_equal_to_it_though_floats_put_it_a_hair_below(tmp_path, entry, later):
    # (later - entry) / entry is exactly 50% in decimals and 49.99999999999998% in floats (SPY 2025-03-27, 3.09 less 3% against
    # 1.9982, was taken seven minutes late at the next higher print)
    assert (later * 100 - entry * 100) / (entry * 100) * 100 < 50
    st = make_store(tmp_path, price=_step(entry, later, 630))
    t = one(run(st, [strategy([leg()], {"profit_target": {"enabled": True, "mode": "pct", "value": 50}, **time_exit("11:00")})]))
    (l,) = t["legs"]
    assert l["entry_print"] == pytest.approx(entry) and l["exit_print"] == pytest.approx(later)
    assert t["exit_reason"] == "profit_target" and t["exit_requested_ts"] == et_epoch(D1, "10:30") and t["exit_ts"] == et_epoch(D1, "10:30")
    assert t["exit_kind"] == "on_time"


def test_a_stop_is_met_at_a_loss_exactly_equal_to_it(tmp_path):
    st = make_store(tmp_path, price=_step(2.00, 1.00, 630))
    t = one(run(st, [strategy([leg()], {"stop_loss": {"enabled": True, "mode": "pct", "value": 50}, **time_exit("11:00")})]))
    assert t["exit_reason"] == "stop_loss" and t["exit_ts"] == et_epoch(D1, "10:30")


def test_a_gain_a_cent_short_of_the_target_does_not_meet_it(tmp_path):
    st = make_store(tmp_path, price=_step(1.10, 1.64, 630))
    t = one(run(st, [strategy([leg()], {"profit_target": {"enabled": True, "mode": "pct", "value": 50}, **time_exit("11:00")})]))
    assert t["exit_reason"] == "time_exit" and t["exit_ts"] == et_epoch(D1, "11:00")
