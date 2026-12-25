"""One program-wide record from several team registries, and the classes of every finding re-derived from it.

The protocol adjusts across the whole research program: Benjamini-Hochberg over every candidate put forward, the deflated
Sharpe ratio with every configuration the program evaluated, the candidate and holdout limits per strategy. When research
teams each write their own registry folder, each of those figures computed on one folder is a team's, not the program's.

`merge(sources, into)` writes a new folder that holds every line of every source, in the sources' order and, inside a
team, in the team's own order. Each line is kept whole (`record`, byte for byte the same canonical JSON, so it keeps the
hash its team's chain gave it: `source_hash`); the merged folder chains its own lines over them. The vectors are copied
under vectors/<team>/ and the findings under findings/<team>/. `program.json` says which registries were merged, how each
verified, which family names two teams shared (renamed <team>/<family> in the merged view only) and which configurations
two teams both evaluated (one trial, shown under both teams). A merged record is read through `Registry` like any other
and refuses writes.

`reclassify(merged)` re-derives each finding's evidence and class from the merged record under the current rules and writes
reclassification.json: for every finding its stored class and evidence, the new ones, and for a class that changed, which
evidence changed and the rule behind each change. The stored findings are not rewritten.
"""
from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from strata.lab import protocol as P
from strata.lab.registry import CHAINED, FINDINGS, Registry, canonical, code_fingerprint


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def source_name(path: Path) -> str:
    """A team's name in the merged record: the folder holding `registry/` (lab_run/<team>/registry), else the folder's own name."""
    path = Path(path).resolve()
    return path.parent.name if path.name == "registry" else path.name


def merge(sources: list[Path | str], into: Path | str) -> dict:
    into = Path(into)
    if into.exists() and any(into.iterdir()):
        raise P.ProtocolError(f"{into} is not empty: a merged record is written once, into a new folder (merge again into another).")
    srcs = [Path(s).resolve() for s in sources]
    names = [source_name(s) for s in srcs]
    if len(set(names)) != len(names):
        raise ValueError(f"two sources have the same team name: {names}")
    if len(set(srcs)) != len(srcs):
        raise ValueError("the same registry was given twice")
    raw: dict[str, dict[str, list[bytes]]] = {}
    checks: dict[str, dict] = {}
    follows: dict[Path, None] = {}  # the older records the teams followed: the merged record follows them too
    for s, n in zip(srcs, names):
        if not (s / "registry.jsonl").exists():
            raise ValueError(f"{s} holds no registry.jsonl")
        reg = Registry(s)
        if reg.program is not None:
            raise ValueError(f"{s} is itself a merged record: merge the team registries")
        if reg.absent:
            raise P.ProtocolError(f"The registry of {n} follows an older record that is not there ({', '.join(reg.absent)}): merged without it, its corrections would be too small.")
        follows.update({r.path.resolve(): None for r in reg.older()})
        with reg._locked():  # a snapshot: a team still writing waits for us, and we do not read half a line
            checks[n] = reg.verify()
            raw[n] = {name: [ln for ln in ((s / name).read_bytes().splitlines() if (s / name).exists() else []) if ln.strip()] for name in CHAINED}
        broken = [k for k, v in checks[n].items() if isinstance(v, dict) and not v.get("intact", True)]
        if broken:
            raise P.ProtocolError(f"The registry of {n} does not verify ({', '.join(broken)}): it is not merged. {json.dumps(checks[n])[:600]}")
    # family names two teams both used are renamed <team>/<family> in the merged view (a family is one team's hypothesis)
    fams: dict[str, set[str]] = {}
    for n in names:
        for ln in raw[n]["registry.jsonl"] + raw[n]["candidates.jsonl"] + raw[n]["grids.jsonl"] + raw[n]["access.jsonl"]:
            f = json.loads(ln).get("family")
            if f is not None:
                fams.setdefault(f, set()).add(n)
    shared = {f for f, who in fams.items() if len(who) > 1}
    renames = {n: {f: f"{n}/{f}" for f in shared if n in fams[f]} for n in names}
    # configurations two teams both evaluated: one trial, shown under both teams
    by_spec: dict[str, set[str]] = {}
    for n in names:
        for ln in raw[n]["registry.jsonl"]:
            r = json.loads(ln)
            if not r.get("variant_of"):  # the cost stress of a plan is not another configuration (Registry.trials)
                by_spec.setdefault(r.get("spec_hash"), set()).add(n)
    dup = {h: sorted(w) for h, w in by_spec.items() if len(w) > 1}
    noncanon = {n: sum(1 for name in CHAINED for ln in raw[n][name] if canonical(json.loads(ln)).encode() != ln) for n in names}
    into.mkdir(parents=True, exist_ok=True)
    program = {"merged": _now(), "code": code_fingerprint(), "protocol": P.fingerprint(),
               "sources": [{"name": n, "path": str(s), "lines": {k: len(v) for k, v in raw[n].items()},
                            "last_line_hash": {k: (hashlib.sha256(v[-1]).hexdigest()[:16] if v else None) for k, v in raw[n].items()},
                            "verify": checks[n], "non_canonical_lines": noncanon[n]} for s, n in zip(srcs, names)],
               "families": {n: r for n, r in renames.items() if r}, "duplicate_configurations": {"count": len(dup), "by_spec": dup},
               "rows": sum(len(raw[n]["registry.jsonl"]) for n in names), "distinct_configurations": len(by_spec)}
    (into / "program.json").write_text(json.dumps(program, indent=1))
    for s, n in zip(srcs, names):
        if (s / "vectors").exists():
            shutil.copytree(s / "vectors", into / "vectors" / n, ignore=shutil.ignore_patterns(".*"))
        if (s / "findings").exists():
            shutil.copytree(s / "findings", into / "findings" / n, ignore=shutil.ignore_patterns("*.tmp", ".*"))
        if (s / FINDINGS).exists():  # the hashes of the findings as each team saved them
            shutil.copy2(s / FINDINGS, into / "findings" / n / FINDINGS)
    reg = Registry(into, archives=[p for p in follows if p not in srcs])
    reg._merge_writing = True
    with reg._locked():
        for name in CHAINED:
            rows = []
            for n in names:
                for ln in raw[n][name]:
                    rec = json.loads(ln)
                    rows.append({"source": n, "source_seq": rec.get("seq"), "source_hash": hashlib.sha256(ln).hexdigest()[:16], "record": rec})
            if rows:
                reg._append(name, rows)
    reg._merge_writing = False
    out = Registry(into)
    return {"into": str(into), "sources": names, "rows": program["rows"], "distinct_configurations": program["distinct_configurations"],
            "duplicate_configurations": len(dup), "renamed_families": program["families"], "candidates": len(out.candidates()), "verify": out.verify()["intact"],
            "non_canonical_lines": noncanon}


# ----------------------------------------------------------------------------- reclassify
RULES = {
    "family_p": "H4: the family-wise p is the configuration's own max-statistic adjusted p, no longer the family best's SPA p",
    "val_p_bh": "H3: Benjamini-Hochberg across every candidate of the merged program record (a configuration put forward by two teams counts once)",
    "val_trades": f"H5: minimum evidence, at least {P.MIN_TRADES_VALIDATION} validation trades",
    "val_years_positive": f"H5: a validation year counts as positive only with at least {P.MIN_TRADES_YEAR} trades",
    "holdout_trades": f"H5: minimum evidence, at least {P.MIN_TRADES_HOLDOUT} holdout trades",
    "dev_p": f"H5: no bootstrap p-value below {P.MIN_TRADES_FOR_P} trades",
    "dev_excess_p": f"H5: no bootstrap p-value below {P.MIN_TRADES_FOR_P} trades",
    "lookahead_ok": "V15: a look-ahead check that is not recorded is not a pass (a registered signal without one is not audited), and neither is a pass of the check used before "
                    "the replay audit, which never looked at the sessions a signal stayed out of",
    "stable": f"L3: the neighbourhood rule needs a positive own mean and at least {P.STABILITY_MIN_NEIGHBOURS} recorded neighbours",
    "holdout_spent": "H1/H3: a holdout is spent by a recorded holdout of the same configuration or skeleton in any family or team before the candidate was registered, "
                     "or by a candidate of another team with identical development trades",
}


def program_checks(reg: Registry) -> dict:
    """The per-strategy limits checked across teams, after the fact (each team's registry could only check its own):
    candidates differing only in parameter values (one skeleton) beyond MAX_CANDIDATES_PER_FAMILY in the whole program; candidates
    registered after a holdout of the same skeleton had been seen in ANOTHER team (their holdout is spent); and candidates of
    different teams whose development trades are identical (one strategy). Returns {"by_candidate": {id: {...}}, ...}."""
    from strata.lab.registry import same_trades, skeleton
    cands = reg.candidates()
    sk = {c["candidate"]: skeleton(c["spec"]) for c in cands}
    seen_at: dict[str, str] = {}  # skeleton -> earliest time a holdout of it produced figures
    for r in reg.rows(split="holdout"):
        if r.get("status") == "ok":
            k = skeleton(r["spec"])
            seen_at[k] = min(seen_at.get(k, r["time"]), r["time"])
    by_sk: dict[str, list[str]] = {}
    for c in cands:
        by_sk.setdefault(sk[c["candidate"]], []).append(c["candidate"])
    out: dict[str, dict] = {}
    for c in cands:
        k = sk[c["candidate"]]
        team = c["candidate"].split("/", 1)[0]
        other_seen = [r["time"] for r in reg.rows(split="holdout") if r.get("status") == "ok" and skeleton(r["spec"]) == k and r.get("team_registry") != team]
        late = bool(other_seen) and min(other_seen) <= c["time"]
        out[c["candidate"]] = {"skeleton_candidates_program": len(by_sk[k]), "over_limit": len(by_sk[k]) > P.MAX_CANDIDATES_PER_FAMILY,
                               "holdout_spent_by_another_team": late, "identical_trades_to": []}
    vecs = {}
    for c in cands:
        try:
            vecs[c["candidate"]] = reg.trade_vector(c["development_evaluation"]) if c.get("development_evaluation") else None
        except (KeyError, OSError):
            vecs[c["candidate"]] = None
    # the same trades are the same results on the same sessions, in one unit
    where = {c["candidate"]: reg.provenance(reg.get(c["development_evaluation"])) if vecs.get(c["candidate"]) is not None else None for c in cands}
    ids = list(vecs)
    spec_of = {c["candidate"]: c["spec_hash"] for c in cands}
    ho_time = lambda cid: min((r["time"] for r in reg.rows(split="holdout", spec=spec_of[cid]) if r.get("status") == "ok" and r.get("team_registry") == cid.split("/", 1)[0]),
                              default=None)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            if a.split("/", 1)[0] != b.split("/", 1)[0] and vecs[a] is not None and vecs[b] is not None and where[a] == where[b] and same_trades(vecs[a], vecs[b]):
                out[a]["identical_trades_to"].append(b)
                out[b]["identical_trades_to"].append(a)
                # one strategy, two teams: a holdout seen by one is spent for the other (unless the other's own came first)
                ta, tb = ho_time(a), ho_time(b)
                if tb is not None and (ta is None or ta > tb):
                    out[a]["holdout_spent_by_another_team"] = True
                if ta is not None and (tb is None or tb > ta):
                    out[b]["holdout_spent_by_another_team"] = True
    return {"by_candidate": out, "over_limit": sorted(c for c, v in out.items() if v["over_limit"]),
            "holdout_spent_by_another_team": sorted(c for c, v in out.items() if v["holdout_spent_by_another_team"]),
            "identical_across_teams": sorted(c for c, v in out.items() if v["identical_trades_to"])}


def _differs(a, b) -> bool:
    if isinstance(a, float) and isinstance(b, float):
        return abs(a - b) > 1e-9 * max(1.0, abs(a), abs(b))
    return a != b


def reclassify(path: Path | str) -> dict:
    from strata.lab import leaderboard as LB
    from strata.lab import stats as LS
    from strata.lab.robust import stability
    reg = Registry(path)
    if reg.program is None:
        raise ValueError(f"{path} is not a merged program record (no program.json): run `python -m strata.lab merge` first")
    reg._memo = {}  # family tests and the BH step are computed once per family / once for the program
    checks = program_checks(reg)
    out = []
    for src in [s["name"] for s in reg.program["sources"]]:
        folder = reg.path / "findings" / src
        for fp in sorted(folder.glob("*.json")) if folder.exists() else []:
            d = json.loads(fp.read_text())
            item = {"team": src, "finding": d.get("id"), "file": str(fp.relative_to(reg.path)), "old_class": d.get("classification"), "old_reasons": d.get("classification_reasons")}
            dev_local = (d.get("development") or {}).get("id")
            if not dev_local:
                out.append({**item, "new_class": None, "changed": False, "status": "not re-derived: the finding names no development evaluation"})
                continue
            try:
                dev = reg.get(f"{src}/{dev_local}")
            except KeyError:
                out.append({**item, "new_class": None, "changed": False, "status": f"not re-derived: its development evaluation {dev_local} is not in {src}'s registry"})
                continue
            if dev.get("asset") != "underlying":
                out.append({**item, "new_class": None, "changed": False,
                            "status": "not re-derived: an options plan's registry row carries no per-trade mean or years (review M1), so its class cannot be read from the "
                                      "record; the stored class stands as its team wrote it",
                            "evidence_15": LB.evidence_15(reg, dev)})
                continue
            try:
                st = stability(reg, dev["family"], dev["spec"])
            except (ValueError, KeyError, TypeError) as e:  # a spec the current evaluator no longer reads: the rule cannot be applied
                st = {"stable": None, "reason": f"neighbourhood rule not applied: {e}"[:300]}
            st.pop("detail", None)
            ev = LB.evidence_from(reg, dev["family"], dev["id"], st)
            cand = reg.candidate_of(dev["family"], dev["spec_hash"])
            pc = checks["by_candidate"].get((cand or {}).get("candidate"), {})
            if pc.get("holdout_spent_by_another_team"):
                ev.holdout_spent = True  # the team could not see the other team's holdout; the program can
            cls, why = LB.classify(ev)
            item["evidence_15"] = LB.evidence_15(reg, dev)  # beside the class, whose rule stays the one it was written by
            new_ev, old_ev = asdict(ev), d.get("evidence") or {}
            changed_fields = {k: {"old": old_ev.get(k), "new": new_ev.get(k)} for k in new_ev if k in old_ev and _differs(old_ev.get(k), new_ev.get(k))}
            added = {k: new_ev[k] for k in new_ev if k not in old_ev}
            rules = sorted({RULES[k] for k in changed_fields if k in RULES} | {RULES[k] for k in added if k in RULES and new_ev[k] is not None})
            if pc:
                item["program_checks"] = pc
            item.update(new_class=cls, new_reasons=why, changed=cls != d.get("classification"), evidence_changed=changed_fields, evidence_added=added,
                        rules=rules if cls != d.get("classification") else [], status="re-derived from the merged record")
            if dev.get("status") == "ok":
                ds = LS.program_deflated(reg, dev["id"])
                item["deflated_sharpe"] = ds
            out.append(item)
    bh = LS.validation_bh(reg)
    res = {"written": _now(), "code": code_fingerprint(), "protocol": P.fingerprint(), "registry": str(reg.path), "sources": [s["name"] for s in reg.program["sources"]],
           "trials_program": reg.trials(), "rows_program": reg.count(), "candidates_in_adjustment": max((v["candidates_in_adjustment"] for v in bh.values()), default=0),
           "validation_bh": bh, "program_checks": {k: v for k, v in checks.items() if k != "by_candidate"}, "findings": len(out), "changed": [o for o in out if o.get("changed")], "all": out,
           "evidence_version": 15, "classes_are": LB.CLASS_IS, "p_rule": LS.P_RULE, "p_version": LS.P_RULE_VERSION,
           "minimum_evidence": {"development_trades": P.MIN_TRADES, "validation_trades": P.MIN_TRADES_VALIDATION, "holdout_trades": P.MIN_TRADES_HOLDOUT,
                                "trades_per_counted_year": P.MIN_TRADES_YEAR, "trades_for_a_p_value": P.MIN_TRADES_FOR_P}}
    (reg.path / "reclassification.json").write_text(json.dumps(res, indent=1, default=str))
    return {"written": str(reg.path / "reclassification.json"), "findings": len(out), "changed": len(res["changed"]),
            "changes": [{k: o.get(k) for k in ("team", "finding", "old_class", "new_class", "rules")} for o in res["changed"]],
            "not_re_derived": sum(1 for o in out if o.get("new_class") is None), "program_checks": res["program_checks"], "trials_program": res["trials_program"], "candidates_in_adjustment": res["candidates_in_adjustment"]}
