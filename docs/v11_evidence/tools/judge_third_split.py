"""Write the third judge's batches: the turns on which the first two judges differ, split by the same rule as the first
split, without printing their content.

    judge_third_split.py <run_root> <per_batch> [--max-bytes N]

Two judgments differ when their `verdict`, `after_reply` or `in_scope` differ: the same test as the tally's, with the
same reading of `after_reply` (decision D3a: "none" only when it is absent, null or ""; any other value is read as it
is). A line of a `verdicts_A*`/`verdicts_B*.jsonl` whose `verdict`, `after_reply` or `in_scope` is not among the values
the judges' instructions allow (an `after_reply` of false, 0, a list, an object or an unknown word, for instance) was not
taken by `judge_inbox.py collect`: the split refuses, naming the files and lines (never the value), and writes nothing;
such a line is never read as "none". A conversation of one configuration stays in one batch, and the same conversation
from two configurations never shares a batch, so the third judge cannot set two arrangements side by side either. The
third judge is given the turn exactly as the first two were, not their verdicts; `judge_inbox.py make ... C` puts each
batch in a folder named by a random token, of the same form as the first two judges' folders, under an inbox root whose
own name is ten hex characters too (make refuses any other name), and the judges' prompt is the same for every letter.
What could still tell a third judge that it is the third: the rubric every judge reads says that a third judge decides
where two differ, so a judge that guessed it was the third would know every turn in front of it was disputed; the
folders above the inbox root are the operator's and appear in the path a judge is given (they must not name a letter, a
judge or a round); a third judge's batches may be smaller than the first two judges'; and a judge that walks above its
inbox root against its instructions can find the first two letters' roots, with the same turns in them (each letter's
root lies under a parent folder of its own, so one level up shows nothing else; the audit finds such a walk afterwards).

Writes `_judging/third_meta.json` = {"differ": n, "batches": k}, also when k is 0 (then no third judging is needed, and
`judge_inbox.py make/collect ... C` say so and exit 0). Refuses: a turn that has not been judged twice (finish the first
two judgings first), a line whose value the instructions do not allow (above), and a second third split once the third
judging has begun (`_judging/inbox_C.json`, a `verdicts_C*.jsonl` or a `collect_C.json` exists, or anything of an
earlier attempt is left in `_judging/rejected/C*` or `_judging/originals/C*`: it says to move those away together with
the C folders). Batches of an earlier
third split are removed before the new ones are written. Prints the number of turns judged twice, of turns that differ
and of batches, and the batches' sizes: not which configurations the turns came from, since no figure of any
configuration is to be seen before the tally."""
import json
import random
import sys
from pathlib import Path

USAGE = "judge_third_split.py <run_root> <per_batch> [--max-bytes N]"
VERDICTS = ("R", "C", "B", "A", "U", "D", "D+", "X", "G", "P", "W", "S", "E")
AFTER = ("R2", "S", "P", "X", "E", "none")
argv, pos, max_bytes, i = sys.argv[1:], [], None, 0
while i < len(argv):
    if argv[i] == "--max-bytes":
        if i + 1 >= len(argv) or not argv[i + 1].isdigit() or int(argv[i + 1]) <= 0:
            sys.exit("--max-bytes takes a whole number of bytes greater than 0.\n" + USAGE)
        max_bytes = int(argv[i + 1])
        i += 2
        continue
    if argv[i].startswith("--"):
        sys.exit(f"Unknown option {argv[i]}.\n" + USAGE)
    pos.append(argv[i])
    i += 1
if len(pos) != 2 or not pos[1].isdigit() or int(pos[1]) <= 0:
    sys.exit(USAGE)
root, per = Path(pos[0]).resolve(), int(pos[1])
J = root / "_judging"
if not (J / "key_map.json").exists():
    sys.exit(f"No key_map.json in {J}: run judge_split.py first.")
key_map = json.loads((J / "key_map.json").read_text())
begun = sorted(str(p.relative_to(J)) for pat in ("inbox_C.json", "verdicts_C*.jsonl", "collect_C.json", "rejected/C*", "originals/C*") for p in J.glob(pat))
if begun:
    sys.exit(f"The third judging has begun ({', '.join(begun[:4])}{' ...' if len(begun) > 4 else ''} in {J}): a new third split would put new batches under the names of the folders "
             "already made. Move those files and the C folders away first, together with _judging/rejected/C* and _judging/originals/C* of the earlier attempt.")


def after(x: dict):
    """D3a: after_reply is "none" only when it is absent, null or ""; any other value is read as it is."""
    a = x.get("after_reply")
    return "none" if a is None or a == "" else a


not_allowed = []


def lines(pattern: str) -> dict:
    out = {}
    for f in sorted(J.glob(pattern)):
        for n, x in enumerate(f.read_text().splitlines(), 1):
            x = x.strip()
            if not x.startswith("{"):
                continue
            try:
                v = json.loads(x)
            except (ValueError, RecursionError):
                continue
            if isinstance(v, dict) and isinstance(v.get("id"), str) and v["id"] in key_map:
                a = after(v)
                if v.get("verdict") not in VERDICTS or not (isinstance(a, str) and a in AFTER) or not isinstance(v.get("in_scope"), bool):
                    not_allowed.append(f"{f.name} line {n}")
                out[v["id"]] = v
    return out


A, B = lines("verdicts_A*.jsonl"), lines("verdicts_B*.jsonl")
if not_allowed:
    sys.exit(f"{len(not_allowed)} verdict lines hold a verdict, after_reply or in_scope that the judges' instructions do not allow ({', '.join(not_allowed[:6])}"
             f"{' ...' if len(not_allowed) > 6 else ''}): judge_inbox.py collect does not take such a file, so these are not the files it took. Nothing was written.")
missing = [k for k in key_map if k not in A or k not in B]
if missing:
    sys.exit(f"{len(missing)} turns have not been judged twice: finish the first two judgings before the third is split.")
sig = lambda x: (x.get("verdict"), after(x), x.get("in_scope"))  # noqa: E731
differ = [k for k in key_map if sig(A[k]) != sig(B[k])]
packets = {}
for f in sorted(J.glob("batch_A*.jsonl")):
    for x in f.read_text().splitlines():
        if x.strip():
            p = json.loads(x)
            packets[p["id"]] = p
lost = [k for k in differ if k not in packets]
if lost:
    sys.exit(f"{len(lost)} turns to be judged a third time have no packet in the first split's batches.")
groups: dict = {}
for k in differ:
    cfg, item = key_map[k]["config"], key_map[k]["key"].split("#")[0]
    groups.setdefault((cfg, item), []).append(packets[k])
for old in J.glob("batch_C*.jsonl"):
    old.unlink()
gs = list(groups.items())
random.Random(13).shuffle(gs)
batches: list[dict] = []
for (cfg, item), rs in gs:
    size = sum(len(json.dumps(x, default=str)) + 1 for x in rs)
    home = next((b for b in batches if item not in b["items"] and len(b["rows"]) + len(rs) <= per and (max_bytes is None or b["bytes"] + size <= max_bytes)), None)
    if home is None:
        home = {"items": set(), "rows": [], "bytes": 0}
        batches.append(home)
    home["items"].add(item)
    home["rows"] += rs
    home["bytes"] += size
for n, b in enumerate(batches, 1):
    (J / f"batch_C{n:02d}.jsonl").write_text("\n".join(json.dumps(x, default=str) for x in b["rows"]) + "\n")
(J / "third_meta.json").write_text(json.dumps({"differ": len(differ), "batches": len(batches)}, indent=1) + "\n")
print("turns judged twice", len(key_map), "- the two judges differ on", len(differ), "- third judge:", len(batches), "batches,", [len(b["rows"]) for b in batches])
if not batches:
    print("no third judging is needed (third_meta.json says 0 batches): judge_inbox.py make/collect ... C will say so and exit 0")
