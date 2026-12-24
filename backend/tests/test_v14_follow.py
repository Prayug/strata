"""V14: an answer followed forward (strata.plan.follow, strata.api.follow_api): frozen today, judged only on days that had not begun."""
from __future__ import annotations

import math
from datetime import date, datetime, timezone
from itertools import product

import numpy as np
import polars as pl
import pytest

from strata.core import calendar as cal
from strata.plan import follow as F
from strata.plan import library as L
from strata.research import forward as FW
from tests.test_v12_library import folder  # noqa: F401  (a throw-away data folder)

FIRST, LAST = date(2024, 1, 2), date(2024, 6, 28)
FROZEN = datetime(2024, 3, 28, 22, 0, tzinfo=timezone.utc)      # after the close of 28 March; 29 March is Good Friday: 1 April is the first that counts
ALL = cal.trading_days(FIRST, LAST)
BEFORE, AFTER = [d for d in ALL if d <= date(2024, 3, 28)], [d for d in ALL if d >= date(2024, 4, 1)]
GREEN = {"type": "compare", "left": {"type": "price", "at": {"clock": "09:35"}}, "op": ">", "right": {"type": "open"}}
UP = {"type": "compare", "left": {"type": "close"}, "op": ">", "right": {"type": "price", "at": {"clock": "09:35"}}}
FOLLOW = {"kind": "study", "symbol": "SPY", "period": {"end": "2024-03-28"},
          "measure": {"type": "frequency", "outcome": {"type": "any", "of": [{"type": "all", "of": [GREEN, UP]}, {"type": "all", "of": [{**GREEN, "op": "<"}, {**UP, "op": "<"}]}]}},
          "groups": [{"label": "Follow the candle"}, {"label": "Always guess up", "measure": {"type": "frequency", "outcome": UP}}]}
SHARE = {"kind": "study", "symbol": "SPY", "period": {"end": "2024-03-28"}, "where": [GREEN], "measure": {"type": "frequency", "outcome": UP}}
NEXT = {"kind": "study", "symbol": "SPY", "period": {"end": "2024-03-28"}, "where": [{"type": "compare", "left": "close", "op": "<", "right": "open"}],
        "measure": {"type": "frequency", "outcome": {"type": "compare", "left": {"type": "close", "day": 1}, "op": ">", "right": {"type": "close"}}}}
CALL = {"kind": "backtest", "symbol": "SPY", "period": {"end": "2024-03-28"}, "legs": [{"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 0}}],
        "entry": {"at": ["09:35"], "where": [GREEN]}, "exits": {"time": "15:30"}, "costs": {"slippage_percent": 3, "commission_per_contract": 0.7}}


def bars(days: list[date], seed: int = 5, bump: dict | None = None) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Minute and daily bars of a made-up SPY; one seed gives one path, whichever of its days are asked for."""
    rows, daily = [], []
    for d in ALL:
        rng = np.random.default_rng([seed, d.toordinal()])
        o, c = cal.session_bounds(d)
        n = int((c - o).total_seconds() // 60)
        path = 500 + np.cumsum(rng.normal(0, 0.12, n + 1))
        if bump and d in bump:
            path = path + np.linspace(0, bump[d], n + 1)
        if d not in days:
            continue
        t0 = int(o.timestamp())
        rows += [(t0 + 60 * k, path[k], max(path[k], path[k + 1]) + 0.02, min(path[k], path[k + 1]) - 0.02, path[k + 1], 1e4) for k in range(n)]
        daily.append((d, path[0], float(path.max()) + 0.02, float(path.min()) - 0.02, path[-1], 1e7))
    names = ["open", "high", "low", "close", "volume"]
    minutes = pl.DataFrame(rows, schema=["ts", *names], orient="row").with_columns(pl.from_epoch("ts", time_unit="s").dt.replace_time_zone("UTC").cast(pl.Datetime("us", "UTC")))
    return minutes, pl.DataFrame(daily, schema=["date", *names], orient="row")


def calls(minutes: pl.DataFrame) -> tuple[pl.DataFrame, list[dict]]:
    """A trade a minute of the same-day calls near the money, at what they would be worth now and a little for the time left."""
    rows, index = [], []
    for (d,), day in minutes.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").dt.date().alias("d")).group_by("d", maintain_order=True):
        left = np.sqrt(1 - np.arange(day.height) / day.height)
        for k in range(496, 505):
            p = np.round(np.maximum(day["close"].to_numpy() - k, 0) + 0.9 * left + 0.05, 2)
            occ = f"SPY{d:%y%m%d}C{k * 1000:08d}"
            rows.append(day.select("ts").with_columns(occ=pl.lit(occ), expiration=pl.lit(d), strike=pl.lit(float(k)), right=pl.lit("C"), open=pl.Series(p), high=pl.Series(p), low=pl.Series(p),
                                                      close=pl.Series(p), volume=pl.lit(10), trade_count=pl.lit(3), vwap=pl.Series(p)))
            index.append({"date": d, "occ": occ, "expiration": d, "strike": float(k), "right": "C", "bars": day.height, "status": "ok"})
    return pl.concat(rows), index


def add(store, days: list[date], options: bool = False, **kw) -> None:
    minutes, daily = bars(days, **kw)
    store.write_daily("SPY", daily, provider="yahoo")
    store.write_bars("SPY", "1m", minutes, provider="alpaca")
    if options:
        store.write_option_bars("SPY", "alpaca", *calls(minutes))
    store.rebuild_manifest("SPY")


@pytest.fixture
def world(folder, monkeypatch):  # noqa: F811
    """A store that holds the days up to the freezing, a clock that can be moved, and the application's toolkit calculating in this process."""
    from strata.api import plan_api
    from strata.data.store import MarketStore, SymbolMeta
    from strata.plan.toolkit import Toolkit
    from strata.plan.worker import Inline
    store = MarketStore(folder / "market")
    store.upsert_symbol(SymbolMeta(symbol="SPY", kind="etf"))
    add(store, BEFORE)
    kit = Toolkit(store, folder / "plan_results", Inline(store.root, check_code=False), origin={"via": "website"})
    monkeypatch.setattr(plan_api, "_kit", lambda: kit)
    monkeypatch.setattr(F, "_kit", lambda store: kit)
    clock = {"now": FROZEN}
    monkeypatch.setattr(FW, "_now", lambda: clock["now"])

    class World:
        def ask(self, plan: dict, question: str = "Does it hold?") -> str:
            out = kit.call("run_backtest" if plan["kind"] == "backtest" else "run_study", {"plan": plan, "question": question})
            assert "error" not in out, out
            return out["result_id"]

        def later(self, until: date, days: list[date] | None = None, **kw) -> None:
            clock["now"] = datetime(until.year, until.month, until.day, 23, 0, tzinfo=timezone.utc)
            add(store, days if days is not None else [d for d in AFTER if d <= until], **kw)

    w = World()
    w.store, w.kit, w.clock = store, kit, clock
    return w


def by_hand(days: list[date], **kw) -> dict[str, tuple[bool, bool] | None]:
    """Worked out from the bars alone: (the candle was right, up was right) per day, None where the first five minutes ended where they began."""
    minutes, _ = bars(days, **kw)
    out = {}
    for d in days:
        o, c = (x.astimezone(timezone.utc) for x in cal.session_bounds(d))
        day = minutes.filter((pl.col("ts") >= o) & (pl.col("ts") < c))
        a, b, z = day["open"][0], day["close"][4], day["close"][-1]
        out[d.isoformat()] = None if a == b else ((b > a) == (z > b) if z != b else False, z > b)
    return out


# ------------------------------------------------------------------------------------------------ what can be followed
def test_what_is_offered_says_what_it_would_be_judged_on_and_how_much_that_can_show(world):
    rid = world.ask(FOLLOW, "Does the opening candle call the day?")
    o = F.offer(rid)
    hand = [v for v in by_hand(BEFORE).values() if v]
    assert o["can"] and o["idea"] == "Does the opening candle call the day?" and o["first"] == "2024-04-01"
    assert (o["past"]["k"], o["past"]["n"]) == (sum(a for a, _ in hand), len(hand))
    assert o["past"]["against"]["label"] == "Always guess up" and o["past"]["against"]["only_first"] == sum(a and not b for a, b in hand)
    assert o["judge"] == {"of": "days", "after": 60, "than": "other", "above": None} and "Always guess up" in o["rule"] and "first 60 days" in o["rule"]
    assert 0 < o["chance"]["by_luck"] < 0.5, "two rules that are right equally often: ties are not a win"
    assert o["weeks"] == 12 and o["held"] is None
    level = F.offer(rid, after=20, than="level", above=50)
    assert level["judge"] == {"of": "days", "after": 20, "than": "level", "above": 50.0} and "more than 50% of the first 20 days" in level["rule"]
    assert level["chance"]["by_luck"] == pytest.approx(sum(math.comb(20, k) for k in range(11, 21)) / 2 ** 20)


@pytest.mark.parametrize("after,than,above", [(9, None, None), (1001, None, None), (60, "better", None), (60, "level", 100), (60, "level", -1), (60, "level", float("nan"))])
def test_a_rule_that_cannot_be_judged_is_refused(world, after, than, above):
    rid = world.ask(FOLLOW)
    with pytest.raises(L.LibraryError):
        F.offer(rid, after, than, above)
    with pytest.raises(L.LibraryError):
        F.start(rid, "x", after, than, above)
    assert F.listing() == []


def test_a_share_without_a_second_rule_is_held_against_the_other_days(world):
    rid = world.ask(SHARE)
    o = F.offer(rid)
    others = o["past"]["others"]
    assert o["judge"]["than"] == "level" and o["judge"]["above"] == round(others["percent"], 1) and o["past"]["against"] is None
    with pytest.raises(L.LibraryError):
        F.offer(rid, than="other")


def test_what_cannot_be_followed_says_why(world):
    average = world.ask({"kind": "study", "symbol": "SPY", "period": {"end": "2024-03-28"}, "measure": {"type": "statistics", "value": {"type": "change", "from": "open", "to": "close"}}})
    assert not F.offer(average)["can"] and "one share of days" in F.offer(average)["why"]
    assert "do not" not in (F.cannot({"status": "withheld"}) or "") and F.cannot({"status": "withheld", "kind": "study"})
    assert "import" in F.cannot({"status": "confirmed", "kind": "study", "asset_class": "future", "figures": {}}).lower()
    with pytest.raises(L.LibraryError):
        F.start(average)
    with pytest.raises(L.LibraryError) as e:
        F.offer("0" * 12)
    assert e.value.kind == "not_found"


def test_the_chance_of_a_paired_rule_is_the_exact_one():
    for n, a, b in ((3, 0.3, 0.2), (4, 0.25, 0.25), (2, 0.5, 0.5)):
        exact = sum(math.prod({1: a, -1: b, 0: 1 - a - b}[x] for x in xs) for xs in product((1, -1, 0), repeat=n) if sum(xs) > 0)
        assert F._ahead(n, a, b) == pytest.approx(exact)


# ------------------------------------------------------------------------------------------------ the days since
def test_only_days_that_had_not_begun_count_and_they_are_the_ones_counted_by_hand(world):
    rid = world.ask(FOLLOW)
    made = F.start(rid, "The candle calls the day", after=20)
    assert not made["already"] and made["first"] == "2024-04-01"
    one = F.one(made["id"])
    assert one["state"] == "waiting" and "1 Apr 2024" in one["second"] and one["days"] == [] and one["to_write"] == 0
    world.later(date(2024, 4, 12))
    one = F.look(made["id"], world.store)
    days = [d for d in AFTER if d <= date(2024, 4, 12)]
    hand = {d: v for d, v in by_hand(days).items() if v}
    assert {x["date"]: (x["right"], x["against"]) for x in one["days"]} == hand and one["sessions"] == len(days) == 10
    assert one["state"] == "counting" and (one["tally"]["k"], one["tally"]["n"]) == (sum(a for a, _ in hand.values()), len(hand))
    assert f"{20 - len(hand)} to go" in one["why"] and one["sound"] and one["result"] != rid
    rec = L.record(one["result"])
    assert rec["origin"]["by"] == "follow" and rec["origin"]["run_again_from"] == rid and rec["sessions"]["first"] == "2024-04-01"
    assert one["result"] not in [e["_id"] if "_id" in e else e["ref"].split(":")[1] for e in L.entries(recent=True)["entries"]], "a followed day is not a question that was asked"


def test_the_verdict_rests_on_the_first_days_and_nothing_later_turns_it(world):
    made = F.start(world.ask(FOLLOW), "The candle calls the day", after=20, than="level", above=50)
    world.later(date(2024, 5, 10))
    one = F.look(made["id"], world.store)
    counted = [v for v in by_hand([d for d in AFTER if d <= date(2024, 5, 10)]).values() if v]
    k = sum(a for a, _ in counted[:20])
    assert one["tally"]["n"] == 20 and one["tally"]["k"] == k and one["state"] == ("passed" if k > 10 else "failed")
    said = one["lead"]
    assert said.startswith("It held up." if k > 10 else "It failed.") and f"{k} of the first 20 days" in said and "50% it had to beat" in said
    world.later(LAST)
    after = F.look(made["id"], world.store)
    assert (after["state"], after["lead"], after["tally"]) == (one["state"], said, one["tally"]) and after["counted"] > one["counted"] and "do not change this" in after["why"]


def test_prices_corrected_afterwards_are_noted_and_change_nothing(world):
    made = F.start(world.ask(FOLLOW), "The candle calls the day", after=10)
    until = date(2024, 4, 12)
    world.later(until)
    one = F.look(made["id"], world.store)
    wrong = next(d for d, v in by_hand([d for d in AFTER if d <= until]).items() if v)
    was = next(x for x in one["days"] if x["date"] == wrong)
    add(world.store, [date.fromisoformat(wrong)], bump={date.fromisoformat(wrong): -40.0 if was["against"] else 40.0})
    again = F.look(made["id"], world.store)
    assert again["days"] == one["days"] and again["lead"] == one["lead"] and again["sound"]
    assert [r["session"] for r in again["revisions"]] == [wrong] and F.look(made["id"], world.store)["revisions"] == again["revisions"], "noted once"


def test_a_session_whose_prices_end_at_noon_is_not_judged_at_noon(world):
    made = F.start(world.ask(FOLLOW), "x")
    day = date(2024, 4, 2)
    world.later(date(2024, 4, 1))
    world.clock["now"] = datetime(2024, 4, 2, 23, 0, tzinfo=timezone.utc)
    minutes, daily = bars([day])
    world.store.write_daily("SPY", daily, provider="yahoo")
    world.store.write_bars("SPY", "1m", minutes.head(150), provider="alpaca")
    world.store.rebuild_manifest("SPY")
    one = F.look(made["id"], world.store)
    assert one["last"] == "2024-04-01" and one["awaiting_data"] == ["2024-04-02"] and one["to_write"] == 1
    add(world.store, [day])
    assert F.look(made["id"], world.store)["last"] == "2024-04-02"


def test_an_outcome_known_only_the_day_after_is_counted_once_it_is_known(world):
    made = F.start(world.ask(NEXT), "Down days are followed by up days", after=10)
    _, daily = bars(ALL)
    rows = {d: (o, c) for d, o, c in daily.select("date", "open", "close").iter_rows()}
    down = [d for d in AFTER if rows[d][1] < rows[d][0]]
    world.later(down[0])
    one = F.look(made["id"], world.store)
    assert one["days"] == [] and one["waiting"] == 1 and one["state"] == "counting" and "none gave a day that counts" in one["second"]
    nxt = AFTER[AFTER.index(down[0]) + 1]
    world.later(nxt)
    one = F.look(made["id"], world.store)
    assert [(x["date"], x["right"]) for x in one["days"]] == [(down[0].isoformat(), rows[nxt][1] > rows[down[0]][1])]


def test_a_strategy_is_judged_on_its_first_trades_after_costs(world):
    add(world.store, BEFORE, options=True)
    rid = world.ask(CALL)
    o = F.offer(rid, after=10)
    assert o["judge"] == {"of": "trades", "after": 10, "than": "level", "above": 0.0} and "together make money after costs" in o["rule"] and "0.70" in o["costs"]
    pnl = [t["pnl"] for t in L.record(rid)["_trades"]]
    assert o["past"]["n"] == len(pnl) >= 20 and o["past"]["net"] == round(sum(pnl), 2) and 0.3 < o["chance"]["by_luck"] < 0.7
    made = F.start(rid, "Buy the green candle", after=10)
    until = date(2024, 5, 31)
    world.later(until, options=True)
    one = F.look(made["id"], world.store)
    direct = world.ask({**CALL, "period": {"start": "2024-04-01", "end": until.isoformat()}}, "asked by itself")
    assert [(x["date"], x["pnl"]) for x in one["days"]] == [(t["exit_time"][:10], round(t["pnl"], 2)) for t in L.record(direct)["_trades"]] and len(one["days"]) >= 15
    minutes, _ = bars(AFTER)
    green = []
    for d in [d for d in AFTER if d <= until]:
        o_, c_ = (x.astimezone(timezone.utc) for x in cal.session_bounds(d))
        day = minutes.filter((pl.col("ts") >= o_) & (pl.col("ts") < c_))
        if day["close"][4] > day["open"][0]:
            green.append(d.isoformat())
    assert [x["entered"] for x in one["days"]] == green
    avg = sum(x["pnl"] for x in one["days"][:10]) / 10
    assert one["tally"]["average"] == round(avg, 2) and one["state"] == ("passed" if avg > 0 else "failed")
    assert one["lead"] == f"{'It held up' if avg > 0 else 'It failed'}. The first 10 trades {'made' if avg > 0 else 'lost'} ${abs(avg):,.2f} each on average after costs."


def test_what_it_looks_back_on_is_known_on_the_first_day_that_counts(world):
    gap = {"kind": "study", "symbol": "SPY", "period": {"end": "2024-03-28"}, "where": [{"type": "compare", "left": "gap_percent", "op": ">", "right": 0}],
           "measure": {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": "open"}}}
    made = F.start(world.ask(gap), "Gaps up go on", after=10)
    world.later(date(2024, 4, 12))
    one = F.look(made["id"], world.store)
    rows = [(d, o, c) for d, o, c in bars(ALL)[1].select("date", "open", "close").iter_rows()]
    hand = [(d.isoformat(), c > o) for (_, _, before), (d, o, c) in zip(rows, rows[1:]) if o > before and date(2024, 4, 1) <= d <= date(2024, 4, 12)]
    assert [(x["date"], x["right"]) for x in one["days"]] == hand and hand


def test_a_session_without_prices_is_named_and_its_later_arrival_changes_nothing(world):
    made = F.start(world.ask(FOLLOW), "x", after=10)
    until, hole = date(2024, 4, 12), date(2024, 4, 4)
    world.later(until, [d for d in AFTER if d <= until and d != hole])
    one = F.look(made["id"], world.store)
    assert one["missing"] == [hole.isoformat()] and one["sessions"] == 10 and hole.isoformat() not in [x["date"] for x in one["days"]]
    add(world.store, [hole])
    again = F.look(made["id"], world.store)
    assert again["days"] == one["days"] and hole.isoformat() in [r["session"] for r in again["revisions"]] and again["missing"] == one["missing"]


def test_how_many_sessions_could_be_counted_now(world):
    made = F.start(world.ask(FOLLOW), "x")
    assert F.one(made["id"], world.store)["ready"] == 0
    world.later(date(2024, 4, 5))
    world.clock["now"] = datetime(2024, 4, 9, 23, 0, tzinfo=timezone.utc)
    one = F.one(made["id"], world.store)
    assert (one["to_write"], one["ready"], one["sessions"]) == (7, 5, 0)
    one = F.look(made["id"], world.store)
    assert (one["to_write"], one["ready"], one["sessions"]) == (2, 0, 5)


def test_the_answer_says_that_it_is_followed_and_is_not_said_to_be_run_again(world):
    rid = world.ask(FOLLOW)
    made = F.start(rid, "The candle calls the day")
    world.later(date(2024, 4, 5))
    one = F.look(made["id"], world.store)
    v, w = L.result_view(rid), L.result_view(one["result"])
    assert [(f["of"], f["id"]) for f in v["followed"]] == [("source", made["id"])] and v["neighbours"]["run_again_as"] == []
    [entry] = [e for e in L.entries()["entries"] if e["ref"] == f"result:{one['result']}"]
    assert entry["made_by"] == "follow" and "from 1 Apr 2024 to 5 Apr 2024" in entry["subtitle"], entry["subtitle"]
    assert [(f["of"], f["id"]) for f in w["followed"]] == [("days", made["id"])] and w["neighbours"]["run_again_from"]["ref"] == f"result:{rid}"


def test_a_collector_that_runs_on_its_own_counts_them_too(folder):  # noqa: F811
    """Nothing of the application is loaded there: the days are calculated in the collector's own process."""
    import json
    import os
    import subprocess
    import sys
    from pathlib import Path

    from strata.data.store import MarketStore, SymbolMeta
    from strata.plan.toolkit import Toolkit
    from strata.plan.worker import Inline
    store = MarketStore(folder / "market")
    store.upsert_symbol(SymbolMeta(symbol="SPY", kind="etf"))
    add(store, BEFORE)
    out = Toolkit(store, folder / "plan_results", Inline(store.root, check_code=False), origin={"via": "website"}).call("run_study", {"plan": FOLLOW, "question": "q"})
    at = FW._now
    try:
        FW._now = lambda: FROZEN
        made = F.start(out["result_id"], "x")
    finally:
        FW._now = at
    add(store, [d for d in AFTER if d <= date(2024, 4, 5)])
    code = """
import json, sys
from datetime import datetime, timezone
from strata.data.store import MarketStore
from strata.research import forward as FW
FW._now = lambda: datetime(2024, 4, 5, 23, 0, tzinfo=timezone.utc)
rows = FW.evaluate_active(MarketStore())
print(json.dumps({"rows": rows, "app": "strata.api.app" in sys.modules}))
"""
    ran = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=240, cwd=Path(__file__).parents[1], env={**os.environ, "STRATA_DATA_DIR": str(folder)})
    said = json.loads(ran.stdout.strip().splitlines()[-1]) if ran.stdout.strip() else ran.stderr[-800:]
    assert said["app"] is False and [(r["id"], r["newly_sealed"]) for r in said["rows"]] == [(made["id"], 5)], said
    assert F.one(made["id"])["sessions"] == 5


def test_the_same_idea_is_not_frozen_twice_and_one_that_was_stopped_keeps_its_record(world):
    rid = world.ask(FOLLOW)
    a, b, c = F.start(rid, "x"), F.start(rid, "y"), F.start(rid, "x", after=30)
    assert b == {"id": a["id"], "already": True, "first": a["first"]} and c["id"] != a["id"] and F.offer(rid)["held"] in (a["id"], c["id"])
    world.later(date(2024, 4, 5))
    F.look(a["id"], world.store)
    ended = F.stop(a["id"])
    assert not ended["active"] and ended["counted"] and [i["id"] for i in F.listing()] == [i["id"] for i in F.listing()] and len(F.listing()) == 2
    assert not F.start(rid, "x")["already"], "one that was stopped can be begun anew, from today"


def test_the_collector_writes_the_new_days_down_by_itself(world):
    made = F.start(world.ask(FOLLOW), "x")
    world.later(date(2024, 4, 5))
    [row] = FW.evaluate_active(world.store)
    assert row["id"] == made["id"] and row["newly_sealed"] == 5 and F.one(made["id"])["sessions"] == 5
    assert FW.evaluate_active(world.store) == [], "nothing new, nothing done"


def test_the_pages(world):
    from fastapi.testclient import TestClient

    from strata.api.app import app
    rid = world.ask(FOLLOW)
    c = TestClient(app)
    if c:
        o = c.get(f"/api/follow/offer/{rid}", params={"after": 30, "than": "level", "above": 52.5}).json()
        assert o.get("can"), o
        assert o["judge"] == {"of": "days", "after": 30, "than": "level", "above": 52.5}
        assert c.get(f"/api/follow/offer/{rid}", params={"after": 5}).status_code == 422 and c.get("/api/follow/offer/zzz").status_code == 404
        made = c.post("/api/follow", json={"result": rid, "idea": " Two  words ", "after": 30}).json()
        assert c.get("/api/follow").json()["ideas"][0]["idea"] == "Two words"
        assert c.get("/api/follow/nope").status_code == 404
        world.later(date(2024, 4, 3))
        one = c.post(f"/api/follow/{made['id']}/look").json()
        assert one["sessions"] == 3 and one["rule"].startswith("It holds up if it is right on more of the first 30 days")
        old = c.get("/api/forward").json()["experiments"]
        assert [e["kind"] for e in old] == ["plan"], "the older page sees it too and can tell it apart"
        assert c.post(f"/api/forward/{made['id']}/version", json={"config": {}}).status_code in (400, 409, 422)
        assert c.post(f"/api/follow/{made['id']}/stop").json()["active"] is False
