"""Write the record of what changed after the evaluation.

  make_diff.py <frozen backend/strata> <tree snapshot before the first change> <repository> <output folder>

backend/strata is compared with the frozen copy the evaluation ran on. Every other file of the repository that was
modified after the tally (2026-12-05 23:10:44 local time) is compared with the snapshot of the tree taken before the
first change; a file the snapshot does not hold is new. Large data fixtures are listed by name and hash, not printed.
The report itself (docs/V11_REPORT.md and its appendix) is left out: it describes the changes and is not one of them."""
import difflib, hashlib, os, sys, time

frozen, snap, repo, out = sys.argv[1:5]
TALLY = time.mktime((2026, 12, 5, 23, 10, 44, 0, 0, -1))
SKIP_DIRS = {".git", "node_modules", ".venv", "__pycache__", ".hypothesis", ".pytest_cache", "dist", "test-results", "playwright-report", "data_market"}
SKIP_TOP = {"data", "backups"}
BY_NAME = {"backend/tests/data/v10_audit_plans.jsonl"}
REPORT = {"docs/V11_REPORT.md", "docs/V11_REPORT_APPENDIX.md"}


def lines(p):
    with open(p, encoding="utf-8", errors="replace") as f:
        return f.read().splitlines(keepends=True)


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def walk(root):
    for d, ds, fs in os.walk(root):
        ds[:] = sorted(x for x in ds if x not in SKIP_DIRS)
        for f in sorted(fs):
            if f.endswith(".pyc") or f == ".DS_Store":
                continue
            yield os.path.relpath(os.path.join(d, f), root)


chunks, table = [], []


def add(rel, old, new):
    a = lines(old) if old and os.path.isfile(old) else []
    b = lines(new) if new and os.path.isfile(new) else []
    if a == b:
        return
    d = list(difflib.unified_diff(a, b, "a/" + rel if a else "/dev/null", "b/" + rel if b else "/dev/null", n=3))
    plus = sum(1 for x in d if x.startswith("+") and not x.startswith("+++"))
    minus = sum(1 for x in d if x.startswith("-") and not x.startswith("---"))
    table.append((rel, "new" if not a else "removed" if not b else "changed", plus, minus))
    chunks.append("".join(x if x.endswith("\n") else x + "\n\\ No newline at end of file\n" for x in d))


# 1. the evaluated code
now = os.path.join(repo, "backend", "strata")
names = sorted(set(walk(frozen)) | set(walk(now)))
for n in names:
    add("backend/strata/" + n, os.path.join(frozen, n), os.path.join(now, n))

# 2. everything else that was modified after the tally
listed = []
for rel in walk(repo):
    top = rel.split(os.sep)[0]
    if top in SKIP_TOP or rel.startswith("backend/strata/") or rel.startswith("docs/v11_evidence/") or rel in REPORT:
        continue
    p = os.path.join(repo, rel)
    if os.path.getmtime(p) <= TALLY:
        continue
    if rel in BY_NAME:
        listed.append((rel, os.path.getsize(p), sum(1 for _ in open(p, "rb")), sha(p)))
        continue
    add(rel, os.path.join(snap, rel), p)

os.makedirs(out, exist_ok=True)
with open(os.path.join(out, "changes.diff"), "w", encoding="utf-8") as f:
    f.write("".join(chunks))
with open(os.path.join(out, "changed_files.md"), "w", encoding="utf-8") as f:
    f.write("| file | | lines added | lines removed |\n| --- | --- | --- | --- |\n")
    for rel, kind, plus, minus in table:
        f.write(f"| `{rel}` | {kind} | {plus} | {minus} |\n")
    for rel, size, n, h in listed:
        f.write(f"| `{rel}` | new, a data fixture: listed, not printed in changes.diff ({size:,} bytes, {n:,} lines, sha256 {h}) | | |\n")
    f.write(f"\n{len(table)} files in changes.diff: {sum(1 for t in table if t[1] == 'changed')} changed, {sum(1 for t in table if t[1] == 'new')} new, "
            f"{sum(1 for t in table if t[1] == 'removed')} removed; {sum(t[2] for t in table):,} lines added and {sum(t[3] for t in table):,} removed. "
            f"Of them {sum(1 for t in table if t[0].startswith('backend/strata/'))} are files of the evaluated code (`backend/strata`).\n")
print(open(os.path.join(out, "changed_files.md"), encoding="utf-8").read())
