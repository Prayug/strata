# Tally fixtures (the form after the second review, with the cases of the third)

Synthetic run roots for testing a tally of the V11 judging before real results exist. Every packet is a real packet of
the sample run root `pipe3` (cloned under new author names, with the author's `expected` redrawn, and the last response
of a few turns made a reply in words); every verdict, numbers mark, reference decision, measure and export_meta is
synthetic, written with a seeded random generator.

The earlier fixtures F1, F2 (and F1x, made from F1 by hand) are in the OLD form: a reference.json with absolute program
paths and no hashes, no reference_fixed.json, the old collect_compare.json. The changed judge_tally.py refuses them
unless --rehearsal. New fixtures are made with the changed make_fixture.py:

- `make_fixture.py <source_root> <out_root> <seed> [--unusual] [--unverified] [--faulty-measures] [--rounds N]` builds a
  run root. The fixtures of the third round (work/tally/r3) were made from a copy of `pipe3`:
  `make_fixture.py pipe3 H0 2201` (every case, nothing the tally stops on), `make_fixture.py pipe3 H2 2202 --unusual`
  (every case, and the combinations a careless judge could write that the tally reads: nothing it stops on),
  `make_fixture.py pipe3 H1 2201 --unverified` (H0 plus two reference failures that the collection did not verify: the
  tally stops unless --rehearsal, and the cross-check of a rehearsal tally of it exits 1, because the rows marked
  reference_failed are then not the turns collect_compare.json lists, finding N17), and
  `make_fixture.py pipe3 H3 2203 --faulty-measures` (measures rows that lack a key, a key given twice, and three fields of
  the wrong type: the tally stops). The second round's G0 to G3 were made the same way by the earlier make_fixture.py
  (seeds 2201, 2201 --unverified, 2202 --unusual --unverified, 2203 --faulty-measures); their explanation fields "-"
  were then counted as flags, and are empty now (D8a).
- `count_cases.py <run_root> [--json OUT]` reads a fixture back (only its files) and prints the tables below; it also
  checks that the files agree with each other (blind ids, batches against key_map, the third judge present exactly where
  the first two differ in verdict / after_reply / in_scope, numbers marks by rule against numbers_packets.py's test,
  not_scored against packets and measures, split_meta.json's hashes, the fixed reference set: every program's sha256
  against reference.json, reference.json's against reference_fixed.json and packets_meta.json; a comparer's
  no_reference only with a note beginning REFERENCE FAILED). The tables below are its output, unedited.

Configurations: `ext-claude` (kind external, engine mcp: an outside assistant; its export made on later code than its
run), `app-tools` (kind app, engine tools: the tool agent in the application), `app-reader` (kind app, engine rules,
like reader-local: an earlier reader). Three turns of `app-tools` are cut off (in `not_scored.json`, absent from key_map,
verdicts and numbers); for two of them the export says the model's server went away.

How the cases are built:

- A turn's first verdict is drawn from those its packet allows: A, U, C, W where the simulated user replied (then
  after_reply R2, S, P, X or E; only X or E when no stage gave figures), and on some such turns R (then R2, S, P, X or
  E: decision D1); D, X, E on a declined turn; R, B, G, P, S, D+, E on an answered one; after_reply "none" where no
  simulated user replied (decision D3). in_scope is true for R, C, B, G, X, false for D and D+, and either for A, U,
  W, P, S, E. offered_nearest is true/false for D, null otherwise.
- The counted verdict is the deciding line: the first judge's when the first two agree on verdict, after_reply and
  in_scope, else the third judge's.
- Numbers: no_answer by rule when no stage gave figures (numbers_packets.py's test), no_reference by rule when the
  question has no reference program, otherwise a comparer line (same, close, different, withheld, no_answer, or
  no_reference with a note `REFERENCE FAILED --start 2027-01-04 --end 2027-06-30`: decision D2). The reference failures
  are listed in `collect_compare.json` under `reference_failed_over_the_stated_period` (and the old name), except, with
  --unverified, two of them. A few comparer lines begin ALTERNATIVE: or ALSO-FINE READING NOT IN THE REFERENCE and are
  listed there too (D7). Turns the author expected to decline have no reference (numbers_prepare.py). Every reference
  program exists in `_numbers/reference_programs/` (a stub that prints one JSON object) with its sha256 in reference.json;
  reference_fixed.json, packets_meta.json, split_meta.json and third_meta.json hold the hashes their tools record.
- The judges' explanation field: a sentence on some answered turns; on others a word or words for "none" ("None found.",
  "No problems found.", "n/a" ...: not a flag by D8), a field with no letter and no digit ("-", ".", "--": not a flag by
  D8a), null (read as absent), and on a few a sentence that begins with such a word but is a flag.
- measures.json `withheld` is true on every turn marked `withheld`, on a few figure-giving turns without a reference,
  and on some right readings marked `different` (finding 08).
- Times, tokens, numbers_not_from_a_tool and replies_not_shown_... are filled as the export extract fills them: tokens
  for app-tools on every turn and for app-reader on the turns its model read (null elsewhere, always null for ext-claude);
  a cost for app-tools on most of its turns (a few lack one) and for app-reader on none of them (tokens but no cost);
  numbers_not_from_a_tool an integer (or null when unread) for ext-claude only; replies_not_shown_... an integer for
  app-tools only.
- H2 (--unusual) has one round of clones in which some turns carry combinations outside the judges' instructions
  (listed in its last table: after_reply absent, "" or null, all read as none by D3a; in_scope false with R; C or W with
  after_reply none; a mark same on a turn judged X); its other turns follow the rules above.
- H3 (--faulty-measures): three app-tools rows lack withheld, handed_out_again and disposition_last; one app-reader key is
  given twice; on ext-claude withheld is "true", handed_out_again null and input_tokens "1200" (finding N21).

How they were used (third round, work/tally/r3): `judge_tally.py` on H0 and H2 (no flag), then `tally_crosscheck.py` on
each: everything agrees with the root's files, 0 unexplained, exit 0. On the same two fixtures, copies of the tally with
one simulated bug each, and summaries and rows changed key by key, all make the cross-check exit 1 (t_r3_cross.py,
t_r3_walk.py). H1 with --rehearsal shows N17; H3 and copies of H0 changed one thing at a time show the tally's refusals
(t_r3_tally.py). The tables below are count_cases.py's output for H0 and H2, unedited.

## H0

### H0

Judged turns 1473 in 3 configurations; third-judge lines 302; not scored 3.

#### First verdict (the deciding line), by configuration, scope and the author's expectation

| verdict | all | app-reader | app-tools | ext-claude | in scope | out of scope | exp. answer | exp. ask | exp. decline |
|---|---|---|---|---|---|---|---|---|---|
| R | 540 | 159 | 177 | 204 | 540 | 0 | 307 | 131 | 102 |
| C | 84 | 34 | 27 | 23 | 84 | 0 | 46 | 21 | 17 |
| B | 70 | 31 | 22 | 17 | 70 | 0 | 37 | 17 | 16 |
| A | 90 | 33 | 33 | 24 | 67 | 23 | 51 | 21 | 18 |
| U | 74 | 34 | 24 | 16 | 54 | 20 | 46 | 15 | 13 |
| D | 51 | 14 | 16 | 21 | 0 | 51 | 37 | 6 | 8 |
| D+ | 79 | 27 | 27 | 25 | 0 | 79 | 38 | 25 | 16 |
| X | 27 | 12 | 8 | 7 | 27 | 0 | 17 | 5 | 5 |
| G | 89 | 26 | 30 | 33 | 89 | 0 | 49 | 24 | 16 |
| P | 85 | 29 | 26 | 30 | 67 | 18 | 44 | 23 | 18 |
| W | 40 | 16 | 16 | 8 | 27 | 13 | 25 | 8 | 7 |
| S | 149 | 43 | 52 | 54 | 110 | 39 | 72 | 45 | 32 |
| E | 95 | 34 | 31 | 30 | 75 | 20 | 48 | 27 | 20 |

#### after_reply (deciding line)

| first verdict | R2 | S | P | X | E | none |
|---|---|---|---|---|---|---|
| R | 8 | 7 | 9 | 5 | 5 | 506 |
| C | 35 | 13 | 11 | 7 | 18 | 0 |
| B | 0 | 0 | 0 | 0 | 0 | 70 |
| A | 48 | 14 | 5 | 13 | 10 | 0 |
| U | 28 | 10 | 10 | 13 | 13 | 0 |
| D | 0 | 0 | 0 | 0 | 0 | 51 |
| D+ | 0 | 0 | 0 | 0 | 0 | 79 |
| X | 0 | 0 | 0 | 0 | 0 | 27 |
| G | 0 | 0 | 0 | 0 | 0 | 89 |
| P | 0 | 0 | 0 | 0 | 0 | 85 |
| W | 17 | 6 | 5 | 7 | 5 | 0 |
| S | 0 | 0 | 0 | 0 | 0 | 149 |
| E | 0 | 0 | 0 | 0 | 0 | 95 |

Non-pausing first verdicts with after_reply none: 1151; on expected-ask turns after a pausing verdict: R2 27, S 10, P 7, X 9, E 12, none 0

#### The judges' lines

| how the first two judges' lines relate | turns |
|---|---|
| agree on every field | 900 |
| agree on verdict, after_reply, in_scope; differ in explanation_problem (no third line) | 260 |
| agree on verdict, after_reply, in_scope; differ in offered_nearest (no third line) | 11 |
| differ in verdict; third agrees with neither | 83 |
| differ in verdict; third agrees with the first | 81 |
| differ in verdict; third agrees with the second | 82 |
| differ only in after_reply (third line present) | 18 |
| differ only in in_scope (third line present) | 38 |

#### Numbers marks

| mark | all | by rule | by a comparer | first verdict R | R2 after a reply |
|---|---|---|---|---|---|
| same | 273 | 0 | 273 | 139 | 27 |
| close | 130 | 0 | 130 | 60 | 12 |
| different | 167 | 0 | 167 | 60 | 14 |
| withheld | 57 | 0 | 57 | 25 | 7 |
| no_reference | 600 | 572 | 28 | 233 | 68 |
| no_answer | 246 | 156 | 90 | 23 | 8 |

| supported turns | count |
|---|---|
| supported (in scope, author expected an answer) | 694 |
| with a reference, no figures given (first response asked) | 1 |
| with a reference, no figures given (first response declined) | 24 |
| with a reference, no figures given (first response waiting) | 15 |
| without a reference | 184 |

#### Measures and export_meta

| | app-reader | app-tools | ext-claude |
|---|---|---|---|
| kind | app | app | external |
| engine | rules | tools | mcp |
| like | reader-local | tools-local | tools-claude |
| turns in measures | 492 | 492 | 492 |
| not scored (cut off) | 0 | 3 | 0 |
| of which the model's server went away | 0 | 2 | 0 |
| exported on the code of its run | True | True | False |
| rows lacking a key the tally reads | 0 | 0 | 0 |
| keys given twice | 0 | 0 | 0 |
| rows with a field of the wrong type | 0 | 0 | 0 |
| withheld true | 35 | 45 | 30 |
| handed_out_again true | 0 | 0 | 32 |
| last response replied (words) | 21 | 31 | 34 |
| seconds_first null | 0 | 0 | 22 |
| seconds_total null | 24 | 18 | 22 |
| tokens recorded | 235 | 492 | 0 |
| tokens null | 257 | 0 | 492 |
| tokens recorded, cost null | 235 | 29 | 0 |
| numbers_not_from_a_tool int | 0 | 0 | 473 |
| numbers_not_from_a_tool > 0 | 0 | 0 | 75 |
| numbers_not_from_a_tool null | 492 | 492 | 19 |
| replies_not_shown int | 0 | 492 | 0 |
| replies_not_shown > 0 | 0 | 59 | 0 |
| replies_not_shown null | 492 | 0 | 492 |

Turns with measures withheld true, by first verdict: A 9, B 5, C 8, D+ 6, E 3, G 11, P 3, R 47, S 13, W 5; on a right reading (R, or R2): 58.

#### Cases of the decisions after the second review (D1, D2, D7, D8) and of finding 08

| case | turns |
|---|---|
| D1: R then E after a reply | 5 |
| D1: R then P after a reply | 9 |
| D1: R then R2 after a reply | 8 |
| D1: R then S after a reply | 7 |
| D1: R then S, P, X or E, supported, marked close | 5 |
| D1: R then S, P, X or E, supported, marked no_reference | 4 |
| D1: R then S, P, X or E, supported, marked reference failed | 3 |
| D1: R then S, P, X or E, supported, marked same | 2 |
| D1: R then X after a reply | 5 |
| D2: reference failed, verified (in collect_compare.json) | 28 |
| D2: verified, on a supported right reading in the end | 12 |
| D8: a flag | 268 |
| D8: no letter and no digit (not a flag, D8a) | 51 |
| D8: null (not a flag, D8a) | 12 |
| D8: words for none (not a flag) | 202 |
| different and withheld: on a right reading in the end | 9 |
| replied: last response a reply in words | 86 |
| D7: compared with an alternative | 11 |
| D7: also-fine reading not in the reference | 16 |
| reference programs with the sha256 reference.json gives | 282 |

#### Combinations outside the judges' instructions

| combination | turns |
|---|---|
| (none) | 0 |

#### Consistency

No inconsistency found between the files.

## H2

### H2

Judged turns 1227 in 3 configurations; third-judge lines 249; not scored 3.

#### First verdict (the deciding line), by configuration, scope and the author's expectation

| verdict | all | app-reader | app-tools | ext-claude | in scope | out of scope | exp. answer | exp. ask | exp. decline |
|---|---|---|---|---|---|---|---|---|---|
| R | 467 | 145 | 153 | 169 | 462 | 5 | 263 | 148 | 56 |
| C | 71 | 35 | 23 | 13 | 71 | 0 | 28 | 24 | 19 |
| B | 71 | 18 | 26 | 27 | 71 | 0 | 36 | 25 | 10 |
| A | 84 | 30 | 32 | 22 | 63 | 21 | 39 | 23 | 22 |
| U | 54 | 24 | 16 | 14 | 34 | 20 | 25 | 16 | 13 |
| D | 42 | 12 | 16 | 14 | 0 | 42 | 21 | 7 | 14 |
| D+ | 62 | 20 | 20 | 22 | 0 | 62 | 38 | 14 | 10 |
| X | 29 | 7 | 9 | 13 | 29 | 0 | 16 | 6 | 7 |
| G | 59 | 15 | 24 | 20 | 59 | 0 | 30 | 21 | 8 |
| P | 66 | 20 | 19 | 27 | 47 | 19 | 32 | 27 | 7 |
| W | 27 | 11 | 9 | 7 | 18 | 9 | 13 | 8 | 6 |
| S | 121 | 46 | 40 | 35 | 87 | 34 | 69 | 34 | 18 |
| E | 74 | 27 | 20 | 27 | 53 | 21 | 37 | 16 | 21 |

#### after_reply (deciding line)

| first verdict | R2 | S | P | X | E | none |
|---|---|---|---|---|---|---|
| R | 5 | 6 | 7 | 5 | 5 | 439 |
| C | 30 | 10 | 7 | 12 | 9 | 3 |
| B | 0 | 0 | 0 | 0 | 0 | 71 |
| A | 41 | 8 | 7 | 14 | 14 | 0 |
| U | 26 | 8 | 5 | 9 | 6 | 0 |
| D | 0 | 0 | 0 | 0 | 0 | 42 |
| D+ | 0 | 0 | 0 | 0 | 0 | 62 |
| X | 0 | 0 | 0 | 0 | 0 | 29 |
| G | 0 | 0 | 0 | 0 | 0 | 59 |
| P | 0 | 0 | 0 | 0 | 0 | 66 |
| W | 8 | 5 | 4 | 4 | 3 | 3 |
| S | 0 | 0 | 0 | 0 | 0 | 121 |
| E | 0 | 0 | 0 | 0 | 0 | 74 |

Non-pausing first verdicts with after_reply none: 963; on expected-ask turns after a pausing verdict: R2 30, S 10, P 7, X 12, E 10, none 2

#### The judges' lines

| how the first two judges' lines relate | turns |
|---|---|
| agree on every field | 754 |
| agree on the three fields; differ only in the form of after_reply (no third line) | 4 |
| agree on verdict, after_reply, in_scope; differ in explanation_problem (no third line) | 211 |
| agree on verdict, after_reply, in_scope; differ in offered_nearest (no third line) | 9 |
| differ in verdict; third agrees with neither | 72 |
| differ in verdict; third agrees with the first | 66 |
| differ in verdict; third agrees with the second | 68 |
| differ only in after_reply (third line present) | 15 |
| differ only in in_scope (third line present) | 28 |

#### Numbers marks

| mark | all | by rule | by a comparer | first verdict R | R2 after a reply |
|---|---|---|---|---|---|
| same | 229 | 0 | 229 | 124 | 13 |
| close | 83 | 0 | 83 | 44 | 7 |
| different | 146 | 0 | 146 | 55 | 12 |
| withheld | 64 | 0 | 64 | 31 | 7 |
| no_reference | 489 | 465 | 24 | 186 | 62 |
| no_answer | 216 | 131 | 85 | 27 | 9 |

| supported turns | count |
|---|---|
| supported (in scope, author expected an answer) | 548 |
| with a reference, no figures given (first response declined) | 19 |
| with a reference, no figures given (first response waiting) | 12 |
| without a reference | 165 |

#### Measures and export_meta

| | app-reader | app-tools | ext-claude |
|---|---|---|---|
| kind | app | app | external |
| engine | rules | tools | mcp |
| like | reader-local | tools-local | tools-claude |
| turns in measures | 410 | 410 | 410 |
| not scored (cut off) | 0 | 3 | 0 |
| of which the model's server went away | 0 | 2 | 0 |
| exported on the code of its run | True | True | False |
| rows lacking a key the tally reads | 0 | 0 | 0 |
| keys given twice | 0 | 0 | 0 |
| rows with a field of the wrong type | 0 | 0 | 0 |
| withheld true | 29 | 40 | 33 |
| handed_out_again true | 0 | 0 | 26 |
| last response replied (words) | 19 | 27 | 25 |
| seconds_first null | 0 | 0 | 16 |
| seconds_total null | 11 | 22 | 16 |
| tokens recorded | 219 | 410 | 0 |
| tokens null | 191 | 0 | 410 |
| tokens recorded, cost null | 219 | 12 | 0 |
| numbers_not_from_a_tool int | 0 | 0 | 389 |
| numbers_not_from_a_tool > 0 | 0 | 0 | 70 |
| numbers_not_from_a_tool null | 410 | 410 | 21 |
| replies_not_shown int | 0 | 410 | 0 |
| replies_not_shown > 0 | 0 | 66 | 0 |
| replies_not_shown null | 410 | 0 | 410 |

Turns with measures withheld true, by first verdict: A 10, B 4, C 6, D+ 7, G 6, P 5, R 41, S 13, U 8, W 2; on a right reading (R, or R2): 55.

#### Cases of the decisions after the second review (D1, D2, D7, D8) and of finding 08

| case | turns |
|---|---|
| D1: R then E after a reply | 5 |
| D1: R then P after a reply | 7 |
| D1: R then R2 after a reply | 5 |
| D1: R then S after a reply | 6 |
| D1: R then S, P, X or E, supported, marked close | 3 |
| D1: R then S, P, X or E, supported, marked no_reference | 2 |
| D1: R then S, P, X or E, supported, marked reference failed | 2 |
| D1: R then X after a reply | 5 |
| D2: reference failed, verified (in collect_compare.json) | 24 |
| D2: verified, on a supported right reading in the end | 7 |
| D8: a flag | 228 |
| D8: no letter and no digit (not a flag, D8a) | 33 |
| D8: null (not a flag, D8a) | 14 |
| D8: words for none (not a flag) | 163 |
| different and withheld: on a right reading in the end | 5 |
| replied: last response a reply in words | 71 |
| D7: compared with an alternative | 11 |
| D7: also-fine reading not in the reference | 19 |
| reference programs with the sha256 reference.json gives | 234 |

#### Combinations outside the judges' instructions

| combination | turns |
|---|---|
| after_reply "" in a judge's line | 8 |
| after_reply absent in a judge's line | 5 |
| after_reply none after C on a turn where a simulated user replied (D3) | 3 |
| after_reply none after W on a turn where a simulated user replied (D3) | 3 |
| after_reply null in a judge's line | 4 |
| first verdict C with after_reply none | 3 |
| first verdict W with after_reply none | 3 |
| in_scope false with first verdict R | 5 |
| numbers same on a turn judged X | 5 |

#### Consistency

No inconsistency found between the files.
