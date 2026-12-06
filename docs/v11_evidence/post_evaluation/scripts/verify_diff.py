"""verify_diff.py <changes.diff> <current tree> <frozen backend/strata> <pre-fix snapshot> <sha256 list> <scratch>

Copies the current tree's backend/strata and every other file the diff names into <scratch>, applies the diff in reverse there,
and compares the result with the frozen copy (backend/strata, by the list of 170 hashes) and with the snapshot (everything else)."""
import hashlib, os, re, shutil, subprocess, sys

diff, cur, frozen, snap, shalist, scratch = sys.argv[1:7]
if os.path.exists(scratch):
    shutil.rmtree(scratch)
os.makedirs(scratch)
text = open(diff, encoding="utf-8").read()
olds = re.findall(r"^--- (\S+)$", text, flags=re.M)
news = re.findall(r"^\+\+\+ (\S+)$", text, flags=re.M)
assert len(olds) == len(news), (len(olds), len(news))
pairs = list(zip(olds, news))
paths, born = [], []
for o, n in pairs:
    assert n.startswith("b/"), n
    rel = n[2:]
    paths.append(rel)
    if o == "/dev/null":
        born.append(rel)
# the whole of the current backend/strata, without caches
for root, dirs, files in os.walk(os.path.join(cur, "backend/strata")):
    dirs[:] = [d for d in dirs if d != "__pycache__"]
    for f in files:
        if f.endswith(".pyc"):
            continue
        src = os.path.join(root, f)
        rel = os.path.relpath(src, cur)
        dst = os.path.join(scratch, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(src, dst)
for rel in paths:
    src, dst = os.path.join(cur, rel), os.path.join(scratch, rel)
    if not os.path.exists(dst):
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(src, dst)
r = subprocess.run(["patch", "-R", "-p1", "-s", "-E", "-i", diff], cwd=scratch, capture_output=True, text=True)
print("patch -R exit", r.returncode, (r.stdout + r.stderr).strip()[:400])


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


ok = bad = 0
for line in open(shalist, encoding="utf-8"):
    h, rel = line.split(None, 1)
    rel = rel.strip()
    p = os.path.join(scratch, rel)
    if os.path.exists(p) and sha(p) == h:
        ok += 1
    else:
        bad += 1
        print("  differs from the frozen list:", rel)
print(f"frozen list: {ok} OK, {bad} not")
# files of backend/strata in the scratch tree that the frozen list does not name
listed = {l.split(None, 1)[1].strip() for l in open(shalist, encoding="utf-8")}
extra = []
for root, dirs, files in os.walk(os.path.join(scratch, "backend/strata")):
    for f in files:
        rel = os.path.relpath(os.path.join(root, f), scratch)
        if rel not in listed:
            extra.append(rel)
print("files under backend/strata after the reverse that the frozen list does not name:", extra)
same = diff_n = 0
for rel in paths:
    if rel.startswith("backend/strata/"):
        continue
    p, q = os.path.join(scratch, rel), os.path.join(snap, rel)
    if rel in born:
        gone = (not os.path.exists(p)) or os.path.getsize(p) == 0
        was_absent = not os.path.exists(q)
        if gone and was_absent:
            same += 1
        else:
            diff_n += 1
            print("  a new file is not gone after the reverse, or was in the snapshot:", rel, gone, was_absent)
        continue
    if os.path.exists(p) and os.path.exists(q) and sha(p) == sha(q):
        same += 1
    else:
        diff_n += 1
        print("  differs from the snapshot:", rel, os.path.exists(p), os.path.exists(q))
print(f"files outside backend/strata: {same} as in the snapshot (or new and gone), {diff_n} not; {len(paths)} files in the diff, {len(born)} new")
