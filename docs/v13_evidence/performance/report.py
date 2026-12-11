#!/usr/bin/env python
"""The measurement table of PROFILE.md, from raw.json. Re-run after an optimisation (measure.py, then this):

    python3 report.py            prints the table (markdown) and writes perf/table.md
    python3 report.py --merge    first folds the side files (raw_frontend.json, raw_bridge.json, bench_run.json) into raw.json
                                 when raw.json has no such key (they were measured in parallel to keep raw.json writes serial)

Each row: the operation, the target of section 9 of the brief, median, worst, n, and whether the median meets the target.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

PERF = Path(__file__).resolve().parent
RAW = PERF / "raw.json"


def merge_side() -> None:
    raw = json.loads(RAW.read_text())
    side = {"frontend": (PERF / "raw_frontend.json", "frontend"), "bridge": (PERF / "raw_bridge.json", None), "bench": (PERF / "bench_run.json", None)}
    for key, (p, inner) in side.items():
        if key in raw or not p.exists():
            continue
        d = json.loads(p.read_text())
        raw[key] = d[inner] if inner else d
    RAW.write_text(json.dumps(raw, indent=1, default=str))


def dig(d, *path):
    for k in path:
        if not isinstance(d, dict) or k not in d:
            return None
        d = d[k]
    return d


def fmt(x, unit="s"):
    if x is None:
        return "-"
    if unit == "ms":
        return f"{x:.0f} ms"
    return f"{x * 1000:.0f} ms" if x < 1 else f"{x:.2f} s"


# (group, operation, target text, target seconds or None, path in raw.json, scale to seconds)
ROWS = [
    ("Opening Strata", "engine: process start -> first good /api/health (warm, bytecode cached)", "< 3 s", 3, ("startup", "warm", "health"), 1),
    ("Opening Strata", "engine: process start -> first library page served (warm)", "< 3 s", 3, ("startup", "warm", "library_first_page"), 1),
    ("Opening Strata", "engine: process start -> /api/health, no bytecode (first start after install/update)", "< 3 s", 3, ("startup", "cold_no_bytecode", "health"), 1),
    ("Opening Strata", "import strata.api.app in a fresh interpreter (whole process)", "-", None, ("startup", "import_app_process"), 1),
    ("Opening Strata", "browser: home page first render, empty cache (built site served by the sandbox engine)", "< 3 s", 3, ("frontend", "browser", "timings", "home: first render, empty cache (ms)"), 1e-3),
    ("Opening Strata", "browser: home page first render, files cached", "< 3 s", 3, ("frontend", "browser", "timings", "home: first render, files cached (ms)"), 1e-3),
    ("Opening Strata", "browser: library page, first rows shown (files cached)", "< 3 s", 3, ("frontend", "browser", "timings", "library page, files cached: first rows shown (ms)"), 1e-3),
    ("Library (HTTP, engine warm)", "list, first page (200 entries)", "< 300 ms", 0.3, ("library", "routes", "list (first page, 200)"), 1),
    ("Library (HTTP, engine warm)", "search q=candle", "< 300 ms", 0.3, ("library", "routes", "search q=candle"), 1),
    ("Library (HTTP, engine warm)", "open the largest stored result", "< 300 ms", 0.3, ("library", "routes", "open largest result"), 1),
    ("Library (HTTP, engine warm)", "its trades page (all trades in one response)", "< 300 ms", 0.3, ("library", "routes", "largest result: trades page"), 1),
    ("Library (HTTP, engine warm)", "one trade with prices, a different trade each time", "< 200 ms", 0.2, ("library", "routes", "one trade with prices (a different trade each time)"), 1),
    ("Library (HTTP, engine warm)", "chart data: one session's bars, a different session each time", "< 200 ms", 0.2, ("library", "routes", "chart data: bars (a different session each time)"), 1),
    ("Library (HTTP, engine warm)", "chart data: daily candles SPY", "-", None, ("library", "routes", "chart data: daily candles SPY"), 1),
    ("Library (HTTP, engine warm)", "compare 3 backtests (repeat; the first call is in raw.json)", "-", None, ("library", "routes", "compare 3 backtests"), 1),
    ("Library (HTTP, engine warm)", "/api/overview", "-", None, ("library", "routes", "/api/overview"), 1),
    ("Saved research in the browser", "open stored result inside the running page: answer shown", "< 300 ms", 0.3, ("frontend", "browser", "timings", "open stored result in the page: answer shown (ms)"), 1e-3),
    ("Saved research in the browser", "open stored result inside the running page: trades listed", "< 300 ms", 0.3, ("frontend", "browser", "timings", "open stored result in the page: trades listed (ms)"), 1e-3),
    ("Saved research in the browser", "load the result page directly (files cached): trades listed", "< 300 ms", 0.3, ("frontend", "browser", "timings", "load the result page directly, files cached: trades listed (ms)"), 1e-3),
    ("Switching trades", "browser: open the first trade", "< 200 ms", 0.2, ("frontend", "browser", "timings", "open the first trade (ms)"), 1e-3),
    ("Switching trades", "browser: next trade, not seen before", "< 200 ms", 0.2, ("frontend", "browser", "timings", "switch to the next trade, not seen before (ms)"), 1e-3),
    ("Switching trades", "browser: back to a trade already seen", "< 200 ms", 0.2, ("frontend", "browser", "timings", "switch back to a trade already seen (ms)"), 1e-3),
]
for name, label, tgt, ts in (("simple_green_days", "simple: share of green days (SPY, all sessions)", "< 1 s", 1),
                             ("conditional_after_2pct_down", "conditional: after a 2% down day, next day up", "< 1 s", 1),
                             ("intraday_time_of_high", "intraday: time of the daily high, 2,751 sessions of minutes", "< 3 s", 3),
                             ("intraday_target_before_stop", "intraday: +0.5% before -0.5% from the open", "< 3 s", 3)):
    for mode in ("inline", "pool"):
        ROWS.append(("Studies (toolkit, no AI)", f"{label} [{mode}], first call in a fresh process", tgt, ts, ("studies", f"{name} [{mode}]", "first", "median"), None))
        ROWS.append(("Studies (toolkit, no AI)", f"{label} [{mode}], a related call (data already read)", tgt, ts, ("studies", f"{name} [{mode}]", "related", "median"), None))
        ROWS.append(("Cached identical calculation", f"{label} [{mode}], the identical call again", "near instant", 0.05, ("studies", f"{name} [{mode}]", "identical", "median"), None))
for mode in ("inline", "pool"):
    ROWS.append(("Options backtests (toolkit)", f"single 0DTE ATM call 09:35->15:30, 713 sessions [{mode}], first call", "3-5 s", 5, ("backtests", f"single_0dte [{mode}]", "first", "median"), None))
    ROWS.append(("Options backtests (toolkit)", f"the same, entry 10:00 (related) [{mode}]", "3-5 s", 5, ("backtests", f"single_0dte [{mode}]", "related", "median"), None))
    ROWS.append(("Cached identical calculation", f"single 0DTE backtest, identical call again [{mode}]", "near instant", 0.05, ("backtests", f"single_0dte [{mode}]", "identical", "median"), None))
ROWS += [
    ("Strategy batches", "run_backtests of 5 related configurations (2 workers)", "-", None, ("batches", "run_backtests_5", "seconds"), 1),
    ("Strategy batches", "run_backtests of 20 related configurations (2 workers)", "-", None, ("batches", "run_backtests_20", "seconds"), 1),
    ("Strategy batches", "100 related configurations, extrapolated linearly from the 20 (x5; not run)", "30-60 s", 60, ("batches", "run_backtests_20", "seconds"), 5),
    ("MCP", "python -m strata.mcp_server: process start -> initialised session", "-", None, ("mcp", "through_mcp", "start_to_initialised"), 1),
    ("MCP", "first list_tools", "-", None, ("mcp", "through_mcp", "first_list_tools"), 1),
    ("MCP", "describe_data through MCP (calls after the first; first call in raw.json)", "-", None, ("mcp", "through_mcp", "describe_data"), 1),
    ("MCP", "plan_guide through MCP (calls after the first; first call in raw.json)", "-", None, ("mcp", "through_mcp", "plan_guide"), 1),
    ("MCP", "run_study (simple) through MCP (calls after the first; first call in raw.json)", "< 1 s", 1, ("mcp", "through_mcp", "run_study_simple"), 1),
    ("MCP", "run_study (intraday) through MCP (calls after the first; first call in raw.json)", "< 3 s", 3, ("mcp", "through_mcp", "run_study_intraday"), 1),
    ("MCP", "run_backtest through MCP (calls after the first; first call in raw.json)", "3-5 s", 5, ("mcp", "through_mcp", "run_backtest"), 1),
    ("Conversation (Claude Code bridge, stand-in program, no model)", "start() returns (question accepted)", "immediate", 0.1, ("bridge", "new_conversation_plain_answer", "start_returns"), 1),
    ("Conversation (Claude Code bridge, stand-in program, no model)", "a whole stand-in turn read and stored", "-", None, ("bridge", "new_conversation_plain_answer", "turn_stored"), 1),
    ("Cancellation", "stop() returns", "< 500 ms", 0.5, ("bridge", "stop_slow", "stop_returns"), 1),
    ("Cancellation", "stop() -> the conversation reads as stopped", "< 500 ms", 0.5, ("bridge", "stop_slow", "conversation_reads_stopped"), 1),
]


def row_values(raw, path, scale):
    v = dig(raw, *path)
    if scale is None:  # a path that ends at "median": the summary is its parent
        parent = dig(raw, *path[:-1])
        if not isinstance(parent, dict) or parent.get("median") is None:
            return None, None, None
        return parent["median"], parent.get("worst"), parent.get("n")
    if not isinstance(v, dict) or v.get("median") is None:
        return None, None, None
    return v["median"] * scale, (v.get("worst") or 0) * scale, v.get("n")


def table(raw) -> str:
    out, group = [], None
    out.append("| Operation | Target | Median | Worst | n | Met? |")
    out.append("|---|---|---|---|---|---|")
    for g, label, tgt, ts, path, scale in ROWS:
        med, worst, n = row_values(raw, path, scale)
        if g != group:
            out.append(f"| **{g}** | | | | | |")
            group = g
        met = "-" if ts is None or med is None else ("yes" if med <= ts else "**no**")
        out.append(f"| {label} | {tgt} | {fmt(med)} | {fmt(worst)} | {n if n is not None else '-'} | {met} |")
    return "\n".join(out)


def main() -> int:
    if "--merge" in sys.argv:
        merge_side()
    raw = json.loads(RAW.read_text())
    t = table(raw)
    (PERF / "table.md").write_text(t + "\n")
    print(t)
    return 0


if __name__ == "__main__":
    sys.exit(main())
