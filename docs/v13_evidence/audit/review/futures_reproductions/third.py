"""Independent third calculation from the raw scout Parquet (no strata.futures import). Compares trade by trade with run_plans_out.json."""
import json, math, sys
from datetime import datetime, timedelta, timezone, date
from zoneinfo import ZoneInfo
import polars as pl
S = "<scratch>"
NY = ZoneInfo("America/New_York"); UTC = timezone.utc
def load(root, res):
    d = pl.read_parquet(f"{S}/futures_raw/{root}_cnbc_front_{res}_cnbc.parquet").sort("ts").unique("ts", keep="last", maintain_order=True)
    rows = []
    for ts, o, h, l, c in d.select("ts", "open", "high", "low", "close").iter_rows():
        loc = ts.astimezone(NY)
        hm = loc.hour * 60 + loc.minute
        wd = loc.weekday()
        if hm >= 17 * 60 and hm < 18 * 60: continue          # daily break
        if wd == 5 or (wd == 4 and hm >= 17 * 60) or (wd == 6 and hm < 18 * 60): continue
        td = loc.date() + timedelta(days=1) if hm >= 18 * 60 else loc.date()
        if td < date(2026, 9, 10): continue
        rows.append((ts, o, h, l, c, td))
    return rows
def inst(clock, zone, td):
    hh, mm = map(int, clock.split(":")); z = ZoneInfo(zone)
    lo = datetime(td.year, td.month, td.day, 18, 0, tzinfo=NY) - timedelta(days=1); lo = datetime.combine(td - timedelta(days=1), datetime.min.time().replace(hour=18), tzinfo=NY)
    hi = datetime.combine(td, datetime.min.time().replace(hour=18), tzinfo=NY)
    for k in (-2, -1, 0, 1):
        c = td + timedelta(days=k)
        t = datetime(c.year, c.month, c.day, hh, mm, tzinfo=z)
        if lo.astimezone(UTC) <= t.astimezone(UTC) < hi.astimezone(UTC): return t.astimezone(UTC)
def rt(p, tick): return math.floor(p / tick + 0.5) * tick
def sim(cfg, eng_trades):
    bars = load(cfg["root"], cfg["res"]); bs = timedelta(minutes=cfg["bm"])
    fine = load(cfg["root"], "1m") if cfg.get("finer") else []
    fidx = {b[0]: b for b in fine}
    tick, mult, comm, slip = cfg["tick"], cfg["mult"], cfg["comm"], 1
    by_td = {}
    for i, b in enumerate(bars): by_td.setdefault(b[5], []).append(i)
    idx_of_day_end = {td: ix[-1] for td, ix in by_td.items()}
    side_of = {t["entry_time"]: (1 if t["side"] == "long" else -1) for t in eng_trades}
    out = []; busy_until = None
    for td, idx in by_td.items():
        moms = cfg["moments"](td)
        flat = inst(*cfg["flat"], td) if cfg.get("flat") else None
        pos = {bars[i][0]: i for i in idx}
        for m in moms:
            if m not in pos: continue
            i0 = pos[m]
            if busy_until is not None and busy_until > bars[i0][0]: continue
            iso = m.strftime("%Y-%m-%dT%H:%M:%SZ")
            s = cfg.get("side") or side_of.get(iso)
            if s is None: out.append({"entry_time": iso, "missing_in_engine": True}); continue
            o = bars[i0][1]; entry = rt(o + s * slip * tick, tick)
            sd = cfg["stop"](o); tg = cfg["target"](o)
            sd = max(tick, rt(sd, tick)); tg = max(tick, rt(tg, tick))
            stop = rt(entry - s * sd, tick); target = rt(entry + s * tg, tick)
            if cfg.get("risk"):
                per = sd * mult + 2 * slip * tick * mult + 2 * comm
                q = int(cfg["risk"] // per)
                if q < 1: continue
            else: q = cfg["q"]
            best = None; trail_on = False; why = None; px = None
            def step(o_, h_, l_):
                # returns (reason, price) or None or "amb"
                if (o_ - stop) * s <= 0: return ("S", o_ - s * slip * tick)
                if (o_ - target) * s >= 0: return ("T", o_)
                hs = (l_ <= stop) if s > 0 else (h_ >= stop)
                ht = (h_ >= target) if s > 0 else (l_ <= target)
                if hs and ht: return "amb"
                if ht: return ("T", target)
                if hs: return ("S", stop - s * slip * tick)
                return None
            i = i0
            while True:
                ts, o_, h_, l_, c_, td_ = bars[i]
                r = step(o_, h_, l_)
                if r == "amb":
                    r = None; got = False
                    t1 = ts
                    while t1 < ts + bs:
                        fb = fidx.get(t1); t1 += timedelta(minutes=1)
                        if fb is None: continue
                        got = True
                        rr = step(fb[1], fb[2], fb[3])
                        if rr == "amb": rr = ("S", stop - s * slip * tick)
                        if rr: r = rr; break
                    if r is None: r = ("S", stop - s * slip * tick)   # conservative
                if r: why, px = r; break
                last_bar = (i == len(bars) - 1)
                last_of_day = (i == idx_of_day_end[bars[i][5]])
                nxt_end = bars[i + 1][0] + bs if not last_bar else None
                tex = last_bar or (last_of_day and not cfg.get("overnight"))
                if not cfg.get("overnight") and not last_bar and last_of_day: nxt_end = None
                if flat is not None and ts + bs <= flat and (nxt_end is None or nxt_end > flat): tex = True
                if cfg.get("maxmin") and (nxt_end is None or nxt_end > bars[i0][0] + timedelta(minutes=cfg["maxmin"])): tex = True
                if tex: why, px = "X", c_ - s * slip * tick; break
                fav = h_ if s > 0 else l_
                best = fav if best is None else (max(best, fav) if s > 0 else min(best, fav))
                if cfg.get("be") and (fav - entry) * s >= cfg["be"][0] - 1e-9:
                    be = rt(entry + s * cfg["be"][1] * tick, tick)
                    if (be - stop) * s > 0: stop = be
                if cfg.get("trail"):
                    if not trail_on and (fav - entry) * s >= cfg["trail"][1] - 1e-9: trail_on = True
                    if trail_on:
                        tr = rt(best - s * cfg["trail"][0], tick)
                        if (tr - stop) * s > 0: stop = tr
                i += 1
            px = rt(px, tick)
            pnl = (px - entry) * s * mult * q - 2 * comm * q
            busy_until = bars[i][0] + bs
            out.append({"entry_time": iso, "exit_time": (bars[i][0] + bs).strftime("%Y-%m-%dT%H:%M:%SZ"), "entry_price": entry, "exit_price": px, "contracts": q, "pnl": pnl, "why": why})
    return out
def every(clock0, zone0, clock1, zone1, step):
    def f(td):
        a, b = inst(clock0, zone0, td), inst(clock1, zone1, td); out = []
        while a < b: out.append(a); a += timedelta(minutes=step)
        return out
    return f
CFG = {
 "A": dict(root="NQ", res="5m", bm=5, tick=.25, mult=20, comm=2.25, finer=True, q=1, moments=lambda td: [inst("06:30", "America/Los_Angeles", td)], flat=("16:00", "America/New_York"), stop=lambda o: 20, target=lambda o: 40),
 "B": dict(root="NQ", res="1m", bm=1, tick=.25, mult=20, comm=2.25, q=2, side=1, moments=every("09:30", "America/New_York", "16:00", "America/New_York", 60), stop=lambda o: 15, target=lambda o: 60, trail=(20, 10), maxmin=45),
 "D": dict(root="ES", res="5m", bm=5, tick=.25, mult=50, comm=2.25, finer=True, q=1, side=1, overnight=True, maxmin=4000, moments=lambda td: [inst("18:00", "America/New_York", td)], stop=lambda o: 30, target=lambda o: 30),
 "C": dict(root="NQ", res="5m", bm=5, tick=.25, mult=2, comm=0.6, finer=True, risk=300, side=-1, moments=every("08:00", "Europe/London", "13:00", "Europe/London", 120), flat=("09:30", "America/New_York"), stop=lambda o: o * 0.001, target=lambda o: o * 0.0015, be=(15, 2)),
}
eng = json.load(open(f"{S}/review/futures/run_plans_out.json"))
for k in (sys.argv[1:] or list(CFG)):
    et = eng[k]["record"]["_trades"]; mine = sim(CFG[k], et)
    em = {t["entry_time"]: t for t in et}; mm = {t["entry_time"]: t for t in mine}
    only_e = sorted(set(em) - set(mm)); only_m = sorted(set(mm) - set(em)); diffs = []
    for key in sorted(set(em) & set(mm)):
        a, b = em[key], mm[key]
        if b.get("missing_in_engine"): continue
        for f in ("exit_time", "entry_price", "exit_price", "contracts", "pnl"):
            if (a[f] != b[f]) if isinstance(a[f], str) else abs(a[f] - b[f]) > 0.005: diffs.append((key, f, a[f], b[f], a["exit_reason"], b["why"]))
    print(k, "engine trades", len(et), "mine", len(mine), "only engine", len(only_e), only_e[:5], "only mine", len(only_m), only_m[:5], "field diffs", len(diffs))
    for d in diffs[:10]: print("   ", d)
    print("   net engine", round(sum(t["pnl"] for t in et), 2), "net mine", round(sum(t["pnl"] for t in mine if "pnl" in t), 2))
