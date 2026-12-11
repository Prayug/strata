"""strata.research.stats.study_robustness on a synthetic study whose qualifying sessions hit the target LESS often than the
baseline in every single year (30% against about 55%).

By hand: the difference is large, has the same sign in all 8 years and in the later 30% of history, so every check that asks
"is it consistent" should pass and the verdict should be the 'consistent' one. Mirror fixture: the same study with the rates
swapped (qualifying 55%, others 30%) must get the same verdict, since only the sign of the difference changed."""
from datetime import date, timedelta

import numpy as np

from strata.research import stats as RS


def study(p_q: float, p_rest: float, seed: int = 3) -> dict:
    rng = np.random.default_rng(seed)
    d, days = date(2016, 1, 4), []
    while d <= date(2023, 12, 29):
        if d.weekday() < 5:
            days.append(d.isoformat())
        d += timedelta(days=1)
    qual = rng.random(len(days)) < 0.2
    hit = np.where(qual, rng.random(len(days)) < p_q, rng.random(len(days)) < p_rest)
    sessions = [{"date": dd, "outcome": "target" if h else "neither", "end_return_pct": 0.0} for dd, q, h in zip(days, qual, hit) if q]
    by_year = []
    for y in sorted({dd[:4] for dd in days}):
        rows = [s for s in sessions if s["date"][:4] == y]
        by_year.append({"year": y, "n": len(rows), "probability": sum(s["outcome"] == "target" for s in rows) / len(rows)})
    stats = {"qualifying_sessions": len(sessions), "ambiguous": 0, "target_first": sum(s["outcome"] == "target" for s in sessions), "baseline_probability": float(hit.mean())}
    return {"stats": stats, "sessions": sessions, "by_year": by_year, "config": {"entry_time": "open"},
            "baseline_sessions": {"dates": days, "outcomes": "".join("t" if h else "n" for h in hit)}}


for name, (pq, pr) in {"qualifying sessions hit LESS often (30% vs 55%)": (0.30, 0.55), "mirror: qualifying sessions hit MORE often (55% vs 30%)": (0.55, 0.30)}.items():
    res = study(pq, pr)
    rob = RS.study_robustness(res)
    yrs = [(y["year"], round(y["probability"], 2)) for y in res["by_year"]]
    print(name)
    print("  share by year:", yrs, " baseline:", round(res["stats"]["baseline_probability"], 3))
    for c in rob["checks"]:
        print(f"  check {c['name']!r}: ok={c['ok']}  {c['detail']}")
    print(f"  verdict observed: [{rob['level']}] {rob['verdict']}")
    print("  verdict expected: [supported] ... consistent across years and in later data (the difference has one sign in all 8 years)")
    print()
