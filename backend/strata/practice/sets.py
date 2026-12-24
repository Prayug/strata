"""A set of hidden sessions from its draw to its last decision: the only module that decides what may be told, and when.

A set is a folder, <data>/practice/<id>/, and what is in it is all there is to know about it:

    set.json          how it was drawn, with its dates: written once, never told while a round is open
    shown-<n>.json    round n was looked at
    decision-<n>.json the decision, written once, before its outcome is calculated
    outcome-<n>.json  both sides of the day; calculated again when it is missing
    note-<n>.json     what the owner wrote afterwards
    stopped.json      the set was ended early

Rounds are decided in order: the first one without a decision is the current one, wherever the server was stopped. Two unfinished sets never hold the same date, whatever
their symbols: the end of a round in one would tell the future of the other.
"""
from __future__ import annotations

import json
import logging
import os
import re
import secrets
import threading
import time
import traceback
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from itertools import takewhile
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from strata.config import ENGINE_VERSION, get_settings
from strata.futures import plan as FP
from strata.futures import sessions
from strata.practice import bars, draw, keep, outcome, settings
from strata.practice.settings import SESSIONS, moments
from strata.practice.words import WEEKDAYS, capital, few, many, month, would

log = logging.getLogger("strata.practice")
ID, FILE = re.compile(r"p[0-9a-f]{12}"), re.compile(r"(shown|decision|outcome|note)-(\d{1,2})\.json")
CHOICES, ORDERS, MOST_ROUNDS = ("long", "short", "skip"), ("random", "in_a_row"), 20
AFTER = timedelta(minutes=30)  # how far past the flat time a decided day is drawn
UNREADABLE = "This decision is on the disk but can no longer be read, so the round is counted without a result."
FAULT = "The result of this day could not be calculated just now. Your decision is recorded. Open the round again to try once more."


class Refusal(Exception):
    """An answer that is not the one asked for. The message is printed as it is; `more` goes beside it. Neither may ever name a date before its decision."""

    def __init__(self, status: int, kind: str, message: str, **more: Any):
        super().__init__(message)
        self.status, self.kind, self.more = status, kind, more


def fault(e: BaseException) -> None:
    """Log that something broke and where in the code, never what the error says: its text can hold a date or a contract."""
    at = traceback.extract_tb(e.__traceback__)[-1]
    log.error("practice: %s in %s line %s", type(e).__name__, Path(at.filename).name, at.lineno)


def new_id() -> str:
    return "p" + secrets.token_hex(6)


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def root() -> Path:
    return Path(get_settings().data_dir) / "practice"


# ----------------------------------------------------------------------------- a set as its folder holds it
@dataclass
class Kept:
    id: str
    folder: Path
    meta: dict
    shown: dict[int, dict]
    decisions: dict[int, dict]
    outcomes: dict[int, dict]
    notes: dict[int, dict]
    stopped: dict | None

    def __post_init__(self):
        self.dates = [date.fromisoformat(d) for d in self.meta["dates"]]
        self.open = [n for n in range(1, len(self.dates) + 1) if n not in self.decisions]
        self.state = "finished" if not self.open else "stopped" if self.stopped is not None else "in_progress"
        self.current = self.open[0] if self.state == "in_progress" else None


_KEPT: dict[str, tuple[int, Kept]] = {}
_LOCKS = [threading.Lock() for _ in range(32)]


def forget() -> None:
    _KEPT.clear()


def _load(path: Path) -> dict | None:
    try:
        got = json.loads(path.read_text(encoding="utf-8"))
        return got if isinstance(got, dict) else None
    except (OSError, ValueError):
        return None


def _slim(o: dict) -> dict:
    """An outcome without the worth of the trades at every bar, which only the account answer needs."""
    return {k: _slim(v) if k in ("long", "short", "other_order") and v else v for k, v in o.items() if k != "marks"}


def _read(folder: Path) -> Kept | None:
    """The set in this folder; None when it holds none. Kept in memory until the folder changes; one that has changed in the last seconds is read again each time,
    because two changes can carry the same time."""
    stamp = folder.stat().st_mtime_ns
    had = _KEPT.get(str(folder))
    if had and had[0] == stamp:
        return had[1]
    meta = _load(folder / "set.json")
    if meta is None:
        return None
    got: dict[str, dict[int, dict]] = {"shown": {}, "decision": {}, "outcome": {}, "note": {}}
    names = os.listdir(folder)
    for m in filter(None, map(FILE.fullmatch, names)):
        kind, n, read = m.group(1), int(m.group(2)), _load(folder / m.group())
        if kind == "outcome":
            if read is not None:
                got[kind][n] = _slim(read)
        else:  # that it is there counts, even if it cannot be read: a decision is never taken twice
            got[kind][n] = read or ({"choice": None} if kind == "decision" else {})
    k = Kept(folder.name, folder, meta, got["shown"], got["decision"], got["outcome"], got["note"], (_load(folder / "stopped.json") or {}) if "stopped.json" in names else None)
    if time.time_ns() - stamp > 2_000_000_000:
        _KEPT[str(folder)] = (stamp, k)
    return k


def all_sets() -> list[Kept]:
    """Every set, the newest first."""
    base = root()
    if not base.is_dir():
        return []
    got = [_read(base / name) for name in os.listdir(base) if ID.fullmatch(name)]
    return sorted((k for k in got if k), key=lambda k: (k.meta["created"], k.id), reverse=True)


def get(id_: str) -> Kept:
    folder = root() / id_ if ID.fullmatch(id_) else None
    k = _read(folder) if folder is not None and folder.is_dir() else None
    if k is None:
        raise Refusal(404, "not_found", "There is no such practice set.")
    return k


# ----------------------------------------------------------------------------- which dates are free
@dataclass
class Pool:
    dates: list[tuple[date, str | None]]  # every stored date, and why it is left out
    eligible: list[date]
    marks: dict[date, str]                # "seen" or "partly_seen"
    waiting: set[date]                    # undecided in a set that goes on: never told, only how many
    parts: list[list[date]]               # the dates that may be drawn, in unbroken stretches


def _marks(price: str, session: str, sets: list[Kept]) -> dict[date, str]:
    """What the owner has seen of each date of this price. A round that is still open is not counted: the counts would tell what kind of day it is."""
    out: dict[date, str] = {}
    for k in sets:
        if k.meta["prices"]["price"] != price:
            continue
        for n, d in enumerate(k.dates, 1):
            if n in k.decisions and k.meta["settings"]["session"] == session:
                out[d] = "seen"
            elif n in k.decisions or k.state == "stopped" and n in k.shown:
                out.setdefault(d, "partly_seen")
    return out


def _pool(p: bars.Prices, s: dict, repeats: bool) -> Pool:
    sets = all_sets()
    marks = _marks(p.price, s["session"], sets)
    waiting = {k.dates[n - 1] for k in sets if k.state == "in_progress" for n in k.open}
    failed = {k.dates[n - 1] for k in sets if k.meta["prices"]["price"] == p.price and k.meta["settings"]["session"] == s["session"]
              for n, o in k.outcomes.items() if n in k.decisions and o.get("why") == "not_calculated"}
    stored, clock = bars.dates(p, s), datetime.fromisoformat(now())
    running = {d for d, _ in takewhile(lambda x: sessions.session_span(x[0])[1] > clock, reversed(stored))}  # its bars may still be arriving, and it is not a past session
    dates = [(d, "not_calculated" if why is None and d in failed else "not_over" if d in running else why) for d, why in stored]
    eligible = [d for d, why in dates if why is None]
    marks = {d: marks[d] for d in eligible if d in marks}
    return Pool(dates, eligible, marks, waiting, draw.stretches(dates, {d for d in eligible if repeats or d not in marks}))


def _too_few(u: Pool, count: int, order: str, repeats: bool) -> str | None:
    """Why no set can be drawn, and what can be done; None when one can. Said from how many dates wait in other sets, never from which."""
    if draw.sure(u.parts, count, order, len(u.waiting)):
        return None
    if not u.eligible:
        return f"None of the {many(len(u.dates), 'stored day')} can be practised with these settings. Look at the reasons below, or load more history."
    free, new = sum(map(len, u.parts)), "" if repeats else " that you have not seen"
    ways = ["choose fewer days", *([] if repeats or not u.marks else ["allow days you have already seen"])]
    if order == "random":
        left = f"Only {many(free, 'day')}" if free else "None"
        words = f"This set needs {many(count, 'day')}{new}, and {free} fit these settings." if free >= count else \
            f"This set needs {many(count, 'day')}{new}. {left} of the {len(u.eligible)} that fit these settings {'is' if free == 1 else 'are'} left."
    else:
        starts = sum(max(0, len(p) - count + 1) for p in u.parts)
        words = f"This set needs {count} days in a row{new}, and the stored history has no such stretch left."
        if starts:
            words = f"This set needs {count} days in a row{new}, and there are too few such stretches to be sure of a free one."
        ways.append("take them in random order")
    if u.waiting:
        words += f" {many(len(u.waiting), 'day')} {'waits' if len(u.waiting) == 1 else 'wait'} in sets you have not finished, and no day is ever in two open sets."
        ways.insert(0, "finish or stop an open set")
    return f"{words} You can {', '.join(ways)} or load more history."


# ----------------------------------------------------------------------------- before a set
def _asked(body: Any) -> tuple[dict, int, str, bool, str | None, list[dict], bars.Prices | None, int | None]:
    """What was asked for, completed: (settings, count, order, repeats, seed, problems, prices, longest warm-up)."""
    if not isinstance(body, dict):
        raise Refusal(422, "bad_request", "The request could not be read.")
    s, problems, prices, longest = settings.read(body.get("settings"), bars.find)
    count, order, repeats, seed = (body.get(k) for k in ("count", "order", "allow_repeats", "seed"))
    count, order, repeats = 5 if count is None else count, "random" if order is None else order, False if repeats is None else repeats
    if not settings.number(count) or count not in range(1, MOST_ROUNDS + 1):
        problems.append({"field": "count", "message": f"A set has from 1 to {MOST_ROUNDS} days."})
        count = 5
    if order not in ORDERS:
        problems.append({"field": "order", "message": "Choose days in random order or days in a row."})
        order = "random"
    if not isinstance(repeats, bool):
        problems.append({"field": "allow_repeats", "message": "Say yes or no to days you have already seen."})
        repeats = False
    if seed is not None and not (isinstance(seed, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", seed)):
        problems.append({"field": "seed", "message": "A seed is up to 64 letters and digits."})
    known = {"settings", "count", "order", "allow_repeats", "seed"}
    problems += [{"field": str(f)[:40], "message": "This is not a part of a practice set."} for f in body if f not in known]
    return s, int(count), order, repeats, seed, problems, prices, longest


def _counts(u: Pool, count: int, order: str) -> dict:
    marks = list(u.marks.values())
    out: dict[str, int] = {}
    for _, why in u.dates:
        if why:
            out[why] = out.get(why, 0) + 1
    return {"stored": len(u.dates), "eligible": len(u.eligible), "unseen": len(u.eligible) - len(marks), "partly_seen": marks.count("partly_seen"), "seen": marks.count("seen"),
            "waiting": len(u.waiting), "left_out": [{"reason": r, "words": w, "count": out[r]} for r, w in bars.WHY.items() if r in out],
            "runs": sum(max(0, len(p) - count + 1) for p in u.parts) if order == "in_a_row" else None}


def _dated(s: dict, prices: bars.Prices | None, problems: list[dict]) -> bool:
    """Whether the dates can be counted: the prices are known and nothing is wrong with the clock."""
    return prices is not None and not {"symbol", "bar_minutes", "session", "at", "flat_at", "warmup_minutes"} & {p["field"] for p in problems}


def _no_clock(u: Pool, s: dict) -> dict | None:
    """The one case in which the time itself is the problem: no stored day has a price at it."""
    if u.dates and not u.eligible and all(why == "no_bar_at_the_time" for _, why in u.dates):
        return {"field": "at", "message": f"No stored day has a price at {s['at']} {SESSIONS[s['session']].zone_name}. Choose another time."}
    return None


def check(body: Any) -> dict:
    s, count, order, repeats, _, problems, prices, longest = _asked(body)
    dates = None
    if _dated(s, prices, problems):
        u = _pool(prices, s, repeats)
        dates, short = _counts(u, count, order), _too_few(u, count, order, repeats)
        if (missing := _no_clock(u, s)):
            problems.append(missing)
        elif short and "count" not in {p["field"] for p in problems}:
            problems.append({"field": "count", "message": short})
    priced = prices is not None and not {"contracts", "stop_points", "target_points", "commission_per_side", "slippage_ticks"} & {p["field"] for p in problems}
    return {"ok": not problems, "settings": s, "count": count, "order": order, "allow_repeats": repeats, "problems": problems, "dates": dates,
            "money": settings.in_money(s, prices) if priced else None, "longest_warmup": longest, "series_words": prices.words if prices else None}


def options(symbol: str | None = None) -> dict:
    rows, why = [], {}
    for name in bars.symbols():
        found = []
        for size in settings.SIZES:
            try:
                found.append(bars.find(name, size))
            except settings.NoPrices as e:
                why.setdefault(name, str(e))
        if found:
            p = found[0]
            rows.append({"symbol": name, "name": p.name, "point_value": p.point_value, "tick": p.tick, "bar_minutes": p.bar_minutes, "bar_sizes": [x.bar_minutes for x in found],
                         "series_words": p.words, "first_month": month(p.first), "last_month": month(p.last)})
    names = [r["symbol"] for r in rows]
    asked = (symbol or "").strip().upper()[:8] or ("NQ" if "NQ" in names or not names else names[0])
    s, _, _, _ = settings.read({"symbol": asked}, bars.find)
    if asked not in names:
        why.setdefault(asked, f"{asked} is not a futures contract Strata knows.")
    return {"available": asked in names, "why_not": None if asked in names else why[asked], "symbols": rows,
            "sessions": [{"id": x.id, "name": x.name, "zone": x.zone, "zone_name": x.zone_name, "at": x.at, "warmup_minutes": x.warmup, "flat_at": x.flat_at,
                          "from": x.opens, "until": x.closes} for x in SESSIONS.values()],
            "defaults": {"settings": s, "count": 5, "order": "random"}, "unfinished": [row(k) for k in all_sets() if k.state == "in_progress"]}


# ----------------------------------------------------------------------------- a new set
def _engine_takes(s: dict, prices: bars.Prices, d: date) -> None:
    """The last gate: the futures engine must accept these settings, or no round of the set could ever be calculated. Asked for one day that can be practised, as every
    round is later: over the whole history it refuses a time that fails on most days, and those are left out here anyway. Its own words can name a contract, so they stay here."""
    try:
        FP.parse(outcome.engine_plan(s, json.loads(prices.series), d), bars.state()[0])
    except FP.PlanError as e:
        places = {"entry": "at", "exits.flat_at": "flat_at", "exits.stop": "stop_points", "exits.targets": "target_points", "size": "contracts",
                  "costs.commission": "commission_per_side", "costs.slippage": "slippage_ticks", "bar_minutes": "bar_minutes"}
        fields = [next((f for start, f in places.items() if str(p.path).startswith(start)), "settings") for p in e.problems]
        raise Refusal(422, "bad_settings", "These settings cannot be used.",
                      problems=[{"field": f, "message": "The calculation cannot use this. Choose another value."} for f in dict.fromkeys(fields)]) from None


def create(body: Any) -> dict:
    s, count, order, repeats, given, problems, prices, _ = _asked(body)
    u = None if problems else _pool(prices, s, repeats)
    if u and (missing := _no_clock(u, s)):
        problems.append(missing)
    if problems:
        raise Refusal(422, "bad_settings", problems[0]["message"], problems=problems)
    if u.eligible:
        _engine_takes(s, prices, u.eligible[0])
    with keep.alone(root()):
        u = _pool(prices, s, repeats)
        if (short := _too_few(u, count, order, repeats)):
            told = _counts(u, count, order)
            raise Refusal(409, "not_enough", short, **{k: told[k] for k in ("unseen", "eligible", "waiting", "runs")})
        seed = given or secrets.token_hex(8)
        dates = draw.draw(u.parts, count, order, seed, u.waiting)
        kept = prices.kept()
        read = bars.days(kept, dates)
        pool = [d for p in u.parts for d in p if d not in u.waiting] if order == "random" else sorted(draw.runs(u.parts, count, u.waiting))
        meta = {"created": now(), "title": settings.title(s, count, order), "settings": s, "count": count, "order": order, "allow_repeats": repeats, "money": settings.in_money(s, prices),
                "prices": kept, "seed": seed, "seed_given": given is not None, "coin_seed": secrets.randbits(48), "engine": ENGINE_VERSION,
                "dates": [str(d) for d in dates], "hashes": {str(d): read[d].print for d in dates}, "pool": [str(d) for d in pool],
                "eligible": [[str(d), u.marks.get(d, "unseen")] for d in u.eligible], "left_out": [[str(d), why] for d, why in u.dates if why], "waiting": sorted(map(str, u.waiting))}
        while True:
            folder = keep.folder(root()) / new_id()
            try:
                folder.mkdir(mode=0o700)
            except FileExistsError:
                continue
            except OSError as e:
                raise keep.NotSaved(type(e).__name__) from None
            keep.once(folder / "set.json", meta)
            return view(get(folder.name))


# ----------------------------------------------------------------------------- the result of a decided round
def _outcome(k: Kept, n: int) -> dict:
    """Both sides of a DECIDED round, from its file or calculated now."""
    if n in k.outcomes:
        return k.outcomes[n]
    with _LOCKS[hash((k.id, n)) % len(_LOCKS)]:
        return _slim(_load(k.folder / f"outcome-{n}.json") or _calculate(k, n))


def _calculate(k: Kept, n: int) -> dict:
    if not (k.folder / f"decision-{n}.json").exists():
        raise RuntimeError("a result was asked for before its decision")
    d = k.dates[n - 1]
    try:
        day = bars.days(k.meta["prices"], k.dates)[d]
        got = outcome.calculate(k.meta, d, day)
    except Exception as e:  # noqa: BLE001 - the decision stands whatever breaks here, and the next read calculates again
        fault(e)
        return {"result": False, "why": "fault"}
    if day is None:
        return got  # the prices may come back: nothing is written down
    got |= {"changed": day.print != k.meta["hashes"][str(d)], "print": day.print, "engine": ENGINE_VERSION, "at": now()}
    try:
        keep.latest(k.folder / f"outcome-{n}.json", got)
    except keep.NotSaved as e:
        fault(e)
    return got


def full_outcome(k: Kept, n: int) -> dict:
    """The same with the worth of the trade at every bar."""
    _outcome(k, n)
    return _load(k.folder / f"outcome-{n}.json") or _calculate(k, n)


def facts(k: Kept) -> list[dict]:
    """One line for every decided round: what the review, the journal and the list of rounds are made of. A skipped day is $0; a day without a result has no figure.
    `status` is about the owner's own result; `unknown` names the sides whose result rests on the stop being counted, whichever was taken, and `long_other` and
    `short_other` are what they make in the other order (as counted where that is known)."""
    out = []
    for n in sorted(k.decisions):
        rec, o = k.decisions[n], _outcome(k, n)
        choice, ok = rec["choice"], bool(o["result"]) and rec["choice"] is not None
        sides = [o[choice]] if ok and choice != "skip" else [o["long"], o["short"]] if ok else []
        out.append({"n": n, "date": str(k.dates[n - 1]), "choice": choice, "status": "no_result" if not ok else "order_unknown" if any(x["ambiguous"] for x in sides) else "settled",
                    "net": None if not ok else 0.0 if choice == "skip" else o[choice]["net"], "exit_reason": o[choice]["exit"]["reason"] if ok and choice != "skip" else None,
                    "repeat": rec.get("repeat") is not None, "long": o["long"]["net"] if ok else None, "short": o["short"]["net"] if ok else None,
                    "unknown": [x for x in ("long", "short") if ok and o[x]["other_order"]],
                    **{f"{x}_other": (o[x]["other_order"] or o[x])["net"] if ok else None for x in ("long", "short")}})
    return out


# ----------------------------------------------------------------------------- what is told of a set
def row(k: Kept) -> dict:
    """One line of the journal: revealed rounds only."""
    done = facts(k)
    traded, s = [r for r in done if r["status"] != "no_result" and r["choice"] != "skip"], k.meta["settings"]
    return {"id": k.id, "created": k.meta["created"], "title": k.meta["title"], "symbol": s["symbol"], "session": s["session"], "state": k.state, "count": k.meta["count"],
            "decided": len(done), "traded": len(traded), "skipped": sum(r["status"] != "no_result" and r["choice"] == "skip" for r in done), "no_result": sum(r["status"] == "no_result" for r in done),
            "net": round(sum(r["net"] for r in traded), 2) if done else None, "coin_net": round(sum(r["long"] + r["short"] for r in traded) / 2, 2) if done else None,
            "order": k.meta["order"], "settings": s}


def journal() -> dict:
    return {"sets": [row(k) for k in all_sets()]}


def _header(k: Kept) -> dict:
    s, p = k.meta["settings"], k.meta["prices"]
    place = SESSIONS[s["session"]]
    return {"symbol": s["symbol"], "name": p["name"], "session": s["session"], "session_name": place.name, "zone_name": place.zone_name}


def view(k: Kept) -> dict:
    m = k.meta
    out = {"id": k.id, "created": m["created"], "title": m["title"], **_header(k), "settings": m["settings"], "count": m["count"], "order": m["order"], "allow_repeats": m["allow_repeats"],
           "state": k.state, "current": k.current, "money": m["money"], "series_words": m["prices"]["words"],
           "rounds": [{"n": r["n"], "state": "decided", **{f: r[f] for f in ("choice", "date", "net", "exit_reason", "repeat", "status", "unknown")}} for r in facts(k)]}
    if k.state != "in_progress":
        out["drawn"] = _drawn(k)
    return out


def _drawn(k: Kept) -> dict:
    """How the dates were drawn, once the set is over. The seed and the dates it chose from would name every date of the draw, so they wait until none of those is still hidden:
    not one of an open round of this set, not one that was passed over because it waited in another."""
    m, revealed = k.meta, {x.dates[n - 1] for x in all_sets() for n in x.decisions}
    hidden = {k.dates[n - 1] for n in k.open} | {date.fromisoformat(d) for d in m["waiting"]}
    told = hidden <= revealed
    decided = [k.dates[n - 1] for n in sorted(k.decisions)]
    left = [(date.fromisoformat(d), why) for d, why in m["left_out"]]
    if m["order"] == "in_a_row" and k.open:  # what is missing after the last decided day would tell which days were still to come
        left = [(d, why) for d, why in left if decided and d <= decided[-1]]
    size, row_ = few(m["count"]), m["order"] == "in_a_row"
    if told:
        words = f"{capital(size)} days in a row, from a first day drawn by chance out of {many(len(m['pool']), 'possible first day')}." if row_ else \
            f"{capital(size)} of {many(len(m['pool']), 'day')} drawn by chance: each day got a number worked out from the seed and its date, and the lowest {size} were taken."
        words += " The seed was given, not drawn." if m["seed_given"] else ""
    else:  # not even how many days it chose from: that says how many of the waiting ones fit these settings
        words = f"{capital(size)} days {'in a row, from a first day ' if row_ else ''}drawn by chance. The seed is kept back, because it would name days that are still hidden."
    return {"seed": m["seed"] if told else None, "words": words, "dates": [{"n": n, "date": str(k.dates[n - 1])} for n in sorted(k.decisions)], "eligible": len(m["eligible"]),
            "chosen_from": m["pool"] if told else None, "left_out": [{"date": str(d), "reason": why, "words": bars.WHY[why]} for d, why in left],
            "inside": [str(d) for d, _ in left if decided and decided[0] < d < decided[-1]] if m["order"] == "in_a_row" else []}


# ----------------------------------------------------------------------------- a round
def _which(k: Kept, n: Any) -> int:
    n = int(n) if re.fullmatch(r"\d{1,3}", str(n)) else 0
    if not 1 <= n <= k.meta["count"]:
        raise Refusal(404, "no_such_round", f"This set has {many(k.meta['count'], 'round')}.")
    if n not in k.decisions and k.state == "stopped":
        raise Refusal(409, "stopped", "This set was ended early. The rounds that were still open stay hidden.")
    return n


def _not_yet() -> Refusal:
    return Refusal(409, "not_yet", "This round has not been reached. Decide the rounds before it first.")


def show(id_: str, n: Any) -> dict:
    k = get(id_)
    n = _which(k, n)
    if n in k.decisions:
        return _decided(k, n)
    if n != k.current:
        raise _not_yet()
    return _deciding(k, n)


def _common(k: Kept, n: int) -> dict:
    s, p = k.meta["settings"], k.meta["prices"]
    at, flat = moments(s, k.dates[n - 1])
    return {"n": n, "of": k.meta["count"], **_header(k), "at": s["at"], "bar_minutes": s["bar_minutes"], "tick": p["tick"], "point_value": p["point_value"], "contracts": s["contracts"],
            "stop_points": s["stop_points"], "target_points": s["target_points"], "flat_at": s["flat_at"], "minutes_to_flat": int((flat - at).total_seconds() // 60),
            "money": k.meta["money"]}


def _deciding(k: Kept, n: int) -> dict:
    """The current round: what was known at its moment and nothing else. Not whether its later bars have changed since the draw either: that too is told only after the decision."""
    s, d = k.meta["settings"], k.dates[n - 1]
    at, _ = moments(s, d)
    day = bars.days(k.meta["prices"], k.dates)[d]
    rows = day.rows(at, at - timedelta(minutes=s["warmup_minutes"]), at) if day else []
    if not rows:
        raise Refusal(409, "no_data", "The prices of this round are no longer stored, so it cannot be shown. Bring them back, or end the set here.")
    price = rows[-1][4]
    if n not in k.shown:
        keep.once(k.folder / f"shown-{n}.json", {"at": now(), "price": price})
    return {**_common(k, n), "state": "deciding", "bars": rows, "price": price}


def _told(rec: dict) -> dict:
    return {f: rec.get(f) for f in ("choice", "thesis", "confidence", "at", "price")}


def _stop_counted(choice: str, unknown: list[str], o: dict) -> str:
    """That stop and target lie inside one bar, for which side, and what the other order would have made. It is said for the side not taken as well: the coin flip and
    what skipping did are made of both."""
    said, taken = "stop and target lie inside one bar", choice != "skip"
    if taken and unknown == [choice]:
        first, then = capital(said), f"you would have {would(o[choice]['other_order']['net'])}"
    else:
        first = f"{capital(said)} for long and for short" if len(unknown) == 2 else f"For {unknown[0]}{', the side you did not take' if taken else ''}, {said}"
        then = ", or ".join(f"{x} would have {would(o[x]['other_order']['net'])}" for x in unknown)
    return f"{first}, and no finer prices say which came first. The stop is counted here. With the target first {then}."


def _decided(k: Kept, n: int, already: bool | None = None) -> dict:
    s, d, rec, o = k.meta["settings"], k.dates[n - 1], k.decisions[n], _outcome(k, n)
    at, flat = moments(s, d)
    place, fact = SESSIONS[s["session"]], next(r for r in facts(k) if r["n"] == n)
    try:
        day = bars.days(k.meta["prices"], k.dates)[d]
    except Exception as e:  # noqa: BLE001 - the decision and its result are told even when the chart cannot be drawn
        fault(e)
        day = None
    changed, words, before = None, None, {"seen": "You had already decided on this day in an earlier round.", "partly_seen": "You had already seen another part of this day."}
    if o.get("changed"):
        changed = "The stored prices of this day changed after the set was drawn. The result uses the prices as they were stored when it was calculated."
    if o.get("print") and (day is None or day.print != o["print"]):
        changed = "The stored prices of this day have changed since its result was calculated. The result stays as it was; the chart shows what is stored now."
    if fact["status"] == "no_result":
        words = UNREADABLE if rec["choice"] is None else {**outcome.NO_RESULT, "fault": FAULT}[o["why"]]
    elif fact["unknown"]:
        words = _stop_counted(rec["choice"], fact["unknown"], o)
    note = (k.notes.get(n) or {}).get("notes") or [None]
    return {**_common(k, n), "state": "decided", "decision": _told(rec), "date": str(d), "weekday": WEEKDAYS[d.weekday()], "contract": o.get("contract"), "zone": place.zone,
            "repeat": fact["repeat"], "repeat_words": before.get(rec.get("repeat")), "price": rec.get("price"), "moment": at.astimezone(ZoneInfo(place.zone)).isoformat(),
            "bars": day.rows(at, at - timedelta(minutes=s["warmup_minutes"]), flat + AFTER) if day else [],
            "status": fact["status"], "unknown": fact["unknown"], "words": words, "prices_changed": changed, "trade": o[rec["choice"]] if fact["status"] != "no_result" and rec["choice"] != "skip" else None,
            "long": o.get("long"), "short": o.get("short"), "note": note[-1], **({} if already is None else {"already": already})}


def only(body: Any, fields: tuple[str, ...], what: str) -> None:
    """Refuse a request that is no object or holds something unknown: a misspelt field would otherwise be lost without a word."""
    if not isinstance(body, dict):
        raise Refusal(422, "bad_request", "The request could not be read.")
    unknown = [str(f)[:40] for f in body if f not in fields]
    if unknown:
        raise Refusal(422, "bad_request", f"This is not a part of {what}.", problems=[{"field": f, "message": f"This is not a part of {what}."} for f in unknown])


def _text(body: dict, field: str, most: int, problems: list[dict]) -> str | None:
    v = body.get(field)
    if v is not None and (not isinstance(v, str) or len(v) > most):
        problems.append({"field": field, "message": f"Write at most {most:,} characters."})
        return None
    return (v or "").strip() or None


def decide(id_: str, n: Any, body: Any) -> dict:
    """Record a decision and tell the day. The order is what matters here: checked, on the disk, and only then calculated and told."""
    only(body, ("choice", "thesis", "confidence", "request_id"), "a decision")
    problems: list[dict] = []
    choice, confidence, request = body.get("choice"), body.get("confidence"), body.get("request_id")
    if choice not in CHOICES:
        problems.append({"field": "choice", "message": "Choose long, short or skip."})
    if confidence is not None and (not settings.number(confidence) or confidence not in range(1, 6)):
        problems.append({"field": "confidence", "message": "Write how sure you are as a whole number from 1 to 5, or leave it out."})
    thesis = _text(body, "thesis", 2000, problems)
    if request is not None and not (isinstance(request, str) and 0 < len(request) <= 100):
        problems.append({"field": "request_id", "message": "The request could not be read."})
    if problems:
        raise Refusal(422, "bad_request", problems[0]["message"], problems=problems)
    k = get(id_)
    n = _which(k, n)
    if n not in k.decisions:
        if n != k.current:
            raise _not_yet()
        price = _deciding(k, n)["price"]
        with keep.alone(root()):  # not while the set is being ended or another one drawn: the date of a set that has ended is free, and a new set could hold it by now
            k = get(id_)
            _which(k, n)
            rec = {"choice": choice, "thesis": thesis, "confidence": None if confidence is None else int(confidence), "price": price, "request_id": request,
                   "at": now(), "repeat": _repeat(k, n)}
            mine = keep.once(k.folder / f"decision-{n}.json", rec)
        k = get(id_)
        if mine:
            return _decided(k, n, already=False)
    had = k.decisions[n]
    if had["choice"] != choice:
        raise Refusal(409, "already_decided", f"Round {n} is already decided: {had['choice']}. A decision cannot be changed." if had["choice"] else UNREADABLE, decision=_told(had))
    return _decided(k, n, already=True)


def _repeat(k: Kept, n: int) -> str | None:
    """Whether the owner had seen this date before this decision. Only written down here and told with the day: beside an open round it would help to recognise it."""
    others = [x for x in all_sets() if x.id != k.id]
    return _marks(k.meta["prices"]["price"], k.meta["settings"]["session"], others).get(k.dates[n - 1])


def note(id_: str, n: Any, body: Any) -> dict:
    """A later note. Earlier ones stay in the file; the thesis is never touched."""
    only(body, ("note",), "a note")
    problems: list[dict] = []
    text = _text(body, "note", 4000, problems)
    if problems:
        raise Refusal(422, "bad_request", problems[0]["message"], problems=problems)
    n = _which(get(id_), n)
    with keep.alone(root()):
        k = get(id_)
        if n not in k.decisions:
            raise Refusal(409, "not_yet", "A note can be added once the round is decided.")
        earlier = (k.notes.get(n) or {}).get("notes") or []
        if text != (earlier[-1]["note"] if earlier else None):
            keep.latest(k.folder / f"note-{n}.json", {"notes": [*earlier, {"note": text, "at": now()}]})
    return _decided(get(id_), n)


def stop(id_: str) -> dict:
    with keep.alone(root()):
        k = get(id_)
        if k.state == "in_progress":
            keep.once(k.folder / "stopped.json", {"at": now()})
    return view(get(id_))
