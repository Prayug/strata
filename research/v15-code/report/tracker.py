"""Builds TRACKING.html, the page on which the owner follows frozen rules on paper: planned dates, two prices typed by hand, the score by a fixed formula.
It cannot place, prepare or suggest an order. It needs no server and no network. The script of the page is tracker.js beside this file.

    v15run tracker.py                              results/tracking.json  ->  research/V15/TRACKING.html
    v15run tracker.py --data FILE --out FILE       another input; anything but the real file is stamped TEST and keeps its entries apart from the real ones

HOW TO FREEZE
  1. In results/tracking.json replace every place that starts with FILL (the program lists them, with their position). Delete rules that are not wanted.
  2. Set "status": "frozen" and "frozen_at": "2026-12-24 20:50" (Pacific time). Run the program. It refuses while a FILL is left, while the calendar holds fewer
     trades than the minimum sample, or when a first trade would lie before the freeze. It prints the fingerprint of every rule: copy them into STATUS.md.
  3. If nothing is worth following: "rules": [] and "nothing": {"headline": "...", "why": ["...", "..."], "next": "..."}. "status" does not matter then.
  Every change of a rule after that gives a new fingerprint. Entries typed under the old one stay in the browser and in the CSV file, but are not counted any more.

results/tracking.json
  status           "not_started": a draft, the page shows everything and accepts no entry. "frozen": entries are possible.
  frozen_at        "YYYY-MM-DD HH:MM", Pacific
  nothing          {"headline", "why": [sentences], "next"}; printed only when "rules" is empty
  rules            a list; every rule has
    id             small letters, digits, _            name, short        title, and one sentence for the top of the page
    rule           [sentences], the rule in words      why, prices, costs, benchmark, missed        one text each (prices: which price is typed)
    can_prove, cannot_prove                            [sentences]
    first_eligible, last_date                          "YYYY-MM-DD", first and last day on which a trade may begin; last_date at least 2027-12-31
    calendar       where the dates come from, one of
                   {"kind": "clock", "zone": "Asia/Tokyo", "place": "Tokyo", "days": D, "weekdays": ["Tue", "Wed", "Thu", "Fri"], "enter": "03:00", "leave": "09:55", "leave_days": 0}
                        D: "japan_settlement", "japan_other" (bank business days that are no settlement days), "us_sessions" (all New York trading days) or a list of dates
                   {"kind": "sessions", "place": "New York", "days": "month_end" or a list of trading days, "enter": {"sessions": -3, "at": "close"}, "leave": {"sessions": 0, "at": "close"}}
                        sessions are counted in New York trading days from the day named; "at": "open", "close" or "HH:MM"; half days close at 13:00
                   {"kind": "list", "zone": "America/New_York", "place": "New York", "trades": [{"date": "2027-01-15", "enter": "2027-01-15 09:30", "leave": "2027-01-15 16:00", "note": ""}]}
    quotes         the prices the page takes, the first one is preselected: [{"id": "6J", "name": "Yen future 6J, Chicago", "first": "sell" or "buy" (what comes first on paper), "cost_bp": 1.55 (round trip),
                   "low": 0.004, "high": 0.02 (a price outside is refused), "step": 0.0000005, "unit": "dollars for one yen", "example": "0.0064235",
                   "contract": 12500000 (only for futures; dollars are shown only if it is given), "market": "cme_fx" (marks days on which the exchange is shut at one of the two times)}]
    distributions  false or true (a fund: asks for distributions with an ex-date inside the trade)
    comparison     null or {"days": like D above, "weekdays": [...], "match": "weekday" (each trade against the comparison days of its own weekday) or "all", "words": "..."}:
                   other days at the same hours, optional for the owner
    minimum_sample number of trades                    review_date        "YYYY-MM-DD"
    stopping       [{"words": "...", "measure": M, "when": "each" (after every trade) or "minimum_sample", "from": 20 (first trade that counts), "below" or "at_most" or "above": L, "then": "stop" or "void"}]
                        M: "sum" (running sum after costs, bp), "mean" (per trade), "upper", "lower" (ends of the 95% range), "missed_share" (0.2 = one planned day in five),
                        "difference" (mean before costs less the comparison days). L: a number, or for "sum" {"fixed": a, "per_trade": b, "per_root_trade": c} = a + b n + c sqrt(n).
                        Lines on "sum" are drawn in the chart. "stop": the rule is finished, later trades are listed but not counted. "void": cannot be judged.
    history        [{"years", "trades", "net_bp", "words"}], what past years showed; may be empty
    marks          optional {"2027-05-06": "a remark shown with this date"}
The fingerprint is the SHA-256 of everything above for one rule, of all its dates with their times, and of the program text that works out the score.
"""
from __future__ import annotations
import argparse, base64, datetime as D, hashlib, html, json, os, re, sys
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
REAL = HERE.parent / "results" / "tracking.json"
PAGE = HERE.parent / "TRACKING.html"
UTC, DAY = D.timezone.utc, D.timedelta(1)
LA, NY, CHICAGO = ZoneInfo("America/Los_Angeles"), ZoneInfo("America/New_York"), ZoneInfo("America/Chicago")
WEEK = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MONTH = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
esc = lambda s: html.escape(str(s), quote=True)


# ------------------------------------------------------------------------------------------------ calendars
def nth(y, m, weekday, n):
    first = D.date(y, m, 1)
    return first + D.timedelta((weekday - first.weekday()) % 7 + 7 * (n - 1))


# Cabinet Office of Japan, https://www8.cao.go.jp/chosei/shukujitsu/syukujitsu.csv, read 24 December 2026. The list ends with 2027.
JAPAN_OFFICIAL = {2026: "01-01 01-12 02-11 02-23 03-20 04-29 05-03 05-04 05-05 05-06 07-20 08-11 09-21 09-22 09-23 10-12 11-03 11-23",
                  2027: "01-01 01-11 02-11 02-23 03-21 03-22 04-29 05-03 05-04 05-05 07-19 08-11 09-20 09-23 10-11 11-03 11-23"}
JAPAN_KNOWN = max(JAPAN_OFFICIAL)


def japan_holidays(y):
    """National holidays by the holiday law as it stands (valid 2022 to 2099): fixed days, happy Mondays, the two equinox days, the day after a Sunday, the day between two."""
    k = y - 1980
    spring, autumn = int(20.8431 + 0.242194 * k) - k // 4, int(23.2488 + 0.242194 * k) - k // 4
    base = {D.date(y, 1, 1), nth(y, 1, 0, 2), D.date(y, 2, 11), D.date(y, 2, 23), D.date(y, 3, spring), D.date(y, 4, 29), D.date(y, 5, 3), D.date(y, 5, 4), D.date(y, 5, 5),
            nth(y, 7, 0, 3), D.date(y, 8, 11), nth(y, 9, 0, 3), D.date(y, 9, autumn), nth(y, 10, 0, 2), D.date(y, 11, 3), D.date(y, 11, 23)}
    out = set(base)
    for h in base:
        if h.weekday() == 6:
            s = h + DAY
            while s in base: s += DAY
            out.add(s)
        if h + 2 * DAY in base and (h + DAY).weekday() != 6: out.add(h + DAY)
    return out


def japan_bank_day(d):
    return d.weekday() < 5 and d not in japan_holidays(d.year) and (d.month, d.day) not in ((12, 31), (1, 1), (1, 2), (1, 3))


def japan_settlement(first, last):
    """{business day: [nominal days it stands for]}: the 5th, 10th .. 30th and the last day of the month, or the last bank business day before."""
    out, d = {}, first
    while d <= last + 12 * DAY:
        if (d.day % 5 == 0 and d.day <= 30) or (d + DAY).day == 1:
            b = d
            while not japan_bank_day(b): b -= DAY
            if first <= b <= last: out.setdefault(b, []).append(d)
        d += DAY
    return out


def easter(y):
    a, b, c = y % 19, y // 100, y % 100
    d = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    e = (32 + 2 * (b % 4) + 2 * (c // 4) - d - c % 4) % 7
    f = d + e - 7 * ((a + 11 * d + 22 * e) // 451) + 114
    return D.date(y, f // 31, f % 31 + 1)


# https://www.nyse.com/markets/hours-calendars, read 24 December 2026: full holidays, then half days (13:00). The list ends with 2028.
US_OFFICIAL = {2026: ("01-01 01-19 02-16 04-03 05-25 06-19 07-03 09-07 11-26 12-25", "11-27 12-24"), 2027: ("01-01 01-18 02-15 03-26 05-31 06-18 07-05 09-06 11-25 12-24", "11-26"),
               2028: ("01-17 02-21 04-14 05-29 06-19 07-04 09-04 11-23 12-25", "07-03 11-24")}
US_KNOWN = max(US_OFFICIAL)


def us_holidays(y):
    """{date: name} of the New York exchanges. A Saturday moves to Friday, a Sunday to Monday; New Year's Day on a Saturday is not made up for."""
    move = lambda d: d - DAY if d.weekday() == 5 else d + DAY if d.weekday() == 6 else d
    h = {nth(y, 1, 0, 3): "Martin Luther King Day", nth(y, 2, 0, 3): "Presidents' Day", easter(y) - 2 * DAY: "Good Friday", (nth(y, 5, 0, 4) + 7 * DAY if (nth(y, 5, 0, 4) + 7 * DAY).month == 5 else nth(y, 5, 0, 4)): "Memorial Day",
         move(D.date(y, 6, 19)): "Juneteenth", move(D.date(y, 7, 4)): "Independence Day", nth(y, 9, 0, 1): "Labor Day", nth(y, 11, 3, 4): "Thanksgiving", move(D.date(y, 12, 25)): "Christmas"}
    if D.date(y, 1, 1).weekday() != 5: h[move(D.date(y, 1, 1))] = "New Year's Day"
    return h


def us_half_days(y):
    h = us_holidays(y); out = {nth(y, 11, 3, 4) + DAY}
    for d in (D.date(y, 7, 3), D.date(y, 12, 24)):
        if d.weekday() < 4 and d not in h and (d + DAY) in h: out.add(d)
    return out


def us_session(d): return d.weekday() < 5 and d not in us_holidays(d.year)


def us_sessions(first, last):
    n = (last - first).days + 1
    return [d for d in (first + i * DAY for i in range(n)) if us_session(d)]


def us_time(d, at):
    """The New York time of a session's open, close or of a clock time."""
    close = D.time(13) if d in us_half_days(d.year) else D.time(16)
    t = D.time(9, 30) if at == "open" else close if at == "close" else D.time.fromisoformat(at)
    if t > close: sys.exit(f"{d}: {at} is after the close of a half day")
    return D.datetime.combine(d, t, NY)


# Currency futures in Chicago trade from 17:00 to 16:00 Central, Sunday to Friday. The exchange's 2027 page lists 26 March (Good Friday) and 24 December (Christmas) as shut for currencies and
# says that hours are final only about two weeks before a holiday. The page refuses automated readers; these dates come from a search engine's copy of it, read 24 December 2026.
CME_FX_SHUT = {D.date(2027, 1, 1), D.date(2027, 3, 26), D.date(2027, 12, 24)}


def cme_fx(t):
    """'' if currency futures trade at this moment, 'closed' if not, 'check' near a US holiday whose hours are not final."""
    c = t.astimezone(CHICAGO); day = c.date() + (DAY if c.hour >= 17 else 0 * DAY)                    # the trading day begins at 17:00 the evening before
    if c.hour == 16 or day.weekday() > 4 or day in CME_FX_SHUT: return "closed"
    near = {**us_holidays(c.year), **us_holidays(day.year)}
    if D.date(c.year, 12, 25) in (day, c.date()) or D.date(day.year, 1, 1) == day: return "check"
    return "check" if day in near or c.date() in near or day in us_half_days(day.year) or c.date() in us_half_days(c.year) else ""


def confirm_calendars():
    """The rules above against the official lists. A difference stops the program."""
    show = lambda s: " ".join(sorted(f"{d:%m-%d}" for d in s))
    for y, s in JAPAN_OFFICIAL.items():
        if show(d for d in japan_holidays(y) if d.year == y) != s: sys.exit(f"Japanese holidays of {y} differ from the Cabinet Office list")
    for y, (full, half) in US_OFFICIAL.items():
        if show(us_holidays(y)) != full or show(us_half_days(y)) != half: sys.exit(f"New York holidays of {y} differ from the exchange's list")


# ------------------------------------------------------------------------------------------------ planned trades
day_words = lambda d: f"{WEEK[d.weekday()]} {d.day} {MONTH[d.month - 1][:3]} {d.year}"
market_words = lambda t: f"{day_words(t.date())}, {t:%H:%M}"


def pacific_words(t):
    t = t.astimezone(LA)
    return f"{day_words(t.date())}, {t.hour % 12 or 12}:{t:%M} {'am' if t.hour < 12 else 'pm'}"


def ordinal(n): return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def day_list(what, first, last):
    """[(date, note, confirmed by an official list)]"""
    a, b = first - 5 * DAY, last + 5 * DAY
    if isinstance(what, list): return [(D.date.fromisoformat(x), "", True) for x in what]
    if what == "japan_settlement":
        out = []
        for d, nominal in sorted(japan_settlement(a, b).items()):
            moved = [n for n in nominal if n != d]
            out.append((d, "in place of " + " and ".join(f"{WEEK[n.weekday()]} {n.day} {MONTH[n.month - 1][:3]}" for n in moved) if moved else "", d.year <= JAPAN_KNOWN))
        return out
    if what == "japan_other":
        s = japan_settlement(a, b); n = (b - a).days + 1
        return [(d, "", d.year <= JAPAN_KNOWN) for d in (a + i * DAY for i in range(n)) if japan_bank_day(d) and d not in s]
    if what == "us_sessions": return [(d, "", d.year <= US_KNOWN) for d in us_sessions(a, b)]
    sys.exit(f"unknown kind of days: {what}")


def expand(cal, first, last, days=None, weekdays=None):
    """[(market date, entry, exit, note, confirmed)], every entry on a Pacific day from first to last."""
    kind, out = cal["kind"], []
    if kind == "clock":
        z = ZoneInfo(cal["zone"]); wd = weekdays or cal.get("weekdays") or WEEK
        for d, note, ok in day_list(days or cal["days"], first, last):
            if WEEK[d.weekday()] in wd:
                out.append((d, D.datetime.combine(d, D.time.fromisoformat(cal["enter"]), z), D.datetime.combine(d + cal.get("leave_days", 0) * DAY, D.time.fromisoformat(cal["leave"]), z), note, ok))
    elif kind == "sessions":
        s = us_sessions(first - 40 * DAY, last + 40 * DAY); at = {d: i for i, d in enumerate(s)}; what = days or cal["days"]
        anchors = [d for i, d in enumerate(s[:-1]) if s[i + 1].month != d.month] if what == "month_end" else [D.date.fromisoformat(x) for x in what]
        for d in anchors:
            if d not in at: sys.exit(f"{d} is no trading day in New York")
            i, j = at[d] + cal["enter"]["sessions"], at[d] + cal["leave"]["sessions"]
            if i < 0 or j >= len(s): continue
            a, b = us_time(s[i], cal["enter"]["at"]), us_time(s[j], cal["leave"]["at"])
            half = [x for x in (s[i], s[j]) if x in us_half_days(x.year)]
            out.append((d, a, b, "half day, close at 13:00 New York" if half else "", d.year <= US_KNOWN))
    elif kind == "list":
        z = ZoneInfo(cal["zone"]); p = lambda x: D.datetime.strptime(x, "%Y-%m-%d %H:%M").replace(tzinfo=z)
        out = [(D.date.fromisoformat(x["date"]), p(x["enter"]), p(x["leave"]), x.get("note", ""), True) for x in (days or cal["trades"])]
    else: sys.exit(f"unknown kind of calendar: {kind}")
    out = sorted((x for x in out if first <= x[1].astimezone(LA).date() <= last), key=lambda x: x[1])
    for (d, a, b, *_), nxt in zip(out, out[1:] + [None]):
        if b <= a: sys.exit(f"{d}: the exit is not after the entry")
        if nxt and nxt[1] < b: sys.exit(f"{d}: the next trade begins before this one ends")
    if len({x[0] for x in out}) != len(out): sys.exit("two planned trades carry the same date")
    return out


def record(x, quotes, marks, month=False):
    d, a, b, note, ok = x; r = {"k": str(d), "m": f"{MONTH[d.month - 1]} {d.year}" if month else day_words(d), "a": int(a.timestamp()) // 60, "b": int(b.timestamp()) // 60, "am": market_words(a), "bm": market_words(b), "ap": pacific_words(a), "bp": pacific_words(b)}
    note = "; ".join(n for n in (note, marks.get(str(d), "")) if n)
    if note: r["n"] = note
    if not ok: r["o"] = 1                                                                             # not confirmed by an official list yet
    shut = {}
    for q in quotes:
        if q.get("market") == "cme_fx":
            s = {cme_fx(a), cme_fx(b)} - {""}
            if s: shut[q["id"]] = "closed" if "closed" in s else "check"
    if shut: r["s"] = shut
    return r


# ------------------------------------------------------------------------------------------------ the frozen plan
NEED = ["id", "name", "short", "rule", "why", "prices", "costs", "benchmark", "missed", "can_prove", "cannot_prove", "first_eligible", "last_date", "calendar", "quotes", "minimum_sample", "review_date", "stopping"]
fill = lambda v: isinstance(v, str) and v.startswith("FILL")


def places(x, at=""):
    if isinstance(x, dict): return [p for k, v in x.items() for p in places(v, f"{at}.{k}" if at else k)]
    if isinstance(x, list): return [p for i, v in enumerate(x) for p in places(v, f"{at}[{i}]")]
    return [(at, x)] if fill(x) else []


def scoring_text(js):
    m = re.search(r"^function scoring\(.*?^\}$", js, re.S | re.M)
    return m.group(0) if m else sys.exit("tracker.js has no function scoring")


def scoring_words(r):
    q = r["quotes"]; out = []
    for x in q:
        if x["first"] == "sell": s = f"{x['id']}: sold first, bought back later. Result in bp = (sold \u2212 bought) / bought \u00d7 10,000, less {x['cost_bp']} bp of cost."
        else: s = f"{x['id']}: bought first, sold later. Result in bp = (sold {'+ distributions ' if r.get('distributions') else ''}\u2212 bought) / bought \u00d7 10,000, less {x['cost_bp']} bp of cost."
        out.append(s)
    out += ["Every planned day with both prices counts once, in order of date. A corrected price replaces the old one; the old one stays on record.",
            "Mean: the plain average of these results. Standard error: their standard deviation divided by the square root of their number. Range: the mean plus and minus the standard error times Student's t for 95%.",
            "Missed days have no result and are not in the mean. A past day without prices and without a reason counts as missed as soon as two days have gone by.",
            "After a stop the later trades are listed, but no longer counted."]
    if r.get("comparison"): out.append("Comparison days: the same calculation without costs. Each trade is set against the average of " + ("all comparison days typed so far." if r["comparison"].get("match") == "all" else "the comparison days of the same weekday typed so far; trades on a weekday without any are left out."))
    if any(x.get("contract") for x in q): out.append("Dollars: result in bp times the value of one contract at the price bought. Before tax. Only for trades typed with the future's prices.")
    return out


def validate(r):
    """Stops at a value that the page would misread. Places that still start with FILL are left alone."""
    def ask(ok, where, what):
        if not ok: sys.exit(f"rule {r.get('id', '?')}: {where} {what}")
    text = lambda x: isinstance(x, str) and x.strip() != ""; number = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool) and abs(x) < 1e12
    whole = lambda x, least: fill(x) or isinstance(x, int) and not isinstance(x, bool) and x >= least
    def day(x):
        try: return isinstance(x, str) and str(D.date.fromisoformat(x)) == x
        except ValueError: return False
    def keys(x, where, need, may=()):
        ask(isinstance(x, dict), where, "must be { }"); lack = [k for k in need if k not in x]; more = [k for k in x if k not in need and k not in may]
        ask(not lack, where, f"lacks {', '.join(lack)}"); ask(not more, where, f"holds something unknown: {', '.join(more)}")
    keys(r, "the rule", NEED, ("distributions", "comparison", "history", "marks")); ask(text(r["id"]) and re.fullmatch(r"[a-z0-9_]+", r["id"]), "id", "may hold small letters, digits and _ only")
    for k in ("name", "short", "why", "prices", "costs", "benchmark", "missed"): ask(text(r[k]), k, "must be a text")
    for k in ("rule", "can_prove", "cannot_prove"): ask(isinstance(r[k], list) and r[k] and all(map(text, r[k])), k, "must be a list of sentences")
    ask(day(r["first_eligible"]) and day(r["last_date"]), "first_eligible and last_date", "must look like 2026-12-28"); ask(fill(r["review_date"]) or day(r["review_date"]) and r["review_date"] > r["first_eligible"], "review_date", "must be a day like 2027-12-31 after first_eligible")
    ask(whole(r["minimum_sample"], 2), "minimum_sample", "must be a whole number, 2 or more"); ask(r.get("distributions", False) in (True, False), "distributions", "must be true or false"); ask(isinstance(r["quotes"], list) and r["quotes"], "quotes", "must be a list")
    for i, q in enumerate(r["quotes"]):
        w = f"quotes[{i}]"; keys(q, w, ("id", "name", "first", "cost_bp", "low", "high", "step", "unit", "example"), ("contract", "market")); ask(all(text(q[k]) for k in ("id", "name", "unit", "example")), w, "id, name, unit and example must be texts")
        ask(q["first"] in ("buy", "sell"), w, 'first must be "buy" or "sell"'); ask(number(q["cost_bp"]) and q["cost_bp"] >= 0, w, "cost_bp must be a number"); ask(all(number(q[k]) for k in ("low", "high", "step")) and 0 < q["low"] < q["high"] and q["step"] > 0, w, "low, high and step must be numbers, low below high")
        ask(re.fullmatch(r"\d+(\.\d+)?", q["example"]) and q["low"] <= float(q["example"]) <= q["high"], w, "example must be a price between low and high"); ask("contract" not in q or number(q["contract"]) and q["contract"] > 0, w, "contract must be a number"); ask(q.get("market", "cme_fx") == "cme_fx", w, 'market can only be "cme_fx"')
    ask(len({q["id"] for q in r["quotes"]}) == len(r["quotes"]), "quotes", "hold the same id twice"); c = r.get("comparison")
    if c is not None: keys(c, "comparison", ("days", "words"), ("weekdays", "match")); ask(c.get("match", "weekday") in ("weekday", "all"), "comparison", 'match must be "weekday" or "all"')
    ask(isinstance(r["stopping"], list) and r["stopping"], "stopping", "must be a list")
    for i, s in enumerate(r["stopping"]):
        w = f"stopping[{i}]"; keys(s, w, ("words", "measure", "when", "then"), ("from", "below", "at_most", "above")); ask(text(s["words"]), w, "words must be a text"); ask(s["measure"] in ("sum", "mean", "upper", "lower", "missed_share", "difference"), w, f"unknown measure {s['measure']}")
        ask(s["when"] in ("each", "minimum_sample"), w, 'when must be "each" or "minimum_sample"'); ask(s["then"] in ("stop", "void"), w, 'then must be "stop" or "void"'); ask(whole(s.get("from", 1), 1), w, "from must be a whole number"); ask(s["measure"] != "difference" or c, w, "needs a comparison")
        k = [x for x in ("below", "at_most", "above") if x in s]; ask(len(k) == 1, w, "needs exactly one of below, at_most, above"); v = s[k[0]]
        if isinstance(v, dict): ask(s["measure"] == "sum", w, "a line with several parts is only for the sum"); keys(v, w + "." + k[0], (), ("fixed", "per_trade", "per_root_trade")); ask(v and all(fill(x) or number(x) for x in v.values()), w, "the parts of the line must be numbers")
        else: ask(fill(v) or number(v), w, "the limit must be a number"); ask(s["measure"] != "missed_share" or fill(v) or 0 < v < 1, w, "a share lies between 0 and 1")
    for i, h in enumerate(r.get("history") or []): keys(h, f"history[{i}]", ("years", "trades", "net_bp", "words"))


def freeze(r, code):
    """The canonical text of one rule with all its dates, and its fingerprint."""
    validate(r)
    first, last = D.date.fromisoformat(r["first_eligible"]), D.date.fromisoformat(r["last_date"]); marks = r.get("marks") or {}
    if last < D.date(2027, 12, 31): sys.exit(f"{r['id']}: last_date must be 2027-12-31 or later")
    c = r["calendar"]; month = c["kind"] == "sessions" and c["days"] == "month_end"                    # a month end is named by its month, everything else by its date
    f = {**r, "place": c["place"], "column": "Month" if month else f"Date in {c['place']}", "where": "" if month else f" in {c['place']}", "scoring": scoring_words(r), "scoring_code": hashlib.sha256(code.encode()).hexdigest()}
    f["trades"] = [record(x, r["quotes"], marks, month) for x in expand(c, first, last)]
    if not f["trades"]: sys.exit(f"{r['id']}: no planned trade between {first} and {last}")
    c = r.get("comparison")
    if c:
        f["others"] = [record(x, r["quotes"], {}) for x in expand(r["calendar"], first, last, days=c["days"], weekdays=c.get("weekdays"))]
        both = {t["k"] for t in f["trades"]} & {t["k"] for t in f["others"]}
        if both: sys.exit(f"{r['id']}: these dates are trades and comparison days at once: {sorted(both)[:5]}")
    text = json.dumps(f, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return f, text, hashlib.sha256(text.encode()).hexdigest()


code_words = lambda v: "-".join(v[i:i + 4] for i in (0, 4, 8)).upper()


# ------------------------------------------------------------------------------------------------ the page
ICON = {"ask": '<circle cx="8" cy="8" r="7" fill="none" stroke="var(--k)" stroke-width="1.8" stroke-dasharray="2.6 2.2"/><circle cx="8" cy="8" r="1.7" fill="var(--k)"/>',
        "no": '<circle cx="8" cy="8" r="7" fill="none" stroke="var(--k)" stroke-width="1.8"/><path d="M5.3 5.3l5.4 5.4M10.7 5.3l-5.4 5.4" stroke="var(--k)" stroke-width="1.8" stroke-linecap="round"/>'}


def chip(icon, colour, text): return f'<span class="chip big" style="--k:var({colour})"><svg viewBox="0 0 16 16" aria-hidden="true">{ICON[icon]}</svg><span>{esc(text)}</span></span>'


def val(v, path, tag="span"):
    """One frozen text. data-f names its place in the frozen plan; the page compares the two when it opens."""
    if fill(v): return f'<{tag} class="fill">To be filled in: {esc(v[4:].lstrip(": "))}</{tag}>'
    return f'<{tag} data-f="{esc(path)}">{esc(v)}</{tag}>'


def many(r, key):
    v = r[key]
    return "".join(val(x, f"{key}.{i}", "p") for i, x in enumerate(v)) if isinstance(v, list) else val(v, key, "p")


def calendar_rows(f, key, start=0):
    out = []
    for i, t in enumerate(f[key]):
        n = f'<small data-f="{key}.{i}.n">{esc(t["n"])}</small>' if t.get("n") else ""
        shut = "".join(f'<small class="shut">{esc(q)} {"is shut at one of the two times" if s == "closed" else "may be shut (US holiday): check"}</small>' for q, s in (t.get("s") or {}).items())
        out.append((t, f'<tr data-k="{t["k"]}"><td class="n">{i + 1}</td><td><b data-f="{key}.{i}.m">{esc(t["m"])}</b>{n}{shut}</td>'
                       f'<td><span class="ft"><i>from</i> <span data-f="{key}.{i}.ap">{esc(t["ap"])}</span></span><span class="ft"><i>to</i> <span data-f="{key}.{i}.bp">{esc(t["bp"])}</span></span></td><td class="st"></td></tr>'))
    return out


def calendar_block(f):
    """Tables by quarter (many trades) or by year (few), each in its own fold-out."""
    rows = calendar_rows(f, "trades"); years = {t["k"][:4] for t, _ in rows}; often = len(rows) / max(1, len(years)) > 20; groups = {}
    for t, h in rows:
        y, m = int(t["k"][:4]), int(t["k"][5:7]); q = (m - 1) // 3
        name = f"{MONTH[q * 3]} to {MONTH[q * 3 + 2]} {y}" if often else str(y)
        if y == 2026: name = "December 2026 and " + ("January to March 2027" if often else "2027")
        if y == 2027 and not (often and q) and any(x[0]["k"].startswith("2026") for x in rows): name = "December 2026 and " + ("January to March 2027" if often else "2027")
        groups.setdefault(name, []).append((h, t.get("o")))
    head = f'<thead><tr><th class="n">No.</th><th>{esc(f["column"])}</th><th>On paper, Pacific time</th><th>State</th></tr></thead>'
    return "".join(f'<details class="cal"{" open" if i == 0 else ""}><summary>{esc(n)} <span class="muted">{len(g)} planned{", holiday list not final yet" if any(o for _, o in g) else ""}</span></summary><div class="tw"><table class="plan">{head}<tbody>{"".join(h for h, _ in g)}</tbody></table></div></details>' for i, (n, g) in enumerate(groups.items()))


def stopping_words(s):
    m = {"sum": "running sum after costs", "mean": "mean per trade after costs", "upper": "upper end of the 95% range", "lower": "lower end of the 95% range", "missed_share": "share of planned days missed or without an entry",
         "difference": "mean before costs less that of the comparison days"}[s["measure"]]
    k = next(x for x in ("below", "at_most", "above") if x in s); v = s[k]
    if isinstance(v, dict): v = " ".join(x for x in (f"{v['fixed']}" if v.get("fixed") else "", f"{'+' if v['per_trade'] > 0 else chr(8722)} {abs(v['per_trade'])} \u00d7 number of trades" if v.get("per_trade") else "",
                                                    f"{'+' if v['per_root_trade'] > 0 else chr(8722)} {abs(v['per_root_trade'])} \u00d7 square root of the number of trades" if v.get("per_root_trade") else "") if x) or "0"
    if s["measure"] == "missed_share": v = f"{100 * v:g}%"
    when = "after every trade" + (f" from the {ordinal(s['from'])} on" if s.get("from", 1) > 1 else "") if s["when"] == "each" else "once, at the minimum sample"
    if s["measure"] == "missed_share": when = f"at any time from the {ordinal(s.get('from', 1))} planned day on"
    return f"the {m} is {'below' if k == 'below' else 'at or below' if k == 'at_most' else 'above'} {str(v).replace('-', chr(8722))}{'' if s['measure'] == 'missed_share' else ' bp'}. Checked {when}. Then {'the rule is finished' if s['then'] == 'stop' else 'the record cannot be judged'}"


def rule_card(f, version, draft):
    pend = places({k: f[k] for k in f if k not in ("trades", "others")}); stop = []
    for i, s in enumerate(f["stopping"]):
        exact = '<small class="fill">To be filled in: the numbers of this line</small>' if places(s) else f"<small>Exactly: {esc(stopping_words(s))}.</small>"
        stop.append(f"<li>{val(s['words'], f'stopping.{i}.words')}{exact}</li>")
    q = "".join(f'<li><b data-f="quotes.{i}.name">{esc(x["name"])}</b>: {esc("sold first, bought back later" if x["first"] == "sell" else "bought first, sold later")}. Quoted in {esc(x["unit"])}, for example {esc(x["example"])}. '
                f'Cost for in and out {esc(x["cost_bp"])} bp.{" One contract is " + format(x["contract"], ",") + " yen, one step of " + format(x["step"], ".7f") + " is " + format(x["contract"] * x["step"], ".2f") + " dollars." if x.get("contract") and "yen" in x["unit"] else " One contract is " + format(x["contract"], ",") + " times the price." if x.get("contract") else ""}</li>' for i, x in enumerate(f["quotes"]))
    hist = f.get("history") or []; h = ""
    if hist: h = '<dt>What past years showed</dt><dd><div class="tw in"><table><thead><tr><th>Years</th><th class="r">Trades</th><th class="r">Mean after costs</th><th>Remark</th></tr></thead><tbody>' + "".join(
        f'<tr><td>{val(x["years"], f"history.{i}.years")}</td><td class="r">{val(x["trades"], f"history.{i}.trades")}</td><td class="r">{val(x["net_bp"], f"history.{i}.net_bp")}{"" if fill(x["net_bp"]) else " bp"}</td><td>{val(x.get("words", ""), f"history.{i}.words")}</td></tr>' for i, x in enumerate(hist)) + "</tbody></table></div><p class=small>Past results are the reason for watching this rule. They are no forecast.</p></dd>"
    t = f["trades"]; n = f["minimum_sample"]; reach = ""
    if isinstance(n, int): reach = f"<p>By this calendar trade number {n} is the one of {esc(t[n - 1]['m'])}, if none is missed.</p>" if len(t) >= n else f"<p>The calendar on this page holds {len(t)} trades, fewer than that.</p>"
    first = f"<p>First planned trade: {esc(t[0]['m'] + f['where'])}, from {esc(t[0]['ap'])} to {esc(t[0]['bp'])} Pacific.</p>"
    rows = [("The rule in words", many(f, "rule")), ("Why it might work", many(f, "why")), ("Which prices", many(f, "prices") + f"<ul>{q}</ul>"), ("First eligible date", f'<p>{val(f["first_eligible"], "first_eligible")}, that is {day_words(D.date.fromisoformat(f["first_eligible"]))}.</p>' + first),
            ("Costs", many(f, "costs")), ("Benchmark", many(f, "benchmark")), ("Minimum sample", f'<p>{val(n, "minimum_sample")}{"" if fill(n) else " trades. Before that no verdict, whatever the sum says."}</p>{reach}'), ("Review date", f'<p>{val(f["review_date"], "review_date")}{"" if fill(f["review_date"]) else ". On that day the plan is read again and judged by the rules below, not by feeling."}</p>'),
            ("Stopping rules", f"<ol>{''.join(stop)}</ol>"), ("A missed day", many(f, "missed")), ("What this can prove", many(f, "can_prove")), ("What it cannot prove", many(f, "cannot_prove")), ("How the score is worked out", many(f, "scoring"))]
    body = "".join(f"<dt>{a}</dt><dd>{b}</dd>" for a, b in rows) + h
    body += f'<dt>Fingerprint</dt><dd><p><b class="mono">{code_words(version)}</b>{" (a draft: it changes until the plan is frozen)" if draft else ""}</p><p class="small">A number worked out from the words, all dates and the calculation of this rule. If any of them is changed later, this number changes. It stands in every row of the file you save. In full: <span class="mono">{version}</span></p></dd>'
    return f'<div class="box"><dl class="kv">{body}</dl></div>', pend


def rule_section(f, version, n, draft):
    card, pend = rule_card(f, version, draft); i = f["id"]
    c = f.get("comparison"); later = any(t.get("o") for t in f["trades"])
    cmp_ = (f'<h3>Comparison days <span class="muted">optional</span></h3>{val(c["words"], "comparison.words", "p")}<details class="cal cmp"><summary>Open the {len(f["others"])} comparison days</summary><div class="cmpbox"></div></details>') if c else ""
    note = '<p class="small">Where it says "holiday list not final yet", the dates follow the holiday law; the official list for those years has not appeared. If an official date differs later, the date here stays as it is.</p>' if later else ""
    return (f'<section id="r-{i}" class="rule" data-id="{i}"><h2 data-n="{n}">{val(f["name"], "name")}</h2><p class="kicker">Version <span class="mono">{code_words(version)}</span></p>{val(f["short"], "short", "p")}'
            f'<div class="score"></div><div class="chartbox"></div><h3>Prices to type</h3><div class="entry" id="e-{i}"></div>'
            f'<h3>Planned dates</h3><p class="small">{len(f["trades"])} planned trades. Each one: {"the month" if f["column"] == "Month" else "the date in " + esc(f["place"])}, then the Pacific day and time of the first and the second price.</p>{calendar_block(f)}{note}{cmp_}'
            f'<h3>The rule, fixed</h3><p class="small">Nothing on this page can change it.</p>{card}'
            f'<details class="cal log"><summary>Everything typed so far for this rule</summary><div class="logbox"></div></details></section>')


def nothing_page(p):
    n = p.get("nothing") or {}; why = n.get("why") or []; why = [why] if isinstance(why, str) else why
    head = n.get("headline") or "Nothing is worth following"
    body = "".join(f"<p>{esc(x)}</p>" for x in why) or "<p>No rule passed the tests that were fixed beforehand. The report beside this page gives the reasons rule by rule.</p>"
    nxt = f'<h3>What would change that</h3><p>{esc(n["next"])}</p>' if n.get("next") else ""
    return f'<section id="now" class="first">{chip("no", "--ref", "No rule to follow")}<h1>{esc(head)}</h1><div class="lede">{body}</div>{nxt}<h3>So there is nothing to do here</h3><p>No dates, no prices to type and no score. An empty page is the honest result: following a rule that failed its test would only cost attention, and money later.</p></section>'


HOW = """<section id="how"><h2 data-n="{n}">How this page works</h2>
<h3>In short</h3><ol class="steps"><li>Open the page with a double click, always in the same browser.</li><li>After each planned day press "Type prices" and type the two prices, or say why there are none.</li><li>Press "Save a CSV file" after every entry.</li><li>When the page says stop, or on the review date, the test is over. Do not go on because the last days looked good.</li></ol>
<h3>What it does, and what it never does</h3><p>It lists dates that were fixed beforehand, takes two prices from you after each of them, and works out a score. It has no connection to a broker. It cannot place, prepare or suggest an order. The browser is told to forbid it any contact with the internet, so nothing you type leaves this Mac unless you send the saved file yourself.</p>
<h3>When a price is accepted</h3><p>The first price from its planned minute on, the second one from its own minute on. Never for a day that has not come. A price typed later than two days after the trade ended is accepted and marked "entered late". The page uses this computer's clock and turns it into Pacific time, wherever the computer is.</p>
<h3>Mistakes</h3><p>Nothing can be deleted. "Correct" adds a new line and keeps the old one with its time. A day marked as missed can still get its prices; both lines stay.</p>
<h3>What was tried on this Mac on 24 December 2026</h3><!--TESTED--></section>"""

# What was really tried, filled in by hand after the tests of 24 December 2026.
TESTED = """<ul class="facts">
<li><b>Chrome 159.</b> Opened from the disk, without a server and without the network. The entries were still there after Chrome was closed and started again, and after the page was moved and renamed. Another Chrome profile did not see them.</li>
<li><b>Safari.</b> Tried with the engine of Safari 17.3 in a test window, not with the Safari program itself. The entries were still there after closing and starting again, and after the page was moved and renamed. Saving the file and reading it back worked.</li>
<li><b>Not tried: weeks of waiting.</b> Safari throws away what a website has stored when you have not used that site for seven days of browsing. Whether it does the same with a page from your own disk is not known. The line "Memory check" in the section "Save, and read back" shows it if it ever happens. The saved file is the protection.</li>
<li><b>Not tried: a real phone.</b> The page was only tried at the width of a phone. On a phone you can read it. Type on the Mac: a phone would keep its own, separate entries, or none.</li>
<li><b>The score.</b> Made-up records of 200 trades, one of them crossing the stopping line, gave the same figures as a separate program. So did 400 small random ones.</li></ul>"""

SAVE = """<section id="save"><h2 data-n="{n}">Save, and read back</h2><div class="box pad"><p class="warn" id="keepnote"><b>Your entries live only in this browser on this Mac.</b> They are lost if you clear the browser's history or website data, use a private window, or switch to another browser, another browser profile or another Mac. Nobody can bring them back. So save a file after every entry; it lands in your Downloads folder. Keep the newest one, for example beside this page.</p>
<p id="storestate" role="status"></p><div class="btns"><button type="button" class="btn main" id="savecsv">Save a CSV file</button><button type="button" class="btn" id="readcsv">Read a CSV file back</button><input type="file" id="file" accept=".csv,text/csv" hidden></div><div id="fileword" role="status" aria-live="polite"></div><p class="small" id="memory"></p>
<details class="tv"><summary>If no file appears: copy the text instead</summary><p class="small">Copy everything in the box into an empty TextEdit document and save it with the ending .csv.</p><textarea id="csvtext" readonly rows="6" spellcheck="false" aria-label="Text of the CSV file"></textarea><div class="btns"><button type="button" class="btn" id="copycsv">Copy the text</button></div></details></div>
<p class="small">The file holds every line ever typed: the rule and its version, the date, both prices, the reason, the time of typing, corrections with what they replaced, and a check number for each row. Reading a file back only adds what is missing here; it never removes or overwrites anything. Do not save the file again from Excel or Numbers: they rewrite dates and prices, and the page will notice.</p></section>"""


def page(p, rules, test, js):
    css = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S).strip(); draft = p["status"] != "frozen"; made = D.datetime.now(UTC).replace(microsecond=0)
    data = json.dumps({"format": 1, "status": p["status"], "frozen_at": p.get("frozen_at", ""), "made": int(made.timestamp()), "store": "paper-tracking-test" if test else "paper-tracking", "rules": [{"frozen": t, "version": v} for _, t, v in rules]}, ensure_ascii=True).replace("<", "\\u003c")
    csp = f"default-src 'none'; style-src 'unsafe-inline'; script-src 'sha256-{base64.b64encode(hashlib.sha256(js.encode()).digest()).decode()}'; img-src data:; base-uri 'none'; form-action 'none'"
    nav = [("now", "Now")] + [(f"r-{f['id']}", f["name"]) for f, _, _ in rules] + ([("save", "Save"), ("how", "How it works")] if rules else [])
    if rules:
        count = "one rule" if len(rules) == 1 else f"{['two', 'three', 'four', 'five', 'six'][len(rules) - 2] if len(rules) < 7 else len(rules)} rules"
        if draft: top = chip("ask", "--warn", "Draft, not started") + "<h1>The plan for following " + count + ' on paper is a draft</h1><div class="lede"><p>Nothing is frozen and nothing can be typed yet. Yellow places are still to be filled in. When the plan is frozen, this page is made again and starts.</p></div>'
        else:
            z = D.datetime.strptime(p["frozen_at"], "%Y-%m-%d %H:%M"); top = f'<p class="kicker">Plan frozen {day_words(z.date())} at {z.hour % 12 or 12}:{z:%M} {"am" if z.hour < 12 else "pm"} Pacific. On paper only.</p><h1>Following ' + count + ' on paper</h1><div class="lede"><p>The dates and the calculation were fixed before the first day. After each date you type two prices, or why there are none. The page keeps the score. It places no orders and suggests none.</p></div>'
        body = f'<section id="now" class="first">{top}<div id="cards"></div><noscript><p class="empty">Prices and score need the page to be opened in Safari or Chrome. The rules and all dates can be read here.</p></noscript></section>'
        body += "".join(rule_section(f, v, n, draft) for n, (f, _, v) in enumerate(rules, 1)) + SAVE.replace("{n}", str(len(rules) + 1)) + HOW.replace("{n}", str(len(rules) + 2)).replace("<!--TESTED-->", TESTED)
    else: body = nothing_page(p)
    title = ("TEST: " if test else "") + ("Following rules on paper" if rules else "Nothing to follow"); stamp = '<div class="testbar">TEST. A trial build with made-up numbers. Do not act on anything here.</div>\n' if test else '<div class="testbar">DRAFT, not started. The plan is not frozen; nothing can be typed yet.</div>\n' if draft and rules else ""
    return (f'<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<meta http-equiv="Content-Security-Policy" content="{csp}">\n<meta name="viewport" content="width=device-width,initial-scale=1">\n<meta name="color-scheme" content="light dark">\n<meta name="robots" content="noindex">\n<meta name="format-detection" content="telephone=no,date=no">\n<title>{esc(title)}</title>\n<link rel="icon" href="data:,">\n<style>{css}</style>\n</head>\n<body>\n{stamp}<div id="alarm" role="alert" hidden></div>\n'
            f'<header class="top"><div><nav aria-label="Sections">{"".join(f"<a href={chr(34)}#{a}{chr(34)}>{esc(b)}</a>" for a, b in nav)}</nav><button type="button" class="btn" id="theme">Look<span class="hm">: as this Mac</span></button></div></header>\n<main>\n{body}\n'
            f'<footer><p>Page made on {day_words(made.astimezone(LA).date())} from {"research/V15/results/tracking.json" if not test else "a test file"}. It loads nothing from the internet. It is a record of observations, not advice to trade.</p></footer>\n</main>\n<script type="application/json" id="plan">{data}</script>\n<script>{js}</script>\n</body>\n</html>\n')


CSS = r"""
:root{color-scheme:light;--plane:#f9f9f9;--surface:#fff;--sunk:#f3f4f6;--ink:#191919;--ink2:#5f5f5f;--grid:#e7e7e7;--axis:#c2c2c2;--line:rgba(11,11,11,.12);--s1:#257de0;--ref:#8a8a8a;--neg:#ec4647;--link:#1b64be;--good:#0aac23;--warn:#fbb315;--serious:#f18a59;--crit:#dc3c3d;--next:rgba(37,125,224,.09);--mark:#fff1cc;--markink:#5c4300;--shadow:0 1px 2px rgba(0,0,0,.05)}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])){color-scheme:dark;--plane:#0b0b0b;--surface:#191919;--sunk:#222;--ink:#efefef;--ink2:#a6a6a6;--grid:#303030;--axis:#474747;--line:rgba(255,255,255,.13);--s1:#338ced;--ref:#8f8f8f;--neg:#eb6263;--link:#84b9f3;--next:rgba(51,140,237,.17);--mark:#4a3a0c;--markink:#ffe3a1;--shadow:none}}
:root[data-theme="dark"]{color-scheme:dark;--plane:#0b0b0b;--surface:#191919;--sunk:#222;--ink:#efefef;--ink2:#a6a6a6;--grid:#303030;--axis:#474747;--line:rgba(255,255,255,.13);--s1:#338ced;--ref:#8f8f8f;--neg:#eb6263;--link:#84b9f3;--next:rgba(51,140,237,.17);--mark:#4a3a0c;--markink:#ffe3a1;--shadow:none}
*{box-sizing:border-box}[hidden]{display:none!important}
html{-webkit-text-size-adjust:100%;scroll-padding-top:64px}
body{margin:0;background:var(--plane);color:var(--ink);font:16px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:940px;margin:0 auto;padding:0 20px 72px}
h1,h2,h3{line-height:1.22;margin:0;font-weight:650;letter-spacing:-.011em;text-wrap:balance}
h1{font-size:clamp(26px,3.7vw,38px);letter-spacing:-.022em;margin:14px 0 12px;max-width:26ch}
h2{font-size:26px;margin-bottom:8px}h3{font-size:18px;margin:32px 0 8px}
p{margin:0 0 12px;max-width:70ch}a{color:var(--link);text-underline-offset:2px}
small,.small{font-size:13px;color:var(--ink2)}.muted{color:var(--ink2);font-weight:400}.mono{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:.86em;overflow-wrap:anywhere}
section{padding:50px 0 0}section.first{padding-top:30px}section>h2::before{content:attr(data-n);color:var(--ink2);font-weight:500;margin-right:.5em}
:focus-visible{outline:2px solid var(--s1);outline-offset:2px;border-radius:3px}
button,select,input,textarea{font:inherit;color:inherit}
.top{position:sticky;top:0;z-index:20;background:var(--plane);border-bottom:1px solid var(--line)}
.top>div{max-width:940px;margin:0 auto;padding:0 20px;display:flex;align-items:center;gap:16px}
.top nav{display:flex;gap:2px;overflow-x:auto;scrollbar-width:none;flex:1;min-width:0}.top nav::-webkit-scrollbar{display:none}
.top nav a{color:var(--ink2);text-decoration:none;font-size:14px;padding:12px 9px;white-space:nowrap}.top nav a:hover{color:var(--ink)}
.btn{background:var(--surface);border:1px solid var(--axis);border-radius:7px;padding:6px 13px;font-size:14.5px;cursor:pointer;white-space:nowrap}
.btn:hover:not(:disabled){border-color:var(--ink2)}.btn:disabled{opacity:.5;cursor:default}
.btn.main{background:var(--link);border-color:var(--link);color:#fff;font-weight:600}:root[data-theme="dark"] .btn.main{color:#0b0b0b}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .btn.main{color:#0b0b0b}}
.btn.small{padding:3px 9px;font-size:13px;color:var(--ink)}
.btns{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0 4px}
.kicker{font-size:14px;color:var(--ink2);margin:0 0 10px}.lede p{font-size:17px;max-width:66ch;margin-bottom:8px}
.chip{display:inline-flex;align-items:center;gap:6px;font-size:13px;font-weight:600;line-height:1.3}.chip svg{flex:none;width:14px;height:14px}
.chip.big{font-size:15px;border:1px solid var(--line);border-radius:99px;padding:5px 13px 5px 9px;background:var(--surface)}.chip.big svg{width:17px;height:17px}
.testbar{background:#fbb315;color:#0b0b0b;text-align:center;font-weight:650;padding:7px 14px;font-size:14.5px}
#alarm{background:var(--crit);color:#fff;text-align:center;font-weight:600;padding:9px 16px;font-size:15px}
.box{background:var(--surface);border:1px solid var(--line);border-radius:10px;box-shadow:var(--shadow)}.pad{padding:16px 18px}
.box+p.small{margin-top:9px}.fill{background:var(--mark);color:var(--markink)!important;border-radius:4px;padding:1px 6px;font-size:14px}p.fill{display:inline-block}li small.fill{display:inline-block;margin-top:3px}
.warn{border-left:3px solid var(--warn);padding-left:13px;max-width:78ch}
.empty{background:var(--sunk);border-radius:8px;padding:12px 15px;color:var(--ink2);margin:10px 0;max-width:none}

#cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,390px),1fr));gap:14px;margin:22px 0 0}
.card{padding:16px 18px;display:flex;flex-direction:column;gap:9px}.card h3{margin:0;font-size:18px}.card h3 a{color:inherit;text-decoration:none}.card h3 a:hover{text-decoration:underline}
.card p{margin:0}.say{font-size:17px;font-weight:600;line-height:1.4}.card .next{border-top:1px solid var(--grid);padding-top:9px}
.count{font-size:22px;font-weight:640;letter-spacing:-.015em;display:block}
.figs{display:flex;flex-wrap:wrap;gap:1px;background:var(--line);border:1px solid var(--line);border-radius:10px;overflow:hidden;margin:14px 0 10px}
.fig-t{flex:1 1 30%;background:var(--surface);padding:12px 15px 11px}.fig-t b{display:block;font-size:25px;line-height:1.15;font-weight:640;letter-spacing:-.02em;white-space:nowrap}.fig-t b.two{font-size:19px;line-height:1.5}
.fig-t span{display:block;font-size:14px;margin-top:3px}.fig-t small{display:block;font-size:12px;margin-top:2px;line-height:1.35}
.score .say{margin:16px 0 4px;max-width:66ch}.score .chip,.card .chip{font-size:16.5px;align-items:flex-start}.score .chip svg,.card .chip svg{width:16px;height:16px;margin-top:3px}

.tw{overflow-x:auto;-webkit-overflow-scrolling:touch;background:var(--surface);border:1px solid var(--line);border-radius:10px;margin:8px 0 6px;max-width:100%}.tw.in{border-radius:7px;margin:0 0 6px}
table{border-collapse:collapse;width:100%;font-size:14px;line-height:1.42;font-variant-numeric:tabular-nums}
th,td{padding:8px 11px;text-align:left;vertical-align:top;border-bottom:1px solid var(--grid)}tbody tr:last-child>td{border-bottom:0}
thead th{font-weight:600;font-size:13px;color:var(--ink2);vertical-align:bottom}td small{display:block;line-height:1.35;margin-top:1px}.r{text-align:right;white-space:nowrap}
.plan .n{color:var(--ink2);width:46px;text-align:right}.plan td:nth-child(2){width:31%}.plan .st{width:27%}
.ft{display:block;white-space:nowrap}.ft i{font-style:normal;color:var(--ink2);display:inline-block;width:2.6em;font-size:13px}
.plan tr.is-next>td{background:var(--next)}.plan tr.is-next>td:first-child{box-shadow:inset 3px 0 0 var(--s1)}
.shut{color:var(--ink)}.shut::before{content:"!";display:inline-block;width:15px;height:15px;line-height:15px;border-radius:50%;background:var(--warn);color:#0b0b0b;text-align:center;font-weight:700;font-size:11px;margin-right:5px}
.st b{font-weight:640}.st b+.tag{margin-left:6px}#memory{margin:12px 0 0;max-width:78ch}.st .btn{margin-top:4px}.tag{display:inline-block;font-size:12px;border:1px solid var(--axis);border-radius:5px;padding:0 6px;margin:2px 4px 0 0;color:var(--ink2);white-space:nowrap}
details.cal{margin:8px 0}details.cal>summary{cursor:pointer;font-weight:600;font-size:15px;padding:6px 0;width:max-content;max-width:100%}
dl.kv{display:grid;grid-template-columns:minmax(120px,176px) 1fr;gap:0;margin:0;font-size:14.5px}dl.kv dt,dl.kv dd{margin:0;padding:10px 14px;border-bottom:1px solid var(--grid);min-width:0}dl.kv dt{color:var(--ink2)}
dl.kv dt:last-of-type,dl.kv dd:last-of-type{border-bottom:0}dl.kv p{margin:0 0 6px}dl.kv p:last-child{margin-bottom:0}dl.kv ul,dl.kv ol{margin:4px 0 0;padding-left:20px}dl.kv li{margin-bottom:6px;max-width:70ch}dl.kv li small{display:block}
ul.facts,ol.steps{padding-left:22px;max-width:74ch;margin:6px 0 0}ul.facts li,ol.steps li{margin-bottom:7px}

.form{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:15px 18px;margin:8px 0}.form h4{margin:0 0 3px;font-size:16px;line-height:1.3;font-weight:640}
.form .fields{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,250px),1fr));gap:12px 18px;margin:12px 0 4px}
.form label{display:block;font-size:14px;line-height:1.4}.form label small{display:block}.form input[type=text],.form select,textarea{display:block;width:100%;margin-top:5px;background:var(--surface);border:1px solid var(--axis);border-radius:7px;padding:8px 10px;font-size:16px;font-variant-numeric:tabular-nums}
.form input:disabled,.form input:read-only{background:var(--sunk)}.form input[aria-invalid=true]{border-color:var(--crit);box-shadow:0 0 0 1px var(--crit)}
.pick{display:flex;flex-wrap:wrap;gap:6px 18px;margin:10px 0 0;font-size:14.5px;border:0;padding:0}.pick legend{font-size:13px;color:var(--ink2);padding:0;margin-bottom:3px}.pick label{display:inline-flex;gap:7px;align-items:center;font-size:14.5px}
.pre{font-size:14.5px;min-height:1.5em;margin:10px 0 0}.bad{border-left:3px solid var(--crit);padding-left:11px;margin:10px 0 0;font-size:14.5px}.ask{border-left:3px solid var(--warn);padding-left:11px;margin:10px 0 0;font-size:14.5px}.bad p,.ask p{margin:0 0 3px}
.wait{display:flex;flex-wrap:wrap;gap:7px;margin:8px 0 4px;align-items:center}
textarea{font:12px/1.45 ui-monospace,Menlo,monospace}#fileword p{margin:8px 0 0}
s{color:var(--ink2)}details.tv{margin:12px 0 0;font-size:14px}details.tv>summary{cursor:pointer;color:var(--link);width:max-content;max-width:100%}

figure{margin:16px 0 8px}figcaption b{display:block;font-size:15px;font-weight:640}figcaption span{display:block;font-size:13.5px;color:var(--ink2);max-width:78ch;margin-bottom:6px}
svg.run{display:block;width:100%;overflow:visible;touch-action:pan-y}svg text{font:12px system-ui,-apple-system,"Segoe UI",sans-serif;fill:var(--ink2);font-variant-numeric:tabular-nums}svg text.v{fill:var(--ink);font-weight:600}svg text.halo{paint-order:stroke;stroke:var(--plane);stroke-width:4px;stroke-linejoin:round}
.gl{stroke:var(--grid);stroke-width:1;shape-rendering:crispEdges}.ax{stroke:var(--axis);stroke-width:1;shape-rendering:crispEdges}.l1{fill:none;stroke:var(--s1);stroke-width:2;stroke-linejoin:round;stroke-linecap:round}.l2{fill:none;stroke:var(--ref);stroke-width:2;stroke-linejoin:round}
.rl{fill:none;stroke:var(--ink2);stroke-width:1.5;stroke-dasharray:6 4}.xh{stroke:var(--ink2);stroke-width:1;shape-rendering:crispEdges}.dot{fill:var(--s1);stroke:var(--plane);stroke-width:2}.dot.x{fill:var(--crit)}
.tip{position:fixed;z-index:60;pointer-events:none;background:var(--ink);color:var(--plane);font-size:13px;line-height:1.4;border-radius:7px;padding:7px 10px;max-width:300px;box-shadow:0 3px 14px rgba(0,0,0,.25)}.tip b{font-weight:650;margin-right:7px;font-variant-numeric:tabular-nums}
footer{border-top:1px solid var(--line);margin-top:56px;padding-top:18px;font-size:13.5px;color:var(--ink2)}
@media (max-width:640px){main{padding:0 14px 56px}.top>div{padding:0 8px 0 6px;gap:6px}.hm{display:none}h2{font-size:23px}section{padding-top:40px}.lede p{font-size:16.5px}
 .fig-t{flex:1 1 40%;padding:11px 12px}.fig-t b{font-size:22px}.fig-t b.two{font-size:17px}
 dl.kv{grid-template-columns:1fr}dl.kv dt{border:0;padding-bottom:0;font-size:13px}dl.kv dd{padding-top:2px}
 table.plan,.plan tbody{display:block}.plan thead{display:none}.plan tr{display:grid;grid-template-columns:34px 1fr auto;gap:0 8px;padding:9px 12px 9px 6px;border-bottom:1px solid var(--grid)}.plan tbody tr:last-child{border-bottom:0}
 .plan td{border:0;padding:0;width:auto!important}.plan td.n{grid-row:1/3;text-align:right}.plan td:nth-child(3){grid-column:2/4;grid-row:2;color:var(--ink2);font-size:13.5px;margin-top:2px}.plan .st{text-align:right;max-width:44vw}.plan tr.is-next{background:var(--next);box-shadow:inset 3px 0 0 var(--s1)}.plan tr.is-next>td,.plan tr.is-next>td:first-child{background:none;box-shadow:none}
 .form{padding:13px 13px}.btn{padding:8px 13px}.btn.small{padding:7px 12px;font-size:14px}details>summary{padding-top:8px!important;padding-bottom:8px!important}.tag{white-space:normal}table.typed{min-width:620px}}
@media (prefers-reduced-motion:no-preference){html{scroll-behavior:smooth}}
@media print{:root:root:root{color-scheme:light;--plane:#fff;--surface:#fff;--sunk:#f5f5f5;--ink:#000;--ink2:#444;--grid:#ddd;--axis:#aaa;--line:#ccc;--s1:#257de0;--next:#e9f2fc}*{-webkit-print-color-adjust:exact;print-color-adjust:exact}.top,.btn,.btns,.entry,.tip,textarea{display:none!important}main{max-width:none;padding:0}body{font-size:10.5pt}tr,.fig-t{break-inside:avoid}}
"""


def frozen_page(path):
    """{rule: fingerprint} of a frozen page that is about to be replaced."""
    try: d = json.loads(re.search(r'<script type="application/json" id="plan">(.*?)</script>', path.read_text(encoding="utf-8"), re.S).group(1)); return {json.loads(x["frozen"])["id"]: x["version"] for x in d["rules"]} if d["status"] == "frozen" else {}
    except (OSError, AttributeError, ValueError, KeyError): return {}


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument("--data", default=str(REAL)); a.add_argument("--out"); z = a.parse_args()
    source = Path(z.data).resolve(); test = source != REAL.resolve(); out = Path(z.out).resolve() if z.out else PAGE if not test else sys.exit("a test build needs --out")
    if test and out == PAGE.resolve(): sys.exit("a test must not be written over the real page")
    confirm_calendars(); p = json.loads(source.read_text(encoding="utf-8")); js = (HERE / "tracker.js").read_text(encoding="utf-8").strip(); code = scoring_text(js)
    if p.get("status") not in ("not_started", "frozen"): sys.exit('"status" must be "not_started" or "frozen"')
    rules = [freeze(r, code) for r in p.get("rules") or []]; left = places(p.get("rules") or [], "rules") + (places(p.get("nothing") or {}, "nothing") if not rules else [])
    if len({f["id"] for f, _, _ in rules}) != len(rules): sys.exit("two rules have the same id")
    if rules and p["status"] == "frozen":
        if left: sys.exit("not frozen, these places are still open:\n" + "\n".join(f"  {k}: {v}" for k, v in left))
        try: at = D.datetime.strptime(p["frozen_at"], "%Y-%m-%d %H:%M").replace(tzinfo=LA)
        except (KeyError, ValueError): sys.exit('"frozen_at" must look like 2026-12-24 20:50')
        if not test and at > D.datetime.now(UTC) + D.timedelta(minutes=15): sys.exit('"frozen_at" lies in the future')
        for f, _, _ in rules:
            if f["trades"][0]["a"] * 60 <= at.timestamp(): sys.exit(f"{f['id']}: its first trade begins before the freeze")
            if len(f["trades"]) < f["minimum_sample"]: sys.exit(f"{f['id']}: the calendar holds {len(f['trades'])} trades, fewer than the minimum sample {f['minimum_sample']}. Move last_date.")
    if not rules:
        n = p.get("nothing") or {}
        if left: sys.exit("still open:\n" + "\n".join(f"  {k}: {v}" for k, v in left))
        if not (n.get("headline") and n.get("next") and isinstance(n.get("why"), list) and n["why"]): sys.exit('no rule: "nothing" needs headline, why (a list of sentences) and next')
    before = frozen_page(out)
    text = page(p, rules, test, js); tmp = out.with_suffix(".tmp"); tmp.write_text(text, encoding="utf-8"); os.replace(tmp, out)
    print(f"built {out} ({len(text.encode()) / 1e3:.0f} KB), {'TEST, ' if test else ''}{p['status'].replace('_', ' ') if rules else 'no rule to follow'}")
    for f, _, v in rules: print(f"  {f['id']}: fingerprint {code_words(v)}, {len(f['trades'])} trades from {f['trades'][0]['k']} to {f['trades'][-1]['k']}" + (f", {len(f['others'])} comparison days" if f.get("others") else ""))
    for i, v in before.items():
        now = {f["id"]: w for f, _, w in rules}.get(i)
        if now != v: print(f"  MIND: the page that was here had frozen {i} as {code_words(v)}. " + (f"It is now {code_words(now)}: entries typed under the old plan are kept, but no longer counted." if now else "That rule is no longer on the page."))
    if left: print("still to be filled in:"); [print(f"  {k}: {v}") for k, v in left]


if __name__ == "__main__": main()
