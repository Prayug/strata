"""Strata as a local Model Context Protocol (MCP) server.

    python -m strata.mcp_server [--data-dir PATH] [--results-dir PATH] [--workers N] [--memory-mb 4096]
                                [--study-seconds 60] [--backtest-seconds 240] [--results-mb 2048] [--conversation ID]
                                [--owner-pid PID]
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
                   much, run_study, run_backtest and run_backtests are refused before calculating anything, and stored results stay readable.
                   The `lab` tool also appends to the lab registry <data>/lab (every evaluation, append-only) and keeps a cache of
                   the lab's arrays under <data>/cache/lab; its calculations run in this process, not in the workers. The
                   account_* tools only read stored results.
  credentials      every environment variable that looks like a key, token or secret is removed before any part of Strata is
                   loaded, the `.env` file is not read, and the lookup of stored keys is switched off: the process and its
                   workers hold no provider credential, so no tool result can contain one.
  network          none. The process is told to stay offline; nothing here downloads (no futures provider either), and no
                   language model is called.
  brokerage        none. There is no order or trading code behind any tool, and no brokerage account: the account_* tools
                   simulate rules over stored backtest trades.
  time and memory  each calculation runs in one of a fixed number of worker processes with a time limit and a memory limit;
                   one that exceeds either is stopped and the tool returns the reason. A request beyond the number of workers
                   waits, then is refused. By default 3 workers on a computer with 16 GB of memory or more, else 2.
  provenance       every stored result says it came through this server ("via": "mcp"), with a session id made once per
                   process, its order in the session, the results read before it, and --conversation when the website
                   started this server for one of its conversations.
  its owner        with --owner-pid (the website gives its own process when it starts an answer): once that process is
                   gone (one that has ended but was not yet collected by its parent counts as gone), the program that
                   started this server is ended if "claude" is in its command line (any letter case), so an answer nobody
                   reads any more does not go on being written. Any other program that started it (a shell the command was
                   typed into, a wrapper) is never signalled, nor is process 1: this server then only stops itself, its
                   calculation workers closed. Without the flag (a terminal, a desktop client) nothing is watched.

Connecting (Claude Code):   claude mcp add strata -- /path/to/backend/.venv/bin/python -m strata.mcp_server
docs/MCP.md has the other clients and a walk-through.
"""
from __future__ import annotations

import math
import os
import re
import sys

_SECRET = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|AUTH)", re.I)
_CONVERSATION = re.compile(r"^[0-9a-f]{12}$")
GB = 1024 ** 3


def memory_bytes() -> int | None:
    """The computer's physical memory, or None when the system does not say."""
    try:
        n = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (AttributeError, ValueError, OSError):
        return None
    return n if n > 0 else None


def default_workers(memory: int | None = None) -> int:
    """Calculations at once when --workers is not given: 3 on a computer with 16 GB of memory or more, else 2. A machine sold
    as 16 GB may report a little less, so 15.5 GB counts as 16."""
    m = memory_bytes() if memory is None else memory
    return 3 if m is not None and m >= 15.5 * GB else 2


def seal_environment() -> list[str]:
    """Remove every credential-looking variable and switch off every way this process could obtain one. Called before
    anything of Strata is imported: `strata.config` copies provider keys out of the environment the moment it loads."""
    gone = sorted(k for k in os.environ if _SECRET.search(k))
    for k in gone:
        os.environ.pop(k, None)
    os.environ["STRATA_NO_DOTENV"] = "1"
    os.environ["STRATA_SEALED"] = "1"
    os.environ["STRATA_OFFLINE"] = "1"
    from strata.core import offline
    offline.net()
    os.environ["STRATA_INSTANCE_GUARD"] = "0"  # a reader takes no lease on the data folder; the application may be running beside it
    return gone


def _parse(argv: list[str]):
    import argparse
    ap = argparse.ArgumentParser(prog="strata.mcp_server", description="Strata research tools as a local MCP server (stdio).")
    ap.add_argument("--data-dir", help="the Strata data folder (default: STRATA_DATA_DIR, else the repository's data/)")
    ap.add_argument("--results-dir", help="where results are kept (default: <data>/plan_results)")
    ap.add_argument("--workers", type=int, default=None, help="calculations that may run at once, 1 to 8 (default 3 with 16 GB of memory or more, else 2)")
    ap.add_argument("--memory-mb", type=int, default=4096, help="memory limit of one calculation worker (default 4096)")
    ap.add_argument("--study-seconds", type=float, default=60.0, help="time limit of one study (default 60)")
    ap.add_argument("--backtest-seconds", type=float, default=240.0, help="time limit of one backtest (default 240)")
    ap.add_argument("--results-mb", type=float, default=2048.0,
                    help="size limit of the results folder; at it, the three run tools are refused and nothing is deleted (default 2048)")
    ap.add_argument("--wait-seconds", type=float, default=30.0, help="how long a request waits for a free worker before it is refused (default 30)")
    ap.add_argument("--conversation", default=None, help="the website conversation this server was started for (12 lowercase hexadecimal characters); kept with every result")
    ap.add_argument("--owner-pid", type=int, default=None,
                    help="the process this server's answer is written for (the Strata website gives its own). When it is gone (a process that "
                         "has ended but was not yet collected counts as gone), the program that started this server is ended if \"claude\" is "
                         "in its command line (any letter case); any other program, a shell for one, is never signalled, nor is process 1, "
                         "and this server only stops itself, its calculation workers closed")
    ap.add_argument("--self-test", action="store_true", help="connect to a copy of this server with a real MCP client, call a few tools, print what happened, and exit")
    a = ap.parse_args(argv)
    if a.owner_pid is not None and a.owner_pid <= 1:
        ap.error("--owner-pid must be the id of a process (more than 1)")
    if a.workers is None:
        a.workers = default_workers()
    if not 1 <= a.workers <= 8:
        ap.error("--workers must be between 1 and 8")
    if a.memory_mb < 256:
        ap.error("--memory-mb must be at least 256")
    if not (math.isfinite(a.results_mb) and a.results_mb > 0):
        ap.error("--results-mb must be a number more than 0 (not inf or nan)")
    if a.conversation is not None and not _CONVERSATION.match(a.conversation):
        ap.error("--conversation must be 12 lowercase hexadecimal characters")
    return a


def _exists(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:  # it exists and is not ours to signal
        return True
    return True


def _ps(field: str, pid: int) -> str | None:
    """One field of `ps` for `pid`, or None when it cannot be told."""
    import subprocess
    try:
        r = subprocess.run(["ps", "-o", f"{field}=", "-p", str(pid)], capture_output=True, text=True, timeout=5,
                           stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def _zombie(pid: int) -> bool:
    """Has `pid` ended without being collected by its parent yet (a zombie, as a server's worker is under a reloader that
    does not collect it)? False when it cannot be told, so that a process is never taken for gone by mistake."""
    if os.path.isdir("/proc/self"):
        try:
            with open(f"/proc/{pid}/stat", "rb") as f:
                data = f.read()
        except OSError:
            return False
        # the state follows the program's name, which is in brackets and may itself hold spaces or brackets
        return data[data.rfind(b")") + 2:][:1] == b"Z"
    state = _ps("stat", pid)
    return bool(state) and state.startswith("Z")


def _command_line(pid: int) -> str | None:
    """The command line of `pid`, or None when it cannot be read."""
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            return f.read().replace(b"\0", b" ").decode("utf-8", "replace").strip()
    except OSError:
        return _ps("command", pid)


def watch_owner(owner: int, every: float = 1.0, grace: float = 5.0, stop_self=None, zombie_every: float = 2.0):
    """The website starts the Claude Code program for one answer and reads it as it is written. When the website's process
    is gone without having ended the program (it was killed, or it crashed), nobody reads the answer any more, yet the
    program would go on working, and using the owner's Claude plan, until it had finished. This thread looks once a second
    whether the owner is there, and about every two seconds whether it has ended without being collected by its parent (a
    zombie counts as gone; when that cannot be told, the owner counts as there). When the owner is gone it reads the command
    line of the program that started this server (its parent). Only when "claude" is in it (in any letter case) is that
    program ended: politely, and by force if that is ignored for `grace` seconds; the server itself then ends as it does
    whenever its client goes away. Any other parent (a shell the command was typed into, a wrapper) is never signalled, nor
    is process 1: `stop_self` is called instead, which ends this server alone."""
    import signal
    import threading
    import time

    def run() -> None:
        parent = os.getppid()
        looked = time.monotonic()
        while _exists(owner):
            if time.monotonic() - looked >= zombie_every:
                looked = time.monotonic()
                if _zombie(owner):
                    break
            time.sleep(every)
            if os.getppid() != parent:  # the program has ended by itself: nothing is left to end
                return
        if os.getppid() != parent:
            return
        if parent <= 1 or "claude" not in (_command_line(parent) or "").lower():
            if stop_self is not None:
                stop_self()
            return
        try:
            os.kill(parent, signal.SIGTERM)
        except OSError:
            return
        end = time.monotonic() + grace
        while time.monotonic() < end:
            if os.getppid() != parent:
                return
            time.sleep(0.1)
        try:
            os.kill(parent, signal.SIGKILL)
        except OSError:
            pass
    t = threading.Thread(target=run, name="strata-owner-watch", daemon=True)
    t.start()
    return t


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
    # who stores the results (CONTRACT B): this server, unless `strata.plan` (the command line) says it is the caller
    origin = {"via": getattr(a, "via", None) or "mcp", "conversation": getattr(a, "conversation", None)}
    return Toolkit(store=MarketStore(market), results=results, runner=pool, limits=limits, origin=origin), pool


# Tools that only read; the `run_` tools also store their results (in the results folder, by id) and nothing else.
_STORES_A_RESULT = ("run_study", "run_backtest", "run_backtests", "lab")  # lab: its actions start, run_family, validate and conclude write the lab registry
_TEXT_TOOLS = {"plan_guide": "guide", "lab": "guide"}  # long prose is returned as plain text, not as a JSON string full of \n (lab: its action "guide")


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
                  description="Historical market research on stored SPY, QQQ and IWM prices and option prices, and a short sample of index futures: typed "
                              "research plans, calculated and verified.",
                  instructions=T.INSTRUCTIONS, on_list_tools=on_list_tools, on_call_tool=on_call_tool)


async def serve(toolkit) -> None:
    from mcp.server.stdio import stdio_server
    server = make_server(toolkit)
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


async def self_test(argv: list[str]) -> int:
    """Start a copy of this server as a child process and use it the way an assistant would, through the SDK's client."""
    from mcp import Client, StdioServerParameters
    rest = [x for x in argv if x != "--self-test"]
    # The study this runs is a test and not research: unless a results folder is named, it goes to a folder of its own that is
    # removed afterwards, so it never shows up in the library beside the owner's results.
    own = None
    if not any(x == "--results-dir" or x.startswith("--results-dir=") for x in rest):
        import tempfile
        own = tempfile.mkdtemp(prefix="strata-self-test-")
        rest += ["--results-dir", own]
    try:
        return await _self_test(rest, Client, StdioServerParameters)
    finally:
        if own:
            import shutil
            shutil.rmtree(own, ignore_errors=True)


async def _self_test(rest: list[str], Client, StdioServerParameters) -> int:
    import json
    args = ["-m", "strata.mcp_server"] + rest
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


def _stop_self(held: dict) -> None:
    """End this server from the owner watcher's thread: its calculation workers first, then the process. The main thread may
    be waiting to read standard input, which a parent other than Claude Code can hold open for ever, so it cannot be asked
    to return."""
    pool = held.get("pool")
    if pool is not None:
        try:
            pool.close()
        except Exception:  # noqa: BLE001
            pass
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except Exception:  # noqa: BLE001
            pass
    os._exit(0)


def main(argv: list[str] | None = None) -> int:
    seal_environment()
    a = _parse(list(sys.argv[1:] if argv is None else argv))
    try:
        import anyio
        import mcp  # noqa: F401
    except ImportError:
        print("The MCP server needs the `mcp` package, which is not installed in this Python environment. In the Strata application: "
              "Strata menu, Check for Updates, Install the Research Tools. In a terminal, in the Strata folder: "
              "uv pip install -p backend/.venv/bin/python -e 'backend[mcp,ml]' (or backend/.venv/bin/pip install -e 'backend[mcp,ml]' "
              "where that environment has pip).", file=sys.stderr)
        return 3
    # V13 (macos-app-1): this tool server imported the code that is on disk now; it answers nothing for an engine that runs other
    # code (STRATA_ENGINE_CODE is the fingerprint the engine started with, passed by ai/claude_code.py; unset: started by hand)
    from strata.desktop import code_check
    chk = code_check()
    if not chk["same"]:
        print(chk["sentence"], file=sys.stderr)
        return 4
    if a.self_test:
        return anyio.run(self_test, list(sys.argv[1:] if argv is None else argv))
    held: dict = {"pool": None}
    if a.owner_pid is not None:
        watch_owner(a.owner_pid, stop_self=lambda: _stop_self(held))
    toolkit, pool = build_toolkit(a)
    from strata.config import get_settings
    from strata.core import instance
    instance.opened(get_settings().data_dir)  # nor is the folder made again when it goes away during a conversation
    held["pool"] = pool
    try:
        anyio.run(serve, toolkit)
    except KeyboardInterrupt:
        pass
    finally:
        pool.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
