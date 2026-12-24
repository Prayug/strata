"""What the lab's record says, in plain words: the name an idea goes by, why it ended where it did, and the words it can be found by.

Kept outside `strata/lab`, whose files are fingerprinted into every evaluation: a change of words is no change of the lab. Nothing here is
calculated and nothing in the record is changed: the class and its reasons come from `leaderboard.classify`, and each reason is said again for
a reader who does not know the protocol. A reason this module does not know is given as it was written."""
from __future__ import annotations

import re
from typing import Any

# said where the lab's record is closed (a merged one, never written): questions go into the owner's own record beside it (strata.own_lab)
CLOSED = ("The ideas that came with this record stay as they are: it is closed. What you ask is kept in a record of your own beside it, and is judged "
          "against everything tried in both.")

# what each class means to a reader, best first; the class itself is shown beside it
VERDICT = {
    "Awaiting prospective validation": ("held", "Held up on years it had not seen, now followed on new days"),
    "Survived historical validation": ("held", "Held up on years it had not seen"),
    "Promising but unvalidated": ("promising", "Made money on later years too, not proven"),
    "Exploratory": ("lead", "Worth another look, not proven"),
    "Inconclusive": ("open", "Could not be decided"),
    "Rejected": ("failed", "Did not hold up"),
}

# the short codes of the record's names. They serve the search and the short name; the full hypothesis stands beside every short name.
CODES = {
    "relvol": "relative volume", "rs": "relative strength", "rel": "relative move", "orb": "opening range breakout", "failed": "failed", "pdbreak": "previous day's high or low breakout", "hod": "high of the day",
    "hv": "high volatility", "highvol": "high volatility", "volsplit": "split by volatility", "comp": "compression", "ndays": "after several days", "vwapband": "VWAP band", "vwapz": "distance from VWAP", "vwap": "VWAP",
    "firstcandle": "first candle", "first30": "first 30 minutes", "last30": "last 30 minutes", "firsthour": "first hour", "halfhour": "half hour", "lastminutes": "last minutes", "gapup": "gap up", "gapdown": "gap down",
    "prevret": "previous day's return", "zret": "unusually large return", "priorday": "previous day", "letf": "leveraged funds", "div": "divergence", "leadlag": "one leads the other", "ironfly": "iron fly", "atr": "average range",
    "0dte": "0DTE", "1dte": "1DTE", "ml": "machine learning", "hgb": "boosted trees", "logit": "logistic model", "eod": "to the close", "vix": "VIX", "or": "opening range",
    "vol": "volume", "rebal": "rebalancing", "longonly": "long only", "bp": "",
}
ALSO = {"0dte": "same day options", "1dte": "next day options", "orb": "opening range break", "firstcandle": "opening candle", "relvol": "relative volume", "letf": "leveraged etf", "gap": "overnight gap"}  # further words for the search alone
EFFECT = {"ampm": "morning and afternoon", "f30": "first 30 minutes", "fhlh": "first half hour and last half hour", "gap": "opening gap", "lh": "last half hour", "oc": "open to close"}
REGIME = {"gap": "the opening gap", "prevret": "the previous day's return", "rv5": "5-day volatility", "rv20": "20-day volatility", "rv_ratio": "whether volatility is rising", "tom": "the turn of the month",
          "trend200": "the 200-day trend", "trend50": "the 50-day trend", "vix_chg5": "the VIX's change over 5 days", "vix_lvl": "the VIX level", "weekday": "the weekday", "year": "the year"}
TICKERS = {"spy", "qqq", "iwm", "dia", "vix", "vwap"}
_LEAD = re.compile(r"^(?:cand|fam)-", re.I)
_TEAM = re.compile(r"^[a-f]\d{0,2}-(?=[a-z0-9])", re.I)  # "A2-", "f10-", "C-": which team or which family number


def _clock(t: str) -> str | None:
    return f"{t[:2]}:{t[2:]}" if re.fullmatch(r"(?:0\d|1\d|2[0-3])[0-5]\d", t) else None


def short_name(fid: str, family: str | None, team: str | None) -> str:
    """The name a person would use for the idea ("QQQ noise band", "Relative volume pair"), read from the record's own id. "" when it says nothing."""
    s = str(fid or "")
    s = _LEAD.sub("", s) if s.lower().startswith("cand-") else str(family or "") if s.lower().startswith("fam-") else ""
    s = _TEAM.sub("", s)
    if not s:
        return ""
    if "__" in s:
        effect, regime = s.split("__", 1)
        return f"{EFFECT[effect].capitalize()}, by {REGIME[regime]}" if effect in EFFECT and regime in REGIME else ""
    words = [t.upper() if t.lower() in TICKERS else _clock(t) or CODES.get(t.lower(), t) for t in re.split(r"[-_/ ]+", s) if t]
    out = " ".join(w for w in words if w)
    return out[:1].upper() + out[1:]


def haystack(d: dict) -> str:
    """Everything an idea can be found by: its id, names, hypothesis, team and symbols, with the record's short codes written out."""
    raw = " ".join(str(d.get(k) or "") for k in ("id", "family", "team", "hypothesis", "mechanism", "investigation_title", "question"))
    rules = d.get("rules") if isinstance(d.get("rules"), dict) else {}
    raw += f" {rules.get('symbol') or ''} {short_name(d.get('id') or '', d.get('family'), d.get('team'))}"
    if "__" in str(d.get("family")):
        effect, regime = _TEAM.sub("", str(d["family"])).split("__", 1)
        raw += f" {EFFECT.get(effect, '')} {REGIME.get(regime, '')} regime"
    # only the names are written in codes: the "or" of a sentence is no opening range
    names = re.split(r"[^a-z0-9]+", f"{d.get('id') or ''} {d.get('family') or ''}".lower())
    codes = " ".join(f"{CODES.get(t, '')} {ALSO.get(t, '')}" for t in dict.fromkeys(names) if t in CODES or t in ALSO)
    return re.sub(r"[^a-z0-9.%:]+", " ", f"{raw} {codes}".lower()).strip()


def found(query: Any, hay: str) -> bool:
    """Every word of the search begins one of the idea's words ("orb" does not find "absorbed")."""
    return all(f" {w}" in f" {hay}" for w in re.split(r"[^a-z0-9.%:]+", str(query or "").lower()) if w)


def _often(p: float) -> str:
    """A chance as a count a reader can picture."""
    if p < 0.001:
        return "less than 1 time in 1,000"
    if p < 0.01:
        n = max(1, round(p * 1000))
        return f"about {n} time{'' if n == 1 else 's'} in 1,000"
    n = max(1, round(p * 100))
    return f"about {n} time{'' if n == 1 else 's'} in 100"


_P = r"\(?[^)]*?p = (?P<p>[\d.e-]+|None)[^)]*\)?"
_WHY: list[tuple[str, str, str, Any]] = [
    (r"failed a look-ahead check", "ahead", "Used later prices", "The rule used a price from later in the day, so its result means nothing."),
    (r"not positive on development after costs", "loss", "Lost money after costs", "It lost money after costs even in the years it was chosen on."),
    (r"no configuration traded", "few", "Never traded", "None of its settings ever took a trade."),
    (r"(?P<n>\d+) trades on development \(fewer than (?P<m>\d+)\)", "few", "Too few trades",
     lambda m: f"It took only {int(m['n']):,} trade{'' if m['n'] == '1' else 's'} in the years it was chosen on; the lab asks for at least {int(m['m']):,}."),
    (r"indistinguishable from zero on development " + _P, "luck", "Could be luck",
     lambda m: "Its profit cannot be told from luck." + (f" With no edge at all, a result this good turns up {_often(float(m['p']))}; the lab's limit is 5." if m["p"] != "None" else "")),
    (r"indistinguishable from the market's drift on development " + _P, "drift", "No better than holding",
     lambda m: "It did not clearly beat simply holding over the same minutes." + (f" Without any edge, a lead like this turns up {_often(float(m['p']))}; the lab's limit is 5." if m["p"] != "None" else "")),
    (r"no better than matched random entries " + _P, "random", "No better than random days",
     lambda m: f"Entering at the same times on days drawn at random did at least as well {_often(float(m['p']))}; the lab's limit is 5." if m["p"] != "None" else "It did no better than entries on days drawn at random."),
    (r"the matched random-entry placebo was not run", "unchecked", "Not fully checked", "It was never compared with entries on days drawn at random, so nothing is decided."),
    (r"not significant after the family-wise correction " + _P, "search", "Best of many tries",
     lambda m: "It is the best of many settings that were tried." + (f" A search that wide finds something this good by luck alone {_often(float(m['p']))}; the lab's limit is 5." if m["p"] != "None" else "")),
    (r"fails the neighbourhood rule", "fragile", "Breaks when changed a little", "Settings right next to it do not work, which points to luck."),
    (r"stability not established", "unchecked", "Not fully checked", "Whether settings close to it work as well was never established."),
    (r"not positive at 2x costs", "costs", "Gone with higher costs", "It stops making money when costs are twice as high."),
    (r"not taken to validation", "later_untried", "Not tried on later years", "It was never tried on the later years."),
    (r"validation has the opposite sign", "later", "Failed on later years", "It made money in the years it was chosen on and lost money in the later ones."),
    (r"(?P<n>\d+) trades in validation \(fewer than (?P<m>\d+)\)", "few", "Too few later trades", lambda m: f"It took only {int(m['n']):,} trades in the later years; the lab asks for at least {int(m['m']):,}."),
    (r"validation not significant after Benjamini-Hochberg", "later_luck", "Later years could be luck", "It made money in the later years as well, but not by enough once all the ideas tried are counted."),
    (r"positive in (?P<n>\d+) validation years", "later_luck", "Uneven later years", lambda m: f"Only {m['n']} of the later years made money."),
    (r"passed validation; holdout not evaluated yet", "waiting", "Final test not used", "It passed on the later years. The one final test on the newest years has not been used."),
    (r"(?P<n>\d+) trades in the holdout", "few", "Too few trades in the final test", lambda m: f"The final test held only {int(m['n']):,} trades, too few to say yes or no."),
    (r"holdout has the opposite sign", "later", "Failed the final test", "It lost money in the one final test on the newest years."),
    (r"holdout the same sign but its interval excludes", "later_luck", "Final test disagrees", "The final test made money too, but the size does not fit what the later years showed."),
    (r"holdout spent", "waiting", "Only new days can tell", "The one final test was already used, so only days still to come can test it."),
    (r"survived historical validation|development, validation and the single holdout", "held", "Held up", "The years it was chosen on, the later years and the final test agree."),
    (r"OFFICER JUDGMENT: PROVISIONAL: run on the options engine (?P<v>[\d.]+\d)", "old_engine", "Older options engine",
     lambda m: f"Its figures come from an older options engine ({m['v']}) that has been corrected since. It was not run again, so nothing is decided."),
    (r"OFFICER JUDGMENT: Market-neutral pair", "by_hand", "Judged by hand", "It trades two symbols against each other, which the lab's own rules cannot judge. A reviewer set this verdict by hand."),
]


def why(reasons: Any) -> list[dict]:
    """The reasons of a class as {key, short, text, written}. `text` is plain; `written` the record's own sentence."""
    out = []
    for r in reasons or []:
        s = str(r)
        for pat, key, short, text in _WHY:
            m = re.search(pat, s)
            if m:
                out.append({"key": key, "short": short, "text": text(m) if callable(text) else text, "written": s})
                break
        else:
            out.append({"key": "other", "short": "See its notes", "text": s, "written": s})
    return out


def old_engine(reasons: Any) -> str | None:
    """The version of the options engine a finding was calculated with, when its record says it was not run again since."""
    m = next((m for m in (re.search(r"PROVISIONAL: run on the options engine ([\d.]+\d)", str(r)) for r in reasons or []) if m), None)
    return m.group(1) if m else None


def verdict(classification: str | None) -> tuple[str | None, str]:
    """How an idea ended: its key and its words. An idea that was written down and never tested has no verdict."""
    return VERDICT.get(classification or "", ("open", str(classification))) if classification else (None, "Written down, not tested")


def said(d: dict) -> dict:
    """What a list or a page prints about one finding, from its record alone."""
    key, words = VERDICT.get(d.get("classification"), ("open", str(d.get("classification") or "")))
    reasons = d.get("classification_reasons") or []
    return {"name": short_name(d.get("id") or "", d.get("family"), d.get("team")), "verdict": key, "verdict_words": words, "why": why(reasons), "old_engine": old_engine(reasons)}
