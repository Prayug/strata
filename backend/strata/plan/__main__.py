"""Research plans from the command line: the manual way in for a plan written by hand or by any outside assistant.

    python -m strata.plan guide [study|backtest|all]     what to give an assistant so that it can write a plan
    python -m strata.plan schema                          the plan's JSON Schema
    python -m strata.plan tools                           the tool definitions and instructions, as JSON
    python -m strata.plan check PLAN.json                 is it valid, and what exactly would be calculated (the reading)
    python -m strata.plan run PLAN.json [--question "…"]  check it, run it, verify it, print the result
                                                          (a JSON list of backtest plans runs them together: run_backtests)
    python -m strata.plan show RESULT_ID                  a stored result again

PLAN.json may be `-` for standard input. Exit status: 0 done, 1 the plan was refused (the reasons are printed), 2 the result
is withheld as unconfirmed, 3 the calculation could not be run (time, memory, a defect).

Like the MCP server this holds no credential, stays offline, reads the market store and the application's database without
writing to them, and writes only the folder of results and the list of what is running.
"""
from __future__ import annotations

import json
import sys

from strata import mcp_server as M
from strata.plan.affected import in_words


def _emit(obj, as_json: bool) -> None:
    if as_json or not isinstance(obj, dict):
        print(json.dumps(obj, indent=2, default=str, ensure_ascii=False))
        return
    for line in _lines(obj):
        print(line)


def _lines(out: dict) -> list[str]:
    """A result or a refusal as plain lines for a person at a terminal."""
    if "error" in out:
        e = out["error"]
        lines = [f"NOT RUN ({e.get('kind')}): {e.get('message')}"] + [f"  {p.get('path')}: {p.get('message')}" for p in e.get("problems") or []]
        return lines + ([e["hint"]] if e.get("hint") else [])
    if out.get("valid") is False:
        return [f"NOT VALID: {out.get('message')}"] + [f"  {p.get('path')}: {p.get('message')}" for p in out.get("problems") or []] + [out.get("hint") or ""]
    lines = []
    if out.get("valid") is True:
        lines.append("VALID. This is what would be calculated:")
    if out.get("reading"):
        lines.append(f"  {out['reading']}")
    for a in out.get("assumptions") or []:
        lines.append(f"  assumed: {a}")
    old = [f"  {in_words(out['stale'])}"] if out.get("stale") else []
    if out.get("headline") and out.get("status") == "withheld":
        return lines + _withheld_lines(out) + old
    if out.get("headline"):
        lines += ["", f"{str(out.get('status', '')).upper()}  (result {out.get('result_id')})", f"  {out['headline']}", *old]
        if out.get("sample"):  # a futures brief's short-sample note
            lines.append(f"  sample: {out['sample']}")
        for n in out.get("notes") or []:
            lines.append(f"  note: {n}")
        chk = out.get("check") or {}
        # from the status, never from check.agree alone (V11, after the evaluation: a study withheld on a later measure once
        # said "agreed" here)
        agreed = out.get("status") in ("confirmed", "empty") and chk.get("agree") is not False
        lines.append(f"  verification: {'agreed' if agreed else 'DID NOT AGREE'}. {chk.get('method') or ''}")
        for c in chk.get("failed") or []:
            lines.append(f"    failed check {c.get('name')}: {c.get('detail')}")
        more = out.get("more") or []
        lines += ["", f"figures ({out.get('measure')}):" if more else "figures:", json.dumps(out.get("figures"), indent=2, default=str)]
        for m in more:
            lines += ["", f"figures ({m.get('measure')}):", json.dumps(m.get("figures"), indent=2, default=str)]
    return lines


def _withheld_lines(out: dict) -> list[str]:
    """A withheld result (V11, after the evaluation): WITHHELD, its headline and why, free of values; then, under one line
    that says so, the unconfirmed values (the result's technical details), which are not an answer."""
    chk = out.get("check") or {}
    lines = ["", f"WITHHELD  (result {out.get('result_id')})", f"  {out.get('headline')}",
             f"  verification: withheld, a check did not pass. {chk.get('method') or ''}".rstrip()]
    for c in chk.get("failed") or []:
        if isinstance(c, dict):
            lines.append(f"  failed check \"{c.get('name')}\": {c.get('in_words')}")
    for w in chk.get("differ_in") or []:
        lines.append(f"  the two calculations differ in {w}")
    for n in out.get("notes") or []:
        lines.append(f"  note: {n}")
    un = {k: v for k, v in (out.get("unconfirmed") or {}).items() if k != "what_this_is"}
    if un:
        lines += ["", "TECHNICAL DETAILS. The following are UNCONFIRMED values of a result that failed its checks, not an answer: they are here only "
                  "to look into the failure.", json.dumps(un, indent=2, default=str)]
    return lines


def main(argv: list[str] | None = None) -> int:
    M.seal_environment()
    import argparse
    ap = argparse.ArgumentParser(prog="strata.plan", description="Check and run research plans written by hand or by an outside assistant.")
    ap.add_argument("--data-dir", help="the Strata data folder (default: STRATA_DATA_DIR, else the repository's data/)")
    ap.add_argument("--results-dir", help="where results are kept (default: <data>/plan_results)")
    ap.add_argument("--json", action="store_true", help="print the tool's JSON instead of plain lines")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("guide", help="how to write a plan (give this text to the assistant that writes it)")
    p.add_argument("topic", nargs="?", default="all", choices=["study", "backtest", "all", "futures", "account"])
    sub.add_parser("schema", help="the plan's JSON Schema")
    sub.add_parser("tools", help="the tool definitions and the instructions a model is given")
    p = sub.add_parser("check", help="check a plan and show what would be calculated")
    p.add_argument("plan", help="a JSON file, or - for standard input")
    p = sub.add_parser("run", help="check, run and verify a plan")
    p.add_argument("plan", help="a JSON file, or - for standard input")
    p.add_argument("--question", default=None, help="the request the plan answers, kept with the result")
    p = sub.add_parser("show", help="a stored result again")
    p.add_argument("result_id")
    a = ap.parse_args(sys.argv[1:] if argv is None else argv)

    if a.cmd == "guide":
        from strata.plan import guide
        print(guide.guide(a.topic))
        return 0
    if a.cmd == "schema":
        from pydantic import TypeAdapter

        from strata.plan import schema
        print(json.dumps(TypeAdapter(schema.Plan).json_schema(), indent=2))
        return 0
    if a.cmd == "tools":
        from strata.plan import toolkit
        print(json.dumps({"instructions": toolkit.INSTRUCTIONS, "tools": toolkit.TOOLS}, indent=2))
        return 0

    # one calculation at a time, except for a list of backtest plans, which runs as many at once as the MCP server would
    a.workers, a.memory_mb, a.wait_seconds, a.study_seconds, a.backtest_seconds = M.default_workers(), 4096, 30.0, 120.0, 480.0
    a.via, a.conversation = "command_line", None  # every result stored from here says so (CONTRACT B)
    tk, pool = M.build_toolkit(a)
    try:
        if a.cmd == "show":
            out = tk.call("get_result", {"result_id": a.result_id})
        else:
            try:
                text = sys.stdin.read() if a.plan == "-" else open(a.plan, encoding="utf-8").read()
            except OSError as e:
                print(f"cannot read the plan: {e}", file=sys.stderr)
                return 1
            if a.cmd == "check":
                out = tk.call("check_plan", {"plan": text})
            else:
                kind, j = None, None
                try:
                    j = json.loads(text)
                    kind = (j.get("plan") if isinstance(j, dict) and set(j) == {"plan"} else j).get("kind") if isinstance(j, dict) else None
                except (ValueError, AttributeError):
                    pass
                if isinstance(j, list):  # a list of backtest plans: run_backtests, printed as its JSON
                    out = tk.call("run_backtests", {"plans": j, **({"question": a.question} if a.question else {})})
                    _emit(out, True)
                    if "error" in out or any(x.get("error") for x in out.get("results") or []):
                        return 1
                    return 2 if any(x.get("status") == "withheld" for x in out.get("results") or []) else 0
                # a futures backtest goes through run_backtest too (the toolkit sends it to strata.futures)
                out = tk.call("run_backtest" if kind in ("backtest", "futures_backtest") else "run_study",
                              {"plan": text, **({"question": a.question} if a.question else {})})
        _emit(out, a.json)
        if "error" in out:
            return 1 if out["error"].get("kind") in ("invalid_plan", "invalid_arguments", "not_found") else 3
        if out.get("valid") is False:
            return 1
        return 2 if out.get("status") == "withheld" else 0
    finally:
        pool.close()


if __name__ == "__main__":
    sys.exit(main())
