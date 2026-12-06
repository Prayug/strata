"""Give each judge a folder of its own, and take the verdicts back.

    judge_inbox.py make    <run_root> <inbox_root> <A|B|C> [--docs DIR]
    judge_inbox.py collect <run_root> <inbox_root> <A|B|C>

`<run_root>/_judging` holds, beside the batches, the key that says which configuration each blinded turn came from, every
other batch and every other judge's verdicts. A judge is therefore never given that folder.

`make` writes each batch of the letter, alone, into `<inbox_root>/<folder>/turns/01.json, 02.json, ...` (one turn per
file, in the batch's order, laid out over many short lines so that a long turn can be read through to its end; the
content is the packet's, unchanged), with copies of the three documents a judge reads (product_brief.md,
judging_rubric.md, judge_instructions.md) and nothing else; the judge writes `<inbox_root>/<folder>/verdicts.jsonl` (and
`trouble.txt` if something went wrong). The folder's name is a random token (`secrets.token_hex(5)`), the same form for
every letter, and the inbox root's own name must be ten lower-case hex characters too (make refuses any other name, for
every letter, practice runs included; make one with `python -c "import secrets; print(secrets.token_hex(5))"`): neither
the batch's name nor its letter appears in the folder or in the last two parts of the path a judge is given. What this
does not cover: the folders above the inbox root are the operator's and are part of that path (they must not name a
letter, a judge or a round either); a third judge's batches may be smaller than the first two judges'; and the rubric
every judge reads says that a third judge decides where two differ. Each letter's inbox root lies under a parent folder
of its own, `<J>/<ten hex>/<ten hex>` (the second is the root given to make; make does not check the parent): a judge
that looks one level above its root finds nothing but that root. A judge that walks further up against its instructions
can still find the other letters' roots (and in them the same turns, byte for byte): that is a stated limit, found
afterwards by the audit (agents_audit.py). The map from batch to folder is kept in
`_judging/inbox_<letter>.json` = {"inbox", "batches", "folders": {batch: folder}, "turn_files": {folder: n},
"documents_sha256", "split_meta_sha256", "batches_sha256": {batch: sha256 of the batch file}} (for C also
"third_meta_sha256"). `make` prints the folders that still need a judge on one line beginning `FOLDERS`.
`make` refuses: an inbox root whose own name is not ten lower-case hex characters; an inbox root inside the run's folder
or around it; an `inbox_*.json` of `_judging` or `_numbers` that does not parse or names no inbox root (the refusal names the
file); an inbox root that equals, lies inside or contains the inbox root recorded for another letter
(`_judging/inbox_*.json`) or for a role of the numbers (`_numbers/inbox_*.json`), so that no judge's folder sits beside
another judge's verdicts on the same turns; letter B before letter A is complete, and letter C before A and B are
(decision D10: complete means every batch of the letter taken and no folder of the letter holding anything but its
documents and turn files, so no verdicts.jsonl, trouble.txt or leftover of a judge (D3b); run collect for that letter to
clear them); an
inbox root other than the one already recorded for the letter; a new inbox root that is not empty; a folder that exists
and does not hold its batch or the documents make copied; a batch changed since its folder was made. Run again on the
same inbox root, it keeps the folders that hold their batch and makes again (under a new token) a folder that has been
moved away. For letter C, when `judge_third_split.py` wrote `third_meta.json` with 0 batches, `make` and `collect` print
"no third judging is needed" and exit 0.

`collect` takes the verdicts only from the inbox root recorded for the letter, only when `_judging/split_meta.json` (and,
for C, `third_meta.json`) still has the hash recorded by `make`, the letter's batches are the ones recorded with the
recorded hashes, and every folder's `turns/` (and documents) are exactly what `make` would write for the batch now;
otherwise it refuses before anything is moved. When a batch has changed it says to make the letter's folders again in a
new inbox root; when a folder has been touched (a turn file or a document changed, added or removed; a file in `turns/`
whose name does not end in .json is not a turn file but a leftover, below) or is missing, it
names those folders and says to move them away and run `make` again on the same inbox root, which makes them again under
new names and keeps every other folder. It checks every verdict file before it is copied to
`_judging/verdicts_<batch>.jsonl`, by the rules the tally applies (UTF-8 text; one object per line; an `id` that is a
string and a turn of the batch; `verdict`, `after_reply`, `in_scope` and `offered_nearest` among the values the judges'
instructions allow; `explanation_problem` a string, null or absent; no turn given two different lines), and more.
The file is split into lines at line feeds only (a carriage return before one is dropped), never at another separator
that may stand inside a string; every line that is not empty must be a JSON object ("line n is not a JSON object", also
for a line that begins with a byte-order mark or a list marker; "line n does not parse" for one that begins with `{`).
A line taken whose text holds a character that other readers split lines at (U+2028, U+2029, U+0085, a lone carriage
return) is copied to `verdicts_<batch>.jsonl` written again as plain ASCII JSON, the same object on one line. Every turn
of the batch has a line: "N of the batch's M turns have no line" is said only of turns whose id stands nowhere in the
file's text, the case of decision D11; a turn whose id stands in the file but in no line that can be read is "named in
the file but get no line that can be read", besides the fault of that line. And the reply form
(decision D3 of the scoring log). `after_reply` is read as "none"
only when it is absent, null or "" (D3a); any other value that is not one of the instructions' six strings (false, 0, a
list, an object, an unknown word) is a fault like a wrong verdict. The reply form: `after_reply` must be "none" exactly on
the turns where no simulated user replied, whatever the first verdict (the instructions: "when a simulated user replied:
the final outcome; else none").
- A file with any fault other than the reply form is set aside, and the batch goes to a fresh judge.
- A file whose only fault is the reply form is set aside the first time, and the batch goes to a fresh judge. When the
  file of a fresh judge again has only reply-form faults, on the same turns and of the same kind as the file of the
  judge before (the last file set aside for the batch that was a fresh judge's, which had no other fault), the new file
  is taken and the batch is recorded in `collect_<letter>.json` under "taken_after_two_judges_gave_the_same_reply_form";
  otherwise it is set aside again.
- Decision D3c: a file is not a fresh judge's (it is set aside, is not taken under D3, and is never "the judge before")
  when it is the same as a file set aside earlier for the batch once the readings the tools treat as equal are made
  equal (its object lines as a set of canonical JSON strings, keys sorted, with `after_reply` absent, null or "" read as
  "none" and an `explanation_problem` that is absent, null or holds no letter and no digit read as ""; so whatever order
  of lines, keys or spacing; or the same bytes), or when at least half of the turns both files have a line for, and at
  least three, carry the same `why` text (white space aside; an empty `why` is not counted as the same text).
- Decision D3d: a turn on which both files carry the sentence the instructions fix for a turn not reached ("an earlier
  turn did not finish"; case, and a full stop or quotation marks around it, set aside) is not one of the turns
  compared: every honest judge writes that sentence there, and without this a batch in which half the turns were not
  reached could never be taken once one file of it had been set aside. Such a turn still counts toward D3c's three. So
  a file is not a fresh judge's when at least one other `why` is the same, those and the turns with the fixed sentence
  are three or more together, and the same ones are at least half of the turns compared (a copy of a set-aside file is
  refused also in a batch where only one or two turns were reached).
- Decision D11a: when a fresh judge's file leaves a turn without a line ("have no line" above) and a fresh judge's file
  set aside earlier for the batch did too, the file is set aside as any other, the line `D11: <batch> (folder <name>): a
  second judge left a turn without a line. STOP: decide it in the scoring log.` is printed, the folder is not listed
  after TO_JUDGE_AGAIN, the batch is recorded in `collect_<letter>.json` under "stopped_a_turn_without_a_line_twice",
  and collect exits 1.
- A file set aside is moved to `_judging/rejected/<batch>.<k>.jsonl`, its reasons to `<batch>.<k>.why.json`
  ({"bad": [reasons of form], "form": [[id, kind], ...]}), the folder's `trouble.txt` to `<batch>.<k>.trouble.txt`. A
  file taken is copied (its object lines) to `verdicts_<batch>.jsonl` and moved to `_judging/originals/<batch>.jsonl`,
  with the folder's `trouble.txt` as `<batch>.trouble.txt`: no verdict stays in a judge's folder.
- Decision D3b: a judge's folder, as made, holds the three documents and `turns/` with the batch's turn files; after a
  judge worked, also `verdicts.jsonl` and perhaps `trouble.txt`. Anything else, at its top or inside `turns/`, is a
  leftover of that judge. In every folder of the letter it goes through (taken now, set aside now, taken earlier, not
  done yet, in conflict), collect moves every leftover, and a `trouble.txt` of a folder that has no `verdicts.jsonl`, to
  `_judging/originals/<batch>.left.<k>/` without opening it, and prints how many folders had any. So a folder handed to a
  fresh judge holds only what make wrote.
- A file in a folder whose batch was taken before is moved to `originals/` when it has no fault other than the reply form
  and its object lines are the ones taken (so also a copy of a file taken under D3); otherwise it is a conflict and is
  left where it is: the message says to move the folder's verdicts.jsonl away, never the taken
  `_judging/verdicts_<batch>.jsonl`. A batch whose `_judging/originals/<batch>.jsonl` is kept while its
  `verdicts_<batch>.jsonl` is gone is a conflict too (a file taken earlier was removed), not a batch to take again.
- collect always goes through every batch and always writes `collect_<letter>.json`: a conflict, or an error while a
  batch is dealt with (a file that cannot be read, for instance), is listed as a CONFLICT for that batch, the other
  batches are dealt with, the record is written (a batch taken under D3 in that run is on its list), everything is
  printed, and then collect exits 1.
`collect_<letter>.json` = {"taken_after_two_judges_gave_the_same_reply_form": [batches], "rejected_files": n}, and
"stopped_a_turn_without_a_line_twice": [batches] when any batch was stopped (D11a). A record whose lists are not lists
of strings is a refusal that names the file. There is no --accept-reply-form any more.

Prints counts, batch and folder names and reasons of form only: never a verdict, a count of verdicts or anything of a
turn. For the reply form it prints only "reply form not followed on N lines" and whether it is the same as the earlier
judge's; the turns and kinds are in the `.why.json`. The folders to give to fresh judges follow `TO_JUDGE_AGAIN`.
Exit 0: every batch taken; 2: batches to judge (again); 1: a refusal, a conflict or a D11 stop."""
import hashlib
import json
import os
import re
import secrets
import shutil
import sys
from pathlib import Path

VERDICTS = ("R", "C", "B", "A", "U", "D", "D+", "X", "G", "P", "W", "S", "E")
AFTER = ("R2", "S", "P", "X", "E", "none")
DOCS = ("product_brief.md", "judging_rubric.md", "judge_instructions.md")
REPLIED_NO_AFTER = "a simulated user replied but after_reply is none"
NO_REPLY_AFTER = "no simulated user replied but after_reply is not none"
TOKEN = re.compile(r"[0-9a-f]{10}")

argv = sys.argv[1:]
if "--accept-reply-form" in argv or any(x.startswith("--accept-reply-form=") for x in argv):
    sys.exit("There is no --accept-reply-form any more (decision D3): a batch whose only fault is the reply form goes to a fresh judge, and when two "
             "successive judges give the same reply-form faults and nothing else is wrong, collect takes the second file by itself.")
docs_arg = None
if "--docs" in argv:
    i = argv.index("--docs")
    if i + 1 >= len(argv):
        sys.exit(__doc__)
    docs_arg = argv[i + 1]
    argv = argv[:i] + argv[i + 2:]
if len(argv) != 4 or argv[0] not in ("make", "collect") or argv[3] not in ("A", "B", "C") or any(x.startswith("--") for x in argv):
    sys.exit(__doc__)
if docs_arg is not None and argv[0] != "make":
    sys.exit("--docs is for make only.")
mode, root, inbox, letter = argv[0], Path(argv[1]).resolve(), Path(argv[2]).resolve(), argv[3]
J = root / "_judging"
docs = Path(docs_arg).resolve() if docs_arg else Path(__file__).resolve().parent.parent / "eval"
if not J.is_dir():
    sys.exit(f"No _judging folder in {root}: run judge_split.py first.")
if inbox == root or root in inbox.parents or inbox in root.parents:
    sys.exit("The judges' folders must be apart from the run's folder (not inside it, nor around it): the key of the blinded ids is there.")
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()  # noqa: E731
name = lambda f: f.stem.replace("batch_", "")  # noqa: E731
record_in = J / f"inbox_{letter}.json"


def load_json(f: Path, what: str):
    """The parsed file, or a refusal that names it."""
    try:
        return json.loads(f.read_bytes().decode("utf-8"))
    except (OSError, ValueError, RecursionError):
        sys.exit(f"{f.parent.name}/{f.name} does not parse ({what}): nothing was done. Put it back as the tool wrote it, or move it away with what it describes.")


def load_record(f: Path) -> dict:
    """An inbox record (`inbox_*.json` of _judging or _numbers): it must parse and name its inbox root, or it is a refusal (finding N15)."""
    r = load_json(f, "a record of the folders made for agents")
    if not isinstance(r, dict) or not isinstance(r.get("inbox"), str) or not r["inbox"]:
        sys.exit(f"{f.parent.name}/{f.name} names no inbox root (no \"inbox\"): it cannot be checked against, so nothing was done. Put it back as the tool "
                 "wrote it, or move it away with the folders it describes.")
    return r


def inbox_of(r: dict) -> Path:
    return Path(r["inbox"]).resolve()


third_sha = None
if letter == "C":
    tm_f = J / "third_meta.json"
    if not tm_f.exists():
        sys.exit(f"No third_meta.json in {J}: run judge_third_split.py first (it says how many batches the third judge has, 0 included).")
    tm = load_json(tm_f, "the third split's record")
    if not isinstance(tm, dict):
        sys.exit(f"{tm_f.name} is not the third split's record: run judge_third_split.py again.")
    if tm.get("batches") == 0:
        print("letter C: no third judging is needed (third_meta.json: the first two judges differ on no turn; 0 batches)")
        sys.exit(0)
    third_sha = sha(tm_f)
batches = sorted(J.glob(f"batch_{letter}*.jsonl"))
if not batches:
    sys.exit(f"No batch of letter {letter} in {J}.")
if letter == "C" and len(batches) != tm.get("batches"):
    sys.exit(f"third_meta.json says {tm.get('batches')} batches of letter C, and {J} holds {len(batches)}: run judge_third_split.py again.")
if not (J / "split_meta.json").exists():
    sys.exit(f"No split_meta.json in {J}: run judge_split.py (the current one) first.")


def rows(f: Path) -> list[dict]:
    return [json.loads(x) for x in f.read_text().splitlines() if x.strip()]


def pages_of(f: Path) -> dict:
    return {f"{n:02d}.json": (json.dumps(t, indent=1, ensure_ascii=False) + "\n").encode("utf-8") for n, t in enumerate(rows(f), 1)}


def there(d: Path) -> dict:
    return {x.name: x.read_bytes() if x.is_file() else None for x in (d / "turns").glob("*.json")} if (d / "turns").is_dir() else {}


def as_made(d: Path, f: Path, doc_sha: dict) -> bool:
    """The folder holds exactly the batch's turn files as make writes them now, and the documents make copied (a file that
    cannot be read counts as changed)."""
    try:
        return d.is_dir() and there(d) == pages_of(f) and all((d / doc).is_file() and sha(d / doc) == doc_sha.get(doc) for doc in DOCS)
    except OSError:
        return False


def leftovers(d: Path) -> list[Path]:
    """What a judge left in folder d besides what make wrote, verdicts.jsonl and trouble.txt (decision D3b): anything else
    at the folder's top, and anything in turns/ whose name does not end in .json (a .json file there is a turn file,
    compared by as_made)."""
    if not d.is_dir():
        return []
    top = [x for x in d.iterdir() if x.name not in DOCS + ("turns", "verdicts.jsonl", "trouble.txt")]
    t = d / "turns"
    return top + ([x for x in t.iterdir() if not x.name.endswith(".json")] if t.is_dir() and not t.is_symlink() else [])


def holds_more(d: Path) -> bool:
    """Folder d holds anything but its documents and turn files (D10 with D3b): a verdicts.jsonl, a trouble.txt or a leftover."""
    return d.is_dir() and (any(os.path.lexists(d / x) for x in ("verdicts.jsonl", "trouble.txt")) or bool(leftovers(d)))


def unfinished(L: str) -> list[str]:
    """Why letter L is not complete (decision D10): batches not taken; folders that still hold anything but their documents
    and turn files."""
    bs = [name(f) for f in sorted(J.glob(f"batch_{L}*.jsonl"))]
    why = []
    if not bs:
        return [f"letter {L} has no batch"]
    not_taken = [b for b in bs if not (J / f"verdicts_{b}.jsonl").exists()]
    if not_taken:
        why.append(f"letter {L}: {len(not_taken)} of its {len(bs)} batches not taken")
    rf = J / f"inbox_{L}.json"
    if rf.exists():
        r = load_record(rf)
        ib = inbox_of(r)
        left = sorted(t for t in (r.get("folders") or {}).values() if isinstance(t, str) and t and holds_more(ib / t))
        if left:
            why.append(f"letter {L}: its folder{'s' if len(left) > 1 else ''} {' '.join(left)} still hold{'' if len(left) > 1 else 's'} something besides the "
                       "documents and turn files (a verdicts.jsonl, a trouble.txt or a judge's leftovers: collect has not taken or cleared it)")
    return why


if mode == "make":
    if not TOKEN.fullmatch(inbox.name):
        sys.exit(f"The inbox root's own name ({inbox.name!r}) must be ten lower-case hex characters (0-9, a-f), for every letter (findings N14, N26): the path a judge is given "
                 "ends with it, and a name of the operator's (a letter, a number, 'third') could tell a judge which judge of its turns it is. Make one with "
                 "python -c \"import secrets; print(secrets.token_hex(5))\" and give <some folder>/<that name>.")
    for f in sorted(J.glob("inbox_*.json")) + sorted((root / "_numbers").glob("inbox_*.json")):
        other = inbox_of(load_record(f))
        if f == record_in:
            continue
        if inbox == other or other in inbox.parents or inbox in other.parents:
            how = "is" if inbox == other else ("lies inside" if other in inbox.parents else "contains")
            sys.exit(f"{inbox} {how} the inbox root recorded in {f.parent.name}/{f.name}: use an inbox root of its own for each letter and each role, "
                     "apart from every other (a judge's folder must not sit beside other agents' work on the same turns).")
    before = {"B": "A", "C": "AB"}.get(letter, "")
    open_letters = [w for L in before for w in unfinished(L)]
    if open_letters:
        sys.exit(f"Letter {letter}'s folders are made only when letter{'s A and B are' if letter == 'C' else ' A is'} complete (decision D10: the letters are "
                 f"judged one after the other): {'; '.join(open_letters)}. Run judge_inbox.py collect for "
                 f"{'that letter' if len(before) == 1 else 'those letters'} until every batch is taken, then make letter {letter}.")
    old = load_record(record_in) if record_in.exists() else None
    if old is not None and inbox_of(old) != inbox:
        sys.exit(f"{record_in.name} records the inbox root {old.get('inbox')} for letter {letter}: folders were made there already. Use that root, "
                 "or move the letter's folders and that file away first.")
    if old is None and inbox.exists() and (not inbox.is_dir() or any(inbox.iterdir())):
        sys.exit(f"{inbox} exists and is not empty: give a new (or empty) inbox root.")
    for doc in DOCS:
        if not (docs / doc).is_file():
            sys.exit(f"{docs / doc} is missing (--docs DIR names the folder of the three documents).")
    names = [name(f) for f in batches]
    if old is not None and sorted(old.get("batches") or []) != names:
        sys.exit(f"The batches of letter {letter} are not the ones the folders in {inbox} were made for: move those folders and {record_in.name} away first.")
    doc_sha = {doc: sha(docs / doc) for doc in DOCS}
    folders = dict((old or {}).get("folders") or {})
    plan, kept, taken_gone, remade = [], 0, 0, 0
    for f in batches:
        b, pages = name(f), pages_of(f)
        if old is not None and (old.get("batches_sha256") or {}).get(b) != sha(f):
            sys.exit(f"The batch {b} has changed since its folder was made: move the letter's folders and {record_in.name} away, and make them again.")
        tok = folders.get(b)
        if tok is not None and (inbox / tok).exists():
            if not as_made(inbox / tok, f, doc_sha):
                sys.exit(f"The folder {tok} (batch {b}) in {inbox} does not hold what make wrote (a turn file or a document changed, added or removed): "
                         "move that folder away from the inbox root and run make again on the same inbox root; it is made again under a new name.")
            kept += 1
            continue
        if tok is not None and (J / f"verdicts_{b}.jsonl").exists():
            taken_gone += 1  # taken already; its folder was cleared away: nothing to make
            continue
        remade += tok is not None
        while True:
            tok = secrets.token_hex(5)
            if tok not in folders.values() and not (inbox / tok).exists():
                break
        folders[b] = tok
        plan.append((b, tok, pages))
    rec = {"inbox": str(inbox), "batches": names, "folders": folders,
           "turn_files": {folders[name(f)]: len(rows(f)) for f in batches},
           "documents_sha256": doc_sha,
           "split_meta_sha256": sha(J / "split_meta.json"),
           "batches_sha256": {name(f): sha(f) for f in batches}}
    if third_sha:
        rec["third_meta_sha256"] = third_sha
    if old is not None:
        for k in ("documents_sha256", "split_meta_sha256", "third_meta_sha256"):
            if k in old and old[k] != rec.get(k):
                sys.exit(f"{k.replace('_sha256', '')} has changed since the folders in {inbox} were made: move them and {record_in.name} away first.")
    for b, tok, pages in plan:
        d = inbox / tok
        (d / "turns").mkdir(parents=True)
        for page, data in pages.items():
            (d / "turns" / page).write_bytes(data)
        for doc in DOCS:
            shutil.copyfile(docs / doc, d / doc)
    record_in.write_text(json.dumps(rec, indent=1) + "\n")
    todo = [folders[b] for b in names if not (J / f"verdicts_{b}.jsonl").exists() and (inbox / folders[b] / "turns").is_dir()
            and not (inbox / folders[b] / "verdicts.jsonl").exists()]
    print(f"letter {letter}: {len(batches)} batches; folders made {len(plan)}{f' (of which {remade} made again under a new name)' if remade else ''}, "
          f"already there {kept}{f', taken and cleared away {taken_gone}' if taken_gone else ''}; each holds turns/NN.json (one turn per file) and the three documents; "
          f"the map from batch to folder is in {record_in.name}")
    print("FOLDERS", " ".join(sorted(todo)))
    sys.exit(0)

# --- collect
if not record_in.exists():
    sys.exit(f"No {record_in.name} in {J}: no folders were made for letter {letter} (judge_inbox.py make).")
rec = load_record(record_in)
if inbox_of(rec) != inbox:
    sys.exit(f"{inbox} is not the inbox root recorded for letter {letter} ({rec.get('inbox')}): collect only from the folders make wrote.")
if rec.get("split_meta_sha256") != sha(J / "split_meta.json"):
    sys.exit(f"split_meta.json has changed since the folders of letter {letter} were made (a new split?): the folders hold the old batches. Nothing was taken.")
if letter == "C" and rec.get("third_meta_sha256") != third_sha:
    sys.exit("third_meta.json has changed since the folders of letter C were made (a new third split?). Nothing was taken.")
if sorted(rec.get("batches") or []) != [name(f) for f in batches]:
    sys.exit(f"The batches of letter {letter} are not the ones recorded in {record_in.name}. Nothing was taken.")
folders = rec.get("folders") or {}
doc_sha = rec.get("documents_sha256") or {}
changed, touched, missing = [], [], []
for f in batches:
    b = name(f)
    tok = folders.get(b)
    if not isinstance(tok, str) or not tok:
        changed.append(f"{b}: no folder is recorded for it")
        continue
    d = inbox / tok
    if (rec.get("batches_sha256") or {}).get(b) != sha(f):
        changed.append(f"{b}: the batch file has changed since its folder was made")
    elif not d.exists():
        if not (J / f"verdicts_{b}.jsonl").exists() and not (J / "originals" / f"{b}.jsonl").exists():  # taken file gone, original kept: a conflict below (M13)
            missing.append(f"{tok} ({b})")
    elif not as_made(d, f, doc_sha):
        touched.append(f"{tok} ({b})")
if changed:
    sys.exit("Nothing was taken: " + "; ".join(changed) + ". The split's batches are not those the folders were made for: make the letter's folders again "
             f"in a new inbox root (its own name ten hex characters), after moving the old folders and {record_in.name} away.")
if touched or missing:
    parts = []
    if touched:
        parts.append(f"the folder{'s' if len(touched) > 1 else ''} {', '.join(touched)} no longer hold{'s' if len(touched) == 1 else ''} what make wrote (a turn file "
                     "or a document changed, added or removed): move " + ("it" if len(touched) == 1 else "them") + " away from the inbox root")
    if missing:
        parts.append(f"the folder{'s' if len(missing) > 1 else ''} {', '.join(missing)} {'is' if len(missing) == 1 else 'are'} missing (the batch not taken)")
    sys.exit("Nothing was taken: " + "; ".join(parts) + f". Then run judge_inbox.py make {root} {inbox} {letter} again on the same inbox root: it makes those "
             "batches' folders again under new names and keeps every other folder and its verdicts; give the new folders (after FOLDERS) to fresh judges and "
             "run collect again.")


def split_lines(text: str) -> list[str]:
    """The file's lines, split at line feeds only, a carriage return before one dropped (finding M15): a separator of
    another kind (U+2028, U+2029 ...) may stand inside a string."""
    return [x[:-1] if x.endswith("\r") else x for x in text.split("\n")]


NO_LINE = re.compile(r"\d+ of the batch's \d+ turns have no line")  # the reason of decision D11 (and D11a), exactly


def check(text: str, replies: dict):
    """(object lines kept, faults other than the reply form, reply-form faults as (id, kind))."""
    bad, form, got, keep, seen = [], [], {}, [], set()
    for n, x in enumerate(split_lines(text), 1):
        x = x.strip()
        if not x:
            continue
        try:
            v = json.loads(x)
        except (ValueError, RecursionError):
            v = None
        if not isinstance(v, dict):
            bad.append(f"line {n} does not parse" if x.startswith("{") else f"line {n} is not a JSON object")  # M15: a fault of form
            continue
        i = v.get("id")
        if not isinstance(i, str):
            bad.append(f"line {n}: its id is not a string")
            continue
        if i not in replies:
            bad.append(f"line {n}: its id is not a turn of this batch")
            continue
        seen.add(i)  # the turn has a line, usable or not (a turn with none is the case of decision D11)
        a = v.get("after_reply")
        after = "none" if a is None or a == "" else a  # D3a: absent, null or "" is none; anything else is read as it is
        wrong = [k for k, ok in (("verdict", v.get("verdict") in VERDICTS), ("after_reply", isinstance(after, str) and after in AFTER),
                                 ("in_scope", isinstance(v.get("in_scope"), bool)),
                                 ("offered_nearest", v.get("offered_nearest") is None or isinstance(v.get("offered_nearest"), bool)),
                                 ("explanation_problem", v.get("explanation_problem") is None or isinstance(v.get("explanation_problem"), str))) if not ok]
        if wrong:
            bad.append(f"line {n}: not a value the judges' instructions allow: {', '.join(wrong)}")
            continue
        if i in got:
            if got[i] != v:
                bad.append(f"line {n}: the turn is given a second, different line")
            continue
        if replies[i] and after == "none":
            form.append((i, REPLIED_NO_AFTER))
        if not replies[i] and after != "none":
            form.append((i, NO_REPLY_AFTER))
        got[i] = v
        keep.append(x if x.splitlines() == [x] else json.dumps(v))  # M15: one line for every reader (str.splitlines splits at more than \n)
    missing_lines = [i for i in replies if i not in seen and i not in text]  # M15: only a turn whose id stands nowhere in the file (D11)
    if missing_lines:
        bad.append(f"{len(missing_lines)} of the batch's {len(replies)} turns have no line")
    unread = [i for i in replies if i not in seen and i in text]
    if unread:
        bad.append(f"{len(unread)} of the batch's {len(replies)} turns are named in the file but get no line that can be read")
    return keep, bad, form


def judged(raw: bytes, replies: dict):
    """check() on a file's bytes: a file that is not UTF-8 text is a fault of form."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return [], ["the file is not UTF-8 text"], []
    return check(text, replies)


def objects(raw: bytes):
    """The file's object lines, parsed (None when it is not UTF-8 text)."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None
    out = []
    for x in split_lines(text):
        try:
            v = json.loads(x)
        except (ValueError, RecursionError):
            continue
        if isinstance(v, dict):
            out.append(v)
    return out


def canon(raw: bytes):
    """The file's object lines as a set of canonical JSON strings, after the readings the tools treat as equal are made
    equal (decision D3c: `after_reply` absent, null or "" is "none"; an `explanation_problem` absent, null or holding no
    letter and no digit is ""); None when it is not UTF-8 text."""
    vs = objects(raw)
    if vs is None:
        return None
    out = set()
    for v in vs:
        v = dict(v)
        if v.get("after_reply") is None or v.get("after_reply") == "":
            v["after_reply"] = "none"
        e = v.get("explanation_problem")
        if e is None or (isinstance(e, str) and not re.search(r"[^\W_]", e)):
            v["explanation_problem"] = ""
        out.add(json.dumps(v, sort_keys=True, ensure_ascii=False, separators=(",", ":")))
    return frozenset(out)


def whys(raw: bytes, ids) -> dict:
    """Turn id -> its `why` with all white space removed (the first line given for the turn; only turns of the batch)."""
    out = {}
    for v in objects(raw) or []:
        i = v.get("id")
        if isinstance(i, str) and i in ids and i not in out:
            w = v.get("why")
            out[i] = "".join(w.split()) if isinstance(w, str) else ""
    return out


NOT_REACHED_WHY = "anearlierturndidnotfinish"  # judge_instructions.md: "not_reached: verdict E, `why` "an earlier turn did not finish""


def prescribed(w: str) -> bool:
    """Is this `why` (white space removed) the sentence the instructions fix for a turn not reached? Case, and a full
    stop or quotation marks around it, set aside."""
    return w.casefold().strip(".\"'`\u201c\u201d\u2018\u2019") == NOT_REACHED_WHY


def not_fresh(raw: bytes, old: bytes, ids):
    """Decision D3c: why the file `raw` is not a fresh judge's next to the file `old` set aside earlier, or None.
    Decision D3d: a turn on which both files carry the instructions' fixed sentence for a turn not reached is not one
    of the turns compared (every honest judge writes that sentence there), but counts toward the three."""
    mine = canon(raw)
    if raw == old or (mine is not None and canon(old) == mine):
        return "the file is the same as one set aside before: not a fresh judge's"
    a, b = whys(raw, ids), whys(old, ids)
    fixed = [i for i in a if i in b and prescribed(a[i]) and prescribed(b[i])]
    both = [i for i in a if i in b and i not in fixed]
    same = sum(1 for i in both if a[i] and a[i] == b[i])
    if same >= 1 and same + len(fixed) >= 3 and 2 * same >= len(both):
        return f"the file gives the same `why` as one set aside before on {same} of the {len(both)} turns both have a line for: not a fresh judge's"
    return None


def free(stem: Path, ext: str) -> Path:
    if not Path(f"{stem}{ext}").exists():
        return Path(f"{stem}{ext}")
    k = 2
    while Path(f"{stem}.{k}{ext}").exists():
        k += 1
    return Path(f"{stem}.{k}{ext}")


rej, ori = J / "rejected", J / "originals"
set_aside = lambda b: sorted(rej.glob(f"{b}.*.jsonl"), key=lambda p: int(p.name.split(".")[-2]) if p.name.split(".")[-2].isdigit() else 0)  # noqa: E731
record_f = J / f"collect_{letter}.json"
old_record = load_json(record_f, "collect's record") if record_f.exists() else {}
if not isinstance(old_record, dict):
    sys.exit(f"{record_f.name} is not collect's record: nothing was done. Put it back as the tool wrote it.")


def batch_list(key: str) -> list:
    """A list of the old record, which must be a list of strings (finding M16)."""
    x = old_record.get(key, [])
    if not isinstance(x, list) or not all(isinstance(y, str) for y in x):
        sys.exit(f"{record_f.parent.name}/{record_f.name}: \"{key}\" is not a list of batch names: nothing was done. Put it back as the tool wrote it.")
    return list(x)


same_form = batch_list("taken_after_two_judges_gave_the_same_reply_form")
stopped_twice = batch_list("stopped_a_turn_without_a_line_twice")
batch_list("accepted_in_spite_of_the_reply_form")
done, again, waiting, conflicts, notes, stops, cleared = [], {}, [], [], [], [], []


def to_originals(b: str, src: Path, trouble: Path):
    ori.mkdir(exist_ok=True)
    shutil.move(str(src), str(free(ori / b, ".jsonl")))
    if trouble.exists():
        shutil.move(str(trouble), str(free(ori / f"{b}.trouble", ".txt")))


def clear(b: str, d: Path) -> bool:
    """Decision D3b: move every leftover of a judge out of folder d, and its trouble.txt when it has no verdicts.jsonl, to
    _judging/originals/<batch>.left.<k>/ (never opened). True when anything was moved."""
    left = leftovers(d)
    if d.is_dir() and os.path.lexists(d / "trouble.txt") and not os.path.lexists(d / "verdicts.jsonl"):
        left.append(d / "trouble.txt")
    if not left:
        return False
    k = 1
    while os.path.lexists(ori / f"{b}.left.{k}"):
        k += 1
    for x in left:
        to = ori / f"{b}.left.{k}" / x.relative_to(d)
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(x), str(to))
    return True


def collect_one(f: Path):
    b, turns = name(f), rows(f)
    d = inbox / folders[b]
    src, dst, trouble = d / "verdicts.jsonl", J / f"verdicts_{b}.jsonl", d / "trouble.txt"
    if not dst.exists() and (ori / f"{b}.jsonl").exists():
        conflicts.append(f"{b}: _judging/originals/{b}.jsonl is kept but _judging/{dst.name} is gone: a file taken earlier was removed, and a batch is not "
                         f"taken twice. Put {dst.name} back where it was, then run collect again.")
        return
    if not src.exists():
        (done if dst.exists() else waiting).append(b)
        return
    replies = {t["id"]: len(t.get("simulated_user_replies") or []) for t in turns}
    raw = src.read_bytes()
    keep, bad, form = judged(raw, replies)
    text = "\n".join(keep) + "\n"
    if dst.exists():
        if not bad and dst.read_text() == text:  # the lines taken (also under D3, form faults included): the same file again
            to_originals(b, src, trouble)
            done.append(b)
        else:
            conflicts.append(f"{dst.name} exists (taken earlier) and folder {folders[b]} holds a different verdicts.jsonl: a batch is judged once per letter. "
                             f"Move the folder's file ({folders[b]}/verdicts.jsonl) away; never move _judging/{dst.name}, the file taken.")
        return
    earlier = set_aside(b)
    olds = [p.read_bytes() for p in earlier]
    fresh = [p for k, p in enumerate(earlier) if not any(not_fresh(olds[k], o, replies) for o in olds[:k])]  # D3c: the files of fresh judges
    stale = next((r for r in (not_fresh(raw, o, replies) for o in olds) if r), None)
    if stale:
        bad.append(stale)
    stop = not stale and any(NO_LINE.fullmatch(x) for x in bad) and any(NO_LINE.fullmatch(x) for p in fresh for x in judged(p.read_bytes(), replies)[1])  # D11a
    why = list(bad)
    if form:
        why.append(f"reply form not followed on {len(form)} lines")
    take = not bad and not form
    if not bad and form:
        last = fresh[-1] if fresh else None
        if last is not None:
            _, lbad, lform = judged(last.read_bytes(), replies)
            if not lbad and sorted(lform) == sorted(form):
                take = True
            else:
                why.append("not the same reply form as the judge before" if not lbad else "the judge before had other faults")
    if take:
        dst.write_text(text)
        if form and b not in same_form:
            same_form.append(b)  # recorded at once: whatever happens later in this run, the record written at the end holds it
        to_originals(b, src, trouble)
        if form:
            notes.append(f"  {b}: taken: reply form not followed on {len(form)} lines, the same as the judge before (D3)")
        done.append(b)
        return
    rej.mkdir(exist_ok=True)
    k = max([int(p.name.split(".")[-2]) for p in earlier if p.name.split(".")[-2].isdigit()] + [0]) + 1
    shutil.move(str(src), str(rej / f"{b}.{k}.jsonl"))
    (rej / f"{b}.{k}.why.json").write_text(json.dumps({"bad": bad, "form": [list(x) for x in form]}, indent=1) + "\n")
    if trouble.exists():
        shutil.move(str(trouble), str(rej / f"{b}.{k}.trouble.txt"))
    if stop:
        if b not in stopped_twice:
            stopped_twice.append(b)
        stops.append(f"D11: {b} (folder {folders[b]}): a second judge left a turn without a line. STOP: decide it in the scoring log.")
        return
    again[b] = why


names = [name(f) for f in batches]
record = {}
try:
    for f in batches:
        try:
            collect_one(f)
            if clear(name(f), inbox / folders[name(f)]):  # D3b: whatever became of the file, nothing a judge left stays for the next one
                cleared.append(name(f))
        except Exception as e:  # noqa: BLE001 - one batch's trouble must not stop the others or the record (finding N10)
            b = name(f)
            conflicts.append(f"{b} (folder {folders.get(b)}): could not be dealt with ({type(e).__name__}): look at that folder and at _judging/rejected and "
                             "_judging/originals before running collect again")
finally:
    record = {"taken_after_two_judges_gave_the_same_reply_form": same_form,
              "rejected_files": sum(len(set_aside(b)) for b in names)}
    if stopped_twice:
        record["stopped_a_turn_without_a_line_twice"] = stopped_twice
    if old_record.get("accepted_in_spite_of_the_reply_form"):
        record["accepted_in_spite_of_the_reply_form"] = old_record["accepted_in_spite_of_the_reply_form"]  # written by an earlier version of this tool
    record_f.write_text(json.dumps(record, indent=1) + "\n")
print(f"letter {letter}: {len(batches)} batches; verdicts taken {len(done)}; to judge again {len(again)}; not judged yet {len(waiting)}; conflicts {len(conflicts)}; "
      f"files set aside so far {record['rejected_files']}")
if cleared:
    print(f"  leftovers of a judge (anything but the documents, the turn files, verdicts.jsonl and trouble.txt; or a trouble.txt without verdicts.jsonl) "
          f"moved out of {len(cleared)} folder{'s' if len(cleared) > 1 else ''} to _judging/originals/<batch>.left.<k>/, not opened (D3b)")
for line in notes:
    print(line)
for b, why in again.items():
    print(f"  {b} (folder {folders[b]}, to a fresh judge):", "; ".join(why[:6]) + (f"; and {len(why) - 6} more" if len(why) > 6 else ""))
if waiting:
    print("  not judged yet:", " ".join(f"{b} ({folders[b]})" for b in waiting))
for c in conflicts:
    print("  CONFLICT:", c)
for s in stops:
    print(s)
if again:
    print("TO_JUDGE_AGAIN", " ".join(folders[b] for b in again))
sys.exit(1 if conflicts or stops else 0 if not again and not waiting else 2)
