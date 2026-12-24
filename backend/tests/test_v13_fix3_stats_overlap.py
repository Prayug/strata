"""V13 fix 3 (review findings S1, S3, S8): how many sessions an outcome spans, the range of an outcome that neighbouring sessions
share, and the test of two small groups' rates.

All data is SYNTHETIC: driftless random walks generated here (true rate 50% by symmetry) or hand-made counts and values.
- S1: `horizon` read only `day` / `ending_day`, so an outcome built on a rolling window, a calendar period's final close or a
  streak spanned 0 sessions and kept the Wilson range and the z-test (they missed / rejected about half the time on a null);
  from today's open to tomorrow's close spanned 1. Now they span the sessions they read.
- S3: the block range was a percentile of resampled blocks only as long as the outcome's window (missed 8-17% instead of 5%);
  now blocks are three times the window and the interval is mean +- t(G-1) x the cluster-robust standard error.
- S8: Fisher's exact test is used when any expected count is under 10 (at exactly 5 the z-test was about 3 times too small).
"""
from __future__ import annotations

import math
from datetime import date, timedelta

import numpy as np
import pytest

from strata.plan import insight as I
from strata.plan import result as R
from strata.plan import schema as S
from strata.plan import stats as PS


def _measure(m: dict):
    return S.Study.model_validate({"symbol": "SPY", "where": [], "measure": m}).measure


MONTH_END_ABOVE = {"type": "frequency", "outcome": {"type": "compare", "left": {"type": "period_close", "unit": "month", "offset": 0}, "op": ">", "right": "close"}}
ABOVE_LAST_MONTH = {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": {"type": "period_close", "unit": "month", "offset": -1}}}
ABOVE_20_AVERAGE = {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">",
                                                     "right": {"type": "rolling", "stat": "mean", "value": "close", "sessions": 20, "ending_day": 0}}}
NEXT_CLOSE_ABOVE_OPEN = {"type": "frequency", "outcome": {"type": "compare", "left": "next_close", "op": ">", "right": "open"}}
STREAK_OF_UP_DAYS = {"type": "statistics", "value": {"type": "streak", "of": {"type": "compare", "left": "close", "op": ">", "right": "prev_close"}, "ending_day": 0}}


@pytest.mark.parametrize("measure,span", [
    (MONTH_END_ABOVE, 23),        # the month's final close is up to 23 sessions ahead
    (ABOVE_LAST_MONTH, 23),       # last month's final close is up to 23 sessions back
    (ABOVE_20_AVERAGE, 19),       # closes of sessions -19..0
    (NEXT_CLOSE_ABOVE_OPEN, 2),   # today's open (inside session 0) to tomorrow's close: two sessions' moves
    ({"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": {"type": "period_close", "unit": "month", "offset": 1}}}, 46),
    ({"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": {"type": "period_close", "unit": "quarter", "offset": -2}}}, 132),
    ({"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">",           # highs of sessions -5..-1, read inside them
                                       "right": {"type": "rolling", "stat": "max", "value": "high", "sessions": 5, "ending_day": -1}}}, 6),
    ({"type": "frequency", "outcome": {"type": "compare", "left": {"type": "close", "day": 5}, "op": ">", "right": "close"}}, 5),
    ({"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": "open"}}, 0),
    ({"type": "statistics", "value": "gap_percent"}, 1),
    ({"type": "statistics", "value": {"type": "calendar", "field": "weekday"}}, 0),
])
def test_horizon_counts_every_session_an_outcome_reads(measure, span):
    node = _measure(measure)
    assert PS.horizon(node) == span
    assert PS.horizon(node.model_dump(mode="json", by_alias=True)) == span  # a stored plan reads the same


def test_a_streak_outcome_has_no_bound_and_gets_no_range_and_no_test():
    node = _measure(STREAK_OF_UP_DAYS)
    assert PS.horizon(node) == PS.UNBOUNDED_SPAN
    days = _sessions(400)
    m = {"type": "statistics", "n": 400, "mean": 1.0, "values": [(d, float(i % 4)) for i, d in enumerate(days)]}
    f = R.figures(m, node)
    assert "mean_interval_95" not in f and f["t_against_zero"] is None
    assert "streak" in f["interval_withheld"] and "10000" not in f["interval_withheld"]


def _sessions(n: int) -> list[str]:
    out, d = [], date(2015, 1, 5)
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def test_rolling_and_month_outcomes_on_a_driftless_walk_get_a_range_that_covers_the_true_rate_and_no_z_test():
    """SYNTHETIC null: 80 driftless walks of 1,500 sessions (21-session 'months'); selected sessions follow an unrelated walk
    below its own 50-session average. Before: horizon 0, Wilson range and z-test (missed / rejected in about half)."""
    rng = np.random.default_rng(23)
    n, sims = 1500, 80
    days = _sessions(n)
    nodes = {k: _measure(m) for k, m in (("A", MONTH_END_ABOVE), ("B", ABOVE_LAST_MONTH), ("C", ABOVE_20_AVERAGE), ("D", NEXT_CLOSE_ABOVE_OPEN))}
    missed = dict.fromkeys(nodes, 0)
    wilson_missed = dict.fromkeys(nodes, 0)
    for _ in range(sims):
        ov, intr = rng.standard_normal(n + 80) * math.sqrt(0.3), rng.standard_normal(n + 80) * math.sqrt(0.7)
        op = np.cumsum(ov + np.r_[0, intr[:-1]])
        cl = op + intr
        idx = np.arange(60, 60 + n)
        mon = idx // 21
        outs = {"A": cl[(mon + 1) * 21 - 1] > cl[idx], "B": cl[idx] > cl[mon * 21 - 1],
                "C": cl[idx] > np.array([cl[i - 19:i + 1].mean() for i in idx]), "D": cl[idx + 1] > op[idx]}
        w = np.cumsum(rng.standard_normal(n + 80))
        sel = np.array([w[i] < w[i - 49:i + 1].mean() for i in idx])
        for k, node in nodes.items():
            keep = (idx % 21 != 20) if k == "A" else np.ones(n, bool)  # a month's last session: its own final close is its close
            o, s, dd = outs[k][keep], sel[keep], [d for d, x in zip(days, keep) if x]
            hits = [d for d, a, b in zip(dd, s, o) if a and b]
            misses = [d for d, a, b in zip(dd, s, o) if a and not b]
            m = {"type": "frequency", "k": len(hits), "n": len(hits) + len(misses), "percent": 100 * len(hits) / (len(hits) + len(misses)),
                 "hits": hits, "misses": misses, "unknown": [], "baseline": {"k": int(o.sum()), "n": int(o.size)}}
            f = R.figures(m, node)
            lo, hi = f["interval_95"]
            missed[k] += not (lo <= 50 <= hi)
            wl, wh = PS.wilson(m["k"], m["n"])
            wilson_missed[k] += not (wl <= 50 <= wh)
            assert f["against_other_sessions"]["p_value"] is None and "spans" in f["against_other_sessions"]["p_value_withheld"]
            assert "cluster-robust" in f["interval_method"]
    for k in ("A", "B", "C"):
        assert wilson_missed[k] / sims > 0.3, k  # the independent-sessions range: the defect
    for k in nodes:
        assert missed[k] / sims <= 0.12, (k, missed[k])  # nominal 5%; 80 histories leave room for noise


def test_the_block_range_is_the_cluster_robust_t_interval_over_blocks_three_times_the_window():
    """SYNTHETIC: 12 three-week blocks of 2 sessions; the first 6 blocks are all 1, the last 6 all 0. By hand: mean 0.5; each
    block's residual sum is 2 - 2 x 0.5 = +-1, so the cluster variance is 12/11 x 12 = 13.0909. Blocks of 15 sessions show
    1 - (5^2 - 1) / (3 x 15 x 5) = 0.893333 of the variance of a 5-session outcome (V14, review2 E2-7), so the standard error is
    sqrt(13.0909 / 0.893333) / 24 = 0.159503; t(11, 0.975) = 2.2009852; interval 0.5 -+ 0.351062 = [0.148938, 0.851062]."""
    assert PS.block_weeks(5) == 3 and PS.block_weeks(10) == 6 and PS.block_weeks(21) == 13 and PS.block_weeks(1) == 1
    ref = date(2000, 1, 3)
    dates = [(ref + timedelta(days=21 * b + k)).isoformat() for b in range(12) for k in (0, 1)]
    vals = [1.0 if b < 6 else 0.0 for b in range(12) for _ in (0, 1)]
    r = PS.block_mean_interval(vals, dates, 5)
    assert r["blocks"] == 12 and r["block_weeks"] == 3
    assert r["low"] == pytest.approx(0.148938, abs=1e-6) and r["high"] == pytest.approx(0.851062, abs=1e-6)
    r11 = PS.block_mean_interval(vals[:-2], dates[:-2], 5)
    assert r11["low"] is None and "11 separate 3-week blocks" in r11["withheld"]


def test_the_block_range_misses_about_five_percent_at_the_smallest_samples_that_get_one():
    """SYNTHETIC null: 200 driftless walks of 180 sessions, outcome 5 sessions later higher (12-13 three-week blocks). The
    percentile of one-week blocks missed 12-13.5% here."""
    rng = np.random.default_rng(3)
    n, span, sims = 180, 5, 200
    days = _sessions(n + span)
    missed = given = 0
    for _ in range(sims):
        c = np.cumsum(rng.standard_normal(n + span))
        up = c[span:span + n] > c[:n]
        out = PS.allow_for_overlap({"type": "frequency"}, {"hits": [d for d, u in zip(days, up) if u], "misses": [d for d, u in zip(days, up) if not u]}, span)
        if out.get("interval_95"):
            given += 1
            missed += not (out["interval_95"][0] <= 50 <= out["interval_95"][1])
    assert given == sims
    assert missed / given <= 0.10, missed


def test_the_analysis_of_a_month_outcome_gives_no_chance_sentence():
    fig = {"type": "frequency", "k": 1608, "n": 2785, "percent": 57.7, "interval_95": [55.89, 59.56],
           "against_other_sessions": {"other_k": 3034, "other_n": 5682, "other_percent": 53.4, "difference_points": 4.3, "p_value": 0.00016}}
    rec = {"result_id": "abcdefabcdef", "kind": "study", "status": "confirmed", "symbol": "SPY",
           "plan": {"kind": "study", "measure": MONTH_END_ABOVE}, "figures": {"measure": fig}, "_measures": None}
    texts = " ".join(f["text"] for f in I.study(rec)["findings"])
    assert "by chance" not in texts and "spans 23 sessions" in texts and "the real range is wider" in texts


@pytest.mark.parametrize("k1,n1,k2,n2,exact", [(9, 10, 1, 10, 0.00109333), (9, 10, 2, 12, 0.00190522), (4, 50, 96, 950, 0.81028)])
def test_an_expected_count_between_5_and_10_uses_fishers_exact_test(k1, n1, k2, n2, exact):
    # exact = the total probability of the tables (same margins) no more likely than the observed one; min expected 5.0-5.5
    r = PS.two_proportions(k1, n1, k2, n2)
    assert r["method"] == "fisher_exact" and r["p_value"] == pytest.approx(exact, rel=1e-4)


def test_ten_or_more_expected_in_every_cell_keeps_the_z_test():
    assert PS.two_proportions(10, 20, 10, 20)["method"] == "z"  # 10 expected in every cell
    assert PS.two_proportions(400, 1000, 4500, 9000)["method"] == "z"
