"""Strata as a local Model Context Protocol (MCP) server.

    python -m strata.mcp_server [--data-dir PATH] [--results-dir PATH] [--workers 2] [--memory-mb 4096]
                                [--study-seconds 60] [--backtest-seconds 240] [--results-mb 2048]
    python -m strata.mcp_server --self-test        start, list the tools through a real MCP client, run one study, stop

An AI assistant (Claude Code, Claude Desktop, or any other MCP client) starts this program and talks to it over standard
input and output. It is given the research tools of `strata.plan.toolkit` and nothing else: what is stored, how to write a
research plan, checking and running a plan, the sessions and trades behind a result, chart data, and the research already
saved in the application. The assistant does the understanding; every number comes from a tool.

What this process can and cannot do, by construction:

  market data      read only. The server refuses to start on a folder that is not an existing Strata store, so it never
                   creates one, and no tool takes a file name or a path.
  saved research   the application's database is opened read-only.
  results          written only to one folder (`<data>/plan_results`, or --results-dir), two small files per result (the
                   result, and a short entry for listings), named by a 12-character id the server makes itself. Nothing
                   deletes old results. The folder has a size limit (--results-mb, default 2048): once its .json files hold that
                   much, run_study and run_backtest are refused before calculating anything, and stored results stay readable.
  credentials      every environment variable that looks like a key, token or secret is removed before any part of Strata is
                   loaded, the `.env` file is not read, and the lookup of stored keys is switched off: the process and its
                   workers hold no provider credential, so no tool result can contain one.
  network          none. The process is told to stay offline; nothing here downloads, and no language model is called.
  brokerage        none. There is no order, account or trading code behind any tool.
  time and memory  each calculation runs in one of a fixed number of worker processes with a time limit and a memory limit;
                   one that exceeds either is stopped and the tool returns the reason. A request beyond the number of workers
                   waits, then is refused.

Connecting (Claude Code):   claude mcp add strata -- /path/to/backend/.venv/bin/python -m strata.mcp_server
docs/MCP.md has the other clients and a walk-through.
"""
from __future__ import annotations

import math
import os
import re
import sys

_SECRET = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|AUTH)", re.I)


def seal_environment() -> list[str]:
    """Remove every credential-looking variable and switch off every way this process could obtain one. Called before
    anything of Strata is imported: `strata.config` copies provider keys out of the environment the moment it loads."""
    gone = sorted(k for k in os.environ if _SECRET.search(k))
    for k in gone:
        os.environ.pop(k, None)
    os.environ["STRATA_NO_DOTENV"] = "1"
    os.environ["STRATA_SEALED"] = "1"
    os.environ["STRATA_OFFLINE"] = "1"
    os.environ["STRATA_INSTANCE_GUARD"] = "0"  # a reader takes no lease on the data folder; the application may be running beside it
    return gone


def _parse(argv: list[str]):
    import argparse
    ap = argparse.ArgumentParser(prog="strata.mcp_server", description="Strata research tools as a local MCP server (stdio).")
    ap.add_argument("--data-dir", help="the Strata data folder (default: STRATA_DATA_DIR, else the repository's data/)")
    ap.add_argument("--results-dir", help="where results are kept (default: <data>/plan_results)")
    ap.add_argument("--workers", type=int, default=2, help="calculations that may run at once (default 2)")
    ap.add_argument("--memory-mb", type=int, default=4096, help="memory limit of one calculation worker (default 4096)")
    ap.add_argument("--study-seconds", type=float, default=60.0, help="time limit of one study (default 60)")
    ap.add_argument("--backtest-seconds", type=float, default=240.0, help="time limit of one backtest (default 240)")
    ap.add_argument("--results-mb", type=float, default=2048.0,
                    help="size limit of the results folder; at it, run_study and run_backtest are refused and nothing is deleted (default 2048)")
    ap.add_argument("--wait-seconds", type=float, default=30.0, help="how long a request waits for a free worker before it is refused (default 30)")
    ap.add_argument("--self-test", action="store_true", help="connect to a copy of this server with a real MCP client, call a few tools, print what happened, and exit")
    a = ap.parse_args(argv)
    if not 1 <= a.workers <= 8:
        ap.error("--workers must be between 1 and 8")
    if a.memory_mb < 256:
        ap.error("--memory-mb must be at least 256")
    if not (math.isfinite(a.results_mb) and a.results_mb > 0):
        ap.error("--results-mb must be a number more than 0 (not inf or nan)")
    return a


def build_toolkit(a):
    """The toolkit this server serves, or SystemExit with a plain reason when the data folder is not a Strata store."""
    from pathlib import Path
    if a.data_dir:
        os.environ["STRATA_DATA_DIR"] = str(Path(a.data_dir).expanduser().resolve())
    from strata.config import get_settings
    from strata.data.store import MarketStore
    from strata.plan.toolkit import Limits, Toolkit
    from strata.plan.worker import Pool
    settings = get_settings()
    market = settings.market_dir
    if not (market / "LAYOUT").is_file():
        # MarketStore() would create and lay out an empty store here; a tool server must never create one
        raise SystemExit(f"strata.mcp_server: {settings.data_dir} is not a Strata data folder (no market store in it). "
                         "Give the folder the application uses with --data-dir, or set STRATA_DATA_DIR.")
    results = Path(a.results_dir).expanduser().resolve() if a.results_dir else settings.data_dir / "plan_results"
    pool = Pool(market, workers=a.workers, memory_mb=a.memory_mb, wait_seconds=a.wait_seconds)
    # `strata.plan` (the command line) builds its own arguments without --results-mb: it keeps the default limit
    limits = Limits(study_seconds=a.study_seconds, backtest_seconds=a.backtest_seconds, results_mb=getattr(a, "results_mb", Limits.results_mb))
    return Toolkit(store=MarketStore(market), results=results, runner=pool, limits=limits), pool


# Tools that only read; the two `run_` tools also store their result (in the results folder, by id) and nothing else.
_STORES_A_RESULT = ("run_study", "run_backtest")
_TEXT_TOOLS = {"plan_guide": "guide"}  # long prose is returned as plain text, not as a JSON string full of \n


def make_server(toolkit):
    """An MCP server (low-level API) that serves exactly `toolkit.TOOLS`."""
    import asyncio
    import json

    from mcp import types
    from mcp.server.lowlevel import Server

    from strata.plan import toolkit as T

    def tool(spec: dict) -> types.Tool:
        stores = spec["name"] in _STORES_A_RESULT
        return types.Tool(
            name=spec["name"], description=spec["description"], input_schema=spec["parameters"],
            annotations=types.ToolAnnotations(title=spec["name"].replace("_", " "), read_only_hint=not stores, destructive_hint=False,
                                              idempotent_hint=True, open_world_hint=False))

    tools = [tool(s) for s in T.TOOLS]

    async def on_list_tools(ctx, params) -> types.ListToolsResult:
        return types.ListToolsResult(tools=tools)

    async def on_call_tool(ctx, params) -> types.CallToolResult:
        name, args = params.name, dict(params.arguments or {})
        # a calculation takes seconds: off the event loop, so that the server keeps answering (pings, other calls)
        out = await asyncio.to_thread(toolkit.call, name, args)
        failed = isinstance(out, dict) and "error" in out
        if not failed and name in _TEXT_TOOLS and isinstance(out.get(_TEXT_TOOLS[name]), str):
            return types.CallToolResult(content=[types.TextContent(type="text", text=out[_TEXT_TOOLS[name]])])
        text = json.dumps(out, default=str, separators=(",", ":"), ensure_ascii=False)
        return types.CallToolResult(content=[types.TextContent(type="text", text=text)], structured_content=out if isinstance(out, dict) else None, is_error=failed)

    try:
        from importlib.metadata import version as _v
        version = _v("strata")
    except Exception:  # run from a checkout that was never installed
        version = "0"
    return Server("strata", version=str(version), title="Strata market research",
                  description="Historical market research on stored SPY, QQQ and IWM prices and option prices: typed research plans, calculated and verified.",
                  instructions=T.INSTRUCTIONS, on_list_tools=on_list_tools, on_call_tool=on_call_tool)


async def serve(toolkit) -> None:
    from mcp.server.stdio import stdio_server
    server = make_server(toolkit)
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


async def self_test(argv: list[str]) -> int:
    """Start a copy of this server as a child process and use it the way an assistant would, through the SDK's client."""
    import json

    from mcp import Client, StdioServerParameters
    args = ["-m", "strata.mcp_server"] + [x for x in argv if x != "--self-test"]
    env = {**os.environ, "FAKE_PROVIDER_API_KEY": "sk-self-test-must-never-appear"}
    seen = []
    async with Client(StdioServerParameters(command=sys.executable, args=args, env=env)) as client:
        listed = await client.list_tools()
        names = [t.name for t in listed.tools]
        print(f"connected: {client.server_info.name} {client.server_info.version}; {len(names)} tools: {', '.join(names)}")
        print(f"instructions: {len(client.instructions or '')} characters")

        async def call(name: str, arguments: dict) -> dict:
            r = await client.call_tool(name, arguments)
            text = "".join(getattr(c, "text", "") for c in r.content)
            seen.append(text)
            return {"is_error": bool(r.is_error), "text": text, "data": r.structured_content}

        d = await call("describe_data", {})
        inst = [i["symbol"] for i in (d["data"] or {}).get("instruments", [])]
        print(f"describe_data: instruments {', '.join(inst) or '(none)'}")
        g = await call("plan_guide", {"topic": "study"})
        print(f"plan_guide: {len(g['text'])} characters of text")
        sym = next((s for s in inst if s == "SPY"), inst[0] if inst else None)
        ok = bool(names) and not d["is_error"] and not g["is_error"]
        if sym:
            plan = {"kind": "study", "symbol": sym, "measure": {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": "open"}}}
            r = await call("run_study", {"plan": plan, "question": f"How often does {sym} close above its open?"})
            print("run_study:", "ERROR " + r["text"][:300] if r["is_error"] else f"{r['data'].get('status')}: {r['data'].get('headline')}")
            ok = ok and not r["is_error"] and r["data"].get("status") == "confirmed"
            bad = await call("run_study", {"plan": {"kind": "study", "symbol": sym, "measure": {"type": "average", "value": "close"}}})
            print("a wrong plan is refused:", bad["is_error"], "|", ((bad["data"] or {}).get("error") or {}).get("problems", [{}])[0].get("message", "")[:160])
            ok = ok and bad["is_error"]
        leaked = any("sk-self-test-must-never-appear" in s or "FAKE_PROVIDER_API_KEY" in s for s in seen)
        print("credential planted in the environment appears in a tool result:", leaked)
        print(json.dumps({"ok": ok and not leaked}))
        return 0 if ok and not leaked else 1


def main(argv: list[str] | None = None) -> int:
    seal_environment()
    a = _parse(list(sys.argv[1:] if argv is None else argv))
    try:
        import anyio
        import mcp  # noqa: F401
    except ImportError:
        print("The MCP server needs the `mcp` package, which is not installed here. Install it with: pip install 'strata[mcp]'", file=sys.stderr)
        return 3
    if a.self_test:
        return anyio.run(self_test, list(sys.argv[1:] if argv is None else argv))
    toolkit, pool = build_toolkit(a)
    try:
        anyio.run(serve, toolkit)
    except KeyboardInterrupt:
        pass
    finally:
        pool.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
