"""Stored Research Lab studies (results/<id>/study.json in the library SNAPSHOT, read-only) put through
strata.research.stats.study_robustness as GET /api/runs/{id}/robustness does. Counts: (a) studies where the qualifying
sessions are significantly BELOW the baseline and the only reason the 'Consistent across years' check fails is that it
counts years above the baseline; (b) signal-timed studies, whose qualifying sessions are measured from the signal and whose
baseline is measured from the open."""
import json
import sys
from pathlib import Path

from strata.research import stats as ST

D = Path(sys.argv[1]) / "results"
n = sig_t = below_fail = err = 0
levels: dict = {}
sig_levels: dict = {}
for p in sorted(D.glob("*/study.json")):
    try:
        res = json.loads(p.read_text())
        if not (res.get("stats") or {}).get("qualifying_sessions"):
            continue
        rob = ST.study_robustness(res)
    except Exception as e:  # a stored result of an older shape
        err += 1
        continue
    n += 1
    levels[rob["level"]] = levels.get(rob["level"], 0) + 1
    cfg = res.get("config") or {}
    signal = cfg.get("entry_time") == "signal" or bool(cfg.get("sequence"))
    st = res["stats"]
    pb, pq = st.get("baseline_probability"), st.get("probability")
    chk = {c["name"]: c for c in rob["checks"]}
    if signal:
        sig_t += 1
        sig_levels[rob["level"]] = sig_levels.get(rob["level"], 0) + 1
        d = chk.get("Different from the baseline")
        print(f"  signal-timed {p.parent.name}: qualifying {100 * (pq or 0):.1f}% vs baseline (from the open) {100 * (pb or 0):.1f}%; "
              f"'Different from the baseline' ok={d['ok'] if d else None}; verdict [{rob['level']}]")
    yrs = [y for y in res.get("by_year", []) if y["n"] >= 5 and y.get("probability") is not None]
    yc, dc = chk.get("Consistent across years"), chk.get("Different from the baseline")
    if yc and dc and dc["ok"] and not yc["ok"] and pb is not None and pq is not None and pq < pb and yrs:
        below = sum(1 for y in yrs if y["probability"] < pb)
        if below / len(yrs) >= 0.6:
            below_fail += 1
            print(f"  direction {p.parent.name}{' (signal-timed)' if signal else ''}: {100 * pq:.1f}% vs baseline {100 * pb:.1f}%, below it in {below} of {len(yrs)} years; check says {yc['detail']!r}; verdict [{rob['level']}]")
print(f"stored studies read: {n} (unreadable {err}); verdict levels {levels}")
print(f"signal-timed: {sig_t}, verdict levels {sig_levels}")
print(f"significantly below the baseline in at least 60% of years, yet 'Consistent across years' fails: {below_fail}")
