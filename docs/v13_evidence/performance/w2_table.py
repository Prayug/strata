"""Before/after table for PERF-engine from measure.py's raw files (raw_w2_ref.json = reference tree, raw_w2_mine.json = with the change)."""
import json
import sys

P = "<scratch>/perf"
a, b = json.load(open(f"{P}/raw_w2_ref.json")), json.load(open(f"{P}/raw_w2_mine.json"))


def row(label, x, y):
    if not x or not y:
        print(f"| {label} | {x} | {y} | |")
        return
    print(f"| {label} | {x['median']:.2f} s (worst {x['worst']:.2f}, best {x['best']:.2f}, n={x['n']}) | {y['median']:.2f} s (worst {y['worst']:.2f}, best {y['best']:.2f}, n={y['n']}) | {y['median'] / x['median']:.2f} |")


print("| measurement | before (reference tree) | after | after/before |")
print("|---|---|---|---|")
for mode in ("inline", "pool"):
    k = f"single_0dte [{mode}]"
    for call in ("first", "related", "identical"):
        row(f"0DTE ATM call 09:35->15:30, 713 sessions [{mode}] {call}", a["backtests"].get(k, {}).get(call), b["backtests"].get(k, {}).get(call))
    for call in ("first",):
        x, y = a["backtests"].get(k, {}).get(call, {}), b["backtests"].get(k, {}).get(call, {})
        print(f"|   inside the job [{mode}] {call} | {x.get('inside_the_job_median')} | {y.get('inside_the_job_median')} | |")
    x, y = a["backtests"].get(k, {}).get("peak_rss_mb"), b["backtests"].get(k, {}).get("peak_rss_mb")
    print(f"|   peak RSS of the process [{mode}] MB | {x and x['median']} | {y and y['median']} | |")
    x, y = a["backtests"].get(k, {}).get("peak_rss_worker_mb"), b["backtests"].get(k, {}).get("peak_rss_worker_mb")
    if x or y:
        print(f"|   peak RSS of the worker [{mode}] MB | {x and x['median']} | {y and y['median']} | |")
for n in (5, 20):
    k = f"run_backtests_{n}"
    row(f"run_backtests of {n} related configurations, 2 workers", a.get("batches", {}).get(k, {}).get("seconds"), b.get("batches", {}).get(k, {}).get("seconds"))
print()
print("load average (1 min) before/after each block:", {s: (a.get(s, {}).get("load1_before"), a.get(s, {}).get("load1_after")) for s in ("backtests", "batches")},
      {s: (b.get(s, {}).get("load1_before"), b.get(s, {}).get("load1_after")) for s in ("backtests", "batches")})
print("per-child load1 (backtests):", [a["backtests"].get(f"single_0dte [{m}]", {}).get("load1") for m in ("inline", "pool")],
      [b["backtests"].get(f"single_0dte [{m}]", {}).get("load1") for m in ("inline", "pool")])
for f, d in (("ref", a), ("mine", b)):
    for k in ("run_backtests_5", "run_backtests_20"):
        for r in d.get("batches", {}).get(k, {}).get("runs", []):
            print(f, k, {x: r.get(x) for x in ("seconds", "statuses", "peak_rss_one_worker_mb", "error") if x in r})
