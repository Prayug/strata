# What the work took, in tokens

Counted from the desktop application's own records of the session: with every model reply it keeps the usage the model
reported. `scripts/session_tokens.py` sums that over the developer's own conversation and over every agent, counting
a reply once by its message id, from the moment the V11 brief was given (2026-12-04 00:28, local time) to the moment
of the count (2026-12-06 11:57, after the report's facts had been checked and the corrections checked again; the
developer's last replies, which wrote this file into the report, appended the last entry of the scoring log and handed
the report over, came after the count and are not in it). The records are the application's files and are not in the
repository, so the count cannot be made again from the repository alone.

**Nothing was billed by the token.** The session ran on the user's Claude plan. No paid API call was made by the
application or by the developer.

| | agents | model replies | tokens in, not cached | written to cache | read from cache | tokens out |
| --- | --- | --- | --- | --- | --- | --- |
| the developer's own conversation |  | 4,676 | 9,488 | 17,407,593 | 1,112,080,614 | 6,405,200 |
| an agent started on its own | 1 | 49 | 98 | 249,899 | 8,082,037 | 37,224 |
| the agents of the 122 runs of agents | 1,442 | 24,674 | 49,370 | 109,685,066 | 2,754,228,326 | 22,184,118 |
| all | 1,443 | 29,399 | 58,956 | 127,342,558 | 3,874,390,977 | 28,626,542 |

The agents of the runs include the 59 that played the assistant and the 57 that played the users in the `tools-claude`
run of the evaluation (`../results/after_tally/tools_claude_tokens.md`), the authors of the questions, the judges, the
agents that made the reference calculations, every agent that wrote, corrected or reviewed code, and the readers that
checked the report.

By model. Each reply's record states how long what it wrote to the cache is kept, 5 minutes or an hour, and the two
are priced differently, so they are counted apart:

| model | model replies | tokens in, not cached | written to cache, kept 5 minutes | written to cache, kept 1 hour | read from cache | tokens out |
| --- | --- | --- | --- | --- | --- | --- |
| `claude-fable-5-2` | 5,692 | 11,524 | 6,273,485 | 17,407,593 | 1,296,396,725 | 9,411,640 |
| `claude-opus-5-5` | 23,696 | 47,432 | 103,661,480 | 0 | 2,577,994,252 | 19,214,902 |

(11 further records carry no model and no tokens: they are the application's own notices.) The developer's
conversation ran on `claude-fable-5-2`, and everything it wrote to the cache is kept an hour. The agents ran on
`claude-opus-5-5`, except the 23 agents of the first three runs (2026-12-04, 00:48 to 01:42 local time), which ran on
the conversation's model: the six authors of the questions, nine that mapped the existing code and traced V10's audit
findings, six that tried the plan language and two that were set to write the two study calculators. Everything the
agents wrote to the cache is kept 5 minutes.

## What it would cost at list price

For comparison only: nothing was billed by the token. The list prices are those of the Claude API reference bundled
with the client (version 2.1.335, `shared/models.md` and `shared/prompt-caching.md`, read on 2026-12-06), in dollars
per million tokens. Claude Fable 5.2: $8 in and $40 out, a cache read $0.20, a cache write $10 when kept 5 minutes and
$16 when kept an hour. Claude Opus 5.5: $4 in and $20 out, a cache read $0.20, a cache write 1.25 times the input
price when kept 5 minutes ($5) and 2 times when kept an hour ($8).

| at list price | tokens in, not cached | written to cache, kept 5 minutes | written to cache, kept 1 hour | read from cache | tokens out | all |
| --- | --- | --- | --- | --- | --- | --- |
| `claude-fable-5-2` | $0.09 | $62.73 | $278.52 | $259.28 | $376.47 | $977.09 |
| `claude-opus-5-5` | $0.19 | $518.31 | $0.00 | $515.60 | $384.30 | $1,418.39 |
| both | $0.28 | $581.04 | $278.52 | $774.88 | $760.77 | $2,395.48 |

This is an estimate from token counts, not a measured cost. An earlier count (06:33 on 2026-12-06) gave a figure for
the Opus share only, as a range from $1,183.40 to $1,458.76, because it did not read from the records which price of
a cache write applied, and gave none for the conversation's model, whose list price had not been looked up. Since
every agent's cache writes are of the 5-minute kind, the lower figure was the right one at that count; the same holds
for the range `../results/after_tally/tools_claude_tokens.md` gives for the `tools-claude` run ($36.72 to $46.05, 16.5
to 20.7 cents a turn): the lower end applies.

## The rounds after the evaluation

`scripts/round_tokens.py` counts the same way for one run of agents at a time.

| run of agents | agents | model replies | tool calls | written to cache | read from cache | tokens out | the application's "subagent tokens" |
| --- | --- | --- | --- | --- | --- | --- | --- |
| The first corrections: four gaps (the bound on stored results, what an answer says was checked, the spending limit shown, browser tests of four states), each written, reviewed and repaired | 12 | 243 | 275 | 1,020,265 | 20,907,190 | 198,438 | not kept; the sizes of the conversations at their end sum to 1,248,335 |
| The first corrections of calculations and wordings (the engine, the re-pricing, the plan compiler, the withheld headline, a study's wording), each written and reviewed, two repaired | 12 | 371 | 406 | 1,102,780 | 33,662,333 | 259,883 | 1,331,824 |
| A review of everything changed up to then | 10 | 390 | 411 | 1,704,062 | 44,040,036 | 302,479 | 1,369,068 |
| Repairs | 6 | 275 | 304 | 877,911 | 37,385,508 | 273,615 | 1,043,465 |
| A review of the repairs | 10 | 414 | 434 | 1,853,089 | 56,524,256 | 338,482 | 1,580,940 |
| A second round of corrections, each group checked again | 14 | 696 | 730 | 2,738,461 | 103,664,360 | 633,772 | 2,590,711 |
| A follow-up round, checked again the same way | 8 | 407 | 425 | 1,587,251 | 54,881,656 | 319,900 | 1,404,020 |
| A review of the developer's own corrections | 4 | 60 | 60 | 283,724 | 4,300,575 | 56,495 | 349,320 |
| A second review of the same kind | 4 | 45 | 45 | 276,088 | 3,161,395 | 50,403 | 341,666 |
| A third review, of one function | 2 | 26 | 26 | 166,741 | 1,726,764 | 31,120 | 166,763 |
| all ten | 82 | 2,927 | 3,116 | 11,610,372 | 360,254,073 | 2,464,587 | |

Every reply of these agents came from `claude-opus-5-5`.

## The checks of the report

Counted the same way, for the runs of readers that checked the report and the user documents against the code and the
evidence (they changed nothing; the developer made the corrections). The times are local, month and day first, from
the agents' records:

| run of agents | from, to | agents | model replies | tool calls | written to cache | read from cache | tokens out | the sizes of the conversations at their end, summed | the application's "subagent tokens" |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Check 1: every statement against the source named for it | 12-06 06:35 to 06:42 | 7 | 434 | 453 | 1,362,199 | 67,049,865 | 242,645 | 1,559,703 | 1,559,756 |
| Check 2: the corrections made after check 1, four sections read in full, and the report read whole | 12-06 07:15 to 07:22 | 7 | 413 | 428 | 1,049,520 | 54,326,243 | 210,253 | 1,248,080 | 1,248,131 |
| Check 3: every section read slowly, and the corrections made after check 2 (two runs) | 12-06 07:36 to 07:49 | 15 | 880 | 902 | 2,465,299 | 130,509,351 | 534,380 | 2,928,197 | 2,928,291 |
| Check 4: the corrections made after check 3, and the report read whole | 12-06 08:19 to 08:27 | 8 | 525 | 539 | 1,335,972 | 74,863,823 | 284,209 | 1,567,625 | 1,567,674 |
| Check 5: the corrections made after check 4, the evidence added with them, and the report read whole | 12-06 09:04 to 09:15 | 8 | 456 | 467 | 1,138,309 | 57,109,873 | 299,742 | 1,371,250 | 1,371,308 |
| Check 6: the corrections made after check 5, the evidence made again, and the report read whole | 12-06 09:39 to 09:45 | 6 | 290 | 302 | 820,387 | 35,951,624 | 199,598 | 986,774 | 986,810 |
| Check 7: the corrections made after check 6, and the report read whole | 12-06 10:03 to 10:11 | 5 | 224 | 234 | 723,044 | 30,157,294 | 158,670 | 856,154 | 856,194 |
| Check 8: the corrections made after check 7, and the report read whole | 12-06 10:20 to 10:27 | 3 | 151 | 157 | 501,591 | 22,258,294 | 97,050 | 568,147 | 568,182 |
| Check 9: the corrections made after check 8, and the report read whole | 12-06 10:42 to 10:50 | 3 | 168 | 173 | 509,848 | 27,344,856 | 102,243 | 576,404 | 576,416 |
| Check 10: the corrections made after check 9, the report read whole, and the figures of the summary and of the results recomputed | 12-06 10:55 to 11:04 | 3 | 197 | 202 | 582,176 | 35,587,944 | 124,253 | 648,732 | 648,751 |
| Check 11: the corrections made after check 10, and the figures of the other sections and of the appendix recomputed | 12-06 11:13 to 11:22 | 4 | 322 | 330 | 772,747 | 51,934,330 | 161,934 | 872,580 | 872,608 |
| Check 12: the corrections made after check 11, and the draft of the last entry of the scoring log | 12-06 11:35 to 11:44 | 4 | 258 | 262 | 614,419 | 34,020,581 | 152,888 | 714,252 | 714,299 |
| all 12 checks | | 73 | 4,318 | 4,449 | 11,875,511 | 621,114,078 | 2,567,865 | 13,897,898 | 13,898,420 |

Every reply of these agents came from `claude-opus-5-5`.

## The runs whose tokens the appendix gives

The report's appendix gives "subagent tokens" for some runs of agents whose figure the scoring log did not record
when they ended. Those figures are the sums below, made afterwards from the agents' records in the way the
application makes its figure (the last column). The times are local, month and day first, from the agents' records;
they are those of the agents' work, which the log's entry on a step follows.

| what the run was | from, to | runs | agents | model replies | tool calls | read from cache | tokens out | the sizes of the conversations at their end, summed |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| The second review of the scoring tools | 12-05 14:22 to 14:32 | 1 | 7 | 270 | 287 | 32,498,549 | 354,186 | 1,196,422 |
| The first round of corrections to the scoring tools | 12-05 14:59 to 15:45 | 1 | 10 | 464 | 500 | 74,031,033 | 773,377 | 2,214,891 |
| The second round of corrections | 12-05 16:01 to 17:10 | 1 | 10 | 539 | 579 | 98,321,791 | 889,445 | 2,253,097 |
| The third round of corrections | 12-05 17:24 to 18:30 | 1 | 10 | 641 | 739 | 118,047,313 | 760,728 | 2,284,259 |
| The check of the first reference set by hand | 12-05 18:47 to 18:56 | 1 | 4 | 122 | 128 | 13,400,460 | 157,260 | 606,277 |
| Practice trials 1 and 2 of the calculators' separation | 12-05 19:29 to 19:40 | 4 | 22 | 209 | 260 | 13,690,549 | 174,134 | 1,759,566 |
| The reconciler tried on the second trial's practice questions | 12-05 19:43 to 19:44 | 1 | 1 | 9 | 17 | 593,952 | 6,776 | 101,988 |
| The second round of calculators | 12-05 19:43 to 19:58 | 8 | 73 | 906 | 1,161 | 66,274,544 | 934,711 | 6,522,638 |
| The reconcilers | 12-05 20:02 to 20:04 | 1 | 7 | 101 | 161 | 8,602,516 | 75,822 | 855,000 |
| Practice trial 3 (the judges' and the comparers' conditions, the whole order run to its end) | 12-05 20:17 to 20:30 | 9 | 53 | 634 | 942 | 49,472,639 | 559,886 | 5,861,875 |

Every reply of these agents came from `claude-opus-5-5`. No such sum was made for the first review of the scoring
tools.

## What "subagent tokens" means in the scoring log and in the report

Where the scoring log or the report gives the tokens of a run of agents as one number, that number is the one the
desktop application reported when the run ended, or, where that report was not recorded (the first of the rounds
after the evaluation, and the runs of the table before this part), the sum made the same way afterwards from the
agents' records. Held against the agents' own records the application's figure is the size of each agent's
conversation at its last reply (everything sent to the model that time, cached or not), summed over the agents: for
the nine rounds after the evaluation where both are known the two differ by less than 0.02% (the largest difference
is 0.012%), and for the 12 checks of the report by at most 0.007%. It is a measure of how much each agent
had read by the end. It is not the number of tokens the models processed: an agent sends its whole conversation again
with every reply, mostly from cache, so the tokens read from cache are many times that figure, as the tables show.
