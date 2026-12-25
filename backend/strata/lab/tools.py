"""The lab's tools for a language model: plain JSON in and out, every result small (no arrays of thousands of numbers).

Each tool takes a `Lab` (strata.lab.investigate: the shared registry folder and the data) as its first argument. A caller's
mistake is raised as the toolkit's ToolError, which `Toolkit.call` (or `call` below, for a caller without a toolkit) turns
into the returned failure {"error": {"kind", "message", "hint"}}; nothing is ever raised to the model.

The holdout is not a tool. It is spent by the user from the findings page (`investigate.spend_holdout`, through
`POST /api/lab/findings/{id}/holdout`), once per frozen candidate, through the evaluation-officer role.

What these tools write: the shared lab registry (`<data>/lab`: every evaluation, candidates, accesses, grids, findings) and
the investigation's folder under it. They read the market store (through `lab.data`, which keeps a cache of its arrays under
`<data>/cache/lab`). No network, no credentials, no file named by the caller.
"""
from __future__ import annotations

import json
import re
from typing import Any

from strata.lab import investigate as I
from strata.lab import leaderboard as LB
from strata.lab import protocol as P
from strata.lab.guide import guide as _guide

MAX_CHARS = 8_000  # every tool result is at most this many characters of JSON


def short_title(text: Any, limit: int = 160) -> str:
    """A finding's hypothesis as a list title: whole when it fits, else cut at the last word boundary with an ellipsis. It was cut at
    160 characters mid-word, which a reader took for a typo (V13 fix4 lab; the Discover page's lab_api.short_title does the same)."""
    s = " ".join(str(text or "").split())
    if len(s) <= limit:
        return s
    return s[:limit].rsplit(" ", 1)[0].rstrip(",;:.-") + "\u2026"


def _err(kind: str, message: str, hint: str = ""):
    from strata.plan.toolkit import ToolError
    return ToolError(kind, message, hint=hint)


def _guard(fn, *a, **k) -> dict:
    """Run one lab function; its refusals become ToolErrors (returned to the model as errors), and the result is kept small."""
    try:
        out = fn(*a, **k)
    except I.LabError as e:
        raise _err(e.kind, e.message, e.hint) from None
    except P.ProtocolError as e:
        raise _err("refused", str(e)) from None
    return _small(out)


def _small(out: dict) -> dict:
    """A result over MAX_CHARS is cut down, never sent whole: long lists are shortened and the cut is said."""
    if len(json.dumps(out, default=str)) <= MAX_CHARS:
        return out
    out = dict(out)
    for k, v in list(out.items()):
        if isinstance(v, list) and len(v) > 5:
            out[k] = v[:5]
            out.setdefault("cut", []).append(f"{k}: first 5 of {len(v)}")
    s = json.dumps(out, default=str)
    if len(s) > MAX_CHARS:
        return {"cut": "This result was too long to return whole; read it on the findings page or with lab_finding.", "keys": list(out)[:30]}
    return out


def lab_for(tk) -> I.Lab:
    """The Lab a toolkit's lab tools use: `<data>/lab` and the toolkit's market store. Built once per toolkit."""
    lab = getattr(tk, "_lab", None)
    if lab is None:
        from strata.lab import data as D
        store = getattr(tk, "store", None)
        lab = I.Lab(data=(lambda: D.load(store=store)) if store is not None else None)
        tk._lab = lab
    return lab


# ----------------------------------------------------------------------------- the tools
def lab_guide(lab: I.Lab) -> dict:
    return _guide()


def lab_start(lab: I.Lab, question: Any, title: Any, symbols: Any = None, limits: Any = None) -> dict:
    return _guard(I.start, lab, question, title, symbols, limits)


def lab_run_family(lab: I.Lab, investigation: Any, name: Any, hypothesis: Any, mechanism: Any, refutation: Any, base: Any, grid: Any) -> dict:
    return _guard(I.run_family, lab, investigation, name, hypothesis, mechanism, refutation, base, grid)


def lab_validate(lab: I.Lab, investigation: Any, family: Any, spec: Any) -> dict:
    return _guard(I.validate, lab, investigation, family, spec)


def lab_conclude(lab: I.Lab, investigation: Any) -> dict:
    return _guard(I.conclude, lab, investigation)


def _headline(d: dict) -> dict:
    dev = (d.get("development") or {}).get("metrics") or {}
    val = (d.get("validation") or {}).get("metrics") or {}
    ho = (d.get("holdout") or {}).get("metrics") or {}
    return {"dev_trades": dev.get("trades"), "dev_mean_bp": I._r(dev.get("mean_bp"), 2), "dev_ci_bp": I._r((d.get("uncertainty") or {}).get("development_ci_bp"), 2),
            "val_trades": val.get("trades"), "val_mean_bp": I._r(val.get("mean_bp"), 2), "holdout_mean_bp": I._r(ho.get("mean_bp"), 2)}


def _page_of(fid: str) -> str:
    """The finding's page in the application. A lab id is not a result id: `/r/<lab id>` says there is no saved result, so the
    assistant gave dead links (V13 fix4, users r1 A12)."""
    from urllib.parse import quote
    return f"/discover?finding={quote(str(fid), safe='')}"


def findings_list(lab: I.Lab, cls: Any = None, search: Any = None, limit: int = 50) -> dict:
    """The leaderboard, best class first, with headline figures. Reads only: an empty lab gives an empty list."""
    if cls not in (None, "") and cls not in P.CLASSES:
        raise I.LabError("invalid_arguments", f"`class` is one of: {', '.join(P.CLASSES)}.")
    if not (lab.root / "findings").exists():
        return {"findings": [], "total": 0, "trials_program": 0, "rows_program": 0}
    words = [w for w in re.split(r"\s+", str(search or "").lower()) if w]
    out = []
    for p in sorted((lab.root / "findings").glob("*.json")):
        try:
            d = json.loads(p.read_text())
        except (OSError, ValueError):
            continue
        if cls and d.get("classification") != cls:
            continue
        hay = " ".join(str(d.get(k, "")) for k in ("id", "hypothesis", "mechanism", "family", "investigation_title", "question")).lower()
        if words and not all(w in hay for w in words):
            continue
        out.append({"id": d["id"], "class": d.get("classification"), "title": short_title(d.get("hypothesis"), 160), "family": d.get("family"), "team": d.get("team"),
                    "investigation": d.get("investigation"), "trials_family": d.get("configurations_tested_family"), "trials_program": d.get("configurations_tested_program"),
                    "synthetic_data": bool(d.get("synthetic_data") or str((d.get("development") or {}).get("data_fingerprint", "")).startswith("synthetic:")),
                    "holdout": "evaluated" if d.get("holdout") else "not evaluated", "page": _page_of(d["id"]), "verdict_15": (d.get("evidence_15") or {}).get("verdict") or LB.NO_VERDICT,
                    "verdict_basis": (d.get("evidence_15") or {}).get("basis"), "look_ahead": LB.look_ahead_of_finding(d), **_headline(d)})
    order = {c: i for i, c in enumerate(reversed(P.CLASSES))}
    out.sort(key=lambda x: (order.get(x["class"], 99), -(x["dev_mean_bp"] or -1e9)))
    # trials are distinct configurations (spec hashes); rows are every recorded evaluation (one configuration on two splits is two
    # rows). Reporting rows as trials overstated the number of things tried (V13 fix4, as the API summary was corrected)
    have = (lab.root / "registry.jsonl").exists()
    return {"findings": out[:limit], "total": len(out), "trials_program": lab.registry.program_trials() if have else 0,
            "rows_program": lab.registry.program_count() if have else 0}


# No holdout figure is in the assistant's row (V13 fix7, review2 R2-6): once the user has spent a holdout, its figures would let the
# assistant shape a later investigation on them, and the tool promises that the holdout is not available to it. `holdout` (evaluated
# or not) stays; the Discover page still shows the user the figures (lab_api.listing keeps them).
ASSISTANT_ROW = ("id", "class", "verdict_15", "verdict_basis", "look_ahead", "title", "family", "team", "investigation", "trials_family", "trials_program", "synthetic_data", "holdout", "page",
                 "dev_trades", "dev_mean_bp", "dev_ci_bp", "val_trades", "val_mean_bp", "reversed_in_validation", "one_leg",
                 "also_recorded_as")

# the lab's own sentence about the holdout in its assessment (investigate._assessment) and the class reason that carries the holdout's
# trade count (leaderboard.classify): both are figures of the holdout, said to the assistant without them
_HOLDOUT_SENTENCE = re.compile(r"Holdout \(evaluated once\): \S+ bp, interval (?:\[[^\]]*\]|\(.*?\)|\S+?)\.(?=\s|$)")
_HOLDOUT_COUNT = re.compile(r"^\d+ trades in the holdout \(fewer than \d+\)")


def _without_holdout_figures(text: Any) -> Any:
    if not isinstance(text, str):
        return text
    return _HOLDOUT_SENTENCE.sub("Holdout: evaluated once (its figures are shown to the user only, never to the assistant).", text)


def _reasons_without_holdout_figures(reasons: Any) -> Any:
    if not isinstance(reasons, list):
        return reasons
    return [_HOLDOUT_COUNT.sub("too few trades in the holdout", r) if isinstance(r, str) else r for r in reasons]


def assistant_list(lab: I.Lab, cls: Any = None, search: Any = None, limit: int = 30) -> dict:
    """The findings as the Discover page lists them (strata.api.lab_api.listing): the same rows in the same order (a finding that
    reversed in validation after every other, duplicates merged) and the same counts (trials are the registry's distinct
    configurations). The assistant's list had its own order and the counts written into each finding (round r1, w6), so it and the
    page disagreed. Each row keeps only what the model needs; `lab_finding` gives the rest."""
    from strata.api.lab_api import listing  # imported here: lab_api imports this module
    out = listing(lab, cls, search, limit)
    out["findings"] = [{k: f.get(k) for k in ASSISTANT_ROW if k in f} for f in out.get("findings") or []]
    if out["findings"]:
        out["class_is"] = LB.CLASS_IS
    return out


def _verdict_brief(d: dict) -> dict:
    """The verdict of evidence version 15 as the assistant reads it, beside the class: its word and the split it rests on, and its reasons unless the holdout is in it (a
    reason quotes the figures it rests on)."""
    v = d.get("evidence_15") or {}
    if not v.get("verdict"):
        return {"verdict": LB.NO_VERDICT}
    seen = bool(d.get("holdout") or (v.get("splits") or {}).get("holdout") or v.get("basis") == "holdout")
    return {"verdict": v["verdict"], "basis": v.get("basis"), "reasons": "the holdout is in it: its reasons are shown to the user only" if seen else v.get("reasons")}


def lab_findings(lab: I.Lab, **kw) -> dict:
    return _guard(assistant_list, lab, kw.get("class"), kw.get("search"), 30)


def finding_brief(lab: I.Lab, finding_id: Any) -> dict:
    fid = str(finding_id or "")
    if not re.fullmatch(r"[A-Za-z0-9:_-]{1,120}", fid) or not (lab.root / "findings" / f"{fid}.json").exists():
        raise I.LabError("not_found", f"There is no finding {fid!r}; lab_findings lists them.")
    d = LB.load(lab.registry, fid)
    pick = lambda r: None if not r else {"id": r["id"], **{k: I._r((r.get("metrics") or {}).get(k)) for k in ("trades", "mean_bp", "mean_bp_2x", "mean_bp_4x", "win_rate", "excess_mean_bp")}}
    sens = d.get("sensitivity") or {}
    # no figure of the holdout (V13 fix7, review2 R2-6, as ASSISTANT_ROW): whether it was evaluated is `holdout_status`; the class it
    # decided stays (it is the protocol's verdict), its trades, mean and interval are the user's to read on the Discover page
    return {"id": d["id"], "page": _page_of(d["id"]), "class": d.get("classification"), "reasons": _reasons_without_holdout_figures(d.get("classification_reasons")),
            "class_is": LB.CLASS_IS, "verdict_15": _verdict_brief(d), "look_ahead": LB.look_ahead_of_finding(d),
            "hypothesis": d.get("hypothesis"), "mechanism": d.get("mechanism"),
            "rules": d.get("rules"), "family": d.get("family"), "investigation": d.get("investigation"), "trials": {"family": d.get("configurations_tested_family"),
                                                                                                                   "program": d.get("configurations_tested_program")},
            "development": pick(d.get("development")), "validation": pick(d.get("validation")),
            "holdout": None if not d.get("holdout") else "evaluated once; its figures are shown to the user only, never to the assistant",
            "holdout_status": d.get("holdout_status"),
            "uncertainty": {"development_ci_bp": I._r((d.get("uncertainty") or {}).get("development_ci_bp")), "development_p": I._r((d.get("uncertainty") or {}).get("development_p"), 4),
                            "placebo_p": I._r(((d.get("uncertainty") or {}).get("placebo") or {}).get("p"), 4)},
            "sensitivity": {"stability": {k: v for k, v in (sens.get("stability") or {}).items() if k in ("stable", "share_positive", "neighbours", "own_over_median")},
                            "cost_stress": sens.get("cost_stress"), "family_wise": sens.get("family_wise"), "positive_after_costs": sens.get("positive_after_costs")},
            "failure_modes": d.get("failure_modes"), "reviewer_assessment": _without_holdout_figures(d.get("reviewer_assessment")), "execution_assumptions": d.get("execution_assumptions"),
            "limitations": d.get("limitations"), "reproduce": d.get("reproduce")}


def lab_finding(lab: I.Lab, id: Any) -> dict:  # noqa: A002  (the tool's argument is called id)
    return _guard(finding_brief, lab, id)


# ----------------------------------------------------------------------------- schemas
_INV = {"type": "string", "description": "The investigation id lab_start returned."}
_SPEC = {"type": "object", "description": "A strategy spec (lab_guide shows the language)."}
LAB_TOOLS: list[dict] = [
    {"name": "lab_guide",
     "description": "How the research lab works: the strategy spec language with an example of each entry kind, the protocol (splits, who may see what, costs, classes), how a "
                    "bounded investigation runs and its limits. Read it once before lab_start.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "lab_start",
     "description": "Start a bounded investigation of intraday strategies (a deep-research mode with fixed limits): returns its id and limits. Use it when the user asks to find, "
                    "test or compare intraday strategies on SPY, QQQ or IWM shares. `limits` may lower families, configurations, seconds or candidates_per_family, never raise them past the caps.",
     "parameters": {"type": "object", "properties": {"question": {"type": "string", "description": "The user's request in their own words."},
                                                     "title": {"type": "string", "description": "A short title for the investigation."},
                                                     "symbols": {"type": "array", "items": {"type": "string"}, "description": "SPY, QQQ and/or IWM (default SPY)."},
                                                     "limits": {"type": "object", "description": "Optional, lower than the defaults: families, configurations, seconds, candidates_per_family."}},
                    "required": ["question", "title"]}},
    {"name": "lab_run_family",
     "description": "Pre-register one hypothesis family and run its whole parameter grid on development (2016-2021); every configuration is recorded. Returns the number of "
                    "configurations, the family-wise p-values, the stable regions, the centre configuration's figures with its interval, excess over drift, placebo, 2x/4x cost "
                    "stress and years, and the budget left. Refused when hypothesis, mechanism or refutation is empty, when the grid exceeds the budget, or when it already ran.",
     "parameters": {"type": "object", "properties": {"investigation": _INV, "name": {"type": "string", "description": "A short name: lower-case letters, digits, dashes."},
                                                     "hypothesis": {"type": "string", "description": "What you expect to find, stated before the test."},
                                                     "mechanism": {"type": "string", "description": "Why the market would pay it (who is on the other side)."},
                                                     "refutation": {"type": "string", "description": "What result would refute it."},
                                                     "base": _SPEC, "grid": {"type": "object", "description": "{\"dotted.path\": [values], ...} over the base."}},
                    "required": ["investigation", "name", "hypothesis", "mechanism", "refutation", "base", "grid"]}},
    {"name": "lab_validate",
     "description": "Put one configuration of a family's grid forward as a candidate (at most 3 per family) and evaluate it once on validation (2022-2024). Returns its development "
                    "and validation figures and its stability. The holdout is not available to you.",
     "parameters": {"type": "object", "properties": {"investigation": _INV, "family": {"type": "string", "description": "The family's name."}, "spec": _SPEC},
                    "required": ["investigation", "family", "spec"]}},
    {"name": "lab_conclude",
     "description": "Close the investigation: classify every family and candidate with the protocol's rules (the tool decides the classes), write one finding per family to the "
                    "leaderboard (rejected ones too), and return the summary to report to the user: what was tried, what was rejected and why, what remains and how strong the evidence is.",
     "parameters": {"type": "object", "properties": {"investigation": _INV}, "required": ["investigation"]}},
    {"name": "lab_findings",
     "description": "The research leaderboard: findings with their class (what the record did under the protocol of 2026-12-11), beside it `verdict_15` (whether there is evidence of a positive net value: "
                    "report this one), title, trial counts and development and validation headline figures (no holdout figure), best class first. `class` filters by class; `search` by words.",
     "parameters": {"type": "object", "properties": {"class": {"type": "string", "enum": list(P.CLASSES)}, "search": {"type": "string"}}}},
    {"name": "lab_finding",
     "description": "One finding in full: hypothesis, exact rules, class and reasons, the verdict of evidence version 15 beside them, development and validation figures, whether its holdout was evaluated (never its "
                    "figures: only the user sees them), uncertainty, sensitivity, failure modes, the lab's assessment, execution assumptions and how to reproduce it.",
     "parameters": {"type": "object", "properties": {"id": {"type": "string", "description": "The finding id from lab_findings or lab_conclude."}}, "required": ["id"]}},
]

FUNCTIONS = {"lab_guide": lab_guide, "lab_start": lab_start, "lab_run_family": lab_run_family, "lab_validate": lab_validate, "lab_conclude": lab_conclude,
             "lab_findings": lab_findings, "lab_finding": lab_finding}


def toolkit_method(name: str):
    """The `Toolkit.tool_<name>` method of a lab tool: the toolkit's own `call` checks the arguments against LAB_TOOLS (once they
    are in its TOOLS) and turns a ToolError into the returned failure."""
    fn = FUNCTIONS[name]

    def method(self, **args):
        return fn(lab_for(self), **args)
    method.__name__ = f"tool_{name}"
    method.__doc__ = next(t["description"] for t in LAB_TOOLS if t["name"] == name)
    return method


def call(lab: I.Lab, name: str, args: dict | None = None) -> dict:
    """Run one lab tool the way `Toolkit.call` runs its tools (for a caller without a toolkit, and the tests): the arguments
    are checked against the tool's schema and every failure is returned, never raised."""
    from strata.plan.toolkit import ToolError
    spec = next((t for t in LAB_TOOLS if t["name"] == name), None)
    if spec is None:
        return ToolError("unknown_tool", f"There is no lab tool called {name!r}.").body()
    args = args or {}
    if not isinstance(args, dict):
        return ToolError("invalid_arguments", "The arguments of a tool are one JSON object.").body()
    known = spec["parameters"].get("properties", {})
    extra = [k for k in args if k not in known]
    if extra:
        return ToolError("invalid_arguments", f"`{name}` has no argument called {', '.join(repr(k) for k in extra)}. Its arguments are: {', '.join(known) or 'none'}.").body()
    missing = [k for k in spec["parameters"].get("required", []) if args.get(k) in (None, "")]
    if missing:
        return ToolError("invalid_arguments", f"`{name}` needs {', '.join('`' + k + '`' for k in missing)}.").body()
    try:
        return FUNCTIONS[name](lab, **args)
    except ToolError as e:
        return e.body()
    except Exception as e:  # noqa: BLE001  (a tool call is answered in words)
        import logging
        logging.getLogger("strata.lab").exception("lab tool %s failed", name)
        return ToolError("internal", f"`{name}` failed inside Strata ({type(e).__name__}: {str(e)[:200]}). Say so rather than answering without it.").body()
