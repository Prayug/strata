## What the evaluation found

The sealed set is 222 turns written by six independent authors: 161 that the product supports and the author wanted
answered, 29 where the author expected to be asked something first, and 32 that are out of scope. Four arrangements
answered all 222 on the same code and the same stored history. Two judges who never saw each other's work gave every
turn a verdict, a third decided the 56 of 888 on which they differed, and the figures were compared with a reference
calculation written from the author's intent by agents who never saw Strata's code. The tally was printed once, after
every verdict was in (the cross-check ran it a second time and got the same files); a second and a third tally, written separately, were compared with it on 2,466 figures: 2,400 are
equal, and the other 66 differ exactly as documented choices of definition give. None is unexplained. The judges were
not told which arrangement had replied, but by the form of a reply they could tell three groups apart (the outside
assistant `tools-claude`, the application's agent that writes plans `tools-local`, and the two older paths, which
cannot be told from each other), and some of the application's messages name the kind of model in use.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:173-176 (a judge can tell three groups apart by form; told to judge the turn, not the arrangement); docs/v11_evidence/eval/judging_rubric.md:19-20 (judges not told which configuration); docs/v11_evidence/eval/scoring_log.md:1019-1020 (222 turns: 161, 29, 32); docs/v11_evidence/eval/scoring_log.md:956-957, 979-981, 996-999 (888 turns judged twice, 56 decided by a third judge); docs/v11_evidence/results/tables.md:109 (third judge 21 + 16 + 3 + 16 = 56, a sum); docs/v11_evidence/eval/scoring_log.md:815-818 (one code hash for all four exports); docs/v11_evidence/eval/scoring_log.md:994-1008 and docs/v11_evidence/results/crosscheck.out:4-9 (tally once at 23:10; 2,466 compared, 2,400 equal, 66 by documented choices, 0 unexplained) -->

| of the 161 supported turns | `rules` | `reader-local` | `tools-local` | `tools-claude` |
| --- | --- | --- | --- | --- |
| what reads the message | V10's rules | V10's reader, granite3.3:8b | the new tools, qwen3:8b | the new tools over MCP, Claude Opus 5.5 |
| **read correctly at the first attempt** | 19 (11.8%) | 23 (14.3%) | 10 (6.2%) | **145 (90.1%)** |
| read correctly in the end (at once with no reply needed, or after a reply) | 33 (20.5%) | 33 (20.5%) | 20 (12.4%) | 146 (90.7%) |
| **research completed** (the reading right in the end; the answer held figures, and they were the same as the reference's or close to them, or there was no reference to compare them with; nothing withheld) | 26 (16.1%) | 27 (16.8%) | 16 (9.9%) | **138 (85.7%)** |
| **answered a different question without saying so** | 33 (20.5%) | 31 (19.3%) | 14 (8.7%) | **0** |
| showed a wrong reading and waited for a go-ahead | 60 | 60 | 45 | 1 |
| asked or waited although the request was clear | 20 (12.4%) | 19 (11.8%) | 30 (18.6%) | 0 |
| ran something different from what was asked, and said so (first verdict) | 1 (0.6%) | 2 (1.2%) | 3 (1.9%) | 6 (3.7%) |
| said it could not read or answer it (first verdict) | 46 (28.6%) | 40 (24.8%) | 22 (13.7%) | 8 (5.0%) |
| no usable reply (first verdict) | 2 (1.2%) | 2 (1.2%) | 43 (26.7%) | 0 |
| the same three at either stage (first verdict, or after a reply): could not read or answer; different and said so; no usable reply | 95; 2; 2 | 94; 2; 3 | 57; 4; 56 | 8; 7; 0 |
| seconds to the first response, median (over every turn timed, not only the supported ones: 222, and 202 for `tools-claude`) | 0.1 | 4.0 | 46.1 | 17.9 |
<!-- sources: docs/v11_evidence/results/tables.md:9, 14, 16, 18, 19, 20, 21, 23, 25, 35, 94 (every figure of this table; its columns are in another order: reader-local, rules, tools-claude, tools-local); docs/v11_evidence/eval/scoring_log.md:1022-1039; models granite3.3:8b and qwen3:8b: docs/v11_evidence/eval/scoring_log.md:826-827; `tools-claude` ran Claude Opus 5.5: docs/v11_evidence/eval/heldout_seal.json:143-148, 175 and docs/v11_evidence/results/after_tally/tools_claude_tokens.md (all 797 replies from claude-opus-5-5) -->

`tools-hosted`, a hosted model inside the application, was not run: no provider key is configured and no paid call was
authorised. It is blocked, and nothing stands in for it.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:1041 -->

Three things follow, and one does not.

- **On these 222 turns, a capable model with Strata's tools read and completed far more than the parser.** Claude,
  through the bridge described below, read nine of ten supported requests correctly at once and completed the research
  on 138 of 161. The judges found no turn of the 222 on which it answered another question silently. 12 of its 16
  misses are one author's requests with one cause, a limit of the stored option data (set out below). It was slower
  than both older paths: a median of 17.9 seconds to the first response, against 0.1 and 4.0.
- **The rules are where V10 measured them.** V10's held-out result, measured on the application as installed (its
  rules, no language model), was 10.9% read correctly at the first attempt and 23.4% silently wrong; on this new set
  the same rules, with V11's repairs of defects that V10's audit found or its report left open, give 11.8% and 20.5%. The local model as reader, for which V10 has no such figure, gives 14.3% and
  19.3%. The questions differ, so only the order of size is comparable, and it is the same.
- **The toolkit does not make a small local model capable.** qwen3:8b with the same tools read 6.2% correctly at once,
  fewer than the rules, and gave no usable reply on 26.7% of supported turns. What the toolkit did for it is narrower:
  where it went wrong it mostly did so in the open. It showed a wrong reading and waited on 45 supported turns and
  gave no usable reply on 43, and answered a different question silently on 14 (8.7%), less than half as often as the
  old paths. That is a safer failure, not a working product.
- **This is not evidence about a hosted model inside the application.** `tools-claude` ran through the bridge described
  under "How it was evaluated": Claude Opus 5.5 as agents of the desktop app on the user's plan, speaking to the real
  MCP server through the run tool. The registered plan was to connect Claude from the Claude Code command line. That
  command line is not signed in on this machine, so the native client was not used, and the in-application hosted
  agent was not run at all. Each of the bridge's agents served several conversations, so a fact learned in one could
  be used in another; a client holding one conversation would not have it.
<!-- sources: docs/v11_evidence/results/tables.md:9, 18, 35, 23, 88, 94 (90.1%, 138 of 161, 0 silent over all 222, 6.2%, 26.7%, 8.7%, 11.8%, 20.5%, 14.3%, 19.3%, 17.9, 0.1 and 4.0 seconds); docs/v11_evidence/eval/scoring_log.md:1219-1220 (12 of the 16 are Emery's, one cause); docs/v11_evidence/eval/judging_rubric.md:37 (registered: from the Claude Code command line); docs/v11_evidence/eval/scoring_log.md:1302-1304 (agents served several conversations); docs/V10_REPORT.md:12, 14 (10.9%, 23.4%), 80 (measured on the built-in readers, no language model); half of 20.5% and of 19.3% is above 8.7% (own comparison); docs/v11_evidence/eval/judging_rubric.md:142-149 (how `tools-claude` was connected, registered before any run: the command line not signed in, Claude as a separate agent of the desktop session on the user's plan, the real server reached through the run tool); docs/v11_evidence/results/tables.md:19, 23 (`tools-local`: W 45, E 43) -->

### Reading and completing

Counts are of the 161 supported turns. "At the first attempt" is R (answered, and what was computed matches the intent,
or a reading the author listed as also fine, on every material point) plus C (a complex request: showed a right reading and waited, as the application's own setting
has it do). A turn that paused gets a second verdict after the simulated user's reply.
<!-- sources: docs/v11_evidence/eval/judging_rubric.md:59-60 (R, C) -->

| | `rules` | `reader-local` | `tools-local` | `tools-claude` |
| --- | --- | --- | --- | --- |
| right at the first attempt: answered at once (R); showed a right reading and waited (C) | 14; 5 | 18; 5 | 5; 5 | 145; 0 |
| right after a clarification | 16 (9.9%) | 12 (7.5%) | 10 (6.2%) | 1 (0.6%) |
| after the reply, on the turns that paused: right; silently wrong; could not; no usable reply | 19; 17; 49; 0 | 15; 14; 54; 1 | 15; 6; 35; 13 (1 partly, said so; 10 got no second response) | 1; 0; 0; 0 (1 partly, said so) |
| completed at the first attempt; after a clarification | 16; 10 | 19; 8 | 10; 6 | 138; 0 |
| completed, of the 78 supported turns whose question has a reference | 18 (23.1%) | 16 (20.5%) | 11 (14.1%) | 74 (94.9%) |
| simple requests read correctly at once (of 53); complex (of 108) | 9; 10 | 9; 14 | 4; 6 | 53; 92 |
<!-- sources: docs/v11_evidence/results/tables.md:10-12, 26, 32, 34, 36, 39, 128-129 -->

By author, of each author's supported turns read correctly at once: `tools-claude` 26 of 26 (Avery), 27 of 28 (Blake),
28 of 29 (Devon), 14 of 26 (Emery), 27 of 27 (Harper), 23 of 25 (Quinn). `rules`: 8, 2, 0, 0, 4, 5. `reader-local`: 8, 3,
1, 0, 4, 7. `tools-local`: 2, 2, 2, 0, 3, 1. Emery's column is the one that stands out for Claude, and it has one cause,
set out below.
<!-- sources: docs/v11_evidence/results/tables.md:117-122 -->

### Requests the product does not support, and requests that needed a question

| the 32 out-of-scope turns | `rules` | `reader-local` | `tools-local` | `tools-claude` |
| --- | --- | --- | --- | --- |
| declined, saying why | 27 (84.4%) | 23 (71.9%) | 2 (6.2%) | 29 (90.6%) |
| of these, offered the nearest question it can answer (by both judges, or by the third where it decided) | 15 | 11 | 1 | 26 |
| answered as something else without saying so | 0 | 5 | 3, and 1 more after a reply | 0 |
| answered correctly and said it was outside the brief (counted neither way) | 0 | 0 | 0 | 3 |
| other | 3 wrong readings shown, 1 could not, 1 no reply | 2 wrong readings shown, 1 could not, 1 no reply | 11 wrong readings shown, 9 unneeded questions, 6 no reply, 1 question | none |
<!-- sources: docs/v11_evidence/results/tables.md:80-86 -->

| the 29 turns where the author expected a question | `rules` | `reader-local` | `tools-local` | `tools-claude` |
| --- | --- | --- | --- | --- |
| asked | 7 | 4 | 5 | 19 |
| took one reading that matched and said which | 0 | 0 | 0 | 6 |
| showed both readings | 1 | 1 | 0 | 0 |
| answered something else without saying so, at once; after the reply | 1; 5 | 2; 4 | 0; 1 | 0; 0 |
| other first verdicts | 15 wrong readings shown, 4 could not, 1 unneeded question | 16 wrong readings shown, 5 could not, 1 unneeded question | 17 wrong readings shown, 4 no reply, 2 unneeded questions, 1 right reading shown | 2 ran something different and said so, 2 could not |
| right after the reply | 7 | 5 | 5 | 18 |
<!-- sources: docs/v11_evidence/results/tables.md:68-75 -->

Over all 222 turns, whatever their kind, a different question was answered silently on 39 turns by `rules` (17.6%), 42
by `reader-local` (18.9%), 19 by `tools-local` (8.6%) and none by `tools-claude`.
<!-- sources: docs/v11_evidence/results/tables.md:88 -->

### The figures

78 of the 161 supported turns ask something with one determinate answer from the price files. For those, two
calculators that never saw Strata's code each wrote a program from the author's intent, and a turn's figures were
compared with the result. Options backtests have no such reference (they cannot be recalculated from price bars
alone), so for them "completed" rests on the reading, on the answer holding figures at all, and on Strata's own
checks.
<!-- sources: docs/v11_evidence/results/tables.md:36, 60 (78 with a reference; "no reference (an options backtest, or no determinate figure)"); docs/v11_evidence/eval/scoring_log.md:1140-1141 (the two plan calculators); docs/v11_evidence/eval/judging_rubric.md:21 (reference calculators never see a reply and may not use Strata's code) -->

| of the 161 supported turns | `rules` | `reader-local` | `tools-local` | `tools-claude` |
| --- | --- | --- | --- | --- |
| figures the same as the reference | 20 | 20 | 12 | 71 |
| close to it | 3 | 1 | 2 | 3 |
| different | 8 | 7 | 10 | 4 |
| no reference for the question | 47 | 50 | 25 | 75 |
| no figures given (it asked, declined, waited or failed) | 83 | 83 | 112 | 8 |
| gave figures on a question with a reference | 31 | 28 | 24 | 78 |
| of those, completed | 18 (58.1%) | 16 (57.1%) | 11 (45.8%) | 74 (94.9%) |
<!-- sources: docs/v11_evidence/results/tables.md:48-49, 56-61 -->

On the older paths and the local model a different figure nearly always belongs to a wrong reading. On a supported
turn whose reading the judges found right, figures differed from the reference on five questions: once each for `rules`
and `reader-local` (the same question) and four times for `tools-claude`. Each was examined after the tally by one
agent and attacked by a second; none of the findings was overturned, and **none is an error in Strata's own
calculation of a plan**. In every case both sides select from the same prices. On four the whole difference is a few
named sessions (21 at most); on the fifth (`avery/av-21#5`) the sessions are the same and the difference is which test
of chance is reported. (Two further `tools-claude` turns are marked different on turns where the author expected a
question, `blake/bk-10#1` and `harper/hp-15#1`: by the comparer's notes the assistant answered for SPY, the
reference's main figure is for QQQ, and the reference's alternative for SPY equals the assistant's figures.)
<!-- sources: docs/v11_evidence/results/tables.md:43 (1, 1, 4; supported turns); docs/v11_evidence/eval/scoring_log.md:1140-1142, 1161-1163 (the two further turns); docs/v11_evidence/results/after_tally/number_differences.json (cases: emery_em-21_t2, emery_em-21_t6 (21 sessions), avery_av-21_t5 (no session selected differently), quinn_qn-08_t1, harper_hp-21_t3) -->

- **Monday holidays** (`emery/em-21`, two turns, `tools-claude`). "How often did the following Monday finish below
  Friday's close": the plan takes Mondays, so a Friday before a Monday holiday is left out; the reference counts the
  Tuesday. 4 Fridays in one question (81 against 85 sessions), 21 in the other (95 of 223 against 110 of 244). The
  reply said which was used both times, and the author's notes for the first question of that conversation accept
  this convention "if stated". The comparers marked the figures different.
- **Where "from 2022" applies** (`harper/hp-21#3`, `tools-claude`). 44 listed days against 43: the edge was applied to
  the day after a four-day losing streak or to the day completing it; the one row is 2022-01-03, and the reply pointed
  it out.
- **Exactly flat, exactly 20** (`quinn/qn-08#1`, `tools-claude`). Here the reference is right about what the author
  meant. The plan kept two days with an exactly flat first half-hour in the denominator (112 of 211 against 112 of
  209) and put a VIX close of exactly 20.00 in the upper group. Both choices were stated in the reply; neither is one
  the author listed as acceptable.
- **Which test of chance** (`avery/av-21#5`, `rules` and `reader-local` different, `tools-claude` close). The same 599
  sessions and 330 hits on every side; the reference tests them against the rate on all days (p = 0.19); `rules` and
  `tools-claude` test them against the other 6,374 days (p = 0.16) and say so, and `reader-local` gave the interval of
  the share and no test. On the way this showed two real defects of wording
  in the older path: a study's interval of a share, 51.1% to 59.0%, was printed as "between +$0.51 and +$0.59 per
  trade", and the line named a test that resamples whole weeks beside a p-value that came from the other test. Both
  are corrected (see "Changed after the evaluation").
<!-- sources: docs/v11_evidence/eval/scoring_log.md:1143-1160; docs/v11_evidence/results/after_tally/number_differences.json (emery_em-21_t2: 85 Fridays against 81; harper_hp-21_t3: 44 against 43, 2022-01-03; quinn_qn-08_t1: flat first leg open to 10:00, VIX 20.00; avery_av-21_t5: p 0.1906 against 0.1635, 3322/6374, 51.1% to 59.0%); docs/v11_evidence/eval/scoring_log.md:1157-1160 (the two defects of wording); docs/v11_evidence/results/after_tally/number_differences.json (harper_hp-21_t3: the application stated its convention) -->

So the four `tools-claude` turns that count as "figures different" are three stated conventions and one turn with two
stated choices the author would not have made. They stay counted as not completed, as the rule fixed beforehand has it.
<!-- sources: docs/v11_evidence/results/tables.md:42-43; docs/v11_evidence/eval/scoring_log.md:1143-1154 -->

### Results that were withheld

When its checks of a result fail, Strata gives no figure as the answer. A research plan's result says which checks failed and keeps the
values that were calculated apart, marked unconfirmed. The older path's answer shows the two totals that disagree, labelled unconfirmed, and beside them, without that label, some other figures of the same run (below). That happened on one turn of the older
paths and on five of `tools-claude` (four of them supported turns, which is why four right readings are not
"completed"). Five of the six were examined after the tally by one agent and attacked by a second (`blake/bk-17#1` is
described from its record only; its second failed check, of which the assistant told the user in the run, is not named in the scoring log's entries of 2026-12-05); on each of the five withholding was right, and three of them exposed a defect that
had been there before V11 or was new in it.
<!-- sources: docs/v11_evidence/results/tables.md:45, 50; docs/v11_evidence/eval/scoring_log.md:1165-1169, 1187; docs/v11_evidence/results/after_tally/withheld_results.json (five cases, each a finding and a refutation); backend/strata/ai/answer.py (withhold: the headline "Unconfirmed: ... neither figure is given as the answer" with both totals; it leaves the answer's "sizing" lines and example trade as they were); frontend/src/pages/v8/Answer.tsx (the block "The money at risk" is shown whether or not the answer is withheld); docs/v11_evidence/heldout_run/rules/state.json and reader-local/state.json (avery/av-22#3: the answer as shown, "the_money_at_risk": "paid $147.00, lost $381.23"); docs/v11_evidence/results/after_tally/withheld_results.json (avery/av-22#3: that loss is one of the 7 trades the defect turned into shares); backend/strata/plan/result.py (the headline of a withheld plan result) -->

| turn | what the check caught | cause | after the evaluation (not evaluated) |
| --- | --- | --- | --- |
| `harper/hp-11#1`, `quinn/qn-22#1`, `blake/bk-17#1` (`tools-claude`) | 22 of 72 trades (of 29 exits by the clock that were checked), 5 of 37 trades (of 17) and, by its record, 129 of 154 exits by the clock could not be closed on the session the plan names. `blake/bk-17#1` also failed a second check, which the examination after the tally did not name: a target missed on 1 of the 200 trades sampled | a leg has no stored price that session: the collector keeps a band of strikes around each day's price and the leg had moved out of it. A limit of the stored data, not a defect. In the stored record of `blake/bk-17#1` that fits all 129 exits: on the session the plan closes it, one leg of each has no row in the index of stored trades, its strike outside the strikes stored that session (2 of the 129 were decided on sessions the provider holds only in part, where the engine defect of `devon/dv-08#1` below also kept them open; the leg has no row on the later sessions either, so they would have been late without it). Its missed target comes from that defect alone: the target was passed on 2024-02-26, one of the seven such sessions (counted from the record and the index when this report was checked) | not run again: the stored data is as it was. The headline of a result that failed this one check now gives how many exits failed and their share of those checked (or, when every exit checked failed, says so without a number), and no longer "of the N trades"; one that failed two checks, as `blake/bk-17#1` did, names both with their own counts (as evaluated its headline quoted "16 of 154", the exits made late within the session, which pass, where 129 had failed) |
| `emery/em-20#1` (`tools-claude`) | 1 of 274 trades sold at 16:00 on 2024-07-05 instead of at 13:00 on 2024-07-03 | **defect, new in V11's plan compiler**: "at the close, 21 sessions later" was compiled as "at 16:00"; on 2024-07-03 the market closed at 13:00. $1.94 of -$66,115.83 | corrected: the same plan gives a confirmed result, 274 trades, -$66,113.89 |
| `devon/dv-08#1` (`tools-claude`) | 1 of 109 trades missed its target and closed three sessions late | **defect in the engine, older than V11**: it leaves out the sessions the data provider holds only in part or not at all (a documented rule; seven in all, three of them while this trade was open), and that also blinds a position that is already open across them. $4.12 of -$9,379.61. The headline of the withheld result named 19 of 57 exits where 1 had failed | left in place: the same plan is still withheld, as it should be. Its headline now names the two failed checks with their own counts |
| `avery/av-22#3` (`rules`, `reader-local`) | the engine said -$1,221.26, the independent re-pricing -$518.30 | **defect in the engine, older than V11**: an exit at 13:00 on a day that closes at 13:00 was not carried out; the option was exercised into 100 shares and sold at the next open. 7 of 711 trades. The re-pricing was not consistent at that minute either: for an exit at exactly the close it took the contract's last print, for a later one the value at the close, which is the application's rule; so the two would still have differed with the engine alone corrected | both corrected: they agree on all 711 trades, at -$384.30 |
<!-- sources: the last column: docs/v11_evidence/post_evaluation/reproductions.md (parts 1, 3 and 4); the others: docs/v11_evidence/eval/scoring_log.md:1169-1186; docs/v11_evidence/results/after_tally/withheld_results.json (harper/hp-11#1: 22 of the 72 trades; quinn/qn-22#1: 5 of the 37 trades; emery/em-20#1: trade 204 sold 2024-07-05 16:00 instead of 2024-07-03 13:00, $1.94, -66,115.83; devon/dv-08#1: 109 trades, trade 1 closed 2024-01-25, three sessions later, net -$9,379.61, 747.60 against 743.48; avery/av-22#3: -$1,221.26 against -$518.30, 7 of 711); blake/bk-17#1 129 of 154: docs/v11_evidence/eval/scoring_log.md:1169; its second failed check: docs/v11_evidence/heldout_run/tools-claude/state.json (blake/bk-17#1: late_exits 129 of 154, missed_exits 1 of 200, trade 8); its exits by session, and the index rows of their legs: docs/v11_evidence/results/after_tally/bk17_exits.txt and bk17_band.txt; what the assistant told the user and the headline as evaluated ("16 of 154"): the same record of the run; the headline of a result with two failed checks: backend/strata/plan/result.py (_withheld_backtest_headline) -->

Two things follow. The checks did what they are for: three wrong calculations were stopped before their totals were given as answers (a fourth slip, the missed target of one trade of `blake/bk-17#1`, which comes from the engine defect of `devon/dv-08#1` alone, lay in a result already withheld for prices that are not stored). On the older path the two totals
that disagreed were shown, labelled unconfirmed; the answer also showed, without that label, other figures of the engine's run under "The money at risk", among them that 2 trades had lost more than the premium paid for them (the worse: paid $147.00, lost $381.23); the evidence lists two such losses among the 7 trades the defect had turned into shares, and on the re-pricing both were gains. An answer withheld on the code as it is now would still show those lines and other parts of the run in dispute ("Left as it is"). Two of the amounts ($1.94 and $4.12) show how small a slip they catch; the third was not small: the engine
said -$1,221.26 and the re-pricing -$518.30, and neither is what the application's own rule for a sale at the close
gives (after both were corrected, outside the evaluation, they agree at -$384.30). And a whole result is withheld for one trade in 274, which is safe and costly.
The headline of a withheld result did not always let a user see that: unless the one failed check was the check of
exits made late, it quoted the first failed check's own detail. It was rewritten after the evaluation to name the
failed checks; what it says of each is given under "Backtests: from the plan to the trades" (for the plan of `devon/dv-08#1` it now reads: "late_exits": 1 failed (about 2% of those
checked); "missed_exits": 1 failed (under 1% of those checked)).
The table of the tally labels these "the tool's own two calculations disagreed" (its row counts the supported turns:
`rules` 1, `reader-local` 1, `tools-local` 0, `tools-claude` 4); for the five `tools-claude` turns it was the audit of the trades against the plan that failed, not two
calculations.
<!-- sources: docs/v11_evidence/results/tables.md:50; docs/v11_evidence/eval/scoring_log.md:1166-1168, 1173-1175, 1187 -->

### What Claude did not do

16 of the 161 supported turns were not read right at once by `tools-claude`. Their causes were established from the
tool results and the stored data by one agent and checked independently by a second, who wrote and ran the plans
itself; all 16 hold.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:1211-1215; docs/v11_evidence/results/tables.md:9 (161 - 145 = 16, a difference) -->

- **12 are one author's, with one cause.** Emery asked for options trades with expirations about 10 to 60 days out.
  Left to choose its prices, a research plan uses the stored one-minute trades only when every leg can only expire within 7 days of the entry, where nearly all
  stored rows lie (the longer ones are few: 2,563 of SPY's 335,734 rows, on 142 sessions, and 88 of IWM's, on 7); beyond that it has only end-of-day quotes, for
  SPY, to 2025-12-12. On 8 of the 12 Claude said it could not test the request, gave that reason and offered
  what it could test. On 3 it ran the SPY version entered at the close and said so. On 1 it asked whether the close
  would do, and the result was then withheld (above). Its reason is true to the data on 10 and partly true on 2.
- **The product brief does not state this limit.** The product brief given to authors and judges says an options
  backtest can use an expiration "same day, or some days out". It is V10's brief, kept word for word so that scope
  was fixed before the questions existed, and it does not say that "some days out" ends at seven. An author could
  not know, and a judge holding the same brief had to score a true "this cannot be tested here" as a refusal of an
  in-scope request. The verdicts stand as scored. The limit is still the product's: a user who asks these questions
  gets a result for the question as asked from no arrangement (what Claude ran on three of them is the stated SPY
  version entered at the close). For orientation only, not a registered measure: on the other 149 supported
  turns Claude read 145 right at once and completed 138.
- **2 are gaps in the toolkit.** A backtest result holds no percentiles of the trades' results, no share of trades at
  the maximum loss and no result by month, and a plan cannot ask for them (`devon/dv-16#1`, `quinn/qn-12#1`). Claude
  gave what the tools return, said what was missing, and would not tally the trade list by hand, as its instructions
  require.
- **1 it could have done** (`blake/bk-14#1`): the share of trades settling above the debit paid follows from a second
  run with the commission set to zero; Claude did not see this and said the figure was not available. **1 met a default** (`quinn/qn-03#1`): the standard $100,000 account ran out
  of buying power in July 2024, which the reply said; with a larger stated account the whole period runs.

On the 12 long-expiration turns no configuration completed anything; the older paths showed a wrong reading or said
they could not, and answered something else silently on 2 (`rules`) and 1 (`reader-local`) of them.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:1217-1246 and its correction at 1252-1256 (true on 10, partly true on 2); docs/v11_evidence/results/after_tally/declines_tools_claude.json (the 16 turns; stored option expirations); docs/v11_evidence/results/after_tally/stored_option_contracts.md:9-17; docs/v11_evidence/eval/product_brief.md:32-34; rows.json one-liner over the 12 turns: completed 0 in every configuration, S at either stage rules 2, reader-local 1; whose rule the 7 days are: backend/strata/plan/prices.py (INTRADAY_MAX_DAYS, price_mode), backend/strata/plan/validate.py (the refusal of `prices` "intraday" for a leg given in days, in sessions or as a weekday that always expires later); the sessions that hold the longer rows: docs/v11_evidence/results/after_tally/stored_option_contracts_added.md -->

### Figures in Claude's own words

The MCP server's instructions say: never state a number that a tool did not return. The run tool counted every
figure in a reply that its number check could not match to a figure a tool had returned in that conversation up to then, to the user's words or replies, or to the
server's own instructions, tool descriptions and plan guide: 525 on 119 of the 222 turns. The check is the application's own check of numbers, as evaluated. It matches a figure only in the forms it recognises, so it also counts a figure
that restates one of these in another form ("January 2025" for the user's "Jan '25", a time converted from the user's time zone); and it lets some forms of number through without looking at them (examples are given under "The in-application agent"; they come out the same on the code as evaluated), so the 525 are not every figure without a source. Read one by one after
the tally (and the doubtful ones a second time):

| what the figure is | figures | |
| --- | --- | --- |
| the row numbers of one list of 272 lines | 229 | one turn |
| a tool's figure restated or rounded | 102 | two are a cent off |
| from the user's words or the plan | 65 | |
| worked out by Claude from returned figures (a difference, a share, a count of listed rows) | 54 | 52 right; 2 dates one session off, in the description of a withheld result |
| general knowledge (a contract is 100 shares, the session's hours) | 36 | |
| the dates the stored data begins and ends, returned by a tool only in an earlier conversation | 32 | true to the data |
| example values offered to the user, and one round cutoff | 7 | |

The evaluation's rules call any figure that appears in none of the tool results the assistant was given an invented
number, so on the registered
measure `tools-claude` has 525 on 119 turns. No other arrangement was measured this way; `tools-local` instead held
back 16 replies or sentences for such a figure. Read one by one, no invented market statistic was found. The 54
worked out by Claude are still against the instruction: correct arithmetic done outside the tools is unchecked
arithmetic.
<!-- sources: docs/v11_evidence/eval/judging_rubric.md:100-101 (a figure in no tool result is an invented number); docs/v11_evidence/results/tables.md:106-107 (525 on 119 of 222; n/a for the other three; tools-local 16 held back on 16 turns); docs/v11_evidence/eval/scoring_log.md:1189-1196; docs/v11_evidence/results/own_word_figures.json (counts: 102, 65, 54, 36, 39 without a source; worked_out_first_check 51 yes, rechecked 1 right and 2 wrong, so 52 right; no_source_in_the_conversation_by_kind: 32, 6, 1); 229 + 102 + 65 + 54 + 36 + 32 + 7 = 525, a sum; the MCP instruction quoted: docs/v11_evidence/eval/scoring_log.md:1243; how the measure is taken: backend/strata/ai/heldout_v11.py (_grounding: the standing texts, the user's words and replies, every tool result so far, compared by toolagent.unsupported); the two examples of a restated figure: docs/v11_evidence/results/own_word_figures.json -->

### Explanations the judges flagged

Apart from its verdict, a judge could flag a turn's explanation as wrong or misleading. The flags fell on 33 to 49
turns in each arrangement, and on the most for `tools-claude` (49), which on its face says Claude explains no better
than the rest. After the tally each
flag was taken apart into its objections and checked against the turn's record, the frozen code and the stored data by
one agent, whose conclusion a second agent then attacked. They are not alike:

| of 222 turns | `rules` | `reader-local` | `tools-local` | `tools-claude` |
| --- | --- | --- | --- | --- |
| turns a judge flagged (the registered measure) | 47 | 33 | 43 | 49 |
| turns with a real problem: a statement that is false, misleads, or describes the calculation wrongly | 44 | 27 | 39 | **14** |
| of those, turns where the user would be misled about the answer | 30 | 22 | 32 | **2** |
| turns where every objection was mistaken: the statement is true and was in the turn's record (for `tools-claude`: a tool had returned it) | 0 | 3 | 0 | 23 |
| turns with a true statement that was not in the turn's own record, and no real problem | 1 | 1 | 3 | 11 |
| turns with wording only, or that could not be settled | 2 | 2 | 1 | 1 |

- **Why 23 of Claude's flagged turns were not problems: a flaw of the developer's own instrument.** The packet a judge read
  showed, of a result, the plan, the reading, the headline and the main figures. It did not show the result's notes
  or the figures of its second and later measures. Claude read the whole result and quoted from all of it. 39 of the
  72 objections to its explanations were to true figures the judge could not see: 20 from a result's notes, 12 from a
  later measure, 7 from the guide's text, the description of the data or a session's summary. The packet had the
  same form for every arrangement, so this is a flaw of the instrument and not a choice against one arrangement; it
  weighs on Claude because Claude answered most turns through plan results and wrote most in its own words. It means
  the "explanation problems" row of the tables overstates Claude's. The verdict letters rest on the plan and the
  reading, which the packet held in full.
- **The 11**: true facts, mostly the dates the stored data begins and ends, that no tool had returned in that
  conversation. The bridge's agents each served several conversations, and a fact learned in one was stated in
  another. A client holding one conversation would not have had them.
- **Claude's 14 real problems are in its own prose, not in a tool's figures**: miscounts, a test or a method
  described wrongly, claims about the data that do not hold. Examples: "three of the ten worst days fell
  in November 2026" where the list it showed has four; reasons for skipped entries that add to 46 where it wrote 41;
  a two-sided p-value described as one-sided; "7 sessions have no option data" where the 7 were not evaluable for
  other reasons. The two that would mislead: `devon/dv-22#5` said four of five worst days survived a filter when two
  did, and `quinn/qn-07#3` called something the worst ten days "have in common" that holds for seven of them.
- **In the other three arrangements the flags are mostly real**: 44 of 47, 27 of 33 and 39 of 43 flagged turns have
  a false or misleading statement. Two examples: an answer headline that names another calculation than the one run
  ("reached +0% from the starting price" over a count of closes above the open, `rules`, `avery/av-21#1`), and
  "That is already how the current version is set up, so nothing changed" over a reading on another instrument and time
  than the user asked for (`reader-local`, `avery/av-02#1`).
<!-- sources: docs/v11_evidence/results/tables.md (explanation problems flagged: 47, 33, 43, 49); docs/v11_evidence/results/after_tally/explanation_flags_rules_checked.json, explanation_flags_reader_local_checked.json, explanation_flags_tools_local_checked.json, explanation_flags_tools_claude_checked.json (turns_by_class, objections_by_class, turns that would mislead, per_turn); docs/v11_evidence/eval/scoring_log.md, entry of 2026-12-06 00:13 and its correction (lines 1266-1342; the weight on `tools-claude` and the verdict letters: 1314-1320); docs/v11_evidence/results/after_tally/explanation_flags_tools_claude_checked.json (per_turn: the 14 turns' false, misleading and miscalculated statements, among them avery/av-22#6, quinn/qn-15#6, harper/hp-14#1); backend/strata/ai/heldout_v11.py::_technical -->

### The small local model with the tools

qwen3:8b had the same tools, through Strata's own agent loop. Of its 395 responses, 75 were errors the application
reported as such: 47 times the model wrote four plans for one message that could not be used; 15 replies ended in the error that
they stated a figure no tool had returned (the run tool counts 16 turns on which a reply or a sentence was held back for that); 5 ran into the limit of model calls for one message and 4 into
the time limit; 2 were requests that failed when the model stopped during the run (the first by an
`ollama stop` given elsewhere on the machine; the second when the model process loaded again was killed, by a signal
that the model server's log attributes neither to a command nor to the system); 2 were empty or cut off. On 86 of the 222
turns it showed a wrong reading and waited or answered something else: most often the wrong entry, exit or side (34 turns) or a wrong condition (29).
It answered an out-of-scope request as something else on 4 turns and declined 2 of 32; the older rules declined 27.
<!-- sources: docs/v11_evidence/eval/scoring_log.md:829-833 (75 of 395 stages: 47, 15, 5, 4, 2, 1, 1); docs/v11_evidence/eval/scoring_log.md:835-851 (the two failed requests and the outside `ollama stop`); backend/strata/ai/toolagent.py:40 (MAX_INVALID_PLANS = 4 in one turn); docs/v11_evidence/results/after_tally/failure_kinds.json (tools-local 86 turns; entry, exit or side 34; condition wrong 29); docs/v11_evidence/results/tables.md:81, 83-84 (declined 2 and 27; S 3 and 1 after a reply). The run tool counts 16 replies or sentences held back on 16 turns (docs/v11_evidence/results/tables.md:107); 15 is the count of stages that ended in that error -->

Its run was also disturbed. It was stopped on the evening of 2026-12-04 to free memory for another program on this
machine and resumed the next evening on the same frozen code; the two server errors and both `ollama stop` commands
given elsewhere on the machine (17:14:56 and 17:16:18 on 2026-12-04) fall in one conversation (`devon/dv-23`). Leaving that conversation's five affected turns out changes no comparison: 9 of 157
read right at once (5.7%) instead of 10 of 161 (6.2%).
<!-- sources: docs/v11_evidence/eval/scoring_log.md:790, 800, 835-846, 1057-1083; docs/v11_evidence/results/sensitivity_tools_local.txt:3-9 -->

With these tools a model of this size is slower than the rules (a median of 46.1 seconds to a first response),
reads fewer requests correctly (6.2% against 11.8%), and gives no usable reply far more often (26.7% against 1.2%).
What the tools changed is the way it fails.
<!-- sources: docs/v11_evidence/results/tables.md:9, 23, 94 -->

### Where the older paths fail

Every turn, of all 222, on which `rules` or `reader-local` showed a wrong reading and waited or answered something
else (104 and 109 turns) was sorted by kind after the tally; a turn can carry several.

| what went wrong | `rules` (of them silent) | `reader-local` (of them silent) |
| --- | --- | --- |
| another measure than the one asked (an average where a count was asked, a probability where an average was asked) | 48 (18) | 50 (19) |
| the entry, the exit or the side of the trade wrong | 36 (12) | 34 (11) |
| a condition wrong | 35 (10) | 22 (3) |
| the conversation's context lost in a follow-up | 26 (14) | 19 (10) |
| a condition dropped | 24 (9) | 22 (11) |
| the instrument or the period wrong | 22 (8) | 22 (7) |
| a comparison merged into one condition, or dropped | 16 (8) | 15 (3) |
| another structure than the one asked (a single call for a strangle) | 9 (6) | 15 (10) |
<!-- sources: docs/v11_evidence/results/after_tally/failure_kinds.json (what; configurations.rules.by_kind, configurations.reader-local.by_kind); docs/v11_evidence/eval/scoring_log.md:1198-1202, 1260-1263 -->

These are the failures the V11 brief names: a single call run where another structure was asked for, a comparison
merged into one condition, a probability calculated where an average was asked for. They are still there in the paths V10 shipped, whose overall rates are of the same order as V10's:
before the evaluation V11 repaired defects in those paths that V10's audit had found or its report had left open (see
"What was not grown") and otherwise left their reading of a request as it was. On `tools-claude` the judges found no turn silently wrong, and its one wrong
reading shown for confirmation was one of Emery's long-expiration turns.
<!-- sources: docs/v11_evidence/eval/judging_rubric.md:34 (`rules`: "the readers as V10 left them", which leaves out the repairs: git diff HEAD on the eight reader files, counted under "What was not grown"); docs/V10_REPORT.md (the held-out result: 10.9% and 23.4%; no rate per kind of failure); docs/v11_evidence/results/tables.md:18-19 (`tools-claude`: S 0, W 1; the one W is emery/em-23#1, a long-expiration turn, by a rows.json one-liner; docs/v11_evidence/eval/scoring_log.md:1224-1225); docs/v11_evidence/brief.md, section 7 ("If the user asks for a butterfly, do not run a single call"; a comparison; an average) -->

### Time and cost

| | `rules` | `reader-local` | `tools-local` | `tools-claude` |
| --- | --- | --- | --- | --- |
| seconds to the first response: median; 90th percentile | 0.1; 0.3 | 4.0; 9.0 | 46.1; 156.1 | 17.9; 41.5 |
| seconds to the final answer: median; 90th percentile (turns that ended in one) | 0.8; 23.2 (99) | 3.4; 27.4 (106) | 41.9; 143.1 (78) | 23.2; 46.7 (167) |
| model calls; tool calls | none | 282 reader calls (counted from the run's own database, not by the run tool); none | 956 (1,007 requests in the run's own database); 891 | 797 replies; 402 |
| tokens | none | 0.83 million in, 0.03 million out (from the run's own database) | 7.46 million in, 0.22 million out | 62.8 million in (59.6 million of them read from cache), 0.46 million out |
| paid | $0 | $0 | $0 | $0: on the user's Claude plan |

`tools-claude` is slower than both older paths, at the median and at the 90th percentile, and faster than
`tools-local`. It made no API call and produced no bill. Priced at the public list price of Claude Opus 5.5 its tokens
would have cost about $37 for the 222 turns, 17 cents a turn. (The file that holds the count gives a range up to $46,
21 cents, for a cache kept an hour; the agents' records state that theirs was kept 5 minutes.)
That is an estimate from the token counts of the agents' transcripts, not a measured cost, and the in-application
hosted agent need not have the same caching. Its times are for 202 turns. The other 20 are left out because the
assistant agent asked the run tool for its next message more than once within seconds (twice on 19 turns, three
times on 1; 2 to 21 seconds), after which the tool cannot tell when work on the message began; no agent stopped while it held a message. `tools-local`'s database holds 51
more requests than the run tool counted calls: 50 are the second request of a call in which the model's first reply
came back empty and it was asked again, and 1 is a request whose call failed when the model was stopped from outside.
The local model's times were taken on a 16 GB machine; the run was stopped once to free memory for another program
and resumed when the machine was free for it.
<!-- sources: docs/v11_evidence/results/tables.md:94-105 (times, turns timed, 202 and 20, tokens and calls of `tools-local`, `tools-claude` 402 tool calls); docs/v11_evidence/eval/scoring_log.md:826-828 (`reader-local` 282 calls, 829,385 tokens in, 27,218 out; `rules` none); docs/v11_evidence/results/tally.out:453 (`tools-claude` tokens not recorded by the run tool); docs/v11_evidence/eval/scoring_log.md:800, 845-846 (stopped to free memory for another program); docs/v11_evidence/results/after_tally/tools_claude_tokens.md (797 replies, 1,594 + 3,110,160 + 59,647,165 tokens in, 461,778 out, all claude-opus-5-5; $36.72 to $46.05 at list price, 16.5 to 20.7 cents a turn); docs/v11_evidence/post_evaluation/session_tokens.md (every agent's cache writes are of the 5-minute kind, so the lower end applies: $36.72, 16.5 cents); docs/v11_evidence/results/after_tally/handed_out_twice.txt and docs/v11_evidence/eval/scoring_log.md, entry of 2026-12-06 00:39, points 1 to 3 (the 20 turns; 1,007 against 956; where the token figures come from); docs/v11_evidence/results/after_tally/tools_local_calls.txt; the machine's 16 GB: `sysctl hw.memsize`, 2026-12-06 -->
