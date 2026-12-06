"""Write the reference calculators' batches: every turn of the question set once, with no assistant's reply in it.

    numbers_prepare.py <run_root> <per_batch> <config> [--only-items N]

(--only-items is for rehearsals: the first N conversations in order of their keys.)

Reads `<run_root>/<config>/judge_packets.jsonl` only for the questions (every configuration ran the same ones) and keeps,
for each turn, the conversation so far (the user's words and the author's intent of each earlier turn, never a reply),
the message and the author's fields. Each turn gets an id that
depends on the question alone. A turn whose author expected a refusal has no reference by the instructions
(reference_instructions.md: "the author expected an answer") and is marked so here. Two different splits are written, A
and B, for the two calculators of a turn. Prints counts only."""
import hashlib
import json
import random
import sys
from pathlib import Path

root, per, cfg = Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
out = root / "_numbers"
out.mkdir(exist_ok=True)
rows = [json.loads(x) for x in (root / cfg / "judge_packets.jsonl").read_text().splitlines() if x.strip()]
only = next((int(sys.argv[i + 1]) for i, x in enumerate(sys.argv) if x == "--only-items"), None)
if only is not None:
    keep = set(sorted({r["key"].split("#")[0] for r in rows})[:only])
    rows = [r for r in rows if r["key"].split("#")[0] in keep]
key_map, turns, none = {}, [], {}
intents = {r["key"]: (r.get("author") or {}).get("intent") for r in rows}
for r in rows:
    qid = "q" + hashlib.sha256(f"{r['key']}|v11-numbers".encode()).hexdigest()[:10]
    key_map[qid] = r["key"]
    au = r.get("author") or {}
    if au.get("expected") == "decline":
        none[qid] = "the author expected a refusal: there is no figure to compare"
        continue
    # the earlier turns as the user's words and their author's intent only: what a configuration replied is never shown
    item, n = r["key"].split("#")[0], int(r["key"].split("#")[1])
    before = [{"user": c.get("user"), "author_intent": intents.get(f"{item}#{i}")} for i, c in enumerate(r.get("conversation_so_far") or [], 1) if i < n]
    turns.append({"id": qid, "conversation_so_far": before, "user_message": r.get("user_message"),
                  "author": {k: au.get(k) for k in ("intent", "expected", "if_asked", "also_fine", "complexity")}})
(out / "ref_key_map.json").write_text(json.dumps(key_map, indent=1))
(out / "no_reference.json").write_text(json.dumps(none, indent=1))
by_item: dict = {}
for t in turns:
    by_item.setdefault(key_map[t["id"]].split("#")[0], []).append(t)  # the turns of one conversation stay together
for name, seed in (("A", 21), ("B", 22)):
    items = list(by_item.values())
    random.Random(seed).shuffle(items)
    batches: list[list] = [[]]
    for its in items:
        if batches[-1] and len(batches[-1]) + len(its) > per:
            batches.append([])
        batches[-1] += its
    for i, b in enumerate(batches, 1):
        (out / f"ref_{name}{i:02d}.jsonl").write_text("\n".join(json.dumps(x) for x in b) + "\n")
    (out / f"calc_{name}").mkdir(exist_ok=True)
    print(name, len(batches), "batches,", [len(b) for b in batches])
print("turns", len(rows), "- to the calculators", len(turns), "- no reference by the author's own expectation", len(none))
