"""strata.plan.result.figures + strata.plan.insight.study on hand-built counts (synthetic): a handful of qualifying sessions
set against thousands of others. The page's sentence comes from a pooled z-test (a normal approximation) and is gated only on
the size of the OTHER group. The exact answer for a 2x2 table is Fisher's test (scipy), worked out here beside it."""
from scipy import stats as st

from strata.plan import insight, result as RS
from strata.plan.insight import times_in_100

CASES = [  # (k, n) on the qualifying sessions; (bk, bn) over every session with a value
    ("2 of 10 qualifying sessions against 2% elsewhere", 2, 10, 172, 8510),
    ("0 of 3 qualifying sessions against 79% elsewhere", 0, 3, 6718, 8501),
    ("3 of 4 qualifying sessions against 20% elsewhere", 3, 4, 1703, 8504),
    ("1 of 1 qualifying session against 3% elsewhere", 1, 1, 256, 8501),
]
for name, k, n, bk, bn in CASES:
    m = {"type": "frequency", "k": k, "n": n, "percent": 100 * k / n, "baseline": {"k": bk, "n": bn, "percent": 100 * bk / bn}}
    fig = RS.figures(m, None)
    rec = {"status": "confirmed", "kind": "study", "symbol": "SPY", "plan": {"where": [{}]}, "measure": "how often X", "headline": "", "figures": {"measure": fig},
           "_raw": {"first": {"measure": {"type": "frequency", "hits": [], "misses": []}}}}
    said = next((f for f in insight.study(rec)["findings"] if f["id"] == "baseline"), None)
    exact = st.fisher_exact([[k, n - k], [bk - k, (bn - n) - (bk - k)]]).pvalue
    p = fig["against_other_sessions"]["p_value"]
    print(name)
    print(f"  observed: p = {p:.2e} -> the page says: \"{said['text'] if said else '(no sentence)'}\"  [tone {said['tone'] if said else '-'}]")
    print(f"  expected: Fisher's exact p = {exact:.2e} -> \"{times_in_100(exact)}\"; the stored p is {exact / p:,.0f} times too small")
    print()
