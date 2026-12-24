"""Is a stored result still what the current engine would calculate on the data as it is now? (V13, the staleness contract)

Every library entry, result view and the assistant's get_result / list_research answers carry `stale`:
  - None when the stored record was calculated by the current engine (ENGINE_VERSION) and no session was stored after the
    last one of an open-ended period;
  - otherwise {"engine": <version that calculated it, or None when none was recorded>, "current": ENGINE_VERSION,
    "reasons": [one plain sentence each], "can_rerun": bool}.
It is worked out when a record is read. A stored record is never rewritten to carry it; running again stores a NEW record.

FIXES is the table of the corrections that can change a stored figure, built from the "effect on stored results" parts of the
V13 fix reports (and the ENGINE_VERSION history in config.py). Each entry names the version it was made in, a test of the stored
record (True: this record is affected; False: it is not; None: it cannot be decided from the record, so it "may be affected"),
and the sentence said. An entry is applied only to a record whose engine is older than the entry's version (or unrecorded), and
only once the current engine has reached that version.

`notices` does the same for the older runs (results/<run id>/result.json): the V13 audit found that the engine's maximum
drawdown left out the fall from the starting capital (statistics-1); that is decided from the run's stored equity curve.
"""
from __future__ import annotations

import statistics
import threading
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

NOT_RECORDED = ("No engine version was recorded with this result: it was calculated before the engine stamped its version on "
                "results (engine 7.0.3 or earlier).")


def _v(s: Any) -> tuple:
    """'7.2.0' -> (7, 2, 0); anything unreadable sorts first (an unknown version is treated as the oldest)."""
    try:
        return tuple(int(x) for x in str(s).split("-")[0].split("."))
    except (TypeError, ValueError):
        return ()


def current() -> str:
    from strata.config import ENGINE_VERSION
    return ENGINE_VERSION


# ----------------------------------------------------------------------------- tests of a stored record
def _plan(rec: dict) -> dict:
    return rec.get("plan") if isinstance(rec.get("plan"), dict) else {}


def _trades(rec: dict) -> list[dict]:
    return [t for t in rec.get("_trades") or [] if isinstance(t, dict)]


def _legs(rec: dict) -> list[dict]:
    p = _plan(rec)
    legs = [l for l in p.get("legs") or [] if isinstance(l, dict)]
    for pos in p.get("positions") or []:
        if isinstance(pos, dict):
            legs += [l for l in pos.get("legs") or [] if isinstance(l, dict)]
    return legs


def _several_positions(rec: dict) -> bool | None:
    """Only a moment skipped because a position was already open can change: none skipped, not affected."""
    if len([x for x in _plan(rec).get("positions") or [] if x]) < 2:
        return False
    import json
    skipped = (rec.get("entries") or {}).get("skipped") if isinstance(rec.get("entries"), dict) else None
    return None if "already open" in json.dumps(skipped or []) else False


def _withheld_end_of_day(rec: dict) -> bool | None:
    prices = str((_plan(rec).get("prices") or {}).get("type") if isinstance(_plan(rec).get("prices"), dict) else _plan(rec).get("prices") or "")
    if rec.get("status") != "withheld":
        return False
    return True if prices in ("end_of_day", "modeled", "quotes", "eod") else False


def _strike_types(rec: dict) -> set[str]:
    return {str((l.get("strike") or {}).get("type") or "") for l in _legs(rec) if isinstance(l.get("strike"), dict)}


def _percent_or_fixed(rec: dict) -> bool | None:
    return None if _strike_types(rec) & {"percent_otm", "percent", "fixed", "price"} else False


def _atm(rec: dict) -> bool | None:
    return None if "atm" in _strike_types(rec) else False


def _dependent_trades(rec: dict) -> bool | None:
    """Trades that share a session, or one entered before the one before it was closed."""
    ts = sorted(_trades(rec), key=lambda t: str(t.get("entry_time") or ""))
    if not ts:
        return False
    days = [str(t.get("entry_date") or t.get("entry_time") or "")[:10] for t in ts]
    if len(set(days)) < len(days):
        return True
    for a, b in zip(ts, ts[1:]):
        if a.get("exit_time") and b.get("entry_time") and str(b["entry_time"]) < str(a["exit_time"]):
            return True
    return False


def _no_exit_kinds(rec: dict) -> bool | None:
    ts = _trades(rec)
    return any("exit_kind" not in t for t in ts) if ts else False


def _end_of_data(rec: dict) -> bool | None:
    return any("end_of_data" in str(t.get("exit_reason") or "") for t in _trades(rec)) or bool(rec.get("_unresolved"))


def _no_option_data_skips(rec: dict) -> bool | None:
    text = str((rec.get("entries") or {}).get("skipped") or rec.get("entries") or "")
    return None if "no option data" in text else False


def _skips_without_recent_price(rec: dict) -> bool:
    """Its skipped entries include some for no recorded price within five minutes (strata.plan.backtest.plain_reason's words)."""
    e = rec.get("entries")
    return "no recorded price within five minutes" in str((e.get("skipped") if isinstance(e, dict) else None) or "")


def _not_evaluable(rec: dict) -> bool | None:
    ne = rec.get("not_evaluable")
    n = len(ne) if isinstance(ne, (list, dict)) else ne if isinstance(ne, int) else 0
    return None if n else False


def _spans_sessions(rec: dict) -> bool | None:
    try:
        from strata.plan import stats as ST
        m = _plan(rec).get("measure")
        return ST.horizon(m.get("outcome") if isinstance(m, dict) and m.get("outcome") is not None else m) >= 2 if m else False
    except Exception:  # noqa: BLE001  (a plan this code cannot read: undecided)
        return None


def _small_counts(rec: dict) -> bool | None:
    m = (rec.get("figures") or {}).get("measure") if isinstance(rec.get("figures"), dict) else None
    if not isinstance(m, dict) or m.get("type") != "frequency":
        return False
    k, n = m.get("k"), m.get("n")
    if not isinstance(k, int) or not isinstance(n, int):
        return None
    e = _min_expected(rec)  # the rule of 7.2.0 was a smallest expected count under 5 (of the test against the other sessions)
    return True if min(k, n - k) < 5 or (e is not None and e < 5) else False


def _settled(rec: dict) -> bool | None:
    return any(str(t.get("exit_kind") or "") == "settlement" or "expir" in str(t.get("exit_reason") or "") for t in _trades(rec))


def _vix(rec: dict) -> bool | None:
    import json
    return None if "vix" in json.dumps(_plan(rec)).lower() else False


def _any_or_not(rec: dict) -> bool | None:
    """A selection through `any` / `not` (in the shared where or a group's): only those can change under statistics-review S4."""
    import json
    p = _plan(rec)
    text = json.dumps([p.get("where") or [], [g.get("where") for g in p.get("groups") or [] if isinstance(g, dict)]])
    return None if ('"type": "any"' in text or '"type": "not"' in text) else False


def _min_expected(rec: dict) -> float | None:
    """The smallest expected count of the 2x2 table of the test against the other sessions (this result's sessions and the
    baseline's others, at the pooled share); None when the record made no such test or cannot be read."""
    m = (rec.get("figures") or {}).get("measure") if isinstance(rec.get("figures"), dict) else None
    if not isinstance(m, dict) or m.get("type") != "frequency":
        return None
    k, n, b = m.get("k"), m.get("n"), m.get("baseline") if isinstance(m.get("baseline"), dict) else {}
    bk, bn = b.get("k"), b.get("n")
    if not all(isinstance(x, int) for x in (k, n, bk, bn)) or bn <= n or n <= 0:
        return None
    ok, on = bk - k, bn - n
    pool = (k + ok) / (n + on)
    return min(x * q for x in (n, on) for q in (pool, 1 - pool))


def _small_counts_10(rec: dict) -> bool | None:
    """The z-test against the other sessions had a smallest expected count under 10 (stats.EXACT_BELOW since 7.2.1): that test is
    now Fisher's exact test."""
    m = (rec.get("figures") or {}).get("measure") if isinstance(rec.get("figures"), dict) else None
    if not isinstance(m, dict) or m.get("type") != "frequency":
        return False
    if not isinstance(m.get("k"), int) or not isinstance(m.get("n"), int):
        return None
    e = _min_expected(rec)
    return False if e is None else e < 10  # None: no comparison with the other sessions was made, so there was no test to change


def _futures_loss_limit_overnight(rec: dict) -> bool | None:
    p = _plan(rec)
    acct, ex = p.get("account") if isinstance(p.get("account"), dict) else {}, p.get("exits") if isinstance(p.get("exits"), dict) else {}
    return True if acct.get("daily_loss_limit") and ex.get("overnight") else False


def _futures_race(rec: dict) -> bool | None:
    import json
    text = json.dumps(_plan(rec))
    return None if ('"level_break"' in text or '"first_passage"' in text) else False


# ----------------------------------------------------------------------------- review E1: a trade taken inside a hole of the ladder
_ladders_lock = threading.Lock()
_ladders: dict = {}  # (store root, symbol) -> (time read, {(session, expiration, right): sorted listed strikes})


def _listed_ladders(store, symbol: str) -> dict:
    """The strikes LISTED in the store's option-bar index per (session iso, expiration iso, "C"/"P"), whatever their status: the
    ladder the engine counts over since 7.1.0 (selection._listed_choice). {} when the store has no index that names its contracts."""
    key = (str(getattr(store, "root", "")), symbol)
    with _ladders_lock:
        hit = _ladders.get(key)
        if hit is not None and time.monotonic() - hit[0] < SESSIONS_KEPT_SECONDS:
            return hit[1]
    out: dict = {}
    try:
        ix = store.option_bar_index(symbol)
        if ix is not None and not ix.is_empty() and all(c in ix.columns for c in ("date", "expiration", "strike", "right")):
            for d, e, k, r in zip(ix["date"].to_list(), ix["expiration"].to_list(), ix["strike"].to_list(), ix["right"].to_list()):
                out.setdefault((str(d)[:10], str(e)[:10], str(r)[:1].upper()), set()).add(round(float(k), 3))
            out = {k: sorted(v) for k, v in out.items()}
    except Exception:  # noqa: BLE001  (no index: nothing can be decided from it)
        out = {}
    with _ladders_lock:
        _ladders[key] = (time.monotonic(), out)
    return out


def _leg_rules(rec: dict) -> tuple[dict, dict]:
    """The plan's strike rule of each leg id: (by position label -> {leg id: rule}, {leg id: rule} over every position)."""
    p, by_label, flat = _plan(rec), {}, {}
    groups = [(p.get("label"), p.get("legs") or [])] + [(x.get("label"), x.get("legs") or []) for x in p.get("positions") or [] if isinstance(x, dict)]
    for label, legs in groups:
        for l in legs:
            if isinstance(l, dict) and isinstance(l.get("strike"), dict) and l.get("id") is not None:
                by_label.setdefault(label, {})[str(l["id"])] = l["strike"]
                flat.setdefault(str(l["id"]), l["strike"])
    return by_label, flat


def _hole_target(rule: dict, spot: float | None, right: str) -> tuple[float, str] | None:
    """The price the rule needs a listed strike near (the money, a percent target, a fixed strike) and its words; None otherwise."""
    kind = str(rule.get("type") or "")
    if kind == "atm" and spot is not None:
        return float(spot), f"the money ({float(spot):.2f})"
    if kind == "fixed" and isinstance(rule.get("strike"), (int, float)):
        return float(rule["strike"]), f"the fixed strike {float(rule['strike']):g}"
    if kind == "percent_otm" and spot is not None and isinstance(rule.get("percent"), (int, float)):
        pct = float(rule["percent"])
        want = float(spot) * (1 + pct / 100) if right == "C" else float(spot) * (1 - pct / 100)
        return want, f"{pct:g}% out of the money ({want:.2f})"
    return None


def _ladder_holes(rec: dict, store=None) -> bool | None | str:
    """Review E1 (engine 7.2.2), decided from the record's own trades (their session, expiration, right, traded strike, and the
    underlying at the entry) against the ladder listed in the store's index: a trade whose rule needed a listed strike within half
    the ladder's usual (median) spacing of the money, a percent target or a fixed strike, and none was, would not be taken now.
    A sentence naming the trades, False when there is none, None when it cannot be decided (no store, no index for a session).
    A count of strikes across a gap (strikes / from_leg) is not judged here: such a record is only "may be affected"."""
    kinds = _strike_types(rec)
    if not kinds & {"atm", "percent_otm", "fixed", "from_leg"}:
        return False
    if store is None or not rec.get("symbol"):
        return None
    ladders = _listed_ladders(store, str(rec["symbol"]))
    if not ladders:
        return None
    by_label, flat = _leg_rules(rec)
    found, unsure = [], bool(kinds & {"from_leg"}) or any(isinstance(r, dict) and r.get("type") == "atm" and r.get("strikes")
                                                           for m in by_label.values() for r in m.values())
    for t in _trades(rec):
        rules = by_label.get(t.get("strategy")) or flat
        spot = t.get("entry_spot") if isinstance(t.get("entry_spot"), (int, float)) else None
        for l in t.get("legs") or []:
            if not isinstance(l, dict) or l.get("kind", "option") != "option" or not isinstance(l.get("strike"), (int, float)):
                continue
            rule, right = rules.get(str(l.get("id"))), str(l.get("right") or "")[:1].upper()
            tg = _hole_target(rule, spot, right) if isinstance(rule, dict) else None
            if tg is None:
                continue
            day = str(t.get("entry_date") or t.get("entry_time") or "")[:10]
            ks = ladders.get((day, str(l.get("expiration") or "")[:10], right))
            if not ks:
                unsure = True  # this session's ladder is not in the index: nothing can be said about it
                continue
            step = statistics.median(b - a for a, b in zip(ks, ks[1:])) if len(ks) > 1 else 1.0  # the engine's _ladder_step
            want, words = tg
            if not ks[0] - step / 2 - 1e-9 <= want <= ks[-1] + step / 2 + 1e-9:
                continue  # beyond the stored range: a different rule (the band), not a hole
            if min(abs(k - want) for k in ks) <= step / 2 + 1e-9:
                continue
            below, above = max((k for k in ks if k < want), default=None), min((k for k in ks if k > want), default=None)
            found.append(f"trade {t.get('id')} ({rec['symbol']} {day} {str(t.get('entry_time') or '')[11:16]}, leg {l.get('id')}: {words} lies "
                         f"between the stored strikes {below:g} and {above:g}, each more than half their usual spacing ({step:g}) away; it "
                         f"traded {float(l['strike']):g})")
    if found:
        more = f", and {len(found) - 3:,} more" if len(found) > 3 else ""
        return (f"It holds {len(found):,} trade{'s' if len(found) != 1 else ''} taken inside a gap of the stored strikes, where the current engine "
                f"takes no trade (a nearer strike may exist that is not stored, so it does not trade a different one): "
                + "; ".join(found[:3]) + more + ". Its trades and every figure would change.")
    return None if unsure else False


# ----------------------------------------------------------------------------- 7.3.0, options backtests (V14; tests/test_v14_options.py)
def _options(t: dict) -> list[dict]:
    return [l for l in t.get("legs") or [] if isinstance(l, dict) and l.get("kind", "option") == "option" and isinstance(l.get("strike"), (int, float))]


def _opened(rec: dict) -> list[dict]:
    """The positions a backtest opened at recorded option trades: its trades, and those that have no exit price."""
    return [t for t in [*_trades(rec), *(rec.get("_unresolved") or [])] if isinstance(t, dict) and _options(t)] if _source(rec) == "options" else []


def _who(found: list, of: list) -> str:
    return "Its only entry was" if len(of) == 1 else f"{len(found):,} of its {len(of):,} entries {'was' if len(found) == 1 else 'were'}"


def _first(found: list[dict]) -> str:
    return f"({'the first ' if len(found) > 1 else ''}on {str(found[0].get('entry_time') or found[0].get('entry_date'))[:16].replace('T', ' at ')})"


def _skipped(rec: dict) -> dict[str, int]:
    """{reason: how many entries were skipped for it}."""
    e = rec.get("entries") if isinstance(rec.get("entries"), dict) else {}
    return {str(s.get("reason")): int(s.get("count") or 0) for s in e.get("skipped") or [] if isinstance(s, dict)}


def _asked_later(rec: dict, store=None) -> bool | None | str:
    """A1: an entry on an option of which the store says that it was first asked for later in that session."""
    of = _opened(rec)
    if not of or store is None:
        return None if of else False
    ix = store.option_bar_index(str(rec.get("symbol")))
    rows = ix.filter(ix["asked_ts"] > 0).select("date", "expiration", "right", "strike", "asked_ts").iter_rows() if "asked_ts" in ix.columns else ()
    asked = {(str(d), str(e), r, round(k, 3)): t for d, e, r, k, t in rows}
    found = [t for t in of if any(asked.get((str(t.get("entry_date"))[:10], str(l.get("expiration"))[:10], str(l.get("right"))[:1], round(float(l["strike"]), 3)), 0)
                                  > (t.get("entry_ts") or float("inf")) for l in _options(t))]
    return (f"{_who(found, of)} on an option that was first downloaded for a later moment of the same day {_first(found)}: the price went there after the entry, and nobody "
            "could have known it then. An entry is now offered only what had been asked for by its own minute, so its trades and every figure can change.") if found else False


def _not_dated(rec: dict, store=None) -> bool | None | str:
    """A1, where the store does not say when an option was asked for: the entries on one that a usual download would not have asked for."""
    of = _opened(rec)
    if not of or store is None or (rec.get("coverage") or {}).get("entries_moment_not_recorded"):
        return None if of and store is None else False
    from strata.plan.backtest import entries_not_recorded
    n = entries_not_recorded(SimpleNamespace(symbol=str(rec.get("symbol"))), of, store)
    return (f"{_who(of[:n], of)} on an option outside what is usually downloaded for a session, and the store does not say when it was asked for. It may be stored "
            "only because the price went there later in the day. A result made now says so; no figure changes.") if n else False


def _no_such_entry(rec: dict) -> bool | str:
    """A3: entries at prices that cannot have existed together, and sizes worked out from less than a cent a share at risk (or paid)."""
    from strata.plan.audit import _priced_impossibly
    of, kind = _opened(rec), str((_plan(rec).get("size") or {}).get("type"))

    def thin(t: dict) -> bool:
        one = (t.get("max_risk") if kind.startswith("risk") else -(t.get("entry_cash") or 0) if kind.startswith("premium") else None)
        return one is not None and one / (t.get("units") or 1) < 0.01 * sum(abs(l.get("ratio") or 0) * (l.get("multiplier") or 100) for l in _options(t)) - 1e-6
    never = [t for t in of if _priced_impossibly(t)]
    sized = [t for t in of if t not in never and thin(t)]
    said = ([f"{_who(never, of)} made at prices no order could have had {_first(never)}: each option at its own last trade, and together the position could not lose, "
             "or could not earn back what it cost."] if never else []) + (
            [f"{_who(sized, of)} sized from almost nothing at risk {_first(sized)}, so that the budget bought any number of units."] if sized else [])
    return " ".join([*said, "Such an entry is now skipped: its trades and every figure can change."]) if said else False


def _nearer_listed(rec: dict, store=None) -> bool | None | str:
    """A4: the trades whose strike lies more than half a dollar from the price their rule names (N strikes away: more than N dollars, and the
    half), where the exchange is known to list every whole dollar: a nearer strike was listed. None where half dollars are stored as well (an
    entry skipped for a gap may be taken there now): the stored strikes themselves now say whether a whole dollar is the nearest one."""
    from strata.data.providers.sources import STRIKE_STEP
    from strata.engine.selection import NEAR_PCT, SHORT_DAYS
    sym, of, (by_label, flat) = str(rec.get("symbol")), _opened(rec), _leg_rules(rec)
    step = STRIKE_STEP.get(sym) if _source(rec) == "options" else None
    if step is None:
        return False
    ladders, found, named = _listed_ladders(store, sym) if store is not None else {}, [], []
    halves = lambda ks: any(abs(k / step - round(k / step)) > 1e-9 for k in ks)  # noqa: E731
    unsure = any("falls in a gap" in why for why in _skipped(rec)) and (not ladders or any(map(halves, ladders.values())))
    for t in of:
        rules, spot, day = by_label.get(t.get("strategy")) or flat, t.get("entry_spot"), str(t.get("entry_date"))[:10]
        at = {str(l.get("id")): float(l["strike"]) for l in _options(t)}
        for l in _options(t) if isinstance(spot, (int, float)) else ():
            rule, right, exp = rules.get(str(l.get("id"))) or {}, str(l.get("right"))[:1], str(l.get("expiration"))[:10]
            n, points, from_leg = int(rule.get("strikes") or 0), float(rule.get("points") or 0), rule.get("type") == "from_leg"
            tg = (at.get(str(rule.get("leg"))), f"leg {rule.get('leg')}") if from_leg and n else None if from_leg else _hole_target(rule, float(spot), right)
            if tg is None or tg[0] is None or abs(tg[0] - spot) > spot * NEAR_PCT / 100 or (date.fromisoformat(exp) - date.fromisoformat(day)).days > SHORT_DAYS:
                continue
            off, room = abs(at[str(l.get("id"))] - tg[0] - points), abs(n) * step + (0 if from_leg else step / 2)
            if off > room + 1e-9:
                found.append(t)
                named.append(f"{day} at {str(t.get('entry_time'))[11:16]}, leg {l.get('id')}: {tg[1]}{f' {n:+d} strikes' if n else f' {points:+g} dollars' if points else ''}, "
                             f"traded {at[str(l.get('id'))]:g}")
            elif (n or off > step / 4 + 1e-9) and any(halves(ladders.get((day, exp, r), ())) for r in "CP"):
                unsure = True
    if not found:
        return None if unsure else False
    who, more = _who(list({id(t): t for t in found}), of), f"; and {len(named) - 3:,} more" if len(named) > 3 else ""
    return (f"{who} on a strike although a nearer one was listed ({'; '.join(named[:3])}{more}). Near its price {sym} lists every whole dollar in the expirations of the "
            "coming week. A neighbour is no longer taken for the strike asked for, so its trades and every figure can change.")


def _absent_or_not_stored(rec: dict) -> bool | str:
    """A6: skipped entries put down to a strike, or an expiration, that does not exist, in words that were also used where the store lacks it."""
    skipped, rules = _skipped(rec), [l.get("strike") or {} for l in _legs(rec)]
    n = skipped.get("no strike near enough", 0)
    if any(r.get("type") == "from_leg" and r.get("strikes") for r in rules):
        n += skipped.get("no contract with that expiration", 0)
    return (f"May be affected: for {n:,} of its skipped entries it says that no such strike or expiration was listed. It may be listed and not stored; such entries are now "
            "counted as not stored. No figure changes.") if n else False


def _open_unsaid(rec: dict) -> bool | str:
    """A7: positions that were opened and have no exit price, and a headline that does not say so."""
    n = len(rec.get("_unresolved") or [])
    return (f"{n:,} position{' was' if n == 1 else 's were'} opened and {'has' if n == 1 else 'have'} no exit price, and its headline does not say so. One made now does. "
            "No figure changes.") if n and "no exit price" not in str(rec.get("headline")) else False


def _sold_after_the_first_end(rec: dict) -> bool:
    """A8: withheld by the check of its exits, with a later option that was sold after the day an earlier one ended."""
    checks = (rec.get("check") or {}).get("checks") or [] if rec.get("status") == "withheld" else []
    ends = lambda t: {str(l.get("expiration"))[:10] for l in _options(t)}  # noqa: E731
    return any(c.get("name") == "exits" and not c.get("ok") for c in checks) and any(len(ends(t)) > 1 and str(t.get("exit_time"))[:10] > min(ends(t)) for t in _trades(rec))


def _dividends_unsaid(rec: dict, store=None) -> bool | None:
    """A11: shares held overnight, a record that counts no dividend left out, and a store that does not hold the dividends of those days."""
    said = rec.get("dividends_left_out") or {}
    over = [t for t in _trades(rec) if str(t.get("exit_time"))[:10] > str(t.get("entry_date"))[:10] and any(l.get("kind") == "stock" and l.get("contracts") for l in t.get("legs") or [])]
    if not over or said.get("trades") or said.get("unknown"):
        return False
    if store is None:
        return None
    from strata.plan.backtest import dividends_left_out
    return "unknown" in dividends_left_out(SimpleNamespace(symbol=str(rec.get("symbol"))), over, store)


def _price_exit_slipped(rec: dict) -> bool | None | str:
    """users r1 A1 (engine 7.2.3): a backtest with a profit target or a stop and slippage other than zero. Until 7.2.3 those were checked
    on the position's value after slippage against its entry after slippage, so every one of its trades could have closed at another
    minute. None when the record does not say its costs."""
    x = _plan(rec).get("exits") if isinstance(_plan(rec).get("exits"), dict) else {}
    has = [w for k, w in (("profit_target", "a profit target"), ("stop_loss", "a stop")) if x.get(k)]
    if not has:
        return False
    c = _plan(rec).get("costs")
    if not isinstance(c, dict):
        return None
    pct, dol = float(c.get("slippage_percent") or 0), float(c.get("slippage_dollars") or 0)
    if not (pct or dol):
        return False
    slip = " and ".join(w for w in ((f"{pct:g}%" if pct else ""), (f"${dol:g} a share" if dol else "")) if w)
    return (f"It has {' and '.join(has)} and slippage of {slip} on every fill. Before engine 7.2.3 targets and stops were checked on the "
            "prices after slippage, measured from the entry after slippage, so stops fired early and targets late (one cent a leg made a "
            "spread sold for 0.08 that moved to 0.10 count as down 100% instead of 25%). They are now checked on the recorded prices, "
            "with slippage charged on the fills only. Running it again gives the corrected result; its trades and every figure can change.")


def _sized_at_stop_slipped(rec: dict) -> bool | None:
    """review2 E2-1 (engine 7.2.4): a backtest sized by the loss at the stop with slippage above zero. From 7.2.3 the stop fired at its
    level on recorded prices while the sizing still took value% of the premium after slippage, which left out the slippage of the entry
    and of the closing fills: the position was larger than the budget allows. None when the record does not say its costs."""
    z = _plan(rec).get("size") if isinstance(_plan(rec).get("size"), dict) else {}
    if z.get("basis") != "stop_loss" or not str(z.get("type") or "").startswith("risk"):
        return False
    c = _plan(rec).get("costs")
    if not isinstance(c, dict):
        return None
    return bool(float(c.get("slippage_percent") or 0) or float(c.get("slippage_dollars") or 0))


def _price_exit_unrecorded(rec: dict) -> bool:
    """users r1 A2 (engine 7.2.3): a backtest with at least one trade closed by a price rule (target, stop, trailing stop) whose record
    has no price_exit. Before 7.2.3 such a rule was held while a leg had no fresh trade, and nothing says when its level was reached."""
    return any(t.get("exit_reason") in ("profit_target", "stop_loss", "trailing_stop") and not t.get("price_exit") for t in _trades(rec))


@dataclass(frozen=True)
class Fix:
    key: str                      # the audit finding it corrects
    fixed_in: str                 # the ENGINE_VERSION that carries it
    kinds: tuple                  # "study" / "backtest"
    test: Callable[..., bool | None | str]  # (rec) or, with uses_store, (rec, store); a str is said as it is (it names what it found)
    sentence: str
    uses_store: bool = False      # the test reads the market store (the listed strike ladder); without one it is undecided


FIXES: tuple[Fix, ...] = (
    # 7.1.0 (V12): what a backtest records and how it executes
    Fix("v12-exit-kinds", "7.1.0", ("backtest",), _no_exit_kinds,
        "Its trades do not record how each one was closed (on time, at an older price, at settlement), when the exit was decided, "
        "or how old each price was: engine 7.1.0 records them."),
    Fix("v12-end-of-data", "7.1.0", ("backtest",), _end_of_data,
        "A position left without an exit price when the stored data ends is now reported apart and is in no figure."),
    Fix("v12-atm-listed", "7.1.0", ("backtest",), _atm,
        "\"At the money\" is now counted over the listed strikes."),
    Fix("v12-part-stored", "7.1.0", ("backtest",), _no_option_data_skips,
        "A session whose option prices are stored only in part is now priced from what is stored instead of being skipped as "
        "having no option data."),
    # 7.2.0 (V13 audit)
    Fix("backtest-engine-1", "7.2.0", ("backtest",), _several_positions,
        "At one minute every position's exits now come before any position's entries; a plan with several positions could "
        "have had an entry skipped as \"a position was already open\"."),
    Fix("verification-claims-2", "7.2.0", ("backtest",), _withheld_end_of_day,
        "An end-of-day or modeled backtest is now audited against its own kind of price; before, it was always withheld, so "
        "running it again can confirm it."),
    Fix("backtest-engine-3", "7.2.0", ("backtest",), _percent_or_fixed,
        "A percent-out-of-the-money or fixed strike is now the listed strike nearest it, or no trade; before, a traded "
        "neighbouring strike could be used."),
    Fix("statistics-2", "7.2.0", ("backtest",), _dependent_trades,
        "Its trades overlap or share a session, and its chance figures (p-value, t-statistic, range of the average) treat them as "
        "independent; they are now worked out on per-session sums, which gives a wider range."),
    Fix("study-engine-1", "7.2.0", ("study",), _not_evaluable,
        "A session on which a condition could not be checked is now in neither the count nor the baseline; this result has such "
        "sessions, so its baseline and comparison can differ."),
    Fix("statistics-3", "7.2.0", ("study",), _spans_sessions,
        "Its outcome spans several sessions, so neighbouring sessions share part of it; its range now comes from whole calendar "
        "blocks taken as independent draws (or is not given) and it gets no z-test (the stored range is too narrow)."),
    Fix("statistics-4", "7.2.0", ("study",), _small_counts,
        "Its counts are small, and a small expected count now gets the exact test instead of the normal approximation."),
    # after 7.2.0 (V13 second wave): applied only once ENGINE_VERSION is moved past 7.2.0
    Fix("recompute-backtests-1", "7.2.1", ("backtest",), _settled,
        "A position settled at expiration is now settled against the official close in cents (before, a rounded stored close "
        "moved the result by fractions of a cent per settled trade)."),
    Fix("recompute-backtests-2", "7.2.1", ("backtest",), lambda rec: None if _trades(rec) else False,
        "The age of a recorded price is now measured from the start of its bar, which can change which prices count as recent."),
    Fix("data-time-2", "7.2.1", ("study", "backtest"), _vix,
        "A VIX value is no longer taken from a VIX record of any age: a session after the last stored VIX day now has no value."),
    # 7.2.1, the statistics review (fixes/w3-FX-stats.md S1-S8; S2 and S5 are worked out when comparisons are read, nothing stored)
    Fix("statistics-review-S1-S3", "7.2.1", ("study",), _spans_sessions,
        "Its outcome reads several sessions (a rolling window, a calendar period's final close, a streak, or an open to a later close "
        "count now), so neighbouring sessions share it; its range now comes from blocks three times the outcome's window (or is not "
        "given) and it gets no z-test."),
    Fix("statistics-review-S4", "7.2.1", ("study",), _any_or_not,
        "A session chosen through one part of an any (or not) while another part could not be checked is now not evaluable, so its "
        "count, baseline and comparison can differ."),
    Fix("statistics-review-S8", "7.2.1", ("study",), _small_counts_10,
        "A smallest expected count under 10 now gets the exact test instead of the normal approximation."),
    # 7.2.2, the engine review of the third fix wave (fixes/w3-FX-engine.md E1, E2; E4 and E5 concern stages, dollar trailing stops
    # and rolls, which no plan has)
    Fix("engine-review-E1", "7.2.2", ("backtest",), _ladder_holes,
        "A strike that lies in a gap of the stored strikes (at the money, a percent out of the money or a fixed strike with no stored "
        "strike within half their usual spacing, or a count of strikes across a wider gap) now gives no trade; before, the nearest "
        "stored strike was taken however far away it was.", uses_store=True),
    Fix("engine-review-E2", "7.2.2", ("backtest",), lambda rec: None if rec.get("status") == "withheld" else False,
        "A waiting exit that reached the close of a leg's last session is now a settlement for the audit too; such a run was withheld "
        "although its trades were right, so running it again can confirm it."),
    Fix("users-r1-A15", "7.2.2", ("backtest",), lambda rec: None if _withheld_end_of_day(rec) else False,
        "An end-of-day or modeled backtest is no longer audited against sessions whose intraday trade record is stored only in part "
        "(it does not read those prices); such a run could be withheld for a flag its prices never need, so running it again can "
        "confirm it."),
    # 7.2.3 (fixes/w5-ENG-exits.md, users r1 A1): targets and stops on recorded prices. A2 (when a late price exit's condition was met)
    # changes no trade and has no entry: an older record simply lacks the fields
    Fix("users-r1-A1", "7.2.3", ("backtest",), _price_exit_slipped,
        "Its targets and stops were checked on prices after slippage, so they fired at other minutes than the recorded prices say; "
        "running it again gives the corrected result."),
    # 7.2.3, V13 fix 6 (fixes/w6-ENG-regress.md): a skipped entry whose contract lies beyond the stored strikes while every stored
    # contract's print was too old is counted as not stored. Decided only as "may be": the record keeps the plain reason, not the strike
    Fix("v13-fix6-not-stored-kind", "7.2.3", ("backtest",), lambda rec: None if _skips_without_recent_price(rec) else False,
        "An entry skipped because no stored contract had a recent price, while the contract asked for lies beyond the strikes stored "
        "for the session, is now counted as a strike not stored instead of as no recorded price within five minutes; no trade or "
        "figure changes, only how its skipped entries are counted."),
    # 7.2.3, users r1 A2 (decided by review2 LEAD item 7): a price exit with no record of when its level was reached. "May be" only:
    # whether the rule waited for a leg is not in an older record
    Fix("users-r1-A2", "7.2.3", ("backtest",), lambda rec: None if _price_exit_unrecorded(rec) else False,
        "Before engine 7.2.3 a target or stop was held while a leg had no fresh trade, and the record does not say when its level was "
        "reached."),
    # 7.2.4, the second adversarial review (fixes/w7-eng.md E2-1)
    Fix("review2-E2-1", "7.2.4", ("backtest",), _sized_at_stop_slipped,
        "It is sized by the loss at the stop and has slippage: its position sizes were too large (the loss at the stop left the "
        "slippage out); every dollar figure changes."),
    # 7.2.1, the futures engine's review (fixes/w3-FX-futures.md); these are the only entries a futures record is tested against
    Fix("futures-F1", "7.2.1", ("future",), _futures_loss_limit_overnight,
        "Its daily loss limit now counts a trade carried overnight against the trade date it is in, so trades and figures can differ."),
    Fix("futures-F2-F3", "7.2.1", ("future",), _futures_race,
        "A level break whose break bar cannot say which level came first is now undecided (with a range), and a driftless baseline "
        "is given only when nearly every path reached a level; its headline counts the decided entries."),
    Fix("futures-F4-F12", "7.2.1", ("future",), lambda rec: None,
        "Trades and paths cut by the end of the stored bars, the favourable excursion after a stop, sessions grouped by the exchange's "
        "clock, risk per contract (slippage counted once) and short-history notes were corrected."),
    # 7.3.0, options backtests (V14, tests/test_v14_options.py)
    Fix("options-A1", "7.3.0", ("backtest",), _asked_later,
        "An entry is now offered only the options that had been asked for by its own minute, never one that was downloaded for a later moment of the "
        "same day; its trades and every figure can change.", uses_store=True),
    Fix("options-A1-not-dated", "7.3.0", ("backtest",), _not_dated,
        "An entry on an option outside what is usually downloaded for a session, of which the store does not say when it was asked for, is now "
        "counted and said; no figure changes.", uses_store=True),
    Fix("options-A2-A5", "7.3.0", ("backtest",), lambda rec: None if _strike_types(rec) & {"delta", "premium"} and _opened(rec) else False,
        "A leg set by its delta or its price took the nearest strike that had a recent price, also when a nearer one had not traded for five minutes "
        "or was not stored. Such an entry is now skipped: its trades and every figure can change."),
    Fix("options-A3", "7.3.0", ("backtest",), _no_such_entry,
        "An entry at prices no order could have had, or sized from almost nothing at risk, is now skipped; its trades and every figure can change."),
    Fix("options-A4", "7.3.0", ("backtest",), _nearer_listed,
        "Near the price of SPY, QQQ and IWM every whole dollar now counts as listed in the expirations of the coming week. Beside half dollar strikes "
        "one is taken only where the stored strikes show that it is the nearest, so an entry can be taken or skipped that was not before.", uses_store=True),
    Fix("options-A6", "7.3.0", ("backtest",), _absent_or_not_stored,
        "A strike or an expiration that the store does not hold is now counted as not stored, however the plan asks for it. No figure changes."),
    Fix("options-A7", "7.3.0", ("backtest",), _open_unsaid,
        "A position that was opened and has no exit price is now said in the headline. No figure changes."),
    Fix("options-A8", "7.3.0", ("backtest",), _sold_after_the_first_end,
        "It was withheld because the later option of a position was sold after the day its earlier one ended, which the check did not allow. That is right "
        "when the later option did not trade that day, so running it again can confirm it."),
    Fix("options-A11", "7.3.0", ("backtest",), _dividends_unsaid,
        "It held shares overnight, and the store does not hold the dividends of those days. It does not say that a dividend may be missing from its "
        "profit; a result made now does. No figure changes.", uses_store=True),
)


def _applies(fix: Fix, engine: str | None, now: str) -> bool:
    return _v(fix.fixed_in) <= _v(now) and (engine is None or _v(engine) < _v(fix.fixed_in))


def engine_reasons(rec: dict, store=None) -> list[str]:
    """The sentences that say what changed since the engine that calculated `rec` (empty when it is the current one). `store` (the
    market store) lets the entries that need its listed strike ladder decide; without it they say "may be affected"."""
    engine, now = rec.get("engine_version") or None, current()
    if engine is not None and _v(engine) >= _v(now):
        return []
    out = [NOT_RECORDED if engine is None else f"It was calculated by engine {engine}; the current engine is {now}."]
    kind = "study" if rec.get("kind") in ("study", "futures_study") else "backtest"
    if rec.get("asset_class") == "future":
        kind = "future"  # the futures engine is new in V13: only its own corrections apply to it, none of the option and study ones
    for fix in FIXES:
        if kind not in fix.kinds or not _applies(fix, engine, now):
            continue
        try:
            got = fix.test(rec, store) if fix.uses_store else fix.test(rec)
        except Exception:  # noqa: BLE001  (a record this test cannot read: undecided)
            got = None
        if isinstance(got, str):
            out.append(got)
        elif got is True:
            out.append(fix.sentence)
        elif got is None:
            out.append("May be affected: " + fix.sentence[0].lower() + fix.sentence[1:])
    return out


# ----------------------------------------------------------------------------- data stored since
def span(rec: dict) -> dict | None:
    """{"last": the last session the result covers, "open": the plan's period has no end} or None when it cannot be read."""
    plan = _plan(rec)
    per = plan.get("period") if isinstance(plan.get("period"), dict) else {}
    if rec.get("kind") == "backtest":
        last = (((rec.get("period") or {}).get("tested") or {}).get("end")) if isinstance(rec.get("period"), dict) else None
    else:
        last = (rec.get("sessions") or {}).get("last") if isinstance(rec.get("sessions"), dict) else None
    if not last:
        return None
    return {"last": str(last)[:10], "open": not per.get("end")}


_sessions_lock = threading.Lock()
_sessions: dict = {}  # (store root, symbol, which) -> (time read, [iso dates])
SESSIONS_KEPT_SECONDS = 30.0


def _stored_sessions(store, symbol: str, which: str) -> list[str]:
    key = (str(getattr(store, "root", "")), symbol, which)
    with _sessions_lock:
        hit = _sessions.get(key)
        if hit is not None and time.monotonic() - hit[0] < SESSIONS_KEPT_SECONDS:
            return hit[1]
    days: list[str] = []
    try:
        if which == "options":
            days = sorted({d.isoformat() for d in store.option_days(symbol, obs="trade")})
        elif which == "eod_options":  # the end-of-day option quotes a backtest on them reads (the one dataset backtest.option_sessions names)
            from strata.plan.backtest import option_sessions
            days = sorted({d.isoformat() if isinstance(d, date) else str(d)[:10] for d in option_sessions(store, symbol, "end_of_day")[1]})
            if not days:
                return []  # no end-of-day quotes stored now: nothing is known of data added since, never another source's sessions
        if not days:
            df = store.read_daily(symbol)
            days = [d.isoformat() if isinstance(d, date) else str(d)[:10] for d in df["date"].to_list()]
    except Exception:  # noqa: BLE001  (a symbol no longer stored: nothing can be said about data added since)
        days = []
    with _sessions_lock:
        _sessions[key] = (time.monotonic(), days)
    return days


def _source(rec: dict) -> str:
    """Which stored sessions a record's period was cut to (review2 R2-4): a backtest's own price source (`prices.used`: the recorded
    intraday option trades, the end-of-day option quotes, or prices modeled from the underlying's bars), a study's daily bars. Before,
    every backtest was measured against the intraday trades, so an end-of-day backtest tested to the last stored end-of-day quote was
    told hundreds of sessions had been stored after it."""
    if rec.get("source"):
        return str(rec["source"])  # worked out already (facts_of)
    if rec.get("kind") != "backtest":
        return "daily"
    used = (rec.get("prices") or {}).get("used") if isinstance(rec.get("prices"), dict) else None
    return {"end_of_day": "eod_options", "modeled": "daily"}.get(str(used or _plan(rec).get("prices")), "options")


def sessions_after(store, rec: dict, sp: dict | None) -> int:
    if store is None or sp is None or not sp.get("open") or rec.get("asset_class") == "future" or not rec.get("symbol"):
        return 0
    days = _stored_sessions(store, str(rec["symbol"]), _source(rec))
    return sum(1 for d in days if d > sp["last"])


def can_rerun(rec: dict) -> bool:
    return bool(_plan(rec)) and _plan(rec).get("kind") in ("study", "backtest", "futures_study", "futures_backtest")


def stale(rec: dict, store=None) -> dict | None:
    """The staleness of one stored plan result (see the module text); `store` is the market store, for data added since."""
    reasons = engine_reasons(rec, store)
    sp = span(rec)
    n = sessions_after(store, rec, sp)
    if n:
        reasons.append(f"Its period has no end date, and {n:,} session{'s were' if n != 1 else ' was'} stored after its last one "
                       f"({sp['last']}).")
    if not reasons:
        return None
    return {"engine": rec.get("engine_version") or None, "current": current(), "reasons": reasons, "can_rerun": can_rerun(rec)}


# ----------------------------------------------------------------------------- kept per file (records never change)
_kept_lock = threading.Lock()
_kept: dict = {}  # path -> (size, mtime_ns, {"engine_reasons", "span", "symbol", "kind", ...})


def facts_of(path: Path, rec: dict | None = None, store=None) -> dict | None:
    """What staleness needs of a stored record, worked out once per file (keyed by size, modification time and the market store
    it was judged against: review E1 reads the store's strike ladder)."""
    try:
        st = path.stat()
    except OSError:
        return None
    sig = (st.st_size, st.st_mtime_ns, str(getattr(store, "root", "")) if store is not None else None)
    with _kept_lock:
        hit = _kept.get(str(path))
        if hit is not None and hit[:3] == sig and hit[3]["current"] == current():
            return hit[3]
    if rec is None:
        import json
        try:
            rec = json.loads(path.read_text())
        except (OSError, ValueError):
            return None
    if not isinstance(rec, dict):
        return None
    f = {"engine": rec.get("engine_version") or None, "current": current(), "engine_reasons": engine_reasons(rec, store), "span": span(rec),
         "symbol": rec.get("symbol"), "kind": rec.get("kind"), "asset_class": rec.get("asset_class"), "can_rerun": can_rerun(rec),
         "source": _source(rec)}
    with _kept_lock:
        _kept[str(path)] = (*sig, f)
    return f


def stale_of_facts(f: dict | None, store=None) -> dict | None:
    if f is None:
        return None
    reasons = list(f["engine_reasons"])
    n = sessions_after(store, {"symbol": f["symbol"], "kind": f["kind"], "asset_class": f["asset_class"], "source": f.get("source")}, f["span"])
    if n:
        reasons.append(f"Its period has no end date, and {n:,} session{'s were' if n != 1 else ' was'} stored after its last one "
                       f"({f['span']['last']}).")
    if not reasons:
        return None
    return {"engine": f["engine"], "current": f["current"], "reasons": reasons, "can_rerun": f["can_rerun"]}


def stale_at(path: Path, store=None, rec: dict | None = None) -> dict | None:
    """`stale` of the record stored at `path` (parsed only the first time it is asked about)."""
    return stale_of_facts(facts_of(path, rec, store), store)


def clear() -> None:
    with _kept_lock:
        _kept.clear()
    with _sessions_lock:
        _sessions.clear()
    with _ladders_lock:
        _ladders.clear()


# ----------------------------------------------------------------------------- older runs (results/<run id>/result.json)
def _usd(x: float) -> str:
    return f"{'-' if x < 0 else ''}${abs(x):,.0f}"


def notices(result: dict) -> list[str]:
    """Plain sentences about what the V13 corrections change in an older run's stored figures, decided from what it stored."""
    out: list[str] = []
    if not isinstance(result, dict):
        return out
    m = result.get("metrics") if isinstance(result.get("metrics"), dict) else {}
    s = result.get("series") if isinstance(result.get("series"), dict) else {}
    cap = ((result.get("config") or {}).get("capital") or {}).get("initial_capital") if isinstance(result.get("config"), dict) else None
    eq = s.get("equity")
    stored = m.get("max_drawdown")
    if isinstance(cap, (int, float)) and cap > 0 and isinstance(eq, list) and eq and isinstance(stored, (int, float)):
        try:
            vals = [float(x) for x in eq]
        except (TypeError, ValueError):
            vals = []
        if vals:
            peak, worst, worst_dollars = float(cap), 0.0, 0.0
            for x in vals:
                peak = max(peak, x)
                worst = min(worst, x / peak - 1)
                worst_dollars = min(worst_dollars, x - peak)
            if worst < float(stored) - 1e-9:
                places = 2
                while places < 6 and f"{worst * 100:.{places}f}" == f"{float(stored) * 100:.{places}f}":
                    places += 1
                dollars = m.get("max_drawdown_dollars")
                was = f"{float(stored) * 100:.{places}f}%" + (f", {_usd(dollars)}" if isinstance(dollars, (int, float)) else "")
                out.append(f"Its maximum drawdown ({was}) leaves out the fall from the starting capital ({_usd(cap)}); counted "
                           f"from the starting capital, as engine 7.2.0 does, its stored equity curve gives {worst * 100:.{places}f}% "
                           f"(largest fall {_usd(worst_dollars)}). The stored figures are not changed.")
    # statistics-12 consumer (fixes/w2-ED patch 2, engine 7.2.1): buy-and-hold now starts from the close before the first session
    engine = (result.get("meta") or {}).get("engine_version") if isinstance(result.get("meta"), dict) else None
    bench = m.get("benchmark_return")
    if isinstance(bench, (int, float)) and (engine is None or _v(engine) < (7, 2, 1)):
        out.append(f"Its buy-and-hold figure ({bench * 100:.2f}%) starts from the first session's close, so it leaves out that "
                   "session's move; engine 7.2.1 starts it from the close before the first session. The stored figures are not changed.")
    return out
