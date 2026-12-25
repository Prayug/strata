"""The research library: every piece of saved research, and what a page needs to draw one result (V12, CONTRACT C).

Everything here only reads. A result is read from its two stored files in `<data>/plan_results/` (`<id>.head.json` for
listings, `<id>.json` for one result), the application database is opened read-only (the way `Toolkit._db` does it), and
prices come from the market store's own readers. The figures and their words are those of `strata.plan.insight` and
`strata.plan.compare`; nothing here calculates a figure of its own beyond picking stored values out of a record.

  entries(q, kind, limit, offset)   the list over results, Claude Code conversations, older notebooks and older runs, grouped
  group(gid)                        one group in order
  result_view(rid)                  ResultView: the answer, the checks, the charts' data, the neighbours
  trade_rows(rid) / trade_view(rid, n)   the trades of a backtest, and one trade with the prices around it
  session_rows(rid, measure, outcome, offset, limit)   the sessions behind a study's measure, from its stored lists
  sessions_behind(rid, measure, outcome)   the same, all of them, with their column in words (for the tables of api/csvout.py)
  bars(symbol, day)                 one session of one-minute bars
  compare_view(ids, costs)          several backtests side by side
  stream_events(...)                the library's live feed: a head whenever one appears or changes

A result that is withheld shows no figure outside `unconfirmed`, exactly as `toolkit._withheld_brief` hands it over; its
trades, sessions and comparisons are refused (LibraryError kind "withheld"). Every id is checked against the toolkit's own
pattern before a path is made from it.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import sqlite3
import threading
import time
from collections import Counter, OrderedDict
from datetime import date, datetime
from pathlib import Path
from typing import Any, AsyncIterator, Awaitable, Callable

from strata.plan import compare as CP
from strata.plan import insight as I
from strata.plan import words as W
from strata.plan.result import plan_json
from strata.plan.toolkit import PLAN, RESULT_ID, WITHHELD_SUMMARY, _coverage_of, _method_of, _withheld_brief

NY = I.NY
GROUP_GAP_SECONDS = 30 * 60
MAX_SESSIONS_SHOWN = 10
RECORDS_KEPT = 8
GROUP_ID = re.compile(r"^[cstrpk][0-9A-Za-z_-]{1,64}$")  # r: results made from a page, under the result their chain starts from; p: a practice set; k: known answers checked on one day
SYMBOL = re.compile(r"^[A-Z][A-Z0-9.]{0,7}$")
USES_LABEL = re.compile(r"of result ([0-9a-f]{12})\b")
KINDS = ("study", "backtest", "practice", "conversation", "notebook", "run")
SOURCE_LABELS = {
    "claude_code": "Claude Code, through the MCP server",
    "website": "the website's own research assistant",
    "website_page": "you, from a page of this website",  # origin.by "page": a button on a page (users r2 A9); `source` stays "website"
    "website_check": "you, with the page Check the numbers",  # origin.by "check" (strata.plan.checkup)
    "website_follow": "an idea you follow",  # origin.by "follow" (strata.plan.follow)
    "command_line": "the strata.plan command line",
    "not_recorded": "not recorded: results stored before Strata kept where they came from do not say",
    "older_notebook": "a notebook in the website",
    "older_run": "a run made in the application before research plans",
}
ASKED_FROM_WEBSITE = "Claude Code, asked from the website"
EXIT_RULES = {"time_exit": ("the plan's clock rule", "exits.time"), "profit_target": ("the plan's profit target", "exits.profit_target"),
              "stop_loss": ("the plan's stop", "exits.stop_loss"), "underlying_up": ("the plan's exit on a rise of the underlying", "exits.underlying_up"),
              "underlying_down": ("the plan's exit on a fall of the underlying", "exits.underlying_down"),
              "max_hold": ("the plan's number of minutes after the entry", "exits.after_minutes"), "custom_exit": ("the plan's own exit rule", None),
              "expiration": ("expiration", "exits"), "expired_worthless": ("expiration", "exits"), "cash_settled": ("expiration", "exits"),
              "end_of_data": ("the end of the tested period", None), "daily_loss_limit": ("the plan's daily loss limit", "account.daily_loss_limit")}
RIGHT_WORD = {"C": "call", "P": "put"}
OPS = {">": "above", ">=": "at or above", "<": "below", "<=": "at or below", "!=": "different from"}


class LibraryError(Exception):
    """A request the library cannot answer: kind "not_found" (404), "withheld" (409) or "invalid" (422)."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind, self.message = kind, message


# ----------------------------------------------------------------------------- where things are
def results_dir() -> Path:
    from strata.config import get_settings
    return get_settings().data_dir / "plan_results"


def db_path() -> Path:
    from strata.config import get_settings
    return get_settings().db_path


def _store():
    from strata.data.store import MarketStore
    return MarketStore()


def check_id(rid: Any) -> str:
    """A result id as the toolkit writes it (12 lower-case hex characters), or LibraryError("not_found")."""
    if not isinstance(rid, str) or not RESULT_ID.match(rid):
        raise LibraryError("not_found", f"{str(rid)[:40]!r} is not a result id: a result id is 12 characters, 0-9 and a-f.")
    return rid


def _num(x) -> float | None:
    return I._num(x)


# ----------------------------------------------------------------------------- stored records, kept parsed
_lock = threading.Lock()
_records: OrderedDict = OrderedDict()   # path -> (size, mtime_ns, record, derived)
_heads: dict = {}                       # path -> (size, mtime_ns, head)
_plan_uses: dict = {}                   # path -> (size, mtime_ns, [ids])


def _stat(p: Path):
    try:
        s = p.stat()
    except OSError:
        return None
    return s.st_size, s.st_mtime_ns


def _cached(rid: str) -> tuple[dict, dict]:
    """(record, derived) of one stored result; the parsed record (and what was worked out from it) is kept for the last
    RECORDS_KEPT results read, keyed by path, size and modification time, so a page asking again does not parse 2 MB again."""
    p = results_dir() / f"{check_id(rid)}.json"
    sig = _stat(p)
    if sig is None:
        raise LibraryError("not_found", f"There is no stored result {rid}.")
    key = str(p)
    with _lock:
        hit = _records.get(key)
        if hit is not None and hit[:2] == sig:
            _records.move_to_end(key)
            return hit[2], hit[3]
    try:
        rec = json.loads(p.read_text())
    except (OSError, ValueError):
        raise LibraryError("not_found", f"The stored result {rid} cannot be read.") from None
    if not isinstance(rec, dict):
        raise LibraryError("not_found", f"The stored result {rid} cannot be read.")
    from strata.plan import result as RS
    rec = RS.read_units(rec)  # users r2 A1 (C-1): a scaled percent change is said in its unit, worked out when the record is read
    derived: dict = {}
    with _lock:
        _records[key] = (*sig, rec, derived)
        _records.move_to_end(key)
        while len(_records) > RECORDS_KEPT:
            _records.popitem(last=False)
    return rec, derived


def record(rid: str) -> dict:
    """The stored record of a result (parsed once and kept; see `_cached`). Do not change it."""
    return _cached(rid)[0]


def clear_cache() -> None:
    with _lock:
        _records.clear()
        _heads.clear()
        _plan_uses.clear()
        _cards.clear()
    _market.clear()
    from strata.plan import affected as AF
    AF.clear()


def _head(p: Path) -> dict | None:
    sig = _stat(p)
    if sig is None:
        return None
    key = str(p)
    hit = _heads.get(key)
    if hit is not None and hit[:2] == sig:
        return hit[2]
    try:
        h = json.loads(p.read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(h, dict) or not RESULT_ID.match(str(h.get("result_id") or "")):
        return None
    from strata.plan import result as RS
    h = RS.head_units(h, p.with_name(p.name.replace(".head.json", ".json")))  # users r2 A1 (C-1): the card says the unit, as the page does
    _heads[key] = (*sig, h)
    return h


def _dates_uses(node: Any, out: list) -> None:
    """The result ids named by the labels of `dates` conditions ("... of result <12 hex>"), anywhere in a plan."""
    if isinstance(node, dict):
        if node.get("type") == "dates" and isinstance(node.get("label"), str):
            out += USES_LABEL.findall(node["label"])
        for v in node.values():
            _dates_uses(v, out)
    elif isinstance(node, list):
        for v in node:
            _dates_uses(v, out)


def _uses_from_plan(rid: str) -> list[str]:
    """For a result without origin: the results its plan's dates conditions came from. Only the plan is decoded (it sits near
    the start of the file); the answer is kept per file by size and modification time."""
    p = results_dir() / f"{rid}.json"
    sig = _stat(p)
    if sig is None:
        return []
    key = str(p)
    hit = _plan_uses.get(key)
    if hit is not None and hit[:2] == sig:
        return hit[2]
    plan = None
    try:
        text = p.read_text()
        m = re.search(r'"plan"\s*:\s*', text)
        if m:
            plan, _ = json.JSONDecoder().raw_decode(text, m.end())
    except (OSError, ValueError):
        plan = None
    if plan is None:
        try:
            plan = json.loads(p.read_text()).get("plan")
        except (OSError, ValueError, AttributeError):
            plan = None
    out: list[str] = []
    _dates_uses(plan, out)
    uses = [u for u in dict.fromkeys(out) if u != rid]
    _plan_uses[key] = (*sig, uses)
    return uses


def heads() -> list[dict]:
    """Every stored head, read from the head files only (kept parsed per file)."""
    root = results_dir()
    if not root.is_dir():
        return []
    out = []
    with _lock:
        for p in sorted(root.glob("*.head.json")):
            h = _head(p)
            if h is not None:
                out.append(h)
    return out


def public_head(h: dict) -> dict:
    """A head as it may be shown: a withheld result's stored headline may hold values (one stored by older code did), so it is
    replaced by the toolkit's own words for a withheld result. A backtest that made no trade (status "empty": every check
    passed, no session met its entry conditions) keeps its own headline, which says so: it is not withheld."""
    out = dict(h)
    if out.get("status") not in ("confirmed", "empty"):
        out["headline"] = WITHHELD_SUMMARY
    return out


# ----------------------------------------------------------------------------- the list
def _source_of(origin: Any) -> tuple[str, str]:
    if not isinstance(origin, dict) or not origin.get("via"):
        return "not_recorded", SOURCE_LABELS["not_recorded"]
    via = origin.get("via")
    if via == "mcp":
        return "claude_code", ASKED_FROM_WEBSITE if origin.get("conversation") else SOURCE_LABELS["claude_code"]
    if via == "website" and origin.get("by") in ("page", "check", "follow"):
        return "website", SOURCE_LABELS[f"website_{origin['by']}"]
    if via in ("website", "command_line"):
        return via, SOURCE_LABELS[via]
    return "not_recorded", SOURCE_LABELS["not_recorded"]


def _ids(x: Any) -> list[str]:
    return [str(i) for i in x if isinstance(i, str) and RESULT_ID.match(i)] if isinstance(x, list) else []


# what a page wrote behind the question until V14, once for every change in a row: "... (changed: a; b) (changed: c)"
_WRITTEN_BEHIND = re.compile(r"^(.*?)((?: \(changed: (?:[^()]|\([^()]*\))*\))+)$", re.S)
_ONE_CHANGE = re.compile(r" \(changed: ((?:[^()]|\([^()]*\))*)\)")


def asked_and_changed(question: Any, origin: Any) -> tuple[str, list[str]]:
    """(the question as it was typed, what was changed in the plan of the result this one was run again from). Only the last
    change is this result's own: the ones before it belong to the results in between."""
    q, o = str(question or ""), origin if isinstance(origin, dict) else {}
    if isinstance(o.get("changes"), list):
        return q, [str(x) for x in o["changes"]]
    m = _WRITTEN_BEHIND.match(q) if o.get("run_again_from") else None
    return (m[1], [x.strip() for x in _ONE_CHANGE.findall(m[2])[-1].split("; ") if x.strip()]) if m else (q, [])


_asks_of_file: dict = {}    # path -> (size, mtime, [who asked for that stored result again, in what words])
BY_ITSELF = ("check", "follow")   # pages that calculate of Strata's own accord: Check the numbers, a look at a followed idea


def _asked_since() -> dict[str, list[dict]]:
    """{result id: the times it was asked for again by somebody}: a stored answer handed back for the same question keeps the words beside it."""
    from strata.plan.toolkit import ResultStore
    out, root = {}, results_dir()
    for p in root.glob("*.asked.jsonl"):
        sig, rid = _stat(p), p.name.split(".")[0]
        if sig is None:
            continue
        held = _asks_of_file.get(str(p))
        if held is None or held[:2] != sig:
            asks = [a for a in ResultStore(root).asked_again(rid) if isinstance(a, dict)]
            held = _asks_of_file[str(p)] = (*sig, [a for a in asks if (a["origin"] if isinstance(a.get("origin"), dict) else {}).get("by") not in BY_ITSELF])
        if held[2]:
            out[rid] = held[2]
    return out


def _result_entry(h: dict, asked_since: list[dict] | None = None) -> dict:
    rid = str(h["result_id"])
    if asked_since and (h.get("origin") if isinstance(h.get("origin"), dict) else {}).get("by") in BY_ITSELF:
        # what a look at a followed idea had calculated is an answer to the owner's question from the moment it is asked, in the owner's words
        h = {**h, "question": asked_since[0].get("question"), "origin": asked_since[0].get("origin")}
    origin = h.get("origin") if isinstance(h.get("origin"), dict) else None
    asked, changes = asked_and_changed(h.get("question"), origin)
    source, label = _source_of(origin)
    if origin is not None:
        uses, consulted, seq = _ids(origin.get("uses")), _ids(origin.get("consulted")), origin.get("seq")
    else:
        uses, consulted, seq = _uses_from_plan(rid), [], None
    again = (_ids([origin.get("run_again_from")]) or [None])[0] if origin is not None else None
    status = h.get("status") if h.get("status") in ("confirmed", "withheld", "empty") else "withheld"
    return {"ref": f"result:{rid}", "kind": "study" if h.get("kind") == "study" else "backtest", "stale": stale_of(rid),
            "title": _title_of(rid, h), "question": asked, "changes": changes, "headline": public_head(h).get("headline") or "", "figure": _figure_of(rid), "counts_days": bool(_fact_of(rid, "counts")),
            "symbol": h.get("symbol"), "status": status, "created": h.get("created") or "", "source": source, "source_label": label, "made_by": (origin or {}).get("by") if source == "website" else None,
            "href": f"/r/{rid}", "group": "", "seq": seq if isinstance(seq, int) else None, "uses": uses, "consulted": consulted,
            "check": (origin or {}).get("by") in BY_ITSELF,  # made by a page of Strata's own accord, not asked: left out of the short lists
            "_asked": [str(a["question"]) for a in asked_since or [] if a.get("question")], "_reading": str(h.get("reading") or ""), "_net": _fact_of(rid, "net"), "_id": rid, "_origin": origin, "_again": again if again != rid else None,
            "asset_class": h.get("asset_class") or None, "_plan_kind": f"{h.get('asset_class') or ''} {h.get('kind') or ''}"}


def _title_of(rid: str, h: dict) -> str:
    """A result's name, from the plan that was executed (strata.plan.words): the facts kept of its record. What somebody typed is
    kept as `question` and never names it (a plan changed to $1 a contract was still called "... no commission"). The words
    typed are used only when the record itself cannot be read."""
    p = results_dir() / f"{rid}.json"
    sig = _stat(p)
    f = _record_facts(p, sig) if sig is not None else None
    return (f or {}).get("title") or str(h.get("question") or h.get("reading") or rid)


def _fact_of(rid: str, name: str) -> Any:
    p = results_dir() / f"{rid}.json"
    sig = _stat(p)
    return ((_record_facts(p, sig) if sig is not None else None) or {}).get(name)


def _figure_of(rid: str) -> str:
    return _fact_of(rid, "figure") or ""


def _db():
    p = db_path()
    if not Path(p).is_file():
        return None
    con = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=2.0)
    con.row_factory = sqlite3.Row
    return con


def _run_headline(kind: str, summary: str | None) -> str:
    """A run's stored summary in plain words (only its own stored figures)."""
    try:
        s = json.loads(summary or "{}")
    except ValueError:
        return ""
    if not isinstance(s, dict):
        return ""
    if kind == "backtest" and _num(s.get("net_pnl")) is not None:
        n = int(_num(s.get("trades")) or 0)
        text = f"{n:,} trade{'s' if n != 1 else ''}, {I.money(s['net_pnl'])} after costs"
        if _num(s.get("win_rate")) is not None:
            text += f", {I.pct(100 * float(s['win_rate']))} of trades profitable"
        return text + "."
    if kind == "study" and _num(s.get("probability")) is not None:
        n = _num(s.get("qualifying_sessions"))
        share = float(s["probability"])
        return (f"{int(n):,} qualifying sessions; " if n is not None else "") + (f"it happened on {I.pct(100 * share)} of them." if share else "it happened on none of them.")
    return ""


def _whole(title: Any) -> str:
    """An older notebook's or run's title as it can be read: V13 cut it at 70, 80 or 90 characters, in the middle of a word, and put the number of the
    notebook's draft before it."""
    said = re.sub(r"^v\d+ - ", "", str(title or ""))
    return said.rsplit(" ", 1)[0].rstrip(" ,;:") + "\u2026" if (len(said) in (70, 80) or len(str(title or "")) == 90) and " " in said and said[-1] not in ".?!\u2026" else said


def _db_entries() -> list[dict]:
    """Conversations answered by Claude Code, older notebooks and finished older runs, from the application database."""
    con = _db()
    if con is None:
        return []
    out: list[dict] = []
    try:
        rows = con.execute("SELECT s.id, s.title, s.state, s.created_at, s.updated_at, (SELECT COUNT(*) FROM messages m WHERE m.session_id = s.id) AS n "
                           "FROM sessions s ORDER BY s.created_at DESC LIMIT 2000").fetchall()
        for r in rows:
            try:
                st = json.loads(r["state"] or "{}")
            except ValueError:
                st = {}
            claude = isinstance(st, dict) and st.get("engine") == "claude_code"
            if not claude and not r["n"]:
                continue
            sid = str(r["id"])
            stale = None if claude else runs_stale(_runs_of_notebook(con, r))
            out.append({**({"stale": stale} if stale else {}), "ref": f"{'conversation' if claude else 'notebook'}:{sid}", "kind": "conversation" if claude else "notebook",
                        "title": _whole(r["title"]), "headline": "", "symbol": None, "status": None, "created": r["created_at"] or "",
                        "source": "claude_code" if claude else "older_notebook", "source_label": ASKED_FROM_WEBSITE if claude else SOURCE_LABELS["older_notebook"],
                        "href": f"/c/{sid}" if claude else f"/ask/{sid}", "group": "", "seq": None, "uses": [], "consulted": [],
                        "_reading": "", "_id": sid, "_origin": None})
        for r in con.execute("SELECT id, kind, name, summary, created_at, engine_version FROM runs WHERE kind IN ('backtest', 'study') AND status = 'done' "
                             "ORDER BY created_at DESC LIMIT 2000"):
            try:
                syms = (json.loads(r["summary"] or "{}") or {}).get("symbols")
            except (ValueError, AttributeError):
                syms = None
            out.append({"ref": f"run:{r['id']}", "kind": "run", "stale": _run_stale(str(r["id"]), r["engine_version"]),
                        "title": _whole(r["name"]) or f"{r['kind']} run", "headline": _run_headline(r["kind"], r["summary"]),
                        "symbol": syms[0] if isinstance(syms, list) and syms and isinstance(syms[0], str) else None, "status": None,
                        "created": r["created_at"] or "", "source": "older_run", "source_label": SOURCE_LABELS["older_run"], "href": f"/results/{r['id']}",
                        "group": "", "seq": None, "uses": [], "consulted": [], "_reading": "", "_id": str(r["id"]), "_origin": None})
    except sqlite3.Error:
        return out
    finally:
        con.close()
    return out


_RUN_NAMED = re.compile(r'"run_id": ?"([0-9A-Za-z_-]+)"')


_runs_named: dict = {}  # older notebook -> ((messages, last change), the runs its answers name): its messages are long and are read again only when there are new ones


def _runs_of_notebook(con: sqlite3.Connection, r) -> list[str]:
    sig, hit = (r["n"], r["updated_at"]), _runs_named.get(str(r["id"]))
    if hit is None or hit[0] != sig:
        said = con.execute("SELECT content FROM messages WHERE session_id = ? AND content LIKE '%\"run_id\"%'", (r["id"],))
        hit = _runs_named[str(r["id"])] = (sig, list(dict.fromkeys(rid for m in said for rid in _RUN_NAMED.findall(m["content"] or ""))))
    return hit[1]


def runs_stale(runs: list[str]) -> dict | None:
    """`stale` of an older notebook: the strongest of what stands against the runs its answers show. V14: a notebook was listed "Up to date" beside its own run, which was
    listed with a mistake corrected since."""
    from strata.plan import affected as AF
    said = [s for s in (_run_stale(rid) for rid in runs) if s]
    level = AF.strongest([s["level"] for s in said])
    return next((s for s in said if s["level"] == level), None)


_run_stale_memo: dict = {}  # result.json path -> ((size, mtime_ns, engine in the list of runs), `stale` of that older run)


def _run_stale(run_id: str, engine: str | None = None) -> dict | None:
    """`stale` of an older run (V13 fix9, contract C-D), with the notices its own page shows (plan/affected.py, the same function on
    the same stored file); `engine` is the version the list of runs keeps beside it, for a file that names none (an older study
    run). Worked out once per stored file (kept until its size or time changes), so only the first listing reads the files."""
    from strata.api.results import run_dir
    from strata.plan import affected as AF
    try:
        p = run_dir(run_id) / "result.json"
        st = p.stat()
    except (OSError, ValueError):  # a run id that is not one (InvalidRunId is a ValueError) or a run with no stored result
        return None
    sig = (st.st_size, st.st_mtime_ns, engine)
    hit = _run_stale_memo.get(str(p))
    if hit is not None and hit[0] == sig:
        return hit[1]
    try:
        out = AF.run_stale(json.loads(p.read_text()), engine)
    except Exception:  # noqa: BLE001  (as the run's page: a notice that cannot be worked out is left out)
        out = None
    _run_stale_memo[str(p)] = (sig, out)
    return out


def _seconds(iso: str) -> float | None:
    try:
        d = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is None:
        from datetime import timezone
        d = d.replace(tzinfo=timezone.utc)
    return d.timestamp()


def _day_span(a: str, b: str) -> str:
    da, db_ = I.day_words(a[:10]), I.day_words(b[:10])
    return f"on {da}" if da == db_ else f"from {da} to {db_}"


def _local(iso: str) -> datetime | None:
    """A stored time (ISO, UTC) in the local time of the computer the server runs on (the owner's own clock)."""
    t = _seconds(iso)
    return datetime.fromtimestamp(t) if t is not None else None


def time_title(started: str, ended: str) -> str:
    """The short title of a group made by time: "7 Dec 2026, 12:37 to 13:05" in local time (one time when both are the
    same minute; both dates when it runs past midnight)."""
    a, b = _local(started), _local(ended)
    if a is None:
        return "Results without a recorded time"
    day_a = I.day_words(a.date().isoformat())
    if b is None or (a.date(), a.hour, a.minute) == (b.date(), b.hour, b.minute):
        return f"{day_a}, {a:%H:%M}"
    if a.date() == b.date():
        return f"{day_a}, {a:%H:%M} to {b:%H:%M}"
    return f"{day_a}, {a:%H:%M} to {I.day_words(b.date().isoformat())}, {b:%H:%M}"


def short_question(text: str, limit: int = 90) -> str:
    """A question cut at about `limit` characters, at a word, with an ellipsis when it was cut."""
    s = " ".join(str(text or "").split())
    if len(s) <= limit:
        return s
    cut = s[:limit]
    if " " in cut[limit // 2:]:
        cut = cut[:cut.rfind(" ")]
    return cut.rstrip(" ,;:.-") + "…"


def _group_words(how: str, es: list[dict], source: str, started: str, ended: str) -> tuple[str, str]:
    """(title, note) of a group: a short title, and one quiet line saying how it was grouped and where it came from."""
    n = len(es)
    if how == "practice":
        return es[0]["title"], "Decided by you, in Practice."
    if how == "check":
        return f"Questions with a known answer, asked on {I.day_words(str(started)[:10])}", "Asked by the page Check the numbers, to see whether the known answer comes out."
    if how == "time":
        runs = es[0]["kind"] == "run"
        if runs:
            note = ("Older runs made in the application, saved within half an hour of each other." if n > 1 else
                    "An older run made in the application.")
        else:
            note = ("Saved within half an hour of each other. The conversation that made them was not recorded." if n > 1 else
                    "Where this result came from was not recorded.")
        return time_title(started, ended), note
    head = next((e for e in es if e["kind"] in ("conversation", "notebook")), None)
    asked = [e for e in es if e["kind"] in ("study", "backtest")]
    said = lambda e: (e.get("question") or e["title"]).strip()  # noqa: E731  (a group is what was asked; its results are named by their plans)
    first_q = (head["title"] if head and head["title"].strip() else "") or next((said(e) for e in asked if said(e)), "")
    if head is not None and head["kind"] == "notebook":
        note = "A notebook of this website."
    elif head is not None or how == "conversation":
        note = "A conversation with Claude Code, asked from this website."
    elif source == "claude_code":
        note = "Made in one Claude Code session, through the MCP server."
    elif source == "command_line":
        note = "Made in one run of the strata.plan command line."
    elif asked and all((e.get("_origin") or {}).get("by") in ("page", "check") for e in asked):
        note = "Made by you, from a page of this website."  # never "the website's research assistant" for a button (users r2 A9)
    else:
        note = "Made in one session of the website's research assistant."
    return short_question(first_q) or time_title(started, ended), note


def _group_all(items: list[dict]) -> list[dict]:
    """Give every entry its group and return the groups (CONTRACT C). Results that share origin.conversation (or else
    origin.session) form one group, with the conversation's own entry; a notebook is a group with the results made in it;
    results without origin, and older runs, are grouped by time (a gap of more than 30 minutes starts a new group); a result made
    from a page goes with the result it was run again from (V13 fix9), and stands alone when it was run again from none."""
    members: dict[str, list[dict]] = {}
    how: dict[str, str] = {}

    def put(gid: str, e: dict, h: str):
        e["group"] = gid
        members.setdefault(gid, []).append(e)
        how.setdefault(gid, h)

    timed: dict[str, list[dict]] = {"result": [], "run": []}
    by_page: list[dict] = []
    for e in items:
        o = e.get("_origin")
        if e["kind"] in ("conversation", "notebook"):
            put("c" + e["_id"], e, "conversation")
        elif e["kind"] == "practice":
            put("p" + e["_id"], e, "practice")
        elif e["kind"] in ("study", "backtest") and o and o.get("by") == "check" and not e.get("_again"):
            put("k" + str(e["created"])[:10].replace("-", ""), e, "check")
        elif e["kind"] in ("study", "backtest") and o and o.get("by") in ("page", "check", "follow"):
            by_page.append(e)  # V13 fix9: grouped below by the result it was run again from, never by the browser's session
        elif o and o.get("conversation") and re.fullmatch(r"[0-9A-Za-z_-]{1,64}", str(o["conversation"])):
            put("c" + str(o["conversation"]), e, "conversation")
        elif o and o.get("session") and re.fullmatch(r"[0-9A-Za-z_-]{1,64}", str(o["session"])):
            put("s" + str(o["session"]), e, "session")
        else:
            timed["run" if e["kind"] == "run" else "result"].append(e)
    for es in timed.values():
        es.sort(key=lambda e: (str(e["created"]), e["_id"]))
        gid, last = None, None
        for e in es:
            t = _seconds(e["created"])
            if gid is None or t is None or last is None or t - last > GROUP_GAP_SECONDS:
                gid = "t" + e["_id"]
            put(gid, e, "time")
            last = t if t is not None else last
    # A result made from a page belongs with the result it was run again from: the first of its chain of page results, or the
    # group of the result the chain started from when that one was not made from a page (a group grouped by time says its
    # results were saved within half an hour of each other and that where they came from was not recorded, neither true of a
    # page's result: those page results then form their own group under that result's id); one with no parent stands alone.
    # The final walk: grouped by the browser's session, an unrelated SPY study said "Part of Strategy A, gross (no commission,
    # no slippage)" and the Library filed six unrelated results under that title.
    results = {e["_id"]: e for e in items if e["kind"] in ("study", "backtest")}
    paged = {id(e) for e in by_page}
    for e in by_page:
        root, seen = e, {e["_id"]}
        while (up := results.get(root.get("_again") or "")) is not None and up["_id"] not in seen and id(up) in paged:
            root = up
            seen.add(up["_id"])
        if up is not None and up["_id"] not in seen and up.get("group") and how.get(up["group"]) != "time":
            put(up["group"], e, how[up["group"]])  # the chain started from a result of a conversation or session
        elif up is not None and up["_id"] not in seen:
            put("r" + up["_id"], e, "session")
        else:
            put("r" + root["_id"], e, "session")
    groups = []
    for gid, es in members.items():
        es.sort(key=lambda e: ((e["seq"] if e["seq"] is not None else 10 ** 9) if how[gid] != "time" else 0, str(e["created"]), e["_id"]))
        created = sorted(str(e["created"]) for e in es if e["created"])
        started, ended = (created[0], created[-1]) if created else ("", "")
        sources = {e["source"] for e in es}
        source = sources.pop() if len(sources) == 1 else "mixed"
        n = len(es)
        if how[gid] == "practice":
            label = f"A practice set: {es[0]['title']}"
        elif how[gid] == "check":
            label = "Questions with a known answer, asked again"
        elif how[gid] == "time":
            what = "older runs" if es[0]["kind"] == "run" else "results"
            label = (f"Grouped by time: {n} {what if n != 1 else what[:-1]} made {_day_span(started, ended)}, each within 30 minutes of the one before"
                     + ("; where they came from was not recorded." if what == "results" else "."))
        else:
            head = next((e for e in es if e["kind"] in ("conversation", "notebook")), None)
            first = head or es[0]
            kind_words = {"conversation": "A conversation with Claude Code", "notebook": "A notebook"}.get(first["kind"], None)
            if kind_words is None:
                by_page = all((e.get("_origin") or {}).get("by") in ("page", "check") for e in es)
                kind_words = "One Claude Code session" if source == "claude_code" else ("One run of the command line" if source == "command_line"
                                                                                        else "Made by you, from a page of this website" if by_page
                                                                                        else "One session of the website's research assistant")
            asked = first.get("question") or first["title"]
            title = asked[:90] + ("..." if len(asked) > 90 else "")
            label = f"{kind_words}: {title}" if title else kind_words
        title, note = _group_words(how[gid], es, source, started, ended)
        groups.append({"id": gid, "label": label, "title": title, "note": note, "started": started, "ended": ended, "count": n,
                       "source": source, "how": how[gid]})
    groups.sort(key=lambda g: (g["ended"], g["id"]), reverse=True)
    return groups


def _earlier_looks(items: list[dict]) -> set[str]:
    """The results that looks at a followed idea calculated, all but the latest look's: each look calculates the plan up to its day, so a month of
    looks would be twenty results of one name among what was asked. They stay saved, are found by their id, and the idea's own page has their days."""
    looks = sorted((e for e in items if (e.get("_origin") or {}).get("by") == "follow"), key=lambda e: (str(e["created"]), e["_id"]))
    if not looks:
        return set()
    ids, now = {e["_id"] for e in looks}, _latest_looks()
    stand = {e.get("_again") or e["_id"] for e in looks if e["_id"] in now}      # two ideas from one result each keep their own latest look
    last = {of: e["_id"] for e in looks if (of := e.get("_again") or e["_id"]) not in stand}
    return ids - now - set(last.values())


def _latest_looks() -> set[str]:
    """The result that each followed idea stands on now."""
    from strata.plan import follow
    try:
        return {str(r) for e in follow._all() if (r := (e.get("latest") or {}).get("result"))}
    except Exception:  # noqa: BLE001  (a database that is locked or older: the newest look of each source is kept then)
        return set()


def _counted(groups: list[dict], items: list[dict], passed: set[str]) -> list[dict]:
    """The groups with the number of entries a list shows of them."""
    less = Counter(e["group"] for e in items if e["_id"] in passed)
    return [{**g, "count": g["count"] - less[g["id"]]} if less[g["id"]] else g for g in groups if g["count"] > less[g["id"]]]


def _public(e: dict) -> dict:
    return {k: v for k, v in e.items() if not k.startswith("_")}


# ----------------------------------------------------------------------------- subtitles: what sets a result apart from its sibling
_facts_of_file: dict = {}   # path -> (size, mtime, the few facts of a record a subtitle needs)
_subs: dict = {}            # results folder -> (signature of every record file, {result id: subtitle}, {result id: the newest of its plan})
SUBTITLE_MOST = 4           # phrases in one subtitle; more are counted ("and 2 more")
MISSING_PART = {"where": "on every day", "more_measures": "one measure only", "groups": "no groups", "split_by": "no split",
                "exits.stop_loss": "no stop", "exits.profit_target": "no profit target", "exits.trailing_stop": "no trailing stop"}
NY_TIME = re.compile(r"\b(\d{1,2}:\d{2}) New York time")
BOTH_TIMES = re.compile(r"\b\d{1,2}:\d{2} [A-Z][A-Za-z ]+? time \((\d{1,2}:\d{2} New York time)\)")
US_TIME = re.compile(r"\b(\d{1,2}):(\d{2}) (Los Angeles|Denver|Chicago) time")
BEHIND_NEW_YORK = {"Los Angeles": 3, "Denver": 2, "Chicago": 1}
ISO_DAY = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")


def _plan_key(plan: dict, series: bool = True) -> str:
    """The same text for two results of one plan: the plan as this version writes it (a field added since has its default in both),
    without the words that say what was assumed. "" for a record without a plan. Without `series`: for a futures plan, whichever stored
    series it was calculated on. The one that was chosen is written into the plan, so a question that names none would never find its answer."""
    if not plan:
        return ""
    try:
        if str(plan.get("kind") or "").startswith("futures"):
            from strata.futures import plan as FP
            plan = FP.plan_json(FP._PLAN.validate_python(plan))
        else:
            plan = plan_json(PLAN.validate_python(plan))
    except Exception:  # noqa: BLE001  (a plan this version no longer reads is compared as it was written)
        pass
    left_out = ("assumptions",) if series else ("assumptions", "series")
    return hashlib.sha256(json.dumps({k: v for k, v in plan.items() if k not in left_out}, sort_keys=True).encode()).hexdigest()


def _none_counted(rec: dict) -> dict:
    """What a futures answer in which nothing qualified says first, and why."""
    from strata.futures import tools as FT
    trades = rec.get("kind") == "backtest"
    held = ((rec.get("entries") or {}).get("skipped") if trades else rec.get("left_out")) or {}
    whys = FT.SKIP_WORDS if trades else FT.LEFT_OUT_WORDS
    out = sorted(((whys.get(k, str(k).replace("_", " ")), int(n)) for k, n in held.items() if _num(n)) if isinstance(held, dict) else (), key=lambda x: -x[1])
    total, second = sum(n for _, n in out), None
    one = lambda w, n: w.replace("minutes of them", "minutes of it").replace("they come", "it comes") if n == 1 else w  # noqa: E731
    if out:
        what = ("entry was not made" if total == 1 else "entries were not made") if trades else ("trading day was left out" if total == 1 else "trading days were left out")
        second = f"{total:,} {what}: " + (one(*out[0]) if len(out) == 1 else "; ".join(f"{n:,} because {one(w, n)}" for w, n in out[:3])) + "."
    return {"lead": "No trade was made." if trades else "No trading day could be measured.", "second": second, "why": None, "asked": None, "benchmark": None, "gap_points": None, "paired": None}


def _lead_of(rec: dict) -> str:
    """The sentence a result's page leads with, for the lists; "" when it has none (its headline is shown then)."""
    if I.no_result(rec):
        try:
            return _none_counted(rec)["lead"] if rec.get("asset_class") == "future" else str((I.answer(rec).get("short") or [""])[0])
        except Exception:  # noqa: BLE001  (a record of another version is listed by its headline)
            return ""
    if rec.get("status") != "confirmed":
        return ""
    try:
        if rec.get("asset_class") == "future":
            from strata.futures import tools as FT, words as FW
            view = FT.library_view(rec)
            said = FW.conclusion({**rec, **{k: view[k] for k in ("figures", "intervals") if view.get(k)}})
        else:
            study = rec.get("kind") == "study"
            said = W.conclusion({"kind": rec.get("kind"), "status": "confirmed", **({"measures": I.study_measures(rec)} if study else {"figures": rec.get("figures"), "prices": rec.get("prices")})})
    except Exception:  # noqa: BLE001  (a record of another version is listed without it, never hidden)
        said = None
    return said["lead"] if said else ""


def _net_of(rec: dict) -> str:
    """What a test kept, to the cent and to the dollar, so that a search finds the figure its page shows; "" for anything else."""
    x = _num((rec.get("figures") or {}).get("net_pnl")) if rec.get("kind") == "backtest" and isinstance(rec.get("figures"), dict) else None
    return f"{W.money(x, cents=True)} {W.money(x)}" if x is not None else ""


def _counts_days(rec: dict) -> bool:
    """Whether it is a study that counts how often something happened, which can be held against another one day by day."""
    from strata.plan import together
    return rec.get("kind") == "study" and rec.get("asset_class") != "future" and rec.get("status") == "confirmed" and bool(together.counts(rec))


def _short_of(rec: dict) -> str:
    try:
        from strata.plan import drift
        return drift.figure(rec)
    except Exception:  # noqa: BLE001  (a record of another version is listed by its sentence)
        return ""


def _tested(rec: dict) -> list[str] | None:
    """The first and the last day that were really calculated, as the record says them."""
    since = (I.by_minute(rec) or {}).get("since")
    for part, first, last in (("sessions", "first", "last"), ("period", "start", "end"), ("period", "first", "last")):
        d = rec.get(part) if isinstance(rec.get(part), dict) else {}
        d = d["tested"] if isinstance(d.get("tested"), dict) else d
        if ISO_DAY.fullmatch(str(d.get(first))) and ISO_DAY.fullmatch(str(d.get(last))):
            return [since or d[first], d[last]]
    return None


def _took(rec: dict) -> float:
    """How long it was calculated for, in seconds, as its record says; 0 when it does not."""
    s = rec.get("seconds") if isinstance(rec.get("seconds"), dict) else {}
    s = {k: float(v) for k, v in s.items() if isinstance(v, (int, float))}
    return round(s["total"] if "total" in s else sum(s.values()), 2)


def _record_facts(p: Path, sig, rec: Any = None) -> dict | None:
    hit = _facts_of_file.get(str(p))
    if hit is not None and hit[:2] == sig:
        return hit[2]
    if rec is None:
        try:
            rec = json.loads(p.read_text())
        except (OSError, ValueError):
            return None
    if not isinstance(rec, dict) or rec.get("kind") not in ("study", "backtest"):
        return None
    # an options or shares record names each part by "path", a futures record by "part"
    parts = {str(x.get("path") or x.get("part")): str(x.get("text") or "") for x in rec.get("parts") or []
             if isinstance(x, dict) and (x.get("path") or x.get("part")) and not str(x.get("path") or x.get("part")).startswith("assumptions")}
    plan = rec.get("plan") if isinstance(rec.get("plan"), dict) else {}
    f = {"id": str(rec.get("result_id") or p.stem), "tested": _tested(rec), "kind": rec.get("kind"), "symbol": rec.get("symbol"), "asset_class": rec.get("asset_class"),
         "created": str(rec.get("created") or ""), "title": W.title(plan) if plan else "", "figure": _lead_of(rec), "net": _net_of(rec), "short": _short_of(rec), "counts": _counts_days(rec), "took": _took(rec), "parts": parts, "costs": plan.get("costs") if isinstance(plan.get("costs"), dict) else {},
         "size": plan.get("size") if isinstance(plan.get("size"), dict) else {},
         "random_seed": plan.get("seed") if plan.get("direction") == "random" else None,
         "same": _plan_key(plan), "on_any_series": _plan_key(plan, series=False) if rec.get("asset_class") == "future" else None,
         "status": rec.get("status"), "engine": rec.get("engine_version"), "data": rec.get("data_fingerprint"),
         "code": rec.get("code_fingerprint"), "stored": sig[1]}
    _facts_of_file[str(p)] = (*sig, f)
    return f


def _cents(x: float) -> str:
    c = round(100 * x, 2)
    return f"{c:g} cent{'s' if c != 1 else ''}"


def _cost_phrases(me: dict, other: dict) -> list[str]:
    a, b = me.get("costs") or {}, other.get("costs") or {}
    out = []
    slip = lambda c: (float(c.get("slippage_dollars") or 0), float(c.get("slippage_percent") or 0))  # noqa: E731
    if slip(a) != slip(b):
        d, pc = slip(a)
        out.append(" + ".join(([f"slippage {pc:g}%"] if pc else []) + ([f"slippage {_cents(d)} a share"] if d else [])) or "no slippage")
    if (least := float(a.get("slippage_at_least") or 0)) != float(b.get("slippage_at_least") or 0):
        out.append(f"slippage of at least {_cents(least)} a share" if least else "no least slippage")
    ca, cb = float(a.get("commission_per_contract") or 0), float(b.get("commission_per_contract") or 0)
    if ca != cb:
        out.append(f"commission ${ca:.2f} a contract" if ca else "no commission")
    return out


def _short(text: str, most: int = 60) -> str:
    """The first clause of a plan part's own words, cut at a word."""
    t = re.split(r" \(|; |, (?=expiring|and only|chosen|stored)", text, maxsplit=1)[0].strip()
    if len(t) > most:
        t = t[:most].rsplit(" ", 1)[0] + "…"
    return t


def _in_new_york(text: str | None) -> str | None:
    """A part's words with every time of the United States said in New York's: 06:30 in Los Angeles and 09:30 in New York are one moment, not two plans."""
    if text is None:
        return None
    return US_TIME.sub(lambda m: f"{(int(m[1]) + BEHIND_NEW_YORK[m[3]]) % 24:02d}:{m[2]} New York time", BOTH_TIMES.sub(r"\1", text))


def _said(f: dict) -> dict:
    """The parts of a plan as they are compared (kept with its facts)."""
    if "said" not in f:
        f["said"] = {k: _in_new_york(v) for k, v in f["parts"].items()}
    return f["said"]


def _where_they_part(mine: str, theirs: str) -> str:
    """The clause in which two texts that begin alike first say something else."""
    at = next((i for i, (a, b) in enumerate(zip(mine, theirs)) if a != b), min(len(mine), len(theirs)))
    begins = max([m.end() for m in re.finditer(r"[,:;] |\(", mine) if m.end() <= at], default=0)
    out = _short(mine[begins:], 72) if mine[begins:].strip() else ""
    return out[:-1] if out.endswith(")") and "(" not in out else out


def _phrase(path: str, me: dict, other: dict) -> list[str]:
    text = me["parts"].get(path)
    theirs = other["parts"].get(path)
    if me.get("tested") and text and (path == "period" or path == "instrument" and theirs and _where_they_part(text, theirs).startswith("trade dates")):
        # the days that were counted, not the ones asked for: "since 2020" stood on a test that begins where the stored prices do, in 2025 (V14)
        a, z = me["tested"]
        days = f"{I.day_words(a)} to {I.day_words(z)}" if a != z else f"{I.day_words(a)} only"
        return [f"{days}, all that is stored of what was asked" if me["tested"] == other.get("tested") else days]
    if path == "costs":
        return _cost_phrases(me, other) or ([_short(text)] if text else [])
    if text is None:   # a part the sibling's plan has and this one does not
        head = path.split("[")[0]
        return [MISSING_PART.get(head) or MISSING_PART.get(head.split(".")[-1]) or f"no {head.split('.')[-1].replace('_', ' ')}"]
    if path == "direction" and me.get("random_seed") is not None:
        # a long-or-short coin flip is a baseline to judge rules against, never a rule itself (users r1 #201, #224, #240)
        return [f"random direction (seed {me['random_seed']}): a baseline, not a rule"]
    m = NY_TIME.search(text)
    if path.startswith("exits.time") and m:
        return [f"exit {m.group(1)}"]
    if path.startswith("entry.at") and m:
        return [f"entry {m.group(1)}"]
    sz = me.get("size") or {}
    if path == "size" and sz.get("type") == "contracts" and isinstance(sz.get("value"), (int, float)):
        v = float(sz["value"])
        return [f"{v:g} contract{'s' if v != 1 else ''}"]
    a, b = _in_new_york(text), _in_new_york(theirs)
    said_ = _where_they_part(a, b) if b and _short(a) == _short(b) else ""
    return [ISO_DAY.sub(lambda m: I.day_words(m.group()), said_ or _short(text))]


def subtitle_between(me: dict, other: dict | None) -> str:
    """What this result's plan does that its sibling's does not, in the plan's own words: "exit 15:55 · slippage 1 cents a share".
    "" without a sibling; "the same plan as <id>, run again" when nothing differs."""
    if not other:
        return ""
    paths = list(dict.fromkeys([*me["parts"], *other["parts"]]))
    differ = [k for k in paths if _said(me).get(k) != _said(other).get(k)]
    seeds = me.get("random_seed") != other.get("random_seed")
    if me.get("random_seed") is not None and (differ or seeds) and "direction" not in differ and "direction" in me["parts"]:
        differ.insert(0, "direction")   # two coin-flip runs differ in their seed alone: still said first, as a baseline
    if not differ:
        return f"the same plan as {other['id']}, run again"
    phrases = list(dict.fromkeys(x for k in differ for x in _phrase(k, me, other) if x))
    more = len(phrases) - SUBTITLE_MOST
    return " · ".join(phrases[:SUBTITLE_MOST]) + (f" · and {more} more" if more > 0 else "")


def _sibling(me: dict, pool: list[dict]) -> dict | None:
    """The other stored result of the same kind and symbol with the most plan parts in common: an identical one before any other (three runs of one
    plan said three different things of themselves, V14); then the nearest in time. An identical plan is a sibling only when it was stored EARLIER:
    "the same plan as X, run again" is said of the later run alone, never of both (users r2 A9: two results each claimed to be a
    re-run of the other)."""
    best, key = None, None
    mine = (_seconds(me["created"]) or 0, me["id"])
    for o in pool:
        if o["id"] == me["id"] or o["kind"] != me["kind"] or o["symbol"] != me["symbol"] or o.get("asset_class") != me.get("asset_class"):
            continue
        same = sum(1 for k, v in _said(me).items() if _said(o).get(k) == v)
        if not same or 2 * same < len(me["parts"]):   # a plan sharing under half its parts is no sibling: its subtitle would list everything
            continue
        differs = _said(me) != _said(o) or me.get("random_seed") != o.get("random_seed")
        if not differs and (_seconds(o["created"]) or 0, o["id"]) >= mine:
            continue  # a later (or same-instant, higher id) identical run is not what this one was run again from
        k = (not differs, not differs and o.get("same") == me.get("same"), same, -abs((_seconds(o["created"]) or 0) - (_seconds(me["created"]) or 0)), o["id"])
        if key is None or k > key:
            best, key = o, k
    return best


def _newer(old: dict, new: dict) -> dict:
    """What an older result says of the newest one of the same plan: where it is, and what was different when it was calculated."""
    ways = [f"by version {new['engine']} of the calculation"] if new["engine"] and new["engine"] != old["engine"] else []
    if old["data"] and new["data"] != old["data"]:
        ways.append("on the data stored by then")
    if not ways and new["code"] != old["code"]:
        ways.append("after the code that calculates it had changed")
    day = _local(new["created"])
    text = "The same plan was calculated again" + (f" on {I.day_words(day.date().isoformat())}" if day else "") + (f", {' and '.join(ways)}" if ways else "") + "."
    if new["status"] not in ("confirmed", "empty"):
        text += " That result is withheld."
    return {"id": new["id"], "href": f"/r/{new['id']}", "created": new["created"], "status": new["status"], "text": text}


def _beside_others() -> tuple[dict[str, str], dict[str, dict]]:
    """({result id: subtitle}, {result id: the newest result of the same plan, when it is another one}) of every stored result,
    worked out again only when a record file was added, changed or removed."""
    root = results_dir()
    if not root.is_dir():
        return {}, {}
    files = [(p, _stat(p)) for p in sorted(root.glob("*.json")) if not p.name.endswith(".head.json")]
    files = [(p, sig) for p, sig in files if sig is not None]
    sig_all = tuple((p.name, *sig) for p, sig in files)
    hit = _subs.get(str(root))
    if hit is not None and hit[0] == sig_all:
        return hit[1], hit[2]
    facts = [f for p, sig in files if (f := _record_facts(p, sig)) is not None]
    named: dict[str, list[dict]] = {}
    for f in facts:
        named.setdefault(f["title"], []).append(f)
    # beside another one of the same name only: the name says the plan, and a second line repeated a piece of it, cut off (V14)
    subs = {f["id"]: subtitle_between(f, _sibling(f, named[f["title"]])) for f in facts}
    newest: dict[str, dict] = {}
    for f in facts:
        held = newest.get(f["same"])
        if f["same"] and (held is None or (f["created"], f["stored"]) > (held["created"], held["stored"])):
            newest[f["same"]] = f
    newer = {f["id"]: _newer(f, n) for f in facts if (n := newest.get(f["same"])) is not None and n is not f}
    _subs[str(root)] = (sig_all, subs, newer)
    return subs, newer


def subtitles() -> dict[str, str]:
    """{result id: subtitle} of every stored result."""
    return _beside_others()[0]


def _practice_entries() -> list[dict]:
    from strata.practice import library as PL, sets
    try:
        return PL.entries()
    except Exception as e:  # noqa: BLE001  (a practice set that cannot be read must not empty the Library)
        sets.fault(e)
        return []


def _all() -> tuple[list[dict], list[dict]]:
    _await_warm()  # V13 fix9: while the start-up's warm-up fills the memos, wait for it rather than do the same work beside it
    asked = _asked_since()
    items = [_result_entry(h, asked.get(str(h["result_id"]))) for h in heads()] + _db_entries() + _practice_entries()
    subs, newer = _beside_others()
    for e in items:
        result = e["kind"] in ("study", "backtest")
        e["subtitle"], e["newer"] = (subs.get(e["_id"], ""), newer.get(e["_id"])) if result else ("", None)
    groups = _group_all(items)
    items.sort(key=lambda e: (str(e["created"]), e["_id"]), reverse=True)
    return items, groups


def _held(items: list[dict], of) -> list[str]:
    """The values a filter offers: those the entries hold, the most frequent first."""
    n: dict[str, int] = {}
    for e in items:
        k = of(e)
        if k:
            n[k] = n.get(k, 0) + 1
    return sorted(n, key=lambda k: (-n[k], k))


def _state(e: dict) -> str:
    """How far an entry can still be believed (strata.plan.affected's levels), "current" when nothing is known against it."""
    stale = e.get("stale")
    return "current" if not stale else (stale.get("level") if isinstance(stale, dict) else None) or "unknown"


def _plain(x: Any) -> str:
    """A text as the search compares it: a figure is found as it is shown and as it is typed ("$13,975", "13,975", "13975"; "0.50%", "0.5%"), with either minus sign."""
    t = re.sub(r"(?<=\d),(?=\d{3})|\$", "", str(x or "").lower().replace("\u2212", "-"))
    return " ".join(re.sub(r"(?<=\d)\.(\d*?)0+(?!\d)", lambda m: "." + m[1] if m[1] else "", t).split())


BESIDE = ("days", "options", "futures")   # what a result can be set beside: questions of how often, tests of options and shares, tests of futures


def entries(q: str | None = None, kind: str | None = None, limit: int = 200, offset: int = 0, symbol: str | None = None, by: str | None = None,
            state: str | None = None, recent: bool = False, beside: str | None = None) -> dict:
    """GET /api/lib/entries: {"entries", "total", "found", "offers", "groups"} newest first. `kind` is one of KINDS (or "result" for
    both kinds of result); `q` is found in the title, the question, the sentence shown, the headline, the symbol, the id or the reading: the
    entries that hold it as one text first, then those that hold each of its words. `symbol`, `by` (who made
    it) and `state` narrow what was found, over everything that is saved and not only the page asked for: `total` counts what is left,
    `found` what there was before, and `offers` the values each of the three can take. The groups are those of the entries left, each
    with its full count. What earlier looks at a followed idea calculated is left out and counted (`earlier_looks`). `beside` (one of
    BESIDE) keeps what can be compared with a result of that sort. `recent` leaves out what the page Check the numbers and a followed idea
    calculated: a short list of the last answers is for what was asked."""
    kind = (kind or "").strip().lower()
    if kind and kind not in KINDS + ("result", "all"):
        raise LibraryError("invalid", f"`kind` is one of {', '.join(KINDS)}, or result; {kind!r} was given.")
    if not 1 <= int(limit) <= 10_000 or int(offset) < 0:
        raise LibraryError("invalid", "`limit` is 1 to 10,000 and `offset` is 0 or more.")
    if beside and beside not in BESIDE:
        raise LibraryError("invalid", f"`beside` is one of {', '.join(BESIDE)}; {beside!r} was given.")
    items, groups = _all()
    passed = _earlier_looks(items) - {(q or "").strip().lower()}   # an id that was typed is found whatever made it
    groups = _counted(groups, items, passed)
    items = [e for e in items if e["_id"] not in passed]
    if recent:
        items = [e for e in items if not e.get("check")]
    if kind == "result":
        items = [e for e in items if e["kind"] in ("study", "backtest")]
    elif kind and kind != "all":
        items = [e for e in items if e["kind"] == kind]
    if beside:
        items = [e for e in items if e["status"] in ("confirmed", "empty") and (e.get("counts_days") if beside == "days" else
                 e["kind"] == "backtest" and (e.get("asset_class") == "future") == (beside == "futures"))]
    needle = _plain((q or "")[:200])
    if needle:
        held = [(e, [_plain(x) for x in (e["title"], e.get("question"), *(e.get("changes") or ()), *(e.get("_asked") or ()), e["headline"], e.get("figure"), e.get("_net"), e.get("subtitle"), e["symbol"], e["_id"], e["_reading"])]) for e in items]
        words, whole = needle.split(), {id(e) for e, xs in held if any(needle in x for x in xs)}
        # the entry of that id, then those that hold the words together, then those that hold each of them somewhere
        items = sorted((e for e, xs in held if id(e) in whole or all(any(w in x for x in xs) for w in words)), key=lambda e: (e["_id"] != needle, id(e) not in whole))
    offers = {"symbols": _held(items, lambda e: e["symbol"]), "makers": _held(items, lambda e: e["source"]), "states": _held(items, _state)}
    found = len(items)
    items = [e for e in items if (not symbol or e["symbol"] == symbol) and (not by or e["source"] == by) and (not state or _state(e) == state)]
    keep = {e["group"] for e in items}
    return {"entries": [_public(e) for e in items[offset:offset + limit]], "total": len(items), "found": found, "offers": offers,
            "groups": [g for g in groups if g["id"] in keep], "earlier_looks": len(passed)}


def group(gid: str) -> dict:
    """GET /api/lib/groups/{gid}: the group and its entries in order (seq, then created)."""
    if not isinstance(gid, str) or not GROUP_ID.match(gid):
        raise LibraryError("not_found", "That is not a group of the library.")
    items, groups = _all()
    passed = _earlier_looks(items)
    g = next((x for x in _counted(groups, items, passed) if x["id"] == gid), None)
    items = [e for e in items if e["_id"] not in passed]
    if g is None:
        raise LibraryError("not_found", "There is no such group in the library.")
    return {"group": g, "entries": _ordered(items, gid)}


def _ordered(items: list[dict], gid: str) -> list[dict]:
    es = [e for e in items if e["group"] == gid]
    timed = gid.startswith("t")
    es.sort(key=lambda e: ((e["seq"] if e["seq"] is not None else 10 ** 9) if not timed else 0, str(e["created"]), e["_id"]))
    return [_public(e) for e in es]


def _neighbours(rid: str) -> dict:
    items, groups = _all()
    me = next((e for e in items if e["_id"] == rid and e["kind"] in ("study", "backtest")), None)
    if me is None:
        return {"group": None, "previous": None, "next": None, "uses": [], "used_by": [], "run_again_from": None, "run_again_as": []}
    passed = _earlier_looks(items) - {rid}
    g = next((x for x in _counted(groups, items, passed) if x["id"] == me["group"]), None)
    order = _ordered([e for e in items if e["_id"] not in passed], me["group"])
    i = next((k for k, e in enumerate(order) if e["ref"] == me["ref"]), None)
    by_id = {e["_id"]: e for e in items if e["kind"] in ("study", "backtest")}
    src = by_id.get(me.get("_again") or "")
    # a result run again (after the prices it was missing were fetched, or changed on its page), and the result it was run again
    # from: only between results of the same kind of plan (V13 fix7, review 2 R2-7: before, any id could be stored as the source,
    # and a link is stored for good, so one that names a result of another kind is not drawn)
    return {"group": g, "previous": order[i - 1] if i else None, "next": order[i + 1] if i is not None and i + 1 < len(order) else None,
            "uses": [_public(by_id[u]) for u in me["uses"] if u in by_id],
            "used_by": [_public(e) for e in sorted(by_id.values(), key=lambda e: str(e["created"])) if rid in e["uses"]],
            "run_again_from": _public(src) if src is not None and src.get("_plan_kind") == me.get("_plan_kind") else None,
            "run_again_as": [_public(e) for e in sorted(by_id.values(), key=lambda e: str(e["created"]), reverse=True)
                             if e.get("_again") == rid and e.get("_plan_kind") == me.get("_plan_kind") and (e.get("_origin") or {}).get("by") != "follow"]}


# ----------------------------------------------------------------------------- one result
def _check(rec: dict) -> dict:
    chk = rec.get("check") if isinstance(rec.get("check"), dict) else {}
    agree = bool(chk.get("agree"))
    failed = [{"name": str(c.get("name") or ""), "detail": str(c.get("detail") or "")} for c in chk.get("checks") or []
              if isinstance(c, dict) and not c.get("ok")]
    if rec.get("kind") == "backtest":
        cov = _coverage_of(rec)
        n = cov["trades"]
        if failed:
            line = f"Not all checks passed: {', '.join(f['name'] for f in failed[:3])}."
        elif not n:
            line = "Checked: the entry moments were worked out twice by two independently written programs and agree; there was no trade to audit."
        else:
            read = ("the prices are theoretical, so no stored price was read" if cov["prices"] == "theoretical" else
                    f"the stored option prices were read for {cov['prices_read_for']:,} of them")
            line = (f"Checked: the entry moments were worked out twice by two independently written programs and agree, and an independent audit "
                    f"checked all {n:,} trade{'s' if n != 1 else ''} against the plan ({read}).")
    else:
        line = ("Checked: two independently written programs calculated this from one definition and agree session by session." if agree else
                "Not checked: the two calculations of this plan do not agree.")
    return {"agree": agree, "method": _method_of(rec), "line": line, "failed": failed}


def _withheld_check(rec: dict, brief: dict) -> dict:
    c = brief.get("check") or {}
    if rec.get("kind") == "backtest":
        failed = [{"name": str(x.get("name") or ""), "detail": str(x.get("in_words") or "")} for x in c.get("failed") or [] if isinstance(x, dict)]
    else:
        failed = [{"name": "the two calculations differ", "detail": str(x)} for x in c.get("differ_in") or []]
    return {"agree": False, "method": c.get("method"), "line": I.withheld_reason(rec), "failed": failed}


def _base_view(rec: dict) -> dict:
    """Everything of a ResultView that depends on the record alone (kept with the parsed record)."""
    rid = rec.get("result_id")
    origin = rec.get("origin") if isinstance(rec.get("origin"), dict) else None
    source, label = _source_of(origin)
    asked, changes = asked_and_changed(rec.get("question"), origin)
    base = {"id": rid, "kind": rec.get("kind"), "title": W.title(rec.get("plan")), "question": asked, "changes": changes, "created": rec.get("created") or "",
            "symbol": rec.get("symbol"), "conclusion": None, "origin": origin, "engine_version": rec.get("engine_version"), "source": source, "source_label": label, "plan": rec.get("plan") or {},
            "asset_class": rec.get("asset_class")}
    if rec.get("asset_class") == "future":
        # a futures record has its own layout (series, entries, intervals; no option trades): the futures module's view of it
        from strata.futures import tools as FT, words as FW
        view = FT.library_view(rec)
        if I.no_result(rec):
            # both calculations agree that there was nothing to count: an answer of "none" with its reasons, as for shares and options. The page
            # called it withheld because "its two calculations did not agree" (V14)
            page = {**(view.get("futures") or {}), "empty_lead": "Change the dates, the times or the rule, and run it again."}
            return {**base, **view, "status": "confirmed", "empty": True, "conclusion": _none_counted(rec), "futures": page}
        return {**base, **view, "conclusion": FW.conclusion({**rec, **{k: view[k] for k in ("figures", "intervals") if view.get(k)}})}
    if not I.confirmed(rec) and not I.no_result(rec):
        brief = _withheld_brief(rec)
        notes = brief.get("notes") or []
        if I.missing_prices_only(rec):
            # the answer's lead says this already, in the page's words (the stored note points at "the record's coverage block")
            notes = [n for n in notes if not str(n).startswith("Some contract-days these trades were held through")]
        return {**base, "status": "withheld", "headline": brief.get("headline") or "", "reading": brief.get("reading") or "",
                "parts": brief.get("parts") or [], "assumptions": brief.get("assumptions") or [], "conventions": brief.get("conventions") or [],
                "notes": notes, "check": _withheld_check(rec, brief), "answer": I.answer(rec),
                "study": None, "backtest": None, "unconfirmed": brief.get("unconfirmed"),
                "coverage": _contract_days_of(rec) if rec.get("kind") == "backtest" else None}
    # a run in which nothing qualified (status "empty", every check passed) is a confirmed answer of "no trades" (or "no session"),
    # shown with the reasons its entry moments were skipped, never as withheld (users r1 #297); `empty` tells the page which
    out = {**base, "status": "confirmed", "empty": I.no_result(rec), "headline": rec.get("headline") or "", "reading": rec.get("reading") or "",
           "parts": rec.get("parts") or [], "assumptions": rec.get("assumptions") or [], "conventions": rec.get("conventions") or [],
           "notes": rec.get("notes") or [], "check": _check(rec), "answer": I.answer(rec), "study": None, "backtest": None, "unconfirmed": None}
    if rec.get("kind") == "study":
        out["study"] = {"sessions": rec.get("sessions") or {}, "not_stored": I.not_stored(rec.get("sessions")), "by_minute": I.by_minute(rec), "conditions": rec.get("conditions") or [], "selected": rec.get("selected"),
                        "not_evaluable": rec.get("not_evaluable"), "measures": I.study_measures(rec), "insight": I.study(rec)}
    else:
        s = I.series(rec) or {}
        trades = I._trades(rec)
        ok, why = CP.recostable(rec)
        out["backtest"] = {"figures": rec.get("figures") or {}, "period": rec.get("period") or {}, "prices": rec.get("prices") or {},
                           "entries": rec.get("entries") or {}, "account": s.get("account"), "costs": s.get("costs"), "equity": s.get("equity") or [],
                           "drawdown": s.get("drawdown") or [], "histogram": s.get("histogram") or {"edges": [], "counts": []},
                           "monthly": s.get("monthly") or [], "yearly": s.get("yearly") or [],
                           "positions": (rec.get("figures") or {}).get("by_position") or [], "exit_kinds": _exit_kinds(rec, trades),
                           "exit_reasons": exit_reasons(trades),
                           # engine 7.2.3: the basis targets and stops were checked on, the late price exits and the slippage charged a share,
                           # as the record holds them (lead's decisions on ranks 1, 2 and 14); null for records made before
                           "trigger_basis": (rec.get("figures") or {}).get("trigger_basis"), "trigger_basis_words": I.trigger_basis_words(rec),
                           "late_price_exits": (rec.get("figures") or {}).get("late_price_exits"),
                           "slippage_per_share": I.slippage_charged(rec, trades),
                           "coverage": _contract_days_of(rec), "early_closes": rec.get("early_closes") if isinstance(rec.get("early_closes"), dict) else None,
                           "unresolved": [unresolved_row(t) for t in rec.get("_unresolved") or [] if isinstance(t, dict)],
                           "beside": _beside_figures(rec),
                           "insight": I.backtest(rec), "recost": {"ok": ok, "why": why},
                           "drawdown_dates": drawdown_dates(rec), "what_if": _what_if(rec)}
    out["conclusion"] = W.conclusion({**out, "_raw": rec.get("_raw")})
    return out


def _beside_figures(rec: dict) -> list[str]:
    """The record's own notes that change what its figures mean: they belong beside the figures, not in a fold further down."""
    return [n for n in rec.get("notes") or [] if isinstance(n, str) and (n.startswith("Dividends are not counted") or "the store does not say when" in n)]


def _what_if(rec: dict) -> dict | None:
    """The same trades with fewer of them, or at other costs (strata.plan.whatif), with the one sentence they support."""
    from strata.plan import whatif
    try:
        w = whatif.rows(rec)
    except (KeyError, TypeError, ValueError):  # a record of another version: its page shows the figures without this strip
        return None
    return {**w, "sentence": whatif.sentence(w)} if w else None


def session_moves(rid: str, kit) -> dict:
    """GET /api/lib/results/{id}/moves: how far the price went on each day between the moments the study is about."""
    from strata.plan import moves
    from strata.plan.worker import JobError
    rec, _ = _cached(rid)
    if not I.confirmed(rec):
        raise LibraryError("withheld", "This result is withheld as unconfirmed, so its days are not shown as results.")
    if rec.get("kind") != "study":
        raise LibraryError("invalid", "This is a backtest: it has trades, not sessions.")
    try:
        return moves.moves(rec, kit)
    except JobError as e:   # the engine is older than its files, say: what stands in the way in words, and asking again does not help
        raise LibraryError("withheld", e.message) from None


def drawdown_dates(rec: dict) -> dict | None:
    """The dates of the largest fall in dollars (users r2 A6), worked out when the record is read from its stored daily account
    (`_raw.equity`), walked as plan/backtest._drawdown walks it: the day of the peak it fell from (None when that peak is the
    starting capital, before the first day), the day of its low, and the first later day back at or above that peak (None when
    the account never got back). Nothing is stored. None when the walk does not give the stored max_drawdown_dollars (to the
    cent): the dates would then be of another fall than the figure shown, so none are given."""
    import math
    raw = [(str(d), float(v)) for d, v in ((rec.get("_raw") or {}).get("equity") or []) if I._num(v) is not None]
    stored = I._num((rec.get("figures") or {}).get("max_drawdown_dollars"))
    if not raw or stored is None or stored <= 0:
        return None
    cap = I._capital(rec)
    peak, peak_d, dd, best = (float(cap) if cap is not None else -math.inf), None, 0.0, None
    for d, v in raw:
        if v > peak:
            peak, peak_d = v, d
        if peak - v > dd:
            dd, best = peak - v, (peak_d, d, peak)
    if best is None or abs(dd - stored) > 0.01:
        return None
    p, t, level = best
    return {"peak_date": p, "trough_date": t, "recovered_date": next((d for d, v in raw if d > t and v >= level), None)}


# the engine's exit reasons in a user's words (the page shows `label`; it derives nothing): the rule that closed each trade
EXIT_REASON_LABELS = {"time_exit": "planned closing time", "dte_exit": "planned days before expiration", "max_hold": "longest planned hold",
                      "profit_target": "profit target", "stop_loss": "stop", "trailing_stop": "trailing stop",
                      "underlying_target": "the underlying reached the plan's target level", "underlying_stop": "the underlying reached the plan's stop level",
                      "underlying_up": "exit on a rise of the underlying", "underlying_down": "exit on a fall of the underlying",
                      "custom_exit": "the plan's own exit rule",
                      "strike_breach": "the underlying crossed a strike", "greek_stop": "a Greek limit of the plan", "roll": "rolled",
                      "daily_loss_limit": "daily loss limit", "expired_worthless": "expired worthless", "cash_settled": "settled at expiration",
                      "exercised": "exercised at expiration", "assigned": "assigned at expiration", "end_of_data": "the stored prices ended"}


def exit_reasons(trades: list[dict]) -> list[dict]:
    """[{reason, label, count}] over the trades, most frequent first: the rule that closed each trade (insight.exit_rule; a reason with
    no label of its own is shown with its underscores as spaces)."""
    n: dict = {}
    for t in trades:
        r = I.exit_rule(t) or "not recorded"
        n[r] = n.get(r, 0) + 1
    return [{"reason": r, "label": EXIT_REASON_LABELS.get(r, r.replace("_", " ")), "count": c}
            for r, c in sorted(n.items(), key=lambda kv: (-kv[1], kv[0]))]


def _exit_kinds(rec: dict, trades: list[dict]) -> list[dict]:
    """How the trades were closed, and after them the positions that have no exit price (kept apart from the trades)."""
    out = I.exit_kinds(trades)
    n = len([t for t in rec.get("_unresolved") or [] if isinstance(t, dict)])
    if n and not any(k["kind"] == "unavailable" for k in out):
        out.append({"kind": "unavailable", "label": I.EXIT_LABELS["unavailable"], "count": n})
    return out


def result_view(rid: str) -> dict:
    """GET /api/lib/results/{id}: ResultView (CONTRACT C), with `stale` (V13 staleness contract, worked out now), `asked_again`
    (each later identical request answered from this stored record; the record itself is unchanged) and `newer` (the newest result
    of the same plan when it is another one: {"id", "href", "created", "status", "text"}, else null; library entries have it too)."""
    rec, derived = _cached(rid)
    if "view" not in derived:
        derived["view"] = _base_view(rec)
    return {**derived["view"], "neighbours": _neighbours(rid), "stale": stale_of(rid, rec), "asked_again": _asked_again(rid),
            "subtitle": subtitles().get(rid, ""), "newer": _beside_others()[1].get(rid), "batch": batch_view(rec), "followed": _followed(rid)}


def _followed(rid: str) -> list[dict]:
    """The ideas that were frozen from this result, or whose days since it holds (strata.plan.follow)."""
    from strata.plan import follow
    try:
        return follow.about(rid)
    except Exception:  # noqa: BLE001  (a database that is locked or older must not keep a saved result from being read)
        return []


COMPARE_MOST = 12  # a comparison takes 2 to 12 backtests (plan/compare.py)


def batch_view(rec: dict) -> dict | None:
    """Contract C-6 (users r2 A10): {"size", "stored", "compare"} when the result was run as one of several settings together
    (`run_backtests`), else None. `size` = the settings of that call, `stored` = how many of them are stored, `compare` = the page
    comparing it with the others (the confirmed backtests of the call; at most 12, those nearest to it in the call's order)."""
    b = _batch_of(rec)
    if not b:
        return None
    rid = rec.get("result_id")
    members = []
    for h in heads():
        hb = (h.get("origin") or {}).get("batch") if isinstance(h.get("origin"), dict) else None
        if isinstance(hb, dict) and hb.get("id") == b["id"]:
            members.append((hb.get("index") if isinstance(hb.get("index"), int) else 10 ** 6, h))
    members.sort(key=lambda x: (x[0], str(x[1].get("result_id"))))
    comparable = [(i, h["result_id"]) for i, h in members if h.get("kind") == "backtest" and h.get("status") == "confirmed"
                  and isinstance(h.get("result_id"), str)]
    me = b["index"] if b["index"] is not None else 10 ** 6
    pick = sorted(comparable, key=lambda x: (x[1] != rid, abs(x[0] - me), x[0]))[:COMPARE_MOST]
    ids = [r for _, r in sorted(pick)]
    size = b["of"] if b["of"] is not None else len(members)
    return {"size": size, "stored": len(members),
            "compare": ("/compare?ids=" + ",".join(ids)) if len(ids) >= 2 and rid in ids else None}


# ----------------------------------------------------------------------------- staleness (V13, plan/affected.py)
_market: dict = {}  # market folder -> its store


def _market_store():
    """The market store, for staleness (data added since a result's last session); None when there is no market folder (a
    reader does not create one)."""
    from strata.config import get_settings
    root = get_settings().market_dir
    key = str(root)
    if key not in _market:
        try:
            _market[key] = _store() if root.is_dir() else None
        except Exception:  # noqa: BLE001  (a store that cannot be opened: staleness says nothing about data added)
            _market[key] = None
    return _market[key]


def stale_of(rid: str, rec: dict | None = None) -> dict | None:
    """`stale` of a stored result: None when the current engine on the data as it is now would calculate it, otherwise
    {"engine", "current", "reasons", "can_rerun", "level"}. Each record is read for it once per process (records never change)."""
    from strata.plan.toolkit import stale_with_level
    _await_warm()  # V13 fix9: a result's page asked during the warm-up waits for it (it would work out the same facts beside it)
    try:
        return stale_with_level(results_dir() / f"{check_id(rid)}.json", _market_store(), rec)
    except Exception:  # noqa: BLE001  (a record that cannot be judged is shown without the mark, never hidden)
        import logging
        logging.getLogger("strata.plan").exception("staleness of %s", rid)
        return None


# ----------------------------------------------------------------------------- the warm-up after a start (V13 fix9)
# The first listing after a start used to take about a second: every record's staleness facts (plan/affected.py facts_of, the
# strike ladders of review E1 among them), the parsed heads and the subtitles were worked out by that request. The serving engine
# now works them out once, in a background thread, right after it first answered /api/health (strata.api.app): with the same
# functions, into the same memos a request fills, so an answer is the same whoever filled them. A request that arrives meanwhile
# waits for the warm-up (at most WARM_WAIT_SECONDS) instead of repeating its work. A warm-up that fails, or is stopped because the
# server stops (strata.api.app's lifespan), leaves no memo behind (_forget_warm), and a request then works everything out as it did
# before. Nothing is written anywhere.
WARM_WAIT_SECONDS = 60.0
_warm_cv = threading.Condition()
_warm: dict = {"thread": None, "runs": 0, "failed": 0}  # the thread warming now (or None); how many warm-ups ran, and failed
_warm_stop = threading.Event()


def _await_warm(timeout: float | None = None) -> None:
    """Return at once unless another thread is warming the memos; then wait until it is done (or `timeout` seconds passed)."""
    if _warm["thread"] is None:
        return
    me = threading.current_thread()
    with _warm_cv:
        if _warm["thread"] is None or _warm["thread"] is me:
            return
        _warm_cv.wait_for(lambda: _warm["thread"] is None, WARM_WAIT_SECONDS if timeout is None else timeout)


def warm() -> bool:
    """Work out what the library's list needs, record by record: each record's staleness facts (`stale_of`, as `_result_entry`
    asks for them) and its subtitle facts (`_record_facts`, as `subtitles` reads them), then the list itself (thrown away; the memos
    stay). True when it ran to the end. False when another warm-up is running, when it failed, or when the server began to stop
    (`stop_warm`, looked at between two records): its memos are then cleared, as if it had never run."""
    me = threading.current_thread()
    with _warm_cv:
        if _warm["thread"] is not None and _warm["thread"] is not me:
            return False
        if _warm["thread"] is None:
            _warm_stop.clear()  # called directly (start_warm claims the slot for its thread, and clears this, before starting it)
        _warm["thread"] = me
        _warm["runs"] += 1
    ok = False
    try:
        root = results_dir()
        for h in heads():
            if _warm_stop.is_set():
                break
            p = root / f"{h['result_id']}.json"
            sig, rec = _stat(p), None
            try:
                rec = json.loads(p.read_text())   # parsed once for both: with hundreds of results that is half the time
            except (OSError, ValueError):
                pass
            stale_of(str(h["result_id"]), rec if isinstance(rec, dict) else None)
            if sig is not None and isinstance(rec, dict):
                _record_facts(p, sig, rec)
        for p in (sorted(root.glob("*.json")) if root.is_dir() else []):
            if _warm_stop.is_set():
                break
            if not p.name.endswith(".head.json") and (sig := _stat(p)) is not None:
                _record_facts(p, sig)
        if not _warm_stop.is_set():
            _all()
            ok = True
    except Exception:  # noqa: BLE001  (a warm-up that fails must not stop anything: requests work it out as before)
        import logging
        logging.getLogger("strata.plan").exception("warming the library failed; the first request works it out")
        _warm["failed"] += 1
    finally:
        if not ok:
            try:
                _forget_warm()
            except Exception:  # noqa: BLE001
                pass
        with _warm_cv:
            _warm["thread"] = None
            _warm_cv.notify_all()
    return ok


def _forget_warm() -> None:
    """Every memo the list fills, emptied: what a warm-up that did not finish worked out is not kept."""
    clear_cache()
    _facts_of_file.clear()
    _subs.clear()


def stop_warm() -> None:
    """The server is stopping: a warm-up still running ends after the record it is on (it is a daemon thread in any case)."""
    _warm_stop.set()


def start_warm() -> threading.Thread | None:
    """Start `warm` in a daemon thread (it never delays the server's stop); None when one is running already."""
    t = threading.Thread(target=warm, name="strata-library-warm", daemon=True)
    with _warm_cv:
        if _warm["thread"] is not None:
            return None
        _warm["thread"] = t
        _warm_stop.clear()
    try:
        t.start()
    except Exception:  # noqa: BLE001  (no thread could be started: nothing is warmed, requests work it out as before)
        with _warm_cv:
            _warm["thread"] = None
            _warm_cv.notify_all()
        return None
    return t


def _asked_again(rid: str) -> list[dict]:
    from strata.plan.toolkit import ResultStore
    out = []
    for e in ResultStore(results_dir()).asked_again(rid):
        if isinstance(e, dict):
            source, label = _source_of(e.get("origin"))
            conv = (e.get("origin") or {}).get("conversation") if isinstance(e.get("origin"), dict) else None
            asked, changes = asked_and_changed(e.get("question"), e.get("origin"))
            out.append({"created": e.get("created") or "", "question": asked, "changes": changes, "source": source, "source_label": label,
                        "conversation": conv if isinstance(conv, str) else None})
    return out


# ----------------------------------------------------------------------------- cards: one result in a few lines
CARD_POINTS = 120          # points of the small account curve of a backtest card
CARD_MIN_GROUP = 30        # a group of fewer sessions is not drawn as a bar on a card (one session's 0% or 100% says nothing)
CARD_MIN_YEARS = 3         # a share is drawn year by year on a card only over this many calendar years of that size
_cards: dict = {}          # path -> (size, mtime_ns, card, facts)


def _thin(points: list, most: int = CARD_POINTS) -> list:
    """At most `most` points of a curve, evenly spaced, keeping the first, the last, the lowest and the highest."""
    pts = [p for p in points if isinstance(p, (list, tuple)) and len(p) >= 2 and _num(p[1]) is not None]
    if len(pts) <= most:
        return [list(p[:2]) for p in pts]
    keep = {0, len(pts) - 1, min(range(len(pts)), key=lambda i: pts[i][1]), max(range(len(pts)), key=lambda i: pts[i][1])}
    step = (len(pts) - 1) / (most - 1)
    keep |= {round(i * step) for i in range(most)}
    return [list(pts[i][:2]) for i in sorted(keep)]


def _groups_of(rec: dict) -> list[dict]:
    """The stored groups of a study (or its bands, for a study split by value): [{label, k, n, percent}] of frequency ones."""
    f = rec.get("figures") or {}
    raw = [g for g in f.get("groups") or [] if isinstance(g, dict)] or \
          [{**g, "label": g.get("group")} for g in f.get("split") or [] if isinstance(g, dict)]
    out = []
    for g in raw:
        m = g.get("measure") or {}
        if m.get("type") == "frequency" and _num(m.get("percent")) is not None and m.get("n"):
            out.append({"label": str(g.get("label") or ""), "k": int(m.get("k") or 0), "n": int(m["n"]), "percent": float(m["percent"])})
    return out


def _of(k: int, n: int) -> str:
    return f"{k:,} of {n:,} session{'s' if n != 1 else ''}"


def _bar_label(text: str, i: int, word: str) -> str:
    """A bar's label: the stored label when it is short (about 40 characters), else "<word> <n>" (the full text goes in the note)."""
    s = " ".join(str(text or "").split())
    return s if s and len(s) <= 40 else f"{word} {i + 1}"


ORDINAL = ["This measure", "Second measure", "Third measure", "Fourth measure", "Fifth measure", "Sixth measure"]


def _study_card(rec: dict, ans: dict) -> tuple[dict, dict | None]:
    """(answer, picture) of a study's card. The answer's figure, short sentences and wording are the view model's
    (insight.answer: figure / short / counted) when it has them; otherwise a figure is made from the stored measure
    ("50.9%", "1,385 of 2,720 sessions") and the short sentences from the stored figures. The condition tree is never put
    on a card. The picture is one bar per group or measure when there are three or more (two are said in words), or the
    stored spread of a value measure, or, when neither applies, the first share year by year; otherwise none."""
    ms = I.study_measures(rec)
    fig0 = (ms[0].get("figure") if ms else None) or {}
    groups = _groups_of(rec)
    grouped = bool((rec.get("figures") or {}).get("groups")) or (rec.get("figures") or {}).get("split") is not None
    figure = ans.get("figure") if isinstance(ans.get("figure"), dict) and ans["figure"].get("value") else None
    short = [str(s) for s in ans.get("short") or [] if str(s).strip()] if isinstance(ans.get("short"), list) else []
    lead = ""
    freq = [m for m in ms if (m.get("figure") or {}).get("type") == "frequency" and _num(m["figure"].get("percent")) is not None
            and (m["figure"].get("n") or 0)]
    if figure is None and not grouped:
        if fig0.get("type") == "frequency" and _num(fig0.get("percent")) is not None and fig0.get("n"):
            figure = {"value": I.pct(fig0["percent"]), "caption": _of(int(fig0.get("k") or 0), int(fig0["n"]))}
        elif fig0.get("type") == "statistics" and fig0.get("n") and _num(fig0.get("mean")) is not None:
            figure = {"value": I._value_text(rec, 0, fig0["mean"]), "caption": f"on average, over {int(fig0['n']):,} sessions"}
    if not short:
        if grouped and groups:
            if len(groups) <= 2:
                short = [f"{g['label']}: {I.pct(g['percent'])} ({g['k']:,} of {g['n']:,})." for g in groups]
                if len(groups) == 2:
                    d = round(groups[0]["percent"] - groups[1]["percent"], 1)
                    short.append(f"The difference is {abs(d):.1f} points." if d else "The two are the same.")
            else:
                found = [f["text"] for f in I.study(rec)["findings"] if f["id"] == "groups"]
                short = found[:1]
        elif figure is not None and len(freq) > 1 and fig0.get("type") == "frequency":
            for i, m in enumerate(freq[1:3], start=1):
                d = round(float(fig0["percent"]) - float(m["figure"]["percent"]), 1)
                rel = f"{abs(d):.1f} points {'lower' if d > 0 else 'higher'}" if d else "the same"
                word = ORDINAL[min(i, len(ORDINAL) - 1)].lower()
                short.append(f"A {word} on the same sessions came to {I.pct(m['figure']['percent'])} "
                             f"({_of(int(m['figure'].get('k') or 0), int(m['figure']['n']))}): {rel}.")
        elif figure is None:
            lead = _strip_symbol(str(ans.get("lead") or rec.get("headline") or ""))
    picture = None
    bars: list[dict] = []
    left_out = 0
    if grouped and groups:
        for i, g in enumerate(groups):
            if g["n"] < CARD_MIN_GROUP:
                left_out += 1
                continue
            bars.append({"label": _bar_label(g["label"], i, "Group"), "value": g["percent"],
                         "note": f"{g['label']}: {_of(g['k'], g['n'])}."})
    elif len(freq) > 1:
        for i, m in enumerate(freq):
            f = m["figure"]
            bars.append({"label": ORDINAL[min(i, len(ORDINAL) - 1)], "value": float(f["percent"]),
                         "note": f"{_sentence(str(m.get('label') or ''))} {_of(int(f.get('k') or 0), int(f['n']))}.".strip()})
    said = " ".join(short)
    if len(bars) >= 3 and not all(I.pct(b["value"]) in said for b in bars):   # bars that only repeat the sentences are left out
        cap = ("Share of sessions in each group of 30 sessions or more." if left_out else "Share of sessions, group by group.") if grouped \
            else "Share of sessions, measure by measure."
        picture = {"type": "bars", "caption": cap, "items": bars}
    elif ms and (ms[0].get("values") or {}).get("histogram", {}).get("counts"):
        h = ms[0]["values"]["histogram"]
        picture = {"type": "histogram", "caption": "How the value was spread over the sessions.", "edges": h["edges"],
                   "counts": h["counts"], "value_kind": ms[0].get("value_kind")}  # V13 (frontend-1): the card's axis in the value's unit
    if picture is None and not grouped and ms and (ms[0].get("figure") or {}).get("type") == "frequency" \
            and _num(ms[0]["figure"].get("percent")) is not None:
        # a share with nothing drawn beside it: whether it held year by year is the support a reader looks for first
        every = [y for y in ms[0].get("by_year") or [] if isinstance(y, dict) and _num(y.get("percent")) is not None]
        # a year is drawn at the server's ONE year cutoff, the one the analysis and the answer say (users r2 A3, contract C-2)
        years = [y for y in every if int(y.get("n") or 0) >= I.YEAR_MIN_SESSIONS]
        if len(years) >= CARD_MIN_YEARS:
            whole = float(ms[0]["figure"]["percent"])
            named = figure is not None and figure.get("value") == I.pct(whole)   # the card's own figure is this share
            # a year of fewer sessions has no bar, and the caption says so: the line is over every year, drawn or not
            only = f" (years of {I.YEAR_MIN_SESSIONS} sessions or more)" if len(years) < len(every) else ""
            picture = {"type": "bars", "orientation": "vertical",
                       "caption": f"{'The ' + I.pct(whole) if named else 'The first share'} year by year{only}. The line marks all years together.",
                       "reference": {"value": whole, "label": f"all years {I.pct(whole)}"},
                       "items": [{"label": str(y["year"]), "value": float(y["percent"]),
                                  "note": f"{_of(int(y.get('k') or 0), int(y['n']))}."} for y in years]}
    return {"lead": lead, "short": short, "figure": figure}, picture


def _strip_symbol(text: str) -> str:
    return re.sub(r"^[A-Z][A-Z0-9.]{0,7}\.\s+", "", text)


def _backtest_card(rec: dict, ans: dict) -> tuple[dict, dict | None, str | None]:
    s = I.series(rec) or {}
    eq = _thin(s.get("equity") or [])
    picture = {"type": "equity", "caption": "The account over the tested period, after costs.", "points": eq} if len(eq) >= 2 else None
    points = [str(p) for p in ans.get("points") or []]
    return {"lead": str(ans.get("lead") or ""), "short": [], "figure": None}, picture, (points[0] if points else None)


def _costs_of(plan: dict) -> tuple[float, float, float, float]:
    c = plan.get("costs") if isinstance(plan.get("costs"), dict) else {}
    keys = ("commission_per_contract", "slippage_percent", "slippage_dollars", "slippage_at_least")
    return tuple(round(float(_num(c.get(k)) or 0.0), 6) for k in keys)  # type: ignore[return-value]


def _facts(rec: dict) -> dict:
    """What the comparison offer needs of one result: symbol, tested period, cost setting, the rule (the plan without its
    costs and its assumptions) and whether the plan takes its sessions from another result."""
    plan = rec.get("plan") if isinstance(rec.get("plan"), dict) else {}
    tested = ((rec.get("period") or {}).get("tested") or {}) if isinstance(rec.get("period"), dict) else {}
    asked = plan.get("period") if isinstance(plan.get("period"), dict) else {}
    uses: list[str] = []
    _dates_uses(plan, uses)
    # the plan without its costs and without its free-text assumptions, as compare._strategy_key holds a strategy: two
    # plans that differ only in how their assumptions are worded are the same rule
    rule = json.dumps({k: v for k, v in plan.items() if k not in ("costs", "assumptions")}, sort_keys=True, default=str)
    return {"id": rec.get("result_id"), "kind": rec.get("kind"), "confirmed": I.confirmed(rec),
            "symbol": rec.get("symbol") or plan.get("symbol"),
            "start": tested.get("start") or asked.get("start"), "end": tested.get("end") or asked.get("end"), "costs": _costs_of(plan),
            "rule": rule, "uses": bool(uses), "created": rec.get("created") or ""}


def _backtest_row(rec: dict) -> dict | None:
    """A checked backtest in one row of a table (many results of one answer): the figures its answer sentence is made of,
    from the same trades by the same sums, already rounded as the sentence rounds them (dollars to the cent, the share of
    trades that made money to a tenth of a point), so that a browser formatting them cannot round a tie the other way and
    show another cent or another tenth than the sentence. None when it made no trade."""
    trades = I._trades(rec)
    if not trades:
        return None
    c = I.costs(trades)
    wins = sum(1 for t in trades if float(t.get("pnl") or 0) > 0)
    cents = lambda x: round(float(x), 2) + 0.0  # as insight.money rounds; + 0.0 turns -0.0 into 0.0
    return {"trades": len(trades), "before_costs": cents(c["before_costs"]), "costs": cents(c["slippage"] + c["commissions"]),
            "after_costs": cents(c["net"]), "made_money_percent": round(100 * wins / len(trades), 1) + 0.0,
            "costs_words": _cost_words(_costs_of(rec.get("plan") if isinstance(rec.get("plan"), dict) else {}))}


def _batch_of(rec: dict) -> dict | None:
    """Which run of several backtests at once a result belongs to, with the name it was given there ({"id", "index", "of",
    "label"}), or None. Results of one batch share their question, so the label is what tells them apart."""
    origin = rec.get("origin") if isinstance(rec.get("origin"), dict) else {}
    b = origin.get("batch") if isinstance(origin.get("batch"), dict) else None
    if not b or not isinstance(b.get("id"), str):
        return None
    label = b.get("label") if isinstance(b.get("label"), str) and b["label"].strip() else None
    index, of = b.get("index"), b.get("of")
    return {"id": b["id"], "index": index if isinstance(index, int) else None, "of": of if isinstance(of, int) else None,
            "label": label.strip()[:80] if label else None}


def card_of(rec: dict) -> dict:
    """A result's card (what an investigation shows of it): the question, the answer in a few words, at most one small
    picture, for a withheld result only why it is withheld, and for a backtest that made no trade (status "empty", every
    check passed) its own headline, which says why there was none."""
    rid = rec.get("result_id")
    asked, _ = asked_and_changed(rec.get("question"), rec.get("origin"))
    base = {"id": rid, "kind": rec.get("kind"), "title": W.title(rec.get("plan")), "question": asked, "created": rec.get("created") or "",
            "symbol": rec.get("symbol"), "status": "confirmed" if I.confirmed(rec) else "withheld",
            "answer": {"lead": "", "short": [], "figure": None}, "line": None, "picture": None, "why": None,
            "batch": _batch_of(rec), "row": None}
    if rec.get("status") == "empty":
        return {**base, "status": "empty", "why": str(rec.get("headline") or "No trade was made.")}
    if not I.confirmed(rec):
        return {**base, "why": I.withheld_reason(rec)}
    ans = I.answer(rec)
    if rec.get("kind") == "study":
        a, pic = _study_card(rec, ans)
        return {**base, "answer": a, "picture": pic}
    a, pic, line = _backtest_card(rec, ans)
    return {**base, "answer": a, "picture": pic, "line": line, "row": _backtest_row(rec)}


def _card_and_facts(rid: str) -> tuple[dict, dict]:
    """(card, facts) of one result, kept per file by size and modification time. A record already parsed for a page is used
    as it is; otherwise it is read here without pushing the pages' records out of their cache."""
    p = results_dir() / f"{check_id(rid)}.json"
    sig = _stat(p)
    if sig is None:
        raise LibraryError("not_found", f"There is no stored result {rid}.")
    key = str(p)
    with _lock:
        hit = _cards.get(key)
        if hit is not None and hit[:2] == sig:
            return hit[2], hit[3]
        kept = _records.get(key)
    if kept is not None and kept[:2] == sig:
        rec = kept[2]
    else:
        try:
            rec = json.loads(p.read_text())
        except (OSError, ValueError):
            raise LibraryError("not_found", f"The stored result {rid} cannot be read.") from None
        if not isinstance(rec, dict):
            raise LibraryError("not_found", f"The stored result {rid} cannot be read.")
    out = (card_of(rec), _facts(rec))
    with _lock:
        _cards[key] = (*sig, *out)
    return out


def result_card(rid: str) -> dict:
    """GET /api/lib/results/{id}/card: one result's card (the same as in its group's cards), with its `stale` worked out now
    (never kept with the card: data added since and the engine version change it while the file does not)."""
    return {**_card_and_facts(rid)[0], "stale": stale_of(rid), "subtitle": subtitles().get(rid, "")}


def _cost_words(c: tuple[float, ...]) -> str:
    com, pct_, dol, least = (*c, 0.0)[:4]
    if not any(c):
        return "with no costs"
    bits = []
    if com:
        bits.append(f"${com:,.2f} a contract")
    if pct_:
        bits.append(f"{pct_:g}% slippage")
    if dol:
        bits.append(f"${dol:,.2f} a share of slippage")
    if least:
        bits.append(f"at least ${least:g} a share")
    return "at " + " and ".join(bits) + ("" if pct_ or dol else " and no slippage")


def comparison_offer(facts: list[dict], most: int = 12) -> dict | None:
    """Which backtests of a group to offer to compare: those that share symbol and tested period and differ in their rule,
    at one cost setting. A set with no costs at all is chosen when there is one (the comparison page recalculates other
    costs itself), else any set; among the sets in question the largest, then (of sets of the same size) the one with the
    lowest costs (the nearest to the recorded prices), then the latest made. A backtest whose plan takes its sessions from
    another result is left out (it is a subset of a rule already there), and of results with the very same rule and costs
    only the first is kept. A rule is the plan without its costs and its free-text assumptions. The note says the same
    strategies were also run at N other cost settings only for settings at which every chosen rule was run, says some of
    them were when only some were, and says nothing of other settings otherwise. None when no set has two different
    rules."""
    sets: dict = {}
    for f in facts:
        if f.get("kind") != "backtest" or not f.get("confirmed") or f.get("uses") or not f.get("id"):
            continue
        k = (f.get("symbol"), f.get("start"), f.get("end"), (*(f.get("costs") or (0.0, 0.0, 0.0)), 0.0)[:4])
        s = sets.setdefault(k, {})
        s.setdefault(f["rule"], f)
    good = {k: list(v.values()) for k, v in sets.items() if len(v) >= 2}
    if not good:
        return None
    free = [k for k in good if not any(k[3])]
    key = max(free or good, key=lambda k: (len(good[k]), -k[3][1], -k[3][2], -k[3][3], -k[3][0], max(str(f["created"]) for f in good[k])))
    chosen = sorted(good[key], key=lambda f: (str(f["created"]), str(f["id"])))
    sym, start, end, costs = key
    rules = {f["rule"] for f in chosen}
    others = [set(v) & rules for k, v in sets.items() if k[:3] == key[:3] and k[3] != costs]
    every = sum(1 for o in others if o == rules)
    some = any(o and o != rules for o in others)
    n = len(chosen)
    shown = chosen[:most]
    period = f" from {I.day_words(start)} to {I.day_words(end)}" if start and end else ""
    what = f"the {n} strategies tested on {sym or 'the same symbol'}{period}, {_cost_words(costs)}"
    note = ""
    if every:
        note = (f"The same strategies were also run at {every} other cost setting{'s' if every != 1 else ''}; "
                "the comparison page recalculates costs itself.")
    elif some:
        note = "Some of these strategies were also run at other cost settings; the comparison page recalculates costs itself."
    if n > most:
        note = (note + " " if note else "") + f"At most {most} can be compared at once: the first {most} made are offered."
    return {"ids": [f["id"] for f in shown], "count": len(shown), "of": n, "symbol": sym, "start": start, "end": end,
            "costs": {"commission_per_contract": costs[0], "slippage_percent": costs[1], "slippage_dollars": costs[2], **({"slippage_at_least": costs[3]} if costs[3] else {})},
            "no_costs": not any(costs), "what": what, "note": note}


def offer_for(ids: list[str], most: int = 60) -> dict:
    """GET /api/lib/offer?ids=a,b,...: which of these results to offer to compare ({"offer": comparison_offer over them, or
    null}). For a page that shows the results of one answer: fifteen backtests that are five rules at three cost settings
    are offered as the five rules at one setting, never as "the first twelve". At most `most` ids are read; a result that
    is not stored is left out."""
    facts = []
    for rid in list(dict.fromkeys(ids))[:most]:
        check_id(rid)
        try:
            facts.append(_card_and_facts(rid)[1])
        except LibraryError:
            continue
    return {"offer": comparison_offer(facts)}


def group_cards(gid: str) -> dict:
    """GET /api/lib/groups/{gid}/cards: the group, its entries in order, the card of every result in it ({id: card}) and the
    comparison to offer (or null). One request for a whole investigation; each card is kept per stored file."""
    g = group(gid)
    cards, facts = {}, []
    subs = subtitles()  # what sets each result apart from its sibling, as on its page (w5-shell PATCH 3)
    for e in g["entries"]:
        if e["kind"] in ("study", "backtest") and e["ref"].startswith("result:"):
            rid = e["ref"].split(":", 1)[1]
            try:
                c, f = _card_and_facts(rid)
            except Exception:  # noqa: BLE001  (one unreadable result leaves its card out; the page says so and links to it)
                continue
            cards[rid] = {**c, "stale": e.get("stale"), "subtitle": subs.get(rid, "")}  # the entry's own `stale`, worked out once for this request
            facts.append(f)
    return {**g, "cards": cards, "offer": comparison_offer(facts)}


# ----------------------------------------------------------------------------- the trades of a backtest
def _backtest_record(rid: str) -> tuple[dict, dict]:
    rec, derived = _cached(rid)
    if not I.confirmed(rec) and not I.no_result(rec):  # a run in which nothing qualified is a confirmed "none": it has no trades, and is not withheld
        raise LibraryError("withheld", "This result is withheld as unconfirmed: a check of it failed, so its trades and sessions are not shown as results.")
    if rec.get("kind") != "backtest":
        raise LibraryError("invalid", "This is a study: it has sessions, not trades.")
    return rec, derived


def _leg_name(l: dict, with_exp: bool = False) -> str:
    if l.get("kind") == "stock" or l.get("right") not in RIGHT_WORD:
        return "shares"
    s = f"{float(l.get('strike') or 0):g} {RIGHT_WORD[l['right']]}"
    return s + (f" exp {l.get('expiration')}" if with_exp and l.get("expiration") else "")


def _what(t: dict, with_exp: bool = False) -> str:
    bits = []
    for l in t.get("legs") or []:
        q = int(abs(_num(l.get("contracts")) or 1))
        name = _leg_name(l, with_exp)
        if name == "shares":
            bits.append(f"{q:,} shares" if q else "shares")
            continue
        bits.append(("sold " if l.get("side") == "sell" else "") + (f"{q} x " if q > 1 else "") + name)
    return " + ".join(bits)


def _unit_price(t: dict, key: str) -> float | None:
    """The price per share of one unit of the position (a debit positive), after slippage: a single leg's own price. Every leg counts for the
    shares it stands for, a contract for its 100: a share bought and a call sold on it are what both cost together a share (V14: 100 shares were added a hundred times)."""
    legs = [l for l in t.get("legs") or [] if isinstance(l, dict)]
    if len(legs) == 1:
        return _num(legs[0].get(key))
    total = 0.0
    for l in legs:
        v = _num(l.get(key))
        if v is None:
            return None
        # the engine stores `ratio` already signed (-1 on a sold leg; its `side` is derived from that sign), so the side gives
        # the sign and the ratio only its size: multiplying by both turned a sold leg into a bought one and summed a spread
        each = _num(l.get("multiplier")) or (1.0 if l.get("kind") == "stock" else 100.0)
        total += (1 if l.get("side") == "buy" else -1) * v * abs(float(l.get("ratio") or 1)) * each / 100.0
    return total


def _hhmm(ts, on: str | None) -> str | None:
    return I._clock(ts, on)


def _row_legs(t: dict) -> list[dict]:
    """Each leg of a position as the table names it: side, contracts of the whole trade, strike, right, kind."""
    return [{"side": l.get("side"), "contracts": int(abs(_num(l.get("contracts")) or 0)), "strike": _num(l.get("strike")),
             "right": l.get("right"), "kind": l.get("kind") or "option", "expiration": l.get("expiration")}
            for l in t.get("legs") or [] if isinstance(l, dict)]


def trade_row(t: dict) -> dict:
    d = I.exit_detail(t)
    pnl = float(t.get("pnl") or 0)
    on = t.get("entry_date")
    return {"n": t.get("id"), "date": on, "position": t.get("strategy"), "what": _what(t),
            "entry_time": _hhmm(t.get("entry_ts"), on), "exit_time": _hhmm(t.get("exit_ts"), on),
            "entry_price": _unit_price(t, "entry_price"), "exit_price": _unit_price(t, "exit_price"),
            "contracts": int(sum(abs(_num(l.get("contracts")) or 0) for l in t.get("legs") or [] if l.get("kind", "option") == "option")),
            "units": int(_num(t.get("units")) or 1), "legs": _row_legs(t),
            "pnl": pnl, "before_costs": I.before_costs(t), "costs": float(t.get("commissions") or 0) + I.trade_slippage(t),
            "exit_kind": d["kind"], "exit_label": d["label"], "exit_delay_seconds": d["delay_seconds"] or None,
            # the exit in words, the rule first and then how it was carried out; a target or stop that waited for a leg says when it was
            # reached, how much later it was carried out and which leg had not traded (engine 7.2.3; users r1 A2)
            "exit_words": I.exit_words(t), "exit_late": d["late_price_exit"],
            # a target or stop reached on last known prices and never carried out (engine 7.2.4, review 2 E2-4); None on older records
            "exit_unfilled": d.get("unfilled_price_exit"),
            # why it closed, beside how fresh the exit price was: the price rule that fired (None for a clock exit or a settlement)
            "exit_reason": I.exit_rule(t) or None, "exit_rule": d["fired_rule"],
            "exit_sessions_late": d["sessions_late"], "exit_price_age_seconds": d["price_age_seconds"],
            "exit_age_recorded": d["age_recorded"], "flags": list(t.get("flags") or []), "win": pnl > 0}


def unresolved_row(t: dict) -> dict:
    """A position that has no exit price (engine 7.1.0 keeps these apart from the trades, in no figure)."""
    d = I.exit_detail(t)
    on = t.get("entry_date")
    return {"n": t.get("id"), "date": on, "position": t.get("strategy"), "what": _what(t), "entry_time": _hhmm(t.get("entry_ts"), on),
            "entry_price": _unit_price(t, "entry_price"), "units": int(_num(t.get("units")) or 1), "legs": _row_legs(t),
            "exit_requested_time": d["requested_time"], "exit_kind": "unavailable", "exit_label": I.EXIT_LABELS["unavailable"], "note": d["note"]}


def _contract_days_of(rec: dict) -> dict | None:
    """The record's count of contract-days its trades needed and how many were never downloaded (without the long list)."""
    c = rec.get("coverage")
    if not isinstance(c, dict):
        return None
    return {"pairs_needed": int(_num(c.get("pairs_needed")) or 0), "pairs_missing": int(_num(c.get("pairs_missing")) or 0),
            "trades_affected": int(_num(c.get("trades_affected")) or 0), "truncated": bool(c.get("truncated"))}


def trade_rows(rid: str) -> dict:
    """GET /api/lib/results/{id}/trades: every trade, compact."""
    rec, derived = _backtest_record(rid)
    if "rows" not in derived:
        derived["rows"] = [trade_row(t) for t in I._trades(rec)]
    return {"rows": derived["rows"], "total": len(derived["rows"])}


def _parts(rec: dict) -> dict[str, str]:
    return {str(p.get("path")): str(p.get("text") or "") for p in rec.get("parts") or [] if isinstance(p, dict)}


def _position_index(rec: dict, t: dict) -> int | None:
    pos = (rec.get("plan") or {}).get("positions") or []
    for i, p in enumerate(pos):
        if isinstance(p, dict) and p.get("label") == t.get("strategy"):
            return i
    return None


def _clock_of(at: Any) -> tuple[int, int, str] | None:
    """The hour, minute and time zone of a plan moment {"clock", "zone"} (None when it is not a fixed clock time)."""
    if not isinstance(at, dict) or not isinstance(at.get("clock"), str):
        return None
    try:
        hh, mm = (int(x) for x in at["clock"].split(":")[:2])
    except ValueError:
        return None
    return hh, mm, str(at.get("zone") or "America/New_York")


def _moment_matches(at: Any, ts: float | None) -> bool:
    """Whether a plan moment is the minute `ts` (unix seconds) of its session, in the moment's own time zone."""
    c = _clock_of(at)
    if c is None or ts is None or (_num((at or {}).get("minutes")) or 0):
        return False
    from zoneinfo import ZoneInfo
    try:
        d = datetime.fromtimestamp(int(ts), ZoneInfo(c[2]))
    except (KeyError, ValueError):
        return False
    return (d.hour, d.minute) == (c[0], c[1])


def _condition_sentence(cond: Any, text: str, t: dict, sym: str) -> str | None:
    """The plan's condition for this position with this session's own values, when the condition is the price at the signal's
    minute against the session's open (or its change from the open in percent) and the trade holds both values."""
    meta = t.get("meta") or {}
    price, opened, sig = _num(meta.get("signal_price")), _num(meta.get("entry_session_open")), _num(meta.get("signal_ts") or t.get("signal_ts"))
    if not isinstance(cond, dict) or cond.get("type") != "compare" or price is None or opened is None or sig is None or not opened:
        return None
    left, op, right = cond.get("left"), cond.get("op"), cond.get("right")
    at = _clock(sig)
    if isinstance(left, dict) and left.get("type") == "price" and isinstance(right, dict) and right.get("type") == "open" and op in OPS \
            and not (left.get("day") or 0) and not (right.get("day") or 0) and _moment_matches(left.get("at"), sig):
        rel = "above" if price > opened else "below" if price < opened else "equal to"
        held = {">": price > opened, ">=": price >= opened, "<": price < opened, "<=": price <= opened, "!=": price != opened}[op]
        if not held:
            return None
        return (f"At {at} {sym} was at {price:,.2f}, {rel} the session's open of {opened:,.2f}, so the plan's condition for this position "
                f"({text}) held.")
    if isinstance(left, dict) and left.get("type") == "change" and left.get("unit") == "percent" and isinstance(right, dict) \
            and right.get("type") == "number" and op in OPS and (left.get("from") or {}).get("type") == "open" \
            and (left.get("to") or {}).get("type") == "price" and not ((left.get("from") or {}).get("day") or 0) \
            and not ((left.get("to") or {}).get("day") or 0) and _moment_matches((left.get("to") or {}).get("at"), sig):
        ch = 100 * (price - opened) / opened
        lim = _num(right.get("value"))
        if lim is None:
            return None
        held = {">": ch > lim, ">=": ch >= lim, "<": ch < lim, "<=": ch <= lim, "!=": ch != lim}[op]
        if not held:
            return None
        way = "above" if ch > 0 else "below" if ch < 0 else "level with"
        return (f"At {at} {sym} was at {price:,.2f}, {abs(ch):.2f}% {way} the session's open of {opened:,.2f}, so the plan's condition for this "
                f"position ({text}) held.")
    return None


def _clock(ts) -> str:
    d = datetime.fromtimestamp(int(ts), NY)
    return f"{d.hour:02d}:{d.minute:02d}"


def _sentence(text: str) -> str:
    s = str(text).strip()
    if not s:
        return s
    s = s[0].upper() + s[1:]
    return s if s.endswith((".", "!", "?")) else s + "."


def _without_label(text: str) -> str:
    return re.sub(r"^\[[^\]]*\]\s*", "", text)


def _why_entered(rec: dict, t: dict) -> list[str]:
    parts = _parts(rec)
    plan = rec.get("plan") or {}
    sym = str(t.get("symbol") or rec.get("symbol") or "the underlying")
    on = I.day_words(t.get("entry_date"))
    out: list[str] = []
    entry_at = [v for k, v in parts.items() if k.startswith("entry.at")]
    sig, filled = _num(t.get("signal_ts")), _num(t.get("entry_ts"))
    if filled is not None:
        s = f"It was opened on {on} at {_clock(filled)} New York time"
        s += f"; the plan enters {entry_at[0]}." if entry_at else "."
        if sig is not None and filled is not None and filled > sig:
            s += f" The plan's moment was {_clock(sig)}; it was filled {int(filled - sig):,} seconds later."
        out.append(s)
    i = _position_index(rec, t)
    conds = []
    if i is not None:
        whens = ((plan.get("positions") or [])[i] or {}).get("when") or []
        for j, c in enumerate(whens if isinstance(whens, list) else []):
            text = parts.get(f"positions[{i}].when[{j}]") or ""
            said = _condition_sentence(c, text, t, sym)
            if said:
                out.append(said)
            elif text:
                conds.append(text)
    where = [v for k, v in parts.items() if k.startswith("entry.where") or k.startswith("where")]
    if conds:
        out.append(f"The plan's condition for this position held on this session: {'; '.join(conds)}.")
    if where:
        out.append(f"The session met the plan's condition{'s' if len(where) > 1 else ''} for every entry: {'; '.join(where)}.")
    choice = parts.get(f"positions[{i}]") if i is not None else parts.get("legs[0]")
    if choice:
        out.append(f"The plan's choice of contract: {_without_label(choice)}.")
    meta = t.get("meta") or {}
    legs = [l for l in t.get("legs") or [] if isinstance(l, dict)]
    for l in legs:
        if _leg_name(l) == "shares":
            continue
        q = int(abs(_num(l.get("contracts")) or 1))
        verb = "bought" if l.get("side") == "buy" else "sold"
        exp = l.get("expiration")
        same = " (the same day)" if exp and str(exp) == str(t.get("entry_date")) else ""
        s = f"It {verb} {q} {sym} {_leg_name(l)} expiring {I.day_words(exp)}{same}"
        p, f = _num(l.get("entry_print")), _num(l.get("entry_price"))
        src = l.get("price_source")
        if p is not None and src == "trade_print":
            age = _num(meta.get("entry_print_age_seconds")) if len(legs) == 1 else None
            when = None if age is None else ("in the minute of the entry" if age == 0 else f"{int(age):,} seconds before the entry")
            s += f", at the recorded trade price of ${p:,.2f}" + (f" (a trade recorded {when})" if when else "")
        elif p is not None:
            s += f", at a {'quoted' if src == 'quote' else 'theoretical' if src == 'model' else 'stored'} price of ${p:,.2f}"
        if f is not None and p is not None and round(f, 4) != round(p, 4):
            s += f"; with slippage the fill was ${f:,.4f} a share"
        s += "."
        d = _num(l.get("entry_delta"))
        if d is not None:
            s += f" Its delta at entry was {d:+.2f}."
        out.append(s)
    known = ("plan_moments",)
    for e in t.get("entry_explain") or []:
        if not isinstance(e, dict) or not e.get("text") or e.get("type") in known or e.get("selection"):
            continue
        out.append(_sentence(f"The engine also recorded: {e['text']}"))
    return out


def _exit_rule(rec: dict, t: dict) -> str:
    """Which rule of the plan closed the trade, as one sentence."""
    reason = I.exit_rule(t)
    rule, path = EXIT_RULES.get(reason, (reason.replace("_", " ") or "a rule of the plan", None))
    text = _parts(rec).get(path) if path else None
    return f"It was closed by {rule}" + (f" ({text})" if text else "") + "."


def _why_exited(rec: dict, t: dict) -> list[str]:
    sym = str(t.get("symbol") or rec.get("symbol") or "the underlying")
    detail = I.exit_detail(t)
    out: list[str] = []
    out.append(_exit_rule(rec, t))
    for l in t.get("legs") or []:
        if not isinstance(l, dict) or _leg_name(l) == "shares":
            continue
        name = f"{sym} {_leg_name(l)}"
        verb = "sold" if l.get("side") == "buy" else "bought back"
        p, f = _num(l.get("exit_print")), _num(l.get("exit_price"))
        if l.get("exit_basis") or (l.get("exit_reason") or "") in I.SETTLED:
            if f is not None:
                out.append(f"The {name} was settled at expiration at ${f:,.2f} a share, its value against the official close.")
            continue
        if p is not None:
            s = f"The {name} was {verb} at the recorded trade price of ${p:,.2f}"
            if f is not None and round(f, 4) != round(p, 4):
                s += f"; with slippage the fill was ${f:,.4f} a share"
            out.append(s + ".")
        elif f is not None:
            out.append(f"The {name} was {verb} at ${f:,.4f} a share.")
    if _num(t.get("exit_spot")) is not None:
        out.append(f"{sym} was at {float(t['exit_spot']):,.2f} at the exit.")
    out.append(detail.get("note") or f"This exit was {detail['label']}.")   # when it was asked for, when it was filled, at what kind of price
    return out


def _sessions_of(t: dict) -> list[date]:
    """The sessions from the entry to the exit (at most MAX_SESSIONS_SHOWN)."""
    from strata.core import calendar as cal
    try:
        d0 = date.fromisoformat(str(t.get("entry_date"))[:10])
    except ValueError:
        return []
    ex = _num(t.get("exit_ts"))
    d1 = datetime.fromtimestamp(int(ex), NY).date() if ex is not None else d0
    days = cal.trading_days(d0, max(d0, d1)) or [d0]
    return days[:MAX_SESSIONS_SHOWN]


def _bars_list(df, days: list[date]) -> list[list]:
    """[[unix seconds, o, h, l, c, volume]] of a frame of bars (ts = bar start, UTC), kept to the regular sessions of `days`."""
    if df is None or df.is_empty():
        return []
    import polars as pl
    from strata.core import calendar as cal
    bounds = [(int(a.timestamp()), int(b.timestamp())) for a, b in (cal.session_bounds(d) for d in days)]
    df = df.with_columns(pl.col("ts").dt.epoch("s").alias("_t")).sort("_t")
    out = []
    for r in df.select("_t", "open", "high", "low", "close", "volume").iter_rows():
        t = int(r[0])
        if any(a <= t < b for a, b in bounds):
            out.append([t, *(round(float(x), 4) if x is not None else None for x in r[1:5]), float(r[5] or 0)])
    return out


def _underlying(t: dict, sym: str, days: list[date], store) -> list[list]:
    if not days:
        return []
    try:
        df = store.read_minutes(sym, days[0], days[-1])
    except Exception:  # noqa: BLE001  (a store without this instrument: no bars to show)
        return []
    return _bars_list(df, days)


def _contract(l: dict, t: dict, sym: str, days: list[date], store) -> dict:
    import polars as pl
    label = _leg_name(l, with_exp=True)
    try:
        exp = date.fromisoformat(str(l.get("expiration"))[:10])
    except ValueError:
        exp = None
    on = [d for d in days if exp is None or d <= exp]
    frames, note, got = [], "", []
    if exp is None:
        note = "The contract's expiration is not recorded, so its trades cannot be looked up."
    else:
        where = (pl.col("strike") == float(l.get("strike") or 0)) & (pl.col("right") == str(l.get("right"))) & (pl.col("expiration") == exp)
        missing = False
        for d in on:
            try:
                df = store.read_option_bars(sym, d, where=where, columns=["ts", "open", "high", "low", "close", "volume"])
            except Exception:  # noqa: BLE001
                df = None
            if df is None:
                missing = True
                continue
            frames.append(df)
        got = _bars_list(pl.concat(frames) if frames else None, on)
        if not got:
            note = ("No recorded option trades are stored for this session." if missing and not frames else
                    "No recorded trades for this contract on this session." if len(on) <= 1 else "No recorded trades for this contract on these sessions.")
    entry = {"t": _num(t.get("entry_ts")), "recorded": _num(l.get("entry_print")), "filled": _num(l.get("entry_price"))}
    ex_t = _num(l.get("exit_ts")) or _num(t.get("exit_ts"))
    settled = bool(l.get("exit_basis")) or (l.get("exit_reason") or "") in I.SETTLED
    ex = None
    if ex_t is not None and (_num(l.get("exit_price")) is not None):
        ex = {"t": ex_t, "recorded": _num(l.get("exit_price")) if settled else _num(l.get("exit_print")), "filled": _num(l.get("exit_price"))}
    if settled and not note:
        note = "Settled at expiration at its value against the official close, not at a recorded trade."
    return {"label": label, "bars": got, "entry": entry, "exit": ex, "note": note}


def _marks(rec: dict, t: dict) -> list[dict]:
    marks = []
    if _num(t.get("entry_ts")) is not None:
        marks.append({"t": _num(t["entry_ts"]), "label": "entry", "price": _num(t.get("entry_spot"))})
    i = _position_index(rec, t)
    meta = t.get("meta") or {}
    sig, price = _num(meta.get("signal_ts") or t.get("signal_ts")), _num(meta.get("signal_price"))
    if i is not None and sig is not None and price is not None:
        whens = (((rec.get("plan") or {}).get("positions") or [])[i] or {}).get("when") or []
        for c in whens if isinstance(whens, list) else []:
            if not isinstance(c, dict) or c.get("type") != "compare":
                continue
            left, right = c.get("left") or {}, c.get("right") or {}
            at = (left.get("at") if left.get("type") == "price" and right.get("type") == "open" else
                  (left.get("to") or {}).get("at") if left.get("type") == "change" and (left.get("from") or {}).get("type") == "open" else None)
            if at is not None and _moment_matches(at, sig):
                marks.append({"t": sig, "label": "first candle ends", "price": price})
                break
    if _num(t.get("exit_ts")) is not None:
        marks.append({"t": _num(t["exit_ts"]), "label": "exit", "price": _num(t.get("exit_spot"))})
    return marks


def trade_view(rid: str, n: Any, store=None) -> dict:
    """GET /api/lib/results/{id}/trades/{n}: TradeView (CONTRACT C), with the stored one-minute bars of the underlying and of
    each contract on the sessions the trade was open (at most ten)."""
    rec, _ = _backtest_record(rid)
    try:
        k = int(n)
    except (TypeError, ValueError):
        raise LibraryError("invalid", f"A trade is named by its number, not {str(n)[:20]!r}.") from None
    trades = I._trades(rec)
    t = next((x for x in trades if x.get("id") == k), None)
    if t is None:
        raise LibraryError("not_found", f"This backtest has no trade number {k}; " + (f"its trades are numbered 1 to {len(trades)}." if trades else "it has no trades."))
    store = store or _store()
    sym = str(t.get("symbol") or rec.get("symbol") or "")
    days = _sessions_of(t)
    legs = [{**l, "label": ("bought " if l.get("side") == "buy" else "sold ") + f"{int(abs(_num(l.get('contracts')) or 1))} {sym} {_leg_name(l, with_exp=True)}"}
            for l in t.get("legs") or [] if isinstance(l, dict)]
    c = I.costs([t])
    return {"row": trade_row(t), "legs": legs, "why": {"entered": _why_entered(rec, t), "exited": _why_exited(rec, t)},
            "exit": {**I.exit_detail(t), "rule": _exit_rule(rec, t)},
            "costs": {k2: c[k2] for k2 in ("before_costs", "slippage", "commissions", "net")},
            "underlying": {"symbol": sym, "date": t.get("entry_date"), "bars": _underlying(t, sym, days, store) if SYMBOL.match(sym) else [],
                           "marks": _marks(rec, t)},
            "contracts": [_contract(l, t, sym, days, store) for l in t.get("legs") or [] if isinstance(l, dict) and _leg_name(l) != "shares"]}


# ----------------------------------------------------------------------------- the sessions of a study
def session_rows(rid: str, measure: int = 0, outcome: str = "all", offset: int = 0, limit: int = 500) -> dict:
    """GET /api/lib/results/{id}/sessions: the sessions behind one measure, from the record's stored lists (no calculation).
    A frequency measure: each session with its outcome (hit, miss, unknown). A statistics measure: each session's value
    (its outcome is null)."""
    if not 0 <= int(offset) or not 1 <= int(limit) <= 20000:
        raise LibraryError("invalid", "`offset` is 0 or more and `limit` is 1 to 20,000.")
    rows, _ = _sessions(rid, measure, outcome)
    return {"rows": rows[int(offset):int(offset) + int(limit)], "total": len(rows)}


def sessions_behind(rid: str, measure: int = 0, outcome: str = "all") -> tuple[list[dict], list[str], str, str | None, str | None]:
    """For a table of them (api/csvout.py): the sessions behind one measure, the labels of the study's groups, what stands in
    their column in words (the condition that held or not, or the value), and the value's kind and unit."""
    rows, labels = _sessions(rid, measure, outcome)
    rec, i = _cached(rid)[0], int(measure)
    parts, plan = I._measure_words(rec), I._plan(rec)
    if not rows and not any(k in (I._measure_parts(rec)[i]["raw"] or {}) for k in ("hits", "misses", "values")):
        raise LibraryError("invalid", "This measure is a count or a course over the day: it has no list of sessions.")
    if parts[i]["outcome"]:
        return rows, labels, parts[i]["outcome"], None, None
    from strata.plan import render
    words = render.value(plan.measures()[i].value) if plan is not None else "value"
    return rows, labels, words, *(I._value_kind(rec, i)[k] for k in ("value_kind", "unit_label"))


def _sessions(rid: str, measure: int, outcome: str) -> tuple[list[dict], list[str]]:
    """(every session behind one measure, the labels of the study's groups)."""
    rec, _ = _cached(rid)
    if not I.confirmed(rec) and not I.no_result(rec):
        raise LibraryError("withheld", "This result is withheld as unconfirmed: a check of it failed, so its sessions are not shown as results.")
    if rec.get("kind") != "study":
        raise LibraryError("invalid", "This is a backtest: it has trades, not sessions.")
    outcome = (outcome or "all").strip().lower()
    if outcome not in ("all", "hit", "miss", "unknown"):
        raise LibraryError("invalid", f"`outcome` is all, hit, miss or unknown; {outcome[:20]!r} was given.")
    parts = I._measure_parts(rec)
    if not 0 <= int(measure) < len(parts):
        raise LibraryError("invalid", f"This study has {len(parts)} measure{'s' if len(parts) != 1 else ''}: `measure` is 0 to {len(parts) - 1}.")
    raw = parts[int(measure)]["raw"] or {}
    rows: list[dict] = []
    if "hits" in raw or "misses" in raw:
        for key, word in (("hits", "hit"), ("misses", "miss"), ("unknown", "unknown")):
            if outcome in ("all", word):
                rows += [{"date": str(d), "outcome": word, "value": None} for d in raw.get(key) or []]
    elif isinstance(raw.get("values"), list):
        if outcome not in ("all",):
            raise LibraryError("invalid", "This measure is a value on each session, not an outcome: ask for outcome=all.")
        rows = [{"date": str(x[0]), "outcome": None, "value": _num(x[1])} for x in raw["values"] if isinstance(x, (list, tuple)) and len(x) >= 2]
    # the group(s) each session is in, from each group's own stored lists of this measure (users r1 #275, #299); a session in no
    # group gets an empty list, a study without groups no field
    more = [m for m in rec.get("more") or [] if isinstance(m, dict)]
    src = rec if int(measure) == 0 else (more[int(measure) - 1] if int(measure) - 1 < len(more) else {})
    member: dict[str, list[str]] = {}
    groups = [g for g in ((src.get("_raw") or {}).get("first") or {}).get("groups") or [] if isinstance(g, dict)]
    for g in groups:
        gm = g.get("measure") or {}
        ds = [*(gm.get("hits") or []), *(gm.get("misses") or []), *(gm.get("unknown") or []),
              *(x[0] for x in gm.get("values") or [] if isinstance(x, (list, tuple)) and x)]
        for d in ds:
            member.setdefault(str(d), []).append(str(g.get("label")))
    if member:
        for r in rows:
            r["groups"] = member.get(r["date"], [])
    rows.sort(key=lambda r: r["date"])
    return rows, [str(g.get("label")) for g in groups]


# ----------------------------------------------------------------------------- one session's bars
def bars(symbol: Any, day: Any, store=None) -> dict:
    """GET /api/lib/bars: the stored one-minute bars of one regular session, and the previous session's close."""
    sym = str(symbol or "").strip().upper()
    if not SYMBOL.match(sym):
        raise LibraryError("invalid", "`symbol` is a ticker such as SPY.")
    try:
        d = date.fromisoformat(str(day or "").strip()[:10])
    except ValueError:
        raise LibraryError("invalid", "`date` is written YYYY-MM-DD.") from None
    store = store or _store()
    if sym not in store.stored_symbols():
        raise LibraryError("not_found", f"{sym} is not stored.")
    from strata.core import calendar as cal
    if not cal.is_trading_day(d):
        raise LibraryError("not_found", f"{d} is not a trading session.")
    out = _bars_list(store.read_minutes(sym, d, d), [d])
    prev = day = None
    try:
        import polars as pl
        daily = store.read_daily(sym)
        if not daily.is_empty():
            before = daily.filter(pl.col("date") < d).drop_nulls(["close"]).sort("date")
            prev = round(float(before["close"][-1]), 4) if before.height else None
            # the session's own daily record: a session before the one-minute history still shows its open, high, low and close (#259)
            own = daily.filter(pl.col("date") == d)
            if own.height and all(own[c][0] is not None for c in ("open", "high", "low", "close")):
                day = {c: round(float(own[c][0]), 4) for c in ("open", "high", "low", "close")}
    except Exception:  # noqa: BLE001  (no daily record: no previous close)
        prev = day = None
    if not out and prev is None and day is None:
        raise LibraryError("not_found", f"No one-minute bars of {sym} are stored for {d}.")
    return {"symbol": sym, "date": d.isoformat(), "bars": out, "previous_close": prev, "day": day}


# ----------------------------------------------------------------------------- several backtests
def _studies_view(recs: list[dict], mixed: bool) -> dict:
    """Studies that count how often, on the days all of them counted (strata.plan.together)."""
    from strata.plan import together
    if mixed:
        raise LibraryError("invalid", "A backtest and a study cannot be held against each other: one counts dollars, the other days.")
    if any(r.get("asset_class") == "future" for r in recs):
        raise LibraryError("invalid", "Studies of futures are not held against each other here: open each one by itself.")
    try:
        out = together.view(recs)
    except ValueError as e:
        raise LibraryError("invalid", str(e)) from None
    for it, r in zip(out["items"], recs):
        it["plan"] = r.get("plan") or {}
        it["question"], it["stale"] = asked_and_changed(r.get("question"), r.get("origin") if isinstance(r.get("origin"), dict) else None)[0], stale_of(str(it["id"]), r)
    return out


def compare_view(ids: list[str], costs: dict | None = None, without: list[str] | None = None, calendar: Callable[[str], list[str]] | None = None, off: list[str] | None = None) -> dict:
    """GET /api/lib/compare: 2 to 12 confirmed backtests side by side (strata.plan.sidebyside.page, on compare.view)."""
    from strata.plan import sidebyside
    ids = [str(i).strip() for i in ids if str(i).strip()]
    if not 2 <= len(ids) <= 12:
        raise LibraryError("invalid", "A comparison takes 2 to 12 backtests.")
    if len(set(ids)) != len(ids):
        raise LibraryError("invalid", "A result is named twice.")
    recs = [CP.as_compared(record(check_id(i))) for i in ids]
    if any(not (I.confirmed(r) or I.no_result(r)) for r in recs):  # a run in which nothing qualified was checked too: it is one of them, without a trade
        raise LibraryError("withheld", "One of these results is withheld as unconfirmed: a check of it failed, so it is not compared.")
    studies = [r for r in recs if r.get("kind") != "backtest"]
    if studies:
        return _studies_view(recs, len(studies) < len(recs))
    try:
        out = sidebyside.finite(sidebyside.page(recs, costs, without, calendar, off))
    except ValueError as e:
        raise LibraryError("invalid", str(e)) from None
    subs = subtitles()  # each item's subtitle, so a legend tells two near-identical strategies apart (w5-shell PATCH 3)
    by = {r.get("result_id"): r for r in recs}
    for it in out.get("items") or [] if isinstance(out, dict) else []:
        if isinstance(it, dict) and it.get("id"):
            it["subtitle"] = subs.get(str(it["id"]), "")
            # where it comes from (users r2 A5): the page says "original" / "run again of X", the engine and the day from these, as
            # stored (None when the record predates the field: the page then leaves it out)
            r = by.get(it["id"]) or {}
            it["created"], it["engine_version"] = r.get("created"), r.get("engine_version")
            it["run_again_from"] = (r.get("origin") or {}).get("run_again_from") if isinstance(r.get("origin"), dict) else None
            it["title"], it["stale"] = W.title(r.get("plan")), stale_of(str(it["id"]), r)
    return out


# ----------------------------------------------------------------------------- the live feed
def snapshot(root: Path) -> dict[str, tuple[int, int]]:
    """{head file name: (size, modification time)} of the folder of results (empty when it does not exist)."""
    out = {}
    try:
        with os.scandir(root) as it:
            for e in it:
                if e.name.endswith(".head.json") and RESULT_ID.match(e.name[:-len(".head.json")]):
                    try:
                        s = e.stat()
                    except OSError:
                        continue
                    out[e.name] = (s.st_size, s.st_mtime_ns)
    except OSError:
        return {}
    return out


def _event(obj: dict) -> str:
    return f"data: {json.dumps(obj, default=str)}\n\n"


async def stream_events(disconnected: Callable[[], Awaitable[bool]], root: Path | None = None, every: float = 1.0,
                        keep_alive: float = 15.0, stopping: Callable[[], bool] | None = None,
                        max_seconds: float | None = 45.0) -> AsyncIterator[str]:
    """Server-sent events of the library: {"type":"hello","count":n} first, then {"type":"result","head":{...}} each time a
    head file appears or changes (the folder is looked at every `every` seconds), and a comment line every `keep_alive`
    seconds. Ends as soon as `disconnected()` says the client has gone, as soon as `stopping()` says the server is being
    stopped (an open stream must never keep the server from stopping or reloading), and in any case after `max_seconds`:
    the page's EventSource connects again by itself (the first line tells it to wait one second), and it reads the list
    afresh when it does, so nothing is missed. Holds no worker and no database."""
    root = Path(root) if root is not None else results_dir()
    seen = snapshot(root)
    yield "retry: 1000\n\n"
    yield _event({"type": "hello", "count": len(seen)})
    started = quiet = time.monotonic()
    while True:
        if (stopping is not None and stopping()) or await disconnected():
            return
        if max_seconds is not None and time.monotonic() - started >= max_seconds:
            return
        await asyncio.sleep(every)
        if (stopping is not None and stopping()) or await disconnected():
            return
        now = snapshot(root)
        for name in sorted(now):
            if seen.get(name) == now[name]:
                continue
            try:
                h = json.loads((root / name).read_text())
            except (OSError, ValueError):
                now.pop(name, None)  # written as we looked: try again next time
                continue
            if isinstance(h, dict):
                rid = str(h.get("result_id") or "")
                yield _event({"type": "result", "head": {**public_head(h), "title": _title_of(rid, h) if RESULT_ID.match(rid) else ""}})
                quiet = time.monotonic()
        seen = {**{k: v for k, v in seen.items() if k in now}, **now}
        if time.monotonic() - quiet >= keep_alive:
            yield ": keep-alive\n\n"
            quiet = time.monotonic()
