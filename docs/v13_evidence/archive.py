"""Copy tonight's evidence from the scratch space into docs/v13_evidence (text only, paths anonymised, credentials refused)."""
import fnmatch, json, os, re, sys
from pathlib import Path

S = Path("<scratch>")
REPO = "<repo>"
OUT = Path(REPO) / "docs/v13_evidence"
MAXB = 400 * 1024
TEXT = {".md", ".json", ".py", ".csv", ".log", ".txt", ".out", ".err", ".sh", ".mjs", ".cjs", ".mts"}
CRED = [re.compile(p) for p in (r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", r"sk-ant-[A-Za-z0-9_-]{10,}", r"sk-[A-Za-z0-9]{20,}",
        r"AKIA[0-9A-Z]{16}", r"gh[pousr]_[A-Za-z0-9]{20,}", r"-----BEGIN [A-Z ]*PRIVATE KEY", r"xox[abp]-[A-Za-z0-9-]{10,}",
        r"(?i)(api[_-]?key|secret|password|token)\s*[:=]\s*['\"][^'\"\s]{12,}['\"]")]
log = {"copied": [], "too_big": [], "credential": [], "skipped_pattern": []}


def anon(t: str) -> str:
    t = t.replace(REPO, "<repo>").replace(str(S), "<scratch>")
    return re.sub(r"/Users/[^/\s\"'`]+/", "~/", t)


def put(src: Path, dest_rel: str):
    if src.suffix not in TEXT or not src.is_file():
        return
    size = src.stat().st_size
    if size > MAXB:
        log["too_big"].append([str(src.relative_to(S)), size]); return
    t = src.read_text(errors="replace")
    hits = sorted({m.group(0)[:60] for p in CRED for m in p.finditer(t)})
    if hits:
        log["credential"].append([str(src.relative_to(S)), hits]); return
    d = OUT / dest_rel
    d.parent.mkdir(parents=True, exist_ok=True)
    d.write_text(anon(t))
    log["copied"].append([dest_rel, d.stat().st_size])


def tree(src: Path, dest: str, skip=(), depth=1):
    for f in sorted(src.rglob("*") if depth > 1 else src.iterdir()):
        rel = f.relative_to(src)
        if not f.is_file() or len(rel.parts) > depth or any(p.startswith(("tmp", "_numba", "__pycache__", ".")) for p in rel.parts):
            continue
        if any(fnmatch.fnmatch(f.name, g) for g in skip):
            if f.suffix in TEXT:
                log["skipped_pattern"].append([str(f.relative_to(S)), f.stat().st_size])
            continue
        put(f, f"{dest}/{rel}")


F = S / "findings"
tree(F / "recompute-studies", "recalculation/studies", skip=("strata_*.json", "rec_*.json", "mine_*.json"))
tree(F / "recompute-backtests", "recalculation/backtests", skip=("strata_*.json", "mine_*.json", "ref_*.json"))
put(F / "_all_findings.json", "audit/first_audit_all_findings.json")
for n in ("macos-app", "frontend", "recompute-studies", "recompute-backtests", "saved-results"):
    put(F / n / "FINDINGS.json", f"audit/second_audit/{n}.FINDINGS.json")
put(S / "review/_review_result.json", "audit/review/_review_result.json")
for n in ("engine", "futures", "lab-account", "statistics"):
    put(S / "review" / n / "REVIEW.md", f"audit/review/{n}.REVIEW.md")
tree(S / "review/engine", "audit/review/engine_reproductions", skip=("REVIEW.md",))
tree(S / "review/lab-account", "audit/review/lab-account_reproductions", skip=("REVIEW.md",))
tree(S / "review/futures", "audit/review/futures_reproductions", skip=("REVIEW.md", "env.sh"))
for f in sorted((S / "fixes").glob("*.md")):
    put(f, f"corrections/{f.name}")
tree(S / "fixes/w3fxengine", "corrections/w3fxengine_ladder_hole_scan", depth=2)
tree(S / "review/statistics", "statistics/review_and_fix3", skip=("REVIEW.md",))
tree(S / "work/fx3", "statistics/fix3_library_scan")
tree(F / "statistics", "statistics/first_audit_statistics", skip=("run.sh",))
P = S / "perf"
for g in ("PROFILE.md", "table.md", "measure*.log", "cmp*.log", "bench.log", "measure*.py", "diff.py", "report.py", "w2_table.py",
          "run_bench.py", "rd_bench.py", "chain_eq.py", "sort_chk.py", "prof1.py", "*_tottime.txt", "raw*.json", "bench_run.json"):
    for f in sorted(P.glob(g)):
        put(f, f"performance/{f.name}")
U = S / "users_r1"
put(U / "TRIAGE.md", "users/TRIAGE.md"); put(U / "ALL_ISSUES.md", "users/ALL_ISSUES.md")
for f in sorted(U.glob("*/notes.md")):
    put(f, f"users/personas/{f.parent.name}.notes.md")
tree(S / "verify_r1", "users/verification")
(S / "archivist/log.json").write_text(json.dumps(log, indent=1))
tot = sum(s for _, s in log["copied"])
print(len(log["copied"]), "files", tot, "bytes;", len(log["too_big"]), "too big;", len(log["credential"]), "credential;",
      len(log["skipped_pattern"]), "skipped by pattern")
