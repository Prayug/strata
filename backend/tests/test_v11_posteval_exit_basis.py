"""V11, after the evaluation (second repair review, compiler_and_engine_record R1-R4): the record of how a leg was closed.

A leg's `exit_basis` says when its exit price is not a recorded price:
  null                       the price the run used at the exit time (a recorded price, or a theoretical price on theoretical prices)
  "expiration_value"         the whole leg was closed at its expiration, at the contract's value there
  "partly_expiration_value"  part was closed earlier at the prices the run used, the rest at its expiration; the price is the
                             average over the contracts
  "assignment_value"         the whole leg was closed by early assignment at its intrinsic value against the session's close
  "partly_assignment_value"  part was closed earlier at the prices the run used, the rest by early assignment at its intrinsic
                             value; the price is the average over the contracts

The review found the averaged price of a leg partly sold by an exit stage labelled as the value at expiration (R1), an early
assignment labelled with the last recorded mark as its trade print (R4), the execution log comparing values at expiration with
the last stored bar and reporting them as "stored bar differs" (R2), and the trade rows saying "trade print" for such exits (R3).
The re-check of those corrections (engine_record N1) found a short leg partly bought back by a stage and then assigned early
labelled as assigned whole, with every contract counted at the assignment value in its exit price and leg profit.

The store is the one of test_v11_posteval_engine: SPY flat at 500 until 12:00 and 505 after, same-day and next-day call prints
ending at 10:00, 12:00, 12:59, 13:00, 14:00, 15:59 and 16:00."""
from __future__ import annotations

import pytest

from strata.engine.engine import run_backtest
from tests.test_v11_posteval_engine import EARLY, REGULAR, call_price, config, make_store, option_legs, sold_at, trade_on


def two_contracts(cfg: dict, stage: dict | None = None) -> dict:
    s = cfg["strategies"][0]
    s["sizing"] = {"method": "fixed", "contracts": 2}
    if stage:
        s["exits"]["stages"] = [stage]
    return cfg


HALF_AT_NOON = {"name": "half", "when": "time >= 720", "close_pct": 50}


# ----------------------------------------------------------------------------- R1: a leg partly sold, then closed at its expiration
def test_a_leg_half_sold_by_a_stage_then_sold_at_the_expiration_close_is_partly_an_expiration_value(tmp_path):
    cfg = two_contracts(config(REGULAR, {"time_exit": {"enabled": True, "time": "16:00", "dte_lte": None}}, end=EARLY), HALF_AT_NOON)
    t = trade_on(run_backtest(cfg, store=make_store(tmp_path / "market")), REGULAR)
    sold_at(t, REGULAR, "16:00", "time_exit")
    assert "scaled_out" in t["flags"] and t["stage_exits"]
    [l] = option_legs(t)
    sale = call_price(REGULAR, 720, 500.0, REGULAR)  # one contract sold at the 12:00 print
    assert l["contracts"] == 2 and l["exit_price"] == pytest.approx((sale + 5.0) / 2)  # the other at 505 - 500 at the close
    assert l["exit_basis"] == "partly_expiration_value"


def test_a_leg_half_sold_by_a_stage_then_exercised_is_partly_an_expiration_value(tmp_path):
    cfg = two_contracts(config(REGULAR, {}, end=EARLY), HALF_AT_NOON)
    cfg["execution"]["physical_settlement"] = "close_next_open"  # engine 7.1.0: the default is now "intrinsic"; delivery is asked for
    t = trade_on(run_backtest(cfg, store=make_store(tmp_path / "market")), REGULAR)
    [l] = option_legs(t)
    assert l["exit_reason"] == "exercised" and l["exit_price"] == pytest.approx((call_price(REGULAR, 720, 500.0, REGULAR) + 5.0) / 2)
    assert l["exit_basis"] == "partly_expiration_value"


def test_a_leg_half_sold_by_a_stage_then_sold_before_its_expiration_has_no_exit_basis(tmp_path):
    cfg = two_contracts(config(REGULAR, {"time_exit": {"enabled": True, "time": "14:00", "dte_lte": None}}, end=EARLY), HALF_AT_NOON)
    t = trade_on(run_backtest(cfg, store=make_store(tmp_path / "market")), REGULAR)
    [l] = option_legs(t)
    assert "scaled_out" in t["flags"] and l["exit_basis"] is None


def test_a_whole_leg_sold_at_the_expiration_close_is_still_an_expiration_value(tmp_path):
    cfg = two_contracts(config(REGULAR, {"time_exit": {"enabled": True, "time": "16:00", "dte_lte": None}}, end=EARLY))
    [l] = option_legs(trade_on(run_backtest(cfg, store=make_store(tmp_path / "market")), REGULAR))
    assert l["contracts"] == 2 and l["exit_basis"] == "expiration_value"


# ----------------------------------------------------------------------------- R4: early assignment
def early_assigned(tmp_path) -> tuple[dict, dict]:
    """A short next-session 495 call sold at 10:00 on 11-27. At the close SPY is 505: the call is 10 in the money and its last
    print is 11.61, 1.61 above that, under the assignment threshold set here, so it is assigned that evening."""
    cfg = config(REGULAR, {"time_exit": {"enabled": False}}, dte=1, end=EARLY, offset=-5.0)
    cfg["strategies"][0]["legs"][0]["side"] = "sell"
    cfg["execution"]["assignment_extrinsic_threshold"] = 2.0
    t = trade_on(run_backtest(cfg, store=make_store(tmp_path / "market")), REGULAR)
    [l] = option_legs(t)
    return t, l


def test_an_early_assigned_leg_is_an_assignment_value(tmp_path):
    t, l = early_assigned(tmp_path)
    assert (l["strike"], l["expiration"], l["exit_reason"]) == (495.0, EARLY.isoformat(), "early_assignment")
    assert l["exit_price"] == pytest.approx(10.0)  # its intrinsic value against the close, not a trade
    assert l["exit_print"] == pytest.approx(call_price(REGULAR, 960, 495.0, EARLY))  # the last recorded mark, kept as it was
    assert l["exit_basis"] == "assignment_value"
    assert all(x["exit_basis"] is None for x in t["legs"] if x.get("kind") == "stock")


def partly_assigned(tmp_path) -> tuple[dict, dict]:
    """The short 495 call of early_assigned, 2 contracts, one bought back by a stage at the 12:00 print (SPY still at 500); the
    other is assigned that evening at its intrinsic value, 505 - 495."""
    cfg = config(REGULAR, {"time_exit": {"enabled": False}}, dte=1, end=EARLY, offset=-5.0)
    cfg["strategies"][0]["legs"][0]["side"] = "sell"
    cfg["execution"]["assignment_extrinsic_threshold"] = 2.0
    t = trade_on(run_backtest(two_contracts(cfg, HALF_AT_NOON), store=make_store(tmp_path / "market")), REGULAR)
    [l] = option_legs(t)
    return t, l


def test_a_leg_partly_bought_back_by_a_stage_then_assigned_early_is_partly_an_assignment_value(tmp_path):
    # engine_record N1: before, exit_price was 10.0 (every contract at the assignment value), the leg profit counted both
    # contracts at it, and the leg was labelled "assignment_value"
    t, l = partly_assigned(tmp_path)
    assert l["exit_reason"] == "early_assignment" and l["contracts"] == 2 and [x["units"] for x in t["stage_exits"]] == [1]
    bought_back = call_price(REGULAR, 720, 495.0, EARLY)
    assert l["exit_price"] == pytest.approx((bought_back + 10.0) / 2)
    assert l["pnl"] == pytest.approx(100 * (l["entry_price"] - bought_back) + 100 * (l["entry_price"] - 10.0))
    assert l["exit_basis"] == "partly_assignment_value"


# ----------------------------------------------------------------------------- R2: the execution log
def fills_of(trades: list[dict], store, monkeypatch) -> dict:
    import strata.api.db as DB
    import strata.api.results as RS
    from strata.research import performance as PF
    monkeypatch.setattr(DB, "get_run", lambda rid: {"config": {}})
    monkeypatch.setattr(RS, "load_trades", lambda rid: trades)
    return PF.fills("r", store)


def without_exit_basis(trades: list[dict]) -> list[dict]:
    """The trades as code older than exit_basis stored them."""
    return [{**t, "legs": [{k: v for k, v in l.items() if k != "exit_basis"} for l in t["legs"]]} for t in trades]


@pytest.mark.parametrize("older", [False, True])
def test_the_execution_log_reports_a_clock_sale_at_the_expiration_close_as_a_value_not_a_mismatched_fill(tmp_path, monkeypatch, older):
    st = make_store(tmp_path / "market")
    res = run_backtest(config(REGULAR, {"time_exit": {"enabled": True, "time": "16:00", "dte_lte": None}}, end=EARLY), store=st)
    t = trade_on(res, REGULAR)
    f = fills_of(without_exit_basis([t]) if older else [t], st, monkeypatch)
    entry, out = f["fills"]
    assert entry["action"] == "entry" and entry["matches_stored_bar"] is True
    # before: action "exit", price_source "trade_print", print_used 5.0 compared with the 15:59 bar (5.39) and "stored bar differs"
    assert out["action"] == "settlement" and out["price_source"] == "intrinsic value at expiration" and out["print_used"] is None
    assert "matches_stored_bar" not in out and "stored_bar_close" not in out and out["fill_price"] == pytest.approx(5.0)
    assert "closed at the close of its expiration session (time exit)" in out["note"]
    assert (f["checked_against_stored_bars"], f["matching"], f["settled_at_expiration"]) == (1, 1, 1)


@pytest.mark.parametrize("older", [False, True])
def test_the_execution_log_does_not_compare_an_averaged_exit_with_a_stored_bar(tmp_path, monkeypatch, older):
    st = make_store(tmp_path / "market")
    cfg = two_contracts(config(REGULAR, {"time_exit": {"enabled": True, "time": "16:00", "dte_lte": None}}, end=EARLY), HALF_AT_NOON)
    t = trade_on(run_backtest(cfg, store=st), REGULAR)
    f = fills_of(without_exit_basis([t]) if older else [t], st, monkeypatch)
    _entry, out = f["fills"]
    assert out["action"] == "exit" and out["price_source"] == "average of an earlier close and the value at expiration" and out["print_used"] is None
    assert "part of this leg was closed earlier at the prices the run used and the rest at its expiration" in out["note"]
    assert "matches_stored_bar" not in out
    assert (f["checked_against_stored_bars"], f["matching"], f["settled_at_expiration"], f["partly_at_expiration"]) == (1, 1, 0, 1)


@pytest.mark.parametrize("older", [False, True])
def test_the_execution_log_reports_an_early_assignment_as_an_assignment(tmp_path, monkeypatch, older):
    t, _l = early_assigned(tmp_path)
    f = fills_of(without_exit_basis([t]) if older else [t], make_store(tmp_path / "market2"), monkeypatch)
    out = [r for r in f["fills"] if r["action"] != "entry"]
    assert [(r["action"], r["price_source"], r["print_used"]) for r in out] == [("assignment", "intrinsic value at assignment", None)]
    assert f["assigned_early"] == 1 and f["checked_against_stored_bars"] == 1


def test_the_execution_log_reports_a_leg_partly_closed_then_assigned_early_as_an_average(tmp_path, monkeypatch):
    t, l = partly_assigned(tmp_path)
    f = fills_of([t], make_store(tmp_path / "market2"), monkeypatch)
    [out] = [r for r in f["fills"] if r["action"] != "entry"]
    assert (out["action"], out["price_source"], out["print_used"], out["contracts"]) == ("exit", "average of an earlier close and the intrinsic value at assignment", None, 2)
    assert out["fill_price"] == pytest.approx(l["exit_price"]) and "matches_stored_bar" not in out
    assert "closed earlier at the prices the run used and the rest was assigned early" in out["note"]
    assert (f["partly_assigned_early"], f["assigned_early"], f["partly_at_expiration"]) == (1, 0, 0)


def test_a_stored_leg_partly_closed_then_assigned_early_is_still_read_as_an_assignment_value(tmp_path):
    # older code stored such a leg with every contract at the intrinsic value as its exit price; the reading says what that price is
    from strata.research.performance import exit_basis
    t, l = partly_assigned(tmp_path)
    [older] = without_exit_basis([t])
    [ol] = option_legs(older)
    assert exit_basis(ol, older) == "assignment_value"


def test_a_stored_trade_flagged_partial_exit_and_closed_at_its_expiration_is_read_as_partly_an_expiration_value(tmp_path):
    # engine_record N4: the "partial_exit" clause of the reading of older records. A whole leg sold at the expiration close,
    # stored without exit_basis and flagged as a partial exit (no stage), is read as partly closed earlier
    from strata.research.performance import exit_basis
    cfg = config(REGULAR, {"time_exit": {"enabled": True, "time": "16:00", "dte_lte": None}}, end=EARLY)
    [t] = without_exit_basis([trade_on(run_backtest(cfg, store=make_store(tmp_path / "market")), REGULAR)])
    [l] = option_legs(t)
    assert not t["stage_exits"] and exit_basis(l, t) == "expiration_value"
    flagged = {**t, "flags": [*t["flags"], "partial_exit"]}
    assert exit_basis(l, flagged) == "partly_expiration_value"


def test_the_execution_log_still_compares_an_ordinary_sale(tmp_path, monkeypatch):
    st = make_store(tmp_path / "market")
    t = trade_on(run_backtest(config(REGULAR, {"time_exit": {"enabled": True, "time": "14:00", "dte_lte": None}}, end=EARLY), store=st), REGULAR)
    for trades in ([t], without_exit_basis([t])):
        f = fills_of(trades, st, monkeypatch)
        _entry, out = f["fills"]
        assert out["action"] == "exit" and out["price_source"] == "trade_print" and out["matches_stored_bar"] is True
        assert (f["checked_against_stored_bars"], f["matching"], f["settled_at_expiration"]) == (2, 2, 0)


# ----------------------------------------------------------------------------- R3: the run's trade rows
def rows_of(trades: list[dict], monkeypatch) -> dict:
    from strata.research import views as V
    monkeypatch.setattr(V, "load_trades", lambda rid: trades)
    return V.observations({"id": "r", "kind": "backtest"}, {}, "all")


def test_the_trade_rows_say_when_an_exit_is_the_value_at_expiration(tmp_path, monkeypatch):
    st = make_store(tmp_path / "market")
    at_close = trade_on(run_backtest(config(REGULAR, {"time_exit": {"enabled": True, "time": "16:00", "dte_lte": None}}, end=EARLY), store=st), REGULAR)
    before = trade_on(run_backtest(config(REGULAR, {"time_exit": {"enabled": True, "time": "14:00", "dte_lte": None}}, end=EARLY), store=st), REGULAR)
    o = rows_of([at_close, before], monkeypatch)
    assert o["columns"][5:7] == ["price_source", "exit_basis"]
    assert [(r["price_source"], r["exit_basis"]) for r in o["rows"]] == [("trade_print", "expiration_value"), ("trade_print", None)]
    # a trade stored by older code says the same
    assert [r["exit_basis"] for r in rows_of(without_exit_basis([at_close, before]), monkeypatch)["rows"]] == ["expiration_value", None]
