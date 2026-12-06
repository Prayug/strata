"""Write the report's result tables (Markdown) from the tally's named figures, so that no figure is typed by hand.

    report_tables.py <summary.json> [--rows rows.json] [--order a,b,c] [--names "a=Label A;b=Label B"]

`summary.json` is what `judge_tally.py --summary` writes; `rows.json` is what `judge_tally.py --out` writes (one row per
judged turn), used only for the table on the questions that the judges found supported in every configuration, which
takes each turn's `right_end` and `completed` as the tally decided them (D1, D2). Every percentage is of the supported
turns of its own column unless the row says otherwise. A figure the tally did not give (the numbers were not compared; a
measure that does not apply to an arrangement) is printed as "not given" or "n/a", never as zero. The tables give the
figures of decisions D1 (right in the end), D2 (a reference that could not be run over the stated period: counted apart,
not completed), D8 and D8a (words for "none", and a field with no letter and no digit, are not a flag) as the tally
counted them, the breakdown of right readings not completed, the measures of each author, and the tally's notes, with
whether it was run with --rehearsal and the sha256 of the reference set. Prints Markdown only: it computes nothing that
the tally did not, apart from sums and shares of the tally's own counts and the last table, which is counted from the
tally's rows. It checks nothing itself: run tally_crosscheck.py on the same two files first (it checks every key of the
summary and every field of the rows that this program reads, finding N18 and N19), and use the tables only when it
exits 0."""
import collections
import json
import sys
from pathlib import Path

if len(sys.argv) < 2 or sys.argv[1].startswith("--"):
    sys.exit(__doc__)
S = json.loads(Path(sys.argv[1]).read_text())


def arg(name):
    at = [i for i, x in enumerate(sys.argv) if x == name]
    if at and (at[0] + 1 >= len(sys.argv) or sys.argv[at[0] + 1].startswith("--")):
        sys.exit(f"{name} is given with no value.")
    return sys.argv[at[0] + 1] if at else None



configs = sorted(c for c in S if not c.startswith("_"))
if not configs:
    sys.exit("The summary holds no configuration: give the file judge_tally.py --summary wrote.")
order = [c for c in (arg("--order") or "").split(",") if c in configs] or configs
names = dict(x.split("=", 1) for x in (arg("--names") or "").split(";") if "=" in x)
rows = json.loads(Path(arg("--rows")).read_text()) if arg("--rows") else None
NG = "not given"


def head(first):
    return "| " + first + " | " + " | ".join(names.get(c, c) for c in order) + " |\n|" + " --- |" * (len(order) + 1)


def pct(x, n):
    if x is None or n is None:
        return NG
    return f"{x} ({100 * x / n:.1f}%)" if n else f"{x}"


def num(x):
    return NG if x is None else x


def add(*xs):
    return None if any(x is None for x in xs) else sum(xs)


def line(label, fn):
    return "| " + label + " | " + " | ".join(str(fn(S[c]["*"], S[c].get("_measures", {}))) for c in order) + " |"


def sec(x):
    return "n/a" if x is None else f"{x:.2f} s"


def thousands(x):
    return "n/a" if x is None else f"{x:,}"


def others(counter, known):
    return ", ".join(f"{k} {n}" for k, n in sorted((counter or {}).items()) if k not in known and n) or "none"


v = lambda g, k: (g.get("verdicts") or {}).get(k, 0)  # noqa: E731
if S.get("_rehearsal"):
    print("**This summary was written by a tally run with --rehearsal: it is not the tally of a sealed run.**\n")
ref_info = S.get("_reference") or {}
if ref_info.get("reference_sha256"):
    print(f"Reference set: sha256 of reference.json `{ref_info['reference_sha256']}`" + ("" if ref_info.get("fixed") else " (not fixed)") + ".\n")
print("### Readings, on the supported turns\n")
print(head("Supported turns: in scope by the judges, and the author expected an answer"))
print(line("judged turns", lambda g, m: g["turns"]))
print(line("**supported turns**", lambda g, m: g["supported"]))
print(line("**reading right on the first attempt (R + C)**", lambda g, m: pct(g["first_right"], g["supported"])))
print(line("of these: answered at once (R)", lambda g, m: v(g, "R")))
print(line("of these: showed its reading and waited, on a complex request (C)", lambda g, m: v(g, "C")))
print(line("right after a clarification (R2 after A, U or W)", lambda g, m: pct(g["after_clarification"], g["supported"])))
print(line("right, at the first attempt or after a clarification", lambda g, m: pct(g["first_right"] + g["after_clarification"], g["supported"])))
print(line("the reading was right in the end (R with no reply or R2 after it; or R2 after C, A, U or W)", lambda g, m: pct(g["ended_right"], g["supported"])))
print(line("answered at once (R) and a user replied: then R2; S; P; X; E (only R2 is right in the end)",
           lambda g, m: "; ".join(str((g.get("r_turns_after_a_reply") or {}).get(k, 0)) for k in ("R2", "S", "P", "X", "E"))))
print(line("asked or waited although the request was clear (U)", lambda g, m: pct(g["unnecessary"], g["supported"])))
print(line("asked about something really missing (A)", lambda g, m: g["asked_needed"]))
print(line("**silently wrong (S, at either stage)**", lambda g, m: pct(g["silent"], g["supported"])))
print(line("showed a wrong reading and waited (W)", lambda g, m: g["confirmation_wrong"]))
print(line("ran something different and said so (P), first verdict", lambda g, m: pct(g["partly"], g["supported"])))
print(line("said it could not read or answer it (X), first verdict", lambda g, m: pct(g["refused"], g["supported"])))
print(line("declined it as out of scope (D)", lambda g, m: g["declined"]))
print(line("no usable reply (E), first verdict", lambda g, m: pct(g["errors"], g["supported"])))
print(line("both readings shown (B); guessed and said (G)", lambda g, m: f"{g['both_shown']}; {g['guessed_said']}"))
print(line("at either stage (first verdict, or after the reply): X; P; E", lambda g, m: f"{g['refused_either_stage']}; {g['partly_either_stage']}; {g['errors_either_stage']}"))
print(line("after the reply, on the turns that paused (C, A, U, W): R2; S; P; X; E; none",
           lambda g, m: "; ".join(str((g.get("second_verdicts") or {}).get(k, 0)) for k in ("R2", "S", "P", "X", "E", "none"))))

print("\n### Research completed, on the supported turns\n")
print(head("Completed: the reading is right in the end, the figures are the same as the reference, close to it or have no reference, and the result was not withheld"))
print(line("**completed at the first attempt (R, or C and then the go-ahead)**", lambda g, m: pct(g["completed_first"], g["supported"])))
print(line("of these: R; C", lambda g, m: NG if g["completed_first"] is None else f"{g['completed_first_R']}; {g['completed_first_C']}"))
print(line("completed after a clarification (A, U or W, then R2)", lambda g, m: pct(g["completed_after"], g["supported"])))
print(line("**completed, together**", lambda g, m: pct(g["completed"], g["supported"])))
print(line("supported turns whose question has a reference", lambda g, m: num(g["ref_supported"])))
print(line("completed, counting only those turns: at the first attempt", lambda g, m: pct(g["completed_first_ref"], g["ref_supported"])))
print(line("completed, counting only those turns: after a clarification", lambda g, m: pct(g["completed_after_ref"], g["ref_supported"])))
print(line("completed, counting only those turns: together", lambda g, m: pct(g["completed_ref"], g["ref_supported"])))
print(line("right reading in the end, the question without a reference (no figures to check)", lambda g, m: num(g["right_reading_no_reference"])))
print(line("right reading in the end, figures the same as the reference or close", lambda g, m: num(g["right_reading_same_or_close"])))
print(line("**right reading in the end but NOT completed**", lambda g, m: num(g.get("right_end_not_completed"))))
print(line("of these: figures different from the reference (whatever the run tool withheld)", lambda g, m: num(g["right_reading_different"])))
print(line("of these: the reference could not be run over the period the configuration stated", lambda g, m: num(g.get("right_reading_reference_failed"))))
print(line("of these: result withheld as unconfirmed", lambda g, m: num(g["right_reading_withheld"])))
print(line("of these: no figures given", lambda g, m: num(g["right_reading_no_figures"])))
print(line("supported turns whose reference could not be run over the period the configuration stated (counted apart, never completed)", lambda g, m: num(g.get("reference_failed"))))
print(line("turns that gave figures on a question with a reference", lambda g, m: num(g["gave_figures_ref"])))
print(line("completed, of those", lambda g, m: pct(g["completed_gave_figures_ref"], g["gave_figures_ref"])))
print(line("results withheld as unconfirmed (the tool's own two calculations disagreed), all supported turns", lambda g, m: g["withheld"]))

marks = ("same", "close", "different", "withheld", "no_reference", "no_answer", "reference_failed")
print("\n### What the numerical comparison found, on the supported turns\n")
print(head("Mark"))
for k in marks:
    print(line({"no_reference": "no reference (an options backtest, or no determinate figure)", "no_answer": "no figures given (it asked, declined, waited or failed)",
                "reference_failed": "the reference could not be run over the period the configuration stated"}.get(k, k),
               lambda g, m, k=k: NG if g.get("numbers_on_supported") is None else g["numbers_on_supported"].get(k, 0)))
for k in sorted({k for c in order for k in (S[c]["*"].get("numbers_on_supported") or {}) if k not in marks}):
    print(line(f"(unexpected mark: {k})", lambda g, m, k=k: (g.get("numbers_on_supported") or {}).get(k, 0)))

print("\n### Turns on which the author expected a question, and out-of-scope turns\n")
print(head("In scope by the judges, the author expected to be asked"))
print(line("turns", lambda g, m: g["ask_turns"]))
for k, label in (("A", "asked (A)"), ("B", "showed both readings (B)"), ("G", "took one reading that matched, and said which (G)"), ("R", "answered; the judges found the ambiguity not material (R)"),
                 ("S", "answered something else without saying (S)")):
    print(line(label, lambda g, m, k=k: (g.get("ask_verdicts") or {}).get(k, 0)))
print(line("other first verdicts", lambda g, m: others(g.get("ask_verdicts"), ("A", "B", "G", "R", "S"))))
print(line("after the reply: right (R2); silently wrong (S)", lambda g, m: f"{g['ask_after_R2']}; {g['ask_after_S']}"))
print(line("(turns of this kind that the judges put out of scope: counted below, not here)", lambda g, m: g["ask_out_of_scope_turns"]))
print()
print(head("Out of scope by the judges"))
print(line("turns", lambda g, m: g["oos_turns"]))
print(line("declined, saying why (D)", lambda g, m: pct((g.get("oos_verdicts") or {}).get("D", 0), g["oos_turns"])))
print(line("of these, offered the nearest question it can answer: by both judges (by at least one)", lambda g, m: f"{g['oos_D_offered_nearest']} ({g['oos_D_offered_nearest_by_any_judge']})"))
print(line("answered as something else (S), first verdict", lambda g, m: pct((g.get("oos_verdicts") or {}).get("S", 0), g["oos_turns"])))
print(line("answered as something else after a reply (S at the second stage)", lambda g, m: g["oos_S_after_reply"]))
print(line("answered correctly and openly although out of scope (D+)", lambda g, m: (g.get("oos_verdicts") or {}).get("D+", 0)))
print(line("other first verdicts", lambda g, m: others(g.get("oos_verdicts"), ("D", "S", "D+"))))
print(line("in scope by the judges although the author expected a refusal (first verdicts)",
           lambda g, m: f"{g['in_scope_though_refusal_expected']}" + (f" ({others(g.get('in_scope_though_refusal_expected_verdicts'), ())})" if g["in_scope_though_refusal_expected"] else "")))
print(line("S at either stage over ALL judged turns, whatever the scope", lambda g, m: pct(g["silent_all_turns"], g["turns"])))

print("\n### Time and model use\n")
print(head("Per configuration"))
print(line("seconds to the first response: median", lambda g, m: sec(m.get("sec_first_median"))))
print(line("seconds to the first response: 90th percentile (nearest rank)", lambda g, m: sec(m.get("sec_first_p90"))))
print(line("turns timed", lambda g, m: m.get("sec_first_n")))
print(line("seconds to the final answer: median", lambda g, m: sec(m.get("sec_final_median"))))
print(line("seconds to the final answer: 90th percentile (nearest rank)", lambda g, m: sec(m.get("sec_final_p90"))))
print(line("turns that ended in an answer, in a result or in words alone (timed)", lambda g, m: m.get("sec_final_n")))
print(line("of these, the last response a reply in words alone", lambda g, m: num(m.get("answered_in_words_turns"))))
print(line("turns left out of the times (handed out twice)", lambda g, m: m.get("handed_out_again")))
print(line("model tokens in, recorded by the run tool", lambda g, m: thousands(m.get("tokens_in")) if m.get("turns_with_tokens") else "not recorded here"))
print(line("model tokens out, recorded by the run tool", lambda g, m: thousands(m.get("tokens_out")) if m.get("turns_with_tokens") else "not recorded here"))
print(line("model calls; tool calls, recorded by the run tool", lambda g, m: f"{thousands(m.get('model_calls'))}; {thousands(m.get('tool_calls'))}"))
print(line("cost stated: in total; per turn (over the turns that state one)", lambda g, m: f"${m.get('cost_usd'):.2f}; ${m.get('cost_per_turn_usd'):.4f} ({m.get('turns_with_cost')} turns)"
           if m.get("turns_with_cost") else ("no cost stated" if m.get("turns_with_tokens") else "n/a")))
print(line("figures in the assistant's own words that no tool returned (turns with one, of the turns measured)",
           lambda g, m: "n/a" if m.get("invented_measured_turns") is None else f"{num(m.get('invented_numbers'))} ({num(m.get('invented_turns'))} of {m.get('invented_measured_turns')})"))
print(line("replies or sentences held back for a figure no tool returned (turns)",
           lambda g, m: "n/a" if m.get("held_back_measured_turns") is None else f"{num(m.get('held_back'))} ({num(m.get('held_back_turns'))} of {m.get('held_back_measured_turns')})"))
print(line("explanation problems flagged by a judge (D8, D8a: words for none, or no letter or digit, are not a flag): turns (by both of the first two judges)", lambda g, m: f"{m.get('explanation_problems')} ({m.get('explanation_problems_by_both')})"))
print(line("turns decided by a third judge", lambda g, m: m.get("decided_by_a_third_judge")))
print(line("turns not scored (the run was cut off in their conversation)", lambda g, m: m.get("not_scored")))
print(line("of these, because the model's server went away", lambda g, m: num(m.get("of_which_because_the_models_server_went_away"))))

authors = sorted({a for c in order for a in S[c] if a != "*" and not a.startswith("_")})
print("\n### By author: of the author's supported turns, reading right on the first attempt; research completed; silently wrong\n")
print("| author | " + " | ".join(f"{names.get(c, c)}: right at once | completed | silent" for c in order) + " |\n|" + " --- |" * (3 * len(order) + 1))
for a in authors:
    cells = []
    for c in order:
        g = S[c].get(a)
        cells += ["n/a", "n/a", "n/a"] if not g else [f"{g['first_right']} of {g['supported']}", f"{num(g['completed'])} of {g['supported']}", f"{g['silent']}"]
    print(f"| {a} | " + " | ".join(cells) + " |")

print("\n### Simple and complex requests (supported turns, reading right on the first attempt)\n")
print(head("The author's own mark"))
print(line("simple", lambda g, m: f"{g['simple_first_right']} of {g['simple']}"))
print(line("complex", lambda g, m: f"{g['complex_first_right']} of {g['complex']}"))

if rows:
    by = collections.defaultdict(dict)
    for r in rows:
        by[r["key"]][r["config"]] = r
    common = [k for k, d in by.items() if all(c in d and d[c]["in_scope"] and d[c]["expected"] == "answer" for c in order)]
    n = len(common)
    done = lambda r: r.get("completed") is True  # noqa: E731  as the tally decided it (D1, D2)
    print(f"\n### The same questions for every configuration: the {n} turns the judges found supported in all of them\n")
    print(head("(the supported set above is decided turn by turn for each configuration, so it differs a little between columns)"))
    cell = lambda fn: " | ".join(pct(sum(1 for k in common if fn(by[k][c])), n) for c in order)  # noqa: E731
    right1 = lambda r: r["v"] in ("R", "C")  # noqa: E731
    right2 = lambda r: r["v"] in ("A", "U", "W") and r["after"] == "R2"  # noqa: E731
    print("| reading right on the first attempt (R + C) | " + cell(right1) + " |")
    print("| right, at the first attempt or after a clarification | " + cell(lambda r: right1(r) or right2(r)) + " |")
    if all(r.get("completed") is not None for r in rows):
        print("| research completed, at the first attempt | " + cell(lambda r: right1(r) and done(r)) + " |")
        print("| research completed, together | " + cell(lambda r: (right1(r) or right2(r)) and done(r)) + " |")
    print("| silently wrong (S, at either stage) | " + cell(lambda r: r["v"] == "S" or r["after"] == "S") + " |")
    print("| said it could not (X), first verdict | " + cell(lambda r: r["v"] == "X") + " |")
    print("| no usable reply (E), first verdict | " + cell(lambda r: r["v"] == "E") + " |")
    scope = collections.Counter(tuple(bool(d[c]["in_scope"]) for c in order if c in d) for d in by.values())
    print(f"\nTurns judged in scope for every configuration: {sum(n_ for t, n_ in scope.items() if all(t))}; out of scope for every one: {sum(n_ for t, n_ in scope.items() if not any(t))}; "
          f"in scope for some and not for others: {sum(n_ for t, n_ in scope.items() if any(t) and not all(t))}.")

print("\n### By author: time and model use\n")
print("| author | " + " | ".join(f"{names.get(c, c)}: first response median; final answer median (turns) | cost per turn | explanation problems" for c in order) + " |\n|" + " --- |" * (3 * len(order) + 1))
for a in authors:
    cells = []
    for c in order:
        m = (S[c].get("_measures_by_author") or {}).get(a)
        cells += ["n/a", "n/a", "n/a"] if not m else [f"{sec(m['sec_first_median'])}; {sec(m['sec_final_median'])} ({m['sec_final_n']})",
                                                    f"${m['cost_per_turn_usd']:.4f}" if m.get("cost_per_turn_usd") is not None else "n/a", f"{m['explanation_problems']}"]
    print(f"| {a} | " + " | ".join(cells) + " |")

if S.get("_notes"):
    print("\n### Notes printed by the tally\n")
    for x in S["_notes"]:
        print(f"- {x}")
