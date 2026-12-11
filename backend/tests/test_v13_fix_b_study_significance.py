"""A study's range and chance figure when its outcome spans several sessions, and when few sessions qualify.

All data is synthetic: a driftless random walk (true rate 50% on both sides) or hand-made counts. The outcome "the close h
sessions later is higher" is shared by neighbouring sessions; the pooled z-test called a no-effect condition unlikely to be
chance in 29-56% of histories and the Wilson range missed the true rate as often. A measure that spans several sessions now gets
a range from resampled calendar blocks and no z-test (with the reason); a small qualifying group gets Fisher's exact test and no
chance sentence."""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pytest

from strata.plan import insight as I
from strata.plan import result as R
from strata.plan import stats as PS


def _outcome(h: int) -> dict:
    return {"type": "frequency", "outcome": {"type": "compare", "left": {"type": "close", "day": h}, "op": ">", "right": {"type": "close", "day": 0}}}


def _sessions(n: int) -> list[str]:
    out, d = [], date(2000, 1, 3)
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


DATES = _sessions(2500)


def _history(rng, h: int) -> dict:
    """Selected sessions: close below its 50-session average; outcome: the close h sessions later is higher."""
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, len(DATES) + h)))
    sma = np.convolve(c, np.ones(50) / 50, "valid")          # sma[i] ends at session i + 49
    idx = np.arange(49, len(DATES))
    up = c[idx + h] > c[idx]
    sel = c[idx] < sma[: len(idx)]
    hits = [DATES[i] for i, s, u in zip(idx, sel, up) if s and u]
    misses = [DATES[i] for i, s, u in zip(idx, sel, up) if s and not u]
    return {"type": "frequency", "k": len(hits), "n": len(hits) + len(misses), "percent": 100 * len(hits) / (len(hits) + len(misses)),
            "hits": hits, "misses": misses, "unknown": [], "baseline": {"k": int(up.sum()), "n": int(up.size)}}


def test_an_outcome_ten_sessions_ahead_gets_a_block_range_that_covers_the_true_rate_and_no_z_test():
    rng = np.random.default_rng(11)
    sims, missed_old, missed_new = 60, 0, 0
    for _ in range(sims):
        m = _history(rng, 10)
        f = R.figures(m, _outcome(10))
        lo, hi = f["interval_95"]
        missed_new += not (lo <= 50 <= hi)
        w = PS.wilson(m["k"], m["n"])
        missed_old += not (w[0] <= 50 <= w[1])
        assert f["against_other_sessions"]["p_value"] is None and "10 sessions" in f["against_other_sessions"]["p_value_withheld"]
        # statistics review S3: a cluster-robust t interval over calendar blocks replaced the resampled percentile
        assert "-week blocks taken as the independent draws" in f["interval_method"]
    assert missed_old / sims > 0.25   # the Wilson range: the defect
    assert missed_new / sims <= 0.15  # nominal 5%; 60 histories leave room for noise


def test_an_outcome_on_the_next_session_keeps_the_wilson_range_and_the_z_test():
    m = _history(np.random.default_rng(1), 1)
    f = R.figures(m, _outcome(1))
    w = PS.wilson(m["k"], m["n"])
    assert f["interval_95"] == [round(w[0], 2), round(w[1], 2)] and "interval_method" not in f
    assert f["against_other_sessions"]["p_value"] is not None


def test_horizon_counts_the_sessions_a_measure_spans():
    assert PS.horizon(_outcome(1)) == 1
    assert PS.horizon({"outcome": {"left": {"day": 5}, "right": {"day": -1}}}) == 6
    assert PS.horizon(None) == 0


def test_the_analysis_of_a_stored_study_with_a_week_long_outcome_gives_no_chance_sentence():
    fig = {"type": "frequency", "k": 90, "n": 220, "percent": 40.9, "interval_95": [34.6, 47.5],
           "against_other_sessions": {"other_k": 3000, "other_n": 3800, "other_percent": 78.9, "difference_points": -38.0, "p_value": 1e-5}}
    rec = {"result_id": "abcdefabcdef", "kind": "study", "status": "confirmed", "symbol": "SPY",
           "plan": {"kind": "study", "measure": {"type": "frequency", "outcome": {"type": "any", "of": [
               {"type": "compare", "left": {"type": "close", "day": d}, "op": ">=", "right": {"type": "close", "day": -1}} for d in range(1, 6)]}}},
           "figures": {"measure": fig}, "_measures": None}
    ins = I.study(rec)
    texts = " ".join(f["text"] for f in ins["findings"])
    assert "by chance" not in texts and "No chance figure is given" in texts and "the real range is wider" in texts


@pytest.mark.parametrize("k1,n1,k2,n2,exact", [(1, 1, 255, 8500, 0.0301), (2, 10, 170, 8500, 0.0164), (3, 4, 1700, 8500, 0.0273)])
def test_small_expected_counts_use_fishers_exact_test(k1, n1, k2, n2, exact):
    r = PS.two_proportions(k1, n1, k2, n2)
    assert r["method"] == "fisher_exact" and r["p_value"] == pytest.approx(exact, abs=5e-4)


def test_large_counts_keep_the_z_test():
    assert PS.two_proportions(400, 1000, 4500, 9000)["method"] == "z"


def test_one_qualifying_session_gets_no_chance_sentence():
    m = {"type": "frequency", "k": 1, "n": 1, "percent": 100.0, "hits": ["2024-03-04"], "misses": [], "unknown": [],
         "baseline": {"k": 256, "n": 8501}}
    fig = R.figures(m, _outcome(1))
    rec = {"result_id": "abcdefabcdef", "kind": "study", "status": "confirmed", "symbol": "SPY",
           "plan": {"kind": "study", "measure": _outcome(1)}, "figures": {"measure": fig}}
    base = next(f for f in I.study(rec)["findings"] if f["id"] == "baseline")
    assert "by chance" not in base["text"] and "too small" in base["text"] and base["tone"] == "caution"
