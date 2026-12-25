"""V14, third round: the figures and sentences of a result and of a comparison.

Hand-made records with numbers worked out by hand, and small made-up markets. Pins down: nothing is said about chance from a few trades or days,
or where the rare large loss (or win) that decides the rule may not have come yet, and what stands above agrees with the folds."""
from __future__ import annotations

import random
from datetime import date, timedelta

import polars as pl
import pytest

from strata.account import tools as AT
from strata.core import calendar as cal
from strata.engine import margin as M
from strata.plan import affected as A
from strata.plan import backtest as B
from strata.plan import compare as CP
from strata.plan import insight as I
from strata.plan import schema as Sch
from strata.plan import sidebyside as S
from strata.plan import stats
from strata.plan import words as W
from strata.plan.validate import PlanError
from tests import fix_a_fixture as fx
from tests import test_v14_round2_options as R2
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
    assert p["second"] == e["words"] and p["verdict"] is None      # both traded on all eight: the days both traded are these days
    p = two(noise(29, 90), noise(29, 0, 5))
    assert p["every"]["interval_95"] is not None and p["every"]["p_value"] is None and "Chance alone" not in p["every"]["words"]
    p = two(noise(60, 90), noise(60, 0, 5))
    assert p["every"]["p_value"] is not None and p["every"]["words"].endswith("Chance alone rarely gives a gap this size.")


def test_a_gap_is_judged_once_where_both_traded_on_every_day():
    """Two ways of working it out called one gap "unlikely to be chance alone, about 3 times in 100" and one that "chance alone often gives", on one page (V14)."""
    days, apart = weekdays(60), 0
    for seed in range(40):
        rng, a, week = random.Random(seed), [], 0.0
        for k in range(60):                                         # the days of one week move together
            week = rng.gauss(12, 40) if k % 5 == 0 else week
            a.append(week + rng.gauss(0, 30))
        b = noise(60, 0, seed + 100)
        e, old = two(a, b), CP.paired(dict(zip(days, a)), dict(zip(days, b)))
        assert e["verdict"] is None and old["p_value"] == pytest.approx(e["every"]["p_value"]) and old["interval_95"] == pytest.approx(e["every"]["interval_95"])
        assert ("That is unlikely to be chance alone" in old["verdict"]) == ("rarely" in e["every"]["words"]), seed
        apart += (stats.mean_interval([x - y for x, y in zip(a, b)])["p_value"] < 0.05) != (old["p_value"] < 0.05)
    assert apart                                                    # the plain test alone would have judged some of them otherwise
    away = two(a, b[:59])
    assert away["verdict"].startswith("Over the 59 sessions both traded")   # one sat out a day: these are other days


@pytest.mark.parametrize("p, said", [(0.012, "Chance alone rarely gives a gap this size"), (0.0504, "Chance alone gives a gap this size about 5 times in 100, so it could be chance"),
                                     (0.5, "Chance alone often gives a gap this size"), (0.9, "Chance alone often gives a gap this size")])
def test_often_is_said_only_of_what_comes_up_every_second_time(p, said):
    assert W.gap_by_chance(p, "a gap this size") == said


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
    assert second(one, dear, at("c", noise(60, 0, 9), 0.0, exits={"time": {"clock": "15:00"}})) == "Day by day, the gaps between A and C and between B and C are not large enough to rule out chance."
    assert second(one, dear, at("c", a, 0.0, exits={"time": {"clock": "15:00"}})) == "Day by day, C is ahead of every other by more than chance alone usually gives."
    assert second(one, dear) == "A and B make the same trades at different costs. B pays $1.00 a day more for them, so the gap is certain: it is cost, not luck."
    three = [ran(x, noise(60, m, s), days=days, exits={"time": {"clock": c}}) for x, m, s, c in (("a", 0, 5, "15:00"), ("b", 0, 9, "15:10"), ("c", 0, 12, "15:20"))]
    assert second(*three) == "Day by day, none is far enough ahead of another to rule out chance."
    few = [ran(x, noise(8, m, s), days=days[:8], exits={"time": {"clock": c}}) for x, m, s, c in (("a", 0, 5, "15:00"), ("b", 0, 9, "15:10"), ("c", 90, 12, "15:20"))]
    assert second(*few) == "Day by day, 8 days are too few to tell any of the gaps from luck."
    mixed = [ran("a", [20.0 + k % 3 for k in range(60)], limit=900.0, days=days), *three[:2]]
    mixed[1]["result_id"], mixed[2]["result_id"] = "x", "y"
    assert second(*mixed) == "Day by day, the gap between B and C is not large enough to rule out chance. There is too little to tell the gaps between A and B and between A and C from luck."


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


# ----------------------------------------------------------------------------- 4: what legs that settle together can be worth
def spread_store(tmp_path):
    """SPY at 100 on Wednesday 26 June 2024 until 13:30 and at 92 from then to Friday. Two-day puts trade every minute, but the 97 put not once after
    13:20 on Wednesday, when it cost 0.40. The 100 put costs 0.90 at 10:00 and 8.00 at the close: with the 97 put at its last trade the spread sold
    for 0.50 stands at 7.60, though it is $3 wide and can never cost more than 3.00. From 13:31 the 92 and 89 puts trade too, at 0.90 and 0.40."""
    wed, thu, fri = date(2024, 6, 26), date(2024, 6, 27), date(2024, 6, 28)
    spot = lambda d, i: 100.0 if d < wed or (d == wed and i < 240) else 92.0  # noqa: E731
    prints = []
    for d in (wed, thu, fri):
        for q in range(571, 961):
            s = 100.0 if d == wed and q <= 810 else 92.0
            prints.append((d, fx.hm(q), 100, "P", fri, 0.90 if s == 100 else 8.0))
            if d != wed or q <= 800:
                prints.append((d, fx.hm(q), 97, "P", fri, 0.40 if s == 100 else 5.0))
            if s == 92:
                prints += [(d, fx.hm(q), 92, "P", fri, 0.90), (d, fx.hm(q), 89, "P", fri, 0.40)]
    return fx.build(tmp_path, [wed, thu, fri], spot, prints)


PUTS = [{"id": "a", "side": "sell", "right": "put", "strike": {"type": "atm"}, "expiration": {"days": 2}},
        {"id": "b", "side": "buy", "right": "put", "strike": {"type": "from_leg", "leg": "a", "points": -3}, "expiration": {"days": 2}}]


@pytest.mark.parametrize("plain", ["0", "1"])
def test_a_spread_is_never_worth_less_than_its_width_allows_though_one_leg_has_not_traded(tmp_path, monkeypatch, plain):
    monkeypatch.setenv("STRATA_ENGINE_PLAIN_LOOP", plain)
    rec = fx.run(spread_store(tmp_path), fx.plan(period={"start": "2024-06-26", "end": "2024-06-28"}, entry={"at": ["10:00"], "max_open": 1}, exits={"hold_to_expiration": True},
                                                 account={"capital": 10000}, legs=PUTS), real_audit=True)
    t = rec["_trades"][0]
    # sold for 50 dollars, and 300 is the most it can cost: 250 is the most it can lose
    assert rec["status"] == "confirmed" and len(rec["_trades"]) == 1 and t["pnl"] == pytest.approx(-250.0)
    assert t["mae"] == pytest.approx(-250.0) and [(d, round(v, 2)) for d, v in rec["_raw"]["equity"]] == [("2024-06-26", 9750.0), ("2024-06-27", 9750.0), ("2024-06-28", 9750.0)]
    assert rec["figures"]["max_drawdown_dollars"] == pytest.approx(250.0)


@pytest.mark.parametrize("plain", ["0", "1"])
def test_the_account_pays_for_a_second_spread_when_the_first_cannot_cost_what_its_last_trades_say(tmp_path, monkeypatch, plain):
    monkeypatch.setenv("STRATA_ENGINE_PLAIN_LOOP", plain)
    st = spread_store(tmp_path)
    # $1,100: the first spread has lost 250, all it can, so 850 are left, and each of the two ties up 250. At its last trades (7.60 a share) the
    # account would stand at 390, too little for the second
    rec = fx.run(st, fx.plan(period={"start": "2024-06-26", "end": "2024-06-26"}, entry={"at": ["10:00", "14:00"], "max_open": 2}, exits={"hold_to_expiration": True},
                             account={"capital": 1100}, legs=PUTS), real_audit=True)
    assert rec["status"] == "confirmed" and [round(t["pnl"], 2) for t in rec["_trades"]] == [-250.0, 50.0]
    assert [round(v, 2) for _, v in rec["_raw"]["equity"]][-1] == 900.0


def test_shares_and_the_call_sold_on_them_are_never_worth_more_than_the_strike(tmp_path):
    """100 shares at 100 and the same-day 101 call sold for 0.60 at 10:00, which does not trade again. The share is at 110 from noon: with the call at
    its last trade the pair stands at 109.40 a share, and it can never bring more than the strike, 101."""
    d = date(2024, 6, 26)
    st = fx.build(tmp_path, [d], lambda x, i: 100.0 if x < d or i < 150 else 110.0, [(d, fx.hm(q), 101, "C", d, 0.60) for q in range(571, 601)])
    call = {"id": "c", "side": "sell", "right": "call", "strike": {"type": "fixed", "strike": 101}, "expiration": {"days": 0}}
    rec = fx.run(st, fx.plan(period={"start": "2024-06-26", "end": "2024-06-26"}, entry={"at": ["10:00"]}, exits={"hold_to_expiration": True}, shares=100, legs=[call]))
    t = rec["_trades"][0]
    assert t["pnl"] == pytest.approx(160.0) and t["mfe"] == pytest.approx(160.0)     # 101 - 100 + 0.60 a share is the most it can make


def test_the_least_and_the_most_by_hand():
    L = lambda right, k, q: M.MLeg(right == "C", k, q, 100.0, 0.0)  # noqa: E731
    inf = float("inf")
    assert M.least_and_most([L("P", 100, -1), L("P", 97, 1)], 0) == (-300.0, 0.0)
    assert M.least_and_most([L("P", 95, 1), L("P", 98, -1), L("C", 102, -1), L("C", 105, 1)], 0) == (-300.0, 0.0)
    assert M.least_and_most([L("C", 100, 1), L("C", 105, -2), L("C", 110, 1)], 0) == (0.0, 500.0)
    assert M.least_and_most([L("C", 100, 1), L("P", 100, 1)], 0) == (0.0, inf)
    assert M.least_and_most([L("C", 100, 1), L("C", 105, -2)], 0) == (-inf, 500.0)
    assert M.least_and_most([L("P", 100, 2), L("P", 95, -1)], 0) == (0.0, 10500.0)
    assert M.least_and_most([L("C", 101, -1)], 100) == (0.0, 10100.0)
    assert M.least_and_most([L("P", 95, 1), L("C", 105, -1)], 100) == (9500.0, 10500.0)
    # a year before: $9,500 that are certain are worth up to 8% less; dividends that shares pay until then are not known; within the day both hold
    assert M.worth_now(9500.0, 10500.0, 365 * 86400, True) == (pytest.approx(8740.0), inf)
    assert M.worth_now(9500.0, 10500.0, 3600, True) == (pytest.approx(9500.0, abs=0.1), 10500.0)
    assert M.worth_now(-300.0, 0.0, 365 * 86400, False) == (-300.0, 0.0)
    assert M.worth_now(-1000.0, -1000.0, 365 * 86400, False) == (-1000.0, pytest.approx(-920.0))


def stored_spread(mae, mfe=30.0, equity=(), **more):
    """A record made before: 100/97 put spread sold for 0.50 on Wednesday, held to Friday and lost whole: at most 250 to lose, 50 to make."""
    leg = lambda side, k, price, end: {"kind": "option", "side": side, "right": "P", "strike": k, "contracts": 1, "multiplier": 100.0, "expiration": "2024-06-28",  # noqa: E731
                                       "entry_price": price, "exit_price": end, "exit_mid": end}
    t = {"id": 1, "entry_time": "2024-06-26T10:00:00-04:00", "exit_time": "2024-06-28T16:00:00-04:00", "entry_date": "2024-06-26", "exit_date": "2024-06-28", "units": 1,
         "entry_cash": 50.0, "pnl": -250.0, "mae": mae, "mfe": mfe, "commissions": 0.0, "legs": [leg("sell", 100.0, .9, 8.0), leg("buy", 97.0, .4, 5.0)]}
    return {"kind": "backtest", "status": "confirmed", "engine_version": "7.2.4", "symbol": "SPY", "prices": {"used": "intraday"}, "_trades": [t],
            "plan": {"symbol": "SPY", "account": {"capital": 10000.0, "reinvest": True}, "costs": {"commission_per_contract": 0.0}, "legs": []}, "_raw": {"equity": list(equity)}, **more}


def test_a_stored_result_is_marked_exactly_when_a_worst_a_best_or_a_close_cannot_be():
    said = A._beyond_its_worth
    inside = [["2024-06-26", 9750.0], ["2024-06-27", 9760.0], ["2024-06-28", 9750.0]]
    assert said(stored_spread(-250.0, 50.0, inside)) is False
    worst = said(stored_spread(-710.0, 30.0, inside))
    assert worst.startswith("In its only trade (on 2024-06-26 at 10:00) the worst or best while open is more than the position could lose or make:")
    assert "largest fall" not in worst and worst.endswith("What each trade made stays as it is.")
    assert "In its only trade" in said(stored_spread(-10.0, 90.0, inside))
    close = said(stored_spread(-250.0, 50.0, [["2024-06-26", 9290.0], ["2024-06-27", 9750.0], ["2024-06-28", 9750.0]]))
    assert close.startswith("On 1 close (on 2024-06-26) the account stood where its open positions could not have brought it") and "the largest fall of the account" in close
    # the day it is closed on is what it made, whatever that was; and the current engine's own results are not asked
    assert said(stored_spread(-250.0, 50.0, [["2024-06-28", 9000.0]])) is False
    assert not [s for _, s in A.corrections(stored_spread(-710.0, engine_version=A.current()))]
    assert any("held to what its options can be worth together" in s for _, s in A.corrections(stored_spread(-710.0)))


def test_an_account_is_not_failed_on_a_loss_no_position_could_have():
    rec = stored_spread(-710.0)
    path = AT.trades_from_stored(rec["_trades"])
    assert path[0]["mae"] == -250.0 and path[0]["mfe"] == 30.0
    assert AT._held_words(rec["_trades"], 0.0) == ("In its only trade the stored worst or best while open is more than the position could lose or make, because each option was taken at its "
                                                   "own last trade. Here it counts as the most that was possible.")
    assert AT._held_words(stored_spread(-250.0)["_trades"], 0.0) == ""
    # a trade that was closed at a price better than its strikes allow keeps it: it was sold there
    t = {**rec["_trades"][0], "pnl": 80.0, "mfe": 80.0, "mae": -20.0, "legs": [{**rec["_trades"][0]["legs"][0], "exit_mid": 0.0}, {**rec["_trades"][0]["legs"][1], "exit_mid": 0.30}]}
    assert AT._possible(t, 0.0) == (80.0, -20.0, False)


# ----------------------------------------------------------------------------- 5: different sizes
def test_the_comparison_says_first_that_the_sizes_differ_and_gives_no_chance_on_the_dollars():
    days = weekdays(40)
    one, ten = ran("a", noise(40, 30, 1), 500.0, days), ran("b", noise(40, -20, 2), 500.0, days, size={"type": "contracts", "value": 10})
    v = S.page([one, ten], calendar=lambda _: days)
    c, e = v["conclusion"], v["pairs"][0]["every"]
    assert c["lead"].startswith("A trades 1 contract, B 10: the dollars are not like for like. A")
    assert e["p_value"] is None and e["interval_95"] is None and "hance" not in c["second"] and "likely range" not in c["second"]
    assert c["second"].endswith(" a day ahead of B on average. The two trade different sizes, so that does not say which rule is better.")
    assert [i["name"].endswith(w) for i, w in zip(v["items"], ("(1 contract)", "(10 contracts)"))] == [True, True]
    old = v["pairs"][0]
    assert old["p_value"] is None and old["interval_95"] is None and old["verdict"] is None
    alike = S.page([one, ran("b", noise(40, -20, 2), 500.0, days)], calendar=lambda _: days)
    assert "like for like" not in alike["conclusion"]["lead"] and alike["pairs"][0]["every"]["p_value"] is not None and "contract" not in alike["items"][0]["name"]


def test_the_size_in_words():
    size = lambda s, **acc: CP.sized({"plan": {"size": s, "account": {"capital": 100000.0, **acc}, "legs": [{"quantity": 1}]}})  # noqa: E731
    pct, dol = {"type": "risk_percent", "value": 1}, {"type": "risk_dollars", "value": 1000}
    assert size(pct)["key"] != size(pct, capital=25000.0)["key"] and size(pct, reinvest=False)["key"] == size(dol)["key"]
    rec = lambda i, s, **acc: {"result_id": i, "plan": {"size": s, "account": {"capital": 100000.0, **acc}, "legs": [{"quantity": 1}]}}  # noqa: E731
    called = {"a": "A", "b": "B", "c": "C"}
    assert CP.sizes_apart([rec("a", pct), rec("b", pct, capital=25000.0)], called) == "A risks 1% of an account of $100,000, B 1% of an account of $25,000"
    assert CP.sizes_apart([rec("a", {"type": "contracts", "value": 1}), rec("b", {"type": "contracts", "value": 10}), rec("c", {"type": "contracts", "value": 1})], called) == "A and C trade 1 contract, B 10"
    assert CP.sizes_apart([rec("a", {"type": "contracts", "value": 2}), rec("b", {"type": "premium_dollars", "value": 500})], called) == "A trades 2 contracts, B spends $500 a trade"
    assert CP.sizes_apart([rec("a", pct), rec("b", pct)], called) == ""
    # a plan of one unit with two of its one option trades two contracts
    two_of = {"result_id": "b", "plan": {"size": {"type": "contracts", "value": 1}, "legs": [{"quantity": 2}]}}
    assert CP.sizes_apart([rec("a", {"type": "contracts", "value": 1}), two_of], called) == "A trades 1 contract, B 2"


def test_of_three_the_pairs_of_one_size_are_still_judged():
    days = weekdays(60)
    v = S.page([ran("a", noise(60, 30, 1), 500.0, days), ran("b", noise(60, 0, 2), 500.0, days), ran("c", noise(60, -20, 3), 500.0, days, size={"type": "contracts", "value": 10})], calendar=lambda _: days)
    c = v["conclusion"]
    assert c["lead"].startswith("A and B trade 1 contract, C 10: the dollars are not like for like. ")
    assert "A is ahead of B" in c["second"] and " C" not in c["second"]


# ----------------------------------------------------------------------------- 6: different periods
def test_of_unlike_periods_the_one_that_is_ahead_of_the_best_total_is_named():
    days = weekdays(120)
    early, late = noise(60, 120, 1), noise(60, -20, 2)
    a, b, c = ran("a", early + late, 500.0, days), ran("b", noise(120, -40, 3), 500.0, days), ran("c", noise(60, 60, 4), 500.0, days[60:])
    v = S.page([a, b, c], calendar=lambda _: days)
    said = v["conclusion"]["second"]
    assert said.startswith("Day by day, C is ahead of A") and "A is ahead of B" in said and "not clearly ahead" not in said


def test_a_day_a_strategy_was_not_tested_on_is_said_as_that():
    days = weekdays(60)
    a, b = ran("a", noise(20, 10, 1), 500.0, days[40:]), ran("b", noise(60, 5, 2), 500.0, days)
    v = S.page([a, b], calendar=lambda _: days)
    assert v["days"]["state"]["a"] == "o" * 40 + "t" * 20 and v["days"]["state"]["b"] == "t" * 60 and v["tested"]["same"] is False
    # without the stored days of the market the stretch each was tested on tells it all the same
    assert S.page([a, b])["days"]["state"]["a"][:40] == "o" * 40


# ----------------------------------------------------------------------------- 7: options that settle in the closing minute, and the shares held with them
OFF = date(2024, 6, 26)


def covered(tmp_path, official: float, last_call: float):
    """100 shares at 100.00 and the same-day 100 call sold for 0.60 at 14:00: the most this makes is 60 dollars. The share trades at 100.50 from 15:00
    to the last minute, the call at `last_call`; the official close is `official`."""
    prints = [(OFF, fx.hm(q), 100, "C", OFF, 0.60 if q <= 900 else last_call) for q in range(571, 961)]
    st = fx.build(tmp_path, [OFF], lambda d, i: 100.0 if d < OFF or i < 330 else 100.5, prints)
    daily = st.read_daily("SPY")
    import polars as pl
    st.write_daily("SPY", daily.with_columns(pl.when(pl.col("date") == OFF).then(pl.lit(official)).otherwise(pl.col("close")).alias("close")))
    return st


@pytest.mark.parametrize("exits, official, last_call", [({"profit_target": {"dollars": 20}, "hold_to_expiration": True}, 100.20, 0.95), ({"stop_loss": {"dollars": 20}, "hold_to_expiration": True}, 100.80, 1.05),
                                                        ({"time": "close"}, 100.20, 0.95)], ids=["target", "stop", "time"])
def test_shares_end_at_the_official_close_with_the_options_that_settle_there(tmp_path, exits, official, last_call):
    call = {"id": "c", "side": "sell", "right": "call", "strike": {"type": "fixed", "strike": 100}, "expiration": {"days": 0}}
    rec = fx.run(covered(tmp_path, official, last_call), fx.plan(period={"start": "2024-06-26", "end": "2024-06-26"}, entry={"at": ["14:00"]}, exits=exits, shares=100, legs=[call]), real_audit=True)
    t = rec["_trades"][0]
    # at the prices of 16:00 the gain was 15 (or 5): neither level was met. Held to the end it makes its 60, whatever the last minute's price was
    assert rec["status"] == "confirmed" and t["pnl"] == pytest.approx(60.0) and t["mfe"] == pytest.approx(60.0)
    assert t["exit_reason"] == "expiration" and [l["exit_price"] for l in t["legs"] if l["kind"] == "stock"] == [pytest.approx(official)]


def test_a_stored_result_that_sold_the_shares_apart_is_marked(tmp_path):
    st = covered(tmp_path, 100.20, 0.95)
    call = {"id": "c", "side": "sell", "right": "call", "strike": {"type": "fixed", "strike": 100}, "expiration": {"days": 0}}
    rec = fx.run(st, fx.plan(period={"start": "2024-06-26", "end": "2024-06-26"}, entry={"at": ["14:00"]}, exits={"hold_to_expiration": True}, shares=100, legs=[call]))
    rec = {**rec, "symbol": "SPY", "engine_version": "7.2.4"}
    t = rec["_trades"][0]
    assert A._shares_beside_a_settlement(rec, st) is False and A._ended_with_its_options(rec, st) is False
    old = lambda reason, px, **more: {**rec, "_trades": [{**t, **more, "legs": [l if l["kind"] == "option" else {**l, "exit_reason": reason, "exit_price": px, "exit_mid": px} for l in t["legs"]]}]}  # noqa: E731
    apart = A._shares_beside_a_settlement(old("profit_target", 100.50, pnl=90.0), st)
    assert apart.startswith("In its only trade (on 2024-06-26 at 14:00) the shares were sold at the last minute's price") and "every figure" in apart
    # held to the end: only the best while open held the 90 of the last minute, the shares at 100.50 beside a call worth 0.20
    best = A._shares_beside_a_settlement(old("expiration", 100.20, mfe=90.0), st)
    assert "the last minute counted the shares at their last trade" in best and "what each trade made does not" in best
    assert A._shares_beside_a_settlement(old("profit_target", 100.50, pnl=90.0)) is None     # without the stored prices it cannot be told
    same = covered(tmp_path / "same", 100.50, 0.95)
    assert A._shares_beside_a_settlement(old("profit_target", 100.50), same) is False
    assert A._ended_with_its_options(old("profit_target", 100.50), same).startswith("1 of its trades is said to have been closed by a rule")


# ----------------------------------------------------------------------------- 8: the comparison's sentences
def test_ties_are_said_as_ties():
    days = weekdays(4)
    same = lambda *made: S.page([ran("abc"[k], list(m), 500.0, days) for k, m in enumerate(made)], calendar=lambda _: days)  # noqa: E731
    v = same([100, -50, 10, 0.5], [20, 20, 20, 0.5], [-5, -5, -5, -5])
    assert "A and B made most: $60.50 each." in v["conclusion"]["lead"]
    assert v["pairs"][0]["every"]["day_words"].endswith("in favour of A. Without it B would be ahead, by $80.00 in all.")
    none = same([10, -10, 0, 0], [-5, -5, 0, 0], [-1, -1, 0, 0])["conclusion"]["lead"]
    assert none.startswith("None of the three made money. A, ") and none.endswith("came out at exactly nothing.")
    three = same([1, 1, 1, 1], [1, 1, 1, 1], [1, 1, 1, 1])["conclusion"]
    assert three["lead"] == "All three made the same: $4.00 each." and three["second"] == "They make the same trades at the same costs."
    assert same([1, -1, 0, 0], [2, -2, 0, 0], [3, -3, 0, 0])["conclusion"]["lead"] == "All three came out at exactly nothing."
    lost = same([-10, -10, 0, 0], [-5, -15, 0, 0], [-50, -1, 0, 0])["conclusion"]["lead"]
    assert "lost money" in lost and "A and B lost least: $20.00 each." in lost
    assert same([5, -5, 0, 0], [1, -1, 0, 0])["conclusion"]["lead"].startswith("Both came out at exactly nothing")


def test_a_gap_of_a_few_dollars_over_many_days_is_no_tie():
    """Two trades in 500 days that made $2.00 more: less than a cent a day, and still not the same."""
    days = weekdays(500)
    def dear(rid, made, commission):
        r = ran(rid, made, 500.0, days)
        for t in r["_trades"]:
            t["commissions"] = commission
        return r
    page = lambda *recs: S.page(list(recs), calendar=lambda _: days)  # noqa: E731
    a, b, c = dear("a", [10.0, 20.0], 1.0), dear("b", [9.0, 19.0], 2.0), dear("c", [8.5, 18.5], 2.5)
    two = page(a, b)["pairs"][0]["every"]["words"]
    assert two == "A and B make the same trades at different costs. B pays $2.00 more for them in all, so the gap is certain: it is cost, not luck."
    assert page(a, b, c)["conclusion"]["second"] == "They make the same trades at different costs, so the gaps between them are certain: they are cost, not luck."
    other = page(a, dear("d", [4.0, 24.0], 1.0))["pairs"][0]["every"]["words"]
    assert other == ("Over all 500 days both were tested on, A ended $2.00 ahead of B in all, which is less than a cent a day. "
                     "The gap comes from only 1 of these days: too little to tell it from luck.")
    assert "A and B made the same on average (likely range of the gap " in page(a, dear("e", [5.0, 25.0], 1.0))["pairs"][0]["every"]["words"]


def test_after_costs_is_said_only_when_all_of_them_paid_costs():
    days = weekdays(4)
    paid = {"costs": {"commission_per_contract": 0.7, "slippage_percent": 3.0, "slippage_dollars": 0.0}}
    recs = [ran("a", [5, 5, 5, 5], 500.0, days), ran("b", [4, 4, 4, 4], 500.0, days, **paid)]
    for t in recs[1]["_trades"]:
        t["commissions"], t["slippage"] = 1.4, 3.0
    c = S.page(recs, calendar=lambda _: days)["conclusion"]
    assert "after costs" not in c["lead"] and "counted for A, so its total looks better beside the others than it is." in c["why"]


def test_one_clock_in_two_zones_is_one_rule():
    at = lambda clock, zone: {"plan": {"entry": {"at": [{"clock": clock, "zone": zone, "minutes": 0}]}, "exits": {"time": {"clock": "15:30", "zone": "America/New_York", "minutes": 0}}}}  # noqa: E731
    ny = CP._strategy_key(at("10:00", "America/New_York"))
    assert CP._strategy_key(at("07:00", "America/Los_Angeles")) == ny and CP._strategy_key(at("9:00", "America/Chicago")) == ny
    assert CP._strategy_key(at("08:00", "America/Los_Angeles")) != ny
    # London and Phoenix change their clocks on other days or never, so 15:00 there is not one time in New York all year
    assert CP._strategy_key(at("15:00", "Europe/London")) != ny and CP._strategy_key(at("08:00", "America/Phoenix")) != ny


def test_the_reason_of_a_day_without_a_trade():
    assert S._reason("the chosen contract had not traded in the five minutes before the entry") == "no trade of the option in the five minutes before"
    assert S._reason("the option with the expiration the plan asks for had not traded by the entry time, so no entry is taken") == "the option had not traded yet"
    assert S._reason("the option trade history of this session is stored only in part, so no entry is taken on it") == "that day's option prices are stored only in part"
    # one nobody has put in a few words keeps its first clause whole
    odd = "not taken by the engine: the exchange had halted trading in this particular option for the rest of the morning session (rule 6.32)"
    assert S._reason(odd) == "the exchange had halted trading in this particular option for the rest of the morning session"


def test_a_day_that_is_left_out_takes_its_refused_entries_along():
    days = weekdays(6)
    r = ran("a", [1.0, 2.0, 3.0], 500.0, days[:3])
    why = "the chosen contract had not traded in the five minutes before the entry"
    r["entries"] = {"skipped": [{"reason": why, "count": 3, "examples": days[3:6]}]}
    r["_raw"] = {**r["_raw"], "moments": [{"date": d, "minute": 600} for d in days]}
    b = ran("b", [1.0] * 6, 500.0, days)
    count = lambda *out: next(i for i in S.page([r, b], without=list(out), calendar=lambda _: days)["items"] if i["id"] == "a")["could_not"]["count"]  # noqa: E731
    assert (count(), count(days[3]), count(days[3], days[4]), count(days[0])) == (3, 2, 1, 3)


# ----------------------------------------------------------------------------- 9: the account's fall, and money by month
def test_the_largest_fall_stays_the_accounts_when_no_trade_is_left_out():
    days = weekdays(8)
    r, b = ran("a", [100.0, -300.0, 50.0, 20.0], 500.0, days[:4]), ran("b", [10.0, -20.0, 30.0, 5.0], 500.0, days[:4])
    for x in (r, b):   # held past the day they were opened on, so the account went another way than a running total by the day of opening
        for t in x["_trades"]:
            t["exit_time"] = days[days.index(t["entry_date"]) + 2] + "T15:30:00-05:00"
    r["figures"] = {**r["figures"], "max_drawdown_dollars": 444.0}
    fall = lambda *out: S.page([r, b], without=list(out), calendar=lambda _: days)["scopes"]["full"]  # noqa: E731
    assert fall()["items"]["a"]["max_drawdown_dollars"] == 444.0 == fall(days[6])["items"]["a"]["max_drawdown_dollars"]
    assert "fall" not in fall() or fall()["items"]["b"]["drawdown_basis"] == "entry_date"
    gone = fall(days[0])   # a trade is left out: the account's own fall is not known any more, and the table says what stands there
    assert gone["items"]["a"]["max_drawdown_dollars"] != 444.0 and "on the day it was opened" in gone["fall"]


def test_money_by_month_and_year_is_counted_when_the_trade_was_closed():
    ts = [{"entry_date": "2024-12-30", "exit_time": "2025-01-03T16:00:00-05:00", "pnl": 100.0}, {"entry_date": "2024-12-02", "exit_time": "2024-12-02T15:30:00-05:00", "pnl": -40.0}]
    assert [(m["month"], m["pnl"]) for m in I.by_month(ts)] == [("2024-12", -40.0), ("2025-01", 100.0)]
    assert [(y["year"], y["pnl"]) for y in I.by_year(ts)] == [(2024, -40.0), (2025, 100.0)]
    rows = [CP.trade_row({**t, "id": k}) for k, t in enumerate(ts)]
    assert CP.scope_figures(rows)["monthly"] == [{"month": "2024-12", "pnl": -40.0}, {"month": "2025-01", "pnl": 100.0}]
    # a future's trade has its trade date: an evening session belongs to the next day
    assert I.closed_on({"entry_date": "2026-10-30", "exit_date": "2026-11-02", "exit_time": None}) == "2026-11-02"
    assert I.closed_on({"trade_date": "2026-11-02", "exit_time": "2026-11-01T23:20:00Z"}) == "2026-11-02"


# ----------------------------------------------------------------------------- 10: a crossed quote
@pytest.mark.parametrize("side", ["buy", "sell"])
@pytest.mark.parametrize("asked, traded", [(6.05, None), (8.05, 495.0)], ids=["the crossed one is the nearest", "another one is"])
def test_a_crossed_quote_takes_only_its_own_strike_out_of_the_choice(tmp_path, side, asked, traded):
    """Five calls at the close, 9.05 down to 5.05; the 505 stands at 6.10 bid and 6.00 asked, which is no price. Asked for at its own price there is no trade on that day (the 500 was
    taken for it, and the check then withheld the whole result); asked for at another strike's price nothing changes."""
    days = R2.TO_JULY[:3]
    quotes = [(d, R2.FRIDAYS[1], k, "C", *((6.10, 6.00) if k == 505 else (9.0 - (k - 490) / 5, 9.1 - (k - 490) / 5))) for d in days for k in (490, 495, 500, 505, 510)]
    question = fx.plan(period={"start": days[0].isoformat(), "end": days[0].isoformat()}, prices="end_of_day", entry={"at": ["close"], "max_open": 1}, exits={"time": "close", "sessions_later": 1},
                       legs=[{**R2.leg({"type": "premium", "dollars": asked}, side=side), "expiration": {"date": R2.FRIDAYS[1].isoformat()}}])
    rec = fx.run(R2.at_the_close(tmp_path, days, lambda d: 500.11, quotes), question, real_audit=True)
    assert [t["legs"][0]["strike"] for t in rec["_trades"]] == ([] if traded is None else [traded]) and rec["status"] == ("empty" if traded is None else "confirmed")
    assert [x["reason"] for x in rec["entries"]["skipped"]] == (["no usable recorded price for the contract (no bid, or a crossed quote)"] if traded is None else [])


def test_a_result_withheld_over_a_crossed_quote_says_that_a_new_run_can_confirm_it():
    rec = {"kind": "backtest", "status": "withheld", "prices": {"used": "end_of_day"}, "engine_version": "7.2.4",
           "check": {"checks": [{"name": "strikes", "ok": False, "examples": ["trade 9: leg c: strike 96 costs 1.31; another listed strike was nearer 1.00"]}]}}
    said = lambda r: [level for level, s in A.corrections(r) if "bid stood above its ask" in s]  # noqa: E731
    assert len(said(rec)) == 1 and said({**rec, "status": "confirmed"}) == said({**rec, "prices": {"used": "intraday"}}) == []


# ----------------------------------------------------------------------------- 12: share prices that were never adjusted for a split
def four_days(root, adjusted: bool, step: float = 2.0, described: bool = False):
    """The ETF of round 2 that split 2 for 1 on Wednesday, its share prices as they were traded (100, 101, then 51, 51.50), or divided by `step`."""
    level = {R2.MON: 100.0, R2.TUE: 101.0, R2.WED: 51.0, R2.THU: 51.5}
    spot = lambda d, i: round(level.get(d, 99.0) / (step if adjusted and d < R2.WED else 1) + 0.5 * max(i, 0) / 390, 4)  # noqa: E731
    prints = [(d, fx.hm(571 + i), k, "C", d, 1.0) for d in level for i in range(cal.session_minutes(d)) for k in (range(98, 104) if d < R2.WED else range(49, 55))]
    st = fx.build(root, list(level), spot, prints, symbol="TQQQ")
    if described:
        for key in st.datasets("TQQQ", "underlying"):
            st.ensure_dataset(key.provider, "TQQQ", "underlying", key.obs, key.res, adjustment="split")
    st.write_corporate_actions("TQQQ", pl.DataFrame([{"ex_date": R2.WED, "action": "split", "ratio": 2.0}]))
    return st


GAP = [{"type": "compare", "left": "gap_percent", "op": "<=", "right": -5}]


@pytest.mark.parametrize("first, last, where, refused", [
    (R2.MON, R2.THU, [], True), (R2.MON, R2.THU, GAP, True), (R2.WED, R2.THU, GAP, True),
    (R2.WED, R2.THU, [], False), (R2.THU, R2.THU, GAP, False), (R2.MON, R2.TUE, [], False)],
    ids=["across", "across, with a condition", "from that day, looking back", "from that day", "after it", "before it"])
def test_a_plan_across_a_split_its_prices_were_not_adjusted_for_is_refused(tmp_path, first, last, where, refused):
    st = four_days(tmp_path, adjusted=False)
    ask = lambda: fx.run(st, fx.plan(symbol="TQQQ", period={"start": first.isoformat(), "end": last.isoformat()}, legs=[R2.leg()], entry={"at": ["10:00"], "where": where}, exits={"time": "15:00"}))  # noqa: E731
    if refused:
        with pytest.raises(PlanError, match="The stored prices of TQQQ were not adjusted for the 2-for-1 split of 6 Mar 2024, so that day would look like a fall of 50%. Import them again, adj"):
            ask()
    else:
        assert ask()["status"] in ("confirmed", "empty")
    # a stored result is marked where a condition looked back over that day, and only there
    old = {"kind": "backtest", "symbol": "TQQQ", "engine_version": "7.2.4", "period": {"tested": {"start": first.isoformat(), "end": last.isoformat()}},
           "plan": fx.plan(symbol="TQQQ", legs=[R2.leg()], entry={"at": ["10:00"], "where": where}, exits={"time": "15:00"}).model_dump(mode="json", by_alias=True, exclude_none=True)}
    said = A._raw_across_a_split(old, st)
    assert ("looked like a fall of 50%" in said) if refused and where else said is False


@pytest.mark.parametrize("step, described", [(2.0, True), (2.0, False), (1.6, True), (2.6, False)], ids=["described", "not described", "a fall of a fifth that day", "a rise of a third that day"])
def test_adjusted_prices_are_never_refused_for_a_split(tmp_path, step, described):
    st = four_days(tmp_path, True, step, described)
    assert B.raw_across_a_split(fx.plan(symbol="TQQQ", period={"start": "2024-03-04", "end": "2024-03-07"}, legs=[R2.leg()], entry={"at": ["10:00"], "where": GAP}, exits={"time": "15:00"}), st, R2.MON, R2.THU) is None


UP = {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": "open"}}
FELL = {"type": "frequency", "outcome": {"type": "compare", "left": "gap_percent", "op": "<=", "right": -5}}
NEXT = {"type": "frequency", "outcome": {"type": "compare", "left": {"type": "price", "at": "close", "day": 1}, "op": "<", "right": "close"}}


@pytest.mark.parametrize("first, last, measure, where, refused", [
    (R2.MON, R2.THU, UP, [], False), (R2.MON, R2.THU, UP, GAP, True), (R2.MON, R2.THU, FELL, [], True), (R2.WED, R2.THU, FELL, [], True), (R2.THU, R2.THU, FELL, [], False),
    (R2.MON, R2.TUE, NEXT, [], True), (R2.MON, R2.MON, NEXT, [], False), (R2.WED, R2.WED, NEXT, [], False)],
    ids=["inside each day only", "a condition from day to day", "from day to day", "from that day, looking back", "after it", "up to the day before, looking ahead", "looking ahead, ends in time", "from that day, looking ahead"])
def test_a_question_across_a_split_its_prices_were_not_adjusted_for_is_refused_too(tmp_path, first, last, measure, where, refused):
    from strata.plan.toolkit import Toolkit
    from strata.plan.worker import Inline
    plan = {"kind": "study", "symbol": "TQQQ", "period": {"start": first.isoformat(), "end": last.isoformat()}, "where": where, "measure": measure}
    for adjusted in (False, True):
        st = four_days(tmp_path / str(adjusted), adjusted)
        out = Toolkit(st, tmp_path / str(adjusted) / "plan_results", Inline(st.root, check_code=False)).call("run_study", {"plan": plan, "question": "q"})
        said = " ".join(p["message"] for p in (out.get("error") or {}).get("problems") or [])
        assert ("were not adjusted for the 2-for-1 split of 6 Mar 2024, so that day would look like a fall of 50%. Import them again" in said) is (refused and not adjusted), out
        # an answer Strata 13 gave on them is marked, and only there
        old = {"kind": "study", "symbol": "TQQQ", "engine_version": "7.2.4", "plan": Sch.Study.model_validate(plan).model_dump(mode="json", by_alias=True, exclude_none=True),
               "sessions": {"first": first.isoformat(), "last": last.isoformat()}}
        assert bool(A._study_across_a_raw_split(old, st)) is (refused and not adjusted)
    assert A._study_across_a_raw_split(old) is (None if measure is not UP or where else False)


# ----------------------------------------------------------------------------- 11: a dollar in a condition, before a split
ABOVE = {"type": "compare", "left": {"type": "price", "at": "entry"}, "op": ">", "right": {"type": "level", "base": {"type": "open"}, "points": 0.05}}


def condition(**kw) -> list[dict]:
    return [{"type": "compare", **kw}]


@pytest.mark.parametrize("where, dollars", [
    ([ABOVE], True), (condition(left={"type": "price", "at": "entry"}, op=">", right=500), True), (condition(left="gap_percent", op=">", right=1), False),
    (condition(left={"type": "change", "from": "prev_close", "to": "open", "unit": "points"}, op=">", right=1), True),
    (condition(left={"type": "change", "from": "prev_close", "to": "open", "unit": "points"}, op=">", right=0), False),
    (condition(left="open", op=">", right={"type": "level", "base": "prev_close", "percent": 1}), False), (condition(left="volume", op=">", right=1000000), False),
    (condition(left="open", op=">", right={"type": "math", "op": "multiply", "of": ["prev_close", 1.01]}), False),
    ([{"type": "touches", "level": 500, "side": "at_or_above", "from": "open", "to": "09:45"}], True)])
def test_which_conditions_hold_an_amount_of_dollars(where, dollars):
    assert B.dollars_in_conditions(fx.plan(symbol="TQQQ", legs=[R2.leg()], entry={"at": ["10:00"], "where": where}, exits={"time": "15:00"})) is dollars


def test_a_dollar_in_a_condition_is_one_of_the_day_it_is_looked_at(tmp_path):
    """The ETF of round 2, split 2 for 1 on Wednesday, its stored prices divided. Each day it stands 0.037 above its open at 10:00: 0.074 in the shares of Monday and
    Tuesday. "More than $0.05 above the open" is true of those two days only, and was true of none in today's shares; "above $51" of the four, and was of the last two."""
    st = R2.split_store(tmp_path)
    ask = lambda where, first=R2.MON: fx.run(st, fx.plan(symbol="TQQQ", period={"start": first.isoformat(), "end": R2.THU.isoformat()}, legs=[R2.leg()], exits={"hold_to_expiration": True},  # noqa: E731
                                                         entry={"at": ["10:00"], "where": where}), real_audit=True)
    rec = ask([ABOVE])
    assert (rec["status"], R2.trades_of(rec)) == ("confirmed", R2.SPLIT_DAYS[:2]), [c for c in rec["check"]["checks"] if not c["ok"]]
    assert any(x.startswith("TQQQ was split since. A dollar amount in the conditions is meant in the shares of the day") and "up to 5 Mar 2024 2 times" in x for x in rec["notes"])
    assert rec["entries"]["sessions_in_period"] == 4 and rec["entries"]["sessions_meeting_conditions"] == 2
    price = condition(left={"type": "price", "at": "entry"}, op=">", right=51)
    assert R2.trades_of(ask(price)) == R2.SPLIT_DAYS
    after = ask([ABOVE], R2.WED)
    assert after["status"] == "empty" and not any("was split since" in x for x in after["notes"])
    # what an older engine stored: marked only where other days are entered
    old = {**rec, "engine_version": "7.2.4", "_raw": {**rec["_raw"], "moments": []}}
    assert "2 of its entry moments are different in the shares of each day" in A._dollars_before_a_split(old, st)
    assert A._dollars_before_a_split(rec, st) is False and A._dollars_before_a_split(after, st) is False and A._dollars_before_a_split(old) is None
    # one that does not hold its moments: it may be affected, but not where the shares never changed since
    unknown = {**old, "_raw": {k: v for k, v in rec["_raw"].items() if k != "moments"}}
    assert A._dollars_before_a_split(unknown, st) is None
    assert A._dollars_before_a_split({**unknown, "period": {"tested": {"start": R2.WED.isoformat(), "end": R2.THU.isoformat()}}}, st) is False
    # and one whose plan cannot be read any more: nothing about splits is said of shares that never had one
    odd = {**old, "plan": {**old["plan"], "legs": "?"}}
    assert [f(odd, st) for f in (A._dollars_before_a_split, A._raw_across_a_split)] == [None, None]
    assert [f({**odd, "symbol": "SPY"}, st) for f in (A._dollars_before_a_split, A._raw_across_a_split)] == [False, False]


def test_both_calculations_turn_a_stored_quotient_back_into_the_price_that_was_paid():
    """A third of 100.00, 101.01 and 7.05 is stored with four decimals; a price with more than cents stays what it is."""
    from pathlib import Path

    from strata.plan.audit import SharesAsTraded
    paid = [100.00, 101.01, 7.05, 33.3333 * 3 + 0.004, None]
    frame = pl.DataFrame({c: [None if x is None else round(x / 3, 4) for x in paid] for c in ("open", "high", "low", "close")})

    class Three:
        root = Path("/nowhere")
        read_daily = read_minutes = staticmethod(lambda symbol, *a, **k: frame)
        datasets, descriptor = staticmethod(lambda *a, **k: ["x"]), staticmethod(lambda k: {"adjustment": "split"})
        read_corporate_actions = staticmethod(lambda sym: pl.DataFrame({"ex_date": [R2.WED], "action": ["split"], "ratio": [3.0]}))
    for store in (B._InTheSharesOf(Three(), "TQQQ", 3.0), SharesAsTraded(Three(), "TQQQ", R2.MON)):
        got = [None if x is None else round(x, 4) for x in store.read_minutes("TQQQ")["close"].to_list()]
        assert got == [100.0, 101.01, 7.05, 100.0038, None]
        assert store.read_daily("OTHER")["close"].to_list() == frame["close"].to_list()   # another symbol is left as it is


# ----------------------------------------------------------------------------- 13: words
def test_a_position_limit_of_one_contract_is_one_contract():
    from strata.account import rules as R
    said = lambda n: R.reading(R.Rules.model_validate({"starting_balance": 50000, "position_limit": {"contracts": n, "over_limit": "reject_trade"}}))  # noqa: E731
    assert "more than 1 contract on at one time" in said(1) and "more than 3 contracts on at one time" in said(3)
