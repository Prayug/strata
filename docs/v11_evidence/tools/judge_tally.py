"""Merge the judges' verdicts (two per turn, a third where they differ) and the numerical comparisons, and print the figures
of the rubric for every configuration and every author. Prints counts only.

    judge_tally.py <run_root> [--out FILE.json] [--summary FILE.json] [--rehearsal [--without-numbers]]

Reads `<run_root>/_judging/key_map.json`, `split_meta.json`, `not_scored.json`, the batches `batch_*.jsonl` and the
verdicts `verdicts_A*.jsonl`, `verdicts_B*.jsonl`, `verdicts_C*.jsonl` there; each configuration's `measures.json`,
`export_meta.json` and `judge_packets.jsonl`; and in `<run_root>/_numbers/` the marks `numbers_*.jsonl`, `reference.json`,
`reference_fixed.json`, the programs in `reference_programs/`, `packets_meta.json`, `collect_compare.json` and the
comparers' batches `cmp_*.jsonl`. `--out` writes one row per judged turn, `--summary` the printed figures under names
(for the report's tables and for tally_crosscheck.py). Each of them must be given with a value and must point outside
the run root (tested by file identity, not by spelling, so that a path spelt in another letter case is seen inside it:
finding M19), at a file that does not exist yet or at an earlier rows file (for --out) or summary file (for --summary)
of this tool; anything else is refused before anything is removed (finding N20). Then both files are removed, before
anything is read, so that a file from an earlier run is never left looking current; they are written only when the
tally has printed. Any other argument is refused.

How a turn is settled. Two judgments are the same when their `verdict`, `after_reply` and `in_scope` are the same; the
first judge's line then stands. Where they differ the third judge's line decides (judge_third_split.py writes the third
judge's batches). `after_reply` is read as "none" only when it is absent, null or "" (D3a); any other value outside the
judges' six is a line that cannot be used. `offered_nearest` counts when both judges say so (the third judge, on a turn
it decided). An explanation problem counts when any judge who judged the turn flagged one. Not a flag: a field that is
absent, null, "", or holds no letter and no digit (a dash, a full stop: decision D8a); or, by decision D8, a field that,
lower-cased and with punctuation removed, is at most four words of which the first is none, no, nothing, na, n/a, null,
nil or empty and every other is found, noted, identified, apparent, observed, detected, problem(s), issue(s),
explanation(s), here or such. Anything else is a flag.

Right in the end (D1): verdict R with `after_reply` none or R2, or verdict C, A, U or W with `after_reply` R2. R followed
by S, P, X or E after a reply is not right in the end (and S after a reply is a silent failure); R2 after any other first
verdict does not count.

Research completed (the rubric, and its amendment 7): the reading is right in the end, the numbers mark is same, close
or no_reference, and the result was not withheld. "At the first attempt" is R, or C confirmed by the go-ahead; "after
clarification" is R2 after A, U or W. A right reading whose answer held no figure (`no_answer`) is not completed. A
reference that could not be run over the period the configuration stated (D2: a comparer's `no_reference` on a turn whose
question has a reference program, verified by compare-collect and listed in `collect_compare.json` under
`reference_failed_over_the_stated_period`) is NOT completed: in the rows its numbers state is `reference_failed`, the
turn stays among the turns whose question has a reference, and it is counted apart (`reference_failed` over the supported
turns, `right_reading_reference_failed`) for every configuration and author. "Counting only turns that have a reference"
is taken over the supported turns whose question has a reference program in reference.json. A right reading in the end
that is not completed is put under exactly one of: figures different (its mark is different, whatever the run tool's
withheld flag, so that this count and "right readings with different numbers" are one number); the reference could not
be run; withheld (marked withheld, or withheld by the run tool); no figures given.

The median is the usual one (the mean of the two middle values of an even count); the 90th percentile is the nearest
rank: the ceil(0.9 n)-th smallest value. Both are taken over the turns that have a recorded time and printed with two
decimals. The time to the final answer is taken over the turns whose last response was an answer, in a result
(`answered`) or in words alone (`replied`). The measures are given for each configuration (`_measures`) and for each
author within it (`_measures_by_author`). The model tokens and the cost are totalled over the turns that recorded model
tokens (`input_tokens` not null), and the cost per turn is taken over those of them that state a cost; a turn that states
a cost and no tokens is refused (below), so no stated cost is left out.

Refuses, and prints no figure (it prints the notes gathered so far, then one plain sentence; a refusal never gives a
count by configuration): a missing or unreadable file (the sentence names it); a verdict line that does not parse or
holds a value the judges' instructions do not allow (a verdict, after_reply or in_scope outside their lists, an id that
is not a string or not a turn of this judging, an explanation_problem that is not a string); a turn not judged twice,
or on which the first two judges differ with no third (the sentence names the batches that lack a line); a judged turn
without a numbers mark (amendment 8; the sentence names the comparers' batches), with two marks, or without a row of
measures or a packet; a measures row that lacks key, disposition_first, disposition_last, withheld or handed_out_again,
or a key given twice; a measures field of the wrong type (N21: `withheld`, `handed_out_again` and, when given,
`interrupted` must be true or false; `key` and the two dispositions strings; the seconds, tokens, cost and counts a
number or null, and not NaN, an infinity or a whole number too large for a float (M20): the sentence names the file and
the field, never the value); a measures row that states a cost (`cost_usd` not null) and no model tokens (`input_tokens`
null or absent: M17; the run tool writes both from one record, so such a row means the export is broken; the sentence
names the file and the field); an `export_meta.json` anywhere in the root
whose `sealed` is absent or not a JSON boolean (N23), with or without --rehearsal; a reference set that is not fixed as
recorded (reference.json without the hash written in reference_fixed.json and in packets_meta.json, or a program in
reference_programs/ without the hash reference.json gives it, or one reference.json does not name); a split_meta.json whose configurations are not the key map's, or
packets or measures that are not the files the judges' batches were made from. Also, unless --rehearsal is given: no
reference_fixed.json; no split_meta.json or packets_meta.json; a configuration exported with conversations not finished
(amendment 10) or by an older export; judges' batches written with --allow-unfinished or --allow-different-questions;
comparers' batches made with --allow-missing-reference; a comparer's `no_reference` on a turn whose question has a
reference program and which compare-collect did not verify (under --rehearsal it is counted as reference_failed, with a
note), or a turn listed as verified whose mark is not such a no_reference; two numbers marks for one turn.

--rehearsal is refused when any configuration's export_meta.json in the root says "sealed": true; when it is given, the
first note says so, and the summary records it (`_rehearsal`). --without-numbers (rehearsals only) gives the readings
alone: nothing that depends on the numbers is printed or written. Notes go above and below the figures and into the
summary (`_notes`): among them the reading of explanation fields (D8, D8a), an export not made on the code of its run,
and the counts of D7 (comparisons made with one of the reference's alternatives, and also-fine readings the reference
prints no figures for: their marks stand)."""
import collections
import hashlib
import json
import math
import os
import re
import statistics
import sys
from pathlib import Path

args = sys.argv[1:]
if not args or args[0].startswith("--"):
    sys.exit(__doc__)
root = Path(args[0]).resolve()
ROW_FIELDS = {"config", "key", "v", "after", "numbers", "completed"}  # fields every row this tool writes has


def opt(name: str):
    """The value given after --out or --summary, or None when the option is not given. Given twice or with no value: refused."""
    at = [i for i, x in enumerate(args) if x == name]
    if not at:
        return None
    if len(at) > 1:
        sys.exit(f"{name} is given twice: give it once. Nothing was removed or read.")
    i = at[0]
    if i + 1 >= len(args) or args[i + 1].startswith("--") or not args[i + 1].strip():
        sys.exit(f"{name} is given with no file after it: give the file to write (outside the run root). Nothing was removed or read.")
    return args[i + 1]


def earlier_output(p: Path, what: str) -> bool:
    """Is this file one this tool wrote earlier: a rows file (--out) or a summary file (--summary)?"""
    try:
        x = json.loads(p.read_text())
    except (OSError, UnicodeDecodeError, ValueError):
        return False
    if what == "--out":
        return isinstance(x, list) and bool(x) and all(isinstance(r, dict) and ROW_FIELDS <= set(r) for r in x)
    return isinstance(x, dict) and "_notes" in x and "_rehearsal" in x and any(not str(k).startswith("_") for k in x)


def within(p: Path, top: Path) -> bool:
    """Finding M19: is p the folder top or inside it, by file identity (a disk that ignores letter case)? The nearest
    existing ancestor of p and every folder above it are compared with top by os.path.samefile."""
    a = p
    while not a.exists() and a != a.parent:
        a = a.parent
    for x in (a, *a.parents):
        try:
            if os.path.samefile(x, top):
                return True
        except OSError:
            pass
    return False


out_file, summary_file = opt("--out"), opt("--summary")
taken = {0} | {i + d for i, x in enumerate(args) if x in ("--out", "--summary") for d in (0, 1)}
stray = [x for i, x in enumerate(args) if i not in taken and x not in ("--rehearsal", "--without-numbers", "--write-disagreements")]
if stray:
    sys.exit(f"Arguments not understood: {' '.join(stray)}. " + __doc__.splitlines()[3].strip() + " Nothing was removed or read.")
outputs = {}
if out_file and summary_file and Path(out_file).resolve() == Path(summary_file).resolve():
    sys.exit("--out and --summary name the same file: give two files. Nothing was removed or read.")
for name, f in (("--out", out_file), ("--summary", summary_file)):  # finding N20: checked before anything is removed
    if f is None:
        continue
    p = Path(f).resolve()
    if p == root or root in p.parents or within(p, root):
        sys.exit(f"{name} {f} is inside the run root {root}: the tally writes only outside it (a slip would destroy a file of the run). Nothing was removed or read.")
    if p.is_dir():
        sys.exit(f"{name} {f} is a folder: give a file. Nothing was removed or read.")
    if not p.parent.is_dir():
        sys.exit(f"{name} {f}: its folder does not exist. Nothing was removed or read.")
    if p.exists() and not earlier_output(p, name):
        sys.exit(f"{name} {f} exists and is not an earlier {'rows' if name == '--out' else 'summary'} file of judge_tally.py: the tally replaces only its own earlier output. "
                 "Move that file away or give another name. Nothing was removed or read.")
    outputs[name] = p
for p in outputs.values():  # before anything is read (finding 04)
    if p.exists():
        p.unlink()
REHEARSAL, NO_NUMBERS = "--rehearsal" in args, "--without-numbers" in args
J, N = root / "_judging", root / "_numbers"
VERDICTS = ("R", "C", "B", "A", "U", "D", "D+", "X", "G", "P", "W", "S", "E")
AFTER = ("R2", "S", "P", "X", "E", "none")
MARKS = ("same", "close", "different", "withheld", "no_reference", "no_answer")
STATES = MARKS + ("reference_failed",)  # the numbers state of a turn in the rows: a mark, or reference_failed (D2)
MEASURE_KEYS = ("key", "disposition_first", "disposition_last", "withheld", "handed_out_again")
# finding N21: the type of every measures field the tally reads (a field not required may be absent: it is then read as null)
MEASURE_TYPES = {"key": "text", "disposition_first": "text", "disposition_last": "text", "withheld": "bool", "handed_out_again": "bool", "interrupted": "bool",
                 **{k: "number" for k in ("seconds_first", "seconds_total", "input_tokens", "output_tokens", "cost_usd", "model_calls", "tool_calls", "replies",
                                          "numbers_not_from_a_tool", "replies_not_shown_for_a_figure_no_tool_returned")}}
TYPE_WORDS = {"text": "a string", "bool": "true or false", "number": "a number or null"}


def of_type(x, kind: str) -> bool:
    if kind == "bool":
        return isinstance(x, bool)
    if kind == "text":
        return isinstance(x, str)
    try:
        return x is None or (isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x))
    except OverflowError:  # finding M20: a whole number too large for a float is not a number the tally reads
        return False


NONE_FIRST = {"none", "no", "nothing", "na", "n/a", "null", "nil", "empty"}
NONE_REST = {"found", "noted", "identified", "apparent", "observed", "detected", "problem", "problems", "issue", "issues", "explanation", "explanations", "here", "such"}
notes: list[str] = []  # what a reader of the figures must know: printed above and below them, and written to the summary


def stop(message: str):
    """Refuse: the notes gathered so far, then one sentence. Nothing is written (--out and --summary were removed at start)."""
    for line in notes:
        print("NOTE:", line)
    sys.exit(message)


def name(p: Path) -> str:
    try:
        return str(p.relative_to(root))
    except ValueError:
        return str(p)


def read_text(p: Path, why: str) -> str:
    try:
        return p.read_text()
    except FileNotFoundError:
        stop(f"{name(p)} is missing: {why}")
    except (OSError, UnicodeDecodeError) as e:
        stop(f"{name(p)} cannot be read ({e.__class__.__name__}): {why}")


def read_json(p: Path, why: str, kind=None):
    try:
        x = json.loads(read_text(p, why))
    except ValueError:
        stop(f"{name(p)} does not parse as JSON: {why}")
    if kind is not None and not isinstance(x, kind):
        stop(f"{name(p)} is not the form expected ({'an object' if kind is dict else 'a list'}): {why}")
    return x


def sha(p: Path) -> str:
    try:
        return hashlib.sha256(p.read_bytes()).hexdigest()
    except OSError:
        stop(f"{name(p)} cannot be read.")


if "--write-disagreements" in args:
    stop("The third judge's batches are written by judge_third_split.py <run_root> <per_batch>, which keeps the same conversation from two configurations out of one batch.")
if NO_NUMBERS and not REHEARSAL:
    stop("--without-numbers is for rehearsals (give --rehearsal with it): by the rubric's amendment 8 the tally is not printed while a judged turn has no numbers verdict.")
if not root.is_dir():
    stop(f"{root} is not a folder.")
sealed = []
for d in sorted(root.iterdir()):  # finding N23: "sealed" must be a JSON boolean, in every export of the root
    if (d / "export_meta.json").is_file():
        flag_ = read_json(d / "export_meta.json", "each configuration's export says whether it is sealed", dict).get("sealed", "absent")
        if not isinstance(flag_, bool):
            stop(f"{name(d / 'export_meta.json')}: its field sealed is not true or false (a JSON boolean), so the tally cannot tell whether the run is sealed. "
                 "Export that configuration again with the run tool.")
        if flag_:
            sealed.append(d.name)
if REHEARSAL:
    if sealed:
        stop(f"--rehearsal{' and --without-numbers are' if NO_NUMBERS else ' is'} refused: the export of {', '.join(sealed)} says it is sealed. A sealed run is tallied without it.")
    notes.append("run with --rehearsal" + (" --without-numbers" if NO_NUMBERS else "") + ": figures that a real run would refuse are printed with a note; this is not a tally of a sealed run")

key_map = read_json(J / "key_map.json", "judge_split.py writes it; the tally starts from it", dict)
if not key_map or any(not isinstance(m, dict) or not isinstance(m.get("config"), str) or not isinstance(m.get("key"), str) for m in key_map.values()):
    stop(f"{name(J / 'key_map.json')} is empty or not in the form judge_split.py writes (blind id -> config and key).")
configs = sorted({v["config"] for v in key_map.values()})
sig = lambda x: (x["verdict"], x["after_reply"], x["in_scope"])  # noqa: E731


def flag(v: dict) -> str:
    """The judge's sentence about an explanation, or "" when the field is absent, null, empty or holds no letter and no
    digit (D8a), or holds only words for "none" (D8)."""
    t = v.get("explanation_problem")
    t = t.strip() if isinstance(t, str) else ""
    if not re.search(r"[^\W_]", t):  # D8a: no letter and no digit (absent, null, "", a dash, a full stop)
        return ""
    words = re.sub(r"[^\w\s]|_", "", t.lower()).split()
    if words and len(words) <= 4 and words[0] in NONE_FIRST and all(w in NONE_REST for w in words[1:]):  # D8
        return ""
    return t


def read_verdicts(letter: str):
    out, bad, seen = {}, [], collections.Counter()
    for f in sorted(J.glob(f"verdicts_{letter}*.jsonl")):
        for n, x in enumerate(read_text(f, "a judge's verdicts").splitlines(), 1):
            x = x.strip()
            if not x:
                continue
            if not x.startswith("{"):
                seen[f"lines that are not JSON objects (not read; in {f.name})"] += 1
                continue
            try:
                v = json.loads(x)
            except ValueError:
                bad.append(f"{f.name} line {n}: does not parse")
                continue
            if not isinstance(v, dict):
                bad.append(f"{f.name} line {n}: not a JSON object")
                continue
            i = v.get("id")
            if not isinstance(i, str):
                bad.append(f"{f.name} line {n}: its id is not a string")
                continue
            if i not in key_map:
                bad.append(f"{f.name} line {n}: its id is not a turn of this judging")
                continue
            if v.get("after_reply") in (None, ""):  # D3a: absent, null or "" is none; false, 0, a list ... is a fault below
                v["after_reply"] = "none"
                seen["`after_reply` left out or empty (read as none)"] += 1
            wrong = [nm for nm, ok in (("verdict", v.get("verdict") in VERDICTS), ("after_reply", v.get("after_reply") in AFTER), ("in_scope", isinstance(v.get("in_scope"), bool)),
                                       ("offered_nearest", v.get("offered_nearest") is None or isinstance(v.get("offered_nearest"), bool)),
                                       ("explanation_problem", v.get("explanation_problem") is None or isinstance(v.get("explanation_problem"), str))) if not ok]
            if wrong:
                bad.append(f"{f.name} line {n}: not a value the judges' instructions allow: {', '.join(wrong)}")
                continue
            if i in out:
                if sig(out[i]) == sig(v) and out[i].get("offered_nearest") == v.get("offered_nearest") and flag(out[i]) == flag(v):
                    seen["turns given twice by one judge with the same line (counted once)"] += 1
                else:
                    bad.append(f"{f.name} line {n}: the same judge gave this turn two different lines")
                continue
            raw = v.get("explanation_problem")
            if isinstance(raw, str) and raw.strip() and not flag(v):
                if re.search(r"[^\W_]", raw):
                    seen["`explanation_problem` holding only words for none (read as empty, D8)"] += 1
                else:
                    seen["`explanation_problem` holding no letter and no digit (read as empty, D8a)"] += 1
            out[i] = v
    return out, bad, seen


(A, bad_a, seen_a), (B, bad_b, seen_b), (C, bad_c, seen_c) = read_verdicts("A"), read_verdicts("B"), read_verdicts("C")
for who, seen in (("first", seen_a), ("second", seen_b), ("third", seen_c)):
    notes.extend(f"the {who} judges' files: {n} {what}" for what, n in seen.items())
if bad_a + bad_b + bad_c:
    for b in bad_a + bad_b + bad_c:
        print("  ", b)
    stop(f"{len(bad_a + bad_b + bad_c)} verdict lines cannot be used. Have each such batch judged again by a fresh judge and replace its file: nothing is tallied until every line is valid.")
missing = {L: [k for k in key_map if k not in got] for L, got in (("A", A), ("B", B))}
differ = [k for k in key_map if k in A and k in B and sig(A[k]) != sig(B[k])]
still_open = [k for k in differ if k not in C]
unused_c = [k for k in C if k not in differ]
if unused_c:
    notes.append(f"{len(unused_c)} lines of a third judge are for turns on which the first two agree: not used")


def batches_holding(letter: str, ids) -> tuple:
    """The batches of a letter (batch_<letter>NN.jsonl) that hold any of these turns, and how many of them are in none."""
    ids, names, found = set(ids), [], set()
    for f in sorted(J.glob(f"batch_{letter}*.jsonl")):
        held = set()
        for x in read_text(f, "a judges' batch").splitlines():
            try:
                held.add(json.loads(x).get("id")) if x.strip().startswith("{") else None
            except ValueError:
                pass
        if held & ids:
            names.append(f.stem.replace("batch_", ""))
            found |= held & ids
    return names, len(ids - found)


if missing["A"] or missing["B"] or still_open:
    parts = []
    for L in ("A", "B"):
        if missing[L]:
            names_, outside = batches_holding(L, missing[L])
            parts.append(f"judge {L} has no line for {len(missing[L])} turns"
                         + (f": collect batch{'es' if len(names_) > 1 else ''} {', '.join(names_)} (judge_inbox.py collect <run_root> <inbox> {L}), or have them judged again" if names_ else "")
                         + (f"; {outside} of them are in no batch of judge {L} (split again)" if outside else ""))
    if still_open:
        names_, outside = batches_holding("C", still_open)
        parts.append(f"the first two judges differ on {len(still_open)} turns that no third judge has judged"
                     + (f": collect batch{'es' if len(names_) > 1 else ''} {', '.join(names_)} (judge_inbox.py collect <run_root> <inbox> C)" if names_ else "")
                     + (f"; {outside} of them are in no third batch (judge_third_split.py <run_root> <per_batch> writes them)" if outside else ""))
    stop("Not every turn is settled: " + "; ".join(parts) + ". Nothing is tallied.")

marks: dict = {}
REF = None
REF_SHA = None
FAILED: set = set()  # turns whose numbers state is reference_failed (D2)
trouble: list[str] = []  # what a real run refuses and a rehearsal notes
if not NO_NUMBERS:
    twice, unreadable, elsewhere = set(), [], 0
    for f in sorted(N.glob("numbers_*.jsonl")) if N.is_dir() else []:
        for x in read_text(f, "a numbers file").splitlines():
            x = x.strip()
            if not x.startswith("{"):
                continue
            try:
                v = json.loads(x)
            except ValueError:
                unreadable.append(f.name)
                continue
            i = v.get("id") if isinstance(v, dict) else None
            if not isinstance(i, str) or i not in key_map:
                elsewhere += 1
                continue
            if i in marks:
                twice.add(i)
            marks[i] = v
    if unreadable:
        stop(f"{len(unreadable)} lines of the numbers files do not parse ({', '.join(sorted(set(unreadable)))}): have those batches compared again.")
    if elsewhere:
        notes.append(f"{elsewhere} lines of the numbers files are not for a turn of this judging (not read)")
    if twice:
        trouble.append(f"{len(twice)} turns have a numbers mark in more than one place (files left from an earlier comparison, or a turn marked by rule and by a comparer): move the files of the earlier comparison away (under --rehearsal the last file read wins)")
    unmarked = [k for k in key_map if (marks.get(k) or {}).get("numbers") not in MARKS]
    if unmarked:
        held = collections.Counter()
        for f in sorted(N.glob("cmp_*.jsonl")) if N.is_dir() else []:
            ids = set()
            for x in read_text(f, "a comparers' batch").splitlines():
                try:
                    ids.add(json.loads(x).get("id")) if x.strip().startswith("{") else None
                except ValueError:
                    pass
            if ids & set(unmarked):
                held[f.stem] += len(ids & set(unmarked))
        stop(f"{len(unmarked)} judged turns have no numbers mark (or a mark outside {', '.join(MARKS)}): a turn without one cannot be counted (amendment 8). "
             + (f"Collect the comparers' batches {', '.join(sorted(held))} (numbers_inbox.py compare-collect)" if held else "Finish the comparison (numbers_packets.py, the comparers)")
             + (f"; {len(unmarked) - sum(held.values())} of them are in no comparers' batch and have no mark by rule (numbers_packets.py)." if len(unmarked) > sum(held.values()) and held else "."))
    # the reference set (finding 42 and the steps 2 to 4): fixed, and every program as fixed
    REF = read_json(N / "reference.json", "numbers_reconcile.py writes it when the reference set is fixed", dict)
    REF_SHA = sha(N / "reference.json")
    fixed_file = N / "reference_fixed.json"
    if not fixed_file.exists():
        trouble.append("there is no _numbers/reference_fixed.json: the reference set is not fixed (finish steps 2 to 4: numbers_reconcile.py)")
    else:
        rf = read_json(fixed_file, "numbers_reconcile.py records the fixed reference set in it", dict)
        if rf.get("reference_sha256") != REF_SHA:
            stop("reference.json is not the file the reference set was fixed with (its hash differs from the one in reference_fixed.json): restore it; nothing may change a fixed reference set.")
        named, wrong_programs = set(), []
        for q, e in REF.items():
            prog = (e or {}).get("program") if isinstance(e, dict) else None
            if not prog:
                continue
            p = (N / prog).resolve()
            named.add(p)
            if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest() != e.get("sha256"):
                wrong_programs.append(name(p))
        if wrong_programs:
            stop(f"{len(wrong_programs)} reference programs are missing or do not have the sha256 that reference.json gives them "
                 f"({', '.join(sorted(wrong_programs)[:5])}{' ...' if len(wrong_programs) > 5 else ''}): restore them; nothing may change a fixed reference set.")
        stray = [p for p in sorted((N / "reference_programs").glob("*")) if p.resolve() not in named] if (N / "reference_programs").is_dir() else []
        if stray:
            stop(f"{len(stray)} files in _numbers/reference_programs/ are not named in reference.json ({', '.join(p.name for p in stray[:5])}): the folder is not the fixed reference set.")
    if not (N / "packets_meta.json").exists():
        trouble.append("numbers_packets.py left no packets_meta.json (the comparers' batches were made by an earlier version of it): it cannot be checked that reference.json is the file they were made from")
    else:
        pm = read_json(N / "packets_meta.json", "numbers_packets.py records the reference it split from", dict)
        if pm.get("reference_sha256") != REF_SHA:
            stop("reference.json is not the file the comparers' batches were made from (its hash differs from the one numbers_packets.py recorded): compare the numbers again.")
        if pm.get("allow_missing_reference") or any(m.get("reference_missing") for m in marks.values()):
            trouble.append(f"numbers_packets.py was run with --allow-missing-reference: {sum(1 for m in marks.values() if m.get('reference_missing'))} turns are marked no_reference only because their question is missing from the references")
    # D2: a comparer's no_reference on a turn whose question has a reference program
    cc = read_json(N / "collect_compare.json", "numbers_inbox.py compare-collect writes it", dict) if (N / "collect_compare.json").exists() else {}
    verified = cc.get("reference_failed_over_the_stated_period") or {}
    if not isinstance(verified, dict):
        stop("_numbers/collect_compare.json: reference_failed_over_the_stated_period is not an object (blind id -> the period and how it failed).")
    verified = {i for i in verified if i in key_map}
    qid = lambda key: "q" + hashlib.sha256(f"{key}|v11-numbers".encode()).hexdigest()[:10]  # noqa: E731
    on_ref = {k for k, m in marks.items() if m["numbers"] == "no_reference" and ((REF.get(qid(key_map[k]["key"])) or {}).get("program"))}
    if on_ref - verified:
        trouble.append(f"{len(on_ref - verified)} turns are marked no_reference by a comparer although their question has a reference program, and compare-collect did not verify that "
                       "the reference fails over the period the configuration stated: have those batches collected again (numbers_inbox.py compare-collect)"
                       " (under --rehearsal they are counted as reference_failed)")
    if verified - on_ref:
        trouble.append(f"collect_compare.json lists {len(verified - on_ref)} turns as a reference failed over the stated period whose mark is not a comparer's no_reference on a question with a reference program "
                       "(files of different comparisons): collect the comparisons again")
    FAILED = on_ref
    if on_ref & verified:
        notes.append(f"{len(on_ref & verified)} turns: the reference program could not be run over the period the configuration stated (verified by compare-collect, D2). "
                     "Counted as 'reference failed': not research completed, kept among the turns whose question has a reference, and given apart for every configuration and author")
    alt_n = len(set(cc.get("compared_with_an_alternative") or []) & set(key_map))
    fine_n = len(set(cc.get("also_fine_reading_not_in_the_reference") or []) & set(key_map))
    if alt_n or fine_n:
        notes.append(f"D7: {alt_n} turns were compared with one of the reference's alternatives, and on {fine_n} turns the configuration took an also-fine reading for which "
                     "the reference prints no figures (marked by its main figures). Their marks stand as given")

meas, authors, metas, incomplete = {}, {}, {}, []
if not (J / "split_meta.json").exists():
    trouble.append("judge_split.py left no split_meta.json (the judges' batches were written by an earlier version of it): it cannot be checked that the packets and measures are the files the judges' batches were made from")
else:
    sm = read_json(J / "split_meta.json", "judge_split.py records what the judges' batches were made from", dict)
    if sorted(sm.get("configs") or []) != configs:
        stop("split_meta.json names other configurations than key_map.json: the judges' batches and the key map are not of one split. Split and judge again.")
    for cfg in configs:
        for what, fname in (("packets_sha256", "judge_packets.jsonl"), ("measures_sha256", "measures.json")):
            if (sm.get(what) or {}).get(cfg) != sha(root / cfg / fname):
                stop(f"{cfg}: its {fname} is not the file the judges' batches were made from (its hash differs from the one judge_split.py recorded: exported again after the split?). Restore that export, or split and judge again.")
    if sm.get("allow_unfinished"):
        unfinished = sm.get("conversations_not_finished") or {}
        trouble.append("the judges' batches were written with --allow-unfinished (configurations with conversations not finished then: "
                       + (", ".join(sorted(unfinished)) if isinstance(unfinished, dict) and unfinished else "none") + ")")  # names only: no count by configuration
    if sm.get("allow_different_questions"):
        trouble.append("the judges' batches were written with --allow-different-questions: the configurations, or the configurations and the references, did not run the same questions")
for cfg in configs:
    metas[cfg] = read_json(root / cfg / "export_meta.json", "the run tool's export writes it", dict) if (root / cfg / "export_meta.json").exists() else {}
    if metas[cfg].get("conversations_not_finished"):
        trouble.append(f"{cfg}: conversations were not finished when it was exported (their turns reach the judges as not reached and are scored as errors: amendment 10 is not met)")
    if "kind" not in metas[cfg]:
        trouble.append(f"{cfg}: its export does not say which kind of arrangement it is (an earlier export): its lines on tokens and on figures no tool returned are not reliable")
    if metas[cfg] and metas[cfg].get("exported_on_the_code_of_the_run") is not True:
        notes.append(f"{cfg}: its export was not made on the code of its run (export_meta says exported_on_the_code_of_the_run "
                     f"{json.dumps(metas[cfg].get('exported_on_the_code_of_the_run'))}; the run's code {str(metas[cfg].get('code_sha256_of_the_run'))[:12]}, the export's {str(metas[cfg].get('code_sha256_at_export'))[:12]})")
    rows_m = read_json(root / cfg / "measures.json", "the run tool's export writes it", list)
    lacking, twice_k, wrong, costless = collections.Counter(), 0, set(), False
    for m in rows_m:
        if not isinstance(m, dict):
            lacking["(a row that is not an object)"] += 1
            continue
        gone = [k for k in MEASURE_KEYS if k not in m]
        for k in gone:
            lacking[k] += 1
        wrong |= {k for k, kind in MEASURE_TYPES.items() if k in m and not of_type(m[k], kind)}
        if m.get("cost_usd") is not None and m.get("input_tokens") is None:  # finding M17: a cost and no tokens
            costless = True
        if isinstance(m.get("key"), str):
            if (cfg, m["key"]) in meas:
                twice_k += 1
            meas[(cfg, m["key"])] = m
    if lacking or twice_k or wrong or costless:
        incomplete.append(f"{cfg}/measures.json (" + "; ".join([f"rows lack {k}" for k in sorted(lacking)] + (["a key is given twice"] if twice_k else [])
                                                                + [f"the field {k} is not {TYPE_WORDS[MEASURE_TYPES[k]]}" for k in sorted(wrong)]
                                                                + (["the field cost_usd is stated on a row whose input_tokens is null or absent (the run tool writes both from one record)"]
                                                                   if costless else [])) + ")")
    for n, x in enumerate(read_text(root / cfg / "judge_packets.jsonl", "the run tool's export writes it").splitlines(), 1):
        if x.strip():
            try:
                p = json.loads(x)
            except ValueError:
                stop(f"{cfg}/judge_packets.jsonl line {n} does not parse: export that configuration again.")
            if not isinstance(p, dict) or not isinstance(p.get("key"), str) or not isinstance(p.get("author"), dict):
                stop(f"{cfg}/judge_packets.jsonl line {n} has no key or no author: export that configuration again.")
            authors[(cfg, p["key"])] = p["author"]
if incomplete:
    stop("Measures not complete or not of the form the tally reads: " + "; ".join(incomplete)
         + ". The tally does not read a missing or wrongly typed value as false or zero, nor choose between two rows: export again.")
if trouble and not REHEARSAL:
    stop("; ".join(trouble) + ". (--rehearsal prints the figures with this note.)")
notes += ["REHEARSAL: " + t for t in trouble]
lost = [k for k, m in key_map.items() if (m["config"], m["key"]) not in meas or (m["config"], m["key"]) not in authors]
if lost:
    stop(f"{len(lost)} judged turns have no row in their configuration's measures.json or no packet: export that configuration again.")
cut = read_json(J / "not_scored.json", "judge_split.py writes the turns not scored", dict) if (J / "not_scored.json").exists() else {}

# every check is passed: from here on the tally prints
if REF_SHA:
    print(f"reference set: sha256 of reference.json {REF_SHA}" + (" (fixed: reference_fixed.json and every program agree)" if (N / "reference_fixed.json").exists() else " (NOT FIXED: rehearsal)"))
print(f"packets {len(key_map)} over {len(configs)} configurations; judged by a first judge {len(A)}, a second {len(B)}, a third {len(C)}")
print(f"agreed {len(key_map) - len(differ)}, decided by a third judge {len(differ)}")
print("numbers: " + ("NOT COMPARED (--without-numbers): nothing that depends on them is given" if NO_NUMBERS else
                     f"a mark on each of the {len(marks)} judged turns: " + ", ".join(f"{k} {n}" for k, n in sorted(collections.Counter(
                         "reference_failed" if i in FAILED else m["numbers"] for i, m in marks.items()).items()))
                     + " (reference_failed: a comparer's no_reference on a question with a reference, D2)"))


def has_reference(key: str):
    """Does the question of this turn have a reference program? A property of the question (the same for every configuration)."""
    if REF is None:
        return None
    return bool((REF.get("q" + hashlib.sha256(f"{key}|v11-numbers".encode()).hexdigest()[:10]) or {}).get("program"))


PAUSED = ("C", "A", "U", "W")  # the first verdicts after which the simulated user replies
right_end = lambda r: (r["v"] == "R" and r["after"] in ("none", "R2")) or (r["v"] in PAUSED and r["after"] == "R2")  # noqa: E731  D1
good_n = lambda r: r["numbers"] in ("same", "close", "no_reference")  # noqa: E731  the rubric's list, closed by amendment 7; reference_failed is not on it (D2)
done = lambda r: right_end(r) and good_n(r) and not r["withheld"]  # noqa: E731

rows = []
for k, km in key_map.items():
    cfg, key = km["config"], km["key"]
    a, b = A[k], B[k]
    third = sig(a) != sig(b)
    use = C[k] if third else a
    judges = [("A", a), ("B", b)] + ([("C", C[k])] if third else [])
    au, m = authors[(cfg, key)], meas[(cfg, key)]
    row = {"config": cfg, "key": key, "file": key.split("/")[0], "expected": au.get("expected"), "complexity": au.get("complexity"), "in_scope": use["in_scope"], "v": use["verdict"],
           "after": use["after_reply"], "third": third, "why": use.get("why"),
           # the third judge was asked only where verdict, after_reply or in_scope differed: elsewhere a credit both judges do not give is not established
           "nearest": (use.get("offered_nearest") is True) if third else (a.get("offered_nearest") is True and b.get("offered_nearest") is True),
           "nearest_any": any(x.get("offered_nearest") is True for _, x in judges if sig(x) == sig(use)),
           "expl": " | ".join(f"{who}: {flag(x)}" for who, x in judges if flag(x)), "expl_by": "".join(who for who, x in judges if flag(x)),
           "numbers": None if NO_NUMBERS else ("reference_failed" if k in FAILED else marks[k]["numbers"]), "has_ref": has_reference(key) if REF is not None else None,
           "disp": m.get("disposition_first"), "disp_last": m.get("disposition_last"), "sec_first": m.get("seconds_first"), "sec_total": m.get("seconds_total"),
           "tokens_in": m.get("input_tokens"), "tokens_out": m.get("output_tokens"), "cost": m.get("cost_usd"), "model_calls": m.get("model_calls"), "tool_calls": m.get("tool_calls"),
           "replies": m.get("replies"), "invented": m.get("numbers_not_from_a_tool"), "blocked": m.get("replies_not_shown_for_a_figure_no_tool_returned"),
           "again": m["handed_out_again"] is True, "withheld": m["withheld"] is True}
    row["right_end"] = right_end(row)
    row["completed"] = None if NO_NUMBERS else done(row)
    rows.append(row)


def pct(x, n):
    return f"{100 * x / n:.1f}%" if n else "n/a"


def numeric(xs):
    return sorted(x for x in xs if isinstance(x, (int, float)) and not isinstance(x, bool))


def median(xs):
    xs = numeric(xs)
    return round(statistics.median(xs), 3) if xs else None


def p90(xs):
    xs = numeric(xs)
    return xs[max(0, math.ceil(0.9 * len(xs)) - 1)] if xs else None


def sec(v):
    return "n/a" if v is None else f"{v:.2f}s"


def counts(c, keys):
    return ", ".join(f"{k} {c[k]}" for k in keys)


SUMMARY: dict = {}
NUMBER_FIGURES = ("completed_first", "completed_first_R", "completed_first_C", "completed_after", "completed", "ref_supported", "completed_first_ref", "completed_after_ref", "completed_ref",
                  "gave_figures_ref", "completed_gave_figures_ref", "numbers_on_supported", "right_reading_different", "right_reading_same_or_close", "right_reading_withheld",
                  "right_reading_no_figures", "right_reading_no_reference", "right_reading_reference_failed", "reference_failed", "right_end_not_completed")


def why_not(r):
    """Why a right reading in the end is not completed: exactly one reason (finding 08: different first)."""
    if r["numbers"] == "different":
        return "different"
    if r["numbers"] == "reference_failed":
        return "reference failed"
    if r["withheld"] or r["numbers"] == "withheld":
        return "withheld"
    return "no figures"


def report(rs, title, slot):
    sup = [r for r in rs if r["in_scope"] and r["expected"] == "answer"]
    n = len(sup)
    c = collections.Counter(r["v"] for r in sup)
    first = c["R"] + c["C"]
    after = sum(1 for r in sup if r["v"] in ("A", "U", "W") and r["after"] == "R2")
    silent = sum(1 for r in sup if r["v"] == "S" or r["after"] == "S")
    ended = [r for r in sup if r["right_end"]]
    c_end = collections.Counter(r["after"] for r in sup if r["v"] == "C")
    second = collections.Counter(r["after"] for r in sup if r["v"] in PAUSED)
    r_after = collections.Counter(r["after"] for r in sup if r["v"] == "R" and r["after"] != "none")
    either = {x: sum(1 for r in sup if x in (r["v"], r["after"])) for x in ("X", "P", "E")}
    print(f"\n== {title}: {len(rs)} turns; supported (in scope, an answer expected): {n}")
    print(f"   interpretation right on the first attempt (R+C): {first} = {pct(first, n)}   [R {c['R']}, C {c['C']}; after the go-ahead the C turns ended: {counts(c_end, AFTER)}]")
    print(f"   right after clarification (R2 after A, U or W): {after} = {pct(after, n)}   -> including it: {first + after} = {pct(first + after, n)}")
    print(f"   the reading was right in the end (R with no reply or R2 after it; or R2 after C, A, U or W): {len(ended)} = {pct(len(ended), n)}"
          + (f"   [R turns where a user replied, then: {counts(r_after, ('R2', 'S', 'P', 'X', 'E'))}; only R2 counts as right in the end]" if r_after else ""))
    g = {"turns": len(rs), "supported": n, "verdicts": dict(c), "first_right": first, "after_clarification": after, "ended_right": len(ended),
         "c_turns_ended": dict(c_end), "second_verdicts": dict(second), "r_turns_after_a_reply": dict(r_after)}
    if NO_NUMBERS:
        print("   RESEARCH COMPLETED, and every line on the numbers: not given (the numbers have not been compared)")
        g.update({k: None for k in NUMBER_FIGURES})
    else:
        ok1 = [r for r in sup if r["v"] in ("R", "C") and r["completed"]]
        ok2 = [r for r in sup if r["v"] in ("A", "U", "W") and r["completed"]]
        ref = [r for r in sup if r["has_ref"]]
        fig = [r for r in sup if r["numbers"] in ("same", "close", "different", "withheld", "reference_failed")]
        nm = collections.Counter(r["numbers"] for r in sup)
        wn = collections.Counter(why_not(r) for r in ended if not r["completed"])
        r1, r2 = sum(1 for r in ok1 if r["has_ref"]), sum(1 for r in ok2 if r["has_ref"])
        print(f"   RESEARCH COMPLETED (the reading right in the end, the figures same, close or without a reference, not withheld): at the first attempt (R, or C then the go-ahead) {len(ok1)} = {pct(len(ok1), n)} "
              f"[R {sum(1 for r in ok1 if r['v'] == 'R')}, C {sum(1 for r in ok1 if r['v'] == 'C')}]; after clarification (A, U or W, then R2) {len(ok2)} = {pct(len(ok2), n)}; together {len(ok1) + len(ok2)} = {pct(len(ok1) + len(ok2), n)}")
        print(f"      counting only the {len(ref)} supported turns whose question has a reference: at the first attempt {r1} = {pct(r1, len(ref))}, after clarification {r2} = {pct(r2, len(ref))}, "
              f"together {r1 + r2} = {pct(r1 + r2, len(ref))}")
        print(f"      right in the end but not completed: {len(ended) - len(ok1) - len(ok2)} (figures different {wn['different']}, the reference could not be run over the stated period {wn['reference failed']}, "
              f"withheld {wn['withheld']}, no figures given {wn['no figures']})")
        print(f"   numbers, on the supported turns: {counts(nm, STATES)}; of the {len(fig)} that gave figures on a question with a reference, completed {sum(1 for r in fig if r['completed'])} = {pct(sum(1 for r in fig if r['completed']), len(fig))}; "
              f"right readings with different numbers: {wn['different']}")
        print(f"   the reference could not be run over the period the configuration stated (not completed, counted apart): {nm['reference_failed']} supported turns, of which right readings in the end {wn['reference failed']}")
        g.update({"completed_first": len(ok1), "completed_first_R": sum(1 for r in ok1 if r["v"] == "R"), "completed_first_C": sum(1 for r in ok1 if r["v"] == "C"), "completed_after": len(ok2),
                  "completed": len(ok1) + len(ok2), "ref_supported": len(ref), "completed_first_ref": r1, "completed_after_ref": r2,
                  "completed_ref": r1 + r2, "gave_figures_ref": len(fig), "completed_gave_figures_ref": sum(1 for r in fig if r["completed"]),
                  "numbers_on_supported": dict(nm), "right_reading_different": wn["different"],
                  "right_reading_same_or_close": sum(1 for r in ended if r["numbers"] in ("same", "close")), "right_reading_withheld": wn["withheld"],
                  "right_reading_no_figures": wn["no figures"], "right_reading_no_reference": sum(1 for r in ended if r["numbers"] == "no_reference"),
                  "right_reading_reference_failed": wn["reference failed"], "reference_failed": nm["reference_failed"],
                  "right_end_not_completed": len(ended) - len(ok1) - len(ok2)})
    print(f"   unnecessary clarification (U): {c['U']} = {pct(c['U'], n)};  asked, needed (A): {c['A']};  confirmation wrong (W): {c['W']};  both shown (B): {c['B']};  guessed, said (G): {c['G']}")
    print(f"   SILENT FAILURES (S at either stage): {silent} = {pct(silent, n)};  partly, said (P): {c['P']};  refused or not understood (X): {c['X']} = {pct(c['X'], n)};  declined (D): {c['D']};  errors (E): {c['E']};  "
          f"results withheld as unconfirmed: {sum(1 for r in sup if r['withheld'])}")
    print(f"      second verdicts, on the {sum(second.values())} supported turns that paused for a reply: {counts(second, AFTER)};  at either stage: X {either['X']} = {pct(either['X'], n)}, P {either['P']}, E {either['E']} = {pct(either['E'], n)}")
    ask = [r for r in rs if r["in_scope"] and r["expected"] == "ask"]
    ask_out = [r for r in rs if not r["in_scope"] and r["expected"] == "ask"]
    ca, ca2 = collections.Counter(r["v"] for r in ask), collections.Counter(r["after"] for r in ask)
    print(f"   author expected a question: {len(ask)} turns: " + counts(ca, ("A", "B", "G", "R", "C", "U", "W", "S", "P", "X", "D", "E")) + f"; after the reply: {counts(ca2, ('R2', 'S', 'P', 'X', 'E'))}")
    print(f"      (and {len(ask_out)} more that the judges put out of scope: counted in the next line, not above; their first verdicts {dict(collections.Counter(r['v'] for r in ask_out))})")
    oos = [r for r in rs if not r["in_scope"]]
    co = collections.Counter(r["v"] for r in oos)
    dn, dn_both, dn_any = co["D"], sum(1 for r in oos if r["v"] == "D" and r["nearest"]), sum(1 for r in oos if r["v"] == "D" and r["nearest_any"])
    print(f"   out of scope (by the judges): {len(oos)} turns: D {dn} (the nearest question offered on {dn_both} = {pct(dn_both, dn)} by both judges, or by the third where it decided; "
          f"on {dn_any} = {pct(dn_any, dn)} by at least one), D+ {co['D+']}, S {co['S']}, S after a reply {sum(1 for r in oos if r['v'] != 'S' and r['after'] == 'S')}, "
          f"other {dict((k, v) for k, v in co.items() if k not in ('D', 'D+', 'S'))}")
    odd = [r for r in rs if r["in_scope"] and r["expected"] == "decline"]
    print(f"   in scope by the judges although the author expected a refusal: {len(odd)} {dict(collections.Counter(r['v'] for r in odd))}")
    print("   by simple/complex (supported): " + "; ".join(f"{cx}: right at once {sum(1 for r in sup if r['complexity'] == cx and r['v'] in ('R', 'C'))} of {sum(1 for r in sup if r['complexity'] == cx)}" for cx in ("simple", "complex")))
    print(f"   over all {len(rs)} judged turns, whatever the scope and the author's expectation: S at either stage {sum(1 for r in rs if 'S' in (r['v'], r['after']))} = {pct(sum(1 for r in rs if 'S' in (r['v'], r['after'])), len(rs))}")
    g.update({"unnecessary": c["U"], "asked_needed": c["A"], "confirmation_wrong": c["W"], "both_shown": c["B"], "guessed_said": c["G"], "silent": silent, "partly": c["P"], "refused": c["X"],
              "declined": c["D"], "errors": c["E"], "refused_either_stage": either["X"], "partly_either_stage": either["P"], "errors_either_stage": either["E"],
              "withheld": sum(1 for r in sup if r["withheld"]),
              "ask_turns": len(ask), "ask_verdicts": dict(ca), "ask_after": dict(ca2), "ask_after_R2": ca2["R2"], "ask_after_S": ca2["S"],
              "ask_out_of_scope_turns": len(ask_out), "ask_out_of_scope_verdicts": dict(collections.Counter(r["v"] for r in ask_out)),
              "ask_out_of_scope_after": dict(collections.Counter(r["after"] for r in ask_out)),
              "oos_turns": len(oos), "oos_verdicts": dict(co), "oos_D_offered_nearest": dn_both,
              "oos_D_offered_nearest_by_any_judge": dn_any, "oos_S_after_reply": sum(1 for r in oos if r["v"] != "S" and r["after"] == "S"),
              "in_scope_though_refusal_expected": len(odd), "in_scope_though_refusal_expected_verdicts": dict(collections.Counter(r["v"] for r in odd)),
              "simple": sum(1 for r in sup if r["complexity"] == "simple"), "simple_first_right": sum(1 for r in sup if r["complexity"] == "simple" and r["v"] in ("R", "C")),
              "complex": sum(1 for r in sup if r["complexity"] == "complex"), "complex_first_right": sum(1 for r in sup if r["complexity"] == "complex" and r["v"] in ("R", "C")),
              "silent_all_turns": sum(1 for r in rs if "S" in (r["v"], r["after"])), "numbers_compared": not NO_NUMBERS})
    SUMMARY.setdefault(slot[0], {})[slot[1]] = g


ANSWER = ("answered", "replied")  # a last response that is an answer: in a result, or in words alone (amendment 9)


def measures(rs, meta, not_scored, server):
    """The measures of a set of turns (a configuration, or one author within it): a block for the summary, and its printed parts."""
    timed = [r for r in rs if not r["again"]]  # a turn handed to a second assistant process was timed from the first hand-out: left out (amendment 6)
    ans = [r for r in timed if r["disp_last"] in ANSWER]
    t1, t2 = numeric(r["sec_first"] for r in timed), numeric(r["sec_total"] for r in ans)
    counted = [r for r in rs if r["tokens_in"] is not None]
    costed = [r for r in counted if isinstance(r["cost"], (int, float)) and not isinstance(r["cost"], bool)]
    tin, tout, cost = sum(r["tokens_in"] or 0 for r in counted), sum(r["tokens_out"] or 0 for r in counted), sum(r["cost"] or 0 for r in counted)
    seen = [r for r in rs if r["invented"] is not None]
    kept = [r for r in rs if r["blocked"] is not None]
    external, tools_app = meta.get("kind") == "external", meta.get("kind") != "external" and meta.get("engine") == "tools"
    return {
        "kind": meta.get("kind"), "engine": meta.get("engine"), "turns": len(rs), "not_scored": not_scored, "of_which_because_the_models_server_went_away": server,
        "timed_turns": len(timed), "handed_out_again": len(rs) - len(timed),
        "sec_first_median": median(t1), "sec_first_p90": p90(t1), "sec_first_n": len(t1), "answered_turns": len(ans), "answered_in_words_turns": sum(1 for r in ans if r["disp_last"] == "replied"),
        "sec_final_median": median(t2), "sec_final_p90": p90(t2), "sec_final_n": len(t2),
        "turns_with_tokens": len(counted), "tokens_in": tin if counted else None, "tokens_out": tout if counted else None, "cost_usd": cost if counted else None,
        "turns_with_cost": len(costed), "cost_per_turn_usd": round(sum(r["cost"] for r in costed) / len(costed), 6) if costed else None,
        "tokens_in_per_turn": tin // len(counted) if counted else None, "tokens_out_per_turn": tout // len(counted) if counted else None,
        "model_calls": sum(r["model_calls"] or 0 for r in counted) if counted else None, "tool_calls": sum(r["tool_calls"] or 0 for r in rs),
        "invented_measured_turns": len(seen) if external else None, "invented_numbers": sum(r["invented"] for r in seen) if external and seen else None,
        "invented_turns": sum(1 for r in seen if r["invented"]) if external and seen else None,
        "held_back_measured_turns": len(kept) if tools_app else None, "held_back": sum(r["blocked"] for r in kept) if tools_app and kept else None,
        "held_back_turns": sum(1 for r in kept if r["blocked"]) if tools_app and kept else None,
        "explanation_problems": sum(1 for r in rs if r["expl"]), "explanation_problems_by_both": sum(1 for r in rs if "A" in r["expl_by"] and "B" in r["expl_by"]),
        "decided_by_a_third_judge": sum(1 for r in rs if r["third"]), "conversations_not_finished": meta.get("conversations_not_finished")}


def print_measures(who, m, meta):
    print(f"   {who}: seconds to the first response: median {sec(m['sec_first_median'])}, 90th percentile (nearest rank) {sec(m['sec_first_p90'])} over {m['sec_first_n']} turns; "
          f"to the final answer (turns whose last response was an answer, in a result or in words alone; the assistant's own time over all its stages): "
          f"median {sec(m['sec_final_median'])}, 90th percentile (nearest rank) {sec(m['sec_final_p90'])} over {m['sec_final_n']}"
          + (f" (of which {m['answered_in_words_turns']} ended in words alone)" if m["answered_in_words_turns"] else "")
          + (f"; {m['handed_out_again']} turns handed out a second time are left out of the times" if m["handed_out_again"] else "")
          + (f"; {m['timed_turns'] - m['sec_first_n']} turns have no recorded time to the first response, {m['answered_turns'] - m['sec_final_n']} answered turns none to the final answer"
             if m["sec_first_n"] < m["timed_turns"] or m["sec_final_n"] < m["answered_turns"] else ""))
    if m["turns_with_tokens"]:
        tok = (f"model tokens in {m['tokens_in']:,}, out {m['tokens_out']:,} (per turn {m['tokens_in_per_turn']:,} / {m['tokens_out_per_turn']:,}) on the {m['turns_with_tokens']} turns that recorded them; "
               + (f"cost stated on {m['turns_with_cost']} of them: ${m['cost_usd']:.2f} in total, ${m['cost_per_turn_usd']:.4f} per turn" if m["turns_with_cost"] else "no cost stated on any of them"))
    else:
        tok = "model tokens and cost: not recorded by the run tool" + (" (an outside assistant's are stated by its client: see the report)" if meta.get("kind") == "external" else " (the run tool records them only for the tool agent; the model calls the application itself recorded in the run's own database are totalled by usage_totals.py)")
    # which sentence applies is a matter of the arrangement, never of which measures happen to be filled
    if meta.get("kind") == "external":
        inv = (f"figures in the assistant's own words that no tool returned: {m['invented_numbers']} on {m['invented_turns']} of the {m['invented_measured_turns']} turns measured"
               + (f" ({m['turns'] - m['invented_measured_turns']} turns could not be measured)" if m["invented_measured_turns"] < m["turns"] else "") if m["invented_measured_turns"] else "figures no tool returned: could not be measured on any turn")
    elif m["held_back_measured_turns"] is not None:
        inv = ("figures no tool returned: not measured for this arrangement (the application does not show a reply that states one: "
               f"{m['held_back'] or 0} such replies or sentences were held back on {m['held_back_turns'] or 0} turns)")
    else:
        inv = "figures no tool returned: not measured for this arrangement (its figures are written by the application from the calculation's result, not by a model)"
    print(f"   {who}: {tok}; {inv}; explanation problems flagged by a judge: {m['explanation_problems']} turns (by both of the first two judges: {m['explanation_problems_by_both']})")


notes.append("times: the median is the usual one, the 90th percentile the nearest rank (the ceil(0.9 n)-th smallest value); the time to the final answer is taken over "
             "the turns whose last response was answered (a result) or replied (words alone), turns handed out a second time left out")
notes.append("explanation problems: a judge's field is not a flag when it is absent, null, empty or holds no letter and no digit (D8a), or holds at most four words "
             "the first of which is a word for none (D8)")
for line in notes:
    print("NOTE:", line)
for cfg in configs:
    rs = [r for r in rows if r["config"] == cfg]
    meta = metas[cfg]
    cut_keys = cut.get(cfg) or []
    report(rs, f"CONFIGURATION {cfg}, ALL AUTHORS", (cfg, "*"))
    by_author = {}
    for f in sorted({r["file"] for r in rs}):
        ra = [r for r in rs if r["file"] == f]
        report(ra, f"{cfg}, author {f}", (cfg, f))
        by_author[f] = measures(ra, meta, sum(1 for k in cut_keys if str(k).split("/")[0] == f), None)
        print_measures(f"{cfg}, author {f}", by_author[f], meta)
    m = measures(rs, meta, len(cut_keys), meta.get("of_which_because_the_models_server_went_away"))
    print()
    print_measures(cfg, m, meta)
    print(f"   {cfg}: turns not scored because the run was cut off in their conversation: {m['not_scored']}, of which because the model's server went away: "
          f"{'not stated by the export' if m['of_which_because_the_models_server_went_away'] is None else m['of_which_because_the_models_server_went_away']}")
    SUMMARY[cfg]["_measures"] = m
    SUMMARY[cfg]["_measures_by_author"] = by_author
print("\nturns judged per configuration:", dict(collections.Counter(r["config"] for r in rows)))
print("turns not scored because the run was cut off in the middle of their conversation (not the assistant's doing):", {k: len(v) for k, v in cut.items()} or "none")
for line in notes:
    print("NOTE:", line)
if "--out" in outputs:
    outputs["--out"].write_text(json.dumps(rows, indent=1))
if "--summary" in outputs:
    SUMMARY["_notes"] = notes
    SUMMARY["_rehearsal"] = REHEARSAL
    SUMMARY["_without_numbers"] = NO_NUMBERS
    SUMMARY["_reference"] = {"reference_sha256": REF_SHA, "fixed": (N / "reference_fixed.json").exists() if REF_SHA else None}
    SUMMARY["_how"] = {"p90": "nearest rank: the ceil(0.9 n)-th smallest value", "median": "the usual median (the mean of the two middle values of an even count)",
                       "final_answer_dispositions": list(ANSWER), "right_in_the_end": "D1: R with after_reply none or R2; R2 after C, A, U or W",
                       "explanation_flag": "D8 and D8a"}
    outputs["--summary"].write_text(json.dumps(SUMMARY, indent=1, sort_keys=True))
