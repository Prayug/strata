"""`strata bench` without its write into the repository: run_benchmarks() is what `python -m strata.cli bench` runs, and
the comparison with benchmarks/baseline.json is read-only here; nothing is appended to benchmarks/history.jsonl."""
import json, sys, time
from pathlib import Path


def main():
    from strata import bench
    t0 = time.perf_counter()
    rec = bench.run_benchmarks(quick=False, real=False, out=lambda *a: print(*a, file=sys.stderr, flush=True))
    rec["wall_seconds"] = round(time.perf_counter() - t0, 2)
    base_p = bench.bench_dir() / "baseline.json"
    base = json.loads(base_p.read_text()) if base_p.exists() else None
    if base:
        a = bench.assess(rec, base)
        rec["comparison"] = a["workloads"]
        rec["suite"] = {k: v for k, v in a.items() if k != "workloads"}
    Path(sys.argv[1]).write_text(json.dumps(rec, indent=1))
    print("ok", rec["wall_seconds"])


if __name__ == "__main__":  # the suite's last workload starts worker processes by spawn, which import this file again
    main()
