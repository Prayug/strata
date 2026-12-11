"""Copy tonight's evidence from the scratch space into docs/v13_evidence (text only, paths anonymised, credentials refused)."""
import fnmatch, json, os, re, sys
from pathlib import Path

# The scratch folder is given at run time (argument or STRATA_V13_SCRATCH) so that no machine path is written into this file;
# the repository is the folder two levels above this script.
S = Path(sys.argv[1] if len(sys.argv) > 1 else os.environ.get("STRATA_V13_SCRATCH", "<scratch>")).resolve()
REPO = str(Path(__file__).resolve().parents[2])
OUT = Path(REPO) / "docs/v13_evidence"
MAXB = 400 * 1024
TEXT = {".md", ".json", ".py", ".csv", ".log", ".txt", ".out", ".err", ".sh", ".mjs", ".cjs", ".mts"}
CRED = [re.compile(p) for p in (r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", r"sk-ant-[A-Za-z0-9_-]{10,}", r"sk-[A-Za-z0-9]{20,}",
        r"AKIA[0-9A-Z]{16}", r"gh[pousr]_[A-Za-z0-9]{20,}", r"-----BEGIN [A-Z ]*PRIVATE KEY", r"xox[abp]-[A-Za-z0-9-]{10,}",
        r"(?i)(api[_-]?key|secret|password|token)\s*[:=]\s*['\"][^'\"\s]{12,}['\"]")]
log = {"copied": [], "too_big": [], "credential": [], "skipped_pattern": []}


def anon(t: str) -> str:
    t = t.replace(REPO, "<repo>").replace(str(S), "<scratch>")
    if str(S).startswith("/private/"):  # macOS: /tmp is /private/tmp, and texts use both spellings
        t = t.replace(str(S)[len("/private"):], "<scratch>")
    t = re.sub(r"/Users/[^/\s\"'`]+/", "~/", t)
    # a test runner's temporary folder names the account ("pytest-of-<name>") under the machine's own temporary root
    t = re.sub(r"pytest-of-[A-Za-z0-9._-]+", "pytest-of-<user>", t)
    return re.sub(r"/(?:private/)?var/folders/[^/\s]+/[^/\s]+/", "<tmp>/", t)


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
# Added at 09:00-09:20 (second documentation pass): the second review, the held-out users' round, the last fix passes (their
# accounts are already copied by the fixes/*.md line above), the speed change that landed, and the live test of the assistant.
put(S / "review2/_result.json", "audit/review2/_result.json")
put(S / "review2/SUMMARY.txt", "audit/review2/SUMMARY.txt")
put(S / "review2/LEAD.md", "audit/review2/LEAD.md")
for n in ("engine2", "results", "surface"):
    put(S / "review2" / n / "REVIEW.md", f"audit/review2/{n}.REVIEW.md")
    tree(S / "review2" / n, f"audit/review2/{n}_reproductions", skip=("REVIEW.md", "*.log", "env.sh"))
for f in sorted((S / "fixes").glob("_wave7*_result.json")):
    put(f, f"corrections/{f.name}")
U2 = S / "users_r2"
put(U2 / "TRIAGE.md", "users/round2/TRIAGE.md"); put(U2 / "LEAD.md", "users/round2/LEAD.md")
for f in sorted(U2.glob("*/notes.md")):
    put(f, f"users/round2/personas/{f.parent.name}.notes.md")
P2 = S / "perf2"
for g in ("STAGE_A.md", "STAGE_B.md", "timing_batch100.log", "cmp_*.log", "mutations*.log", "diff2.py", "chain_eq2.py", "mutate.py",
          "expand_bench.py", "fta_bench.py"):
    for f in sorted(P2.glob(g)):
        put(f, f"performance/stage2/{f.name}")
for f in sorted((S / "bridge").glob("*.json")):
    put(f, f"bridge/conversations/{f.name}")
put(S / "bridge_turn.py", "bridge/bridge_turn.py")
# The live test's entry in the lead's log (the rest of the log is working notes and is not copied)
orch = S / "ORCHESTRATION.md"
if orch.is_file():
    lines = orch.read_text(errors="replace").splitlines()
    start = next((i for i, l in enumerate(lines) if "LIVE-BRIDGE TEST DONE" in l), None)
    if start is not None:
        end = next((j for j in range(start + 1, len(lines)) if lines[j].startswith(("## ", "- 07:47"))), len(lines))
        entry = "\n".join(lines[start:end]) + "\n"
        tmp = S / "archivist/LIVE_TEST.md"
        tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text("# Live test of the assistant (the lead's log entry of 07:46 PST, 2026-12-11, copied as written)\n\n" + entry)
        put(tmp, "bridge/LIVE_TEST.md")
# the final checks (11 Dec, 09:07-11:00 PST): their logs, the final walk's notes and structured answers, the lead's own check
for n in ("suite_0908.log", "e2e-w8-final.log", "lifecycle_final.log", "suite_final2.log", "suite_final3.log", "e2e-w9f-run2.log",
          "lifecycle_final2.log", "final_check.json", "final_check.py", "final_check2.py"):
    put(S / n, f"final/{n}")
put(S / "perf/trace_load.mjs", "performance/trace_load.mjs")
for f in sorted((S / "final_walk").glob("*/notes.md")):
    put(f, f"final/walk/{f.parent.name}.notes.md")
put(S / "final_walk/stored/sweep.csv", "final/walk/stored.sweep.csv")
put(S / "final_walk/LEAD.md", "final/walk/LEAD.md")
put(S / "final_walk/_result.json", "final/walk/_result.json")
# the independent re-check of the last fix pass (11 Dec, 10:48-11:01 PST): three verifiers' notes and structured answers
put(S / "recheck/_result.json", "final/recheck/_result.json")
for f in sorted((S / "recheck").glob("*/notes.md")):
    put(f, f"final/recheck/{f.parent.name}.notes.md")
# the whole browser-suite runs of the futures form (158 passed) and of the re-check's corrections (164 passed)
put(S / "fform/e2e-full.log", "final/e2e-futures-form.log")
put(S / "e2e-w11-2.log", "final/e2e-w11-2.log")
# the last check at noon (11:54-12:02): two verifiers' structured answers and notes, and the whole browser-suite run that followed
put(S / "recheck2/_result.json", "final/recheck2/_result.json")
for f in sorted((S / "recheck2").glob("*/notes.md")):
    put(f, f"final/recheck2/{f.parent.name}.notes.md")
put(S / "e2e-w11-3.log", "final/e2e-last.log")
(S / "archivist/log.json").write_text(json.dumps(log, indent=1))
tot = sum(s for _, s in log["copied"])
print(len(log["copied"]), "files", tot, "bytes;", len(log["too_big"]), "too big;", len(log["credential"]), "credential;",
      len(log["skipped_pattern"]), "skipped by pattern")
