"""V14, third round: the figures and sentences of a result and of a comparison.

Hand-made records with numbers worked out by hand, and small made-up markets. Pins down: nothing is said about chance from a few trades or days,
or where the rare large loss (or win) that decides the rule may not have come yet, and what stands above agrees with the folds."""
from __future__ import annotations

import random
from datetime import date, timedelta

import pytest

from strata.plan import compare as CP
from strata.plan import insight as I
from strata.plan import schema as Sch
from strata.plan import sidebyside as S
from strata.plan import stats
from strata.plan import words as W
from tests.test_v12_compare import _leg, _record, _trade


def weekdays(n: int, start: str = "2024-01-02") -> list[str]:
    d, out = date.fromisoformat(start), []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def ran(rid: str, made: list[float], limit: float | None = 1000.0, days: list[str] | None = None, side: str = "sell", **plan) -> dict:
    """A confirmed record with one trade a day; `limit`: the most one trade could lose (None: not known)."""
    days = days or weekdays(len(made))
    ts = [_trade(k + 1, d, x, legs=[_leg(side, 1.0, 1.0)], entry_ts=k * 86400, exit_ts=k * 86400 + 3600) for k, (d, x) in enumerate(zip(days, made))]
    r = _record(rid, ts, **plan)
    mi = stats.trade_mean_interval(ts)
    r["figures"] = {"trades": len(ts), "net_pnl": sum(made), "average_pnl": sum(made) / len(made), "total_costs": 10.0, "largest_max_loss": limit,
                    "average_pnl_interval_95": [mi["low"], mi["high"]] if mi and mi["low"] is not None else None, "p_value": mi["p_value"] if mi else None, "t_stat": mi["t"] if mi else None}
    r["period"] = {"tested": {"start": days[0], "end": days[-1], "sessions": len(days)}}
    r["entries"] = {"skipped": []}
    r["_raw"]["moments"] = [{"position": "only", "date": d, "minute": 575} for d in days[:len(made)]]
    return r


def said(rec: dict) -> tuple[str | None, dict]:
    """The line on chance at the top of a result's page, and its folds by name."""
    ins = I.backtest(rec)
    top = W.conclusion({"kind": "backtest", "status": "confirmed", "backtest": {"figures": rec["figures"], "insight": ins}})
    return top["why"], {f["id"]: f for f in ins["findings"]}


CHANCE = ("more than chance", "than chance usually gives", "too close to zero")


# ----------------------------------------------------------------------------- 1: chance, from a few trades
@pytest.mark.parametrize("n, head", [(1, "Only 1 trade: "), (2, "Only 2 trades: "), (8, "Only 8 trades: "), (29, "Only 29 trades: ")])
def test_from_a_few_trades_nothing_is_said_about_chance(n, head):
    why, f = said(ran("a", [40.0 + k % 7 for k in range(n)]))
    assert why == head + "too few to tell this from luck."
    assert "chance" not in f and "does not include zero." not in f["sample"]["text"]
    if n < 10:
        assert f["sample"]["numbers"]["interval_95"] is None and "95% range for" not in f["sample"]["text"] and "no 95% range is given" in f["sample"]["text"]
    else:
        assert f["sample"]["numbers"]["interval_95"] is not None


def test_a_page_whose_folds_are_not_worked_out_says_the_same_of_a_few_trades():
    f = {"trades": 8, "net_pnl": 100.0, "total_costs": 1.0, "average_pnl_interval_95": [2.0, 18.0]}
    assert W.conclusion({"kind": "backtest", "status": "confirmed", "figures": f})["why"] == "Only 8 trades: too few to tell this from luck."


def test_wins_without_the_rare_large_loss_are_not_called_more_than_chance():
    made = [50.0 + k % 5 for k in range(43)] + [-450.0, -430.0]               # +2,236 - 880 = +1,356
    why, f = said(ran("a", made, limit=9783.70))
    assert why == "Only 2 of its 45 trades lost: too few losses to tell this from luck. One loss of the largest size possible ($9,783.70) would take back all it made."
    assert "tail" in f and "chance" not in f
    why, _ = said(ran("a", made, limit=450.0))                                  # 1,356 / 450 = 3.01: three such losses leave six dollars
    assert why.endswith("4 losses of the largest size possible ($450.00) would take back all it made.")
    why, _ = said(ran("a", [50.0 + k % 5 for k in range(45)], limit=None))
    assert why == "None of its 45 trades lost: too few losses to tell this from luck. The most one trade can lose is not known here, and one large loss can change this."


def test_a_few_large_wins_are_not_called_luck_or_skill():
    lost = [-50.0 - k % 5 for k in range(42)]                                   # -2,183
    why, f = said(ran("a", [*lost, 450.0, 470.0, 440.0], side="buy"))           # -823
    assert why == "Only 3 of its 45 trades won: too few wins to tell this from luck. 2 more wins like its best ($470.00) would make up all it lost."
    assert "lift" in f and "chance" not in f and "95% range" in f["sample"]["text"]
    why, _ = said(ran("a", [*lost, 1450.0, 1470.0, 1440.0], side="buy"))        # +2,177
    assert why == "Only 3 of its 45 trades won, and they carry the result: too few wins to tell this from luck."
    why, f = said(ran("a", lost, side="buy"))
    assert why == "None of its 42 trades won, so what a win would bring is not in here: too little to tell this from luck." and "chance" not in f
    why, f = said(ran("a", lost, side="sell"))                                  # an option sold for less than it costs to trade can only lose
    assert why == "The average trade lost $51.93, further below zero than chance usually gives." and "chance" in f


def test_enough_even_trades_are_still_judged_and_the_folds_agree():
    rng = random.Random(4)
    good, even = [30.0 + rng.gauss(0, 60) for _ in range(60)], [rng.gauss(0, 60) for _ in range(60)]
    why, f = said(ran("a", good))
    assert why.startswith("The average trade is above zero by more than chance usually gives.") and f["chance"]["text"].endswith("times in 100 by chance.") or "fewer than 1 time in 100" in f["chance"]["text"]
    why, f = said(ran("a", even))
    assert why.startswith("The average trade is too close to zero") and f["sample"]["numbers"]["contains_zero"] is True


def test_new_records_store_no_range_from_fewer_than_ten_trades():
    from strata.plan import backtest as B
    plan = Sch.Backtest.model_validate({"kind": "backtest", "symbol": "SPY", "period": {"start": "2024-01-02", "end": "2024-03-01"}, "entry": {"at": ["09:35"]},
                                        "legs": [{"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 0}}], "exits": {"hold_to_expiration": True}})
    f = lambda n: B.figures(plan, [{**_trade(k + 1, d, 40.0 + k), "max_loss": 100.0, "entry_ts": k * 86400, "exit_ts": k * 86400 + 60} for k, d in enumerate(weekdays(n))], [], None)  # noqa: E731
    assert f(9)["average_pnl_interval_95"] is None and f(9)["p_value"] is None
    assert f(10)["average_pnl_interval_95"] is not None


# ----------------------------------------------------------------------------- 1: chance, in a comparison
def two(a: list[float], b: list[float], la: float | None = 1000.0, lb: float | None = 1000.0, sb: str = "sell") -> dict:
    days = weekdays(max(len(a), len(b)))
    v = S.page([ran("a", a, la, days), ran("b", b, lb, days, side=sb, exits={"time": {"clock": "15:00"}})], calendar=lambda _s: days)
    return {**v["pairs"][0], "second": v["conclusion"]["second"]}


def noise(n: int, mean: float = 0.0, seed: int = 3) -> list[float]:
    rng = random.Random(seed)
    return [mean + rng.gauss(0, 60) for _ in range(n)]


def test_a_gap_over_a_few_days_is_not_set_against_chance():
    p = two(noise(8, 90), noise(8, 0, 5))
    e = p["every"]
    assert e["interval_95"] is None and e["p_value"] is None and "p_adjusted" not in e
    assert e["words"].endswith("a day ahead of B on average. That is too few days to tell the gap from luck.") and "likely range" not in e["words"]
    assert p["second"] == e["words"] and "chance" not in p["verdict"].lower().replace("no range or chance figure", "")
    p = two(noise(29, 90), noise(29, 0, 5))
    assert p["every"]["interval_95"] is not None and p["every"]["p_value"] is None and "Chance alone" not in p["every"]["words"]
    p = two(noise(60, 90), noise(60, 0, 5))
    assert p["every"]["p_value"] is not None and p["every"]["words"].endswith("Chance alone rarely gives a gap this size.")


def test_a_gap_that_rests_on_losses_that_have_not_come_is_not_set_against_chance():
    even = [20.0 + k % 3 for k in range(60)]
    e = two(even, noise(60), la=480.0)["every"]                                 # A never lost, and can lose 480 where it makes 21
    assert e["p_value"] is None and e["words"].endswith("None of A's 60 trades lost, and one large loss would change this: too little to tell the gap from luck.")
    e = two(even, [-20.0 - k % 3 for k in range(58)] + [900.0, 20.0], sb="buy")["every"]
    assert e["p_value"] is None and "too little to tell the gap from luck" in e["words"]
    # the days themselves: A is ahead on most by a little, and behind on a few by a lot
    e = two([25.0 + k % 3 for k in range(57)] + [-300.0] * 3, [1.0 + (k % 5) for k in range(60)], la=300.0)["every"]
    assert e["p_value"] is None and "too little to tell the gap from luck" in e["words"]


def test_a_chance_sentence_on_several_names_its_pairs_and_leaves_out_what_is_only_cost():
    days = weekdays(60)
    a, b = noise(60, 90), noise(60, 0, 5)
    at = lambda rid, made, fee, **kw: ran(rid, [x - fee for x in made], days=days, costs={"commission_per_contract": fee, "slippage_percent": 0.0, "slippage_dollars": 0.0}, **kw)  # noqa: E731
    def second(*recs):
        for r, fee in zip(recs, (0.0, 1.0, 0.0, 0.0)):
            for t in r["_trades"]:
                t["commissions"] = fee
        return S.page(list(recs), calendar=lambda _s: days)["conclusion"]["second"]
    one, dear = at("a", b, 0.0), at("b", b, 1.0)                                # the same trades, a dollar dearer
    assert second(one, dear, at("c", noise(60, 0, 9), 0.0, exits={"time": {"clock": "15:00"}})) == "Day by day, the gaps between A and C and between B and C are no larger than chance alone often gives."
    assert second(one, dear, at("c", a, 0.0, exits={"time": {"clock": "15:00"}})) == "Day by day, C is ahead of every other by more than chance alone often gives."
    assert second(one, dear) == "A and B make the same trades at different costs. B pays $1.00 a day more for them, so the gap is certain: it is cost, not luck."
    three = [ran(x, noise(60, m, s), days=days, exits={"time": {"clock": c}}) for x, m, s, c in (("a", 0, 5, "15:00"), ("b", 0, 9, "15:10"), ("c", 0, 12, "15:20"))]
    assert second(*three) == "Day by day, none is ahead of another by more than chance alone often gives."
    few = [ran(x, noise(8, m, s), days=days[:8], exits={"time": {"clock": c}}) for x, m, s, c in (("a", 0, 5, "15:00"), ("b", 0, 9, "15:10"), ("c", 90, 12, "15:20"))]
    assert second(*few) == "Day by day, 8 days are too few to tell any of the gaps from luck."
    mixed = [ran("a", [20.0 + k % 3 for k in range(60)], limit=900.0, days=days), *three[:2]]
    mixed[1]["result_id"], mixed[2]["result_id"] = "x", "y"
    assert second(*mixed) == "Day by day, the gap between B and C is no larger than chance alone often gives. There is too little to tell the gaps between A and B and between A and C from luck."


# ----------------------------------------------------------------------------- 3: prices nobody traded at
def test_a_result_on_modeled_prices_says_so_first():
    f = {"trades": 40, "net_pnl": 959.24, "total_costs": 40.76}
    lead = lambda used: W.conclusion({"kind": "backtest", "status": "confirmed", "backtest": {"figures": f, "prices": {"used": used}}})["lead"]  # noqa: E731
    assert lead("modeled") == "On modeled prices, an estimate: it made $959 after costs on 40 trades."
    assert lead("intraday") == lead("end_of_day") == "It made $959 after costs on 40 trades."
    r = ran("a", noise(40, 30))
    assert I.answer({**r, "prices": {"used": "modeled"}})["lead"].startswith("On modeled prices, an estimate: over 40 trades from ")


def test_a_comparison_says_which_of_them_rests_on_modeled_prices():
    days = weekdays(40)
    put = {"legs": [{"id": "p", "side": "sell", "right": "put", "strike": {"type": "atm"}, "expiration": {"days": 0}}]}
    call = {"legs": [{"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 0}}]}
    a, b, c = ran("a", noise(40, 9), days=days, **put), ran("b", noise(40, 5, 8), days=days, **put), ran("c", noise(40, 1, 9), days=days, **call)
    a["prices"], b["prices"], c["prices"] = {"used": "end_of_day"}, {"used": "modeled"}, {"used": "modeled"}
    page = lambda *rs: S.page([dict(r) for r in rs], calendar=lambda _s: days)  # noqa: E731
    v = page(a, b)
    assert [i["name"] for i in v["items"]] == ["End-of-day quotes", "Modeled prices"]
    assert v["conclusion"]["lead"].endswith(" B is on modeled prices, an estimate.")
    v = page(a, c)
    assert [i["name"].endswith("(modeled prices)") for i in v["items"]] == [False, True]
    v = page(b, c)
    assert v["conclusion"]["lead"].startswith("On modeled prices, an estimate: ") and "is on modeled" not in v["conclusion"]["lead"]
    assert "odeled" not in page(a, {**c, "prices": {"used": "end_of_day"}})["conclusion"]["lead"]


@pytest.mark.parametrize("source, said_", [("trade_print", "at a trade recorded in that minute."), ("quote", "at that day's end-of-day quote."), ("model", "at the modeled price of that minute.")])
def test_the_reason_of_an_exit_says_what_kind_of_price_it_was(source, said_):
    at = 1_706_800_000
    leg = {**_leg("sell", 1.0, 0.5), "price_source": source, "exit_print_age_seconds": 0}
    t = _trade(1, "2024-02-01", 50.0, legs=[leg], exit_kind="on_time", exit_requested_ts=at, exit_ts=at, exit_reason="time_exit")
    assert I.exit_detail(t)["note"].endswith(said_)
    f = {x["id"]: x["text"] for x in I.backtest({**ran("a", [50.0]), "_trades": [{**t, "legs": [leg]}, {**t, "id": 2, "exit_kind": "delayed", "exit_ts": at + 86400, "exit_sessions_late": 1}]})["findings"]}
    assert said_[:-1] in f["exits"] and ("trade recorded" in f["exits"]) == (source == "trade_print") and ("recent trade" in f["exits"]) == (source == "trade_print")
