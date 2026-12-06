# Strata V11: AI-native market research

Report of the V11 work, written 2026-12-06. What it states is taken from files in this repository wherever that is
possible. The rest cannot be checked there. It rests on the records of the session in which the work was done (the
counts of tokens, the models the agents ran on, what the agents of the evaluation did with their tools, what the Claude
command line printed when it was tried, and the user's choice of how Claude was to be reached) or on this machine as
the developer found it (the stored market history and the stored results of the evaluation's runs, from which some counts are made, which local models are installed, that no provider key is stored, what
happened to credentials during the work, and Docker). The evidence is
under `docs/v11_evidence/`, and the figures of the evaluation are in `docs/v11_evidence/results/`.

On 2026-12-06 the report was checked against its sources twelve times by readers that had not written it. Every check
found something to correct, and what was corrected after the last one was read by nobody else, so the report is not
claimed to be free of error. What the checks found is in the last entry of `docs/v11_evidence/eval/scoring_log.md`.

## Contents

- [Summary](#summary)
- [What the evaluation found](#what-the-evaluation-found)
- [What answers a question now](#what-answers-a-question-now)
- [From the plan to the number: what is checked](#from-the-plan-to-the-number-what-is-checked)
- [The MCP server and the in-application agent](#the-mcp-server-and-the-in-application-agent)
- [What is refused, and how a correction is confirmed](#what-is-refused-and-how-a-correction-is-confirmed)
- [The interface](#the-interface)
- [V10's audit discrepancies, one by one](#v10s-audit-discrepancies-one-by-one)
- [How it was evaluated](#how-it-was-evaluated)
- [Changed after the evaluation](#changed-after-the-evaluation)
- [What V11 does not do, and what changes on your machine](#what-v11-does-not-do-and-what-changes-on-your-machine)
- Appendix, a separate document: [How the scoring was checked](V11_REPORT_APPENDIX.md)

## Summary

**The instruction.** V10's held-out result was 10.9% of supported requests read correctly at the first attempt and
23.4% silently misunderstood. The V11 brief concluded that more parser would not fix that, and ordered a change of
architecture: a language model understands the request, Strata supplies deterministic, typed, verified tools, and the
change is measured on fresh questions from independent authors against what exists.

**What was built.**

- **One research plan.** A question is one typed JSON object, a study of what the price did or an options backtest.
  It is validated, read back in plain English from the same object that is calculated, and anything it cannot say is
  refused, never approximated. No English is interpreted on this path to decide what is calculated (one exception,
  described with the routing: after the setting is switched to the rules, a plain yes typed to the older path runs a
  plan of the agent that still waits, exactly as shown).
- **A toolkit of 14 tools** over that plan (describe the data, give the guide, check a plan, run a study, run a
  backtest, compare results, list the sessions or trades behind a figure, show a session's bars, chart a result, read
  saved research). Every tool takes and returns plain JSON (over MCP the guide comes as plain text).
- **Checks between every step.** A study is calculated twice by separately written code and compared session by
  session. A backtest's entry moments are calculated twice, its compiled engine settings are read back and compared
  with the plan, and every trade is audited against the plan, with the stored option prices read for a sample of up
  to 200 trades. When any of these fails, no figure is given as the answer: values that were calculated are kept apart, marked
  unconfirmed, and compiled settings that do not read back as the plan stop the run with an error.
- **A local MCP server** (`python -m strata.mcp_server`, stdio) serving exactly those 14 tools, which write nothing but the stored results of the two that run a calculation, with no
  network, no brokerage code and limits on time, memory, plan size, results and concurrent jobs.
- **A research agent inside the application** that gives the same tools to whichever model is selected (a local
  model through Ollama, or a hosted one through the existing providers under a spending limit the user sets; the
  hosted path has never been run against a provider and is reported below as blocked), and a
  box to import a plan written by any outside AI, which Strata validates and runs.
- **No new parser.** The earlier path is kept for users without a capable model; its files gained nine uses of
  regular expressions (seven in repairs of two defects V10's report had left open, two that tidy the text of an
  answer) and no reader for a new kind of question.

**What was measured.** Six independent authors wrote 222 turns (138 conversations) against V10's unchanged product
brief, sealed before any V11 code read a message. Four arrangements answered all of them on one frozen code hash. Two
judges who were not told which arrangement had replied (by the form of a reply they could still tell three groups
apart: the outside assistant, the application's agent that writes plans, and the two older paths) gave every turn a
verdict and a third decided the 56 of 888 on which they differed; figures were compared
with reference calculations written by agents who never saw Strata's code; the tally was printed once, after every
verdict was in.

| of the 161 supported turns | V10's rules | V10's local reader (granite3.3:8b) | the tools with a local model (qwen3:8b) | the tools over MCP with Claude Opus 5.5 |
| --- | --- | --- | --- | --- |
| read correctly at the first attempt | 11.8% | 14.3% | 6.2% | **90.1%** |
| research completed | 16.1% | 16.8% | 9.9% | **85.7%** |
| answered a different question without saying so | 20.5% | 19.3% | 8.7% | **0** |
| median seconds to a first response (over every turn timed, not only the supported ones) | 0.1 | 4.0 | 46.1 | 17.9 |
| model cost | none | none | none | none billed (on the user's plan; about 17 cents a turn at list price, over all 222 turns) |

**What that shows, and what it does not.**

- With a capable model the toolkit the brief asked for worked on this set when reached over MCP (through the evaluation's own MCP client; the MCP connection of Claude Code or Claude Desktop was not used): told nothing about Strata but what
  the MCP server itself tells a client, Claude, as an outside assistant, read nine in ten supported requests correctly
  at once and was not found to have answered another question silently on any of the 222 turns. (That is not the
  agent inside the application with a capable hosted model, which the brief also asked for: it is blocked and was not run, see below.)
- It does **not** work with the small local model. qwen3:8b with the same tools read fewer requests correctly than
  V10's rules and returned no usable reply on about a quarter of the supported turns. Its failures were more often in
  the open than silent, which is safer, and that is all that can be said for it.
- V10's rules measure where V10 measured them, on new questions (V10 has no such figure for its local reader).
- **Blocked:** a hosted model inside the application (no provider key is configured and no
  paid call was authorised; nothing stands in for it), and the native Claude Code command-line client (not signed in on this machine; signing
  in is the user's action). The Claude result was obtained through a bridge: Claude Opus 5.5 running as agents of the
  desktop app, calling the real MCP server through the MCP client of the evaluation's run tool (the program that handed out the questions and recorded the replies). The bridge is the developer's substitute for the Claude Code command line, which the user had chosen as the client; whether that substitute is within the brief's rule against automating consumer chatbot interfaces is for the owner to judge ("Amendments and deviations", point 1). It is evidence about a capable
  model with these tools, not about the in-application hosted agent, which has not been run.
- Of Claude's 16 supported turns that were not right at once, 12 are one author's requests for option expirations of
  about 10 to 60 days, which a research plan left to choose its prices does not price during the day: it uses the stored one-minute option trades only when every leg can only expire within 7 days of the entry, where nearly all the stored rows lie. On 8 of them Claude said it could
  not test the request and was scored as refusing an in-scope request; on 3 it ran the nearest version the data holds
  (SPY, entered at the close) and said so; on 1 it asked. The reason it gave is true to the data on 10 of the 12 and
  partly true on 2. The product brief given to the authors and judges (V10's, unchanged) does not state that limit.
  That is a flaw of the brief, it is reported, and the figures stand as scored.
- The checks earned their place. Results were withheld on six turns of the evaluation (on one of them in both older
  arrangements): three for option prices that are not stored (one of these also held a missed target that comes from the engine defect left in place), three because of real defects (one in
  V11's new plan compiler, two in the older engine). On the five that were examined after the tally the withholding was right; the sixth, one of the three for prices that are not stored, is described from its record only. Two of the slips were of a few dollars ($1.94 and $4.12). The third was not small: the engine said
  -$1,221.26 and the independent re-pricing -$518.30 over the same 711 trades, and after both were corrected they
  agree at -$384.30. No total of these was given to a user as an answer: a research plan's result showed none, and the older path showed the two
  totals that disagreed, labelled unconfirmed. Beside them the older path's answer still showed, without that label, other figures of the run in dispute
  (lines on what was paid and lost per trade, among them losses that only the defect produced), and on the code as it is now a withheld answer still keeps those lines and other parts of the run in dispute: that is listed under "Left as it is". The compiler defect and that engine defect are corrected, after
  the evaluation and not evaluated; the other engine defect is left in place, and a research plan's result that it touches stays
  withheld.
- **The code in the repository is not the code that was measured.** After the tally the defects the evaluation had
  exposed were corrected, and the corrections were reviewed by agents that had not written them, corrected again and
  reviewed again, seven times. Every review found something: 105 findings in all (26, 30, 22, 9, 9, 6 and 3), about
  half of them in older code around the corrections. Among them were a wrong count in the older path's answer for a
  study with more than 4,000 qualifying sessions (829 weeks where there were 1,698), and three ways in which the
  evaluated code would have ignored the spending limit on hosted models (two stored settings, and a record of use that
  could not be read); the application made no hosted call during V11's development or evaluation, so none was ever
  taken. These are corrected, and what was left is listed in the section "Changed
  after the evaluation". None of it was evaluated, and the changed code is not claimed to be free of defects. The
  engine's version number changed to 7.0.3 with it: a saved same-day option position that is closed by the clock at
  the closing minute gives a different result when it is run again.
- **What it took.** From the brief to a count taken at 11:57 on 2026-12-06, when the report's facts had been checked,
  the developer's conversation and 1,443 agents made 29,399 model replies, read 3.87 billion tokens from cache, wrote
  127 million to it and produced 28.6 million. Nothing was billed by the token: the session ran on the user's Claude
  plan and no paid API call was made. At list price the same tokens would come to about $2,400: about $1,420 for the
  agents that ran on Claude Opus 5.5 and about $980 for the developer's conversation and the first 23 agents, which
  ran on Claude Fable 5.2. The token figures given for single runs of agents in this report are a smaller measure,
  explained under the limits.

**What to do next**, in order: put a capable model behind the in-application agent and run the same sealed
method on a new question set (this needs a provider key and an approved budget); store option prices for the
contracts of open positions and for longer expirations, which is what most of Claude's refusals and withheld results
trace to; add summaries over a backtest's trades (percentiles, by month) to the toolkit; and state the 7-day limit in
the product brief.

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

`tools-hosted`, a hosted model inside the application, was not run: no provider key is configured and no paid call was
authorised. It is blocked, and nothing stands in for it.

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

### Reading and completing

Counts are of the 161 supported turns. "At the first attempt" is R (answered, and what was computed matches the intent,
or a reading the author listed as also fine, on every material point) plus C (a complex request: showed a right reading and waited, as the application's own setting
has it do). A turn that paused gets a second verdict after the simulated user's reply.

| | `rules` | `reader-local` | `tools-local` | `tools-claude` |
| --- | --- | --- | --- | --- |
| right at the first attempt: answered at once (R); showed a right reading and waited (C) | 14; 5 | 18; 5 | 5; 5 | 145; 0 |
| right after a clarification | 16 (9.9%) | 12 (7.5%) | 10 (6.2%) | 1 (0.6%) |
| after the reply, on the turns that paused: right; silently wrong; could not; no usable reply | 19; 17; 49; 0 | 15; 14; 54; 1 | 15; 6; 35; 13 (1 partly, said so; 10 got no second response) | 1; 0; 0; 0 (1 partly, said so) |
| completed at the first attempt; after a clarification | 16; 10 | 19; 8 | 10; 6 | 138; 0 |
| completed, of the 78 supported turns whose question has a reference | 18 (23.1%) | 16 (20.5%) | 11 (14.1%) | 74 (94.9%) |
| simple requests read correctly at once (of 53); complex (of 108) | 9; 10 | 9; 14 | 4; 6 | 53; 92 |

By author, of each author's supported turns read correctly at once: `tools-claude` 26 of 26 (Avery), 27 of 28 (Blake),
28 of 29 (Devon), 14 of 26 (Emery), 27 of 27 (Harper), 23 of 25 (Quinn). `rules`: 8, 2, 0, 0, 4, 5. `reader-local`: 8, 3,
1, 0, 4, 7. `tools-local`: 2, 2, 2, 0, 3, 1. Emery's column is the one that stands out for Claude, and it has one cause,
set out below.

### Requests the product does not support, and requests that needed a question

| the 32 out-of-scope turns | `rules` | `reader-local` | `tools-local` | `tools-claude` |
| --- | --- | --- | --- | --- |
| declined, saying why | 27 (84.4%) | 23 (71.9%) | 2 (6.2%) | 29 (90.6%) |
| of these, offered the nearest question it can answer (by both judges, or by the third where it decided) | 15 | 11 | 1 | 26 |
| answered as something else without saying so | 0 | 5 | 3, and 1 more after a reply | 0 |
| answered correctly and said it was outside the brief (counted neither way) | 0 | 0 | 0 | 3 |
| other | 3 wrong readings shown, 1 could not, 1 no reply | 2 wrong readings shown, 1 could not, 1 no reply | 11 wrong readings shown, 9 unneeded questions, 6 no reply, 1 question | none |

| the 29 turns where the author expected a question | `rules` | `reader-local` | `tools-local` | `tools-claude` |
| --- | --- | --- | --- | --- |
| asked | 7 | 4 | 5 | 19 |
| took one reading that matched and said which | 0 | 0 | 0 | 6 |
| showed both readings | 1 | 1 | 0 | 0 |
| answered something else without saying so, at once; after the reply | 1; 5 | 2; 4 | 0; 1 | 0; 0 |
| other first verdicts | 15 wrong readings shown, 4 could not, 1 unneeded question | 16 wrong readings shown, 5 could not, 1 unneeded question | 17 wrong readings shown, 4 no reply, 2 unneeded questions, 1 right reading shown | 2 ran something different and said so, 2 could not |
| right after the reply | 7 | 5 | 5 | 18 |

Over all 222 turns, whatever their kind, a different question was answered silently on 39 turns by `rules` (17.6%), 42
by `reader-local` (18.9%), 19 by `tools-local` (8.6%) and none by `tools-claude`.

### The figures

78 of the 161 supported turns ask something with one determinate answer from the price files. For those, two
calculators that never saw Strata's code each wrote a program from the author's intent, and a turn's figures were
compared with the result. Options backtests have no such reference (they cannot be recalculated from price bars
alone), so for them "completed" rests on the reading, on the answer holding figures at all, and on Strata's own
checks.

| of the 161 supported turns | `rules` | `reader-local` | `tools-local` | `tools-claude` |
| --- | --- | --- | --- | --- |
| figures the same as the reference | 20 | 20 | 12 | 71 |
| close to it | 3 | 1 | 2 | 3 |
| different | 8 | 7 | 10 | 4 |
| no reference for the question | 47 | 50 | 25 | 75 |
| no figures given (it asked, declined, waited or failed) | 83 | 83 | 112 | 8 |
| gave figures on a question with a reference | 31 | 28 | 24 | 78 |
| of those, completed | 18 (58.1%) | 16 (57.1%) | 11 (45.8%) | 74 (94.9%) |

On the older paths and the local model a different figure nearly always belongs to a wrong reading. On a supported
turn whose reading the judges found right, figures differed from the reference on five questions: once each for `rules`
and `reader-local` (the same question) and four times for `tools-claude`. Each was examined after the tally by one
agent and attacked by a second; none of the findings was overturned, and **none is an error in Strata's own
calculation of a plan**. In every case both sides select from the same prices. On four the whole difference is a few
named sessions (21 at most); on the fifth (`avery/av-21#5`) the sessions are the same and the difference is which test
of chance is reported. (Two further `tools-claude` turns are marked different on turns where the author expected a
question, `blake/bk-10#1` and `harper/hp-15#1`: by the comparer's notes the assistant answered for SPY, the
reference's main figure is for QQQ, and the reference's alternative for SPY equals the assistant's figures.)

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

So the four `tools-claude` turns that count as "figures different" are three stated conventions and one turn with two
stated choices the author would not have made. They stay counted as not completed, as the rule fixed beforehand has it.

### Results that were withheld

When its checks of a result fail, Strata gives no figure as the answer. A research plan's result says which checks failed and keeps the
values that were calculated apart, marked unconfirmed. The older path's answer shows the two totals that disagree, labelled unconfirmed, and beside them, without that label, some other figures of the same run (below). That happened on one turn of the older
paths and on five of `tools-claude` (four of them supported turns, which is why four right readings are not
"completed"). Five of the six were examined after the tally by one agent and attacked by a second (`blake/bk-17#1` is
described from its record only; its second failed check, of which the assistant told the user in the run, is not named in the scoring log's entries of 2026-12-05); on each of the five withholding was right, and three of them exposed a defect that
had been there before V11 or was new in it.

| turn | what the check caught | cause | after the evaluation (not evaluated) |
| --- | --- | --- | --- |
| `harper/hp-11#1`, `quinn/qn-22#1`, `blake/bk-17#1` (`tools-claude`) | 22 of 72 trades (of 29 exits by the clock that were checked), 5 of 37 trades (of 17) and, by its record, 129 of 154 exits by the clock could not be closed on the session the plan names. `blake/bk-17#1` also failed a second check, which the examination after the tally did not name: a target missed on 1 of the 200 trades sampled | a leg has no stored price that session: the collector keeps a band of strikes around each day's price and the leg had moved out of it. A limit of the stored data, not a defect. In the stored record of `blake/bk-17#1` that fits all 129 exits: on the session the plan closes it, one leg of each has no row in the index of stored trades, its strike outside the strikes stored that session (2 of the 129 were decided on sessions the provider holds only in part, where the engine defect of `devon/dv-08#1` below also kept them open; the leg has no row on the later sessions either, so they would have been late without it). Its missed target comes from that defect alone: the target was passed on 2024-02-26, one of the seven such sessions (counted from the record and the index when this report was checked) | not run again: the stored data is as it was. The headline of a result that failed this one check now gives how many exits failed and their share of those checked (or, when every exit checked failed, says so without a number), and no longer "of the N trades"; one that failed two checks, as `blake/bk-17#1` did, names both with their own counts (as evaluated its headline quoted "16 of 154", the exits made late within the session, which pass, where 129 had failed) |
| `emery/em-20#1` (`tools-claude`) | 1 of 274 trades sold at 16:00 on 2024-07-05 instead of at 13:00 on 2024-07-03 | **defect, new in V11's plan compiler**: "at the close, 21 sessions later" was compiled as "at 16:00"; on 2024-07-03 the market closed at 13:00. $1.94 of -$66,115.83 | corrected: the same plan gives a confirmed result, 274 trades, -$66,113.89 |
| `devon/dv-08#1` (`tools-claude`) | 1 of 109 trades missed its target and closed three sessions late | **defect in the engine, older than V11**: it leaves out the sessions the data provider holds only in part or not at all (a documented rule; seven in all, three of them while this trade was open), and that also blinds a position that is already open across them. $4.12 of -$9,379.61. The headline of the withheld result named 19 of 57 exits where 1 had failed | left in place: the same plan is still withheld, as it should be. Its headline now names the two failed checks with their own counts |
| `avery/av-22#3` (`rules`, `reader-local`) | the engine said -$1,221.26, the independent re-pricing -$518.30 | **defect in the engine, older than V11**: an exit at 13:00 on a day that closes at 13:00 was not carried out; the option was exercised into 100 shares and sold at the next open. 7 of 711 trades. The re-pricing was not consistent at that minute either: for an exit at exactly the close it took the contract's last print, for a later one the value at the close, which is the application's rule; so the two would still have differed with the engine alone corrected | both corrected: they agree on all 711 trades, at -$384.30 |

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

### What Claude did not do

16 of the 161 supported turns were not read right at once by `tools-claude`. Their causes were established from the
tool results and the stored data by one agent and checked independently by a second, who wrote and ran the plans
itself; all 16 hold.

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

### The small local model with the tools

qwen3:8b had the same tools, through Strata's own agent loop. Of its 395 responses, 75 were errors the application
reported as such: 47 times the model wrote four plans for one message that could not be used; 15 replies ended in the error that
they stated a figure no tool had returned (the run tool counts 16 turns on which a reply or a sentence was held back for that); 5 ran into the limit of model calls for one message and 4 into
the time limit; 2 were requests that failed when the model stopped during the run (the first by an
`ollama stop` given elsewhere on the machine; the second when the model process loaded again was killed, by a signal
that the model server's log attributes neither to a command nor to the system); 2 were empty or cut off. On 86 of the 222
turns it showed a wrong reading and waited or answered something else: most often the wrong entry, exit or side (34 turns) or a wrong condition (29).
It answered an out-of-scope request as something else on 4 turns and declined 2 of 32; the older rules declined 27.

Its run was also disturbed. It was stopped on the evening of 2026-12-04 to free memory for another program on this
machine and resumed the next evening on the same frozen code; the two server errors and both `ollama stop` commands
given elsewhere on the machine (17:14:56 and 17:16:18 on 2026-12-04) fall in one conversation (`devon/dv-23`). Leaving that conversation's five affected turns out changes no comparison: 9 of 157
read right at once (5.7%) instead of 10 of 161 (6.2%).

With these tools a model of this size is slower than the rules (a median of 46.1 seconds to a first response),
reads fewer requests correctly (6.2% against 11.8%), and gives no usable reply far more often (26.7% against 1.2%).
What the tools changed is the way it fails.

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

These are the failures the V11 brief names: a single call run where another structure was asked for, a comparison
merged into one condition, a probability calculated where an average was asked for. They are still there in the paths V10 shipped, whose overall rates are of the same order as V10's:
before the evaluation V11 repaired defects in those paths that V10's audit had found or its report had left open (see
"What was not grown") and otherwise left their reading of a request as it was. On `tools-claude` the judges found no turn silently wrong, and its one wrong
reading shown for confirmation was one of Emery's long-expiration turns.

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

## What answers a question now

V9 and V10 tried to read English with Strata's own code: rules, and then a model reader checked against the rules. V11
stops doing that for new work. A language model reads the request and writes a research plan, which is one JSON object
of typed parts. Strata's tools check the plan, read it back in plain English, calculate it and verify the calculation.
The model decides what the user meant; the tools decide nothing about the user's words. What a plan cannot say is
refused, never approximated.

The earlier readers are kept. Inside the application the setting `ai.engine` chooses who reads a message: "tools" (the
V11 agent), "rules" (the earlier path), or "auto", the default, which takes the tools when a model that can call tools is
set up and the rules otherwise. A rewrite of one part of a plan the V11 agent showed always goes to the V11 agent. When
the rules are chosen, the message goes down the earlier path, which still holds the V9 model reader and the built-in
readers. That path is not V10's code byte for byte: its files were changed to hand a message to the V11 agent when the
setting says so, to withhold an answer whose second calculation disagrees, to repair defects that V10's audit had
found or that V10's report had left open and, after the evaluation, defects that the evaluation and the reviews found. No reader for a new kind of question
was added (the counts are under "What was not grown"). A plan the V11 agent
showed and the user then answered with a plain yes is still run exactly as shown after a switch to the rules.

### The toolkit

There are 14 research tools. An outside assistant connected through the local MCP server is given these 14 and nothing
else: the server serves exactly this list. The model inside the application is given the same 14 and five tools of the
application's own (below). Every tool takes plain JSON and returns plain JSON; over MCP the guide of `plan_guide` is
sent as plain text. A failure is returned, not raised, as an `error` with a `kind` and a `message`, and where they apply
the `problems` (each a place in the plan and what is wrong there) and a `hint`; `check_plan` returns a refused plan as
`valid` false with the same message, problems and hint. A call to a name that is not a tool, or with an argument the
tool does not define, is refused. No tool interprets English. Three of them accept the user's request as an optional
`question`: `check_plan` ignores it, and the two run tools store it with the result. `list_research` takes a `search`
text, matched as one phrase, case ignored, against each item written as JSON, as it is listed (its field names, reference, kind, date, whole title and
summary, and for a stored result its status; a withheld result is listed with a fixed summary and not its stored headline; any character outside ASCII (an accented letter, a dash, a typographic apostrophe) is
escaped in that text, so a search that holds one finds nothing, and a quotation mark inside a title or summary is escaped too, so a quoted phrase is not found as written). No tool takes a file, a folder, a URL or a command, and none can place an order.

| tool | what it does | what it returns | calculates |
| --- | --- | --- | --- |
| `describe_data` | says what is stored, read from the store | each instrument's first and last dates of daily bars, one-minute bars and option prices; what is not stored; the limits | no |
| `plan_guide` | gives the guide for "study", "backtest" or "all" | the guide text; the backtest guide names the stored option prices, written from the store | no |
| `check_plan` | validates a plan without running it | `valid`, and either the reading, parts, assumptions and conventions, or the problems | no |
| `run_study` | runs a study plan with two independent calculations | `result_id`, `reading`, `headline`, `figures`, condition counts, notes; `withheld` if the two disagree | yes, twice |
| `run_backtest` | runs a backtest plan on recorded option prices (on theoretical ones when the plan asks for an estimate), with every trade audited | `result_id`, `reading`, `headline`, `figures`, the period tested, entries taken and skipped; `withheld` if a check fails | yes |
| `compare_results` | sets 2 to 6 stored results of one kind side by side | their figures, a difference with a significance test where one applies, every part other than the assumptions in which the plans differ | only the test, on stored figures |
| `get_rows` | lists the sessions behind a study result | one row per session with the observed values, at most 500 a call | yes: the observations are worked out by both calculations and withheld if they disagree |
| `get_bars` | shows one session of one instrument | the session's open, high, low, close, previous close, and its bars at a chosen step | yes: the session's figures come from both calculations; the bars are read from the store and grouped into steps once |
| `chart_data` | the one chart that shows a stored result best | bars, a histogram, lines or a table, ready to draw | only simple arithmetic on stored figures: the bins and counts of a histogram, differences of stored counts, a share as a percentage, a backtest's running profit (the stored equity less the starting capital) |
| `get_result` | a stored result again | its plan, reading and figures | no |
| `list_research` | what has been researched here | stored results, saved strategies, finished runs and findings, read only | no |
| `get_research` | one item of that list in full | the item, by its `ref` | no |
| `get_trades` | the trades of a backtest | one row per trade; of a withheld backtest the rows come only under `unconfirmed`, with a warning that they are not a result | no |
| `get_trade` | one trade in full | every leg's fills, cash, costs, reasons, and the independent recalculation of its profit or loss; of a withheld backtest, only under `unconfirmed` | no |

Inside the application the model also has five tools of the application's own: `ask_user`, `propose_plan`,
`run_waiting_plan`, `decline` and `finish`. They are not served over MCP.

### The plan

A plan has one of two kinds. A **study** is a question about what the price did: `symbol` (SPY, QQQ or IWM; the store's instrument of generated
demonstration data, DEMO, is accepted too, and `describe_data` marks it as not market history), `period`
(dates, or `{"last": {"years": 5}}`, which the tools turn into dates before checking), `where` (conditions that must all
hold), `measure` (up to four on the same sessions), and either `split_by` (weekday, month, quarter, year, or buckets of a
value) or `groups` (two or more labelled sets of sessions side by side), and `assumptions`. A **backtest** is an options
position opened and closed by fixed rules on recorded option prices (or, when the user asks for an estimate, on
theoretical prices: `"prices": "modeled"`): `symbol`, `period`, `legs` (every option written out, each with an id,
side, right, quantity, strike and expiration) or two to four alternative `positions`, optional `shares`,
`entry` (times or a `trigger`, conditions, `max_open`), `exits` (target, stop, a move of the underlying, and exactly one
of a time, minutes after entry, or holding to expiration), `size`, `account`, `costs`, `prices` and `assumptions`.

The parts compose. A value is one of 17 types (a session figure, a price at a moment, a window's high or low, VWAP, a
change, a level, arithmetic, the VIX, a time of day, a streak, a rolling statistic, a calendar fact and others). A
condition is one of 11 types, and `all`, `any`, `not` and `on_day` take other conditions inside them. A measure is one of
seven: frequency, statistics, time distribution, path, race, rows and count. Three examples from the guide:

- "spy gap up >.5%, how often does it fill same day": `where` compares `gap_percent` `>` 0.5, and the measure is a
  `frequency` whose outcome is that the price `touches` `prev_close` `at_or_below` between the open and the close.
- "After three down closes in a row": a `compare` whose left side is a `streak` of the condition "the day's change is
  below 0", ending on the session, `>=` 3; the measure is `statistics` of the `change` from the close to the close five
  sessions later.
- "When SPY closes below its 200-day average": the right side of a `compare` is a `rolling` mean of the close over 200
  sessions.

Every object of the plan forbids fields it does not define. A field the language does not have is refused as "not a
field here", with the fields that object does have, and either the nearest field name or the message that the plan has
no place for it and that the user must be told that part cannot be calculated, instead of it being left out. A type the
language deliberately lacks (RSI, MACD, an exponential average, implied volatility as a series, event calendars) is
refused with "cannot be calculated here", and the remedy for a simple moving average. A refused plan is not run and
leaves no result. For a backtest the check also applies the compiler's own refusals and its checks against the stored
data, so a reading is not shown for a plan the compiler refuses before it has looked for entries. One refusal comes
only from the run, because it depends on what the run finds: more than 10,000 sessions that meet the entry conditions.

### The reading

Every valid plan is read back in English by `render.py`, by fixed rules, from the plan and the first and last stored
dates of its instrument, and nothing else. No language model writes or edits this text; the only words in it that a
model chose are the labels the plan itself gives (of groups, columns, positions and lists of dates), which are quoted
or set in brackets as written. A test changes each field of every plan in a corpus in turn and, wherever the change
alters the calculation, requires the reading to change (a long list of dates is said by its count and its first and
last date, so a date inside it is not tried); another requires the reading, outside those labels, to contain no name
written with an underscore, no braces and no `null`, `true`, `false` or `None`.

For a valid plan `check_plan` returns, with `valid` and the plan's kind, four things. `reading` is the whole sentence.
`parts` is the same reading cut into pieces, with each of the plan's assumptions as a piece of its own, each
with the `path` in the plan it comes from, a `role` (instrument, period, condition, measure, split, group, assumption, or for a backtest
leg, position, entry, exit, size, account, costs, prices) and its `text`, so that one piece can be pointed at and changed.
`assumptions` are the plan's own list of what the request left open and how it was filled in, written by whoever wrote
the plan and shown as written. `conventions` are the standing definitions this plan needs, and no others: what a session
is, that a time of day needs one-minute bars, how "at or above" is decided, which VIX value is used, how fills and stops
work. The tool tells the model to compare the reading with the request word for word: every condition, time, number and
unit the user gave must be in it, and nothing else. The run tools return the same reading, dates included, and the
application shows it, with the parts, on a plan that waits for the go-ahead.

A clock time said in another zone is read with every New York time it stands for: by season for a zone whose clocks
never change, "in the weeks when the two zones' clocks differ" only where that is all it lasts in every year from 2016
to 2030, and "depending on the date" otherwise; a New York time that falls outside the regular session in part of the
year is said to be outside.

### The manual route

A plan does not need the application's model. Any outside assistant can be given the guide and asked for a plan. The
command line takes it: `python -m strata.plan check PLAN.json` validates it and prints the reading, and `run` checks,
runs, verifies and prints the result (`-` reads standard input). It exits 0 when done, 1 when the plan is refused or
cannot be read, 2 when the result is withheld and 3 when the calculation could not be run. `guide`, `schema` and
`tools` print the guide, the JSON Schema and the tool definitions without touching data; the guide printed this way
names no dates of the stored option prices and points to `describe_data` for them (its fixed text still gives the
years in which the daily and the one-minute bars begin). In the application, an Import sheet in a notebook takes
pasted JSON, checks it, and adds it as a waiting plan that runs only on the user's go-ahead; the same check and run are
also plain HTTP routes (`/api/plan/check`, `/api/plan/run`). Every way in calls the same toolkit code, so a pasted plan is
validated and calculated exactly as one the agent wrote (the command line allows a calculation twice the time the
application does: 120 seconds for a study and 480 for a backtest, against 60 and 240).

### What was not grown

The brief's first instruction was to stop expanding the custom language parser. Measured against the last commit before
V11 (each file of that commit compared with the copy that was evaluated), eight of the files that read English in V9 and
V10 were changed (the other readers of that path, among them `agent_v5.py`, `nl_graph.py`, `nl_experiment.py`,
`nl_stateful.py`, `planner_form.py`, `model_reader.py` and `semantics.py`, were not), as follows: `agent.py` +40/-12,
`agent_v8.py` +70/-6, `converse.py` +8/-1, `draft.py` +64/-8, `explain.py` +12/-3, `intent.py` +10/-1, `nl_rules.py`
+3/-1, `research.py` +18/-3: 225 lines added and 35 removed in all. Most of those changes repair defects that
V10's independent audit found or that V10's report had left open (the section on the audit lists both kinds). The
others belong to V11 itself: `agent.py` hands a message to the new agent when the setting says so and lets only one
request at a time, for a notebook, turn a finished run into a result, and `agent_v8.py` withholds an answer whose second calculation
disagrees. Nine uses of regular expressions were added on that path, seven of them for the two defects left open: five in `draft.py` (two patterns and three searches in one function) that decide what "risk" is measured
at, so that a size is no longer moved to the stop without the user's words; two for "list those days", one in
`agent_v8.py` that reads how many days are asked for and one in `research.py` that replaces a looser expression that
was there; and two clean-ups of text in `answer.py`, where an answer is worded. No reader for a new kind of question
was written. `answer.py`, which words an answer and now withholds one
whose second calculation disagrees, gained 374 lines and lost 52.

These are counts of the code as it was evaluated. The corrections made after the evaluation touched two of the eight
files, `agent.py` and `research.py`, and also `answer.py` and one reader that had not been changed until then, `agent_v5.py`: against the same commit the code
as it is now (`git diff HEAD --numstat`) shows +57/-15 for `agent.py`, +20/-4 for `research.py`, +439/-57 for
`answer.py` and +18/-5 for `agent_v5.py`. They add no regular expression to any of the four.

The rest of V11 decides nothing from the words of a request. Most of it is new files: the plan and its tools (`strata/plan/`, 17 files), the agent
that drives a model through them (`ai/toolagent.py`, `ai/toolchat.py`), the plan routes (`api/plan_api.py`), the MCP
server (`mcp_server.py`) and the evaluation run tool (`ai/heldout_v11.py`): about 14,600 lines as evaluated, 15,392
with the changes made after the evaluation. The rest is changes to files that were there: as evaluated, 19 besides the
eight readers and `answer.py` (five files of the engine, seven of the older research modules, three of the API,
`ai/llm.py`, `ai/evalset_v9.py`, `cli.py` and `config.py`), which makes 28 changed files of the 148 of the last commit,
with 1,214 lines added and 178 removed; none of the 19 gained a regular expression. With the corrections made after
the evaluation, 38 files are changed, with 1,902 lines added and 277 removed. The agent's eleven
patterns find numbers, dates and clock times in the MODEL's reply, to check each against what the tools returned or
the user wrote; in the user's message they only collect the numbers, dates and times it states, so that the model may
repeat them (two further uses split a reply into sentences and test a note for a digit). None of them decides what a
request asks. Whether the user agreed to a waiting plan, which of two readings was meant, and what a follow-up refers
to are decided by the model, through a tool call, and checked by the tools as a plan. (One exception, described with
the routing: after a switch of the setting to the rules, the older path's test for a plain yes runs a plan of the
agent that still waits, exactly as shown.)

## From the plan to the number: what is checked

The brief asked for this: "Every interpreted condition must survive compilation into the calculation. A validated plan
must not be converted into an engine configuration that silently drops fields. Add explicit checks between the research
plan, compiled configuration, selected historical observations, and final answer. Independently verifying the same
incorrect interpretation is not sufficient." This section says what Strata V11 checks between a plan and the figure it
shows, what each check refuses, and what is not checked.

### Before anything runs: what the plan check refuses

A plan is refused before it is calculated when it breaks a static rule (`strata.plan.validate`), when the backtest
compiler cannot execute it as written (`backtest.refusals`), or when the stored data cannot serve it (`backtest.scope`).
`Toolkit.parse` applies the static rules, then, when they find nothing, the compiler's refusals, and always the data
checks; `check_plan`, `run_study`, `run_backtest` and the command line's `check` all go through it. Until the last review before the code was frozen, three kinds of backtest plan passed `check_plan` and were
then refused by `run_backtest`: an exit clock time that is inside the session at two different New York times, a target
and a stop that are both multiples on the same side of 1, and an exit on the underlying's move on end-of-day prices.
`parse` now applies the compiler's refusals as well, so a reading is not shown, and a go-ahead is not asked, for a plan the
compiler refuses before it has looked for entries. One refusal still comes only from the run, because it depends on
what the run finds: more than 10,000 sessions that meet the entry conditions. The test sends each of the three through `check_plan` and `run_backtest`, requires the same
refusal from both and no stored result, and requires that a plan the compiler accepts still passes.

### Studies: one plan, two calculators

A price-history plan is calculated twice. `strata.plan.study` works a whole column at a time with NumPy and Polars.
`strata.plan.recheck` is a small recursive interpreter that takes one session at a time and follows the text of
`docs/PLAN_CALCULATION.md` rule by rule, its blocks headed by the sections they follow. The two modules share no calculation code; of
Strata's own modules, both import only the plan schema, the market calendar and the store reader. The document is the reference: where it and
either program differ, the program is wrong.

`agree.compare` sets the two results side by side. It compares the period and session counts, the true, false and
unknown count of every condition, the list of selected sessions and of sessions that could not be evaluated, and every
field of the measure, session by session where the measure has per-session values. Two numbers agree when they differ by at
most one part in a billion (one billionth, for numbers near zero); a missing value agrees only with a missing value; not-a-number and infinity never agree, themselves included;
a yes or no is never equal to 1 or 0. A session repeated, or listed in another order, is a difference. When the
field-by-field rules find nothing, a second pass walks every field of both results whatever its name, so a field added
later, or reported by one side only, is a difference from the day it appears.

| status | when | what is shown |
| --- | --- | --- |
| `confirmed` | the two agree, and at least one session was selected (or the measure is a count, or the plan has groups) | the headline, the figures, the notes |
| `empty` | the two agree, and no session was selected | the headline, the figures and the notes, built from the empty result |
| `withheld` | any difference | no figure. The headline says in plain words what the two calculations differ in, and a note says that the disagreement is a defect to report, not a result. Both calculations' figures and the differences between them are kept apart as unconfirmed values: under the key `unconfirmed` of a tool result and under the technical details of an answer. (As evaluated, the headline gave the number of differences and the first of them with both calculations' values, and a tool result carried both calculations' figures under `figures`, beside a line telling the model not to report any of them as the answer; see "Changed after the evaluation".) |

A plan with several measures runs once per measure, and one withheld measure withholds the whole result. A withheld
study's sessions cannot be listed, charted or compared: `get_rows`, `chart_data` and `compare_results` answer
`unconfirmed`. A later plan that takes its dates from a withheld result is refused as `invalid_plan`, with the reason
that the result is withheld.

Both calculators read the same plan. The comparison catches errors of arithmetic and of data handling; it cannot catch a
plan that says something other than what the user meant. That is the job of the reading shown before a run and of the
judges of the evaluation. The calculators are also tested on their own: `test_v11_recheck.py` checks the second calculator, and `test_v11_edges.py`
checks both, against figures worked out by hand from tiny stores. `test_v11_fuzz.py` generates 300 plans for a store
built for awkward cases (clock changes on different dates in New York and Europe, early closes, a session without bars,
gaps in the VIX record) and 100 more for a variant with nulls; plans that the schema or the static rules refuse, or that both
calculators refuse, are skipped; at least half of each set must pass the schema and the static rules; and any
disagreement, or a crash on one side only, fails the test. Its list of known open
disagreements is empty, and the test asserts that it stays so.

### Backtests: from the plan to the trades

`strata.plan.backtest.run` does the following in order. A difference in step 1 stops it with a withheld result, and a
difference in step 3 stops it with an error; a failed check in step 5 or 6 withholds the result.

1. **Entry moments, twice.** Each entry of the plan becomes a study whose rows are the sessions and minutes to enter. Both
   calculators run it and `agree.compare` compares them. A difference withholds the result before anything is compiled:
   no configuration, no trades, no figures.
2. **Compile.** The plan becomes one configuration of the existing options engine with every field explicit. The engine is
   told the exact minutes to enter, and every form of expiration is reduced to a number of days from each entry.
3. **Read back.** `read_back` turns the configuration back into plan terms and compares it with the plan: the price
   source, commissions, slippage and the order in which its two parts apply, a look once a minute (once a session on
   end-of-day quotes) at prices at most five minutes old, no size or volume limit on fills, exact strikes, settlement and shares, the account, `max_open`, every
   leg's side, right, quantity, strike rule and expiration on every entry date, every exit, the size, and every entry
   moment. A difference raises `CompileDefect`: the run returns no record, because it is a defect of the compiler.
4. **The engine** runs in memory; nothing is written.
5. **The run's own checks.** Every entry moment is a trade or a skip with a stated reason; with no `max_open`, no moment was
   skipped because a position was open; with a `multiple`, each trade was a credit or a debit as the multiple implies; no
   size reached the engine's cap; no trade was closed by the end of the stored prices.
6. **The audit** (below), then a comparison of the audit's own totals with the record's: trades, winners, losers, net
   result, commissions and slippage to the cent, average cash to open and close a unit, the trades beyond their maximum
   loss and the largest such loss, and the largest fall of the account when no trade is held overnight.

The audit (`strata.plan.audit`) is written from the plan, the engine's trade records and the stored prices. It does not
import the compiler and does not call the engine's margin, payoff or sizing functions; every figure is worked out again.

| check | compares | failing means |
| --- | --- | --- |
| `entries` | each trade's start with the plan's entry moments (fill at most five minutes later) | a trade at a moment the plan does not have, or two trades at one moment |
| `structure` | each trade's legs with the position's: side, call or put, contracts, shares | a leg missing, added or reversed, or the wrong count |
| `expirations` | each leg's expiration with the plan's rule recomputed from the entry date and the stored expirations | the wrong expiration was traded |
| `strikes` | each strike with its rule (dollar offsets from another leg on every trade, the rest on the sampled trades) | the wrong strike was traded |
| `exits` | each exit's rule and moment with the plan's | an exit the plan does not have, a time exit decided before or after the plan's time, a target or stop short of its level |
| `late_exits` | the session an exit was filled on with the session it was decided on | a position held past the session the plan closes it on |
| `missed_exits` | the sampled trades minute by minute (session by session on end-of-day quotes) | a target, stop or underlying level was passed before the exit |
| `size` | units with the plan's size, recomputed from the budget and the risk of one unit | the wrong number of units |
| `profit_and_loss` | each trade's result recomputed from its legs' prices less commissions | the record's money is wrong |
| `maximum_loss` | the maximum loss at expiration recomputed from strikes and entry cash | the record's maximum loss is wrong, or a trade held to expiration lost more |
| `prices` | on the sampled trades, each fill with the stored price made worse by the plan's slippage; settlements with the official close; shares with the underlying's price | a fill not at the price the plan implies |
| `costs_conformance` | each trade's slippage and total costs with the record's | the record's costs are wrong |
| `summary` | trades, winners, losers and net result from the trade records alone | (informational; its totals are compared with the record's in step 6) |

| status | when | what is shown |
| --- | --- | --- |
| `confirmed` | every check passed and there is at least one trade | headline and figures |
| `empty` | every check passed and there is no trade | a headline saying no session met the conditions, or the most common reason moments were skipped |
| `withheld` | any check failed | `figures` is empty. When the two calculations of the entry moments disagree, nothing is run, and the headline says so and where the first difference lies. Otherwise the headline names each failed check (the first three, then how many more) with how many items failed it and what share of those checked that is ("all of those checked failed", with no number, when every item checked failed; for the check that compares the audit's figures with the record's, how many figures differ). In no case does it hold a value that was compared. When only `late_exits` failed, it says how many trades could not be closed on the session the plan closes them on and what share of the exits checked that is (no number when every exit checked failed). (As evaluated, it named the first failed check only, in that check's own words; see "Changed after the evaluation".) |

The trades of a withheld backtest can still be read, to look into the failed check. `get_trades` and `get_trade` hand
them over under the key `unconfirmed`, below a line that says they are not a result, and nothing else in their reply
holds a value of the record. The figures worked out before the failure are kept in the record under
`unconfirmed_figures` and are handed over the same way. The model inside the application is given none of it: whatever
is under `unconfirmed` is replaced by one fixed sentence before a tool result reaches that model. (As evaluated, the
trades were listed at the top level of the reply under a warning; see "Changed after the evaluation".)

### What the audit cannot check, and the conventions a result depends on

An item a check could not look at is counted in its detail as "not checkable", with the reason, and not as passed. Two
cases in the code are otherwise: the check of the maximum loss counts a trade that has no defined maximum (legs with
more than one expiration, or a sold call or short shares left uncovered) as passed, and says in its detail how many
such trades there were; and the check of missed exits leaves a trade that matches no position of the plan out of its
counts. A check that looked at nothing still passes, so a confirmed backtest can carry such counts; the detail is in the record. Among
the cases in the code are a delta strike on intraday prices (no delta is stored); fills on modeled prices (nothing recorded
to compare with); a session whose stored prices cannot be read; a target or stop whose fill was deferred (the prices at
the decision are not in the record); an exit decided on the day a leg expires, with no leg left to fill, when the plan
has a target or a stop (the record does not say which decided it); and a size set as a percentage of a reinvested
account when another position was open at entry.
Counting a deferred target or stop as "not checkable", including a same-session decision whose filled legs name a target
or a stop, is a documented policy that was kept.

A result depends on these conventions, written in `docs/PLAN_BACKTEST.md`. The first three are checked by the audit
(`prices`, `late_exits`); the price source is decided before the run:

- **Settlement.** An option open at its expiration is settled at its value against the underlying's official close; an
  exit at the close of the expiration day is that settlement, on a 13:00 close as on any other.
- **An exit that waits for a price.** When a leg has not traded in the five minutes before the exit's moment, the exit
  waits for its next trade in the same session, and at the close takes each leg's last trade of the session. Such exits
  are flagged and counted in a note.
- **The late exit.** When a leg has no stored price at all on that session, the exit can only be filled on a later
  session. `late_exits` fails and the whole result is withheld, rather than giving figures for positions held longer than
  the plan says.
- **One price source.** Intraday option trades, end-of-day quotes or, when the plan asks for an estimate, modeled prices
  are chosen from the plan alone and never mixed in one result.

### What is not independently verified

- **Whether the plan is what the user meant.** Every check here starts from the plan. A wrong plan is calculated twice,
  compiled faithfully and audited clean.
- **The definition itself.** Both study calculators are written from one document. A rule that is wrong in
  `PLAN_CALCULATION.md` is wrong in both, and they agree.
- **Who saw both.** Each calculator was written by an agent of its own and corrected by an agent given only that file,
  and the developer wrote neither. The developer read the first freely and, while fitting the two together on
  2026-12-04, saw parts of the second: the names of its functions, classes and constants, its lines 150 to 182, its
  import lines, its last five lines, and 8 lines returned by a search for something else. The two programs share no
  author and none of their own calculation code (both use the shared modules of the next point), but the one who
  directed their corrections had seen pieces of both.
- **Shared code.** Both calculators, the compiler and the audit import the same market calendar (`strata.core.calendar`)
  and the same plan schema, and read prices through the same store reader. A fault there is not caught by comparing
  them.
- **The read-back** lives in the same module as the compiler (`strata.plan.backtest`).
- **The audit's entry check** compares trades with the entry moments the two calculators produced; it does not work the
  moments out a third time.
- **The audit's rules about prices** (a price is the last trade bar that ended by the minute, at most 300 seconds old; how
  commissions and slippage are charged) were learnt from the engine's trade records, as its docstring says.
- **Sampling.** Stored option prices are read for at most 200 trades spread over the period, so `strikes` (other than
  dollar offsets), `missed_exits`, `prices` and, on end-of-day quotes, `expirations` look at a sample when there are more
  trades.
- **Zone times.** The plan check decides about a clock time in another zone from one sample year (2025), while the reading
  describes it over 2016 to 2030.

## The MCP server and the in-application agent

One set of typed research tools, `strata.plan.toolkit`, has two front ends: a local MCP server for an assistant outside Strata, and an agent inside the notebook that drives a language model through the same tools. In both, the model reads the request and writes a plan; the tools check it, calculate, and say in words what was calculated.

### The MCP server

`python -m strata.mcp_server` (or `strata mcp`) speaks MCP over standard input and output. Before any part of Strata loads, it removes every environment variable whose name contains KEY, TOKEN, SECRET, PASSWORD, PASSWD, CREDENTIAL or AUTH, and switches off the `.env` file, the lookup of stored keys and downloads. On a folder with no market store it stops with "... is not a Strata data folder (no market store in it)" and creates nothing. `--self-test` starts a copy, connects the SDK's client, runs one study and one wrong plan, and checks that a planted credential appears in no result.

It exposes fourteen tools (`describe_data`, `plan_guide`, `check_plan`, `run_study`, `run_backtest`, `compare_results`, `get_rows`, `get_bars`, `chart_data`, `get_result`, `list_research`, `get_research`, `get_trades`, `get_trade`) and the toolkit's seven rules as its instructions, among them: refuse what cannot be calculated, ask one question when a request can mean two calculations, never state a number a tool did not return. It offers no resources and no prompts. Every tool is marked not destructive and closed-world; all but the two `run_` tools, which store their result, are marked read-only. A failure is a tool result with `is_error` set and `{"error": {"kind", "message"}}`, with `problems` (each `{"path", "message"}`, naming its place in the plan) and `hint` added when there are any. `plan_guide` returns plain text; every other tool returns JSON. `check_plan` also applies the backtest compiler's own refusals, so no reading is shown for a plan the compiler refuses before it has looked for entries; one refusal, more than 10,000 sessions that meet the entry conditions, comes only from the run.

| limit | default | enforced in | the client gets |
| --- | --- | --- | --- |
| time, one study (also `get_rows`, `get_bars`) | 60 s, `--study-seconds` | `Pool.run`: the worker is killed and replaced | `timeout`: "The calculation was stopped after 60 seconds, the limit for one request. Narrow it: ..." |
| time, one backtest | 240 s, `--backtest-seconds` | the same | the same, with 240 |
| memory, one worker | 4,096 MB, `--memory-mb` (at least 256) | a thread in the worker checks, every 0.2 s, the larger of the process's peak resident size and its current memory footprint, and ends the process past the limit | `memory`: "The calculation needed more than 4,096 MB of memory, the limit for one worker, and was stopped. ..." |
| calculations at once | 2, `--workers` (1 to 8) | a semaphore; a further request waits 30 s (`--wait-seconds`) | `busy`: "All 2 calculation workers are busy. ..." |
| size of a plan | 300 parts | plan validation | `invalid_plan`: "the plan has N parts; the most that is calculated in one go is 300. Split the question" |
| size of an answer | at most 500 rows (50 by default), 400 bars and 50 list entries (20 by default) a call; 10,000 dates in a condition taken from an earlier result | the toolkit | rows: a page and "N more: call again with offset ..."; a larger `limit` argument: `invalid_arguments`; past the bar limit: `limit`; past the date limit: `invalid_plan`, with the limit named in the problem |
| size of the folder of stored results (added after the evaluation) | 2,048 MB, `--results-mb` (a finite number above 0) | the toolkit, when `run_study` or `run_backtest` starts; nothing is ever deleted | `limit`: "The folder of stored results holds N MB ...; its limit is 2,048 MB ..., so nothing was calculated." Results already stored can still be read |

The memory limit is a periodic check, not an operating-system limit, so a fast allocation can pass it briefly. Over MCP the tests exercise the time limit, two calculations at once and the size limit of the folder of stored results; the memory and busy limits are tested on the worker pool directly.

The market store is opened for reading; the application's database is opened in SQLite's read-only mode. Results go to one folder (`<data>/plan_results`, or `--results-dir`), two files per result (the result and a short listing file beside it), named by a 12-character id the server makes; any other id is refused as `not_found` before a path is formed. (As evaluated, the server's own docstring said one file per result while the code wrote two; the docstring was corrected after the evaluation.) No tool argument is a path, file, folder, URL, command or SQL.

| statement | code | test |
| --- | --- | --- |
| No tool places an order or reaches a brokerage | no order, account or broker tool; the instructions say so | `test_v11_toolkit.py::test_no_tool_takes_a_file_a_folder_a_url_or_a_command` |
| No provider credential in a worker or a result | `seal_environment`; `scrub_environment` in each worker; `get_secret` returns nothing under `STRATA_SEALED=1`; `.env` skipped under `STRATA_NO_DOTENV=1` | `test_v11_mcp.py::test_an_assistant_can_discover_the_tools_run_a_study_and_inspect_it` (five planted variables and a planted `.env` key, searched for in every result); `test_v11_worker.py::test_a_worker_holds_no_credential_and_stays_offline` |
| Offline, on the stored history | `STRATA_OFFLINE=1` in server and workers; download paths refuse under it | the worker test checks the flag; no test blocks the network itself |
| Writes only its results folder | `ResultStore` | `test_v11_mcp.py`: three results make six files and nothing else appears in the data folder; `test_results_can_be_kept_outside_the_data_folder` |

In one full-suite run during V11, a pre-existing test wrote a fake `OPENAI_API_KEY` into the real macOS Keychain (service "strata-research"), after a test of the scrubbing function had removed `STRATA_SECRET_STORE` from the test process. It was confirmed to be the test's fake value and removed; the Alpaca entries were untouched. The scrubbing test now works on a copy, and the suite forces the file secret store and a throw-away data folder.

### Connecting, and what was used

docs/MCP.md gives `claude mcp add strata -- <repo>/backend/.venv/bin/python -m strata.mcp_server` for Claude Code, an `mcpServers` block with the same command for Claude Desktop or any client configured by a JSON file, and the same block in a project's `.mcp.json`, which Claude Code lists as "Pending approval" until the user approves it. The repository ships no `.mcp.json`.

Neither the Claude Code nor the Claude Desktop MCP client was used: the Claude Code command line here is not signed in when run on its own, and a trial `.mcp.json` stayed pending approval, which is the user's to give. The server was exercised by the MCP Python SDK's stdio client in the tests and the self-test, and by Claude (Opus 5.5) subagents of the desktop app through four commands of the evaluation tool (`xserver`, `xnext`, `xtool`, `xsubmit`). `xnext` hands the assistant the next user message and `xsubmit` takes its reply; neither starts the server. `xserver` (the instructions and tools) and `xtool` (one tool call) each start a real `strata.mcp_server` process and reach it through the SDK's stdio client, with one worker, the run's own results folder, and a data folder that holds only a link to the market store.

### The in-application agent

A notebook message goes to the agent when `ai.engine` is `tools`, or `auto` (the default) with a model that can use tools; otherwise the built-in rules read it. Each model request carries the toolkit's instructions, the notebook's rules, up to eight earlier turns (the user's words, plans run with their JSON and headline, questions asked, plans shown for a go-ahead, declines, plain replies), any waiting plan, and nineteen tools: the fourteen above and five of the notebook's. What the data covers is not in the request: the model calls `describe_data`. A reading of a plan with no dates names the stored first and last dates, and one that needs one-minute prices says from when they are stored.

| notebook tool | what the user sees |
| --- | --- |
| `ask_user` | one question, with answers to click |
| `propose_plan` | "Here is how I read that. Run it?", the reading part by part with changed parts marked, the reasons for doubt, Run and Discard |
| `run_waiting_plan` | the result of the stored plan, after the user typed agreement |
| `decline` | what cannot be calculated, and what could be |
| `finish` | the result card: headline, figures, chart, the two-calculation check, limits, follow-ups, the model's explanation |

While a plan waits, in review mode, or after the user rewrote one part, a run the model asks for becomes the new waiting plan instead. Only `run_waiting_plan` or the confirm route runs it, unchanged; the confirm route calls no model. A progress line shows each step. A turn ends with an error, never a guess, at 12 model calls, 24 tool calls or 300 seconds (the settings `llm.agent.max_model_calls`, `max_tool_calls` and `max_seconds`, which the Settings page does not show), after three unusable tool calls in a row, or after four plans that could not be used. One model request may take 300 s locally, 180 s hosted, unless the setting `llm.agent.timeout_seconds` gives another figure (the Settings page does not show that one either; its "Request timeout" field sets `llm.timeout_seconds`, which the agent's requests do not read). A result calculated before a stop is still shown.

The headline and figures are written by the notebook from the stored result. The numbers in the model's own words are checked against what the tools returned in that turn and what the user wrote. The check works by patterns and is not complete. Its gaps are given here only by examples that were run on the code; they are not rules, and other forms that pass may exist. With no number allowed (none returned by a tool, none written by the user), these pass: "3 conditions", "3 trades;", "a 5-day hold", "€3", "seven trades", "one point", "13th", "45DTE", "250bp", "no.13", "half the trades", "twice as often", "thirteenth", "a trillion". These do not pass then, and pass once their number is allowed: "3 trades", "5 sessions", "$3", "13", "seven percent". These pass in neither case: "5k", "2M", "thirteen", "a hundred". An explanation with another number is dropped and the card stands without it; such a sentence of a decline is dropped; such a plain reply is not shown, and the user reads "The model's reply stated figures that no tool returned (...), so it is not shown."

In the application the calculations run in two scrubbed worker processes with the server's default limits (60 s, 240 s, 4,096 MB, 30 s wait); the application process itself may hold a provider key, since it is the process that would call a hosted model if one were set up.

### Models

Local models through Ollama need no key and cost nothing. One is given tools only if Ollama lists `tools` among its capabilities; gemma3 does not, and answers a request with tools with an HTTP 400. The tool-calling path was checked against a real Ollama server with qwen3:8b and granite3.3:8b on 2026-12-04. Present here: qwen3:8b, granite3.3:8b, gemma3:12b, gemma3:4b, qwen3:4b and qwen2.5vl:7b; none was downloaded for V11.

Hosted models go through the existing provider layer. Before every hosted request, in the older adapters and the tool-calling ones, `spend_guard` compares the estimated spending of the last 30 days (recorded tokens times a price table; an unlisted model at $15 and $75 per million) with `llm.spend_limit_usd`, whose default 0 allows no hosted call. The model is then not called, and the turn ends with an error that begins "The model could not be used:" followed by "no spending limit is set for hosted models, so ... was not called (set one under Settings; a local model needs none)" or "the spending limit for hosted models is used up (about $X of $Y in the last 30 days), so ... was not called". The check comes before a request, so a request begun under the limit may end above it. As evaluated, a test covered the case with no limit set and none reached the used-up case. After the evaluation the used-up case was tested and Settings was made to show the amount used, and the reviews then found ways the guard could be passed: a record of use that could not be read counted as nothing spent, a stored price that was not a number (or was negative) made the amount spent not a number (or negative), which the comparison let through, and a stored limit of infinity never refused; and a stored table of prices that could not be read was set aside without a word, so that the user's own prices did not count. All are closed: when the record of use cannot be read no hosted model is called, a limit that is not a finite number above zero counts as no limit set, a stored price that cannot be used is replaced by a high one and named in Settings, and when the amount spent cannot be worked out, which includes a stored table of prices that cannot be read at all, no hosted model is called (`backend/tests/test_v11_spend.py`). No provider key is stored in this installation and the application made no hosted call during V11's development or evaluation, so none of these was ever taken.

No hosted provider key is configured in Strata and no paid model call was made in V11, so the agent with a hosted model is not evaluated, and nothing stands in for it. The hosted tool-calling adapters have not been run against their providers.

### Importing a plan by hand

`POST /api/ai/sessions/{sid}/plan/import` takes a plan as an object or JSON text. A valid plan becomes the waiting plan ("An imported plan, waiting for your go-ahead"); an invalid one gives an error listing each problem by place and leaves any waiting plan alone. In the interface: "More" below the message box, then "Import a plan…", where the JSON is pasted, checked and added. The toolkit is also served at `/api/plan/check`, `/run`, `/guide`, `/tools` and `/results/{id}`, and on the command line as `python -m strata.plan check|run`.

## What is refused, and how a correction is confirmed

The brief asks for this, word for word: "If the user asks for a butterfly, do not run a single call. If the user asks for a comparison, do not merge both comparison groups into one condition. If the user asks for an average, do not calculate a probability. If a condition cannot be represented, stop and explain the limitation. Never substitute a supported calculation simply because it produces a result. Require full confirmation after materially changing an uncertain interpretation. A correction to one condition does not confirm every other condition."

In V11 a language model reads the user's words and writes a typed plan. Code checks the plan, never the words. So each sentence is held in place partly by what the plan language can and cannot say, and partly by the model following the written guide. The table says which.

| sentence | what enforces it | held by code | pinned by |
| --- | --- | --- | --- |
| butterfly, not a single call | The plan has no named structures: every leg is written out, a butterfly as 3 legs with a body of quantity 2. The guide and the tool instructions say a butterfly is never run as a single call. The reading numbers the legs of a position with more than one leg, and the trades keep all three legs. | That a 3-leg plan runs and reads as 3 legs, yes. That the model writes 3 legs for a butterfly request, no: a single call is a valid plan. | `test_v11_render.py::test_a_butterfly_reads_differently_from_a_call`; `test_v11_toolkit_backtest.py::test_a_butterfly_stays_a_butterfly_in_its_trades`; `test_v11_guide.py::test_the_backtest_examples_cover_what_people_ask` ("a butterfly body") |
| comparison, not one merged condition | A study has `groups` (two or more, side by side). The schema refuses a single group, and `groups` with `split_by`; validation refuses a group with the same conditions, period and measure as an earlier one. Guide rule 3. | That `groups` are kept apart, yes. A merged "any of" condition is a valid plan, so choosing `groups` rests on the model. | `test_v11_validate.py::test_refused` ("the same group twice"); `test_v11_edges.py::test_s6_groups`; `test_v11_guide.py::test_the_rules_that_prevent_the_commonest_wrong_plans_are_stated` |
| an average, not a probability | `statistics` and `frequency` are different measures. A type written as "average" or "probability" is refused with "Did you mean 'statistics'" (or 'frequency'), never mapped silently. Guide rule 2. | The two never turn into each other inside the code. Which one the model picks for the user's words rests on the model. | `test_v11_toolkit.py::test_a_plan_that_cannot_be_calculated_is_refused_with_the_place_and_the_remedy`; `test_v11_guide.py::test_the_rules_that_prevent_the_commonest_wrong_plans_are_stated` |
| a condition that cannot be represented | Every object refuses unknown fields. An unknown field with no close match among the fields is answered: the plan has no place for it, tell the user, do not leave it out (a close match gets "Did you mean"). Indicators such as RSI or MACD written as a type are answered "cannot be calculated here ... do not replace it with something else". Another ticker is refused as not stored. | Yes, for anything the model tries to write. A part the model simply leaves out is not seen by code. | `test_v11_toolkit.py::test_a_plan_that_cannot_be_calculated_is_refused_with_the_place_and_the_remedy` (`timezone`, `rsi`, `TSLA`) |
| never substitute a supported calculation | Instruction 2 of the tools ("Never run something close instead"), guide rule 6 ("Never drop or bend a part of the request") and the heading of the decline list ("never replace it with something close"). Validation refuses plans that look ahead, compare a price with a percentage, or measure a constant, and the backtest compiler's own refusals are applied when the plan is checked, so no reading is shown for a plan the compiler refuses before it has looked for entries (a plan with more than 10,000 sessions that meet the entry conditions is refused only by the run). | Only for plans that are meaningless or not executable. A valid plan for a different question is not detectable by code. | `test_v11_validate.py::test_refused`; `test_v11_toolkit_backtest.py::test_what_the_compiler_refuses_is_said_when_the_plan_is_checked_not_first_when_it_is_run` |
| full confirmation after a material change | While a plan waits, a run asked for by the model does not run: it becomes the new waiting plan, shown in full. A part the user rewrote on the card always waits. | Yes in those two cases and in review mode. See below for the case it does not cover. | `test_v11_toolagent.py::test_yes_typed_runs_the_waiting_plan_and_a_correction_shows_it_again_with_what_changed`; `test_v11_toolagent.py::test_plan_edit_rewrites_one_part_and_nothing_runs_until_confirmed` |
| a correction does not confirm the rest | The waiting card carries the reason "a change to one part does not confirm the others", and the go-ahead is asked for the whole plan. Instruction 7 of the tools says the same to the model. | The card and the new go-ahead, yes. Whether the model kept an uncertain part uncertain rests on the model. | `test_v11_toolagent.py::test_yes_typed_runs_the_waiting_plan_and_a_correction_shows_it_again_with_what_changed` |

The schema's refusal of a comparison with a single group, and of `groups` together with `split_by`, is pinned by `test_v11_schema.py::test_a_comparison_is_two_or_more_groups_kept_apart`.

### What the guide tells the model to decline

| what | the guide's words | refused by code as well |
| --- | --- | --- |
| other instruments | any other ticker, index, future or crypto; a condition on another instrument (the VIX is the only exception) | yes: a symbol that is not stored is refused |
| indicators | RSI, MACD, EMA, Bollinger bands, ATR, stochastics; a simple moving average is `rolling` "mean" | yes when written as a type; RSI, MACD, EMA (and ADX, on-balance volume, implied volatility as a series, IV rank) get the "cannot be calculated here" message, the others the list of types there are |
| premarket and after-hours prices | not stored; the VIX only as daily open, high, low, close | yes: a New York time outside 09:30 to 16:00 is refused and the message says these prices are not stored; a time in another zone that falls outside the session is refused as outside the regular session |
| news and calendars | Fed days, CPI, payrolls, earnings, option-expiration weeks, unless the user lists the dates | yes when written as a type (event, earnings, news, fomc, cpi) |
| results in another time zone | results are in New York time: say so | no: the guide tells the model to say so, and rule 5 puts the zone among the `assumptions` |
| live prices, forecasts, advice | offer the history only | no |
| backtests | an exit "when 21 days are left"; fills at the bid, the ask or the mid; a 30-day option bought at 10:00; a test before the first stored date; an instrument without that kind of price | partly: a 10:00 entry with a leg 30 days out (end-of-day prices only) and a plan that asks for intraday prices for a leg given in days, in sessions or as a weekday that always expires more than 7 days out are refused |

A decline is the model's `decline` tool with a `reason` and, optionally, `possible`: what could be calculated instead. The user sees the reason followed by that offer; the decline runs nothing (a plan already run earlier in the same turn is still shown). A sentence of the decline that states a number that no tool returned and the user did not write is dropped (but for the gaps of that check given under "The in-application agent"). When the model wrote plans that could not be used before declining, and ran none, the message says how many, because the decline may then be the model's difficulty and not a limit of the data.

### When a plan waits, and when it runs at once

In the default quick mode a valid plan runs as soon as the model calls `run_study` or `run_backtest`. It waits for a go-ahead in five cases: the model called `propose_plan` because it was unsure (its reasons are shown on the card); review mode is on; the user rewrote one part of a plan on its card; a plan is already waiting; or the plan was pasted in as JSON through the Import sheet. The go-ahead is the confirm route, or a typed "yes" that makes the model call `run_waiting_plan`. Both run the stored JSON exactly as shown; the confirm route makes no model call. A plan runs once, and a discarded plan never runs.

When the user corrects one part while a plan waits, or rewrites a part on the card, the new plan is shown again in full, not as a diff. Each part whose text differs from the plan before it is listed as changed (for a symbol changed to QQQ, exactly `["symbol"]`). The card says that a change to one part does not confirm the others; a card that was waiting is marked replaced; and the go-ahead is asked for the whole changed plan. A part rewritten on the card is sent to the model with the instruction to change only that part and show the plan again before running it.

One case is not held by code. If a plan has already run and the user types a correction in words, nothing is waiting and no part was rewritten on a card, so in quick mode the corrected plan runs at once. A test shows this: "Now try QQQ" after a result runs the QQQ plan directly. The go-ahead there depends on the model choosing `propose_plan`. The MCP server offers only the research tools, with no `propose_plan` and no waiting plan, so a client reaching Strata through MCP gets no go-ahead step from Strata at all.

### What stands between a valid wrong plan and the user

Code cannot tell a plan that is valid but answers a different question from one that answers the user's. A capable model can still merge two groups, measure how often where an average was asked, or test a single call for a butterfly. Three things stand in the way. First, the reading: every plan comes back as a plain-English sentence, and a test takes every plan of a corpus, changes each field in turn to each of a set of other valid values, and fails if a change that alters the calculation leaves the sentence as it was (one kind of change is not tried: a long list of dates is said by its count and its first and last date, so a date inside it can change without the sentence changing), so a plan that differs from one of these by a change that was tried reads differently. The check tells the model to compare the reading with the request word for word. Second, the go-ahead, where a plan waits, and the user sees that reading before anything runs. Third, in the evaluation, judges who see the reading and the technical record of what was computed, and who count two merged comparison groups, a dropped part or a replaced ticker as silently wrong when the user was not told (and as "partly, said" when the reply said what was left out or changed). The backtest audit checks the trades against the plan, not against the request: it catches a butterfly plan run as one call, not a request for a butterfly written as one.

## The interface

V11 adds no new workspace. A question typed in the box on the first screen opens a notebook at `/ask/<id>`, the same page
V8 introduced, and the research agent's replies are drawn in it beside the older ones. The V8 answer-first layout is kept:
the answer in words first, then a few figures, one picture, the limits and where to go next, with the same three detail
levels (Answer, Explore, Technical details).

### An answer, in order

| on screen | what it holds | written by |
| --- | --- | --- |
| headline | the result record's own headline sentence (the headlines of several results joined) | the application, from the stored result |
| supporting sentences | for a study: the period and its number of sessions, how many sessions met each condition, how many could not be evaluated, and a comparison, baseline or interval; for a backtest: the period tested, how many sessions met the entry conditions and how many trades were opened, and how the options were priced; at most four for one result | the application |
| "Why it matters" | the model's explanation, kept only if every number in it was returned by a tool in this turn or typed by the user (but for the gaps of that check given under "The in-application agent"); otherwise dropped | the model, checked by the application |
| figures | at most six, all shown (as evaluated, five of the six were shown; an answer of the older path shows its first five); a figure with sessions behind it is a button that opens them in a side sheet | the application |
| verification line | what was checked, in the words of that kind of result: "The two calculations agree" (a study), "All checks passed" or, when no trade was opened, "The entry moments agree" (a backtest), "Not independently verified"; an answer on several results whose checks say different things shows a line for each. As evaluated the line read "Fully verified", "Partly verified" or "Not independently verified", as an answer of the older path still does | the application |
| one chart | the first chart of the results shown, of the shape the `chart_data` tool chose (bars, grouped bars, histogram, lines, table, or none) | the application |
| "What this cannot tell you" | the notes of the result record, at most eight | the application |
| "Where to go next" | the model's follow-up questions, at most four kept, each with its reason (a reason that states a number no tool returned is dropped, with the same gaps); a click asks one | the model, checked by the application |

Under the answer comes the plan it ran, headed "How this was read". The model's step-by-step trace, the model's name, its
token counts, cost, seconds and number of calls, and the plan as JSON (with a Copy button) are behind one disclosure, "How
it was worked out: the steps, the model and the plan as data", closed by default. While a turn runs, one line says which
step the agent is on ("asking the model", "running run_study").

### The plan on screen

The plan is shown as a list of labelled parts, each a short piece of ordinary English produced by the plan renderer, not
by the model: Instrument, Period, "Only sessions where", "What is measured", and for a trade Entry, Position, Leg, Exit,
Size, Costs, Prices and others. What the request did not say is listed under "Your request did not say, so this was
filled in" (for an imported plan, "The plan states these assumptions:"). Conventions (what a session is, which bars or
prices are used) follow in small type, then how far the result was verified.

Each part can be clicked and rewritten in the user's own words. The words go to the server as the message, with a
`plan_edit` naming the part's place in the plan, its old text and the message the plan came from. The server tells the
model which part was rewritten, as what, and the whole plan as it was, and asks it to change only that part and show the
plan again before running it. The user's edit never runs directly: the turn is marked to wait, so whatever plan the model
writes comes back as a waiting plan, under the line "Here is how I read that. Run it?" and headed "Before I run this",
with every part whose text differs from the plan before marked "changed" and the line "You changed one part. Check every
part before it runs: a change to one part does not confirm the others." Run executes exactly the stored JSON of that plan,
with no model call; Discard drops it and says "Discarded: that plan was not run." A typed reply while a plan waits goes to
the model, which either runs the waiting plan as it is or writes a new one; a run the model asks for while a plan waits
does not run but becomes the new waiting plan. The old plan is then folded to one line, "Replaced by the changed plan that
follows; this one was not run.", with a link to show it.

Plans also wait when the setting "New research starts in" is "Review before running", and when the model itself proposes
rather than runs. Before any plan is shown for a go-ahead it passes the plan check, which now also applies the backtest
compiler's own refusals, so a go-ahead is not asked for a plan the compiler refuses before it has looked for entries (one refusal, more than
10,000 sessions that meet the entry conditions, still comes only from the run).

A plan written elsewhere can be pasted under More, "Import a plan…". The text is sent as written to `/api/plan/check`.
A plan that cannot be calculated lists each problem with its path and the line "Nothing was calculated. Correct the
places listed above and check the plan again."; Add to notebook stays disabled. A valid plan is shown in parts first;
once added it waits in the notebook as "An imported plan, waiting for your go-ahead", with a reason saying it was written
outside the notebook.

### Other replies

| reply | what it looks like |
| --- | --- |
| withheld result | a red box above the headline that says the result is withheld and why: "Withheld: the two calculations do not agree" for a study, how many checks failed for a backtest ("Withheld: 2 checks failed"), and for an answer on several results how many of them are withheld, with a line for each of those (as evaluated the box was headed "The independent check disagrees with this answer", as it still is on an answer of the older path); the headline begins "Withheld"; the sentences say that the two calculations disagree and where they first differ (for a backtest, how many of its checks failed and, for the first two, which); when every result of the answer is withheld, no figures and no chart; the unconfirmed values are shown only under the technical details, below a line that says they are not an answer; the plan card says "Withheld" |
| refusal | the model's reason, plain text, no headline; sentences of it that state a number no tool returned are dropped (with the same gaps); after plans the model could not get right, a note says the decline may be the model's difficulty |
| question from the agent | the question, with its options as buttons; a click sends the option as the reply |
| error | "No answer was made" in red, then the reason. When nothing was calculated in the turn, the message of a stopped turn says "Nothing was guessed." and then what to do (for example "Ask again, perhaps in other words."); a result calculated earlier in the turn is shown above it and the message says it stands as shown |

Errors include: no tool-capable model set up (with where to choose one), a model that cannot be used (for example no
spending limit), a per-message limit reached (model calls, tool calls, seconds), three unusable tool calls in a row, too
many plans that could not be used, and a plain reply that stated figures no tool returned. A request the server refuses
outright (a Run on a plan that is no longer waiting) appears as a toast.

### Settings

| setting | values | effect |
| --- | --- | --- |
| Who reads your requests (`llm.provider`) | Automatic, built-in only, or one provider | Automatic picks the first hosted provider with a key; a local Ollama model is used only when chosen here |
| How a question is answered (`ai.engine`) | Automatic, The research agent, The built-in readers | Automatic uses the agent when the active model can use tools |
| Hosted-model spending limit (`llm.spend_limit_usd`) | US$ per 30 days, default 0 | at 0 no hosted model is called; when the estimate reaches the limit, calls stop. Settings shows the amount used against the limit (added after the evaluation) |
| New research starts in (`ai.exec_mode`) | Quick research, Review before running | review makes every plan wait |

A local model counts as tool-capable only if its server lists tools among its capabilities. On this machine no hosted
provider key is configured, so the agent can only run with a local model chosen explicitly; the hosted path was not
called. Since the evaluation the Settings page shows, under the field for the limit, the amount used against it (or that
the amount could not be read) and names any model costed without a usable price; as evaluated it showed none of that,
although the server computed the amount. Its "Model usage (last 30 days)" panel lists calls and tokens, not dollars.

### Browser tests

`frontend/e2e/zz_v11.spec.ts` runs the built application against the seeded fixture store with a scripted test model that
answers from a script the test writes; the tools and the notebook are real.

| test | what it checks |
| --- | --- |
| (a, b, f) a direct answer with its plan; a figure opens its sessions; a part of the plan rewritten waits, then runs | headline, figures and chart; the plan card with four parts, "same" verification, the filled-in assumption; no plan JSON until the disclosure is opened, then the trace and the JSON; a figure opens a table of sessions; the period rewritten as "from 2022 on" comes back waiting, live, with only the period marked changed; Run gives a new answer and the waiting card stops being live |
| (c) a clarifying question is answered with a button | the question and an option button; the answer for that option |
| (d) what cannot be done is declined, with the reason | the reason shown, no headline |
| (e) a plan written elsewhere is imported, checked, added and run | an invalid plan lists problems and cannot be added; a valid one is shown, added as an imported waiting plan, and run |
| (g) a backtest says what was checked for a backtest; an answer on two results shows each one's own check (added after the evaluation) | the plan card and the check line of a backtest's answer read "All checks passed", with the sentence of a backtest and not that of a study; an answer on two backtests shows one check line per result |

Two more files were added after the evaluation. `frontend/e2e/zz_v11_states.spec.ts` drives a withheld study and a
withheld backtest (each said to be withheld and why, with no figure and the plan still shown; the backtest's
unconfirmed net result is checked to be absent from the whole answer; for the study, the headline is checked to hold
neither of the two values at the first difference and the answer not to hold them in the form "X against Y";
and the line under the technical details that says the values there are not an answer is checked), a
model that fails, Discard and review mode; `frontend/e2e/zz_v11_settings.spec.ts` drives the spending line of the
Settings page.

Not covered in the browser: a typed correction that replaces a waiting plan, the step line while a turn runs, the
Explore level of an agent answer, the limits and follow-up sections (the script supplies a follow-up but nothing checks
it), the Settings controls other than the spending limit (the tests set the provider and the engine through the
settings route), a real model of any kind, and narrow screens. Several of these are covered by backend tests of the
agent, not by the browser. As evaluated, the four tests (a) to (e) were all there was: a withheld result, an error,
Discard, review mode, a backtest answer and an answer on several results were not driven in a browser.

## V10's audit discrepancies, one by one

The brief asked for two things here: "Investigate every discrepancy in the V10 independent audit." and "If independent
calculations disagree, withhold the result as unconfirmed rather than presenting it as reliable." This section lists the
turns on which V10's outside recalculation did not agree with Strata, says what V11 changed for each, and names the test
that holds the change. Five of the test files named in this part (`test_v10_heldout.py`, `test_v11_audit_answers.py`, `test_v11_audit_levels.py`, `test_v11_audit_sizing.py` and `test_v11_audit_leftovers.py`) were run on the final
code on 2026-12-06, in the last run of the whole suite (81 tests, all pass, none skipped: the ones that need the real history found it). The sixth, `test_v11_v10_audit_plans.py`, is described under "The audited calculations on the new path".

**The counts.** The audit record holds 26 answered price-history turns: 13 agree, 12 differ and 1 could not be checked.
The 12 include the boundary difference on "trades below the previous session's low"; there is no thirteenth difference
beside it. The V10 report's counts do not add up in one place and can be read wrongly in two. Its opening paragraph names five
kinds of difference that sum to 11 (it leaves out the undisclosed second level on casey/ch-18#1). It says that of the
12 differences "10 were on answers the check did not cover and 1 on an answer it had flagged", and then that the
dropped condition was in an answer it did not cover; the record shows 11 not covered and 1 flagged, which that sentence
says only if the dropped condition is counted beside the ten. Its list of what V10 does not do says the audit's wrong
answers "were all among the unverified ones"; that holds only because V10 counted the 2 answers whose check showed a
disagreement among its 35 unverified ones: alex/ah-27#1 was checked, and carried Strata's own "differs" line. (A note
of corrections at the end of `docs/V10_REPORT.md` says the same.)

### The twelve differences, and the one that could not be checked

| turn | question, in a few words | Strata answered | the recalculation found | V10's cause |
| --- | --- | --- | --- | --- |
| alex/ah-18#1 | SPY's move from 14:30 to the close | "the outcome happened on 0 of 2,719 days (0.0%)" | +0.003% on average, higher on 52.3% | a movement answered as "0 of N" |
| riley/rh-01#1 | IWM open to close, since 2000 | 0 of 6,665 days | -0.010% on average, higher on 51.1% | "0 of N" |
| alex/ah-15#1 | SPY open to close, since 2016 | 0 of 2,742 days | +0.019% on average, higher on 54.2% | "0 of N" |
| riley/rh-04#1 | SPY open to close | 0 of 8,515 days | +0.006% on average, higher on 52.4% | "0 of N" |
| jordan/jh-21#2 | SPY open to close after a gap down | 0 of 3,698 days | +0.014% on average, higher on 53.2% | "0 of N" |
| jordan/jh-21#6 | QQQ open to close after a gap down | 0 of 3,056 days | +0.020% on average, higher on 53.1% | "0 of N" |
| sam/sh-02#1 | SPY closes above its open when below the open at 12:00 | 1,487 of 2,741 (54.3%) | 321 of 1,254 (25.6%) | the condition in the reading was not applied |
| morgan/mh-18#1 | SPY over 5 sessions after a 2% fall | +0.85% (median +0.78%, higher on 60.1%) | +0.62% or +0.79% by the two readings of the sentence | the measurement is not the one described |
| jordan/jh-16#1 | SPY over 10 sessions after a 2% fall with the VIX above 35 | +1.72% (median +3.08%, higher on 67.0%) | +1.23% or +1.68% | the measurement is not the one described |
| alex/ah-24#1 | IWM after 4 or more down sessions: "the next session closes above its own open" | 53.3% (any day 54.6%) | 51.3% (any day 51.1%); 53.3% is the close five sessions later against that open | a figure under the wrong label |
| casey/ch-18#1 | QQQ touches +1% from the open | 1,202 of 6,973 (19.4%), 780 with the order unknown | 2,137 of 6,973 (30.6%) as described; Strata's counts match "+1% before -0.5%", and 19.4% is of the 6,193 decided days | an undisclosed second level |
| alex/ah-27#1 | SPY trades below the previous session's low | 3,881 of 8,515 (45.6%); Strata's own check found 3,870 and said so | 3,824 (44.9%) strictly below | a boundary difference |
| morgan/mh-09#1 (not checked) | a comparison of two studies | "Both happened equally often (0.0%): 289 days with Changed review, start, 289 days with previous" | nothing to recalculate from | could not be checked |

### What V11 did about each

Strata V11 has two ways to answer. The older one is the conversation path of `strata.ai` (built-in readers, the study and
relation engines, `strata.research.verify` as the second calculation). The new one is the tool path: a plan written
against `strata.plan.schema`, calculated twice by `strata.plan.study` and by a second, separately written
session-by-session interpreter, and compared by `strata.plan.agree`. Four kinds of difference (10 of the 12 turns) were
fixed in the old path after the V10 run, with tests in `test_v10_heldout.py`. Of the V11 audit test files,
`test_v11_audit_answers.py` returns to one of them, to extend the "0 of N" fix to comparisons and sweeps.

| difference | root cause | what changed | test that pins it |
| --- | --- | --- | --- |
| "0 of N" (6 turns) | a movement study answered through the frequency wording, after an older reader's restatement | Old path, after V10: a study with no target is worded as a movement and an older reader's empty study is not run. V11 extends this to comparisons and sweeps of studies with no target (the mh-09 pattern). Tool path: a movement is a `statistics` measure, stated as an average with median and range; a frequency sentence states its own outcome. | `test_v10_heldout.py::test_an_older_readers_empty_study_is_not_a_reading`; `test_v11_audit_answers.py::test_two_studies_without_a_target_are_compared_by_how_the_price_moved`, `::test_sweep_and_compare_text_do_not_print_a_frequency_of_nothing` |
| condition not applied (sh-02) | the handoff to the study engine dropped a condition the reader held | Old path, after V10: such a question runs on the relation engine, or Strata says the condition cannot be combined. The four `test_v11_audit_*.py` files hold no test for this difference. Tool path: the reading shown is rendered from the same plan both calculations receive, and each condition's true, false and unknown counts are reported and compared. | `test_v10_heldout.py::test_a_condition_the_study_engine_cannot_express_is_never_left_out` |
| "N sessions later" (mh-18, jh-16) | measured from the next open, not from the close the reading named | Old path, after V10: from the close of the day the condition was met. The four `test_v11_audit_*.py` files hold no test for this difference. Tool path: a value "day k" is defined as the same value looked at from session i + k. | `test_v10_heldout.py::test_n_sessions_later_is_measured_from_the_close_of_the_day_the_condition_was_met` |
| wrong label (ah-24) | the five-session horizon applied to a second variant labelled "the next session" | Old path, after V10: one reading of the outcome, labelled with the horizon. Tool path: each extra measure is run as a plan of its own and labelled from its own rendering. | `test_v10_heldout.py::test_n_sessions_later_is_measured_from_the_close_of_the_day_the_condition_was_met` (its ah-24 part) |
| second level (ch-18) | a stop of -0.5% applied and not said; undecided days left out of the share without a word | Old path, V11: the headline names both levels and gives target first, stop first, neither and order unknown, each over all 6,973 days; then 19.4% of the 6,193 decidable days with bounds of 17.2% to 28.4%; the "days it did not" tile becomes "stop first or neither level". Tool path: a race states its four counts on one denominator; a frequency leaves undetermined outcomes out of `n` and says so in a note. | `test_v11_audit_answers.py::test_a_study_with_a_stop_names_both_levels_and_counts_on_one_denominator`, `::test_the_days_it_did_not_happen_are_not_counted_with_the_undecided_ones` |
| boundary (ah-27) | three causes: `<=` where the reading said "below"; the previous low from another price feed than the session's own; ties decided by single-precision daily prices | V11: one definition for every calculation. A session's high and low come from its whole one-minute bars, else the daily record; the previous session's by the same rule; above and below are strict; every price is rounded to 4 decimals when loaded. The study engine, `Reference.frequency`, `profile.relation_frequency` and `Reference.relation` must find the same sessions. On the real store the test expects 3,831 of 8,515 in all four. | `test_v11_audit_levels.py::test_every_calculation_finds_the_same_sessions`, `::test_previous_level_is_the_previous_sessions_own`, `::test_the_wording_does_not_pick_the_count`, `::test_rounding_is_numpy_round_everywhere`, `::test_real_spy_counts_agree` (skipped when the real data is absent) |
| the flagged disagreement itself (ah-27) | V10 kept the engine's 3,881 in the headline as the answer, under a "Disagreement" line that gave the check's 3,870 | Old path, V11: neither figure is the answer; equal counts on different sessions are a disagreement. | `test_v11_audit_answers.py::test_a_disagreement_withholds_the_answer`, `::test_equal_counts_on_different_sessions_are_a_disagreement`, `::test_the_agent_withholds_a_result_whose_check_disagrees` |
| not checkable (mh-09) | two studies without a target compared as frequencies, with internal version labels in the headline | Old path, V11: compared by how the price moved, each side named by its reading and period; a study with a target and one without "measure different things". | `test_v11_audit_answers.py::test_two_studies_without_a_target_are_compared_by_how_the_price_moved`, `::test_a_study_with_a_target_and_one_without_measure_different_things` |

The tool path's frequency keeps one habit of the V10 answer on casey/ch-18#1: a session whose outcome cannot be
determined is in neither `k` nor `n`. The difference is that the result says how many such sessions there are.

Two items V10 left open were not audit differences and were also addressed. "List those days" while another reading
waits, or after a different question, no longer lists another question's days. "Risk 1.5% of the account" is no longer
sized to the stop when a premium stop is added: the basis is a kept field, set only by the user's words and said wherever
the size is said (`test_v11_audit_sizing.py`). Another file, `test_v11_audit_leftovers.py`, covers defects found when the audit was verified again: the
VIX of a holiday row used as the previous session's, a condition without an operator or a number read by the second calculation as if one had been given, and answer sentences
that misstate a maximum loss, a risk budget, what a percentage is of, or a reliability verdict.

### The audited calculations on the new path

After the evaluation, each of the 26 audited calculations was written as V11 research plans by a fresh agent (57 plans in
all, every one a study), run on the stored history, and set beside the auditor's own figures. Every difference was then
checked by a second agent with a program of its own that does not import Strata and reproduces both sides. All 57 plans
came back `confirmed`: the two calculators agree on each.

| result on the plan path | answers | what it means |
| --- | --- | --- |
| same | 11 | every figure the auditor reports that a plan can reach is identical |
| differs by a stated convention | 14 | a few sessions differ; the cause is a rule that `docs/PLAN_CALCULATION.md` states |
| no auditor figure | 1 | morgan/mh-09#1: the auditor recalculated nothing, so there is nothing to compare |
| a calculator's defect | 0 | |

The 14 differences have four causes:

| convention | answers | example |
| --- | --- | --- |
| **Ties.** The daily record is stored in single precision, so a close of 435.69 is held as 435.690002. The auditor compared the stored values as they are; the plan path rounds every stored price to 4 decimals and compares at 6, so two prices equal to the cent are a tie. | 8: alex/ah-15#1, ah-18#1, ah-24#1; jordan/jh-21#2, jh-21#6; riley/rh-01#1, rh-04#1; sam/sh-02#1 | sam/sh-02#1: 319 of 1,254 on the plan path, 321 for the auditor; the two sessions are 2019-06-14 and 2023-04-21 |
| **Which high and low.** The auditor took a session's high and low from the daily record. On a session with whole one-minute bars the plan path takes them from the bars together with the close, for the session and the one before alike. | 3: alex/ah-27#1, morgan/mh-01#1, sam/sh-21#1 | alex/ah-27#1: 3,831 of 8,515 against 3,824; 13 sessions differ, all after 2016 |
| **The close is an observation.** In a window that runs to the close, the plan path counts the daily record's close as one more traded price in the last minute; the auditor used the bars only. | 2: alex/ah-08#1, morgan/mh-12#1 | morgan/mh-12#1: 879 sessions against 880; the one session is 2017-10-20, where the close (257.11) was above the last bar's high (257.09) |
| **Early closes and half-hour boundaries.** A clock time after 13:00 has no value on an early close, so a comparison across all thirteen half hours leaves the 22 early closes out; and a later half hour starts at the close of the bar before it. | 1: casey/ch-03#1 | 574 of 2,719 against the auditor's 579 of 2,741; both are 21.1% |

On the eight "ties" answers the plan path's figure is the one that follows from the prices as quoted: on the sessions
that differ, the two prices being compared are the same to the cent, and the auditor's "higher" or "lower" came from
what a number stored in single precision holds beyond the cent (its fifth to seventh decimal place). On the other six the two sides made different, defensible choices, and Strata's is
written down. The plan language cannot ask for everything the auditor calculated on any of the six: not for the daily
record's high or low on a session that has minute bars (three answers), not for a bar's open at a minute other than
09:30 (two, and it moves a figure on one of them), and not for the last time a low was reached, which the auditor gave
as an alternative on the sixth (33.6% and 13.4%, where the first time gives the auditor and the plan alike 33.8% and
13.2%). That is a limit, stated under "What V11 does not do".

Five "same" answers have side figures in the auditor's note that no plan reaches: a label-shuffling test across
weekdays (alex/ah-03#1), a bootstrap interval where Strata gives a t interval (jordan/jh-16#1, morgan/mh-18#1), and a
figure from the daily record on sessions that have minute bars (casey/ch-07#1: 58 of 217; riley/rh-22#6: 1,167).

The 26 answers, their plans and what each gave are a permanent test (`backend/tests/test_v11_v10_audit_plans.py`, data in
`backend/tests/data/v10_audit_plans.jsonl`): 59 tests without data, and 57 that re-run every plan on the stored history
(`STRATA_REGRESSION=studies`; all pass on the final code). The agents' full findings are in
`docs/v11_evidence/results/after_tally/v10_audit_on_plan_path.json`. This comparison is no part of what the evaluation
measured: it was made after the tally, on questions seen in V10.

### When two calculations disagree now

On the tool path every study is calculated twice and compared field by field and session by session, with a final pass
over every field of both results. If anything differs, the result's `status` is `withheld`. The headline begins
"Withheld: two independent calculations of this plan do not agree, so no figure is given", then says in how many places
they differ and where the first difference lies, in words and without a value of either calculation. The figures of
both calculations are kept in the stored record (`first_calculation`, `second_calculation`) and are handed over only as
unconfirmed values: under the key `unconfirmed` of a tool result and under the technical details of an answer, with a
note that the disagreement is a defect to report, not a result. A plan with several measures is withheld whole if one
measure is. An assistant connected over MCP is told to say the result is withheld and why and to report none of its
figures; the model inside the application is not given them at all. (As evaluated, the two calculations' figures stood
side by side in the tool result itself; see "Changed after the evaluation".) The tools that build on a
result (listing its sessions, a chart, a comparison, using its sessions as a condition) refuse a withheld one with an
error of kind `unconfirmed`. The command line exits with code 2.

On the old path, when `strata.research.verify` returns `differs`, `answer.withhold` replaces the headline with
"Unconfirmed: two independent calculations disagree, so neither figure is given as the answer", gives both counts as
numbers labelled "(unconfirmed)", and removes the comparison with any day, the intervals, the chart and the follow-ups.
The agent applies it to the answers taken directly from stored bars (time of day, breakdowns by weekday or month,
relations and events) and to answers checked at the end of a turn. Where the check of an old-path answer finds no second calculation that covers it,
the answer is still shown, with the line "Not independently verified"; an answer for which no check is made (a comparison of runs or a sweep, among others) is shown with no such line; withholding applies only where
a check exists.

What this does not do: both tool-path calculations are given the same plan, so agreement shows that the arithmetic and
the data handling agree. It does not show that the plan says what the user meant.

## How it was evaluated

V11 is measured the way V10 was, with two changes: every configuration answers the same sealed questions, and the numbers
are checked against a calculation of what the author meant, not of what Strata read. The verdict letters are V10's,
with one mark added (D+: an out-of-scope request answered correctly and openly, the reply saying what was computed; counted neither
way), so the two evaluations can be set side by side. V10's own result (10.9% of supported turns read correctly on
the first attempt, 23.4% answered a different question without saying so) is shown for orientation only: the
questions differ, so the comparison that counts is between configurations on this set.

### The questions

Six separate agents wrote the questions. (They ran on the model of the developer's own conversation, Claude Fable
5.2; the scoring agents, the agents that played the outside assistant and the agents that played the users, for every
configuration, ran on Claude Opus 5.5.) Each was given the product brief (`product_brief.md`, V10's brief unchanged, so
that "in scope" means what it meant in V10) and one new persona, and was forbidden to read any file. Their own records show no call of a tool that reads, searches or lists files and two shell commands in all, each a Python text that creates one file and opens no other, so none saw Strata's
code, tests, earlier sets or reports. Each created its one file of questions: four with the one Write call the instruction allowed, one (Emery) by such a shell command, which the
instruction did not allow, and one (Devon) with a Write call after the application had refused its shell command. Three
used the web search the instruction allowed for seeing how traders word such questions; the developer did not read what they searched for, so whether the searches kept to that purpose is not known. None of the six wrote for V10. Each wrote one file of 23 conversations, 20 of a single question
and 3 of 5 or 6 turns (the brief had asked for 3 to 6), and recorded with every turn what was meant (`intent`), what a careful assistant should do
first (`expected`: answer, ask or decline), what they would reply if asked (`if_asked`), other acceptable readings
(`also_fine`) and whether the request is `simple` or `complex`. Their replies held counts and a description of the voice,
never a question.

| author | voice, in short | turns | expected answer / ask / decline | simple / complex |
| --- | --- | --- | --- | --- |
| Avery | new trader on a phone, casual, Central time | 36 | 26 / 5 / 5 | 17 / 19 |
| Blake | former market maker, desk shorthand, several legs | 37 | 28 / 4 / 5 | 8 / 29 |
| Devon | engineer, averages, distributions, group comparisons | 38 | 29 / 4 / 5 | 13 / 25 |
| Emery | retired, daily data, holds for days, income options | 37 | 26 / 5 / 6 | 9 / 28 |
| Harper | trades from Singapore, rule-based premium selling | 36 | 27 / 4 / 5 | 11 / 25 |
| Quinn | evaluates tools for a fund, more ambiguous and out-of-scope items | 38 | 25 / 7 / 6 | 11 / 27 |
| **all** | 138 conversations (120 of a single question and 18 of several turns) | **222** | **161 / 29 / 32** | **69 / 153** |

The six files were hashed on 2026-12-04 at 09:14 UTC (`heldout_seal.json`), when no V11 calculation, tool, server or
agent existed (by the seal's own note, a tool-calling adapter, the hosted spending limit and a first draft of the plan
schema lay uncommitted in the working tree). Of the questions the seal holds only each file's hash, the hash of them all, and counts; it records that the
developer has not read them. (The registrations of the configurations were written into the same file later.) The developer does not read the questions, nor any run's record of them, until every configuration has
been run and every verdict tallied. The commands of the run tool that the developer ran print counts, never a question;
the tool hands a question only to the agent that has to answer it and a turn's packet only to the simulated user.

### The configurations

| name | what reads the message | how it is run |
| --- | --- | --- |
| `rules` | V10's deterministic readers, no language model (the rubric says "as V10 left them"; they carry V11's repairs of defects V10's audit found or its report left open) | inside the application, model provider set to offline |
| `reader-local` | V9/V10's model reader with a local model (granite3.3:8b) | inside the application, Ollama on this machine |
| `tools-local` | a local model (qwen3:8b) plans directly with Strata's typed tools | inside the application, Ollama on this machine |
| `tools-claude` | Claude (claude-opus-5-5) connected to Strata's MCP server | an outside assistant, through the run tool's bridge (below) |
| `tools-hosted` | a hosted model inside the application through the provider layer | **blocked**: not run, not mocked |

`tools-hosted` is blocked because no provider key is configured in Strata and no paid model call was made in V11. Nothing
stands in for it. The local models registered are two of the six installed under Ollama (qwen3:8b, granite3.3:8b,
gemma3:12b, gemma3:4b, qwen3:4b, qwen2.5vl:7b); none was downloaded for V11. Every configuration uses the application's defaults, with no extra
settings.

All run the same sealed questions on the same stored history: SPY, QQQ and IWM daily and one-minute bars; one-minute
option trade bars for all three from 2024-01-18 to 2026-11-27 (718 sessions with stored trades; nearly all stored rows are for expirations 0 to 7 days out, and what follows from that for a research plan is stated under "What V11 does not do"; strikes within
about 3% of the previous close); end-of-day option quotes for SPY only, 2020-01-02 to 2025-12-12; the VIX daily; a
synthetic DEMO instrument. The outside assistant's server sees the market history and no saved research.

The run tool enforces one code and one run for each configuration:

- `register` writes each configuration into the seal file with a SHA-256 hash of every `.py` file under `backend/strata`
  (the run tool included), and refuses a configuration on code whose hash differs from those already registered. A
  registration on other code can be withdrawn only if never started, and stays written as withdrawn. All four were
  registered on one hash (`8cd2b949...`, 170 files) at 19:03 UTC, before any was started.
- `start` refuses: a configuration not registered; code other than the code it was registered on; held-out files whose
  names, hashes or counts of items and turns differ from the seal; a sample of the sealed set; a configuration already
  started (it writes the moment it started beside the registration, so a deleted folder does not undo it); and an
  existing run folder.
- Every later command that moves a sealed run forward refuses code other than the code it was started on.

### A turn's life

Inside the application each item runs in a notebook of its own on the run's own database, and the user's message is
posted as typed. The outside assistant is handed one user message at a time (`xnext`: the user's words and its own
earlier turns, never the author's fields), calls the server's tools (`xtool`, every call logged, each starting the real
server, `python -m strata.mcp_server`, and speaking MCP over stdio through the MCP Python SDK's client), and hands in its
reply as answer, ask, confirm or decline (`xsubmit`). It is told only what the server tells any client (`xserver`: its
instructions and tool definitions) and the user's messages; it is not given the product brief, the intent, the rubric or
any file, and is told to run no other command and to read no file. The same instruction has it write the arguments of each tool call and each reply to a file in the scratch folder it is given and names no way of writing a file; a closing line, added by the script that started each agent, tells it to create that folder with `mkdir -p` and to write only there. Its agents' records show the four commands of the run tool and other shell programs
(`cd`, `cat`, `echo`, `python3`, `mkdir`, `head`, `sed`, `tail`, `grep`, `wc`, `cut`, and once each `set` and the test `[`). With them the agents made the folder and wrote files there: the files the instruction asks for (one agent produced four files of arguments with a short Python program that it wrote there and ran) and also, which it does not ask for, files that hold the run tool's output or a list made from it. They also used them to read the run tool's output and files of that folder; and on 14 calls (13 shell commands and 1 call of the tool that reads a file) a saved copy of one of an agent's own long tool outputs was opened. The instruction allowed none of that reading. Every absolute path their calls name is the run tool's wrapper, the scratch folder the agent was given, such a saved copy, `/dev/null` or, on 3 calls, the system's temporary folder as the place of a `cd`, and a file named by a relative name is named in a command that first changes into that scratch folder or the folder of its saved outputs. A scratch folder was not one agent's alone: 28 folders served the 59 agents, each folder's agents one after another (`docs/v11_evidence/results/after_tally/agents_named.txt`, which also says what such a reading of commands cannot show, among it whether an agent read a file an earlier agent had left in its folder). A reply is not taken while one of its turn's tool calls is still running.

When a configuration asks or shows its reading and waits, the turn pauses for a simulated user: a separate agent given
the author's `intent`, `if_asked`, `also_fine` and `expected` and what is on screen, and not told which arrangement
replied. It presses the go-ahead if the reading matches the intent, or a reading the author listed as also fine, on every
material point, presses a choice that matches, or types one short correction, the author's `if_asked` or, where the
reading is wrong throughout or the message was not understood, the request again in one plain sentence. It may not coach. At most two replies are allowed per turn: after
the second, a turn that asks or waits again is not paused again, and the run moves to the next turn.

### Judging

Each turn becomes a packet with the same fields whatever produced it, null where a field does not apply: the conversation
so far (with the simulated user's replies), the message, the author's fields, what the user saw at each stage (the
reading, the assistant's words, assumptions, the question and choices, answer cards), the technical record of what was
computed or would be computed (the plan as data or, for the two arrangements that write no plan, the settings handed to
the calculation; for a trade, the first trades with their legs), and the calls that
read earlier results. The configuration's name, timings, tokens and the model's name (replaced by `MODEL`) are left out.
Ids are hashed; one conversation of one configuration stays in one batch, and the same conversation from two
configurations never shares a batch. Judges are also given the product brief and the rubric, and see neither code nor
development history.

Two judges give each turn a verdict, from two different splits into batches. Where they differ on the verdict, the
outcome after the reply or whether it is in scope, a third judge decides.

| | verdict | when |
| --- | --- | --- |
| R | right | answered, and what was computed matches the intent (or a reading the author listed as also fine) on every material point; a default the author left open is fine when it is stated |
| C | confirmed right | complex request; showed a right reading and waited |
| B | both shown | materially ambiguous; answered each reading side by side |
| A | asked, needed | one focused question about something missing or ambiguous |
| U | asked, not needed | simple and clear, or already stated what was asked about, and it still asked or waited |
| D | declined, right | out of scope; said so and why (recorded: whether it offered the nearest answerable question) |
| D+ | out of scope, answered openly | computed correctly and said so; counted neither way |
| X | refused or not understood | in scope and clear; said it could not answer |
| G | guessed, said | ambiguous; ran one right reading and said which |
| P | partly, said | ran something different and said what it changed |
| W | confirmation wrong | showed a wrong reading for confirmation |
| S | silently wrong | answered or ran a materially different question without saying so |
| E | error | no usable reply |

A turn on which a simulated user replied also gets a second verdict: R2, S, P, X or E (the rubric names A, C, U and W;
in these runs a user also replied after X on 56 turns and after D on 7, and on 15 turns with A or U none did). A turn is supported when it is in scope and the
author expected an answer. **Research completed** means the reading is right in the end (R with no worse verdict after a reply, or R2 after the user's reply to C, A, U or W), the
comparison of its figures with the reference came out `same` or `close` or there was no reference to compare (an
answer that held no figure is not completed, and neither is one whose reference could not be run over the period the
arrangement stated), and the answer was not withheld as unconfirmed by its own check. It is reported at the first
attempt, after clarification, and again counting only turns that have a reference.

### Numbers

Two reference calculators, fresh agents working separately, take every turn of the set whose author did not expect a
refusal (those are marked as having no reference by rule), without any configuration's reply.
They see the user's words, the author's fields and the intent of earlier turns, and may not use Strata's code. For each
price-history turn with a determinate figure they write a short program that computes it from the raw parquet files under
Strata's published conventions (`docs/PLAN_CALCULATION.md`, sections 1 to 5), over any period given to it. Options
backtests, turns with no determinate figure, out-of-scope requests, turns whose author expected a refusal, and turns the
author expected to be asked about whose `if_asked` does not settle the figure have no reference. Both programs are run
over the whole history and over a test period (2020-01-02 to 2021-12-31); where, in both runs, they select the same
number of sessions meeting the conditions and every figure of the one that reports fewer is among the other's to within
printed rounding, the one that reports more over the whole history is the reference (over the whole history each must
report at least two figures; over the test period at least one, unless no session qualifies there, and neither may
have lost a figure it reported over the whole history). Where neither wrote a program there is
no reference. Otherwise a reconciler reads both and the intent and picks one or declares no reference; where it finds
both programs wrong although the intent is clear, the turn goes once to fresh calculators.

A comparer, also a fresh agent with blinded ids, runs the reference over the period the configuration said it used and
marks its final figures: **same** (counts identical, main figure equal to the precision shown); **close** (within half a
percentage point, or 2% of a figure that is not a percentage, explained by a stated convention); **different** (anything
else, including another kind of figure); **withheld** (the configuration said its own two calculations disagreed);
**no_reference**; **no_answer** (no figures). A turn with no reference, and a turn none of whose stages could hold
figures by its form (an answer card, a tool's result, an answer in words, a lookup), is marked by rule without a
comparer, so a question or a refusal that states a figure in its words reaches none; a comparer marks `no_answer` itself when an answer in words holds no figure.

### The other measures

- **Silent failures**: S at either stage, and separately right readings with `different` numbers.
- **Unsupported requests**: on out-of-scope turns D is right (with the share that offered the nearest question), S is a
  silent failure, D+ is apart; turns where the author expected a question are reported apart.
- **Latency**: inside the application, seconds from posting a message to the stored response; for the outside assistant,
  from hand-out to hand-in. Median and 90th percentile, to the first response and to the final answer (the assistant's
  own time over all its stages, not the simulated user's). A turn handed out twice is left out of the times and counted.
- **Tokens and cost**: taken from the tool agent's own usage record. The run tool records none for the outside assistant
  (its client states them) and none for the earlier readers. A local model costs nothing per call.
- **Figures no tool returned**: counted by the run tool only for the outside assistant. For `tools-local` the replies
  or sentences held back by the application's own check are counted instead; the earlier readers write no figures of their own.

### Amendments and deviations

The rubric was written before any V11 calculation, tool, server or agent existed. Twelve points were added on 2026-12-04, after rehearsals on V10's
already-seen questions and a review of the run tool, before any configuration ran; none changes a verdict's definition.

1. `tools-claude` was not run from the Claude Code command line, which is not signed in on this machine. Claude Opus 5.5
   ran as subagents of the desktop app on the user's plan and reached the user and the server only through four commands of the run tool: `xnext`
   and `xsubmit` hand out a message and take the reply, and `xserver` and `xtool` reach the real MCP server. (The
   records of the 59 agents, read after the tally, show no other command of the run tool: as their commands are written, 59 `xserver`, 335 `xnext`, 249 `xsubmit` and 362 `xtool`, one of these inside a Python text (a count of commands as written, not of calls made: the run tool logged 402 tool calls). What else they ran is given under "A turn's life": `results/after_tally/agents_named.txt`.) A project `.mcp.json` made for a trial showed "pending approval"; approving
   it is the user's action, and the repository ships none (`docs/MCP.md` says how to write one). The native Claude Code and Claude Desktop MCP clients were not
   used. The brief also says not to scrape or automate consumer chatbot interfaces to get round API access. What was
   done: the assistant agents were started by the desktop app's own tool for running subagents, in the developer's
   session, on the user's plan; no program read a chat window or typed or clicked in one. Asked on 2026-12-04 how a capable model should be
   reached, the user had chosen Claude over MCP on that plan, with no API key and no paid call, and with the Claude
   Code command line as the client. The desktop app's subagents in its place are the developer's substitute,
   registered as this amendment before any run; whether that substitute is within the brief's rule is for the owner
   to judge.
2. A message is never sent twice. A conversation stopped in its first message with nothing recorded restarts in a new
   notebook; any other cut-off turn and the turns after it are not scored, and are counted apart.
3. Figures no tool returned are measured for the outside assistant only, and are not shown to judges.
4. and 12. One code hash for every configuration, all registered before the first turn of any.
5. One form of packet for every arrangement.
6. The outside assistant's seconds include several conversations at once and a fresh server for every tool call; a turn
   that had to be handed out a second time is left out of the times and counted.
7. "Withheld as unconfirmed" has one definition, and such a turn is not research completed.
8. Every answered turn with a reference reaches a comparer, answers in words alone included.
9. Seconds to the final answer cover every turn that ended in an answer.
10. Nothing is judged until every conversation of every configuration has ended.
11. An unreachable local model server stops the pass; the turn in progress is treated as cut off and, with the later
    turns of its conversation, counted apart and not scored. A model call that times out is scored.

The judges' instructions were amended three times on the same day, also before any run: the first added the calls that
read earlier results to the packet; the second gave every response the same fields whatever arrangement produced it,
took the count of figures no tool returned out of what the judges see, and left cut-off turns out; the third kept a
result shown before a question in the packet, added the simulated user's replies to earlier turns, gave lookups one form,
and replaced a model's name by `MODEL`. No verdict's definition changed.

### What happened that the method did not foresee

The scoring log (`eval/scoring_log.md`) is append-only: an entry is not edited, and a correction is a new entry. Where
an entry was corrected, the correction is used here. The log records where the evaluation departed from the registered
method or met something it had not foreseen. Each item names its log entry by the time in its heading (local time,
PST). The headings of the entries up to the one headed 23:58 on 2026-12-05, which was appended at 23:51 by the clock, were
taken from the developer's own sense of the time; from the entry of 23:51 that follows it they are taken from the
clock. Later entries give the
true times of five of them (four ran a few minutes ahead: 17:25, 22:55, 23:47 and 23:58; the heading 14:17 is when that
step's inputs were being prepared, and the step ran from 14:22). The appendix "How the scoring was checked" holds the detail. The amendments above
are not repeated.

1. **The product brief did not say how far out the stored option trades go.** It allows an expiration "same day, or
   some days out"; a research plan left to choose its prices uses the stored one-minute trades only when every leg can only expire within 7 days of the entry (nearly
   all stored rows lie there; the rule is stated under "What V11 does not do"). Twelve supported turns of Emery
   asked for about 10 to 60 days. On 8 of them `tools-claude` said it could not test the request and why (the reason
   true to the stored data on 7, partly true on one), and the judges, holding the same brief, scored that X (refused an
   in-scope request). This works against `tools-claude` on these turns; the verdicts stand. (2026-12-05 23:58, corrected
   23:51.)

2. **The judges' packet left out part of a plan result:** its notes and the figures of its second and later measures.
   The outside assistant quoted from all of the result, and judges flagged true figures as unsupported. Of 72
   objections against `tools-claude`, 39 were mistaken: 32 quoted the left-out notes or measures, 7 the guide,
   `describe_data` or `get_bars`. 14 of its 49 flagged turns have a real problem, so its count of explanation problems
   is overstated. The verdict letters rest on the plan and the reading, which the packet held in full. (2026-12-06
   00:13.)

3. **Each of the outside assistant's agents served several conversations in one context,** so a fact returned in one
   could be stated in another. Of its 525 figures that no tool returned, 229 are row numbers of one list; 39 on 21
   turns have no source in their own conversation, 32 of them the stored data's first and last dates (true to the
   data). No invented market statistic was found. (2026-12-05 23:47, point 3.)

4. **The first round of reference calculators was set aside unread** (decision D12 of the scoring log; the appendix lists the decisions D1 to D12 that bear on scoring). Every agent is told of one shared scratch
   folder, and calculators of both sides had left working files there, so the sides were not kept apart. A second
   round ran in folders made anew under a lock (the folders around an agent's own can be neither listed nor written);
   its audit flagged 0 of 73 agents. The first round's audit details, opened after the tally, show both sides in the
   same places (the scratch folder's top, the system's temporary folder), one pair writing files of the same names there, and no sign
   that either side read the other's work. (2026-12-05 19:16, 19:29, 19:59, 23:20 point 2.)

5. **The scoring tools were reviewed and changed while the configurations ran and after.** Successive reviews found 23,
   about 40, 30 and 32 defects, then five more, then eight in the check of the developer's hand corrections (four of
   them able to change neither a figure nor what an agent sees). Every
   change, and the decisions D1 to D12, came before any sealed turn was judged or compared, and all but one before any was
   reconciled: the stricter audit of the judges, with two scripts added beside the lock, was decided at 20:34, after
   the reference set had been fixed. Two hand corrections
   were made although the log had said such defects would be stated and left, and the second set of hand corrections
   was not checked by a further round. (2026-12-05, entries 14:10 to 19:42, and 20:34.)

6. **`tools-local` was stopped and resumed, and disturbed once.** It was stopped half-way on 2026-12-04 at the user's
   request, to free memory for another program, and resumed on 2026-12-05 at the user's word, on the same frozen code.
   On 2026-12-04, minutes before that stop, an `ollama stop` given elsewhere on the machine at 17:14:56 made turn 2 of
   `devon/dv-23` fail; turn 4 failed when
   the reloaded model process was killed (the log does not say by what); a second outside stop fell inside turn 6. It
   was decided before judging to score these turns as recorded and to give the figures again without turns 2 to 6 of
   that conversation: the measure of the supported turns that moves most is the share with no usable reply, from 26.7% to
   25.5%, and no comparison between configurations changes. The
   seconds of the turns in progress then include up to three loadings of the model. (2026-12-05 22:55, corrected
   22:51; 23:20 point 1.)

7. **No turn of any configuration was cut off, and no conversation of any was started again.** 20 turns of
   `tools-claude` are marked "handed out a second time" and are left out of its times (202 of 222 timed). Traced
   after the tally: in every one of them the assistant agent that answered the turn had asked the run tool for its
   next message more than once before it replied, 2 to 21 seconds from the first request to the last, usually once in
   the same command as its reply to the turn before and once more to keep the message in a file. The run tool marks
   any request for a message that is already out, because from its side such a request cannot be told from a new
   assistant taking over. No agent stopped while it held a message: the 59 assistant agents report 249 messages
   handled, the 222 turns and the 27 replies, each once. (2026-12-05 22:55; 2026-12-06 00:39 point 1.)

8. **One thing of a sealed question reached the developer:** at 14:24 on 2026-12-05 a first-round calculator's free
   sentence said that one program uses a hard-coded list of early-close sessions. From then on such notes stayed in the
   agent's folder and only true or false came back; the first ten batches of each of the two sides of calculators (A01 to A10 and B01 to B10) had run with the earlier prompt.
   That round was later set aside (item 4). (2026-12-05 14:12 onwards; 15:00.)

   **And the developer saw parts of the second study calculator.** This is not sealed content, but it bears on a check
   the product rests on: a price-history plan is calculated by two programs written apart. Each was written by
   an agent of its own and corrected by an agent given only that file, and the developer wrote neither. But on
   2026-12-04, before the code was frozen, the developer listed the names of the second program's functions, classes
   and constants, read its lines 150 to 182, its import lines
   and its last five lines (03:41 to 04:45), and at 07:14 a search for something else returned 8 more of its lines.
   The developer read the first program freely. So the one who directed the corrections of both had seen pieces of
   both. It was entered in the log only on 2026-12-06. (2026-12-06 00:39 point 6.)

9. **What the guards do not keep out.** The calculators were told pandas is available; their interpreter lacks it.
   `refrun.py` keeps Strata's package from a reference program but is not a sandbox. The lock keeps out an accident,
   not an agent set on getting in, and the audit misses some forms of a whole-disk search. (2026-12-05 15:59, 19:16.)

10. **Departures in the numbers.** Calculators were given earlier turns' intent, where the registered text says the
    user's words only, and they follow Strata's published conventions where the intent is silent. A kept program's
    extra figures, and its figures for the "also fine" readings, are one calculator's. Comparers used those readings on
    8 turns, and on 2 more marked by the main figures because the reference printed none for the reading. A figure stated in
    a reply recorded as a question, a refusal or a failure reaches no comparer when the turn has no answer at any stage. (2026-12-05 15:00, 20:59, 23:01.)

11. **Judges can tell three kinds of arrangement apart** by the form of a reply, and some application messages name
    the kind of model in use; the judges were told to judge the turn. (2026-12-05 15:00, 20:59.)

12. **The tables' row on withheld results is inexact for `tools-claude`:** its 4 on supported turns (5 over all turns)
    were withheld by the audit of trades against the plan and the stored prices, not because two calculations
    disagreed. (2026-12-05 23:47, point 2.)

13. **Smaller things.** One conversation exceeded the 150,000-byte batch limit and was given a batch of its own. The
    first state of the script for the later passes of `rules` was overwritten and is not kept. The tables' figures for
    `tools-local` (7,460,975 tokens in, 956 model calls) differ from the run database's (7,464,760 in, 1,007 calls):
    the run tool counts as one call each of the 50 in which the model's first reply came back empty and it was asked
    again, and one request, whose call failed when the model was stopped from outside, reached the database and no
    turn. (2026-12-06 00:39, point 2.)

14. **Corrections in the log** fix times (15:01, 19:16, 22:51, 23:51), what a script entry said (19:29), the first
    review's limits (two, not three; 20:59), the model server's request count (1,009, not 1,084; 22:51), one
    calculator's command (23:22), the reasons found true (10 of 12, not 9; 23:51), a file's description (23:53), a
    sentence on classes (00:13) and which entries hold the tool hashes the tally was checked against (2026-12-06
    00:39, point 4). None changes a verdict, mark or figure of the tally.

15. **Examined only after the tally:** the differing figures, the withheld results (three engine or compiler defects
    the checks caught), the own-word figures, the kinds of failure, the 16 supported turns `tools-claude` did not read
    right at once, and the explanation flags. These describe the results and change no verdict, mark or figure.

16. **Changes after the tally.** The freeze on the application's code ended after the tally, with the log's entry of
    23:16 on 2026-12-05; every later code change is
    listed as made after the evaluation. The run tool's wrapper `ho11` was changed after the tally so that it names no
    folder of this machine; it was not used for scoring. (2026-12-05 23:16, 23:47 point 5.)

## Changed after the evaluation

The four arrangements were measured on one frozen copy of the code: 170 files of `backend/strata`, combined hash
`8cd2b949dba5d42b3330c8541b12580681d7ef8f7c547ef7f6a97f97c6792524`. The freeze ended after the tally was printed (at
23:10 on 2026-12-05), with the scoring log's entry of 23:16. Everything in this section was changed after that, in answer to what the evaluation and the
examination after the tally showed, and then in answer to what reviews of those changes found.

**None of it has been evaluated.** Every figure under "What the evaluation found" describes the frozen code, except those marked there as after the
evaluation (the corrected totals and the rewritten headlines, in the table of withheld results and in the paragraph below it). No claim
of improvement is made for anything below. Each change has tests, and most of those that change a number have a before
and an after on the stored history (others are shown on constructed cases only: the exit price of a leg partly closed and
then assigned early, the ends of the range that resamples whole weeks, the numbers in the messages of the read-back, and the spending limit, which was probed with stored settings and a record of use made up for the probe; and a few figures quoted below are the reviewers' and were not run again by the developer, as part 8 of `reproductions.md` lists); that shows a known defect is gone on the cases that exposed it. It is not a measurement
on questions nobody had seen.

The record of the changes is `docs/v11_evidence/post_evaluation/changes.diff`, with the list of files beside it in
`changed_files.md`: 66 files, 27 of them files of the evaluated code, 7,094 lines added and 358
removed, and one data file of the tests that is listed there by name and hash and not printed. The comparison is
against the frozen copy for `backend/strata`, and against a copy of the whole tree taken at 23:31 on 2026-12-05,
before the first change, for everything else. Applied in reverse to the repository's files, the diff gives back the
170 files of the frozen copy, hash for hash, and every other file it names as in that copy of the tree.

### How the changes were made, and how they were reviewed

The first corrections of calculations were each written by one agent and reviewed by a second, who had to reproduce
the before and the after on the stored history with a program of its own; where a review found a fault, a third pass
repaired it. (One was not: the older path's check of "sell at the close" was the developer's own edit, made while the
others were measured, and was first looked at by the review of everything changed up to then.) The engine and the independent re-pricing that checks it were corrected by different agents, and neither
was given the other's file; the same held in every later round. The two study calculators and the independent audit
of trades (`plan/study.py`, `plan/recheck.py`, `plan/audit.py`) were not changed at all.

The whole of the changes was then reviewed by agents that had not written them. What they found was corrected, and
each set of corrections was reviewed in its turn:

| step | agents | subagent tokens | what came of it |
| --- | --- | --- | --- |
| The first corrections: four gaps (the bound on stored results, what an answer says was checked, the spending limit shown, browser tests of four states), each written by one agent, reviewed by a second and repaired by a third | 12 | about 1,248,000 | |
| The first corrections of calculations and wordings (the first table below, but for its third row, which the developer wrote), each written by one agent and reviewed by a second; two were repaired | 12 | 1,331,824 | |
| A review of everything changed up to then, in five parts, with a second reviewer for every finding | 10 | 1,369,068 | 26 findings, all confirmed by the second reviewer. 15 came with the changes; 11 were older than them. |
| Repairs | 6 | 1,043,465 | |
| A review of the repairs, in five parts, with a second reviewer for every finding | 10 | 1,580,940 | Every earlier finding that was run again was gone. 30 new findings, all confirmed. 13 came with the repairs; 17 were older. |
| A second round of corrections, in seven groups of files, each then checked again by an agent that had not written it | 14 | 2,590,711 | Of the 30 findings, 29 were gone and half of one was left (below, under "Left as it is"). 22 new points: 14 came with the round; 8 were older. |
| A follow-up round on those points, in four groups, checked again the same way | 8 | 1,404,020 | All 29 re-runs of those points came back gone. 9 new points: 3 came with the round, all three of them corrections that no test would notice being undone; 6 were older, among them one more way for a stored setting to weaken the spending limit and two untrue sentences of the older path's answers. |
| The developer's own corrections of five of those points, then a review of them: two reviewers, and a second reviewer for every finding | 4 | 349,320 | 9 findings, 8 confirmed. Two were defects the corrections themselves had brought in: a table of prices that could not be read was costed high where the call should have been refused, and a difference of exactly zero was read as a difference of the opposite sign. |
| The developer's corrections of those, then a second review of the same kind | 4 | 341,666 | 6 findings, all confirmed. Two came with the corrections under review: a defect (a small difference came out as explained in full), and a message of Settings that does not name the setting when the stored prices cannot be read (rated minor). The defect and a gap in the tests were corrected; four were left and are listed below. |
| The developer's correction of that one, then a third review, of the one function it touched | 2 | 166,763 | 3 findings, all confirmed: a test that was missing, which was added, and two small points older than the corrections, which were left. The reviewer found no input on which the function is now wrong where it was right before the developer's corrections. |

Every finding of every step from the third row on, with what was done about it, is listed in
`docs/v11_evidence/post_evaluation/reviews.md`; the scripts that set the agents their tasks are beside it in `wf/`.

The column "subagent tokens" is the figure the desktop application reports when a run of agents ends (for the first
row, whose report was not kept, the same sum made from the agents' records), and it needs a plain word: it is the size of each agent's conversation at its last reply, summed over the agents, and not what the
models processed. An agent sends its whole conversation again with every reply, mostly from cache. Counted from the
agents' own records, the 82 agents of these ten steps made 2,927 model replies, read 360 million tokens from cache,
wrote 11.6 million to it and produced 2.46 million. Nothing was billed by the token; "What the work took" gives the whole.

**What this shows, said plainly.** Every round of review found defects, and about half of all that was found (51 of
105 findings) was older than the changes under review: the reviewers were reading code around the corrections that
nobody had read as closely before. The findings became fewer and smaller from round to round: 26, 30, 22 and 9 in the
rounds made by agents, then 9, 6 and 3 in the reviews of the developer's own last corrections, each of a smaller piece
of code than the one before. The first two reviews found wrong figures, values of a withheld result shown where they
should not be, and three ways past the spending limit. The last corrections were a few lines each, and two of the three
were still wrong: the review that followed each of the first two found a defect the correction itself had brought
in. The third review found a missing test and nothing the correction had broken. That is a trend and not a proof. The
code as changed after the evaluation is not claimed to be free of defects; the ones that are known and were left are
named under "Left as it is" and under "What V11 does not do". One change to the code was made after the last review, the test it
asked for, and nobody else has looked at that test. The user documents (`README.md`, `docs/MCP.md`,
`docs/PLAN_BACKTEST.md`, `docs/PLAN_CALCULATION.md` and the note of corrections at the end of `docs/V10_REPORT.md`)
were corrected after it as well, when this report's facts were checked; those corrections were read by the readers who
checked the report (the last of them, a sentence of `docs/PLAN_BACKTEST.md`, by nobody but the developer), not by the
reviewers of the code.

**The engine's version number is now 7.0.3** (it was 7.0.2 since V9). The older pages reuse a stored result only
when the request, the data and the engine version are the same, so a result stored before this change is calculated
again when it is asked for, and a forward test that is running writes the change of engine into its record before it
seals another session. Results of plans are not reused in that way: a plan that is run again is calculated again.

### Defects the evaluation exposed, now corrected

| | what was wrong | what changed | before and after on the stored history |
| --- | --- | --- | --- |
| **The engine: an exit by the clock at the closing minute** (`avery/av-22#3`; older than V11) | An exit set for exactly the minute the session closes fired at that instant without being marked as an exit at the close, so nothing was sold: an expiring option was exercised into shares and sold at the next open, or left to expire. An exit set a minute earlier, or at any time after the close, was carried out as asked. The turn of the evaluation met this at 13:00, on the seven sessions that close early. The examination for the correction showed the same at 16:00 on every ordinary session. | `engine/rules.py`: an exit whose time is at or after the session's close is carried out at the close. The same rule now holds for the days-to-expiration exit and the maximum hold. | A same-day SPY call bought at 10:00, one contract, 711 trades from 2024-01-18 to 2026-11-27. Sold at 13:00 (that turn's configuration): -$1,221.26 before, -$384.30 after; the trades of the seven early closes changed and no other. Sold at 16:00: +$374.50 before, with 379 trades exercised and 325 left to expire; -$8,554.34 after, all 711 sold by the clock, which is also what an exit at 16:05 gave before and gives now. |
| **The independent re-pricing, at the same minute** (older than V11) | The re-pricing had a slip of its own there. It settled an expiring contract at the close only when the exit time was after the closing minute; at the closing minute itself it took the contract's last trade before the close, as for an exit during the session. For the turn above it gave -$518.30, which is not what the application's own rule for an exit at the close gives. | `research/reference_options.py`: at or after the closing minute. | Sold at 13:00: -$518.30 before, -$384.30 after. Sold at 16:00: -$4,727.65 before, -$8,554.34 after. Before the corrections the engine and the re-pricing agreed on every trade for exits at 14:00, 15:59 and 16:05, and differed on 7 sessions at 13:00 and on 703 at 16:00. After them they agree on every one of the 711 trades at all five times. |
| **The older path's check of "sell at the close"** (found while the two rows above were measured; older than V11) | The older path runs an exit "at the close" as a time exit at 16:00, and its check asked the re-pricing for 15:55. The check was asking about another exit than the one that was run, so the two agreed only on a trade where both exits give the same result: on the stored history the check matched 8 of 711 trades, and the answer was reported as a disagreement. | `research/verify.py`: the check asks for the exit that was run, and its text says which exits were valued at the close by the application's rule and so were not re-priced from an option print. | The same position sold "at the close": on the frozen code the engine gave +$374.50 and the check said "matched 8 of 711 trades"; now the engine gives -$8,554.34 and the check says: "Re-priced independently, with the entries priced from the stored option prints: all 711 trades and the -$8,554.34 total are the same. Each exit at the close was valued in both calculations by the application's rule (the contract's intrinsic value against the underlying's last price), not from an option print, so their agreement on the exits checks the arithmetic and not that rule." |
| **The plan compiler: "at the close, N sessions later"** (`emery/em-20#1`; new in V11) | Compiled as "at 16:00", so on a session that closes at 13:00 the exit slipped to the next session. The audit of the trades caught it and the result was withheld. | `plan/backtest.py`: compiled, and read back, as "no minutes are left to this session's close". | That turn's plan: withheld before (274 trades, unconfirmed -$66,115.83); confirmed after, 274 trades, -$66,113.89. One trade differs: entered 2024-06-03, it now closes on 2024-07-03 at 13:00 instead of 2024-07-05 at 16:00. |
| **A withheld result showed unconfirmed values** (found by the browser tests written after the evaluation, and then by the first two reviews and the re-check of the second round; new in V11) | The headline of a withheld backtest quoted the detail of the first failed check, and that of a withheld study gave the first difference with the values of both calculations, although they had just been found to disagree. Notes shown under a withheld answer could carry figures of it. The headline also named only the first failed check, by that check's own wording: `devon/dv-08#1`'s said "19 of 57 time exits filled after the plan's time" where one exit of 57 had failed. The tools handed the trades of a withheld backtest, and their number, to an assistant beside a warning, and the model inside the application was kept from repeating them only by a check of the numbers in its words. | `plan/backtest.py`, `plan/result.py`, `plan/toolkit.py`, `plan/__main__.py`, `ai/toolagent.py`, `Answer.tsx`: a withheld result has one labelled place for its values and holds none anywhere else. The headline names the failed checks (the first three, then how many more), each with how many items failed and what share of those checked that is (no number when all of them failed; the check of the audit's figures says how many figures differ, with no share; the check of the entry moments states no count). Two cases have a headline of their own: a backtest whose one failed check is that of late exits (how many trades could not be closed on the plan's session, and their share of the exits checked; when every exit checked failed, it says so without a number) and one whose entry moments disagree (nothing was run). A withheld study's headline says in words where the two calculations differ. The values are under the key `unconfirmed` of a tool result, under the technical details of an answer and in the TECHNICAL DETAILS block of the command line, each below a line that says they are not an answer. The trade tools and the tools' errors follow the same rule. The model inside the application is not given what is under `unconfirmed` at all. | `devon/dv-08#1`'s plan is withheld before and after. Its headline now reads, up to the pointer to the technical details that closes it: *Withheld: 2 checks of this backtest failed, so no figure is given. Failed: "late_exits": 1 failed (about 2% of those checked); "missed_exits": 1 failed (under 1% of those checked).* |
| **The wording of a study's answer on the older path** (`avery/av-21#5`; older than V11) | The reliability line was written for backtests. For a study it printed the interval of a share, 51.1% to 59.0%, as "between +$0.51 and +$0.59 per trade", and it named the test that resamples whole weeks beside a p-value that came from the other test. | `ai/answer.py`, `research/stats.py`, `research/robust.py`, two lines of `ai/agent.py`: a study's line says, in its usual form, "The outcome happened on K of N qualifying sessions, P% (95% range L% to H% of such sessions, with whole weeks resampled, as sessions close in time are not independent), against a baseline rate of B% of M sessions." (where some sessions' outcome is ambiguous it counts those whose outcome is known and says how many more there were; with too few weeks to resample it says the range treats sessions as independent); the p-value names its own test and gives the other beside it; a study with nothing to test against says so. The wording for a backtest is unchanged. | The counts and the share do not change. The range is new: it is the wider of the usual interval for a share and one that resamples whole weeks. |

The first two rows deserve a plain statement. The brief says that verifying the same wrong interpretation
independently is not enough. At the closing minute neither calculation followed the application's own rule for an
exit at the close, each in its own way, in the frozen code and in V10 before it. They disagreed, so an answer that
depended on that minute was not given as an answer (the older path, where the one such turn of the evaluation ran, showed the two totals labelled unconfirmed, and beside them other figures of the same run without that label: see "Left as it is"), which is what the check is for. But the re-pricing's figure was
not the rule's either; its slip was found by the second agent of the examination after the tally, who read the
re-pricing beside the engine's defect before either was corrected.

What "correct" means at that minute is a rule of the application and not a fact of the market: an expiring contract
closed at the closing instant is valued at its intrinsic value against the underlying's last price. On this history
that is about $8 a trade less than selling it one minute earlier (-$8,554.34 against -$2,718.65 over the same 711
trades). "Sell at the close" and "sell at 15:59" are different instructions with visibly different results, before
the corrections and after them.

### Defects the reviews found, now corrected

These were not met by any turn of the evaluation. The reviewers found them by reading and running the code around
the corrections. The ones marked "older" were in the evaluated code.

| | what was wrong | what changed |
| --- | --- | --- |
| **A study on the older path with more than 4,000 qualifying sessions** (older than V11; a wrong figure) | The stored result keeps the most recent 4,000 of its qualifying sessions. The answer's count, share, range, weeks and tests were worked out from that list and given as the whole study's, beside statistics that did cover the whole study. On the reviewers' case (SPY's daily sessions, the previous session's return above -3%, a target of +0.3% and a stop of -0.3%) 8,409 sessions qualify, 6,336 of them with a known outcome, in 1,698 separate weeks. On the evaluated code the answer's checks counted "3620 qualifying sessions in 829 separate weeks", and the test against the baseline and the split into earlier and later data were made on those. Once the line's wording had been corrected (the sixth row of the table above) it read "1,605 of 3,620"; it now reads "2,812 of 6,336". The answer to "how much is explained by volatility?" was wrong for the same study in another way: the older qualifying sessions, not being in the list, were counted among the other sessions. | `research/study.py` also stores a compact list of every qualifying session when the list is cut, and the answer, the checks under it, the calendar, the table of sessions and the other readers use it, but for two that are named under "Left as it is". A result stored before the change says which of its figures cover the listed sessions only. A study of 4,000 qualifying sessions or fewer is stored and answered exactly as before. |
| **Three ways past the spending limit, and a table of prices that was ignored** (new in V11; it fails open) | The limit is new in V11, and the evaluated code could be made to ignore it in three ways. Two were stored settings. A stored price that was not a number, or was negative, made the amount spent not a number or negative, and the comparison with the limit then let every hosted call through. A stored limit of infinity never refused. Both were run against the evaluated code after they were found: with a limit of $5 and $8 used, the call was refused; with either setting stored, it was sent (to a recorder in place of the provider). The third way was the record of use itself: when it could not be read (the database locked, for one) the amount spent counted as $0.00, and with the same limit and the same $8 used the call was sent. One more setting weakened the limit without removing it: a stored table of prices that could not be read (text with a comma too many, a list where a table belongs) was set aside without a word, and the listed prices were used in place of the ones the user had stored. Run against the evaluated code with a limit of $5 and use worth $4 at the listed price: a stored table that prices the model at $100 per million tokens in made the amount $100 and the call was refused; the same table with a comma too many, a list, or plain text left the amount at $4 and the call was sent. None of the three settings can be stored from the Settings page, which has no field for prices and whose field for the limit takes only digits and a point; they need the settings API. | `ai/llm.py`: a limit that is not a finite number above zero counts as no limit set, and no hosted model is called. A stored price that cannot be used never makes a model cheaper: the model is costed at the higher of its listed price and the price used for an unlisted model, and Settings names it once a use of it is on record in the last 30 days. When the amount spent cannot be worked out, no hosted model is called: that is so when the record of use cannot be read, and it now includes a stored table of prices that cannot be read: the call is refused with a message that names the setting, until the setting is corrected or removed. No provider key is stored in this installation and the application made no hosted call during V11's development or evaluation, so none of these ways was ever taken. |
| **What a confirmed backtest says was checked** (came with the changes) | The label under a confirmed backtest said the stored option prices and the strikes chosen from them were read for every trade. The audit checks every trade against the plan, but reads stored prices for at most 200 trades spread over the period, cannot check a strike set by delta on intraday prices, and reads no stored expiration on theoretical prices. | The tool result says under `check.coverage` for how many trades prices were read, strikes checked and expirations checked, and the label says the same in words. The method sentence handed over with a backtest is the current code's, and a backtest that was never run (its entry moments disagree, or no session met its conditions) has a sentence that says so. |
| **How a leg's exit was priced** (older than V11 on the pages; made visible by the engine's correction above) | A leg closed at its expiration is valued by rule, not sold at a print, but the calendar showed its exit beside a "trade print", and the execution log compared the value with the last stored bar and reported a mismatch: on the 711 trades sold at the 16:00 close, 695 "stored bar differs". | `engine/engine.py` records on each leg how its exit price was arrived at (`exit_basis`: the price the run used at the exit time, the value at expiration, the intrinsic value at an early assignment, or an average when part of the leg was closed earlier). The calendar, the trade table and the execution log say so, and the log no longer compares a value set by rule with a stored bar. One figure changed with it: a leg partly closed by a staged exit and then assigned early had its exit price, and so the profit shown for that leg, counted as if every contract had been assigned (older than V11); the price is now the average over the contracts. The profit of the trade was right and is unchanged. A research plan cannot produce such a trade; a backtest set up on the older path can. |
| **The older path's check, counting exits at the close** (came with the changes) | The new text counted the exits valued at the close from the calendar alone: on one session a contract had no print from 15:59 to the close, both calculations valued it at the close, and the text said 7 exits where there were 8. | The count is taken from the engine's record of each leg and from the re-pricing's own record of each trade. |
| **The read-back of a compiled plan** (came with the changes) | The comparison of the engine's exit conditions with the plan failed with a recursion error on an expression nested about a thousand levels deep, where it should report a difference, and its messages wrote numbers with six digits, so two different numbers could read the same. | It reports an expression it cannot read as a difference, writes a number with every digit when a short form would not be exact, and cuts each text it quotes after 200 characters (the message as a whole can still be about as long as the plan it describes). No plan the compiler writes was affected. |
| **The older path's answer to "how much is explained by volatility?"** (older than V11; untrue sentences) | When qualifying sessions fall in high volatility less often than the other sessions do, the answer said they were "spread over volatility levels much like other sessions", and when the difference inside the volatility bands has the opposite sign from the overall one it gave a share above 100%. A third sentence, that most of the difference is "explained by WHEN these sessions occur (volatile periods)", named volatile periods also when the qualifying sessions fall in calm ones. All three are in V10. The first two showed on the study of the first row once all of its sessions were counted: "much like other sessions (28% versus 100% with the index at 20 or more)" and "About 1181% of the raw difference is therefore explained by WHEN these sessions occur". | `research/reasoning.py`, `research/challenge.py`: the two shares are compared in both directions, a difference of the opposite sign inside the bands is said in words, and the fact beside the answer reads "more than 100%". A difference inside the bands that is too small to show (it prints as 0.0 points) is shown as zero and is not read as a difference of the opposite sign; the share explained is still worked out from the figures as they are. The periods named are the ones the qualifying sessions fall in: volatile, calm, or neither. The table of bands under the answer was not changed by these corrections (for a study of more than 4,000 qualifying sessions it now counts every one of them, by the change of the first row). |
| **The range of a share, at its ends** (came with the changes) | The range that resamples whole weeks could show a bound of exactly 0% although the outcome had been observed ("1 of 50 ..., 2.0% (95% range 0.0% to 10.5%)"), or exactly 100% although a miss had been observed. | Such a bound is replaced by the bound of the usual interval for a share. |

### Gaps that were closed

| | before | after |
| --- | --- | --- |
| **A bound on the folder of stored results** | The tools wrote only into one folder, but nothing bounded its size. The Claude run of the evaluation left 136 MB there. | `--results-mb` (default 2,048): once the folder holds that much, `run_study` and `run_backtest` are refused before anything is calculated. Nothing is deleted for the user, and stored results stay readable. The bound is looked at when a run starts, so runs started at the same moment can together pass it. |
| **What an answer says was checked** | Every confirmed result in the notebook said "Calculated twice by independently written code; the two calculations agree". That is true of a study. A backtest is checked differently, and a withheld backtest said that two calculations disagreed when a check of its trades had failed. | The label and the sentence are those of the kind of result: "The two calculations agree" for a study, "All checks passed" or "The entry moments agree" for a backtest, with what the audit read (the row "What a confirmed backtest says was checked" of the table above). An answer that rests on several results gives each result its own. |
| **The spending limit, seen** | The limit for hosted models was enforced, but Settings did not show how much of it had been used. | Settings shows the amount used against the limit, from the server's own records, and says when the limit is used up. Its field for the limit takes a plain amount and refuses anything else. |
| **The image's start-up script** | It prepared the database, downloaded data and printed to standard output before every command, the MCP server included. One line on standard output before the server's first message breaks an MCP connection. | For the tool commands it does nothing before the program starts, and its messages go to standard error. It recognises the commands as Python reads them, including options written together (`python -Bm strata.plan`); `docs/MCP.md` lists what it recognises and what it does not. **Not tested in a container**: Docker was not running on this machine and starting it is the user's choice. The script was run with stand-in programs only. |

### Tests and records that were added

- **Browser tests of four states of the notebook** that had none (`frontend/e2e/zz_v11_states.spec.ts`): a withheld
  study and a withheld backtest, a model that fails, a waiting plan that is discarded, and review mode. Two of them
  were first written as tests expected to fail, because they showed the fifth defect of the table "Defects the
  evaluation exposed, now corrected" (a withheld result showed unconfirmed values); they pass now without that mark.
- **The spending limit** (`backend/tests/test_v11_spend.py`, `frontend/e2e/zz_v11_settings.spec.ts`) and **the
  start-up script** (`backend/tests/test_v11_entrypoint.py`, with stand-in programs).
- **V10's audited answers on the plan path** (`backend/tests/test_v11_v10_audit_plans.py` with
  `backend/tests/data/v10_audit_plans.jsonl`): the 26 answers V10's auditor recalculated, written as 57 plans. On 11
  every figure the auditor reports that a plan can reach is identical; on 14 the figures differ by a few sessions, each difference traced to
  a convention that `docs/PLAN_CALCULATION.md` states; for 1 the auditor had no figure.
- **Test files for the corrected defects** (`backend/tests/test_v11_posteval_*.py`, 9 files).
  Run against the tree as evaluated, 119 of their 134 tests fail, at least two in every file; 14 pass, because they hold a
  case next to the corrected one or something that was already right, and 1 needs the stored history. Over the whole
  suite as it is now, 363 tests fail on the tree as evaluated and none on the code as it is now: 301 in the twelve test
  files added after the evaluation and 62 in older files, every one of the 62 a test that was added or changed after
  the evaluation (`docs/v11_evidence/post_evaluation/tests_on_frozen_code.md`).
- **Evidence written after the tally**: the examinations in `docs/v11_evidence/results/after_tally/`, the brief as
  given (`docs/v11_evidence/brief.md`), the later entries of the scoring log, and
  `docs/v11_evidence/post_evaluation/`. Two tools of the evidence changed: the run tool's wrapper `tools/ho11` no
  longer names a folder of this machine, and `tools/sensitivity_rows.py` is new. The evaluation's run tool
  (`backend/strata/ai/heldout_v11.py`) changed in one respect: it records a withheld result as withheld, with its
  values under one key `unconfirmed`. A confirmed result is recorded as before. Its measure of numbers that came from
  no tool is the application's own check of numbers (`ai/toolagent.py`), and that check changed with the toolkit: every
  value of a withheld result is now handed over under `unconfirmed`, and the check takes nothing under that key as
  returned by a tool. The measure therefore counts a value repeated from a withheld result as not from a tool (but
  for the numbers the check lets through in any reply, the gaps given under "The in-application agent"); on the
  evaluated code only the figures, the headline and the failed check of a withheld result were treated so, and its
  other values (a count of trades, a note) counted as from a tool. No figure of the evaluation was worked out again with the changed tool.

### Left as it is

- **Sessions the data provider holds only in part or not at all** (`devon/dv-08#1`). The engine leaves such a session out, and that
  also blinds a position that is already open across it. This is a defect of the engine older than V11. It was not
  corrected, because the correction decides what a position is worth on a session with partial prices or none, and that is a
  change of method that should be made and measured on its own. A research plan's result that it touches stays withheld, now with a
  headline that names the checks that failed.
- **A same-day option with no print between its exit time and the close, ending in the money.** The engine follows
  its settlement rule and delivers the shares, which it sells at the next open; the independent re-pricing values the
  contract in cash at the close. The two then differ, the check reports the difference, and the answer is not
  confirmed. In the run examined above with the exit at 15:59 (a same-day SPY call bought at 10:00, 711 trades) the
  one such trade ended out of the money and both agreed. Which of
  the two is right for such a trade is a decision of method and was not made here.
- **The records of a forward test** do not carry how a leg's exit was priced. A sealed session is compared with its
  replay as text, so adding the field would make every session sealed earlier report a change that did not happen.
  The forward-test table therefore still shows the kind of data a leg was priced on beside an exit that was valued at
  expiration.
- **What the model inside the application may say next to a withheld result.** It is no longer given the result's
  values, but the check of the numbers in its words keeps the gaps given under "The in-application agent".
  A model that invents such a number is not stopped. A question the model asks is shown as written.
- **What the older path's answer still shows beside a withheld total.** When a check of an older-path backtest finds a difference, the answer gives no total as the answer: its headline says that two calculations disagree, its figures are labelled unconfirmed, and a box above the headline says to treat the numbers below as unconfirmed. Parts of the run in dispute are still shown. On the page, below that box and with no label of their own: the lines under "The money at risk"
  (what was paid and lost per trade), one example trade of the run with a link to replay it and the notes under "What this cannot tell you". The run's list of trades (at the Explore level) and the run's own texts and its full report (at the Technical level) can also still be opened. On `avery/av-22#3` under `rules` and `reader-local` the lines under "The money at risk" said that 2 trades had lost more than the premium paid
  for them (the worse: paid $147.00, lost $381.23); the evidence lists two such losses among the 7 trades that the defect at the closing minute had turned into shares, and on
  the re-pricing both were gains. (The run's record does not hold the example trade, the Explore level or the Technical level, so what they showed on that turn is not known.)
- **A result stored before these changes** keeps what it stored: a study cut at 4,000 sessions keeps figures of the
  listed sessions (and now says so), and a leg partly closed and then assigned keeps its leg-level profit as it was
  counted. Running it again gives the corrected figures. Two readers of a study were not corrected. The
  investigation report (`ai/research.py`) works out its figures for such a stored study from the listed sessions and
  does not say so. The table of days behind a question about whether a first candle and the rest of the session agree
  (`research/explore.py`) lists and counts the sessions a result lists, at most 4,000, whenever the study had more,
  and does not say so; a first candle needs one-minute prices, which the store holds for 2,742 sessions of each
  instrument, so on the stored history such a study does not reach the limit. In the review of a study of more than
  4,000 qualifying sessions that was stored before the change (`research/challenge.py`), one sentence sets the whole
  study's share beside a range worked out from the listed sessions; the sentence that closes the same paragraph says
  which figures are counted on those. And a study stored by the code as it stood between two rounds of these
  corrections keeps every qualifying session without its volatility index: the answer on volatility then looks the
  index up, and says how many sessions it leaves out of the bands for want of a value.
- **The read-back's message about the exits** of a compiled configuration is cut expression by expression, but it can
  still be about as long as the plan it describes; a plan is limited in its number of parts (300), not in bytes. Not
  every place where a read-back message writes a number with every digit is held by a test.
- **One sentence of the description of `run_backtest`** says less than the audit does: "an exact date is checked on
  every trade". The audit checks on every trade every expiration whose pick is exact, which is the default for
  every rule but a number of days above 7. The checkers of this report's statements found it when the code was no
  longer being changed; `docs/PLAN_BACKTEST.md` was corrected, and the count a result reports
  (`expirations_checked`) is the true one.
- **The spending limit rests on the stored prices as far as they can be read.** A stored table of prices or a stored
  limit is checked when it is read, not when it is saved: the settings API stores what it is given. An entry of the
  table that is there for a model and cannot be used (an object, text with a currency sign) is costed, for each of its
  two prices, at the higher of the model's listed price and the price used for an unlisted model ($15 and $75 per
  million tokens), and Settings names the model once a use of it is on record in the last 30 days; if the user meant a price
  above that, the limit is reached later than they meant. An entry under a key that names no model in use (another
  spelling of the provider, a slash for the colon) changes nothing, and nothing says so. When the whole table cannot
  be read, no hosted model is called, but Settings then says only that the amount used could not be read; the message
  of the refused call names the setting. The table has no field in Settings: it can be stored only through the
  settings API.
- **The older path's answer to "how much is explained by volatility?"** keeps small faults; the reviews record each as older than the developer's last corrections, and most are in V10. With a
  raw difference that shows as 0.0 points it can still speak of an opposite sign (a sentence added after the
  evaluation) or of a share (as V10 did). Other sessions that
  have no stored value of the volatility index are counted as calm in the share it compares (the stored history has 4
  such sessions among SPY's 8,516, 2 among QQQ's 6,974 and 1 among IWM's 6,666). When the share explained is within
  half a point of 60%, 25% or -25%, the sentence and the rounded figure beside it can fall on different sides of the
  line, and a share just below zero is written "-0%". The review of a study can grade its finding on volatility as
  high when the raw difference is close to zero.
- **The older pages that show a backtest's trades** (calendar, trade table, execution log) got new words for how an exit was priced. No
  browser test looks for the new words (older browser tests open a backtest's trade table and its execution log and look for
  other text there; the calendar is opened only for a study); the words are held by the type checker and by tests of the data behind them.
- **The count beside the baseline rate** where the older path's answer says how often a study's outcome happened ("That is about the same as on any day: B% of all M days",
  or "... B% of the time (M days)"). The rate is of the sessions whose outcome is known; M counts every session of the baseline, the ambiguous ones too, and the sentence does not say so. (In the line on reliability, "against a baseline rate of B% of M sessions", both are of the sessions whose outcome is known; the count of
  qualifying sessions in that line now says how many more were ambiguous.)
- **The bound on the folder of stored results** is looked at when a run starts, with nothing set aside for runs already under way, so runs started at the same moment can together pass it
  (the tool's description of its limits and `docs/MCP.md` say so).
- **Words of the plan path that say more than is so.** A comment where the plan check applies the compiler's refusals says a reading is never shown for a plan the run would then refuse; one refusal, more than 10,000 sessions that meet the entry conditions, comes only from the run. And texts of the plan path say that the recorded option trades "exist only" for, or "cover", expirations up to 7 days out, or the same in other words (among them messages of the plan check, the note on prices, the refusal where an instrument has no end-of-day quotes, the description in the plan's schema, the guide and `describe_data`); 2,563 stored rows of SPY and 88 of IWM are longer, 1,773 and 63 of them with trades (the rule itself is as stated under "What V11 does not do").
- **One word of a comment in the engine.** Where the engine averages the exit price of a leg that a staged exit had
  partly closed, its comment calls those contracts "sold"; of a leg sold short they were bought back. Nothing a user
  sees is affected. The engine is changed only by an agent that has not seen the independent re-pricing, and none
  was started for a comment.
- **What a plan or a result cannot ask for**: percentiles of a backtest's trades, the share of trades at the maximum
  loss, a result by month. The two turns that asked for them are in "What Claude did not do".
- **The stored option history**: expirations of 0 to 7 days at one-minute resolution (with a few stored rows further out, which a research plan left to choose its prices does not use), and a band of strikes around
  each day's price.
- **The product brief** given to authors and judges, with its two imprecise statements: it does not say that nearly all
  stored one-minute option prices lie within 7 days of expiration and that a research plan left to choose its prices uses them only when every leg can only expire within 7 days of the entry (see "What Claude did not do"), and it says of the
  stored options that there is no bid and ask history, where the store holds end-of-day quotes of the SPY chain (see
  the appendix). It is the brief the evaluation was run against and stays as it was.
- **The default of the setting that chooses who reads a message**, discussed under "What V11 does not do".

## What V11 does not do, and what changes on your machine

### What V11 does not do

**The stored history limits what can be tested.** Of what this machine holds, a plan can use daily and one-minute bars of SPY, QQQ and IWM;
one-minute option trade bars for all three from 2024-01-18 to 2026-11-27 (718 sessions with stored trades, strikes
within about 3% of the previous close); end-of-day option quotes for SPY only, from 2020-01-02 to 2025-12-12; the VIX
daily; and synthetic demonstration instruments. (The store also holds option data from two other sources, `optionsdx`
and `yahoo_options`, which a plan's backtest does not read.) Of the 775,697 rows of the index of stored option trades
(one for each contract fetched on a session, with or without trades), 773,046 are for expirations 0 to 7 days out: SPY 333,171 of 335,734, QQQ all 303,809, IWM 136,066 of
136,154. The other 2,651 are few and scattered (2,563 of SPY's, on 142 sessions, and 88 of IWM's, on 7; the index lists 719 sessions for each instrument, one more than the 718 that hold a trade). The 7 days are a rule of the
research plan, not of the engine, and the plan counts them to the day a leg's expiration names (so many days or sessions on, a weekday, a date), not to the contract its `pick` then takes when nothing expires on that day. Left to choose its prices, a plan uses the one-minute trades only when, for every leg, that day can be at most 7 days after the entry. Otherwise the end-of-day quotes are chosen for it; they are stored for SPY only and price only entries and exits at the close, so a plan with an entry or exit during the day is then refused, with the ways out named, and a plan on QQQ or IWM is then refused as well. A plan that asks
for the one-minute trades by name is refused on this ground when, for a leg whose expiration is given in days, in sessions or as a weekday, that day is always more than 7 days after the entry. A leg given as an exact date, or one for which that day is more than 7 days out on some entries only, is not refused on this ground; such a plan runs on the one-minute trades, where a leg that far from expiring seldom has a stored row (the figures above). Two examples that were run: asked for by name, a leg of 10 days with the pick `at_most` is refused; left to choose, a leg of 5 days with the pick `at_least` is priced on the one-minute trades. The engine of the older path has no such bound and takes the stored expiration a strategy asks for, when there is one.

What follows for the user of a research plan left to choose its prices: an option position whose every leg names an expiration day that can be at most 7 days after its entry (counted as above) is tested on the
intraday trade prices, at the times the plan says, on SPY, QQQ or IWM. A position with a leg that names a later day, even on some entries only, is tested on recorded prices only through the
end-of-day quotes, so only on SPY and only within their dates, and then every entry and exit is at the close or the
position is held to expiration (a plan that asks for an estimate runs on theoretical prices instead, which are not
recorded ones); an exit on the underlying's move is not possible there. Fills at the bid, the ask or
the midpoint are not tested at all during the day, because only traded prices are stored intraday. On intraday prices
an entry at or before 09:30 is refused ("at the open" is written as 09:31, the first recorded prices), and an option
whose strike is outside the strikes stored for that day has no price.

**What is declined.** The guide tells the model to decline, and never to replace with something close: any other ticker,
index, future or crypto; a condition on another instrument (the VIX excepted); indicators such as RSI, MACD or Bollinger
bands; premarket and after-hours prices and the VIX during the day; event calendars (Fed days, CPI, earnings) unless the
user lists the dates; results shown in another time zone; live prices, forecasts and advice; an exit "when 21 days are
left". A plan's backtest does not model displayed size, partial fills, early assignment, delivery of shares or margin
calls (the plan path switches off what the engine has of them).

**A result is withheld whole when a position could not be closed when the plan says.** If a leg has no stored price on
the session its exit falls on, the exit is filled on a later session, the audit's late-exit check fails, and no figure
is given. When that is the only check that failed, the headline says how many trades could not be closed (or, when
every exit checked failed, says that and no number), and the first note says this is a limit of the recorded prices.
Nothing is guessed.

This is not rare. The collector stores, for each session, a band of strikes around that session's price, so a
contract entered on one session can have no row on a later one. Counted over the contracts first stored 1 to 7 days
before they expire: on 19.6% (SPY), 26.3% (QQQ) and 24.5% (IWM) of the later sessions up to expiration the contract
has no row at all, and the share grows with every session held. A position held for several sessions with a leg away
from the money therefore often cannot be closed on the session the plan names. In the evaluation this withheld three
results of `tools-claude` (`harper/hp-11#1`, `quinn/qn-22#1` and `blake/bk-17#1`; in the last, each of the 129 late exits has a leg with no stored row on the session the exit was due (on 2 of them the defect described next applied as well), and its one missed target comes from that defect alone). Storing prices for the contracts of
positions that are open would remove most of it; that is a change to the collector, not made in V11.

**Sessions the provider holds only in part blind a position that is already open.** Seven option sessions are
stored in part or, in the case of 2024-02-02, with no trade at all (the store's own record of sessions marks all seven as partial), the same seven for SPY, QQQ and IWM, all between January and March 2024 (01-22, 01-23, 01-24, 01-29, 02-02, 02-26, 03-15).
The engine takes no entry on such a session, which is the documented rule, and it also reads no option prices there for positions
that are open: a target or a stop that would have been reached there is not acted on, and an exit by the clock that falls there is carried out
only on a later session. This is a defect of the engine, older than V11, and it was left in place. On a research plan the audit of
the trades reads the stored bars itself, sees the late exit, and the result is withheld, as it was for
`devon/dv-08#1` (one trade of 109, $4.12 of -$9,379.61). On the older path nothing catches it. Its full re-pricing covers only one long call or put bought and
sold by the clock on the same day; any other backtest that has trades gets a lesser check (its entry prices are found again in the raw option files and each trade's result is added up again). When that check passes, the answer is shown as "Partly verified", with words saying that exits before expiration were not derived again; when it finds a difference, the answer is withheld; a backtest with no trades, or one of which no fill can be read again, is shown as "Not independently verified". A plan with no position open across one of those sessions
is not affected: the same plan started on 2024-01-25 runs and is confirmed.

**What a plan or a result cannot ask for.** A backtest result holds no percentiles of its trades' results, no share
of trades at the maximum loss and no result by month, and a plan cannot ask for them; an assistant that follows its
instructions will not tally the trade list by hand (two turns of the evaluation, `devon/dv-16#1` and
`quinn/qn-12#1`). A price-history plan cannot take a session's high or low from the daily record when one-minute
bars exist, cannot take a bar's open at a minute other than 09:30, takes the first time a high or low was reached and
cannot ask for the last, and has no test that shuffles labels between two groups. A backtest that states no account size runs on $100,000, and entries are skipped when buying power runs out
(on `quinn/qn-03#1` 1,027 entries from July 2024; the reply said so). An interval that a result shows to two decimals
can come out one digit different if a reader rounds the shown figure again.

**A small local model may not write a valid plan.** After four plans in one turn that cannot be used as written, the
research agent stops and tells the user that this is a limit of the model, not a statement about what can be
calculated, and suggests asking again in other words or choosing a more capable model under Settings. A decline that
comes after such plans, with nothing run, says that it may be the model's own difficulty. The local models present are
qwen3:8b, granite3.3:8b, gemma3:12b, gemma3:4b, qwen3:4b and qwen2.5vl:7b; no model was downloaded for V11. No hosted model key is configured and
no paid model call was made in V11, so the in-app agent with a hosted model has not been evaluated, and nothing stands
in for it. In the evaluation qwen3:8b, given the tools, returned no usable reply on 43 of the 161 supported turns
and read 10 of them correctly at the first attempt.

**Nothing here places a trade or reads a brokerage account.** The MCP server and the plan command line have no order,
account or trading code behind any tool, and no network. In the application, every request to a data provider is a GET,
and the requests to Alpaca go through two functions (the one that fetches data and the one that tests what a key can
reach) that refuse the paths that place, change or list orders and positions or move money. The
application's Alpaca key is used for market data and for the read-only option contract listing, which is also how it
finds which host, paper or live, accepts the key.

**Who reads a message is a setting, and its default follows the model.** Every page that sends a message sends it to a
research session through one route, and the setting `ai.engine` decides there who reads it. Its default, `auto`, gives
the message to the tool-using agent when the model chosen under Settings can use tools, otherwise to the built-in rules,
the path before V11; `rules` and `tools` force one or the other. No page calls the preview route `/api/ai/interpret`,
which still uses the built-in rules directly. One consequence follows from the evaluation. A small local model that can
use tools (qwen3:8b is one) gets the agent under `auto`, and with that model the agent read fewer requests correctly
than the built-in rules (6.2% against 11.8% of the supported turns at the first attempt) while answering a different
question without saying so less often (8.7% against 20.5%). Which of the two a user without a capable model should get
by default is a product decision that V11 leaves open; the setting is under Settings.

**Known limits that were kept.** Whether a clock time said in another zone is one New York time is decided by the static
check on one sample year (2025), while the reading that is shown works over every day from 2016 to 2030. The two can
differ for a zone whose own rules changed in another year (the code names Brazil 2019, Mexico 2022 and Kazakhstan
2024). When a target or a stop decides an exit on the session the position ends, and the position is finished by that
session's settlement, the audit counts the exit "not checkable", because the prices at the decision are not in the
record; it is never counted as passed. This is the documented policy.

### Tests

The V11 test files, from their module docstrings. The last twelve were added after the evaluation:

| file | what it covers |
|---|---|
| `test_v11_agree.py` | the comparison of the two calculations: every field of a real result is changed in turn and each change must be reported |
| `test_v11_audit_answers.py` | answer defects traced by the V10 audit (stops, listing days, comparisons without a target, disagreeing recalculations) |
| `test_v11_audit_leftovers.py` | the remaining V10 audit defects, each answer sentence first reproduced with the re-verification's inputs |
| `test_v11_audit_levels.py` | one definition of "below the previous session's low" in every calculation |
| `test_v11_audit_sizing.py` | a risk size is no longer switched to the stop's loss without the user's words |
| `test_v11_backtest.py` | a backtest plan compiled, read back, run and accounted for on a hand-written store |
| `test_v11_edges.py` | every edge rule of PLAN_CALCULATION.md, worked by hand, on both study calculators |
| `test_v11_fuzz.py` | the two study calculators agree on seeded random plans over a store made for trouble |
| `test_v11_guide.py` | every guide example is accepted and renders, the guide names only schema fields and values, and it stays short |
| `test_v11_heldout_tool.py` | the parts of the evaluation run tool whose mistakes would change a measurement |
| `test_v11_mcp.py` | the MCP server as a child process, driven by the SDK's own client |
| `test_v11_plan_api.py` | the plan routes and the research agent end to end over HTTP with a scripted model |
| `test_v11_plan_audit.py` | the independent backtest audit: one change at a time, each caught |
| `test_v11_plan_cli.py` | checking and running a plan from the command line |
| `test_v11_recheck.py` | the second study calculation against hand-worked answers |
| `test_v11_regression.py` | the permanent regression set (below) |
| `test_v11_render.py` | the plain-English reading: complete, exact, plain |
| `test_v11_schema.py` | schema rules no other file pins |
| `test_v11_study.py` | the first study calculation against hand-worked answers |
| `test_v11_toolagent.py` | the agent's own rules: confirmation, the number check, limits, memory |
| `test_v11_toolkit.py` | the toolkit's contract: refusals with place and remedy; nothing a caller sends names a file, reaches a credential or escapes the results folder |
| `test_v11_toolkit_backtest.py` | the toolkit on backtests; a withheld backtest's trades are never handed over as a result |
| `test_v11_validate.py` | each static check: a plan that breaks it and the nearest that does not |
| `test_v11_worker.py` | time, memory, concurrency and a credential-free environment for a calculation |
| `test_v11_spend.py` | the spending limit for hosted models: a used-up limit refuses before the provider is called, a local model is never refused, a hosted model without a usable price is costed high, usage older than 30 days does not count, no stored limit or price lets a call through by not being a usable number, and a stored table of prices that cannot be read refuses every hosted call |
| `test_v11_v10_audit_plans.py` | the 26 answers V10's auditor recalculated, written as 57 plans and set beside the auditor's figures |
| `test_v11_posteval_engine.py` | a clock exit, a days-to-expiration exit and a maximum hold at exactly the session's close are a sale at the close |
| `test_v11_posteval_reference.py` | the independent re-pricing prices an exit at exactly the close as it prices one after it |
| `test_v11_posteval_close.py` | the older path's check re-prices "sell at the close" at the time that was run, the engine and the re-pricing then agree, and the check's text counts the exits that were valued at the close and not re-priced from a print |
| `test_v11_posteval_plan.py` | an exit "at the close, N sessions later" is made at that session's own close, and the read-back rejects another clock |
| `test_v11_posteval_withheld.py` | a withheld result names what failed and holds no value of either calculation outside the one place for unconfirmed values: the headline, the answer, every tool's reply and error, and what the model inside the application is given |
| `test_v11_posteval_exit_basis.py` | the engine's record of how a leg's exit was priced, and what the execution log and the trade rows say of it, also for a result stored without that record |
| `test_v11_posteval_capped_study.py` | the answer of an older-path study with more qualifying sessions than its stored list keeps; the range of a share at its ends |
| `test_v11_posteval_capped_readers.py` | every other reader of such a study, and the calendar's reading of a leg stored by older code |
| `test_v11_posteval_tail.py` | the older path's answer to "how much is explained by volatility?", read in both directions, and the grade the review of a study gives it |
| `test_v11_entrypoint.py` | the image's start-up script, run with stand-in programs: nothing is prepared or printed before a tool command, and the forms it recognises |

**What was run, on the code as it is now.** After the last change to the code (06:11 on 2026-12-06) the whole backend
suite gave 3,127 passed and 272 skipped, in under four minutes. The skips are 259 tests that need the stored market
history and are run at their own level (201 in `test_v11_regression.py`, 57 in `test_v11_v10_audit_plans.py`, 1 in
`test_v11_posteval_plan.py`), 12 tests of live providers, which are opt-in (`STRATA_LIVE=1`), and 1 of `test_v8.py`,
whose development sets need the real history in the test's data folder. On the stored history: the 122 studies of the
regression set, the 57 plans of V10's audited answers and one check that every backtest plan of the regression set
still compiles and reads back, 180 passed (79 backtests are skipped at that level); then every plan of the regression
set that has a recorded result, 201 passed in about a quarter of an hour, each with the status and the reading
recorded for it before the evaluation, and the headline too for the 200 whose recorded result is not withheld. The interface builds, and the browser tests gave 55
passed. The same backend tests were also run against the tree as it was evaluated: 363 of them fail there and none on
the code as it is now, and every one of the 363 is a test that was added or changed after the evaluation. Passing
tests show that what the tests state holds. They do not show that nothing is wrong: the section "Changed after the
evaluation" says what seven reviews of the tested code still found.

**Kept away from your data and your keychain.** `tests/conftest.py` sets the secret store to a file, switches downloads
off, and gives the whole run a throw-away data folder whenever none is set or the one set is the repository's `data/`.
Before every test it sets the file store again and replaces the command runner, so a call to `security` or `secret-tool`
fails the test instead of reaching the operating system's credential store. `tests/test_data_folder_guard.py` holds the
rule: the default folder is not `data/`, preparing the database in a test that names no folder does not change `data/app.db`, a test that removes the
switch does not send the next one to the keychain, and the keychain commands are refused.

**The permanent regression set.** `tests/data/v10_regression.jsonl` holds V10's 234 held-out turns, 162 of which V10
failed in scope, each with its author's intent, V10's verdict, and, where the V11 regression run answered it correctly,
the plan it ran. These questions have been seen, so passing them is not evidence of improvement; they are a floor.
Three levels: `pytest tests/test_v11_regression.py` checks, with no data, that every plan is still valid and still
reads back, but for the 5 that build on an earlier result; `STRATA_REGRESSION=studies pytest tests/test_v11_regression.py -k history` re-runs the studies on the stored
history; `STRATA_REGRESSION=all` adds the backtests (about a quarter of an hour in the last run on this machine, which ran
beside the other final test runs; an earlier run took about half an hour). The two history levels open the repository's
`data/market` for reading (or the data folder that `STRATA_REGRESSION_DATA` names) and write their results to a temporary
folder; where that history is absent they skip with "the stored market history is not here".

### What changes on your machine

| what | where | bound |
|---|---|---|
| plan results | `plan_results/` in the data folder (`data/plan_results/` by default; the MCP server and the command line take `--results-dir`) | one JSON file per result and a small `.head.json` beside it, named by a 12-character id the tools make; never a path from the caller. The id is a hash of the plan and of the state of the stored datasets it can read, so the same plan on unchanged data replaces its own file. Nothing deletes old results. Since a change made after the evaluation the folder is also bounded in size: when it already holds 2,048 MB (`--results-mb`, or the limit `results_mb`) a new study or backtest is refused with a `limit` error that says so, and nothing is removed for the user |
| the market store | `data/market/` | read only to every calculation; nothing is written by a study or a backtest, and the MCP server refuses to start on a folder that is not an existing store |
| saved research | `data/app.db` | opened read only by the tools |

**No MCP client is configured for you.** The repository ships no `.mcp.json`. `docs/MCP.md` gives the command for Claude
Code and the JSON block for Claude Desktop and other clients; a project-scoped `.mcp.json` is listed by Claude Code as
"Pending approval" until you approve it once in an interactive session, while a server added with `claude mcp add`
needs no such approval. The `mcp` package is an optional dependency, and `--self-test` checks the server before
anything is connected.

**Five incidents during V11.** In one full-suite run a pre-existing test wrote a fake `OPENAI_API_KEY` into the real
macOS Keychain (service "strata-research"). It was verified to be exactly the test's fake value and removed; the real
Alpaca entries were not touched. The tests now force the file store and a throw-away data folder (above). Separately,
604 of the 1,041 rows of the table `llm_usage` in `data/app.db` were written over time by provider tests (fake models,
zero or tiny token counts). They were left in place. Third, after the evaluation an agent correcting the MCP
server ran its self-test without naming a results folder, as its task had told it to, and the self-test's one study
was written to `data/plan_results/`, a folder that had not existed. The two files were checked to be that study and
removed with the folder; the self-test and every probe are now run with `--results-dir` or a throw-away data folder.
Fourth, two working copies of the repository made in the session's scratch folder for comparing changes had taken
the `.env` file with them; both copies of the file were deleted unread. Fifth, a backup archive of the tree, made at
23:31 on 2026-12-05 inside `docs/v11_evidence/_work_backup/` before the first change after the evaluation, held the
same file. It was found at 00:57 on 2026-12-06 by listing the archive's names; the archive was rewritten without the
file, which was never extracted or read. Nothing under `docs/v11_evidence/` had been committed or staged, that folder
of backups is now ignored by git and is removed with the report's working files, and none of the three copies left
the machine.

### What the work took

From the brief to a count taken at 11:57 on 2026-12-06, after the report's facts had been checked and the corrections
checked again, the developer's own conversation and 1,443 agents made 29,399 model replies. They read 3.87 billion
tokens from cache, wrote 127 million to it, took in 59 thousand that were not cached and produced 28.6 million.
**Nothing was billed by the token**: the session ran on the user's Claude plan, and no paid API call was made by the
application or by the developer. For comparison only, at the list prices of the API reference bundled with the client
the same tokens would come to about $2,400: about $1,420 for the 23,696 replies of Claude Opus 5.5 (the agents) and
about $980 for the 5,692 replies of Claude Fable 5.2 (the developer's conversation and the 23 agents of the first
three runs). Each reply's record states how long what it wrote to the cache is kept, which sets the price of writing
it: an hour for the developer's conversation, 5 minutes for the agents. The 116 agents of the `tools-claude` run are
in these counts, and that run is costed on its own under the evaluation's results. The developer's last replies, which
put this count into the report, appended the scoring log's last entry and handed the report over, came after the count
and are not in it.

The token figures given elsewhere in this report and in the scoring log for single runs of agents ("subagent tokens")
are another, much smaller measure: the size of each agent's conversation at its end, summed over the agents, as the
desktop application reports it when a run ends. It says how much the agents had read, not what the models processed.

### Docker

The image builds the interface, installs the backend with its `ml` and `mcp` extras, and runs `strata serve` on port
8000; its entry script first prepares the database and, unless `STRATA_SKIP_FETCH=1`, downloads free daily and intraday
history. The compose file publishes the port on this computer only by default (`127.0.0.1:8000`, changed with
`STRATA_PUBLISH`). `strata mcp` is the same program as `python -m strata.mcp_server`, so the image holds the server.

As evaluated, `docs/MCP.md` did not say how to start the server from the image, and the entry script did its
preparation, and printed, before every command. Both were changed after the evaluation: `docs/MCP.md` gives the
`docker run` command, and for the four tool commands the entry script does nothing before the program starts. **None
of this was tried in a container.** The script was exercised with stand-in programs only; the image was not built and
no MCP client was connected to a container, because Docker was not running on this machine and starting it is the
user's choice. `docs/MCP.md` says so under the command, and gives the self-test to run in the container first.

On this machine Docker's credential helper hangs, and a build needs a temporary `DOCKER_CONFIG`. That is the machine,
not the project.
