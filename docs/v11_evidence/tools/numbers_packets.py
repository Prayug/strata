"""Write the numerical comparers' batches, and mark by rule the turns that need no comparer.

    numbers_packets.py <run_root> <per_batch> [--allow-missing-reference]

The run's folder is resolved first. The reference set must be fixed: `_numbers/reference_fixed.json` must exist,
reference.json must have the sha256 recorded there, and every program reference.json names must be at
`reference_programs/<qid>.py` with the sha256 reference.json gives it. A set that is not fixed (turns still open, or
numbers_reconcile.py not yet run to the end) stops this program with "finish steps 2 to 4"; a set changed after it was
fixed stops it too.

Uses the blinded ids of the judging (`_judging/key_map.json` and the batches there): an id says nothing about the
configuration a turn came from (what the configuration showed can still give the kind of arrangement away, as it can to
a judge). The same question from two configurations never shares a batch, so a comparer cannot set two arrangements'
figures side by side. A turn with no reference is marked `no_reference` here; a turn on which the configuration
gave no answer at any stage is marked `no_answer` here; both go to `_numbers/numbers_by_rule.jsonl`. Every other turn
goes to a comparer with the author's intent, what the configuration answered, and the reference program's path relative
to `_numbers` (`reference_programs/<qid>.py`, as reference.json gives it). Also a turn answered in words (from memory,
or from rows read back from an earlier result), whose figures only a reader can find, goes to a comparer; the comparer
marks it `no_answer` itself when the words hold none. A stated limit: whether a stage could hold figures is decided by
its form alone (an answer card, a result a tool returned, a disposition of answered or replied, or lookups of earlier
results); a stage that only asked, declined or waited but states a figure in its words is marked `no_answer` here and
reaches no comparer.

Every packet of the judging is accounted for: a turn with no packet stops this program, and so does a turn whose question
is not in the references at all (every configuration ran the same questions, so that would be a mix-up; the message
gives a count, never a turn). --allow-missing-reference marks such turns `no_reference` instead: for rehearsals only, it
is refused when any configuration's export_meta.json says "sealed": true, and its use is printed and written in the meta
file. It also stops when comparers' batches, marks or the record of an earlier comparison are still in the folder (their
marks would be read together with the new ones): move them away first.

`_numbers/packets_meta.json` records the hash of the reference.json the batches were made from, the hash of every
batch file (`batches_sha256`, checked by numbers_inbox.py compare), whether --allow-missing-reference was used, and the
split of the turns marked by rule. Prints only: turns N - marked by rule N - to the comparers N in K batches."""
import hashlib
import json
import random
import sys
from pathlib import Path

if len(sys.argv) < 3 or [x for x in sys.argv[3:] if x != "--allow-missing-reference"]:
    sys.exit(__doc__)
root = Path(sys.argv[1]).resolve()
try:
    per = int(sys.argv[2])
except ValueError:
    per = 0
if per < 1:
    sys.exit("per_batch must be a whole number of at least 1.")
N, J = root / "_numbers", root / "_judging"
allow_missing = "--allow-missing-reference" in sys.argv
if allow_missing:
    sealed = []
    for f in sorted(root.glob("*/export_meta.json")):
        try:
            if json.loads(f.read_text()).get("sealed") is True:
                sealed.append(f.parent.name)
        except Exception:  # noqa: BLE001
            sys.exit(f"{f.parent.name}/export_meta.json does not parse: cannot tell whether the run is sealed.")
    if sealed:
        sys.exit("--allow-missing-reference is for rehearsals only, and this run is sealed.")


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


# ---------------------------------------------------------------- the reference set must be fixed, and as it was fixed
if not (N / "reference_fixed.json").exists():
    open_ = " (reference.partial.json is there: turns are still open)" if (N / "reference.partial.json").exists() else ""
    sys.exit(f"The reference set is not fixed: there is no _numbers/reference_fixed.json{open_}. Finish steps 2 to 4 "
             "(numbers_reconcile.py, the reconcilers, numbers_reconcile.py --apply) until it says the set is fixed.")
fixed = json.loads((N / "reference_fixed.json").read_text())
raw = (N / "reference.json").read_bytes() if (N / "reference.json").exists() else b""
if not raw or sha(raw) != fixed.get("reference_sha256"):
    sys.exit("reference.json does not have the sha256 recorded in reference_fixed.json: the reference set was changed after it was fixed.")
ref = json.loads(raw)
home = (N / "reference_programs").resolve()
bad = [q for q, r in ref.items() if r.get("program") and (
    r["program"] != f"reference_programs/{q}.py" or (N / r["program"]).resolve().parent != home
    or not (N / r["program"]).is_file() or sha((N / r["program"]).read_bytes()) != r.get("sha256"))]
if bad:
    sys.exit(f"{len(bad)} reference programs are not at reference_programs/<qid>.py with the sha256 reference.json gives them: "
             f"{' '.join(sorted(bad)[:20])}. The reference set was changed after it was fixed.")

earlier = sorted(f.name for pat in ("cmp_*.jsonl", "numbers_*.jsonl", "collect_compare.json") for f in N.glob(pat) if f.name != "numbers_by_rule.jsonl")
if earlier:
    sys.exit(f"{len(earlier)} files of an earlier comparison are in {N} (cmp_*.jsonl, numbers_*.jsonl, collect_compare.json): move them away first, "
             "or their marks would be read together with the new ones.")
key_map = json.loads((J / "key_map.json").read_text())
packets = {}
for f in sorted(J.glob("batch_A*.jsonl")):
    for x in f.read_text().splitlines():
        if x.strip():
            p = json.loads(x)
            packets[p["id"]] = p


def gave_figures(stage: dict) -> bool:
    """Could this stage hold figures? An answer card, a result a tool returned, or an answer in the assistant's own words
    (which may state figures it read back from an earlier result, or remembered): the same test for every arrangement."""
    if not isinstance(stage, dict):
        return False
    if any((a.get("headline") or a.get("numbers")) and not a.get("failed") for a in stage.get("answers") or [] if isinstance(a, dict)):
        return True
    if any(isinstance(r, dict) and (r.get("figures_by_strata") or r.get("headline_by_strata")) for r in stage.get("technical_record_of_what_was_computed") or []):
        return True
    return stage.get("disposition") in ("answered", "replied") or bool(stage.get("lookups_of_earlier_results"))


qids = {blind: "q" + hashlib.sha256(f"{m['key']}|v11-numbers".encode()).hexdigest()[:10] for blind, m in key_map.items()}
missing = sum(1 for q in qids.values() if q not in ref)
if missing and not allow_missing:
    sys.exit(f"{missing} turns of the judging have a question that is not in reference.json at all: the configurations did not run "
             "the questions the references were prepared for, or the references come from another set.")
no_packet = sum(1 for blind in key_map if blind not in packets)
if no_packet:
    sys.exit(f"{no_packet} turns of the judging have no packet in the batches: split again before the numbers are compared.")

by_rule, work = [], []
for blind, m in key_map.items():
    qid, p = qids[blind], packets[blind]
    absent = qid not in ref
    r = ref.get(qid) or {"program": None, "why": "no reference was made for this turn"}
    stages = [p.get("stage_1_what_happened")] + list(p.get("after_each_reply") or [])
    if not any(gave_figures(s) for s in stages):
        by_rule.append({"id": blind, "numbers": "no_answer", "note": "the configuration gave no figures at any stage"})
    elif not r["program"]:
        by_rule.append({"id": blind, "numbers": "no_reference", "note": (r.get("why") or "")[:300], **({"reference_missing": True} if absent else {})})
    else:
        work.append({"_question": qid, "id": blind, "author_intent": (p.get("author") or {}).get("intent"), "also_fine": (p.get("author") or {}).get("also_fine"),
                     "user_message": p.get("user_message"), "what_the_configuration_did": {"first": p.get("stage_1_what_happened"), "user_replies": p.get("simulated_user_replies"),
                                                                                             "after_each_reply": p.get("after_each_reply")},
                     "reference_program": r["program"]})
(N / "numbers_by_rule.jsonl").write_text("\n".join(json.dumps(x) for x in by_rule) + ("\n" if by_rule else ""))
random.Random(31).shuffle(work)
batches: list[dict] = []
for w in work:  # the same question from two configurations never shares a batch (the judges' batches follow the same rule)
    q = w.pop("_question")
    home_b = next((b for b in batches if q not in b["questions"] and len(b["rows"]) < per), None)
    if home_b is None:
        home_b = {"questions": set(), "rows": []}
        batches.append(home_b)
    home_b["questions"].add(q)
    home_b["rows"].append(w)
n = len(batches)
hashes = {}
for i, b in enumerate(batches, 1):
    text = "\n".join(json.dumps(x, default=str) for x in b["rows"]) + "\n"
    (N / f"cmp_{i:02d}.jsonl").write_text(text)
    hashes[f"cmp_{i:02d}"] = sha(text.encode())
missing_ref = sum(1 for x in by_rule if x.get("reference_missing"))
(N / "packets_meta.json").write_text(json.dumps({"reference_sha256": sha(raw), "allow_missing_reference": allow_missing,
                                                 "turns_marked_no_reference_for_a_missing_reference": missing_ref, "turns": len(key_map), "marked_by_rule": len(by_rule),
                                                 "marked_by_rule_as": {k: sum(1 for x in by_rule if x["numbers"] == k) for k in ("no_answer", "no_reference")},
                                                 "to_the_comparers": len(work), "batches": n, "per_batch": per, "batches_sha256": hashes}, indent=1) + "\n")
if allow_missing:
    print(f"--allow-missing-reference was given (rehearsals only): {missing_ref} turns are marked no_reference because their question is "
          "missing from the references; the tally refuses these marks unless --rehearsal")
print("turns", len(key_map), "- marked by rule", len(by_rule), "- to the comparers", len(work), "in", n, "batches")
