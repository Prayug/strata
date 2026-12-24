"""V13 fix round 4, second pass: futures results answer the question asked (users_r1, triage ranks 7 and 16).

- the cost rows add up to the net on a trade the real engine made (slippage is inside its fill prices: counted once);
- a first-passage study of both sides gives each side its own headline figure and interval;
- a sessions study ranks, and gives an interval for, the range (high minus low), not only the high above the open;
- a record from before engine rule 9 that named the run's last exit "flat_at" when the bars stopped first is shown as end of the data.

Every bar here is SYNTHETIC (built in the test), not market data; the data folder is a temporary one."""
from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import polars as pl
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from strata import config
from strata.api.futures_api import router
from strata.futures import engine, run, studies
from strata.futures import types as T
from strata.futures import web as W

NY = ZoneInfo("America/New_York")
UTC = timezone.utc
NQ = T.BUILTIN_SPECS["NQ"]


@pytest.fixture()
def client(tmp_path, monkeypatch):
    before = config.get_settings().data_dir
    config.override_settings(data_dir=tmp_path)
    W._quality_cache.clear()
    from strata.plan import library
    (tmp_path / "res").mkdir()
    monkeypatch.setattr(library, "results_dir", lambda: tmp_path / "res")
    app = FastAPI()
    app.include_router(router)
    yield TestClient(app), tmp_path / "res"
    config.override_settings(data_dir=before)
    W._quality_cache.clear()


# ------------------------------------------------------------------ the cost rows, on a trade the real engine made (triage A7)
def test_a_real_engine_trade_before_costs_is_at_the_market_and_less_commission_and_slippage_is_its_net():
    # SYNTHETIC: a long entered at the 09:30 bar's open (100) with a 10-point stop; the second bar trades down to 90.
    # The engine fills the entry at 100.25 and the stop at 90.00 (one tick of slippage each); at the market's prices the trade
    # lost (90.25 - 100) * $20 = -$195, commission is 2 * $2.25 and slippage 2 * $5: net -$209.50. The page used to print the
    # fill-price gross (-$205) as "before costs" and subtract the $10 of slippage again.
    rows = []
    t = datetime.combine(date(2026, 3, 3), time(9, 30), NY).astimezone(UTC)
    for o, h, l, c in [(100, 101, 99, 100), (100, 100, 90, 92), (92, 93, 91, 92)]:
        rows.append({"ts": t, "open": o, "high": h, "low": l, "close": c, "volume": None, "open_interest": None, "trade_date": date(2026, 3, 3),
                     "series": "NQ.b", "contract": "NQZ2026", "segment": 0, "adj": 0.0, "bar_seconds": 300})
        t += timedelta(minutes=5)
    info = T.SeriesInfo(provider="synthetic", series_id="NQ.b", root="NQ", kind="built_continuous", res="5m", bar_seconds=300, synthetic=True)
    p = T.FuturesBacktest.model_validate({"symbol": "NQ", "bar_minutes": 5, "entry": {"type": "at_time", "at": "09:30"}, "direction": "long",
                                          "size": {"contracts": 1}, "exits": {"stop": 10}})
    out = engine.run(pl.DataFrame(rows, schema=T.FRAME_SCHEMA), info, NQ, p)
    assert out["status"] == "confirmed"
    tr = out["conservative"]["trades"][0]
    row = W._trade_row(tr, NQ, ZoneInfo("America/Chicago"))
    assert row["before_costs"] == pytest.approx((90.25 - 100.0) * 20)                       # -195, at the market's prices
    assert row["before_costs"] - row["commission"] - row["slippage"] == pytest.approx(row["pnl"]) == pytest.approx(-209.5)
    assert row["before_costs"] - row["costs"] == pytest.approx(row["pnl"])


# ------------------------------------------------------------------ both sides: a figure and an interval per side (triage A17)
def _fp_frame(n_days: int = 12) -> pl.DataFrame:
    """SYNTHETIC: 12 weekdays from 2 March 2026 (no exchange holiday among them); at 09:30 New York the price is 100; the next bar
    goes to 111 on every third day, else to 89. With a 10-point target and a 5-point stop a long reaches its target first on 4 of 12
    days, a short on 8 of 12. A 13th day follows: the last stored day's path is cut by the end of the data and left out."""
    recs, d, k = [], date(2026, 3, 2), 0
    while k < n_days + 1:
        if d.weekday() < 5:
            t = datetime.combine(d, time(9, 30), NY).astimezone(UTC)
            up = k % 3 == 0
            for o, h, l, c in [(100, 100, 100, 100), (100, 111, 100, 111) if up else (100, 100, 89, 89), (111, 111, 111, 111) if up else (89, 89, 89, 89)]:
                recs.append({"ts": t, "open": float(o), "high": float(h), "low": float(l), "close": float(c), "volume": 1.0, "open_interest": None,
                             "trade_date": d, "series": "NQZ2026", "contract": "NQZ2026", "segment": 0, "adj": 0.0, "bar_seconds": 300})
                t += timedelta(minutes=5)
            k += 1
        d += timedelta(days=1)
    return pl.DataFrame(recs, schema=T.FRAME_SCHEMA)


def _info(minutes: int) -> T.SeriesInfo:
    return T.SeriesInfo(provider="synthetic", series_id="NQZ2026", root="NQ", kind="contract", res=f"{minutes}m", bar_seconds=minutes * 60,
                        contract="NQZ2026", synthetic=True)


def _record(p: T.FuturesStudy, out: dict) -> dict:
    res = out["result"]
    return {"kind": "study", "status": out["status"], "plan": p.model_dump(mode="json"), "figures": res["figures"], "baseline": res.get("baseline"),
            "intervals": out["intervals"], "trade_dates": res["trade_dates"]}


def test_a_study_of_both_sides_gives_each_side_its_own_headline_figure_and_interval():
    p = T.FuturesStudy.model_validate({"symbol": "NQ", "bar_minutes": 5, "measure": {"type": "first_passage", "entries": {"type": "at_time", "at": "09:30"},
                                                                                    "target": 10, "stop": 5, "side": "both"}})
    out = studies.run(_fp_frame(15), _info(5), NQ, p)  # 15 dates: V14 gives no interval for fewer (FU11; there were 12)
    assert out["check"]["agree"] and out["status"] == "confirmed"
    f = out["result"]["figures"]
    assert (f["long"]["target_first"], f["long"]["stop_first"], f["short"]["target_first"], f["short"]["stop_first"]) == (5, 10, 10, 5)
    iv = out["intervals"]
    assert iv["target_first_percent:long"] is not None and iv["target_first_percent:short"] is not None  # was: the pooled interval only
    lo, hi = iv["target_first_percent:long"]
    assert lo <= f["long"]["target_first_percent"] <= hi
    h = run.headline(_record(p, out))
    assert h.startswith(f"Long: target first on 33.3% of 15 decided (95% interval {lo:.1f} to {hi:.1f}); short: target first on 66.7% of 15 decided (95% interval ")
    assert "Both sides together: target first on 50.0% of the 30 entries decided" in h


def test_a_study_of_one_side_keeps_one_figure_and_one_interval():
    p = T.FuturesStudy.model_validate({"symbol": "NQ", "bar_minutes": 5, "measure": {"type": "first_passage", "entries": {"type": "at_time", "at": "09:30"},
                                                                                    "target": 10, "stop": 5, "side": "long"}})
    out = studies.run(_fp_frame(), _info(5), NQ, p)
    assert list(out["intervals"]) == ["target_first_percent"]
    assert run.headline(_record(p, out)).startswith("Target first on 33.3% of the 12 entries decided")


# ------------------------------------------------------------------ sessions: the range is ranked and has an interval (triage A17)
def _sessions_frame(n_days: int = 20) -> pl.DataFrame:
    """SYNTHETIC 30-minute bars from 03:00 to 12:00 New York on 20 January weekdays (London 08:00-13:00 = 03:00-08:00 New York in
    winter). London: one bar reaches 130 from 100 (high +30 above the open, range 30), on every second date 140. New York morning
    (09:30-12:00): one bar reaches 110 and 60 (high +10, range 50), on every second date 110 and 50. So London has the larger high
    above the open (35 on average), New York morning the larger range (55)."""
    recs, d, k = [], date(2026, 1, 5), 0
    while k < n_days:
        if d.weekday() < 5:
            t = datetime.combine(d, time(3, 0), NY).astimezone(UTC)
            for i in range(18):
                ny = t.astimezone(NY)
                o = h = l = c = 100.0
                if (ny.hour, ny.minute) == (4, 0):
                    h = 130.0 + 10 * (k % 2)
                if (ny.hour, ny.minute) == (10, 0):
                    h, l = 110.0, 60.0 - 10 * (k % 2)
                recs.append({"ts": t, "open": o, "high": h, "low": l, "close": c, "volume": 1.0, "open_interest": None, "trade_date": d,
                             "series": "NQZ2026", "contract": "NQZ2026", "segment": 0, "adj": 0.0, "bar_seconds": 1800})
                t += timedelta(minutes=30)
            k += 1
        d += timedelta(days=1)
    return pl.DataFrame(recs, schema=T.FRAME_SCHEMA)


def test_a_sessions_study_ranks_by_the_range_and_gives_the_range_an_interval():
    p = T.FuturesStudy.model_validate({"symbol": "NQ", "bar_minutes": 30, "measure": {"type": "sessions", "windows": ["london", "ny_morning"]}})
    out = studies.run(_sessions_frame(), _info(30), NQ, p)
    assert out["check"]["agree"] and out["status"] == "confirmed", out["check"]
    f = out["result"]["figures"]
    assert (f["london"]["mean_range_points"], f["ny_morning"]["mean_range_points"]) == (35.0, 55.0)
    assert f["ranked_by_mean_up_points"] == ["london", "ny_morning"]
    assert f["ranked_by_mean_range_points"] == ["ny_morning", "london"]          # the session's size; both calculations agree on it
    assert list(out["intervals"])[:2] == ["mean_range_points:london", "mean_range_points:ny_morning"]  # first, so the page charts it first
    # V14 (FU11): 20 dates that differ. Twelve equal ones gave [50, 50], a certainty no sample has; none is given for such dates now. By hand: a run of
    # five neighbours holds 3 dates of one range and 2 of the other, so four runs average 54 to 56 (1 draw in 16 at either end): 55 -/+ 1 x 1.8749
    assert out["intervals"]["mean_range_points:ny_morning"] == [pytest.approx(53.125, abs=1e-3), pytest.approx(56.875, abs=1e-3)]
    h = run.headline(_record(p, out))
    assert h.startswith("Largest mean range first: New York morning, London. London: mean range 35.0 points (95% interval 33.1 to 36.9) (median 35.0); ")


# ------------------------------------------------------------------ the end of the data is named so, also on older records (item 3)
def test_an_older_record_naming_the_last_exit_flat_at_after_the_bars_stopped_is_shown_as_end_of_the_data(client):
    c, res = client
    # SYNTHETIC record in the shape the users' 66d3ee1795c0 had (engine 7.2.0 before rule 9): flat at 09:30 New York, 5-minute bars,
    # the stored bars end at 07:05 New York on 11 Dec and the last trade "closed at its planned time" then. The earlier trade really
    # closed at 09:30 and keeps its reason.
    rec = {"result_id": "cdefabcdefab", "asset_class": "future", "kind": "backtest", "status": "confirmed", "symbol": "NQ",
           "plan": {"bar_minutes": 5, "exits": {"flat_at": {"clock": "09:30", "zone": "America/New_York"}, "overnight": False}},
           "figures": {"gross_pnl": 0.0, "slippage": 0.0, "commission": 0.0, "net_pnl": 0.0},
           "notes": ["Data: NQZ2026 5m bars from cnbc."],
           "_trades": [{"id": 1, "trade_date": "2026-12-10", "side": "long", "entry_time": "2026-12-10T12:00:00Z", "exit_time": "2026-12-10T14:30:00Z",
                        "exit_reason": "flat_at", "pnl": 0.0, "gross": 0.0, "slippage": 0.0, "commission": 0.0, "costs": 0.0},
                       {"id": 2, "trade_date": "2026-12-11", "side": "short", "entry_time": "2026-12-11T12:00:00Z", "exit_time": "2026-12-11T12:05:00Z",
                        "exit_reason": "flat_at", "pnl": 0.0, "gross": 0.0, "slippage": 0.0, "commission": 0.0, "costs": 0.0}],
           "equity": []}
    (res / "cdefabcdefab.json").write_text(json.dumps(rec))
    page = c.get("/api/futures/results/cdefabcdefab").json()
    by = {t["id"]: t for t in page["trades"]}
    assert by[1]["exit_reason"] == "flat_at" and "exit_reason_stored" not in by[1]   # 14:30 UTC is 09:30 New York: the planned time
    assert by[2]["exit_reason"] == "end_of_data" and by[2]["exit_reason_stored"] == "flat_at"
    assert any("still open when the stored data ended" in n for n in page["notes"])


def test_a_last_exit_at_its_planned_time_is_not_renamed():
    raw = [{"id": 1, "exit_time": "2026-12-11T14:30:00Z", "exit_reason": "flat_at"}]
    plan = {"bar_minutes": 5, "exits": {"flat_at": {"clock": "09:30", "zone": "America/New_York"}}}
    assert W._cut_by_data_end(raw, plan) == set()
    assert W._cut_by_data_end([{**raw[0], "exit_time": "2026-12-11T14:20:00Z"}], plan) == {1}   # two bars early: the bars stopped


# ------------------------------------------------------------------ a coin-flip run says so first, with its seed (triage A13, 201, 240)
def test_a_random_direction_backtest_headline_starts_by_saying_it_is_a_baseline_with_its_seed():
    rec = {"kind": "backtest", "status": "confirmed", "plan": {"direction": "random", "seed": 6},
           "figures": {"trades": 66, "net_pnl": 2240.0, "commission": 300.0, "slippage": 660.0, "win_rate_percent": 30.3, "average_trade": 33.9}}
    assert run.headline(rec).startswith("Random direction (seed 6), a baseline, not a rule: 66 trades, net $2,240")
    assert run.headline({**rec, "plan": {"direction": "long"}}).startswith("66 trades, net $2,240")


def test_an_older_random_direction_record_gets_the_baseline_words_on_its_page(client):
    c, res = client
    rec = {"result_id": "defabcdefabc", "asset_class": "future", "kind": "backtest", "status": "confirmed", "symbol": "NQ",
           "headline": "315 trades, net $8,042 after $1,418 of commission.", "plan": {"direction": "random", "seed": 1, "bar_minutes": 5},
           "figures": {}, "_trades": [], "equity": []}
    (res / "defabcdefabc.json").write_text(json.dumps(rec))
    assert c.get("/api/futures/results/defabcdefabc").json()["headline"] == ("Random direction (seed 1), a baseline, not a rule: 315 trades, net $8,042 "
                                                                              "after $1,418 of commission.")


def test_the_backtest_headline_writes_money_as_the_pages_do_and_counts_one_ambiguous_bar_in_the_singular():
    rec = {"kind": "backtest", "status": "confirmed", "plan": {"direction": "long"}, "intervals": {"net_pnl": [-15174.0, 9853.0]},
           "figures": {"trades": 65, "net_pnl": -3606.0, "commission": 936.0, "slippage": 660.0, "win_rate_percent": 30.8, "average_trade": -55.5,
                       "ambiguous_trades": 1, "net_pnl_optimistic": -2160.0}}
    assert run.headline(rec) == ("65 trades, net -$3,606 (95% interval -$15,174 to $9,853) after $936 of commission and $660 of slippage (inside the fill "
                                 "prices), 30.8% winners, average -$56 a trade; with the one ambiguous bar taken the other way, net -$2,160.")
