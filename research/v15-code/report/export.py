"""Turns the register, the workers' journals and the frozen rules into the input files of the owner's report.

    v15run export.py                              everything, into research/V15/results
    v15run export.py --only tables                families.csv, register.csv, counts.json
    v15run export.py --only candidates            slate.csv and candidates/<family>/ for every frozen rule, main_tests.json and basket/
    v15run export.py --slate FILE                 the frozen slate, when it is not slate*.json in the v15 work folder
    v15run export.py --results DIR                write somewhere else (tests)

Hand corrections survive a new export: put them in results/overrides.csv (file, row, column, value), for example
    families.csv,vr_pair_noon_close,horizon,Within one day
    counts.json,,distinct_mechanisms,61
The two main tests (the basket and the gap split) are taken from the evaluator's own answer, registry_val/primary.json, which opening.py writes; the final years from registry_final/joined.json.
Years that nobody has opened stay closed: validation and final figures are written only for a rule that the evaluator has already opened (it has a row in
registry_val or registry_final). Hand-ins marked LEAD ONLY are counted, never read. Nothing is evaluated here that is not already in the register."""
from __future__ import annotations
import argparse, bisect, csv, glob, hashlib, importlib.util, json, math, os, re, subprocess, sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent; KIT = HERE.parent / "kit"
sys.path.insert(0, str(KIT)); sys.dont_write_bytecode = True   # leaves nothing behind in the kit or in the frozen rules
W = Path(os.environ.get("V15_W", "@V15_WORK@")); os.environ.setdefault("V15_W", str(W))
BASE_REG = Path(os.environ.get("V15_REG_BASE", W / "registry")); FROZEN = Path(os.environ.get("V15_FROZEN", W / "frozen")); SCRATCH = Path(os.environ.get("V15_REPORT_TMP", W / "work/report/tmp"))
JOURNALS = os.environ.get("V15_JOURNALS", os.path.expanduser("~/.claude/projects/@PROJECT@/@SESSION@/subagents/workflows"))
SPLITS = {"dev": "development", "val": "validation", "final": "final"}
GATE_WORDS = {"trades": "too few trades or years", "net": "loses money after costs", "excess": "no better than its matched baseline", "p_net": "after costs, could be luck", "p_excess": "not clearly better than its matched baseline",
              "p_days": "random days did as well", "family_p": "not clear once its own variations are counted", "neighbours": "falls apart when a setting is nudged", "x2": "loses money if costs double",
              "years": "fewer than 60% of years positive", "audit": "not proven free of future data", "quotes": "fills unproven: only trades were recorded, no bid and ask"}


# ------------------------------------------------------------------------------------------------ small tools
def write_csv(path, rows, cols):
    path.parent.mkdir(parents=True, exist_ok=True); tmp = path.with_suffix(".tmp")
    with open(tmp, "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(cols)
        for r in rows: w.writerow(["" if (v := r.get(c)) is None or (isinstance(v, float) and not math.isfinite(v)) else (json.dumps(v, sort_keys=True) if isinstance(v, (dict, list)) else v) for c in cols])
    os.replace(tmp, path); print(f"wrote {path.name}: {len(rows)} rows")


def write_json(path, o):
    path.parent.mkdir(parents=True, exist_ok=True); tmp = path.with_suffix(".tmp"); tmp.write_text(json.dumps(o, indent=1, ensure_ascii=False)); os.replace(tmp, path); print(f"wrote {path.name}")


def overrides(results, file):
    f = results / "overrides.csv"
    return [r for r in csv.DictReader(open(f, newline="", encoding="utf-8-sig")) if (r.get("file") or "").strip() == file] if f.exists() else []


def apply_overrides(results, file, rows, key="family"):
    for o in overrides(results, file):
        hit = [r for r in rows if str(r.get(key)) == o["row"].strip()]
        for r in hit: r[o["column"].strip()] = o["value"]
        if not hit: print(f"NOTE overrides.csv: {file} has no row {o['row']!r}")
    return rows


def r_(v, k=4): return None if v is None or not isinstance(v, (int, float)) or not math.isfinite(v) else round(float(v), k)
def pos(v): return v is not None and v > 0
def below(p): return p is not None and p < .05


# ------------------------------------------------------------------------------------------------ gates of PROTOCOL.md, recomputed from the register
def dev_gates(m, family_p, neighbours, me, unquoted=False):
    """{gate: True, False or None (cannot be judged)} for one development row."""
    net, exc = m.get("net") or {}, m.get("exc") or {}; x2 = m.get("x2"); a = m.get("audit"); g = {}
    if "sessions" in m:
        g["trades"] = (m.get("trades") or 0) >= 100; g["net"] = pos(m.get("per_day_traded")); g["p_net"] = below(net.get("p")); g["p_excess"] = below(exc.get("p")); c = (m.get("controls") or {}).get("p_days"); g["p_days"] = None if c is None else c < .05
        g["family_p"] = below(family_p); g["x2"] = pos(x2)
        if neighbours: s = sorted(neighbours); med = s[len(s) // 2] if len(s) % 2 else (s[len(s) // 2 - 1] + s[len(s) // 2]) / 2; g["neighbours"] = sum(v > 0 for v in s) / len(s) >= .6 and med > 0 and (me or 0) <= 2 * med
        else: g["neighbours"] = None
        g["audit"] = isinstance(a, dict) and a.get("failed") == 0
    else:
        g["trades"] = (m.get("bets") or 0) >= 100 or (m.get("days_total") or 0) >= 1250; g["net"] = pos(m.get("per_day")); g["excess"] = pos(m.get("excess")); g["p_net"] = below(net.get("p")); g["p_excess"] = below(exc.get("p")); g["family_p"] = below(family_p)
        g["x2"] = None if x2 is None else x2 > 0; y = [v[1] for v in (m.get("by_year") or {}).values() if v and v[1] is not None and v[0]]; g["years"] = (sum(v > 0 for v in y) / len(y) >= .6) if y else None
        g["audit"] = isinstance(a, dict) and (a.get("passed") is True or a.get("failed") == 0)
    if unquoted: g["quotes"] = False   # the protocol: options are bought at the ask and sold at the bid, or the result cannot pass
    return g


def own_years(r): return r["split"] != "final" or (r["metrics"].get("window") or [""])[0] >= "2025"   # a one-day rule has no final block: the evaluator would give it its validation years again
def prints(p): return "opt_1m" in str(p.get("data"))   # option trades without bid and ask
# the settings beside the chosen ones, in words
NEAR = {("band_gap_aligned", "gap_min", "0.0"): "Any gap the same way, however small", ("band_gap_aligned", "gap_min", "15.0"): "Gap of at least 0.15%", ("band_gap_aligned", "gap_min", "40.0"): "Gap of at least 0.40%",
        ("band_gap_aligned", "gap_min and gap_unit", "0.3 and daily move"): "Gap of at least 0.3 of a usual daily move", ("band_gap_aligned", "keep", "rest"): "All other breaks (the control)",
        ("bf_month_end_duration", "enter", "1"): "Only the last trading day", ("bf_month_end_duration", "enter", "2"): "The last two trading days", ("bf_month_end_duration", "enter", "5"): "The last five trading days",
        ("bf_month_end_duration", "instrument", "UST5"): "Five-year Treasuries", ("bf_month_end_duration", "instrument", "USTL"): "Long Treasuries, 20 years and more", ("bf_month_end_duration", "months", "refunding"): "Only February, May, August and November",
        ("coins_relative_strength", "every", "day"): "A new choice every day", ("coins_relative_strength", "hold", "best_third"): "Only the best third of the list", ("coins_relative_strength", "n", "30"): "The 30 largest coins", ("coins_relative_strength", "n", "5"): "The 5 largest coins",
        ("coins_relative_strength", "neutral", "True"): "Bitcoin sold short against it", ("coins_relative_strength", "signal", "plain"): "Strength without allowing for bitcoin's own move", ("coins_relative_strength", "weights", "cap"): "Larger coins get more money",
        ("crypto_eth_btc_relmom", "days and vol_target", "[7] and none"): "Look back 7 days, always full size", ("crypto_eth_btc_relmom", "days and vol_target", "[14] and none"): "Look back 14 days, always full size", ("crypto_eth_btc_relmom", "days and vol_target", "[28] and none"): "Look back 28 days, always full size",
        ("crypto_eth_btc_relmom", "every and vol_target", "Monday and none"): "Decided once a week, always full size", ("crypto_eth_btc_relmom", "neutral and signal and vol_target", "dollar and ratio and none"): "Plain price ratio, equal dollars, always full size",
        ("crypto_eth_btc_relmom", "signal and vol_target", "ratio and none"): "Plain price ratio, always full size", ("crypto_eth_btc_relmom", "vol_target", "none"): "Always full size"}
def outside(m): a = m.get("audit"); return ", ".join(map(str, a.get("outside") or [])) or None if isinstance(a, dict) else None   # names of tables the future-data test does not cover
def failed_words(g): return "; ".join(GATE_WORDS[k] for k, v in g.items() if v is False)
def passed_all(g): return bool(g) and all(v is True or (v is None and k in ("neighbours",)) for k, v in g.items())


def market(asset, family):
    a = asset.lower()
    if family.startswith(("slow_trend", "slow_dual", "slow_stock_bond")): return "Several markets together"
    if "vix futures" in a: return "Volatility (VIX futures)"
    if "option" in a: return "Options on index funds"
    if re.search(r"\bbtc|\beth\b|perpetual|bitcoin spot", a) and "spy" not in a: return "Crypto"
    if "xauusd" in a or a.startswith("gold"): return "Gold"
    if "eurusd" in a[:12]: return "Currencies"
    if "industry" in a: return "US industries"
    if "treasur" in a and "spy" not in a: return "Treasury bonds"
    if re.search(r"\bnq\b|index proxy|24-hour|index quote", a) and not a.startswith("spy"): return "Nasdaq and S&P index (stand-in for futures)"
    if re.search(r"spy|qqq|iwm", a): return "US stock index funds"
    for rx, name in ((r"^us stock market", "US shares, old years"), (r"nikkei|asx 200|hang seng|ftse|\bdax\b|euro stoxx|europe's four", "Foreign stock indexes"), (r"government bonds", "Government bonds, several countries"),
                     (r"usdjpy|eurusd|currenc", "Currencies"), (r"\bcoins?\b|bitcoin", "Crypto"), (r"crude|natural gas|\boil\b|\bwti\b|brent", "Oil and other commodities"), (r"spot gold", "Gold"), (r"high-yield", "High-yield bonds")):
        if re.search(rx, a): return name
    return "Other"


def horizon(p, intraday):
    f = (p["family"] + " " + str(p.get("metric", ""))[:60]).lower(); b = p.get("block") or 5
    if re.search(r"overnight|\bovn|night|gap_premium|next_day_straddle", p["family"].lower().replace("-", "_").replace("nqinv_steady_night", "")): return "Overnight"
    if intraday or re.search(r"^(gold_|eurusd|crypto_clock|crypto_funding_stamp|op_v13|op_owner|clock-|europe_)", f): return "Within one day"
    return "Up to 3 days" if b <= 6 else "Up to 2 weeks" if b <= 20 else "Several weeks" if b <= 60 else "Months"


# ------------------------------------------------------------------------------------------------ journals: counts and the desks' own words about dead families
def _stamp(line):
    m = re.search(rb'"timestamp"\s*:\s*"([^"]+)"', line); return datetime.fromisoformat(m.group(1).decode().replace("Z", "+00:00")) if m else None


def _ends(path):
    """First and last time stamp of a transcript, without reading its content into anything."""
    a = b = None
    with open(path, "rb") as fh:
        for _ in range(5):
            a = _stamp(fh.readline() or b"")
            if a: break
        fh.seek(0, 2); fh.seek(max(0, fh.tell() - 400_000))
        for line in reversed(fh.read().splitlines()):
            b = _stamp(line)
            if b: break
    return a, b or a


def journals():
    out = {"launched": 0, "finished": 0, "failed": 0, "stopped": 0, "running": 0, "ideas": 0, "spans": [], "families": {}, "leads": {}, "types": Counter()}
    for j in sorted(glob.glob(JOURNALS + "/*/journal.jsonl")):
        started, ended = {}, {}
        for line in open(j, encoding="utf-8"):
            try: r = json.loads(line)
            except ValueError: continue
            t = r.get("type"); out["types"][t] += 1; a = r.get("agentId")
            if t == "started": started[a] = r.get("label") or ""
            elif t != "launched" and a:
                ended[a] = "finished" if t == "result" and r.get("result") is not None else "stopped" if re.search("stop|cancel|abort|skip", str(t)) else "failed"; v = r.get("result")
                if isinstance(v, dict) and "LEAD ONLY" not in line:
                    out["ideas"] += len(v.get("proposals") or [])
                    for f in v.get("families") or []:
                        if isinstance(f, dict) and f.get("family"): out["families"][f["family"]] = f
                    for f in v.get("leads") or []:
                        if isinstance(f, dict) and f.get("family"): out["leads"][f["family"]] = f
        for a in started:
            s = ended.get(a, "running"); out[s] += 1; out["launched"] += 1; f = Path(j).parent / f"agent-{a}.jsonl"
            if f.exists():
                x, y = _ends(f)
                if x: out["spans"].append((x, datetime.now(timezone.utc) if s == "running" else y))
    ev = sorted([(a, 1) for a, _ in out["spans"]] + [(b, -1) for _, b in out["spans"]], key=lambda z: (z[0], z[1])); n = peak = 0
    for _, d in ev: n += d; peak = max(peak, n)
    out["peak"] = peak or None; return out


def desk_stage(v):
    v = str(v or "").lower()
    if "insufficient" in v: return "insufficient_evidence"
    if "explor" in v: return "exploratory"
    if re.search(r"development pass|dev pass|passe[sd] (all |every )?development", v): return "development_pass"
    return "rejected" if re.search("reject|dead|fail|no edge", v) else None


# ------------------------------------------------------------------------------------------------ families.csv, register.csv, counts.json
def tables(results):
    import numpy as np, v15kit as K
    K.REG = BASE_REG; T = K.rows(); shut = [r for x in ("val", "final") for r in _rows(Path(str(BASE_REG) + "_" + x))]; P = K.rows("prereg.jsonl"); J = journals(); cache_f = SCRATCH / "family_p.json"; SCRATCH.mkdir(parents=True, exist_ok=True)
    cache = json.loads(cache_f.read_text()) if cache_f.exists() else {}; fam, reg = [], []; by = {}; kit = hashlib.sha256(Path(K.__file__).read_bytes()).hexdigest()[:8]
    for t in T: by.setdefault(t["family"], []).append(t)
    print(f"register: {len(T)} evaluations, {len(P)} families")
    for n, p in enumerate(P):
        f = p["family"]; ts = by.get(f, []); ok = [t for t in ts if t["status"] == "ok" and t["kind"] != "diagnostic" and t["split"] == "dev"]; last = {t["spec_hash"]: t for t in ok}
        key = f"{f}|{p['block']}|{kit}|" + hashlib.sha256("".join(sorted(t["id"] for t in ok)).encode()).hexdigest()[:16]
        if last and key not in cache: cache[key] = {x: r["family_p"] for r in K.family_table(f, "dev") for x in (r["id"], K.spec_hash(r["spec"]))}
        fp = cache.get(key, {}); fp = {t["id"]: fp.get(t["id"], fp.get(h)) for h, t in last.items()}; val = lambda t: t["metrics"].get("per_day_traded") if "sessions" in t["metrics"] else t["metrics"].get("per_day"); G = {}
        for h, t in last.items(): G[h] = dev_gates(t["metrics"], fp.get(t["id"]), [v for k, u in last.items() if k != h and (v := val(u)) is not None], val(t), prints(p))
        for t in ts:
            m = t["metrics"]; g = G.get(t["spec_hash"]) if last.get(t["spec_hash"], {}).get("id") == t["id"] else None
            v = {"failed": "the program stopped with an error", "refused_lookahead": "refused: used future data"}.get(t["status"]) or ("extra look, can never be promoted" if t["kind"] == "diagnostic" else "replaced by a later run of the same rule" if g is None else "passes every development gate" if passed_all(g) else "fails: " + (failed_words(g) or "a gate that could not be judged"))
            reg.append({"id": t["id"], "family": f, "kind": t["kind"], "spec": json.dumps(t["spec"], sort_keys=True), "days": m.get("days"), "net": r_(val(t)), "excess": r_(m.get("excess")), "x2": r_(m.get("x2")), "x4": r_(m.get("x4")), "p_net": r_((m.get("net") or {}).get("p")), "p_excess": r_((m.get("exc") or {}).get("p")), "family_p": r_(fp.get(t["id"])) if g is not None else None,
                        "split": SPLITS.get(t["split"], t["split"]), "verdict": v, "unit": t.get("unit"), "time": t["time"]})
        prim = last.get(p["hashes"][0]); q = prim or (min(last.values(), key=lambda t: fp.get(t["id"], 1)) if last else None); best = min(last.values(), key=lambda t: fp.get(t["id"], 1)) if last else None; m = q["metrics"] if q else {}; d = K.load_vec(q)[0] if q else None
        g = G.get(q["spec_hash"], {}) if q else {}; winners = [t for h, t in last.items() if passed_all(G[h])]; desk = J["families"].get(f) or {}; lead = J["leads"].get(f) or {}; ds = desk_stage(desk.get("verdict"))
        pn, pe = (m.get("net") or {}).get("p"), (m.get("exc") or {}).get("p")
        if not q: stage = "insufficient_evidence"
        elif winners: stage = "development_pass"
        elif g.get("trades") is False or pn is None: stage = "insufficient_evidence"
        elif g.get("net") and below(pn) and below(pe): stage = "exploratory"
        else: stage = "rejected"
        less = False
        if ds and ds != stage:
            if ds == "development_pass": print(f"REVIEW {f}: the desk says development pass, the register does not ({failed_words(g)})")
            elif stage == "development_pass": print(f"REVIEW {f}: the register shows a development pass, the desk says {ds}; the page takes the desk's more cautious word"); stage, less = ds, True
            else: stage = ds
        auto = "Registered, but no result was produced tonight." if not q else ("The main rule passes every development gate on paper" if passed_all(g) else f"The main rule fails: {failed_words(g)}. Only {len(winners)} of its {len(last) - 1} variations pass{'es' if len(winners) == 1 else ''} every gate") + ". The team that ran it found a weakness and does not call it a pass." if less else ("The main rule fails: " + failed_words(g) + "." if failed_words(g) else "The main rule passes every development gate.") + (f" {len(winners)} of its {len(last) - 1} variations pass{'es' if len(winners) == 1 else ''} every gate." if winners and prim and not passed_all(G[prim["spec_hash"]]) else "")
        fam.append({"family": f, "desk": p["team"], "market": market(p["asset"], f), "horizon": horizon(p, "sessions" in m), "mechanism": p["mechanism"], "first_date": str(d[0]) if d is not None and d.size else None, "last_date": str(d[-1]) if d is not None and d.size else None, "configs": len(last), "days": m.get("days"),
                    "primary_net": r_(val(q)) if q else None, "primary_excess": r_(m.get("excess")), "unit": ("bp per traded day" if "sessions" in m else (q["unit"] or "").replace("bp of capital per day", "bp of capital a day, idle days count as 0", 1)) if q else None, "p_net": r_(pn), "p_excess": r_(pe), "family_p": r_(fp.get(q["id"])) if q else None, "programme_p": None,
                    "gate_failed": failed_words(g), "stage": stage, "reason": auto, "cause": desk.get("cause") or "", "strongest_objection": lead.get("strongest_objection") or lead.get("objection") or "", "primary_id": q["id"] if q else None, "passing_id": "; ".join(t["id"] for t in winners[:3]) if winners and prim and not passed_all(G[prim["spec_hash"]]) else None, "best_id": best["id"] if best else None, "best_net": r_(val(best)) if best else None, "best_family_p": r_(fp.get(best["id"])) if best else None, "test_cannot_see": outside(m),
                    "own_variations_positive": r_(float(np.mean([(val(t) or 0) > 0 for t in last.values()])), 2) if last else None, "falsifier": p.get("falsifier")})
        if n % 20 == 19: cache_f.write_text(json.dumps(cache))
    vv = val_verdicts()
    for t in shut:
        m = t["metrics"]; z = vv.get((t["family"], t["spec_hash"])) if t["split"] == "val" else None; reg.append({"id": t["id"], "family": t["family"], "kind": t["kind"], "spec": json.dumps(t["spec"], sort_keys=True), "days": m.get("days"), "net": r_(m.get("per_day_traded") if "sessions" in m else m.get("per_day")), "excess": r_(m.get("excess")), "x2": r_(m.get("x2")), "x4": r_(m.get("x4")), "p_net": r_((m.get("net") or {}).get("p")), "p_excess": r_((m.get("exc") or {}).get("p")), "split": SPLITS.get(t["split"], t["split"]), "verdict": "the program stopped with an error" if t["status"] != "ok" else "the validation years once more, does not count" if not own_years(t) else "opened once" if z is None else "passes the unseen years" if z[0] else "fails the unseen years: " + z[2], "unit": t.get("unit"), "time": t["time"]})
    cache_f.write_text(json.dumps(cache)); have = [r for r in fam if r["primary_id"]]; worst = [max(1 if r["p_net"] is None else r["p_net"], 1 if r["p_excess"] is None else r["p_excess"]) for r in have]
    for r, a in zip(have, K.bh(worst) if have else []): r["programme_p"] = r_(float(a))
    for r in fam:
        if not r["strongest_objection"]: r["strongest_objection"] = objection(r)
    live = [r for r in reg if r["split"] == "development" and r["kind"] != "diagnostic" and r["net"] is not None and not r["verdict"].startswith("replaced")]; adj = K.bh([max(1 if r["p_net"] is None else r["p_net"], 1 if r["p_excess"] is None else r["p_excess"]) for r in live]) if live else []
    for r, a in zip(live, adj): r["programme_p"] = r_(float(a))
    order = {s: i for i, s in enumerate(("final", "validated", "consistent", "failed_final", "failed_validation", "replicated", "development_pass", "exploratory", "insufficient_evidence", "rejected"))}; opened_well = mark_opened(results, fam); apply_overrides(results, "families.csv", fam); later = ("validated", "failed_validation", "consistent", "failed_final", "final"); [r.update(dev_stage=r["dev_stage"] if r["stage"] in later else r["stage"]) for r in fam]; opened_well["development_passes"] = sum(r["dev_stage"] in ("development_pass", "replicated") for r in fam); fam.sort(key=lambda r: (order.get(r["stage"], 9), r["family_p"] if isinstance(r["family_p"], float) else 1))
    write_csv(results / "families.csv", fam, ["family", "desk", "market", "horizon", "mechanism", "first_date", "last_date", "configs", "days", "primary_net", "primary_excess", "unit", "p_net", "p_excess", "family_p", "programme_p", "gate_failed", "stage", "dev_stage", "reason", "cause", "strongest_objection", "primary_id", "passing_id", "best_id", "best_net", "best_family_p", "own_variations_positive", "test_cannot_see", "falsifier"] + [c for c in ("name", "rebuilt") if any(r.get(c) for r in fam)])
    write_csv(results / "register.csv", reg, ["id", "family", "kind", "spec", "days", "net", "excess", "x2", "x4", "p_net", "p_excess", "family_p", "programme_p", "split", "verdict", "unit", "time"])
    opened = {s: [r for r in _rows(Path(str(BASE_REG) + "_" + s)) if r["kind"] != "diagnostic" and own_years(r)] for s in ("val", "final")}; real = [t for t in T if t["status"] == "ok" and t["kind"] != "diagnostic"]; iso = lambda x: x.astimezone().strftime("%Y-%m-%d %H:%M") if x else None
    if J["ideas"] < len(P): print(f"NOTE the hand-ins list {J['ideas']} proposals, fewer than the {len(P)} ideas that were registered. ideas_proposed is left open: give the full number through overrides.csv")
    c = {"ideas_proposed": J["ideas"] if J["ideas"] >= len(P) else None, "distinct_mechanisms": None, "families_registered": len(P), "families_evaluated": len({t["family"] for t in real}), "rules_evaluated": len({(t["family"], t["spec_hash"]) for t in real}), "evaluations": len(T), "extra_looks": sum(t["kind"] == "diagnostic" for t in T), "refused_for_future_data": sum(t["status"] == "refused_lookahead" for t in T), "stopped_with_an_error": sum(t["status"] == "failed" for t in T),
         "observations": int(sum((t["metrics"].get("sessions") or t["metrics"].get("days_total") or 0) for t in T if t["status"] == "ok")), "register_unbroken": unbroken(BASE_REG), "rules_opened_on_validation": len(opened["val"]), "rules_opened_on_final": len(opened["final"]),
         "workers_launched": J["launched"], "workers_finished": J["finished"], "workers_failed": J["failed"], "workers_stopped": J["stopped"], "workers_still_running_at_export": J["running"], "workers_peak_at_once": J["peak"],
         "start_time": iso(min([a for a, _ in J["spans"]], default=None)), "end_time": None, "exported_at": datetime.now().strftime("%Y-%m-%d %H:%M"), "allowance_seen": None, "v13_configurations": 18944, "v13_families": 168, **opened_well}
    for o in overrides(results, "counts.json"):
        v = o["value"].strip()
        try: v = json.loads(v)
        except ValueError: pass
        c[o["column"].strip()] = v
    write_json(results / "counts.json", c); print("journal record types:", dict(J["types"])); print("stages:", dict(Counter(r["stage"] for r in fam)))
    empty = [k for k, v in c.items() if v is None]
    if empty: print("counts.json has no value for:", ", ".join(empty), "(fill them through overrides.csv)")


def objection(r):
    """One sentence, built from the main rule's own figures; the lead may replace it."""
    n, f, pn, pe = r["primary_net"], r["family_p"], r["p_net"], r["p_excess"]
    if not r["primary_id"]: return "There is no result to judge."
    if n is not None and n <= 0: return "The main rule does not make money after costs."
    if pn is None: return "Too few days to tell skill from luck."
    if pn >= .05: return f"A rule with no edge would look this good about {round(100 * pn)} times in 100."
    if pe is not None and pe >= .05: return "It earns no more than its matched baseline, within the noise."
    if f is not None and f >= .05: return "Several variations were tried; counting them, the result could be luck."
    if r["programme_p"] is not None and r["programme_p"] >= .05: return "Counting every family tried tonight, a result this good was to be expected by luck."
    return "It has been seen on development years only."


def _rows(reg, name="trials.jsonl"):
    f = reg / name; b = f.read_bytes() if f.exists() else b""; return [json.loads(x) for x in b[:b.rfind(b"\n") + 1].splitlines()]


def unbroken(reg):
    """Every line of the register carries a fingerprint of the line before it. True when no line was changed, removed or added later."""
    for name in ("prereg.jsonl", "trials.jsonl"):
        f = reg / name; b = f.read_bytes() if f.exists() else b""; prev = "0" * 16
        for n, x in enumerate(b[:b.rfind(b"\n") + 1].splitlines(), 1):
            r = json.loads(x)
            if r.get("prev") != prev or r.get("seq") != n: print(f"PROBLEM {f}: line {n} does not follow from the line before it"); return False
            prev = hashlib.sha256(x).hexdigest()[:16]
    return True


def half_years(split, r):
    """Mean result of each half year of an opened rule, from its stored daily record."""
    import numpy as np
    z = np.load(Path(str(BASE_REG) + "_" + split) / "vec" / f"{r['id']}.npz"); d = z["dates"].astype("datetime64[D]").astype("datetime64[M]").astype(int); k = d // 6; n = np.nan_to_num(z["net"]); return [float(n[k == h].mean()) for h in np.unique(k)]


def val_verdicts():
    """The evaluator's register of opened years against the validation gates: {(family, spec_hash): (passed, joint p after correction, words)}."""
    rs = [r for r in _rows(Path(str(BASE_REG) + "_val")) if r["kind"] != "diagnostic"]; ps = []
    for r in rs: m = r["metrics"]; ps.append(max([1.0 if (m.get(k) or {}).get("p") is None else m[k]["p"] for k in ("net", "exc")]))
    o = sorted(range(len(ps)), key=lambda i: ps[i]); q = [0.0] * len(ps); run = 1.0
    for rank in range(len(o), 0, -1): i = o[rank - 1]; run = min(run, ps[i] * len(ps) / rank); q[i] = run
    out = {}; pre = {p["family"]: str(p.get("data")) for p in _rows(BASE_REG, "prereg.jsonl")} if rs else {}
    for r, a in zip(rs, q):
        m = r["metrics"]; bad = []; mean = m.get("per_day_traded") if "sessions" in m else m.get("per_day"); y = [v[1] for v in (m.get("by_year") or {}).values() if v and v[0] and v[1] is not None]
        if r["status"] != "ok": bad.append("the program stopped with an error")
        else:
            if "sessions" in m and (m.get("trades") or 0) < 50: bad.append("fewer than 50 trades")
            if not pos(mean): bad.append("lost money on the unseen years")
            if not pos(m.get("excess")): bad.append("did not beat its matched baseline on the unseen years")
            if not a < .05: bad.append("not distinguishable from luck on the unseen years")
            if re.search("chains|opt_1m", pre.get(r["family"], "")):
                y = half_years("val", r)
                if sum(v > 0 for v in y) * 4 < 3 * len(y): bad.append("fewer than three of four half years positive")
                if "opt_1m" in pre[r["family"]]: bad.append(GATE_WORDS["quotes"])
            elif y and sum(v > 0 for v in y) * 3 < 2 * len(y): bad.append("fewer than two of three years positive")
        out[(r["family"], r["spec_hash"])] = (not bad, a, "; ".join(bad))
    return out


def mark_opened(results, fam):
    v, jn = val_verdicts(), joined()
    for r in fam:
        r["dev_stage"] = r["stage"]; hit = [z for (f, _), z in v.items() if f == r["family"]]
        if hit: r["stage"] = "validated" if any(h[0] for h in hit) else "failed_validation"
        if hit and not any(h[0] for h in hit): r["reason"] = "Opened once on the unseen years: " + hit[0][2] + "."
        elif hit: r["reason"] = "Opened once on the unseen years, and passed every gate there."


        j = [z for (a, _), z in jn.items() if a == r["family"]]
        if any(z["confirmed"] for z in j): r["stage"] = "final"; r["reason"] = "It made money in the final years too, and luck does not explain all unseen years together."
        elif j and r["stage"] == "validated": r["stage"] = "failed_final"; r["reason"] = "It passed the unseen years, but the final years did not confirm it."
    return {"validated": len({a for (a, _), z in v.items() if z[0]}), "final": len({a for (a, _), z in jn.items() if z["confirmed"]})} if jn else {}


def joined():
    """The evaluator's answer for rules opened on both blocks of unseen years: {(family, spec_hash): figures}. A rule without final years of its own is left out."""
    f = Path(str(BASE_REG) + "_final") / "joined.json"; own = {(r["family"], r["spec_hash"]) for r in _rows(f.parent) if r["status"] == "ok" and own_years(r)}; return {k: z for x, z in json.loads(f.read_text()).items() if (k := tuple(x.rsplit("/", 1))) in own} if f.exists() else {}


# ------------------------------------------------------------------------------------------------ the two main tests of PROTOCOL.md's addendum
def slates(): return [Path(os.environ["V15_SLATE"])] if os.environ.get("V15_SLATE") else [*sorted(W.glob("slate*.json")), *sorted(FROZEN.glob("slate*.json")), *sorted((HERE.parent / "results").glob("slate*.json"))]


def main_tests(results):
    """main_tests.json and basket/{days,members}.csv: the evaluator's stored answers for the unseen years, and beside them the same figures for the development years, worked out by the same program."""
    s = next((x for x in reversed(slates()) if json.loads(x.read_text()).get("primary")), None)
    if s is None: print(f"no main tests: no slate*.json that names them in {W}, {FROZEN} or the results folder (another place: --slate FILE)"); return
    SCRATCH.mkdir(parents=True, exist_ok=True); out = SCRATCH / "main_tests.json"; out.unlink(missing_ok=True); r = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve()), "--child", "main", "--lead", str(s), "--out", str(out)], env=child_env("dev")); dev = json.loads(out.read_text()) if not r.returncode and out.exists() else {}
    if not dev: print("PROBLEM main tests: the development years could not be worked out, see above")
    q = json.loads(s.read_text())["primary"]; f = Path(str(BASE_REG) + "_val") / "primary.json"; val = json.loads(f.read_text()) if f.exists() else {}; g2 = f.with_name("second_val.json"); two = ((json.loads(g2.read_text()).get("primary") or {}).get("second") or {}) if g2.exists() else {}; o = {}; state = lambda z: "not_opened" if not z else "passed" if z.get("passes") else "failed"
    def basket(z):
        n, e, w, p = z.get("net") or {}, z.get("excess") or {}, z.get("window") or [None, None], z.get("path") or {}; ci = n.get("ci") or [None, None]
        return {"first": w[0], "last": w[1], "days": z.get("days"), "net": r_(n.get("mean")), "ci_low": r_(ci[0]), "ci_high": r_(ci[1]), "excess": r_(e.get("mean")), "p_net": r_(n.get("p")), "p_excess": r_(e.get("p")), "p_holm": r_(z.get("p_holm")), "sharpe_net": r_(z.get("sharpe_net"), 2), "sharpe_excess": r_(z.get("sharpe_excess"), 2), "max_drawdown": r_(None if p.get("maxdd") is None else p["maxdd"] / 100, 2)}
    def split_(z): ci = z.get("ci95") or [None, None]; return {**{k: r_(z.get(k)) for k in ("with_gap", "rest", "difference")}, "ci_low": r_(ci[0]), "ci_high": r_(ci[1]), "trades_with": z.get("trades_with"), "trades_rest": z.get("trades_rest"), "p": r_(z.get("p")), "p_holm": r_(z.get("p_holm")), "why": z.get("why")}
    both = lambda z, k: state(z) if not z or not two.get(k) or state(z) == state(two[k]) else "split"      # PROTOCOL.md: a verdict needs both programs
    if "basket" in q:
        d, z = dev.get("basket") or {}, val.get("basket") or {}; o["basket"] = {"status": both(z, "basket"), "members": z.get("members") or len(d.get("members") or []) or None, "missing_members": ", ".join(z.get("missing_members") or []) or None, **{k: basket(x) for k, x in (("development", d.get("development")), ("validation", z), ("second", two.get("basket"))) if x}}
        if d.get("days"): write_csv(results / "basket" / "days.csv", [dict(zip(("date", "split", "net", "bench", "excess"), x), eligible=1, traded=int(x[2] != 0)) for x in d["days"]], ["date", "split", "eligible", "traded", "net", "bench", "excess"])
        if d.get("members"):
            fo = {x["dir"]: x["folder"] for x in frozen()}; names = {x["family"]: x.get("name") for x in csv.DictReader(open(results / "families.csv", newline=""))} if (results / "families.csv").exists() else {}; seen = {x["spec_hash"]: x for x in _rows(Path(str(BASE_REG) + "_val")) if x["status"] == "ok"}
            for x in d["members"]: x["folder"] = fo.get(x.pop("dir") or ""); x["name"] = (names.get(x["family"]) or str(x["family"] or x["id"]).replace("_", " ").replace("-", " ")) + (f", version {x['folder'].rsplit('__', 1)[1]}" if x["folder"] and x["folder"] != x["family"] else ""); x["val_net"] = r_(((seen.get(x.pop("hash")) or {}).get("metrics", {}).get("net") or {}).get("mean"))
            write_csv(results / "basket" / "members.csv", d["members"], ["family", "name", "folder", "weight", "dev_net", "val_net", "id"])
    if "gap_split" in q:
        d, z = dev.get("gap_split") or {}, val.get("gap_split") or {}; o["gap_split"] = {"status": both(z, "gap_split"), **{k: split_(x) for k, x in (("development", d.get("development")), ("validation", z), ("second", two.get("gap_split"))) if x}, "by_year": [{"year": y, "split": sp, "with_gap": r_(a), "rest": r_(b)} for sp, x in (("development", d.get("development") or {}), ("validation", z)) for y, (a, b) in (x.get("by_year") or {}).items()]}
    for x in overrides(results, "main_tests.json"):
        at = o; *path, last = x["column"].strip().split("/")
        for k in path: at = at.setdefault(k, {})
        at[last] = x["value"]
    write_json(results / "main_tests.json", o); print("main tests:", {k: z["status"] for k, z in o.items()})


def child_main(slate, out):
    """The two main tests on the development years: the evaluator's own program on the stored daily records. No price is read. The basket ends with 2021, although option rules may search in 2022: 2022 is its first unseen year."""
    import numpy as np, v15kit as K, opening
    s = json.loads(Path(slate).read_text()); q = s["primary"]; last = {r["spec_hash"]: r for r in K.rows() if r["split"] == "dev" and r["status"] == "ok" and r["kind"] != "diagnostic"}; o = {}; where = {K.spec_hash(r["spec"]): Path(r["file"]).parent.name for r in s["rules"]}
    def full(h):
        if h not in last: return None
        d, n, e, t = K.load_vec(last[h]); return {**last[h], "dates": d, "net": n, "exc": e, "traded": t}
    day = lambda d, n, e, sp: [[str(a), sp, round(float(x), 5), round(float(x) - float(y), 5), round(float(y), 5)] for a, x, y in zip(d, n, e)]
    if "basket" in q:
        spec = json.loads(Path(q["basket"]["spec"]).read_text()); hs = {m["id"]: m["id"].split("-")[1] for m in spec["members"]}; res, days = None, []
        try: res, (d, n, e, _) = opening.basket(K, s, {h: z for h in hs.values() if (z := full(h))}, *K.window()); days = day(d, n, e, "development")
        except Exception as x: print(f"PROBLEM the basket on the development years: {type(x).__name__}: {x}. Only its unseen years are shown")
        z = Path(str(BASE_REG) + "_val") / "basket.npz"; w = spec.get("weights"); w = w if isinstance(w, dict) else {}
        if z.exists(): v = np.load(z); days += day(v["dates"].astype("datetime64[D]"), v["net"], v["excess"], "validation")
        o["basket"] = {"development": res, "days": days, "members": [{"id": m["id"], "hash": hs[m["id"]], "dir": where.get(hs[m["id"]]), "family": m.get("family") or (last.get(hs[m["id"]]) or {}).get("family"), "weight": next((r_(x, 4) for x in (m.get("weight"), m.get("w"), m.get("scale"), w.get(m["id"])) if isinstance(x, (int, float))), None), "dev_net": r_((((last.get(hs[m["id"]]) or {}).get("metrics") or {}).get("net") or {}).get("mean"))} for m in spec["members"]]}
    if "gap_split" in q:
        try: o["gap_split"] = {"development": opening.gap_split(K, full(q["gap_split"]["a"]), full(q["gap_split"]["b"]))}
        except Exception as x: print(f"PROBLEM the gap split on the development years: {type(x).__name__}: {x}. Only its unseen years are shown")
    Path(out).write_text(json.dumps(o, default=lambda v: v.item() if hasattr(v, "item") else str(v)))


# ------------------------------------------------------------------------------------------------ candidates: one child process per split, because the kit fixes its split at import
def frozen():
    out = []; order = {}; named = {}
    for s in slates():
        for i, r in enumerate(json.loads(s.read_text()).get("rules", [])): order.setdefault(Path(r["file"]).parent.name, i); named.setdefault(Path(r["file"]).parent.name, Path(r["file"]).name)      # a frozen folder holds helpers and older versions too: the slate says which file is the rule; a second rule from the same folder is its control
    for d in sorted(FROZEN.glob("*__*")):
        tail = d.name.rsplit("__", 1)[1]; fs = sorted(d.glob("lead_*.py")) or sorted(d.glob("*.py")); hit = [d / named[d.name]] if d.name in named else [f for f in fs if hashlib.sha256(f.read_bytes()).hexdigest().startswith(tail)] or fs[:1]
        if hit: out.append({"family": d.name.rsplit("__", 1)[0], "dir": d.name, "file": str(hit[0]), "rank": order.get(d.name, 999)})
    out.sort(key=lambda r: (r["rank"], r["dir"])); seen = Counter()
    for r in out: seen[r["family"]] += 1; r["folder"] = r["family"] if seen[r["family"]] == 1 else f"{r['family']}__{seen[r['family']]}"
    return out


def child_env(split):
    e = {**os.environ, "V15_SPLIT": split, "V15_REG": str(BASE_REG) + ("" if split == "dev" else "_" + split)}
    if split != "dev": e["V15_OFFICER"] = "1"; e.update({"V15_ROOT": os.environ["V15_ROOT_VAL"]} if "V15_ROOT_VAL" in os.environ else {})
    return e


def candidates(results, only=None):
    fr = [f for f in frozen() if not only or f["family"] == only]
    if not fr: print(f"no frozen rules in {FROZEN}"); return
    SCRATCH.mkdir(parents=True, exist_ok=True); parts = {f["dir"]: {} for f in fr}
    for split in [x for s in SPLITS for x in ((s, "found") if s == "dev" else (s,))]:
        opened = FOUND if split == "found" else {r["family"] for r in _rows(Path(str(BASE_REG) + ("" if split == "dev" else "_" + split)))}; todo = [f for f in fr if f["family"] in opened]
        for f in todo:
            out = SCRATCH / f"{f['dir']}__{split}.json"; out.unlink(missing_ok=True); r = subprocess.run([sys.executable, "-I", str(Path(__file__).resolve()), "--child", split, "--lead", f["file"], "--out", str(out)], env=child_env("dev" if split == "found" else split))
            if r.returncode or not out.exists(): print(f"PROBLEM {f['family']} {split}: the frozen rule could not be replayed, see above")
            else:
                new = json.loads(out.read_text()); seen = {x[0] for s in parts[f["dir"]].values() for x in s["days"]}
                if any(x[0] in seen for x in new["days"]): print(f"PROBLEM {f['family']} {split}: the years stored under this name were already shown under an earlier one. The evaluator has no separate {split} data for this rule; the figures are left out")
                else: parts[f["dir"]][split] = new
    vv = val_verdicts(); fams = {r["family"]: r for r in csv.DictReader(open(results / "families.csv", newline=""))} if (results / "families.csv").exists() else {}; slate = []
    for rank, f in enumerate(fr, 1):
        ps = parts[f["dir"]]
        if ps: slate.append(assemble(results, f, ps, rank, vv, fams.get(f["family"], {})))
    if slate and not only:
        cautious = lambda r: next((float(r[k]) for k in ("val_excess_low", "dev_excess_low") if r.get(k) not in (None, "")), -1e9)
        slate.sort(key=lambda r: -cautious(r))      # the order of the list: the lowest likely gain over the baseline in the unseen years
        for i, r in enumerate(slate, 1): r["rank"] = i
        second(results, slate)
        apply_overrides(results, "slate.csv", slate, key="folder"); cols = ["rank", "family", "folder", "name", "rule", "trial_ids", "status", "unit"] + [c for p in SPLITS for c in [f"{p}_{k}" for k in SLATE_KEYS] + {"dev": ["dev_family_p", "dev_programme_p"], "val": ["val_programme_p"], "final": ["final_joined_p"]}.get(p, [])] + ["gates_passed", "gates_failed", "test_cannot_see"] + ["rebuilt"] + ["strongest_objection"]; write_csv(results / "slate.csv", slate, cols)


FOUND = {"band_gap_aligned"}      # its development figure in the register is 2011-2015 on index quotes; the split itself was found on QQQ 2016-2021. Those years are shown, labelled, and are no evidence
LABEL = {**SPLITS, "found": "found"}


def second(results, slate):
    """second.csv: every opened rule worked out by a second program that was written from the words of the rule. The figures are the ones both programs printed on the evening of the opening."""
    rows = []
    for sp, name in (("val", "validation"), ("final", "final")):
        f = Path(str(BASE_REG) + "_" + sp) / f"second_{sp}.json"
        if not f.exists(): print(f"NOTE no second programs for {name}: {f.name} is missing"); continue
        got = json.loads(f.read_text())["pairs"]
        for r in [*slate, {"family": "band_gap_rest", "folder": "", "name": "The control: all other breaks of the noise band"}]:
            z = got.get(r["family"]) or {}
            if z.get("status") != "ok": continue
            (a, b), (c, d) = z["net"], z["excess"]; ok = z["verdict"] == "agree"
            rows.append({"family": r["family"], "folder": r["folder"], "name": r["name"], "split": name, "net_first": r_(a), "net_second": r_(b), "excess_first": r_(c), "excess_second": r_(d), "p_excess_first": r_(z["p_excess"][0]), "p_excess_second": r_(z["p_excess"][1]), "correlation": r_(z["correlation"], 4), "days": z["days_compared"], "days_held_first": z["held_days"][0], "days_held_second": z["held_days"][1], "verdict": "the same" if ok else "not close enough: " + "; ".join(z["why"])})
            if name == "validation" and r["folder"]: r["rebuilt"] = f"{'yes' if ok else 'no'}: {b:+.2f} bp a day in the unseen years, the first program {a:+.2f}; the days run alike to {z['correlation']:.3f} (1 = the same)"
    write_csv(results / "second.csv", rows, ["family", "folder", "name", "split", "net_first", "net_second", "excess_first", "excess_second", "p_excess_first", "p_excess_second", "correlation", "days", "days_held_first", "days_held_second", "verdict"]); print(f"second programs: {len(rows)} comparisons, {sum(r['verdict'] == 'the same' for r in rows)} the same")


SLATE_KEYS = ("x1", "x2", "x4", "per_trade", "per_day", "per_risk", "trades", "days", "ci_low", "ci_high", "p", "excess", "excess_day", "excess_low", "excess_high", "p_excess")


def evaluator_pack(m, K):
    """The data a one-day rule trades on, chosen by the evaluator's own function so that the two can never differ."""
    import evaluator
    return evaluator.pack_of(m, K) if hasattr(evaluator, "pack_of") else m.pack() if hasattr(m, "pack") else K.load_intraday()


def child(split, lead, out):
    """Runs one frozen rule on one split that is already open and writes days, trades, metrics and four examples."""
    import numpy as np, v15kit as K
    sp = importlib.util.spec_from_file_location("lead_" + hashlib.sha256(lead.encode()).hexdigest()[:8], lead); m = importlib.util.module_from_spec(sp); sys.path.insert(0, str(Path(lead).parent)); sp.loader.exec_module(m)
    if split == "found": return found_years(np, K, m, out)
    h = K.spec_hash(m.SPEC); rows = [r for r in K.rows() if r["family"] == m.FAMILY and r["spec_hash"] == h and r["status"] == "ok" and r["split"] == split and r["kind"] != "diagnostic"]
    if not rows: sys.exit(f"{m.FAMILY}: no stored evaluation of this exact rule on {split}; nothing is shown")
    row = rows[-1]; vd, vn, ve, vt = K.load_vec(row); o = {"id": row["id"], "family": m.FAMILY, "spec": m.SPEC, "says": (m.__doc__ or "").strip(), "kind": m.KIND, "metrics": row["metrics"], "unit": row["unit"], "split": split}; f = lambda v: None if v is None or not np.isfinite(v) else round(float(v), 5)
    if m.KIND == "intraday":
        pack = old_quotes(lead) if m.FAMILY in FOUND and split == "dev" else evaluator_pack(m, K); el = pack.eligible(); t = m.fn(pack, m.SPEC); t = K.take(t, el[t["s"]]); r = K.simulate(pack, t); net, gross = K.by_session(pack, t, r["net"]), K.by_session(pack, t, r["gross"]); long24 = pack[str(next(iter(pack.sym)))].B.shape[2] == 1380
        pos_ = {x: i for i, x in enumerate(vd.astype(int).tolist())}; days = []
        for s in np.flatnonzero((pack.dates >= vd[0]) & (pack.dates <= vd[-1])):
            i = pos_.get(int(pack.dates[s].astype(int)))
            if i is None: days.append([str(pack.dates[s]), 0, 0, None, None, None, None, None]); continue
            tr = bool(vt[i]); n, e = f(vn[i]) if tr else None, f(ve[i]); b = None if e is None else round((n or 0) - e, 5); days.append([str(pack.dates[s]), 1, int(tr), f(gross[s]) if tr else None, f(gross[s] - net[s]) if tr else None, n, b, e])
        diff = np.nanmax(np.abs(np.where(vt, vn, 0) - np.nan_to_num(net[[int(np.searchsorted(pack.dates, x)) for x in vd]]))) if vd.size else 0; o["replay_gap"] = float(diff)
        def clock(s, c):
            d = datetime.fromisoformat(str(pack.dates[s])) + (timedelta(hours=-6, minutes=int(c)) if long24 else timedelta(hours=9, minutes=30 + int(c))); return d.strftime("%Y-%m-%d"), d.strftime("%H:%M")
        trades = []
        for i in np.flatnonzero(r["clean"]):
            s, a, z = int(t["s"][i]), int(r["fill"][i]), int(r["xm"][i]) + (1 if r["why"][i] == 4 else 0); (d0, t0), (d1, t1) = clock(s, a), clock(s, z)
            trades.append({"session": str(pack.dates[s]), "instrument": str(t["sym"][i]), "side": "long" if t["side"][i] > 0 else "short", "size": f(t["w"][i]), "entry_date": d0, "entry_time": t0, "entry_price": f(r["epx"][i]), "exit_date": d1, "exit_time": t1, "exit_price": f(r["xpx"][i]), "exit_reason": {1: "stop", 2: "target", 3: "clock", 4: "close"}[int(r["why"][i])], "gross": f(r["gross"][i]), "cost": f(r["gross"][i] - r["net"][i]), "net": f(r["net"][i]), "s": s, "a": a, "z": z})
        o["examples"] = examples_intraday(np, pack, t, r, trades, net, el, clock, long24)
        for q in trades: [q.pop(k) for k in ("s", "a", "z")]
        if split == "dev" and "ok24" in pack.meta: o["extra"] = [with_halts(np, K, m, pack, net[el])]
    else:
        q = m.run(m.SPEC); d = np.asarray(q["dates"], "datetime64[D]"); lo, hi = K.window(q.get("data")); k = (d >= np.datetime64(lo)) & (d <= np.datetime64(hi)); d = d[k]; g = lambda n_: None if q.get(n_) is None else np.asarray(q[n_], float)[k]
        net, gross, bench = g("net"), g("gross"), g("bench"); o["replay_gap"] = float(np.nanmax(np.abs(np.nan_to_num(net) - np.nan_to_num(vn)))) if net.size == vn.size else None; days = []
        for i in range(vd.size): days.append([str(vd[i]), 1, int(vt[i]), f(gross[i]) if gross is not None else None, f(gross[i] - net[i]) if gross is not None else None, f(vn[i]), f(bench[i]) if bench is not None else None, f(ve[i])])
        trades = [norm_trade(x) for x in q.get("trades") or []]; trades = [x for x in trades if not x.get("exit_date") or lo <= x["exit_date"][:10] <= hi]; to_bp(m.FAMILY, split, trades, days); o["examples"] = examples_daily(np, K, trades, days)
    o["days"], o["trades"] = days, trades; Path(out).write_text(json.dumps(o, default=lambda v: v.item() if hasattr(v, "item") else str(v)))
    if o["replay_gap"] is None or o["replay_gap"] > 1e-3: print(f"PROBLEM {m.FAMILY} {split}: the replay differs from the register by {o['replay_gap']} bp on some day. The page shows the register's figures.")
    print(f"{m.FAMILY} {split}: {len(days)} days, {len(trades)} trades, largest difference from the register {o['replay_gap']}")


def old_quotes(lead):
    """The index quotes of 2011-2015 on which the split was registered and tested, from the desk's own loader in the frozen folder."""
    import bg
    return bg.cash_pack(*bg.NEW)


def found_years(np, K, m, out):
    """The same frozen rule on QQQ 2016-2021. The figures are not in the register under this rule: these are the years in which the split was found."""
    pack = K.load_intraday(); el = pack.eligible(); t = K.take(m.fn(pack, m.SPEC), el[m.fn(pack, m.SPEC)["s"]]); r = K.simulate(pack, t); net, gross, exc = (K.by_session(pack, t, v) for v in (r["net"], r["gross"], K.drift_excess(pack, t, r))); f = lambda v: None if v is None or not np.isfinite(v) else round(float(v), 5)
    mean = lambda v: float(np.nanmean(K.by_session(pack, t, v)[el])); M = {"per_day_traded": mean(r["net"]), "gross": mean(r["gross"]), "x2": mean(K.simulate(pack, t, 2.0)["net"]), "x4": mean(K.simulate(pack, t, 4.0)["net"]), "delay1": mean(K.simulate(pack, t, delay=1)["net"]), "delay2": mean(K.simulate(pack, t, delay=2)["net"]), "trades": int(r["clean"].sum()), "days": int(np.isfinite(net[el]).sum()), "excess": float(np.nanmean(exc[el])), "sessions": int(el.sum())}
    days = [[str(pack.dates[s]), 1, int(np.isfinite(net[s])), f(gross[s]), f(gross[s] - net[s]), f(net[s]), None if not np.isfinite(net[s]) else f(net[s] - exc[s]), f(exc[s])] for s in np.flatnonzero(el)]; trades = []
    at = lambda s, c: f"{(570 + int(c)) // 60:02d}:{(570 + int(c)) % 60:02d}"
    for i in np.flatnonzero(r["clean"]):
        s = int(t["s"][i]); d = str(pack.dates[s]); trades.append({"session": d, "instrument": str(t["sym"][i]), "side": "long" if t["side"][i] > 0 else "short", "size": f(t["w"][i]), "entry_date": d, "entry_time": at(s, r["fill"][i]), "entry_price": f(r["epx"][i]), "exit_date": d, "exit_time": at(s, int(r["xm"][i]) + (1 if r["why"][i] == 4 else 0)), "exit_price": f(r["xpx"][i]), "exit_reason": {1: "stop", 2: "target", 3: "clock", 4: "close"}[int(r["why"][i])], "gross": f(r["gross"][i]), "cost": f(r["gross"][i] - r["net"][i]), "net": f(r["net"][i])})
    Path(out).write_text(json.dumps({"id": "not in the register", "family": m.FAMILY, "spec": m.SPEC, "says": (m.__doc__ or "").strip(), "kind": m.KIND, "metrics": M, "unit": "bp", "split": "found", "days": days, "trades": trades, "examples": [], "replay_gap": 0.0, "extra": [{"check": "QQQ 2016 to 2021, the years in which the split was found", "result": f"{M['per_day_traded']:+.2f} bp a trade after costs, {M['trades']} trades", "note": "Shown for completeness. A rule always looks good in the years it was found in."}]}, default=lambda v: v.item() if hasattr(v, "item") else str(v)))
    print(f"{m.FAMILY} found years: {len(days)} days, {len(trades)} trades, {M['per_day_traded']:.4f} bp a trade")


def with_halts(np, K, m, pack, without):
    """The outage filter of the 24-hour data is known only after the close, and it drops five sessions of March 2020 on which trading was halted. The same rule with them in."""
    five = np.array(["2020-03-09", "2020-03-13", "2020-03-16", "2020-03-17", "2020-03-18"], "datetime64[D]"); add = np.isin(pack.dates, five); old = pack.eligible(); pack.meta = {**pack.meta, **{k: np.asarray(pack.meta[k])[:pack.S] | add for k in ("ok24", "ok_es") if k in pack.meta}}; el = pack.eligible(); t = m.fn(pack, m.SPEC); t = K.take(t, el[t["s"]]); net = K.by_session(pack, t, K.simulate(pack, t)["net"]); new = net[add & el & ~old]; got = new[np.isfinite(new)]; mean = lambda v: float(np.nanmean(v)) if np.isfinite(v).any() else 0.0
    sg = lambda v, k: f"{v:+.{k}f}".replace("-", "\u2212")
    return {"check": "With the five halted sessions of March 2020 left in", "result": f"{sg(mean(net[el]), 2)} bp a traded day; {sg(mean(without), 2)} without them", "note": f"9, 13, 16, 17 and 18 March 2020. The rule traded on {got.size} of them, together {sg(got.sum(), 1)} bp. The filter that drops them is known only after the close, so a trader could not have used it."}


NAMES = {"entry_date": ("entry_date", "open_date", "opened", "open_time", "entry_time", "open"), "entry_time": ("entry_time", "open_time"), "exit_date": ("exit_date", "close_date", "closed", "close_time", "exit_time", "close"), "exit_time": ("exit_time", "close_time"), "instrument": ("instrument", "symbol", "sym", "asset"), "side": ("side", "direction"), "size": ("size", "weight", "w", "qty", "contracts"),
         "entry_price": ("entry_price", "entry", "open_price", "epx"), "exit_price": ("exit_price", "exit", "close_price", "xpx"), "cost": ("cost", "costs"), "net": ("net", "net_bp", "pnl"), "gross": ("gross", "gross_bp"), "exit_reason": ("exit_reason", "why", "reason")}


def norm_trade(x):
    """A series rule hands over its trades as dicts whose keys may be spelled in several ways."""
    low = {re.sub(r"\W+", "_", str(k).lower()): v for k, v in x.items()}; o = {k: next((low[a] for a in al if low.get(a) is not None), None) for k, al in NAMES.items()}
    for k in ("entry", "exit"):
        d, t = str(o[k + "_date"] or ""), str(o[k + "_time"] or ""); m = re.search(r"(\d{4}-\d\d-\d\d)(?:[T ](\d\d:\d\d))?", d) or re.search(r"(\d{4}-\d\d-\d\d)(?:[T ](\d\d:\d\d))?", t); c = re.search(r"\b(\d\d:\d\d)", t); o[k + "_date"] = m.group(1) if m else None; o[k + "_time"] = c.group(1) if c else (m.group(2) if m else None)
    if isinstance(o["side"], (int, float)): o["side"] = "long" if o["side"] > 0 else "short"
    o["session"] = o["exit_date"] or o["entry_date"]; return o


MANY_AT_ONCE = {"coins_relative_strength"}      # up to fifteen positions side by side: one trade's result cannot be compared with the account's days. The author books it in bp of the whole account


def to_bp(family, split, trades, days):
    """A rule that holds for days hands over its trades in whatever unit its author chose; the daily record is in bp. The two are compared trade by trade: per cent and fractions are converted, and
    trade results in any other unit (dollars, points) are kept as given but not used."""
    if family in MANY_AT_ONCE: return
    net = {x[0]: x[5] or 0.0 for x in days}; ds = sorted(net); r = []
    for q in trades:
        a, b, v = q.get("entry_date"), q.get("exit_date"), q.get("net")
        if a and b and isinstance(v, (int, float)) and v:
            s = sum(net[d] for d in ds[bisect.bisect_left(ds, a) if a == b else bisect.bisect_right(ds, a):bisect.bisect_right(ds, b)])
            if s: r.append(abs(s / v))
    if not any(q.get("net") is not None for q in trades): return
    if len(r) < 5: print(f"NOTE {family} {split}: too few dated trades to check the unit of the trade results; bp is assumed"); return
    m = sorted(r)[len(r) // 2]; k = 1 if .02 <= m < 8 else 100 if 8 <= m < 800 else 10_000 if 800 <= m < 80_000 else None
    if k == 1: return
    print(f"NOTE {family} {split}: the daily record is {m:.4g} times the trade results. " + (f"They are read as {'per cent' if k == 100 else 'fractions'} and converted to bp." if k else "Their unit is unknown: they are kept in the column net_as_given and not used."))
    for q in trades:
        q["net_as_given"] = q.get("net")
        for c in ("net", "gross", "cost"): q[c] = None if k is None or not isinstance(q.get(c), (int, float)) else round(q[c] * k, 5)


def pick(np, vals):
    """Rows of a typical winner, a typical loser and the worst one."""
    v = np.array([np.nan if x is None else x for x in vals], float); out = {}
    if (v > 0).any(): w = np.flatnonzero(v > 0); out["winning"] = int(w[np.argsort(v[w])[len(w) // 2]])
    if (v < 0).any(): w = np.flatnonzero(v < 0); out["losing"] = int(w[np.argsort(v[w])[len(w) // 2]]); out["worst"] = int(np.nanargmin(v))
    return out


TITLE = {"winning": "A typical winning trade", "losing": "A typical losing trade", "worst": "The worst trade", "skipped": "A day the rule stayed out"}


def examples_intraday(np, pack, t, r, trades, net, el, clock, long24):
    ch = pick(np, [q["net"] for q in trades]); out = []; step = 15 if long24 else 5
    def bars(sym, s):
        B = pack[sym].B[:4, s]; res = []
        for a in range(0, B.shape[1], step):
            k = np.flatnonzero(np.isfinite(B[3, a:a + step]))
            if k.size: x = B[:, a:a + step][:, k]; res.append([clock(s, a)[1], round(float(x[0, 0]), 3), round(float(x[1].max()), 3), round(float(x[2].min()), 3), round(float(x[3, -1]), 3)])
        return res
    for kind in ("winning", "losing", "worst"):
        if kind not in ch: continue
        q = trades[ch[kind]]; legs = [x for x in trades if x["session"] == q["session"]]; eve = lambda k: "" if q[k + "_date"] == q["session"] else " the evening before"
        out.append({"kind": kind, "title": TITLE[kind], "date": q["session"], "instrument": q["instrument"], "text": f"{'Bought' if q['side'] == 'long' else 'Sold short'} {q['instrument']} at {q['entry_time']}{eve('entry')} for {q['entry_price']:.2f}, out at {q['exit_time']}{eve('exit')} for {q['exit_price']:.2f} ({ {'stop': 'stop hit', 'target': 'target reached', 'clock': 'time exit', 'close': 'end of session'}[q['exit_reason']]})." + (f" One of {len(legs)} positions that day." if len(legs) > 1 else ""),
                    "net": q["net"], "unit": "bp", "bar_minutes": step, "bars": bars(q["instrument"], q["s"]), "entry": {"time": q["entry_time"], "price": q["entry_price"], "side": q["side"]}, "exit": {"time": q["exit_time"], "price": q["exit_price"], "reason": q["exit_reason"]}})
    idle = np.flatnonzero(el & ~np.isfinite(net)); idle = idle[idle > 60]
    if idle.size:
        s = int(idle[idle.size // 2]); sym = trades[0]["instrument"] if trades else next(iter(pack.sym)); out.append({"kind": "skipped", "title": TITLE["skipped"], "date": str(pack.dates[s]), "instrument": sym, "text": "The entry condition was not met, so nothing was traded.", "net": 0, "unit": "bp", "bar_minutes": step, "bars": bars(sym, s), "entry": None, "exit": None})
    return out


CALLED = {"UST10 par bond from H.15": "a ten-year Treasury (priced from official yields, 100 at the purchase)", "BTC/USD spot": "bitcoin", "BTC/USD": "bitcoin", "ETH/USD": "ether", "ETH and BTC, spot": "ether and bitcoin", "USDJPY": "dollars against yen"}


def called(s): s = str(s or "it"); return CALLED.get(s) or (re.sub(r"(_\w+)?-USD$", "", s).upper() if s.endswith("-USD") else s)


def price(v):
    """103.4, 9.77 or 0.0000081: always enough digits to see something."""
    if isinstance(v, dict): return " and ".join(f"{price(x)} for {CALLED.get(k + '/USD', k)}" for k, x in v.items())
    return "a price that was not recorded" if not isinstance(v, (int, float)) else f"{v:,.2f}" if abs(v) >= 1 else f"{v:.4g}" if abs(v) >= 1e-4 else f"{v:.8f}"


def longdate(s): d = datetime.fromisoformat(str(s)[:10]); return f"{d.day} {d:%B %Y}"


def examples_daily(np, K, trades, days):
    ch = pick(np, [q["net"] for q in trades]); out = []; panel = {}
    try: panel = K.load_daily()
    except Exception as e: print("no daily bars for the examples:", type(e).__name__)
    def bars(sym, a, b):
        if f"{sym}.o" not in panel: return []
        d = panel["dates"]; i, j = int(np.searchsorted(d, np.datetime64(a))), int(np.searchsorted(d, np.datetime64(b))); lo, hi = max(0, i - 15), min(d.size, j + 11); return [[str(d[k])] + [round(float(panel[f"{sym}.{c}"][k]), 3) for c in "ohlc"] for k in range(lo, hi) if all(np.isfinite(panel[f"{sym}.{c}"][k]) for c in "ohlc")]
    for kind in ("winning", "losing", "worst"):
        if kind not in ch: continue
        q = trades[ch[kind]]; out.append({"kind": kind, "title": TITLE[kind], "date": q["entry_date"], "instrument": q["instrument"], "text": f"{'Bought' if q['side'] == 'long' else 'Sold short' if q['side'] == 'short' else 'Opened'} {called(q['instrument'])} on {longdate(q['entry_date'])} at {price(q['entry_price'])}, out on {longdate(q['exit_date'])} at {price(q['exit_price'])}.", "net": q["net"], "unit": "bp", "bars": bars(q["instrument"], q["entry_date"], q["exit_date"] or q["entry_date"]) if q["entry_date"] else [],
                    "entry": {"time": q["entry_date"], "price": q["entry_price"], "side": q["side"]}, "exit": {"time": q["exit_date"], "price": q["exit_price"], "reason": q["exit_reason"]}})
    return out


def run_stats(net, days):
    """Everything about a set of results (one per trade, or one per traded day) and the daily path behind it."""
    v = [x for x in net if x is not None]; up, dn = [x for x in v if x > 0], [x for x in v if x < 0]; tot = sum(v); s = sorted(v, reverse=True); n = len(v); lose = best = 0
    for x in v: lose = lose + 1 if x < 0 else 0; best = max(best, lose)
    share = lambda k: round(100 * sum(s[:k]) / tot, 1) if tot > 0 and n >= k else None; eq = pk = dd = 0.0; under = longest = 0; wk, mo = Counter(), Counter(); worst_day = None
    for d, x in days:
        x = x or 0.0; eq += x; pk = max(pk, eq); dd = max(dd, pk - eq); under = under + 1 if pk - eq > 1e-9 else 0; longest = max(longest, under); y = datetime.fromisoformat(d); wk[y.strftime("%G week %V")] += x; mo[d[:7]] += x; worst_day = (d, x) if worst_day is None or x < worst_day[1] else worst_day
    low = lambda c: {"when": min(c, key=c.get), "net": round(min(c.values()), 2)} if c else None; med = (s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2) if n else None
    return {"results": n, "average": r_(tot / n if n else None), "avg_win": r_(sum(up) / len(up) if up else None), "avg_loss": r_(sum(dn) / len(dn) if dn else None), "median": r_(med), "hit_rate": r_(100 * len(up) / n if n else None, 1), "profit_factor": r_(sum(up) / -sum(dn) if dn else None, 3), "max_drawdown": r_(dd, 2), "max_drawdown_days": longest, "longest_losing_run": best,
            "worst_day": {"when": worst_day[0], "net": round(worst_day[1], 2)} if worst_day else None, "worst_week": low(wk), "worst_month": low(mo), "best_1_share": share(1), "best_3_share": share(3), "best_5_share": share(5), "best_1pct_share": share(max(1, round(.01 * n))), "best_5pct_share": share(max(1, round(.05 * n))), "best_10pct_share": share(max(1, round(.10 * n)))}


def assemble(results, f, ps, rank, vv, fam):
    """Joins the splits of one frozen rule into candidates/<folder>/ and returns its slate row."""
    c = results / "candidates" / f["folder"]; D, Tr, cost, delay, ex, stats = [], [], [], [], [], {}; dev = ps.get("dev") or next(iter(ps.values())); intraday = dev["kind"] == "intraday"
    for sp, p in ps.items():
        L = LABEL[sp]; m = p["metrics"]; D += [dict(zip(("date", "eligible", "traded", "gross", "cost", "net", "bench", "excess"), x), split=L) for x in p["days"]]; Tr += [{"split": L, **q} for q in p["trades"]]; ex += [{**e, "split": L, "title": e["title"] + {"validation": ", unseen years", "final": ", final years"}.get(L, "")} for e in p["examples"]]
        for k, v in ((0, m.get("gross")), (1, m.get("per_day_traded") if intraday else m.get("per_day")), (2, m.get("x2")), (4, m.get("x4"))):
            if v is not None: cost.append({"split": L, "multiple": k, "net": r_(v)})
        if intraday:
            for k, v in ((0, m.get("per_day_traded")), (1, m.get("delay1")), (2, m.get("delay2"))):
                if v is not None: delay.append({"split": L, "delay_minutes": k, "net": r_(v)})
        per_trade = [q["net"] for q in p["trades"] if q.get("net") is not None]; use = [x[5] for x in p["days"] if x[2]] if intraday or not per_trade else per_trade; stats[L] = run_stats(use, [(x[0], x[5]) for x in p["days"] if x[1]])
    days_all = [(x["date"], x["net"]) for x in D if x["eligible"]]; res_all = [x["net"] for x in D if x["traded"]] if intraday or not any(q.get("net") is not None for q in Tr) else [q["net"] for q in Tr if q.get("net") is not None]
    y20 = [x["net"] for x in D if x["traded"] and x["date"][:4] != "2020" and x["net"] is not None]; half = {}
    for x in D:
        if x["traded"] and x["net"] is not None: k = (f"{x['date'][:4]} {'first' if int(x['date'][5:7]) < 7 else 'second'} half", x["split"]); half.setdefault(k, []).append(x["net"])
    stats_out = {"unit": "bp", "one_result_is": "one traded day" if intraday or not Tr else "one trade", "all": run_stats(res_all, days_all), **stats, "without_2020": r_(sum(y20) / len(y20) if y20 else None), "by_half_year": [{"period": k, "split": s, "days": len(v), "net": round(sum(v), 2), "average": round(sum(v) / len(v), 3)} for (k, s), v in sorted(half.items())], "capital_needed": None, "replay_gap": {LABEL[k]: v.get("replay_gap") for k, v in ps.items()}}
    write_csv(c / "days.csv", D, ["date", "split", "eligible", "traded", "gross", "cost", "net", "bench", "excess"]); write_csv(c / "trades.csv", Tr, ["split", "session", "instrument", "side", "size", "entry_date", "entry_time", "entry_price", "exit_date", "exit_time", "exit_price", "exit_reason", "gross", "cost", "net"] + (["net_as_given"] if any("net_as_given" in q for q in Tr) else [])); write_csv(c / "costs.csv", cost, ["split", "multiple", "net"])
    if delay: write_csv(c / "delays.csv", delay, ["split", "delay_minutes", "net"])
    more = [x for p in ps.values() for x in p.get("extra") or []]
    if more and not (c / "extra.csv").exists(): write_csv(c / "extra.csv", more, ["check", "result", "note"])
    if f["family"] == "band_gap_aligned":                      # 2011 to 2015 are a broker's quotes of the index, not the fund
        tc = c / "trades.csv"; rows_ = list(csv.DictReader(open(tc, newline="", encoding="utf-8"))); [q.update(instrument="Nasdaq-100 index, a broker's quotes") for q in rows_ if q["split"] == "development"]; write_csv(tc, rows_, list(rows_[0]))
    nb = [{**x, "parameter": NEAR[(f["family"], str(x["parameter"]), str(x["value"]))], "value": None} if (f["family"], str(x["parameter"]), str(x["value"])) in NEAR else x for x in neighbours(f["family"], dev["spec"]) or []]
    if nb: write_csv(c / "neighbours.csv", nb, ["parameter", "value", "net", "excess", "chosen", "id"])
    write_json(c / "stats.json", stats_out); write_json(c / "examples.json", ex); card = c / "card.json"
    if not card.exists(): write_json(card, {"instrument": ", ".join(sorted({str(q["instrument"]) for q in Tr if q.get("instrument")})) or None, "inputs_and_formula": dev["says"] or None, "threshold": "; ".join(f"{k} = {v}" for k, v in dev["spec"].items()), "costs": "as in the research kit: " + ("0.5 bp a side for SPY and QQQ, 1 bp for IWM, 0.5 bp more on a stop; futures one tick plus $2.25 a side, one more tick on a stop" if intraday else "all legs and costs are inside the daily figures")})
    for h in sorted((results / "by_hand" / f["folder"]).glob("*.*")): (c / h.name).write_bytes(h.read_bytes())      # what a person wrote or corrected goes over what was worked out
    row = {"rank": rank, "family": f["family"], "folder": f["folder"], "name": (fam.get("name") or f["family"].replace("_", " ").replace("-", " ")) + (f", version {f['folder'].rsplit('__', 1)[1]}" if f["folder"] != f["family"] else ""), "rule": dev["says"], "trial_ids": "; ".join(p["id"] for k, p in ps.items() if k != "found"), "unit": "bp per traded day" if intraday else "bp of capital a day"}; g = {}
    T = [r for r in _rows(BASE_REG) if r["family"] == f["family"] and r["status"] == "ok" and r["kind"] != "diagnostic"]; last = {r["spec_hash"]: r for r in T}; me = next((r for r in T if r["id"] == ps["dev"]["id"]), None) if "dev" in ps else None
    seen = next((r for r in csv.DictReader(open(results / "register.csv", newline="")) if me and r["id"] == me["id"]), {}) if (results / "register.csv").exists() else {}; row.update(dev_family_p=seen.get("family_p"), dev_programme_p=seen.get("programme_p"))
    if me: val = lambda t: t["metrics"].get("per_day_traded") if "sessions" in t["metrics"] else t["metrics"].get("per_day"); fp = float(seen["family_p"]) if seen.get("family_p") else None; g = dev_gates(me["metrics"], fp, [val(r) for h, r in last.items() if h != me["spec_hash"] and val(r) is not None], val(me), prints(next((p for p in _rows(BASE_REG, "prereg.jsonl") if p["family"] == f["family"]), {})))
    for sp, p in ps.items():
        m = p["metrics"]; n, e = m.get("net") or {}, m.get("exc") or {}; s = stats[LABEL[sp]]; ci = n.get("ci") or [None, None]; mean = m.get("per_day_traded") if intraday else m.get("per_day"); t = [q["net"] for q in p["trades"] if q.get("net") is not None]
        row.update({f"{sp}_x1": r_(mean), f"{sp}_x2": r_(m.get("x2")), f"{sp}_x4": r_(m.get("x4")), f"{sp}_per_trade": r_(sum(t) / len(t)) if t else None, f"{sp}_per_day": r_(n.get("mean")), f"{sp}_per_risk": r_(s["average"] / -s["avg_loss"], 3) if s["average"] is not None and s["avg_loss"] else None, f"{sp}_trades": m.get("trades") or len(t) or m.get("bets"), f"{sp}_days": m.get("days"), f"{sp}_ci_low": r_(ci[0]), f"{sp}_ci_high": r_(ci[1]), f"{sp}_p": r_(n.get("p")), f"{sp}_excess": r_(m.get("excess")), f"{sp}_excess_day": r_(e.get("mean")), f"{sp}_excess_low": r_((e.get("ci") or [None])[0]), f"{sp}_excess_high": r_((e.get("ci") or [None, None])[1]), f"{sp}_p_excess": r_(e.get("p"))})
    v = next((z for (a, h), z in vv.items() if a == f["family"] and me and h == me["spec_hash"]), None); ok = [GATE_OK[k] for k, x in g.items() if x]; bad = [GATE_WORDS[k] for k, x in g.items() if x is False]
    if v: (ok if v[0] else bad).append("passes the unseen years" if v[0] else v[2]); row["val_programme_p"] = r_(v[1])
    jn = joined().get((f["family"], me["spec_hash"])) if me and "final" in ps else None
    if jn: (ok if jn["confirmed"] else bad).append("confirmed on all unseen years together" if jn["confirmed"] else "not confirmed by the final years"); row["final_joined_p"] = r_(jn.get("p_bh"))
    row.update(test_cannot_see=outside(me["metrics"]) if me else None, rebuilt=fam.get("rebuilt"), status="final" if jn and jn["confirmed"] else "failed_final" if jn and v and v[0] else "validated" if v and v[0] else "failed_validation" if v else "development_pass" if g and passed_all(g) else "exploratory", gates_passed="; ".join(ok), gates_failed="; ".join(bad), strongest_objection=fam.get("strongest_objection") or ""); return row


GATE_OK = {"trades": "enough trades or years", "net": "makes money after costs", "excess": "beats its matched baseline", "p_net": "after costs, unlikely to be luck", "p_excess": "clearly better than its matched baseline", "p_days": "beats random days", "family_p": "holds after counting its own variations", "neighbours": "survives nudged settings", "x2": "still positive if costs double", "years": "at least 60% of years positive", "audit": "proven free of future data", "quotes": "filled at bid and ask"}


def neighbours(family, spec):
    out = []; T = {r["spec_hash"]: r for r in _rows(BASE_REG) if r["family"] == family and r["status"] == "ok" and r["kind"] != "diagnostic"}
    for r in T.values():
        m = r["metrics"]; d = [k for k in sorted(set(spec) | set(r["spec"])) if spec.get(k) != r["spec"].get(k)]; s = lambda v: "none" if v is None else json.dumps(v) if isinstance(v, (list, dict)) else str(v)
        out.append({"parameter": " and ".join(d) if d else "the rule itself", "value": " and ".join(s(r["spec"].get(k)) for k in d) if d else "", "net": r_(m.get("per_day_traded") if "sessions" in m else m.get("per_day")), "excess": r_(m.get("excess")), "chosen": int(not d), "id": r["id"]})
    return sorted(out, key=lambda z: (-z["chosen"], z["parameter"], z["value"]))


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument("--results", default=str(HERE.parent / "results")); a.add_argument("--only", choices=("tables", "candidates")); a.add_argument("--family"); a.add_argument("--slate", help="the frozen slate, when it lies in another folder"); a.add_argument("--child"); a.add_argument("--lead"); a.add_argument("--out"); z = a.parse_args()
    if z.slate: os.environ["V15_SLATE"] = str(Path(z.slate).resolve())
    if z.child == "main": return child_main(z.lead, z.out)
    if z.child: return child(z.child, z.lead, z.out)
    results = Path(z.results); results.mkdir(parents=True, exist_ok=True)
    if z.only != "candidates": tables(results)
    if z.only != "tables": candidates(results, z.family)
    if z.only != "tables" and not z.family: main_tests(results)


if __name__ == "__main__": main()
