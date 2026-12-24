"""The research agent inside the application (V11).

A language model is given the research tools of `strata.plan.toolkit` and five tools of the application's own (ask_user,
propose_plan, run_waiting_plan, decline, finish), reads the user's message, writes a typed plan and runs it through the tools.
The model decides what the user meant; this code decides nothing about the user's words. What code enforces here:

  confirmation  while a plan waits for the user, a run asked for by the model does not run: it becomes the new waiting plan,
                shown again in full with the parts that changed marked. Only run_waiting_plan (no arguments) or the confirm
                route runs the waiting plan, exactly as stored. In review mode, and after the user rewrote a part, every
                plan waits first.
  numbers       the headline, the supporting sentences, the figures and the limits of an answer are written here from the
                stored result records. The model's own explanation is kept only if every number in it was returned by a
                tool in this turn or written by the user; a plain reply that states another number becomes an error.
  limits        model calls, tool calls and seconds per turn; three unusable tool calls in a row end the turn. When a limit is
                reached the turn ends with a message that says so, never with a guess.

Messages stored, and the routes, are described in the contract with the notebook (`engine: "tools"` on every assistant message).
"""
from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime, timezone
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal, InvalidOperation

from strata.ai import llm as L
from strata.ai import toolchat as TC
from strata.api import db
from strata.api import settings as S
from strata.api.settings import get_setting
from strata.core import offline

ENGINE = "tools"
# the tools that calculate and store a result (V12: and the batch tool, so that it is never run past the confirmation rule
# as if it only read stored results)
RUNS = ("run_study", "run_backtest", "run_backtests")
RESULT_CHARS = 12_000  # a tool result is cut to this before it goes to the model; the stored result stays complete
GUIDE_CHARS = 60_000   # the plan guide is never cut short: a model that reads two thirds of it writes plans from the wrong third
AGENT_CONTEXT_TOKENS = 20_480  # asked of a local model for the agent: the tools, one guide and a few plans do not fit in 12,288
MEMORY_TURNS = 8
MAX_NUMBERS = 6
MAX_INVALID_PLANS = 4  # plans in one turn that could not be used as written; after that the turn stops with an error, not a guess
# said once to a model whose reply held nothing at all (no words, no tool call), before the turn is given up
EMPTY_REPLY = ("Your last reply was empty. Reply by calling a tool: run_study or run_backtest with a plan to calculate what was asked, ask_user to ask one "
               "question, or decline if it cannot be calculated here.")
WAITING_TEXT = "Here is how I read that. Run it?"


# ----------------------------------------------------------------------------- the one toolkit of the process
_KIT: dict = {"key": None, "kit": None}
_KIT_LOCK = threading.Lock()


def make_runner(root):
    """Where the toolkit's calculations run: worker processes with the limits of `strata.plan.worker`. Tests replace this."""
    from strata.core.machine import default_workers
    from strata.plan.worker import Pool
    return Pool(root, workers=default_workers())


def toolkit(store=None):
    """The toolkit of this process, built when first needed. A different market store or data folder (tests) builds a new one."""
    from strata.config import get_settings
    from strata.data.store import MarketStore
    from strata.plan.toolkit import Toolkit
    st = store if store is not None else MarketStore()
    key = (str(st.root), str(get_settings().data_dir))
    with _KIT_LOCK:
        if _KIT["key"] != key or _KIT["kit"] is None:
            _close_locked()
            # V12: every result this toolkit stores says it was made by the website's own assistant (CONTRACT B)
            _KIT["kit"], _KIT["key"] = Toolkit(store=st, runner=make_runner(st.root), origin={"via": "website", "conversation": None}), key
        return _KIT["kit"]


def close_toolkit() -> None:
    """Stop the toolkit's worker processes (on shutdown)."""
    with _KIT_LOCK:
        _close_locked()


def _close_locked() -> None:
    kit = _KIT.get("kit")
    if kit is not None:
        try:
            kit.runner.close()
        except Exception:  # noqa: BLE001
            pass
    _KIT.update(key=None, kit=None)


# This agent keeps a plan waiting for the owner's go-ahead, one plan at a time. A batch of plans has no such step here, so
# the batch tool is not offered to it (Claude Code, which asks through the tool server, uses it). The lab runs its calculations
# in the calling process, here the server's, with none of a worker's time or memory limits (w2-INT-tools F), so it is not offered
# either. A model that names a tool it was not offered is refused at dispatch, in words, and nothing runs (_bad_call).
NOT_OFFERED = ("run_backtests", "lab")
WHY_NOT_OFFERED = {
    "run_backtests": "this assistant runs one plan at a time, after the owner's go-ahead; write each plan and run it with run_backtest",
    "lab": "the research lab is not run from this assistant (its calculations would run inside the server, with no worker's time or "
           "memory limit)",
}
_POINT = re.compile(r"(?m)^(\d+)\. ")


def _without_points_about(text: str, names: tuple[str, ...]) -> str:
    """The instructions without the numbered points that tell the model to use a tool it is not offered; the points after
    them are numbered again."""
    marks = list(_POINT.finditer(text))
    if not marks:
        return text
    head, out, n = text[:marks[0].start()], [], int(marks[0].group(1))
    for i, m in enumerate(marks):
        body = text[m.end():marks[i + 1].start() if i + 1 < len(marks) else len(text)]
        if any(f"`{name}`" in body for name in names):
            continue
        out.append(f"{n}. {body}")
        n += 1
    return head + "".join(out)


def _tools_of(kit) -> tuple[list[dict], str]:
    from strata.plan import toolkit as TK
    tools = [t for t in list(getattr(kit, "TOOLS", None) or TK.TOOLS) if t.get("name") not in NOT_OFFERED]
    return tools, _without_points_about(str(getattr(kit, "INSTRUCTIONS", None) or TK.INSTRUCTIONS), NOT_OFFERED)


# ----------------------------------------------------------------------------- who reads a typed question
class SettingsUnread(ValueError):
    """Strata's settings could not be read, so it is not known who answers. Never taken for "nobody was chosen". The text is for the page."""


def chosen() -> str:
    """The setting ai.engine as it is stored: auto | tools | rules | claude_code. Unlike `get_setting` it does not fall back to
    "auto" when the database cannot be read: the owner's question would then go to somebody the owner did not choose."""
    try:
        r = S._row("ai.engine")
    except Exception as e:  # noqa: BLE001
        if "no such table" not in str(e):
            raise SettingsUnread("Strata could not read its own settings just now, so it is not known who answers questions.") from None
        r = None  # no database yet: nothing was chosen
    try:
        v = json.loads(r["value"]) if r is not None else None
    except (TypeError, ValueError):
        v = r["value"]
    return str(v or S.DEFAULTS["ai.engine"]).strip().lower()


def asked_of(factory):
    """(model or None, why there is none): what a model factory gives, its error in words."""
    try:
        return factory(), None
    except L.LLMError as e:
        return None, str(e)


def who_reads(llm_getter) -> tuple[str, object, str | None]:
    """Who reads a question typed anywhere but in a conversation with Claude Code: ("tools" or "rules", the model that may be
    asked or None, why none). The one place that decides it. The line under the question box (claude_code.otherwise), the older
    notebook and every model it asks, and the tool agent all come here, so that the answerer named is the one that is asked.

    With Claude Code chosen, Strata's own reader and never another model: the owner chose who may be asked. With the built-in
    readers chosen the same, unless Settings name a part for a model too (llm.mode, llm.proposer). Offline, no model on another
    computer. `llm_getter()` returns (model or None, error or None)."""
    choice, mode = chosen(), str(get_setting("llm.mode") or "auto")
    if choice == "claude_code":
        return "rules", None, None
    helps = mode in ("model_first", "rules_first") or str(get_setting("llm.proposer") or "off") != "off"
    if choice == "rules" and not helps:
        return "rules", None, None
    m, why = llm_getter()
    if m is not None and getattr(m, "provider", "") in L.HOSTED and offline.refused():
        m, why = None, offline.sentence(L.PROVIDERS[m.provider]["label"], "was not asked").rstrip(".")
    tools = choice == "tools" or (choice != "rules" and m is not None and TC.supports_tools(m))
    if not tools and mode == "rules" and not helps:
        m = why = None  # the built-in readers alone
    return ("tools" if tools else "rules"), m, why


def engine(llm_getter) -> str:
    """"tools" or "rules": which of the two reads a message of the older notebook."""
    return who_reads(llm_getter)[0]


def _limit(key: str, default: int) -> int:
    try:
        v = int(float(get_setting(key) or 0))
    except (TypeError, ValueError):
        v = 0
    return v if v > 0 else default


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


# ----------------------------------------------------------------------------- the tools the application handles itself
_PLAN = {"type": "object", "description": "A research plan: one JSON object, written as `plan_guide` describes."}
APP_TOOLS: list[dict] = [
    {"name": "ask_user",
     "description": "Ask the user ONE short question when the request can mean materially different calculations or lacks a number it needs, then stop. "
                    "`options`: two to four short answers the user can click.",
     "parameters": {"type": "object", "properties": {"question": {"type": "string"}, "options": {"type": "array", "items": {"type": "string"}}}, "required": ["question"]}},
    {"name": "propose_plan",
     "description": "Show the user how the request was read (the plan in plain English) and wait for their go-ahead instead of running it. Use it when you are not sure "
                    "the plan says what they meant; `uncertain` lists why, in plain words. An invalid plan comes back with its problems.",
     "parameters": {"type": "object", "properties": {"plan": _PLAN, "uncertain": {"type": "array", "items": {"type": "string"}}}, "required": ["plan"]}},
    {"name": "run_waiting_plan",
     "description": "The user agreed to the plan that is waiting, as it was shown: run exactly that plan. Takes no arguments. If the user changed anything, write the "
                    "changed plan and call propose_plan instead.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "decline",
     "description": "The request cannot be calculated with these tools and data. `reason`: what cannot be done and why. `possible`: what could be calculated instead.",
     "parameters": {"type": "object", "properties": {"reason": {"type": "string"}, "possible": {"type": "string"}}, "required": ["reason"]}},
    {"name": "finish",
     "description": "The answer is ready. `result_ids`: the results it rests on. `explanation`: one to three sentences that answer the request with figures the tools "
                    "returned and no others (the application shows the figures themselves). `followups`: up to three next questions, each {text, why}.",
     "parameters": {"type": "object", "properties": {"result_ids": {"type": "array", "items": {"type": "string"}}, "explanation": {"type": "string"},
                                                     "followups": {"type": "array", "items": {"type": "object", "properties": {"text": {"type": "string"}, "why": {"type": "string"}}}}},
                    "required": ["result_ids"]}},
]
APP_NAMES = {t["name"] for t in APP_TOOLS}

IN_APP = """\
You work inside the Strata notebook. Besides the research tools you have five of the notebook's own:
ask_user (one question, then stop), propose_plan (show the plan and wait for the user's go-ahead), run_waiting_plan (the user
agreed to the waiting plan as shown), decline (it cannot be done here), finish (the answer is ready).
End every request with exactly one of ask_user, propose_plan, decline or finish. The notebook writes the answer's headline and
figures from the results itself; your explanation must not state a number that a tool did not return.
"""


def system_prompt(instructions: str, memory: list[dict], pending: dict | None, review: bool) -> str:
    """The toolkit's instructions, the notebook's part, and what happened earlier in this notebook. Kept short: small local
    models read every word of it on every request."""
    out = [instructions.rstrip(), "", IN_APP.rstrip()]
    if memory:
        out += ["", "Earlier in this notebook (oldest first):"]
        for i, m in enumerate(memory[-MEMORY_TURNS:], 1):
            line = f"{i}. The user wrote: {json.dumps(m.get('user') or '')[:400]}"
            for p in m.get("plans") or []:
                line += f"\n   Plan run (result_id {p.get('result_id')}): {json.dumps(p.get('json'), separators=(',', ':'))[:1500]}\n   Headline: {str(p.get('headline') or '')[:300]}"
            for q in m.get("asked") or []:
                line += f"\n   You asked: {q[:300]}"
            if m.get("waiting"):
                line += f"\n   You showed a plan for the user's go-ahead: {m['waiting'][:300]}"
            if m.get("declined"):
                line += f"\n   You declined: {m['declined'][:300]}"
            if m.get("reply"):
                line += f"\n   You replied: {m['reply'][:300]}"
            out.append(line)
        out.append("When the user changes one part of an earlier plan, write that plan again with only that part changed.")
    if pending:
        out += ["", "A plan is waiting for the user's go-ahead; they have seen its reading: " + json.dumps(pending.get("reading") or "")[:600],
                "Its JSON: " + json.dumps(pending.get("plan"), separators=(",", ":"))[:3000],
                "If the user agrees to it as it is, call run_waiting_plan. If they change anything, write the whole plan again with the change and call propose_plan."]
    if review:
        out += ["", "Review mode is on: every plan is shown to the user before it runs, so use propose_plan."]
    return "\n".join(out)


# ----------------------------------------------------------------------------- the number check
WORD_NUMBERS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}
BIG_WORDS = re.compile(r"\b(thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundreds?|"
                       r"thousands?|millions?|billions?|dozens?)\b", re.I)
MEASURE_WORDS = ("percent", "per cent", "percentage", "points", "point", "pts", "bps", "basis", "dollars", "dollar", "cents", "sessions", "session", "days", "day",
                 "trades", "trade", "winners", "losers", "times", "minutes", "minute", "hours", "hour", "weeks", "week", "months", "month", "years", "year",
                 "contracts", "contract", "shares", "of")
MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
_MON = r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
ISO_DATE = re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)")
MDY_DATE = re.compile(rf"\b{_MON}\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b", re.I)
DMY_DATE = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{_MON},?\s+(\d{{4}})\b", re.I)
SLASH_DATE = re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})/(\d{4})(?![\d/])")
MONTH_YEAR = re.compile(rf"\b{_MON}\s+(\d{{4}})\b", re.I)
CLOCK = re.compile(r"(?<![\d:.])(\d{1,2}):(\d{2})(?::\d{2})?(?:\s?([ap])\.?m\.?)?(?![\d:])", re.I)
HOUR_AMPM = re.compile(r"(?<![\w.:])(\d{1,2})\s?([ap])\.?m\b\.?", re.I)
SUFFIXED = re.compile(r"(?<![\w.])[-+−]?\$?\d+(?:\.\d+)?\s?(?:k|K|M|bn|B)(?![A-Za-z])")
NUMBER = re.compile(r"(?<![\w.,])(?P<sign>[-+−])?(?P<cur>\$)?(?P<sign2>[-−])?(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)"
                    r"(?P<pct>\s?%)?(?P<mult>[x×])?(?![A-Za-z0-9_])")
SMALL_WORD = re.compile(r"\b(" + "|".join(WORD_NUMBERS) + r")\s+(percent|per cent|percentage points|points|dollars|basis points)\b", re.I)


def _dec(s: str) -> Decimal | None:
    try:
        return Decimal(s.replace(",", ""))
    except (InvalidOperation, ValueError):
        return None


def _decimals(d: Decimal) -> int:
    e = d.normalize().as_tuple().exponent
    return -e if isinstance(e, int) and e < 0 else 0


def _minutes(h: str, m: str, ampm: str | None) -> int | None:
    hh, mm = int(h), int(m)
    if ampm:
        if not 1 <= hh <= 12:
            return None
        hh = hh % 12 + (12 if ampm.lower() == "p" else 0)
    return hh * 60 + mm if hh < 24 and mm < 60 else None


def _iso(y: int, mo: int, d: int) -> str | None:
    try:
        return datetime(y, mo, d).strftime("%Y-%m-%d")
    except ValueError:
        return None


def tokens(text: str) -> list[tuple[str, object, str]]:
    """Every number written in a text, as (kind, value, as written). kind: "date" (YYYY-MM-DD), "month" (YYYY-MM), "time" (minute
    of the day), "num" ((sign, magnitude, measured)), or "unverifiable" (a number this check cannot compare: 1.2k, "fifty")."""
    out: list[tuple[str, object, str]] = []
    s = text or ""

    def blank(m: re.Match) -> str:
        return " " * (m.end() - m.start())

    for rx, kind in ((ISO_DATE, "iso"), (MDY_DATE, "mdy"), (DMY_DATE, "dmy"), (SLASH_DATE, "slash")):
        def take(m: re.Match, kind=kind) -> str:
            g = m.groups()
            if kind == "iso":
                d = _iso(int(g[0]), int(g[1]), int(g[2]))
            elif kind == "mdy":
                d = _iso(int(g[2]), MONTHS[g[0][:3].lower()], int(g[1]))
            elif kind == "dmy":
                d = _iso(int(g[2]), MONTHS[g[1][:3].lower()], int(g[0]))
            else:
                d = _iso(int(g[2]), int(g[0]), int(g[1]))
            out.append(("date", d, m.group(0)) if d else ("unverifiable", None, m.group(0)))
            return blank(m)
        s = rx.sub(take, s)

    def month(m: re.Match) -> str:
        out.append(("month", f"{int(m.group(2)):04d}-{MONTHS[m.group(1)[:3].lower()]:02d}", m.group(0)))
        return blank(m)
    s = MONTH_YEAR.sub(month, s)

    def clock(m: re.Match) -> str:
        v = _minutes(m.group(1), m.group(2), m.group(3))
        out.append(("time", v, m.group(0)) if v is not None else ("unverifiable", None, m.group(0)))
        return blank(m)
    s = CLOCK.sub(clock, s)

    def hour(m: re.Match) -> str:
        v = _minutes(m.group(1), "0", m.group(2))
        out.append(("time", v, m.group(0)) if v is not None else ("unverifiable", None, m.group(0)))
        return blank(m)
    s = HOUR_AMPM.sub(hour, s)

    def suffixed(m: re.Match) -> str:
        out.append(("unverifiable", None, m.group(0).strip()))
        return blank(m)
    s = SUFFIXED.sub(suffixed, s)
    for m in BIG_WORDS.finditer(s):
        out.append(("unverifiable", None, m.group(0)))
    for m in SMALL_WORD.finditer(s):
        out.append(("num", (None, Decimal(WORD_NUMBERS[m.group(1).lower()]), True), m.group(0)))
    for m in NUMBER.finditer(s):
        mag = _dec(m.group("num"))
        if mag is None:
            continue
        sign = m.group("sign") or m.group("sign2")
        sign = "-" if sign in ("-", "−") else "+" if sign == "+" else None
        after = s[m.end():m.end() + 24].strip().lower()
        measured = bool(m.group("pct") or m.group("cur") or m.group("mult") or sign or "." in m.group("num")
                        or any(after == w or after.startswith(w + " ") or after.startswith(w + ",") or after.startswith(w + ".") for w in MEASURE_WORDS))
        out.append(("num", (sign, mag, measured), m.group(0).strip()))
    return out


class Allowed:
    """The numbers a model may state: every number in the tool results of the turn and in the user's words."""

    def __init__(self):
        self.nums: set[Decimal] = set()
        self.times: set[int] = set()
        self.dates: set[str] = set()
        self.months: set[str] = set()

    def add_text(self, text: str) -> None:
        for kind, v, _ in tokens(text):
            if kind == "num":
                sign, mag, _m = v
                self.nums.add(-mag if sign == "-" else mag)
            elif kind == "time":
                self.times.add(v)
            elif kind == "date":
                self._date(v)
            elif kind == "month":
                self.months.add(v)

    def _date(self, d: str) -> None:
        self.dates.add(d)
        self.months.add(d[:7])
        self.nums.add(Decimal(int(d[:4])))

    def add(self, obj) -> None:
        if isinstance(obj, bool) or obj is None:
            return
        if isinstance(obj, (int, float)):
            if obj == obj and obj not in (float("inf"), float("-inf")):
                self.nums.add(Decimal(repr(obj)) if isinstance(obj, float) else Decimal(obj))
        elif isinstance(obj, str):
            self.add_text(obj)
        elif isinstance(obj, dict):
            for k, v in obj.items():
                self.add_text(str(k))
                self.add(v)
        elif isinstance(obj, (list, tuple)):
            for v in obj:
                self.add(v)

    def has_number(self, sign: str | None, mag: Decimal) -> bool:
        m = mag.normalize()
        d = _decimals(m)
        q = Decimal(1).scaleb(-d)
        for v in self.nums:
            if (sign == "-" and v >= 0) or (sign == "+" and v <= 0):
                continue
            a = abs(v)
            if a == m:
                return True
            if d < _decimals(a) and (a.quantize(q, ROUND_HALF_UP) == m or a.quantize(q, ROUND_HALF_EVEN) == m):
                return True
        return False


def quotable(r):
    """What of a tool result the model may repeat. The figures of a withheld result are not an answer: two calculations
    disagree on them, so neither set may be stated (the headline and the differences carry them too)."""
    if isinstance(r, dict) and r.get("status") == "withheld":
        # V11, after the evaluation: the toolkit hands every value of a withheld result over under `unconfirmed`
        return {k: v for k, v in r.items() if k not in ("figures", "headline", "check", "_raw", "unconfirmed")}
    return r


WITHHELD_SAYABLE = ("kind", "status", "reading", "assumptions", "warning", "next")

# V11, after the evaluation: what the model inside the application reads in place of the values of a withheld result. It holds
# no digit, so that nothing of it can be taken for a value of the result.
NOT_FOR_THE_MODEL = ("The values of a result that failed its checks are not given to the assistant. This result is withheld: report it as "
                     "withheld, with the checks that failed, and state no figure of it. The application shows the user the checks that "
                     "failed and unconfirmed values of the result under the technical details of the answer; it shows no table of its "
                     "trades or sessions.")


def for_the_model(r):
    """What the model inside the application is given of a tool result or a tool error (V11, after the evaluation): the same,
    except that everything under a key `unconfirmed`, at any depth, is replaced by NOT_FOR_THE_MODEL. Those are the values of a
    result that failed its checks (the toolkit puts every value of a withheld result, and the trades of a withheld backtest,
    there), and a check of the numbers in the model's words cannot catch every way of repeating one (a small count, a number
    written as a word, a claim with no number), so the model is never given them. The answer the application composes reads
    the record through its own call (`_record`) and still shows its failed checks and unconfirmed values (never a table of its
    trades or sessions), said to be unconfirmed, in its technical details."""
    if isinstance(r, dict):
        return {k: (NOT_FOR_THE_MODEL if k == "unconfirmed" else for_the_model(v)) for k, v in r.items()}
    if isinstance(r, list):
        return [for_the_model(v) for v in r]
    return r


def _whole(x) -> int | None:
    return x if isinstance(x, int) and not isinstance(x, bool) else None


def _about_the_check(r: dict) -> list[str]:
    """What the model's own words may say of why a result is withheld (V11, after the evaluation): the name of each failed
    check with how many items failed it (never the share, never the count checked, which is often the record's own count of
    trades), and how many places the two calculations of a study differ in. The check of a backtest's entry moments is named
    with no count: its number failed counts differences between the two calculations, not moments. Nor is a check that every
    item checked failed: the number failed is then the count checked itself (strata.plan.result.every_item_failed)."""
    from strata.plan.result import FIGURES_CHECK, MOMENTS_CHECK, every_item_failed
    c = r.get("check") if isinstance(r.get("check"), dict) else {}
    un = r.get("unconfirmed") if isinstance(r.get("unconfirmed"), dict) else {}
    # how many failed each check, and how many it checked, are with the values (the hand-over names each failed check by its
    # name and its words)
    failed_of = {str(x.get("name")): _whole(x.get("failed")) for x in un.get("checks") or [] if isinstance(x, dict)}
    checked_of = {str(x.get("name")): _whole(x.get("checked")) for x in un.get("checks") or [] if isinstance(x, dict)}
    out = []
    for f in c.get("failed") or []:
        if not isinstance(f, dict) or not f.get("name"):
            continue
        name = str(f["name"])
        n = _whole(f.get("failed"))
        n = failed_of.get(name) if n is None else n
        of = _whole(f.get("checked"))
        of = checked_of.get(name) if of is None else of
        if name == MOMENTS_CHECK or not n or n < 0 or (name != FIGURES_CHECK and every_item_failed(n, of)):
            out.append(name)
        elif name == FIGURES_CHECK:
            out.append(f"{name}: {n} figure{'s differ' if n != 1 else ' differs'}")
        else:
            out.append(f"{name}: {n} failed")
    if r.get("kind") != "backtest":
        n = _whole(c.get("differences_total"))
        n = len(c.get("differences") or []) if n is None else n
        if n:
            out.append(f"{n} place{'s' if n != 1 else ''} differ")
    return out


def sayable(r):
    """What of a tool result the model's own words in an answer may repeat: what quotable() allows, except that of a withheld
    result (and of the trades of a withheld backtest) only what the plan asked and what was said about it is kept. Its counts
    (sessions, selected sessions, each condition's counts, entries, trades) and its notes are values of one side of a check
    that failed, and are not an answer either; of why it is withheld, only what _about_the_check says."""
    if isinstance(r, dict) and r.get("status") == "withheld":
        return {**{k: r[k] for k in WITHHELD_SAYABLE if k in r}, "about_the_check": _about_the_check(r)}
    if isinstance(r, dict) and isinstance(r.get("error"), dict) and r["error"].get("kind") == "unconfirmed":
        return {"error": {k: v for k, v in r["error"].items() if k != "problems"}}  # the problems are the two calculations' differing values
    return quotable(r)


def unsupported(text: str, allowed: Allowed) -> list[str]:
    """The numbers written in `text` that no tool returned and the user did not write, as written. Empty: the text passes."""
    bad = []
    for kind, v, raw in tokens(text):
        if kind == "unverifiable":
            bad.append(raw)
        elif kind == "date" and v not in allowed.dates:
            bad.append(raw)
        elif kind == "month" and v not in allowed.months:
            bad.append(raw)
        elif kind == "time" and v not in allowed.times:
            bad.append(raw)
        elif kind == "num":
            sign, mag, measured = v
            if not measured and sign is None and mag == mag.to_integral_value() and mag <= 12:
                continue  # "two calculations", "3 conditions": a small count that is not a measurement
            if not allowed.has_number(sign, mag):
                bad.append(raw)
    return bad


# ----------------------------------------------------------------------------- formatting figures for a reader
def _n(x) -> str:
    return "n/a" if x is None else f"{int(round(float(x))):,}"


def _pc(x, d: int = 1) -> str:
    return "n/a" if x is None else f"{float(x):.{d}f}%"


def _val(x, unit: str = "", signed: bool = True) -> str:
    if x is None:
        return "n/a"
    x = float(x)
    if unit == "%":
        return f"{x:+.2f}%" if signed else f"{x:.2f}%"
    if unit == "$":
        return f"${x:,.2f}"
    if unit.startswith("$ (points)"):
        return f"{x:+,.2f} points"
    if unit.startswith("time of day"):
        m = int(round(x))
        return f"{m // 60:02d}:{m % 60:02d}"
    return f"{x:,.2f}" + (f" {unit}" if unit and unit not in ("count",) else "")


def _money(x) -> str:
    if x is None:
        return "n/a"
    x = float(x)
    return f"-${abs(x):,.2f}" if x < 0 else f"${x:,.2f}"


def _pv(x) -> str:
    """A p-value as a reader writes it."""
    return "p not available" if x is None else (f"p = {float(x):.3f}" if float(x) >= 0.001 else "p < 0.001")


# ----------------------------------------------------------------------------- the answer, built from the result records
def _explore(kind: str, rid: str, which: str, group: str | None = None) -> dict:
    e = {"kind": kind, "result_id": rid, "which": which}
    if group:
        e["group"] = group
    return e


def _study_numbers(rec: dict, chart: dict | None) -> list[dict]:
    rid, f = rec.get("result_id"), rec.get("figures") or {}
    m = f.get("measure") or {}
    t = m.get("type")
    unit = str((chart or {}).get("unit") or "")  # the unit of the measured value (used for averages, medians and ranges only)
    has_where = bool(rec.get("conditions"))
    out: list[dict] = []
    if f.get("groups"):
        for g in f["groups"][:MAX_NUMBERS]:
            out.append({"label": str(g.get("label")), **_key(g.get("measure") or {}, ""), "explore": _explore("plan_rows", rid, "all", str(g.get("label")))})
        d = f.get("difference") or {}
        if d and len(out) < MAX_NUMBERS + 1:
            if d.get("difference_points") is not None:
                out.append({"label": "Difference between the groups", "value": f"{float(d['difference_points']):+.1f} percentage points", "detail": f"{_pv(d.get('p_value'))}"})
            elif d.get("difference_of_means") is not None:
                out.append({"label": "Difference of the averages", "value": f"{float(d['difference_of_means']):+.3f}", "detail": f"{_pv(d.get('p_value'))}"})
        return out[:MAX_NUMBERS]
    if f.get("split"):
        for g in [x for x in f["split"] if x.get("selected")][:MAX_NUMBERS]:
            out.append({"label": str(g.get("group")), **_key(g.get("measure") or {}, unit), "explore": _explore("plan_rows", rid, "all", str(g.get("group")))})
        return out
    if t == "frequency":
        k, n = m.get("k") or 0, m.get("n") or 0
        iv = m.get("interval_95")
        out.append({"label": "How often", "value": _pc(m.get("percent")), "detail": f"{_n(k)} of {_n(n)} sessions" + (f"; 95% interval {_pc(iv[0])} to {_pc(iv[1])}" if iv else "")})
        out.append({"label": "Sessions where it happened", "value": _n(k), "explore": _explore("plan_rows", rid, "hits")})
        out.append({"label": "Sessions where it did not", "value": _n(n - k), "explore": _explore("plan_rows", rid, "misses")})
        b = m.get("baseline") or {}
        if has_where and b.get("n"):
            out.append({"label": "On every session of the period", "value": _pc(b.get("percent")), "detail": f"{_n(b.get('k'))} of {_n(b.get('n'))} sessions"})
        o = m.get("against_other_sessions") or {}
        if o.get("difference_points") is not None:
            out.append({"label": "Against the other sessions", "value": f"{float(o['difference_points']):+.1f} percentage points", "detail": f"{_pv(o.get('p_value'))}"})
        if m.get("outcome_unknown"):
            out.append({"label": "Outcome unknown", "value": _n(m["outcome_unknown"]), "explore": _explore("plan_rows", rid, "unknown")})
    elif t == "statistics":
        iv = m.get("mean_interval_95")
        out.append({"label": "Average", "value": _val(m.get("mean"), unit), "detail": f"95% interval {_val(iv[0], unit)} to {_val(iv[1], unit)}" if iv else None})
        out.append({"label": "Median", "value": _val(m.get("median"), unit)})
        out.append({"label": "Sessions", "value": _n(m.get("n")), "explore": _explore("plan_rows", rid, "all")})
        if m.get("share_positive") is not None and unit in ("%", "$ (points)"):
            out.append({"label": "Above zero", "value": _pc(100 * float(m["share_positive"]))})
        out.append({"label": "Range", "value": f"{_val(m.get('min'), unit)} to {_val(m.get('max'), unit)}"})
        b = m.get("baseline") or {}
        if has_where and b.get("n") and b.get("mean") is not None:
            out.append({"label": "Average on every session of the period", "value": _val(b.get("mean"), unit), "detail": f"{_n(b.get('n'))} sessions"})
    elif t == "time_distribution":
        out.append({"label": "Median time", "value": str(m.get("median_time") or "n/a"), "detail": "New York time"})
        out.append({"label": "Earliest", "value": str(m.get("earliest") or "n/a")})
        out.append({"label": "Latest", "value": str(m.get("latest") or "n/a")})
        out.append({"label": "Sessions", "value": _n(m.get("n")), "explore": _explore("plan_rows", rid, "all")})
        bs = [b for b in m.get("buckets") or [] if b.get("count")]
        if bs:
            top = max(bs, key=lambda b: b.get("count") or 0)
            out.append({"label": "Most often", "value": f"{top.get('start')} to {top.get('end')}", "detail": f"{_n(top.get('count'))} sessions"})
    elif t == "path":
        steps = m.get("steps") or []
        if steps:
            last = steps[-1]
            out.append({"label": "Average at the end", "value": _val(last.get("mean"), "%"), "detail": f"median {_val(last.get('median'), '%')}"})
        out.append({"label": "Sessions", "value": _n(m.get("n")), "explore": _explore("plan_rows", rid, "all")})
    elif t == "race":
        names = list((chart or {}).get("x") or []) or ["first level first", "second level first", "same minute", "neither"]
        for key, name in zip(("a_first", "b_first", "same_minute", "neither"), names):
            pct = (m.get("percent") or {}).get(key)
            out.append({"label": str(name)[:80], "value": _n(m.get(key)), "detail": _pc(pct) if pct is not None else None, "explore": _explore("plan_rows", rid, key)})
    elif t == "rows":
        out.append({"label": "Sessions listed", "value": _n(m.get("total")), "explore": _explore("plan_rows", rid, "all")})
    elif t == "count":
        out.append({"label": "Sessions that meet the conditions", "value": _n(m.get("selected")), "detail": f"of {_n(m.get('in_period'))} in the period ({_pc(m.get('percent'))})",
                    "explore": _explore("plan_rows", rid, "all")})
    return [{k: v for k, v in x.items() if v is not None} for x in out][:MAX_NUMBERS]


def _all_study_numbers(rec: dict, chart: dict | None) -> list[dict]:
    """The figures of a study; with several measures, the first figures of each, labelled by what was measured."""
    more = [x for x in rec.get("more") or [] if isinstance(x, dict)]
    if not more:
        return _study_numbers(rec, chart)
    per = max(2, MAX_NUMBERS // (1 + len(more)))
    out = [{**n, "label": f"{str(rec.get('measure') or 'first')[:60]}: {n['label']}"} for n in _study_numbers(rec, chart)[:per]]
    for i, sub in enumerate(more, 2):
        nums = _study_numbers({**rec, "figures": sub.get("figures") or {}, "more": None}, None)[:per]
        for n in nums:
            if n.get("explore"):
                n["explore"] = {**n["explore"], "measure": i}
        out += [{**n, "label": f"{str(sub.get('measure') or f'measure {i}')[:60]}: {n['label']}"} for n in nums]
    return out[:MAX_NUMBERS]


def _key(m: dict, unit: str) -> dict:
    """The one figure of a group, for a figure tile."""
    t = m.get("type")
    if t == "frequency":
        return {"value": _pc(m.get("percent")), "detail": f"{_n(m.get('k'))} of {_n(m.get('n'))} sessions"}
    if t == "statistics":
        return {"value": f"average {_val(m.get('mean'), unit)}", "detail": f"median {_val(m.get('median'), unit)}, {_n(m.get('n'))} sessions"}
    if t == "count":
        return {"value": _n(m.get("selected")), "detail": "sessions"}
    if t == "race":
        return {"value": f"{_n(m.get('a_first'))} / {_n(m.get('b_first'))}", "detail": f"first level first / second level first, of {_n(m.get('n'))} sessions"}
    if t == "rows":
        return {"value": _n(m.get("total")), "detail": "sessions"}
    return {"value": _n(m.get("n")), "detail": "sessions"}


def _backtest_numbers(rec: dict) -> list[dict]:
    rid, f = rec.get("result_id"), rec.get("figures") or {}
    out: list[dict] = [{"label": "Trades", "value": _n(f.get("trades")), "explore": _explore("plan_trades", rid, "all")},
                       {"label": "Net profit or loss", "value": _money(f.get("net_pnl")), "detail": "after costs"}]
    if f.get("win_rate_percent") is not None:
        out.append({"label": "Winning trades", "value": _pc(f.get("win_rate_percent")), "detail": f"{_n(f.get('winners'))} won, {_n(f.get('losers'))} lost",
                    "explore": _explore("plan_trades", rid, "winners")})
    if rec.get("asset_class") == "future":
        iv = f.get("average_pnl_interval_95")
    else:   # as it is judged on the result's page: none from under ten trades, none where luck cannot be told
        from strata.plan import insight
        s = insight.backtest(rec).get("sample") or {}
        iv = None if s.get("luck") else s.get("interval_95")
    if f.get("average_pnl") is not None:
        out.append({"label": "Average per trade", "value": _money(f.get("average_pnl")), "detail": f"95% interval {_money(iv[0])} to {_money(iv[1])}" if iv else None})
    if f.get("worst_pnl") is not None:
        out.append({"label": "Worst trade", "value": _money(f.get("worst_pnl")), "explore": _explore("plan_trades", rid, "losers")})
    if f.get("max_drawdown_dollars") is not None:
        out.append({"label": "Largest drawdown", "value": _money(f.get("max_drawdown_dollars")), "detail": _pc(f.get("max_drawdown_percent")) if f.get("max_drawdown_percent") is not None else None})
    elif "largest_max_loss" in f:
        out.append({"label": "Most a trade could lose", "value": _money(f["largest_max_loss"]) if f["largest_max_loss"] is not None else "undefined"})
    return [{k: v for k, v in x.items() if v is not None} for x in out][:MAX_NUMBERS]


def _study_happened(rec: dict, unit: str = "") -> list[str]:
    out: list[str] = []
    s = rec.get("sessions") or {}
    if s.get("in_period"):
        out.append(f"The period runs from {s.get('first')} to {s.get('last')}: {_n(s['in_period'])} sessions.")
    conds = rec.get("conditions") or []
    if conds:
        each = "; ".join(f"{c.get('text')}: {_n(c.get('true'))}" for c in conds[:4])
        out.append(f"{_n(rec.get('selected'))} sessions met every condition ({each}).")
    ne = rec.get("not_evaluable") or 0
    if ne:
        out.append(f"{_n(ne)} {'session' if ne == 1 else 'sessions'} could not be evaluated and {'is' if ne == 1 else 'are'} left out.")
    f = rec.get("figures") or {}
    m = f.get("measure") or {}
    if f.get("difference"):
        d = f["difference"]
        a, b = (d.get("between") or ["the first group", "the second group"])[:2]
        if d.get("difference_points") is not None:
            out.append(f"{a} and {b} differ by {abs(float(d['difference_points'])):.1f} percentage points ({_pv(d.get('p_value'))}).")
        elif d.get("difference_of_means") is not None:
            out.append(f"The averages of {a} and {b} differ by {float(d['difference_of_means']):+.3f} ({_pv(d.get('p_value'))}).")
    elif m.get("type") == "frequency" and conds and (m.get("baseline") or {}).get("n"):
        b = m["baseline"]
        line = f"On every session of the period the rate is {_pc(b.get('percent'))} ({_n(b.get('k'))} of {_n(b.get('n'))})"
        o = m.get("against_other_sessions") or {}
        if o.get("difference_points") is not None:
            line += f"; the sessions that met the conditions differ from the others by {float(o['difference_points']):+.1f} percentage points ({_pv(o.get('p_value'))})"
        out.append(line + ".")
    elif m.get("type") == "statistics" and m.get("mean_interval_95"):
        iv = m["mean_interval_95"]
        out.append(f"Over all {_n(m.get('n'))} sessions with a value, the 95% interval of the average is {_val(iv[0], unit)} to {_val(iv[1], unit)}.")
    elif m.get("type") == "time_distribution" and m.get("n"):
        out.append(f"The median time is {m.get('median_time')}; the earliest {m.get('earliest')} and the latest {m.get('latest')} (New York time)."
                   + (f" {_n(m['no_value'])} sessions have no time and are not counted." if m.get("no_value") else ""))
    elif m.get("type") == "path" and m.get("n"):
        out.append(f"The path is averaged over {_n(m.get('n'))} sessions" + (f"; {_n(m['left_out'])} were left out." if m.get("left_out") else "."))
    elif m.get("type") == "race" and m.get("n"):
        out.append(f"{_n(m.get('n'))} sessions had the one-minute bars to decide which came first" + (f"; {_n(m['not_evaluable'])} did not." if m.get("not_evaluable") else "."))
    elif m.get("type") == "count" and not conds:
        out.append(f"{_n(m.get('selected'))} of {_n(m.get('in_period'))} sessions in the period meet the conditions.")
    return [x[:1].upper() + x[1:] for x in out[:4]]


def _backtest_happened(rec: dict) -> list[str]:
    out: list[str] = []
    p = (rec.get("period") or {}).get("tested") or {}
    if p.get("start"):
        out.append(f"Tested from {p.get('start')} to {p.get('end')}: {_n(p.get('sessions'))} sessions." + (f" {(rec.get('period') or {}).get('note')}" if (rec.get("period") or {}).get("note") else ""))
    e = rec.get("entries") or {}
    if e:
        out.append(f"{_n(e.get('sessions_meeting_conditions'))} of {_n(e.get('sessions_in_period'))} sessions met the entry conditions; {_n(e.get('trades'))} trades were opened.")
        for sk in (e.get("skipped") or [])[:1]:
            out.append(f"{_n(sk.get('count'))} entries were not taken: {sk.get('reason')}.")
    pr = rec.get("prices") or {}
    if pr.get("why"):
        out.append(str(pr["why"]).rstrip(".") + ".")
    return out[:4]


FAILED_LISTED = 8  # strata.plan.toolkit (_brief) lists at most this many failed checks of a result


def _failed_checks(c: dict) -> tuple[list[dict], str]:
    """The failed checks of a backtest's check record as the toolkit hands it over, and how many failed in words."""
    failed = [f for f in c.get("failed") or [] if isinstance(f, dict) and f.get("name")]
    n = len(failed)
    count = f"at least {n} checks" if n >= FAILED_LISTED else f"{n} check{'s' if n != 1 else ''}"
    return failed, count


def _check(rec: dict) -> dict:
    """What was checked, said for the kind of result. A study is calculated twice and the two calculations compared
    (strata.plan.result.METHOD); a backtest has its entry moments calculated twice, its engine settings read back and its
    trades audited (strata.plan.backtest.METHOD), and is withheld when any one of those checks fails."""
    c = rec.get("check") or {}
    agree = c.get("agree")
    method = str(c.get("method") or "")
    backtest = rec.get("kind") == "backtest"
    if rec.get("status") == "withheld" or agree is False:
        out = {"status": "differs", "level": "withheld", "method": method}
        if not backtest:
            return {**out, "title": "The two calculations do not agree",
                    "text": "Withheld: two independent calculations of this plan do not agree, so no figure is given as the answer."}
        failed, count = _failed_checks(c)
        if not failed:
            return {**out, "title": "A check failed", "text": "Withheld: a check of this backtest failed, so no figure is given as the answer."}
        names = [f'"{f["name"]}"' for f in failed[:2]]
        more = len(failed) - 2
        named = (", ".join(names) + f" and {'at least ' if len(failed) >= FAILED_LISTED else ''}{more} more") if more > 0 else " and ".join(names)
        return {**out, "title": f"{count[0].upper()}{count[1:]} failed",
                "text": f"Withheld: {count} of this backtest failed ({named}), so no figure is given as the answer."}
    if agree is True:
        if not backtest:
            return {"status": "same", "level": "verified", "method": method, "title": "The two calculations agree",
                    "text": "Calculated twice by independently written code; the two calculations agree."}
        if rec.get("status") == "empty":
            return {"status": "same", "level": "verified", "method": method, "title": "The entry moments agree",
                    "text": "The entry moments were calculated twice by independently written programs and the two agree; no trade was opened, so no trade was audited."}
        return {"status": "same", "level": "verified", "method": method, "title": "All checks passed",
                "text": ("The entry moments were calculated twice by independently written programs and the two agree; the compiled engine settings were "
                         "read back and match the plan; every trade was audited against the plan by separately written code") + _prices_audited(c.get("coverage"))}
    return {"status": "not_covered", "level": "unchecked", "method": method, "title": "Not independently verified",
            "text": "This result was not checked by a second calculation."}


def _prices_audited(cov) -> str:
    """The end of the label of a confirmed backtest (V11, after the evaluation): what the audit did of the stored option prices,
    of the strikes and of the listed expirations, each counted in trades on which every leg was checked. The audit checks every
    trade against the plan, but reads the recorded prices for a sample of at most 200 trades spread over the period
    (strata.plan.audit), and none when the prices are theoretical. The strikes are checked on their own count of trades: those
    that need the listed chain on the sample, a strike set from another leg on every trade, a delta strike on recorded intraday
    prices on none (no delta is stored). strata.plan.toolkit hands that over as check.coverage; a count it does not hold (a
    record stored by older code) is not said."""
    if not isinstance(cov, dict):
        return "."
    trades, read = _whole(cov.get("trades")) or 0, _whole(cov.get("prices_read_for")) or 0
    strikes, expirations = _whole(cov.get("strikes_checked")), _whole(cov.get("expirations_checked"))
    theoretical = cov.get("prices") == "theoretical"
    if not trades:
        return "; the option prices are theoretical, so they were not checked against recorded prices." if theoretical else "."

    def on(n: int) -> str:
        return "every trade" if n >= trades else f"{n:,} of the {trades:,} trades"
    if not theoretical and read and strikes == read:
        said = [f"the stored option prices were read, and the strikes checked, for {on(read)}"]
    else:
        said = ["the option prices are theoretical, so they were not checked against recorded prices" if theoretical
                else f"the stored option prices were read for {on(read)}" if read else "no stored option price was read back"]
        if strikes is not None:
            # V11, after the evaluation: a trade is counted only when every leg's strike was checked, so a count of none does not
            # mean no strike was checked (a leg set from another one is checked on every trade)
            said.append(f"the strikes were checked on {on(strikes)}" if strikes else "on no trade was the strike of every leg checked")
    if expirations is not None and expirations < trades:
        said.append(f"the listed expirations were checked on {on(expirations)}" if expirations else "the listed expirations were not checked on any trade")
    return "; " + "; ".join(said) + "."


CHECK_LEVEL = {"differs": "withheld", "not_covered": "unchecked", "same": "verified"}


def _answer_check(checks: list[dict], labels: list[str]) -> dict:
    """The check of an answer that rests on one or more results. One result: its own check. Several whose checks say the same
    words: that check, which is then true of each. Otherwise no one result's sentence is given for all of them: the status is the
    worst one, the text names each result with its own sentence, and `parts` holds each result's check (in the order of the
    results and of the answer's plans) for the notebook to show one by one. V11, after the evaluation: when any result is
    withheld the checks are never merged, so that each withheld result is named, and said to be withheld, even when the words
    of their checks are the same."""
    withheld = any(c["status"] == "differs" for c in checks)
    if len(checks) == 1 or (not withheld and len({(c["title"], c["text"]) for c in checks}) == 1):
        return checks[0]
    parts = [{"label": lab, **c} for lab, c in zip(labels, checks)]
    status = next(s for s in ("differs", "not_covered", "same") if any(c["status"] == s for c in checks))
    k, n = sum(1 for c in checks if c["status"] == status), len(checks)
    title = {"differs": f"{k} of {n} results withheld", "not_covered": f"{k} of {n} results not independently verified",
             "same": "Each result passed its own checks"}[status]
    methods = list(dict.fromkeys(c["method"] for c in checks if c["method"]))
    method = methods[0] if len(methods) == 1 else " ".join(f"{p['label']}: {p['method']}" for p in parts if p["method"])
    return {"status": status, "level": CHECK_LEVEL[status], "method": method, "title": title,
            "text": " ".join(f"{p['label']}: {p['text']}" for p in parts), "parts": parts}


def _withheld_happened(rec: dict) -> list[str]:
    """What happened to a withheld result, in words free of its values (V11, after the evaluation: read from the check as the
    toolkit hands it over, each failed check with its own words, `in_words`, and a study's places of difference, `differ_in`)."""
    from strata.plan.result import difference_in_words, failed_check_in_words
    c = rec.get("check") or {}
    if rec.get("kind") == "backtest":
        failed, count = _failed_checks(c)
        out = [f"{count[0].upper()}{count[1:]} of this backtest failed, so no figure is given as the answer." if failed
               else "A check of this backtest failed, so no figure is given as the answer."]
        # the check's name, how many failed it and their share (never the count checked); its detail and examples carry the
        # withheld figures and stay in the technical details
        for f in failed[:2]:
            said = str(f.get("in_words") or "") or failed_check_in_words(f)
            out.append(f"Check failed: {f.get('name')}" + (f": {said}" if said != "failed" else "") + ".")
        return out
    out = ["Two independent calculations of this plan were compared and do not agree, so neither set of figures is given as the answer."]
    places = [str(x) for x in c.get("differ_in") or [] if x]
    if not places:  # a hand-over that carries the differences themselves
        places = [difference_in_words(d) for d in c.get("differences") or [] if isinstance(d, dict)]
    if places:
        out.append(f"The first difference is in {places[0]}.")
    return out


# what each field under `unconfirmed` is, for the technical details
UNCONFIRMED_LABELS = {"selected": "Sessions selected by the first calculation", "not_evaluable": "Sessions the first calculation could not evaluate",
                      "sessions": "Sessions of the period", "conditions": "Each condition's counts (first calculation)",
                      "figures": "Figures", "entries": "Entries", "period": "Period", "prices": "Prices"}


def _dumped(x, limit: int = 900) -> str:
    s = x if isinstance(x, str) else json.dumps(x, default=str)
    return s if len(s) <= limit else s[:limit] + " …"


def _withheld_technical(rec: dict) -> list[str]:
    """For the technical details only, under a line that says they are not an answer: everything the toolkit hands over of a
    withheld result under `unconfirmed` (V11, after the evaluation), said field by field: what each failed check found with the
    values it compared, or each difference of the two calculations with the values of both; then the counts, figures and
    notes of the run. A hand-over with no `unconfirmed` (older code) gives what its check carries."""
    from strata.plan.result import failed_check_in_words
    c = rec.get("check") or {}
    un = rec.get("unconfirmed") if isinstance(rec.get("unconfirmed"), dict) else None
    if un is None:
        un = {"checks": [f for f in c.get("failed") or [] if isinstance(f, dict)], "differences": c.get("differences") or [],
              "differences_total": c.get("differences_total")}
    out: list[str] = []
    if rec.get("kind") == "backtest":
        for f in un.get("checks") or []:
            if isinstance(f, dict):
                out.append(f"{f.get('name')}: {failed_check_in_words(f)}. {f.get('detail') or ''}".strip()
                           + (f" Examples: {_dumped(f['examples'], 600)}" if f.get("examples") else ""))
        keys = ("figures", "entries", "period", "prices")
    else:
        diffs = [d for d in un.get("differences") or [] if isinstance(d, dict)]
        for d in diffs:
            k = _whole(d.get("measure"))
            out.append((f"measure {k}: " if k else "") + ": ".join(str(x) for x in (d.get("where"), d.get("what")) if x)
                       + (f": {d.get('first')} against {d.get('second')}" if "first" in d or "second" in d else "")
                       + (f" ({d['differing']} sessions differ)" if d.get("differing") else ""))
        total = _whole(un.get("differences_total"))
        if total is not None and total > len(diffs):
            out.append(f"{total - len(diffs)} more differences are in the stored record.")
        keys = ("selected", "not_evaluable", "sessions", "conditions", "figures")
    for k in keys:
        if un.get(k) not in (None, {}, []):
            out.append(f"{UNCONFIRMED_LABELS[k]}: {_dumped(un[k])}")
    for i, m in enumerate([m for m in un.get("more") or [] if isinstance(m, dict)], start=2):
        out.append(f"Measure {i} ({m.get('measure') or 'another measure'}): figures {_dumped(m.get('figures') or {})}")
    out += [f"Note: {n}" for n in un.get("notes") or [] if str(n).strip()]
    return out


# ----------------------------------------------------------------------------- one turn
class Turn:
    """What one turn has done so far."""

    def __init__(self, sid: str, words: str, llm=None, must_wait: bool = False, review: bool = False):
        self.sid, self.words, self.llm = sid, words, llm
        self.must_wait, self.review = must_wait, review
        self.t0 = time.monotonic()
        self.sayable = Allowed()  # what the model's own words shown to the user may state: sayable() of each tool result
        self.sayable.add_text(words)
        self.withheld = False  # a tool result of this turn is withheld: the numbers the number check drops are not repeated
        self.trace: list[dict] = []
        self.runs: list[dict] = []  # {"result_id", "kind", "json", "headline"}
        self.asked: list[str] = []
        self.model_calls = self.tool_calls = 0
        self.tokens_in = self.tokens_out = 0
        self.cost = 0.0
        self.waiting: str | None = None
        self.declined: str | None = None
        self.reply: str | None = None
        self.previous_parts: list | None = None  # the parts of the plan the user rewrote a part of (a plan_edit turn)
        self.guides: set[str] = set()  # the topics of plan_guide the model has been given in this turn
        self.invalid_plans = 0
        self.last_problems: list[dict] = []

    def usage(self) -> dict:
        hosted = self.llm is not None and getattr(self.llm, "provider", "") in L.HOSTED
        return {"input_tokens": self.tokens_in, "output_tokens": self.tokens_out, "cost_usd": round(self.cost, 6) if hosted else 0.0,
                "seconds": round(time.monotonic() - self.t0, 2), "model_calls": self.model_calls, "tool_calls": self.tool_calls}

    def allow(self, r) -> None:
        """What a tool result lets the model's own words state (sayable)."""
        self.sayable.add(sayable(r))
        if isinstance(r, dict) and (r.get("status") == "withheld" or (isinstance(r.get("error"), dict) and r["error"].get("kind") == "unconfirmed")):
            self.withheld = True

    def dropped(self, bad: list[str]) -> str:
        """The numbers the number check dropped, as the trace and the error say them. V11, after the evaluation: once a result of
        the turn is withheld they are not repeated, since the model may have read them among that result's unconfirmed values."""
        if self.withheld:
            return "numbers that no tool returned as a confirmed figure (not repeated here: a result of this turn is withheld)"
        return ", ".join(bad[:5]) + ", which no tool returned"

    def note(self, tool: str, summary: str, ok: bool, seconds: float = 0.0) -> dict:
        e = {"tool": tool, "summary": summary[:300], "ok": bool(ok), "seconds": round(seconds, 3)}
        self.trace.append(e)
        return e

    def rewrite(self, tool: str, summary: str) -> None:
        """Write again the line of the latest call of `tool`, which was written before the call ran (V11, after the evaluation)."""
        e = next((e for e in reversed(self.trace) if e.get("tool") == tool), None)
        if e is not None:
            e["summary"] = summary[:300]


def _cut(obj, limit: int = RESULT_CHARS) -> str:
    s = json.dumps(obj, default=str, ensure_ascii=False, separators=(",", ":"))
    if len(s) > limit:
        s = s[:limit] + f' ... [cut here: the whole result is {len(s):,} characters. Ask for less: a smaller limit, an offset, or one group.]'
    return s


def _error_text(r: dict) -> str | None:
    e = r.get("error") if isinstance(r, dict) else None
    return str(e.get("message") or e.get("kind") or "failed") if isinstance(e, dict) else None


LOOKUP_TOOLS = ("get_rows", "get_trades", "get_trade", "get_result", "get_bars", "chart_data", "compare_results", "get_research", "list_research")


def returned_excerpt(r) -> dict | str:
    """The start of what a call that reads stored rows, trades, bars or figures returned: enough to see where a figure a
    reply states was read from, small enough to keep with the trace of the turn."""
    err = _error_text(r) if isinstance(r, dict) else None
    if err or not isinstance(r, dict):
        return "an error: " + str(err or r)[:300]
    rows = next((r[k] for k in ("rows", "trades", "bars") if isinstance(r.get(k), list)), None)
    if rows is None:
        return json.dumps(r, default=str)[:700]
    out = {k: r[k] for k in ("result_id", "status", "which", "group", "total", "offset", "returned", "columns", "outcome_means") if r.get(k) is not None}
    out["first_rows"] = rows[:3]
    return out


def _summary(name: str, args: dict, r: dict) -> str:
    err = _error_text(r)
    if err:
        return f"{name}: {err}"
    if r.get("valid") is False:
        return f"{name}: the plan has {len(r.get('problems') or [])} problem(s): {r.get('message')}"
    if name in RUNS or name == "run_waiting_plan":
        return f"{r.get('status') or 'done'}: {str(r.get('headline') or r.get('reading') or '')[:200]}"
    if name == "check_plan":
        return "the plan is valid: " + str(r.get("reading") or "")[:200] if r.get("valid") else f"the plan has {len(r.get('problems') or [])} problem(s): {r.get('message')}"
    bits = ", ".join(f"{k}={json.dumps(v)[:40]}" for k, v in (args or {}).items() if k != "plan")
    return f"{name}({bits})"


def _before(name: str, args: dict, T: Turn, waiting: bool) -> str:
    """The trace line of a call, written before it runs."""
    if name in RUNS and (T.must_wait or waiting):
        return f"{name}: not run; the plan is shown for the user's go-ahead first"
    if name == "ask_user":
        return "asked the user: " + str(args.get("question") or "")[:200]
    if name == "propose_plan":
        return "showed the plan for the user's go-ahead"
    if name == "decline":
        # V11, after the evaluation: the reason is not written here. It is the model's own words, which the number check reads
        # next; the decline's line is written again from what of them is kept (ToolAgent._app_tool)
        return "declined"
    if name == "finish":
        # the ids the model named; written again with the results the answer rests on (ToolAgent._app_tool)
        return "finished with result " + ", ".join(str(x) for x in (args.get("result_ids") or [])[:4])
    return f"{name}: running"


def _reasons(T: Turn, replaces: bool, uncertain: list[str]) -> list[str]:
    """Why a plan waits, in plain words: what the model was unsure of, then the rule that made it wait."""
    out = list(uncertain)
    if replaces:
        out.append("This replaces the plan that was waiting. Check every part: a change to one part does not confirm the others.")
    elif T.previous_parts is not None:
        out.append("You changed one part. Check every part before it runs: a change to one part does not confirm the others.")
    if T.review:
        out.append("Review mode is on: every plan is shown before it runs.")
    return out or ["Check that this says what you mean before it runs."]


def _plan_obj(plan):
    if isinstance(plan, str):
        try:
            return json.loads(plan)
        except ValueError:
            return plan
    if isinstance(plan, dict) and set(plan) == {"plan"} and isinstance(plan["plan"], dict):
        return plan["plan"]
    return plan


PLAN_TOOLS = RUNS + ("check_plan", "propose_plan")


def _plan_problems(name: str, r: dict) -> list[dict] | None:
    """The problems of a plan a tool refused as written; None when the call was not a refused plan."""
    if name not in PLAN_TOOLS or not isinstance(r, dict):
        return None
    e = r.get("error") if isinstance(r.get("error"), dict) else None
    if r.get("valid") is False:
        return list(r.get("problems") or [])
    if e is not None and e.get("kind") == "invalid_plan":
        return list(e.get("problems") or [])
    return None


def _could_not_write(T: Turn) -> str:
    """What the user is told when the model kept writing plans that could not be used. It is the model that failed here, and
    that says nothing about what can be calculated: a decline would claim more than is known."""
    last = "; ".join(f"{p.get('path')}: {str(p.get('message') or '')[:160].rstrip('. ')}" for p in T.last_problems[:2])
    return (f"The model ({getattr(T.llm, 'name', 'unknown')}) wrote {T.invalid_plans} plans for this request and none of them could be used as written, so it was "
            f"stopped. That is a limit of the model, not a statement about what can be calculated here." + (f" The last plan's first problems: {last}." if last else ""))


class ToolAgent:
    """The research agent of the notebook. `kit`: an object with `call(name, args) -> dict` (the toolkit). `llm_factory()`: the
    model to use (strata.ai.llm.active by default)."""

    def __init__(self, store=None, kit=None, llm_factory=None):
        self.store = store
        self._kit = kit
        self._llm_factory = llm_factory or L.active

    @property
    def kit(self):
        if self._kit is None:
            self._kit = toolkit(self.store)
        return self._kit

    # ------------------------------------------------------------------ session state
    def _session(self, sid: str) -> dict:
        s = db.get_session(sid)
        if s is None:
            raise LookupError("session not found")
        if not isinstance(s.get("state"), dict):
            s["state"] = {}
        return s

    def _state(self, sid: str) -> dict:
        return self._session(sid)["state"]

    def _update(self, sid: str, **kw) -> dict:
        st = {**self._state(sid), **kw}
        db.update_session(sid, state=st)
        return st

    def _pending(self, sid: str) -> dict | None:
        p = self._state(sid).get("pending")
        return p if isinstance(p, dict) and p.get("kind") == "tools_plan" else None

    def _progress(self, sid: str, step: str) -> None:
        try:
            self._update(sid, tools_progress={"step": step[:200], "at": _now()})
        except Exception:  # noqa: BLE001
            pass  # the progress line is a convenience; the turn does not depend on it

    def _remember(self, T: Turn) -> None:
        st = self._state(T.sid)
        mem = list(st.get("tools_memory") or [])
        mem.append({"user": T.words[:2000], "plans": T.runs, "asked": T.asked, "waiting": T.waiting, "declined": T.declined, "reply": (T.reply or "")[:600] or None})
        self._update(T.sid, tools_memory=mem[-MEMORY_TURNS:], tools_progress=None)

    def _say(self, sid: str, text: str, kind: str = "text", **extra) -> dict:
        return db.add_message(sid, "assistant", kind, {"engine": ENGINE, "text": text, **extra})

    def _llm(self):
        _, m, why = who_reads(lambda: asked_of(self._llm_factory))
        if m is None:
            return None, why
        if not TC.supports_tools(m):
            return None, f"the model chosen under Settings ({getattr(m, 'name', 'unknown')}) cannot use tools"
        m.purpose = "agent"
        if getattr(m, "provider", "") == "ollama":
            m.agent_context_tokens = max(int(getattr(m, "context_tokens", 0) or 0), _limit("llm.agent.context_tokens", AGENT_CONTEXT_TOKENS))
        return m, None

    # ------------------------------------------------------------------ routes
    def post(self, sid: str, text: str, plan_edit: dict | None = None) -> list[dict]:
        text = (text or "").strip()
        if not text:
            raise ValueError("empty message")
        s = self._session(sid)
        edited = self._edited(sid, plan_edit) if plan_edit else None
        out = [db.add_message(sid, "user", "text", {"text": text, **({"plan_edit": plan_edit} if plan_edit else {})})]
        m, err = self._llm()
        if m is None and chosen() == "claude_code":  # a rewritten part of a plan of an older notebook: its reader was a model, and none may be asked now
            out.append(self._say(sid, "Claude Code is chosen to answer questions, and it does not read older notebooks, so this change was not made. Nothing was sent and nothing ran. On the "
                                      "result's own page every part of the plan can be changed by hand. Or ask Claude Code on the first page.", "error"))
            return out
        if m is None:
            why = f" ({err})" if err else ""
            out.append(self._say(sid, "No language model that can use the research tools is set up, so this message was not read" + why + ". Choose one under "
                                      "Settings: a local Ollama model that supports tools (such as qwen3:8b), or a hosted model with a spending limit. Or set the "
                                      "answer engine to the built-in rules.", "error"))
            return out
        review = str(s["state"].get("exec_mode") or get_setting("ai.exec_mode") or "quick") == "review"
        T = Turn(sid, text, m, must_wait=bool(edited) or review, review=review)
        said = text
        if edited:
            said = (f'In the plan shown earlier, I rewrote the part "{plan_edit.get("old_text") or edited["part"].get("text")}" ({plan_edit["path"]}) as: "{text}". '
                    f"Change only that part, keep everything else as it was, and show me the plan again before running it. The plan was: "
                    + json.dumps(edited["json"], separators=(",", ":")))
            T.previous_parts = edited["parts"]
        out += self._loop(T, said)
        return out

    def _edited(self, sid: str, plan_edit: dict) -> dict:
        if not isinstance(plan_edit, dict) or not plan_edit.get("path") or plan_edit.get("message_id") is None:
            raise ValueError("plan_edit needs the path of the part, its old text and the message_id of the plan")
        msg = db.get_message(int(plan_edit["message_id"]))
        c = (msg or {}).get("content") if isinstance((msg or {}).get("content"), dict) else None
        if msg is None or msg.get("session_id") != sid or not c or not isinstance(c.get("plan"), dict) or c["plan"].get("json") is None:
            raise LookupError("there is no plan in that message of this notebook")
        parts = c["plan"].get("parts") or []
        part = next((p for p in parts if p.get("path") == plan_edit["path"]), None)
        if part is None:
            raise ValueError(f"the plan in that message has no part {plan_edit['path']!r}")
        return {"json": c["plan"]["json"], "parts": parts, "part": part}

    def confirm(self, sid: str, message_id: int) -> list[dict]:
        """Run exactly the stored JSON of the waiting plan. No model call decides anything here."""
        pend = self._pending(sid)
        if pend is None or int(pend.get("message_id") or -1) != int(message_id):
            raise ValueError("that plan is not waiting any more: it was run, discarded or replaced by a newer one")
        T = Turn(sid, "(the user ran the plan as shown)")
        r = self._run_pending(T, pend)
        out: list[dict] = []
        if _error_text(r):
            out.append(self._say(sid, f"The plan could not be run: {_error_text(r)} It is still waiting; correct it in words or discard it.", "error", trace=T.trace))
            return out
        out.append(self._result(T, [r["result_id"]], None, [], model="none"))
        mem = list(self._state(sid).get("tools_memory") or [])
        if mem and not mem[-1].get("plans") and mem[-1].get("waiting"):
            mem[-1] = {**mem[-1], "plans": T.runs}  # the turn that showed the plan is the turn the run belongs to
            self._update(sid, tools_memory=mem)
        else:
            self._remember(T)
        return out

    def discard(self, sid: str, message_id: int) -> list[dict]:
        pend = self._pending(sid)
        if pend is None or int(pend.get("message_id") or -1) != int(message_id):
            raise ValueError("that plan is not waiting any more: it was run, discarded or replaced by a newer one")
        self._resolve(int(message_id), "discarded")
        self._update(sid, pending=None)
        return [self._say(sid, "Discarded: that plan was not run.")]

    def waiting(self, sid: str) -> dict | None:
        """The plan that waits for the user's go-ahead in this notebook, if one does."""
        try:
            return self._pending(sid)
        except LookupError:
            return None

    def set_aside(self, sid: str) -> None:
        """Stop a waiting plan from waiting, without a message: what the user wrote next is being read by the built-in rules,
        which know nothing of it. Its card stops offering to run it. Nothing is run."""
        pend = self.waiting(sid)
        if pend is not None:
            self._resolve(int(pend["message_id"]), "set_aside")
            self._update(sid, pending=None)

    def import_plan(self, sid: str, plan) -> list[dict]:
        """A plan written elsewhere (pasted JSON) becomes a waiting plan if it is valid; otherwise an error lists its problems."""
        self._session(sid)
        plan = _plan_obj(plan)
        out = [db.add_message(sid, "user", "text", {"text": "Imported a plan.", "imported": True})]
        T = Turn(sid, "(an imported plan)")
        chk = self.kit.call("check_plan", {"plan": plan})
        if not chk.get("valid"):
            probs = chk.get("problems") or ([{"path": "(the plan)", "message": _error_text(chk)}] if _error_text(chk) else [])
            lines = "; ".join(f"{p.get('path')}: {p.get('message')}" for p in probs[:12])
            out.append(self._say(sid, f"The imported plan cannot be used: {chk.get('message') or _error_text(chk) or 'it is not valid'}" + (f" Problems: {lines}" if lines else "")
                                 + " Correct it and import it again.", "error", problems=probs))
            return out
        T.waiting = chk.get("reading")
        out.append(self._wait(T, plan, chk, ["This plan was written outside this notebook. Check that every part says what you mean before it runs."], source="imported"))
        self._remember(T)
        return out

    # ------------------------------------------------------------------ the loop
    def _loop(self, T: Turn, said: str) -> list[dict]:
        sid = T.sid
        tools, instructions = _tools_of(self.kit)
        offered = tools + APP_TOOLS
        known = {t["name"] for t in tools}
        max_calls, max_tools, max_secs = _limit("llm.agent.max_model_calls", 12), _limit("llm.agent.max_tool_calls", 24), _limit("llm.agent.max_seconds", 300)
        turns: list[dict] = [{"role": "user", "content": said}]
        out: list[dict] = []
        invalid = 0
        nudged = False
        while True:
            if T.model_calls >= max_calls or time.monotonic() - T.t0 > max_secs:
                what = f"{max_calls} model calls" if T.model_calls >= max_calls else f"{max_secs} seconds"
                return out + self._stop(T, f"This request needed more than {what}, the limit for one message, so it was stopped before an answer.")
            st = self._state(sid)
            pend = self._pending(sid)
            system = system_prompt(instructions, list(st.get("tools_memory") or []), pend, T.review)
            self._progress(sid, "asking the model" if not T.model_calls else "asking the model what to do next")
            try:
                reply = TC.chat(T.llm, system, turns, offered)
            except L.LLMError as e:
                msg = str(e)
                return out + self._stop(T, f"The model could not be used: {msg[:1].lower() + msg[1:]}{'' if msg.endswith('.') else '.'}", "Send the message again once that is put right.")
            T.model_calls += 1
            u = reply.usage or {}
            T.tokens_in += int(u.get("input_tokens") or 0)
            T.tokens_out += int(u.get("output_tokens") or 0)
            if getattr(T.llm, "provider", "") in L.HOSTED:
                T.cost += L.cost_usd(T.llm.provider, T.llm.model, u.get("input_tokens"), u.get("output_tokens"))
            turns.append(reply.turn())
            if reply.again:
                T.note("(asked again)", reply.again, True)
            if not reply.tool_calls:
                if not nudged and not T.runs and not (reply.text or "").strip() and reply.stop not in ("refusal", "length"):
                    # nothing at all came back: a slip of the model, said to it once before the turn is given up
                    nudged = True
                    turns[-1] = {"role": "assistant", "content": "(nothing)", "tool_calls": []}
                    turns.append({"role": "user", "content": EMPTY_REPLY, "nudge": True})
                    T.note("(empty reply)", "the model replied with nothing; it was told so and asked once more", False)
                    continue
                return out + self._ended(T, reply)
            results: list[dict] = []
            final: list[dict] | None = None
            for call in reply.tool_calls:
                if T.tool_calls >= max_tools:
                    return out + self._stop(T, f"This request needed more than {max_tools} tool calls, the limit for one message, so it was stopped before an answer.")
                if time.monotonic() - T.t0 > max_secs:
                    return out + self._stop(T, f"This request needed more than {max_secs} seconds, the limit for one message, so it was stopped before an answer.")
                T.tool_calls += 1
                name, args = str(call.get("name") or ""), call.get("arguments")
                self._progress(sid, f"running {name}")
                t0 = time.monotonic()
                bad = self._bad_call(name, args, known)
                if bad:
                    invalid += 1
                    T.note(name or "(no name)", bad, False, time.monotonic() - t0)
                    results.append({"role": "tool", "id": call.get("id"), "name": name, "content": json.dumps({"error": {"kind": "invalid_call", "message": bad}}), "is_error": True})
                    if invalid >= 3:
                        return out + self._stop(T, "The model sent three tool calls in a row that could not be used, so this message was stopped.")
                    continue
                invalid = 0
                # the entry is written before the call: a call that ends the turn stores its message with the trace as it is then
                entry = T.note(name, _before(name, args, T, self._pending(sid) is not None), True)
                r, final = self._app_tool(T, name, args) if name in APP_NAMES else self._kit_tool(T, name, args)
                if final is not None:
                    return out + final
                ok = not _error_text(r) and r.get("valid") is not False
                given = for_the_model(r)  # V11, after the evaluation: never the values of a result that failed its checks
                entry.update(summary=_summary(name, args, given)[:300], ok=ok, seconds=round(time.monotonic() - t0, 3))
                if name in LOOKUP_TOOLS:  # where a figure the reply states was read from: kept with the trace of the turn
                    entry.update(arguments={k: v for k, v in (args or {}).items() if k != "plan"}, returned=returned_excerpt(given))
                T.allow(r)
                content = _cut(given, GUIDE_CHARS if name == "plan_guide" else RESULT_CHARS)
                if name == "plan_guide" and ok:
                    T.guides.add(str(r.get("topic") or args.get("topic") or "all"))
                problems = _plan_problems(name, r)
                if problems is not None:
                    T.invalid_plans += 1
                    T.last_problems = problems
                    if T.invalid_plans >= MAX_INVALID_PLANS:
                        return out + self._stop(T, _could_not_write(T), "Ask again in other words, or choose a more capable model under Settings.")
                    content += self._guide_for(T, args)
                results.append({"role": "tool", "id": call.get("id"), "name": name, "content": content, "is_error": not ok})
            turns += results

    def _guide_for(self, T: Turn, args: dict) -> str:
        """After a plan is refused, the guide for that kind of plan, once per turn, if the model has not read it: a model that
        writes a plan from memory of the examples in its instructions gets the fields wrong, and the list of problems alone
        does not teach it the rest. Which kind is read from the plan's own `kind`, nothing else."""
        plan = _plan_obj((args or {}).get("plan"))
        kind = plan.get("kind") if isinstance(plan, dict) else None
        if kind not in ("study", "backtest") or kind in T.guides or "all" in T.guides:
            return ""
        g = self.kit.call("plan_guide", {"topic": kind})
        text = g.get("guide") if isinstance(g, dict) else None
        if not text:
            return ""
        T.guides.add(kind)
        T.note("plan_guide", f"the guide for a {kind} plan was given to the model with the problems of its plan", True)
        return f"\n\nYou wrote this plan without reading how a {kind} plan is written. Here is the guide; write the plan again from it.\n\n{text}"

    @staticmethod
    def _bad_call(name: str, args, known: set) -> str | None:
        if name not in known and name not in APP_NAMES:
            if name in NOT_OFFERED:  # it exists, but this assistant was not given it: refused here, never passed to the toolkit
                return (f"The tool {name!r} is not offered to this assistant: {WHY_NOT_OFFERED.get(name, 'it is not one of its tools')}. "
                        f"Nothing was run. The tools are: {', '.join(sorted(known | APP_NAMES))}.")
            return f"There is no tool called {name!r}. The tools are: {', '.join(sorted(known | APP_NAMES))}."
        if not isinstance(args, dict):
            return "The arguments of a tool call are one JSON object."
        if "_unparsed" in args:
            return f"The arguments of this {name} call are not valid JSON: {str(args['_unparsed'])[:200]!r}. Send one JSON object."
        if "_value" in args:
            return f"The arguments of this {name} call are not a JSON object. Send one JSON object with named arguments."
        return None

    # ------------------------------------------------------------------ tools
    def _kit_tool(self, T: Turn, name: str, args: dict) -> tuple[dict, list | None]:
        if name not in RUNS:
            return self.kit.call(name, args), None
        plan = _plan_obj(args.get("plan"))
        pend = self._pending(T.sid)
        if T.must_wait or pend is not None:
            # the confirmation rule: while a plan waits (or in review mode, or after the user rewrote a part) nothing runs on
            # the model's word; the plan is shown again instead, whatever the model meant by running it
            chk = self.kit.call("check_plan", {"plan": plan})
            if not chk.get("valid"):
                return chk, None
            T.waiting = chk.get("reading")
            pre = self._results_so_far(T)
            return chk, pre + [self._wait(T, plan, chk, _reasons(T, pend is not None, []))]
        a = {**args, "plan": plan}
        if "question" not in a and any(t["name"] == name and "question" in t["parameters"].get("properties", {}) for t in _tools_of(self.kit)[0]):
            a["question"] = T.words[:2000]
        r = self.kit.call(name, a)
        if not _error_text(r) and r.get("result_id"):
            T.runs.append({"result_id": r["result_id"], "kind": "backtest" if name == "run_backtest" else "study", "json": plan, "headline": r.get("headline")})
        return r, None

    def _run_pending(self, T: Turn, pend: dict) -> dict:
        plan = pend["plan"]
        name = "run_backtest" if isinstance(plan, dict) and plan.get("kind") == "backtest" else "run_study"
        t0 = time.monotonic()
        self._progress(T.sid, f"running the waiting plan ({name})")
        r = self.kit.call(name, {"plan": plan, "question": T.words[:2000]})
        T.tool_calls += 1
        # the summary of a run reads only its status, headline and reading (or its error), none of which is under `unconfirmed`
        T.note(name, _summary(name, {}, r), not _error_text(r), time.monotonic() - t0)
        if not _error_text(r) and r.get("result_id"):
            T.runs.append({"result_id": r["result_id"], "kind": "backtest" if name == "run_backtest" else "study", "json": plan, "headline": r.get("headline")})
            self._resolve(int(pend["message_id"]), "run", r["result_id"])
            self._update(T.sid, pending=None)
        return r

    def _app_tool(self, T: Turn, name: str, args: dict) -> tuple[dict, list | None]:
        sid = T.sid
        if name == "run_waiting_plan":
            pend = self._pending(sid)
            if pend is None:
                return {"error": {"kind": "nothing_waiting", "message": "No plan is waiting. Write the plan and call run_study, run_backtest or propose_plan."}}, None
            return self._run_pending(T, pend), None
        if name == "propose_plan":
            plan = _plan_obj(args.get("plan"))
            if plan is None:
                return {"error": {"kind": "invalid_arguments", "message": "propose_plan needs `plan`."}}, None
            chk = self.kit.call("check_plan", {"plan": plan})
            if not chk.get("valid"):
                return chk, None
            uncertain = [str(x).strip() for x in (args.get("uncertain") or []) if str(x).strip()][:6] if isinstance(args.get("uncertain"), list) else []
            T.waiting = chk.get("reading")
            pre = self._results_so_far(T)
            return chk, pre + [self._wait(T, plan, chk, _reasons(T, self._pending(sid) is not None, uncertain))]
        if name == "ask_user":
            q = str(args.get("question") or "").strip()
            if not q:
                return {"error": {"kind": "invalid_arguments", "message": "ask_user needs `question`."}}, None
            opts = [str(o).strip() for o in (args.get("options") or []) if str(o).strip()][:6] if isinstance(args.get("options"), list) else []
            T.asked.append(q)
            pre = self._results_so_far(T)
            msg = self._say(sid, q, clarify=True, options=[{"label": o} for o in opts], trace=T.trace, usage=T.usage(), model=T.llm.name)
            self._remember(T)
            return {"ok": True}, pre + [msg]
        if name == "decline":
            reason, possible = str(args.get("reason") or "").strip(), str(args.get("possible") or "").strip()
            if not reason:
                return {"error": {"kind": "invalid_arguments", "message": "decline needs `reason`."}}, None
            text = self._checked_sentences(T, reason + ("" if reason.endswith(".") else ".") + (f" {possible}" if possible else ""))
            T.rewrite("decline", "declined: " + text[:200] if text else "declined")  # only the words the number check kept
            T.declined = text
            pre = self._results_so_far(T)
            shown = text or "This request cannot be calculated with the stored data and tools."
            extra = {}
            if T.invalid_plans and not T.runs:
                # a fact the reader needs to weigh the decline: it came after plans the model could not get right
                n = T.invalid_plans
                shown += (f" (Before declining, the model wrote {n} plan{'s' if n != 1 else ''} that could not be used as written. A decline after that can be the "
                          "model's own difficulty and not a limit of what can be calculated here.)")
                extra["invalid_plans"] = n
            msg = self._say(sid, shown, declined=True, trace=T.trace, usage=T.usage(), model=T.llm.name, **extra)
            self._remember(T)
            return {"ok": True}, pre + [msg]
        # finish
        ids = args.get("result_ids")
        ids = [str(x) for x in ids] if isinstance(ids, list) else ([str(ids)] if isinstance(ids, str) else [])
        known = {r["result_id"] for r in T.runs} | {p.get("result_id") for m in (self._state(sid).get("tools_memory") or []) for p in m.get("plans") or []}
        ids = [x for x in dict.fromkeys(ids) if x in known] or [r["result_id"] for r in T.runs]
        if not ids:
            return {"error": {"kind": "invalid_arguments", "message": "finish needs the result_id of a result run in this notebook. Run the plan first, or reply in plain words."}}, None
        T.rewrite("finish", "finished with result " + ", ".join(ids[:4]))  # the results the answer rests on, not an id the model made up
        fups = args.get("followups") if isinstance(args.get("followups"), list) else []
        msg = self._result(T, ids, str(args.get("explanation") or "").strip() or None, fups, model=T.llm.name)
        self._remember(T)
        return {"ok": True}, [msg]

    def _results_so_far(self, T: Turn) -> list[dict]:
        """A plan that was run this turn is shown even when the turn ends otherwise (a question, a decline, a new waiting plan)."""
        if not T.runs:
            return []
        return [self._result(T, [r["result_id"] for r in T.runs], None, [], model=T.llm.name if T.llm else "none")]

    def _ended(self, T: Turn, reply) -> list[dict]:
        """The model stopped without calling one of the notebook's tools."""
        if T.runs:
            T.note("finish", "the model stopped without finish: the answer was written from the results alone", True)
            msg = self._result(T, [r["result_id"] for r in T.runs], None, [], model=T.llm.name)
            self._remember(T)
            return [msg]
        text = (reply.text or "").strip()
        if reply.stop == "refusal":
            return self._stop(T, "The model declined to answer this message.")
        if not text:
            return self._stop(T, "The model's reply was cut off before it said anything." if reply.stop == "length" else "The model returned an empty reply.")
        bad = unsupported(text, T.sayable)
        if bad:
            T.note("number_check", f"the reply stated {T.dropped(bad)}", False)
            said = "as a confirmed figure" if T.withheld else f"({', '.join(bad[:5])})"
            return self._stop(T, f"The model's reply stated figures that no tool returned {said}, so it is not shown. Nothing was calculated for this message.")
        T.reply = text
        msg = self._say(T.sid, text, trace=T.trace, usage=T.usage(), model=T.llm.name)
        self._remember(T)
        return [msg]

    def _stop(self, T: Turn, why: str, then: str = "Ask again, perhaps in other words.") -> list[dict]:
        """End the turn with an error message (and the results that were calculated before it, which are real)."""
        pre = self._results_so_far(T)
        tail = " Nothing was guessed." if not T.runs else " The result above was calculated before that and stands as shown."
        msg = self._say(T.sid, why + tail + " " + then, "error", trace=T.trace, usage=T.usage(), model=getattr(T.llm, "name", "none"))
        self._remember(T)
        return pre + [msg]

    def _checked_sentences(self, T: Turn, text: str) -> str:
        """A decline keeps only the sentences whose numbers a tool returned or the user wrote."""
        keep = []
        for s in re.split(r"(?<=[.!?])\s+", text.strip()):
            bad = unsupported(s, T.sayable)
            if bad:
                T.note("number_check", f"a sentence of the decline was dropped: it stated {T.dropped(bad)}", False)
            else:
                keep.append(s)
        return " ".join(keep).strip()

    # ------------------------------------------------------------------ messages
    def _resolve(self, mid: int, how: str, result_id: str | None = None) -> None:
        m = db.get_message(mid)
        if m is None or not isinstance(m.get("content"), dict):
            return
        c = dict(m["content"])
        c["plan"] = {**(c.get("plan") or {}), "waiting": False, "resolved": how, **({"result_id": result_id} if result_id else {})}
        db.update_message(mid, c)

    def _wait(self, T: Turn, plan, chk: dict, reasons: list[str], source: str | None = None) -> dict:
        sid = T.sid
        pend = self._pending(sid)
        before = T.previous_parts
        if before is None and pend is not None:
            before = pend.get("parts")
        if before is None:
            last = next((p for m in reversed(self._state(sid).get("tools_memory") or []) for p in reversed(m.get("plans") or [])), None)
            if last is not None:
                prev = self.kit.call("check_plan", {"plan": last.get("json")})
                before = prev.get("parts") if prev.get("valid") else None
        parts = list(chk.get("parts") or [])
        was = {(p.get("path"), p.get("text")) for p in before or []}
        changed = [p.get("path") for p in parts if (p.get("path"), p.get("text")) not in was] if before is not None else []
        block = {"waiting": True, "kind": chk.get("kind") or (plan.get("kind") if isinstance(plan, dict) else None), "reading": chk.get("reading"), "parts": parts,
                 "assumptions": list(chk.get("assumptions") or []), "conventions": list(chk.get("conventions") or []), "json": plan, "changed": changed}
        if source:
            block["source"] = source
        extra = {"trace": T.trace, "usage": T.usage(), "model": T.llm.name} if T.llm is not None else {}
        msg = db.add_message(sid, "assistant", "text", {"engine": ENGINE, "text": WAITING_TEXT, "reading": chk.get("reading"), "reading_parts": parts, "plan": block,
                                                        "confirm": {"reasons": reasons}, **extra})
        if pend is not None:
            self._resolve(int(pend["message_id"]), "replaced")
        self._update(sid, pending={"kind": "tools_plan", "plan": plan, "reasons": reasons, "message_id": msg["id"], "parts": parts, "reading": chk.get("reading")})
        if T.llm is not None:
            self._remember(T)
        return msg

    def _record(self, rid: str, T: Turn) -> dict | None:
        r = self.kit.call("get_result", {"result_id": rid})
        if _error_text(r):
            return None
        T.allow(r)
        return r

    def _plan_block(self, rec: dict) -> dict:
        parts, conv = rec.get("parts"), rec.get("conventions")
        assumptions = rec.get("assumptions")
        if parts is None or conv is None:
            chk = self.kit.call("check_plan", {"plan": rec.get("plan")})
            if chk.get("valid"):
                parts, conv = chk.get("parts"), chk.get("conventions")
                assumptions = assumptions if assumptions is not None else chk.get("assumptions")
        return {"result_id": rec.get("result_id"), "kind": rec.get("kind"), "status": rec.get("status"), "reading": rec.get("reading"), "parts": list(parts or []),
                "assumptions": list(assumptions or []), "conventions": list(conv or []), "json": rec.get("plan")}

    def _chart(self, rec: dict) -> dict | None:
        if rec.get("status") == "withheld":
            return None
        c = self.kit.call("chart_data", {"result_id": rec.get("result_id")})
        if _error_text(c) or not isinstance(c, dict) or c.get("chart") in (None, "none"):
            return None
        return c

    def _result(self, T: Turn, ids: list[str], explanation: str | None, followups: list, model: str) -> dict:
        recs = [r for r in (self._record(i, T) for i in ids) if r is not None]
        if not recs:
            return self._say(T.sid, "The result could not be read back from the store of results, so it cannot be shown.", "error", trace=T.trace)
        charts = {r.get("result_id"): self._chart(r) for r in recs}
        shown = [r for r in recs if r.get("status") != "withheld"]
        withheld = not shown
        heads = [str(r.get("headline") or "") for r in recs]
        headline = " ".join(h for h in heads if h) or "No figure."
        happened: list[str] = []
        numbers: list[dict] = []
        for r in recs:
            if r.get("status") == "withheld":
                happened += _withheld_happened(r)
            elif r.get("kind") == "backtest":
                happened += _backtest_happened(r)
            else:
                happened += _study_happened(r, str((charts.get(r.get("result_id")) or {}).get("unit") or ""))
        per = max(1, MAX_NUMBERS // max(1, len(shown)))
        # one name per result, used by its figures and by its own check, so that the two can be matched
        syms = [str((r.get("plan") or {}).get("symbol") or "") for r in recs]
        names = syms if len(set(syms)) == len(syms) and all(syms) else [f"Result {i}" for i in range(1, len(recs) + 1)]
        tags = [t for r, t in zip(recs, names) if r.get("status") != "withheld"]
        for r, tag in zip(shown, tags):
            nums = _backtest_numbers(r) if r.get("kind") == "backtest" else _all_study_numbers(r, charts.get(r.get("result_id")))
            if len(recs) > 1:  # named whenever the answer rests on several results, a withheld one included
                nums = [{**n, "label": f"{tag}: {n['label']}"} for n in nums[:per]]
            numbers += nums
        matters = None
        if explanation:
            bad = unsupported(explanation, T.sayable)
            if bad:
                T.note("number_check", f"the explanation was dropped: it stated {T.dropped(bad)}", False)
            else:
                matters = explanation[:1500]
        fups = []
        for f in followups[:4]:
            text = str((f.get("text") if isinstance(f, dict) else f) or "").strip()
            if not text:
                continue
            # V11, after the evaluation: a suggestion's text is read next to a withheld result as it is everywhere else. The
            # model is not given the values of a withheld result (for_the_model), so a number in it is the user's next request
            why = str(f.get("why") or "").strip() if isinstance(f, dict) else ""
            if why and unsupported(why, T.sayable):
                why = ""
            fups.append({"text": text[:300], "why": why[:300]})
        check = _answer_check([_check(r) for r in recs], names)
        limits: list[str] = []
        for r in recs:
            ns = [str(n) for n in r.get("notes") or [] if str(n).strip()]
            if r.get("status") == "withheld":  # a note with a number in it may state a figure of the withheld result
                ns = [n for n in ns if not re.search(r"\d", n)]
            limits += [n for n in ns if n not in limits]
        first_chart = next((charts.get(r.get("result_id")) for r in shown if charts.get(r.get("result_id"))), None)
        viz = {**first_chart, "kind": "plan_chart", "result_id": first_chart.get("result_id") or shown[0].get("result_id")} if first_chart else None
        answer = {"kind": "plan", "headline": headline, "happened": happened[:4] if len(recs) == 1 else happened[:6], "matters": matters, "numbers": [] if withheld else numbers[:MAX_NUMBERS],
                  "viz": viz, "check": check, "limits": limits[:8], "followups": fups, "withheld": withheld}
        unconfirmed = [(f"{t}: " if len(recs) > 1 else "") + x for r, t in zip(recs, names) if r.get("status") == "withheld" for x in _withheld_technical(r)]
        if unconfirmed:  # shown under Technical details only, said there to be the values of a withheld result and not an answer
            answer["unconfirmed"] = unconfirmed
        plans = [self._plan_block(r) for r in recs]
        content = {"engine": ENGINE, "text": headline, "answer": answer, "plan": {**plans[0], "status": plans[0].get("status") or "confirmed"}, "trace": T.trace,
                   "model": model, "usage": T.usage()}
        if len(plans) > 1:
            content["plans"] = plans
        return db.add_message(T.sid, "assistant", "result", content)
