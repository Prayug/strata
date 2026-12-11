"""SYNTHETIC store (hand-made SPY minute bars and option trade prints; nothing from the market). Randomised differential:
a plan backtest on the fast paths against STRATA_ENGINE_PLAIN_LOOP=1, every field. Shapes the engineers' test does not cover: an
early close (2024-11-29) and a holiday in the period, legs that stop printing mid-session, a ladder with gaps, several entries,
alternative positions, shares, budget sizes on a small account that runs out, every early_close mode, costs."""
import sys, os, json, math, random, tempfile, time
from pathlib import Path
from datetime import date
sys.path.insert(0, "<scratch>/code_c2/backend")
from strata.core import calendar as cal
from tests import fix_a_fixture as fx
DAYS = cal.trading_days(date(2024, 11, 22), date(2024, 12, 4))
STRIKES = list(range(494, 507))
def spot(d, i):
    k = DAYS.index(d) if d in DAYS else 0
    i = max(i, 0)
    return round(500.0 + (k % 3 - 1) * 0.9 + 2.6 * math.sin(i / (21.0 + 5 * (k % 4))) + 0.006 * i * (1 if k % 2 else -1), 2)
def prem(s, k, r, left):
    intr = max(s - k, 0.0) if r == "C" else max(k - s, 0.0)
    return round(intr + 0.6 * math.sqrt(max(left, 1.0) / 390.0) * math.exp(-abs(s - k) / 3.0) + 0.02, 2)
rnd = random.Random(7)
prints = []
for di, d in enumerate(DAYS):
    nxt = DAYS[di + 1] if di + 1 < len(DAYS) else None
    n = cal.session_minutes(d)
    dead = {(k, r): rnd.randrange(60, n) for k in STRIKES for r in "CP" if rnd.random() < 0.15}  # this contract stops printing at that minute
    for i in range(n):
        s = spot(d, i)
        for k in STRIKES:
            if k == 497 and di % 2:  # a hole in the ladder on odd sessions
                continue
            step = 7 if abs(k - 500) >= 4 else (3 if k % 2 else 1)
            if i % step:
                continue
            for r in "CP":
                if (k, r) in dead and i >= dead[(k, r)]:
                    continue
                prints.append((d, fx.hm(570 + i + 1), k, r, d, prem(s, k, r, n - i - 1)))
                if nxt is not None and i % 4 == 0:
                    prints.append((d, fx.hm(570 + i + 1), k, r, nxt, prem(s, k, r, n - i - 1 + 390)))
def rleg(R, i, ids):
    right = R.choice(["call", "put"])
    st = R.choice([{"type": "atm"}, {"type": "atm", "strikes": R.choice([-2, -1, 1, 2])}, {"type": "atm", "points": R.choice([-3, -2, 2, 3])},
                   {"type": "percent_otm", "percent": R.choice([0.2, 0.5, -0.3])}, {"type": "fixed", "strike": R.choice([497, 499, 500, 502])},
                   {"type": "premium", "dollars": R.choice([0.3, 0.8, 1.5])}, {"type": "delta", "delta": R.choice([0.2, 0.4, 0.6])}])
    if ids and R.random() < 0.5:
        st = {"type": "from_leg", "leg": R.choice(ids), **R.choice([{"points": R.choice([-3, -2, 2, 3, 0])}, {"strikes": R.choice([-2, -1, 1, 2])}])}
    return {"id": f"l{i}", "side": R.choice(["buy", "sell"]), "right": right, "quantity": R.choice([1, 1, 1, 2]), "strike": st,
            "expiration": R.choice([{"days": 0}, {"days": 0}, {"sessions": 1}])}
def rplan(R):
    legs = []
    for i in range(R.choice([1, 1, 2, 2, 3, 4])):
        legs.append(rleg(R, i, [l["id"] for l in legs]))
    ex = {}
    if R.random() < 0.6: ex["profit_target"] = R.choice([{"percent": R.choice([10, 30, 50])}, {"multiple": R.choice([0.5, 1.5, 2])}, {"dollars": R.choice([20, 60])}])
    if R.random() < 0.6: ex["stop_loss"] = R.choice([{"percent": R.choice([20, 50, 100, 200])}, {"multiple": R.choice([0.5, 2, 3])}, {"dollars": R.choice([30, 80])}])
    if R.random() < 0.3: ex["underlying_up"] = R.choice([0.2, 0.5])
    if R.random() < 0.3: ex["underlying_down"] = R.choice([0.2, 0.5])
    way = R.choice(["time", "time", "after", "hold", "later", "expday"])
    if way == "time": ex["time"] = R.choice(["12:45", "13:00", "14:30", "15:59", "close", {"anchor": "close", "minutes": -5}])
    elif way == "after": ex["after_minutes"] = R.choice([7, 30, 200, 500])
    elif way == "hold": ex["hold_to_expiration"] = True
    elif way == "later": ex.update(time=R.choice(["10:15", "close", "15:00"]), sessions_later=R.choice([1, 2]))
    else: ex.update(time=R.choice(["12:00", "close", "15:30"]), on_expiration_day=True)
    at = R.sample(["09:31", "09:35", "10:00", "10:20", "11:00", "12:55", "13:30", "15:00", "15:55"], R.choice([1, 1, 2, 3]))
    p = dict(legs=legs, entry={"at": sorted(at), "max_open": R.choice([1, 2, 5])}, exits=ex)
    sz = R.choice([None, None, {"type": "contracts", "value": R.choice([1, 3, 10])}, {"type": "premium_dollars", "value": R.choice([50, 300])},
                   {"type": "premium_percent", "value": R.choice([5, 60]), "at_least_one": R.random() < 0.3}, {"type": "risk_percent", "value": R.choice([2, 30])},
                   {"type": "risk_dollars", "value": R.choice([100, 400]), "basis": R.choice(["max_loss", "stop_loss"])}])
    if sz: p["size"] = sz
    if R.random() < 0.5: p["account"] = {"capital": R.choice([300, 1500, 20000]), "reinvest": R.random() < 0.5, **({"daily_loss_limit": R.choice([50, 300])} if R.random() < 0.4 else {})}
    if R.random() < 0.6: p["costs"] = {"commission_per_contract": R.choice([0, 0.7]), "slippage_percent": R.choice([0, 3]), "slippage_dollars": R.choice([0, 0.01])}
    if R.random() < 0.5: p["early_close"] = R.choice(["keep_times", "skip_day", "exit_at_close"])
    if R.random() < 0.15: p["shares"] = R.choice([100, -100])
    return p
def clean(o):
    if isinstance(o, dict): return {k: clean(v) for k, v in o.items() if k not in ("runtime", "seconds", "created")}
    if isinstance(o, list): return [clean(v) for v in o]
    return o
def run(st, p, plain):
    if plain: os.environ["STRATA_ENGINE_PLAIN_LOOP"] = "1"
    else: os.environ.pop("STRATA_ENGINE_PLAIN_LOOP", None)
    try:
        rec = fx.run(st, p, real_audit=True)
        return clean(json.loads(json.dumps(rec, default=str, sort_keys=True)))
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}
def first_diff(a, b, path=""):
    if type(a) != type(b): return f"{path}: {a!r} vs {b!r}"
    if isinstance(a, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b: return f"{path}.{k}: only in one"
            d = first_diff(a[k], b[k], f"{path}.{k}")
            if d: return d
        return None
    if isinstance(a, list):
        if len(a) != len(b): return f"{path}: lengths {len(a)} vs {len(b)}"
        for i, (x, y) in enumerate(zip(a, b)):
            d = first_diff(x, y, f"{path}[{i}]")
            if d: return d
        return None
    return None if a == b else f"{path}: {a!r} vs {b!r}"
N = int(sys.argv[1]) if len(sys.argv) > 1 else 60
with tempfile.TemporaryDirectory() as tmp:
    st = fx.build(Path(tmp), DAYS, spot, prints)
    R = random.Random(20261211)
    n_ok = n_bad = n_inv = n_tr = n_withheld = n_err = 0
    t0 = time.time()
    stats = {}
    for j in range(N):
        raw = rplan(R)
        try:
            p = fx.plan(period={"start": DAYS[0].isoformat(), "end": DAYS[-1].isoformat()}, **raw)
        except Exception as e:
            n_inv += 1; continue
        a, b = run(st, p, False), run(st, p, True)
        d = first_diff(a, b)
        tr = len(a.get("_trades") or [])
        n_tr += tr
        if "error" in a: n_err += 1
        if a.get("status") == "withheld":
            n_withheld += 1
            fails = [(c.get("name"), (c.get("examples") or [""])[0]) for c in (a.get("check") or {}).get("checks", []) if not c.get("ok")]
            print(f"WITHHELD plan {j}: trades={tr} fails={fails}\n   plan={json.dumps(raw)}")
        if d:
            n_bad += 1; print(f"DIFF plan {j}: {d}\n   plan={json.dumps(raw)}")
        else: n_ok += 1
        for t in a.get("_trades") or []: stats[t.get("exit_reason")] = stats.get(t.get("exit_reason"), 0) + 1
        if "error" in a and "PlanError" not in a["error"]: print(f"ERROR plan {j}: {a['error'][:300]}\n   plan={json.dumps(raw)}")
    print(f"plans compared {n_ok + n_bad}: identical {n_ok}, different {n_bad}; invalid plans skipped {n_inv}; errors {n_err}; withheld {n_withheld}; trades in all {n_tr}; exits {stats}; {time.time() - t0:.0f}s")
