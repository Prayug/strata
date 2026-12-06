"""Split every configuration's judge packets into blinded batches (files), without printing their content.

    judge_split.py <run_root> <per_batch> <config> [<config> ...] [--max-bytes N] [--allow-unfinished] [--allow-different-questions]

Each packet gets an id that says nothing about the configuration that produced it; the mapping stays in
`<run_root>/_judging/key_map.json`, which the judges are never given. A conversation of one configuration stays in one
batch; the same conversation from two configurations never shares a batch, so no judge can set two arrangements side by
side. Two different splits (A and B) are made, so that the two judges of a turn see it in different company. A turn the
run tool marked as cut off (the program was stopped in the middle of its conversation) is not given to the judges: it is
listed in `_judging/not_scored.json` and counted apart in the tally. A batch holds at most <per_batch> turns and, with
--max-bytes, at most that many bytes of packets (a conversation larger than either limit gets a batch to itself), so that
no judge is handed far more to read than another.

The judges are never given this folder: `judge_inbox.py` copies each batch, alone, into a folder of its own elsewhere.

Every check below is made before anything is removed or written. The split refuses:
- an empty list of configurations, a configuration named twice (`f-x` and `f-x/` are one name), a name that is not a
  folder directly inside the run's folder or is one of its scoring folders (`_judging`, `_numbers`), and a folder of the run's folder that has an `export_meta.json` but is not
  named (its turns would never be judged);
- a configuration without `export_meta.json`; exports made on different code;
- a configuration whose run is not finished (some conversation still waits for the assistant or for the simulated user:
  its turns would reach the judges as "not reached" and be scored as errors), unless --allow-unfinished;
- configurations that do not all have the same set of turn keys (the turns cut off included), and, when
  `_numbers/ref_key_map.json` exists, a set of turn keys that is not the reference calculators' set (every
  configuration ran the same questions, so that the figures set side by side are over the same questions), unless
  --allow-different-questions;
- a key given twice in one configuration, and two packets that get the same blinded id (the ids are 40 bits);
- packets that do not all have the same fields (the packet, the earlier turns of the conversation, the stages, the
  answers, and the technical-record entries that are plans);
- a second split once the judging has begun: when `_judging` holds an `inbox_*.json` (folders have been made for
  judges), a `verdicts_*.jsonl`, a `collect_*.json`, or anything in `rejected/` or `originals/`. Move that folder away
  first.
--allow-unfinished and --allow-different-questions are for rehearsals: either is refused when any configuration's
`export_meta.json` in the run's folder says `"sealed": true`, and when one is used the output says so and
`split_meta.json` records it. Batches of an earlier split (every letter) and an earlier `third_meta.json` are removed
before the new ones are written.

The limit of the blinding. The check of the fields does NOT cover a technical-record entry that is not a plan (the
settings handed to a calculation by the arrangements that do not write plans), the lookups of earlier results, and what
is nested inside an answer, and it does not look at which fields are filled. A judge can therefore tell three groups
apart by the form of what they show: the outside assistant (it fills only its own words, the technical record and the
lookups); the in-application arrangement that writes plans (it fills the reading shown, the answers and the go-ahead
button, with a plan as its technical record); and the two arrangements that hand settings to the calculation (their
technical record is settings, not a plan), which cannot be told from each other by form. Some application messages
(an `error`, a `question_or_message_shown`) also say that the turn came from an application with a selectable model
(the model's name itself is replaced by MODEL), which points to the in-application arrangements. So a judge may know
which arrangement, or which of two, is in front of it. The judges are told to judge the turn and not the arrangement;
the report states this limit as it is here.

`_judging/split_meta.json` records what the split was made from (the hash of each configuration's packets and measures,
the limits, whether --allow-unfinished and --allow-different-questions were used, and the configurations' unfinished
conversations); the tally checks the packets against it. Prints the number of batches of each letter and their sizes,
and totals: never anything of a turn and no count by configuration."""
import hashlib
import json
import random
import sys
from pathlib import Path

USAGE = "judge_split.py <run_root> <per_batch> <config> [<config> ...] [--max-bytes N] [--allow-unfinished] [--allow-different-questions]"
REHEARSAL_FLAGS = ("--allow-unfinished", "--allow-different-questions")

args, flags, max_bytes = [], set(), None
argv = sys.argv[1:]
i = 0
while i < len(argv):
    x = argv[i]
    if x == "--max-bytes":
        if i + 1 >= len(argv) or not argv[i + 1].isdigit() or int(argv[i + 1]) <= 0:
            sys.exit("--max-bytes takes a whole number of bytes greater than 0.\n" + USAGE)
        max_bytes = int(argv[i + 1])
        i += 2
        continue
    if x.startswith("--"):
        if x not in REHEARSAL_FLAGS:
            sys.exit(f"Unknown option {x}.\n" + USAGE)
        flags.add(x)
    else:
        args.append(x)
    i += 1
if len(args) < 2 or not args[1].isdigit() or int(args[1]) <= 0:
    sys.exit(USAGE)
root, per = Path(args[0]).resolve(), int(args[1])
if not root.is_dir():
    sys.exit(f"{root} is not a folder.")
unfinished_ok = "--allow-unfinished" in flags
different_ok = "--allow-different-questions" in flags
out = root / "_judging"

# --- the configurations named: each once, each a folder directly inside the run's folder
if len(args) < 3:
    sys.exit("No configuration given: name every configuration of the run.\n" + USAGE)
configs = []
for c in args[2:]:
    p = (root / c.rstrip("/\\")).resolve() if c.rstrip("/\\") else root
    if p.parent != root or not p.is_dir():
        sys.exit(f"{c!r} is not a folder directly inside {root}: give the configurations' folder names.")
    if p.name.startswith("_"):
        sys.exit(f"{c!r} is one of the scoring folders, not a configuration.")
    if p.name in configs:
        sys.exit(f"The configuration {p.name} is named twice: each configuration's turns would be split twice and judged twice by one letter.")
    configs.append(p.name)

# --- the rehearsal flags are refused on a sealed run
exported = sorted(d.name for d in root.iterdir() if d.is_dir() and (d / "export_meta.json").exists())
metas_all = {}
for d in sorted(set(exported) | set(configs)):
    mf = root / d / "export_meta.json"
    if mf.exists():
        try:
            metas_all[d] = json.loads(mf.read_text())
        except ValueError:
            sys.exit(f"{mf} does not parse: export {d} again with the current run tool.")
sealed = sorted(d for d, m in metas_all.items() if isinstance(m, dict) and m.get("sealed") is True)
used = sorted(flags & set(REHEARSAL_FLAGS))
if used and sealed:
    sys.exit(f"{', '.join(used)} is for rehearsals and the run is sealed (export_meta.json of {', '.join(sealed)} says so): it is refused.")

# --- the judging must not have begun
begun = sorted(p.name for pat in ("inbox_*.json", "verdicts_*.jsonl", "collect_*.json") for p in out.glob(pat)) if out.is_dir() else []
begun += [f"{sub}/" for sub in ("rejected", "originals") if (out / sub).is_dir() and any((out / sub).iterdir())]
if begun:
    sys.exit(f"The judging has begun ({out} holds {', '.join(begun[:6])}{' ...' if len(begun) > 6 else ''}): a new split would give "
             "judges' folders and verdicts made from the old batches the ids of the new ones. Move that folder away first.")

# --- the exports
missing_meta = [c for c in configs if c not in metas_all]
if missing_meta:
    sys.exit(f"{', '.join(missing_meta)} has no export_meta.json: export it again with the current run tool.")
metas = {c: metas_all[c] for c in configs}
left_out = [d for d in exported if d not in configs]
if left_out and not different_ok:
    sys.exit(f"{', '.join(left_out)} has an export in {root} but is not named: its turns would never be judged. Name every configuration of the run "
             "(--allow-different-questions is for rehearsals).")
if len({m.get("code_sha256_at_export") for m in metas.values()}) > 1:
    sys.exit("The configurations were exported on different code: " + ", ".join(f"{c} {str(m.get('code_sha256_at_export'))[:12]}" for c, m in metas.items()) + ". Export every one again on the same code.")
open_runs = {c: m.get("conversations_not_finished") for c, m in metas.items() if m.get("conversations_not_finished")}
if open_runs and not unfinished_ok:
    sys.exit(f"Not finished (conversations still waiting for the assistant or the simulated user): {', '.join(sorted(open_runs))}. Finish the runs and export again; --allow-unfinished is for rehearsals.")


def shape(x, name, into):
    """Every set of field names in a packet, by where it sits: the same everywhere, or the fields tell the arrangement."""
    if isinstance(x, dict):
        into.setdefault(name, set()).add(tuple(x))
    return into


def shapes(pk, into):
    shape(pk, "packet", into)
    stages = [pk.get("stage_1_what_happened")] + list(pk.get("after_each_reply") or [])
    for c in pk.get("conversation_so_far") or []:
        shape(c, "earlier turn", into)
        stages += list(c.get("final") or [])
    for s in stages:
        if not isinstance(s, dict):
            continue
        shape(s, "stage", into)
        for a in s.get("answers") or []:
            shape(a, "answer", into)
        for k in ("technical_record_of_what_was_computed", "technical_record_of_what_would_be_computed"):
            for b in s.get(k) or []:
                if isinstance(b, dict) and "plan" in b:
                    shape(b, "plan", into)
    return into


# --- read every packet, and check it, before anything is written
groups, key_map, not_scored, forms, keys = [], {}, {}, {}, {}
for cfg in configs:
    pf = root / cfg / "judge_packets.jsonl"
    if not pf.exists():
        sys.exit(f"{cfg} has no judge_packets.jsonl: export it again.")
    try:
        rows = [json.loads(x) for x in pf.read_text().splitlines() if x.strip()]
    except ValueError:
        sys.exit(f"{pf} has a line that does not parse: export {cfg} again.")
    if any(not isinstance(r, dict) or not isinstance(r.get("key"), str) or "#" not in r["key"] for r in rows):
        sys.exit(f"{pf} has a packet without a key of the form <conversation>#<turn>: export {cfg} again.")
    ks = [r["key"] for r in rows]
    if len(set(ks)) != len(ks):
        sys.exit(f"{cfg}: a turn key is given twice in its judge_packets.jsonl. Export it again.")
    keys[cfg] = set(ks)
    by_item: dict = {}
    for r in rows:
        if r.get("interrupted"):
            # the run was stopped during this turn or an earlier one of its conversation: not the assistant's doing, so the
            # turn is not judged; it is counted apart, by configuration, in the tally
            not_scored.setdefault(cfg, []).append(r["key"])
            continue
        blind = "t" + hashlib.sha256(f"{cfg}|{r['key']}|v11".encode()).hexdigest()[:10]
        if blind in key_map:
            sys.exit("Two packets get the same blinded id: change the salt of the ids (in this script) and split again. Nothing was written.")
        key_map[blind] = {"config": cfg, "key": r["key"]}
        pk = {"id": blind, **{k: v for k, v in r.items() if k not in ("key", "author_file", "interrupted")}}
        shapes(pk, forms)
        by_item.setdefault(r["key"].split("#")[0], []).append(pk)
    groups += [(cfg, item, rs) for item, rs in by_item.items()]
if not key_map:
    sys.exit("No packet to judge in the configurations given.")

# --- the same questions everywhere
first = configs[0]
unlike = [c for c in configs[1:] if keys[c] != keys[first]]
ref_f = root / "_numbers" / "ref_key_map.json"
ref_keys, ref_note = None, "no _numbers/ref_key_map.json"
if ref_f.exists():
    try:
        ref_keys = set(json.loads(ref_f.read_text()).values())
    except (ValueError, AttributeError, TypeError):
        sys.exit(f"{ref_f} does not parse as {{question id: turn key}}.")
union = set().union(*keys.values())
not_everywhere = len(union - set.intersection(*keys.values()))
off_reference = len(union ^ ref_keys) if ref_keys is not None else 0
if not different_ok:
    if unlike:
        sys.exit(f"The configurations did not run the same turns: {', '.join(unlike)} {'has' if len(unlike) == 1 else 'have'} not the same set of turn keys as {first} "
                 f"({not_everywhere} keys are not in every configuration). Export every configuration of the run in full (--allow-different-questions is for rehearsals).")
    if ref_keys is not None and off_reference:
        sys.exit(f"The configurations' turns are not the reference calculators' (_numbers/ref_key_map.json): {off_reference} keys are in one set and not in the other. "
                 "(--allow-different-questions is for rehearsals.)")
if ref_keys is not None:
    ref_note = "the same as the reference calculators' set" if not off_reference else f"{off_reference} keys differ from the reference calculators' set"

uneven = sorted(k for k, v in forms.items() if len(v) > 1)
if uneven:
    sys.exit(f"The packets do not all have the same fields (differing: {', '.join(uneven)}): export every configuration again with the same version of the run tool.")

# --- every check is made: remove the earlier split's files, then write
out.mkdir(exist_ok=True)
for old in list(out.glob("batch_*.jsonl")) + [out / "third_meta.json"]:
    if old.exists():
        old.unlink()  # the ids are the same from one split to the next: a batch left from an earlier split would carry them with stale content
(out / "key_map.json").write_text(json.dumps(key_map, indent=1))
(out / "not_scored.json").write_text(json.dumps(not_scored, indent=1))
made: dict = {}
for name, seed in (("A", 11), ("B", 12)):
    gs = list(groups)
    random.Random(seed).shuffle(gs)
    batches: list[dict] = []
    for cfg, item, rs in gs:
        size = sum(len(json.dumps(x, default=str)) + 1 for x in rs)
        home = next((b for b in batches if item not in b["items"] and len(b["rows"]) + len(rs) <= per and (max_bytes is None or b["bytes"] + size <= max_bytes)), None)
        if home is None:
            home = {"items": set(), "rows": [], "bytes": 0}
            batches.append(home)
        home["items"].add(item)
        home["rows"] += rs
        home["bytes"] += size
    for n, b in enumerate(batches, 1):
        (out / f"batch_{name}{n:02d}.jsonl").write_text("\n".join(json.dumps(x, default=str) for x in b["rows"]) + "\n")
    made[name] = len(batches)
    print(name, len(batches), "batches,", [len(b["rows"]) for b in batches], "- kilobytes, largest", max(b["bytes"] for b in batches) // 1000, "smallest", min(b["bytes"] for b in batches) // 1000)
(out / "split_meta.json").write_text(json.dumps({
    "configs": configs, "per_batch": per, "max_bytes": max_bytes,
    "allow_unfinished": unfinished_ok, "conversations_not_finished": open_runs,
    "allow_different_questions": different_ok,
    "turn_keys": {"the_same_in_every_configuration": not unlike, "keys_not_in_every_configuration": not_everywhere,
                  "reference": ref_note, "configurations_with_an_export_not_named": left_out},
    "rehearsal_flags_used": used,
    "code_sha256_at_export": sorted({str(m.get("code_sha256_at_export")) for m in metas.values()}),
    "packets_sha256": {c: hashlib.sha256((root / c / "judge_packets.jsonl").read_bytes()).hexdigest() for c in configs},
    "measures_sha256": {c: hashlib.sha256((root / c / "measures.json").read_bytes()).hexdigest() for c in configs if (root / c / "measures.json").exists()},
    "packets": len(key_map), "not_scored": {k: len(v) for k, v in not_scored.items()}, "batches": made}, indent=1) + "\n")
if unfinished_ok:
    print(f"REHEARSAL: --allow-unfinished was given: configurations with conversations not finished: {', '.join(sorted(open_runs)) or 'none'}; recorded in split_meta.json, and the tally refuses such a split unless --rehearsal")
if different_ok:
    print(f"REHEARSAL: --allow-different-questions was given: the configurations' turn keys are {'the same' if not unlike else 'not the same'} ({not_everywhere} keys not in every configuration); "
          f"reference: {ref_note}; configurations with an export not named: {', '.join(left_out) or 'none'}; recorded in split_meta.json")
print("packets", len(key_map), "from", len(configs), "configurations; not scored because the run was cut off:", sum(len(v) for v in not_scored.values()), "(by configuration in split_meta.json)")
