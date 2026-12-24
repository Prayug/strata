"""Corrections from the adversarial review of strata.futures (review key "futures", F1..F12), each pinned on hand-built bars.

Every frame here is SYNTHETIC: prices made up so that the answer can be worked out by hand, written beside each test. Backtests run
through `engine.run` and studies through `studies.run`, so every answer is also the agreement of the two independent calculations.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from strata.futures import engine, run as R, studies
from strata.futures import types as T

NY = ZoneInfo("America/New_York")
UTC = timezone.utc
NQ = T.BUILTIN_SPECS["NQ"]  # $20 a point, tick 0.25; default costs: 1 tick of slippage on market and stop fills, $2.25 a side


def info(bar_minutes: int = 5) -> T.SeriesInfo:
    return T.SeriesInfo(provider="synthetic", series_id="NQZ2026", root="NQ", kind="contract", res=f"{bar_minutes}m", bar_seconds=bar_minutes * 60,
                        contract="NQZ2026", synthetic=True)


def bars(start_ny: datetime, prices: list, minutes: int = 5) -> list[tuple]:
    """Consecutive SYNTHETIC bars from a New York wall-clock start. A price is a number (a flat bar) or (open, high, low, close)."""
    t = start_ny.replace(tzinfo=NY).astimezone(UTC)
    out = []
    for p in prices:
        o, h, l, c = (p, p, p, p) if isinstance(p, (int, float)) else p
        out.append((t, float(o), float(h), float(l), float(c)))
        t += timedelta(minutes=minutes)
    return out


def frame(rows: list[tuple], minutes: int = 5) -> pl.DataFrame:
    recs = []
    for ts, o, h, l, c in sorted(rows):
        ny = ts.astimezone(NY)
        td = ny.date() + timedelta(days=1) if ny.hour >= 18 else ny.date()
        recs.append({"ts": ts, "open": o, "high": h, "low": l, "close": c, "volume": 1.0, "open_interest": None, "trade_date": td,
                     "series": "NQZ2026", "contract": "NQZ2026", "segment": 0, "adj": 0.0, "bar_seconds": minutes * 60})
    return pl.DataFrame(recs, schema=T.FRAME_SCHEMA)


def backtest(**kw) -> T.FuturesBacktest:
    base = {"symbol": "NQ", "bar_minutes": 5, "entry": {"type": "at_time", "at": "09:30"}, "direction": "long", "size": {"contracts": 1}}
    return T.FuturesBacktest.model_validate({**base, **kw})


def study(measure: dict, **kw) -> T.FuturesStudy:
    return T.FuturesStudy.model_validate({"symbol": "NQ", "bar_minutes": 5, "measure": measure, **kw})


def confirmed_backtest(f, p) -> dict:
    out = engine.run(f, info(), NQ, p)
    assert out["status"] == "confirmed", out.get("check")
    return out["conservative"]


def confirmed_study(f, p) -> dict:
    out = studies.run(f, info(), NQ, p)
    assert out["check"]["agree"], out["check"]
    return out["result"]


# ----------------------------------------------------------------------------- F1: the daily loss limit counts the trade date's own loss
def test_daily_loss_limit_counts_a_carried_trade_from_its_result_at_the_start_of_the_date_not_from_its_entry():
    """SYNTHETIC. Tue 2026-03-03: long 1 at 100 + 1 tick = 100.25; the date ends at 130: running result (130 - 100.25) x 20 - 2.25 = +592.75.
    Wed: the second bar closes at 100: running result -7.25, so the trade lost 600 during Wednesday. Limit 500: it is closed at that
    bar's close less a tick, 99.75: pnl (99.75 - 100.25) x 20 - 4.50 = -14.50. The old reading (-7.25 since entry) never fired."""
    rows = bars(datetime(2026, 3, 3, 9, 30), [(100, 101, 99, 100), (100, 130, 100, 130), (130, 131, 129, 130)])
    rows += bars(datetime(2026, 3, 4, 9, 30), [(130, 131, 129, 130), (130, 130, 100, 100), (100, 101, 99, 100), (100, 101, 99, 100)])
    out = confirmed_backtest(frame(rows), backtest(exits={"overnight": True}, weekdays=["tue"], account={"daily_loss_limit": 500}))
    (t,) = out["trades"]
    assert (t["exit_reason"], t["exit_time"], t["exit_price"]) == ("daily_loss_limit", "2026-03-04T14:40:00Z", 99.75)
    assert t["pnl"] == pytest.approx(-14.5)


def test_daily_loss_limit_is_not_reached_by_a_loss_carried_from_an_earlier_date():
    """SYNTHETIC (the reviewer's case). Tue: long at 100.25, the date ends at 80: running result -407.25 (limit 500 not reached).
    Wed: 80 -> 74 loses only 6 points = $120 during the date: no limit event; the trade runs to the end of the data at 90:
    exit 90 - 1 tick = 89.75, pnl (89.75 - 100.25) x 20 - 4.50 = -214.50. The old reading closed it at -534.50."""
    rows = bars(datetime(2026, 3, 3, 9, 30), [(100, 101, 99, 100), (100, 100, 80, 80), (80, 81, 79, 80)])
    rows += bars(datetime(2026, 3, 4, 9, 30), [(80, 81, 79, 80), (80, 80, 74, 74), (74, 75, 73, 74), (74, 90, 74, 90)])
    out = confirmed_backtest(frame(rows), backtest(exits={"overnight": True}, weekdays=["tue"], account={"daily_loss_limit": 500}))
    (t,) = out["trades"]
    assert t["exit_reason"] == "end_of_data" and t["pnl"] == pytest.approx(-214.5)


def test_daily_loss_limit_on_one_date_is_unchanged():
    """SYNTHETIC (same-date case, hand-computed by the reviewer): two longs at 100.25 and 99.25; at the third bar's close (90) the open result
    is (90 - 100.25) x 20 - 2.25 + (90 - 99.25) x 20 - 2.25 = -394.50 <= -300: both closed at 89.75, -214.50 and -194.50."""
    rows = bars(datetime(2026, 3, 3, 9, 30), [(100, 100, 99, 99), (99, 99, 95, 95), (95, 95, 90, 90), (90, 91, 89, 90), (90, 120, 90, 120), 120])
    p = backtest(entry={"type": "every", "minutes": 5, "window": {"start": "09:30", "end": "10:00"}}, account={"max_open_trades": 2, "daily_loss_limit": 300})
    out = confirmed_backtest(frame(rows), p)
    assert [(t["exit_reason"], t["pnl"]) for t in out["trades"]] == [("daily_loss_limit", -214.5), ("daily_loss_limit", -194.5)]


# ----------------------------------------------------------------------------- F2: the break bar decides only what came after the break
def _lb_day(d: date, watch: list) -> list[tuple]:
    # the window 09:30-09:45 sets the level: high 100, low 90; the watch window is 09:45-10:00 (three bars)
    return bars(datetime(d.year, d.month, d.day, 9, 30), [(99, 100, 98, 99), (99, 100, 98, 99), (99, 99, 90, 90)] + watch)


LB = {"type": "level_break", "of": {"start": "09:30", "end": "09:45"}, "side": "high", "watch": {"start": "09:45", "end": "10:00"},
      "continuation": 5, "reversal_to": "distance", "reversal": 5}  # continuation level 105, reversal level 95


def test_level_break_bar_that_opened_below_the_level_cannot_decide_a_reversal_with_its_own_low():
    """SYNTHETIC. Level 100, continuation 105, reversal 95.
    Mon: the break bar runs 90 -> 100.25 (its low 90 may come before the break): undecided_in_break_bar (the old code said reversal, 5 min).
    Tue: the break bar opens 99, high 105.5, low 98: continuation decided in the break bar, 5 minutes.
    Wed: the break bar opens 99, high 101, low 98, reaches neither; the next bar falls to 94: reversal, 10 minutes.
    Thu: the break bar opens at 101, beyond the level (a gap), and falls to 94 in the bar: everything in it is after the break: reversal, 5 min.
    Decided: continuation 1, reversal 2, undecided 1: continuation 1/3; bounds 1/4 and (1 + 1)/4; reversal 2/3, bounds 2/4 and 3/4."""
    rows = _lb_day(date(2026, 1, 5), [(90, 100.25, 90, 100.25), (100.25, 110, 100.25, 110), (110, 111, 109, 110)])
    rows += _lb_day(date(2026, 1, 6), [(99, 105.5, 98, 105), 105, 105])
    rows += _lb_day(date(2026, 1, 7), [(99, 101, 98, 101), (101, 101, 94, 94), 94])
    rows += _lb_day(date(2026, 1, 8), [(101, 101, 94, 95), 95, 95])
    r = confirmed_study(frame(rows), study(LB))
    assert [(x["trade_date"], x["outcome"], x["minutes"]) for x in r["rows"]] == [
        ("2026-01-05", "undecided_in_break_bar", None), ("2026-01-06", "continuation", 5.0), ("2026-01-07", "reversal", 10.0), ("2026-01-08", "reversal", 5.0)]
    f = r["figures"]["all"]
    assert (f["broken"], f["continuation_first"], f["reversal_first"], f["both_in_one_bar"], f["undecided_in_break_bar"], f["neither"]) == (4, 1, 2, 0, 1, 0)
    assert f["continuation_percent"] == pytest.approx(100 / 3)
    assert (f["continuation_percent_low"], f["continuation_percent_high"]) == (pytest.approx(25.0), pytest.approx(50.0))
    assert (f["reversal_percent_low"], f["reversal_percent_high"]) == (pytest.approx(50.0), pytest.approx(75.0))
    assert r["baseline"]["driftless_continuation_percent"] == pytest.approx(50.0)  # every break decided or undecided-in-bar, none "neither"


# ----------------------------------------------------------------------------- F3: first passage, the driftless baseline and the headline
def _fp(days: int) -> pl.DataFrame:
    """SYNTHETIC. Entry at the 09:30 open (100), long, target +10, stop -5, horizon to 10:00.
    day 1 target, day 2 stop, day 3 target, day 4 neither (stays inside 98..102)."""
    rows = bars(datetime(2026, 1, 5, 9, 30), [(100, 104, 98, 103), (103, 111, 102, 110), 110, 110, 110, 110])
    rows += bars(datetime(2026, 1, 6, 9, 30), [(100, 101, 94, 95), 95, 95, 95, 95, 95])
    rows += bars(datetime(2026, 1, 7, 9, 30), [(100, 111, 99, 110), 110, 110, 110, 110, 110])
    rows += bars(datetime(2026, 1, 8, 9, 30), [(100, 102, 98, 101), 101, 99, 100, 101, 100])
    keep = {date(2026, 1, 5 + k) for k in range(days)}
    return frame([x for x in rows if x[0].astimezone(NY).date() in keep])


FP = {"type": "first_passage", "entries": {"type": "at_time", "at": "09:30"}, "target": 10, "stop": 5, "side": "long", "horizon": {"until": "10:00"}}


def test_first_passage_driftless_baseline_is_withheld_when_paths_end_undecided():
    """SYNTHETIC. 4 entries, 1 reached neither (25% > 2%): stop / (stop + target) = 33.3% is not the driftless answer with a horizon,
    so the baseline is None and says why; the break-even figure itself stays among the figures."""
    r = confirmed_study(_fp(4), study(FP))
    f = r["figures"]["all"]
    assert (f["entries"], f["target_first"], f["stop_first"], f["neither"]) == (4, 2, 1, 1)
    assert f["break_even_percent"] == pytest.approx(100 * 5 / 15)
    assert r["baseline"]["break_even_percent"] is None and r["baseline"]["words"].startswith("not given")


def test_first_passage_driftless_baseline_is_given_when_every_path_is_decided():
    r = confirmed_study(_fp(3), study(FP))  # SYNTHETIC: the first three dates, all decided
    assert r["figures"]["all"]["neither"] == 0
    assert r["baseline"]["break_even_percent"] == pytest.approx(100 * 5 / 15)


def test_first_passage_headline_names_the_decided_denominator_and_the_undecided():
    """SYNTHETIC counts (the reviewer's real ones: target 28, stop 146, neither 495 of 669): 28 / 174 = 16.1%."""
    rec = {"kind": "study", "plan": {"measure": {"type": "first_passage"}}, "trade_dates": {"used": 67}, "intervals": {},
           "figures": {"all": {"entries": 669, "target_first": 28, "stop_first": 146, "both_in_one_bar": 0, "neither": 495,
                               "target_first_percent": 100 * 28 / 174, "neither_percent": 100 * 495 / 669, "break_even_percent": 100 / 3}},
           "baseline": {"break_even_percent": None, "words": "not given"}}
    h = R.headline(rec)
    assert "Target first on 16.1% of the 174 entries decided by one level first (669 entries, 495 reached neither)" in h
    assert "driftless path" not in h and "no driftless baseline" in h


def test_level_break_headline_gives_the_bounds_when_breaks_could_not_be_ordered():
    rec = {"kind": "study", "plan": {"measure": {"type": "level_break"}}, "trade_dates": {"used": 64}, "intervals": {},
           "figures": {"all": {"dates": 64, "broken": 41, "broken_percent": 100 * 41 / 64, "continuation_first": 11, "reversal_first": 5,
                               "both_in_one_bar": 0, "undecided_in_break_bar": 25, "neither": 0, "reversal_percent": 31.25, "continuation_percent": 68.75,
                               "reversal_percent_low": 100 * 5 / 41, "reversal_percent_high": 100 * 30 / 41}}}
    h = R.headline(rec)
    assert "of the 16 decided" in h and "25 of 41 breaks could not be ordered" in h and "between 12.2% and 73.2%" in h


# ----------------------------------------------------------------------------- F11: the sessions headline says what the figures are
def test_sessions_headline_calls_the_mean_high_above_the_open_by_its_name_and_gives_the_mean_change():
    rec = {"kind": "study", "plan": {"measure": {"type": "sessions"}}, "trade_dates": {"used": 66}, "intervals": {},
           "figures": {"ny_morning": {"dates": 66, "mean_up_points": 179.5, "mean_down_points": 200.7, "mean_change_points": -11.8}}}
    h = R.headline(rec)
    assert "high was 179.5 points above the open and the low 200.7 below; mean change -11.8 points" in h and "mean rise" not in h


# ----------------------------------------------------------------------------- F4: a trade cut by the end of the stored bars says so
def test_a_flat_time_after_the_last_stored_bar_is_named_end_of_data():
    """SYNTHETIC. One date whose bars stop at 09:50 (an unfinished last session); flat at 15:00. The trade is closed at the last bar's close
    because the data stops, not because 15:00 came: end_of_data (the old code named it flat_at)."""
    f = frame(bars(datetime(2026, 3, 3, 9, 30), [(100, 101, 99, 100), 100, 100, (100, 101, 99, 101)]))
    t = confirmed_backtest(f, backtest(exits={"flat_at": "15:00"}))["trades"][0]
    assert (t["exit_reason"], t["exit_time"]) == ("end_of_data", "2026-03-03T14:50:00Z")
    t = confirmed_backtest(f, backtest(exits={"max_minutes": 120}))["trades"][0]
    assert t["exit_reason"] == "end_of_data"
    t = confirmed_backtest(f, backtest())["trades"][0]  # the session's end, 17:00 New York, is hours after the last bar
    assert t["exit_reason"] == "end_of_data"


def test_a_short_date_inside_the_data_is_named_as_one_whose_bars_end_early():
    """SYNTHETIC. The same short first date, then a second date: the first date's last bar is not the end of the data (an early close is not),
    but 15:00 never came either: data_end_early. V13 pinned flat_at here, which said the trade was closed at a time that had no bar."""
    rows = bars(datetime(2026, 3, 3, 9, 30), [(100, 101, 99, 100), 100, 100, (100, 101, 99, 101)])
    rows += bars(datetime(2026, 3, 4, 9, 30), [101, 101])
    t = confirmed_backtest(frame(rows), backtest(exits={"flat_at": "15:00"}, weekdays=["tue"]))["trades"][0]
    assert (t["exit_reason"], t["exit_time"]) == ("data_end_early", "2026-03-03T14:50:00Z")


# ----------------------------------------------------------------------------- F5: mfe counts only what came while the trade was open
def test_mfe_leaves_out_the_exit_bars_high_that_may_come_after_the_stop():
    """SYNTHETIC. Long at 100.25, stop 10 -> 90.25. Bar 1 high 101: running best (101 - 100.25) x 20 - 2.25 = 12.75. Bar 2 opens 100, trades
    89 and 130: the stop fills at 90.00, pnl -209.50; its 130 may come after the stop. mfe 12.75; mfe_upper (130 - 100.25) x 20 - 4.50 = 590.50."""
    f = frame(bars(datetime(2026, 3, 3, 9, 30), [(100, 101, 99, 100), (100, 130, 89, 95), 95]))
    t = confirmed_backtest(f, backtest(exits={"stop": 10}))["trades"][0]
    assert t["exit_reason"] == "stop" and t["pnl"] == pytest.approx(-209.5)
    assert t["mfe"] == pytest.approx(12.75) and t["mfe_upper"] == pytest.approx(590.5)


# ----------------------------------------------------------------------------- F8: risk per contract counts the stop fill's slippage once
def test_risk_per_contract_is_what_a_full_stop_costs():
    """SYNTHETIC. NQ, stop 10 points from the slipped entry: 10 x 20 + one tick 5 + 2 x 2.25 = 209.50, exactly the loss at the stop;
    with $419 of risk two contracts fit (the old 214.50 took one)."""
    f = frame(bars(datetime(2026, 3, 3, 9, 30), [(100, 101, 99, 100), (100, 100, 80, 80), 80]))
    t = confirmed_backtest(f, backtest(exits={"stop": 10}))["trades"][0]
    assert t["risk"] == pytest.approx(209.5) and t["pnl"] == pytest.approx(-209.5) and t["r"] == pytest.approx(-1.0)
    t = confirmed_backtest(f, backtest(exits={"stop": 10}, size={"risk_dollars": 419}))["trades"][0]
    assert t["contracts"] == 2 and t["risk"] == pytest.approx(419.0)


# ----------------------------------------------------------------------------- F6: time_profile groups a window's stretches by position
def test_time_profile_of_a_london_window_groups_by_london_clock_across_the_clock_change_gap():
    """SYNTHETIC. 09:00-10:00 London, 30-minute stretches. Thu 2026-10-22 (London BST, New York EDT) 09:00 London = 04:00 New York;
    Tue 2026-10-27 (London GMT, New York still EDT) 09:00 London = 05:00 New York. Two stretches of two dates each, not four of one."""
    rows = bars(datetime(2026, 10, 22, 4, 0), [100 + k for k in range(12)]) + bars(datetime(2026, 10, 27, 5, 0), [100 - k for k in range(12)])
    w = {"start": {"clock": "09:00", "zone": "Europe/London"}, "end": {"clock": "10:00", "zone": "Europe/London"}}
    r = confirmed_study(frame(rows), study({"type": "time_profile", "bucket_minutes": 30, "window": w}))
    got = sorted((b["bucket"], b["start"], b["start_new_york"], b["dates"]) for b in r["figures"]["buckets"])
    assert got == [(0, "09:00 Europe/London", "04:00 / 05:00", 2), (1, "09:30 Europe/London", "04:30 / 05:30", 2)]


# ----------------------------------------------------------------------------- F7, F9, F10, F12: what a backtest record says about itself
def _record(f, p) -> dict:
    rec = {"kind": "backtest", "plan": p.model_dump(mode="json"), "quality": {}, "period": {"first": None, "last": None},
           "series": {"id": "NQZ2026", "res": "5m", "provider": "synthetic", "kind": "contract", "synthetic": True, "stored_trade_dates": f["trade_date"].n_unique()}}
    R._backtest(rec, p, f, info(), NQ, None)
    return rec


def test_optimistic_account_path_follows_the_optimistic_runs_own_trades():
    """SYNTHETIC. Entries at 09:30 and 09:35, one open at a time, stop 10 and target 10, daily loss limit 200. The 09:30 bar reaches both
    levels: taken as the stop (conservative) the trade loses 209.50, the limit is reached and the 09:35 entry is skipped; taken as the target
    (optimistic) it makes 195.50 and the 09:35 entry is traded. The optimistic account path has two trades, not the conservative one."""
    rows = bars(datetime(2026, 3, 3, 9, 30), [(100, 111, 89, 100), (100, 101, 99, 100), (100, 101, 99, 100), 100])
    p = backtest(entry={"type": "every", "minutes": 5, "window": {"start": "09:30", "end": "09:40"}}, exits={"stop": 10, "targets": [{"distance": 10}]},
                 account={"max_open_trades": 1, "daily_loss_limit": 200})
    rec = _record(frame(rows), p)
    from strata.futures import tools
    cons, opt = tools.account_path(rec, "conservative"), tools.account_path(rec, "optimistic")
    assert [t["pnl"] for t in cons] == [pytest.approx(-209.5)]
    assert [t["entry_time"] for t in opt] == ["2026-03-03T14:30:00Z", "2026-03-03T14:35:00Z"] and opt[0]["pnl"] == pytest.approx(195.5)


def test_backtest_headline_names_commission_and_slippage_and_short_history_note_under_a_year():
    """SYNTHETIC. One trade stopped: commission 2 x 2.25 = 4.50, slippage 2 x 5.00 = 10 (a tick on the entry and on the stop fill, both inside
    the prices); 1 trade date: short history."""
    f = frame(bars(datetime(2026, 3, 3, 9, 30), [(100, 101, 99, 100), (100, 100, 80, 80), 80]))
    rec = _record(f, backtest(exits={"stop": 10}))
    assert "after $4 of commission and $10 of slippage (inside the fill prices)" in rec["headline"]
    assert rec["figures"]["gross_pnl_before_slippage"] - rec["figures"]["total_costs"] == pytest.approx(rec["figures"]["net_pnl"])
    assert any(n.startswith("Short history: 1 trade dates (under about a year)") for n in rec["notes"])


def test_backtest_interval_is_a_moving_block_bootstrap_over_trade_dates():
    """SYNTHETIC equity rows: 20 dates alternately +100 and -100, one trade each. V14 (FU11): the runs of five wrap round and the ends are
    widened by Student's t, from 15 dates on (this test had 12, and none was given only under 10: at that size the old interval held the truth
    about 6 times in 10). By hand: a run of five neighbours sums to +100 or -100, a draw is four runs, so the draws are -400, -200, 0, 200, 400
    with chances 1, 4, 6, 4, 1 in 16 and the 2.5% points are -400 and 400. Widened by t(0.975, 3) / 1.96 x sqrt(4 / 3) = 1.6237 x 1.1547 = 1.8749."""
    eq = [{"trade_date": f"2026-01-{k + 1:02d}", "realised": 100.0 if k % 2 == 0 else -100.0, "trades": 1} for k in range(20)]
    iv = R.backtest_intervals(eq)
    assert iv["net_pnl"] == [pytest.approx(-749.97, abs=0.01), pytest.approx(749.97, abs=0.01)]
    assert iv["average_trade"] == [pytest.approx(-37.50, abs=0.01), pytest.approx(37.50, abs=0.01)]
    assert R.backtest_intervals(eq[:14]) == {}  # under 15 trade dates no interval


def test_one_contract_with_two_half_targets_is_noted():
    """SYNTHETIC (the reviewer's case). One contract, targets 50% at +10 and 50% at +20: the first target closes the one contract."""
    f = frame(bars(datetime(2026, 3, 3, 9, 30), [(100, 101, 99, 100), (100, 112, 100, 111), (111, 125, 110, 124), 124]))
    rec = _record(f, backtest(exits={"targets": [{"distance": 10, "fraction": 0.5}, {"distance": 20, "fraction": 0.5}]}))
    assert [x["reason"] for x in rec["_trades"][0]["fills"]] == ["at_time", "target"]
    assert any(n.startswith("1 trades had too few contracts for the 2 targets") for n in rec["notes"])


def test_a_study_path_cut_by_the_end_of_the_stored_bars_is_left_out_as_incomplete():
    """SYNTHETIC. Entry 09:30, target +10, stop -5, horizon to 10:00. Mon: target at the second bar. Tue, the last stored date: the bars
    stop at 09:40 with nothing reached; 20 minutes of its horizon are missing, so it is left out as path_incomplete, not counted neither."""
    rows = bars(datetime(2026, 1, 5, 9, 30), [(100, 104, 98, 103), (103, 111, 102, 110), 110, 110, 110, 110])
    rows += bars(datetime(2026, 1, 6, 9, 30), [(100, 102, 98, 101), 101])
    r = confirmed_study(frame(rows), study(FP))
    f = r["figures"]["all"]
    assert (f["entries"], f["target_first"], f["neither"]) == (1, 1, 0)
    assert r["left_out"] == {"path_incomplete": 1} and r["left_out_examples"]["path_incomplete"] == ["2026-01-06"]
