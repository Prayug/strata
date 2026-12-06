# The reviews of what changed after the evaluation

After the tally, the corrections described in the report's section "Changed after the evaluation" were reviewed by agents that
had not written them, corrected, and reviewed again. This file lists every finding of those reviews with what was done about it.

Only each finding's title is copied from the reviewers. Their reproductions name folders of the machine the reviews ran on and
are not part of the repository. The scripts that set the reviewers and the correcting agents their tasks are in `wf/`, in the
order they ran.

None of this was evaluated. A review that finds nothing more would not show that nothing is left, and these reviews did not
reach that point: every one of them found something.

## 1. The review of everything changed up to then (`wf/1_final_review.js`)

Five reviewers, each with one part of the changes, and a second reviewer for every finding. Run on 2026-12-06 from 01:26 to
02:04: 10 agents, 1,369,068 tokens. What it found was corrected by the repair round (`wf/2_repairs.js`: 6 agents, 1,043,465
tokens) unless the last column says otherwise.

26 findings, 26 confirmed by the second reviewer.

| finding | what it says | kind | introduced | second reviewer | what was done |
| --- | --- | --- | --- | --- | --- |
| withheld values F1 | When the entry moments disagree, the answer shows the first calculation's count of moments as "N of M checked failed", and the count is false | an unconfirmed value shown | by the changes | confirmed | Corrected in the repair round: the failed check of the entry moments states no count. |
| withheld values F2 | A withheld backtest's headline states the disputed trade count as "of N checked"; the model may then repeat it | an unconfirmed value shown | by the changes | confirmed | Corrected in the repair round: a failed check is said as how many failed and what share of those checked; the count checked is never printed. |
| withheld values F3 | The label of a confirmed backtest says every trade passed an audit against the stored prices; prices and strikes are checked on 200 sampled trades only | a false statement | by the changes | confirmed | Corrected in the repair round and completed in the second round: the label says what the audit read and checked, from the record's own checks (`check.coverage`). |
| withheld values F4 | A study with several measures, withheld on a later measure: the headline sends the reader to check.differences and the technical details, which are empty | a false statement | by the changes | confirmed | Corrected in the repair round: a study withheld on any measure carries every withheld measure's differences in its check. |
| withheld values F5 | `python -m strata.plan run/show` prints values of a withheld result as notes and figures, and says 'verification: agreed' for a withheld result with several measures | an unconfirmed value shown | older than the changes | confirmed | Corrected in the repair round: the command line prints a withheld result's values only under TECHNICAL DETAILS and says "withheld". |
| withheld values F6 | The MCP tool result of a withheld study puts the first calculation's counts in the same unlabelled fields as a confirmed result | an unconfirmed value shown | older than the changes | confirmed | Corrected in the repair round: every value of a withheld result is handed over under `unconfirmed`. |
| withheld values F7 | The late_exits-only headline (unchanged by the diff) states the withheld record's trade count and the count of late exits | an unconfirmed value shown | older than the changes | confirmed | Corrected in the repair round: the headline gives the number that failed and its share, not the count of trades. |
| withheld values F8 | Two withheld results with the same check text are merged into one check without parts, so the alert says 'No figure is shown for this result' | minor | by the changes | confirmed | Corrected in the repair round: an answer that rests on several results keeps one line per result whenever one of them is withheld. |
| withheld values F9 | A withheld record written by the frozen code keeps its value-bearing headline, and the current code serves it as the answer's headline | minor | older than the changes | confirmed | Corrected in the repair round: the headline of a withheld record is built from its check every time it is served. |
| closing minute F1 | The new last-tick clauses for the days-to-expiration exit and the maximum hold are untested: removing them breaks nothing in the test suite but brings the exercise defect back | a gap in the tests | by the changes | confirmed | Corrected in the repair round: two tests, one for the days-to-expiration exit and one for the maximum hold at a session's last minute (`backend/tests/test_v11_posteval_engine.py`). |
| closing minute F2 | A sale 'at the close' records a computed intrinsic value as the leg's trade print, and the trade view shows it as one | a false statement | older than the changes | confirmed | Corrected in the repair round and completed in the second round: the engine's record of a leg says when its exit value is not a trade (`exit_basis`), and the pages that show an exit say so. |
| closing minute F3 | The older path's check says a sale at the close was 're-priced from the stored option prints', but every exit value in it comes from the underlying's price, by the application's own rule | a false statement | by the changes | confirmed | Corrected in the repair round and completed in the second round: the check's text says which exits were valued by the application's rule and not re-priced from prints (`research/verify.py`). |
| older wording F1 | A study with no test is still told 'The p-value in the details is ...' and, with several variations tried, that 'the significance test is adjusted' | a false statement | older than the changes | confirmed | Corrected in the repair round: a study with no test against a baseline gets no sentence about a p-value. |
| older wording F2 | The study headline's 'likely between L% and H%' is the independence (Wilson) interval, narrower than the week-clustered interval the code itself computes for the same data | minor | by the changes | confirmed | Corrected in the repair round: the range resamples whole weeks and says so; with too few weeks it says that sessions are treated as independent. |
| older wording F3 | The headline's 'K of N qualifying sessions' leaves out ambiguous sessions, and the same answer counts them as qualifying | minor | older than the changes | confirmed | Corrected in the repair round: the headline counts the sessions whose outcome is known and names the ambiguous ones. The baseline's count was left as it is. |
| older wording F4 | No test catches the removal of agent._robustness's de-duplication of a verdict that is itself the headline | a gap in the tests | by the changes | confirmed | Corrected in the repair round: a test was added. |
| older wording F5 | The p-value of a signal-timed study is said to be 'against all other sessions', but it is computed against all sessions, the qualifying ones included | a false statement | older than the changes | confirmed | Corrected in the repair round: the text says "against all sessions, the qualifying ones included". |
| older wording F6 | Rounding to one decimal shows 0.0% for 1 of 2,600 and 100.0% for 2,599 of 2,600 | minor | by the changes | confirmed | Corrected in the repair round: "under 0.1%" and "over 99.9%". |
| limits and machine F1 | The size bound is checked with no reservation, so calls that run at the same time all pass it, even with one worker | minor | by the changes | confirmed | Left as it is, and said: the bound is checked when a run starts, so runs started at the same moment can together exceed it. The tool descriptions and `docs/MCP.md` say so. |
| limits and machine F2 | The start-up script has no test in the repository | a gap in the tests | by the changes | confirmed | Corrected in the repair round: `backend/tests/test_v11_entrypoint.py` runs the script with stand-in programs under sh, dash and bash. |
| limits and machine F3 | The new spending line shows $0.00 used when the usage record cannot be read, and the guard then lets hosted calls through | a wrong result | older than the changes | confirmed | Corrected in the repair round: when the record of use cannot be read the amount is unknown, the guard refuses every hosted call, and Settings says so. |
| limits and machine F4 | Sub-cent spending limits render text that contradicts the guard | minor | by the changes | confirmed | Corrected in the repair round: the limit is counted in whole cents by the guard, the display and the input. |
| limits and machine F5 | 'MB' means MiB, and the byte limit stated in the refusal is one byte below the real threshold | minor | by the changes | confirmed | Corrected in the repair round: the limit is compared and stated in bytes, and 1 MB is said to be 1,048,576 bytes. |
| limits and machine F6 | The refusal sends the absolute local path of the results folder to the AI client | minor | by the changes | confirmed | Corrected in the repair round: the refusal names the folder by its option, not by its path. |
| limits and machine F7 | Other spellings of the MCP command still run init, which prints to stdout first | minor | older than the changes | confirmed | Corrected in the repair round for the spellings `docs/MCP.md` lists. A command started through a shell is not recognised: it is prepared first, with the preparation's output on standard error. |
| plan compiler F1 | read_back compares the time exit only as a set of comparisons, so it accepts a rewritten 'N sessions later' exit that fires at the open, or a negated one | minor | older than the changes | confirmed | Corrected in the repair round: the read-back compares the structure of each exit expression, and the rewritten forms are refused. |

## 2. The review of the repairs (`wf/3_review_of_the_repairs.js`)

Five reviewers and a second reviewer for every finding. Run on 2026-12-06 from 02:49 to 03:31: 10 agents, 1,580,940 tokens.
Every finding of the first review that these reviewers ran again was gone. What they found was corrected by the second
round (`wf/4_second_round.js`) unless the last column says otherwise.

30 findings, 30 confirmed by the second reviewer.

| finding | what it says | kind | introduced | second reviewer | what was done |
| --- | --- | --- | --- | --- | --- |
| handover R1 | get_trade on a withheld backtest states its trade count in a plain not_found error | an unconfirmed value shown | older than the repairs | confirmed | Corrected in the second round: of a withheld backtest the two trade tools hold at the top level only the result's id, its status, a warning and what was asked; the trades and their total are under `unconfirmed`, and no range of trade numbers is stated. The follow-up round then made a missing trade number answer in the same shape as an existing one. |
| handover R2 | The 'unconfirmed' errors of get_rows and get_bars hand over both calculations' values, unlabelled, in error.problems | an unconfirmed value shown | older than the repairs | confirmed | Corrected in the second round: the errors say only where the two calculations differ, in words, and hold no value. |
| handover R3 | run_backtest's description says every trade's expirations are audited; on end-of-day or modeled prices they are checked only on the sample | a false statement | older than the repairs | confirmed | Corrected in the second round: the description says what the audit reads for which trades, and `check.coverage` gained `strikes_checked` and `expirations_checked`. The sentence about the expirations was corrected once more in the follow-up round (none are read on theoretical prices). |
| handover R4 | The method sentence shown with a backtest withheld on its entry moments says the configuration was read back and every trade audited, though nothing was run | a false statement | older than the repairs | confirmed | Corrected in the second round: such a backtest has a method sentence of its own, which says the two calculations of the entry moments disagree and nothing further was run. |
| handover R5 | Records stored before the repairs are still served with the old method sentence 'checked ... against the plan and the stored prices' | a false statement | older than the repairs | confirmed | Corrected in the second round: the method sentence handed over is the current code's. The stored record is not rewritten. |
| handover R6 | No test catches removing the withheld note that run_study puts first when only a later measure is withheld | a gap in the tests | by the repairs | confirmed | Corrected in the second round: the assertion was added. |
| answer R1 | The label of a confirmed delta-strike backtest says the strikes chosen from the prices were read for every trade; no strike was checked | a false statement | by the repairs | confirmed | Corrected in the second round: the label says, from `check.coverage`, for how many trades the stored prices were read, the strikes checked and the listed expirations checked. Its wording for a count of none was corrected once more in the follow-up round. |
| answer R2 | When every item fails a check, the 'N failed' count lets the model state the withheld trade count as fact | an unconfirmed value shown | older than the repairs | confirmed | Corrected in the second round: when every checked item failed, no number is said ("all of those checked failed"), and the model inside the application is no longer given the values of a withheld result at all. |
| answer R3 | Counts of a withheld backtest of 12 or less, or written in words, pass the number check and are shown | an unconfirmed value shown | older than the repairs | confirmed | Closed by other means in the second round: the model inside the application is no longer given the values of a withheld result (everything under `unconfirmed` is replaced by a fixed sentence before a tool result reaches it). The check of the numbers in the model's words was not made stricter: a model that invents a small count is not stopped by it. |
| answer R4 | Beside a withheld result, the decline's raw reason stays in the trace with the dropped values, right above the note 'not repeated here' | an unconfirmed value shown | older than the repairs | confirmed | Corrected in the second round: the trace line of a decline is written from the words the number check kept. |
| answer R5 | A question (ask_user) or a plan's uncertain reasons after a withheld run are shown with the withheld values, unchecked | an unconfirmed value shown | older than the repairs | confirmed | Closed by the same means as R3. A question the model asks is still shown as the model wrote it. |
| answer R6 | The evaluation's run tool now records period, entries, prices and figures of a withheld result as null, but still passes its trades unlabelled | minor | by the repairs | confirmed | Corrected in the second round: the evaluation's run tool records a withheld result as withheld, with its values under one key `unconfirmed`; a confirmed result is recorded as before. |
| answer R7 | Beside a withheld result, a suggestion that states only a new year, time or holding period is dropped | minor | by the repairs | confirmed | Corrected in the second round: the rule that dropped such suggestions was removed again, since the model no longer has the values. |
| compiler and engine record R1 | exit_basis 'expiration_value' is set on a leg partly sold earlier, and the calendar then calls the averaged price 'value at expiration, not a trade' | a false statement | by the repairs | confirmed | Corrected in the second round: a leg partly closed earlier and then closed at its expiration is recorded as `partly_expiration_value`. |
| compiler and engine record R2 | The execution log treats a clock sale at the expiration close as a fill priced from a stored print and reports most of them as 'stored bar differs' | a false statement | older than the repairs | confirmed | Corrected in the second round: the execution log no longer compares an exit valued at expiration with a stored bar; it reports it as a settlement. |
| compiler and engine record R3 | The run's trade table ('priced on') and the forward-test table still say 'trade print' for a trade whose exit is the expiration value | minor | older than the repairs | confirmed | Corrected in the second round for a run's table of trades (a column says how the exit was priced). The forward-test records were left as they are: adding the key would make every session sealed earlier report a false change when it is reconciled. |
| compiler and engine record R4 | An early-assigned leg is shown as 'out at <intrinsic> (trade print <last mark>)', though its exit was not at that print | minor | older than the repairs | confirmed | Corrected in the second round: a leg closed by early assignment is recorded as `assignment_value`. The follow-up round added `partly_assignment_value` for a leg partly closed before the assignment. |
| compiler and engine record R5 | _shape recurses once per nested 'not' and crashes with RecursionError instead of naming a difference | a crash | by the repairs | confirmed | Corrected in the second round: the read-back no longer recurses once per level, and an expression it cannot read is reported as a difference. |
| compiler and engine record R6 | The read-back difference message rounds numbers to six digits, so it can show the same text for the engine and the plan | minor | by the repairs | confirmed | Corrected in the second round: a number in a read-back message is written short when that is exact and with every digit otherwise. |
| compiler and engine record R7 | A new test comment says a comparison joined to itself is 'a different exit' | minor | by the repairs | confirmed | Corrected in the second round: the comment. |
| older wording R1 | On a study with more than 4,000 qualifying sessions, the headline and the Sample size line count only the last 4,000 sessions, and their ambiguous counts contradict the Order check in the same answer | a wrong result | older than the repairs | confirmed | Corrected in the second round: when its list of sessions is capped, a study also stores a compact list of every qualifying session, and the answer's counts, share, range and tests are of the whole study. A result stored earlier says which of its figures cover the listed sessions only. The remaining readers of the capped list were corrected in the follow-up round. |
| older wording R2 | The check of a 15:59 exit says all 711 trades were re-priced from option prints and counts 7 exits at the close; the engine's own records show 8 | a false statement | older than the repairs | confirmed | Corrected in the second round: the count comes from the engine's record of each leg and from the re-pricing's own record, and the text names the exits that were not re-priced from prints. |
| older wording R3 | The week-cluster range shows 0.0% or 100.0% bounds when a hit or a miss was observed | minor | by the repairs | confirmed | Corrected in the second round: a bound of exactly 0 with a hit observed, or of exactly 100% with a miss observed, is replaced by the Wilson bound. |
| older wording R4 | Two new sentences are poor English and can be read two ways | minor | by the repairs | confirmed | Corrected in the second round: both sentences were reworded. |
| limits R1 | A price entry of NaN in llm.prices turns off the spending limit, and Settings then says hosted models are not called | a false statement | by the repairs | confirmed | Corrected in the second round: a price, a cost or a total that is not a finite number of zero or more can no longer let a hosted call through. The amount then counts as unreadable and every hosted call is refused. |
| limits R2 | An infinite limit stored through the API lets every hosted call through while Settings says 'No limit is set, so hosted models are not called' | a false statement | older than the repairs | confirmed | Corrected in the second round: a limit that is not a finite number above zero counts as no limit set, and every hosted call is refused. |
| limits R3 | Behaviours of strata_tool that no test catches if they break: -W's argument, '--', a joined -c<code>, and non-Python program names | a gap in the tests | by the repairs | confirmed | Corrected in the second round: tests were added for each form. |
| limits R4 | Python's combined options ending in m (python -Bm strata.plan, -um, -Bmstrata.plan) are not recognised: the tool is prepared first, and with STRATA_SKIP_FETCH=1 a failed preparation stops it | minor | older than the repairs | confirmed | Corrected in the second round: the forms written together are recognised as Python reads them. |
| limits R5 | The browser spec's restore step fails when the stored limit has more than two decimals, now that the field cuts input to two | minor | by the repairs | confirmed | Corrected in the second round: the browser test restores the stored limit through the API. |
| limits R6 | A pasted '4,50' is saved as a US$450 limit, and '1e3' as 13 | minor | older than the repairs | confirmed | Corrected in the second round: the field takes digits with at most one point and two decimals and refuses anything else. |

## 3. The re-check of the second round (`wf/4_second_round.js`)

The second round had seven correcting agents, each with files of its own. Each was followed by an agent that had not written
the corrections, ran the findings of review 2 again on the result and looked for what the corrections had broken or missed.
Run on 2026-12-06 from 03:36 to 04:38: 14 agents, 2,590,711 tokens. Some findings of review 2 were run again by two
groups. The one not gone is the forward-test half of `compiler and engine record R3`, which was left as it is (see review 2).
What the re-check found in addition was corrected by the follow-up round (`wf/5_follow_up_round.js`) unless the last column
says otherwise.

35 re-runs of earlier points: each of the 30 findings of review 2 (two of them by two groups, one in two halves) and
two points of the correcting agents' own task. 34 came back gone, 1 not gone: of the 30 findings, 29 are gone and half
of one is left. 22 new points were found.

| point | what it says | kind | introduced | what was done |
| --- | --- | --- | --- | --- |
| handover HV-1 | New run_backtest description: expirations are 'read ... for the sample otherwise', but on theoretical prices they are read for no trade | a false statement | by the second round | Corrected in the follow-up round: the description says the listed expirations are read for every trade on recorded intraday prices, for the sample on end-of-day prices and for no trade on theoretical prices. |
| handover HV-2 | No test fails when strikes_checked or expirations_checked is replaced by the prices count | a gap in the tests | by the second round | Corrected in the follow-up round: tests were added that fail when either count is replaced by the count of prices read. |
| handover HV-3 | The new 'it has no trades' message of get_trade on a backtest without trades is not tested | a gap in the tests | by the second round | Corrected in the follow-up round: a test was added. |
| handover HV-4 | An empty backtest with no entry moments is handed over with a method saying the engine configuration was read back | a false statement | older than the second round | Corrected in the follow-up round: an empty backtest has a method sentence of its own, which says that no session met the entry conditions, or each entry moment was skipped with a reason, so nothing was run. |
| handover HV-5 | get_trades warning on a backtest withheld on its entry moments says 'an independent check of its trades failed' | minor | older than the second round | Corrected in the follow-up round: such a backtest has a warning of its own, which says its two calculations of the entry moments disagree, nothing was run and it has no trades. |
| handover HV-6 | Whether get_trade finds a trade number reveals a withheld backtest's trade count to a client that probes | minor | older than the second round | Corrected in the follow-up round: of a withheld backtest, a trade number it does not have is answered in the same form as one it has; what differs is only under `unconfirmed`. |
| answer A1 | The model can still learn a withheld backtest's trade count by asking get_trade for numbers that do or do not exist | minor | older than the second round | Corrected in the follow-up round, with handover HV-6. |
| answer A2 | NOT_FOR_THE_MODEL tells the model the user can open the values under the answer's technical details; a withheld backtest's trades are not there | a false statement | by the second round | Corrected in the follow-up round: the sentence says the application shows the user the checks that failed and unconfirmed values of the result under the technical details of the answer, and no table of its trades or sessions. |
| answer A3 | The label says 'the strikes could not be checked' when one leg's strike, set from another leg, was checked on every trade | minor | by the second round | Corrected in the follow-up round: the label says on how many trades the strike of every leg was checked. |
| read back V1 | Extending _num to the strike, costs, slippage, capital and size messages is not covered by any test | a gap in the tests | by the second round | Corrected in the follow-up round: tests for six kinds of message were added. |
| read back V2 | A readable but very long exit expression still produces an uncut read-back message of many megabytes | minor | older than the second round | Corrected in the follow-up round: every text quoted in the message is cut after 200 characters, with a count of the rest. |
| older study OS1 | A capped result stored before the correction is told it is different from the baseline 'over the whole period' right after the headline says the test is of the most recent 4,000 sessions only | a false statement | older than the second round | Corrected in the follow-up round: for such a result both verdicts name the sessions that were tested, the most recent ones the result lists, and no longer speak of the whole period. |
| older study OS2 | Challenge of a capped result stored before the correction: title and first sentence still give listed-session counts as counts of all its qualifying sessions | a false statement | older than the second round | Corrected in the follow-up round: for such a result the title and the sentences give the count of every qualifying session and say which counts are of the listed sessions only. |
| older study OS3 | The volatility-band table of a freshly run capped study still differs from the uncapped run: 3 older qualifying sessions fall out of every band | minor | by the second round | Corrected in the follow-up round: the compact list of a capped study also keeps the volatility index of every qualifying session, and the table reads it. A capped result stored by the second round's code has no such values; the answer then says how many sessions are left out of the bands. |
| limits L2-1 | An infinite custom price used to refuse every hosted call; it is now dropped without notice and calls go through at the listed price | minor | by the second round | Corrected in the follow-up round: a stored price that cannot be used never makes a model cheaper. The model is costed at the larger of its listed price and the price used for a model without one, and Settings names it. |
| limits L2-2 | No test holds price()'s length check on an llm.prices entry | a gap in the tests | by the second round | Corrected in the follow-up round: entries of the wrong length or kind were added to the forms tested. |
| close check V1 | The new clause that counts an exit priced exactly at the close (exit_minute == exit time at or after the close) has no test, and without it an older stored result at the close again says it was re-priced from prints | a gap in the tests | by the second round | Corrected in the follow-up round: tests were added. |
| close check V2 | 'A trade counts when either side says so' is not tested when the two records disagree | a gap in the tests | by the second round | Corrected in the follow-up round: tests were added for the two records disagreeing in either direction. |
| engine record N1 | A short leg partly bought back by an exit stage and then assigned early is labelled 'assignment_value' everywhere; its exit_price and leg pnl count every contract at the assignment value | a false statement | by the second round | Corrected in the follow-up round: such a leg is recorded as `partly_assignment_value`, and its exit price is the average over its contracts. The profit of the trade was right before and is unchanged; the figures of the leg were wrong in the version before V11 too. |
| engine record N2 | On model (theoretical) prices the execution log says the earlier part was 'sold earlier at recorded prices' | a false statement | by the second round | Corrected in the follow-up round: the note says the earlier part was closed at the prices the run used. |
| engine record N3 | R3 forward-test half and older-result calendar still show a value at expiration / an assignment as a 'trade print' | minor | older than the second round | The calendar of an older result was corrected in the follow-up round: its day view reads how a leg's exit was priced the way every other reader of an older record does. The forward-test records were left as they are. |
| engine record N4 | The 'partial_exit' clause of the older-record inference is not tested | a gap in the tests | by the second round | Corrected in the follow-up round: a test was added. |

**An open question of a correcting agent, not a reviewer's finding.** The agent that corrected the older path's check
of a same-day option in the second round reported that, on its hand-written test store, a call that ends in the money
and has no print between its exit time and the close is exercised by the engine (the shares are sold on a later
session; the trade's result was -$107.65) and settled in cash at the close by the independent re-pricing ($402.35).
The check then reports the difference and the answer is not confirmed. Neither calculation was changed: which of the
two is right for such a trade is a decision of method. On the stored SPY history the one trade of this kind in the
15:59 run ended out of the money, and the two agree (`reproductions.md`, part 1). The report lists it under "Left as
it is".

## 4. The re-check of the follow-up round (`wf/5_follow_up_round.js`)

Four correcting agents, each followed by a re-checking agent. Run on 2026-12-06 from 04:47 to 05:33: 8 agents, 1,404,020
tokens. Three of the new points came from the round itself, all three of them gaps in the tests; the others were older.
"By the developer afterwards" in the last column means the last small corrections, which review 5 looked at.

29 earlier findings were run again: 29 gone, 0 not gone. 9 new points were found.

| point | what it says | kind | introduced | what was done |
| --- | --- | --- | --- | --- |
| plan side RB-1 | The read_back exits message is still unbounded through its labels and its number of conditions | minor | older than the follow-up round | Left as it is: the message can still be about as long as the configuration it describes. (This line used to add that a plan is at most 1,048,576 bytes; the code has no such limit. A plan is limited to 300 parts, `backend/strata/plan/validate.py`.) |
| plan side T-1 | Several full-precision sites in read_back messages are still untested | a gap in the tests | by the follow-up round | Left as it is: a gap in the tests. One number of each kind of message is held by a test; the other numbers of the same messages are not. |
| limits close R3-LC-1 | No test holds the output side of the element-by-element maximum for an unusable entry | a gap in the tests | by the follow-up round | Corrected by the developer afterwards: the test was extended to the output side. |
| limits close R3-LC-2 | A whole llm.prices setting that cannot be read is still set aside without notice, and the guard passes where the user's stored price would refuse | fails open | older than the follow-up round | Corrected by the developer afterwards, in two steps. First every hosted model was costed as a model without a usable price when the whole setting could not be read; review 5 showed that this let a call through which a price the user had stored would have refused (its finding limits F1). Then: when a table of prices is stored and cannot be read, the amount spent counts as unreadable, and no hosted model is called until the setting is corrected or removed. |
| limits close R3-LC-3 | A boolean pair is taken as a usable price and can cost a model below its listed price | minor | older than the follow-up round | Corrected by the developer afterwards: true or false is not taken as a price. |
| engine F1 | The N2 wording change of the partly_expiration_value note in fills() has no test | a gap in the tests | by the follow-up round | Corrected by the developer afterwards: the test asserts the note. |
| engine F2 | A comment in settle_expiring's averaging helper still says contracts were 'sold earlier ... at the price they were sold at' | minor | older than the follow-up round | Left as it is: a comment in the engine. The engine is changed only by an agent that has not seen the independent re-pricing, and none was started for one word of a comment. |
| older study F1 | Volatility answer says 'spread much like other sessions' at 28% vs 100%, and explains '1181%' of a difference whose sign flips | a false statement | older than the follow-up round | Corrected by the developer afterwards: the two shares are compared in both directions, and a difference of the opposite sign inside the bands is said in words, with the fact given as "more than 100%". |
| older study F2 | Old capped challenge 'sample' sets the whole study's frequency beside a week-resampled interval of the listed sessions | minor | older than the follow-up round | Left as it is. It concerns only a study of more than 4,000 qualifying sessions stored before the second round; the closing sentence of the same finding says that the weeks, the intervals and the tests are counted on the listed sessions. Running the study again gives every figure for the whole study. |

**What a correcting agent of the follow-up round reported as not corrected, outside its files.** Two readers of a
study still read the sessions a result lists: `classification` in `backend/strata/research/explore.py` (the table of
days of a question about a first candle and the rest of the session), for any study with more than 4,000 qualifying
sessions, and `investigation_report` in `backend/strata/ai/research.py`, for such a study stored before the second
round. Neither says so. They were left as they are: a first candle needs one-minute prices, which the store holds
for 2,742 sessions of each instrument (2016-01-04 to 2026-11-27), fewer than the limit. The report lists both under
"Left as it is".

## 5. The review of the developer's last corrections (`wf/6_review_of_the_last_corrections.js`)

After the follow-up round the developer corrected five of its re-check's points directly, with no correcting agent (in `ai/llm.py`,
`research/reasoning.py`, `research/challenge.py`, `research/verify.py` and three test files). Two reviewers looked at
those corrections, and a second reviewer tried to refute each of their findings. Run on 2026-12-06 from 05:35 to 05:42:
4 agents, 349,320 tokens. Two of the confirmed findings (`limits F1` and `older answer F1`) were defects the corrections
themselves had brought in.

9 findings, 8 confirmed by the second reviewer.

| finding | what it says | kind | introduced | second reviewer | what was done |
| --- | --- | --- | --- | --- | --- |
| limits F1 | A table that Python's json cannot parse used to refuse every hosted call; now it costs the user's priced model at UNKNOWN_PRICE and lets calls through | fails open | by the corrections under review | confirmed | Corrected by the developer afterwards: when a table of prices is stored and cannot be read, the amount spent is given as unreadable and no hosted model is called until the setting is corrected or removed. Review 6 looked at this correction. |
| limits F2 | Docstring describes the unreadable whole setting as 'text that is not JSON, or JSON that is not an object', which the code does not match | a false statement | by the corrections under review | confirmed | Corrected by the developer afterwards: the docstrings were rewritten with the code. |
| limits F3 | No test holds the ValueError half of the new except clause | a gap in the tests | by the corrections under review | confirmed | Corrected by the developer afterwards: the forms tested include JSON that Python's parser refuses (an integer of 5,001 digits) and nesting too deep, and a narrower except clause fails the test. |
| limits F4 | An object setting whose keys match no model is still silently ignored, and listed prices are used | fails open | older than them | confirmed | Left as it is: a stored table that can be read, and whose entries name no model in use, changes no price, and nothing says so. The listed prices then apply. |
| older answer F1 | A within-band difference of exactly zero is reported as having the opposite sign, and the fact as 'more than 100%' | a false statement | by the corrections under review | confirmed | Corrected by the developer afterwards: a difference inside the bands that shows as 0.0 pts counts as zero for the wording and for the share explained. |
| older answer F2 | The new opposite-sign sentence blames the spread over volatility levels right after saying the spread is alike | a false statement | by the corrections under review | not confirmed | Not confirmed by the second reviewer. The sentence was reworded all the same when F1 and F3 were corrected: it no longer says where the overall difference comes from. |
| older answer F3 | '(volatile periods)' is still said when qualifying sessions are far less often in volatile periods, and now contradicts the new sentence beside it | a false statement | older than them | confirmed | Corrected by the developer afterwards: the kind of period is named by direction (volatile, calm, or neither). |
| older answer F4 | No test holds the fallback where the challenge treats an unreadable value as unknown | a gap in the tests | by the corrections under review | confirmed | Corrected by the developer afterwards: a test was added. |
| older answer F5 | A raw difference near zero against a small opposite within-band difference is graded as a high regime dependence | minor | older than them | confirmed | Left as it is: when the raw difference is close to zero, the older lab's challenge can grade this finding as high. |

## 6. The review of the corrections made after review 5 (`wf/7_second_review_of_the_last_corrections.js`)

The same arrangement, on the developer's corrections of what review 5 had found. Run on 2026-12-06 from 05:55 to
06:00: 4 agents, 341,666 tokens. One of the findings (`older answer F1`) was again a defect brought in by the correction
under review.

6 findings, 6 confirmed by the second reviewer.

| finding | what it says | kind | introduced | second reviewer | what was done |
| --- | --- | --- | --- | --- | --- |
| limits F1 | A readable table whose entry for the model is in another form (dict, '$100', a triple, a mistyped key) still lets a call through that the stored price would refuse | fails open | older than them | confirmed | Left as it is. An entry of the stored table that is there for a model and cannot be used (an object, text with a currency sign, three numbers) is costed at the price used for an unlisted model, $15 and $75 per million tokens, or at the listed price where that is higher, and Settings names the model. If the user meant a price above that, the limit is reached later than they meant. An entry whose key names no model in use changes nothing and is not named. To refuse every hosted call on any such entry would change the rule the second round made and tested, and that was not done here. |
| limits F2 | No test holds that a non-empty object stored as text is read | a gap in the tests | older than them | confirmed | Corrected by the developer afterwards: the test of a valid stored price runs with the table stored both ways. |
| limits F3 | In the new unreadable-prices state, Settings shows only that the amount used 'could not be read' and never mentions llm.prices | a false statement | by the corrections under review | confirmed | Left as it is; the second reviewer rated it minor. Settings then says that the amount used could not be read and that hosted models are not called until it can be. It does not name the setting; the message of a refused call does. |
| older answer F1 | Tolerance applied only to the within-band difference turns 'explains little' into '100% explained by WHEN these sessions occur' when the raw difference is tiny | a wrong result | by the corrections under review | confirmed | Corrected by the developer afterwards: the share is worked out from the figures as they are, and only a share above 100% that rests on a difference too small to show is brought back to 100%. Review 7 looked at this correction. |
| older answer F2 | '(volatile periods)' and 'far more often' said when, among sessions with a stored index, both groups are at 20 or more equally often | a false statement | older than them | confirmed | Left as it is. Of the 8,516 stored sessions of SPY, 4 have no value of the volatility index (QQQ: 2 of 6,974; IWM: 1 of 6,666), so on the stored history the two shares cannot differ by this. |
| older answer F3 | Raw difference shown as +0.0 pts with a within-band difference of -10 pts reads as 'opposite sign ... does not hold' and 'more than 100%' (graded high) | a wrong result | older than them | confirmed | Left as it is; the second reviewer rated it minor or a false statement, not a wrong result. With a raw difference that shows as 0.0 points the sentence is true to the letter and says little. |

## 7. The review of the one function corrected after review 6 (`wf/8_third_review_of_the_last_corrections.js`)

One reviewer and a second reviewer, on the one function the developer had corrected after review 6
(`strata.research.reasoning.volatility_explained`), as it then stood and compared with the tree before any of the
developer's corrections to it. Run on 2026-12-06 from 06:05 to 06:11: 2 agents, 166,763 tokens. The reviewer reported
that every change did what it was meant to do and was held by a test, and found no input on which the function was
wrong where it had been right before the corrections. The one finding that came with the correction is a missing test.

3 findings, 3 confirmed by the second reviewer.

| finding | what it says | kind | introduced | second reviewer | what was done |
| --- | --- | --- | --- | --- | --- |
| older answer F1 | The 'expl is not None' part of the new clamp line is held by no test; a raw difference of exactly zero reaches it | a gap in the tests | by the corrections under review | confirmed | Corrected by the developer afterwards: a test of a raw difference of exactly zero was added. That test is the only thing changed after this review, and nobody else has looked at it. |
| older answer F2 | The rounded fact and the challenge grade disagree with the sentence's branch at 60%, 25% and -25% | minor | older than them | confirmed | Left as it is: when the share explained is within half a point of 60%, 25% or -25%, the sentence follows the share as it is and the figure beside it the share rounded to a whole percent, so the two can fall on different sides of the line. In V10 as well. |
| older answer F3 | '-0%' can still be shown as the share explained | minor | older than them | confirmed | Left as it is: a share between -0.5% and 0 is written "-0%". In V10 as well. |

## What these reviews show and do not show

105 findings in seven reviews: 26, 30, 22 and 9 in the rounds made by agents, then 9, 6 and 3 in the reviews of the
developer's own last corrections. 51 of the 105 were older than the changes under review. The numbers fell, and so did
the size of what was under review each time, so the fall is not a measure of the state of the code.

Every round of corrections left something of its own for the next review to find: defects in the code in five of the
seven, and only missing tests in the follow-up round and in the last. Of the developer's three last corrections,
each a few lines long, the first two were found wrong by the review that followed them (review 5: `limits F1` and
`older answer F1`; review 6: `older answer F1`), and the third was found to lack one test. That is why the points
that remained were left and listed and not corrected: every further correction would have needed a further review.

What was left is in the last column above wherever it begins "Left as it is", and in the report's section "Changed
after the evaluation" under the same words. One thing was changed after the last review: the test that review 7
asked for (`backend/tests/test_v11_posteval_tail.py::test_a_raw_difference_of_exactly_zero_has_no_share_and_raises_nothing`).
