"""Research Lab robustness (strata.research.stats.study_robustness) of a condition that reaches its target LESS often than the
baseline: the same verdict as its mirror image. Synthetic sessions, seeded."""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np

from strata.research import stats as RS


def _study(p_q: float, p_rest: float, end_q: float = 0.0, end_rest: float = 0.0, seed: int = 3) -> dict:
    rng = np.random.default_rng(seed)
    d, days = date(2016, 1, 4), []
    while d <= date(2023, 12, 29):
        if d.weekday() < 5:
            days.append(d.isoformat())
        d += timedelta(days=1)
    qual = rng.random(len(days)) < 0.2
    hit = np.where(qual, rng.random(len(days)) < p_q, rng.random(len(days)) < p_rest)
    ends = np.where(qual, rng.normal(end_q, 0.5, len(days)), rng.normal(end_rest, 0.5, len(days)))
    sessions = [{"date": dd, "outcome": "target" if h else "neither", "end_return_pct": float(e)}
                for dd, q, h, e in zip(days, qual, hit, ends) if q]
    by_year = []
    for y in sorted({dd[:4] for dd in days}):
        rows = [s for s in sessions if s["date"][:4] == y]
        by_year.append({"year": y, "n": len(rows), "probability": sum(s["outcome"] == "target" for s in rows) / len(rows)})
    stats = {"qualifying_sessions": len(sessions), "ambiguous": 0, "target_first": sum(s["outcome"] == "target" for s in sessions),
             "baseline_probability": float(hit.mean())}
    return {"stats": stats, "sessions": sessions, "by_year": by_year,
            "config": {"entry_time": "open", "target": {"kind": "pct", "value": 0.5}, "measure": "touch"},
            "baseline_sessions": {"dates": days, "outcomes": "".join("t" if h else "n" for h in hit), "end_returns": [float(e) for e in ends]}}


def _check(rob: dict, name: str) -> dict:
    return next(c for c in rob["checks"] if c["name"] == name)


def test_a_rate_below_the_baseline_every_year_is_consistent_like_its_mirror():
    low, high = RS.study_robustness(_study(0.30, 0.55)), RS.study_robustness(_study(0.55, 0.30))
    assert _check(low, "Consistent across years")["ok"] and "below" in _check(low, "Consistent across years")["detail"]
    assert _check(high, "Consistent across years")["ok"] and "above" in _check(high, "Consistent across years")["detail"]
    assert low["level"] == high["level"]


def test_the_direction_check_follows_the_sign_of_the_finding():
    # reached less often, and the sessions end lower than the others: the direction that goes with the finding
    rob = RS.study_robustness(_study(0.30, 0.55, end_q=-0.3, end_rest=0.1))
    assert _check(rob, "Direction, not just a wider range")["ok"]
    mirror = RS.study_robustness(_study(0.55, 0.30, end_q=0.3, end_rest=-0.1))
    assert _check(mirror, "Direction, not just a wider range")["ok"] and rob["level"] == mirror["level"]


def test_a_signal_timed_study_is_not_tested_against_a_baseline_measured_from_the_open():
    res = _study(0.27, 0.61)
    res["config"]["entry_time"] = "signal"
    rob = RS.study_robustness(res)
    check = _check(rob, "Different from the baseline")
    assert rob["full"]["p_value"] is None and not check["ok"] and check["detail"].startswith("no test")
    assert rob["level"] == "none" and "no test against the baseline" in rob["verdict"]
