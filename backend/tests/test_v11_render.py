"""The plain-English reading of a plan (`strata.plan.render`).

The reading is the product's main safety device: it is what the user (and the model) reads to see whether a request was
understood. Three laws are tested here.

1. Complete: every field that changes what is calculated is in the sentence. `test_every_field_is_said` takes every plan of
   a corpus (the guide's examples, the calculator check's plans, study plans written by independent writers from real
   requests, and backtest plans covering every leg, strike, expiration, exit, size and price form), changes each leaf field
   in turn to another valid value, and requires the sentence to change. A failure is a hole in the reading: the wording is
   fixed, never this test.
2. Exact: it says what is calculated ("at or above" is not "above"; 2x the credit is not a loss of 200% of it).
3. Plain: no field names, no JSON words, no "day -1".
"""
from __future__ import annotations

import copy
import json
import re
import typing
from datetime import date, timedelta
from pathlib import Path

import pytest
from pydantic import BaseModel, TypeAdapter, ValidationError

from strata.plan import guide, render as R, schema as S

TA = TypeAdapter(S.Plan)
CORPUS = json.loads((Path(__file__).parent / "data" / "v11_render_corpus.json").read_text())["plans"]
COV = {"daily_first": "1993-01-29", "daily_last": "2025-12-12", "minutes_first": "2016-01-04"}


def plan(d: dict):
    return TA.validate_python(d)


def say(d: dict, **kw) -> str:
    return R.sentence(plan(d), **kw)


# ----------------------------------------------------------------------------- the completeness law
def _literals() -> dict[str, set[str]]:
    """Every value a string field of the schema can take, by field name (alias included)."""
    out: dict[str, set[str]] = {}

    def lits(t) -> set[str]:
        if typing.get_origin(t) is typing.Literal:
            return {a for a in typing.get_args(t) if isinstance(a, str)}
        return set().union(*(lits(a) for a in typing.get_args(t))) if typing.get_args(t) else set()

    for obj in vars(S).values():
        if isinstance(obj, type) and issubclass(obj, BaseModel) and obj is not BaseModel:
            for name, f in obj.model_fields.items():
                found = lits(f.annotation)
                if found:
                    for key in {name, f.alias or name}:
                        out.setdefault(key, set()).update(found)
    return out


LITERALS = _literals()
CLOCKS = ["10:31", "09:45", "15:00"]
ZONES = ["America/Chicago", "Europe/London", S.NY]
WORDS = ["prev_close", "open", "close", "high", "prev_high", "gap_percent", "vix", "10:00", "open+30", "close-15"]


def _candidates(key: str, v, node: dict, root: dict) -> list:
    """Other values a leaf may take (the schema decides which of them are valid)."""
    if isinstance(v, bool):
        return [not v]
    if isinstance(v, (int, float)):
        xs = [v + 1, v - 1, v + 0.5, v * 2, -v, v / 2, v + 10, v * 1.1]
        return [x for x in dict.fromkeys(xs) if x != v]
    if not isinstance(v, str):
        return []
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
        d = date.fromisoformat(v)
        return [str(d + timedelta(days=1)), str(d - timedelta(days=1)), str(d + timedelta(days=366))]
    if key == "clock":
        return [c for c in CLOCKS if c != v]
    if key == "zone":
        return [z for z in ZONES if z != v]
    if key == "symbol":
        return [x for x in S.SYMBOLS if x != v]
    if key == "leg":
        ids = sorted({l["id"] for l in _legs(root)} - {v})
        return ids
    if key == "label":
        return [v + " x"]
    return sorted(LITERALS.get(key, set()) - {v}) + [w for w in WORDS if w != v]


def _legs(root: dict) -> list[dict]:
    return list(root.get("legs") or []) + [l for p in root.get("positions") or [] for l in p.get("legs") or []]


def _skip(path: tuple, key, node: dict, root: dict) -> bool:
    """Fields that by design do not change the calculation, or are shown elsewhere than in the sentence."""
    if "assumptions" in path or key == "kind":
        return True
    if isinstance(node, list):
        # a long list of dates is said by its count, its first and last date (and its label)
        return isinstance(key, int) and path[-2:-1] == ("dates",) and len(node) > R.DATES_LISTED and 0 < key < len(node) - 1
    if key == "id" and "legs" in [p for p in path if isinstance(p, str)]:
        return True  # a leg's name: only a handle other legs refer to it by
    if node.get("type") == "dates" and key == "label":
        return True  # what the dates are, in a few words: the dates themselves are said
    if key == "zone" and node.get("anchor") is not None:
        return True  # an anchor ("open", "close", "entry") has no zone
    if key == "reinvest" and not str((root.get("size") or {}).get("type", "")).endswith("percent"):
        return True  # only a percentage of the account depends on whether it is the account at each entry or at the start
    if path[:1] == ("measure",) and root.get("groups") and all(g.get("measure") for g in root["groups"]):
        return True  # not calculated: every group has its own measure
    return False


def _mutations(root: dict):
    """(where, changed plan) for each leaf of `root` changed to each other value, and each list with one element left out."""
    def walk(x, path):
        if isinstance(x, dict):
            for k, v in x.items():
                if _skip(path + (k,), k, x, root):
                    continue
                if isinstance(v, (dict, list)):
                    yield from walk(v, path + (k,))
                else:
                    for c in _candidates(k, v, x, root):
                        yield path + (k,), c
        elif isinstance(x, list):
            for i, v in enumerate(x):
                if len(x) >= 2:
                    yield path + (i,), "<remove>"
                if _skip(path + (i,), i, x, root):
                    continue
                if isinstance(v, (dict, list)):
                    yield from walk(v, path + (i,))
                else:
                    for c in _candidates(path[-1] if path else "", v, {}, root):
                        yield path + (i,), c

    for where, new in walk(root, ()):
        m = copy.deepcopy(root)
        cur = m
        for p in where[:-1]:
            cur = cur[p]
        if new == "<remove>":
            del cur[where[-1]]
        else:
            cur[where[-1]] = new
        yield where, m


def _full(p) -> dict:
    return p.model_dump(by_alias=True, exclude_none=True, mode="json")


FIRST = {"trading_days_left_in_month": 0, "trading_day_of_month": 1}  # the smallest value each count can take


def _canon(x):
    """A plan written the one way among those that calculate the same thing, for changes the schema cannot see are the same:
    a count compared at its smallest value ("at most 0 sessions left" is "the last session"), and the sign of a change (above
    zero in percent is above zero in points)."""
    if isinstance(x, list):
        return [_canon(v) for v in x]
    if not isinstance(x, dict):
        return x
    x = {k: _canon(v) for k, v in x.items()}
    if x.get("type") == "compare" and isinstance(x.get("right"), dict) and x["right"].get("type") == "number":
        left, op, n = x["left"], x["op"], x["right"]["value"]
        low = FIRST.get(left.get("field")) if left.get("type") == "calendar" else None
        if low is not None and ((op == "<=" and n == low) or (op == "<" and n == low + 1)):
            x = {**x, "op": "==", "right": {"type": "number", "value": float(low)}}
        if left.get("type") == "change" and n == 0:
            x = {**x, "left": {**left, "unit": "percent"}}
    return x


@pytest.mark.parametrize("item", CORPUS, ids=[c["key"] for c in CORPUS])
def test_every_field_is_said(item):
    base = plan(item["plan"])
    full = _full(base)
    before = R.sentence(base)
    holes, tried = [], 0
    for where, m in _mutations(full):
        try:
            changed = plan(m)
        except (ValidationError, ValueError, TypeError):
            continue
        if _canon(_full(changed)) == _canon(full):
            continue  # the same calculation written another way
        tried += 1
        if R.sentence(changed) == before:
            holes.append(f"{'.'.join(map(str, where))} -> {json.dumps(_get(m, where))[:80]}")
    assert tried >= 5
    assert not holes, f"{item['key']}: the reading did not change when these fields changed:\n  " + "\n  ".join(holes[:20]) + f"\nreading: {before}"


def _get(d, where):
    try:
        for p in where:
            d = d[p]
        return d
    except (KeyError, IndexError, TypeError):
        return "<removed>"


def test_the_corpus_covers_the_backtest_language():
    bts = [plan(c["plan"]) for c in CORPUS if c["plan"]["kind"] == "backtest"]
    assert len(bts) >= 12
    legs = [l for p in bts for pos in p.alternatives() for l in pos.legs]
    assert {type(l.strike).__name__ for l in legs} == {"AtmStrike", "DeltaStrike", "OtmStrike", "LegStrike", "FixedStrike", "PremiumStrike"}
    exp = legs and {k for l in legs for k in ("days", "sessions", "weekday", "date") if getattr(l.expiration, k) is not None}
    assert exp == {"days", "sessions", "weekday", "date"}
    assert {l.expiration.picked() for l in legs} == {"exact", "nearest", "at_least", "at_most"}
    rules = {k for p in bts for k in ("profit_target", "stop_loss", "underlying_up", "underlying_down", "time", "after_minutes") if getattr(p.exits, k) is not None}
    assert rules == {"profit_target", "stop_loss", "underlying_up", "underlying_down", "time", "after_minutes"}
    assert any(p.exits.hold_to_expiration for p in bts) and any(p.exits.on_expiration_day for p in bts) and any(p.exits.sessions_later for p in bts)
    forms = {(k, getattr(r, k) is not None) for p in bts for r in (p.exits.profit_target, p.exits.stop_loss) if r for k in ("percent", "multiple", "dollars")}
    assert {k for k, on in forms if on} == {"percent", "multiple", "dollars"}
    assert {p.size.type for p in bts} == {"contracts", "risk_dollars", "risk_percent", "premium_dollars", "premium_percent"}
    assert {p.prices for p in bts} == {"auto", "intraday", "end_of_day", "modeled"}
    assert any(p.positions for p in bts) and any(p.entry.trigger for p in bts) and any(p.shares for p in bts)


@pytest.mark.parametrize("item", CORPUS, ids=[c["key"] for c in CORPUS])
def test_the_reading_is_plain(item):
    p = plan(item["plan"])
    s = R.sentence(p, coverage=COV)
    text = re.sub(r"\[[^\]]*\]|\"[^\"]*\"|'[^']*'", "", s)  # labels the plan's writer chose are quoted or in brackets
    assert not re.search(r"\b[a-z]+_[a-z_]+\b", text), s
    assert not re.search(r"\bday -?\d|\bNone\b|\{|\}|\bnull\b|\btrue\b|\bfalse\b", text), s
    assert s.count("New York time") <= 1 + s.count(" time (") or "part of the day (New York time" in s, s
    for part in R.parts(p, coverage=COV):
        assert part["text"] and part["role"] in {"instrument", "period", "condition", "measure", "split", "group", "assumption",
                                                 "leg", "position", "entry", "exit", "size", "account", "costs", "prices"}
    assert R.conventions(p)


# ----------------------------------------------------------------------------- what was found wrong or unclear
UP = {"kind": "study", "symbol": "SPY", "measure": {"type": "statistics", "value": "day_change_percent"}}


def test_statistics_say_the_share_above_zero():
    assert "how often it is above, below and exactly at zero" in say(UP)


def test_a_plan_that_looks_inside_the_day_says_it_covers_only_sessions_with_minute_prices():
    noon = {"kind": "study", "symbol": "SPY", "where": [{"type": "compare", "left": {"type": "price", "at": "12:00"}, "op": "<", "right": "open"}],
            "measure": {"type": "count"}}
    assert say(noon).startswith("On SPY, over every stored session with one-minute prices, ")
    assert say(noon, coverage=COV).startswith("On SPY, over every stored session with one-minute prices (from 2016-01-04), ")
    assert "whole stored history" not in say(noon)
    assert say(UP, coverage=COV).startswith("On SPY, over the whole stored history (1993-01-29 to 2025-12-12)")
    since = say({**noon, "period": {"start": "2010-01-01"}}, coverage=COV)
    assert "since 2010 (one-minute prices start on 2016-01-04: any earlier session cannot be evaluated)" in since
    assert R.period(None) == "over the whole stored history" and R.period(None, COV, minutes=True).endswith("(from 2016-01-04)")


def test_new_york_time_is_said_once():
    p = {"kind": "study", "symbol": "SPY", "where": [{"type": "compare", "left": {"type": "price", "at": "10:30"}, "op": ">", "right": {"type": "price", "at": "10:00"}}],
         "measure": {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": {"type": "price", "at": "10:30"}}}}
    s = say(p)
    assert s.count("New York time") == 1 and "10:30 New York time" in s and "the price at 10:00 " not in s.split("New York time")[0][-3:]
    parts = R.parts(plan(p))
    assert all("New York time" in x["text"] for x in parts if x["role"] in ("condition", "measure"))  # each part read alone says it


def test_a_time_in_a_zone_whose_clocks_never_change_is_read_by_season_not_by_weeks():
    def at(clock, zone):
        return say({"kind": "study", "symbol": "SPY", "where": [{"type": "compare", "left": {"type": "price", "at": {"clock": clock, "zone": zone}}, "op": ">", "right": "open"}],
                    "measure": {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": "open"}}})
    s = at("10:00", "America/Phoenix")  # Arizona: three hours behind New York in summer, two in winter
    assert ("10:00 Phoenix time (13:00 New York time while New York is on daylight time, from the second Sunday of March to the first Sunday of "
            "November, and 12:00 the rest of the year: that zone's clocks do not change)") in s
    assert "weeks" not in s and "outside the regular session" not in s
    assert "05:00 Honolulu time (11:00 New York time while New York is on daylight time" in at("05:00", "Pacific/Honolulu")
    # a zone that changes its clocks on other dates than New York still reads by the weeks in which the two differ
    assert "15:00 London time (10:00 New York time; 11:00 in the weeks when the two zones' clocks differ)" in at("15:00", "Europe/London")
    assert "08:00 Los Angeles time (11:00 New York time)" in at("08:00", "America/Los_Angeles")
    # the dates said are New York's own: its daylight time starts on the second Sunday of March (the 8th to the 14th) and ends on
    # the first Sunday of November, in every year looked at
    from datetime import date, datetime, timedelta
    from zoneinfo import ZoneInfo
    ny = ZoneInfo("America/New_York")
    for year in range(2020, 2031):
        on = [d for d in (date(year, 1, 1) + timedelta(days=i) for i in range(366)) if d.year == year and datetime(d.year, d.month, d.day, 12, tzinfo=ny).dst()]
        second_sunday = next(d for d in (date(year, 3, 8) + timedelta(days=i) for i in range(7)) if d.weekday() == 6)
        first_sunday = next(d for d in (date(year, 11, 1) + timedelta(days=i) for i in range(7)) if d.weekday() == 6)
        assert on[0] == second_sunday and on[-1] == first_sunday - timedelta(days=1), year


def test_a_zone_is_read_by_weeks_only_when_the_other_time_lasts_weeks():
    """Found by the last review before the freeze: Sydney's seasons are the reverse of New York's, so one of its "other" New York
    times holds for four months, not for "the weeks when the clocks differ"; and Morocco's clocks move for a month in spring, which
    a look at January and July alone took for clocks that never change."""
    from datetime import date, datetime, timedelta
    from zoneinfo import ZoneInfo
    from strata.plan import render as R
    from strata.plan import schema as S

    def held(clock, zone, year):  # New York time -> days of that year, straight from the zone database
        hh, mm = (int(x) for x in clock.split(":"))
        out = {}
        for i in range(365):
            d = date(year, 1, 1) + timedelta(days=i)
            t = datetime(d.year, d.month, d.day, hh, mm, tzinfo=ZoneInfo(zone)).astimezone(ZoneInfo("America/New_York")).strftime("%H:%M")
            out[t] = out.get(t, 0) + 1
        return out

    s = R.at(S.At(clock="02:00", zone="Australia/Sydney"))
    assert s == "02:00 Sydney time (12:00, 10:00, or 11:00 New York time, depending on the date: the two zones' clocks do not move together)", s
    for year in (2024, 2025, 2026):
        h = held("02:00", "Australia/Sydney", year)
        assert set(h) == {"12:00", "10:00", "11:00"} and h["10:00"] > 100, (year, h)  # four months: not "weeks"
    s = R.at(S.At(clock="15:00", zone="Africa/Casablanca"))
    assert "that zone's clocks do not change" not in s and "depending on the date" in s and "11:00" in s, s
    # one year is not enough either: Kazakhstan moved its clocks once, on 1 March 2024, and Mexico stopped changing them in 2022.
    # Looked at in 2025 alone both are zones "whose clocks do not change", and a New York time of the earlier years went unsaid
    s = R.at(S.At(clock="21:00", zone="Asia/Almaty"))
    assert "do not change" not in s and all(t in s for t in ("10:00", "11:00", "12:00")) and "depending on the date" in s, s
    assert set(held("21:00", "Asia/Almaty", 2024)) == {"10:00", "11:00", "12:00"} and set(held("21:00", "Asia/Almaty", 2025)) == {"11:00", "12:00"}
    s = R.at(S.At(clock="08:30", zone="America/Mexico_City"))
    assert "do not change" not in s and all(t in s for t in held("08:30", "America/Mexico_City", 2019)) and all(t in s for t in held("08:30", "America/Mexico_City", 2025)), s
    for year in (2024, 2025, 2026):
        assert len(held("15:00", "Africa/Casablanca", year)) == 3, year
    # London's other time lasts three or four weeks a year: "weeks" is true there, and stays
    for year in (2024, 2025, 2026):
        h = held("15:00", "Europe/London", year)
        assert h["11:00"] <= R.WEEKS and h["10:00"] > 300, (year, h)
    # every zone the reading has a word for: what is said of it is what the zone database gives
    for zone in R.ZONE_WORD:
        for clock in ("03:30", "09:45", "14:00", "21:15"):
            s, h = R.at(S.At(clock=clock, zone=zone)), held(clock, zone, 2025)
            assert all(t in s for t in h), (zone, clock, s, h)
            for year in range(2016, 2027):  # in every year of the stored one-minute history, not in one sample year
                hy = held(clock, zone, year)
                assert all(t in s for t in hy), (zone, clock, year, s, hy)
                if "do not change" in s:
                    assert len(hy) == 2 and len({datetime(year, m, d, 12, tzinfo=ZoneInfo(zone)).utcoffset() for m in range(1, 13) for d in (1, 15, 28)}) == 1, (zone, year, s)
                if "in the weeks when" in s:
                    assert sum(sorted(hy.values())[:-1]) <= R.WEEKS, (zone, clock, year, hy)


def test_a_new_york_time_outside_the_session_is_said_to_be_outside():
    """04:00 in Hawaii is 10:00 New York time in summer and 09:00, before the open, in winter: on the winter sessions there is no
    such moment (no entry, no price), and the reading said only the two times."""
    from strata.plan import render as R
    from strata.plan import schema as S
    s = R.at(S.At(clock="04:00", zone="Pacific/Honolulu"))
    assert s.endswith("and 09:00 the rest of the year: that zone's clocks do not change; 09:00 is outside the regular session, so on those sessions there is no such moment)"), s
    s = R.at(S.At(clock="10:30", zone="Pacific/Honolulu"))
    assert "16:30 New York time while New York is on daylight time" in s and "; 16:30 is outside the regular session, so on those sessions there is no such moment)" in s, s
    s = R.at(S.At(clock="21:00", zone="Europe/London"))  # 16:00 most of the year, 17:00 in the weeks the clocks differ
    assert s == "21:00 London time (16:00 New York time; 17:00 in the weeks when the two zones' clocks differ; 17:00 is outside the regular session, so on those sessions there is no such moment)", s
    assert "outside the regular session" not in R.at(S.At(clock="05:00", zone="Pacific/Honolulu"))  # 10:00 or 11:00: both inside


def test_the_previous_sessions_own_change_reads_from_that_session():
    p = {**UP, "where": [{"type": "compare", "left": "prev_day_change_percent", "op": "<=", "right": -1}]}
    assert "the previous session closes at least 1% below its own previous close" in say(p)
    assert "the previous session closes above its own previous close" in say({**UP, "where": [{"type": "compare", "left": "prev_close", "op": ">", "right": {"type": "close", "day": -2}}]})


@pytest.mark.parametrize("cond, words", [
    ({"type": "compare", "left": {"type": "calendar", "field": "trading_days_left_in_month"}, "op": "==", "right": 0}, "the session is the last session of its month"),
    ({"type": "compare", "left": {"type": "calendar", "field": "trading_day_of_month"}, "op": "==", "right": 1}, "the session is the first session of its month"),
    ({"type": "compare", "left": {"type": "calendar", "field": "trading_day_of_month"}, "op": "<=", "right": 3}, "one of the first 3 sessions of its month"),
    ({"type": "compare", "left": {"type": "calendar", "field": "trading_days_left_in_month"}, "op": "<", "right": 2}, "one of the last 2 sessions of its month"),
    ({"type": "compare", "left": {"type": "calendar", "field": "weekday"}, "op": "==", "right": 5}, "the session is a Friday"),
    ({"type": "compare", "left": {"type": "calendar", "field": "weekday", "day": -1}, "op": "==", "right": 1}, "the previous session is a Monday"),
])
def test_calendar_idioms(cond, words):
    assert words in say({**UP, "where": [cond]})


def test_a_nested_on_day_says_whose_session_it_is():
    gap = {"type": "compare", "left": "gap_percent", "op": "<=", "right": -1}
    s = say({**UP, "where": [{"type": "on_day", "day": -1, "condition": gap}]})
    assert "the previous session opens at least 1% below its own previous close" in s and "taking that session" not in s
    two = {"type": "on_day", "day": -1, "condition": {"type": "on_day", "day": -1, "condition": {"type": "compare", "left": "day_change_percent", "op": ">=", "right": 1}}}
    assert "the session two sessions earlier closes at least 1% above its own previous close" in say({**UP, "where": [two]})
    touch = {"type": "on_day", "day": -1, "condition": {"type": "touches", "level": "prev_close", "side": "at_or_above"}}
    assert "the price trades at or above the close two sessions earlier at some point during the previous session" in say({**UP, "where": [touch]})


def test_a_negated_touch_says_never():
    t = {"type": "touches", "level": "prev_close", "side": "at_or_above", "from": "11:00", "to": "close"}
    s = say({**UP, "where": [{"type": "not", "of": t}]})
    assert "the price never trades at or above the previous close from 11:00 New York time to the close" in s and "not the case" not in s
    s = say({**UP, "where": [{"type": "not", "of": {"type": "on_day", "day": 1, "condition": {"type": "compare", "left": "close", "op": "<", "right": "prev_close"}}}]})
    assert "the next session closes at or above its own previous close" in s


def test_this_sessions_close_when_another_days_close_is_in_the_phrase():
    s = say({"kind": "study", "symbol": "SPY", "measure": {"type": "frequency", "outcome": {"type": "compare", "left": {"type": "close", "day": 5}, "op": ">", "right": "close"}}})
    assert "how often the close five sessions later is above this session's close" in s
    s = say({"kind": "study", "symbol": "SPY", "measure": {"type": "frequency", "outcome": {"type": "compare", "left": "next_close", "op": ">", "right": "close"}}})
    assert "how often the next session closes above its own previous close" in s
    assert "how often the close is above the open" in say({"kind": "study", "symbol": "SPY", "measure": {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": "open"}}})


def test_a_group_with_no_condition_of_its_own():
    g = {**UP, "where": [{"type": "weekday", "days": ["tue"]}], "groups": [{"label": "after a red Monday", "where": [{"type": "compare", "left": "prev_day_change_percent", "op": "<", "right": 0}]},
                                                                          {"label": "all Tuesdays"}]}
    assert "[all Tuesdays] every session that meets the study's conditions" in say(g)
    assert "[all] every session in the period" in say({**UP, "groups": [{"label": "all"}, {"label": "Mondays", "where": [{"type": "weekday", "days": ["mon"]}]}]})


@pytest.mark.parametrize("conds, words", [
    ([{"type": "compare", "left": "gap_percent", "op": ">=", "right": -1}, {"type": "compare", "left": "gap_percent", "op": "<=", "right": 1}], "is between -1% and 1% (both included)"),
    ([{"type": "compare", "left": "gap_percent", "op": "<", "right": 1}, {"type": "compare", "left": "gap_percent", "op": ">", "right": -1}], "is between -1% and 1% (neither included)"),
    ([{"type": "compare", "left": "gap_percent", "op": ">=", "right": -1}, {"type": "compare", "left": "gap_percent", "op": "<", "right": 1}], "is between -1% and 1% (-1% included, 1% not)"),
    ([{"type": "between", "value": "gap_percent", "low": -1, "high": 1}], "is between -1% and 1% (both included)"),
])
def test_a_value_between_two_bounds_reads_as_a_range(conds, words):
    s = say({**UP, "where": conds})
    assert words in s and s.count("the percent change from the previous close to the open") == 1


def test_time_of_day_statistics():
    s = say({"kind": "study", "symbol": "SPY", "measure": {"type": "statistics", "value": {"type": "first_time", "event": {"type": "reaches", "level": "prev_close", "side": "at_or_above"}}}})
    assert "the average, median, standard deviation (in minutes), earliest, latest" in s
    assert "of the time of day (New York time) at which the price first trades at or above the previous close, over the sessions on which it happens" in s
    s = say({"kind": "study", "symbol": "QQQ", "measure": {"type": "time_distribution", "value": {"type": "time_of", "what": "low"}, "bucket_minutes": 15}})
    assert "in which 15-minute part of the day (New York time: 09:30 up to 09:45, 09:45 up to 10:00" in s and "the session's low was first traded" in s


def test_the_top_level_measure_is_left_out_when_every_group_has_its_own():
    p = {**UP, "groups": [{"label": "a", "measure": {"type": "count"}}, {"label": "b", "measure": {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": "open"}}}]}
    s = say(p)
    assert "standard deviation" not in s and "measuring how many sessions" in s
    assert "measure" not in [x["path"] for x in R.parts(plan(p))]


def test_more_measures_are_all_said():
    p = {**UP, "measure": [{"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": "open"}}, {"type": "statistics", "value": "open_to_close_percent"}]}
    s = say(p)
    assert "how often the close is above the open; and also the average and median of the percent change from the open to the close" in s
    assert [x["path"] for x in R.parts(plan(p)) if x["role"] == "measure"] == ["measure", "more_measures[0]"]


def test_new_study_nodes():
    pc = {**UP, "measure": {"type": "statistics", "value": {"type": "change", "from": {"type": "period_close", "unit": "month", "offset": -1}, "to": "close"}}}
    assert "the final close of the previous month" in say(pc)
    d = {**UP, "where": [{"type": "dates", "dates": ["2024-01-02", "2024-03-05"], "label": "the losing trades"}]}
    assert "the session is one of 2 dates (the losing trades): 2024-01-02 or 2024-03-05" in say(d)
    many = {**UP, "where": [{"type": "dates", "day": -1, "dates": [str(date(2024, 1, 1) + timedelta(days=i)) for i in range(40)], "label": "from result abc"}]}
    assert "the previous session is one of 40 listed dates (from result abc), from 2024-01-01 to 2024-02-09" in say(many)


# ----------------------------------------------------------------------------- backtests
def bt(**kw) -> dict:
    base = {"kind": "backtest", "symbol": "SPY", "legs": [{"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 0}}],
            "entry": {"at": ["10:00"]}, "exits": {"time": "15:45"}}
    return {**base, **kw}


def spread(short_side: str) -> list:
    long_side = "buy" if short_side == "sell" else "sell"
    return [{"id": "a", "side": short_side, "right": "put", "strike": {"type": "atm"}, "expiration": {"days": 1}},
            {"id": "b", "side": long_side, "right": "put", "strike": {"type": "from_leg", "leg": "a", "points": -5}, "expiration": {"days": 1}}]


def test_a_butterfly_reads_differently_from_a_call():
    fly = bt(legs=[{"id": "lo", "side": "buy", "right": "call", "strike": {"type": "atm", "points": -5}, "expiration": {"days": 0}},
                   {"id": "mid", "side": "sell", "right": "call", "quantity": 2, "strike": {"type": "atm"}, "expiration": {"days": 0}},
                   {"id": "hi", "side": "buy", "right": "call", "strike": {"type": "atm", "points": 5}, "expiration": {"days": 0}}])
    s = say(fly)
    assert "(1) buy 1 call" in s and "(2) sell 2 calls at the at-the-money strike" in s and "(3) buy 1 call at the listed strike nearest $5 above" in s
    assert "every leg expiring the same day as the entry" in s
    assert "(1)" not in say(bt())


def test_a_credit_spread_reads_differently_from_a_debit_spread():
    credit = say(bt(legs=spread("sell"), exits={"profit_target": {"percent": 50}, "time": "close", "sessions_later": 1}, entry={"at": ["15:00"], "max_open": 2}))
    debit = say(bt(legs=spread("buy"), exits={"profit_target": {"percent": 50}, "time": "close", "sessions_later": 1}, entry={"at": ["15:00"], "max_open": 2}))
    assert "take the profit when it can be bought back for half the credit received (a gain of 50% of the credit)" in credit
    assert "take the profit when it can be sold for 1.5 times what was paid (a gain of 50% of it)" in debit
    assert "(1) sell 1 put" in credit and "(1) buy 1 put" in debit


def test_a_stop_at_twice_the_credit_is_not_a_loss_of_200_percent():
    sold = [{"id": "p", "side": "sell", "right": "put", "strike": {"type": "delta", "delta": 0.2}, "expiration": {"days": 0}}]
    two_x = say(bt(legs=sold, exits={"stop_loss": {"multiple": 2}, "time": "15:45"}))
    loss200 = say(bt(legs=sold, exits={"stop_loss": {"percent": 200}, "time": "15:45"}))
    loss100 = say(bt(legs=sold, exits={"stop_loss": {"percent": 100}, "time": "15:45"}))
    assert "stop out when buying it back costs twice the credit received (a loss of 100% of the credit)" in two_x
    assert "stop out when buying it back costs three times the credit received (a loss of 200% of the credit)" in loss200
    assert two_x == loss100  # the same calculation (schema: "stop at 2x the credit" is multiple 2, the same as percent 100)


def test_days_sessions_and_fridays_are_told_apart():
    def exp(e):
        return say(bt(legs=[{"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": e}], exits={"hold_to_expiration": True},
                      entry={"at": ["close"], "max_open": 1}, prices="end_of_day"))
    assert "expiring 30 calendar days after the entry, or else the nearest listed expiration (the later one on a tie)" in exp({"days": 30})
    assert "expiring 30 sessions after the entry (sessions, not calendar days), and only that exact expiration" in exp({"sessions": 30})
    assert "expiring on the Friday of the entry's own week" in exp({"weekday": "fri"})
    assert "expiring on the Friday of the week after the entry's" in exp({"weekday": "fri", "weeks_ahead": 1})


def test_a_backtest_reading_says_every_piece_in_order():
    p = bt(entry={"at": ["10:00"], "where": [{"type": "compare", "left": "gap_percent", "op": ">=", "right": 0.5}]},
           exits={"profit_target": {"multiple": 2}, "stop_loss": {"multiple": 0.5}, "time": "15:45"}, size={"type": "risk_dollars", "value": 500},
           account={"capital": 20000, "daily_loss_limit": 300}, costs={"commission_per_contract": 0.65, "slippage_percent": 2})
    s = say(p)
    order = ["On SPY", "The position (one unit): buy 1 call", "Opened at 10:00 New York time, on sessions where the open is at least 0.5% above",
             "one position at a time (nothing in this plan lets two be open together)", "It ends at whichever comes first: take the profit when it can be sold for twice what was paid",
             "stop out when it is worth half what was paid (a loss of 50% of it); otherwise close it at 15:45 on the entry day",
             "Size: as many units as keep the amount at risk within $500", "Account: $20,000 at the start; no new entry in a session once the trades closed that session have lost $300",
             "Costs: $0.65 commission per contract", "every option fill 2% worse", "Prices: the recorded intraday option trades"]
    at = [s.find(x) for x in order]
    assert all(i >= 0 for i in at) and at == sorted(at), (s, at)
    paths = [x["path"] for x in R.parts(plan(p))]
    assert paths == ["symbol", "period", "legs[0]", "entry.at[0]", "entry.where[0]", "entry.max_open", "exits.profit_target", "exits.stop_loss", "exits.time",
                     "size", "account", "costs", "prices"]


def test_alternative_positions_have_their_own_parts():
    p = plan(next(c["plan"] for c in CORPUS if c["key"] == "backtest:bt09_gap_alternatives"))
    paths = [x["path"] for x in R.parts(p)]
    assert paths[2:6] == ["positions[0]", "positions[0].when[0]", "positions[1]", "positions[1].when[0]"]
    assert "every one of these positions whose own condition holds is opened: [call after gap down] buy 1 call" in R.sentence(p)


def test_end_of_day_prices_say_the_position_is_looked_at_once_a_day():
    p = plan(bt(legs=[{"id": "c", "side": "sell", "right": "call", "strike": {"type": "delta", "delta": 0.3}, "expiration": {"days": 30}}], shares=100,
                entry={"at": ["close"], "max_open": 1}, exits={"profit_target": 50, "hold_to_expiration": True}))
    assert "the end-of-day option quotes, one snapshot a session at the 16:00 close: the position is looked at once a day, at the close" in R.sentence(p)
    conv = " ".join(R.conventions(p))
    assert "looked at once a day, at the close" in conv and "Early assignment of a sold option is not modelled" in conv and "settled at its value" in conv


def test_intraday_conventions_say_how_fills_and_stops_work():
    conv = " ".join(R.conventions(plan(bt(exits={"stop_loss": {"percent": 50}, "time": "15:45"}))))
    assert "last recorded trade" in conv and "made worse by the slippage" in conv and "once a minute" in conv and "jump through a stop" in conv
    assert "Early assignment" not in conv  # nothing is sold
    # V12: how an exit with no recent trade waits, is carried to the next session or settled, and is said (the execution convention)
    assert "when one did not, it is carried to the next session" in conv and "none but the first is counted as on time" in conv
    # a session and contract never downloaded is not read as "did not trade"
    assert "is not taken to mean that the contract did not trade" in conv
    # shares beside settled options: at the official close only when nothing else closes them; sold by an exit at the close otherwise
    sold = {"id": "c", "side": "sell", "right": "call", "quantity": 1, "strike": {"type": "atm"}, "expiration": {"days": 0}}
    conv = " ".join(R.conventions(plan(bt(legs=[sold], shares=100, exits={"time": "close"}))))
    assert ("at the same official close when nothing else closes them (held to expiration), or, when the plan's exit closes the position "
            "at that close, at the underlying's price at the minute of that exit") in conv, conv


def test_an_entry_condition_at_the_moment_of_entry():
    p = bt(entry={"at": ["14:00"], "where": [{"type": "compare", "left": {"type": "price", "at": "entry"}, "op": "<", "right": {"type": "price", "at": "entry-15"}}]})
    assert "on sessions where the price at the moment of entry is below the price 15 minutes before the moment of entry" in say(p)


def test_the_guide_examples_read_well():
    from tests.test_v11_guide import _fill  # "the last 5 years" and "the sessions of an earlier result" are written out by the tools before the schema sees them
    for q, p in guide.STUDY_EXAMPLES:
        s = say(_fill(p))
        assert s.startswith(f"On {p['symbol']}, ") and s.endswith(".")
