"""Do the answers saved here still hold? What stands behind the page "Check the numbers".

Two kinds of answers are calculated again and set beside what was said before:

- the owner's own: saved results made by an earlier version of the calculation, or on prices that have grown or were corrected since;
- the known ones (known_answers.json): questions whose answers stand in the documents of Strata 13 because a separate program had worked
  them out from the same raw files. Their periods are fixed, so on the same prices the same counts must come out.

An old record is never touched. A new calculation is stored beside it and names it, exactly as "Run it again" on a result's page does, and
what came out differently is read off the two stored records (strata.plan.drift). One check runs at a time, on one worker, so a question
asked meanwhile is answered beside it; it is in the list of what Strata is doing and can be stopped there. An answer that is already up to
date is passed over, so a check that was stopped goes on where it was.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from strata.core import calendar as cal
from strata.plan import drift, insight as I, library as L, work
from strata.plan import words as W

log = logging.getLogger("strata.plan")

KNOWN = Path(__file__).with_name("known_answers.json")
CAN_CHANGE = ("affected", "data", "recheck")   # the levels of strata.plan.affected at which a new run may say something else
LEVELS = (*CAN_CHANGE, "report", "older", "unknown")
KIND = "check"
LOOK_SECONDS = 1.5   # what laying records side by side may take in one request; the page asks again for the rest
OTHERWISE = "This version of the calculation does not accept it the way it was written down."

_said: dict[tuple[str, str], dict] = {}   # (earlier id, later id) -> what differs; records never change
_failed: dict[str, str] = {}              # result id, or known id -> why it could not be calculated again
_one = threading.Lock()
_thread: threading.Thread | None = None


# ------------------------------------------------------------------------------------------------ the owner's earlier answers
def _facts(rid: str) -> dict:
    p = L.results_dir() / f"{rid}.json"
    sig = L._stat(p)
    return (L._record_facts(p, sig) if sig is not None else None) or {}


def _earlier_looks(items: list[dict]) -> set[str]:
    """What looks at a followed idea calculated, all but the latest look of each idea: each calculates the plan up to its day, and none of them was asked."""
    from strata.plan import follow
    looks = sorted((e for e in items if (e.get("_origin") or {}).get("by") == "follow"), key=lambda e: (str(e["created"]), _facts(e["_id"]).get("stored") or 0))
    if not looks:
        return set()
    now = {str((x.get("latest") or {}).get("result")) for x in follow._all()}
    stand = {e.get("_again") or e["_id"] for e in looks if e["_id"] in now}
    last = {of: e["_id"] for e in looks if (of := e.get("_again") or e["_id"]) not in stand}   # of an idea whose record is not here: its newest look
    return {e["_id"] for e in looks} - now - set(last.values())


def _by_plan() -> dict[str, list[dict]]:
    """The saved results of each plan, the earliest first; of a followed idea only what its latest look calculated."""
    out: dict[str, list[dict]] = {}
    items = L._all()[0]
    passed = _earlier_looks(items)
    for e in items:
        if e["kind"] in ("study", "backtest") and e["_id"] not in passed and (same := _facts(e["_id"]).get("same")):
            out.setdefault(same, []).append(e)
    for es in out.values():
        es.sort(key=lambda e: (str(e["created"]), _facts(e["_id"]).get("stored") or 0, e["_id"]))  # two of one second: in the order they were stored
    return out


def _level(e: dict) -> str | None:
    s = e.get("stale")
    return None if not s else s.get("level") if s.get("level") in LEVELS else "unknown"


def _may(stale: dict | None, level: str | None) -> bool:
    """Whether a new run may say something else: a correction or other prices reach it, or it did not keep which prices it used."""
    return level in CAN_CHANGE or bool((stale or {}).get("untold"))


def _row(e: dict) -> dict:
    f = _facts(e["_id"])
    return {"id": e["_id"], "href": e["href"], "title": e["title"], "question": e.get("question") or "", "created": e["created"], "kind": e["kind"],
            "status": e["status"], "said": f.get("short") or f.get("figure") or ""}


def _difference(a: str, b: str, until: float) -> dict | None:
    """What differs between two stored results of one plan; None when there was no time left to look."""
    if (a, b) not in _said:
        if time.monotonic() > until:
            return None
        try:
            then, now = L.record(a), L.record(b)
            d = drift.between(then, now)
            _said[(a, b)] = d or _unlike(then, now)
        except Exception:  # noqa: BLE001  (two records that cannot be laid side by side are listed without it, never hidden)
            log.exception("the difference between %s and %s", a, b)
            _said[(a, b)] = {"words": "The two could not be compared day by day.", "differs": None, "rows": []}
    return _said[(a, b)]


def _unlike(then: dict, now: dict) -> dict:
    """What is said of two results that cannot be laid side by side. `differs` is None where there is nothing to compare: that is not "the same"."""
    held = lambda r: not (I.confirmed(r) or I.no_result(r))  # noqa: E731
    if held(then) and held(now):
        return {"words": "Both were withheld: their two calculations did not agree, so neither shows a figure.", "differs": None, "rows": []}
    if held(then):
        return {"words": "The earlier one was withheld because its two calculations did not agree. They agree now.", "differs": True, "apart": ["conclusion"], "rows": []}
    if held(now):
        return {"words": "The new one is withheld: its two calculations did not agree, so it shows no figures.", "differs": True, "apart": ["conclusion"], "rows": []}
    return {"words": "They are results of two kinds and cannot be compared day by day.", "differs": None, "rows": []}


def _differs(d: dict | None) -> bool | None:
    return None if d is None else d["differs"] if "differs" in d else bool(d["apart"])


def older(until: float | None = None) -> dict:
    """The saved answers whose newest calculation is not a current one ("open"), and those that were calculated again since, with what
    came out differently ("done"). Of several results of one plan the newest stands for it."""
    until = time.monotonic() + LOOK_SECONDS if until is None else until
    rows, count = [], 0
    for es in _by_plan().values():
        count += 1
        last, level = es[-1], _level(es[-1])
        if level is not None:
            stale = last["stale"]
            rows.append({**_row(last), "state": "open", "level": level, "stale": stale, "can_change": _may(stale, level), "can_rerun": bool(stale.get("can_rerun", True)),
                         "failed": _failed.get(last["_id"])})
            continue
        before = next((e for e in reversed(es[:-1]) if _level(e) is not None), None)
        if before is not None:
            d = _difference(before["_id"], last["_id"], until)
            rows.append({**_row(before), "state": "done", "level": _level(before), "now": _row(last), "differs": _differs(d), "words": (d or {}).get("words"),
                         "apart": (d or {}).get("apart") or [], "listed": bool((d or {}).get("rows"))})
    rows.sort(key=lambda r: str(r["created"]), reverse=True)
    first = ("conclusion", "days", "groups", "figures", "ranges")   # of those that were calculated again, what changes the reading comes first
    rows.sort(key=lambda r: (min((first.index(x) for x in r["apart"]), default=len(first)) if r["state"] == "done" else not r["can_change"], LEVELS.index(r["level"])))
    todo = [r for r in rows if r["state"] == "open" and r["can_rerun"]]  # one that is out of date only by the days another result gave it would say the same
    return {"rows": rows, "saved": count, "can_change": sum(r["can_change"] for r in todo), "open": len(todo),
            # of those that can change, the ones that did not keep which prices they used; and those whose figures stand while a new run says more
            "untold": sum(r["can_change"] and r["level"] not in CAN_CHANGE for r in todo), "report": sum(r["level"] == "report" and not r["can_change"] for r in todo),
            "kept": sum(r["state"] == "open" for r in rows) - len(todo), "seconds": round(sum(_took(r["id"]) for r in todo), 1)}


def _took(rid: str) -> float:
    return float(_facts(rid).get("took") or 0)


def difference(rid: str, than: str) -> dict:
    """GET /api/lib/results/{rid}/drift/{than}: what came out differently in `rid`, against the earlier result `than` of the same plan."""
    a, b = _facts(L.check_id(than)), _facts(L.check_id(rid))
    if not a or not b:
        raise L.LibraryError("not_found", "There is no such result in the library.")
    if not a.get("same") or a["same"] != b.get("same"):
        raise L.LibraryError("invalid", "These are results of two different plans: set them side by side instead.")
    d = _difference(than, rid, time.monotonic() + 60)
    return {**d, "differs": _differs(d)}


# ------------------------------------------------------------------------------------------------ the known answers
_known: dict = {}


def known_answers() -> dict:
    """known_answers.json, with the text by which each plan's stored results are found."""
    at = KNOWN.stat().st_mtime
    if _known.get("at") != (str(KNOWN), at):
        doc = json.loads(KNOWN.read_text())
        for a in doc["answers"]:
            a["same"] = L._plan_key(a["plan"])
        _known.update(at=(str(KNOWN), at), doc=doc)
    return _known["doc"]


def got(rec: dict) -> dict:
    """The counts of a stored result by the names known_answers.json gives them."""
    f = rec.get("figures") or {}
    if rec.get("kind") == "backtest":
        out = {"trades": f.get("trades"), "net": round(float(f.get("net_pnl") or 0), 2)}
        ways = f.get("by_exit_reason") or {}
        return {**out, "targets": (ways.get("target") or {}).get("trades", 0), "stops": (ways.get("stop") or {}).get("trades", 0)}
    if rec.get("asset_class") == "future":
        side = f.get("long") or f.get("short") or {}
        return {k: side.get(k) for k in ("entries", "target_first", "stop_first", "both_in_one_bar", "neither")}
    first = (I.study_measures(rec) or [{}])[0]
    groups = [g.get("figure") or {} for g in first.get("groups") or []] or [first.get("figure") or {}]
    if groups[0].get("type") == "race":
        return {k: groups[0].get(of) for k, of in (("first", "a_first"), ("second", "b_first"), ("same_minute", "same_minute"), ("neither", "neither"))}
    return {k: v for i, g in enumerate(groups, 1) for k, v in ((f"k{i}", g.get("k")), (f"n{i}", g.get("n")))}


def _filled(says: str, values: dict) -> str:
    """An answer in words: "720 trades, −$9,557.10"."""
    return says.format(**{k: "unknown" if v is None else W.money(v, True) if k == "net" else f"{v:,}" for k, v in values.items()})


def _lacks(a: dict, have: dict, futures: Callable[[], list[dict]]) -> str | None:
    """What is not stored here that the question needs, or None. Prices of another period cannot answer it: its counts belong to its period."""
    plan = a["plan"]
    first, last = plan["period"]["start"], plan["period"]["end"]
    if a["group"] == "futures":
        root = plan["symbol"]
        found = [s for s in futures() if s["root"] == root and s["res"] == f"{plan['bar_minutes']}m" and s["first_trade_date"] and not s["synthetic"]]
        if not found:
            return f"It needs {root} one-minute bars, {I.day_words(first)} to {I.day_words(last)}. The Futures page can load the sample that has them."
        if not any(_covers(s["first_trade_date"], s["last_trade_date"], first, last) for s in found):
            s = max(found, key=lambda s: s["trade_dates"])
            return f"It needs {root} one-minute bars, {I.day_words(first)} to {I.day_words(last)}; {I.day_words(s['first_trade_date'])} to {I.day_words(s['last_trade_date'])} are stored."
        return None
    held = (have.get("symbols") or {}).get(plan["symbol"]) or {}
    what = {"daily": "daily prices", "minutes": "one-minute prices", "options": "recorded option trades"}
    for need in a["needs"]:
        r = held.get(need)
        if not r:
            return f"It needs {plan['symbol']} {what[need]} from {I.day_words(first)}; none are stored."
        if not _covers(r[0], r[1], first, last):
            return f"It needs {plan['symbol']} {what[need]}, {I.day_words(first)} to {I.day_words(last)}; {I.day_words(r[0])} to {I.day_words(r[1])} are stored."
    return None


def _covers(a: str, b: str, first: str, last: str) -> bool:
    """Whether what is stored from `a` to `b` holds every session of a period: a holiday or a weekend at its ends holds none."""
    from datetime import date, timedelta
    a, b, first, last = (date.fromisoformat(str(x)[:10]) for x in (a, b, first, last))
    week = timedelta(days=9)  # no market was closed for longer
    return a <= next(iter(cal.trading_days(first, first + week)), first) and b >= next(iter(cal.trading_days(last - week, last)[::-1]), last)


def known(have: dict, futures: Callable[[], list[dict]]) -> dict:
    """Each known answer: what must come out, and what a current calculation on the prices stored here said."""
    doc, by, rows = known_answers(), _by_plan(), []
    for a in doc["answers"]:
        last = next((e for e in reversed(by.get(a["same"]) or []) if _level(e) is None), None)
        row = {"id": a["id"], "group": a["group"], "question": a["question"], "should": _filled(a["says"], a["expect"]), "is": None, "result": None,
               "lacks": None, "failed": None}
        if last is not None:
            rec = L.record(last["_id"])
            if I.confirmed(rec) or I.no_result(rec):
                values = got(rec)
                row.update(state="same" if all(values.get(k) == v for k, v in a["expect"].items()) else "differs", **{"is": _filled(a["says"], {**dict.fromkeys(a["expect"]), **values})})
            else:
                row.update(state="withheld", **{"is": "withheld: its two calculations did not agree"})
            row["result"] = {"id": last["_id"], "href": last["href"], "created": last["created"]}
        elif lacks := _lacks(a, have, futures):
            row.update(state="lacking", lacks=lacks)
        else:
            row.update(state="open", failed=_failed.get(a["id"]))
        rows.append(row)
    n = {s: sum(r["state"] == s for r in rows) for s in ("same", "differs", "withheld", "open", "lacking")}
    return {"recorded": doc["recorded"], "rows": rows, **n}


# ------------------------------------------------------------------------------------------------ calculating again
def running() -> dict | None:
    """The check under way, as the list of what Strata is doing has it, or None."""
    return next((w for w in work.listing() if w["kind"] == KIND and w["status"] == "running"), None)


def start(what: str, scope: str, have: dict, futures: Callable[[], list[dict]], kit: Callable[[], Any], again: Callable[..., dict | None]) -> dict:
    """Calculate the open answers again, one after the other, in the background. `what` is "older" (`scope` "can_change" or "all") or
    "known". `kit()` is the toolkit of this server, `again(kit, plan, question, source)` runs a plan as the next calculation of a stored
    result. {"started": how many} , or a LibraryError when a check is already running or there is nothing to do."""
    global _thread
    with _one:
        if (_thread is not None and _thread.is_alive()) or running() is not None:
            raise L.LibraryError("busy", "A check is already running. It can be stopped here or in the list at the side.")
        if what == "older":
            jobs = [(r["id"], r["title"]) for r in older()["rows"] if r["state"] == "open" and r["can_rerun"] and (scope == "all" or r["can_change"])]
            title = "Your earlier answers, calculated again"
        elif what == "known":
            jobs = [(r["id"], r["question"]) for r in known(have, futures)["rows"] if r["state"] == "open"]
            title = "Questions with a known answer"
        else:
            raise L.LibraryError("invalid", "`what` is older or known.")
        if not jobs:
            raise L.LibraryError("nothing", "There is nothing to calculate again.")
        w = work.begin(KIND, title, by="page", total=len(jobs), href="/check")
        _thread = threading.Thread(target=_go, args=(w, what, jobs, kit, again), daemon=True, name="strata-check")
        _thread.start()
    return {"started": len(jobs), "work": w.id}


def owners(text: str) -> str:
    """A refusal of the toolkit, for the owner to read. It is written for the assistant that sent the plan: what it tells the assistant to do, and what
    only the assistant can look up, is left out; what stands in the way stays."""
    kept = []
    for said in re.split(r"(?<=[.!?])\s+", text.strip()):
        if to_assistant := re.search(r"\b(?:tell|ask) the user\b", said, re.I):
            head = re.sub(r"(?:[:;,]\s*)?\bdo not guess\s*$", "", said[:to_assistant.start()].rpartition(":")[0], flags=re.I)
            said = f"{head}{')' * (head.count('(') - head.count(')'))}." if head.strip() else ""
        if said and not re.search(r'`|\{"|\b[a-z]+_[a-z_]+\b|\bthe user\b', said):
            kept.append(said)
    return " ".join(kept) or OTHERWISE


def _why(error: dict) -> str:
    """What stands in the way: the first thing wrong with the plan when the toolkit names one, or its sentence."""
    first = next((str(p.get("message") or "") for p in error.get("problems") or [] if isinstance(p, dict)), "")
    return owners(first or str(error.get("message") or "It could not be calculated."))


def _go(w: work.Work, what: str, jobs: list[tuple[str, str]], kit: Callable[[], Any], again: Callable[..., dict | None]) -> None:
    done, wrong = 0, 0
    try:
        tk = kit()
        plans = {a["id"]: a for a in known_answers()["answers"]} if what == "known" else {}
        with work.doing(w), tk.made_by("check"):
            for one, title in jobs:
                if w.stopping():
                    break
                w.step(done=done, now=title)
                _failed.pop(one, None)
                if what == "known":
                    a = plans[one]
                    out = tk.call("run_backtest" if "backtest" in a["plan"]["kind"] else "run_study", {"plan": a["plan"], "question": a["question"]})
                else:
                    rec = L.record(one)
                    out = again(tk, rec["plan"], rec.get("question"), one) or {"error": {"message": "This version cannot read the plan of this result."}}
                error = out.get("error") if isinstance(out, dict) else None
                if isinstance(error, dict):
                    if error.get("kind") == "stopped":
                        break
                    _failed[one] = _why(error)
                    wrong += 1
                done += 1
                w.step(done=done, result=out.get("result_id"))
    except Exception as e:  # noqa: BLE001  (said in the list of what Strata is doing; the next check goes on with what is left)
        log.exception("a check of the saved answers ended")
        w.end("failed", f"It ended after {done} of {len(jobs)}: {type(e).__name__}.")
        return
    if done < len(jobs):
        w.end("stopped", f"{done} of {len(jobs)} were calculated again.")
    else:
        w.end("finished", f"{W._n(wrong, 'answer')} could not be calculated again." if wrong else None)


def report(have: dict, futures: Callable[[], list[dict]]) -> dict:
    """GET /api/checkup."""
    now = running()
    return {"running": now and {k: now.get(k) for k in ("id", "title", "done", "total", "now", "started", "stopping")}, "older": older(), "known": known(have, futures)}
