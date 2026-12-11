"""The range and chance figure of a backtest's average trade when the trades are not independent draws.

All data here is synthetic: a driftless random walk, or hand-made trades. A rule that enters every session and holds each
position several sessions, or enters several times in one session, makes trades that move together; a t-test over such trades
stated a chance under 5% for four histories in ten of a rule with no edge. The per-session test with a Hansen-Hodrick error
(plan.stats.trade_mean_interval) must keep that near 5%, and the analysis must say the trades overlap."""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

from strata.plan import insight as I
from strata.plan import stats as PS
from tests.test_v12_insight import _backtest, _trade

DAYS = [date(2010, 1, 1) + timedelta(days=i) for i in range(1100)]


def _held(pnl: np.ndarray, h: int) -> list[dict]:
    """One trade a session entered at the close and closed at the close h sessions later."""
    return [{"pnl": float(p), "entry_date": DAYS[i].isoformat(), "exit_time": DAYS[i + h].isoformat() + "T16:00:00-05:00",
             "entry_ts": i * 86400 + 57600, "exit_ts": (i + h) * 86400 + 57600} for i, p in enumerate(pnl)]


def test_overlapping_holds_of_a_rule_with_no_edge_are_called_unlikely_to_be_chance_about_5_percent_of_the_time():
    h, sims = 5, 200
    rng = np.random.default_rng(205)
    old = new = 0
    for _ in range(sims):
        c = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 1000)))
        pnl = 10_000 * (c[h:] / c[:-h] - 1)
        r = PS.trade_mean_interval(_held(pnl, h))
        assert r["method"] == "sessions" and r["overlap"]["lag"] == h - 1
        new += r["p_value"] < 0.05
        old += PS.mean_interval(list(pnl))["p_value"] < 0.05
    assert old / sims > 0.25          # the t-test over trades: the defect this guards against
    assert new / sims <= 0.10         # nominal 5%; 200 histories leave room for noise


def test_trades_that_do_not_overlap_keep_the_plain_t_test():
    pnl = [10.0, -5.0, 3.0, 8.0, -2.0]
    tr = [{"pnl": p, "entry_date": DAYS[i].isoformat(), "exit_time": DAYS[i].isoformat() + "T15:30:00",
           "entry_ts": i * 86400, "exit_ts": i * 86400 + 3600} for i, p in enumerate(pnl)]
    r = PS.trade_mean_interval(tr)
    plain = PS.mean_interval(pnl)
    assert r["method"] == "trades" and r["p_value"] == pytest.approx(plain["p_value"]) and r["low"] == pytest.approx(plain["low"])


def test_a_position_closed_before_the_next_sessions_entry_does_not_overlap_it():
    tr = [{"pnl": 1.0 + i % 3, "entry_date": DAYS[i].isoformat(), "exit_time": DAYS[i + 1].isoformat() + "T09:40:00",
           "entry_ts": i * 86400 + 57000, "exit_ts": (i + 1) * 86400 + 34800} for i in range(20)]
    for t in tr:
        t["entry_ts"] = int(t["entry_ts"])
    # each session's entry is at 15:50 (57000 s), the previous position closed at 09:40 (34800 s) the same day
    assert PS.overlap(tr)["lag"] == 0


def test_several_entries_in_a_session_are_tested_on_the_session_totals():
    rng = np.random.default_rng(3)
    tr = []
    for i in range(60):
        common = rng.normal(0, 10)
        for k in range(4):
            tr.append({"pnl": float(common + rng.normal(0, 2)), "entry_date": DAYS[i].isoformat(),
                       "exit_time": DAYS[i].isoformat() + "T15:30:00", "entry_ts": i * 86400 + k * 600, "exit_ts": i * 86400 + 20000})
    r = PS.trade_mean_interval(tr)
    sums = [sum(t["pnl"] for t in tr[4 * i:4 * i + 4]) for i in range(60)]
    plain = PS.mean_interval(sums)
    assert r["method"] == "sessions" and r["overlap"]["crowded"] == 60
    assert r["p_value"] == pytest.approx(plain["p_value"])
    assert r["low"] == pytest.approx(plain["low"] / 4) and r["high"] == pytest.approx(plain["high"] / 4)


def test_too_few_non_overlapping_stretches_give_no_range_and_no_chance_figure():
    pnl = np.linspace(-10, 30, 40)
    r = PS.trade_mean_interval(_held(pnl, 10))   # 40 sessions / 10 = 3 stretches
    assert r["p_value"] is None and r["low"] is None and "non-overlapping" in r["withheld"]


def test_the_analysis_of_overlapping_trades_says_so_and_uses_the_session_test():
    trades = [_trade(i + 1, DAYS[i].isoformat(), float(v)) for i, v in enumerate(np.linspace(-40, 60, 60))]
    for i, t in enumerate(trades):  # each held over the next 3 entry sessions
        t["exit_time"] = DAYS[i + 3].isoformat() + "T15:30:00"
        t["entry_ts"], t["exit_ts"] = i * 86400, (i + 3) * 86400 + 100
    rec = _backtest(trades, p_value=0.0001, t_stat=5.0, average_pnl_interval_95=[1.0, 2.0])  # the stored iid figures of an older record
    ins = I.backtest(rec)
    sample = next(f for f in ins["findings"] if f["id"] == "sample")
    assert "not independent draws" in sample["text"] and sample["numbers"]["method"] == "sessions"
    chance = next(f for f in ins["findings"] if f["id"] == "chance")
    expected = PS.trade_mean_interval(trades)["p_value"]
    assert chance["numbers"]["p_value"] == pytest.approx(expected) and "one draw" in chance["text"]


def test_a_short_premium_sample_without_its_large_losses_gets_a_caution_and_no_chance_sentence():
    pnl = [50.0] * 38 + [-950.0]                      # one large loss in 39 trades, strongly left-skewed
    trades = [_trade(i + 1, DAYS[i].isoformat(), p) for i, p in enumerate(pnl)]
    for i, t in enumerate(trades):
        t["entry_ts"], t["exit_ts"] = i * 86400, i * 86400 + 3600
    mi = PS.mean_interval(pnl)
    rec = _backtest(trades, p_value=mi["p_value"], t_stat=mi["t"], average_pnl_interval_95=[mi["low"], mi["high"]], largest_max_loss=950.0)
    ins = I.backtest(rec)
    ids = [f["id"] for f in ins["findings"]]
    assert "tail" in ids and "chance" not in ids
    sample = next(f for f in ins["findings"] if f["id"] == "sample")
    assert "does not include zero" not in sample["text"]


def test_an_exactly_constant_sample_has_no_t_statistic():
    r = PS.mean_interval([-1.4] * 706)               # one strategy at two commissions: every difference the same
    assert r["t"] is None and r["p_value"] is None
