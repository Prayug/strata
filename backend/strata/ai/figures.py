"""The check of the figures written in an answer (V14; until then a part of claude_code.py).

An answer may only state figures that Strata calculated. This module reads the figures out of the answer's text, with the sign and the
unit its words give them ("a $7,747 profit" is +7,747 dollars, "44.4 percentage points" is no percentage), and looks for each among the
numbers of the results the conversation has seen. Those are kept PER RESULT, so that the page can say in which one a figure stands.

What it says is only this: the figure stands there, with that sign and that unit, to the precision written. It cannot know that it is
stated of the right thing, but where a result says of what it holds a number, a sentence that says it of something else is not confirmed:
of the other one of two opposites (the trades that won, the days that closed higher, the calls), of another year, of the costs or the
drawdown, of all when it is of one group, or as the result when it is only the end of its likely range or true of the days it is compared
with. "More than", "almost" and the like say on which side of a figure the number lies, and are taken at their word. What it did not look
at, or could not tell, because it does not know the words, it lists (`not_checked`), so that silence is not taken for a clean answer. It
informs the reader and never changes the answer.

RULE is kept with every turn that is checked: turns stored without it were checked by the rule before V14, those with 2 by the first of V14,
which took "more than" for "about" and a number without a sign for either."""
from __future__ import annotations

import bisect
import re
from collections import deque
from datetime import date
from typing import Any, Iterator, NamedTuple

RULE = 3
NUMBERS_PER_TURN = 50_000
SHOWN = 12  # figures named in each list of a check

# The kinds of number a result holds: `pct` percentages, `pts` points, `frac` fractions (0.41 for 41%), `stat` a study's statistics (in the unit
# of what was measured: a percentage, or not), `num` amounts and every other number, `bare` counts and ratios (never dollars), `withheld` the
# values of a withheld result (they failed a check and are no answer), `any` numbers of turns stored before kinds were kept (no sign)
KINDS = ("pct", "pts", "frac", "stat", "num", "bare", "withheld", "any")
_NAMES = frozenset({"result_id", "previous_result", "id", "ids", "batch", "seq", "session", "trade", "row", "index", "uses", "consulted", "seconds", "offset", "limit", "page",
                    "created", "engine_version"})  # JSON keys whose value names or times something: an id, the order of a trade, how long it took
_PCT_KEY = re.compile(r"percent|pct|(?:^|_)rate(?:_|$)", re.I)
_RANGE_KEY = re.compile(r"interval|_(?:percent|pct|rate|points|pnl)_(?:low|high|optimistic|pessimistic)$", re.I)
_PTS_KEY = re.compile(r"points", re.I)
_FRAC_KEY = re.compile(r"fraction|(?<!per_)share(?!s)|probability", re.I)
_STAT_KEY = re.compile(r"^(?:mean|median|std|min|max|low|high|p\d+|percentiles|mean_interval_95)$", re.I)
_BARE_KEY = re.compile(r"^(?:n|k|total|count|units|contracts|quantity|shares|minutes|days|sessions|trades|winners|losers|wins|hits|misses|selected)$|factor|ratio|_(?:days|sessions|trades|count|minutes)$|^p_|_p_value$|^t$|t_stat", re.I)
_CASH_KEY = re.compile(r"(?:^|_)(?:pnl|net|gross|profit|loss(?:es)?|wins?|losers?|winners?|costs?|commissions?|slippage|fees?|dollars|cash|premium|credit|debit|capital|equity|paid|trade)(?:_|$)", re.I)
_AMOUNT_KEY = re.compile(_CASH_KEY.pattern + r"|(?:^|_)(?:prices?|strikes?|spot|open|close|high|low|value|risk|average|mean|median|best|worst|start|bid|ask|mark|level|balance|difference|change|range)(?:_|$)", re.I)
# a positive number under such a name is money lost or paid (a drawdown of 22,273), and is kept as a loss; what a plan or a price list states (a commission
# of 0.70 a contract, a stop of 50) is a setting and is found with either sign
_SHARE_KEY = re.compile(r"rate|share|trades|days|winners|losers|times", re.I)
_LOSS_KEY = re.compile(r"loss|loser|drawdown|risk|(?<!before_)(?<!after_)(?<!without_)(?:cost|commission|slippage|fees)|premium|debit|paid", re.I)
_SETTING = re.compile(r"^(?:plan|costs|cost_grid|sizing|size|account|rules|instruments|limits|question|title|reading|assumptions|conventions|next|trigger_basis|stale_next)$|_per_(?!\d)|assumed", re.I)
_HOW_OFTEN = re.compile(r"\bhow often\b([^.;:]*?)(?:, compared\b|[.;:]|$)", re.I)
ROW_TOOLS = ("get_trades", "get_trade", "get_rows", "get_bars", "chart_data")  # single trades, days and bars: looked at for a sentence about one of them only
RESULT_ID = re.compile(r"^[0-9a-f]{12}$")


# ---- pairs of opposites. A share or a count is held for one of them; said of the other one it turns the answer round.
_PAIRS = (("won", "lost"), ("up", "down"), ("on", "back"), ("call", "put"), ("long", "short"), ("target", "stop"), ("high", "low"), ("broke", "held"),
          ("trades", "days"))
_OTHER = {a: b for pair in _PAIRS for a, b in (pair, pair[::-1])}
_OTHER["right"] = "lost"  # "it was right 80.6% of the time" is wrong of what lost; a study that knows no winners does not contradict it
_OUTCOME = frozenset({"won", "lost", "up", "down", "on", "back"})  # what came of it: never said of "210 days" in "102 of 210 days"
_GROUPS = (("call", "put"), ("long", "short"), ("target", "stop"), ("high", "low"))  # what a trade was, or what a break was of
_THAN_USUAL = r"(?!\s+(?:than\s+)?(?:(?:the|its|their|on)\s+)?(?:usual|average|normal|other|rest|ordinary|typical|overall|baseline|random|coin|break))"  # "below the usual 52.3%" compares
_NOT_RISEN = "".join(rf"(?<!{verb} )" for verb in ("gave", "give", "gives", "given", "giving", "coughed", "burned", "burnt", "used", "ate", "eats", "eaten", "chewed", "racked", "piled", "soaked", "took", "takes", "taken", "ended", "wound", "came", "comes",
                                                     "showed", "shows", "blew", "turned", "backed", "made", "make", "makes", "set", "add", "adds", "follow", "gap", "gaps", "gapped"))  # "gave up", "used up", "a gap up"
_ENDED = r"(?:end(?:ed|s)?|clos(?:ed|es?)|finish(?:ed|es)?|(?:was|were|is|are))\s+(?:in the\s+)?"
_SIDE = re.compile("|".join(f"(?P<{side}>{words})" for side, words in {
    "won": r"\b(?:won|wins?|winning|winners?|profitable|made money|(?:made|with) an? (?:\w+ )?(?:profit|gain|win)|(?:end(?:ed|s)?|clos(?:ed|es?)|finish(?:ed|es)?) in profit|pa(?:id|ys?) off|c[ao]mes? out ahead|(?-i:W))\b",
    "right": r"\b(?:was|were|is|are|been)\s+right\b",
    "lost": r"\b(?:lost|loses?|losing|losers?|unprofitable|(?<!stop )(?<!stop-)loss(?:es)?|c[ao]mes? out behind|(?-i:L))\b",
    "up": r"\b(?:higher|bounced?|bounces|rose|rises?|rising|above|gained|climbed|rall(?:y|ied)|advanced|recover(?:ed|s)?|jumped|surged|over(?=\s+(?:the|its)\s+(?:open|close|range|high|start|previous|prior|opening)\b)|stronger|strengthened|" + _NOT_RISEN + r"(?<!gap-)up(?! to\b| until\b| of\b)|" + _ENDED + r"green)\b" + _THAN_USUAL,
    "down": r"\b(?:under(?=\s+(?:the|its)\s+(?:open|close|range|low|start|previous|prior|opening)\b)|beneath|lower|fell|falls?|fallen|falling|below|dropped|drops?|declined|declines?|slipped|slips|slid|sank|sagged|slumped|eased|tumbled|plunged|retreated|weaker|weakened|gave up|s(?:old|ells?) off|(?<!broken )(?<!break )(?<!breaks )(?<!written )(?<!wrote )(?<!narrowed )(?<!slowed )(?<!gap )(?<!gap-)(?<!gaps )(?<!gapped )down(?! by\b| to\b)|" + _ENDED + r"red)\b" + _THAN_USUAL,
    "on": r"\b(?:continu\w+|went on|go(?:es)? on|carr(?:ied|y|ies) on|follow(?:ed|s)? through|ke(?:eps?|pt) (?:going|running|moving)|r[au]ns? on|r[au]ns?(?=\s*(?:$|of the time|first|further))|extend(?:s|ed)?)\b", "back": r"\b(?:revers\w+|turn(?:ed|s)? (?:back|around|round)|came back|(?:snap(?:ped|s)?|pull(?:ed|s)?|fell) back|fail(?:s|ed|ing)?|fade[sd]?|fizzle[sd]?|flip(?:ped|s)|traps?)\b",
    "call": r"\bcalls?\b", "put": r"\bputs?\b",
    "long": r"\b(?:longs|long (?:trades?|entries|side|positions?|ones?)|(?:went|go(?:es|ing)?) long)\b", "short": r"\b(?:shorts|short (?:trades?|entries|side|positions?|ones?)|(?:went|go(?:es|ing)?|sold) short)\b",
    "target": r"\btargets?\b", "stop": r"\bstops?\b|\bstopped\b",
    **{x: rf"\b(?:the|its|this|that|each|every|range|session|day's|opening|overnight|morning)\s+{x}s?\b(?!\s+(?:share|rate|number|percentage|level|win|figure|proportion|cost)|-)|\b{x}s?\s+(?:first|breaks?|went|broke|came)\b|\b{x}[- ]vol\w*" for x in ("high", "low")},
    "broke": r"\b(?:broke|broken|breached|passed|crossed|pierced|t(?:ook|aken) out|we?nt through)\b(?!\s+even)", "held": r"\b(?:stay(?:ed|s)?|remain(?:ed|s)?|kept|held)\s+(?:\w+\s+)?(?:inside|within)\b|\b(?:ranges?|levels?|highs?|lows?)\s+(?:held|stood)\b|\bunbroken\b|\bintact\b"}.items()), re.I)
# "Long, the target came first on 30.0%": what a sentence begins with is said of all that follows
_LEAD = re.compile(r"^[\s*_#>-]*(?:(?:on|for|in|taken|going)\s+)?(?:the\s+)?(?:(?P<long>longs?)|(?P<short>shorts?)|(?P<call>calls?)|(?P<put>puts?)|(?P<high>highs?)|(?P<low>lows?))(?:\s+(?:side|trades|entries|only))?[\s*_]*[,:]", re.I)
_WON_NOUN = re.compile(r"\b(?:(?P<won>winners?|winning (?:trades?|days?)|(?:average|typical|mean|median|largest|biggest) win)|(?P<lost>losers?|losing (?:trades?|days?)|(?:average|typical|mean|median|largest|biggest) loss))\b", re.I)
_SIDE_KEY = {**dict.fromkeys(("won", "win", "wins", "winner", "winners", "winning"), "won"), **dict.fromkeys(("lost", "loser", "losers", "losing"), "lost"), **dict.fromkeys(("higher", "up", "above", "positive"), "up"),
             **dict.fromkeys(("lower", "down", "below", "negative"), "down"), "continuation": "on", "reversal": "back", "call": "call", "calls": "call", "put": "put", "puts": "put", "long": "long", "longs": "long", "short": "short",
             "shorts": "short", "target": "target", "targets": "target", "stop": "stop", "stops": "stop", "high": "high", "low": "low", "broken": "broke", "break": "broke"}
_THINGS = {"costs": r"(?:costs?|fees?)", "commissions": r"commissions?", "slippage": r"slippage", "drawdown": r"draw-?downs?"}  # said directly of an amount, these name it
_YEAR_SAID = re.compile(r"(?<![\d$.,/-])" + "".join(rf"(?<!{word} )" for word in ("since", "from", "until", "till", "to", "through", "between", "before", "after", "january", "february", "march", "april", "may", "june", "july",
                                                                           "august", "september", "october", "november", "december")) + r"((?:19|20)\d{2})\b(?!\s*[-–—/]\s*\d|\s+(?:to|through|until)\s|[.,]\d)", re.I)
_THING = re.compile("|".join(rf"\b(?P<{name}>{words})\b" for name, words in _THINGS.items()) , re.I)
_ASIDE_KEY = frozenset({"baseline", "comparison", "other", "others", "control", "benchmark", "intervals"})  # what the main figure is compared with, and how sure it is
_COUNT_KEY = {**dict.fromkeys(("trades", "winners", "losers", "entries", "exits"), "trades"), **dict.fromkeys(("sessions", "days", "dates"), "days"), "moments": "moments"}
_WHOLES = frozenset({"n", "of", "out_of", "total", "selected", "sessions", "moments", "dates", "trades", "in_period", "broken"})  # what a share is taken of


# ----------------------------------------------------------------------------- the numbers of the results
def new_pool() -> dict:
    """The numbers a check compares an answer with: by kind; the dates; `sides`, the shares and counts held for one of two opposites, the main
    one first; and the same again for each result (`by`) and for the single trades and days read of it (`rows`). What stands at the top
    belongs to no result (what data is stored, a comparison)."""
    return {**_one(), "by": {}, "rows": {}}


def _part(numbers: Any, into: dict) -> dict:
    for k in KINDS:
        into[k].extend(float(x) for x in numbers.get(k) or [] if isinstance(x, (int, float)) and not isinstance(x, bool))
    into["dates"].extend(str(d) for d in numbers.get("dates") or [])
    for side, held in (numbers.get("sides") or {}).items():
        for k, xs in held.items():
            into["sides"].setdefault(side, {}).setdefault(k, []).extend(float(x) for x in xs)
    return into


def _one() -> dict:
    return {**{k: [] for k in KINDS}, "dates": [], "sides": {}}


def merge_pools(*pools: Any) -> dict:
    """The numbers of several turns together; a result read in more than one keeps the place where it first stands. A turn stored before
    kinds were kept is a flat list of sizes."""
    out = new_pool()
    for p in pools:
        if isinstance(p, dict):
            _part(p, out)
            for where in ("by", "rows"):
                for rid, q in (p.get(where) or {}).items():
                    _part(q, out[where].setdefault(rid, _one()))
        elif isinstance(p, (list, tuple)):
            out["any"].extend(abs(float(x)) for x in p if isinstance(x, (int, float)) and not isinstance(x, bool))
    return out


def as_pool(numbers: Any) -> dict:
    return merge_pools(numbers)


def _parts(pool: dict) -> Iterator[dict]:
    yield from (pool, *(pool.get("by") or {}).values(), *(pool.get("rows") or {}).values())


def pool_size(pool: Any) -> int:
    return sum(len(p.get(k) or []) for p in _parts(as_pool(pool)) for k in KINDS)


def compact_pool(pool: dict, cap: int = NUMBERS_PER_TURN) -> dict:
    """A pool as it is stored with its turn: sorted, without repeats, at most `cap` numbers, the single trades cut first."""
    out, left = new_pool(), cap
    todo = [(pool, out)] + [(q, out[where].setdefault(rid, _one())) for where in ("by", "rows") for rid, q in (pool.get(where) or {}).items()]
    for q, to in todo:
        for k in KINDS:
            vals = sorted(set(q.get(k) or []))[:max(0, left)]
            to[k], left = vals, left - len(vals)
        to["dates"] = sorted(set(q.get("dates") or []))
        to["sides"] = {side: {k: list(dict.fromkeys(xs))[:500] for k, xs in held.items()} for side, held in (q.get("sides") or {}).items()}
    return out


def _kind(key: str, beside: str, whole: bool) -> str:
    """Of which kind a number is, by the name it stands under. The range of a figure ("interval_95") is in that figure's unit: its name says so
    ("average_pnl_interval_95"), or what stands beside it does. A whole number that no name of an amount stands over is a count."""
    if _RANGE_KEY.search(key) and not _PCT_KEY.search(key) and not _PTS_KEY.search(key) and not _STAT_KEY.match(key):
        return "num" if _CASH_KEY.search(key) else beside
    kind = ("pct" if _PCT_KEY.search(key) else "pts" if _PTS_KEY.search(key) else "frac" if _FRAC_KEY.search(key) else "stat" if _STAT_KEY.match(key) else "bare" if _BARE_KEY.search(key) else "num")
    return "bare" if kind == "num" and whole and not _AMOUNT_KEY.search(key) else kind


def _sides_of_key(key: str) -> frozenset:
    if key in ("both_percent", "neither_percent"):  # of the days on which the range was left at both ends, or at none
        return frozenset({"broke" if key[0] == "b" else "held"})
    key = re.sub(r"_(?:low|high)$", "", key) if _RANGE_KEY.search(key) else key  # the least a share can be, and not the share of the low
    return frozenset(side for word in re.findall(r"[a-z]+", key.lower().replace("break_even", "")) if (side := _SIDE_KEY.get(word)) or word in _ASIDE_KEY and (side := "aside"))


def _keep(to: dict, kind: str, v: float, sides: Any) -> None:
    kind, v = ("pct", 100.0 * v) if kind == "frac" else (kind, v)
    if "aside" in sides and kind == "pct":
        kind = "range"
    for side in set(sides) - {"aside"}:
        to["sides"].setdefault(side, {}).setdefault(kind, []).append(v)


def _counts(x: dict, deep: int = 2) -> Iterator[int]:
    """The counts that are parts of this group: its own, and those one or two names below it ("exits": {"stop": {"trades": 52}}), but none of what it is compared with."""
    for k, v in x.items():
        if isinstance(v, int) and not isinstance(v, bool) and v > 0 and str(k) not in _NAMES:
            yield v
        elif isinstance(v, dict) and deep and "aside" not in _sides_of_key(str(k)) and not any(name in v or f"other_{name}" in v for name in ("k", "n", "of")):
            yield from _counts(v, deep - 1)


def numbers_in(obj: Any, out: Any = None, cap: int = NUMBERS_PER_TURN, rows: bool = False) -> Any:
    """Every number of a tool's answer: its JSON numbers, and those written inside its strings (headlines, notes). Read breadth first, so that
    when a very long answer reaches the cap its figures and headline are already in.

    With a pool as `out`, each goes in by its kind, with its sign, and under the result it is of: what stands below a `result_id`, and the
    i-th of a comparison's lists for the i-th result compared. `rows`: the answer lists single trades or days. With a list, or none, the
    flat list of sizes (the form of turns stored before kinds were kept)."""
    if not isinstance(out, dict):
        flat = [] if out is None else out
        pool = numbers_in(obj, new_pool(), cap)
        flat.extend(abs(x) for p in _parts(pool) for k in KINDS for x in p[k])
        return list(dict.fromkeys(flat))[:cap] if out is None else flat
    pool, left = out, cap - pool_size(out)
    compared = [r.get("result_id") for r in obj.get("results") or [] if isinstance(r, dict)] if isinstance(obj, dict) and isinstance(obj.get("results"), list) and isinstance(obj.get("figures"), dict) else []

    def at(owner: str, single: bool) -> dict:
        return pool if not owner and not single else pool["rows" if single else "by"].setdefault(owner, _one())
    # value, its key, withheld, whose, a single trade or day, the opposites its names say, a setting, the unit of what stands beside it
    stack: deque = deque([(obj, "", False, "", False, frozenset(), False, "num")])
    in_points: set[str] = set()  # the results whose amounts are points
    seen: dict[tuple, tuple] = {}  # of each part and kind: the numbers that are the result itself, and those beside it (the ends of a likely range, the other days)

    def note(to: dict, kind: str, values: list[float], beside_it: bool) -> None:
        if kind != "withheld":
            seen.setdefault((id(to), kind), (to, set(), set()))[2 if beside_it else 1].update(values)
    while stack and left > 0:
        x, key, withheld, owner, single, sides, setting, beside = stack.popleft()
        if isinstance(x, bool) or x is None:
            continue
        if isinstance(x, (int, float)):
            if x != x or abs(x) == float("inf"):
                continue
            to, left, v = at(owner, single), left - 1, float(x)
            kind = "withheld" if withheld else _kind(key, beside, isinstance(x, int))
            lost = not withheld and kind != "bare" and bool(_LOSS_KEY.search(key))
            setting = setting or bool(_SETTING.search(key))
            lost = lost and not (kind == "pct" and _SHARE_KEY.search(key))
            if kind == "num" and owner in in_points and isinstance(x, float):
                kind = "pts"
            fell = kind in ("pts", "stat") and "down" in _sides_of_key(key)  # "mean_down_points": how far it fell, as a size
            vals = [v] if not (lost or fell) or v <= 0 else [v, -v] if setting or fell else [-v]
            to[kind].extend(vals)
            note(to, kind, vals, "aside" in sides or bool(_RANGE_KEY.search(key)))
            if not withheld and not single:
                said = {s for s in sides if not (s in _OUTCOME and (key in _WHOLES or setting))}
                _keep(to, "range" if _RANGE_KEY.search(key) else kind, abs(v), said | {_COUNT_KEY[w] for w in key.split("_")[-1:] if w in _COUNT_KEY and not setting} if kind == "bare" else said)
                if setting:
                    _keep(to, kind, v, ("set",))
                if kind in ("num", "pct") and not setting and (thing := _THING.search(key.replace("_", " "))) and not re.search(r"before|after|without", key):
                    _keep(to, kind, abs(v), (thing.lastgroup,))
                per = re.search(r"_per_(\d+)_", key)  # what 100 shares made
                if kind == "num" and not setting and (per or _CASH_KEY.search(key)):
                    _keep(to, kind, -v if lost and v > 0 else v, ("cash",))
                if per:
                    to["bare"].append(float(per[1]))
        elif isinstance(x, str):
            to, setting = at(owner, single), setting or bool(_SETTING.search(key))
            if not single and not withheld and not setting:
                to["sides"].setdefault("of", {}).setdefault("pct", []).extend(share for m in _K_OF_N.finditer(x) if (share := _share_of(m)) is not None)
            for f in read(x):
                left -= 1
                if f.unit == "date":
                    to["dates"].append(f.raw)
                    continue
                if withheld or f.unit == "year":
                    to["withheld" if withheld else "bare"].append(f.value)
                    continue
                kind, s = {"pct": "pct", "pts": "pts", "usd": "num"}.get(f.unit, "bare"), _said(x, f)
                # "after $2,431.04 of costs" is money lost; "at least 1% below" is not signed, and cannot contradict a sign
                out_of_it = not f.sign and f.unit == "usd" and _way(s, whole=False) < 0
                vals = [-f.value] if f.sign < 0 or out_of_it else [f.value, -f.value] if kind == "pct" and not f.sign and (setting or not _SHARE.match(x[f.at[1]:]) and not _sides(s, f)[0] & _OUTCOME) else [f.value]
                to[kind].extend(vals)
                ends = f.span[1] > f.at[1] or f.span[0] < f.at[0] and not f.bound
                note(to, kind, vals, ends or bool(_REST.search(f"{s.earlier} {s.before} {s.after}")))
                if setting and not single:
                    _keep(to, kind, f.value, ("set",))
                if not single:
                    aside = {"aside"} if _REST.search(f"{s.earlier} {s.before}") else set()
                    own = _sides(s, f)[0]
                    size = f.whole and not _OF_NUMBER.match(x[f.at[1]:])
                    said = {side for side in own | {y for y in sides if _OTHER.get(y) not in own and not (size and y in _OUTCOME)} | aside if not (setting and side in _OUTCOME | {"trades", "days"})}  # what was asked is not what came of it
                    _keep(to, "range" if ends else kind, f.value, said)
                    if f.unit == "usd" and not setting:
                        _keep(to, kind, to[kind][-1], ("cash",))
                    if kind in ("num", "pct") and not setting and (thing := _named_thing(s)):
                        _keep(to, kind, f.value, (thing,))
                    if not setting and (year := _year_said(x, f, s.titles)):
                        _keep(to, kind, f.value, (year,))
        elif isinstance(x, dict):
            whose = x["result_id"] if isinstance(x.get("result_id"), str) and RESULT_ID.match(x["result_id"]) else owner
            if whose and x.get("kind") == "study" and x.get("asset_class") == "future":
                in_points.add(whose)
            named = next((x[k] for k in ("label", "name", "group", "side") if isinstance(x.get(k), str)), "")
            sides = sides | {m.lastgroup for m in _SIDE.finditer(named)} if named and not single else sides
            sides = frozenset(s for s in sides if _OTHER.get(s) not in sides)  # a name that says both says neither
            # "how often the next session closes above its previous close": the way its days went, when it says one way only
            asked = _HOW_OFTEN.search(x["reading"]) if isinstance(x.get("reading"), str) and not single else None
            counted = {m.lastgroup for m in _SIDE.finditer(asked[1]) if m.lastgroup in ("up", "down", "on", "back")} if asked else set()
            counted = frozenset(c for c in counted if _OTHER[c] not in counted)
            unit = "pct" if any(_PCT_KEY.search(k) for k in x) else "stat" if any(_STAT_KEY.match(k) for k in x) else "num"
            if all(isinstance(x.get(k), int) for k in ("trades", "winners", "losers")) and x["trades"] and not withheld:
                for side, n in (("won", x["winners"]), ("lost", x["losers"])):  # "73% of the trades lost" beside a win rate of 27%
                    at(whose, single)["pct"].append(100.0 * n / x["trades"])
                    _keep(at(whose, single), "pct", 100.0 * n / x["trades"], sides | {side})
            if all(isinstance(x.get(k), int) for k in ("target_first", "stop_first")) and x["target_first"] + x["stop_first"] and not withheld:
                for side in ("target", "stop"):  # "the stop came first 70% of the time" beside 30% for the target
                    pct = 100.0 * x[f"{side}_first"] / (x["target_first"] + x["stop_first"])
                    at(whose, single)["pct"].append(pct)
                    _keep(at(whose, single), "pct", pct, sides | {side})
            if not withheld and not single and not setting:
                wholes = [y for k, y in x.items() if (re.sub(r"^.*_(?=n$)", "", str(k)) in _WHOLES or k in ("entries", "decided")) and isinstance(y, int) and y > 0]
                pairs = {100.0 * k / n for k in (_counts(x) if wholes else ()) for n in wholes if k < n}
                if pairs:
                    at(whose, single)["sides"].setdefault("of", {}).setdefault("pct", []).extend(pairs)
            for k, v in sorted(x.items(), key=lambda kv: str(kv[0]) not in ("all", "total", "overall")):
                k = str(k)
                if k in _NAMES and not isinstance(v, (dict, list)):
                    continue
                if x is obj and k == "figures" and compared:
                    for name, vals in v.items():
                        each = isinstance(vals, list) and len(vals) == len(compared)
                        stack.extend((y, str(name), withheld, str(compared[i]) if each else owner, False, _sides_of_key(str(name)), False, "num") for i, y in enumerate(vals if each else [vals]))
                    continue
                if counted and k == "figures" and isinstance(v, dict) and isinstance(v.get("measure"), dict):
                    stack.append((v["measure"], "measure", withheld, whose, single, sides | counted, setting, unit))
                    v = {name: y for name, y in v.items() if name != "measure"}
                stack.append((v, k, withheld or k == "unconfirmed", whose, single or (rows and (isinstance(v, list) or k == "trade")), sides | _sides_of_key(k) | (counted if k in ("measure", "headline", "analysis", "conclusion") else frozenset()), setting or bool(_SETTING.search(k)), unit))
        elif isinstance(x, (list, tuple)):
            stack.extend((v, key, withheld, owner, single, sides, setting, beside) for v in x)
    for (_, kind), (to, itself, beside_it) in seen.items():
        if only := beside_it - itself:
            to["sides"].setdefault("beside", {}).setdefault(kind, []).extend(only)
    return pool


# ----------------------------------------------------------------------------- the figures of a text
class Figure(NamedTuple):
    raw: str         # as written ("$7,747", "half"); of a date, the day as 2025-01-02
    value: float     # its size
    tol: float       # how far a number may be from it to be the one written: half of its last digit
    unit: str        # pct | pts | usd | "" | date | year
    sign: int        # -1 or +1 when the text says so, else 0
    whole: bool      # written without decimals and without a unit: a count
    at: tuple        # where it stands in the text
    bound: str = ""  # "more" or "less" than this; "almost" it (a little less), "past" it (a little more); "about" it
    span: tuple = () # where it stands with the words of its bound, and with the other end of its range ("between $8.52 and $50.44")
    spoken: bool = False  # a share in words


_BLANK = (  # what holds digits and is no figure
    re.compile(r"\]\([^)\s]*\)"), re.compile(r"https?://\S+|(?<![\w.])/[rcbg]/\S+"), re.compile(r"\b[0-9a-f]{12}\b"), re.compile(r"(?m)^\s*\d+[.)]\s"),
    re.compile(r"\bS&P\s?500\b|\bNasdaq[- ]100\b|\bRussell[- ]2000\b|\bDow(?: Jones)?[- ]30\b|\b0DTE\b", re.I),
    re.compile(r"\b9[059]\s?(?:%|per\s?cent)[- ](?:confidence|interval|range|certain|sure|CI|limits?|bounds?)\b|\b[15]\s?(?:%|per\s?cent)[- ](?:significance\s+)?level\b", re.I),  # the name of a test, not its outcome
    re.compile(r"\b(?:with|at)\s+9[059]\s?(?:%|per\s?cent)\s+(?=confidence)|\b9[059]\s?%\s*(?=:|\))", re.I),
    # the number of a paragraph, a step or a trade is its name
    re.compile(r"\b(?:paragraphs?|steps?|tables?|sections?|pages?|figures?|chapters?|appendix|appendices|footnotes?)\s+(?:no\.?\s*|#\s?)?\d{1,3}(?:\.\d+)*(?:\s?(?:,|and|to|or|[-–])\s?\d{1,3})*\b(?![.,]?\d|\s?%)", re.I),
    re.compile(r"(?<!per )(?<!each )(?<!every )\b(?:part|item|question|line|row|column|note|version|phase|trade|test|run|result|rule|option|idea|study|day|week|month|number)\s+(?:no\.?\s*|#\s?)?\d{1,4}\b"
               r"(?![.,]?\d|\s?%|\s+(?:to|of|dollars?|cents?|points?|per\s?cent|percent\w*|trades?|days?|sessions?|times|winners?|losers?|months?|weeks?|years?|entries|minutes?|hours?|contracts?|shares?)\b)", re.I),
    re.compile(r"(?:\bno\.\s?|#)\d+\b", re.I),
    re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?(?:\s?[AaPp]\.?[Mm]\b\.?)?"))
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_MONTH = (r"(?P<{}>January|February|March|April|May|June|July|August|September|October|November|December"
          r"|Jan\.?|Feb\.?|Mar\.?|Apr\.?|Jun\.?|Jul\.?|Aug\.?|Sept?\.?|Oct\.?|Nov\.?|Dec\.?)(?![a-z])")
_D = r"(?:3[01]|[12]\d|0?[1-9])(?:st|nd|rd|th)?"
_ISO = re.compile(r"(?<![\w-])(?P<y>\d{4})-(?P<m>\d{2})-(?P<d>\d{2})(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?(?!\w)")
_DAY_FIRST = re.compile(r"(?<![\w.,$%\-−])(?:(?P<d0>" + _D + r")\s?[-–—]\s?)?(?P<d>" + _D + r")(?:\s+of)?\s+" + _MONTH.format("m") + r"(?:,?\s+(?P<y>(?:19|20)\d{2})\b)?")
_MONTH_FIRST = re.compile(r"\b" + _MONTH.format("m") + r"\s+(?P<d>" + _D + r")(?![\d:%]|[.,]\d)(?:,?\s+(?P<y>(?:19|20)\d{2})\b)?")
_SLASHED = re.compile(r"(?<![\w./])(?P<a>\d{1,2})[./](?P<b>\d{1,2})[./](?P<y>(?:19|20)\d{2})(?![\w/])")
# a dash that stands directly behind a number, a % or a bracket joins two figures and is no minus
_NUMBER = re.compile(
    r"(?<![\w.])(?P<open>\()?(?P<s1>(?<![%)\]/±\w.])[-−–+])?(?:(?P<usd>\$)(?P<s2>[-−–+])?)?(?P<whole>\d{1,3}(?:,\d{3})+|\d+)(?P<frac>\.\d+)?"
    r"(?P<scale>\s(?:thousand|million|billion)\b|\s?bn\b|[kKMB](?!\w))?"
    r"(?P<unit>\s?%|\s?(?:percentage[ -]points?|basis points?|per\s?cent|percent|dollars?|cents?|points?|bps|pts?|pp|USD|R)(?!\w)|\s?[xX×](?!\w))?(?!\w)(?P<close>\))?")
_SCALE = {"k": (1e3, 3), "thousand": (1e3, 3), "m": (1e6, 6), "million": (1e6, 6), "b": (1e9, 9), "bn": (1e9, 9), "billion": (1e9, 9)}

# ---- more than, less than, almost, about: on which side of the figure the number lies
_NOT = r"(?:\b(?:no|not|never|hardly|scarcely)|n['’]t)\s+(?:(?:much|any|a lot|be|been|have been|significantly)\s+)?"
_BOUND = re.compile(
    r"(?P<phrase>(?:\b(?P<little>just|only just|slightly|barely|marginally|a (?:little|bit|touch|shade|fraction|hair|little bit))\s+|\b(?:only|well|far|much|significantly|comfortably|considerably|still|even)\s+)?"
    r"(?:(?P<less>" + _NOT + r"(?:more|greater|higher|bigger|larger|better)\s+than|" + _NOT + r"(?:over|above|exceed(?:ed|ing)?|beyond)|\bnot (?:quite|even)|\bat (?:the )?(?:very )?most|\bup to|\bas (?:much|many|high|far) as|\b(?:a )?maximum of"
    r"|\b(?:less|fewer|lower|smaller|worse) than|\bunder|\bbelow|\bbeneath|\bshy of|\bshort of|<=?|≤)"
    r"|(?P<more>" + _NOT + r"(?:less|fewer|lower|smaller|worse)\s+than|" + _NOT + r"(?:under|below)|\bat (?:the )?(?:very )?least|\b(?:a )?minimum of|\b(?:more|greater|higher|bigger|larger|better) than|\bover|\babove|\bbeyond|\bpast|\bupwards? of"
    r"|\bnorth of|\bin excess of|\bexceed(?:s|ed|ing)?|\bsurpass(?:es|ed|ing)?|\btopped|\btops|>=?|≥)"
    r"|(?P<almost>\bnearly|\balmost|\bvirtually|\bpractically|\bapproaching)|(?P<about>\babout|\baround|\broughly|\bapproximately|\bsome|\bclose to|\bcirca|\bin the region of|~|≈)))\s*(?:(?:a|an|about|some|the)\s+)?$", re.I)
# the words of a sentence that speaks of all that was tested, and names no year, no group and no condition
_PLAIN = re.compile(r"(?i:\b(?:it|its|the|an?|of|on|in|at|to|by|that|this|these|was|were|is|are|be|has|had|have|all|there|trades?|days?|sessions?|times?|cases?|breaks?|entries|positions?|strategy|rule|idea|setup|market|index|price|money|made|wins?|won|winning|rate|lost"
                    r"|loses?|losing|closed?|closes|higher|lower|up|down|rose|fell|continu\w+|revers\w+|came|comes|went|goes|back|first|only|just|so|overall|total|shares?|profitable|happened|right|ended|buying|edge|and|or|but|also|range|net|loss|profit|result|account|altogether|in total)\b)|\b[A-Z]{2,5}\b|[^A-Za-z]")
# words that say of no share which way it went: with only these (and those of _PLAIN) beside it, a share that is held is found
_NEUTRAL = re.compile(_PLAIN.pattern + r"|(?i:\b(?:points?|less|more|fewer|often|than|others?|any|same|as|such|another|ones?|next|which|who|years?|months?|weeks?|here|includ\w+|show\w*|what|how|got|gets?|about|roughly|nearly|almost|around|some|bit|little|lot|much|many|finish\w*"
                      r"|candles?|bars?|minutes?|hours?|mornings?|afternoons?|follow\w*|giv\w+|gave|count\w*|rang\w+|calendar|var(?:y|ies|ied)|every|each|then|again|with|for|from|between|likely|probab\w+|chances?|odds|uncertain|confiden\w*|sample|holding|periods?|random|coin|flip"
                      r"|differen\w+|differs?|makes?|gaps?|special|nothing|basically|barely|exactly|compared|against|usual\w*|typical\w*|normal\w*|average|mean|median|directions?|results?|figures?|numbers?|percent\w*|out|takes?|took|when|where|if|after|before|during|over|across|groups?|whole"
                      r"|tested|history|stored|qualifying|decided|clear|unclear|actual\w*|measured|found|see|seen|saw|means?|two|three|four|five|six|seven|eight|nine|ten|thirds?|half|quarters?|their|our|we|you|your|i|my|they|them|those|new york|london|asia|opens?|opening|prices?|vs"
                      r"|really|fact|indeed|well|thus|therefore|yet|still|even|though|although|however|while|whereas|whenever|unless|instead|versus|because|since|once|no|not|plausible|possible|true|recorded|value)\b)")
_BESIDE = re.compile(r"\b(?:others?|rest|remaining|remainder|usual\w*|normal\w*|baseline|control|any|every|each|all|ordinary|otherwise|typical\w*|general\w*|against|compared?|comparison|than|versus|vs|overall|always|guess\w*|random\w*|chance|benchmark|without|instead|alone"
                     r"|range\w*|interval\w*|CI|confiden\w*|between|likely|plausibl\w*|uncertain\w*|at best|at worst|at most|at least|as (?:low|high|much|little|many|few) as|could|might|may|bounds?|limits?|ends?|optimistic|pessimistic|unclear|ambiguous|counting|counted|if|taken|from|low|high|lowest|highest|differ\w*)\b", re.I)
_REST = re.compile(r"\b(?:others?|rest|remaining|usual\w*|normal\w*|baseline|control|any|every|ordinary|otherwise|typical\w*)\b", re.I)  # said of the days it is compared with
_NET = re.compile(r"\b(?:after|net of)\s+(?:all\s+)?(?:costs?|fees?|commissions?)\b", re.I)  # what is left after costs is the main amount
_PLUS = re.compile(r"\+(?!\s?\d)")  # "400+ trades"
_LIMIT = re.compile(r"[- ]or[- ](?:more|less|higher|lower|better|worse|above|below)\b", re.I)  # "a drop of 1% or more": the question's own limit
_SUPPOSED = re.compile(r"\b(?:would (?:need|have to|be needed)|needs?|needed|requires?|required|should|must|whether|break[- ]?even|if|unless|expect\w*|assum\w*|suppos\w*|by chance|at random)\b", re.I)
_CONDITION = re.compile(r"\b(?:when|whenever|if|after|once|until|unless|where|days? (?:with|that|on which)|gaps?|moves?|closes? (?:it|the)|stop|target)\b", re.I)

# ---- a sign said in words, close before the number or close behind it
_HEDGE = (r"(?:(?:about|around|roughly|nearly|almost|approximately|over|under|some|another|a further|only|just|exactly|a total of|as much as|up to|at least|at most|(?:no |not )?(?:more|less) than|slightly|barely|not quite|well|between"
          r"|an average of|on average|a net|net|a|an)\s+)*")
_LINK = r"[^.;:!?\d$]{0,30}?(?:\s*[:=]|\s(?:was|were|is|are|of|at|by|came to|comes to|totall?ed|reached))\s+"
_LOST = re.compile(r"(?:\b(?:lost|lose|loses|losing|down|fell|falls|dropped|declined|shrank|minus|negative|gave back|(?:g[ai]ve[sn]?|giving|ate|eats?|eaten|eating|used?|uses|using|took|takes?|taken|burn(?:s|t|ed)?|coughed|chewed) up|burn(?:s|t|ed)? through|drain(?:s|ed)?|thr(?:ew|ows) away|squander(?:s|ed)?|leak(?:s|ed)?|set (?:it|you|the account) back)(?:\s+by)?\s+"
                   r"|(?<!stop )(?<!stop-)\bloss(?:es)?\b(?:" + _LINK + r"|\s+))" + _HEDGE + "$", re.I)
_MADE = re.compile(r"(?:\b(?:made|make|makes|making|gained|gains|earned|earns|won|returned|returns|netted|yielded|banked|pocket(?:s|ed)?|rak(?:es|ed) in|scrap(?:es|ed) together|ahead|" + _NOT_RISEN + r"up|rose|grew|grows|added|adds|brought in|brings in|delivered|delivers|produced|generated|plus|positive|(?:was|is|been) worth)(?:\s+by)?\s+"
                   r"|\b(?:profit|gain)s?\b(?:" + _LINK + r"|\s+))" + _HEDGE + "$", re.I)
_A_LOSS = re.compile(r"\s*(?:of|in)\s+(?:\w+\s+)?losses\b|\s*(?:-|\s)?(?:(?:net|gross|total|overall|average)\s+)?(?:loss(?:es)?\b|losers?\b|in the red\b|under\s?water\b|poorer\b|worse off\b|behind\b|short\b(?!\s+(?:side|trades?|entries|positions?|calls?|puts?|of)\b)|down\b(?!\s+(?:to|from|by)\b)|(?:was|were|is|has been|had been)\s+(?:\w+\s+)?lost\b)", re.I)
_A_GAIN = re.compile(r"\s*(?:-|\s)?(?:(?:net|gross|total|overall|average)\s+)?(?:profits?\b|gains?\b|winners?\b|in the (?:green|black)\b|in profit\b|ahead\b|richer\b|better off\b|in front\b|(?:was|were|is|has been|had been)\s+(?:\w+\s+)?(?:made|gained|earned|won)\b)", re.I)
# a percentage is signed by a word of change only: "lost 36% of its trades" says how many, not how far
_FELL = re.compile(r"(?:\b(?:fell|falls?|fallen|falling|dropped|drops?|declined|declines?|slid|sank|slipped|sagged|slumped|eased|tumbled|plunged|retreated|s(?:old|ells?) off|shrank|lost|loses|down|minus|negative|loss of|bad for|g[ai]ve[sn]? (?:up|back))(?:\s+(?:by|of))?\s+|\b(?:falls?|drops?|declines?|loss|slide|sell-?off|drawdown)\b" + _LINK + ")" + _HEDGE + "$", re.I)
_ROSE = re.compile(r"(?:\b(?:rose|rises?|risen|rising|gained|gains?|climbed|climbs?|jumped|advanced|" + _NOT_RISEN + r"up|grew|grows|grown|made|makes?|earned|earns|added|adds|delivered|delivers|returned|returns|plus|profit of|good for)(?:\s+(?:by|of))?\s+|\b(?:rises?|gains?|rally|increase|profit)\b" + _LINK + ")" + _HEDGE + "$", re.I)
_A_FALL = re.compile(r"\s*(?:-|\s)?(?:drops?|declines?|falls?|loss|sell-?off|slide|down|in the red|under\s?water)\b", re.I)
_A_RISE = re.compile(r"\s*(?:-|\s)?(?:rises?|gains?|rally|advance|jump|increase|profit|up)\b", re.I)
_FEWER = re.compile(r"\s+(?:less|fewer|lower|below|worse|under|short of|behind)\b", re.I)  # "5.2 percentage points less often"
_MORE = re.compile(r"\s+(?:more|higher|above|better|over|ahead)\b", re.I)
_CASES = (r"(?:times?|trades?|days?|sessions?|cases?|breaks?|dates?|entries|weeks?|months?|years?|positions?|occasions?|mornings?|afternoons?|moments?|instances?|signals?|setups?|bars?|candles?|gaps?|calls?|puts?|longs|shorts|falls|drops|dips|declines|rises|rallies|sell-?offs|holding periods?|periods?|them|these|those|contracts?)")
_SHARE = re.compile(r"\s+of\s+(?!what\b)(?:(?!(?:account|capital|money|value|equity|balance|stake|profit|loss)\b)[\w-]+\s+){0,4}?" + _CASES + r"\b|\s+(?:profitable|winners|losers|won|lost)\b|\s+of\s+(?:the|its|all|your|my)?\s*\d", re.I)
_RATE = re.compile(r"\b(?:win(?:ning)?|hit|success|strike|loss|losing|failure)[ -]rate\b|\bhow often\b|\bshare of\b|\bchances?\b|\bprobabilit\w+\b|\bodds\b|\bpercentage of\b", re.I)
_COUNTED = re.compile(r"\s*(?:-|\s)?(?:of\b|out of\b|in\b|more\b|fewer\b|(?:\w+\s)?(?:trades?|sessions?|days?|times|positions?|contracts?|entries|weeks|months|years|points of|winners?|losers?|wins|losses)\b)", re.I)
_NOUN = re.compile(r"\s+(?:(?!of\b|in\b|on\b|and\b|or\b)[\w-]+\s+){0,2}?(?:(?P<trades>trades?(?! dates?)|winners?|losers?|entries|exits|positions?)|(?P<days>days?|sessions?|(?:trade )?dates?|mornings?|afternoons?))\b", re.I)
_ON_AVERAGE = re.compile(r"\b(?:average|typical\w*|mean|median|per|each|every)\b|\ban? (?:day|week|month|year|trade|session)\b", re.I)
_SAID_OF = re.compile(r"(?:\b(?:was|were|is|are|of|came to|comes to)|[:=|])\s+" + _HEDGE + "$", re.I)
_MONEY_OUT = re.compile(r"\b(?:loss|losses|lost|loses?|losing|losers?|negative|minus|below|red|down|cost|costs|costing|fell|falls?|fallen|falling|drop\w*|declin\w+|slid|sank|drawdowns?|worse|worst|lowest|deepest|stop|risk\w*|fees?|commissions?|slippage|paid|pays?|premium|debit"
                        r"|spent|smaller|less|lower|shrank|reduc\w+|cut|cuts|short of|gave back|gives? back|took|takes?|taken|ate|eaten|eats?|charg\w+|(?:g[ai]ve[sn]?|burn\w*|used?) up|gone|wip(?:ed|es?)|behind|damag\w+|hurts?|in the hole|vanish\w+|evaporat\w+|disappear\w+|eras\w+|bled|bleeds?)\b", re.I)
_A_FELL = re.compile(r"\b(?:cost (?:you|it|me|the account)|loss|losses|lost|loses?|losing|losers?|negative|minus|down|fell|falls?|drawdown|in the red)\b", re.I)
_MONEY_IN = re.compile(r"\b(?:made|makes?|making|gain\w*|earn\w*|won|wins?|winners?|winning|profit\w*|returned|netted|yield\w*|banked|rose|rises?|rising|rise|grew|grown|grows?|growth|added|adds?|brought in|brings in|delivered|climb\w*|jump\w*|advanc\w*|rall\w+)\b", re.I)
# a quantity that is a gain when nothing says otherwise: "the return was 14%"
_SIGNED = re.compile(r"\breturns?\b|\bresults?\b|\bnet\b|\bP\s?(?:&|and)\s?L\b|\bpnl\b|\brange\b|\binterval\b|\bCI\b|\bbetween\b|\bexpectancy\b|\bt(?:-?\s?(?:stat\w*|value|score))?\s*(?:=|:|\bis\b|\bwas\b|\bof\b)|\bt-stat\w*", re.I)
_APART_BY = re.compile(r"\bdifferences?\b|\bdiffer(?:s|ed)?\b|\bapart\b|\bgap of\b", re.I)
_APART = re.compile(r"\b(?:after|before|without|net of|including|excluding|ignoring|even with|even without|with|at)\s+(?:(?:all|the|any|its|trading|those|these|zero|no)\s+)*(?:costs?|fees?|commissions?|slippage)(?:\s+(?:and|or)\s+(?:costs?|slippage|commissions?|fees?))?\b(?!\s*(?:of|:|=|\(|were|was|totall?\w*|came|took|at)\b)", re.I)

_NO_COSTS = re.compile(r"\b(?:zero|no)\s+(?:costs?|fees?|commissions?|slippage)\b", re.I)

# ---- the words said of a figure
_CUT = re.compile(r"[;:()\[\]|]|,(?!\d)|\s[-–—]\s|—|\b(?:and|but|while|whereas|versus|vs|although|though|yet|against|compared|or|with(?!\s+an?\s+(?:\w+\s+)?(?:loss|gain|profit|win)\b)|because|since|so|when|whenever|if|unless|after|before(?!\s+(?:(?:the|its|a|any)\s+)?(?:stop|target)s?\b)|instead)\b", re.I)
_LATER = re.compile(r"\bbefore\s+(?:(?:the|its|a|any)\s+)?(?:stop|target)s?\b", re.I)  # "the target before the stop": it is said of the target
_LIKELIER = re.compile(r"\bthan\b|\bas\s+\w+\s+(?:\w+\s+){0,4}?as\b", re.I)
_VERSUS = re.compile(r"against|versus|vs|compared|instead", re.I)
# it says that something did not happen, or was not so: what the results hold is how often it did
_RISKED = re.compile(r"\b(?:risk\w*|los(?:t|es?|ing|ers?|s(?:es)?)|gave up|costs?)\b(?![^.]*\b(?:ma[dk]e\w*|gain\w*|earn\w*|won|win\w*|profit\w*|left|leaving)\b)", re.I)
# beside an amount that is held as a gain, these say nothing against it
_OF_MONEY = re.compile(_NEUTRAL.pattern + r"|(?i:\b(?:up|ahead|above|positive|plus|green|black|best|biggest|largest|great\w*|single|good|better|well|final\w*|left|leaves?|leaving|bring\w*|brought|worth|balance|sum|amount\w*|cash|dollars?|cents?|p&l|pnl|costs?|commissions?|slippage|fees?|puts?|calls?"
                      r"|longs?|shorts?|sides?|targets?|stops?|legs?|hits?|reached|get|got|per|gross|after|mon\w*|tue\w*|wed\w*|thu\w*|fri\w*|weekdays?|january|february|march|april|may|june|july|august|september|october|november|december|quarter\w*|last|first|second|third|version|runs?|zero"
                      r"|contracts?|units?|shares?|instead|alone|without|would|could|have|been|be|being|into|came|come|to|too|most\w*|only|bulk|part|share|small\w*|modest\w*|tiny|low\w*|high\w*|start\w*|account|size|level|peak|top|expect\w*|expired|sold|bought|filled|strike|entry|exit|holding|buy\w*)\b)")
_WRONG = re.compile(r"\b(?:wrong(?:ly)?|incorrect(?:ly)?|mistaken|missed)\b", re.I)
_NOT_SO = re.compile(_WRONG.pattern + r"|\b(?:not|never|nor|neither|none|without|cannot|unable|no)\b|n['’]t\b", re.I)
_OF_AMOUNT = re.compile(r"\s+of\s+(?:(?:the|its|this|that|all|your|my|their)\s+)?(?:\w+\s+)?(?:loss(?:es)?|profits?|gains?|costs?|account|money|total|range|move|risk|way|premium|capital|result|difference|gap|drawdown|return|distance)\b", re.I)
_FILL = re.compile(r"\b(?:interval|range|CI|confidence|from|to|between|likely|of|the|an?|is|was|it|runs?|about|only|just|or|and|in|on|at|that|which)\b|[^a-z]", re.I)
_DIRECT = re.compile(r"\W*(?:(?:on|in|at|for|by|of|only|just|still|about|around|roughly|first|came|comes|money|the|a|an|was|were|is|some|exactly|during)\W+)*$", re.I)
_USED = re.compile(r"\$\s?\d[\d,.]*|\d[\d,.]*\s?(?:dollars|USD)\b", re.I)
_USED_PCT = re.compile(r"\d\s?%")
_DENIED = re.compile(r"(?:\b(?:not|never|no|nor|neither|without|failed to|fails to|instead of|rather than|non)|n['’]t)[\s-]+(?:\w+\s+){0,2}$", re.I)
_UNITS = re.compile(r"[\s-]+(?:minutes?|hours?|seconds?|weeks?|months?|years?|contracts?|shares?|deltas?|strikes?|ticks?|bars?|candles?|a\.?m|p\.?m|o'clock)\b", re.I)
_PART_OF = re.compile(r"(?:\d\s*/|\b(?:of|out of|among)\s+(?:(?:the|all|its|these|those|my|your)\s+)?)$", re.I)
_OF_CASES = re.compile(r"\s+(?:of|in)\s+(?:[\w-]+\s+){0,4}?" + _CASES + r"\b", re.I)

# ---- figures in words
_ONES = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen")
_TENS = ("twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")
_WORDS = {**{w: i + 1 for i, w in enumerate(_ONES)}, **{t: 10 * (i + 2) for i, t in enumerate(_TENS)},
          **{f"{t} {o}": 10 * (i + 2) + j + 1 for i, t in enumerate(_TENS) for j, o in enumerate(_ONES[:9])}}
_WORD = r"(?:(?:" + "|".join(_TENS) + r")(?:[- ](?:" + "|".join(_ONES[:9]) + r"))?|" + "|".join(sorted(_ONES, key=len, reverse=True)) + r")"
_WORD_PCT = re.compile(r"\b(" + _WORD + r")\s+per\s?cent\b", re.I)
_TIMES = re.compile(r"\b(?:doubled|tripled|quadrupled|halved|twice|double the|triple the|half as|(?:" + "|".join(_ONES[1:10]) + r") times (?:as|more|the|higher|larger|bigger|that))\b", re.I)
_WORD_OF = re.compile(r"\b(?!one of\b)(" + _WORD + r")\s+(?:" + _CASES + r"\s+)?(?:out of|in|of)\s+(?:every\s+)?(" + _WORD + r")\b", re.I)
_OF_TEN = re.compile(r"(?<![\w.,$/-])([1-9])\s+(?:" + _CASES + r"\s+)?(?:(?:out of|in|of)\s+(?:every\s+)?(10)|(?:in|out of every)\s+(?:every\s+)?([2-9]))\b(?![.,:/]?\d|\s?%|\s+(?:minutes?|years?|months?|weeks?|points?|seconds?)\b)", re.I)  # "7 of 10 cases"
_WORD_ALONE = re.compile(r"\b((?:" + "|".join(_TENS) + r")(?:[- ](?:" + "|".join(_ONES[:9]) + r"))?|" + "|".join(sorted(_ONES[9:], key=len, reverse=True)) + r")\b", re.I)
_PARTS = {"third": 3, "quarter": 4, "fourth": 4, "fifth": 5, "sixth": 6, "eighth": 8, "tenth": 10}
_AFTER_BOUND = r"(?:(?<=than )|(?<=over )|(?<=under )|(?<=above )|(?<=below )|(?<=least )|(?<=most )|(?<=almost )|(?<=nearly )|(?<=about )|(?<=around )|(?<=roughly )|(?<=quite )|(?<=exactly ))"
_FRACTION = re.compile(r"\b(?P<n>one|two|three|four|a)[- ](?P<of>thirds?|quarters?|fourths?|fifths?|sixths?|eighths?|tenths?)(?=\s+(?:of|the)\b)|\bhalf(?=\s+(?:of\b|the\b|its\b|all\b))"
                       r"|" + _AFTER_BOUND + r"(?:(?P<n2>one|two|three|four|a)[- ](?P<of2>thirds?|quarters?|fourths?|fifths?|sixths?|eighths?|tenths?)|half)\b(?!\s+(?:an?|past|hour|point|dozen|day|as|per\s?cent|cent)\b|-)", re.I)
_MOST = re.compile(r"\bmost\s+(?:of\s+(?:the|its|these|all)\s+)?(?:\w+\s+)?(?:trades|days|sessions|times|cases|breaks|entries|puts|calls)\b|\bmost of (?:them|these|those)\b|\b(?:a|the)\s+majority\s+of\s+(?:the\s+|its\s+)?(?:trades|days|sessions|times|cases|breaks)\b|\bmore often than not\b|\bmost of the time\b", re.I)
_YEAR = re.compile(r"(?:19|20)\d{2}")
ROUGH = 2.5  # points: "half of the time" for 51.9%


def _word(s: str) -> int:
    return _WORDS[re.sub(r"[-\s]+", " ", s.lower())]


def _day(y: Any, m: Any, d: Any) -> str | None:
    try:
        return date(int(y), int(m), int(re.sub(r"\D", "", str(d)))).isoformat()
    except ValueError:
        return None


def _ends(t: str, a: int, b: int) -> tuple[int, int]:
    """Where the sentence (or the cell of a table) begins and ends in which a..b stands. No further than 600 letters back and 400 on: a text without
    a full stop must not keep the end of an answer waiting."""
    low, high = max(0, a - 600), min(len(t), b + 400)
    starts = [m.end() for m in re.finditer(r"[.!?;](?=\s)|\n|\|", t[low:a])]
    stop = re.search(r"[.!?;](?=\s|$)|\n|\|", t[b:high])
    return low + (starts[-1] if starts else 0), b + stop.start() if stop else high


def _table(t: str, at: int) -> tuple[str, str]:
    """Of a figure in a table: the table's first line and its own row, which say what it is. Nothing anywhere else."""
    a, b = t.rfind("\n", 0, at) + 1, t.find("\n", at)
    row = t[a:b if b >= 0 else None]
    if row.count("|") < 2:
        return "", ""
    while a > 0 and "|" in t[(up := t.rfind("\n", 0, a - 1) + 1):a]:
        a = up
    return t[a:t.find("\n", a) if "\n" in t[a:] else None], row


def _titles(t: str, at: int) -> str:
    """What a table says of the figure in one of its cells: the words that begin its row, and the title of its column."""
    head, row = _table(t, at)
    if not row:
        return ""
    cells, column = [c for c in row.split("|")], row[:at - t.rfind("\n", 0, at) - 1].count("|")
    first = next((c for c in cells[:column] if re.search(r"[A-Za-z]", c)), "")
    titles = head.split("|") if head != row else []
    return f"{first} | {titles[column] if column < len(titles) else ''}".strip(" |")


def _dates(t: str, out: list[Figure]) -> str:
    """The days a text names, each as one figure of the unit "date" (without a year: 0000-05-13); returns the text without them."""
    def month(name: str) -> int:
        return _MONTHS.index(name[:3].lower()) + 1

    def put(m: re.Match, *days: str | None) -> str:
        days = [d for d in days if d]
        if not days:
            return m.group(0)
        out.extend(Figure(d, 0.0, 0.0, "date", 0, False, m.span()) for d in dict.fromkeys(days))
        return " " * len(m.group(0))
    t = _ISO.sub(lambda m: put(m, _day(m["y"], m["m"], m["d"])), t)
    # 1/4/2021 is written month first, 04.01.2021 day first; the other way round when that is no date
    t = _SLASHED.sub(lambda m: put(m, _day(m["y"], *((m["a"], m["b"]) if "/" in m.group(0) else (m["b"], m["a"]))) or _day(m["y"], *((m["b"], m["a"]) if "/" in m.group(0) else (m["a"], m["b"])))), t)
    named = lambda m: put(m, *((_day(m["y"], month(m["m"]), d) if m["y"] else _day(2000, month(m["m"]), d) and "0000" + _day(2000, month(m["m"]), d)[4:])  # noqa: E731
                               for d in (m.groupdict().get("d0"), m["d"]) if d))
    return _MONTH_FIRST.sub(named, _DAY_FIRST.sub(named, t))


def _bracketed(m: re.Match, before: str) -> bool:
    """($7,747), as accounts write a loss; "the average win ($171.33) was larger" and "1,385 of 2,720 sessions (2,720)" are none."""
    return bool(m["open"] and m["close"] and (m["usd"] or "," in m["whole"]) and re.search(r"(?:^|[:=|]|\b(?:was|were|is|of|net|result|total|P&L|and|to))\s*$", before, re.I))


def _sign(m: re.Match, unit: str, before: str, after: str, sentence: str, table: str) -> int:
    said = m["s1"] or m["s2"]
    if said:
        return 1 if said == "+" else -1
    if _bracketed(m, before):
        return -1
    if unit == "pct":
        if _SHARE.match(after):
            return 0
        return -1 if _FELL.search(before) or _A_FALL.match(after) else 1 if _ROSE.search(before) or _A_RISE.match(after) else 0
    if unit == "pts" and (_FEWER.match(after) or _MORE.match(after)):
        return -1 if _FEWER.match(after) else 1
    if not unit and _COUNTED.match(after):
        return 0  # "lost 186 of 247": how many
    if _LOST.search(before) or _A_LOSS.match(after) or unit == "pts" and _FELL.search(before):
        return -1
    if _MADE.search(before) or _A_GAIN.match(after) or unit == "pts" and _ROSE.search(before):
        return 1
    # "The average trade was $78.25", or "| Net | $78.25 |", with no word of a loss near it, says a profit
    return 1 if unit == "usd" and (table or _SAID_OF.search(before)) and not _MONEY_OUT.search(table or _APART.sub(" ", sentence)) else 0


def _bound(before: str, after: str) -> tuple[str, int]:
    """On which side of the figure the words before it put the number, and how many letters these words are."""
    m = _BOUND.search(before)
    if not m:
        return ("more", 0) if _PLUS.match(after) else ("", 0)
    kind = m.lastgroup if m.lastgroup in ("almost", "about") else "less" if m["less"] else "more" if m["more"] else "almost" if m["almost"] else "about"
    if m["little"] and kind in ("less", "more") and not re.match(r"\W*(?:no|not|never|at)\b", m["less"] or m["more"], re.I):
        kind = "almost" if kind == "less" else "past"
    return kind, len(before) - m.start()


def read(text: Any) -> list[Figure]:
    """The figures a text states, in its order."""
    whole, out = str(text or ""), []
    t = _dates(_blanked(whole), out)
    for m in _WORD_PCT.finditer(t):
        a, b = _ends(t, *m.span())
        bound, back = _bound(t[a:m.start()], t[m.end():b])
        out.append(Figure(m.group(0), float(_word(m.group(1))), 0.5, "pct", 0, False, m.span(), bound, (m.start() - back, m.end())))
    t = _WORD_PCT.sub(lambda m: " " * len(m.group(0)), t)
    for m in _NUMBER.finditer(t):
        unit, scale = re.sub(r"[\s-]+", " ", (m["unit"] or "").strip()).lower(), (m["scale"] or "").strip().lower()
        value, decimals = float(m["whole"].replace(",", "") + (m["frac"] or "")), len(m["frac"] or ".") - 1
        if scale:
            value, decimals = value * _SCALE[scale][0], decimals - _SCALE[scale][1]
        kind = ("usd" if m["usd"] or unit in ("dollar", "dollars", "usd", "cent", "cents") else "pct" if unit in ("%", "percent", "per cent", "bps", "basis point", "basis points")
                else "pts" if unit in ("pp", "pt", "pts", "point", "points", "percentage point", "percentage points") else "")
        if unit in ("cent", "cents", "bps", "basis point", "basis points"):
            value, decimals = value / 100.0, decimals + 2
        a, b = _ends(t, *m.span())
        before, after = t[a:m.start()], t[m.end():b]
        raw = m.group(0).strip() if _bracketed(m, before) else m.group(0).strip().strip("()")
        plain = not m["frac"] and not scale and not unit
        if plain and not kind and not m["s1"] and _YEAR.fullmatch(m["whole"]):
            out.append(Figure(raw, value, 0.0, "year", 0, False, m.span()))
            continue
        bound, back = _bound("" if m["open"] else before, after)  # "they turn around (65.5%)"
        tol = 0.5 * 10 ** (-decimals)
        if not m["frac"] and not scale and bound == "about":  # "about $9,800", "about 45%": round on purpose
            tol = max(tol, 2.0 if kind == "pct" and value % 5 == 0 else min(0.5 * _step(value), 0.07 * value))
        out.append(Figure(raw, value, tol, kind, _sign(m, kind, before, after, t[a:b], _titles(t, m.start())), plain and not kind, m.span(), bound, (m.start() - back, m.end())))
    return _ranges(whole, sorted(out, key=lambda f: f.at))


def _step(value: float) -> float:
    digits = str(int(value))
    return 10.0 ** (len(digits) - len(digits.rstrip("0"))) if value >= 1 else 1.0


def _ranges(t: str, figures: list[Figure]) -> list[Figure]:
    """Two figures joined by "to", "and" or a dash are the ends of one range: the words before the first and behind the second are said of both, and
    "26.1-44.2%" writes the unit once."""
    out = list(figures)
    for i in range(len(out) - 1):
        f, g = out[i], out[i + 1]
        if {f.unit, g.unit} & {"date", "year"} or f.unit != g.unit and f.unit or f.bound in ("more", "less") or g.bound:
            continue
        joint, before = t[f.at[1]:g.at[0]], t[max(0, f.span[0] - 60):f.span[0]]
        if t[f.at[0]:f.at[1]].endswith(")") and not f.raw.startswith("("):  # "(252 of 510) to 52.4%"
            continue
        if re.fullmatch(r"\s*(?:to|through|[-–—])\s*[($]*", joint) or re.fullmatch(r"\s*(?:and|,)\s*[($]*", joint) and (re.search(r"\bbetween\s+(?:about\s+|a loss of\s+)?[($]*$", before, re.I) or joint.strip() == "," and re.search(r"\[\s*$", before)):
            span = (f.span[0], g.span[1])
            sign = f.sign or (g.sign if not re.search(r"[-−–+]", g.raw) else 0)
            out[i] = f._replace(unit=g.unit if not f.unit else f.unit, span=span, sign=sign, whole=f.whole and not g.unit)
            out[i + 1] = g._replace(span=span, sign=g.sign or (f.sign if not re.search(r"[-−–+]", f.raw) and f.sign < 0 else 0))
    return out


def _in_words(text: str) -> tuple[list[Figure], list[tuple[str, tuple]]]:
    """Figures written in words: shares ("half of", "two in three") and counts ("thirteen"); and what is only named ("doubled", "twice")."""
    out, named = [], []

    def share(m: re.Match, pct: float) -> str:
        a, b = _ends(text, *m.span())
        bound, back = _bound(text[a:m.start()], text[m.end():b])
        out.append(Figure(" ".join(m.group(0).split()), pct, ROUGH, "pct", 0, False, m.span(), bound, (m.start() - back, m.end()), True))
        return " " * len(m.group(0))

    def name(m: re.Match) -> str:
        named.append((" ".join(m.group(0).split()), m.span()))
        return " " * len(m.group(0))
    t = _TIMES.sub(name, _WORD_PCT.sub(lambda m: " " * len(m.group(0)), text))
    t = _WORD_OF.sub(lambda m: share(m, 100.0 * _word(m.group(1)) / _word(m.group(2))) if _word(m.group(1)) < _word(m.group(2)) else m.group(0), t)
    t = _OF_TEN.sub(lambda m: share(m, 100.0 * int(m.group(1)) / int(m.group(2) or m.group(3))) if int(m.group(1)) < int(m.group(2) or m.group(3)) else m.group(0), t)
    t = _FRACTION.sub(lambda m: share(m, 100.0 * {"two": 2, "three": 3, "four": 4}.get((m["n"] or m["n2"]).lower(), 1) / _PARTS[(m["of"] or m["of2"]).lower().rstrip("s")] if m["of"] or m["of2"] else 50.0), t)
    for m in _MOST.finditer(t):  # said of one side, "most" is more than half
        out.append(Figure(" ".join(m.group(0).split()), 50.0, ROUGH, "pct", 0, False, (m.start(), m.end()), "most", m.span(), True))
    for m in _WORD_ALONE.finditer(t):
        a, b = _ends(text, *m.span())
        bound, back = _bound(text[a:m.start()], text[m.end():b])
        out.append(Figure(m.group(0), float(_word(m.group(1))), 0.0, "", 0, True, m.span(), bound, (m.start() - back, m.end()), True))
    return out, named


def _blanked(text: Any) -> str:
    t = str(text or "")
    for p in _BLANK:
        t = p.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), t)
    return t


class _Said(NamedTuple):
    """The words said of a figure: in its own part of the sentence before and behind it, in the sentence before that part, and in a table's titles."""
    before: str
    after: str
    earlier: str
    titles: str
    lent: bool  # its own part says nothing: these are the words of the part before it
    own: bool   # these are the words of its own part


def _said(t: str, f: Figure) -> _Said:
    (a, b), titles = f.span or f.at, _titles(t, f.at[0])
    start, end = _ends(t, a, b)
    cuts = list(_CUT.finditer(t, start, a))
    here = cuts[-1].end() if cuts else start
    stop = _CUT.search(t, b, end)
    before, after, lent, other = t[here:a], t[b:stop.start() if stop else end], "", bool(cuts) and bool(_VERSUS.fullmatch(cuts[-1].group(0)))
    while cuts and not _FILL.sub("", before + " " + after):
        cut = cuts.pop()
        lent, here = cut.group(0).strip(), cuts[-1].end() if cuts else start
        if lent in (")", "]"):  # what stands in a closed bracket was said of the figure before it
            before, here = "", start
            break
        if other:  # "the long side was better: 30.0% against 22.2%"
            before, here = "", start
            break
        before = t[here:cut.start()]
    if not cuts and stop and not lent and not _FILL.sub("", before + " " + _OF_CASES.sub("", after, count=1)) and stop.group(0).strip().lower() in ("after", "when", "if", "with"):
        return _Said(before, t[b:end], "", titles, True, False)  # "75 of the 148 days after a drop were up days"
    # behind a bracket the words before it are said of the figure in it; behind a colon or a joining word they may be said of more than one thing
    return _Said(before, after, t[start:here] if not other or before else t[start:a], titles, bool(lent) and lent not in "([", not lent and t[a:a + 1] not in ("(", "["))


def _sides(s: _Said, f: Figure) -> tuple[frozenset, frozenset]:
    """The sides of the pairs of opposites that the words put a figure on; and the pairs of which they name both, so that none is known."""
    if f.whole and _UNITS.match(s.after):
        return frozenset(), frozenset()
    outcome = f.unit != "usd" and not f.sign and (f.unit == "pct" or f.whole and not _PART_OF.search(s.before))
    if s.titles:
        named = {m.lastgroup for m in _SIDE.finditer(s.titles)} | {_SIDE_KEY[w] for cell in s.titles.split("|") if (w := re.sub(r"[^a-z]", "", cell.lower())) in _SIDE_KEY}
        named = {side for side in named if outcome or side not in _OUTCOME}
        return frozenset(x for x in named if _OTHER[x] not in named), frozenset()
    before, after, found = _LATER.sub(lambda m: " " * len(m.group(0)), s.before), s.after, {}
    points = not f.whole and f.unit in ("pts", "")
    for used in (*_USED.finditer(before), *(_USED_PCT.finditer(before) if f.whole and s.own else ())):  # "lost $500 over 40 trades": the word is said of the $500
        before = " " * used.end() + before[used.end():]
    after = _OF_CASES.sub("", after, count=1) if _OF_CASES.match(after) else after  # "48.6% of the down days": what the share is taken of
    for m in _SIDE.finditer(before):
        found.setdefault(frozenset((m.lastgroup, _OTHER[m.lastgroup])), []).append((len(before) - m.end(), m.lastgroup, bool(_DIRECT.match(before[m.end():]))))
    for m in _SIDE.finditer(after):
        found.setdefault(frozenset((m.lastgroup, _OTHER[m.lastgroup])), []).append((m.start(), m.lastgroup, bool(_DIRECT.match(after[:m.start()]))))
    sure, both, compared = set(), set(), s.lent and bool(_LIKELIER.search(s.before))
    denied = {frozenset((m.lastgroup, _OTHER[m.lastgroup])) for text in (before, after) for m in _SIDE.finditer(text) if _DENIED.search(text[:m.start()])}
    for pair, xs in found.items():
        if pair & _OUTCOME and not outcome and not (points and "up" in pair):  # "185.1 points above its open"
            continue
        if pair in denied or compared and pair & _OUTCOME:  # "73% did not win"; "more likely to run than to fail: 65.5%"
            both.update(pair)
            continue
        nearest = min(xs)
        if len({side for _, side, _ in xs}) == 1 and not (s.lent and any(m.lastgroup == _OTHER[nearest[1]] for m in _SIDE.finditer(s.earlier))):
            sure.add(nearest[1])
        elif nearest[2] and not s.lent:
            sure.add(nearest[1])
        else:
            both.update(pair)
    if f.unit == "usd" and (nouns := {m.lastgroup for text in (before, after) for m in _WON_NOUN.finditer(text)}) and len(nouns) == 1:  # "each winner made $795.50"
        sure |= nouns
    if (lead := _LEAD.match(s.earlier)) and not {lead.lastgroup, _OTHER[lead.lastgroup]} & (sure | both):
        sure.add(lead.lastgroup)
    if f.whole and (n := _NOUN.match(after)):
        sure.add(n.lastgroup)
    return frozenset(sure), frozenset(both)


# ----------------------------------------------------------------------------- the check
_SINGLE = re.compile(r"\b(?:trade|day|session|entry|entered|exit|exited|bought|sold|filled|strike|expired|worst|best|largest|smallest|biggest|single)\b", re.I)
_ONE_EACH = re.compile(r"\b(?:trade|day|date|session)\b", re.I)  # the first line of a table with one day or trade in each row
_OF_NUMBER = re.compile(r"\s*(?:out of|of|/)\s*(?:the\s+)?\d", re.I)
_K_OF_N = re.compile(r"(?<![\w.,$/-])(\d{1,3}(?:,\d{3})+|\d+)(?:\s+" + _CASES + r")?\s*(?:\bout of\b|\bof\b|/)\s*(?:(?:the|its|all|these|those|my|your)\s+)*(\d{1,3}(?:,\d{3})+|\d+)(?![\w%]|[.,/-]\d)", re.I)


def _share_of(m: re.Match) -> float | None:
    k, n = (int(x.replace(",", "")) for x in m.groups())
    return 100.0 * k / n if k > 0 and n >= 10 else None


_FEW_OF_FEW = re.compile(r"\s*(?:out of|of|in)\s+\d\b(?![.,]?\d|\s?%)", re.I)  # "3 of 4 months": a result holds some 3, which says nothing
_SURE = re.compile(r"\b(?:between|range|interval|confiden\w+|certain\w*|sure|likely)\b", re.I)
_CHART = re.compile(r"[^.!?\n]*(?:\b(?:chart|graph|plot|curve|picture)s?\s+(?:above|below|shows?|makes?|reveals?|looks?|illustrates?|confirms?|tells?)\b"
                    r"|\b(?:see|seen|shown|visible|displayed|plotted|looking)\s+(?:\w+\s+){0,3}?(?:in|on|at|from)\s+the\s+(?:\w+\s+){0,3}?(?:chart|graph|plot|curve|picture|figure)s?\b"
                    r"|\b(?:in|on|from) the (?:chart|graph|plot|picture)s? (?:above|below)\b)[^.!?\n]*[.!?]?", re.I)


def _exact(f: Figure) -> float:
    """How far a number may be from a limit to be the limit itself: 49.6% is not "50%" when the words say "more than 50%"."""
    return 0.1 if f.spoken else f.tol if "." in f.raw else min(0.2 * f.tol, max(0.1, 0.0005 * f.value))


def _window(f: Figure) -> tuple[float, float]:
    """The least and the greatest number that a figure, with "almost" or "just over" before it, can be."""
    if f.bound in ("almost", "past"):
        room = min(_step(f.value), 0.07 * f.value) if f.unit != "pct" else min(6.0, 0.12 * f.value) if f.spoken else 3.0 if f.value % 10 == 0 else 2.5 if f.value % 5 == 0 else 1.0  # "almost half" is said of 45%, "almost 55%" is not said of 52%
        return (f.value - room, f.value + _exact(f)) if f.bound == "almost" else (f.value - _exact(f), f.value + room)
    return f.value - f.tol, f.value + f.tol


def _near(values: list[float], lo: float, hi: float) -> bool:
    e = 1e-9 * max(1.0, abs(lo), abs(hi))
    i = bisect.bisect_left(values, lo - e)
    return i < len(values) and values[i] <= hi + e


class _Home:
    """The numbers of one result, ready to be looked in."""

    def __init__(self, rid: str, part: dict):
        self.rid, self.dates, self.sides = rid, set(part.get("dates") or []), dict(part.get("sides") or {})
        self.pairs = sorted((self.sides.pop("of", None) or {}).get("pct") or [])  # the shares that two counts of one group make
        self.signed = {k: sorted(set(part.get(k) or [])) for k in KINDS}
        self.sizes = {k: sorted({abs(x) for x in part.get(k) or []}) for k in KINDS}
        beside = self.sides.pop("beside", None) or {}
        self.itself = {k: sorted(set(part.get(k) or []) - set(beside.get(k) or [])) if beside.get(k) else self.signed[k] for k in KINDS}

    def has(self, f: Figure, sign: int, kinds: tuple[str, ...] | None = None, itself: bool = False) -> bool:
        """`sign` 0: with either sign. `itself`: not as the end of a likely range, nor of the days or the rule it is compared with."""
        lo, hi = _window(f)
        lists, (lo, hi) = (self.itself if itself else self.signed, (lo, hi) if sign > 0 else (-hi, -lo)) if sign else (self.sizes, (lo, hi))
        for k in kinds or {"pct": ("pct", "stat", "frac"), "pts": ("pts",) if re.search(r"percentage|pp", f.raw) else ("pts", "stat"), "usd": ("num", "stat", "pts", "bare") if "cent" in f.raw.lower() else ("num", "stat", "pts")}.get(f.unit, ("num", "bare", "pct", "frac", "stat", "pts")):
            by = 100.0 if f.unit == "pct" and k in ("frac", "any", "withheld") else 1.0
            if _near(lists[k], lo / by, hi / by) or (by != 1.0 and k != "frac" and _near(lists[k], lo, hi)):
                return True
        return False

    def marks(self, side: str, unit: str, ranges: bool = False) -> list[float]:
        """What is held for one side of a pair, the main figure first; `ranges`: also the ends of its likely range and what it is compared with."""
        held = self.sides.get(side) or {}
        return [v for k in (*{"pct": ("pct", "stat"), "pts": ("pts",), "": ("bare", "num")}.get(unit, ("num",)), *(("range",) if ranges else ())) for v in held.get(k) or []]

    def is_for(self, side: str, f: Figure) -> bool:
        lo, hi = _window(f)
        room = 0.05 if f.unit == "pct" else 0.0  # a result's own sentence rounds its share
        return any(lo - room - 1e-9 <= v <= hi + room + 1e-9 for v in (*self.marks(side, f.unit, True), *(self.marks(side, "pts") if not f.unit and not f.whole else ())))

    def fits(self, f: Figure, sides: frozenset, both: frozenset, words: str = "") -> str:
        """Of a figure held here: whether it is held for what the words name ("yes"), only for the opposite ("other"), or cannot be told ("open"):
        a share or a count of one of two outcomes, said in words of which none is known to name an outcome ("51.8% closed on their lows")."""
        if not self.sides:
            return "yes"  # stored before the sides were kept
        named = {side: "yes" if self.is_for(side, f) else "other" if self.is_for(_OTHER[side], f) else "" for side in sides}
        if any(v == "other" for side, v in named.items() if side not in ("trades", "days") and side not in _OUTCOME):
            return "other"
        outcomes = [v for side, v in named.items() if side in _OUTCOME]
        if outcomes and "yes" not in outcomes:  # an amount of dollars or points need not be held for a side; a share or a count of days must be
            return "other" if "other" in outcomes else "open" if f.unit == "pct" or f.whole else "yes"
        if f.unit == "pct" and any(named.get(side) == "" and self.marks(side, "pct") + self.marks(_OTHER[side], "pct") for side in ("broke", "held")):
            return "open"
        if not outcomes and not any(v == "yes" for side, v in named.items() if side not in ("trades", "days")) and _NEUTRAL.sub("", words) and not any(abs(abs(v) - f.value) <= 0.05 for v in self.marks("set", f.unit)):
            lo, hi = _window(f)
            if any(lo - 0.05 <= v <= hi + 0.05 for side in (*_OUTCOME, "broke") for v in self.marks(side, f.unit)):
                return "open"
        untraded = f.whole and named.get("trades") == "" and self.is_for("moments", f)  # 479 moments to enter, of which 474 became a trade
        return "open" if (not outcomes and both & _OUTCOME) or named.get("trades") == "other" or named.get("days") == "other" or untraded else "yes"


def _way(s: _Said, whole: bool = True) -> int:
    """What the words make of an amount written without a sign where the results hold a loss: -1 it is one, +1 they say a gain, 0 they do not say.
    `whole`: also by what the sentence said before the figure's own part ("on calls it lost $4,409 and on puts $9,565")."""
    before, after = (_NO_COSTS.sub(" ", _APART.sub(" ", x)) for x in ((s.titles, "") if s.titles else (s.before, s.after)))
    seen = [(len(before) - m.end(), way) for words, way in ((_MONEY_OUT, -1), (_MONEY_IN, 1)) for m in words.finditer(before)]
    seen += [(m.start(), way) for words, way in ((_MONEY_OUT, -1), (_MONEY_IN, 1)) for m in words.finditer(after)]
    if seen:
        return min(seen)[1]
    if whole and _APART_BY.search(f"{before} {after}"):
        return -1  # "a difference of 10.5 points" says how far, not which way
    earlier = [(m.end(), way) for words, way in ((_A_FELL, -1), (_MONEY_IN, 1)) for m in words.finditer(re.sub(r"\([^()]*\)", " ", s.earlier))] if whole else []
    if earlier and max(earlier)[1] < 0:
        return -1
    return 1 if _SIGNED.search(before) else 0


_THING_BEFORE = re.compile(r"(?:" + _THING.pattern + r")(?:\s*[:=]|\s+(?:was|were|is|are|of|at|c[ao]mes? to|amount(?:ed|s)? to|took|takes|totall?ed|reached|cost|ate|add(?:ed|s)? up to))?\s+" + _HEDGE + "$", re.I)
_THING_AFTER = re.compile(r"\s*(?:(?:of|in|for|is|was|are|were)\s+)?(?:(?:total|all|the|its|trading|max(?:imum)?)\s+)*(?:" + _THING.pattern + r")(?!\s*(?:of|:|=|was|were|came|took))", re.I)


def _named_thing(s: _Said) -> str:
    """What an amount is said to be: the costs, the drawdown; "" when no such word stands directly beside it."""
    m = _THING_BEFORE.search(re.sub(r"\bcosts?\s+(?=(?:about|around|some|only|just|over|almost|nearly|a\s)|$)", " ", _NO_COSTS.sub(" ", _APART.sub(" ", s.before)), flags=re.I)) or _THING_AFTER.match(s.after)
    return m.lastgroup if m else ""


def _year_said(t: str, f: Figure, titles: str) -> str:
    """The one year a figure is said of: the one named in its own part of the sentence, else the last one before it ("2025: -$1,412, 2026: +$2,371")."""
    start, end = _ends(t, *f.at)
    cuts, stop = [c.end() for c in _CUT.finditer(t, start, f.at[0])], _CUT.search(t, f.at[1], end)
    here = set(_YEAR_SAID.findall(titles or f"{t[cuts[-1] if cuts else start:f.at[0]]} | {t[f.at[1]:stop.start() if stop else end]}"))
    before = [] if here or titles else _YEAR_SAID.findall(t, start, f.at[0])
    return here.pop() if len(here) == 1 else before[-1] if before else ""


def _is_share(f: Figure, s: _Said, sides: frozenset) -> bool:
    """A percentage of the trades or the days, and not how far something moved."""
    return f.unit == "pct" and not f.sign and bool(sides & _OUTCOME or _SHARE.match(s.after) or _RATE.search(f"{s.titles} {s.before} {s.after}"))


def _of_all(s: _Said) -> bool:
    """Whether a sentence speaks of all that was tested: it names no year, no group and no condition, so it is about the main figure."""
    rest = f"{s.earlier} {s.titles} {s.before} {s.after}"
    return not re.search(r"\d", rest) and not _PLAIN.sub("", _NET.sub(" ", rest))


def _beside(text: str, f: Figure, plain: list[Figure]) -> Figure | None:
    """The figure a limit is written beside: "more than half of the time (54.6%)", "55.7%, less than 60%"."""
    a, b = _ends(text, *f.at)
    for g in plain:
        between = text[f.at[1]:g.at[0]] if f.at[1] <= g.at[0] < b else text[g.at[1]:f.span[0]] if a <= g.at[0] and g.at[1] <= f.span[0] else None
        if between is not None and re.search(r"[(,:–—-]", between + text[g.at[0]]) and not re.sub(r"\b(?:of|the|its|all|these|those|them|or|so|about|exactly|that is|i\.e\.|which is|at|only|just|and|to be exact|time|times|trades|days|sessions|cases|breaks)\b|[^A-Za-z]", "", between, flags=re.I):
            return g
    return None


def _limit(f: Figure, s: _Said, sides: frozenset, both: frozenset, homes: list[_Home]) -> tuple[str, float | None, set[str]]:
    """Of "more than 50%", "almost half", "under $14,000", "at least 400 trades": ("found", ...) when what is held for it lies there, ("not", the number
    that is held) when it lies on the other side, ("open", ...) when the words or the results do not say of what it is a limit, ("none", ...) when no such
    number is held at all."""
    x, near = f.value, f.bound in ("almost", "past")

    def right(v: float) -> bool:
        lo, hi = _window(f)
        return lo - 1e-9 <= v <= hi + 1e-9 if near else (v > x if f.bound == "more" else v < x) or abs(v - x) <= _exact(f)
    came = _OUTCOME | {"target", "stop"} if f.unit == "pct" else _OUTCOME
    outcomes, others = sides & came, sides - came - {"trades", "days"}
    share = _is_share(f, s, sides) or f.spoken and bool(outcomes)
    kinds = {"pct": ("pct", "stat"), "pts": ("pts",), "usd": ("num",)}.get(f.unit, ("bare",) if f.whole else ("num", "bare", "stat"))
    if not any(h.sizes[k] for h in homes for k in (*kinds, "any", "frac")):
        return "none", None, set()
    if f.spoken and not share or both & _OUTCOME or _DENIED.search(s.before.rstrip() + " "):
        return "open", None, set()
    sign, noun, near_by, said = f.sign or (0 if share or f.whole else _way(s)), next((n for n in ("trades", "days") if n in sides), ""), [], []
    rest, plain = f"{s.earlier} {s.titles} {s.before} {s.after}", _of_all(s)
    for h in homes if outcomes and (share or f.whole) or plain and (f.unit == "usd" and sign or f.whole and noun) else ():
        if f.unit == "usd":
            cash = h.marks("cash", "usd")  # the first is the main amount; one of the other sign is none of what the words say
            held = [abs(v) if v * sign > 0 else -1.0 for v in (*cash[:1], *(v for v in cash if v * sign > 0))]
        else:
            lists = [h.marks(side, f.unit) for side in outcomes or {noun} if h.marks(side, f.unit)]
            held = [v for v in lists[0] if all(any(abs(v - w) <= 0.06 for w in xs) for xs in (*lists[1:], *(h.marks(side, f.unit) for side in others)))] if lists else []
        if held:  # the first is the main figure: a sentence that names no year, no group and no condition is about that one
            fits = [v >= 0 and right(v) for v in held]
            far = near and any((v < x) == (f.bound == "almost") for v in held)  # "slightly fewer than half" of 44.3%: on the right side, but is it slightly
            said.append(("found" if (plain and fits[0]) or outcomes and all(fits) else "not" if held[0] >= 0 and not any(fits) and not far and not _REST.search(rest) else "open", held[0], h.rid))
    if said:
        verdicts = {v for v, _, _ in said}
        if len(verdicts) == 1 and verdicts != {"open"} or outcomes:
            return (verdicts.pop(), said[0][1], {rid for _, _, rid in said}) if len(verdicts) == 1 else ("open", None, set())
    for h in homes:
        values = [v for k in kinds for v in h.signed[k]] + ([100 * v for v in h.signed["frac"]] if f.unit == "pct" else [])
        if f.unit == "usd":
            cash = sorted(abs(v) for v in h.marks("cash", "usd"))
            values = [v for v in values if not h.sides or _near(cash, abs(v), abs(v))]
        elif f.unit == "pct" and not share:  # how far something moved is no share of the trades
            shares = sorted(v for side in _OUTCOME for v in h.marks(side, "pct"))
            values = [v for v in values if not _near(shares, abs(v), abs(v))]
        elif noun and h.marks(noun, ""):
            values = h.marks(noun, "")
        asked = sorted(h.marks("set", f.unit))
        near_by += [(abs(v), h.rid) for v in values if (not sign or v * sign > 0) and not (share and _near(asked, abs(v), abs(v)))]
    room = (_window(f)[1] - _window(f)[0]) if near else 10.0 if share else 0.1 * x
    close = {rid for v, rid in near_by if right(v) and abs(v - x) <= room}
    against = [v for v, _ in near_by if not right(v) and abs(v - x) <= room]
    if close and not against:
        return ("open", None, set()) if outcomes else ("found", None, close)
    if against and not close and not _REST.search(rest) and not any(right(v) and x / 2 <= v <= 2 * x for v, _ in near_by) and (sign or f.whole or share):
        return "not", min(against, key=lambda v: abs(v - x)), set()
    return "open", None, set()


def _phrase(text: str, f: Figure, words: int = 3) -> str:
    """A small count with what it counts: "3 of 4 years"."""
    after = re.split(r"[.!?;,)|\n]", str(text)[f.at[1]:], maxsplit=1)[0]
    return " ".join([f.raw, *after.split()[:words]])


def _as_written(f: Figure, v: float) -> str:
    """A number that is held, written as the answer writes its own."""
    return f"{v:.1f}%" if f.unit == "pct" else f"${v:,.2f}" if f.unit == "usd" else f"{v:.1f} points" if f.unit == "pts" else f"{v:,.0f}" if v == int(v) else f"{v:,.2f}"


def _where(held: list[tuple[str, set[str]]], order: list[str]) -> list[dict]:
    """In which result each figure stands. Many stand in several (two runs of one plan have the same number of trades), so the result that
    holds the most of them is taken first, then the one that holds the most of the others: the fewest results that explain the answer."""
    out, left = {}, [(raw, rids) for raw, rids in held if rids]
    while left:
        best = max((r for r in order if any(r in rids for _, rids in left)), key=lambda r: (sum(r in rids for _, rids in left), -order.index(r)))
        out[best] = list(dict.fromkeys(raw for raw, rids in left if best in rids))[:SHOWN]
        left = [x for x in left if best not in x[1]]
    return [{"id": r, "figures": out[r]} for r in order if r in out]


def figures_check(text: str, tool_numbers: Any) -> dict:
    """What can be said of the figures in an answer, given the numbers of the results the conversation has seen (a pool, this turn's results
    first and then the latest; or the flat list of an old turn):

      checked      how many were looked for
      not_found    those no result holds as written: neither the number, nor with that sign and unit, nor for that side
      sign         of these, the ones a result holds with the other sign (a profit stated where it holds a loss)
      opposite     of these, [{"figure", "held"}]: the ones a result holds only for the opposite (the trades that lost, not those that won)
      side         of these, [{"figure", "held"}]: a limit ("more than 50%") with the number that is held, which lies on its other side
      withheld     of these, the ones only a withheld result holds
      in           [{"id", "figures"}]: in which result the others stand
      not_checked  what is written like a figure and was not decided: small counts and days no result holds, shares in words, and a figure
                   whose side, sign or limit neither the words nor the results settle
      chart        the sentence that speaks of a chart as if it had been seen

    All but the first two are there only when there is something in them."""
    text = str(text or "")
    pool = as_pool(tool_numbers)
    top = _Home("", pool)
    homes = [*(_Home(rid, p) for rid, p in pool["by"].items()), top]
    singles = [_Home(rid, p) for rid, p in pool["rows"].items()]
    known = set().union(*(h.dates for h in (*homes, *singles)))
    years = {d[:4] for d in known}
    checked, missing, withheld, other_sign, opposite, beyond, unsure = 0, [], [], [], [], [], []
    held: list[tuple[str, set[str]]] = []
    limits: list[tuple[Figure, _Said, frozenset, frozenset, str]] = []
    spoken, named = _in_words(_blanked(text))
    dated = [f.at[0] for f in read(text) if f.unit == "date"]
    for f in sorted([*(f for f in read(text) if not any(g.at[0] <= f.at[0] < g.at[1] for g in spoken)), *spoken], key=lambda f: f.at):
        written = " ".join(text[f.at[0]:f.at[1]].split()).strip("()") if f.unit in ("date", "year") else f.raw
        if f.unit == "year":
            if years and not min(years) <= written <= max(years):
                unsure.append(written)
            continue
        if f.unit == "date":
            here = {h.rid for h in (*homes, *singles) if (f.raw in h.dates if f.raw[:4] != "0000" else any(d[4:] == f.raw[4:] for d in h.dates))}
            if here:
                held.append((written, here - {""}))
            elif known and f.raw[:4] != "0000":
                missing.append(written)
            else:
                unsure.append(written)
                continue
            checked += 1
            continue
        a, b = _ends(text, *f.at)
        after, sentence, s = text[f.at[1]:b], text[a:b], _said(text, f)
        sides, both = _sides(s, f)
        size = f.whole and bool(_PART_OF.search(text[a:f.at[0]]))  # "76 of 116": how many there were, and not what came of them
        if size:
            sides, both = sides - _OUTCOME, both - _OUTCOME
        counts, kinds = bool(_COUNTED.match(after)) and not f.sign, None
        if f.whole and counts and not _ON_AVERAGE.search(sentence):  # "3 of 4 years": a count is that count, and no 3.2%
            f, kinds = f._replace(tol=0.0 if f.tol == 0.5 else f.tol), ("bare", "num")
        elif not f.unit and not f.whole and _NOUN.match(after):
            kinds = ("bare", "num", "stat")
        elif f.whole and f.spoken:
            kinds = ("bare", "num")
        # what stands only in the row of one trade or day is looked for when the sentence (or the first line of the table) is about one; how many
        # trades there were is never found there
        places = homes + (singles if (_SINGLE.search(sentence) or any(a <= at < b for at in dated) or _ONE_EACH.search(_table(text, f.at[0])[0])) and not (f.whole and counts) else [])
        if f.spoken and f.unit == "pct" and _OF_AMOUNT.match(after):  # "less than a tenth of the loss" is no share of the trades
            unsure.append(" ".join(text[(f.span or f.at)[0]:f.at[1]].split()))
            continue
        small = f.value < 10 and f.tol in (0.0, 0.5) and f.unit != "pct"  # too small to tell from any other 3
        if small:
            if (f.unit or counts) and (_FEW_OF_FEW.match(after) or not any(h.has(f, f.sign, kinds) for h in places)):
                unsure.append(_phrase(text, f))
            continue
        pair = _K_OF_N.match(text, f.at[0]) if f.whole and not f.bound else None
        share = _share_of(pair) if pair else None
        if share is not None and share != 100.0 and any(h.pairs for h in homes) and not any(_near(vs, share - 0.06, share + 0.06) for h in homes for vs in (h.pairs, h.signed["pct"])):
            unsure.append(_phrase(text, f))  # both numbers may be held, and not of one group
            continue
        if f.bound == "most":
            if sides & (_OUTCOME | {"target", "stop"}) or re.match(r"\s*[(\[]", after):  # "most of them (41.7%)"
                limits.append((f._replace(bound="more"), s, sides, both, "most"))
            continue
        limit = f.bound in ("more", "less") or f.bound in ("almost", "past") and f.unit == "pct" and not f.sign
        phrase = " ".join(text[f.span[0]:f.at[1]].split()) if limit else f.raw
        look = f._replace(tol=_exact(f), bound="") if limit else f
        across = limit and f.whole and phrase.lower().startswith("over ") and any(h.has(look, 0, k) for h in homes for k in (kinds, ("withheld",)))
        if across:  # "over 474 trades" is said of what came of them all
            limit, sides, both, phrase = False, sides & {"trades", "days"}, frozenset(), f.raw
        way = f.sign
        if way < 0 and f.unit in ("", "pts") and f.raw[0] in "-−–" and any(abs(v - f.value) <= 1e-9 for h in homes for v in h.marks("set", "pts")):
            way = 1  # "+40 before -20": the stop that was asked for, 20 points away
        if not way and not any(h.has(look, 1, kinds, True) for h in places) and any(h.has(look, -1, kinds) for h in places) and not (_BESIDE.search(sentence) and any(h.has(look, 1, kinds) for h in places)):
            way = _way(s)  # written without a sign, and held as a loss only
            if not way and not limit:
                unsure.append(phrase)
                continue
        # the words that must name an outcome when the results hold it for one: not of a size ("102 of 210 days"), nor of an amount
        words = f"{s.titles} {s.before} {_OF_CASES.sub('', s.after, count=1)}" if not way and (f.unit == "pct" or f.whole and not size and not _UNITS.match(s.after)) else ""
        words = f"{words} {s.earlier}" if words and not s.titles and not _NEUTRAL.sub("", words) else words
        fit = {h.rid: h.fits(look, sides, both, words) for h in places if h.has(look, way or 1, kinds)}
        if f.unit == "usd" and not way and _RISKED.search(re.split(r"\d\s?%?", s.before)[-1]) and not any(h.has(look, -1, kinds) for h in places):  # held as a gain, and said to be a loss
            fit = {rid: "open" for rid in fit}
        elif f.unit == "usd" and not way and fit and not any(h.has(look, -1, kinds) for h in places) and not _MONEY_IN.search(told := f"{s.titles} {s.before} {s.after}") and _OF_MONEY.sub("", told):
            fit = {rid: "open" if v == "yes" and any(abs(c - f.value) <= f.tol for h in places if h.rid == rid for c in h.marks("cash", "usd")) else v for rid, v in fit.items()}  # "it squandered $959.24"
        if f.unit in ("usd", "pct") and (thing := _named_thing(s)):  # "costs were $9,565", which is what the puts lost
            fit = {h.rid: "open" if fit[h.rid] == "yes" and h.marks(thing, f.unit) and not any(abs(v - f.value) <= f.tol + 1e-9 for v in h.marks(thing, f.unit)) else fit[h.rid] for h in places if h.rid in fit}
        if "yes" in fit.values() and (year := _year_said(text, f, s.titles)):  # "2025 rescued it: +$2,371", which is what 2026 made
            fit = {h.rid: "open" if fit[h.rid] == "yes" and h.marks(year, f.unit) and not any(abs(v - f.value) <= f.tol + 1e-9 for v in h.marks(year, f.unit)) else fit[h.rid] for h in places if h.rid in fit}
        happened = _is_share(f, s, sides) or f.whole and counts and not _PART_OF.search(s.before)  # how often it did, and not out of how many
        if limit and _is_share(f, s, sides):  # "more than 60% of the time", when 60% is what was asked, or what one part of it did
            fit = {}
        if happened and (_NOT_SO if s.own else _WRONG).search(f"{s.before} {s.after}"):
            fit = {rid: "open" if v == "yes" else v for rid, v in fit.items()}
        if "yes" in fit.values() and not (f.span[1] > f.at[1] or f.span[0] < f.at[0] and not f.bound) and not _BESIDE.search(f"{s.titles} {sentence}"):  # "it closed higher 52.1% of the time" was so on the other days
            fit = {h.rid: "open" if fit[h.rid] == "yes" and not h.has(look, way or 1, kinds, True) else fit[h.rid] for h in places if h.rid in fit}
        if "yes" in fit.values() and not s.titles:  # "the puts did better than the calls, but both lost: -$4,542 against -$9,713": which of the two is which is not said
            here_said = {m.lastgroup for m in _SIDE.finditer(sentence)}
            opened = s.before if text[f.at[0]] in "([" else _CUT.split(s.earlier.rstrip(" ([*_"))[-1] if re.search(r"[(\[]\s*$", s.earlier) else ""
            close_by = {m.lastgroup for m in _SIDE.finditer(opened)}  # "calls lost $4,409.59 (32.6% winners)": the figure in the bracket is of what stands before it
            for pair in (pair for pair in _GROUPS if here_said & set(pair) and not sides & set(pair)):
                if len(own_side := close_by & set(pair)) == 1 and any(h.is_for(next(iter(own_side)), look) for h in places if h.rid in fit):
                    continue
                told = here_said & set(pair)  # when the sentence names one of the two only, what is held for the other one alone is not of it, unless it is what that one is compared with
                if len(told) == 1 and re.search(r"\b(?:against|versus|vs\.?|compared (?:with|to)|than)\s+(?:(?:the|only|just|about)\s+)*$", text[a:f.at[0]], re.I):
                    continue
                fit = {h.rid: "open" if fit[h.rid] == "yes" and len(of := {x for x in pair if h.is_for(x, look)}) == 1 and (len(told) == 2 or not of & told) else fit[h.rid] for h in places if h.rid in fit}
        if happened and f.whole and (ways := sides & {"target", "stop"}):  # "the target was hit first on 17 days", when the results hold other counts for it
            fit = {h.rid: "open" if fit[h.rid] == "yes" and any(h.marks(x, "") for x in ways) and not any(h.is_for(x, look) for x in ways) else fit[h.rid] for h in places if h.rid in fit}
        if f.unit == "pct" and not limit and sides & _OUTCOME and not (f.span[1] > f.at[1] or f.span[0] < f.at[0] and not f.bound) and _of_all(s) and not re.search(r"\bon all\b", sentence, re.I):  # "it won 60% of the time": of all trades 55.7%, only of one year's 59.6%
            lo, hi = _window(f)
            for h in places:
                main = [xs[0] for side in sides & _OUTCOME if (xs := h.marks(side, "pct"))]
                if fit.get(h.rid) == "yes" and main and not any(lo <= v <= hi for v in main):
                    fit[h.rid] = "open"
        here = {rid for rid, v in fit.items() if v == "yes"} or ({""} if top.has(look, 0, ("any",)) else set())
        if here:
            checked += 1
            held.append((phrase, here - {""}))
        elif limit and not _LIMIT.match(after):
            limits.append((f, s, sides, both, phrase))
        elif "open" in fit.values():
            unsure.append(phrase)
        elif fit:  # held, and only for the opposite
            checked += 1
            missing.append(phrase)
            side = next(x for x in sides if any(h.rid in fit and not h.is_for(x, look) and h.is_for(_OTHER[x], look) for h in places))
            opposite.append({"figure": phrase, "held": _OTHER[side]})
        elif f.spoken or text[b:b + 1] == "?":
            unsure.append(phrase)
        elif f.unit == "pct" and _LIMIT.match(after):
            unsure.append(_phrase(text, f, 2))
        elif (f.unit == "pts" and any(h.has(f, 0, ("num",)) for h in places)  # held as an amount: points or dollars, that is not said
              or not f.unit and f.value < 1 and "." in f.raw and any(h.has(f._replace(value=100 * f.value, tol=100 * f.tol), 0, ("pct",)) for h in homes)  # 0.469, held as 46.9%
              or f.unit == "pct" and f.value in (90.0, 95.0, 99.0) and _SURE.search(sentence)):  # how sure a range is
            unsure.append(phrase)
        else:
            checked += 1
            missing.append(phrase)
            if way and any(h.has(f, -way, kinds) for h in places):
                other_sign.append(phrase)
            elif any(h.has(f, 0, ("withheld",)) for h in (*homes, *singles)):
                withheld.append(phrase)
    about = {rid for _, rids in held for rid in rids}  # the results the answer's plain figures stand in: its limits are said of these
    exact = [f for f in read(text) if f.unit == "pct" and not f.bound and f.raw not in missing and any(h.has(f, f.sign or 1) for h in homes)]
    for f, s, sides, both, phrase in limits:
        g = _beside(text, f, exact) if f.unit == "pct" else None
        if g:  # it stands beside the figure it is a limit of
            lo, hi = _window(f) if f.spoken and f.bound in ("almost", "past") else (f.value - _exact(f), float("inf")) if f.bound in ("more", "past", "most") else (0.0, f.value + _exact(f))
            phrase = f.raw if phrase == "most" else phrase
            checked += 1
            if lo <= g.value <= hi:
                held.append((phrase, set()))
            else:
                missing.append(phrase)
                beyond.append({"figure": phrase, "held": g.raw})
            continue
        verdict, v, rids = _limit(f, s, sides, both, [h for h in homes if h.rid in about])
        if verdict == "none":
            verdict, v, rids = _limit(f, s, sides, both, homes)
        start, end = _ends(text, *f.at)
        if verdict == "not" and (_SUPPOSED.search(text[start:end]) or text[end:end + 1] == "?" or f.sign and _CONDITION.search(text[start:f.span[0]])):
            verdict = "open"  # "it would have to win more than 35% of the time": what is asked or needed is not what was
        if verdict == "open" or verdict == "none" and f.spoken:
            if phrase != "most":
                unsure.append(phrase)
            continue
        phrase = f.raw if phrase == "most" or verdict == "none" else phrase
        checked += 1
        if verdict == "found":
            held.append((phrase, rids - {""}))
        else:
            missing.append(phrase)
            if verdict == "not":
                beyond.append({"figure": phrase, "held": _as_written(f, v)})
    unsure = list(dict.fromkeys([*unsure, *(raw for raw, _ in named)]))
    unsure = [u for i, u in enumerate(unsure) if not any(f" {' '.join(u.split()[:2])} " in f" {v} " for v in unsure[:i])]  # "4 years in" is in "3 of 4 years"
    out: dict = {"checked": checked, "not_found": list(dict.fromkeys(missing))[:SHOWN]}
    more = {"sign": other_sign, "opposite": opposite, "side": beyond, "withheld": withheld, "not_checked": unsure, "in": _where(held, list(dict.fromkeys(h.rid for h in (*homes, *singles) if h.rid)))}
    out.update({k: v if k == "in" else [x for i, x in enumerate(v) if x not in v[:i]][:SHOWN] for k, v in more.items() if v})
    chart = _CHART.search(text)
    if chart:
        out["chart"] = " ".join(chart.group(0).split())[:200]
    return out
