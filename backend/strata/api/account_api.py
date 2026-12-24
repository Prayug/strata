"""V13: routes for the account pages (/account): would a stored backtest's trades have survived a set of account rules?

Every figure comes from strata.account, through the same functions the assistant's tools call (strata.account.tools), so the
page and the assistant can never disagree. The rules are read by the rules module's own validation (strata.account.rules); its
refusals are returned in its words, as one sentence in `detail` (HTTP 422). Nothing here places, routes or prepares an order.

Rule sets the user saves are kept under the data folder, in account/rule_sets.json, under the user's own names. No firm's name
or rules are built in: the few examples offered are labelled examples with round numbers, to be edited into the account's own.
A rule sets file that exists but cannot be read is never written over: the list names it, and saving or deleting is refused.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import threading
from collections import Counter
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

router = APIRouter(prefix="/api/account")

_LOCK = threading.Lock()
NAME = re.compile(r"^[^\x00-\x1f/\\]{1,80}$")

# Labelled examples: round numbers to start from, not any firm's terms. `example: true` travels with each so the page says so.
EXAMPLES: list[dict] = [
    {"name": "Example: 50K evaluation, end-of-day trailing", "example": True,
     "rules": {"starting_balance": 50000, "profit_target": 3000, "drawdown": {"kind": "trailing_end_of_day", "amount": 2000},
               "min_trading_days": 5, "source": "Strata example (not any firm's terms): replace with your account's own numbers"}},
    {"name": "Example: 50K evaluation, intraday trailing with a daily limit", "example": True,
     "rules": {"starting_balance": 50000, "profit_target": 3000, "drawdown": {"kind": "trailing_intraday", "amount": 2500},
               "daily_loss_limit": {"amount": 1000, "on_breach": "stop_for_day"},
               "source": "Strata example (not any firm's terms): replace with your account's own numbers"}},
    {"name": "Example: 100K evaluation, static drawdown and a consistency rule", "example": True,
     "rules": {"starting_balance": 100000, "profit_target": 6000, "drawdown": {"kind": "static", "amount": 3000},
               "consistency": {"max_day_percent": 50}, "min_trading_days": 5,
               "source": "Strata example (not any firm's terms): replace with your account's own numbers"}},
]


EXAMPLE_SOURCE = "Strata example (not any firm's terms): replace with your account's own numbers"


def _own(name: str, rules: dict | None) -> dict | None:
    """A saved rule set that began as an example no longer says it IS the example: its source names the user's rule set, and
    still says where it started, since its numbers may be the example's (users r1 #14, #30, #33, #34)."""
    if isinstance(rules, dict) and str(rules.get("source") or "").startswith("Strata example"):
        return {**rules, "source": f"your saved rule set \u201c{name}\u201d, started from a Strata example (not any firm's terms)"}
    return rules


def _toolkit():
    """A toolkit that only reads stored results (the account tools never run a backtest)."""
    from strata.config import get_settings
    from strata.plan.toolkit import Toolkit
    s = get_settings()
    return Toolkit(results=s.data_dir / "plan_results", runs_dir=s.results_dir)


def _refuse(e: Exception, status: int = 422) -> HTTPException:
    """A ToolError or RulesError as one plain sentence: each problem named by the field it is in, in the rules module's words."""
    problems = getattr(e, "problems", None) or []
    if problems:
        what = "The trades cannot be read" if str(getattr(e, "message", "")).startswith("The trades") else "The rules cannot be read"
        return HTTPException(status, f"{what}: " + "; ".join(f"{_where(p.get('path', ''))}: {_words(p.get('message', ''))}" for p in problems) + ".")
    return HTTPException(status, _no_tools(getattr(e, "message", None) or str(e)))


def _no_tools(message: str) -> str:
    """A refusal written for the assistant names the tool that says why; on the page the backtest's own page says it."""
    return message.replace("get_research says why.", "Its own page says why.")


def _words(message: str) -> str:
    # pydantic's words for a field the rules do not have; the rule is refused, never dropped
    return "not a rule Strata can simulate, so nothing was run" if message == "Extra inputs are not permitted" else message


def _where(path: str) -> str:
    """`rules.drawdown.amount` as "drawdown amount": the field as the page names it."""
    return str(path).removeprefix("rules.").removeprefix("rules").strip(".").replace(".", " ").replace("_", " ") or "the rules"


def _plain(text: str) -> str:
    """How much is known of a stored trade, in the page's words: the calculation says it for whoever reads its figures with their field names.
    Any other sentence of it is shown as it is."""
    from strata.account import tools as AT
    if text == AT.DETAIL_OF_STORED:
        return ("Of a stored options trade only the best and the worst moment while it was open are known, at prices in the middle of the bid and the offer and after "
                "the commission to open; not the way between them. A rule that looks at open profit or loss is therefore answered twice, once strictly and once kindly. "
                "A trade counts on the New York day it was closed. One held overnight spans two days: under a daily loss limit, or a drawdown that trails at the end of "
                "the day, an account that took one is not settled, because where its open loss stood at the close is not recorded.")
    if text == AT.DETAIL_OF_FUTURES:
        return ("Of a stored futures trade every bar is known: its worst, best and last open result, after costs. Where the stop and the target both lie inside one bar, "
                "the stop counts. Each trade counts on its futures trade date.")
    text = text.replace("The order of the best and worst unrealised values inside a bar (or, with mae/mfe only, inside a trade) is not known, and the two orders end differently.",
                        "Whether the best or the worst moment came first is not known: inside one bar, and for an options trade inside the whole trade. The two orders end differently.")
    m = re.match(r"(\d+) of the trades taken have no marks and no mae/mfe: ", text)
    if m:
        of = "Of one of the trades taken" if m[1] == "1" else f"Of {m[1]} of the trades taken"
        return (f"{of} only the result is stored, not how far {'it' if m[1] == '1' else 'they'} went for or against while open. The drawdown and the daily loss limit look at that, "
                f"so only the kind answer can be given: it counts {'the trade' if m[1] == '1' else 'each'} as if it never went beyond its own result.")
    return text


def _call(fn, *a, **k) -> dict:
    from strata.account.rules import RulesError
    from strata.plan.toolkit import ToolError
    try:
        return fn(*a, **k)
    except ToolError as e:
        if e.kind == "not_found":
            # the toolkit's own sentence names an assistant tool (`list_research`); on the page it says what to do instead (users r1 #29)
            raise HTTPException(404, "There is no stored backtest with that id: it may have been deleted, or the link is mistyped. "
                                     "Choose a backtest from the list, or open the Library to see what is stored.") from None
        raise _refuse(e, 422) from None
    except RulesError as e:
        raise _refuse(e) from None


# ----------------------------------------------------------------------------- rule sets
def _store() -> Path:
    from strata.config import get_settings
    return get_settings().data_dir / "account" / "rule_sets.json"


class Unreadable(Exception):
    """The saved rule sets file exists but cannot be read as rule sets (review 2 S2-1). It is never written over: one stray comma
    once made it read as "no rule sets", and the next save replaced the whole file with the one new set, losing every other."""

    def __init__(self, path: Path, why: str):
        super().__init__(f"{path}: {why}")
        self.path, self.why = path, why

    def words(self, what: str) -> str:
        return (f"{what}: the file of your saved rule sets, {self.path}, cannot be read ({self.why}). Writing to it would replace it and "
                "lose the rule sets in it, so it is left as it is. Repair the file, or move it out of the data folder to start a new one.")


def _load() -> dict[str, dict]:
    """The saved rule sets by name. A missing (or empty) file holds none; a file that exists but cannot be read raises Unreadable,
    so no caller can take it for an empty one and write the empty set over it."""
    p = _store()
    if not p.exists():
        return {}
    try:
        text = p.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise Unreadable(p, "it is not text") from None
    except OSError as e:
        raise Unreadable(p, f"it could not be opened: {e.strerror or e}") from None
    if not text.strip():
        return {}  # nothing in it to lose
    try:
        data = json.loads(text)
    except ValueError as e:
        where = f" at line {e.lineno}, column {e.colno}" if isinstance(e, json.JSONDecodeError) else ""
        raise Unreadable(p, f"it is not valid JSON{where}") from None
    if not isinstance(data, dict) or not all(isinstance(v, dict) for v in data.values()):
        raise Unreadable(p, "it does not hold rule sets by name")
    return data


def _save(sets: dict[str, dict]) -> None:
    p = _store()
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".rule_sets.", suffix=".tmp")
    with os.fdopen(fd, "w") as f:
        json.dump(sets, f, indent=1, sort_keys=True)
    os.replace(tmp, p)  # replaced whole: a reader never sees half a file


class RulesBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rules: dict[str, Any]


class SaveBody(RulesBody):
    replace: bool = False  # the owner said yes to replacing the rule set of this name


@router.get("/rule-sets")
def list_rule_sets() -> dict:
    """The user's saved rule sets (in name order) and the labelled examples. When the file cannot be read, `unreadable` says so and
    names it: the list is then empty because it could not be read, not because nothing is saved."""
    try:
        sets, unreadable = _load(), None
    except Unreadable as e:
        sets, unreadable = {}, e.words("Your saved rule sets are not listed, and saving or deleting one is refused")
    mine = [{"name": k, "example": False, "rules": _own(k, v.get("rules")), "saved": v.get("saved")} for k, v in sorted(sets.items(), key=lambda kv: kv[0].lower())]
    return {"saved": mine, "examples": EXAMPLES, "stored_in": "account/rule_sets.json in the data folder", "unreadable": unreadable}


@router.put("/rule-sets/{name}")
def save_rule_set(name: str, body: SaveBody) -> dict:
    """Save a rule set under the user's name for it. A name that is taken, whatever its capitals, is refused with 409 and {kind: "exists", name, saved}
    in `detail` until the request says `replace`: one click used to destroy a set checked against the firm's terms (V14 A7). The other 409, a file
    that cannot be read, has a sentence there."""
    from datetime import datetime, timezone

    from strata.account.rules import RulesError, parse_rules, reading
    name = name.strip()
    if not NAME.match(name):
        raise HTTPException(422, "A rule set's name is 1 to 80 characters, without slashes or control characters.")
    if name.lower().startswith("example:"):
        raise HTTPException(422, "Names starting with \"Example:\" are kept for the built-in examples: give your rule set a name of your own.")
    try:
        r = parse_rules(_own(name, body.rules))
    except RulesError as e:
        raise _refuse(e) from None
    clean = r.model_dump(mode="json", exclude_none=True)
    with _LOCK:
        try:
            sets = _load()
        except Unreadable as e:
            raise HTTPException(409, e.words("Nothing was saved")) from None
        taken = name if name in sets else next((k for k in sets if k.casefold() == name.casefold()), None)
        if taken is not None:
            if not body.replace:
                raise HTTPException(409, {"kind": "exists", "name": taken, "saved": sets[taken].get("saved")})
            del sets[taken]
        sets[name] = {"rules": clean, "saved": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        _save(sets)
    return {"name": name, "rules": clean, "reading": reading(r)}


@router.delete("/rule-sets/{name}")
def delete_rule_set(name: str) -> dict:
    with _LOCK:
        try:
            sets = _load()
        except Unreadable as e:
            raise HTTPException(409, e.words("Nothing was deleted")) from None
        if name not in sets:
            raise HTTPException(404, f"No saved rule set is called {name!r}.")
        del sets[name]
        _save(sets)
    return {"deleted": name}


@router.post("/check")
def check_rules(body: RulesBody) -> dict:
    """The rules read back in plain English, or every problem with them, in the rules module's own words."""
    from strata.account.rules import RulesError, parse_rules, reading
    try:
        r = parse_rules(body.rules)
    except RulesError as e:
        raise _refuse(e) from None
    return {"reading": reading(r), "rules": r.model_dump(mode="json", exclude_none=True)}


# ----------------------------------------------------------------------------- the historical pass rate
# The most a size multiplier may be. A stored backtest already holds its own contracts; a thousand times them is far beyond any
# account these rules describe, and beyond it the dollar figures stop being meaningful (users r1 #5: a size of 1,000,000).
MAX_SIZE = 1000.0
SIZE_RULE = f"must be a number more than 0 and at most {MAX_SIZE:,.0f} (it multiplies every trade's contracts; 1 keeps the backtest's own size)"


def _finite(v: Any) -> float | None:
    import math
    if isinstance(v, bool):
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _whole(v: Any, lo: int, hi: int) -> int | None:
    x = _finite(v)
    return int(x) if x is not None and x.is_integer() and lo <= x <= hi else None


def _rule_problems(rules: Any) -> list[str]:
    from strata.account.rules import RulesError, parse_rules
    try:
        parse_rules(rules)
    except RulesError as e:
        return [f"{_where(p.get('path', ''))}: {_words(p.get('message', ''))}" for p in e.problems]
    return []


def _check_inputs(rules: Any, numbers: list[tuple[str, Any, Any]], more: list[str] | None = None) -> None:
    """Every problem with the request at once, each named as the page names the field and saying what is allowed, before anything
    is calculated (users r1 #8, #15, #20: one error at a time, in validator words, or none at all for 1e400). `numbers` are
    (label, value, check) where check returns None for a value that is refused; `more` are problems already found."""
    problems = _rule_problems(rules) + (more or [])
    for label, value, check in numbers:
        if check(value) is None:
            problems.append(label)
    if problems:
        raise HTTPException(422, "Nothing was run. " + "; ".join(problems) + ".")


def _size_ok(v: Any) -> float | None:
    x = _finite(v)
    return x if x is not None and 0 < x <= MAX_SIZE else None


def _list_ok(v: Any, each) -> Any:
    if v is None:
        return True
    return True if isinstance(v, list) and len(v) <= 6 and all(each(x) is not None for x in v) else None


class PassRateBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    result_id: str = Field(min_length=1, max_length=64)
    rules: Any = None
    size: Any = 1.0
    commissions: Any = None
    sizes: Any = None
    compare_with: Any = None  # a second setting on the same starts, {"rules", "size"}, either left out when it stays the same

    def _second(self) -> list[str]:
        """What is wrong with the second setting, each problem saying that it is the second one's."""
        c = self.compare_with
        if c is None:
            return []
        if not isinstance(c, dict) or not c or set(c) - {"rules", "size"}:
            return ["what to compare with: give another rule set, another size, or both"]
        said = [f"the rules to compare with: {p}" for p in _rule_problems(c["rules"])] if "rules" in c else []
        return said + ([f"the size to compare with {SIZE_RULE}"] if "size" in c and _size_ok(c["size"]) is None else [])

    def second(self) -> dict | None:
        c = self.compare_with
        return c if c is None or "size" not in c else {**c, "size": float(c["size"])}

    def check(self) -> None:
        _check_inputs(self.rules, [
            (f"size {SIZE_RULE}", self.size, _size_ok),
            ("commissions to compare: at most 6 numbers of dollars, each from 0 to 1,000,000", self.commissions,
             lambda v: _list_ok(v, lambda x: (y := _finite(x)) is not None and 0 <= y <= 1_000_000 or None)),
            (f"sizes to compare: at most 6 numbers, each {SIZE_RULE}", self.sizes, lambda v: _list_ok(v, _size_ok)),
        ], self._second())


def _example_paths(rules: dict, trades: list[dict], size: float, data_end: str | None, starts: list[dict], all_failed_on: str | None = None) -> list[dict]:
    """Three accounts followed day by day, picked from the pass rate's own per-start outcomes (`starts`): a typical pass (the
    pass whose trading days are nearest the median), a typical failure (likewise) and the quickest failure. When every failure fell
    on one day (`all_failed_on`), the shortest-lived failure is only the latest start, not a quicker one (users r2 A4): it is named so."""
    from strata.account import tools as AT
    from strata.account.simulate import simulate
    if not starts:
        return []

    # examples are taken from the starts both readings agree on, when there are any: an example that is "not decided" shows little
    decided = [s for s in starts if s["decided"]]
    pool = lambda status: [s for s in decided if s["status"] == status] or [s for s in starts if s["status"] == status]

    def nearest_median(status: str) -> dict | None:
        group = pool(status)
        if not group:
            return None
        med = sorted(s["trading_days"] for s in group)[len(group) // 2]
        return min(group, key=lambda s: (abs(s["trading_days"] - med), s["start"]))

    picks = []
    quickest = "The quickest failure" if not all_failed_on else "The latest start that failed (every failure fell on the same day)"
    for label, s in (("A typical pass", nearest_median("passed")), ("A typical failure", nearest_median("failed")),
                     (quickest, min(pool("failed"), key=lambda s: (s["trading_days"], s["start"]), default=None))):
        if s is None or any(p["start_day"] == s["start"] for p in picks):
            continue
        sim = AT._guard(simulate, rules, trades, start_day=s["start"], size=size, data_end=data_end)
        picks.append({"label": label, "start_day": s["start"], "trading_days": s["trading_days"], "calendar_days": s["calendar_days"], "status": sim.get("status"), "rule": sim.get("rule"),
                      "decided": sim.get("decided"), "daily": sim.get("daily", []), "daily_is_of": sim.get("daily_is_of"),
                      "why_not_decided": sim.get("why_not_decided")})
    return picks


@router.post("/pass-rate")
def pass_rate(body: PassRateBody) -> dict:
    from strata.account import tools as AT
    from strata.account.passrate import pass_rate as compute
    body.check()  # every problem with the rules and the numbers, before any trade is read
    tk = _toolkit()
    trades, src = _call(AT._path_of, tk, None, body.result_id)
    # the same function the assistant's tool calls, asked also for every start's outcome, so the headline, the strip, the table by
    # year and the failure reasons are all read from ONE computation (users r1 #1: they once came from two and disagreed)
    size = float(body.size)
    data_end = src.get("data_end")
    out = {"input": {**src, "level_of_detail": _plain(src.get("level_of_detail") or "")}, **_call(AT._guard, compute, body.rules, trades, size=size, commissions=body.commissions, sizes=body.sizes, per_start=True, data_end=data_end,
                                 compare_with=body.second())}
    if out.get("status") == "no_trades":
        return out
    picks = _call(_example_paths, body.rules, trades, size, data_end, out["starts_by_day"], (out.get("failing_day_result") or {}).get("all_on_one_day"))
    out["example_accounts"] = picks
    rec = tk.results.load(body.result_id)
    from strata.plan import words as W
    out["backtest"] = {"result_id": body.result_id, "title": W.title(rec.get("plan")), "question": rec.get("question") or (rec.get("plan") or {}).get("question"),
                       "symbol": (rec.get("plan") or {}).get("symbol"), "status": rec.get("status"), "stale": src.get("stale")}
    return out


class OneBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    result_id: str = Field(min_length=1, max_length=64)
    rules: Any = None
    size: Any = 1.0
    start_day: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")


@router.post("/one")
def one_account(body: OneBody) -> dict:
    """One account opened on one start day and followed day by day: its closing balances, the level it may not fall to, the day and the rule that ended it,
    and the trades of the backtest it took on each day, with how many it did not take. The same simulation the pass rate counts, so a start's ending here is
    its ending in the list."""
    from strata.account import tools as AT
    from strata.account.rules import parse_rules
    from strata.account.simulate import simulate
    _check_inputs(body.rules, [(f"size {SIZE_RULE}", body.size, _size_ok)])
    trades, src = _call(AT._path_of, _toolkit(), None, body.result_id)
    which: list[list[int]] = []
    sim = _call(AT._guard, simulate, body.rules, trades, start_day=body.start_day, size=float(body.size), data_end=src.get("data_end"), which=which)
    if sim.get("status") == "no_trades":
        return sim
    of_day = Counter(str(t["trade_date"])[:10] for t in trades)
    # an account that is not settled ends differently under its two readings: the day-by-day record is the stricter one's when there is one
    end = sim if sim["decided"] else sim.get("conservative") or sim.get("optimistic") or {}
    r = parse_rules(body.rules)
    return {"start_day": sim["start_day"], "status": sim["status"], "decided": sim["decided"], "why_not_decided": [_plain(w) for w in sim["why_not_decided"]] if sim.get("why_not_decided") else sim.get("why_not_decided"),
            "ended": {k: end.get(k) for k in ("status", "rule", "day", "trading_days", "calendar_days", "trades_taken", "balance", "threshold", "closest_to_threshold",
                                              "daily_limit_stops", "trades_over_position_limit", "target_reached_but_not_counted", "ended_by_its_own_payout")},
            "starting_balance": r.starting_balance, "target_balance": None if r.profit_target is None else r.starting_balance + r.profit_target,
            "daily": [{**d, "trades": [n for n in (trades[k].get("source_trade") for k in took) if n is not None], "not_taken": of_day[d["day"]] - len(took)}
                      for d, took in zip(sim.get("daily") or [], which)],
            "daily_is_of": sim.get("daily_is_of"), "events": sim.get("events") or []}


# ----------------------------------------------------------------------------- Monte Carlo
class MonteCarloBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    result_id: str = Field(min_length=1, max_length=64)
    rules: Any = None
    method: str = "block_days"
    n_sims: Any = 2000
    horizon_days: Any = 250
    block_days: Any = 5
    size: Any = 1.0
    allow_iid_with_dependence: bool = False


@router.post("/monte-carlo")
def monte_carlo(body: MonteCarloBody) -> dict:
    """Resampled accounts from the backtest's own trades. The parametric method (made-up win rates) is the assistant's, not
    this page's: the page is about a stored backtest."""
    from strata.account import tools as AT
    if body.method not in ("block_days", "iid_trades"):
        raise HTTPException(422, "On this page the Monte Carlo view resamples the backtest's own history in blocks of days or as single trades.")
    _check_inputs(body.rules, [(f"size {SIZE_RULE}", body.size, _size_ok),
                               ("simulated accounts: a whole number from 100 to 20,000", body.n_sims, lambda v: _whole(v, 100, 20000)),
                               ("trading days followed: a whole number from 1 to 2,520 (ten years)", body.horizon_days, lambda v: _whole(v, 1, 2520)),
                               ("days in a block: a whole number from 1 to 250", body.block_days, lambda v: _whole(v, 1, 250))])
    return _call(AT.account_monte_carlo, _toolkit(), rules=body.rules, result_id=body.result_id, method=body.method, n_sims=int(float(body.n_sims)),
                 horizon_days=int(float(body.horizon_days)), block_days=int(float(body.block_days)), size=float(body.size), allow_iid_with_dependence=body.allow_iid_with_dependence)
