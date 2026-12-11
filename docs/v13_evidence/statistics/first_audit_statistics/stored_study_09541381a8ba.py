"""The stored study 09541381a8ba (library SNAPSHOT, read-only): 'How often does SPY recover from a 5% swing in a day, within
a week?'. Its page says the gap to the other sessions 'would come up fewer than 1 time in 100 by chance' (stored p = 1.2e-05,
a pooled z-test that treats its 22 sessions as 22 independent draws). The sessions' own dates say how independent they are."""
import json
import sys
from collections import Counter
from datetime import date

from scipy import stats as st

from strata.plan import insight
from strata.research import robust as R

r = json.load(open(sys.argv[1] + "/plan_results/09541381a8ba.json"))
m = r["_raw"]["first"]["measure"]
hits, misses = m["hits"], m["misses"]
f = r["figures"]["measure"]
print("question:", r["question"])
print("stored:", f["k"], "of", f["n"], "=", round(f["percent"], 1), "% ; other sessions", round(f["against_other_sessions"]["other_percent"], 1), "% ; stored p", f["against_other_sessions"]["p_value"])
print("what the page says:", next(x["text"] for x in insight.study(r)["findings"] if x["id"] == "baseline"))
dates = sorted(hits + misses)
print("the 22 sessions by year-month:", dict(Counter(d[:7] for d in dates)))
gaps = [(date.fromisoformat(b) - date.fromisoformat(a)).days for a, b in zip(dates, dates[1:])]
print("sessions that are within 7 calendar days of another qualifying session (their 5-session outcome windows overlap):",
      sum(1 for i, d in enumerate(dates) if (i > 0 and gaps[i - 1] <= 7) or (i < len(gaps) and gaps[i] <= 7)), "of", len(dates))
print("separate calendar weeks:", len({date.fromisoformat(d).isocalendar()[:2] for d in dates}), "; separate calendar months:", len({d[:7] for d in dates}))
h = [1.0 if d in set(hits) else 0.0 for d in dates]
for by in ("week", "month"):
    c = R.cluster_prop_ci(h, dates, by)
    print(f"the research layer's own interval for the share, resampling whole {by}s: {[round(100 * x, 1) for x in c['ci']]} ({c['clusters']} clusters, method {c['method']}); the stored independent-draws range is {f['interval_95']}")
print("exact binomial against the other sessions' 79.05% (still assumes independent draws):", st.binomtest(f["k"], f["n"], 0.7905).pvalue)
g = R.grade(f["n"], len({date.fromisoformat(d).isocalendar()[:2] for d in dates}), 1e-5)
print("the research layer's own rule for this sample (robust.grade):", g["level"], "-", g["label"], g["reasons"])
