#!/usr/bin/env python
"""Strata V13: performance measurements, re-runnable before and after an optimisation.

    backend/.venv/bin/python measure.py [section ...]        sections: startup imports library studies backtests profile
                                                              batches mcp bench frontend   (default: all, in that order)
    PERF_N=7       repetitions of a measurement (the heavy ones say their own n)
    PERF_PORT=8871 the port of the sandbox server
    PERF_OUT=raw.json   the file the numbers are merged into (one key per section; a section run again replaces its key)
    PERF_N_BACKTEST=7 PERF_N_BACKTEST_POOL=3 PERF_N_BATCH5=2 PERF_N_BATCH20=1 PERF_N_MCP_BACKTEST=2   repetitions of the heavy ones
    (the V13 baseline of 2026-12-11 was run with exactly these; run two sections at once only with distinct PERF_PORT and PERF_OUT,
    then `python3 report.py --merge`, which also folds raw_frontend.json / raw_bridge.json / bench_run.json into raw.json)

Everything runs against the sandbox data folder (a copy-on-write clone of the market store and a snapshot of the library),
offline. Nothing here calls a language model and nothing writes into the repository or the real data folder: results of
the runs go to perf/results_scratch and are removed afterwards.

Every timing is wall time in seconds unless it says otherwise. Each summary is {n, median, worst, best, values}; the
machine's 1-minute load average is recorded before and after each block, because other programs share this computer.
"""
from __future__ import annotations

import json
import os
import re
import resource
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

S = Path("<scratch>")
PERF = Path(__file__).resolve().parent
SANDBOX = Path(os.environ.get("PERF_SANDBOX", S / "sandbox" / "perf"))
REPO = Path(os.environ.get("PERF_REPO", "<repo>"))
BACKEND = REPO / "backend"
PY = str(BACKEND / ".venv" / "bin" / "python")
PORT = int(os.environ.get("PERF_PORT", "8871"))
N = int(os.environ.get("PERF_N", "7"))
RAW = Path(os.environ.get("PERF_OUT", PERF / "raw.json"))
SCRATCH = PERF / "results_scratch"
BASE = f"http://127.0.0.1:{PORT}"
_SECRET = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|AUTH)", re.I)


def env(**extra) -> dict:
    """The environment of everything started here: the sandbox, offline, and no credential-looking variable."""
    e = {k: v for k, v in os.environ.items() if not _SECRET.search(k)}
    e.update({"STRATA_DATA_DIR": str(SANDBOX), "STRATA_NO_DOTENV": "1", "STRATA_OFFLINE": "1", "STRATA_SECRET_STORE": "file"})
    e.update({k: str(v) for k, v in extra.items()})
    return e


def summ(values: list[float], digits: int = 4) -> dict:
    v = [float(x) for x in values if x is not None]
    if not v:
        return {"n": 0}
    return {"n": len(v), "median": round(statistics.median(v), digits), "worst": round(max(v), digits), "best": round(min(v), digits),
            "values": [round(x, digits) for x in v]}


def load1() -> float:
    return round(os.getloadavg()[0], 2)


def merge(section: str, data: dict) -> None:
    raw = json.loads(RAW.read_text()) if RAW.exists() else {}
    data["_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    raw[section] = data
    raw["meta"] = {"sandbox": str(SANDBOX), "repo": str(REPO), "python": sys.version.split()[0], "cpus": os.cpu_count(), "n_default": N,
                   "commit": subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO, capture_output=True, text=True).stdout.strip(),
                   "machine": subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True).stdout.strip(),
                   "memory_gb": round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024 ** 3, 1)}
    RAW.write_text(json.dumps(raw, indent=1, default=str))


def say(*a) -> None:
    print(time.strftime("%H:%M:%S"), *a, flush=True)


# ============================================================================================ the sandbox server
def get(path: str, timeout: float = 60.0) -> tuple[float, int, bytes]:
    t = time.perf_counter()
    try:
        with urllib.request.urlopen(BASE + path, timeout=timeout) as r:
            body = r.read()
            return time.perf_counter() - t, r.status, body
    except urllib.error.HTTPError as e:
        return time.perf_counter() - t, e.code, e.read()


class Server:
    """`strata serve` on the sandbox. `timings` holds seconds from process start to: the first good /api/health, the first
    page of the library (/api/lib/entries) and the page itself (/)."""

    def __init__(self, cold_bytecode: bool = False):
        self.cold = cold_bytecode
        self.timings: dict = {}

    def __enter__(self):
        if subprocess.run(["lsof", "-ti", f":{PORT}"], capture_output=True, text=True).stdout.strip():
            raise SystemExit(f"port {PORT} is in use: set PERF_PORT")
        extra = {"STRATA_FRONTEND_DIST": str(PERF / "dist")}
        self.pyc = None
        if self.cold:
            # no compiled bytecode anywhere: what the first start after an installation or an update pays
            self.pyc = tempfile.mkdtemp(prefix="perf-pyc-", dir=PERF)
            extra["PYTHONPYCACHEPREFIX"] = self.pyc
        self.log = open(PERF / "server.log", "ab")
        t0 = time.perf_counter()
        self.p = subprocess.Popen([PY, "-m", "strata.cli", "serve", "--port", str(PORT)], cwd=BACKEND, env=env(**extra), stdout=self.log, stderr=subprocess.STDOUT)
        ok = False
        while time.perf_counter() - t0 < 90:
            if self.p.poll() is not None:
                raise SystemExit(f"the server ended at start (exit {self.p.returncode}); see {PERF / 'server.log'}")
            try:
                with urllib.request.urlopen(BASE + "/api/health", timeout=2) as r:
                    b = json.loads(r.read())
                    if b.get("ok") and not b.get("standby") and b.get("pid") == self.p.pid:
                        ok = True
                        break
            except Exception:  # noqa: BLE001  not listening yet
                time.sleep(0.005)
        if not ok:
            self.__exit__()
            raise SystemExit("the server did not answer /api/health in 90 seconds")
        self.timings["health"] = time.perf_counter() - t0
        _, st, body = get("/api/lib/entries")
        self.timings["library_first_page"] = time.perf_counter() - t0
        self.timings["library_status"], self.timings["library_bytes"] = st, len(body)
        _, st, body = get("/")
        self.timings["index_html"] = time.perf_counter() - t0
        self.timings["index_status"] = st
        return self

    def __exit__(self, *a):
        if self.p.poll() is None:
            self.p.terminate()
            try:
                self.p.wait(15)
            except subprocess.TimeoutExpired:
                self.p.kill()
                self.p.wait(5)
        self.log.close()
        if self.pyc:
            shutil.rmtree(self.pyc, ignore_errors=True)


def sec_startup() -> dict:
    out: dict = {"load1_before": load1()}
    for label, cold, n in (("warm", False, N), ("cold_no_bytecode", True, max(3, min(N, 5)))):
        rows = []
        for i in range(n):
            with Server(cold_bytecode=cold) as s:
                rows.append(dict(s.timings))
            say("startup", label, i, {k: round(v, 3) for k, v in rows[-1].items() if isinstance(v, float)})
            time.sleep(0.3)
        out[label] = {k: summ([r[k] for r in rows]) for k in ("health", "library_first_page", "index_html")}
        out[label]["library_bytes"] = rows[-1]["library_bytes"]
    # the interpreter alone and the server's imports alone, for the split
    def run_py(code: str, n: int = N) -> dict:
        v = []
        for _ in range(n):
            t = time.perf_counter()
            subprocess.run([PY, "-c", code], cwd=BACKEND, env=env(), check=True, capture_output=True)
            v.append(time.perf_counter() - t)
        return summ(v)
    out["python_noop"] = run_py("pass")
    out["import_app_process"] = run_py("import strata.api.app")
    out["import_uvicorn_process"] = run_py("import uvicorn")
    out["import_toolkit_process"] = run_py("import strata.plan.toolkit")
    out["load1_after"] = load1()
    return out


# ============================================================================================ import times
def importtime(code: str) -> dict:
    r = subprocess.run([PY, "-X", "importtime", "-c", code], cwd=BACKEND, env=env(), capture_output=True, text=True)
    rows, pending = [], []
    for line in r.stderr.splitlines():
        m = re.match(r"import time:\s+(\d+) \|\s+(\d+) \| (\s*)(\S+)", line)
        if not m:
            continue
        depth = len(m.group(3)) // 2
        row = {"name": m.group(4), "self_ms": int(m.group(1)) / 1000, "cum_ms": int(m.group(2)) / 1000, "depth": depth, "parent": None}
        for c in [c for c in pending if c["depth"] == depth + 1]:  # a module's imports are printed before it
            c["parent"] = row["name"]
            pending.remove(c)
        pending.append(row)
        rows.append(row)
    by = {r["name"]: r for r in rows}

    def chain(r: dict) -> str:
        names, cur = [], r
        while cur.get("parent") and len(names) < 12:
            names.append(cur["parent"])
            cur = by.get(cur["parent"], {})
        return " <- ".join(names)
    pkg: dict[str, float] = {}
    for r_ in rows:
        top = r_["name"].split(".")[0]
        pkg[top] = pkg.get(top, 0) + r_["self_ms"]
    first_importer = {}
    for r_ in rows:  # who brought each package in first (the chain of the package's first module)
        top = r_["name"].split(".")[0]
        if top not in first_importer:
            c = chain(r_)
            first_importer[top] = next((x for x in c.split(" <- ") if x.split(".")[0] != top), "") + (" | " + c if c else "")
    total = sum(r_["self_ms"] for r_ in rows)
    slow = sorted(rows, key=lambda r_: -r_["cum_ms"])[:25]
    return {"exit": r.returncode, "error": r.stderr[-400:] if r.returncode else None, "modules": len(rows), "total_ms": round(total, 1),
            "slowest_25_cumulative": [{"name": r_["name"], "cum_ms": round(r_["cum_ms"], 1), "self_ms": round(r_["self_ms"], 1), "imported_by": chain(r_)[:300]} for r_ in slow],
            "slowest_25_self": [{"name": r_["name"], "self_ms": round(r_["self_ms"], 1), "imported_by": chain(r_)[:200]} for r_ in sorted(rows, key=lambda r_: -r_["self_ms"])[:25]],
            "by_package_self_ms": [{"package": k, "self_ms": round(v, 1), "share": round(v / total, 3), "first_imported_by": first_importer.get(k, "")[:300]}
                                   for k, v in sorted(pkg.items(), key=lambda kv: -kv[1])[:25]]}


NEEDED = r'''
import json, sys, time
t0 = time.perf_counter()
import strata.api.app as A
t_import = time.perf_counter() - t0
before = set(sys.modules)
from fastapi.testclient import TestClient
'''


def sec_imports() -> dict:
    out: dict = {"load1_before": load1()}
    out["server"] = importtime("import strata.cli, uvicorn, strata.api.app")
    out["mcp_server"] = importtime(
        "import strata.mcp_server as M, sys; M.seal_environment(); import anyio, mcp; from mcp import types; from mcp.server.lowlevel import Server; "
        "from mcp.server.stdio import stdio_server; from strata.config import get_settings; from strata.data.store import MarketStore; "
        "from strata.plan.toolkit import Limits, Toolkit; from strata.plan.worker import Pool")
    out["mcp_server_module_alone"] = importtime("import strata.mcp_server")
    out["worker_job_modules"] = importtime("from strata.plan import jobs")
    # which heavy packages are in memory once the application module is imported, and which the first requests add
    code = (
        "import json, sys, time\n"
        "heavy = ['numpy','polars','pandas','pyarrow','scipy','sklearn','duckdb','numba','statsmodels','matplotlib','httpx','anthropic','openai','mcp','yfinance','pydantic','fastapi','uvicorn','sqlalchemy','lightgbm','xgboost']\n"
        "t0 = time.perf_counter(); import strata.api.app as A; t1 = time.perf_counter() - t0\n"
        "after_import = [h for h in heavy if h in sys.modules]\n"
        "n_import = len(sys.modules)\n"
        "from strata.plan import library as L\n"
        "t = time.perf_counter(); A.health(); t_health = time.perf_counter() - t\n"
        "t = time.perf_counter(); L.entries(); t_entries = time.perf_counter() - t\n"
        "after_requests = [h for h in heavy if h in sys.modules and h not in after_import]\n"
        "print(json.dumps({'import_app_seconds': round(t1, 3), 'modules_after_import': n_import, 'modules_after_first_requests': len(sys.modules), 'heavy_loaded_by_import': after_import,\n"
        "                  'heavy_added_by_health_and_entries': after_requests, 'health_seconds': round(t_health, 4), 'entries_first_seconds': round(t_entries, 4),\n"
        "                  'strata_modules_loaded': sum(1 for m in sys.modules if m.startswith('strata'))}))\n")
    r = subprocess.run([PY, "-c", code], cwd=BACKEND, env=env(STRATA_INSTANCE_GUARD=0), capture_output=True, text=True)
    out["loaded_before_first_request"] = json.loads(r.stdout.strip().splitlines()[-1]) if r.returncode == 0 and r.stdout.strip() else {"error": r.stderr[-600:]}
    out["load1_after"] = load1()
    return out


# ============================================================================================ the library over HTTP
def timed_route(path: str, n: int = N) -> dict:
    first, st, body = get(path)
    rest = [get(path)[0] for _ in range(n)]
    return {"path": path, "status": st, "bytes": len(body), "first": round(first, 4), **summ(rest)}


def sec_library() -> dict:
    out: dict = {"load1_before": load1(), "routes": {}}
    files = sorted((p for p in (SANDBOX / "plan_results").glob("*.json") if not p.name.endswith(".head.json")), key=lambda p: p.stat().st_size)
    largest = files[-1].stem
    recs = {p.stem: json.loads(p.read_text()) for p in files}
    studies = [p.stem for p in files if (recs[p.stem].get("plan") or {}).get("kind") == "study" and recs[p.stem].get("status") == "confirmed"]
    backtests = [p.stem for p in files if (recs[p.stem].get("plan") or {}).get("kind") == "backtest" and recs[p.stem].get("status") == "confirmed"]
    study = studies[-1] if studies else None
    runs = sorted((d for d in (SANDBOX / "results").iterdir() if d.is_dir()), key=lambda d: sum(f.stat().st_size for f in d.rglob("*") if f.is_file()))
    old = runs[-1].name if runs else None
    out["largest_result"] = {"id": largest, "file_bytes": files[-1].stat().st_size, "kind": (recs[largest].get("plan") or {}).get("kind")}
    out["library_size"] = {"plan_results_files": len(files), "plan_results_bytes": sum(p.stat().st_size for p in files), "runs_folders": len(runs), "app_db_bytes": (SANDBOX / "app.db").stat().st_size}
    with Server() as s:
        R = out["routes"]
        R["list (first page, 200)"] = timed_route("/api/lib/entries")
        ent = json.loads(get("/api/lib/entries")[2])
        out["entries_total"], out["groups"] = ent.get("total"), len(ent.get("groups") or [])
        R["list (limit 50)"] = timed_route("/api/lib/entries?limit=50")
        R["search q=candle"] = timed_route("/api/lib/entries?q=candle")
        R["search q=put%20credit"] = timed_route("/api/lib/entries?q=put%20credit")
        R["search kind=backtest"] = timed_route("/api/lib/entries?kind=backtest")
        R["open largest result"] = timed_route(f"/api/lib/results/{largest}")
        R["largest result: card"] = timed_route(f"/api/lib/results/{largest}/card")
        R["largest result: trades page"] = timed_route(f"/api/lib/results/{largest}/trades")
        rows = json.loads(get(f"/api/lib/results/{largest}/trades")[2]).get("rows") or []
        ns = [r["n"] for r in rows]
        if ns:
            mid = ns[len(ns) // 2]
            R["one trade with prices (same trade again)"] = timed_route(f"/api/lib/results/{largest}/trades/{mid}")
            pick = [ns[int(i * (len(ns) - 1) / (N + 1))] for i in range(1, N + 1)]
            each = [get(f"/api/lib/results/{largest}/trades/{k}") for k in pick]
            R["one trade with prices (a different trade each time)"] = {"path": f"/api/lib/results/{largest}/trades/<n>", "status": each[0][1],
                                                                       "bytes": int(statistics.median(len(e[2]) for e in each)), **summ([e[0] for e in each])}
            day = rows[len(rows) // 2].get("date")
            if day:
                R["chart data: bars of one session"] = timed_route(f"/api/lib/bars?symbol=SPY&date={day}")
                days = [rows[int(i * (len(rows) - 1) / (N + 1))].get("date") for i in range(1, N + 1)]
                each = [get(f"/api/lib/bars?symbol=SPY&date={d}") for d in days]
                R["chart data: bars (a different session each time)"] = {"path": "/api/lib/bars?symbol=SPY&date=<d>", "status": each[0][1],
                                                                        "bytes": int(statistics.median(len(e[2]) for e in each)), **summ([e[0] for e in each])}
        if study:
            R["open largest study"] = timed_route(f"/api/lib/results/{study}")
            R["study: sessions page"] = timed_route(f"/api/lib/results/{study}/sessions")
            R["study: card (chart of an investigation)"] = timed_route(f"/api/lib/results/{study}/card")
        if len(backtests) >= 3:
            R["compare 3 backtests"] = timed_route("/api/lib/compare?ids=" + ",".join(backtests[-3:]))
            R["compare 3 backtests at other costs"] = timed_route("/api/lib/compare?ids=" + ",".join(backtests[-3:]) + "&commission=1&slippage_percent=2")
        gid = next((g["id"] for g in sorted(ent.get("groups") or [], key=lambda g: -g.get("count", 0))), None)
        if gid:
            R["investigation: group cards (largest group)"] = timed_route(f"/api/lib/groups/{gid}/cards")
        R["chart data: daily candles SPY"] = timed_route("/api/data/candles/SPY?tf=1d")
        R["chart data: 5-minute candles SPY, one month"] = timed_route("/api/data/candles/SPY?tf=5m&start=2024-03-01&end=2024-03-28")
        R["older runs list"] = timed_route("/api/backtests")
        if old:
            R["open largest older run"] = timed_route(f"/api/runs/{old}")
            R["largest older run: trades"] = timed_route(f"/api/backtests/{old}/trades")
        for p in ("/api/health", "/api/meta", "/api/overview", "/api/desktop", "/api/ask/status", "/api/ai/sessions", "/api/settings", "/"):
            R[p] = timed_route(p)
    out["load1_after"] = load1()
    for k, v in out["routes"].items():
        say("library", k, v.get("status"), v.get("bytes"), "first", v.get("first"), "median", v.get("median"), "worst", v.get("worst"))
    return out


# ============================================================================================ plans
def _down_day(pct: float) -> dict:
    return {"type": "compare", "left": {"type": "change", "from": {"type": "close", "day": -2}, "to": {"type": "close", "day": -1}, "unit": "percent"}, "op": "<=", "right": pct}


def _race(pct: float) -> dict:
    return {"type": "race", "from": "open", "to": "close", "a": {"type": "reaches", "level": {"type": "level", "base": "open", "percent": pct}, "side": "at_or_above"},
            "b": {"type": "reaches", "level": {"type": "level", "base": "open", "percent": -pct}, "side": "at_or_below"}}


GREEN = {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": "open"}}
# name -> (the study, a closely related one on the same data, the question)
STUDIES = {
    "simple_green_days": ({"kind": "study", "symbol": "SPY", "measure": GREEN},
                          {"kind": "study", "symbol": "SPY", "period": {"last": {"years": 5}}, "measure": GREEN}, "What share of SPY sessions close above the open?"),
    "conditional_after_2pct_down": ({"kind": "study", "symbol": "SPY", "where": [_down_day(-2.0)], "measure": {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": "prev_close"}}},
                                    {"kind": "study", "symbol": "SPY", "where": [_down_day(-1.5)], "measure": {"type": "frequency", "outcome": {"type": "compare", "left": "close", "op": ">", "right": "prev_close"}}},
                                    "After SPY falls 2% or more in a day, how often does it close up the next day?"),
    "intraday_time_of_high": ({"kind": "study", "symbol": "SPY", "measure": {"type": "time_distribution", "value": {"type": "time_of", "what": "high"}, "bucket_minutes": 30}},
                              {"kind": "study", "symbol": "SPY", "measure": {"type": "time_distribution", "value": {"type": "time_of", "what": "low"}, "bucket_minutes": 30}},
                              "At what time of day does SPY make its high?"),
    "intraday_target_before_stop": ({"kind": "study", "symbol": "SPY", "measure": _race(0.5)}, {"kind": "study", "symbol": "SPY", "measure": _race(0.4)},
                                    "From the open, does SPY reach +0.5% before -0.5%?"),
}


def bt_plan(entry: str = "09:35", strikes: int = 0, exits: dict | None = None, right: str = "call") -> dict:
    strike = {"type": "atm", "strikes": strikes} if strikes else {"type": "atm"}
    return {"kind": "backtest", "symbol": "SPY", "legs": [{"id": right, "side": "buy", "right": right, "strike": strike, "expiration": {"days": 0}}],
            "entry": {"at": [entry]}, "exits": exits or {"time": "15:30"}, "size": {"type": "contracts", "value": 1},
            "costs": {"commission_per_contract": 0.7, "slippage_percent": 0}}


EXITS = [{"time": "15:30"}, {"profit_target": {"percent": 50}, "time": "15:30"}, {"profit_target": {"percent": 50}, "stop_loss": {"percent": 25}, "time": "15:30"},
         {"profit_target": {"percent": 30}, "stop_loss": {"percent": 15}, "time": "15:30"}]
TIMES = ["09:35", "10:00", "10:30", "11:00", "13:00"]
BT_BASE = bt_plan()
BT_VARIANT = bt_plan(entry="10:00")


def batch_plans(n: int) -> tuple[list[dict], list[str]]:
    """Related configurations of one strategy: the entry time, the strike and the exits vary."""
    if n == 5:
        combos = [("09:35", 0, 0), ("10:00", 0, 0), ("09:35", 1, 0), ("09:35", 0, 1), ("09:35", 0, 2)]
    else:
        combos = [(t, k, x) for t in TIMES for k in (0, 1) for x in (0, 2)][:n]
        extra = [(t, 0, 1) for t in TIMES] + [(t, 1, 3) for t in TIMES] + [(t, -1, 0) for t in TIMES] + [(t, 2, 0) for t in TIMES] + [(t, -1, 2) for t in TIMES] + [(t, 2, 2) for t in TIMES]
        combos = (combos + extra)[:n]
    plans = [bt_plan(t, k, EXITS[x]) for t, k, x in combos]
    return plans, [f"{t} atm{k:+d} exits{x}" for t, k, x in combos]


# ============================================================================================ children (one fresh process each)
def _child_toolkit(mode: str, workers: int = 1):
    """(toolkit, pool or None, seconds to import, seconds to build). Imports happen here, so that they are timed."""
    t0 = time.perf_counter()
    from strata.config import get_settings
    from strata.data.store import MarketStore
    from strata.plan.toolkit import Toolkit
    from strata.plan.worker import Pool
    t_import = time.perf_counter() - t0
    t0 = time.perf_counter()
    market = get_settings().market_dir
    res = SCRATCH / f"{mode}-{os.getpid()}"
    pool = Pool(market, workers=workers, memory_mb=4096, wait_seconds=600) if mode == "pool" else None
    tk = Toolkit(store=MarketStore(market), results=res, runner=pool) if pool else Toolkit(store=MarketStore(market), results=res)
    return tk, pool, t_import, time.perf_counter() - t0, res


def _stages(tk) -> dict:
    """Wrap the steps of one run in the calling process with timers (nothing in the repository changes)."""
    from strata.plan import toolkit as T
    acc: dict[str, float] = {}

    def wrap(obj, name: str, label: str):
        fn = getattr(obj, name)

        def timed(*a, **k):
            t = time.perf_counter()
            try:
                return fn(*a, **k)
            finally:
                acc[label] = acc.get(label, 0.0) + time.perf_counter() - t
        setattr(obj, name, timed)
    wrap(tk, "parse", "check the plan (parse, validate, fill dates)")
    wrap(tk, "_room_for_a_result", "measure the results folder")
    wrap(tk.runner, "run", "calculate (job: both calculations, or engine and audit)")
    wrap(tk, "describe_plan", "describe the plan (reading, parts)")
    wrap(tk, "_mark", "fingerprint of the stored data")
    wrap(tk, "_store", "store the result (provenance, two JSON files)")
    wrap(tk, "_brief", "build the brief returned to the caller")
    wrap(T.ResultStore, "save", "  of which writing the JSON files")
    return acc


def _one(tk, acc: dict, tool: str, args: dict) -> dict:
    acc.clear()
    c0, t0 = time.process_time(), time.perf_counter()
    out = tk.call(tool, args)
    dt, cpu = time.perf_counter() - t0, time.process_time() - c0
    row: dict = {"seconds": round(dt, 4), "cpu_seconds_this_process": round(cpu, 4), "returned_bytes": len(json.dumps(out, default=str, separators=(",", ":"))),
                 "stages": {k: round(v, 4) for k, v in acc.items()}}
    if isinstance(out, dict) and "error" in out:
        row["error"] = json.dumps(out["error"], default=str)[:600]
        return row
    rid = out.get("result_id")
    row["status"], row["result_id"], row["headline"] = out.get("status"), rid, str(out.get("headline"))[:160]
    if rid:
        p = tk.results._path(rid)
        if p.is_file():
            rec = json.loads(p.read_text())
            row["stored_bytes"] = p.stat().st_size
            row["inside_the_job_seconds"] = rec.get("seconds")
            row["trades"] = len(rec.get("_trades") or []) or None
    return row


def child_run(kind: str, name: str, mode: str) -> None:
    """One fresh process: the call, a closely related call, the first call again. Prints one JSON line."""
    t_start = time.perf_counter()
    tk, pool, t_import, t_build, res = _child_toolkit(mode)
    acc = _stages(tk)
    if kind == "study":
        a, b, q = STUDIES[name]
        tool = "run_study"
    else:
        a, b, q = BT_BASE, BT_VARIANT, "Buy one at-the-money same-day SPY call at 09:35 and sell it at 15:30, every session."
        tool = "run_backtest"
    out = {"kind": kind, "name": name, "mode": mode, "import_seconds": round(t_import, 4), "build_toolkit_seconds": round(t_build, 4), "load1": load1()}
    out["first"] = _one(tk, acc, tool, {"plan": a, "question": q})
    out["related"] = _one(tk, acc, tool, {"plan": b, "question": q})
    out["identical"] = _one(tk, acc, tool, {"plan": a, "question": q})
    out["process_seconds"] = round(time.perf_counter() - t_start, 3)
    if pool:
        pool.close()
    ru, rc = resource.getrusage(resource.RUSAGE_SELF), resource.getrusage(resource.RUSAGE_CHILDREN)
    out["peak_rss_mb"] = round(ru.ru_maxrss / 1024 / 1024, 1)
    out["peak_rss_worker_mb"] = round(rc.ru_maxrss / 1024 / 1024, 1) if pool else None
    out["cpu_seconds_process"] = round(ru.ru_utime + ru.ru_stime, 2)
    out["cpu_seconds_workers"] = round(rc.ru_utime + rc.ru_stime, 2) if pool else None
    shutil.rmtree(res, ignore_errors=True)
    print("RESULT " + json.dumps(out, default=str))


def child_batch(n: int, workers: int) -> None:
    t_start = time.perf_counter()
    tk, pool, t_import, t_build, res = _child_toolkit("pool", workers)
    plans, labels = batch_plans(n)
    t0 = time.perf_counter()
    out = tk.call("run_backtests", {"plans": plans, "labels": labels, "question": f"{n} related configurations"})
    dt = time.perf_counter() - t0
    row: dict = {"n": n, "workers": workers, "seconds": round(dt, 3), "import_seconds": round(t_import, 3), "load1": load1(),
                 "returned_bytes": len(json.dumps(out, default=str, separators=(",", ":")))}
    if "error" in out:
        row["error"] = json.dumps(out["error"], default=str)[:600]
    else:
        items = out.get("results") or []
        row["statuses"] = {s: sum(1 for x in items if (x.get("status") or ("error" if x.get("error") else None)) == s) for s in ("confirmed", "withheld", "error")}
        row["errors"] = [json.dumps(x["error"], default=str)[:300] for x in items if x.get("error")][:3]
        ids = [x["result_id"] for x in items if x.get("result_id")]
        inside = [json.loads(tk.results._path(i).read_text()).get("seconds") or {} for i in ids]
        row["inside_the_jobs_seconds_sum"] = {k: round(sum(float(d.get(k) or 0) for d in inside), 2) for k in ("moments", "engine", "audit")}
        row["stored_bytes"] = sum(tk.results._path(i).stat().st_size for i in ids)
        row["has_comparison"] = "comparison" in out
        if len(ids) >= 2:
            t0 = time.perf_counter()
            c = tk.call("compare_results", {"result_ids": ids[:12]})
            row["compare_results_seconds"] = round(time.perf_counter() - t0, 3)
            row["compare_results_bytes"] = len(json.dumps(c, default=str, separators=(",", ":")))
            t0 = time.perf_counter()
            tk.call("run_backtests", {"plans": plans[:2], "labels": labels[:2]})
            row["two_of_them_again_seconds"] = round(time.perf_counter() - t0, 3)
    pool.close()
    ru, rc = resource.getrusage(resource.RUSAGE_SELF), resource.getrusage(resource.RUSAGE_CHILDREN)
    row.update({"peak_rss_mb": round(ru.ru_maxrss / 1024 / 1024, 1), "peak_rss_one_worker_mb": round(rc.ru_maxrss / 1024 / 1024, 1),
                "cpu_seconds_workers": round(rc.ru_utime + rc.ru_stime, 2), "cpu_seconds_process": round(ru.ru_utime + ru.ru_stime, 2),
                "process_seconds": round(time.perf_counter() - t_start, 3)})
    shutil.rmtree(res, ignore_errors=True)
    print("RESULT " + json.dumps(row, default=str))


def child_profile(kind: str, name: str) -> None:
    """cProfile of the first call in a fresh process (so reading the data is in it). Writes <name>.prof and two tables."""
    import cProfile
    import io
    import pstats
    tk, pool, t_import, t_build, res = _child_toolkit("inline")
    if kind == "study":
        plan, _, q = STUDIES[name]
        tool = "run_study"
    else:
        plan, q, tool = BT_BASE, "profile", "run_backtest"
    pr = cProfile.Profile()
    t0 = time.perf_counter()
    pr.enable()
    out = tk.call(tool, {"plan": plan, "question": q})
    pr.disable()
    dt = time.perf_counter() - t0
    pr.dump_stats(str(PERF / f"profile_{name}.prof"))
    tables = {}
    for key in ("cumulative", "tottime"):
        s = io.StringIO()
        pstats.Stats(pr, stream=s).sort_stats(key).print_stats(45 if key == "cumulative" else 30)
        text = s.getvalue().replace(str(BACKEND) + "/", "").replace(str(BACKEND / ".venv/lib/python3.12/site-packages") + "/", "site-packages/")
        (PERF / f"profile_{name}_{key}.txt").write_text(text)
        tables[key] = text
    st = pstats.Stats(pr)
    rows = []
    for (file, line, fn), (cc, nc, tt, ct, callers) in st.stats.items():
        rows.append({"file": file.replace(str(BACKEND) + "/", ""), "line": line, "function": fn, "calls": nc, "tottime": round(tt, 4), "cumtime": round(ct, 4)})
    own = [r for r in rows if r["file"].startswith("strata/")]
    top = sorted(own, key=lambda r: -r["cumtime"])[:60]
    top_tot = sorted(rows, key=lambda r: -r["tottime"])[:40]
    shutil.rmtree(res, ignore_errors=True)
    print("RESULT " + json.dumps({"name": name, "seconds_under_profile": round(dt, 3), "status": out.get("status"), "error": out.get("error"),
                                  "strata_functions_by_cumulative": top, "all_functions_by_own_time": top_tot}, default=str))


def run_child(*args: str, timeout: float = 1200, **extra_env) -> dict:
    r = subprocess.run([PY, str(Path(__file__).resolve()), *args], cwd=BACKEND, env=env(STRATA_INSTANCE_GUARD=0, **extra_env), capture_output=True, text=True, timeout=timeout)
    line = next((ln for ln in reversed(r.stdout.splitlines()) if ln.startswith("RESULT ")), None)
    if line is None:
        return {"error": (r.stderr or r.stdout)[-1500:], "exit": r.returncode}
    return json.loads(line[7:])


def _collect(rows: list[dict]) -> dict:
    ok = [r for r in rows if "error" not in r]
    out: dict = {"runs": len(rows), "failed": [r["error"][-400:] for r in rows if "error" in r][:2]}
    if not ok:
        return out
    for call in ("first", "related", "identical"):
        good = [r[call] for r in ok if "error" not in r[call]]
        out[call] = summ([c["seconds"] for c in good])
        if good:
            out[call]["status"] = good[0].get("status")
            out[call]["returned_bytes"], out[call]["stored_bytes"] = good[0].get("returned_bytes"), good[0].get("stored_bytes")
            out[call]["trades"] = good[0].get("trades")
            keys = sorted({k for c in good for k in (c.get("inside_the_job_seconds") or {})})
            out[call]["inside_the_job_median"] = {k: round(statistics.median(float((c.get("inside_the_job_seconds") or {}).get(k) or 0) for c in good), 4) for k in keys}
            keys = list(dict.fromkeys(k for c in good for k in c.get("stages", {})))
            out[call]["stages_median"] = {k: round(statistics.median(c["stages"].get(k, 0.0) for c in good), 4) for k in keys}
            out[call]["headline"] = good[0].get("headline")
        errs = [r[call]["error"] for r in ok if "error" in r[call]]
        if errs:
            out[call]["errors"] = errs[:1]
    out["import_seconds"] = summ([r["import_seconds"] for r in ok])
    out["process_seconds"] = summ([r["process_seconds"] for r in ok])
    out["peak_rss_mb"] = summ([r["peak_rss_mb"] for r in ok], 1)
    if ok[0].get("peak_rss_worker_mb") is not None:
        out["peak_rss_worker_mb"] = summ([r["peak_rss_worker_mb"] for r in ok], 1)
    out["load1"] = [r.get("load1") for r in ok]
    return out


def sec_studies() -> dict:
    out: dict = {"load1_before": load1()}
    for name in STUDIES:
        for mode in ("inline", "pool"):
            rows = [run_child("child-run", "study", name, mode) for _ in range(N)]
            out[f"{name} [{mode}]"] = _collect(rows)
            c = out[f"{name} [{mode}]"]
            say("study", name, mode, {k: (c.get(k) or {}).get("median") for k in ("first", "related", "identical")}, "worst first", (c.get("first") or {}).get("worst"), c.get("failed") or "")
    out["load1_after"] = load1()
    return out


def sec_backtests() -> dict:
    out: dict = {"load1_before": load1()}
    n = int(os.environ.get("PERF_N_BACKTEST", N))
    for mode in ("inline", "pool"):
        rows = []
        for i in range(n if mode == "inline" else int(os.environ.get("PERF_N_BACKTEST_POOL", max(3, n // 2)))):
            rows.append(run_child("child-run", "backtest", "single_0dte", mode))
            say("backtest", mode, i, {k: (rows[-1].get(k) or {}).get("seconds") for k in ("first", "related", "identical")}, rows[-1].get("error", "")[-300:])
        out[f"single_0dte [{mode}]"] = _collect(rows)
    out["load1_after"] = load1()
    return out


def sec_profile() -> dict:
    out: dict = {"load1_before": load1()}
    out["backtest_single_0dte"] = run_child("child-profile", "backtest", "single_0dte")
    for name in ("intraday_time_of_high", "intraday_target_before_stop", "simple_green_days"):
        out[name] = run_child("child-profile", "study", name)
    out["load1_after"] = load1()
    for k, v in out.items():
        if isinstance(v, dict):
            say("profile", k, v.get("seconds_under_profile"), v.get("status"), str(v.get("error", ""))[-300:])
    return out


def sec_batches() -> dict:
    out: dict = {"load1_before": load1(), "workers": 2, "note": "2 worker processes (the shared machine's rule); the application's own default on this 16 GB Mac is 3"}
    for n, reps in ((5, int(os.environ.get("PERF_N_BATCH5", 3))), (20, int(os.environ.get("PERF_N_BATCH20", 1)))):
        rows = []
        for i in range(reps):
            rows.append(run_child("child-batch", str(n), "2", timeout=3000))
            say("batch", n, i, rows[-1].get("seconds"), rows[-1].get("statuses"), rows[-1].get("error", "")[-300:] if "error" in rows[-1] else "")
        ok = [r for r in rows if "error" not in r]
        out[f"run_backtests_{n}"] = {"seconds": summ([r["seconds"] for r in ok], 2), "peak_rss_one_worker_mb": summ([r["peak_rss_one_worker_mb"] for r in ok], 1),
                                     "peak_rss_parent_mb": summ([r["peak_rss_mb"] for r in ok], 1), "runs": rows}
    out["load1_after"] = load1()
    return out


# ============================================================================================ MCP
def child_mcp() -> None:
    import anyio

    async def go() -> dict:
        from mcp import Client, StdioServerParameters
        res = SCRATCH / f"mcp-{os.getpid()}"
        args = ["-m", "strata.mcp_server", "--data-dir", str(SANDBOX), "--results-dir", str(res), "--workers", "2"]
        out: dict = {"load1": load1()}
        study, _, q = STUDIES["simple_green_days"]
        intraday = STUDIES["intraday_time_of_high"][0]
        # start-up: process start to an initialised session, then the first list_tools; a fresh server each time
        starts, lists = [], []
        for _ in range(N):
            t0 = time.perf_counter()
            async with Client(StdioServerParameters(command=PY, args=args, env=env(), cwd=str(BACKEND))) as client:
                starts.append(time.perf_counter() - t0)
                t = time.perf_counter()
                listed = await client.list_tools()
                lists.append(time.perf_counter() - t)
        out["start_to_initialised"] = summ(starts)
        out["first_list_tools"] = summ(lists)
        async with Client(StdioServerParameters(command=PY, args=args, env=env(), cwd=str(BACKEND))) as client:
            listed = await client.list_tools()
            tools = [t.model_dump(mode="json", exclude_none=True) for t in listed.tools]
            out["tools"] = len(tools)
            out["list_tools_bytes"] = len(json.dumps(tools, separators=(",", ":")))
            out["tool_description_bytes"] = {t["name"]: len(t.get("description") or "") + len(json.dumps(t.get("inputSchema") or t.get("input_schema") or {}, separators=(",", ":"))) for t in tools}
            out["instructions_bytes"] = len(client.instructions or "")

            async def call(name: str, arguments: dict, n: int = N) -> dict:
                times, size, first, err = [], 0, None, None
                for i in range(n + 1):
                    t = time.perf_counter()
                    r = await client.call_tool(name, arguments)
                    dt = time.perf_counter() - t
                    text = "".join(getattr(c, "text", "") for c in r.content)
                    size = len(text.encode())
                    if r.is_error:
                        err = text[:400]
                    if i == 0:
                        first = dt
                    else:
                        times.append(dt)
                return {"first": round(first, 4), **summ(times), "text_bytes": size, "structured_bytes": len(json.dumps(r.structured_content, default=str, separators=(",", ":"))) if r.structured_content else 0, "error": err}
            t = time.perf_counter()
            await client.list_tools()
            out["list_tools_again"] = summ([time.perf_counter() - t])
            lt = []
            for _ in range(N):
                t = time.perf_counter()
                await client.list_tools()
                lt.append(time.perf_counter() - t)
            out["list_tools_again"] = summ(lt)
            out["describe_data"] = await call("describe_data", {})
            out["plan_guide"] = await call("plan_guide", {})
            out["plan_guide_study"] = await call("plan_guide", {"topic": "study"})
            out["check_plan"] = await call("check_plan", {"plan": study})
            out["run_study_simple"] = await call("run_study", {"plan": study, "question": q})
            out["run_study_intraday"] = await call("run_study", {"plan": intraday, "question": "time of the high"})
            out["run_backtest"] = await call("run_backtest", {"plan": BT_BASE, "question": "single 0DTE"}, n=int(os.environ.get("PERF_N_MCP_BACKTEST", 2)))
            rid = None
            r = await client.call_tool("run_backtest", {"plan": BT_BASE})
            rid = (r.structured_content or {}).get("result_id")
            if rid:
                out["get_result"] = await call("get_result", {"result_id": rid})
                out["get_trades"] = await call("get_trades", {"result_id": rid})
                out["get_trade"] = await call("get_trade", {"result_id": rid, "trade": 1})
                out["chart_data"] = await call("chart_data", {"result_id": rid})
            out["list_research"] = await call("list_research", {})
        shutil.rmtree(res, ignore_errors=True)
        return out

    def in_process() -> dict:
        """The same calls on a toolkit built the way the server builds it (a worker pool), without the protocol."""
        tk, pool, t_import, t_build, res = _child_toolkit("pool", 2)
        study, _, q = STUDIES["simple_green_days"]
        intraday = STUDIES["intraday_time_of_high"][0]

        def call(name: str, arguments: dict, n: int = N) -> dict:
            times, first, o = [], None, None
            for i in range(n + 1):
                t = time.perf_counter()
                o = tk.call(name, arguments)
                text = json.dumps(o, default=str, separators=(",", ":"), ensure_ascii=False)
                dt = time.perf_counter() - t
                if i == 0:
                    first = dt
                else:
                    times.append(dt)
            return {"first": round(first, 4), **summ(times), "text_bytes": len(text.encode()), "error": json.dumps(o.get("error"))[:300] if "error" in o else None, "_out": o}
        out = {"import_seconds": round(t_import, 3)}
        out["describe_data"] = call("describe_data", {})
        out["plan_guide"] = call("plan_guide", {})
        out["plan_guide_study"] = call("plan_guide", {"topic": "study"})
        out["check_plan"] = call("check_plan", {"plan": study})
        out["run_study_simple"] = call("run_study", {"plan": study, "question": q})
        out["run_study_intraday"] = call("run_study", {"plan": intraday, "question": "time of the high"})
        out["run_backtest"] = call("run_backtest", {"plan": BT_BASE, "question": "single 0DTE"}, n=int(os.environ.get("PERF_N_MCP_BACKTEST", 2)))
        rid = out["run_backtest"]["_out"].get("result_id")
        if rid:
            out["get_result"] = call("get_result", {"result_id": rid})
            out["get_trades"] = call("get_trades", {"result_id": rid})
            out["get_trade"] = call("get_trade", {"result_id": rid, "trade": 1})
            out["chart_data"] = call("chart_data", {"result_id": rid})
        out["list_research"] = call("list_research", {})
        for v in out.values():
            if isinstance(v, dict):
                v.pop("_out", None)
        pool.close()
        shutil.rmtree(res, ignore_errors=True)
        return out
    which = sys.argv[2] if len(sys.argv) > 2 else "mcp"
    print("RESULT " + json.dumps(anyio.run(go) if which == "mcp" else in_process(), default=str))


def sec_mcp() -> dict:
    out: dict = {"load1_before": load1()}
    out["through_mcp"] = run_child("child-mcp", "mcp", timeout=1800)
    out["in_process_same_pool"] = run_child("child-mcp", "inproc", timeout=1800)
    a, b = out["through_mcp"], out["in_process_same_pool"]
    over = {}
    for k in ("describe_data", "plan_guide", "plan_guide_study", "check_plan", "run_study_simple", "run_study_intraday", "run_backtest", "get_result", "get_trades", "get_trade", "chart_data", "list_research"):
        if isinstance(a.get(k), dict) and isinstance(b.get(k), dict) and a[k].get("median") is not None and b[k].get("median") is not None:
            over[k] = {"mcp_median": a[k]["median"], "in_process_median": b[k]["median"], "overhead_seconds": round(a[k]["median"] - b[k]["median"], 4), "text_bytes": a[k].get("text_bytes")}
    out["overhead"] = over
    out["load1_after"] = load1()
    say("mcp", "start", (a.get("start_to_initialised") or {}).get("median"), "list_tools", (a.get("first_list_tools") or {}).get("median"), a.get("error", "")[-600:] if "error" in a else "", b.get("error", "")[-600:] if "error" in b else "")
    for k, v in over.items():
        say("mcp", k, v)
    return out


# ============================================================================================ the existing benchmarks
def sec_bench() -> dict:
    """`strata bench` (strata.bench.run_benchmarks) through run_bench.py, which leaves out the append to the repository's
    benchmarks/history.jsonl and reads benchmarks/baseline.json only."""
    target = PERF / "bench_run.json"
    l0 = load1()
    r = subprocess.run([PY, str(PERF / "run_bench.py"), str(target)], cwd=BACKEND, env=env(STRATA_INSTANCE_GUARD=0), capture_output=True, text=True, timeout=1200)
    if r.returncode != 0:
        return {"error": r.stderr[-1500:]}
    rec = json.loads(target.read_text())
    rec["load1_before"], rec["load1_after"] = l0, load1()
    return rec


# ============================================================================================ the frontend
def sec_frontend() -> dict:
    out: dict = {"load1_before": load1()}
    dist = PERF / "dist"
    if os.environ.get("PERF_BUILD") == "1" or not (dist / "index.html").exists():
        t = time.perf_counter()
        r = subprocess.run(["pnpm", "exec", "vite", "build", "--outDir", str(dist), "--emptyOutDir"], cwd=REPO / "frontend", capture_output=True, text=True)
        out["build_seconds"] = round(time.perf_counter() - t, 2)
        if r.returncode != 0:
            return {"error": (r.stdout + r.stderr)[-1500:]}
    import gzip
    chunks = []
    for f in sorted(dist.rglob("*")):
        if f.is_file():
            b = f.read_bytes()
            chunks.append({"file": str(f.relative_to(dist)), "bytes": len(b), "gzip_bytes": len(gzip.compress(b, 6)) if f.suffix in (".js", ".css", ".html", ".svg", ".json") else None})
    out["chunks"] = sorted(chunks, key=lambda c: -c["bytes"])
    out["totals"] = {"files": len(chunks), "bytes": sum(c["bytes"] for c in chunks), "js_bytes": sum(c["bytes"] for c in chunks if c["file"].endswith(".js")),
                     "js_gzip_bytes": sum(c["gzip_bytes"] or 0 for c in chunks if c["file"].endswith(".js")), "css_bytes": sum(c["bytes"] for c in chunks if c["file"].endswith(".css")),
                     "font_bytes": sum(c["bytes"] for c in chunks if c["file"].endswith((".woff", ".woff2", ".ttf")))}
    html = (dist / "index.html").read_text()
    out["index_html_references"] = re.findall(r'(?:src|href)="(/assets/[^"]+)"', html)
    files = sorted((p for p in (SANDBOX / "plan_results").glob("*.json") if not p.name.endswith(".head.json")), key=lambda p: p.stat().st_size)
    largest = files[-1].stem
    with Server():
        r = subprocess.run(["node", str(PERF / "browser.mjs"), BASE, largest, str(N), str(PERF / "browser.json")], cwd=REPO / "frontend", capture_output=True, text=True, timeout=900)
        out["browser_log"] = (r.stdout + r.stderr)[-1500:]
        if (PERF / "browser.json").exists() and r.returncode == 0:
            out["browser"] = json.loads((PERF / "browser.json").read_text())
        else:
            out["browser_error"] = (r.stdout + r.stderr)[-1500:]
    out["load1_after"] = load1()
    return out


SECTIONS = {"startup": sec_startup, "imports": sec_imports, "library": sec_library, "studies": sec_studies, "backtests": sec_backtests, "profile": sec_profile,
            "batches": sec_batches, "mcp": sec_mcp, "bench": sec_bench, "frontend": sec_frontend}


def main() -> int:
    a = sys.argv[1:]
    if a and a[0] == "child-run":
        child_run(a[1], a[2], a[3])
        return 0
    if a and a[0] == "child-batch":
        child_batch(int(a[1]), int(a[2]))
        return 0
    if a and a[0] == "child-profile":
        child_profile(a[1], a[2])
        return 0
    if a and a[0] == "child-mcp":
        child_mcp()
        return 0
    todo = a or list(SECTIONS)
    bad = [s for s in todo if s not in SECTIONS]
    if bad:
        print(f"unknown section(s) {bad}; the sections are {', '.join(SECTIONS)}", file=sys.stderr)
        return 2
    SCRATCH.mkdir(parents=True, exist_ok=True)
    for s in todo:
        say(f"== {s} (load {load1()})")
        t = time.perf_counter()
        try:
            data = SECTIONS[s]()
        except BaseException as e:  # noqa: BLE001  one section's failure is recorded; the others still run
            import traceback
            data = {"error": f"{type(e).__name__}: {e}", "traceback": traceback.format_exc()[-2000:]}
            say("FAILED", s, data["error"])
            if isinstance(e, KeyboardInterrupt):
                merge(s, data)
                raise
        data["_section_seconds"] = round(time.perf_counter() - t, 1)
        merge(s, data)
        say(f"== {s} done in {data['_section_seconds']}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
