"""V13 fix 7, users r2 A2 (C-5): a futures account went through zero and no page said so; the default $50,000 was unlabelled; margin
was nowhere said to be left out.

The record is read, never rewritten: `run.account_state` works the account out from a stored record each time it is read, so the
results the users saw (/r/5d035b108081: "From $50,000.00, the account ended at -$1,147.00") read correctly afterwards. The trades
entered after the account reached zero stay in the figures and are marked. Every record below is synthetic; no market data is read."""
from __future__ import annotations

import copy

import pytest


def _trade(i: int, day: str, pnl: float, entry: str, exit_: str) -> dict:
    return {"id": i, "trade_date": day, "entry_trade_date": day, "pnl": pnl, "gross": pnl + 5.0, "costs": 5.0, "commission": 4.5, "slippage": 0.5,
            "side": "long", "contracts": 1, "contract": "ESZ2026", "entry_time": entry, "exit_time": exit_, "entry_price": 6000.0,
            "exit_price": 6000.0 + pnl / 50.0, "exit_reason": "flat_at", "target_prices": []}


def _wiped_record(**over) -> dict:
    """SYNTHETIC: from $50,000 (Strata's default, the plan left it out), -$30,000 and -$25,000 take the account to -$5,000 on 3 Nov;
    two more trades follow on 4 and 5 Nov."""
    tr = [_trade(1, "2026-11-02", 2_000.0, "2026-11-02T14:30:00Z", "2026-11-02T20:30:00Z"),
          _trade(2, "2026-11-03", -30_000.0, "2026-11-03T14:30:00Z", "2026-11-03T16:30:00Z"),
          _trade(3, "2026-11-03", -27_000.0, "2026-11-03T17:00:00Z", "2026-11-03T20:30:00Z"),
          _trade(4, "2026-11-04", 1_000.0, "2026-11-04T14:30:00Z", "2026-11-04T20:30:00Z"),
          _trade(5, "2026-11-05", -500.0, "2026-11-05T14:30:00Z", "2026-11-05T20:30:00Z")]
    eq, start, out = 0.0, 50_000.0, []
    for d in ("2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05"):
        got = [t["pnl"] for t in tr if t["trade_date"] == d]
        eq += sum(got)
        out.append({"trade_date": d, "equity": start + eq, "realised": sum(got), "trades": len(got)})
    rec = {"result_id": "dddddddddddd", "kind": "backtest", "asset_class": "future", "status": "confirmed", "symbol": "ES", "check": {"agree": True},
           "plan": {"kind": "futures_backtest", "symbol": "ES", "account": {"equity": 50_000.0, "max_open_trades": 1}, "bar_minutes": 1, "exits": {}},
           "headline": "5 trades, net -$54,500.", "figures": {"trades": 5, "net_pnl": -54_500.0, "gross_pnl": -54_475.0, "slippage": 2.5,
                                                             "max_drawdown_dollars": 57_000.0},
           "equity": out, "_trades": tr, "notes": ["Data: SYNTHETIC."], "series": {"stored_trade_dates": 4}}
    rec.update(over)
    return rec


def test_a_wipe_out_is_found_from_the_stored_record_with_the_trade_and_the_later_trades_marked():
    from strata.futures.run import account_state
    rec = _wiped_record()
    before = copy.deepcopy(rec)
    a = account_state(rec)
    assert rec == before, "the record is read, never rewritten"
    assert a["wiped_out"] == {"date": "2026-11-03", "equity": -5_000.0, "trade_id": 3, "time": "2026-11-03T20:30:00Z"}
    assert a["after_wiped_out"] == [4, 5] and a["later_trades"] == 2 and a["later_net"] == 500.0
    assert "The account was wiped out on 3 Nov 2026" in a["wiped_words"]
    assert "the later trades could not have been placed" in a["wiped_words"]
    assert a["drawdown_percent"] == 114.0, "57,000 of a 50,000 account, as a percentage of the starting account"
    assert "not modelled" in a["margin_note"].lower()


def test_an_account_that_never_reached_zero_has_no_wipe_out_and_still_says_margin_and_the_start():
    from strata.futures.run import account_state
    rec = _wiped_record(plan={"kind": "futures_backtest", "account": {"equity": 100_000.0}}, account_start_given=True)
    a = account_state(rec)
    assert a["wiped_out"] is None and a["after_wiped_out"] == [] and a["wiped_words"] is None
    assert a["start"] == 100_000.0 and a["start_is_default"] is False and "the plan's own" in a["start_words"]
    assert a["drawdown_percent"] == 57.0
    assert "not modelled" in a["margin_note"].lower()


@pytest.mark.parametrize("given, default, known", [(False, True, True), (True, False, True), (None, True, False)])
def test_the_starting_balance_says_whether_it_was_strata_s_default(given, default, known):
    from strata.futures.run import account_state
    rec = _wiped_record() if given is None else _wiped_record(account_start_given=given)
    a = account_state(rec)
    assert a["start_is_default"] is default and a["start_known"] is known
    assert a["start_words"].startswith("$50,000, Strata's default") is default


def test_the_page_leads_with_the_wipe_out_marks_the_later_trades_and_keeps_every_stored_figure(monkeypatch):
    from strata.futures import web
    rec = _wiped_record()
    monkeypatch.setattr(web, "_record", lambda rid: copy.deepcopy(rec))
    page = web.result_page("dddddddddddd")
    assert page["headline"].startswith("The account was wiped out on 3 Nov 2026")
    assert page["headline"].endswith(rec["headline"]), "the stored headline follows, unchanged"
    assert [t["id"] for t in page["trades"] if t["after_wiped_out"]] == [4, 5]
    assert len(page["trades"]) == 5 and page["figures"]["net_pnl"] == -54_500.0, "no trade is dropped and no figure changes"
    acct = page["account"]
    assert acct["wiped_out"]["date"] == "2026-11-03" and acct["start_is_default"] is True and acct["drawdown_percent"] == 114.0
    assert any("not modelled" in n for n in page["notes"]) and any(n.startswith("Starting balance: $50,000, Strata's default") for n in page["notes"])


def test_every_futures_backtest_page_says_margin_is_not_modelled_even_without_a_wipe_out(monkeypatch):
    from strata.futures import web
    rec = _wiped_record(plan={"kind": "futures_backtest", "account": {"equity": 500_000.0}, "exits": {}})
    monkeypatch.setattr(web, "_record", lambda rid: copy.deepcopy(rec))
    page = web.result_page("dddddddddddd")
    assert page["headline"] == rec["headline"] and page["account"]["wiped_out"] is None
    assert any("not modelled" in n for n in page["notes"])


def test_a_withheld_backtest_gets_no_account_figures():
    from strata.futures.run import account_state
    assert account_state(_wiped_record(status="withheld")) is None


def test_the_run_keeps_whether_the_caller_s_plan_gave_the_starting_balance():
    """run.job cannot see it in the plan (the caller re-dumps the plan with the default filled in), so the caller says it."""
    from strata.futures import types as T
    from strata.futures.run import start_given
    assert start_given({"plan": {}, "account_start_given": False}) is False
    assert start_given({"plan": {}, "account_start_given": True}) is True
    assert start_given({"plan": {}}) is None and start_given({"plan": {}, "account_start_given": "no"}) is None
    # what a caller passes: whether the plan it parsed set account.equity itself
    assert "equity" not in T.Account().model_fields_set and "equity" in T.Account(equity=50_000).model_fields_set


def test_the_payload_a_caller_hands_to_the_run_says_whether_the_plan_wrote_the_starting_balance():
    """Parsed from a plan with no account (Strata's default) and one that wrote 50,000 itself: the plans dump alike, the payloads differ."""
    from strata.futures import plan as P
    from strata.futures import types as T
    base = {"kind": "futures_backtest", "symbol": "ES", "bar_minutes": 1, "direction": "long", "entry": {"type": "at_time", "at": {"clock": "09:35"}}, "size": {"contracts": 1},
            "exits": {"flat_at": {"clock": "15:30"}}}
    left_out = T.FuturesBacktest.model_validate(base)
    written = T.FuturesBacktest.model_validate({**base, "account": {"equity": 50_000}})
    assert P.plan_json(left_out)["account"] == P.plan_json(written)["account"]
    assert P.job_payload(left_out)["account_start_given"] is False
    assert P.job_payload(written)["account_start_given"] is True
