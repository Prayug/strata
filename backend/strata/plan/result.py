"""Running a price-history plan, and saying what came out.

`run_study(plan)` checks the plan, calculates it twice (strata.plan.study and strata.plan.recheck, written independently from
docs/PLAN_CALCULATION.md), compares the two session by session, and returns one result: the reading of the plan in plain
English, the figures, a headline sentence built from the figures by fixed rules, the notes a reader needs, and the verdict of
the comparison. When the two calculations disagree the result is WITHHELD: no headline figure, both sets of figures, and the
places where they differ.

Nothing here is written by a language model, and nothing a model writes can change a figure.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from datetime import date
from typing import Callable

from strata.plan import agree, render, schema as S, stats, validate as V

METHOD = ("Calculated twice by two independently written programs (a column engine and a session-by-session interpreter) from one "
          "written definition, and compared session by session.")
SMALL_SAMPLE = 30
MAX_MODEL_ROWS = 20
WITHHELD_NOTE = "The two calculations must agree session for session before a figure is shown. This disagreement is a defect to report, not a result."


# ----------------------------------------------------------------------------- formatting
# `interval_basis`: the method behind a study measure's range, in words (for an outcome over several sessions the block range of
# stats.allow_for_overlap replaces it, as `interval_method`); the p-values beside it carry their own `method` (z, fisher_exact, welch)
INTERVAL_SHARE = "Wilson score interval, sessions taken as independent; p-values here are two-sided"
INTERVAL_MEAN = "Student t interval of the mean, sessions taken as independent; p-values here are two-sided"

def _zero_unsigned(text: str) -> str:
    """A figure that shows as zero is written without a sign: "-0.00%" (a value of -0.001, or a negated zero) tells a reader nothing."""
    return text.replace("-", "", 1).replace("+", "", 1) if not any(c in "123456789" for c in text) else text


def no_negative_zero(x):
    """The same result with every -0.0 written as 0.0 (a calculator that negates a zero gives the first; they are one number)."""
    if isinstance(x, float):
        return 0.0 if x == 0 else x
    if isinstance(x, dict):
        return {k: no_negative_zero(v) for k, v in x.items()}
    if isinstance(x, list):
        return [no_negative_zero(v) for v in x]
    if isinstance(x, tuple):
        return tuple(no_negative_zero(v) for v in x)
    return x


def fmt(x, kind: str = V.NUMBER, signed: bool = False) -> str:
    """A figure as a person reads it, by the kind of value it is."""
    if x is None:
        return "n/a"
    return _zero_unsigned(_fmt(float(x), kind, signed))


def _fmt(x: float, kind: str, signed: bool) -> str:
    if kind == V.PERCENT:
        return f"{x:+.2f}%" if signed else f"{x:.2f}%"
    if kind == V.PRICE:
        return f"-${-x:,.2f}" if x < 0 else f"${x:,.2f}"
    if kind == V.POINTS:
        return f"{x:+,.2f} points" if signed else f"{x:,.2f} points"
    if kind == V.TIME:
        return V.hhmm(int(round(x)))
    if kind == V.VOLUME:
        return f"{x:,.0f} shares"
    if kind == V.COUNT:
        return f"{x:,.0f}" if x == int(x) else f"{x:,.2f}"
    if kind == V.VIX:
        return f"{x:.2f}"
    return render.num(round(x, 4))


def pct(x) -> str:
    return "n/a" if x is None else _zero_unsigned(f"{float(x):.1f}%")


def count(n: int, word: str = "session") -> str:
    return f"{n:,} {word}{'' if n == 1 else 's'}"


def _signed(v: S.Node) -> bool:
    """A change is written with its sign; a size (abs), a price or a time is not."""
    return V.kind(v) in (V.PERCENT, V.POINTS) and not (isinstance(v, S.Math) and v.op == "abs")


# a plan (its assumptions, title or group labels) that calls a value basis points: "basis points", "basis-point", "bp", "bps"
_BASIS_POINTS = re.compile(r"\bbasis[- ]points?\b|\bbps?\b", re.I)


def _plan_texts(plan) -> list[str]:
    """The words of a plan (a schema node or its stored JSON) that may name the unit of its values."""
    if plan is None:
        return []
    d = plan if isinstance(plan, dict) else plan_json(plan)
    out = [str(a) for a in d.get("assumptions") or []] + [str(d.get("title") or "")]
    return out + [str(g.get("label") or "") for g in d.get("groups") or [] if isinstance(g, dict)]


def measure_unit(measure: S.Node, plan=None) -> tuple[str, str | None]:
    """(kind, unit label) of a statistics measure's value as a reader is shown it (users r2, A1, contract C-1). A bare percent
    change is "percent". A percent change the plan multiplies or divides by a constant is "number", with the unit the measure
    declares (`unit`), or "bp" when the factor is 100 and the plan or its assumptions call it basis points, or no label (the bare
    number). It is worked out from the plan whenever a result is read, so a result stored before the plan had `unit` reads the
    same way. Any other value: its kind and no label."""
    v = getattr(measure, "value", None)
    if v is None:
        return V.NUMBER, None
    k, label = V.shown_kind(v), getattr(measure, "unit", None)
    if k == V.NUMBER and V.kind(v) == V.PERCENT and not label:
        s, texts = V.percent_scale(v), _plan_texts(plan)
        if s is not None and abs(s - 100.0) < 1e-9 and any(_BASIS_POINTS.search(t) for t in texts):
            label = "bp"
        elif s is not None and s > 0 and float(s * 100).is_integer():
            # a percent change times s is, exactly, the dollars made on $(100 s): times 100 is dollars per $10,000. Said so only
            # when the plan names that sum ("buy $10,000 of shares"), never guessed
            money = f"${int(s * 100):,}"
            if any(re.search(re.escape(money) + r"(?![\d,])", t) for t in texts):
                label = f"$ per {money}"
    return k, (label or None) if k == V.NUMBER else None


def fmt_measure(x, measure: S.Node, plan=None) -> str:
    """A figure of a statistics measure in the unit a reader is shown (measure_unit): "+14.79 bp", "$1,203.10", "-0.40%"."""
    if x is None:
        return "n/a"
    k, label = measure_unit(measure, plan)
    v = getattr(measure, "value", None)
    sg = _signed(v) if v is not None else False
    if k == V.NUMBER and V.kind(v) == V.PERCENT:  # a scaled percent change: two decimals, its sign, and its unit
        text = _zero_unsigned(f"{float(x):+,.2f}" if sg else f"{float(x):,.2f}")
        return f"{text} {label}" if label else text
    return fmt(x, k, sg)


def plan_json(plan: S.Node) -> dict:
    return plan.model_dump(mode="json", by_alias=True, exclude_none=True)


def plan_id(plan: S.Node, fingerprint: str = "") -> str:
    blob = json.dumps(plan_json(plan), sort_keys=True, separators=(",", ":")) + "|" + fingerprint
    return hashlib.sha256(blob.encode()).hexdigest()[:12]


# ----------------------------------------------------------------------------- figures of one measure
def figures(m: dict, measure: S.Node, brief: bool = False) -> dict:
    """The figures of a calculated measure without its per-session lists, with the uncertainty that belongs to them. `brief`
    keeps only the main figures (for one group among many)."""
    t = m.get("type")
    if brief and t == "frequency":
        return {"type": t, "k": m["k"], "n": m["n"], "percent": m.get("percent")}
    if brief and t == "statistics":
        return {k: m.get(k) for k in ("type", "n", "mean", "median", "share_positive")}
    if brief and t in ("time_distribution", "path"):
        return {"type": t, "n": m.get("n")}
    if t == "frequency":
        out = {"type": t, "k": m["k"], "n": m["n"], "percent": m.get("percent"), "outcome_unknown": len(m.get("unknown") or []), "baseline": m.get("baseline")}
        w = stats.wilson(m["k"], m["n"])
        if w:
            out["interval_95"] = [round(w[0], 2), round(w[1], 2)]
            out["interval_basis"] = INTERVAL_SHARE   # named, so a reader can check it (users_r1 statistician: "the method is never named")
        b = m.get("baseline") or {}
        if b.get("n") and m["n"] and b["n"] > m["n"]:
            rest = stats.two_proportions(m["k"], m["n"], b["k"] - m["k"], b["n"] - m["n"])
            if rest:
                out["against_other_sessions"] = {"other_k": b["k"] - m["k"], "other_n": b["n"] - m["n"], "other_percent": 100 * (b["k"] - m["k"]) / (b["n"] - m["n"]),
                                                 "difference_points": rest["difference_points"], "p_value": rest["p_value"], "method": rest["method"]}
        return stats.allow_for_overlap(out, m, stats.horizon(measure))  # an outcome over several sessions: block range, no z-test
    if t == "statistics":
        out = {k: m.get(k) for k in ("type", "n", "mean", "median", "std", "min", "max", "percentiles", "share_positive", "share_negative", "share_zero", "no_value", "baseline")}
        mi = stats.mean_interval([v for _, v in (m.get("values") or [])])
        if mi:
            out["mean_interval_95"] = [mi["low"], mi["high"]]
            out["t_against_zero"] = mi["t"]
            out["interval_basis"] = INTERVAL_MEAN
        return stats.allow_for_overlap(out, m, stats.horizon(measure))
    if t == "time_distribution":
        vals = sorted(v for _, v in (m.get("values") or []))
        out = {"type": t, "n": m["n"], "no_value": m.get("no_value", 0), "buckets": [b for b in m.get("buckets") or []]}
        if vals:
            out["median_time"] = V.hhmm(int(vals[len(vals) // 2] if len(vals) % 2 else (vals[len(vals) // 2 - 1] + vals[len(vals) // 2]) // 2))
            out["earliest"], out["latest"] = V.hhmm(int(vals[0])), V.hhmm(int(vals[-1]))
        return out
    if t == "path":
        return {k: m.get(k) for k in ("type", "n", "left_out", "length_minutes", "steps")}
    if t == "race":
        out = {k: m.get(k) for k in ("type", "n", "a_first", "b_first", "same_minute", "neither", "not_evaluable")}
        if m.get("n"):
            out["percent"] = {k: 100 * m[k] / m["n"] for k in ("a_first", "b_first", "same_minute", "neither")}
        return out
    if t == "rows":
        return {"type": t, "total": m.get("total"), "columns": m.get("columns"), "rows": (m.get("rows") or [])[:MAX_MODEL_ROWS], "rows_shown": min(len(m.get("rows") or []), MAX_MODEL_ROWS),
                "rows_available": len(m.get("rows") or [])}
    if t == "count":
        return {k: m.get(k) for k in ("type", "selected", "in_period", "not_evaluable", "evaluable", "percent")}
    return {"type": t}


# ----------------------------------------------------------------------------- the sentence that states the figures
def state(m: dict, measure: S.Node, who: str = "", plan=None) -> str:
    """One sentence that states the figures of a measure. `who` names the sessions ("qualifying sessions", "Mondays"). `plan`
    (the whole plan) is read for the unit of a scaled value (measure_unit)."""
    t = m.get("type")
    of = who or "sessions"
    if t == "frequency":
        if not m["n"]:
            return f"There is no {of[:-1] if of.endswith('s') else of} on which the outcome can be determined."
        return f"On {m['k']:,} of {m['n']:,} {of} ({pct(m.get('percent'))}), {render.condition(measure.outcome)}."
    if t == "statistics":
        if not m["n"]:
            return f"There is no {of[:-1] if of.endswith('s') else of} with a value."
        sg = _signed(measure.value)
        f = lambda x: fmt_measure(x, measure, plan)  # noqa: E731
        if m["n"] == 1:
            return f"On the one {of[:-1] if of.endswith('s') else of} with a value, {render.value(measure.value)} is {f(m['mean'])}."
        tail = f"; it is above zero on {pct(100 * m['share_positive'])} of them" if sg and m.get("share_positive") is not None else ""
        return (f"Across {m['n']:,} {of}, {render.value(measure.value)} averages {f(m['mean'])} (median {f(m['median'])}; from {f(m['min'])} to {f(m['max'])}){tail}.")
    if t == "time_distribution":
        if not m["n"]:
            return f"There is no {of[:-1] if of.endswith('s') else of} with a value."
        top = max(m["buckets"], key=lambda b: (b["count"], -int(b["start"][:2]) * 60 - int(b["start"][3:])))
        return (f"Across {m['n']:,} {of}, {render.value(measure.value)} falls most often between {top['start']} and {top['end']} "
                f"({top['count']:,} sessions, {pct(100 * top['share'] if top.get('share') is not None else None)}).")
    if t == "path":
        if not m["n"] or not m.get("steps"):
            return f"There is no {of[:-1] if of.endswith('s') else of} with a complete path."
        last = m["steps"][-1]
        low = min(m["steps"], key=lambda s: s["mean"])
        high = max(m["steps"], key=lambda s: s["mean"])
        at = lambda s: s.get("label") or f"{s['offset_minutes']} minutes in"  # noqa: E731
        return (f"Across {m['n']:,} {of}, the average path from {render.at(measure.from_)} to {render.at(measure.to)} ends at {last['mean']:+.2f}% (median {last['median']:+.2f}%); "
                f"its lowest point is {low['mean']:+.2f}% at {at(low)} and its highest {high['mean']:+.2f}% at {at(high)}.")
    if t == "race":
        if not m["n"]:
            return f"There is no {of[:-1] if of.endswith('s') else of} with one-minute bars to decide it."
        p = lambda k: f"{m[k]:,} ({pct(100 * m[k] / m['n'])})"  # noqa: E731
        return (f"Of {m['n']:,} {of}: the price {render.reaches(measure.a)} first on {p('a_first')}; it {render.reaches(measure.b)} first on {p('b_first')}; "
                f"both happen in the same minute (order unknown) on {p('same_minute')}; neither happens on {p('neither')}.")
    if t == "rows":
        total, shown = m.get("total") or 0, len(m.get("rows") or [])
        order = {"date": "the earliest", "date_desc": "the latest", "first_column": "those with the smallest value in the first column", "first_column_desc": "those with the largest value in the first column"}[measure.order]
        return f"{count(total)} meet{'s' if total == 1 else ''} the conditions" + (f"; {order} {shown:,} are listed." if shown < total else ".")
    if t == "count":
        ev = m.get("evaluable", m["in_period"] - (m.get("not_evaluable") or 0))
        if ev == m["in_period"]:
            return f"{m['selected']:,} of {m['in_period']:,} sessions in the period ({pct(m.get('percent'))}) meet the conditions."
        if not ev:
            return f"The conditions cannot be checked on any of the {m['in_period']:,} sessions in the period."
        return (f"{m['selected']:,} of the {ev:,} sessions on which the conditions can be checked ({pct(m.get('percent'))}) meet them; "
                f"on the other {m['in_period'] - ev:,} of the period's {m['in_period']:,} sessions they cannot be checked.")
    return ""


def _key_figure(m: dict) -> str:
    """The one figure of a measure used when groups are set side by side."""
    t = m.get("type")
    if t == "frequency":
        return f"{pct(m.get('percent'))} ({m['k']:,} of {m['n']:,})" if m["n"] else "no session"
    if t == "statistics":
        return f"average {m['mean']:+.3f}, median {m['median']:+.3f} ({m['n']:,} sessions)" if m["n"] else "no session"
    if t == "race":
        return f"first {m['a_first']:,}, second {m['b_first']:,}, neither {m['neither']:,} of {m['n']:,}" if m["n"] else "no session"
    if t == "count":
        return f"{m['selected']:,} sessions"
    if t == "rows":
        return f"{m.get('total') or 0:,} sessions"
    if t == "time_distribution":
        return f"{m['n']:,} sessions"
    if t == "path":
        return f"ends at {m['steps'][-1]['mean']:+.2f}% ({m['n']:,} sessions)" if m.get("n") and m.get("steps") else "no session"
    return ""


def _group_figure(m: dict, measure: S.Node, plan=None) -> str:
    if m.get("type") == "statistics" and m.get("n"):
        return f"average {fmt_measure(m['mean'], measure, plan)}, median {fmt_measure(m['median'], measure, plan)} ({m['n']:,} sessions)"
    return _key_figure(m)


def headline(plan: S.Study, a: dict) -> str:
    sym = plan.symbol
    who = "qualifying sessions" if plan.where else "sessions"
    if plan.groups:
        bits = []
        for g, r in zip(plan.groups, a.get("groups") or []):
            bits.append(f"{g.label}: {_group_figure(r['measure'], g.measure or plan.measure, plan)}")
        diff = ""
        ms = [r["measure"] for r in a.get("groups") or []]
        if len(ms) == 2 and all(x.get("type") == "frequency" and x["n"] for x in ms):
            diff = f" The difference is {abs(ms[0]['percent'] - ms[1]['percent']):.1f} percentage points."
        return f"{sym}. " + "; ".join(bits) + "." + diff
    if plan.split_by is not None:
        rows = a.get("split") or []
        shown = [f"{r['group']}: {_group_figure(r['measure'], plan.measure, plan)}" for r in rows if r.get("selected")]
        if not shown:
            return f"{sym}: no session in the period meets the conditions."
        if len(shown) > 8:
            shown = shown[:4] + [f"... ({len(shown) - 8} more) ..."] + shown[-4:]
        return f"{sym}, {render.split(plan.split_by)}. " + "; ".join(shown) + "."
    m = a["measure"]
    if not a.get("selected") and m.get("type") != "count":
        return f"{sym}: no session in the period meets the conditions."
    return f"{sym}. {state(m, plan.measure, who, plan)}"


def _scaled(measure: S.Node) -> bool:
    """A statistics measure whose value is a percent change scaled by a constant (shown as a number, not a percent)."""
    v = getattr(measure, "value", None)
    return isinstance(measure, S.Statistics) and v is not None and V.kind(v) == V.PERCENT and V.shown_kind(v) != V.PERCENT


def read_units(rec: dict) -> dict:
    """A stored study as it is READ: the sentences of each statistics measure whose value is a scaled percent change (the
    record's headline and each measure's headline under `more`) said again from the stored figures in the unit measure_unit
    gives, instead of with "%" (users r2, A1). The stored file is not rewritten and no figure changes: a copy is returned (the
    record itself when nothing applies: a backtest, a withheld or empty study, a plan with no scaled measure)."""
    if not isinstance(rec, dict) or rec.get("kind") != "study" or rec.get("status") != "confirmed":
        return rec
    try:
        plan = S.Study.model_validate(rec.get("plan") or {})
        ms = plan.measures()
        if not any(_scaled(m) for m in ms):
            return rec
        more = [m for m in rec.get("more") or [] if isinstance(m, dict)]
        if len(more) != len(ms) - 1:
            return rec
        lead = f"{plan.symbol}. "
        head = str(rec.get("headline") or "")
        olds = [str(m.get("headline") or "") for m in more]
        for h in reversed(olds):  # the record's headline is the first measure's followed by the others' (run_study)
            tail = h[len(lead):] if h.startswith(lead) else h
            if tail and head.endswith(" " + tail):
                head = head[:-len(tail) - 1]
        raws = [(rec.get("_raw") or {}).get("first")] + [(m.get("_raw") or {}).get("first") for m in more]
        news = []
        for m, raw, old in zip(ms, raws, [head] + olds):
            sub = plan.model_copy(update={"measure": m, "more_measures": []})
            news.append(headline(sub, raw) if _scaled(m) and isinstance(raw, dict) and raw.get("measure") else old)
    except Exception:  # noqa: BLE001  a record this cannot read is shown as it was stored
        return rec
    out = dict(rec)
    out["headline"] = " ".join([news[0]] + [h[len(lead):] if h.startswith(lead) else h for h in news[1:]])
    if more:
        out["more"] = [{**m, "headline": h} for m, h in zip(more, news[1:])]
    return out


def head_units(h: dict, record_path) -> dict:
    """A stored HEAD (the short file the Library list and list_research read) as it is read: a confirmed study whose headline was
    stored with "%" on a scaled percent change gets the headline read_units says for its record (users r2 A1, contract C-1: the
    Library card said "+14.79%" for dollars per $10,000 while the result page said "+14.79 $ per $10,000"). A head holds no plan, so
    the record itself is read, only for a confirmed study whose headline holds "%"; callers keep the answer with the parsed head.
    The head file is not rewritten and no figure changes; anything that cannot be read leaves the head as it was stored."""
    if not isinstance(h, dict) or h.get("kind") != "study" or h.get("status") != "confirmed" or "%" not in str(h.get("headline") or ""):
        return h
    try:
        from pathlib import Path
        rec = json.loads(Path(record_path).read_text())
    except (OSError, ValueError):
        return h
    if not isinstance(rec, dict) or rec.get("headline") != h.get("headline"):
        return h  # the head does not say what its record says: left as it is
    said = read_units(rec).get("headline")
    return {**h, "headline": said} if isinstance(said, str) and said and said != h.get("headline") else h


# ----------------------------------------------------------------------------- notes
def notes(plan: S.Study, a: dict) -> list[str]:
    out: list[str] = []
    s = a.get("sessions") or {}
    if s.get("in_period"):
        out.append(f"Period covered: {s.get('first')} to {s.get('last')}, {s['in_period']:,} sessions ({s.get('with_minute_bars', 0):,} of them with one-minute bars).")
    else:
        out.append("No stored session falls in the period asked for.")
    ne = len(a.get("not_evaluable") or [])
    if ne:
        # what can be missing, as examples and not as the cause: which of them it was for a session is not known here (get_rows
        # shows every session's values). No date of this machine's data is written into the sentence
        it = "it" if ne == 1 else "them"
        why = (f"something the conditions or the measure need does not exist for {it}, for example one-minute bars for that session, a time of day after "
               "an early close at 13:00 (or, said in another zone, outside the regular session that day), a session beyond either end of the history, or "
               "a VIX value") if V.uses_minutes(plan) else \
              f"something the conditions or the measure need does not exist for {it}, for example a session beyond either end of the history, or a value that is not stored"
        out.append(f"{count(ne)} could not be evaluated and {'is' if ne == 1 else 'are'} left out: {why}.")
    m = a.get("measure") or {}
    n = m.get("n", m.get("selected", m.get("total")))
    if isinstance(n, int) and 0 < n < SMALL_SAMPLE and not plan.groups and plan.split_by is None:
        out.append(f"Only {count(n)} {'is' if n == 1 else 'are'} behind this figure: too few to rely on.")
    if m.get("type") == "frequency" and m.get("unknown"):
        one = len(m["unknown"]) == 1
        out.append(f"On {count(len(m['unknown']))} that met the conditions the outcome could not be determined; {'it is' if one else 'they are'} in neither count.")
    if m.get("type") == "statistics" and m.get("no_value"):
        out.append(f"{count(m['no_value'])} that met the conditions {'has no value and is' if m['no_value'] == 1 else 'have no value and are'} not in the statistics.")
    if m.get("type") == "race" and m.get("not_evaluable"):
        # examples of what can be missing, not the cause (which of them it was for a session is not known here): a level taken from
        # the session before has no value on the first stored session, though that session has its bars and its whole window
        one = m["not_evaluable"] == 1
        out.append(f"{count(m['not_evaluable'])} that met the conditions could not be evaluated and {'is' if one else 'are'} not in the counts: something "
                   f"the race needs does not exist for {'it' if one else 'them'}, for example one-minute bars for that session, a time of day outside it, "
                   "or the value of a level (one taken from an earlier session that is not stored, or from a time of day that session did not have).")
    if m.get("type") == "path" and m.get("left_out"):
        one = m["left_out"] == 1
        out.append(f"{count(m['left_out'])} that met the conditions {'is' if one else 'are'} left out of the path: something it needs is missing for "
                   f"{'it' if one else 'them'}, for example a whole window of one-minute bars of the common length (an early close, missing bars, or "
                   "another window length), or a usable price to measure the path from.")
    if a.get("split_no_value"):
        one = a["split_no_value"] == 1
        out.append(f"{count(a['split_no_value'])} {'has' if one else 'have'} no value to be grouped by and {'is' if one else 'are'} in no group.")
    for g, r in zip(plan.groups, a.get("groups") or []):
        gm = r.get("measure") or {}
        gn = gm.get("n", gm.get("selected", gm.get("total")))
        if isinstance(gn, int) and 0 < gn < SMALL_SAMPLE:
            out.append(f"The group {g.label!r} has only {count(gn)}.")
    # an outcome spanning several sessions gets its ranges from whole blocks and no independent-sessions test (stats.allow_for_overlap):
    # the general sentence would be false beside those ranges (users r1 #209)
    spans = [stats.horizon(plan.measure)] + [stats.horizon(g.measure or plan.measure) for g in plan.groups]
    if max(spans) >= stats.OVERLAP_SPAN:
        out.append("The 95% ranges come from whole blocks of sessions taken as the independent draws, as named beside each range; "
                   "no p-value is given where neighbouring sessions share the outcome.")
    else:
        out.append("Intervals and p-values treat sessions as independent; volatile days cluster, so the real uncertainty is larger.")
    return out


# ----------------------------------------------------------------------------- the whole result
def _calculators() -> tuple[Callable, Callable]:
    from strata.plan import recheck, study
    return study.calculate, recheck.calculate


def run_study(plan: S.Study, store=None, calculators: tuple[Callable, Callable] | None = None) -> dict:
    """Check, calculate twice, compare, and describe. Raises validate.PlanError for a plan that cannot be calculated. The key
    `_raw` holds what the calculation returned (the per-session lists), for the evidence behind the figures; it is not shown.

    A plan with several measures is run once per measure, each as a plan of its own (the same sessions, a different thing
    measured): the first measure's record, with the others under `more`. One unconfirmed measure withholds the whole result."""
    V.require(plan)
    if not plan.more_measures:
        return _run_one(plan, store, calculators)
    subs = [plan.model_copy(update={"measure": m, "more_measures": []}) for m in plan.measures()]
    recs = [_run_one(p, store, calculators) for p in subs]
    out = dict(recs[0])
    out.update({"plan": plan_json(plan), "reading": render.sentence(plan), "parts": render.parts(plan), "conventions": render.conventions(plan)})
    out["measure"] = render.measure(subs[0].measure)
    out["more"] = [{"measure": render.measure(p.measure), **{k: r.get(k) for k in ("status", "headline", "figures", "notes", "check", "_raw")}} for p, r in zip(subs[1:], recs[1:])]
    out["seconds"] = {k: round(sum((r.get("seconds") or {}).get(k, 0.0) for r in recs), 3) for k in ("first", "second")}
    if any(r["status"] == "withheld" for r in recs):
        # V11, after the evaluation: the record's own check holds the differences of EVERY withheld measure, each saying which
        # measure (1 = the first) it belongs to, so that the headline's pointer to them is true whichever measure differs. Each
        # measure under `more` keeps its own check as well.
        diffs, total = [], 0
        for i, r in enumerate(recs, start=1):
            c = r.get("check") or {}
            if r["status"] == "withheld":
                diffs += [{**d, "measure": i} for d in c.get("differences") or []]
                total += int(c.get("differences_total") or 0)
        out["check"] = {"method": METHOD, "agree": False, "differences": diffs[:12], "differences_total": total}
        out["status"] = "withheld"
        if recs[0]["status"] != "withheld":
            out["notes"] = [WITHHELD_NOTE] + list(out.get("notes") or [])
        out["headline"] = withheld_headline(out)
        return out
    lead = f"{plan.symbol}. "
    out["headline"] = " ".join([recs[0]["headline"]] + [h[len(lead):] if h.startswith(lead) else h for h in (r["headline"] for r in recs[1:])])
    return out


def _not_stored_note(plan: S.Study, sessions: dict | None, store) -> list[str]:
    """Which exchange days inside the period have no prices, by name: they are not counted, and the day before one is followed by the day after it (V14: this was not said)."""
    from strata.core import calendar as cal
    from strata.plan import insight as I
    if not I.not_stored(sessions):
        return []
    from strata.data.store import MarketStore
    have = {str(d)[:10] for d in (store or MarketStore()).read_daily(plan.symbol)["date"].to_list()}
    gone = [d.isoformat() for d in cal.trading_days(*(date.fromisoformat(str(sessions[k])) for k in ("first", "last"))) if d.isoformat() not in have]
    if not gone:
        return []
    named, one = ", ".join(I.day_words(d) for d in gone[:5]), len(gone) == 1
    return [f"No price of {plan.symbol} is stored for {len(gone):,} exchange {'day' if one else 'days'} in between ({named}{'' if len(gone) <= 5 else ' and others'}). {'It is' if one else 'They are'} "
            "not counted, and where the question looks at the day before or the day after, the nearest stored day was taken."]


def _run_one(plan: S.Study, store=None, calculators: tuple[Callable, Callable] | None = None) -> dict:
    first, second = calculators or _calculators()
    t0 = time.time()
    a = first(plan, store)
    t1 = time.time()
    b = second(plan, store)
    t2 = time.time()
    verdict = agree.compare(a, b)
    a, b = no_negative_zero(a), no_negative_zero(b)
    out: dict = {
        "kind": "study",
        "plan": plan_json(plan),
        "reading": render.sentence(plan),
        "parts": render.parts(plan),
        "assumptions": list(plan.assumptions),
        "conventions": render.conventions(plan),
        "sessions": a.get("sessions"),
        "conditions": [{"text": render.condition(c), **{k: r.get(k) for k in ("true", "false", "unknown", "cumulative_true")}} for c, r in zip(plan.where, a.get("conditions") or [])],
        "selected": len(a.get("selected") or []),
        "not_evaluable": len(a.get("not_evaluable") or []),
        "check": {"method": METHOD, "agree": verdict["agree"], "differences": verdict["differences"][:12], "differences_total": len(verdict["differences"])},
        "seconds": {"first": round(t1 - t0, 3), "second": round(t2 - t1, 3)},
    }
    if not verdict["agree"]:
        out["status"] = "withheld"
        out["headline"] = withheld_headline(out)
        out["figures"] = {"first_calculation": _all_figures(plan, a), "second_calculation": _all_figures(plan, b)}
        out["notes"] = [WITHHELD_NOTE]
        out["_raw"] = {"first": a, "second": b}
        return out
    out["status"] = "confirmed" if (a.get("selected") or (a.get("measure") or {}).get("type") == "count" or plan.groups) else "empty"
    out["headline"] = headline(plan, a)
    out["figures"] = _all_figures(plan, a)
    out["notes"] = notes(plan, a) + _not_stored_note(plan, a.get("sessions"), store) + render.ex_dividend_note(plan, a.get("selected") or [], store)
    out["_raw"] = {"first": a}
    return out


_PLACES = {"sessions": "the sessions of the period", "conditions": "the number of conditions counted", "selected": "the sessions selected",
           "dates": "the sessions selected", "not_evaluable": "the sessions that could not be evaluated", "measure": "the measure",
           "split": "the groups", "groups": "the groups", "split_no_value": "the sessions with no value to split them by"}


def difference_in_words(d: dict, measure: str = "the measure") -> str:
    """What a difference found by strata.plan.agree.compare lies in, in plain words, with none of the two calculations' values
    (those are what is withheld): "the sessions selected: the two calculations pick different sessions". `measure` names what
    a difference in the measure is a difference in (a backtest's entry moments: "the entry minutes"). A difference that says
    which of a plan's several measures it belongs to (V11, after the evaluation: `measure`, 1 = the first) names it."""
    if not isinstance(d, dict):
        return "another part of the result"
    where = str(d.get("where") or "")
    group = re.match(r"(split|groups)\[.*?\]\.", where)
    rest = where[group.end():] if group else where
    head = re.split(r"[.\[]", rest, maxsplit=1)[0]
    cond = re.match(r"conditions\[(\d+)\]", rest)
    k = d.get("measure")
    which = isinstance(k, int) and not isinstance(k, bool) and k > 0
    if cond:
        place = f"the counts of condition {int(cond.group(1)) + 1}"
    elif head == "measure" and which:
        place = f"measure {k} of the plan"
    else:
        place = measure if head == "measure" else _PLACES.get(head, "another part of the result")
    if which and head != "measure":
        place += f" (for measure {k} of the plan)"
    what = str(d.get("what") or "")
    return place + (" (in one of the groups)" if group else "") + (f": {what}" if what else "")


# the names of the backtest's checks (strata.plan.backtest) that are not said by their own counts
MOMENTS_CHECK = "the two calculations of the entry moments agree"
FIGURES_CHECK = "the audit's figures equal the record's"


def _whole(x) -> int | None:
    return x if isinstance(x, int) and not isinstance(x, bool) else None


def share_in_words(failed: int, checked: int) -> str:
    """The share of the items checked that failed, in words: "under 1%", "about 31%", "all" or "over 99%" of those checked."""
    if failed >= checked:
        return "all of those checked"
    p = 100 * failed / checked
    if p < 1:
        return "under 1% of those checked"
    return "over 99% of those checked" if round(p) >= 100 else f"about {round(p)}% of those checked"


ALL_FAILED = "all of those checked failed"


def every_item_failed(failed, checked) -> bool:
    """Every item checked failed: the number failed is then the `checked` count itself, which is never said."""
    n, of = _whole(failed), _whole(checked)
    return n is not None and of is not None and of > 0 and n == of


def failed_check_in_words(c: dict) -> str:
    """A failed check of a backtest in words that hold no value of the withheld record (V11, after the evaluation): how many
    items failed and what share of those checked that is, "1 failed (under 1% of those checked)". Its `checked` is never
    said: it is often the record's own count of trades, which is withheld. When every item checked failed, the number failed
    IS that count, so no number is said: "all of those checked failed". The check that compares the audit's figures with
    the record's counts differing figures as `failed`: "4 figures differ". The check of the entry moments states no count:
    its `failed` counts differences, not moments, and its `checked` was the first calculation's own disputed count."""
    if not isinstance(c, dict):
        return "failed"
    n, of = _whole(c.get("failed")), _whole(c.get("checked"))
    if c.get("name") == MOMENTS_CHECK:
        return "the two calculations pick different sessions or minutes"
    if c.get("name") == FIGURES_CHECK:
        return f"{n} figure{'s differ' if n != 1 else ' differs'}" if n else "failed"
    if not n or n < 0:
        return "failed"
    if every_item_failed(n, of):
        return ALL_FAILED
    return f"{n} failed" + (f" ({share_in_words(n, of)})" if of and of > 0 and n <= of else "")


# ----------------------------------------------------------------------------- what is said of a WITHHELD result
# V11, after the evaluation. A withheld result is not an answer: its headline says that it is withheld, what failed or where
# the two calculations differ, and where the values are, and holds none of them. It is built from the record's check every
# time a withheld record is served (strata.plan.toolkit), so a record stored by older code, whose headline held values, is
# said in these words too.
WHERE_THE_VALUES_ARE = ("the result's technical details (for an AI client: under `unconfirmed` in the result); none of those values is an answer.")


def withheld_differences(rec: dict) -> tuple[list[dict], int]:
    """The differences of a withheld study (each with the number of its measure when the plan has several) and how many
    there are in all. A record stored before the differences of every measure were gathered into its own check (its check
    is the first measure's; the others are in `more`) is read too."""
    c = rec.get("check") if isinstance(rec.get("check"), dict) else {}
    diffs = [d for d in c.get("differences") or [] if isinstance(d, dict)]
    total = _whole(c.get("differences_total"))
    total = len(diffs) if total is None else total
    more = [m for m in rec.get("more") or [] if isinstance(m, dict)]
    if more and not any("measure" in d for d in diffs):
        mine = c.get("agree") is False
        diffs, total = ([{**d, "measure": 1} for d in diffs], total) if mine else ([], 0)
        for i, m in enumerate(more, start=2):
            mc = m.get("check") if isinstance(m.get("check"), dict) else {}
            if mc.get("agree") is False or m.get("status") == "withheld":
                ds = [d for d in mc.get("differences") or [] if isinstance(d, dict)]
                diffs += [{**d, "measure": i} for d in ds]
                t = _whole(mc.get("differences_total"))
                total += len(ds) if t is None else t
    return diffs, total


def failed_checks(rec: dict) -> list[dict]:
    """The failed checks of a backtest's record."""
    c = rec.get("check") if isinstance(rec.get("check"), dict) else {}
    checks = c.get("checks") if isinstance(c.get("checks"), list) else []
    return [x for x in checks if isinstance(x, dict) and not x.get("ok")]


def entry_moments_difference(d: dict) -> dict:
    """A difference of the two calculations of a backtest's entry moments, with its place as strata.plan.agree.compare
    gives it (the backtest writes "<position> / <entry>: <place>")."""
    if not isinstance(d, dict):
        return {}
    return {**d, "where": str(d.get("where") or "").rsplit(": ", 1)[-1]}


def coverage_in_words(rec: dict) -> str | None:
    """What a backtest's missing prices are, in one sentence from its coverage block (V12), or None when it has none. The
    counts are of the store's gaps and of the trades held through them, the same the withheld headline gives."""
    cov = rec.get("coverage") if isinstance(rec.get("coverage"), dict) else {}
    k = _whole(cov.get("pairs_missing"))
    if not k or k < 0:
        return None
    t = _whole(cov.get("trades_affected"))
    held = f"; {t:,} trade{'s were' if t != 1 else ' was'} held through {'them' if k != 1 else 'it'}" if t and t > 0 else ""
    return (f"the recorded prices of {k:,} contract-day{'s' if k != 1 else ''} (one option contract on one trading day) were never "
            f"downloaded{held}")


def withheld_reasons(rec: dict) -> list:
    """Why a result is withheld, free of values. A study: each place where the two calculations differ, in plain words. A
    backtest: each failed check, {"name", "in_words"}, one entry for each NAME: two checks can share one (V12: the plan
    layer's count of the missing contract-days and the audit's own count of them are both named "coverage"), and a reader is
    told a thing once."""
    if rec.get("kind") == "backtest":
        out: list = []
        by_name: dict = {}
        for c in failed_checks(rec):
            name = str(c.get("name") or "a check")
            said = (coverage_in_words(rec) if name == "coverage" else None) or failed_check_in_words(c)
            if c.get("name") == MOMENTS_CHECK:
                ex = [x for x in c.get("examples") or [] if isinstance(x, dict)]
                if ex:
                    said += f"; the first difference is in {difference_in_words(entry_moments_difference(ex[0]), 'the entry minutes')}"
            if name in by_name:
                if said not in by_name[name]["in_words"]:
                    by_name[name]["in_words"] += "; " + said
                continue
            by_name[name] = {"name": name, "in_words": said}
            out.append(by_name[name])
        return out
    diffs, _ = withheld_differences(rec)
    return list(dict.fromkeys(difference_in_words(d) for d in diffs))


def withheld_headline(rec: dict) -> str:
    """The headline of a withheld result, from its check alone."""
    if rec.get("kind") == "backtest":
        return _withheld_backtest_headline(rec)
    diffs, total = withheld_differences(rec)
    head = "Withheld: two independent calculations of this plan do not agree, so no figure is given."
    if not diffs:
        return f"{head} What was compared, with the values of both calculations, is in {WHERE_THE_VALUES_ARE}"
    total = max(total, len(diffs))
    return (f"{head} They differ in {total} place{'s' if total != 1 else ''}; the first is in {difference_in_words(diffs[0])}. The differences, "
            f"with the values of both calculations, are in {WHERE_THE_VALUES_ARE}")


def _withheld_backtest_headline(rec: dict) -> str:
    bad = failed_checks(rec)
    names = [c.get("name") for c in bad]
    if names and names[0] == MOMENTS_CHECK:
        ex = [x for x in bad[0].get("examples") or [] if isinstance(x, dict)]
        where = f" The first difference is in {difference_in_words(entry_moments_difference(ex[0]), 'the entry minutes')}." if ex else ""
        return ("Withheld: the two independent calculations of the entry moments do not agree, so nothing was run: they pick different sessions "
                f"or minutes.{where} The differences, with the values of both calculations, are in {WHERE_THE_VALUES_ARE}")
    if names and set(names) == {"coverage"}:
        # V12: not a disagreement either: some (session, contract) pairs the trades were held through were never downloaded, so
        # nothing is known about them. How many pairs (a count of the store's gaps, not of the withheld record's trades)
        k = _whole((rec.get("coverage") or {}).get("pairs_missing")) if isinstance(rec.get("coverage"), dict) else None
        what = f"{k:,} contract-day{'s' if k != 1 else ''}" if k else "some contract-days"
        return (f"Withheld: {what} that these trades were held through {'are' if k != 1 else 'is'} not stored (never downloaded), so it is not "
                "known whether those contracts traded then and the exits cannot be judged. No figure is given. Fetch them and run the plan again; "
                f"which they are, and what the checks found, is in {WHERE_THE_VALUES_ARE}")
    if names == ["late_exits"]:
        # not a disagreement between calculations: the stored prices cannot close these positions when the plan says. How many
        # could not be closed, and what share of the exits checked that is; never "of the N trades" (the withheld count)
        k = _whole(bad[0].get("failed")) or 0
        of = _whole(bad[0].get("checked"))
        if every_item_failed(k, of):
            # V11, after the evaluation: when every exit checked failed, the number failed is the count checked: no number is said
            return ("Withheld: trades could not be closed on the session the plan closes them on (all of those checked failed), because an option "
                    "of the position has no stored price at all on that session. No figure is given, rather than figures with positions held "
                    f"longer than the plan says. What the check found, with the values it compared, is in {WHERE_THE_VALUES_ARE}")
        share = f" ({share_in_words(k, of)})" if k and of and of > 0 and k <= of else ""
        return (f"Withheld: {k} trade{'s' if k != 1 else ''} could not be closed on the session the plan closes {'them' if k != 1 else 'it'} on{share}, "
                "because an option of the position has no stored price at all on that session. No figure is given, rather than figures with "
                f"positions held longer than the plan says. What the check found, with the values it compared, is in {WHERE_THE_VALUES_ARE}")
    if not bad:
        return f"Withheld: a check of this backtest failed, so no figure is given. What the checks found is in {WHERE_THE_VALUES_ARE}"
    # each failed check by its name and its words; never its detail or examples, which carry the withheld figures. A name is
    # said once (V12: the plan layer's count of the missing contract-days and the audit's own are both named "coverage")
    said = withheld_reasons(rec)
    named = "; ".join(f"\"{r['name']}\": {r['in_words']}" for r in said[:3])
    return (f"Withheld: {len(bad)} check{'s' if len(bad) != 1 else ''} of this backtest failed, so no figure is given. Failed: {named}"
            + (f"; and {len(said) - 3} more" if len(said) > 3 else "") + f". What each check found, with the values it compared, is in {WHERE_THE_VALUES_ARE}")


def _all_figures(plan: S.Study, a: dict) -> dict:
    out: dict = {"measure": figures(a.get("measure") or {}, plan.measure)}
    if a.get("split") is not None:
        out["split"] = [{"group": r["group"], "selected": r.get("selected"), "measure": figures(r.get("measure") or {}, plan.measure, brief=len(a["split"]) > 6)} for r in a["split"]]
        if "split_no_value" in a:
            out["split_no_value"] = a["split_no_value"]
    if a.get("groups") is not None:
        out["groups"] = []
        for i, (g, r) in enumerate(zip(plan.groups, a["groups"])):
            f = {"label": g.label, "reading": render.group(g, i, shared=bool(plan.where)), "sessions": (r.get("sessions") or {}).get("in_period"), "selected": len(r.get("selected") or []),
                 "not_evaluable": len(r.get("not_evaluable") or []), "measure": figures(r.get("measure") or {}, g.measure or plan.measure)}
            out["groups"].append(f)
        ms = [(g, r.get("measure") or {}) for g, r in zip(plan.groups, a["groups"])]
        if len(ms) == 2:
            (g1, m1), (g2, m2) = ms
            if m1.get("type") == m2.get("type") == "frequency":
                tp = stats.two_proportions(m1["k"], m1["n"], m2["k"], m2["n"])
                if tp:
                    out["difference"] = {"between": [g1.label, g2.label], "difference_points": tp["difference_points"], "p_value": tp["p_value"], "method": tp["method"]}
            elif m1.get("type") == m2.get("type") == "statistics":
                tm = stats.two_means([v for _, v in m1.get("values") or []], [v for _, v in m2.get("values") or []])
                if tm:
                    out["difference"] = {"between": [g1.label, g2.label], "difference_of_means": tm["difference"], "p_value": tm["p_value"], "method": "welch"}
            stats.withhold_difference(out.get("difference"), max(stats.horizon(g1.measure or plan.measure), stats.horizon(g2.measure or plan.measure)))
    return out


# ----------------------------------------------------------------------------- the sessions behind a figure
def _observables(node: S.Node, out: list, seen: set) -> None:
    """The measured values a condition or measure rests on, in the order written: both sides of a comparison, the level
    and the extreme of a touch, the value of a statistic. Fixed numbers and clock times are not observations."""
    def add(v: S.Node) -> None:
        if isinstance(v, (S.Number, S.Clock)) or V._constant(v):
            return
        key = json.dumps(plan_json(v), sort_keys=True)
        if key not in seen:
            seen.add(key)
            out.append(v)
    if isinstance(node, S.Compare):
        add(node.left), add(node.right)
    elif isinstance(node, S.Between):
        add(node.value), add(node.low), add(node.high)
    elif isinstance(node, S.Touches):
        add(node.level)
        add(S.Extreme(type="highest" if "above" in node.side else "lowest", from_=node.from_, to=node.to, day=node.day))
    elif isinstance(node, S.Before):
        for e in (node.first, node.second):
            add(e.level)
            add(S.FirstTime(event=e, from_=node.from_, to=node.to, day=node.day))
    elif isinstance(node, S.Race):
        for e in (node.a, node.b):
            add(e.level)
            add(S.FirstTime(event=e, from_=node.from_, to=node.to))
    elif isinstance(node, (S.Statistics, S.TimeDistribution, S.Buckets)):
        add(node.value)
    elif isinstance(node, S.Path):
        add(S.Price(at=node.from_)), add(S.Price(at=node.to))
    elif isinstance(node, S.Rows):
        for c in node.columns:
            add(c.value)
    for _, child in V.children(node):
        if isinstance(child, (S.Compare, S.Between, S.Touches, S.Before, S.Race, S.Statistics, S.TimeDistribution, S.Buckets, S.Path, S.Rows, S.All, S.AnyOf, S.Not, S.OnDay,
                              S.Frequency, S.Streak, S.Rolling)) and not isinstance(node, (S.Streak, S.Rolling, S.OnDay)):
            _observables(child, out, seen)


def not_evaluable_why(plan: S.Study, ev: S.Study, by_date: dict, dates: list, group: int | None = None) -> dict[str, str]:
    """{date: why} for sessions the conditions left out (users r2, B5): each condition that cannot be checked on that session
    and the values it has none of there, read from the observations of the evidence plan `ev` (evidence_plan, every_session):
    "condition 1 (the price at 10:00 is above the open) has no value for the price at 10:00". A condition whose missing value is
    not among the columns listed (more than `max_columns` of them, or a value of the previous session) is said to lack a value
    without naming it. Nothing is calculated here that the two calculations did not give."""
    g = plan.groups[group] if group is not None else None
    where = list(plan.where) + (list(g.where) if g is not None else [])
    cols = [c.value for c in ev.measure.columns] if isinstance(ev.measure, S.Rows) else []
    keys = [json.dumps(plan_json(v), sort_keys=True) for v in cols]
    needs = []
    for c in where:
        obs: list = []
        _observables(c, obs, set())
        needs.append([keys.index(k) for k in (json.dumps(plan_json(v), sort_keys=True) for v in obs) if k in keys])
    out: dict[str, str] = {}
    for d in dates:
        row = list(by_date.get(d) or [])
        row += [None] * (len(cols) - len(row))
        bits = []
        for i, (c, idx) in enumerate(zip(where, needs), start=1):
            missing = [render.value(cols[j]) for j in idx if row[j] is None]
            if missing:
                bits.append(f"condition {i} ({render.condition(c)}) has no value for {'; '.join(missing)}")
        out[str(d)] = ("; ".join(bits) if bits else
                       "one of the conditions needs a value that this session does not have (it is not among the columns listed)")
    return out


def evidence_plan(plan: S.Study, group: int | None = None, max_columns: int = 8, every_session: bool = False) -> S.Study:
    """A plan that lists the same sessions with the observations behind the figures: what the measure rests on first, then
    what the conditions rest on. With `every_session` it lists every session of the period instead (the conditions are
    kept as columns only), so that the sessions a condition left out can be looked at too."""
    g = plan.groups[group] if group is not None else None
    measure = (g.measure if g is not None and g.measure is not None else plan.measure)
    where = list(plan.where) + (list(g.where) if g is not None else [])
    vals: list = []
    seen: set = set()
    _observables(measure, vals, seen)
    if plan.split_by is not None and isinstance(plan.split_by, S.Buckets):
        _observables(plan.split_by, vals, seen)
    for c in where:
        _observables(c, vals, seen)
    labels, cols = set(), []
    for v in vals[:max_columns]:
        label = render.value(v)[:60]
        while label in labels:
            label = (label[:56] + " (2)")
        labels.add(label)
        cols.append(S.Column(label=label, value=v))
    return S.Study(symbol=plan.symbol, period=(g.period if g is not None and g.period is not None else plan.period), where=[] if every_session else where,
                   measure=S.Rows(columns=cols, order="date", limit=10000))
