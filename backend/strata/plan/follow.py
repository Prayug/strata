"""An answer followed forward: its plan is frozen today and judged only on days that had not begun.

The bookkeeping is that of the forward tests (strata.research.forward): dated by the clock and not by what is stored, every day written
once into a record that cannot be changed, a later correction of the prices noted beside it and never put in its place. New here is what is
followed, a plan of strata.plan with its costs, and what ends it: the number of days (or trades) it is judged on and what it has to beat
are frozen with it, so neither can be chosen once the outcome is seen.

The later days are calculated as every other answer is, twice, over one period that begins with the first day that can count; that result
is kept in the library like any other. The verdict is read off the record, not off the calculation: the first N outcomes in the order in
which they were written down, whatever is stored or corrected afterwards.
"""
from __future__ import annotations

import math
import sys
from datetime import date
from typing import Any

from strata.plan import insight as I, library as L
from strata.plan import words as W

KIND = "plan"
AFTER = {"days": 60, "trades": 40}
FEWEST, MOST = 10, 1000
IDEA = 300        # letters of the idea in the owner's words
DRAWS = 4000      # what later trades like the past ones would come to: draws of the past trades
LATE = 600        # seconds before the close by which the minute bars of a finished session have to reach


# ------------------------------------------------------------------------------------------------ what can be followed, and against what
def cannot(rec: dict) -> str | None:
    """Why this result cannot be followed forward, or None."""
    if not I.confirmed(rec):
        return "Only an answer whose two calculations agree can be followed." if not I.no_result(rec) else "It found nothing to follow."
    if rec.get("asset_class") == "future":
        return "Futures prices reach Strata only through files you import, so nothing would arrive by itself. Import later bars and run the same question on them."
    if rec.get("kind") == "backtest":
        return None if len(I._trades(rec)) >= 2 else "It made too few trades to say what a later one is measured against."
    c = _asked(rec)
    if c is None:
        return "Only a question answered with one share of days, or a strategy, can be followed."
    return None


def _groups(rec: dict) -> dict[str, dict]:
    raw = ((rec.get("_raw") or {}).get("first")) or {}
    return {str(g.get("label")): g for g in raw.get("groups") or [] if isinstance(g, dict)}


def _asked(rec: dict) -> dict | None:
    """The rule a study is about and the rule it is compared with: {"group", "against"}, both None for a study of one share. None for a study
    that has no single share of days."""
    raw = ((rec.get("_raw") or {}).get("first")) or {}
    if (raw.get("measure") or {}).get("type") != "frequency":
        return None
    if not raw.get("groups"):
        return {"group": None, "against": None}
    c = W.conclusion({"kind": "study", "status": "confirmed", "measures": I.study_measures(rec), "_raw": rec.get("_raw")}) or {}
    return {"group": c["asked"], "against": c["benchmark"]} if c.get("asked") and c.get("benchmark") else None


def _part(rec: dict, label: str | None) -> dict:
    raw = ((rec.get("_raw") or {}).get("first")) or {}
    return raw if label is None else _groups(rec).get(label) or {}


def _days_of(rec: dict, label: str | None) -> tuple[list[str], dict[str, bool]]:
    """The days one rule was asked about, and on which it was right (True) or wrong (False); a day whose outcome is not known has neither."""
    part = _part(rec, label)
    m = part.get("measure") or {}
    out = {str(d)[:10]: True for d in m.get("hits") or []} | {str(d)[:10]: False for d in m.get("misses") or []}
    return sorted({str(d)[:10] for d in part.get("selected") or []} | set(out)), out


def past(rec: dict) -> dict:
    """What the answer said about the days before: the figures a later record is set beside."""
    tested = (rec.get("period") or {}).get("tested") if rec.get("kind") == "backtest" else rec.get("sessions")
    tested = tested if isinstance(tested, dict) else {}
    span = {"first": tested.get("start") or tested.get("first"), "last": tested.get("end") or tested.get("last"),
            "sessions": tested.get("sessions") or tested.get("in_period")}
    if rec.get("kind") == "backtest":
        pnl = [float(t.get("pnl") or 0) for t in I._trades(rec)]
        return {**span, "of": "trades", "n": len(pnl), "net": round(sum(pnl), 2), "average": round(sum(pnl) / len(pnl), 2) if pnl else None, "won": sum(p > 0 for p in pnl)}
    who = _asked(rec) or {"group": None, "against": None}
    _, a = _days_of(rec, who["group"])
    n, k = len(a), sum(a.values())
    out = {**span, "of": "days", "n": n, "k": k, "percent": 100 * k / n if n else None, "against": None}
    if who["against"]:
        _, b = _days_of(rec, who["against"])
        both = [d for d in a if d in b]
        out["against"] = {"label": who["against"], "k": sum(b.values()), "n": len(b), "percent": 100 * sum(b.values()) / len(b) if b else None,
                          "only_first": sum(a[d] and not b[d] for d in both), "only_second": sum(b[d] and not a[d] for d in both), "same_days": len(both)}
    else:
        o = ((rec.get("figures") or {}).get("measure") or {}).get("against_other_sessions") or {}
        if o.get("other_n"):
            out["others"] = {"k": o["other_k"], "n": o["other_n"], "percent": o["other_percent"]}
    return out


def _bar(p: dict) -> dict:
    """What it has to beat unless the owner says otherwise: the rule it was compared with on the same days; else what the other days did; else half."""
    if p["of"] == "trades":
        return {"than": "level", "above": 0.0}
    if p.get("against"):
        return {"than": "other", "above": round(p["against"]["percent"], 1)}
    return {"than": "level", "above": round((p.get("others") or {}).get("percent") or 50.0, 1)}


# ------------------------------------------------------------------------------------------------ what so many days can show
def _tail(n: int, k: int, p: float) -> float:
    """P(at least k of n) when each comes out with probability p."""
    if k <= 0:
        return 1.0
    if k > n or p <= 0:
        return 0.0
    if p >= 1:
        return 1.0
    a, b = math.log(p), math.log1p(-p)
    top = math.lgamma(n + 1)
    return min(1.0, math.fsum(math.exp(top - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * a + (n - i) * b) for i in range(k, n + 1)))


def _needs(n: int, above: float) -> int:
    """The fewest right days of n whose share is more than `above` percent."""
    return next((k for k in range(n + 1) if _more(100 * k / n, above)), n + 1)


def _more(x: float, level: float) -> bool:
    return x > level + 1e-9


def _ahead(n: int, first: float, second: float) -> float:
    """The chance that over n days the first rule is right on more of them than the second, when `first` is the share of days only the first is
    right on and `second` that of the other."""
    import numpy as np
    step, dist = np.array([second, max(0.0, 1 - first - second), first]), np.array([1.0])
    for _ in range(n):
        dist = np.convolve(dist, step)
    return float(dist[n + 1:].sum())


def chance(rec: dict, judge: dict) -> dict:
    """How often it would hold up over that many later days or trades, if they are like the past ones (`as_before`), and if there is nothing in
    it (`by_luck`: right as often as what it has to beat; trades that make exactly the level on average)."""
    n, p = int(judge["after"]), past(rec)
    if p["of"] == "trades":
        import numpy as np
        pnl = np.array([float(t.get("pnl") or 0) for t in I._trades(rec)])
        got = pnl[np.random.default_rng(1).integers(0, len(pnl), (DRAWS, n))].mean(axis=1)
        return {"as_before": float((got > judge["above"] + 1e-9).mean()), "by_luck": float((got - pnl.mean() > 1e-9).mean())}
    if judge["than"] == "other":
        x = p["against"]
        a, b = x["only_first"] / x["same_days"], x["only_second"] / x["same_days"]
        return {"as_before": _ahead(n, a, b), "by_luck": _ahead(n, (a + b) / 2, (a + b) / 2)}
    k = _needs(n, judge["above"])
    return {"as_before": _tail(n, k, p["percent"] / 100), "by_luck": _tail(n, k, judge["above"] / 100)}


def _judge(p: dict, after: Any, than: Any, above: Any) -> dict:
    """What it is judged on, from what the owner chose; what was not chosen is the usual."""
    usual = _bar(p)
    than = than or usual["than"]
    if than not in ("other", "level") or (than == "other" and not p.get("against")):
        raise L.LibraryError("invalid", "It can be held against a level, or against the rule it was compared with where there is one.")
    try:
        n = AFTER[p["of"]] if after in (None, "") else int(after)
        level = usual["above"] if above in (None, "") else float(above)
    except (TypeError, ValueError):
        raise L.LibraryError("invalid", "The number to judge it after and the level it has to beat are numbers.") from None
    if not FEWEST <= n <= MOST:
        raise L.LibraryError("invalid", f"It is judged after {FEWEST} to {MOST:,} {p['of']}.")
    if not math.isfinite(level) or (p["of"] == "days" and not 0 <= level < 100) or abs(level) > 1e6:
        raise L.LibraryError("invalid", "The share it has to beat is 0% to under 100%." if p["of"] == "days" else "The average it has to beat is an amount of dollars a trade.")
    return {"of": p["of"], "after": n, "than": than, "above": None if than == "other" else level}


def _record(rid: str) -> dict:
    rec = L.record(rid)
    if rec is None:
        raise L.LibraryError("not_found", f"There is no result called {rid}.")
    return rec


def offer(rid: str, after: Any = None, than: Any = None, above: Any = None) -> dict:
    """GET /api/follow/offer/{rid}: whether this answer can be followed and, for what it would be judged on, what that can show."""
    rec = _record(rid)
    if why := cannot(rec):
        return {"can": False, "why": why}
    p = past(rec)
    j = _judge(p, after, than, above)
    share = p["n"] / p["sessions"] if p.get("sessions") else None
    held = next((e for e in _all() if e["status"] == "active" and e["config"].get("source") == rid), None)
    return {"can": True, "why": None, "idea": _idea(rec), "past": p, "judge": j, "usual": _bar(p), "rule": rule(j, _asked(rec) if p["of"] == "days" else None),
            "chance": chance(rec, j), "weeks": math.ceil(j["after"] / share / 5) if share else None, "costs": costs(rec), "first": _first().isoformat(), "held": held and held["id"]}


def _idea(rec: dict) -> str:
    """What the idea is called until the owner says otherwise: a strategy by its rules (its question may have been about several), a study by
    what was asked."""
    asked = rec.get("question") if rec.get("kind") == "study" else None
    return " ".join(str(asked or W.title(rec.get("plan"))).split())[:IDEA]


def costs(rec: dict) -> str | None:
    """The costs that are frozen with a strategy, in the plan's own words."""
    if rec.get("kind") != "backtest":
        return None
    said = [str(p.get("text")) for p in rec.get("parts") or [] if isinstance(p, dict) and (p.get("role") == "costs" or str(p.get("path") or "").startswith("costs"))]
    return W._and(said) if said else None


def _first() -> date:
    from strata.research import forward as FW
    return FW.first_session(FW._now())[0]


def rule(judge: dict, who: dict | None = None) -> str:
    """What ends it, in one sentence."""
    n = f"{judge['after']:,}"
    if judge["of"] == "trades":
        return f"It holds up if the first {n} trades {'together make money after costs' if not judge['above'] else 'make more than ' + W.money(judge['above'], True) + ' each on average after costs'}. Otherwise it failed."
    if judge["than"] == "other":
        return f"It holds up if it is right on more of the first {n} days than “{W._cap((who or {}).get('against') or 'the other rule')}”. Otherwise it failed."
    return f"It holds up if it is right on more than {_pct(judge['above'])} of the first {n} days. Otherwise it failed."


def _pct(x: float) -> str:
    return f"{x:.1f}".rstrip("0").rstrip(".") + "%"


# ------------------------------------------------------------------------------------------------ freezing
def _all() -> list[dict]:
    from strata.research import forward as FW
    return [e for e in FW.listing() if e["kind"] == KIND]


def start(rid: str, idea: str | None = None, after: Any = None, than: Any = None, above: Any = None) -> dict:
    """Freeze it. The same plan judged in the same way is not frozen a second time while the first is still followed."""
    from strata.research import forward as FW
    rec = _record(rid)
    if why := cannot(rec):
        raise L.LibraryError("invalid", why)
    p = past(rec)
    who = _asked(rec) if p["of"] == "days" else None
    config = {"plan": {k: v for k, v in rec["plan"].items() if k != "period"}, "source": rid, "judge": _judge(p, after, than, above), **(who or {})}
    same = {k: v for k, v in config.items() if k != "source"}
    for e in _all():
        if e["status"] == "active" and FW._hash({k: v for k, v in e["config"].items() if k != "source"}) == FW._hash(same):
            return {"id": e["id"], "already": True, "first": e["first_session"]}
    words = " ".join(str(idea or "").split())[:IDEA] or _idea(rec)
    ex = FW.create(KIND, rec["symbol"], config, words, p, {"costs": costs(rec), "title": W.title(rec["plan"])})
    return {"id": ex["id"], "already": False, "first": ex["first_session"]}


# ------------------------------------------------------------------------------------------------ the days since
def _kit(store):
    """The toolkit of the application where this is the application; in a collector that runs on its own, one that calculates in its own process."""
    from strata.plan.toolkit import Toolkit
    if "strata.api.app" in sys.modules:
        from strata.api import plan_api
        return plan_api._kit()
    return Toolkit(store, origin={"via": "website"})


def _finished(node, days: list[date], store) -> list[date]:
    """The sessions up to the last one whose prices are all here: a session that is only stored up to noon is not judged at noon. One that is
    missing between two that are here is passed over with them; its prices may never come."""
    from strata.core import calendar as cal
    from strata.plan import starters as ST, validate as V
    have = ST.stored(store)["symbols"]
    minutes = V.uses_minutes(node) or (node.kind == "backtest" and bool(node.legs or node.positions))
    ends = []
    for sym in {node.symbol, *(s for _, n in V.walk(node) if isinstance(s := getattr(n, "symbol", None), str) and s), *(("VIX",) if V.uses_vix(node) and have.get("VIX") else ())}:
        row = have.get(sym) or {}
        kinds = [k for k in ("daily", "minutes") if k == "daily" or (minutes and sym != "VIX")]
        if any(k not in row for k in kinds):
            return []
        ends += [str(row[k][1])[:10] for k in kinds]
    if node.kind == "backtest" and any(getattr(p, "legs", None) for p in (node, *node.positions)) and (have.get(node.symbol) or {}).get("options"):
        ends.append(str(have[node.symbol]["options"][1])[:10])
    ready = [d for d in days if d.isoformat() <= min(ends)]
    while minutes and ready:
        bars = store.read_bars(node.symbol, "1m", ready[-1], ready[-1])
        if not bars.is_empty() and (cal.session_bounds(ready[-1])[1] - bars["ts"].max()).total_seconds() <= LATE:
            break
        ready.pop()
    return ready


def _without(node, days: list[date], store) -> list[date]:
    """The sessions of which a price the plan reads is not stored at all: a hole in the data, not a day on which nothing happened."""
    from strata.core import calendar as cal
    from strata.plan import validate as V
    minutes = V.uses_minutes(node) or (node.kind == "backtest" and bool(node.legs or node.positions))
    lacking: set[date] = set()
    for sym in {node.symbol, *(s for _, n in V.walk(node) if isinstance(s := getattr(n, "symbol", None), str) and s)}:
        lacking |= set(days) - set(store.read_daily(sym)["date"].to_list())
        if minutes:
            ts = store.read_bars(sym, "1m", days[0], days[-1])
            lacking |= set(days) - (set() if ts.is_empty() else set(ts["ts"].dt.convert_time_zone(str(cal.ET)).dt.date().unique().to_list()))
    return sorted(lacking)


def evaluate(ex: dict, rep: dict, days: list[date], store) -> dict:
    """Calculate the days since it was frozen, write down the new ones, and say where it stands. `rep` is the report strata.research.forward
    has begun; `days` are the sessions that have closed since."""
    from strata.api import plan_api
    from strata.research import forward as FW
    cfg, eid = ex["config"], ex["id"]
    kit = _kit(store)
    span = lambda a, b: {**cfg["plan"], "period": {"start": a.isoformat(), "end": b.isoformat()}}  # noqa: E731
    rep.update(status="evaluated", failed=None, result=(ex.get("latest") or {}).get("result"), newly_sealed=[], revisions_new=0)
    node = kit.parse(span(days[0], days[-1]))
    have = _finished(node, days, store)
    rep["awaiting_data"] = [d.isoformat() for d in days if not have or d > have[-1]][-60:]
    if have:
        with FW.db.connect() as con:
            sealed = {r[0] for r in con.execute("SELECT session FROM forward_ledger WHERE experiment_id=? AND kind='session'", (eid,))}
        new_days = [d for d in have if d.isoformat() not in sealed]
        out = plan_api._run_from(kit, span(have[0], have[-1]), ex["name"], cfg["source"], [f"the days since {I.day_words(ex['first_session'])}, followed forward"], who="follow") or {}
        error = out.get("error") if isinstance(out.get("error"), dict) else None
        rec = None if error or not out.get("result_id") else L.record(out["result_id"])
        if rec is None or not (I.confirmed(rec) or I.no_result(rec)):
            first = next((str(x.get("message") or "") for x in (error or {}).get("problems") or [] if isinstance(x, dict)), "")
            rep["failed"] = (first or str(error.get("message") or "")) if error else "The two calculations of these days did not agree, so none of them is written down."
        else:
            rep["result"] = rec["result_id"]
            if new_days:
                FW.note_engine(ex, new_days[0])
            holes = _without(node, have, store)
            events = _events(rec, cfg, {d.isoformat() for d in have})
            events += [{"session": d.isoformat(), "kind": "missing_data", "key": f"session|{d}", "body": {"why": "no_price", "reason": "no price of this session was stored when it was written down"}} for d in holes]
            rep["newly_sealed"], revs = FW._reconcile(ex, have, set(have) - set(holes), events, {"engine_version": rep["engine_version_now"], "sources": {"result": rec["result_id"]}})
            rep["revisions_new"] = len(revs)
    elif not _sealed(eid):
        rep["status"] = "awaiting_data"
    return FW._store(eid, {**rep, **stands(ex)})


def _sealed(eid: str) -> list[dict]:
    from strata.research import forward as FW
    return FW.ledger(eid, {"session"})


def _events(rec: dict, cfg: dict, days: set[str]) -> list[dict]:
    """The outcomes of a calculated stretch of days as entries of the record."""
    out: list[dict] = []
    if rec.get("kind") == "backtest":
        for t in [*I._trades(rec), *(rec.get("_unresolved") or [])]:
            on, end = str(t.get("entry_date") or t.get("entry_time") or "")[:10], str(t.get("exit_time") or "")[:10]
            legs = [{"right": l.get("right") or "S", "strike": l.get("strike"), "expiration": l.get("expiration"), "side": l.get("side"), "price": _num(l.get("entry_price"))} for l in t.get("legs") or []]
            key = f"{on}|{t.get('strategy') or ''}|{t.get('signal_ts') or t.get('entry_ts')}|" + ",".join(f"{l['side']}{l['right']}{l['strike']}@{l['expiration']}" for l in legs)
            if on in days:
                out.append({"session": on, "kind": "fill", "key": key, "body": {"position": t.get("strategy"), "time": t.get("entry_time"), "contracts": t.get("original_units") or t.get("units"), "legs": legs}})
            if end in days and t.get("exit_reason") not in (None, "", "end_of_backtest", "end_of_data") and t.get("pnl") is not None:
                out.append({"session": end, "kind": "exit", "key": key, "body": {"entered": on, "time": t.get("exit_time"), "how": t.get("exit_reason"), "pnl": round(float(t["pnl"]), 2),
                                                                                "costs": round(float(t.get("commissions") or 0) + float(t.get("slippage") or 0), 2)}})
    else:
        asked, right = _days_of(rec, cfg.get("group"))
        other = _days_of(rec, cfg["against"])[1] if cfg.get("against") else {}
        out += [{"session": d, "kind": "condition", "key": d, "body": {"date": d}} for d in asked if d in days]
        out += [{"session": d, "kind": "observation", "key": d, "body": {"date": d, "right": ok, **({"against": other.get(d)} if cfg.get("against") else {})}} for d, ok in right.items() if d in days]
    out.sort(key=lambda e: (e["session"], {"fill": 0, "condition": 0}.get(e["kind"], 1), str(e["body"].get("time") or ""), e["key"]))
    return out


def _num(x: Any) -> float | None:
    return round(float(x), 4) if isinstance(x, (int, float)) else None


# ------------------------------------------------------------------------------------------------ where it stands, read off the record
def stands(ex: dict) -> dict:
    """{"counted", "tally", "state", "lead", "second", "why", "days"}: from the entries alone. The verdict rests on the first N outcomes in the
    order in which they were written down, so nothing that is stored, corrected or added later can turn it."""
    from strata.research import forward as FW
    cfg, j = ex["config"], ex["config"]["judge"]
    led = FW.ledger(ex["id"])
    kind = "exit" if j["of"] == "trades" else "observation"
    seen = [e for e in led if e["kind"] == kind]
    first = seen[:j["after"]]
    sealed = [e["session"] for e in led if e["kind"] == "session"]
    n, done = len(first), len(first) >= j["after"]
    out: dict = {"counted": len(seen), "sessions": len(sealed), "first": sealed[0] if sealed else None, "last": sealed[-1] if sealed else None,
                 "waiting": sum(e["kind"] == ("fill" if kind == "exit" else "condition") for e in led) - len(seen), "forward_sessions": len(sealed),
                 "missing": sorted({e["session"] for e in led if e["kind"] == "missing_data"}),
                 "revisions": [{"session": e["session"], "at": e["recorded_at"], "what": e["body"].get("what")} for e in led if e["kind"] == "revision"][-100:]}
    if j["of"] == "trades":
        pnl = [float(e["body"]["pnl"]) for e in first]
        avg = math.fsum(pnl) / n if n else None
        out["tally"] = {"n": n, "net": round(math.fsum(pnl), 2), "average": None if avg is None else round(avg, 2), "won": sum(p > 0 for p in pnl)}
        out["days"] = [{"date": e["session"], "entered": e["body"]["entered"], "pnl": e["body"]["pnl"], "how": e["body"]["how"], "judged": i < j["after"]} for i, e in enumerate(seen)]
        ok = n > 0 and _more(avg, j["above"])
    else:
        k = sum(bool(e["body"]["right"]) for e in first)
        out["tally"] = {"n": n, "k": k, "percent": 100 * k / n if n else None}
        if cfg.get("against"):
            pairs = [e for e in first if e["body"].get("against") is not None]
            b = sum(bool(e["body"]["against"]) for e in pairs)
            out["tally"]["against"] = {"label": cfg["against"], "k": b, "n": len(pairs), "percent": 100 * b / len(pairs) if pairs else None}
        out["days"] = [{"date": e["body"]["date"], "right": e["body"]["right"], "against": e["body"].get("against"), "judged": i < j["after"]} for i, e in enumerate(seen)]
        ok = n > 0 and (k > out["tally"]["against"]["k"] if j["than"] == "other" else _more(100 * k / n, j["above"]))
    out["state"] = ("passed" if ok else "failed") if done else "counting" if sealed else "waiting"
    return {**out, **_said(ex, out)}


def _said(ex: dict, s: dict) -> dict:
    cfg, j, t = ex["config"], ex["config"]["judge"], s["tally"]
    left, one = j["after"] - t["n"], j["of"][:-1]
    if s["state"] == "waiting" or not t["n"]:
        when = f"The first day that can count is {I.day_words(ex['first_session'])}." if s["state"] == "waiting" else f"{W._n(s['sessions'], 'session')} since {I.day_words(ex['first_session'])}, and none gave {'a finished trade' if one == 'trade' else 'a day that counts'}."
        return {"lead": "Nothing has been counted yet.", "second": when, "why": None}
    held = {"passed": "It held up. ", "failed": "It failed. "}.get(s["state"], "")
    if j["of"] == "trades":
        a = t["average"]
        lead = f"{held}{'The first' if held else 'So far'} {W._n(t['n'], 'trade')} {'made' if a > 0 else 'lost'} {W.money(abs(a))}{' each on average' if t['n'] > 1 else ''} after costs"
        lead += "." if not held or not j["above"] else f"; it had to make more than {W.money(j['above'], True)}."
        second = f"That is {W.money(t['net'], True)} together; {t['won']:,} of {W._n(t['n'], 'trade')} made money." if t["n"] > 1 else None
    else:
        lead = f"{held}{'It was right' if held else 'So far it was right'} on {t['k']:,} of {'the first ' if held else ''}{W._n(t['n'], 'day')} ({t['percent']:.1f}%)"
        if j["than"] == "level":
            lead += "." if not held else f", {'more' if s['state'] == 'passed' else 'not more'} than the {_pct(j['above'])} it had to beat."
        else:
            lead += "."
        x = t.get("against")
        second = f"“{W._cap(x['label'])}” was right on {x['k']:,} of them ({x['percent']:.1f}%)." if x and x["n"] else None
    why = None
    if not held:
        why = f"It is judged after {j['after']:,} {j['of']}, not before: {left:,} to go."
    elif s["counted"] > t["n"]:
        why = f"{W._n(s['counted'] - t['n'], 'later ' + one)} {'is' if s['counted'] - t['n'] == 1 else 'are'} written down too and {'does' if s['counted'] - t['n'] == 1 else 'do'} not change this."
    return {"lead": lead, "second": second, "why": why}


# ------------------------------------------------------------------------------------------------ for the pages
def _public(ex: dict) -> dict:
    cfg, r = ex["config"], ex.get("latest") or {}
    now = r if r.get("lead") else {**stands(ex), "status": "waiting"}
    return {"id": ex["id"], "idea": ex["name"], "title": (ex.get("assumptions") or {}).get("title"), "symbol": ex["symbol"], "active": ex["status"] == "active", "frozen": ex["activated_at"],
            "first_session": ex["first_session"], "source": cfg["source"], "judge": cfg["judge"], "against": cfg.get("against"), "rule": rule(cfg["judge"], cfg),
            "costs": (ex.get("assumptions") or {}).get("costs"), "past": ex.get("benchmark") or {}, "engine": ex.get("engine_version"), "evaluated": r.get("evaluated_at"),
            **{k: now.get(k) for k in ("state", "lead", "second", "why", "tally", "counted", "sessions", "first", "last", "waiting", "result", "failed", "awaiting_data")}}


def listing() -> list[dict]:
    """GET /api/follow: every idea that was frozen, the latest first."""
    return [_public(e) for e in _all()]


def about(rid: str) -> list[dict]:
    """The ideas made from this result ("source"), and those whose days since are this result ("days")."""
    from strata.config import get_settings
    if not get_settings().db_path.exists():
        return []
    out = []
    for e in _all():
        of = "source" if e["config"].get("source") == rid else "days" if (e.get("latest") or {}).get("result") == rid else None
        if of:
            p = _public(e)
            out.append({"of": of, **{k: p[k] for k in ("id", "idea", "active", "state", "lead", "frozen", "first_session")}})
    return out


def one(eid: str, store=None) -> dict:
    """GET /api/follow/{id}: one idea with every counted day, the state of its record, how many sessions are still to be written down
    (`to_write`) and of how many of them the prices are here (`ready`)."""
    from strata.research import forward as FW
    ex = FW.get(eid)
    if ex is None or ex["kind"] != KIND:
        raise L.LibraryError("not_found", f"There is no followed idea called {eid}.")
    s, chain, days = stands(ex), FW.verify(eid), FW._eligible(ex)
    rest = [d for d in days if not s["last"] or d.isoformat() > s["last"]]
    ready = 0
    if store is not None and rest and ex["status"] == "active":
        try:
            node = _kit(store).parse({**ex["config"]["plan"], "period": {"start": days[0].isoformat(), "end": days[-1].isoformat()}})
            ready = len(set(_finished(node, days, store)) & set(rest))
        except Exception:  # noqa: BLE001  (its symbol is no longer stored: counting them says so)
            ready = len(rest)
    said = ("state", "lead", "second", "why", "tally", "counted", "sessions", "first", "last", "waiting", "days", "missing", "revisions")
    return {**_public(ex), **{k: s[k] for k in said}, "sound": chain["ok"], "entries": chain["entries"],
            "to_write": len(rest), "ready": ready,
            "plan": ex["config"]["plan"], "hash": ex["config_hash"]}


def look(eid: str, store) -> dict:
    """POST /api/follow/{id}/look: write down the days whose prices have come since. Nothing is fetched."""
    from strata.research import forward as FW
    one(eid)
    try:
        FW.evaluate(eid, store)
    except ValueError as e:
        raise L.LibraryError("invalid", str(e)) from None
    return one(eid, store)


def stop(eid: str, store=None) -> dict:
    from strata.research import forward as FW
    one(eid)
    FW.stop(eid)
    return one(eid, store)
