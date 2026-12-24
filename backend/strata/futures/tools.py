"""What the toolkit's hooks call for futures (V13 F4): a thin layer over plan, run and the result store.

The toolkit (`strata/plan/toolkit.py`) adds no tool for futures: its existing tools hand a futures plan or a futures record to the
function of the same name here (hooks P3-P9 of docs/FUTURES_DESIGN.md). Until those hooks are applied, `check_plan`, `run` and
`run_many` below do what the toolkit would, so the tools can be driven from a script. Errors are returned as {"error": ...} with
problems that name their place in the plan, as the toolkit does.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from strata.data.store import DatasetKey
from strata.futures import plan as P
from strata.futures import render as R
from strata.futures import sessions, specs
from strata.futures import types as T
from strata.plan.validate import PlanError

SHORT_SAMPLE_DATES = 250  # under about a year of trade dates a futures result is a short sample of one market period: the brief says so
NO_ETF = "Never answer a futures question with QQQ, SPY, IWM or DIA bars: an ETF is not the future (other hours, no roll, other costs)."
# V13 fix4 (users r1): people use the application, not a terminal: the import form comes first, and a daily file is said to be of no use here
NOT_STORED_NEEDS = ("Futures history that is not listed here is not stored, and Strata does not download futures: it needs the user's own file of "
                    "intraday bars (1 to 60 minutes), imported with the import form at the bottom of the Futures page. A file of daily bars can be "
                    "imported but studies and backtests cannot use it.")


def provider_note(rows: list[dict]) -> list[str]:
    """What the stored futures data is, in words, from the stored series themselves (provider, front-month span, trade dates)."""
    out = []
    cnbc = [r for r in rows if r.get("provider") == "cnbc" and r.get("kind") == "contract" and r.get("res") != "1d" and r.get("front_from")]
    if cnbc:
        ff = sorted({r["front_from"] for r in cnbc})
        last = max(r["last_trade_date"] for r in cnbc if r.get("last_trade_date"))
        n = sorted({r["front_trade_dates"] for r in cnbc if r.get("front_trade_dates") is not None})
        roots = sorted({r["root"] or r["series_id"][:-5] for r in cnbc})
        dates = f"{n[0]} to {n[-1]}" if len(n) > 1 else (str(n[0]) if n else "an unknown number of")
        out.append(f"Provider CNBC (chart data), a sample collected once on 2026-12-11; delay unknown. Intraday bars of {', '.join(roots)}: the front contract "
                   f"only, from {' / '.join(ff)} (when it became the front month) to {last}: {dates} trade dates. Strata does not fetch CNBC (its terms "
                   "forbid automated collection), so this history does not grow by itself.")
    out.append("Micro contracts (MNQ, MES, M2K) have no bars of their own here: they are priced from the minis' bars (NQ, ES, RTY), as `priced_from` says.")
    return out


WITHHELD_NEXT = ("This result is withheld: its two independent calculations did not agree, so it has no figures. Say so and why (`check`); "
                 "the values under `unconfirmed` are not an answer.")


def _fs(store):
    return P._fs(store)


def describe(store) -> dict:
    fs = _fs(store)
    rows = fs.series()
    inst = []
    for root, spec in sorted(specs.all_specs(fs.m).items()):
        if spec.asset_class != "future":
            continue
        mine = [s for s in rows if s["root"] == root]
        if not mine and not spec.mini:
            continue
        priced = spec.mini if not mine and spec.mini and any(s["root"] == spec.mini for s in rows) else None
        if not mine and not priced:
            continue
        inst.append({"root": root, "name": spec.name, "multiplier": spec.multiplier, "tick_size": spec.tick_size, "tick_value": spec.tick_value,
                     "commission_assumed_per_side": spec.commission_per_side, "priced_from": priced,
                     "series": [{k: s.get(k) for k in ("provider", "series_id", "kind", "res", "first_trade_date", "last_trade_date", "trade_dates", "front_from",
                                                       "front_trade_dates", "bars", "synthetic")} for s in mine]})
    spot = [{k: s[k] for k in ("provider", "series_id", "res", "first_trade_date", "last_trade_date", "trade_dates", "bars")} for s in rows if s["series_id"].endswith(".spot")]
    return {"instruments": inst, "spot": spot, "data": provider_note(rows) + [NOT_STORED_NEEDS, NO_ETF], "sessions": {k: v[4] for k, v in T.SESSION_DEFS.items()},
            "not_stored": "multi-year intraday futures history (only the sample above), micro contracts' own bars, tick data and order books",
            "how": 'Futures plans have "kind": "futures_study" or "futures_backtest"; read plan_guide topic "futures" first.'}


def series_lines(mine: list[dict]) -> list[str]:
    """One short line per stored intraday series (V13 integration: describe_data is read before most futures questions, so it is
    kept small), and one line for the daily series, which studies and backtests refuse."""
    out, daily = [], []
    for s in sorted(mine, key=lambda s: (s["res"] == "1d", s["series_id"], T.BAR_SIZES.get(s["res"], 0))):
        if s["res"] == "1d":
            daily.append(_daily_line(s))
            continue
        line = f"{s['provider']} {s['series_id']} {s['res']} ({s['kind']}): {s['first_trade_date']} to {s['last_trade_date']}, {s['trade_dates']} trade dates"
        if s.get("front_from"):
            line += f"; used from {s['front_from']}, when it became the front month: {s.get('front_trade_dates')} trade dates"
        out.append(line + (" [SYNTHETIC]" if s.get("synthetic") else ""))
    if daily:
        out.append("daily bars only (studies and backtests refuse daily bars): " + "; ".join(daily))
    return out


def _daily_line(s: dict) -> str:
    # V13 fix4 (users r1): the provider and the bar count, so that a user's imported daily file is told apart from the built-in
    # series of the same name (two "ES.c" with no provider could not be told apart)
    return (f"{s['provider']} {s['series_id']} {s['first_trade_date']} to {s['last_trade_date']}, {s.get('trade_dates')} dates"
            + (" (the user's own import)" if s["provider"] == "import" else ""))


def series_refusal(node, fs, want: T.Series | None = None) -> str | None:
    """Why a plan that names a provider or a series cannot be calculated on it, or None when it can. The chooser must never put
    another dataset in the place of the one asked for (V13 fix4, users r1: a study asked for the user's imported file quietly
    read the built-in CNBC contract); nothing is run on anything else."""
    want = want if want is not None else getattr(node, "series", None)
    if want is None or not (want.provider or want.id):
        return None
    root = node.symbol.upper()
    try:
        ch = fs.choose(node.symbol, want, node.bar_minutes, node.period)
    except LookupError as e:
        ch, why = None, str(e)
    if ch is not None and (not want.provider or ch.get("provider") == want.provider) and (not want.id or ch.get("id") == want.id):
        return None
    asked = " ".join(x for x in (want.provider and f"provider {want.provider!r}", want.id and f"series {want.id}") if x)
    spec_mini = getattr(specs.get(root, fs.m), "mini", None)
    held = [r for r in fs.series() if r.get("root") in (root, spec_mini) and (not want.provider or r["provider"] == want.provider)
            and (not want.id or r["series_id"] == want.id)]
    if not held:
        stored = f"Nothing of {root} is stored under {asked}."
    else:
        stored = f"Stored under {asked}: " + "; ".join(f"{r['series_id']} {r['res']} bars, {r['first_trade_date']} to {r['last_trade_date']}" for r in held) + "."
        if all(r["res"] == "1d" for r in held):
            stored += " These are daily bars, and futures studies and backtests read intraday bars (1 to 60 minutes), so they cannot be used."
        else:
            stored += f" None is stored at {node.bar_minutes}-minute bars or finer."
    return (f"The plan asks for {asked} of {root}, which cannot be used: {stored} Nothing was calculated, and no other dataset is used "
            "in its place. Tell the user what is stored and why it cannot be used; do not run the built-in sample instead unless they ask for it.")


def guide() -> str:
    from strata.futures.guide import GUIDE
    return GUIDE


def _error(kind: str, message: str, problems: list | None = None) -> dict:
    return {"error": {"kind": kind, "message": message, "problems": problems or [], "hint": "Nothing was run."}}


def _asked_series(plan) -> T.Series | None:
    """The series the plan as written asks for, before parse writes the chooser's pick into it."""
    p = plan.get("plan", plan) if isinstance(plan, dict) else None
    s = p.get("series") if isinstance(p, dict) else None
    if not isinstance(s, dict) or not (s.get("provider") or s.get("id")):
        return None
    return T.Series(id=s.get("id"), provider=s.get("provider"))


def describe_plan(node, store) -> dict:
    fs = _fs(store)
    spec = specs.get(node.symbol, fs.m)
    try:
        ch = fs.choose(node.symbol, node.series, node.bar_minutes, node.period)
    except LookupError:
        ch = {}
    info = P._info_of(fs, ch, node, spec) if ch else None
    # the trade dates the run will read, not the ones asked: the run's own reading names the same two
    first, last = (str(ch["dates"][0]), str(ch["dates"][-1])) if ch.get("dates") else (None, None)
    said = P.cautions(node, store)
    return {"kind": node.kind, "reading": R.sentence(node, info, spec, first, last, said), "parts": R.parts(node, info, spec, first, last),
            "assumptions": list(node.assumptions), "conventions": R.conventions(node, info, spec), "cautions": said,
            "series": {k: ch.get(k) for k in ("provider", "id", "res", "kind", "priced_from", "why", "contracts", "left_out")}}


def check_plan(plan, store) -> dict:
    try:
        node = P.parse(plan, store)
    except PlanError as e:
        return {"valid": False, "message": "The plan cannot be calculated as written.",
                "problems": [{"path": p.path or "(the plan)", "message": p.message} for p in e.problems], "hint": "Nothing was run."}
    refusal = series_refusal(node, _fs(store), _asked_series(plan))
    if refusal:
        return {"valid": False, "message": refusal, "problems": [{"path": "series", "message": refusal}], "hint": "Nothing was run."}
    out = {"valid": True, **describe_plan(node, store)}
    out["next"] = ("Compare `reading` with the request word for word. Then run it with "
                   + ("run_study." if node.kind == "futures_study" else "run_backtest."))
    return out


END_OF_DATA_NOTICE = ("The last trade was still open when the stored data ended and was closed at the last bar; this record, made by an "
                      "earlier version, names it closed at its planned time. It was closed by the end of the data, not by a rule of the plan; "
                      "the record and its figures are unchanged.")

LEFT_OUT_WORDS = {"no_bars": "no bars are stored for it", "window_missing": "a window has no bars on it", "window_incomplete": "a window is incomplete",
                  "window_between_bars": "a window begins or ends inside a stored bar",
                  "windows_overlap": "the condition's window and the window measured overlap, so the second does not come after the first",
                  "holiday": "it is a holiday or short session", "spans_roll": "it spans a contract roll", "not_enough_history": "there is not enough history before it",
                  "not_aligned": "the bars do not line up with the clock times asked", "no_bar": "there is no bar at the moment asked",
                  "market_closed": "the market is closed at the moment asked (17:00 to 18:00 New York time)",
                  "distance_unavailable": "the distance could not be worked out", "path_incomplete": "the stored bars stop before the end of the time measured",
                  "path_too_short": "the time measured ends before its first bar does",
                  "already_beyond_high": "the price was already beyond the high when the watch began", "already_beyond_low": "the price was already beyond the low when the watch began"}
# why an entry of a backtest was not made, one phrase each: "N entries were not made because ..."
SKIP_WORDS = {"no_bar": "no bar starts within five minutes of them", "market_closed": "the market is closed at that time (17:00 to 18:00 New York time)",
              "after_flat": "they come at or after the flat time", "incomplete_window": "the window has too few bars on those dates, or begins or ends inside one",
              "max_open_trades": "as many trades as the plan allows were open", "max_contracts": "the size is over the plan's limit of contracts",
              "max_trades_per_day": "the plan's number of trades a day was reached", "daily_loss_limit": "the daily loss limit was reached",
              "risk_too_small": "one contract risks more than the plan allows", "distance_unavailable": "the distance of a stop or target could not be worked out yet",
              "segment_end": "the contract's bars end there, at a roll", "end_of_data": "the stored bars end there"}


def cut_by_data_end(rec: dict) -> set:
    """Ids of the trades a stored backtest names flat_at / max_minutes that the end of the stored data closed (records made before
    engine rule 9). The record is never rewritten: views name them end_of_data and carry END_OF_DATA_NOTICE (round r1, w6)."""
    if rec.get("kind") != "backtest" or "cautions" in rec:  # a record that carries its cautions (V14) names every exit as it was
        return set()
    from strata.futures.web import _cut_by_data_end
    try:
        return _cut_by_data_end(rec.get("_trades") or [], rec.get("plan") or {})
    except (ValueError, TypeError, KeyError, AttributeError):  # a record whose times or plan cannot be read keeps its own names
        return set()


def _as_shown(t: dict, cut: set) -> dict:
    return {**t, "exit_reason_stored": t.get("exit_reason"), "exit_reason": "end_of_data"} if t.get("id") in cut else t


def empty_lead(rec: dict) -> str:
    """The answer of a run in which nothing qualified and every check passed (status "empty"): a confirmed "none", with the reason
    it found none in the lead. It was shown as withheld (users r1 #211, #212): "On 0 qualifying dates ... n/a"."""
    if rec.get("kind") == "backtest":
        ent = rec.get("entries") or {}
        sk = sorted(((k, int(v)) for k, v in (ent.get("skipped") or {}).items() if isinstance(v, (int, float)) and v) if isinstance(ent.get("skipped"), dict)
                    else (), key=lambda x: -x[1])
        why = "; ".join(f"{n} because {SKIP_WORDS.get(k, k.replace('_', ' '))}" for k, n in sk[:3])
        return "No trade was made" + (f": every entry was skipped ({why})." if why else ".")
    td = rec.get("trade_dates") or {}
    n = td.get("in_period") if isinstance(td, dict) else None
    lo = sorted(((k, int(v)) for k, v in (rec.get("left_out") or {}).items() if isinstance(v, (int, float)) and v), key=lambda x: -x[1])
    why = "; ".join(f"{v} because {LEFT_OUT_WORDS.get(k, k.replace('_', ' '))}" for k, v in lo[:3])
    head = f"No trade date qualified: of the {n} trade dates in the period, none could be used" if n else "No trade date qualified"
    return head + (f" ({why})." if why else ".") + " Nothing was measured, so there is no figure to report."


def brief(rec: dict) -> dict:
    keys = ("result_id", "kind", "asset_class", "status", "reading", "assumptions", "headline")
    out = {k: rec.get(k) for k in keys}
    if rec.get("kind") == "study" and rec.get("status") == "confirmed" and ((rec.get("plan") or {}).get("measure") or {}).get("type") == "level_break":
        from strata.futures.run import headline as _said
        out["headline"] = _said(rec)  # users r2 A14: side-days and continuation first, for records stored before (words only)
    from strata.futures.web import distance_dollars
    out["distance_dollars"] = [d["words"] for d in distance_dollars(rec.get("plan"))]  # users r2 B5
    from strata.plan.insight import no_result
    if no_result(rec):
        # a confirmed answer of "none", not a withheld result: lead with why nothing qualified (users r1 #211, #212)
        out["empty"] = True
        out["answer"] = empty_lead(rec)
    out["series"] = {k: (rec.get("series") or {}).get(k) for k in ("provider", "id", "res", "kind", "priced_from", "other", "front_from", "limitations")}
    out["period"] = rec.get("period")
    n = _trade_dates_of(rec)
    if n is not None and n < SHORT_SAMPLE_DATES:
        out["sample"] = (f"A short sample: {n} trade dates ({(rec.get('period') or {}).get('first')} to {(rec.get('period') or {}).get('last')}), one market period. "
                         "Report it as a short sample: it says what happened then, not what usually happens.")
    if rec.get("status") == "withheld":
        out["notes"] = [n for n in rec.get("notes") or [] if not any(c.isdigit() for c in n) or n.startswith("Data:")]
        out["check"] = {"agree": False, "method": (rec.get("check") or {}).get("method"), "differences_total": (rec.get("check") or {}).get("differences_total"),
                        "error": (rec.get("check") or {}).get("error")}
        out["unconfirmed"] = {"what_this_is": "values of a calculation that was not confirmed; not an answer", **(rec.get("unconfirmed") or {})}
        out["next"] = WITHHELD_NEXT
        return out
    out["figures"] = rec.get("figures")
    out["check"] = {"agree": (rec.get("check") or {}).get("agree"), "method": (rec.get("check") or {}).get("method")}
    if rec["kind"] == "study":
        for k in ("trade_dates", "left_out", "baseline", "intervals", "difference"):
            out[k] = rec.get(k)
        counts = _session_counts(rec)
        if counts:
            out["counts"] = counts
    else:
        for k in ("entries", "bounds", "ambiguous", "sizing"):
            out[k] = rec.get(k)
        out.update(_exits(rec))
        from strata.futures.run import account_state
        acct = account_state(rec)  # C-5 (users r2 A2): read from the record, as on its page; no stored figure changes
        if acct is not None:
            out["account"] = {k: acct[k] for k in ("start", "start_is_default", "start_words", "drawdown_percent", "drawdown_basis", "wiped_out",
                                                    "after_wiped_out", "later_trades", "later_net", "margin_note")}
            if acct["wiped_words"]:
                out["headline"] = f"{acct['wiped_words']} {out.get('headline') or ''}".strip()
    out["notes"] = rec.get("notes")
    if cut_by_data_end(rec):
        out["notes"] = [*(out["notes"] or []), END_OF_DATA_NOTICE]
    if out.get("account"):
        out["notes"] = [*(out["notes"] or []), f"Starting balance: {out['account']['start_words']}.", out["account"]["margin_note"]]
    out["next"] = ("Check `reading` against the request before answering. Report only figures that appear here, with the trade dates and the notes that limit it. "
                   + ("`get_rows` lists the rows behind it." if rec["kind"] == "study" else "`get_trades` lists the trades."))
    return out


EXIT_WORDS = {"stop": "the stop", "target": "a target", "trail": "the trailing stop", "break_even": "the stop moved to break-even",
              "max_minutes": "the time limit (max_minutes)", "flat_at": "the planned flat time", "session_end": "the end of the trade date's session",
              "roll": "the roll to the next contract", "end_of_data": "the end of the stored data (not a rule of the plan)",
              "data_end_early": "the last bar before the planned time, where that date's bars stop (an early close, or bars that are missing)",
              "daily_loss_limit": "the daily loss limit"}


def _exits(rec: dict) -> dict:
    """How the trades of a futures backtest were closed, counted from its trades, and the trades the end of the stored data closed,
    named one by one. An answer said every trade was closed at 09:30 New York time when the last one was cut off by the end of the
    data (users r1 #68): the brief carried that only as a note among a dozen. The engine names the reason; this only counts it."""
    cut_ids = cut_by_data_end(rec)
    tr = [_as_shown(t, cut_ids) for t in rec.get("_trades") or []]
    if not tr:
        return {}
    by: dict[str, int] = {}
    for t in tr:
        r = str(t.get("exit_reason") or "unknown")
        by[r] = by.get(r, 0) + 1
    out: dict = {"exits": {r: {"trades": n, "closed_by": EXIT_WORDS.get(r, r)} for r, n in sorted(by.items(), key=lambda x: -x[1])}}
    cut = [t for t in tr if t.get("exit_reason") == "end_of_data"]
    if cut:
        out["closed_by_end_of_data"] = {
            "trades": [{"id": t.get("id"), "trade_date": t.get("trade_date"), "entry_time": t.get("entry_time"), "exit_time": t.get("exit_time"),
                        "pnl": t.get("pnl")} for t in cut[:10]],
            "say": (f"{len(cut)} trade{'s were' if len(cut) != 1 else ' was'} still open at the last stored bar and closed there because the data ends, "
                    "not by the plan's exits: say so, and do not describe it as closed at the planned time.")}
    return out


def _session_counts(rec: dict) -> dict | None:
    """A sessions study's dates that closed higher, lower and unchanged, per window, counted from its rows (which both calculations
    agreed on row for row). Users asked "how many days" and got only `up_days_percent` (V13 fix4, users r1): the count is the same
    rule as that percentage (a change above zero), so the two always agree."""
    if (rec.get("plan") or {}).get("measure", {}).get("type") != "sessions" or rec.get("status") != "confirmed":
        return None
    out: dict = {}
    for r in rec.get("_rows") or []:
        if r.get("window") is None or not isinstance(r.get("change_points"), (int, float)):
            continue
        c = out.setdefault(r["window"], {"dates": 0, "closed_higher": 0, "closed_lower": 0, "unchanged": 0})
        c["dates"] += 1
        c["closed_higher" if r["change_points"] > 0 else "closed_lower" if r["change_points"] < 0 else "unchanged"] += 1
    return out or None


def _trade_dates_of(rec: dict):
    """The trade dates a result rests on: the study's count when it has one, else the dates of the period the bars covered."""
    td = rec.get("trade_dates")
    if isinstance(td, dict):
        td = td.get("used") if td.get("used") is not None else td.get("in_period")
    if isinstance(td, (int, float)) and not isinstance(td, bool):
        return int(td)
    s = rec.get("series") or {}
    return s.get("stored_trade_dates") if isinstance(s.get("stored_trade_dates"), int) else None


def _page(items: list, offset: int, limit: int) -> dict:
    offset, limit = max(0, int(offset or 0)), max(1, min(int(limit or 50), 500))
    return {"total": len(items), "offset": offset, "items": items[offset:offset + limit]}


LOCAL_CLOCKS = (("ny", ZoneInfo("America/New_York")), ("pacific", ZoneInfo("America/Los_Angeles")))


def _with_clocks(t: dict) -> dict:
    """A trade with its entry and exit as New York and Pacific clock times beside the UTC ones, as the result page shows them. The
    assistant converted times to Pacific by hand and had to say they were not Strata's figures (users r1 #70)."""
    out = {k: v for k, v in t.items() if k != "marks"}
    for side in ("entry", "exit"):
        try:
            d = datetime.fromisoformat(str(t.get(f"{side}_time")).replace("Z", "+00:00"))
        except ValueError:
            continue
        d = d if d.tzinfo else d.replace(tzinfo=timezone.utc)
        for name, zone in LOCAL_CLOCKS:
            out[f"{side}_{name}"] = d.astimezone(zone).strftime("%Y-%m-%d %H:%M")
    return out


def trades(rec: dict, which: str = "all", sort: str = "entry", offset: int = 0, limit: int = 50) -> dict:
    cut = cut_by_data_end(rec)
    tr = [_with_clocks(_as_shown(t, cut)) for t in rec.get("_trades") or []]
    if which == "winners":
        tr = [t for t in tr if t["pnl"] > 0]
    elif which == "losers":
        tr = [t for t in tr if t["pnl"] <= 0]
    elif which == "ambiguous":
        tr = [t for t in tr if t.get("ambiguous")]
    if sort in ("pnl", "-pnl"):
        tr.sort(key=lambda t: t["pnl"], reverse=sort == "-pnl")
    return {"result_id": rec.get("result_id"), **_page(tr, offset, limit)}


def trade(rec: dict, n: int) -> dict:
    cut = cut_by_data_end(rec)
    for t in rec.get("_trades") or []:
        if t["id"] == n:
            t = _as_shown(t, cut)
            return {"result_id": rec.get("result_id"), "trade": {**t, **_with_clocks(t)},
                    **({"notice": END_OF_DATA_NOTICE} if t.get("exit_reason_stored") else {})}
    return _error("not_found", f"trade {n} is not in result {rec.get('result_id')}")


def _came_out(kind: str, r: dict) -> str | None:
    """How one row of a study came out, as `which` names it; None in a study that only measures."""
    if kind == "time_to_move":
        return "reached" if r["reached"] else "not_reached"
    if kind == "session_conditional":
        return "qualified" if r["qualifies"] else "not_qualified"
    return r["first"] or "neither" if kind == "opening_range" else r["outcome"] or "not_broken" if kind == "level_break" else r.get("outcome")


CAME_OUT = {"first_passage": ("target", "stop", "both_in_one_bar", "neither"), "time_to_move": ("reached", "not_reached"), "session_conditional": ("qualified", "not_qualified"),
            "level_break": ("continuation", "reversal", "neither", "both_in_one_bar", "undecided_in_break_bar", "not_broken"), "opening_range": ("high", "low", "same_bar", "neither")}
ROW_GROUP = {"first_passage": "side", "level_break": "side", "sessions": "window", "time_to_move": "move", "excursion": "entry_clock", "time_profile": "start_window_zone"}  # `group`
ROW_VALUE = {"sessions": "range_points", "opening_range": "range_points", "session_conditional": "then_change_points", "excursion": "up_points", "time_profile": "abs_change",
             "relationship": "first_change"}  # what `sort` goes by when no other value is named; the others by `minutes`, how long it took


def rows(rec: dict, which: str | None = None, group: str | None = None, sort: str | None = None, by: str | None = None) -> dict:
    """The rows behind a futures study: {"items", and "sorted_by" when they are sorted by a value}, or the error that says what can be asked for.
    `which`: how a row came out; `group`: its window, side, move or time (either takes the words of both, since a reader does not know which is
    which); `by`: the value `sort` goes by."""
    rs, kind = list(rec.get("_rows") or []), ((rec.get("plan") or {}).get("measure") or {}).get("type")
    word = lambda v: f"{v:g}" if isinstance(v, float) else str(v)  # noqa: E731
    of = [{_came_out(kind, r), word(r[ROW_GROUP[kind]]) if kind in ROW_GROUP else None} for r in rs]
    known = ["all", *CAME_OUT.get(kind, ()), *dict.fromkeys(word(r[ROW_GROUP[kind]]) for r in rs if kind in ROW_GROUP)]
    values = [k for k in dict.fromkeys(k for r in rs for k in r) if any(isinstance(r.get(k), (int, float)) and not isinstance(r[k], bool) for r in rs)]
    asked = {"which": (which, known), "group": (group, known), "sort": (sort, ["date", "date_desc", "value", "value_desc"]), "by": (by, values)}
    for name, (v, allowed) in asked.items():
        said = str(v or "").strip().lower()
        if said and said not in allowed and rs:
            return _error("invalid_arguments", f"`{name}` must be one of: {', '.join(allowed)}; {v!r} was given.")
        asked[name] = said
    keep = {asked["which"], asked["group"]} - {"", "all"}
    rs = [r for r, words in zip(rs, of) if keep <= words]
    if asked["sort"] in ("value", "value_desc"):
        k, turn = asked["by"] or ROW_VALUE.get(kind, "minutes"), -1 if asked["sort"] == "value_desc" else 1
        rs = sorted((r for r in rs if r.get(k) is not None), key=lambda r: turn * r[k]) + [r for r in rs if r.get(k) is None]
        return {"items": rs, "sorted_by": k}
    return {"items": rs[::-1] if asked["sort"] == "date_desc" else rs}


def chart(rec: dict) -> dict:
    if rec.get("kind") == "backtest":
        eq, run = [], 0.0
        for t in sorted(rec.get("_trades") or [], key=lambda t: t["exit_time"]):
            run += t["pnl"]
            eq.append({"x": t["exit_time"], "y": round(run, 2)})
        return {"result_id": rec.get("result_id"), "type": "line", "x": "exit time (UTC)", "y": "cumulative net dollars", "points": eq}
    return {"result_id": rec.get("result_id"), "type": "table", "rows": rec.get("_rows") or []}


def bars(store, symbol: str, date: str, start=None, end=None, step_minutes: int = 5, series: T.Series | None = None) -> dict:
    from datetime import date as _d
    fs = _fs(store)
    d = _d.fromisoformat(date)
    root = specs.parse_series(symbol)["root"] if "." in symbol or any(c.isdigit() for c in symbol) else symbol.upper()
    s = series or (T.Series(id=symbol) if root != symbol.upper() else T.Series())
    try:
        frame, info, _ = fs.load_plan(root, s, step_minutes, T.Period(start=d, end=d))
    except LookupError as e:
        return _error("not_stored", str(e))
    out = [{"ts": r["ts"].strftime(T.ISO_FORMAT), "open": r["open"], "high": r["high"], "low": r["low"], "close": r["close"], "volume": r["volume"]}
           for r in frame.iter_rows(named=True)]
    return {"symbol": root, "series": info.series_id, "provider": info.provider, "trade_date": date, "bar_minutes": step_minutes, "bars": out[:1500]}


def compare(recs: list[dict]) -> dict:
    """Futures backtests side by side, each one's result over the trade dates on which all of them entered a trade, and how far two of them are apart."""
    from strata.plan import compare as CP
    from strata.plan.insight import confirmed
    entered = [[(t.get("entry_trade_date") or t["trade_date"], t["pnl"]) for t in r.get("_trades") or []] for r in recs]
    common = set.intersection(*({d for d, _ in x} for x in entered)) if entered else set()
    items = []
    for r, x in zip(recs, entered):
        f, plan = r.get("figures") or {}, r.get("plan") or {}
        both = [p for d, p in x if d in common]
        items.append({"result_id": r.get("result_id"), "symbol": r.get("symbol"), "status": r.get("status"), "reading": r.get("reading"), "direction": plan.get("direction"),
                      **({"seed": plan.get("seed", 0)} if plan.get("direction") == "random" else {}),
                      "trades": f.get("trades"), "net_pnl": f.get("net_pnl"), "total_costs": f.get("total_costs"), "win_rate_percent": f.get("win_rate_percent"),
                      "average_trade": f.get("average_trade"), "max_drawdown_dollars": f.get("max_drawdown_dollars"), "sizing": r.get("sizing"),
                      "on_common_dates": {"trades": len(both), "net_pnl": round(sum(both), 2)}})
    pairs = [{k: p[k] for k in ("a", "b", "n", "mean_difference", "interval_95", "p_value", "verdict")} for p in CP.view(recs)["pairs"]] if all(confirmed(r) for r in recs) else []
    return {"items": items, "common_trade_dates": len(common), "pairs": pairs,
            "note": "No cost grid for futures; each result's own costs are inside its figures. Two runs of one rule, one long and one short, need not trade at the same moments, "
                    "so the gap between them is not the side alone."}


def identity(rec: dict, store) -> str:
    """What a futures result is a calculation of, besides its plan: every stored dataset it read with the version it read (its own bars, the finer
    ones inside them, the other instrument's), how those series were chosen and joined, and what is set for its contract. Part of its id: before
    V14 only its own series was, so a plan asked again on finer bars, or beside other prices, was answered with the result of the old ones."""
    read = sorted([x["for"], x["dataset"], x["version"]] for x in rec["bars_read"])
    said = {k: v for k, v in rec["series"].items() if k not in ("left_out", "stored_trade_dates")}  # the other instrument's series is in it too
    return hashlib.sha256(json.dumps([read, said, asdict(specs.get(rec["symbol"], _fs(store).m))], sort_keys=True, default=str).encode()).hexdigest()[:16]


def terms(symbol: str, store) -> dict:
    """What is set for a contract that its results are worked out with. Kept with each result (V14), so that its page can say when it is set otherwise."""
    spec = asdict(specs.get(symbol, _fs(store).m))
    return {k: spec[k] for k in ("root", "multiplier", "tick_size", "commission_per_side", "calendar", "months", "expiration", "last_trade_ny")}


def still_stored(rec: dict, store) -> bool:
    """Is every dataset a futures result read stored in the version it read? Not when one was written to while it was calculated."""
    fs = _fs(store)
    return all(x["days"] is not None and fs.m.head(DatasetKey.parse(x["dataset"])).get("version", "") == x["version"] for x in rec["bars_read"])


def mark(store) -> str:
    fs = _fs(store)
    h = hashlib.sha256()
    for k in sorted(fs.keys(), key=lambda k: k.id):
        h.update(f"{k.id}:{fs.m.head(k).get('version', '')};".encode())
    return h.hexdigest()[:16]


def library_view(rec: dict) -> dict:
    from strata.plan.insight import no_result
    notes = rec.get("notes")
    if cut_by_data_end(rec):
        notes = [*(notes if isinstance(notes, list) else [notes] if notes else []), END_OF_DATA_NOTICE]
    out = {"asset_class": "future", "kind": rec.get("kind"), "status": rec.get("status"), "headline": rec.get("headline"), "reading": rec.get("reading"),
           "series": rec.get("series"), "period": rec.get("period"), "figures": rec.get("figures") if rec.get("status") != "withheld" else None,
           "check": rec.get("check"), "notes": notes, "intervals": rec.get("intervals"), "entries": rec.get("entries")}
    if no_result(rec):  # a confirmed "none" (users r1 #211, #212): its lead says why nothing qualified
        out.update({"empty": True, "empty_lead": empty_lead(rec)})
    from strata.futures.run import random_prefix  # an older random-direction record gets the baseline words, as on its page (A13)
    pre = random_prefix(rec.get("plan"))
    h = out.get("headline")
    if pre and rec.get("status") != "withheld" and isinstance(h, str) and h and not h.startswith("Random direction"):
        out["headline"] = pre + h[0].lower() + h[1:]
    return out


def account_path(rec: dict, convention: str = "conservative") -> list[dict]:
    # entry_trade_date: the engine's own trade date of the entry (after the 18:00 New York roll), so the account simulator knows
    # which trades span trade dates (review lab-account M4)
    keys = ("entry_time", "exit_time", "trade_date", "entry_trade_date", "pnl", "costs", "contracts", "mfe", "mae", "marks")
    tr = rec.get("_trades") or []
    if convention == "optimistic":
        alt = {t["id"]: t for t in rec.get("_trades_optimistic") or []}
        if rec.get("_optimistic_ids") is not None:  # the optimistic run's own list of trades (F12): it can differ from the conservative one
            cons = {t["id"]: t for t in tr}
            tr = [alt.get(i) or cons[i] for i in rec["_optimistic_ids"]]
        else:  # records stored before the list was kept
            tr = [alt.get(t["id"], t) for t in tr]
    from strata.futures.engine import _AT_CLOSE
    # a stop or a target ends a trade inside its last bar: what that bar did besides may have come after the trade was closed (V14: an intraday trailing
    # threshold was raised by a high of the stop's own minute as if it were certain, and accounts whose end nobody can tell were counted as failed)
    return [{**{k: t.get(k) for k in keys}, "exit_inside": t.get("exit_reason") not in _AT_CLOSE} for t in tr]


# ------------------------------------------------------------------ what the toolkit's run tools do, until hooks P2-P6 are applied
def run(plan, store, results: Path | None = None, question: str | None = None, want: str | None = None) -> dict:
    """Check, run inline, store in the plan result store (so the library lists it), and return the brief. {"error": ...} on a refusal."""
    from strata.futures import run as RUN
    try:
        node = P.parse(plan, store)
    except PlanError as e:
        return _error("invalid_plan", "The plan cannot be calculated as written.", [{"path": p.path or "(the plan)", "message": p.message} for p in e.problems])
    if want and node.kind != want:
        tool = "run_study" if node.kind == "futures_study" else "run_backtest"
        return _error("invalid_arguments", f"This is a {node.kind} plan: run it with {tool}.")
    refusal = series_refusal(node, _fs(store), _asked_series(plan))
    if refusal:
        return _error("not_stored", refusal)
    try:
        raw = RUN.job(P.job_payload(node), store)
    except LookupError as e:
        return _error("not_stored", f"{e}. Nothing was calculated.")
    from strata.config import ENGINE_VERSION
    from strata.plan import result as RS
    from strata.plan.toolkit import code_fingerprint
    # V13 (saved-results, w2-RS F1): the id carries the engine and the code fingerprint like every other result, so a plan run by
    # other code is stored beside the old record instead of being taken for it
    code = code_fingerprint()
    read = identity(raw, store)
    key = read + "|engine " + ENGINE_VERSION + (f"|code {code}" if code else "")
    rec = {"result_id": RS.plan_id(node, key), "created": datetime.now(timezone.utc).strftime(T.ISO_FORMAT),
           "question": (question or "")[:2000], **raw, "contract_set": terms(node.symbol, store), "data_fingerprint": read, "code_fingerprint": code}
    if results is not None:
        rec = store_record(rec, results, node=node, key=key, store=store)
    return {"brief": brief(rec), "record": rec}


def store_record(rec: dict, results: Path, node=None, key: str = "", store=None) -> dict:
    """Store a new futures result and return the stored record, by the toolkit's own rule (`Toolkit._store`, the path
    `Toolkit._run_futures` takes in production): a stored record is never written over; one already stored under this id is
    returned only when it may be reused (confirmed or empty, this engine, this code); otherwise (withheld, another engine or code)
    this one is stored beside it under the next id given for the plan (`node`, `key`). V13 fix7, review2 R2-9: this function
    returned the stored record of any status, a withheld one included, without the engine and code checks, so its tests pinned a
    rule production does not follow."""
    from strata.plan.toolkit import Toolkit
    kit = Toolkit(store=store, results=Path(results), runner=object())  # the runner is never used: nothing is calculated here
    return kit._store(rec, [], node=node, key=key, question=rec.get("question"))


def window_words(w: T.Window) -> str:
    return sessions.window_text(w)
