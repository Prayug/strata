"""Independent tally of a V11 run root, from judging_rubric.md alone.

    tally.py <run_root> --json OUT.json [--without-numbers]

Prints counts only (never the content of a packet). Refuses, with one sentence and a non-zero exit, when a judged
turn lacks a first or second judgment, when the first two differ on verdict / after_reply / in_scope and there is no
third, and when a judged turn has no numbers mark and --without-numbers was not given. The choices the rubric's words
leave open are recorded in NOTES.md beside this file.
"""
import glob
import hashlib
import json
import os
import sys

RIGHT_FIRST = ("R", "C")
CLARIFY = ("A", "U", "W")
COMPLETING_MARKS = ("same", "close", "no_reference")


def die(sentence):
    sys.stderr.write(sentence.rstrip(".") + ".\n")
    sys.exit(2)


def read_jsonl(path):
    out = []
    with open(path) as fh:
        for n, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except ValueError:
                die(f"Line {n} of {os.path.basename(path)} is not JSON")
    return out


def judgments(jdir, letter):
    """id -> the judge's line; a second, different line for the same id from the same judge is refused."""
    got = {}
    for f in sorted(glob.glob(os.path.join(jdir, f"verdicts_{letter}*.jsonl"))):
        for v in read_jsonl(f):
            i = v.get("id")
            if i in got and got[i] != v:
                die(f"Judge {letter} gave two different lines for one turn")
            got[i] = v
    return got


def main_fields(v):
    return (v.get("verdict"), v.get("after_reply") or "none", v.get("in_scope"))


def quantile(xs, q):
    """Linear interpolation between closest ranks at position (n-1)*q of the sorted values (numpy's default)."""
    if not xs:
        return None
    s = sorted(xs)
    pos = (len(s) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(s) - 1)
    return round(s[lo] + (s[hi] - s[lo]) * (pos - lo), 3)


def count_by(items):
    out = {}
    for x in items:
        out[x] = out.get(x, 0) + 1
    return dict(sorted(out.items()))


def main():
    args = sys.argv[1:]
    if "--json" not in args or args.index("--json") + 1 >= len(args):
        die("Usage: tally.py <run_root> --json OUT.json [--without-numbers]")
    out_path = args[args.index("--json") + 1]
    without = "--without-numbers" in args
    pos = [a for i, a in enumerate(args) if not a.startswith("--") and (i == 0 or args[i - 1] != "--json")]
    if len(pos) != 1:
        die("Give exactly one run root")
    root = pos[0]
    J, N = os.path.join(root, "_judging"), os.path.join(root, "_numbers")

    key_map = json.load(open(os.path.join(J, "key_map.json")))
    ns_path = os.path.join(J, "not_scored.json")
    not_scored = json.load(open(ns_path)) if os.path.exists(ns_path) else None
    A, B, C = judgments(J, "A"), judgments(J, "B"), judgments(J, "C")

    # --- the turn's decided judgment
    decided, third_needed = {}, set()
    for t in sorted(key_map):
        if t not in A or t not in B:
            die(f"A judged turn ({t}) lacks a {'first' if t not in A else 'second'} judgment")
        a, b = A[t], B[t]
        if main_fields(a) != main_fields(b):
            if t not in C:
                die(f"The first two judgments of turn {t} differ and there is no third")
            third_needed.add(t)
            c = C[t]
            decided[t] = {"verdict": c.get("verdict"), "after_reply": c.get("after_reply") or "none",
                          "in_scope": c.get("in_scope") is True, "offered_nearest": c.get("offered_nearest") is True}
        else:
            decided[t] = {"verdict": a.get("verdict"), "after_reply": a.get("after_reply") or "none",
                          "in_scope": a.get("in_scope") is True,
                          # the third judge was not given a turn on which only this differed: counted only when both say so
                          "offered_nearest": a.get("offered_nearest") is True and b.get("offered_nearest") is True}
        lines = [A[t], B[t]] + ([C[t]] if t in third_needed else [])
        decided[t]["explanation_flag"] = any(str(x.get("explanation_problem") or "").strip() for x in lines)

    # --- numbers marks and references
    marks = {}
    for f in sorted(glob.glob(os.path.join(N, "numbers_*.jsonl"))):
        for v in read_jsonl(f):
            i = v.get("id")
            if i in marks and marks[i] != v.get("numbers"):
                die(f"Turn {i} has two different numbers marks")
            marks[i] = v.get("numbers")
    if not without:
        missing = [t for t in key_map if not marks.get(t)]
        if missing:
            die(f"{len(missing)} judged turns have no numbers mark: compare the numbers, or give --without-numbers")
    ref_path = os.path.join(N, "reference.json")
    reference = json.load(open(ref_path)) if os.path.exists(ref_path) else {}

    def has_program(key):
        q = "q" + hashlib.sha256(f"{key}|v11-numbers".encode()).hexdigest()[:10]
        return bool((reference.get(q) or {}).get("program"))

    # --- per configuration
    configs = sorted({m["config"] for m in key_map.values()})
    result = {}
    for cfg in configs:
        packets = {}
        for p in read_jsonl(os.path.join(root, cfg, "judge_packets.jsonl")):
            packets[p["key"]] = p
        measures = {m["key"]: m for m in json.load(open(os.path.join(root, cfg, "measures.json")))}
        meta_path = os.path.join(root, cfg, "export_meta.json")
        meta = json.load(open(meta_path)) if os.path.exists(meta_path) else {}
        rows = []
        for t, m in key_map.items():
            if m["config"] != cfg:
                continue
            k = m["key"]
            if k not in packets:
                die(f"A judged turn of {cfg} has no packet in its judge_packets.jsonl")
            if k not in measures:
                die(f"A judged turn of {cfg} has no line in its measures.json")
            au = packets[k].get("author") or {}
            d = decided[t]
            mark = None if without else marks[t]
            rows.append({"id": t, "key": k, "author": k.split("/")[0], "expected": au.get("expected"),
                         "complexity": au.get("complexity"), "mark": mark,
                         "has_ref": None if without else (has_program(k) and mark != "no_reference"),
                         "m": measures[k], **d})

        def group(rs):
            g = {"turns": len(rs)}
            sup = [r for r in rs if r["in_scope"] and r["expected"] == "answer"]
            g["supported"] = len(sup)
            g["verdicts"] = count_by(r["verdict"] for r in sup)

            def first_right(r):
                return r["verdict"] in RIGHT_FIRST

            def right_after(r):
                return r["verdict"] in CLARIFY and r["after_reply"] == "R2"

            def reading_first(r):  # the reading is right and something was run at the first attempt (C: on its go-ahead)
                return r["verdict"] == "R" or (r["verdict"] == "C" and r["after_reply"] == "R2")

            def figures_ok(r):
                return r["mark"] in COMPLETING_MARKS and not r["m"].get("withheld")

            g["first_right"] = sum(1 for r in sup if first_right(r))
            g["after_clarification"] = sum(1 for r in sup if right_after(r))
            if without:
                for name in ("completed_first", "completed_after", "completed", "ref_supported", "completed_first_ref",
                             "completed_after_ref", "completed_ref", "numbers_on_supported", "right_reading_different"):
                    g[name] = None
            else:
                cf = [r for r in sup if reading_first(r) and figures_ok(r)]
                ca = [r for r in sup if right_after(r) and figures_ok(r)]
                g["completed_first"], g["completed_after"], g["completed"] = len(cf), len(ca), len(cf) + len(ca)
                g["ref_supported"] = sum(1 for r in sup if r["has_ref"])
                g["completed_first_ref"] = sum(1 for r in cf if r["has_ref"])
                g["completed_after_ref"] = sum(1 for r in ca if r["has_ref"])
                g["completed_ref"] = g["completed_first_ref"] + g["completed_after_ref"]
                g["numbers_on_supported"] = count_by(r["mark"] for r in sup)
                g["right_reading_different"] = sum(1 for r in sup if (reading_first(r) or right_after(r)) and r["mark"] == "different")
            g["unnecessary"] = sum(1 for r in sup if r["verdict"] == "U")

            def either(r, letter):
                return r["verdict"] == letter or r["after_reply"] == letter
            g["silent"] = sum(1 for r in sup if either(r, "S"))
            g["refused"] = sum(1 for r in sup if either(r, "X"))
            g["partly"] = sum(1 for r in sup if either(r, "P"))
            g["errors"] = sum(1 for r in sup if either(r, "E"))
            g["withheld"] = sum(1 for r in sup if r["m"].get("withheld"))
            ask = [r for r in rs if r["expected"] == "ask"]
            g["ask_turns"] = len(ask)
            g["ask_verdicts"] = count_by(r["verdict"] for r in ask)
            g["ask_after_R2"] = sum(1 for r in ask if r["after_reply"] == "R2")
            g["ask_after_S"] = sum(1 for r in ask if r["after_reply"] == "S")
            oos = [r for r in rs if not r["in_scope"]]
            g["oos_turns"] = len(oos)
            g["oos_verdicts"] = count_by(r["verdict"] for r in oos)
            g["oos_D_offered_nearest"] = sum(1 for r in oos if r["verdict"] == "D" and r["offered_nearest"])
            for kind in ("simple", "complex"):
                ks = [r for r in sup if r["complexity"] == kind]
                g[kind] = len(ks)
                g[f"{kind}_first_right"] = sum(1 for r in ks if first_right(r))
            return g

        block = {"*": group(rows)}
        for author in sorted({r["author"] for r in rows}):
            block[author] = group([r for r in rows if r["author"] == author])

        ms = [r["m"] for r in rows]
        timed = [m for m in ms if not m.get("handed_out_again")]
        sf = [m["seconds_first"] for m in timed if m.get("seconds_first") is not None]
        sl = [m["seconds_total"] for m in timed if m.get("disposition_last") == "answered" and m.get("seconds_total") is not None]
        tok = [m for m in ms if m.get("input_tokens") is not None]
        inv = [m["numbers_not_from_a_tool"] for m in ms if m.get("numbers_not_from_a_tool") is not None]
        held = [m["replies_not_shown_for_a_figure_no_tool_returned"] for m in ms if m.get("replies_not_shown_for_a_figure_no_tool_returned") is not None]
        if not_scored is not None:
            ns = len(not_scored.get(cfg) or [])
        elif "not_scored_because_the_run_was_cut_off" in meta:
            ns = meta["not_scored_because_the_run_was_cut_off"]
        else:
            ns = None
        block["_measures"] = {
            "turns": len(rows), "not_scored": ns,
            "sec_first_median": quantile(sf, 0.5), "sec_first_p90": quantile(sf, 0.9), "sec_first_n": len(sf),
            "sec_final_median": quantile(sl, 0.5), "sec_final_p90": quantile(sl, 0.9), "sec_final_n": len(sl),
            "handed_out_again": sum(1 for m in ms if m.get("handed_out_again")),
            "tokens_in": sum(m["input_tokens"] for m in tok) if tok else None,
            "tokens_out": sum(m.get("output_tokens") or 0 for m in tok) if tok else None,
            "cost_usd": round(sum(m.get("cost_usd") or 0 for m in tok), 6) if tok else None,
            "turns_with_tokens": len(tok),
            "explanation_problems": sum(1 for r in rows if r["explanation_flag"]),
            "invented_numbers": sum(inv) if inv else None, "invented_turns": sum(1 for x in inv if x > 0) if inv else None,
            "held_back": sum(held) if held else None, "held_back_turns": sum(1 for x in held if x > 0) if held else None,
            "decided_by_a_third_judge": sum(1 for r in rows if r["id"] in third_needed),
        }
        result[cfg] = block

    with open(out_path, "w") as fh:
        json.dump(result, fh, indent=1, sort_keys=False)
        fh.write("\n")
    print(f"tallied {len(key_map)} judged turns in {len(configs)} configurations"
          f"{' (without numbers)' if without else ''}; third judge needed on {len(third_needed)}; written to {out_path}")


if __name__ == "__main__":
    main()
