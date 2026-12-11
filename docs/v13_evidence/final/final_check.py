"""The final tree as a server on a copy of the owner's data: start-up and first listing, then the last pass's corrections by request."""
import json, os, subprocess, sys, time, urllib.request, urllib.error, urllib.parse
S = "<scratch>"
R = "<repo>/backend"
DATA, PORT = f"{S}/sandbox/final-check", 8850
PY = f"{R}/.venv/bin/python"
base = f"http://127.0.0.1:{PORT}"
env = {k: v for k, v in os.environ.items() if not k.startswith("STRATA_")}
env.update(STRATA_DATA_DIR=DATA, STRATA_NO_DOTENV="1", STRATA_OFFLINE="1", STRATA_SECRET_STORE="file", STRATA_COLLECTOR="0")

def req(path, body=None, timeout=180):
    d = None if body is None else json.dumps(body).encode()
    r = urllib.request.Request(base + path, data=d, method="POST" if body is not None else "GET", headers={"Content-Type": "application/json"})
    t = time.perf_counter()
    try:
        with urllib.request.urlopen(r, timeout=timeout) as x:
            raw = x.read(); code = x.status
    except urllib.error.HTTPError as e:
        raw = e.read(); code = e.code
    try:
        j = json.loads(raw)
    except ValueError:
        j = raw[:200].decode("utf-8", "replace")
    return code, j, time.perf_counter() - t

def start():
    log = open(f"{S}/final_check_server.log", "ab")
    t0 = time.perf_counter()
    p = subprocess.Popen([PY, "-m", "strata.cli", "serve", "--host", "127.0.0.1", "--port", str(PORT)], env=env, stdout=log, stderr=log, cwd=R)
    while True:
        try:
            with urllib.request.urlopen(base + "/api/health", timeout=2) as x:
                if x.status == 200:
                    break
        except Exception:
            pass
        if p.poll() is not None:
            raise SystemExit("server died: see final_check_server.log")
        time.sleep(0.005)
    return p, time.perf_counter() - t0

def stop(p):
    p.terminate()
    try:
        p.wait(20)
    except subprocess.TimeoutExpired:
        p.kill()

out = {}
# the first listing after a start: asked at once, and asked one second later (three starts each)
for label, delay in (("at_once", 0.0), ("one_second_later", 1.0)):
    rows = []
    for _ in range(3):
        p, th = start()
        time.sleep(delay)
        c, j, t = req("/api/lib/entries?limit=12&offset=0")
        rows.append((round(th, 3), round(t, 3)))
        stop(p)
    out[f"start_to_health_then_listing_{label}"] = rows
p, th = start()
try:
    time.sleep(1.5)
    c, h, _ = req("/api/health"); out["health"] = {k: h.get(k) for k in ("engine_version", "standby")}
    c, d, _ = req("/api/desktop"); out["desktop_code"] = (d.get("code") if isinstance(d, dict) else d)
    c, L, t = req("/api/lib/entries?limit=1000&offset=0")
    items = L.get("items") or L.get("entries") or []
    out["library"] = {"code": c, "seconds": round(t, 3), "total": L.get("total"), "listed": len(items)}
    lv, kinds, runs_marked = {}, {}, 0
    for e in items:
        kinds[e.get("kind")] = kinds.get(e.get("kind"), 0) + 1
        s = e.get("stale")
        k = (s or {}).get("level") if s else "current"
        lv[k] = lv.get(k, 0) + 1
        if s and e.get("kind") == "run":
            runs_marked += 1
    out["library"]["levels"], out["library"]["kinds"], out["library"]["runs_marked"] = lv, kinds, runs_marked
    # every stored study and backtest opens
    bad, n = [], 0
    for e in items:
        if e.get("kind") in ("study", "backtest"):
            rid = (e.get("href") or "").rstrip("/").split("/")[-1]
            c, r, t = req(f"/api/lib/results/{rid}")
            n += 1
            if c != 200:
                bad.append((rid, c))
    out["stored_results_opened"] = {"n": n, "failed": bad}
    # the research record: read-only, with the owner's step; an options finding in dollars; a rerun refused in words
    c, sm, t = req("/api/lab/summary")
    out["lab_summary"] = {"code": c, "seconds": round(t, 2), "read_only": sm.get("read_only"), "help": (sm.get("read_only_help") or "")[:160],
                          "counts": {k: sm.get(k) for k in ("families", "configurations", "candidates", "validated", "holdouts_spent") if k in sm}}
    c, fs, t = req("/api/lab/findings")
    rows = fs.get("findings") or fs.get("items") or (fs if isinstance(fs, list) else [])
    out["lab_findings"] = {"code": c, "n": len(rows), "units": {}}
    for r in rows:
        u = r.get("unit"); out["lab_findings"]["units"][u] = out["lab_findings"]["units"].get(u, 0) + 1
    row = next((r for r in rows if r.get("id") == "cand-E2-spy-ironfly-6"), None)
    out["ironfly_row"] = {k: row.get(k) for k in ("unit", "dev_mean", "val_mean", "dev_trades", "val_trades", "validation")} if row else None
    c, f, t = req("/api/lab/findings/cand-E2-spy-ironfly-6")
    out["ironfly_finding"] = {"code": c, "seconds": round(t, 2), "rerun": f.get("rerun") if isinstance(f, dict) else None}
    before = len(os.listdir(f"{DATA}/lab")) if os.path.isdir(f"{DATA}/lab") else None
    c, rr, t = req("/api/lab/rerun/" + urllib.parse.quote("A2-timeofday/e0001711", safe=""), body={})
    out["lab_rerun"] = {"code": c, "answer": (json.dumps(rr)[:240] if not isinstance(rr, str) else rr)}
    # offline: the data-access report says it was not checked
    c, a, t = req("/api/data/access/alpaca")
    out["access"] = {"code": c, "status": a.get("status"), "offline": a.get("offline"), "first": (a.get("summary") or [""])[0][:120]}
    # the same question again from a page: a current stored study is returned, not calculated again
    cur = next((e for e in items if e.get("kind") == "study" and not e.get("stale")), None)
    if cur:
        rid = cur["href"].rstrip("/").split("/")[-1]
        c, r, _ = req(f"/api/lib/results/{rid}")
        plan = r.get("plan") or (r.get("result") or {}).get("plan")
        if plan:
            c1, total1, _ = req("/api/lib/entries?limit=1&offset=0")
            c, a, t = req("/api/plan/run", body={"plan": plan, "run_again_from": rid})
            c2, total2, _ = req("/api/lib/entries?limit=1&offset=0")
            got = a.get("result_id") or a.get("id") or (a.get("result") or {}).get("id")
            out["same_question_again"] = {"code": c, "seconds": round(t, 2), "asked": rid, "answered": got, "reused": a.get("reused"),
                                          "note": (a.get("reused_note") or "")[:120], "library_total": [total1.get("total"), total2.get("total")]}
        else:
            out["same_question_again"] = {"skipped": "no plan field", "keys": list(r.keys())[:14]}
finally:
    stop(p)
print(json.dumps(out, indent=1, default=str))
