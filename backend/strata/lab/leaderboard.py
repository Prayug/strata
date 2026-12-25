"""Findings: one record per hypothesis put on the leaderboard, with every field section 20 of the V13 brief lists, and the
protocol's classification as one function.

A finding is written by a person or an agent (hypothesis, mechanism, failure modes, the reviewer's assessment are words)
around figures that come from the registry (ids of recorded evaluations). `classify` reads only figures; it never reads the
words. The class it gives is what the recorded history did under the protocol's assumptions, never a promise of profit.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

from strata.lab import protocol as P

EXECUTION = ("Signals from closed one-minute bars; fill at the next bar's open. Stop at the stop price (or the open beyond it), "
             "target as a limit (or the open beyond it); stop and target in one bar counted as stopped, the optimistic bound "
             "beside it. Time exit at the open of the exit minute; end of day at the last bar's close. Costs per side of "
             "notional SPY 0.5 bp, QQQ 0.5 bp, IWM 1.0 bp, plus 0.5 bp on a stop fill; stressed at 2x and 4x. No overnight position.")


# what the class is, said wherever it is shown: it keeps its name and its meaning from the protocol it was written under
CLASS_IS = ("the class of the protocol of 2026-12-11, kept as it was: what the recorded history did under its rules. It is not evidence of a positive net value; "
            "whether there is any is the verdict of evidence version 15")


@dataclass
class Evidence:
    """The figures `classify` reads. None = not known / not done."""
    dev_mean_bp: float | None = None
    dev_trades: int = 0
    dev_p: float | None = None  # one-sided, session-clustered bootstrap, net of costs
    dev_excess_p: float | None = None  # the same for the return in excess of drift
    placebo_p: float | None = None
    lookahead_ok: bool | None = None  # None: no look-ahead check is recorded, which is never a pass (`lookahead_of`)
    family_p: float | None = None  # this configuration's own family-wise adjusted p on development (max-statistic over the family's bootstrap)
    stable: bool | None = None
    dev_mean_bp_2x: float | None = None
    val_mean_bp: float | None = None
    val_p_bh: float | None = None  # one-sided, Benjamini-Hochberg-adjusted across all candidates put forward
    val_years_positive: int | None = None  # validation years with at least MIN_TRADES_YEAR trades and a positive mean
    val_trades: int | None = None
    holdout_trades: int | None = None
    holdout_mean_bp: float | None = None
    holdout_ci: list | None = None
    holdout_spent: bool = False  # registered after a holdout of its family was seen
    frozen: bool = False
    prospective: bool = False
    # trades that never got a usable exit price (the tape stopped before it): in no mean above. How many, and the mean with each at the worst the tape allows
    dev_unresolved: int = 0
    dev_worst_bp: float | None = None
    val_unresolved: int = 0
    val_worst_bp: float | None = None
    holdout_unresolved: int = 0
    holdout_worst_bp: float | None = None
    options: dict | None = None  # an options plan's evidence, in dollars, by its own protocol (evidence15.verdict): no field above holds dollars
    verdict_15: dict | None = None  # evidence version 15 in short (basis, verdict, reasons): the class alone does not say whether there is a positive net value
    # why nothing good may be said of it whatever its figures are: fixed values its program carries, prices that are not there (`evidence15.in_the_way`)
    barred: list | None = None
    own_benchmark: bool = False  # it trades nearly every session, at the same minutes and on the same side: the average session it would be compared with is the rule itself


NOT_COMPARED = "not compared with the market's drift: no result in excess of it is recorded, and a missing comparison is not a pass"
NOT_AUDITED = "not audited: no look-ahead check of its signal is recorded, and a missing check is not a pass"
OWN_BENCHMARK = ("no benchmark other than itself: it trades nearly every session, at the same minutes and on the same side, so the average session it would be compared with is the "
                 "rule itself. That neither speaks for it nor against it")


def unresolved_of(row: dict | None) -> tuple[int, float | None]:
    """How many trades of a recorded evaluation never got a usable exit price, and the mean with each of them at the worst the tape allows (`strategy.tape_report`). None
    are reported by an evaluation made before they were told apart (its end-of-day exits on a tape that had stopped are in its mean as real ones)."""
    un = (((row or {}).get("metrics") or {}).get("tape") or {}).get("unresolved") or {}
    return int(un.get("trades") or 0), un.get("mean_bp_worst")


def _left_open(n: int, worst: float | None, split: str) -> list[str]:
    """Why trades without an exit price keep a result from counting: nothing says that they were not its losses. Nothing when the mean is above zero with each at its worst."""
    if not n or (worst is not None and worst > 0):
        return []
    if split == "holdout":  # no figure of the holdout is in a reason (the assistant reads the reasons)
        return ["trades of the holdout never got a usable exit price and are in no mean, and " + ("how bad they were is not known" if worst is None else "with each at its worst the mean is not above zero")]
    return [f"{n} trade{'s' if n != 1 else ''} on {split} never got a usable exit price and {'are' if n != 1 else 'is'} in no mean; "
            + ("how bad they could have been is not known" if worst is None else f"with each at its worst the mean is {worst:.2f} bp")]


def classify(e: Evidence) -> tuple[str, list[str]]:
    """The protocol's classes, in order. Returns (class, reasons). Where the protocol leaves a case open the cautious
    reading is used: a validation or holdout result of the opposite sign rejects the candidate; 'survived' needs the
    stricter of the two validation thresholds (Benjamini-Hochberg-adjusted p < 0.05).

    The class keeps the meaning it had when the protocol was written, so that old records read as they were written: "Survived
    historical validation" says that the holdout had the validation's sign and an interval that holds its estimate, which a holdout
    of 0.01 bp with an interval from -3 to +4 bp does. Whether there is evidence of positive net value is another question, answered
    by `evidence15.verdict` (a finding's `evidence_15`). The two never contradict each other: what is rejected here is called positive there by no
    word (`refusals`), and what rests on fixed values or on prices that are not there is at best "Inconclusive" here (`barred`)."""
    why: list[str] = []
    if e.lookahead_ok is False:
        return "Rejected", ["failed a look-ahead check"]
    if e.options is not None:
        from strata.lab.evidence15 import options_class
        return options_class(e)
    if _lost(e):  # before every other answer: a rule that lost on the holdout is refuted, whatever kept it from being called more until then
        return "Rejected", ["holdout has the opposite sign"]
    if e.dev_mean_bp is None and e.dev_unresolved:
        return "Inconclusive", [f"none of its {e.dev_unresolved} trades on development got a usable exit price"]
    if e.dev_mean_bp is None or e.dev_mean_bp <= 0:
        return "Rejected", ["not positive on development after costs"]
    if e.dev_trades < P.MIN_TRADES:
        return "Inconclusive", [f"{e.dev_trades} trades on development (fewer than {P.MIN_TRADES})"]
    if e.dev_p is None or e.dev_p >= 0.05:
        return "Rejected", [f"indistinguishable from zero on development (one-sided p = {e.dev_p})"]
    if e.own_benchmark:  # compared with itself it can neither pass nor fail
        return "Inconclusive", [*(e.barred or []), OWN_BENCHMARK]
    if e.dev_excess_p is not None and e.dev_excess_p >= 0.05:
        return "Rejected", [f"indistinguishable from the market's drift on development (p = {e.dev_excess_p})"]
    if e.placebo_p is not None and e.placebo_p >= P.PLACEBO_LEVEL:
        return "Rejected", [f"no better than matched random entries (placebo p = {e.placebo_p})"]
    undone = list(e.barred or [])
    if e.placebo_p is None:  # a grid row has no placebo; the protocol rejects on a failed placebo, so an unrun one cannot pass
        undone.append("the matched random-entry placebo was not run (a grid or quick evaluation): evaluate this configuration with its full report")
    if e.dev_excess_p is None:  # the same for the comparison with drift
        undone.append(NOT_COMPARED)
    if e.lookahead_ok is None:  # and for the look-ahead check
        undone.append(NOT_AUDITED)
    undone += _left_open(e.dev_unresolved, e.dev_worst_bp, "development")
    if undone:
        return "Inconclusive", undone
    if e.family_p is None or e.family_p >= P.FAMILY_LEVEL:
        return "Inconclusive", [f"not significant after the family-wise correction (this configuration's max-statistic adjusted p = {e.family_p})"]
    if e.stable is not True:
        why.append("fails the neighbourhood rule" if e.stable is False else "stability not established")
    if e.dev_mean_bp_2x is None or e.dev_mean_bp_2x <= 0:
        why.append("not positive at 2x costs")
    if e.val_mean_bp is None:
        why.append("not taken to validation")
    if why:
        return "Exploratory", why
    if e.val_mean_bp <= 0:
        return "Rejected", ["validation has the opposite sign"]
    ok, why_not = validation_passed(e)
    if not ok:
        return "Promising but unvalidated", why_not
    if e.holdout_spent:
        if e.prospective:
            return "Awaiting prospective validation", ["holdout spent (changed after a holdout was seen); registered for paper tracking"]
        return "Promising but unvalidated", ["holdout spent (changed after a holdout was seen): only prospective validation remains"]
    if e.holdout_mean_bp is None:
        return "Promising but unvalidated", ["passed validation; holdout not evaluated yet"]
    if (e.holdout_trades or 0) < P.MIN_TRADES_HOLDOUT:
        return "Promising but unvalidated", [f"{e.holdout_trades or 0} trades in the holdout (fewer than {P.MIN_TRADES_HOLDOUT}): too few to confirm or refute validation"]
    if (open_ := _left_open(e.holdout_unresolved, e.holdout_worst_bp, "holdout")):
        return "Promising but unvalidated", open_
    lo, hi = (e.holdout_ci or [None, None])[:2]
    if lo is None or not (lo <= e.val_mean_bp <= hi):
        return "Promising but unvalidated", ["holdout the same sign but its interval excludes the validation estimate"]
    if e.frozen and e.prospective:
        return "Awaiting prospective validation", ["survived historical validation; frozen and registered for paper tracking"]
    return "Survived historical validation", ["development, validation and the single holdout evaluation agree"]


def _lost(e: Evidence) -> bool:
    """A losing holdout with enough trades to say so."""
    return e.holdout_mean_bp is not None and e.holdout_mean_bp <= 0 and (e.holdout_trades or 0) >= P.MIN_TRADES_HOLDOUT


def refusals(e: Evidence) -> list[tuple[str, str]]:
    """Every reason for which the protocol rejects a share rule, whichever of them `classify` reaches first: [("net" or "benchmark", words)]. The verdict of
    evidence version 15 reads it, so that nothing rejected is called positive."""
    out = []
    if _lost(e):
        out.append(("net", "the holdout has the opposite sign"))
    if e.dev_mean_bp is None or e.dev_mean_bp <= 0:
        out.append(("net", "it is not positive on development after costs"))
    elif e.dev_p is None or e.dev_p >= 0.05:
        out.append(("net", f"it is indistinguishable from zero on development (one-sided p = {e.dev_p})"))
    if e.val_mean_bp is not None and e.val_mean_bp <= 0:
        out.append(("net", "validation has the opposite sign"))
    if not e.own_benchmark:
        if e.dev_excess_p is not None and e.dev_excess_p >= 0.05:
            out.append(("benchmark", f"it is indistinguishable from the market's drift on development (p = {e.dev_excess_p})"))
        if e.placebo_p is not None and e.placebo_p >= P.PLACEBO_LEVEL:
            out.append(("benchmark", f"it is no better than matched random entries on development (placebo p = {e.placebo_p})"))
    return out


def validation_passed(e: Evidence) -> tuple[bool, list[str]]:
    """The validation half of the protocol, from figures: a positive mean on at least MIN_TRADES_VALIDATION trades, a
    Benjamini-Hochberg-adjusted one-sided p below VALIDATION_P, and VALIDATION_YEARS_POSITIVE positive years (each with at
    least MIN_TRADES_YEAR trades). The holdout is offered only when this holds (spend_holdout reads it, not a class name).
    An options plan's validation is one year in dollars: its own protocol says when it passed (evidence15.options_validation)."""
    if e.options is not None:
        from strata.lab.evidence15 import options_validation
        return options_validation(e.options)
    why = [*(e.barred or []), *([OWN_BENCHMARK] if e.own_benchmark else [])]  # nothing the holdout could say would be read: it is not spent on such a rule
    if e.val_mean_bp is None:
        return False, [*why, "not taken to validation"]
    if e.val_mean_bp <= 0:
        why.append("validation has the opposite sign")
    if (e.val_trades or 0) < P.MIN_TRADES_VALIDATION:
        why.append(f"{e.val_trades or 0} trades in validation (fewer than {P.MIN_TRADES_VALIDATION}): too few to validate")
    if e.val_p_bh is None or e.val_p_bh >= P.VALIDATION_P:
        why.append(f"validation not significant after Benjamini-Hochberg across the program's candidates (p = {e.val_p_bh}, level {P.VALIDATION_P})")
    if (e.val_years_positive or 0) < P.VALIDATION_YEARS_POSITIVE:
        why.append(f"positive in {e.val_years_positive or 0} validation years with at least {P.MIN_TRADES_YEAR} trades (needs {P.VALIDATION_YEARS_POSITIVE})")
    why += _left_open(e.val_unresolved, e.val_worst_bp, "validation")
    return not why, why


@dataclass
class Finding:
    id: str
    hypothesis: str
    rules: dict  # the exact spec (or options plan)
    mechanism: str  # why it might work
    family: str
    team: str
    configurations_tested_family: int = 0
    configurations_tested_program: int = 0
    development: dict = field(default_factory=dict)  # figures and the registry id they come from
    validation: dict | None = None
    holdout: dict | None = None
    execution_assumptions: str = EXECUTION
    sample_sizes: dict = field(default_factory=dict)
    uncertainty: dict = field(default_factory=dict)
    sensitivity: dict = field(default_factory=dict)  # stability, cost stress, transfer, heat map
    failure_modes: list[str] = field(default_factory=list)
    reviewer_assessment: str = ""
    evidence: dict = field(default_factory=dict)
    classification: str = ""
    classification_reasons: list[str] = field(default_factory=list)
    classification_is: str = CLASS_IS
    reproduce: str = ""
    adjustment: dict = field(default_factory=dict)  # what the program-wide figures were computed over (registries, candidates, trials) and the deflated Sharpe
    evidence_15: dict = field(default_factory=dict)  # evidence version 15: positive net value or not, against zero and against the benchmark (evidence15.verdict)
    limitations: str = ("Earlier versions of Strata and its user have looked at all of these years for other questions; the holdout "
                        "is untouched by this program, not by all eyes. Prospective paper validation is the only clean test.")
    written: str = ""


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60] or "finding"


def build(registry, *, hypothesis: str, mechanism: str, family: str, team: str, evidence: Evidence, development_id: str, validation_id: str | None = None,
          holdout_id: str | None = None, sensitivity: dict | None = None, failure_modes: list[str] | None = None, reviewer_assessment: str = "", fid: str | None = None) -> Finding:
    """A finding around recorded evaluations: the figures are copied from the registry rows, the trial counts are the
    registry's (with the older records it follows), and the class is `classify` of the evidence read again from the registry (`evidence_from`): of the
    `evidence` handed in only `stable` is taken, which the neighbourhood rule worked out (robust.stability), so that no figure written by hand gets a class.
    The three evaluations are of one configuration of one family, each on its own split: anything else is refused, because the finding would show another
    rule's figures as its own."""
    dev = _of(registry, development_id, "development", family)
    for i, split in ((validation_id, "validation"), (holdout_id, "holdout")):
        if i:
            _of(registry, i, split, family, dev["spec_hash"])
    pick = lambda r: None if r is None else {"id": r["id"], "split": r["split"], "metrics": r.get("metrics"), "time": r["time"]}
    val = registry.get(validation_id) if validation_id else None
    ho = registry.get(holdout_id) if holdout_id else None
    from strata.lab import stats as LS
    with LS.remembering(registry):  # the class and the verdict read the same family test
        evidence = evidence_from(registry, family, development_id, {"stable": evidence.stable})
        fifteen = evidence_15(registry, dev)
    cls, why = classify(evidence)
    rep = (dev.get("metrics") or {}).get("report") or {}
    adjustment = program_adjustment(registry, dev)
    f = Finding(id=fid or _slug(f"{family}-{dev['spec_hash']}"), hypothesis=hypothesis, rules=dev["spec"], mechanism=mechanism, family=family, team=team,
                configurations_tested_family=registry.trials(family), configurations_tested_program=adjustment["trials_program"], development=pick(dev), validation=pick(val), holdout=pick(ho),
                sample_sizes={k: (r or {}).get("metrics", {}).get("trades") if r else None for k, r in (("development", dev), ("validation", val), ("holdout", ho))},
                uncertainty={"development_ci_bp": (rep.get("net") or {}).get("ci"), "development_p": (rep.get("net") or {}).get("p_one_sided"), "placebo": rep.get("placebo")},
                sensitivity=sensitivity or {}, failure_modes=failure_modes or [], reviewer_assessment=reviewer_assessment, evidence=asdict(evidence), classification=cls,
                classification_reasons=why, reproduce=f"python -m strata.lab rerun {development_id} --registry {registry.path}", adjustment=adjustment,
                evidence_15=fifteen, written=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    return f


def _of(registry, eval_id: str, split: str, family: str, shash: str | None = None) -> dict:
    """The evaluation of this id, when it is what the caller says it is; a ProtocolError otherwise."""
    row = registry.get(eval_id)
    wrong = [w for w, bad in ((f"on {row.get('split')}, not on {split}", row.get("split") != split), (f"of the family {row.get('family')!r}, not {family!r}", row.get("family") != family),
                              ("of other rules", shash is not None and row.get("spec_hash") != shash)) if bad]
    if wrong:
        raise P.ProtocolError(f"The evaluation {eval_id} is {' and '.join(wrong)}: its figures are not this configuration's.")
    return row


def evidence_15(registry, dev: dict) -> dict:
    """The verdict of evidence version 15 beside the class. A verdict that cannot be worked out says why; it is never left out as if it were good."""
    from strata.lab import evidence15 as E15
    try:
        return E15.verdict(registry, dev["id"])
    except Exception as e:  # noqa: BLE001 - said, not invented
        return {"evidence_version": E15.VERSION, "verdict": "insufficient evidence", "reasons": [f"the verdict could not be worked out: {type(e).__name__}: {e}"[:300]]}


def program_adjustment(registry, dev: dict) -> dict:
    """What the program-wide figures of a finding were computed over: the registries (one, or a merged program record), the
    candidates in the Benjamini-Hochberg step, the distinct configurations (trials), and the deflated Sharpe ratio of the
    development evaluation with that trial count (intraday evaluations only). `not_counted`: records of the same program that are known and in none of it."""
    from strata.lab import stats as LS
    from strata.lab.evidence15 import scope_of
    prog = getattr(registry, "program", None)
    out = {"scope": "merged program record" if prog else "this registry only", "registries": (prog or {}).get("sources") or [str(registry.path)],
           "trials_program": registry.trials(), "rows_program": registry.count(),
           "candidates_in_adjustment": max((v["candidates_in_adjustment"] for v in LS.validation_bh(registry).values()), default=0),
           "holdouts_in_adjustment": len(registry.program_holdouts()), "not_counted": scope_of(registry)["not_counted"]}
    if dev.get("asset") == "underlying" and dev.get("status") == "ok":
        try:
            ds = LS.program_deflated(registry, dev["id"])
            out["deflated_sharpe"] = {k: (float(v) if isinstance(v, (int, float)) else v) for k, v in ds.items()}
        except Exception as e:  # noqa: BLE001 - a figure that cannot be computed is reported as such, not invented
            out["deflated_sharpe"] = {"error": f"{type(e).__name__}: {e}"[:300]}
    older = registry.older()
    if older:  # this registry follows older records: the search is all of them (registry.combined counts the same)
        out.update(scope="this registry and the older records it follows", registries=[*(str(r.path) for r in older), str(registry.path)], trials_program=registry.program_trials(),
                   rows_program=registry.count() + sum(r.count() for r in older), trials_this_registry=registry.trials(), rows_this_registry=registry.count())
    return out


def save(registry, f: Finding) -> str:
    folder = registry.path / "findings"
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / f"{f.id}.json"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(f), indent=1, default=str))
    os.replace(tmp, p)
    registry.note_finding(p)
    return str(p)


def load(registry, fid: str) -> dict:
    return json.loads((registry.path / "findings" / f"{fid}.json").read_text())


NO_VERDICT = "not worked out: the finding was written before evidence version 15"


def look_ahead_word(row: dict) -> str:
    """What an evaluation's own row says about look-ahead, in words: "passed", "failed" or "not audited". A row without a recorded pass never reads as one."""
    ok = _audit_of(row.get("lookahead_check"))
    if ok is None and ((row.get("spec") or {}).get("entry") or {}).get("type") not in (None, "custom"):
        return "not needed: one of the lab's own entries"
    return {True: "passed", False: "failed"}.get(ok, "not audited")


def look_ahead_of_finding(d: dict) -> str:
    """The same of a finding. One written before version 15 holds the answer of a check that looked at a part of the sessions: its pass is not read as a pass."""
    la = (d.get("evidence_15") or {}).get("look_ahead")
    rules = d.get("rules") or {}
    if isinstance(la, dict):
        ok = la.get("passed")
    elif (d.get("evidence") or {}).get("lookahead_ok") is False:
        ok = False
    else:
        ok = None if rules.get("kind") == "pair" or (rules.get("entry") or {}).get("type") in (None, "custom") and rules.get("kind") != "options_plan" else True
    return {True: "passed", False: "failed"}.get(ok, "not audited")


def listing(registry) -> list[dict]:
    folder = registry.path / "findings"
    out = []
    for p in sorted(folder.glob("*.json")) if folder.exists() else []:
        d = json.loads(p.read_text())
        e15 = d.get("evidence_15") or {}
        out.append({"id": d["id"], "hypothesis": d["hypothesis"], "class": d["classification"], "class_is": CLASS_IS, "verdict_15": e15.get("verdict") or NO_VERDICT,
                    "verdict_basis": e15.get("basis"), "look_ahead": look_ahead_of_finding(d), "family": d["family"], "trials_family": d["configurations_tested_family"],
                    "trials_program": d["configurations_tested_program"]})
    order = {c: i for i, c in enumerate(reversed(P.CLASSES))}
    return sorted(out, key=lambda d: order.get(d["class"], 99))


def register_prospective(registry, candidate: str, by: str) -> dict:
    """Register a frozen candidate for paper tracking on sessions after the protocol's last stored session. Its exact spec is
    already frozen in the registry; from now on `strategy.evaluate(spec, data, "prospective", ...)` evaluates it on the
    sessions stored after 2026-12-10 (none until the store is updated), and every such evaluation is recorded."""
    c = next((x for x in registry.candidates() if x["candidate"] == candidate), None)
    if c is None:
        raise KeyError(f"no candidate {candidate}")
    if not c["frozen"]:
        raise P.ProtocolError("Only a frozen candidate is registered for prospective validation.")
    if c.get("prospective"):
        return c
    first = P.PROSPECTIVE[0].isoformat()
    return registry.note_prospective(candidate, {"first_session": first, "by": by, "spec_hash": c["spec_hash"], "registered": datetime.now(timezone.utc).isoformat(timespec="seconds")})


def lookahead_of(registry, row: dict) -> tuple[bool | None, str]:
    """Whether the signal of a recorded evaluation was checked for look-ahead, and what says so: (True, False, or None when nothing does; words).
    A registered Python signal is a program: only a recorded check says anything about it, its own evaluation's or that of another evaluation of the
    same rules whose signal was the same program (`signal_sha`). A pass counts only from the replay audit (`"kind": "replay"`): the check before it looked at the
    sessions the signal traded and at none it stayed out of, and passed ten of ten signals that chose their days by what came later. Such a pass reads as "not
    audited"; a failure of either check is a failure. Of those, the checks made on the same split speak for it: until
    2026-12-11 the check itself refused honest signals on validation, and those refusals say nothing about development. One that failed beside one that
    passed leaves it open. The lab's own entries hold no program of a team: the evaluator knows the minute at which each of their inputs is known and
    enters after it."""
    spec = row.get("spec") if isinstance(row.get("spec"), dict) else {}
    said = lambda r: _audit_of(r.get("lookahead_check"))
    if said(row) is not None:
        return said(row), f"the check recorded with evaluation {row.get('id')}"
    if spec.get("kind") == "options_plan":
        return True, "an options plan holds no signal program: the plan engine reads the prices known at each entry moment"
    if spec.get("kind") == "pair":
        legs = [lookahead_of(registry, {"spec": leg}) for leg in spec.get("legs") or []]
        return (True, "both legs are the lab's own clock entries") if legs and all(ok for ok, _ in legs) else (None, "a leg of the pair has no recorded check")
    entry = spec.get("entry") if isinstance(spec.get("entry"), dict) else {}
    if not entry.get("type"):
        return None, "the record does not name its entry rule"
    if entry["type"] != "custom":
        return True, "one of the lab's own entries, entered only after the minute its inputs are known"
    sha = row.get("signal_sha")
    # a check speaks for the program it ran: where one of the two rows does not name its program, only a failure is taken from it
    others = [r for r in registry.rows(spec=row.get("spec_hash")) if r["id"] != row.get("id") and said(r) is not None
              and (r.get("signal_sha") == sha or (not said(r) and not (sha and r.get("signal_sha"))))]
    others = [r for r in others if r.get("split") == row.get("split")] or others
    failed = next((r["id"] for r in others if said(r) is False), None)
    passed = next((r["id"] for r in others if said(r)), None)
    if failed and passed:
        return None, f"of the checks of the same rules one failed ({failed}) and one passed ({passed}), and nothing says which version of the signal this evaluation ran"
    part = next((r["id"] for r in (row, *registry.rows(spec=row.get("spec_hash"))) if r.get("split") == row.get("split") and (r.get("lookahead_check") or {}).get("passed")), None) if failed else None
    if part and not (sha and registry.get(failed).get("signal_sha") == sha):  # a pass of a part is no pass, and it is enough to leave a failure of another run open
        return None, f"of the checks of the same rules one failed ({failed}) and one passed in part ({part}), and nothing says which version of the signal this evaluation ran"
    if failed or passed:
        return bool(passed), f"the check recorded with evaluation {failed or passed} of the same rules" + (" failed" if failed else "")
    if any((r.get("lookahead_check") or {}).get("passed") for r in (row, *registry.rows(spec=row.get("spec_hash")))):
        return None, "audited only in part: the check recorded for it never looked at the sessions the signal stayed out of, or ran another version of the signal"
    return None, f"its signal is the program {entry.get('name')!r}, and no look-ahead check of it is recorded"


def _audit_of(check) -> bool | None:
    """What a recorded look-ahead check says: False when it failed, True when the replay audit passed, None when it says nothing (not run, or a pass of the
    check used before the replay audit, which is a pass of a part)."""
    if not isinstance(check, dict) or check.get("passed") is None or check.get("audited") is False:
        return None
    if not check["passed"]:
        return False
    return True if check.get("kind") == "replay" and check.get("audited") is True else None


def evidence_from(registry, family: str, development_id: str, stability: dict | None = None) -> Evidence:
    from strata.lab import stats as LS
    with LS.remembering(registry):  # the class and the verdict read the same family test
        return _evidence_from(registry, family, development_id, stability)


def _evidence_from(registry, family: str, development_id: str, stability: dict | None) -> Evidence:
    e = figures(registry, family, development_id, stability)
    if e.verdict_15 is None:
        e.verdict_15 = _short(evidence_15(registry, registry.get(development_id)))
    return e


def figures(registry, family: str, development_id: str, stability: dict | None = None) -> Evidence:
    """The Evidence of a configuration, read from the registry: its development evaluation (a full one carries the
    bootstrap and placebo; otherwise the bootstrap is computed from the stored vector and the placebo is left unknown), its own
    family-wise p (the largest of it under every family name it was tried under), and, when it is a candidate, its FIRST validation and holdout
    evaluations with figures: a later one is a rerun and replaces nothing. An options plan is read in dollars by its own protocol (`Evidence.options`)."""
    import numpy as np

    from strata.lab import evidence15 as E15
    from strata.lab import stats as LS
    dev = _of(registry, development_id, "development", family)
    m = dev.get("metrics") or {}
    rep = m.get("report") or {}
    family_p, _ = LS.searched_family_p(registry, family, dev)
    audited, _ = lookahead_of(registry, dev)
    if registry.unit_of(dev) == "usd" and "mean_bp" not in m:
        c = registry.candidate_of(family, dev["spec_hash"]) or {}
        v = E15.verdict(registry, development_id)
        return Evidence(dev_trades=int(m.get("trades") or 0), lookahead_ok=audited, family_p=family_p, stable=(stability or {}).get("stable"),
                        holdout_spent=bool(c.get("holdout_spent")), frozen=bool(c.get("frozen")), prospective=bool(c.get("prospective")),
                        options=v, verdict_15=_short(v))
    vec = np.asarray(registry.vector(dev), float)
    net = rep.get("net") or LS.bootstrap_mean(vec[0])
    exc = rep.get("excess") or LS.bootstrap_mean(vec[1], seed=8)
    e = Evidence(dev_mean_bp=m.get("mean_bp"), dev_trades=int(m.get("trades") or 0), dev_p=net.get("p_one_sided"), dev_excess_p=exc.get("p_one_sided"),
                 placebo_p=(rep.get("placebo") or {}).get("p"), lookahead_ok=audited, family_p=family_p, stable=(stability or {}).get("stable"), dev_mean_bp_2x=m.get("mean_bp_2x"))
    e.dev_unresolved, e.dev_worst_bp = unresolved_of(dev)
    e.own_benchmark = E15.is_its_benchmark(dev)
    rows = [("development", dev)]
    c = registry.candidate_of(family, dev["spec_hash"])
    if c:
        e.holdout_spent, e.frozen, e.prospective = bool(c.get("holdout_spent")), bool(c.get("frozen")), bool(c.get("prospective"))
        val = [r for r in registry.rows(family=family, split="validation", spec=dev["spec_hash"]) if r.get("status") == "ok"]
        if val:
            rows.append(("validation", val[0]))
            vm = val[0]["metrics"]
            e.val_mean_bp = vm.get("mean_bp")
            e.val_trades = int(vm.get("trades") or 0)
            # a year counts only with enough trades to say anything: one winning trade is not a positive year
            e.val_years_positive = sum(1 for y in (vm.get("by_year") or {}).values() if y["mean_bp"] > 0 and int(y.get("trades") or 0) >= P.MIN_TRADES_YEAR)
            e.val_p_bh = LS.validation_bh(registry).get(c["candidate"], {}).get("p_bh")
            e.val_unresolved, e.val_worst_bp = unresolved_of(val[0])
        ho = [r for r in registry.rows(family=family, split="holdout", spec=dev["spec_hash"]) if r.get("status") == "ok"]
        if ho:
            rows.append(("holdout", ho[0]))
            hb = LS.bootstrap_mean(np.asarray(registry.vector(ho[0])[0], float))
            e.holdout_mean_bp, e.holdout_ci, e.holdout_trades = hb["mean"], hb["ci"], int(hb["trades"])
            e.holdout_unresolved, e.holdout_worst_bp = unresolved_of(ho[0])
    e.barred = E15.in_the_way(registry, rows) or None
    return e


def _short(v: dict) -> dict:
    return {k: v.get(k) for k in ("basis", "verdict", "reasons")}
