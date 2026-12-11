"""Which stored results carry a maximum drawdown that leaves out the fall from the starting capital?
Reads a SNAPSHOT of the library (sandbox copy; read-only use). For each stored engine result (results/<id>/result.json) the
stored metrics.max_drawdown is set against the drawdown recomputed from the stored equity series with the account starting at
its capital. For each stored plan result (plan_results/<id>.json) figures.max_drawdown_dollars is recomputed the same way."""
import json
import sys
from pathlib import Path

D = Path(sys.argv[1])


def mdd(eq, start):
    peak, worst, worst_d = start, 0.0, 0.0
    for v in eq:
        if v is None:
            continue
        peak = max(peak, v)
        worst = min(worst, v / peak - 1)
        worst_d = max(worst_d, peak - v)
    return worst, worst_d


n = bad = 0
rows = []
for p in sorted((D / "results").glob("*/result.json")):
    try:
        r = json.loads(p.read_text())
    except Exception:  # noqa: BLE001
        continue
    m, s = r.get("metrics") or {}, r.get("series") or {}
    eq = s.get("equity") or []
    cap = ((r.get("config") or {}).get("capital") or {}).get("initial_capital") or m.get("initial_capital")
    if not eq or cap is None or m.get("max_drawdown") is None:
        continue
    n += 1
    true_pct, true_d = mdd(eq, float(cap))
    if abs(true_pct - m["max_drawdown"]) > 1e-9:
        bad += 1
        rows.append((p.parent.name, m["max_drawdown"], true_pct, m.get("max_drawdown_dollars"), -true_d, m.get("calmar")))
print(f"stored engine results with an equity series: {n}; with a stored max_drawdown that differs from the one measured from the starting capital: {bad}")
for rid, got, want, gd, wd, cal in sorted(rows, key=lambda x: x[1] - x[2], reverse=True)[:12]:
    print(f"  {rid}: stored {got * 100:.3f}% ({gd:,.2f})  from the starting capital {want * 100:.3f}% ({wd:,.2f})  stored calmar {cal}")
zero = sum(1 for r in rows if r[1] == 0)
print(f"  of these, stored as NO drawdown at all (0.0): {zero}")

n2 = bad2 = 0
for p in sorted((D / "plan_results").glob("*.json")):
    if p.name.endswith(".head.json"):
        continue
    try:
        r = json.loads(p.read_text())
    except Exception:  # noqa: BLE001
        continue
    if r.get("kind") != "backtest":
        continue
    f = r.get("figures") or {}
    eq = [v for _, v in ((r.get("_raw") or {}).get("equity") or [])]
    cap = (((r.get("plan") or {}).get("account") or {}).get("capital"))
    if not eq or cap is None or f.get("max_drawdown_dollars") is None:
        continue
    n2 += 1
    _, true_d = mdd(eq, float(cap))
    if abs(true_d - f["max_drawdown_dollars"]) > 0.005:
        bad2 += 1
        print(f"  plan result {p.stem}: stored max_drawdown_dollars {f['max_drawdown_dollars']:,.2f}  from the starting capital {true_d:,.2f}  (engine {((r.get('provenance') or {}).get('engine_version'))})")
print(f"stored plan backtests with an equity curve: {n2}; with a stored max_drawdown_dollars that differs: {bad2}")
