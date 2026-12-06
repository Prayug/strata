"""Check the registered tally's two files against the run root, then compare it with the two tallies written separately.

    tally_crosscheck.py <run_root> <summary.json> <rows.json> [--python PATH] [--keep DIR]

`summary.json` and `rows.json` are what `judge_tally.py --summary` and `--out` wrote for <run_root>. --python is the
interpreter the other programs are run with (default: this one); --keep is the folder their files are written to (a new
temporary folder by default; it may not lie inside the run root, tested by file identity and not by spelling: finding
M19). Exit 0 only when everything below holds; 1 otherwise.

1. The rows and the summary against the root's own files. This program reads the root again by itself: the key map,
   every judge's line, the numbers marks, reference.json, collect_compare.json, every configuration's measures.json,
   judge_packets.jsonl, export_meta.json and not_scored.json. From them it builds, by the registered rule, the row of
   every judged turn and every key of the summary, and requires the registered files to equal them:
   - every field of every row (the settled verdict, after_reply and in_scope, the third judge, offered_nearest, the
     explanation flags, the numbers state, has_ref, the author's fields, the measures, right_end, completed), one row
     per turn of the key map. A field the program does not know is NOT CHECKED. `right_end` and `completed` are also
     checked against D1 and D2 applied to the row's own fields (finding N19).
   - the settled line: the first judge's when the first two agree on verdict, after_reply (absent, null or "" read as
     none, D3a) and in_scope, else the third judge's. A line the judges' instructions do not allow is itself a fault
     here (the tally refuses such lines).
   - explanation problems (finding N16) are counted from the judges' files: a turn counts when any judge who judged it
     (the first two, and the third where they differ) wrote a field that is a flag by D8 and D8a (absent, null, "",
     no letter and no digit, or at most four words beginning with a word for none: not a flag).
   - a row's numbers state is `reference_failed` exactly when its turn is listed in collect_compare.json under
     `reference_failed_over_the_stated_period` (blind ids, through the key map) and its question has a program in
     reference.json (D2, finding N17); otherwise it is the mark in the numbers files. Anything else is NOT AGREEING.
   - every key of the summary (finding N18): each figure of every configuration, of all its authors together and of
     each author, the measures of each configuration (`_measures`) and of each author (`_measures_by_author`, with the
     turns not scored and the export's own counts), `_reference` (the sha256 of the root's reference.json, and whether
     reference_fixed.json exists; outside --rehearsal it must record that hash), `_rehearsal` (a boolean, false on a
     root where an export says sealed), `_without_numbers` (a boolean, only with --rehearsal). `_notes` and `_how`
     are text: they must be what judge_tally.py writes when it is run again on this root with the same flags (this shows
     they were not changed after the tally wrote them, not that the tally's notes are right). A key this program does
     not know is printed after NOT CHECKED and makes it exit 1. Values are compared exactly (a count and a boolean, or
     null and 0, are not the same); times and costs to within 1e-9.
   On a summary made with --without-numbers every figure that depends on the numbers must be null (finding N22).
   A measures field of a type the tally refuses (N21; also a whole number too large for a float, M20) is NOT AGREEING,
   named by its file and field; such a whole number is not carried into the rows built here. When w1 or w2 (step 2,
   run first) does not produce its figures on a root whose measures hold such a field, the message names the file and
   the field instead of the program's own error.

2. The comparison with `independent_tally/w1_tally.py` and `w2_tally.py` (two programs written by separate agents from
   the rubric and a list of figure names, without sight of judge_tally.py or of each other; given --without-numbers
   when the summary was made with it). Every figure of that list is compared, for every configuration, for all authors
   together and for each author; on a --without-numbers summary the figures that depend on the numbers (ref_supported
   included) are left out. Three programs written from the same rubric agree on most figures. Where they differ, the
   rubric's words left a choice, or a decision of judgment taken after the two programs were written changed the
   registered rule; each is listed below. A difference is accepted only when it is EXACTLY what the other program's
   documented choice produces, worked out again here from the rows built in step 1 (and, for choice 7, from the judges'
   files), AND the registered figure is what the registered rule gives from the same rows. Any other difference is
   listed as UNEXPLAINED. Figures the two programs do not give are not compared with them (step 1 checks them).

The documented choices (the registered tally's first):

 1. A right reading whose answer held no figure (`no_answer`): never completed (amendment 7 closes the list: same, close,
    no reference). w1 completes it when the question has no reference (its note 4c).
 2. A reference that could not be run over the period the configuration stated (D2: a comparer's `no_reference` on a
    question with a reference program, verified by compare-collect and listed in collect_compare.json; in the rows its
    state is `reference_failed`, and step 1 has checked that the rows so marked are exactly the turns listed): the
    registered tally does not count it completed, keeps it among the turns whose question has a reference, and counts it
    apart. w1 and w2 read the comparer's mark `no_reference` as completing (their notes 4 and 5); w1 keeps the turn among
    the turns with a reference (by reference.json, its note 5), so it also completes it there; w2 takes it out of them
    (its note 6). Both show it under no_reference in the marks.
 3. X, P and E: first verdicts, with the either-stage figures beside them. w2 counts them at either stage (its note 8).
 4. Turns on which the author expected a question: those the judges found in scope, the others given apart. w1 and w2
    count them whatever the scope (notes 9 and 10).
 5. The 90th percentile: nearest rank. w2 interpolates (its note 16).
 6. Seconds to the final answer: every turn whose last response was an answer, in a result or in words alone
    (amendment 9: "every turn that ended in an answer"). w1 and w2 take the turns whose last response showed a result
    (notes 12 and 15).
 7. An explanation problem: a judge's sentence, not a field that holds only words for "none" (D8) or no letter and no
    digit (D8a). w1 and w2 count any non-empty field. Accepted only when the turns on which the two counts differ are
    exactly the turns whose non-empty fields (of the judges who judged them) are all of that kind (finding N16).
 8. Cost: the total over the turns that recorded tokens (0 when none of them states a cost). w1 gives no cost when no
    turn states one.
 9. Figures no tool returned, and replies held back: reported for the arrangement they apply to (amendment 3). w1 and
    w2 total them wherever a value is recorded.
10. R followed by S, P, X or E after a reply (D1): not right in the end, so neither completed nor a right reading with
    different numbers. w1 and w2 read every first verdict R as a right reading (w1 note 3, w2 note 3).

Known causes of exit 1 on a correct tally (finding M18). The two programs read judges' lines that the registered rule
does not use. (a) A third judge's line for a turn on which the first two agree: the tally notes such lines as not used,
w1 reads their explanation field; when it holds a flag, choice 7 cannot explain the difference and
`explanation_problems` is UNEXPLAINED although step 1 agreed. (b) A turn a judge gave twice: the tally reads the first
line and accepts the repeat only when it counts the same; w1 reads the last line (UNEXPLAINED as in a, when the two
fields are read differently), and w2 refuses any repeat that differs at all, so that this program stops with "w2 did not
produce its figures". The first cannot arise when the third split is made as the order of the steps says (its batches
hold only the turns on which the first two differ). If either arises, the exit 1 is decided in the scoring log.

Prints counts, the names of the fields and keys that do not agree (for the summary, with the two values: it is run
after the tally has printed), and for the rows only how many rows differ in which field, never a turn."""
import collections
import hashlib
import json
import math
import os
import re
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
VERDICTS = ("R", "C", "B", "A", "U", "D", "D+", "X", "G", "P", "W", "S", "E")
AFTER = ("R2", "S", "P", "X", "E", "none")
PAUSED = ("C", "A", "U", "W")
COMPLETING = ("same", "close", "no_reference")
ANSWER = ("answered", "replied")
NONE_FIRST = {"none", "no", "nothing", "na", "n/a", "null", "nil", "empty"}
NONE_REST = {"found", "noted", "identified", "apparent", "observed", "detected", "problem", "problems", "issue", "issues", "explanation", "explanations", "here", "such"}
NUMBER_FIGURES = ("completed_first", "completed_first_R", "completed_first_C", "completed_after", "completed", "ref_supported", "completed_first_ref", "completed_after_ref",
                  "completed_ref", "gave_figures_ref", "completed_gave_figures_ref", "numbers_on_supported", "right_reading_different", "right_reading_same_or_close",
                  "right_reading_withheld", "right_reading_no_figures", "right_reading_no_reference", "right_reading_reference_failed", "reference_failed", "right_end_not_completed")
MEASURE_TYPES = {"key": str, "disposition_first": str, "disposition_last": str, "withheld": bool, "handed_out_again": bool, "interrupted": bool}
MEASURE_NUMBERS = ("seconds_first", "seconds_total", "input_tokens", "output_tokens", "cost_usd", "model_calls", "tool_calls", "replies", "numbers_not_from_a_tool",
                   "replies_not_shown_for_a_figure_no_tool_returned")
# the figures of the list the two programs give (step 2)
GROUP = ["turns", "supported", "verdicts", "first_right", "after_clarification", "completed_first", "completed_after", "completed", "ref_supported", "completed_first_ref", "completed_after_ref",
         "completed_ref", "numbers_on_supported", "right_reading_different", "unnecessary", "silent", "refused", "partly", "errors", "withheld", "ask_turns", "ask_verdicts", "ask_after_R2",
         "ask_after_S", "oos_turns", "oos_verdicts", "oos_D_offered_nearest", "simple", "simple_first_right", "complex", "complex_first_right"]
MEAS = ["turns", "not_scored", "sec_first_median", "sec_first_p90", "sec_first_n", "sec_final_median", "sec_final_p90", "sec_final_n", "handed_out_again", "tokens_in", "tokens_out", "cost_usd",
        "turns_with_tokens", "explanation_problems", "invented_numbers", "invented_turns", "held_back", "held_back_turns", "decided_by_a_third_judge"]
CAUSES = {1: "no figures given on a question without a reference (w1 completes it)",
          2: "a reference that could not be run over the stated period, D2 (w1, w2 count the comparer's no_reference as completing; w2 also takes the turn out of those with a reference)",
          3: "X, P, E at either stage (w2)", 4: "turns where a question was expected, whatever the scope (w1, w2)", 5: "the 90th percentile by interpolation (w2)",
          6: "seconds to the final answer over turns that ended in a shown result only (w1, w2)",
          7: "any non-empty explanation field counted as a flag, words for none and fields with no letter or digit included, D8 and D8a (w1, w2)",
          8: "no cost when no turn states one (w1)", 9: "figures no tool returned / replies held back totalled wherever recorded (w1, w2)",
          10: "R followed by S, P, X or E after a reply read as right in the end, D1 (w1, w2)"}
MISSING = object()


# ---------------------------------------------------------------------------------------------------- small helpers
def is_flag(x) -> str:
    """D8 and D8a: the judge's sentence, or "" when the field is absent, null, empty, holds no letter and no digit, or
    holds at most four words of which the first is a word for none and every other one of the list."""
    t = x.strip() if isinstance(x, str) else ""
    if not re.search(r"[^\W_]", t):
        return ""
    words = re.sub(r"[^\w\s]|_", "", t.lower()).split()
    if words and len(words) <= 4 and words[0] in NONE_FIRST and all(w in NONE_REST for w in words[1:]):
        return ""
    return t


def non_empty(x) -> bool:
    """The two programs' reading of the explanation field: any non-empty text."""
    return bool(str(x or "").strip())


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def finite(x) -> bool:
    """A number the tally reads: not NaN, not an infinity, and (finding M20) not a whole number too large for a float."""
    try:
        return math.isfinite(x)
    except OverflowError:
        return False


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


def qid(key: str) -> str:
    return "q" + hashlib.sha256(f"{key}|v11-numbers".encode()).hexdigest()[:10]


def numeric(xs):
    return sorted(x for x in xs if isinstance(x, (int, float)) and not isinstance(x, bool))


def nearest(xs):
    xs = sorted(xs)
    return xs[max(1, math.ceil(0.9 * len(xs))) - 1] if xs else None


def interpolated(xs, q):
    if not xs:
        return None
    s = sorted(xs)
    pos = (len(s) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(s) - 1)
    return round(s[lo] + (s[hi] - s[lo]) * (pos - lo), 3)


def exact(a, b) -> bool:
    """The registered value and the recomputed one are the same: types too (a boolean is not a count, null is not 0)."""
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(exact(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(exact(x, y) for x, y in zip(a, b))
    return type(a) is type(b) and a == b


def same(a, b, tol=0.05):
    """For the comparison with the two programs: a count they leave out of an object is 0."""
    a, b = (0 if a is MISSING else a), (0 if b is MISSING else b)
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= tol
    if isinstance(a, dict) and isinstance(b, dict):
        return all(same(a.get(k, 0), b.get(k, 0), tol) for k in set(a) | set(b))
    return a == b


def show(v):
    return "missing" if v is MISSING else json.dumps(v)


def right_end(r) -> bool:
    """D1."""
    return (r["v"] == "R" and r["after"] in ("none", "R2")) or (r["v"] in PAUSED and r["after"] == "R2")


def done(r) -> bool:
    """Research completed by the registered rule (the rubric, amendment 7, D2): reference_failed is not on the list."""
    return right_end(r) and r["numbers"] in COMPLETING and not r["withheld"]


# ---------------------------------------------------------------------------------------------------- the root
def read_root(root: Path, no_numbers: bool) -> dict:
    """Everything the registered tally reads, read again here. Faults go to raw["problems"] (each a NOT AGREEING)."""
    J, N = root / "_judging", root / "_numbers"
    problems = []

    def load(p, default=MISSING):
        try:
            return json.loads(p.read_text())
        except FileNotFoundError:
            if default is MISSING:
                problems.append(f"{p.relative_to(root)} is missing")
            return None if default is MISSING else default
        except (OSError, UnicodeDecodeError, ValueError):
            problems.append(f"{p.relative_to(root)} cannot be read as JSON")
            return None if default is MISSING else default

    def jsonl(p):
        out = []
        try:
            text = p.read_text()
        except (OSError, UnicodeDecodeError):
            problems.append(f"{p.relative_to(root)} cannot be read")
            return out
        for x in text.splitlines():
            x = x.strip()
            if not x.startswith("{"):
                continue
            try:
                out.append(json.loads(x))
            except ValueError:
                out.append(MISSING)
        return out

    key_map = load(J / "key_map.json")
    if not isinstance(key_map, dict) or any(not isinstance(m, dict) or not isinstance(m.get("config"), str) or not isinstance(m.get("key"), str) for m in key_map.values()):
        raise SystemExit("_judging/key_map.json is missing or not in the form judge_split.py writes: nothing can be checked.")
    configs = sorted({m["config"] for m in key_map.values()})
    # the judges' lines: every line by letter and id (the two programs read the last one), and the line the tally reads
    lines = {L: collections.defaultdict(list) for L in "ABC"}
    first = {L: {} for L in "ABC"}
    bad = 0
    for L in "ABC":
        for f in sorted(J.glob(f"verdicts_{L}*.jsonl")):
            for v in jsonl(f):
                if not isinstance(v, dict) or not isinstance(v.get("id"), str) or v["id"] not in key_map:
                    bad += 1
                    continue
                lines[L][v["id"]].append(v)
                after = v.get("after_reply")
                after = "none" if after is None or after == "" else after  # D3a
                ok = (v.get("verdict") in VERDICTS and isinstance(after, str) and after in AFTER and isinstance(v.get("in_scope"), bool)
                      and (v.get("offered_nearest") is None or isinstance(v.get("offered_nearest"), bool))
                      and (v.get("explanation_problem") is None or isinstance(v.get("explanation_problem"), str)))
                if not ok:
                    bad += 1
                    continue
                s = dict(v, after_reply=after)
                if v["id"] in first[L]:
                    o = first[L][v["id"]]
                    if (o["verdict"], o["after_reply"], o["in_scope"], o.get("offered_nearest"), is_flag(o.get("explanation_problem"))) != \
                            (s["verdict"], s["after_reply"], s["in_scope"], s.get("offered_nearest"), is_flag(s.get("explanation_problem"))):
                        problems.append(f"judge {L} gave one turn two different lines (the tally refuses this)")
                    continue
                first[L][v["id"]] = s
    if bad:
        problems.append(f"{bad} lines of the judges' files cannot be used (a value the judges' instructions do not allow, or an id that is not a turn of this judging): the tally refuses them")
    # numbers
    marks, failed, verified, reference, ref_sha, cc = {}, set(), set(), None, None, {}
    if not no_numbers:
        for f in sorted(N.glob("numbers_*.jsonl")) if N.is_dir() else []:
            for v in jsonl(f):
                if isinstance(v, dict) and isinstance(v.get("id"), str) and v["id"] in key_map:
                    marks[v["id"]] = v
        reference = load(N / "reference.json")
        if not isinstance(reference, dict):
            reference = {}
        ref_sha = sha(N / "reference.json") if (N / "reference.json").is_file() else None
        cc = load(N / "collect_compare.json", default={}) if (N / "collect_compare.json").exists() else {}
        listed = (cc or {}).get("reference_failed_over_the_stated_period") or {}
        if not isinstance(listed, dict):
            problems.append("_numbers/collect_compare.json: reference_failed_over_the_stated_period is not an object")
            listed = {}
        verified = {i for i in listed if i in key_map}
        failed = {i for i in verified if ((reference.get(qid(key_map[i]["key"])) or {}) if isinstance(reference.get(qid(key_map[i]["key"])), dict) else {}).get("program")}
    # each configuration's export
    measures, packets, metas, sealed, wrong = {}, {}, {}, [], set()
    for d in sorted(root.iterdir()):
        if (d / "export_meta.json").is_file():
            m = load(d / "export_meta.json") or {}
            if not isinstance(m.get("sealed") if isinstance(m, dict) else None, bool):
                problems.append(f"{d.name}/export_meta.json: sealed is not true or false (the tally refuses this)")
            elif m["sealed"]:
                sealed.append(d.name)
    for cfg in configs:
        metas[cfg] = (load(root / cfg / "export_meta.json") or {}) if (root / cfg / "export_meta.json").exists() else {}
        if not isinstance(metas[cfg], dict):
            metas[cfg] = {}
        rows_m = load(root / cfg / "measures.json")
        for m in rows_m if isinstance(rows_m, list) else []:
            if not isinstance(m, dict):
                continue
            for k, kind in MEASURE_TYPES.items():
                if k in m and not isinstance(m[k], kind):
                    wrong.add(f"{cfg}/measures.json {k}")
            for k in MEASURE_NUMBERS:
                if m.get(k) is not None and (isinstance(m[k], bool) or not isinstance(m[k], (int, float)) or not finite(m[k])):
                    wrong.add(f"{cfg}/measures.json {k}")
                    if isinstance(m[k], int) and not isinstance(m[k], bool):  # M20: too large for a float; kept out of the rows built here
                        m[k] = None
            if isinstance(m.get("key"), str):
                measures[(cfg, m["key"])] = m
        for p in jsonl(root / cfg / "judge_packets.jsonl"):
            if isinstance(p, dict) and isinstance(p.get("key"), str) and isinstance(p.get("author"), dict):
                packets[(cfg, p["key"])] = p["author"]
    for w in sorted(wrong):
        problems.append(f"{w}: a field of the wrong type (the tally refuses it)")
    cut = load(J / "not_scored.json", default={}) if (J / "not_scored.json").exists() else {}
    return {"root": root, "key_map": key_map, "configs": configs, "lines": lines, "first": first, "marks": marks, "failed": failed, "verified": verified,
            "reference": reference, "ref_sha": ref_sha, "cc": cc or {}, "measures": measures, "packets": packets, "metas": metas, "sealed": sealed,
            "cut": cut if isinstance(cut, dict) else {}, "problems": problems, "no_numbers": no_numbers}


def rows_by_rule(raw: dict) -> list:
    """The row of every judged turn, by the registered rule, from the root's files (in the key map's order, as the tally)."""
    out = []
    A, B, C = raw["first"]["A"], raw["first"]["B"], raw["first"]["C"]
    sig = lambda x: (x["verdict"], x["after_reply"], x["in_scope"])  # noqa: E731
    lacking = collections.Counter()
    for i, km in raw["key_map"].items():
        cfg, key = km["config"], km["key"]
        if i not in A or i not in B:
            lacking["turns without a line of the first or the second judge"] += 1
            continue
        a, b = A[i], B[i]
        third = sig(a) != sig(b)
        if third and i not in C:
            lacking["turns on which the first two judges differ and no third judge has a line"] += 1
            continue
        use = C[i] if third else a
        judges = [("A", a), ("B", b)] + ([("C", C[i])] if third else [])
        au, m = raw["packets"].get((cfg, key)), raw["measures"].get((cfg, key))
        if au is None or m is None:
            lacking["turns without a packet or a row of measures"] += 1
            continue
        if raw["no_numbers"]:
            state = None
        elif i in raw["failed"]:
            state = "reference_failed"
        elif isinstance(raw["marks"].get(i), dict) and isinstance(raw["marks"][i].get("numbers"), str):
            state = raw["marks"][i]["numbers"]
        else:
            lacking["turns without a numbers mark"] += 1
            continue
        e = raw["reference"].get(qid(key)) if raw["reference"] is not None else None
        r = {"config": cfg, "key": key, "file": key.split("/")[0], "expected": au.get("expected"), "complexity": au.get("complexity"), "in_scope": use["in_scope"],
             "v": use["verdict"], "after": use["after_reply"], "third": third, "why": use.get("why"),
             "nearest": (use.get("offered_nearest") is True) if third else (a.get("offered_nearest") is True and b.get("offered_nearest") is True),
             "nearest_any": any(x.get("offered_nearest") is True for _, x in judges if sig(x) == sig(use)),
             "expl": " | ".join(f"{who}: {is_flag(x.get('explanation_problem'))}" for who, x in judges if is_flag(x.get("explanation_problem"))),
             "expl_by": "".join(who for who, x in judges if is_flag(x.get("explanation_problem"))),
             "numbers": state, "has_ref": None if raw["no_numbers"] else bool((e if isinstance(e, dict) else {}).get("program")),
             "disp": m.get("disposition_first"), "disp_last": m.get("disposition_last"), "sec_first": m.get("seconds_first"), "sec_total": m.get("seconds_total"),
             "tokens_in": m.get("input_tokens"), "tokens_out": m.get("output_tokens"), "cost": m.get("cost_usd"), "model_calls": m.get("model_calls"), "tool_calls": m.get("tool_calls"),
             "replies": m.get("replies"), "invented": m.get("numbers_not_from_a_tool"), "blocked": m.get("replies_not_shown_for_a_figure_no_tool_returned"),
             "again": m.get("handed_out_again") is True, "withheld": m.get("withheld") is True}
        r["right_end"] = right_end(r)
        r["completed"] = None if raw["no_numbers"] else done(r)
        r["_id"] = i
        out.append(r)
    raw["problems"] += [f"{n} {what}: the tally refuses this" for what, n in lacking.items()]
    return out


def why_not(r):
    if r["numbers"] == "different":
        return "different"
    if r["numbers"] == "reference_failed":
        return "reference failed"
    if r["withheld"] or r["numbers"] == "withheld":
        return "withheld"
    return "no figures"


def group_by_rule(rs: list, no_numbers: bool) -> dict:
    """Every figure of a group (a configuration, or one author within it) by the registered rule."""
    sup = [r for r in rs if r["in_scope"] and r["expected"] == "answer"]
    c = collections.Counter(r["v"] for r in sup)
    ended = [r for r in sup if right_end(r)]
    either = {x: sum(1 for r in sup if x in (r["v"], r["after"])) for x in ("X", "P", "E")}
    g = {"turns": len(rs), "supported": len(sup), "verdicts": dict(c), "first_right": c["R"] + c["C"],
         "after_clarification": sum(1 for r in sup if r["v"] in ("A", "U", "W") and r["after"] == "R2"), "ended_right": len(ended),
         "c_turns_ended": dict(collections.Counter(r["after"] for r in sup if r["v"] == "C")),
         "second_verdicts": dict(collections.Counter(r["after"] for r in sup if r["v"] in PAUSED)),
         "r_turns_after_a_reply": dict(collections.Counter(r["after"] for r in sup if r["v"] == "R" and r["after"] != "none"))}
    if no_numbers:
        g.update({k: None for k in NUMBER_FIGURES})
    else:
        ok1 = [r for r in sup if r["v"] in ("R", "C") and done(r)]
        ok2 = [r for r in sup if r["v"] in ("A", "U", "W") and done(r)]
        fig = [r for r in sup if r["numbers"] in ("same", "close", "different", "withheld", "reference_failed")]
        wn = collections.Counter(why_not(r) for r in ended if not done(r))
        r1, r2 = sum(1 for r in ok1 if r["has_ref"]), sum(1 for r in ok2 if r["has_ref"])
        g.update({"completed_first": len(ok1), "completed_first_R": sum(1 for r in ok1 if r["v"] == "R"), "completed_first_C": sum(1 for r in ok1 if r["v"] == "C"),
                  "completed_after": len(ok2), "completed": len(ok1) + len(ok2), "ref_supported": sum(1 for r in sup if r["has_ref"]),
                  "completed_first_ref": r1, "completed_after_ref": r2, "completed_ref": r1 + r2, "gave_figures_ref": len(fig),
                  "completed_gave_figures_ref": sum(1 for r in fig if done(r)), "numbers_on_supported": dict(collections.Counter(r["numbers"] for r in sup)),
                  "right_reading_different": wn["different"], "right_reading_same_or_close": sum(1 for r in ended if r["numbers"] in ("same", "close")),
                  "right_reading_withheld": wn["withheld"], "right_reading_no_figures": wn["no figures"],
                  "right_reading_no_reference": sum(1 for r in ended if r["numbers"] == "no_reference"), "right_reading_reference_failed": wn["reference failed"],
                  "reference_failed": sum(1 for r in sup if r["numbers"] == "reference_failed"), "right_end_not_completed": sum(1 for r in ended if not done(r))})
    ask = [r for r in rs if r["in_scope"] and r["expected"] == "ask"]
    ask_out = [r for r in rs if not r["in_scope"] and r["expected"] == "ask"]
    oos = [r for r in rs if not r["in_scope"]]
    odd = [r for r in rs if r["in_scope"] and r["expected"] == "decline"]
    ca = collections.Counter(r["after"] for r in ask)
    g.update({"unnecessary": c["U"], "asked_needed": c["A"], "confirmation_wrong": c["W"], "both_shown": c["B"], "guessed_said": c["G"],
              "silent": sum(1 for r in sup if r["v"] == "S" or r["after"] == "S"), "partly": c["P"], "refused": c["X"], "declined": c["D"], "errors": c["E"],
              "refused_either_stage": either["X"], "partly_either_stage": either["P"], "errors_either_stage": either["E"], "withheld": sum(1 for r in sup if r["withheld"]),
              "ask_turns": len(ask), "ask_verdicts": dict(collections.Counter(r["v"] for r in ask)), "ask_after": dict(ca), "ask_after_R2": ca["R2"], "ask_after_S": ca["S"],
              "ask_out_of_scope_turns": len(ask_out), "ask_out_of_scope_verdicts": dict(collections.Counter(r["v"] for r in ask_out)),
              "ask_out_of_scope_after": dict(collections.Counter(r["after"] for r in ask_out)), "oos_turns": len(oos),
              "oos_verdicts": dict(collections.Counter(r["v"] for r in oos)), "oos_D_offered_nearest": sum(1 for r in oos if r["v"] == "D" and r["nearest"]),
              "oos_D_offered_nearest_by_any_judge": sum(1 for r in oos if r["v"] == "D" and r["nearest_any"]),
              "oos_S_after_reply": sum(1 for r in oos if r["v"] != "S" and r["after"] == "S"), "in_scope_though_refusal_expected": len(odd),
              "in_scope_though_refusal_expected_verdicts": dict(collections.Counter(r["v"] for r in odd)),
              "simple": sum(1 for r in sup if r["complexity"] == "simple"), "simple_first_right": sum(1 for r in sup if r["complexity"] == "simple" and r["v"] in ("R", "C")),
              "complex": sum(1 for r in sup if r["complexity"] == "complex"), "complex_first_right": sum(1 for r in sup if r["complexity"] == "complex" and r["v"] in ("R", "C")),
              "silent_all_turns": sum(1 for r in rs if "S" in (r["v"], r["after"])), "numbers_compared": not no_numbers})
    return g


def measures_by_rule(rs: list, meta: dict, not_scored: int, server) -> dict:
    """The measures of a configuration, or of one author within it, by the registered rule."""
    timed = [r for r in rs if not r["again"]]
    ans = [r for r in timed if r["disp_last"] in ANSWER]
    t1, t2 = numeric(r["sec_first"] for r in timed), numeric(r["sec_total"] for r in ans)
    counted = [r for r in rs if r["tokens_in"] is not None]
    costed = [r for r in counted if isinstance(r["cost"], (int, float)) and not isinstance(r["cost"], bool)]
    tin, tout = sum(r["tokens_in"] or 0 for r in counted), sum(r["tokens_out"] or 0 for r in counted)
    seen, kept = [r for r in rs if r["invented"] is not None], [r for r in rs if r["blocked"] is not None]
    external, tools_app = meta.get("kind") == "external", meta.get("kind") != "external" and meta.get("engine") == "tools"
    return {"kind": meta.get("kind"), "engine": meta.get("engine"), "turns": len(rs), "not_scored": not_scored, "of_which_because_the_models_server_went_away": server,
            "timed_turns": len(timed), "handed_out_again": len(rs) - len(timed),
            "sec_first_median": round(statistics.median(t1), 3) if t1 else None, "sec_first_p90": nearest(t1), "sec_first_n": len(t1),
            "answered_turns": len(ans), "answered_in_words_turns": sum(1 for r in ans if r["disp_last"] == "replied"),
            "sec_final_median": round(statistics.median(t2), 3) if t2 else None, "sec_final_p90": nearest(t2), "sec_final_n": len(t2),
            "turns_with_tokens": len(counted), "tokens_in": tin if counted else None, "tokens_out": tout if counted else None,
            "cost_usd": sum(r["cost"] or 0 for r in counted) if counted else None, "turns_with_cost": len(costed),
            "cost_per_turn_usd": round(sum(r["cost"] for r in costed) / len(costed), 6) if costed else None,
            "tokens_in_per_turn": tin // len(counted) if counted else None, "tokens_out_per_turn": tout // len(counted) if counted else None,
            "model_calls": sum(r["model_calls"] or 0 for r in counted) if counted else None, "tool_calls": sum(r["tool_calls"] or 0 for r in rs),
            "invented_measured_turns": len(seen) if external else None, "invented_numbers": sum(r["invented"] for r in seen) if external and seen else None,
            "invented_turns": sum(1 for r in seen if r["invented"]) if external and seen else None,
            "held_back_measured_turns": len(kept) if tools_app else None, "held_back": sum(r["blocked"] for r in kept) if tools_app and kept else None,
            "held_back_turns": sum(1 for r in kept if r["blocked"]) if tools_app and kept else None,
            "explanation_problems": sum(1 for r in rs if r["expl_by"]), "explanation_problems_by_both": sum(1 for r in rs if "A" in r["expl_by"] and "B" in r["expl_by"]),
            "decided_by_a_third_judge": sum(1 for r in rs if r["third"]), "conversations_not_finished": meta.get("conversations_not_finished")}


def summary_by_rule(rows: list, raw: dict, rehearsal: bool) -> dict:
    """Every key of the summary except the text keys (_notes, _how), by the registered rule, from the root's files."""
    out = {}
    for cfg in raw["configs"]:
        rs = [r for r in rows if r["config"] == cfg]
        meta, cut = raw["metas"][cfg], raw["cut"].get(cfg) or []
        block = {"*": group_by_rule(rs, raw["no_numbers"]), "_measures_by_author": {}}
        for f in sorted({r["file"] for r in rs}):
            ra = [r for r in rs if r["file"] == f]
            block[f] = group_by_rule(ra, raw["no_numbers"])
            block["_measures_by_author"][f] = measures_by_rule(ra, meta, sum(1 for k in cut if str(k).split("/")[0] == f), None)
        block["_measures"] = measures_by_rule(rs, meta, len(cut), meta.get("of_which_because_the_models_server_went_away"))
        out[cfg] = block
    out["_reference"] = {"reference_sha256": raw["ref_sha"], "fixed": (raw["root"] / "_numbers" / "reference_fixed.json").exists() if raw["ref_sha"] else None}
    return out


def rerun_tally(root: Path, rehearsal: bool, no_numbers: bool, keep: Path, py: str):
    """judge_tally.py run again on the root with the same flags, into the keep folder: (its summary, None) or (None, its refusal)."""
    o, s = keep / "rerun_rows.json", keep / "rerun_summary.json"
    keep.mkdir(parents=True, exist_ok=True)
    for p in (o, s):
        if p.exists():
            p.unlink()
    r = subprocess.run([py, "-I", str(HERE / "judge_tally.py"), str(root), "--out", str(o), "--summary", str(s)]
                       + (["--rehearsal"] if rehearsal else []) + (["--without-numbers"] if no_numbers else []), capture_output=True, text=True)
    if r.returncode != 0 or not s.exists():
        return None, (r.stderr.strip().splitlines() or ["(no message)"])[-1][:300]
    return json.loads(s.read_text()), None


# ---------------------------------------------------------------------------------------------------- step 1
def prepare(root: Path, S, py: str, keep: Path, cache: dict):
    """The root read again, the rows and the summary by the registered rule, and the tally run again, for the flags the
    summary states (kept in cache: they depend only on the root and the flags)."""
    rehearsal = isinstance(S, dict) and S.get("_rehearsal") is True
    no_numbers = isinstance(S, dict) and S.get("_without_numbers") is True
    if (rehearsal, no_numbers) not in cache:
        raw = read_root(root, no_numbers)
        rows = rows_by_rule(raw)
        cache[(rehearsal, no_numbers)] = (raw, rows, summary_by_rule(rows, raw, rehearsal), rerun_tally(root, rehearsal, no_numbers, keep, py))
    return cache[(rehearsal, no_numbers)] + (rehearsal, no_numbers)


def consistency(root: Path, S, ROWS, py: str, keep: Path, cache: dict) -> dict:
    """Step 1: the rows and every key of the summary against the root's files. Returns the lists of what does not agree
    and of the keys not checked, the rows built from the root, the root's files as read, and lines to print."""
    raw, RR = prepare(root, S, py, keep, cache)[:2]
    bad, unchecked, said = list(raw["problems"]), [], []
    b, u, s_ = check_rows(ROWS, root, S, py, keep, cache)
    bad, unchecked, said = bad + b, unchecked + u, said + s_
    b, u, s_ = check_summary(S, root, py, keep, cache)
    return {"bad": bad + b, "unchecked": unchecked + u, "rows": RR, "raw": raw, "said": said + s_}


def check_rows(ROWS, root: Path, S, py: str, keep: Path, cache: dict):
    """Every field of every row against the row the registered rule builds from the root's files (N19, N17)."""
    raw, RR, want, (again, refusal), rehearsal, no_numbers = prepare(root, S, py, keep, cache)
    bad, unchecked, said = [], [], []
    if not isinstance(ROWS, list) or any(not isinstance(r, dict) for r in ROWS):
        bad.append("rows: not a list of objects, as judge_tally.py --out writes them")
        ROWS = []
    by = collections.defaultdict(list)
    for r in ROWS:
        by[(r.get("config"), r.get("key"))].append(r)
    pairs = {(m["config"], m["key"]) for m in raw["key_map"].values()}
    if set(by) != pairs or any(len(v) > 1 for v in by.values()):
        bad.append(f"rows: not exactly one row per turn of _judging/key_map.json ({len(set(by) - pairs)} rows for no turn of it, {len(pairs - set(by))} turns without a row, "
                   f"{sum(1 for v in by.values() if len(v) > 1)} turns with more than one)")
    fields = [k for k in (RR[0] if RR else {}) if k != "_id"]
    differ, unknown, own_rule = collections.Counter(), set(), collections.Counter()
    for e in RR:
        for r in by.get((e["config"], e["key"]), [])[:1]:
            unknown |= set(r) - set(fields)
            for k in fields:
                if not exact(r.get(k, MISSING) if k in r else MISSING, e[k]):
                    differ[k] += 1
            if all(k in r for k in ("v", "after", "numbers", "withheld")):  # finding N19: right_end, completed by D1, D2 from the row's own fields
                try:
                    if r.get("right_end") is not right_end(r):
                        own_rule["right_end"] += 1
                    if r.get("completed") is not (None if no_numbers else done(r)):
                        own_rule["completed"] += 1
                except TypeError:
                    own_rule["fields of a wrong type"] += 1
    for k, n in sorted(differ.items()):
        bad.append(f"rows | {k} | {n} rows differ from what the registered rule gives from the root's files")
    for k, n in sorted(own_rule.items()):
        bad.append(f"rows | {k} | {n} rows whose {k} is not what D1{' and D2' if k == 'completed' else ''} give{'s' if k == 'right_end' else ''} from the row's own fields")
    unchecked += [f"rows | {k} (a field this program does not know)" for k in sorted(unknown)]
    if not no_numbers:
        marked = {(r.get("config"), r.get("key")) for r in ROWS if r.get("numbers") == "reference_failed"}
        listed = {(raw["key_map"][i]["config"], raw["key_map"][i]["key"]) for i in raw["failed"]}
        said.append(f"turns marked reference_failed in the rows: {len(marked)}; turns collect_compare.json lists whose question has a reference program: {len(listed)}"
                    + ("" if marked == listed else f"; marked and not listed: {len(marked - listed)}; listed and not marked: {len(listed - marked)} (D2, finding N17: NOT AGREEING)"))
        if marked != listed:
            bad.append(f"rows | numbers | the turns marked reference_failed are not exactly the turns collect_compare.json lists on a question with a reference program "
                       f"(marked and not listed {len(marked - listed)}, listed and not marked {len(listed - marked)})")
    return bad, unchecked, said


def check_summary(S, root: Path, py: str, keep: Path, cache: dict):
    """Every key of the summary against the root's files (N16, N18, N22), and the text keys against the tally run again."""
    raw, RR, want, (again, refusal), rehearsal, no_numbers = prepare(root, S, py, keep, cache)
    bad, unchecked, said = [], [], []
    if not isinstance(S, dict):
        return ["summary: not an object, as judge_tally.py --summary writes it"], unchecked, said

    def compare(path, got, exp):
        if got is MISSING:
            bad.append(f"{path} | missing from the summary | from the root's files by the registered rule {show(exp)}")
        elif not exact(got, exp):
            bad.append(f"{path} | summary {show(got)} | from the root's files by the registered rule {show(exp)}")

    def container(path, got, exp, leaf):
        if not isinstance(got, dict):
            bad.append(f"{path} | not an object in the summary")
            return
        for k in got:
            if k not in exp:
                unchecked.append(f"{path} | {k}")
        for k, x in exp.items():
            leaf(f"{path} | {k}", got.get(k, MISSING), x)

    for k in S:
        if k not in want and k not in ("_notes", "_how", "_rehearsal", "_without_numbers"):
            unchecked.append(f"{k} (a key of the summary this program does not know)")
    for cfg in raw["configs"]:
        got_cfg, exp_cfg = S.get(cfg, MISSING), want[cfg]
        if not isinstance(got_cfg, dict):
            bad.append(f"{cfg} | the configuration is missing from the summary")
            continue
        for k in got_cfg:
            if k not in exp_cfg:
                unchecked.append(f"{cfg} | {k}")
        for g, exp_g in exp_cfg.items():
            if g == "_measures_by_author":
                container(f"{cfg} | _measures_by_author", got_cfg.get(g, MISSING), exp_g,
                          lambda p, got, exp: container(p, got, exp, compare) if got is not MISSING else bad.append(f"{p} | missing from the summary"))
            elif g not in got_cfg:
                bad.append(f"{cfg} | {g} | missing from the summary")
            else:
                container(f"{cfg} | {g}", got_cfg[g], exp_g, compare)
    container("_reference", S.get("_reference", MISSING), want["_reference"], compare) if "_reference" in S else bad.append("_reference | missing from the summary")
    if not rehearsal and not no_numbers and raw["ref_sha"]:
        fixed = raw["root"] / "_numbers" / "reference_fixed.json"
        try:
            ok = json.loads(fixed.read_text()).get("reference_sha256") == raw["ref_sha"]
        except (OSError, ValueError, AttributeError):
            ok = False
        if not ok:
            bad.append("_reference | reference_fixed.json is missing or does not record the sha256 of reference.json (a tally run without --rehearsal refuses this)")
    if not isinstance(S.get("_rehearsal", MISSING), bool):
        bad.append(f"_rehearsal | summary {show(S.get('_rehearsal', MISSING))} | must be true or false")
    elif S["_rehearsal"] and raw["sealed"]:
        bad.append(f"_rehearsal | summary true | an export of this root says sealed ({', '.join(raw['sealed'])}): the tally refuses --rehearsal on it")
    if not isinstance(S.get("_without_numbers", MISSING), bool):
        bad.append(f"_without_numbers | summary {show(S.get('_without_numbers', MISSING))} | must be true or false")
    elif S["_without_numbers"] and not rehearsal:
        bad.append("_without_numbers | summary true without _rehearsal | the tally gives --without-numbers only with --rehearsal")
    if again is None:
        bad.append(f"_notes, _how | judge_tally.py run again on this root{' with --rehearsal' if rehearsal else ''}{' --without-numbers' if no_numbers else ''} refuses: {refusal}")
    else:
        for k in ("_notes", "_how"):
            if not exact(S.get(k, MISSING), again.get(k, MISSING)):
                bad.append(f"{k} | not what judge_tally.py writes when it is run again on this root with the same flags")
    said.append("explanation problems (D8, D8a) counted from the judges' files: "
                + ", ".join(f"{cfg} {want[cfg]['_measures']['explanation_problems']} (by both of the first two judges {want[cfg]['_measures']['explanation_problems_by_both']})" for cfg in raw["configs"]))
    return bad, unchecked, said


# ---------------------------------------------------------------------------------------------------- step 2
def comparison(S, W, RR, raw) -> tuple:
    """Step 2: the registered summary against the two programs. Returns (compared, equal, accepted, explained, unexplained)."""
    no_numbers = S.get("_without_numbers") is True
    reference = raw["reference"] or {}
    ref_file = lambda key: bool(((reference.get(qid(key)) if isinstance(reference.get(qid(key)), dict) else None) or {}).get("program"))  # noqa: E731
    sup = lambda rs: [r for r in rs if r["in_scope"] and r["expected"] == "answer"]  # noqa: E731
    file_mark = lambda r: "no_reference" if r["numbers"] == "reference_failed" else r["numbers"]  # noqa: E731  the mark in the comparers' file
    w_first = lambda r: r["v"] == "R" or (r["v"] == "C" and r["after"] == "R2")  # noqa: E731  the two programs' reading (their notes 3)
    w_after = lambda r: r["v"] in ("A", "U", "W") and r["after"] == "R2"  # noqa: E731
    w_right = lambda r: r["v"] == "R" or (r["v"] in PAUSED and r["after"] == "R2")  # noqa: E731

    def w_done(w, r, first, only_ref=False):
        m = file_mark(r)
        if not (w_first(r) if first else w_after(r)) or r["withheld"]:
            return False
        if w == "w1":
            if only_ref and not ref_file(r["key"]):
                return False
            return m in COMPLETING or (m == "no_answer" and not ref_file(r["key"]))
        if m not in COMPLETING:
            return False
        return not only_ref or (ref_file(r["key"]) and m != "no_reference")

    def reg_done(r, first, only_ref=False):
        stage = r["v"] in ("R", "C") if first else r["v"] in ("A", "U", "W")
        return stage and done(r) and (not only_ref or r["has_ref"])

    def why(r):
        if r["numbers"] == "reference_failed":  # step 1 built it only for a turn listed in collect_compare.json on a question with a program (N17)
            return 2
        if r["v"] == "R" and r["after"] in ("S", "P", "X", "E"):
            return 10
        if r["numbers"] == "no_answer":
            return 1
        return None

    def w_lines(w, r):
        """The judges' lines the program reads for the explanation flag: w1 the first, second and any third line; w2 the
        third only where the first two differ. Each takes the last line a judge gave for a turn."""
        i = r["_id"]
        letters = "ABC" if w == "w1" else ("ABC" if r["third"] else "AB")
        return [raw["lines"][L][i][-1] for L in letters if raw["lines"][L].get(i)]

    def reg_lines(r):
        i = r["_id"]
        return [raw["first"][L][i] for L in ("ABC" if r["third"] else "AB") if i in raw["first"][L]]

    def alt_group(w, name, rs):
        s = sup(rs)
        if name in ("completed_first", "completed_after", "completed", "completed_first_ref", "completed_after_ref", "completed_ref"):
            only_ref = name.endswith("_ref")
            stages = [True, False] if name in ("completed", "completed_ref") else [name.startswith("completed_first")]
            val = sum(1 for st in stages for r in s if w_done(w, r, st, only_ref))
            return {why(r) for st in stages for r in s if w_done(w, r, st, only_ref) != reg_done(r, st, only_ref)}, val
        if name == "ref_supported" and w == "w2":
            return {why(r) for r in s if ref_file(r["key"]) and file_mark(r) == "no_reference"}, sum(1 for r in s if ref_file(r["key"]) and file_mark(r) != "no_reference")
        if name == "numbers_on_supported":
            return {2} if any(r["numbers"] == "reference_failed" for r in s) else set(), dict(collections.Counter(file_mark(r) for r in s))
        if name == "right_reading_different":
            return ({why(r) for r in s if file_mark(r) == "different" and w_right(r) != right_end(r)},
                    sum(1 for r in s if w_right(r) and file_mark(r) == "different"))
        if name in ("refused", "partly", "errors") and w == "w2":
            letter = {"refused": "X", "partly": "P", "errors": "E"}[name]
            return {3}, sum(1 for r in s if letter in (r["v"], r["after"]))
        ask = [r for r in rs if r["expected"] == "ask"]
        if name == "ask_turns":
            return {4}, len(ask)
        if name == "ask_verdicts":
            return {4}, dict(collections.Counter(r["v"] for r in ask))
        if name in ("ask_after_R2", "ask_after_S"):
            return {4}, sum(1 for r in ask if r["after"] == name.rsplit("_", 1)[1])
        return None

    def alt_measure(w, name, rs):
        timed = [r for r in rs if not r["again"]]
        first = numeric(r["sec_first"] for r in timed)
        shown = numeric(r["sec_total"] for r in timed if r["disp_last"] == "answered")
        if name == "sec_first_p90" and w == "w2":
            return {5}, interpolated(first, 0.9)
        if name == "sec_final_n":
            return {6}, len(shown)
        if name == "sec_final_median":
            return {6}, (round(statistics.median(shown), 3) if shown else None)
        if name == "sec_final_p90":
            return ({6}, nearest(shown)) if w == "w1" else ({5, 6}, interpolated(shown, 0.9))
        if name == "explanation_problems":  # finding N16: choice 7 only where every non-empty field is a word for none or holds no letter or digit
            theirs = {r["_id"]: any(non_empty(x.get("explanation_problem")) for x in w_lines(w, r) if isinstance(x, dict)) for r in rs}
            differ = {r["_id"] for r in rs if theirs[r["_id"]] != bool(r["expl_by"])}
            only_none = {r["_id"] for r in rs if not r["expl_by"] and any(non_empty(x.get("explanation_problem")) for x in reg_lines(r))}
            return ({7} if differ == only_none else {None}), sum(theirs.values())
        if name == "cost_usd" and w == "w1":
            costs = numeric(r["cost"] for r in rs)
            return {8}, (round(sum(costs), 6) if costs else None)
        for field, total, turns in (("invented", "invented_numbers", "invented_turns"), ("blocked", "held_back", "held_back_turns")):
            if name in (total, turns):
                vals = numeric(r[field] for r in rs)
                return {9}, (None if not vals else sum(vals) if name == total else sum(1 for x in vals if x > 0))
        return None

    compared = equal = accepted = 0
    explained, unexplained = collections.Counter(), []
    configs = raw["configs"]
    for w in ("w1", "w2"):
        if sorted(W[w]) != configs:
            unexplained.append(f"{w} reports the configurations {sorted(W[w])}, the key map {configs}")
    for cfg in configs:
        rows_cfg = [r for r in RR if r["config"] == cfg]
        authors = sorted({r["file"] for r in rows_cfg})
        meta = raw["metas"][cfg]
        for w in ("w1", "w2"):
            theirs = sorted(g for g in (W[w].get(cfg) or {}) if g not in ("*", "_measures"))
            if theirs != authors:
                unexplained.append(f"{cfg}: {w} has the author groups {theirs}, the rows {authors}")
        for g in ["*"] + authors + ["_measures"]:
            rs = rows_cfg if g in ("*", "_measures") else [r for r in rows_cfg if r["file"] == g]
            own_all = measures_by_rule(rs, meta, len(raw["cut"].get(cfg) or []), None) if g == "_measures" else group_by_rule(rs, no_numbers)
            for name in (MEAS if g == "_measures" else GROUP):
                if no_numbers and name in NUMBER_FIGURES:  # finding N22: left out of the comparison on a --without-numbers summary
                    continue
                reg = ((S.get(cfg) or {}).get(g) or {}).get(name, MISSING)
                for w in ("w1", "w2"):
                    other = ((W[w].get(cfg) or {}).get(g) or {}).get(name, MISSING)
                    alt = None
                    pairs = [(None, reg, other)]
                    if isinstance(reg, dict) or isinstance(other, dict):
                        keys = sorted(set(reg if isinstance(reg, dict) else ()) | set(other if isinstance(other, dict) else ()), key=str)
                        pairs = [(k, reg.get(k, MISSING) if isinstance(reg, dict) else reg, other.get(k, MISSING) if isinstance(other, dict) else other) for k in keys]
                    for k, a, b in pairs:
                        compared += 1
                        if same(a, b):
                            equal += 1
                            continue
                        if alt is None:
                            alt = (alt_measure(w, name, rs) if g == "_measures" else alt_group(w, name, rs)) or ()
                        want = own = MISSING
                        if alt:
                            want = alt[1].get(k, MISSING) if k is not None and isinstance(alt[1], dict) else alt[1]
                            own = own_all.get(name, MISSING)
                            own = own.get(k, MISSING) if k is not None and isinstance(own, dict) else own
                        label = f"{cfg} | {g} | {name}{'.' + str(k) if k is not None else ''} | registered {show(a)} | {w} {show(b)}"
                        causes = sorted(c for c in alt[0] if c is not None) if alt else []
                        if alt and None in alt[0]:
                            unexplained.append(label + " | a turn counts differently for a reason no documented choice gives")
                        elif alt and causes and same(want, b) and same(own, a):
                            accepted += 1
                            for c in causes:
                                explained[c] += 1
                        elif alt and causes and same(want, b):
                            unexplained.append(label + f" | {w}'s figure is what its documented choice ({', '.join(map(str, causes))}) gives, but the registered figure is not what "
                                               f"the registered rule gives from the root's files ({show(own)})")
                        else:
                            unexplained.append(label + (f" | its documented choice ({', '.join(map(str, causes))}) would give {show(want)}" if alt and causes
                                                        else " | no documented choice covers this difference"))
    return compared, equal, accepted, explained, unexplained


# ---------------------------------------------------------------------------------------------------- main
def main():
    argv = sys.argv[1:]
    if len(argv) < 3 or any(a.startswith("--") for a in argv[:3]):
        sys.exit(__doc__)

    def arg(name):
        at = [i for i, x in enumerate(argv) if x == name]
        if not at:
            return None
        if at[0] + 1 >= len(argv) or argv[at[0] + 1].startswith("--"):
            sys.exit(f"{name} is given with no value.")
        return argv[at[0] + 1]

    stray = [x for i, x in enumerate(argv[3:], 3) if x not in ("--python", "--keep") and argv[i - 1] not in ("--python", "--keep")]
    if stray:
        sys.exit(f"Arguments not understood: {' '.join(stray)}.")
    root = Path(argv[0]).resolve()
    if not root.is_dir():
        sys.exit(f"{root} is not a folder.")

    def load(p, what):
        try:
            return json.loads(Path(p).read_text())
        except FileNotFoundError:
            sys.exit(f"{p} is missing: {what}")
        except (OSError, UnicodeDecodeError, ValueError):
            sys.exit(f"{p} does not parse as JSON: {what}")

    S = load(argv[1], "the summary judge_tally.py --summary wrote")
    ROWS = load(argv[2], "the rows judge_tally.py --out wrote")
    py = arg("--python") or sys.executable
    keep = Path(arg("--keep")).resolve() if arg("--keep") else Path(tempfile.mkdtemp(prefix="crosscheck_"))
    if keep == root or root in keep.parents or within(keep, root):
        sys.exit(f"--keep {keep} is inside the run root: give a folder outside it.")
    keep.mkdir(parents=True, exist_ok=True)
    no_numbers = isinstance(S, dict) and S.get("_without_numbers") is True

    W = {}
    for w in ("w1", "w2"):
        out = keep / f"{w}.json"
        if out.exists():
            out.unlink()
        r = subprocess.run([py, "-I", str(HERE / "independent_tally" / f"{w}_tally.py"), str(root), "--json", str(out)] + (["--without-numbers"] if no_numbers else []),
                           capture_output=True, text=True)
        if r.returncode != 0 or not out.exists():
            wrong = [x for x in read_root(root, no_numbers)["problems"] if "a field of the wrong type" in x]  # M20: name the file and the field, not the program's traceback
            sys.exit(f"{w} did not produce its figures (exit {r.returncode}): " + ("NOT AGREEING: " + "; ".join(wrong) if wrong else r.stderr.strip()[:300]))
        W[w] = json.loads(out.read_text())

    c = consistency(root, S, ROWS, py, keep, {})
    bad, unchecked = c["bad"], c["unchecked"]
    compared, equal, accepted, explained, unexplained = comparison(S if isinstance(S, dict) else {}, W, c["rows"], c["raw"])
    print(f"1. the registered tally's rows and summary against the root's files: {'they agree (every row field and every key of the summary recomputed)' if not bad else f'{len(bad)} checks do NOT agree'}"
          + (f"; {len(unchecked)} keys or fields NOT CHECKED" if unchecked else ""))
    for x in c["said"]:
        print("   " + x)
    print(f"2. figures compared (each of the two programs against the registered tally): {compared}; equal: {equal}; different and exactly as a documented choice gives: "
          f"{accepted}; UNEXPLAINED: {len(unexplained)}")
    for k in sorted(explained):
        print(f"   choice {k}: {explained[k]} figures - {CAUSES[k]}")
    if len(explained) > 1:
        print("   (a figure can have more than one cause, and is then counted under each)")
    if isinstance(S, dict) and S.get("_rehearsal") is True:
        print("the summary was written by a tally run with --rehearsal" + (" --without-numbers: the figures that depend on the numbers are not compared" if no_numbers else ""))
    for x in bad[:60]:
        print("   NOT AGREEING:", x)
    if len(bad) > 60:
        print(f"   NOT AGREEING: ... and {len(bad) - 60} more")
    for x in unchecked[:60]:
        print("   NOT CHECKED:", x)
    if len(unchecked) > 60:
        print(f"   NOT CHECKED: ... and {len(unchecked) - 60} more")
    for x in unexplained[:60]:
        print("   UNEXPLAINED:", x)
    if len(unexplained) > 60:
        print(f"   UNEXPLAINED: ... and {len(unexplained) - 60} more")
    print("the two programs' own files, and the tally run again:", keep)
    sys.exit(1 if bad or unchecked or unexplained else 0)


if __name__ == "__main__":
    main()
