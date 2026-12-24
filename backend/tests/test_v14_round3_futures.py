"""V14, third round of futures: a level the price has already passed when the watch begins is no break; finer bars settle a bar only when together they
make it; bars that do not start on the clock; changes of contract from two tables; rows that name another month; what a share allows to be said near
0 and 100%. Every bar here is SYNTHETIC. A figure is compared with a value worked out by hand or by separate code."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from strata.data.store import MarketStore
from strata.futures import run as R
from strata.futures import types as T
from strata.futures import words
from strata.futures.store import FuturesStore
from strata.plan import affected
from tests.test_v14_futures import accepted, backtest, days, ran, study

NY, UTC = ZoneInfo("America/New_York"), timezone.utc


def drawn(dates, moves: dict = {}, minutes=5, price=21000.0) -> pl.DataFrame:  # noqa: B006
    """A quiet market, one point up and one down in each bar, from 18:00 the evening before to 17:00 New York time. `moves[date][clock]` is the bar
    (open, high, low, close) that starts then; the price stays where it closed for the rest of that date."""
    rows = []
    for d in dates:
        p, t = price, datetime.combine(d - timedelta(days=1), time(18), NY).astimezone(UTC)
        while t < datetime.combine(d, time(17), NY).astimezone(UTC):
            o, h, l, p = moves.get(str(d), {}).get(t.astimezone(NY).strftime("%H:%M"), (p, p + 1, p - 1, p))  # noqa: E741
            rows.append({"ts": t, "open": o, "high": h, "low": l, "close": p, "volume": 10.0})
            t += timedelta(minutes=minutes)
    return pl.DataFrame(rows, schema_overrides={"ts": pl.Datetime("us", "UTC")})


def of_bars(tmp_path, *bars: tuple[int, pl.DataFrame], contract="NQZ2026") -> MarketStore:
    """A store with these bars, each (minutes, frame), of one dated contract."""
    m = MarketStore(tmp_path / "m")
    for minutes, df in bars:
        FuturesStore(m).write_bars("import", contract, f"{minutes}m", df, series_kind="contract", adjustment="none", source_stamp="start")
    return m


# ----------------------------------------------------------------------------- a break watched from later than its range ended
# Asia (09:00 to 15:00 in Tokyo) ends at 01:00 New York time in November. Its high is 21,001 and its low 20,999 on every one of these days.
UP, DOWN = (21000.0, 21031.0, 20999.0, 21030.0), (21000.0, 21001.0, 20959.0, 20960.0)
PASSED = {"2026-11-02": {"05:00": UP},                                                                            # 29 points beyond the high at 09:30
          "2026-11-03": {"05:00": (21000.0, 21002.0, 20999.0, 21001.0)},                                          # exactly at the high at 09:30
          "2026-11-04": {"10:00": (21000.0, 21006.0, 20999.0, 21005.0), "10:30": (21005.0, 21023.0, 21004.0, 21022.0)},   # broken at 10:00, 20 on at 10:30
          "2026-11-05": {"10:00": (21000.0, 21006.0, 20999.0, 21005.0), "11:00": (21005.0, 21006.0, 20969.0, 20970.0)},   # broken at 10:00, back at 11:00
          "2026-11-09": {"05:00": DOWN}}                                                                          # 39 points beyond the low at 09:30


def of_asia(side="either", **watch):
    return study({"type": "level_break", "of": "asia", "side": side, "watch": {"start": "09:30", "end": "16:00", **watch}, "continuation": 20, "reversal_to": "distance", "reversal": 20})


def test_a_level_already_passed_when_the_watch_begins_is_no_break(tmp_path):
    m = of_bars(tmp_path, (5, drawn(days("2026-11-02", "2026-11-09"), PASSED)))
    r = ran(of_asia(), m)
    assert r["status"] == "confirmed"  # both calculators say the same
    high, low = r["figures"]["high"], r["figures"]["low"]
    # by hand: the high is broken while watched on the 4th (it went on) and on the 5th (it turned back), not on the 6th and the 9th; the 2nd and the 3rd do not count
    assert (high["dates"], high["broken"], high["continuation_first"], high["reversal_first"], high["neither"]) == (4, 2, 1, 1, 0)
    # the low is broken on the 5th alone; the 9th began below it
    assert (low["dates"], low["broken"], low["continuation_first"]) == (5, 1, 1)
    assert r["left_out"] == {"already_beyond_high": 2, "already_beyond_low": 1}
    assert r["left_out_examples"] == {"already_beyond_high": ["2026-11-02", "2026-11-03"], "already_beyond_low": ["2026-11-09"]}
    assert {(x["trade_date"], x["side"]) for x in r["_rows"] if x["broken"]} == {("2026-11-04", "high"), ("2026-11-05", "high"), ("2026-11-05", "low")}
    said = words.conclusion(r)
    assert said["second"].startswith("The high of Asia was broken on 2 of 4 days (50.0%) and its low on 1 of 5 (20.0%). "
                                     "On 2 more days the price was already beyond the high when the watch began and on 1 beyond the low: not breaks, so not counted.")
    assert "the price was already beyond the high when the watch began" in R.headline(r) and "at or beyond when the watch begins" in r["reading"]


def test_a_day_that_began_beyond_every_level_watched_is_said_when_nothing_is_left(tmp_path):
    m = of_bars(tmp_path, (5, drawn(days("2026-11-02", "2026-11-06"), {str(d): {"05:00": UP} for d in days("2026-11-02", "2026-11-06")})))
    r = ran(of_asia("high"), m)
    assert r["status"] == "empty" and r["left_out"] == {"already_beyond_high": 5}
    from strata.futures.tools import empty_lead
    assert "5 because the price was already beyond the high when the watch began" in empty_lead(r)


def test_a_watch_from_the_end_of_the_range_counts_a_gap_beyond_the_level_as_before(tmp_path):
    # the first half hour from 09:30, watched from 10:00: a bar that opens beyond the high at 10:00 broke it there
    m = of_bars(tmp_path, (5, drawn(days("2026-11-02", "2026-11-04"), {"2026-11-03": {"10:00": (21010.0, 21024.0, 21009.0, 21023.0)}})))
    r = ran(study({"type": "level_break", "of": {"start": "09:30", "end": "10:00"}, "side": "either", "watch": {"start": "10:00", "end": "16:00"}, "continuation": 20,
                   "reversal_to": "distance", "reversal": 20}), m)
    assert r["left_out"] == {} and (r["figures"]["high"]["dates"], r["figures"]["high"]["broken"], r["figures"]["high"]["continuation_first"]) == (3, 1, 1)
    assert "already" not in r["reading"] and "already" not in R.headline(r) and "already" not in words.conclusion(r)["second"]


def test_an_entry_on_a_level_already_passed_is_filled_as_before_and_is_not_called_a_break(tmp_path):
    m = of_bars(tmp_path, (5, drawn(days("2026-11-02", "2026-11-09"), PASSED)))
    p = backtest(entry={"type": "on_break", "of": "asia", "side": "high", "watch": {"start": "09:30", "end": "16:00"}}, exits={"flat_at": "16:00"})
    r = ran(p, m)
    # filled at the open of the bar after the first one that trades beyond the high: 09:35 on the 2nd and the 3rd, 10:05 on the 4th and the 5th
    assert [t["entry_time"][:16] for t in r["_trades"]] == ["2026-11-02T14:35", "2026-11-03T14:35", "2026-11-04T15:05", "2026-11-05T15:05"]
    assert "first trades beyond the high of" in r["reading"] and "also where the price is already beyond it when the watch begins" in r["reading"]
    p["entry"]["watch"]["start"] = {"clock": "15:00", "zone": "Asia/Tokyo"}
    assert "already" not in accepted(p, m)["reading"]


def told(rec: dict, about: str) -> list[tuple[str, str]]:
    """(level, words) of one notice on a record as Strata 13 stored it."""
    rec = {**rec, "engine_version": "7.2.1"}
    fix = next(f for f in affected.FIXES if f.key == about)
    said = [s for _, s in affected.corrections(rec)]
    return [s for s in said if fix.sentence[1:] in s]


def test_a_stored_break_watched_from_later_is_marked_and_one_from_the_ranges_end_is_not(tmp_path):
    m = of_bars(tmp_path, (5, drawn(days("2026-11-02", "2026-11-09"), PASSED)))
    late, at_once = ran(of_asia(), m), ran(of_asia(start={"clock": "15:00", "zone": "Asia/Tokyo"}), m)
    assert [s[:16] for s in told(late, "v14-futures-late-watch")] == ["May be affected:"] and not told(at_once, "v14-futures-late-watch")
    assert not told(ran(backtest(), m), "v14-futures-late-watch")
