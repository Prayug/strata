"""Compare the two reference calculators turn by turn, settle the reference where no judgement is needed, send turns
back to fresh calculators when the rules say so, and fix the reference set once no turn is open.

    numbers_reconcile.py <run_root> --python PATH [--apply] [--slow-is-failure]

    exit 0: the reference set is fixed (now, or already: then nothing is changed)
    exit 2: more work first; what it prints says which: finish step 1 (the calculators), to fresh calculators, to the
            reconcilers, or run with --apply
    exit 1: an error (the root, the interpreter, a second round that cannot be written, or a fixed set that no longer
            matches its record), or a stop because a program did not end in time (step 3)

The root is resolved first. Then the interpreter is checked (`refcheck.interpreter_problem`): --python PATH is
required, and must name a file that starts and imports `refcheck.LIBRARIES` (polars, numpy, duckdb, pyarrow, scipy,
sklearn: what the calculators' interpreter has; pandas is not installed there and is not asked for). Otherwise the
sentence saying what is wrong is printed and the program stops (exit 1) before anything is run, moved or written: a
program that needs a missing library would be taken to have failed, and its turn's only second round spent on a slip
of the person running the tool.
Everything else is in `<run_root>/_numbers`; every path written there is relative to it.

1. If `reference_fixed.json` exists the set is fixed: `reference.json` must have the sha256 recorded there, and every
   program in `reference_programs/` the sha256 that reference.json gives it (and be named there). Then the hash is
   printed and nothing is changed (exit 0); otherwise what does not match is printed (exit 1).
2. Both `collect_calc_A.json` and `collect_calc_B.json` must say `"complete": true`, and every turn must have, on each
   side, a program (`calc_X/<id>.py`) or a note (`calc_X/<id>.json` holding a `no_reference` sentence); otherwise exit 2
   ("finish step 1"). Turns the author expected to have no figure (`no_reference.json`) need neither. A skipped turn is
   done again only through calc-collect's `todo.json`; this program writes no batch for it.
3. Every program is run through `refcheck.run` (that is, through `refrun.py`, from its own folder, with the
   interpreter given by --python), once over the whole history and, when that ran, once with --start 2020-01-02
   --end 2021-12-31 (`refcheck.PERIOD`, "the test period"). What it printed is read by `refcheck.last_object`. A
   program's state is one of: ok; did not run (an error or no object, also when `refcheck.run` tried it a second
   time); refused (the runner found that it names the tool's own code; listed in `rejected.json`); does not run with
   the period; ignores the period (`refcheck.honours(the period run, *PERIOD, whole=the whole run) == "ignores"`: it
   prints a period outside the bounds, or as many sessions as over the whole history although the test period cannot
   hold that many, whatever dates it prints). Programs exist and not one ran over the whole history: exit 1 (the
   interpreter or the root is wrong), nothing written.
   A run that does not end within 600 seconds, twice (`refcheck.OutOfTime`, decision D2c), is not known to be the
   program's failure (the machine may have been busy). At the first such run this program prints "STOP: a program did
   not end within 600 seconds, twice (side X; N programs had been run) ..." and exits 1: nothing has been moved or
   written yet (no lists, no partial reference). It is then run again on a quiet machine; if the same program runs out
   of time again, it is given --slow-is-failure: a run out of time then counts as one that did not run (over the whole
   history: "did not run"; over the test period: "does not run with the period"), the program goes on, and its last
   line says how many runs were out of time. Only counts and sides are printed for this, never a program's name.
4. The reconcilers' decisions are read from `reconciled_*.jsonl` (`{"id", "use": "A"|"B"|"none", "why", "A_sha256",
   "B_sha256"}`) in the order of their numbers, with or without --apply (--apply only lets a BOTH WRONG decision send a
   turn back). A decision holds only for the two files it was made on (decision D6c): it counts only when it carries
   both `A_sha256` and `B_sha256` and they equal the sha256 of each side's file for that turn as it stands now (the
   program `calc_X/<id>.py`, or, when there is none, the note `calc_X/<id>.json`). A decision without them, or made on
   a file that has changed since (a calculator's later version taken with calc-collect --replace, or a fresh
   calculator's), does not count; nor does one made before the turn went back to fresh calculators (in a file up to
   the one recorded in `requeued.json`). Among the decisions that count for a turn, the latest is taken. How many
   decisions do not count, and why, is printed (counts only); their turns are listed again (or settled, if the two
   programs now agree).
5. Second round (fresh calculators, at most once per side for (a) and once for (b)):
   (a) every side's program whose state is not ok, for a turn not yet in `requeued.json` for that side;
   (b) with --apply, every turn whose decision that counts (see 4) is `"use": "none"` with a `why` that begins
       `BOTH WRONG` (case, leading spaces, and `_` or `-` for the space ignored), for a turn not yet in
       `requeued.json["both_wrong"]`. Without --apply such a decision stops this program (exit 2: run with --apply),
       so that it is never relisted for another reconciler nor read as "none". A BOTH WRONG decision that does not
       count (see 4) sends nothing back: its turn is listed again.
   If there are any, both sides' rows are first gathered from the `ref_X*.jsonl` the turns came from and checked: a
   turn to send back that is in no batch of its side, or a batch file that cannot be read, stops the program (exit 1)
   and nothing at all is moved or written. Then the side's program and note (for b: both sides') are moved to
   `calc_X/superseded/<id>.<n>.py|json`, the turns' rows are written to new `ref_A9N.jsonl` / `ref_B9N.jsonl` (the
   first numbers from 90 not used whose names sort after every batch of that side, so 90 to 99, then 990 to 999, and so
   on; at most 6 turns a file), that side's `collect_calc_X.json` is set to `"complete": false`, `requeued.json`
   records the turns ({"A": {id: reason}, "B": {id: reason}, "both_wrong": {id: "reconciled_NN"}}; a reason under (a)
   for a turn that already had a decision line, counting or not, ends "; decisions up to reconciled_NN set aside"),
   the number of turns and the new files' names are printed, nothing else is written (lists of an earlier round stay
   until the next run that writes lists), exit 2. A turn in (b) is not counted under (a) in the same round.
6. Otherwise every turn is settled:
   - the author expected no figure: no reference; both calculators wrote a note: no reference;
   - "the same" (decisions D4, D4a and D4b): both programs' state is ok, `refcheck.agree` holds for their runs over
     the whole history (`sessions_meeting_conditions` present and equal in both, whole numbers compared exactly, every
     figure of the program that reports fewer found among the other's to within the rounding they print with), AND
     `refcheck.agree_over_period` holds for their runs over the test period, given also both runs over the whole
     history: the same number of sessions meeting the conditions and, when that number is not zero, each program
     prints at least one figure, neither prints something that is not a number (null, NaN, an infinity, a text, true
     or false) at a place of its figures where it printed a number over the whole history, and the figures of the one
     that prints fewer are among the other's (a figure simply not printed over the period is not counted). The program
     kept is the one that reports more figures over the whole history (A when as many). Two programs that agree over
     the whole history and not over the test period treat --start and --end differently, or one of them breaks over a
     period: the turn is open, like any other disagreement;
   - else the decision that counts (see 4). It is applied when it names "none", a side whose program's state is ok,
     or a side that wrote a note (no reference); a decision for a program that is not ok leaves the turn open. A BOTH
     WRONG decision made after the turn's second round for (b) means no reference ("found wrong by a reconciler
     twice");
   - every other turn is open, and listed for a reconciler. A turn whose program on one side is still not ok after
     that side's second round is never settled as "the same", whatever the other side's program prints: it is open
     until a reconciler's decision that counts settles it.
   A program is usable as a reference only when its state is ok.
7. While turns are open: `reference.partial.json` is written (the form of reference.json, the programs given where
   they are now, `calc_X/<id>.py`), never `reference.json` (an old reference.json without `reference_fixed.json` is
   removed, and that is said); the reconcilers' lists `reconcile_NN.jsonl` are written, numbered after the decisions
   already in the folder (lists of an earlier round are removed), one row per open turn: id, program_A, program_B
   (paths relative to _numbers, or null), A_ran / B_ran (ran over the whole history), A_refused / B_refused,
   A_runs_with_a_period / B_runs_with_a_period (runs with the period AND keeps to it; null when it did not run),
   A_state / B_state, same_figures_over_the_whole_history (`refcheck.agree` holds), same_figures_over_the_test_period
   (`refcheck.agree_over_period` holds; null when either side has no run over the test period), note_A / note_B (the
   note's path, or null), A_sha256 / B_sha256 (the sha256 of each side's file as it stands: the program, or the note).
   Exit 2.
8. When no turn is open: each chosen program is copied (its bytes as read) to `reference_programs/<id>.py`;
   `reference.json` is written as {id: {"program": "reference_programs/<id>.py" | null, "sha256": <of those bytes> |
   null, "from": "A" | "B" | null, "why": "..."}}; then `reference_fixed.json` {"reference_sha256", "turns",
   "with_a_reference", "counts"}; `reference.partial.json` and the reconcilers' lists are removed; the counts and
   "the reference set is fixed: sha256 of reference.json <hex>" are printed. Exit 0.

Prints counts, names of files (blinded turn ids among them) and reasons of form only, never a figure or anything of a
turn's question.

Stated limits: a kept program's figures beyond those the other program confirmed, and its `alternatives`, are one
calculator's alone (they are not compared). The test of keeping to the period catches a program that prints a period
outside the bounds, or reports as many sessions as over the whole history when the test period cannot hold that many;
one that does neither is taken as keeping to it, and two such programs that treat the period differently are told
apart only by comparing their runs over the test period (D4a). When a calculator left both a program and a note for a
turn, the program is the side's file (its hash is the one a decision must carry). A program is tried here from
`calc_X/` and run by the comparers from `reference_programs/`: one that reads a file beside it (against the
calculators' instructions) can behave differently there."""
import atexit
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import refcheck  # noqa: E402

USAGE = "usage: numbers_reconcile.py <run_root> --python PATH [--apply] [--slow-is-failure]"
pos, apply, slow_is_failure, i = [], False, False, 1
while i < len(sys.argv):
    x = sys.argv[i]
    if x == "--python":
        i += 1
    elif x == "--apply":
        apply = True
    elif x == "--slow-is-failure":
        slow_is_failure = True
    elif x.startswith("--"):
        sys.exit(f"unknown option {x}. {USAGE}")
    else:
        pos.append(x)
    i += 1
if len(pos) != 1:
    sys.exit(USAGE)
root = Path(pos[0]).resolve()
problem = refcheck.interpreter_problem(sys.argv)
if problem:
    sys.exit(f"{problem}. Nothing was run, moved or written. {USAGE}")
py = refcheck.interpreter(sys.argv)
N = root / "_numbers"
SIDES = ("A", "B")
OK = "ok"


def load(f: Path):
    try:
        return json.loads(f.read_text())
    except Exception as e:  # noqa: BLE001
        sys.exit(f"cannot read {f.relative_to(root) if root in f.parents else f}: {type(e).__name__}")


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def num(stem: str) -> int | None:
    s = stem.split("_", 1)[1] if "_" in stem else ""
    return int(s) if s.isdigit() else None


if not (N / "ref_key_map.json").is_file():
    sys.exit(f"{N} holds no ref_key_map.json: is {root} the run's folder?")

# ---------------------------------------------------------------------------------------------- 1. a set already fixed
if (N / "reference_fixed.json").exists():
    fixed = load(N / "reference_fixed.json")
    if not (N / "reference.json").is_file():
        sys.exit("reference_fixed.json is there but reference.json is not: the fixed set has been changed.")
    h = sha((N / "reference.json").read_bytes())
    ref = load(N / "reference.json")
    bad, named = [], set()
    if not isinstance(fixed, dict) or h != fixed.get("reference_sha256"):
        bad.append("reference.json does not have the sha256 recorded in reference_fixed.json")
    for qid, e in (ref.items() if isinstance(ref, dict) else []):
        p = e.get("program") if isinstance(e, dict) else None
        if p is None:
            continue
        if p != f"reference_programs/{qid}.py":
            bad.append(f"reference.json gives a program outside reference_programs/ for {qid}")
            continue
        named.add(p)
        if not (N / p).is_file():
            bad.append(f"{p} is missing")
        elif sha((N / p).read_bytes()) != e.get("sha256"):
            bad.append(f"{p} does not have the sha256 reference.json gives it")
    for p in sorted((N / "reference_programs").glob("*")) if (N / "reference_programs").is_dir() else []:
        if f"reference_programs/{p.name}" not in named:
            bad.append(f"reference_programs/{p.name} is not named in reference.json")
    if bad:
        for b in bad[:30]:
            print(" ", b)
        sys.exit(f"The reference set was fixed, and {len(bad)} thing(s) no longer match its record (above). Nothing was changed.")
    print(f"the reference set is fixed: sha256 of reference.json {h}")
    print("nothing was changed (reference_fixed.json is there: nothing may change the set).")
    sys.exit(0)

key_map = load(N / "ref_key_map.json")
none = load(N / "no_reference.json") if (N / "no_reference.json").exists() else {}


def note(side: str, qid: str) -> str | None:
    """The calculator's own sentence that the turn has no determinate figure, or None when it left no such note."""
    try:
        v = json.loads((N / f"calc_{side}" / f"{qid}.json").read_text())
    except Exception:  # noqa: BLE001
        return None
    w = v.get("no_reference") if isinstance(v, dict) else None
    return w.strip() if isinstance(w, str) and w.strip() else None


def prog(side: str, qid: str) -> Path:
    return N / f"calc_{side}" / f"{qid}.py"


def file_sha(side: str, qid: str) -> str | None:
    """The sha256 of the side's file for the turn as it stands: the program, or else the note; None when neither."""
    for f in (prog(side, qid), N / f"calc_{side}" / f"{qid}.json"):
        if f.is_file():
            return sha(f.read_bytes())
    return None


# ------------------------------------------------------------------------------------- 2. the calculators have finished
unfinished = [s for s in SIDES if not (N / f"collect_calc_{s}.json").is_file() or not isinstance(load(N / f"collect_calc_{s}.json"), dict)
              or load(N / f"collect_calc_{s}.json").get("complete") is not True]
if unfinished:
    print("calc-collect has not said complete for side", " and ".join(unfinished), "(collect_calc_X.json missing or \"complete\" not true)")
    print("finish step 1: numbers_inbox.py calc-collect for that side, until it says complete; then this again.")
    sys.exit(2)
turns = [q for q in key_map if q not in none]
lacking = {s: sum(1 for q in turns if not prog(s, q).is_file() and note(s, q) is None) for s in SIDES}
if any(lacking.values()):
    for s in SIDES:
        if lacking[s]:
            print(f"side {s}: {lacking[s]} turns have neither a program nor a note")
    print("finish step 1: calc-collect lists such turns in the batch's todo.json for a calculator to do again; nothing was written.")
    sys.exit(2)

# ------------------------------------------------------------------------------------------------- 3. run every program
state, whole, period, rejected = {}, {}, {}, {}
late = 0  # runs out of time twice, counted as not run (--slow-is-failure only)


def timed(s: str, p: Path, *bounds) -> tuple:
    """refcheck.run. A run out of time, twice (decision D2c): without --slow-is-failure the program stops here, before
    anything is moved or written; with it, the run counts as one that did not run."""
    global late
    try:
        return refcheck.run(py, p, *bounds)
    except refcheck.OutOfTime:
        if not slow_is_failure:
            print(f"STOP: a program did not end within 600 seconds, twice (side {s}; {len(state)} programs had been run). Nothing was moved"
                  " or written. Run this again on a quiet machine; if it happens again with the same program, give --slow-is-failure.")
            sys.exit(1)
        late += 1
        return None, None


for q in turns:
    for s in SIDES:
        p = prog(s, q)
        if not p.is_file():
            continue
        obj, refusal = timed(s, p)
        if refusal:
            state[s, q] = "refused"
            rejected[f"calc_{s}/{q}.py"] = refusal
        elif obj is None:
            state[s, q] = "did not run"
        else:
            whole[s, q] = obj
            pobj, _ = timed(s, p, *refcheck.PERIOD)
            if pobj is None:
                state[s, q] = "does not run with the period"
            else:
                period[s, q] = pobj
                state[s, q] = "ignores the period" if refcheck.honours(pobj, *refcheck.PERIOD, whole=obj) == "ignores" else OK
by_state = {k: sum(1 for v in state.values() if v == k) for k in (OK, "did not run", "refused", "does not run with the period", "ignores the period")}
print("programs", len(state), by_state)
if slow_is_failure:  # said at the very end, whichever way the program ends from here on
    atexit.register(lambda: print(f"--slow-is-failure: {late} runs did not end within 600 seconds, twice, and were counted as runs that did not run"))
if state and not whole:
    sys.exit("Not one program ran over the whole history: the interpreter (--python) or the root is wrong. Nothing was written.")

# ------------------------------------------------------------------------------------- 4. the decisions that still hold
requeued = load(N / "requeued.json") if (N / "requeued.json").exists() else {}
for k in ("A", "B", "both_wrong"):
    requeued.setdefault(k, {})
VOID = re.compile(r"decisions up to (reconciled_\d+) set aside")


def void_upto(qid: str) -> int:
    """Decisions in files numbered up to this one were made before the turn went back to fresh calculators."""
    marks = [requeued["both_wrong"].get(qid)] + [m.group(1) for s in SIDES for m in [VOID.search(str(requeued[s].get(qid, "")))] if m]
    return max([num(m) or 0 for m in marks if m] + [0])


present = {(s, q): file_sha(s, q) for q in turns for s in SIDES}
files = sorted((f for f in N.glob("reconciled_*.jsonl") if num(f.stem) is not None), key=lambda f: num(f.stem))
decided: dict = {}  # qid: (file stem, decision), the latest decision that counts
had_a_decision: set = set()  # turns with any decision line, counting or not
not_counted = {"made before the turn went back to fresh calculators": 0, "without the two files' sha256": 0,
               "made on a file that has changed since": 0}
for f in files:
    for x in f.read_text().splitlines():
        x = x.strip()
        if not x.startswith("{"):
            continue
        try:
            v = json.loads(x)
        except ValueError:
            continue
        if not (isinstance(v, dict) and v.get("id") in key_map and v["id"] not in none and v.get("use") in ("A", "B", "none")):
            continue
        q = v["id"]
        had_a_decision.add(q)
        ha, hb = v.get("A_sha256"), v.get("B_sha256")
        if num(f.stem) <= void_upto(q):
            not_counted["made before the turn went back to fresh calculators"] += 1
        elif not isinstance(ha, str) or not isinstance(hb, str) or not ha or not hb:
            not_counted["without the two files' sha256"] += 1
        elif (ha, hb) != (present["A", q], present["B", q]):
            not_counted["made on a file that has changed since"] += 1
        else:
            decided[q] = (f.stem, v)
if files:
    print(f"reconcilers' decisions: {len(decided)} turns have one that holds; {sum(not_counted.values())} decisions no longer hold"
          f" and do not count {not_counted}")
BOTH = re.compile(r"^\s*both[\s_-]+wrong", re.I)


def both_wrong(v: dict) -> bool:
    return v.get("use") == "none" and bool(BOTH.match(str(v.get("why") or "")))


# ------------------------------------------------------------------------------------------------- 5. the second round
pending_b = [q for q, (_, v) in decided.items() if both_wrong(v) and q not in requeued["both_wrong"]]
if pending_b and not apply:
    print(f"{len(pending_b)} reconcilers' decisions say BOTH WRONG and have not been applied: run this again with --apply. Nothing was written.")
    sys.exit(2)
back_b = pending_b
back_a = {s: [q for q in turns if prog(s, q).is_file() and state.get((s, q)) != OK and q not in requeued[s] and q not in back_b] for s in SIDES}
if back_b or any(back_a.values()):
    # Everything is gathered and checked first: nothing is moved or written unless both sides can be written whole.
    plan, missing = {}, []
    for s in SIDES:
        ids = [q for q in key_map if q in set(back_a[s]) | set(back_b)]
        if not ids:
            continue
        rows = {}
        for f in sorted(N.glob(f"ref_{s}*.jsonl")):
            try:
                lines = f.read_text().splitlines()
                for x in lines:
                    if x.strip():
                        v = json.loads(x)
                        i_ = v.get("id") if isinstance(v, dict) else None
                        if i_ in ids and i_ not in rows:
                            rows[i_] = x.strip()
            except Exception as e:  # noqa: BLE001
                sys.exit(f"cannot read {f.name} ({type(e).__name__}): the second round cannot be written. Nothing was moved or written.")
        if len(rows) < len(ids):
            missing.append(f"side {s}: {len(ids) - len(rows)} turns to send back are in no ref_{s}*.jsonl")
        plan[s] = (ids, rows)
    if missing:
        sys.exit("; ".join(missing) + ". Nothing was moved or written.")
    last = max([num(f.stem) for f in files] + [0])
    written = []
    for s, (ids, rows) in plan.items():
        sup = N / f"calc_{s}" / "superseded"
        sup.mkdir(exist_ok=True)
        for q in ids:
            n = 1
            while (sup / f"{q}.{n}.py").exists() or (sup / f"{q}.{n}.json").exists():
                n += 1
            for ext in ("py", "json"):
                if (N / f"calc_{s}" / f"{q}.{ext}").exists():
                    shutil.move(str(N / f"calc_{s}" / f"{q}.{ext}"), str(sup / f"{q}.{n}.{ext}"))
        n, last_name = 90, max(f.name for f in N.glob(f"ref_{s}*.jsonl"))
        for k in range(0, len(ids), 6):
            while (N / f"ref_{s}{n}.jsonl").exists() or f"ref_{s}{n}.jsonl" <= last_name:
                n += 1  # a new batch sorts after every batch of the side: calc-collect takes a turn from the last batch that holds it
            last_name = f"ref_{s}{n}.jsonl"
            (N / last_name).write_text("\n".join(rows[q] for q in ids[k:k + 6]) + "\n")
            written.append(last_name)
        c = load(N / f"collect_calc_{s}.json")
        c["complete"] = False
        (N / f"collect_calc_{s}.json").write_text(json.dumps(c, indent=1) + "\n")
    for q in back_b:
        requeued["both_wrong"][q] = decided[q][0]
    for s in SIDES:
        for q in back_a[s]:
            requeued[s][q] = state[s, q] + (f"; decisions up to reconciled_{last:02d} set aside" if q in had_a_decision and last else "")
    (N / "requeued.json").write_text(json.dumps(requeued, indent=1) + "\n")
    print(f"to fresh calculators (second round): {len(back_a['A']) + len(back_a['B'])} turn-sides whose program is not usable"
          f" (side A {len(back_a['A'])}, side B {len(back_a['B'])}), {len(back_b)} turns a reconciler found both wrong (both sides)")
    print("their programs and notes are moved to calc_X/superseded/; new batches:", " ".join(written))
    print("next: numbers_inbox.py calc for each side, fresh calculators on the new batches, calc-collect (step 1), then this again.")
    sys.exit(2)

# ------------------------------------------------------------------------------------------------- 6. settle every turn
ref, todo = {}, []
counts = {"same": 0, "neither": 0, "by the author's expectation": 0, "decided": 0, "found wrong by a reconciler twice": 0,
          "decided for a program that cannot be used (open again)": 0, "open": 0}


def entry(side: str | None, why: str) -> dict:
    return {"side": side, "why": why}


for q in key_map:
    if q in none:
        ref[q] = entry(None, str(none[q]))
        counts["by the author's expectation"] += 1
        continue
    pa, pb = prog("A", q), prog("B", q)
    if not pa.is_file() and not pb.is_file():
        ref[q] = entry(None, "both calculators: no determinate figure. " + " | ".join(str(note(s, q))[:300] for s in SIDES))
        counts["neither"] += 1
        continue
    same = refcheck.agree(whole.get(("A", q)), whole.get(("B", q)))
    both_periods = ("A", q) in period and ("B", q) in period
    same_period = refcheck.agree_over_period(period["A", q], period["B", q], whole["A", q], whole["B", q]) if both_periods else None
    if same and same_period and all(state.get((s, q)) == OK for s in SIDES):
        ref[q] = entry(same, "both calculators' programs select the same sessions and give the same figures, over the whole history"
                             " and over the test period (both runs agreed)")
        counts["same"] += 1
        continue
    if q in decided:
        stem, d = decided[q]
        use = d["use"]
        if both_wrong(d):  # made after the turn's second round for (b): pending ones stopped or were sent back above
            ref[q] = entry(None, f"no reference: found wrong by a reconciler twice ({stem}): " + str(d.get("why"))[:400])
            counts["found wrong by a reconciler twice"] += 1
            continue
        if use == "none" or (prog(use, q).is_file() and state.get((use, q)) == OK) or (not prog(use, q).is_file() and note(use, q) is not None):
            ref[q] = entry(use if use != "none" and prog(use, q).is_file() else None, "reconciled: " + str(d.get("why"))[:400])
            counts["decided"] += 1
            continue
        counts["decided for a program that cannot be used (open again)"] += 1
    row = {"id": q}
    for s, p in (("A", pa), ("B", pb)):
        row[f"program_{s}"] = f"calc_{s}/{q}.py" if p.is_file() else None
    for s in SIDES:
        row[f"{s}_ran"] = (s, q) in whole
    for s in SIDES:
        row[f"{s}_refused"] = state.get((s, q)) == "refused"
    for s in SIDES:
        row[f"{s}_runs_with_a_period"] = (state.get((s, q)) == OK) if (s, q) in whole else None
    for s in SIDES:
        row[f"{s}_state"] = state.get((s, q))
    row["same_figures_over_the_whole_history"] = same is not None
    row["same_figures_over_the_test_period"] = same_period
    for s, p in (("A", pa), ("B", pb)):
        row[f"note_{s}"] = None if p.is_file() else f"calc_{s}/{q}.json"
    for s in SIDES:
        row[f"{s}_sha256"] = present[s, q]
    todo.append(row)
    counts["open"] += 1

(N / "rejected.json").write_text(json.dumps(rejected, indent=1) + "\n")
for old in N.glob("reconcile_*.jsonl"):
    old.unlink()  # lists of an earlier round: every turn still open is listed again below
with_ref = sum(1 for v in ref.values() if v["side"])
print("turns", len(key_map), counts, "- with a reference", with_ref, "- reconcile files", (len(todo) + 5) // 6,
      "- programs refused because they name the tool's own code:", len(rejected))


def form(q: str, e: dict, where: str) -> dict:
    return {"program": where if e["side"] else None, "sha256": sha(prog(e["side"], q).read_bytes()) if e["side"] else None, "from": e["side"], "why": e["why"]}


# --------------------------------------------------------------------------------------------- 7. turns are still open
if todo:
    if (N / "reference.json").exists():
        (N / "reference.json").unlink()
        print("an old reference.json (not fixed) was removed: the set is not complete")
    (N / "reference.partial.json").write_text(json.dumps({q: form(q, e, f"calc_{e['side']}/{q}.py") for q, e in ref.items()}, indent=1) + "\n")
    first = max([num(f.stem) for f in files] + [0]) + 1
    names = []
    for k in range(0, len(todo), 6):
        names.append(f"reconcile_{first + k // 6:02d}")
        (N / f"{names[-1]}.jsonl").write_text("\n".join(json.dumps(x) for x in todo[k:k + 6]) + "\n")
    print(f"{len(todo)} turns are open: to the reconcilers ({' '.join(names)}): numbers_inbox.py reconcile, then reconcile-collect, then this again with --apply.")
    print("written: reference.partial.json (the set is not fixed)")
    sys.exit(2)

# ---------------------------------------------------------------------------------------------------- 8. fix the set
R = N / "reference_programs"
if R.exists():
    shutil.rmtree(R)  # left by an earlier attempt that did not finish (the set was not fixed)
R.mkdir()
out = {}
for q, e in ref.items():
    if e["side"]:
        data = prog(e["side"], q).read_bytes()
        (R / f"{q}.py").write_bytes(data)
        out[q] = {"program": f"reference_programs/{q}.py", "sha256": sha(data), "from": e["side"], "why": e["why"]}
    else:
        out[q] = {"program": None, "sha256": None, "from": None, "why": e["why"]}
(N / "reference.json").write_text(json.dumps(out, indent=1) + "\n")
h = sha((N / "reference.json").read_bytes())
(N / "reference_fixed.json").write_text(json.dumps({"reference_sha256": h, "turns": len(key_map), "with_a_reference": with_ref, "counts": counts}, indent=1) + "\n")
if (N / "reference.partial.json").exists():
    (N / "reference.partial.json").unlink()
print(f"the reference set is fixed: sha256 of reference.json {h}")
sys.exit(0)
