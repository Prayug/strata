"""python -m strata.lab: the lab from the command line. Every command prints JSON.

  evaluate SPEC.json [--split development] --team T --family F [--quick]      one configuration, recorded
  grid GRID.json --team T --family F                                          {"base": spec, "axes": {path: [values]}} on development
  list [--family F] [--split S]                                               the registry's rows (short form)
  candidates [--family F] | register SPEC.json --team T --family F            candidates (at most 3 per family)
  family-test F                                                               White's reality check and Hansen's SPA over a family
  stability F SPEC.json                                                       the neighbourhood rule from the recorded grid
  classify EVAL_ID                                                            the protocol's class of a development evaluation, from the registry
  write-finding F.json                                                        {"development_id", "hypothesis", "mechanism", ...}: a leaderboard record
  finding ID | findings                                                       stored leaderboard records
  rerun EVAL_ID                                                               evaluate a recorded configuration again (recorded too) and compare
  verify                                                                      check the chained registry files, heads and vector hashes
  merge REGISTRY_DIR... --into DIR                                            one program-wide record from several team registries (merge.py)
  reclassify --registry MERGED_DIR                                            every finding's class re-derived from a merged record

The data folder is Strata's (STRATA_DATA_DIR); the registry is <data folder>/lab unless --registry is given.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path


def _out(x) -> None:
    print(json.dumps(x, indent=1, default=str))


def _short(r: dict) -> dict:
    m = r.get("metrics") or {}
    return {"id": r["id"], "family": r.get("family"), "team": r.get("team"), "split": r.get("split"), "status": r.get("status"), "spec_hash": r.get("spec_hash"),
            "trades": m.get("trades"), "mean_bp": None if m.get("mean_bp") is None else round(m["mean_bp"], 3),
            "mean_bp_2x": None if m.get("mean_bp_2x") is None else round(m["mean_bp_2x"], 3), "look_ahead": _look_ahead(r), **_left_open(r), "error": r.get("error")}


def _look_ahead(r: dict) -> str:
    from strata.lab.leaderboard import look_ahead_word
    return look_ahead_word(r)


def _left_open(r: dict) -> dict:
    """The trades without an exit price, named only when there are any."""
    from strata.lab.leaderboard import unresolved_of
    n, worst = unresolved_of(r)
    return {"unresolved_trades": n, "mean_bp_with_them_at_worst": None if worst is None else round(worst, 3)} if n else {}


def _compact(r: dict) -> dict:
    """An evaluation without the spec echo and the per-year lists (the registry row has everything: `list`, or --full)."""
    m = dict(r.get("metrics") or {})
    rep = m.pop("report", None) or {}
    years = m.pop("by_year", {})
    out = {k: r.get(k) for k in ("id", "family", "split", "status", "spec_hash", "data_fingerprint", "candidate", "error")}
    out["metrics"] = {k: (round(v, 3) if isinstance(v, float) else v) for k, v in m.items()}
    out["years"] = {y: v["mean_bp"] for y, v in years.items()}
    out["look_ahead"] = _look_ahead(r)
    if rep:
        rd = lambda d: {k: ([round(x, 3) for x in v] if isinstance(v, list) else round(v, 4) if isinstance(v, float) else v) for k, v in (d or {}).items()}
        out["report"] = {"net": rd(rep.get("net")), "excess_over_drift": rd(rep.get("excess")), "excess_over_earlier_sessions": rd(rep.get("excess_trailing")), "placebo": rd(rep.get("placebo")),
                         "top_5_days_removed_bp": rep.get("top_days_removed_bp"), "years_positive": rep.get("years_positive")}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m strata.lab")
    ap.add_argument("command")
    ap.add_argument("arg", nargs="*")
    ap.add_argument("--registry", type=Path)
    ap.add_argument("--split", default="development")
    ap.add_argument("--team", default="cli")
    ap.add_argument("--family")
    ap.add_argument("--role", default="research")
    ap.add_argument("--token")
    ap.add_argument("--quick", action="store_true", help="skip the bootstrap and placebo")
    ap.add_argument("--full", action="store_true", help="print the whole registry row")
    ap.add_argument("--into", type=Path, help="merge: the new folder of the program-wide record")
    a = ap.parse_args(argv)
    from strata.lab import leaderboard as LB
    from strata.lab import protocol as P
    from strata.lab.registry import Registry
    cmd = a.command
    if cmd in ("merge", "reclassify"):  # before any Registry(): neither may fall back to the data folder's own registry
        from strata.lab import merge as M
        try:
            if cmd == "merge":
                if not a.into or not a.arg:
                    raise SystemExit("merge needs registry folders and --into DIR")
                _out(M.merge(a.arg, a.into))
            else:
                if not a.registry:
                    raise SystemExit("reclassify needs --registry MERGED_DIR")
                _out(M.reclassify(a.registry))
        except P.ProtocolError as e:
            _out({"refused": str(e)})
            return 2
        return 0
    reg = Registry(a.registry)

    def data():
        from strata.lab.data import load
        return load()

    def need_family():
        if not a.family:
            raise SystemExit("--family is required")
        return a.family

    try:
        if cmd == "evaluate":
            from strata.lab.strategy import evaluate
            spec = json.loads(Path(a.arg[0]).read_text())
            r = evaluate(spec, data(), a.split, registry=reg, team=a.team, family=need_family(), role=a.role, token=a.token, full=not a.quick)
            r.pop("sessions", None)
            _out(r if a.full else _compact(r))
        elif cmd == "grid":
            from strata.lab.strategy import evaluate_grid
            g = json.loads(Path(a.arg[0]).read_text())
            res = evaluate_grid(g["base"], g["axes"], data(), registry=reg, team=a.team, family=need_family(), role=a.role)
            ok = sorted((r for r in res["rows"] if r["status"] == "ok"), key=lambda r: -(r["metrics"].get("mean_bp") or -1e9))
            _out({"configurations": len(res["rows"]), "seconds": res["seconds"], "grid": res["grid"]["seq"], "best_5": [_short(r) for r in ok[:5]],
                  "positive_after_costs": sum(1 for r in ok if (r["metrics"].get("mean_bp") or 0) > 0), "trials_in_family": reg.trials(a.family), "trials_in_program": reg.program_trials(), "rows_in_program": reg.program_count()})
        elif cmd == "list":
            _out([_short(r) for r in reg.rows(family=a.family, split=a.split if "--split" in (argv or sys.argv) else None)])
        elif cmd == "candidates":
            _out(reg.candidates(a.family))
        elif cmd == "register":
            _out(reg.register_candidate(need_family(), json.loads(Path(a.arg[0]).read_text()), a.team))
        elif cmd == "family-test":
            from strata.lab.stats import family_test
            _out(family_test(reg, a.arg[0], a.split))
        elif cmd == "stability":
            from strata.lab.robust import stability
            r = stability(reg, a.arg[0], json.loads(Path(a.arg[1]).read_text()))
            r.pop("detail", None)
            _out(r)
        elif cmd == "classify":
            from dataclasses import asdict
            from strata.lab.robust import stability
            row = reg.get(a.arg[0])
            st = stability(reg, row["family"], row["spec"])
            e = LB.evidence_from(reg, row["family"], row["id"], st)
            cls, why = LB.classify(e)
            _out({"evaluation": row["id"], "family": row["family"], "class": cls, "reasons": why, "class_is": LB.CLASS_IS, "verdict_15": e.verdict_15, "evidence": asdict(e), "trials_family": reg.trials(row["family"]), "trials_program": reg.program_trials(),
                  "rows_program": reg.program_count()})
        elif cmd == "write-finding":
            from strata.lab.robust import cost_stress, stability
            w = json.loads(Path(a.arg[0]).read_text())
            dev = reg.get(w["development_id"])
            st = stability(reg, dev["family"], dev["spec"])
            st.pop("detail", None)
            e = LB.evidence_from(reg, dev["family"], dev["id"], st)
            f = LB.build(reg, hypothesis=w["hypothesis"], mechanism=w.get("mechanism", ""), family=dev["family"], team=w.get("team", dev["team"]), evidence=e,
                         development_id=dev["id"], validation_id=w.get("validation_id"), holdout_id=w.get("holdout_id"),
                         sensitivity={"stability": st, "cost_stress": cost_stress(dev), **w.get("sensitivity", {})}, failure_modes=w.get("failure_modes", []),
                         reviewer_assessment=w.get("reviewer_assessment", ""), fid=w.get("id"))
            _out({"saved": LB.save(reg, f), "id": f.id, "class": f.classification, "reasons": f.classification_reasons, "class_is": LB.CLASS_IS,
                  "verdict_15": {k: f.evidence_15.get(k) for k in ("basis", "verdict", "reasons")}})
        elif cmd == "finding":
            _out(LB.load(reg, a.arg[0]))
        elif cmd == "findings":
            _out(LB.listing(reg))
        elif cmd == "rerun":
            from strata.lab.strategy import evaluate
            old = reg.get(a.arg[0])
            if old.get("asset") != "underlying":
                raise SystemExit("rerun covers intraday evaluations; an options plan is rerun with the plan engine (its result id is in the row)")
            if old["split"] == "holdout":
                raise SystemExit("a holdout evaluation is not run again: the protocol allows one per frozen candidate")
            d = data()
            t = time.perf_counter()
            new = evaluate(old["spec"], d, old["split"], registry=reg, team=a.team, family=old["family"], role=old.get("role", "research"), full=False, note=f"rerun of {old['id']}")
            keys = ("trades", "mean_bp", "mean_bp_2x", "mean_bp_4x", "mean_bp_optimistic", "excess_mean_bp", "win_rate")
            same = {k: (old["metrics"].get(k), new["metrics"].get(k)) for k in keys}
            import numpy as np
            v_old, v_new = np.asarray(reg.vector(old)), np.asarray(reg.vector(new["id"]))
            _out({"rerun_of": old["id"], "new_id": new["id"], "seconds": round(time.perf_counter() - t, 3), "same_data": old["data_fingerprint"] == new["data_fingerprint"],
                  "same_code": old["code"] == new["code"], "figures": same,
                  "vectors_identical": bool(v_old.shape == v_new.shape and np.array_equal(np.nan_to_num(v_old, nan=-9e9), np.nan_to_num(v_new, nan=-9e9))),
                  "figures_identical": all(x == y for x, y in same.values())})
        elif cmd == "verify":
            _out(reg.verify())
        else:
            ap.error(f"unknown command {cmd}")
    except P.ProtocolError as e:
        _out({"refused": str(e)})
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
