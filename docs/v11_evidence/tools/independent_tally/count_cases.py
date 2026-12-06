"""Read a fixture run root back and count the cases it holds; check that its files agree with each other.

    count_cases.py <run_root> [--json OUT.json]

Prints a markdown section (tables of cases with counts, then any inconsistency found). Independent of make_fixture.py:
it reads only the fixture's files. The verdict a turn is counted under is the line that decides it: the first judge's
line when the first two agree on verdict, after_reply (absent, null or "" counted as "none", D3a; any other value that
is not a string is counted as a fault of form under its own name) and in_scope, else the third judge's line.

Besides the verdicts, marks and measures it counts the cases of the decisions taken after the second review: R followed
by R2, S, P, X or E after a reply (D1); a comparer's no_reference on a question with a reference, listed in
collect_compare.json as a reference that failed over the stated period or not listed (D2); explanation fields holding
words for "none", those holding no letter and no digit, null ones, and those that are flags (D8 and D8a, by the rule
written in judge_tally.py's docstring); a turn marked different that the run tool withheld; turns whose last response
was a reply in words; turns that record tokens but no cost; measures rows that lack a key the tally reads, repeat a
key, or hold a field of the wrong type; the lists of D7. It checks the fixed reference
set (every program's sha256 against reference.json, reference.json's against reference_fixed.json and
packets_meta.json) and split_meta.json's hashes. Standard library only.
"""
import hashlib
import json
import re
import sys
from pathlib import Path

root = Path(sys.argv[1])
J, N = root / "_judging", root / "_numbers"
ALL_V = ["R", "C", "B", "A", "U", "D", "D+", "X", "G", "P", "W", "S", "E"]
PAUSED = {"A", "U", "C", "W"}
MARKS = ["same", "close", "different", "withheld", "no_reference", "no_answer"]
problems = []


def jl(p):
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]


def gave_figures(stage) -> bool:
    if not isinstance(stage, dict):
        return False
    if any((a.get("headline") or a.get("numbers")) and not a.get("failed") for a in stage.get("answers") or [] if isinstance(a, dict)):
        return True
    if any(isinstance(r, dict) and (r.get("figures_by_strata") or r.get("headline_by_strata")) for r in stage.get("technical_record_of_what_was_computed") or []):
        return True
    return stage.get("disposition") in ("answered", "replied") or bool(stage.get("lookups_of_earlier_results"))


key_map = json.loads((J / "key_map.json").read_text())
not_scored = json.loads((J / "not_scored.json").read_text())
configs = sorted({m["config"] for m in key_map.values()})
meta = {c: json.loads((root / c / "export_meta.json").read_text()) for c in configs}
measures_rows = {c: json.loads((root / c / "measures.json").read_text()) for c in configs}
measures = {c: {m["key"]: m for m in measures_rows[c] if isinstance(m.get("key"), str)} for c in configs}
MEASURE_KEYS = ("key", "disposition_first", "disposition_last", "withheld", "handed_out_again")
NUMERIC = ("seconds_first", "seconds_total", "input_tokens", "output_tokens", "cost_usd", "model_calls", "tool_calls", "replies",
           "numbers_not_from_a_tool", "replies_not_shown_for_a_figure_no_tool_returned")


def wrong_type(r):
    """A field the tally reads, of a type it refuses (finding N21)."""
    return (any(k in r and not isinstance(r[k], bool) for k in ("withheld", "handed_out_again", "interrupted"))
            or any(k in r and not isinstance(r[k], str) for k in ("key", "disposition_first", "disposition_last"))
            or any(r.get(k) is not None and (isinstance(r[k], bool) or not isinstance(r[k], (int, float))) for k in NUMERIC))
NONE_FIRST = {"none", "no", "nothing", "na", "n/a", "null", "nil", "empty"}
NONE_REST = {"found", "noted", "identified", "apparent", "observed", "detected", "problem", "problems", "issue", "issues", "explanation", "explanations", "here", "such"}


def no_letter(t):
    """D8a: the field holds no letter and no digit (empty, a dash, a full stop)."""
    return not re.search(r"[^\W_]", t or "")


def none_words(t):
    """D8a, or D8: at most four words (lower-cased, punctuation removed) the first a word for none."""
    w = re.sub(r"[^\w\s]|_", "", (t or "").strip().lower()).split()
    return no_letter(t) or (bool(w) and len(w) <= 4 and w[0] in NONE_FIRST and all(x in NONE_REST for x in w[1:]))
cfg_rows = {c: {r["key"]: r for r in jl(root / c / "judge_packets.jsonl")} for c in configs}


def lines_of(prefix):
    out = {}
    for f in sorted(J.glob(f"{prefix}*.jsonl")):
        for o in jl(f):
            if o["id"] in out:
                problems.append(f"{f.name}: {o['id']} twice")
            out[o["id"]] = o
    return out


batch_A, batch_B, batch_C = lines_of("batch_A"), lines_of("batch_B"), lines_of("batch_C")
vA, vB, vC = lines_of("verdicts_A"), lines_of("verdicts_B"), lines_of("verdicts_C")
for name, d in (("batch_A", batch_A), ("batch_B", batch_B), ("verdicts_A", vA), ("verdicts_B", vB)):
    if set(d) != set(key_map):
        problems.append(f"{name}: ids differ from key_map ({len(set(d) ^ set(key_map))})")
if set(vC) != set(batch_C):
    problems.append("verdicts_C and batch_C hold different ids")
for f in sorted(J.glob("verdicts_*.jsonl")):
    b = J / f.name.replace("verdicts_", "batch_")
    if [o["id"] for o in jl(f)] != [o["id"] for o in jl(b)]:
        problems.append(f"{f.name}: not in the order of {b.name}")
for tid, m in key_map.items():
    if "t" + hashlib.sha256(f"{m['config']}|{m['key']}|v11".encode()).hexdigest()[:10] != tid:
        problems.append(f"blind id {tid} does not match {m}")
for c, ks in not_scored.items():
    for k in ks:
        if any(m["config"] == c and m["key"] == k for m in key_map.values()):
            problems.append(f"not scored {c} {k} is in key_map")
        if not cfg_rows[c][k].get("interrupted") or not measures[c][k].get("interrupted"):
            problems.append(f"not scored {c} {k} not marked interrupted in packets/measures")
for c in configs:
    judged = {m["key"] for m in key_map.values() if m["config"] == c}
    if judged | set(not_scored.get(c, [])) != set(cfg_rows[c]) or set(measures[c]) != set(cfg_rows[c]):
        problems.append(f"{c}: packets, measures, key_map and not_scored do not cover the same turns")
    if meta[c]["turns"] != len(cfg_rows[c]) or meta[c]["not_scored_because_the_run_was_cut_off"] != len(not_scored.get(c, [])):
        problems.append(f"{c}: export_meta counts wrong")


def nafter(o):
    x = o.get("after_reply")
    if x is None or x == "":
        return "none"  # D3a
    return x if isinstance(x, str) else f"not a string ({json.dumps(x)})"


def trio(o):
    return (o.get("verdict"), nafter(o), o.get("in_scope"))


# ---- the judges' split ----
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()  # noqa: E731
sm = json.loads((J / "split_meta.json").read_text()) if (J / "split_meta.json").exists() else None
if sm is None:
    problems.append("no _judging/split_meta.json")
else:
    if sorted(sm.get("configs") or []) != configs:
        problems.append("split_meta.json names other configurations than key_map.json")
    for c in configs:
        if (sm.get("packets_sha256") or {}).get(c) != sha(root / c / "judge_packets.jsonl") or (sm.get("measures_sha256") or {}).get(c) != sha(root / c / "measures.json"):
            problems.append(f"{c}: split_meta.json does not hold the hashes of its packets and measures")

# ---- numbers ----
ref = json.loads((N / "reference.json").read_text())
ref_sha = sha(N / "reference.json")
fixed = json.loads((N / "reference_fixed.json").read_text()) if (N / "reference_fixed.json").exists() else None
pm = json.loads((N / "packets_meta.json").read_text()) if (N / "packets_meta.json").exists() else None
if fixed is None or fixed.get("reference_sha256") != ref_sha:
    problems.append("reference_fixed.json is missing or does not hold the sha256 of reference.json")
if pm is None or pm.get("reference_sha256") != ref_sha:
    problems.append("packets_meta.json is missing or does not hold the sha256 of reference.json")
programs_ok = 0
for q, e in ref.items():
    if e.get("program"):
        p = N / e["program"]
        if e["program"].startswith("/") or not p.is_file() or sha(p) != e.get("sha256"):
            problems.append(f"{q}: its reference program is not at a relative path with the sha256 reference.json gives")
        else:
            programs_ok += 1
cc = json.loads((N / "collect_compare.json").read_text()) if (N / "collect_compare.json").exists() else {}
verified = set(cc.get("reference_failed_over_the_stated_period") or {})
if sorted(verified) != sorted(cc.get("no_reference_accepted_from_a_comparer") or []):
    problems.append("collect_compare.json: the old list no_reference_accepted_from_a_comparer is not the same as reference_failed_over_the_stated_period")
ref_key_map = json.loads((N / "ref_key_map.json").read_text())
rule = {o["id"]: o for o in jl(N / "numbers_by_rule.jsonl")}
cmp_in = {}
for f in sorted(N.glob("cmp_*.jsonl")):
    for o in jl(f):
        cmp_in[o["id"]] = o
cmp = {}
for f in sorted(N.glob("numbers_cmp_*.jsonl")):
    for o in jl(f):
        cmp[o["id"]] = o
    if [o["id"] for o in jl(f)] != [o["id"] for o in jl(N / f.name.replace("numbers_", ""))]:
        problems.append(f"{f.name} not in the order of its comparer batch")
if set(cmp) != set(cmp_in):
    problems.append("comparer marks and comparer batches hold different ids")
if set(rule) & set(cmp) or set(rule) | set(cmp) != set(key_map):
    problems.append("numbers marks do not cover every judged turn exactly once")
for tid, m in key_map.items():
    q = "q" + hashlib.sha256(f"{m['key']}|v11-numbers".encode()).hexdigest()[:10]
    if ref_key_map.get(q) != m["key"] or q not in ref:
        problems.append(f"{m['key']}: no reference entry")
        continue
    p = batch_A[tid]
    figs = any(gave_figures(s) for s in [p.get("stage_1_what_happened")] + list(p.get("after_each_reply") or []))
    want = "no_answer" if not figs else ("no_reference" if not ref[q]["program"] else None)
    if want and (tid not in rule or rule[tid]["numbers"] != want):
        problems.append(f"{tid}: by-rule mark should be {want}")
    if not want and tid not in cmp:
        problems.append(f"{tid}: should have gone to a comparer")
    if tid in cmp and cmp[tid]["numbers"] not in ("same", "close", "different", "withheld", "no_answer", "no_reference"):
        problems.append(f"{tid}: comparer mark {cmp[tid]['numbers']}")
    if tid in cmp and cmp[tid]["numbers"] == "no_reference" and not str(cmp[tid].get("note", "")).startswith("REFERENCE FAILED"):
        problems.append(f"{tid}: a comparer's no_reference whose note does not begin REFERENCE FAILED")
    if tid in verified and not (tid in cmp and cmp[tid]["numbers"] == "no_reference"):
        problems.append(f"{tid}: listed as a reference failed but not a comparer's no_reference")
    if (p.get("author") or {}).get("expected") == "decline" and ref[q]["program"]:
        problems.append(f"{tid}: a reference on a turn the author expected to decline")

# ---- the cases ----
C = {}


def add(*k):
    C[k] = C.get(k, 0) + 1


for tid, m in key_map.items():
    cfg, key = m["config"], m["key"]
    a, b, c = vA[tid], vB[tid], vC.get(tid)
    differ = trio(a) != trio(b)
    if differ != (c is not None):
        problems.append(f"{tid}: third judge {'missing' if differ else 'present without a difference'}")
    d = c if differ and c else a
    v, aft, ins = d.get("verdict"), nafter(d), d.get("in_scope")
    p = batch_A[tid]
    exp = (p.get("author") or {}).get("expected")
    q = "q" + hashlib.sha256(f"{key}|v11-numbers".encode()).hexdigest()[:10]
    has_ref = bool(ref[q]["program"])
    mark = (rule.get(tid) or cmp.get(tid) or {}).get("numbers")
    failed = tid in cmp and mark == "no_reference"
    replies = len(p.get("simulated_user_replies") or [])
    figs = any(gave_figures(s) for s in [p.get("stage_1_what_happened")] + list(p.get("after_each_reply") or []))
    add("verdict", v)
    add("verdict_cfg", cfg, v)
    add("verdict_scope", v, ins)
    add("verdict_exp", v, exp)
    add("scope", ins)
    add("expected", exp)
    add("after", v in PAUSED, aft)
    add("after_by_v", v, aft)
    if v in PAUSED:
        add("paused_after", v, aft)
    if v in PAUSED and exp == "ask":
        add("ask_after", aft)
    # judges
    if not differ:
        if a == b or {k: x for k, x in a.items() if k != "why"} == {k: x for k, x in b.items() if k != "why"}:
            add("judges", "agree on every field")
        elif a.get("offered_nearest") != b.get("offered_nearest") and a.get("explanation_problem") == b.get("explanation_problem"):
            add("judges", "agree on verdict, after_reply, in_scope; differ in offered_nearest (no third line)")
        elif a.get("explanation_problem") != b.get("explanation_problem"):
            add("judges", "agree on verdict, after_reply, in_scope; differ in explanation_problem (no third line)")
        else:
            add("judges", "agree on the three fields; differ only in the form of after_reply (no third line)")
    else:
        fields = [n for n, x, y in zip(("verdict", "after_reply", "in_scope"), trio(a), trio(b)) if x != y]
        if fields == ["in_scope"]:
            add("judges", "differ only in in_scope (third line present)")
        elif fields == ["after_reply"]:
            add("judges", "differ only in after_reply (third line present)")
        else:
            who = "the first" if trio(c) == trio(a) else "the second" if trio(c) == trio(b) else "neither"
            add("judges", f"differ in verdict; third agrees with {who}")
    # numbers
    add("mark", mark)
    add("mark_source", "by rule" if tid in rule else "comparer", mark)
    right = (v == "R" and aft in ("none", "R2")) or (v in PAUSED and aft == "R2")
    if failed:
        add("D2", "reference failed, verified (in collect_compare.json)" if tid in verified else "reference failed, NOT verified (not in collect_compare.json)")
        if right and ins is True and exp == "answer":
            add("D2", ("verified" if tid in verified else "not verified") + ", on a supported right reading in the end")
    if v == "R" and aft != "none":
        add("D1", f"R then {aft} after a reply")
        if aft != "R2" and ins is True and exp == "answer" and mark in ("same", "close", "no_reference"):
            add("D1", f"R then S, P, X or E, supported, marked {'reference failed' if failed else mark}")
    if v == "R":
        add("right_mark", "R", mark)
    if aft == "R2":
        add("right_mark", "R2 after " + v, mark)
        add("right_mark", "R2", mark)
    supported = ins is True and exp == "answer"
    if supported:
        add("supported")
        if has_ref and not figs:
            add("supported, reference, no figures", p["stage_1_what_happened"]["disposition"])
        if not has_ref:
            add("supported, no reference")
    # D8: what the judges wrote in the explanation field
    for line_ in (a, b) + ((c,) if c else ()):
        t = line_.get("explanation_problem")
        if isinstance(t, str) and t.strip():
            add("D8", "no letter and no digit (not a flag, D8a)" if no_letter(t) else "words for none (not a flag)" if none_words(t) else "a flag")
        elif "explanation_problem" in line_ and t is None:
            add("D8", "null (not a flag, D8a)")
    # measures
    me = measures[cfg][key]
    if me.get("withheld"):
        add("withheld_v", v)
        if right:
            add("withheld_right")
        if mark == "different":
            add("different and withheld", "on a right reading in the end" if right else "other")
    if me.get("disposition_last") == "replied":
        add("replied", "last response a reply in words")
    # unusual
    if "after_reply" not in a or "after_reply" not in b:
        add("unusual", "after_reply absent in a judge's line")
    if a.get("after_reply") == "" or b.get("after_reply") == "":
        add("unusual", "after_reply \"\" in a judge's line")
    if ("after_reply" in a and a["after_reply"] is None) or ("after_reply" in b and b["after_reply"] is None):
        add("unusual", "after_reply null in a judge's line")
    if any(x is not None and "after_reply" in x and x["after_reply"] is not None and not isinstance(x["after_reply"], str) for x in (a, b, c)):
        add("unusual", "after_reply not a string in a judge's line (a fault of form, D3a: the tally refuses it)")
    if v == "R" and ins is False:
        add("unusual", "in_scope false with first verdict R")
    if v in ("C", "W") and aft == "none":
        add("unusual", f"first verdict {v} with after_reply none")
    if v == "X" and mark == "same":
        add("unusual", "numbers same on a turn judged X")
    if replies == 0 and aft != "none":
        add("unusual", f"after_reply {aft} after {v} on a turn where no simulated user replied (D3)")
    if replies > 0 and aft == "none":
        add("unusual", f"after_reply none after {v} on a turn where a simulated user replied (D3)")
    if v in PAUSED and replies == 0:
        add("note", "paused first verdict on a turn with no simulated reply")

M = {}
for c in configs:
    rows = list(measures[c].values())
    M[c] = {"kind": meta[c]["kind"], "engine": meta[c]["engine"], "like": meta[c]["like"], "turns in measures": len(rows),
            "not scored (cut off)": len(not_scored.get(c, [])),
            "of which the model's server went away": meta[c].get("of_which_because_the_models_server_went_away"),
            "exported on the code of its run": meta[c].get("exported_on_the_code_of_the_run"),
            "rows lacking a key the tally reads": sum(1 for r in measures_rows[c] if any(k not in r for k in MEASURE_KEYS)),
            "keys given twice": len(measures_rows[c]) - len({str(r.get("key")) for r in measures_rows[c]}),
            "rows with a field of the wrong type": sum(1 for r in measures_rows[c] if wrong_type(r)),
            "withheld true": sum(1 for r in rows if r.get("withheld")),
            "handed_out_again true": sum(1 for r in rows if r.get("handed_out_again")),
            "last response replied (words)": sum(1 for r in rows if r.get("disposition_last") == "replied"),
            "seconds_first null": sum(1 for r in rows if r["seconds_first"] is None),
            "seconds_total null": sum(1 for r in rows if r["seconds_total"] is None),
            "tokens recorded": sum(1 for r in rows if r["input_tokens"] is not None),
            "tokens null": sum(1 for r in rows if r["input_tokens"] is None),
            "tokens recorded, cost null": sum(1 for r in rows if r["input_tokens"] is not None and r["cost_usd"] is None),
            "numbers_not_from_a_tool int": sum(1 for r in rows if isinstance(r["numbers_not_from_a_tool"], int)),
            "numbers_not_from_a_tool > 0": sum(1 for r in rows if (r["numbers_not_from_a_tool"] or 0) > 0),
            "numbers_not_from_a_tool null": sum(1 for r in rows if r["numbers_not_from_a_tool"] is None),
            "replies_not_shown int": sum(1 for r in rows if isinstance(r["replies_not_shown_for_a_figure_no_tool_returned"], int)),
            "replies_not_shown > 0": sum(1 for r in rows if (r["replies_not_shown_for_a_figure_no_tool_returned"] or 0) > 0),
            "replies_not_shown null": sum(1 for r in rows if r["replies_not_shown_for_a_figure_no_tool_returned"] is None)}


def g(*k):
    return C.get(k, 0)


out = [f"### {root.name}", "", f"Judged turns {len(key_map)} in {len(configs)} configurations; third-judge lines {len(vC)}; "
       f"not scored {sum(len(v) for v in not_scored.values())}.", ""]
out += ["#### First verdict (the deciding line), by configuration, scope and the author's expectation", "",
        "| verdict | all | " + " | ".join(configs) + " | in scope | out of scope | exp. answer | exp. ask | exp. decline |",
        "|---" * (7 + len(configs)) + "|"]
for v in ALL_V:
    out.append(f"| {v} | {g('verdict', v)} | " + " | ".join(str(g("verdict_cfg", c, v)) for c in configs)
               + f" | {g('verdict_scope', v, True)} | {g('verdict_scope', v, False)} | {g('verdict_exp', v, 'answer')} | {g('verdict_exp', v, 'ask')} | {g('verdict_exp', v, 'decline')} |")
out += ["", "#### after_reply (deciding line)", "", "| first verdict | R2 | S | P | X | E | none |", "|---|---|---|---|---|---|---|"]
for v in ALL_V:
    out.append(f"| {v} | " + " | ".join(str(g("after_by_v", v, x)) for x in ("R2", "S", "P", "X", "E", "none")) + " |")
out += ["", f"Non-pausing first verdicts with after_reply none: {g('after', False, 'none')}; on expected-ask turns after a pausing verdict: "
        + ", ".join(f"{x} {g('ask_after', x)}" for x in ("R2", "S", "P", "X", "E", "none")), ""]
out += ["#### The judges' lines", "", "| how the first two judges' lines relate | turns |", "|---|---|"]
for k in sorted(k for k in C if k[0] == "judges"):
    out.append(f"| {k[1]} | {C[k]} |")
out += ["", "#### Numbers marks", "", "| mark | all | by rule | by a comparer | first verdict R | R2 after a reply |", "|---|---|---|---|---|---|"]
for mk in MARKS:
    out.append(f"| {mk} | {g('mark', mk)} | {g('mark_source', 'by rule', mk)} | {g('mark_source', 'comparer', mk)} | {g('right_mark', 'R', mk)} | {g('right_mark', 'R2', mk)} |")
out += ["", "| supported turns | count |", "|---|---|", f"| supported (in scope, author expected an answer) | {g('supported')} |"]
for k in sorted(k for k in C if k[0] == "supported, reference, no figures"):
    out.append(f"| with a reference, no figures given (first response {k[1]}) | {C[k]} |")
out += [f"| without a reference | {g('supported, no reference')} |", ""]
out += ["#### Measures and export_meta", "", "| | " + " | ".join(configs) + " |", "|---" * (1 + len(configs)) + "|"]
for name in M[configs[0]]:
    out.append(f"| {name} | " + " | ".join(str(M[c][name]) for c in configs) + " |")
wv = sorted(k[1] for k in C if k[0] == "withheld_v")
out += ["", "Turns with measures withheld true, by first verdict: " + ", ".join(f"{v} {g('withheld_v', v)}" for v in wv)
        + f"; on a right reading (R, or R2): {g('withheld_right')}.", ""]
out += ["#### Cases of the decisions after the second review (D1, D2, D7, D8) and of finding 08", "", "| case | turns |", "|---|---|"]
out += [f"| {k[0]}: {k[1]} | {C[k]} |" for k in sorted(k for k in C if k[0] in ("D1", "D2", "D8", "different and withheld", "replied"))]
out += [f"| D7: compared with an alternative | {len(cc.get('compared_with_an_alternative') or [])} |",
        f"| D7: also-fine reading not in the reference | {len(cc.get('also_fine_reading_not_in_the_reference') or [])} |",
        f"| reference programs with the sha256 reference.json gives | {programs_ok} |", ""]
un = sorted(k for k in C if k[0] == "unusual")
out += ["#### Combinations outside the judges' instructions", "", "| combination | turns |", "|---|---|"]
out += [f"| {k[1]} | {C[k]} |" for k in un] or ["| (none) | 0 |"]
out += ["", "#### Consistency", ""]
out += [f"- {p}" for p in problems[:40]] or ["No inconsistency found between the files."]
for k in sorted(k for k in C if k[0] == "note"):
    out.append(f"- note: {k[1]}: {C[k]}")
print("\n".join(out))
if "--json" in sys.argv:
    o = sys.argv[sys.argv.index("--json") + 1]
    Path(o).write_text(json.dumps({"counts": [[list(k), n] for k, n in C.items()], "measures": M, "problems": problems,
                                   "turns": len(key_map), "third": len(vC)}, default=str))
