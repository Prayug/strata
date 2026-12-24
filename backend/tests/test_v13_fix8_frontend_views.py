"""V13 fix8 (page integrator): fields the result pages read, worked out by the server when a stored record is read.

- a comparison's items say where each backtest comes from (created, engine_version, run_again_from; users r2 A5);
- a backtest view gives the dates of its largest fall from the stored daily account, never as a new stored figure (users r2 A6);
- the answer's lead runs from the first trade to the last, not from the tested period's first session (users r2 D3).

All records here are synthetic, written for these tests."""
from __future__ import annotations

from strata.plan import insight as I
from strata.plan import library as L


def _bt(rid: str, origin: dict | None, engine: str | None) -> dict:
    return {"result_id": rid, "kind": "backtest", "status": "confirmed", "created": f"2026-12-11T0{rid[-1]}:00:00+00:00",
            "engine_version": engine, "origin": origin}


def test_compared_items_carry_when_and_by_which_engine_each_was_made_and_what_it_was_run_again_from(monkeypatch):
    recs = {"aaaaaaaaaaa1": _bt("aaaaaaaaaaa1", {"via": "website", "run_again_from": None}, "7.2.3"),
            "aaaaaaaaaaa2": _bt("aaaaaaaaaaa2", {"via": "website", "run_again_from": "aaaaaaaaaaa1"}, "7.2.4"),
            "aaaaaaaaaaa3": _bt("aaaaaaaaaaa3", None, None)}  # a record made before origin and engine were stored
    monkeypatch.setattr(L, "record", lambda rid: recs[rid])
    monkeypatch.setattr(L.I, "confirmed", lambda r: True)
    monkeypatch.setattr("strata.plan.sidebyside.page", lambda rs, *rest: {"items": [{"id": r["result_id"]} for r in rs]})
    monkeypatch.setattr(L, "subtitles", lambda: {})
    items = {it["id"]: it for it in L.compare_view(list(recs))["items"]}
    assert items["aaaaaaaaaaa1"]["engine_version"] == "7.2.3" and items["aaaaaaaaaaa1"]["run_again_from"] is None
    assert items["aaaaaaaaaaa2"]["run_again_from"] == "aaaaaaaaaaa1"
    assert items["aaaaaaaaaaa2"]["created"] == "2026-12-11T02:00:00+00:00" and items["aaaaaaaaaaa2"]["engine_version"] == "7.2.4"
    assert items["aaaaaaaaaaa3"]["engine_version"] is None and items["aaaaaaaaaaa3"]["run_again_from"] is None


def _equity_record(equity: list, dd: float, capital: float = 10_000.0) -> dict:
    return {"kind": "backtest", "status": "confirmed", "plan": {"account": {"capital": capital}},
            "figures": {"max_drawdown_dollars": dd}, "_raw": {"equity": equity}}


def test_the_largest_falls_peak_low_and_recovery_dates_come_from_the_stored_daily_account():
    eq = [["2024-01-02", 10_100.0], ["2024-01-03", 10_400.0], ["2024-01-04", 9_900.0], ["2024-01-05", 9_700.0],
          ["2024-01-08", 10_200.0], ["2024-01-09", 10_450.0]]
    got = L.drawdown_dates(_equity_record(eq, 700.0))  # 10,400 on 3 Jan down to 9,700 on 5 Jan, back above 10,400 on 9 Jan
    assert got == {"peak_date": "2024-01-03", "trough_date": "2024-01-05", "recovered_date": "2024-01-09"}


def test_a_fall_from_the_starting_balance_has_no_peak_day_and_one_never_recovered_says_so():
    eq = [["2024-01-02", 9_500.0], ["2024-01-03", 9_800.0], ["2024-01-04", 9_900.0]]
    assert L.drawdown_dates(_equity_record(eq, 500.0)) == {"peak_date": None, "trough_date": "2024-01-02", "recovered_date": None}


def test_no_dates_are_given_when_the_walk_does_not_give_the_stored_drawdown():
    eq = [["2024-01-02", 10_100.0], ["2024-01-03", 9_900.0]]
    assert L.drawdown_dates(_equity_record(eq, 450.0)) is None  # the walk gives $200: another fall than the figure shown
    assert L.drawdown_dates(_equity_record([], 450.0)) is None


def test_the_answers_lead_runs_from_the_first_trade_to_the_last_not_from_the_periods_first_session():
    rec = {"kind": "backtest", "status": "confirmed", "figures": {},
           "period": {"tested": {"start": "2024-01-18", "end": "2024-06-28"}},
           "_trades": [{"entry_date": "2024-01-22", "pnl": 120.0}, {"entry_date": "2024-03-01", "pnl": -40.0},
                       {"entry_date": "2024-02-05", "pnl": 10.0}]}
    lead = I._answer_backtest(rec)["lead"]
    assert lead.startswith("Over 3 trades from 22 Jan 2024 to 1 Mar 2024 "), lead
    assert "18 Jan 2024" not in lead
