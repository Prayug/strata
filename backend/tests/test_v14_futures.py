"""V14 futures: what a plan can never do is refused before it runs; one choice of prices for the check and the run; a bar is settled only by
finer bars that hold what happened; a signal is not filled hours later; short samples have wide intervals; what an import stores; the same
entries taken long, short and by a coin; what a stored result says when its bars have changed. Every bar here is SYNTHETIC: made in the test,
never a market price. A figure is compared with a value worked out by hand or by separate code in the test."""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from strata.data.store import MarketStore
from strata.futures import changed, importers, quality, sides, studies, tools
from strata.futures import run as R
from strata.futures import types as T
from strata.futures.store import FuturesStore
from tests.test_v11_plan_api import api  # noqa: F401  (the application over a small made-up store)
from tests.test_v13_futures_engine_agree import case, check
from tests.test_v13_futures_engine_cases import NQ, bars, confirmed, info, only_trade, plan

NY = ZoneInfo("America/New_York")


def days(first: str, last: str) -> list[date]:
    a, b = date.fromisoformat(first), date.fromisoformat(last)
    return [d for d in (a + timedelta(days=k) for k in range((b - a).days + 1)) if d.weekday() < 5]


def flat_bars(dates, minutes=5, price=21000.0, stop_at: dict | None = None) -> pl.DataFrame:
    """A quiet market: each bar one point up and one down, from 18:00 the evening before to 17:00 New York time (or to `stop_at[date]`)."""
    rows = []
    for d in dates:
        t = datetime.combine(d - timedelta(days=1), time(18), NY).astimezone(timezone.utc)
        end = datetime.combine(d, (stop_at or {}).get(d, time(17)), NY).astimezone(timezone.utc)
        while t < end:
            rows.append({"ts": t, "open": price, "high": price + 1, "low": price - 1, "close": price, "volume": 10.0})
            t += timedelta(minutes=minutes)
    return pl.DataFrame(rows, schema_overrides={"ts": pl.Datetime("us", "UTC")})


def put(fs: FuturesStore, provider: str, contract: str, dates, minutes=5, **kw) -> None:
    fs.write_bars(provider, contract, f"{minutes}m", flat_bars(dates, minutes, **kw), series_kind="contract", adjustment="none", source_stamp="start")


DAYS = days("2026-11-02", "2026-11-13")


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    m = MarketStore(tmp_path_factory.mktemp("futures_v14"))
    put(FuturesStore(m), "import", "NQZ2026", DAYS)
    return m


def backtest(**kw):
    base = {"kind": "futures_backtest", "symbol": "NQ", "bar_minutes": 5, "entry": {"type": "at_time", "at": "09:30"}, "direction": "long",
            "exits": {"stop": 20, "targets": [{"distance": 40}], "flat_at": "16:00"}, "size": {"contracts": 1}}
    return {**base, **kw}


def study(measure, **kw):
    return {"kind": "futures_study", "symbol": "NQ", "bar_minutes": 5, "measure": measure, **kw}


def refused(p, store) -> dict:
    out = tools.check_plan(p, store)
    assert out["valid"] is False, out.get("reading")
    return {x["path"]: x["message"] for x in out["problems"]}


def accepted(p, store) -> dict:
    out = tools.check_plan(p, store)
    assert out["valid"] is True, out["problems"]
    return out


def ran(p, store) -> dict:
    out = tools.run(p, store, None)
    assert "error" not in out, out
    return out["record"]


# ----------------------------------------------------------------------------- one choice of prices for the check and the run
def same_words(p, store) -> tuple[dict, dict]:
    """The check and the run name the same series, contracts and trade dates, in the same sentence."""
    c, r = accepted(p, store), ran(p, store)
    assert c["reading"] == r["reading"]
    assert (c["series"]["provider"], c["series"]["id"]) == (r["series"]["provider"], r["series"]["id"])
    return c, r


def test_contracts_of_two_sources_are_not_joined_and_the_reading_names_the_one_left_out(tmp_path):
    m = MarketStore(tmp_path / "m")
    put(FuturesStore(m), "import", "NQU2026", days("2026-09-01", "2026-09-30"))
    put(FuturesStore(m), "cnbc", "NQZ2026", days("2026-09-14", "2026-10-30"))
    c, r = same_words(backtest(), m)
    assert r["series"]["id"] == "NQZ2026" and r["period"] == {"first": "2026-09-14", "last": "2026-10-30"}  # 35 trade dates against 22
    # the nine trade dates of 1 to 11 September are only in the other file
    assert "NQU2026 from your import is stored too (9 more trade dates, 2026-09-01 to 2026-09-11) and is not read" in c["reading"]
    assert "contracts from different sources are not joined" in c["reading"] and c["series"]["left_out"]
    # asked for the dates only one of them holds, that one is read, and the check no longer promises what the run then refuses
    c, r = same_words(backtest(period={"start": "2026-10-01", "end": "2026-10-30"}), m)
    assert r["series"]["id"] == "NQZ2026" and r["period"] == {"first": "2026-10-01", "last": "2026-10-30"} and "is not read" not in c["reading"]
    c, r = same_words(backtest(period={"start": "2026-09-01", "end": "2026-09-09"}), m)
    assert (r["series"]["provider"], r["series"]["id"]) == ("import", "NQU2026")


def test_a_missing_contract_ends_the_series_and_the_check_says_the_same_dates_as_the_run(tmp_path):
    m = MarketStore(tmp_path / "m")
    put(FuturesStore(m), "import", "NQM2026", days("2026-06-01", "2026-06-12"))
    put(FuturesStore(m), "import", "NQZ2026", days("2026-10-01", "2026-10-30"))
    c, r = same_words(backtest(), m)
    assert r["series"]["id"] == "NQZ2026" and r["period"] == {"first": "2026-10-01", "last": "2026-10-30"}
    assert "NQM2026 from your import is stored too (10 more trade dates, 2026-06-01 to 2026-06-12) and is not read" in c["reading"]
    assert "NQU2026, between the contracts stored, is missing" in c["reading"]
    # a plan that asks for the joined series itself is told why there is none
    why = refused(backtest(series={"roll": {"type": "calendar"}}), m)
    assert list(why) == ["series"] and "two or more of NQ that follow each other" in why["series"] and why["series"].count("stored:") == 1
    assert why["series"].endswith("Import the contract before or after the one stored, or leave out `series`: one contract is then read alone")


def test_two_contracts_of_one_source_are_joined_and_named(tmp_path):
    m = MarketStore(tmp_path / "m")
    put(FuturesStore(m), "import", "NQU2026", days("2026-09-01", "2026-09-18"))
    put(FuturesStore(m), "import", "NQZ2026", days("2026-09-01", "2026-09-30"))
    put(FuturesStore(m), "import", "NQZ2026", days("2026-09-01", "2026-09-30"), minutes=1)  # a second bar size of one contract changes nothing
    c, r = same_words(backtest(), m)
    assert r["series"]["id"] == "NQ.b" and "joined from NQU2026 and NQZ2026" in c["reading"] and "is not read" not in c["reading"]
    by = {t["entry_trade_date"]: t["contract"] for t in r["_trades"]}
    assert by["2026-09-09"] == "NQU2026" and by["2026-09-10"] == "NQZ2026"  # the third Friday is 18 September; eight days before it is the 10th
    # inside one contract's dates only that contract is named
    c, _ = same_words(backtest(period={"start": "2026-09-14"}), m)
    assert "joined from NQZ2026" in c["reading"] and "NQU2026" not in c["reading"]


def test_contracts_stored_at_two_bar_sizes_are_joined_and_the_choice_names_the_size_both_can_give(tmp_path):
    m = MarketStore(tmp_path / "m")
    fs = FuturesStore(m)
    put(fs, "import", "NQU2026", days("2026-09-01", "2026-09-18"), minutes=1)
    put(fs, "import", "NQZ2026", days("2026-09-01", "2026-09-30"))
    _, r = same_words(backtest(), m)
    assert {t["contract"] for t in r["_trades"]} == {"NQU2026", "NQZ2026"}
    got = fs.choose("NQ", None, 5)  # the size it names is the one at which the whole series can be read (the practice pages ask at it)
    assert (got["id"], got["res"], got["contracts"]) == ("NQ.b", "5m", ["NQU2026", "NQZ2026"])


def test_a_micro_reads_its_mini_when_its_own_bars_do_not_reach_the_dates_asked(tmp_path):
    m = MarketStore(tmp_path / "m")
    put(FuturesStore(m), "import", "MNQZ2026", days("2026-11-02", "2026-11-06"))
    put(FuturesStore(m), "import", "NQZ2026", days("2026-10-01", "2026-11-06"))
    p = backtest(symbol="MNQ", period={"start": "2026-10-05", "end": "2026-10-09"})
    c, r = same_words(p, m)
    assert r["series"]["id"] == "NQZ2026" and r["series"]["priced_from"] == "NQ" and "priced from NQ bars" in c["reading"]
    assert same_words(backtest(symbol="MNQ", period={"start": "2026-11-02"}), m)[1]["series"]["id"] == "MNQZ2026"


# ----------------------------------------------------------------------------- refused before running, with what to write instead
def at(clock, zone=None):
    return {"type": "at_time", "at": {"clock": clock, "zone": zone} if zone else clock}


@pytest.mark.parametrize("clock, zone", [("17:30", None), ("17:00", None), ("14:30", "America/Los_Angeles"), ("16:30", "America/Chicago")])
def test_an_entry_in_the_daily_halt_is_refused_in_any_zone(store, clock, zone):
    said = refused(backtest(entry=at(clock, zone)), store)["entry.at"]
    assert "daily halt" in said and "Write a time before 17:00 New York time" in said
    assert "daily halt" in refused(study({"type": "excursion", "entries": at(clock, zone)}), store)["measure.entries.at"]


def test_a_time_that_falls_in_the_halt_only_while_two_cities_differ_is_judged_on_the_dates_of_the_plan(tmp_path):
    """London is five hours ahead of New York, and four from 26 to 30 October 2026: 21:30 in London is 16:30 in New York, but 17:30 that week."""
    m = MarketStore(tmp_path / "m")
    put(FuturesStore(m), "import", "NQZ2026", days("2026-10-12", "2026-11-13"))
    late = {"exits": {"stop": 20}, "entry": at("21:30", "Europe/London")}
    week = refused(backtest(**late, period={"start": "2026-10-26", "end": "2026-10-30"}), m)["entry.at"]
    assert "21:30 London time (17:30 in New York)" in week and "daily halt" in week
    # over five weeks it fails on those five dates only: allowed, said in the check, in the reading and on the result, and the dates are left out by name
    whole = backtest(**late, period={"start": "2026-10-12", "end": "2026-11-13"})
    c, r = same_words(whole, m)
    assert len(c["cautions"]) == 1 and "On 5 of the 25 trade dates (2026-10-26 to 2026-10-30)" in c["cautions"][0] and c["cautions"][0] in c["reading"]
    assert r["cautions"] == c["cautions"]
    # 22:00 in London is 17:00 in New York on the other twenty dates: refused, though five dates could be traded
    most = refused(backtest(exits={"stop": 20}, entry=at("22:00", "Europe/London")), m)["entry.at"]
    assert "(17:00 in New York)" in most and "20 of the 25 trade dates" in most
    # a window of the London morning is right in both weeks
    accepted(study({"type": "sessions", "windows": ["london"]}), m)


def test_an_entry_at_or_after_its_flat_time_is_refused_unless_it_is_held_overnight(store):
    for clock in ("16:00", "16:55"):
        assert "overnight" in refused(backtest(entry=at(clock)), store)["exits.flat_at"]
        held = accepted(backtest(entry=at(clock), exits={"stop": 20, "flat_at": "16:00", "overnight": True}), store)
        assert "; else closed at 16:00 New York time, held overnight until then; " in held["reading"]
    assert "; else held overnight until an exit comes; " in accepted(backtest(exits={"stop": 20, "overnight": True}), store)["reading"]
    for clock in ("15:55", "18:30", "09:30"):  # 18:30 is the evening before: 21 and a half hours before 16:00
        accepted(backtest(entry=at(clock)), store)


def test_a_flat_time_in_the_halt_or_in_the_evening_before_is_refused_and_five_o_clock_is_not(store):
    flat = lambda t, **kw: backtest(exits={"stop": 20, "flat_at": t, **kw})  # noqa: E731
    assert "Write 17:00" in refused(flat("17:30"), store)["exits.flat_at"]
    assert "Write 17:00" in refused(flat("18:00"), store)["exits.flat_at"]               # the moment the next trade date begins
    assert "18:00 the evening before" in refused(flat("20:00"), store)["exits.flat_at"]  # 20:00 comes before 09:30 of its trade date
    accepted(flat("17:00"), store)
    accepted(flat("20:00", overnight=True), store)


def test_entries_of_a_window_after_the_flat_time_are_said_not_hidden(store):
    p = backtest(entry={"type": "every", "minutes": 30, "window": "rth"}, exits={"stop": 20, "flat_at": "12:00"})
    c, r = same_words(p, store)
    assert "Entries from 12:00 New York time on are not made: the flat time is 12:00 New York time." in c["reading"]
    # 09:30 to 11:30 every 30 minutes: 5 entries a date can be made, the 8 from 12:00 to 15:30 cannot, on 10 dates
    assert r["entries"] == {"due": 130, "traded": 10, "skipped": {"after_flat": 80, "max_open_trades": 40}}
    assert {t["exit_reason"] for t in r["_trades"]} == {"flat_at"}
    late = backtest(entry={"type": "every", "minutes": 30, "window": {"start": "12:00", "end": "16:00"}}, exits={"flat_at": "12:00"})
    assert "leaves no bar before 12:00 New York time" in refused(late, store)["exits.flat_at"]


def test_windows_that_can_hold_nothing_are_refused(store):
    back, in_halt, into_halt = {"start": "12:00", "end": "10:00"}, {"start": "17:00", "end": "17:45"}, {"start": "15:00", "end": "17:30"}
    every = lambda w: backtest(entry={"type": "every", "minutes": 30, "window": w}, exits={"stop": 20})  # noqa: E731
    assert "before it starts" in refused(every(back), store)["entry.window"]
    assert "daily halt" in refused(every(in_halt), store)["entry.window"]
    assert "Write 17:00 New York time as its end" in refused(every(into_halt), store)["entry.window"]
    assert "before it starts" in refused(study({"type": "sessions", "windows": [back]}), store)["measure.windows[0]"]
    on_break = lambda of, watch: backtest(entry={"type": "on_break", "of": of, "watch": watch}, direction="follow")  # noqa: E731
    assert "has ended" in refused(on_break({"start": "09:30", "end": "10:30"}, {"start": "09:30", "end": "10:00"}), store)["entry.watch"]
    accepted(on_break("asia", "london"), store)
    move = lambda w: backtest(entry={"type": "on_move", "move": 10, "within_minutes": 30, "window": w}, direction="follow")  # noqa: E731
    assert "at least 35 minutes" in refused(move({"start": "09:30", "end": "10:00"}), store)["entry.window"]
    accepted(move({"start": "09:30", "end": "10:05"}), store)
    assert "has ended" in refused(study({"type": "level_break", "of": "rth", "watch": {"start": "09:30", "end": "12:00"}, "continuation": 20}), store)["measure.watch"]
    accepted(study({"type": "level_break", "of": "asia", "watch": "rth", "continuation": 20}), store)
    both = {"type": "session_conditional", "given": "rth", "move": {"op": ">=", "points": 1}, "then": "ny_afternoon"}
    assert "before the first has ended" in refused(study(both), store)["measure.then"]
    assert "leaves no bar before" in refused(study({"type": "opening_range", "minutes": 30, "until": "10:00"}), store)["measure.until"]
    ends = {"type": "first_passage", "entries": at("16:30"), "target": 40, "stop": 20, "horizon": {"until": "16:00"}}
    assert "leaves no bar before 16:00" in refused(study(ends), store)["measure.horizon.until"]
    assert "daily halt" in refused(study({**ends, "horizon": {"until": "17:30"}}), store)["measure.horizon.until"]


def test_a_period_without_a_trade_date_is_refused_with_the_nearest_ones(store):
    said = refused(backtest(period={"start": "2026-11-07", "end": "2026-11-08"}), store)["period"]
    assert "a weekend" in said and "2026-11-06 and 2026-11-09" in said
    assert "Monday" in refused(backtest(period={"start": "2026-11-03", "end": "2026-11-06"}, weekdays=["mon"]), store)["weekdays"]
    assert "2026-11-02 to 2026-11-13" in refused(study({"type": "sessions", "windows": ["rth"]}, period={"start": "2027-01-04"}), store)["period"]


# ----------------------------------------------------------------------------- sizes, distances and holding times
def test_targets_and_limits_a_fixed_size_cannot_reach_are_refused(store):
    split = lambda *f: {"stop": 20, "flat_at": "16:00", "targets": [{"distance": 10 * (i + 1), "fraction": x} for i, x in enumerate(f)]}  # noqa: E731
    said = refused(backtest(exits=split(.5, .5)), store)["exits.targets[0].fraction"]
    assert "50% of 1 contract is less than one whole contract" in said and "a size of 2 contracts or more" in said
    assert "close 100% of the trade" in refused(backtest(exits=split(.5)), store)["exits.targets[0].fraction"]  # one half target of one contract closed it all
    assert "50% of the contracts, 1 of 2" in accepted(backtest(exits=split(.5, .5), size={"contracts": 2}), store)["reading"]
    # 50% of 3 contracts is one and a half: the engine closes 2, then 1, and the reading says so
    said = accepted(backtest(exits=split(.5, .5), size={"contracts": 3}), store)["reading"]
    assert "50% of the contracts, 2 of 3" in said and "50% of the contracts, 1 of 3" in said
    accepted(backtest(exits=split(.33, .33, .34), size={"contracts": 3}), store)
    # 40% of 4 is 1.6, so 2, then 2: nothing is left for the third
    assert "never reached" in refused(backtest(exits=split(.4, .4, .2), size={"contracts": 4}), store)["exits.targets[2].fraction"]
    # scaling in brings the second contract the two halves need
    accepted(backtest(exits=split(.5, .5), adds=[{"after": 5, "contracts": 1}]), store)
    assert "never be opened" in refused(backtest(size={"contracts": 5}, account={"max_contracts": 2}), store)["size.contracts"]


def test_a_risk_smaller_than_one_contract_is_refused_with_what_one_contract_loses(store):
    # a 20-point stop on NQ: 20 x $20 + one tick ($5) + two commissions of $2.25 = $409.50
    said = refused(backtest(size={"risk_dollars": 409.49}), store)["size.risk_dollars"]
    assert "$409.50" in said and "MNQ" in said
    assert ran(backtest(size={"risk_dollars": 409.5}), store)["figures"]["trades"] == 10
    assert "$409.50" in refused(backtest(size={"risk_percent": 0.5}), store)["size.risk_percent"]  # 0.5% of $50,000 is $250
    assert "buys 24 contracts" in refused(backtest(size={"risk_dollars": 10_000}, account={"max_contracts": 20}), store)["account.max_contracts"]


def test_distances_and_times_smaller_than_the_data_are_refused_and_nothing_raises(store):
    say = lambda **e: refused(backtest(exits={"stop": 20, **e}), store)  # noqa: E731
    assert "one tick (0.25 points for NQ)" in say(stop=0.1)["exits.stop"]
    assert "one tick" in say(trail={"distance": 10, "after": 0.1})["exits.trail.after"]
    assert "one tick" in say(break_even={"after": 0.2})["exits.break_even.after"]
    assert "one tick" in refused(backtest(adds=[{"after": 0.1}]), store)["adds[0].after"]
    assert "one tick" in refused(study({"type": "time_to_move", "entries": at("09:30"), "moves": [20, 0.1]}), store)["measure.moves[1]"]
    assert "shorter than one 5-minute bar" in say(max_minutes=3)["exits.max_minutes"]
    assert "Write 5 or 10" in say(max_minutes=7)["exits.max_minutes"]
    assert "whole number" in refused(study({"type": "excursion", "entries": at("09:30"), "horizon": {"minutes": 12}}), store)["measure.horizon.minutes"]
    for wrong in (1e308, float("inf"), float("nan")):  # was an OverflowError
        assert tools.check_plan(backtest(exits={"stop": wrong}), store)["valid"] is False
        assert tools.check_plan(study({"type": "time_to_move", "entries": at("09:30"), "moves": [wrong]}), store)["valid"] is False
    # 10.1 points is no price NQ can trade at: it is rounded, and the reading says to what
    assert "stop 10.1 points (traded as 10, the nearest tick)" in accepted(backtest(exits={"stop": 10.1}), store)["reading"]


@pytest.mark.parametrize("measure, path", [
    ({"type": "first_passage", "entries": {"type": "every", "minutes": 1, "window": "ny_morning"}, "target": 40, "stop": 20}, "measure.entries.minutes"),
    ({"type": "opening_range", "minutes": 7}, "measure.minutes"), ({"type": "time_profile", "bucket_minutes": 7}, "measure.bucket_minutes")])
def test_a_study_off_the_bar_grid_is_refused_like_a_backtest(store, measure, path):
    assert refused(study(measure), store)[path].count("whole number of 5-minute bars") == 1


@pytest.mark.parametrize("change", [{"exits": {"stop": 0}}, {"exits": {"stop": -5}}, {"exits": {"stop": 20, "targets": [{"distance": 0}]}}, {"exits": {"stop": 20, "targets": [{"distance": -1}]}},
                                    {"size": {"contracts": 0}}, {"size": {"contracts": 0.5}}, {"size": {"contracts": 1.5}}, {"size": {"contracts": -1}}])
def test_a_stop_target_or_size_of_nothing_is_refused(store, change):
    assert refused(backtest(**change), store)
    assert "error" in tools.run(backtest(**change), store, None)


def test_a_stored_plan_is_checked_by_the_same_rules_as_a_new_one(store):
    """The plan a result keeps goes back through the same check when it is changed: nothing gets past it because it was stored once."""
    kept = ran(backtest(), store)["plan"]
    accepted(kept, store)
    kept["entry"]["at"]["clock"] = "17:30"
    assert "daily halt" in refused(kept, store)["entry.at"]
    assert any("daily halt" in x["message"] for x in tools.run(kept, store, None)["error"]["problems"])


# ----------------------------------------------------------------------------- the engine and its reference
# Bars of 3 March 2026 (a Tuesday, New York five hours behind UTC), 5 minutes each unless said. NQ: $20 a point, a tick $5, $2.25 a side.
def test_a_window_entry_at_or_after_the_flat_time_is_skipped_by_name():
    f = bars([(100, 101, 99, 100)] * 6)  # 09:30 to 10:00
    p = plan(entry={"type": "every", "minutes": 5, "window": {"start": "09:30", "end": "10:00"}}, exits={"flat_at": "09:45"})
    out = confirmed(f, p)["conservative"]
    assert out["skipped_counts"] == {"after_flat": 3, "max_open_trades": 2} and [t["exit_reason"] for t in out["trades"]] == ["flat_at"]
    # a break seen at 09:55 enters at 09:55: with a flat time of 09:55 that is too late, by the same name
    f = bars([(100, 101, 99, 100)] * 4 + [(100, 105, 100, 104), (104, 105, 103, 104)])
    p = plan(entry={"type": "on_break", "of": {"start": "09:30", "end": "09:50"}, "watch": {"start": "09:50", "end": "10:00"}}, direction="follow", exits={"flat_at": "09:55"})
    assert confirmed(f, p)["conservative"]["skipped_counts"] == {"after_flat": 1}


def test_a_moment_in_the_halt_and_a_window_that_runs_backwards_are_named_as_what_they_are():
    f = bars([(100, 101, 99, 100)] * 6)
    assert confirmed(f, plan(entry={"type": "at_time", "at": "17:30"}))["conservative"]["skipped_counts"] == {"market_closed": 1}
    assert confirmed(f, plan(entry={"type": "at_time", "at": "11:00"}))["conservative"]["skipped_counts"] == {"no_bar": 1}  # the market is open: bars are missing
    # 13:30 in London is 08:30 in New York on this date, before the window starts at 09:00 (14:00 UTC)
    back = {"start": "09:00", "end": {"clock": "13:30", "zone": "Europe/London"}}
    for entry in ({"type": "every", "minutes": 5, "window": back}, {"type": "on_move", "move": 2, "within_minutes": 5, "window": back},
                  {"type": "on_break", "of": back, "watch": "rth"}, {"type": "on_break", "of": {"start": "08:00", "end": "08:20"}, "watch": back}):
        out = confirmed(f, plan(entry=entry))["conservative"]
        assert [(s["time"], s["reason"]) for s in out["skipped"]] == [("2026-03-03T14:00:00Z", "incomplete_window")]


def test_finer_bars_with_a_missing_minute_do_not_settle_the_order():
    # long at 100.25, stop 90.25 and target 120.25: the 5-minute bar from 09:35 reaches both
    f = bars([(100, 101, 99, 100), (100, 121, 89, 100), (100, 101, 99, 100)])
    first = bars([(100, 101, 99.5, 100)] * 5, minutes=1)
    p = plan(exits={"stop": 10, "targets": [{"distance": 20}]})
    fine = lambda part: (pl.concat([first, part]), info(1))  # noqa: E731
    quiet = bars([(100, 100.5, 99.5, 100)] * 2, start="09:35", minutes=1)          # two quiet minutes: neither level is in them
    late = bars([(100, 121, 99, 120), (120, 121, 119, 120), (120, 120, 100, 100)], start="09:37", minutes=1)  # 09:35 and 09:36 are missing
    none = bars([(100, 101, 99, 100)] * 5, start="09:35", minutes=1)               # all five are there and reach neither: they are not this bar's
    for part in (quiet, late, none):
        out = confirmed(f, p, finer=fine(part))
        assert (only_trade(out)["exit_reason"], only_trade(out, "optimistic")["exit_reason"]) == ("stop", "target")
        # stop: 90.25 less a tick of slippage is 90.00, so -10.25 points x $20 - $4.50; target: +20 points x $20 - $4.50
        assert only_trade(out)["pnl"] == pytest.approx(-209.5) and only_trade(out, "optimistic")["pnl"] == pytest.approx(395.5)
        assert only_trade(out)["ambiguous"] and out["conservative"]["ambiguous"] == {"bars": 1, "trades": 1, "resolved_with_finer_bars": 0, "finer_differ": 1}
    # with every minute stored up to the one that reaches the target, and the bar's high and low among those stored, the order is known: 09:38 and 09:39 do not matter
    whole = bars([(100, 101, 99, 100), (100, 121, 99, 120), (120, 120, 89, 100)], start="09:35", minutes=1)
    out = confirmed(f, p, finer=fine(whole))
    assert only_trade(out)["exit_reason"] == "target" and not only_trade(out)["ambiguous"] and out["conservative"]["ambiguous"]["resolved_with_finer_bars"] == 1


def test_a_signal_whose_next_bar_is_hours_away_is_skipped_like_a_timed_entry():
    day = bars([(100, 101, 99, 100)] * 6 + [(100, 105, 100, 104)])                 # 09:30 to 10:05; the last bar breaks the range
    later = bars([(140, 141, 139, 140)] * 3, start="12:30")
    p = plan(entry={"type": "on_break", "of": {"start": "09:30", "end": "10:00"}, "watch": {"start": "10:00", "end": "16:00"}}, direction="follow")
    out = confirmed(pl.concat([day, later]), p)["conservative"]
    assert out["trades"] == [] and [(s["time"], s["reason"]) for s in out["skipped"]] == [("2026-03-03T15:05:00Z", "no_bar")]
    # the bar that follows at once is taken, at its open and a tick worse
    out = confirmed(pl.concat([day, bars([(104, 106, 103, 105)] * 2, start="10:05")]), p)
    assert only_trade(out)["entry_price"] == 104.25


def test_contracts_are_not_added_hours_after_the_move_that_asked_for_them():
    day = bars([(100, 101, 99, 100), (100, 106, 100, 105)])                        # 5.75 points in favour of a long from 100.25 at 09:40
    p = plan(adds=[{"after": 5, "contracts": 1}])
    later = confirmed(pl.concat([day, bars([(140, 141, 139, 140)] * 2, start="12:30")]), p)["conservative"]
    assert later["trades"][0]["contracts"] == 1 and any("were not added 1 time" in n for n in later["notes"])
    soon = confirmed(pl.concat([day, bars([(105, 106, 104, 105)] * 2, start="09:40")]), p)["conservative"]
    assert soon["trades"][0]["contracts"] == 2 and not any("were not added" in n for n in soon["notes"])


def test_a_flat_or_holding_time_the_days_bars_do_not_reach_is_named_so():
    short = bars([(100, 101, 99, 100)] * 4, day2=[(100, 101, 99, 100)] * 4)        # 09:30 to 09:50, and again the next date
    said = lambda f, **e: [(t["exit_reason"], t["exit_time"][11:16]) for t in confirmed(f, plan(exits=e))["conservative"]["trades"]]  # noqa: E731
    assert said(short, flat_at="16:00") == [("data_end_early", "14:50"), ("end_of_data", "14:50")]
    assert said(short, max_minutes=300) == [("data_end_early", "14:50"), ("end_of_data", "14:50")]
    assert said(short, max_minutes=20) == [("max_minutes", "14:50")] * 2           # it ends just when the bars do
    assert said(short) == [("session_end", "14:50"), ("end_of_data", "14:50")]     # nothing was planned but the last bar, and it is that
    hole = pl.concat([bars([(100, 101, 99, 100)] * 4), bars([(100, 101, 99, 100)] * 4, start="12:30")])
    assert said(hole, flat_at="12:00") == [("data_end_early", "14:50")]            # closed at 09:50, over two hours before noon
    # minutes without a trade are ordinary in a quiet market: 1-minute bars that stop four minutes before noon end the trade as planned, six do not
    for last, why in (("11:55", "flat_at"), ("11:53", "data_end_early")):
        quiet = pl.concat([bars([(100, 101, 99, 100)] * 2, minutes=1), bars([(100, 101, 99, 100)], start=last, minutes=1), bars([(100, 101, 99, 100)], start="12:30", minutes=1)])
        assert [t["exit_reason"] for t in confirmed(quiet, plan(bar_minutes=1, exits={"flat_at": "12:00"}), minutes=1)["conservative"]["trades"]] == [why]
    # held over a weekend: two hours from Friday 16:55 run out while the market is closed, which is no early end
    week = pl.concat([bars([(100, 101, 99, 100)], d=date(2026, 3, 6), start="16:55"), bars([(100, 101, 99, 100)] * 3, d=date(2026, 3, 9))])
    p = plan(entry={"type": "at_time", "at": "16:55"}, exits={"max_minutes": 120, "overnight": True}, weekdays=["fri"])
    t = only_trade(confirmed(week, p))
    assert (t["exit_reason"], t["exit_time"]) == ("max_minutes", "2026-03-06T22:00:00Z")


@st.composite
def holed(draw):
    """The random case of V13 with what it never drew: long holes in the bars, minutes missing from the finer bars, flat times at any hour, and
    holding times that run over the night."""
    frame, i, spec, p, finer = draw(case(carry=draw(st.booleans())))
    n = frame.height
    a = draw(st.integers(0, n - 1))
    frame = pl.concat([frame[:a], frame[a + draw(st.integers(0, 12)):]])
    if frame.height == 0:
        frame = pl.DataFrame(draw(case())[0])
    if finer is not None:
        f = finer[0]
        gone = set(draw(st.lists(st.integers(0, f.height - 1), max_size=f.height // 4)))
        finer = (f.with_row_index("_i").filter(~pl.col("_i").is_in(list(gone))).drop("_i"), finer[1])
    ex = p.exits.model_dump(exclude_none=True)
    if draw(st.booleans()):
        ex["flat_at"] = draw(st.sampled_from(["09:30", "10:00", "17:00", "17:30", "18:00", "20:00", "22:30"]))
    if draw(st.booleans()):
        ex["max_minutes"] = draw(st.sampled_from([5, 30, 400, 1500, 4000]))
    return frame, i, spec, p.model_copy(update={"exits": T.Exits.model_validate(ex)}), finer


@settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large])
@given(holed())
def test_the_engine_and_its_reference_agree_where_bars_are_missing(c):
    check(*c)


# ----------------------------------------------------------------------------- studies: dates that end early, moments nothing trades
QUIET = (100, 101, 99, 100)


def measured(f, m, minutes=5, finer=None, **kw) -> dict:
    """A study of hand-made bars, given only when both calculations agree row for row."""
    p = T.FuturesStudy.model_validate({"symbol": "NQ", "bar_minutes": minutes, "measure": m, **kw})
    out = studies.run(f, info(minutes), NQ, p, finer=(finer, info(1)) if finer is not None else None)
    assert out["check"]["agree"], out["check"]["differences"]
    return out["result"]


def test_a_trade_date_whose_bars_end_early_is_left_out_by_name():
    # Tuesday 3 and Wednesday 4 March run to 17:00; on Thursday 5 March the bars stop at 13:00; Friday runs to 17:00 again
    f = pl.concat([bars([QUIET] * n, d=date(2026, 3, k)) for k, n in ((3, 90), (4, 90), (5, 42), (6, 90))])
    fp = {"type": "first_passage", "entries": {"type": "at_time", "at": "09:30"}, "target": 10, "stop": 5}
    for horizon in ({"until": "16:00"}, {"minutes": 300}, {}):  # and to the end of the session, which on that date came four hours before the usual
        r = measured(f, {**fp, "horizon": horizon})
        assert (r["figures"]["all"]["entries"], r["figures"]["all"]["neither"]) == (3, 3)
        assert r["left_out"] == {"path_incomplete": 1} and r["left_out_examples"] == {"path_incomplete": ["2026-03-05"]}
    assert measured(f, {**fp, "horizon": {"until": "13:00"}})["left_out"] == {}  # the bars of the short date last until then
    # a path that had reached a level before the bars stopped is known, whatever came after: it counts, as it did in V13 (the owner's NQ study keeps
    # its 66 entries over Thanksgiving and the Friday after it)
    g = pl.concat([f.filter(pl.col("trade_date") != date(2026, 3, 5)), bars([(100, 111, 99, 110)] + [(110, 111, 109, 110)] * 41, d=date(2026, 3, 5))])
    for horizon in ({"until": "16:00"}, {"minutes": 300}, {}):
        r = measured(g, {**fp, "horizon": horizon})
        assert (r["left_out"], r["figures"]["all"]["entries"], r["figures"]["all"]["target_first"], r["figures"]["all"]["neither"]) == ({}, 4, 1, 3)
    # each side for itself: bought, the target 10 up is reached; sold, 10 down and 15 up are not, so that side is not known
    r = measured(g, {**fp, "stop": 15, "side": "both", "horizon": {"until": "16:00"}})
    assert (r["figures"]["long"]["entries"], r["figures"]["long"]["target_first"], r["figures"]["short"]["entries"], r["left_out"]) == (4, 1, 3, {"path_incomplete": 1})
    # how far a price goes, and how long it takes, are asked of the whole time: such a date is left out of both whatever it did
    for m in ({"type": "excursion"}, {"type": "time_to_move", "moves": [5]}):
        r = measured(g, {**m, "entries": {"type": "at_time", "at": "09:30"}, "horizon": {"until": "16:00"}})
        assert r["left_out"] == {"path_incomplete": 1} and r["left_out_examples"] == {"path_incomplete": ["2026-03-05"]}
    # on the last date of the data the rest is still to come: a path there waits for it, decided or not (as in V13)
    r = measured(g.filter(pl.col("trade_date") <= date(2026, 3, 5)), {**fp, "horizon": {"until": "16:00"}})
    assert r["left_out"] == {"path_incomplete": 1} and r["figures"]["all"]["entries"] == 2
    for m in ({"type": "excursion"}, {"type": "time_to_move", "moves": [20]}):
        r = measured(f, {**m, "entries": {"type": "at_time", "at": "09:30"}, "horizon": {"until": "16:00"}})
        assert r["left_out"] == {"path_incomplete": 1} and r["trade_dates"] == {"in_period": 4, "used": 3}


def test_a_file_of_regular_hours_only_is_not_taken_for_early_closes():
    # every date runs 09:30 to 16:00, so 16:00 is where its sessions end; only the last date, where the data stops, stays open to doubt (as in V13)
    f = pl.concat([bars([QUIET] * 78, d=date(2026, 3, k)) for k in (3, 4, 5, 6)])
    r = measured(f, {"type": "first_passage", "entries": {"type": "at_time", "at": "09:30"}, "target": 10, "stop": 5})
    assert r["figures"]["all"]["entries"] == 3 and r["left_out_examples"] == {"path_incomplete": ["2026-03-06"]}


def test_minutes_without_a_trade_do_not_end_a_path_early_but_a_fifth_of_it_does():
    # 1-minute bars; the path runs an hour from 09:30 and the last bar before 10:30 ends four, or seven, minutes before it
    for last, left in ((56, {}), (53, {"path_incomplete": 1})):
        f = pl.concat([bars([QUIET] * last, minutes=1), bars([QUIET] * 5, start="10:35", minutes=1)])
        assert measured(f, {"type": "excursion", "entries": {"type": "at_time", "at": "09:30"}, "horizon": {"minutes": 60}}, minutes=1)["left_out"] == left
    # of a path of ten minutes, four are too many
    f = pl.concat([bars([QUIET] * 6, minutes=1), bars([QUIET] * 5, start="10:35", minutes=1)])
    assert measured(f, {"type": "excursion", "entries": {"type": "at_time", "at": "09:30"}, "horizon": {"minutes": 10}}, minutes=1)["left_out"] == {"path_incomplete": 1}


def test_a_moment_in_the_halt_and_a_path_with_no_room_are_named_so_in_a_study():
    f = bars([QUIET] * 90)
    r = measured(f, {"type": "excursion", "entries": {"type": "every", "minutes": 30, "window": {"start": "16:00", "end": "17:55"}}, "horizon": {"until": "17:00"}})
    assert (len(r["rows"]), r["left_out"]) == (2, {"market_closed": 2})  # 16:00 and 16:30 trade, 17:00 and 17:30 are in the halt
    r = measured(f, {"type": "excursion", "entries": {"type": "at_time", "at": "16:30"}, "horizon": {"until": "16:00"}})
    assert r["left_out"] == {"path_too_short": 1}


# ----------------------------------------------------------------------------- level breaks: the bar that breaks the level
# The range from 09:30 to 09:45 has its high at 100 and its low at 90; it goes on at 105 or turns back at 95. The bar from 09:45 opens at 96, breaks
# 100 and also touches 95 (its low is 94): alone it cannot say whether that came after the break.
LEVEL = {"type": "level_break", "of": {"start": "09:30", "end": "09:45"}, "side": "high", "watch": {"start": "09:45", "end": "10:15"}, "continuation": 5,
         "reversal_to": "distance", "reversal": 5}
RANGE = [(96, 100, 90, 96)] * 3


def broken(*after, minutes: list | None = None, **kw) -> dict:
    """The one row of that study: the bars from 09:45 (a bar shorter than that stays at its close) and the minutes stored from 09:45."""
    seq = [*RANGE, *after, *[(after[-1][3],) * 4] * (6 - len(after))]
    fine = pl.concat([bars([(96, 100, 90, 96)] * 15, minutes=1), bars(minutes, start="09:45", minutes=1)]) if minutes else None
    r = measured(bars(seq), {**LEVEL, **kw}, finer=fine)
    assert len(r["rows"]) == 1
    return {**r["rows"][0], "figures": r["figures"]["all"], "baseline": r["baseline"]}


def test_the_bar_that_breaks_a_level_is_ordered_by_its_minutes_when_none_is_missing():
    both = (96, 101, 94, 100)
    touch, rise, brk = (96, 97, 94, 96), (96, 99, 96, 99), (99, 101, 98, 101)
    still = (100, 100.5, 99, 100)
    alone = broken(both, (100, 106, 99, 105))
    assert (alone["outcome"], alone["minutes"], alone["ordered_with_finer_bars"]) == ("undecided_in_break_bar", None, False)
    # touched first, then broken, and nothing after it: the next bar decides, ten minutes after 09:45
    x = broken(both, (100, 106, 99, 105), minutes=[touch, rise, brk, still, still])
    assert (x["outcome"], x["minutes"], x["ordered_with_finer_bars"]) == ("continuation", 10.0, True)
    assert (x["figures"]["ordered_with_finer_bars"], x["figures"]["undecided_in_break_bar"], x["figures"]["continuation_percent"]) == (1, 0, 100.0)
    # broken first, then the fall to 94: turned back inside the bar
    x = broken(both, (100, 106, 99, 105), minutes=[(96, 99, 96, 99), brk, (101, 101, 94, 95), (95, 100, 95, 100), still])
    assert (x["outcome"], x["minutes"], x["ordered_with_finer_bars"]) == ("reversal", 5.0, True)
    # the minutes do not say it when the breaking one itself touched 95, when one before the answer is missing, or when they never show what the bar did
    for minutes in ([rise, (99, 101, 94, 100), still, still, still], [rise, brk, still, still], [rise, (99, 99, 98, 98), still, still, still], [(96, 99, 96, 99), brk, still, still, still]):
        assert broken(both, (100, 106, 99, 105), minutes=minutes)["outcome"] == "undecided_in_break_bar"
    # a bar after the break that reaches 105 and 95: the first minute that reaches one of them decides
    calm, wide = (99, 101, 98, 101), (101, 106, 94, 100)
    assert broken(calm, wide)["outcome"] == "both_in_one_bar"
    x = broken(calm, wide, minutes=[calm, *[(101, 101, 101, 101)] * 4, (101, 103, 97, 97), (97, 97, 94, 95), (95, 106, 95, 105), still, still])
    assert (x["outcome"], x["minutes"], x["ordered_with_finer_bars"]) == ("reversal", 10.0, True)


def test_a_level_break_can_start_after_the_break_bar_and_an_old_plan_keeps_its_id():
    both, up = (96, 101, 94, 100), (102, 106, 99, 105)
    x = broken(both, up, start="after_break_bar")
    # the path starts at the next bar's open, 102: without drift it goes on 7 times in 10, (102 - 95) / (105 - 95)
    assert (x["outcome"], x["minutes"], x["baseline"]["driftless_continuation_percent"]) == ("continuation", 10.0, pytest.approx(70.0))
    # a break bar that itself went on to 105 counts at once by default, and not at all from the next bar on
    ran_on, back = (99, 106, 98, 104), (104, 104, 94, 95)
    assert (broken(ran_on, back)["outcome"], broken(ran_on, back, start="break_bar")["outcome"], broken(ran_on, back, start="after_break_bar")["outcome"]) == (
        "continuation", "continuation", "reversal")
    assert broken(ran_on, back)["baseline"]["driftless_continuation_percent"] == pytest.approx(50.0)  # from the level: 5 back, 5 on
    p = lambda **kw: T.FuturesStudy.model_validate(study({**LEVEL, **kw})).model_dump_json(exclude_none=True)  # noqa: E731
    assert "start" not in json.loads(p())["measure"] and json.loads(p(start="after_break_bar"))["measure"]["start"] == "after_break_bar"


def told_by_minutes(minutes: list[dict], side: str, on: float, back: float) -> dict[str, str]:
    """The same question asked of 1-minute bars one after another, written here apart from both calculations: per date, what came after the
    high (low) of 09:30 to 10:00 was broken between 10:00 and 14:00."""
    sign, out = (1 if side == "high" else -1), {}
    for d in sorted({m["d"] for m in minutes}):
        day = [m for m in minutes if m["d"] == d]
        first = [m for m in day if "09:30" <= m["at"] < "10:00"]
        level = max(m["high"] for m in first) if side == "high" else min(m["low"] for m in first)
        far, near = level + sign * on, level - sign * back
        answer, broke = None, False
        for m in day:
            if not "10:00" <= m["at"] < "14:00":
                continue
            top, low, o = (m["high"], m["low"], m["open"]) if side == "high" else (-m["low"], -m["high"], -m["open"])  # turned over for a low
            lv, up, dn = sign * level, sign * far, sign * near
            inside = False
            if not broke:
                if top <= lv:
                    continue
                broke, inside = True, o <= lv
            if not inside and o >= up or not inside and o <= dn:
                answer = "continuation" if o >= up else "reversal"
            elif inside and low <= dn:
                answer = "undecided_in_break_bar"
            elif top >= up and low <= dn:
                answer = "both_in_one_bar"
            elif top >= up or low <= dn:
                answer = "continuation" if top >= up else "reversal"
            if answer:
                break
        out[d] = answer or ("neither" if broke else "")
    return out


def test_thirty_minute_bars_with_their_minutes_give_the_answer_of_the_minutes():
    # a random walk of 40 trade dates, 09:30 to 14:00, a step of one to eight ticks between a minute's prices
    r, minutes, price = np.random.default_rng(5), [], 21000.0
    for d in days("2026-03-02", "2026-04-24"):
        for k in range(270):
            path = price + 0.25 * np.cumsum(r.integers(-8, 9, 4))
            at = datetime.combine(d, time(9, 30), NY).astimezone(timezone.utc) + timedelta(minutes=k)
            minutes.append({"d": str(d), "at": at.astimezone(NY).strftime("%H:%M"), "ts": at, "open": price, "high": max(price, *path), "low": min(price, *path), "close": float(path[-1])})
            price = float(path[-1])

    def frame(size: int) -> pl.DataFrame:
        rows = []
        for i in range(0, len(minutes), size):
            g = minutes[i:i + size]
            rows.append({"ts": g[0]["ts"], "open": g[0]["open"], "high": max(m["high"] for m in g), "low": min(m["low"] for m in g), "close": g[-1]["close"], "volume": None,
                         "open_interest": None, "trade_date": date.fromisoformat(g[0]["d"]), "series": "NQ.b", "contract": "NQZ2026", "segment": 0, "adj": 0.0, "bar_seconds": size * 60})
        return pl.DataFrame(rows, schema=T.FRAME_SCHEMA)

    m = {"type": "level_break", "of": {"start": "09:30", "end": "10:00"}, "side": "either", "watch": {"start": "10:00", "end": "14:00"}, "continuation": 12, "reversal_to": "distance", "reversal": 12}
    truth = {(d, side): a for side in ("high", "low") for d, a in told_by_minutes(minutes, side, 12, 12).items()}
    by = lambda res: {(x["trade_date"], x["side"]): x["outcome"] or "" for x in res["rows"]}  # noqa: E731
    alone, fine = measured(frame(30), m, minutes=30), measured(frame(30), m, minutes=30, finer=frame(1))
    assert by(measured(frame(1), m, minutes=1)) == truth and by(fine) == truth and by(alone) != truth
    a, b = alone["figures"]["all"], fine["figures"]["all"]
    # alone, 30-minute bars leave many breaks open and those they decide lean towards going on; the bounds hold the answer of the minutes
    assert a["undecided_in_break_bar"] + a["both_in_one_bar"] >= 20 > b["undecided_in_break_bar"] + b["both_in_one_bar"] and a["continuation_percent"] > b["continuation_percent"] + 5
    assert a["continuation_percent_low"] <= b["continuation_percent"] <= a["continuation_percent_high"] and b["ordered_with_finer_bars"] >= 20


def test_the_level_break_headline_bounds_both_shares_and_gives_both_intervals():
    f = {"dates": 64, "broken": 41, "broken_percent": 100 * 41 / 64, "continuation_first": 11, "reversal_first": 5, "both_in_one_bar": 0, "undecided_in_break_bar": 25, "neither": 0,
         "continuation_percent": 68.75, "reversal_percent": 31.25, "continuation_percent_low": 100 * 11 / 41, "continuation_percent_high": 100 * 36 / 41,
         "reversal_percent_low": 100 * 5 / 41, "reversal_percent_high": 100 * 30 / 41}
    rec = {"kind": "study", "plan": {"measure": {"type": "level_break"}}, "trade_dates": {"used": 64}, "figures": {"all": f},
           "intervals": {"continuation_percent": [40.0, 90.0], "reversal_percent": [10.0, 60.0]}}
    h = R.headline(rec)
    assert "continuation first 68.8% (95% interval 40.0 to 90.0) and reversal first 31.2% (95% interval 10.0 to 60.0) of the 16 decided" in h
    assert "continuation first is between 26.8% and 87.8%, and reversal first is between 12.2% and 73.2%" in h and "leans towards continuation" in h


# ----------------------------------------------------------------------------- both studies agree where bars are missing
@st.composite
def studied(draw):
    """1-minute walks of a few dates, cut short or with holes, read at 5 or 15 minutes; the minutes given as finer bars, some of them missing."""
    size, step = draw(st.sampled_from([1, 5, 15])), draw(st.sampled_from([2, 6]))
    r, rows, price = np.random.default_rng(draw(st.integers(0, 10_000))), [], 21000.0
    for d in days("2026-03-05", "2026-03-11")[:draw(st.integers(2, 5))]:  # across the night New York changes its clocks and London does not
        n = draw(st.sampled_from([120, 390, 450]))
        hole = draw(st.sampled_from([(0, 0), (60, 90), (100, 104), (380, 450)]))
        for k in range(n):
            path = price + 0.25 * np.cumsum(r.integers(-step, step + 1, 3))
            if not hole[0] <= k < hole[1]:
                rows.append((d, k, price, max(price, *path), min(price, *path), float(path[-1])))
            price = float(path[-1])
    out: dict = {}
    for d, k, o, h, l, c in rows:
        g = out.setdefault((d, k // size), [o, h, l, c])
        out[(d, k // size)] = [g[0], max(g[1], h), min(g[2], l), c]

    def frame(items, s):
        recs = [{"ts": datetime.combine(d, time(9, 30), NY).astimezone(timezone.utc) + timedelta(minutes=k * s), "open": o, "high": h, "low": l, "close": c, "volume": 1.0, "open_interest": None,
                 "trade_date": d, "series": "NQ.b", "contract": "NQZ2026", "segment": 0, "adj": 0.0, "bar_seconds": 60 * s} for d, k, o, h, l, c in items]
        return pl.DataFrame(recs, schema=T.FRAME_SCHEMA).sort("ts")
    gone = set(draw(st.lists(st.integers(0, len(rows) - 1), max_size=30)))
    finer = frame([x for i, x in enumerate(rows) if i not in gone], 1) if size > 1 and draw(st.booleans()) else None
    ent = draw(st.sampled_from([{"type": "at_time", "at": "10:00"}, {"type": "every", "minutes": 15, "window": {"start": "09:30", "end": "17:45"}}]))
    hor = draw(st.sampled_from([{}, {"until": "12:00"}, {"until": "16:00"}, {"minutes": 15}, {"minutes": 60}, {"until": {"clock": "16:00", "zone": "Europe/London"}}]))
    dist = st.sampled_from([1, 5, 15, {"ticks": 9}, {"atr": 1.0, "atr_bars": 3}])
    m = draw(st.sampled_from([{"type": "first_passage", "entries": ent, "horizon": hor, "target": draw(dist), "stop": draw(dist), "side": draw(st.sampled_from(["long", "short", "both", "random"]))},
                              {"type": "excursion", "entries": ent, "horizon": hor}, {"type": "time_to_move", "entries": ent, "horizon": hor, "moves": [1, 10]},
                              *[{"type": "level_break", "of": {"start": "09:30", "end": "10:00"}, "watch": {"start": "10:00", "end": e}, "side": draw(st.sampled_from(["high", "low", "either"])),
                                 "continuation": draw(dist), "reversal_to": to, "reversal": draw(dist), "start": draw(st.sampled_from([None, "break_bar", "after_break_bar"]))}
                                for e, to in (("11:15", "distance"), ("15:30", "midpoint"), ("16:00", "opposite_extreme"))]]))
    return frame([(d, k, *v) for (d, k), v in out.items()], size), m, size, finer


@settings(max_examples=300, deadline=None, suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large])
@given(studied())
def test_both_studies_agree_where_bars_are_missing_and_with_finer_bars(c):
    f, m, size, finer = c
    measured(f, m, minutes=size, finer=finer)


# ----------------------------------------------------------------------------- the 95% interval of a short sample
def equity(values, trades: int = 1) -> list[dict]:
    return [{"trade_date": f"date {k:04d}", "realised": float(v), "trades": trades} for k, v in enumerate(values)]


def test_the_interval_of_a_short_sample_is_wide_enough():
    # 150 made-up samples of 15 independent dates whose true average is 0: a 95% interval should hold it about 142 times (V13: about 115)
    held = 0
    for seed in range(150):
        lo, hi = R.backtest_intervals(equity(np.random.default_rng(seed).normal(0, 100, 15)))["net_pnl"]
        held += lo <= 0 <= hi
    assert held >= 140
    assert R.backtest_intervals(equity(np.random.default_rng(1).normal(0, 100, 14))) == {}


def test_the_interval_does_not_end_at_the_result_because_the_best_date_came_last():
    # 66 dates that lose 100 and a last one that makes 5,000: net -1,600. Blocks that never wrap round hardly ever drew the last date, and the interval
    # ended at the result itself (-6,700 to -1,600), as if a better sample could not come
    lo, hi = R.backtest_intervals(equity([-100] * 66 + [5000]))["net_pnl"]
    assert lo < -1600 - 1000 and hi > -1600 + 1000


def test_a_share_of_nothing_or_all_gets_the_exact_bound_and_equal_dates_get_none():
    # both sides of the opening range passed on 20 of 20 dates: the smallest share that gives 20 of 20 at least 2.5% of the time is 0.025 ** (1 / 20) = 83.2%
    p = T.FuturesStudy.model_validate(study({"type": "opening_range"}))
    rows = lambda n, both: [{"trade_date": f"date {k:02d}", "up_break_time": "x", "down_break_time": "x" if k < both else None} for k in range(n)]  # noqa: E731
    assert studies.interval(rows(20, 20), "both_percent", p) == [pytest.approx(83.16, abs=0.01), 100.0]
    assert studies.interval(rows(20, 0), "both_percent", p) == [0.0, pytest.approx(16.84, abs=0.01)]
    lo, hi = studies.interval(rows(20, 18), "both_percent", p)
    assert 0 <= lo < 90 < hi <= 100  # held inside what a share can be
    assert R.backtest_intervals(equity([-100] * 40)) == {}  # forty equal losses say nothing about how much a date can vary


def test_a_result_says_why_it_carries_no_interval(store):
    r = ran(backtest(), store)  # ten trade dates
    assert r["intervals"] == {} and "No 95% interval is given: 10 trade dates are too few to tell how much the figures can vary (it takes 15)." in r["notes"]
    r = ran(study({"type": "sessions", "windows": ["rth"]}), store)
    assert not any(r["intervals"].values()) and any(n.startswith("No 95% interval is given: 10 trade dates are too few") for n in r["notes"])
    assert not any(n.startswith("95% intervals: ") for n in r["notes"])  # how they are made is said only beside one that is given


# ----------------------------------------------------------------------------- what a result says about its bars
def walk(dates, minutes=1, seed=0, step=6, start=21000.0, stop_at=None) -> pl.DataFrame:
    """A made-up price: each bar four random steps of up to `step` ticks from the last."""
    f, r, price = flat_bars(dates, minutes, stop_at=stop_at), np.random.default_rng(seed), start
    moves = 0.25 * np.cumsum(r.integers(-step, step + 1, (f.height, 4)).ravel()).reshape(-1, 4) + price
    opens = np.r_[price, moves[:-1, -1]]
    return f.with_columns(open=pl.Series(opens), high=pl.Series(np.maximum(opens, moves.max(1))), low=pl.Series(np.minimum(opens, moves.min(1))), close=pl.Series(moves[:, -1]))


def test_a_joined_series_settles_its_bars_with_each_contracts_own_minutes(tmp_path):
    sep, dec = days("2026-09-01", "2026-09-18"), days("2026-09-01", "2026-09-30")
    a, b = walk(sep, seed=1, step=16), walk(dec, seed=2, step=16, start=21300.0)

    def filled(name, *with_minutes):
        fs = FuturesStore(MarketStore(tmp_path / name))
        for sid, f in (("NQU2026", a), ("NQZ2026", b)):
            five = f.group_by_dynamic("ts", every="5m").agg(pl.col("open").first(), pl.col("high").max(), pl.col("low").min(), pl.col("close").last(), pl.col("volume").sum())
            for res, g in (("5m", five), *([("1m", f)] if sid in with_minutes else [])):
                fs.write_bars("import", sid, res, g, series_kind="contract", adjustment="none", source_stamp="start")
        return fs.m
    p = backtest(entry={"type": "every", "minutes": 30, "window": "rth"}, exits={"stop": 5, "targets": [{"distance": 5}]}, account={"max_open_trades": 20})
    whole, none, part = (ran(p, filled(n, *c)) for n, c in (("whole", ("NQU2026", "NQZ2026")), ("none", ()), ("part", ("NQU2026",))))
    assert {r["series"]["id"] for r in (whole, none, part)} == {"NQ.b"} and whole["finer"]["used"] and not none["finer"]["used"]
    # with their minutes stored the bars that reached both levels are put in order, as they are for one contract alone
    left = lambda r: r["ambiguous"]["bars"] - r["ambiguous"]["resolved_with_finer_bars"]  # noqa: E731
    assert none["ambiguous"]["bars"] >= 20 and none["ambiguous"]["resolved_with_finer_bars"] == 0
    assert whole["ambiguous"]["resolved_with_finer_bars"] >= 20 and left(whole) <= 0.1 * left(none)
    one = ran({**p, "series": {"id": "NQZ2026"}, "period": {"start": "2026-09-14"}}, MarketStore(tmp_path / "whole"))
    exits = lambda r, of: [(t["entry_time"], t["exit_reason"], t["pnl"], t["ambiguous"]) for t in r["_trades"] if t["contract"] == of and t["entry_trade_date"] >= "2026-09-14"]  # noqa: E731
    assert exits(whole, "NQZ2026") == exits(one, "NQZ2026") and len(exits(one, "NQZ2026")) > 100
    # and the result says when they are not: for both contracts, or for the one that has none
    said = lambda r: [n for n in r["notes"] if "put in order" in n]  # noqa: E731
    assert said(none) == [f"{none['ambiguous']['bars']} bars that reached two levels could not be put in order, so both orders are given: no finer bars were used: nothing finer "
                          "than 5-minute bars is stored for NQU2026 and NQZ2026."]
    assert part["finer"]["without"] == ["NQZ2026"] and any("except for NQZ2026, which has none" in n for n in said(part))
    assert left(whole) < left(part) < left(none)


def test_bars_left_in_doubt_are_counted_in_plain_words():
    rec = {"kind": "backtest", "figures": {"trades": 9}, "finer": {"used": True, "res": "1m", "without": [], "words": "the stored 1-minute bars were read for this"}}
    said = lambda n: R._order_notes({**rec, "ambiguous": {"bars": n, "resolved_with_finer_bars": 0}})  # noqa: E731
    assert said(1) == ["1 bar that reached two levels could not be put in order, so both orders are given: some of its finer bars are missing, or one of them reached both levels itself."]
    assert said(7) == ["7 bars that reached two levels could not be put in order, so both orders are given: some of their finer bars are missing, or one of them reached both levels itself."]


def test_a_level_break_study_reads_the_stored_minutes_and_says_so(tmp_path):
    m, f = MarketStore(tmp_path / "m"), walk(days("2026-10-05", "2026-10-30"), seed=3)
    FuturesStore(m).write_bars("import", "NQZ2026", "1m", f, series_kind="contract", adjustment="none", source_stamp="start")
    p = lambda size: study({"type": "level_break", "of": {"start": "09:30", "end": "10:00"}, "watch": {"start": "10:00", "end": "16:00"}, "continuation": 12, "reversal_to": "distance",  # noqa: E731
                            "reversal": 12}, bar_minutes=size)
    coarse, fine = ran(p(30), m), ran(p(1), m)
    keys = ("broken", "continuation_first", "reversal_first", "continuation_percent", "reversal_percent")
    assert {k: coarse["figures"]["all"][k] for k in keys} == {k: fine["figures"]["all"][k] for k in keys} and coarse["finer"] == {
        "used": True, "res": "1m", "without": [], "words": "the stored 1-minute bars were read for this"}
    n = coarse["figures"]["all"]["ordered_with_finer_bars"]
    assert n >= 10 and f"{n} bars that reached two levels were put in order: the stored 1-minute bars were read for this." in coarse["notes"]
    assert set(coarse["intervals"]) == {"broken_percent", "continuation_percent", "reversal_percent"}


def test_a_result_names_the_trade_dates_whose_bars_stop_early(tmp_path):
    m = MarketStore(tmp_path / "m")
    put(FuturesStore(m), "import", "NQZ2026", days("2026-11-16", "2026-12-04"), stop_at={date(2026, 11, 26): time(13), date(2026, 11, 27): time(13, 15)})
    r = ran(backtest(), m)  # flat at 16:00; nothing else is ever reached in this quiet market
    by = {t["trade_date"]: (t["exit_reason"], t["exit_time"][11:16]) for t in r["_trades"]}
    assert by["2026-11-25"] == ("flat_at", "21:00") and by["2026-11-26"] == ("data_end_early", "18:00") and by["2026-11-27"] == ("data_end_early", "18:15")
    assert any(n.startswith("2 trades were closed before the planned time") and n.endswith("2026-11-26, 2026-11-27.") for n in r["notes"])
    assert tools.brief(r)["exits"]["data_end_early"]["trades"] == 2 and "early close" in tools.brief(r)["exits"]["data_end_early"]["closed_by"]
    r = ran(backtest(exits={"stop": 20}), m)  # held to the end of the session, whenever that is: a rule kept, on two dates that end early
    assert {t["exit_reason"] for t in r["_trades"]} == {"session_end"}
    assert any("2 trades held to the end of the session ended before the usual 17:00 New York time" in n and "2026-11-26 at 13:00, 2026-11-27 at 13:15" in n for n in r["notes"])


def test_a_partial_target_that_took_the_whole_trade_is_said(tmp_path):
    m = MarketStore(tmp_path / "m")
    FuturesStore(m).write_bars("import", "NQZ2026", "1m", walk(days("2026-10-05", "2026-10-30"), seed=3), series_kind="contract", adjustment="none", source_stamp="start")
    # $1,000 at a stop of 45 points ($909.50 a contract with a tick of slippage and two commissions) buys one contract: half of it cannot be closed
    r = ran(backtest(exits={"stop": 45, "targets": [{"distance": 10, "fraction": 0.5}], "flat_at": "16:00"}, size={"risk_dollars": 1000}, bar_minutes=1), m)
    by = [t["exit_reason"] for t in r["_trades"]]
    assert {t["contracts"] for t in r["_trades"]} == {1} and len(by) == 20 > by.count("target") > 10
    assert any(n.startswith(f"On {by.count('target')} trades the target closed the whole position, not 50% of it") for n in r["notes"])


def test_why_no_trade_was_made_is_said_in_words(store):
    lead = tools.empty_lead({"kind": "backtest", "entries": {"skipped": {"after_flat": 80, "no_bar": 3, "market_closed": 1}}})
    assert lead == ("No trade was made: every entry was skipped (80 because they come at or after the flat time; 3 because no bar starts within five minutes of them; "
                    "1 because the market is closed at that time (17:00 to 18:00 New York time)).")
    assert set(tools.SKIP_WORDS) == set(T.SKIP_REASONS) and set(tools.EXIT_WORDS) == set(T.EXIT_REASONS) and set(tools.LEFT_OUT_WORDS) == set(T.LEFT_OUT)


# ----------------------------------------------------------------------------- importing a file
def csv(tmp_path, rows, name="f.csv") -> str:
    p = tmp_path / name
    p.write_text("time,open,high,low,close,volume\n" + "\n".join(rows) + "\n")
    return str(p)


def minutes_of(day="2026-11-03", n=60, price=100.0, first="09:30", every=5) -> list[str]:
    """`n` good bars from 09:30, each open and close at `price`, one point up and one down."""
    t = datetime.fromisoformat(f"{day} {first}")
    return [f"{t + timedelta(minutes=every * k):%Y-%m-%d %H:%M},{price},{price + 1},{price - 1},{price},5" for k in range(n)]


def found(q: dict) -> dict:
    assert q["warnings"] == [f["words"] for f in q["findings"]]
    return {f["kind"]: (f["count"], f["words"]) for f in q["findings"]}


def test_rows_that_are_no_bar_are_refused_by_reason_and_never_take_a_good_bars_place(tmp_path):
    fs, good = FuturesStore(MarketStore(tmp_path / "m")), minutes_of(n=20)
    junk = ["2026-11-03 09:35,100,101,99,,5", "2026-11-03 09:40,0,0,0,0,5", "2026-11-03 09:45,100,102,99,98,5", "2026-11-03 09:50,100,inf,99,100,5",
            "2026-11-03 09:55,-5,101,-6,100,5", "2036-11-03 09:30,100,101,99,100,5", "2026-11-03 10:00,100,101,99,100,-7"]
    got = importers.import_file(fs, csv(tmp_path, good + junk), "NQ", "contract", res="5m", contract="NQZ26", tz="America/New_York")
    assert got["dataset"].startswith("import/NQZ2026/")  # the row of 2036 did not make it a contract of 2036
    f = fs.load(T.SeriesRef("import", "NQZ2026"), "5m")[0]
    # every good bar is still there, at its own prices, although a later row of the same time was no bar
    assert f.height == 20 and f["close"].unique().to_list() == [100.0] and f["high"].unique().to_list() == [101.0] and got["bars"] == 20
    q = found(got["quality"])
    assert {k: n for k, (n, _) in q.items() if k in ("unreadable", "not_above_zero", "impossible", "future", "duplicates", "negative_volume")} == {
        "unreadable": 2, "not_above_zero": 2, "impossible": 1, "future": 1, "duplicates": 1, "negative_volume": 1}
    assert q["unreadable"][1] == ("2 rows are left out: a price is missing or is not a number (the first is data row 21 of the file, 2026-11-03 14:35 UTC)")
    assert "the high and the low do not hold the other prices (the first is data row 23" in q["impossible"][1] and "later than now" in q["future"][1]
    assert f.filter(pl.col("ts") == datetime(2026, 11, 3, 15, 0, tzinfo=timezone.utc))["volume"].to_list() == [None]  # the bar whose volume was -7


def test_a_file_without_one_bar_is_refused_with_the_reasons(tmp_path):
    rows = ["2026-11-03 09:35,100,101,99,,5", "2026-11-03 09:40,0,0,0,0,5", "2026-11-03 09:45,100,101,99,x,5"]
    with pytest.raises(ValueError, match="none of the 3 rows is a bar: a price is missing or is not a number .*; a price is at or below 0"):
        importers.import_file(FuturesStore(MarketStore(tmp_path / "m")), csv(tmp_path, rows), "NQ", "contract", res="5m", contract="NQZ2026")


def test_an_instrument_the_user_added_keeps_its_prices_below_zero(tmp_path):
    # crude oil traded below 0 on 20 April 2020; an index future cannot
    fs = FuturesStore(MarketStore(tmp_path / "m"))
    oil = T.InstrumentSpec(root="CL", name="Crude oil", exchange="NYMEX", multiplier=1000.0, tick_size=0.01, months="FGHJKMNQUVXZ", expiration="none", source="user")
    rows = ["2020-04-20 14:00,1.5,2,-2,-1.5,5", "2020-04-20 14:05,-1.5,-1,-3.5,-3,5", "2020-04-20 14:10,-3,-2,-40,-37.63,5"]
    got = importers.import_file(fs, csv(tmp_path, rows), "CL", "contract", res="5m", contract="CLK2020", tz="America/New_York", spec=oil)
    q = found(got["quality"])
    assert fs.load(T.SeriesRef("import", "CLK2020"), "5m")[0]["close"].to_list() == [-1.5, -3.0, -37.63] and "bad_bars" not in q
    assert "price_jumps" not in q and "nan" not in " ".join(got["quality"]["warnings"])  # below 0 there is no percent to be far away by


def test_a_time_the_clocks_skipped_is_refused_by_name(tmp_path):
    # on Sunday 8 March 2026 New York's clocks went from 02:00 to 03:00: 02:30 was never (bitcoin trades on Sundays)
    rows = ["2026-03-08 01:30,100,101,99,100,5", "2026-03-08 02:00,100,101,99,100,5", "2026-03-08 02:30,100,101,99,100,5", "2026-03-08 03:00,100,101,99,100,5"]
    got = importers.import_file(FuturesStore(MarketStore(tmp_path / "m")), csv(tmp_path, rows), "BTC", "spot", res="30m", tz="America/New_York")
    assert got["bars"] == 2 and "the time does not exist in America/New_York, where the clocks went forward over it" in found(got["quality"])["no_such_time"][1]


def test_a_daily_close_outside_the_days_range_is_kept_and_said(tmp_path):
    rows = ["2026-11-02,100,101,99,102,5", "2026-11-03,100,101,99,100,5"]  # a settlement of 102 above the day's high of 101
    fs = FuturesStore(MarketStore(tmp_path / "m"))
    got = importers.import_file(fs, csv(tmp_path, rows), "ES", "provider_continuous", res="1d", tz="America/Chicago", label="x")
    assert got["bars"] == 2 and found(got["quality"])["bad_bars"][0] == 1


def test_a_doubted_price_leads_the_findings_and_a_lasting_step_is_told_apart(tmp_path):
    fs = FuturesStore(MarketStore(tmp_path / "m"))

    def read(rows, name):
        return found(importers.import_file(fs, csv(tmp_path, rows), "NQ", "provider_continuous", res="5m", tz="America/New_York", label=name)["quality"])
    rows = minutes_of(n=60, price=21000.0)
    rows[20] = "2026-11-03 11:10,2100,2101,2099,2100,5"  # a digit lost
    rows[30] = "2026-11-03 12:00,21000,210001,20999,21000,5"  # a digit too many, in the high alone
    q = read(rows + rows[5:8] + ["2026-11-03 09:35,,,,,"], "one")
    assert list(q)[:3] == ["price_jumps", "unreadable", "duplicates"]  # what can make a false trade comes first: a result shows three
    assert q["price_jumps"][0] == 2 and "the first at 2026-11-03 16:10 UTC: close 2,100 beside 21,000 and 21,000" in q["price_jumps"][1] and "price_steps" not in q
    q = read(minutes_of(n=30, price=21000.0) + minutes_of(n=30, price=6000.0, first="12:00"), "two")
    assert q["price_steps"][0] == 1 and "2026-11-03 17:00 UTC: from 21,000 to 6,000" in q["price_steps"][1] and "price_jumps" not in q
    # months apart the same move is a market's, not a mistake
    q = read(minutes_of("2026-03-03", n=30, price=21000.0) + minutes_of("2026-11-03", n=30, price=26000.0), "three")
    assert "price_steps" not in q and "price_jumps" not in q


@pytest.fixture
def client(tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from strata import config
    from strata.api.futures_api import router
    from strata.futures import web
    before = config.get_settings().data_dir
    config.override_settings(data_dir=tmp_path)
    web._quality_cache.clear()
    app = FastAPI()
    app.include_router(router)
    yield TestClient(app)
    config.override_settings(data_dir=before)
    web._quality_cache.clear()


def previewed(client, path, **form) -> dict:
    form = {"root": "NQ", "kind": "contract", "contract": "NQZ2026", "tz": "America/New_York", **form}
    with open(path, "rb") as f:
        r = client.post("/api/futures/import/preview", data=form, files={"file": (path.rsplit("/", 1)[-1], f.read(), "text/csv")})
    assert r.status_code == 200, r.text
    return r.json()


def test_the_preview_names_what_is_dropped_missing_and_doubted_and_exactly_what_would_be_merged(client, tmp_path):
    first = previewed(client, csv(tmp_path, minutes_of(n=60), "first.csv"))
    assert first["existing"] is None and first["will_store"] == "Nothing is stored for NQZ2026 (5-minute bars) from an earlier import: storing this file makes a new series of 60 bars."
    assert client.post("/api/futures/import/commit", json={"token": first["token"]}).json()["bars"] == 60
    # a second file from 12:30 to 17:00 on: 24 of its times are stored; four of them hold other prices, 20 bars from 14:55 are missing, one row is
    # unreadable, two repeat a time (one of them at another price)
    rows = minutes_of(n=54, first="12:30")
    for k in (3, 4, 5):
        rows[k] = rows[k].replace(",100.0,5", ",100.5,5")
    rows = rows[:29] + rows[49:] + [rows[0], rows[1].replace(",100.0,5", ",99.5,5"), "2026-11-03 14:00,100,101,99,,5"]
    pre = previewed(client, csv(tmp_path, rows, "second.csv"))
    q, ex = found(pre["quality"]), pre["existing"]
    assert pre["bars"] == 34 and (q["duplicates"], q["unreadable"][0], q["missing_bars"][0]) == (
        (2, "2 rows repeat a time the file already has, and the last copy was kept; at 1 of those times the copies have other prices"), 1, 20)
    assert "in 1 gap of more than five bars" in q["missing_bars"][1] and "the longest, 20 bars, begins after 2026-11-03 19:50 UTC" in q["missing_bars"][1]
    assert {k: ex[k] for k in ("stored_bars", "replaced_bars", "same_prices", "other_prices", "added_bars", "kept_bars")} == {
        "stored_bars": 60, "replaced_bars": 24, "same_prices": 20, "other_prices": 4, "added_bars": 10, "kept_bars": 36}
    assert ex["other_prices_examples"][0] == {"time": "2026-11-03T17:35:00+00:00", "stored": [100.0, 101.0, 99.0, 100.0], "file": [100.0, 101.0, 99.0, 99.5]}
    assert pre["will_store"] == (
        "NQZ2026 (5m) is already stored from an earlier import: 60 bars, last from the file first.csv; storing this file would replace 24 of them with the file's bars "
        "at the same times (20 with the same prices and 4 at other prices), from 2026-11-03 17:30 to 2026-11-03 19:25 UTC, and add 10; 36 stored bars stay as they are. "
        "The series would then be described as coming from this file.")
    # and that is what the confirmed import then does
    done = client.post("/api/futures/import/commit", json={"token": pre["token"], "replace": True}).json()
    assert done["merged"]["replaced_bars"] == 24 and done["merged"]["added_bars"] == 10 and done["merged"]["bars_now"] == 70


def test_this_evenings_bars_are_no_future_ones_in_the_quality_check():
    # after 18:00 New York a bar belongs to tomorrow's trade date (Friday's evening bars, in a file, to Monday's): it is still in the past
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    rows = [{"ts": now + timedelta(minutes=5 * k), "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0, "volume": 1.0} for k in (-3, -2, 2)]
    f = pl.DataFrame(rows, schema_overrides={"ts": pl.Datetime("us", "UTC")}).with_columns(pl.lit(now.date() + timedelta(days=1)).alias("trade_date"))
    rep = quality.report(f, info(5), NQ)
    assert rep["future_dated"] == 1 and "or later than now" in found(rep)["future"][1]


def test_the_command_line_does_not_change_stored_bars_without_being_told(tmp_path, capsys):
    from strata import config
    from strata.futures import providers
    before = config.get_settings().data_dir
    config.override_settings(data_dir=tmp_path / "data")
    try:
        rows = minutes_of(n=60)
        args = ["NQ", "--contract", "NQZ2026", "--tz", "America/New_York"]
        closes = lambda: FuturesStore().load(T.SeriesRef("import", "NQZ2026"), "5m")[0]["close"].to_list()  # noqa: E731
        assert providers.cli(["import", csv(tmp_path, rows, "a.csv"), *args]) == 0 and closes() == [100.0] * 60
        # the same bars again, or only new ones, change nothing that is stored
        assert providers.cli(["import", csv(tmp_path, rows + minutes_of("2026-11-04", n=10), "b.csv"), *args]) == 0 and closes() == [100.0] * 70
        capsys.readouterr()
        other = [r.replace(",100.0,5", ",100.5,5") if k in (3, 9, 10, 11) else r for k, r in enumerate(rows)]
        assert providers.cli(["import", csv(tmp_path, other, "c.csv"), *args]) == 3 and closes() == [100.0] * 70
        said = capsys.readouterr().out
        assert said.startswith("Nothing was stored. NQZ2026 (5m) is already stored") and "56 with the same prices and 4 at other prices" in said and "--replace" in said
        assert providers.cli(["import", csv(tmp_path, other, "c.csv"), *args, "--replace"]) == 0 and closes().count(100.5) == 4
        assert providers.cli(["import", csv(tmp_path, rows, "a.csv"), "ZZZ"]) == 2 and "no specification for 'ZZZ'" in capsys.readouterr().out
    finally:
        config.override_settings(data_dir=before)


# ----------------------------------------------------------------------------- a stored result says when its bars have changed
def noticed(rec: dict, m: MarketStore) -> dict:
    return changed.since(json.loads(json.dumps(rec, default=str)), FuturesStore(m))  # as it is read back from its file


def test_a_result_says_on_which_trade_dates_its_bars_have_changed_since(tmp_path):
    m, period = MarketStore(tmp_path / "m"), {"start": "2026-11-02", "end": "2026-11-13"}
    put(FuturesStore(m), "import", "NQZ2026", days("2026-10-26", "2026-11-13"))
    r = ran(backtest(period=period), m)
    assert noticed(r, m) == {"same": True, "dates": [], "words": []}
    # the same bars imported once more, other trade dates of the series, and other series: nothing that this result read is another now
    put(FuturesStore(m), "import", "NQZ2026", days("2026-11-02", "2026-11-13"))
    put(FuturesStore(m), "import", "NQZ2026", days("2026-10-26", "2026-10-30"), price=20000.0)
    put(FuturesStore(m), "import", "NQZ2026", days("2026-11-16", "2026-11-20"))
    put(FuturesStore(m), "cnbc", "NQZ2026", days("2026-11-02", "2026-11-13"), price=20000.0)
    assert noticed(r, m) == {"same": True, "dates": [], "words": []}
    # two of its ten dates get other prices, and one bar of a third is another by one tick
    put(FuturesStore(m), "import", "NQZ2026", days("2026-11-04", "2026-11-05"), price=20500.0)
    one = flat_bars([date(2026, 11, 10)])[100:101].with_columns(pl.col("close") + 0.25)
    FuturesStore(m).write_bars("import", "NQZ2026", "5m", one, series_kind="contract", adjustment="none", source_stamp="start")
    got = noticed(r, m)
    assert got["same"] is False and got["dates"] == ["2026-11-04", "2026-11-05", "2026-11-10"]
    assert got["words"] == ["The stored bars it was calculated from have changed since, on 3 of its 10 trade dates (2026-11-04, 2026-11-05, 2026-11-10): calculated again, "
                            "its figures can differ."]


def test_dates_stored_since_are_said_only_when_the_plan_would_read_them(tmp_path):
    m = MarketStore(tmp_path / "m")
    put(FuturesStore(m), "import", "NQZ2026", days("2026-11-02", "2026-11-13"))
    open_, closed = ran(backtest(), m), ran(backtest(period={"start": "2026-11-02", "end": "2026-11-13"}), m)
    put(FuturesStore(m), "import", "NQZ2026", days("2026-11-16", "2026-11-18"))
    put(FuturesStore(m), "import", "NQZ2026", days("2026-10-30", "2026-10-30"))
    assert noticed(closed, m)["words"] == [] and noticed(open_, m) == {"same": True, "dates": [], "words": [
        "Its period has no last date, and 3 trade dates were stored after 2026-11-13, and has no first date, and 1 trade date is stored before 2026-11-02: calculated again, it "
        "would cover them too."]}


def test_the_finer_bars_and_the_other_instrument_of_a_result_are_watched_too(tmp_path):
    m = MarketStore(tmp_path / "m")
    fs, dates = FuturesStore(m), days("2026-10-05", "2026-10-30")
    fine = walk(dates, seed=3)
    five = fine.group_by_dynamic("ts", every="5m").agg(pl.col("open").first(), pl.col("high").max(), pl.col("low").min(), pl.col("close").last(), pl.col("volume").sum())
    for res, f in (("5m", five), ("1m", fine)):
        fs.write_bars("import", "NQZ2026", res, f, series_kind="contract", adjustment="none", source_stamp="start")
    put(fs, "import", "ESZ2026", dates, price=6000.0)
    test = ran(backtest(), m)
    both = ran(study({"type": "relationship", "other": "ES", "window": "rth"}), m)
    assert [e["for"] for e in test["bars_read"]] == ["plan", "finer"] and [e["for"] for e in both["bars_read"]] == ["plan", "other"]
    put(fs, "import", "ESZ2026", days("2026-10-07", "2026-10-07"), price=6001.0)
    assert noticed(both, m)["dates"] == ["2026-10-07"] and noticed(test, m)["same"] is True
    fs.write_bars("import", "NQZ2026", "1m", fine[5000:5001].with_columns(pl.col("volume") + 1), series_kind="contract", adjustment="none", source_stamp="start")
    assert len(noticed(test, m)["dates"]) == 1 and noticed(both, m)["dates"] == ["2026-10-07"]


def test_a_joined_series_is_watched_on_the_dates_each_contract_was_read_for(tmp_path):
    m = MarketStore(tmp_path / "m")
    put(FuturesStore(m), "import", "NQU2026", days("2026-09-01", "2026-09-18"))
    put(FuturesStore(m), "import", "NQZ2026", days("2026-09-01", "2026-09-30"))
    r = ran(backtest(period={"start": "2026-09-01", "end": "2026-09-30"}), m)
    assert [(e["dataset"].split("/")[1], min(e["days"]), max(e["days"])) for e in r["bars_read"]] == [("NQU2026", "2026-09-01", "2026-09-09"), ("NQZ2026", "2026-09-10", "2026-09-30")]
    put(FuturesStore(m), "import", "NQZ2026", days("2026-09-02", "2026-09-04"), price=20000.0)  # read from the September contract on those dates
    assert noticed(r, m)["words"] == []
    put(FuturesStore(m), "import", "NQU2026", days("2026-09-02", "2026-09-04"), price=20000.0)
    assert noticed(r, m)["dates"] == ["2026-09-02", "2026-09-03", "2026-09-04"]


def test_an_older_record_says_that_its_series_changed_and_that_it_cannot_say_where(tmp_path):
    m = MarketStore(tmp_path / "m")
    put(FuturesStore(m), "import", "NQZ2026", days("2026-11-02", "2026-11-13"))
    r = ran(backtest(period={"start": "2026-11-02", "end": "2026-11-06"}), m)
    old = {k: v for k, v in r.items() if k != "bars_read"}  # as V13 wrote it: the fingerprint of the series alone
    assert noticed(old, m) == {"same": True, "dates": [], "words": []}
    put(FuturesStore(m), "import", "NQZ2026", days("2026-11-16", "2026-11-18"))
    got = noticed(old, m)
    assert got["same"] is None and len(got["words"]) == 1 and got["words"][0].startswith("The stored bars of this series have changed since. It was made before Strata kept")
    assert noticed(r, m)["words"] == []  # the new record can say that its own dates did not


def test_bars_that_are_gone_or_changed_while_the_result_was_made_are_said(tmp_path):
    import shutil
    m = MarketStore(tmp_path / "m")
    put(FuturesStore(m), "import", "NQZ2026", days("2026-11-02", "2026-11-13"))
    r = ran(backtest(), m)
    torn = json.loads(json.dumps(r["bars_read"], default=str))
    torn[0].update(version="read before a write", days=None)
    assert noticed({**r, "bars_read": torn}, m)["same"] is None
    shutil.rmtree(m.dataset_dir(FuturesStore(m).keys()[0]))
    got = noticed(r, m)
    assert got["same"] is False and got["words"] == ["The bars it read of NQZ2026 (5-minute bars from your import) are no longer stored."]


@pytest.fixture
def kept_results(tmp_path, monkeypatch):
    """A store and a folder of results of their own, as the application has them: (market store, results folder, save)."""
    from strata import config
    from strata.plan import affected, library
    before = config.get_settings().data_dir
    config.override_settings(data_dir=tmp_path)
    monkeypatch.setattr(library, "results_dir", lambda: tmp_path / "plan_results")
    monkeypatch.setattr(changed, "LOOKED_SECONDS", 0.0)
    affected.clear()
    m = MarketStore()

    def save(plan: dict, question: str = "") -> dict:
        out = tools.run(plan, m, tmp_path / "plan_results", question)
        assert "error" not in out, out
        return out["record"]
    yield m, tmp_path / "plan_results", save
    config.override_settings(data_dir=before)
    affected.clear()


def test_the_page_of_a_result_says_whether_the_bars_it_read_are_the_ones_stored(kept_results):
    from strata.futures import web
    m, _, save = kept_results
    put(FuturesStore(m), "import", "NQZ2026", DAYS)
    rid = save(backtest())["result_id"]
    assert web.result_page(rid)["bars_since"] == {"same": True, "dates": [], "words": []}
    put(FuturesStore(m), "import", "NQZ2026", DAYS[:1], price=20000.0)
    got = web.result_page(rid)["bars_since"]
    assert got["same"] is False and got["dates"] == ["2026-11-02"] and "on 1 of its 10 trade dates (2026-11-02)" in got["words"][0]


# ----------------------------------------------------------------------------- the same entries, both sides
def four_dates() -> pl.DataFrame:
    """Quiet at 21000 until 09:40 New York; from there up 45 points, down 50, nothing, and up 30, on four dates."""
    f = flat_bars(DAYS[:4])
    end = dict(zip(DAYS, (45.0, -50.0, 0.0, 30.0)))
    rows = []
    for b in f.to_dicts():
        local = b["ts"].astimezone(NY)
        go = end[local.date()] if local.date() in end and time(9, 40) <= local.time() < time(17) else None
        if go and local.time() == time(9, 40):  # the bar in which it happens
            b.update(close=21000 + go, high=21000 + max(go, 0), low=21000 + min(go, 0))
        elif go:
            b.update(open=21000 + go, close=21000 + go, high=21001 + go, low=20999 + go)
        rows.append(b)
    return pl.DataFrame(rows, schema=f.schema)


def test_the_same_entries_on_both_sides_are_the_ones_worked_out_by_hand(kept_results):
    """Two contracts at 20 dollars a point, a stop of 20 points, a target of 40, one tick (0.25) of slippage except at the target, 2 dollars a side.
    A long is bought at 21000.25: +40 at its target makes 1600 - 8 = 1592; stopped at 20980.25 and filled a tick lower it loses 20.25 points, -810 - 8 = -818;
    a quiet date costs two ticks, -20 - 8 = -28; up 30 it is sold at 21029.75, +29.5 points, 1180 - 8 = 1172. A short is the mirror image, and up 30 stops it."""
    from strata.futures import web
    m, _, save = kept_results
    FuturesStore(m).write_bars("import", "NQZ2026", "5m", four_dates(), series_kind="contract", adjustment="none", source_stamp="start")
    plan = backtest(direction="alternate", size={"contracts": 2}, costs={"commission_per_side": 2.0, "slippage_ticks": 1})
    rec = save(plan)
    long, short = [1592, -818, -28, 1172], [-818, 1592, -28, -818]
    assert [t["pnl"] for t in rec["_trades"]] == [long[0], short[1], long[2], short[3]]  # long, short, long, short
    got = web.same_entries(rec["result_id"])
    rows = {r["key"]: r for r in got["rows"]}
    assert got["given"] and got["entries"] == 4 and got["trade_dates"] == 4
    assert {k: r["net_pnl"] for k, r in rows.items()} == {"plan": 2338, "long": 1918, "short": -72, "average": 923}
    assert {k: r["win_rate_percent"] for k, r in rows.items()} == {"plan": 50, "long": 50, "short": 25, "average": 37.5}
    assert {k: r["total_costs"] for k, r in rows.items()} == {"plan": 18 + 18 + 28 + 28, "long": 18 + 28 + 28 + 28, "short": 28 + 18 + 28 + 28, "average": 102}
    # a flip is long where the first byte of the hash of its seed and the entry's time is even
    times = [f"2026-11-0{d}T14:30:00Z" for d in (2, 3, 4, 5)]
    flips = [sum(a if hashlib.sha256(f"{seed}|{t}".encode()).digest()[0] % 2 == 0 else b for t, a, b in zip(times, long, short)) for seed in range(1, 201)]
    assert got["flips"]["net_pnl"] == flips and got["flips"]["as_good_or_better"] == sum(x >= 2338 for x in flips) > 0
    assert abs(sum(flips) / 200 - 923) < 3 * np.std(flips) / 200 ** 0.5
    for seed in (1, 2, 3):  # and it is what the same backtest makes with a random side and that seed
        assert save({**plan, "direction": "random", "seed": seed})["figures"]["net_pnl"] == flips[seed - 1]
    assert got["lead"] == "On the same 4 entries, your plan made $2,338, always long $1,918, always short -$72, and a coin flip makes $923 on average."
    assert web.result_page(rec["result_id"])["same_entries"] == {"can": True, "why": None}


def test_with_one_trade_at_a_time_both_sides_still_take_the_plans_own_entries(kept_results):
    m, _, save = kept_results
    FuturesStore(m).write_bars("import", "NQZ2026", "5m", walk(DAYS, minutes=5, seed=8, step=30), series_kind="contract", adjustment="none", source_stamp="start")
    plan = backtest(entry={"type": "every", "minutes": 30, "window": "rth"}, exits={"stop": 20, "targets": [{"distance": 40}], "flat_at": "15:00"})
    long, short = save(plan), save({**plan, "direction": "short"})
    assert long["entries"]["skipped"]["after_flat"] == 2 * len(DAYS)  # those due at 15:00 and 15:30 are nobody's entries
    mine, other = ({t["entry_time"] for t in r["_trades"]} for r in (long, short))
    assert mine != other and len(mine) != len(other)  # two runs of the rule trade at other moments
    for rec, own in ((long, "long"), (short, "short")):
        got = sides.of(rec, FuturesStore(m))
        rows = {r["key"]: r for r in got["rows"]}
        assert got["entries"] == {r["trades"] for r in got["rows"]}.pop() == len(rec["_trades"])
        assert rows[own]["net_pnl"] == rows["plan"]["net_pnl"] == round(rec["figures"]["net_pnl"], 2)
        assert got["words"][0] == f"Your plan is always {own}, so it has the same figures as that row."
    # an entry both runs took has one result on each side, whichever plan it is asked for
    both = {t["entry_time"]: t["pnl"] for t in short["_trades"] if t["entry_time"] in mine}
    node = T.FuturesBacktest.model_validate(long["plan"])
    frame, si, spec = FuturesStore(m).load_plan("NQ", node.series, 5, node.period)
    held = dict(zip([t["entry_time"] for t in long["_trades"]], sides._sides(node, sides._entries(long["_trades"]), frame, si, spec, None)[1]))
    assert len(both) > 20 and all(abs(held[t]["pnl"] - p) < 1e-9 for t, p in both.items())


def test_the_same_entries_carry_their_sizes_parts_and_reopened_positions(kept_results):
    """Contracts sized by risk, a target for part of them, and positions carried over a roll: the plan's own trades are found again to the cent."""
    m, _, save = kept_results
    fs = FuturesStore(m)
    for c, dates, seed in (("NQU2026", days("2026-08-24", "2026-09-18"), 4), ("NQZ2026", days("2026-08-24", "2026-09-30"), 5)):
        fs.write_bars("import", c, "5m", walk(dates, minutes=5, seed=seed, step=24), series_kind="contract", adjustment="none", source_stamp="start")
    plan = backtest(entry={"type": "at_time", "at": "11:00"}, direction="alternate", roll="reopen", account={"equity": 3_000_000},
                    exits={"stop": {"atr": 20, "atr_bars": 20}, "targets": [{"distance": 90, "fraction": 0.5}], "overnight": True, "max_minutes": 4000}, size={"risk_percent": 1.0})
    rec = save(plan)
    assert any(t["entry_reason"] == "roll_reopen" for t in rec["_trades"]) and len({t["contracts"] for t in rec["_trades"]}) > 2
    got = sides.of(rec, fs)
    rows = {r["key"]: r for r in got["rows"]}
    assert rows["plan"]["net_pnl"] == round(sum(t["pnl"] for t in rec["_trades"]), 2)
    assert got["entries"] == sum(t["entry_reason"] != "roll_reopen" for t in rec["_trades"]) < len(rec["_trades"])
    assert abs(rows["average"]["net_pnl"] - (rows["long"]["net_pnl"] + rows["short"]["net_pnl"]) / 2) < 0.011


def test_why_the_same_entries_cannot_be_compared_is_said_in_words(kept_results):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from strata.api.futures_api import router
    app = FastAPI()
    app.include_router(router)
    ask = TestClient(app)
    m, _, save = kept_results
    fs = FuturesStore(m)
    fs.write_bars("import", "NQZ2026", "5m", walk(DAYS, minutes=5, seed=8, step=30), series_kind="contract", adjustment="none", source_stamp="start")

    def why(rec: dict) -> str:
        got = ask.get(f"/api/futures/results/{rec['result_id']}/same-entries")
        assert got.status_code == 200 and got.json()["given"] is False and set(got.json()) == {"given", "why"}
        return got.json()["why"]
    good = save(backtest())
    assert ask.get(f"/api/futures/results/{good['result_id']}/same-entries").json()["given"] is True
    limit = save(backtest(account={"daily_loss_limit": 500}))
    assert "daily loss limit" in why(limit) and ask.get(f"/api/futures/results/{limit['result_id']}").json()["same_entries"] == {"can": False, "why": why(limit)}
    assert why(save(study({"type": "sessions", "windows": ["rth"]}))) == "This is a study: it has no trades, so there is no side to compare."
    assert why(save(backtest(entry={"type": "on_move", "move": 5000, "within_minutes": 15, "window": "rth"}))) == "This backtest made no trade, so there are no entries to compare."
    # dates stored later do not matter; other bars on its own dates do
    put(fs, "import", "NQZ2026", days("2026-11-16", "2026-11-18"))
    assert ask.get(f"/api/futures/results/{good['result_id']}/same-entries").json()["given"] is True
    put(fs, "import", "NQZ2026", DAYS[2:4])
    assert "Run it again" in why(good)
    assert ask.get("/api/futures/results/000000000000/same-entries").status_code == 404


# ----------------------------------------------------------------------------- futures results side by side
def test_two_futures_backtests_are_compared_by_trade_date_with_all_their_costs(kept_results):
    """The dates of the case worked out by hand above. A is long on all four: 1592, -818, -28, 1172. B is short on the Monday and the Wednesday: -818, -28."""
    from strata.plan import compare, sidebyside
    m, _, save = kept_results
    FuturesStore(m).write_bars("import", "NQZ2026", "5m", four_dates(), series_kind="contract", adjustment="none", source_stamp="start")
    plan = backtest(size={"contracts": 2}, costs={"commission_per_side": 2.0, "slippage_ticks": 1})
    a, b = save(plan, "long every day"), save({**plan, "direction": "short", "weekdays": ["mon", "wed"]}, "short on two days")
    v = compare.view([a, b])
    x, y = a["result_id"], b["result_id"]
    full, both = v["scopes"]["full"], v["scopes"]["common"]
    assert (full["sessions"], full["first"], full["last"]) == (4, "2026-11-02", "2026-11-05") and [i["sessions"] for i in v["items"]] == [4, 2]
    assert (full["items"][x]["net"], full["items"][x]["costs"], full["items"][x]["before_costs"]) == (1918, 102, 2020)
    assert (full["items"][y]["net"], full["items"][y]["costs"], full["items"][y]["before_costs"]) == (-846, 56, -790)
    assert both["sessions"] == 2 and (both["items"][x]["net"], both["items"][y]["net"]) == (1592 - 28, -846)
    assert v["pairs"][0]["n"] == 2 and v["pairs"][0]["mean_difference"] == ((1592 + 818) + (-28 + 28)) / 2
    assert v["items"][0]["what"].startswith("Buy at 09:30") and v["items"][0]["costs_setting"]["commission_per_contract"] == 2.0 and v["items"][0]["costs_setting"]["slippage_ticks"] == 1
    assert v["sets"]["strategies"][0]["what"] == "Different rules at the same costs ($2.00 a contract a side and 1 tick of slippage)." and v["cost_grid"] is None
    assert v["items"][0]["recost"]["ok"] is False and "new run" in v["items"][0]["recost"]["why"]
    assert any("begins at 18:00 New York time the evening before" in n for n in v["notes"])
    # over every date both were tested on: nothing made on a date a plan chose to stay out
    e = sidebyside.page([compare.as_compared(r) for r in (a, b)])["pairs"][0]["every"]
    assert (e["days"], e["total_difference"], e["left_out"], e["both"], e["a_only"]) == (4, 1918 + 846, 0, 2, 2)
    # the assumed commission is said as it was charged
    assumed = save({**plan, "costs": {}})
    assert compare.costs_setting(assumed)["commission_per_contract"] == NQ.commission_per_side
    with pytest.raises(ValueError, match="cannot be set side by side"):
        compare.view([a, {**b, "result_id": "ffffffffffff", "asset_class": None}])
    # the assistant's comparison says the same, with each one's side and costs
    said = tools.compare([a, b])
    assert [(i["direction"], i["net_pnl"], i["total_costs"], i["on_common_dates"]) for i in said["items"]] == [
        ("long", 1918, 102, {"trades": 2, "net_pnl": 1564}), ("short", -846, 56, {"trades": 2, "net_pnl": -846})]
    assert said["common_trade_dates"] == 2 and said["pairs"][0]["mean_difference"] == 1205 and "the 2 sessions both traded" in said["pairs"][0]["verdict"]


def test_a_date_on_which_a_futures_plan_could_not_trade_is_left_out_of_the_comparison_and_counted(kept_results):
    from strata.plan import compare, sidebyside
    m, _, save = kept_results
    f = four_dates()
    gone = datetime(2026, 11, 3, 10, 0, tzinfo=NY).astimezone(timezone.utc)  # no bars from 10:00 to 10:30 on the second date
    f = f.filter(~pl.col("ts").is_between(gone, gone + timedelta(minutes=25)))
    FuturesStore(m).write_bars("import", "NQZ2026", "5m", f, series_kind="contract", adjustment="none", source_stamp="start")
    plan = backtest(size={"contracts": 2}, costs={"commission_per_side": 2.0, "slippage_ticks": 1})
    a, b = save(plan, "at 09:30"), save({**plan, "entry": at("10:00")}, "at 10:00")
    assert b["skipped_dates"] == {"no_bar": ["2026-11-03"]} and [t["trade_date"] for t in b["_trades"]] == ["2026-11-02", "2026-11-04", "2026-11-05"]
    page = sidebyside.page([compare.as_compared(r) for r in (a, b)])
    e = page["pairs"][0]["every"]
    assert (e["days"], e["left_out"]) == (3, 1) and page["items"][1]["could_not"] == {"count": 1, "reasons": [{"words": "no bar near the time", "count": 1}]}
    # at 10:00 the price is where it stays: each trade there costs two ticks, 20 dollars, and 8 of commission
    assert e["total_difference"] == (1592 + 28) + (-28 + 28) + (1172 + 28)
    # a record made before the dates were kept says how many, not when, so only the dates both traded are compared
    old = {k: v for k, v in b.items() if k != "skipped_dates"}
    assert sidebyside.page([compare.as_compared(r) for r in (a, old)])["pairs"][0]["every"] is None


def test_a_futures_trade_held_overnight_counts_on_the_date_it_was_entered(kept_results):
    from strata.plan import compare
    m, _, save = kept_results
    FuturesStore(m).write_bars("import", "NQZ2026", "5m", four_dates(), series_kind="contract", adjustment="none", source_stamp="start")
    held = backtest(entry=at("16:00"), exits={"overnight": True, "max_minutes": 180}, weekdays=["mon", "tue"])  # out at 20:00 New York, on the next trade date
    a, b = save(held, "held"), save({**held, "direction": "short"}, "held short")
    assert [(t["entry_trade_date"], t["trade_date"]) for t in a["_trades"]] == [("2026-11-02", "2026-11-03"), ("2026-11-03", "2026-11-04")]
    v = compare.view([a, b])
    assert [d for d, _ in v["scopes"]["full"]["items"][a["result_id"]]["equity"]] == ["2026-11-02", "2026-11-03"]
    assert v["pairs"][0]["lag"] == 0  # each was closed before the next one was opened
    assert any("held past the session" in n for n in v["notes"])
    longer = {**held, "entry": at("10:00"), "exits": {"overnight": True, "max_minutes": 1500}, "account": {"max_open_trades": 2}}  # to 11:00 the next day
    v = compare.view([save(longer, "longer"), save({**longer, "direction": "short"}, "longer short")])
    assert v["pairs"][0]["n"] == 2 and v["pairs"][0]["lag"] == 1  # the first was open when the second was opened, so the two dates share a move


# ----------------------------------------------------------------------------- the page: what can be asked, the day chart, the weekday
@pytest.fixture
def page_of(kept_results):
    from strata.futures import web
    web._quality_cache.clear()
    return web, kept_results[0], kept_results[2]


def test_a_continuous_intraday_file_can_be_asked_about(page_of):
    web, m, _ = page_of
    assert any("no intraday bars of a futures contract are stored" in x for x in web.overview()["cannot"])
    dates = days("2026-06-01", "2026-11-13")
    FuturesStore(m).write_bars("import", "NQ.c.mine", "15m", flat_bars(dates, 15), series_kind="provider_continuous", adjustment="none", source_stamp="start")
    o = web.overview()
    assert o["longest_front_trade_dates"] == len(dates) == 120
    assert o["can"][0].startswith("intraday studies and bar-based backtests of NQ over") and "NQ.c.mine, 120 trade dates from 2026-06-01 to 2026-11-13" in o["can"][0]
    assert not any("any intraday question yet" in x for x in o["cannot"]) and next(i for i in o["instruments"] if i["root"] == "NQ")["own_bars_stored"] is True
    assert [(r["root"], r["series_id"], r["bar_minutes"], r["trade_dates"]) for r in o["plans_read"]] == [("MNQ", "NQ.c.mine", [15, 30, 60], 120), ("NQ", "NQ.c.mine", [15, 30, 60], 120)]
    got = accepted(backtest(symbol="MNQ", bar_minutes=30), m)  # and what the page offers is what a plan gets
    assert got["valid"] is True and "NQ.c.mine" in got["reading"]


def test_the_page_opens_when_every_bar_is_from_before_its_contract_was_the_front_month(page_of):
    web, m, _ = page_of
    put(FuturesStore(m), "import", "NQH2027", days("2026-10-05", "2026-10-30"))  # the front month from 10 December 2026, 20 trade dates later
    o = web.overview()
    row = next(r for r in o["plans_read"] if r["root"] == "NQ")
    assert (row["series_id"], row["trade_dates"], row["first"], row["last"], row["start_needed"]) == ("NQH2027", 20, "2026-10-05", "2026-10-30", True)
    assert o["longest_front_trade_dates"] == 0 and "when the question names its first trade date" in o["can"][0] and "NQH2027, 20 trade dates from 2026-10-05 to 2026-10-30" in o["can"][0]
    # and so it is: without a first trade date the plan is refused, with the one offered it reads what the page says
    assert "write the first trade date in `period`" in refused(backtest(), m)["period"]
    assert "trade dates 2026-10-05 to 2026-10-30" in accepted(backtest(period={"start": row["first"]}), m)["reading"]
    # once a contract holds bars from its own front month, those are what a plan reads
    put(FuturesStore(m), "import", "NQZ2026", days("2026-10-05", "2026-10-09"))
    row = next(r for r in web.overview()["plans_read"] if r["root"] == "NQ")
    assert (row["series_id"], row["trade_dates"], row["start_needed"]) == ("NQZ2026", 5, False)


def test_a_micro_the_user_adds_is_offered_at_once(page_of):
    from dataclasses import replace

    from strata.futures import specs
    web, m, _ = page_of
    put(FuturesStore(m), "import", "NQZ2026", DAYS)
    assert [r["root"] for r in web.overview()["plans_read"]] == ["MNQ", "NQ"]
    specs.save_user_spec(m, replace(NQ, root="XNQ", name="A tenth of a micro", multiplier=0.2, mini="NQ"))  # no bar is stored for it
    assert [r["root"] for r in web.overview()["plans_read"]] == ["MNQ", "NQ", "XNQ"]


def test_the_page_offers_the_dates_a_plan_reads_when_contracts_are_joined(page_of):
    web, m, _ = page_of
    fs = FuturesStore(m)
    put(fs, "import", "NQU2026", days("2026-07-01", "2026-09-18"))
    put(fs, "import", "NQZ2026", days("2026-09-01", "2026-11-13"))
    fs.write_bars("import", "NQZ2026", "1m", flat_bars(days("2026-11-02", "2026-11-13"), 1), series_kind="contract", adjustment="none", source_stamp="start")
    rows = {r["bar_minutes"][0]: r for r in web.overview()["plans_read"] if r["root"] == "NQ"}
    whole = days("2026-07-01", "2026-11-13")
    assert (rows[1]["series_id"], rows[1]["bar_minutes"], rows[1]["trade_dates"]) == ("NQZ2026", [1, 2, 3], 10)
    assert (rows[5]["series_id"], rows[5]["contracts"], rows[5]["bar_minutes"]) == ("NQ.b", ["NQU2026", "NQZ2026"], [5, 10, 15, 30, 60])
    assert (rows[5]["first"], rows[5]["last"], rows[5]["trade_dates"]) == ("2026-07-01", "2026-11-13", len(whole))
    assert web.overview()["longest_front_trade_dates"] == len(whole)


def test_the_day_chart_shows_the_contract_the_result_was_read_from(page_of):
    """Two sources hold the same contracts at other prices, and the roll comes earlier than by the default rule: the chart follows the result."""
    web, m, save = page_of
    fs = FuturesStore(m)
    for source, price in (("import", 21000.0), ("cnbc", 23000.0)):
        put(fs, source, "NQU2026", days("2026-08-24", "2026-09-18"), price=price)
        put(fs, source, "NQZ2026", days("2026-08-24", "2026-09-30"), price=price + 200)
    rec = save(backtest(series={"provider": "cnbc", "roll": {"type": "calendar", "days": 14}}))
    assert rec["series"]["id"] == "NQ.b" and {t["contract"] for t in rec["_trades"]} == {"NQU2026", "NQZ2026"}
    for d, contract, price in (("2026-09-03", "NQU2026", 23000.0), ("2026-09-04", "NQZ2026", 23200.0)):  # 14 days before 18 September is the 4th
        assert next(t["contract"] for t in rec["_trades"] if t["trade_date"] == d) == contract
        got = web.bars(rec["result_id"], d)
        assert got["bars"][0][1] == price and len(got["bars"]) == 23 * 12
    assert len(web.bars(rec["result_id"], "2026-09-04", 60)["bars"]) == 23


def test_the_page_carries_what_a_plan_does_otherwise_than_it_reads_and_the_dates_it_could_not_trade(page_of):
    web, m, save = page_of
    put(FuturesStore(m), "import", "NQZ2026", DAYS, stop_at={DAYS[3]: time(13)})
    rec = save(backtest(entry={"type": "every", "minutes": 30, "window": "rth"}, exits={"stop": 20, "flat_at": "14:00"}))
    page = web.result_page(rec["result_id"])
    assert page["cautions"] == ["Entries from 14:00 New York time on are not made: the flat time is 14:00 New York time."] and page["cautions"][0] in page["reading"]
    assert page["skipped_dates"]["no_bar"] == ["2026-11-05"] and page["entries"]["skipped"]["no_bar"] >= 2  # at 13:00 and 13:30 its bars had ended


def test_a_trade_held_overnight_belongs_to_the_weekday_it_was_entered_on(page_of):
    web, m, save = page_of
    put(FuturesStore(m), "import", "NQZ2026", days("2026-11-02", "2026-11-20"))
    rec = save(backtest(entry=at("15:00"), weekdays=["mon"], exits={"overnight": True, "max_minutes": 1200}))
    assert {date.fromisoformat(t["trade_date"]).strftime("%a") for t in rec["_trades"]} == {"Tue"}  # out at 12:00 the next day
    shown = web.result_page(rec["result_id"])
    assert [(g["group"], g["trades"]) for g in shown["by_weekday"]] == [("mon", 3)] and shown["trades"][0]["entry_trade_date"] == "2026-11-02"


# ----------------------------------------------------------------------------- a run changed from a result keeps its link (the shared toolkit)
def leaves(x, at: str = "") -> dict:
    """Every number, word and date of a plan by its place in it."""
    if isinstance(x, dict):
        return {k: v for key, y in x.items() for k, v in leaves(y, f"{at}.{key}".strip(".")).items()}
    return {k: v for i, y in enumerate(x) for k, v in leaves(y, f"{at}.{i}").items()} if isinstance(x, list) else {at: x}


@pytest.fixture
def pages(api):  # noqa: F811
    """The application over a store of its own, with the futures bars of DAYS: (run a plan as a page does, a result as its page reads it)."""
    put(FuturesStore(MarketStore()), "import", "NQZ2026", DAYS)

    def run(plan: dict, **extra) -> dict:
        r = api.post("/api/plan/run", json={"plan": plan, "question": "Synthetic question", **extra})
        assert r.status_code == 200, r.text
        return r.json()
    return run, lambda rid: api.get(f"/api/lib/results/{rid}").json()


def test_a_futures_result_changed_and_run_again_keeps_the_link_and_only_the_change(pages):
    run, page = pages
    first = run(backtest())["result_id"]
    plan = page(first)["plan"]
    plan["exits"]["stop"]["points"] = 30.0  # the stored plan with one number changed, as "Change and run again" sends it
    second = run(plan, run_again_from=first)
    assert second["result_id"] != first and "reused" not in second and "not_linked" not in second
    assert page(second["result_id"])["neighbours"]["run_again_from"]["ref"] == f"result:{first}"
    assert [e["ref"] for e in page(first)["neighbours"]["run_again_as"]] == [f"result:{second['result_id']}"]
    # what was changed is read from the two stored plans, as for an options plan: the stop, and nothing the run filled in by itself
    was, now = leaves(page(first)["plan"]), leaves(page(second["result_id"])["plan"])
    assert {k: (was.get(k), now.get(k)) for k in was.keys() | now.keys() if was.get(k) != now.get(k)} == {"exits.stop.points": (20.0, 30.0)}
    # asked once more: the stored result, no copy beside it; and the plan run unchanged is the first result itself
    assert run(plan, run_again_from=first)["result_id"] == second["result_id"]
    assert run(page(first)["plan"], run_again_from=first)["result_id"] == first
    assert [e["ref"] for e in page(first)["neighbours"]["run_again_as"]] == [f"result:{second['result_id']}"]


def test_a_futures_study_keeps_its_link_and_a_result_of_another_kind_is_not_named(pages):
    from tests.test_v11_plan_api import PLAN
    run, page = pages
    opening = {"type": "opening_range", "start": "09:30", "minutes": 30, "until": "16:00"}
    first = run(study(opening))["result_id"]
    second = run(study({**opening, "minutes": 60}), run_again_from=first)
    assert page(second["result_id"])["neighbours"]["run_again_from"]["ref"] == f"result:{first}"
    # a link is stored for good: a futures plan is never said to come from a result of another kind, nor an options plan from a futures result
    options = run(PLAN)["result_id"]
    for p, source, words in ((backtest(), first, "is a futures study, not a futures backtest"), (study({**opening, "minutes": 90}), options, "is a study, not a futures study"),
                                ({**PLAN, "where": []}, first, "is a futures study, not a study")):
        got = run(p, run_again_from=source)
        assert words in got["not_linked"] and page(got["result_id"])["neighbours"]["run_again_from"] is None


def test_the_comparison_page_reads_futures_results_by_their_trade_dates(kept_results):
    """The four dates worked out by hand above, one plan long and one short: 1592, -818, -28, 1172 and -818, 1592, -28, -818."""
    from strata.plan import library
    m, _, save = kept_results
    FuturesStore(m).write_bars("import", "NQZ2026", "5m", four_dates(), series_kind="contract", adjustment="none", source_stamp="start")
    plan = backtest(size={"contracts": 2}, costs={"commission_per_side": 2.0, "slippage_ticks": 1})
    a, b = (save({**plan, "direction": side})["result_id"] for side in ("long", "short"))
    v = library.compare_view([a, b], calendar=lambda sym: [str(d)[:10] for d in m.read_daily(sym)["date"].to_list()])  # as the page's route asks it
    assert {i["id"]: (i["net"], i["trades"], i["tested"]["sessions"]) for i in v["items"]} == {a: (1918, 4, 4), b: (-72, 4, 4)}
    assert v["days"]["dates"] == [str(d) for d in DAYS[:4]] and v["days"]["pnl"] == {a: [1592, -818, -28, 1172], b: [-818, 1592, -28, -818]}
    every = v["pairs"][0]["every"]
    assert (every["days"], every["both"], every["left_out"], every["mean_difference"]) == (4, 4, 0, (2410 - 2410 + 0 + 1990) / 4)


def test_a_result_whose_bars_were_replaced_says_so_in_the_library_and_to_the_assistant(kept_results):
    from strata.plan import affected, library
    from strata.plan.toolkit import Toolkit
    m, folder, _ = kept_results
    put(FuturesStore(m), "import", "NQZ2026", DAYS)
    kit = Toolkit(store=m, results=folder, db_path=folder / "none.db", runs_dir=folder / "runs")
    rid = kit.call("run_backtest", {"plan": backtest()})["result_id"]
    told = lambda: (affected.clear(), library.stale_of(rid), kit.call("get_result", {"result_id": rid})["stale"], kit.call("list_research", {"kind": "result"})["items"][0]["stale"])[1:]  # noqa: E731
    assert told() == (None, None, None)
    put(FuturesStore(m), "import", "NQZ2026", DAYS[2:4], price=20500.0)
    words = "The stored bars of NQZ2026 in November 2026 are not what they were when this was calculated."  # its page names the trade dates (`bars_since`)
    for got in told():
        assert got["level"] == "data" and got["reasons"] == [words] and got["can_rerun"] is True and got["engine"] == got["current"]
    put(FuturesStore(m), "import", "NQZ2026", DAYS[2:4])  # the bars it read are stored again
    assert told() == (None, None, None)


def test_how_often_a_session_turns_against_the_one_before_it_is_counted_from_the_studys_own_days():
    from strata.futures import words

    def rec(moves: dict[str, list], windows=None):
        rows = [{"trade_date": f"2026-10-{i + 1:02d}", "window": w, "change_points": c} for w, cs in moves.items() for i, c in enumerate(cs) if c is not None]
        figures = {w: {"dates": sum(c is not None for c in cs), "mean_range_points": 100 + i, "up_days_percent": 50.0} for i, (w, cs) in enumerate(moves.items())}
        return {"kind": "study", "status": "confirmed", "symbol": "NQ", "plan": {"measure": {"type": "sessions", "windows": windows or list(moves)}}, "figures": figures, "_rows": rows}
    # five days: against, with, against, one that ended where it began (says nothing), and one without London
    few = rec({"asia": [5, 5, -3, 0, 7], "london": [-1, 2, 4, 6, None]})
    assert words.turns(few) == [{"before": "asia", "session": "london", "against": 2, "days": 3, "percent": 100 * 2 / 3, "range": None}]
    assert words.conclusion(few)["second"] == "London went against Asia on 2 of 3 days (66.7%)."           # too few days to hold it against a coin
    # the order is the trading day's, whichever was asked for first, and a range of the whole day is no session of its own
    many = rec({"rth": [1] * 20, "london": [1, -1] * 10, "asia": [1] * 20})
    assert [(t["before"], t["session"], t["against"], t["days"]) for t in words.turns(many)] == [("asia", "london", 10, 20)]
    two = rec({"london": [1, -1] * 10, "asia": [1] * 20})
    assert words.conclusion(two)["second"] == "London went against Asia on 10 of 20 days (50.0%), about as often as a coin would."
    assert words.conclusion(rec({"asia": [1] * 20, "london": [-1] * 18 + [1] * 2}))["second"] == "London went against Asia on 18 of 20 days (90.0%), more often than a coin would."
    # more than two: each against the one before it, in the chart; the sentence stays with how often each ended higher
    four = rec({"asia": [1] * 20, "london": [-1] * 20, "ny_morning": [-1] * 20, "ny_afternoon": [1] * 20})
    assert [(t["session"], t["against"]) for t in words.turns(four)] == [("london", 20), ("ny_morning", 0), ("ny_afternoon", 20)]
    assert words.conclusion(four)["second"].startswith("It ended higher than it began on ")
    assert words.turns({**few, "status": "withheld"}) == [] and words.turns({**few, "_rows": None}) == []


def test_without_a_likely_range_nothing_is_said_to_happen_more_often_than_chance():
    from strata.futures import words
    levels = {"type": "level_break", "of": "asia", "side": "high", "watch": {"start": "03:00", "end": "16:00"}, "continuation": {"points": 50.0}, "reversal_to": "opposite_extreme"}
    group = {"continuation_first": 6, "reversal_first": 2, "broken": 8, "broken_percent": 80.0, "continuation_percent": 75.0, "both_in_one_bar": 0, "undecided_in_break_bar": 0}
    rec = {"kind": "study", "status": "confirmed", "symbol": "NQ", "plan": study(levels), "figures": {"all": group}, "baseline": {"driftless_continuation_percent": 65.5}}
    few, enough = words.conclusion({**rec, "intervals": {"continuation_percent": None}}), words.conclusion({**rec, "intervals": {"continuation_percent": [66.0, 84.0]}})
    assert few["lead"].endswith("6 times in 8 (75.0%).") and few["why"] == words.NOT_SAID and "65.5%" in few["second"]
    assert enough["lead"].endswith("6 times in 8 (75.0%), more often than a price without any drift would do it.") and enough["why"] is None


# ----------------------------------------------------------------------------- what a result stored before V14 is told
LEVELS = {"type": "level_break", "of": "asia", "side": "high", "watch": {"start": "03:00", "end": "16:00"}, "continuation": {"points": 50.0}, "reversal_to": "opposite_extreme"}
PATHS = {"type": "first_passage", "entries": {"type": "every", "minutes": 30, "window": "rth"}, "target": {"points": 50.0}, "stop": {"points": 25.0}, "side": "long"}


def older(p: dict, engine: str = "7.2.4", **kw) -> dict:
    """What the corrections are told from in a record as V13 stored it: ten trade dates of one contract, nothing out of the ordinary unless given."""
    return {"kind": "study" if p["kind"] == "futures_study" else "backtest", "asset_class": "future", "engine_version": engine, "status": "confirmed", "symbol": p["symbol"], "plan": p,
            "period": {"first": "2026-11-02", "last": "2026-11-13"}, "series": {"id": "NQZ2026", "kind": "contract"}, "quality": {"short_sessions": 0}, "intervals": {}, **kw}


def entered(*times: str) -> dict:
    return {"_trades": [{"entry_time": t, "trade_date": t[:10], "exit_reason": "stop"} for t in times]}


REFUSED = "Strata now refuses this plan before it runs, because it cannot happen as written. "
TOLD = {
    # in November noon in New York is 17:00 UTC: the bar entered at 16:55 still ends by the flat time, the one entered at 17:00 does not
    "nothing of it changed": (older(backtest(), **entered("2026-11-02T14:30:00Z")), None),
    "an entry in the daily halt": (older(backtest(entry={"type": "at_time", "at": "17:30"}, exits={"stop": 20, "overnight": True})), REFUSED + "17:30 New York time is in the daily halt"),
    "an entry at the flat time": (older(backtest(entry={"type": "at_time", "at": "16:00"})), REFUSED + "The entry at 16:00 New York time leaves no bar before 16:00 New York time."),
    "two halves of one contract": (older(backtest(exits={"stop": 20, "targets": [{"distance": 10, "fraction": 0.5}, {"distance": 40, "fraction": 0.5}]})), REFUSED + "50% of 1 contract is less than"),
    "entries closer than the bars": (older(study({**PATHS, "entries": {"type": "every", "minutes": 1, "window": "rth"}})), REFUSED + "The time between two entries, 1 minute, is shorter than one 5-minute bar"),
    "a trade entered after its flat time": (older(backtest(entry={"type": "every", "minutes": 30, "window": "rth"}, exits={"stop": 20, "flat_at": "12:00"}), **entered("2026-11-02T14:30:00Z", "2026-11-03T17:00:00Z")),
                                            "Some of its trades were entered at or after its own flat time"),
    "every trade entered before it": (older(backtest(entry={"type": "every", "minutes": 5, "window": "rth"}, exits={"stop": 20, "flat_at": "12:00"}), **entered("2026-11-02T14:30:00Z", "2026-11-03T16:55:00Z")), None),
    "a trade held overnight": (older(backtest(entry={"type": "at_time", "at": "15:00"}, exits={"stop": 20, "flat_at": "12:00", "overnight": True}), **entered("2026-11-02T20:00:00Z")), None),
    "bars settled by finer ones": (older(backtest(), ambiguous={"bars": 1, "trades": 1, "resolved_with_finer_bars": 3}), "May be affected: finer bars now settle"),
    "an entry on a break": (older(backtest(entry={"type": "on_break", "of": "asia", "side": "high", "watch": "rth"}), **entered("2026-11-02T14:35:00Z")), "May be affected: a signal is now filled only when"),
    "an entry on a break that never came": (older(backtest(entry={"type": "on_break", "of": "asia", "side": "high", "watch": "rth"})), None),
    "contracts added later": (older(backtest(adds=[{"after": 10, "contracts": 1}]), **entered("2026-11-02T14:30:00Z")), "May be affected: a signal is now filled only when"),
    "a likely range": (older(backtest(), intervals={"net_pnl": [-900.0, 700.0]}, figures={"trades": 30}), "Its likely range came from a rule that was too narrow"),
    "a likely range of a few trades": (older(backtest(), intervals={"net_pnl": [-900.0, 700.0]}, figures={"trades": 9}), "Its trades came on fewer than ten trading days"),
    "a likely range of a study": (older(study({"type": "sessions", "windows": [{"session": "rth"}]}), intervals={"range:rth": [40.0, 60.0]}), "Its likely range came from a rule that was too narrow"),
    "a likely range of no trades": (older(backtest(), intervals={"net_pnl": [0.0, 0.0]}, status="empty"), None),
    "no likely range": (older(study({"type": "relationship", "other": "ES", "window": "rth"}), intervals={"correlation": None}), None),
    "an undecided bar of joined contracts": (older(backtest(), series={"id": "NQ.b", "kind": "built_continuous"}, ambiguous={"bars": 2, "trades": 2, "resolved_with_finer_bars": 0}),
                                             "May be affected: bars of a series joined from contracts"),
    "an undecided bar of one contract": (older(backtest(), ambiguous={"bars": 2, "trades": 2, "resolved_with_finer_bars": 0}), None),
    "breaks left undecided": (older(study(LEVELS), figures={"all": {"broken": 9, "undecided_in_break_bar": 2, "both_in_one_bar": 0}}), "May be affected: a bar that broke a level"),
    "breaks left undecided at one minute": (older(study(LEVELS, bar_minutes=1), figures={"all": {"broken": 9, "undecided_in_break_bar": 2, "both_in_one_bar": 0}}), None),
    "every break decided": (older(study(LEVELS), figures={"all": {"broken": 9, "undecided_in_break_bar": 0, "both_in_one_bar": 0}}), None),
    "paths undecided on a date that ends early": (older(study(PATHS), quality={"short_sessions": 1}, figures={"all": {"neither": 2}}),
                                                  "May be affected: an entry that had reached neither level when its trade date's bars ended early"),
    "paths all decided on a date that ends early": (older(study(PATHS), quality={"short_sessions": 1}, figures={"all": {"neither": 0}}), None),
    "how far it goes on a date that ends early": (older(study({"type": "excursion", "entries": PATHS["entries"]}), quality={"short_sessions": 1}),
                                                  "May be affected: a path on a trade date whose bars end before the path does"),
    "ranges on a date that ends early": (older(study({"type": "sessions", "windows": ["rth"]}), quality={"short_sessions": 1}), None),
}


@pytest.mark.parametrize("case_", TOLD)
def test_an_older_futures_result_is_told_which_corrections_can_change_it(case_, monkeypatch):
    from strata.plan import affected
    monkeypatch.setattr(affected, "current", lambda: "7.3.0")
    rec, start = TOLD[case_]
    said = affected.engine_reasons(rec)
    assert said[0] == "It was calculated by engine 7.2.4; the current engine is 7.3.0."
    assert len(said) == (1 if start is None else 2) and (start is None or said[1].startswith(start)), said
    assert affected.engine_reasons({**rec, "engine_version": "7.3.0"}) == []
