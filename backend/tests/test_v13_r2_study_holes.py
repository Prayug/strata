"""V13 R2 (audit finding recompute-studies-1): a stretch of missing minute bars inside a session that counts as whole is a
HOLE, and what the price did inside it is unknown. Before, `touches` counted it as "did not happen", `before`, `race` and
`first_time` took the first event found after it as the first, and `price` at a minute inside it was the last bar before it.

HAND-BUILT SYNTHETIC FIXTURE (not market data): SPY minute bars on 2024-03-04, 05 and 06, price 100 + 0.01 x (minute index
from the open), so the first bar opens at 99.99 and every bar is one cent above the last. On 2024-03-05 the bars from 10:26
to 11:11 are removed (46 minutes, the shape of the real QQQ 2016-02-22 hole). 2020-03-09 (the Level 1 market-wide halt,
09:34-09:49) lacks the bars from 09:35 to 09:48: that is a halt, not a hole. The daily record is made from the complete bars.
Both calculations are run on every plan and must agree session for session.
"""
from __future__ import annotations

from datetime import date

import polars as pl
import pytest

from strata.core import calendar as cal
from strata.plan import agree, recheck, study
from strata.plan import schema as S
from tests.helpers import UTC, make_store, minutes_to_daily

DAYS = [date(2020, 3, 9), date(2024, 3, 4), date(2024, 3, 5), date(2024, 3, 6)]
HOLE_DAY = date(2024, 3, 5)


def _minute(ts: int, d: date) -> int:
    return (ts - int(cal.session_bounds(d)[0].timestamp())) // 60 + 570


@pytest.fixture
def store(tmp_path):
    st = make_store(tmp_path, "SPY", settlement="physical", exercise="american")
    rows, kept = [], []
    for d in DAYS:
        o_ts = int(cal.session_bounds(d)[0].timestamp())
        prev = 99.99
        for i in range(cal.session_minutes(d)):
            c = round(100.0 + 0.01 * i, 2)
            row = (o_ts + 60 * i, prev, max(prev, c), min(prev, c), c, 1000.0)
            rows.append(row)
            m = 570 + i
            if not ((d == HOLE_DAY and 626 <= m < 672) or (d == date(2020, 3, 9) and 575 <= m < 589)):
                kept.append(row)
            prev = c

    def frame(rs):
        return pl.DataFrame(rs, schema=["ts", "open", "high", "low", "close", "volume"], orient="row").with_columns(
            pl.from_epoch("ts", time_unit="s").dt.replace_time_zone(UTC).cast(pl.Datetime("us", UTC)))

    st.write_minutes("SPY", frame(kept))
    st.write_daily("SPY", minutes_to_daily(frame(rows)))
    yield st
    study.clear_cache()
    recheck.clear_cache()


def both(store, measure, period=("2024-03-04", "2024-03-06")):
    p = S.Study.model_validate({"symbol": "SPY", "period": {"start": period[0], "end": period[1]}, "measure": measure})
    a, b = study.calculate(p, store), recheck.calculate(p, store)
    cmp = agree.compare(a, b)
    assert cmp["agree"], cmp["differences"]
    return a["measure"]


def lvl(pct):
    return {"type": "level", "base": "open", "percent": pct}


def test_both_calculations_find_the_same_hole_and_not_the_halt(store):
    t = study.tables(store, "SPY")
    assert [(t.iso[s], a, b) for s, a, b in t.holes] == [("2024-03-05", 626, 672)]
    sess = {s.date: s.holes for s in recheck._read_sessions(store, "SPY")}
    assert sess[HOLE_DAY] == [(626, 672)]
    assert sess[date(2020, 3, 9)] == []  # the minutes of the market-wide halt are not missing data


def test_an_event_not_seen_in_a_window_with_a_hole_is_unknown_not_false(store):
    # a level 50% below the open is met by any bar at all: the only way not to see it is to have no bar
    m = both(store, {"type": "frequency", "outcome": {"type": "touches", "level": lvl(-50), "side": "at_or_above", "from": "10:30", "to": "11:00"}})
    assert (m["k"], m["n"]) == (2, 2)
    assert m["unknown"] == ["2024-03-05"]


def test_an_event_seen_after_the_hole_still_happened(store):
    # 99.99 x 1.012 = 101.1879: first met at 11:29 (the bar closing at 101.19), after the hole; the touch is known even though its time is not
    m = both(store, {"type": "frequency", "outcome": {"type": "touches", "level": lvl(1.2), "side": "at_or_above", "from": "10:00", "to": "12:00"}})
    assert (m["k"], m["n"], m["unknown"]) == (3, 3, [])


def test_the_first_time_is_unknown_when_a_hole_comes_before_the_event_found(store):
    m = both(store, {"type": "statistics", "value": {"type": "first_time", "event": {"level": lvl(1.2), "side": "at_or_above"}, "from": "10:00", "to": "12:00"}})
    assert m["no_value"] == 1 and [d for d, _ in m["values"]] == ["2024-03-04", "2024-03-06"]
    assert {v for _, v in m["values"]} == {689.0}  # 11:29


def test_the_first_time_before_the_hole_is_still_known(store):
    # 99.99 x 1.004 = 100.386: first met at 10:09 (the bar closing at 100.39), before the hole begins
    m = both(store, {"type": "statistics", "value": {"type": "first_time", "event": {"level": lvl(0.4), "side": "at_or_above"}, "from": "10:00", "to": "12:00"}})
    assert m["n"] == 3 and m["no_value"] == 0 and {v for _, v in m["values"]} == {609.0}


def test_a_race_decided_after_a_hole_is_not_evaluable_and_one_decided_before_it_counts(store):
    race = {"type": "race", "a": {"level": lvl(0.4), "side": "at_or_above"}, "b": {"level": lvl(-50), "side": "at_or_below"}}
    m = both(store, {**race, "from": "10:30", "to": "12:00"})  # a is already met at 10:30 on full days; the hole starts there
    assert (m["n"], m["a_first"], m["not_evaluable"]) == (2, 2, 1)
    assert "2024-03-05" not in m["dates"]["a_first"]
    m = both(store, {**race, "from": "10:00", "to": "12:00"})
    assert (m["n"], m["a_first"], m["not_evaluable"]) == (3, 3, 0)


def test_before_is_unknown_when_the_hole_comes_first(store):
    cond = {"type": "before", "first": {"level": lvl(1.2), "side": "at_or_above"}, "second": {"level": lvl(-50), "side": "at_or_below"},
            "from": "10:00", "to": "12:00"}
    m = both(store, {"type": "frequency", "outcome": cond})
    assert (m["k"], m["n"], m["unknown"]) == (2, 2, ["2024-03-05"])


def test_the_price_at_a_minute_inside_a_hole_has_no_value(store):
    m = both(store, {"type": "statistics", "value": {"type": "price", "at": "11:00"}})
    assert m["no_value"] == 1 and m["n"] == 2
    m = both(store, {"type": "statistics", "value": {"type": "price", "at": "11:30"}})
    assert m["no_value"] == 0 and m["n"] == 3


def test_a_market_wide_halt_is_not_a_hole(store):
    # 09:40 to 09:45 lies inside the halt: nothing traded, so nothing was met; that is a fact, not a gap in the data
    m = both(store, {"type": "frequency", "outcome": {"type": "touches", "level": lvl(-50), "side": "at_or_above", "from": "09:40", "to": "09:45"}},
             period=("2020-03-09", "2020-03-09"))
    assert (m["k"], m["n"], m["unknown"]) == (0, 1, [])
