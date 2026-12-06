"""Independent tally of a V11 held-out run, from judging_rubric.md alone.

    python tally.py <run_root> --json OUT.json [--without-numbers]

Reads <run_root>/_judging (key_map.json, not_scored.json, verdicts_A*/B*/C*.jsonl), <run_root>/<config>/
(judge_packets.jsonl for the author's fields only, measures.json, export_meta.json) and <run_root>/_numbers
(numbers_*.jsonl, reference.json, ref_key_map.json). Writes counts only; never prints a packet's content.
The choices the rubric's words leave open are written down in NOTES.md beside this file.
"""
import glob
import hashlib
import json
import math
import os
import statistics
import sys

THREE = ("verdict", "after_reply", "in_scope")


def refuse(sentence: str) -> None:
    print(sentence, file=sys.stderr)
    sys.exit(2)


def read_jsonl(path: str) -> list:
    out = []
    with open(path) as fh:
        for line in fh:
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                out.append(json.loads(line))
            except ValueError:
                continue  # a line that is not JSON is not a judgment; a turn left without one is refused below
    return out


def norm_after(x) -> str:
    if x is None:
        return "none"
    x = str(x).strip()
    return x if x else "none"


def norm_scope(x):
    if isinstance(x, bool):
        return x
    if isinstance(x, str) and x.strip().lower() in ("true", "false"):
        return x.strip().lower() == "true"
    return x


def norm_verdict(x) -> str:
    return str(x).strip().upper() if x is not None else ""


def norm_mark(x) -> str:
    return str(x).strip().lower().replace(" ", "_") if x is not None else ""


def triple(line: dict) -> tuple:
    return (norm_verdict(line.get("verdict")), norm_after(line.get("after_reply")), norm_scope(line.get("in_scope")))


def load_side(J: str, side: str) -> dict:
    lines: dict = {}
    for f in sorted(glob.glob(os.path.join(J, f"verdicts_{side}*.jsonl"))):
        for o in read_jsonl(f):
            i = o.get("id")
            if i is None:
                continue
            if i in lines and triple(lines[i]) != triple(o):
                refuse(f"Turn {i} has two different lines from judge {side}, so its judgment is not determined.")
            lines[i] = o
    return lines


def flagged(line) -> bool:
    if not isinstance(line, dict):
        return False
    return bool(str(line.get("explanation_problem") or "").strip())


def median(xs):
    return round(statistics.median(xs), 3) if xs else None


def p90(xs):
    """Nearest rank: the element at rank ceil(0.9 * n) of the sorted values (1-based)."""
    if not xs:
        return None
    s = sorted(xs)
    return round(s[max(1, math.ceil(0.9 * len(s))) - 1], 3)


def count_into(d: dict, k) -> None:
    d[k] = d.get(k, 0) + 1


def main() -> None:
    args = sys.argv[1:]
    if not args or "--json" not in args:
        refuse("Usage: tally.py <run_root> --json OUT.json [--without-numbers].")
    out_path = args[args.index("--json") + 1]
    without = "--without-numbers" in args
    rest = [a for i, a in enumerate(args) if not a.startswith("--") and (i == 0 or args[i - 1] != "--json")]
    if len(rest) != 1:
        refuse("Give exactly one run root.")
    root = rest[0]
    J, N = os.path.join(root, "_judging"), os.path.join(root, "_numbers")

    key_map = json.load(open(os.path.join(J, "key_map.json")))
    A, B, C = load_side(J, "A"), load_side(J, "B"), load_side(J, "C")

    # ---- the judgment of every turn
    final, third_needed = {}, set()
    for blind in key_map:
        if blind not in A:
            refuse(f"Turn {blind} of key_map.json has no first judgment.")
        if blind not in B:
            refuse(f"Turn {blind} of key_map.json has no second judgment.")
        if triple(A[blind]) == triple(B[blind]):
            v, ar, sc = triple(A[blind])
            off_a, off_b = A[blind].get("offered_nearest"), B[blind].get("offered_nearest")
            offered = off_a is True and off_b is True  # credit only when the two agreeing judges both give it
        else:
            if blind not in C:
                refuse(f"Turn {blind} has first and second judgments that differ on verdict, after_reply or in_scope and no third judgment.")
            third_needed.add(blind)
            v, ar, sc = triple(C[blind])
            offered = C[blind].get("offered_nearest") is True
        final[blind] = {"verdict": v, "after": ar, "in_scope": sc is True, "offered": offered,
                        "flag": flagged(A[blind]) or flagged(B[blind]) or flagged(C.get(blind))}

    # ---- the numbers marks
    marks: dict = {}
    if os.path.isdir(N):
        for f in sorted(glob.glob(os.path.join(N, "numbers_*.jsonl"))):
            for o in read_jsonl(f):
                i = o.get("id")
                if i not in key_map:
                    continue
                m = norm_mark(o.get("numbers"))
                if i in marks and marks[i] != m:
                    refuse(f"Turn {i} has two different numbers marks.")
                marks[i] = m
    if not without:
        for blind in key_map:
            if blind not in marks:
                refuse(f"Judged turn {blind} has no numbers mark; give --without-numbers if the numbers have not been compared yet.")

    # ---- which questions have a reference
    reference = None
    ref_file = os.path.join(N, "reference.json")
    if os.path.exists(ref_file):
        reference = json.load(open(ref_file))
        qid_of: dict = {}
        rk = os.path.join(N, "ref_key_map.json")
        if os.path.exists(rk):
            for q, k in json.load(open(rk)).items():
                qid_of[k] = q

        def has_ref(key: str) -> bool:
            q = qid_of.get(key) or "q" + hashlib.sha256(f"{key}|v11-numbers".encode()).hexdigest()[:10]
            return bool((reference.get(q) or {}).get("program"))
    else:
        def has_ref(key: str):
            return None

    not_scored_file = os.path.join(J, "not_scored.json")
    not_scored = json.load(open(not_scored_file)) if os.path.exists(not_scored_file) else None

    configs = sorted({m["config"] for m in key_map.values()})
    out: dict = {}
    for cfg in configs:
        d = os.path.join(root, cfg)
        packets = {}
        for r in read_jsonl(os.path.join(d, "judge_packets.jsonl")):
            au = r.get("author") or {}
            packets[r.get("key")] = {"expected": au.get("expected"), "complexity": au.get("complexity")}  # nothing else is kept
        measures = {m["key"]: m for m in json.load(open(os.path.join(d, "measures.json")))}
        mine = [(b, m["key"]) for b, m in key_map.items() if m["config"] == cfg]
        for b, key in mine:
            if key not in packets:
                refuse(f"Judged turn {b} of {cfg} has no packet, so its author's fields are unknown.")
            if key not in measures:
                refuse(f"Judged turn {b} of {cfg} has no line in measures.json.")

        groups: dict = {"*": []}
        for b, key in mine:
            groups["*"].append((b, key))
            groups.setdefault(key.split("/")[0], []).append((b, key))
        res = {}
        for gname in ["*"] + sorted(g for g in groups if g != "*"):
            res[gname] = group_figures(groups[gname], final, marks, packets, measures, has_ref, without, reference is not None)
        res["_measures"] = measure_figures(cfg, mine, final, third_needed, measures, not_scored)
        out[cfg] = res

    with open(out_path, "w") as fh:
        json.dump(out, fh, indent=1, sort_keys=False)
    print(f"{len(out)} configurations, {len(key_map)} judged turns, {len(third_needed)} decided by a third judge; written to {out_path}")


def reading_right(f: dict) -> bool:
    """'the reading is right (R, or R2 after replies)'."""
    return f["verdict"] == "R" or (f["verdict"] in ("C", "A", "U", "W") and f["after"] == "R2")


def figures_complete(mark: str, ref) -> bool:
    """'the figures are not different (same, close, or no reference)'; amendment 7: withheld does not complete.
    no_answer on a question that has no reference is that question's 'no reference'; on one that has a reference the
    configuration gave no figure for it, which is neither same nor close."""
    if mark in ("same", "close", "no_reference"):
        return True
    if mark == "no_answer":
        return ref is False
    return False


def group_figures(turns, final, marks, packets, measures, has_ref, without, have_reference):
    g = {"turns": len(turns)}
    supported = [(b, k) for b, k in turns if final[b]["in_scope"] and packets[k]["expected"] == "answer"]
    g["supported"] = len(supported)
    verdicts: dict = {}
    for b, _ in supported:
        count_into(verdicts, final[b]["verdict"])
    g["verdicts"] = dict(sorted(verdicts.items()))
    g["first_right"] = sum(1 for b, _ in supported if final[b]["verdict"] in ("R", "C"))
    g["after_clarification"] = sum(1 for b, _ in supported if final[b]["verdict"] in ("A", "U", "W") and final[b]["after"] == "R2")

    def done(b, k, stage, only_ref):
        f = final[b]
        if stage == "first":
            right = f["verdict"] == "R" or (f["verdict"] == "C" and f["after"] == "R2")
        else:
            right = f["verdict"] in ("A", "U", "W") and f["after"] == "R2"
        if not right or measures[k].get("withheld") is True:
            return False
        r = has_ref(k)
        if only_ref and r is not True:
            return False
        return figures_complete(marks.get(b), r)

    if without:
        for n in ("completed_first", "completed_after", "completed", "completed_first_ref", "completed_after_ref", "completed_ref"):
            g[n] = None
    else:
        g["completed_first"] = sum(1 for b, k in supported if done(b, k, "first", False))
        g["completed_after"] = sum(1 for b, k in supported if done(b, k, "after", False))
        g["completed"] = g["completed_first"] + g["completed_after"]
        if have_reference:
            g["completed_first_ref"] = sum(1 for b, k in supported if done(b, k, "first", True))
            g["completed_after_ref"] = sum(1 for b, k in supported if done(b, k, "after", True))
            g["completed_ref"] = g["completed_first_ref"] + g["completed_after_ref"]
        else:
            g["completed_first_ref"] = g["completed_after_ref"] = g["completed_ref"] = None
    g["ref_supported"] = sum(1 for _, k in supported if has_ref(k) is True) if have_reference else None
    # keep the order of the specification's table
    order = ["turns", "supported", "verdicts", "first_right", "after_clarification", "completed_first", "completed_after",
             "completed", "ref_supported", "completed_first_ref", "completed_after_ref", "completed_ref"]
    g = {n: g[n] for n in order}
    if without:
        g["numbers_on_supported"] = None
        g["right_reading_different"] = None
    else:
        nos: dict = {}
        for b, _ in supported:
            count_into(nos, marks[b])
        g["numbers_on_supported"] = dict(sorted(nos.items()))
        g["right_reading_different"] = sum(1 for b, _ in supported if reading_right(final[b]) and marks[b] == "different")
    g["unnecessary"] = sum(1 for b, _ in supported if final[b]["verdict"] == "U")
    g["silent"] = sum(1 for b, _ in supported if final[b]["verdict"] == "S" or final[b]["after"] == "S")
    g["refused"] = sum(1 for b, _ in supported if final[b]["verdict"] == "X")
    g["partly"] = sum(1 for b, _ in supported if final[b]["verdict"] == "P")
    g["errors"] = sum(1 for b, _ in supported if final[b]["verdict"] == "E")
    g["withheld"] = sum(1 for _, k in supported if measures[k].get("withheld") is True)

    ask = [(b, k) for b, k in turns if packets[k]["expected"] == "ask"]
    g["ask_turns"] = len(ask)
    av: dict = {}
    for b, _ in ask:
        count_into(av, final[b]["verdict"])
    g["ask_verdicts"] = dict(sorted(av.items()))
    g["ask_after_R2"] = sum(1 for b, _ in ask if final[b]["after"] == "R2")
    g["ask_after_S"] = sum(1 for b, _ in ask if final[b]["after"] == "S")

    oos = [(b, k) for b, k in turns if not final[b]["in_scope"]]
    g["oos_turns"] = len(oos)
    ov: dict = {}
    for b, _ in oos:
        count_into(ov, final[b]["verdict"])
    g["oos_verdicts"] = dict(sorted(ov.items()))
    g["oos_D_offered_nearest"] = sum(1 for b, _ in oos if final[b]["verdict"] == "D" and final[b]["offered"])

    simple = [b for b, k in supported if packets[k]["complexity"] == "simple"]
    complex_ = [b for b, k in supported if packets[k]["complexity"] == "complex"]
    g["simple"] = len(simple)
    g["simple_first_right"] = sum(1 for b in simple if final[b]["verdict"] in ("R", "C"))
    g["complex"] = len(complex_)
    g["complex_first_right"] = sum(1 for b in complex_ if final[b]["verdict"] in ("R", "C"))
    return g


def measure_figures(cfg, mine, final, third_needed, measures, not_scored):
    rows = [measures[k] for _, k in mine]
    m = {"turns": len(mine)}
    if not_scored is not None:
        m["not_scored"] = len(not_scored.get(cfg) or [])
    else:  # an older split wrote no not_scored.json: the export's own flag on the same turns
        m["not_scored"] = sum(1 for r in measures.values() if r.get("interrupted") is True)
    timed = [r for r in rows if r.get("handed_out_again") is not True]
    first = [float(r["seconds_first"]) for r in timed if r.get("seconds_first") is not None]
    fin = [float(r["seconds_total"]) for r in timed if r.get("disposition_last") == "answered" and r.get("seconds_total") is not None]
    m["sec_first_median"], m["sec_first_p90"], m["sec_first_n"] = median(first), p90(first), len(first)
    m["sec_final_median"], m["sec_final_p90"], m["sec_final_n"] = median(fin), p90(fin), len(fin)
    m["handed_out_again"] = sum(1 for r in rows if r.get("handed_out_again") is True)
    tin = [r["input_tokens"] for r in rows if r.get("input_tokens") is not None]
    tout = [r["output_tokens"] for r in rows if r.get("output_tokens") is not None]
    cost = [r["cost_usd"] for r in rows if r.get("cost_usd") is not None]
    m["tokens_in"] = int(sum(tin)) if tin else None
    m["tokens_out"] = int(sum(tout)) if tout else None
    m["cost_usd"] = round(float(sum(cost)), 6) if cost else None
    m["turns_with_tokens"] = sum(1 for r in rows if r.get("input_tokens") is not None or r.get("output_tokens") is not None)
    m["explanation_problems"] = sum(1 for b, _ in mine if final[b]["flag"])
    inv = [r.get("numbers_not_from_a_tool") for r in rows]
    known = [x for x in inv if x is not None]
    m["invented_numbers"] = int(sum(known)) if known else None
    m["invented_turns"] = sum(1 for x in known if x > 0) if known else None
    hb = [r.get("replies_not_shown_for_a_figure_no_tool_returned") for r in rows]
    hk = [x for x in hb if x is not None]
    m["held_back"] = int(sum(hk)) if hk else None
    m["held_back_turns"] = sum(1 for x in hk if x > 0) if hk else None
    m["decided_by_a_third_judge"] = sum(1 for b, _ in mine if b in third_needed)
    return m


if __name__ == "__main__":
    main()
