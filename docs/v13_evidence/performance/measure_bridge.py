#!/usr/bin/env python
"""The Claude Code bridge (strata.ai.claude_code) without a language model: the program it runs is the stand-in of
backend/tests/test_v12_claude_code.py (canned lines of the stream format), so what is timed is Strata's own part of a
conversation: accepting the question, starting the program, reading its stream, storing the turn, and stopping it.

    backend/.venv/bin/python measure_bridge.py            (cwd backend/; merges the key "bridge" into raw.json)

It runs in a throw-away data folder under perf/ (settings only; no market data is needed) and never starts the real
`claude` program: find_program() is checked to be the stand-in before anything is started.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import measure as M  # noqa: E402


def child() -> None:
    sys.path.insert(0, str(M.BACKEND))
    from strata.api import db
    db.init_db()
    from strata.ai import claude_code as CC
    from strata.api.settings import set_setting
    import tests.test_v12_claude_code as T
    data = Path(os.environ["STRATA_DATA_DIR"])
    folder = data / "standin"
    folder.mkdir()
    prog = T.make_standin(folder)
    set_setting("claude_code.path", str(prog))
    CC.forget_status()
    assert CC.find_program() == str(prog), "the bridge would not run the stand-in: nothing was started"
    out: dict = {"load1": M.load1()}
    t = time.perf_counter()
    st = CC.status()
    out["status_first_seconds"] = round(time.perf_counter() - t, 4)
    v = []
    for _ in range(M.N):
        t = time.perf_counter()
        CC.status()
        v.append(time.perf_counter() - t)
    out["status_again"] = M.summ(v)
    out["status"] = {k: st.get(k) for k in ("available", "signed_in", "version") if k in st}

    def turn(question: str, conversation: str | None = None) -> dict:
        t0 = time.perf_counter()
        r = CC.start(question, conversation)
        ack = time.perf_counter() - t0
        sid = r["conversation"]
        first = None
        while True:
            evs, done, _ = CC.events_since(sid, 0)
            if first is None and evs:
                first = time.perf_counter() - t0
            c = CC.conversation(sid)
            if not c["running"]:
                break
            if time.perf_counter() - t0 > 60:
                raise SystemExit("the stand-in turn did not finish in 60 seconds")
            time.sleep(0.002)
        return {"sid": sid, "ack": ack, "first_event": first, "done": time.perf_counter() - t0, "status": c["turns"][-1]["status"]}
    T.configure(folder, mode="plain", final="Nothing was calculated.")
    rows = [turn("How often does SPY close above its open?") for _ in range(M.N)]
    out["new_conversation_plain_answer"] = {"start_returns": M.summ([r["ack"] for r in rows]), "first_event": M.summ([r["first_event"] for r in rows]),
                                            "turn_stored": M.summ([r["done"] for r in rows]), "status": rows[-1]["status"]}
    rows2 = [turn("And on Mondays?", rows[-1]["sid"]) for _ in range(M.N)]
    out["second_turn_same_conversation"] = {"start_returns": M.summ([r["ack"] for r in rows2]), "turn_stored": M.summ([r["done"] for r in rows2]), "status": rows2[-1]["status"]}
    T.configure(folder, mode="answer")
    rows3 = [turn("Does the first five-minute candle predict the rest of the session?") for _ in range(M.N)]
    out["new_conversation_canned_tool_calls"] = {"start_returns": M.summ([r["ack"] for r in rows3]), "turn_stored": M.summ([r["done"] for r in rows3]), "status": rows3[-1]["status"]}
    # stopping a turn that is running: from the call to stop() until the conversation reads as not running
    stops, returns, kinds = [], [], []
    for mode in ["slow"] * M.N + ["spawn"] * M.N:
        T.configure(folder, mode=mode)
        sid = CC.start("q")["conversation"]
        end = time.perf_counter() + 20
        while time.perf_counter() < end:
            c = CC.conversation(sid)
            if c["turns"] and c["turns"][-1].get("text"):
                break
            time.sleep(0.005)
        t0 = time.perf_counter()
        CC.stop(sid)
        returns.append((mode, time.perf_counter() - t0))
        while CC.conversation(sid)["running"] and time.perf_counter() - t0 < 30:
            time.sleep(0.002)
        stops.append((mode, time.perf_counter() - t0))
        kinds.append(CC.conversation(sid)["turns"][-1]["status"])
    for mode in ("slow", "spawn"):
        out[f"stop_{mode}"] = {"stop_returns": M.summ([s for m, s in returns if m == mode]), "conversation_reads_stopped": M.summ([s for m, s in stops if m == mode]),
                               "statuses": sorted(set(k for (m, _), k in zip(stops, kinds) if m == mode))}
    print("RESULT " + json.dumps(out, default=str))


def main() -> int:
    if sys.argv[1:2] == ["child"]:
        child()
        return 0
    tmp = tempfile.mkdtemp(prefix="bridge-data-", dir=M.PERF)
    e = M.env(STRATA_INSTANCE_GUARD=0)
    e["STRATA_DATA_DIR"] = tmp
    e.pop("STRATA_OFFLINE", None)  # the bridge refuses to start a program while offline; the stand-in reaches nothing
    try:
        r = subprocess.run([M.PY, str(Path(__file__).resolve()), "child"], cwd=M.BACKEND, env=e, capture_output=True, text=True, timeout=600)
        line = next((ln for ln in reversed(r.stdout.splitlines()) if ln.startswith("RESULT ")), None)
        data = json.loads(line[7:]) if line else {"error": (r.stderr or r.stdout)[-2500:]}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    data["note"] = "stand-in program, no language model: Strata's own part of a turn. The real program's start, its MCP server and the model are not in these numbers."
    if os.environ.get("PERF_PRINT") == "1":
        print(json.dumps(data, indent=1))
    else:
        M.merge("bridge", data)
        print(json.dumps({k: v for k, v in data.items() if k != "traceback"}, indent=1)[:3000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
