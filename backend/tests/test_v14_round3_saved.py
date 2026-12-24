"""V14, third round, saved results: a followed idea is judged on the first N asked days in the order of the days, no session is ever silently
without its trade, two looks at one moment write one record."""
from __future__ import annotations

import errno
import json
import math
import os
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import polars as pl
import pytest

from strata import own_lab as OL
from strata.core import calendar as cal
from strata.lab import investigate as I
from strata.plan import affected as AF
from strata.plan import checkup as C
from strata.plan import follow as F
from strata.plan import library as L
from strata.research import forward as FW
from tests.test_v12_library import folder  # noqa: F401  (a throw-away data folder)
from tests.test_v13_lab_app_investigation import GAP, GAP_GRID, ORB, ORB_GRID, WORDS
from tests.test_v14_own_lab import ask, lab, night, page  # noqa: F401  (a closed research record whose final years were used once)
from tests.test_v14_follow import AFTER, ALL, BEFORE, CALL, FOLLOW, SHARE, add, bars, by_hand, calls, world  # noqa: F401

CLOSES = {d: c for d, c in bars(ALL)[1].select("date", "close").iter_rows()}
# right as soon as one of the next three closes is higher, wrong only after the third: what is right is known sooner
SOONER = {"kind": "study", "symbol": "SPY", "period": {"end": "2024-03-28"},
          "measure": {"type": "frequency", "outcome": {"type": "any", "of": [{"type": "compare", "left": {"type": "close", "day": k}, "op": ">", "right": {"type": "close"}} for k in (1, 2, 3)]}}}
HELD = {**CALL, "entry": {"at": ["09:35"], "max_open": 2}, "legs": [{"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 7}}], "exits": {"time": "15:30", "sessions_later": 2}}


def upto(d: date) -> list[date]:
    return [x for x in AFTER if x <= d]


def dated(minutes: pl.DataFrame) -> tuple[pl.DataFrame, list[dict]]:
    """Like `calls`, for the calls that end seven days after each session as well as those that end on it: what is bought can be sold later."""
    rows, index = [], []
    days = minutes.with_columns(pl.col("ts").dt.convert_time_zone("America/New_York").dt.date().alias("d"))
    for (d,), day in days.group_by("d", maintain_order=True):
        for out in range(0, 8):
            for k in range(496, 505, 2):
                end = d + timedelta(days=out)
                p = [round(max(c - k, 0) + 0.8 * (1 + out) ** 0.5, 2) for c in day["close"]]
                occ = f"SPY{end:%y%m%d}C{k * 1000:08d}"
                rows.append(day.select("ts").with_columns(occ=pl.lit(occ), expiration=pl.lit(end), strike=pl.lit(float(k)), right=pl.lit("C"), open=pl.Series(p), high=pl.Series(p), low=pl.Series(p),
                                                          close=pl.Series(p), volume=pl.lit(10), trade_count=pl.lit(3), vwap=pl.Series(p)))
                index.append({"date": d, "occ": occ, "expiration": end, "strike": float(k), "right": "C", "bars": day.height, "status": "ok"})
    return pl.concat(rows), index


def add_dated(store, days: list[date], **kw) -> None:
    add(store, days, **kw)
    store.write_option_bars("SPY", "alpaca", *dated(bars(days, **kw)[0]))
    store.rebuild_manifest("SPY")


def at(world, d: date) -> None:  # noqa: F811
    world.clock["now"] = datetime(d.year, d.month, d.day, 23, 0, tzinfo=timezone.utc)


# ------------------------------------------------------------------------------------------------ 1: which days are judged
def test_an_outcome_known_early_does_not_count_early(world):  # noqa: F811
    """Looked at every evening and looked at once: the same days are judged, the first ten in the order of the days."""
    rid = world.ask(SOONER)
    daily, once = F.start(rid, "every evening", after=10, than="level", above=50)["id"], F.start(rid, "once", after=10, than="level", above=51)["id"]
    until = AFTER[24]
    hand = {d: any(CLOSES[AFTER[i + k]] > CLOSES[d] for k in (1, 2, 3)) for i, d in enumerate(AFTER[:20])}
    first = sum(hand[d] for d in AFTER[:10])
    seen = []
    for d in upto(until):
        world.later(d, [d])
        one = F.look(daily, world.store)
        seen.append(one)
        if one["state"] == "counting":
            t, days = one["tally"], [x for x in one["days"] if x["judged"]]
            assert t["n"] == len(days) and [x["date"] for x in days] == [x.isoformat() for x in AFTER[:t["n"]]], "no gap before a day that counts"
            assert t["k"] == sum(hand[x] for x in AFTER[:t["n"]])
    assert one["state"] == ("passed" if first > 5 else "failed") and one["tally"] == {"n": 10, "k": first, "percent": 10.0 * first} and one["revisions"] == []
    other = F.look(once, world.store)
    assert other["tally"] == one["tally"] and [x["date"] for x in other["days"] if x["judged"]] == [x["date"] for x in one["days"] if x["judged"]]
    waits = next(x for x in seen if x["early"] and x["tally"]["n"])
    assert "not decided yet" in waits["why"] and "decided already" in waits["why"] and f"{10 - waits['tally']['n']} to go" in waits["why"]


def test_a_day_whose_outcome_cannot_be_known_is_named_and_the_next_takes_its_place(world):  # noqa: F811
    """The day after a down day is not stored: what came of it is not known, and the day is not left out in silence."""
    made = F.start(world.ask({**SOONER, "measure": {"type": "frequency", "outcome": {"type": "compare", "left": {"type": "close", "day": 1}, "op": ">", "right": {"type": "close"}}}}), "x", after=10, than="level", above=50)
    hole = AFTER[4]
    world.later(AFTER[15], [d for d in AFTER[:16] if d != hole])
    one = F.look(made["id"], world.store)
    judged = [x["date"] for x in one["days"] if x["judged"]]
    assert judged == [d.isoformat() for d in [*AFTER[:3], *AFTER[5:12]]], "neither the day that is missing nor the one before it, whose next close is not known"
    assert [x["date"] for x in one["left_out"]] == [AFTER[3].isoformat(), hole.isoformat()]
    assert one["aside"].startswith("Left out: ") and "4 Apr 2024" in one["aside"] and "5 Apr 2024" in one["aside"] and "no SPY prices were stored" in one["aside"]


def test_trades_are_judged_in_the_order_they_were_entered(world, monkeypatch):  # noqa: F811
    """Read off the record: the third trade ends first, and the first two are still waited for."""
    made = F.start(_strategy(world), "x", after=10)
    ex = FW.get(made["id"])
    fill = lambda i: {"session": AFTER[i].isoformat(), "kind": "fill", "key": f"{AFTER[i]}|p|{1000 + i}", "body": {"time": f"{AFTER[i]}T09:35:00-04:00", "legs": []}}  # noqa: E731
    end = lambda i, on, pnl: {"session": AFTER[on].isoformat(), "kind": "exit", "key": f"{AFTER[i]}|p|{1000 + i}", "body": {"entered": AFTER[i].isoformat(), "pnl": pnl, "how": "x"}}  # noqa: E731
    events = [fill(i) for i in range(12)] + [end(i, i + 1, 100.0) for i in range(2, 12)] + [end(0, 13, -900.0), end(1, 13, -900.0)]
    write = lambda n: FW._reconcile(ex, AFTER[:n], set(AFTER[:n]), [e for e in events if e["session"] <= AFTER[n - 1].isoformat()], {})  # noqa: E731
    write(13)
    one = F.stands(ex)
    assert (one["tally"]["n"], one["state"], one["running"], one["early"], one["counted"]) == (0, "counting", 2, 8, 10)
    assert "2 trades have begun and are not decided yet; 8 after the first of them are decided already" in one["why"]
    write(14)
    one = F.stands(ex)
    assert one["state"] == "failed" and one["tally"]["net"] == -1000.0 and one["counted"] == 12


def _strategy(world) -> str:  # noqa: F811
    add(world.store, BEFORE, options=True)
    return world.ask(CALL)


def test_a_position_held_over_days_is_counted_when_looked_at_every_evening(world):  # noqa: F811
    """Its end lies after the stored prices on the evening it is opened: the calculation leaves it out until then, the record keeps its place."""
    add_dated(world.store, BEFORE[-20:])
    rid = world.ask({**HELD, "period": {"start": BEFORE[-20].isoformat(), "end": "2024-03-28"}})
    made = F.start(rid, "x", after=10)["id"]
    for d in AFTER[:9]:
        at(world, d)
        add_dated(world.store, [d])
        one = F.look(made, world.store)
        assert one["failed"] is None and one["last"] == d.isoformat()
    direct = L.record(world.ask({**HELD, "period": {"start": AFTER[0].isoformat(), "end": AFTER[8].isoformat()}}, "by itself"))
    assert [(x["entered"], x["date"], x["pnl"]) for x in one["days"]] == [(t["entry_date"], t["exit_time"][:10], round(t["pnl"], 2)) for t in direct["_trades"]] and len(one["days"]) >= 3
    assert [r for r in one["revisions"] if r["what"] in ("appeared", "orphan")] == []


# ------------------------------------------------------------------------------------------------ 2: two at one moment
def test_two_looks_at_one_moment_write_one_record(world, monkeypatch):  # noqa: F811
    made = F.start(world.ask(FOLLOW), "x", after=10)["id"]
    world.later(AFTER[7])
    ready, real, wrong = threading.Barrier(2, timeout=60), FW._reconcile, []

    def together(*a, **kw):
        ready.wait()
        return real(*a, **kw)
    monkeypatch.setattr(FW, "_reconcile", together)

    def go():
        try:
            F.look(made, world.store)
        except Exception as e:  # noqa: BLE001
            wrong.append(repr(e))
    both = [threading.Thread(target=go) for _ in range(2)]
    [t.start() for t in both]
    [t.join() for t in both]
    monkeypatch.setattr(FW, "_reconcile", real)
    one = F.one(made)
    assert wrong == [] and one["sound"] and one["sessions"] == 8 and one["counted"] == len([v for v in by_hand(AFTER[:8]).values() if v])
    assert len({(e["kind"], e["key"]) for e in FW.ledger(made)}) == len(FW.ledger(made))


def test_two_freezes_at_one_moment_make_one_idea(world, monkeypatch):  # noqa: F811
    rid = world.ask(FOLLOW)
    ready, real, made = threading.Barrier(3, timeout=60), FW.create, []

    def together(*a, **kw):
        ready.wait()
        return real(*a, **kw)
    monkeypatch.setattr(FW, "create", together)
    both = [threading.Thread(target=lambda: made.append(F.start(rid, "x"))) for _ in range(3)]
    [t.start() for t in both]
    [t.join() for t in both]
    assert len(F.listing()) == 1 and len({m["id"] for m in made}) == 1 and sorted(m["already"] for m in made) == [False, True, True]


def test_an_idea_that_was_stopped_takes_no_entry_any_more(world, monkeypatch):  # noqa: F811
    made = F.start(world.ask(FOLLOW), "x")["id"]
    world.later(AFTER[2])
    F.look(made, world.store)
    before = FW.ledger(made)
    real = FW._reconcile

    def stopped(*a, **kw):
        FW.stop(made)
        return real(*a, **kw)
    world.later(AFTER[5])
    monkeypatch.setattr(FW, "_reconcile", stopped)  # it is stopped while the days are calculated
    F.look(made, world.store)
    monkeypatch.setattr(FW, "_reconcile", real)
    assert not F.look(made, world.store)["active"] and FW.ledger(made) == before


# ------------------------------------------------------------------------------------------------ 3: no session without its trade, or its reason
def test_what_was_looked_at_and_still_waits_is_not_offered_for_counting(world):  # noqa: F811
    """The share prices are here, the option trades of one day are not: pressing Count changes nothing until something is stored, and the page says why."""
    made = F.start(_strategy(world), "x", after=10)["id"]
    minutes, _ = bars(AFTER)
    gone = [d for d in AFTER[:6] if _green(minutes, d)][-2]
    add(world.store, AFTER[:6])
    for d in AFTER[:6]:
        if d != gone:
            world.store.write_option_bars("SPY", "alpaca", *calls(bars([d])[0]))
    world.store.rebuild_manifest("SPY")
    at(world, AFTER[5])
    assert F.one(made, world.store)["ready"] == 6
    one = F.look(made, world.store)
    assert one["held_back"] == {"date": gone.isoformat(), "why": "no option trades were stored", "soon": False}
    assert one["ready"] == 0 and one["to_write"] == 6 - AFTER.index(gone)
    world.store.write_option_bars("SPY", "alpaca", *calls(bars([gone])[0]))
    world.store.rebuild_manifest("SPY")
    assert F.one(made, world.store)["ready"] == one["to_write"]
    assert F.look(made, world.store)["held_back"] is None


def test_option_trades_that_come_after_the_share_prices_leave_no_session_without_its_trade(world):  # noqa: F811
    """The usual evening: the shares are stored, the options of the day are not yet. A calculation ends with the last day that has any, and says
    nothing of the next one; with none at all, each session is waited for and then named."""
    made = F.start(_strategy(world), "x", after=10)["id"]
    minutes, _ = bars(AFTER)
    add(world.store, AFTER[:4])
    at(world, AFTER[3])
    one = F.look(made, world.store)
    assert one["sessions"] == 0 and one["failed"] is None and one["held_back"]["date"] == AFTER[0].isoformat() and one["ready"] == 0
    add(world.store, AFTER[4:8])
    at(world, AFTER[7])
    one = F.look(made, world.store)
    assert one["missing"] == [d.isoformat() for d in AFTER[:3]] and one["held_back"]["date"] == AFTER[3].isoformat() and one["failed"] is None
    for d in AFTER[3:8]:
        world.store.write_option_bars("SPY", "alpaca", *calls(bars([d])[0]))
    world.store.rebuild_manifest("SPY")
    one = F.look(made, world.store)
    assert one["held_back"] is None and one["last"] == AFTER[7].isoformat()
    assert [x["date"] for x in one["days"]] == [d.isoformat() for d in AFTER[3:8] if _green(minutes, d)]
    assert one["aside"] == "Left out: 1 Apr 2024 to 3 Apr 2024 (no option trades were stored)."


def test_a_day_without_option_trades_is_waited_for_and_then_named(world):  # noqa: F811
    made = F.start(_strategy(world), "x", after=10)["id"]
    minutes, _ = bars(AFTER)
    opens = [d for d in AFTER[:14] if _green(minutes, d)]
    gone = opens[2]
    add(world.store, AFTER[:14])
    for d in AFTER[:14]:
        if d != gone:
            world.store.write_option_bars("SPY", "alpaca", *calls(bars([d])[0]))
    world.store.rebuild_manifest("SPY")
    i = AFTER.index(gone)
    at(world, gone)
    _hide(world, AFTER[i + 1:14])
    one = F.look(made, world.store)
    assert one["last"] == AFTER[i - 1].isoformat() and one["held_back"] == {"date": gone.isoformat(), "why": "no option trades were stored", "soon": False} and one["missing"] == []
    _show(world)
    at(world, AFTER[13])
    one = F.look(made, world.store)
    assert one["missing"] == [gone.isoformat()] and one["held_back"] is None and one["last"] == AFTER[13].isoformat()
    assert one["aside"] == f"Left out: {gone.day} Apr 2024 (no option trades were stored)."
    assert gone.isoformat() not in [x["entered"] for x in one["days"]] and [x["entered"] for x in one["days"]] == [d.isoformat() for d in opens if d != gone]
    was = one["days"]
    world.store.write_option_bars("SPY", "alpaca", *calls(bars([gone])[0]))
    world.store.rebuild_manifest("SPY")
    one = F.look(made, world.store)
    assert one["days"] == was and one["late"] == [gone.isoformat()] and one["aside"].endswith(f"Prices of {gone.day} Apr 2024 have come since, and the record stays as it was written.")


def _green(minutes: pl.DataFrame, d: date) -> bool:
    o, c = (x.astimezone(timezone.utc) for x in cal.session_bounds(d))
    day = minutes.filter((pl.col("ts") >= o) & (pl.col("ts") < c))
    return day["close"][4] > day["open"][0]


def _hide(world, days: list[date]) -> None:  # noqa: F811
    """The sessions `days` have not come yet: the store as it was before them."""
    world.kept = world.store.read_daily
    world.store.read_daily = lambda sym, *a, **kw: (lambda df: df.filter(~pl.col("date").is_in(days)))(world.kept(sym, *a, **kw))


def _show(world) -> None:  # noqa: F811
    world.store.read_daily = world.kept


def test_minutes_that_end_early_inside_the_history_are_named(world):  # noqa: F811
    made = F.start(world.ask(FOLLOW), "x", after=10)["id"]
    part, days = AFTER[2], AFTER[:12]
    at(world, days[-1])
    minutes, daily = bars(days)
    noon = pl.col("ts").dt.convert_time_zone("America/New_York")
    world.store.write_daily("SPY", daily, provider="yahoo")
    world.store.write_bars("SPY", "1m", minutes.filter((noon.dt.date() != part) | (noon.dt.hour() < 12)), provider="alpaca")
    world.store.rebuild_manifest("SPY")
    one = F.look(made, world.store)
    assert one["missing"] == [part.isoformat()] and part.isoformat() not in [x["date"] for x in one["days"]]
    assert one["left_out"] == [{"date": part.isoformat(), "why": "the stored SPY prices end at 12:00 New York time"}]


def test_a_missing_vix_value_is_named_for_the_day_that_reads_it(world):  # noqa: F811
    from strata.plan import starters as ST
    levels = {d: 15.0 + (i % 7) for i, d in enumerate(ALL)}
    vix = lambda days: pl.DataFrame([(d, levels[d], levels[d], levels[d], levels[d], 0.0) for d in days], schema=["date", "open", "high", "low", "close", "volume"], orient="row")  # noqa: E731
    world.store.upsert_symbol(world.store.symbol_meta("VIX"))
    world.store.write_daily("VIX", vix(BEFORE), provider="cboe")
    plan = {**SHARE, "where": [{"type": "compare", "left": {"type": "vix"}, "op": ">", "right": 17}]}
    made = F.start(world.ask(plan), "x", after=10)["id"]
    gone = AFTER[3]
    world.later(AFTER[14])
    world.store.write_daily("VIX", vix([d for d in AFTER[:15] if d != gone]), provider="cboe")
    assert ST.stored(world.store)["symbols"].get("VIX")
    one = F.look(made, world.store)
    assert one["left_out"] == [{"date": AFTER[4].isoformat(), "why": "the VIX of the day before was not stored"}] and one["sessions"] == 15
    asked = [d.isoformat() for d in AFTER[:15] if levels[ALL[ALL.index(d) - 1]] > 17 and d != AFTER[4]]
    assert [x["date"] for x in one["days"]] == asked


def _disagree(monkeypatch, world, bad):  # noqa: F811
    """The two calculations of every stretch that holds a session of `bad` do not agree."""
    from strata.api import plan_api
    real, lines = plan_api._run_from, []

    def run(kit, plan, *a, **kw):
        out = real(kit, plan, *a, **kw)
        a_, b_ = plan["period"]["start"], plan["period"]["end"]
        lines.append((a_, b_))
        if kw.get("who") == "follow" and any(a_ <= d.isoformat() <= b_ for d in bad):
            withheld.add(out["result_id"])
        return out
    withheld, rec = set(), L.record
    monkeypatch.setattr(plan_api, "_run_from", run)
    monkeypatch.setattr(L, "record", lambda rid: {**rec(rid), "status": "withheld"} if rid in withheld else rec(rid))
    return lines


def test_days_whose_two_calculations_disagree_are_named_and_the_record_goes_on(world, monkeypatch):  # noqa: F811
    made = F.start(world.ask(FOLLOW), "x", after=10)["id"]
    lines = _disagree(monkeypatch, world, [AFTER[5]])
    world.later(AFTER[8])
    one = F.look(made, world.store)
    assert one["last"] == AFTER[4].isoformat() and one["held_back"] == {"date": AFTER[5].isoformat(), "why": "its two calculations do not agree", "soon": False}, "it may still be put right"
    world.later(AFTER[13])
    one = F.look(made, world.store)
    assert one["missing"] == [AFTER[5].isoformat()] and one["sessions"] == 14 and one["failed"] is None and one["state"] in ("passed", "failed")
    assert [x["date"] for x in one["days"]] == [d for d, v in by_hand([d for d in AFTER[:14] if d != AFTER[5]]).items() if v]
    assert "the two calculations did not agree" in one["aside"]
    lines.clear()
    world.later(AFTER[15])
    assert F.look(made, world.store)["sessions"] == 16 and lines == [(AFTER[6].isoformat(), AFTER[15].isoformat())], "from the next session on, and only that"


def test_an_exit_is_matched_by_the_moment_of_its_entry_when_the_strike_moved(world):  # noqa: F811
    made = F.start(_strategy(world), "x", after=10)["id"]
    ex, d = FW.get(made), AFTER[0]
    old = f"{d}|the position|{F._stamp(d.isoformat(), 575)}|buyC500.0@{d}"
    FW._reconcile(ex, [d], {d}, [{"session": d.isoformat(), "kind": "fill", "key": old, "body": {"time": f"{d}T09:35:00-04:00", "legs": []}}], {})
    trade = {"strategy": "the position", "signal_ts": F._stamp(d.isoformat(), 575), "entry_date": d.isoformat(), "exit_time": f"{AFTER[1]}T15:30:00-04:00", "exit_reason": "time_exit", "pnl": 5.0, "legs": [{"side": "buy", "right": "C", "strike": 501.0, "expiration": str(d)}]}
    assert F._trade_key(trade) == F._head(old), "the strike is not part of the key, and a record that names it is read all the same"


# ------------------------------------------------------------------------------------------------ 4: what luck alone would do
def _binomial(n: int, least: int, p: float) -> float:
    return sum(math.comb(n, k) * p ** k * (1 - p) ** (n - k) for k in range(least, n + 1))


def test_the_chance_of_luck_does_not_move_with_the_bar_the_owner_chooses(world):  # noqa: F811
    """If there is nothing in it, the days that count come out as the other days do; a higher bar is reached by luck less often, not as often."""
    rid = world.ask(SHARE)
    o = F.offer(rid, 40)
    others = o["past"]["others"]["percent"]
    assert o["chance"]["by_luck"] == pytest.approx(_binomial(40, F._needs(40, o["judge"]["above"]), others / 100))
    high = F.offer(rid, 40, "level", 75)
    assert high["chance"]["by_luck"] == pytest.approx(_binomial(40, 31, others / 100)) and high["chance"]["by_luck"] < o["chance"]["by_luck"] / 5


def test_a_strategy_with_nothing_in_it_makes_no_money(world):  # noqa: F811
    """Trades that make $0 on average after costs make $30 each over ten trades less often than $0, and hardly ever $1,000."""
    rid = _strategy(world)
    luck = [F.offer(rid, 10, None, x)["chance"]["by_luck"] for x in (0, 30, 1000)]
    assert luck[0] > luck[1] > luck[2] == 0


def test_a_question_about_every_day_has_no_other_days(world):  # noqa: F811
    """Half of the days is nothing only where up stands against down; else there is no chance figure, and the share to beat is the owner's."""
    every = {**SHARE, "where": []}
    assert F.offer(world.ask(every))["usual"]["above"] == 50 and F.offer(world.ask(every))["chance"]["by_luck"] == pytest.approx(_binomial(60, 31, 0.5))
    wide = {**every, "measure": {"type": "frequency", "outcome": {"type": "compare", "left": {"type": "change", "from": "low", "to": "high"}, "op": ">", "right": 0.9}}}
    rid = world.ask(wide)
    o = F.offer(rid)
    assert o["can"] and o["judge"]["above"] is None and o["chance"] is None and o["rule"] is None and "every day" in o["ask"]
    with pytest.raises(L.LibraryError, match="Say what share of days it has to beat"):
        F.start(rid, "x")
    named = F.offer(rid, 20, "level", 40)
    assert named["chance"]["by_luck"] is None and named["chance"]["as_before"] is not None and "more than 40% of the first 20 days" in named["rule"]
    assert F.start(rid, "x", 20, "level", 40)["id"]


def test_where_there_is_nothing_to_beat_nothing_is_frozen(world):  # noqa: F811
    sure = {**SHARE, "measure": {"type": "frequency", "outcome": {"type": "compare", "left": {"type": "high"}, "op": ">", "right": {"type": "low"}}}}
    rid = world.ask(sure)
    o = F.offer(rid)
    assert o["can"] is False and "nothing to beat" in o["why"] and "every one of the other days too" in o["why"]
    with pytest.raises(L.LibraryError, match="nothing to beat"):
        F.start(rid, "x", 20, "level", 50)


# ------------------------------------------------------------------------------------------------ 5: what no later day can answer
def test_days_named_one_by_one_and_years_that_are_over_cannot_be_followed(world):  # noqa: F811
    listed = world.ask({**SHARE, "where": [{"type": "dates", "dates": [d.isoformat() for d in BEFORE[:20]]}]})
    assert F.offer(listed)["can"] is False and "one by one" in F.offer(listed)["why"]
    year = {"type": "compare", "left": {"type": "calendar", "field": "year"}, "op": "==", "right": 2023}
    for where, can in (([{**year, "right": 2024}], True), ([{"type": "not", "of": year}], True), ([{**year, "op": "<="}], None), ([{"type": "between", "value": year["left"], "low": 2020, "high": 2023}], None)):
        rec = {**L.record(listed), "result_id": None, "plan": {**SHARE, "where": where}}
        assert (F._over(rec, None) is None) == bool(can), where
    with pytest.raises(L.LibraryError, match="one by one"):
        F.start(listed)


def test_an_answer_that_is_out_of_date_is_run_again_first(world):  # noqa: F811
    rid = world.ask({**SHARE, "period": {"start": BEFORE[5].isoformat()}})
    assert F.offer(rid)["can"]
    held = F.start(rid, "x")["id"]
    world.later(AFTER[2])
    AF.clear()  # what is stored is looked at again after a few seconds
    o = F.offer(rid)
    assert o["can"] is False and o["again"] and "Run it again first" in o["why"] and "3 sessions were stored after its last one" in o["why"] and o["held"] == held
    F.stop(held)
    with pytest.raises(L.LibraryError, match="Run it again first"):
        F.start(rid, "x")
    new = world.ask({**SHARE, "period": {"start": BEFORE[5].isoformat(), "end": AFTER[1].isoformat()}})
    old = world.ask({**SHARE, "period": {"start": BEFORE[5].isoformat(), "end": AFTER[0].isoformat()}})
    assert new != old
    path = L.results_dir() / f"{old}.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "plan": json.loads((L.results_dir() / f"{new}.json").read_text())["plan"], "engine_version": "7.2.4",
                                "created": "2024-01-02T00:00:00+00:00"}))
    L.clear_cache()
    marked = {"level": "affected", "reasons": ["It was calculated by engine 7.2.4; the current engine is 7.3.0", "A long story."]}
    stale_of, L.stale_of = L.stale_of, lambda *a, **kw: marked
    try:
        why = F.offer(old)["why"]
    finally:
        L.stale_of = stale_of
    assert why == "This answer is out of date, and it would be judged against its old figures. The same plan was calculated again since: follow that answer."


def test_days_that_cannot_be_calculated_are_said_and_not_an_error(world, monkeypatch):  # noqa: F811
    """What an idea frozen by an earlier version can hold: a plan that no later day fits."""
    from strata.plan.toolkit import ToolError
    made = F.start(world.ask(FOLLOW), "x")["id"]
    world.later(AFTER[2])
    real = type(world.kit).parse

    def parse(self, plan, *a, **kw):
        if "period" in plan and plan["period"].get("start", "") >= "2024-04-01":
            raise ToolError("invalid_plan", "The plan cannot be calculated as written.", [{"path": "where", "message": "none of these dates falls in the period"}])
        return real(self, plan, *a, **kw)
    monkeypatch.setattr(type(world.kit), "parse", parse)
    one = F.look(made, world.store)
    assert one["failed"] == "none of these dates falls in the period" and one["sessions"] == 0


def test_a_field_that_holds_no_number_is_answered_in_words(world):  # noqa: F811
    from fastapi.testclient import TestClient

    from strata.api.app import app
    rid, c = world.ask(FOLLOW), TestClient(app)
    for ask in ({"after": "2,5"}, {"than": "level", "above": "52,5"}, {"after": "many"}):
        for r in (c.get(f"/api/follow/offer/{rid}", params=ask), c.post("/api/follow", json={"result": rid, **ask})):
            assert r.status_code == 422 and "is a number, written with a point and without a comma" in r.text and "valid" not in r.text, r.text
    assert "a whole number of days, from 10 to 1,000" in c.get(f"/api/follow/offer/{rid}", params={"after": "20.5"}).text
    assert F.listing() == []
    assert c.get(f"/api/follow/offer/{rid}", params={"after": "20", "than": "level", "above": "52.5"}).json()["judge"] == {"of": "days", "after": 20, "than": "level", "above": 52.5}


def test_an_update_of_the_calculation_is_named_with_its_first_day(world, monkeypatch):  # noqa: F811
    made = F.start(world.ask(FOLLOW), "x")["id"]
    world.later(AFTER[2])
    assert F.look(made, world.store)["updated"] is None
    monkeypatch.setattr("strata.config.ENGINE_VERSION", "9.9.9")
    world.later(AFTER[4])
    assert F.look(made, world.store)["updated"] == AFTER[3].isoformat()


# ------------------------------------------------------------------------------------------------ 6: answers of Strata 13
def _of_13(world, plan: dict, engine: str = "7.2.5") -> str:  # noqa: F811
    """An answer as an earlier version kept it: without the marks of the prices it was calculated on."""
    rid = world.ask(plan)
    p = L.results_dir() / f"{rid}.json"
    rec = json.loads(p.read_text())
    del rec["period_data"]
    p.write_text(json.dumps({**rec, "engine_version": engine}))
    AF.clear()
    L.clear_cache()
    return rid


@pytest.mark.parametrize("engine,who", [("7.2.5", "Strata 13"), ("7.1.0", "The version that made it")])
def test_an_answer_that_did_not_keep_its_prices_is_not_called_safe(world, engine, who):  # noqa: F811
    """Nothing stored since: known to be the same. A price corrected since: it cannot be told, so it is said, counted and calculated again."""
    rid = _of_13(world, {**SHARE, "period": {"end": BEFORE[-1].isoformat()}}, engine)
    o = C.older()
    assert [(r["id"], r["level"], r["can_change"]) for r in o["rows"]] == [(rid, "older", False)] and (o["can_change"], o["untold"], o["open"]) == (0, 0, 1)
    add(world.store, BEFORE[40:41], bump={BEFORE[40]: 3.0})
    AF.clear()
    o = C.older()
    assert o["rows"][0]["can_change"] and (o["can_change"], o["untold"], o["report"], o["open"]) == (1, 1, 0, 1)
    assert o["rows"][0]["stale"]["reasons"][-1] == f"{who} did not keep which prices it used, so whether they were corrected since cannot be told."
    again = lambda kit, plan, question, source: kit.call("run_study", {"plan": plan, "question": question})  # noqa: E731
    assert C.start("older", "can_change", {}, lambda: [], lambda: world.kit, again)["started"] == 1
    C._thread.join(60)
    [row] = C.older(until=math.inf)["rows"]
    assert row["state"] == "done" and row["now"]["id"] != rid


def test_an_answer_that_kept_its_prices_is_not_called_undecided(world):  # noqa: F811
    """One made now keeps its prices: a corrected price outside its period changes nothing, and nothing is said."""
    world.ask({**SHARE, "period": {"start": BEFORE[20].isoformat(), "end": BEFORE[40].isoformat()}})
    add(world.store, BEFORE[50:51], bump={BEFORE[50]: 3.0})
    AF.clear()
    assert C.older()["rows"] == []


# ------------------------------------------------------------------------------------------------ 7: came out the same
def test_a_corrected_price_that_moves_a_day_into_another_group_is_not_called_the_same(world):  # noqa: F811
    """The day came out as before, and yet the shares of the two groups are others: /check names it."""
    before = lambda op: [{"type": "compare", "left": "prev_day_change_percent", "op": op, "right": 0}]  # noqa: E731
    rid = world.ask({"kind": "study", "symbol": "SPY", "period": {"end": BEFORE[-2].isoformat()}, "measure": SHARE["measure"],
                     "groups": [{"label": "after an up day", "where": before(">")}, {"label": "after a down day", "where": before("<=")}]})
    rec = L.record(rid)
    ups = {str(d) for d in rec["_raw"]["first"]["groups"][0]["selected"]}
    day = next(d for k, d in enumerate(BEFORE[5:-5], 5) if BEFORE[k + 1].isoformat() in ups and CLOSES[d] - CLOSES[BEFORE[k - 1]] < 0.6)   # a small rise, made a fall
    add(world.store, [day], bump={day: -1.2})
    AF.clear()
    assert C.start("older", "can_change", {}, lambda: [], lambda: world.kit, lambda kit, plan, question, source: kit.call("run_study", {"plan": plan, "question": question}))["started"] == 1
    C._thread.join(60)
    [row] = C.older(until=math.inf)["rows"]
    d = C.difference(row["now"]["id"], rid)
    after = BEFORE[BEFORE.index(day) + 1].isoformat()
    assert row["state"] == "done" and row["differs"] and "groups" in row["apart"] and "another group" in row["words"], row["words"]
    assert ("after an up day", "after a down day") in [(r["was"], r["now"]) for r in d["rows"] if r["date"] == after]


def test_two_withheld_answers_are_not_called_the_same_or_different():
    from tests.test_v12_library import withheld_study
    d = C._unlike(withheld_study("a" * 12), withheld_study("b" * 12))
    assert C._differs(d) is None and d["words"].startswith("Both were withheld")


# ------------------------------------------------------------------------------------------------ 8: what a look at an idea calculated
def test_earlier_looks_at_an_idea_are_not_the_owners_answers(world):  # noqa: F811
    """Every look leaves its days as a result: four looks at two ideas are two answers beside the two that were asked, not six."""
    ideas = [F.start(world.ask(plan), "x")["id"] for plan in (SHARE, FOLLOW)]
    for d in (AFTER[1], AFTER[3], AFTER[6]):
        world.later(d)
        last = [F.look(i, world.store)["result"] for i in ideas]
    looks = [e["_id"] for e in L._all()[0] if (e.get("_origin") or {}).get("by") == "follow"]
    assert len(looks) == 6 and set(last) < set(looks)
    AF.clear()
    o = C.older()
    assert o["saved"] == 4 and not {r["id"] for r in o["rows"]} & (set(looks) - set(last))
    add(world.store, [AFTER[0]], bump={AFTER[0]: 4.0})    # one corrected price reaches every look
    AF.clear()
    o = C.older()
    assert {r["id"] for r in o["rows"]} & set(looks) == set(last) and o["saved"] == 4


# ------------------------------------------------------------------------------------------------ 9: the final years of nearly the same rule
def _narrower(lab, night, name="narrow", later=0):  # noqa: F811
    """The rule whose final years were seen, with one more filter that hardly leaves anything out, and an exit some minutes `later`: asked, chosen, tried
    on the later years, concluded."""
    more = {"feature": "gap_bp", "min": -80}
    clock = lambda m: f"{(570 + m + later) // 60:02d}:{(570 + m + later) % 60:02d}"  # noqa: E731
    inv = ask(lab, "start", question="Does SPY drift up after it opens lower, but not too much lower?", title="gap down, not too far")["investigation"]
    ask(lab, "run_family", investigation=inv, name=name, base={**GAP, "exit": {"at": clock(60)}, "filters": [*GAP["filters"], more]},
        grid={**GAP_GRID, "exit.at": [clock(m) for m in (30, 45, 60, 75, 90)]}, **WORDS)
    spec = {**night["spec"], "exit": {"at": night["spec"]["exit"]["at"] + later}, "filters": [*night["spec"]["filters"], more]}
    v = ask(lab, "validate", investigation=inv, family=name, spec=spec)
    ask(lab, "conclude", investigation=inv)
    return v, f"{inv}-{name}"


def test_one_more_filter_does_not_open_the_final_years_again(page, lab, night):  # noqa: F811
    v, fid = _narrower(lab, night)
    assert v["holdout_spent_at_registration"] is True
    d = page.get(f"/api/lab/findings/{fid}").json()
    said = d["holdout"]["why"]
    assert d["holdout"]["available"] is False and "trades of “gap down” too, or nearly the same ones. The final years of that rule were already looked at" in said, said
    shared, mine = (int(x) for x in said.split(" trades")[0].split(" of its "))
    assert mine > shared >= 0.8 * mine or shared == mine
    assert said in [w["text"] for w in d["said"]["why"]], "the page prints it with the reasons of its class"
    r = page.post(f"/api/lab/findings/{fid}/holdout", json={"confirm": I.CONFIRM})
    assert r.status_code == 409 and "so they count as used for this one as well" in r.text, r.text
    own = OL.beside(lab)
    with pytest.raises(I.LabError):
        I.spend_holdout(own, fid, I.CONFIRM)
    [line] = [x for x in own.registry.mine("candidates.jsonl") if x["event"] == "candidate"]
    assert line["holdout_spent"] is True and line["overlap"]["shared"] == shared and own.registry.verify()["intact"]


def test_one_more_filter_and_an_exit_a_little_later_are_nearly_the_same_trades(lab, night):  # noqa: F811
    v, fid = _narrower(lab, night, later=3)
    assert v["holdout_spent_at_registration"] is True
    [c] = OL.beside(lab).registry.candidates(fid.replace("-narrow", ":narrow"))
    assert c["overlap"]["shared"] >= 0.8 * c["overlap"]["mine"] and c["overlap"]["family"].endswith(":gap-down")


def test_a_rule_with_other_trades_keeps_its_own_final_test(lab, night):  # noqa: F811
    inv = ask(lab, "start", question="Does SPY go on after it breaks the first range?", title="breaks")["investigation"]
    g = ask(lab, "run_family", investigation=inv, name="breaks", base=ORB, grid=ORB_GRID, **WORDS)
    v = ask(lab, "validate", investigation=inv, family="breaks", spec=g["centre"]["spec"])
    assert v["holdout_spent_at_registration"] is False
    reg = OL.beside(lab).registry
    assert "overlap" not in reg.candidates(f"{inv}:breaks")[0]


def test_where_the_older_record_holds_no_trades_it_is_said_that_this_could_not_be_checked(page, lab, night):  # noqa: F811
    for f in (lab.root / "vectors").rglob("*.npy"):
        f.unlink()
    v, fid = _narrower(lab, night)
    d = page.get(f"/api/lab/findings/{fid}").json()
    assert v["holdout_spent_at_registration"] is False
    assert "holds no trades of that rule: whether this one takes nearly the same trades could not be checked" in d["holdout"]["why"]


# ------------------------------------------------------------------------------------------------ 10: a disk without hard links
@pytest.fixture
def no_links(monkeypatch):
    def link(*a, **kw):
        raise OSError(errno.ENOTSUP, os.strerror(errno.ENOTSUP))
    monkeypatch.setattr(os, "link", link)


def test_a_disk_without_hard_links_keeps_answers_and_never_replaces_one(no_links, tmp_path):
    """ExFAT, what external disks are sold with: of eight writers of one name one succeeds, and what is read is whole at every moment."""
    from strata.plan.toolkit import ResultStore
    from strata.practice import keep
    store, wins, seen = ResultStore(tmp_path / "r"), [], []
    go, stop = threading.Barrier(9), threading.Event()
    big = lambda k: {"by": k, "days": list(range(20_000)), "end": k}  # noqa: E731

    def write(k):
        go.wait()
        wins.append((k, store.create("a" * 12, big(k), {"by": k})))

    def read():
        go.wait()
        while not stop.is_set():
            p = tmp_path / "r" / f"{'a' * 12}.json"
            if p.exists():
                seen.append(json.loads(p.read_text()))
    reader = threading.Thread(target=read)
    ts = [threading.Thread(target=write, args=(k,)) for k in range(8)]
    for t in [reader, *ts]:
        t.start()
    for t in ts:
        t.join()
    stop.set()
    reader.join()
    [winner] = [k for k, won in wins if won]
    assert json.loads((tmp_path / "r" / f"{'a' * 12}.json").read_text()) == big(winner) and all(r == big(winner) for r in seen)
    assert json.loads((tmp_path / "r" / f"{'a' * 12}.head.json").read_text()) == {"by": winner}
    assert not store.create("a" * 12, big(9), {"by": 9}) and [p.name for p in (tmp_path / "r").iterdir() if p.name.endswith((".claim", ".tmp"))] == []
    assert keep.once(tmp_path / "one.json", {"a": 1}) and not keep.once(tmp_path / "one.json", {"a": 2}) and json.loads((tmp_path / "one.json").read_text()) == {"a": 1}


def test_a_claim_that_a_program_left_when_it_ended_is_taken_over(no_links, tmp_path, monkeypatch):
    from strata.core import place
    monkeypatch.setattr(place, "LEFT", 0.2)
    (tmp_path / "whole").write_text("x")
    (tmp_path / ".r.json.claim").write_text("")
    assert place.once(tmp_path / "whole", tmp_path / "r.json") and (tmp_path / "r.json").read_text() == "x" and not (tmp_path / ".r.json.claim").exists()


def test_another_error_of_the_disk_is_still_an_error(monkeypatch, tmp_path):
    from strata.core import place
    (tmp_path / "whole").write_text("x")
    monkeypatch.setattr(os, "link", lambda *a, **kw: (_ for _ in ()).throw(OSError(errno.ENOSPC, "full")))
    with pytest.raises(OSError, match="full"):
        place.once(tmp_path / "whole", tmp_path / "r.json")


# ------------------------------------------------------------------------------------------------ 11: a backup while research is written down
def test_a_backup_made_while_research_is_written_holds_everything_its_lines_name(tmp_path, monkeypatch):
    """A writer that adds an evaluation before and after every single file that is copied: the worst that can happen."""
    import numpy as np

    from strata import backup as B
    from strata.lab.registry import Registry
    data = tmp_path / "data"
    reg = Registry(data / "lab-own")
    row = {"status": "ok", "split": "development", "family": "f", "asset": "underlying", "data_fingerprint": "x"}
    add_one = lambda: reg.record([{**row, "spec_hash": f"{reg._tail('registry.jsonl')[0]:016x}"}], np.random.default_rng(1).normal(size=(1, 2, 20)))  # noqa: E731
    add_one()
    copy2 = B.shutil.copy2

    def copying(a, b, **kw):
        if "lab-own" in str(a):
            add_one()
        out = copy2(a, b, **kw)
        if "lab-own" in str(a):
            add_one()
        return out
    monkeypatch.setattr(B.shutil, "copy2", copying)
    out = B.backup(tmp_path / "disk", data_dir=data)
    kept = Registry(Path(out["path"]) / "lab-own").verify()
    assert kept["intact"] and kept["registry.jsonl"]["lines"] > 1 and kept["vectors"]["checked"] == kept["registry.jsonl"]["lines"], kept
    assert B.verify(out["path"])["ok"]


def test_a_backup_lists_the_files_after_the_database_that_names_them(tmp_path, monkeypatch):
    """A result that is stored while the database is copied is in the backup: an idea's record in that copy may name it."""
    import sqlite3

    from strata import backup as B
    data = tmp_path / "data"
    (data / "plan_results").mkdir(parents=True)
    sqlite3.connect(data / "app.db").close()
    connect = B.sqlite3.connect

    def meanwhile(name, *a, **kw):
        (data / "plan_results" / ("b" * 12 + ".json")).write_text("{}")
        return connect(name, *a, **kw)
    monkeypatch.setattr(B.sqlite3, "connect", meanwhile)
    assert (Path(B.backup(tmp_path / "disk", data_dir=data)["path"]) / "plan_results" / ("b" * 12 + ".json")).exists()


# ------------------------------------------------------------------------------------------------ 12: a source that was calculated again
@pytest.mark.parametrize("bump,same", [(0.01, True), (-9.0, False)])
def test_a_source_run_again_with_the_same_days_no_longer_marks_what_was_built_on_it(world, bump, same):  # noqa: F811
    source = world.ask({**SHARE, "period": {"end": BEFORE[-1].isoformat()}})
    m = L.record(source)["_raw"]["first"]["measure"]
    late = next(d for d in reversed(BEFORE[45:-2]) if d.isoformat() in m["hits"])     # a day it happened on, after everything the second question reads
    days = [d for d in m["hits"] if d < BEFORE[40].isoformat()]
    built = world.ask({**SHARE, "period": {"end": BEFORE[41].isoformat()}, "where": [{"type": "dates", "dates": days, "label": f"days it happened of result {source}"}]})
    stale = lambda: AF.stale_at(L.results_dir() / f"{built}.json", world.store)  # noqa: E731
    assert stale() is None
    add(world.store, [late], bump={late: bump})
    AF.clear()
    assert stale()["level"] == "data" and "which is out of date. Run that one again" in stale()["reasons"][0]
    again = world.ask({**SHARE, "period": {"end": BEFORE[-1].isoformat()}})
    assert again != source
    AF.clear()
    if same:
        assert stale() is None, "the days are the ones it was asked on"
    else:
        assert stale()["level"] == "data" and stale()["reasons"] == [f"Its days come from result {source}, which has other days since it was calculated again (result {again}). "
                                                                     "Ask this question on the days of that one: this one, run again, would keep the old days."]


# ------------------------------------------------------------------------------------------------ 13, 16: the page speaks to its reader; a period is covered or not
@pytest.mark.parametrize("written,read", [
    ("QQQ is not stored. The stored instruments are SPY. A question about another instrument cannot be answered here: tell the user.",
     "QQQ is not stored. The stored instruments are SPY. A question about another instrument cannot be answered here."),
    ("No prices reach that far. What is stored: up to 45 days. Tell the user; a nearer expiration is a different trade, to be tested only if the user asks for it.",
     "No prices reach that far. What is stored: up to 45 days."),
    ("The exit is at another moment every day. Either tell the user it cannot be tested as asked, or test each stretch.", "The exit is at another moment every day."),
    ("Monthly expirations are no weekly ones (where there are none, this cannot be tested as asked: tell the user).",
     "Monthly expirations are no weekly ones (where there are none, this cannot be tested as asked)."),
    ("09:00 is inside the session in several US zones: do not guess: ask the user which zone they meant.", "09:00 is inside the session in several US zones."),
    ("No option prices of it are stored. So this cannot be tested as asked: tell the user. describe_data lists which instruments have which.",
     "No option prices of it are stored. So this cannot be tested as asked."),
    ("The stored SPY history ends on 2026-12-04; this period starts after it.", "The stored SPY history ends on 2026-12-04; this period starts after it."),
    ('Do not guess: ask the user which zone they meant and write it as {"clock": "09:00", "zone": "<that zone>"}.', C.OTHERWISE),
    ("use a moment at or before the entry (`entry` is the moment of entry itself)", C.OTHERWISE), ("", C.OTHERWISE)])
def test_what_the_toolkit_tells_the_assistant_is_not_shown_to_the_owner(written, read):
    assert C.owners(written) == read
    assert C._why({"message": "The plan cannot be calculated as written.", "problems": [{"path": "symbol", "message": written}]}) == (read if written else "The plan cannot be calculated as written.")


def test_a_look_that_cannot_be_calculated_says_why_to_the_owner(world, monkeypatch):  # noqa: F811
    from strata.api import plan_api
    f = F.start(world.ask(FOLLOW), "x")["id"]
    world.later(AFTER[2])
    says = "QQQ is not stored. A question about another instrument cannot be answered here: tell the user."
    monkeypatch.setattr(plan_api, "_run_from", lambda *a, **kw: {"error": {"message": "The plan cannot be calculated as written.", "problems": [{"message": says}]}})
    failed = F.look(f, world.store)["failed"]
    assert failed == "QQQ is not stored. A question about another instrument cannot be answered here."


def test_a_history_that_begins_after_the_first_session_of_a_period_does_not_hold_it():
    [up] = [a for a in C.known_answers()["answers"] if a["id"] == "spy-up-days"]     # from Monday 4 Jan 2016
    have = lambda first: {"symbols": {"SPY": {"daily": [first, "2026-12-10", 1]}}}  # noqa: E731
    assert C._lacks(up, have("2016-01-04"), list) is None
    assert "5 Jan 2016 to 10 Dec 2026 are stored" in C._lacks(up, have("2016-01-05"), list), "507 of 977 is no wrong calculation of 509 of 981"
    new_year = {**up, "plan": {**up["plan"], "period": {"start": "2016-01-01", "end": "2026-12-10"}}}
    assert C._lacks(new_year, have("2016-01-04"), list) is None, "a holiday and a weekend hold no session"


def test_two_ideas_from_one_answer_each_keep_their_latest_look(world):  # noqa: F811
    rid = world.ask({**FOLLOW, "period": {"start": BEFORE[0].isoformat(), "end": BEFORE[-1].isoformat()}})
    one = F.start(rid, "one", after=10)["id"]
    world.later(AFTER[2])
    F.look(one, world.store)
    two = F.start(rid, "two", after=12)["id"]      # frozen three days later: its days begin later
    world.later(AFTER[6])
    looks = {F.look(x, world.store)["result"] for x in (one, two)}
    assert len(looks) == 2 and looks <= {e["_id"] for es in C._by_plan().values() for e in es}
