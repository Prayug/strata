# The corrected calculations, before and after, on the stored history

Run by the developer on 2026-12-06 (local time). "Frozen" is the copy of `backend/strata` the evaluation ran on (its
170 files checked against `../results/frozen_code_files.sha256` with `shasum -a 256 -c`: 170 OK). "Current" is the
repository after the corrections. The runs on the frozen copy of parts 1 to 4 were made between 01:02 and 01:17, after
the first corrections. Every run on the current code was made again between 06:25 and 06:28, after the last change to
the code (06:11), and the figures below are those of that last run; where a text changed between the two runs, both
are given. Parts 6 and 7 were run on both copies in that last run. Every run read the stored market history only
(`STRATA_OFFLINE=1`, a data folder holding nothing but a link to the market store) and wrote its results to a scratch
folder.

## 1. An exit by the clock at the closing minute: the engine and the independent re-pricing

One configuration, the one of the evaluation's turn `avery/av-22#3` (`inputs/clock_exit_1300.json`): a same-day SPY
at-the-money call, one contract, bought at 10:00 New York time and sold at the exit time, every session from
2024-01-18 to 2026-11-27, priced on recorded option trades. Only the exit time is varied. 711 trades in every run.

`scripts/engine_and_repricing.py <configuration> <exit time> <output>` runs the engine (`strata.engine`) and the
re-pricing (`strata.research.reference_options`) and compares them session by session; `engine_and_repricing.json`
holds the figures.

| exit time | frozen engine | frozen re-pricing | sessions on which they differ | current engine | current re-pricing | sessions on which they differ |
| --- | --- | --- | --- | --- | --- | --- |
| 13:00 | -1,221.26 | -518.30 | 7 | -384.30 | -384.30 | 0 |
| 14:00 | +3,580.70 | +3,580.70 | 0 | +3,580.70 | +3,580.70 | 0 |
| 15:59 | -2,718.65 | -2,718.65 | 0 | -2,718.65 | -2,718.65 | 0 |
| 16:00 | +374.50 | -4,727.65 | 703 | -8,554.34 | -8,554.34 | 0 |
| 16:05 | -8,554.34 | -8,554.34 | 0 | -8,554.34 | -8,554.34 | 0 |

How the frozen engine closed the trades: at 13:00, 704 by the clock and 7 exercised (the seven sessions that close at
13:00: 2024-07-03, 2024-11-29, 2024-12-24, 2025-07-03, 2025-11-28, 2025-12-24, 2026-11-27); at 16:00, 7 by the clock
(the same seven sessions, where the exit lands on the early close), 379 exercised and 325 left to expire. In every
other run all 711 were closed by the clock.

Sessions whose trade the correction changed: at 13:00 the seven early closes, in the engine and in the re-pricing; at
16:00, 704 sessions in the engine and 688 in the re-pricing; at 14:00, 15:59 and 16:05 none on either side.

One trade of the 15:59 run was valued at the close on a full session: on 2026-11-05 the 754 call has no print from
15:59 on. Both calculations settled it at the close (the stored daily close of SPY that day is 733.00, below the
strike, so the contract ended out of the money), and both give -$278.65 for the trade. (These are from the
trade-by-trade output of `scripts/engine_and_repricing.py` at 15:59 on the code as it is now; `engine_and_repricing.json`
keeps only the totals. The contract's last stored print that day is at 15:48.)

The rule both now follow at the closing minute: an expiring contract closed at the closing instant is valued at its
intrinsic value against the underlying's last price. Against the contract's own last trade (what the frozen
re-pricing took for a 16:00 exit) that value is within 5 cents on 394 of the 711 sessions, within 25 cents on 641,
more than a dollar away on 3, and at most 2.74 away.

## 2. The older path's check of an exit "at the close"

The older path compiles an exit "at the close" as a time exit at 16:00 (`strata/ai/draft.py`), and its check
(`strata.research.verify.backtest`) asked the re-pricing for 15:55. The same configuration with its exit at 16:00,
checked as a draft whose exit is "close" (`scripts/older_path_close_check.py`):

| | the engine | the check |
| --- | --- | --- |
| frozen | +374.50, 711 trades (379 exercised, 325 left to expire) | "An independent re-pricing matched 8 of 711 trades; 703 trade(s) priced differently" (the re-pricing at 15:55: -2,486.65) |
| after the two corrections of part 1, before this one | -8,554.34, 711 trades | "An independent re-pricing matched 11 of 711 trades; 700 trade(s) priced differently" (the re-pricing at 15:55: -2,486.65) |
| after this one (the check asks for 16:00, the exit that was run), at 01:17 | -8,554.34, 711 trades | "Re-priced independently from the stored option prints: all 711 trades and the -$8,554.34 total are the same." |
| the code as it is now, at 06:26 | -8,554.34, 711 trades | "Re-priced independently, with the entries priced from the stored option prints: all 711 trades and the -$8,554.34 total are the same. Each exit at the close was valued in both calculations by the application's rule (the contract's intrinsic value against the underlying's last price), not from an option print, so their agreement on the exits checks the arithmetic and not that rule." |

So an answer of this kind was reported as a disagreement on the frozen code, and would have stayed one after the
corrections of part 1 alone: the check was asking about another exit time than the one that was run. The text of the
third row was itself found untrue by the first review: at the close both calculations value the contract by the same
rule and read no option print, so their agreement there is by construction. The last row is the text after that
correction.

## 3. The plan compiler: "at the close, N sessions later"

The plan of the evaluation's turn `emery/em-20#1` (`inputs/close_exit_21_sessions_later.json`), run with
`python -m strata.plan --results-dir <scratch> run <plan>`:

| | status | trades | net result |
| --- | --- | --- | --- |
| frozen | withheld: the check "exits" failed on 1 of 274 trades | 274 | not given (unconfirmed: -66,115.83) |
| current | confirmed | 274 | -66,113.89 |

One trade differs between the two runs: entered 2024-06-03 at 16:00, it closed on 2024-07-05 at 16:00 at -242.04 in
the frozen run and closes on 2024-07-03 at 13:00 at -240.10 now. The other 273 are identical.

## 4. A withheld result: what its headline says

The plan of the evaluation's turn `devon/dv-08#1` (`inputs/open_across_partial_sessions.json`), run the same way. It
is withheld in both runs, as it should be: the engine defect behind it was not corrected. The stored record's trades
(109) and its unconfirmed figures are the same in both runs; the failed checks are "late_exits", where 1 of the 57
exits it checked failed, and "missed_exits", 1 of 108.

Frozen headline:

> Withheld: 2 checks of this backtest failed, so no figure is given. The first: late_exits (19 of 57 time exits filled
> after the plan's time (a leg had no recorded price at that minute) but within the session; a time exit later than the
> session's close fails, and so does a target, a stop or an exit on the underlying filled on a later session than the
> one it was decided on, or never filled before an option of the position expired on a later session.).

Headline after the first corrections (01:17):

> Withheld: 2 checks of this backtest failed, so no figure is given. Failed: "late_exits": 1 of 57 checked failed;
> "missed_exits": 1 of 108 checked failed. What each check found, with the values it compared, is in the result's
> technical details (for an AI client: check.checks in the stored record); none of those values is an answer.

Headline of the code as it is now (06:27):

> Withheld: 2 checks of this backtest failed, so no figure is given. Failed: "late_exits": 1 failed (about 2% of those
> checked); "missed_exits": 1 failed (under 1% of those checked). What each check found, with the values it compared,
> is in the result's technical details (for an AI client: under `unconfirmed` in the result); none of those values is
> an answer.

Why the second headline was changed again: the number of items a check looked at is a figure of the withheld
calculation (here 57 exits by the clock and 108 trades), and for some checks it is the record's own number of trades.
It is one of the values a withheld result must not state outside the one place kept for them, and the first review
found a model could repeat it as a figure of the result. The headline now gives how many items failed and their share
of those checked, in words. The counts are with the other unconfirmed values: under `unconfirmed` in a tool result,
and below the line "TECHNICAL DETAILS" on the command line.

## 5. The MCP server's self-test

`python -m strata.mcp_server --self-test --data-dir <sandbox> --results-dir <a folder that did not exist>` on the
current code (06:27): a real MCP client connected, 14 tools listed, one study run and confirmed (SPY: on 4,459 of
8,516 sessions, 52.4%, the close is above the open), a wrong plan refused ("'average' is not a type of measure. Did
you mean 'statistics'?"), a credential planted in the environment not found in any tool result, exit 0. The folder was
created and holds that one result; the repository's `data/plan_results` does not exist.

## 6. A study on the older path with more qualifying sessions than its stored list keeps

Found by the review of the first repairs, not by the evaluation. `scripts/capped_study.py <output>` runs one study
through the older lab: SPY's daily sessions, the previous session's return above -3%, a target of +0.3% and a stop of
-0.3% from the open. 8,409 sessions qualify; 2,073 of them are ambiguous (target and stop inside one bar), so 6,336
have a known outcome, and on 2,812 the target came first. The stored result lists the most recent 4,000 qualifying
sessions. Run on both copies at 06:27:

| | the tree as evaluated | the code as it is now |
| --- | --- | --- |
| the stored result keeps every qualifying session | no: the 4,000 listed | yes: the 4,000 listed and a compact list of all 8,409 |
| the answer's first line | "Taken alone the average result is above zero (likely between +$0.43 and +$0.46 per trade, ...)": the wording for a backtest, on a study | "The outcome happened on 2,812 of 6,336 qualifying sessions whose outcome is known (2,073 more were ambiguous: target and stop inside one bar), 44.4% (95% range 43.0% to 45.7% of such sessions, with whole weeks resampled, as sessions close in time are not independent), against a baseline rate of 44.4% of 6,383 sessions." |
| the check "enough sessions" | "3620 qualifying sessions in 829 separate weeks" | "6336 of the 8409 qualifying sessions have a known outcome (2073 ambiguous); those 6336 fall in 1698 separate weeks" |
| the test against the baseline | p = 0.9451 with whole weeks resampled (0.9318 treating sessions as independent), on the listed sessions | p = 0.9672 treating sessions as independent (0.9651 with whole weeks resampled), on all of them |
| the earlier 70% of the history | "44.0% of 1100" | "44.3% of 3816" |
| the answer to "how much is explained by volatility?" | "Qualifying sessions are spread over volatility levels much like other sessions (25% versus 33% with the index at 20 or more)"; the qualifying sessions not in the list were counted among the other sessions | "Qualifying sessions happen in high volatility far less often than other sessions do (28% of them have the volatility index at 20 or more, against 100% of other sessions). Overall the outcome is -0.3 pts more frequent on qualifying sessions. Comparing only sessions inside the same volatility band, the difference averages +3.2 pts. Inside the volatility bands the difference has the opposite sign from the overall one: the overall difference does not hold when sessions at similar levels of volatility are compared." |

The verdict is the same in both ("Not distinguishable from the baseline"). The 3,620 of the frozen run are the
sessions among the listed 4,000 whose outcome is known (1,100 and 2,520 in its split of the history). The first line
of the frozen run is also the defect of the evaluation's turn `avery/av-21#5` (the wording for a backtest on a
study).

## 7. The spending limit, with stored settings that cannot be used

Found by the reviews, not by the evaluation. `scripts/spend_guard_probe.py` is a test file that asserts nothing: it
stores a setting, records use, asks the guard, makes one call to a hosted model through the application's own
function with the provider's transport replaced by a recorder, and prints what happened. Nothing leaves the machine.
It was run from the `backend` folder of each copy with the test files of now (`pytest -s`), at 06:27; on the copy as
evaluated a second test in the same run hashed the 170 files of the code under test.

With a limit of $5 and use worth $8 at the listed price:

| what is stored | the tree as evaluated | the code as it is now |
| --- | --- | --- |
| nothing else | refused, nothing sent | refused, nothing sent |
| a price `[nan, nan]` for the model | amount spent: not a number; let through, sent | costed high ($30.00); refused |
| a price `["nan", "nan"]` | amount spent: not a number; let through, sent | costed high; refused |
| a price `[-100, -100]` | amount spent: -$199.9998; let through, sent | costed high; refused |
| a limit `"inf"`, the number infinity, or `"1e999"` | limit: infinity; let through, sent | limit counts as none set (0); refused |
| a limit `"nan"` | limit 0; refused | limit 0; refused |

With a limit of $5 and use worth $4 at the listed price (one million tokens in of the model):

| the stored table of prices | the tree as evaluated | the code as it is now |
| --- | --- | --- |
| none | $4; let through, sent (as it should be) | $4; let through, sent (as it should be) |
| a table that prices the model at $100 and $500 per million, stored as text | $100.0001; refused | $100.0001; refused |
| the same text with a comma too many | set aside: $4; let through, sent | the amount cannot be worked out ("the stored prices for hosted models (the setting llm.prices) could not be read"); refused |
| a list `[100, 500]` where a table belongs | set aside: $4; let through, sent | the same message; refused |
| the text `not a table` | set aside: $4; let through, sent | the same message; refused |

With a limit of $5 and use worth $8 at the listed price, and the record of use then made unreadable (the function
that reads it raises "database is locked"). This probe was added to the script after the report's statements were
checked against their sources, because a reviewer's finding of the first round (review 1, "limits and machine F3")
had been corrected without a run against the code as evaluated; it was run the same way at 06:48:

| the record of use | the tree as evaluated | the code as it is now |
| --- | --- | --- |
| readable | $8; refused, nothing sent | $8; refused, nothing sent |
| locked | amount spent: $0.00; let through, sent | the amount is unknown ("the record of hosted-model use could not be read"); refused, nothing sent |

"Sent" means sent to the recorder. No provider key is stored in this installation, and no hosted call was made.

## 8. Figures in the report that are the reviewers' and were not run again by the developer

- The execution log of the older lab, on the 711 trades of part 1 sold at the 16:00 close: the value at the close
  differs from the contract's last stored print on 695 of 711 trades (median 0.04), and the log reported those as
  "stored bar differs". From the second reviewer of the first review (closing minute) and the review of the repairs
  (compiler and engine record R2), `reviews.md`. The log no longer makes that comparison for an exit valued by rule.
- The sentences of the volatility answer quoted in the report with "1181%": from the re-check of the follow-up round
  (older study F1), `reviews.md`, on the study of part 6 at the state of the code then. Part 6 shows what that study's
  answer says now.
