"""Futures plans (V13 F4): read a plan, check it against the language and the stored data, say what to write instead.

`parse` turns a JSON plan into `T.FuturesStudy` or `T.FuturesBacktest`, writes the series choice into it (so that the reading,
and the result id, name the prices read) and raises `PlanError` with every problem, each naming its place in the plan. Nothing
here calculates; nothing here writes to the store.
"""
from __future__ import annotations

from typing import Any, Union

from pydantic import Field, TypeAdapter, ValidationError
from typing_extensions import Annotated

from strata.futures import sessions, specs
from strata.futures import types as T
from strata.plan.validate import PlanError, Problem

BAR_MINUTES = (1, 2, 3, 5, 10, 15, 30, 60)
_PLAN = TypeAdapter(Annotated[Union[T.FuturesStudy, T.FuturesBacktest], Field(discriminator="kind")])


def _fs(store):
    from strata.futures.store import FuturesStore
    if isinstance(store, FuturesStore):
        return store
    return FuturesStore(store)


def _explain(e: ValidationError) -> list[Problem]:
    """pydantic's errors as problems with a dotted path and a sentence (its own message, stripped of its prefix)."""
    out = []
    for err in e.errors()[:20]:
        loc = [str(x) for x in err.get("loc", ()) if not (isinstance(x, str) and x in ("futures_study", "futures_backtest", "function-after[_one()]"))]
        loc = [x for x in loc if not x.startswith(("function-", "tagged-union", "union["))]
        msg = str(err.get("msg", "")).removeprefix("Value error, ")
        if err.get("type") == "extra_forbidden":
            msg = f"`{loc[-1] if loc else '?'}` is not a field here; the futures plan guide (plan_guide topic \"futures\") lists the fields"
        elif err.get("type") == "missing":
            msg = f"`{loc[-1] if loc else '?'}` is required here"
        elif err.get("type") == "union_tag_invalid":
            msg = f"{msg}; see the futures plan guide for the types"
        out.append(Problem(".".join(loc), msg))
    return out


def parse(plan: Any, store) -> T.FuturesStudy | T.FuturesBacktest:
    """A checked plan, with the series it reads written into it; PlanError(problems) otherwise."""
    if isinstance(plan, dict) and set(plan) == {"plan"} and isinstance(plan["plan"], dict):
        plan = plan["plan"]
    if not isinstance(plan, dict):
        raise PlanError([Problem("", "a futures plan is a JSON object")])
    if plan.get("kind") not in T.PLAN_KINDS:
        raise PlanError([Problem("kind", 'write "kind": "futures_study" for a question about what the price did, or "futures_backtest" for a rule tested as trades')])
    plan = dict(plan)
    if isinstance(plan.get("symbol"), str):
        plan["symbol"] = plan["symbol"].strip().upper()
    try:
        node = _PLAN.validate_python(plan)
    except ValidationError as e:
        raise PlanError(_explain(e)) from None
    found = problems(node, store)
    if found:
        raise PlanError(found)
    return with_series(node, store)


def with_series(node, store):
    """The plan with the series choice written into it: a stored series by provider and id, or the roll rule of a series built from
    stored dated contracts. A plan that already names its series keeps it."""
    s = node.series
    if s.id or s.roll:
        return node
    ch = _fs(store).choose(node.symbol, s, node.bar_minutes)
    if ch["kind"] == "built_continuous":
        new = s.model_copy(update={"roll": T.RollRule(), "provider": ch["provider"]})
    else:
        new = s.model_copy(update={"id": ch["id"], "provider": ch["provider"]})
    return node.model_copy(update={"series": new})


def _windows(node) -> list[tuple[str, T.Window]]:
    out: list[tuple[str, T.Window]] = []
    src = node.entry if node.kind == "futures_backtest" else node.measure
    for name in ("window", "of", "watch", "given", "then"):
        w = getattr(src, name, None)
        if isinstance(w, T.Window):
            out.append((f"{'entry' if node.kind == 'futures_backtest' else 'measure'}.{name}", w))
    if node.kind == "futures_study":
        ent = getattr(node.measure, "entries", None)
        if ent is not None and getattr(ent, "window", None) is not None:
            out.append(("measure.entries.window", ent.window))
        for i, w in enumerate(getattr(node.measure, "windows", None) or []):
            out.append((f"measure.windows[{i}]", w))
    return out


def _moments(node) -> list[tuple[str, T.Moment]]:
    out: list[tuple[str, T.Moment]] = []
    for path, w in _windows(node):
        a, b = sessions.window_moments(w)
        out += [(f"{path}.start", a), (f"{path}.end", b)]
    if node.kind == "futures_backtest":
        if node.entry.type == "at_time":
            out.append(("entry.at", node.entry.at))
        if node.exits.flat_at is not None:
            out.append(("exits.flat_at", node.exits.flat_at))
    else:
        m = node.measure
        ent = getattr(m, "entries", None)
        if ent is not None and ent.type == "at_time":
            out.append(("measure.entries.at", ent.at))
        if getattr(m, "horizon", None) is not None and m.horizon.until is not None:
            out.append(("measure.horizon.until", m.horizon.until))
        if m.type == "opening_range":
            out += [("measure.start", m.start), ("measure.until", m.until)]
    return out


def _distances(node) -> list[tuple[str, T.Distance]]:
    out = []
    if node.kind == "futures_backtest":
        e = node.exits
        if e.stop:
            out.append(("exits.stop", e.stop))
        out += [(f"exits.targets[{i}].distance", t.distance) for i, t in enumerate(e.targets)]
        if e.trail:
            out.append(("exits.trail.distance", e.trail.distance))
    else:
        m = node.measure
        for name in ("target", "stop", "continuation", "reversal"):
            d = getattr(m, name, None)
            if isinstance(d, T.Distance):
                out.append((f"measure.{name}", d))
    return out


def problems(node, store) -> list[Problem]:
    """Everything that stops this plan from being calculated as written, each with its place and what to write instead."""
    out: list[Problem] = []
    try:
        spec = specs.get(node.symbol, getattr(_fs(store), "m", None))
    except KeyError:
        known = ", ".join(sorted(T.BUILTIN_SPECS))
        return [Problem("symbol", f"{node.symbol} is not a futures root Strata knows; the known roots are {known} (a user may add one in reference/futures/specs.json)")]
    if spec.asset_class != "future":
        return [Problem("symbol", f"{node.symbol} is not a future; for its relationship with a future write the future as `symbol` and "
                                  f'{{"type": "relationship", "other": "{node.symbol}"}} as the measure')]
    if node.bar_minutes not in BAR_MINUTES:
        hint = "daily bars cannot place a moment, a window or a stop inside a trade date" if node.bar_minutes >= 1440 else "the bar sizes are 1, 2, 3, 5, 10, 15, 30 or 60"
        return [Problem("bar_minutes", f"{node.bar_minutes} is not a bar size futures plans run on: {hint}; write one of {', '.join(map(str, BAR_MINUTES))}")]
    fs = _fs(store)
    try:
        ch = fs.choose(node.symbol, node.series, node.bar_minutes)
    except LookupError as e:
        stored = sorted({(s["series_id"], s["res"]) for s in fs.series(node.symbol)} | {(s["series_id"], s["res"]) for s in (fs.series(spec.mini) if spec.mini else [])})
        what = ", ".join(f"{i} {r}" for i, r in stored[:12]) or "nothing"
        return [Problem("bar_minutes" if stored else "symbol", f"{e}; stored for {node.symbol}: {what}. Write a bar size that is stored (or a whole multiple of one), "
                                                               "or import intraday bars with the import form at the bottom of the Futures page")]
    p = node.period
    if ch.get("first") and ch.get("last"):
        if (p.start and str(p.start) > ch["last"]) or (p.end and str(p.end) < ch["first"]):
            out.append(Problem("period", f"{ch['id']} at this bar size is stored from {ch['first']} to {ch['last']} (trade dates); the period asked "
                                         "has no bars: change `period` or leave it out"))
    bar_s = node.bar_minutes * 60
    for path, mo in _moments(node):
        if not sessions.on_grid(mo, bar_s):
            out.append(Problem(path, f"{mo.clock} {mo.zone} is not on the {node.bar_minutes}-minute bar grid: write a time that is a whole number of bars "
                                     "after the hour, or a smaller `bar_minutes`"))
    for path, d in _distances(node):
        if d.atr is not None and d.atr_of == "day" and node.kind == "futures_study":
            out.append(Problem(path, 'a distance in daily ATR is not built for studies: write "atr_of": "bar" (ATR over bars of the plan\'s size), points, ticks or percent'))
    info = _info_of(fs, ch, node, spec)
    if node.series.adjust != "none" and info.rolls not in ("known", "declared"):
        out.append(Problem("series.adjust", f"back-adjusted signals need rolls that are known or declared; {ch['id']} has {info.rolls} rolls. "
                                            'Write "adjust": "none", or build the series from dated contracts with "series": {"roll": {"type": "calendar"}}'))
    if node.kind == "futures_backtest":
        from strata.futures import engine
        out += [Problem(r["path"], r["message"]) for r in engine.refusals(node, info, spec)
                if not any(q.path == r["path"] and q.message == r["message"] for q in out)]
        if node.direction == "random" and node.entry.type in ("on_move", "on_break"):
            pass  # allowed: a random side on a signal entry is a control
    else:
        out += _measure_problems(node, fs)
    return out


def _info_of(fs, ch: dict, node, spec) -> T.SeriesInfo:
    from strata.data.store import DatasetKey
    if ch["kind"] == "built_continuous":
        return T.SeriesInfo(provider=ch["provider"], series_id=ch["id"], root=node.symbol, kind="built_continuous", res=ch["res"],
                            bar_seconds=node.bar_minutes * 60, rolls="known")
    key = DatasetKey(ch["provider"], ch["id"], T.DTYPE_SPOT if ch["id"].endswith(".spot") else T.DTYPE, T.OBS, ch["res"])
    info = fs.info_of(key)
    return T.SeriesInfo(**{**info.__dict__, "bar_seconds": node.bar_minutes * 60})


def _measure_problems(node, fs) -> list[Problem]:
    m = node.measure
    out: list[Problem] = []
    if m.type == "level_break" and m.reversal_to == "distance" and m.reversal is None:
        out.append(Problem("measure.reversal", 'reversal_to "distance" needs `reversal`, the distance back through the level (for example "reversal": 25)'))
    if m.type == "level_break" and m.reversal_to != "distance" and m.reversal is not None:
        out.append(Problem("measure.reversal", f'`reversal` is read only with "reversal_to": "distance"; with "{m.reversal_to}" leave it out'))
    if m.type == "time_to_move" and any(x <= 0 for x in m.moves):
        out.append(Problem("measure.moves", "each move is a positive number of points"))
    if m.type in ("first_passage", "excursion", "time_to_move") and m.horizon.minutes and m.horizon.until:
        out.append(Problem("measure.horizon", "a horizon is `minutes` or `until`, not both"))
    if m.type == "first_passage" and m.side == "random" and node.seed == 0:
        pass  # seed 0 is a seed like any other; the reading prints it
    if m.type == "relationship":
        other = m.other.strip()
        root = specs.parse_series(other)["root"] if ("." in other or any(c.isdigit() for c in other)) else other.upper()
        try:
            series = T.Series(id=other, provider=m.other_provider) if "." in other or any(c.isdigit() for c in other) else T.Series(provider=m.other_provider)
            fs.choose(root, series, node.bar_minutes)
        except (LookupError, ValueError, KeyError) as e:
            out.append(Problem("measure.other", f"{e}: the relationship needs bars of both instruments at {node.bar_minutes}-minute bars with the same starts; "
                                                "none are filled or made up. Write a bar size both have, or import the other instrument's bars"))
        if root == node.symbol:
            out.append(Problem("measure.other", "the other instrument is the plan's own symbol: name a different one"))
    return out


def plan_json(node) -> dict:
    return node.model_dump(mode="json", by_alias=True, exclude_none=True)


def job_payload(node) -> dict:
    """What a caller hands to strata.futures.run.job for a parsed plan. plan_json fills in Strata's default starting balance, so a
    backtest's payload also says whether the plan as written gave account.equity (C-5, users r2 A2: the page labels a default
    $50,000 as Strata's, not the plan's)."""
    out = {"plan": plan_json(node)}
    if node.kind == "futures_backtest":
        out["account_start_given"] = "equity" in node.account.model_fields_set
    return out
