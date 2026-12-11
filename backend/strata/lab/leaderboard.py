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


@dataclass
class Evidence:
    """The figures `classify` reads. None = not known / not done."""
    dev_mean_bp: float | None = None
    dev_trades: int = 0
    dev_p: float | None = None  # one-sided, session-clustered bootstrap, net of costs
    dev_excess_p: float | None = None  # the same for the return in excess of drift
    placebo_p: float | None = None
    lookahead_ok: bool = True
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


def classify(e: Evidence) -> tuple[str, list[str]]:
    """The protocol's classes, in order. Returns (class, reasons). Where the protocol leaves a case open the cautious
    reading is used: a validation or holdout result of the opposite sign rejects the candidate; 'survived' needs the
    stricter of the two validation thresholds (Benjamini-Hochberg-adjusted p < 0.05)."""
    why: list[str] = []
    if not e.lookahead_ok:
        return "Rejected", ["failed a look-ahead check"]
    if e.dev_mean_bp is None or e.dev_mean_bp <= 0:
        return "Rejected", ["not positive on development after costs"]
    if e.dev_trades < P.MIN_TRADES:
        return "Inconclusive", [f"{e.dev_trades} trades on development (fewer than {P.MIN_TRADES})"]
    if e.dev_p is None or e.dev_p >= 0.05:
        return "Rejected", [f"indistinguishable from zero on development (one-sided p = {e.dev_p})"]
    if e.dev_excess_p is not None and e.dev_excess_p >= 0.05:
        return "Rejected", [f"indistinguishable from the market's drift on development (p = {e.dev_excess_p})"]
    if e.placebo_p is not None and e.placebo_p >= P.PLACEBO_LEVEL:
        return "Rejected", [f"no better than matched random entries (placebo p = {e.placebo_p})"]
    if e.placebo_p is None:  # a grid row has no placebo; the protocol rejects on a failed placebo, so an unrun one cannot pass
        return "Inconclusive", ["the matched random-entry placebo was not run (a grid or quick evaluation): evaluate this configuration with its full report"]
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
    if e.holdout_mean_bp <= 0:
        return "Rejected", ["holdout has the opposite sign"]
    lo, hi = (e.holdout_ci or [None, None])[:2]
    if lo is None or not (lo <= e.val_mean_bp <= hi):
        return "Promising but unvalidated", ["holdout the same sign but its interval excludes the validation estimate"]
    if e.frozen and e.prospective:
        return "Awaiting prospective validation", ["survived historical validation; frozen and registered for paper tracking"]
    return "Survived historical validation", ["development, validation and the single holdout evaluation agree"]


def validation_passed(e: Evidence) -> tuple[bool, list[str]]:
    """The validation half of the protocol, from figures: a positive mean on at least MIN_TRADES_VALIDATION trades, a
    Benjamini-Hochberg-adjusted one-sided p below VALIDATION_P, and VALIDATION_YEARS_POSITIVE positive years (each with at
    least MIN_TRADES_YEAR trades). The holdout is offered only when this holds (spend_holdout reads it, not a class name)."""
    why = []
    if e.val_mean_bp is None:
        return False, ["not taken to validation"]
    if e.val_mean_bp <= 0:
        why.append("validation has the opposite sign")
    if (e.val_trades or 0) < P.MIN_TRADES_VALIDATION:
        why.append(f"{e.val_trades or 0} trades in validation (fewer than {P.MIN_TRADES_VALIDATION}): too few to validate")
    if e.val_p_bh is None or e.val_p_bh >= P.VALIDATION_P:
        why.append(f"validation not significant after Benjamini-Hochberg across the program's candidates (p = {e.val_p_bh}, level {P.VALIDATION_P})")
    if (e.val_years_positive or 0) < P.VALIDATION_YEARS_POSITIVE:
        why.append(f"positive in {e.val_years_positive or 0} validation years with at least {P.MIN_TRADES_YEAR} trades (needs {P.VALIDATION_YEARS_POSITIVE})")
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
    reproduce: str = ""
    adjustment: dict = field(default_factory=dict)  # what the program-wide figures were computed over (registries, candidates, trials) and the deflated Sharpe
    limitations: str = ("Earlier versions of Strata and its user have looked at all of these years for other questions; the holdout "
                        "is untouched by this program, not by all eyes. Prospective paper validation is the only clean test.")
    written: str = ""


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60] or "finding"


def build(registry, *, hypothesis: str, mechanism: str, family: str, team: str, evidence: Evidence, development_id: str, validation_id: str | None = None,
          holdout_id: str | None = None, sensitivity: dict | None = None, failure_modes: list[str] | None = None, reviewer_assessment: str = "", fid: str | None = None) -> Finding:
    """A finding around recorded evaluations: the figures are copied from the registry rows, the trial counts are the
    registry's, and the class is `classify(evidence)`."""
    dev = registry.get(development_id)
    pick = lambda r: None if r is None else {"id": r["id"], "split": r["split"], "metrics": r.get("metrics"), "time": r["time"]}
    val = registry.get(validation_id) if validation_id else None
    ho = registry.get(holdout_id) if holdout_id else None
    cls, why = classify(evidence)
    rep = (dev.get("metrics") or {}).get("report") or {}
    adjustment = program_adjustment(registry, dev)
    f = Finding(id=fid or _slug(f"{family}-{dev['spec_hash']}"), hypothesis=hypothesis, rules=dev["spec"], mechanism=mechanism, family=family, team=team,
                configurations_tested_family=registry.trials(family), configurations_tested_program=registry.trials(), development=pick(dev), validation=pick(val), holdout=pick(ho),
                sample_sizes={k: (r or {}).get("metrics", {}).get("trades") if r else None for k, r in (("development", dev), ("validation", val), ("holdout", ho))},
                uncertainty={"development_ci_bp": (rep.get("net") or {}).get("ci"), "development_p": (rep.get("net") or {}).get("p_one_sided"), "placebo": rep.get("placebo")},
                sensitivity=sensitivity or {}, failure_modes=failure_modes or [], reviewer_assessment=reviewer_assessment, evidence=asdict(evidence), classification=cls,
                classification_reasons=why, reproduce=f"python -m strata.lab rerun {development_id} --registry {registry.path}", adjustment=adjustment,
                written=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    return f


def program_adjustment(registry, dev: dict) -> dict:
    """What the program-wide figures of a finding were computed over: the registries (one, or a merged program record), the
    candidates in the Benjamini-Hochberg step, the distinct configurations (trials), and the deflated Sharpe ratio of the
    development evaluation with that trial count (intraday evaluations only)."""
    from strata.lab import stats as LS
    prog = getattr(registry, "program", None)
    out = {"scope": "merged program record" if prog else "this registry only", "registries": (prog or {}).get("sources") or [str(registry.path)],
           "trials_program": registry.trials(), "rows_program": registry.count(),
           "candidates_in_adjustment": max((v["candidates_in_adjustment"] for v in LS.validation_bh(registry).values()), default=0)}
    if dev.get("asset") == "underlying" and dev.get("status") == "ok":
        try:
            ds = LS.program_deflated(registry, dev["id"])
            out["deflated_sharpe"] = {k: (float(v) if isinstance(v, (int, float)) else v) for k, v in ds.items()}
        except Exception as e:  # noqa: BLE001 - a figure that cannot be computed is reported as such, not invented
            out["deflated_sharpe"] = {"error": f"{type(e).__name__}: {e}"[:300]}
    return out


def save(registry, f: Finding) -> str:
    folder = registry.path / "findings"
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / f"{f.id}.json"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(f), indent=1, default=str))
    os.replace(tmp, p)
    return str(p)


def load(registry, fid: str) -> dict:
    return json.loads((registry.path / "findings" / f"{fid}.json").read_text())


def listing(registry) -> list[dict]:
    folder = registry.path / "findings"
    out = []
    for p in sorted(folder.glob("*.json")) if folder.exists() else []:
        d = json.loads(p.read_text())
        out.append({"id": d["id"], "hypothesis": d["hypothesis"], "class": d["classification"], "family": d["family"], "trials_family": d["configurations_tested_family"],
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


def evidence_from(registry, family: str, development_id: str, stability: dict | None = None) -> Evidence:
    """The Evidence of a configuration, read from the registry: its development evaluation (a full one carries the
    bootstrap and placebo; otherwise the bootstrap is computed from the stored vector and the placebo is left unknown), the
    family's SPA p-value, and, when it is a candidate, its latest validation and holdout evaluations."""
    import numpy as np

    from strata.lab import stats as LS
    dev = registry.get(development_id)
    m = dev.get("metrics") or {}
    rep = m.get("report") or {}
    vec = np.asarray(registry.vector(dev), float)
    net = rep.get("net") or LS.bootstrap_mean(vec[0])
    exc = rep.get("excess") or LS.bootstrap_mean(vec[1], seed=8)
    ft = LS.family_test(registry, family)
    e = Evidence(dev_mean_bp=m.get("mean_bp"), dev_trades=int(m.get("trades") or 0), dev_p=net.get("p_one_sided"), dev_excess_p=exc.get("p_one_sided"),
                 placebo_p=(rep.get("placebo") or {}).get("p"), lookahead_ok=(dev.get("lookahead_check") or {}).get("passed", True),
                 family_p=LS.own_family_p(ft, registry, family, dev), stable=(stability or {}).get("stable"), dev_mean_bp_2x=m.get("mean_bp_2x"))
    c = registry.candidate_of(family, dev["spec_hash"])
    if c:
        e.holdout_spent, e.frozen, e.prospective = bool(c.get("holdout_spent")), bool(c.get("frozen")), bool(c.get("prospective"))
        val = [r for r in registry.rows(family=family, split="validation", spec=dev["spec_hash"]) if r.get("status") == "ok"]
        if val:
            vm = val[-1]["metrics"]
            e.val_mean_bp = vm.get("mean_bp")
            e.val_trades = int(vm.get("trades") or 0)
            # a year counts only with enough trades to say anything: one winning trade is not a positive year
            e.val_years_positive = sum(1 for y in (vm.get("by_year") or {}).values() if y["mean_bp"] > 0 and int(y.get("trades") or 0) >= P.MIN_TRADES_YEAR)
            e.val_p_bh = LS.validation_bh(registry).get(c["candidate"], {}).get("p_bh")
        ho = [r for r in registry.rows(family=family, split="holdout", spec=dev["spec_hash"]) if r.get("status") == "ok"]
        if ho:
            hb = LS.bootstrap_mean(np.asarray(registry.vector(ho[-1])[0], float))
            e.holdout_mean_bp, e.holdout_ci, e.holdout_trades = hb["mean"], hb["ci"], int(hb["trades"])
    return e
