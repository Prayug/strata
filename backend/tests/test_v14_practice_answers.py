"""V14: Blind Replay, the three answers of a set: did the directions beat a coin, did skipping help, and what would the decisions have done to an account.

Every figure here is worked out by hand or by a plain loop of this file; the helpers, the made-up store and the loop over a day's bars are those of
test_v14_practice.py.
"""
from __future__ import annotations

import json
import re
from datetime import date

import numpy as np
import polars as pl
import pytest
from fastapi.testclient import TestClient

from tests.test_v14_practice import (API, NY, ask, by_hand, by_hash, day_bars, decide, lively, names_nothing, play, private, rows_of, start, use, utc,  # noqa: F401
                                     weekdays, without, write)


# ------------------------------------------------------------------------------------------------ the review
def scripted(d: date, kind: str) -> pl.DataFrame:
    """A day that stands still at 24,000 and does one thing: goes up or down 100 points at 09:45, both in one minute, or drifts to 24,010 by four o'clock, in a dip
    after it was 15 points down at 09:45. Stop 20, target 40, one NQ, one tick and $2.25 a side: a stop costs $409.50, a target makes $795.50; the drift makes 9.5 points
    long ($185.50) and costs 10.5 short ($214.50)."""
    at, df = utc("09:45", NY, d), day_bars(d)
    hi = {"up": 100.0, "both": 100.0}.get(kind, 0.0)
    lo = {"down": 100.0, "both": 100.0, "dip": 15.0}.get(kind, 0.0)
    here, late = pl.col("ts") == at, pl.col("ts") >= utc("15:59", NY, d)
    end = pl.when(late).then(24_010.0).otherwise(24_000.0) if kind in ("drift", "dip") else pl.lit(24_000.0)
    return df.with_columns(end.alias("open"), end.alias("close"), pl.when(here).then(24_000 + hi).otherwise(end).alias("high"), pl.when(here).then(24_000 - lo).otherwise(end).alias("low"))


STOP, TARGET, DRIFT = -409.5, 795.5, {"long": 185.5, "short": -214.5}


def scripted_set(use, folder, kinds: list[str], order: str = "random") -> tuple[TestClient, str, dict[str, str]]:
    """A set whose rounds are of these kinds, in this order."""
    days = weekdays()[:len(kinds)]
    dates = by_hash(days, "s1") if order == "random" else [str(d) for d in days]
    kind = dict(zip(dates, kinds))
    write(folder, [scripted(d, kind[str(d)]) for d in days])
    c = use(folder)
    sid = start(c, count=len(kinds), order=order)["id"]
    assert private(folder, sid)["dates"] == dates
    return c, sid, kind


def test_the_review_of_a_small_set_equals_the_figures_worked_out_by_hand(use, tmp_path, monkeypatch):
    from strata.practice import outcome
    c, sid, kind = scripted_set(use, tmp_path, ["up", "down", "both", "drift", "up", "down"])
    assert c.get(f"{API}/sets/{sid}/review").json()["detail"]["kind"] == "nothing_yet"
    real, last = outcome.calculate, private(tmp_path, sid)["dates"][5]
    monkeypatch.setattr(outcome, "calculate", lambda m, d, day: {"result": False, "why": "not_calculated"} if str(d) == last else real(m, d, day))
    got = play(c, sid, ["long", "short", "short", "skip", "skip", "long"])
    assert [(r["long"]["net"], r["short"]["net"]) for r in got[:5]] == [(TARGET, STOP), (STOP, TARGET), (STOP, STOP), (DRIFT["long"], DRIFT["short"]), (TARGET, STOP)]
    assert got[5]["status"] == "no_result" and "did not agree" in got[5]["words"] and got[2]["status"] == "order_unknown" and got[2]["trade"]["other_order"]["net"] == TARGET
    r = c.get(f"{API}/sets/{sid}/review").json()
    assert {k: r[k] for k in ("complete", "decided", "traded", "skipped", "no_result", "repeats", "best", "worst", "biggest_missed")} == {
        "complete": True, "decided": 6, "traded": 3, "skipped": 2, "no_result": 1, "repeats": 0, "best": 1, "worst": 3, "biggest_missed": 5}
    d = r["direction"]  # two targets and a stop: 795.50 + 795.50 - 409.50; long and short each one target and two stops; the coin (long + short) / 2
    assert d["totals"] == {"yours": 1181.5, "long": -23.5, "short": -23.5, "coin": -23.5} and d["per_trade"] == {"yours": 393.83, "long": -7.83, "short": -7.83, "coin": -7.83}
    assert (d["n"], d["right"], d["even"], d["won"]) == (3, 2, 1, 2) and d["coin"]["exact_mean"] == -23.5
    assert d["coin"]["all_sets"] == {"of": 8, "at_least_yours": 2, "share": 0.25} and d["coin"]["share_at_least_yours"] == 0.25  # both right on the two days that had a right side
    assert (d["difference"]["total"], d["difference"]["low"], d["difference"]["high"]) == (1205, -1205, 1205)
    assert [(p["n"], p["choice"], p["yours"], p["other"], p["average"], p["difference"]) for p in d["pairs"]] == [
        (1, "long", TARGET, STOP, 193, 602.5), (2, "short", TARGET, STOP, 193, 602.5), (3, "short", STOP, STOP, STOP, 0)]
    assert d["lead"] == "Your directions made $1,181.50 over 3 trades after costs. A coin flip on the same three dates averages \u2212$23.50."
    assert d["second"] == "6 of the 8 possible coin-flip sets did worse than you. Your side did better than the other one on two of the three dates, and on one both came out the same."
    # with the target first on the third day, short makes 795.50 too; for the coin only one side can have reached its target first there, so 193 is the most that day averages
    assert d["limits"] == ("3 trades cannot show skill: three right out of three happens by coin flip once in 8 sets. On 1 day stop and target lie inside one bar, for your side or for the other one, "
                           "and which came first is not known. The stop is counted. With the target first your directions would have made up to $2,386.50, and a coin flip would average up to $579. "
                           "One day has no result and is left out of every figure here.")
    s = r["skipping"]  # the drift averages -14.50 and the other day 193: 178.50 together
    assert (s["offered"], s["chosen"], s["skipped"]) == (5, 3, 2) and s["effects"] == {"direction": 1205, "selection": -178.5, "together": 1026.5}
    assert s["policies"] == [{"id": "coin", "every_date": 155, "chosen_dates": -23.5, "effect": -178.5}, {"id": "long", "every_date": 957.5, "chosen_dates": -23.5, "effect": -981},
                             {"id": "short", "every_date": -647.5, "chosen_dates": -23.5, "effect": 624}]
    assert s["lead"] == "Skipping cost you $178.50: the two days you passed on would have averaged +$89.25 each by coin flip."
    assert s["second"] == "Had you always gone long, leaving them out would have cost $981. Always short, it would have saved $624."
    assert [(x["n"], x["long"], x["short"], x["average"]) for x in s["skipped_dates"]] == [(4, 185.5, -214.5, -14.5), (5, TARGET, STOP, 193)]
    row = c.get(f"{API}/sets").json()["sets"][0]
    assert (row["net"], row["coin_net"], row["traded"], row["skipped"], row["no_result"]) == (1181.5, -23.5, 3, 2, 1)
    assert not re.search("\u2014|p-value|null hypo|bootstrap|conservative|optimistic", json.dumps(r, ensure_ascii=False))
    left = c.post(f"{API}/check", json=ask(repeats=True)).json()["dates"]  # and that day is not offered again
    assert left["left_out"] == [{"reason": "not_calculated", "words": "The two calculations of this day did not agree, so it has no result.", "count": 1}] and left["eligible"] == 5


@pytest.mark.parametrize("n", [1, 11, 18])
def test_the_coin_is_the_average_of_every_possible_set_and_the_drawing_agrees(n, use, tmp_path):
    days = weekdays()[:20]
    write(tmp_path, [lively(d, k) for k, d in enumerate(days)])
    c = use(tmp_path)
    sid = start(c, count=20)["id"]
    choices = [("long", "short", "short")[k % 3] for k in range(n)] + ["skip"] * (20 - n)
    rounds = play(c, sid, choices)
    sides = [(r["long"]["net"], r["short"]["net"]) for r in rounds]
    yours = sum(sides[k][choices[k] == "short"] for k in range(n))
    r = c.get(f"{API}/sets/{sid}/review").json()
    d, s, mean = r["direction"], r["skipping"], sum(a + b for a, b in sides[:n]) / 2
    every = np.zeros(1)  # one loop over every way to flip the coin
    for a, b in sides[:n]:
        every = np.array([x + side for x in every for side in (a, b)])
    above, spread = float((every >= yours - 1e-6).mean()), float(every.std())
    assert d["totals"]["yours"] == pytest.approx(yours) and d["coin"]["exact_mean"] == pytest.approx(mean, abs=0.006) == pytest.approx(every.mean(), abs=0.006)
    assert abs(d["coin"]["drawn"]["mean"] - mean) < 5 * spread / 100 and d["coin"]["share_at_least_yours"] == pytest.approx(above, abs=1e-6 if n <= 16 else 5 * (above * (1 - above)) ** 0.5 / 100)
    assert (d["coin"]["all_sets"] is None) == (n > 16) and (n > 16 or d["coin"]["all_sets"]["of"] == 2 ** n)
    held = float((np.abs(every - mean) <= d["difference"]["high"] + 0.01).mean())  # the range holds 95 of 100 sets, and no smaller one does
    assert held >= (0.95 if n <= 16 else 0.94) and d["difference"]["low"] == -d["difference"]["high"]
    assert float((np.abs(every - mean) < d["difference"]["high"] - (0.01 if n <= 16 else spread / 20)).mean()) < 0.955
    bins = d["coin"]["drawn"]["bins"]
    assert sum(x[2] for x in bins) == 10_000 and len(bins) <= 15 and all(a[1] == b[0] for a, b in zip(bins, bins[1:]))
    assert d["coin"]["drawn"]["low"] <= d["coin"]["drawn"]["mean"] <= d["coin"]["drawn"]["high"] and bins[0][0] <= every.min() + 0.01 or n > 16
    coin_everywhere = sum(a + b for a, b in sides) / 2
    assert s["effects"]["together"] == pytest.approx(yours - coin_everywhere, abs=0.011) == pytest.approx(s["effects"]["direction"] + s["effects"]["selection"], abs=0.011)
    assert ("cannot show skill" in d["limits"]) and d["limits"].startswith(f"{n} trade") and use(tmp_path).get(f"{API}/sets/{sid}/review").json() == r


def test_what_a_coin_does_is_said_right_and_a_disagreement_is_a_fault(use, tmp_path, monkeypatch):
    from strata.practice import review
    assert review._luck(5) == "5 trades cannot show skill: five right out of five happens by coin flip once in 32 sets."
    for n, words in ((8, "six or more right out of eight"), (12, "eight or more right out of twelve")):
        k = int(np.ceil(2 * n / 3))
        share = np.mean([bin(x).count("1") >= k for x in range(2 ** n)])
        assert review._luck(n) == f"{n} trades cannot show skill: {words} happens by coin flip about once in {round(1 / share)} sets."
    assert "12 or more right out of 18 happens" in review._luck(18) and "still few" in review._luck(20) and "cannot" not in review._luck(20)
    c, sid, _ = scripted_set(use, tmp_path, ["up", "up", "up"])
    play(c, sid, ["long", "long", "skip"])

    class Bent:
        def random(self, n):
            return np.zeros(n)
    monkeypatch.setattr(review.np.random, "default_rng", lambda *a: Bent())
    r = c.get(f"{API}/sets/{sid}/review")
    assert (r.status_code, r.json()["detail"]["kind"]) == (500, "fault") and "do not agree" in r.json()["detail"]["message"]


def test_of_trades_that_ended_alike_none_is_the_best_one(use, tmp_path):
    """Five decisions that each lost $409.50: one of them was marked "Best" (V14)."""
    c, sid, _ = scripted_set(use, tmp_path, ["both", "both", "up"])
    decide(c, sid, 1, "long"), decide(c, sid, 2, "long")
    r = c.get(f"{API}/sets/{sid}/review").json()
    assert (r["traded"], r["best"], r["worst"]) == (2, None, None)
    decide(c, sid, 3, "long")
    r = c.get(f"{API}/sets/{sid}/review").json()
    assert (r["best"], r["worst"]) == (3, 1)


def test_what_was_missed_is_only_what_would_have_made_money(use, tmp_path):
    c, sid, _ = scripted_set(use, tmp_path, ["both", "up", "drift"])
    decide(c, sid, 1, "skip")
    r = c.get(f"{API}/sets/{sid}/review").json()  # both sides would have lost $409.50 on it
    assert r["biggest_missed"] is None and r["best"] is None and r["direction"]["n"] == 0 and r["direction"]["lead"].startswith("You have not traded")
    assert r["skipping"]["lead"] == "Skipping saved you $409.50: the day you passed on would have made \u2212$409.50 on average by coin flip."
    decide(c, sid, 2, "skip"), decide(c, sid, 3, "short")
    r = c.get(f"{API}/sets/{sid}/review").json()
    assert (r["biggest_missed"], r["best"], r["worst"], r["direction"]["won"]) == (2, None, None, 0)      # one trade is neither the best nor the worst
    assert r["direction"]["lead"] == "Your direction lost $214.50 over 1 trade after costs. A coin flip on the same date averages \u2212$14.50."
    assert r["direction"]["second"] == "None of the 2 possible coin-flip sets did worse than you. Your side did worse than the other one."


# ------------------------------------------------------------------------------------------------ the account
RULES = {"plain": {"starting_balance": 50_000},
         "trailing": {"starting_balance": 50_000, "profit_target": 1_500, "drawdown": {"kind": "trailing_end_of_day", "amount": 1_000}, "daily_loss_limit": {"amount": 600, "on_breach": "stop_for_day"}},
         "intraday": {"starting_balance": 50_000, "drawdown": {"kind": "trailing_intraday", "amount": 900, "stops_rising_at": 100}},
         "daily": {"starting_balance": 50_000, "drawdown": {"kind": "static", "amount": 2_000}, "daily_loss_limit": {"amount": 500, "on_breach": "fail"}, "fees": {"commission_per_contract": 1.0}},
         "paid": {"starting_balance": 50_000, "drawdown": {"kind": "trailing_end_of_day", "amount": 1_500}, "payout": {"profit_split_percent": 90, "threshold": 200, "buffer": 100}}}


@pytest.mark.parametrize("right", [True, False])
def test_the_account_of_days_in_a_row_equals_the_simulator_on_trades_built_by_hand(right, use, tmp_path):
    """One set of mostly right decisions and one of mostly wrong ones, each under five sets of rules in two sizes."""
    from strata.account.simulate import simulate
    days = weekdays()[:12]
    frames = {str(d): without(lively(d, k), d, "13:00", "17:00") if k == 4 else lively(d, k) for k, d in enumerate(days)}  # the fifth is a half day: never offered, and a day of the account
    write(tmp_path, list(frames.values()))
    c, offered, trades, choices, seen = use(tmp_path), [d for k, d in enumerate(days) if k != 4], [], [], set()
    for k, d in enumerate(offered):
        sides = {x: by_hand(rows_of(frames[str(d)]), None, utc("09:35", NY, d), utc("16:00", NY, d), x, 20, 40, 1, 2.25, 1, 20.0) for x in ("long", "short")}
        better = max(sides, key=lambda x: sides[x]["net"])
        choices.append("skip" if k in (2, 6) else better if right != (k in (0, 7)) else {"long": "short", "short": "long"}[better])
        if choices[-1] != "skip":
            t = sides[choices[-1]]
            seen.add("both" if t["ambiguous"] else t["reason"])
            trades.append({"entry_time": utc("09:35", NY, d).isoformat(), "exit_time": t["marks"][-1][0].isoformat(), "trade_date": str(d), "pnl": t["net"], "contracts": 1, "exit_inside": t["reason"] in ("stop", "target"),
                           "marks": [{"time": e.isoformat(), "low": lo, "high": hi, "close": cl} for e, lo, hi, cl in t["marks"]]})
    sid = start(c, count=11, order="in_a_row")["id"]
    assert [r["date"] for r in play(c, sid, choices)] == [str(d) for d in offered]
    for (name, rules), size in ((x, n) for x in RULES.items() for n in (1, 2)):
        mine = simulate(rules, trades, size=size, data_end=str(offered[-1]))
        r = c.post(f"{API}/sets/{sid}/account", json={"rules": rules, "size": size}).json()
        assert r["continuous"] is True and r["outcome"] == mine["status"], (name, size)
        if mine["decided"]:
            assert (r["rule"], r["balance"]) == (mine["rule"], pytest.approx(mine["balance"], abs=0.02)) and r["day"] == (mine["day"] if mine["status"] != "unresolved" else None)
        else:
            assert [(w["outcome"], w["rule"]) for w in r["two_ways"]] == [(mine[x]["status"], mine[x]["rule"]) for x in ("conservative", "optimistic")]
            assert ("either way" in r["lead"]) == (r["two_ways"][0]["outcome"] == r["two_ways"][1]["outcome"])
        strict = mine if mine["decided"] else mine["conservative"]
        daily, shown, paid = {x["day"]: x for x in mine["daily"]}, {x["date"]: x for x in r["path"]}, {p["day"]: p["withdrawn"] for p in strict.get("payouts") or []}
        assert list(shown) == [str(d) for d in days if str(d) <= (r["day"] or str(days[-1]))]  # every day in order, the skipped ones and the half day too
        balance = 50_000
        for d, x in shown.items():
            balance = daily[d]["closing_balance"] - paid.get(d, 0) if d in daily else balance
            assert x["balance"] == pytest.approx(balance, abs=0.02) and x["traded"] == (d in daily)
            assert d not in daily or x["threshold"] == (None if daily[d]["threshold"] is None else pytest.approx(daily[d]["threshold"], abs=0.02))
        assert r["path"][-1]["balance"] == pytest.approx(strict["balance"], abs=0.02)
        assert "one account over one stretch of 11 days" in r["limits"] and "With the target first" in r["limits"]
        assert not re.search("\u2014|conservative|optimistic|[_`]", r["lead"] + r["limits"] + (r["second"] or ""))
        seen |= {r["outcome"], r["rule"], *(["payout"] if paid else []), *(["day stopped"] if r["daily_limit_stops"] else [])} - {None}
    assert seen >= ({"stop", "target", "both", "flat_time", "passed", "unresolved", "payout"} if right else {"stop", "both", "failed", "drawdown", "daily_loss_limit", "day stopped", "unresolved"}), seen


def test_an_account_is_opened_on_the_first_day_offered_and_lives_through_the_days_without_a_trade(use, tmp_path):
    c, sid, _ = scripted_set(use, tmp_path, ["up", "down", "up", "up", "down", "up", "up"], "in_a_row")  # Monday 13 October to Tuesday 21 October
    rules = {"starting_balance": 50_000, "profit_target": 3_000, "drawdown": {"kind": "trailing_end_of_day", "amount": 1_000}}

    def account(**more) -> dict:
        return c.post(f"{API}/sets/{sid}/account", json={"rules": {**rules, **more}, "size": 1}).json()
    decide(c, sid, 1, "skip"), decide(c, sid, 2, "skip")
    r = account(max_calendar_days=2)  # two days, both skipped: the account is over before a trade was made
    assert (r["outcome"], r["rule"], r["day"], r["balance"], r["complete"]) == ("failed", "max_calendar_days", "2025-10-14", 50_000, False) and "its time had run out" in r["lead"]
    r = account(max_calendar_days=3)
    assert (r["outcome"], r["day"], r["trades_taken"]) == ("unresolved", None, 0) and [x["balance"] for x in r["path"]] == [50_000, 50_000] and "still be open, at $50,000" in r["lead"]
    decide(c, sid, 3, "long"), decide(c, sid, 4, "skip"), decide(c, sid, 5, "long")
    r = account()
    assert r["path"] == [{"date": "2025-10-13", "balance": 50_000, "threshold": 49_000, "traded": False}, {"date": "2025-10-14", "balance": 50_000, "threshold": 49_000, "traded": False},
                         {"date": "2025-10-15", "balance": 50_795.5, "threshold": 49_000, "traded": True}, {"date": "2025-10-16", "balance": 50_795.5, "threshold": 49_795.5, "traded": False},
                         {"date": "2025-10-17", "balance": 50_386, "threshold": 49_795.5, "traded": True}]
    assert r["outcome"] == "unresolved" and r["closest_to_threshold"] == pytest.approx(50_386 - 49_795.5) and "It came within $590.50 of the level that ends it." == r["second"]
    decide(c, sid, 6, "long"), decide(c, sid, 7, "long")
    r = account(max_calendar_days=7)  # opened on Monday the 13th, so its last day is Sunday the 19th: the trades of the 20th and 21st come too late
    assert (r["outcome"], r["rule"], r["day"], r["path"][-1]["date"]) == ("failed", "max_calendar_days", "2025-10-19", "2025-10-17") and "Two later trades are not in it." in r["second"]
    r = account(profit_target=1_900)
    assert (r["outcome"], r["day"], r["balance"], r["complete"]) == ("passed", "2025-10-21", 51_977, True)
    assert r["lead"] == "With these rules the account would have passed on 21 October 2025, at $51,977."
    c, sid, _ = scripted_set(use, tmp_path / "after", ["up", "up", "up", "up"], "in_a_row")
    decide(c, sid, 1, "long"), [decide(c, sid, n, "skip") for n in (2, 3, 4)]
    r = account(max_calendar_days=2)  # its last day is the 14th, on which nothing was traded any more: it is over all the same
    assert (r["outcome"], r["rule"], r["day"], r["balance"], len(r["path"])) == ("failed", "max_calendar_days", "2025-10-14", 50_795.5, 2)
    assert (account(max_calendar_days=5)["outcome"], account()["outcome"]) == ("unresolved", "unresolved")


def test_days_in_random_order_are_never_called_an_account_that_passed_or_failed(use, tmp_path):
    c, sid, kind = scripted_set(use, tmp_path, ["up", "down", "dip", "both", "up"])
    play(c, sid, ["long", "long", "long", "short", "skip"])
    rules = {"starting_balance": 50_000, "profit_target": 500, "drawdown": {"kind": "static", "amount": 409}, "daily_loss_limit": {"amount": 410, "on_breach": "stop_for_day"}}
    r = c.post(f"{API}/sets/{sid}/account", json={"rules": rules, "size": 1})
    assert not re.search(r"pass(ed|es)?\b|fail", r.text, re.I) and r.json()["continuous"] is False and "not the life of an account" in r.json()["lead"]
    dates = private(tmp_path, sid)["dates"]
    # by hand: the stop costs $409.50, and the bar that reaches it is worth no less; on the way up it was never down more than its own costs, both commissions and the tick of $5;
    # the dip was 15.25 points down with one commission paid, and still made what the drift makes
    mine = {dates[0]: (TARGET, -9.5, False, False), dates[1]: (STOP, STOP, False, True), dates[2]: (DRIFT["long"], -307.25, False, False), dates[3]: (STOP, STOP, False, True)}
    assert [(x["date"], x["net"], x["worst_open"], x["would_break_daily_limit"], x["would_use_up_drawdown"]) for x in r.json()["days"]] == [(d, *mine[d]) for d in sorted(mine)]
    twice = c.post(f"{API}/sets/{sid}/account", json={"rules": rules, "size": 2}).json()  # the dip is now $614.50 down, though it ends $371 up
    assert [x["would_break_daily_limit"] for x in twice["days"]] == [kind[d] != "up" for d in sorted(mine)]
    assert twice["second"].startswith("The open loss would have reached the daily loss limit of $410 on three of the four days you traded.")


def test_rules_that_cannot_be_used_say_where(use, tmp_path):
    c, sid, _ = scripted_set(use, tmp_path, ["up", "down"])
    decide(c, sid, 1)

    def refused(body) -> list[str]:
        r = c.post(f"{API}/sets/{sid}/account", json=body)
        assert r.status_code == 422
        return [p["field"] for p in r.json()["detail"].get("problems", [])]
    assert refused({"rules": {}}) == ["rules.starting_balance"] and refused({"rules": None}) == ["rules"]
    assert refused({"rules": {"starting_balance": -1}, "size": 0}) == ["size", "rules.starting_balance"] and refused({"rules": RULES["plain"], "size": True}) == ["size"]
    assert refused({"rule": {}}) == ["rule"] and refused([]) == []


# ------------------------------------------------------------------------------------------------ the Library
def test_the_library_lists_every_set_and_names_no_open_day(use, tmp_path):
    from strata.plan import library as whole
    from strata.practice import library
    c, sid, _ = scripted_set(use, tmp_path, ["up", "down", "up", "drift"])
    play(c, sid, ["long", "skip"])
    entry = library.entries()[0]
    assert {k: entry[k] for k in ("ref", "kind", "title", "question", "symbol", "status", "href", "figure")} == {
        "ref": f"practice:{sid}", "kind": "practice", "title": "NQ, New York 09:35, 4 days in random order", "question": "", "symbol": "NQ", "status": "in_progress", "href": f"/practice/{sid}",
        "figure": "2 of 4 rounds decided. +$795.50 over 1 trade, a coin flip +$193."}
    names_nothing(json.dumps(library.entries()), private(tmp_path, sid))
    listed = library.entries()  # the Library's own grouping, sorting and search take it as one of theirs
    whole._group_all(listed), listed.sort(key=lambda e: (str(e["created"]), e["_id"]))
    assert listed[0]["group"] and listed[0]["_reading"] == "" and set(whole._public(listed[0])) >= {"ref", "stale", "headline", "source_label", "seq", "uses", "consulted", "created"}
    c.post(f"{API}/sets/{sid}/stop")
    assert library.entries()[0]["figure"].startswith("Ended after 2 of 4 rounds.") and library.entries()[0]["status"] == "stopped"
