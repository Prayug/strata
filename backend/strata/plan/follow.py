"""An answer followed forward: its plan is frozen today and judged only on days that had not begun.

The bookkeeping is that of the forward tests (strata.research.forward): dated by the clock and not by what is stored, every day written
once into a record that cannot be changed, a later correction of the prices noted beside it and never put in its place. New here is what is
followed, a plan of strata.plan with its costs, and what ends it: the number of days (or trades) it is judged on and what it has to beat
are frozen with it, so neither can be chosen once the outcome is seen.

The later days are calculated as every other answer is, twice, over one period that begins with the first day that can count; that result
is kept in the library like any other. The verdict is read off the record, not off the calculation: the first N days that were asked about,
in the order of the days, whatever is stored or corrected afterwards. A session that gave nothing because its prices were not there is named with
the reason.
"""
from __future__ import annotations

import math
import sys
from datetime import date
from typing import Any

from strata.plan import checkup, insight as I, library as L
from strata.plan import words as W

KIND = "plan"
AFTER = {"days": 60, "trades": 40}
FEWEST, MOST = 10, 1000
IDEA = 300        # letters of the idea in the owner's words
DRAWS = 4000      # what later trades like the past ones would come to: draws of the past trades
LATE = 600        # seconds: the minute bars of a whole session begin and end no further than this from its open and its close
SOON = 5          # a session whose prices are not all here is waited for while fewer than this many later ones are stored
LATER = "whether it counts is only known"
TRIES = 30        # calculations one look makes at most to find the sessions whose two calculations do not agree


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


def _over(rec: dict, label: str | None) -> str | None:
    """Why no later day can be among those a plan is about, or None: it names its days one by one, or years that are past."""
    plan = rec.get("plan") or {}
    group = next((g for g in plan.get("groups") or [] if g.get("label") == label), {})
    if any(x.get("type") == "dates" for x in _parts(plan)):
        return "It names its days one by one, and no later day is on that list. Ask the question with a rule that says which days count, and follow that answer."
    where = [*(plan.get("where") or []), *(group.get("where") or []), *((plan.get("entry") or {}).get("where") or [])]
    year = _first().year
    if where and all(any(_in_year(c, y) is False for c in where) for y in range(year, year + 10)):
        return "It is about years that are over, so no later day can count. Ask the question without the year, and follow that answer."
    return None


def _parts(x: Any):
    """Every part of a plan that has a type, at any depth."""
    if isinstance(x, dict):
        if x.get("type"):
            yield x
        x = list(x.values())
    for v in x if isinstance(x, list) else ():
        yield from _parts(v)


def _number(x: Any) -> float | None:
    x = x.get("value") if isinstance(x, dict) and x.get("type") == "number" else x
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def _in_year(c: dict, year: int) -> bool | None:
    """What a condition says of the days of a year where the year alone decides it; None where it does not."""
    is_year = lambda v: isinstance(v, dict) and v.get("type") == "calendar" and v.get("field") == "year"  # noqa: E731
    kind = c.get("type")
    if kind in ("all", "any"):
        said = [_in_year(x, year) for x in c.get("of") or []]
        return False if False in said and kind == "all" else True if True in said and kind == "any" else said[0] if len(set(said)) == 1 else None
    if kind == "not":
        x = _in_year(c.get("of") or {}, year)
        return None if x is None else not x
    if kind == "between" and is_year(c.get("value")):
        a, b = _number(c.get("low")), _number(c.get("high"))
        return None if a is None or b is None else a <= year <= b
    if kind == "compare" and (is_year(c.get("left")) or is_year(c.get("right"))):
        a, b = (year if is_year(c.get(k)) else _number(c.get(k)) for k in ("left", "right"))
        return None if a is None or b is None else {">": a > b, ">=": a >= b, "<": a < b, "<=": a <= b, "==": a == b, "!=": a != b}[c["op"]]
    return None


def _refused(rec: dict) -> dict | None:
    """What an offer says where this answer cannot be followed: {"can": False, "why", "again"}; `again`: it has to be run again first."""
    if why := cannot(rec) or _over(rec, (_asked(rec) or {}).get("group") if rec.get("kind") != "backtest" else None):
        return {"can": False, "why": why, "again": False}
    stale = L.stale_of(str(rec.get("result_id") or ""), rec) if rec.get("result_id") else None
    if stale and stale.get("level") in ("affected", "data", "recheck"):
        then = "The same plan was calculated again since: follow that answer." if L._beside_others()[1].get(rec["result_id"]) else "Run it again first, and follow the new answer."
        because = f"{stale['reasons'][0]} " if stale["level"] == "data" else ""  # a correction is explained on the answer itself, at length
        return {"can": False, "why": f"This answer is out of date, and it would be judged against its old figures. {because}{then}", "again": True}
    if why := _unbeatable(past(rec)):
        return {"can": False, "why": why, "again": False}
    return None


SURE = 99.0  # percent of the other days: from here on there is nothing left to beat


def _unbeatable(p: dict) -> str | None:
    if p["of"] != "days":
        return None
    x = p.get("against") or p.get("others") or {}
    if x.get("percent") is None or x["percent"] < SURE:
        return None
    share = "every one" if x["k"] == x["n"] else f"{x['k']:,} of {x['n']:,} ({x['percent']:.1f}%)"
    who = f"“{W._cap(x['label'])}” was right on {share} of the same days" if p.get("against") else f"It came out so on {share} of the other days too"
    return f"{who}, so there is nothing to beat, and later days could not show that there is something in it."


PRICES = ("open", "close", "price", "period_close")
MIRROR = {">": "<", "<": ">", ">=": "<=", "<=": ">="}


def _even(x: Any) -> bool:
    """Whether an outcome is up against down: one price above or below another, or a guess of the direction together with its mirror image. Only
    then is it right on half of the days if there is nothing in it."""
    if not isinstance(x, dict):
        return False
    if x.get("type") == "compare":
        a, b = x.get("left") or {}, x.get("right") or {}
        moves = lambda v: isinstance(v, dict) and v.get("type") == "change" and all((v.get(k) or {}).get("type") in PRICES for k in ("from", "to"))  # noqa: E731
        priced = lambda v: isinstance(v, dict) and v.get("type") in PRICES  # noqa: E731
        return x.get("op") in MIRROR and ((priced(a) and priced(b)) or (moves(a) and _number(b) == 0) or (moves(b) and _number(a) == 0))
    if x.get("type") == "any" and len(x.get("of") or []) == 2:
        one, two = ((y.get("of") if y.get("type") == "all" else [y]) for y in x["of"])
        return all(_even(c) and c.get("type") == "compare" for c in one) and [{**c, "op": MIRROR[c["op"]]} for c in one] == two
    return False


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
    if by_min := I.by_minute(rec):
        span |= {"first": by_min["since"], "sessions": by_min["days"]}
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
    # the share of days on which it would be right if there were nothing in it, whatever it is asked to beat
    plan = rec.get("plan") or {}
    outcome = (next((g.get("measure") for g in plan.get("groups") or [] if g.get("label") == who["group"]), None) or plan.get("measure") or {}).get("outcome")
    out["nothing"] = out["others"]["percent"] if out.get("others") else 50.0 if _even(outcome) else None
    return out


def _bar(p: dict) -> dict:
    """What it has to beat unless the owner says otherwise: the rule it was compared with on the same days; else what the other days did. A question
    about every day has no other days: half of them where it is up against down, and else a share the owner has to name (None)."""
    if p["of"] == "trades":
        return {"than": "level", "above": 0.0}
    if p.get("against"):
        return {"than": "other", "above": round(p["against"]["percent"], 1)}
    return {"than": "level", "above": None if p.get("nothing") is None else round(p["nothing"], 1)}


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
    it (`by_luck`): right as often as the other days came out so, whatever share it is asked to beat; two rules that are right equally often;
    trades that make $0 on average after costs. None where nothing says how often that would be."""
    n, p = int(judge["after"]), past(rec)
    if p["of"] == "trades":
        import numpy as np
        pnl = np.array([float(t.get("pnl") or 0) for t in I._trades(rec)])
        got = pnl[np.random.default_rng(1).integers(0, len(pnl), (DRAWS, n))].mean(axis=1)
        return {"as_before": float((got > judge["above"] + 1e-9).mean()), "by_luck": float((got - pnl.mean() > judge["above"] + 1e-9).mean())}
    if judge["than"] == "other":
        x = p["against"]
        a, b = x["only_first"] / x["same_days"], x["only_second"] / x["same_days"]
        return {"as_before": _ahead(n, a, b), "by_luck": _ahead(n, (a + b) / 2, (a + b) / 2)}
    k = _needs(n, judge["above"])
    return {"as_before": _tail(n, k, p["percent"] / 100), "by_luck": None if p.get("nothing") is None else _tail(n, k, p["nothing"] / 100)}


def _judge(p: dict, after: Any, than: Any, above: Any) -> dict:
    """What it is judged on, from what the owner chose; what was not chosen is the usual. `above` stays None where there is no usual share and
    none was named."""
    usual = _bar(p)
    than = than or usual["than"]
    if than not in ("other", "level") or (than == "other" and not p.get("against")):
        raise L.LibraryError("invalid", "It can be held against a level, or against the rule it was compared with where there is one.")
    n = _typed(after, f"How many {p['of']} it is judged after", AFTER[p["of"]])
    level = _typed(above, "The share it has to beat" if p["of"] == "days" else "The average it has to beat", usual["above"])
    if not FEWEST <= n <= MOST or n != int(n):
        raise L.LibraryError("invalid", f"It is judged after {FEWEST} to {MOST:,} {p['of']}." if n == int(n) else f"It is judged after a whole number of {p['of']}, from {FEWEST} to {MOST:,}.")
    if level is not None and ((p["of"] == "days" and not 0 <= level < 100) or abs(level) > 1e6):
        raise L.LibraryError("invalid", "The share it has to beat is 0% to under 100%." if p["of"] == "days" else "The average it has to beat is an amount of dollars a trade.")
    return {"of": p["of"], "after": int(n), "than": than, "above": None if than == "other" else level}


def _typed(x: Any, what: str, usual: float | None) -> float | None:
    if x in (None, ""):
        return usual
    try:
        v = float(x)
    except (TypeError, ValueError):
        v = math.nan
    if not math.isfinite(v):
        raise L.LibraryError("invalid", f"{what} is a number, written with a point and without a comma: 2.5, not 2,5.")
    return v


NO_BAR = "It was asked about every day, so there are no other days it could be better than. Say what share of days it has to beat."


def _record(rid: str) -> dict:
    rec = L.record(rid)
    if rec is None:
        raise L.LibraryError("not_found", f"There is no result called {rid}.")
    return rec


def offer(rid: str, after: Any = None, than: Any = None, above: Any = None) -> dict:
    """GET /api/follow/offer/{rid}: whether this answer can be followed and, for what it would be judged on, what that can show."""
    rec = _record(rid)
    held = next((e["id"] for e in _all() if e["status"] == "active" and e["config"].get("source") == rid), None)
    if no := _refused(rec):
        return {**no, "held": held}
    p = past(rec)
    j = _judge(p, after, than, above)
    share = p["n"] / p["sessions"] if p.get("sessions") else None
    named = j["than"] == "other" or j["above"] is not None
    return {"can": True, "why": None, "idea": _idea(rec), "past": p, "judge": j, "usual": _bar(p), "rule": rule(j, _asked(rec) if p["of"] == "days" else None) if named else None,
            "chance": chance(rec, j) if named else None, "ask": None if named else NO_BAR, "weeks": math.ceil(j["after"] / share / 5) if share else None, "costs": costs(rec),
            "first": _first().isoformat(), "held": held}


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
    if no := _refused(rec):
        raise L.LibraryError("invalid", no["why"])
    p = past(rec)
    who = _asked(rec) if p["of"] == "days" else None
    judge = _judge(p, after, than, above)
    if judge["than"] == "level" and judge["above"] is None:
        raise L.LibraryError("invalid", NO_BAR)
    config = {"plan": {k: v for k, v in rec["plan"].items() if k != "period"}, "source": rid, "judge": judge, **(who or {})}
    mark, found = lambda c: FW._hash({k: v for k, v in c.items() if k != "source"}), []

    def same(rows: list[dict]) -> str | None:
        found.extend(r["id"] for r in rows if r["kind"] == KIND and r["status"] == "active" and mark(r["config"]) == mark(config))
        return found[0] if found else None
    words = " ".join(str(idea or "").split())[:IDEA] or _idea(rec)
    ex = FW.create(KIND, rec["symbol"], config, words, p, {"costs": costs(rec), "title": W.title(rec["plan"])}, unless=same)
    return {"id": ex["id"], "already": bool(found), "first": ex["first_session"]}


# ------------------------------------------------------------------------------------------------ the days since
def _kit(store):
    """The toolkit of the application where this is the application; in a collector that runs on its own, one that calculates in its own process."""
    from strata.plan.toolkit import Toolkit
    if "strata.api.app" in sys.modules:
        from strata.api import plan_api
        return plan_api._kit()
    return Toolkit(store, origin={"via": "website"})


class _Refused(Exception):
    """The days could not be calculated at all; the sentence says why."""


def _symbols(node) -> list[str]:
    from strata.plan import validate as V
    return [node.symbol, *sorted({s for _, n in V.walk(node) if isinstance(s := getattr(n, "symbol", None), str) and s} - {node.symbol})]


def _minutes(node) -> bool:
    from strata.plan import validate as V
    return V.uses_minutes(node) or (node.kind == "backtest" and bool(node.legs or node.positions))


def _stored(node, store) -> str:
    """What names everything that is stored of the instruments a plan reads: another text when any of it came or was put right."""
    return ";".join(f"{s}:{store.dataset_version(s)}" for s in _symbols(node))


def _daily(store, sym: str) -> set[date]:
    try:
        return set(store.read_daily(sym)["date"].to_list())
    except Exception:  # noqa: BLE001  (nothing of it is stored)
        return set()


def _vix(node, day: int = 0) -> set[int]:
    """On which sessions, counted from the one asked about, the plan reads the VIX (-1: the evening before). Later ones belong to an outcome
    that is still to come and are not named."""
    from strata.plan import schema as S, validate as V
    d = day + V._own_day(node)
    own = {d} if isinstance(node, S.Vix) else set()
    for _, n in V.children(node):
        got = _vix(n, d)
        own |= {x - k for x in got for k in range(node.sessions)} if isinstance(node, S.Rolling) else got
    return {x for x in own if x <= 0}


def _lacks(node, days: list[date], store) -> dict[date, str]:
    """{session: why} for the sessions of which a share price or a VIX value the plan reads is not stored, or stored for a part of the day only."""
    import polars as pl

    from strata.core import calendar as cal
    out: dict[date, str] = {}
    for sym in _symbols(node):
        daily, spans = _daily(store, sym), {}
        if _minutes(node):
            bars = store.read_bars(sym, "1m", days[0], days[-1])
            if not bars.is_empty():
                t = pl.col("ts").dt.convert_time_zone(str(cal.ET))
                bars = bars.with_columns(t.dt.date().alias("_d"), (t.dt.hour().cast(pl.Int32) * 60 + t.dt.minute().cast(pl.Int32)).alias("_m")).filter(pl.col("_m").is_between(570, 959))
                spans = {d: (int(x), int(y)) for d, x, y in bars.group_by("_d").agg(pl.col("_m").min().alias("a"), pl.col("_m").max().alias("b")).iter_rows()}
        for d in days:
            if d in out:
                continue
            if d not in daily:
                out[d] = f"no {sym} prices were stored" if d not in spans else f"the daily {sym} price was not stored"
            elif _minutes(node):
                o, c = ((x.hour * 60 + x.minute) for x in (y.astimezone(cal.ET) for y in cal.session_bounds(d)))
                if d not in spans:
                    out[d] = f"no one-minute {sym} prices were stored"
                elif (spans[d][0] - o) * 60 > LATE:
                    out[d] = f"the stored {sym} prices begin at {_clock(spans[d][0])} New York time"
                elif (c - spans[d][1] - 1) * 60 > LATE:
                    out[d] = f"the stored {sym} prices end at {_clock(spans[d][1] + 1)} New York time"
    from strata.plan import backtest as B, prices as P, starters as ST, validate as V
    # which option prices a strategy reads can depend on its days: asked for the days that are calculated
    mode = P.price_mode(node.model_copy(update={"period": node.period.model_copy(update={"start": days[0], "end": days[-1]})}), store)[0] if node.kind == "backtest" else None
    if mode in ("intraday", "end_of_day"):
        known = B.option_sessions(store, node.symbol, mode)[1]
        for d in days:  # a calculation ends with the last session that has option prices: of the later ones it does not say whether there was an entry
            if d not in out and (not known or d > known[-1]):
                out[d] = f"no option {'trades' if mode == 'intraday' else 'prices'} were stored"
    back = _vix(node) if V.uses_vix(node) and ST.stored(store)["symbols"].get("VIX") else set()
    if back:
        from datetime import timedelta
        have, line = _daily(store, "VIX"), cal.trading_days(days[0] - timedelta(days=10 + 2 * -min(back)), days[-1])
        at = {d: i for i, d in enumerate(line)}
        for d in days:
            gone = [k for k in sorted(back, reverse=True) if at[d] + k >= 0 and line[at[d] + k] not in have]
            if gone and d not in out:
                out[d] = f"the VIX of {'the day' if gone[0] == 0 else 'the day before' if gone[0] == -1 else 'an earlier day it looks at'} was not stored"
    return out


def _clock(m: int) -> str:
    return f"{m // 60}:{m % 60:02d}"


def _known_after(node) -> int:
    """How many sessions later the conditions of a question are known (0: on the day itself)."""
    from strata.plan import affected as AF
    parts = [node.where, *(g.where for g in getattr(node, "groups", None) or [])] if node.kind == "study" else []
    return max([AF._reach([c.model_dump(mode="json", by_alias=True) for c in part or []])[1] for part in parts], default=0)


def _ready(node, days: list[date], store, sealed: set[str], lacks: dict[date, str] | None = None) -> tuple[list[date], tuple[date, str] | None]:
    """The sessions that can be written down now, in order, and the first that has to wait with the reason: one whose prices are not all here
    is waited for while they may still come (one of the last SOON stored sessions)."""
    lacks = _lacks(node, days, store) if lacks is None else lacks
    daily, wait = _daily(store, node.symbol), _known_after(node)
    here = [d for d in days if d in daily]
    held = next(((d, lacks[d]) for d in days if d in lacks and d.isoformat() not in sealed and _recent(d, here)), None)
    ready = [d for d in days if held is None or d < held[0]]
    if wait:
        first = next((d for i, d in enumerate(ready) if i + wait >= len(ready) and d.isoformat() not in sealed), None)
        if first is not None:
            held, ready = (first, f"{LATER} {W._n(wait, 'session')} later"), [d for d in ready if d < first]
    return ready, held


def _recent(d: date, here: list[date]) -> bool:
    return sum(x > d for x in here) < SOON


def _splits(store, sym: str) -> list[date]:
    try:
        return sorted(r["ex_date"] for r in store.read_corporate_actions(sym).iter_rows(named=True) if r.get("action") == "split")
    except Exception:  # noqa: BLE001  (none is stored)
        return []


def evaluate(ex: dict, rep: dict, days: list[date], store) -> dict:
    """Calculate the days since it was frozen, write down the new ones, and say where it stands. `rep` is the report strata.research.forward
    has begun; `days` are the sessions that have closed since. A session is written down with what it gave or with the reason why it gave nothing."""
    from strata.plan.toolkit import ToolError
    from strata.research import forward as FW
    rep.update(status="evaluated", failed=None, held=None, result=(ex.get("latest") or {}).get("result"), newly_sealed=[], revisions_new=0)
    try:
        _write(ex, rep, days, store)
    except _Refused as e:
        rep["failed"] = str(e)
    except ToolError as e:
        rep["failed"] = checkup._why({"message": str(e), "problems": e.problems})
    if not _sealed(ex["id"]) and not rep["failed"]:
        rep["status"] = "awaiting_data"
    return FW._store(ex["id"], {**rep, **stands(ex)})


def _write(ex: dict, rep: dict, days: list[date], store) -> None:
    from strata.api import plan_api
    from strata.research import forward as FW
    cfg, eid = ex["config"], ex["id"]
    led = FW.ledger(eid)
    sealed = {e["session"] for e in led if e["kind"] == "session"}
    # after sessions whose two calculations did not agree the record goes on with nothing open: only what comes after them is calculated
    begun = max((str(e["body"]["from"]) for e in led if e["kind"] == "missing_data" and e["body"].get("from")), default="")
    days = [d for d in days if d.isoformat() >= begun]
    if not days:
        return
    kit = _kit(store)
    span = lambda a, b: {**cfg["plan"], "period": {"start": a.isoformat(), "end": b.isoformat()}}  # noqa: E731
    node = kit.parse(cfg["plan"])  # without its days: those may lie after everything that is stored
    lacks = _lacks(node, days, store)
    have, held = _ready(node, days, store, sealed, lacks)
    here = [d for d in days if d in _daily(store, node.symbol)]
    made: dict[tuple, dict] = {}

    def calc(part: list[date]) -> dict:
        a, b = part[0], part[-1]
        if (a, b) not in made:
            if len(made) >= TRIES:
                raise _Refused("The two calculations of these days do not agree everywhere, and it takes more than one look to find out where. Look again.")
            out = plan_api._run_from(kit, span(a, b), ex["name"], cfg["source"], [f"the days since {I.day_words(ex['first_session'])}, followed forward"], who="follow") or {}
            error = out.get("error") if isinstance(out.get("error"), dict) else None
            if error or not out.get("result_id"):
                raise _Refused(checkup._why(error or {"message": "These days could not be calculated."}))
            made[a, b] = L.record(out["result_id"])
        return made[a, b]

    def agrees(part: list[date]) -> bool:
        rec = calc(part)
        return I.confirmed(rec) or I.no_result(rec)

    def put(part: list[date], events: list[dict], result: str | None, replay: bool = True) -> None:
        """Into the record: the sessions `part` with what they gave."""
        new = [d for d in part if d.isoformat() not in sealed]
        if new:
            FW.note_engine(ex, new[0])
        fills = {_head(e["key"]): e["key"] for e in led if e["kind"] == "fill"}
        said = {(e["kind"], e["key"]): e["body"] for e in led if e["kind"] in ("missing_data", "signal")}
        for e in events:
            head, _, key = e["key"].partition("|") if e["key"].startswith("outcome|") else ("", "", e["key"])
            e["key"] = (head and "outcome|") + fills.get(key, key)
            e["body"] = said.get((e["kind"], e["key"]), e["body"])  # the reason once given stays
        done, revs = FW._reconcile(ex, part, set(part) & set(here), events, {"engine_version": rep["engine_version_now"], "sources": {"result": result} if result else {}}, replay=replay)
        rep["newly_sealed"] += done
        rep["revisions_new"] += len(revs)

    i, late = 0, []
    while i < len(have):
        if all(d in lacks for d in have[i:]):  # nothing of them can be calculated, and nothing was open before them
            put(have[i:], [_missing(d, f"session|{d.isoformat()}", lacks[d]) for d in have[i:]], None, replay=False)
            sealed |= {d.isoformat() for d in have[i:]}
            break
        part, rec, bad = have[i:], calc(have[i:]), None
        cuts = [k for s in _splits(store, node.symbol) if i < (k := sum(d < s for d in have)) < len(have)]
        if not agrees(part):
            bad = i + _agreeing(agrees, have, i, [*cuts, sum(d.isoformat() in sealed for d in have)])
            part = have[i:bad]
            if not cuts and have[bad].isoformat() not in sealed and _recent(have[bad], here):  # a price may still be put right
                held, have, bad = (have[bad], "its two calculations do not agree"), have[:bad], None
            rec = calc(part) if part else None
        if rec is not None:
            short, passed = _short(rec, node, [d for d in part if d not in lacks], store) if rec.get("kind") == "backtest" else ({}, [])
            wait = next((d for d in sorted(short) if d.isoformat() not in sealed and _recent(d, here)), None)
            if wait is not None:
                held, have = (wait, short[wait]), [d for d in have if d < wait]
                continue
            gone = {**{d: w for d, w in lacks.items() if d in part}, **short}
            events, more = _events(rec, cfg, node, part, gone, passed, have)
            events += _dropped(led, events, {d.isoformat(): gone.get(d) for d in part}, "exit" if rec.get("kind") == "backtest" else "observation")
            put(part, [*events, *(e for e in late if e["session"] in {d.isoformat() for d in part})], rec["result_id"])
            rep["result"], late, led = rec["result_id"], [*late, *more], FW.ledger(eid)
            sealed = {e["session"] for e in led if e["kind"] == "session"}
        if bad is None:
            break
        i = _restart(agrees, have, bad, cuts, lambda: TRIES - len(made))
        after = have[i] if i < len(have) else _next(have[-1])
        split = next((s for s in _splits(store, node.symbol) if have[bad] <= s <= after and i in cuts), None)
        why = f"the shares were split on {I.day_words(split.isoformat())}" if split else "the two calculations did not agree"
        body = {"why": "withheld", "from": after.isoformat()}
        lost = [{"session": d.isoformat(), "kind": "missing_data", "key": f"session|{d}", "body": {**body, "reason": why}} for d in have[bad:i] if d.isoformat() not in sealed]
        ends = [e for e in late if e["session"] not in sealed]
        closed = {e["key"] for e in [*led, *ends] if e["kind"] == "exit"} | {e["key"].partition("|")[2] for e in led if e["kind"] == "missing_data"}
        lost += [e for e in ends if have[bad].isoformat() <= e["session"] < after.isoformat()]
        lost += [{"session": have[bad].isoformat(), "kind": "missing_data", "key": f"outcome|{e['key']}", "body": {**body, "reason": f"{why} while the trade was open" if split else f"{why} on {I.day_words(have[bad].isoformat())}, while the trade was open"}}
                 for e in led if e["kind"] == "fill" and e["key"] not in closed and e["session"] < after.isoformat()]
        put(have[bad:i], lost, None, replay=False)
        led = FW.ledger(eid)
        sealed = {e["session"] for e in led if e["kind"] == "session"}
    rep["held"] = held and {"date": held[0].isoformat(), "why": held[1], "soon": held[1].startswith(LATER), "of": _stored(node, store)}  # soon: only a later session is waited for
    rep["awaiting_data"] = [d.isoformat() for d in days if d.isoformat() not in sealed][-60:]


def _next(d: date) -> date:
    from strata.core import calendar as cal
    return cal.next_trading_day(d)


def _agreeing(agrees, have: list[date], i: int, hints: list[int]) -> int:
    """How many sessions from the i-th on can be calculated together, when all of them cannot. `hints`: places where it is likely to break."""
    low, high = 0, len(have) - i
    for k in sorted({x - i + j for x in hints for j in (0, 1)}):
        if low < k < high:
            low, high = (k, high) if agrees(have[i:i + k]) else (low, k)
    while high - low > 1:
        k = (low + high) // 2
        low, high = (k, high) if agrees(have[i:i + k]) else (low, k)
    return low


def _restart(agrees, have: list[date], bad: int, cuts: list[int], left) -> int:
    """The first session after `bad` that can be calculated by itself; behind the next one the day of a split is tried."""
    for k in dict.fromkeys([bad + 1, *(c for c in cuts if c > bad), *range(bad + 2, len(have))]):
        if k < len(have) and (left() < 3 or agrees([have[k]])):  # no look goes on for ever: the rest is for the next one
            return k
    return len(have)


def _sealed(eid: str) -> list[dict]:
    from strata.research import forward as FW
    return FW.ledger(eid, {"session"})


def _by_price(node) -> bool:
    x = node.exits
    return any(getattr(x, k, None) is not None for k in ("profit_target", "stop_loss", "underlying_up", "underlying_down"))


def _held_days(t: dict, node, days: list[date]) -> list[date]:
    """The sessions whose prices decide a trade: that of its entry and that of its exit, and with a target or a stop each one between."""
    on, end = _trade_days(t)
    settled = str(t.get("exit_reason") or "") == "expiration"
    inside = [d for d in days if on <= d.isoformat() <= (end or "9")]
    return inside if _by_price(node) else [d for d in inside if d.isoformat() == on or (d.isoformat() == end and not settled)]


def _trade_days(t: dict) -> tuple[str, str]:
    end = str(t.get("exit_time") or "")[:10]
    return str(t.get("entry_date") or t.get("entry_time") or "")[:10], "" if t.get("exit_reason") in (None, "", "end_of_backtest", "end_of_data") else end


NOT_STORED = ("no option data", "stored only in part", "never downloaded", "a gap of the strikes stored", "no recorded price within five minutes")
NOT_ENDED = "still be open when the stored option prices end"  # the calculation takes no entry whose end it cannot see yet
IN_POSITION = "a position was already open"


def _short(rec: dict, node, days: list[date], store) -> tuple[dict[date, str], list[dict]]:
    """({session: why} for the sessions whose option prices the strategy needed and that are not stored, or only for a part of the day;
    the entries that were not taken on the other days: {"date", "key", "reason", "stored", "open"}; `open`: its end lies after the stored prices,
    so whether and how it was taken is only known later)."""
    from strata.plan import backtest as B
    trades = [*I._trades(rec), *(rec.get("_unresolved") or [])]
    used = (rec.get("prices") or {}).get("used")
    taken = {_trade_key(t) for t in trades}
    most = node.entry.max_open or 1
    spans = [(int(t["entry_ts"]), int(t["exit_ts"])) for t in trades if t.get("entry_ts") and t.get("exit_ts")]
    left = []
    for m in (rec.get("_raw") or {}).get("moments") or []:
        at = _stamp(m["date"], int(m["minute"]))
        key = f"{m['date']}|{m['position']}|{at}"
        if key in taken or date.fromisoformat(m["date"]) not in set(days):
            continue
        left.append({"date": m["date"], "key": key, "reason": IN_POSITION if sum(a <= at < b for a, b in spans) >= most else None})
    said = [x for x in (rec.get("entries") or {}).get("skipped") or [] if isinstance(x, dict) and x.get("reason") and IN_POSITION not in x["reason"]]
    cut = [x for x in said if int(x.get("count") or 0) > len(x.get("examples") or [])]  # a reason keeps its first dates only
    for m in left:
        if m["reason"] is None:
            m["reason"] = next((str(x["reason"]) for x in said if m["date"] in (x.get("examples") or [])), None) or _cut_reason(cut, m["date"])
        m["open"] = NOT_ENDED in (m["reason"] or "")
        m["stored"] = not any(w in (m["reason"] or "") for w in NOT_STORED)
    out: dict[date, str] = {}
    if used in ("intraday", "end_of_day"):
        need = {d for t in trades for d in _held_days(t, node, days)} | {date.fromisoformat(m["date"]) for m in left if m["reason"] != IN_POSITION}
        ds, _ = B.option_sessions(store, rec["symbol"], used)
        for d in sorted(need):
            if why := _option_gap(store, rec["symbol"], ds, used, d):
                out[d] = why
    return out, [m for m in left if date.fromisoformat(m["date"]) not in out]


def _cut_reason(cut: list[dict], day: str) -> str | None:
    """The reason of an entry whose date is not among the first ones a reason keeps: the one reason that has more dates than it names; of
    several, the one that belongs to the end of the stored prices when the day lies after every date it names."""
    if len(cut) == 1:
        return str(cut[0]["reason"])
    late = [x for x in cut if NOT_ENDED in x["reason"] and day > max(x["examples"])]
    return str(late[0]["reason"]) if late else None


def _trade_key(t: dict) -> str:
    """A trade by its moment and its position; not by its contract, which another price can move."""
    return f"{_trade_days(t)[0]}|{t.get('strategy') or ''}|{t.get('signal_ts') or t.get('entry_ts')}" + (f"#{t['lot']}" if (t.get("lot") or 1) != 1 else "")


def _stamp(day: str, minute: int) -> int:
    from datetime import datetime

    from strata.core import calendar as cal
    d = date.fromisoformat(day)
    return int(datetime(d.year, d.month, d.day, minute // 60, minute % 60, tzinfo=cal.ET).timestamp())


def _option_gap(store, sym: str, ds, used: str, d: date) -> str | None:
    """Why the option prices of a session are not all here, or None when they are."""
    import polars as pl

    from strata.core import calendar as cal
    if ds is None:
        return "no option prices were stored"
    if (store.session_states(ds).get(d.isoformat()) or {}).get("status") == "partial":
        return "the option prices were stored only in part"
    if used == "end_of_day":
        return None if d in set(store.option_days(sym, "quote", dataset=ds)) else "no option prices were stored"
    day = store.option_bar_index(sym, dataset=ds).filter((pl.col("date") == d) & (pl.col("status") == "ok"))
    if day.is_empty():
        return "no option trades were stored"
    end = cal.session_bounds(d)[1]
    when = day["fetched_at"].drop_nulls() if "fetched_at" in day.columns else day["date"].clear()
    if len(when):
        return "the option trades were stored before the day had ended" if when.max() < end else None
    bars = store.read_option_bars(sym, d, dataset=ds, columns=["ts"])  # imported: no moment of a download is known
    last = None if bars is None or bars.is_empty() else bars["ts"].max()
    if last is None or (end - last).total_seconds() > 3600:
        return "no option trades were stored" if last is None else f"the stored option trades end at {_clock((lambda x: x.hour * 60 + x.minute)(last.astimezone(cal.ET)))} New York time"
    return None


def _missing(d: Any, key: str, reason: str, why: str = "no_price") -> dict:
    return {"session": str(d)[:10], "kind": "missing_data", "key": key, "body": {"why": why, "reason": reason}}


def _events(rec: dict, cfg: dict, node, part: list[date], lacks: dict[date, str], passed: list[dict], have: list[date]) -> tuple[list[dict], list[dict]]:
    """(the outcomes of a calculated stretch of days as entries of the record, the exits that fall after it). `lacks`: its sessions without all
    their prices; nothing of such a session is taken from the calculation."""
    from strata.research import forward as FW
    days, gone = {d.isoformat() for d in part}, {d.isoformat(): w for d, w in lacks.items()}
    out = [_missing(d, f"session|{d}", w) for d, w in gone.items()]
    later: list[dict] = []
    if rec.get("kind") == "backtest":
        for t in [*I._trades(rec), *(rec.get("_unresolved") or [])]:
            on, end = _trade_days(t)
            if on not in days or on in gone:
                continue
            legs = [{"right": l.get("right") or "S", "strike": l.get("strike"), "expiration": l.get("expiration"), "side": l.get("side"), "price": _num(l.get("entry_price"))} for l in t.get("legs") or []]
            key = _trade_key(t)
            out.append({"session": on, "kind": "fill", "key": key, "body": {"position": t.get("strategy"), "time": t.get("entry_time"), "contracts": t.get("original_units") or t.get("units"), "legs": legs}})
            off = next((d.isoformat() for d in _held_days(t, node, part) if d.isoformat() in gone), None)
            if off:
                out.append(_missing(on, f"outcome|{key}", _on(gone[off], off, on)))
            elif end and t.get("pnl") is not None:
                e = {"session": end, "kind": "exit", "key": key, "body": {"entered": on, "time": t.get("exit_time"), "how": t.get("exit_reason"), "pnl": round(float(t["pnl"]), 2),
                                                                          "costs": round(float(t.get("commissions") or 0) + float(t.get("slippage") or 0), 2)}}
                if end in days:
                    out.append(e)
                elif end <= have[-1].isoformat():
                    later.append(e)
        for m in passed:
            reason = m["reason"] or "no trade could be taken; the calculated days say why"
            if m["open"]:
                out.append({"session": m["date"], "kind": "signal", "key": FW.OPEN + m["key"], "body": {"open": True, "reason": "its end lies after the stored prices"}})
            elif m["stored"]:
                out.append({"session": m["date"], "kind": "signal", "key": m["key"], "body": {"filled": False, "reason": reason}})
            else:
                out.append(_missing(m["date"], f"entry|{m['key']}", reason))
    else:
        from strata.plan import affected as AF
        asked, right = _days_of(rec, cfg.get("group"))
        other = _days_of(rec, cfg["against"])[1] if cfg.get("against") else {}
        ahead = AF._reach(cfg["plan"].get("measure") or {})[1]
        ahead = max([ahead, *(AF._reach(g.get("measure") or {})[1] for g in cfg["plan"].get("groups") or [])])
        for d in _undecided(rec, cfg.get("group")):
            if d in days and d not in gone:
                out.append(_missing(d, f"session|{d}", _structural(d) or "whether it counts could not be told from the stored prices"))
        line = [d.isoformat() for d in part]
        for d in asked:
            if d not in days or d in gone:
                continue
            out.append({"session": d, "kind": "condition", "key": d, "body": {"date": d}})
            i = line.index(d)
            reach = line[i:i + ahead + 1]
            off, due = next((x for x in reach if x in gone), None), i + ahead < len(line)
            if off:
                out.append(_missing(d, f"outcome|{d}", _on(gone[off], off, d)))
            elif d in right:
                out.append({"session": d, "kind": "observation", "key": d, "body": {"date": d, "right": right[d], **({"against": other.get(d)} if cfg.get("against") else {})}})
            elif due:
                out.append(_missing(d, f"outcome|{d}", next((w for x in reach if (w := _structural(x))), None) or "its outcome could not be told from the stored prices"))
    out.sort(key=lambda e: (e["session"], {"fill": 0, "condition": 0}.get(e["kind"], 1), str(e["body"].get("time") or ""), e["key"]))
    return out, later


def _dropped(led: list[dict], events: list[dict], days: dict[str, str | None], kind: str) -> list[dict]:
    """The days and trades that were written down without an outcome yet and are no longer in the calculation (a price was corrected since): no
    outcome of them will come."""
    opens = "fill" if kind == "exit" else "condition"
    now, known = {_head(e["key"]) for e in events if e["kind"] == opens}, {e["key"] for e in led if e["kind"] == kind}
    return [_missing(e["session"], f"outcome|{e['key']}", days[e["session"]] or f"its prices were corrected since, and {'the trade is no longer among those taken' if kind == 'exit' else 'the question is no longer about it'}")
            for e in led if e["kind"] == opens and e["session"] in days and _head(e["key"]) not in now and e["key"] not in known]


def _head(key: str) -> str:
    """The key of a trade without the contract that a record of an earlier version names in it."""
    return "|".join(key.split("|")[:3])


def _undecided(rec: dict, label: str | None) -> list[str]:
    """The sessions of which the calculation could not tell whether the question is about them."""
    return [str(d)[:10] for d in _part(rec, label).get("not_evaluable") or []]


def _structural(day: str) -> str | None:
    from strata.core import calendar as cal
    c = cal.session_bounds(date.fromisoformat(day))[1].astimezone(cal.ET)
    return f"the market closed early, at {_clock(c.hour * 60 + c.minute)} New York time" if c.hour < 16 else None


def _on(why: str, day: str, asked: str) -> str:
    """The reason of another session, said of the one that was asked about or on which the trade was entered."""
    return why if day == asked or "on " + I.day_words(day) in why else f"{why} on {I.day_words(day)}"


def _num(x: Any) -> float | None:
    return round(float(x), 4) if isinstance(x, (int, float)) else None


# ------------------------------------------------------------------------------------------------ where it stands, read off the record
def stands(ex: dict) -> dict:
    """{"counted", "tally", "state", "lead", "second", "why", "aside", "left_out", "days", ...}: from the entries alone. The verdict rests on the
    first N days that were asked about, in the order of the days (trades: the first N that were entered), once each of them has its outcome. One
    whose outcome cannot be known is named and the next takes its place. An outcome that is known before that of an earlier day is written down
    and does not count before it: what comes out one way sooner than the other would otherwise fill the first places."""
    from strata.research import forward as FW
    cfg, j = ex["config"], ex["config"]["judge"]
    led = FW.ledger(ex["id"])
    kind, opens = ("exit", "fill") if j["of"] == "trades" else ("observation", "condition")
    outcome = {e["key"]: e for e in led if e["kind"] == kind}
    gone = [e for e in led if e["kind"] == "missing_data"]
    lost = {e["key"][len(FW.OUTCOME):]: str(e["body"].get("reason") or "") for e in gone if e["key"].startswith(FW.OUTCOME)}
    line, left = [], [{"date": e["session"], "why": str(e["body"].get("reason") or "")} for e in gone if not e["key"].startswith(FW.OUTCOME)]
    told = {e["key"] for e in led if e["kind"] in ("fill", "signal")} | {e["key"].partition("|")[2] for e in gone}
    begun = [e for e in led if e["kind"] == opens or (e["kind"] == "signal" and e["key"].startswith(FW.OPEN) and e["key"][len(FW.OPEN):] not in told)]
    for e in sorted(begun, key=_placed):
        o = outcome.get(e["key"])
        if o is None and e["key"] in lost:
            left.append({"date": e["session"], "why": lost[e["key"]]})
        elif o is not None and j["than"] == "other" and o["body"].get("against") is None:
            left.append({"date": e["session"], "why": f"“{W._cap(cfg.get('against') or 'the other rule')}” has no outcome for it"})
        else:
            line.append((e, o))
    places = line[:j["after"]]
    n = next((i for i, (_, o) in enumerate(places) if o is None), len(places))  # up to the first that is still open
    first, done = [o for _, o in places[:n]], n >= j["after"]
    sealed = [e["session"] for e in led if e["kind"] == "session"]
    revised = [{"session": e["session"], "at": e["recorded_at"], "what": e["body"].get("what")} for e in led if e["kind"] == "revision"]
    absent = {x["date"] for x in left}
    out: dict = {"counted": sum(o is not None for _, o in line), "sessions": len(sealed), "first": sealed[0] if sealed else None, "last": max(sealed, default=None),
                 "waiting": sum(o is None for _, o in line), "running": sum(o is None for _, o in places), "early": sum(o is not None for _, o in places[n:]), "forward_sessions": len(sealed),
                 "missing": sorted({e["session"] for e in gone if e["key"].startswith("session|")}), "left_out": sorted(left, key=lambda x: x["date"]),
                 "late": sorted({r["session"] for r in revised if r["what"] == "appeared"} & absent),
                 "not_taken": [{"date": e["session"], "why": str(e["body"].get("reason") or "")} for e in led if e["kind"] == "signal" and not e["key"].startswith(FW.OPEN)],
                 "revisions": revised[-100:], "updated": next((e["body"].get("from_session") for e in reversed(led) if e["kind"] == "engine_change"), None)}
    if j["of"] == "trades":
        pnl = [float(e["body"]["pnl"]) for e in first]
        avg = math.fsum(pnl) / n if n else None
        out["tally"] = {"n": n, "net": round(math.fsum(pnl), 2), "average": None if avg is None else round(avg, 2), "won": sum(p > 0 for p in pnl)}
        out["days"] = [{"date": o["session"], "entered": e["session"], "pnl": o["body"]["pnl"], "how": o["body"]["how"], "judged": i < n} for i, (e, o) in enumerate(line) if o is not None]
        ok = n > 0 and _more(avg, j["above"])
    else:
        k = sum(bool(e["body"]["right"]) for e in first)
        out["tally"] = {"n": n, "k": k, "percent": 100 * k / n if n else None}
        if cfg.get("against"):
            pairs = [e for e in first if e["body"].get("against") is not None]
            b = sum(bool(e["body"]["against"]) for e in pairs)
            out["tally"]["against"] = {"label": cfg["against"], "k": b, "n": len(pairs), "percent": 100 * b / len(pairs) if pairs else None}
        out["days"] = [{"date": e["session"], "right": o["body"]["right"], "against": o["body"].get("against"), "judged": i < n} for i, (e, o) in enumerate(line) if o is not None]
        ok = n > 0 and (k > out["tally"]["against"]["k"] if j["than"] == "other" else _more(100 * k / n, j["above"]))
    out["state"] = ("passed" if ok else "failed") if done else "counting" if sealed else "waiting"
    until = places[-1][0]["session"] if done else None
    return {**out, **_said(ex, out), "aside": _aside([x for x in out["left_out"] if until is None or x["date"] <= until], out["late"])}


def _placed(e: dict) -> tuple:
    """The order in which days were asked about and trades were entered."""
    at = e["key"].removeprefix("open|").split("|")
    return e["session"], int(at[2].partition("#")[0]) if len(at) > 2 and at[2].partition("#")[0].isdigit() else 0, e["seq"]


def _aside(left: list[dict], late: list[str]) -> str | None:
    """The days that are not in the count, by date and with the reason, in one sentence; and that prices which came later changed nothing."""
    if not left:
        return None
    by: dict[str, list[str]] = {}
    for x in left:
        if x["date"] not in (days := by.setdefault(x["why"], [])):
            days.append(x["date"])
    said = "; ".join(f"{_dates(days)} ({why})" for why, days in by.items())
    late = [d for d in late if any(d in days for days in by.values())]
    return f"Left out: {said}." + (f" Prices of {_dates(late)} have come since, and the record stays as it was written." if late else "")


def _dates(days: list[str]) -> str:
    """Days in words; sessions that follow each other as a stretch."""
    from strata.core import calendar as cal
    runs: list[list[str]] = []
    for d in sorted(set(days)):
        if runs and cal.next_trading_day(date.fromisoformat(runs[-1][-1])).isoformat() == d:
            runs[-1].append(d)
        else:
            runs.append([d])
    said = [x for r in runs for x in ([I.day_words(r[0]) + " to " + I.day_words(r[-1])] if len(r) > 2 else [I.day_words(d) for d in r])]
    return W._and(said[:6] + ([f"{len(said) - 6:,} more"] if len(said) > 6 else []))


def _said(ex: dict, s: dict) -> dict:
    cfg, j, t = ex["config"], ex["config"]["judge"], s["tally"]
    left, one = j["after"] - t["n"], j["of"][:-1]
    runs = _runs(s["running"], s["early"], one)
    if s["state"] == "waiting" or not t["n"]:
        when = f"The first day that can count is {I.day_words(ex['first_session'])}." if s["state"] == "waiting" else f"{W._n(s['sessions'], 'session')} since {I.day_words(ex['first_session'])}, and none gave {'a finished trade' if one == 'trade' else 'a day that counts'}{' yet' if s['running'] else ''}."
        return {"lead": "Nothing has been counted yet.", "second": when, "why": runs}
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
        why = f"It is judged after {j['after']:,} {j['of']}, not before: {left:,} to go." + (f" {runs}" if runs else "")
    elif s["counted"] > t["n"]:
        why = f"{W._n(s['counted'] - t['n'], 'later ' + one)} {'is' if s['counted'] - t['n'] == 1 else 'are'} written down too and {'does' if s['counted'] - t['n'] == 1 else 'do'} not change this."
    return {"lead": lead, "second": second, "why": why}


def _runs(running: int, early: int, one: str) -> str | None:
    """What has begun and has no outcome yet, and what is known already of later ones."""
    if not running:
        return None
    said = f"{W._n(running, one)} {'has' if running == 1 else 'have'} begun and {'is' if running == 1 else 'are'} not decided yet"
    if early:
        said += f"; {early:,} after {'it' if running == 1 else 'the first of them'} {'is' if early == 1 else 'are'} decided already and {'counts' if early == 1 else 'count'} once {'it is' if running == 1 else 'those before are'}"
    return said + "."


# ------------------------------------------------------------------------------------------------ for the pages
def _public(ex: dict) -> dict:
    cfg, r = ex["config"], ex.get("latest") or {}
    now = {**r, **stands(ex)}
    return {"id": ex["id"], "idea": ex["name"], "title": (ex.get("assumptions") or {}).get("title"), "symbol": ex["symbol"], "active": ex["status"] == "active", "frozen": ex["activated_at"],
            "first_session": ex["first_session"], "source": cfg["source"], "judge": cfg["judge"], "against": cfg.get("against"), "rule": rule(cfg["judge"], cfg),
            "costs": (ex.get("assumptions") or {}).get("costs"), "past": ex.get("benchmark") or {}, "engine": ex.get("engine_version"), "evaluated": r.get("evaluated_at"),
            **{k: now.get(k) for k in ("state", "lead", "second", "why", "aside", "tally", "counted", "sessions", "first", "last", "waiting", "result", "failed", "awaiting_data")},
            "held_back": {k: r["held"][k] for k in ("date", "why", "soon")} if r.get("held") and ex["status"] == "active" else None}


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
            node = _kit(store).parse(ex["config"]["plan"])
            can = _ready(node, days, store, {d.isoformat() for d in days} - {d.isoformat() for d in rest})[0]
            held = (ex.get("latest") or {}).get("held")
            if held and held.get("of") == _stored(node, store):  # looked at already, and nothing was stored since: what held it back still does
                can = [d for d in can if d.isoformat() < held["date"]]
            ready = len(set(can) & set(rest))
        except Exception:  # noqa: BLE001  (its symbol is no longer stored: counting them says so)
            ready = len(rest)
    said = ("days", "missing", "left_out", "late", "not_taken", "revisions", "updated", "running", "early")
    return {**_public(ex), **{k: s[k] for k in said}, "sound": chain["ok"], "entries": chain["entries"],
            "to_write": len(rest), "ready": ready,
            "plan": ex["config"]["plan"], "hash": ex["config_hash"]}


def look(eid: str, store) -> dict:
    """POST /api/follow/{id}/look: write down the days whose prices have come since. Nothing is fetched. An idea that was stopped keeps its record
    as it is."""
    from strata.research import forward as FW
    if not one(eid)["active"]:
        return one(eid, store)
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
