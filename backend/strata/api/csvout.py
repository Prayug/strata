"""Tables that Excel and Numbers open as they are meant (V14): the one writer of every CSV file, and the files of a saved result.

- The first line is the header. A name carries its unit or its time zone in brackets: "pnl ($)", "entry (New York)".
- A time is New York time written 2024-03-25 10:00:00, which both programs read as a date and a time.
- A number stays a number. A text that a spreadsheet would run as a formula (it begins with = + - @, a tab or a return) gets an
  apostrophe in front.
- Nothing but the table is in the file. Lines about the plan above the header would become the header and the first rows of the
  table in Numbers, and would be sorted in among the rows. The exact plan and the version of the stored data are in a second file
  (`about`) instead; every row of a table names the result that both belong to.
"""
from __future__ import annotations

import csv
import io
import json
import math
import re
from datetime import datetime, timezone
from typing import Any, Iterable

from fastapi.responses import Response

from strata.core import calendar as cal
from strata.core import madeup

NEW_YORK = "New York"  # as a column's unit: its values are moments (or minutes of the day) and are written as New York time
UTF8 = "\ufeff"  # without this mark Excel takes the file for another alphabet and spoils accents and dashes
FORMULA = ("=", "+", "-", "@", "\t", "\r")


def new_york(v: Any) -> Any:
    """A moment (unix seconds, or a text with its time zone) as New York time, and a minute of the day as a clock time. A text
    without a time zone is New York time already."""
    if v is None or v == "":
        return None
    if isinstance(v, str):
        try:
            d = datetime.fromisoformat(v.replace("Z", "+00:00"))
        except ValueError:
            return v
        if d.tzinfo is None:
            return v
    elif not math.isfinite(v):
        return None
    elif 0 <= v < 1440:
        return f"{round(v) // 60:02d}:{round(v) % 60:02d}"
    else:
        d = datetime.fromtimestamp(v, timezone.utc)
    return d.astimezone(cal.ET).strftime("%Y-%m-%d %H:%M:%S")


def cell(v: Any) -> Any:
    if isinstance(v, float):
        return round(v, 10) + 0.0 if math.isfinite(v) else ""  # 6.3, not 6.300000000000001, and never -0.0
    s = "" if v is None else str(v)
    if s[:1] in FORMULA:
        try:
            float(s)
        except ValueError:
            return "'" + s
    return s


def table(columns: dict[str, str], rows: Iterable[dict]) -> str:
    """The text of a file. `columns` gives each column's name and its unit ("" for none, NEW_YORK for a time)."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([cell(f"{c} ({unit})" if unit else c) for c, unit in columns.items()])
    for r in rows:
        w.writerow([cell(new_york(r.get(c)) if unit == NEW_YORK else r.get(c)) for c, unit in columns.items()])
    return UTF8 + buf.getvalue()


def download(body: str, name: str) -> Response:
    """`body` as a file to keep. `name` is made of ids, dates and words of Strata's own, never of a text somebody typed."""
    return Response(body, media_type="text/csv" if name.endswith(".csv") else "text/plain", headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ----------------------------------------------------------------------------- the files of a saved result
def _level(symbol: str) -> str:
    """The unit of an instrument's own price: an index has points, a share or a fund has dollars."""
    from strata.plan import library as L
    store = L._market_store()
    return "points" if store is not None and store.symbol_meta(symbol).kind in ("index", "volatility_index") else "$"


def _made_up(symbol: str, series: dict | None = None) -> bool:
    """Whether these prices were invented: the whole library's (strata.core.madeup), the symbol's, or the futures series' of a result."""
    from strata.plan import library as L
    if madeup.made_up() or bool((series or {}).get("synthetic")):
        return True
    store = L._market_store()
    return series is None and store is not None and store.is_synthetic(symbol)


def _ends(rid: str | None, made_up: bool) -> tuple[dict, dict]:
    """The last columns of a table and what every row has in them: that its prices were made up when they were (a table travels
    without its page), and the result it belongs to."""
    ends = {**({"prices": "SYNTHETIC, not market prices"} if made_up else {}), **({"result id": rid} if rid else {})}
    return dict.fromkeys(ends, ""), ends


def _yes(v: Any) -> str:
    return "yes" if v else "no"


def _chosen(rows: list[dict], key: str, only: str | None, what: str) -> tuple[list[dict], str]:
    """The rows a page shows of its list, and what the file's name says about it ("-346-of-474"): the rows whose `key` is in `only`, such as
    "3,7-12" for numbers or "2025-04-09,2025-04-10" for days. None is the whole list. One that is not in the list is refused by name: a file with
    fewer rows than were asked for would pass for the whole choice."""
    from strata.plan import library as L
    if only is None:
        return rows, ""
    have, keep = {str(r[key]) for r in rows}, set()
    for part in filter(None, (x.strip() for x in only.split(","))):
        run = re.fullmatch(r"(\d{1,7})-(\d{1,7})", part)
        some = (str(n) for n in range(int(run[1]), int(run[2]) + 1)) if run and int(run[1]) <= int(run[2]) else [part]
        for one in some:      # stops at the first that is not there, so at most one more step than there are rows
            if one not in have:
                raise L.LibraryError("invalid", f"There is no {what} {one[:40]!r} in this result, so no file was made.")
            keep.add(one)
    if not keep:
        raise L.LibraryError("invalid", f"No {what} was chosen, so no file was made.")
    out = [r for r in rows if str(r[key]) in keep]
    return out, f"-{len(out)}-of-{len(rows)}" if len(out) < len(rows) else ""


def trades(rid: str, only: str | None = None) -> Response:
    """The trades of a backtest, as its page lists them, all of them or those of `only`. In each row before costs - commissions - slippage = after costs."""
    from strata.plan import insight as I
    from strata.plan import library as L
    shown, rec = L.trade_rows(rid)["rows"], L.record(rid)  # the first refuses a study and a withheld result
    sym = str(rec.get("symbol") or "underlying")
    last, ends = _ends(rid, _made_up(sym))
    price = "$ per share" + ("; several legs together, a credit negative" if any(len(r["legs"]) > 1 for r in shown) else "")
    columns = {"trade": "", "date": "", "position": "", "what was traded": "", "entry": NEW_YORK, "exit": NEW_YORK, "units": "", "contracts": "", "entry price": price,
               "exit price": price, "before costs": "$", "commissions": "$", "slippage": "$", "after costs": "$", "buying power used": "$", "best while open": "$",
               "worst while open": "$", f"{sym} at entry": _level(sym), f"{sym} at exit": _level(sym), "how it closed": "", "age of the exit price": "seconds", **last}
    rows = [{"trade": r["n"], "date": r["date"], "position": r["position"], "what was traded": L._what(t, with_exp=True), "entry": t.get("entry_ts"), "exit": t.get("exit_ts"),
             "units": r["units"], "contracts": r["contracts"], "entry price": r["entry_price"], "exit price": r["exit_price"], "before costs": r["before_costs"],
             "commissions": float(t.get("commissions") or 0), "slippage": I.trade_slippage(t), "after costs": r["pnl"], "buying power used": t.get("max_risk"),
             "best while open": t.get("mfe"), "worst while open": t.get("mae"), f"{sym} at entry": t.get("entry_spot"), f"{sym} at exit": t.get("exit_spot"),
             "how it closed": r["exit_words"], "age of the exit price": r["exit_price_age_seconds"], **ends} for t, r in zip(I._trades(rec), shown)]
    rows, part = _chosen(rows, "trade", only, "trade")
    return download(table(columns, rows), f"strata-{rid}-trades{part}.csv")


OUTCOMES = {"hit": "yes", "miss": "no", "unknown": "not known"}


def _unit(kind: str | None, label: str | None, symbol: str) -> str:
    """The unit of a study's values, from what sort of number they are."""
    return {"percent": "%", "price": _level(symbol), "points": "points", "time": NEW_YORK, "volume": "shares", "vix": "points", "count": "sessions"}.get(kind, label or "")


def _beside(rid: str, src: dict, plan: Any, own: dict[str, Any], unit: str) -> tuple[dict[str, str], dict[str, dict]]:
    """What a study's page has beside each day's answer: the answer of every group that asks something else of the same day ("Always guess up" beside
    "Follow the candle"), and how far the price went between the moments the study is about. ({column: unit}, {day: its cells}); a move that is the
    answer itself is not written twice, and none stands here where the page has none (the stored prices have changed since)."""
    from strata.api.plan_api import _kit
    from strata.plan import library as L
    from strata.plan import moves, render
    columns: dict[str, str] = {}
    cells: dict[str, dict] = {}

    def add(name: str, unit_: str, of: dict[str, Any]) -> None:
        columns[name] = unit_
        for d, x in of.items():
            cells.setdefault(d, {})[name] = x
    asked = {str(g.label): g.measure for g in getattr(plan, "groups", None) or [] if getattr(g, "measure", None) is not None}
    for g in moves.groups(src):
        said = g.get("values") if "values" in g else {d: OUTCOMES[k] for k in OUTCOMES for d in g.get(k) or []}
        if any(own.get(d) != x for d, x in said.items()):
            what = getattr(asked.get(g["label"]), "outcome", None)
            add(f"{g['label']}: {render.condition(what)}" if what is not None else f"{g['label']}: its answer", unit if "values" in g else "", said)
    try:
        got = L.session_moves(rid, _kit())
    except L.LibraryError:
        got = {"columns": [], "rows": {}}
    for i, name in enumerate(got["columns"]):
        of = {d: x[i] for d, x in got["rows"].items() if i < len(x)}
        if name not in columns and not all(isinstance(x, (int, float)) and of.get(d) is not None and abs(x - of[d]) < 1e-3 for d, x in own.items()):
            add(name, "%", of)
    return columns, cells


def _listed(raw: dict) -> dict[str, Any]:
    """{day: what is said of it}, in order, of a measure that is a list of days itself: the days a study was asked to list, all that it stored (its
    page shows the first of them), or for each day of a race what came first. {} for every other measure."""
    if raw.get("type") == "rows":
        return {str(r["date"]): r["values"] for r in raw.get("rows") or []}
    return dict(sorted((str(d), k) for k, days in raw["dates"].items() for d in days)) if raw.get("type") == "race" and raw.get("dates") else {}


def _list_columns(rec: dict, measure: int, raw: dict, symbol: str) -> tuple[dict[str, str], Any]:
    """The columns of such a list with their units, and what writes one day's entry under them."""
    from strata.plan import insight as I
    from strata.plan import render, schema
    from strata.plan import result as RS
    m = I._plan(rec).measures()[measure]
    if raw["type"] == "race":
        words = {"a_first": render.reaches(m.a), "b_first": render.reaches(m.b), "same_minute": "both in the same minute", "neither": "neither"}
        return {"what came first": ""}, lambda k: {"what came first": words[k]}
    names = [c.label if c.label not in ("session", "group", "prices", "result id") else f"{c.label}, column {i}" for i, c in enumerate(m.columns, 1)]
    return ({n: _unit(*RS.measure_unit(schema.Statistics(value=c.value), rec.get("plan")), symbol) for n, c in zip(names, m.columns)}, lambda values: dict(zip(names, values)))


def sessions(rid: str, measure: int = 0, outcome: str = "all", group: str | None = None, only: str | None = None) -> Response:
    """The sessions behind one measure of a study, as its page lists them, all of them or those of one outcome, of one group and of `only` some days."""
    from strata.plan import insight as I
    from strata.plan import library as L
    outcome = (outcome or "all").strip().lower()
    rows, labels = L._sessions(rid, measure, outcome)  # refuses a backtest, a withheld result and a measure that is not there
    rec = L.record(rid)
    sym, raw = str(rec.get("symbol") or ""), I._measure_parts(rec)[int(measure)]["raw"] or {}
    if raw.get("type") in ("rows", "race"):
        if outcome != "all":
            raise L.LibraryError("invalid", "This measure is a list of days, not an outcome: ask for outcome=all.")
        columns, written = _list_columns(rec, int(measure), raw, sym)
        src = rec if not int(measure) else rec["more"][int(measure) - 1]
        of = {str(g.get("label")): _listed(g.get("measure") or {}) for g in ((src.get("_raw") or {}).get("first") or {}).get("groups") or []}
        rows = [{"session": d, **written(x), "groups": [k for k, days in of.items() if d in days]} for d, x in _listed(raw).items()]
    else:
        rows, labels, words, kind, unit = L.sessions_behind(rid, measure, outcome)
        said = {r["date"]: OUTCOMES[r["outcome"]] if r["outcome"] else r["value"] for r in rows}
        more, cells = _beside(rid, rec if not int(measure) else rec["more"][int(measure) - 1], I._plan(rec), said, _unit(kind, unit, sym)) if rows else ({}, {})
        columns = {words: _unit(kind, unit, sym), **more}
        rows = [{"session": r["date"], **{c: x for c, x in cells.get(r["date"], {}).items() if c in more}, words: said[r["date"]], "groups": r.get("groups") or []} for r in rows]
    name = f"strata-{rid}-sessions" + (f"-measure-{int(measure) + 1}" if measure else "") + (f"-{OUTCOMES[outcome].replace(' ', '-')}" if outcome != "all" else "")
    if group is not None:
        if group not in labels:
            raise L.LibraryError("invalid", f"This study has no group {group[:60]!r}. Its groups are: {'; '.join(labels)}." if labels else "This study has no groups.")
        rows, name = [r for r in rows if group in r["groups"]], f"{name}-group-{labels.index(group) + 1}"
    rows, part = _chosen(rows, "session", only, "day")
    name += part
    last, ends = _ends(rid, _made_up(sym))
    columns = {"session": "", **columns, **({"group": ""} if labels else {}), **last}
    return download(table(columns, ({**r, "group": "; ".join(r["groups"]), **ends} for r in rows)), f"{name}.csv")


def minutes(symbol: str, day: str) -> Response:
    """The stored one-minute bars of one regular session."""
    from strata.plan import library as L
    got = L.bars(symbol, day)
    if not got["bars"]:
        raise L.LibraryError("not_found", f"No one-minute bars of {got['symbol']} are stored for {got['date']}.")
    level = _level(got["symbol"])
    last, ends = _ends(None, _made_up(got["symbol"]))
    columns = {"minute it starts": NEW_YORK, "open": level, "high": level, "low": level, "close": level, "volume": "shares", **last}
    return download(table(columns, ({**dict(zip(columns, b)), **ends} for b in got["bars"])), f"strata-{got['symbol']}-{got['date']}-minutes.csv")


def _not_withheld(rec: dict) -> None:
    from strata.plan import insight as I
    from strata.plan import library as L
    if not I.confirmed(rec) and not I.no_result(rec):
        raise L.LibraryError("withheld", "This result is withheld as unconfirmed: a check of it failed, so there is nothing of it to take away.")


def about(rid: str, rec: dict | None = None) -> Response:
    """The file beside a result's tables: what was asked and calculated in words, the version of the stored data, and the exact
    plan, which is the last thing in it. `rec` is given for a futures result."""
    from strata.plan import affected as AF
    from strata.plan import library as L
    from strata.plan import words as W
    rec = rec or L.record(rid)
    _not_withheld(rec)
    asked, changes = L.asked_and_changed(rec.get("question"), rec.get("origin"))
    stale = L.stale_of(rid, rec)
    made, now = (new_york(x) for x in (rec.get("created"), datetime.now(timezone.utc).isoformat()))
    data = rec.get("data_fingerprint") or (rec.get("series") or {}).get("fingerprint") or "not recorded"
    made_up = bool((rec.get("series") or {}).get("synthetic")) or _made_up(str(rec.get("symbol") or ""))
    out = [W.title(rec.get("plan")), f"Strata result {rid}, calculated {made} New York time by engine {rec.get('engine_version') or '(not recorded)'}."]
    out += ["Its prices are SYNTHETIC, made up to try things out: it says nothing about a market."] if made_up else []
    out += [f"Asked as: {' '.join(asked.split())}"] if asked.strip() else []
    out += [f"Changed before it was run again: {'; '.join(changes)}"] if changes else []

    def part(head: str, lines: list) -> None:
        if lines:
            out.extend(["", head.upper(), *(" ".join(str(x).split()) for x in lines)])
    part("The answer", [rec.get("headline")] if rec.get("headline") else [])
    part("What was calculated", [rec["reading"]] if rec.get("reading") else [])
    part("What was assumed", [f"- {a}" for a in rec.get("assumptions") or []])
    part("How it is calculated", [f"- {a}" for a in rec.get("conventions") or []])
    part("What to know about it", [f"- {a}" for a in rec.get("notes") or []])
    part("Is it up to date?", [f"This file was made {now} New York time.", AF.in_words(stale) or "Nothing that changes this result had changed since it was calculated."])
    part("The version of the stored data and of the calculation", [
        f"Stored data: {data}", f"Calculation: {rec.get('code_fingerprint') or 'not recorded'}, engine {rec.get('engine_version') or 'not recorded'}",
        "The same plan on the same stored data and with the same calculation gives the same figures. Two results whose stored data have the same number read the same prices."])
    part("The exact plan", ["This is what was calculated, in the form Strata reads."])
    return download(UTF8 + "\n".join(out) + "\n\n" + json.dumps(rec.get("plan") or {}, indent=2, ensure_ascii=False) + "\n", f"strata-{rid}-about.txt")


# ---- a futures result: its own fields, from its own page (strata.futures.web)
FUTURES_PRICES = ("entry", "target_price", "stop_price", "open", "high", "low", "close", "level", "other_level", "continuation_level", "move", "then_range", "change", "abs_change", "range")
FUTURES_UNITS = {**dict.fromkeys(FUTURES_PRICES, "points"), "time": NEW_YORK, "entry_clock": NEW_YORK, "start": NEW_YORK, "start_window_zone": "the window's own time zone",
                 "first_change": "%", "second_change": "%", "volume": "contracts", "share_of_day_range": "1 is all of it", "share_of_day_volume": "1 is all of it"}


def _futures_record(rec: dict, kind: str) -> None:
    from strata.plan import library as L
    _not_withheld(rec)
    if rec.get("kind") != kind:
        raise L.LibraryError("invalid", "This is a study: it has sessions, not trades." if kind == "backtest" else "This is a backtest: it has trades, not sessions.")


def futures_trades(rid: str, rec: dict, only: str | None = None) -> Response:
    """The trades of a futures backtest, as its page lists them, all of them or those of `only`. In each row before costs - commission - slippage = after costs."""
    from strata.futures import web as FW
    from strata.futures.tools import EXIT_WORDS
    _futures_record(rec, "backtest")
    shown = FW.result_page(rid).get("trades") or []
    wiped = "entered after the account reached zero"
    last, ends = _ends(rid, _made_up(str(rec.get("symbol") or ""), rec.get("series") or {}))
    columns = {"trade": "", "trade date": "", "contract": "", "side": "", "entry": NEW_YORK, "exit": NEW_YORK, "contracts": "", "entry price": "points", "exit price": "points",
               "result": "points", "before costs": "$", "commission": "$", "slippage": "$", "after costs": "$", "best while open": "$", "worst while open": "$", "closed by": "",
               "stop and target in one bar": "", **({wiped: ""} if any(t.get("after_wiped_out") for t in shown) else {}), **last}
    rows = [{**{c: t.get(c.replace(" ", "_")) for c in ("trade date", "contract", "side", "contracts", "entry price", "exit price", "before costs", "commission", "slippage")},
             "trade": t["id"], "entry": t.get("entry_time"), "exit": t.get("exit_time"), "result": t.get("points"), "after costs": t["pnl"], "best while open": t.get("mfe"),
             "worst while open": t.get("mae"), "closed by": EXIT_WORDS.get(t.get("exit_reason"), str(t.get("exit_reason") or "not recorded").replace("_", " ")),
             "stop and target in one bar": _yes(t.get("ambiguous")), wiped: _yes(t.get("after_wiped_out")), **ends} for t in shown]
    rows, part = _chosen(rows, "trade", only, "trade")
    return download(table(columns, rows), f"strata-{rid}-trades{part}.csv")


def futures_rows(rid: str, rec: dict, outcome: str = "all", only: str | None = None) -> Response:
    """The rows behind a futures study, as its page lists them, all of them, those of one outcome or those of `only`: their places in the stored
    list, from 1 (a day can have several rows)."""
    from strata.plan import library as L
    _futures_record(rec, "study")
    rows = rec.get("_rows") or []
    if outcome != "all":
        known = sorted({str(r["outcome"]) for r in rows if r.get("outcome")})
        if outcome not in known:
            raise L.LibraryError("invalid", f"The rows of this study have the outcomes: {', '.join(known)}." if known else "The rows of this study have no outcome to choose by.")
        rows = [r for r in rows if r.get("outcome") == outcome]
    numbered, part = _chosen([{"place": i, "row": r} for i, r in enumerate(rows, 1)], "place", only, "row")
    rows = [x["row"] for x in numbered]
    move = ((rec.get("plan") or {}).get("measure") or {}).get("move")
    units = {**FUTURES_UNITS, "threshold": "%" if isinstance(move, dict) and move.get("percent") is not None else "points"}
    keys = list(dict.fromkeys(k for r in rows for k in r))
    names = {k: k.replace("_", " ") for k in keys}
    last, ends = _ends(rid, _made_up(str(rec.get("symbol") or ""), rec.get("series") or {}))
    columns = {**{names[k]: NEW_YORK if k.endswith("_time") else units.get(k, "") for k in keys}, **last}
    return download(table(columns, ({**{names[k]: _yes(v) if isinstance(v, bool) else v for k, v in r.items()}, **ends} for r in rows)),
                    f"strata-{rid}-sessions{'' if outcome == 'all' else '-' + outcome.replace('_', '-')}{part}.csv")
