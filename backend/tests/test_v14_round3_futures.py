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
from tests.test_v14_futures import accepted, backtest, days, ran, refused, study
from tests.test_v14_round2_futures import passed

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


def told(rec: dict, about: str, store=None) -> list[str]:
    """The words of one notice on a record as Strata 13 would have stored it."""
    rec = {**rec, "engine_version": "7.2.1"}
    fix = next(f for f in affected.FIXES if f.key == about)
    said = [s for _, s in affected.corrections(rec, store)]
    return [s for s in said if fix.sentence[1:] in s]


def test_a_stored_break_watched_from_later_is_marked_and_one_from_the_ranges_end_is_not(tmp_path):
    m = of_bars(tmp_path, (5, drawn(days("2026-11-02", "2026-11-09"), PASSED)))
    late, at_once = ran(of_asia(), m), ran(of_asia(start={"clock": "15:00", "zone": "Asia/Tokyo"}), m)
    assert [s[:16] for s in told(late, "v14-futures-late-watch")] == ["May be affected:"] and not told(at_once, "v14-futures-late-watch")
    assert not told(ran(backtest(), m), "v14-futures-late-watch")


# ----------------------------------------------------------------------------- finer bars settle a bar only when together they make it
# Long at 21,000 at 10:00 with a stop 20 points below and a target 40 above. The 5-minute bar from 10:00 holds both; its minutes show the stop first.
BOTH = {"10:00": (21000.0, 21040.0, 20980.0, 21000.0)}
MINUTES = {"10:00": (21000.0, 21000.0, 20980.0, 21000.0), "10:01": (21000.0, 21001.0, 20999.0, 21000.0), "10:02": (21000.0, 21040.0, 21000.0, 21000.0)}
FREE = dict(costs={"commission_per_side": 0, "slippage_ticks": 0})
LEVELS = ("open", "high", "low", "close")


def moved(df: pl.DataFrame, by: float) -> pl.DataFrame:
    return df.with_columns(pl.col(*LEVELS) + by)


def two_files(tmp_path, by: float | None, on=("2026-11-03", "2026-11-04"), minutes=MINUTES) -> dict:
    """The backtest at 10:00 on five days, two of which hold both levels in one bar, with 1-minute bars whose prices lie `by` points away (None: without)."""
    ds = days("2026-11-02", "2026-11-06")
    five, one = drawn(ds, {d: BOTH for d in on}), drawn(ds, {d: minutes for d in on}, minutes=1)
    m = of_bars(tmp_path / str(by), (5, five), *(() if by is None else ((1, moved(one, by)),)))
    return ran(backtest(entry={"type": "at_time", "at": "10:00"}, **FREE), m)


@pytest.mark.parametrize("by", [300.0, 25.0, 0.25, -0.25, -300.0])
def test_minutes_of_another_price_settle_nothing_and_change_no_fill(tmp_path, by):
    without, same, other = (two_files(tmp_path, x) for x in (None, 0.0, by))
    assert same["ambiguous"] == {"bars": 2, "trades": 0, "resolved_with_finer_bars": 2, "finer_differ": 0} and same["figures"]["net_pnl"] == 2 * -20 * 20
    assert other["_trades"] == without["_trades"] and other["bounds"] == without["bounds"]  # as if they were not stored: the stop, with the target beside it
    assert other["ambiguous"] == {"bars": 2, "trades": 2, "resolved_with_finer_bars": 0, "finer_differ": 2}
    assert without["ambiguous"]["finer_differ"] == 0
    note = next(n for n in other["notes"] if "could not be put in order" in n)
    assert note == ("2 bars that reached two levels could not be put in order, so both orders are given: the stored 1-minute bars show another high or low than these bars, so they "
                    "were not used (a minute is missing there, or that file holds other prices: another contract month, or adjusted ones).")
    said = words.conclusion(other)["why"]
    assert said.startswith("In 2 trades one bar held both the stop and the target.") and "The stored 1-minute bars show another high or low than these bars, so they were not used" in said
    assert "were not used" not in words.conclusion(without)["why"]


def test_minutes_settle_a_bar_they_make_also_when_a_quiet_one_is_missing_after_the_decision(tmp_path):
    ds = days("2026-11-02", "2026-11-06")
    one = drawn(ds, {"2026-11-03": MINUTES}, minutes=1)
    quiet = one.filter(pl.col("ts") != datetime(2026, 11, 3, 15, 4, tzinfo=UTC))      # 10:04: neither the high nor the low was made in it
    lost = one.filter(pl.col("ts") != datetime(2026, 11, 3, 15, 2, tzinfo=UTC))       # 10:02 made the high: the minutes left do not make the bar
    first = one.filter(pl.col("ts") != datetime(2026, 11, 3, 15, 0, tzinfo=UTC))      # 10:00 is missing: what came first is not known
    for k, (part, bars) in enumerate(((quiet, (1, 0)), (lost, (0, 1)), (first, (0, 1)))):
        r = ran(backtest(entry={"type": "at_time", "at": "10:00"}, **FREE), of_bars(tmp_path / str(k), (5, drawn(ds, {"2026-11-03": BOTH})), (1, part)))
        assert (r["ambiguous"]["resolved_with_finer_bars"], r["ambiguous"]["finer_differ"]) == bars


def test_a_break_is_not_ordered_by_minutes_of_another_price(tmp_path):
    ds = days("2026-11-02", "2026-11-06")
    # the first half hour is 20,999 to 21,001; the bar from 10:00 breaks the high and touches 20,981: its minutes show the touch first, then the break, then 20 further
    wide = {"10:00": (21000.0, 21021.0, 20981.0, 21021.0)}
    ordered = {"10:00": (21000.0, 21000.0, 20981.0, 21000.0), "10:01": (21000.0, 21021.0, 21000.0, 21021.0), "10:02": (21021.0,) * 4, "10:03": (21021.0,) * 4, "10:04": (21021.0,) * 4}
    p = study({"type": "level_break", "of": {"start": "09:30", "end": "10:00"}, "side": "high", "watch": {"start": "10:00", "end": "16:00"}, "continuation": 20, "reversal_to": "distance",
               "reversal": 20})
    out = {}
    for by in (None, 0.0, 25.0, -0.25):
        files = [(5, drawn(ds, {"2026-11-03": wide}))] + ([] if by is None else [(1, moved(drawn(ds, {"2026-11-03": ordered}, minutes=1), by))])
        r = out[by] = ran(p, of_bars(tmp_path / str(by), *files))
        assert r["status"] == "confirmed"
    g = {k: r["figures"]["high"] for k, r in out.items()}
    assert (g[0.0]["continuation_first"], g[0.0]["ordered_with_finer_bars"], g[0.0]["finer_bars_differ"]) == (1, 1, 0)
    for by in (25.0, -0.25):
        assert (g[by]["undecided_in_break_bar"], g[by]["ordered_with_finer_bars"], g[by]["finer_bars_differ"]) == (1, 0, 1)
        assert g[None] == {**g[by], "finer_bars_differ": 0}
        assert any("show another high or low than this bar, so they were not used" in n for n in out[by]["notes"])


# ----------------------------------------------------------------------------- bars that do not start on the clock: 09:30, 10:30 …
def hourly(dates, first="09:30", until="16:00", minutes=60) -> pl.DataFrame:
    """Bars of a day session that start at `first` and every `minutes` after it: the bar k rises k points from 21,000 + 10 k, so each names its place."""
    rows = []
    for d in dates:
        t, end = (datetime.combine(d, time.fromisoformat(x), NY).astimezone(UTC) for x in (first, until))
        k = 0
        while t < end:
            rows.append({"ts": t, "open": 21000.0 + 10 * k, "high": 21001.0 + 11 * k, "low": 20999.0 + 9 * k, "close": 21000.0 + 11 * k, "volume": 10.0})
            t, k = t + timedelta(minutes=minutes), k + 1
    return pl.DataFrame(rows, schema_overrides={"ts": pl.Datetime("us", "UTC")})


HALF = days("2026-10-26", "2026-11-06")  # New York changes its clocks on 1 November
AT = lambda at, **kw: backtest(bar_minutes=60, entry={"type": "at_time", "at": at}, exits={"flat_at": "15:30"}, **FREE, **kw)  # noqa: E731


def test_an_import_says_that_its_bars_start_at_half_past(tmp_path):
    from strata.futures import quality
    fs = FuturesStore(of_bars(tmp_path, (60, hourly(HALF))))
    said = {x["kind"]: x["words"] for x in quality.report_dataset(fs, fs.keys("NQ")[0])["findings"]}
    assert said["off_clock"] == ("the 60-minute bars start at 09:30, 10:30, 11:30, 12:30 … New York time and not on the hour: a question can only name times at which one of them starts or "
                                 "ends, and 10:00 or 16:00 falls inside a bar. Import bars of 30 minutes or less to ask about those")
    fs = FuturesStore(of_bars(tmp_path / "clock", (60, hourly(HALF, first="09:00"))))
    assert "off_clock" not in {x["kind"] for x in quality.report_dataset(fs, fs.keys("NQ")[0])["findings"]}


def test_a_time_is_taken_when_the_stored_bars_start_then_and_refused_when_it_falls_inside_one(tmp_path):
    m = of_bars(tmp_path, (60, hourly(HALF)))
    r = ran(AT("09:30"), m)
    assert {t["entry_ny"][11:16] if "entry_ny" in t else t["entry_price"] for t in r["_trades"]} == {21000.0} and len(r["_trades"]) == len(HALF)
    assert {(t["entry_price"], t["exit_price"], t["exit_reason"]) for t in r["_trades"]} == {(21000.0, 21055.0, "flat_at")}  # in at 09:30, out at 15:30, the close of the bar from 14:30
    why = refused(AT("10:00"), m)
    assert list(why) == ["entry.at"] and why["entry.at"] == ("10:00 New York time falls inside one of the stored 60-minute bars: they start at 09:30, 10:30, 11:30, 12:30 … New York time. "
                                                             "Write 09:30 or 10:30, or use bars of 30 minutes or less")
    late = refused({**AT("09:30"), "exits": {"flat_at": "16:00"}}, m)
    assert list(late) == ["exits.flat_at"] and "Write 15:30 or 16:30" in late["exits.flat_at"]
    # a clock of another city: 14:30 in London is 09:30 in New York on most of these dates, 13:30 is an hour before
    assert not refused_or_none(AT({"clock": "14:30", "zone": "Europe/London"}), m)
    # a window is judged by both its ends; one that fits is measured whole
    win = lambda a, b: study({"type": "sessions", "windows": [{"start": a, "end": b}]}, bar_minutes=60)  # noqa: E731
    assert set(refused(win("10:00", "15:00"), m)) == {"measure.windows[0].start", "measure.windows[0].end"}
    f = next(iter(ran(win("10:30", "15:30"), m)["figures"].values()))
    assert (f["dates"], f["mean_change_points"], f["mean_range_points"]) == (len(HALF), 45.0, 21001 + 55 - (20999 + 9))  # bars 1 to 5: opens at 21,010, closes at 21,055
    # hourly bars dated at their end: the last, half an hour long and dated 16:00, is read as from 15:00 though its first price is that of 15:30
    ends = pl.concat([hourly(HALF, until="15:30"), hourly(HALF, first="15:00", until="16:00")]).sort("ts")
    ninja = of_bars(tmp_path / "ninja", (60, ends))
    assert "Write 14:30 or 15:30" in refused({**AT("15:00"), "exits": {"flat_at": "16:00"}}, ninja)["entry.at"]
    assert not refused_or_none(win("10:30", "15:30"), ninja) and not refused_or_none(win("10:30", "16:00"), ninja)
    # a file on the clock keeps its rule and its words
    on = of_bars(tmp_path / "on", (60, hourly(HALF, first="09:00")))
    assert "not on the 60-minute bar grid" in refused(AT("09:30"), on)["entry.at"]


def refused_or_none(p, m) -> dict:
    from strata.futures import tools
    out = tools.check_plan(p, m)
    return {x["path"]: x["message"] for x in out.get("problems") or []}


def test_on_a_day_whose_bars_start_at_half_past_nothing_is_entered_or_measured_late(tmp_path):
    # eight days on the clock and two at half past: "at 10:00" is no bar of those two, and a window from 10:00 to 15:00 is not measured from 10:30 to 14:30
    odd = [date(2026, 10, 28), date(2026, 11, 4)]
    m = of_bars(tmp_path, (60, pl.concat([hourly([d for d in HALF if d not in odd], first="09:00"), hourly(odd)]).sort("ts")))
    r = ran({**AT("10:00"), "exits": {"flat_at": "15:00"}}, m)
    assert r["entries"]["skipped"] == {"no_bar": 2} and {t["trade_date"] for t in r["_trades"]} == {str(d) for d in HALF if d not in odd}
    s = ran(study({"type": "sessions", "windows": [{"start": "10:00", "end": "15:00"}]}, bar_minutes=60), m)
    assert s["status"] == "confirmed" and s["left_out"] == {"window_between_bars": 2} and s["left_out_examples"]["window_between_bars"] == [str(d) for d in odd]
    p = ran(study({"type": "first_passage", "entries": {"type": "at_time", "at": "10:00"}, "target": 5, "stop": 50, "horizon": {"until": "15:00"}, "side": "long"}, bar_minutes=60), m)
    assert p["status"] == "confirmed" and p["left_out"] == {"no_bar": 2} and p["figures"]["all"]["entries"] == 8
    b = ran(study({"type": "level_break", "of": {"start": "10:00", "end": "12:00"}, "watch": {"start": "12:00", "end": "15:00"}, "continuation": 5, "reversal_to": "opposite_extreme"}, bar_minutes=60), m)
    assert b["left_out"] == {"window_between_bars": 2}


def test_a_stored_result_that_entered_late_on_such_bars_is_marked(tmp_path):
    m = of_bars(tmp_path, (60, hourly(HALF)))
    late = ran(AT("09:30"), m)
    late["plan"]["entry"]["at"]["clock"] = "09:00"  # what Strata 13 did: asked for 09:00 and entered at 09:30
    assert [x[:16] for x in told(late, "v14-futures-off-clock", m)] == ["May be affected:"]
    on = of_bars(tmp_path / "on", (60, hourly(HALF, first="09:00")))
    assert not told(ran({**AT("10:00"), "exits": {"flat_at": "15:00"}}, on), "v14-futures-off-clock", on)
    s = ran(study({"type": "sessions", "windows": [{"start": "10:30", "end": "15:30"}]}, bar_minutes=60), m)
    assert [x[:16] for x in told(s, "v14-futures-off-clock", m)] == ["May be affected:"]


def clocks(df: pl.DataFrame, *gone: tuple[str, str], on=None) -> pl.DataFrame:
    """The bars without those that start from one clock time up to another, on every date or on these."""
    ny = pl.col("ts").dt.convert_time_zone("America/New_York")
    out = pl.any_horizontal([(ny.dt.strftime("%H:%M") >= a) & (ny.dt.strftime("%H:%M") < b) for a, b in gone])
    return df.filter(~(out & (ny.dt.date().is_in(on) if on else pl.lit(True))))


NINE = {str(d): {"09:30": (21050.0, 21051.0, 21049.0, 21050.0), "10:40": (21200.0, 21201.0, 21199.0, 21200.0)} for d in HALF}  # 21,050 from 09:30, 21,200 from 10:40


def test_an_hourly_bar_made_here_is_no_bar_of_its_hour_when_its_first_price_comes_half_an_hour_later(tmp_path):
    # five-minute bars of the day session alone, asked in hours: the bar of 09:00 holds only what was traded from 09:30
    m = of_bars(tmp_path, (5, clocks(drawn(HALF, NINE), ("00:00", "09:30"), ("16:00", "24:00"))))
    at = lambda clock: backtest(bar_minutes=60, entry={"type": "at_time", "at": clock}, exits={"flat_at": "15:00"}, **FREE)  # noqa: E731
    r = ran(at("09:00"), m)
    assert r["_trades"] == [] and r["entries"]["skipped"] == {"no_bar": len(HALF)}
    assert {(t["entry_price"], t["exit_price"]) for t in ran(at("10:00"), m)["_trades"]} == {(21050.0, 21200.0)}
    touch = lambda clock: study({"type": "first_passage", "entries": {"type": "at_time", "at": clock}, "target": 5, "stop": 50, "horizon": {"until": "15:00"}, "side": "long"}, bar_minutes=60)  # noqa: E731
    s = ran(touch("09:00"), m)
    assert s["left_out"] == {"no_bar": len(HALF)} and not s["_rows"]
    assert ran(touch("10:00"), m)["figures"]["all"]["entries"] == len(HALF)


def test_a_hole_at_the_start_of_an_hour_leaves_out_the_entry_of_that_hour_on_that_day_alone(tmp_path):
    odd = [date(2026, 10, 28), date(2026, 11, 4)]
    df = drawn(HALF, NINE, minutes=1)
    m = of_bars(tmp_path, (1, clocks(df, ("10:00", "10:40"), on=odd)))
    every = backtest(bar_minutes=60, entry={"type": "every", "minutes": 60, "window": {"start": "09:00", "end": "12:00"}}, exits={"max_minutes": 60}, **FREE)
    r = ran(every, m)
    assert r["entries"]["skipped"] == {"no_bar": 2} and len(r["_trades"]) == 3 * len(HALF) - 2
    assert not [t for t in r["_trades"] if t["trade_date"] in map(str, odd) and t["entry_price"] == 21200.0 and t["entry_time"][11:16] in ("14:00", "15:00") and t["exit_price"] != 21200.0]
    s = ran(study({"type": "excursion", "entries": {"type": "at_time", "at": "10:00"}, "horizon": {"until": "15:00"}}, bar_minutes=60), m)
    assert s["status"] == "confirmed" and s["left_out"] == {"no_bar": 2} and s["left_out_examples"]["no_bar"] == [str(d) for d in odd]
    # four minutes without a trade are waited for, five are not, as with bars of one minute
    for until, left in (("10:04", {}), ("10:05", {"no_bar": 2})):
        few = of_bars(tmp_path / until.replace(":", ""), (1, clocks(df, ("10:00", until), on=odd)))
        for minutes in (1, 60):
            p = backtest(bar_minutes=minutes, entry={"type": "at_time", "at": "10:00"}, exits={"flat_at": "15:00"}, **FREE)
            assert ran(p, few)["entries"]["skipped"] == left, (until, minutes)


def test_a_signal_is_not_filled_in_an_hour_whose_first_price_comes_late(tmp_path):
    # the hour from 09:00 closes 50 points higher; on one day the minutes of the next hour begin at 10:40, at another price
    odd = [date(2026, 10, 28)]
    df = drawn(HALF, NINE, minutes=1)
    m = of_bars(tmp_path, (1, clocks(df, ("10:00", "10:40"), on=odd)))
    broke = {"entry": {"type": "on_break", "of": {"start": "08:00", "end": "09:00"}, "watch": {"start": "09:00", "end": "10:00"}, "side": "high"}, "direction": "follow", "exits": {"flat_at": "15:00"}}
    r = ran(backtest(bar_minutes=60, **broke, **FREE), m)
    assert r["entries"]["skipped"] == {"no_bar": 1} and {t["entry_price"] for t in r["_trades"]} == {21050.0} and len(r["_trades"]) == len(HALF) - 1
    # contracts added after a move of 40 points: seen at 10:00, and on that day no bar follows in time
    r = ran(backtest(bar_minutes=60, entry={"type": "at_time", "at": "09:00"}, exits={"flat_at": "15:00"}, adds=[{"after": 40, "contracts": 1}], **FREE), m)
    assert {t["trade_date"]: t["contracts"] for t in r["_trades"]} == {str(d): 1 if d in odd else 2 for d in HALF}


def test_joined_contracts_keep_when_the_first_price_of_an_hour_came(tmp_path):
    old, new = days("2026-09-01", "2026-09-11"), days("2026-09-01", "2026-09-30")
    m = MarketStore(tmp_path / "m")
    for name, ds, size in (("NQU2026", old, 10.0), ("NQZ2026", new, 5.0)):
        df = drawn(ds, minutes=5).with_columns(pl.lit(size).alias("volume"))
        FuturesStore(m).write_bars("import", name, "5m", clocks(df, ("10:00", "10:30"), on=[date(2026, 9, 22)]), series_kind="contract", adjustment="none", source_stamp="start")
    r = ran(backtest(bar_minutes=60, series={"id": "NQ.b"}, entry={"type": "at_time", "at": "10:00"}, exits={"flat_at": "15:00"}, **FREE), m)
    assert r["series"]["id"] == "NQ.b" and r["entries"]["skipped"] == {"no_bar": 1} and "2026-09-22" not in {t["trade_date"] for t in r["_trades"]}


def test_a_window_longer_than_the_stored_day_is_not_measured_as_if_it_were_whole(tmp_path):
    # a day session from 09:30 to 16:00: one missing bar at an end of a window is let by, but here it is missing on every day
    win = lambda a, b, bar=30: study({"type": "sessions", "windows": [{"start": a, "end": b}]}, bar_minutes=bar)  # noqa: E731
    for name, m in (("stored", of_bars(tmp_path / "a", (30, hourly(HALF, minutes=30)))), ("made here", of_bars(tmp_path / "b", (5, hourly(HALF, minutes=5))))):
        assert ran(win("09:30", "16:00"), m)["figures"]["09:30 America/New_York to 16:00 America/New_York"]["dates"] == len(HALF), name
        why = refused(win("09:00", "16:30"), m)
        assert why == {"measure.windows[0].start": "No stored bar begins at 09:00 New York time: the first one after it begins at 09:30, so only a shorter window could be measured. "
                                                   "Write 09:30, or import bars that begin earlier",
                       "measure.windows[0].end": "No stored bar ends at 16:30 New York time: the last one before it ends at 16:00, so only a shorter window could be measured. "
                                                 "Write 16:00, or import bars that go on longer"}, name
    # hourly bars made from them hold only half of the hour from 09:00; in another city's clock the same is said with New York's beside it
    m = of_bars(tmp_path / "c", (5, hourly(HALF, minutes=5)))
    why = refused(win("09:00", "16:00", 60), m)
    assert list(why) == ["measure.windows[0].start"] and why["measure.windows[0].start"].endswith("Write 10:00, use bars of 30 minutes or less, or import bars that begin earlier")
    assert ran(win("10:00", "16:00", 60), m)["trade_dates"]["used"] == len(HALF)
    # of a window that lies before the first bar there is nothing to shorten: it is left out by its name
    assert ran(win("08:00", "09:00"), m)["left_out"] == {"window_missing": len(HALF)}
    late = days("2026-11-02", "2026-11-06")
    assert refused(win({"clock": "14:00", "zone": "Europe/London"}, "16:00"), of_bars(tmp_path / "d", (30, hourly(late, minutes=30)))) == {
        "measure.windows[0].start": "No stored bar begins at 14:00 London time (09:00 in New York): the first one after it begins at 09:30 New York time, so only a shorter window could be "
                                    "measured. Write 09:30 New York time, or import bars that begin earlier"}
    # a break of a range, and what one session did before another
    brk = {"type": "level_break", "of": {"start": "09:00", "end": "11:30"}, "watch": {"start": "11:30", "end": "16:00"}, "continuation": 5, "reversal_to": "midpoint"}
    assert list(refused(study(brk, bar_minutes=30), of_bars(tmp_path / "e", (30, hourly(HALF, minutes=30))))) == ["measure.of.start"]


def test_a_few_days_with_more_bars_do_not_make_a_window_whole(tmp_path):
    # bars of a minute from 07:30, on two of the ten days from 05:30: in hours from 07:00 eight days would be measured from 07:30
    m = of_bars(tmp_path, (1, pl.concat([hourly(HALF[:2], first="05:30", minutes=1), hourly(HALF[2:], first="07:30", minutes=1)]).sort("ts")))
    why = refused(study({"type": "sessions", "windows": [{"start": "07:00", "end": "09:00"}]}, bar_minutes=60), m)
    assert why == {"measure.windows[0].start": "On most days no stored bar begins at 07:00 New York time: the first one after it begins at 07:30, so mostly a shorter window could be measured. "
                                               "Write 08:00, use bars of 30 minutes or less, or import bars that begin earlier"}


def test_the_times_there_are_are_those_of_the_days_asked(tmp_path):
    # three weeks of the day session alone, then a week with the hours before it: each week is judged by its own bars
    early, late = days("2026-11-02", "2026-11-20"), days("2026-11-23", "2026-11-27")
    win = lambda ds: study({"type": "sessions", "windows": [{"start": "09:00", "end": "16:00"}]}, bar_minutes=30, period={"start": str(ds[0]), "end": str(ds[-1])})  # noqa: E731
    for name, a, z in (("few whole", early, late), ("few short", late, early)):
        m = of_bars(tmp_path / name.replace(" ", ""), (30, pl.concat([hourly(a, minutes=30), hourly(z, first="08:00", minutes=30)]).sort("ts")))
        assert ran(win(z), m)["trade_dates"]["used"] == len(z), name
        assert list(refused(win(a), m)) == ["measure.windows[0].start"], name
    # the same for bars that start at half past in some weeks and on the hour in others
    at = lambda ds: {**AT("10:00"), "exits": {"flat_at": "15:00"}, "period": {"start": str(ds[0]), "end": str(ds[-1])}}  # noqa: E731
    for name, a, z in (("few on the hour", early, late), ("few at half past", late, early)):
        m = of_bars(tmp_path / name.replace(" ", ""), (60, pl.concat([hourly(a), hourly(z, first="09:00")]).sort("ts")))
        assert len(ran(at(z), m)["_trades"]) == len(z), name
        assert set(refused(at(a), m)) == {"entry.at", "exits.flat_at"}, name


def test_a_day_on_which_a_window_lacks_its_first_or_last_bar_is_left_out_by_name(tmp_path):
    # ten days of 30-minute bars from 09:00 to 16:30; the first two begin at 09:30, the third ends at 16:00
    whole = [hourly(HALF[:2], minutes=30, until="16:30"), hourly(HALF[2:3], first="09:00", minutes=30), hourly(HALF[3:], first="09:00", until="16:30", minutes=30)]
    m = of_bars(tmp_path, (30, pl.concat(whole).sort("ts")))
    win, day = {"start": "09:00", "end": "16:30"}, {"start": "09:30", "end": "16:00"}
    rec = ran(study({"type": "sessions", "windows": [win]}, bar_minutes=30), m)
    assert rec["trade_dates"]["used"] == 7 and rec["left_out"] == {"window_incomplete": 3}
    assert ran(study({"type": "sessions", "windows": [day]}, bar_minutes=30), m)["trade_dates"]["used"] == 10
    broke = ran(backtest(bar_minutes=30, entry={"type": "on_break", "of": {"start": "09:00", "end": "10:30"}, "watch": {"start": "10:30", "end": "16:00"}, "side": "high"}, exits={"flat_at": "16:00"}), m)
    assert len(broke["_trades"]) == 8 and broke["entries"]["skipped"] == {"incomplete_window": 2}
    first = ran(study({"type": "opening_range", "start": "09:30", "minutes": 60, "until": "16:30"}, bar_minutes=30), m)
    assert first["trade_dates"]["used"] == 9 and first["left_out"] == {"window_incomplete": 1}


def test_a_window_with_a_bar_missing_on_some_days_is_measured_on_the_others(tmp_path):
    whole = hourly(HALF, first="09:00", minutes=30)
    m = of_bars(tmp_path, (30, clocks(whole, ("09:00", "09:30"), on=HALF[:3])))
    assert ran(study({"type": "sessions", "windows": [{"start": "09:00", "end": "16:00"}]}, bar_minutes=30), m)["trade_dates"]["used"] == len(HALF) - 3
    # a session of which hardly a bar is stored is left out by its name, and the others are answered
    r = ran(study({"type": "sessions", "windows": ["london", {"start": "09:00", "end": "16:00"}]}, bar_minutes=30), m)
    assert r["status"] == "confirmed" and "London could not be compared" in words.conclusion(r)["second"]


def test_a_stored_window_longer_than_the_stored_day_is_marked(tmp_path):
    m = of_bars(tmp_path, (30, hourly(HALF, minutes=30)))
    r = ran(study({"type": "sessions", "windows": [{"start": "09:30", "end": "16:00"}]}, bar_minutes=30), m)
    assert not told(r, "v14-futures-off-clock", m)
    r["plan"]["measure"]["windows"][0]["start"]["clock"] = "09:00"  # what Strata 13 took and measured from 09:30
    assert [x[:16] for x in told(r, "v14-futures-off-clock", m)] == ["May be affected:"]


def test_a_stored_result_with_a_day_that_lacked_the_first_or_last_bar_of_a_window_is_marked(tmp_path):
    whole = hourly(HALF, first="09:00", minutes=30)
    win = {"type": "sessions", "windows": [{"start": "09:00", "end": "16:00"}]}
    first, until = {"type": "opening_range", "start": "09:00", "minutes": 60, "until": "16:00"}, {"type": "opening_range", "start": "09:00", "minutes": 60, "until": "15:30"}
    broke = backtest(bar_minutes=30, entry={"type": "on_break", "of": {"start": "09:00", "end": "11:30"}, "watch": {"start": "11:30", "end": "16:00"}, "side": "high"}, exits={"flat_at": "16:00"})
    for name, gone, marked in (("whole", [], []), ("one in the middle", [("12:00", "12:30")], []), ("the first of one day", [("09:00", "09:30")], [win, broke]), ("the last of one day", [("15:30", "16:00")], [win, first])):
        df = whole
        for cut in gone:
            df = clocks(df, cut, on=HALF[4:5])
        m = of_bars(tmp_path / name.replace(" ", "-"), (30, df))
        for p in (win, first, until, broke):
            said = told(ran(p if p is broke else study(p, bar_minutes=30), m), "v14-futures-off-clock", m)
            assert [x[:16] for x in said] == (["May be affected:"] if p in marked else []), (name, p)
        assert told(ran(study(win, bar_minutes=30), m), "v14-futures-off-clock", None)  # without the bars it cannot be told


def test_a_stored_result_that_entered_such_an_hour_late_is_marked(tmp_path):
    odd = [date(2026, 10, 28)]
    m = of_bars(tmp_path, (1, clocks(drawn(HALF, NINE, minutes=1), ("10:00", "10:40"), on=odd)))
    at = lambda clock: backtest(bar_minutes=60, entry={"type": "at_time", "at": clock}, exits={"flat_at": "15:00"}, **FREE)  # noqa: E731
    r = ran(at("10:00"), m)
    assert not told(r, "v14-futures-off-clock", m)  # none of its entries was made in such an hour
    r["_trades"].append({**r["_trades"][0], "trade_date": "2026-10-28", "entry_time": "2026-10-28T14:00:00Z", "entry_price": 21200.0})  # what Strata 13 did
    assert [x[:16] for x in told(r, "v14-futures-off-clock", m)] == ["May be affected:"]
    s = ran(study({"type": "excursion", "entries": {"type": "at_time", "at": "10:00"}, "horizon": {"until": "15:00"}}, bar_minutes=60), m)
    assert not told(s, "v14-futures-off-clock", m)
    s["_rows"].append({**s["_rows"][0], "trade_date": "2026-10-28", "time": "2026-10-28T14:00:00Z"})
    assert [x[:16] for x in told(s, "v14-futures-off-clock", m)] == ["May be affected:"]


# ----------------------------------------------------------------------------- a joined history: the days on which it changes to the next contract
def joined(*parts) -> pl.DataFrame:
    """A joined history: quiet 30-minute bars, each part (first, last, price) at its own price, as one contract month trades above the last."""
    return pl.concat([drawn(days(a, z), minutes=30, price=p) for a, z, p in parts])


def into(tmp_path, df, changes=None) -> FuturesStore:
    """Store a file of joined months; `changes`, [(trade date, from, to)], is the table that came with it."""
    from strata.futures import importers
    fs, n = FuturesStore(MarketStore(tmp_path / "m")), len(list(tmp_path.glob("*.csv")))
    df.write_csv(tmp_path / f"{n}.csv", datetime_format="%Y-%m-%dT%H:%M:%SZ")
    if changes is not None:
        first = {d: t for t, d in ((t, (t.astimezone(NY) + timedelta(hours=6)).date()) for t in reversed(df["ts"].to_list()))}
        (tmp_path / f"{n}-changes.csv").write_text("\n".join(["ts,from_contract,to_contract"] + [f"{first.get(d, datetime.combine(d, time(4), UTC)):%Y-%m-%dT%H:%M:%SZ},{a},{b}" for d, a, b in changes]))
    importers.import_file(fs, str(tmp_path / f"{n}.csv"), "NQ", "provider_continuous", label="import", rolls_path=str(tmp_path / f"{n}-changes.csv") if changes is not None else None)
    return fs


def changes_in(fs) -> list[tuple[str, str]]:
    return [(str(r["trade_date"]), r["how"]) for r in fs.rolls(T.SeriesRef("import", "NQ.c.import"), "30m").iter_rows(named=True)]


def test_a_table_of_changes_with_its_dates_written_out_is_read(tmp_path):
    """A column of trade dates written as text ended the import with the words of the program that reads files."""
    from strata.futures import importers
    fs = FuturesStore(MarketStore(tmp_path / "m"))
    joined(("2026-03-09", "2026-03-13", 21000.0), ("2026-03-16", "2026-03-20", 21250.0)).write_csv(tmp_path / "bars.csv", datetime_format="%Y-%m-%dT%H:%M:%SZ")
    (tmp_path / "changes.csv").write_text("ts,trade_date,from_contract,to_contract\n2026-03-15T22:00:00Z,03/16/2026,NQH2026,NQM2026\n")
    importers.import_file(fs, str(tmp_path / "bars.csv"), "NQ", "provider_continuous", label="import", rolls_path=str(tmp_path / "changes.csv"))
    assert changes_in(fs) == [("2026-03-16", "declared")]


HELD = backtest(bar_minutes=30, series={"id": "NQ.c.import"}, entry={"type": "at_time", "at": "10:00"}, account={"max_open_trades": 40},
                exits={"overnight": True, "max_minutes": 43200}, **FREE)  # in every day at 10:00, held for 30 days: 0 points in a quiet market, 250 when it is paid the next contract's price
MARCH, JUNE, SEPTEMBER = (date(2026, 3, 16), "NQH2026", "NQM2026"), (date(2026, 6, 15), "NQM2026", "NQU2026"), (date(2026, 9, 14), "NQU2026", "NQZ2026")
SPRING = joined(("2026-01-05", "2026-03-13", 21000.0), ("2026-03-16", "2026-05-29", 21250.0))
AUTUMN = joined(("2026-06-01", "2026-06-12", 21250.0), ("2026-06-15", "2026-09-11", 21500.0), ("2026-09-14", "2026-10-30", 21750.0))


def test_a_change_of_contract_in_days_without_bars_is_never_paid_as_profit(tmp_path):
    # nothing is stored from 6 to 22 March; the contract that expired on the 20th was 250 points below the next one
    fs = into(tmp_path, joined(("2026-01-05", "2026-03-05", 21000.0), ("2026-03-23", "2026-04-30", 21250.0)))
    r = ran(HELD, fs.m)
    assert r["status"] == "confirmed" and {t["pnl"] for t in r["_trades"]} == {0.0}
    assert changes_in(fs) == [("2026-03-23", "unlocated")] and "Around 1 expiration " in " ".join(r["cautions"])
    # two expirations in one hole are two changes; the bars after it are one new piece
    (tmp_path / "two").mkdir()
    fs = into(tmp_path / "two", joined(("2026-01-05", "2026-02-27", 21000.0), ("2026-06-22", "2026-07-31", 21500.0)))
    r = ran(HELD, fs.m)
    assert {t["pnl"] for t in r["_trades"]} == {0.0} and changes_in(fs) == [("2026-06-22", "unlocated")] * 2 and "Around 2 expirations " in " ".join(r["cautions"])
    assert fs.load(T.SeriesRef("import", "NQ.c.import"), "30m")[0]["segment"].n_unique() == 2
    # a hole on days on which no contract expires changes nothing
    (tmp_path / "none").mkdir()
    fs = into(tmp_path / "none", joined(("2026-04-01", "2026-04-10", 21000.0), ("2026-04-27", "2026-05-15", 21000.0)))
    assert changes_in(fs) == []


def test_two_files_each_with_its_table_of_changes_keep_both(tmp_path):
    into(tmp_path, SPRING, [MARCH])
    fs = into(tmp_path, AUTUMN, [JUNE, SEPTEMBER])
    assert changes_in(fs) == [("2026-03-16", "declared"), ("2026-06-15", "declared"), ("2026-09-14", "declared")]
    r = ran(HELD, fs.m)
    assert {t["pnl"] for t in r["_trades"]} == {0.0} and r["series"]["rolls"] == "declared" and not any("joins contract months" in x for x in r["cautions"])
    # each change closes the trades of the twenty weekdays before it: 30 days on, an older one was due by the Friday
    assert sum(t["exit_reason"] == "roll" for t in r["_trades"]) == 3 * 20


def test_a_file_without_a_table_after_one_with_a_table_is_looked_at_by_size(tmp_path):
    into(tmp_path, SPRING, [MARCH])
    fs = into(tmp_path, AUTUMN)
    assert changes_in(fs) == [("2026-03-16", "declared"), ("2026-06-15", "detected"), ("2026-09-14", "detected")]
    r = ran(HELD, fs.m)
    assert {t["pnl"] for t in r["_trades"]} == {0.0} and r["series"]["rolls"] == "detected"
    assert "for a part of it no table says when it changes from one to the next. 2 changes were found only by the size of a price jump." in " ".join(r["cautions"])
    from strata.futures import quality
    said = {x["kind"]: x["words"] for x in quality.report_dataset(fs, fs.keys("NQ")[0])["findings"]}["rolls"]
    assert "3 roll windows" in said and "1 given by a table that came with a file, 2 located by the size of the price jump, 0 not located" in said
    # a stored result whose series came with a table: marked when its period holds a change that no table names
    old = lambda a, z: told({**r, "period": {"first": a, "last": z}, "series": {**r["series"], "rolls": "declared"}}, "v14-futures-change-by-size", fs.m)  # noqa: E731
    assert [x[:16] for x in old("2026-01-05", "2026-10-30")] == ["May be affected:"] and old("2026-01-05", "2026-05-29") == []
    # the other way round: the table of the later file does not speak for the earlier one
    (tmp_path / "b").mkdir()
    into(tmp_path / "b", SPRING)
    fs = into(tmp_path / "b", AUTUMN, [JUNE, SEPTEMBER])
    assert changes_in(fs) == [("2026-03-16", "detected"), ("2026-06-15", "declared"), ("2026-09-14", "declared")] and {t["pnl"] for t in ran(HELD, fs.m)["_trades"]} == {0.0}


def test_a_table_speaks_for_the_days_of_its_own_file_only(tmp_path):
    # the change falls between the last bar of one file and the first of the next: neither table can hold it
    spring, autumn = pl.concat([SPRING, joined(("2026-06-01", "2026-06-12", 21250.0))]), joined(("2026-06-15", "2026-09-11", 21500.0), ("2026-09-14", "2026-10-30", 21750.0))
    into(tmp_path, spring, [MARCH])
    fs = into(tmp_path, autumn, [SEPTEMBER])
    assert changes_in(fs) == [("2026-03-16", "declared"), ("2026-06-15", "detected"), ("2026-09-14", "declared")] and {t["pnl"] for t in ran(HELD, fs.m)["_trades"]} == {0.0}
    # a table for a file stored before takes the place of the first one on that file's days
    into(tmp_path, spring, [(date(2026, 3, 13), "NQH2026", "NQM2026")])
    assert [x for x in changes_in(fs) if x[1] == "declared"] == [("2026-03-13", "declared"), ("2026-09-14", "declared")]
    # a table as Strata 13 stored it does not say for which days it speaks: an expiration it has no change for is looked at by size
    (tmp_path / "old").mkdir()
    fs = into(tmp_path / "old", pl.concat([SPRING, AUTUMN]), [MARCH])
    f = next((tmp_path / "old").glob("m/**/rolls.parquet"))
    pl.read_parquet(f).select(list(T.ROLL_SCHEMA)).write_parquet(f)
    assert changes_in(FuturesStore(MarketStore(tmp_path / "old" / "m"))) == [("2026-03-16", "declared"), ("2026-06-15", "detected"), ("2026-09-14", "detected")]


# ----------------------------------------------------------------------------- a file that names another month than the one chosen
def about(tmp_path, name=None, column="Symbol", chosen="NQZ2026", kind="contract", file="bars.csv") -> dict[str, str]:
    """What is said of a file, before anything is stored, whose rows carry `name` in `column`."""
    from strata.futures import importers
    df = drawn(days("2026-12-14", "2026-12-18"), minutes=30)
    text = ["Timestamp," + (f"{column}," if name else "") + "Open,High,Low,Close"]
    text += [f"{r['ts']:%Y-%m-%dT%H:%M:%SZ}," + (f"{name}," if name else "") + f"{r['open']},{r['high']},{r['low']},{r['close']}" for r in df.iter_rows(named=True)]
    f = tmp_path / "pending.csv"
    f.write_text("\n".join(text))
    got, _ = importers.tried(str(f), "NQ", kind, name=file, **({"contract": chosen} if kind == "contract" else {"label": "import"}))
    return {x["kind"]: x["words"] for x in got["quality"]["findings"]}


@pytest.mark.parametrize("name", ["NQH27", "NQH7", "NQH2027", "CME_MINI:NQH2027", "@NQH27", "NQ 03-27", "NQ MAR27", "NQZ25", "NQZ5", "202703", "H27"])
def test_rows_of_another_contract_month_are_said_before_they_are_stored(tmp_path, name):
    got = about(tmp_path, name)
    which = "December 2025" if "Z" in name else "March 2027"
    assert got["other_month"] == (f"the file names its rows {name}, which is {which}, and you chose NQZ2026, December 2026: storing them there would put the prices of one contract month among "
                                  "those of another, and the difference between the two would count as a move of the price")


@pytest.mark.parametrize("name", ["NQZ26", "NQZ6", "NQZ2026", "CME_MINI:NQZ2026", "NQ 12-26", "NQ DEC26", "NQZ26.CME", "202612", "20261218", "NQ", "CME_MINI:NQ", "anything", None])
def test_rows_of_the_chosen_month_or_of_no_month_are_stored_without_a_word(tmp_path, name):
    assert not {"other_month", "joined_name", "other_name"} & set(about(tmp_path, name))


@pytest.mark.parametrize("name", ["NQ1!", "CME_MINI:NQ1!", "NQ=F", "@NQ", "/NQ", "NQ.c.0", "NQ.v.0", "NQ ##-##", "NQ1"])
def test_a_history_joined_from_months_is_not_stored_as_one_contract_without_a_word(tmp_path, name):
    got = about(tmp_path, name)
    assert got["joined_name"] == (f"the file names its rows {name}, a name for contract months joined into one history, and you chose one contract month: where it goes from one month "
                                  "to the next, the difference between the two would count as a move of the price")
    assert not {"joined_name", "other_month"} & set(about(tmp_path, name, kind="provider_continuous"))


def test_the_month_is_also_read_from_a_second_column_and_from_the_files_own_name(tmp_path):
    for column in ("raw_symbol", "Contract", "localSymbol"):
        assert "other_month" in about(tmp_path, "NQH7", column=column), column
    # TradingView writes the name of the chart into the file's name, not into its rows; NinjaTrader too
    assert about(tmp_path, file="CME_MINI_NQ1!, 30.csv")["joined_name"].startswith("the file's name says NQ1!, a name for contract months joined")
    for file in ("CME_MINI_NQH2027, 30.csv", "NQ 03-27.Last.txt", "NQH27.csv"):
        assert about(tmp_path, file=file)["other_month"].startswith("the file's name says NQ"), file
    # H4 and M15 are bar sizes, and 09-16 are hours
    for file in ("NQ_M15.csv", "NQM30.csv", "NQH4.csv", "NQ_H1.csv", "NQ 09-16.csv", "NQ 5min.csv", "NQZ2026.csv", "NQ 12-26.Last.txt", "ESZ26 and NQZ26.csv"):
        assert not {"other_month", "joined_name"} & set(about(tmp_path, file=file)), file
    # what the rows say goes before what the file is called
    assert not {"other_month", "joined_name"} & set(about(tmp_path, "NQZ6", file="CME_MINI_NQ1!, 30.csv"))


def test_the_page_hands_on_the_files_name(tmp_path):
    from strata import config
    from strata.futures import web
    before = config.get_settings().data_dir
    config.override_settings(data_dir=tmp_path / "data")
    try:
        df = drawn(days("2026-12-14", "2026-12-18"), minutes=30)
        data = "\n".join(["Timestamp,Open,High,Low,Close"] + [f"{r['ts']:%Y-%m-%dT%H:%M:%SZ},{r['open']},{r['high']},{r['low']},{r['close']}" for r in df.iter_rows(named=True)]).encode()
        p = web.preview_import("CME_MINI_NQ1!, 30.csv", data, {"root": "NQ", "kind": "contract", "contract": "NQZ2026", "tz": "UTC"})
        assert "joined_name" in {x["kind"] for x in p["quality"]["findings"]}
    finally:
        config.override_settings(data_dir=before)


# ----------------------------------------------------------------------------- what single bars leave open, and the word "about"
def told_of(hit: int, stopped: int, both: int, iv, base: float) -> str:
    return words.conclusion(passed(hit, stopped, both, iv, base=base))["lead"]


def test_about_as_often_is_not_said_when_the_open_bars_could_make_it_more_or_less(tmp_path):
    # 35 targets, 46 stops and 19 bars that held both, against 33.3%: with all 19 as targets it is 54 in 100, and the range moved up by as much begins at 43%
    assert told_of(35, 46, 19, [32.2, 54.2], 100 / 3) == "The target came first 35 times in 81 (43.2%)."
    # the other way: all of them stops makes it 35 in 100, and a range that ends below 50%
    assert told_of(35, 46, 19, [32.2, 54.2], 50.0) == "The target came first 35 times in 81 (43.2%)."
    # one open bar in 82 can turn nothing here: 43.2% becomes 42.7% or 43.9%
    assert "about as often as" in told_of(35, 46, 1, [32.2, 54.2], 50.0) and "about as often as" in told_of(35, 46, 1, [32.2, 54.2], 100 / 3)
    # and where the answer is "more" or "less" the rule is what it was
    assert "more often than" in told_of(33, 14, 3, [57.0, 83.9], 50.0) and "less often than" in told_of(14, 33, 3, [16.1, 43.0], 50.0)


def test_no_word_against_chance_can_be_turned_round_by_the_open_bars():
    """Every split of 100 entries into targets, stops and open bars: what is said of the share holds however the open ones fall."""
    def verdict(k, n):
        p = 100 * k / n
        w = 1.96 * (p * (100 - p) / n) ** .5
        return p, (p - w, p + w)
    wrong = []
    for both in range(0, 41, 4):
        for hit in range(5, 96 - both, 3):
            p, iv = verdict(hit, 100 - both)
            for base in (100 / 3, 50.0):
                than = words._against(p, iv, base, float(hit), float(hit + both))
                for k in range(hit, hit + both + 1):  # so many of the open ones were targets
                    q, (a, z) = verdict(k, 100)
                    true = "more often than" if a > base + 1e-9 else "less often than" if z < base - 1e-9 else "about as often as"
                    if than is not None and than != true and min(abs(a - base), abs(z - base)) > .25:  # a quarter of a point: a share of its own has a width of its own
                        wrong.append((hit, both, base, k, than, true))
    assert not wrong, wrong[:5]


# ----------------------------------------------------------------------------- a share near 0 or 100%, from few days
def outcomes(per_day: list[str]) -> list[dict]:
    """Rows of a target-or-stop study: one string a trade date, "T" a target, "S" a stop."""
    return [{"trade_date": str(date(2026, 1, 1) + timedelta(days=k)), "outcome": {"T": "target", "S": "stop"}[x], "side": "long"} for k, day in enumerate(per_day) for x in day]


def spread(hits: int, n: int) -> list[str]:
    """`n` days, `hits` of them targets, spread evenly."""
    return ["T" if (k + 1) * hits // n > k * hits // n else "S" for k in range(n)]


TEN_UP = study({"type": "first_passage", "entries": {"type": "at_time", "at": "09:30"}, "target": 10, "stop": 100, "horizon": {"until": "16:00"}, "side": "long"})
OF_SHARE = T.FuturesStudy.model_validate(TEN_UP)


def test_a_share_near_all_of_few_days_is_not_said_to_beat_chance(tmp_path):
    # forty days: on 39 the target 10 points up comes first, on one the stop 100 points down. A price without drift does as much 11 times in 100
    ds = days("2026-09-14", "2026-11-06")
    m = of_bars(tmp_path, (5, drawn(ds, {str(d): {"09:40": (21000.0, 21011.0, 20999.0, 21000.0) if k != 20 else (21000.0, 21001.0, 20899.0, 21000.0)} for k, d in enumerate(ds)})))
    r = ran(TEN_UP, m)
    assert r["status"] == "confirmed" and (r["figures"]["all"]["target_first"], r["figures"]["all"]["stop_first"]) == (39, 1)
    # the exact 95% range of 39 in 40 is 86.84% to 99.94%; redrawing the dates gave 91.1% to 100%, and the wider end of each is taken
    assert r["intervals"]["target_first_percent"] == [pytest.approx(86.84, abs=.01), 100.0]
    said = words.conclusion(r)
    assert said["lead"] == "The target came first 39 times in 40 (97.5%), about as often as a price without any drift would do it."


def test_what_chance_alone_gives_is_called_more_or_less_at_most_five_times_in_a_hundred():
    from math import comb

    from strata.futures import studies
    for n, base in ((40, 1000 / 11), (67, 5.0), (25, 50.0)):
        q, wrong = base / 100, 0.0
        for k in range(n + 1):
            chance = comb(n, k) * q ** k * (1 - q) ** (n - k)
            if chance > 1e-4:
                than = words._against(100 * k / n, tuple(studies.interval(outcomes(spread(k, n)), "target_first_percent", OF_SHARE)), base)
                wrong += chance * (than != "about as often as")
        assert wrong <= .05, (n, base, wrong)


def test_the_exact_range_counts_what_the_cases_of_a_day_amount_to():
    from strata.futures import studies, studies_ref
    ranges = lambda per_day: (studies.exact_ranges(outcomes(per_day), OF_SHARE), studies_ref.exact_ranges(outcomes(per_day), OF_SHARE))  # noqa: E731
    one = ranges(spread(39, 40))[0]["target_first_percent"]
    # ten entries a day that all come out as the day does are no more than one a day
    assert ranges([x * 10 for x in spread(39, 40)])[0]["target_first_percent"] == pytest.approx(one, abs=1e-6)
    # ten entries a day of which one is a stop, whatever the day: as good as 400 cases, 360 of them targets
    many = ranges(["TTTTSTTTTT"] * 20 + ["TTTTTTTTTT", "TTTTSTTTTS"] * 10)[0]["target_first_percent"]
    assert many == pytest.approx([86.63, 92.76], abs=.01)
    # all alike: the bound for so many days, as before
    assert ranges(["TTT"] * 20)[0]["target_first_percent"] == pytest.approx([83.157, 100.0], abs=.001)
    # each calculation works it out its own way: a beta quantile, and the sum of the binomial chances
    import random
    r = random.Random(4)
    for _ in range(60):
        p, n = r.choice((.03, .2, .5, .8, .97)), r.randint(15, 90)
        a, b = ranges(["".join("T" if r.random() < p else "S" for _ in range(r.choice((1, 1, 2, 7)))) for _ in range(n)])
        assert a["target_first_percent"] == pytest.approx(b["target_first_percent"], abs=1e-7)


def test_a_move_of_many_digits_is_the_same_move_for_both_calculations(tmp_path):
    ds = days("2026-10-12", "2026-11-06")
    m = of_bars(tmp_path, (5, drawn(ds, {str(d): {"09:40": (21000.0, 21011.0, 20999.0, 21000.0)} for d in ds})))
    r = ran(study({"type": "time_to_move", "entries": {"type": "at_time", "at": "09:30"}, "moves": [5, 10000.25], "direction": "either", "horizon": {"until": "16:00"}}), m)
    assert r["status"] == "confirmed", r["check"]
    assert r["intervals"]["reached_percent:5"][1] == 100.0 and r["intervals"]["reached_percent:10000.2"][0] == 0.0   # its name holds six digits


def test_a_range_on_which_the_two_calculations_differ_withholds_the_result(tmp_path, monkeypatch):
    from strata.futures import studies_ref
    ds = days("2026-10-12", "2026-11-06")
    m = of_bars(tmp_path, (5, drawn(ds, {str(d): {"09:40": (21000.0, 21011.0, 20999.0, 21000.0)} for d in ds})))
    assert ran(TEN_UP, m)["status"] == "confirmed"
    monkeypatch.setattr(studies_ref, "exact_ranges", lambda rows, plan: {"target_first_percent": [80.0, 100.0]})
    assert ran(TEN_UP, m)["status"] == "withheld"


# ----------------------------------------------------------------------------- parts of the day that move alike
def windows_of(tmp_path, morning: list[int], afternoon: list[int], measure: dict, n=20) -> dict:
    """On trade date k the price goes `morning[k]` points up and back at 10:00 and `afternoon[k]` at 14:00 (in turn); else a point up and one down, so
    that the high to low of a window is one more."""
    ds = days("2026-10-05", "2026-12-04")[:n]
    up = lambda x: (21000.0, 21000.0 + x, 21000.0, 21000.0)  # noqa: E731
    r = ran(study(measure), of_bars(tmp_path, (5, drawn(ds, {str(d): {"10:00": up(morning[k % len(morning)]), "14:00": up(afternoon[k % len(afternoon)])} for k, d in enumerate(ds)}))))
    assert r["status"] == "confirmed"
    return r


TWO = {"type": "sessions", "windows": ["ny_morning", "ny_afternoon"]}
UNSURE = "Which of the two moves more is not certain from these 20 days."


def test_two_sessions_that_move_alike_are_not_said_to_differ(tmp_path):
    from strata.plan import library
    r = windows_of(tmp_path, [30, 50], [50, 28], TWO)     # 41 points on average against 40, and on every second day the other way round
    said = words.conclusion(r)
    assert said["lead"] == "On an average day NQ moved 41 points from high to low in the New York morning and 40 in the New York afternoon."
    assert said["why"].startswith(UNSURE) and "the size of the move differs" not in said["why"]
    assert library._lead_of(r) == said["lead"]            # the Library's list leads with the same words
    assert UNSURE in R.headline(r)                        # and so does the line the assistant reads
    r = windows_of(tmp_path / "b", [60, 80], [30, 28], TWO)
    said = words.conclusion(r)
    assert said["lead"] == "NQ moves most in the New York morning: 71 points from high to low on an average day, against 30 in the New York afternoon."
    assert "not certain" not in (said["why"] or "") and "not certain" not in R.headline(r)


def test_of_three_sessions_the_two_that_move_alike_stand_against_the_one_that_does_not(tmp_path):
    r = windows_of(tmp_path, [30, 50], [50, 28], {"type": "sessions", "windows": ["london", "ny_afternoon", "ny_morning"]})
    said = words.conclusion(r)
    assert said["lead"] == "On an average day NQ moved 41 points from high to low in the New York morning and 40 in the New York afternoon, against 2 in London."
    assert said["why"].startswith(UNSURE)


def test_windows_of_ones_own_are_named_by_their_times(tmp_path):
    own = {"type": "sessions", "windows": [{"start": "10:00", "end": "11:00"}, {"start": "14:00", "end": "15:00"}]}
    said = words.conclusion(windows_of(tmp_path, [30, 50], [50, 28], own))
    assert said["lead"] == "On an average day NQ moved 41 points from high to low from 10:00 to 11:00 New York time and 40 from 14:00 to 15:00 New York time."
    assert said["second"].startswith("It ended higher than it began on 0.0% of days from 10:00 to 11:00 New York time, ")
    said = words.conclusion(windows_of(tmp_path / "b", [60, 80], [30, 28], own))
    assert said["lead"] == "NQ moves most from 10:00 to 11:00 New York time: 71 points from high to low on an average day, against 30 from 14:00 to 15:00 New York time."
    assert [words.during(x) for x in ("asia", "09:00 Asia/Tokyo to 02:00 America/New_York", "09:00 Asia/Tokyo to 15:00 Asia/Tokyo", "late morning")] == \
        ["in Asia", "from 09:00 Tokyo time to 02:00 New York time", "from 09:00 to 15:00 Tokyo time", "in late morning"]


def test_one_session_alone_does_not_move_most(tmp_path):
    r = windows_of(tmp_path, [30, 50], [50, 28], {"type": "sessions", "windows": ["ny_morning"]})
    assert words.conclusion(r)["lead"] == "On an average day NQ moved 41 points from high to low in the New York morning."


def test_few_days_are_said_to_be_few_beside_two_sessions(tmp_path):
    r = windows_of(tmp_path, [60, 80], [30, 28], TWO, n=6)
    said = words.conclusion(r)
    assert said["lead"] == "On these 6 days NQ moved most in the New York morning: 71 points from high to low on average, against 30 in the New York afternoon." and said["why"] == words.NOT_SAID


def test_a_part_of_the_day_that_only_some_days_have_is_not_said_to_move_less(tmp_path):
    # twenty days, but bars in the afternoon on ten of them only: the two can be held against each other on ten days, too few to say more than what was
    ds = days("2026-10-05", "2026-10-30")
    up = lambda x: (21000.0, 21000.0 + x, 21000.0, 21000.0)  # noqa: E731
    df = drawn(ds, {str(d): {"10:00": up(60 + 20 * (k % 2)), "14:00": up(28)} for k, d in enumerate(ds)})
    said = words.conclusion(ran(study(TWO), of_bars(tmp_path, (5, clocks(df, ("12:00", "17:00"), on=ds[:10])))))
    assert said["lead"] == "On these 20 days NQ moved most in the New York morning: 71 points from high to low on average, against 29 in the New York afternoon."
    assert said["why"].startswith(words.NOT_SAID)
    # one hour of ten is missing on ten of the days
    m = of_bars(tmp_path / "hours", (5, clocks(df, ("12:00", "13:00"), on=ds[:10])))
    said = words.conclusion(ran(study({"type": "time_profile", "bucket_minutes": 60, "window": {"start": "05:00", "end": "15:00"}}), m))
    assert said["lead"] == "On these 20 days NQ moved most in the hour from 10:00 New York: 71 points from high to low on average." and said["why"] == words.NOT_SAID


def test_two_sessions_of_one_size_are_said_to_differ_at_most_five_times_in_a_hundred():
    import numpy as np

    from strata.futures import intervals
    nr, k = np.random.default_rng(12), 4
    said = 0
    for _ in range(300):
        x = nr.gamma(6, 10, size=(60, 1)) * nr.gamma(20, 1 / 20, size=(60, k))   # four sessions of one size, on wild days and on quiet ones
        top = int(np.argmax(x.mean(0)))
        said += any(a[0] > 0 for a in intervals.ahead(x[:, top], np.delete(x, top, 1)))
    assert said <= 15 + 7   # five in a hundred, and what 300 tries can add to it


def test_hours_that_move_alike_are_named_beside_the_one_that_moved_furthest(tmp_path):
    hours = {"type": "time_profile", "bucket_minutes": 60, "window": {"start": "10:00", "end": "15:00"}}
    said = words.conclusion(windows_of(tmp_path, [30, 50], [50, 28], hours))
    assert said["lead"] == "NQ moved furthest in the hour from 10:00 New York, 41 points from high to low on an average day, but one other hour may move as far."
    assert said["why"] == "That is the hour from 14:00: which of the two moves more is not certain from these 20 days."
    said = words.conclusion(windows_of(tmp_path / "b", [60, 80], [30, 28], hours))
    assert said["lead"] == "NQ moves most in the hour from 10:00 New York: 71 points from high to low on an average day." and said["why"] is None
    said = words.conclusion(windows_of(tmp_path / "c", [60, 80], [30, 28], hours, n=6))
    assert said["lead"] == "On these 6 days NQ moved most in the hour from 10:00 New York: 71 points from high to low on average." and said["why"] == words.NOT_SAID


# ----------------------------------------------------------------------------- luck, when a bar was unclear
def told_of_trades(net, other, unclear, average=None, traded=30, n=30) -> str:
    """The sentence under a backtest's figures: `net` with the unclear bars counted as stops, `other` with them counted as targets."""
    return words.conclusion({"status": "confirmed", "kind": "backtest", "symbol": "NQ", "plan": {"direction": "long"}, "intervals": {"average_trade": average} if average else {},
                             "figures": {"trades": n, "net_pnl": net, "net_pnl_optimistic": other, "ambiguous_trades": unclear, "total_costs": 10.0, "before_costs": net + 10},
                             "equity": [{"trade_date": f"d{k}", "trades": 1 if k < traded else 0, "realised": 1.0} for k in range(max(traded, 15))]})["why"]


LUCK = "The average trade is too close to zero, for how much the trades vary, to tell this from luck."


def test_an_unclear_bar_does_not_silence_the_sentence_about_luck():
    one = "In 1 trade one bar held both the stop and the target. It counts here as a stop; the other way round the result is $3,400."
    assert told_of_trades(2766.0, 3400.0, 1, [-72.0, 244.0]) == f"{one} {LUCK}"
    assert told_of_trades(2766.0, 3400.0, 1, None, traded=4) == f"{one} 4 days with a trade are too few to tell this from luck."
    assert told_of_trades(2766.0, 3400.0, 1, [20.0, 160.0]) == f"{one} The average trade is above zero by more than chance usually gives, in one short stretch of one market."
    turned = told_of_trades(-500.0, 700.0, 2, [-60.0, 30.0])
    assert turned.endswith(f"so these bars cannot say whether it makes or loses money. {LUCK}")
    assert told_of_trades(2766.0, 2766.0, 1, [-72.0, 244.0]) == LUCK     # nothing hangs on the bar: it is not mentioned


def test_a_loss_beyond_chance_is_said_with_what_the_unclear_bars_leave_of_it():
    # 30 trades lose $100 each on average, the range -$150 to -$50; the other way round $90 each, or $20 each
    assert told_of_trades(-3000.0, -2700.0, 1, [-150.0, -50.0]).endswith("The average trade lost $100.00, further below zero than chance usually gives.")
    for other in (-600.0, 300.0):
        said = told_of_trades(-3000.0, other, 5, [-150.0, -50.0])
        assert said.endswith("As counted here the average trade lost $100.00, further below zero than chance usually gives; the other way round it did not.")


# ----------------------------------------------------------------------------- an import that came in between
@pytest.fixture
def page(tmp_path):
    """The futures page's import, on a store of its own."""
    from strata import config
    from strata.futures import web
    before = config.get_settings().data_dir
    config.override_settings(data_dir=tmp_path / "data")
    try:
        yield web
    finally:
        config.override_settings(data_dir=before)


def test_a_file_that_would_now_change_prices_it_was_not_said_to_change_is_not_stored(page):
    week, later = days("2026-12-07", "2026-12-11"), days("2026-12-14", "2026-12-15")

    def text(up=lambda k: 0.0, on=week) -> bytes:
        """The same half hours; the k-th one `up(k)` points higher."""
        bars = drawn(on, minutes=30).iter_rows(named=True)
        return "\n".join(["Timestamp,Open,High,Low,Close"] + [f"{r['ts']:%Y-%m-%dT%H:%M:%SZ}," + ",".join(str(r[c] + up(k)) for c in ("open", "high", "low", "close")) for k, r in enumerate(bars)]).encode()

    read = lambda data: page.preview_import("nq.csv", data, {"root": "NQ", "kind": "contract", "contract": "NQZ2026", "tz": "UTC"})  # noqa: E731
    held = lambda: page._fs()._read_stored(page._fs().keys()[0]).sort("ts").select("ts", "close").rows()  # noqa: E731

    def refused_now(token: str, words: str) -> None:
        was = held()
        for tick in (False, True):
            with pytest.raises(page.WebError) as e:
                page.commit_import(token, tick)
            assert e.value.status == 409 and words in e.value.message and "Read the file again" in e.value.message and held() == was
    page.commit_import(read(text())["token"])
    n = len(held())
    same, moved = read(text()), read(text(lambda k: 300.0))
    assert (same["existing"]["replaced_bars"], same["existing"]["other_prices"], moved["existing"]["other_prices"]) == (n, 0, n)
    page.commit_import(moved["token"], True)
    # "all with the same prices", it said: as many bars as before, 300 points away from what is stored now
    refused_now(same["token"], f"would now replace {n:,} of its bars with others at other prices, and you were told of none")
    # as many as it said, but not the ones it said
    page.commit_import(read(text())["token"], True)
    five = read(text(lambda k: 7.0 if k < 5 else 0.0))
    page.commit_import(read(text(lambda k: 7.0 if k < 5 else 9.0 if k < 10 else 0.0))["token"], True)
    refused_now(five["token"], "would now replace 5 of its bars with others at other prices, and they are not the 5 you were told of")
    # read again, it says so, and is stored
    again = read(text())
    assert again["existing"]["other_prices"] == 10
    # what came in between lies on other dates: nothing is refused for that
    page.commit_import(read(text(on=later))["token"])
    page.commit_import(again["token"], True)
    assert {c for _, c in held()} == {21000.0} and len(held()) > n


def test_a_study_of_thirteen_mondays_says_in_its_first_sentence_how_few_they_are(tmp_path):
    ds = days("2026-09-08", "2026-12-08")  # the price is 40 points up for five minutes, at 10:00 on every day
    m = of_bars(tmp_path, (5, drawn(ds, {str(d): {"10:00": (21000.0, 21040.0, 21000.0, 21000.0)} for d in ds})))
    at, until = {"type": "at_time", "at": "09:30"}, {"until": "16:00"}
    for measure, few, enough in (
            ({"type": "sessions", "windows": ["ny_morning"]}, "On these 13 days NQ moved 41 points from high to low on average in the New York morning.",
             "On an average day NQ moved 41 points from high to low in the New York morning."),
            ({"type": "excursion", "entries": at, "horizon": until}, "On these 13 days NQ went 40 points above the entry and 1 below it before the end, on average.",
             "NQ went 40 points above the entry and 1 below it before the end, on average."),
            ({"type": "time_to_move", "entries": at, "moves": [20], "direction": "either", "horizon": until}, "On these 13 days NQ moved 20 points within 35 minutes in the middle case.",
             "NQ moved 20 points within 35 minutes in the middle case."),
            ({"type": "time_profile", "bucket_minutes": 60, "window": {"start": "10:00", "end": "11:00"}}, "On these 13 days NQ moved 41 points from high to low on average in the hour from 10:00 New York.",
             "On an average day NQ moved 41 points from high to low in the hour from 10:00 New York.")):
        mondays, every = ran(study(measure, weekdays=["mon"]), m), ran(study(measure), m)
        assert mondays["trade_dates"]["used"] == 13 and every["trade_dates"]["used"] > 60
        assert (words.conclusion(mondays)["lead"], words.conclusion(every)["lead"]) == (few, enough)


# ----------------------------------------------------------------------------- bars of two sizes in one file
def test_bars_of_two_sizes_in_one_file_are_said_at_the_import(tmp_path):
    import random
    ds, r = days("2026-11-02", "2026-11-13"), random.Random(8)
    minute = drawn(ds, minutes=1)
    clock = pl.col("ts").dt.convert_time_zone("America/New_York")
    day, fifth = (clock.dt.hour().cast(pl.Int32) * 60 + clock.dt.minute()).is_between(570, 959), pl.col("ts").dt.minute() % 5 == 0

    def found(name: str, df: pl.DataFrame) -> dict[str, str]:
        from strata.futures import importers
        path = tmp_path / f"{name}.csv"
        df.select(pl.col("ts").dt.strftime("%Y-%m-%dT%H:%M:%SZ").alias("Timestamp"), "open", "high", "low", "close", "volume").write_csv(path)
        got = importers.import_file(FuturesStore(MarketStore(tmp_path / name)), str(path), "NQ", "contract", contract="NQZ2026")
        assert "/1m/" in got["dataset"]
        return {x["kind"]: x["words"] for x in got["quality"]["findings"]}

    night = found("night", minute.filter(day | fifth))      # by the minute from 09:30 to 16:00, else every fifth minute
    # on ten days 16 whole hours of 12 bars: 18:00 to 09:00 and 16:00 to 17:00
    assert night["two_sizes"] == ("1,920 of the 5,880 bars start only every 5 minutes, such as those from 18:00 New York time on 2026-11-01: they look like 5-minute bars among "
                                  "1-minute ones, and are read as 1-minute bars. Export the file in one bar size to be sure")
    assert "minutes without a trade" not in night["missing_bars"]
    later = found("later", minute.filter((pl.col("ts") < datetime(2026, 11, 9, tzinfo=UTC)) | fifth))
    assert "bars start only every 5 minutes, such as those from 19:00 New York time on 2026-11-08" in later["two_sizes"]
    quiet = found("quiet", minute.filter(pl.Series([r.random() < .2 for _ in range(minute.height)])))   # a market with a trade in one minute of five
    assert "two_sizes" not in quiet and "two_sizes" not in found("whole", minute)


# ----------------------------------------------------------------------------- a study in which nothing was decided still says what happened
def _raced(entries: int, neither: int, both: int, finer: str | None = None, side: str = "long") -> dict:
    g = {"entries": entries, "target_first": 0, "stop_first": 0, "both_in_one_bar": both, "neither": neither, "target_first_percent": None}
    return {"kind": "study", "status": "confirmed", "finer_stored": finer, "plan": {"bar_minutes": 5, "measure": {"type": "first_passage", "side": side}}, "figures": {side: g} if side != "both" else {"long": g, "short": g}}


@pytest.mark.parametrize("rec,lead,why", [
    (_raced(1, 1, 0), "Neither level was reached in time after the one entry.", None),
    (_raced(3, 3, 0), "Neither level was reached in time after any of the 3 entries.", None),
    (_raced(1, 0, 1), "After the one entry one bar held both levels, and the bars do not say which came first.", None),
    (_raced(4, 0, 4, "1m"), "After each of the 4 entries one bar held both levels, and 5-minute bars cannot say which came first.", "1-minute bars are stored: choose them to settle most of these."),
    (_raced(5, 3, 2), "No entry was decided: 3 reached neither level in time, and in 2 one bar held both levels, where the bars do not say which came first.", None),
    (_raced(2, 2, 0, side="both"), "Neither level was reached in time after any of the 4 entries.", None)])
def test_a_race_that_decided_nothing_says_what_became_of_its_entries(rec, lead, why):
    """The page led with "Target first on n/a of the 0 entries decided by one level first"."""
    got = words.conclusion(rec)
    assert (got["lead"], got["why"]) == (lead, why) and got["asked"] is got["benchmark"] is None


def _broke(ends: tuple, **all_) -> dict:
    return {"kind": "study", "status": "confirmed", "plan": {"bar_minutes": 5, "measure": {"type": "level_break", "of": {"session": "asia"}}},
            "figures": {**{e: {"dates": 3, "broken": all_["broken"]} for e in ends}, "all": {"dates": 3 * len(ends), "continuation_percent": None, **all_}}}


@pytest.mark.parametrize("rec,lead", [
    (_broke(("high",), broken=0), "The high of Asia was not broken on any of the 3 days."),
    (_broke(("high", "low"), broken=0), "Neither the high nor the low of Asia was broken on any of the 3 days."),
    (_broke(("high",), broken=2, neither=2), "After none of the 2 breaks did the price go on or turn back far enough in time."),
    (_broke(("high",), broken=1, both_in_one_bar=1), "The one break was not settled: one bar held both what goes on and what turns back.")])
def test_a_level_that_was_never_broken_or_never_settled_is_told_in_words(rec, lead):
    assert words.conclusion(rec)["lead"] == lead


def test_a_race_both_ways_leads_with_its_counts():
    """A share alone hides how many entries it rests on: "30.0% of the time for a long and 22.2% for a short"."""
    g = lambda k, n: {"entries": 67, "target_first": k, "stop_first": n - k, "both_in_one_bar": 0, "neither": 67 - n, "target_first_percent": 100 * k / n}  # noqa: E731
    got = words.conclusion({"kind": "study", "status": "confirmed", "plan": {"bar_minutes": 1, "measure": {"type": "first_passage", "side": "both"}}, "figures": {"long": g(15, 50), "short": g(12, 54)}})
    assert got["lead"] == "The target came first in 15 of 50 longs (30.0%) and in 12 of 54 shorts (22.2%)."
