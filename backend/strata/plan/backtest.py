"""A backtest plan, compiled to the existing options engine, read back, run in memory and checked.

`run(plan)` does, in order:
  1. the static checks of the plan (`validate.require`), and the refusals of what this compiler cannot execute faithfully;
  2. `scope`: what only the stored data can refuse (no option prices of this kind for the instrument, no overlap with the period);
  3. `moments`: the sessions and minutes at which the plan enters, worked out by BOTH study calculators from the plan's own
     condition language; when they differ the result is withheld before anything is run;
  4. `compile`: one engine configuration with every field explicit; the engine is told exactly when to enter through the
     `plan_moments` condition leaf, and every form of expiration is reduced to a number of days from each entry (entries are
     grouped into one engine strategy per distinct set of day counts, all in one account);
  5. `read_back`: the configuration read back into plan terms and compared with the plan; any difference is a defect and
     stops the run;
  6. the engine, in memory (nothing is written);
  7. the independent audit (`strata.plan.audit`), which never reads this file;
  8. the figures, the notes and a headline built by fixed rules from the figures.

Nothing a plan says is dropped or replaced by something close: what cannot be executed is refused with the reason, and every
entry moment that did not become a trade is counted under a plain-English reason.
"""
from __future__ import annotations

import ast
import inspect
import json
import math
import threading
import re
import statistics
import time
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import lru_cache
from itertools import accumulate
from pathlib import Path
from types import SimpleNamespace

from strata.core import calendar as cal
from strata.plan import agree, prices as P, render, schema as S, stats, validate as V
from strata.plan.validate import PlanError, Problem

# V13: says what the audit checks on every trade and what only on a sample, and that the reasons of skipped entries are the engine's own
METHOD = ("The entry moments were worked out twice by two independently written programs and compared; the engine configuration was read "
          "back and compared with the plan; an independent audit checked every trade's entry moment, its exit and its profit, worked out "
          "again from its fills unless a leg was exercised into shares, against the plan, and checked the strike rule and read the stored option prices (spread over the period) "
          "for a sample of the trades when the prices are recorded ones. The entry moments that gave no trade are counted with the engine's own reasons, "
          "which the audit does not verify.")  # no digit: it is shown with a withheld result
# V11, after the evaluation: the method of a backtest withheld because its two calculations of the entry moments disagree. Nothing
# is compiled, read back, run or audited then, so it says only what was done. No digit: it is shown with a withheld result.
METHOD_MOMENTS = ("The entry moments were worked out twice by two independently written programs and compared; they disagree, so nothing "
                  "further was run.")
# V11, after the evaluation: the method of a backtest with no entry moment left to trade (no session met the entry conditions,
# or each moment was skipped with a reason). Nothing is compiled, read back, run or audited then. No digit, as above.
METHOD_EMPTY = ("The entry moments were worked out twice by two independently written programs and compared; no session met the entry "
                "conditions, or each entry moment was skipped with a reason, so nothing was run.")
PRICE_MODE = {"intraday": "trades", "end_of_day": "historical", "modeled": "modeled"}
RIGHT = {"call": "C", "put": "P"}
SHARES = "_shares"  # the stock leg's id: plan leg ids start with a letter, so it cannot collide with one
MAX_UNITS = 1_000_000  # the engine's own cap (100 by default) must never decide a size silently
MAX_ENTRIES_PER_DAY = 10_000
MAX_AGE = 300  # seconds: "no recorded price within five minutes"
SMALL_SAMPLE = 30
RANGE_FROM = 10  # no 95% range of the average from fewer trades than this
EXAMPLES = 5
SETTLED = ("expired_worthless", "cash_settled", "exercised", "assigned")
# V12: how many times the engine is run again after the moments at which the expiration the plan asks for had not traded by
# the entry minute (the engine took another) are skipped; and the reason those moments are skipped with
LATE_ROUNDS = 3
NOT_TRADED_BY_ENTRY = "the option with the expiration the plan asks for had not traded by the entry time, so no entry is taken"


class CompileDefect(RuntimeError):
    """The compiled configuration does not say what the plan says. A defect of this module, never a property of the plan."""

    def __init__(self, differences: list[dict]):
        self.differences = differences
        super().__init__("the compiled engine configuration differs from the plan: " + "; ".join(f"{d['path']}: {d['message']}" for d in differences[:5]))


def _store(store):
    if store is not None:
        return store
    from strata.data.store import MarketStore
    return MarketStore()


def _calculators():
    from strata.plan import recheck, study
    return study.calculate, recheck.calculate


def close_minute(d: date) -> int:
    t = cal.session_close_time(d)
    return t.hour * 60 + t.minute


def hhmm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def _iso(d) -> str | None:
    return None if d is None else (d if isinstance(d, str) else d.isoformat())


# ----------------------------------------------------------------------------- what the stored data covers
_RUNNING = threading.local()  # (plan, store, coverage) of the run this thread is in: `run`, `moments` and `compile` ask for the same


def _coverage(plan: S.Backtest, store) -> dict:
    """`_read_coverage`, read once for a run."""
    held = getattr(_RUNNING, "held", None)
    if held is not None and held[0] is plan and held[1] is store:
        return held[2] if held[2] is not None else held.__setitem__(2, _read_coverage(plan, store)) or held[2]
    return _read_coverage(plan, store)


def _read_coverage(plan: S.Backtest, store) -> dict:
    """The price source the plan is tested on, the sessions it is stored for, and the tested period (the plan's period cut to
    them). `problems` holds what only the stored data can refuse. On the recorded intraday trades, `stored` is what the
    store's option-bar index holds (strata.plan.prices.Stored): which expirations each session has."""
    mode, why = P.price_mode(plan, store)
    sym = plan.symbol
    out: dict = {"mode": mode, "why": why, "provider": None, "dataset": None, "problems": [], "stored": None}
    if sym not in store.stored_symbols() or not store.has_daily(sym):
        out["problems"].append({"path": "symbol", "message": f"No price history is stored for {sym}. Use one of the instruments describe_data lists."})
        return out
    if mode == "intraday":
        what = "recorded intraday option trades"
        ds, days = option_sessions(store, sym, mode)
    elif mode == "end_of_day":
        what = "end-of-day option quotes"
        ds, days = option_sessions(store, sym, mode)
    else:
        ds = None
        what = f"{sym} prices to model option prices from"
        if P.all_at_close(plan):
            days = store.read_daily(sym)["date"].to_list()
        else:
            m = store.read_minutes(sym)
            days = sorted(set(m["ts"].dt.convert_time_zone(S.NY).dt.date().to_list())) if not m.is_empty() else []
    out["dataset"] = ds.id if ds is not None else None
    out["provider"] = ds.provider if ds is not None else None
    out["what"] = what
    if mode == "intraday" and ds is not None:
        out["stored"] = stored_expirations(store, sym, ds)
    if not days:
        # Never send the plan's writer to the other kind of price as if it were a remedy: it prices a different trade (end-of-day
        # quotes need entries and exits at the close; the intraday trades hold the expirations the store's index lists), and
        # the two refusals used to point at each other.
        hint = ""
        if mode == "intraday":
            eod = option_sessions(store, sym, "end_of_day")[1]
            hint = (" So this cannot be tested on recorded prices as asked: tell the user."
                    + (f" End-of-day option quotes are stored for {sym} ({eod[0]} to {eod[-1]}), one snapshot a session at the close: they price only "
                       "a plan whose entries and exit are at the close." if eod else "")
                    + " describe_data lists which instruments have which option prices.")
        elif mode == "end_of_day":
            intra = option_sessions(store, sym, "intraday")
            reach = P.reach_words(P.stored(store, sym, intra[0])) if intra[0] is not None and intra[1] else ""
            hint = (f" So this cannot be tested on {sym} as asked: tell the user."
                    + (f" For comparison, {reach}; a nearer expiration is a different trade, to be tested only if the user asks for it." if reach else "")
                    + " describe_data lists which instruments have which option prices.")
        out["problems"].append({"path": "prices", "message": f"No {what} are stored for {sym} ({why}).{hint}"})
        return out
    first, last = days[0], days[-1]
    a, b = plan.period.start, plan.period.end
    start, end = max(a or first, first), min(b or last, last)
    out.update(first=first, last=last, start=start, end=end, days=set(days))
    if start > end:
        out["problems"].append({"path": "period", "message": f"The {what} for {sym} are stored from {first} to {last}; the plan's period "
                                                              f"({_iso(a) or 'the start of the history'} to {_iso(b) or 'the end of the history'}) does not overlap them. "
                                                              "Choose a period inside those dates."})
        return out
    if raw := raw_across_a_split(plan, store, start, end):
        out["problems"].append({"path": "period", "message": f"The stored prices of {sym} were not adjusted for {raw[0]}, so that day would look like {raw[1]}. Import them again, adjusted "
                                                              "for splits, or test a period that does not reach across that day."})
        return out
    if out["stored"] is not None and not P.served_somewhere(plan, out["stored"], start, end):
        out["problems"].append({"path": _unserved_path(plan, out["stored"], start, end), "message": _unserved_message(plan, out["stored"], store, start, end)})
        return out
    out["shorter"] = bool((a is not None and a < first) or (b is not None and b > last))
    if out["shorter"]:
        out["note"] = (f"Tested from {start} to {end} only: the {what} for {sym} are stored from {first} to {last}, and the plan asked for "
                       f"{_iso(a) or 'the start of the history'} to {_iso(b) or 'the end of the history'}.")
    else:
        out["note"] = None
    # the engine runs past the last entry session so that a position opened near the end still reaches its own exit
    out["engine_end"] = last
    return out


@dataclass
class Stored(P.Stored):
    """strata.plan.prices.Stored, and, for the expirations of a session of which every stored contract was first asked for during it
    (store.ASKED_SCHEMA), the first second one was. An entry before that second is not offered them (V14, defect A1)."""
    later: dict = field(default_factory=dict)  # date -> {days to expiration: second}

    def at(self, d: date, minute: int) -> P.Stored:
        """What the index held on session `d` for an entry at New York minute `minute`."""
        late = self.later.get(d)
        if not late:
            return self
        t = int(cal.session_bounds(d)[0].timestamp()) + (int(minute) - 570) * 60
        return P.Stored(self.symbol, self.dataset, {d: frozenset(n for n in self.by_session.get(d) or () if late.get(n, 0) <= t)})


_STORED: dict = {}


def stored_expirations(store, symbol: str, dataset=None) -> Stored:
    """What the index holds (strata.plan.prices.stored, kept while the index file is unchanged), with the moments of `Stored.later`, which
    change without it (store.note_asked)."""
    import polars as pl
    st = P.stored(store, symbol, dataset)
    ds = dataset if dataset is not None else store.option_dataset(symbol, "trade", res="1m")
    stamp = store.asked_stamp(ds)
    key = (str(store.root), st.dataset)
    hit = _STORED.get(key)
    if hit is not None and hit[0] is st and hit[2] == stamp:
        return hit[1]
    later: dict = {}
    if st.by_session:
        idx = store.option_bar_index(symbol, dataset=ds)
        if (idx["asked_ts"] > 0).any():
            first = idx.group_by("date", "expiration").agg(pl.col("asked_ts").fill_null(0).min()).filter(pl.col("asked_ts") > 0)
            for d, e, t in first.iter_rows():
                n = (P._effective(e) - d).days
                later.setdefault(d, {})[n] = min(int(t), later.get(d, {}).get(n, int(t)))
    out = Stored(st.symbol, st.dataset, st.by_session, st.traded, later)
    if len(_STORED) > 16:
        _STORED.clear()
    _STORED[key] = (st, out, stamp)
    return out


def _stored_at(st, d: date, minute: int | None):
    return st.at(d, minute) if minute is not None and isinstance(st, Stored) else st


def _unserved(plan: S.Backtest, st, start: date, end: date) -> list[tuple[str, S.Leg]]:
    """(path, leg) of every leg whose expiration the index holds on no session of the period."""
    out = []
    days = [d for d in st.sessions() if start <= d <= end]
    for j, pos in enumerate(plan.alternatives()):
        for i, leg in enumerate(pos.legs):
            ok = False
            for d in days:
                n, _ = leg_days(leg.expiration, d)
                if n is not None and P.leg_served(st.by_session[d], n, engine_pick(leg.expiration, n), d):
                    ok = True
                    break
            if not ok:
                out.append((f"positions[{j}].legs[{i}].expiration" if plan.positions else f"legs[{i}].expiration", leg))
    return out


def _unserved_path(plan: S.Backtest, st, start: date, end: date) -> str:
    far = _unserved(plan, st, start, end)
    return far[0][0] if far else "prices"


def _unserved_message(plan: S.Backtest, st, store, start: date, end: date) -> str:
    """The refusal of a plan whose expirations the index holds on no session of its period: what IS stored, and how more is
    collected (V12 convention, section 7)."""
    sym = plan.symbol
    far = _unserved(plan, st, start, end)
    if far:
        legs = "; ".join(f"leg {l.id!r} ({render.expiration(l.expiration)})" for _, l in far[:3])
        head = (f"No recorded intraday option trades are stored for {sym} for the expiration{'s' if len(far) != 1 else ''} the plan asks for, on any session "
                f"from {start} to {end}: {legs}.")
    else:
        head = (f"No session from {start} to {end} has recorded intraday option trades of {sym} for the expirations of every leg of a position "
                "together, so no position can be opened.")
    eod = option_sessions(store, sym, "end_of_day")[1]
    other = (f" End-of-day option quotes are stored for {sym} ({eod[0]} to {eod[-1]}), one snapshot a session at the close: they price a plan "
             'whose entries and exit are all at the close (`"prices": "end_of_day"`, or "auto" when no intraday trade of its expirations is stored).'
             if eod else "")
    return f"{head} What is stored: {P.reach_words(st)}. {P.collect_words(st)}{other} Tell the user; a nearer expiration is a different trade, to be tested only if the user asks for it."


def option_sessions(store, sym: str, mode: str) -> tuple:
    """(dataset, sessions) of the option prices a backtest of `mode` ("intraday" or "end_of_day") reads for an instrument. The
    one place that says which stored dataset that is: describe_data lists option prices through it, so that it can never name
    a dataset no backtest uses (it once called a demonstration instrument's 15-minute quotes "end-of-day quotes")."""
    import polars as pl
    if mode == "intraday":
        ds = store.option_dataset(sym, "trade", res="1m")
        if ds is None:
            return None, []
        idx = store.option_bar_index(sym, dataset=ds)
        return ds, (sorted(set(idx.filter(pl.col("status") == "ok")["date"].to_list())) if not idx.is_empty() else [])
    ds = store.option_dataset(sym, "quote", res="EOD")
    return ds, (store.option_days(sym, "quote", dataset=ds) if ds is not None else [])


def scope(plan: S.Backtest, store=None) -> list[dict]:
    """[{"path", "message"}]: what only the stored data can refuse; empty when the plan can run."""
    return _coverage(plan, _store(store))["problems"]


def _require_scope(cov: dict) -> None:
    if cov["problems"]:
        raise PlanError([Problem(p["path"], p["message"]) for p in cov["problems"]])


# ----------------------------------------------------------------------------- entry moments
def _bind_entry(node, at: S.At | None, path: str):
    """The plan's conditions with every moment anchored to "entry" replaced by the entry time `at` moved by its minutes."""
    if isinstance(node, dict):
        if node.get("anchor") == "entry" and set(node) <= {"anchor", "minutes", "zone", "clock"}:
            if at is None:
                raise PlanError([Problem(path, 'a condition anchored to "entry" needs fixed entry times (`entry.at`); with a `trigger` the moment of entry differs '
                                               'from session to session. Write the condition with a time of day or "open" instead')])
            try:
                return at.shifted(int(node.get("minutes", 0))).model_dump(mode="json", exclude_none=True)
            except ValueError as e:
                raise PlanError([Problem(path, f'"entry{int(node.get("minutes", 0)):+d}" from an entry at {render.at(at)} is not a moment of the session: {e}')]) from None
        return {k: _bind_entry(v, at, path) for k, v in node.items()}
    if isinstance(node, list):
        return [_bind_entry(v, at, path) for v in node]
    return node


def _entries(plan: S.Backtest) -> list[tuple[str, S.At | None, dict, bool]]:
    """(path, entry time or None, the column whose value is the entry's minute, is a trigger)."""
    if plan.entry.trigger is None:
        return [(f"entry.at[{k}]", at, {"type": "clock", "at": at.model_dump(mode="json", exclude_none=True)}, False) for k, at in enumerate(plan.entry.at)]
    tr = plan.entry.trigger
    return [("entry.trigger", None, {"type": "first_time", "event": tr.event.model_dump(mode="json", by_alias=True, exclude_none=True),
                                     "from": tr.from_.model_dump(mode="json", exclude_none=True), "to": tr.to.model_dump(mode="json", exclude_none=True)}, True)]


def entry_study(plan: S.Backtest, pos: S.Position, at: S.At | None, column: dict, start: date, end: date, path: str = "entry") -> S.Study:
    where = [c.model_dump(mode="json", by_alias=True, exclude_none=True) for c in list(plan.entry.where) + list(pos.when)]
    st = S.Study.model_validate({"kind": "study", "symbol": plan.symbol, "period": {"start": start.isoformat(), "end": end.isoformat()},
                                 "where": _bind_entry(where, at, path), "measure": {"type": "rows", "columns": [{"label": "entry", "value": column}], "limit": 10000}})
    problems = V.check(st)
    if problems:
        raise PlanError([Problem(f"{path}: {p.path}" if p.path else path, p.message) for p in problems])
    return st


def dollars_in_conditions(plan: S.Backtest) -> bool:
    """Whether an entry condition holds an amount of dollars: a distance from a price ("$1.00 above the previous close") or a price itself ("above $500")."""
    def holds(n) -> bool:
        if isinstance(n, S.Level) and n.points:
            return True
        level = getattr(n, "level", None)
        if isinstance(level, S.Number) and level.value:   # a price that is reached
            return True
        if isinstance(n, S.Math) and n.op in ("multiply", "divide"):
            return False
        sides = [v for _, v in V.children(n)]
        return any(isinstance(v, S.Number) and v.value for v in sides) and any(V.kind(v) in (V.PRICE, V.POINTS) for v in sides)
    conditions = [*plan.entry.where, *([plan.entry.trigger] if plan.entry.trigger else []), *(c for pos in plan.alternatives() for c in pos.when)]
    return any(holds(n) for c in conditions for _, n in V.walk(c))


def _stretches(plan: S.Backtest, store, start: date, end: date) -> list[tuple[date, date, float]]:
    """The tested period, cut where the shares changed when that matters to its conditions: (first day, last day, how many of today's shares one share of those days
    has become). Stored prices are divided by every split since; a dollar in a condition is one of the day it is looked at (V14, round 3), as in a strike."""
    if not dollars_in_conditions(plan) or store.price_adjustment(plan.symbol) != "split":
        return [(start, end, 1.0)]
    cuts = sorted({r["ex_date"] for r in store.read_corporate_actions(plan.symbol).to_dicts() if r["action"] == "split" and r["ratio"] and start < r["ex_date"] <= end})
    firsts = [start, *cuts]
    return [(a, b, store.split_factor(plan.symbol, a)) for a, b in zip(firsts, [*(c - timedelta(days=1) for c in cuts), end])]


class _InTheSharesOf:
    """The store with its share prices in the shares of one stretch of sessions. Read by the first calculation of the entry moments; the second one has its own (strata.plan.audit)."""

    def __init__(self, store, symbol: str, factor: float):
        self._store, self._symbol, self._factor = store, symbol, factor
        self.root = Path(store.root) / f"in-shares-of-{factor:g}"   # what a calculation has read it keeps under this name

    def __getattr__(self, name):
        return getattr(self._store, name)

    def _then(self, symbol: str, frame):
        import polars as pl
        if symbol != self._symbol:
            return frame
        whole = [(pl.col(c).cast(pl.Float64) * self._factor).alias(c) for c in ("open", "high", "low", "close")]
        # it was traded in cents, and the stored quotient is rounded at the fourth decimal: 33.3333 was 100.00 and not 99.9999
        cents = [pl.when((pl.col(c) - pl.col(c).round(2)).abs() <= 0.00007 * self._factor).then(pl.col(c).round(2)).otherwise(pl.col(c)).alias(c) for c in ("open", "high", "low", "close")]
        return frame.with_columns(whole).with_columns(cents)

    def read_daily(self, symbol, *a, **k):
        return self._then(symbol, self._store.read_daily(symbol, *a, **k))

    def read_minutes(self, symbol, *a, **k):
        return self._then(symbol, self._store.read_minutes(symbol, *a, **k))


def moments(plan: S.Backtest, store=None, calculators=None) -> dict:
    """The moments at which the plan opens a position, from both calculators:
    {"agree", "differences", "moments": [{"position", "date", "minute"}], "sessions_in_period", "sessions_meeting_conditions",
     "not_evaluable", "per_position": {label: {...}}, "period": {"start", "end"}}."""
    store = _store(store)
    cov = _coverage(plan, store)
    _require_scope(cov)
    first, second = calculators or _calculators()
    out: list[dict] = []
    diffs: list[dict] = []
    per: dict = {}
    selected_all, unknown_all = set(), set()
    absent: list[dict] = []  # entry times that do not exist on an early-close session that meets the conditions (V12)
    in_period = 0
    stretches = _stretches(plan, store, cov["start"], cov["end"])
    if any(f != 1 for *_, f in stretches):
        from strata.plan.audit import SharesAsTraded
    for pi, pos in enumerate(plan.alternatives()):
        label = pos.label
        info = {"entries": [], "moments": 0}
        for path, at, column, trigger in _entries(plan):
            parts = []
            for since, until, factor in stretches:
                st = entry_study(plan, pos, at, column, since, until, path)
                a, b = (first(st, store), second(st, store)) if factor == 1 else (first(st, _InTheSharesOf(store, plan.symbol, factor)), second(st, SharesAsTraded(store, plan.symbol, since)))
                verdict = agree.compare(a, b)
                for d in verdict["differences"]:
                    diffs.append({**d, "where": f"{label} / {path}: {d.get('where', '')}"})
                parts.append(a)
            m = {"total": sum((a.get("measure") or {}).get("total") or 0 for a in parts), "rows": [r for a in parts for r in (a.get("measure") or {}).get("rows") or []]}
            if m["total"] > len(m["rows"]):
                raise PlanError([Problem(path, f"{m['total']} sessions meet the entry conditions; at most 10,000 can be entered in one backtest. Shorten the period")])
            in_period = max(in_period, sum((a.get("sessions") or {}).get("in_period") or 0 for a in parts))
            sel, unk = {d for a in parts for d in a.get("selected") or []}, {d for a in parts for d in a.get("not_evaluable") or []}
            selected_all |= sel
            unknown_all |= unk
            n = 0
            with_minute = set()
            for r in m.get("rows") or []:
                v = (r.get("values") or [None])[0]
                if v is None:
                    continue
                out.append({"position": label, "date": r["date"], "minute": int(round(float(v))) + (1 if trigger else 0), "_order": (pi, path)})
                with_minute.add(r["date"])
                n += 1
            if at is not None:
                for ds in sorted(sel - with_minute):
                    d = date.fromisoformat(ds)
                    full = V.minute_on(at, d, V.CLOSE)
                    if closes_early(d) and full is not None and V.minute_on(at, d, close_minute(d)) is None:
                        absent.append({"position": label, "date": ds, "minute": full})
            info["entries"].append({"entry": path, "at": "on the trigger" if trigger else render.at(at), "sessions_meeting_conditions": len(sel),
                                    "not_evaluable": len(unk), "without_an_entry_minute": len(sel) - n, "moments": n})
            info["moments"] += n
        per[label] = info
    out.sort(key=lambda x: (x["date"], x["minute"], x["_order"]))
    return {"agree": not diffs, "differences": diffs,
            "moments": [{k: x[k] for k in ("position", "date", "minute")} for x in out],
            "sessions_in_period": in_period, "sessions_meeting_conditions": len(selected_all), "not_evaluable": len(unknown_all - selected_all),
            "per_position": per, "period": {"start": cov["start"].isoformat(), "end": cov["end"].isoformat()}, "absent": absent,
            "in_shares": [(since.isoformat(), until.isoformat(), f) for since, until, f in stretches if f != 1]}


# ----------------------------------------------------------------------------- expirations, exit times and skipped moments
def leg_days(e: S.Expiration, d: date) -> tuple[int | None, str]:
    """Calendar days from an entry on `d` to the expiration the leg asks for, or (None, why there is no entry that day)."""
    if e.days is not None:
        return e.days, ""
    if e.sessions is not None:
        return (cal.next_trading_day(d, e.sessions) - d).days if e.sessions else 0, ""
    if e.weekday is not None:
        target = d - timedelta(days=d.weekday()) + timedelta(days=S.WEEKDAYS.index(e.weekday) + 7 * e.weeks_ahead)
        if target < d:
            return None, "the expiration's weekday had already passed in the entry's week"
        return (target - d).days, ""
    if e.date < d:
        return None, "the expiration date had already passed"
    return (e.date - d).days, ""


def engine_pick(e: S.Expiration, days: int) -> str:
    """The engine's `dte_mode` for the plan's `pick`. "nearest" to the same day is the first expiration on or after it (the engine
    would otherwise treat 0 days as exact)."""
    p = e.picked()
    if p == "nearest" and days == 0:
        return "at_least"
    return p


def _slack(e: S.Expiration, days: int) -> int:
    """How much later than `days` the engine may still choose the expiration (for an estimate of when a position ends)."""
    from strata.engine.selection import dte_tolerance
    return 0 if e.picked() in ("exact", "at_most") else dte_tolerance(days)


def _exit_day(plan: S.Backtest, legs: list[tuple[S.Leg, int]], d: date) -> tuple[date | None, bool]:
    """The session on which a time-based exit happens (None when it depends on the contract the engine picks), and whether the
    position can end later than that estimate."""
    x = plan.exits
    if x.time is not None and not x.on_expiration_day:
        return (cal.next_trading_day(d, x.sessions_later) if x.sessions_later else d), False
    if x.after_minutes is not None:
        return d, False
    opts = [(leg, days) for leg, days in legs]
    if not opts:
        return None, True
    if x.on_expiration_day:
        exact = all(_slack(l.expiration, n) == 0 for l, n in opts)
        return min(_session_on_or_before(d + timedelta(days=n)) for _, n in opts), not exact
    exact = all(_slack(l.expiration, n) == 0 for l, n in opts)
    return max(_session_on_or_before(d + timedelta(days=n)) for _, n in opts), not exact


def _session_on_or_before(d: date) -> date:
    return d if cal.is_trading_day(d) else cal.prev_trading_day(d)


def early_policy(plan: S.Backtest) -> str:
    """The plan's policy for sessions that close early (V12 convention, section 5): "keep_times" when it says none."""
    return plan.early_close or "keep_times"


def closes_early(d: date) -> bool:
    return cal.is_trading_day(d) and close_minute(d) < V.CLOSE


def _exit_minute(plan: S.Backtest, day: date) -> tuple[int | None, bool]:
    """(the minute of the plan's exit time on `day`, whether it was moved to that session's close by "exit_at_close"). None when
    the time does not exist that day and is not moved."""
    x = plan.exits
    xm = V.minute_on(x.time, day, close_minute(day))
    if xm is None and early_policy(plan) == "exit_at_close" and closes_early(day) and V.minute_on(x.time, day, V.CLOSE) is not None:
        return close_minute(day), True
    return xm, False


def exit_moved_to_close(plan: S.Backtest, pos: S.Position, m: dict) -> bool:
    """Whether, under "exit_at_close", this moment's planned exit time does not exist on its exit session, so that its exit is
    decided at that session's close."""
    if early_policy(plan) != "exit_at_close" or plan.exits.time is None:
        return False
    d = date.fromisoformat(m["date"])
    ls = []
    for leg in pos.legs:
        n, _ = leg_days(leg.expiration, d)
        if n is None:
            return False
        ls.append((leg, n))
    day, _ = _exit_day(plan, ls, d)
    return day is not None and _exit_minute(plan, day)[1]


@lru_cache(maxsize=4096)
def _days_out(path: str, _stamp: int, d: date) -> frozenset:
    """The days to each expiration that one session's file of end-of-day quotes holds."""
    import polars as pl
    return frozenset((P._effective(e) - d).days for e in pl.read_parquet(path, columns=["expiration"])["expiration"].unique().to_list())


def _listed(store, symbol: str, mode: str):
    """On end-of-day quotes, a function that gives the days to each expiration of a session's chain, from which the engine takes its pick;
    None for other prices (the recorded intraday trades have `stored`, modeled prices have no list)."""
    ds = option_sessions(store, symbol, mode)[0] if mode == "end_of_day" else None
    if ds is None:
        return None

    def days_of(d: date) -> frozenset:
        p = store.option_path(symbol, d, dataset=ds)
        return _days_out(str(p), p.stat().st_mtime_ns, d) if p is not None and p.exists() else frozenset()
    return days_of


GAP = 45  # days: within so many of the end of the prices it is looked up which expiration a position takes (the monthly ones are up to 35 days apart)


def _last_days(legs: list[tuple[int, str]], d: date, minute: int, stored, listed) -> list[date] | None:
    """The session on which each option of a position opened on `d` ends, where the stored expirations of that session show which ones it takes
    (`legs`: their days and the engine's pick); None where they do not."""
    out = []
    first = 0 if minute < close_minute(d) else 1  # at the close, the options that expire that day have ended
    for days, pick in legs:
        n: int | None = days
        if pick != "exact" and stored is not None:
            n = P.taken(_stored_at(stored, d, minute).by_session.get(d) or frozenset(), days, pick, d)
        elif pick != "exact":
            c = [k for k in (listed(d) if listed is not None else ()) if k >= (max(days, first) if pick == "at_least" else first) and not (pick == "at_most" and k > days)]
            n = min(c, key=lambda k: (abs(k - days) * 2 + (k < days))) if c else None  # the engine's order among a whole chain: the nearest, a tie to the longer
        if n is None:
            return None
        out.append(_session_on_or_before(d + timedelta(days=n)))
    return out


def skip_reason(plan: S.Backtest, pos: S.Position, m: dict, data_last: date | None, stored=None, listed=None) -> tuple[str | None, list[tuple[int, str]]]:
    """Why a moment cannot be entered on the plan's own terms (or None), and each leg's (days, engine pick) for it.

    With `stored` (what the store's option-bar index holds; recorded intraday trades only), a moment is also skipped when a leg
    that does not ask for an exact expiration would not get the one it asks for on that session (strata.plan.prices.taken):
    the engine would fill it with the nearest stored expiration inside its tolerance, another contract than the plan's. (A leg
    that asks for an exact expiration is left to the engine, which takes that expiration or nothing, and the moment is said
    in `run` with the index's words: `index_reason`.)"""
    d = date.fromisoformat(m["date"])
    minute = int(m["minute"])
    close = close_minute(d)
    legs, ls = [], []
    for leg in pos.legs:
        days, why = leg_days(leg.expiration, d)
        if days is None:
            return why, []
        legs.append((days, engine_pick(leg.expiration, days)))
        ls.append((leg, days))
    x = plan.exits
    policy = early_policy(plan)
    if policy == "skip_day" and close < V.CLOSE:
        return 'the session closes early, at 13:00, and the plan\'s early-close policy "skip_day" opens no position on such a session', legs
    if x.after_minutes is not None and minute + x.after_minutes > close:
        return f"closing {x.after_minutes} minutes after the entry would be after the session's close", legs
    day, open_ended = _exit_day(plan, ls, d)
    last = None  # the session on which the position's options end, when the stored expirations show which ones it takes
    if ls and data_last is not None and (open_ended and x.on_expiration_day or d + timedelta(days=max(n for _l, n in ls) + GAP) > data_last):
        ends = _last_days(legs, d, minute, stored, listed)
        last = ends and (min if x.on_expiration_day else max)(ends)
        if last is not None and open_ended:
            day, open_ended = last, False
    if policy == "skip_day" and x.time is not None and day is not None and day != d and closes_early(day):
        return ('the planned exit session closes early, at 13:00, and the plan\'s early-close policy "skip_day" opens no position that is planned '
                "to close on such a session"), legs
    if x.time is not None and day is not None:
        xm, _ = _exit_minute(plan, day)
        if xm is None:
            if V.minute_on(x.time, day, V.CLOSE) is not None:  # it exists on a full session: this one closes early
                return (f'the exit time does not exist on the exit session, which closes early, at 13:00 (the plan\'s early-close policy is "{policy}"'
                        + (", the default" if plan.early_close is None else "") + ")"), legs
            # a time said in a zone whose clocks do not move with New York's: outside the session for part of the year
            return "the exit time is outside the regular session on the exit session (said in another zone, it is a different New York time in part of the year)", legs
        if day == d and xm <= minute:
            return "the exit time is not after the entry time on that session", legs
    if data_last is not None and day is not None:
        late = day if not open_ended else max(_session_on_or_before(d + timedelta(days=n + _slack(l.expiration, n))) for l, n in ls)
        # a position ends with its last option at the latest (V14): the 12 July expiration, taken on 25 June by "the one nearest 14 days out", ends inside prices
        # that end on 12 July, though that rule can take one that ends some days later
        if late > data_last and not (last is not None and last <= data_last):
            return f"the position {'could' if open_ended else 'would'} still be open when the stored option prices end ({data_last})", legs
    if stored is not None and any(p != "exact" for _, p in legs):
        i = P.missing_leg(_stored_at(stored, d, minute), d, legs, only_inexact=True)
        if i is not None:
            return _not_stored(legs[i][0]), legs
    return None, legs


def _not_stored(n: int) -> str:
    """The skipped reason of a moment on a session whose index does not hold the expiration a leg asks for."""
    return f"no option trades are stored for an expiration {n} day{'s' if n != 1 else ''} out on this session"


def inexact(plan: S.Backtest) -> bool:
    """Whether a leg of the plan asks for an expiration other than an exact one (the nearest to so many days, the first on or
    after them, the last on or before them)."""
    return any(l.expiration.picked() != "exact" for p in plan.alternatives() for l in p.legs)


def index_reason(plan: S.Backtest, stored, label: str, d: date, minute: int | None = None) -> str | None:
    """The skipped reason of a moment on a session whose option-bar index holds no contract of the expiration a leg asks for
    (V12 convention, section 7), or None when it holds every leg's (or has no row at all: "the session has no option data").
    With the moment's `minute`, a contract that was only asked for later in the session is not one it held.
    None too when a leg asks for an expiration exactly so many days away and that day is not a trading day (a weekend, a
    holiday): no contract can end on it, so the calendar decided, not what was downloaded, and the engine's own words stand
    ("no contract with that expiration")."""
    pos = next((p for p in plan.alternatives() if p.label == label), None)
    if stored is None or pos is None:
        return None
    legs = []
    for leg in pos.legs:
        n, _ = leg_days(leg.expiration, d)
        if n is None:
            return None
        pick = engine_pick(leg.expiration, n)
        if pick == "exact" and not cal.is_trading_day(d + timedelta(days=n)):
            return None
        legs.append((n, pick))
    i = P.missing_leg(_stored_at(stored, d, minute), d, legs)
    if i is None:
        return None
    return _not_stored(legs[i][0])


def schedule(plan: S.Backtest, mlist: list[dict], data_last: date | None, stored=None, listed=None) -> tuple[dict, list[tuple[dict, str]]]:
    """({(position index, legs' (days, pick)): {date: [minutes]}}, [(moment, why it is not entered)]). `stored`, `listed`: see `skip_reason`, `_listed`."""
    by_label = {p.label: (i, p) for i, p in enumerate(plan.alternatives())}
    groups: dict = defaultdict(lambda: defaultdict(list))
    skipped: list[tuple[dict, str]] = []
    seen = set()
    for m in mlist:
        pi, pos = by_label[m["position"]]
        key = (m["position"], m["date"], int(m["minute"]))
        if key in seen:
            skipped.append((m, "two of the plan's entry times fall on the same minute of that session"))
            continue
        seen.add(key)
        why, legs = skip_reason(plan, pos, m, data_last, stored, listed)
        if why:
            skipped.append((m, why))
            continue
        groups[(pi, tuple(legs))][m["date"]].append(int(m["minute"]))
    return {k: {d: sorted(v) for d, v in g.items()} for k, g in groups.items()}, skipped


# ----------------------------------------------------------------------------- what the compiler refuses
def _exit_clock(at: S.At) -> tuple[str, int]:
    """("minute", New York minute of day) or ("before_close", minutes before the close)."""
    if at.anchor == "close":
        return ("minute", 960) if at.minutes == 0 else ("before_close", -at.minutes)
    if at.anchor == "open":
        return "minute", 570 + at.minutes
    ms = {m for m in V.year_minutes(at) if m is not None}
    return "minute", ms.pop()


def _max_loss_defined(pos: S.Position) -> bool:
    """Whether every unit of the position has a maximum loss the engine can work out at entry: one expiration for every leg, and
    no more calls sold than bought or covered by shares (a sold put's loss is bounded by its strike)."""
    if len({l.expiration.model_dump_json() for l in pos.legs}) > 1:
        return False
    short = sum(l.quantity for l in pos.legs if l.right == "call" and l.side == "sell")
    long_ = sum(l.quantity for l in pos.legs if l.right == "call" and l.side == "buy")
    return pos.shares >= 0 and short * 100 <= long_ * 100 + pos.shares


RAW_SPLIT = 1.5   # from 3-for-2 on (or 2-for-3), a day of a split cannot be taken for a wild day


def _conditions_reach(plan: S.Backtest) -> int:
    """How many sessions before the one of an entry its conditions read (0 without one that looks back)."""
    period = {"week": 5, "month": 23, "quarter": 66, "year": 262}

    def back(x) -> int:
        if isinstance(x, list):
            return max(map(back, x), default=0)
        if not isinstance(x, dict):
            return 0
        own = sum(max(-(x.get(k) or 0), 0) for k in ("day", "ending_day"))
        own += {"rolling": (x.get("sessions") or 1) - 1, "streak": 20, "period_close": period.get(x.get("unit"), 0) * (1 - min(x.get("offset") or 0, 0))}.get(x.get("type"), 0)
        return own + max(map(back, x.values()), default=0)
    entry = plan.entry
    return back([c.model_dump(mode="json") for c in [*entry.where, *([entry.trigger] if entry.trigger else []), *(c for pos in plan.alternatives() for c in pos.when)]])


def raw_across_a_split(plan: S.Node, store, first: date, last: date, reach: tuple[int, int] | None = None) -> tuple[str, str] | None:
    """The split between `first` and `last` that the stored share prices were never adjusted for, and what that day looks like in them: ("the 2-for-1 split of 6 Mar
    2024", "a fall of 50%"). Such a plan is not tested (V14, round 3: to every condition the split was that fall, and the result confirmed). Told from the prices, not
    from how they are described: the close before and the first price of the day stand as far apart as the split itself. Adjusted prices meet that day without such a step.
    `reach`: how many sessions before the first and after the last are read too; a backtest's own conditions say how many before."""
    from fractions import Fraction

    import polars as pl

    from strata.plan.insight import day_words
    sym = plan.symbol
    actions = store.read_corporate_actions(sym)
    splits = [(r["ex_date"], float(r["ratio"])) for r in actions.to_dicts() if r["action"] == "split" and r["ratio"] and abs(math.log(float(r["ratio"]))) >= math.log(RAW_SPLIT) - 1e-9]
    back, ahead = reach if reach is not None else (_conditions_reach(plan), 0)
    if not splits or not (ahead or any(ex <= last for ex, _ in splits)):
        return None
    daily = store.read_daily(sym).sort("date")
    days = daily["date"].to_list()
    first = days[max(bisect_right(days, first - timedelta(days=1)) - back, 0)] if back else first
    last = days[min(max(bisect_right(days, last) - 1, 0) + ahead, len(days) - 1)] if ahead else last
    for ex, ratio in sorted(splits):
        if not first < ex <= last:
            continue
        steps, near = [], (ex - timedelta(days=7), ex + timedelta(days=7))
        old, new = daily.filter(pl.col("date").is_between(near[0], ex, closed="left")).tail(1), daily.filter(pl.col("date").is_between(ex, near[1])).head(1)
        if len(old) and len(new):
            steps.append((old["close"][0], new["open"][0]))
            bars = store.read_minutes(sym, old["date"][0], new["date"][0]).sort("ts")   # the minute bars may come from another place than the closes
            day = pl.col("ts").dt.convert_time_zone("America/New_York").dt.date()
            a, b = bars.filter(day < ex).tail(1), bars.filter(day >= ex).head(1)
            if len(a) and len(b):
                steps.append((a["close"][0], b["open"][0]))
        said_adjusted = store.price_adjustment(sym) == "split"   # then only a step that is just the split's
        for before, after in steps:
            if not before or not after or before <= 0 or after <= 0:
                continue
            off = abs(math.log(before / after) - math.log(ratio))
            if off < (0.15 if said_adjusted else abs(math.log(ratio)) / 2):
                r = Fraction(ratio).limit_denominator(50)
                return (f"the {r.numerator}-for-{r.denominator} split of {day_words(ex.isoformat())}", f"a {'fall' if ratio > 1 else 'rise'} of {abs(1 - 1 / ratio) * 100:,.0f}%")
    return None


def refusals(plan: S.Backtest, store=None) -> list[Problem]:
    """What this compiler cannot execute faithfully, whatever the data: each says what to write instead. (Only a plan left to
    "auto" whose every entry and exit is at the close reads the store, to know its price source: strata.plan.prices.)"""
    out: list[Problem] = []
    mode, _ = P.price_mode(plan, store)
    x = plan.exits
    if mode == "end_of_day":
        if not P.all_at_close(plan):
            out.append(Problem("prices", "the end-of-day option quotes are one snapshot at the 16:00 close, so every entry and the exit must be at the close "
                                         '("close"), or the position held to expiration. Move the times to the close, or use "prices": "auto" for the '
                                         "recorded intraday option trades, which hold the expirations describe_data lists"))
        if x.underlying_up is not None or x.underlying_down is not None:
            out.append(Problem("exits", "on end-of-day option quotes a position can only be closed at the close, so an exit on the underlying's move during the "
                                        'session cannot be filled when it happens. Remove `underlying_up` / `underlying_down`, or use "prices": "intraday"'))
    if x.time is not None and x.time.clock is not None and len({m for m in V.year_minutes(x.time) if m is not None}) > 1:
        out.append(Problem("exits.time", f"the exit at {render.at(x.time)} is inside the session at more than one New York time, and an exit time is executed "
                                         "as one New York time, so this cannot be tested as one plan. Either tell the user it cannot be tested as asked, or "
                                         "test each stretch of the period in which it is one New York time as a plan of its own (each year's stretches "
                                         f"separately; the exit written as that New York time{V.stretch_outside(V.ny_clock_minutes(x.time))}), saying so "
                                         "to the user"))
    if x.time is not None and x.time.clock is not None and not any(m is not None for m in V.year_minutes(x.time)):
        out.append(Problem("exits.time", "the exit time is outside the regular session (09:30 to 16:00 New York time)"))
    pt, sl = x.profit_target, x.stop_loss
    if pt is not None and sl is not None and pt.multiple is not None and sl.multiple is not None and (pt.multiple < 1) == (sl.multiple < 1):
        out.append(Problem("exits", f"a target at {pt.multiple:g} times the entry price and a stop at {sl.multiple:g} times it cannot both hold: for a position sold "
                                    "for a credit the target is below 1 and the stop above 1, for a position bought the reverse"))
    if plan.size.basis == "stop_loss" and plan.size.type.startswith("risk") and sl is None:
        out.append(Problem("size.basis", 'the size is set by the loss at the stop, and the plan has no `stop_loss`. Add the stop, or write "basis": "max_loss"'))
    if plan.size.type.startswith("risk") and plan.size.basis == "max_loss":
        for i, pos in enumerate(plan.alternatives()):
            if not _max_loss_defined(pos):
                out.append(Problem(f"positions[{i}]" if plan.positions else "legs",
                                   f"the size is set by the maximum loss, and {'position ' + repr(pos.label) if plan.positions else 'the position'} has no maximum loss the "
                                   "engine can work out at entry (calls sold without cover, or legs with different expirations). Size it by `contracts` or by premium, "
                                   'or by the loss at the stop ("basis": "stop_loss")'))
    for j, pos in enumerate(plan.alternatives()):
        for i, leg in enumerate(pos.legs):
            e = leg.expiration.date
            if e is not None and not cal.is_trading_day(e):
                # an expiration is found by the days from the entry to the session the contract ends on, so a date on a closed day
                # matches no contract: said here, once, instead of "nothing is stored for it" (which was not true of the index)
                out.append(Problem(f"positions[{j}].legs[{i}].expiration" if plan.positions else f"legs[{i}].expiration",
                                   f"the expiration date {e} is not a trading day, and a contract is picked by the session it ends on, so a contract dated "
                                   f"on a closed day cannot be picked by that date. Contracts that end on the session before it, {cal.prev_trading_day(e)}, are "
                                   "picked with that date: tell the user, and test that date only if the user agrees"))
    return out


# ----------------------------------------------------------------------------- the configuration
def _strike(s, ids: dict) -> dict:
    if isinstance(s, S.AtmStrike):
        return {"method": "atm_offset", "value": float(s.strikes) if s.strikes else float(s.points), "unit": "strikes" if s.strikes else "points", "ref_leg": None}
    if isinstance(s, S.DeltaStrike):
        return {"method": "delta", "value": float(s.delta), "unit": "points", "ref_leg": None}
    if isinstance(s, S.OtmStrike):
        return {"method": "pct_otm", "value": float(s.percent), "unit": "points", "ref_leg": None}
    if isinstance(s, S.LegStrike):
        return {"method": "leg_offset", "value": float(s.strikes) if s.strikes is not None else float(s.points), "unit": "strikes" if s.strikes is not None else "points",
                "ref_leg": ids[s.leg.lower()]}
    if isinstance(s, S.FixedStrike):
        return {"method": "fixed", "value": float(s.strike), "unit": "points", "ref_leg": None}
    return {"method": "premium", "value": float(s.dollars), "unit": "points", "ref_leg": None}


def _leg(leg: S.Leg, days: int, pick: str, ids: dict) -> dict:
    return {"id": leg.id, "side": leg.side, "kind": "option", "right": RIGHT[leg.right], "quantity": leg.quantity, "dte": days, "dte_min": None, "dte_max": None,
            "dte_mode": pick, "expiration": None, "strike": _strike(leg.strike, ids), "iv_min": None, "iv_max": None, "max_spread_abs": None, "max_spread_pct": None,
            "min_bid": 0.0, "min_volume": None, "min_open_interest": None, "group": None}


def cash_side(plan: S.Backtest) -> str | None:
    """What a target or stop written as a multiple of the entry price presumes of the position: "credit" (a target below 1 time
    the entry price, a stop above it) or "debit" (the reverse); None when no rule is a multiple. A moment at which the prices
    would open the position the other way round is not traded: the rule would mean nothing there."""
    pt, sl = plan.exits.profit_target, plan.exits.stop_loss
    if pt is not None and pt.multiple is not None:
        return "credit" if pt.multiple < 1 else "debit"
    if sl is not None and sl.multiple is not None:
        return "credit" if sl.multiple > 1 else "debit"
    return None


def _threshold(r: S.PremiumRule | None) -> dict:
    if r is None:
        return {"enabled": False, "mode": "pct", "value": 0.0}
    if r.percent is not None:
        return {"enabled": True, "mode": "pct", "value": float(r.percent)}
    if r.dollars is not None:
        return {"enabled": True, "mode": "dollars", "value": float(r.dollars)}
    return {"enabled": True, "mode": "pct", "value": abs(float(r.multiple) - 1) * 100}


def _exits(plan: S.Backtest) -> dict:
    x = plan.exits
    ex = {"profit_target": _threshold(x.profit_target), "stop_loss": _threshold(x.stop_loss),
          "trailing_stop": {"enabled": False, "mode": "pct", "activate": 25.0, "trail": 15.0},
          "time_exit": {"enabled": False, "time": "15:45", "dte_lte": 0}, "dte_exit": {"enabled": False, "dte": 1, "time": "09:45"},
          "max_hold": {"enabled": False, "minutes": None, "days": None},
          "underlying": {"enabled": False, "move_against_pct": None, "move_for_pct": None, "strike_breach": False, "breach_buffer_pct": 0.0, "atr_period": 14,
                         "target_atr": None, "stop_atr": None, "trail_pct": None, "trail_atr": None},
          "greeks": {"enabled": False, "max_abs_delta": None, "short_leg_delta": None}, "leg_rules": [], "stages": [], "custom": None,
          "roll": {"enabled": False, "trigger": "dte", "value": 1.0, "max_rolls": 3}, "trigger_price": "close_price"}
    leaves: list[tuple[str, str]] = []
    if x.underlying_up is not None:
        leaves.append(("underlying_up", f"position.underlying_move_pct >= {float(x.underlying_up)!r}"))
    if x.underlying_down is not None:
        leaves.append(("underlying_down", f"position.underlying_move_pct <= {-float(x.underlying_down)!r}"))
    if x.time is not None:
        kind, v = _exit_clock(x.time)
        clock = f"time >= {v}" if kind == "minute" else f"minutes_to_close <= {v}"
        moved = _moved_to_close(plan)
        if moved:  # "exit_at_close": on a session where the time does not exist (an early close) the exit is decided at that close
            clock = f"(time >= {v} or minutes_to_close <= 0)"
        if x.sessions_later:
            n = x.sessions_later
            if x.time.anchor == "close":  # that session's own close, 13:00 on an early close (never 16:00 fixed)
                clock = f"minutes_to_close <= {-x.time.minutes}"
            # the engine's own `max_hold.days` closes at the ENTRY's clock time; the plan says the exit's time of day
            leaves.append(("time", f"position.sessions_held > {n} or (position.sessions_held >= {n} and {clock})"))
        elif kind == "minute" and not moved:
            ex["time_exit"] = {"enabled": True, "time": hhmm(v), "dte_lte": 0 if x.on_expiration_day else None}
        else:
            leaves.append(("time", ("position.dte <= 0 and " if x.on_expiration_day else "") + clock))
    if x.after_minutes is not None:
        ex["max_hold"] = {"enabled": True, "minutes": int(x.after_minutes), "days": None}
    if leaves:
        ex["custom"] = {"id": "plan_exits", "kind": "group", "op": "or", "negate": False, "enabled": True, "type": None, "params": {},
                        "children": [{"id": lab, "kind": "cond", "op": "and", "negate": False, "enabled": True, "children": [], "type": "expr", "params": {"expr": e, "label": lab}}
                                     for lab, e in leaves]}
    return ex


def _moved_to_close(plan: S.Backtest) -> bool:
    """Whether the compiled exit time carries "or at the session's close" (V12, `early_close` "exit_at_close"): a clock exit, not
    written from the close, that does not exist on some early-close session."""
    x = plan.exits
    if early_policy(plan) != "exit_at_close" or x.time is None or x.time.anchor == "close":
        return False
    full, early = V._day_minutes(x.time.clock, x.time.zone, x.time.anchor, x.time.minutes)
    n = max(len(full), len(early))
    return any(full[i % len(full)] is not None and early[i % len(early)] is None for i in range(n))


def _sizing(plan: S.Backtest) -> dict:
    z, a = plan.size, plan.account
    method = {"contracts": "fixed", "risk_dollars": "risk_dollars", "risk_percent": "risk_pct", "premium_dollars": "premium_dollars", "premium_percent": "premium_pct"}[z.type]
    return {"method": method, "contracts": int(z.value) if z.type == "contracts" else 1,
            "pct": float(z.value) if z.type.endswith("percent") else 1.0, "dollars": float(z.value) if z.type.endswith("dollars") else 1.0,
            "risk_basis": "stop" if z.basis == "stop_loss" else "max_loss", "reinvest": bool(a.reinvest), "daily_loss_stop": a.daily_loss_limit,
            "max_contracts": MAX_UNITS, "at_least_one": bool(z.at_least_one), "daily_loss_account": True, "expr": None, "atr_multiple": 1.0, "atr_period": 14}


def _interval(mode: str) -> int:
    """Minutes between the engine's looks at targets, stops and the underlying. Once a minute; on end-of-day quotes once a session
    (the open and the close, and the plan's moments, which are all at the close): the option prices exist only at the close, so a
    look every minute sees nothing more. Measured on SPY 2020: the same trades and the same daily equity, 18.0 s against 3.4 s."""
    return 390 if mode == "end_of_day" else 1


def _max_open(plan: S.Backtest) -> int:
    return plan.entry.max_open or 1


def compile(plan: S.Backtest, moments: list[dict], store=None) -> dict:  # noqa: A001  (the name the interface fixes)
    """The engine configuration (BacktestConfig as a dict, every field explicit) that executes the plan at these moments."""
    from strata.engine.models import BacktestConfig
    store = _store(store)
    problems = refusals(plan, store)
    if problems:
        raise PlanError(problems)
    cov = _coverage(plan, store)
    _require_scope(cov)
    groups, _ = schedule(plan, moments, cov["engine_end"], cov.get("stored"), _listed(store, plan.symbol, cov["mode"]))
    if not groups:
        raise PlanError([Problem("entry", "no entry moment is left to run: every moment of the plan is skipped for a reason given in the result")])
    alts = plan.alternatives()
    strategies = []
    for k, ((pi, legs), dates) in enumerate(sorted(groups.items(), key=lambda kv: (kv[0][0], min(kv[1])))):
        pos = alts[pi]
        ids = {l.id.lower(): l.id for l in pos.legs}
        spec = [_leg(l, n, pick, ids) for l, (n, pick) in zip(pos.legs, legs)]
        if pos.shares:
            spec.append({"id": SHARES, "side": "buy" if pos.shares > 0 else "sell", "kind": "stock", "right": "C", "quantity": abs(int(pos.shares)), "dte": 0,
                         "dte_min": None, "dte_max": None, "dte_mode": "exact", "expiration": None,
                         "strike": {"method": "atm_offset", "value": 0.0, "unit": "points", "ref_leg": None}, "iv_min": None, "iv_max": None,
                         "max_spread_abs": None, "max_spread_pct": None, "min_bid": 0.0, "min_volume": None, "min_open_interest": None, "group": None})
        strategies.append({
            "name": f"p{pi}g{k}", "symbol": plan.symbol, "legs": spec,
            "entry": {"conditions": {"id": "plan", "kind": "group", "op": "and", "negate": False, "enabled": True, "type": None, "params": {},
                                     "children": [{"id": "moments", "kind": "cond", "op": "and", "negate": False, "enabled": True, "children": [], "type": "plan_moments",
                                                   "params": {"moments": dates}}]},
                      "sequence": [], "adds": [], "systems": [], "max_entries_per_day": MAX_ENTRIES_PER_DAY, "cooldown_minutes": 0,
                      # the plan's limit is account-wide (`capital.max_concurrent_positions`); this per-strategy one must never be the one that binds
                      "max_open_positions": _max_open(plan) + 1, "reentry_after": ["any"], "min_credit": None, "max_debit": None, "cash_side": cash_side(plan)},
            "exits": _exits(plan), "sizing": _sizing(plan), "hedge": {"enabled": False, "rebalance_minutes": 30, "band": 5.0}, "allocation": 1.0, "vol_symbol": None})
    c = plan.costs
    cfg = {
        "strategies": strategies, "start": cov["start"].isoformat(), "end": cov["engine_end"].isoformat(),
        "capital": {"initial_capital": float(plan.account.capital), "margin_model": "regt", "max_bp_usage_pct": 100.0, "max_concurrent_positions": _max_open(plan),
                    "risk_free_rate": 0.0, "cash_interest_rate": 0.0, "cash_benchmark_rate": 0.04, "liquidate_on_margin_call": False},
        "execution": {"fill_model": "conservative", "custom_fraction": 0.5, "slippage_per_contract": float(c.slippage_dollars),
                      "commission_per_contract": float(c.commission_per_contract), "fee_per_contract": 0.0, "commission_per_order": 0.0, "stock_commission_per_share": 0.0,
                      "stock_slippage_bps": 0.0, "exercise_fee": 0.0, "participation_rate": 1.0, "max_volume_pct": None, "allow_partial_fills": False,
                      "max_quote_age_seconds": MAX_AGE, "signal_interval_minutes": _interval(cov["mode"]), "latency_seconds": 0.0, "max_fill_delay_minutes": 0.0,
                      "trade_bar_slippage_pct": 0.0, "max_trade_age_seconds": MAX_AGE, "extra_slippage_pct": float(c.slippage_percent), "multi_leg_extra_pct": 0.0,
                      "no_entry_first_minutes": 0, "no_entry_last_minutes": 0, "auction_extra_pct": 0.0, "expiry_day_extra_pct": 0.0, "expiry_day_minutes": 60,
                      "early_assignment": False, "assignment_extrinsic_threshold": 0.05, "physical_settlement": "intrinsic",
                      "slippage_percent_first": True, "slippage_at_least": float(c.slippage_at_least or 0.0), "gain_ends_at_the_most": True, "ignore_displayed_size": True,
                      "exact_strike_offsets": True, "stock_ends_with_options": True, "expiring_legs_settle_at_close": True,
                      "pending_exits_end_with_session": True},
        "pricing": {"mode": PRICE_MODE[cov["mode"]]},
        "data": {"options_provider": cov["provider"]},
        "benchmark": None, "allow_synthetic": bool(store.is_synthetic(plan.symbol)), "label": f"research plan backtest of {plan.symbol}",
    }
    return BacktestConfig.model_validate(cfg).model_dump(mode="json")


# ----------------------------------------------------------------------------- reading the configuration back
# V11, after the evaluation: an exit expression is read back as its structure, not as the set of its comparisons. The set
# lost "and", "or" and "not", so "position.sessions_held >= 1 or (position.sessions_held > 1 and minutes_to_close <= 0)",
# which closes at the open of the session, read back as the plan's close one session later.
def _cmp(name: str, op: str, value: float) -> tuple:
    """One comparison of a rule expression, in the form `_shape` gives it."""
    return ("cmp", name, op, float(value))


_SHAPE_DEPTH = 50  # the compiler's deepest exit is three levels: "a or (b and c)"


def _shape(src: str) -> tuple:
    """A rule expression as its structure: ("or", parts) and ("and", parts) with the parts in their order, ("not", part), and
    ("cmp", name, operator, number) for a comparison. Spelling does not count (spaces, brackets, "-0" for "0", "a or (b or c)"
    for "a or b or c"); anything else, including the order of the parts, does. A part that is not one of these is kept as
    ("?", its syntax tree), which no plan's exit equals. Raises (SyntaxError, ValueError or another error) on an expression it
    cannot read, among them one nested more than `_SHAPE_DEPTH` levels deep."""
    ops = {ast.GtE: ">=", ast.Gt: ">", ast.LtE: "<=", ast.Lt: "<", ast.Eq: "=="}

    def name(n) -> str | None:
        if isinstance(n, ast.Name):
            return n.id
        if isinstance(n, ast.Attribute):
            inner = name(n.value)
            return None if inner is None else f"{inner}.{n.attr}"
        return None

    def num(n) -> float | None:
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and not isinstance(n.value, bool):
            return float(n.value)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            v = num(n.operand)
            return None if v is None else -v
        return None

    def walk(n, depth: int = 0) -> tuple:
        # V11, after the evaluation: a part nested deeper than any exit the compiler writes is not read at all (an expression
        # with a thousand "not" used to take this walk past Python's recursion limit and crash the read-back)
        if depth > _SHAPE_DEPTH:
            raise ValueError(f"the expression is nested more than {_SHAPE_DEPTH} levels deep")
        if isinstance(n, ast.BoolOp):
            op = "and" if isinstance(n.op, ast.And) else "or"
            parts: list = []
            for v in n.values:
                w = walk(v, depth + 1)
                parts.extend(w[1] if w[0] == op else [w])
            return (op, tuple(parts))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not):
            return ("not", walk(n.operand, depth + 1))
        if isinstance(n, ast.Compare) and len(n.ops) == 1 and type(n.ops[0]) in ops:
            left, right = name(n.left), num(n.comparators[0])
            if left is not None and right is not None:
                return _cmp(left, ops[type(n.ops[0])], right)
        return ("?", ast.dump(n))
    return walk(ast.parse(src, mode="eval").body)


def _num(v: float) -> str:
    """A number in a read-back message: short when that is exact, else every digit, so two different numbers never read the
    same (V11, after the evaluation: six significant digits showed 1.2345679 and 1.2345678 both as 1.23457)."""
    short = f"{v:g}"
    return short if float(short) == v else repr(float(v))


def _cut(text: str, most: int = 200) -> str:
    """`text`, cut short with "..." when it is longer than `most` characters (an expression the read-back cannot read, or one
    it writes out)."""
    return text if len(text) <= most else f"{text[:most]}... ({len(text)} characters)"


def _shape_words(sh: tuple, inner: bool = False) -> str:
    """A structure from `_shape` written back as an expression."""
    if sh[0] == "cmp":
        return f"{sh[1]} {sh[2]} {_num(sh[3])}"
    if sh[0] == "not":
        return f"not ({_shape_words(sh[1])})"
    if sh[0] in ("and", "or"):
        text = f" {sh[0]} ".join(_shape_words(p, True) for p in sh[1])
        return f"({text})" if inner else text
    return "(something that is not a comparison)"


def _aimed(e: S.Expiration, d: date) -> date | None:
    """The expiration date the plan aims at for an entry on `d` (None when there is none)."""
    if e.date is not None:
        return e.date if e.date >= d else None
    if e.days is not None:
        return d + timedelta(days=e.days)
    if e.sessions is not None:
        out = d
        for _ in range(e.sessions):
            out = cal.next_trading_day(out)
        return out
    monday = d - timedelta(days=d.weekday())
    t = monday + timedelta(weeks=e.weeks_ahead, days=("mon", "tue", "wed", "thu", "fri").index(e.weekday))
    return t if t >= d else None


def _strike_back(s, plan_leg: S.Leg) -> str | None:
    """Why the engine's strike rule does not say what the plan's strike says (None when it does)."""
    p = plan_leg.strike
    m, v, u = s.method, s.value, s.unit
    if isinstance(p, S.AtmStrike):
        ok = m == "atm_offset" and ((u == "points" and not p.strikes and abs(v - p.points) < 1e-9) or (u == "strikes" and p.strikes and int(v) == p.strikes and v == int(v)))
    elif isinstance(p, S.DeltaStrike):
        ok = m == "delta" and abs(v - p.delta) < 1e-9
    elif isinstance(p, S.OtmStrike):
        ok = m == "pct_otm" and abs(v - p.percent) < 1e-9
    elif isinstance(p, S.LegStrike):
        ok = (m == "leg_offset" and (s.ref_leg or "").lower() == p.leg.lower()
              and ((p.points is not None and u == "points" and abs(v - p.points) < 1e-9) or (p.strikes is not None and u == "strikes" and v == p.strikes)))
    elif isinstance(p, S.FixedStrike):
        ok = m == "fixed" and abs(v - p.strike) < 1e-9
    else:
        ok = m == "premium" and abs(v - p.dollars) < 1e-9
    return None if ok else f"the engine picks the strike by {m} {_num(v)} ({u}{', from ' + str(s.ref_leg) if s.ref_leg else ''}); the plan says {p.model_dump(exclude_none=True)}"


def _rule_back(t, r: S.PremiumRule | None, what: str) -> str | None:
    if r is None:
        return None if not t.enabled else f"the engine has a {what} ({t.mode} {_num(t.value)}); the plan has none"
    if not t.enabled:
        return f"the plan has a {what}; the engine's is switched off"
    if r.dollars is not None:
        return None if t.mode == "dollars" and abs(t.value - r.dollars) < 1e-9 else f"the engine's {what} is {t.mode} {_num(t.value)}; the plan says ${_num(r.dollars)} per unit"
    want = r.percent if r.percent is not None else abs(r.multiple - 1) * 100
    return None if t.mode == "pct" and abs(t.value - want) < 1e-9 else f"the engine's {what} is {t.mode} {_num(t.value)}; the plan says {_num(want)}% of the premium"


def read_back(plan: S.Backtest, config: dict, moments: list[dict] | None = None, store=None) -> list[dict]:
    """[{"path", "message"}]: every place where the configuration, read back into plan terms, says something other than the plan.
    With `moments`, also that the configuration enters at exactly those moments (less the ones skipped for a stated reason).
    `store` is the store the plan runs on: it decides the price source of a plan left to "auto" with every entry and exit at
    the close (strata.plan.prices; the application's own store when None)."""
    from strata.engine.models import BacktestConfig
    out: list[dict] = []

    def diff(path: str, msg: str | None) -> None:
        if msg:
            out.append({"path": path, "message": msg})
    try:
        cfg = BacktestConfig.model_validate(config)
    except Exception as e:  # noqa: BLE001
        return [{"path": "(configuration)", "message": f"the configuration is not a valid engine configuration: {e}"}]
    mode, _ = P.price_mode(plan, store)
    if cfg.pricing.mode != PRICE_MODE[mode]:
        diff("prices", f"the engine prices options by {cfg.pricing.mode!r}; the plan's prices are {mode}")
    if mode != "modeled" and not cfg.data.options_provider:
        diff("prices", "the configuration does not name the option dataset it reads")
    ex, c = cfg.execution, plan.costs
    diff("costs.commission_per_contract", None if abs(ex.commission_per_contract + ex.fee_per_contract - c.commission_per_contract) < 1e-9 and ex.commission_per_order == 0 else
         f"the engine charges {_num(ex.commission_per_contract)} + {_num(ex.fee_per_contract)} a contract and {_num(ex.commission_per_order)} an order; the plan says {_num(c.commission_per_contract)} a contract")
    diff("costs.slippage_percent", None if abs(ex.extra_slippage_pct - c.slippage_percent) < 1e-9 and ex.trade_bar_slippage_pct == 0 and ex.multi_leg_extra_pct == 0
         and ex.auction_extra_pct == 0 and ex.expiry_day_extra_pct == 0 else
         f"the engine makes fills {_num(ex.extra_slippage_pct)}% (+{_num(ex.trade_bar_slippage_pct)}% on prints, +{_num(ex.multi_leg_extra_pct)}% a leg, +{_num(ex.auction_extra_pct)}%, "
         f"+{_num(ex.expiry_day_extra_pct)}%) worse; the plan says {_num(c.slippage_percent)}%")
    diff("costs.slippage_dollars", None if abs(ex.slippage_per_contract - c.slippage_dollars) < 1e-9 else f"the engine adds ${_num(ex.slippage_per_contract)} a share; the plan says ${_num(c.slippage_dollars)}")
    diff("costs.slippage_at_least", None if abs(ex.slippage_at_least - (c.slippage_at_least or 0)) < 1e-9 else
         f"the engine makes every fill at least ${_num(ex.slippage_at_least)} a share worse; the plan says ${_num(c.slippage_at_least or 0)}")
    diff("costs", None if ex.slippage_percent_first and ex.fill_model == "conservative" and ex.stock_slippage_bps == 0 and ex.stock_commission_per_share == 0 and ex.exercise_fee == 0 else
         "the engine's fills are not the recorded price made worse by the plan's percentage and then its dollars (fill model, order of the two, or stock and exercise costs)")
    diff("execution", None if ex.signal_interval_minutes == _interval(mode) and ex.latency_seconds == 0 and ex.max_fill_delay_minutes == 0 and ex.max_trade_age_seconds == MAX_AGE
         and ex.max_quote_age_seconds == MAX_AGE and ex.no_entry_first_minutes == 0 and ex.no_entry_last_minutes == 0 else
         "the engine does not look once a minute and fill at the moment itself from prices at most five minutes old")
    diff("execution", None if ex.ignore_displayed_size and not ex.allow_partial_fills and ex.participation_rate == 1 and ex.max_volume_pct is None else
         "the engine limits a fill by displayed size or volume, which the plan does not say")
    diff("execution", None if ex.exact_strike_offsets else
         "the engine may take a strike up to $0.50 (or 10% of the offset) away from the one a dollar offset asks for, or the next strike to a percentage out of the money")
    diff("exits", None if ex.physical_settlement == "intrinsic" and not ex.early_assignment else
         "the engine delivers shares or assigns early; the plan's positions end only by its own rules or by settlement at expiration")
    diff("exits", None if ex.pending_exits_end_with_session else
         "an exit that finds no recent price waits for the next trade on any later session; in the plan it waits until that session's close")
    diff("exits", None if ex.stock_ends_with_options else
         "the engine keeps a position's shares after its options have expired; the plan's shares are bought and sold with the options")
    diff("exits", None if ex.expiring_legs_settle_at_close else
         "on a session that closes early the engine sells an expiring option at that close; in the plan an exit at the close of the day an option expires is its expiration")
    cap = cfg.capital
    diff("account.capital", None if abs(cap.initial_capital - plan.account.capital) < 1e-6 else f"the engine starts with {_num(cap.initial_capital)}; the plan with {_num(plan.account.capital)}")
    diff("entry.max_open", None if cap.max_concurrent_positions == _max_open(plan) else f"the engine allows {cap.max_concurrent_positions} open positions; the plan {_max_open(plan)}")
    diff("account", None if not cap.liquidate_on_margin_call and cap.max_bp_usage_pct == 100 and cap.cash_interest_rate == 0 else
         "the engine closes positions on a margin call, limits buying power or credits interest, which the plan does not say")
    if plan.period.start and cfg.start < plan.period.start:
        diff("period.start", f"the engine starts on {cfg.start}, before the plan's period ({plan.period.start})")
    alts = plan.alternatives()
    seen: dict = {}
    for si, s in enumerate(cfg.strategies):
        where = f"strategies[{si}]"
        try:
            pi = int(s.name[1:s.name.index("g")]) if s.name.startswith("p") else -1
        except ValueError:
            pi = -1
        if not 0 <= pi < len(alts):
            diff(where, f"the engine strategy {s.name!r} is not one of the plan's positions")
            continue
        pos = alts[pi]
        tag = f"positions[{pi}]" if plan.positions else "legs"
        if s.symbol != plan.symbol:
            diff(where, f"the engine trades {s.symbol}; the plan {plan.symbol}")
        opts = [l for l in s.legs if l.kind == "option"]
        stock = [l for l in s.legs if l.kind == "stock"]
        if [l.id for l in opts] != [l.id for l in pos.legs]:
            diff(tag, f"the engine's legs are {[l.id for l in opts]}; the plan's {[l.id for l in pos.legs]}")
            continue
        shares = sum((1 if l.side == "buy" else -1) * l.quantity for l in stock)
        diff(f"{tag}.shares", None if shares == pos.shares and len(stock) <= 1 else f"the engine holds {shares} shares a unit; the plan {pos.shares}")
        mom = None
        for leaf in [s.entry.conditions] + list(s.entry.conditions.children):
            if leaf.kind == "cond" and leaf.type == "plan_moments" and leaf.enabled and not leaf.negate:
                mom = leaf.params.get("moments") or {}
        e = s.entry
        if mom is None or len(e.conditions.children) != 1 or e.conditions.negate or e.conditions.op != "and" or e.sequence or e.adds or e.systems:
            diff(f"{where}.entry", "the engine enters on something other than the plan's moments alone")
            mom = mom or {}
        if e.cooldown_minutes or e.min_credit is not None or e.max_debit is not None or "any" not in e.reentry_after or e.max_open_positions <= _max_open(plan) \
                or e.max_entries_per_day < max((len(v) for v in mom.values()), default=0):
            diff(f"{where}.entry", "an engine entry limit (per day, cooldown, re-entry, credit, debit or open positions) can block one of the plan's moments")
        if e.cash_side != cash_side(plan):
            diff(f"{where}.entry", "the engine does not hold the position to the credit or debit that the plan's multiple of the entry price is written for")
        for d, mins in mom.items():
            for mn in mins:
                k = (pos.label, d, int(mn))
                if k in seen:
                    diff("entry", f"the moment {d} {hhmm(int(mn))} of {pos.label!r} is entered by two engine strategies")
                seen[k] = si
        for j, (el, pl) in enumerate(zip(opts, pos.legs)):
            lp = f"{tag}[{j}]"
            diff(f"{lp}.side", None if el.side == pl.side else f"the engine {el.side}s leg {el.id!r}; the plan {pl.side}s it")
            diff(f"{lp}.right", None if el.right == RIGHT[pl.right] else f"the engine's leg {el.id!r} is a {'call' if el.right == 'C' else 'put'}; the plan's a {pl.right}")
            diff(f"{lp}.quantity", None if el.quantity == pl.quantity else f"the engine holds {el.quantity} of leg {el.id!r} a unit; the plan {pl.quantity}")
            diff(f"{lp}.strike", _strike_back(el.strike, pl))
            if el.expiration is not None or el.dte_min is not None or el.dte_max is not None or el.min_bid or el.iv_min is not None or el.iv_max is not None \
                    or el.max_spread_abs is not None or el.max_spread_pct is not None or el.min_volume is not None or el.min_open_interest is not None:
                diff(f"{lp}", f"the engine's leg {el.id!r} has a filter or a fixed expiration the plan does not state")
            want_pick = pl.expiration.picked()
            for d in mom:
                aimed = _aimed(pl.expiration, date.fromisoformat(d))
                got = date.fromisoformat(d) + timedelta(days=el.dte)
                pick = "nearest" if (el.dte_mode == "at_least" and el.dte == 0 and want_pick == "nearest") else el.dte_mode
                if el.dte == 0 and el.dte_mode == "nearest":
                    pick = "exact"  # the engine never falls through from a same-day leg
                if aimed != got or pick != want_pick:
                    diff(f"{lp}.expiration", f"on {d} the engine aims leg {el.id!r} at {got} ({pick}); the plan at {aimed} ({want_pick})")
                    break
        x, xe = plan.exits, s.exits
        diff("exits.profit_target", _rule_back(xe.profit_target, x.profit_target, "profit target"))
        diff("exits.stop_loss", _rule_back(xe.stop_loss, x.stop_loss, "stop loss"))
        if xe.trailing_stop.enabled or xe.dte_exit.enabled or xe.underlying.enabled or xe.greeks.enabled or xe.leg_rules or xe.stages or xe.roll.enabled or xe.trigger_price != "close_price":
            diff("exits", "the engine has an exit rule the plan does not state (trailing stop, days-to-expiration, underlying, greeks, legs, stages or roll)")
        mh = xe.max_hold
        held_ok = (not mh.enabled) if x.after_minutes is None else (mh.enabled and mh.minutes == x.after_minutes and not mh.days)
        diff("exits.after_minutes", None if held_ok else
             f"the engine closes after {mh.minutes} minutes / {mh.days} sessions held ({'on' if mh.enabled else 'off'}); the plan says {x.after_minutes or 'nothing about minutes held'}")
        # V11, after the evaluation: each exit expression is compared by its structure (`_shape`), so a changed "and" / "or",
        # a changed order of its parts or an added "not" is a difference, as a changed operator or number already was
        got: dict[str, tuple] = {}
        if xe.custom is not None and xe.custom.enabled:
            if xe.custom.op != "or" or xe.custom.negate or any(ch.kind != "cond" or ch.type != "expr" or ch.negate or not ch.enabled for ch in xe.custom.children):
                diff("exits", "the engine's own exit conditions are not a plain list of the plan's exits")
            for ch in xe.custom.children:
                try:
                    got[str(ch.params.get("label"))] = _shape(str(ch.params.get("expr", "")))
                except Exception:  # noqa: BLE001 - V11, after the evaluation: whatever the reason (also nesting too deep), it is a difference, never a crash
                    diff("exits", f"an engine exit expression cannot be read: {_cut(repr(ch.params.get('expr')))}")
        want: dict[str, tuple] = {}
        if x.underlying_up is not None:
            want["underlying_up"] = _cmp("position.underlying_move_pct", ">=", float(x.underlying_up))
        if x.underlying_down is not None:
            want["underlying_down"] = _cmp("position.underlying_move_pct", "<=", -float(x.underlying_down))
        te = xe.time_exit
        if x.time is not None:
            if x.time.anchor == "close":
                clock = _cmp("time", ">=", 960) if x.time.minutes == 0 and not x.sessions_later else _cmp("minutes_to_close", "<=", -x.time.minutes)
            elif x.time.anchor == "open":
                clock = _cmp("time", ">=", 570 + x.time.minutes)
            else:
                ms = {m for m in V.year_minutes(x.time) if m is not None}
                clock = _cmp("time", ">=", min(ms) if len(ms) == 1 else -1)
            moved = _moved_to_close(plan)
            if moved:  # "exit_at_close": the time, or that session's own close where the time does not exist
                clock = ("or", (clock, _cmp("minutes_to_close", "<=", 0)))
            if x.sessions_later:
                n = float(x.sessions_later)  # held beyond the N-th session, or in it from the plan's time of day on
                want["time"] = ("or", (_cmp("position.sessions_held", ">", n), ("and", (_cmp("position.sessions_held", ">=", n), clock))))
                diff("exits.time", None if not te.enabled else "the engine also has a time-of-day exit")
            elif clock[0] == "cmp" and clock[1] == "time":
                ok = te.enabled and cal.parse_hhmm(te.time) == int(clock[3]) and te.dte_lte == (0 if x.on_expiration_day else None)
                diff("exits.time", None if ok else f"the engine's time exit is {te.time} ({'on' if te.enabled else 'off'}, front days to expiration <= {te.dte_lte}); the plan says "
                                                   f"{render.at(x.time)}{' on the expiration day' if x.on_expiration_day else ''}")
            else:
                want["time"] = ("and", (_cmp("position.dte", "<=", 0), clock)) if x.on_expiration_day else clock
                diff("exits.time", None if not te.enabled else "the engine also has a time-of-day exit")
        else:
            diff("exits.time", None if not te.enabled else f"the engine closes at {te.time}; the plan has no time of day")
        if got != want:
            # V11, after the evaluation: each written-out condition is cut short as an unreadable one is, so that a long flat
            # expression (thousands of parts joined by "or") cannot make a message of megabytes
            diff("exits", f"the engine's own exit conditions read {sorted((k, _cut(_shape_words(v))) for k, v in got.items())}; the plan's exits are "
                          f"{sorted((k, _cut(_shape_words(v))) for k, v in want.items())}")
        z, w = s.sizing, _sizing(plan)
        for f in ("method", "risk_basis", "reinvest", "daily_loss_stop", "at_least_one", "daily_loss_account"):
            if getattr(z, f) != w[f]:
                diff(f"size.{f}" if f not in ("reinvest", "daily_loss_stop") else f"account.{'daily_loss_limit' if f == 'daily_loss_stop' else f}",
                     f"the engine's {f} is {getattr(z, f)!r}; the plan says {w[f]!r}")
        if z.method == "fixed" and z.contracts != w["contracts"]:
            diff("size.value", f"the engine trades {z.contracts} units; the plan {_num(plan.size.value)}")
        if z.method in ("risk_pct", "premium_pct") and abs(z.pct - w["pct"]) > 1e-9:
            diff("size.value", f"the engine sizes by {_num(z.pct)}%; the plan by {_num(plan.size.value)}%")
        if z.method in ("risk_dollars", "premium_dollars") and abs(z.dollars - w["dollars"]) > 1e-9:
            diff("size.value", f"the engine sizes by ${_num(z.dollars)}; the plan by ${_num(plan.size.value)}")
        if z.max_contracts < MAX_UNITS or s.allocation != 1 or s.hedge.enabled:
            diff("size", "the engine caps the size, allocates part of the account or hedges, which the plan does not say")
    if moments is not None:
        expected = set()
        # the store's index is read only for a plan with a leg that asks for something other than an exact expiration: the
        # moments at which such a leg would not get its expiration are not in the configuration (`skip_reason`)
        held = stored_expirations(_store(store), plan.symbol) if mode == "intraday" and inexact(plan) else None
        listed = _listed(_store(store), plan.symbol, mode)
        for m in moments:
            pos = next(p for p in alts if p.label == m["position"])
            why, _ = skip_reason(plan, pos, m, cfg.end, held, listed)
            if not why:
                expected.add((m["position"], m["date"], int(m["minute"])))
        missing, extra = sorted(expected - set(seen)), sorted(set(seen) - expected)
        if missing:
            diff("entry", f"{len(missing)} of the plan's entry moments are not in the configuration, the first {missing[0][1]} {hhmm(missing[0][2])} ({missing[0][0]})")
        if extra:
            diff("entry", f"the configuration enters at {len(extra)} moments that are not the plan's, the first {extra[0][1]} {hhmm(extra[0][2])} ({extra[0][0]})")
    return out


# ----------------------------------------------------------------------------- the engine's reasons in plain words
UNKNOWN_SKIP = "not taken, for a reason the engine did not keep (its record of skipped entries was full)"
STRIKE_NOT_STORED = ("the strike the plan asks for lies outside the strikes stored for this session (never downloaded: it is not known "
                     "whether it traded)")
# V13 fix 4 (the lead's ruling on review E1): a strike inside the stored range with no stored strike within half the ladder's usual
# (median) spacing, or a count of strikes across a wider gap. The median can call a strike missing on a ladder that mixes spacings
# (IWM 2024-03-01: the 204 put at 204.43 among $0.50 rungs), so these words do not say a nearer strike exists or was never downloaded.
STRIKE_IN_GAP = ("the strike the plan asks for falls in a gap of the strikes stored for this session (no stored strike within half their "
                 "usual spacing, or a count of strikes across the gap): a nearer strike may exist that is not stored, so no trade was taken "
                 "rather than a different contract")
# the expiration is stored, but with its puts only, or its calls only (V14)
SIDE_NOT_STORED = {"c": "no calls with that expiration are stored for this session (never downloaded)",
                   "p": "no puts with that expiration are stored for this session (never downloaded)"}
NEVER_DOWNLOADED = (STRIKE_NOT_STORED, *SIDE_NOT_STORED.values())
NO_SUCH_STRIKE = "the strike the plan asks for is further out than any strike in this session's prices"  # of a whole chain, where nothing was left out (V14)
STRIKE_SKIPS = (*NEVER_DOWNLOADED, STRIKE_IN_GAP)  # all are counted as entries whose strike is not stored (coverage, headline, notes)
NO_SUCH_PRICE = ("the legs' last recorded trades together give a price no order could have had: at that price the position could not lose, "
                 "or could not earn back what it costs")
NOTHING_AT_RISK = "one unit had almost nothing at risk at the entry's prices, so no number of units follows from the plan's budget"


def plain_reason(kind: str, why: str, max_open: int) -> str:
    """The engine's reason for not taking a moment, in the words of the record. An unknown reason keeps the engine's own text."""
    w = (why or "").lower()
    if "max concurrent positions" in w:
        return f"a position was already open (the plan allows {max_open} at a time)"
    if "daily loss stop" in w:
        return "the daily loss limit was reached"
    if "a price no order could have had" in w:
        return NO_SUCH_PRICE
    if "so no number of units follows" in w:
        return NOTHING_AT_RISK
    if "takes in a credit" in w:
        return "the size is set by premium spent, and the position took in a credit"
    if "insufficient buying power" in w:
        return "the account did not have the buying power for it"
    if "stored only in part" in w:  # engine 7.1.0
        return "the option trade history of this session is stored only in part, so no entry is taken on it"
    if "had not traded in the five minutes before the entry" in w:  # engine 7.1.0, the listed-strike rule
        return "the chosen contract had not traded in the five minutes before the entry"
    if kind == "no_option_data" or "no option trade data is stored" in w or "no option chain is stored" in w:
        return "the session has no option data"
    if "where the exits are written for a" in w:
        side = "credit" if w.rstrip().endswith("credit") else "debit"
        return (f"the recorded prices at that moment gave no {side} (the plan's target or stop is a multiple of the {side}, so the position is only opened for one)")
    if kind in ("no_recent_trade", "no_price", "no_quote") or "no usable recent price" in w:
        return "no recorded price within five minutes"
    if side := re.search(r"\bno ([cp]) contracts for \d", w):
        return SIDE_NOT_STORED[side[1]]
    if "expiration" in w:
        return "no contract with that expiration"
    if "lies in a gap of the stored strike range" in w or "stored strike range has a gap" in w:
        return STRIKE_IN_GAP
    if "further out than any strike" in w:
        return NO_SUCH_STRIKE
    if "stored strike range" in w:
        # the strike asked for lies beyond the strikes downloaded for that session: a gap in the store, not a fact of the market
        # (an index-listed band of strikes is downloaded around one price; the session moved out of it). V13 fix. What is left below is an
        # exact distance at which no strike is listed ($2.50 from the money among whole dollars)
        return STRIKE_NOT_STORED
    if kind == "contract_not_stored" or "strike" in w or "out of the money" in w:
        return "no strike near enough"
    if "stale_quote" in w or "future_quote" in w or "no deltas" in w or "no prices" in w:
        return "no recorded price within five minutes"
    if "candidates filtered" in w:
        return "no usable recorded price for the contract (no bid, or a crossed quote)"
    if kind == "capital" or "budget" in w or "below one" in w:
        return "the size came to less than one unit"
    return f"not taken by the engine: {why}"


EXIT_WORDS = {"profit_target": "profit target", "stop_loss": "stop loss", "time_exit": "the plan's time of day", "max_hold": "the plan's minutes after the entry",
              "expiration": "expiration", "end_of_backtest": "the end of the stored prices", "underlying_up": "the underlying rose", "underlying_down": "the underlying fell",
              "time": "the plan's time of day", "margin_call": "a margin call"}


def exit_words(t: dict) -> str:
    r = t.get("exit_reason") or ""
    if r == "custom_exit":
        for e in t.get("exit_explain") or []:
            lab = str(e.get("text", "")).split(":", 1)[0].strip()
            if lab in EXIT_WORDS:
                return EXIT_WORDS[lab]
        return "the plan's exit conditions"
    return EXIT_WORDS.get(r, r.replace("_", " "))


# ----------------------------------------------------------------------------- figures
def _leg_slippage(l: dict) -> float:
    """Dollars a leg's fills were worse than the recorded prices they were taken from (the print, or the ask when buying and the
    bid when selling); a settlement is no fill."""
    if l.get("kind") != "option":
        return 0.0
    n, mult, buy = float(l.get("contracts") or 0), float(l.get("multiplier") or 100), l.get("side") == "buy"
    if l.get("price_source") == "trade_print":
        ref_in, ref_out = l.get("entry_print"), l.get("exit_print")
    else:
        ref_in, ref_out = (l.get("entry_ask") if buy else l.get("entry_bid")), (l.get("exit_bid") if buy else l.get("exit_ask"))
    s = abs(float(l["entry_price"]) - float(ref_in)) * n * mult if l.get("entry_price") is not None and ref_in is not None else 0.0
    if (l.get("exit_reason") or "") not in SETTLED and l.get("exit_price") is not None and ref_out is not None:
        s += abs(float(l["exit_price"]) - float(ref_out)) * n * mult
    return s


def _drawdown(equity: list[tuple[str, float]], capital: float | None = None) -> tuple[float | None, float | None]:
    """The largest fall of the account from its highest value so far: in dollars, and as a percentage of that high. The account
    starts at its capital, so a loss on the first day is a fall from there. (A peak begun at the first day's close left that
    loss out: a test that lost $454 on its first trade and never recovered it reported no drawdown at all.)"""
    if not equity:
        return None, None
    peak, dd, ddp = (float(capital) if capital is not None else -math.inf), 0.0, 0.0
    for _, v in equity:
        peak = max(peak, v)
        dd = max(dd, peak - v)
        if peak > 0:
            ddp = max(ddp, (peak - v) / peak * 100)
    return dd, ddp


def per_unit_cash(trades: list[dict]) -> tuple[float | None, float | None]:
    """The average cash to open, and to close or settle, ONE unit of the position (all legs together, at the fills, before
    commissions): positive is cash received, negative cash paid. A trader's "average debit" and "average payout"."""
    rows = [(float(t["entry_cash"]) / float(t["units"]), float(t["exit_cash"]) / float(t["units"])) for t in trades
            if t.get("entry_cash") is not None and t.get("exit_cash") is not None and float(t.get("units") or 0) > 0]
    if not trades or len(rows) != len(trades):
        return None, None
    return sum(a for a, _ in rows) / len(rows), sum(b for _, b in rows) / len(rows)


def figures(plan: S.Backtest, trades: list[dict], equity: list[tuple[str, float]], underlying: dict | None) -> dict:
    pnl = [float(t["pnl"]) for t in trades]
    cash_in, cash_out = per_unit_cash(trades)
    underlying = underlying or {}
    wins, losses = [p for p in pnl if p > 0], [p for p in pnl if p < 0]
    # trades that overlap are tested on their per-session sums (plan/stats.py); fewer than ten say nothing about how far the average may be off
    mi = stats.trade_mean_interval(trades) if len(trades) >= RANGE_FROM else None
    comm = sum(float(t.get("commissions") or 0) for t in trades)
    slip = sum(_leg_slippage(l) for t in trades for l in t.get("legs") or [])
    dd, ddp = _drawdown(equity, plan.account.capital)
    ml = [t.get("max_loss") for t in trades]
    largest = None if (not trades or any(v is None for v in ml)) else max(float(t["max_loss"]) + _round_trip_commission(t) for t in trades)
    past = beyond_max_loss(trades)
    most = [x for t in trades if (x := float(t.get("gain_past_most") or 0)) > BEYOND]
    reasons: dict = {}
    for t in trades:
        w = exit_words(t)
        reasons[w] = reasons.get(w, 0) + 1
    multi = len(plan.alternatives()) > 1
    dte: dict = {}
    for t in trades:
        d0 = date.fromisoformat(t["entry_date"])
        for l in t.get("legs") or []:
            if l.get("kind") != "option" or not l.get("expiration"):
                continue
            key = f"{_label_of(plan, t)}.{l['id']}" if multi else l["id"]
            n = str((date.fromisoformat(l["expiration"]) - d0).days)
            dte.setdefault(key, {})
            dte[key][n] = dte[key].get(n, 0) + 1
    out = {
        "trades": len(trades), "winners": len(wins), "losers": len(losses),
        "win_rate_percent": 100 * len(wins) / len(trades) if trades else None,
        "net_pnl": sum(pnl) if trades else None, "average_pnl": sum(pnl) / len(pnl) if pnl else None,
        "median_pnl": statistics.median(pnl) if pnl else None, "best_pnl": max(pnl) if pnl else None, "worst_pnl": min(pnl) if pnl else None,
        "average_winner": sum(wins) / len(wins) if wins else None, "average_loser": sum(losses) / len(losses) if losses else None,
        "profit_factor": (sum(wins) / -sum(losses)) if losses else None,
        "average_pnl_interval_95": [mi["low"], mi["high"]] if mi and mi["low"] is not None else None, "t_stat": mi["t"] if mi else None, "p_value": mi["p_value"] if mi else None,
        "total_costs": comm + slip if trades else None, "commissions": comm if trades else None, "slippage": slip if trades else None,
        "return_percent": 100 * sum(pnl) / plan.account.capital if trades else None,
        "max_drawdown_dollars": dd, "max_drawdown_percent": ddp,
        "largest_max_loss": largest, "largest_realized_loss": -min(losses) if losses else None,
        "trades_beyond_max_loss": len(past), "largest_loss_beyond_max": round(max(x for x, _ in past), 2) if past else None,
        "trades_beyond_max_gain": len(most), "gain_beyond_max_left_out": round(sum(most), 2) if most else None,
        **thin_fills(plan.costs, trades),
        "average_units": sum(float(t["units"]) for t in trades) / len(trades) if trades else None,
        "average_entry_cash_per_unit": cash_in, "average_exit_cash_per_unit": cash_out,
        "exit_reasons": reasons, "days_to_expiration_used": dte,
        "underlying_change_percent": underlying.get("change_percent"), "underlying_first_close": underlying.get("first_close"),
        "underlying_last_close": underlying.get("last_close"), "underlying_change_per_100_shares": underlying.get("change_per_100_shares"),
    }
    if multi:
        out["by_position"] = []
        for pos in plan.alternatives():
            ts = [t for t in trades if _label_of(plan, t) == pos.label]
            p = [float(t["pnl"]) for t in ts]
            out["by_position"].append({"label": pos.label, "trades": len(ts), "net_pnl": sum(p) if ts else None,
                                       "win_rate_percent": 100 * sum(1 for x in p if x > 0) / len(p) if p else None})
    return out


BEYOND = 0.005  # a loss counts as beyond the maximum when it is more than half a cent past it, and a gain likewise
CENT = 0.01  # the smallest step of an option's price


def thin_fills(costs: S.Costs, trades: list[dict]) -> dict:
    """Fills whose slippage is less than the smallest step of an option's price (V15): 3% of a price under $0.34 is less than a cent, which no real
    order can lose. How many of the option fills made with slippage they are, how many of these fills are between two whole cents, and what the same
    trades make in all when every fill is at least a cent worse than its recorded price (never below zero). The plan's own arithmetic stays the
    headline; `costs.slippage_at_least` 0.01 makes this one it."""
    fills = thin = odd = 0
    net = 0.0
    for t in trades:
        more_in = more_out = 0.0
        for l in t.get("legs") or []:
            if l.get("kind", "option") != "option":
                continue
            shares = float(l.get("contracts") or 0) * float(l.get("multiplier") or 100)
            for when, buys in (("entry", l.get("side") == "buy"), ("exit", l.get("side") != "buy")):
                fill, took = l.get(f"{when}_price"), l.get(f"{when}_print") if l.get("price_source") == "trade_print" else l.get(f"{when}_{'ask' if buys else 'bid'}")
                if fill is None or took is None or (when == "exit" and l.get("exit_reason") in SETTLED):
                    continue  # a settlement is no order
                fills += 1
                odd += abs(fill * 100 - round(fill * 100)) > 1e-6
                short = CENT - abs(fill - took)
                if short > 1e-9:
                    thin += 1
                    more = (short if buys else min(short, fill)) * shares
                    more_in, more_out = more_in + more * (when == "entry"), more_out + more * (when == "exit")
        # what was left out past the most the position can be worth pays for a worse exit first
        net += float(t["pnl"]) - more_in - max(0.0, more_out - float(t.get("gain_past_most") or 0))
    if not (costs.slippage_percent or costs.slippage_dollars) or not trades:
        return {"option_fills": fills, "fills_under_a_cent": None, "fills_between_cents": None, "net_pnl_at_least_a_cent": None}  # no slippage was asked for
    return {"option_fills": fills, "fills_under_a_cent": thin, "fills_between_cents": odd, "net_pnl_at_least_a_cent": net if thin else None}


def thin_words(f: dict, costs) -> str:
    """The plain sentence about them, or ''. `costs`: the plan's, as a dict."""
    n, of, net, at = f.get("fills_under_a_cent"), f.get("option_fills"), f.get("net_pnl"), f.get("net_pnl_at_least_a_cent")
    if not n or net is None or at is None:
        return ""
    pc, more, odd = float(costs.get("slippage_percent") or 0), float(costs.get("slippage_dollars") or 0), int(f.get("fills_between_cents") or 0)
    said = f"{pc:g}%" + (f" plus {money(more)}" if more else "")
    return (f"On {n:,} of the {of:,} option fills the plan's slippage of {said} comes to less than one cent a share, the smallest step of an option's price, "
            f"so a real order would lose more there" + (f" ({odd:,} fills are between two whole cents, which no exchange takes)" if odd else "")
            + f". With at least one cent on every fill the same trades make {money(at)} instead of {money(net)}. The figures here keep the plan's own "
              "arithmetic; to have the other one as the result, write 0.01 under \"Least slippage\" in \"Change and run again\".")


def beyond_max_loss(trades: list[dict]) -> list[tuple[float, dict]]:
    """(by how much, the trade) for every trade that lost more than its maximum loss at expiration plus the commissions it paid.
    The maximum is a payoff at expiration; a position closed before that is closed at each leg's last recorded trade (not made
    at the same moment), made worse by the plan's slippage, and can lose more."""
    out = []
    for t in trades:
        if t.get("max_loss") is None:
            continue
        over = -float(t["pnl"]) - (float(t["max_loss"]) + _round_trip_commission(t))
        if over > BEYOND:
            out.append((over, t))
    return out


def _round_trip_commission(t: dict) -> float:
    """The commissions of opening and closing the position (what `max_loss`, a payoff at expiration, leaves out)."""
    return float(t.get("commissions") or 0)


def _label_of(plan: S.Backtest, t: dict) -> str:
    name = str(t.get("strategy") or "")
    if name in {p.label for p in plan.alternatives()}:  # run() renames a trade's strategy to its position's label
        return name
    try:
        return plan.alternatives()[int(name[1:name.index("g")])].label
    except (ValueError, IndexError):
        return "?"


# ----------------------------------------------------------------------------- the record
def _clean(o):
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple, set)):
        return [_clean(v) for v in o]
    if isinstance(o, float):
        return o if math.isfinite(o) else None
    if isinstance(o, (str, int, bool)) or o is None:
        return o
    if isinstance(o, date):
        return o.isoformat()
    try:
        import numpy as np
        if isinstance(o, np.generic):
            return _clean(o.item())
    except Exception:  # noqa: BLE001
        pass
    return str(o)


def money(x: float) -> str:
    return f"-${abs(x):,.2f}" if x < 0 else f"${x:,.2f}"


def _reading(plan: S.Backtest, cov: dict | None = None) -> tuple[str, list, list]:
    """The plain-English reading from strata.plan.render. A reading that cannot be written is said, never replaced by another text.
    `cov` gives the price source the run decided (strata.plan.prices reads the store for it), so that the reading says that one."""
    said = {"price_mode": (cov["mode"], cov["why"])} if cov else None
    try:
        return render.sentence(plan, said), render.parts(plan, said), render.conventions(plan, said)
    except Exception as e:  # noqa: BLE001
        return f"(The plain-English reading of this backtest plan could not be written: {type(e).__name__}: {e}.)", [], []


def _underlying_change(store, sym: str, start: date, end: date) -> dict | None:
    """What the underlying itself did over the tested period, close of the first session to close of the last (the price
    alone: no dividends), for setting a result against simply holding the shares."""
    import polars as pl
    d = store.read_daily(sym).filter((pl.col("date") >= start) & (pl.col("date") <= end) & pl.col("close").is_not_null())
    if d.height < 2:
        return None
    a, b = float(round(d["close"][0], 4)), float(round(d["close"][-1], 4))
    if not a:
        return None
    return {"change_percent": (b / a - 1) * 100, "first_close": a, "last_close": b, "change_per_100_shares": round(100 * (b - a), 2)}


def _strike_skip_words(skipped: list[dict], verb: str) -> str:
    """The moments skipped for a strike that is not stored, in words: beyond the strikes downloaded (never downloaded, a fact of the
    store) apart from a gap inside them (a nearer strike MAY exist that is not stored: the median-spacing rule cannot tell). '' if none."""
    out_n = sum(s["count"] for s in skipped if s["reason"] in NEVER_DOWNLOADED)
    gap_n = sum(s["count"] for s in skipped if s["reason"] == STRIKE_IN_GAP)
    parts = []
    if out_n:
        parts.append(f"{out_n:,} entry moment{'s' if out_n != 1 else ''} {verb.replace('left out', 'were left out' if out_n != 1 else 'was left out')} "
                     "because the strike asked for was never downloaded for that session")
    if gap_n:
        parts.append(f"{gap_n:,} entry moment{'s' if gap_n != 1 else ''} {verb.replace('left out', 'were left out' if gap_n != 1 else 'was left out')} "
                     "because the strike asked for falls in a gap of the strikes stored for that session (a nearer strike may exist that is not stored)")
    return "; ".join(parts)


def _headline(plan: S.Backtest, cov: dict, f: dict, prices: str, status: str, skipped: list[dict], n_moments: int, opened: int = 0) -> str:
    """The result in one sentence. `opened`: positions that were opened and have no exit price: no trades, and no skipped moments either (V14)."""
    from strata.plan.insight import opened_words
    head = f"{plan.symbol}, {cov['start']} to {cov['end']}"
    if cov.get("shorter"):
        head = (f"{plan.symbol}, tested only from {cov['start']} to {cov['end']} (the plan asked for {_iso(plan.period.start) or 'the start of the history'} to "
                f"{_iso(plan.period.end) or 'the end of the history'}; the {cov['what']} are stored for those dates only)")
    if prices == "modeled":
        head += " on THEORETICAL option prices from a volatility estimate, not recorded ones"
    if status == "empty":
        if not n_moments:
            return f"{head}: no trade, because no session met the entry conditions."
        top = max(skipped, key=lambda s: s["count"]) if skipped else None
        if opened:
            left = n_moments - opened
            return (f"{head}: no trade was completed: {opened_words(opened)}"
                    + ("" if left <= 0 else f"; the other {f'{left} entry moments were' if left > 1 else 'entry moment was'} skipped"
                       + (f", {'most often ' if left > 1 else ''}because {top['reason']}{'' if left == 1 else ' (' + str(top['count']) + ')'}" if top else "")) + ".")
        if n_moments == 1:  # "all 1 entry moments were skipped" (users r1, polish)
            return f"{head}: no trade: its only entry moment was skipped" + (f", because {top['reason']}." if top else ".")
        return f"{head}: no trade: all {n_moments} entry moments were skipped" + (f", most often because {top['reason']} ({top['count']})." if top else ".")
    net = f["net_pnl"]
    word = "net profit" if net > 0 else "net loss" if net < 0 else "net result"
    gap_words = _strike_skip_words(skipped, "left out")
    gap_words = f" {gap_words[0].upper()}{gap_words[1:]} (see the notes)." if gap_words else ""
    if opened:
        gap_words += f" {opened_words(opened, more=True)} (see the notes)."
    # a run without costs says so: "after $0.00 of costs" reads as if costs had been counted (V13 fix 4, w2-R2 patch 3)
    return (f"{head}: {f['trades']:,} trade{'s' if f['trades'] != 1 else ''}, {f['win_rate_percent']:.1f}% profitable, {word} of {money(abs(net)) if net else '$0.00'} "
            + (f"after {money(f['total_costs'])} of costs" if f['total_costs'] else
               "with no costs assumed (commissions and slippage would lower it; the analysis gives the costs at which it would break even "
               "where they can be worked out)" if net >= 0 else "with no costs assumed (commissions and slippage would only add to the loss)")
            + f" (average {money(f['average_pnl'])} a trade).{gap_words}")


def early_closes(plan: S.Backtest, cov: dict, pre: list[tuple[dict, str]], absent: list[dict], opened: list[dict]) -> dict:
    """The record's "early_closes" block (V12 convention, section 5): the policy, the early-close sessions of the tested period,
    the entries not taken because of an early close, and the positions whose exit was moved to that session's close."""
    days = [d for d in cal.trading_days(cov["start"], cov["end"]) if closes_early(d)]
    not_taken = sum(1 for _, why in pre if "closes early" in why) + len(absent)
    moved = sum(1 for t in opened if (t.get("plan_check") or {}).get("exit_moved_to_close"))
    return {"policy": early_policy(plan), "sessions_in_period": len(days), "entries_not_taken": not_taken, "exits_moved_to_close": moved}


def _dividends_not_known(symbol: str, days: list[date], first: date, last: date) -> str | None:
    """Why the ex-dividend dates stored (`days`, sorted) cannot tell whether one fell between `first` and `last`: there are none, or they stop
    (or begin) further from those days than one dividend usually is from the next. None when they can."""
    from strata.plan.insight import day_words
    if not days:
        return f"the store holds no dividends of {symbol}"
    apart = [(b - a).days for a, b in zip(days, days[1:])]
    due = timedelta(days=int(0.9 * (statistics.median(apart) if apart else 91)))  # a quarter when a single one is stored; they come a few days early at times
    if last > days[-1] + due:
        return f"the dividends stored for {symbol} end on {day_words(days[-1].isoformat())}"
    if first < days[0] - due:
        return f"the dividends stored for {symbol} begin on {day_words(days[0].isoformat())}"
    return None


def dividends_left_out(plan: S.Backtest, trades: list[dict], store) -> dict:
    """The record's "dividends_left_out" block (V13, section 8). The engine pays no dividend on shares held in a position, so a
    trade's profit leaves out what the holder of its shares received (long) or owed (short) on every ex-dividend date it held them
    over: shares held at the close of the session before the ex-date, as a holder of record. Worked out here from the store's
    corporate actions so that the record says how much is missing; no figure includes it. Where the store does not hold the dividends of
    the days the shares were held, `unknown` says why, and what is not known is None and never 0 (V14, defect A11)."""
    out = {"counted_in_figures": False, "trades": 0, "ex_dates": 0, "dollars": 0.0, "examples": []}
    stock = [(t, l) for t in trades for l in (t.get("legs") or []) if l.get("kind") == "stock" and l.get("contracts")]
    if not stock or store is None:
        return out
    try:
        ca = store.read_corporate_actions(plan.symbol)
        divs = sorted((r["ex_date"], float(r["amount"])) for r in ca.iter_rows(named=True) if r.get("action") == "dividend" and r.get("amount"))
    except Exception:  # noqa: BLE001 - a file that cannot be read holds no dividend that could be named
        divs = []
    nights = [(t, a, b) for t, l in stock for a, b in [(_session_of(t.get("entry_ts")), _session_of(l.get("exit_ts") or t.get("exit_ts")))] if a and b and a < b]
    why = _dividends_not_known(plan.symbol, [d for d, _ in divs], min(a for _, a, _ in nights), max(b for *_, b in nights)) if nights else None
    hit: set = set()
    for t, l in stock:
        t0, t1 = int(t.get("entry_ts") or 0), int(l.get("exit_ts") or t.get("exit_ts") or 0)
        if not t0 or not t1:
            continue
        sign = 1 if l.get("side") == "buy" else -1
        shares = abs(float(l["contracts"])) * float(l.get("multiplier") or 1.0)
        for ex, amt in divs:
            prev = cal.prev_trading_day(ex)  # the holder of record is who held the shares at that session's close
            prev_close = int(cal.session_bounds(prev)[1].timestamp())
            if t0 <= prev_close < t1:
                usd = sign * shares * amt
                out["dollars"] += usd
                hit.add((t.get("id"), ex))
                if len(out["examples"]) < EXAMPLES:
                    out["examples"].append({"trade": t.get("id"), "ex_date": ex.isoformat(), "shares": sign * shares, "per_share": amt, "dollars": round(usd, 2)})
    out["trades"] = len({k[0] for k in hit})
    out["ex_dates"] = len({k[1] for k in hit})
    out["dollars"] = round(out["dollars"], 2)
    if why:
        out |= {"unknown": why, "trades_with_shares": len({t.get("id") for t, *_ in nights})} | ({} if hit else {"trades": None, "ex_dates": None, "dollars": None})
    return out


MISSING_LISTED = 5000  # the most missing (session, contract) pairs a record lists


def _session_of(ts) -> date | None:
    return None if ts is None else cal.to_et(int(ts) * 1_000_000_000).date()


def needed_pairs(plan: S.Backtest, t: dict, last_stored: date | None, unresolved: bool = False) -> list[tuple[date, date, str, float]]:
    """(session, expiration, right, strike) of every (session, contract) pair a trade was held through (V12 convention,
    section 1): for each option leg, every session from the entry session through the session on which the position was
    closed, or, for a leg settled at expiration, through the last session on or before its expiration. A position with no
    exit price is followed to the last stored session."""
    out = []
    entry = date.fromisoformat(str(t["entry_date"])[:10])
    for l in t.get("legs") or []:
        if l.get("kind", "option") != "option" or not l.get("expiration"):
            continue
        exp = date.fromisoformat(str(l["expiration"])[:10])
        last_session = _session_on_or_before(exp)
        settled = bool(l.get("exit_basis")) or (l.get("exit_reason") or "") in SETTLED or (l.get("exit_reason") or "") in ("expired", "early_assigned")
        if unresolved:
            end = last_stored or entry
        elif settled:
            end = last_session
        else:
            end = _session_of(l.get("exit_ts") or t.get("exit_ts")) or entry
        end = min(end, last_session)
        for d in cal.trading_days(entry, end):
            out.append((d, exp, str(l.get("right") or "")[:1].upper(), float(l["strike"])))
    return out


def contract_days(plan: S.Backtest, trades: list[dict], unresolved: list[dict], store, cov: dict) -> dict:
    """The record's "coverage" block: how many (session, contract) pairs the trades (and the positions without an exit price)
    were held through, and which of them are not in the store's option-bar index (never downloaded: nothing is known about
    them). Pairs are looked up by session, expiration, right and strike; a missing one is named by its OCC symbol."""
    import polars as pl
    from strata.data.providers.sources import occ_symbol
    rows, owner = [], []
    for k, (t, unres) in enumerate([(t, False) for t in trades] + [(t, True) for t in unresolved]):
        for p in needed_pairs(plan, t, cov.get("last"), unres):
            rows.append(p)
            owner.append(k)
    if not rows:
        return {"pairs_needed": 0, "pairs_missing": 0, "trades_affected": 0, "missing": [], "truncated": False}
    need = pl.DataFrame({"date": [r[0] for r in rows], "expiration": [r[1] for r in rows], "right": [r[2] for r in rows],
                         "strike": [round(r[3], 3) for r in rows], "owner": owner})
    ds = store.option_dataset(plan.symbol, "trade", res="1m")
    idx = store.option_bar_index(plan.symbol, dataset=ds) if ds is not None else pl.DataFrame()
    if idx.is_empty():
        have = pl.DataFrame({"date": [], "expiration": [], "right": [], "strike": []},
                            schema={"date": pl.Date, "expiration": pl.Date, "right": pl.String, "strike": pl.Float64})
    else:
        have = idx.select("date", "expiration", pl.col("right").str.to_uppercase().str.slice(0, 1), pl.col("strike").round(3)).unique()
    # a pair is counted once however many trades hold it; the trades affected are counted apart
    miss = need.join(have, on=["date", "expiration", "right", "strike"], how="anti")
    pairs = sorted({(d, e, r, k) for d, e, r, k in miss.select("date", "expiration", "right", "strike").iter_rows()})
    needed = need.select("date", "expiration", "right", "strike").unique().height
    listed = [[d.isoformat(), occ_symbol(plan.symbol, e, r, k)] for d, e, r, k in pairs[:MISSING_LISTED]]
    return {"pairs_needed": needed, "pairs_missing": len(pairs), "trades_affected": int(miss["owner"].n_unique()) if miss.height else 0,
            "missing": listed, "truncated": len(pairs) > MISSING_LISTED}


USUAL_BAND_PCT, USUAL_BAND_DAYS = 2.0, 7  # the band of strikes and the expirations a download of whole sessions asks for (OptionBarSource.bulk_contracts)


def entries_not_recorded(plan: S.Backtest, opened: list[dict], store) -> int:
    """How many of these positions were entered on an option the store holds without saying when it was asked for, where a download
    of whole sessions would not have asked for it: a strike outside the band around the previous close and the open, or an expiration
    more than a week out. Only a question asked at some moment of the day explains such a row, and that moment may lie after the entry
    (V14, defect A1; rows written since then hold it: store.ASKED_SCHEMA). A wider archive explains its own strikes: a strike
    is not doubted when that expiration's stored strikes reach as far from the previous close on the other side too."""
    import polars as pl
    from strata.data.providers.sources import STRIKE_STEP, SourceError, session_strikes
    from strata.data.store import MarketStore
    rows = [(k, date.fromisoformat(str(t["entry_date"])[:10]), date.fromisoformat(str(l["expiration"])[:10]), str(l.get("right") or "")[:1].upper(), round(float(l["strike"]), 3))
            for k, t in enumerate(opened) for l in t.get("legs") or [] if l.get("kind", "option") == "option" and l.get("expiration")]
    ds = store.option_dataset(plan.symbol, "trade", res="1m")
    if not rows or ds is None or store.descriptor(ds).get("complete_chain"):
        return 0
    need = pl.DataFrame(rows, schema={"k": pl.Int64, "date": pl.Date, "expiration": pl.Date, "right": pl.String, "strike": pl.Float64}, orient="row")
    idx = store.option_bar_index(plan.symbol, dataset=ds).with_columns(pl.col("strike").round(3))
    doubt = need.join(idx.filter(pl.col("asked_ts").is_null()).select("date", "expiration", "right", "strike"), on=["date", "expiration", "right", "strike"], how="semi")
    # most strikes lie within the band around the previous close, whatever the open was: only the others are looked at one by one (before a
    # split the stored closes are not the prices of the day, so there all of them are)
    daily, actions = store.read_daily(plan.symbol), store.read_corporate_actions(plan.symbol)
    split = actions.filter((pl.col("action") == "split") & pl.col("ratio").is_not_null())["ex_date"].max()
    near = ((pl.col("strike") - pl.col("ref")).abs() <= pl.col("ref") * USUAL_BAND_PCT / 100) & ((pl.col("expiration") - pl.col("date")).dt.total_days() <= USUAL_BAND_DAYS)
    doubt = (doubt.sort("date").join_asof(daily.select("date", pl.col("close").alias("ref")).sort("date"), on="date", strategy="backward", allow_exact_matches=False)
             .filter(~(near & (pl.lit(split is None) | (pl.col("date") >= (split or date.min)))).fill_null(False)))
    if doubt.is_empty():
        return 0
    ends = {(d, e): (a, b) for d, e, a, b in idx.join(doubt.select("date", "expiration").unique(), on=["date", "expiration"], how="semi")
            .filter(pl.col("asked_ts").fill_null(0) == 0).group_by("date", "expiration").agg(pl.col("strike").min().alias("a"), pl.col("strike").max().alias("b")).iter_rows()}
    step, bands, found = STRIKE_STEP.get(plan.symbol, 1.0), {}, set()
    once = SimpleNamespace(read_daily=lambda _sym: daily, read_corporate_actions=lambda _sym: actions)  # each file is read once for all the sessions
    once.split_factor = lambda sym, d: MarketStore.split_factor(once, sym, d)
    for k, d, e, _r, strike, _ref in doubt.iter_rows():
        if d not in bands:
            try:
                lo, hi, info = session_strikes(once, plan.symbol, d, USUAL_BAND_PCT, step)
                bands[d] = lo, hi, info["previous_close"]
            except SourceError:
                bands[d] = None  # no daily history before the session: the band cannot be worked out, so nothing is said
        if bands[d] is None:
            continue
        lo, hi, ref = bands[d]
        a, b = ends[(d, e)]
        reach = min(ref - a, b - ref)  # how far this expiration's strikes go on both sides
        usual = (e - d).days <= USUAL_BAND_DAYS and lo <= strike <= hi
        if not usual and not (reach >= ref * 0.01 and abs(strike - ref) <= reach + step):
            found.add(k)
    return len(found)


def _not_recorded_note(n: int, of: int) -> str:
    who = f"{n} of the {of:,} entries use" if of > 1 and n > 1 else f"1 of the {of:,} entries uses" if of > 1 else "The one entry uses"
    return (f"{who} an option outside what is usually downloaded for a session (strikes near the previous close and the open, expirations up to a week out), and the "
            "store does not say when that option was asked for. It may be stored only because the price went there later in the day, which nobody "
            "could have known at the entry. Options downloaded from now on are stored with that moment.")


def other_expirations(plan: S.Backtest, trades: list[dict], stored) -> tuple[int, list[str]]:
    """(legs looked at, the ones filled with another expiration) over the legs that do not ask for an exact expiration: the
    engine takes the nearest stored expiration that has traded by the entry time, and the plan's rule (strata.plan.prices.taken)
    names one stored expiration for the session. Where they differ the leg holds a contract the plan did not ask for."""
    n, bad = _other_expirations(plan, trades, stored)
    return n, [msg for _, _, msg in bad]


def _other_expirations(plan: S.Backtest, trades: list[dict], stored) -> tuple[int, list[tuple[dict, int | None, str]]]:
    """`other_expirations`, with each leg filled with another expiration as (its trade, the days out the plan's rule gives or
    None, the words)."""
    by_label = {p.label: p for p in plan.alternatives()}
    n, bad = 0, []
    for t in trades:
        pos = by_label.get(_label_of(plan, t)) or by_label.get(str(t.get("strategy")))
        if pos is None:
            continue
        d = date.fromisoformat(str(t["entry_date"])[:10])
        have = _stored_at(stored, d, _moment_of(plan, t)[2]).by_session.get(d) or frozenset()
        got = {str(l.get("id")): l for l in t.get("legs") or [] if l.get("kind", "option") == "option" and l.get("expiration")}
        for leg in pos.legs:
            days, _ = leg_days(leg.expiration, d)
            pick = engine_pick(leg.expiration, days) if days is not None else "exact"
            l = got.get(leg.id)
            if pick == "exact" or l is None:
                continue
            n += 1
            actual = (P._effective(date.fromisoformat(str(l["expiration"])[:10])) - d).days
            want = P.taken(have, days, pick, d)
            if want != actual:
                bad.append((t, want, f"{t.get('id')}: leg {leg.id} entered {d} expires {actual} days out; the plan's rule gives "
                                     + (f"{want} days out" if want is not None else "none of the stored expirations")))
    return n, bad


def _moment_of(plan: S.Backtest, t: dict) -> tuple[str, str, int]:
    """(position, date, New York minute) of the entry moment a trade was opened at, as the plan's moments are keyed."""
    sig = cal.to_et(int(t.get("signal_ts") or t["entry_ts"]) * 1_000_000_000)
    return _label_of(plan, t), sig.date().isoformat(), sig.hour * 60 + sig.minute


def _check(name: str, ok: bool, checked: int, failed: int, detail: str, examples=None) -> dict:
    return {"name": name, "ok": bool(ok), "checked": int(checked), "failed": int(failed), "detail": detail, "examples": list(examples or [])[:EXAMPLES]}


def _default_auditor():
    from strata.plan import audit  # written independently of this file, at the same time
    return audit.audit


def run(plan: S.Backtest, store=None, auditor=None, calculators=None) -> dict:
    """The record of a backtest plan (`_run`); what the store holds for it is read once."""
    store = _store(store)
    _RUNNING.held = [plan, store, None]
    try:
        return _run(plan, store, auditor, calculators)
    finally:
        _RUNNING.held = None


def _run(plan: S.Backtest, store=None, auditor=None, calculators=None) -> dict:
    """The record of a backtest plan (see the module docstring). Raises validate.PlanError for a plan that cannot be run as
    written and CompileDefect when the compiled configuration does not say what the plan says."""
    from strata.engine.engine import run_backtest
    from strata.plan import result as RS
    V.require(plan)
    store = _store(store)
    problems = refusals(plan, store)
    if problems:
        raise PlanError(problems)
    cov = _coverage(plan, store)
    _require_scope(cov)
    reading, parts, conventions = _reading(plan, cov)
    t0 = time.time()
    mo = moments(plan, store, calculators)
    t1 = time.time()
    mlist = mo["moments"]
    rec: dict = {
        "kind": "backtest", "plan": RS.plan_json(plan), "reading": reading, "parts": parts, "assumptions": list(plan.assumptions), "conventions": conventions,
        "prices": {"used": cov["mode"], "why": cov["why"]},
        "period": {"asked": {"start": _iso(plan.period.start), "end": _iso(plan.period.end)},
                   "tested": {"start": cov["start"].isoformat(), "end": cov["end"].isoformat(), "sessions": mo["sessions_in_period"]}, "note": cov.get("note")},
        "seconds": {"moments": round(t1 - t0, 3), "engine": 0.0, "audit": 0.0},
    }
    entries = {"sessions_in_period": mo["sessions_in_period"], "sessions_meeting_conditions": mo["sessions_meeting_conditions"], "not_evaluable": mo["not_evaluable"],
               "moments": len(mlist), "trades": 0, "skipped": [], "per_position": mo["per_position"]}
    rec["entries"] = entries
    if not mo["agree"]:
        # V11, after the evaluation: the failed check carries no count that could be read as "N of M checked". `checked` was the
        # first calculation's own count of moments (the value in dispute) and `failed` a count of differences, not of moments:
        # nothing is counted as checked, and the number of differences is said as such in the detail. The headline says where
        # the first difference lies in plain words (strata.plan.result.withheld_headline), with no value of either calculation.
        # Its method (METHOD_MOMENTS) says only what was done: nothing is compiled, read back, run or audited.
        n = len(mo["differences"])
        rec.update(status="withheld", figures={}, notes=["The two calculations of the entry moments must agree session for session before anything is run. "
                                                         "This disagreement is a defect to report, not a result."],
                   check={"method": METHOD_MOMENTS, "agree": False, "checks": [_check("the two calculations of the entry moments agree", False, 0, n,
                                                                                       f"they pick different sessions or minutes ({n} difference{'s' if n != 1 else ''} between "
                                                                                       "the two calculations; the examples hold the values of both)", mo["differences"][:EXAMPLES])]},
                   _trades=[], _raw={"moments": mlist, "config": None, "equity": [], "differences": mo["differences"][:50]})
        rec["headline"] = RS.withheld_headline(rec)
        return _clean(rec)
    checks = [_check("the two calculations of the entry moments agree", True, len(mlist), 0, "both programs select the same sessions and the same minutes")]
    # V12: a leg that does not ask for an exact expiration, on a session whose index holds the one the plan's rule gives, which
    # had not traded by the entry minute: the engine takes another stored expiration. Such a moment is skipped before the run,
    # with its reason, and the engine is run again (at most LATE_ROUNDS times); a leg still filled with another expiration
    # after that fails the check below, and the result is withheld.
    late: set = set()
    engine_seconds = 0.0
    for again in range(LATE_ROUNDS + 1):
        kept = [m for m in mlist if (m["position"], m["date"], int(m["minute"])) not in late]
        groups, pre = schedule(plan, kept, cov["engine_end"], cov.get("stored"), _listed(store, plan.symbol, cov["mode"]))
        trades: list[dict] = []
        unresolved: list[dict] = []  # engine 7.1.0: positions with no exit price when the stored data ended; in no figure
        equity: list = []
        cfg = None
        diag: dict = {}
        if groups:
            cfg = compile(plan, kept, store)
            diffs = read_back(plan, cfg, kept, store)
            if diffs:
                raise CompileDefect(diffs)
            t2 = time.time()
            res = run_backtest(cfg, store, record_paths=False, sessions={date.fromisoformat(d) for g in groups.values() for d in g}, keep_every_skip=True)
            engine_seconds += time.time() - t2
            trades = [_clean(t) for t in res.trades]
            unresolved = [_clean(t) for t in getattr(res, "unresolved", None) or []]
            diag = res.diagnostics
            if not res.daily.is_empty():
                equity = [[d.isoformat(), float(e)] for d, e in zip(res.daily["date"].to_list(), res.daily["equity"].to_list())]
        if again == LATE_ROUNDS or cov.get("stored") is None or not inexact(plan):
            break
        more = {_moment_of(plan, t) for t, want, _ in _other_expirations(plan, trades + unresolved, cov["stored"])[1] if want is not None} - late
        if not more:
            break
        late |= more
    pre = pre + [(m, NOT_TRADED_BY_ENTRY) for m in mlist if (m["position"], m["date"], int(m["minute"])) in late]
    rec["seconds"]["engine"] = round(engine_seconds, 3)
    if cfg is not None:
        checks.append(_check("the engine configuration read back equals the plan", True, len(cfg["strategies"]), 0,
                             "every leg, expiration, exit, size, cost and entry moment of the configuration was read back into plan terms and matches"))
    # every moment: a trade, or skipped with a reason
    label_of = {f"p{pi}": p.label for pi, p in enumerate(plan.alternatives())}
    by_moment = {(m["position"], m["date"], int(m["minute"])): m for m in mlist}
    traded, outside = set(), []
    for t in trades + unresolved:
        lab = _label_of(plan, t)
        sig = cal.to_et(int(t.get("signal_ts") or t["entry_ts"]) * 1_000_000_000)
        k = (lab, sig.date().isoformat(), sig.hour * 60 + sig.minute)
        # the record names the plan's position, as the reader and the audit know it; the engine's own name is kept beside it
        t["engine_strategy"], t["strategy"] = t.get("strategy"), lab
        t["plan_check"] = {"position": lab, "moment": {"position": k[0], "date": k[1], "minute": k[2]}, "credit": bool(t.get("credit"))}
        pos_of = next((p for p in plan.alternatives() if p.label == lab), None)
        if pos_of is not None and exit_moved_to_close(plan, pos_of, {"date": k[1], "minute": k[2]}):
            t["plan_check"]["exit_moved_to_close"] = True  # "exit_at_close": its exit time does not exist on its exit session
        x = plan.exits
        if t.get("exit_reason") == "expiration" and not x.hold_to_expiration and x.time is not None and not x.on_expiration_day:
            # its options expired on a session before the one of the plan's time exit (an entry on a Friday of "this week's Friday
            # expiration, out at the next session's close"): settled, as every option still open at its expiration is
            planned = cal.next_trading_day(sig.date(), x.sessions_later) if x.sessions_later else sig.date()
            exps = [date.fromisoformat(str(l["expiration"])[:10]) for l in t.get("legs") or [] if l.get("kind", "option") == "option" and l.get("expiration")]
            if exps and _session_on_or_before(min(exps)) < planned:
                t["plan_check"]["expired_before_time_exit"] = True
        if k not in by_moment or k in traded or t.get("fill_delay_seconds"):
            outside.append(f"{t['id']}: {k[1]} {hhmm(k[2])}")
        traded.add(k)
    reasons: dict = defaultdict(list)
    for m, why in pre:
        reasons[why].append(m["date"])
    absent = mo.get("absent") or []
    for m in absent:  # an entry time that does not exist on an early-close session: no moment, said with the policy
        reasons[f'the entry time does not exist on this session, which closes early, at 13:00 (the plan\'s early-close policy is "{early_policy(plan)}"'
                + (", the default" if plan.early_close is None else "") + ")"].append(m["date"])
    accounted = set(traded) | {(m["position"], m["date"], int(m["minute"])) for m, _ in pre}
    for s in diag.get("skipped_signals") or []:
        sig = cal.to_et(int(s["signal_t"]) * 1_000_000_000)
        name = str(s.get("strategy") or "")
        k = (label_of.get(name[:name.index("g")] if "g" in name else name, "?"), sig.date().isoformat(), sig.hour * 60 + sig.minute)
        if k in accounted or k not in by_moment:
            continue
        accounted.add(k)
        why = plain_reason(s.get("kind", ""), s.get("reason", ""), _max_open(plan))
        if why == "no contract with that expiration" or why in SIDE_NOT_STORED.values():  # said with what the store's index holds (V12 convention, section 7)
            why = index_reason(plan, cov.get("stored"), k[0], date.fromisoformat(k[1]), k[2]) or why
        reasons[why].append(k[1])
    lost = int(diag.get("signals_not_kept") or 0)
    for k in by_moment:
        if k not in accounted:
            # with skipped signals the engine did not keep, a moment without one may be one of them: its reason is not known, and
            # it is not said to be a moment the engine never reached
            reasons[UNKNOWN_SKIP if lost else "the engine never reached this moment (no underlying price bar ends at that minute)"].append(k[1])
    skipped = sorted(({"reason": r, "count": len(v), "examples": sorted(set(v))[:EXAMPLES]} for r, v in reasons.items()), key=lambda x: -x["count"])
    entries["trades"] = len(trades)
    entries["skipped"] = skipped
    n_skip = sum(s["count"] for s in skipped)
    n_open = len(trades) + len(unresolved)
    n_in = len(mlist) + len(absent)
    if absent:  # the entry times that do not exist on an early close are moments of the plan, each skipped with its reason
        entries["moments"] = n_in
        entries["entry_times_not_on_early_closes"] = len(absent)
    unknown = sum(s["count"] for s in skipped if s["reason"] == UNKNOWN_SKIP)  # a moment without a known reason is not accounted for
    checks.append(_check("every entry moment is a trade or skipped with a reason", n_in == n_open + n_skip and not outside and not unknown, n_in,
                         abs(n_in - n_open - n_skip) + len(outside) + unknown,
                         f"{len(mlist)} moments" + (f" and {len(absent)} entry time{'s' if len(absent) != 1 else ''} that do not exist on an early-close session" if absent else "")
                         + f" = {len(trades)} trades + " + (f"{len(unresolved)} without an exit price + " if unresolved else "") + f"{n_skip} skipped"
                         + (f"; {len(outside)} trades were not entered at one of the plan's moments" if outside else "")
                         + (f"; the reason of {unknown} skipped moment{'s' if unknown != 1 else ''} was not kept by the engine" if unknown else ""), outside))
    rec["early_closes"] = early_closes(plan, cov, pre, absent, trades + unresolved)
    rec["dividends_left_out"] = dividends_left_out(plan, trades, store)
    blocked = sum(s["count"] for s in skipped if s["reason"].startswith("a position was already open"))
    if plan.entry.max_open is None:
        checks.append(_check("no moment was skipped because a position was still open (the plan gives no `max_open`, so positions must never overlap)", blocked == 0,
                             len(mlist), blocked, "the static checks should have asked for `max_open`" if blocked else "no overlap",
                             [d for s in skipped if s["reason"].startswith("a position was already open") for d in s["examples"]]))
    # the direction a `multiple` implies against what each trade was
    bad_dir = []
    for t in trades:
        imp = []
        if plan.exits.profit_target is not None and plan.exits.profit_target.multiple is not None:
            imp.append(("profit_target", plan.exits.profit_target.multiple < 1))
        if plan.exits.stop_loss is not None and plan.exits.stop_loss.multiple is not None:
            imp.append(("stop_loss", plan.exits.stop_loss.multiple > 1))
        t["plan_check"]["multiple_implies_credit"] = {k: v for k, v in imp}
        t["plan_check"]["multiple_agrees"] = all(v == bool(t.get("credit")) for _, v in imp)
        if not t["plan_check"]["multiple_agrees"]:
            bad_dir.append(f"{t['id']}: {'credit' if t.get('credit') else 'debit'}")
    if any(r is not None and r.multiple is not None for r in (plan.exits.profit_target, plan.exits.stop_loss)):
        checks.append(_check("each trade was a credit or a debit as the plan's multiple of the entry price implies", not bad_dir, len(trades), len(bad_dir),
                             "a target below 1x or a stop above 1x the entry price is for a position sold for a credit; the reverse for one bought", bad_dir))
    capped = [t for t in trades if int(t["units"]) >= MAX_UNITS]
    checks.append(_check("no size was cut by the engine's cap on units", not capped, len(trades), len(capped), f"largest size taken: {max((int(t['units']) for t in trades), default=0)} units",
                         [t["id"] for t in capped]))
    ended = [t for t in trades if t.get("exit_reason") == "end_of_backtest"]
    checks.append(_check("every trade ended by a rule of the plan", not ended, len(trades), len(ended), "positions still open when the stored prices end are closed at the last "
                         "recorded prices, which the plan does not say" if ended else "no trade was closed by the end of the stored prices", [t["id"] for t in ended]))
    # every (session, contract) pair the trades were held through is in the store's index (V12 convention, section 1)
    if cov["mode"] == "intraday" and cfg is not None:
        rec["coverage"] = contract_days(plan, trades, unresolved, store, cov)
        c = rec["coverage"]
        m = c["pairs_missing"]
        # the moments that gave no trade because their strike was never downloaded are a gap of the store too: counted here, so that the
        # statement about the trades' contract-days is not read as "the store held everything the plan needed"
        c["entries_strike_not_stored"] = n_unstrike = sum(x["count"] for x in skipped if x["reason"] in STRIKE_SKIPS)
        if n_unsaid := entries_not_recorded(plan, trades + unresolved, store):
            c["entries_moment_not_recorded"] = n_unsaid
        unstrike_words = _strike_skip_words(skipped, "gave no trade")
        unstrike_words = f"; {unstrike_words} (see the skipped entries)" if unstrike_words else ""
        checks.append(_check("coverage", m == 0, c["pairs_needed"], m,
                             (f"{m:,} contract-day{'s' if m != 1 else ''} that these trades were held through {'are' if m != 1 else 'is'} not stored, so their exits "
                              "cannot be judged: fetch them and run again" if m else
                              f"every one of the {c['pairs_needed']:,} contract-days these trades were held through is in the store's index") + unstrike_words,
                             [f"{d} {o}" for d, o in c["missing"][:EXAMPLES]]))
    # a leg that does not ask for an exact expiration got the stored expiration the plan's rule gives, and no other (V12)
    if cov.get("stored") is not None and inexact(plan) and (trades or unresolved):
        n_legs, other = other_expirations(plan, trades + unresolved, cov["stored"])
        checks.append(_check("every leg's expiration is the one the plan asks for", not other, n_legs, len(other),
                             "a leg that asks for the expiration nearest to so many days (or the first on or after them, or the last on or before them) "
                             "was filled with the stored expiration that rule gives on the entry session" if not other else
                             "a leg was filled with another stored expiration than the plan's rule gives on the entry session (the one it gives had no "
                             "recorded trade at the entry time)", other))
    # the independent audit
    audit_out = None
    if trades:
        t3 = time.time()
        try:
            fn = auditor or _default_auditor()
            # the positions without an exit price, and the record's coverage block (for the audit to verify on its own), are handed
            # to the audit beside the trades, when it takes them
            try:
                params = inspect.signature(fn).parameters
                anykw = any(p.kind == p.VAR_KEYWORD for p in params.values())
                extra = {k: v for k, v in (("unresolved", unresolved), ("coverage", rec.get("coverage"))) if (k in params or anykw) and v is not None}
            except (TypeError, ValueError):
                extra = {}
            audit_out = fn(plan, trades, mlist, store=store, prices=cov["mode"], **extra)
        except ImportError as e:
            checks.append(_check("independent audit of the trades", False, len(trades), len(trades), f"the audit could not be run: {e}"))
        rec["seconds"]["audit"] = round(time.time() - t3, 3)
    f = figures(plan, trades, equity, _underlying_change(store, plan.symbol, cov["start"], cov["end"]))
    f["exit_kinds"] = _exit_kinds(trades, unresolved)
    f["late_price_exits"] = late_price_exits(trades)
    f["fill_slippage_per_share"] = fill_slippage_per_share(trades)
    f["trigger_basis"] = "recorded" if trades and all(t.get("trigger_basis") == "recorded" for t in trades) else (None if not trades else "mixed")
    if audit_out is not None:
        checks += [_check(c.get("name", "audit"), bool(c.get("ok")), c.get("checked") or 0, c.get("failed") or 0, c.get("detail", ""), c.get("examples")) for c in audit_out.get("checks") or []]
        per = audit_out.get("trades") or {}
        for t in trades:
            t["audit"] = per.get(t["id"], per.get(str(t["id"])))
        summ = audit_out.get("summary") or {}
        mism = [f"{k}: {f[k]} against {summ.get(k)}" for k in ("trades", "winners", "losers", "trades_beyond_max_loss", "trades_beyond_max_gain", "fills_under_a_cent",
                                                              "fills_between_cents") if k in summ and summ.get(k) != f[k]]
        for k in ("gain_beyond_max_left_out", "net_pnl_at_least_a_cent"):
            if k in summ and ((summ[k] is None) != (f[k] is None) or (f[k] is not None and abs(float(summ[k]) - float(f[k])) > 0.01 + 1e-9 * abs(float(f[k])))):
                mism.append(f"{k}: {f[k]} against {summ[k]}")
        if "largest_loss_beyond_max" in summ:
            x, y = summ["largest_loss_beyond_max"], f["largest_loss_beyond_max"]
            if (x is None) != (y is None) or (x is not None and abs(float(x) - float(y)) > 0.01):
                mism.append(f"largest_loss_beyond_max: {y} against {x}")
        if "net_pnl" in summ and not (summ["net_pnl"] is not None and f["net_pnl"] is not None and abs(float(summ["net_pnl"]) - float(f["net_pnl"])) <= 0.01 + 1e-9 * abs(float(f["net_pnl"]))):
            mism.append(f"net_pnl: {f['net_pnl']} against {summ.get('net_pnl')}")
        for k in ("average_entry_cash_per_unit", "average_exit_cash_per_unit"):  # the audit works them out from the legs' fills
            if summ.get(k) is not None and (f.get(k) is None or abs(float(summ[k]) - float(f[k])) > 0.01):
                mism.append(f"{k}: {f.get(k)} against {summ[k]}")
        # the largest fall of the account, which the audit can work out from the trades alone when none is held overnight
        for k, tol in (("max_drawdown_dollars", 0.01), ("max_drawdown_percent", 1e-4)):
            if summ.get(k) is not None and (f.get(k) is None or abs(float(summ[k]) - float(f[k])) > tol + 1e-9 * abs(float(f[k]))):
                mism.append(f"{k}: {f.get(k)} against {summ[k]}")
        # the costs: commissions from the plan's rate, and each fill's distance from the price it was taken from
        for k, mine in (("commissions", "commissions_recomputed"), ("slippage", "slippage_recomputed")):
            if summ.get(mine) is not None and (f.get(k) is None or abs(float(summ[mine]) - float(f[k])) > 0.01 + 1e-9 * abs(float(f[k]))):
                mism.append(f"{k}: {f.get(k)} against {summ[mine]}")
        # the audit's own failed checks are listed above already: this one is only about the figures
        checks.append(_check("the audit's figures equal the record's", not mism, len(trades), len(mism),
                             "the trades, winners, losers, net result, commissions, slippage, average cash to open and to close a unit, the trades "
                             "that lost more than their maximum loss at expiration, and (when no trade is held overnight) the largest fall of the "
                             "account, worked out independently"
                             + ("" if not mism else ": " + "; ".join(mism)), mism))
    ok = all(c["ok"] for c in checks)
    status = "withheld" if not ok else ("confirmed" if trades else "empty")
    notes = _notes(plan, cov, f, trades, diag, equity) + _engine_notes(trades, unresolved)
    if mo.get("in_shares"):
        from strata.plan.insight import day_words
        notes.append(f"{plan.symbol} was split since. A dollar amount in the conditions is meant in the shares of the day it is looked at, so there prices are taken as they were traded: "
                     + ", ".join(f"up to {day_words(until)} {x:g} times the adjusted price" for _, until, x in mo["in_shares"]) + ".")
    unstored = sum(x["count"] for x in skipped if x["reason"].startswith("no option trades are stored for an expiration"))
    if unstored:  # V12 convention, section 7: the sessions tested are the ones the store happens to hold the expiration for
        notes.append(f"On {unstored} of the {len(mlist)} entry moments the store holds no option trades of the expiration the plan asks for, so "
                     f"{'they give' if unstored != 1 else 'it gives'} no trade: the result covers only the sessions on which it does, and which "
                     "sessions those are was decided by what was downloaded, not by the plan.")
    unstrike = sum(x["count"] for x in skipped if x["reason"] in NEVER_DOWNLOADED)
    if unstrike:  # the same convention for a strike that lies outside the band of strikes downloaded for that session
        notes.append(f"On {unstrike} of the {len(mlist)} entry moments the strike the plan asks for lies outside the strikes stored for that session "
                     "(never downloaded), so no trade was taken: those sessions are left out because of what was downloaded, not because of the "
                     "plan or the market. They are often the sessions on which the price moved most, since the band of strikes was downloaded "
                     "around an earlier price; fetch those contracts and run again to include them.")
    in_gap = sum(x["count"] for x in skipped if x["reason"] == STRIKE_IN_GAP)
    if in_gap:  # V13 fix 4, V15: inside the stored range, and nothing in the store shows that no nearer strike was listed (core/ladder.py)
        from strata.data.providers.sources import STRIKE_STEP
        known = (f"; near the price of {plan.symbol}, in the expirations of the coming week, one dollar, because the exchange lists every whole dollar there"
                 if plan.symbol in STRIKE_STEP else "")  # V14
        notes.append(f"On {in_gap} of the {len(mlist)} entry moments the strike the plan asks for falls in a gap of the strikes stored for that "
                     f"session: no stored strike lies within half their usual spacing (the median distance between neighbouring stored strikes{known}), "
                     "or within half the smaller spacing of the strikes beside that place, or a count of strikes would cross a wider gap. A nearer strike may exist that is not stored, so no trade was taken rather "
                     "than a different contract. Where the strikes on both sides of the price stood next to each other on the provider's list of contracts, "
                     "none is missing and the nearest is traded; here the store does not show that. The strike may still have been the listed one.")
    unsaid = (rec.get("coverage") or {}).get("entries_moment_not_recorded")
    if unsaid:
        notes.append(_not_recorded_note(unsaid, len(trades) + len(unresolved)))
    dv = rec.get("dividends_left_out") or {}
    if dv.get("trades"):
        notes.append(f"Dividends are not counted: {dv['trades']} trade{'s' if dv['trades'] != 1 else ''} held shares over an ex-dividend date "
                     f"({dv['ex_dates']} ex-date{'s' if dv['ex_dates'] != 1 else ''}), and the dividends left out of the profit come to "
                     f"{money(dv['dollars'])} (received on shares held long, owed on shares held short). Every figure is without them."
                     + (f" There may be more: {dv['unknown']}." if dv.get("unknown") else ""))
    elif dv.get("unknown"):
        n = dv["trades_with_shares"]
        notes.append(f"Dividends are not counted, and whether any was missed is not known: {dv['unknown']}. {n} trade{'s' if n != 1 else ''} held shares overnight; "
                     f"if {plan.symbol} paid a dividend in that time, the profit is without it (received on shares held long, owed on shares held short).")
    if cov.get("note"):
        notes = [cov["note"]] + notes
    if status == "withheld":
        bad = [c for c in checks if not c["ok"]]
        if {c["name"] for c in bad} == {"coverage"}:
            first = ("Some contract-days these trades were held through were never downloaded, so it is not known whether those contracts traded "
                     "then, and the exits cannot be judged. This is a gap in the stored data, not a fault in the plan: fetch the missing contract-days "
                     "(the record's coverage block lists them) and run again.")
        elif [c["name"] for c in bad] == ["late_exits"]:
            # not a disagreement between calculations: the stored prices cannot close these positions when the plan says
            first = ("This is a limit of the recorded prices, not a fault in the plan's wording: an option with no stored price on that session (it did not "
                     "trade, or its strike is outside the strikes stored for that day) has no price to close it at, and none is guessed. A strike nearer "
                     "the money, a nearer expiration, or holding to expiration meets this less often or not at all.")
        elif [c["name"] for c in bad] == ["each trade was a credit or a debit as the plan's multiple of the entry price implies"]:
            # users_r2 D7: not a defect: with slippage charged on each leg a small credit becomes a debit (or the reverse), and the
            # plan's target or stop multiple then means the opposite of what it says
            first = ("This is about the plan, not a fault in the calculation: on some entries the position opened for a debit while the "
                     "plan's target or stop is a multiple meant for a credit (or the reverse). With slippage charged on each leg, a credit "
                     "smaller than the slippage becomes a debit. The check lists the trades; a larger credit or a smaller slippage avoids it.")
        else:
            first = "A failed check is a defect to report, not a result."
        rec["figures"], rec["unconfirmed_figures"] = {}, f
        # V11, after the evaluation: a note that holds a value of the run (any digit: a count, a dollar figure, a date) is not a
        # note of the answer. It is kept with the unconfirmed values, and `notes` holds only what is free of them.
        rec["unconfirmed_notes"] = [x for x in notes if any(ch.isdigit() for ch in x)]
        notes = [first] + [x for x in notes if not any(ch.isdigit() for ch in x)]
    else:
        rec["headline"] = _headline(plan, cov, f, cov["mode"], status, skipped, n_in, len(unresolved))
        rec["figures"] = f
    rec.update(status=status, notes=notes, check={"method": METHOD if cfg is not None else METHOD_EMPTY, "agree": ok, "checks": checks}, _trades=trades,
               _unresolved=unresolved, _raw={"moments": mlist, "config": cfg, "equity": equity})
    if status == "withheld":
        # each failed check by its name and its words (strata.plan.result.withheld_headline); never its detail or examples,
        # which carry the withheld figures, and never a count of the withheld record's trades
        rec["headline"] = RS.withheld_headline(rec)
    return _clean(rec)


EXIT_KINDS = ("on_time", "older_trade", "delayed", "settlement", "unavailable")


def late_price_exits(trades: list[dict]) -> dict:
    """The price exits (target, stop, trailing stop) carried out later than their condition was met (engine 7.2.3, each trade's
    `price_exit`): the condition was met on the legs' last known prices of the session at `condition_ts`, but a leg had no recent
    trade, and a price exit is carried out only when every leg has one. `count` of `price_exits`; the median and the longest wait in
    minutes; `loss_beyond_stop_dollars`, the sum over the late stops of how far past the stop's level they were carried out (at
    recorded prices, whole positions); an example trade. Records made before 7.2.3 hold no `price_exit`: `recorded` is then False
    and every count is 0, which means "not known", not "none"."""
    pes = [t["price_exit"] for t in trades if isinstance(t.get("price_exit"), dict)]
    late = [(t, t["price_exit"]) for t in trades if isinstance(t.get("price_exit"), dict) and t["price_exit"].get("late")]
    waits = sorted(float(pe.get("late_seconds") or 0) / 60 for _, pe in late)
    beyond = sum(float(pe.get("beyond_level_dollars") or 0) for _, pe in late if pe.get("reason") == "stop_loss")
    ex = max(late, key=lambda x: float(x[1].get("late_seconds") or 0)) if late else None
    out = {"recorded": any(t.get("trigger_basis") == "recorded" for t in trades), "price_exits": len(pes), "count": len(late),
           "stops": sum(1 for _, pe in late if pe.get("reason") == "stop_loss"),
           "median_wait_minutes": round(float(statistics.median(waits)), 2) if waits else None, "longest_wait_minutes": round(waits[-1], 2) if waits else None,
           "loss_beyond_stop_dollars": round(beyond, 2),
           "example": {"trade": ex[0].get("id"), "entry_date": ex[0].get("entry_date"), "reason": ex[1].get("reason"),
                       "waited_for": ex[1].get("waited_for")} if ex else None}
    # engine 7.2.4 (review2 E2-4): a target or stop met on the legs' last known prices and never carried out (the trade ended by another
    # rule or by settlement while it stood; each trade's `price_exit_unfilled`). Only when every trade carries the field (7.2.4 and
    # later): an older record has none of these keys, which means "not recorded", never zero
    if all("price_exit_unfilled" in t for t in trades):
        nc = [t["price_exit_unfilled"] for t in trades if isinstance(t.get("price_exit_unfilled"), dict)]
        stops = [u for u in nc if u.get("reason") == "stop_loss"]
        out["never_carried_out"] = len(nc)
        out["never_carried_out_stops"] = len(stops)
        out["never_carried_out_beyond_stop_dollars"] = round(sum(float(u.get("beyond_level_dollars") or 0) for u in stops), 2)
    return out


def fill_slippage_per_share(trades: list[dict]) -> float | None:
    """The average slippage charged per option share on the fills, in dollars (engine 7.2.3: each trade's `fill_slippage` over its
    `fill_shares`, entry and exit fills; a settlement is no fill). None when no trade records it (made before 7.2.3) or none filled."""
    rec = [t for t in trades if t.get("fill_shares") is not None]
    sh = sum(float(t.get("fill_shares") or 0) for t in rec)
    return round(sum(float(t.get("fill_slippage") or 0) for t in rec) / sh, 6) if rec and sh > 0 else None


def _exit_kinds(trades: list[dict], unresolved: list[dict]) -> dict:
    """How many trades closed each way (engine 7.1.0, each trade's `exit_kind`); the positions without an exit price are counted
    under "unavailable" and nowhere else."""
    out = {k: 0 for k in EXIT_KINDS}
    for t in trades:
        k = t.get("exit_kind")
        if k in out:
            out[k] += 1
    out["unavailable"] += len(unresolved)
    return out


def _engine_notes(trades: list[dict], unresolved: list[dict]) -> list[str]:
    """Notes on what engine 7.1.0 records: positions left without an exit price, and positions held through a session whose
    option record is stored only in part."""
    out = []
    note = _exit_note(trades)
    if note:
        out.append(note)
    if unresolved:
        n = len(unresolved)
        they, them = ("they are", "them") if n != 1 else ("it is", "it")
        out.append(f"{n} position{'s' if n != 1 else ''} had no exit price when the stored data ended (for example the one entered "
                   f"{unresolved[0].get('entry_date')}): {they} left out of every figure and of the account curve, and no old price is used "
                   f"to close {them}.")
    held = [t for t in trades if "held_through_partial_session" in (t.get("flags") or [])]
    if held:
        out.append(f"{len(held)} trade{'s were' if len(held) != 1 else ' was'} open on a session whose option record is stored only in part (for example the one "
                   f"entered {held[0].get('entry_date')}): on that session {'they were' if len(held) != 1 else 'it was'} priced from the trades that are stored.")
    return out


def _exit_note(trades: list[dict]) -> str | None:
    """How many exits were not made at the planned minute from a trade recorded in the minute before it (engine 7.1.0's
    `exit_kind`), by kind. A settlement counts here only when an exit had been decided BEFORE it: one due at the very minute the
    contract expired (an exit at the close of expiration day) is that expiration, as planned. The test is the analysis's own
    (strata.plan.insight.settled_as_planned), so that the note and the analysis cannot disagree (V13 fix)."""
    from strata.plan.insight import settled_as_planned
    older = [t for t in trades if t.get("exit_kind") == "older_trade"]
    late = [t for t in trades if t.get("exit_kind") == "delayed"]
    waited = [t for t in trades if t.get("exit_kind") == "settlement" and t.get("exit_requested_ts") is not None and not settled_as_planned(t)]
    k = len(older) + len(late) + len(waited)
    if not k:
        return None
    n = len(trades)
    bits = []
    if older:
        closing = [t for t in older if "exit_at_last_session_price" in (t.get("flags") or [])]
        aged = len(older) - len(closing)
        if aged:
            bits.append(f"{aged} at the planned minute from a trade 1 to 5 minutes old")
        if closing:
            bits.append(f"{len(closing)} at the close of the session the exit was decided on, from each leg's last trade of that session however old, a "
                        f"price that can be far from what the option was worth then (for example the trade entered {closing[0].get('entry_date')})")
    if late:
        later = sum(1 for t in late if (t.get("exit_sessions_late") or 0) > 0)
        bits.append(f"{len(late)} later than planned, at the first minute at which every leg had traded in the five minutes before"
                    + (f" ({later} of them on a later session)" if later else "") + f" (for example the trade entered {late[0].get('entry_date')})")
    if waited:
        bits.append(f"{len(waited)} settled at expiration after the exit had been decided and no recent trade came (for example the trade entered "
                    f"{waited[0].get('entry_date')})")
    return (f"{k} of the {n} exits were not made at the planned minute from a trade recorded in the minute before it: " + "; ".join(bits)
            + ". None of them is counted as on time.")


def _notes(plan: S.Backtest, cov: dict, f: dict, trades: list[dict], diag: dict, equity: list) -> list[str]:
    out: list[str] = []
    n = len(trades)
    if 0 < n < SMALL_SAMPLE:
        out.append(f"Only {n} trade{'s' if n != 1 else ''}: too few for the average to say much" + ("." if n < RANGE_FROM else ", and too few to tell the result from luck."))
    if cov["mode"] == "modeled":
        out.append("The option prices are THEORETICAL (the engine's default model: American options priced from a volatility taken from the VIX), not recorded "
                   "prices: every figure is an estimate.")
    if any(t.get("max_loss") is None for t in trades):
        k = sum(1 for t in trades if t.get("max_loss") is None)
        out.append(f"The maximum loss is undefined for {k} trade{'s' if k != 1 else ''} (calls sold without cover, short shares, or legs with different expirations), "
                   "so the largest possible loss is not given.")
    over = beyond_max_loss(trades)
    if over:
        from strata.plan.insight import why_beyond
        by, worst = max(over, key=lambda x: x[0])
        risk = (" The size was set from that maximum, so on those trades more was lost than the size allowed for."
                if plan.size.type.startswith("risk") and plan.size.basis == "max_loss" else "")
        out.append(f"The maximum loss is the most the position can lose AT EXPIRATION. {len(over)} of the {n} trades lost more than that plus their commissions "
                   f"(the largest by {money(by)}, entered {worst['entry_date']}; the largest loss of any trade was {money(-min(float(t['pnl']) for t in trades))}): "
                   + why_beyond([t for _x, t in over], "they were closed before expiration at recorded prices, which are each leg's last trade (not made at the same moment), "
                                                       "made worse by the slippage in the plan") + "." + risk)
    if k := f.get("trades_beyond_max_gain"):
        off = float(f["gain_beyond_max_left_out"])
        out.append(f"{k} of the {n} trades {'was' if k == 1 else 'were'} closed at prices that add up to more than the position can ever be worth, for example a spread at more "
                   "than the distance between its strikes: each leg's last trade was made at another moment, and no order for the whole position could have had that price. "
                   f"{'It counts' if k == 1 else 'They count'} only up to the most the position can be worth: {money(off)} is left out of every figure, and with it the net result "
                   f"would be {money(float(f['net_pnl']) + off)}. A loss past the maximum is counted in full, so of each the less flattering figure is kept.")
    if thin := thin_words(f, plan.costs.model_dump()):
        out.append(thin)
    if trades and equity:
        # the account at an entry is the starting amount and what the trades closed by then made, the same day's among them
        ends = sorted((int(t["exit_ts"]), float(t["pnl"])) for t in trades)
        after = list(accumulate((p for _x, p in ends), initial=float(plan.account.capital)))
        worst = None
        for t in trades:
            base = after[bisect_right(ends, (int(t["entry_ts"]), math.inf))]
            share = float(t.get("max_risk") or 0) / base * 100 if base > 0 else None
            if share is not None and (worst is None or share > worst[0]):
                worst = (share, t)
        if worst is not None:
            out.append(f"The largest position tied up {worst[0]:.1f}% of the account at its entry ({worst[1]['entry_date']}, {worst[1]['units']} unit"
                       f"{'s' if worst[1]['units'] != 1 else ''}, buying power {money(float(worst[1].get('max_risk') or 0))}).")
    if trades:
        out.append(f"The largest size taken was {max(int(t['units']) for t in trades)} unit{'s' if max(int(t['units']) for t in trades) != 1 else ''}; no size was capped.")
    if not any("exit_kind" in t for t in trades):  # a record of an engine before 7.1.0: its flags (`_exit_note` reads the exit kinds)
        deferred = [t for t in trades if "deferred_exit" in (t.get("flags") or [])]
        if deferred:
            out.append(f"{len(deferred)} exit{'s were' if len(deferred) != 1 else ' was'} carried out later than the plan's moment because a leg had no recorded price "
                       "in the five minutes before it; the exit was made at the next recorded price (or at settlement, for options that expired first).")
        old_price = [t for t in trades if "exit_at_last_session_price" in (t.get("flags") or [])]
        if old_price:
            out.append(f"{len(old_price)} exit{'s were' if len(old_price) != 1 else ' was'} made at the session's close at a leg's last recorded trade of that session, "
                       f"older than five minutes, because the option did not trade again before the close (for example the trade entered {old_price[0]['entry_date']}): "
                       "that price can be far from what the option was worth at the close.")
    first = [t for t in trades if t.get("exit_reason") == "expiration" and not plan.exits.hold_to_expiration and (t.get("plan_check") or {}).get("expired_before_time_exit")]
    if first:
        out.append(f"{len(first)} trade{'s' if len(first) != 1 else ''} ended at expiration before the plan's time exit came: the option{'s' if len(first) != 1 else ''} "
                   f"expired first (for example the one entered {first[0]['entry_date']}), and an expired option is settled, not sold.")
    settled = [t for t in trades if any((l.get("exit_reason") or "") in SETTLED for l in t.get("legs") or [])]
    if plan.exits.hold_to_expiration or settled:
        out.append("Options that expire while held are settled at their value against the underlying's official close: no shares are delivered and no option is "
                   "assigned early" + (f" ({len(settled)} trade{'s' if len(settled) != 1 else ''} had a leg settled this way)." if settled else ".")
                   + _settled_shares(plan, trades))
    c = plan.costs
    out.append(f"Costs: ${c.commission_per_contract:.2f} a contract each time it is bought or sold, and every option fill {c.slippage_percent:g}% worse than the recorded price "
               + (f"plus ${c.slippage_dollars:.2f} a share " if c.slippage_dollars else "")
               + (f"and never less than ${c.slippage_at_least:g} a share worse " if c.slippage_at_least else "")
               + ("(the price of the last trade printed in the five minutes before the moment)." if cov["mode"] == "intraday" else
                  "(the ask when buying, the bid when selling)." if cov["mode"] == "end_of_day" else "(the model's ask when buying, bid when selling)."))
    if cov["mode"] == "end_of_day" and (plan.exits.profit_target or plan.exits.stop_loss):
        out.append("On end-of-day quotes the position's price is known once a session, at the close, so a target or a stop is looked at only then.")
    if any(t.get("exit_reason") in ("time_exit", "custom_exit") and t.get("exit_time") and cal.is_trading_day(date.fromisoformat(t["exit_time"][:10]))
           and close_minute(date.fromisoformat(t["exit_time"][:10])) == 780 and plan.exits.time is not None and plan.exits.on_expiration_day for t in trades):
        out.append("A time exit on an expiration day that closed at 13:00 was made at that close.")
    return out


def _settled_shares(plan: S.Backtest, trades: list[dict]) -> str:
    """What happened to the shares of the trades whose options were all settled: they end with them, at the same official close (V14, round 3), whatever
    rule of the plan fell on that minute. The audit checks them against that close."""
    if not any(pos.shares for pos in plan.alternatives()):
        return ""
    n = 0
    for t in trades:
        opts = [l for l in t.get("legs") or [] if l.get("kind", "option") == "option"]
        n += bool(opts) and all((l.get("exit_reason") or "") in SETTLED for l in opts) and any(l.get("kind") == "stock" for l in t.get("legs") or [])
    if n:
        return f" In {n} of them the shares were closed at that same official close."
    return " The shares of a position whose options are settled are closed at that same official close." if plan.exits.hold_to_expiration else ""


# ----------------------------------------------------------------------------- the chart
def chart(rec: dict) -> dict:
    trades = rec.get("_trades") or []
    eq = (rec.get("_raw") or {}).get("equity") or []
    if not trades or not eq or rec.get("status") == "withheld":
        why = ("the result is withheld" if rec.get("status") == "withheld" else "no trade was taken")
        return {"result_id": rec.get("result_id"), "chart": "none", "why": why}
    cap = float(((rec.get("plan") or {}).get("account") or {}).get("capital") or 100_000)
    return {"result_id": rec.get("result_id"), "title": rec.get("reading"), "chart": "lines", "unit": "$", "x": [d for d, _ in eq],
            "series": [{"name": "cumulative profit or loss after costs", "values": [round(v - cap, 2) for _, v in eq]}], "trades": len(trades)}


def to_json(rec: dict) -> str:
    return json.dumps(rec, sort_keys=True)
