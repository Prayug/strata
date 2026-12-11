"""Differential harness (PERF-engine, V13 wave 2): the same plans through the REFERENCE tree (a frozen copy of the code taken before
any optimisation, $S/perf/ref/strata) and through the WORKING tree, each in its own process, on the copy-on-write sandbox
$S/sandbox/perf (never the real data folder). Every trade (all fields), every figure, the equity curve, the entries/skips and the
audit's verdict are compared exactly (JSON equality after removing only wall-clock fields).

  diff.py run ref|work [plan names...]      runs the plans in this process for that tree, writes out/<tree>/<name>.json
  diff.py all ref|work [-j 2] [names...]    runs the plans in subprocesses (2 at a time), then nothing else
  diff.py compare [names...]                compares out/ref against out/work, prints every difference (first 20 per plan)
  diff.py list                              plan names

Environment: PLAIN=1 passes STRATA_ENGINE_PLAIN_LOOP=1 to the working tree (the plain per-minute loop)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

S = "<scratch>"
DATA = f"{S}/sandbox/perf2"
REPO = "<repo>/backend"
# "work" is the reference tree with ONLY the files PERF-engine owns overlaid from the repository: other engineers edit other files
# tonight (figures, toolkit), and a difference must come from this change alone. `full` is the whole working tree, for a last check.
TREES = {"ref": f"{S}/perf2/ref", "work": f"{S}/perf2/tree", "full": REPO}
OWNED = ["strata/engine/", "strata/plan/backtest.py", "strata/plan/audit.py", "strata/plan/prices.py", "strata/plan/worker.py", "strata/bench.py", "strata/bench_real.py"]


def sync() -> None:
    """Rebuild the overlay tree: reference code + the owned files as they are in the repository now."""
    subprocess.run(["rsync", "-a", "--delete", "--exclude=__pycache__", f"{S}/perf/ref/strata/", f"{S}/perf/mine/strata/"], check=True)
    for o in OWNED:
        src = f"{REPO}/{o}"
        if os.path.isdir(src):
            subprocess.run(["rsync", "-a", "--delete", "--exclude=__pycache__", src, f"{S}/perf/mine/{o}"], check=True)
        elif os.path.exists(src):
            subprocess.run(["cp", src, f"{S}/perf/mine/{o}"], check=True)
OUT = f"{S}/perf2/out"
PY = "<repo>/backend/.venv/bin/python"

C = {"id": "call", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 0}}
P = {"id": "put", "side": "buy", "right": "put", "strike": {"type": "atm"}, "expiration": {"days": 0}}


def plans() -> dict:
    out = {f"r{k}": v for k, v in json.load(open(f"{S}/findings/recompute-backtests/plans.json")).items()}
    bt = lambda **kw: {"kind": "backtest", "symbol": "SPY", **kw}  # noqa: E731
    out.update({
        # the profile's workloads (PROFILE.md: single 0DTE ATM call 09:35 -> 15:30, and the related entry 10:00)
        "prof_0935": bt(legs=[C], entry={"at": ["09:35"]}, exits={"time": "15:30"}),
        "prof_1000": bt(legs=[C], entry={"at": ["10:00"]}, exits={"time": "15:30"}),
        # price exits on the underlying, a stop in dollars and a target as a multiple on a credit spread
        "x_underlying": bt(legs=[C], entry={"at": ["10:00"]}, exits={"underlying_up": 0.3, "underlying_down": 0.3, "time": "15:00"}),
        "x_credit_dollars": bt(symbol="QQQ", legs=[{"id": "sp", "side": "sell", "right": "put", "strike": {"type": "delta", "delta": 0.2}, "expiration": {"days": 0}},
                                                   {"id": "lp", "side": "buy", "right": "put", "strike": {"type": "from_leg", "leg": "sp", "points": -5}, "expiration": {"days": 0}}],
                               entry={"at": ["10:30"]}, exits={"profit_target": {"multiple": 0.5}, "stop_loss": {"dollars": 150}, "time": "15:45"}),
        # two groups (alternatives) with one position at a time and a target
        "x_alternatives": bt(positions=[{"label": "calls after a gap down", "when": [{"type": "compare", "left": "gap_percent", "op": "<=", "right": -0.2}],
                                         "legs": [{"id": "call", "side": "buy", "right": "call", "strike": {"type": "atm", "points": -2}, "expiration": {"days": 0}}]},
                                        {"label": "puts after a gap up", "when": [{"type": "compare", "left": "gap_percent", "op": ">=", "right": 0.2}],
                                         "legs": [{"id": "put", "side": "buy", "right": "put", "strike": {"type": "atm", "points": 2}, "expiration": {"days": 0}}]}],
                             entry={"at": ["09:45"], "max_open": 1}, exits={"profit_target": {"percent": 30}, "time": "11:00"}),
        # account limits: risk sizing, no compounding, a daily loss limit, three entry times, a VWAP condition
        "x_account": bt(legs=[{"id": "short_put", "side": "sell", "right": "put", "strike": {"type": "delta", "delta": 0.2}, "expiration": {"days": 0}},
                              {"id": "long_put", "side": "buy", "right": "put", "strike": {"type": "from_leg", "leg": "short_put", "points": -5}, "expiration": {"days": 0}}],
                        entry={"at": ["10:30", "12:00", "13:30"], "max_open": 3, "where": [{"type": "compare", "left": {"type": "price", "at": "entry"}, "op": ">", "right": {"type": "vwap", "at": "entry"}}]},
                        exits={"hold_to_expiration": True}, size={"type": "risk_percent", "value": 3}, account={"capital": 30000, "reinvest": False, "daily_loss_limit": 1500}),
        # the same-minute case of fix A: an exit and the next entry at 15:00, one position at a time, two groups (Mon-Thu, Fri)
        "x_same_minute": bt(legs=[{"id": "c", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"sessions": 1}}],
                            entry={"at": ["15:00"], "max_open": 1}, exits={"time": "15:00", "sessions_later": 1}),
        # held several sessions, sold puts, target, hold to expiration, overlapping positions
        "x_weekly": bt(legs=[{"id": "put", "side": "sell", "right": "put", "strike": {"type": "delta", "delta": 0.25}, "expiration": {"days": 7, "pick": "nearest"}}],
                       entry={"at": ["15:00"], "where": [{"type": "weekday", "days": ["tue"]}], "max_open": 2}, exits={"profit_target": {"percent": 50}, "hold_to_expiration": True},
                       size={"type": "contracts", "value": 3}),
        # several entries a day with a fixed holding time, premium sizing, two positions at once, IWM
        "x_after_minutes": bt(symbol="IWM", legs=[P], entry={"at": ["10:00", "10:10", "13:00"], "max_open": 2},
                              exits={"stop_loss": {"percent": 40}, "after_minutes": 30}, size={"type": "premium_dollars", "value": 1000}),
        # a straddle closed at the bell
        "x_straddle_close": bt(legs=[C, {"id": "put", "side": "buy", "right": "put", "strike": {"type": "from_leg", "leg": "call", "points": 0}, "expiration": {"days": 0}}],
                               entry={"at": ["14:00"]}, exits={"time": "close"}),
    })
    P2 = {"id": "put", "side": "buy", "right": "put", "strike": {"type": "atm"}, "expiration": {"days": 0}}
    out.update({
        # perf2, stage A: what the quiet-minute path changes, and plans that must not take it
        "y_pt_sl": bt(legs=[C], entry={"at": ["09:45"]}, exits={"profit_target": {"percent": 40}, "stop_loss": {"percent": 30}, "time": "15:30"}),
        "y_sl_only": bt(legs=[C], entry={"at": ["10:15"]}, exits={"stop_loss": {"percent": 30}, "time": "15:00"}),
        "y_multi_time": bt(legs=[P2], entry={"at": ["09:40", "11:00", "13:00", "14:30"], "max_open": 4}, exits={"time": "15:45"}),
        "y_hold_multi": bt(legs=[{"id": "call", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 7, "pick": "nearest"}}],
                           entry={"at": ["10:00"], "where": [{"type": "weekday", "days": ["mon", "wed"]}], "max_open": 3}, exits={"hold_to_expiration": True}),
        "y_spread_time": bt(legs=[{"id": "sp", "side": "sell", "right": "put", "strike": {"type": "delta", "delta": 0.3}, "expiration": {"days": 0}},
                                  {"id": "lp", "side": "buy", "right": "put", "strike": {"type": "from_leg", "leg": "sp", "points": -5}, "expiration": {"days": 0}}],
                            entry={"at": ["10:15"]}, exits={"time": "15:00"}),
        "y_spread_exp": bt(symbol="QQQ", legs=[{"id": "long", "side": "buy", "right": "call", "strike": {"type": "atm"}, "expiration": {"days": 0}},
                                               {"id": "short", "side": "sell", "right": "call", "strike": {"type": "from_leg", "leg": "long", "points": 5}, "expiration": {"days": 0}}],
                           entry={"at": ["13:00"]}, exits={"hold_to_expiration": True}),
        "y_premium_pct": bt(legs=[C], entry={"at": ["10:00", "13:00"], "max_open": 2}, exits={"time": "15:00"}, size={"type": "premium_percent", "value": 5},
                            account={"capital": 20000, "reinvest": True}),
        "y_after_only": bt(symbol="IWM", legs=[P2], entry={"at": ["10:00", "12:00"], "max_open": 2}, exits={"after_minutes": 45}, size={"type": "contracts", "value": 2}),
        "y_weekly_time": bt(legs=[{"id": "put", "side": "sell", "right": "put", "strike": {"type": "delta", "delta": 0.2}, "expiration": {"days": 7, "pick": "nearest"}}],
                            entry={"at": ["11:00"], "where": [{"type": "weekday", "days": ["thu"]}], "max_open": 2}, exits={"time": "15:30", "sessions_later": 3}),
        "y_late_exit": bt(symbol="QQQ", legs=[C], entry={"at": ["12:30"]}, exits={"time": "15:59"}),
    })
    return out


def _clean(o):
    """Drop wall-clock fields only (how long a run took, when it was made); every calculated value stays."""
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items() if k not in ("runtime", "runtime_s", "seconds", "elapsed", "created", "created_at", "timing", "timings", "duration_s")}
    if isinstance(o, list):
        return [_clean(v) for v in o]
    return o


def run(tree: str, names: list[str]) -> None:
    os.environ.update(STRATA_DATA_DIR=DATA, STRATA_NO_DOTENV="1", STRATA_OFFLINE="1", STRATA_SECRET_STORE="file", POLARS_MAX_THREADS="2")
    assert os.path.realpath(DATA) != os.path.realpath("<repo>/data")
    sys.path.insert(0, TREES.get(tree, f"{S}/perf2/{tree}"))
    from pathlib import Path

    import strata
    assert os.path.realpath(strata.__file__).startswith(os.path.realpath(TREES.get(tree, f"{S}/perf2/{tree}"))), strata.__file__
    from strata.data.store import MarketStore
    from strata.plan import backtest as B, schema as SC
    allp = plans()
    st = MarketStore(Path(DATA) / "market")
    od = tree + "_plain" if os.environ.get("STRATA_ENGINE_PLAIN_LOOP") == "1" else tree
    os.makedirs(f"{OUT}/{od}", exist_ok=True)
    for n in names:
        t0 = time.perf_counter()
        try:
            rec = B.run(SC.Backtest.model_validate(allp[n]), st)
            err = None
        except Exception as e:  # noqa: BLE001 - a refusal must be identical too
            rec, err = None, f"{type(e).__name__}: {e}"
        dt = time.perf_counter() - t0
        doc = _clean(json.loads(json.dumps({"record": rec, "error": err}, default=str, sort_keys=True)))
        with open(f"{OUT}/{od}/{n}.json", "w") as f:
            json.dump(doc, f, sort_keys=True)
        tr = (rec or {}).get("_trades") or []
        print(f"{tree} {n}: {dt:.2f}s status={(rec or {}).get('status')} trades={len(tr)} err={err}", flush=True)
        with open(f"{OUT}/{od}_times.jsonl", "a") as f:
            f.write(json.dumps({"plan": n, "seconds": dt, "plain": os.environ.get("STRATA_ENGINE_PLAIN_LOOP"), "t": time.time()}) + "\n")


def all_(tree: str, names: list[str], j: int = 2) -> None:
    names = names or list(plans())
    groups = [names[i::j] for i in range(j)]
    env = dict(os.environ)
    if os.environ.get("PLAIN") == "1" and not tree.startswith("ref"):
        env["STRATA_ENGINE_PLAIN_LOOP"] = "1"
    procs = [subprocess.Popen([PY, __file__, "run", tree, *g], env=env, cwd=S) for g in groups if g]
    for p in procs:
        p.wait()


def _diff(a, b, path="", out=None):
    out = [] if out is None else out
    if type(a) is not type(b):
        out.append(f"{path}: type {type(a).__name__} != {type(b).__name__}: {str(a)[:120]} | {str(b)[:120]}")
    elif isinstance(a, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                out.append(f"{path}.{k}: only in {'work' if k not in a else 'ref'}")
            else:
                _diff(a[k], b[k], f"{path}.{k}", out)
    elif isinstance(a, list):
        if len(a) != len(b):
            out.append(f"{path}: length {len(a)} != {len(b)}")
        for i, (x, y) in enumerate(zip(a, b)):
            _diff(x, y, f"{path}[{i}]", out)
    elif a != b and not (isinstance(a, float) and a != a and b != b):
        out.append(f"{path}: {str(a)[:120]} != {str(b)[:120]}")
    return out


def compare(names: list[str], other: str = "work") -> int:
    names = names or list(plans())
    bad = 0
    base = os.environ.get("BASE", "ref")
    print(f"comparing out/{base} (reference) with out/{other}")
    for n in names:
        try:
            a, b = json.load(open(f"{OUT}/{base}/{n}.json")), json.load(open(f"{OUT}/{other}/{n}.json"))
        except FileNotFoundError as e:
            print(f"{n}: MISSING {e.filename}")
            bad += 1
            continue
        d = _diff(a, b)
        r = a.get("record") or {}
        print(f"{n}: {'IDENTICAL' if not d else f'{len(d)} DIFFERENCES'} (status {r.get('status')}, trades {len(r.get('_trades') or [])}, error {a.get('error')})")
        for x in d[:20]:
            print("   ", x)
        bad += bool(d)
    print(f"{len(names) - bad}/{len(names)} identical")
    return bad


if __name__ == "__main__":
    cmd, *rest = sys.argv[1:]
    if cmd == "run":
        run(rest[0], rest[1:])
    elif cmd == "all":
        j = 2
        if "-j" in rest:
            i = rest.index("-j")
            j = int(rest[i + 1])
            rest = rest[:i] + rest[i + 2:]
        all_(rest[0], rest[1:], j)
    elif cmd == "compare":
        other = "work"
        if rest and (rest[0] in ("work", "full", "plain") or os.path.isdir(f"{OUT}/{rest[0]}")):
            other, rest = rest[0], rest[1:]
        sys.exit(1 if compare(rest, other) else 0)
    elif cmd == "sync":
        sync()
    elif cmd == "list":
        print(" ".join(plans()))
