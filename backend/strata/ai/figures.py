"""The check of the figures written in an answer (V14; until then a part of claude_code.py).

An answer may only state figures that Strata calculated. This module reads the figures out of the answer's text, with the sign and the
unit its words give them ("a $7,747 profit" is +7,747 dollars, "44.4 percentage points" is no percentage), and looks for each among the
numbers of the results the conversation has seen. Those are kept PER RESULT, so that the page can say in which one a figure stands.

What it says is only this: the figure stands there, with that sign and that unit, to the precision written. It does not say that it is
stated of the right thing. What it did not look at, or could not tell, it lists (`not_checked`), so that silence is not taken for a
clean answer. It informs the reader and never changes the answer.

RULE is kept with every turn that is checked: turns stored without it were checked by the rule before V14."""
from __future__ import annotations

import bisect
import re
from collections import deque
from datetime import date
from typing import Any, Iterator, NamedTuple

RULE = 2
NUMBERS_PER_TURN = 50_000
SHOWN = 12  # figures named in each list of a check

# The kinds of number a result holds: `pct` percentages, `pts` points, `frac` fractions (0.41 for 41%), `stat` a study's statistics (in the unit
# of what was measured: a percentage, or not), `num` amounts and every other number, `bare` counts and ratios (never dollars), `withheld` the
# values of a withheld result (they failed a check and are no answer), `any` numbers of turns stored before kinds were kept (no sign)
KINDS = ("pct", "pts", "frac", "stat", "num", "bare", "withheld", "any")
_NAMES = frozenset({"result_id", "previous_result", "id", "ids", "batch", "seq", "session", "trade", "row", "index", "uses", "consulted", "seconds", "offset", "limit", "page",
                    "created", "engine_version"})  # JSON keys whose value names or times something: an id, the order of a trade, how long it took
_PCT_KEY = re.compile(r"percent|pct|interval|_rate\b|^rate$", re.I)
_PTS_KEY = re.compile(r"points", re.I)
_FRAC_KEY = re.compile(r"fraction|share|probability", re.I)
_STAT_KEY = re.compile(r"^(?:mean|median|std|min|max|low|high|p\d+|percentiles|mean_interval_95)$", re.I)
_BARE_KEY = re.compile(r"^(?:n|k|total|count|units|contracts|quantity|minutes|days|sessions|trades|winners|losers|wins|hits|misses|selected)$|factor|ratio|_(?:days|sessions|trades|count|minutes)$|^p_|_p_value$|^t$|t_stat", re.I)
_LOSS_KEY = re.compile(r"loss|loser|drawdown|risk|cost|commission|slippage|fees|premium|debit|paid", re.I)  # a positive number under such a name is money lost or paid: it is found with either sign
ROW_TOOLS = ("get_trades", "get_trade", "get_rows", "get_bars", "chart_data")  # single trades, days and bars: looked at for a sentence about one of them only
RESULT_ID = re.compile(r"^[0-9a-f]{12}$")


# ----------------------------------------------------------------------------- the numbers of the results
def new_pool() -> dict:
    """The numbers a check compares an answer with: by kind; the dates; and the same again for each result (`by`) and for the single trades
    and days read of it (`rows`). What stands at the top belongs to no result (what data is stored, a comparison)."""
    return {**{k: [] for k in KINDS}, "dates": [], "by": {}, "rows": {}}


def _part(numbers: Any, into: dict) -> dict:
    for k in KINDS:
        into[k].extend(float(x) for x in numbers.get(k) or [] if isinstance(x, (int, float)) and not isinstance(x, bool))
    into["dates"].extend(str(d) for d in numbers.get("dates") or [])
    return into


def _one() -> dict:
    return {**{k: [] for k in KINDS}, "dates": []}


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
    return out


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
    stack: deque = deque([(obj, "", "", False, "", False)])  # value, its key, the key above, withheld, whose, a single trade or day
    while stack and left > 0:
        x, key, above, withheld, owner, single = stack.popleft()
        if isinstance(x, bool) or x is None:
            continue
        if isinstance(x, (int, float)):
            if x != x or abs(x) == float("inf"):
                continue
            to, left, v = at(owner, single), left - 1, float(x)
            kind = ("withheld" if withheld else "pct" if _PCT_KEY.search(key) else "pts" if _PTS_KEY.search(key) else "frac" if _FRAC_KEY.search(key)
                    else "stat" if _STAT_KEY.match(key) else "bare" if _BARE_KEY.search(key) else "num")
            to[kind].append(abs(v) if withheld else v)
            if v > 0 and not withheld and (_LOSS_KEY.search(key) or _LOSS_KEY.search(above)):
                to[kind].append(-v)
        elif isinstance(x, str):
            to = at(owner, single)
            for f in read(x):
                left -= 1
                if f.unit == "date":
                    to["dates"].append(f.raw)
                    continue
                kind = "withheld" if withheld else {"pct": "pct", "pts": "pts", "usd": "num"}.get(f.unit, "bare")
                to[kind].append(f.value if withheld else -f.value if f.sign < 0 else f.value)
                # "at least 1% below", "after $2,431.04 of costs": what a result's own sentence does not sign cannot contradict a sign
                if not f.sign and not withheld and (kind == "pct" or f.unit == "usd" and _MONEY_OUT.search(_around(x, *f.at)[2])):
                    to[kind].append(-f.value)
        elif isinstance(x, dict):
            whose = x["result_id"] if isinstance(x.get("result_id"), str) and RESULT_ID.match(x["result_id"]) else owner
            for k, v in x.items():
                k = str(k)
                if k in _NAMES and not isinstance(v, (dict, list)):
                    continue
                if x is obj and k == "figures" and compared:
                    for name, vals in v.items():
                        each = isinstance(vals, list) and len(vals) == len(compared)
                        stack.extend((y, str(name), k, withheld, str(compared[i]) if each else owner, False) for i, y in enumerate(vals if each else [vals]))
                    continue
                stack.append((v, k, key, withheld or k == "unconfirmed", whose, single or (rows and (isinstance(v, list) or k == "trade"))))
        elif isinstance(x, (list, tuple)):
            stack.extend((v, key, above, withheld, owner, single) for v in x)
    return pool


# ----------------------------------------------------------------------------- the figures of a text
class Figure(NamedTuple):
    raw: str         # as written ("$7,747"); of a date, the day as 2025-01-02
    value: float     # its size
    tol: float       # how far a number may be from it to be the one written: half of its last digit
    unit: str        # pct | pts | usd | "" | date | year | words
    sign: int        # -1 or +1 when the text says so, else 0
    whole: bool      # written without decimals and without a unit: a count
    at: tuple        # where it stands in the text


_BLANK = (  # what holds digits and is no figure
    re.compile(r"\]\([^)\s]*\)"), re.compile(r"https?://\S+|(?<![\w.])/[rcbg]/\S+"), re.compile(r"\b[0-9a-f]{12}\b"), re.compile(r"(?m)^\s*\d+[.)]\s"),
    re.compile(r"\bS&P\s?500\b|\bNasdaq[- ]100\b|\bRussell[- ]2000\b|\bDow(?: Jones)?[- ]30\b|\b0DTE\b", re.I),
    re.compile(r"\b9[059]\s?(?:%|per\s?cent)[- ](?:confidence|interval|range|certain|sure|CI)\b|\b[15]\s?(?:%|per\s?cent)[- ](?:significance\s+)?level\b", re.I),  # the name of a test, not its outcome
    re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?(?:\s?[AaPp]\.?[Mm]\b\.?)?"))
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_MONTH = (r"(?P<{}>January|February|March|April|May|June|July|August|September|October|November|December"
          r"|Jan\.?|Feb\.?|Mar\.?|Apr\.?|Jun\.?|Jul\.?|Aug\.?|Sept?\.?|Oct\.?|Nov\.?|Dec\.?)(?![a-z])")
_D = r"(?:3[01]|[12]\d|0?[1-9])(?:st|nd|rd|th)?"
_ISO = re.compile(r"(?<![\w-])(?P<y>\d{4})-(?P<m>\d{2})-(?P<d>\d{2})(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})?)?(?!\w)")
_DAY_FIRST = re.compile(r"(?<![\w.,$%\-−])(?:(?P<d0>" + _D + r")\s?[-–—]\s?)?(?P<d>" + _D + r")(?:\s+of)?\s+" + _MONTH.format("m") + r"(?:,?\s+(?P<y>(?:19|20)\d{2})\b)?")
_MONTH_FIRST = re.compile(r"\b" + _MONTH.format("m") + r"\s+(?P<d>" + _D + r")(?![\d:%]|[.,]\d)(?:,?\s+(?P<y>(?:19|20)\d{2})\b)?")
_SLASHED = re.compile(r"(?<![\w./])(?P<a>\d{1,2})[./](?P<b>\d{1,2})[./](?P<y>(?:19|20)\d{2})(?![\w/])")
_NUMBER = re.compile(
    r"(?<![\w.])(?P<open>\()?(?P<s1>[-−–+])?(?P<usd>\$)?(?P<s2>[-−–+])?(?P<whole>\d{1,3}(?:,\d{3})+|\d+)(?P<frac>\.\d+)?"
    r"(?P<scale>\s(?:thousand|million|billion)\b|\s?bn\b|[kKMB](?!\w))?"
    r"(?P<unit>\s?%|\s?(?:percentage[ -]points?|basis points?|per\s?cent|percent|dollars?|cents?|points?|bps|pts?|pp|USD|R)(?!\w)|\s?[xX×](?!\w))?(?!\w)(?P<close>\))?")
_SCALE = {"k": (1e3, 3), "thousand": (1e3, 3), "m": (1e6, 6), "million": (1e6, 6), "b": (1e9, 9), "bn": (1e9, 9), "billion": (1e9, 9)}

# ---- a sign said in words, close before the number or close behind it
_HEDGE = (r"(?:(?:about|around|roughly|nearly|almost|approximately|over|under|some|another|a further|only|just|exactly|a total of|as much as|up to|at least|at most|more than|less than"
          r"|an average of|on average|a net|net|a)\s+)*")
_LINK = r"[^.;:!?\d$]{0,30}?(?:\s*[:=]|\s(?:was|were|is|are|of|came to|comes to|totall?ed|reached))\s+"
_LOST = re.compile(r"(?:\b(?:lost|lose|loses|losing|down|fell|falls|dropped|declined|gave back|(?:g[ai]ve[sn]?|giving|ate|eats?|eaten|eating|used?|uses|using|took|takes?|taken|burn(?:s|t|ed)?) up)(?:\s+by)?\s+|(?<!stop )(?<!stop-)\bloss(?:es)?\b" + _LINK + ")" + _HEDGE + "$", re.I)
_MADE = re.compile(r"(?:\b(?:made|make|makes|making|gained|gains|earned|earns|won|returned|returns|netted|yielded|banked|ahead|up|rose)(?:\s+by)?\s+|\b(?:profit|gain)s?\b"
                   + _LINK + ")" + _HEDGE + "$", re.I)
_A_LOSS = re.compile(r"\s*(?:-|\s)?(?:(?:net|gross|total|overall|average)\s+)?(?:loss(?:es)?\b|in the red\b|under\s?water\b|down\b(?!\s+(?:to|from|by)\b))", re.I)
_A_GAIN = re.compile(r"\s*(?:-|\s)?(?:(?:net|gross|total|overall|average)\s+)?(?:profits?\b|gains?\b|in the (?:green|black)\b|in profit\b|ahead\b)", re.I)
# a percentage is signed by a word of change only: "lost 36% of its trades" says how many, not how far
_FELL = re.compile(r"\b(?:fell|falls?|fallen|falling|dropped|drops?|declined|declines?|slid|sank|slipped|lost|loses|down|loss of)(?:\s+(?:by|of))?\s+" + _HEDGE + "$", re.I)
_ROSE = re.compile(r"\b(?:rose|rises?|risen|rising|gained|gains?|climbed|climbs?|jumped|advanced|up|returned|returns|profit of)(?:\s+(?:by|of))?\s+" + _HEDGE + "$", re.I)
_A_FALL = re.compile(r"\s*(?:-|\s)?(?:drops?|declines?|falls?|loss|sell-?off|slide|down)\b", re.I)
_A_RISE = re.compile(r"\s*(?:-|\s)?(?:rises?|gains?|rally|advance|jump|increase|profit)\b", re.I)
_SHARE = re.compile(r"\s+of\b|\s+(?:profitable|winners|losers)\b", re.I)
_COUNTED = re.compile(r"\s*(?:-|\s)?(?:of\b|out of\b|in\b|more\b|fewer\b|(?:\w+\s)?(?:trades?|sessions?|days?|times|positions?|contracts?|entries|weeks|months|years|points of)\b)", re.I)
_ON_AVERAGE = re.compile(r"\b(?:average|typical\w*|mean|median|per|each|every)\b|\ban? (?:day|week|month|year|trade|session)\b", re.I)
_ROUGHLY = re.compile(r"(?:\b(?:about|around|roughly|nearly|almost|approximately|over|under|some|more than|less than|close to)\s+|~\s?)$", re.I)
_LIMIT = re.compile(r"[- ]or[- ](?:more|less|higher|lower|better|worse|above|below)\b", re.I)  # "a drop of 1% or more": the question's own limit
_SAID_OF = re.compile(r"(?:\b(?:was|were|is|are|of|came to|comes to)|[:=|])\s+" + _HEDGE + "$", re.I)
_MONEY_OUT = re.compile(r"\b(?:loss|losses|lost|loses?|losing|losers?|negative|minus|below|red|down|cost|costs|costing|fell|falls?|drawdown|worse|worst|stop|risk\w*|fees?|commissions?|slippage|paid|pays?|premium|debit"
                        r"|spent|smaller|less|reduc\w+|cut|cuts|short of|gave back|gives? back)\b", re.I)

# ---- figures in words
_ONES = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen")
_TENS = ("twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")
_WORDS = {**{w: i + 1 for i, w in enumerate(_ONES)}, **{t: 10 * (i + 2) for i, t in enumerate(_TENS)},
          **{f"{t} {o}": 10 * (i + 2) + j + 1 for i, t in enumerate(_TENS) for j, o in enumerate(_ONES[:9])}}
_WORD = r"(?:(?:" + "|".join(_TENS) + r")(?:[- ](?:" + "|".join(_ONES[:9]) + r"))?|" + "|".join(sorted(_ONES, key=len, reverse=True)) + r")"
_WORD_PCT = re.compile(r"\b(" + _WORD + r")\s+per\s?cent\b", re.I)
_WORD_OF = re.compile(r"\b(?!one of\b)(" + _WORD + r")\s+(?:times\s+)?(?:out of|in|of)\s+(?:every\s+)?(" + _WORD + r")\b", re.I)
_WORD_ALONE = re.compile(r"\b((?:" + "|".join(_TENS) + r")(?:[- ](?:" + "|".join(_ONES[:9]) + r"))?|" + "|".join(sorted(_ONES[9:], key=len, reverse=True)) + r")\b", re.I)
_PARTS = {"third": 3, "quarter": 4, "fourth": 4, "fifth": 5, "sixth": 6, "eighth": 8, "tenth": 10}
_FRACTION = re.compile(r"\b(?P<n>one|two|three|four|a)[- ](?P<of>thirds?|quarters?|fourths?|fifths?|sixths?|eighths?|tenths?)(?=\s+of\b)|\bhalf(?=\s+(?:of\b|the\b|its\b|all\b))", re.I)
_TIMES = re.compile(r"\b(?:doubled|tripled|quadrupled|halved)\b", re.I)
_YEAR = re.compile(r"(?:19|20)\d{2}")


def _word(s: str) -> int:
    return _WORDS[re.sub(r"[-\s]+", " ", s.lower())]


def _day(y: Any, m: Any, d: Any) -> str | None:
    try:
        return date(int(y), int(m), int(re.sub(r"\D", "", str(d)))).isoformat()
    except ValueError:
        return None


def _around(t: str, a: int, b: int) -> tuple[str, str, str]:
    """(the sentence before a figure, what follows it, the sentence whole)."""
    ends = [m.end() for m in re.finditer(r"[.!?;](?=\s)|\n|\|", t[:a])]
    start = ends[-1] if ends else 0
    stop = re.search(r"[.!?;](?=\s|$)|\n|\|", t[b:])
    end = b + stop.start() if stop else len(t)
    return t[start:a], t[b:end], t[start:end]


def _table(t: str, at: int) -> tuple[str, str]:
    """Of a figure in a table: the table's first line and its own row, which say what it is. Nothing anywhere else."""
    a, b = t.rfind("\n", 0, at) + 1, t.find("\n", at)
    row = t[a:b if b >= 0 else None]
    if row.count("|") < 2:
        return "", ""
    while a > 0 and "|" in t[(up := t.rfind("\n", 0, a - 1) + 1):a]:
        a = up
    return t[a:t.find("\n", a) if "\n" in t[a:] else None], row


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
    """($7,747), as accounts write a loss; "1,385 of 2,720 sessions (2,720)" is none."""
    return bool(m["open"] and m["close"] and (m["usd"] or ("," in m["whole"] and re.search(r"(?:^|[:=|]|\b(?:was|were|is|of|net|result|total))\s*$", before, re.I))))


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
    if not unit and _COUNTED.match(after):
        return 0  # "lost 186 of 247": how many
    if _LOST.search(before) or _A_LOSS.match(after):
        return -1
    if _MADE.search(before) or _A_GAIN.match(after):
        return 1
    # "The average trade was $78.25", or "| Net | $78.25 |", with no word of a loss near it, says a profit
    return 1 if unit == "usd" and (table or _SAID_OF.search(before)) and not _MONEY_OUT.search(table or sentence) else 0


def read(text: Any) -> list[Figure]:
    """The figures a text states, in its order."""
    t, out = str(text or ""), []
    for p in _BLANK:
        t = p.sub(lambda m: " " * len(m.group(0)), t)
    t = _dates(t, out)
    for m in _WORD_PCT.finditer(t):
        out.append(Figure(m.group(0), float(_word(m.group(1))), 0.5, "pct", 0, False, m.span()))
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
        before, after, sentence = _around(t, m.start(), m.end())
        raw = m.group(0).strip() if _bracketed(m, before) else m.group(0).strip().strip("()")
        plain = not m["frac"] and not scale and not unit
        if plain and not kind and not m["s1"] and _YEAR.fullmatch(m["whole"]):
            out.append(Figure(raw, value, 0.0, "year", 0, False, m.span()))
            continue
        tol = 0.5 * 10 ** (-decimals)
        if not m["frac"] and not scale and _ROUGHLY.search(before):  # "about $9,800", "nearly $8,000", "about 45%": round on purpose
            digits = m["whole"].replace(",", "")
            tol = max(tol, 2.0 if kind == "pct" and value % 5 == 0 else min(0.5 * 10 ** (len(digits) - len(digits.rstrip("0"))), 0.07 * value))
        out.append(Figure(raw, value, tol, kind, _sign(m, kind, before, after, sentence, " ".join(_table(t, m.start())).strip()), plain and not kind, m.span()))
    return sorted(out, key=lambda f: f.at)


def _in_words(text: str) -> list[tuple[str, float | None, float | None]]:
    """Figures written in words: (as written, the percentage it says, or the count it says; neither for "doubled")."""
    out: list = []

    def put(m: re.Match, share: float | None = None, count: float | None = None) -> str:
        out.append((" ".join(m.group(0).split()), share, count))
        return " " * len(m.group(0))
    t = _WORD_PCT.sub(lambda m: " " * len(m.group(0)), text)
    t = _WORD_OF.sub(lambda m: put(m, share=100 * _word(m.group(1)) / _word(m.group(2))) if _word(m.group(1)) < _word(m.group(2)) else m.group(0), t)
    t = _FRACTION.sub(lambda m: put(m, share=100 * {"two": 2, "three": 3, "four": 4}.get(m["n"].lower(), 1) / _PARTS[m["of"].lower().rstrip("s")] if m["of"] else 50.0), t)
    t = _TIMES.sub(put, t)
    _WORD_ALONE.sub(lambda m: put(m, count=float(_word(m.group(1)))), t)
    return out


# ----------------------------------------------------------------------------- the check
_SINGLE = re.compile(r"\b(?:trade|day|session|entry|entered|exit|exited|bought|sold|filled|strike|expired|worst|best|largest|smallest|biggest|single)\b", re.I)
_ONE_EACH = re.compile(r"\b(?:trade|day|date|session)\b", re.I)  # the first line of a table with one day or trade in each row
_FEW_OF_FEW = re.compile(r"\s*(?:out of|of|in)\s+\d\b(?![.,]?\d|\s?%)", re.I)  # "3 of 4 months": a result holds some 3, which says nothing
_CHART = re.compile(r"[^.!?\n]*(?:\b(?:chart|graph|plot|curve|picture)s?\s+(?:above|below|shows?|makes?|reveals?|looks?|illustrates?|confirms?|tells?)\b"
                    r"|\b(?:see|seen|shown|visible|displayed|plotted|looking)\s+(?:\w+\s+){0,3}?(?:in|on|at|from)\s+the\s+(?:\w+\s+){0,3}?(?:chart|graph|plot|curve|picture|figure)s?\b"
                    r"|\b(?:in|on|from) the (?:chart|graph|plot|picture)s? (?:above|below)\b)[^.!?\n]*[.!?]?", re.I)


class _Home:
    """The numbers of one result, ready to be looked in."""

    def __init__(self, rid: str, part: dict):
        self.rid, self.dates = rid, set(part.get("dates") or [])
        self.signed = {k: sorted(set(part.get(k) or [])) for k in KINDS}
        self.sizes = {k: sorted({abs(x) for x in part.get(k) or []}) for k in KINDS}

    def has(self, f: Figure, sign: int, kinds: tuple[str, ...] | None = None) -> bool:
        """`sign` 0: with either sign."""
        tol = f.tol + 1e-9 * max(1.0, f.value)
        lists, x = (self.signed, sign * f.value) if sign else (self.sizes, f.value)
        for k in kinds or {"pct": ("pct", "stat", "frac"), "pts": ("pts",) if re.search(r"percentage|pp", f.raw) else ("pts", "stat", "num"), "usd": ("num", "stat", "pts")}.get(f.unit, ("num", "bare", "pct", "frac", "stat", "pts")):
            by = 100.0 if f.unit == "pct" and k in ("frac", "any", "withheld") else 1.0
            if _near(lists[k], x / by, tol / by) or (by != 1.0 and k != "frac" and _near(lists[k], x, tol)):
                return True
        return False


def _near(values: list[float], x: float, tol: float) -> bool:
    i = bisect.bisect_left(values, x - tol)
    return i < len(values) and values[i] <= x + tol


def _phrase(text: str, f: Figure, words: int = 3) -> str:
    """A small count with what it counts: "3 of 4 years"."""
    after = re.split(r"[.!?;,)|\n]", str(text)[f.at[1]:], maxsplit=1)[0]
    return " ".join([f.raw, *after.split()[:words]])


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
      not_found    those no result holds as written: neither the number, nor with that sign and unit
      sign         of these, the ones a result holds with the other sign (a profit stated where it holds a loss)
      withheld     of these, the ones only a withheld result holds
      in           [{"id", "figures"}]: in which result the others stand
      not_checked  what is written like a figure and was not decided: shares and counts in words, small counts and days no result holds
      chart        the sentence that speaks of a chart as if it had been seen

    The last five are there only when there is something in them."""
    text = str(text or "")
    pool = as_pool(tool_numbers)
    top = _Home("", pool)
    homes = [*(_Home(rid, p) for rid, p in pool["by"].items()), top]
    singles = [_Home(rid, p) for rid, p in pool["rows"].items()]
    known = set().union(*(h.dates for h in (*homes, *singles)))
    years = {d[:4] for d in known}
    checked, missing, withheld, other_sign, unsure = 0, [], [], [], []
    held: list[tuple[str, set[str]]] = []
    for f in read(text):
        written = " ".join(text[f.at[0]:f.at[1]].split()) if f.unit in ("date", "year") else f.raw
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
        _, after, sentence = _around(text, *f.at)
        counts, kinds = bool(_COUNTED.match(after)), None
        if f.whole and counts and not _ON_AVERAGE.search(sentence):  # "3 of 4 years": a count is that count, and no 3.2%
            f, kinds = f._replace(tol=0.0 if f.tol == 0.5 else f.tol), ("bare", "num")
        # what stands only in the row of one trade or day is looked for when the sentence (or the first line of the table) is about one; how many
        # trades there were is never found there
        places = homes + (singles if (_SINGLE.search(sentence) or _ONE_EACH.search(_table(text, f.at[0])[0])) and not (f.whole and counts) else [])
        small = f.value < 10 and f.tol in (0.0, 0.5) and f.unit != "pct"  # too small to tell from any other 3
        here = {h.rid for h in places if h.has(f, f.sign, kinds)} or ({""} if top.has(f, 0, ("any",)) else set())
        if small:
            if (f.unit or counts) and (not here or _FEW_OF_FEW.match(after)):
                unsure.append(_phrase(text, f))
        elif here:
            checked += 1
            held.append((f.raw, here - {""}))
        elif f.unit == "pct" and _LIMIT.match(after):
            unsure.append(_phrase(text, f, 2))
        else:
            checked += 1
            missing.append(f.raw)
            if f.sign and any(h.has(f, -f.sign) for h in places):
                other_sign.append(f.raw)
            elif any(h.has(f, 0, ("withheld",)) for h in (*homes, *singles)):
                withheld.append(f.raw)
    for raw, share, count in _in_words(_blanked(text)):  # in words a share is rough: "half the time" for 51.9%
        holds = (("pct", 1.0), ("stat", 1.0), ("frac", 100.0)) if share is not None else (("bare", 1.0), ("num", 1.0)) if count is not None else ()
        here = {h.rid for h in homes if any(_near(h.sizes[k], (share if share is not None else count) / by, (2.5 if share is not None else 0.0) / by) for k, by in holds)}
        if here:
            checked += 1
            held.append((raw, here - {""}))
        else:
            unsure.append(raw)
    unsure = list(dict.fromkeys(unsure))
    unsure = [u for i, u in enumerate(unsure) if not any(f" {v} ".find(f" {u} ") >= 0 for v in unsure[:i])]  # "4 years" is in "3 of 4 years"
    out: dict = {"checked": checked, "not_found": list(dict.fromkeys(missing))[:SHOWN]}
    more = {"sign": other_sign, "withheld": withheld, "not_checked": unsure, "in": _where(held, list(dict.fromkeys(h.rid for h in (*homes, *singles) if h.rid)))}
    out.update({k: (v if k == "in" else list(dict.fromkeys(v))[:SHOWN]) for k, v in more.items() if v})
    chart = _CHART.search(text)
    if chart:
        out["chart"] = " ".join(chart.group(0).split())[:200]
    return out


def _blanked(text: Any) -> str:
    t = str(text or "")
    for p in _BLANK:
        t = p.sub(" ", t)
    return t

