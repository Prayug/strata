import json, os, subprocess, sys, time, urllib.request, urllib.error
sys.path.insert(0, "<scratch>")
S = "<scratch>"; R = "<repo>/backend"
DATA, PORT = f"{S}/sandbox/final-check", 8850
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
    return code, json.loads(raw), time.perf_counter() - t
log = open(f"{S}/final_check_server.log", "ab")
p = subprocess.Popen([f"{R}/.venv/bin/python", "-m", "strata.cli", "serve", "--host", "127.0.0.1", "--port", str(PORT)], env=env, stdout=log, stderr=log, cwd=R)
try:
    for _ in range(2000):
        try:
            if urllib.request.urlopen(base + "/api/health", timeout=2).status == 200: break
        except Exception: time.sleep(0.01)
    time.sleep(1.2)
    out = {}
    for rid in ("dc7c39b971eb", "30babe0c4459"):
        c, r, _ = req(f"/api/lib/results/{rid}")
        out[rid] = {"code": c, "engine": (r.get("engine") or r.get("engine_version")), "stale": r.get("stale"), "created": r.get("created") or r.get("created_at"),
                    "origin": r.get("origin"), "headline": (r.get("headline") or r.get("answer") or "")[:140] if isinstance(r.get("headline") or r.get("answer") or "", str) else None}
    c, r, _ = req("/api/lib/results/dc7c39b971eb"); plan = r["plan"]
    asks = []
    for i in range(2):
        c1, t1, _ = req("/api/lib/entries?limit=1&offset=0")
        c, a, t = req("/api/plan/run", body={"plan": plan, "run_again_from": "dc7c39b971eb"})
        c2, t2, _ = req("/api/lib/entries?limit=1&offset=0")
        asks.append({"code": c, "seconds": round(t, 2), "answered": a.get("result_id") or a.get("id"), "reused": a.get("reused"), "note": (a.get("reused_note") or "")[:110],
                     "total": [t1.get("total"), t2.get("total")], "keys": sorted(a.keys())[:18]})
    out["asks"] = asks
    print(json.dumps(out, indent=1, default=str)[:3200])
finally:
    p.terminate()
    try: p.wait(20)
    except subprocess.TimeoutExpired: p.kill()
