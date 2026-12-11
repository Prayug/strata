"""Run one futures plan (V13 F4): load its bars, calculate it twice, and return the record the result store keeps.

Runs in the worker process (`plan/jobs.py` JOBS, hook P2) or inline; reads the store, never writes it. A result whose second
calculation disagrees is `withheld`: it has no `figures`, its values are under `unconfirmed`.
"""
from __future__ import annotations

import time
from dataclasses import asdict

from strata.futures import plan as P
from strata.futures import render as R
from strata.futures import types as T

SHORT_HISTORY_DATES = 60  # under about three months of trade dates a result is a short sample of one market regime, and the notes say so


def _fs(store):
    return P._fs(store)


def _pct(x) -> str:
    return "n/a" if x is None else f"{x:.1f}%"


def _num(x, d: int = 1) -> str:
    return "n/a" if x is None else f"{x:,.{d}f}"


def job(payload: dict, store) -> dict:
    t0 = time.perf_counter()
    node = P.parse(payload["plan"], store)
    fs = _fs(store)
    frame, info, spec = fs.load_plan(node.symbol, node.series, node.bar_minutes, node.period)
    t_load = time.perf_counter() - t0
    first, last = str(frame["trade_date"].min()), str(frame["trade_date"].max())
    quality = _quality(frame, info, spec)
    series = {"provider": info.provider, "id": info.series_id, "res": info.res, "kind": info.kind, "rolls": info.rolls, "contract": info.contract,
              "priced_from": info.priced_from, "fingerprint": info.fingerprint, "limitations": list(info.limitations), "synthetic": info.synthetic,
              "front_from": str(info.front_from) if info.front_from else None, "stored_trade_dates": frame["trade_date"].n_unique()}
    rec: dict = {"kind": "study" if node.kind == "futures_study" else "backtest", "asset_class": "future", "plan": P.plan_json(node), "symbol": node.symbol,
                 "reading": R.sentence(node, info, spec, first, last), "parts": R.parts(node, info, spec, first, last),
                 "assumptions": list(node.assumptions), "conventions": R.conventions(node, info, spec), "series": series, "quality": quality,
                 "period": {"first": first, "last": last}}
    if node.kind == "futures_study":
        _study(rec, node, frame, info, spec, fs)
    else:
        _backtest(rec, node, frame, info, spec, fs)
    rec["seconds"] = {**(rec.get("seconds") or {}), "load": round(t_load, 4), "total": round(time.perf_counter() - t0, 4)}
    return rec


def _quality(frame, info, spec) -> dict:
    try:
        from strata.futures import quality as Q
        rep = Q.report(frame, info, spec)
        return {"warnings": list(rep.get("warnings") or [])[:8], "short_sessions": len(rep.get("short_sessions") or []),
                "weekdays_without_bars": len(rep.get("weekdays_without_bars") or [])}
    except Exception as e:  # the report is advice; a defect in it must not stop a result
        return {"warnings": [f"the data-quality report could not be made: {type(e).__name__}"]}


def _study(rec, node, frame, info, spec, fs) -> None:
    from strata.futures import studies
    other = None
    if node.measure.type == "relationship":
        o = node.measure.other.strip()
        dotted = "." in o or any(c.isdigit() for c in o)
        from strata.futures import specs
        root = specs.parse_series(o)["root"] if dotted else o.upper()
        s = T.Series(id=o, provider=node.measure.other_provider) if dotted else T.Series(provider=node.measure.other_provider)
        of, oi, ospec = fs.load_plan(root, s, node.bar_minutes, node.period)
        other = (of, oi, ospec)
        rec["series"]["other"] = {"provider": oi.provider, "id": oi.series_id, "res": oi.res, "kind": oi.kind, "fingerprint": oi.fingerprint,
                                  "first": str(of["trade_date"].min()), "last": str(of["trade_date"].max())}
    try:
        out = studies.run(frame, info, spec, node, other)
    except Exception as e:
        out = {"status": "withheld", "result": None, "unconfirmed": None, "intervals": {}, "seconds": {},
               "check": {"agree": False, "method": "studies.py and studies_ref.py", "differences": [], "differences_total": 0,
                         "error": f"the calculation failed: {type(e).__name__}: {e}"}}
    rec["check"] = {k: out["check"].get(k) for k in ("agree", "method", "differences", "differences_total", "error") if k in out["check"]}
    rec["seconds"] = out.get("seconds") or {}
    rec["status"] = out["status"]
    a = out.get("result")
    if a is None:
        un = out.get("unconfirmed") or {}
        rec["unconfirmed"] = {"figures": un.get("figures"), "trade_dates": un.get("trade_dates"), "left_out": un.get("left_out")}
        rec["headline"] = "Withheld: the two independent calculations of this study did not agree, so no figure is given."
        rec["notes"] = notes(rec, info, rec["quality"])
        return
    rec.update({"figures": a["figures"], "trade_dates": a["trade_dates"], "left_out": a["left_out"], "left_out_examples": a.get("left_out_examples"),
                "baseline": a.get("baseline"), "intervals": out.get("intervals") or {}, "_rows": a["rows"], "study_notes": a.get("notes") or []})
    if a.get("difference"):
        rec["difference"] = a["difference"]
    rec["headline"] = headline(rec)
    rec["notes"] = notes(rec, info, rec["quality"])


def _backtest(rec, node, frame, info, spec, fs) -> None:
    from strata.futures import engine
    finer = None
    if node.finer_bars:
        try:
            finer = fs.finer(info, frame["trade_date"].min(), frame["trade_date"].max()) if info.kind != "built_continuous" else None
        except Exception:
            finer = None
    try:
        out = engine.run(frame, info, spec, node, finer)
    except Exception as e:
        out = {"status": "withheld", "unconfirmed": None, "seconds": {},
               "check": {"agree": False, "method": "engine.py and engine_ref.py", "differences": [], "differences_total": 0,
                         "error": f"the calculation failed: {type(e).__name__}: {e}"}}
    rec["check"] = {k: out["check"].get(k) for k in ("agree", "method", "differences", "differences_total", "trades_compared", "error") if k in out["check"]}
    rec["seconds"] = out.get("seconds") or {}
    rec["finer"] = {"used": finer is not None, "res": finer[1].res if finer else None}
    if out["status"] != "confirmed":
        rec["status"] = "withheld"
        un = out.get("unconfirmed") or {}
        cons = un.get("conservative") or {}
        rec["unconfirmed"] = {"figures": engine.summarise(cons, node, spec) if cons else None}
        rec["headline"] = "Withheld: the engine and its independent reference did not agree trade for trade, so no figure is given."
        rec["notes"] = notes(rec, info, rec["quality"])
        return
    cons, opt = out["conservative"], out["optimistic"]
    figs = out["figures"]
    rec["status"] = "confirmed" if cons.get("trades") else "empty"
    rec["figures"] = figs
    rec["entries"] = {"due": cons.get("entries_due", 0), "traded": len(cons.get("trades") or []), "skipped": dict(cons.get("skipped_counts") or {})}
    rec["bounds"] = {"net_pnl_optimistic": figs.get("net_pnl_optimistic"), "win_rate_percent_optimistic": figs.get("win_rate_percent_optimistic")}
    rec["ambiguous"] = cons.get("ambiguous") or {}
    rec["_trades"] = cons.get("trades") or []
    by_id = {t["id"]: t for t in rec["_trades"]}
    rec["_trades_optimistic"] = [t for t in (opt.get("trades") or []) if by_id.get(t["id"], {}).get("pnl") != t["pnl"]]
    rec["equity"] = cons.get("equity") or []
    rec["engine_notes"] = cons.get("notes") or []
    risks = [t["risk"] for t in rec["_trades"] if t.get("risk") is not None]
    rec["sizing"] = {"contracts_min": min((t["contracts"] for t in rec["_trades"]), default=None), "contracts_max": max((t["contracts"] for t in rec["_trades"]), default=None),
                     "risk_dollars_mean": sum(risks) / len(risks) if risks else None, "multiplier": spec.multiplier, "tick_value": spec.tick_value,
                     "risk_too_small_percent": 100.0 * rec["entries"]["skipped"].get("risk_too_small", 0) / rec["entries"]["due"] if rec["entries"]["due"] else None}
    rec["headline"] = headline(rec)
    rec["notes"] = notes(rec, info, rec["quality"])


def headline(rec: dict) -> str:
    """One sentence with the figure that answers the plan, from the confirmed figures only."""
    if rec.get("status") == "withheld":
        return rec.get("headline") or "Withheld: no figure is given."
    f = rec.get("figures") or {}
    if rec["kind"] == "backtest":
        if not f.get("trades"):
            return "No trade was entered in the period."
        s = (f"{f['trades']} trades, net ${f['net_pnl']:,.0f} after ${f['total_costs']:,.0f} of costs, {f['win_rate_percent']:.1f}% winners, "
             f"average ${f['average_trade']:,.0f} a trade")
        if f.get("ambiguous_trades"):
            s += f" (with the {f['ambiguous_trades']} ambiguous bars taken the other way: net ${f['net_pnl_optimistic']:,.0f})"
        return s + "."
    m = rec["plan"]["measure"]["type"]
    used = (rec.get("trade_dates") or {}).get("used")
    iv = rec.get("intervals") or {}

    def ivs(k):
        v = iv.get(k)
        return f" (95% interval {v[0]:.1f} to {v[1]:.1f})" if v else ""
    if m == "first_passage":
        p = f.get("all") or f.get("pooled") or f
        return (f"Target first on {_pct(p.get('target_first_percent'))} of {p.get('entries')} entries{ivs('target_first_percent')}, against "
                f"{_pct(p.get('break_even_percent'))} for a driftless path, over {used} trade dates.")
    if m == "level_break":
        f = f.get("all") or f
        return (f"Broken on {_pct(f.get('broken_percent'))} of {f.get('dates')} trade dates; of the breaks, reversal first {_pct(f.get('reversal_percent'))}"
                f"{ivs('reversal_percent')} and continuation first {_pct(f.get('continuation_percent'))}.")
    if m == "opening_range":
        return f"Both sides of the opening range were passed on {_pct(f.get('both_percent'))} of {f.get('dates')} trade dates{ivs('both_percent')}."
    if m == "relationship":
        return f"Correlation of bar-to-bar changes {_num(f.get('correlation'), 3)}{'' if not iv.get('correlation') else f' (95% interval {iv['correlation'][0]:.3f} to {iv['correlation'][1]:.3f})'} over {f.get('bars_aligned')} aligned bars; beta {_num(f.get('beta'), 3)}."
    if m == "time_to_move":
        bits = []
        for k, v in f.items():
            if not isinstance(v, dict) or "reached_percent" not in v:
                continue
            bits.append(f"{k} points: reached on {_pct(v.get('reached_percent'))} of {v.get('entries')} entries, median {_num(v.get('median_minutes'), 0)} minutes "
                        f"among those reached ({v.get('censored')} censored)")
        return ("; ".join(bits) + f" (over {used} trade dates).") if bits else f"Time to move over {used} trade dates: see figures."
    if m == "sessions":
        bits = []
        for k, v in (f.get("windows") or f).items():
            if isinstance(v, dict) and "mean_up_points" in v:
                bits.append(f"{k}: mean rise from the open {_num(v.get('mean_up_points'))} points, mean fall {_num(v.get('mean_down_points'))} ({v.get('dates')} dates)")
        return "; ".join(bits) + "." if bits else f"Sessions over {used} trade dates: see figures."
    if m == "session_conditional":
        return (f"On {f.get('dates')} qualifying dates the later window rose on {_pct(f.get('then_up_percent'))}, mean change {_num(f.get('then_mean_change'))} points.")
    return f"{m} over {used} trade dates: see figures."


def notes(rec: dict, info: T.SeriesInfo, quality: dict) -> list[str]:
    """What limits the result, in words: the data it ran on, how short it is, and the study's or engine's own notes."""
    s = rec.get("series") or {}
    p = rec.get("period") or {}
    n_dates = s.get("stored_trade_dates")
    out = [f"Data: {s.get('id')} {s.get('res')} bars from {s.get('provider')}, {s.get('kind')}, trade dates {p.get('first')} to {p.get('last')} ({n_dates} trade dates)."]
    if s.get("synthetic"):
        out.insert(0, "SYNTHETIC DATA: these are not market prices.")
    if n_dates is not None and n_dates < SHORT_HISTORY_DATES:
        out.append(f"Short history: {n_dates} trade dates is a few months of one market regime; it says what happened then, not what usually happens, and "
                   "longer intraday history needs the user's own files (strata futures import).")
    if s.get("kind") == "contract" and s.get("front_from") and p.get("first") and p.get("first") >= s["front_from"]:
        out.append(f"One dated contract, used from {s['front_from']}, when it became the front month; its earlier, thinly traded back-month bars are not used.")
    used = (rec.get("trade_dates") or {}).get("used")
    if rec.get("kind") == "study" and used is not None and used < 20:
        out.append(f"Only {used} trade dates were usable: too few for a share or an average to mean much.")
    if rec.get("kind") == "backtest":
        tr = (rec.get("figures") or {}).get("trades")
        if tr is not None and tr < 30:
            out.append(f"Only {tr} trades: a result this small is decided by a few trades.")
        if rec.get("plan", {}).get("costs", {}).get("commission_per_side") is None:
            out.append("Commission is Strata's assumption (2.25 a side a mini, 0.60 a micro); set costs.commission_per_side to your own.")
        out.append("Simulated trades on recorded bars: fills are bar-based (no order book, queue or market impact).")
        out += [str(x) for x in rec.get("engine_notes") or []]
    out += [str(x) for x in rec.get("study_notes") or [] if str(x) not in out]
    for lim in info.limitations:
        if lim not in out:
            out.append(lim)
    out += [f"Data quality: {w}" for w in (quality.get("warnings") or [])[:3]]
    return out


def info_dict(info: T.SeriesInfo) -> dict:
    return {k: (str(v) if v is not None and not isinstance(v, (int, float, str, bool, list, tuple, dict)) else v) for k, v in asdict(info).items()}
