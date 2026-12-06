"""Give each reference calculator, reconciler and comparer a folder of its own, and take its work back.

    numbers_inbox.py calc              <run_root> <inbox_root> <A|B>
    numbers_inbox.py calc-collect      <run_root> <inbox_root> <A|B> [--replace <batch>[,<batch>...]]
    numbers_inbox.py reconcile         <run_root> <inbox_root>
    numbers_inbox.py reconcile-collect <run_root> <inbox_root>
    numbers_inbox.py compare           <run_root> <inbox_root>
    numbers_inbox.py compare-collect   <run_root> <inbox_root> --python PATH

`<run_root>` holds what every configuration answered, the key of the judges' blinded ids, the other calculator's
programs and the other comparers' batches. None of these agents is given a path into it. Each gets a folder under
<inbox_root> that holds its batch (`turns.jsonl`; for a comparer, whose turns are long, one turn per file:
`turns/01.json, 02.json, ...`, laid out over many short lines), the documents it reads (reference_instructions.md;
PLAN_CALCULATION.md for those who write or read programs), the runner its programs go through (`refrun.py`) and, for the
reconcilers and comparers, copies of the programs they need (a comparer's are named by the number of its turn file,
`programs/01.py, ...`, not by the question). Both roots are resolved first. An argument the mode does not take, a flag
without its value, or one more word than the mode takes, is an error.

The inbox roots. Each mode that makes folders (calc, reconcile, compare) refuses an inbox root that is the run's folder or
lies inside or around it, and one that equals, holds or lies inside the inbox root recorded for another side, role or
judge's letter (every `inbox_*.json` of `_numbers` and `_judging`; a record that does not parse or names no inbox root is
a refusal that names the file); it also refuses an inbox root other than the one already recorded for the same side or
role (move that record away to give those folders up). It records the inbox root, the batches, the hashes of the
documents and of every batch file in `_numbers/inbox_<calc_A|calc_B|reconcile|compare>.json`, with the sha256 of the
current runner (`refrun_sha256`) and the batches whose folder was given the current runner in place of an earlier one
(`refrun_replaced_in`, kept from run to run).

A folder that is already there is kept when it holds the same turns. Before anything is made, every folder kept is
checked: one that holds other turns, or a document (reference_instructions.md, PLAN_CALCULATION.md) that is not the
registered text byte for byte, is a refusal (exit 1, nothing made or written). The documents are never replaced. Its
`refrun.py` is replaced by the current runner when it differs (folders made by an earlier version of this tool hold an
earlier runner); how many were replaced is printed. Every collecting mode refuses an inbox root that is not the one
recorded for it, and refuses (exit 1, before anything is taken) when a batch folder no longer holds the batch as it
stands now (the batch file was written again after the folders were made: make the folders again) or holds a document
that is not the registered text.

What an agent writes there is checked before it is copied into `<run_root>/_numbers`:

- calc-collect: refused once `_numbers/reference_fixed.json` exists (with --replace too). For every turn of a batch,
  either a program (`out/<id>.py`) or a note (`out/<id>.json` holding a `no_reference` sentence). A turn is taken only
  from the last batch that holds it (a turn sent back to a fresh calculator, in a second-round batch `ref_X9N`, is never
  taken again from its first batch). A program the runner would refuse (it names the tool's own code), or whose source
  names a batch folder of the calculator's inbox root (it would depend on the folder it was written in; the path as
  resolved, as given on the command line, and on macOS without /private), is moved out of the calculator's folder to
  `_numbers/rejected/<batch>.<id>.<k>.py` (what an earlier version of this tool left in `out/_set_aside/` is moved there
  the same way) and its turn is to be done again; a turn with neither is to be done. Such turns are listed in the
  batch's `todo.json` with one neutral reason ("do this turn (again): a program worked out from the price files alone,
  or a note"), the batch is printed after TO_DO_AGAIN, and the folder's `refrun.py` is replaced by the current runner
  when it differs, so that the fresh calculator works with the runner the programs will be judged with (noted in the
  record). A program or note that differs from the one taken earlier for the same turn is not taken: its batch is
  printed after its own label DIFFERS (exit 2; no todo.json is written for it, since no fresh calculator is needed),
  with the advice: `--replace <batch>` if the calculator's later version is to stand, or move the later file out of
  `out/`. `--replace` names the batches it applies to (`--replace A07` or `--replace A07,A12`, each a batch of the side
  being collected; a bare --replace, or a batch of the other side, is an error); in those batches a differing file
  replaces the earlier one, of either kind. How many of the replaced files are of turns in a reconcilers' list is
  printed (a decision made on the earlier file no longer counts), and how many of the replaced turns have a decision
  line in any `reconciled_*.jsonl` (those decisions no longer hold and the turns will be listed again). A calculator's
  `trouble.txt` is moved out of every batch folder gone through to `_numbers/originals/<batch>.trouble.<k>.txt`, so
  that a fresh calculator never finds an earlier one's note. Writes `_numbers/collect_calc_<side>.json`: {"complete",
  "taken", "again", "differs", "waiting", "programs", "notes"}, the last two being what `calc_<side>/` holds for the
  side's turns after this run; complete only when no batch is to do again, differs, is waiting or could not be dealt
  with. A program that finds its folder some other way (a relative path, `__file__`) is not caught here;
  numbers_reconcile.py runs every program from `calc_<side>/`, where it then fails.
- reconcile: every row of each reconcilers' list must carry `A_sha256` and `B_sha256` (written by numbers_reconcile.py:
  the sha256 of each side's program, or note when it has none), and they must still be the hashes of the files in
  `calc_A/`, `calc_B/`; otherwise the list is out of date and nothing is made. The rows' fields `A_ran`, `A_refused`,
  `A_runs_with_a_period`, `A_state`, `A_sha256` (and B's), `same_figures_over_the_whole_history` and
  `same_figures_over_the_test_period` are passed through to the reconciler's `turns.jsonl`.
- reconcile-collect: one decision per turn, `use` A, B or none, and never a program that did not run, does not run with
  the period and keep to it, or was refused. The copies in the reconciler's `A/` and `B/` must still have the hashes
  of the list (if one was changed or removed the file is set aside and the copies are put back). Every decision line
  taken is written with `A_sha256` and `B_sha256` copied from that turn's row of the list the folder was made from
  (the agent's own values for those keys, if any, are overwritten): a decision holds only for those two files.
- compare: requires `_numbers/reference_fixed.json`, a reference.json with the hash recorded there, every program of
  reference.json at `reference_programs/<qid>.py` with the sha256 reference.json gives it, `packets_meta.json` made from
  that reference.json and every `cmp_NN.jsonl` with the hash packets_meta.json gives it. A row's `reference_program` is
  resolved against `_numbers`; the bytes copied are the ones whose hash was checked.
- compare-collect: `--python PATH` is required, and before anything else that interpreter must be able to import what
  the calculators' interpreter has (`refcheck.interpreter_problem`); otherwise its sentence is printed and nothing is
  taken (exit 1). Then the same checks of the reference set. Then, per batch: the copies in the comparer's `programs/`
  must still have the reference's sha256 (if one was changed or removed the batch is set aside and the copies are put
  back); one mark per turn, among the six of the instructions. Every turn of a comparer has a reference program, so
  `no_reference` from a comparer is taken only with a note that begins `REFERENCE FAILED`, followed by the end of the
  note or by white space, then optionally `--start YYYY-MM-DD` and `--end YYYY-MM-DD` in that order (each with two plain
  hyphens, a real date, each once, set apart by white space, in any case), then the explanation, which may begin with
  any mark (a dash of any kind, also `--` followed by white space or the end; a colon; a comma; a bracket) and may name
  --start or --end in words (D2a in full). These are faults of form, and nothing is run for them: (a) a mark or a letter
  right after FAILED, a date that is not a real date, a bound given twice, the bounds in the other order, another
  `--word` or `--start=...` where a bound stands; (b) `--start` or `--end` followed by a digit (after white space, `=`
  or `:`) in the explanation; (c) anywhere after the words, start or end written with one hyphen or another dash-like
  mark (an en or em dash, a minus sign, a non-breaking hyphen ...) instead of two plain hyphens and followed by a digit,
  or, for a bound not given in the form asked, with dash marks of any kind (two plain hyphens too) set apart from the
  word by white space and followed by a digit (`-- end 2021-06-30`); (d) fewer than two bounds in the form asked and a
  date written YYYY-MM-DD or YYYY/MM/DD anywhere in the explanation (`--start 2021-01-04 to 2021-06-30`, `end, 2021-06-30`);
  (e) one bound in the form asked and, in the explanation, the bare word of the other (start or end) followed by a date
  written YYYY-MM-DD or YYYY/MM/DD (`--start 2021-01-04 end 2021-06-30`): without (c) and (e) such a note would be read
  with one bound only and the program run over another period than the comparer's. For each the batch goes
  to a fresh comparer, and what is printed says it is the form of a REFERENCE FAILED note, with the kind of fault.
  Bounds are taken as given, also when the start is after the end; with no bound at all (and none of these faults) the
  program is run over its default period. The reference program is run again through refrun.py with exactly those
  bounds: if it runs (an object, and not a period outside the bounds) the batch goes to a fresh comparer; if it fails
  (it does not run, prints no object, or prints a period outside the bounds), the same program is first run with the
  same interpreter over the test period (`refcheck.PERIOD`), where it ran when the set was fixed. If it fails there too,
  the interpreter or the price files are at fault, not the reference: the tool stops (exit 1), takes nothing more (the
  batches taken before stay taken, and the record file is written) and says that a reference program that ran when the
  set was fixed does not run now. A run that does not end within the time allowed (600 seconds), twice
  (`refcheck.OutOfTime`, D2c), is a stop of its own: it is not known to be the program's failure, so it is never
  recorded as a reference failure and never sends the file to a fresh comparer; nothing of that batch is taken, no
  further batch is gone through, the record file is written, and what is printed says to run the tool again on a quiet
  machine and, if it happens again, to decide it in the scoring log (exit 1). Otherwise the mark is taken and the turn
  recorded under `reference_failed_over_the_stated_period` (with the bounds and how it failed) and, under the old name,
  `no_reference_accepted_from_a_comparer`. A `no_reference` whose note does not begin REFERENCE FAILED sends the batch
  to a fresh comparer. Notes that begin `ALTERNATIVE:` or `ALSO-FINE READING NOT IN THE REFERENCE` (leading spaces and
  case ignored) are listed under `compared_with_an_alternative` and `also_fine_reading_not_in_the_reference`; their
  marks stand as given. All four lists are in `_numbers/collect_compare.json`. There is no --accept-no-reference any
  more: giving it is an error.

A reconciler's or comparer's file that is taken is copied into `_numbers` and moved out of the agent's folder to
`_numbers/originals/<batch>.jsonl` (with `<batch>.trouble.txt` if the agent left a trouble.txt); one that fails is not
copied; it is moved to `_numbers/rejected/<batch>.<k>.jsonl`, with its reasons in `<batch>.<k>.why.json` and the
folder's trouble.txt, if there is one, in `<batch>.<k>.trouble.txt`, and the folder's `refrun.py` is replaced by the
current runner when it differs: a fresh agent never finds an earlier agent's note there. A folder that holds no file
from its reconciler or comparer (not done yet, or taken on an earlier run) has its trouble.txt, if any, moved to
`_numbers/originals/<batch>.trouble.<k>.txt`, as calc-collect does; how many is printed. And as decision D3b does for
the judges: in every reconciler's and comparer's folder gone through (taken, set aside, not done yet, taken earlier),
whatever the agent left besides what this tool put there (the documents, refrun.py, the turns, the copies of the
programs), its own file and its trouble.txt (a draft, a notes file, a script, a cache folder, a file added beside the
programs) is moved, unopened, to `_numbers/originals/<batch>.left.<k>/`; how many folders had any is printed. So a
folder handed to a fresh reconciler or comparer holds no file but those the tool put there. (Limits, stated and not
corrected: names are compared as written, so an agent's file whose name differs from the one asked only in capitals is
moved away as a leftover and the batch is not done yet; a leftover that cannot be moved leaves its batch not dealt
with, exit 1, until it is removed by hand; and in a folder with no file from its agent a copy of a program or the
runner that the agent changed stays as it left it: the copies are put back only when a file is set aside.) (A file added to a comparer's
`turns/` whose name ends in .json is not a leftover: the folder then no longer holds its batch, which is a refusal
before anything is taken.) A calculator's files stay in
its `out/` (a later version is compared with them), apart from the programs set aside as above; what else a
calculator left in its folder stays too (a fresh calculator of the same batch is told to write afresh without reading
it: a stated limit). What is printed is
counts, names of batches, folders and the calculators' files, and reasons of form only: a reason that depends on a mark
is only in the .why.json file, and the printed line says "N lines need a fresh comparer". A reconciler's or comparer's
file that is not UTF-8 text is a fault of form (set aside, to a fresh agent), as a judge's is; that is then the one
reason given about its lines. A collected file that differs from the one already taken for the same batch is a
conflict: every batch is gone through, then the tool exits 1. Every collecting mode (calc-collect, reconcile-collect,
compare-collect) also goes on when something goes wrong while one batch is dealt with (a file that cannot be read, a
folder in place of the file): that batch is printed as `CONFLICT: <batch>: could not be dealt with (<kind of error>)`,
the other batches are dealt with, and the record is written in any case (`collect_calc_<side>.json`, which is then not
complete; the runner's note in the inbox record; `collect_compare.json`, so that the lists of a batch taken in that run
are never lost: a batch once taken is never gone through again), then exit 1.

Exit 0: everything taken; 2: batches to do again, that differ, or not done yet (named); 1: a refusal, a conflict, or the
stops of compare-collect described above."""
import datetime
import hashlib
import json
import os
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import refcheck  # noqa: E402
from refrun import names_the_tool  # noqa: E402

MARKS = ("same", "close", "different", "withheld", "no_reference", "no_answer")
MODES = ("calc", "calc-collect", "reconcile", "reconcile-collect", "compare", "compare-collect")
HERE = Path(__file__).resolve().parent
DOC = HERE.parent / "eval" / "reference_instructions.md"
CONVENTIONS = HERE.parents[1] / "PLAN_CALCULATION.md"
RUNNER = HERE / "refrun.py"
DO_AGAIN = "do this turn again: a program worked out from the price files alone, or a note"
DO = "do this turn: a program worked out from the price files alone, or a note"

if "--accept-no-reference" in sys.argv:
    sys.exit("--accept-no-reference is gone: a comparer's no_reference is taken only with a note beginning "
             "REFERENCE FAILED --start YYYY-MM-DD --end YYYY-MM-DD, after the reference program has been run again with those "
             "bounds and failed there (compare-collect does that by itself).")
if len(sys.argv) < 4 or sys.argv[1] not in MODES:
    sys.exit(__doc__)
mode, root, inbox = sys.argv[1], Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve()
FLAGS = {"calc-collect": {"--replace"}, "compare-collect": {"--python"}}.get(mode, set())  # each takes one value
positional, given_flags = [], {}
_rest, _k = sys.argv[4:], 0
while _k < len(_rest):
    _x = _rest[_k]
    if _x.startswith("--"):
        if _x not in FLAGS:
            sys.exit(f"{mode} does not take {_x}.")
        if _k + 1 >= len(_rest) or _rest[_k + 1].startswith("--"):
            sys.exit(f"{_x} takes a value: " + ("--replace <batch>[,<batch>...], the batches whose differing files are to stand."
                                                 if _x == "--replace" else "--python PATH, the interpreter the calculators were given."))
        given_flags.setdefault(_x, []).append(_rest[_k + 1])
        _k += 2
    else:
        positional.append(_x)
        _k += 1
if mode.startswith("calc") and (len(positional) != 1 or positional[0] not in ("A", "B")):
    sys.exit("calc and calc-collect take the side, A or B, and nothing more" + (" (to name batches, write --replace <batch>)." if mode == "calc-collect" else "."))
if not mode.startswith("calc") and positional:
    sys.exit(f"{mode} takes the run's folder and the inbox root, and nothing more: {' '.join(positional)} is one word too many.")
N = root / "_numbers"
if not N.is_dir():
    sys.exit(f"{N} is not there: give the run's folder.")
if inbox == root or root in inbox.parents or inbox in root.parents:
    sys.exit("The folders must be apart from the run's folder (not inside it, nor around it).")
side = positional[0] if mode.startswith("calc") else None
NAME = f"calc_{side}" if side else mode.split("-")[0]  # calc_A, calc_B, reconcile, compare
RECORD = N / f"inbox_{NAME}.json"


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def rows(f: Path) -> list[dict]:
    return [json.loads(x) for x in f.read_text().splitlines() if x.strip()]


def note(p: Path) -> str | None:
    try:
        v = json.loads(p.read_text())
    except Exception:  # noqa: BLE001
        return None
    w = v.get("no_reference") if isinstance(v, dict) else None
    return w.strip() if isinstance(w, str) and w.strip() else None


def pages(turns: list, one_file_per_turn: bool) -> dict:
    if one_file_per_turn:
        return {f"turns/{n:02d}.json": json.dumps(t, indent=1, ensure_ascii=False, default=str) + "\n" for n, t in enumerate(turns, 1)}
    return {"turns.jsonl": "\n".join(json.dumps(t, default=str) for t in turns) + "\n"}


def holds(d: Path, turns: list, one_file_per_turn: bool = False) -> bool:
    """Does the folder hold exactly these turns, as they would be written now?"""
    pg = pages(turns, one_file_per_turn)
    there = {k: (d / k).read_text() for k in pg if (d / k).exists()}
    return there == pg and (not one_file_per_turn or len(list((d / "turns").glob("*.json"))) == len(pg))


def documents_differ(d: Path, documents: tuple) -> bool:
    """Is one of the documents in the folder missing, or not the registered text byte for byte?"""
    return any(not (d / doc.name).is_file() or (d / doc.name).read_bytes() != doc.read_bytes() for doc in documents)


def refuse_documents(bad: list, documents: tuple) -> None:
    if bad:
        sys.exit(f"{len(bad)} folders hold a document ({', '.join(doc.name for doc in documents)}) that is not the registered "
                 f"text: {' '.join(bad)}. Documents are never replaced by this tool; nothing was made, taken or written. "
                 "Find out how it was changed; then copy the registered text back into those folders, or move them away and "
                 "make them again.")


def runner_given(d: Path) -> bool:
    """Put the current refrun.py into an agent's folder when the one there differs (or is missing). True when it did."""
    if (d / "refrun.py").is_file() and (d / "refrun.py").read_bytes() == RUNNER.read_bytes():
        return False
    shutil.copyfile(RUNNER, d / "refrun.py")
    return True


def check_kept(spec: list, documents: tuple) -> None:
    """For the modes that make folders, before anything is made: every folder already there must hold its batch as it
    would be written now, and the registered documents. spec: [(folder, turns, one file per turn)]."""
    other = [d.name for d, turns, one in spec if d.exists() and not holds(d, turns, one)]
    if other:
        sys.exit(f"{len(other)} folders exist and do not hold their batch as it would be written now: {' '.join(other)}. "
                 "Nothing was made: use a new inbox root, or move those folders away.")
    refuse_documents([d.name for d, _, _ in spec if d.exists() and documents_differ(d, documents)], documents)


def read_record(f: Path) -> dict:
    try:
        v = json.loads(f.read_text())
    except Exception:  # noqa: BLE001
        sys.exit(f"{f.parent.name}/{f.name} does not parse: it records an inbox root, and every one is compared with this one. "
                 "Nothing was done.")
    if not isinstance(v, dict) or not isinstance(v.get("inbox"), str) or not v["inbox"]:
        sys.exit(f"{f.parent.name}/{f.name} names no inbox root: it records one, and every one is compared with this one. Nothing was done.")
    return v


def recorded_inboxes() -> dict:
    """{'_numbers/inbox_calc_A.json': resolved inbox root, ...} for every record of this run."""
    out = {}
    for d in (N, root / "_judging"):
        for f in sorted(d.glob("inbox_*.json")) if d.is_dir() else []:
            out[f"{d.name}/{f.name}"] = Path(read_record(f)["inbox"]).resolve()
    return out


def apart() -> None:
    """For the modes that make folders: an inbox root of its own, apart from every other side's, role's and letter's."""
    own = f"_numbers/{RECORD.name}"
    for k, p in recorded_inboxes().items():
        if k == own:
            if p != inbox:
                sys.exit(f"{k} records another inbox root for {NAME}: give that one (or, to give up its folders, move {k} away first).")
        elif p == inbox or p in inbox.parents or inbox in p.parents:
            sys.exit(f"This inbox root is the one recorded in {k}, or lies inside it, or holds it: give every side, role and "
                     "letter an inbox root of its own, apart from the others.")


def recorded() -> dict:
    """For the collecting modes: the record of the folders, which must name this inbox root."""
    if not RECORD.exists():
        sys.exit(f"{RECORD.name} is missing: no folders were made for {NAME} with this tool.")
    rec = read_record(RECORD)
    if Path(rec["inbox"]).resolve() != inbox:
        sys.exit(f"This is not the inbox root recorded in {RECORD.name}: collect from the one the folders were made in.")
    return rec


def fresh(rec: dict, batches: list, documents: tuple) -> None:
    """Refuse when a batch folder does not hold the batch as it stands now, or holds a document that is not the
    registered text. batches: [(name, batch file, turns, one file per turn)]."""
    hashes = rec.get("batches_sha256") or {}
    stale = [b for b, f, turns, one in batches if (inbox / b).exists()
             and (not holds(inbox / b, turns, one) or (b in hashes and hashes[b] != sha(f.read_bytes())))]
    if stale:
        sys.exit(f"{len(stale)} batch folders do not hold their batch as it stands now (the batch was written again after the "
                 f"folders were made): {' '.join(stale)}. Nothing was taken. Move those folders away and make them again.")
    refuse_documents([b for b, _, _, _ in batches if (inbox / b).exists() and documents_differ(inbox / b, documents)], documents)


def note_runner(rec: dict, replaced: list) -> dict:
    """The record's fields for the runner: its current sha256, and every batch given it in place of an earlier one."""
    return {"refrun_sha256": sha(RUNNER.read_bytes()), "refrun_replaced_in": sorted(set(rec.get("refrun_replaced_in") or []) | set(replaced))}


def update_record(replaced: list) -> None:
    """After a collecting mode put the current runner into some folders: say so in the record."""
    if replaced:
        rec = read_record(RECORD)
        RECORD.write_text(json.dumps({**rec, **note_runner(rec, replaced)}, indent=1) + "\n")
        print(f"refrun.py replaced by the current runner in {len(replaced)} folders: {' '.join(replaced)}")


def record(made: int, kept: int, batches: list, docs: tuple, replaced: list) -> None:
    old = read_record(RECORD) if RECORD.exists() else {}
    RECORD.write_text(json.dumps({"inbox": str(inbox), "batches": batches,
                                  "documents_sha256": {d.name: sha(d.read_bytes()) for d in docs},
                                  "batches_sha256": {b: sha(f.read_bytes()) for b, f in batches_files.items()},
                                  **note_runner(old, replaced)}, indent=1) + "\n")
    print(f"{NAME}: {len(batches)} batches; folders made {made}, already there {kept}; refrun.py replaced by the current runner "
          f"in {len(replaced)} of those already there" + (f": {' '.join(replaced)}" if replaced else ""))


def make_folder(d: Path, turns: list, docs: tuple, one_file_per_turn: bool = False) -> None:
    d.mkdir(parents=True)
    if one_file_per_turn:
        (d / "turns").mkdir()
    for k, text in pages(turns, one_file_per_turn).items():
        (d / k).write_text(text)
    for doc in docs:
        shutil.copyfile(doc, d / doc.name)


def free(p: Path) -> Path:
    """p, or p with .2, .3 ... before its suffix when p is taken."""
    k = 2
    out = p
    while out.exists():
        out = p.with_name(f"{p.stem}.{k}{p.suffix}")
        k += 1
    return out


def set_aside(src: Path, b: str, why: dict | None = None) -> bool:
    """Move a file that is not taken to rejected/<b>.<k>.jsonl, with its reasons and the folder's trouble.txt; give the
    folder the current runner. True when the runner was replaced."""
    (N / "rejected").mkdir(exist_ok=True)
    k = 1
    while (N / "rejected" / f"{b}.{k}.jsonl").exists():
        k += 1
    shutil.move(str(src), str(N / "rejected" / f"{b}.{k}.jsonl"))
    if why is not None:
        (N / "rejected" / f"{b}.{k}.why.json").write_text(json.dumps(why, indent=1) + "\n")
    tr = src.parent / "trouble.txt"
    if tr.exists():
        shutil.move(str(tr), str(free(N / "rejected" / f"{b}.{k}.trouble.txt")))
    return runner_given(src.parent)


def keep_original(src: Path, b: str) -> None:
    """Move a file that was taken out of the agent's folder, with its trouble.txt if there is one."""
    (N / "originals").mkdir(exist_ok=True)
    shutil.move(str(src), str(free(N / "originals" / f"{b}.jsonl")))
    tr = src.parent / "trouble.txt"
    if tr.exists():
        shutil.move(str(tr), str(free(N / "originals" / f"{b}.trouble.txt")))


def trouble_away(d: Path, b: str) -> bool:
    """M02: a reconciler's or comparer's trouble.txt in a folder with no output file leaves the folder, to
    originals/<b>.trouble.<k>.txt (as calc-collect does): a fresh agent must never find it there. True when it moved one."""
    tr = d / "trouble.txt"
    if not tr.exists():
        return False
    (N / "originals").mkdir(exist_ok=True)
    k = 1
    while (N / "originals" / f"{b}.trouble.{k}.txt").exists():
        k += 1
    shutil.move(str(tr), str(N / "originals" / f"{b}.trouble.{k}.txt"))
    return True


def leftovers_away(d: Path, b: str, keep: dict) -> bool:
    """What D3b does for the judges, for the reconcilers and comparers (decided after round 4): everything an agent left
    in its folder besides what this tool put there, its own file and its trouble.txt (dealt with apart) leaves the
    folder, unopened, to originals/<b>.left.<k>/: a fresh agent must never find an earlier agent's work on the same
    turns there. keep: {a name at the folder's top: None for a file, or the set of names that folder may hold}. A name
    of keep that is a link is left alone. True when anything was moved."""
    if not d.is_dir() or d.is_symlink():
        return False
    out = []
    for p in sorted(d.iterdir()):
        if p.name not in keep:
            out.append((p, p.name))
        elif keep[p.name] is not None and p.is_dir() and not p.is_symlink():
            out += [(q, f"{p.name}/{q.name}") for q in sorted(p.iterdir()) if q.name not in keep[p.name]]
    if not out:
        return False
    (N / "originals").mkdir(exist_ok=True)
    k = 1
    while os.path.lexists(N / "originals" / f"{b}.left.{k}"):
        k += 1
    for p, rel in out:
        to = N / "originals" / f"{b}.left.{k}" / rel
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(p), str(to))
    return True


LEFT = ("leftovers of {who} (anything in a folder but what this tool put there, the agent's file and trouble.txt) moved out of "
        "{n} folders to _numbers/originals/<batch>.left.<k>/, not opened")
NOT_UTF8 = "the file is not UTF-8 text"  # when it is given, it is the one reason about the file's lines (E3)


def object_lines(src: Path, ids: set, bad: list) -> tuple[dict, list]:
    """The lines of a file that are objects for a turn of the batch: {id: object} and the lines kept, in order."""
    got, keep = {}, []
    try:
        text = src.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        bad.append(NOT_UTF8)
        return got, keep
    for n, x in enumerate(text.splitlines(), 1):
        x = x.strip()
        if not x:
            continue
        try:
            v = json.loads(x)
        except (ValueError, RecursionError):
            v = None
        if not isinstance(v, dict):
            if x.startswith("{"):
                bad.append(f"line {n} does not parse")
            continue
        if not isinstance(v.get("id"), str) or v["id"] not in ids:
            bad.append(f"line {n}: its id is not a turn of this batch")
            continue
        if v["id"] in got:
            if got[v["id"]] != v:
                bad.append(f"line {n}: the turn is given a second, different line")
            continue
        got[v["id"]] = v
        keep.append((n, v, x))
    return got, keep


def finish(done: list, again: dict, waiting: list, what: str, conflicts: list | None = None, differs: dict | None = None,
           stop: str | None = None, errors: list | None = None) -> None:
    print(f"{what}: taken {len(done)}; to do again {len(again)}" + (f"; differ {len(differs)}" if differs is not None else "")
          + f"; not done yet {len(waiting)}")
    for b, why in again.items():
        print(f"  {b}:", "; ".join(why[:6]) + (f"; and {len(why) - 6} more" if len(why) > 6 else ""))
    if waiting:
        print("  not done yet:", " ".join(waiting))
    if again:
        print("  TO_DO_AGAIN", " ".join(again))
    if differs:
        for b, ids in differs.items():
            print(f"  {b}: {len(ids)} programs or notes differ from the ones taken earlier and were NOT taken: {' '.join(ids[:20])}")
        print("  DIFFERS", " ".join(differs))
        print("  For each batch under DIFFERS: if the calculator's later version is to stand, run calc-collect again with "
              "--replace <batch>; otherwise move the later file out of the batch's out/ folder. No fresh calculator is needed for it.")
    for e in errors or []:
        print(f"  CONFLICT: {e}: look at the folder (a file that cannot be read, a folder in place of the file), then run this again")
    if stop:
        print(stop)
        sys.exit(1)
    if errors and not conflicts:
        sys.exit(1)
    if conflicts:
        print(f"  {len(conflicts)} batches were written again and differ from the file already taken (nothing of theirs was "
              f"taken; move one of the two away): {' '.join(conflicts)}")
        sys.exit(1)
    sys.exit(0 if not again and not waiting and not differs else 2)


def fixed_reference() -> dict:
    """reference.json, after checking it against reference_fixed.json and every program against reference.json."""
    fx = N / "reference_fixed.json"
    if not fx.exists():
        sys.exit("The reference set is not fixed (no _numbers/reference_fixed.json): finish steps 2 to 4 (numbers_reconcile.py) first.")
    fixed = json.loads(fx.read_text())
    raw = (N / "reference.json").read_bytes() if (N / "reference.json").exists() else b""
    if not raw or sha(raw) != fixed.get("reference_sha256"):
        sys.exit("reference.json does not have the sha256 recorded in reference_fixed.json: the reference set was changed after it was fixed.")
    ref = json.loads(raw)
    home = (N / "reference_programs").resolve()
    bad = []
    for q, r in ref.items():
        if not r.get("program"):
            continue
        p = (N / r["program"]).resolve()
        if r["program"] != f"reference_programs/{q}.py" or p.parent != home or not p.is_file() or sha(p.read_bytes()) != r.get("sha256"):
            bad.append(q)
    if bad:
        sys.exit(f"{len(bad)} reference programs are not at reference_programs/<qid>.py with the sha256 reference.json gives them: "
                 f"{' '.join(sorted(bad)[:20])}. The reference set was changed after it was fixed.")
    return ref


def checked_program(ref: dict, rp) -> tuple[str, bytes]:
    """A comparer's row's reference_program: its qid and the bytes whose hash reference.json gives."""
    q = Path(rp).stem if isinstance(rp, str) else None
    if q not in ref or ref[q].get("program") != rp:
        sys.exit(f"A row of a comparers' batch names a reference program that reference.json does not give ({rp!r}): write the batches again with numbers_packets.py.")
    data = (N / rp).read_bytes()
    if sha(data) != ref[q]["sha256"]:
        sys.exit(f"{rp} does not have the sha256 reference.json gives it.")
    return q, data


def comparer_batches(ref: dict) -> list:
    """[(name, file, rows as given to the comparer, [(copy name, qid, bytes)])] for every cmp_NN.jsonl, after checking them."""
    meta_f = N / "packets_meta.json"
    if not meta_f.exists():
        sys.exit("packets_meta.json is missing: write the comparers' batches with numbers_packets.py.")
    meta = json.loads(meta_f.read_text())
    if meta.get("reference_sha256") != sha((N / "reference.json").read_bytes()):
        sys.exit("packets_meta.json was not made from this reference.json: write the comparers' batches again with numbers_packets.py.")
    hashes = meta.get("batches_sha256") or {}
    out = []
    for f in sorted(N.glob("cmp_*.jsonl")):
        b = f.stem
        if hashes.get(b) != sha(f.read_bytes()):
            sys.exit(f"{f.name} is not the batch numbers_packets.py wrote (its sha256 is not the one in packets_meta.json).")
        given, copies = [], []
        for n, t in enumerate(rows(f), 1):
            q, data = checked_program(ref, t.get("reference_program"))
            name = f"{n:02d}.py"
            copies.append((name, q, data))
            given.append({**t, "reference_program": str(inbox / b / "programs" / name)})
        if len({q for _, q, _ in copies}) < len(copies):
            sys.exit(f"{b} holds the same question twice: write the comparers' batches again with numbers_packets.py.")
        out.append((b, f, given, copies))
    return out


# A comparer's REFERENCE FAILED note (D2, D2a in full): the words, then the end of the note or white space; then,
# optionally, --start D and --end D in that order, each set apart by white space; then the explanation, which may begin
# with any mark (a dash of any kind, also -- followed by white space or the end) and may name --start or --end in words.
WORDS = re.compile(r"\s*reference\s+failed", re.I)
BOUND = re.compile(r"\s+--(start|end)\s+(\d{4}-\d{2}-\d{2})(?![\w/-])", re.I)
FORM = "REFERENCE FAILED --start YYYY-MM-DD --end YYYY-MM-DD"
DASHES = "\\-\u00ad\u2010\u2011\u2012\u2013\u2014\u2015\u2212\u2e3a\u2e3b\ufe58\ufe63\uff0d"  # a hyphen and the marks like it
AGAIN = re.compile(rf"(?<![\w{DASHES}])--(start|end)(?!\w)[\s=:]*\d", re.I)  # (b) a bound in the explanation
OTHER_DASH = re.compile(rf"(?<![\w{DASHES}])([{DASHES}]+)(start|end)(?!\w)[\s=:]*\d", re.I)  # (c) when the marks are not "--"
SPACED = re.compile(rf"(?<![\w{DASHES}])[{DASHES}]+\s+(start|end)(?!\w)[\s=:]*\d", re.I)  # (c) dash marks, white space, the word (of a bound not read), a digit
BARE = re.compile(r"(?<!\w)(start|end)(?!\w)[\s=:]*\d{4}([-/])\d{2}\2\d{2}(?!\d)", re.I)  # (e) the bare word followed by a date
A_DATE = re.compile(r"(?<!\d)\d{4}([-/])\d{2}\1\d{2}(?!\d)")  # (d) a calendar date written YYYY-MM-DD or YYYY/MM/DD


def reference_failed_note(text) -> tuple[str, dict | None, str | None]:
    """("not", None, None): the note does not begin with the words REFERENCE FAILED. ("form", None, what is wrong): it
    does, and goes on in another form than the one asked (D2a in full: (a) at the words or where a bound stands, (b) a
    bound given again in the explanation, (c) start or end written with other marks than two plain hyphens, or (for a
    bound not read) with dash marks set apart from the word by white space, and followed by a digit, (d) fewer than two
    bounds in the form asked and a date in the explanation, (e) one bound in the form asked and the bare word of the other followed by a date in the
    explanation). ("ok", {"start": D | None, "end": D | None}, None): the bounds as given (a start after the end
    included; neither when the note gives no bound)."""
    m = WORDS.match(text) if isinstance(text, str) else None
    if not m:
        return "not", None, None
    rest = text[m.end():]
    if rest and not rest[0].isspace():
        return "form", None, "a mark or a letter right after the word FAILED"
    got, order, pos = {}, [], 0
    while (b := BOUND.match(rest, pos)) is not None:
        k, v = b.group(1).lower(), b.group(2)
        try:
            datetime.date.fromisoformat(v)
        except ValueError:
            return "form", None, "a bound whose date is not a real date"
        if k in got:
            return "form", None, "a bound given twice"
        got[k] = v
        order.append(k)
        pos = b.end()
    tail = rest[pos:]
    nxt = re.match(r"\s*--(?=[\w=])(start|end)?", tail, re.I)  # "--" then white space, a mark or the end: the explanation begins
    if nxt:
        k = (nxt.group(1) or "").lower()
        if k and k in got:
            return "form", None, "a bound given twice"
        return "form", None, ("a bound whose date is not written YYYY-MM-DD, or not set apart by white space" if k
                              else "something other than --start or --end where a bound stands")
    if AGAIN.search(tail):
        return "form", None, "a bound given again, or after the explanation has begun (--start or --end followed by a date)"
    if any(m.group(1) != "--" for m in OTHER_DASH.finditer(rest)):
        return "form", None, "a bound in another form (start or end written with one hyphen or another dash, not two plain hyphens)"
    if any(m.group(1).lower() not in got for m in SPACED.finditer(tail)):
        return "form", None, "a bound in another form (dash marks set apart from the word start or end by white space, for a bound not given in the form asked)"
    if got and any(m.group(1).lower() not in got for m in BARE.finditer(tail)):
        return "form", None, "a bound in another form (the word start or end followed by a date, for a bound not given in the form asked)"
    if len(got) < 2 and A_DATE.search(tail):
        return "form", None, ("a date and no bound in the form asked" if not got else
                              "a date in the explanation of a note that gives one bound only in the form asked")
    if order == ["end", "start"]:
        return "form", None, "the bounds in the other order (--start comes first)"
    return "ok", {"start": got.get("start"), "end": got.get("end")}, None


def begins(text, words: str) -> bool:
    return isinstance(text, str) and text.lstrip().upper().startswith(words.upper())


batches_files: dict = {}

# ------------------------------------------------------------------------------------------------------- the calculators
if mode == "calc":
    apart()
    docs = (DOC, CONVENTIONS, RUNNER)
    files = sorted(N.glob(f"ref_{side}*.jsonl"))
    spec = [(inbox / f.stem.replace("ref_", ""), rows(f), False) for f in files]
    check_kept(spec, (DOC, CONVENTIONS))
    made = kept = 0
    names, replaced = [], []
    for f, (d, turns, _) in zip(files, spec):
        names.append(d.name)
        batches_files[d.name] = f
        if d.exists():
            kept += 1
            if runner_given(d):
                replaced.append(d.name)
        else:
            make_folder(d, turns, docs)
            (d / "out").mkdir()
            made += 1
    record(made, kept, names, docs, replaced)
    sys.exit(0)

if mode == "calc-collect":
    if (N / "reference_fixed.json").exists():
        sys.exit("The reference set is fixed (_numbers/reference_fixed.json): nothing more is taken from the calculators, with --replace or without.")
    rec = recorded()
    batches = [(f.stem.replace("ref_", ""), f, rows(f)) for f in sorted(N.glob(f"ref_{side}*.jsonl"))]
    names = {b for b, _, _ in batches}
    replace = set()
    for v in given_flags.get("--replace", []):
        for b in (x.strip() for x in v.split(",")):
            if not b:
                sys.exit("--replace names batches separated by commas, with no empty name: --replace A07 or --replace A07,A12.")
            if b not in names:
                other = "B" if side == "A" else "A"
                sys.exit(f"--replace {b}: " + (f"that is a batch of side {other}; this run collects side {side}." if b.startswith(other)
                                                 else f"there is no batch {b} of side {side} (ref_{b}.jsonl).") + " Nothing was taken.")
            replace.add(b)
    fresh(rec, [(b, f, turns, False) for b, f, turns in batches], (DOC, CONVENTIONS))
    owner = {t["id"]: b for b, _, turns in batches for t in turns}  # a turn is taken only from the last batch that holds it
    dst = N / f"calc_{side}"
    dst.mkdir(exist_ok=True)
    # the batch folders of this inbox root, as a program could name them (macOS: /private/tmp is also /tmp)
    bases = {str(inbox)} | ({str(inbox)[len("/private"):]} if str(inbox).startswith("/private/") else set())
    if Path(sys.argv[3]).is_absolute():
        bases.add(str(Path(sys.argv[3])))
    own = {f"{x}/{b}" for x in bases for b, _, _ in batches}
    listed = {t.get("id") for f in N.glob("reconcile_*.jsonl") for t in rows(f)}  # turns in a reconcilers' list
    done, again, waiting, differs = [], {}, [], {}
    programs = notes = 0
    replaced_ids, runner_replaced, troubles = [], [], 0

    def taken(i: str) -> bool:
        return (dst / f"{i}.py").exists() or note(dst / f"{i}.json") is not None

    def trouble_out(d: Path, b: str) -> None:
        """A calculator's trouble.txt leaves the folder: a fresh calculator must never find it there."""
        global troubles
        tr = d / "trouble.txt"
        if tr.exists():
            (N / "originals").mkdir(exist_ok=True)
            k = 1
            while (N / "originals" / f"{b}.trouble.{k}.txt").exists():
                k += 1
            shutil.move(str(tr), str(N / "originals" / f"{b}.trouble.{k}.txt"))
            troubles += 1

    def program_away(src: Path, b: str, i: str) -> None:
        """M29: a program set aside leaves the calculator's folder, to _numbers/rejected/<b>.<i>.<k>.py, a place no
        agent's folder is made from: a fresh calculator never finds it in the folder it works in."""
        (N / "rejected").mkdir(exist_ok=True)
        k = 1
        while (N / "rejected" / f"{b}.{i}.{k}{src.suffix}").exists():
            k += 1
        shutil.move(str(src), str(N / "rejected" / f"{b}.{i}.{k}{src.suffix}"))

    def earlier_set_aside_out(d: Path, b: str) -> int:
        """M29: what an earlier version of this tool left in out/_set_aside/ leaves the folder the same way. How many."""
        sa = d / "out" / "_set_aside"
        if not sa.is_dir():
            return 0
        moved = 0
        for p in sorted(sa.iterdir()):
            program_away(p, b, p.name.split(".")[0])
            moved += 1
        sa.rmdir()
        return moved

    errors: list = []
    leftovers = 0
    try:
        for b, f, turns in batches:
            try:
                d = inbox / b
                ids = [t["id"] for t in turns if owner[t["id"]] == b]
                if d.exists():
                    trouble_out(d, b)
                    leftovers += earlier_set_aside_out(d, b)
                if not d.exists() or not any((d / "out" / f"{i}{x}").exists() for i in ids for x in (".py", ".json")):
                    # nothing written in this folder (yet): complete only if every turn was already taken
                    (done if all(taken(i) for i in ids) else waiting).append(b)
                    continue
                todo, diff = {}, []
                for i in ids:
                    prog, nt = d / "out" / f"{i}.py", d / "out" / f"{i}.json"
                    if prog.exists():
                        text = prog.read_text(errors="replace")
                        if names_the_tool(text) or any(o in text for o in own):
                            program_away(prog, b, i)
                            todo[i] = DO_AGAIN
                            continue
                        new, target, other = prog, dst / f"{i}.py", dst / f"{i}.json"
                    elif note(nt):
                        new, target, other = nt, dst / f"{i}.json", dst / f"{i}.py"
                    elif taken(i):
                        continue  # taken on an earlier round, and its file is no longer in the folder
                    else:
                        todo[i] = DO
                        continue
                    if not target.exists() and not other.exists():
                        shutil.copyfile(new, target)
                        programs, notes = programs + (target.suffix == ".py"), notes + (target.suffix == ".json")
                    elif target.exists() and not other.exists() and target.read_bytes() == new.read_bytes():
                        pass  # the same file, taken on an earlier run
                    elif b in replace:
                        if other.exists():
                            other.unlink()
                        shutil.copyfile(new, target)
                        replaced_ids.append(i)
                    else:
                        diff.append(i)
                rep = d / "out" / "report.jsonl"
                if rep.exists():
                    shutil.copyfile(rep, dst / f"report_ref_{b}.jsonl")
                if todo:
                    (d / "todo.json").write_text(json.dumps(todo, indent=1) + "\n")
                    if runner_given(d):
                        runner_replaced.append(b)
                    again[b] = [f"{len(todo)} of {len(ids)} turns to do or to do again (listed in its todo.json)"]
                elif (d / "todo.json").exists():
                    (d / "todo.json").unlink()
                if diff:
                    differs[b] = [f"{b}/{i}" for i in diff]
                if not todo and not diff:
                    done.append(b)
            except Exception as e:  # noqa: BLE001  (E2, as compare-collect: one batch's error never stops the others)
                errors.append(f"{b}: could not be dealt with ({type(e).__name__})")
    finally:
        ids_all = sorted(owner)
        n_prog = sum(1 for i in ids_all if (dst / f"{i}.py").exists())
        n_note = sum(1 for i in ids_all if not (dst / f"{i}.py").exists() and note(dst / f"{i}.json") is not None)
        (N / f"collect_calc_{side}.json").write_text(json.dumps({"complete": not again and not waiting and not differs and not errors,
                                                                 "taken": done, "again": sorted(again), "differs": sorted(differs),
                                                                 "waiting": waiting, "programs": n_prog, "notes": n_note}, indent=1) + "\n")
        update_record(runner_replaced)
    print(f"side {side}: taken now: programs {programs}, notes {notes}"
          + (f", replaced {len(replaced_ids)} (--replace {','.join(sorted(replace))})" if replace else "")
          + f"; calc_{side} holds programs {n_prog}, notes {n_note} of {len(ids_all)} turns")
    if replaced_ids and listed & set(replaced_ids):
        print(f"{len(listed & set(replaced_ids))} of the files replaced are of turns in a reconcilers' list: a decision made on the "
              "earlier file no longer counts (numbers_reconcile.py lists those turns again)")
    if replaced_ids:
        decided = {t.get("id") for f in N.glob("reconciled_*.jsonl") for t in rows(f)} & set(replaced_ids)
        if decided:
            print(f"{len(decided)} of the replaced turns had been decided by a reconciler: those decisions no longer hold and the "
                  "turns will be listed again")
    if troubles:
        print(f"trouble.txt moved out of {troubles} calculators' folders to _numbers/originals/")
    if leftovers:
        print(f"{leftovers} files left in out/_set_aside/ by an earlier version moved to _numbers/rejected/")
    finish(done, again, waiting, f"calculator batches of side {side}", differs=differs, errors=errors)

# ------------------------------------------------------------------------------------------------------- the reconcilers
PASSED = ("ran", "refused", "runs_with_a_period", "state", "sha256")


def side_hash(s: str, i: str) -> str | None:
    """The sha256 of a side's file for a turn as it stands: its program, or its note when it has none."""
    for ext in (".py", ".json"):
        p = N / f"calc_{s}" / f"{i}{ext}"
        if p.is_file():
            return sha(p.read_bytes())
    return None


def reconcile_turns(f: Path, d: Path, questions: dict) -> list:
    out = []
    for t in rows(f):
        i = t["id"]
        x = {"id": i, "question": questions.get(i)}
        for s in ("A", "B"):
            p = N / f"calc_{s}" / f"{i}.py"
            x[f"program_{s}"] = str(d / s / f"{i}.py") if p.exists() else None
            x[f"note_{s}"] = None if p.exists() else note(N / f"calc_{s}" / f"{i}.json")
            for k in PASSED:
                x[f"{s}_{k}"] = t.get(f"{s}_{k}")
        x["same_figures_over_the_whole_history"] = t.get("same_figures_over_the_whole_history")
        x["same_figures_over_the_test_period"] = t.get("same_figures_over_the_test_period")
        out.append(x)
    return out


def lists_hold_hashes(files: list) -> None:
    """Every row of the reconcilers' lists carries A_sha256 and B_sha256 (D6c); refuse otherwise."""
    old = [f.stem for f in files if any("A_sha256" not in t or "B_sha256" not in t for t in rows(f))]
    if old:
        sys.exit(f"{len(old)} reconcilers' lists have rows without A_sha256 and B_sha256 (written by an earlier numbers_reconcile.py): "
                 f"{' '.join(old)}. A decision holds only for the two files it was made on; run numbers_reconcile.py again. Nothing was done.")


def questions_of_the_calculators() -> dict:
    q = {}
    for f in sorted(N.glob("ref_A*.jsonl")) + sorted(N.glob("ref_B*.jsonl")):
        for t in rows(f):
            q.setdefault(t["id"], {k: t.get(k) for k in ("conversation_so_far", "user_message", "author")})
    return q


if mode == "reconcile":
    apart()
    docs = (DOC, CONVENTIONS, RUNNER)
    questions = questions_of_the_calculators()
    files = sorted(N.glob("reconcile_*.jsonl"))
    lists_hold_hashes(files)
    moved = sorted({f.stem for f in files for t in rows(f) for s in ("A", "B") if t[f"{s}_sha256"] != side_hash(s, t["id"])})
    if moved:
        sys.exit(f"{len(moved)} reconcilers' lists name files that have changed since the list was written (a program or note "
                 f"of calc_A/ or calc_B/ no longer has the list's sha256): {' '.join(moved)}. Run numbers_reconcile.py again. Nothing was made.")
    spec = [(inbox / f.stem, reconcile_turns(f, inbox / f.stem, questions), False) for f in files]
    check_kept(spec, (DOC, CONVENTIONS))
    made = kept = 0
    names, replaced = [], []
    for f, (d, out, _) in zip(files, spec):
        names.append(d.name)
        batches_files[d.name] = f
        if d.exists():
            kept += 1
            if runner_given(d):
                replaced.append(d.name)
            continue
        make_folder(d, out, docs)
        for x in out:
            for s in ("A", "B"):
                if x[f"program_{s}"]:
                    (d / s).mkdir(exist_ok=True)
                    shutil.copyfile(N / f"calc_{s}" / f"{x['id']}.py", d / s / f"{x['id']}.py")
        made += 1
    record(made, kept, names, docs, replaced)
    sys.exit(0)

if mode == "reconcile-collect":
    rec = recorded()
    questions = questions_of_the_calculators()
    files = sorted(N.glob("reconcile_*.jsonl"))
    lists_hold_hashes(files)
    batches = [(f.stem, f, reconcile_turns(f, inbox / f.stem, questions)) for f in files]
    fresh(rec, [(b, f, turns, False) for b, f, turns in batches], (DOC, CONVENTIONS))
    done, again, waiting, conflicts, runner_replaced = [], {}, [], [], []
    errors: list = []
    troubles = left = 0
    try:
        for b, f, given in batches:
            try:
                d = inbox / b
                src, dst = d / "reconciled.jsonl", N / f"reconciled_{b.split('_')[1]}.jsonl"
                left += leftovers_away(d, b, {"turns.jsonl": None, DOC.name: None, CONVENTIONS.name: None, "refrun.py": None,
                                              "reconciled.jsonl": None, "trouble.txt": None,
                                              **{s: {f"{x['id']}.py" for x in given if x[f"program_{s}"]} for s in ("A", "B")}})
                if not src.exists():
                    troubles += trouble_away(d, b)
                    (done if dst.exists() else waiting).append(b)
                    continue
                turns = {t["id"]: t for t in rows(f)}
                bad: list = []
                # the copies the reconciler read must still be the files the list's hashes name
                changed = [(s, x["id"]) for x in given for s in ("A", "B") if x[f"program_{s}"]
                           and (not (d / s / f"{x['id']}.py").is_file() or sha((d / s / f"{x['id']}.py").read_bytes()) != turns[x["id"]][f"{s}_sha256"])]
                if changed:
                    for s, i in changed:
                        p = N / f"calc_{s}" / f"{i}.py"
                        if p.is_file() and sha(p.read_bytes()) == turns[i][f"{s}_sha256"]:
                            (d / s).mkdir(exist_ok=True)
                            shutil.copyfile(p, d / s / f"{i}.py")
                    bad.append(f"{len(changed)} of the programs in its A/ and B/ folders were changed or removed (the copies were put back)")
                got, keep = object_lines(src, set(turns), bad)
                for n, v, _ in keep:
                    t, use = turns[v["id"]], v.get("use")
                    if use not in ("A", "B", "none"):
                        bad.append(f"line {n}: `use` is not A, B or none")
                    elif use != "none" and t.get(f"program_{use}") and not (t.get(f"{use}_ran") and t.get(f"{use}_runs_with_a_period") and not t.get(f"{use}_refused")):
                        bad.append(f"line {n}: names a program that did not run, does not run with the period and keep to it, or was refused")
                    elif use != "none" and not t.get(f"program_{use}") and note(N / f"calc_{use}" / f"{v['id']}.json") is None:
                        bad.append(f"line {n}: names a side that wrote neither a program nor a note")
                if len(got) < len(turns) and NOT_UTF8 not in bad:
                    bad.append(f"{len(turns) - len(got)} of the batch's {len(turns)} turns have no line")
                if bad:
                    if set_aside(src, b, {"form": bad}):
                        runner_replaced.append(b)
                    again[b] = bad
                    continue
                # a decision holds only for the two files it was made on: their hashes, from the list, go with it
                text = "\n".join(json.dumps({**v, "A_sha256": turns[v["id"]]["A_sha256"], "B_sha256": turns[v["id"]]["B_sha256"]})
                                 for _, v, _ in keep) + "\n"
                if dst.exists() and dst.read_text() != text:
                    conflicts.append(b)
                    continue
                dst.write_text(text)
                keep_original(src, b)
                done.append(b)
            except Exception as e:  # noqa: BLE001  (E2, as compare-collect: one batch's error never stops the others)
                errors.append(f"{b}: could not be dealt with ({type(e).__name__})")
    finally:
        update_record(runner_replaced)
    if troubles:
        print(f"trouble.txt moved out of {troubles} reconcilers' folders with no file to _numbers/originals/")
    if left:
        print(LEFT.format(who="a reconciler", n=left))
    finish(done, again, waiting, "reconcilers' batches", conflicts, errors=errors)

# --------------------------------------------------------------------------------------------------------- the comparers
if mode == "compare":
    apart()
    ref = fixed_reference()
    docs = (DOC, RUNNER)
    made = kept = 0
    names, replaced = [], []
    found = comparer_batches(ref)
    check_kept([(inbox / b, given, True) for b, _, given, _ in found], (DOC,))
    for b, f, given, copies in found:
        names.append(b)
        batches_files[b] = f
        d = inbox / b
        if d.exists():
            kept += 1
            if runner_given(d):
                replaced.append(b)
            continue
        make_folder(d, given, docs, one_file_per_turn=True)
        (d / "programs").mkdir()
        for name, _, data in copies:
            (d / "programs" / name).write_bytes(data)
        made += 1
    record(made, kept, names, docs, replaced)
    sys.exit(0)

if mode == "compare-collect":
    problem = refcheck.interpreter_problem(sys.argv)
    if problem:
        sys.exit(f"{problem}. Nothing was taken.")
    py = refcheck.interpreter(sys.argv)
    ref = fixed_reference()
    rec = recorded()
    batches = comparer_batches(ref)
    fresh(rec, [(b, f, given, True) for b, f, given, _ in batches], (DOC,))
    rec_f = N / "collect_compare.json"
    LISTS = ("no_reference_accepted_from_a_comparer", "compared_with_an_alternative", "also_fine_reading_not_in_the_reference")
    coll = json.loads(rec_f.read_text()) if rec_f.exists() else {}
    coll.setdefault("reference_failed_over_the_stated_period", {})
    for k in LISTS:
        coll.setdefault(k, [])
    done, again, waiting, conflicts, runner_replaced, errors = [], {}, [], [], [], []
    over_period: dict = {}  # qid -> does the program still run over the test period (D2b)
    stop = None
    troubles = left = 0
    try:
        for b, f, given, copies in batches:
            try:
                d = inbox / b
                src, dst = d / "numbers.jsonl", N / f"numbers_{b}.jsonl"
                left += leftovers_away(d, b, {"turns": {f"{n:02d}.json" for n in range(1, len(given) + 1)}, DOC.name: None, "refrun.py": None,
                                              "numbers.jsonl": None, "trouble.txt": None, "programs": {name for name, _, _ in copies}})
                if not src.exists():
                    troubles += trouble_away(d, b)
                    (done if dst.exists() else waiting).append(b)
                    continue
                form: list = []   # reasons of form: printed
                rf_form: list = []  # a REFERENCE FAILED note not in the form asked: the kinds printed, the lines in the .why.json
                fresh_comparer: list = []  # reasons that depend on a mark: only in the .why.json file
                changed = [name for name, q, data in copies if not (d / "programs" / name).is_file() or sha((d / "programs" / name).read_bytes()) != ref[q]["sha256"]]
                if changed:
                    (d / "programs").mkdir(exist_ok=True)
                    for name, _, data in copies:
                        (d / "programs" / name).write_bytes(data)
                    form.append(f"{len(changed)} of the reference programs in its programs/ folder were changed or removed (the copies were put back)")
                qid = {t["id"]: q for t, (_, q, _) in zip(rows(f), copies)}
                got, keep = object_lines(src, set(qid), form)
                failed, alt, also = {}, [], []
                for n, v, _ in keep:
                    mark, text = v.get("numbers"), v.get("note")
                    if mark not in MARKS:
                        form.append(f"line {n}: `numbers` is not one of the six marks")
                        continue
                    if mark == "no_reference":
                        kind, bounds, what = reference_failed_note(text)
                        if kind == "not":
                            fresh_comparer.append(f"line {n}: no_reference without a note that begins {FORM}")
                            continue
                        if kind == "form":
                            rf_form.append((n, what))
                            continue
                        q = qid[v["id"]]
                        prog = N / ref[q]["program"]
                        obj, _ = refcheck.run(py, prog, bounds["start"], bounds["end"])
                        how = ("did not run" if obj is None else
                               "printed a period outside the bounds" if refcheck.honours(obj, bounds["start"], bounds["end"]) == "ignores" else None)
                        if how is None:
                            shown = " ".join(f"--{k} {bounds[k]}" for k in ("start", "end") if bounds[k]) or "no bounds: its default period"
                            fresh_comparer.append(f"line {n}: no_reference, but the reference program runs with the bounds its note gives "
                                                  f"({shown}) and keeps to them")
                            continue
                        if q not in over_period:  # D2b: it ran over the test period when the set was fixed; does it now?
                            o2, _ = refcheck.run(py, prog, *refcheck.PERIOD)
                            over_period[q] = o2 is not None and refcheck.honours(o2, *refcheck.PERIOD) != "ignores"
                        if not over_period[q]:
                            stop = (f"STOP at {b}: a reference program that ran over the test period ({' to '.join(refcheck.PERIOD)}) when the "
                                    f"reference set was fixed does not run there now with --python {py}. The interpreter or the price files "
                                    "are at fault, not the reference: nothing more was taken (batches taken before this one stay taken, and "
                                    f"{rec_f.name} was written). Put the interpreter and the price files right, then run compare-collect again.")
                            break
                        failed[v["id"]] = {**bounds, "how": how}
                        continue
                    if begins(text, "ALTERNATIVE:"):
                        alt.append(v["id"])
                    elif begins(text, "ALSO-FINE READING NOT IN THE REFERENCE"):
                        also.append(v["id"])
                if stop:
                    break
                if len(got) < len(qid) and NOT_UTF8 not in form:
                    form.append(f"{len(qid) - len(got)} of the batch's {len(qid)} turns have no line")
                if form or rf_form or fresh_comparer:
                    if set_aside(src, b, {"form": form, "reference_failed_form": [f"line {n}: {w}" for n, w in rf_form],
                                          "needs_a_fresh_comparer": fresh_comparer}):
                        runner_replaced.append(b)
                    again[b] = form + ([f"{len(rf_form)} lines need a fresh comparer because a note that begins REFERENCE FAILED is not in the "
                                        f"form asked ({FORM}): " + "; ".join(sorted({w for _, w in rf_form}))] if rf_form else []) \
                        + ([f"{len(fresh_comparer)} lines need a fresh comparer (the reasons are in the rejected file's .why.json)"] if fresh_comparer else [])
                    continue
                text = "\n".join(x for _, _, x in keep) + "\n"
                if dst.exists() and dst.read_text() != text:
                    conflicts.append(b)
                    continue
                dst.write_text(text)
                mine = set(qid)
                coll["reference_failed_over_the_stated_period"] = {k: v for k, v in coll["reference_failed_over_the_stated_period"].items() if k not in mine} | failed
                for k, new in zip(LISTS, (list(failed), alt, also)):
                    coll[k] = sorted((set(coll[k]) - mine) | set(new))
                keep_original(src, b)
                done.append(b)
            except refcheck.OutOfTime:  # D2c (M03): not known to be the program's failure; a stop of its own
                stop = (f"STOP at {b}: a reference program did not end within 600 seconds, twice. Nothing of this batch was taken. "
                        "Run this again on a quiet machine; if it happens again, decide it in the scoring log.")
                break
            except Exception as e:  # noqa: BLE001  (finding N10, as judge_inbox.py: one batch's error never loses what was taken before)
                errors.append(f"{b}: could not be dealt with ({type(e).__name__})")
    finally:
        rec_f.write_text(json.dumps(coll, indent=1) + "\n")
    update_record(runner_replaced)
    if troubles:
        print(f"trouble.txt moved out of {troubles} comparers' folders with no file to _numbers/originals/")
    if left:
        print(LEFT.format(who="a comparer", n=left))
    finish(done, again, waiting, "comparers' batches", conflicts, stop=stop, errors=errors)
