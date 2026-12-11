"""Run the demo's first-passage and opening-range studies through tools.run, then recompute both from the raw 5m Parquet without strata.futures."""
import json, subprocess, sys
from pathlib import Path
from datetime import datetime, timedelta, timezone, date
from zoneinfo import ZoneInfo
import numpy as np
S = "<scratch>"
if len(sys.argv) > 1 and sys.argv[1] == "engine":
    from strata.data.store import MarketStore
    from strata.futures import tools
    m = MarketStore(); assert "sandbox/review-futures" in str(m.root)
    RES = Path(str(m.root)).parent / "plan_results_review"
    Sx = {"kind": "futures_study", "symbol": "NQ", "bar_minutes": 5}
    out = {}
    for k, mj in {"fp3": {"type": "first_passage", "entries": {"type": "every", "minutes": 30, "window": "london"}, "target": 50, "stop": 25, "side": "both", "horizon": {"until": "16:00"}},
                  "or7": {"type": "opening_range", "start": "09:30", "minutes": 30, "until": "16:00"},
                  "ttm": {"type": "time_to_move", "entries": {"type": "every", "minutes": 60, "window": "rth"}, "moves": [50], "direction": "either"}}.items():
        r = tools.run({**Sx, "measure": mj}, m, RES, question=k)["record"]; out[k] = r
        print(k, r["status"], r["headline"], r.get("left_out"))
    Path(f"{S}/review/futures/study_third_engine.json").write_text(json.dumps(out, default=str)); sys.exit()
sys.path.insert(0, f"{S}/review/futures"); import third
eng = json.load(open(f"{S}/review/futures/study_third_engine.json"))
bars = third.load("NQ", "5m"); bs = timedelta(minutes=5)
by = {}
for b in bars: by.setdefault(b[5], []).append(b)
# ---- opening range
mine = {}
for td, bb in by.items():
    s = third.inst("09:30", "America/New_York", td); e = s + timedelta(minutes=30); u = third.inst("16:00", "America/New_York", td)
    rng = [b for b in bb if s <= b[0] and b[0] + bs <= e]; w = [b for b in bb if e <= b[0] and b[0] + bs <= u]
    if len(rng) < 6 or len(w) < 0.8 * 72 or w[-1][0] + bs < u - timedelta(minutes=5): continue
    H = max(b[2] for b in rng); L = min(b[3] for b in rng)
    up = next((b[0] for b in w if b[2] > H), None); dn = next((b[0] for b in w if b[3] < L), None)
    mine[str(td)] = (H, L, up is not None, dn is not None)
er = {r["trade_date"]: (r["high"], r["low"], r["up_break_time"] is not None, r["down_break_time"] is not None) for r in eng["or7"]["_rows"]}
print("opening range: dates engine", len(er), "mine", len(mine), "different rows", sum(er.get(k) != mine.get(k) for k in set(er) | set(mine)),
      "| both% engine", eng["or7"]["figures"]["both_percent"], "mine", 100 * sum(v[2] and v[3] for v in mine.values()) / len(mine))
# ---- first passage, both sides, target 50 stop 25, London every 30 minutes, until 16:00 New York
mine = {}; cut_by_data = 0
for td, bb in by.items():
    a = third.inst("08:00", "Europe/London", td); z = third.inst("13:00", "Europe/London", td); u = third.inst("16:00", "America/New_York", td)
    pos = {b[0]: i for i, b in enumerate(bb)}
    t = a
    while t < z:
        if t in pos:
            i = pos[t]; o = bb[i][1]; path = [b for b in bb[i:] if b[0] + bs <= u]
            if path[-1][0] + bs < u - timedelta(minutes=5): cut_by_data += 1
            for side in (1, -1):
                tg, st = o + side * 50, o - side * 25; res = "neither"
                for b in path:
                    if (b[1] - tg) * side >= 0: res = "target"; break
                    if (b[1] - st) * side <= 0: res = "stop"; break
                    ht = (b[2] >= tg) if side > 0 else (b[3] <= tg); hs = (b[3] <= st) if side > 0 else (b[2] >= st)
                    if ht and hs: res = "both_in_one_bar"; break
                    if ht: res = "target"; break
                    if hs: res = "stop"; break
                mine[(t.strftime("%Y-%m-%dT%H:%M:%SZ"), "long" if side > 0 else "short")] = res
        t += timedelta(minutes=30)
er = {(r["time"], r["side"]): r["outcome"] for r in eng["fp3"]["_rows"]}
print("first passage: rows engine", len(er), "mine", len(mine), "different", sum(er.get(k) != mine.get(k) for k in set(er) | set(mine)), "| moments whose path stops more than 5 minutes before 16:00 because the bars stop:", cut_by_data)
from collections import Counter
print("   engine outcomes", dict(Counter(er.values())), "figures all:", {k: eng["fp3"]["figures"]["all"][k] for k in ("entries", "target_first", "stop_first", "neither", "target_first_percent")})
last = [(r["time"], r["side"], r["outcome"]) for r in eng["fp3"]["_rows"] if r["trade_date"] in ("2026-12-11", "2026-11-26", "2026-11-27") and r["outcome"] == "neither"]
print("   'neither' rows on the two early closes and the unfinished last date:", len(last), last[:4])
tt = [r for r in eng["ttm"]["_rows"] if r["trade_date"] == "2026-11-27"]
print("   time_to_move rows on the 13:15 early close:", [(r["time"][11:16], r["reached"], r["minutes"], r["censored"]) for r in tt])
# ---- SYNTHETIC driftless walk, target 150 / stop 75, 60 steps: what share of decided paths reach the target first
rng = np.random.default_rng(1); n = 200_000
for sig in (8.0, 9.0, 10.0):
    x = np.cumsum(rng.normal(0, sig, (n, 60)), axis=1); up = x >= 150; dn = x <= -75
    fu = np.where(up.any(1), up.argmax(1), 99); fd = np.where(dn.any(1), dn.argmax(1), 99); t = (fu < fd).sum(); s = (fd < fu).sum()
    print(f"   driftless walk, sigma {sig}: neither {100 * (1 - (t + s) / n):.1f}%, target first among decided {100 * t / (t + s):.1f}%")
