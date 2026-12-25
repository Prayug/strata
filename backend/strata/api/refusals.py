"""What a page says when a plan is refused.

The check of a plan speaks to the research assistant: it names the fields of the plan, shows what to write in them and tells the assistant
what to ask its user. A person at a page has boxes with names of their own and needs none of that. So a page gets the same reason in a
sentence of its own, made here and nowhere else (`page`, used by the routes in plan_api); the assistant's tools keep their own words.

A refusal that has no sentence here loses what only an assistant can use (`plain`); one of which nothing is left then says that the values
do not fit together. Nothing is made up: the reason is always the one the check gave.
"""
from __future__ import annotations

import re
from typing import Callable

from strata.futures.sessions import _CITY as CITY
from strata.plan.insight import day_words as day

UNSAID = "This cannot be calculated with these values together. Change one of them, or undo the changes."
_TIME = r"(\d\d:\d\d)"
_DATE = r"(\d{4}-\d\d-\d\d)"


def _list(xs) -> str:
    xs = [str(x) for x in xs]
    return xs[0] if len(xs) == 1 else f"{', '.join(xs[:-1])} and {xs[-1]}"


def _outside(m: re.Match) -> str:
    hh, mm = (int(x) for x in m[1].split(":"))
    east = (hh + 3) * 60 + mm
    pacific = f" If you meant Pacific time, write {east // 60:02d}:{mm:02d}." if hh * 60 + mm < 570 < east <= 960 else ""
    return f"{m[1]} New York time is outside the trading day, which runs from 09:30 to 16:00 New York time. Prices before and after it are not stored.{pacific}"


def _cities(text: str) -> str:
    """"America/Los_Angeles" is the program's name for a zone; the page names its city."""
    return re.sub(r"\b(?:America|Europe|Asia|Australia)/(\w+)", lambda m: CITY.get(m[0], m[1].replace("_", " ")), text)


def _unknown(m: re.Match) -> str:
    what, when = m[1][:1].upper() + m[1][1:], m[2]
    ahead = re.match(r"This looks (\d+) sessions? ahead, which$", what)
    if ahead:
        return "A condition for entering looks at a later day. It can use only what is known when the trade is entered."
    return f"{what} is not known yet when the trade is entered at {when}. Enter later, or use an earlier price."


def _not_after(m: re.Match) -> str:
    return (f"The trade would be closed at {m[1]}, " + ("the moment it is entered." if m[1] == m[2] else f"before it is entered at {m[2]}.")
            + " Close it later, or enter it earlier.")


def _spaced(name: str) -> str:
    return name.replace("_", " ")


def _root(contract: str) -> str:
    """"NQZ2026" is a contract of NQ: the forms speak of NQ."""
    m = re.match(r"([A-Z0-9]{1,3})[FGHJKMNQUVXZ]\d{4}$", contract)
    return m[1] if m else contract


def _number(low: str, strict: bool) -> str:
    return f"Write a number above {low}." if strict else f"Write {low} or more."


# what the check says → what the page says; the first that fits counts
SAID: list[tuple[str, Callable[[re.Match], str]]] = [
    (rf"^{_TIME} New York time is outside the regular session", _outside),
    (rf"^{_TIME} in (\S+) is {_TIME} New York time, outside the regular session",
     lambda m: f"{m[1]} {m[2]} time is {m[3]} New York time, which is outside the trading day. It runs from 09:30 to 16:00 New York time."),
    (rf"^{_TIME} (\S+/\S+) is not on the (\d+)-minute bar grid", lambda m: f"{m[1]} {m[2]} time falls inside one of the {m[3]}-minute bars. Write a whole number of bars after the hour, or use shorter bars."),
    (r"^(.+?) (?:is|are) not known yet at (?:the entry at )?(.+?): ", _unknown),
    (r"^a least slippage only counts beside a percentage", lambda m: "The least slippage only counts beside a slippage in percent. Write that too, or leave this empty."),
    (rf"^the entry at (.+?) cannot be filled: no option has a recorded price at 09:30", lambda m: "At 09:30 no option has traded yet, so no trade can be entered then. The first minute with prices is 09:31."),
    (rf"^the exit at (.+?) cannot be filled: no option has a recorded price at 09:30", lambda m: "At 09:30 no option has traded yet, so no trade can be closed then. The first minute with prices is 09:31."),
    (rf"^the position is closed at {_TIME} on the entry day, which is not after the entry at {_TIME}", _not_after),
    (rf"^leg .+? expires on the entry day, and the position is opened at (.+?), when that option has already expired",
     lambda m: f"The option expires the same day and has already expired at {m[1]}. Enter earlier, or choose a later expiration."),
    (r"^leg .+? expires at most (\d+) days? after the entry, before the position is closed (\d+) sessions? later",
     lambda m: f"The option expires before the trade would be closed, {m[2]} trading day{'' if m[2] == '1' else 's'} after it is entered. Choose a later expiration, or close it sooner."),
    (r"^A clock time is written", lambda m: "Write the time in hours and minutes, such as 09:45 or 15:30."),
    (r"^(\S+) is not stored\. The stored instruments are (.+?)\. ", lambda m: f"No prices of {m[1]} are stored on this Mac. Stored are {_list(m[2].split(', '))}."),
    (r"^No recorded intraday option trades are stored for (\S+) \(", lambda m: f"No option prices of {m[1]} are stored on this Mac, so a trade in its options cannot be tested. The Data page lists the option prices there are."),
    (rf"^No recorded intraday option trades are stored for (\S+) for the expirations the plan asks for, on any session from {_DATE} to {_DATE}",
     lambda m: f"No option prices of {m[1]} with this expiration are stored for any trading day from {day(m[2])} to {day(m[3])}. The Data page lists the option prices there are."),
    (rf"^The recorded intraday option trades for (\S+) are stored from {_DATE} to {_DATE}; the plan's period",
     lambda m: f"Option prices of {m[1]} are stored from {day(m[2])} to {day(m[3])}, and none of the chosen days are among them. Choose days inside those dates."),
    (rf"^The stored (\S+) history ends on {_DATE}", lambda m: f"The stored prices of {m[1]} end on {day(m[2])}, before the first day chosen."),
    (rf"^The stored (\S+) history begins on {_DATE}", lambda m: f"The stored prices of {m[1]} begin on {day(m[2])}, after the last day chosen."),
    (rf"^This plan looks inside the trading day, and one-minute bars are stored from {_DATE}",
     lambda m: f"Prices by the minute are stored from {day(m[1])}, after the last day chosen."),
    (rf"^[Tt]he period ends \({_DATE}\) before it starts \({_DATE}\)", lambda m: f"The last day, {day(m[1])}, is before the first, {day(m[2])}."),
    (r"^(?:in position .+?, )?every leg is bought, and a bought position can lose at most what it cost",
     lambda m: "A bought option can lose at most what it cost, so a stop at more than 100% is never reached. Write a smaller percentage, or leave the stop empty."),
    (r"^two positions can be open at once", lambda m: "Two trades can be open at the same time here. Say how many may be open together."),
    (r"the target is above the price paid: `multiple` ([\d.]+) would", lambda m: f"A bought option takes its profit above what was paid, and {m[1]} times that is not above it. Write more than 1."),
    (r"the stop is below the price paid: `multiple` ([\d.]+) would", lambda m: f"A bought option is stopped below what was paid, and {m[1]} times that is not below it. Write less than 1."),
    (r"the target buys it back below the credit: `multiple` ([\d.]+) would", lambda m: f"A sold option takes its profit below what was received, and {m[1]} times that is not below it. Write less than 1."),
    (r"the stop buys it back above the credit: `multiple` ([\d.]+) would", lambda m: f"A sold option is stopped above what was received, and {m[1]} times that is not above it. Write more than 1."),
    (r"^(\S+) is not a futures root Strata knows; the known roots are (.+?) \(", lambda m: f"Strata does not know a futures contract called {m[1]}. It knows {_list(m[2].split(', '))}."),
    (r"^(\S+) is not a future; ", lambda m: f"{m[1]} is not a futures contract."),
    (rf"^(\S+) at this bar size is stored from {_DATE} to {_DATE} \(trade dates\)[;,]? (?:and )?the period asked has no bars",
     lambda m: f"The stored prices of {_root(m[1])} run from {day(m[2])} to {day(m[3])}, and none of the chosen days are among them. Choose days inside those dates."),
    (rf"^(\S+) is stored from {_DATE} to {_DATE} \(trade dates\), and the period asked has no bars of it",
     lambda m: f"The stored prices of {_root(m[1])} run from {day(m[2])} to {day(m[3])}, and none of the chosen days are among them. Choose days inside those dates."),
    (r"^(\d+) is not a bar size futures plans run on: the bar sizes are (.+?);", lambda m: f"Bars of {m[1]} minutes are not possible. They can be {m[2]} minutes long."),
    (r"^each move is a positive number of points", lambda m: "Write a number above 0."),
    (r"(?:^|: )[Ii]nput should be greater than or equal to (-?\d+(?:\.\d+)?)", lambda m: _number(m[1], False)),
    (r"(?:^|: )[Ii]nput should be greater than (-?\d+(?:\.\d+)?)", lambda m: _number(m[1], True)),
    (r"(?:^|: )[Ii]nput should be less than or equal to (-?\d+(?:\.\d+)?)", lambda m: f"Write {m[1]} or less."),
    (r"(?:^|: )[Ii]nput should be less than (-?\d+(?:\.\d+)?)", lambda m: f"Write a number below {m[1]}."),
    (r"(?:^|: )[Ii]nput should be a valid integer", lambda m: "Write a whole number."),
    (r"(?:^|: )[Ii]nput should be a (?:valid )?(?:finite )?number", lambda m: "Write a number."),
    (r"(?:^|: )[Ii]nput should be a valid date", lambda m: "Choose a day."),
    (r"^(.+?): input should be ", lambda m: f"{m[1]} cannot be read here."),
    (r"^Input should be ", lambda m: "What is written here cannot be read."),
    (r"^(The entry at .+?) leaves no bar before (.+?)\. ", lambda m: f"{m[1]} leaves no time before the end at {m[2]}. Enter earlier, or close later."),
    # a plan edited as text
    (r"^`(\w+)` is required here", lambda m: f"Something the plan needs is missing from its text: {_spaced(m[1])}."),
    (r"^`(\w+)` is not a field here", lambda m: f"The text of the plan has something in it that a plan has no place for: {_spaced(m[1])}."),
    (r"^'?([^']+?)'? is not a type of ", lambda m: f"The text of the plan names something that cannot be calculated: {_spaced(m[1])}."),
    (r"^`?plan`? must be a JSON object", lambda m: "The text of the plan does not read. Undo the changes, or correct the text."),
]
# what only the assistant can use: a sentence that tells it what to do, and a bracket that shows what to write
TO_ASSISTANT = re.compile(r"(?i)\b(?:tell|ask) the user\b|the user\b|describe_data|plan_guide|list_research|get_trades|`assumptions`|on the command line|the guide's rule|\bthe conversation\b|do not guess|calling again")
CODE = re.compile(r"\s*\((?=[^()]*[`{}\"])[^()]*(?:\([^()]*\)[^()]*)*\)")
LEFT = re.compile(r"[`{}\[\]]|\w_\w|\"\w+\":")


def plain(message: str) -> str:
    """A reason without what is meant for the assistant only."""
    text = CODE.sub("", re.sub(r"\s+", " ", str(message))).strip()
    keep = []
    for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", text):
        parts = [p for p in re.split(r"(?<=[^\d]): |; ", sentence)]
        cut = next((i for i, p in enumerate(parts) if TO_ASSISTANT.search(p) or LEFT.search(p)), None)
        if cut == 0:
            continue
        said = sentence if cut is None else "; ".join(parts[:cut]).rstrip(" .,")
        keep.append(said if cut is None else f"{said}{')' * (said.count('(') - said.count(')'))}.")
    out = " ".join(keep).strip()
    if not out:
        return UNSAID
    return out[:1].upper() + out[1:] + ("" if out[-1] in ".!?" else ".")


def words(message: str) -> str:
    """The sentence for the page."""
    for pattern, say in SAID:
        m = re.search(pattern, str(message))
        if m:
            return _cities(say(m))
    return _cities(plain(message))


def page(out: dict) -> dict:
    """A tool's answer with its refusals in the page's words: each reason once, at the first place it was found."""
    if not isinstance(out, dict):
        return out
    err = out.get("error")
    if isinstance(err, dict):
        return {**out, "error": _said(err)}
    if out.get("valid") is False:
        return _said(out)
    if isinstance(out.get("results"), list):
        return {**out, "results": [{**r, "error": _said(r["error"])} if isinstance(r, dict) and isinstance(r.get("error"), dict) else r for r in out["results"]]}
    return out


def _said(x: dict) -> dict:
    seen: dict[str, dict] = {}
    for p in x.get("problems") or []:
        if isinstance(p, dict):
            said = words(p.get("message") or "")
            seen.setdefault(said, {**p, "message": said})
    message = "This cannot be calculated as it is." if seen else words(x.get("message") or "")
    return {**x, "message": message, "problems": list(seen.values()), "hint": None}
