"""V14 futures: what a plan can never do is refused before it runs; one choice of prices for the check and the run; a bar is settled only by
finer bars that hold what happened; a signal is not filled hours later; short samples have wide intervals; what an import stores; the same
entries taken long, short and by a coin; what a stored result says when its bars have changed. Every bar here is SYNTHETIC: made in the test,
never a market price. A figure is compared with a value worked out by hand or by separate code in the test."""
from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import polars as pl
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from strata.data.store import MarketStore
from strata.futures import engine, tools
from strata.futures import types as T
from strata.futures.store import FuturesStore
from tests.test_v13_futures_engine_agree import case, check
from tests.test_v13_futures_engine_cases import bars, confirmed, info, only_trade, plan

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
    assert "two or more of NQ that follow each other" in " ".join(refused(backtest(series={"roll": {"type": "calendar"}}), m).values())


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
        accepted(backtest(entry=at(clock), exits={"stop": 20, "flat_at": "16:00", "overnight": True}), store)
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
    assert "whole number of 5-minute bars" in refused(study(measure), store)[path]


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
        assert only_trade(out)["ambiguous"] and out["conservative"]["ambiguous"] == {"bars": 1, "trades": 1, "resolved_with_finer_bars": 0}
    # with every minute stored up to the one that reaches the target, the order is known: the minutes after it do not matter
    whole = bars([(100, 101, 99, 100), (100, 121, 99, 120)], start="09:35", minutes=1)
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
