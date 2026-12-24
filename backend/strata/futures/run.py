"""Run one futures plan (V13 F4): load its bars, calculate it twice, and return the record the result store keeps.

Runs in the worker process (`plan/jobs.py` JOBS, hook P2) or inline; reads the store, never writes it. A result whose second
calculation disagrees is `withheld`: it has no `figures`, its values are under `unconfirmed`.
"""
from __future__ import annotations

import math
import time
from dataclasses import asdict, replace
from datetime import date

import numpy as np

from strata.data.store import DatasetKey
from strata.futures import changed, continuous, intervals
from strata.futures import plan as P
from strata.futures import render as R
from strata.futures import sessions
from strata.futures import types as T

SHORT_HISTORY_DATES = 250  # under about a year of trade dates a result is a short sample of one market regime, and the notes say so (F7)


def _fs(store):
    return P._fs(store)


def _pct(x) -> str:
    return "n/a" if x is None else f"{x:.1f}%"


def _usd(x) -> str:
    """-$3,606, as the pages write money (users r1 #330: the headline wrote $-3,606)."""
    return "n/a" if x is None else f"{'-' if x < 0 else ''}${abs(x):,.0f}"


def _num(x, d: int = 1) -> str:
    return "n/a" if x is None else f"{x:,.{d}f}"


def start_given(payload: dict) -> bool | None:
    """C-5 (users r2 A2): whether the plan the caller was given wrote account.equity (False: Strata's default). The plan in the payload
    was re-dumped with the default filled in, so only the caller can say it (`"equity" in node.account.model_fields_set` on the plan
    it parsed); None when it does not, as for every caller before this (account_state then says the record cannot tell)."""
    v = payload.get("account_start_given") if isinstance(payload, dict) else None
    return v if isinstance(v, bool) else None


def job(payload: dict, store) -> dict:
    t0 = time.perf_counter()
    node = P.parse(payload["plan"], store)
    fs = _fs(store)
    frame, info, spec = fs.load_plan(node.symbol, node.series, node.bar_minutes, node.period)
    t_load = time.perf_counter() - t0
    first, last = str(frame["trade_date"].min()), str(frame["trade_date"].max())
    quality = _quality(frame, info, spec)
    said, guessed = P.cautions(node, store), _guessed_rolls(fs, frame, info)
    if guessed:
        info = replace(info, limitations=(*info.limitations, guessed))
    series = {"provider": info.provider, "id": info.series_id, "res": info.res, "kind": info.kind, "rolls": info.rolls, "contract": info.contract,
              "priced_from": info.priced_from, "fingerprint": info.fingerprint, "limitations": list(info.limitations), "synthetic": info.synthetic,
              "front_from": str(info.front_from) if info.front_from else None, "stored_trade_dates": frame["trade_date"].n_unique(),
              "contracts": list(info.contracts), "left_out": list(info.left_out)}
    rec: dict = {"kind": "study" if node.kind == "futures_study" else "backtest", "asset_class": "future", "plan": P.plan_json(node), "symbol": node.symbol,
                 "reading": R.sentence(node, info, spec, first, last, said), "parts": R.parts(node, info, spec, first, last), "cautions": [*said, *([guessed] if guessed and node.kind == "futures_backtest" and node.exits.overnight else [])],
                 "assumptions": list(node.assumptions), "conventions": R.conventions(node, info, spec), "series": series, "quality": quality,
                 "period": {"first": first, "last": last}}
    if node.kind == "futures_backtest" and start_given(payload) is not None:
        rec["account_start_given"] = start_given(payload)
    read = {"plan": info}
    (_study if node.kind == "futures_study" else _backtest)(rec, node, frame, info, spec, fs, read)
    rec["bars_read"] = changed.kept(fs, **read)
    rec["seconds"] = {**(rec.get("seconds") or {}), "load": round(t_load, 4), "total": round(time.perf_counter() - t0, 4)}
    return rec


def _guessed_rolls(fs, frame, info) -> str | None:
    """How the changes of contract of a joined history were found when nobody declared them: what a trade held over one of them rests on."""
    if info.kind != "provider_continuous" or info.rolls != "detected":
        return None
    key = DatasetKey.parse(info.read[0][0])
    return continuous.how_found(fs.rolls(T.SeriesRef(key.provider, key.symbol), key.res), frame["trade_date"].min(), frame["trade_date"].max())


def _quality(frame, info, spec) -> dict:
    try:
        from strata.futures import quality as Q
        rep = Q.report(frame, info, spec)
        return {"warnings": list(rep.get("warnings") or [])[:8], "short_sessions": len(rep.get("short_sessions") or []),
                "weekdays_without_bars": len(rep.get("weekdays_without_bars") or [])}
    except Exception as e:  # the report is advice; a defect in it must not stop a result
        return {"warnings": [f"the data-quality report could not be made: {type(e).__name__}"]}


def _finer(node, frame, info, fs) -> tuple[tuple | None, dict]:
    """The stored finer bars that can say what came first inside one bar of the plan, and which were used, in words."""
    if not getattr(node, "finer_bars", True):
        return None, {"used": False, "res": None, "without": [], "words": "no finer bars were used, as the plan asks"}
    got, why = None, "1-minute bars are the finest there are"
    if node.bar_minutes > 1:
        why = f"nothing finer than {node.bar_minutes}-minute bars is stored for {' and '.join(info.contracts) or info.series_id}"
        try:
            got = fs.finer(info, frame["trade_date"].min(), frame["trade_date"].max(), frame)
        except Exception:  # finer bars only narrow what one bar leaves open: a file that cannot be read must not stop the result
            why = "the finer bars stored could not be read"
    if got is None:
        return None, {"used": False, "res": None, "without": list(info.contracts), "words": f"no finer bars were used: {why}"}
    without = [c for c in info.contracts if c not in got[1].contracts] if info.kind == "built_continuous" else []
    return got, {"used": True, "res": got[1].res, "without": without,
                 "words": f"the stored {got[1].bar_seconds // 60}-minute bars were read for this" + (f", except for {' and '.join(without)}, which has none" if without else "")}


def _study(rec, node, frame, info, spec, fs, read) -> None:
    """Writes the study into `rec`, and into `read` the other bars it read."""
    from strata.futures import studies
    other = finer = None
    if node.measure.type == "level_break":  # the one study that asks what came after a moment inside a bar
        finer, rec["finer"] = _finer(node, frame, info, fs)
        read["finer"] = finer[1] if finer else None
    if node.measure.type == "relationship":
        o = node.measure.other.strip()
        dotted = "." in o or any(c.isdigit() for c in o)
        from strata.futures import specs
        root = specs.parse_series(o)["root"] if dotted else o.upper()
        s = T.Series(id=o, provider=node.measure.other_provider) if dotted else T.Series(provider=node.measure.other_provider)
        of, oi, ospec = fs.load_plan(root, s, node.bar_minutes, node.period)
        other, read["other"] = (of, oi, ospec), oi
        rec["series"]["other"] = {"provider": oi.provider, "id": oi.series_id, "res": oi.res, "kind": oi.kind, "fingerprint": oi.fingerprint,
                                  "first": str(of["trade_date"].min()), "last": str(of["trade_date"].max())}
    try:
        out = studies.run(frame, info, spec, node, other, finer)
    except Exception as e:
        out = {"status": "withheld", "result": None, "unconfirmed": None, "intervals": {}, "seconds": {},
               "check": {"agree": False, "method": "studies.py and studies_ref.py", "differences": [], "differences_total": 0,
                         "error": f"the calculation failed: {type(e).__name__}: {e}"}}
    rec["check"] = {k: out["check"].get(k) for k in ("agree", "method", "differences", "differences_total", "error") if k in out["check"]}
    rec["seconds"] = out.get("seconds") or {}
    rec["status"] = out["status"]
    a = out.get("result")
    if a is None:
        un = out.get("unconfirmed") or {}
        rec["unconfirmed"] = {"figures": un.get("figures"), "trade_dates": un.get("trade_dates"), "left_out": un.get("left_out")}
        rec["headline"] = "Withheld: the two independent calculations of this study did not agree, so no figure is given."
        rec["notes"] = notes(rec, info, rec["quality"])
        return
    rec.update({"figures": a["figures"], "trade_dates": a["trade_dates"], "left_out": a["left_out"], "left_out_examples": a.get("left_out_examples"),
                "baseline": a.get("baseline"), "intervals": out.get("intervals") or {}, "_rows": a["rows"], "study_notes": a.get("notes") or []})
    if a.get("difference"):
        rec["difference"] = a["difference"]
    if node.measure.type == "first_passage" and ((a["figures"] or {}).get("all") or {}).get("both_in_one_bar") and (finer_res := fs.finest(info)):
        rec["finer_stored"] = finer_res  # this study reads the bars it is given only: what they leave open, the finer ones stored would settle
    rec["headline"] = headline(rec)
    rec["notes"] = notes(rec, info, rec["quality"])


def _backtest(rec, node, frame, info, spec, fs, read: dict | None = None) -> None:
    """Writes the backtest into `rec`, and into `read`, when it is given, the other bars it read."""
    from strata.futures import engine
    finer, rec["finer"] = _finer(node, frame, info, fs)
    if read is not None:
        read["finer"] = finer[1] if finer else None
    try:
        out = engine.run(frame, info, spec, node, finer)
    except Exception as e:
        out = {"status": "withheld", "unconfirmed": None, "seconds": {},
               "check": {"agree": False, "method": "engine.py and engine_ref.py", "differences": [], "differences_total": 0,
                         "error": f"the calculation failed: {type(e).__name__}: {e}"}}
    rec["check"] = {k: out["check"].get(k) for k in ("agree", "method", "differences", "differences_total", "trades_compared", "error") if k in out["check"]}
    rec["seconds"] = out.get("seconds") or {}
    if out["status"] != "confirmed":
        rec["status"] = "withheld"
        un = out.get("unconfirmed") or {}
        cons = un.get("conservative") or {}
        rec["unconfirmed"] = {"figures": engine.summarise(cons, node, spec) if cons else None}
        rec["headline"] = "Withheld: the engine and its independent reference did not agree trade for trade, so no figure is given."
        rec["notes"] = notes(rec, info, rec["quality"])
        return
    cons, opt = out["conservative"], out["optimistic"]
    figs = out["figures"]
    rec["status"] = "confirmed" if cons.get("trades") else "empty"
    rec["figures"] = figs
    rec["entries"] = {"due": cons.get("entries_due", 0), "traded": len(cons.get("trades") or []), "skipped": dict(cons.get("skipped_counts") or {})}
    on: dict[str, set] = {}
    for s in cons.get("skipped") or []:
        on.setdefault(s["reason"], set()).add(s["trade_date"])
    rec["skipped_dates"] = {k: sorted(v) for k, v in sorted(on.items())}  # a comparison leaves out the dates on which a plan could not trade
    rec["bounds"] = {"net_pnl_optimistic": figs.get("net_pnl_optimistic"), "win_rate_percent_optimistic": figs.get("win_rate_percent_optimistic")}
    rec["ambiguous"] = cons.get("ambiguous") or {}
    rec["_trades"] = cons.get("trades") or []
    by_id = {t["id"]: t for t in rec["_trades"]}
    # F12: with a daily loss limit or risk-percent sizing the optimistic run can take other trades, so a trade is paired by id only when it
    # is the same trade (same entry, exit, size and result); every other optimistic trade is kept whole, with the optimistic run's order
    same = ("entry_time", "exit_time", "contracts", "pnl")
    rec["_trades_optimistic"] = [t for t in (opt.get("trades") or []) if any(by_id.get(t["id"], {}).get(k) != t[k] for k in same)]
    rec["_optimistic_ids"] = [t["id"] for t in (opt.get("trades") or [])]
    rec["equity"] = cons.get("equity") or []
    rec["engine_notes"] = [*(cons.get("notes") or []), *_early_ends(rec["_trades"], frame)]
    risks = [t["risk"] for t in rec["_trades"] if t.get("risk") is not None]
    rec["sizing"] = {"contracts_min": min((t["contracts"] for t in rec["_trades"]), default=None), "contracts_max": max((t["contracts"] for t in rec["_trades"]), default=None),
                     "risk_dollars_mean": sum(risks) / len(risks) if risks else None, "multiplier": spec.multiplier, "tick_value": spec.tick_value,
                     "risk_too_small_percent": 100.0 * rec["entries"]["skipped"].get("risk_too_small", 0) / rec["entries"]["due"] if rec["entries"]["due"] else None}
    rec["intervals"] = backtest_intervals(rec["equity"])
    rec["headline"] = headline(rec)
    rec["notes"] = notes(rec, info, rec["quality"])


def _some(dates: list[str], n: int = 6) -> str:
    return ", ".join(dates[:n]) + (f" and {len(dates) - n} more" if len(dates) > n else "")


def _early_ends(trades: list[dict], frame) -> list[str]:
    """The trades closed where a trade date's bars stop, before the time the plan set or before its session usually ends, with their dates (FU15)."""
    out = []
    cut = [t for t in trades if t["exit_reason"] == "data_end_early"]
    if cut:
        out.append(f"{len(cut)} trade{'s were' if len(cut) != 1 else ' was'} closed before the planned time, at the last bar before it, because the stored bars stop there "
                   f"(an early close, or bars that are missing): {_some(sorted({t['trade_date'] for t in cut}))}.")
    usual, early = sessions.early_dates(frame)
    held = [t for t in trades if t["exit_reason"] == "session_end" and date.fromisoformat(t["trade_date"]) in early]
    if held:
        days = sorted({t["trade_date"] for t in held})
        out.append(f"{len(held)} trade{'s' if len(held) != 1 else ''} held to the end of the session ended before the usual {usual} New York time, because the stored bars of "
                   f"the date stop earlier (an early close, or bars that are missing): {_some([f'{d} at {early[date.fromisoformat(d)]}' for d in days])}.")
    return out


def backtest_intervals(equity: list[dict]) -> dict:
    """T.INTERVAL of a backtest's net result and of its average trade (F7), from each trade date's realised result and number of trades."""
    real = np.array([float(e.get("realised") or 0.0) for e in equity])
    count = np.array([int(e.get("trades") or 0) for e in equity])
    if (count > 0).sum() < intervals.LEAST_TRADED:
        return {}
    got = {"net_pnl": intervals.interval(len(equity), lambda pick: float(real[pick].sum())),
           "average_trade": intervals.interval(len(equity), lambda pick: float(real[pick].sum() / count[pick].sum()) if count[pick].sum() else None)}
    return {k: v for k, v in got.items() if v is not None}


def trade_days(rec: dict) -> int:
    """On how many trade dates of a stored backtest a trade was closed; a record without its daily values has at most one date a trade."""
    eq = rec.get("equity") or []
    return sum(1 for e in eq if e.get("trades")) if eq else int((rec.get("figures") or {}).get("trades") or 0)


def no_range(rec: dict) -> str | None:
    """Why a stored backtest has no 95% range to be read with: "dates" (too few of them), "trades" (too few dates with a trade, also for a result stored
    before that rule, which carries a range) or "alike" (every date came out the same); None when it has one."""
    if trade_days(rec) < intervals.LEAST_TRADED:
        return "dates" if 0 < len(rec.get("equity") or []) < intervals.LEAST_DATES else "trades"
    if (rec.get("intervals") or {}).get("average_trade"):
        return None
    return "alike" if len(rec.get("equity") or []) >= intervals.LEAST_DATES else "dates"


# the named windows in words for a headline; a custom window keeps its own label
_WINDOW_WORD = {"asia": "Asia", "london": "London", "ny_morning": "New York morning", "ny_afternoon": "New York afternoon", "rth": "regular hours (09:30-16:00 New York)",
                "eth": "the whole trade date (18:00-17:00 New York)"}


def random_prefix(plan: dict | None) -> str:
    """A run whose direction (or side) is a seeded coin flip is a control, not a rule: its headline says so first, with the seed, so that
    a page seen alone does not read as an edge and sibling runs can be told apart (users r1, triage A13, items 201 and 240)."""
    p = plan or {}
    if p.get("direction") == "random" or (p.get("measure") or {}).get("side") == "random":
        return f"Random direction (seed {p.get('seed', 0)}), a baseline, not a rule: "
    return ""


DEFAULT_START = float(T.Account.model_fields["equity"].default)  # Strata's starting balance when a plan gives none
MARGIN_NOTE = ("Margin is not modelled: every trade was placed at its full size whatever the account held; no margin requirement, margin call "
               "or forced close is simulated, so trades a broker would have refused are in the result.")


def _day(d: str | None) -> str:
    from datetime import date
    try:
        x = date.fromisoformat(str(d)[:10])
    except (TypeError, ValueError):
        return str(d)
    return f"{x.day} {x:%b %Y}"


def _moment(ts: str | None):
    from datetime import datetime
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def account_state(rec: dict) -> dict | None:
    """C-5 (users r2 A2): what the account did, worked out each time a stored backtest record is read (the record is never rewritten,
    so results stored before this read correctly too). The starting balance and whether it was Strata's default; the largest fall
    from a peak as a percentage of the starting account; and, when closed trades took the account to zero or below, the trade that did
    it and the trades entered after it, which could not have been placed. Nothing is recalculated and no stored figure changes: the
    trades stay in the figures, they are marked. Closed trades in exit order under the conservative convention, as the figures'
    largest fall is counted (engine.summarise)."""
    if rec.get("kind") != "backtest" or rec.get("status") == "withheld":
        return None
    acct = (rec.get("plan") or {}).get("account") or {}
    start = float(acct["equity"]) if isinstance(acct.get("equity"), (int, float)) else DEFAULT_START
    given = rec.get("account_start_given")
    known = isinstance(given, bool)
    is_default = (not given) if known else start == DEFAULT_START
    if known and is_default:
        start_words = f"{_usd(start)}, Strata's default starting balance"  # not "the plan gave none": one that writes the same figure is handed this result
    elif known:
        same = f" (the same figure as Strata's default)" if start == DEFAULT_START else ""
        start_words = f"{_usd(start)}, the plan's own starting balance{same}"
    elif is_default:
        start_words = (f"{_usd(start)}, Strata's default (this record was stored before Strata noted whether the plan gave a starting balance; "
                       "a plan that wrote the same figure reads the same)")
    else:
        start_words = f"{_usd(start)}, the plan's own starting balance (it is not Strata's default of {_usd(DEFAULT_START)})"
    figs = rec.get("figures") or {}
    dd = figs.get("max_drawdown_dollars")
    out = {"start": start, "start_is_default": is_default, "start_known": known, "start_words": start_words,
           "ended": (rec.get("equity") or [{}])[-1].get("equity") if rec.get("equity") else None,
           "drawdown_dollars": dd, "drawdown_percent": round(100.0 * float(dd) / start, 1) if isinstance(dd, (int, float)) and start > 0 else None,
           "drawdown_basis": "the largest fall from a peak of the account on closed trades, as a percentage of the starting account",
           "wiped_out": None, "after_wiped_out": [], "later_trades": 0, "later_net": 0.0, "wiped_words": None, "margin_note": MARGIN_NOTE}
    trades = sorted(rec.get("_trades") or [], key=lambda t: (str(t.get("exit_time") or ""), t.get("id") or 0))
    eq = start
    for t in trades:
        eq += float(t.get("pnl") or 0.0)
        if eq <= 0:
            out["wiped_out"] = {"date": t.get("trade_date"), "equity": round(eq, 2), "trade_id": t.get("id"), "time": t.get("exit_time")}
            break
    w = out["wiped_out"]
    if w is None:
        return out
    # entered at or after the moment the account reached zero: nothing was left to place them with
    end = _moment(w["time"])
    later = [t for t in trades if t.get("id") != w["trade_id"] and end is not None
             and (_moment(t.get("entry_time")) is not None and _moment(t.get("entry_time")) >= end)]
    out["after_wiped_out"] = [t.get("id") for t in later]
    out["later_trades"] = len(later)
    out["later_net"] = round(sum(float(t.get("pnl") or 0.0) for t in later), 2)
    took = f"The account was wiped out on {_day(w['date'])}: closed trades took it from {_usd(start)} to {_usd(w['equity'])}"
    if later:
        out["wiped_words"] = (f"{took} (trade {w['trade_id']}); the later trades could not have been placed: the {len(later)} entered after it "
                              f"(net {_usd(out['later_net'])}) are still in the figures below and are marked in the list.")
    else:
        out["wiped_words"] = (f"{took} (trade {w['trade_id']}); later trades could not have been placed, and as this was the last trade of the "
                              "test, none is in the figures.")
    return out


def headline(rec: dict) -> str:
    """One sentence with the figure that answers the plan, from the confirmed figures only."""
    if rec.get("status") == "withheld":
        return rec.get("headline") or "Withheld: no figure is given."
    pre = random_prefix(rec.get("plan"))
    s = _headline(rec)
    return pre + s[0].lower() + s[1:] if pre and s else s


def _headline(rec: dict) -> str:
    f = rec.get("figures") or {}
    if rec["kind"] == "backtest":
        if not f.get("trades"):
            return "No trade was entered in the period."
        # net is after commission and slippage; the slippage is already inside the fill prices, so it is named apart (F9)
        biv = (rec.get("intervals") or {}).get("net_pnl")
        s = (f"{f['trades']} trade{'' if f['trades'] == 1 else 's'}, net {_usd(f['net_pnl'])}" + (f" (95% interval {_usd(biv[0])} to {_usd(biv[1])})" if biv else "")
             + f" after {_usd(f.get('commission') or 0)} of commission and {_usd(f.get('slippage') or 0)} of slippage (inside the fill prices), "
             f"{f['win_rate_percent']:.1f}% winners, average {_usd(f['average_trade'])} a trade")
        if f.get("ambiguous_trades"):
            a = f["ambiguous_trades"]
            s += (f"; with the {'one ambiguous bar' if a == 1 else f'{a} ambiguous bars'} taken the other way, net {_usd(f['net_pnl_optimistic'])}")
        return s + "."
    m = rec["plan"]["measure"]["type"]
    used = (rec.get("trade_dates") or {}).get("used")
    iv = rec.get("intervals") or {}

    def ivs(k):
        v = iv.get(k)
        return f" (95% interval {v[0]:.1f} to {v[1]:.1f})" if v else ""
    if m == "first_passage":
        # the percent is of the entries that reached the target or the stop, never of all entries: the headline names that denominator
        p = f.get("all") or f.get("pooled") or f
        t, s_, b_, ne = (p.get(k) or 0 for k in ("target_first", "stop_first", "both_in_one_bar", "neither"))
        s = (f"Target first on {_pct(p.get('target_first_percent'))} of the {t + s_} entries decided by one level first{ivs('target_first_percent')} "
             f"({p.get('entries')} entries, {ne} reached neither")
        s += f", {b_} reached both in one bar)" if b_ else ")"
        base = (rec.get("baseline") or {}).get("break_even_percent")
        from strata.futures.words import not_compared
        if base is not None and not_compared(rec) is not None:
            s += f"; {'that one' if b_ == 1 else f'those {b_}'} could turn the answer round, so the share cannot be called more or less than the {_pct(base)} of a driftless path"
        elif base is not None:
            s += f", against {_pct(base)} for a driftless path"
        else:
            s += f"; no driftless baseline: stop / (stop + target) assumes every entry is decided, and {_pct(p.get('neither_percent'))} were not"
        s += f", over {used} trade dates."
        if ((rec.get("plan") or {}).get("measure") or {}).get("side") == "both" and isinstance(f.get("long"), dict) and isinstance(f.get("short"), dict):
            # a long and a short are two questions: each side leads with its own figure and interval, the pooled figure follows (triage A17)
            def side(k):
                q = f[k]
                return (f"{k}: target first on {_pct(q.get('target_first_percent'))} of {(q.get('target_first') or 0) + (q.get('stop_first') or 0)} decided"
                        f"{ivs('target_first_percent:' + k)}")
            s = f"{side('long').capitalize()}; {side('short')}. Both sides together: " + s[0].lower() + s[1:]
        return s
    if m == "level_break":
        f = f.get("all") or f
        # users r2 A14: with both levels of a date measured, a row is a side-day (two to a trade date): "128 side-days (64 trade dates)",
        # never "128 trade dates"; continuation (the question asked) leads, reversal follows
        n_dates = len({r.get("trade_date") for r in rec.get("_rows") or [] if r.get("trade_date")})
        days = (f"{f.get('dates')} side-days ({n_dates} trade dates)" if n_dates and f.get("dates") and f.get("dates") != n_dates
                else f"{f.get('dates')} trade dates")
        s = (f"Broken on {_pct(f.get('broken_percent'))} of {days}; of the breaks, continuation first {_pct(f.get('continuation_percent'))}"
             f"{ivs('continuation_percent')} and reversal first {_pct(f.get('reversal_percent'))}{ivs('reversal_percent')} of the "
             f"{(f.get('reversal_first') or 0) + (f.get('continuation_first') or 0)} decided")
        ud, bo = f.get("undecided_in_break_bar") or 0, f.get("both_in_one_bar") or 0
        if ud or bo:
            # both shares get their bounds, the first one first (V13 bounded only the reversal)
            both = f"continuation first is between {_pct(f['continuation_percent_low'])} and {_pct(f['continuation_percent_high'])}, and " if f.get("continuation_percent_low") is not None else ""
            s += (f"; {ud + bo} of {f.get('broken')} breaks could not be ordered inside one bar ({ud} in the break bar itself), so {both}reversal first is "
                  f"between {_pct(f.get('reversal_percent_low'))} and {_pct(f.get('reversal_percent_high'))}")
            if ud:
                s += ". The share of the decided ones leans towards continuation: a break bar that also touched the reversal level is what cannot be ordered"
        if (rec["plan"]["measure"] or {}).get("start") == "after_break_bar":
            s += " (counted from the bar after the break)"
        from strata.futures.words import already_beyond
        return " ".join(x for x in (s + ".", already_beyond(rec)) if x)
    if m == "opening_range":
        return f"Both sides of the opening range were passed on {_pct(f.get('both_percent'))} of {f.get('dates')} trade dates{ivs('both_percent')}."
    if m == "relationship":
        return f"Correlation of bar-to-bar changes {_num(f.get('correlation'), 3)}{'' if not iv.get('correlation') else f' (95% interval {iv['correlation'][0]:.3f} to {iv['correlation'][1]:.3f})'} over {f.get('bars_aligned')} aligned bars; beta {_num(f.get('beta'), 3)}."
    if m == "time_to_move":
        bits = []
        for k, v in f.items():
            if not isinstance(v, dict) or "reached_percent" not in v:
                continue
            bits.append(f"{k} points: reached on {_pct(v.get('reached_percent'))} of {v.get('entries')} entries, median {_num(v.get('median_minutes'), 0)} minutes "
                        f"among those reached ({v.get('censored')} censored)")
        return ("; ".join(bits) + f" (over {used} trade dates).") if bits else f"Time to move over {used} trade dates: see figures."
    if m == "sessions":
        bits = []
        for k, v in (f.get("windows") or f).items():
            if isinstance(v, dict) and "mean_up_points" in v:
                # mean_up_points is the mean of each date's HIGH above the open, not a mean change: say both, and the change apart
                # the range (high minus low) leads, with its interval: it is the session's size (triage A17)
                bits.append(f"{_WINDOW_WORD.get(k, k)}: mean range {_num(v.get('mean_range_points'))} points{ivs('mean_range_points:' + k)} (median {_num(v.get('median_range_points'))}); "
                            f"on average the high was {_num(v.get('mean_up_points'))} points above the open and the low {_num(v.get('mean_down_points'))} "
                            f"below; mean change {_num(v.get('mean_change_points'))} points ({v.get('dates')} dates)")
        rk = f.get("ranked_by_mean_range_points")
        lead = f"Largest mean range first: {', '.join(_WINDOW_WORD.get(x, x) for x in rk)}. " if isinstance(rk, list) and len(rk) > 1 else ""
        from strata.futures.words import not_told_apart
        lead += f"{x} " if lead and (x := not_told_apart(rec)) else ""
        return lead + "; ".join(bits) + "." if bits else f"Sessions over {used} trade dates: see figures."
    if m == "session_conditional":
        return (f"On {f.get('dates')} qualifying dates the later window rose on {_pct(f.get('then_up_percent'))}, mean change {_num(f.get('then_mean_change'))} points.")
    return f"{m} over {used} trade dates: see figures."


def notes(rec: dict, info: T.SeriesInfo, quality: dict) -> list[str]:
    """What limits the result, in words: the data it ran on, how short it is, and the study's or engine's own notes."""
    s = rec.get("series") or {}
    p = rec.get("period") or {}
    n_dates = s.get("stored_trade_dates")
    out = [f"Data: {s.get('id')} {s.get('res')} bars from {s.get('provider')}, {s.get('kind')}, trade dates {p.get('first')} to {p.get('last')} ({n_dates} trade date{'' if n_dates == 1 else 's'})."]
    if s.get("synthetic"):
        out.insert(0, "SYNTHETIC DATA: these are not market prices.")
    if n_dates is not None and n_dates < SHORT_HISTORY_DATES:
        out.append(f"Short history: {n_dates} trade date{'' if n_dates == 1 else 's'} (under about a year) is one market regime; it says what happened then, not what usually happens, and "
                   "longer intraday history needs the user's own files, imported with the import form on the Futures page.")
    if s.get("kind") == "contract" and s.get("front_from") and p.get("first") and p.get("first") >= s["front_from"]:
        out.append(f"One dated contract, used from {s['front_from']}, when it became the front month; its earlier, thinly traded back-month bars are not used.")
    used = (rec.get("trade_dates") or {}).get("used")
    if rec.get("kind") == "study" and used is not None and used < 20:
        out.append(f"Only {used} trade date{' was' if used == 1 else 's were'} usable: too few for a share or an average to mean much.")
    from strata.futures.words import not_compared
    if rec.get("kind") == "study" and (base := not_compared(rec)) is not None:
        out.append(f"What single bars leave open could turn the answer round: this share cannot be called more or less than the {_pct(base)} of a price without drift.")
    if rec.get("kind") == "backtest":
        tr = (rec.get("figures") or {}).get("trades")
        if tr is not None and tr < 30:
            out.append(f"Only {tr} trades: a result this small is decided by a few trades." if tr != 1 else "Only 1 trade: one trade says nothing about a rule.")
        biv = (rec.get("intervals") or {}).get("net_pnl")
        if biv and biv[0] < 0 < biv[1]:
            out.append(f"The sign of the net result is not established: its 95% interval runs from {_usd(biv[0])} to {_usd(biv[1])}.")
        plan_ = rec.get("plan") or {}
        if plan_.get("direction") == "random":
            out.append("The direction of each trade was drawn at random from the seed: another seed gives other trades and another result.")
        fr = [float(t.get("fraction", 1.0)) for t in ((plan_.get("exits") or {}).get("targets") or [])]
        if len(fr) == 1 and fr[0] < 1:  # a size worked out from the risk can be one contract, and no less than one can be closed (FU3)
            all_ = sum(1 for t in rec.get("_trades") or [] if t.get("exit_reason") == "target" and max(1, math.floor(fr[0] * t["contracts"] + 0.5)) >= t["contracts"])
            if all_:
                out.append(f"On {all_} trade{'s' if all_ != 1 else ''} the target closed the whole position, not {100 * fr[0]:g}% of it: one contract is the least that can be closed.")
        if len(fr) > 1:  # F10: a target closes at least one contract, so with few contracts the first target can take them all
            short = sum(1 for t in rec.get("_trades") or [] if sum(max(1, int(math.floor(x * t["contracts"] + 0.5))) for x in fr) > t["contracts"])
            if short:
                out.append(f"{short} trades had too few contracts for the {len(fr)} targets: each target closes at least one contract, so the earlier "
                           "targets closed the whole position and the later ones were never used.")
        if rec.get("plan", {}).get("costs", {}).get("commission_per_side") is None:
            out.append("Commission is Strata's assumption (2.25 a side a mini, 0.60 a micro); set costs.commission_per_side to your own.")
        out.append("Simulated trades on recorded bars: fills are bar-based (no order book, queue or market impact).")
        out += [str(x) for x in rec.get("engine_notes") or []]
        if biv:
            out.append(f"95% intervals: {T.INTERVAL}.")
    out += _order_notes(rec)
    none = _no_interval(rec)
    out += [str(x) for x in rec.get("study_notes") or [] if str(x) not in out and not (none and str(x).startswith("95% intervals: "))]
    if none:
        out.append(none)
    for lim in info.limitations:
        if lim not in out:
            out.append(lim)
    out += [f"Data quality: {w}" for w in (quality.get("warnings") or [])[:3]]
    return out


def _order_notes(rec: dict) -> list[str]:
    """How many bars that reached two levels were put in order by finer bars, how many could not be, and why (FU6, FU18)."""
    fin, amb = rec.get("finer"), rec.get("ambiguous") or {}
    if not fin or not rec.get("figures"):
        return []
    f = rec["figures"].get("all") or {}
    if rec.get("kind") == "backtest":
        settled = amb.get("resolved_with_finer_bars") or 0
        left = (amb.get("bars") or 0) - settled  # `bars` counts every bar that reached two levels, put in order or not
    else:
        settled, left = f.get("ordered_with_finer_bars") or 0, (f.get("both_in_one_bar") or 0) + (f.get("undecided_in_break_bar") or 0)
    out = []
    if settled:
        out.append(f"{settled} {'bars that reached two levels were' if settled != 1 else 'bar that reached two levels was'} put in order: {fin['words']}.")
    if left:
        from strata.futures.words import not_these_bars
        why = f"some of {'its' if left == 1 else 'their'} finer bars are missing, or one of them reached both levels itself" if fin.get("used") and not fin.get("without") else fin["words"]
        if other := not_these_bars(rec):
            why = other if left == (amb.get("finer_differ") if rec.get("kind") == "backtest" else f.get("finer_bars_differ")) else f"{other}; for the others, {why}"
        out.append(f"{left} {'bars that reached two levels' if left != 1 else 'bar that reached two levels'} could not be put in order, so both orders are given: {why}.")
    return out


def _no_interval(rec: dict) -> str | None:
    """Why a result that would carry a 95% interval has none."""
    iv = rec.get("intervals")
    if rec.get("status") != "confirmed" or iv is None:
        return None
    n = len(rec.get("equity") or []) if rec.get("kind") == "backtest" else (rec.get("trade_dates") or {}).get("used")
    if (iv.get("net_pnl") if rec.get("kind") == "backtest" else not iv or any(iv.values())):
        return None
    if n is not None and n < intervals.LEAST_DATES:
        return f"No 95% interval is given: {n} trade date{'s are' if n != 1 else ' is'} too few to tell how much the figures can vary (it takes {intervals.LEAST_DATES})."
    if rec.get("kind") == "backtest" and no_range(rec) == "trades":
        k = trade_days(rec)
        return f"No 95% interval is given: {k} trade date{'s' if k != 1 else ''} with a trade {'are' if k != 1 else 'is'} too few to tell how much the figures can vary (it takes {intervals.LEAST_TRADED})."
    return "No 95% interval is given: the trade dates came out alike, so they do not show how much the figures can vary."


def info_dict(info: T.SeriesInfo) -> dict:
    return {k: (str(v) if v is not None and not isinstance(v, (int, float, str, bool, list, tuple, dict)) else v) for k, v in asdict(info).items()}
