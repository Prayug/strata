# Two tallies written separately

`judge_tally.py` (one folder up) is the registered tally: it turns the judges' verdicts and the comparers' marks into
the figures of the report. Before any sealed turn was judged, two other agents were each asked to write a tally of
their own from the registered documents alone (`judging_rubric.md` with its amendments, the judges' and the reference
instructions) and a list of figure names (`OUTPUT_SPEC.md`), without sight of `judge_tally.py` or of each other:

- `w1_tally.py`, with the choices its author took where the rubric's words leave one: `w1_NOTES.md`
- `w2_tally.py`, likewise: `w2_NOTES.md`

A third agent wrote a generator of made-up runs (`make_fixture.py`, described in `FIXTURES.md`; `count_cases.py` counts
the cases a fixture contains), large enough to hold every combination of verdicts, replies, marks and measures the
rubric names. The three programs were compared figure by figure on two such fixtures (about 5,900 figures each) and on
two small practice runs on already-seen questions. Where they differed, either the registered tally was wrong (it was
corrected: the list is in the report) or the rubric's words left a choice, which each program's notes record.

`../tally_crosscheck.py` repeats that comparison on any run. It first reads the run root again by itself and rebuilds,
by the registered rule, every row and every key of the registered tally's summary (explanation problems from the judges'
own files by D8 and D8a; the turns whose reference failed from collect_compare.json and reference.json, D2): any row
field or summary key that differs, or that it does not know, makes it exit 1. Then it runs both programs here, compares
every figure of their list with the registered tally's, and accepts a difference only when it is exactly what the
documented choices give, worked out again from the rows it rebuilt. It is run on the sealed run after the registered
tally has printed, and the report's tables are used only when it exits 0.

The two programs are kept as their authors left them; they are not maintained with the registered tally. They were
written before the decisions taken after the second review, so on three points they count differently from the
registered tally, and the cross-check lists each as a documented choice checked from both sides:

- D1: R followed by S, P, X or E after a reply is not right in the end for the registered tally; both programs read
  every first verdict R as a right reading (completed figures, right readings with different numbers).
- D2: a reference that could not be run over the period the configuration stated (a comparer's no_reference that
  compare-collect verified; `reference_failed` in the registered rows) is not completed and stays among the turns with
  a reference; both programs count the comparer's no_reference as completing, w1 keeps the turn among the turns with a
  reference, w2 takes it out of them. Neither reads `collect_compare.json`.
- D8 and D8a: words for "none", or a field with no letter and no digit ("-", "."), in a judge's explanation field are not
  a flag for the registered tally; both programs count any non-empty field (a documented choice, accepted only when the
  turns that differ are exactly the turns whose non-empty fields are all of that kind).

Figures the registered tally added after the second review (reference_failed, right_reading_reference_failed, the
measures by author ...) are not compared with the two programs, which do not give them; the cross-check's first step
rebuilds them from the root. On a summary made with --without-numbers the figures that depend on the numbers are left
out of the comparison. `make_fixture.py` writes fixtures in the form the tools write after the second review, with the
cases of the third (FIXTURES.md); the earlier fixtures F1, F2, F1x are in the old form.
