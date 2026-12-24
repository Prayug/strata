"""Strata Futures (V13), the execution engine: hand-computed cases.

Every frame here is SYNTHETIC (built in the test, prices invented to make the arithmetic visible). Each case runs through
`engine.run`, so the fast engine and the plain-loop reference must both produce the figure written in the test.
NQ: $20 a point, tick 0.25 ($5); default costs: 1 tick of slippage on market and stop fills, none on targets, $2.25 a side.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import polars as pl
import pytest

from strata.futures import engine, engine_ref
from strata.futures import types as T

NY = ZoneInfo("America/New_York")
NQ, MNQ, RTY = T.BUILTIN_SPECS["NQ"], T.BUILTIN_SPECS["MNQ"], T.BUILTIN_SPECS["RTY"]
D1, D2 = date(2026, 3, 3), date(2026, 3, 4)  # a Tuesday and a Wednesday


def bars(ohlc, d=D1, start="09:30", minutes=5, segment=0, contract="NQZ2026", day2=None, seg2=None):
    """Synthetic bars from `start` New York time on trade date d, one every `minutes`; `day2` continues on the next trade date."""
    rows = []
    for day, seq, seg in ((d, ohlc, segment), (d + timedelta(days=1), day2 or [], segment if seg2 is None else seg2)):
        hh, mm = map(int, start.split(":"))
        t = datetime.combine(day, time(hh, mm), NY).astimezone(timezone.utc)
        for o, h, l, c in seq:
            rows.append({"ts": t, "open": o, "high": h, "low": l, "close": c, "volume": None, "open_interest": None, "trade_date": day,
                         "series": "NQ.b", "contract": contract if seg == segment else "NQH2027", "segment": seg, "adj": 0.0, "bar_seconds": minutes * 60})
            t += timedelta(minutes=minutes)
    return pl.DataFrame(rows, schema=T.FRAME_SCHEMA)


def info(minutes=5):
    return T.SeriesInfo(provider="synthetic", series_id="NQ.b", root="NQ", kind="built_continuous", res=f"{minutes}m", bar_seconds=minutes * 60, synthetic=True)


def plan(**kw):
    base = {"symbol": "NQ", "bar_minutes": 5, "entry": {"type": "at_time", "at": "09:30"}, "direction": "long", "size": {"contracts": 1}}
    base.update(kw)
    return T.FuturesBacktest.model_validate(base)


def confirmed(frame, p, spec=NQ, finer=None, minutes=5):
    out = engine.run(frame, info(minutes), spec, p, finer=finer)
    assert out["status"] == "confirmed", out["check"]["differences"]
    return out


def only_trade(out, which="conservative"):
    tr = out[which]["trades"]
    assert len(tr) == 1
    return tr[0]


# ----------------------------------------------------------------------------- stops, targets, gaps, ticks
def test_long_stop_fills_at_the_stop_less_one_tick_of_slippage():
    f = bars([(100, 101, 99, 100), (100, 100, 90, 92), (92, 93, 91, 92)])
    t = only_trade(confirmed(f, plan(exits={"stop": 10})))
    assert t["entry_price"] == 100.25 and t["stop_price"] == 90.25
    assert t["exit_price"] == 90.0 and t["exit_reason"] == "stop"
    assert t["gross"] == pytest.approx((90.0 - 100.25) * 20)          # -205
    assert t["pnl"] == pytest.approx(-205 - 4.5)
    assert t["costs"] == pytest.approx(4.5 + 10.0)                     # commission + two ticks of slippage already in the prices
    assert t["exit_time"] == "2026-03-03T14:40:00Z" and t["bars"] == 2  # the end of the bar that hit it


def test_a_bar_that_opens_beyond_the_stop_fills_at_its_open():
    f = bars([(100, 101, 99, 100), (85, 86, 84, 85)])
    t = only_trade(confirmed(f, plan(exits={"stop": 10})))
    assert t["exit_price"] == 84.75 and t["pnl"] == pytest.approx((84.75 - 100.25) * 20 - 4.5)


def test_target_is_a_limit_filled_at_its_price_without_slippage():
    f = bars([(100, 101, 99, 100), (100, 121, 99.5, 118)])
    t = only_trade(confirmed(f, plan(exits={"stop": 10, "targets": [{"distance": 20}]})))
    assert t["exit_price"] == 120.25 and t["exit_reason"] == "target"
    assert t["pnl"] == pytest.approx(400 - 4.5)


def test_short_mirror_of_stop_and_target():
    f = bars([(100, 101, 99, 100), (100, 100.5, 79, 80)])
    t = only_trade(confirmed(f, plan(direction="short", exits={"stop": 10, "targets": [{"distance": 20}]})))
    assert t["side"] == "short" and t["entry_price"] == 99.75 and t["target_prices"] == [79.75] and t["stop_price"] == 109.75
    assert t["exit_price"] == 79.75 and t["pnl"] == pytest.approx(20 * 20 - 4.5)


def test_tick_and_percent_distances_are_rounded_to_the_tick():
    f = bars([(2003.3, 2004, 2003, 2003.5), (2003.5, 2004, 1990, 1995)])
    p = plan(symbol="RTY", exits={"stop": {"percent": 0.5}, "targets": [{"distance": {"ticks": 37}}]}, costs={"slippage_ticks": 0})
    t = only_trade(confirmed(f, p, spec=RTY))
    assert t["stop_price"] == pytest.approx(1993.3)                    # 0.5% of 2003.3 = 10.0165 points -> 10.0
    assert t["target_prices"] == [pytest.approx(2007.0)]               # 37 ticks of 0.10
    assert engine.round_to_tick(2.05, 0.1) == 2.1 and engine.round_to_tick(-2.05, 0.1) == -2.1 and engine.round_to_tick(0.3, 0.1) == 0.3


def test_atr_distance_uses_only_bars_before_the_entry_and_needs_enough_of_them():
    pre = [(100, 102, 98, 100)] * 4                                   # true range 4 each
    f = bars(pre + [(100, 140, 60, 100), (100, 100, 91, 95)], start="09:10")
    p = plan(exits={"stop": {"atr": 2, "atr_bars": 4}}, costs={"slippage_ticks": 0})
    t = only_trade(confirmed(f, p))
    assert t["stop_price"] == 92.0                                     # 2 x 4 points; the entry bar's range of 80 is not used
    short = bars(pre[:2] + [(100, 140, 60, 100)], start="09:20")
    out = confirmed(short, p)
    assert out["conservative"]["trades"] == [] and out["conservative"]["skipped_counts"] == {"distance_unavailable": 1}


def test_commission_and_slippage_as_planned():
    f = bars([(100, 101, 99, 100), (100, 100, 90, 92)])
    t = only_trade(confirmed(f, plan(exits={"stop": 5}, costs={"commission_per_side": 1.0, "slippage_ticks": 2})))
    assert t["entry_price"] == 100.5 and t["stop_price"] == 95.5 and t["exit_price"] == 95.0
    assert t["commission"] == 2.0 and t["slippage"] == pytest.approx(20.0) and t["pnl"] == pytest.approx((95.0 - 100.5) * 20 - 2.0)


# ----------------------------------------------------------------------------- sizing
@pytest.mark.parametrize("spec,risk,expected", [(NQ, 1000, 4), (MNQ, 1000, 46), (NQ, 209.5, 1)])
def test_dollar_risk_sizing_mini_and_micro(spec, risk, expected):
    # one contract at a 10-point stop (rule 5 corrected, review F8: one stop fill's slippage): NQ 10*20 + 5 + 2*2.25 = 209.50;
    # MNQ 10*2 + 0.5 + 2*0.60 = 21.70 -> floor(1000 / 21.70) = 46
    f = bars([(100, 101, 99, 100), (100, 101, 99, 100)])
    t = only_trade(confirmed(f, plan(symbol=spec.root, exits={"stop": 10}, size={"risk_dollars": risk}), spec=spec))
    assert t["contracts"] == expected
    per = 10 * spec.multiplier + spec.tick_value + 2 * spec.commission_per_side  # one stop fill's slippage (review F8)
    assert t["risk"] == pytest.approx(per * expected)


def test_risk_smaller_than_one_contract_is_skipped_by_name():
    f = bars([(100, 101, 99, 100)])
    out = confirmed(f, plan(exits={"stop": 10}, size={"risk_dollars": 100}))
    assert out["conservative"]["trades"] == [] and out["conservative"]["skipped"][0]["reason"] == "risk_too_small"


# ----------------------------------------------------------------------------- one bar, several levels
def test_stop_and_target_in_one_bar_give_two_bounds_and_count_the_trade():
    f = bars([(100, 101, 99, 100), (100, 121, 89, 100)])
    out = confirmed(f, plan(exits={"stop": 10, "targets": [{"distance": 20}]}))
    c, o = only_trade(out), only_trade(out, "optimistic")
    assert c["exit_reason"] == "stop" and c["pnl"] == pytest.approx(-209.5) and c["ambiguous"]
    assert o["exit_reason"] == "target" and o["pnl"] == pytest.approx(395.5) and o["ambiguous"]
    fg = out["figures"]
    assert fg["ambiguous_trades"] == 1 and fg["net_pnl"] == pytest.approx(-209.5) and fg["net_pnl_optimistic"] == pytest.approx(395.5)


def test_finer_bars_decide_the_order_and_then_both_conventions_agree():
    f = bars([(100, 101, 99, 100), (100, 121, 89, 100)])
    fine = bars([(100, 101, 99.5, 100)] * 5 + [(100, 121, 99, 120), (120, 120, 89, 90), (90, 100, 89, 100), (100, 100, 99, 100), (100, 100, 99, 100)],
                minutes=1)
    out = confirmed(f, plan(exits={"stop": 10, "targets": [{"distance": 20}]}), finer=(fine, info(1)))
    c, o = only_trade(out), only_trade(out, "optimistic")
    assert c["exit_reason"] == o["exit_reason"] == "target" and not c["ambiguous"]
    assert out["conservative"]["ambiguous"] == {"bars": 1, "trades": 0, "resolved_with_finer_bars": 1, "finer_differ": 0}
    off = confirmed(f, plan(exits={"stop": 10, "targets": [{"distance": 20}]}, finer_bars=False), finer=(fine, info(1)))
    assert only_trade(off)["exit_reason"] == "stop"


def test_two_targets_and_the_stop_in_one_bar():
    f = bars([(100, 101, 99, 100), (100, 125, 85, 100)])
    p = plan(exits={"stop": 10, "targets": [{"distance": 10, "fraction": 0.5}, {"distance": 20, "fraction": 0.5}]}, size={"contracts": 4})
    out = confirmed(f, p)
    c, o = only_trade(out), only_trade(out, "optimistic")
    assert [(x["reason"], x["contracts"], x["price"]) for x in c["fills"][1:]] == [("stop", 4, 90.0)]
    assert [(x["reason"], x["contracts"], x["price"]) for x in o["fills"][1:]] == [("target", 2, 110.25), ("target", 2, 120.25)]


def test_partial_exits_then_the_stop_on_what_is_left():
    f = bars([(100, 101, 99, 100), (100, 111, 99, 108), (108, 109, 89, 90)])
    p = plan(exits={"stop": 10, "targets": [{"distance": 10, "fraction": 0.5}, {"distance": 20, "fraction": 0.5}]}, size={"contracts": 3})
    t = only_trade(confirmed(f, p))
    assert [(x["reason"], x["contracts"], x["price"]) for x in t["fills"][1:]] == [("target", 2, 110.25), ("stop", 1, 90.0)]  # round(1.5) = 2
    assert t["gross"] == pytest.approx(2 * 10 * 20 + 1 * (90.0 - 100.25) * 20)
    assert t["pnl"] == pytest.approx(t["gross"] - 2.25 * 6) and t["contracts"] == 3


# ----------------------------------------------------------------------------- moving stops
def test_trailing_stop_moves_at_the_close_and_is_not_hit_in_the_bar_that_moved_it():
    f = bars([(100, 104, 98, 103), (103, 103.5, 98.5, 99), (99, 99, 95, 96)])
    t = only_trade(confirmed(f, plan(exits={"trail": {"distance": 5}})))
    # bar 0 reaches 104: stop 99 from bar 1 (bar 0's own low of 98 does not count); bar 1's low 98.5 hits it
    assert t["exit_reason"] == "trail" and t["exit_price"] == 98.75 and t["bars"] == 2


def test_break_even_stop():
    f = bars([(100, 106, 99, 105), (105, 105, 100, 101)])
    t = only_trade(confirmed(f, plan(exits={"stop": 10, "break_even": {"after": 5}})))
    assert t["exit_reason"] == "break_even" and t["exit_price"] == 100.0 and t["stop_price"] == 90.25


# ----------------------------------------------------------------------------- time exits, rolls
def test_maximum_holding_time_closes_at_the_last_bar_ending_inside_it():
    f = bars([(100, 101, 99, 100), (100, 101, 99, 101), (101, 102, 100, 102), (102, 103, 101, 103)])
    t = only_trade(confirmed(f, plan(exits={"max_minutes": 12})))
    assert t["exit_reason"] == "max_minutes" and t["bars"] == 2 and t["exit_price"] == 100.75


def test_flat_at_and_session_end():
    f = bars([(100, 101, 99, 100), (100, 101, 99, 101), (101, 102, 100, 102)])
    t = only_trade(confirmed(f, plan(exits={"flat_at": "09:40"})))
    assert t["exit_reason"] == "flat_at" and t["exit_time"] == "2026-03-03T14:40:00Z"
    assert only_trade(confirmed(f, plan()))["exit_reason"] == "end_of_data"  # the bars stop at 09:45, long before 17:00 (review F4)
    f2 = bars([(100, 101, 99, 100), (100, 101, 99, 101), (101, 102, 100, 102)], day2=[(102, 102, 102, 102)])
    t = only_trade(confirmed(f2, plan(weekdays=["tue"])))
    assert t["exit_reason"] == "session_end" and t["exit_price"] == 101.75


def test_a_roll_inside_an_open_trade_closes_it_on_the_old_contract():
    f = bars([(100, 101, 99, 100), (100, 101, 99, 101)], day2=[(150, 151, 149, 150), (150, 151, 149, 150)], seg2=1)
    t = only_trade(confirmed(f, plan(exits={"overnight": True}, weekdays=["tue"])))
    assert t["exit_reason"] == "roll" and t["contract"] == "NQZ2026" and t["segment"] == 0 and t["exit_price"] == 100.75
    assert t["trade_date"] == "2026-03-03"


# ----------------------------------------------------------------------------- account rules
def test_daily_loss_limit_closes_everything_at_that_close_and_skips_the_rest_of_the_day():
    day1 = [(100, 100, 95, 95), (95, 95, 92, 92), (92, 92, 90, 90), (90, 90, 89, 89), (89, 89, 88, 88), (88, 88, 87, 87)]
    day2 = [(80, 81, 79, 80)] * 6
    f = bars(day1, day2=day2)
    p = plan(entry={"type": "every", "minutes": 5, "window": {"start": "09:30", "end": "10:00"}}, account={"max_open_trades": 3, "daily_loss_limit": 300})
    out = confirmed(f, p)
    tr = out["conservative"]["trades"]
    # running results at bar 2's close: (90-100.25)*20-2.25 + (90-95.25)*20-2.25 + (90-92.25)*20-2.25 = -361.75 <= -300
    first = [t for t in tr if t["entry_trade_date"] == "2026-03-03"]
    assert [t["exit_reason"] for t in first] == ["daily_loss_limit"] * 3
    assert [t["pnl"] for t in first] == pytest.approx([-214.5, -114.5, -54.5])
    assert all(t["exit_time"] == "2026-03-03T14:45:00Z" for t in first)
    sk = [s for s in out["conservative"]["skipped"] if s["trade_date"] == "2026-03-03"]
    assert [s["reason"] for s in sk] == ["daily_loss_limit"] * 3
    assert sum(1 for t in tr if t["entry_trade_date"] == "2026-03-04") == 3  # entries resume the next trade date (3 open at most)


def test_max_open_trades_and_max_contracts_and_trades_per_day():
    f = bars([(100, 101, 99, 100)] * 6)
    every = {"type": "every", "minutes": 5, "window": {"start": "09:30", "end": "10:00"}}
    out = confirmed(f, plan(entry=every, size={"contracts": 2}, account={"max_open_trades": 5, "max_contracts": 5}))
    assert len(out["conservative"]["trades"]) == 2 and out["conservative"]["skipped_counts"] == {"max_contracts": 4}
    out = confirmed(f, plan(entry=every))
    assert len(out["conservative"]["trades"]) == 1 and out["conservative"]["skipped_counts"] == {"max_open_trades": 5}
    out = confirmed(f, plan(entry=every, exits={"max_minutes": 5}, account={"max_trades_per_day": 2}))
    assert len(out["conservative"]["trades"]) == 2 and out["conservative"]["skipped_counts"] == {"max_trades_per_day": 4}


# ----------------------------------------------------------------------------- marks, no look-ahead, refusals
def test_marks_mae_mfe_follow_the_trade_path_contract():
    f = bars([(100, 103, 98, 101), (101, 108, 100, 107)])
    t = only_trade(confirmed(f, plan(exits={"stop": 10})))
    m0, m1 = t["marks"]
    assert m0 == {"time": "2026-03-03T14:35:00Z", "low": pytest.approx((98 - 100.25) * 20 - 2.25), "high": pytest.approx((103 - 100.25) * 20 - 2.25),
                  "close": pytest.approx((101 - 100.25) * 20 - 2.25)}
    assert m1["close"] == pytest.approx(t["pnl"]) and t["pnl"] == pytest.approx((106.75 - 100.25) * 20 - 4.5)
    assert t["mae"] == pytest.approx(m0["low"]) and t["mfe"] == pytest.approx(max(m0["high"], m1["high"]))
    for k in ("entry_time", "exit_time", "trade_date", "pnl", "costs", "contracts", "mfe", "mae", "marks"):
        assert k in t


def test_changing_later_bars_never_changes_an_entry_or_an_earlier_exit():
    base = [(100, 101, 99, 100), (100, 100, 90, 92), (92, 93, 91, 92), (92, 93, 91, 92)]
    p = plan(exits={"stop": {"atr": 1, "atr_bars": 2}}, entry={"type": "at_time", "at": "09:40"})
    a = only_trade(confirmed(bars(base), p))
    later = base[:2] + [(92, 140, 50, 60), (60, 61, 59, 60)]           # the entry bar's own range and everything after it changed
    b = only_trade(confirmed(bars(later), p))
    assert a["entry_price"] == b["entry_price"] and a["stop_price"] == b["stop_price"] and a["contracts"] == b["contracts"]
    p2 = plan(exits={"stop": 10})
    c = only_trade(confirmed(bars(base), p2))
    d = only_trade(confirmed(bars(base[:2] + [(10, 300, 5, 200), (200, 201, 199, 200)]), p2))
    assert c == d                                                      # stopped in bar 1: bars 2 and 3 cannot matter


@pytest.mark.parametrize("extra,word", [({"adds": [{"after": 5}], "account": {"max_contracts": 4}}, "scaling in"), ({"roll": "reopen"}, "known or declared"),
                                        ({"entry": {"type": "on_move", "move": {"percent": 1}, "within_minutes": 30, "window": "rth"}}, "points or ticks"),
                                        ({"size": {"risk_dollars": 500}}, "needs a stop"), ({"direction": "follow"}, "follow")])
def test_what_is_not_built_is_refused_in_words(extra, word):
    p = plan(**extra)
    inf = info() if word != "known or declared" else T.SeriesInfo(provider="cnbc", series_id="NQ.c", root="NQ", kind="provider_continuous", res="5m",
                                                                   bar_seconds=300, rolls="detected")
    msgs = " ".join(r["message"] for r in engine.refusals(p, inf, NQ))
    assert word in msgs
    with pytest.raises(ValueError):
        engine.simulate(bars([(100, 101, 99, 100)]), inf, NQ, p)
    with pytest.raises(ValueError):
        engine_ref.simulate(bars([(100, 101, 99, 100)]), inf, NQ, p)


def test_daily_bars_are_refused():
    di = T.SeriesInfo(provider="synthetic", series_id="NQ.c", root="NQ", kind="provider_continuous", res="1d", bar_seconds=86400)
    assert any("intraday" in r["message"] for r in engine.refusals(plan(), di, NQ))


def test_a_disagreement_withholds_the_figures(monkeypatch):
    f = bars([(100, 101, 99, 100), (100, 100, 90, 92)])
    real = engine_ref.simulate

    def off_by_a_dollar(*a, **k):
        r = real(*a, **k)
        for t in r["trades"]:
            t["pnl"] += 1.0
        return r
    monkeypatch.setattr(engine_ref, "simulate", off_by_a_dollar)
    out = engine.run(f, info(), NQ, plan(exits={"stop": 10}))
    assert out["status"] == "withheld" and "figures" not in out and out["check"]["differences"][0]["field"] == "pnl"


# ----------------------------------------------------------------------------- entries on a break and on a move
def test_on_break_enters_at_the_open_after_the_bar_that_first_trades_beyond_the_window_high():
    f = bars([(100, 102, 99, 101), (101, 103, 100, 102), (102, 103, 101, 102), (102, 104, 101, 103), (103, 105, 102, 104), (104, 105, 103, 104)])
    entry = {"type": "on_break", "of": {"start": "09:30", "end": "09:40"}, "side": "high", "watch": {"start": "09:40", "end": "10:30"}}
    t = only_trade(confirmed(f, plan(entry=entry, direction="follow")))
    # the window's high is 103; 09:40 reaches 103 (not beyond), 09:45 reaches 104: seen at its close, filled at 09:50's open
    assert t["side"] == "long" and t["entry_time"] == "2026-03-03T14:50:00Z" and t["entry_price"] == 103.25 and t["entry_reason"] == "on_break"
    t = only_trade(confirmed(f, plan(entry=entry, direction="fade")))
    assert t["side"] == "short" and t["entry_price"] == 102.75


def test_on_break_with_an_incomplete_window_is_skipped_by_name():
    f = bars([(100, 102, 99, 101), (102, 104, 101, 103), (103, 105, 102, 104)], start="09:40")
    entry = {"type": "on_break", "of": {"start": "09:30", "end": "09:40"}, "side": "either", "watch": {"start": "09:40", "end": "10:30"}}
    out = confirmed(f, plan(entry=entry, direction="follow"))
    assert out["conservative"]["skipped_counts"] == {"incomplete_window": 1}


def test_on_move_needs_the_condition_to_lapse_before_it_signals_again():
    closes = [100, 101, 106, 107, 108, 114, 114, 113]
    rows, prev = [], 100
    for c in closes:
        rows.append((prev, max(prev, c) + 0.5, min(prev, c) - 0.5, c))
        prev = c
    f = bars(rows)
    entry = {"type": "on_move", "move": 5, "within_minutes": 10, "window": "rth"}
    out = confirmed(f, plan(entry=entry, direction="fade", exits={"max_minutes": 5}, account={"max_open_trades": 2}))
    tr = out["conservative"]["trades"]
    # 09:40 closes 6 above 09:30: short at 09:45's open; 09:45 is still 6 above 09:35 (no new signal); 09:50 is not;
    # 09:55 is 7 above 09:45: short at 10:00's open
    assert [(t["entry_time"], t["side"], t["entry_price"]) for t in tr] == [("2026-03-03T14:45:00Z", "short", 105.75), ("2026-03-03T15:00:00Z", "short", 113.75)]
    late = bars(rows[:6])
    out = confirmed(late, plan(entry=entry, direction="follow"))
    assert out["conservative"]["skipped_counts"] == {"segment_end": 1}       # the 09:55 signal has no next bar that trade date


def test_max_contracts_counts_what_is_still_open_after_a_partial_exit():
    f = bars([(100, 106, 99, 101), (101, 102, 100, 101), (101, 102, 100, 101)])
    every = {"type": "every", "minutes": 5, "window": {"start": "09:30", "end": "09:45"}}
    p = plan(entry=every, size={"contracts": 2}, exits={"targets": [{"distance": 5, "fraction": 0.5}]}, account={"max_open_trades": 2, "max_contracts": 3})
    out = confirmed(f, p)
    assert len(out["conservative"]["trades"]) == 2 and out["conservative"]["skipped_counts"] == {"max_open_trades": 1}


def test_run_figures_and_equity_from_the_confirmed_trades():
    day1 = [(100, 101, 99, 100), (100, 121, 99.5, 118)]                  # target: +395.50
    day2 = [(100, 101, 99, 100), (100, 100, 89, 92)]                     # stop: -209.50
    f = bars(day1, day2=day2)
    out = confirmed(f, plan(exits={"stop": 10, "targets": [{"distance": 20}]}, account={"equity": 10000}))
    fg = out["figures"]
    assert fg["trades"] == 2 and fg["winners"] == 1 and fg["win_rate_percent"] == 50.0
    assert fg["net_pnl"] == pytest.approx(186.0) and fg["commission"] == pytest.approx(9.0) and fg["slippage"] == pytest.approx(15.0)  # the target fill has none
    assert fg["profit_factor"] == pytest.approx(395.5 / 209.5) and fg["max_drawdown_dollars"] == pytest.approx(209.5)
    assert fg["by_exit_reason"] == {"target": {"trades": 1, "net_pnl": pytest.approx(395.5)}, "stop": {"trades": 1, "net_pnl": pytest.approx(-209.5)}}
    assert fg["average_r"] == pytest.approx((395.5 / 209.5 - 209.5 / 209.5) / 2)  # risk 209.50 a contract (rule 5, review F8)
    assert [e["equity"] for e in out["conservative"]["equity"]] == pytest.approx([10395.5, 10186.0])
    assert out["check"]["agree"] and out["check"]["trades_compared"] == 4
    assert any("assumption" in n for n in out["conservative"]["notes"])


def test_scaling_in_adds_at_the_next_open_and_the_entry_price_becomes_the_average():
    f = bars([(100, 106, 99, 105), (105, 106, 104, 105), (105, 106, 104, 105)], day2=[(105, 105, 105, 105)])  # not the data's last date (F4)
    t = only_trade(confirmed(f, plan(exits={"stop": 10}, adds=[{"after": 5, "when": "favourable", "contracts": 1}], weekdays=["tue"])))
    # 106 is 5.75 above the entry of 100.25: seen at 09:35's close, one more contract at 09:35's open of 105 + 1 tick
    assert [(x["reason"], x["contracts"], x["price"]) for x in t["fills"]] == [("at_time", 1, 100.25), ("add", 1, 105.25), ("session_end", 2, 104.75)]
    assert t["entry_price"] == pytest.approx(102.75) and t["contracts"] == 2 and t["stop_price"] == 90.25
    assert t["gross"] == pytest.approx((104.75 - 102.75) * 20 * 2) and t["pnl"] == pytest.approx(80 - 9.0)


def test_roll_reopen_closes_on_the_old_contract_and_opens_the_same_position_on_the_new_one():
    f = bars([(100, 101, 99, 100), (100, 101, 99, 101)], day2=[(150, 151, 149, 150), (150, 151, 149, 152)], seg2=1)
    out = confirmed(f, plan(exits={"overnight": True, "stop": 10}, weekdays=["tue"], roll="reopen", size={"contracts": 2}))
    a, b = out["conservative"]["trades"]
    assert (a["exit_reason"], a["exit_price"], a["contract"], a["linked_to"]) == ("roll", 100.75, "NQZ2026", 2)
    assert (b["entry_reason"], b["entry_price"], b["contract"], b["linked_to"], b["contracts"]) == ("roll_reopen", 150.25, "NQH2027", 1, 2)
    assert b["stop_price"] == 140.25 and b["exit_reason"] == "end_of_data"     # the same 10-point stop, from the new contract's price
    assert out["conservative"]["skipped"] == []
