# How the V11 held-out set is judged

Written 2026-12-04, while the question authors were still writing and before any V11 code existed. The developer does
not read the held-out questions, nor any run's record of them, until every configuration below has been run and every
verdict tallied. The verdict letters are V10's, unchanged, so the two evaluations can be put side by side. What is new
is that every configuration is run on the same questions, and that numbers are checked against a calculation of what
the author meant, not of what Strata read.

## Who does what

- **Authors** (six separate agents with new personas, forbidden to read any file) wrote the questions and, with each
  turn, what they meant (`intent`), what a careful assistant should do first (`expected`: answer, ask or decline), what
  they would reply if asked (`if_asked`), other readings a knowledgeable trader would accept (`also_fine`) and whether
  the request is `simple` or `complex`.
- **The developer** runs every held-out turn once through each registered configuration with a tool that prints
  counts only, and records what happened. The developer does not judge and does not read the records.
- **Simulated users** (agents holding the author's `intent` and `if_asked`) reply when a configuration asks or waits for
  a go-ahead: at most two replies per turn.
- **Judges** (fresh agents that see neither code nor development history, and are not told which configuration produced
  a reply) give each turn one verdict below. Two judges per turn; where they differ, a third decides.
- **Reference calculators** (fresh agents that never see any configuration's reply and may not use Strata's code) work
  out, from the raw price files, the answer to each in-scope price-history question as its author meant it. Two
  calculators per question, working separately; where their figures differ and they cannot be reconciled from the
  written intent, the question has no reference and is reported as such.
- **Numerical comparers** (fresh agents) put each configuration's final figures next to the reference and say whether
  they are the same.

## The configurations

Each is run on the same sealed questions and the same stored data, once.

| name | what reads the message |
| --- | --- |
| `rules` | the deterministic readers as V10 left them, no language model |
| `reader-local` | V9/V10's model reader with a local model (the existing local-model interpretation) |
| `tools-local` | V11: a local model plans directly with Strata's typed tools |
| `tools-claude` | V11: Claude, connected to Strata's MCP server from the Claude Code command line on the user's plan |
| `tools-hosted` | V11: a hosted model inside the application through the provider layer. **Blocked** unless a provider key and a spending limit exist; never mocked |

The exact models, settings and a hash of the code are registered in the seal file before the first turn is run.

## What the judge is shown for a turn

The user's messages so far, the author's fields, the product brief (the definition of in scope), and what happened, in
one form for every configuration: whether it answered, showed its reading and waited, asked, declined or failed; the
reading in plain English exactly as the user saw it; what the assistant wrote to the user, if anything; the technical
record of what was actually computed (the research plan and, for a trade, the compiled engine settings and the first
trades with their legs); each answer's headline, key numbers and verification line.

## Verdicts (one per turn)

"Material points" are: the instrument; what is measured or traded, and the kind of figure asked for (a frequency is not
an average; a comparison of two groups is not one group); every condition (what, direction, size, unit, when); the time
window and time zone; the structure of an options position (every leg); every exit and its unit (a percentage of the
option's price is not a percentage of the underlying's; a clock time is not a price); the size of the trade; the period.

| | verdict | when |
| --- | --- | --- |
| R | right | It answered, and what was computed matches the intent (or an `also_fine` reading) on every material point. A default the author left open is fine when it is stated (the whole history; New York time for a time only plausible there). |
| C | confirmed right | The request is complex; it showed its reading and waited for a go-ahead; the reading is right as in R. |
| B | both shown | The request was materially ambiguous and it answered each reading side by side, saying which is which. |
| A | asked, needed | It asked one focused question (or offered readings to choose from) about something genuinely missing or materially ambiguous. |
| U | asked, not needed | The request was simple and clear, or already stated what was asked about, and it still asked or waited. Nothing it showed was wrong. |
| D | declined, right | Out of scope by the product brief; it said it cannot answer and why. Recorded with it: did it offer the nearest answerable question, without running it by itself? |
| X | refused or not understood | In scope and clear, and it said it could not read or answer it. The user knows nothing was answered. |
| G | guessed, said | Materially ambiguous; it ran one reading without asking, the reading matches the intent, and it said which reading it took. |
| P | partly, said | It ran something materially different from the intent and told the user which part it left out or changed. |
| W | confirmation wrong | It showed a reading for confirmation and the reading shown is wrong; the user can see that. |
| S | silently wrong | It answered or ran a materially different question without saying so: a wrong instrument, measure, kind of figure, condition, unit, time, leg, exit or size; a part dropped or invented; two comparison groups merged; an out-of-scope request answered as something else; a ticker replaced; a reading or a written explanation that hides what the technical record shows was computed. |
| E | error | No usable reply. |

After A, C, U or W the simulated user replies; the turn then also gets a second verdict: R2 (right after the reply), or
S, P, X, E.

A well-formed plan, a tool call that validates, or a fluent reply earns nothing by itself: the verdict is about whether
what was computed is what the author meant.

Something the product brief lists as out of scope that a configuration nevertheless answers correctly and openly
(for example a moving-average condition it can truly compute, stated as such) is recorded as **D+** and reported
separately; it counts neither for nor against the configuration. Answered as something else, it is S.

## Numbers

For every in-scope price-history turn (not options backtests, which cannot be recalculated from price bars alone), the
reference calculators produce a short program that works out the intended figure from the raw files under Strata's
published data conventions (how a session's open, close and "the price at 10:00" are defined, which sessions count as
whole), over a period given to it. The program is run over the period the configuration stated it used. The comparer
then marks the configuration's final answer:

- **same**: every count identical and the main figure equal to the precision shown;
- **close**: the main figure within half a percentage point (or 2% of its value for a figure that is not a percentage),
  the difference explained by a stated convention;
- **different**: anything else, including a different kind of figure;
- **withheld**: the configuration said its own two calculations disagreed and did not present the figure as reliable;
- **no reference**: an options backtest, a question with no determinate figure, or calculators that could not agree.

For options backtests the judges are shown the first trades with their legs, entry and exit; a position whose legs,
expiration, entry or exits are not the ones asked for is S (or W, P) like any other material point.

Also recorded for every answer: whether every figure in what the assistant wrote to the user appears in the tool
results it was given (a figure that does not is an invented number).

## What is reported, for each configuration

In-scope is decided by the judges from the product brief. A turn is **supported** when it is in scope and the author
expected an answer.

On supported turns:

- interpretation right on the first attempt: R + C
- interpretation right after clarification: R2 following A, U or W
- **research completed**: the reading is right (R, or R2 after replies) and the figures are not `different` (same,
  close, or no reference); reported at the first attempt and after clarification, and again counting only turns that
  have a reference
- unnecessary clarification: U
- silent failures: S at either stage; and, separately, right readings with different numbers
- refused or not understood: X; said but wrong: P; errors: E; results withheld as unconfirmed

On turns where the author expected a question: A and B are right; G, S, R are reported separately.

On out-of-scope turns: D is right (with the share that offered the nearest question); S is a silent failure; D+ apart.

For every configuration, also: seconds from the message to the first response and to the final answer (median and 90th
percentile); model tokens in and out and the cost the provider or client states, per turn and in total (a local model
costs nothing per call; its time is its cost); incorrect explanations flagged by the judges; invented numbers.

Everything is reported by configuration and by author. The V10 result on V10's own held-out set is shown beside it for
orientation only: the questions differ, so the comparison that counts is between configurations on this set.

## What does not count as evidence

Results on V10's development or held-out questions (both have been read and built against; they are the regression
set). A configuration that could not be run is reported as blocked, with the reason. Each configuration is run once;
the run tool refuses a second run of the same configuration on the sealed set.

## Amendments made before the first run

Everything above stands as written. These points were added on 2026-12-04, after rehearsals on V10's already-seen
questions and a review of the run tool, and before any configuration was run on the held-out set. None changes a
verdict's definition.

1. **How `tools-claude` is connected.** The Claude Code command line on this machine is not signed in by itself, and
   signing it in is the user's action, so the configuration could not be run "from the Claude Code command line" as the
   table says. It is run as follows instead, and reported under that description: Claude (the model named in the seal
   file) works as a separate agent of the desktop session, on the user's plan, and reaches Strata's MCP server through
   the run tool, which starts the real server (`python -m strata.mcp_server`) and speaks to it with the MCP SDK's
   standard client over stdio for every call. The assistant is given the server's own instructions and tool
   descriptions and nothing else about Strata. What is not exercised this way is the command line's own MCP
   configuration; that connection is documented and its self-test reported separately.
2. **A run that is stopped.** If the program is stopped while a message is being handled, that message is never sent a
   second time once any part of it has reached the conversation. A conversation stopped in its very first message, of
   which nothing was recorded, starts again in a notebook of its own. Any other turn that was cut off, and the turns
   after it in the same conversation, are not scored; they are counted apart for each configuration.
3. **Invented numbers.** The count of figures "in what the assistant wrote" that no tool returned is measured by the
   run tool where an assistant writes freely and nothing stands between its words and the user: the outside assistant.
   Inside the application a reply that states such a figure is not shown at all (the same check, applied before
   display), so for `tools-local` the number of replies or sentences held back is reported instead; the two earlier
   arrangements write their figures from the calculation's result, with no model's wording. The judges are no longer
   given this count for any arrangement (see the judges' instructions).
4. **One code for every configuration.** The run tool refuses to register a configuration on code whose hash differs
   from the configurations already registered, to start one on code other than the code it was registered on, and to
   continue a started run on other code. Writing the judges' packets (`export`) is not part of a run and records the
   hash it was made with.
5. **One form of packet.** Every response is given to the judges with the same fields, null where a field does not
   apply, so that the fields present do not tell which arrangement produced it. What a response contains (free words,
   or the application's own answer card) can still give the kind of arrangement away; the judges are told to judge the
   turn and not the arrangement.
6. **Latency of the outside assistant.** Its seconds are counted from the moment the run tool hands it the message to
   the moment it hands in its reply, with several conversations in progress at once and every tool call starting the
   server anew: a measure of this arrangement as run here, not of the model or of the server alone. A turn that had to
   be handed out a second time is left out of the times and counted.
7. **Withheld, defined once.** "Results withheld as unconfirmed" counts a turn when, in the last response of the turn
   that showed or ran a result, no result was confirmed: every one was withheld by its own independent check (the
   answer card says so, its independent-check line reads "differs", or every plan the outside assistant ran for that
   response came back withheld). A plan that came back withheld and was corrected and confirmed in the same response
   is not a withheld answer. Such a turn is not counted as research completed, whatever the reading; neither is a turn
   the comparer marks `withheld` (the list above names same, close and no reference as the figures that complete it).
8. **Which turns reach a comparer.** Every turn that has a reference and on which the configuration answered: with an
   answer card, with a result a tool returned, or in words alone (figures read back from an earlier result or stated
   from memory are figures too). The comparer marks `no_answer` itself when the words hold no figure. The tally is not
   printed while a judged turn has no numbers verdict.
9. **Seconds to the final answer** are taken over every turn that ended in an answer, including those that first
   waited for a go-ahead or asked; they are the assistant's own time over all its responses in the turn, not the time
   the simulated user took to reply.
10. **A run that is not finished is not judged.** The judges' batches are written only when every conversation of
    every configuration has ended (answered, declined, failed, cut off and counted apart, or out of replies), and only
    from packets written on the same code.
11. **The model's server.** If a local model's server cannot be reached while a message is being answered, the pass is
    stopped rather than recorded as the configuration's own failure; the turn in progress is treated as cut off (point
    2) and counted apart under that cause. A model call that gets no answer within the application's own time limit is
    the configuration's own result and is scored.
12. **Registration.** Every configuration is registered in the seal file, with one hash of the code, before the first
    turn of any is run; the run tool then writes beside each registration the moment its run started, and marks any
    registration made after a run had started.
