"""V14, the comparison and the names after the second review. Every expected number here is worked out by hand beside it.

Pins down: the rows without the best trades follow the slippage and the days that are chosen; a day on which a plan's own limit kept
it out is a day on which it made $0, and the other's profit of that day counts; a strategy without a trade is named and never
ranked; counts of days always belong to the stretch they are given for; a name never says another trade than the one tested."""
from __future__ import annotations

import pytest

from strata.plan import sidebyside as S
from strata.plan import whatif as WF
from tests.test_v12_compare import _leg, _record, _trade

DAYS = ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08", "2024-01-09", "2024-01-10", "2024-01-11", "2024-01-12", "2024-01-16"]
CALENDAR = lambda _symbol: ["2023-12-29", *DAYS, "2024-01-17"]  # noqa: E731


def run_(rid: str, made: dict[str, float], asked: list[str] | None = None, days: list[str] = DAYS, skipped: list[dict] | None = None, sold: dict[str, float] | None = None, **plan) -> dict:
    """A finished backtest: what it made on each day, the days it asked for a trade on, and why some were not made. `sold`: the price each
    option bought at 1.00 was sold at, so that other slippage can be worked out from it."""
    trades = [_trade(k + 1, d, x, **({"legs": [_leg("buy", 1.0, sold[d])]} if sold else {})) for k, (d, x) in enumerate(made.items())]
    r = _record(rid, trades, **plan)
    r["period"] = {"tested": {"start": days[0], "end": days[-1], "sessions": len(days)}}
    r["entries"] = {"skipped": skipped or []}
    r["_raw"]["moments"] = [{"position": "only", "date": d, "minute": 575} for d in (asked or made)]
    r["_raw"]["equity"] = [[d, 100000.0] for d in days]
    return r


# ------------------------------------------------------------------------------------------------ without the best trades
# one option bought at 1.00 each day and sold at these prices, without a commission
SOLD = dict(zip(DAYS, [2.00, 1.50, 0.50, 1.00, 0.80]))
AS_RUN = {"2024-01-02": 100.0, "2024-01-03": 50.0, "2024-01-04": -50.0, "2024-01-05": 0.0, "2024-01-08": -20.0}   # +80 in all
# at 10%: bought at 1.10, sold at 1.80, 1.35, 0.45, 0.90 and 0.72: +70, +25, -65, -20, -38, which is -28 in all


def test_without_the_best_trades_follows_the_slippage_that_was_chosen():
    recs = [run_("a", AS_RUN, sold=SOLD), run_("b", AS_RUN, sold=SOLD)]
    v = S.page(recs, {"slippage_percent": 10.0}, calendar=CALENDAR)
    f = v["scopes"]["full"]["items"]["a"]
    assert f["net"] == pytest.approx(-28.0)
    fewer = {r["id"]: r for r in f["what_if"]["trades"]}
    assert fewer["best1"]["net"] == pytest.approx(-98.0) and fewer["best1"]["dates"] == ["2024-01-02"]   # -28 less 70
    assert fewer["best3"]["net"] == pytest.approx(-103.0) and fewer["best3"]["dates"] == ["2024-01-02", "2024-01-03", "2024-01-05"]  # -65 and -38 are left
    as_run = S.page(recs, calendar=CALENDAR)["scopes"]["full"]["items"]["a"]["what_if"]
    assert [round(r["net"], 2) for r in as_run["trades"]] == [-20.0, -70.0]
    # what was run and the rows of other slippage never move with the choice
    assert f["what_if"]["asked"] == as_run["asked"] and f["what_if"]["costs"] == as_run["costs"]


def test_taking_the_best_trade_away_never_looks_like_an_improvement():
    for slip in (0.0, 1.0, 3.0, 5.0, 10.0):
        f = S.page([run_("a", AS_RUN, sold=SOLD), run_("b", AS_RUN, sold=SOLD)], {"slippage_percent": slip}, calendar=CALENDAR)["scopes"]["full"]["items"]["a"]
        best = max((0.9 if slip == 10 else 1 - slip / 100) * SOLD[d] * 100 - (100 + slip) for d in SOLD)
        assert best > 0 and f["what_if"]["trades"][0]["net"] == pytest.approx(f["net"] - best)


def test_where_other_costs_cannot_be_worked_out_the_rows_stay_with_the_figures_shown():
    held = run_("b", AS_RUN, sold=SOLD, size={"type": "risk_percent", "value": 1})
    v = S.page([run_("a", AS_RUN, sold=SOLD), held], {"slippage_percent": 10.0}, calendar=CALENDAR)
    f = v["scopes"]["full"]["items"]["b"]
    assert not next(i for i in v["items"] if i["id"] == "b")["recosted"] and f["net"] == pytest.approx(80.0) and f["what_if"]["trades"][0]["net"] == pytest.approx(-20.0)


def test_other_costs_and_the_best_trades_of_only_the_days_all_traded():
    """B traded on the first, third and fifth day. A made +100, -50 and -20 on them as run, and +70, -65 and -38 at 10%."""
    three = ["2024-01-02", "2024-01-04", "2024-01-08"]
    b = run_("b", {d: AS_RUN[d] for d in three}, sold={d: SOLD[d] for d in three})
    v = S.page([run_("a", AS_RUN, sold=SOLD), b], calendar=CALENDAR)
    w = v["scopes"]["common"]["items"]["a"]["what_if"]
    assert v["scopes"]["common"]["sessions"] == 3 and v["scopes"]["common"]["items"]["a"]["net"] == pytest.approx(30.0)
    nets = {r["slippage_percent"]: r["net"] for r in w["costs"]}
    # at 0, 1, 3, 5 and 10%: three options bought at 1.00 and sold for 3.30 in all, which is 330(1 - s) - 300(1 + s)
    assert nets == pytest.approx({0.0: 30.0, 1.0: 23.7, 3.0: 11.1, 5.0: -1.5, 10.0: -33.0})
    assert [r["net"] for r in w["trades"]] == pytest.approx([-70.0])   # three trades: the best one can be taken away, not the best three
    ten = S.page([run_("a", AS_RUN, sold=SOLD), b], {"slippage_percent": 10.0}, calendar=CALENDAR)["scopes"]["common"]["items"]["a"]
    assert ten["net"] == pytest.approx(-33.0) and ten["what_if"]["trades"][0]["net"] == pytest.approx(-103.0)
    assert {r["slippage_percent"]: r["net"] for r in v["scopes"]["full"]["items"]["a"]["what_if"]["costs"]}[10.0] == pytest.approx(-28.0)


# ------------------------------------------------------------------------------------------------ the one line under the other costs
def one_trade(legs: list[dict], pnl: float, percent: float = 0.0, dollars: float = 0.0, **plan) -> dict:
    return _record("a", [_trade(1, "2024-01-02", pnl, legs=legs)], costs={"commission_per_contract": 0.0, "slippage_percent": percent, "slippage_dollars": dollars}, **plan)


def test_exactly_nothing_is_not_called_a_loss():
    settled = WF.rows(one_trade([_leg("buy", 2.0, None, exit_reason="cash_settled", exit_price=2.10)], 4.0, 3.0))   # 210 - 200(1 + s): 10, 8, 4, 0, -10
    assert [round(r["net"], 6) for r in settled["costs"]] == [10.0, 8.0, 4.0, 0.0, -10.0]
    assert WF.sentence(settled) == "It would have broken even at 5% slippage and lost money at 10% slippage."
    level = WF.rows(one_trade([_leg("buy", 2.0, 2.0)], -12.0, 3.0))                                                  # 200(1 - s) - 200(1 + s): 0, -4, -12, -20, -40
    assert [round(r["net"], 6) for r in level["costs"]] == [0.0, -4.0, -12.0, -20.0, -40.0]
    assert WF.sentence(level) == "It breaks even without slippage and loses at every other one shown."
    two = _record("a", [_trade(1, "2024-01-02", 100.0), _trade(2, "2024-01-03", 0.0)])
    assert WF.sentence(WF.rows(two)) == "One trade made all of the gain."


def test_slippage_in_dollars_is_named_on_every_row_that_still_charges_it():
    w = WF.rows(one_trade([_leg("buy", 1.0, 1.05)], -5.0, 0.0, 0.05))      # bought at 1.05, sold at 1.00: -5 at 0%, and +5 with no slippage at all
    assert w["costs"][0]["net"] == pytest.approx(-5.0) and [r["label"] for r in w["costs"][:2]] == ["0% plus $0.05 a share", "1% plus $0.05 a share"]
    assert WF.sentence(w) == "It loses at every slippage shown, each with its $0.05 a share on top."
    better = WF.rows(one_trade([_leg("buy", 1.0, 1.12)], -4.42, 5.0, 0.05))   # 107 - 105 = +2 at 0%, 105.88 - 106 = -0.12 at 1%
    assert WF.sentence(better) == "It would have made money at 0% slippage plus $0.05 a share."
    plain = WF.rows(one_trade([_leg("buy", 1.0, 1.01)], -5.0, 3.0))           # +1 at 0%, -1.01 at 1%
    assert WF.sentence(plain) == "It would have made money only without slippage."


def test_no_figure_at_a_slippage_that_turns_a_credit_into_a_debit():
    """Sold at 2.00 and bought at 1.80. At 5% that is 1.90 less 1.89, still a credit; at 10% 1.80 less 1.98, a debit, and a run gives no figure."""
    legs = [_leg("sell", 2.0, 1.0), _leg("buy", 1.8, 0.95)]
    r = one_trade(legs, 0.0, exits={"stop_loss": {"multiple": 3}, "time": {"clock": "15:00"}})
    r["_trades"][0]["trigger_basis"] = "recorded"
    w = WF.rows(r)
    assert [c["slippage_percent"] for c in w["costs"]] == [0.0, 1.0, 3.0, 5.0]
    assert w["why_not"] == "At 10% slippage, 1 of its trades would have opened for a debit where its target or stop is written for a credit (or the reverse). A run at that slippage gives no figure either."
    r["plan"]["exits"] = {"stop_loss": {"percent": 100}, "time": {"clock": "15:00"}}      # a percentage means the same for both
    assert [c["slippage_percent"] for c in WF.rows(r)["costs"]] == [0.0, 1.0, 3.0, 5.0, 10.0]


@pytest.mark.parametrize("exits, said", [
    ({"flat_at": "16:00"}, "Other costs of a futures backtest are not worked out on paper. Change its costs and run it again."),
    ({"stop": {"points": 20}, "flat_at": "16:00"}, "The stop and the target of a futures trade are placed from its filled price"),
])
def test_a_futures_plan_without_a_stop_is_not_told_about_its_stop(exits, said):
    r = {"result_id": "a", "kind": "backtest", "status": "confirmed", "asset_class": "future", "plan": {"exits": exits, "costs": {"slippage_ticks": 1}}, "_trades": [{"id": 1, "pnl": 10.0, "entry_date": "2024-01-02"}]}
    assert WF.rows(r)["why_not"].startswith(said)
